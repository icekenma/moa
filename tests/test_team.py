# -*- coding: utf-8 -*-
"""블로그(팀): 조사 → 작성(기존 요청) → 검수 → 발행 대기열, 반려는 결재로, 기록·경비·한도."""
import json
import time
import re
import os

import pytest

from moa.team import Off
from tests.test_blog import article_answer, env, triage_answer  # noqa: F401


def ready(rt):
    b = rt.blog
    b.collect()
    tri = next(a for a in b.asks() if a["kind"] == "triage")
    b.answer(tri["id"], triage_answer(tri["prompt"]))
    t = rt.team
    t.power(True)
    t.db.set_setting("team_keys", {"B": "k" * 30, "C": "k" * 30})
    t.inline = True                                # 테스트에서는 뒤에서 돌지 않고 그 자리에서, 실제 주소는 절대 부르지 않는다
    t.call["B"] = fake({"say": "네"})
    t.call["C"] = fake({"say": "네", "picks": []})
    return t


def fake(reply, calls=None):
    def fn(key, model, system, user):
        if calls is not None:
            calls.append(user)
        r = reply(user) if callable(reply) else reply
        return json.dumps(r, ensure_ascii=False), 1000, 500
    return fn


def draft(rt, t):
    for a in [x for x in rt.blog.asks(team=True) if x["kind"] == "article"]:
        rt.blog.answer(a["id"], article_answer(a["ref"]))
    t.track()


def test_closed_company_does_nothing(env):
    rt, _ = env
    t = rt.team
    assert t.cfg()["open"] is False
    t.tick()
    assert not rt.db.q("SELECT id FROM tm_events")
    with pytest.raises(Off):
        t._llm("B", "s", "u", "x")


def test_pipeline_pass_marks_origin_and_logs(env):
    rt, _ = env
    t = ready(rt)
    ids = [r["id"] for r in rt.db.q("SELECT id FROM bl_issues WHERE status='accepted' ORDER BY score DESC")]
    seen = []
    t.call["C"] = fake({"say": "오늘은 지원금 글을 올립니다.", "picks": [{"issue_id": ids[0], "keyword": "고유가 피해지원금 신청", "title": "고유가 피해지원금 신청 방법", "angle": "신청방법",
                                                                  "category": "welfare", "why": "검색이 늘어남", "points": ["대상", "기간"]}]}, seen)
    t.save_cfg({"daily": 1})
    assert t.research()["picked"] == 1
    assert rt.db.one("SELECT status FROM bl_issues WHERE id=?", (ids[0],))["status"] == "accepted"      # 기존 블로그의 글감 줄은 그대로(팀은 베껴 쓴다)
    assert rt.db.one("SELECT source, status, keyword FROM bl_issues WHERE source='팀'")["keyword"] == "고유가 피해지원금 신청"
    assert ids[0] not in [i["id"] for i in t.pool()]                                                    # 한 번 본 글감은 다시 보지 않는다
    ask = next(a for a in rt.blog.asks(team=True) if a["kind"] == "article")
    assert "조사팀 메모" in ask["prompt"] and "검색이 늘어남" in ask["prompt"]
    assert not [a for a in rt.blog.asks() if a["kind"] == "article"]          # 기존 블로그의 요청 목록에는 안 보인다
    d = t.desk()
    assert d["open"] and d["asks"][0]["id"] == ask["id"] and "조사팀 메모" in d["asks"][0]["prompt"]
    assert rt.blog.auto_state()["wrote"] == 0
    draft(rt, t)
    w = rt.db.one("SELECT * FROM tm_work")
    assert w["stage"] == "review" and w["round"] == 1
    p = rt.db.one("SELECT * FROM bl_posts WHERE id=?", (w["post_id"],))
    assert p["origin"] == "team"
    for a in [x for x in rt.blog.asks(team=True) if x["kind"] == "naver"]:      # 자동 보강 요청이 열렸으면 닫아 둔다
        rt.blog.cancel(a["id"])
    rt.db.x("UPDATE bl_posts SET level='pass', chk=? WHERE id=?", (json.dumps({"level": "pass", "flags": []}), p["id"]))
    t.call["B"] = fake({"pass": True, "checks": {"rule": True, "voice": True, "title": True, "facts": True}, "comments": [], "summary": "좋습니다", "note": "표는 첫 화면 안에 둔다."})
    assert t.review(rt.db.one("SELECT * FROM tm_work")) == "passed"
    assert rt.db.one("SELECT status FROM bl_posts WHERE id=?", (p["id"],))["status"] in ("approved", "published", "publishing", "failed")
    assert rt.db.one("SELECT text FROM tm_notes")["text"].startswith("표는")
    ev = rt.db.q("SELECT team, kind, cost, detail FROM tm_events WHERE post=?", (p["id"],))
    assert {"draft", "work", "pass", "queue"} <= {e["kind"] for e in ev}
    b = next(e for e in ev if e["team"] == "B" and e["kind"] == "work")
    assert b["cost"] == pytest.approx(1000 * 2.0 / 1e6 + 500 * 10.0 / 1e6) and "resp" in json.loads(b["detail"])
    v = t.view("draft", {"id": w["id"]})
    assert v["work"]["checks"]["facts"] is True and v["events"]
    assert t.compare(30)["team"]["rejected"] == 0
    assert t.trail(p["id"])["origin"] == "team"


def test_review_rewrite_then_reject_goes_to_approval(env):
    rt, _ = env
    t = ready(rt)
    t.save_cfg({"daily": 1, "rounds": 1})
    t.db.set_setting("team_keys", {"B": "k" * 30})
    assert t.research()["picked"] == 1            # 조사팀을 못 부르면 기존 선별 값이 있는 이슈를 점수 순으로
    draft(rt, t)
    w = rt.db.one("SELECT * FROM tm_work")
    pid = w["post_id"]
    for a in [x for x in rt.blog.asks(team=True) if x["kind"] == "naver"]:
        rt.blog.cancel(a["id"])
    bad = {"pass": False, "checks": {"rule": True, "voice": True, "title": True, "facts": False}, "comments": [{"where": "2문단", "say": "금액 출처가 없습니다"}], "summary": "출처 보강 필요"}
    t.call["B"] = fake(bad)
    assert t.review(w) == "rewrite"
    ask = next(a for a in rt.blog.asks(team=True) if a["kind"] == "naver")
    assert "검수팀 의견" in ask["prompt"] and "금액 출처" in ask["prompt"]
    rt.blog.cancel(ask["id"])                      # 작성팀이 고쳐 올린 것으로 친다
    t.track()
    w = rt.db.one("SELECT * FROM tm_work")
    assert w["stage"] == "review" and w["round"] == 2
    assert t.review(w) == "ready"                  # v7.38: 검수 의견은 한 번만 — 고친 원고는 검수팀을 다시 부르지 않고 사장 차례로
    assert rt.db.one("SELECT status FROM bl_posts WHERE id=?", (pid,))["status"] == "pending"      # 저절로 나가지 않는다(사장이 승인)
    assert not rt.db.one("SELECT * FROM tm_docs")


def test_same_topic_is_not_written_twice(env):
    """같은 사건을 다른 말로 골라도 다시 쓰지 않는다. 이미 글이 된 이슈는 조사팀 글감에서 빠진다. 취소된 팀 글감은 기존 블로그 후보로 넘어가지 않는다."""
    rt, _ = env
    t = ready(rt)
    iss = rt.db.one("SELECT * FROM bl_issues WHERE status='accepted' ORDER BY score DESC")
    rt.db.x("INSERT INTO bl_posts(issue_id,keyword,title,status,created,updated) VALUES(?,?,?,?,?,?)",
            (999, "페이코 개인정보 유출 조회", "페이코 개인정보 유출 조회 방법, 606만 명 유출 항목과 대처", "published", t.view("co")["now"], t.view("co")["now"]))
    assert t._dup("페이코 해킹 개인정보 유출 조회", "페이코 해킹 개인정보 유출 조회 방법과 2차 피해 방지 요령")
    assert t._dup("온누리상품권 특별할인", "온누리상품권 10% 특별할인 구매 한도") is None
    assert t.assign({"iss": iss, "keyword": "페이코 해킹 개인정보 유출 조회", "title": "페이코 해킹", "angle": "조회방법", "category": "finance", "why": "", "points": []}) is None
    assert rt.db.one("SELECT stage FROM tm_work")["stage"] == "dropped" and not rt.db.one("SELECT id FROM bl_issues WHERE source='팀'")
    rt.db.x("UPDATE bl_posts SET issue_id=? WHERE issue_id=999", (iss["id"],))
    rt.db.x("DELETE FROM tm_work")
    assert iss["id"] not in [i["id"] for i in t.pool()]
    other = rt.db.one("SELECT * FROM bl_issues WHERE status='accepted' AND id<>?", (iss["id"],))
    wid = t.assign({"iss": other, "keyword": "전기요금 인상 적용일", "title": "전기요금 인상 적용일", "angle": "일정·적용일", "category": "finance", "why": "", "points": []})
    rt.blog.cancel(rt.db.one("SELECT ask_id FROM tm_work WHERE id=?", (wid,))["ask_id"])
    t.track()
    assert rt.db.one("SELECT status FROM bl_issues WHERE source='팀'")["status"] == "rejected"


def test_old_auto_approve_skips_team_posts(env):
    rt, _ = env
    t = ready(rt)
    t.save_cfg({"daily": 1})
    t.db.set_setting("team_keys", {"B": "k" * 30})
    t.research()
    draft(rt, t)
    pid = rt.db.one("SELECT post_id FROM tm_work")["post_id"]
    for a in [x for x in rt.blog.asks(team=True) if x["kind"] == "naver"]:
        rt.blog.cancel(a["id"])
    rt.db.x("UPDATE bl_posts SET level='pass', chk=?, created='2026-01-01T00:00:00' WHERE id=?", (json.dumps({"level": "pass", "flags": []}), pid))
    rt.blog.cfg = lambda _c=rt.blog.cfg(): dict(_c, auto_approve=True)
    assert rt.blog._auto_ok(rt.db.one("SELECT * FROM bl_posts WHERE id=?", (pid,)))      # 기존 자동 승인이라면 승인했을 글
    rt.blog.auto_approve_due()
    assert rt.db.one("SELECT status FROM bl_posts WHERE id=?", (pid,))["status"] == "pending"


def test_caps_keys_orders_and_failures(env):
    rt, _ = env
    t = ready(rt)
    with pytest.raises(ValueError):
        t.set_key("B", "short")
    with pytest.raises(ValueError):
        t.set_key("A", "x" * 40)
    with pytest.raises(ValueError):
        t.save_cfg({"day_cap": 999})
    assert t.view("admin")["keys"]["B"] == "…kkkk"          # 화면에는 끝 4자리만
    t.order("검수팀, 표가 들어간 글은 숫자를 한 번 더 봐 주세요.")
    m = rt.db.one("SELECT * FROM tm_msgs WHERE no IS NOT NULL")
    assert m["no"].startswith("지시 제") and json.loads(m["tos"]) == ["B"]
    assert "숫자를 한 번 더" in t._brief("B") and "B" in json.loads(rt.db.one("SELECT acks FROM tm_msgs WHERE id=?", (m["id"],))["acks"])
    assert "숫자를 한 번 더" not in t._brief("C")
    # 사장 말에는 조사팀·검수팀이 바로 답하고, '회의'라는 말이면 임시 회의가 열린다. 작성팀은 일감 확인 때 답한다
    t.call["B"] = fake({"say": "표가 든 글은 숫자를 원문과 한 번 더 맞춰 보겠습니다."})
    t.call["C"] = fake({"say": "네, 내일 글감은 연말정산 위주로 보겠습니다.", "proposal": None})
    t.order("내일은 연말정산 글 위주로 갑시다")
    said = [(x["who"], x["text"]) for x in rt.db.q("SELECT who, text FROM tm_msgs ORDER BY id")]
    assert ("C", "네, 내일 글감은 연말정산 위주로 보겠습니다.") in said and ("B", "표가 든 글은 숫자를 원문과 한 번 더 맞춰 보겠습니다.") in said
    last = rt.db.one("SELECT * FROM tm_msgs WHERE no IS NOT NULL ORDER BY id DESC")
    assert set(json.loads(last["acks"])) == {"B", "C"}
    d = t.desk()
    assert [x["id"] for x in d["msgs"]][0] == last["id"]
    t.reply("확인했습니다. 다음 원고부터 반영합니다.", msg=last["id"])
    assert "A" in json.loads(rt.db.one("SELECT acks FROM tm_msgs WHERE id=?", (last["id"],))["acks"]) and last["id"] not in [x["id"] for x in t.desk()["msgs"]]
    t.order("회의합시다")
    mt = rt.db.one("SELECT * FROM tm_meet WHERE kind='adhoc'")
    md_ = json.loads(mt["data"])
    assert md_["topic"] == "회의합시다" and [x["team"] for x in md_["talks"]] == ["A", "C", "B"] and md_["talks"][0]["auto"]
    assert t.desk()["meets"][0]["id"] == mt["id"]
    t.reply("표 위치 기준을 정하면 그대로 쓰겠습니다.", meet=mt["id"])
    assert not t.desk()["meets"] and json.loads(rt.db.one("SELECT data FROM tm_meet WHERE id=?", (mt["id"],))["data"])["talks"][-1]["team"] == "A"
    t.meeting("adhoc", "둘째")
    t.meeting("adhoc", "셋째")
    with pytest.raises(ValueError):
        t.meeting("adhoc", "넷째")

    def boom(*a):
        raise RuntimeError("연결 오류 401: bad key")
    t.call["B"] = boom
    with pytest.raises(Off):
        t._llm("B", "s", "u", "검수")
    e = rt.db.one("SELECT * FROM tm_events WHERE ok=0")
    assert "401" in json.loads(e["detail"])["why"] and t.ready("B") == "연결 오류 뒤 쉬는 중"
    t._wait.clear()
    rt.db.x("INSERT INTO tm_events(at,day,team,kind,what,cost) VALUES(?,?,?,?,?,?)", (t.view("co")["now"], t.view("co")["now"][:10], "B", "work", "x", 5.0))
    assert "한도" in t.ready("B")
    with pytest.raises(ValueError):
        t.note_add("S", "남의 사진도 출처만 적으면 쓴다")
    t.note_add("S", "제목은 22자 안쪽으로 쓴다")
    t.rate("B", True, "반려 사유가 분명함")
    assert t.view("people")["people"][1]["good"] == 1
    # 운영 모드 둘을 따로 켜고 끈다. 기존 모드를 끄면 선별 요청·예약 작업 몫이 멈추고, 팀은 그대로다
    rt.db.x("UPDATE bl_asks SET status='cancelled' WHERE kind='triage'")
    rt.db.x("UPDATE bl_issues SET status='new' WHERE id=(SELECT MIN(id) FROM bl_issues)")
    t.mode("solo", False)
    assert rt.blog.ensure_triage() is None and rt.blog.auto_state()["on"] is False and rt.blog.brief()["solo"] is False and t.cfg()["open"]
    t.mode("solo", True)
    assert rt.blog.ensure_triage() and t.view("admin")["solo"] is True
    b = t.badges()
    assert b["log"] == 1 and b["all"] == b["appr"] + b["log"] + b["co"]
    t.view("log")
    assert t.badges()["log"] == 0                   # 오늘 일지를 열면 본 것으로 친다


def test_reports_meeting_and_views(env):
    rt, _ = env
    t = ready(rt)
    t.standup()
    t.report()
    t.call["C"] = fake({"say": "연말정산 검색이 늘 것입니다.", "proposal": {"title": "연말정산 주제 미리 잡기", "why": "1월에 몰림", "note": "마감 있는 제도는 2주 전에 올린다."}})
    t.call["B"] = fake({"say": "제목이 깁니다.", "proposal": None})
    t.weekly()
    meets = t.view("meet")["meets"]
    assert {m["kind"] for m in meets} == {"weekly", "standup"}
    wk = next(m for m in meets if m["kind"] == "weekly")
    assert [x["team"] for x in wk["data"]["talks"]] == ["A", "C", "B"] and wk["no"].startswith("회의록 제")
    d = rt.db.one("SELECT * FROM tm_docs WHERE kind='proposal'")
    t.decide(d["id"], "approve", "좋습니다")
    assert rt.db.one("SELECT text FROM tm_notes WHERE src LIKE '기안%'")["text"].startswith("마감 있는")
    assert t.view("report")["report"]["data"]["teams"][0]["team"] == "A"
    for tab in ("office", "drafts", "appr", "log", "people", "stats", "lib", "admin", "co"):
        assert t.view(tab)["teams"]["A"]["boss"] == "클로드 팀장"
    app = __import__("moa.app", fromlist=["create_app"]).create_app(rt)
    c = app.test_client()
    assert c.get("/api/team/office").status_code in (200, 401)


def test_cost_guards_total_cap_ledger_and_worst_case(env):
    """경비 안전장치(v6.76): 총 한도는 '최악으로 나와도 안 넘을 때만' 부르고, 답을 못 읽어도·못 받아도 비용을 적고, 횟수 한도와 값 바닥이 있다."""
    rt, _ = env
    t = ready(rt)
    now = t.view("co")["now"]
    assert t.cfg()["total_cap"] == 20.0 and t.LIMITS["total_cap"][1] <= 50
    for bad in ({"total_cap": 500}, {"total_cap": 0}, {"b_in": 0}, {"b_out": 0}, {"c_in": 0}, {"day_cap": 50}):      # 한도를 풀거나 값을 0으로 만들 수 없다
        with pytest.raises(ValueError):
            t.save_cfg(bad)
    # 1) 답이 JSON이 아니어도 받은 만큼은 비용으로 적는다
    t.call["B"] = lambda key, model, system, user: ("이건 JSON이 아님", 2000, 1000)
    with pytest.raises(Off):
        t._llm("B", "s", "u" * 100, "검수")
    e = rt.db.one("SELECT * FROM tm_events WHERE team='B' ORDER BY id DESC")
    assert e["ok"] == 0 and e["cost"] == pytest.approx(2000 * 2.0 / 1e6 + 1000 * 10.0 / 1e6)
    # 2) 답을 못 받았으면(시간 초과) 청구됐다고 보고 최악 비용으로 적는다. 거절(4xx)은 0원
    t._wait.clear()

    def timeout(*a):
        err = RuntimeError("연결 오류: timed out")
        err.maybe_billed = True
        raise err
    t.call["B"] = timeout
    with pytest.raises(Off):
        t._llm("B", "s", "u" * 100, "검수")
    e = rt.db.one("SELECT * FROM tm_events WHERE team='B' ORDER BY id DESC")
    assert e["cost"] == pytest.approx(t.worst("B", "s", "u" * 100)) and "최악" in json.loads(e["detail"])["assumed"]
    t._wait.clear()

    def refused(*a):
        raise RuntimeError("연결 오류 429: no credits")
    t.call["B"] = refused
    with pytest.raises(Off):
        t._llm("B", "s", "u", "검수")
    assert rt.db.one("SELECT cost FROM tm_events WHERE team='B' ORDER BY id DESC")["cost"] == 0
    # 3) 사용량이 안 오면 0원이 아니라 글자 수로 어림한다
    t._wait.clear()
    t.call["C"] = lambda key, model, system, user: ('{"say":"네"}', 0, 0)
    t._llm("C", "sys", "u" * 1000, "답")
    e = rt.db.one("SELECT * FROM tm_events WHERE team='C' ORDER BY id DESC")
    assert e["cost"] > 0 and "어림" in json.loads(e["detail"])["assumed"]
    # 4) 장부: 화면 숫자 = 기록의 합
    c = t.cost()
    total = rt.db.one("SELECT SUM(cost) AS c FROM tm_events")["c"]
    assert c["month"] == pytest.approx(total) and c["check"] and c["cap"] == 20.0 and c["left"] == pytest.approx(20.0 - total)
    assert c["teams"]["B"]["calls_today"] == 3 and c["teams"]["C"]["calls_today"] == 1 and c["teams"]["B"]["tin"] == 2000
    # 5) 총 한도: 남은 돈이 이번 호출의 최악 비용보다 적으면 부르지 않는다(넘긴 뒤에 멈추는 것이 아니라 넘기 전에)
    called = []
    t.call["C"] = lambda *a: called.append(1) or ('{"say":"네"}', 10, 10)
    worst = t.worst("C", "s", "u")
    rt.db.x("INSERT INTO tm_events(at,day,team,kind,what,cost) VALUES(?,?,?,?,?,?)", ("2026-01-01T00:00:00"[:0] + now, now[:10], "B", "work", "채움", 20.0 - total - worst / 2))
    with pytest.raises(Off) as ex:
        t._llm("C", "s", "u", "답")
    assert "총 경비 한도" in str(ex.value) and not called and t.spent(None, True) <= 20.0
    assert "한도" in t.ready("B") or t.spent(None, True) < 20.0
    rt.db.x("DELETE FROM tm_events WHERE what='채움'")
    # 6) 횟수 한도: 하루·한 시간
    for _i in range(t.CALLS_HOUR):
        rt.db.x("INSERT INTO tm_events(at,day,team,kind,what,cost,detail) VALUES(?,?,?,?,?,?,?)", (now, now[:10], "C", "work", "되풀이", 0.0, json.dumps({"req": "x"})))
    assert "한 시간" in t.ready("C")
    with pytest.raises(Off):
        t._llm("C", "s", "u", "답")
    assert not called


