"""먹을 곳(v8.0): 셈·할인 읽기·시간 판정·자료 합치기·뉴스 후보·안전선(위치 안 남김, 열쇠 안 나감, 확인 전 후보는 셈에서 빠짐)."""
import json
import os
import sys
from datetime import date, datetime

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from moa import eat as E  # noqa: E402
from moa.db import DB  # noqa: E402
from moa.runtime import Runtime  # noqa: E402

LAT, LON = 37.5663, 126.9779          # 서울시청(누구나 아는 곳)
CSV = ("광역,기초,구분,업종1(대분류),업소명,주소,착한가격메뉴 품목1,착한가격메뉴 가격1,착한가격메뉴 품목2,착한가격메뉴 가격2\n"
       "서울특별시,중구,외식업,한식,시청국밥,서울특별시 중구 세종대로 110,국밥,8000,수육,15000\n"
       "서울특별시,중구,기타개인서비스업,미용업,시청미용실,서울특별시 중구 세종대로 111,커트,9000,,\n")


class Res:
    def __init__(self, data=None, raw=b"", code=200):
        self.status_code, self._d, self.content = code, data, raw

    def json(self):
        if self._d is None:
            raise ValueError("no json")
        return self._d


@pytest.fixture
def env(tmp_path):
    rt = Runtime(DB(":memory:"), start_thread=False, data_dir=str(tmp_path))
    e, box = rt.eat, {"calls": [], "news": [], "region": {"city": "서울특별시", "suburb": "명동"}, "up": True}
    box["osm"] = [("시청국밥", 0.001, {"cuisine": "korean", "addr:street": "세종대로", "addr:housenumber": "110"}), ("버거킹 시청점", 0.002, {"amenity": "fast_food", "opening_hours": "Mo-Su 10:00-22:00"}),
                  ("밤카페", 0.001, {"amenity": "cafe"}), ("닫은집", 0.0015, {"cuisine": "korean", "opening_hours": "Mo-Fr 18:00-23:00"})]

    def http(method, url, **kw):
        box["calls"].append((url, kw))
        if not box["up"]:
            raise OSError("down")
        if url == E.OVERPASS:
            return Res({"elements": [{"type": "node", "id": i, "lat": LAT + d, "lon": LON, "tags": dict(t, name=n)} for i, (n, d, t) in enumerate(box["osm"])]})
        if url == E.REVERSE:
            return Res({"address": box["region"]})
        if url == E.SBIZ:
            return Res({"body": {"totalCount": 1, "items": [{"bizesId": "B1", "bizesNm": "시청국밥", "indsMclsNm": "한식", "indsSclsNm": "국/탕/찌개류", "rdnmAdr": "서울특별시 중구 세종대로 110", "lat": LAT + 0.001, "lon": LON}]}})
        if "news" in url:
            return Res({"items": box["news"]})
        if "tile.openstreetmap" in url:
            return Res(raw=b"\x89PNG....")
        raise AssertionError(url)
    e.http = http
    e.now = lambda: datetime(2026, 12, 28, 12, 10)      # 월요일 점심
    return rt, e, box


def near(e, **kw):
    return e.near(dict({"lat": LAT, "lon": LON, "r": 1000}, **kw))


def by(d, name):
    return next(p for p in d["places"] if p["name"].startswith(name))


def test_near_ranks_by_money_really_spent(env):
    rt, e, box = env
    e.good_file(CSV.encode("cp949"))
    e.save_deal({"target": "버거킹", "kind": "price", "value": 6000, "d1": "2026-12-31"})
    d = near(e)
    assert d["region"].startswith("서울특별시")
    g, k = by(d, "시청국밥"), by(d, "버거킹")
    assert g["price"] == 8000 and g["psrc"] == "good" and g["menu"] == "국밥"
    assert k["net"] == 6000 and d["places"][0]["name"].startswith("버거킹")
    assert by(d, "닫은집")["open"] == "closed" and d["places"][-1]["name"] == "닫은집"
    assert by(d, "밤카페")["price"] is None and by(d, "밤카페")["cat"] == "카페·빵"
    e.save_cfg({"wval": 1000})                       # 걷는 값을 크게 치면 가까운 국밥이 앞선다
    assert near(e)["places"][0]["name"] == "시청국밥"


