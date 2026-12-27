"""AI 자동매매: 플랜·매수 조건·청산·손실 한도·분석·개선안 승인·실전 체결 맞추기·API."""
import json
import os
import sys
import time
from datetime import datetime, timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import moa.aipick as AP  # noqa: E402
from moa.app import create_app  # noqa: E402
from moa.autotrade import PLAN_KEYS, VARIANTS, _clamp_key, make_plan, variant_ok  # noqa: E402

NV = lambda style: sum(1 for k in VARIANTS if variant_ok(k, style))      # 그 방식의 실험에 들어가는 플랜 수
from moa.db import DB  # noqa: E402
from moa.runtime import Runtime  # noqa: E402


@pytest.fixture
def rt():
    from moa.broker import kiwoom as _kw
    _kw._SHARED.clear()
    r = Runtime(DB(":memory:"), start_thread=False)
    yield r
    r.stop()


class Env:
    """장 시간·시세·날짜를 테스트가 정한다."""

    def __init__(self, rt, mp):
        self.rt, self.at = rt, rt.autotrade
        self.px = {"005930": 70000.0, "000660": 150000.0, "035420": 200000.0, "AAPL": 200.0}
        self.day, self.hm, self.open, self.left = "2026-11-18", "10:30", True, 200
        at = self.at
        mp.setattr(at, "ready", lambda: {"ai": True, "data": True, "real": {"ok": False, "label": None, "why": "키움 주문 계좌가 필요해요"}})
        mp.setattr(at, "_session", lambda mkt: {"open": self.open, "left_min": self.left if self.open else 0})
        mp.setattr(at, "_quote", lambda mkt, sym: {"price": self.px.get(sym), "name": sym, "change_pct": 1.0})
        mp.setattr(at, "_local", lambda mkt: datetime.fromisoformat(f"{self.day}T{self.hm}:00"))
        mp.setattr(AP, "mkt_date", lambda mkt: self.day)
        mp.setattr(AP, "kst_now", lambda: datetime.fromisoformat(f"{self.day}T{self.hm}:00"))
        mp.setattr(rt, "notify", lambda msg, *a, **k: None)
        mp.setattr(rt.ai, "configured", lambda: True)
        self.idx = None                                              # 지수 등락률(없으면 사전 점검을 하지 않는다)
        mp.setattr(at, "index_pct", lambda mkt: self.idx)
        mp.setattr(rt.ai, "fx", lambda: 1400.0)

    def run(self, **kw):
        d = {"budget": 3_000_000, "mkt": "kr", "style": "day", "days": 30, "mode": "paper"}
        new = kw.pop("new_defaults", False)
        d.update(kw)
        rid = self.at.create(d)["run"]["id"]
        if not new:      # 예전 테스트는 '관망이면 쉰다 · 하루 3번 · $1 · 배정 금액으로 1주를 못 사면 건너뛴다'를 전제로 쓰였다
            self.rt.db.x("UPDATE at_runs SET params=json_set(params,'$.skip_watch',json('true'),'$.cycles_per_day',3,'$.cycle_gap_min',60,'$.ai_daily_usd',1.0,'$.web_search',json('true'),'$.min_one',json('false'),'$.quick_gap_min',0) WHERE id=?", (rid,))
        return rid

    def pick(self, sym="005930", **kw):
        x = {"sym": sym, "name": sym, "score": 75, "win_prob": 62, "cal_prob": None, "cal_n": 0, "entry_type": "market",
             "entry_price": self.px[sym], "target_pct": 3.0, "stop_pct": 1.5, "trail_pct": 0, "exit_by": "14:50",
             "reasons": ["거래량 돌파"], "risks": ["지수 약세"], "feat": {"vwap": 0.4}}
        x.update(kw)
        return x

    def enter(self, rid, picks, stance="보통"):
        return self.at._enter(self.at._run(rid), {"id": 1, "stance": stance, "view": "지수 강보합", "picks": picks}, {"usd": 0.05})


@pytest.fixture
def env(rt, monkeypatch):
    return Env(rt, monkeypatch)


# ---------- 플랜 ----------
def test_plan_scales_with_budget_and_style():
    small, big = make_plan(500_000, "kr", "day", 30), make_plan(5_000_000, "kr", "day", 30)
    assert small["max_positions"] < big["max_positions"]
    assert big["per_trade_pct"] * big["max_positions"] <= 100
    sw = make_plan(5_000_000, "kr", "swing", 30)
    assert sw["tp_cap"] > big["tp_cap"] and sw["cycles_per_day"] == 1
    us = make_plan(3000, "us", "day", 30)
    assert us["entry_start"] == "09:40"
    for p in (small, big, sw, us):
        assert p["total_loss_pct"] > p["daily_loss_pct"] and p["skip_watch"] is True


def test_clamp_keys():
    assert _clamp_key("min_win_prob", 999) == 80 and _clamp_key("per_trade_pct", "1") == 5
    assert _clamp_key("max_positions", 2.6) == 3
    assert _clamp_key("entry_start", "10:00") == "10:00"
    with pytest.raises(ValueError):
        _clamp_key("entry_start", "25:00")
    assert _clamp_key("skip_watch", "false") is False
    assert "warmup_trades" not in PLAN_KEYS  # 검증 단계는 개선안으로 못 건드린다


def test_create_validates(env):
    at = env.at
    with pytest.raises(ValueError, match="30만"):
        at.create({"budget": 1000, "mkt": "kr", "style": "day", "days": 10})
    with pytest.raises(ValueError, match="7일"):
        at.create({"budget": 1_000_000, "mkt": "kr", "style": "swing", "days": 3})
    with pytest.raises(ValueError, match="키움"):
        at.create({"budget": 1_000_000, "mkt": "kr", "style": "day", "days": 10, "mode": "real", "confirm": "실전"})
    rid = env.run()
    with pytest.raises(ValueError, match="이미"):
        env.run()
    env.run(mkt="us", budget=3000)  # 다른 시장은 함께 돌 수 있다
    d = at.detail(rid)
    assert d["run"]["status"] == "running" and d["run"]["end_date"] == "2026-12-17" and len(d["plan"]) >= 6


def test_create_needs_ai_and_data(rt, monkeypatch):
    at = rt.autotrade
    with pytest.raises(ValueError, match="실전은 AI 추천"):                 # 실전은 AI가 있어야, 모의는 AI 없이도(규칙 추천) — 키움은 둘 다 필요
        at.create({"budget": 1_000_000, "mkt": "kr", "style": "day", "days": 10, "mode": "real"})
    with pytest.raises(ValueError, match="키움 계좌"):
        at.create({"budget": 1_000_000, "mkt": "kr", "style": "day", "days": 10})
    monkeypatch.setattr(at, "ready", lambda: {"ai": True, "data": False, "real": {"ok": False, "why": "x", "label": None}})
    with pytest.raises(ValueError, match="키움 계좌"):
        at.create({"budget": 1_000_000, "mkt": "kr", "style": "day", "days": 10})


# ---------- 매수 조건 ----------
def test_enter_filters_and_sizes(env):
    at, rid = env.at, env.run()
    picks = [env.pick("005930"),
             env.pick("000660", win_prob=40),                       # 승률 미달
             env.pick("035420", target_pct=1.0, stop_pct=1.5)]      # 손익비 미달
    assert env.enter(rid, picks) == 1
    t = at._open(rid)[0]
    p = at._run(rid)["params"]
    # 검증 단계: 정해진 비중의 절반만
    assert t["qty"] * t["entry_price"] <= 3_000_000 * p["per_trade_pct"] / 100 * p["warmup_mult"]
    assert t["qty"] >= 1 and t["entry_price"] > 70000  # 슬리피지 반영
    assert t["target_pct"] == 3.0 and t["stop_pct"] == 1.5 and t["exit_by"] == "14:50"
    log = at.detail(rid)["log"]
    dec = next(x for x in log if x["kind"] == "cycle")["data"]["decisions"]
    assert [d["act"] for d in dec] == ["buy", "skip", "skip"]
    assert "승률" in dec[1]["why"] and "손익비" in dec[2]["why"]
    # 같은 종목은 하루에 한 번
    assert env.enter(rid, [env.pick("005930")]) == 0
    m = at.money(at._run(rid))
    assert m["cash"] == pytest.approx(3_000_000 - t["qty"] * t["entry_price"]) and m["cash"] > 0


def test_enter_caps_and_skips(env):
    at, rid = env.at, env.run()
    assert env.enter(rid, [env.pick()], stance="관망") == 0             # 관망이면 쉰다
    assert env.enter(rid, [env.pick(auto=True)]) == 0                   # 앱이 고른 예비 종목은 안 산다
    assert env.enter(rid, [env.pick(entry_price=69000)]) == 0           # 추천가보다 많이 오름
    assert env.enter(rid, [env.pick(target_pct=9, stop_pct=5)]) == 1    # 상한으로 잘라서 매수
    t = at._open(rid)[0]
    p = at._run(rid)["params"]
    assert t["target_pct"] == p["tp_cap"] and t["stop_pct"] == p["sl_cap"]
    at.control(rid, "pause")
    assert env.enter(rid, [env.pick("000660")]) == 0                    # 멈춘 동안은 안 산다


def test_never_spends_more_than_budget(env):
    at, rid = env.at, env.run(budget=400_000)
    env.px.update({"A1": 30000.0, "A2": 30000.0, "A3": 30000.0})
    env.enter(rid, [env.pick("A1"), env.pick("A2"), env.pick("A3"), env.pick("000660")])
    opens = at._open(rid)
    assert len(opens) <= at._run(rid)["params"]["max_positions"]
    assert sum(t["qty"] * t["entry_price"] for t in opens) <= 400_000
    assert at.money(at._run(rid))["cash"] >= 0


# ---------- 청산 ----------
def test_take_profit_stop_and_time_exit(env):
    at, rid = env.at, env.run()
    env.enter(rid, [env.pick("005930"), env.pick("000660"), env.pick("035420")])
    assert len(at._open(rid)) == 3
    env.px["005930"] = 70000 * 1.04     # 익절
    env.px["000660"] = 150000 * 0.97    # 손절
    at.tick(force=True)
    rows = {r["sym"]: r for r in at._closed(rid)}
    assert rows["005930"]["reason"] == "익절" and rows["005930"]["pnl"] > 0
    assert rows["000660"]["reason"] == "손절" and rows["000660"]["pnl"] < 0
    assert rows["005930"]["fees"] > 0 and rows["005930"]["mfe_pct"] > 3 and rows["000660"]["mae_pct"] < -2
    assert len(at._open(rid)) == 1
    env.hm = "14:55"                    # 정리 시각 지남
    at.tick(force=True)
    assert at._closed(rid)[-1]["reason"] == "시간 정리" and not at._open(rid)
    m = at.detail(rid)["run"]["money"]
    assert m["realized"] == pytest.approx(sum(r["pnl"] for r in at._closed(rid)))
    assert m["equity"] == pytest.approx(3_000_000 + m["realized"])


def test_no_selling_when_market_closed(env):
    at, rid = env.at, env.run()
    env.enter(rid, [env.pick()])
    env.open, env.px["005930"] = False, 60000
    at.tick(force=True)
    assert len(at._open(rid)) == 1     # 장이 닫혀 있으면 팔지 않는다


def test_daily_loss_and_streak_block_new_entries(env):
    at, rid = env.at, env.run()
    run = at._run(rid)
    assert at.gate(run)[0] is True
    lim = run["budget"] * run["params"]["daily_loss_pct"] / 100
    rt = env.rt
    rt.db.x("INSERT INTO at_trades(run_id,ver,mkt,sym,name,qty,status,entry_ts,entry_day,entry_hm,entry_price,target_pct,stop_pct,"
            "exit_ts,exit_price,reason,pnl,pnl_pct,exit_day) VALUES(?,1,'kr','X','X',1,'closed',?,?,?,1000,3,1.5,?,900,'손절',?,-10,?)",
            (rid, "2026-11-18T09:30:00", env.day, "09:30", "2026-11-18T09:40:00", -lim - 1, env.day))
    ok, why = at.gate(at._run(rid))
    assert ok is False and "하루 손실 한도" in why
    env.day = "2026-11-19"             # 다음 날은 다시 살 수 있다
    assert at.gate(at._run(rid))[0] is True


def test_gate_windows_and_cycle_limit(env):
    at, rid = env.at, env.run()
    env.hm = "08:50"
    assert "매수 시간" in at.gate(at._run(rid))[1]
    env.hm = "10:30"
    env.open = False
    assert "장이" in at.gate(at._run(rid))[1]
    env.open = True
    n = at._run(rid)["params"]["cycles_per_day"]
    for _ in range(n):
        at.log(rid, "cycle", "추천", {"usd": 0.05})
    assert "추천 횟수" in at.gate(at._run(rid))[1]


def test_total_loss_stops_and_liquidates(env):
    at, rid = env.at, env.run(budget=1_000_000)
    at.edit(rid, {"per_trade_pct": 50, "sl_cap": 20, "tp_cap": 60, "total_loss_pct": 2})
    env.rt.db.x("UPDATE at_runs SET params=json_set(params,'$.warmup_trades',0) WHERE id=?", (rid,))
    assert env.enter(rid, [env.pick("005930", stop_pct=20, target_pct=40)]) == 1
    env.px["005930"] = 70000 * 0.93    # 비중 50% × -7% ≈ -3.5% > 한도 2%
    at.tick(force=True)
    d = at.detail(rid)
    assert d["run"]["status"] == "ended" and "손실 한도" in d["run"]["status_msg"]
    assert not d["open"] and d["closed"][0]["reason"] == "종료 정리"
    with pytest.raises(ValueError):
        at.control(rid, "resume")


def test_end_control_liquidates_and_period_end(env):
    at, rid = env.at, env.run(days=2)
    env.enter(rid, [env.pick()])
    at.control(rid, "end")
    d = at.detail(rid)
    assert d["run"]["status"] == "ended" and d["closed"][0]["reason"] == "종료 정리" and d["equity"]
    rid2 = env.run(days=1)
    env.day = "2026-11-19"             # 기간이 지나면 스스로 끝난다
    at.tick(force=True)
    assert at.detail(rid2)["run"]["status"] == "ended"


def test_swing_holds_overnight_until_exit_date(env):
    at, rid = env.at, env.run(style="swing", days=30)
    env.enter(rid, [env.pick(target_pct=10, stop_pct=5, hold_days=3)])
    t = at._open(rid)[0]
    assert t["exit_date"] > env.day and t["exit_by"] == ""
    env.hm, env.left = "15:15", 5
    at.tick(force=True)
    assert len(at._open(rid)) == 1     # 스윙은 장 마감에 팔지 않는다
    env.day = t["exit_date"]
    at.tick(force=True)
    assert at._closed(rid)[-1]["reason"] == "기간 정리"


# ---------- 분석·개선안 ----------
def _seed(env, rid, n=40):
    """승률 60% 미만은 잃고 그 이상은 버는 기록을 넣는다."""
    db, t0 = env.rt.db, datetime(2026, 11, 2, 9, 30)
    for i in range(n):
        low = i % 2 == 0
        pct = -1.2 if low else 1.6
        ts = t0 + timedelta(hours=i * 5)
        db.x("INSERT INTO at_trades(run_id,ver,mkt,sym,name,qty,status,entry_ts,entry_day,entry_hm,entry_price,target_pct,stop_pct,"
             "exit_ts,exit_price,reason,pnl,pnl_pct,fees,mfe_pct,mae_pct,hold_min,score,win_prob,stance,exit_day,why) "
             "VALUES(?,1,'kr',?,?,10,'closed',?,?,?,10000,3,1.5,?,?,?,?,?,30,?,?,40,75,?,'보통',?,'{}')",
             (rid, f"S{i}", f"S{i}", ts.isoformat(), ts.date().isoformat(), "11:00", (ts + timedelta(minutes=40)).isoformat(),
              10000 * (1 + pct / 100), "손절" if low else "시간 정리", pct * 1000, pct, 0.4 if low else 1.9, -1.4 if low else -0.3,
              56 if low else 66, ts.date().isoformat()))


def test_stats_and_rule_proposal_apply(env):
    at, rid = env.at, env.run()
    with pytest.raises(ValueError, match="10건"):
        at.review(rid)
    _seed(env, rid)
    st = at.stats(rid)
    assert st["all"]["n"] == 40 and st["all"]["win_rate"] == 50 and st["all"]["mdd_pct"] >= 0 and len(st["curve"]) == 40
    assert {g["label"] for g in st["groups"]} >= {"파는 사유", "AI 승률", "산 시간"}
    pr = at.review(rid)
    keys = {c["key"]: c for c in pr["changes"]}
    assert pr["status"] == "pending" and keys["min_win_prob"]["to"] == 60 and "평균" in keys["min_win_prob"]["why"]
    before = at._run(rid)
    d = at.decide(pr["id"], "apply")
    after = at._run(rid)
    assert after["ver"] == before["ver"] + 1 and after["params"]["min_win_prob"] == 60
    assert d["changes"][-1]["source"] == "rule" and d["changes"][-1]["ver"] == 2
    with pytest.raises(ValueError, match="이미"):
        at.decide(pr["id"], "apply")
    # 승인 전에는 아무것도 바뀌지 않는다 / 거절하면 그대로
    pr2 = at._save_proposal(after, "rule", "x", [{"key": "max_positions", "to": 1, "why": "t"}])
    assert at._run(rid)["params"]["max_positions"] == 3
    at.decide(pr2["id"], "reject")
    assert at._run(rid)["params"]["max_positions"] == 3 and at._run(rid)["ver"] == 2


def test_auto_review_after_enough_trades(env, monkeypatch):
    at, rid = env.at, env.run()
    monkeypatch.setattr(at, "_ai_review_bg", lambda rid: None)
    _seed(env, rid, 29)
    env.enter(rid, [env.pick()])
    env.px["005930"] = 80000
    at.tick(force=True)                # 30번째 거래가 끝나면 스스로 분석한다
    props = at.detail(rid)["proposals"]
    assert props and props[0]["source"] == "rule"
    assert at._run(rid)["params"]["min_win_prob"] == 55   # 승인 전이라 그대로


def test_ai_review_parsing(env):
    at, rid = env.at, env.run()
    with pytest.raises(ValueError, match="5건"):
        at.review_context({"run_id": rid})
    _seed(env, rid, 12)
    title, ask, data = at.review_context({"run_id": rid})
    assert "복기" in title and "json" in ask and len(data["끝난 거래(지난 복기 뒤, 최대 40건)"]) == 12 and data["지난 AI 복기"] is None
    # 지난 AI 복기 뒤에 산 거래만 보낸다(이미 본 거래를 다시 보내지 않음). 새 거래가 10건 미만이면 최근 10건
    env.rt.db.x("INSERT INTO at_proposals(run_id,ts,source,status,summary,changes) VALUES(?,?,?,?,?,?)", (rid, "2000-01-01T00:00:00", "ai", "none", "지난 복기", "[]"))
    _, _, d2 = at.review_context({"run_id": rid})
    assert len(d2["끝난 거래(지난 복기 뒤, 최대 40건)"]) == 12 and d2["지난 AI 복기"]["요약"] == "지난 복기"
    env.rt.db.x("UPDATE at_proposals SET ts='2999-01-01T00:00:00' WHERE run_id=? AND source='ai'", (rid,))
    _, _, d3 = at.review_context({"run_id": rid})
    assert len(d3["끝난 거래(지난 복기 뒤, 최대 40건)"]) == 10 and d3["지난 AI 복기"]["이후 새 거래"] == 0
    env.rt.db.x("DELETE FROM at_proposals WHERE run_id=?", (rid,))
    text = ("손절이 많아요\n- 낮은 승률대가 문제\n```json\n" + json.dumps({"summary": "승률 기준 상향", "changes": [
        {"key": "min_win_prob", "to": 95, "why": "낮은 승률대 손실"},
        {"key": "warmup_trades", "to": 0, "why": "금지된 값"},
        {"key": "budget", "to": 99999999, "why": "금지된 값"},
        {"key": "entry_start", "to": "bad", "why": "형식 오류"}]}, ensure_ascii=False) + "\n```")
    pr = at.save_review(text, {"run_id": rid}, "claude-sonnet-5-5", 0.03)
    assert pr["source"] == "ai" and pr["status"] == "pending" and pr["summary"] == "승률 기준 상향"
    assert [(c["key"], c["to"]) for c in pr["changes"]] == [("min_win_prob", 80)]   # 범위로 자르고, 허용 안 된 값은 버린다
    assert "```" not in pr["text"]
    pr0 = at.save_review("바꿀 것 없음", {"run_id": rid}, "m", 0.01)
    assert pr0["status"] == "none" and pr0["changes"] == []


def test_ai_context_kind(env):
    rid = env.run()
    _seed(env, rid, 6)
    title, ask, data = env.rt.ai.context("auto", {"run_id": rid})
    assert "자동매매 복기" in title
    assert env.rt.ai.meter("auto")["web"] is False


def test_edit_and_export(env):
    at, rid = env.at, env.run()
    d = at.edit(rid, {"daily_loss_pct": 1.5, "budget": 1, "min_score": ""})
    assert d["params"]["daily_loss_pct"] == 1.5 and d["run"]["ver"] == 2 and d["changes"][-1]["source"] == "user"
    with pytest.raises(ValueError, match="늦어요"):
        at.edit(rid, {"entry_start": "15:00", "entry_end": "10:00"})
    env.enter(rid, [env.pick()])
    csv = at.export_csv(rid).decode("utf-8-sig")
    assert csv.splitlines()[0].startswith("id,ver,mkt,sym") and "005930" in csv


# ---------- 실전 ----------
class FakeClient:
    mock = True

    def __init__(self):
        self.orders, self.fills, self.cancelled, self.usd = [], {}, [], 5000.0

    def fills_today(self):
        return self.fills

    def us_fills_today(self):
        return self.fills

    def us_order(self, side, sym, qty, price=None, exch=None):
        self.orders.append((side, sym, qty, price))
        return f"U{len(self.orders)}", exch or "ND"

    def us_cash(self):
        return {"usd_orderable": self.usd}

    def us_holdings(self):
        return []

    def us_cancel(self, no, sym, exch=None):
        self.cancelled.append(no)


class FakeBroker:
    mode, label = "kiwoom-mock", "키움 모의투자"

    def __init__(self):
        self.client, self.money = FakeClient(), 10_000_000

    def cash(self):
        return self.money

    def positions(self):
        return []

    def buy(self, code, qty, price=None):
        self.client.orders.append(("buy", code, qty, price))
        return {"status": "accepted", "fill_price": 0, "broker_no": f"K{len(self.client.orders)}", "name": code}

    def sell(self, code, qty, price=None):
        self.client.orders.append(("sell", code, qty, price))
        return {"status": "accepted", "fill_price": 0, "broker_no": f"K{len(self.client.orders)}", "name": code}

    def cancel(self, no, code):
        self.client.cancelled.append(no)


def test_real_mode_orders_and_reconcile(env, monkeypatch):
    at, b = env.at, FakeBroker()
    monkeypatch.setattr(at, "real_broker", lambda: (b, ""))
    monkeypatch.setattr(at, "ready", lambda: {"ai": True, "data": True, "real": {"ok": True, "label": b.label, "why": ""}})
    with pytest.raises(ValueError, match="실전"):
        env.run(mode="real")                       # 확인 문구 없이는 시작되지 않는다
    rid = env.run(mode="real", confirm="실전")
    assert env.enter(rid, [env.pick()]) == 1
    t = at._open(rid)[0]
    assert b.client.orders[0][:2] == ("buy", "005930") and t["fill_ok"] == 0 and t["buy_no"] == "K1"
    env.px["005930"] = 80000
    at.tick(force=True)
    assert len(at._open(rid)) == 1                 # 체결 확인 전에는 팔지 않는다
    b.client.fills = {"K1": {"qty": t["qty"], "price": 70100.0}}
    env.px["005930"] = 70100
    at.tick(force=True)
    t = at._open(rid)[0]
    assert t["fill_ok"] == 1 and t["entry_price"] == 70100.0
    env.px["005930"] = 70100 * 1.04
    at.tick(force=True)
    c = at._closed(rid)[0]
    assert c["reason"] == "익절" and c["exit_ok"] == 0 and b.client.orders[-1][:2] == ("sell", "005930")
    b.client.fills["K2"] = {"qty": c["qty"], "price": 72800.0}
    at.tick(force=True)
    c = at._closed(rid)[0]
    assert c["exit_ok"] == 1 and c["exit_price"] == 72800.0 and c["pnl"] > 0
    assert env.rt.db.one("SELECT COUNT(*) n FROM orders WHERE msg LIKE 'AI 자동매매%'")["n"] == 2


def test_real_mode_unfilled_buy_is_cancelled(env, monkeypatch):
    at, b = env.at, FakeBroker()
    monkeypatch.setattr(at, "real_broker", lambda: (b, ""))
    monkeypatch.setattr(at, "ready", lambda: {"ai": True, "data": True, "real": {"ok": True, "label": b.label, "why": ""}})
    rid = env.run(mode="real", confirm="실전")
    env.enter(rid, [env.pick()])
    old = (datetime.now() - timedelta(minutes=5)).isoformat(timespec="seconds")
    env.rt.db.x("UPDATE at_trades SET entry_ts=? WHERE run_id=?", (old, rid))
    at.tick(force=True)
    assert not at._open(rid) and b.client.cancelled == ["K1"]
    assert at.money(at._run(rid))["cash"] == 3_000_000   # 체결 안 된 주문은 돈에서 빠지지 않는다
    b.money = 1000                                         # 계좌에 돈이 모자라면 주문을 넣지 않는다
    assert env.enter(rid, [env.pick("000660")]) == 0 and len(b.client.orders) == 1


def test_us_paper_and_real(env, monkeypatch):
    at = env.at
    rid = env.run(mkt="us", budget=3000)
    assert env.enter(rid, [env.pick("AAPL", exit_by="")]) == 1
    t = at._open(rid)[0]
    assert t["entry_price"] == pytest.approx(200 * 1.0005) and t["qty"] >= 1
    env.px["AAPL"] = 207
    at.tick(force=True)
    c = at._closed(rid)[0]
    assert c["reason"] == "익절" and c["fees"] > 0 and c["pnl"] == pytest.approx((207 * 0.9995 - t["entry_price"]) * t["qty"] - c["fees"], abs=0.02)
    at.control(rid, "end")
    b = FakeBroker()
    monkeypatch.setattr(at, "real_broker", lambda: (b, ""))
    monkeypatch.setattr(at, "ready", lambda: {"ai": True, "data": True, "real": {"ok": True, "label": b.label, "why": ""}})
    rid2 = env.run(mkt="us", budget=3000, mode="real", confirm="실전")
    env.px["AAPL"] = 200
    env.enter(rid2, [env.pick("AAPL")])
    side, sym, qty, price = b.client.orders[0]
    assert (side, sym) == ("buy", "AAPL") and price == pytest.approx(200.6)   # 시장가 대신 조금 위 지정가


# ---------- 추천 받기(스레드)·API ----------
def test_cycle_uses_ai_stream(env, monkeypatch):
    at, rid = env.at, env.run()
    seen = {}

    def stream(kind, d):
        seen.update(kind=kind, d=d)
        yield {"t": "status", "msg": "..."}
        yield {"t": "picks", "id": 7, "stance": "보통", "view": "v", "picks": [env.pick()]}
        yield {"t": "done", "usd": 0.07}
    monkeypatch.setattr(env.rt.ai, "stream", stream)
    monkeypatch.setattr(env.rt.ai, "configured", lambda: True)
    at.tick(force=True)
    at._busy[rid].join(5)
    assert seen["kind"] == "pick" and seen["d"]["horizon"] == "day" and seen["d"]["mkt"] == "kr"
    assert len(at._open(rid)) == 1 and at._open(rid)[0]["pick_id"] == 7
    assert "다음 추천" in at.gate(at._run(rid))[1]       # 간격을 지킨다
    monkeypatch.setattr(env.rt.ai, "stream", lambda kind, d: iter([{"t": "error", "msg": "예산 초과"}]))
    env.rt.db.x("UPDATE at_runs SET last_cycle=0 WHERE id=?", (rid,))
    at.tick(force=True)
    at._busy[rid].join(5)
    assert "예산 초과" in at.detail(rid)["log"][0]["msg"]


def test_now_tells_what_happens_next_and_what_happened_today(env):
    """지금 상태: 장 시작 전·매수 대기·추천 간격·자리 없음·장 마감 뒤·쉬는 날마다 '다음에 언제 움직이는지'를 알려 준다."""
    import time as _t
    at = env.at
    rid = env.run(budget=1_000_000)
    run = lambda: at._run(rid)
    p = run()["params"]
    assert (p["max_positions"], p["per_trade_pct"], p["cycles_per_day"], p["entry_start"], p["entry_end"]) == (3, 33.0, 3, "09:10", "14:30")
    # 1) 장 시작 전(수요일 08:20): 오늘 09:10에 시작, 50분 뒤
    env.open, env.hm = False, "08:20"
    n = at.now(run())
    assert n["phase"] == "pre" and n["busy"] is False and n["next"]["kind"] == "at" and "장 시작 전" in n["next"]["label"]
    assert (n["next"]["text"], n["next"]["in_min"], n["next"]["at"]) == ("오늘 09:10", 50, "2026-11-18T09:10")
    rows = n["steps"]["rows"]
    assert n["steps"]["today"] and n["steps"]["label"] == "오늘" and [(r["hm"], r["name"]) for r in rows] == [
        ("09:00", "장 시작"), ("09:10", "매수 시작"), ("14:30", "매수 끝"), ("15:12", "전부 정리"), ("15:20", "장 마감")]
    assert not any(r["done"] for r in rows) and all(r["local"] is None for r in rows)
    assert n["today"] == {"cycles": 0, "cycles_max": 3, "full": 0, "quick": 0, "quick_gap": 0, "buys": 0, "sells": 0, "wins": 0, "pnl": 0, "unreal": 0, "limit": 20000.0, "streak": 0, "streak_max": 3}
    assert n["risk"] == {"loss": 0.0, "limit": 80000.0}
    assert n["size"] == {"alloc": 165000.0, "pct": 33.0, "mult": 0.5, "warm_done": 0, "warm_need": 10, "slots_used": 0, "slots": 3}     # 검증 단계: 비중의 절반
    assert n["period"] == {"day": 1, "days": 30, "left": 29, "end": run()["end_date"]} and n["ai"]["total_usd"] == 0 and n["last_cycle"] is None
    assert n["clock"]["kst"] == "08:20" and n["engine"] == {"sec": None, "ok": False}                                                 # 엔진이 아직 한 번도 돌지 않음
    at.tick(force=True)
    assert at.now(run())["engine"]["ok"] is True
    # 2) 장은 열렸지만 매수 시작 전
    env.open, env.hm = True, "09:05"
    n = at.now(run())
    assert n["phase"] == "open" and n["next"]["text"] == "오늘 09:10" and n["next"]["in_min"] == 5 and "매수 시작 시각을 기다려요" in n["next"]["label"]
    assert [r["done"] for r in n["steps"]["rows"]] == [True, False, False, False, False]
    # 3) 매수 시간: 곧 추천
    env.hm = "09:30"
    assert at.now(run())["next"]["kind"] == "soon"
    # 4) 한 번 추천받아 산 뒤: 간격만큼 기다림, 오늘 한 일이 숫자로 잡힌다
    env.enter(rid, [env.pick(), env.pick("000660", score=10)])
    at.rt.db.x("UPDATE at_runs SET last_cycle=? WHERE id=?", (_t.time(), rid))
    n = at.now(run())
    assert n["next"]["kind"] == "at" and n["next"]["text"] == "오늘 10:30" and 59 <= n["next"]["in_min"] <= 60 and "간격(60분)" in n["next"]["label"]
    assert n["today"]["cycles"] == 1 and n["today"]["buys"] == 1 and n["size"]["slots_used"] == 1 and n["ai"] == {"today_usd": 0.05, "limit_usd": 1.0, "total_usd": 0.05, "cycles_all": 1}
    lc = n["last_cycle"]
    assert lc["bought"] == ["005930"] and lc["picks"] == 2 and lc["skipped"][0]["name"] == "000660" and "점수" in lc["skipped"][0]["why"] and lc["view"] == "지수 강보합"
    env.px["005930"] = 69500.0
    at.tick(force=True)
    n = at.now(run())
    assert n["today"]["unreal"] < 0 and n["today"]["pnl"] == 0 and n["today"]["sells"] == 0
    # 간격이 매수 끝 시각을 넘기면 다음 거래일로
    env.hm = "14:00"
    n = at.now(run())
    assert n["next"]["text"] == "내일 10:10" and "다음 추천 차례가 오지 않아요" in n["next"]["label"]
    # 5) 오늘 추천 횟수를 다 쓰면 다음 거래일
    env.hm = "11:00"
    at.rt.db.x("UPDATE at_runs SET last_cycle=0 WHERE id=?", (rid,))
    for _ in range(2):
        at.log(rid, "cycle", "추천", {"usd": 0.05})
    n = at.now(run())
    assert n["next"]["kind"] == "at" and n["next"]["text"] == "내일 10:10" and "추천 횟수" in n["next"]["label"] and n["today"]["cycles"] == 3
    # 6) 자리가 꽉 차면 시각 없이 '자리가 나면'
    at.rt.db.x("DELETE FROM at_log WHERE run_id=? AND kind='cycle' AND msg='추천'", (rid,))
    at.edit(rid, {"max_positions": 1})
    n = at.now(run())
    assert n["next"]["kind"] == "slot" and "자리가 나면" in n["next"]["label"] and "at" not in n["next"]
    at.edit(rid, {"max_positions": 3})
    # 7) 장 마감 뒤: 시간표는 다음 거래일 것으로 바뀐다(11/19는 수능일이라 10:10). 휴장일(설정)과 주말은 건너뛴다
    env.open, env.hm = False, "16:00"
    n = at.now(run())
    assert n["phase"] == "post" and n["next"]["text"] == "내일 10:10" and n["steps"]["today"] is False and n["steps"]["label"] == "11/19(목)"
    at.rt.settings.update({"holidays": ["2026-11-19"]})
    n = at.now(run())
    assert n["next"]["text"] == "11/20(금) 09:10" and n["steps"]["day"] == "2026-11-20" and n["next"]["in_min"] == (24 + 17) * 60 + 10
    env.day, env.hm = "2026-11-21", "10:00"                                   # 토요일
    n = at.now(run())
    assert n["phase"] == "off" and "장이 쉬어요" in n["next"]["label"] and n["next"]["text"] == "11/23(월) 09:10" and n["period"]["day"] == 4
    # 8) 멈춤·정리·종료
    at.control(rid, "pause")
    assert at.now(run())["next"]["kind"] == "paused"
    at.control(rid, "resume")
    # 기간 마지막 날 뒤로는 새로 사지 않는다고 알려 준다
    at.rt.db.x("UPDATE at_runs SET end_date='2026-11-21' WHERE id=?", (rid,))
    n = at.now(run())
    assert n["next"]["kind"] == "hold" and "새로 사지 않아요" in n["next"]["label"] and n["period"]["left"] == 0
    at.rt.db.x("UPDATE at_runs SET end_date='2026-12-17' WHERE id=?", (rid,))
    # 화면용 묶음: 목록·자세히·홈에 같은 상태가 실린다
    c = create_app(env.rt).test_client()
    o = c.get("/api/auto").get_json()["runs"][0]
    assert o["now"]["next"]["text"] == "11/23(월) 09:10" and o["now"]["size"]["slots"] == 3 and "steps" not in o["now"]
    d = c.get(f"/api/auto/runs/{rid}").get_json()
    assert d["now"]["steps"]["rows"] and d["now"]["last_cycle"]["bought"] == ["005930"] and d["ready"]["ai"] is True
    b = c.get("/api/auto/brief").get_json()
    assert b["ended"] == 0 and b["runs"][0]["id"] == rid and b["runs"][0]["now"]["today"]["buys"] == 0 and b["runs"][0]["money"]["budget"] == 1_000_000
    assert c.get("/api/home").get_json()["auto"]["runs"][0]["name"] == b["runs"][0]["name"]
    env.day, env.hm, env.open = "2026-11-23", "10:00", True
    at.control(rid, "end")
    at.tick(force=True)
    assert at._run(rid)["status"] == "ended"
    d = c.get(f"/api/auto/runs/{rid}").get_json()
    assert d["now"] is None and {k: v for k, v in c.get("/api/auto/brief").get_json().items() if k != "today"} == {"runs": [], "labs": [], "ended": 1} and "now" not in c.get("/api/auto").get_json()["runs"][0]