def test_cost_alerts_lock_and_provider_caps(env, monkeypatch):
    rt, _ = env
    t = ready(rt)
    now = t.view("co")["now"]
    sent = []
    rt.blog.notify = lambda msg, title, key=None, link=None: sent.append(key)
    t.call["C"] = lambda *a: ('{"say":"네"}', 10, 10)
    for amount in (10.5, 6.0, 3.4):                # 50% → 80% → (99.5%)
        rt.db.x("INSERT INTO tm_events(at,day,team,kind,what,cost) VALUES(?,?,?,?,?,?)", (now, "2026-01-01"[:0] + now[:10], "B", "work", "채움", amount))
        try:
            t._llm("C", "s", "u", "답")
        except Off:
            pass
        t._warn()
    keys = [k for k in sent if k and ":cost:" in k]
    assert [k.rsplit(":", 1)[1] for k in keys] == ["50", "80"] and len(set(keys)) == len(keys)       # 같은 문턱은 한 달에 한 번만
    # 호출하는 동안 자물쇠가 걸려 있다(동시에 두 호출이 한도를 같이 통과하지 못한다)
    rt.db.x("DELETE FROM tm_events WHERE what='채움'")
    seen = []
    t.call["C"] = lambda *a: seen.append(t._lock.locked()) or ('{"say":"네"}', 10, 10)
    t._llm("C", "s", "u", "답")
    assert seen == [True] and not t._lock.locked()
    # 부르는 쪽에도 답 길이 상한을 건다
    bodies = []
    monkeypatch.setattr(type(t), "_post", staticmethod(lambda url, headers, body: bodies.append(body) or (
        {"choices": [{"message": {"content": "{}"}}], "usage": {"prompt_tokens": 1, "completion_tokens": 2}} if "openai" in url
        else {"candidates": [{"content": {"parts": [{"text": "{}"}]}}], "usageMetadata": {"promptTokenCount": 1, "candidatesTokenCount": 2, "thoughtsTokenCount": 3}})))
    assert t._openai("k", "m", "s", "u") == ("{}", 1, 2) and bodies[-1]["max_completion_tokens"] == t.OUT_MAX
    assert t._gemini("k", "m", "s", "u") == ("{}", 1, 5) and bodies[-1]["generationConfig"]["maxOutputTokens"] == t.OUT_MAX      # 생각하는 데 쓴 토큰도 쓰기 값으로 센다


def test_every_api_call_goes_through_the_guard():
    """새 기능이 한도 확인을 건너뛰고 팀을 직접 부르지 못하게: 부르는 곳은 _llm 한 곳뿐이다."""
    import inspect
    import re as _re
    from moa import team as T
    src = inspect.getsource(T)
    assert len(_re.findall(r"self\.call\[", src)) == 1 and "self.call[team](" in inspect.getsource(T.Team._llm)
    assert len(_re.findall(r"self\._openai\(|self\._gemini\(", src)) == 0


def test_connection_trouble_is_said_plainly_and_retry_recovers(env):
    """연결 오류(v6.77): 상대 회사의 영어 문장·주소를 메신저에 내지 않고, 무슨 일인지와 푸는 법을 말하고, '다시 연결'로 바로 되살린다."""
    from moa.team import plain
    rt, _ = env
    t = ready(rt)
    raw = "연결 오류 429: You have no credits remaining. Add credits to continue using the API at https://platform.openai.com/settings/organization/billing/."
    why, fix, link = plain("B", raw)
    assert "충전 잔액" in why and "429" in why and "다시 연결" in fix and link.startswith("https://platform.openai.com/") and "credits" not in why + fix
    assert "키" in plain("C", "연결 오류 401: API key not valid")[0] and "사용 한도" in plain("C", "연결 오류 429: Resource has been exhausted (e.g. check quota).")[0] and "몰려" in plain("B", "연결 오류 429: Rate limit reached")[0]
    assert "답이 오지 않음" in plain("C", "연결 오류: timed out")[0] and "서버" in plain("B", "연결 오류 503: overloaded")[0]

    def no_credit(*a):
        raise RuntimeError(raw)
    t.call["B"] = no_credit
    t.order("검수팀 지금 되나요?")
    t._wait.clear()
    t.order("검수팀 다시 묻습니다")
    said = [m["text"] for m in rt.db.q("SELECT text FROM tm_msgs WHERE who='S'")]
    assert len([x for x in said if "답하지 못합니다" in x]) == 1                      # 같은 말은 하루에 한 번
    assert all("credits" not in x and "http" not in x for x in said) and any("충전 잔액" in x for x in said)
    e = rt.db.one("SELECT * FROM tm_events WHERE team='B' AND kind='fail' ORDER BY id DESC")
    det = json.loads(e["detail"])
    assert det["raw"].startswith("연결 오류 429") and "충전" in det["why"] and e["cost"] == 0        # 원문은 업무일지에만
    v = t.view("office")
    b = [d for d in v["desks"] if d["team"] == "B"][0]
    assert b["down"]["link"].startswith("https://platform.openai.com/") and "충전" in b["why"] and t.view("admin")["down"]["B"]
    # 아직 충전 전: 다시 연결해도 안 된다(쉬는 시간은 건너뛴다)
    r = t.retry("B")
    assert r["retry"]["ok"] is False and "충전" in r["retry"]["why"]
    # 충전 뒤: 다시 연결하면 바로 풀린다
    t.call["B"] = fake({"say": "확인"})
    r = t.retry("B")
    assert r["retry"]["ok"] is True and t.down("B") is None and t.ready("B") == ""
    assert any("다시 연결됐습니다" in m["text"] for m in rt.db.q("SELECT text FROM tm_msgs WHERE who='S'"))
    assert not [d for d in r["desks"] if d["down"]]
    with pytest.raises(ValueError):
        t.retry("A")
    # 예전에 남은 영어 문장도 읽을 말로 바뀐다
    rt.db.x("INSERT INTO tm_msgs(at,who,text) VALUES(?,?,?)", (v["now"], "S", f"검수팀을 지금 부를 수 없습니다({raw})."))
    t._tidy_errors()
    old = rt.db.one("SELECT text FROM tm_msgs ORDER BY id DESC")["text"]
    assert "credits" not in old and "충전 잔액" in old


def test_published_posts_screen(env):
    """발행한 글(v6.78): 팀 글이 기본, 기존·전체로 바꿔 볼 수 있고 네이버 주소가 붙는다."""
    rt, _ = env
    t = ready(rt)
    assert t.view("pub")["rows"] == [] and t.view("pub")["which"] == "team"
    now = t.view("co")["now"]
    for i, (origin, st) in enumerate((("team", "published"), ("solo", "published"), ("team", "approved"), ("team", "pending"))):
        rt.db.x("INSERT INTO bl_posts(title, status, origin, created, updated, published, approved, url) VALUES(?,?,?,?,?,?,?,?)",
                (f"글{i}", st, origin, now, now, now if st == "published" else None, now if st != "pending" else None, f"https://blog.naver.com/x/{i}" if st == "published" else None))
    v = t.view("pub")
    assert [r["title"] for r in v["rows"]] == ["글0"] and v["rows"][0]["url"].endswith("/0") and v["rows"][0]["origin"] == "team"
    assert [w["title"] for w in v["wait"]] == ["글2"] and v["count"] == {"team": 1, "solo": 1}
    assert [r["title"] for r in t.view("pub", {"which": "solo"})["rows"]] == ["글1"] and len(t.view("pub", {"which": "all"})["rows"]) == 2
    assert t.view("pub", {"which": "x"})["which"] == "team"
    # 네이버에 올라갔는지는 글마다 따로 알려 준다(블로그스팟에만 나간 글을 네이버 글처럼 보이지 않게, v6.83)
    assert v["rows"][0]["naver"] == "none" and v["rows"][0]["blog_url"].endswith("/0") and v["rows"][0]["naver_url"] == ""
    pid = v["rows"][0]["id"]
    rt.db.x("UPDATE bl_posts SET naver=? WHERE id=?", (json.dumps({"warn": ["2030년"], "posted": None}), pid))
    r = t.view("pub")["rows"][0]
    assert r["naver"] == "warn" and r["warn"] == ["2030년"] and r["naver_url"] == ""
    rt.db.x("UPDATE bl_posts SET naver=? WHERE id=?", (json.dumps({"warn": [], "posted": now, "url": "https://blog.naver.com/x/9"}), pid))
    r = t.view("pub")["rows"][0]
    assert r["naver"] == "posted" and r["naver_url"].endswith("/9") and r["url"].endswith("/9") and r["warn"] == []


def test_team_posts_get_red_scarf_and_red_frame(env, tmp_path, monkeypatch):
    """블로그(팀) 글 표시(v6.81): 수달 목도리는 빨강, 대표 그림에 빨간 테두리. 기존 블로그 글은 그대로."""
    from PIL import Image
    from moa import blog_cards as BC
    rt, _ = env
    monkeypatch.setattr(BC, "MASCOT_EXTRA", str(tmp_path))
    src = Image.open(BC._mascot_file("other", "png")).convert("RGBA")
    red = BC.red_scarf(src)
    assert red.size == src.size and red.split()[3].tobytes() == src.split()[3].tobytes()          # 모양·투명도는 그대로
    changed = [(a, b) for a, b in zip(src.convert("RGB").getdata(), red.convert("RGB").getdata()) if a != b]
    assert 3000 < len(changed) < src.width * src.height * 0.2                                     # 목도리만 바뀐다(털·배·물건은 그대로)
    assert sum(1 for _, (r, g, b) in changed if r > g + 40 and r > b + 40) > len(changed) * 0.8      # 바뀐 곳은 빨강
    png, gif = BC.mascot_team("finance", "png"), BC.mascot_team("finance", "gif")
    assert png.endswith("gijunred-finance.png") and gif.endswith("gijunred-finance.gif") and BC.mascot_team("finance", "gif") == gif
    g0, g1 = Image.open(BC._mascot_file("finance", "gif")), Image.open(gif)
    assert g1.n_frames == g0.n_frames and g1.size == g0.size
    assert BC.mascot_team("없는갈래", "png").endswith("gijunred-other.png")
    # 테두리와 딱지
    cover = str(tmp_path / "c.png")
    Image.new("RGB", (1200, 1200), (20, 60, 70)).save(cover)
    BC.frame(cover)
    BC.mascot_stamp(cover, "finance", team=True)
    im = Image.open(cover)
    assert im.getpixel((3, 600)) == BC.TEAM_RED and im.getpixel((600, 1196)) == BC.TEAM_RED and im.getpixel((600, 600)) == (20, 60, 70)
    # 발행 조각: 팀 글만 빨간 수달 움짤을 쓴다
    t = ready(rt)
    assert rt.blog.naver_img(1, "gijunred-finance.gif") == gif and rt.blog.naver_img(1, "gijun-finance.gif").endswith("gijun-finance.gif")
    import inspect
    body = inspect.getsource(type(rt.blog).naver_blocks)
    assert 'get("origin") == "team"' in body and "BC.frame(cover)" in body and "mascot_team(mcat, \"gif\") if team else BC.mascot_gif(mcat)" in body


def test_desk_does_not_hand_out_the_same_ask_twice(env):
    """작성팀 예약 작업 셋이 20분마다 번갈아 확인한다(v6.82): 한 번 내준 글감은 25분 동안 다시 내주지 않는다. 그 뒤에도 안 올라왔으면 다시 내준다."""
    rt, _ = env
    t = ready(rt)
    ids = [r["id"] for r in rt.db.q("SELECT id FROM bl_issues WHERE status='accepted' ORDER BY score DESC")][:3]
    words = ["고유가 피해지원금 신청", "연말정산 간소화 일정", "청년 월세 지원 대상"]
    t.call["C"] = fake({"say": "골랐습니다", "picks": [{"issue_id": i, "keyword": w, "title": w + " 정리", "angle": "신청방법", "category": "welfare", "why": "검색이 늘어남", "points": ["대상"]}
                                                 for i, w in zip(ids, words)]})
    t.save_cfg({"daily": 3})
    assert t.research()["picked"] == len(ids) >= 2
    first = [a["id"] for a in t.desk()["asks"]]
    second = [a["id"] for a in t.desk()["asks"]]
    assert first and len(first) <= t.DESK_MAX and not set(first) & set(second)          # 방금 내준 글감은 다시 내주지 않는다
    assert len(first) + len(second) == len(ids) and t.desk()["asks"] == []
    rt.db.set_setting("team_lease", {str(i): "2000-01-01T00:00:00" for i in first})      # 시간이 지나면 다시 내준다
    assert [a["id"] for a in t.desk()["asks"]][:len(first)] == first


def test_unverified_numbers_block_the_pass(env):
    """출처에서 못 찾은 숫자가 남은 글은 검수팀이 좋다고 해도 통과시키지 않는다(v6.83): 네이버 발행이 '숫자 확인'에서 멈추기 때문에 고쳐 쓰게 한다."""
    rt, _ = env
    t = ready(rt)
    ids = [r["id"] for r in rt.db.q("SELECT id FROM bl_issues WHERE status='accepted' ORDER BY score DESC")]
    t.call["C"] = fake({"say": "골랐습니다", "picks": [{"issue_id": ids[0], "keyword": "고유가 피해지원금 신청", "title": "고유가 피해지원금 신청 방법", "angle": "신청방법",
                                                 "category": "welfare", "why": "검색이 늘어남", "points": ["대상"]}]})
    t.save_cfg({"daily": 1})
    t.research()
    draft(rt, t)
    w = rt.db.one("SELECT * FROM tm_work")
    for a in [x for x in rt.blog.asks(team=True) if x["kind"] == "naver"]:
        rt.blog.cancel(a["id"])
    nv = json.loads(rt.db.one("SELECT naver FROM bl_posts WHERE id=?", (w["post_id"],))["naver"] or "{}") or {}
    nv["warn"] = ["2030년", "183만원"]
    rt.db.x("UPDATE bl_posts SET level='pass', chk=?, naver=? WHERE id=?", (json.dumps({"level": "pass", "flags": []}), json.dumps(nv, ensure_ascii=False), w["post_id"]))
    t.call["B"] = fake({"pass": True, "checks": {"rule": True, "voice": True, "title": True, "facts": True}, "comments": [], "summary": "좋습니다", "note": ""})
    assert t.review(rt.db.one("SELECT * FROM tm_work")) == "rewrite"
    assert rt.db.one("SELECT status FROM bl_posts WHERE id=?", (w["post_id"],))["status"] == "pending"
    ask = next(a for a in rt.blog.asks(team=True) if a["kind"] == "naver")
    assert "확인되지 않은 숫자" in ask["prompt"] and "183만원" in ask["prompt"]
    # 팀 글의 고쳐 쓰기 요청과 승인 대기는 기존 블로그 쪽에 섞이지 않는다(v6.85): 화면·모두 지우기·한 번에 승인이 건드리지 못하고, 작성팀 일감으로 간다
    assert ask["id"] not in [a["id"] for a in rt.blog.asks()]
    assert rt.blog.cancel_fixes()["n"] == 0 and rt.db.one("SELECT status FROM bl_asks WHERE id=?", (ask["id"],))["status"] == "open"
    pv = next(p for p in rt.blog.view()["posts"]["pending"] if p["id"] == w["post_id"])      # v7.19: 한 화면에 보이되 '검수 중'(승인 단추 없음)
    assert pv["rv"]["busy"] and pv["rv"]["stage"] == "rewrite" and rt.blog.brief()["pending"] == 0 and rt.blog.brief()["reviewing"] == 1
    assert rt.blog.approve_bulk()["n"] == 0 and rt.db.one("SELECT status FROM bl_posts WHERE id=?", (w["post_id"],))["status"] == "pending"
    d = t.desk()
    assert d["asks"][0]["id"] == ask["id"] and "고칠 점" in d["asks"][0]["prompt"]
    # 사장이 글 화면에서 직접 승인하면(검수 전) 그 사실을 기록에 남기고 검수는 하지 않는다
    rt.blog.cancel(ask["id"])
    t.track()
    assert rt.db.one("SELECT stage, round FROM tm_work WHERE id=?", (w["id"],))["stage"] == "review"
    assert rt.db.one("SELECT what FROM tm_events WHERE post=? ORDER BY id DESC", (w["post_id"],))["what"].startswith("고쳐 쓰기 요청이 취소됨")
    rt.db.x("UPDATE bl_posts SET status='approved', approved=? WHERE id=?", (t.view("co")["now"], w["post_id"]))
    t.track()
    assert rt.db.one("SELECT stage FROM tm_work WHERE id=?", (w["id"],))["stage"] == "passed"
    assert "사장이 직접 승인" in rt.db.one("SELECT what FROM tm_events WHERE post=? AND kind='pass'", (w["post_id"],))["what"]


def test_food_compare_route(env):
    """맛집 비교 정리 글감(v6.84): 조사팀이 지역+업종을 고르고, 가게 이름은 수집해 둔 것만 쓰고, 글은 비교 정리 규칙을 타고, 검수를 통과해도 결재로 간다."""
    from moa import blog_prompts as PR
    rt, _ = env
    t = ready(rt)
    with pytest.raises(ValueError):
        t.save_cfg({"topic": "anything"})
    t.save_cfg({"topic": "food", "daily": 2, "food_gather": True})
    t.food_stores = lambda: [{"area": "가나동", "what": "칼국수", "shops": ["가나칼국수", "다라칼국수", "마바칼국수"]}]
    seen = []
    t.call["C"] = fake({"say": "맛집 글감 두 개 올립니다.", "picks": [
        {"area": "가나동", "what": "칼국수", "shops": ["가나칼국수", "다라칼국수", "지어낸집"], "note": "주차와 단체석", "why": "검색이 꾸준함", "points": ["가격"]},
        {"area": "사아역", "what": "양꼬치", "shops": ["없는집1", "없는집2"], "note": "", "why": "모임 수요", "points": []},
        {"area": "가나동", "what": "칼국수", "shops": [], "note": "", "why": "겹침", "points": []}]}, seen)
    assert t.research()["picked"] == 2
    assert "수집해 둔 가게" in seen[0] and "가나칼국수" in seen[0] and "방문 후기가 아니라" in seen[0]
    iss = rt.db.q("SELECT * FROM bl_issues WHERE source='팀' ORDER BY id")
    assert [i["keyword"] for i in iss] == ["가나동 칼국수", "사아역 양꼬치"] and all(i["category"] == "food" and i["status"] == "drafting" for i in iss)
    assert "가나칼국수, 다라칼국수" in iss[0]["summary"] and "지어낸집" not in iss[0]["summary"]            # 수집해 둔 이름만
    assert "정해 두지 않음" in iss[1]["summary"] and "없는집" not in iss[1]["summary"]                     # 모르는 가게 이름은 버린다
    assert rt.db.one("SELECT COUNT(*) AS n FROM bl_cmp")["n"] == 0                                        # 기존 블로그의 비교 글감과 섞지 않는다
    asks = [a for a in rt.blog.asks(team=True) if a["kind"] == "article"]
    assert len(asks) == 2 and PR.CMP_NOTE in asks[0]["prompt"] and "[비교 글감]" in asks[0]["prompt"] and "조사팀 메모" in asks[0]["prompt"]
    assert not [a for a in rt.blog.asks() if a["kind"] == "article"]
    m = rt.blog.own.meta(iss[0]["id"])
    assert m and m["kind"] == "compare" and m["photos"] == []
    # 뉴스에서 베낀 팀 글감은 내 자료 규칙을 타지 않는다
    nid = rt.db.x("INSERT INTO bl_issues(source,title,link,nkey,fetched,status) VALUES('팀','뉴스','http://x','k1',?, 'drafting')", (t.view("co")["now"],))
    assert rt.blog.own.meta(nid) is None
    # 같은 글감을 다시 고르지 않고, 하나도 못 고르면 두 시간 쉰다
    assert "가나동 칼국수" in t._food_done()
    t.save_cfg({"daily": 5})
    n0 = len(seen)
    assert t.research()["picked"] == 0 and len(seen) == n0 + 1
    assert t.research()["picked"] == 0 and len(seen) == n0 + 1                                            # 쉬는 동안은 부르지 않는다
    # 검수를 통과해도 자동 발행하지 않고 결재로(실제 가게 이름)
    import inspect
    assert 'om["kind"] in ("compare", "usage", "vibe")' in inspect.getsource(type(rt.blog)._auto_ok)
    assert "비교 정리' 글이다" in inspect.getsource(type(t).review)
    assert t.FOOD_WRITE in asks[0]["prompt"] and "같은 생활권" in t.FOOD_WRITE and "과정은 글에 적지 않는다" in t.FOOD_WRITE       # v6.96: 먼 가게끼리 묶지 않고, 작성 과정을 글에 적지 않는다
    assert "[] if is_cmp else" in inspect.getsource(type(rt.blog).naver_blocks)                              # 가게 비교 글에는 무료 사진을 넣지 않는다(불고기 글에 생삼겹살이 대표 그림이 된 일)
    v = t.view("admin")
    assert v["topics"]["food"] and v["cfg"]["topic"] == "food"
    # 끝까지: 초안 → 비교 정리 규칙으로 검사 → 검수 통과 → 자동 발행하지 않고 결재(보류) → 사장이 승인하면 나간다
    ans = json.loads(article_answer(iss[0]["id"]))
    with pytest.raises(ValueError, match="가게 위치"):
        rt.blog.answer(asks[0]["id"], json.dumps(ans, ensure_ascii=False))                                 # v7.04: 가게 위치가 없으면 받지 않는다
    ans["places"] = [{"name": "가나칼국수", "addr": "가나시 가나동 가나로 12"}, {"name": "다라칼국수", "addr": "가나시 가나동 다라길 3"}]
    rt.blog.answer(asks[0]["id"], json.dumps(ans, ensure_ascii=False))
    t.track()
    w = rt.db.one("SELECT * FROM tm_work WHERE issue_id=?", (iss[0]["id"],))
    post = rt.db.one("SELECT * FROM bl_posts WHERE id=?", (w["post_id"],))
    assert w["stage"] == "review" and post["origin"] == "team" and json.loads(post["research"])["own_kind"] == "compare"
    for a2 in [x for x in rt.blog.asks(team=True) if x["kind"] == "naver"]:
        rt.blog.cancel(a2["id"])
    nv = json.loads(post["naver"] or "{}") or {}
    nv["warn"] = []
    rt.db.x("UPDATE bl_posts SET level='pass', chk=?, naver=? WHERE id=?", (json.dumps({"level": "pass", "flags": []}), json.dumps(nv, ensure_ascii=False), post["id"]))
    asked = []
    t.call["B"] = fake({"pass": True, "checks": {"rule": True, "voice": True, "title": True, "facts": True}, "comments": [], "summary": "좋습니다", "note": ""}, asked)
    # v6.97(사용자: "맛집 비교 대문 사진은 무조건 fish.audio에서 관련 있고 퀄리티 있는 사진으로"): 대표 그림이 들어오기 전에는 검수도 승인도 하지 않는다
    t.save_cfg({"art": "0"})                                                                              # 총무의 삽화 스위치를 꺼도 가게 비교 글은 그림이 꼭 있어야 한다
    assert rt.blog.cover_art_must(post) == "칼국수"
    assert t.review(rt.db.one("SELECT * FROM tm_work WHERE id=?", (w["id"],))) is None and not asked
    with pytest.raises(ValueError, match="대표 그림"):
        rt.blog.approve(post["id"])
    assert rt.db.one("SELECT status FROM bl_posts WHERE id=?", (post["id"],))["status"] == "pending"
    st = rt.blog.art_state(post)                                                                          # v7.01: 글 화면에 '삽화 만드는 중'을 보여 준다(읽기만, 횟수를 세지 않는다)
    assert st["state"] == "must" and "만드는 중" in st["msg"] and "승인·발행" in st["msg"] and not rt.db.get_setting("team_art_try")
    todo = t.art_todo()["art"]
    assert [x["post"] for x in todo] == [post["id"]] and "수달 캐릭터가 주인공" in todo[0]["prompt"] and "갓 차려 낸 칼국수" in todo[0]["prompt"] and "가게 간판 없음" in todo[0]["prompt"] and "위쪽 45%" in todo[0]["prompt"] and "활짝 올라간 미소" in todo[0]["prompt"] and "반쯤 감은 눈" in todo[0]["prompt"]
    told = []
    rt.blog.notify = lambda msg, *a, **k: told.append(msg)
    for _ in range(t.ART_TRIES_FOOD - 1):
        assert len(t.art_todo()["art"]) == 1                                                              # 일반 글(2번)보다 더 내준다
    assert t.art_todo()["art"] == [] and len(told) == 1 and "대표 그림을 만들지 못했어요" in told[0]        # 그래도 안 되면 사장에게 한 번 알린다
    assert t.art_todo()["art"] == [] and len(told) == 1
    assert rt.blog.art_state(post)["state"] == "fail" and rt.blog.detail(post["id"])["art_wait"]["state"] == "fail"
    assert t.review(rt.db.one("SELECT * FROM tm_work WHERE id=?", (w["id"],))) is None                    # 그림이 없으면 끝까지 내보내지 않는다
    os.makedirs(os.path.join(rt.blog.ego.dir, "img"), exist_ok=True)
    open(os.path.join(rt.blog.ego.dir, "img", f"p{post['id']}-art1.jpg"), "wb").write(b"x")
    assert t.art_todo()["art"] == [] and rt.blog.art_state(post) is None                                  # 그림이 들어오면 표시도 사라진다
    assert t.review(rt.db.one("SELECT * FROM tm_work WHERE id=?", (w["id"],))) == "ready"              # v7.38: 결재가 아니라 사장 차례(내 차례)
    assert "비교 정리' 글이다" in asked[0] and "가 본 것처럼" in asked[0]
    f0 = json.loads(post["research"])["facts"][0]                                                         # v7.01: 검수팀이 근거 자료(사실 목록)를 실제로 받는다(예전에는 빈 줄만 갔다)
    assert f0["claim"] in asked[0] and f0["source_url"] in asked[0] and "- 없음" not in asked[0]
    assert t._fact_lines({"facts": [{"id": "F1", "claim": "입장료는 3,000원이다", "value": "3,000원", "source_name": "시청", "source_url": "https://x.go.kr/a", "value_found": False}]}) == \
        "- F1 입장료는 3,000원이다 (값: 3,000원) - 출처: 시청 https://x.go.kr/a [출처 페이지에서 이 값을 찾지 못함]"
    assert rt.db.one("SELECT status FROM bl_posts WHERE id=?", (post["id"],))["status"] == "pending"          # 자동으로 나가지 않았다
    assert not rt.db.one("SELECT * FROM tm_docs WHERE kind='reject' AND state='open'")
    assert rt.blog.rv(post["id"])["stage"] == "ready" and not rt.blog.rv(post["id"])["busy"]
    rt.blog.approve(post["id"])
    t.track()
    assert rt.db.one("SELECT stage FROM tm_work WHERE id=?", (w["id"],))["stage"] in ("passed", "published")


