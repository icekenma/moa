"""글감 지키기(v6.36): 모자라면 30분마다 다시 모으기, 오래 모자라면 기준 낮춤(표시), 오래된 뉴스 후보 빼기, 예약 작업의 할 일 판단."""
import json
import os
import sys
from datetime import datetime, timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from moa import blog as B  # noqa: E402
from moa import blog_supply as S  # noqa: E402
from moa.db import DB  # noqa: E402
from moa.runtime import Runtime  # noqa: E402

RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><item><title>%s</title><link>https://news.google.com/x</link></item></channel></rss>"""


class Clock:
    def __init__(self):
        self.t = datetime(2026, 12, 8, 9, 0)

    def __call__(self):
        return self.t


class Net:
    def __init__(self):
        self.n = 0

    def __call__(self, method, url, **kw):
        class R:
            status_code, ok, encoding, apparent_encoding = 200, True, "utf-8", "utf-8"
        r = R()
        if "news.google" in url or "trends.google" in url:
            self.n += 1
            r.content = RSS % f"새 이슈 {self.n}".encode()
        else:
            r.status_code, r.ok, r.content = 404, False, b""
        r.text = r.content.decode()
        r.raise_for_status = lambda: None
        return r


@pytest.fixture
def env(monkeypatch, tmp_path):
    from moa.broker import kiwoom as _kw
    _kw._SHARED.clear()
    clock = Clock()
    monkeypatch.setattr(B, "_now", clock)
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    rt = Runtime(DB(":memory:"), start_thread=False, data_dir=str(tmp_path))
    rt.blog.http = Net()
    rt.blog.save_cfg({"own_on": False, "daily_time": "08:30", "auto_on": True, "auto_posts": 5, "auto_morning": 3})
    yield rt, clock
    rt.stop()