def test_best_uses_one_payment_and_respects_solo_cap_min(env):
    _, e, _ = env
    D = dict(id=1, title="행사", kind="pct", value=10, max_off=0, min_pay=0, solo=0, need="")
    P = lambda k, pct, cap=0, left=None, mn=0: dict(id=k, name=k, kind=k, pct=pct, cap=cap, left=left, min_pay=mn)      # noqa: E731
    r = e.best(10000, [D], [P("region", 9, 27000, 27000), P("card", 5), P("member", 10)])
    assert (r["paid"], r["back"], r["net"], r["pay"]) == (8100, 729, 7371, "region")          # 카드와 지역화폐를 겹쳐 더하지 않는다
    r = e.best(10000, [dict(D, solo=1, value=5)], [P("member", 20)])
    assert r["net"] == 8000                                                                  # 같이 못 쓰는 행사보다 멤버십이 낫다
    assert e.best(10000, [], [P("region", 9, 27000, 300)])["back"] == 300                       # 남은 한도까지만
    assert e.best(10000, [dict(D, min_pay=20000)], [])["net"] == 10000
    assert e.best(30000, [dict(D, value=50, max_off=5000)], [])["net"] == 25000
    assert e.best(5000, [dict(D, kind="won", value=9000)], [])["net"] == 0


def test_region_pay_only_in_its_region_and_until_used_up(env):
    _, e, box = env
    e.good_file(CSV.encode())
    e.save_pay({"name": "동네화폐", "kind": "region", "region": "서울", "pct": 10, "cap": 1000})
    g = by(near(e), "시청국밥")
    assert g["back"] == 800 and all("여민전" not in x["name"] for x in g["lines"])            # 다른 지역 화폐는 들어오지 않는다
    pid = next(p["id"] for p in e.pays() if p["name"] == "동네화폐")
    e.ate({"pid": g["pid"], "menu": "국밥", "price": 8000, "paid": 8000, "back": 800, "pay": pid})
    assert by(near(e), "시청국밥")["back"] == 200
    e.save_pay({"id": pid, "empty": True})
    assert by(near(e), "시청국밥")["back"] == 0
    e.now = lambda: datetime(2027, 1, 4, 12, 10)
    assert by(near(e), "시청국밥")["back"] == 800 and all(p["old"] for p in e.pays())         # 달이 바뀌면 다시, 해가 바뀌면 확인 표시
    e.note({"pid": g["pid"], "noregion": True})
    assert by(near(e), "시청국밥")["back"] == 0


def test_deal_windows(env):
    _, e, _ = env
    base = {"target": "버거킹", "kind": "pct", "value": 20}
    e.save_deal(dict(base, days="1"))
    e.save_deal(dict(base, t0="14:00", t1="17:00"))
    e.save_deal(dict(base, d1="2026-12-27"))
    e.save_deal(dict(base, d0="2027-01-01"))
    e.save_deal(dict(base, way="out"))
    b = by(near(e), "버거킹")
    assert b["pct"] == 0 and len(b["deals"]) == 5 and by(near(e, way="out"), "버거킹")["pct"] == 20
    did = e.view()["deals"][-1]["id"]
    e.db.x("UPDATE eat_deals SET checked='2026-10-01', d0='', d1='', t0='', t1='', days='', way='any' WHERE id=?", (did,))
    assert by(near(e), "버거킹")["pct"] == 0                                                  # 오래 확인 안 한 할인은 빠진다
    e.recheck(did)
    assert by(near(e), "버거킹")["pct"] == 20
    for bad in ({"value": 0}, {"value": 120}, {"target": "가"}, {"d0": "2026-12-31", "d1": "2026-12-01"}, {"url": "javascript:alert(1)"}, {"t0": "25:00"}):
        with pytest.raises(ValueError):
            e.save_deal(dict(base, **bad))