def test_food_free_pick_ignores_gather(env):
    """v6.98: 기본은 수집 앱을 보지 않는다(수집해 둔 한 지역만 되풀이해 고르다 막힘). 조사팀은 전국에서 지역·업종만 고르고 가게는 작성팀이 공개 정보로 찾는다."""
    rt, _ = env
    t = ready(rt)
    t.save_cfg({"topic": "food", "daily": 1})
    assert t.cfg()["food_gather"] is False
    t.food_stores = lambda: [{"area": "가나동", "what": "칼국수", "shops": ["가나칼국수", "다라칼국수"]}]
    seen = []
    t.call["C"] = fake({"say": "", "picks": [{"area": "사아역", "what": "양꼬치", "shops": ["가나칼국수", "다라칼국수"], "note": "", "why": "모임 수요", "points": []}]}, seen)
    assert t.research()["picked"] == 1
    assert "수집해 둔 가게" not in seen[0] and "가나칼국수" not in seen[0] and "전국에서 고른다" in seen[0]
    iss = rt.db.one("SELECT * FROM bl_issues WHERE source='팀'")
    assert iss["keyword"] == "사아역 양꼬치" and "가나칼국수" not in iss["summary"]
    ask = [a for a in rt.blog.asks(team=True) if a["kind"] == "article"][0]
    assert "■ 수집 자료" not in ask["prompt"]
    t.save_cfg({"food_gather": "0"})
    assert t.cfg()["food_gather"] is False


def test_topic_both_splits_the_day(env):
    rt, _ = env
    t = ready(rt)
    t.save_cfg({"topic": "both", "daily": 2})
    t.food_stores = lambda: []
    ids = [r["id"] for r in rt.db.q("SELECT id FROM bl_issues WHERE status='accepted' ORDER BY score DESC")]

    def c(key, model, system, user):
        if "맛집" in user:
            return json.dumps({"say": "", "picks": [{"area": "가나동", "what": "국밥", "shops": [], "note": "", "why": "x", "points": []}, {"area": "다라동", "what": "초밥", "shops": [], "note": "", "why": "x", "points": []}]}), 100, 100
        return json.dumps({"say": "", "picks": [{"issue_id": ids[0], "keyword": "고유가 피해지원금 신청", "title": "고유가 피해지원금 신청 방법", "angle": "신청방법", "category": "welfare", "why": "x", "points": []}]}), 100, 100
    t.call["C"] = c
    assert t.research()["picked"] == 2
    links = [r["link"] for r in rt.db.q("SELECT link FROM bl_issues WHERE source='팀' ORDER BY id")]
    assert len(links) == 2 and sum(1 for x in links if x.startswith("team:compare:")) == 1                 # 맛집 1 + 생활 이슈 1


def test_team_uses_what_the_gather_app_collected(env):
    """수집 앱 자료 활용(v6.86): 조사팀은 가게 정보·모은 글 수를 보고 고르고, 비워 두면 모은 글이 많은 가게로 채우고, 작성팀 요청문에 가게 정보·되풀이된 말·모은 글 주소가 참고로 붙는다."""
    rt, _ = env
    t = ready(rt)
    g = rt.gather
    jid = g.add({"kind": "auto", "cfg": {"sector": "food", "picks": ["korean/불고기"], "regions": [{"sido": "서울", "sub": "강남구"}], "per": 2, "stores": 3, "every": 12}})["id"]
    tk = g.auto.targets(g._job(jid))[0]
    sid = {}
    for i, (name, visit) in enumerate((("가집", 120), ("나집", 3400), ("다집", 50))):
        sid[name] = rt.db.x("INSERT INTO ga_stores(job_id,tkey,kind,name,cat,addr,rank,visit,blogn,found_ts) VALUES(?,?,?,?,?,?,?,?,?,?)", (jid, tk["key"], "store", name, "한식", f"서울 강남구 가나로 {i + 1}", i, visit, 10, "t"))
    for i in range(4):                             # 나집: 글 4편(주차가 4편에 나옴), 가집: 글 1편
        d = {"title": f"나집 글 {i}", "link": f"https://blog.example/n/{i}", "sid": sid["나집"], "store": "나집", "body": "주차는 건물 뒤에 됩니다. 예약은 전화로." if i < 3 else "주차 가능"}
        rt.db.x("INSERT INTO ga_rows(job_id,key,data,first_run,last_run,first_ts,last_ts) VALUES(?,?,?,1,1,'t','t')", (jid, f"n{i}", json.dumps(d, ensure_ascii=False)))
    rt.db.x("INSERT INTO ga_rows(job_id,key,data,first_run,last_run,first_ts,last_ts) VALUES(?,?,?,1,1,'t','t')", (jid, "g0", json.dumps({"title": "가집 글", "link": "https://blog.example/g/0", "sid": sid["가집"], "body": "x"})))
    bad = rt.db.x("INSERT INTO ga_jobs(name, kind, cfg, sched, created) VALUES('깨진 것', 'auto', ?, '{}', 't')", (json.dumps({"sector": "food"}),))      # 못 읽는 자동수집이 있어도 나머지는 본다
    fs = t.food_stores()
    assert bad and len(fs) == 1 and fs[0]["what"] == "불고기" and fs[0]["shops"] == ["나집", "가집", "다집"]          # 모은 글이 많은 순서
    info = fs[0]["info"]["나집"]
    assert info["posts"] == 4 and info["said"] == {"주차": 4, "예약": 3} and info["visit"] == 3400 and len(info["links"]) == 4
    tid = g.add({"kind": "topic", "cfg": {"query": "강남 불고기 점심"}})["id"] if False else rt.db.x("INSERT INTO ga_jobs(name, kind, cfg, sched, created) VALUES('강남 불고기 점심', 'topic', '{}', '{}', 't')")
    rt.db.x("INSERT INTO ga_rows(job_id,key,data,first_run,last_run,first_ts,last_ts) VALUES(?,?,?,1,1,'t','t')", (tid, "t0", json.dumps({"title": "강남 불고기 점심 특선 모음", "link": "https://blog.example/t/0"})))
    assert t.gather_topics()[0]["name"] == "강남 불고기 점심" and t.gather_refs("강남 불고기")[0]["link"].endswith("/t/0") and t.gather_refs("없는 낱말 조합") == []
    t.save_cfg({"topic": "food", "daily": 1, "food_gather": True})
    seen = []
    t.call["C"] = fake({"say": "", "picks": [{"area": fs[0]["area"], "what": "불고기", "shops": [], "note": "주차", "why": "수집 글이 많음", "points": []}]}, seen)
    assert t.research()["picked"] == 1
    assert "나집(리뷰 3,400 · 수집 글 4편)" in seen[0] and "수집해 둔 주제" in seen[0] and "강남 불고기 점심 (글 1편)" in seen[0]
    iss = rt.db.one("SELECT * FROM bl_issues WHERE source='팀'")
    assert "견줄 가게: 나집, 가집, 다집" in iss["summary"]                                                   # 조사팀이 비워 둬도 수집해 둔 가게로 채운다
    pr = next(a for a in rt.blog.asks(team=True) if a["kind"] == "article")["prompt"]
    assert "■ 수집 자료" in pr and "[나집] 분류 한식 · 주소 서울 강남구 가나로 2 · 방문자 리뷰 3,400건" in pr and "여러 글(3편 이상)에 나온 말: 주차(4편), 예약(3편)" in pr
    assert "https://blog.example/n/3" in pr and "문장을 옮기지 않고" in pr and "남의 사진은 쓰지 않는다" in pr


def test_team_posts_get_one_fish_art(env, tmp_path):
    """팀 글 대표 삽화(v6.87): 작성팀 예약 작업에 삽화 만들 글을 내주고(글마다 두 번까지), 삽화가 들어올 때까지 검수를 잠깐 미룬다. 끄면 기다리지 않는다."""
    rt, _ = env
    t = ready(rt)
    assert t.cfg()["art"] is True
    ids = [r["id"] for r in rt.db.q("SELECT id FROM bl_issues WHERE status='accepted' ORDER BY score DESC")]
    t.call["C"] = fake({"say": "", "picks": [{"issue_id": ids[0], "keyword": "고유가 피해지원금 신청", "title": "고유가 피해지원금 신청 방법", "angle": "신청방법", "category": "welfare", "why": "x", "points": []}]})
    t.save_cfg({"daily": 1})
    t.research()
    draft(rt, t)
    w = rt.db.one("SELECT * FROM tm_work")
    for a in [x for x in rt.blog.asks(team=True) if x["kind"] == "naver"]:
        rt.blog.cancel(a["id"])
    nv = json.loads(rt.db.one("SELECT naver FROM bl_posts WHERE id=?", (w["post_id"],))["naver"] or "{}") or {}
    nv.update(art=["주유소 앞에서 영수증을 보는 사람, 납작한 일러스트"], warn=[])
    rt.db.x("UPDATE bl_posts SET level='pass', chk=?, naver=? WHERE id=?", (json.dumps({"level": "pass", "flags": []}), json.dumps(nv, ensure_ascii=False), w["post_id"]))
    calls = []
    t.call["B"] = fake({"pass": True, "checks": {"rule": True, "voice": True, "title": True, "facts": True}, "comments": [], "summary": "좋습니다", "note": ""}, calls)
    assert t.review(rt.db.one("SELECT * FROM tm_work")) is None and not calls                      # 삽화를 기다린다(검수팀을 부르지 않는다)
    assert t.view("draft", {"id": w["id"]})["art"] == "wait"
    todo = t.art_todo()["art"]
    assert [x["post"] for x in todo] == [w["post_id"]] and "주유소" in todo[0]["prompt"] and "실제 인물" in todo[0]["prompt"]
    assert len(t.art_todo()["art"]) == 1 and t.art_todo()["art"] == []                              # 두 번까지만 내준다
    assert t.review(rt.db.one("SELECT * FROM tm_work")) == "passed" and calls                      # 두 번 내줬는데 안 들어왔으면 더 기다리지 않는다
    # 삽화가 들어온 글은 다시 내주지 않는다. 끄면 내주지도 기다리지도 않는다
    rt.db.set_setting("team_art_try", {})
    rt.db.x("UPDATE bl_posts SET status='pending' WHERE id=?", (w["post_id"],))
    os.makedirs(os.path.join(rt.blog.ego.dir, "img"), exist_ok=True)
    open(os.path.join(rt.blog.ego.dir, "img", f"p{w['post_id']}-art1.jpg"), "wb").write(b"x")
    assert t.art_todo()["art"] == [] and t.view("draft", {"id": w["id"]})["art"] == "done"
    os.remove(os.path.join(rt.blog.ego.dir, "img", f"p{w['post_id']}-art1.jpg"))
    rt.db.x("UPDATE bl_posts SET status='approved' WHERE id=?", (w["post_id"],))
    assert t.art_todo()["art"] == []                                                                # 승인된 글은 곧 나가므로 내주지 않는다
    rt.db.x("UPDATE bl_posts SET status='pending' WHERE id=?", (w["post_id"],))
    open(os.path.join(rt.blog.ego.dir, "img", f"p{w['post_id']}-art1.jpg"), "wb").write(b"x")
    os.remove(os.path.join(rt.blog.ego.dir, "img", f"p{w['post_id']}-art1.jpg"))
    t.save_cfg({"art": "0"})
    assert t.cfg()["art"] is False and t.art_todo()["art"] == [] and t._art_waiting(rt.db.one("SELECT * FROM bl_posts WHERE id=?", (w["post_id"],))) is False
    t.power(False)
    assert t.art_todo() == {"open": False, "art": []}


def test_cover_text_has_no_missing_glyph_boxes():
    """대표 그림 글자(v6.89): 제목 글꼴에 없는 가운뎃점 같은 글자가 네모로 찍히지 않게 바꾼다. 있는 글꼴에서는 그대로 둔다."""
    from moa import blog_art as BA
    for kind in ("black", "do", "jua"):
        f = BA.font(kind, 100)
        if not f:
            continue
        none = bytes(f.getmask("\uffff"))
        out = BA.safe_text("위치·일정 확인", f)
        assert out == "위치 일정 확인" and all(bytes(f.getmask(ch)) != none for ch in out if not ch.isspace())
        assert BA.safe_text("가격—비교 2~3곳", f) == "가격-비교 2~3곳" and BA.safe_text("한글 ABC 123 %", f) == "한글 ABC 123 %"
    f = BA.font("serif", 100)
    if f:
        assert BA.safe_text("위치·일정 확인", f) == "위치·일정 확인"
    assert BA.safe_text("", None) == "" and BA.safe_text("가·나", None) == "가·나"


def test_food_posts_pick_a_mascot_by_cuisine(env, tmp_path, monkeypatch):
    """맛집 업종별 캐릭터(v6.90): 그림과 움짤이 둘 다 있는 업종만 쓰고, 없으면 숟가락·포크 그대로. 다른 갈래 글에는 쓰지 않는다. 팀 글은 그 그림의 빨간 목도리판."""
    import shutil
    from moa import blog_cards as BC
    rt, _ = env
    monkeypatch.setattr(BC, "MASCOT_EXTRA", str(tmp_path))
    assert len(BC.FOOD_KINDS) == 10 and len({k for k, _, _, _ in BC.FOOD_KINDS}) == 10 and all(re.fullmatch(r"food_[a-z]{3,12}", k) for k, _, _, _ in BC.FOOD_KINDS)
    assert BC.mascot_pick("food", "가나동 양꼬치 3곳 비교") == "food"                               # 아직 그림이 없으면 그대로
    for k in ("food_meat", "food_noodle", "food_sea"):
        shutil.copy(BC._mascot_file("food", "png"), tmp_path / f"gijun-{k}.png")
        shutil.copy(BC._mascot_file("food", "gif"), tmp_path / f"gijun-{k}.gif")
    pick = lambda t: BC.mascot_pick("food", t)      # noqa: E731
    assert pick("가나동 양꼬치 3곳 비교") == "food_meat" and pick("다라역 칼국수 맛집") == "food_noodle" and pick("해물칼국수 3곳") == "food_sea"
    assert pick("마바동 횟집 비교") == "food_sea" and pick("탕수육 맛집") == "food" and pick("회식 장소 추천") == "food" and pick("마라탕 3곳") == "food_noodle"      # 중식 그림이 아직 없으면 다음으로 맞는 것
    assert pick("사아동 카페 3곳") == "food"                                                        # 카페 그림은 아직 없다
    for k in ("food_china", "food_pizza", "food_pub", "food_dessert", "food_cafe", "food_korean", "food_chicken"):
        shutil.copy(BC._mascot_file("food", "png"), tmp_path / f"gijun-{k}.png")
        shutil.copy(BC._mascot_file("food", "gif"), tmp_path / f"gijun-{k}.gif")
    for text, key in (("마라탕 맛집 3곳", "food_china"), ("가나동 짬뽕 비교", "food_china"), ("해물짬뽕 3곳", "food_sea"), ("다라역 파스타 3곳", "food_pizza"), ("수제버거 비교", "food_pizza"),
                      ("마바동 이자카야 3곳", "food_pub"), ("치킨 호프 비교", "food_chicken"), ("사아동 카페 케이크", "food_dessert"), ("사아동 카페 3곳", "food_cafe"),
                      ("한우 한정식 3곳", "food_korean"), ("기사식당 백반 비교", "food_korean"), ("갈비탕 3곳", "food_noodle"), ("닭갈비 3곳", "food_meat"), ("탕수육 맛집", "food_china")):
        assert pick(text) == key, text
    assert BC.mascot_pick("tax", "양꼬치 세금") == "tax" and BC.mascot_pick(None, "양꼬치") is None
    assert BC.mascot_gif("food_meat").endswith("gijun-food_meat.gif") and BC.mascot_team("food_meat", "png").endswith("gijunred-food_meat.png")
    st = rt.blog.mascot_state()
    todo = {x["key"]: x for x in st["todo"]}
    assert todo == {} or "food_meat" not in todo
    assert rt.blog.naver_img(1, "gijunred-food_meat.gif").endswith("gijunred-food_meat.gif")


