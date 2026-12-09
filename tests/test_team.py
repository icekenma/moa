# -*- coding: utf-8 -*-
"""블로그(팀): 조사 → 작성(기존 요청) → 검수 → 발행 대기열, 반려는 결재로, 기록·경비·한도."""
import json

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
    assert t.review(w) == "rejected"
    assert rt.db.one("SELECT status FROM bl_posts WHERE id=?", (pid,))["status"] == "pending"      # 반려한 글은 나가지 않는다
    d = rt.db.one("SELECT * FROM tm_docs")
    assert d["kind"] == "reject" and d["no"].startswith("보고 제")
    with pytest.raises(ValueError):
        t.decide(d["id"], "publish")                # 검수팀이 반려한 글은 결재에서도 그대로 내보낼 수 없다
    t.decide(d["id"], "discard", "다음에")
    assert rt.db.one("SELECT status FROM bl_posts WHERE id=?", (pid,))["status"] == "rejected"
    assert rt.db.one("SELECT stage FROM tm_work")["stage"] == "dropped"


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
    t.inline = True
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
    t.inline = False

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