@pytest.mark.parametrize("text,want", [
    ("버거킹, 와퍼 30% 할인… 12월 28일~1월 3일 앱 쿠폰", dict(target="버거킹", kind="pct", value=30, d0="2026-12-28", d1="2027-01-03", need="앱 주문·쿠폰")),
    ("도미노피자 매주 수요일 포장 40% 할인", dict(target="도미노피자", kind="pct", value=40, days="2", way="out")),
    ("맘스터치 3천원 할인 쿠폰, 1만 5천원 이상", dict(kind="won", value=3000)),
    ("점심특가 8,900원에 평일 오전 11시~오후 2시", dict(kind="price", value=8900, days="01234", t0="11:00", t1="14:00")),
    ("롯데리아 31일까지 반값", dict(target="롯데리아", kind="pct", value=50, d1="2026-12-31")),
    ("BBQ 2026.12.20 ~ 2026.12.31 20% 할인, 2만원 이상 최대 5,000원", dict(target="BBQ", value=20, d0="2026-12-20", d1="2026-12-31", min_pay=20000, max_off=5000)),
    ("오늘 날씨가 좋다", dict(kind="", value=0, target="")),
])
def test_parse_deal(text, want):
    r = E.parse_deal(text, date(2026, 12, 28))
    assert {k: r[k] for k in want} == want


def test_open_state():
    mon, sun, night = datetime(2026, 12, 28, 12, 0), datetime(2026, 12, 27, 12, 0), datetime(2026, 12, 28, 1, 0)
    assert E.open_state("Mo-Fr 10:00-20:00; Sa off", mon) == "open" and E.open_state("Mo-Fr 10:00-20:00", sun) == ""
    assert E.open_state("11:00-21:00; Mo off", mon) == "closed" and E.open_state("Mo-Su 18:00-02:00", night) == "open"
    assert E.open_state("24/7", mon) == "open" and E.open_state("Mo-Fr sunrise-sunset", mon) == "" and E.open_state("", mon) == ""


def test_merge_sbiz_and_osm_and_cache(env):
    _, e, box = env
    e.save_cfg({"key": "abc%2Bdef%3D%3D"})
    d = near(e)
    assert sum(p["name"] == "시청국밥" for p in d["places"]) == 1 and by(d, "시청국밥")["pid"] == "sB1"
    assert next(kw for u, kw in box["calls"] if u == E.SBIZ)["params"]["serviceKey"] == "abc+def=="
    n = len(box["calls"])
    near(e)
    assert len(box["calls"]) == n                                                          # 같은 자리는 다시 받지 않는다
    assert "abc" not in json.dumps(e.view(), ensure_ascii=False)


def test_location_is_blurred_and_not_stored(env):
    _, e, box = env
    e.near({"lat": 37.56631234, "lon": 126.97791234, "r": 500})
    sent = json.dumps([[u, str(kw)] for u, kw in box["calls"]])
    assert "37.5663" not in sent and "37.566" in sent
    assert all("37.5663" not in str(r) for r in e.db.q("SELECT * FROM eat_areas"))


def test_outage_is_told_and_not_hammered(env):
    _, e, box = env
    box["up"] = False
    d = near(e)
    assert d["places"] == [] and "받지 못했어요" in d["say"][0]
    n = len(box["calls"])
    assert near(e)["say"] and len(box["calls"]) == n
    with pytest.raises(ValueError):
        e.near({"lat": 10, "lon": 10})


def test_guess_needs_three_known_prices(env):
    _, e, box = env
    box["osm"] = [(f"밥집{i}", 0.0005 * (i + 1), {"cuisine": "korean"}) for i in range(4)]
    near(e)
    for i, v in ((0, 8000), (1, 9000)):
        e.menu({"pid": f"on{i}", "menu": "백반", "price": v})
    assert by(near(e), "밥집3")["price"] is None
    e.menu({"pid": "on2", "menu": "백반", "price": 10000})
    p = by(near(e), "밥집3")
    assert p["price"] == 9000 and p["psrc"] == "guess" and near(e)["places"][-1]["name"] == "밥집3"
    e.note({"pid": "on0", "hide": True})
    d = near(e)
    assert d["hidden"] == 1 and all(x["name"] != "밥집0" for x in d["places"])