def test_section_headings_become_banners(env, tmp_path, monkeypatch):
    """소제목 띠(v6.92): 번호·큰 글·작은 캐릭터가 든 그림으로 바꾸고 '|' 뒤 풀이는 글자로 남긴다. 끄면 예전 글자 소제목. 팀 글은 빨간 띠·빨간 목도리."""
    from PIL import Image
    from moa import blog_art as BA, blog_cards as BC, blog_render as R
    rt, _ = env
    monkeypatch.setattr(BC, "MASCOT_EXTRA", str(tmp_path))
    assert BA.split_heading("3. 완공 일정 | 하남드림 2030년 목표, 판교·죽전은 미발표") == ("3", "완공 일정", "하남드림 2030년 목표, 판교·죽전은 미발표")
    assert BA.split_heading("위치와 교통") == ("", "위치와 교통", "") and BA.split_heading("2) 가게별 정리: 세 곳의 차이") == ("2", "가게별 정리", "세 곳의 차이")
    f = BA.heading(str(tmp_path / "h.png"), "2. 신청 대상과 소득 기준을 확인하는 방법을 아주 길게 풀어 쓴 소제목입니다", 3, BC._mascot_file("other", "png"))
    assert f and Image.open(f).size == (1200, 240)
    assert BA.heading(str(tmp_path / "x.png"), "", 1) is None
    red = BA.heading(str(tmp_path / "r.png"), "1. 위치", 2, None, BC.TEAM_RED)
    assert Image.open(red).getpixel((6, 120)) == BC.TEAM_RED                                       # 팀 글은 빨간 띠
    # 자세 그림: 받아 둔 것만 차례에 들어간다. 팀 글은 빨간 목도리판
    assert [os.path.basename(x) for x in BC.head_mascots("tax")] == ["gijun-tax.png"]
    Image.open(BC._mascot_file("other", "png")).save(tmp_path / "gijun-pose_point.png")
    assert [os.path.basename(x) for x in BC.head_mascots("tax")] == ["gijun-tax.png", "gijun-pose_point.png"]
    assert [os.path.basename(x) for x in BC.head_mascots("tax", team=True)] == ["gijunred-tax.png", "gijunred-pose_point.png"]
    with pytest.raises(ValueError):
        rt.blog.mascot_pose("food", "https://platform.r2.fish.audio/tasks/2026-12-09/" + "ab" * 16 + "/0.jpg")
    assert [x["key"] for x in rt.blog.mascot_state()["poses"]] == [k for k, _ in BC.POSES] and rt.blog.mascot_state()["poses"][0]["have"] is True
    # 글 조각: 띠 그림 → (풀이 글자) → 본문
    n = {"title": "t", "intro": ["요약"], "sections": [{"heading": "위치 | 네 곳의 자리", "lines": ["첫 줄입니다."]}, {"heading": "일정", "lines": ["둘째 줄입니다."]}],
         "checklist_title": "가기 전 확인", "checklist": ["하나"], "faq": [{"q": "언제?", "a": "곧."}], "outro": "끝."}
    old = R.naver_blocks(n, "")
    assert not [b for b in old if "img" in b] and "▌ 1. 위치" in "".join(b.get("html", "") for b in old)
    heads = {"s0": "/x/p1-h1.png", "s1": "/x/p1-h2.png", "check": "/x/p1-hcheck.png", "faq": "/x/p1-hfaq.png"}
    new = R.naver_blocks(n, "", extra={"heads": heads})
    seq = [os.path.basename(b["img"]) if "img" in b else "T" for b in new]
    assert seq == ["T", "p1-h1.png", "T", "p1-h2.png", "T", "p1-hcheck.png", "T", "p1-hfaq.png", "T"]
    html = "".join(b.get("html", "") for b in new)
    assert "▌" not in html and "네 곳의 자리" in html and "Q. 언제?" in html and "☑ 하나" in html
    assert "■ 1. 위치 | 네 곳의 자리" in "\n".join(b.get("text", "") for b in new)                 # 글자판에는 소제목이 그대로 남는다
    assert rt.blog.cfg()["head_art"] is True and rt.blog.save_cfg({"head_art": False})["head_art"] is False if hasattr(rt.blog, "save_cfg") else True


def test_real_post_gets_heading_banners(env):
    rt, _ = env
    t = ready(rt)
    ids = [r["id"] for r in rt.db.q("SELECT id FROM bl_issues WHERE status='accepted' ORDER BY score DESC")]
    t.call["C"] = fake({"say": "", "picks": [{"issue_id": ids[0], "keyword": "고유가 피해지원금 신청", "title": "고유가 피해지원금 신청 방법", "angle": "신청방법", "category": "welfare", "why": "x", "points": []}]})
    t.save_cfg({"daily": 1})
    t.research()
    draft(rt, t)
    p = rt.db.one("SELECT * FROM bl_posts ORDER BY id DESC")
    nv = {"title": p["title"], "intro": ["소득 하위 70% 가구가 대상입니다."], "sections": [{"heading": "대상 | 누가 받나", "lines": ["소득 하위 70% 가구입니다."]}, {"heading": "신청 방법", "lines": ["12월 15일부터 신청합니다."]},
                                                                                   {"heading": "지급일", "lines": ["확인 필요."]}],
          "checklist_title": "신청 전 확인", "checklist": ["신분증"], "faq": [{"q": "언제?", "a": "12월."}], "outro": "끝.", "warn": [], "art": []}
    blocks = rt.blog.naver_blocks(p["id"], nv, p, "#태그", "지원금")
    imgs = [os.path.basename(b["img"]) for b in blocks if "img" in b]
    hs = [x for x in imgs if x.startswith(f"p{p['id']}-h")]
    assert len(hs) >= len(nv["sections"]) and f"p{p['id']}-h1.png" in hs and all(os.path.isfile(b["img"]) for b in blocks if "img" in b and "-h" in b["img"])
    assert "▌ 1." not in "".join(b.get("html", "") for b in blocks)
    assert rt.blog.naver_img(p["id"], f"p{p['id']}-h1.png").endswith("-h1.png")
    rt.blog.save_cfg({"head_art": False})
    blocks = rt.blog.naver_blocks(p["id"], nv, p, "#태그", "지원금")
    assert not [b for b in blocks if "img" in b and "-h1.png" in b["img"]] and "▌ 1." in "".join(b.get("html", "") for b in blocks)


def test_card_template_sets(env, tmp_path, monkeypatch):
    """카드 꾸밈 그림 10세트(v6.93): 대표 그림 테마와 하나씩 짝. 그림이 있으면 카드 귀퉁이에 깔리고 가운데(글자 자리)는 종이색 그대로, 없으면 민무늬."""
    from PIL import Image
    from moa import blog_art as BA, blog_cards as BC
    rt, _ = env
    monkeypatch.setattr(BC, "CARD_BG_DIR", str(tmp_path))
    assert [k for k, _ in BC.CARD_SETS] == [t["name"] for t in BA.THEMES] and len(BC.CARD_SETS) == 10
    st = rt.blog.cardbg_state()["sets"]
    assert len(st) == 10 and not any(x["have"] for x in st) and "글자, 숫자, 로고" in st[0]["prompt"] and "{장식}" not in st[0]["prompt"]
    with pytest.raises(ValueError):
        rt.blog.cardbg_add("nope", "https://platform.r2.fish.audio/tasks/2026-12-09/" + "ab" * 16 + "/0.jpg")
    from moa import blog_kit as K
    seed = next(i for i in range(20) if BA.theme(i)["name"] == "forest")
    BC.use_theme(seed)
    assert BC.CARD.get("bg") is None and BC.CARD["set"] == "forest"
    if not K.Pen().ok:                                                                             # 글꼴이 없는 곳에서는 그리지 않는다
        return
    plain = K.Pen().open(600, 400).im
    assert len(plain.getcolors(16) or []) == 1                                                     # 그림이 없으면 민무늬 종이
    art = Image.new("RGB", (1500, 1000), (246, 244, 236))
    for xy in ((0, 0), (1200, 0), (0, 700), (1200, 700)):
        art.paste(Image.new("RGB", (300, 300), (200, 30, 30)), xy)
    art.save(tmp_path / "forest.jpg")
    BC.use_theme(seed)
    assert BC.CARD["bg"].endswith("forest.jpg")
    im = K.Pen().open(600, 400).im                                                                 # 두 배로 그린다(1200×800)
    near = lambda xy: all(abs(v - w) <= 4 for v, w in zip(im.getpixel(xy), (246, 244, 236)))      # noqa: E731
    assert im.size == (1200, 800) and near((600, 400)) and near((600, 60))                         # 가운데와 제목 자리는 그림의 종이색
    for xy in ((4, 4), (1195, 4), (4, 795), (1195, 795)):
        r, g, b = im.getpixel(xy)
        assert r > 150 and g < 90                                                                  # 네 귀퉁이에는 그림이 또렷하게
    f = BC.table(str(tmp_path / "t.png"), "한눈에 보기", [["계획", "제5차"], ["공개", "12월 8일"], ["확정", "연내"]])
    assert f and os.path.isfile(f)
    BC.use_theme(seed + 1)
    assert BC.CARD.get("bg") is None                                                               # 다른 테마에는 그 그림을 쓰지 않는다


def test_card_kit_ten_looks(env, tmp_path, monkeypatch):
    """카드 세트 10벌(v6.95, 사용자: "카드 본체까지 세트마다 다르게, 한 번 할 때 확실히"): 세트마다 제목 꾸밈·칸·딱지·점·체크·표가 다르고,
    일곱 가지 카드와 그래프가 모든 세트에서 그려진다. 글자는 직접 그린다(그림 생성기에 맡기지 않는다)."""
    from PIL import Image, ImageChops
    from moa import blog_art as BA, blog_cards as BC, blog_flow as BF, blog_kit as K
    monkeypatch.setattr(BC, "CARD_BG_DIR", str(tmp_path / "none"))
    monkeypatch.setitem(BC.CARD, "style", "kit")              # v7.66 뒤로는 앱 화면 수준 카드(blog_dash)가 먼저다. 이 시험은 그 대비용으로 남긴 예전 세트를 본다
    names = [t["name"] for t in BA.THEMES]
    assert list(K.SETS) == names and set(K.TITLES) == set(names) and len({f.__name__ for f in K.TITLES.values()}) == 10
    need = {"font", "paper", "head", "acc", "soft", "ink", "hot", "line", "sheet", "panel", "cap", "badge", "bfill", "bfg", "bullet", "bcol", "check", "bar", "table"}
    assert all(need <= set(st) for st in K.SETS.values())
    assert len({str(st["panel"]) for st in K.SETS.values()}) == 10 and len({str(st["table"]) for st in K.SETS.values()}) == 10      # 칸·표 모양이 세트마다 다르다
    assert len({st["badge"] for st in K.SETS.values()}) >= 9 and len({st["bullet"] for st in K.SETS.values()}) >= 8
    assert len({(st["head"], st["acc"]) for st in K.SETS.values()}) == 10
    assert all(st["font"] in BA.DISPLAY for st in K.SETS.values())
    src = open(K.__file__, encoding="utf-8").read()
    assert "ai." not in src and "http" not in src                                                  # 그리는 데 AI·바깥 호출이 없다
    if not K.Pen().ok:
        return
    made = {}
    for seed in range(10):
        BC.use_theme(seed)
        name, pre = BC.CARD["set"], str(tmp_path / f"s{seed}")
        files = [BC.table(pre + "t.png", "한눈에 보기", [["대상", "만 19~34세"], ["금액", "월 20만 원"], ["기한", "12월 31일"]]),
                 BC.checklist(pre + "c.png", "준비물", ["신분증", "통장 사본", "임대차계약서"]),
                 BC.key3(pre + "k.png", "핵심", [{"title": "대상", "points": ["청년"]}, {"title": "금액", "points": ["월 20만 원", "최대 12달"]}, {"title": "기한", "points": []}]),
                 BC.onepage(pre + "o.png", "한 장 정리", [{"name": f"항목 {i}", "big": f"{i}0만 원", "lines": ["첫 줄", "둘째 줄"]} for i in range(1, 6)], {"label": "합계", "value": "150만 원", "note": "조건 확인"}),
                 BC.compare(pre + "m.png", "한눈에 비교", ["구분", "가", "나", "다"], [["값", "1", "2", "3"], ["기한", "1월", "2월", "3월"]]),
                 BC.oneline(pre + "1.png", "신청은 12월 31일까지"),
                 BC.bars(pre + "b.png", "달마다", ["1월", "2월", "3월"], [3, 0, 5], "회"),
                 BF.flow(pre + "f.png", "신청 흐름도", "순서대로", [{"title": f"단계 {i}", "desc": "확인", "icon": ic} for i, ic in enumerate(BF.ICONS[:4], 1)])]
        assert all(f and os.path.isfile(f) for f in files), name
        assert all(Image.open(f).size[0] == 1200 for f in files) and Image.open(files[-1]).size == (1200, 880)
        made[name] = files
    assert set(made) == set(names)                                                                 # 글 번호 열 개가 세트 열 개를 고루 쓴다
    a, b = Image.open(made["navy"][0]).convert("RGB"), Image.open(made["paper"][0]).convert("RGB")
    assert a.size != b.size or ImageChops.difference(a, b).getbbox()                               # 같은 내용이라도 세트가 다르면 그림이 다르다
    long = BC.key3(str(tmp_path / "long.png"), "아주 긴 제목이 들어와도 두 줄로 나눠서 제목 자리 안에 넣는다는 것을 확인", [{"title": "가" * 40, "points": ["나" * 90] * 3}] * 3)
    assert long and Image.open(long).size[1] > 600                                                 # 글이 길면 카드가 길어진다(잘라 버리지 않는다)
    BC.CARD["set"] = "없는 세트"
    assert K.Pen().name == K.DEFAULT                                                               # 세트를 모르면 기본 세트



DART_DOC = ("<DOCUMENT><TITLE>현금ㆍ현물배당 결정</TITLE><TABLE><TR><TD>1주당 배당금(원)</TD><TD>보통주식</TD><TD>361</TD></TR><TR><TD>배당기준일</TD><TD>2026-12-31</TD></TR>"
            "<TR><TD>배당금지급 예정일자</TD><TD>2027-04-15</TD></TR><TR><TD>비고</TD><TD>소득 하위 70% 15만 원 12월 15일~12월 31일</TD></TR></TABLE>"
            + "<P>이 공시는 시험용 원문이다. 주주총회 승인 과정에서 바뀔 수 있다.</P>" * 3 + "</DOCUMENT>")


def dart_on(rt, rows, doc=DART_DOC):
    calls = []

    def get(params):
        calls.append(params)
        return {"status": "000", "list": rows if params["pblntf_ty"] == "I" else [], "total_page": 1}
    rt.settings.update({"dart": {"api_key": "k" * 40}})
    rt.dart._get, rt.dart._get_doc, rt.dart._sat = get, (lambda params: doc.encode("utf-8")), 0.0
    return calls


def test_stock_schedule_route(env):
    """증권 일정·공시 정리 글감(v6.96, 사용자: "일단 그렇게 한번 해보자"): 전자공시의 일정 공시만 글감이 되고, 전망·권유 말은 글감·원고 어디에도 못 들어가고,
    숫자는 공시 원문으로 대조하고, 검수를 통과해도 자동으로 나가지 않고 결재로 간다."""
    from moa import dart as D
    rt, _ = env
    t = ready(rt)
    with pytest.raises(ValueError):
        t.save_cfg({"topic": "stock"})                                                                      # 전자공시 키가 없으면 고를 수 없다
    assert t.research_stock(1) == {"picked": 0}
    row = lambda no, corp, code, report, dt: {"rcept_no": no, "corp_name": corp, "stock_code": code, "corp_cls": "Y" if code else "E", "report_nm": report, "rcept_dt": dt}      # noqa: E731
    calls = dart_on(rt, [row("20261209000111", "가나전자", "000111", "현금ㆍ현물배당결정", "20261209"), row("20261208000222", "다라바이오", "", "증권신고서(지분증권)", "20261208"),
                         row("20261209000444", "가나전자", "000111", "단일판매ㆍ공급계약체결", "20261209"), row("20261207000333", "가나전자", "000111", "[기재정정]현금ㆍ현물배당결정", "20261207")])
    sch = rt.dart.schedule()
    assert [(x["corp"], x["kind"]) for x in sch] == [("가나전자", "dividend"), ("다라바이오", "ipo"), ("가나전자", "dividend")] and sch[0]["url"] == D.VIEW + "20261209000111"
    assert {(c["pblntf_ty"], c.get("corp_cls"), c.get("pblntf_detail_ty")) for c in calls} == {("I", "Y", None), ("B", "Y", None), ("C", None, "C001")}
    n0 = len(calls)
    rt.dart.schedule()
    assert len(calls) == n0                                                                                # 한 시간 동안 다시 받지 않는다
    assert [x["corp"] for x in t.stock_pool()] == ["가나전자", "다라바이오"]                                # 같은 회사의 같은 일은 가장 새 공시 하나만
    t.save_cfg({"topic": "stock", "daily": 2})
    seen = []
    t.call["C"] = fake({"say": "배당 공시를 올립니다.", "picks": [
        {"no": 1, "keyword": "가나전자 배당 기준일", "title": "가나전자 급등 전망과 배당", "why": "주주가 많음", "points": ["배당기준일과 지급일", "저평가 수혜주인지"]},
        {"no": 9, "keyword": "없는 번호", "title": "x", "why": "", "points": []}, {"no": 1, "keyword": "가나전자 배당", "title": "겹침", "why": "", "points": []}]}, seen)
    assert t.research()["picked"] == 1
    assert "투자 권유가 아니다" in seen[0] and "가나전자" in seen[0] and "공급계약" not in seen[0] and "다라바이오(비상장)" in seen[0]
    iss = rt.db.one("SELECT * FROM bl_issues WHERE source='팀' AND link LIKE 'team:stock:%'")
    assert iss["link"] == "team:stock:20261209000111" and iss["category"] == "finance" and iss["keyword"] == "가나전자 배당 기준일"
    assert iss["title_s"] == "가나전자 배당 공시 정리"                                                      # 전망 말이 든 제목은 쓰지 않는다
    assert rt.blog.own.meta(iss["id"]) is None
    ask = next(a for a in rt.blog.asks(team=True) if a["kind"] == "article")
    pr = ask["prompt"]
    assert t.STOCK_NOTE in pr and "| 361" in pr and D.VIEW + "20261209000111" in pr and "원문에 있는 것만" in pr and "- 배당기준일과 지급일" in pr
    assert "- 저평가 수혜주인지" not in pr and not [a for a in rt.blog.asks() if a["kind"] == "article"]     # 전망 말이 든 메모는 버린다. 기존 블로그 요청 목록에는 안 보인다
    assert "361" in t._dart_page(D.VIEW + "20261209000111") and t._dart_page("https://www.mois.go.kr/a.do") is None
    assert t._dart_page in rt.blog.page_src
    # 같은 공시는 다시 보지 않고, 고를 것이 없으면 두 시간 쉰다
    assert [x["corp"] for x in t.stock_pool()] == ["다라바이오"]
    t.save_cfg({"daily": 5})
    t.call["C"] = fake({"say": "", "picks": []}, seen)
    n1 = len(seen)
    assert t.research()["picked"] == 0 and len(seen) == n1 + 1
    assert t.research()["picked"] == 0 and len(seen) == n1 + 1
    # 초안: 출처가 전자공시 주소면 받아 둔 원문으로 숫자를 대조한다(보기 화면은 틀이라 열어도 글자가 없다)
    ans = json.loads(article_answer(iss["id"]))
    for f in ans["research"]["facts"]:
        f["source_url"], f["source_name"] = D.VIEW + "20261209000111", "금융감독원 전자공시"
    rt.blog.answer(ask["id"], json.dumps(ans, ensure_ascii=False))
    t.track()
    w = rt.db.one("SELECT * FROM tm_work WHERE issue_id=?", (iss["id"],))
    post = rt.db.one("SELECT * FROM bl_posts WHERE id=?", (w["post_id"],))
    res = json.loads(post["research"])
    assert post["origin"] == "team" and all(f["url_ok"] and f["value_found"] and f["official"] for f in res["facts"]) and any("361" in pg for pg in res["pages"])
    # 검수: 전망 말이 있거나 고지 문장이 없으면 검수팀이 통과라고 해도 통과가 아니다
    c = json.loads(post["content"])
    c["sections"][0]["paragraphs"][0] = "목표가를 올려 잡는 증권사가 많습니다. " + c["sections"][0]["paragraphs"][0]
    rt.db.x("UPDATE bl_posts SET level='pass', chk=?, content=?, naver=NULL WHERE id=?", (json.dumps({"level": "pass", "flags": []}), json.dumps(c, ensure_ascii=False), post["id"]))
    asked = []
    t.call["B"] = fake({"pass": True, "checks": {"rule": True, "voice": True, "title": True, "facts": True}, "comments": [], "summary": "좋습니다", "note": ""}, asked)
    assert t.review(rt.db.one("SELECT * FROM tm_work WHERE id=?", (w["id"],))) == "rewrite"
    assert "투자 권유가 아니다" in asked[0] and "주가 전망" in asked[0]
    auto = json.loads(rt.db.one("SELECT comments FROM tm_work WHERE id=?", (w["id"],))["comments"])[-1]["auto"]
    assert any("목표가" in x for x in auto) and any("고지 문장" in x for x in auto)
    # 고치면: 통과해도 자동으로 나가지 않고 결재(보류)로
    for a2 in [x for x in rt.blog.asks(team=True) if x["kind"] == "naver"]:
        rt.blog.cancel(a2["id"])
    c["sections"][0]["paragraphs"][0] = t.STOCK_NOTE + " 1주당 361원입니다."
    rt.db.x("UPDATE bl_posts SET content=? WHERE id=?", (json.dumps(c, ensure_ascii=False), post["id"]))
    assert not t.STOCK_BAN.search(t.STOCK_NOTE)
    assert t.review(rt.db.one("SELECT * FROM tm_work WHERE id=?", (w["id"],))) == "ready"
    assert rt.db.one("SELECT status FROM bl_posts WHERE id=?", (post["id"],))["status"] == "pending"
    assert rt.blog.rv(post["id"])["stage"] == "ready"
    v = t.view("admin")
    assert v["dart"] and v["parts"] == ["stock"] and set(v["topics"]) == {"news", "food", "both", "stock", "food_stock", "all"}
    # 원문을 못 받은 공시는 글감으로 만들지 않는다(숫자를 확인할 길이 없다)
    rt.dart._get_doc = lambda params: b""
    assert t.assign_stock({"it": t.stock_pool()[0], "keyword": "다라바이오 공모 청약", "title": "다라바이오 공모 청약 공시 정리", "why": "", "points": []}) is None