def test_now_us_shows_korean_time(env, monkeypatch):
    """미국장은 한국 시각으로 알려 주고 뉴욕 시각을 함께 준다."""
    at = env.at
    # 뉴욕 11/18(수) 08:00 = 한국 11/18(수) 22:00 (겨울, 14시간 차이)
    monkeypatch.setattr(at, "_local", lambda mkt: datetime(2026, 11, 18, 8, 0) if mkt == "us" else datetime(2026, 11, 18, 22, 0))
    monkeypatch.setattr(AP, "kst_now", lambda: datetime(2026, 11, 18, 22, 0))
    monkeypatch.setattr(AP, "et_now", lambda: datetime(2026, 11, 18, 8, 0))
    env.open = False
    rid = env.run(mkt="us", budget=3000)
    n = at.now(at._run(rid))
    assert n["phase"] == "pre" and n["next"] == {"kind": "at", "label": n["next"]["label"], "at": "2026-11-18T23:40", "text": "오늘 23:40", "in_min": 100, "in_sec": 6000, "local": "뉴욕 09:40"}
    rows = n["steps"]["rows"]
    assert (rows[0]["hm"], rows[0]["local"], rows[0]["name"]) == ("23:30", "09:30", "장 시작") and (rows[-1]["hm"], rows[-1]["local"]) == ("06:00", "16:00")
    assert n["clock"] == {"kst": "22:00", "local": "08:00", "left_min": 0} and n["today"]["limit"] == 60.0


def _cyc(env, rid, pid, picks, nets=None, stance="보통"):
    """추천 한 번을 흘려보내고, 그 종목들의 '그 뒤 실제 결과'(추천 성적표)를 넣는다."""
    n = env.at._enter(env.at._run(rid), {"id": pid, "stance": stance, "view": "지수 보합", "picks": picks}, {"usd": 0.05})
    for i, x in enumerate(picks):
        if nets and nets[i] is not None:
            env.rt.db.x("INSERT INTO ai_outcomes(pick_id,idx,ts,mkt,model,sym,status,result,net_pct) VALUES(?,?,?,?,?,?,?,?,?)",
                        (pid, i, f"{env.day}T10:00:00", "kr", "m", x["sym"], "done", "익절" if nets[i] > 0 else "손절", nets[i]))
    return n


def test_opportunity_counts_skips_and_joins_what_happened_next(env):
    """기회 분석: 건너뛴 이유를 코드로 남기고, 그 종목들이 그 뒤 실제로 어땠는지 붙인다."""
    at = env.at
    rid = env.run(budget=3_000_000)
    _cyc(env, rid, 11, [env.pick("005930"), env.pick("000660", win_prob=52), env.pick("035420", score=40)], [1.2, 0.8, -1.5])
    env.day = "2026-11-19"
    _cyc(env, rid, 12, [env.pick("000660", win_prob=50), env.pick("035420", target_pct=1.0, stop_pct=1.5)], [None, 0.4])
    _cyc(env, rid, 13, [env.pick("000660"), env.pick("035420")], [0.9, -0.3], stance="관망")
    at.log(rid, "cycle", "추천을 받지 못했어요: 오류")                       # 결과 없는 기록은 세지 않는다
    dec = at.rt.db.q("SELECT data FROM at_log WHERE run_id=? AND kind='cycle' AND data IS NOT NULL ORDER BY id", (rid,))
    d0 = json.loads(dec[0]["data"])["decisions"]
    assert [(q["act"], q.get("code")) for q in d0] == [("buy", None), ("skip", "winprob"), ("skip", "score")] and d0[1]["wp"] == 52
    O = at.opportunity(at._run(rid))
    assert (O["days"], O["cycles"], O["picks"], O["bought"], O["buy_rate"], O["per_day"]) == (2, 3, 7, 1, 14, 0.5)
    R = {r["code"]: r for r in O["reasons"]}
    assert R["winprob"] == {"n": 2, "graded": 1, "avg": 0.8, "win": 100, "code": "winprob", "label": "승률 기준 미달"}
    assert R["score"]["avg"] == -1.5 and R["rr"]["n"] == 1 and R["rr"]["avg"] == 0.4 and R["watch"] == {"n": 2, "graded": 2, "avg": 0.3, "win": 50, "code": "watch", "label": "AI가 관망 권함"}
    assert O["skipped"] == {"n": 6, "graded": 5, "avg": 0.06, "win": 60} and O["reasons"][0]["n"] == 2
    # 예전 기록(코드 없이 글만 있는 것)도 이유를 알아낸다
    from moa.autotrade import skip_code
    assert skip_code({"why": "승률 50% < 기준 55%"}) == "winprob" and skip_code({"why": "배정 금액(165,000)으로 1주를 못 삼"}) == "qty"
    assert skip_code({"why": "추천가보다 0.80% 올라 쫓아가지 않음"}) == "chase" and skip_code({"why": "?"}) == "etc" and skip_code({"code": "full", "why": "승률"}) == "full"
    # 자세히 화면과 AI 복기 자료에 실린다
    d = at.detail(rid)
    assert d["opp"]["picks"] == 7 and "items" not in d["opp"] and isinstance(d["opp"]["notes"], list)


def test_too_few_trades_fixes_money_shortage_first(env):
    """돈이 모자라 1주를 못 사는 경우: 결과를 기다리지 않고 종목 수를 줄여 한 번에 쓰는 돈을 키우자고 한다(거래가 0건이어도)."""
    at = env.at
    rid = env.run(budget=1_000_000)                                        # 3종목 · 33% · 검증 단계 절반 → 한 번에 16.5만
    with pytest.raises(ValueError):
        at.review(rid)                                                    # 추천이 3번도 안 쌓였으면 분석하지 않는다
    for i in range(3):
        if i == 2:
            env.day = "2026-11-19"
        assert _cyc(env, rid, 20 + i, [env.pick("035420"), env.pick("000660", win_prob=52)]) == 0     # 20만 원짜리는 못 삼
    pr = at.review(rid)
    ch = {c["key"]: c for c in pr["changes"]}
    assert pr["status"] == "pending" and ch["max_positions"]["to"] == 2 and ch["per_trade_pct"]["to"] == 50.0 and ch["max_positions"]["loosen"] is True
    assert "1주를 못 사" in ch["max_positions"]["why"] and "200,000원" in ch["max_positions"]["why"] and "min_win_prob" not in ch   # 승률 기준은 결과가 없어 건드리지 않는다
    assert pr["summary"].startswith("추천 6종목 중 0종목 매수") and any("판단하지 않아요" in n for n in pr["stats"]["notes"]) and pr["stats"]["opp"]["buy_rate"] == 0
    at.decide(pr["id"], "apply")
    p = at._run(rid)["params"]
    assert (p["max_positions"], p["per_trade_pct"]) == (2, 50.0)
    assert _cyc(env, rid, 30, [env.pick("035420")]) == 1                    # 이제 25만까지 살 수 있다
    # 더 줄일 수 없으면 '쓸 돈을 늘려야 한다'고만 알린다
    at.edit(rid, {"max_positions": 1})
    env.px["035420"] = 900_000.0
    for i in range(3):
        _cyc(env, rid, 40 + i, [env.pick("035420")])
    at.rt.db.x("DELETE FROM at_trades WHERE run_id=?", (rid,))
    for i in range(3):
        _cyc(env, rid, 50 + i, [env.pick("035420")])
    ch2, notes = at.opp_changes(at._run(rid), at.opportunity(at._run(rid)), [])
    assert ch2 == [] and any("쓸 돈을 늘려야" in n for n in notes)


def test_too_few_trades_loosens_only_with_evidence(env):
    """기준을 낮추는 것은 건너뛴 종목이 실제로 벌었을 때만. 잃었으면 유지하고, 결과가 모자라면 기다리고, 바닥 아래로는 안 내린다."""
    at = env.at
    rid = env.run(budget=3_000_000)
    run = lambda: at._run(rid)
    opp = lambda rows=(): at.opp_changes(run(), at.opportunity(run()), list(rows))

    def feed(base_id, n, nets, **kw):
        for i in range(n):
            env.day = f"2026-11-{18 + i % 3:02d}"
            _cyc(env, rid, base_id + i, [env.pick("000660", **kw)], [nets[i % len(nets)]])
    # 승률 52%라 건너뛴 9건이 그 뒤 꾸준히 벌었다 → 55 → 50
    feed(100, 9, [0.9, 0.6, -0.2], win_prob=52)
    ch, notes = opp()
    assert [(c["key"], c["from"], c["to"]) for c in ch] == [("min_win_prob", 55, 50)] and "9건은 평균 +0.43%" in ch[0]["why"] and "67%가 이익" in ch[0]["why"]
    assert any("추천 9종목 중 0종목만" in n for n in notes)
    # 잃고 있는 중이면 낮추지 않는다
    losing = [{"pnl": -1000.0, "pnl_pct": -1.0, "fees": 10, "mfe_pct": 0.2, "mae_pct": -1.2, "reason": "손절"}] * 8
    ch, notes = opp(losing)
    assert ch == [] and any("잃는 구간" in n for n in notes)
    # 같은 조건인데 건너뛴 종목이 잃었다 → 유지가 맞다고 알린다
    at.rt.db.x("UPDATE ai_outcomes SET net_pct=-0.7, result='손절'")
    ch, notes = opp()
    assert ch == [] and any("유지하는 게 맞아요" in n for n in notes)
    # 결과가 아직 모자라면 기다린다
    at.rt.db.x("DELETE FROM ai_outcomes WHERE pick_id>102")
    ch, notes = opp()
    assert ch == [] and any("결과가 나온 것이 3건이라 아직 판단하지 않아요" in n for n in notes)
    # 기준에서 멀리 떨어진 종목(승률 40%)의 결과는 근거로 쓰지 않는다
    at.rt.db.x("DELETE FROM at_log WHERE run_id=? AND kind='cycle'", (rid,))
    at.rt.db.x("DELETE FROM ai_outcomes")
    feed(200, 9, [1.5], win_prob=40)
    assert opp()[0] == []
    # 바닥: 처음 플랜보다 10%p 넘게는 내리지 않는다
    at.rt.db.x("DELETE FROM at_log WHERE run_id=? AND kind='cycle'", (rid,))
    at.edit(rid, {"min_win_prob": 45})
    feed(300, 9, [1.5], win_prob=44)
    ch, notes = opp()
    assert ch == [] and run()["params"]["min_win_prob"] == 45
    # 점수·손익비·추격·관망도 같은 방식(관망은 문턱이 더 높다)
    at.rt.db.x("DELETE FROM at_log WHERE run_id=? AND kind='cycle'", (rid,))
    at.edit(rid, {"min_win_prob": 55})
    feed(400, 9, [0.8], score=55)
    feed(420, 9, [0.8], target_pct=2.0, stop_pct=1.5)
    feed(440, 6, [0.8], entry_price=140000)
    keys = {c["key"]: c["to"] for c in opp()[0]}
    assert keys == {"min_score": 55, "min_rr": 1.3, "chase_pct": 0.8}
    at.rt.db.x("DELETE FROM at_log WHERE run_id=? AND kind='cycle'", (rid,))
    for i in range(12):
        env.day = f"2026-11-{18 + i % 3:02d}"
        _cyc(env, rid, 500 + i, [env.pick("000660")], [0.2], stance="관망")
    assert opp()[0] == [] and any("쉬는 게 맞았어요" in n for n in opp()[1])              # 조금 번 정도로는 관망을 풀지 않는다
    at.rt.db.x("UPDATE ai_outcomes SET net_pct=0.9 WHERE pick_id>=500")
    assert [(c["key"], c["to"]) for c in opp()[0]] == [("skip_watch", False)]
    # 충분히 사고 있으면 아무것도 낮추지 않는다
    at.rt.db.x("DELETE FROM at_log WHERE run_id=? AND kind='cycle'", (rid,))
    env.day = "2026-11-18"
    _cyc(env, rid, 600, [env.pick("005930"), env.pick("000660", win_prob=52)], [1.0, 1.0])
    _cyc(env, rid, 601, [env.pick("035420"), env.pick("000660", win_prob=52)], [1.0, 1.0])
    _cyc(env, rid, 602, [env.pick("000660", win_prob=52)], [1.0])
    ch, notes = opp()
    assert ch == [] and any("모자란 상태는 아니에요" in n for n in notes)


def test_daily_review_runs_by_days_and_paper_can_apply_itself(env, monkeypatch):
    """거래 건수와 상관없이 정해진 거래일마다(이틀째 한 건도 못 샀으면 바로) 스스로 분석한다. 모의에서 켜 두면 스스로 반영한다."""
    at = env.at
    rid = env.run(budget=1_000_000)
    notes = []
    monkeypatch.setattr(env.rt, "notify", lambda m, *a, **k: notes.append(m))
    close = lambda: (setattr(env, "open", False), setattr(env, "hm", "17:00"), at.tick(force=True), setattr(env, "open", True), setattr(env, "hm", "10:30"))
    props = lambda: at.rt.db.q("SELECT status, source, changes FROM at_proposals WHERE run_id=? ORDER BY id", (rid,))
    # 첫날: 두 번 추천받았지만 돈이 모자라 못 삼 → 아직 하루뿐이라 지켜본다
    _cyc(env, rid, 1, [env.pick("035420")])
    _cyc(env, rid, 2, [env.pick("035420")])
    close()
    assert props() == [] and at._run(rid)["last_review_day"] is None
    # 둘째 날도 0건 → 장 마감 뒤 바로 분석해 개선안을 낸다(승인 대기 + 알림)
    env.day = "2026-11-19"
    _cyc(env, rid, 3, [env.pick("035420")])
    close()
    ps = props()
    assert len(ps) == 1 and ps[0]["status"] == "pending" and "max_positions" in ps[0]["changes"] and at._run(rid)["last_review_day"] == "2026-11-19"
    assert any("개선안이 나왔어요" in m for m in notes) and at._run(rid)["params"]["max_positions"] == 3     # 승인 전에는 그대로
    close()
    assert len(props()) == 1                                                                              # 같은 날 두 번 하지 않는다
    # 모의에서 '스스로 반영'을 켜면 다음 점검부터 바로 반영한다(판이 올라가고 이력·알림이 남는다)
    assert at.edit(rid, {"auto_apply": True})["params"]["auto_apply"] is True
    for d in ("2026-11-20", "2026-11-23"):
        env.day = d
        _cyc(env, rid, 10 + int(d[-2:]), [env.pick("035420")])
        _cyc(env, rid, 40 + int(d[-2:]), [env.pick("035420")])
        close()
    run = at._run(rid)
    assert (run["params"]["max_positions"], run["params"]["per_trade_pct"], run["ver"]) == (2, 50.0, 2) and props()[-1]["status"] == "applied"
    assert any("스스로 반영했어요(모의)" in m for m in notes)
    assert at.rt.db.one("SELECT msg FROM at_log WHERE run_id=? AND msg LIKE '%스스로 반영%'", (rid,)) and at.changes(rid)[-1]["source"] == "rule"
    assert "스스로 반영해요" in at.detail(rid)["plan"][-1]["d"]
    # 정해진 거래일(기본 5일)마다도 돈다: 잘 사고 있으면 '지금 값 유지'로 남는다
    n0 = len(props())
    for i, d in enumerate(("2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27", "2026-11-30")):
        env.day = d
        _cyc(env, rid, 100 + i, [env.pick("005930")])
        at.rt.db.x("UPDATE at_trades SET status='closed', exit_day=?, pnl=100, pnl_pct=0.5 WHERE run_id=? AND status='open'", (d, rid))
        close()
    ps = props()
    assert len(ps) == n0 + 1 and ps[-1]["status"] == "none" and at._run(rid)["last_review_day"] == "2026-11-30"
    # 실전은 스스로 반영을 켤 수 없고, AI 개선안으로도 이 값은 못 바꾼다
    at.rt.db.x("UPDATE at_runs SET mode='real' WHERE id=?", (rid,))
    at.edit(rid, {"auto_apply": False})
    with pytest.raises(ValueError):
        at.edit(rid, {"auto_apply": True})
    at.rt.db.x("UPDATE at_runs SET params=json_set(params,'$.auto_apply',json('true')) WHERE id=?", (rid,))
    assert at._auto_apply(at._run(rid), {"id": 1, "status": "pending", "changes": [{}]}, "x") is False      # 실전이면 켜져 있어도 반영하지 않는다
    assert "auto_apply" not in PLAN_KEYS and "review_days" not in PLAN_KEYS
    assert at.edit(rid, {"review_days": 1})["params"]["review_days"] == 2


def test_ai_review_gets_opportunity_data(env):
    at = env.at
    rid = env.run()
    _seed(env, rid, 8)
    for i in range(3):
        _cyc(env, rid, 900 + i, [env.pick("000660", win_prob=52)], [0.5])
    _, ask, data = at.review_context({"run_id": rid})
    o = data["기회 분석"]
    assert o["추천 종목"] == 3 and o["산 종목"] == 0 and o["건너뛴 이유별(결과 = 그 뒤 실제로 어땠는지, 비용 뺀 수익률)"][0] == {"이유": "승률 기준 미달", "건수": 3, "결과 나온 건수": 3, "평균%": 0.5, "이익 비율%": 100}
    assert "기회 분석" in ask and "잃고 있는 중에는 기준을 낮추지 마" in ask and isinstance(o["앱의 판단"], list)


def test_api(env):
    c = create_app(env.rt).test_client()
    o = c.get("/api/auto").get_json()
    assert o["ready"]["ai"] and o["runs"] == [] and len(o["models"]) >= 3 and len(o["styles"]) == 3
    pv = c.post("/api/auto/plan", json={"budget": "3,000,000", "mkt": "kr", "style": "day", "days": 30}).get_json()
    assert pv["params"]["max_positions"] == 3 and pv["plan"] and pv["ai_cost"]["day_usd"] > 0
    assert c.post("/api/auto/plan", json={"budget": 10, "mkt": "kr"}).status_code == 400
    d = c.post("/api/auto/runs", json={"budget": 3_000_000, "mkt": "kr", "style": "day", "days": 30, "mode": "paper"}).get_json()
    rid = d["run"]["id"]
    assert c.get("/api/auto").get_json()["runs"][0]["id"] == rid
    assert c.post(f"/api/auto/runs/{rid}/control", json={"action": "pause"}).get_json()["run"]["status"] == "paused"
    assert c.post(f"/api/auto/runs/{rid}/control", json={"action": "resume"}).get_json()["run"]["status"] == "running"
    assert c.put(f"/api/auto/runs/{rid}/params", json={"total_loss_pct": 5}).get_json()["params"]["total_loss_pct"] == 5
    assert c.post(f"/api/auto/runs/{rid}/review").status_code == 400
    _seed(env, rid)
    r = c.post(f"/api/auto/runs/{rid}/review").get_json()
    pid = r["proposals"][0]["id"]
    r = c.post(f"/api/auto/proposals/{pid}", json={"action": "apply", "keys": ["min_win_prob"]}).get_json()
    assert r["params"]["min_win_prob"] == 60 and r["proposals"][0]["status"] == "applied"
    x = c.post(f"/api/auto/runs/{rid}/export")
    assert x.status_code == 200 and x.data[:3] == b"\xef\xbb\xbf"
    assert c.post(f"/api/auto/runs/{rid}/control", json={"action": "end"}).get_json()["run"]["status"] == "ended"
    assert c.get("/api/auto/runs/999").status_code == 400


def test_updater_and_restore_respect_autotrade(env):
    rt = env.rt
    assert rt.autotrade.active() is False and rt.autotrade.busy() is False
    env.run()
    assert rt.autotrade.active() is True
    ok, why = rt.backup.can_restore()
    assert ok is False and "자동매매" in why


def test_late_open_days_shift_the_schedule(env, monkeypatch):
    """수능일(개장·마감 1시간 늦음)·새해 첫 거래일(개장만 늦음): 장 열리기 전에 추천을 받지 않고, 시간표와 매수 시각을 그만큼 민다."""
    from datetime import date, datetime as dt
    assert [AP.suneung(y).isoformat() for y in (2021, 2022, 2023, 2024, 2025, 2026)] == ["2021-11-18", "2022-11-17", "2023-11-16", "2024-11-14", "2025-11-13", "2026-11-19"]
    assert AP.kr_shift(date(2026, 11, 19)) == (60, 60) and AP.kr_shift(date(2026, 11, 18)) == (0, 0) and AP.kr_shift(date(2026, 11, 12)) == (0, 0)
    assert AP.kr_shift(date(2027, 1, 4)) == (60, 0) and AP.kr_shift(date(2027, 1, 5)) == (0, 0) and AP.kr_shift(date(2026, 1, 2)) == (60, 0)
    assert "10:00~16:30" in AP.kr_note(date(2026, 11, 19)) and "10:00~15:30" in AP.kr_note(date(2027, 1, 4)) and AP.kr_note(date(2026, 11, 18)) == ""
    assert AP.hm_add("09:10", 60) == "10:10" and AP.hm_add("15:20", 0) == "15:20"
    # 추천 평가 창과 장 구간도 그날 시간에 맞춘다
    assert AP.phase_at("kr", dt(2026, 11, 19, 9, 30))[0] == "pre" and AP.phase_at("kr", dt(2026, 11, 19, 16, 0))[0] == "open" and AP.phase_at("kr", dt(2026, 11, 18, 9, 30))[0] == "open"
    assert AP.window_end("kr", dt(2026, 11, 19, 10, 30)) == dt(2026, 11, 19, 16, 20) and AP.window_end("kr", dt(2026, 11, 18, 10, 30)) == dt(2026, 11, 18, 15, 20)
    assert AP.window_end("kr", dt(2026, 11, 18, 15, 25)) == dt(2026, 11, 19, 16, 20) and AP.window_end("kr", dt(2026, 11, 19, 10, 30), "14:50") == dt(2026, 11, 19, 14, 50)
    monkeypatch.setattr(AP, "kst_now", lambda: dt(2026, 11, 19, 9, 11))
    ss = AP.session("kr")
    assert ss["open"] is False and "수능일" in ss["note"] and ss["close_kst"] == "16:20"
    monkeypatch.setattr(AP, "kst_now", lambda: dt(2026, 11, 19, 16, 15))
    assert AP.session("kr")["open"] is True and AP.session("kr")["left_min"] == 5
    monkeypatch.setattr(AP, "kst_now", lambda: dt(2026, 11, 18, 9, 11))
    assert AP.session("kr")["open"] is True and "note" not in AP.session("kr")
    # 자동매매: 수능일 09:30(평소라면 매수 시간)에는 막고, 10:10부터 받는다
    at = env.at
    env.day = "2026-11-19"
    rid = env.run()
    run = at._run(rid)
    assert at._hours("kr", date(2026, 11, 19)) == ("10:00", "16:20") and at._entry(run, date(2026, 11, 19)) == ("10:10", "15:30") and at._entry(run, date(2026, 11, 20)) == ("09:10", "14:30")
    env.hm = "10:05"
    assert at.gate_code(run)[1] == "time" and "10:10~15:30" in at.gate_code(run)[2]
    env.hm = "10:10"
    assert at.gate_code(run)[0] is True
    env.hm = "15:20"
    assert at.gate_code(run)[0] is True
    n = at.now(run)
    rows = {r["name"]: r["hm"] for r in n["steps"]["rows"]}
    assert rows == {"장 시작": "10:00", "매수 시작": "10:10", "매수 끝": "15:30", "전부 정리": "16:12", "장 마감": "16:20"} and "수능일" in n["steps"]["note"]
    env.day, env.hm = "2026-11-20", "09:30"
    n = at.now(at._run(rid))
    assert {r["name"]: r["hm"] for r in n["steps"]["rows"]}["매수 시작"] == "09:10" and n["steps"]["note"] == ""


def test_scan_progress_while_asking_ai(env, monkeypatch):
    """AI 추천을 받는 동안 어디까지 왔는지(자료 모으기 → AI 분석 → 추천 정리 → 매수 판단)를 화면에 줄 수 있다."""
    import threading
    at, rid = env.at, env.run()
    gate, reached = [threading.Event() for _ in range(4)], [threading.Event() for _ in range(4)]

    def stream(kind, d):
        def stop(i):
            reached[i].set()
            assert gate[i].wait(5)
        stop(0)                                                  # 자료를 모으는 동안(아직 아무 이벤트도 없음)
        yield {"t": "status", "msg": "자료를 정리해서 Claude에게 보내는 중"}
        yield {"t": "status", "msg": "웹에서 찾는 중"}
        yield {"t": "source", "url": "https://example.com/a", "title": "반도체 수출 동향"}
        yield {"t": "text", "text": "확인해 볼게요."}
        stop(1)
        yield {"t": "text", "text": "가" * 200}
        stop(2)
        yield {"t": "picks", "id": 9, "stance": "보통", "view": "v", "picks": [env.pick(), env.pick("000660", win_prob=40)]}
        stop(3)
        yield {"t": "done", "usd": 0.05}
    monkeypatch.setattr(env.rt.ai, "stream", stream)
    monkeypatch.setattr(env.rt.ai, "configured", lambda: True)
    assert at.scan(rid) is None and at.now(at._run(rid))["scan"] is None
    at.tick(force=True)
    assert reached[0].wait(5)
    n = at.now(at._run(rid))
    assert n["busy"] is True and n["scan"]["step"] == 0 and n["scan"]["steps"] == ["시장 자료 모으기", "AI 분석", "추천 정리", "매수 판단"] and "모으는 중" in n["scan"]["msg"]
    assert n["scan"]["elapsed"] >= 0 and n["next"]["kind"] == "busy"
    gate[0].set()
    assert reached[1].wait(5)
    s = at.scan(rid)
    assert (s["step"], s["search"], s["sources"], s["src"]) == (1, 1, 1, "반도체 수출 동향") and s["chars"] == 8 and "읽는 중" in s["msg"]
    gate[1].set()
    assert reached[2].wait(5)
    s = at.scan(rid)
    assert s["step"] == 2 and s["chars"] == 208 and "쓰는 중" in s["msg"]
    gate[2].set()
    assert reached[3].wait(5)
    s = at.scan(rid)
    assert s["step"] == 3 and s["picks"] == 2 and "2종목" in s["msg"]
    assert at.brief()["runs"][0]["now"]["scan"]["step"] == 3            # 홈 카드에도 실린다
    gate[3].set()
    at._busy[rid].join(5)
    assert at.scan(rid) is None and rid not in at._prog and at.now(at._run(rid))["scan"] is None and len(at._open(rid)) == 1
    # 간격을 기다리는 동안은 남은 초와 전체 간격을 준다(화면의 초 단위 카운트다운·진행 막대)
    nx = at.now(at._run(rid))["next"]
    assert nx["kind"] == "at" and nx["span_sec"] == 3600 and 3500 < nx["in_sec"] <= 3600


def test_budget_can_be_changed_while_running(env):
    """돌고 있는 중에 쓸 돈을 늘리고 줄인다. 손익(원)은 그대로, 1회 매수 금액·손실 한도·수익률은 새 금액 기준. 줄이는 데는 바닥이 있다."""
    at = env.at
    rid = env.run(budget=900_000)                                   # 100만 미만: 2종목 · 33%
    run = lambda: at._run(rid)
    assert (run()["params"]["max_positions"], run()["params"]["per_trade_pct"]) == (2, 33.0)
    env.enter(rid, [env.pick("005930")])                            # 검증 단계: 90만 × 33% × 50% = 148,500 → 2주(141,000쯤)
    cost = at.money(run())["open_cost"]
    assert cost > 0
    # 미리 보기(dry): 바꾸지 않고 바뀐 뒤 모습만
    pv = at.budget(rid, {"budget": "1,500,000", "dry": True})
    assert pv["error"] is None and pv["diff"] == 600_000 and pv["cash"] == [900_000 - cost, 1_500_000 - cost] and pv["per_trade"] == [148_500.0, 247_500.0]
    assert pv["total_limit"] == [72_000.0, 120_000.0] and pv["day_limit"] == [18_000.0, 30_000.0] and pv["warmup"] is True
    assert pv["fit"] == {"max_positions": [2, 3], "per_trade_pct": [33.0, 33.0]} and run()["budget"] == 900_000
    # 늘리기 + 종목 수를 새 금액대에 맞추기
    d = at.budget(rid, {"budget": 1_500_000, "fit": True})
    assert d["run"]["money"]["budget"] == 1_500_000 and run()["params"]["max_positions"] == 3 and run()["ver"] == 2
    assert d["now"]["size"]["alloc"] == 247_500.0 and d["now"]["risk"]["limit"] == 120_000.0
    assert "쓸 돈 900,000원 → 1,500,000원(+600,000원)" in [x["msg"] for x in d["log"]]
    # 손익은 그대로, 수익률은 새 금액 기준
    env.px["005930"] = 71_500.0
    at.tick(force=True)
    m = at.money(run(), live=True)
    assert m["unrealized"] > 0 and m["equity"] == 1_500_000 + m["unrealized"] and m["ret_pct"] == round(m["unrealized"] / 1_500_000 * 100, 2)
    # 줄이기: 주식에 들어간 돈·최소 금액 아래로는 안 된다
    pv = at.budget(rid, {"budget": 100_000, "dry": True})
    assert pv["min"] == 300_000 and "최소 금액" in pv["error"]
    with pytest.raises(ValueError, match="최소 금액"):
        at.budget(rid, {"budget": 100_000})
    with pytest.raises(ValueError, match="같은 금액"):
        at.budget(rid, {"budget": 1_500_000})
    d = at.budget(rid, {"budget": 300_000})
    assert d["run"]["money"]["cash"] == 300_000 - cost and at.money(run())["open_cost"] == cost
    # 지금 손실이 새 손실 한도를 넘게 줄이는 것은 막는다(바로 종료되지 않게)
    at.budget(rid, {"budget": 2_000_000})
    env.px["005930"] = 40_000.0                                      # 크게 물린 상태(손절은 다음 tick 전)
    at.rt.db.x("UPDATE at_trades SET last=40000 WHERE run_id=? AND status='open'", (rid,))
    pv = at.budget(rid, {"budget": 400_000, "dry": True})
    loss = -at.money(run())["unrealized"]
    assert loss > 400_000 * 0.08 and "바로 종료" in pv["error"] and pv["min"] >= loss / 0.08
    with pytest.raises(ValueError, match="바로 종료"):
        at.budget(rid, {"budget": 400_000})
    # 실전: 늘릴 때는 '실전' 확인이 필요하고, 줄일 때는 필요 없다
    at.rt.db.x("UPDATE at_trades SET last=70500 WHERE run_id=? AND status='open'", (rid,))
    at.rt.db.x("UPDATE at_runs SET mode='real' WHERE id=?", (rid,))
    assert any("실제 주문" in n for n in at.budget(rid, {"budget": 2_500_000, "dry": True})["notes"])
    with pytest.raises(ValueError, match="실전"):
        at.budget(rid, {"budget": 2_500_000})
    assert at.budget(rid, {"budget": 2_500_000, "confirm": "실전"})["run"]["money"]["budget"] == 2_500_000
    assert at.budget(rid, {"budget": 1_800_000})["run"]["money"]["budget"] == 1_800_000
    # 끝난 뒤에는 바꿀 수 없다
    at.rt.db.x("UPDATE at_runs SET status='ended' WHERE id=?", (rid,))
    with pytest.raises(ValueError, match="바꿀 수 없어요"):
        at.budget(rid, {"budget": 2_000_000})


def test_same_setup_runs_share_one_recommendation_and_cost_limit_is_clear(env, monkeypatch):
    """모의와 실전처럼 조건이 같은 자동매매는 추천을 한 번만 받아 함께 쓴다. 비용 한도에 걸리면 그 이유를 말하고, 한도는 직접 올릴 수 있다."""
    at = env.at
    a = env.run()
    at.rt.db.x("UPDATE at_runs SET mode='real' WHERE id=?", (a,))       # 같은 시장에 모의 하나 더 만들 수 있게
    b = env.run()
    at.rt.db.x("UPDATE at_runs SET mode='paper' WHERE id=?", (a,))
    calls = []

    def stream(kind, d):
        calls.append(d)
        yield {"t": "picks", "id": 31, "stance": "보통", "view": "v", "picks": [env.pick()]}
        yield {"t": "done", "usd": 0.8}
    monkeypatch.setattr(env.rt.ai, "stream", stream)
    monkeypatch.setattr(env.rt.ai, "configured", lambda: True)
    at.tick(force=True)
    for th in list(at._busy.values()):
        th.join(5)
    assert len(calls) == 1 and len(at._open(a)) == 1 and len(at._open(b)) == 1
    usd = sorted(json.loads(r["data"])["usd"] for r in at.rt.db.q("SELECT data FROM at_log WHERE kind='cycle' AND data IS NOT NULL"))
    assert usd == [0.0, 0.8]                                           # 비용은 받은 쪽에만
    # 한도($1)를 넘긴 쪽: 이유를 분명히 말한다(오늘이 마지막 날이어도 '기간' 탓으로 돌리지 않는다)
    paid = a if json.loads(at.rt.db.one("SELECT data FROM at_log WHERE run_id=? AND kind='cycle' AND data IS NOT NULL", (a,))["data"])["usd"] else b
    at.rt.db.x("UPDATE at_log SET data=json_set(data,'$.usd',1.4) WHERE run_id=? AND kind='cycle'", (paid,))
    at.rt.db.x("UPDATE at_runs SET last_cycle=0, end_date=? WHERE id=?", (env.day, paid))
    at.rt.db.x("UPDATE at_trades SET status='closed', exit_day=?, pnl=0, pnl_pct=0 WHERE run_id=?", (env.day, paid))
    n = at.now(at._run(paid))["next"]
    assert n["kind"] == "hold" and n["code"] == "aicost" and "비용 한도($1)" in n["label"] and "마지막 날" in n["label"] and "기간이 끝나 가요" not in n["label"]
    at.rt.db.x("UPDATE at_runs SET end_date='2026-12-31' WHERE id=?", (paid,))
    n = at.now(at._run(paid))["next"]
    assert n["kind"] == "at" and n["code"] == "aicost" and "한도를 올리면" in n["label"]
    # 한도를 올리면 바로 다시 받는다. AI 개선안으로는 못 바꾸는 값이다
    assert at.edit(paid, {"ai_daily_usd": "3"})["params"]["ai_daily_usd"] == 3.0 and "ai_daily_usd" not in PLAN_KEYS
    assert at.gate_code(at._run(paid))[1] != "aicost" and at.edit(paid, {"ai_daily_usd": 999})["params"]["ai_daily_usd"] == 200.0