def add_issue(rt, title, status, score=None, reason=None, source="뉴스", ago_h=1, clock=None):
    t = (clock.t if clock else datetime.now()) - timedelta(hours=ago_h)
    return rt.db.x("""INSERT INTO bl_issues(source,title,link,summary,traffic,related,nkey,fetched,status,reason,keyword,title_s,score,angle)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (source, title, "", "", "", "[]", B.norm_key(title), t.isoformat(timespec="seconds"), status, reason, title, title, score, "신청방법"))


def close_triage(rt):
    rt.db.x("UPDATE bl_asks SET status='done' WHERE kind='triage' AND status='open'")


def test_short_recollects_every_30_min_but_waits_for_open_triage(env):
    rt, clock = env
    st = rt.blog.supply.tick()
    assert st["tries"] == 1 and st["since"]                     # 모자라서 바로 다시 모음
    assert rt.db.one("SELECT id FROM bl_asks WHERE kind='triage' AND status='open'")
    clock.t += timedelta(minutes=40)
    assert rt.blog.supply.tick()["tries"] == 1                  # 선별이 아직 열려 있으면 기다린다
    close_triage(rt)
    clock.t += timedelta(minutes=10)
    assert rt.blog.supply.tick()["tries"] == 2                  # 선별이 끝나고 30분이 지났으면 다시 모은다
    close_triage(rt)
    clock.t += timedelta(minutes=10)
    assert rt.blog.supply.tick()["tries"] == 2                  # 30분 안에는 다시 안 모은다
    log = " ".join(x["msg"] for x in rt.blog.supply.view()["log"])
    assert "다시 모으기 2회째" in log and "모자라요" in log


def test_nothing_before_daily_time_or_when_auto_off(env):
    rt, clock = env
    clock.t = datetime(2026, 12, 8, 7, 0)
    assert rt.blog.supply.tick()["tries"] == 0
    clock.t = datetime(2026, 12, 8, 9, 0)
    rt.blog.save_cfg({"auto_on": False})
    assert rt.blog.supply.tick()["tries"] == 0


def test_enough_candidates_means_no_recollect(env):
    rt, clock = env
    for i in range(5):
        add_issue(rt, f"충분한 글감 {i}", "accepted", 80, clock=clock)
    st = rt.blog.supply.tick()
    assert st["tries"] == 0 and not st["since"] and rt.blog.supply.view()["msg"] == "오늘 몫은 채웠어요"


def test_relax_in_two_steps_marks_and_skips_rejected_or_narrow(env):
    rt, clock = env
    a = add_issue(rt, "점수 62 이슈", "rejected", 62, "점수 미달(62<70)", clock=clock)
    b = add_issue(rt, "점수 55 이슈", "rejected", 55, "점수 미달(55<70)", clock=clock)
    c = add_issue(rt, "해당자 적은 이슈", "rejected", 69, "해당되는 사람이 적어요", clock=clock)
    d = add_issue(rt, "선별이 버린 이슈", "rejected", None, "연예 이슈", clock=clock)
    e = add_issue(rt, "점수 45 이슈", "rejected", 45, "점수 미달(45<70)", clock=clock)
    old = add_issue(rt, "사흘 전 점수 66", "rejected", 66, "점수 미달(66<70)", ago_h=72, clock=clock)
    rt.blog.supply.tick()
    close_triage(rt)
    st = lambda i: rt.db.one("SELECT status, reason FROM bl_issues WHERE id=?", (i,))   # noqa: E731
    clock.t += timedelta(hours=2, minutes=5)
    rt.blog.supply.tick()
    assert st(a)["status"] == "accepted" and st(a)["reason"].startswith("기준 낮춤 1단계")
    assert st(b)["status"] == "rejected"                        # 1단계 기준(60점) 밑
    close_triage(rt)
    clock.t += timedelta(hours=2)
    rt.blog.supply.tick()
    assert st(b)["status"] == "accepted" and st(b)["reason"].startswith("기준 낮춤 2단계")
    for i in (c, d, e, old):                                    # 해당자 적음·버림·바닥(50점) 밑·이틀 지난 것은 그대로
        assert st(i)["status"] == "rejected"
    v = rt.blog.view()
    assert {x["id"]: x["relaxed"] for x in v["cands"]} == {a: True, b: True}
    assert v["supply"]["relaxed"] == 2 and v["supply"]["step"] == 2
    assert "기준을 70점 → 60점으로 낮춰 1개 채택" in " ".join(x["msg"] for x in v["supply"]["log"])


def test_relax_never_goes_below_floor(env, monkeypatch):
    rt, clock = env
    rt.blog.save_cfg({"min_score": 55})
    monkeypatch.setattr(S, "STEPS", ((2, 30),))
    add_issue(rt, "점수 49 이슈", "rejected", 49, "점수 미달(49<55)", clock=clock)
    rt.blog.supply.tick()
    close_triage(rt)
    clock.t += timedelta(hours=3)
    rt.blog.supply.tick()
    assert not rt.db.one("SELECT id FROM bl_issues WHERE status='accepted'")


def test_stops_recollecting_in_the_evening(env):
    rt, clock = env
    clock.t = datetime(2026, 12, 8, 20, 30)
    st = rt.blog.supply.tick()
    assert st["tries"] == 0 and st["done"]
    assert "오늘은 여기까지" in st["log"][-1]["msg"]


def test_stale_news_candidates_dropped_but_own_and_season_kept(env):
    rt, clock = env
    news = add_issue(rt, "나흘 전 뉴스", "accepted", 80, ago_h=96, clock=clock)
    fresh = add_issue(rt, "어제 뉴스", "accepted", 80, ago_h=20, clock=clock)
    season = add_issue(rt, "닷새 전 시즌", "accepted", 80, source="시즌", ago_h=120, clock=clock)
    own = add_issue(rt, "열흘 전 내 자료", "accepted", 88, source="내 자료", ago_h=240, clock=clock)
    rt.blog.supply.tick()
    st = lambda i: rt.db.one("SELECT status FROM bl_issues WHERE id=?", (i,))["status"]   # noqa: E731
    assert st(news) == "skipped" and st(fresh) == st(season) == st(own) == "accepted"


def test_auto_state_work_flag_and_morning_share(env):
    rt, clock = env
    a = rt.blog.auto_state()
    assert a["work"] is False and a["now"]["posts"] == 3       # 할 일(요청·후보)이 없으면 예약 작업은 바로 끝낸다
    add_issue(rt, "쓸 이슈", "accepted", 80, clock=clock)
    assert rt.blog.auto_state()["work"] is True
    for i in range(3):                                         # 오전에 이미 3편을 썼으면 오전 몫은 끝
        rt.db.x("INSERT INTO bl_posts(title,status,created,updated) VALUES(?,?,?,?)", (f"글{i}", "pending", B._iso(), B._iso()))
    a = rt.blog.auto_state()
    assert a["now"]["posts"] == 0 and a["work"] is False
    clock.t = datetime(2026, 12, 8, 14, 40)
    assert rt.blog.auto_state()["now"]["posts"] == 2           # 오후에는 하루 남은 만큼
    rt.blog._ask("triage", "선별 요청")
    clock.t = datetime(2026, 12, 8, 10, 40)
    assert rt.blog.auto_state()["work"] is True                # 선별 요청이 열려 있으면 오전 몫과 상관없이 할 일


def test_view_message_and_next_relax(env):
    rt, clock = env
    rt.blog.supply.tick()
    v = rt.blog.supply.view()
    assert v["short"] == 5 and "30분마다" in v["msg"]
    assert v["next_relax"] == (clock.t + timedelta(hours=2)).isoformat(timespec="seconds")
    assert json.dumps(v, ensure_ascii=False)


def test_triage_prompt_tells_focus_and_score_cut(env):
    """v6.99: 앱이 버리는 조건(다루는 주제·점수 문턱)을 선별 요청문에 미리 적는다 — 2026-12-10 채택 0건 사고."""
    rt, clock = env
    rt.blog.save_cfg({"focus": ["tax", "welfare", "policy", "finance"], "min_score": 70})
    add_issue(rt, "온누리상품권 할인", "new", clock=clock)
    aid = rt.blog.ensure_triage()
    p = rt.db.one("SELECT prompt FROM bl_asks WHERE id=?", (aid,))["prompt"]
    assert "[이 앱의 채택 조건]" in p and "세금(tax)" in p and "금융·연금(finance)" in p and "70점 미만은 버립니다" in p
    assert "여행(travel)" not in p
    # 점수 설명이 실제 계산과 같다: 수요4·광고4·시급4·지속2·해당4, 위험 low → 63점
    assert B.score_of({"demand": 4, "commercial": 4, "urgency": 4, "evergreen": 2, "reach": 4, "risk": "low"}, "") == 63
    close_triage(rt)
    rt.blog.save_cfg({"focus": []})
    add_issue(rt, "다른 이슈", "new", clock=clock)
    p = rt.db.one("SELECT prompt FROM bl_asks WHERE id=?", (rt.blog.ensure_triage(),))["prompt"]
    assert "다루는 주제" not in p and "점수:" in p