def test_topic_food_stock_splits_the_day(env):
    rt, _ = env
    t = ready(rt)
    dart_on(rt, [{"rcept_no": "20261209000111", "corp_name": "가나전자", "stock_code": "000111", "corp_cls": "Y", "report_nm": "현금ㆍ현물배당결정", "rcept_dt": "20261209"},
                 {"rcept_no": "20261209000112", "corp_name": "다라화학", "stock_code": "000112", "corp_cls": "Y", "report_nm": "주주총회소집결의", "rcept_dt": "20261209"}])
    t.save_cfg({"topic": "food_stock", "daily": 2})
    t.food_stores = lambda: []

    def c(key, model, system, user):
        if "맛집" in user:
            return json.dumps({"say": "", "picks": [{"area": "가나동", "what": "국밥", "shops": [], "note": "", "why": "x", "points": []}, {"area": "다라동", "what": "초밥", "shops": [], "note": "", "why": "x", "points": []}]}), 100, 100
        return json.dumps({"say": "", "picks": [{"no": 1, "keyword": "가나전자 배당", "title": "가나전자 배당 기준일 정리", "why": "x", "points": []}, {"no": 2, "keyword": "다라화학 주주총회", "title": "다라화학 주주총회 일정 정리", "why": "x", "points": []}]}), 100, 100
    t.call["C"] = c
    assert t.research()["picked"] == 2
    links = [r["link"] for r in rt.db.q("SELECT link FROM bl_issues WHERE source='팀' ORDER BY id")]
    assert [x.split(":")[1] for x in links] == ["compare", "stock"]                                        # 맛집 1 + 증권 1


def test_flow_icons_one_family(env, tmp_path):
    """흐름도 아이콘(v7.0, 사용자: "아이콘이 너무 초보 같다, 30년 차 웹디자이너 수준으로 대폭 개선"): 15개가 같은 틀(옅은 바탕·어긋난 그림자·같은 굵기 선)로
    그려지고, 세트 색을 따르고, 모르는 이름도 그림이 나온다. 퍼 온 그림 없이 직접 그린다."""
    from moa import blog_flow as BF, blog_icons as BI, blog_kit as K
    assert set(BI.NAMES) == set(BF.ICONS) == set(BI.ICONS)
    src = open(BI.__file__, encoding="utf-8").read()
    assert "http" not in src and "open(" not in src
    st = K.SETS["plum"]
    a = BI.render("shield", 80, st["head"], st["acc"], st["soft"])
    assert a.size == (200, 200) and a.getbbox()
    assert a.getpixel((100, 100))[3] == 255 and a.getpixel((2, 198))[3] == 0                     # 가운데는 그림, 귀퉁이는 투명
    ims = {n: BI.render(n, 60, st["head"], st["acc"], st["soft"]).tobytes() for n in BI.NAMES}
    assert len(set(ims.values())) == len(BI.NAMES)                                                 # 모두 다른 그림
    assert BI.render("없는 이름", 60, st["head"], st["acc"], st["soft"]).getbbox()
    n = K.SETS["navy"]
    assert BI.render("shield", 60, n["head"], n["acc"], n["soft"]).tobytes() != BI.render("shield", 60, st["head"], st["acc"], st["soft"]).tobytes()



def test_cover_is_thumbnail_style(env, tmp_path):
    """대표 그림(v7.05, 사용자: "블로그 글 메인 이미지는 첨부(유튜브 썸네일형) 이상의 퀄리티로 항상"): 바탕 그림 위에 흰 머리말 · 노란 큰 줄 · 흰 아랫줄 ·
    아이콘 줄을 앱이 직접 그린다(그림 속 글자는 쓰지 않는다). thumb 가 없던 예전 답은 cover 두 줄로 만든다."""
    from PIL import Image
    from moa import blog_art as BA
    art = tmp_path / "art.jpg"
    Image.new("RGB", (1600, 1200), (120, 150, 190)).save(art)
    nv = {"thumb": {"top": "2027 연말정산 준비!", "big": "12월 31일 전 확인", "sub": "놓치면 아쉬운 공제 5가지",
                    "icons": [{"label": "연금", "icon": "money"}, {"label": "카드", "icon": "card"}, {"label": "월세", "icon": "home"},
                              {"label": "기부금", "icon": "heart"}, {"label": "의료비", "icon": "없는것"}]}}
    t = BA.thumb_of(nv)
    assert t["big"] == "12월 31일 전 확인" and len(t["icons"]) == 5 and t["icons"][4]["icon"] == "check"
    out = BA.thumb(str(tmp_path / "t.jpg"), str(art), t, 5, "세금")                       # 5 % 5 = 0: 원래(밤하늘 금색) 템플릿
    im = Image.open(out).convert("RGB")
    assert im.size == (1200, 1200)
    yellow = sum(1 for x in range(0, 1200, 6) for y in range(500, 900, 6) if (lambda c: c[0] > 220 and c[1] > 150 and c[2] < 90)(im.getpixel((x, y))))
    assert yellow > 300                                                               # 노란 큰 줄
    assert sum(im.getpixel((600, 1190))) < sum(im.getpixel((600, 40)))                # 아래가 어둡다(글자 자리)
    old = BA.thumb_of({"cover": ["우박 자동차 피해", "자차 특약 확인법"]})
    assert old == {"top": "", "big": "우박 자동차 피해", "sub": "자차 특약 확인법", "icons": []}
    assert BA.thumb(str(tmp_path / "o.jpg"), str(art), old, 1)
    assert BA.thumb_of({}, "세종 냉면 맛집")["big"]
    from moa import blog_prompts as PR
    assert '"thumb":' in PR.ARTICLE and '"thumb":' in PR.NAVER and "아래쪽 절반은 어두운" in PR.ARTICLE


def test_plan_says_what_happens_next_and_when(env):
    """v7.03(사용자: "셋 다 대기 중이라고만 나오고 앞으로 뭘 언제 할 건지 알 수 없다"): 지금·다음·언제를 기록에서 읽어 보여 준다."""
    rt, _ = env
    t = rt.team
    assert t.plan()["head"] == "업무가 멈춰 있어요" and t.plan()["teams"]["A"]["state"] == "업무 중지"
    t = ready(rt)
    ids = [r["id"] for r in rt.db.q("SELECT id FROM bl_issues WHERE status='accepted' ORDER BY score DESC")]
    t.save_cfg({"daily": 1})
    p0 = t.plan()
    assert p0["today"]["left"] == 1 and "글감 1편" in p0["teams"]["C"]["next"] and p0["teams"]["C"]["at"] and p0["teams"]["A"]["state"] == "대기 중"
    t.call["C"] = fake({"say": "네", "picks": [{"issue_id": ids[0], "keyword": "고유가 피해지원금 신청", "title": "고유가 피해지원금 신청 방법", "angle": "신청방법", "category": "welfare", "why": "x", "points": []}]})
    assert t.research()["picked"] == 1
    p1 = t.plan()                                                                    # 맡긴 글: 작성팀이 다음 확인 때 쓴다(시각이 보인다)
    assert p1["works"][0]["stage"] == "draft" and "다음 확인" in p1["works"][0]["next"] and re.fullmatch(r"(내일 )?\d\d:\d\d", p1["works"][0]["at"])
    assert p1["teams"]["A"]["state"] == "일감 있음" and p1["teams"]["B"]["now"].startswith("작성팀 원고 1편") and p1["teams"]["C"]["state"] == "오늘 몫 끝" and "내일" in p1["teams"]["C"]["at"]
    assert "고유가 피해지원금 신청 방법" in p1["head"]
    assert t.desk()["asks"] and t.plan()["works"][0]["at"] == "쓰는 중" and t.plan()["teams"]["A"]["state"] == "쓰는 중"      # 받아 간 뒤에는 '쓰는 중'
    assert rt.db.get_setting("team_desk_at")
    draft(rt, t)
    for a in [x for x in rt.blog.asks(team=True) if x["kind"] == "naver"]:
        rt.blog.cancel(a["id"])
    t.save_cfg({"art": "0"})
    p2 = t.plan()
    assert p2["works"][0]["stage"] == "review" and p2["works"][0]["who"] == "B" and p2["teams"]["B"]["state"] == "검수 중"
    v = t.view("office")
    assert v["plan"]["head"] and v["desks"][1]["plan"]["state"] == "검수 중" and t.view("drafts")["works"][0]["next"]
    # 작성팀이 오래 안 오면 알린다
    from datetime import datetime, timedelta
    rt.db.set_setting("team_desk_at", (datetime.now() - timedelta(minutes=t.A_STALE_MIN + 5)).isoformat(timespec="seconds"))
    assert t.plan()["writer"]["stale"] and t.plan()["teams"]["A"]["state"] == "확인 없음"
    # 다 끝난 뒤: 오늘 몫 끝 + 한 편 더
    rt.blog.reject(p2["works"][0]["post"], "x")
    t.track()
    rt.db.set_setting("team_desk_at", datetime.now().isoformat(timespec="seconds"))
    p3 = t.plan()
    assert not p3["works"] and p3["today"]["left"] == 0 and "모두 마쳤어요" in p3["head"] and p3["today"]["can_more"]
    t.more()
    assert t.plan()["today"]["left"] == 1 and t._quota() == 2
    t.more(), t.more()
    with pytest.raises(ValueError, match="3편까지"):
        t.more()


def test_run_now_buttons_per_team(env):
    """v7.06(사용자: "담당별로 내가 지시하는 즉시 실행 버튼"): 조사팀은 바로 고르고(몫이 찼으면 한 편 더), 검수팀은 원고가 있을 때만,
    작성팀은 앱이 부를 수 없어 지시만 남긴다. 한도·업무 중지·겹침은 그대로 막는다."""
    rt, _ = env
    t = rt.team
    with pytest.raises(ValueError, match="멈춰"):
        t.run("C")
    t = ready(rt)
    ids = [r["id"] for r in rt.db.q("SELECT id FROM bl_issues WHERE status='accepted' ORDER BY score DESC")]
    t.save_cfg({"daily": 1})
    tm = t.plan()["teams"]
    assert tm["A"]["run"]["label"] == "지시 남기기" and tm["A"]["run"]["can"] and "다음 확인" in tm["A"]["run"]["why"]
    assert not tm["B"]["run"]["can"] and tm["B"]["run"]["why"] == "검수할 원고가 없어요"
    assert tm["C"]["run"] == {"label": "지금 고르기", "can": True, "why": ""}
    with pytest.raises(ValueError, match="검수할 원고"):
        t.run("B")
    with pytest.raises(ValueError, match="지시를 적어"):
        t.run("A", "")
    r = t.run("A", "표에 든 숫자는 한 번 더 확인")
    assert "다음 확인" in r["ran"]["msg"] and "표에 든 숫자" in rt.db.one("SELECT text FROM tm_msgs WHERE who='boss' ORDER BY id DESC LIMIT 1")["text"]
    t.call["C"] = fake({"say": "네", "picks": [{"issue_id": ids[0], "keyword": "고유가 피해지원금 신청", "title": "고유가 피해지원금 신청 방법", "angle": "신청방법", "category": "welfare", "why": "x", "points": []}]})
    t._res_at = time.time()                                                         # 30분 기다림 중이어도 바로 고른다
    r = t.run("C")
    assert t._today_works() == 1 and "지금 시작" in r["ran"]["msg"]
    assert rt.db.one("SELECT 1 AS x FROM tm_events WHERE team='S' AND what LIKE '사장 지시: 조사팀 지금 실행%'")
    assert t.plan()["teams"]["C"]["run"]["label"] == "한 편 더 고르기"
    t.call["C"] = fake({"say": "네", "picks": [{"issue_id": ids[1], "keyword": "자동차세 연납", "title": "자동차세 연납 신청 방법", "angle": "신청방법", "category": "welfare", "why": "x", "points": []}]})
    t.run("C")
    assert t._quota() == 2 and t._today_works() == 2                                # 몫이 찼으면 한 편 더 + 바로 고름
    assert t._busy.acquire(blocking=False)                                           # 끝나면 자물쇠가 풀려 있다
    try:
        with pytest.raises(ValueError, match="이미 일하는 중"):
            t.run("C")
    finally:
        t._busy.release()
    with pytest.raises(ValueError, match="없는 팀"):
        t.run("X")

def test_calc_lines_become_card_and_text_breathes(env, tmp_path):
    """v7.07(사용자: "가독성이 너무 떨어진다, 같은 내용이라도 한눈에 들어오게"): '- 경우: 식 = 결과' 줄 묶음은 계산 카드로,
    목록 라벨은 굵게, 문장과 목록이 바뀌는 자리에는 한 줄을 띄운다. 식이 하나뿐이거나 일반 목록(날짜 등)은 카드로 만들지 않는다."""
    from PIL import Image
    from moa import blog_cards as BC, blog_render as R
    r = R.calc_row("- 이미 400만 원 넣은 경우: 남은 200만 원 × 16.5% = 33만 원이 더 줄어듭니다")
    assert r == {"case": "이미 400만 원 넣은 경우", "formula": "남은 200만 원 × 16.5%", "result": "33만 원", "note": "더 줄어듭니다"}
    assert R.calc_row("- 5,500만 원 이하, 900만 원 납입: 900만 원 × 16.5% = 148만 5,000원")["result"] == "148만 5,000원"
    assert R.calc_row("==결론 한 줄==") is None and R.calc_row("그냥 문장: 900만 원") is None
    lines = ["==결론 문장입니다.==", "설명 문장입니다.",
             "- 5,500만 원 이하, 900만 원 납입: 900만 원 × 16.5% = 148만 5,000원", "- 5,500만 원 초과, 900만 원 납입: 900만 원 × 13.2% = 118만 8,000원",
             "- 연금저축 600만 원만 납입: 16.5% 구간 99만 원, 13.2% 구간 79만 2,000원", "다음 문장.",
             "- 신청 기간: 2027년 1월 15일까지", "- 한 번만 계산: 100만 원 × 10% = 10만 원"]
    runs = R.calc_runs(lines)
    assert [(a, b) for a, b, _ in runs] == [(2, 5)]                                 # 식이 하나뿐인 끝 묶음은 카드가 아니다
    made = []
    def card(rows, k):
        made.append(k)
        return BC.calc(str(tmp_path / f"c{k}.png"), "계산 예시", rows)
    blocks = R.naver_blocks({"intro": ["a"], "sections": [{"heading": "공제율", "lines": lines}]}, "", extra={"calc_card": card})
    imgs = [b for b in blocks if b.get("img")]
    assert made == ["s0-2"] and len(imgs) == 1 and Image.open(imgs[0]["img"]).size[0] == 1200 and "148만 5,000원" in imgs[0]["alt"]
    html = "".join(b.get("html", "") for b in blocks)
    assert "148만 5,000원" not in html                                               # 카드에 들어간 줄은 글로 되풀이하지 않는다
    assert "<strong>신청 기간</strong>: 2027년 1월 15일까지" in html and "10만 원" in html
    i = html.index("다음 문장."); j = html.index("신청 기간")
    assert "<p><br></p>" in html[i:j]                                                # 문장 → 목록 사이에 숨 쉴 줄
    blocks = R.naver_blocks({"intro": ["a"], "sections": [{"heading": "공제율", "lines": lines}]}, "")      # 카드를 못 그리면 글 그대로
    assert "148만 5,000원" in "".join(b.get("html", "") for b in blocks)