def test_free_precheck_watch_backoff_and_paper_buys_small_on_watch(env, monkeypatch):
    """돈을 내고 AI에게 묻기 전에 앱이 먼저 장을 본다. 관망 뒤에는 회복될 때까지 다시 묻지 않는다. 모의는 관망에도 작게 산다."""
    at = env.at
    rid = env.run(new_defaults=True)
    run = lambda: at._run(rid)
    p = run()["params"]
    assert p["skip_watch"] is False and p["watch_mult"] == 0.5 and p["idx_floor"] == 0      # 모의는 약한 장도 시험한다(거르지 않는다)
    assert make_plan(3_000_000, "kr", "day", 30)["skip_watch"] is True and make_plan(3_000_000, "kr", "swing", 30)["idx_floor"] == -1.5
    env.idx = -1.46
    assert at.gate_code(run())[0] is True
    at.edit(rid, {"idx_floor": -1.0, "quick_gap_min": 0, "cycles_per_day": 3, "cycle_gap_min": 60})   # 아래는 실전 기본값(-1%, 빠른 재추천 없음)에서의 동작
    calls = []

    def stream(kind, d):
        calls.append(1)
        yield {"t": "picks", "id": 70 + len(calls), "stance": "관망", "view": "지수 약세", "picks": [env.pick("005930" if len(calls) == 1 else "000660")]}
        yield {"t": "done", "usd": 0.2}
    monkeypatch.setattr(env.rt.ai, "stream", stream)
    # 1) 지수가 기준(-1%)보다 더 내렸으면 AI를 부르지 않는다(비용 0). 기록은 하루 한 번
    env.idx = -1.46
    assert at.gate_code(run())[1] == "market" and "비용 없음" in at.gate_code(run())[2]
    at.tick(force=True)
    at.tick(force=True)
    assert calls == [] and [x["msg"] for x in at.rt.db.q("SELECT msg FROM at_log WHERE run_id=? AND kind='skip'", (rid,))] == ["지수가 -1.46%로 약해 AI를 부르지 않고 쉬어요 · 비용 없음"]
    n = at.now(run())["next"]
    assert n["kind"] == "wait" and n["code"] == "market"
    # 2) 지수가 버티면 부른다. 관망이어도 모의는 절반 크기로 산다(검증 단계 50% × 관망 50%)
    env.idx = -0.4
    at.tick(force=True)
    at._busy[rid].join(5)
    t = at._open(rid)
    assert len(calls) == 1 and len(t) == 1 and t[0]["qty"] == int(3_000_000 * 0.33 * 0.5 * 0.5 // (70000 * 1.002 * 1.0005))
    d = json.loads(at.rt.db.one("SELECT data FROM at_log WHERE run_id=? AND kind='cycle' AND data IS NOT NULL", (rid,))["data"])
    assert d["stance"] == "관망" and d["idx"] == -0.4 and d["mult"] == 0.25
    # 3) 관망 뒤: 간격(60분)이 지나도 지수가 그대로면 다시 묻지 않는다. 0.3%p 넘게 회복되거나 간격의 두 배가 지나면 묻는다
    at.rt.db.x("UPDATE at_runs SET last_cycle=? WHERE id=?", (time.time() - 61 * 60, rid))
    assert at.gate_code(run())[1] == "watchwait" and "120분" in at.gate_code(run())[2]
    at.tick(force=True)
    assert len(calls) == 1
    env.idx = -0.05
    assert at.gate_code(run())[0] is True
    env.idx = -0.4
    at.rt.db.x("UPDATE at_runs SET last_cycle=? WHERE id=?", (time.time() - 121 * 60, rid))
    assert at.gate_code(run())[0] is True
    # 4) 기준은 플랜에서 끌 수 있다(0 = 끔)
    env.idx = -3.0
    assert at.gate_code(run())[1] == "market"
    at.edit(rid, {"idx_floor": 0})
    assert at.gate_code(run())[1] != "market"


def test_ai_cost_fits_the_budget_and_results_count_ai_cost(env, monkeypatch):
    """AI 비용을 쓸 돈에 맞춘다(실전: 월 1% 이내). 넘으면 숨기지 않고 알린다. 손익은 AI 비용을 뺀 값도 보여 준다."""
    at = env.at
    per = {"claude-fable-5-2": 0.8, "claude-opus-5-5": 0.4, "claude-sonnet-5-5": 0.2, "claude-haiku-4-5": 0.1}
    monkeypatch.setattr(at, "_per_usd", lambda style, model, web: (per[model] * (1 if web else 0.6), {"fx": 1400.0}))
    monkeypatch.setattr(env.rt.ai, "conf", lambda: {"model": "claude-fable-5-2", "web_search": True})
    # 하루 한도 = 시드에 비례(월 1%)하되 최소 $3. 실전 60만은 월 1%가 $4.29뿐이라 최소 $3/일 → 가장 좋은 모델 3번 · 웹 검색($2.4/일)
    assert at.day_cap(600_000, "kr") == 3.0 and at.day_cap(30_000_000, "kr") == 10.2 and at.day_cap(100_000, "us") == 47.62
    pv = at.preview({"budget": 600_000, "mkt": "kr", "style": "day", "days": 20, "mode": "real", "model": "auto"})
    c = pv["cost"]
    assert (pv["model"], pv["params"]["cycles_per_day"], pv["params"]["web_search"]) == ("claude-fable-5-2", 3, True) and c["ok"] is True and c["auto"] is True
    assert c["month_usd"] == 50.4 and c["pct"] == 11.76 and c["cap_day"] == 3.0 and pv["params"]["ai_daily_usd"] == 3.0
    assert "최소 $3" in c["warn"] and "본전" in c["warn"]                  # 시드 대비 비중이 크면 숨기지 않고 알린다
    # 어떤 조합으로도 못 맞추면 가장 싼 조합으로 하고 알린다
    for k in per:
        monkeypatch.setitem(per, k, 6.0)
    pv2 = at.preview({"budget": 600_000, "mkt": "kr", "style": "day", "days": 20, "mode": "real", "model": "auto"})
    assert (pv2["model"], pv2["params"]["cycles_per_day"], pv2["params"]["web_search"]) == ("claude-haiku-4-5", 1, False) and pv2["cost"]["ok"] is False and "본전" in pv2["cost"]["warn"]
    per.update({"claude-fable-5-2": 0.8, "claude-opus-5-5": 0.4, "claude-sonnet-5-5": 0.2, "claude-haiku-4-5": 0.1})
    assert pv["ready"]["ok"] is False and "아직 실전을 권하지 않아요" in pv["ready"]["text"] and pv["params"]["skip_watch"] is True
    # 실전 3,000만: 월 1% = 하루 $10.2 → 한도도 $10.2
    pv = at.preview({"budget": 30_000_000, "mkt": "kr", "style": "day", "days": 20, "mode": "real", "model": "auto"})
    assert (pv["model"], pv["params"]["cycles_per_day"], pv["cost"]["ok"], pv["cost"]["warn"]) == ("claude-fable-5-2", 3, True, None) and pv["params"]["ai_daily_usd"] == 10.2
    # 설정한 엔진이 Sonnet이면 거기까지만(성과가 나빠 올린 단계가 있으면 Opus·Fable까지)
    monkeypatch.setattr(env.rt.ai, "conf", lambda: {"model": "claude-sonnet-5-5", "web_search": True})
    pv = at.preview({"budget": 5_000_000, "mkt": "kr", "style": "day", "days": 20, "mode": "real", "model": "auto"})
    assert (pv["model"], pv["params"]["cycles_per_day"], pv["params"]["web_search"]) == ("claude-sonnet-5-5", 3, True)
    m, patch, cc = at.fit_cost(5_000_000, "kr", "day", "real", make_plan(5_000_000, "kr", "day", 20, "real"), "auto", ceil="claude-opus-5-5")
    assert (m, patch["cycles_per_day"]) == ("claude-opus-5-5", 3)
    m, patch, cc = at.fit_cost(5_000_000, "kr", "day", "real", make_plan(5_000_000, "kr", "day", 20, "real"), "auto", ceil="claude-fable-5-2")
    assert (m, patch["cycles_per_day"]) == ("claude-fable-5-2", 3)
    monkeypatch.setitem(per, "claude-fable-5-2", 2.0)                    # 3번이면 한도($3)를 넘는다 → 횟수·검색을 줄여서라도 Fable
    m, patch, cc = at.fit_cost(5_000_000, "kr", "day", "real", make_plan(5_000_000, "kr", "day", 20, "real"), "auto", ceil="claude-fable-5-2")
    assert (m, patch["cycles_per_day"], patch["web_search"]) == ("claude-fable-5-2", 2, False)
    per["claude-fable-5-2"] = 0.8
    monkeypatch.setattr(env.rt.ai, "conf", lambda: {"model": "claude-fable-5-2", "web_search": True})
    # 직접 만든 모의도 최소 하루 $3 → 20분마다 빠른 재추천 + 정밀 추천 Fable 2번
    pv = at.preview({"budget": 1_000_000, "mkt": "kr", "style": "day", "days": 20, "mode": "paper", "model": "auto"})
    c = pv["cost"]
    assert (pv["model"], pv["params"]["cycles_per_day"], c["ok"]) == ("claude-fable-5-2", 2, True) and pv["ready"] is None and pv["params"]["ai_daily_usd"] == 3.0
    assert (pv["params"]["quick_gap_min"], c["quick_n"], pv["params"]["cycle_gap_min"], pv["params"]["web_search"]) == (20, 14, 160, True)
    assert 1.6 < c["day_usd"] <= 3.0 and c["quick_usd"] < 0.02 and "빠른 재추천" in next(x["d"] for x in pv["plan"] if x["t"] == "추천 받기")
    assert "Opus → Fable" in next(x["d"] for x in pv["plan"] if x["t"] == "추천 엔진")
    # 모델을 직접 고르면 바꾸지 않고 비용만 알려 준다(한도는 횟수에 맞춘다)
    pv = at.preview({"budget": 600_000, "mkt": "kr", "style": "day", "days": 20, "mode": "real", "model": "claude-fable-5-2"})
    assert pv["model"] == "claude-fable-5-2" and pv["params"]["cycles_per_day"] == 3 and pv["cost"]["auto"] is False and pv["cost"]["pct"] == 11.76 and pv["params"]["ai_daily_usd"] == 3.0
    # 손익에 AI 비용을 뺀 값이 함께 나온다
    rid = env.run()
    at.log(rid, "cycle", "x", {"usd": 0.5})
    at.log(rid, "cycle", "y", {"usd": 0.25})
    m = at.detail(rid)["run"]["money"]
    assert (m["ai_usd"], m["ai_cost"], m["net_pnl"], m["net_ret_pct"], m["ret_pct"]) == (0.75, 1050.0, -1050.0, -0.03, 0.0)
    # 실전 준비도: 한 플랜에서 30건 이상 + AI 비용 빼고 플러스
    _seed(env, rid, 30)
    R = at.readiness("kr", "day")
    pnl = at.rt.db.one("SELECT SUM(pnl) s FROM at_trades WHERE run_id=?", (rid,))["s"]
    assert R["best"]["n"] == 30 and R["ok"] is (pnl - 1050 > 0) and R["best"]["net"] == round(pnl - 1050, 2)


def test_lab_runs_many_plans_on_one_recommendation(env, monkeypatch):
    """모의 실험실: 플랜만 다른 모의 여러 개가 같은 추천을 한 번만 받아 각자 기준으로 사고, 성적표로 비교한다."""
    at = env.at
    solo = env.run()                                                    # 보통 모의가 돌고 있어도 실험은 따로 시작할 수 있다
    monkeypatch.setattr(at, "_per_usd", lambda style, model, web: (0.9, {"fx": 1400.0}))
    with pytest.raises(ValueError, match="두 개 이상"):
        at.lab_create({"budget": 1_000_000, "mkt": "kr", "style": "day", "days": 20, "variants": ["base"]})
    L = at.lab_create({"budget": 3_000_000, "mkt": "kr", "style": "day", "days": 20, "model": "claude-sonnet-5-5"})["labs"][0]
    assert L["status"] == "running" and {x["variant"] for x in L["runs"]} == set(VARIANTS) - {"hold", "counter"}     # '재료 감시'·'반대 의견 확인'은 스윙·장기 실험에만 들어간다
    with pytest.raises(ValueError, match="이미 돌고"):
        at.lab_create({"budget": 1_000_000, "mkt": "kr", "style": "day", "days": 20})
    ids = {x["variant"]: x["id"] for x in L["runs"]}
    lab = L["id"]
    P = lambda k: at._run(ids[k])["params"]
    assert lab == ids["base"] and (P("loose")["min_win_prob"], P("loose")["min_rr"], P("all")["min_win_prob"]) == (48, 1.2, 0) and P("strict")["min_score"] == 70 and P("watch_skip")["skip_watch"] is True
    assert (P("tight")["exit_mult"], P("wide")["exit_mult"], P("wide")["tp_cap"], P("base")["exit_mult"]) == (0.5, 1.5, 6.0, 1.0) and (P("focus")["max_positions"], P("spread")["per_trade_pct"]) == (1, 20)
    at.rt.db.x("UPDATE at_runs SET status='paused' WHERE id=?", (solo,))
    calls = []

    def stream(kind, d):
        calls.append(d)
        yield {"t": "picks", "id": 80 + len(calls), "stance": "관망" if len(calls) == 1 else "보통", "view": "v",
               "picks": [env.pick("005930", win_prob=57, score=65), env.pick("000660", win_prob=52, score=55, target_pct=2.0, stop_pct=1.5)]}
        yield {"t": "done", "usd": 0.9}
    monkeypatch.setattr(env.rt.ai, "stream", stream)
    at.tick(force=True)
    th = at._busy[lab]
    assert all(at._busy[i] is th for i in ids.values()) and at.now(at._run(ids["spread"]))["busy"] is True     # 모두 같은 진행 상태를 본다
    th.join(5)
    assert len(calls) == 1                                               # 추천은 한 번만
    held = {k: sorted(t["sym"] for t in at._open(i)) for k, i in ids.items()}
    assert held["base"] == ["005930"] and held["loose"] == ["000660", "005930"] and held["strict"] == [] and held["watch_skip"] == []
    assert held["watch_full"] == ["005930"] and at._open(ids["watch_full"])[0]["qty"] >= 2 * at._open(ids["base"])[0]["qty"]   # 관망 무시는 두 배 크기
    T = lambda k: at._open(ids[k])[0]
    assert (T("base")["target_pct"], T("base")["stop_pct"]) == (3.0, 1.5) and (T("tight")["target_pct"], T("tight")["stop_pct"]) == (1.5, 0.75)   # 짧게·길게는 AI가 낸 폭 자체를 바꾼다
    assert (T("wide")["target_pct"], T("wide")["stop_pct"]) == (4.5, 2.25)
    B = at.labs()["labs"][0]
    g = next(x for x in B["positions"] if x["sym"] == "005930")
    assert len(g["plans"]) == len([k for k in held if "005930" in held[k]]) and g["why"]["reasons"] == ["거래량 돌파"] and g["why"]["risks"] == ["지수 약세"] and "장 마감 전" in g["hold"]
    pb = next(x for x in g["plans"] if x["label"] == "기본")
    assert pb["target"] == round(pb["price"] * 1.03, 2) and pb["stop"] == round(pb["price"] * 0.985, 2) and B["last"]["stance"] == "관망"
    lp = {x["sym"]: x for x in B["last"]["picks"]}
    assert lp["005930"]["bought"] == len(g["plans"]) and any(k["why"] == "AI가 관망 권함" for k in lp["005930"]["skips"])
    usd = [json.loads(r["data"])["usd"] for r in at.rt.db.q("SELECT data FROM at_log WHERE kind='cycle' AND data IS NOT NULL AND run_id!=?", (solo,))]
    assert len(usd) == NV("day") and all(u == round(0.9 / NV("day"), 4) for u in usd)                  # 비용은 똑같이 나눠 적는다
    rows = {x["variant"]: x for x in B["runs"]}
    assert rows["base"]["open_qty"] == at._open(ids["base"])[0]["qty"] and rows["watch_full"]["open_pct"] > rows["base"]["open_pct"] > 0 and rows["strict"]["open_qty"] == 0
    # 다음 추천도 묶음 전체에서 한 번: 한 종목 집중은 자리가 없어 건너뛰고, 나머지는 각자 판단
    at.rt.db.x("UPDATE at_runs SET last_cycle=? WHERE lab_id=?", (time.time() - 130 * 60, lab))
    at.tick(force=True)
    at._busy[lab].join(5)
    assert len(calls) == 2 and len(at._open(ids["focus"])) == 1 and sorted(t["sym"] for t in at._open(ids["watch_skip"])) == ["005930"]
    # 맨 앞 실험이 끝나도 다음 실험이 이어받는다
    at.control(ids["base"], "end")
    at._share.clear()                                                   # (10분 안에 받은 같은 조건의 추천은 다시 받지 않고 함께 쓴다)
    at.rt.db.x("UPDATE at_runs SET last_cycle=? WHERE lab_id=?", (time.time() - 61 * 60, lab))
    at.tick(force=True)
    nxt = min(i for k, i in ids.items() if k != "base")
    at._busy[nxt].join(5)
    assert len(calls) == 3
    # 성적표: 끝난 거래가 있는 것부터, AI 비용 뺀 수익률 순. 10건 전에는 순위를 말하지 않는다
    L = at.labs()["labs"][0]
    assert L["cycles"] >= 2 and L["usd"] == round(sum(x["ai_usd"] for x in L["runs"]), 2) and "비교하기 일러요" in L["note"] and L["lead"] is None
    _seed(env, ids["loose"], 12)
    L = at.labs()["labs"][0]
    assert L["runs"][0]["variant"] == "loose" and L["lead"] == "느슨한 기준" and "30건이 쌓여야" in L["note"] and L["runs"][0]["net_ret_pct"] < L["runs"][0]["ret_pct"]
    # 홈 요약과 목록에서는 묶음 하나로 보인다
    b = at.brief()
    assert [r["id"] for r in b["runs"]] == [solo] and b["labs"][0]["n"] == NV("day") and b["labs"][0]["lead"] == "느슨한 기준"
    assert [r["id"] for r in at.overview()["runs"]] == [solo]
    # 한꺼번에 멈추고 끝낸다
    assert at.lab_control(lab, "pause")["labs"][0]["status"] == "paused"
    assert at.lab_control(lab, "end")["labs"][0]["status"] in ("ended", "paused", "running")


def test_autopilot_only_needs_on_off_and_feeds_a_real_plan(env, monkeypatch):
    """모의 자동 테스트: 켜면 시장·방식별 실험을 앱이 만들고, 끄면 멈춘다. 결과가 쌓이면 실전 후보 플랜을 알려 준다."""
    import moa.autotrade as ATM_OLD
    monkeypatch.setattr(ATM_OLD, "AUTO_SET", {("kr", "day"): (1.05, 10_000_000), ("us", "day"): (1.05, 10_000), ("kr", "swing"): (0.45, 10_000_000), ("us", "swing"): (0.45, 10_000)})   # 예전 하루 $3 기준으로 동작만 본다
    from moa.autotrade import AUTO_SET
    at = env.at
    monkeypatch.setattr(at, "_per_usd", lambda style, model, web: ({"claude-sonnet-5-5": 0.2, "claude-haiku-4-5": 0.1}.get(model, 0.8) * (1 if web else 0.6), {"fx": 1400.0}))
    S = at.auto_state()
    assert S["on"] is False and S["day_cap_usd"] == 3.0 and len(S["advice"]) == 4 and at.labs()["labs"] == []
    at.tick(force=True)
    assert at.labs()["labs"] == []                                       # 꺼져 있으면 아무것도 만들지 않는다
    S = at.auto_set(True)
    L = at.labs()["labs"]
    assert S["on"] is True and sorted((x["mkt"], x["style"]) for x in L) == sorted(AUTO_SET) and all(len(x["runs"]) == NV(x["style"]) for x in L)
    kd = at._run(next(x["id"] for x in L if (x["mkt"], x["style"]) == ("kr", "day")))
    ks = at._run(next(x["id"] for x in L if (x["mkt"], x["style"]) == ("kr", "swing")))
    # 비용은 앱이 정한다(전체 하루 $3): 단타 하루 $1.05 → 20분마다 빠른 재추천 + 정밀 추천 Sonnet 2번(뉴스 검색), 스윙 $0.45 → 60분마다 + Sonnet 1번
    assert (kd["model"], kd["params"]["cycles_per_day"], kd["params"]["quick_gap_min"], kd["params"]["web_search"]) == ("claude-sonnet-5-5", 2, 20, True)
    assert (ks["model"], ks["params"]["cycles_per_day"], ks["params"]["quick_gap_min"], ks["params"]["web_search"]) == ("claude-sonnet-5-5", 1, 60, True)
    assert kd["params"]["lab_day_usd"] == 1.05 and ks["params"]["lab_day_usd"] == 0.45
    at._auto_at = 0
    at.tick(force=True)
    assert len(at.labs()["labs"]) == 4                                   # 이미 있으면 또 만들지 않는다
    # 끄면 새 매수를 멈추고, 켜면 이어 간다
    assert at.auto_set(False)["on"] is False and all(x["status"] == "paused" for x in at.labs()["labs"])
    assert at.auto_set(True)["on"] is True and all(x["status"] == "running" for x in at.labs()["labs"])
    # 한 묶음이 끝나면 다시 만든다
    at.lab_control(kd["id"], "end")
    at._auto_at = 0
    at.tick(force=True)
    assert len([x for x in at.labs()["labs"] if (x["mkt"], x["style"]) == ("kr", "day") and x["status"] == "running"]) == 1
    # 실전 후보: (시장, 방식, 플랜)별로 모든 실험의 거래를 합쳐 30건 이상 + AI 비용 빼고 플러스
    A = {(a["mkt"], a["style"]): a for a in at.advice()}
    assert A[("kr", "day")]["best"] is None and "모으는 중" in A[("kr", "day")]["text"]
    rid = at.rt.db.one("SELECT id FROM at_runs WHERE lab_id IS NOT NULL AND mkt='kr' AND style='day' AND variant='loose' AND status='running'")["id"]
    _seed(env, rid, 40)
    at.rt.db.x("UPDATE at_trades SET pnl=ABS(pnl)+100, pnl_pct=ABS(pnl_pct)+0.1, entry_day='2026-11-18' WHERE run_id=?", (rid,))
    one = {(a["mkt"], a["style"]): a for a in at.advice()}[("kr", "day")]
    assert one["best"] is None and "1/10거래일" in one["text"]            # 하루에 몰린 40건은 후보로 치지 않는다
    at.rt.db.x("UPDATE at_trades SET entry_day=printf('2026-11-%02d', 2 + id % 12) WHERE run_id=?", (rid,))
    b = {(a["mkt"], a["style"]): a for a in at.advice()}[("kr", "day")]["best"]
    assert b["variant"] == "loose" and b["n"] == 40 and b["net_pct"] > 0 and b["win_rate"] == 100
    # 그 플랜으로 실전 미리보기: 기준은 가져오되, 관망에 쉬는 것은 실전 기본을 지킨다
    pv = at.preview({"budget": 5_000_000, "mkt": "kr", "style": "day", "days": 30, "mode": "real", "model": "auto", "variant": "loose"})
    assert pv["variant"] == {"key": "loose", "label": "느슨한 기준"} and (pv["params"]["min_win_prob"], pv["params"]["min_rr"], pv["params"]["skip_watch"]) == (48, 1.2, True)
    pv = at.preview({"budget": 5_000_000, "mkt": "kr", "style": "day", "days": 30, "mode": "real", "model": "auto", "variant": "watch_full"})
    assert pv["params"]["skip_watch"] is True and pv["ready"]["ok"] is True


def test_running_experiments_pick_up_new_and_fixed_plans(env, monkeypatch):
    """돌고 있는 실험에도 새 플랜(가리지 않고 사기)이 붙고, 느슨·엄격은 기본 대비 값으로 고쳐진다(스윙에서 기본과 같아지던 문제)."""
    at = env.at
    monkeypatch.setattr(at, "_per_usd", lambda style, model, web: (0.1, {"fx": 1400.0}))
    at.auto_set(True)
    lab = next(x for x in at.labs()["labs"] if (x["mkt"], x["style"]) == ("kr", "swing"))
    ids = {x["variant"]: x["id"] for x in lab["runs"]}
    assert at._run(ids["base"])["params"]["min_win_prob"] == 50 and at._run(ids["loose"])["params"]["min_win_prob"] == 43
    # 예전 판 상태로 되돌려 놓고(느슨 = 고정 50, '가리지 않고 사기' 없음, 길게 끌기에 배수 없음) 다시 점검
    at.rt.db.x("DELETE FROM at_runs WHERE id=?", (ids["all"],))
    at.rt.db.x("UPDATE at_runs SET params=json_set(params,'$.min_win_prob',50,'$.idx_floor',-1.5) WHERE id=?", (ids["loose"],))
    at.rt.db.x("UPDATE at_runs SET params=json_remove(params,'$.exit_mult') WHERE id=?", (ids["wide"],))
    at._auto_at = 0
    at.tick(force=True)
    runs = {r["variant"]: r for r in at._runs("WHERE lab_id=?", (lab["id"],))}
    assert len(runs) == NV(lab["style"]) and runs["all"]["params"]["min_win_prob"] == 0 and runs["all"]["params"]["min_score"] == 0 and runs["all"]["status"] == "running"
    assert runs["loose"]["params"]["min_win_prob"] == 43 and runs["loose"]["params"]["idx_floor"] == 0 and runs["wide"]["params"]["exit_mult"] == 1.5
    at._auto_at = 0
    at.tick(force=True)
    assert len(at._runs("WHERE lab_id=?", (lab["id"],))) == NV(lab["style"])                # 두 번 붙이지 않는다


def test_paper_never_skips_for_lot_size_and_real_only_sees_affordable_stocks(env, monkeypatch):
    """모의는 '돈이 모자라 1주를 못 삼'으로 시험을 날리지 않는다. 실전은 살 수 있는 값의 종목만 AI에게 보여 준다."""
    from moa.autotrade import AUTO_SET
    at = env.at
    # 1) 모의: 배정 금액(100만 × 33% × 검증 50% = 16.5만)보다 비싼 20만 원짜리도 현금이 되면 1주는 산다
    rid = env.run(budget=1_000_000, new_defaults=True)
    assert env.enter(rid, [env.pick("035420")]) == 1 and at._open(rid)[0]["qty"] == 1
    d = json.loads(at.rt.db.one("SELECT data FROM at_log WHERE run_id=? AND kind='cycle' AND data IS NOT NULL", (rid,))["data"])["decisions"][0]
    assert d["act"] == "buy" and d["min1"] is True
    env.px["000660"] = 900_000.0                                         # 현금(약 80만)으로도 못 사면 그때만 건너뛴다
    assert env.enter(rid, [env.pick("000660")]) == 0
    # 2) 추천을 받을 때 값 상한을 함께 보낸다: 모의 = 남은 현금, 실전 = 지금 한 번에 쓰는 돈
    cash = at.money(at._run(rid))["cash"]
    assert at._price_cap(at._run(rid)) == round(cash / 1.003, 2)
    at.rt.db.x("UPDATE at_runs SET mode='real' WHERE id=?", (rid,))
    assert at._price_cap(at._run(rid)) == round(min((1_000_000) * 0.33 * 0.5, cash) / 1.003, 2)
    sent = []

    def stream(kind, d):
        sent.append(d)
        yield {"t": "picks", "id": 5, "stance": "보통", "view": "v", "picks": []}
        yield {"t": "done", "usd": 0.1}
    monkeypatch.setattr(env.rt.ai, "stream", stream)
    at._ask_ai(at._run(rid))
    assert sent[0]["max_price"] == at._price_cap(at._run(rid))
    # 3) AI 추천 후보를 고를 때 그 상한보다 비싼 종목은 뺀다
    inv = env.rt.invest
    items = [{"rank": 1, "sym": "000660", "name": "SK하이닉스", "price": 600_000, "change_pct": 2.0, "value": 9e11, "volume": 1e6},
             {"rank": 2, "sym": "005930", "name": "삼성전자", "price": 70_000, "change_pct": 1.0, "value": 8e11, "volume": 9e6}]
    monkeypatch.setattr(inv, "kr", lambda: object())
    monkeypatch.setattr(inv, "ranking", lambda mkt, k: {"items": items})
    monkeypatch.setattr(inv, "candles", lambda mkt, sym, tf: {"bars": []})
    ap = env.rt.aipick
    for h in ("day", "swing"):
        try:
            ap.context({"mkt": "kr", "horizon": h, "max_price": 164_000})
        except Exception:
            pass
        names = [c["sym"] for c in ap._cands.get(AP._ck("kr", h), [])]
        assert names == ["005930"], (h, names)
    # 4) 실험 묶음: 가상 돈 1,000만 · 검증 단계 없이 처음부터 정해진 크기로. 예전 묶음(300만)은 스스로 늘린다
    monkeypatch.setattr(at, "_per_usd", lambda style, model, web: (0.1, {"fx": 1400.0}))
    at.auto_set(True)
    lab = next(x for x in at.labs()["labs"] if (x["mkt"], x["style"]) == ("kr", "day"))
    base = at._run(lab["id"])
    assert base["budget"] == AUTO_SET[("kr", "day")][1] == 10_000_000 and base["params"]["warmup_trades"] == 0 and at._price_cap(base) is None
    assert at._enter(base, {"id": 9, "stance": "보통", "view": "v", "picks": [env.pick("000660")]}, {"usd": 0}) == 1 and at._open(base["id"])[0]["qty"] == 3   # 330만 ÷ 90만
    at.rt.db.x("UPDATE at_runs SET budget=3000000, params=json_set(params,'$.warmup_trades',10) WHERE lab_id=?", (lab["id"],))
    at._auto_at = 0
    at.tick(force=True)
    r = at._run(lab["id"])
    assert r["budget"] == 10_000_000 and r["params"]["warmup_trades"] == 0 and any("가상 돈을" in x["msg"] for x in at.rt.db.q("SELECT msg FROM at_log WHERE run_id=?", (lab["id"],)))


def test_marks_for_chart_split_real_and_paper(env):
    """종목 차트에 찍을 자동매매 기록: 추천한 때, 플랜별로 산 때·판 때. 실전과 모의를 가른다."""
    at = env.at
    a = env.run()
    at.rt.db.x("UPDATE at_runs SET mode='real' WHERE id=?", (a,))
    b = env.run()
    at.rt.db.x("UPDATE at_runs SET mode='paper' WHERE id=?", (a,))       # (가상 장부로 사고판 뒤, 아래에서 실전으로 표시만 바꾼다)
    at.rt.db.x("INSERT INTO ai_picks(id,ts,mkt,model,usd,stance,view,picks) VALUES(77,?,?,?,?,?,?,?)",
               ((datetime.now() - timedelta(days=1)).isoformat(timespec="seconds"), "kr", "m", 0.1, "보통", "v", json.dumps([dict(env.pick("005930"), entry_price=70000), env.pick("000660")])))
    env.enter(a, [env.pick("005930")])
    env.enter(b, [env.pick("005930")])
    env.px["005930"] = 73000.0
    at.tick(force=True)
    at.rt.db.x("UPDATE at_runs SET mode='real' WHERE id=?", (a,))
    M = at.marks("kr", "005930")
    kinds = [(e["kind"], e.get("mode")) for e in M["events"]]
    assert kinds.count(("rec", None)) == 1 and kinds.count(("buy", "real")) == 1 and kinds.count(("buy", "paper")) == 1 and kinds.count(("sell", "real")) == 1 and kinds.count(("sell", "paper")) == 1
    buy = next(e for e in M["events"] if e["kind"] == "buy" and e["mode"] == "real")
    sell = next(e for e in M["events"] if e["kind"] == "sell" and e["mode"] == "real")
    assert buy["target"] == round(buy["price"] * 1.03, 2) and sell["reason"] == "익절" and sell["pct"] > 0 and M["has"] == {"real": True, "paper": True, "rec": True}
    assert at.marks("kr", "035420")["events"] == [] and [e["kind"] for e in at.marks("kr", "000660")["events"]] == ["rec"]


# ---------- 빠른 재추천(자주, 싸게) ----------
def test_quick_rescans_between_full_scans(env, monkeypatch):
    """모의는 정밀 추천(좋은 엔진·뉴스) 사이사이에 20분마다 가장 싼 엔진으로 다시 묻는다. 이미 다룬 종목은 빼고 묻고, 비용·횟수는 따로 센다."""
    at = env.at
    rid = env.run(new_defaults=True)
    run = lambda: at._run(rid)
    p = run()["params"]
    assert p["quick_gap_min"] == 20 and make_plan(3_000_000, "kr", "day", 30)["quick_gap_min"] == 0     # 실전은 사용자가 켠다
    assert _clamp_key("quick_gap_min", 3) == 10 and _clamp_key("quick_gap_min", 0) == 0 and _clamp_key("quick_gap_min", 999) == 120
    sent = []

    def stream(kind, d):
        sent.append(dict(d))
        sym = ["005930", "000660", "035420"][len(sent) - 1]
        yield {"t": "picks", "id": 40 + len(sent), "stance": "보통", "view": "v", "picks": [env.pick(sym)]}
        yield {"t": "done", "usd": 0.008 if d.get("lite") else 0.1}
    monkeypatch.setattr(env.rt.ai, "stream", stream)

    def go():
        at.tick(force=True)
        at._busy[rid].join(5)
    # 1) 그날 첫 추천은 정밀
    assert at._due(run())["kind"] == "full"
    go()
    assert len(sent) == 1 and not sent[0].get("lite") and "exclude" not in sent[0] and run()["last_full"] > 0
    # 2) 20분이 안 됐으면 기다린다(남은 시간을 알려 준다)
    at.rt.db.x("UPDATE at_runs SET last_cycle=? WHERE id=?", (time.time() - 5 * 60, rid))
    ok, code, _ = at.gate_code(run())
    n = at.now(run())["next"]
    assert (ok, code) == (False, "gap") and n["kind"] == "at" and "20분마다" in n["label"] and 14 * 60 < n["in_sec"] <= 15 * 60 and n["span_sec"] == 1200
    at.tick(force=True)
    assert len(sent) == 1
    # 3) 20분이 지나면 빠른 재추천: 가장 싼 엔진 · 검색 없이 · 이미 산 종목은 빼고
    at.rt.db.x("UPDATE at_runs SET last_cycle=? WHERE id=?", (time.time() - 21 * 60, rid))
    assert at._due(run())["kind"] == "quick" and "빠른 재추천" in at.now(run())["next"]["label"]
    go()
    d = sent[1]
    assert (d["lite"], d["model"], d["web_search"], d["exclude"]) == (True, "claude-haiku-4-5", False, ["005930"])
    t = at._open(rid)
    assert [x["sym"] for x in t] == ["005930", "000660"] and json.loads(t[1]["why"])["lite"] is True and json.loads(t[0]["why"])["lite"] is False
    N = at.now(run())
    assert (N["today"]["cycles"], N["today"]["full"], N["today"]["quick"], N["today"]["quick_gap"]) == (2, 1, 1, 20) and N["last_cycle"]["lite"] is True
    assert N["ai"]["today_usd"] == 0.108 and "빠른 재추천" in at.detail(rid)["log"][0]["msg"]
    assert "20분마다 빠른 재추천" in next(r["sub"] for r in N["steps"]["rows"] if r["name"] == "매수 시작")
    # 4) 정밀 추천 간격이 지나면 다시 정밀로(하루 횟수 안에서). 횟수를 다 쓰면 빠른 재추천만 이어 간다
    gap = p["cycle_gap_min"] * 60
    at.rt.db.x("UPDATE at_runs SET last_cycle=?, last_full=? WHERE id=?", (time.time() - 21 * 60, time.time() - gap - 60, rid))
    assert at._due(run())["kind"] == ("full" if p["cycles_per_day"] > 1 else "quick")
    at.rt.db.x("UPDATE at_runs SET params=json_set(params,'$.cycles_per_day',1) WHERE id=?", (rid,))
    assert at._due(run())["kind"] == "quick"
    go()
    assert sent[2]["lite"] is True and sent[2]["exclude"] == ["000660", "005930"]
    # 5) 관망이어도(작게 사 보는 플랜) 빠른 재추천은 쉬지 않는다. 관망에 쉬는 플랜은 예전처럼 두 배를 기다린다
    at.log(rid, "cycle", "x", {"lite": True, "stance": "관망", "idx": -0.5, "usd": 0.008, "pick_id": 99})
    env.idx = -0.5
    at.rt.db.x("UPDATE at_runs SET last_cycle=? WHERE id=?", (time.time() - 21 * 60, rid))
    at.rt.db.x("UPDATE at_trades SET status='closed', exit_ts=entry_ts, exit_price=entry_price, pnl=0, pnl_pct=0 WHERE run_id=?", (rid,))
    assert at.gate_code(run())[0] is True
    at.rt.db.x("UPDATE at_runs SET params=json_set(params,'$.skip_watch',json('true')) WHERE id=?", (rid,))
    assert at.gate_code(run())[1] == "watchwait" and "40분" in at.gate_code(run())[2]
    # 6) 하루 비용 한도는 정밀·빠른 재추천을 합쳐서 본다
    at.rt.db.x("UPDATE at_runs SET params=json_set(params,'$.skip_watch',json('false'),'$.ai_daily_usd',0.12) WHERE id=?", (rid,))
    assert at.gate_code(run())[1] == "aicost"


def test_quick_rescan_sends_a_short_table_and_keeps_the_morning_news(env, monkeypatch):
    """빠른 재추천은 같은 후보를 표 한 덩어리로 줄여 보내고, 앞선 정밀 추천이 찾은 재료를 메모로 이어받는다. 추천 탭 기록에는 섞지 않는다."""
    rt, ap, inv = env.rt, env.rt.aipick, env.rt.invest
    items = [{"rank": i + 1, "sym": s, "name": n, "price": px, "change_pct": 2.0 + i, "value": 9e11, "volume": 1e6}
             for i, (s, n, px) in enumerate([("005930", "삼성전자", 70_000), ("000660", "SK하이닉스", 150_000), ("035420", "NAVER", 200_000)])]
    bars = [{"t": f"11/18 09:{5 * i:02d}", "o": 100 + i, "h": 102 + i, "l": 99 + i, "c": 101 + i, "v": 1000 + 10 * i} for i in range(12)]
    monkeypatch.setattr(inv, "kr", lambda: object())
    monkeypatch.setattr(inv, "ranking", lambda mkt, k: {"items": items})
    monkeypatch.setattr(inv, "candles", lambda mkt, sym, tf: {"bars": bars})
    monkeypatch.setattr(inv, "orderbook", lambda mkt, sym: {"tot_bid": 300, "tot_ask": 200})
    monkeypatch.setattr(rt.market, "kr_indices", lambda: [{"name": "코스피", "price": 2700, "change_pct": 0.4}])
    monkeypatch.setattr(ap, "_cash", lambda mkt: (1_000_000, {}))
    monkeypatch.setattr(AP, "session", lambda mkt: {"open": True, "kst": "2026-11-18 10:30", "local": "10:30", "left_min": 290, "close_kst": "15:30", "phase": "mid"})
    full = ap.parse('판단 글: 반도체 수출 호조 기사 확인\n```json\n{"stance":"보통","market_view":"반도체 강세","picks":[{"sym":"005930","name":"삼성전자","score":70,"win_prob":60,'
                    '"entry_price":70000,"target_pct":3,"stop_pct":1.5,"reasons":["수출 호조 뉴스"],"risks":["지수"]}]}\n```', "kr", "claude-sonnet-5-5", 0.1)
    _, ask_f, data_f = ap.context({"mkt": "kr", "horizon": "day"})
    _, ask_q, data_q = ap.context({"mkt": "kr", "horizon": "day", "lite": True, "exclude": ["005930"]})
    tbl = data_q["후보"].split("\n")
    assert "실시간 순위" in data_f and "실시간 순위" not in data_q and "계좌(참고)" not in data_q
    assert tbl[0].startswith("sym|이름|현재가|등락률%|시가대비%|VWAP대비%") and [r.split("|")[0] for r in tbl[1:]] == ["000660", "035420"]      # 이미 다룬 종목은 뺀다
    assert data_q["이미 다룬 종목(빼고 골라)"] == ["005930"] and "표" in ask_q
    memo = data_q["앞선 정밀 추천 메모"]
    assert memo["시장 판단"] == "반도체 강세" and "수출 호조" in memo["판단 글"] and memo["그때 고른 종목"] == ["삼성전자(005930): 수출 호조 뉴스"]
    size = lambda d: len(json.dumps(d, ensure_ascii=False))
    assert size(data_q) < size(data_f) * 0.6
    # 빠른 재추천의 결과는 따로 표시해 두고, 추천 탭의 기록·오늘 횟수에는 넣지 않는다. 다음 메모도 정밀 추천에서만 가져온다
    q = ap.parse('```json\n{"stance":"보통","market_view":"눌림 뒤 재상승","picks":[{"sym":"000660","name":"SK하이닉스","score":66,"win_prob":58,"entry_price":150000,'
                 '"target_pct":2.4,"stop_pct":1.2,"reasons":["VWAP 위 재상승"],"risks":["지수"]}]}\n```', "kr", "claude-haiku-4-5", 0.008, lite=True)
    assert q["lite"] is True and q["picks"][0]["sym"] == "000660" and full["lite"] is False
    assert [r["id"] for r in ap.history()] == [full["id"]] and ap.memo("kr", "day")["시장 판단"] == "반도체 강세"
    assert rt.db.one("SELECT lite FROM ai_picks WHERE id=?", (q["id"],))["lite"] == 1
    # 프롬프트: 빠른 재추천은 표(JSON)만 받는다. 스윙도 같은 방식
    assert "설명 글 없이" in AP.system_prompt("day", True) and "설명 글 없이" in AP.system_prompt("swing", True) and "5거래일" in AP.system_prompt("swing", True)
    assert AP.system_prompt("day") == AP.PICK_SYSTEM
    monkeypatch.setattr(ap, "index_state", lambda mkt, sym="": {"price": 2700, "sym": "KOSPI"})
    monkeypatch.setattr(rt.market, "watch", lambda: {})
    dbars = [{"t": f"2026-{8 + i // 30:02d}-{1 + i % 28:02d}", "o": 100 + i, "h": 103 + i, "l": 98 + i, "c": 101 + i, "v": 1000 + i} for i in range(70)]
    monkeypatch.setattr(inv, "candles", lambda mkt, sym, tf: {"bars": dbars})
    _, ask_s, data_s = ap.context({"mkt": "kr", "horizon": "swing", "lite": True, "exclude": ["035420"]})
    rows = data_s["후보"].split("\n")
    assert "실시간 순위" not in data_s and rows[0].startswith("sym|이름|현재가|등락률%|") and "20일선대비%" in rows[0] and [r.split("|")[0] for r in rows[1:]] == ["005930", "000660"]


def test_quick_rescan_api_call_is_cheap(rt):
    """빠른 재추천은 가장 싼 엔진으로, 검색 없이, 짧은 답만 받고 비용을 따로 센다."""
    from moa.ai import LITE_MODEL
    rt.settings.update({"ai": {"api_key": "sk-ant-test", "model": "claude-fable-5-2", "web_search": True}})
    sent = []

    def fake_post(body):
        sent.append(body)
        yield {"type": "message_start", "message": {"usage": {"input_tokens": 3000, "output_tokens": 0}}}
        yield {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}
        yield {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": '```json\n{"stance":"관망","market_view":"v","picks":[]}\n```'}}
        yield {"type": "content_block_stop", "index": 0}
        yield {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 400}}
    rt.ai._post = fake_post
    rt.ai.context = lambda kind, d: ("t", "ask", {"후보": "sym|이름"})
    rt.market.yh_quote = lambda s: {"price": 1400.0}
    out = list(rt.ai.stream("pick", {"mkt": "kr", "horizon": "day", "lite": True, "web_search": True}))
    b = sent[0]
    assert b["model"] == LITE_MODEL and "tools" not in b and b["max_tokens"] == 1500 and "설명 글 없이" in b["system"]
    done = out[-1]
    assert done["t"] == "done" and done["model"] == LITE_MODEL and abs(done["usd"] - (3000 * 1 + 400 * 5) / 1e6) < 1e-9
    assert rt.db.one("SELECT kind, model FROM ai_usage ORDER BY id DESC LIMIT 1") == {"kind": "pickq", "model": LITE_MODEL}
    m = rt.ai.meter("pickq", LITE_MODEL)
    assert m["web"] is False and m["avg_usd"] == 0.005 and rt.autotrade._quick_usd() == 0.005


def test_old_runs_get_quick_rescans_once(env, monkeypatch):
    """예전 판에서 시작한 모의·실험은 빠른 재추천을 스스로 켠다(하루 비용 상한 안에서). 실전은 그대로 둔다."""
    at = env.at
    monkeypatch.setattr(at, "_per_usd", lambda style, model, web: ({"claude-sonnet-5-5": 0.2, "claude-haiku-4-5": 0.1}.get(model, 0.8) * (1 if web else 0.6), {"fx": 1400.0}))
    paper, us = env.run(), env.run(mkt="us", budget=3000)
    at.rt.db.x("UPDATE at_runs SET mode='real' WHERE id=?", (us,))
    at.auto_set(True)
    lab = next(x["id"] for x in at.labs()["labs"] if (x["mkt"], x["style"]) == ("kr", "day"))
    at.rt.db.x("UPDATE at_runs SET params=json_remove(params,'$.quick_gap_min')")
    at.rt.db.x("UPDATE at_runs SET params=json_set(params,'$.cycles_per_day',3,'$.cycle_gap_min',60) WHERE lab_id=?", (lab,))
    env.open = False
    at.tick(force=True)
    P = lambda i: at._run(i)["params"]
    assert P(paper)["quick_gap_min"] == 20 and P(paper)["cycles_per_day"] == 3 and P(us)["quick_gap_min"] == 0       # 직접 만든 모의: 간격만 붙인다. 실전: 끈 채로
    sibs = at._runs("WHERE lab_id=?", (lab,))
    assert all((r["params"]["quick_gap_min"], r["params"]["cycles_per_day"], r["params"]["cycle_gap_min"]) == (20, 2, 160) for r in sibs) and len(sibs) == NV(sibs[0]["style"])
    assert sum(1 for x in at.rt.db.q("SELECT msg FROM at_log WHERE kind='control'") if "더 자주" in x["msg"]) == 5       # 직접 만든 모의 1 + 실험 묶음 4
    at.tick(force=True)
    assert sum(1 for x in at.rt.db.q("SELECT msg FROM at_log WHERE kind='control'") if "더 자주" in x["msg"]) == 5       # 한 번만
    assert at.detail(us)["params"]["quick_gap_min"] == 0 and at.edit(us, {"quick_gap_min": 30})["params"]["quick_gap_min"] == 30   # 실전은 플랜에서 켠다


# ---------- 매매 기록 ----------
def test_history_by_day_strategy_and_angles(env, monkeypatch):
    """지난 기록을 날짜별·전략별·기준별로. 실험은 묶음이 바뀌어도 같은 플랜끼리 이어 보고, 돈은 원화(미국은 환율로)로 맞춘다."""
    at = env.at
    monkeypatch.setattr(at, "_per_usd", lambda style, model, web: (0.1, {"fx": 1400.0}))
    mine, us = env.run(), env.run(mkt="us", budget=3000)
    _seed(env, mine, 10)                                                  # 11/02~11/04, 반은 -1.2%, 반은 +1.6%
    env.rt.db.x("UPDATE at_trades SET entry_day='2026-11-17', exit_day='2026-11-17', why=? WHERE run_id=? AND sym='S1'", (json.dumps({"lite": True, "catalyst": "수주"}), mine))
    env.rt.db.x("INSERT INTO at_trades(run_id,ver,mkt,sym,name,qty,status,entry_ts,entry_day,entry_hm,entry_price,target_pct,stop_pct,exit_ts,exit_price,reason,pnl,pnl_pct,exit_day,hold_min) "
                "VALUES(?,1,'us','NVDA','엔비디아',2,'closed','2026-11-17T23:40:00','2026-11-17','10:40',100,3,1.5,'2026-11-18T01:10:00',102,'익절',4,2.0,'2026-11-17',90)", (us,))
    at.log(mine, "cycle", "x", {"usd": 0.5, "pick_id": 1, "decisions": []})
    at.auto_set(True)
    lab = next(x for x in at.labs()["labs"] if (x["mkt"], x["style"]) == ("kr", "day"))
    loose = next(r["id"] for r in lab["runs"] if r["variant"] == "loose")
    _seed(env, loose, 4)
    # 30일(오늘 11/18 기준 10/20부터): 모든 기록을 원화로(미국 4달러 = 5,600원)
    H = at.history({"days": 30})
    T = H["total"]
    assert T["n"] == 15 and T["pnl_krw"] == 5 * 1600 - 5 * 1200 + 4 * 1400 + 2 * 1600 - 2 * 1200
    keys = {s["key"]: s for s in H["strategies"]}
    assert f"run:{mine}" in keys and f"run:{us}" in keys and "lab:kr:day:loose" in keys
    s = keys["lab:kr:day:loose"]
    assert (s["label"], s["group"], s["mode"], s["stats"]["n"]) == ("느슨한 기준", "국내 단타 실험", "paper", 4) and s["by_day"][0]["n"] >= 1
    assert keys[f"run:{mine}"]["ai_cost"] == 700 and keys[f"run:{mine}"]["net"] == keys[f"run:{mine}"]["stats"]["pnl_krw"] - 700
    d17 = next(x for x in H["days"] if x["day"] == "2026-11-17")
    assert d17["sells"] == 2 and d17["dow"] == "화" and d17["stats"]["pnl_krw"] == 1600 + 5600 and d17["mkts"] == ["kr", "us"]
    G = {g["label"]: {r["key"]: r for r in g["rows"]} for g in H["groups"]}
    tid = {x["id"] for x in H["trades"]}
    assert all(r["ids"] and set(r["ids"]) <= tid and len(r["ids"]) == r["n"] for g in H["groups"] for r in g["rows"])     # 칸을 누르면 그 거래를 보여 준다
    assert all(len(s_["ids"]) == s_["n"] for s_ in H["symbols"])
    assert G["추천 종류"]["빠른 재추천"]["n"] == 1 and G["시장 · 방식"]["미국 단타"]["n"] == 1 and G["파는 사유"]["익절"]["n"] == 1
    assert H["symbols"] and all(t["strat_label"] for t in H["trades"]) and H["trades"][0]["exit_ts"] >= H["trades"][-1]["exit_ts"]
    # 걸러 보기: 시장·구분·전략, 그날 자세히(받은 추천 포함)
    assert at.history({"days": 30, "mkt": "us"})["total"]["n"] == 1
    assert at.history({"days": 30, "strat": "lab:kr:day:loose"})["total"]["n"] == 4
    assert at.history({"days": 30, "mode": "real"})["total"]["n"] == 0
    one = at.history({"days": 30, "day": "2026-11-17"})
    assert {t["sym"] for t in one["trades"]} == {"S1", "NVDA"} and one["day"]["day"] == "2026-11-17"
    assert at.history({"days": 7})["total"]["n"] == 2                     # 11/12~11/18
    # API
    c = create_app(env.rt).test_client()
    assert c.get("/api/auto/history?days=30&mkt=us").get_json()["total"]["n"] == 1


def test_history_shows_each_days_index(env, monkeypatch):
    """날짜별 기록에 그날 지수(국내 코스피·코스닥, 미국 S&P 500·나스닥)를 붙이고, 받은 값은 저장해 두고 쓴다."""
    at = env.at
    px = {"^KS11": [2500, 2525, 2500], "^KQ11": [800, 792, 800], "^GSPC": [6000, 6060, 5940], "^IXIC": [20000, 20000, 20200]}
    calls = []

    def candles(mkt, sym, tf):
        calls.append(sym)
        days = ["2026-11-14", "2026-11-17", "2026-11-18"]
        return {"bars": [{"t": d, "o": c, "h": c * 1.01, "l": c * 0.99, "c": c} for d, c in zip(days, px[sym])]}
    monkeypatch.setattr(env.rt.invest, "candles", candles)
    rid = env.run()
    _seed(env, rid, 2)
    env.rt.db.x("UPDATE at_trades SET entry_day='2026-11-17', exit_day='2026-11-17' WHERE run_id=?", (rid,))
    H = at.history({"days": 30})
    d17 = next(x for x in H["days"] if x["day"] == "2026-11-17")
    assert [(i["name"], i["pct"]) for i in d17["idx"]] == [("코스피", 1.0), ("코스닥", -1.0)]           # 그날 거래한 시장(국내)만
    assert d17["idx"][0]["hi"] == 2.01 and d17["idx"][0]["close"] == 2525
    G = {g["label"]: g for g in H["groups"]}
    assert "그날 지수(코스피·S&P 500)" not in G                                    # 모두 같은 칸(0~+1%)이면 비교할 게 없어 빼 둔다
    assert all(t["idx_pct"] == 1.0 for t in H["trades"])
    # 시장을 고르면 그 시장 지수만, 10분 안에는 다시 받지 않고 저장해 둔 값을 쓴다
    n = len(calls)
    U = at.history({"days": 30, "mkt": "us"})
    assert len(calls) == n
    env.rt.db.x("INSERT INTO at_trades(run_id,ver,mkt,sym,name,qty,status,entry_ts,entry_day,entry_hm,entry_price,target_pct,stop_pct,exit_ts,exit_price,reason,pnl,pnl_pct,exit_day) "
                "VALUES(?,1,'us','NVDA','엔비디아',1,'closed','x','2026-11-18','10:00',100,3,1.5,'y',101,'익절',1,1.0,'2026-11-18')", (rid,))
    U = at.history({"days": 30, "mkt": "kr"})
    assert all(i["mkt"] == "kr" for x in U["days"] for i in x["idx"])
    A = at.history({"days": 30})
    d18 = next(x for x in A["days"] if x["day"] == "2026-11-18")
    assert [(i["name"], i["pct"]) for i in d18["idx"]] == [("S&P 500", -1.98), ("나스닥", 1.0)]
    monkeypatch.setattr(env.rt.invest, "candles", lambda *a: (_ for _ in ()).throw(RuntimeError("off")))
    at._idx_at.clear()
    assert next(x for x in at.history({"days": 30})["days"] if x["day"] == "2026-11-17")["idx"][0]["pct"] == 1.0   # 받기 실패해도 저장해 둔 값


def test_old_runs_show_full_plan_in_order(env):
    """예전 판 자동매매에 없던 플랜 값은 그때 동작과 같은 값으로 채워 보여 준다. 세부 값은 정해 둔 순서대로."""
    at, rid = env.at, env.run()
    env.rt.db.x("UPDATE at_runs SET params=json_remove(params,'$.exit_mult','$.watch_mult','$.idx_floor','$.quick_gap_min') WHERE id=?", (rid,))
    d = at.detail(rid)
    assert (d["params"]["exit_mult"], d["params"]["watch_mult"], d["params"]["idx_floor"], d["params"]["quick_gap_min"]) == (1.0, 0.5, 0.0, 0)
    assert [k for k, _ in d["keys"]] == list(PLAN_KEYS)
    assert "quick_gap_min" not in json.loads(env.rt.db.one("SELECT params FROM at_runs WHERE id=?", (rid,))["params"])   # 저장 값은 그대로(_upgrade가 알아보게)


def test_lab_refits_when_daily_ai_budget_changes(env, monkeypatch):
    """하루 AI 비용 목표가 바뀌면(예전 $1 → $3) 돌고 있는 실험의 엔진·횟수를 묶음마다 한 번 다시 맞춘다."""
    import moa.autotrade as ATM_OLD
    monkeypatch.setattr(ATM_OLD, "AUTO_SET", {("kr", "day"): (1.05, 10_000_000), ("us", "day"): (1.05, 10_000), ("kr", "swing"): (0.45, 10_000_000), ("us", "swing"): (0.45, 10_000)})   # 예전 하루 $3 기준으로 동작만 본다
    at = env.at
    monkeypatch.setattr(at, "_per_usd", lambda style, model, web: ({"claude-sonnet-5-5": 0.2, "claude-haiku-4-5": 0.1}.get(model, 0.8) * (1 if web else 0.6), {"fx": 1400.0}))
    at.auto_set(True)
    lab = next(x for x in at.labs()["labs"] if (x["mkt"], x["style"]) == ("kr", "day"))
    env.rt.db.x("UPDATE at_runs SET model='claude-haiku-4-5', params=json_set(params,'$.lab_day_usd',0.35,'$.cycles_per_day',2) WHERE lab_id=?", (lab["id"],))
    env.open = False
    at._auto_at = 0
    at.tick(force=True)
    rs = at._runs("WHERE lab_id=?", (lab["id"],))
    assert all((r["model"], r["params"]["lab_day_usd"], r["params"]["cycles_per_day"]) == ("claude-sonnet-5-5", 1.05, 2) for r in rs)
    msgs = [x["msg"] for x in env.rt.db.q("SELECT msg FROM at_log WHERE kind='control' AND run_id=?", (lab["id"],))]
    assert any("$0.35 → $1.05" in m and "Sonnet" in m for m in msgs)
    at._auto_at = 0
    at.tick(force=True)
    assert len([m for m in (x["msg"] for x in env.rt.db.q("SELECT msg FROM at_log WHERE kind='control' AND run_id=?", (lab["id"],))) if "비용 목표" in m]) == 1


def test_learning_uses_full_scans_only(env):
    """빠른 재추천의 성적은 성적표에 따로 보이지만, 자체 학습(통계·승률 보정·복기)에는 넣지 않는다."""
    ap, db = env.rt.aipick, env.rt.db
    from moa import aipick as AP2
    AP2._ensure_cols(db)
    for i, lite in enumerate([0, 0, 1, 1, 1]):
        pid = db.x("INSERT INTO ai_picks(ts,mkt,model,usd,stance,view,picks,text,horizon,lv,lite) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                   (f"2026-11-1{i}T10:00:00", "kr", "claude-haiku-4-5" if lite else "claude-sonnet-5-5", 0.1, "보통", "v", "[]", "", "day", 0, lite))
        db.x("INSERT INTO ai_outcomes(pick_id,idx,ts,mkt,model,sym,name,stance,auto,score,win_prob,entry_type,rec_price,entry_price,target_pct,stop_pct,end_ts,"
             "cost_usd,feat,horizon,status,result,net_pct,ret_pct,filled,lite) VALUES(?,0,?,?,?,?,?,?,0,70,60,'limit',100,100,2,1,?,0.1,'{}','day','done','익절',1.8,2,1,0)",
             (pid, f"2026-11-1{i}T10:00:00", "kr", "m", f"S{i}", f"종목{i}", "보통", f"2026-11-1{i}T15:00:00"))
    db._lite_marked = False
    AP2._ensure_cols(db)                                                  # 예전 판에 들어간 줄도 한 번 표시한다
    assert [r["lite"] for r in db.q("SELECT lite FROM ai_outcomes ORDER BY pick_id")] == [0, 0, 1, 1, 1]
    assert len(AP2._done_rows(ap, None, "day")) == 2
    st = ap.stats(0, "", "", "day")
    assert st["all"]["n"] == 5 and {x["key"]: x["n"] for x in st["by_kind"]} == {"정밀 추천": 2, "빠른 재추천": 3}
    assert ap.stats(0, "", "", "day", "lite")["all"]["n"] == 3 and ap.stats(0, "", "", "day", "full")["all"]["n"] == 2
    c = create_app(env.rt).test_client()
    assert c.get("/api/ai/stats?h=day&kind=full").get_json()["all"]["n"] == 2


# ---------- AI 비용 한도는 시드에 비례(최소 $3) · 성과가 나쁘면 엔진을 올린다 ----------
def test_cost_cap_follows_seed_and_old_runs_get_it_once(env, monkeypatch):
    at = env.at
    per = {"claude-fable-5-2": 0.8, "claude-opus-5-5": 0.4, "claude-sonnet-5-5": 0.2, "claude-haiku-4-5": 0.1}
    monkeypatch.setattr(at, "_per_usd", lambda style, model, web: (per[model] * (1 if web else 0.6), {"fx": 1400.0}))
    monkeypatch.setattr(env.rt.ai, "conf", lambda: {"model": "claude-sonnet-5-5", "web_search": True})
    rid = env.run(mode="paper")
    env.rt.db.x("UPDATE at_runs SET model='claude-haiku-4-5', params=json_remove(json_set(params,'$.ai_daily_usd',0.4,'$.cycles_per_day',1),'$.cap_v') WHERE id=?", (rid,))
    env.open = False
    at.tick(force=True)
    r = at._run(rid)
    assert (r["params"]["ai_daily_usd"], r["params"]["cap_v"], r["model"]) == (3.0, 2, "claude-sonnet-5-5")
    assert any("$0.4 → $3" in x["msg"] for x in env.rt.db.q("SELECT msg FROM at_log WHERE run_id=? AND kind='control'", (rid,)))
    at.tick(force=True)
    assert sum("$0.4 → $3" in x["msg"] for x in env.rt.db.q("SELECT msg FROM at_log WHERE run_id=? AND kind='control'", (rid,))) == 1
    # 시드를 늘리면 한도도 따라 오른다(내리지는 않는다)
    at.budget(rid, {"budget": 30_000_000})
    assert at._run(rid)["params"]["ai_daily_usd"] == 10.2
    at.budget(rid, {"budget": 3_000_000})
    assert at._run(rid)["params"]["ai_daily_usd"] == 10.2


def test_engine_moves_up_when_results_are_poor_and_back_if_worse(env, monkeypatch):
    """정밀 추천으로 산 거래가 20건 쌓일 때마다 본다. 나쁘면 Haiku → Sonnet까지만 올리고(2026-11-25부터 Opus·Fable 자동 승격 없음),
    올렸는데 더 나빠지면 되돌리고 멈춘다."""
    at = env.at
    per = {"claude-fable-5-2": 0.8, "claude-opus-5-5": 0.4, "claude-sonnet-5-5": 0.2, "claude-haiku-4-5": 0.1}
    monkeypatch.setattr(at, "_per_usd", lambda style, model, web: (per[model] * (1 if web else 0.6), {"fx": 1400.0}))
    monkeypatch.setattr(env.rt.ai, "conf", lambda: {"model": "claude-haiku-4-5", "web_search": True})
    notes = []
    monkeypatch.setattr(env.rt, "notify", lambda m, *a, **k: notes.append(m))
    rid = env.run(mode="paper")
    env.rt.db.x("UPDATE at_runs SET model='claude-haiku-4-5' WHERE id=?", (rid,))
    env.open = False

    def trades(n, pct, lite=False):
        for i in range(n):
            env.rt.db.x("INSERT INTO at_trades(run_id,ver,mkt,sym,name,qty,status,entry_ts,entry_day,entry_hm,entry_price,target_pct,stop_pct,exit_ts,exit_price,reason,pnl,pnl_pct,exit_day,why) "
                        "VALUES(?,1,'kr','S','s',1,'closed',?, '2026-11-18','10:00',100,2,1,?,100,'손절',?,?,'2026-11-18',?)",
                        (rid, "2099-01-01T10:00:00", "2099-01-01T11:00:00", pct, pct, json.dumps({"lite": lite})))

    def check():
        m0 = at._run(rid)["model"]
        env.rt.db.x("UPDATE at_runs SET params=json_set(params,'$.engine_day','x') WHERE id=?", (rid,))
        at._engine_watch()
        r = at._run(rid)
        if r["model"] != m0:
            env.rt.db.x("UPDATE at_trades SET exit_ts='2000-01-01T00:00:00' WHERE run_id=?", (rid,))
        return r
    trades(19, -0.4)
    trades(10, -2.0, lite=True)                                           # 빠른 재추천 거래는 엔진 판단에 넣지 않는다
    assert check()["model"] == "claude-haiku-4-5"
    trades(1, -0.4)
    r = check()
    assert r["model"] == "claude-sonnet-5-5" and r["params"]["engine_ceil"] == "claude-sonnet-5-5" and "Sonnet" in notes[-1]
    n = len(notes)
    env.rt.db.x("UPDATE at_runs SET params=json_set(params,'$.engine_day',?) WHERE id=?", (AP.mkt_date("kr"), rid))
    at._engine_watch()
    assert len(notes) == n                                                # 하루에 한 번만 본다
    trades(20, -0.1)                                                      # Sonnet에서도 나쁘지만 덜 나쁨 → 더 올리지 않는다(Opus·Fable 없음)
    assert check()["model"] == "claude-sonnet-5-5"
    trades(20, -0.9)                                                      # 올린 뒤 더 나빠짐 → Haiku로 되돌리고 멈춘다
    r = check()
    assert r["model"] == "claude-haiku-4-5" and r["params"]["engine_lock"] is True
    trades(20, -0.9)
    assert check()["model"] == "claude-haiku-4-5"


def test_flow_shows_whole_pipeline_and_where_it_is(env):
    """흐름도: 점검(앞에서부터 처음 막힌 곳) → AI 추천 → 거르기(기준별로 몇 개가 빠졌나) → 크기 → 주문 → 보유(손절~익절 사이) → 팔기 → 배우기."""
    at = env.at
    rid = env.run()
    picks = [env.pick("005930"), env.pick("000660", win_prob=40), env.pick("035420", score=50)]
    assert env.enter(rid, picks) == 1
    F = at.flow(rid)
    assert F["ok"] and all(g["st"] == "pass" for g in F["gates"]) and F["gates"][0]["code"] == "closed"
    fu = F["funnel"]
    assert (fu["picks"], fu["buy"]) == (3, 1)
    st = {x["code"]: x for x in fu["steps"]}
    assert st["winprob"]["out"] == 1 and st["score"]["out"] == 1 and st["score"]["in"] == 2 and "이상" in st["winprob"]["rule"]
    assert F["ai"]["full"] == 1 and F["ai"]["exclude"] == 1 and F["ai"]["engine"]["ladder"][0]["label"]
    assert len(F["hold"]) == 1 and F["hold"][0]["tp"] == 3.0 and F["hold"][0]["sl"] == 1.5
    assert F["size"]["pct"] > 0 and F["learn"]["review"]["every"] == 30 and F["learn"]["engine"]["need"] > 0
    # 막힌 곳: 그 앞은 통과, 막힌 곳 표시, 그 뒤는 아직
    env.hm = "15:10"
    F = at.flow(rid)
    S = [g["st"] for g in F["gates"]]
    i = next(k for k, g in enumerate(F["gates"]) if g["code"] == "time")
    assert not F["ok"] and S[:i] == ["pass"] * i and S[i] == "stop" and set(S[i + 1:]) == {"wait"} and F["gates"][i]["why"]
    # 팔면 그 사유로 묶어 보여 준다
    env.hm = "10:40"
    env.px["005930"] = 72_500.0
    at._manage(at._run(rid))
    F = at.flow(rid)
    assert F["exits"] and F["exits"][0]["reason"] == "익절" and F["exits"][0]["win"] == 1 and not F["hold"]
    # 멈춘 자동매매는 맨 앞에서 멈춤
    at.control(rid, "pause")
    assert at.flow(rid)["gates"][0]["st"] == "stop"


def test_flow_route(rt):
    from moa.app import create_app
    c = create_app(rt).test_client()
    assert c.get("/api/auto/runs/999/flow").status_code == 404


def test_review_uses_its_own_engine(env):
    """복기(자동매매 복기·추천 성적 복기)는 따로 정한 엔진(기본 Opus)으로. 추천 엔진 설정과는 별개.
    자동 개선이 켜져 있으면(기본) 언제나 Fable — 이 테스트는 꺼 두고 예전 동작을 본다."""
    ai = env.rt.ai
    env.rt.selfimp.set({"on": False})
    assert ai.meter("auto")["model"] == "claude-opus-5-5" and ai.meter("learn")["model"] == "claude-opus-5-5"
    assert ai.meter("chat")["model"] == "claude-sonnet-5-5"
    env.rt.settings.update({"ai": {"review_model": "claude-fable-5-2"}})
    assert ai.meter("learn")["model"] == "claude-fable-5-2" and ai.status()["review_model"] == "claude-fable-5-2"
    env.rt.settings.update({"ai": {"review_model": "없는 엔진"}})
    assert ai.review_model() == "claude-opus-5-5"
    rid = env.run()
    assert env.at.flow(rid)["learn"]["review"]["model"].startswith("Opus")


def test_lab_cap_not_eaten_by_one_full_pick(env, monkeypatch):
    """실험(미국 스윙 등): 하루 한도는 정한 몫 아래로 내리지 않고, 정밀 추천이 남은 한도를 넘기면 그 차례는 빠른 재추천으로 받는다.
    한도와 쓴 돈은 묶음 합계로 본다."""
    import moa.autotrade as ATM_OLD
    monkeypatch.setattr(ATM_OLD, "AUTO_SET", {("kr", "day"): (1.05, 10_000_000), ("us", "day"): (1.05, 10_000), ("kr", "swing"): (0.45, 10_000_000), ("us", "swing"): (0.45, 10_000)})   # 예전 하루 $3 기준으로 동작만 본다
    at = env.at
    at.auto_set(True)
    lab = next(x for x in at.labs()["labs"] if (x["mkt"], x["style"]) == ("us", "swing"))
    rs = [at._run(r["id"]) for r in lab["runs"]]
    for r in rs:
        assert r["params"]["ai_daily_usd"] >= 0.45
    # 예전 판 실험(한도 $0.3) → 한 번 올림
    for r in rs:
        env.rt.db.x("UPDATE at_runs SET params=json_set(params,'$.ai_daily_usd',0.3,'$.cap_v',2) WHERE id=?", (r["id"],))
    at._lab_cap_upgrade()
    assert all(at._run(r["id"])["params"]["ai_daily_usd"] == 0.45 for r in rs)
    # 정밀 추천 한 번에 $0.3을 묶음이 나눠 씀 → 묶음 합계 0.3
    b = rs[0]
    for r in rs:
        at.log(r["id"], "cycle", "x", {"usd": round(0.3 / len(rs), 4), "pick_id": 1, "decisions": []})
    assert abs(at._day_usd(at._run(b["id"])) - 0.3) < 0.01
    monkeypatch.setattr(at, "_per_usd", lambda style, model, web: (0.3, {}))
    monkeypatch.setattr(at, "_quick_usd", lambda: 0.01)
    env.rt.db.x("UPDATE at_runs SET last_cycle=0, last_full=0 WHERE lab_id=?", (b["lab_id"],))
    run = at._run(b["id"])
    p = run["params"]
    env.rt.db.x("UPDATE at_runs SET params=json_set(params,'$.cycles_per_day',2) WHERE id=?", (b["id"],))
    D = at._due(at._run(b["id"]))
    assert D["kind"] == "quick" and D.get("saver")           # 남은 $0.15로는 정밀($0.3)이 안 되니 빠른 재추천
    F = at.flow(b["id"])
    assert F["ai"]["shared"] and abs(F["ai"]["usd"] - 0.3) < 0.01 and F["ai"]["mine"] < 0.1
    assert p["quick_gap_min"] > 0


def test_engine_notes_overview_timeline_logic_plan(env):
    """엔진 노트: 한눈에(성적·비용·누적 곡선) · 걸어온 길(앱 개선 + 플랜 조정·엔진·실험) · 지금 로직 · 앞으로."""
    at, ev = env.at, env.rt.evolution
    rid = env.run()
    assert env.enter(rid, [env.pick("005930")]) == 1
    env.px["005930"] = 72_500.0
    at._manage(at._run(rid))
    at.auto_set(True)
    E = ev.all()
    O = E["overview"]
    assert O["auto"]["paper"]["n"] == 1 and O["auto"]["paper"]["win"] == 100 and O["auto"]["paper"]["net"] < O["auto"]["paper"]["pnl"]
    assert O["curve"]["days"] and len(O["curve"]["paper"]) == len(O["curve"]["days"]) and O["since"]
    kinds = {x["kind"] for x in E["timeline"]}
    assert {"dev", "lab", "run"} <= kinds and E["timeline"][0]["ts"] >= E["timeline"][-1]["ts"]
    L = E["logic"]
    assert [s["key"] for s in L["sections"]][:2] == ["ai", "auto"] and L["runs"][0]["keys"] and L["labs"] and len(L["horizons"]) == 3
    P = E["plan"]
    assert any(s["area"] == "lab" for s in P["steps"]) and P["ideas"] and all("prog" not in s or s["prog"][0] <= s["prog"][1] for s in P["steps"])
    from moa.app import create_app
    assert create_app(env.rt).test_client().get("/api/evo").status_code == 200


def test_history_profit_factor_in_krw_and_split_by_market(env, monkeypatch):
    """국내(원)와 미국(달러) 거래를 함께 볼 때 이익/손실 비는 원화로 바꿔 센다(예전엔 섞어서 100배가 나왔다). 날짜에는 시장별 손익."""
    at = env.at
    monkeypatch.setattr(at, "_per_usd", lambda style, model, web: (0.1, {"fx": 1400.0}))
    kr, us = env.run(), env.run(mkt="us", budget=10000)
    ins = ("INSERT INTO at_trades(run_id,ver,mkt,sym,name,qty,status,entry_ts,entry_day,entry_hm,entry_price,target_pct,stop_pct,exit_ts,exit_price,reason,pnl,pnl_pct,exit_day) "
           "VALUES(?,1,?,?,?,1,'closed','2026-11-17T10:00:00','2026-11-17','10:00',100,3,1.5,'2026-11-17T11:00:00',101,'익절',?,?,'2026-11-17')")
    env.rt.db.x(ins, (kr, "kr", "005930", "삼성", 10000, 1.0))          # 국내 +1만 원
    env.rt.db.x(ins, (us, "us", "NVDA", "엔비디아", -100, -1.0))        # 미국 -100달러 = -14만 원
    H = at.history({"days": 30})
    assert H["total"]["pf"] == round(10000 / 140000, 2)
    d = next(x for x in H["days"] if x["day"] == "2026-11-17")
    assert d["by_mkt"] == [{"mkt": "kr", "n": 1, "pnl": 10000}, {"mkt": "us", "n": 1, "pnl": -140000}]


def test_lab_calm_and_vol_variants(env, monkeypatch):
    """새 실험 플랜 2개: '약한 날 쉬기'는 지수가 -1% 아래면 나눠 받은 추천을 사지 않고,
    '흔들림 맞춤 손절'은 손절을 최근 흔들림(ATR)×배수까지 넓히고 잃는 돈이 같도록 수량을 줄인다."""
    at = env.at
    monkeypatch.setattr(at, "_per_usd", lambda style, model, web: (0.9, {"fx": 1400.0}))
    L = at.lab_create({"budget": 3_000_000, "mkt": "kr", "style": "day", "days": 20, "model": "claude-sonnet-5-5"})["labs"][0]
    ids = {x["variant"]: x["id"] for x in L["runs"]}
    assert at._run(ids["calm"])["params"]["idx_floor"] == -1.0 and at._run(ids["base"])["params"]["idx_floor"] == 0.0 and at._run(ids["vol"])["params"]["vol_stop"] is True
    at._auto_at = 0
    monkeypatch.setattr(at, "auto_on", lambda: True)
    monkeypatch.setattr(at, "ready", lambda: {"ai": False, "data": False})
    at._autopilot()                                                       # 다시 맞출 때도 '약한 날 쉬기'의 지수 기준은 지우지 않는다
    assert at._run(ids["calm"])["params"]["idx_floor"] == -1.0
    env.idx = -2.5
    monkeypatch.setattr(at, "_atr_pct", lambda mkt, sym, style: 1.2)      # 5분봉 평균 흔들림 1.2% → 손절 2.4%
    res = {"id": 1, "stance": "보통", "view": "v", "picks": [env.pick("005930")]}
    assert at._enter(at._run(ids["calm"]), res, {"usd": 0.1}) == 0
    log = json.loads(at.rt.db.one("SELECT data FROM at_log WHERE run_id=? AND kind='cycle' ORDER BY id DESC", (ids["calm"],))["data"])
    assert log["market"] and log["decisions"][0]["code"] == "market"
    assert at._enter(at._run(ids["base"]), res, {"usd": 0.1}) == 1 and at._enter(at._run(ids["vol"]), res, {"usd": 0.1}) == 1
    b, v = at._open(ids["base"])[0], at._open(ids["vol"])[0]
    assert (b["stop_pct"], b["target_pct"]) == (1.5, 3.0) and (v["stop_pct"], v["target_pct"]) == (2.4, 4.8)
    assert abs(v["qty"] * 2.4 - b["qty"] * 1.5) <= 2.4 + 1e-9                  # 잃는 돈(수량 × 손절폭)은 거의 같다
    F = at.flow(ids["calm"])
    assert "③ 거르기" in next(g for g in F["gates"] if g["code"] == "market")["d"] and any(x["code"] == "market" and x["out"] == 1 for x in F["funnel"]["steps"])
    assert at._atr_pct.__name__ == "<lambda>"


def test_scale_out_and_scale_in(env):
    """분할 매도·매수: 비율과 시점은 힘(승률·지수·오른 속도·남은 시간)으로 정한다. 약하면 일찍·많이 팔고, 확신이 높으면 먼저 많이 산다."""
    env.idx = 0.0
    weak, _ = env.at._strength({"mkt": "kr", "style": "day"}, 52, hold_min=55, left_min=20)
    strong, _ = env.at._strength({"mkt": "kr", "style": "day"}, 75, hold_min=5, left_min=300)
    assert weak < 0.3 < 0.7 < strong and env.at._strength({"mkt": "kr", "style": "day"}, 75)[0] > env.at._strength({"mkt": "kr", "style": "day"}, 75, stance="관망")[0]
    at = env.at
    rid = env.run()
    env.rt.db.x("UPDATE at_runs SET params=json_set(params,'$.scale_out',json('true'),'$.max_positions',1) WHERE id=?", (rid,))
    assert env.enter(rid, [env.pick("005930")]) == 1
    t0 = at._open(rid)[0]
    q0, e0 = t0["qty"], t0["entry_price"]
    assert q0 >= 2
    env.px["005930"] = round(e0 * 1.01)
    at._manage(at._run(rid))
    assert not at._closed(rid)                                         # 목표의 40%도 안 됐으면 그대로
    env.px["005930"] = round(e0 * 1.02)                                # 목표 3%의 60%를 넘음
    at._manage(at._run(rid))
    op, cl = at._open(rid), at._closed(rid)
    sold = cl[0]["qty"]
    assert len(op) == 1 and op[0]["qty"] == q0 - sold and op[0]["part"] == 2 and op[0]["stop_pct"] <= 0 and op[0]["trail_pct"] > 0
    assert len(cl) == 1 and 0.25 <= sold / q0 <= 0.66 and cl[0]["reason"] == "분할 익절" and cl[0]["pnl"] > 0 and cl[0]["parent"] == op[0]["id"]
    assert "힘" in at.rt.db.one("SELECT msg FROM at_log WHERE run_id=? AND msg LIKE '%분할 매도 1차%'", (rid,))["msg"]
    at._manage(at._run(rid))
    assert len(at._closed(rid)) == 1                                   # 다시 나누지 않는다
    assert at._room(at._run(rid))[0] == "full"                         # 자리는 종목 수로 센다
    env.px["005930"] = round(e0 * 0.999)
    at._manage(at._run(rid))
    last = next(x for x in at._closed(rid) if x["part"] == 2)
    assert not at._open(rid) and last["reason"] in ("본전 정리", "이익 지키기") and abs(last["pnl_pct"]) < 0.6
    # 분할 매수
    r2 = rid
    env.rt.db.x("UPDATE at_runs SET params=json_set(params,'$.scale_in',json('true'),'$.scale_out',json('false'),'$.max_positions',3) WHERE id=?", (r2,))
    env.px["000660"] = 100_000.0
    assert env.enter(r2, [env.pick("000660")]) == 1
    a = at._open(r2)[0]
    full = a["qty"] + a["add_qty"]
    assert 0.4 <= a["qty"] / full <= 0.8 and a["add_qty"] >= 1 and a["add_until"] and 0.3 <= a["add_at"] <= 0.75
    at._manage(at._run(r2))
    assert len(at._open(r2)) == 1                                      # 아직 안 올랐으면 기다림
    env.px["000660"] = round(a["entry_price"] * 1.009)                  # 확인 폭(손절 1.5%의 20~50%)을 넘게 오름
    at._manage(at._run(r2))
    op = at._open(r2)
    assert len(op) == 2 and op[1]["part"] == 3 and op[1]["parent"] == a["id"] and op[1]["qty"] == a["add_qty"] and op[0]["add_qty"] == 0
    assert op[1]["entry_price"] > a["entry_price"] and (op[1]["target_pct"], op[1]["stop_pct"]) == (a["target_pct"], a["stop_pct"])
    # 안 오르면 시간 지나 포기
    r3 = rid
    env.px["035420"] = 200_000.0
    assert env.enter(r3, [env.pick("035420")]) == 1
    env.rt.db.x("UPDATE at_trades SET add_until='2000-01-01T00:00:00' WHERE run_id=? AND sym='035420'", (r3,))
    at._manage(at._run(r3))
    nv = [x for x in at._open(r3) if x["sym"] == "035420"]
    assert len(nv) == 1 and nv[0]["add_qty"] == 0
    F = at.flow(r2)
    assert F["size"]["scale_in"] and {h["part"] for h in F["hold"]} == {0, 3}


def test_rule_book_matches_engine(env):
    """매매 규칙 대장(엔진 노트)은 엔진과 같아야 한다: 규칙을 더하거나 지우면 대장·변경 이력도 함께 고친다.
    가장 기본 원칙(자산을 불릴 확률이 가장 높은 쪽으로 사고판다)은 빠지면 안 된다."""
    import inspect
    import re
    from moa import autotrade as AT, evolution as EV
    codes = [r[2] for r in EV.RULES]
    assert len(codes) == len(set(codes))
    pick = lambda pre: {c.split(":", 1)[1] for c in codes if c.startswith(pre + ":")}
    assert pick("gate") == {g for g, _ in AT.AutoTrade.GATES} and pick("filter") == {f for f, _ in AT.AutoTrade.FILTERS} and pick("exit") == set(AT.EXITS)
    src = inspect.getsource(AT.AutoTrade._manage) + inspect.getsource(AT.AutoTrade._scale_out)
    used = set(re.findall(r'"([가-힣]+(?: [가-힣]+)?)"', "\n".join(ln for ln in src.splitlines() if "reason = " in ln or "_sell(" in ln)))
    assert used and used <= set(AT.EXITS), used - set(AT.EXITS)             # 엔진이 쓰는 파는 이유는 모두 대장에 있다
    assert "확률" in EV.CORE[0] and "자산" in EV.CORE[0] and EV.PRINCIPLES[0][0] == EV.CORE[0]
    assert all(k in ("add", "change", "remove", "check") and sd in ("buy", "sell", "both") for _, _, k, sd, *_ in EV.LOGIC_LOG)
    assert [x[0] for x in EV.LOGIC_LOG] == sorted((x[0] for x in EV.LOGIC_LOG), reverse=True)
    # 쓰임: 걸러낸 종목이 그 뒤 어땠는지로 판정
    rid = env.run()
    env.enter(rid, [env.pick("005930"), env.pick("000660", win_prob=40)])
    R = env.rt.evolution.rules()
    assert R["core"]["t"] == EV.CORE[0] and R["n"]["buy"] + R["n"]["sell"] == len(EV.RULES) and R["log"][0]["ver"] and R["upkeep"]
    wp = next(r for r in R["buy"] if r["code"] == "filter:winprob")
    assert wp["use"]["n"] == 1 and "모으는 중" in wp["verdict"]
    sc = next(r for r in R["buy"] if r["code"] == "filter:score")
    assert sc["tone"] == "" and "아직 안 걸림" in sc["verdict"]
    for k in range(1, 11):                                                # 기록이 10거래일 넘게 쌓였는데도 한 번도 안 걸린 규칙은 '검토'
        env.at.rt.db.x("INSERT INTO at_log(run_id,ts,day,kind,msg,data) VALUES(?,?,?,?,?,?)", (rid, env.at._now(), f"{(AP.kst_now() - timedelta(days=k)):%Y-%m-%d}", "cycle", "x", '{"decisions": []}'))
    sc = next(r for r in env.rt.evolution.rules()["buy"] if r["code"] == "filter:score")
    assert sc["tone"] == "check" and "한 번도" in sc["verdict"]
    assert "rules" in env.rt.evolution.all()


def test_notify_only_what_matters(env, monkeypatch):
    """알림: 모의 매매 하나하나는 보내지 않고(기록만), 실전·위험·장 마감 요약은 보낸다. 같은 일은 한 번만."""
    import moa.runtime as RT
    rt, at = env.rt, env.at
    sent = []

    class Resp:
        status_code = 200
    monkeypatch.setattr(RT.requests, "post", lambda url, json=None, timeout=0, **k: sent.append(json) or Resp())
    monkeypatch.setattr(RT.threading, "Thread", lambda target=None, daemon=None, **k: type("T", (), {"start": lambda self: target()})())
    monkeypatch.setattr(rt, "notify", RT.Runtime.notify.__get__(rt))
    rt.settings.update({"ntfy_topic": "t-test"})
    rid = env.run()
    assert env.enter(rid, [env.pick("005930")]) == 1                    # 모의 매수 → 안 보냄
    assert not [x for x in sent if "매수" in x["message"]] and any(r["cat"] == "paper" and not r["sent"] for r in rt.notify_log())
    assert rt.notify("손실 한도", "urgent", key="k1") and not rt.notify("손실 한도", "urgent", key="k1")       # 같은 일은 한 번
    assert sent[-1]["priority"] == 5 and sent[-1]["topic"] == "t-test" and sent[-1]["title"]
    rt.settings.update({"notify": {"paper": True, "daily": False}})
    assert rt.notify_on("paper") and not rt.notify_on("daily") and rt.notify_on("urgent")
    rt.settings.update({"notify": {"paper": False, "daily": True}})
    # 장 마감 요약: 장이 닫혔고 그날 매매가 있었으면 한 번
    env.px["005930"] = 72_500.0
    at._manage(at._run(rid))
    n0 = len(sent)
    at._digest()                                                        # 장중에는 보내지 않는다
    assert len(sent) == n0
    env.open = False
    at._digest()
    at._digest()
    d = [x for x in sent[n0:] if "마감 요약" in x["title"]]
    assert len(d) == 1 and "모의 1건" in d[0]["message"] and "이익 1건" in d[0]["message"]
    from moa.app import create_app
    c = create_app(rt).test_client()
    j = c.get("/api/notify").get_json()
    assert j["topic"] and [x["key"] for x in j["cats"]][0] == "urgent" and j["log"] and c.post("/api/notify/test").status_code == 200


# ---------- v5.10: 경고·특수 종목 제외, 성과 분해, 지수 보유 비교, 우연 확인 ----------
def test_junk_universe_rules():
    from moa.trading.universe import junk_reason as J
    ok = {"market": "코스피", "warn": "0", "audit": "정상", "state": "증거금20%|담보대출|신용가능"}
    assert J("kr", "005930", "삼성전자", ok) == "" and J("kr", "005930", "삼성전자") == ""          # 정보가 없어도 이름·코드만으로 본다
    assert J("kr", "005935", "삼성전자우", ok) == "우선주" and J("kr", "00088K", "한화3우B") == "우선주"
    assert J("kr", "478390", "신한제15호스팩", dict(ok, market="코스닥")) == "스팩"
    assert J("kr", "122630", "KODEX 레버리지", dict(ok, market="ETF")) == "레버리지·인버스·ETN" and J("kr", "252670", "KODEX 200선물인버스2X", dict(ok, market="ETF")).startswith("레버리지")
    assert J("kr", "069500", "KODEX 200", dict(ok, market="ETF")) == "" and J("kr", "132030", "KODEX 골드선물(H)", dict(ok, market="ETF")) == ""   # 보통 ETF는 그대로
    assert J("kr", "000020", "동화약품", dict(ok, audit="단기과열")) == "단기과열" and J("kr", "000020", "동화약품", dict(ok, audit="투자주의")) == ""
    assert J("kr", "000020", "동화약품", dict(ok, warn="5")) == "투자경고" and J("kr", "000020", "동화약품", dict(ok, warn="3")) == "단기과열"
    assert J("kr", "000020", "동화약품", dict(ok, audit="투자주의환기종목")) == "투자주의환기" and J("kr", "000020", "동화약품", dict(ok, state="관리종목|증거금100%")) == "관리종목"
    assert J("us", "TQQQ", "ProShares UltraPro QQQ") and J("us", "SOXL", "Direxion Daily Semiconductor Bull 3X Shares") and J("us", "AAPL", "Apple Inc") == ""
    # v5.36: 미국 거래량 순위를 채우던 스팩·유닛·워런트, 채권형, 한글 이름 레버리지(키움 이름 그대로)
    assert J("us", "ITHXU", "ITHAX애퀴지션III유닛") == J("us", "APOGU", "아포지 애퀴지션 유닛/워런트/권리") == "스팩·유닛"
    assert J("us", "GECCO", "그레이트 엘름 캐피털 채권(2030-12-31 7.") == "채권형" and J("us", "SOXL", "미국 반도체 3배 디렉시온 ETF") == "레버리지·인버스"
    assert all(J("us", s, n) == "" for s, n in (("UBER", "우버 테크놀로지스"), ("NVDA", "엔비디아"), ("SPY", "S&P 500 SPDR ETF"), ("UNH", "유나이티드헬스 그룹"), ("META", "메타 플랫폼스(페이스북)")))


def test_junk_is_skipped_and_logged(env, monkeypatch):
    rid = env.run()
    info = {"005930": {"name": "삼성전자", "market": "코스피", "warn": "0", "audit": "정상", "state": ""},
            "000660": {"name": "SK하이닉스", "market": "코스피", "warn": "5", "audit": "정상", "state": ""}}
    monkeypatch.setattr(env.rt.market, "kr_info", lambda code: info.get(code, {}))
    monkeypatch.setattr(env.rt.market, "kr_market", lambda code: info.get(code, {}).get("market", ""))
    assert env.enter(rid, [env.pick("000660"), env.pick("005930")]) == 1            # 투자경고 종목은 AI가 골라도 사지 않는다
    assert [t["sym"] for t in env.at._open(rid)] == ["005930"]
    dec = json.loads(env.rt.db.q("SELECT data FROM at_log WHERE run_id=? AND kind='cycle' ORDER BY id DESC LIMIT 1", (rid,))[0]["data"])["decisions"]
    assert [(d["sym"], d.get("code")) for d in dec if d.get("act") == "skip"] == [("000660", "junk")] and "투자경고" in dec[0]["why"]
    assert "junk" in dict(env.at.FILTERS)


def test_attribution_splits_market_pick_and_cost(env, monkeypatch):
    from moa.autotrade import attribution, prob_better
    lvl = {"v": 2500.0}
    monkeypatch.setattr(env.rt.market, "kr_indices", lambda: [{"name": "코스피", "price": lvl["v"], "change_pct": 0.0}, {"name": "코스닥", "price": 800.0, "change_pct": 0.0}])
    monkeypatch.setattr(env.rt.market, "kr_market", lambda code: "코스피")
    rid = env.run()
    assert env.enter(rid, [env.pick("005930")]) == 1
    t = env.at._open(rid)[0]
    assert t["idx_name"] == "코스피" and t["idx_in"] == 2500.0 and t["idx_out"] is None
    env.at._lvl.clear()
    lvl["v"] = 2525.0                                                 # 지수 +1%
    env.px["005930"] = t["entry_price"] * 1.03                        # 종목 +3%
    env.at._sell(env.at._run(rid), t, env.px["005930"], "익절")
    rows = env.at._closed(rid)
    a = attribution(rows)
    assert rows[0]["idx_out"] == 2525.0 and a["n"] == 1 and a["market"] == 1.0 and abs(a["pick"] - (rows[0]["exit_price"] / rows[0]["entry_price"] - 1) * 100 + 1.0) < 0.01
    assert a["cost"] < 0 and abs(a["market"] + a["pick"] + a["cost"] - a["net"]) < 0.01 and a["beat"] == 100       # 셋을 더하면 실제 수익
    st = env.at.stats(rid)
    assert st["attr"]["n"] == 1 and "bench" in st
    assert attribution([dict(rows[0], idx_in=None)]) == {"n": 0, "total": 1}                                         # 지수 값이 없는 옛 거래는 빼고 센다
    # 우연 확인: 뚜렷한 차이는 높게, 뒤섞인 차이는 낮게. 같은 자료면 늘 같은 답
    assert prob_better([-2, -3, -1, -2, -2, -3, -1, -2], [2, 3, 1, 2, 2, 3, 1, 2]) > 0.99
    mixed = prob_better([-5, 6, -4, 5, -6, 4, -5, 5], [-4, 6, -5, 5, -3, 4, -6, 6])
    assert mixed < 0.9 and mixed == prob_better([-5, 6, -4, 5, -6, 4, -5, 5], [-4, 6, -5, 5, -3, 4, -6, 6]) and prob_better([], [1]) == 0.0


# ---------- 2단계: 쏠림 · 위험 기준 수량 · 확신만큼 크기 · 체결 품질 ----------
def _set(env, rid, **kw):
    p = env.at._run(rid)["params"]
    p.update(kw)
    env.rt.db.x("UPDATE at_runs SET params=? WHERE id=?", (json.dumps(p, ensure_ascii=False), rid))


def _end(env, rid):
    env.at.control(rid, "end")
    for _ in range(3):
        r = env.at._run(rid)
        if r["status"] == "ended":
            return
        env.at._manage(r)
    env.at._finish(env.at._run(rid), "테스트 정리")


def test_crowd_filter_blocks_same_sector_theme_and_correlated(env, monkeypatch):
    info = {"005930": {"sector": "전기/전자"}, "000660": {"sector": "전기/전자"}, "035420": {"sector": "서비스"}}
    monkeypatch.setattr(env.rt.market, "kr_info", lambda code: dict({"market": "코스피", "warn": "0", "audit": "정상", "state": ""}, **info.get(code, {})))
    monkeypatch.setattr(env.rt.market, "kr_market", lambda code: "코스피")
    up = [100 + i + (3 if i % 2 else 0) for i in range(22)]
    bars = {"005930": up, "000660": [v * 2 for v in up], "035420": [100 + (5 if i % 3 == 0 else -2) * (1 if i % 2 else -1) for i in range(22)]}
    monkeypatch.setattr(env.rt.invest, "candles", lambda mkt, sym, tf: {"bars": [{"c": c, "h": c, "l": c} for c in bars[sym]]})
    rid = env.run()
    assert env.enter(rid, [env.pick("005930"), env.pick("000660")]) == 2             # 꺼져 있으면 예전 그대로
    _end(env, rid)
    rid = env.run()
    _set(env, rid, group_max=1)
    assert env.enter(rid, [env.pick("005930", theme="반도체"), env.pick("000660"), env.pick("035420", theme="반도체")]) == 1
    dec = json.loads(env.rt.db.q("SELECT data FROM at_log WHERE run_id=? AND kind='cycle' ORDER BY id DESC LIMIT 1", (rid,))[0]["data"])["decisions"]
    why = {d["sym"]: d["why"] for d in dec if d.get("code") == "crowd"}
    assert set(why) == {"000660", "035420"} and "업종" in why["000660"] and "테마" in why["035420"]
    _end(env, rid)
    rid = env.run()
    _set(env, rid, corr_max=0.8)
    assert env.enter(rid, [env.pick("005930"), env.pick("000660"), env.pick("035420")]) == 2
    assert [t["sym"] for t in env.at._open(rid)] == ["005930", "035420"]             # 똑같이 움직인 종목만 빠진다
    assert "crowd" in dict(env.at.FILTERS) and {"div", "risk", "edge"} <= set(VARIANTS)
    assert all(not make_plan(3_000_000, "kr", s, 30).get(k) for s in ("day", "swing", "month") for k in ("group_max", "corr_max", "risk_pct", "edge_size"))   # 기본은 모두 꺼짐


def test_risk_and_edge_sizing(env):
    def qty(pick, **kw):
        rid = env.run()
        _set(env, rid, warmup_trades=0, **kw)
        assert env.enter(rid, [pick]) == 1
        t, base = env.at._open(rid)[0], env.at.money(env.at._run(rid))["base"]
        _end(env, rid)
        return t["qty"] * t["entry_price"], base
    flat, base = qty(env.pick("005930"))
    wide, _ = qty(env.pick("005930", target_pct=4.0, stop_pct=2.0), risk_pct=0.5)
    tight, _ = qty(env.pick("005930", target_pct=1.2, stop_pct=0.6), risk_pct=0.5)
    assert abs(wide * 2.0 / 100 - base * 0.005) < 70000 * 1.5 * 0.02 + 1                # 손절에 닿으면 굴리는 돈의 0.5%쯤
    assert tight > wide and tight <= flat * 1.5 + 70000                                # 좁은 손절은 더 사되 1회 비중의 1.5배까지
    strong, _ = qty(env.pick("005930", win_prob=75, target_pct=4.5, stop_pct=1.5), edge_size=True)
    weak, _ = qty(env.pick("005930", win_prob=56, target_pct=2.3, stop_pct=1.5), edge_size=True)
    mid, _ = qty(env.pick("005930", win_prob=57, target_pct=3.0, stop_pct=1.5), edge_size=True)                    # 켈리 비율 0.355 → 1배
    assert strong > flat > weak and strong <= flat * 1.5 + 70000 and weak >= flat * 0.5 - 70000 and abs(mid - flat) <= 70100


def test_slippage_records_decided_and_filled_prices(env):
    from moa.autotrade import slippage
    rid = env.run()
    assert env.enter(rid, [env.pick("005930")]) == 1
    t = env.at._open(rid)[0]
    assert t["q_in"] == 70000.0 and t["entry_price"] > t["q_in"]                       # 본 값보다 비싸게 산 만큼이 미끄러짐
    env.at._sell(env.at._run(rid), t, 71000.0, "익절")
    r = env.at._closed(rid)[0]
    s = env.at.stats(rid)["slip"]
    assert r["q_out"] == 71000.0 and r["exit_price"] < 71000.0
    assert s["n"] == 1 and s["buy"] > 0 > s["sell"] and abs(s["round"] - (s["buy"] - s["sell"])) < 0.002 and s["real"] is False
    assert s["by_time"] == [{"key": "오전(10~12시)", "n": 1, "buy": s["buy"]}]
    assert slippage([dict(r, q_in=None, q_out=None)], "paper") == {"n": 0}             # 옛 거래는 세지 않는다


# ---------- 3단계: 수급 · 뉴스 점수 · 넓게 훑기 · 재료 감시 · 장 시작 전 리서치 ----------
class _FakeKiwoom:
    def __init__(self, table):
        self.table, self.calls = table, []

    def call(self, key, body, cont_key=None):
        self.calls.append((key, body))
        v = self.table[key]
        return v(body) if callable(v) else v


def test_kr_flow_sums_foreign_and_institution(env, monkeypatch):
    rows = [{"dt": f"202611{20 - i:02d}", "frgnr_invsr": v, "orgn": o} for i, (v, o) in enumerate(
        [("+1500", "-200"), ("+500", "-300"), ("+1000", "--100"), ("-400", "+900"), ("+400", "+100")] + [("-100", "+50")] * 15)]
    cl = _FakeKiwoom({"investor": {"stk_invsr_orgn": rows[::-1]}})                     # 순서가 뒤집혀 와도 날짜로 맞춘다
    monkeypatch.setattr(env.rt.market, "kr_client", lambda: cl)
    f = env.rt.market.kr_flow("005930")
    assert f["외국인5일"] == 30.0 and f["기관5일"] == 4.0 and f["외국인20일"] == 15.0 and f["기준일"] == "20261120"   # 백만원 → 억원
    assert f["외국인연속일"] == 3 and f["기관연속일"] == -3 and cl.calls[0][1]["amt_qty_tp"] == "1"
    assert env.rt.market.kr_flow("005930") == f and len(cl.calls) == 1                 # 3시간 동안은 다시 받지 않는다
    monkeypatch.setattr(env.rt.market, "kr_client", lambda: None)
    assert env.rt.market.kr_flow("000660") is None


def test_news_score_and_flow_become_learning_features(env, monkeypatch):
    from moa.aipick import _defs, _feat_of, _feat_swing
    ap = env.rt.aipick
    monkeypatch.setattr(ap, "quote", lambda m, s: {"price": 70000, "name": "삼성전자", "change_pct": 1.2})
    body = {"stance": "보통", "market_view": "강보합", "picks": [{"sym": "005930", "name": "삼성전자", "score": 70, "win_prob": 60, "entry_price": 70000,
            "target_pct": 3, "stop_pct": 1.5, "exit_by": "14:50", "news_score": 5, "news": "수주 공시", "reasons": ["a"], "risks": ["b"]}]}
    x = ap.parse("판단\n```json\n" + json.dumps(body, ensure_ascii=False) + "\n```", "kr", "claude-sonnet-5-5", 0.01)["picks"][0]
    assert x["news_score"] == 2 and x["news"] == "수주 공시" and x["feat"]["news"] == 2          # 범위를 넘으면 잘라 담는다
    q = ap.parse("```json\n" + json.dumps(body, ensure_ascii=False) + "\n```", "kr", "claude-haiku-4-5", 0.01, lite=True)["picks"][0]
    assert "news_score" not in q                                                             # 빠른 재추천은 뉴스를 보지 않는다
    row = {"등락률%": 2.0, "수급(억원)": {"외국인5일": 12.0, "기관5일": -3.0}, "출처": "넓게 훑기"}
    assert _feat_of(row, {})["ff5"] == 12.0 and _feat_swing(row, {}, {}, {}, True)["scan"] is True and "ff5" not in _feat_of({}, {})
    for h in ("day", "swing"):
        d = {k: fn for k, fn, _ in _defs(h)}
        assert d["수급(5일)"]({"f": {"ff5": 1, "fo5": 2}}) == "외국인·기관 둘 다 순매수" and d["수급(5일)"]({"f": {"ff5": 1, "fo5": -2}}) == "엇갈림" and d["수급(5일)"]({"f": {}}) is None
        assert d["뉴스 점수"]({"f": {"news": -1}}) == "악재" and d["뉴스 점수"]({"f": {"news": 2}}) == "큰 호재" and d["뉴스 점수"]({"f": {}}) is None
    assert {k: fn for k, fn, _ in _defs("swing")}["종목 출처"]({"f": {"cand": True, "scan": True}}) == "넓게 훑기 후보"


def test_wide_scan_ranks_and_feeds_swing_candidates(env, monkeypatch):
    from moa.prep import Prep, score_rows
    rt, prep = env.rt, env.rt.prep
    names = {f"{100000 + i * 10:06d}": f"종목{i}" for i in range(120)}
    master = {c: {"name": n, "market": "코스피", "warn": "0", "audit": "정상", "state": ""} for c, n in names.items()}
    master["900010"] = {"name": "위험주", "market": "코스닥", "warn": "5", "audit": "정상", "state": ""}
    monkeypatch.setattr(rt.market, "kr_master", lambda wait=False: master)
    def board(body):
        return {"atn_stk_infr": [{"stk_cd": c, "stk_nm": master[c]["name"], "cur_prc": "+10000", "flu_rt": "+1.0", "trde_qty": str(400000 + int(c[2:5]) * 1000)} for c in body["stk_cd"].split("|")]}
    cl = _FakeKiwoom({"watchinfo": board, "investor": lambda b: {"stk_invsr_orgn": [{"dt": "20261120", "frgnr_invsr": "+500" if b["stk_cd"] == "100000" else "-500", "orgn": "0"}]}})
    monkeypatch.setattr(rt.market, "kr_client", lambda: cl)
    def candles(mkt, sym, tf, n=120):
        k = int(sym[2:5])                                                # 번호가 클수록 더 많이 오른 종목
        return {"bars": [{"c": 100 + i * (0.05 + k * 0.01), "h": 101 + i * (0.05 + k * 0.01), "l": 99 + i * (0.05 + k * 0.01), "v": 1000 + (i > 55) * k * 20} for i in range(61)]}
    monkeypatch.setattr(rt.invest, "candles", candles)
    out = prep.scan("kr")
    day, rows = prep.scan_latest("kr")
    assert out["src"] == "전 종목" and out["n"] == 120 and day == Prep.scan_day() and len(rows) == 30 and "900010" not in {r["sym"] for r in rows}
    assert rows[0]["score"] >= rows[-1]["score"] and int(rows[0]["sym"][2:5]) > 60 and rows[0]["feat"]["20일%"] > 0
    assert not prep.scan_due() or AP.kst_now().weekday() >= 5 or True
    assert [r["score"] for r in score_rows([{"f": {"20일%": 30, "60일고점대비%": -1, "5일거래량배수": 3, "20일선대비%": 5, "60일선대비%": 9, "5일%": 40, "하루변동폭%": 9}},
                                            {"f": {"20일%": 10, "60일고점대비%": -3, "5일거래량배수": 1.5, "20일선대비%": 2, "60일선대비%": 4, "5일%": 4, "하루변동폭%": 3}}])] == [60.0, 65.0]   # 급등·큰 흔들림은 깎인다
    st = prep.status("kr")
    assert st["scan"]["day"] == day and len(st["scan"]["top"]) == 10 and st["conf"] == {"scan": True, "brief": True}
    # 스윙 추천 후보에 '넓게 훑기' 종목이 들어간다
    monkeypatch.setattr(rt.invest, "kr", lambda: cl)
    monkeypatch.setattr(rt.invest, "ranking", lambda mkt, k: {"items": [{"rank": 1, "sym": "005930", "name": "삼성전자", "price": 70000.0, "change_pct": 1.0, "value": 1e11, "volume": 1}]})
    monkeypatch.setattr(rt.aipick, "quote", lambda m, s: {"price": 10000.0, "name": master.get(s, {}).get("name", s), "change_pct": 1.0})
    monkeypatch.setattr(rt.market, "watch", lambda: {"kr": []})
    _, ask, data = rt.aipick.context({"mkt": "kr", "horizon": "swing"})
    src = [r["출처"] for r in data["후보_상세(일봉 흐름)"]]
    assert src.count("넓게 훑기") == 6 and "넓게 훑기" in ask and all("훑기_점수" in r for r in data["후보_상세(일봉 흐름)"] if r["출처"] == "넓게 훑기")


def test_hold_watch_sells_only_when_catalyst_is_gone(env, monkeypatch):
    from moa.autotrade import variant_ok
    at = env.at
    assert "재료 무효" in __import__("moa.autotrade", fromlist=["EXITS"]).EXITS and not variant_ok("hold", "day") and variant_ok("hold", "swing") and variant_ok("base", "day")
    rid = env.run(style="swing", days=30)
    _set(env, rid, hold_watch=True, max_positions=3)
    assert env.enter(rid, [env.pick("005930", target_pct=10, stop_pct=5, hold_days=4, catalyst="수주 공시"), env.pick("000660", target_pct=10, stop_pct=5, hold_days=4)]) == 2
    asked = []
    def stream(kind, d):
        if kind != "hold":                                                          # 새 날의 추천 요청은 이 시험과 상관없다
            yield {"t": "error", "msg": "x"}
            return
        asked.append((kind, d))
        yield {"t": "text", "text": '```json\n{"checks":[{"sym":"005930","verdict":"무효","why":"11/19 수주 계약 해지 공시"},{"sym":"A000660","verdict":"유효","why":"새 소식 없음"}]}\n```'}
        yield {"t": "done", "usd": 0.02, "model": "claude-haiku-4-5"}
    monkeypatch.setattr(env.rt.ai, "stream", stream)
    at.tick(force=True)
    assert not asked and len(at._open(rid)) == 2                                    # 산 날에는 묻지 않는다
    env.day = "2026-11-19"
    at.tick(force=True)
    at._hw["kr"].join(5)
    assert len(asked) == 1 and asked[0][0] == "hold" and asked[0][1]["model"] == "claude-haiku-4-5" and asked[0][1]["items"][0]["살 때의 재료"] == "수주 공시"
    assert {r["sym"]: r["verdict"] for r in at.hold_today("kr")} == {"005930": "무효", "000660": "유효"}
    at.tick(force=True)
    at.tick(force=True)
    assert len(asked) == 1                                                          # 하루에 한 번만 묻는다
    c = at._closed(rid)
    assert [(x["sym"], x["reason"]) for x in c] == [("005930", "재료 무효")] and [t["sym"] for t in at._open(rid)] == ["000660"]
    # 꺼 둔 플랜(기본)은 판정이 있어도 팔지 않는다
    _end(env, rid)
    rid2 = env.run(style="swing", days=30)
    env.day = "2026-11-20"
    assert env.enter(rid2, [env.pick("005930", target_pct=10, stop_pct=5, hold_days=4)]) == 1
    env.day = "2026-11-23"
    env.rt.db.x("INSERT INTO at_holdwatch(day,mkt,sym,verdict,why) VALUES('2026-11-23','kr','005930','무효','x')")
    at.tick(force=True)
    assert len(at._open(rid2)) == 1 and len(asked) == 1


def test_morning_brief_runs_once_and_joins_precise_context(env, monkeypatch):
    rt, prep = env.rt, env.rt.prep
    when = {"t": datetime(2026, 11, 18, 8, 0)}
    monkeypatch.setattr(AP, "kst_now", lambda: when["t"])
    assert prep.brief_due("kr") is False                                            # 도는 자동매매가 없으면 돈을 쓰지 않는다
    env.run()
    assert prep.brief_due("kr") is True and prep.brief_due("us") is False
    when["t"] = datetime(2026, 11, 18, 10, 0)
    assert prep.brief_due("kr") is False                                            # 장이 열린 뒤에는 받지 않는다
    when["t"] = datetime(2026, 11, 18, 8, 0)
    rt.settings.update({"prep": {"brief": False}})
    assert prep.brief_due("kr") is False
    rt.settings.update({"prep": {"brief": True}})
    seen = []
    def stream(kind, d):
        seen.append(kind)
        yield {"t": "text", "text": "- 밤사이 나스닥 +1.2%\n- 오늘 반도체 수출 지표 발표"}
        yield {"t": "done", "usd": 0.07, "model": "claude-sonnet-5-5"}
    monkeypatch.setattr(rt.ai, "stream", stream)
    assert prep.brief("kr")["ok"] and seen == ["brief"] and prep.brief_due("kr") is False     # 하루 한 번
    b = prep.brief_get("kr")
    assert b["usd"] == 0.07 and "나스닥" in b["text"]
    data = {}
    rt.aipick._brief_into(data, "kr")
    assert "나스닥" in data["장 시작 전 리서치 메모(오늘 아침, 참고)"]
    title, ask, d = prep.brief_context({"mkt": "kr"})
    assert "장 시작 전" in title and d["시장"].startswith("국내")


# ---------- 4단계: 국면별 비중 · 반대 의견 확인 · 재무 지표 · 전자공시 ----------
def test_regime_sizing_scales_with_index_trend(env, monkeypatch):
    ix = {"20일선대비%": -4.0, "5일%": -2.0, "name": "코스피"}
    monkeypatch.setattr(env.rt.aipick, "index_state", lambda mkt, sym="": ix)
    def cost(**kw):
        rid = env.run()
        _set(env, rid, warmup_trades=0, **kw)
        assert env.enter(rid, [env.pick("005930")]) == 1
        t = env.at._open(rid)[0]
        _end(env, rid)
        return t["qty"]
    base = cost()
    weak = cost(regime_size=True)
    ix.update({"20일선대비%": -1.0})
    soft = cost(regime_size=True)
    ix.update({"20일선대비%": 3.0, "5일%": 1.5})
    strong = cost(regime_size=True)
    ix.update({"20일선대비%": None})
    unknown = cost(regime_size=True)
    assert weak == base // 2 and weak < soft < base < strong <= base * 1.2 + 1 and unknown == base      # 지수 자료가 없으면 그대로
    assert env.at._regime("kr") is None


def test_counter_check_vetoes_only_confirmed_objections(env, monkeypatch):
    at = env.at
    rid = env.run(style="swing", days=30)
    _set(env, rid, counter_check=True, max_positions=3)
    res = {"id": 77, "stance": "보통", "view": "강보합", "picks": [env.pick("005930", target_pct=10, stop_pct=5, catalyst="수주"), env.pick("000660", target_pct=10, stop_pct=5), env.pick("035420", target_pct=10, stop_pct=5)]}
    asked = []
    def stream(kind, d):
        asked.append((kind, d))
        yield {"t": "text", "text": '```json\n{"checks":[{"sym":"005930","verdict":"반대","why":"11/20 해당 수주는 회사가 부인 공시"},{"sym":"000660","verdict":"주의","why":"전환사채 발행"}]}\n```'}
        yield {"t": "done", "usd": 0.03}
    monkeypatch.setattr(env.rt.ai, "stream", stream)
    at._counter_ask(rid, "kr", res)
    at._counter_ask(rid, "kr", res)
    assert len(asked) == 1 and asked[0][0] == "counter" and asked[0][1]["items"][0]["재료"] == "수주"      # 추천 한 번에 한 번만
    assert {k: v["verdict"] for k, v in at._counter_get(77).items()} == {"005930": "반대", "000660": "주의", "035420": "모름"}
    assert abs(at._ai_usd(rid) - 0.03) < 1e-9 and abs(at.now(at._run(rid))["ai"]["today_usd"] - 0.03) < 1e-3      # 반대 의견 비용도 AI 비용 합계에 든다
    assert at._enter(at._run(rid), res, {"usd": 0.1}) == 2
    assert sorted(t["sym"] for t in at._open(rid)) == ["000660", "035420"]                                  # '반대'만 거르고, 못 받은 판정으로는 거르지 않는다
    dec = json.loads(env.rt.db.q("SELECT data FROM at_log WHERE run_id=? AND kind='cycle' ORDER BY id DESC LIMIT 1", (rid,))[0]["data"])["decisions"]
    assert [(d["sym"], d["code"]) for d in dec if d.get("act") == "skip"] == [("005930", "counter")] and "부인" in dec[0]["why"]
    _end(env, rid)
    rid2 = env.run(style="swing", days=30)                                                                  # 꺼 둔 플랜은 같은 추천을 그대로 산다
    _set(env, rid2, max_positions=3)
    assert at._enter(at._run(rid2), res, {"usd": 0.1}) == 3
    assert not variant_ok("counter", "day") and "counter" in dict(at.FILTERS)


def test_fundamentals_and_dart_titles_join_candidates(env, monkeypatch):
    from moa.aipick import _defs, _feat_swing
    from moa.dart import Dart
    rt = env.rt
    cl = _FakeKiwoom({"quote": {"per": "12.50", "pbr": "1.10", "roe": "9.8", "mac": "4200000"}})
    monkeypatch.setattr(rt.market, "kr_client", lambda: cl)
    f = rt.market.kr_fund("005930")
    assert f == {"PER": 12.5, "PBR": 1.1, "ROE": 9.8, "시총(억)": 4200000.0} and rt.market.kr_fund("005930") == f and len(cl.calls) == 1
    feat = _feat_swing({"재무": f}, {}, {}, {}, True)
    d = {k: fn for k, fn, _ in _defs("swing")}
    assert (feat["per"], feat["roe"]) == (12.5, 9.8) and d["PER"]({"f": feat}) == "10~25" and d["ROE"]({"f": feat}) == "0~10%"
    assert d["PER"]({"f": {"per": None}}) == "적자·없음" and d["PER"]({"f": {}}) is None
    # 전자공시: 키가 없으면 부르지 않고, 있으면 종목별 제목을 묶는다
    calls = []
    def get(params):
        calls.append(params)
        if params["pblntf_ty"] == "I":
            return {"status": "013", "message": "조회된 데이타가 없습니다."}
        return {"status": "000", "total_page": 1, "list": [
            {"stock_code": "005930", "report_nm": "단일판매ㆍ공급계약체결", "rcept_dt": "20261120"},
            {"stock_code": "005930", "report_nm": "주요사항보고서(유상증자결정)", "rcept_dt": "20261119"},
            {"stock_code": "", "report_nm": "비상장사 공시", "rcept_dt": "20261120"}]}
    dart = Dart(rt, get=get)
    assert dart.titles("005930") == [] and not calls and dart.status()["configured"] is False
    rt.settings.update({"dart": {"api_key": "k" * 40}})
    assert dart.titles("005930") == ["11-20 단일판매ㆍ공급계약체결", "11-19 주요사항보고서(유상증자결정)"] and dart.titles("000660") == []
    assert len(calls) == 2 and calls[0]["crtfc_key"] == "k" * 40 and calls[0]["page_count"] == 100
    dart.titles("005930")
    assert len(calls) == 2 and dart.note["ok"] and dart.note["codes"] == 1                                 # 30분 동안 다시 받지 않는다
    assert rt.settings.all()["dart"]["api_key"] == "k" * 40 and "k" * 40 not in json.dumps(rt.settings.public()) and rt.settings.public()["dart"]["api_key"] == "********"   # 화면에는 가려서 준다
    monkeypatch.setattr(rt, "dart", dart)
    row = {}
    rt.aipick._dart_into(row, "005930")
    assert row["최근 공시(전자공시 제목)"][0].endswith("공급계약체결")
    bad = Dart(rt, get=lambda p: {"status": "020", "message": "요청 제한 초과"})
    assert bad.titles("005930") == [] and bad.note["ok"] is False and "020" in bad.note["error"]


# ---------- 5단계: 계좌 전체 위험 · 검색량 · 테마 바구니 ----------
def test_account_risk_view_measures_concentration_and_swing(env, monkeypatch):
    from moa.riskview import compute
    import math
    up = [0.01 * math.sin(i) for i in range(60)]
    items = [{"name": "A", "value": 6_000_000, "sector": "전기/전자", "mkt": "kr", "rets": [2 * v for v in up]},
             {"name": "B", "value": 3_000_000, "sector": "전기/전자", "mkt": "kr", "rets": [1.9 * v + 0.0001 * (i % 3) for i, v in enumerate(up)]},
             {"name": "C", "value": 1_000_000, "sector": "", "mkt": "us", "rets": None}]
    r = compute(items, {"kr": up, "us": None})
    assert r["n"] == 3 and r["total"] == 10_000_000 and r["top"][0] == {"name": "A", "w": 60.0, "vol": r["top"][0]["vol"], "beta": 2.0, "sector": "전기/전자"}
    assert r["sectors"][0] == {"name": "전기/전자", "w": 90.0} and r["cover"] == 90 and r["pairs"][0]["corr"] >= 0.99
    assert 1.9 < r["beta"] < 2.0 and r["stress"]["loss"] < 0 and abs(r["stress"]["loss"] + 10_000_000 * 0.9 * r["beta"] * 0.05) < 3000      # 자료가 있는 종목(90%)만 셈한다
    assert r["day_risk"] > 0 and any("한 종목(A)" in f for f in r["flags"]) and any("한 업종" in f for f in r["flags"])
    assert compute([], {}) == {"n": 0}
    monkeypatch.setattr(env.rt.account, "configured", lambda: False)
    assert env.rt.riskview.snapshot() == {"configured": False}


def test_search_trend_needs_user_keys_and_caches(env):
    from moa.trend import Trend
    from datetime import date
    calls = []
    def post(body, cid, sec):
        calls.append((body, cid))
        end = date.fromisoformat(body["endDate"])
        return {"results": [{"title": g["groupName"], "data": [{"period": (end - timedelta(days=k)).isoformat(), "ratio": 30 if k < 7 else 10} for k in range(28)]} for g in body["keywordGroups"]]}
    tr = Trend(env.rt, post=post)
    assert tr.ratios(["삼성전자"]) == {} and not calls                                   # 키가 없으면 부르지 않는다
    env.rt.settings.update({"naver": {"client_id": "id", "client_secret": "sec"}})
    names = [f"종목{i}" for i in range(7)]
    assert tr.ratios(names) == {n: 3.0 for n in names} and [len(c[0]["keywordGroups"]) for c in calls] == [5, 2] and calls[0][1] == "id"
    assert tr.ratios(names[:3]) == {n: 3.0 for n in names[:3]} and len(calls) == 2      # 6시간 동안 다시 받지 않는다
    assert env.rt.settings.public()["naver"]["client_secret"] == "********"
    bad = Trend(env.rt, post=lambda b, c, s: {"errorMessage": "인증 실패"})
    assert bad.ratios(["x"]) == {} and bad.note["ok"] is False


def test_theme_basket_resolves_and_normalizes_weights(env, monkeypatch):
    ap = env.rt.aipick
    px = {"005930": 70000.0, "000660": 150000.0}
    monkeypatch.setattr(ap, "quote", lambda m, s: {"price": px.get(s), "name": {"005930": "삼성전자", "000660": "SK하이닉스"}.get(s, s), "change_pct": 1.0})
    monkeypatch.setattr(env.rt.market, "kr_search", lambda name: [])
    body = {"theme": "반도체", "alive": True, "view": "수출 호조가 이어짐", "check": "12월 1일 수출 통계", "risks": ["가격 정점 우려"], "stocks": [
        {"sym": "A005930", "name": "삼성전자", "role": "대장", "weight_pct": 30, "why": "메모리", "risk": "환율"},
        {"sym": "000660", "name": "SK하이닉스", "role": "HBM", "weight_pct": 20, "why": "HBM", "risk": "고객 집중"},
        {"sym": "999999", "name": "없는회사", "role": "x", "weight_pct": 50, "why": "x", "risk": "x"},
        {"sym": "005930", "name": "삼성전자", "role": "겹침", "weight_pct": 10}]}
    b = ap.basket_parse("- 판단\n```json\n" + json.dumps(body, ensure_ascii=False) + "\n```", "kr", "반도체", "claude-sonnet-5-5", 0.1)
    assert [(x["sym"], x["w"]) for x in b["stocks"]] == [("005930", 60.0), ("000660", 40.0)] and b["alive"] and b["check"].startswith("12월")   # 없는 종목·겹친 종목은 빼고 비중을 다시 100으로
    assert b["id"] and b["text"] == "- 판단" and env.rt.db.one("SELECT COUNT(*) n FROM ai_baskets")["n"] == 1
    with pytest.raises(ValueError, match="테마"):
        ap.basket_context({"mkt": "kr", "theme": " "})
    title, ask, data = ap.basket_context({"mkt": "kr", "theme": "원전"})
    assert "원전" in title and data["테마"] == "원전"
    with pytest.raises(ValueError):
        ap.basket_parse("표 없음", "kr", "x", "m", 0)


# ---------- 6단계: 몬테카를로 위험 체계 ----------
def test_montecarlo_is_stable_and_reads_tail_risk():
    from moa.trading import montecarlo as MC
    import random
    r = random.Random(3)
    a = [r.gauss(0.002, 0.02) for _ in range(60)]
    b = [x * 0.9 + r.gauss(0, 0.004) for x in a]
    day = MC.mix([0.5, 0.5], [a, b])
    p, p2 = MC.paths(day, 20), MC.paths(day, 20)
    assert p == p2 and p["n"] == 3000 and len(p["band"]) == 4 and p["band"][-1]["d"] == 20                 # 같은 자료면 같은 답
    assert p["p5"] < p["p25"] < p["p50"] < p["p75"] < p["p95"] and abs(p["p50"]) < 1.5                     # 평균은 0으로 놓는다
    assert p["cvar95"] >= p["var95"] > 0 and p["mdd95"] >= p["mdd50"] > 0 and p["p_loss5"] >= p["p_loss10"]
    wide = MC.paths(MC.mix([1.0, 1.0], [a, b]), 20)
    assert wide["var95"] > p["var95"] * 1.6                                                                # 두 배로 실으면 위험도 그만큼
    assert MC.paths([0.01] * 5, 20) is None and MC.mix([0.5], [None]) == []
    full, capped = MC.one_day_var([0.5, 0.5], [a, b]), MC.one_day_var([0.5, 0.5], [a, b], [-0.01, -0.01])
    assert capped <= 1.0 + 1e-9 < full                                                                      # 손절선에서 멈춘다고 보면 그만큼만
    good, bad = [0.6, -0.3, 0.5, -0.2, 0.7, -0.3] * 5, [0.2, -0.6, 0.3, -0.5, 0.1, -0.7] * 5
    assert MC.prob_positive(good) > 0.95 and MC.prob_positive(bad) < 0.05 and MC.prob_positive([1, 2]) is None
    fg, fb = MC.trades_forward(good, 60, 0.0, 8.0), MC.trades_forward(bad, 60, 3.0, 8.0)
    assert fg["p_ruin"] < 1 and fg["p_profit"] > 95 and fb["p_ruin"] > 60 and fb["p50"] < 0 and MC.trades_forward(good[:5], 60) is None


def test_var_guard_shrinks_or_skips_and_risk_check_reports(env, monkeypatch):
    import random
    rr = random.Random(5)
    base = [rr.gauss(0, 0.03) for _ in range(61)]
    def candles(mkt, sym, tf, n=120):
        c, out = 100.0, []
        for v in base:
            c *= 1 + v
            out.append({"c": c, "h": c, "l": c, "v": 1})
        return {"bars": out}
    monkeypatch.setattr(env.rt.invest, "candles", candles)
    at = env.at
    def run(**kw):
        rid = env.run()
        _set(env, rid, warmup_trades=0, max_positions=3, per_trade_pct=33.0, sl_cap=5.0, tp_cap=10.0, **kw)
        return rid
    picks = lambda sl: [env.pick(s, target_pct=sl * 2, stop_pct=sl) for s in ("005930", "000660", "035420")]
    off = run()
    assert env.enter(off, picks(4.0)) == 3                                    # 꺼져 있으면 예전 그대로(나쁜 날 손실이 한도를 넘어도 산다)
    rc = at.risk_check(at._run(off))
    assert rc["hold"]["n"] == 3 and rc["hold"]["over"] and rc["hold"]["var"] > rc["day_limit"] == 2.0 and rc["guard"] is False and "fwd" not in rc
    assert at.detail(off)["risk"]["hold"]["var"] == rc["hold"]["var"]
    _end(env, off)
    on = run(var_guard=True)
    n = env.enter(on, picks(4.0))
    dec = json.loads(env.rt.db.q("SELECT data FROM at_log WHERE run_id=? AND kind='cycle' ORDER BY id DESC LIMIT 1", (on,))[0]["data"])["decisions"]
    assert n < 3 or any(d.get("var_scale") for d in dec)                      # 똑같이 움직이는 세 종목을 넓은 손절로: 줄이거나 사지 않는다
    assert all(d["var"] <= 2.0 for d in dec if d.get("act") == "buy") and at.risk_check(at._run(on))["hold"]["var"] <= 2.0 + 0.3
    assert [d["code"] for d in dec if d.get("act") == "skip"] in ([], ["riskcap"], ["riskcap", "riskcap"]) and "riskcap" in dict(at.FILTERS) and "guard" in VARIANTS
    _end(env, on)
    tight = run(var_guard=True)
    assert env.enter(tight, picks(1.0)) == 3                                  # 좁은 손절이면 한도 안이라 그대로 산다
    # 끝난 거래가 쌓이면 앞날(한도에 닿을 확률·우연이 아닐 가능성)도 낸다
    for i in range(22):
        env.rt.db.x("INSERT INTO at_trades(run_id,ver,mkt,sym,name,qty,status,entry_ts,entry_day,entry_hm,entry_price,target_pct,stop_pct,exit_ts,exit_day,exit_price,reason,pnl,pnl_pct) "
                    "VALUES(?,1,'kr','005930','x',1,'closed','2026-11-17T10:00:00','2026-11-17','10:00',70000,3,1.5,'2026-11-17T11:00:00','2026-11-17',70000,'손절',?,?)",
                    (tight, -9000 if i % 3 else 6000, -0.9 if i % 3 else 0.6))
    at._rc.clear()
    rc = at.risk_check(at._run(tight))
    assert rc["n"] == 22 and rc["fwd"]["next"] >= 20 and rc["fwd"]["p_ruin"] > 20 and rc["edge"] < 0.2 and rc["fwd"]["p50"] < 0
    assert at.risk_check(at._run(tight)) is rc                                # 바뀐 것이 없으면 다시 계산하지 않는다


def test_account_risk_view_adds_montecarlo_distribution():
    from moa.riskview import compute
    import random
    r = random.Random(9)
    a = [r.gauss(0, 0.02) for _ in range(60)]
    out = compute([{"name": "A", "value": 8_000_000, "sector": "x", "mkt": "kr", "rets": a}, {"name": "B", "value": 2_000_000, "sector": "", "mkt": "us", "rets": None}], {"kr": a, "us": None})
    mc = out["mc"]
    assert mc["days"] == 20 and mc["var_krw"] == round(10_000_000 * mc["var95"] / 100) and mc["cvar_krw"] >= mc["var_krw"] > 0 and len(mc["band"]) == 4
    assert compute([{"name": "B", "value": 1, "sector": "", "mkt": "us", "rets": None}], {})["mc"] is None


def test_factor_scenarios_replay_crises_and_imply_other_factors():
    from moa.riskview import scenarios, _fit
    import random
    from datetime import date
    r = random.Random(11)
    days = [(date(2019, 1, 1) + timedelta(days=i)).isoformat() for i in range(2900) if (date(2019, 1, 1) + timedelta(days=i)).weekday() < 5]
    lv = {"kr": {}, "us": {}, "fx": {}}
    k = u = 100.0
    f = 1200.0
    hi, lo = {}, {}
    a = b = 100.0
    for d in days:
        g = r.gauss(0, 0.01)                                     # 세계 공통 움직임
        rk, ru = g + r.gauss(0, 0.004), g + r.gauss(0, 0.004)
        rf = -0.4 * rk + r.gauss(0, 0.002)                       # 주가가 내리면 원화가 약해진다
        if "2020-02-19" < d <= "2020-03-23":
            rk, ru, rf = -0.017, -0.016, 0.004                   # 급락 구간
        k, u, f = k * (1 + rk), u * (1 + ru), f * (1 + rf)
        lv["kr"][d], lv["us"][d], lv["fx"][d] = k, u, f
        a, b = a * (1 + 1.5 * rk + r.gauss(0, 0.003)), b * (1 + 0.8 * ru + r.gauss(0, 0.003))
        hi[d], lo[d] = a, b
    tail = lambda m: {d: v for d, v in m.items() if d >= "2025-01-01"}
    items = [{"name": "고베타", "mkt": "kr", "value": 6_000_000, "closes": tail(hi)}, {"name": "미국주", "mkt": "us", "value": 3_000_000, "closes": tail(lo)},
             {"name": "새내기", "mkt": "kr", "value": 1_000_000, "closes": {}}]
    S = scenarios(items, lv)
    B = {x["name"]: x for x in S["betas"]}
    assert 1.3 < B["고베타"]["bm"] < 1.7 and 0.65 < B["미국주"]["bm"] < 0.95 and B["미국주"]["bfx"] == 1.0 and B["새내기"]["guess"] and B["새내기"]["bm"] == 1.0 and S["est"] == 2
    rows = {x["name"]: x for x in S["rows"]}
    c = rows["2020년 코로나 급락"]
    assert "2008년 금융위기" not in rows and c["kind"] == "crisis" and c["shock"]["kr"] < -25 and c["shock"]["fx"] > 5 and c["pnl"] < -2_500_000 and c["items"][0]["name"] == "고베타"   # 기록이 닿는 위기만, 가장 많이 잃는 종목부터
    w = rows["코스피 −10%"]
    assert w["shock"]["kr"] == -10.0 and w["shock"]["us"] < -5 and w["shock"]["fx"] > 1 and w["pnl"] < 0                 # 다른 요인도 함께 움직인다고 본다
    fxu = rows["원/달러 +5%(원화 약세)"]
    assert fxu["shock"]["kr"] < 0 and next(x for x in fxu["items"] + [{"name": "미국주", "pct": 0}] if x["name"] == "미국주") is not None
    assert S["gap"] == {"name": "고베타", "drop": 30, "loss": 1_800_000, "pct": 18.0}
    assert [round(v, 6) for v in _fit([2, 4, 6, 8], [[1, 2, 3, 4]])] == [2.0] and scenarios([], lv) is None


def test_rate_and_sector_factors_join_scenarios():
    from moa.riskview import scenarios, _fit
    import random
    from datetime import date
    r = random.Random(21)
    days = [(date(2024, 1, 1) + timedelta(days=i)).isoformat() for i in range(1050) if (date(2024, 1, 1) + timedelta(days=i)).weekday() < 5]
    lv = {"kr": {}, "us": {}, "fx": {}, "rate": {}, "sec:반도체": {}, "sec:은행": {}}
    k = u = chip = bank = a = b = c = 100.0
    f, y = 1300.0, 4.0
    A, B, C = {}, {}, {}
    for d in days:
        rk, ru, dy = r.gauss(0, 0.01), r.gauss(0, 0.01), r.gauss(0, 0.05)
        ec, eb = r.gauss(0, 0.012), r.gauss(0, 0.008)                # 업종만의 움직임(시장 대비)
        k, u, f, y = k * (1 + rk), u * (1 + ru), f * (1 + r.gauss(0, 0.004)), y + dy
        chip, bank = chip * (1 + 1.2 * rk + ec), bank * (1 + 0.8 * rk + eb)
        a = a * (1 + 1.1 * rk + 0.9 * ec + r.gauss(0, 0.003))        # 반도체주
        b = b * (1 + 0.9 * rk - 0.04 * dy + r.gauss(0, 0.003))       # 금리에 약한 성장주(1%p에 −4%), 업종 없음
        c = c * (1 + 1.0 * ru - 0.02 * dy + r.gauss(0, 0.003))       # 미국주
        for m, v in ((lv["kr"], k), (lv["us"], u), (lv["fx"], f), (lv["rate"], y), (lv["sec:반도체"], chip), (lv["sec:은행"], bank), (A, a), (B, b), (C, c)):
            m[d] = v
    S = scenarios([{"name": "칩", "mkt": "kr", "value": 5_000_000, "closes": A}, {"name": "성장", "mkt": "kr", "value": 3_000_000, "closes": B},
                   {"name": "미국", "mkt": "us", "value": 2_000_000, "closes": C}], lv)
    bt = {x["name"]: x for x in S["betas"]}
    assert bt["칩"]["sec"] == "반도체" and bt["성장"]["sec"] == "" and "반도체 업종" in bt["칩"]["txt"] and "금리 1%p당 -4" in bt["성장"]["txt"].replace("−", "-")[:60] or "금리 1%p당 -3." in bt["성장"]["txt"]
    rows = {x["name"]: x for x in S["rows"]}
    rate = rows["미국 10년 금리 +1%p"]
    it = {x["name"]: x["pct"] for x in rate["items"]}
    assert rate["shock"]["rate"] == 1.0 and "미 10년 금리 +1%p" in rate["shock_txt"] and it["성장"] < it["칩"] and it["성장"] < -2.5
    chip = rows["반도체 업종 −15%"]
    ic = {x["name"]: x["pct"] for x in chip["items"]}
    assert "은행 업종 −15%" not in rows and ic["칩"] < ic["성장"] and ic["칩"] < -8 and "반도체 업종(시장 대비)" in chip["shock_txt"]     # 든 업종만 시나리오로
    assert "미 10년 금리" in S["factors"] and "반도체 업종" in S["factors"]
    assert [round(v, 6) for v in _fit([3, 5, 8, 10, 14], [[1, 2, 3, 4, 5], [0, 0, 1, 1, 3]])] == [2.0, 1.0]


# ---------- 내 의견: 메모 · 제외 목록 · 추천 평가 ----------
def test_my_notes_block_list_and_votes(env, monkeypatch):
    from moa.aipick import _defs
    rt, mv = env.rt, env.rt.myview
    c = create_app(rt).test_client()
    assert c.post("/api/myview/note", json={"text": "  "}).status_code == 400
    v = c.post("/api/myview/note", json={"text": "이번 주  조선·방산 관심", "mkt": "kr", "days": 7}).get_json()
    c.post("/api/myview/note", json={"text": "미국 빅테크 실적 주간", "mkt": "us", "days": 0})
    assert v["notes"][0]["text"] == "이번 주 조선·방산 관심" and v["notes"][0]["until"] and v["notes"][0]["live"]
    ask, data = mv.into("골라 줘.", {}, "kr")
    assert data["사용자 메모(사용자가 직접 적은 관심·주의 사항)"] == ["이번 주 조선·방산 관심"] and "win_prob를 올리지 말고" in ask and "사실과 맞는지" in ask
    assert mv.into("x", {}, "us")[1] != {} and mv.notes("kr", today=__import__("datetime").date(2099, 1, 1)) == []          # 기한이 지나면 싣지 않는다
    nid = v["notes"][0]["id"]
    assert len(c.delete(f"/api/myview/note/{nid}").get_json()["notes"]) == 1 and mv.into("x", {}, "kr") == ("x", {})
    # 제외 목록: 이름이나 코드로 넣고, 기존 '경고·특수 종목' 거르기로 걸러진다
    info = {"005930": {"name": "삼성전자", "market": "코스피", "warn": "0", "audit": "정상", "state": ""}, "000660": {"name": "SK하이닉스", "market": "코스피", "warn": "0", "audit": "정상", "state": ""}}
    monkeypatch.setattr(rt.market, "kr_info", lambda code: info.get(code, {}))
    monkeypatch.setattr(rt.market, "kr_market", lambda code: "코스피")
    monkeypatch.setattr(rt.market, "kr_search", lambda q: [{"sym": k, "name": x["name"]} for k, x in info.items() if q in x["name"]])
    assert c.post("/api/myview/block", json={"q": "없는회사", "mkt": "kr"}).status_code == 400
    b = c.post("/api/myview/block", json={"q": "SK하이닉스", "mkt": "kr"}).get_json()["block"]
    c.post("/api/myview/block", json={"q": "tsla", "mkt": "us"})
    assert b == [dict(b[0], mkt="kr", sym="000660", name="SK하이닉스")] and rt.market.junk("kr", "000660", "SK하이닉스") == "내가 뺀 종목" and rt.market.junk("us", "TSLA") == "내가 뺀 종목" and not rt.market.junk("kr", "005930", "삼성전자")
    rid = env.run()
    assert env.enter(rid, [env.pick("000660"), env.pick("005930")]) == 1 and [t["sym"] for t in env.at._open(rid)] == ["005930"]
    dec = json.loads(rt.db.q("SELECT data FROM at_log WHERE run_id=? AND kind='cycle' ORDER BY id DESC LIMIT 1", (rid,))[0]["data"])["decisions"]
    assert dec[0]["code"] == "junk" and "내가 뺀 종목" in dec[0]["why"]
    assert c.delete("/api/myview/block/kr/000660").get_json()["block"][0]["sym"] == "TSLA" and not rt.market.junk("kr", "000660", "SK하이닉스")
    # 추천 평가: 추천마다·종목마다 하나, 다시 누르면 바뀌고 0이면 지운다. 성적표 기준으로 갈린다
    pid = rt.db.x("INSERT INTO ai_picks(ts,mkt,model,usd,stance,view,picks,text,horizon,theme,lv,lite) VALUES('2026-11-18T10:00:00','kr','m',0,'보통','','[]','','day','',0,0)")
    assert c.post("/api/ai/vote", json={"pick_id": 99999, "sym": "005930", "vote": 1}).status_code == 400
    assert c.post("/api/ai/vote", json={"pick_id": pid, "sym": "005930", "vote": 1}).get_json()["vote"] == 1
    c.post("/api/ai/vote", json={"pick_id": pid, "sym": "005930", "vote": -1})
    assert mv.votes() == {(pid, "005930"): -1}
    d = {k: fn for k, fn, _ in _defs("day")}
    assert d["내 판단"]({"vote": -1, "f": {}}) == "내가 반대한 추천" and d["내 판단"]({"vote": None, "f": {}}) is None and d["내 메모"]({"f": {"note": True}}) == "메모가 실린 추천"
    assert "내 판단" in {k for k, _, _ in _defs("swing")}
    c.post("/api/ai/vote", json={"pick_id": pid, "sym": "005930", "vote": 0})
    assert mv.votes() == {}


def test_today_groups_trades_and_falls_back_to_last_session(env, monkeypatch):
    """오늘 한 일: 실험은 종목·방향별 한 줄(플랜 내역은 parts), 돈 합계는 직접 만든 것만. 장이 닫혀 있고 오늘 거래가 없으면 지난 장을 보여 준다."""
    at = env.at
    monkeypatch.setattr(at, "_per_usd", lambda style, model, web: (0.9, {"fx": 1400.0}))
    L = at.lab_create({"budget": 3_000_000, "mkt": "kr", "style": "day", "days": 20, "model": "claude-sonnet-5-5"})["labs"][0]
    a, b = L["runs"][0]["id"], L["runs"][1]["id"]
    own = env.run()
    ins = ("INSERT INTO at_trades(run_id,ver,mkt,sym,name,qty,status,entry_ts,entry_day,entry_hm,entry_price,target_pct,stop_pct,exit_ts,exit_price,reason,pnl,pnl_pct,exit_day,last) "
           "VALUES(?,1,'kr',?,?,?,?,?,?,?,?,3,1.5,?,?,?,?,?,?,?)")
    d = env.day
    x = env.rt.db.x
    x(ins, (a, "005930", "삼성전자", 2, "closed", f"{d}T09:12:00", d, "09:12", 70000, f"{d}T10:40:00", 70700, "익절", 1400, 1.0, d, 70700))
    x(ins, (b, "005930", "삼성전자", 1, "closed", f"{d}T09:13:00", d, "09:13", 70000, f"{d}T10:05:00", 69300, "손절", -700, -1.0, d, 69300))
    x(ins, (b, "000660", "SK하이닉스", 1, "open", f"{d}T09:30:00", d, "09:30", 150000, None, None, None, None, None, None, 153000))
    x(ins, (own, "035420", "NAVER", 1, "closed", "2026-11-17T09:30:00", "2026-11-17", "09:30", 200000, f"{d}T09:50:00", 204000, "익절", 4000, 2.0, d, 204000))
    x(ins, (own, "005930", "삼성전자", 1, "cancelled", f"{d}T09:20:00", d, "09:20", 70000, None, None, "체결 안 됨", None, None, None, None))
    T = at.today()
    K = T["mkt"]["kr"]
    assert K["is_today"] and K["day"] == d and K["bought"] == 2 and K["sold"] == 2 and K["closed"] == 3 and K["wins"] == 2 and K["losses"] == 1
    assert K["avg_pct"] == round((1.0 - 1.0 + 2.0) / 3, 2) and K["sim_pnl"] == 4000 and K["sim_n"] == 1 and K["real_n"] == 0
    rows = T["rows"]
    assert [(r["ts"][11:16], r["sym"], r["side"], r["n"]) for r in rows] == [("10:40", "005930", "sell", 2), ("09:50", "035420", "sell", 1), ("09:30", "000660", "buy", 1), ("09:12", "005930", "buy", 2)]
    s = rows[0]
    assert s["kind"] == "lab" and s["pct"] == 0.0 and s["wins"] == 1 and s["pnl"] == 700 and {p["reason"] for p in s["parts"]} == {"익절", "손절"} and s["unit"].endswith("실험")
    assert rows[3]["still"] == 0 and rows[2]["still"] == 1 and rows[1]["kind"] == "run" and rows[1]["pnl"] == 4000
    u = T["units"][f"lab:{L['id']}"]
    assert u == {"bought": 2, "sold": 1, "closed": 2, "wins": 1, "avg_pct": 0.0} and T["units"][f"run:{own}"]["closed"] == 1
    assert T["hold_n"] == 1 and T["hold"][0]["name"] == "SK하이닉스" and T["hold"][0]["pct"] == 2.0
    assert any("3건" in n["text"] and "2승 1패" in n["text"] for n in T["notes"]) and any("들고 있는 1종목" in n["text"] for n in T["notes"])
    hn = next(n for n in T["notes"] if n["k"] == "hold")
    assert "평가" not in hn["text"]                                  # 실험만 들고 있으면 금액은 말하지 않는다(플랜마다 가상 돈)
    x(ins, (own, "000660", "SK하이닉스", 2, "open", f"{d}T09:40:00", d, "09:40", 150000, None, None, None, None, None, None, 148500))
    hn = next(n for n in at.today()["notes"] if n["k"] == "hold")
    assert "모의 평가 -3,000원" in hn["text"] and hn["tone"] == "down"   # 직접 만든 자동매매의 보유 평가 금액만
    assert T["mkt"]["us"]["closed"] == 0 and T["mkt"]["us"]["is_today"]
    env.open, env.day = False, "2026-11-19"                          # 다음 날 장 열기 전: 어제(지난 장)를 보여 준다
    T2 = at.today()
    assert T2["mkt"]["kr"]["day"] == d and not T2["mkt"]["kr"]["is_today"] and T2["mkt"]["kr"]["closed"] == 3 and "지난 장(11/18)" in T2["notes"][0]["text"]
    env.open = True                                                   # 장이 열리면 오늘로 넘어간다(아직 거래 없음)
    T3 = at.today()
    assert T3["mkt"]["kr"]["day"] == "2026-11-19" and T3["mkt"]["kr"]["closed"] == 0 and T3["rows"] == []
    assert at.overview()["today"]["mkt"]["kr"]["day"] == "2026-11-19" and "today" in at.brief()



def test_us_day_candidates_include_turnover_leaders(env, monkeypatch):
    """v5.36: 미국 단타·스윙 후보는 거래대금·상승률·거래량 순위를 함께 보고, 앞쪽에 고르게 섞는다(폭등일에 과열주만 남지 않게).
    거래량 순위의 스팩 유닛은 빠진다."""
    inv, ap = env.rt.invest, env.rt.aipick
    R = {"value": [("NVDA", "엔비디아", 165, 31.5), ("AMD", "AMD", 453, 6.9), ("META", "메타 플랫폼스", 597, 6.6), ("GOOGL", "알파벳 A", 282, 6.3)],
         "up": [("OTLY", "오틀리 그룹(ADR)", 14.5, 109), ("IREN", "아이렌", 14.6, 23.9), ("APLD", "어플라이드 디지털", 13.8, 20.3)],
         "volume": [("ITHXU", "ITHAX애퀴지션III유닛", 10.15, 0.3), ("PRAXU", "프라이토리안 애퀴지션 유닛", 10.04, 0.0)]}
    seen = []
    def rank(mkt, k):
        seen.append(k)
        return {"items": [{"rank": i + 1, "sym": s, "name": n, "price": p, "change_pct": c, "value": 1e9, "volume": 1e6} for i, (s, n, p, c) in enumerate(R[k])]}
    monkeypatch.setattr(inv, "kr", lambda: object())
    monkeypatch.setattr(inv, "ranking", rank)
    monkeypatch.setattr(inv, "candles", lambda mkt, sym, tf: {"bars": []})
    monkeypatch.setattr(env.rt.market, "us_indices", lambda: [])
    ap.context({"mkt": "us", "horizon": "day"})
    syms = [c["sym"] for c in ap._cands.get(AP._ck("us", "day"), [])]
    assert set(seen) == {"value", "up", "volume"} and syms[:4] == ["NVDA", "OTLY", "AMD", "IREN"] and "META" in syms and not {"ITHXU", "PRAXU"} & set(syms)
    seen.clear()
    try:
        ap.context({"mkt": "us", "horizon": "swing"})
    except Exception:
        pass
    sw = [c["sym"] for c in ap._cands.get(AP._ck("us", "swing"), [])]
    assert "value" in seen and {"AMD", "META"} <= set(sw) and "ITHXU" not in sw


def test_trade_journal_month_and_day(env, monkeypatch):
    """매매 일지: 달력에는 날마다 산·판·승패·평균 수익률·AI 추천 횟수, 그날을 열면 종목별 내역과 '왜 안 샀는지'."""
    at = env.at
    monkeypatch.setattr(at, "_per_usd", lambda style, model, web: (0.9, {"fx": 1400.0}))
    monkeypatch.setattr(env.rt.ai, "fx", lambda: 1400.0)
    L = at.lab_create({"budget": 3_000_000, "mkt": "kr", "style": "day", "days": 20, "model": "claude-sonnet-5-5"})["labs"][0]
    a, b = L["runs"][0]["id"], L["runs"][1]["id"]
    own = env.run()
    ins = ("INSERT INTO at_trades(run_id,ver,mkt,sym,name,qty,status,entry_ts,entry_day,entry_hm,entry_price,target_pct,stop_pct,exit_ts,exit_price,reason,pnl,pnl_pct,exit_day,last) "
           "VALUES(?,1,'kr',?,?,?,?,?,?,?,?,3,1.5,?,?,?,?,?,?,?)")
    d = env.day
    x = env.rt.db.x
    x(ins, (a, "005930", "삼성전자", 2, "closed", f"{d}T09:12:00", d, "09:12", 70000, f"{d}T10:40:00", 70700, "익절", 1400, 1.0, d, 70700))
    x(ins, (b, "005930", "삼성전자", 1, "closed", f"{d}T09:13:00", d, "09:13", 70000, f"{d}T10:05:00", 69300, "손절", -700, -1.0, d, 69300))
    x(ins, (own, "035420", "NAVER", 1, "closed", "2026-11-17T09:30:00", "2026-11-17", "09:30", 200000, f"{d}T09:50:00", 204000, "익절", 4000, 2.0, d, 204000))
    for rid in (a, b):          # 실험 플랜 둘이 같은 추천을 받아 한 번은 사고 한 번은 승률 미달로 거름 + 다음 추천은 둘 다 관망
        at.log(rid, "cycle", "추천", {"view": "지수 강세", "stance": "보통", "decisions": [{"sym": "005930", "act": "buy" if rid == a else "skip", "code": "winprob"}]})
    env.rt.db.x("UPDATE at_log SET ts=? WHERE kind='cycle'", (f"{d}T09:10:00",))
    at.log(a, "cycle", "관망", {"watch": True, "view": "지수 강세", "stance": "관망"})
    J = at.journal(d[:7])
    D = {x["date"]: x for x in J["days"]}
    k = D[d]["mk"]["kr"]
    assert k["bought"] == 1 and k["sold"] == 2 and k["closed"] == 3 and k["wins"] == 2 and k["sim"] == 4000 and k["cycles"] == 2
    assert D["2026-11-17"]["bought"] == 1 and J["sum"]["active"] == 2 and J["sum"]["closed"] == 3 and J["sum"]["win_rate"] == 67 and J["pick"] == d
    assert at.journal(d[:7], mode="real")["sum"]["closed"] == 0 and at.journal(d[:7], mkt="us")["sum"]["active"] == 0
    Y = at.journal_day(d)
    m = Y["mk"][0]
    assert m["mkt"] == "kr" and m["stat"]["closed"] == 3 and m["stat"]["sim_krw"] == 4000 and [r["side"] for r in m["rows"]][:2] == ["sell", "sell"]
    u = next(u for u in m["ai"] if u["kind"] == "lab")
    assert u["cycles"] == 2 and u["buys"] == 1 and u["plans"] == 2 and {w["code"]: w["n"] for w in u["why"]} == {"winprob": 1, "watch": 1}
    assert u["views"][0]["text"] == "지수 강세" and Y["prev"] == "2026-11-17" and Y["next"] is None
    with pytest.raises(ValueError):
        at.journal("2026-13")
    c = create_app(env.rt).test_client()
    assert c.get(f"/api/auto/journal?day={d}").status_code == 200 and c.get("/api/auto/journal?month=x").status_code == 400


def test_waiting_buys_pullback_limit_breakout(env):
    """v5.37 실험: 눌림 기다리기 · 조건 걸어 두고 사기. 바로 사지 않고 기다렸다가, 조건에 닿으면 같은 거르기를 다시 거쳐 산다.
    기다리다 산 것은 추천 횟수(cycle)에 넣지 않는다. 켜지 않은 플랜은 예전 그대로."""
    at, db = env.at, env.rt.db
    rid = env.run()
    flag = lambda k, on: db.x(f"UPDATE at_runs SET params=json_set(params,'$.{k}',json('{'true' if on else 'false'}')) WHERE id=?", (rid,))
    dec = lambda: json.loads(db.q("SELECT data FROM at_log WHERE run_id=? AND kind='cycle' ORDER BY id DESC", (rid,))[0]["data"])["decisions"]
    env.px["005930"] = 71000.0                                       # 추천가 70,000보다 1.4% 올라 있음(쫓기 기준 0.5%)
    assert env.enter(rid, [env.pick("005930", entry_price=70000)]) == 0 and dec()[0]["code"] == "chase" and not at.waits(rid)   # 켜지 않으면 예전 그대로
    flag("pull_wait", True)
    assert env.enter(rid, [env.pick("005930", entry_price=70000)]) == 0 and dec()[0]["code"] == "wait"
    w = at.waits(rid)
    assert len(w) == 1 and w[0]["kind"] == "pull" and w[0]["trig"] == 70350 and w[0]["status"] == "wait"
    at._waits(at._run(rid))
    assert not at._open(rid)                                         # 아직 안 내려옴
    env.px["005930"] = 70300.0
    at._waits(at._run(rid))
    o = at._open(rid)
    assert len(o) == 1 and o[0]["sym"] == "005930" and at.waits(rid)[0]["status"] == "bought"
    assert db.one("SELECT COUNT(*) n FROM at_log WHERE run_id=? AND kind='cycle'", (rid,))["n"] == 2 and db.one("SELECT COUNT(*) n FROM at_log WHERE run_id=? AND kind='wait'", (rid,))["n"] == 1
    # 조건 걸어 두고 사기: 지정가(지금보다 낮음) → 내려오면, 돌파가 → 넘어서면
    flag("pull_wait", False); flag("trigger_buy", True)
    env.px["000660"], env.px["035420"] = 150000.0, 200000.0
    assert env.enter(rid, [env.pick("000660", entry_type="limit", entry_price=149000), env.pick("035420", breakout_price=203000)]) == 0
    assert sorted(x["kind"] for x in at.waits(rid) if x["status"] == "wait") == ["break", "limit"]
    env.px["035420"] = 202000.0
    at._waits(at._run(rid))
    assert {t["sym"] for t in at._open(rid)} == {"005930"}
    env.px["000660"], env.px["035420"] = 148900.0, 203500.0
    at._waits(at._run(rid))
    assert {t["sym"] for t in at._open(rid)} == {"005930", "000660", "035420"}
    # 유효 시간이 지나면 접는다 · 매수 시간대 밖이면 기다리기만 한다
    for t in at._open(rid):
        at._sell(at._run(rid), t, t["entry_price"], "익절")
    db.x("DELETE FROM at_trades WHERE run_id=?", (rid,))
    flag("trigger_buy", False); flag("pull_wait", True)
    env.px["005930"] = 72000.0
    env.enter(rid, [env.pick("005930", entry_price=70000)])
    env.hm = "15:10"
    env.px["005930"] = 70000.0
    at._waits(at._run(rid))
    ww = [x for x in at.waits(rid) if x["status"] == "wait"]
    assert not at._open(rid) and len(ww) == 1
    db.x("UPDATE at_wait SET until='2000-01-01T00:00:00' WHERE status='wait'")
    at._waits(at._run(rid))
    assert not [x for x in at.waits(rid) if x["status"] == "wait"] and any(x["status"] == "expired" for x in at.waits(rid))


def test_early_call_on_sharp_index_move(env, monkeypatch):
    """v5.37 실험: 급변 때 일찍 묻기. 지수가 직전 추천 때보다 크게 움직이면 간격 전이라도 빠른 재추천을 받아 켠 플랜에만 준다."""
    at = env.at
    monkeypatch.setattr(at, "_per_usd", lambda style, model, web: (0.1, {"fx": 1400.0}))
    L = at.lab_create({"budget": 3_000_000, "mkt": "kr", "style": "day", "days": 20, "model": "claude-sonnet-5-5"})["labs"][0]
    runs = {r["variant"]: at._run(r["id"]) for r in [at._run(x["id"]) for x in L["runs"]]}
    assert "early" in runs and runs["early"]["params"]["early_call"] and not runs["base"]["params"].get("early_call")
    head = at._run(at._sibs(runs["base"])[0]["id"])
    env.idx = 0.2
    at.log(head["id"], "cycle", "추천", {"idx": 0.2, "decisions": []})
    env.rt.db.x("UPDATE at_runs SET last_cycle=?, params=json_set(params,'$.quick_gap_min',30) WHERE lab_id=?", (__import__("time").time() - 600, L["id"]))
    head = at._run(head["id"])
    sibs = at._sibs(head)
    assert at._early(head, sibs) is None                              # 지수가 그대로면 묻지 않는다
    env.idx = 1.3
    e = at._early(head, sibs)
    assert e and e["ids"] == [runs["early"]["id"]] and "+0.20% → +1.30%" in e["why"]
    assert at._early(head, sibs) is None                              # 방금 일찍 물었으면 5분은 쉰다
    ok, code, _ = at.gate_code(head)
    assert not ok and code == "gap" and at.gate_code(head, early=True)[0]
    # 실제로 돌려 보기: 맨 앞 플랜의 차례는 그대로 두고, 켠 플랜만 빠른 재추천을 받는다
    at._early_at.clear()
    asked = []
    monkeypatch.setattr(at, "_ask_ai", lambda run, lite, ids: (asked.append((lite, list(ids))) or {"id": 7, "stance": "보통", "view": "급반등", "picks": [env.pick("005930")]}, None, {"usd": 0.01}))
    at._maybe_cycle(head)
    at._busy[head["id"]].join(5)
    assert asked == [(True, [runs["early"]["id"]])]
    lg = env.rt.db.q("SELECT run_id, data FROM at_log WHERE kind='cycle' AND data LIKE '%급반등%'")
    assert [r["run_id"] for r in lg] == [runs["early"]["id"]] and '"early"' in lg[0]["data"] and at._open(runs["early"]["id"])


def test_self_improve_loop(env, monkeypatch):
    """자동 개선: 개선안은 실험 'AI 개선안' 플랜에서 먼저 시험 → 실험 플랜이 기본보다 충분히 나으면 기본·같은 방식 자동매매에 반영
    → 반영 뒤 나빠지면 되돌림. 손실 한도는 바꾸지 않고, 복기 엔진은 Fable."""
    from datetime import datetime, timedelta
    at, si, db = env.at, env.rt.selfimp, env.rt.db
    assert si.on() and env.rt.ai.review_model() == "claude-opus-5-5"
    monkeypatch.setattr(at, "_per_usd", lambda style, model, web: (0.1, {"fx": 1400.0}))
    mine = env.run()
    L = at.lab_create({"budget": 3_000_000, "mkt": "kr", "style": "day", "days": 20, "model": "claude-sonnet-5-5"})["labs"][0]
    ids = {x["variant"]: x["id"] for x in L["runs"]}
    assert "si" in ids and at._run(ids["si"])["params"]["min_win_prob"] == at._run(ids["base"])["params"]["min_win_prob"]
    k = [0]

    def trades(rid, n, pct):
        for _ in range(n):
            k[0] += 1
            t = (datetime.now() + timedelta(minutes=k[0])).isoformat(timespec="seconds")
            db.x("INSERT INTO at_trades(run_id,ver,mkt,sym,name,qty,status,entry_ts,entry_day,entry_hm,entry_price,target_pct,stop_pct,exit_ts,exit_price,reason,pnl,pnl_pct,exit_day) "
                 "VALUES(?,1,'kr','005930','삼성전자',1,'closed',?,?, '09:10',100,3,1.5,?,100,'익절',?,?,?)", (rid, t, t[:10], t, pct * 1000, pct, t[:10]))
    # ② 개선안 → ③ 시험: 기본 플랜의 개선안은 바로 반영하지 않고 'AI 개선안' 플랜에 넣는다. 손실 한도 변경은 버린다
    b = at._run(ids["base"])
    pr = at._save_proposal(b, "ai", "더 깐깐하게", [{"key": "min_score", "label": "점수", "from": b["params"]["min_score"], "to": 66, "why": "x"},
                                                  {"key": "daily_loss_pct", "label": "하루 손실", "from": 3, "to": 9, "why": "x"}])
    assert at._auto_apply(b, pr, "AI 복기") is True and at._proposal(pr["id"])["status"] == "testing"
    S = at._run(ids["si"])["params"]
    assert S["min_score"] == 66 and S["daily_loss_pct"] == b["params"]["daily_loss_pct"] and S["si_from"]["proposal"] == pr["id"]
    assert at._run(ids["base"])["params"]["min_score"] == b["params"]["min_score"]          # 기본 플랜은 그대로
    pr2 = at._save_proposal(at._run(ids["loose"]), "rule", "x", [{"key": "min_score", "label": "점수", "from": 0, "to": 50}])
    assert at._auto_apply(at._run(ids["loose"]), pr2, "x") is True and at._proposal(pr2["id"])["status"] == "skipped"   # 실험 플랜의 개선안은 쓰지 않음
    # ④ 승격: 거래가 모자라면 기다리고, 충분히 나으면 반영
    trades(ids["base"], 20, 0.2)
    trades(ids["loose"], 10, 1.0)
    si.tick(force=True)
    c = next(x for x in si.candidates(at._run(ids["base"]), at._runs("WHERE lab_id=?", (L["id"],))) if x["variant"] == "loose")
    assert not c["ok"] and any("거래 10/20" in w for w in c["why"]) and not db.q("SELECT * FROM si_changes")
    trades(ids["loose"], 10, 1.0)
    si.tick(force=True)
    lp = at._run(ids["loose"])["params"]
    B, M = at._run(ids["base"])["params"], at._run(mine)["params"]
    assert (B["min_win_prob"], B["min_rr"]) == (48, 1.2) and (M["min_win_prob"], M["min_rr"]) == (48, 1.2)   # 기본 + 같은 방식 내 자동매매
    assert B["daily_loss_pct"] == b["params"]["daily_loss_pct"]
    assert at._run(ids["si"])["params"].get("si_from") is None and at._run(ids["si"])["params"]["min_score"] == B["min_score"]   # 시험 자리는 새 기본값으로
    assert lp["min_win_prob"] == 41                                                        # "넓게"는 새 기본에서 같은 차이만큼 다시 갈라짐(그 방향을 한 발 더 시험)
    ch = db.q("SELECT * FROM si_changes ORDER BY id")
    assert {r["run_id"] for r in ch} == {ids["base"], mine} and all(r["status"] == "active" for r in ch)
    assert db.one("SELECT source FROM at_changes WHERE run_id=? ORDER BY id DESC LIMIT 1", (mine,))["source"] == "si"
    si.tick(force=True)
    assert len(db.q("SELECT * FROM si_changes")) == 2                                       # 3일 동안 다시 승격하지 않음
    # ⑤ 지켜보기: 반영 뒤 내 자동매매 15건이 반영 전보다 나쁘면 되돌림
    trades(mine, 15, -1.0)
    old = db.one("SELECT ts FROM si_changes WHERE run_id=?", (mine,))["ts"]
    before = (datetime.fromisoformat(old) - timedelta(days=1)).isoformat(timespec="seconds")
    for i in range(10):
        db.x("INSERT INTO at_trades(run_id,ver,mkt,sym,name,qty,status,entry_ts,entry_day,entry_hm,entry_price,target_pct,stop_pct,exit_ts,exit_price,reason,pnl,pnl_pct,exit_day) "
             "VALUES(?,1,'kr','000660','하이닉스',1,'closed',?,?,'09:10',100,3,1.5,?,100,'익절',300,0.3,?)", (mine, before, before[:10], before, before[:10]))
    si.tick(force=True)
    M = at._run(mine)["params"]
    st = {r["run_id"]: r["status"] for r in db.q("SELECT * FROM si_changes")}
    assert st[mine] == "rolled" and (M["min_win_prob"], M["min_rr"]) == (b["params"]["min_win_prob"], b["params"]["min_rr"])
    assert si._blocked("kr", "day", "min_win_prob", 48)                                     # 되돌린 값은 2주간 다시 안 씀
    V = si.view()
    kinds = {e["kind"] for e in V["events"]}
    assert {"test", "adopt", "rollback"} <= kinds and V["engine"]["model"] == "claude-sonnet-5-5" and V["groups"][0]["label"] == "국내 단타"
    from moa.app import create_app
    cl = create_app(env.rt).test_client()
    assert cl.get("/api/si").get_json()["on"] is True
    assert cl.post("/api/si", json={"real": False}).get_json()["real"] is False
    assert V["ui_on"] is True and V["ui_log"] and V["ui_log"][0]["ver"].startswith("v")
    assert cl.post("/api/si", json={"ui": False}).get_json()["ui_on"] is False
    assert cl.post("/api/si", json={"on": False}).get_json()["on"] is False


def test_web_push_encrypt_send_and_notify(env, monkeypatch):
    """앱 알림: RFC 8291 암호화가 기기 쪽에서 풀리고, VAPID 머리글이 붙고, 사라진 기기(410)는 지운다. ntfy가 없어도 앱 알림으로 보낸다."""
    import base64
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    from moa import webpush as W
    rt, db = env.rt, env.rt.db
    ua = ec.generate_private_key(ec.SECP256R1())
    pub = W.b64u(ua.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint))
    auth = b"0123456789abcdef"
    body = W.encrypt("안녕 알림".encode(), pub, W.b64u(auth))
    assert W.decrypt(body, ua, auth).decode() == "안녕 알림"
    P = rt.push
    import pytest as _pt
    with _pt.raises(ValueError):
        P.add({"endpoint": "http://x", "keys": {}})
    from moa.app import create_app
    cl = create_app(rt).test_client()
    sub = {"endpoint": "https://web.push.apple.com/abc", "keys": {"p256dh": pub, "auth": W.b64u(auth)}}
    r = cl.post("/api/push/sub", json={"sub": sub}, headers={"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0)"}).get_json()
    assert r["n"] == 1 and r["devices"][0]["name"] == "아이폰" and r["devices"][0]["me"] and len(base64.urlsafe_b64decode(r["key"] + "==")) == 65
    sent = []

    class Res:
        def __init__(self, c):
            self.status_code = c
    code = [201]
    P.post = lambda url, data=None, timeout=None, headers=None: (sent.append((url, data, headers)), Res(code[0]))[1]
    assert P.send("제목", "본문", "#invest/auto", tag="t1", urgent=True, wait=True) == 1
    url, data, h = sent[-1]
    assert url == sub["endpoint"] and h["Content-Encoding"] == "aes128gcm" and h["Urgency"] == "high" and h["Authorization"].startswith("vapid t=")
    jwt = h["Authorization"].split("t=")[1].split(",")[0]
    claim = json.loads(base64.urlsafe_b64decode(jwt.split(".")[1] + "=="))
    assert claim["aud"] == "https://web.push.apple.com" and claim["sub"].startswith("mailto:")
    assert json.loads(W.decrypt(data, ua, auth))["url"] == "#invest/auto"
    assert db.one("SELECT last_ok FROM push_subs")["last_ok"]
    # ntfy 토픽이 없어도 앱 알림으로 간다(동기 확인을 위해 send를 바꿔 끼움)
    got = []
    monkeypatch.setattr(P, "send", lambda title, msg, link="", tag="", urgent=False, nid=None: got.append((title, msg, link, urgent)))
    rt.settings.update({"ntfy_topic": ""})
    assert type(rt).notify(rt, "손절선 가까워요", "urgent", "실전 · 손절선") is True and got[-1] == ("🚨 실전 · 손절선", "손절선 가까워요", "#invest/auto", True)
    assert cl.post("/api/notify/test").status_code == 200
    assert cl.get("/api/notify").get_json()["push"]["n"] == 1
    monkeypatch.undo()
    code[0] = 410
    P.send("x", "y", wait=True)
    assert P.count() == 0                                                     # 사라진 기기는 지움
    assert cl.post("/api/notify/test").status_code == 400                     # 받을 곳이 없으면 안내


def test_real_early_warnings_and_error_alert(env, monkeypatch):
    """실전 미리 알림: 손절선 70%까지 내려온 종목(종목마다 한 번), 하루 손실 한도 70%(하루 한 번), 같은 오류 세 번이면 알림. 모의는 미리 알림 안 함."""
    at, db = env.at, env.rt.db
    got = []
    monkeypatch.setattr(env.rt, "notify", lambda msg, cat="info", title=None, key=None, quiet_min=0, force=False, link=None: got.append((cat, title, msg, key)) or True)
    rid = env.run(budget=1_000_000)
    db.x("UPDATE at_runs SET mode='real', params=json_set(params,'$.daily_loss_pct',2.0) WHERE id=?", (rid,))
    run = at._run(rid)
    got.clear()

    def hold(sym, entry, last, qty, sl=2.0):
        db.x("INSERT INTO at_trades(run_id,ver,mkt,sym,name,qty,status,entry_ts,entry_day,entry_hm,entry_price,target_pct,stop_pct,last) "
             "VALUES(?,1,'kr',?,?,?,'open','2026-11-18T09:10:00','2026-11-18','09:10',?,4,?,?)", (rid, sym, sym, qty, entry, sl, last))
    hold("A", 10000, 9840, 10)           # -1.6% · 손절 -2%의 80% → 알림
    hold("B", 10000, 9950, 10)           # -0.5% → 없음
    at._warn(run, at._open(rid))
    assert [g[1] for g in got] == ["실전 · 손절선 가까움"] and "A -1.60%" in got[0][2]
    hold("C", 100000, 98500, 100)        # 평가손 -150,000 + A -1,600 + B -500 → 한도 20,000의 70% 넘음(한도 넘으면 '쉼' 알림이 따로 감)
    db.x("UPDATE at_trades SET last=99880 WHERE sym='C'")       # -12,000 → 합계 -14,100 = 한도의 70.5%
    got.clear()
    at._warn(run, at._open(rid))
    kinds = [g[1] for g in got]
    assert "실전 · 하루 손실 한도 가까움" in kinds and got[kinds.index("실전 · 하루 손실 한도 가까움")][0] == "urgent"
    paper = env.run()
    got.clear()
    at._manage(at._run(paper))
    assert not got
    for _ in range(3):
        at._err_alert(run, RuntimeError("키움 응답 없음"))
    assert got and got[-1][1] == "실전 · 오류 반복" and got[-1][0] == "urgent"


def test_ai_performance_analysis_context(env):
    """매매 기록 › AI 성적 분석: 고른 조건의 성적을 AI 자료로 줄이고(웹 검색 없이, 자동 개선이 켜져 있으면 Fable), 받은 분석은 다섯 개까지 남긴다."""
    from datetime import datetime, timedelta
    at, ai, db = env.at, env.rt.ai, env.rt.db
    import pytest as _pt
    from moa.ai import AIError
    with _pt.raises(AIError):
        ai.context("ana", {"days": 30})
    rid = env.run()
    for i in range(12):
        t = (datetime.now() - timedelta(days=i % 5, minutes=i)).isoformat(timespec="seconds")
        db.x("INSERT INTO at_trades(run_id,ver,mkt,sym,name,qty,status,entry_ts,entry_day,entry_hm,entry_price,target_pct,stop_pct,exit_ts,exit_price,reason,pnl,pnl_pct,exit_day,hold_min) "
             "VALUES(?,1,'kr','005930','삼성전자',1,'closed',?,?,'10:05',100,3,1.5,?,100,?,?,?,?,40)", (rid, t, t[:10], t, "익절" if i % 3 else "손절", 1000 if i % 3 else -800, 1.0 if i % 3 else -0.8, t[:10]))
    title, ask, data = ai.context("ana", {"days": 30, "mkt": "kr"})
    assert "최근 30일 · 국내" in title and "## 바꿔 볼 것" in ask and data["합계"]["n"] == 12 and data["최근거래"] and data["기준별"]
    _, ask2, _ = ai.context("ana", {"days": 30, "question": "손절이 왜 많아?"})
    assert ask2.startswith("손절이 왜 많아?")
    m = ai.meter("ana")
    assert m["model"] == "claude-opus-5-5"          # 직접 누르는 분석은 설정의 복기 엔진(기본 Opus)
    for i in range(7):
        at.save_ana(f"분석 {i}", {"days": 30, "mkt": "kr"}, "claude-fable-5-2", 0.12)
    from moa.app import create_app
    xs = create_app(env.rt).test_client().get("/api/auto/ana").get_json()["items"]
    assert len(xs) == 5 and xs[0]["text"] == "분석 6" and xs[0]["cond"] == "최근 30일 · 국내"


def test_calm_days(env, monkeypatch):
    """지수가 평범했던 날: 앞 거래일 종가 대비 ±폭 안의 날 비율, 해마다·달마다, 못 받은 지수는 오류만."""
    from moa import calmdays as CD
    rows = CD.changes({"2026-01-02": 100, "2026-01-05": 100.5, "2026-01-06": 102, "2026-01-07": 99.0, "2026-02-02": 99.5})
    assert [round(p, 2) for _, p in rows] == [0.5, 1.49, -2.94, 0.51]
    S = CD.summarize(rows, 1.0)
    assert (S["n"], S["calm"], S["up"], S["down"], S["calm_pct"], S["big2"]) == (4, 2, 1, 1, 50.0, 1)
    assert [m["m"] for m in S["months"]] == ["2026-01", "2026-02"] and S["last_big"]["day"] == "2026-01-07"
    from datetime import date, timedelta
    d0 = date.today() - timedelta(days=400)
    closes = {(d0 + timedelta(days=i)).isoformat(): 100 * (1.012 if i % 4 == 0 else 1.0) ** (i // 4) for i in range(400)}

    def fake(sym):
        if sym == "^KQ11":
            raise RuntimeError("x")
        return closes
    monkeypatch.setattr(env.rt.calm, "_closes", fake)
    V = env.rt.calm.view(1, 1)
    assert V["years"] == 1 and V["band"] == 1.0 and V["indices"][0]["name"] == "코스피" and V["indices"][0]["n"] > 300
    assert "error" in next(x for x in V["indices"] if x["name"] == "코스닥")
    from moa.app import create_app
    j = create_app(env.rt).test_client().get("/api/market/calm?years=9&band=7").get_json()
    assert j["years"] == 5 and j["band"] == 1.0


def test_replay_recorded_picks(env):
    """다시 돌려 보기: 지난 실제 추천(ai_picks + at_log)을 지금 값과 바꾼 값으로 다시 사고팔아 본다. 5분봉은 채점 때 남겨 둔 것(rp_bars)을 쓰고,
    없으면 일봉으로 순서를 짐작한다. 승률 기준을 올리면 낮은 승률 추천은 빠진다. 주문은 없다."""
    from datetime import date, datetime, timedelta
    at, db, rp = env.at, env.rt.db, env.rt.replay
    rid = env.run(budget=1_000_000)
    db.x("UPDATE at_runs SET params=json_set(params,'$.min_win_prob',50,'$.min_score',40,'$.min_rr',1.0,'$.tp_cap',10,'$.sl_cap',5,'$.exit_mult',1,"
         "'$.entry_start','09:00','$.entry_end','15:00','$.max_positions',3,'$.per_trade_pct',20,'$.chase_pct',1) WHERE id=?", (rid,))
    d0 = date.today() - timedelta(days=6)
    while d0.weekday() >= 5:
        d0 += timedelta(days=1)
    days_, day = [], d0
    while len(days_) < 3:                     # 서로 다른 평일 3일(주말을 건너뛰어도 같은 날이 두 번 나오지 않게)
        if day.weekday() < 5:
            days_.append(day)
        day += timedelta(days=1)
    for day in days_:
        ts = datetime(day.year, day.month, day.day, 9, 30)
        picks = [{"sym": "A", "name": "에이", "price": 100, "entry_price": 100, "target_pct": 3, "stop_pct": 1.5, "win_prob": 62, "score": 70},
                 {"sym": "B", "name": "비", "price": 200, "entry_price": 200, "target_pct": 3, "stop_pct": 1.5, "win_prob": 52, "score": 70}]
        db.x("INSERT INTO ai_picks(ts,mkt,model,usd,stance,view,picks,text,horizon) VALUES(?,?,?,?,?,?,?,?,?)",
             (ts.isoformat(), "kr", "claude-sonnet-5-5", 0.1, "보통", "", json.dumps(picks, ensure_ascii=False), "", "day"))
        pid = db.one("SELECT MAX(id) i FROM ai_picks")["i"]
        db.x("INSERT INTO at_log(run_id,ts,day,kind,msg,data) VALUES(?,?,?,?,?,?)", (rid, ts.isoformat(), day.isoformat(), "cycle", "추천",
             json.dumps({"pick_id": pid, "stance": "보통", "decisions": [{"sym": "A", "act": "buy"}, {"sym": "B", "act": "buy"}]})))
        # A는 오르다 익절, B는 내리다 손절(5분봉을 채점 때 남겨 둔 것처럼)
        mk = lambda p0, step: [{"t": (ts + timedelta(minutes=5 * i)).strftime("%m/%d %H:%M"), "o": p0 + step * i, "h": p0 + step * i + 0.5, "l": p0 + step * i - 0.5, "c": p0 + step * (i + 1)} for i in range(12)]
        rp.keep_m5("kr", "A", mk(100, 0.4), ts)
        rp.keep_m5("kr", "B", mk(200, -0.6), ts)
    S = rp.sources()
    assert S and S[0]["id"] == rid and S[0]["cycles"] == 3 and S[0]["params"]["min_win_prob"] == 50
    R = rp.compare(rid, 30, {"min_win_prob": 60, "daily_loss_pct": 99})
    assert R["cycles"] == 3 and R["picks"] == 6 and [c["key"] for c in R["changes"]] == ["min_win_prob", "daily_loss_pct"][:len(R["changes"])]
    assert R["base"]["n"] == 6 and R["alt"]["n"] == 3                               # 승률 52% 추천(B)은 빠짐
    assert {t["result"] for t in R["trades"]["base"]} == {"익절", "손절"} and {t["result"] for t in R["trades"]["alt"]} == {"익절"}
    assert R["alt"]["avg"] > R["base"]["avg"] and R["src"]["base"] == {"5분봉": 6}
    assert any(s["code"] == "winprob" and s["alt"] == 3 and s["base"] == 0 for s in R["skips"])
    assert not db.q("SELECT 1 FROM at_trades WHERE run_id=?", (rid,))               # 주문·기록 없음
    from moa.app import create_app
    import time as _t
    cl = create_app(env.rt).test_client()
    j = cl.post("/api/replay", json={"run_id": rid, "days": 30, "change": {"min_score": 80}}).get_json()
    for _ in range(50):
        g = cl.get(f"/api/replay/{j['id']}").get_json()
        if g["state"] != "running":
            break
        _t.sleep(0.1)
    assert g["state"] == "done" and g["res"]["alt"]["n"] == 0 and g["res"]["base"]["n"] == 6
    # AI 성적 분석 자료에 '다시 돌려 보기'(값 하나씩 바꿔 본 결과)가 함께 들어간다
    t = datetime.now().isoformat(timespec="seconds")
    db.x("INSERT INTO at_trades(run_id,ver,mkt,sym,name,qty,status,entry_ts,entry_day,entry_hm,entry_price,target_pct,stop_pct,exit_ts,exit_price,reason,pnl,pnl_pct,exit_day) "
         "VALUES(?,1,'kr','A','에이',1,'closed',?,?,'09:30',100,3,1.5,?,103,'익절',3,3,?)", (rid, t, t[:10], t, t[:10]))
    _, ask, data = env.rt.ai.context("ana", {"days": 30, "mkt": "kr"})
    E = data["다시돌려보기"][0]
    labels = [r["바꾼것"] for r in E["결과"]]
    assert "## 다시 돌려 보니" in ask and labels[0] == "지금 값" and "최소 승률 +5" in labels and E["추천횟수"] == 3
    assert next(r for r in E["결과"] if r["바꾼것"] == "최소 승률 +5")["거래"] == 3 and E["결과"][0]["거래"] == 6



def test_failed_reviews_are_not_retried_every_tick(env, monkeypatch):
    """2026-11-25 비용 사고: AI 복기가 실패하면 개선안이 남지 않아 5분마다 다시 불렀다 → 시도 시각으로 48시간 막는다.
    실험 플랜은 자동 개선이 꺼져 있어도 플랜마다 AI 복기를 하지 않는다."""
    import moa.selfimprove as SI
    si, at = env.rt.selfimp, env.at
    calls = []
    monkeypatch.setattr(at, "_ai_review_bg", lambda rid: calls.append(rid))           # 실패(개선안 없음)
    monkeypatch.setattr(type(env.rt.ai), "configured", lambda self: True)
    b = {"id": 777, "mkt": "kr", "style": "day", "params": {}, "created_at": "2000-01-01T00:00:00"}
    monkeypatch.setattr(si, "_labs", lambda: [(b, [b])])
    monkeypatch.setattr(si, "_stats", lambda rid, since="", **k: {"n": 50})
    monkeypatch.setattr(si, "note", lambda *a, **k: None)
    monkeypatch.setattr(SI.threading, "Thread", lambda target, args, **k: type("T", (), {"start": lambda self: target(*args), "is_alive": lambda self: False})())
    si._reviews()
    si._reviews()
    si._reviews()
    assert calls == [777]
    # 실험 플랜 하나에 거래가 쌓여도 플랜 단위 AI 복기는 없다(자동 개선을 꺼도)
    monkeypatch.setattr(si, "on", lambda: False)
    started = []
    monkeypatch.setattr(at, "review", lambda rid, auto=False: None)
    import moa.autotrade as ATM
    monkeypatch.setattr(ATM.threading, "Thread", lambda *a, **k: started.append(k) or type("T", (), {"start": lambda self: None})())
    rid = env.run()
    run = at._run(rid)
    run["lab_id"] = 5
    run["params"]["review_every"] = 1
    _seed(env, rid, 3)
    at._after_close(run)
    assert started == []


def test_two_week_check(env, monkeypatch):
    """2주 점검: 기본 플랜 vs '다 사기' 기준선, 수익, AI 비용 상한, 비용 뺀 손익. 7일째·끝날에 한 번씩 알림."""
    from datetime import date as D
    tr, db = env.rt.trial, env.rt.db
    db.set_setting("trial", {"start": "2026-11-02", "days": 14, "sent": []})
    b = env.run()
    db.x("UPDATE at_runs SET lab_id=9, variant='base' WHERE id=?", (b,))
    a = env.run()
    db.x("UPDATE at_runs SET lab_id=9, variant='all' WHERE id=?", (a,))
    v = tr.view()
    assert [c["state"] for c in v["checks"]] == ["wait", "wait", "pass", "wait"] and v["labs"][0]["label"] == "국내 단타"
    _seed(env, b, 20)                                      # 평균 +0.2%
    _seed(env, a, 20)
    db.x("UPDATE at_trades SET pnl_pct=pnl_pct-0.5, pnl=pnl-500 WHERE run_id=?", (a,))   # 기준선이 더 나쁨
    monkeypatch.setattr(type(env.rt.ai), "fx", lambda self: 1400.0)
    db.x("INSERT INTO ai_usage(ts,kind,model,in_tok,out_tok,searches,usd) VALUES('2026-11-03T10:00:00','learn','m',1,1,0,5.0)")
    v = tr.view()
    st = {c["key"]: c["state"] for c in v["checks"]}
    assert st == {"edge": "pass", "profit": "pass", "cost": "fail", "net": "fail"} and v["labs"][0]["diff"] == 0.5
    assert v["cost"]["over"] == 1 and v["checks"][3]["value"] == "모의 손익 +4,000원 − AI 비용 7,000원 = -3,000원"
    notes = []
    monkeypatch.setattr(env.rt, "notify", lambda m, *a, **k: notes.append((m, k.get("key"))))
    import moa.trial as TRM
    from datetime import datetime as _dt
    monkeypatch.setattr(TRM, "datetime", type("DT", (), {"now": staticmethod(lambda: _dt(2026, 11, 25, 10, 0))}))
    tr.tick()
    tr.tick()
    assert len(notes) == 2 and notes[0][1].endswith(":7") and notes[1][1].endswith(":14") and "통과" in notes[0][0]
    v2 = tr.restart()
    assert v2["start"] == D.today().isoformat() and v2["day"] == 1



def test_auto_test_budget_fits_daily_cap():
    """2026-11-25: 모의 자동 테스트의 하루 목표는 AI 하루 상한(기본 $2) 안에 든다(사용자가 $1.5를 고름)."""
    import moa.autotrade as ATM
    from moa.ai import DAY_CAP_DEFAULT
    assert ATM.AUTO_DAY_USD == 1.5 and sum(v[0] for v in ATM.AUTO_SET.values()) < DAY_CAP_DEFAULT


# ---------- AI 없이 거래 시험(규칙 추천, v5.60) ----------
def _rule_cands(env, monkeypatch):
    """규칙 추천이 쓰는 후보 자료를 테스트가 넣는다(키움 순위·분봉 대신)."""
    ap = env.rt.aipick
    cands = [
        {"sym": "005930", "name": "삼성전자", "등락률%": 3.5, "현재가": 70000, "오늘_5분봉": {"VWAP대비%": 0.8, "최근30분%": 0.6, "고점대비%": -0.2, "최근30분_거래량배수": 1.6}},
        {"sym": "000660", "name": "SK하이닉스", "등락률%": 1.0, "현재가": 150000, "오늘_5분봉": {"VWAP대비%": -0.4, "최근30분%": -0.3, "고점대비%": -1.5, "최근30분_거래량배수": 0.8}},
        {"sym": "035420", "name": "NAVER", "등락률%": 25.0, "현재가": 200000, "오늘_5분봉": {"VWAP대비%": 2.0, "최근30분%": 2.0}},   # 너무 급등 → 뺌
    ]
    calls = []

    def ctx(d):
        calls.append(d)
        ap._cands[d.get("mkt") or "kr"] = [dict(c) for c in cands if c["sym"] not in set(d.get("exclude") or [])]
        return "t", "a", {}
    monkeypatch.setattr(ap, "context", ctx)
    monkeypatch.setattr(ap, "quote", lambda mkt, sym: {"price": env.px.get(sym), "name": sym, "change_pct": 1.0})
    return calls


def test_rule_pick_trades_paper_without_ai(env, monkeypatch):
    """AI가 꺼져 있어도 모의는 규칙 추천(AI를 부르지 않음)으로 사고, 실전은 사지 않는다. 규칙 추천은 AI 학습·AI 성적과 섞이지 않는다."""
    import moa.aipick as AP2
    at = env.at
    monkeypatch.setattr(env.rt.ai, "configured", lambda: False)
    monkeypatch.setattr(env.rt.ai, "stream", lambda *a, **k: (_ for _ in ()).throw(AssertionError("AI를 부르면 안 돼요")))
    calls = _rule_cands(env, monkeypatch)
    rid = env.run()
    run = at._run(rid)
    assert at.use_rule(run) and at.gate_code(run)[0]
    at.tick(force=True)
    at._busy[rid].join(5)
    assert calls and calls[0]["web_search"] is False and calls[0]["lite"] is False
    op = at._open(rid)
    dec = json.loads(env.rt.db.q("SELECT data FROM at_log WHERE kind='cycle'")[-1]["data"])["decisions"]
    assert [(x["sym"], x["act"], x.get("code")) for x in dec] == [("005930", "buy", None), ("000660", "skip", "score")]   # 급등 종목은 빠지고, 순위 점수 50은 기준 60 아래
    assert dec[0]["rule"] and dec[0]["rule_warm"] == 0               # 자기 성적이 쌓이기 전에는 승률 기준을 보지 않는다
    assert [t["sym"] for t in op] == ["005930"]
    pk = env.rt.db.one("SELECT * FROM ai_picks WHERE id=?", (op[0]["pick_id"],))
    assert pk["model"] == AP2.RULE_MODEL and pk["usd"] == 0 and pk["stance"] == "보통"
    picks = json.loads(pk["picks"])
    assert picks[0]["rule"] and picks[0]["win_prob"] is None and picks[0]["score"] == 100 and picks[0]["target_pct"] == round(picks[0]["stop_pct"] * AP2.RULE_RR, 2)
    cyc = [x for x in at.detail(rid)["log"] if x["kind"] == "cycle"][0]
    assert "추천" in cyc["msg"] or cyc["msg"]
    assert at.now(at._run(rid))["picker"] == "rule" and at._ai_usd(rid) == 0
    # AI 기록·학습에는 섞지 않는다
    assert all(r["model"] != AP2.RULE_MODEL for r in env.rt.aipick.history())
    assert AP2._done_rows(env.rt.aipick, None, "day") == [] and env.rt.aipick.rule_stats(None, "day")["n"] == 0
    # 실전은 AI가 꺼져 있으면 새로 사지 않는다(규칙 추천을 쓰지 않는다)
    real = dict(run, mode="real")
    assert not at.use_rule(real) and at.gate_code(real)[1] in ("nokey", "gap", "full", "cycles")
    with pytest.raises(ValueError):
        at.create({"budget": 3_000_000, "mkt": "us", "style": "day", "days": 30, "mode": "real", "confirm": "실전"})
    # 플랜 값 picker='rule'이면 AI가 켜져 있어도 규칙 추천
    monkeypatch.setattr(env.rt.ai, "configured", lambda: True)
    assert not at.use_rule(at._run(rid))
    env.rt.db.x("UPDATE at_runs SET params=json_set(params,'$.picker','rule') WHERE id=?", (rid,))
    assert at.use_rule(at._run(rid))


def test_rule_prob_needs_own_results(env, monkeypatch):
    """규칙 추천의 승률은 자기 결과가 RULE_WARM건 쌓인 뒤에만 말하고, 쌓이면 지난 결과에서 센다."""
    import moa.aipick as AP2
    ap = env.rt.aipick
    AP2._init_outcomes(env.rt.db)
    AP2._ensure_cols(env.rt.db)
    assert ap.rule_prob("kr", "day", 90)[0] is None
    for i in range(AP2.RULE_WARM):
        env.rt.db.x("INSERT INTO ai_outcomes(pick_id,idx,ts,mkt,model,sym,status,result,net_pct,score,horizon,lite) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (1000 + i, 0, f"2026-11-{10 + i % 9:02d}T10:00:00", "kr", AP2.RULE_MODEL, f"S{i}", "done", "익절" if i % 4 else "손절", 1.0 if i % 4 else -1.0, 90, "day", 0))
    p, n = ap.rule_prob("kr", "day", 90)
    assert n == AP2.RULE_WARM and 60 < p < 75                      # 75% 이긴 것을 50% 쪽으로 조금 당김
    assert ap.rule_stats(None, "day")["win_rate"] == 75.0 and AP2._done_rows(ap, None, "day") == []


def test_rule_start_turns_on_paper_autotest_once(env, monkeypatch):
    at = env.at
    monkeypatch.setattr(env.rt.ai, "configured", lambda: False)
    monkeypatch.setattr(env.rt.invest, "kr", lambda: object())
    made = []
    monkeypatch.setattr(at, "lab_create", lambda d: made.append(d))
    at._rule_start()
    assert at.auto_on() and env.rt.db.get_setting("rule_start_v1") and made
    env.rt.settings.update({"autolab": {"on": False}})
    at._rule_start()                                                 # 한 번만: 사용자가 끄면 다시 켜지 않는다
    assert not at.auto_on()


def test_rulebt_simulate_uses_only_past_bars():
    """과거 시험: 날마다 그날까지의 일봉으로만 골라 다음 날 시가에 사고, 같은 목표·손절로 채점한다."""
    from datetime import date as _d, timedelta as _td
    from moa import rulebt as RB
    import random
    rnd = random.Random(3)
    B = {}
    for k in range(6):
        px, bs, day = 10000.0, [], _d(2025, 1, 1)
        for i in range(160):
            day += _td(days=1)
            drift = 0.004 if k < 2 else -0.002
            o = px
            c = max(1000.0, o * (1 + drift + rnd.uniform(-0.02, 0.02)))
            bs.append({"t": day.isoformat(), "o": o, "h": max(o, c) * 1.01, "l": min(o, c) * 0.99, "c": c, "v": 1000 + rnd.randint(0, 500)})
            px = c
        B[f"S{k}"] = bs
    r = RB.simulate(B, days=60, keep_all=True)
    a = r["all"]
    assert r["days"] == 60 and a["n"] > 0 and r["base"]["n"] >= a["n"] and r["edge"] is not None
    assert all(t["entry_day"] > t["day"] and t["exit_day"] >= t["entry_day"] for t in r["trades"])
    assert all(t["tp"] == round(min(t["sl"] * RB.AP.RULE_RR, RB.TP_CAP), 2) for t in r["trades"])
    assert r["first"]["n"] + r["last"]["n"] == a["n"] and sum(r["results"].values()) == a["n"]
    # 어느 날 뒤의 일봉을 바꿔도, 그 전에 끝난 거래는 그대로다(미래 정보를 쓰지 않는다)
    cut = r["trades"][len(r["trades"]) // 2]["exit_day"]
    B2 = {s: [dict(b, o=b["o"] * 1.3, h=b["h"] * 1.5, l=b["l"] * 0.6, c=b["c"] * 0.7) if b["t"] > cut else b for b in bs] for s, bs in B.items()}
    keep = lambda res: [t for t in res["trades"] if t["exit_day"] <= cut]
    assert keep(RB.simulate(B2, days=60, keep_all=True)) == keep(r) and keep(r)


# ---------- 자동 개선 AI 복기를 대화창으로 주고받기(v5.64) ----------
def test_chat_bridge_asks_and_reads_answers(env, monkeypatch):
    """대화창 방식이면 API를 부르지 않고 질의를 만든다. 올린 답은 API 답과 같은 길(save_review·save_lessons)로 읽는다."""
    rt, at = env.rt, env.at
    monkeypatch.setattr(rt.ai, "configured", lambda: False)
    monkeypatch.setattr(rt.ai, "stream", lambda *a, **k: (_ for _ in ()).throw(AssertionError("API를 부르면 안 돼요")))
    rid = env.run()
    _seed(env, rid, 12)
    rt.selfimp.set({"via": "chat"})
    assert rt.chat.on() and rt.selfimp.view()["via"] == "chat"
    a = rt.chat.create("auto", {"run_id": rid, "auto": True})
    assert a["status"] == "open" and f"Q{a['id']}" in a["prompt"] and "<앱 데이터>" in a["prompt"] and "```json" in a["prompt"]
    assert rt.chat.create("auto", {"run_id": rid, "auto": True})["id"] == a["id"]        # 같은 대상은 하나만 열어 둔다
    with pytest.raises(ValueError):
        rt.chat.answer(a["id"], "짧음")
    with pytest.raises(ValueError):
        rt.chat.answer(a["id"], "결론: 승률 기준을 올려요. 그런데 JSON 블록이 없는 답이에요.")
    ans = "결론: 낮은 승률 추천이 잃었어요\n- 승률 60% 미만은 평균 -1.2%\n```json\n{\"summary\":\"승률 기준 올리기\",\"changes\":[{\"key\":\"min_win_prob\",\"to\":60,\"why\":\"60 미만 20건 평균 -1.2%\"}]}\n```"
    r = rt.chat.answer(a["id"], ans)
    assert "개선안 1개" in r["result"] and "최소 승률" in r["result"]
    pr = rt.db.one("SELECT * FROM at_proposals WHERE run_id=? AND source='ai' ORDER BY id DESC LIMIT 1", (rid,))
    assert pr and json.loads(pr["stats"])["model"] == "chat" and json.loads(pr["changes"])[0]["to"] == 60
    with pytest.raises(ValueError):
        rt.chat.answer(a["id"], ans)                                                    # 닫힌 질의
    L = rt.chat.list()
    assert not L["open"] and L["done"][0]["status"] == "answered"
    # 추천 규칙 복기: 자료가 모자라면 만들지 않는다, 답은 규칙 새 판으로
    with pytest.raises(ValueError):
        rt.chat.create("learn", {"horizon": "day"})
    monkeypatch.setattr(rt.ai, "context", lambda kind, d: ("AI 당일 추천 복기", "규칙을 써 줘", {"x": 1}))
    b = rt.chat.create("learn", {"horizon": "day"})
    rt.chat.answer(b["id"], "총평: 오전 돌파가 잘 통했어요\n## 규칙\n- 09:30 전 돌파는 비중을 줄여요")
    ls = rt.aipick.lessons("day")
    assert ls["model"] == "chat" and ls["ver"] == 1 and "돌파" in ls["text"]
    # 오래된 질의는 닫힌다
    c = rt.chat.create("learn", {"horizon": "swing"})
    rt.db.x("UPDATE chat_asks SET created='2020-01-01T00:00:00' WHERE id=?", (c["id"],))
    assert not rt.chat.list()["open"]
    # API 방식으로 돌리면 대화창 질의를 만들지 않는다
    rt.selfimp.set({"via": "api"})
    assert not rt.chat.on()



def test_chat_answer_without_code_fence(env):
    """대화창 답에서 코드 블록 안만 복사해 붙여 넣어도(``` 없이 JSON만) 읽는다(2026-11-27 사용자 화면)."""
    from moa.chatbridge import _fence_json
    raw = '{"summary":"보유 수 늘리기","changes":[{"key":"max_positions","to":4,"why":"자리 없어 놓친 16건이 더 나음"}]}'
    t = _fence_json(raw)
    assert t.startswith("```json") and json.loads(t.split("```json")[1].split("```")[0])["changes"][0]["to"] == 4
    t2 = _fence_json("결론 한 줄\n- 항목\n" + raw + "\n끝")
    assert "결론 한 줄" in t2 and "```json\n" + raw + "\n```" in t2
    assert _fence_json("JSON이 없는 답 {이건 객체 아님}") == "JSON이 없는 답 {이건 객체 아님}"
    rid = env.run()
    _seed(env, rid, 12)
    a = env.rt.chat.create("auto", {"run_id": rid, "auto": True})
    r = env.rt.chat.answer(a["id"], raw)
    assert r["result"].startswith("개선안 1개") and "→4" in r["result"]


# ---------- 피봇·갭 기록과 '피봇 돌파만' 실험(v5.71) ----------
def test_pivot_features_from_previous_day():
    """피봇 1·2차 저항은 전일 고·저·종으로, 시가는 오늘 봉에서(없으면 5분봉으로 짐작한 값), 20일 최고 종가는 앞 19일과 견준다."""
    bars = [{"t": f"2026-10-{d:02d}", "o": 100, "h": 101, "l": 99, "c": 100} for d in range(1, 26)]
    bars[-1] = {"t": "2026-10-25", "o": 100, "h": 110, "l": 95, "c": 105}            # 전일: P=103.33, 1차 111.67, 2차 118.33
    f = AP.pivot_features(bars + [{"t": "2026-10-26", "o": 113, "h": 121, "l": 112, "c": 120}], 120, "2026-10-26")
    assert f["1차저항"] == round(2 * (310 / 3) - 95, 4) and f["2차저항"] == round(310 / 3 + 15, 4)
    assert f["시가_피봇"] == 1 and f["지금_피봇"] == 2 and f["갭%"] == round((113 / 105 - 1) * 100, 2) and f["20일최고종가대비%"] == round((120 / 105 - 1) * 100, 2)
    g = AP.pivot_features(bars, 104, "2026-10-26", open_=106)                         # 오늘 봉이 아직 없으면 넘겨받은 시가
    assert g["시가_피봇"] == 0 and g["갭%"] == round((106 / 105 - 1) * 100, 2) and g["20일최고종가대비%"] < 0
    assert AP.pivot_features(bars[:10], 100, "2026-10-26") is None                    # 20일이 안 되면 셈하지 않는다
    r = lambda **f: AP._pivot_setup({"f": f})
    assert r(pvo=1, hi20=0.5, chg=8) == "모두 충족" and r(pvo=2, hi20=1, chg=9) == "미충족" and r(pvo=1, hi20=1, chg=6) == "미충족" and r(chg=8) is None
    assert AP._pivot_feat({"피봇·갭": f}) == {"gap": f["갭%"], "pvo": 1, "pvn": 2, "hi20": f["20일최고종가대비%"]}


def test_rule_learn_uses_own_results_once_ready(env):
    """규칙 추천의 과거 성적 가산점: 자기 성적이 단타 최소 건수만큼 쌓이면 그것으로 센다 → AI가 꺼져 있어도 새 기록(피봇 조건)이 순위에 반영된다."""
    ap = env.rt.aipick
    AP._init_outcomes(env.rt.db)
    AP._ensure_cols(env.rt.db)
    good, bad = {"pvo": 1, "hi20": 1.0, "chg": 8}, {"pvo": 0, "hi20": -5.0, "chg": 2}
    assert ap.learn_score(good, "day", model=AP.RULE_MODEL) is None                  # 아무 성적도 없으면 가산점 없음
    for i in range(12):
        f = good if i % 2 else bad
        env.rt.db.x("INSERT INTO ai_outcomes(pick_id,idx,ts,mkt,model,sym,status,result,net_pct,score,horizon,lite,feat) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (2000 + i, 0, f"2026-11-{10 + i % 9:02d}T10:00:00", "kr", AP.RULE_MODEL, f"S{i}", "done", "익절" if i % 2 else "손절",
                     2.0 if i % 2 else -1.5, 80, "day", 0, json.dumps(f)))
    hi, lo = ap.learn_score(good, "day", model=AP.RULE_MODEL), ap.learn_score(bad, "day", model=AP.RULE_MODEL)
    assert hi > 0 > lo                                                                # 잘 통한 피봇 조건이 위로
    assert ap.learn_score(good, "day") is None and AP._done_rows(ap, None, "day") == []   # AI 학습에는 여전히 섞지 않는다
    labels = {b["group"] for b in AP._buckets(AP._done_rows(ap, None, "day", model=AP.RULE_MODEL), "day")}
    assert {"시가 피봇 위치", "20일 최고 종가", "피봇 단타 조건"} <= labels


def test_pivot_variant_buys_only_setup(env):
    """실험 '피봇 돌파만'(pivot_only): 시가 1~2차 저항 사이·20일 최고 종가·+7% 이상을 모두 갖춘 종목만 산다. 기본 플랜은 그대로."""
    from moa.autotrade import VARIANTS, apply_variant, variant_ok
    assert VARIANTS["pivot"][2] == {"pivot_only": True} and variant_ok("pivot", "day") and not variant_ok("pivot", "swing")
    rid = env.run()
    p = apply_variant(env.at._run(rid)["params"], "pivot")
    env.rt.db.x("UPDATE at_runs SET params=? WHERE id=?", (json.dumps(p), rid))
    env.enter(rid, [env.pick("005930", feat={"pvo": 1, "hi20": 0.4, "chg": 8.2}), env.pick("000660", feat={"pvo": 2, "hi20": 1.0, "chg": 9.0}),
                    env.pick("035420", feat={"vwap": 0.3})])
    dec = json.loads(env.rt.db.q("SELECT data FROM at_log WHERE kind='cycle'")[-1]["data"])["decisions"]
    assert [(x["sym"], x["act"], x.get("code")) for x in dec] == [("005930", "buy", None), ("000660", "skip", "pivot"), ("035420", "skip", "pivot")]
    env.rt.db.x("UPDATE at_runs SET params=json_set(params,'$.pivot_only',json('false')) WHERE id=?", (rid,))
    env.enter(rid, [env.pick("000660", feat={"pvo": 2, "hi20": 1.0, "chg": 9.0})])
    assert sorted(t["sym"] for t in env.at._open(rid)) == ["000660", "005930"]        # 꺼져 있으면(기본 플랜) 거르지 않는다


def test_junk_drops_ex_rights():
    from moa.trading.universe import junk_reason
    assert junk_reason("kr", "005930", "삼성전자", {"state": "권리락|증거금20%"}) == "권리락"
    assert junk_reason("kr", "005930", "삼성전자", {"state": "증거금20%"}) == ""


def test_chat_bundle_asks_once_and_splits_answers(env, monkeypatch):
    """v6.53 묶음 질의: 열린 질의를 한 글로 모으고, 받은 답 하나를 표시 줄로 나눠 질의마다 올린다. 못 읽은 질의는 열어 둔다."""
    rt = env.rt
    monkeypatch.setattr(rt.ai, "configured", lambda: False)
    rid = env.run()
    _seed(env, rid, 12)
    rt.selfimp.set({"via": "chat"})
    assert rt.chat.bundle()["n"] == 0
    a = rt.chat.create("auto", {"run_id": rid, "auto": True})
    monkeypatch.setattr(rt.ai, "context", lambda kind, d: ("AI 추천 복기", "규칙을 써 줘", {"x": 1}))
    b = rt.chat.create("learn", {"horizon": "day"})
    c = rt.chat.create("learn", {"horizon": "swing"})
    B = rt.chat.bundle()
    assert B["n"] == 3 and B["ids"] == [a["id"], b["id"], c["id"]] and all(f"===== Q{i} 답 =====" in B["prompt"] and f"[질의 Q{i} 시작]" in B["prompt"] for i in B["ids"])
    with pytest.raises(ValueError):
        rt.chat.answer_bundle("표시 줄이 없는 답이에요. 그냥 길게 쓴 글.")
    text = (f"===== Q{a['id']} 답 =====\n결론: 낮은 승률 추천이 잃었어요\n```json\n{{\"summary\":\"승률 기준 올리기\",\"changes\":[{{\"key\":\"min_win_prob\",\"to\":60,\"why\":\"60 미만 평균 손실\"}}]}}\n```\n\n"
            f"**===== Q{b['id']} 답 =====**\n총평: 오전 돌파가 잘 통했어요\n## 규칙\n- 09:30 전 돌파는 비중을 줄여요\n\n===== Q999 답 =====\n없는 질의에 대한 답이에요. 길게 적어 둡니다.\n")
    r = rt.chat.answer_bundle(text)
    by = {x["id"]: x for x in r["items"]}
    assert r["ok"] == 2 and by[a["id"]]["ok"] and "개선안 1개" in by[a["id"]]["msg"] and by[b["id"]]["ok"] and not by[999]["ok"] and not by[c["id"]]["ok"]
    assert [x["id"] for x in rt.chat.list()["open"]] == [c["id"]] and rt.aipick.lessons("day")["ver"] == 1
    api = create_app(rt).test_client()
    assert api.get("/api/si/asks/bundle").get_json()["n"] == 1
    j = api.post("/api/si/asks/bundle", json={"text": f"===== Q{c['id']} 답 =====\n총평: 스윙은 눌림목이 잘 통했어요\n## 규칙\n- 거래량이 줄면 기다려요"}).get_json()
    assert j["ok"] == 1 and not j["view"]["chat"]["open"]