def test_ate_ledger_once(env):
    rt, e, _ = env
    near(e)
    d = {"pid": "on0", "menu": "국밥", "price": 9000, "paid": 8000, "back": 500, "ledger": True}
    assert e.ate(d)["ledger"] and e.ate(d)["dup"]
    assert len(rt.db.q("SELECT * FROM transactions")) == 1
    v = e.view()
    assert v["month"] == {"n": 2, "saved": 3000, "net": 15000} and e.brief()["saved"] == 3000
    with pytest.raises(ValueError):
        e.ate({"pid": "on0", "paid": 1000, "back": 2000})


def test_news_candidates_wait_for_me(env):
    rt, e, box = env
    rt.settings.update({"naver": {"client_id": "i", "client_secret": "s"}})
    near(e)
    ok = {"title": "<b>버거킹</b>, 와퍼 30% 할인", "description": "12월 31일까지", "pubDate": "Mon, 28 Dec 2026 09:00:00 +0900", "originallink": "https://example.com/a"}
    box["news"] = [ok, dict(ok, title="버거킹 매출 30% 할인 효과"), dict(ok, pubDate="Sun, 01 Nov 2026 09:00:00 +0900"), dict(ok, title="동네 소식 30% 할인")]
    v = e.scan(True)
    assert len(v["cands"]) == 1 and v["cands"][0]["d1"] == "2026-12-31" and by(near(e), "버거킹")["pct"] == 0
    assert sum("news" in u for u, _ in box["calls"]) <= E.SCAN_CALLS
    c = v["cands"][0]
    assert e.save_deal(c)["cands"] == [] and by(near(e), "버거킹")["pct"] == 30
    e.del_deal(c["id"])
    assert e.scan(True)["cands"] == []                                                      # 버린 소식은 다시 올라오지 않는다
    e.scan(True)
    with pytest.raises(ValueError):
        e.scan(True)


def test_http_routes(env):
    from moa.app import create_app
    rt, e, _ = env
    c = create_app(rt).test_client()
    r = c.get("/")
    assert "geolocation=(self)" in r.headers.get("Permissions-Policy", "")
    assert c.post("/api/eat/near", json={"lat": LAT, "lon": LON}).status_code in (200, 401)


def test_tile_cached(env):
    _, e, box = env
    assert e.tile(16, 55883, 25379)[:4] == b"\x89PNG" and e.tile(16, 55883, 25379)
    assert sum("tile" in u for u, _ in box["calls"]) == 1 and e.tile(3, 1, 1) is None


def test_region_is_not_a_street_name():
    assert E.in_region("세종", "세종특별자치시 어디로 1") and E.in_region("세종", "세종") and E.in_region("경산", "경상북도 경산시 어디")
    assert not E.in_region("세종", "서울특별시 중구 세종대로 110") and not E.in_region("", "서울")


def test_event_price_is_its_own_menu(env):
    """행사 가격(와퍼 6,900원)은 그 메뉴의 값이지, 다른 메뉴를 그 값에 준다는 뜻이 아니다."""
    _, e, _ = env
    near(e)
    e.menu({"pid": "on1", "menu": "세트", "price": 18000})
    e.save_deal({"target": "버거킹", "kind": "price", "value": 6900, "title": "와퍼 행사"})
    b = by(near(e), "버거킹")
    assert (b["price"], b["net"], b["menu"], b["psrc"]) == (6900, 6900, "와퍼 행사", "deal")
    e.save_deal({"target": "버거킹", "kind": "price", "value": 1500, "title": "커피 행사"})     # 한 끼가 아닌 값은 순위에 쓰지 않는다
    assert by(near(e), "버거킹")["net"] == 6900