def test_hand_mode_boss_asks_chat_and_pastes(env):
    """v7.09(사용자: "제미나이가 연결이 안 되거나 클로드 예약 시간을 기다려야 할 때 불편해. 기존 블로그처럼 내가 직접 대화창에 묻고 붙여 넣게"):
    조사팀 질의문을 받아 대화창 답을 넣으면 조사팀이 고른 것처럼 맡기고(경비 없음, 조사팀이 끊겨 있어도), 작성팀 글 요청은 가져가 직접 쓴다."""
    rt, _ = env
    t = ready(rt)
    t.save_cfg({"daily": 1})
    ids = [r["id"] for r in rt.db.q("SELECT id FROM bl_issues WHERE status='accepted' ORDER BY score DESC")]
    def down(*a):
        raise RuntimeError("부르면 안 됨")
    t.call["C"] = down
    t._wait["C"] = time.time() + 3600                                                # 조사팀이 쉬는 중이어도
    q = t.hand_c()
    assert q["prompt"] and "조사팀 대신 묻기" in q["prompt"] and "답 형식" in q["prompt"] and t._today_works() == 0
    with pytest.raises(ValueError, match="읽지 못했어요"):
        t.hand_c("이건 JSON 이 아님")
    ans = json.dumps({"say": "골랐습니다", "picks": [{"issue_id": ids[0], "keyword": "고유가 피해지원금 신청", "title": "고유가 피해지원금 신청 방법", "angle": "신청방법", "category": "welfare", "why": "x", "points": []}]}, ensure_ascii=False)
    r = t.hand_c("대화창 답입니다\n```json\n" + ans + "\n```")
    assert r["picked"] == 1 and t._today_works() == 1 and "1편" in r["msg"]
    ev = rt.db.one("SELECT * FROM tm_events WHERE team='C' AND what LIKE '%사장이 대화창에서 받아 옴' ORDER BY id DESC")
    assert ev and ev["cost"] == 0 and t.cost()["teams"]["C"]["calls_today"] == 0          # 경비 장부에 호출로 잡지 않는다
    assert t.hand_c()["prompt"] and t._quota() == 2                                  # 몫이 찼으면 질의문을 받을 때 한 편 더
    assert t._man is None and t._busy.acquire(blocking=False)
    t._busy.release()
    # 작성팀 몫: 가져가면 예약 작업에 내주지 않고, 넣으면 검수로
    h = t.hand()
    assert h["asks"] and h["asks"][0]["kind"] == "새 글" and h["chat"].startswith("https://")
    aid = h["asks"][0]["id"]
    assert t.hand_take(aid)["prompt"]
    assert not t.desk()["asks"] and "사장이 직접" in t.plan()["works"][0]["next"]
    a = next(x for x in rt.blog.asks(team=True) if x["id"] == aid)
    out = t.hand_answer(aid, article_answer(a["ref"]))
    assert not [x for x in out["asks"] if x["id"] == aid] and rt.db.one("SELECT stage FROM tm_work WHERE ask_id=?", (aid,))["stage"] == "review"
    with pytest.raises(ValueError, match="이미 처리"):
        t.hand_answer(aid, "x")
    # 원고는 들어왔고 대표 그림만 남은 글(v7.10): 작성팀 카드는 '그림 차례', 내가 직접 사진으로 넣으면 끝
    import base64, io
    from PIL import Image
    pid = rt.db.one("SELECT post_id FROM tm_work WHERE ask_id=?", (aid,))["post_id"]
    t.save_cfg({"art": "1"})
    p = rt.db.one("SELECT * FROM bl_posts WHERE id=?", (pid,))
    nv = json.loads(p["naver"] or "{}")
    nv["art"] = ["책상 위 서류와 계산기"]
    rt.db.x("UPDATE bl_posts SET naver=?, status='pending' WHERE id=?", (json.dumps(nv, ensure_ascii=False), pid))
    p = rt.db.one("SELECT * FROM bl_posts WHERE id=?", (pid,))
    assert t._art_waiting(p), (t._art_need(p), p["status"], p["origin"])
    if True:
        tm = t.plan()["teams"]
        assert tm["A"]["state"] == "그림 차례" and "대표 그림" in tm["A"]["now"] and "대표 그림" in tm["B"]["now"]
        assert [x["post"] for x in t.hand()["arts"]] == [pid]
        buf = io.BytesIO()
        Image.new("RGB", (800, 600), (200, 120, 60)).save(buf, "JPEG")
        out = t.hand_art(pid, data="data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode())
        assert out["art_done"] == pid and not out["arts"] and rt.blog.art_files(pid)
        with pytest.raises(ValueError, match="그림을 기다리는 글이 아니"):
            t.hand_art(pid, data="x")

def test_review_blocks_only_real_problems(env):
    """v7.14(사용자: "검수팀 죄다 보완·반려야, 너무 심해"): 다듬을 거리(must=false)만 있으면 통과, 틀린 숫자 같은 must 의견만 되돌린다.
    검수팀에는 실제로 나가는 차례·글자만 보여 준다(목록 표기·형광펜 없이, 고지는 맨 위)."""
    from moa import blog_render as R
    rt, _ = env
    t = ready(rt)
    t.save_cfg({"daily": 1})
    ids = [r["id"] for r in rt.db.q("SELECT id FROM bl_issues WHERE status='accepted' ORDER BY score DESC")]
    t.call["C"] = fake({"say": "네", "picks": [{"issue_id": ids[0], "keyword": "고유가 피해지원금 신청", "title": "고유가 피해지원금 신청 방법", "angle": "신청방법", "category": "welfare", "why": "x", "points": []}]})
    t.research()
    draft(rt, t)
    for a in [x for x in rt.blog.asks(team=True) if x["kind"] == "naver"]:
        rt.blog.cancel(a["id"])
    w = rt.db.one("SELECT * FROM tm_work")
    rt.db.x("UPDATE bl_posts SET level='pass', chk=? WHERE id=?", (json.dumps({"level": "pass", "flags": []}), w["post_id"]))
    sent = []
    t.call["B"] = fake({"pass": False, "checks": {"rule": True, "voice": False, "title": False, "facts": True},
                        "comments": [{"where": "제목", "say": "더 짧게", "must": False}, {"where": "둘째 구역", "say": "순서를 바꾸세요", "must": False}], "summary": "다듬으면 좋음"}, sent)
    assert t.review(w) == "passed"
    txt = sent[-1].split("원고:\n", 1)[1].split("\n\n의견마다", 1)[0]
    assert "['" not in txt and "==" not in txt and txt.startswith("제목:") and "## " in txt
    # must 의견이 있으면 되돌리고, 다듬기는 두 개까지만 덧붙인다
    rt.db.x("UPDATE tm_work SET stage='review', round=1 WHERE id=?", (w["id"],))
    rt.db.x("UPDATE bl_posts SET status='pending' WHERE id=?", (w["post_id"],))
    t.call["B"] = fake({"pass": False, "checks": {"rule": True, "voice": True, "title": True, "facts": False},
                        "comments": [{"where": "12,000원", "say": "확인된 사실에 없는 값", "must": True}, {"say": "a", "must": False}, {"say": "b", "must": False}, {"say": "c", "must": False}], "summary": "숫자"})
    assert t.review(rt.db.one("SELECT * FROM tm_work WHERE id=?", (w["id"],))) == "rewrite"
    ask = next(x for x in rt.blog.asks(team=True) if x["kind"] == "naver" and x["ref"] == w["post_id"])
    assert "확인된 사실에 없는 값" in ask["prompt"] and ask["prompt"].count("(다듬기)") == 2
    # 고지는 요약보다 먼저
    n = {"intro": ["요약"], "sections": [{"heading": "a", "lines": ["이 글은 직접 방문한 후기가 아니라, 공개된 정보를 모아 견준 정리 글입니다.", "결론 문장."]}]}
    note, rest = R.lead_note(n)
    assert note.startswith("이 글은 직접 방문한") and rest["sections"][0]["lines"] == ["결론 문장."]
    html = "".join(b.get("html", "") for b in R.naver_blocks(n, ""))
    assert html.index("직접 방문한") < html.index("요약")

def test_one_sheet_summary_in_the_middle(env, tmp_path):
    """v7.15(사용자: "글 중간에 한장요약 이미지도"): 글에 이미 있는 값(계산 줄·핵심 표·흐름도·체크리스트·주의·한 줄 결론)으로
    인포그래픽 한 장을 앱이 그리고, 네이버 글 한가운데에 '한장요약'으로 넣는다. 칸이 셋보다 적으면 만들지 않는다."""
    from PIL import Image
    from moa import blog_render as R, blog_sheet as BS
    nv = {"thumb": {"top": "연금저축 세액공제", "big": "900만원 납입하고", "sub": "최대 148만 5,000원 절세"},
          "key_table": {"rows": [["연금저축 한도", "600만 원"], ["합산 한도", "900만 원"]]},
          "flow": {"title": "할 일", "steps": [{"title": "확인"}, {"title": "계산"}, {"title": "입금"}]},
          "checklist": ["장기 유지", "중도 해지 주의"], "caution": "해지하면 세금을 돌려냅니다. 결정세액이 적으면 다 못 받습니다.", "one_line": "12월 31일 전에 넣으세요"}
    rows = R.calc_runs(["- 이하: 900만 원 × 16.5% = 148만 5,000원", "- 초과: 900만 원 × 13.2% = 118만 8,000원"])[0][2]
    d = BS.build(nv, "연금저축", rows)
    assert d["sub"] == "최대 148만 5,000원 절세" and [p["kind"] for p in d["panels"]][:2] == ["table", "table"] and len(d["panels"]) == 5
    out = BS.draw(str(tmp_path / "s.png"), d, None)
    im = Image.open(out)
    assert im.size[0] == 1200 and im.size[1] > 1200
    assert BS.build({"checklist": ["a"]}, "x") is None
    secs = [{"heading": f"구역 {i}", "lines": ["문장."]} for i in range(6)]
    blocks = R.naver_blocks({"intro": ["a"], "sections": secs}, "", extra={"sheet": out})
    k = next(i for i, b in enumerate(blocks) if b.get("img") == out)
    after = "".join(b.get("html", "") for b in blocks[k + 1:])
    assert "한장요약" in blocks[k + 1]["html"] and "구역 1" in after and "구역 0" not in after      # v7.76: 첫 구역 바로 뒤
    # 첫 구역 뒤 자리의 핵심 3가지 카드는 한장요약과 겹치므로 다음 빈 자리로 옮겨 간다
    blocks = R.naver_blocks({"intro": ["a"], "sections": secs}, "", extra={"sheet": out, "key3": "K3.png", "compare": "CMP.png"})
    imgs = [b.get("img") for b in blocks if b.get("img")]
    assert imgs.index(out) < imgs.index("CMP.png") < imgs.index("K3.png")
    heads = [i for i, b in enumerate(blocks) if "구역 1" in b.get("html", "")]
    assert blocks.index(next(b for b in blocks if b.get("img") == out)) < heads[0]

def test_dup_pick_does_not_eat_quota_and_stale_rewrite_is_withdrawn(env):
    rt, _ = env
    t = ready(rt)
    ids = [r["id"] for r in rt.db.q("SELECT id FROM bl_issues WHERE status='accepted' ORDER BY score DESC")]
    rt.db.x("INSERT INTO tm_work(issue_id,src,stage,title,why,created,updated) VALUES(?,?,?,?,?,datetime('now','localtime'),datetime('now','localtime'))", (ids[1], ids[1], "dropped", "같은 주제", "같은 주제의 글이 이미 있음"))
    rt.db.x("UPDATE tm_work SET created=replace(created,' ','T'), updated=replace(updated,' ','T')")
    assert t._today_works() == 0                                                     # 맡기지도 않고 넘긴 줄은 하루 몫을 먹지 않는다
    t.save_cfg({"daily": 1})
    t.call["C"] = fake({"say": "네", "picks": [{"issue_id": ids[0], "keyword": "고유가 피해지원금 신청", "title": "고유가 피해지원금 신청 방법", "angle": "신청방법", "category": "welfare", "why": "x", "points": []}]})
    assert t.research()["picked"] == 1 and t._today_works() == 1
    draft(rt, t)
    w = rt.db.one("SELECT * FROM tm_work WHERE stage='review'")
    for a in [x for x in rt.blog.asks(team=True) if x["kind"] == "naver"]:
        rt.blog.cancel(a["id"])
    rt.blog.request_naver(w["post_id"], "검수팀 의견\n- 고칠 것")
    t._set(w, stage="rewrite")
    did = t.doc("reject", "제목", "B", {"post": w["post_id"], "why": "x", "items": [], "rounds": 1})
    assert [a["id"] for a in t.desk()["asks"]]
    rt.db.set_setting("team_lease", {})
    rt.db.x("UPDATE bl_posts SET status='published' WHERE id=?", (w["post_id"],))     # 고쳐 쓰는 사이에 사장이 글 화면에서 직접 내보냄
    assert not t.desk()["asks"]                                                      # 나간 글의 고쳐 쓰기는 작성팀에 내주지 않는다
    t.track()
    assert not t._open_ask(w["post_id"]) and rt.db.one("SELECT stage FROM tm_work WHERE id=?", (w["id"],))["stage"] in ("passed", "published")
    assert rt.db.one("SELECT state FROM tm_docs WHERE id=?", (did,))["state"] == "approved" and t.badges()["appr"] == 0      # 열려 있던 결재도 닫힌다


def test_compare_posts_show_store_locations(env, tmp_path):
    """맛집 비교 글의 가게 위치(v7.04, 사용자: "맛집 비교 글에는 가게 위치를 네이버 지도로 필수로 보여줘야"): 답에 places 가 두 곳 이상 있어야 받고,
    네이버 글에는 가게마다 지도 장소 조각(못 붙이면 지도 링크 글)이 들어가고, 블로그스팟 글에는 주소 목록이 들어간다. 예전 글은 근거 자료에서 찾는다."""
    from moa import blog as B, blog_prompts as PR, blog_render as R
    rt, _ = env
    assert "naver.places" in PR.compare_block("x") and "도로명 주소" in PR.compare_block("x")
    assert B.places_of({"places": [{"name": "가나식당", "addr": "가나시 가나로 1"}, {"name": "", "addr": "x"}, {"name": "다라", "addr": "짧"}, {"name": "가나식당", "addr": "가나시 가나로 1"}]}) == [{"name": "가나식당", "addr": "가나시 가나로 1"}]
    with pytest.raises(ValueError):
        B._need_places({"places": [{"name": "가나식당", "addr": "가나시 가나로 1"}]})
    B._need_places({"places": [{"name": "가나식당", "addr": "가나시 가나로 1"}, {"name": "다라식당", "addr": "가나시 다라로 2"}]})
    assert B.map_url({"name": "가나 식당", "addr": "가나로 1"}).startswith("https://map.naver.com/p/search/%EA%B0%80")
    pl = [{"name": "가나식당", "addr": "가나시 가나로 1"}, {"name": "다라식당", "addr": "가나시 다라로 2"}]
    art = B.article_from_naver({"title": "t", "sections": [{"heading": "a", "lines": ["x"]}], "places": pl})
    assert art["sections"][-1]["heading"] == "가게 위치" and "가나식당: 가나시 가나로 1" in art["sections"][-1]["bullets"]
    n = {"title": "t", "intro": ["i"], "sections": [{"heading": "한눈에", "lines": ["x"]}, {"heading": "가나식당 정리", "lines": ["y"]}, {"heading": "고르는 기준", "lines": ["z"]}]}
    bl = R.naver_blocks(n, "", extra={"places": pl})
    ix = [i for i, b in enumerate(bl) if b.get("place")]
    assert [bl[i]["place"]["name"] for i in ix] == ["가나식당", "다라식당"]
    assert "가나식당 정리" in bl[ix[0] - 1]["text"]                                               # 그 가게 구역 바로 뒤에
    assert "가게 위치" in bl[ix[1] - 1]["text"]                                                   # 제목에 없던 가게는 '가게 위치'로 모아서
    assert all("map.naver.com/p/search/" in bl[i]["html"] and bl[i]["text"].startswith("📍") for i in ix)      # 못 붙이면 지도 링크 글
    assert R.naver_blocks(n, "", extra={})[-1].get("place") is None and not any(b.get("place") for b in R.naver_blocks(n, ""))
    # 예전 비교 글(places 없음): 비교 표의 가게 이름 + 근거 자료의 위치 사실에서 찾는다
    iid = rt.db.x("INSERT INTO bl_issues(source,title,link,nkey,fetched,status,triage) VALUES('팀','비교','team:compare:x','k9','2026-12-10T00:00:00','drafted',?)",
                  (json.dumps({"own": {"kind": "compare", "photos": []}}),))
    res = {"facts": [{"claim": "가나식당 위치", "value": "가나시 가나로 12"}, {"claim": "다라 식당 주소", "value": "가나시 다라길 3"}, {"claim": "가나식당 가격", "value": "1만 원"}]}
    row = {"issue_id": iid, "research": json.dumps(res, ensure_ascii=False)}
    got = rt.blog.places({"compare": {"head": ["구분", "가나식당", "다라식당", "마바식당"], "rows": []}}, row)
    assert got == [{"name": "가나식당", "addr": "가나시 가나로 12"}, {"name": "다라식당", "addr": "가나시 다라길 3"}]
    assert rt.blog.places({"places": pl}, row) == pl
    nid = rt.db.x("INSERT INTO bl_issues(source,title,link,nkey,fetched,status) VALUES('뉴스','n','http://x','k8','2026-12-10T00:00:00','drafted')")
    assert rt.blog.places({"compare": {"head": ["구분", "가나식당", "다라식당"]}}, {"issue_id": nid, "research": json.dumps(res)}) == []      # 비교 글이 아니면 없음
    # Ego Lite: 장소 조각은 편집기의 '장소'로 붙이고, 못 붙이면 링크 글로. 글자 입력은 가게 이름 검색에만 쓴다
    import inspect
    src = inspect.getsource(type(rt.blog.ego).naver_draft)
    assert "addPlace" in src and "b.place" in src and "places_want" in src and "closePlace" in src



def test_one_blog_helpers_review_every_new_post(env):
    """하나로 합침(v7.19, 사용자: "블로그(팀)이 뭐가 나은지 모르겠고 복잡해" → "하나로 합쳐줘"): 블로그 화면 하나에 도우미 스위치 둘.
    검수팀을 켜면 기본 글쓰기에서 새로 올라온 글도 검수팀이 먼저 보고, 보는 동안은 '내 차례'가 아니며 승인 대기에서 '검수 중'으로 보인다."""
    rt, _ = env
    t = ready(rt)
    calls = []
    t.call["C"] = fake({"say": "네", "picks": []}, calls)
    h = t.helpers_set(research=False, review=True)
    assert h["review"] and not h["research"] and t.cfg()["open"]
    assert rt.blog.view()["helpers"]["review"] is True
    b = rt.blog                                     # 기본 글쓰기(예약 작업)가 쓴 글 둘
    b.request_articles([c["id"] for c in rt.db.q("SELECT id FROM bl_issues WHERE status='accepted' ORDER BY score DESC")])
    pids = [b.answer(a["id"], article_answer(a["ref"], "제목 " + str(i) + " 신청 방법과 대상 총정리"))["post"] for i, a in enumerate(x for x in b.asks() if x["kind"] == "article")]
    assert len(pids) == 2
    old = "2020-01-01T00:00:00"                     # 삽화 기다리는 시간은 지난 것으로(검수를 미루지 않게)
    rt.db.x("UPDATE bl_posts SET created=? WHERE id IN (?,?)", (old, *pids))
    rt.db.set_setting("team_adopt_since", old)
    for a in [x for x in b.asks() if x["kind"] in ("rewrite", "naver")]:
        b.cancel(a["id"])
    t._last = 0
    t.call["B"] = fake({"pass": False, "checks": {"rule": True, "voice": True, "title": True, "facts": False},
                        "comments": [{"where": "지급일", "say": "출처에 없는 날짜", "must": True}], "summary": "날짜 확인", "note": ""})
    t.tick()
    assert not calls                                # 조사팀을 끄면 제미나이를 부르지 않는다
    ws = {w["post_id"]: w for w in rt.db.q("SELECT * FROM tm_work")}
    assert set(pids) <= set(ws)                     # 두 글 모두 검수팀 몫
    assert all(rt.db.one("SELECT origin FROM bl_posts WHERE id=?", (p,))["origin"] == "solo" for p in pids)
    v = rt.blog.view()
    assert {p["id"] for p in v["posts"]["pending"] if p["rv"] and p["rv"]["busy"]} == set(pids)
    assert rt.blog.brief()["pending"] == 0 and rt.blog.brief()["reviewing"] == 2
    assert rt.blog.approve_bulk()["n"] == 0         # 검수 중인 글은 한 번에 승인에 섞이지 않는다
    fixed = next(w for w in rt.db.q("SELECT * FROM tm_work") if w["stage"] == "rewrite")
    ask = rt.db.one("SELECT id FROM bl_asks WHERE status='open' AND kind IN ('rewrite','naver') AND ref=?", (fixed["post_id"],))
    assert ask and ask["id"] not in [a["id"] for a in rt.blog.asks()]     # 고쳐 쓰기는 작성 작업(20분마다)이 맡는다 — 두 작업이 같은 글을 두 번 쓰지 않게
    assert ask["id"] in [a["id"] for a in t.desk()["asks"]]
    assert rt.blog.detail(fixed["post_id"])["rv"]["busy"]
    # 검수를 끄면 검수 중이던 글은 내 차례(사람 승인)로 돌아온다
    t.helpers_set(review=False)
    assert rt.blog.brief()["pending"] == 2 and not t.cfg()["open"]
    t._last = 0
    t.tick()                                        # 도우미가 모두 꺼지면 아무것도 하지 않는다
    # 새 글은 검수를 켠 뒤에 올라온 것만 맡는다(켜기 전부터 기다리던 글은 사람이 본다)
    rt.db.x("DELETE FROM tm_work")
    t.helpers_set(review=True)
    t._last = 0
    t.tick()
    assert not rt.db.q("SELECT id FROM tm_work")


def test_team_app_hidden_and_one_look():
    """블로그(팀) 타일은 첫 화면·바로가기에서 빠지고(주소로는 열림 — 작성 예약 작업이 #team/office 를 연다), 글 모습은 하나로."""
    from moa.blog import Blog
    js = open(os.path.join(os.path.dirname(__file__), "..", "docs", "team.js"), encoding="utf-8").read()
    app = open(os.path.join(os.path.dirname(__file__), "..", "docs", "app.js"), encoding="utf-8").read()
    assert 'id: "team", hidden: true' in js and "APPS.filter((a) => !a.hidden)" in app
    assert Blog.TEAM_LOOK is False
    bj = open(os.path.join(os.path.dirname(__file__), "..", "docs", "blog.js"), encoding="utf-8").read()
    assert "data-helper" in bj and "/api/team/helpers" in bj and "검수팀이 보는 중" in bj


def test_my_shop_photos_go_under_the_shop(env, tmp_path):
    """가게 비교 글(v7.21, 사용자: "맛집 비교 글에 내가 음식점 사진을 첨부하면 적절한 위치에 반영"): 직접 찍은 사진만 받고,
    촬영 정보를 지우고, 글에서는 그 가게 구역 소제목 바로 아래에 '가게 · 직접 찍은 사진'과 함께 들어간다."""
    import base64
    import io
    from PIL import Image
    from moa import blog_render as R
    rt, _ = env
    b = rt.blog
    iid = rt.db.x("INSERT INTO bl_issues(source,title,link,nkey,status,fetched,keyword,category) VALUES(?,?,?,?,?,?,?,?)",
                  ("팀", "종로 굴보쌈 비교", "team:compare:1", "team:cmp:1", "drafting", "2026-12-10T10:00:00", "종로 굴보쌈", "food"))
    nv = {"title": "종로 굴보쌈 두 곳 비교", "intro": ["두 곳 비교"], "places": [{"name": "가가집", "addr": "서울 종로구 수표로 1"}, {"name": "나나집", "addr": "서울 종로구 돈화문로 2"}],
          "compare": {"head": ["구분", "가가집", "나나집"], "rows": [["굴보쌈", "32,000원", "30,000원"]]},
          "sections": [{"heading": "가가집 메뉴와 가격", "lines": ["굴보쌈 소 32,000원"]}, {"heading": "나나집 메뉴와 가격", "lines": ["굴보쌈 30,000원"]}, {"heading": "고르는 기준", "lines": ["가격을 보면 됩니다"]}]}
    pid = rt.db.x("INSERT INTO bl_posts(issue_id,title,status,naver,content,created,updated) VALUES(?,?,?,?,?,?,?)",
                  (iid, nv["title"], "pending", json.dumps(nv, ensure_ascii=False), "{}", "2026-12-10T10:00:00", "2026-12-10T10:00:00"))
    b.own.meta = lambda i: {"kind": "compare", "photos": []} if i == iid else None
    im = Image.new("RGB", (3000, 2000), (200, 120, 60))
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"
    buf = io.BytesIO()
    im.save(buf, "JPEG", exif=exif)
    data = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    with pytest.raises(ValueError, match="직접 찍은"):
        b.shop_photo_add(pid, "가가집", data, mine=False)
    with pytest.raises(ValueError, match="가게를 골라"):
        b.shop_photo_add(pid, "없는집", data, mine=True)
    v = b.shop_photo_add(pid, "가가집", data, mine=True)
    assert [x["name"] for x in v["shops"]] == ["가가집", "나나집"] and len(v["shops"][0]["photos"]) == 1 and v["can"]
    assert v["shops"][0]["map"] == "가가집 종로구" and v["shops"][0]["addr"] == "종로구 수표로 1"     # 네이버 지도 검색어(v7.30): 이름 + 구, 주소로 찾기
    f = os.path.join(b.ego.dir, "img", v["shops"][0]["photos"][0])
    saved = Image.open(f)
    assert max(saved.size) == 1600 and not saved.getexif()               # 줄이고 촬영 정보는 지움
    blocks = b.naver_blocks(pid, nv, rt.db.one("SELECT * FROM bl_posts WHERE id=?", (pid,)), "", "맛집")
    order = [("img:" + os.path.basename(x["img"])) if x.get("img") else R.plain(x.get("text") or "") for x in blocks]
    at = next(i for i, x in enumerate(order) if x == "img:" + os.path.basename(f))
    head = max(i for i, x in enumerate(order[:at]) if "가가집 메뉴와 가격" in x or "h1" in x)
    assert head < at and not any("직접 찍은 사진" in x for x in order)          # v7.41: 사진 아래 문구는 넣지 않는다
    # 빼기, 네이버에 올라간 뒤에는 넣지 못함
    assert b.shop_photo_del(pid, os.path.basename(f))["shops"][0]["photos"] == [] and not os.path.exists(f)
    nv["posted"] = "2026-12-10T12:00:00"
    rt.db.x("UPDATE bl_posts SET naver=? WHERE id=?", (json.dumps(nv, ensure_ascii=False), pid))
    with pytest.raises(ValueError, match="네이버에 올라갔"):
        b.shop_photo_add(pid, "가가집", data, mine=True)


def test_place_needs_matching_city_and_road():
    """네이버 지도 장소(v7.22, 2026-12-11 실제 글: 대구 '장원식당' 글에 서울 중구 같은 이름 가게가 붙음): 시·도, 구, 도로명·번지가 맞아야 붙인다."""
    import shutil
    import subprocess
    src = open(os.path.join(os.path.dirname(__file__), "..", "moa", "egolite.py"), encoding="utf-8").read()
    assert "regOk" in src and "areaOk" in src and "'대구광역시': '대구'" in src
    if not shutil.which("node"):
        return
    body = src[src.index("const REG ="):src.index("const pick =")]
    js = ("const pl={name:'장원식당',addr:'대구광역시 중구 태평로 256-4'};" + body +
          r"""const norm=(s)=>String(s||'').replace(/\s+/g,'');
const ok=(tx)=>{const nt=norm(tx);return nt.includes('장원식당')&&want.reg.some(r=>nt.includes(norm(r)))&&nt.includes(want.area)&&(want.road.some(r=>nt.includes(r))||want.num.some(r=>nt.includes(r)));};
console.log([ok('장원식당 서울특별시 중구 다산로40길 32 1층'),ok('장원식당 대구 중구 태평로 256-4')].join(','));""")
    out = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=20).stdout.strip()
    assert out == "false,true"


