"""내 기록 사용기(v6.37): 가계부 숫자를 달마다 합쳐 글감·그래프로. 낱낱의 내역은 나가지 않고, 금액은 공개를 켠 글감에만."""
import os
import sys
from datetime import datetime

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from moa import blog as B  # noqa: E402
from moa import blog_cards as BC  # noqa: E402
from moa import blog_render as R  # noqa: E402
from moa.db import DB  # noqa: E402
from moa.runtime import Runtime  # noqa: E402


@pytest.fixture
def rt(monkeypatch, tmp_path):
    from moa.broker import kiwoom as _kw
    _kw._SHARED.clear()
    monkeypatch.setattr(B, "_now", lambda: datetime(2026, 12, 8, 9, 0))
    r = Runtime(DB(":memory:"), start_thread=False, data_dir=str(tmp_path))
    r.blog.save_cfg({"own_on": True, "own_recipe": False, "own_diary": False, "own_gear": False, "own_memo": False, "own_compare": False})
    yield r
    r.stop()


def spend(rt, d, amt, memo, method="신용카드", kind="out"):
    rt.ledger.add({"date": d, "kind": kind, "amount": amt, "memo": memo, "method": method})


def seed(rt):
    for m, a in (("07", 33000), ("08", 33000), ("09", 29800), ("10", 29800), ("11", 29800)):
        spend(rt, f"2026-{m}-14", a, "알뜰폰 통신비 자동이체 우리집근처점")
    spend(rt, "2026-12-03", 29800, "알뜰폰 통신비")              # 이번 달은 덜 끝나 빼고
    spend(rt, "2026-11-20", 5000, "알뜰폰 통신비 환급", kind="in")   # 들어온 돈은 세지 않는다
    spend(rt, "2026-04-02", 99000, "알뜰폰 통신비")               # 6개월 밖


def test_preview_and_add_need_real_records(rt):
    u = rt.blog.own.usage
    assert u.preview("통신비", 6)["ok"] is False
    spend(rt, "2026-11-14", 29800, "통신비")
    with pytest.raises(ValueError, match="2개월"):
        u.add("알뜰폰 요금제", "telecom", "통신비", 6, "요금이 줄었다")
    seed(rt)
    pv = u.preview("알뜰폰", 6)
    assert pv["ok"] and pv["n"] == 5 and pv["used"] == 5 and pv["total"] == 33000 * 2 + 29800 * 3
    with pytest.raises(ValueError, match="소감"):
        u.add("알뜰폰 요금제", "telecom", "알뜰폰", 6, "", "")
    with pytest.raises(ValueError, match="이름"):
        u.add("", "telecom", "알뜰폰", 6, "요금이 확실히 줄었다")


def test_hidden_amounts_material_counts_only_and_no_details(rt, tmp_path):
    seed(rt)
    b = rt.blog
    b.own.usage.add("알뜰폰 요금제", "telecom", "알뜰폰", 6, "통화 품질은 예전과 같았고 요금이 줄었다", "고객센터 연결이 오래 걸렸다")
    r = b.own.sync(force=True)
    assert r["added"] == ["알뜰폰 요금제 6개월 써 보니, 내 기록으로 본 실사용기"]
    iss = rt.db.one("SELECT * FROM bl_issues WHERE link LIKE 'own:usage:%'")
    mat = iss["summary"]
    assert iss["status"] == "accepted" and iss["reason"] == "내 기록 사용기" and iss["category"] == "telecom"
    assert "이용 기록: 5건" in mat and "금액 공개가 꺼진" in mat and "고객센터 연결이 오래" in mat
    assert "원" not in mat.replace("원 단위", "") and "33,000" not in mat and "우리집근처점" not in mat and "-14" not in mat     # 금액·가게·날짜가 나가지 않는다
    assert "-10%" in mat                                                     # 7월 대비 11월 지출 변화는 비율로만
    m = b.own.meta(iss["id"])
    assert m["kind"] == "usage" and m["chart"]["unit"] == "건" and m["chart"]["values"] == [0, 1, 1, 1, 1, 1] and m["chart"]["labels"][0] == "6월"
    b.request_articles([iss["id"]])
    pr = rt.db.one("SELECT prompt FROM bl_asks WHERE kind='article' AND ref=?", (iss["id"],))["prompt"]
    assert "[내 기록 사용기] 알뜰폰 요금제" in pr and "원 단위 금액을 한 군데도 쓰지 않습니다" in pr
    assert b._auto_ok({"status": "pending", "level": "pass", "id": 0, "issue_id": iss["id"]}) is False      # 내 소비 기록 글은 사람이 승인
    assert b.view()["own"]["usages"][0]["used"] is True


def test_open_amounts_material_and_chart(rt, tmp_path):
    seed(rt)
    b = rt.blog
    b.own.usage.add("알뜰폰 요금제", "telecom", "알뜰폰, 통신비", 12, "요금이 줄었다", "", amounts=True)
    b.own.sync(force=True)
    iss = rt.db.one("SELECT * FROM bl_issues WHERE link LIKE 'own:usage:%'")
    assert "쓴 돈 합계: 254,400원" in iss["summary"] and "가장 많이 쓴 달: 2026년 4월 99,000원" in iss["summary"] and "5,000" not in iss["summary"]   # 12개월 안, 들어온 돈 뺌
    ch = b.own.meta(iss["id"])["chart"]
    assert ch["unit"] == "원" and len(ch["values"]) == 12 and ch["values"][-1] == 29800
    f = BC.bars(str(tmp_path / "u.png"), **ch)
    assert f is None or os.path.isfile(f)                                    # 글꼴이 없는 곳에서는 건너뛴다
    blocks = R.naver_blocks({"title": "t", "intro": ["요약"], "sections": [{"heading": "h", "lines": ["x"]}], "faq": [], "tags": []}, "", extra={"chart": "chart.png"})
    assert blocks[1]["img"] == "chart.png"                                   # 요약 바로 뒤에 그래프


def test_turned_off_kind_is_not_synced(rt):
    seed(rt)
    rt.blog.own.usage.add("알뜰폰 요금제", "telecom", "알뜰폰", 6, "요금이 줄었다")
    rt.blog.save_cfg({"own_usage": False})
    assert rt.blog.own.sync(force=True)["added"] == []