def test_failed_review_shows_doc_actions_on_blog_post(env):
    """v7.24(사용자 화면: '검수 의견 있음'과 '검수 통과'가 함께 붙고 '검수 통과 3편 한 번에 승인'이 보임): 검수팀이 끝내 통과시키지 못한 글은
    블로그 글 화면에서 결재 문서를 바로 처리(의견대로 다시 쓰게·버리기)하고, 앱 자동 점검은 '점검'으로 불러 검수팀과 헷갈리지 않게 한다."""
    rt, _ = env
    t = ready(rt)
    pid = rt.db.x("INSERT INTO bl_posts(issue_id,title,status,naver,content,research,created,updated) VALUES(?,?,?,?,?,?,?,?)",
                  (0, "비교 글", "pending", json.dumps({"title": "비교 글", "sections": []}), "{}", json.dumps({"facts": []}), "2026-12-11T04:00:00", "2026-12-11T04:00:00"))
    hist = [{"round": 3, "pass": False, "summary": "근거 없는 기준을 빼야", "items": [{"say": "8인 기준은 근거 없음", "must": True}], "auto": []}]
    rt.db.x("INSERT INTO tm_work(issue_id,post_id,stage,round,title,comments,created,updated) VALUES(?,?,?,?,?,?,?,?)",
            (0, pid, "rejected", 3, "비교 글", json.dumps(hist, ensure_ascii=False), "x", "x"))
    did = t.doc("reject", "비교 글", "B", {"post": pid, "why": "근거 없는 기준"})
    r = rt.blog.rv(pid)
    assert r["doc"] == did and not r["passed"] and not r["busy"]
    assert rt.blog.approve_bulk()["n"] == 0
    t.decide(did, "rewrite")
    assert rt.blog.rv(pid)["stage"] == "rewrite"
    bj = open(os.path.join(os.path.dirname(__file__), "..", "docs", "blog.js"), encoding="utf-8").read()
    assert "data-rvdo" in bj and '["점검 통과", "pass"]' in bj and "검수 통과 " not in bj


def test_explain_frame_for_economy_news(env):
    """쉽게 풀어 주는 글(v7.25, 사용자: 남의 엔비디아 글 → "나는 증권 전문가가 아니야" → '쉽게 풀어 주는 사람' 틀로):
    선별에 '흐름 풀이'가 생기고, 그 글감의 요청문에 틀이 붙고(지어낸 경력·사라/팔라·주가 단정 금지, 엇갈린 시각은 출처로만),
    그런 글은 자동 승인하지 않고, 검수팀도 권유 말을 막는다. 증권 공시 글에도 틀이 붙는다(공시 규칙이 그 뒤에서 먼저)."""
    from moa import blog_prompts as PR
    from moa import team as T
    rt, _ = env
    assert "흐름 풀이" in PR.TRIAGE and PR.EXPLAIN_ANGLE in T.ANGLES
    blk = PR.explain_block()
    for w in ("전문가가 아닌 사람", "지어내지", "쉽게 말하면", "엇갈리는 시각", "찾지 못했습니다", "목표 주가 금지", "평판", "이 뉴스를 볼 때 확인할 것"):
        assert w in blk, w
    assert "엇갈리는 시각" not in PR.explain_block(stock=True)
    b = rt.blog
    iid = rt.db.x("INSERT INTO bl_issues(source,title,link,nkey,status,fetched,keyword,category,angle,title_s,score) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  ("뉴스", "중국 AI 반도체 추격 분석", "https://example.com/a", "x:1", "accepted", "2026-12-11T08:00:00", "엔비디아 중국 AI 반도체", "tech", "흐름 풀이", "엔비디아 독주 계속될까", 80))
    aid = b.request_articles([iid])["asks"][0]
    pr = rt.db.one("SELECT prompt FROM bl_asks WHERE id=?", (aid,))["prompt"]
    assert "■ 쉽게 풀어 주는 글" in pr
    pid = rt.db.x("INSERT INTO bl_posts(issue_id,title,status,level,naver,content,created,updated) VALUES(?,?,?,?,?,?,?,?)",
                  (iid, "엔비디아 독주 계속될까", "pending", "pass", "{}", "{}", "2026-12-11T08:00:00", "2026-12-11T08:00:00"))
    assert b._auto_ok(rt.db.one("SELECT * FROM bl_posts WHERE id=?", (pid,))) is False
    src = open(os.path.join(os.path.dirname(__file__), "..", "moa", "team.py"), encoding="utf-8").read()
    assert "is_explain" in src and "PR.explain_block(stock=True) + self._stock_block" in src


def test_vibe_coding_diary_topic(env):
    """바이브코딩 일지(v7.26, 사용자: "Claude를 활용해서 진행했던 바이브코딩 따라 하기 관련 글은 어때" → "응"):
    프로젝트·주제·메모·캡처를 저장하면 내 자료 글감이 되고, 캡처는 확인 체크 없이는 받지 않으며 촬영 정보를 지운다.
    우석World 면 README 변경 기록 가운데 주제와 맞닿은 줄을 붙이되 업무·블로그 자동화·키 같은 줄은 뺀다. 사람이 승인해야 나간다."""
    import base64
    import io
    from PIL import Image
    from moa import blog_prompts as PR
    rt, _ = env
    o = rt.blog.own
    buf = io.BytesIO()
    Image.new("RGB", (1200, 900), (30, 60, 90)).save(buf, "PNG")
    shot = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    body = "가계부 앱을 휴대폰 홈 화면 아이콘으로 쓰고 싶었다. Claude에게 '가계부 웹앱 만들어줘'라고 처음 요청했고 GitHub Pages 로 올렸다. 처음엔 글자가 깨져서 고쳤다."
    with pytest.raises(ValueError, match="확인"):
        o.vibe_add("우석World", "Claude로 가계부 앱 만들기 첫 요청", body, [{"data": shot, "note": "첫 화면"}], ok=False)
    r = o.vibe_add("우석World", "Claude로 가계부 앱 만들기 첫 요청", body, [{"data": shot, "note": "첫 화면"}], ok=True)
    f = os.path.join(o._vibe_dir(), f"v{r['id']}-1.jpg")
    assert os.path.isfile(f) and not Image.open(f).getexif()
    notes = o._repo_notes("가계부 앱 만들기", body)
    assert all(not re.search(r"블로그|네이버|키|채용|업무", x) for x in notes)
    v = next(x for x in o.vibes() if x["key"] == f"vibe:{r['id']}")
    assert v["kind"] == "vibe" and v["category"] == "tech" and "[화면 캡처 차례] 1. 첫 화면" in v["material"] and v["photos"][0]["file"].endswith("-1.jpg")
    rt.db.set_setting("blog_cfg", dict(rt.blog.cfg(), own_on=True, own_vibe=True))
    added = o.sync(force=True)["added"]
    assert added == ["Claude로 가계부 앱 만들기 첫 요청"]
    iss = rt.db.one("SELECT id FROM bl_issues WHERE link=?", (f"own:vibe:{r['id']}",))
    assert o.meta(iss["id"])["kind"] == "vibe"
    assert "블로그 글을 자동으로 쓴다" in PR.OWN_KIND["vibe"][1] and "직장·업무 시스템" in PR.OWN_KIND["vibe"][1]
    files = o.photo_files(999, iss["id"], o._vibe_dir())
    assert files and files[0][1] == "첫 화면"
    pid = rt.db.x("INSERT INTO bl_posts(issue_id,title,status,level,naver,content,created,updated) VALUES(?,?,?,?,?,?,?,?)",
                  (iss["id"], "x", "pending", "pass", "{}", "{}", "2026-12-11T08:00:00", "2026-12-11T08:00:00"))
    assert rt.blog._auto_ok(rt.db.one("SELECT * FROM bl_posts WHERE id=?", (pid,))) is False
    assert o.vibe_del(r["id"])["ok"] and not os.path.isfile(f)


def test_sheet_drawn_whole_by_fish(env, tmp_path):
    """한장요약을 fish.audio 가 통째로(v7.27, 사용자: "이미지 통째로 fish오디오에 요청해서 받아오라니깐, 폰트 이쁘게"):
    앱이 요청문·맞춰 볼 글자를 만들고, 받은 그림은 지금 글 내용과 맞을 때만 쓰며, 글이 바뀌면 다시 그리게 한다. 글자를 못 맞춘 그림은 쓰지 않는다."""
    from PIL import Image
    from moa import blog_sheet as BS
    rt, _ = env
    b = rt.blog
    nv = {"title": "역삼 한우 3곳 가격 비교", "intro": ["a"], "thumb": {"top": "역삼역 한우 특수부위", "big": "3곳 가격 비교", "sub": "룸·발렛·휴무 확인"},
          "compare": {"head": ["구분", "솔직한우 역삼점", "순정한우정육식당 역삼점", "칠프로칠백식당 역삼직영점"],
                      "rows": [["영업시간", "11:00~22:00", "11:30~22:00(평일 15:00~17:00 브레이크)", "11:00 시작, 마감 확인 필요"], ["쉬는 날", "확인 필요", "일요일", "확인 필요"]]},
          "checklist": ["상차림비 여부", "콜키지 가능 여부"], "key3": [{"title": "가격 표기", "points": ["안창살 100g 23,900원"]}],
          "one_line": "역삼 한우 3곳, 예약 전 가격·룸·휴무부터 확인", "sections": [{"heading": "x", "lines": ["y"]}]}
    pid = rt.db.x("INSERT INTO bl_posts(issue_id,title,keyword,status,naver,content,created,updated) VALUES(?,?,?,?,?,?,?,?)",
                  (0, nv["title"], "역삼 한우", "pending", json.dumps(nv, ensure_ascii=False), "{}", time.strftime("%Y-%m-%dT%H:%M:%S"), time.strftime("%Y-%m-%dT%H:%M:%S")))
    todo = b.sheet_todo()["sheets"]
    job = next(x for x in todo if x["post"] == pid)
    assert "'11:30~22:00(평일 15:00~17:00 브레이크)'" in job["prompt"] and "GPT Image 2" in job["settings"] and "1K · 품질 중간" in job["settings"]
    assert "솔직한우 역삼점" in job["check"] and "역삼 한우 3곳, 예약 전 가격·룸·휴무부터 확인" in job["check"]
    assert "한 글자도 바꾸지 말고" in job["prompt"] and "실존 인물·상표·가게 간판" in job["prompt"]
    # 글자를 못 맞추면 두 번까지만
    b.sheet_ai_set(pid, fail="'솔직란우'로 나옴")
    b.sheet_ai_set(pid, fail="또 틀림")
    assert all(x["post"] != pid for x in b.sheet_todo()["sheets"])
    # 받은 그림(가짜 fish)
    src = tmp_path / "g.png"
    Image.new("RGB", (1536, 2048), (240, 240, 250)).save(src)
    b.fish_fetch = lambda urls: {"dir": str(tmp_path), "files": [{"ok": True, "name": "g.png"}]}
    v = b.sheet_ai_set(pid, url="https://platform.r2.fish.audio/tasks/2026-12-11/" + "a" * 32 + "/0.png")["sheet_ai"]
    assert v["on"]
    f = os.path.join(b.ego.dir, "img", f"p{pid}-sheetai.jpg")
    assert Image.open(f).size == (1200, 1600)
    Image.new("RGB", (768, 1024), (240, 240, 250)).save(src)          # v7.39: 1K·중간 그림도 받고, 늘리지 않는다
    assert b.sheet_ai_set(pid, url="https://platform.r2.fish.audio/tasks/2026-12-11/" + "b" * 32 + "/0.png")["sheet_ai"]["on"]
    assert Image.open(f).size == (768, 1024)
    p = rt.db.one("SELECT * FROM bl_posts WHERE id=?", (pid,))
    assert b._sheet_ai_file(p, nv) == f
    assert b.sheet_ai_off(pid)["sheet_ai"]["on"] is False and b.sheet_ai_off(pid, False)["sheet_ai"]["on"]
    # 글이 바뀌면 예전 그림은 쓰지 않고 다시 그릴 차례가 된다
    nv["one_line"] = "바뀐 결론"
    rt.db.x("UPDATE bl_posts SET naver=? WHERE id=?", (json.dumps(nv, ensure_ascii=False), pid))
    p = rt.db.one("SELECT * FROM bl_posts WHERE id=?", (pid,))
    assert b._sheet_ai_file(p, nv) is None and any(x["post"] == pid for x in b.sheet_todo()["sheets"])
    assert BS.texts(BS.build(nv, "역삼 한우", None, wide=True))[0] == "역삼역 한우 특수부위"
    # v7.70: 네이버 발행은 fish 한장요약이 들어올 때까지 기다린다 — 시간이 지나도, 직접 눌러도(그림이 오거나 두 번 실패하면 바로)
    nv2 = dict(nv, want=time.strftime("%Y-%m-%dT%H:%M:%S"))
    p = rt.db.one("SELECT * FROM bl_posts WHERE id=?", (pid,))
    assert b._sheet_waiting(p, nv2)
    assert b._sheet_waiting(p, dict(nv2, want="2020-01-01T00:00:00")) and b._sheet_waiting(p, dict(nv2, now=True))
    b.sheet_ai_set(pid, fail="x"); b.sheet_ai_set(pid, fail="y")
    assert not b._sheet_waiting(p, nv2)


def test_review_ignores_topic_scope(env):
    """v7.29(사용자 화면: 연차 수당 글이 "발행 범위인 맛집 비교에 해당하지 않습니다"로 반려): 예전 팀 지시('맛집 한정')를 검수가 분야 기준으로 쓰지 않는다.
    분야 탓 의견은 버리고, 그 탓으로 결재에 올라간 글은 한 번 다시 검수에 돌린다."""
    rt, _ = env
    t = ready(rt)
    pid = rt.db.x("INSERT INTO bl_posts(issue_id,title,status,naver,content,research,created,updated) VALUES(?,?,?,?,?,?,?,?)",
                  (0, "연차 미사용 수당 계산", "pending", "{}", "{}", json.dumps({"facts": []}), "2026-12-11T04:00:00", "2026-12-11T04:00:00"))
    hist = [{"round": 3, "pass": False, "summary": "발행 범위가 맛집 비교로 제한되어 있어 반려", "items": [{"say": "연차 수당은 발행 범위인 맛집 비교에 해당하지 않습니다. 맛집 비교 원고로 교체하세요.", "must": True}], "auto": []}]
    rt.db.x("INSERT INTO tm_work(issue_id,post_id,stage,round,title,comments,created,updated) VALUES(?,?,?,?,?,?,?,?)",
            (0, pid, "rejected", 3, "연차", json.dumps(hist, ensure_ascii=False), "x", "x"))
    did = t.doc("reject", "연차", "B", {"post": pid})
    assert t.unscope() == 1 and t.unscope() == 0
    assert rt.db.one("SELECT stage FROM tm_work WHERE post_id=?", (pid,))["stage"] == "review"
    assert rt.db.one("SELECT state FROM tm_docs WHERE id=?", (did,))["state"] == "returned"
    assert t.SCOPE_SAY.search("주택담보대출 글은 맛집 카테고리 한정 지시에 어긋납니다") and not t.SCOPE_SAY.search("영업시간 범위를 바로잡으세요")
    src = open(os.path.join(os.path.dirname(__file__), "..", "moa", "team.py"), encoding="utf-8").read()
    assert "분야를 이유로 의견을 내거나 되돌리지 않는다" in src


def test_compare_shops_must_be_on_naver_map(env):
    """v7.31(사용자: "네이버 지도에 검색해서 결과 없는 상점은 빼 줘"): 네이버 지역 검색으로 가게를 찾고, 다른 이름으로 올라 있으면 글 속 이름을 바꾸고,
    없는 가게는 빼고 다시 쓰게 한다. 남는 가게가 2곳 미만이면 글을 버린다. 지도에 없는 가게가 남은 글은 승인되지 않는다."""
    rt, _ = env
    t = ready(rt)
    b = rt.blog
    rt.settings.get = (lambda g: lambda k: {"client_id": "id", "client_secret": "sec"} if k == "naver" else g(k))(rt.settings.get)
    iid = rt.db.x("INSERT INTO bl_issues(source,title,link,nkey,status,fetched,keyword,category) VALUES(?,?,?,?,?,?,?,?)",
                  ("팀", "역삼 한우 비교", "team:compare:x", "team:cmp:x", "drafting", "2026-12-11T10:00:00", "역삼 한우", "food"))
    b.own.meta = lambda i: {"kind": "compare", "photos": [], "material": "[비교 정리] 지역: 역삼 · 업종: 한우"} if i == iid else None
    nv = {"title": "역삼 한우 3곳 비교", "places": [{"name": "솔직한우 역삼점", "addr": "서울특별시 강남구 테헤란로 205"},
                                                {"name": "칠프로칠백식당 역삼직영점", "addr": "서울특별시 강남구 테헤란로38길 27 1층"},
                                                {"name": "없는한우집", "addr": "서울특별시 강남구 역삼로 999"}],
          "compare": {"head": ["구분", "솔직한우 역삼점", "칠프로칠백식당 역삼직영점", "없는한우집"], "rows": [["위치", "a", "b", "c"]]}, "sections": [{"heading": "칠프로칠백식당 역삼직영점 가격", "lines": ["x"]}]}
    pid = rt.db.x("INSERT INTO bl_posts(issue_id,title,status,naver,content,research,created,updated) VALUES(?,?,?,?,?,?,?,?)",
                  (iid, nv["title"], "pending", json.dumps(nv, ensure_ascii=False), "{}", json.dumps({"facts": [], "own_kind": "compare"}), "2026-12-11T10:00:00", "2026-12-11T10:00:00"))

    class R:
        def __init__(self, items):
            self.ok, self._j = True, {"items": items}

        def json(self):
            return self._j
    db = {"솔직한우 역삼점 강남구": [{"title": "<b>솔직한우</b> 역삼점", "roadAddress": "서울특별시 강남구 테헤란로 205 지하1층", "category": "한식>소고기구이"}],
          "강남구 테헤란로38길 27 1층": [{"title": "7%칠백식당 역삼직영점", "roadAddress": "서울특별시 강남구 테헤란로38길 27 1층", "category": "한식>소고기구이"}]}
    calls = []
    b.http = lambda m, u, params=None, headers=None, **k: (calls.append(params["query"]), R(db.get(params["query"], [])))[1]
    # v7.37: 이름 일부 + 구로도 찾는다(주소가 맞아야) — 네이버엔 '부평 동해해물탕'
    db["동해해물탕 부평구"] = [{"title": "부평 동해해물탕", "roadAddress": "인천광역시 부평구 부평문화로 108", "category": "한식>해물,생선요리"},
                          {"title": "동해해물탕 아구찜", "roadAddress": "경기도 부천시 소사구 송내대로33번길 15", "category": "한식"}]
    nv3 = {"title": "부평 해물탕", "places": [{"name": "해물명가 동해해물탕", "addr": "인천광역시 부평구 부평문화로 108"}],
           "compare": {"head": ["구분", "해물명가 동해해물탕"], "rows": [["위치", "a"]]}, "sections": [{"heading": "h", "lines": ["x"]}]}
    pid3 = rt.db.x("INSERT INTO bl_posts(issue_id,title,status,naver,content,research,created,updated) VALUES(?,?,?,?,?,?,?,?)",
                   (iid, "y", "pending", json.dumps(nv3, ensure_ascii=False), "{}", json.dumps({"facts": [], "own_kind": "compare"}), "2026-12-11T10:00:00", "2026-12-11T10:00:00"))
    assert b.place_check(pid3)["해물명가 동해해물탕"]["naver"] == "부평 동해해물탕"
    pc = b.place_check(pid)
    assert pc["솔직한우 역삼점"]["ok"] and pc["칠프로칠백식당 역삼직영점"]["naver"] == "7%칠백식당 역삼직영점" and not pc["없는한우집"]["ok"]
    w = {"id": 0}
    rt.db.x("INSERT INTO tm_work(issue_id,post_id,stage,round,title,created,updated) VALUES(?,?,?,?,?,?,?)", (iid, pid, "review", 1, "x", "x", "x"))
    w = rt.db.one("SELECT * FROM tm_work WHERE post_id=?", (pid,))
    b.cover_art_must = lambda p_: False
    with pytest.raises(ValueError, match="네이버 지도에 없는 가게"):
        b.approve(pid)
    assert t._place_gate(w, b.post_row(pid)) is False
    p = b.post_row(pid)
    assert "7%칠백식당 역삼직영점" in p["naver"] and "칠프로칠백식당" not in json.dumps(json.loads(p["naver"])["sections"], ensure_ascii=False)
    ask = rt.db.one("SELECT prompt FROM bl_asks WHERE status='open' AND kind='naver' AND ref=?", (pid,))
    assert ask and "없는한우집" in ask["prompt"] and rt.db.one("SELECT stage FROM tm_work WHERE post_id=?", (pid,))["stage"] == "rewrite"
    # 두 곳이 없으면 버린다
    nv2 = dict(nv, places=nv["places"][1:], compare={"head": ["구분", "없는집A", "없는한우집"], "rows": [["위치", "a", "b"]]})
    nv2["places"] = [{"name": "없는집A", "addr": "서울특별시 강남구 역삼로 1"}, {"name": "없는한우집", "addr": "서울특별시 강남구 역삼로 999"}]
    pid2 = rt.db.x("INSERT INTO bl_posts(issue_id,title,status,naver,content,research,created,updated) VALUES(?,?,?,?,?,?,?,?)",
                   (iid, "x", "pending", json.dumps(nv2, ensure_ascii=False), "{}", json.dumps({"facts": [], "own_kind": "compare"}), "2026-12-11T10:00:00", "2026-12-11T10:00:00"))
    rt.db.x("INSERT INTO tm_work(issue_id,post_id,stage,round,title,created,updated) VALUES(?,?,?,?,?,?,?)", (iid, pid2, "review", 1, "x", "x", "x"))
    assert t._place_gate(rt.db.one("SELECT * FROM tm_work WHERE post_id=?", (pid2,)), b.post_row(pid2)) is False
    assert b.post_row(pid2)["status"] == "rejected"


def test_naver_search_moved_to_api_hub():
    """v7.33: 네이버 검색 API가 NAVER API HUB로 옮겨 감 — 새 키는 새 주소·새 헤더, 예전 키는 예전 주소로."""
    from moa import naverapi as N

    class R:
        def __init__(self, code):
            self.status_code, self.ok = code, code == 200

    seen = []

    def http(method, url, **kw):
        seen.append((url, kw["headers"]))
        hub = url.startswith(N.HUB)
        if kw["headers"].get("X-NCP-APIGW-API-KEY-ID") == "new" and hub:
            return R(200)
        if kw["headers"].get("X-Naver-Client-Id") == "old" and not hub:
            return R(200)
        return R(401)

    N._works.clear()
    assert N.call("local", "new", "s", params={"query": "q"}, http=http).ok
    assert seen[0][0] == "https://naverapihub.apigw.ntruss.com/search/v1/local" and N.where("new") == "hub"
    seen.clear()
    assert N.call("local", "old", "s", params={"query": "q"}, http=http).ok
    assert seen[-1][0] == "https://openapi.naver.com/v1/search/local.json" and N.where("old") == "old"
    seen.clear()
    N.call("trend", "new", "s", body={"a": 1}, http=http)
    assert seen[0][0].endswith("/search-trend/v1/search") and seen[0][1]["Content-Type"] == "application/json"
    assert not N.call("news", "bad", "s", http=http).ok          # 둘 다 안 되면 마지막 응답(401)


def test_review_once_then_my_turn(env):
    """v7.38(사용자: "검수 의견은 최대 1회만 받아서 자동으로 다시 쓰게, 의견이 나올 확률은 40~60%, 내 차례에는 삽화·검수까지 끝나 발행 버튼만 누르면 되는 글만"):
    1차 원고에 must 의견이 있으면 자동으로 한 번 고쳐 쓰고, 고친 원고는 검수팀을 다시 부르지 않고 사장 차례(ready)로. 결재 문서는 만들지 않는다.
    준비가 덜 된 글(검수 중·삽화/한장요약 기다림·숫자 확인)은 '내 차례' 수에 세지 않는다. 검수 강도는 최근 must 비율로 조절한다."""
    rt, _ = env
    t = ready(rt)
    t.helpers_set(research=False, review=True)
    b = rt.blog
    b.request_articles([c["id"] for c in rt.db.q("SELECT id FROM bl_issues WHERE status='accepted' ORDER BY score DESC LIMIT 1")])
    a = next(x for x in b.asks() if x["kind"] == "article")
    pid = b.answer(a["id"], article_answer(a["ref"], "제목 신청 방법과 대상 총정리"))["post"]
    old = "2020-01-01T00:00:00"
    rt.db.x("UPDATE bl_posts SET created=? WHERE id=?", (old, pid))
    rt.db.set_setting("team_adopt_since", old)
    for x in [x for x in b.asks() if x["kind"] in ("rewrite", "naver")]:
        b.cancel(x["id"])
    t.adopt()
    w = rt.db.one("SELECT * FROM tm_work WHERE post_id=?", (pid,))
    seen = []
    t.call["B"] = fake({"pass": False, "checks": {"rule": True, "voice": True, "title": True, "facts": False},
                        "comments": [{"where": "지급일", "say": "출처에 없는 날짜", "must": True}], "summary": "날짜 확인", "note": ""}, seen)
    assert "prep" in b.view()["posts"]["pending"][0]
    assert t.review(w) == "rewrite" and len(seen) == 1
    assert "40~60%" in seen[0] and "한 번만" in seen[0]
    assert b.prep_why(b.post_row(pid)) == ["다시 쓰는 중"] and b.brief()["pending"] == 0
    h = b.prep_hand(pid)                            # v7.42: 기다리지 않고 내가 직접 — 고쳐 쓰기 요청문을 대화창으로
    assert h["ask"] and "검수팀 의견" in h["ask"]["prompt"] and h["chat_url"]
    assert f"/api/blog/post/{pid}/prep_hand" in h["claude"] and "고쳐 쓰기" in h["claude"] and "발행" in h["claude"]   # Claude 대화창에 붙여 넣을 지시문
    b.prep_hand(pid, take=h["ask"]["id"])
    assert str(h["ask"]["id"]) in (rt.db.get_setting("team_hand") or {})          # 작성 작업이 같은 글을 쓰지 않게
    # 작성팀이 고쳐 씀 → 2차 원고: 검수팀을 다시 부르지 않고 사장 차례
    w = rt.db.one("SELECT * FROM tm_work WHERE post_id=?", (pid,))
    t._set(w, stage="review", round=2)
    for x in rt.db.q("SELECT id FROM bl_asks WHERE status='open' AND ref=?", (pid,)):
        b.cancel(x["id"])
    assert t.review(rt.db.one("SELECT * FROM tm_work WHERE post_id=?", (pid,))) == "ready" and len(seen) == 1
    rv = b.rv(pid)
    assert rv["stage"] == "ready" and not rv["busy"] and rv["fixed"]
    assert not rt.db.one("SELECT id FROM tm_docs WHERE kind='reject' AND state='open'")
    nv = json.loads(b.post_row(pid)["naver"] or "null") or {"title": "x", "sections": []}
    if b._sheet_open(b.post_row(pid), nv):                       # 한장요약이 남아 있으면 갓 올라온 글은 '준비 중'
        rt.db.x("UPDATE bl_posts SET created=? WHERE id=?", (time.strftime("%Y-%m-%dT%H:%M:%S"), pid))
        assert "한장요약 기다림" in b.prep_why(b.post_row(pid))
        rt.db.x("UPDATE bl_posts SET created=? WHERE id=?", (old, pid))
    assert b.prep_why(b.post_row(pid)) == [] and b.brief()["pending"] == 1
    nv["warn"] = ["3600"]
    rt.db.x("UPDATE bl_posts SET naver=? WHERE id=?", (json.dumps(nv, ensure_ascii=False), pid))
    assert b.prep_why(b.post_row(pid)) == ["숫자 확인 필요"] and b.brief()["pending"] == 0
    # 강도: 최근 첫 원고 must 비율이 60%를 넘으면 너그럽게, 40% 밑이면 꼼꼼히
    t.b_rate = lambda: (10, 9)
    assert "너그럽게" in t._b_tone() and "40~60%" in t._b_tone()
    t.b_rate = lambda: (10, 2)
    assert "꼼꼼히" in t._b_tone()
    t.b_rate = lambda: (10, 5)
    assert "너그럽게" not in t._b_tone() and "꼼꼼히" not in t._b_tone()
    # 예전 기준으로 결재에 올라간 글은 한 번 꺼내 2차로 다시 확인
    w = rt.db.one("SELECT * FROM tm_work WHERE post_id=?", (pid,))
    t._set(w, stage="rejected", round=3)
    did = t.doc("reject", "x", "B", {"post": pid, "why": "y", "items": [], "rounds": 3})
    assert t.once_v738() == 1 and t.once_v738() == 0
    assert rt.db.one("SELECT state FROM tm_docs WHERE id=?", (did,))["state"] == "returned"
    assert rt.db.one("SELECT stage, round FROM tm_work WHERE post_id=?", (pid,))["round"] == 2


def test_cover_and_sheet_templates(tmp_path):
    """v7.43(사용자: "메인 사진 템플릿이 동일해서 단조로워, 5종 정도로. 한장요약 템플릿도 5종"): 대표 그림 다섯 짜임과 한장요약 다섯 꾸밈이
    글 번호로 돌아가며(이웃한 글은 늘 다르다) 쓰이고, 다섯 모두 실제로 그려진다. 한장요약 요청문은 템플릿이 달라도 글자 규칙이 같다."""
    from PIL import Image
    from moa import blog_art as BA, blog_thumbs as BT, blog_sheet as BS
    art = tmp_path / "a.jpg"
    Image.new("RGB", (1536, 1024), (120, 90, 60)).save(art)
    t = {"top": "남은 연차 정리", "big": "최대 25일", "sub": "수당 계산과 예외", "icons": [{"label": "계산", "icon": "calc"}, {"label": "일수", "icon": "calendar"}, {"label": "퇴직", "icon": "person"}]}
    assert [BT.pick(i) for i in range(5)] == [0, 1, 2, 3, 4] and len(BT.NAMES) == 5
    for k in range(1, 5):
        f = tmp_path / f"t{k}.jpg"
        assert BT.draw(k, str(f), str(art), t, k, "지원금") and Image.open(f).size == (1200, 1200)
        assert BT.draw(k, str(tmp_path / f"n{k}.jpg"), str(art), dict(t, icons=[]), k, "")       # 아이콘 없이도
    assert BA.thumb(str(tmp_path / "x.jpg"), str(art), t, 0, "")                                   # 0번은 원래 모양
    data = {"chip": "연차", "big": "25일", "sub": "계산", "panels": [{"kind": "list", "title": "요약", "items": ["가", "나"]}], "foot": "끝"}
    ps = [BS.fish_prompt(data, "연차", s) for s in range(5)]
    assert len(set(ps)) == 5 and all("한 글자도 바꾸지 말고" in p and "실존 인물·상표·가게 간판·국기" in p for p in ps)
    assert len(BS.SHEET_STYLES) == 5 and BS.sheet_style(1) != BS.sheet_style(2)


def test_flow_fixes_sheet_order_quota_and_solo_art(env, tmp_path):
    """v7.50 흐름 점검에서 고친 것: ① 한장요약은 준비가 끝난 글부터(오래된 순), 고쳐 쓰는 중인 글은 맨 뒤 ② 검수만 맡은 글(기본 글쓰기)은 조사팀 하루 몫에서 뺀다
    ③ 기본 글쓰기 글도 15분 지나도록 대표 그림이 없으면 작성팀이 그린다(방금 올라온 글은 쓴 작업에 맡긴다)."""
    rt, _ = env
    b, t = rt.blog, rt.team
    t.helpers_set(research=True, review=True)
    nv = {"title": "연차 수당 계산", "intro": ["a"], "thumb": {"top": "연차", "big": "최대 25일", "sub": "수당 계산"}, "art": ["서류와 계산기"],
          "compare": {"head": ["구분", "가", "나"], "rows": [["시간", "1", "2"], ["요일", "월", "화"]]}, "checklist": ["하나", "둘"],
          "key3": [{"title": "핵심", "points": ["가나다"]}], "one_line": "한 줄", "sections": [{"heading": "x", "lines": ["y"]}]}
    from datetime import timedelta
    from moa.blog import _iso as iso, _now as nowf
    ids = []
    for i, mins in enumerate((120, 60, 5)):
        at = iso(nowf() - timedelta(minutes=mins))
        ids.append(rt.db.x("INSERT INTO bl_posts(issue_id,title,keyword,status,naver,content,chk,level,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?)",
                           (0, f"글 {i}", f"키워드{i} 수당", "pending", json.dumps(dict(nv, title=f"글 {i}"), ensure_ascii=False), "{}", "{}", "pass", at, at)))
    old, mid, new = ids
    assert [x["post"] for x in b.sheet_todo(3)["sheets"]] == [old, mid, new]                       # 오래된 글부터
    rt.db.x("INSERT INTO bl_asks(kind,ref,prompt,status,created) VALUES('naver',?,?,'open',?)", (old, "고쳐", iso()))
    assert [x["post"] for x in b.sheet_todo(3)["sheets"]] == [mid, new, old]                       # 고쳐 쓰는 중인 글은 글이 바뀔 수 있어 맨 뒤
    rt.db.x("UPDATE bl_posts SET status='approved', approved=? WHERE id=?", (iso(), new))
    assert b.sheet_todo(1)["sheets"][0]["post"] == new                                             # 승인된 글이 가장 먼저
    rt.db.x("UPDATE bl_posts SET status='pending' WHERE id=?", (new,))
    # 조사팀 하루 몫
    n0 = t._today_works()
    rt.db.x("INSERT INTO tm_work(issue_id,src,post_id,stage,round,title,why,created,updated) VALUES(0,0,?,?,1,?,?,?,?)", (mid, "review", "글 1", t.ADOPT_WHY, iso(), iso()))
    assert t._today_works() == n0 and b.view()["helpers"]["picked_today"] == n0
    # 기본 글쓰기 글의 대표 그림
    t.save_cfg({"art": True})
    assert t.cfg()["open"]
    assert t.art_todo()["art"] == []                                                               # v7.60: 한장요약이 대표 이미지가 되는 글은 삽화를 따로 그리지 않는다
    b.save_cfg({"sheet_cover": False})                                                             # 그 설정을 끄면 예전처럼
    got = [x["post"] for x in t.art_todo()["art"]]
    assert old in got and mid in got and new not in got                                            # 5분 전에 올라온 글은 아직 내주지 않는다(쓴 작업이 먼저 그린다)
    # 자치구가 주어인 지역 소식은 선별 요청에 싣지 않는다(이름으로만 잡는다: 친구·연구·한국군 같은 말은 그대로)
    from moa.blog import LOCAL_HEAD
    assert LOCAL_HEAD.match("강남구, 겨울방학 영어캠프 40명 모집") and LOCAL_HEAD.match("강북구청, 학습 지원")
    assert not any(LOCAL_HEAD.match(x) for x in ("서울시, 청년월세 지원 확대", "친구, 가족과 함께", "한국군, 훈련 시작", "연구, 새 결과", "부여군, 군비 부담"))


def test_cover_from_sheet_header_one_fish_image(env, tmp_path):
    """글 하나에 fish.audio 그림 한 장(v7.60, 사용자: "이미지 두 개 요청하지 말고 한장요약 하나만 요청해서, 대표 이미지는 한장요약 상단 타이틀 이미지를 활용"):
    한장요약을 그릴 수 있는 글은 대표 삽화를 요청하지 않고(작성팀·글 상세 모두), 받은 한장요약의 제목 띠를 잘라 대표 이미지로 쓴다.
    자를 높이는 그린 쪽이 준 값 → 앱이 찾은 값 → 사람이 맞춘 값. 한장요약을 포기한 글(두 번 실패)은 예전처럼 대표 삽화를 요청한다."""
    from PIL import Image, ImageDraw
    from moa import blog_sheet as BS
    rt, _ = env
    b, t = rt.blog, rt.team
    t.helpers_set(research=True, review=False) if hasattr(t, "helpers_set") else None
    nv = {"title": "역삼 한우 3곳 가격 비교", "intro": ["a"], "art": ["접시에 담긴 한우"],
          "thumb": {"top": "역삼역 한우 특수부위", "big": "3곳 가격 비교", "sub": "룸·발렛·휴무 확인",
                    "icons": [{"label": "가격", "icon": "won"}, {"label": "시간", "icon": "clock"}, {"label": "주차", "icon": "car"}]},
          "compare": {"head": ["구분", "가 식당", "나 식당", "다 식당"], "rows": [["영업시간", "11:00~22:00", "11:30~22:00", "확인 필요"], ["쉬는 날", "확인 필요", "일요일", "확인 필요"]]},
          "checklist": ["상차림비 여부", "콜키지 가능 여부"], "key3": [{"title": "가격 표기", "points": ["안창살 100g 23,900원"]}],
          "one_line": "예약 전 가격·룸·휴무부터 확인", "sections": [{"heading": "x", "lines": ["y"]}]}
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    pid = rt.db.x("INSERT INTO bl_posts(issue_id,title,keyword,status,level,origin,naver,content,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?)",
                  (0, nv["title"], "역삼 한우", "pending", "pass", "team", json.dumps(nv, ensure_ascii=False), "{}", now, now))
    row = lambda: rt.db.one("SELECT * FROM bl_posts WHERE id=?", (pid,))
    assert b.cfg()["sheet_cover"] is True and b.sheet_cover(row())
    assert t._art_need(row()) == ""                                              # 대표 삽화는 요청하지 않는다
    job = next(x for x in b.sheet_todo()["sheets"] if x["post"] == pid)
    assert job["cover"] is True and "head" in job["head"] and "제목 띠만 따로 잘라 블로그 대표 이미지로" in job["prompt"]
    assert [x["post"] for x in b.sheet_todo(take=True)["sheets"]] == [pid] and b.sheet_todo(take=True)["sheets"] == []      # 내준 글은 잠깐 다시 내주지 않는다
    d = b.detail(pid)["cover"]
    assert d["need"] is False and d["from"] == "sheet" and d["prompt"] == ""
    assert b.art_state(row())["sheet"] is True and "한장요약 기다림" in b.prep_why(row()) and "대표 삽화 기다림" not in b.prep_why(row())
    # 가짜 fish 그림: 위 27%는 제목 띠(밝은 바탕에 글자 덩어리), 그 아래 카드(가로로 길게 이어진 윗변)
    im = Image.new("RGB", (768, 1024), (250, 250, 252))
    dr = ImageDraw.Draw(im)
    dr.rectangle([40, 60, 420, 110], fill=(20, 40, 120)); dr.rectangle([40, 130, 380, 200], fill=(10, 10, 20)); dr.ellipse([470, 30, 740, 250], fill=(200, 120, 60))
    dr.rectangle([24, 277, 744, 330], fill=(20, 60, 160)); dr.rectangle([24, 330, 744, 600], outline=(20, 60, 160), width=3)
    src = tmp_path / "g.png"
    im.save(src)
    cut, found = BS.head_cut(im)
    assert found and 0.25 <= cut <= 0.275
    assert BS.head_cut(Image.new("RGB", (768, 1024), (240, 240, 250))) == (BS.HEAD - 0.02, False)      # 못 찾으면 기본 자리
    b.fish_fetch = lambda urls: {"dir": str(tmp_path), "files": [{"ok": True, "name": "g.png"}]}
    url = "https://platform.r2.fish.audio/tasks/2026-12-12/" + "a" * 32 + "/0.png"
    v = b.sheet_ai_set(pid, url=url)["sheet_ai"]
    assert v["on"] and v["cover"] and v["head_how"] == "auto" and 0.25 <= v["head"] <= 0.275
    v = b.sheet_ai_set(pid, url=url, head=0.3)["sheet_ai"]
    assert v["head"] == 0.3 and v["head_how"] == "given"                         # 그린 쪽이 눈으로 잰 값이 먼저
    v = b.sheet_head(pid, d=-0.02)["sheet_ai"]
    assert v["head"] == 0.28 and v["head_how"] == "hand" and b.sheet_head(pid, head=0.99)["sheet_ai"]["head"] == BS.HEAD_HI
    b.sheet_head(pid, head=0.27)
    assert b.art_state(row()) is None and "한장요약 기다림" not in b.prep_why(row()) and not b.cover_missing(row())
    out = BS.head_cover(str(tmp_path / "c.jpg"), os.path.join(b.ego.dir, "img", f"p{pid}-sheetai.jpg"), 0.27, nv["thumb"], pid)
    w, h = Image.open(out).size
    assert w == 1200 and abs(h - (round(1024 * 0.27 * 1200 / 768) + 196)) <= 2    # 제목 띠 + 아이콘 줄
    assert Image.open(BS.head_cover(str(tmp_path / "c2.jpg"), os.path.join(b.ego.dir, "img", f"p{pid}-sheetai.jpg"), 0.27, {}, pid)).size[1] in (431, 432, 433)
    blocks = b.naver_blocks(pid, nv, row(), "", "맛집")                              # 실제 글 조각: 대표 이미지가 제목 띠로 만들어진다
    first = next(x["img"] for x in blocks if isinstance(x, dict) and x.get("img"))
    assert first.endswith(f"p{pid}-thumb.jpg") and Image.open(first).size[0] == 1200 and Image.open(first).size[1] < 700
    # v7.61: 예전 방식으로 대표 삽화를 이미 받은 글도 한장요약이 있으면 제목 띠가 대표 이미지다. 적어 둔 높이가 없으면 한 번 찾아 적는다
    art = str(tmp_path / "otter.jpg")
    Image.new("RGB", (1024, 1024), (90, 60, 40)).save(art)
    b.art_files = lambda _pid: [art]
    st = b._sheet_ai(); st[str(pid)].pop("head"); rt.db.set_setting("blog_sheet_ai", st)
    blocks = b.naver_blocks(pid, nv, row(), "", "맛집")
    first = next(x["img"] for x in blocks if isinstance(x, dict) and x.get("img"))
    assert first.endswith(f"p{pid}-thumb.jpg") and Image.open(first).size[1] < 700 and b.sheet_ai_view(pid)["head_how"] == "auto" and b.sheet_ai_view(pid)["cover"]
    del b.art_files
    # 글이 다시 쓰이면 예전 한장요약은 못 쓴다 → 다시 그릴 차례, 여전히 삽화는 요청하지 않는다
    nv["one_line"] = "바뀐 결론"
    rt.db.x("UPDATE bl_posts SET naver=? WHERE id=?", (json.dumps(nv, ensure_ascii=False), pid))
    assert b.sheet_cover(row()) and t._art_need(row()) == "" and b.sheet_ai_view(pid)["cover"] is False
    # 한장요약을 두 번 못 맞추면 포기 → 예전처럼 대표 삽화를 요청한다
    b.sheet_ai_set(pid, fail="x"); b.sheet_ai_set(pid, fail="y")
    assert not b.sheet_cover(row()) and "수달" in t._art_need(row()) and b.detail(pid)["cover"]["need"] is True
    # 설정을 끄면 예전 방식
    b.save_cfg({"sheet_cover": False})
    rt.db.x("UPDATE bl_posts SET naver=? WHERE id=?", (json.dumps(dict(nv, one_line="또 바뀜"), ensure_ascii=False), pid))
    assert not b.sheet_cover(row()) and t._art_need(row())
