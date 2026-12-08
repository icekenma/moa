"""수집: 갈래별 주소·거르기, 새 항목·가격 변동, 자동 실행(하루 한 번), 엑셀, API."""
import io
import json
import os
import subprocess
import shutil
import sys
import zipfile
from datetime import datetime

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from moa import gather as G  # noqa: E402
from moa.app import create_app  # noqa: E402
from moa.db import DB  # noqa: E402
from moa.egolite import EgoLite  # noqa: E402
from moa.runtime import Runtime  # noqa: E402


@pytest.fixture
def env(tmp_path):
    rt = Runtime(DB(":memory:"), start_thread=False, data_dir=str(tmp_path))
    ego = rt.blog.ego
    ego.sync = True
    box = {"pages": {}, "ran": []}

    def runner(js, timeout):
        box["ran"].append(js)
        D = json.loads(js.split("const D = ", 1)[1].split(";\n", 1)[0])
        out = []
        for p in D["pages"]:
            hit = next((v for k, v in box["pages"].items() if k in p["url"]), None)
            out.append(dict({"url": p["url"], "ok": hit is not None}, **(hit or {})))
        return "@@EGO@@" + json.dumps({"pages": out})
    ego.runner = runner
    return rt, box


def test_price_job_filters_tracks_new_and_changes(env):
    rt, box = env
    g = rt.gather
    jid = g.add({"kind": "price", "name": "", "cfg": {"query": "캐논 5D Mark2", "sites": ["bunjang", "danawa"], "skip": "삽니다, 케이스", "min": 100000},
                 "sched": {"mode": "off"}})["id"]
    job = g._job(jid)
    assert job["name"] == "캐논 5D Mark2" and [p["src"] for p in g.pages(job)] == ["번개장터", "다나와(신품)"]
    assert "%EC%BA%90%EB%85%BC" in g.pages(job)[0]["url"]
    box["pages"]["bunjang"] = {"items": [
        {"title": "캐논 5D Mark2 바디 상태 좋음", "price": 350000, "link": "https://m.bunjang.co.kr/products/1"},
        {"title": "캐논 5D Mark2 삽니다", "price": 300000, "link": "https://m.bunjang.co.kr/products/2"},
        {"title": "니콘 D700", "price": 400000, "link": "https://m.bunjang.co.kr/products/3"},
        {"title": "캐논 5D Mark2 배터리", "price": 15000, "link": "https://m.bunjang.co.kr/products/4"}]}
    box["pages"]["danawa"] = {"wall": True, "items": []}
    g.run(jid)
    v = g.rows(jid)
    assert [r["title"] for r in v["rows"]] == ["캐논 5D Mark2 바디 상태 좋음"] and v["rows"][0]["_new"]
    last = v["job"]["last"]
    assert last["state"] == "ok" and last["new_n"] == 1 and last["stat"]["med"] == 350000 and "사람 확인" in last["msg"]
    # 다시 모으면: 같은 글은 새 항목이 아니고, 값이 바뀌면 이전 가격을 남긴다
    box["pages"]["bunjang"]["items"][0]["price"] = 320000
    box["pages"]["bunjang"]["items"].append({"title": "캐논 5D Mark2 풀박스", "price": 420000, "link": "https://m.bunjang.co.kr/products/9"})
    g.run(jid)
    v = g.rows(jid, sort="price")
    assert [(r["price"], r["_new"], r.get("was")) for r in v["rows"]] == [(320000, False, 350000), (420000, True, None)]
    assert len(v["runs"]) == 2 and g.rows(jid, only_new=True)["match"] == 1
    assert g.view()["fresh"][0]["title"] == "캐논 5D Mark2 풀박스"
    assert "HARVEST" in box["ran"][-1] and ".click(" not in box["ran"][-1]          # 읽기만


def test_news_reviews_and_page_kinds(env):
    rt, box = env
    g = rt.gather
    n = g.add({"kind": "news", "cfg": {"query": "근로장려금 신청", "urls": "www.mois.go.kr/frt/bbs/list.do"}, "sched": {"mode": "daily", "time": "07:30"}})["id"]
    pg = g.pages(g._job(n))
    assert "where=news" in pg[0]["url"] and pg[1]["opt"]["mode"] == "auto" and pg[1]["url"].startswith("https://")
    box["pages"]["search.naver.com"] = {"items": [
        {"title": "근로장려금 반기 신청 15일 마감", "link": "https://www.yna.co.kr/view/1", "date": "3시간 전", "desc": "국세청은"},
        {"title": "뉴스 검색 도움말", "link": "https://help.naver.com/x", "date": "", "desc": ""},
        {"title": "프로야구 개막", "link": "https://sports.example.com/1", "date": "", "desc": ""}]}
    box["pages"]["mois.go.kr"] = {"how": "list", "items": [{"title": "2027년 지방세 감면 안내", "link": "https://www.mois.go.kr/v/9", "date": "2026.12.08", "desc": ""}]}
    g.run(n)
    rows = g.rows(n)["rows"]
    assert {r["title"] for r in rows} == {"근로장려금 반기 신청 15일 마감", "2027년 지방세 감면 안내"} and {r["src"] for r in rows} == {"yna.co.kr", "mois.go.kr"}

    r = g.add({"kind": "reviews", "cfg": {"query": "강남역 양꼬치"}})["id"]
    box["pages"]["search.naver.com"] = {"items": [
        {"title": "서울 강남역 양꼬치 다녀온 날", "link": "https://blog.naver.com/someone/223", "date": "2026.11.30.", "desc": "주차는 건물 지하"},
        {"title": "강남역 양꼬치 지도", "link": "https://map.naver.com/p/1", "date": "", "desc": ""}]}
    g.run(r)
    rows = g.rows(r)["rows"]
    assert len(rows) == 1 and rows[0]["src"] == "someone"

    p = g.add({"kind": "page", "name": "채용 공고", "cfg": {"urls": ["https://example.go.kr/list"]}})["id"]
    box["pages"]["example.go.kr"] = {"how": "table", "cols": ["번호", "제목", "마감"], "items": [
        {"c0": "12", "c1": "전산직 경력채용", "c2": "12.20", "link": "https://example.go.kr/v/12"}, {"c0": "11", "c1": "행정직", "c2": "12.18", "link": "https://example.go.kr/v/11"}]}
    g.run(p)
    v = g.rows(p, q="전산")
    assert v["cols"] == [["c0", "번호"], ["c1", "제목"], ["c2", "마감"]] and v["match"] == 1
    f = g.add({"kind": "page", "cfg": {"urls": ["https://example.go.kr/list"], "item": "ul.list > li", "fields": [{"name": "제목", "sel": "a"}, {"name": "날짜", "sel": ".date"}]}})["id"]
    assert g.cols_of(g._job(f)) == [["제목", "제목"], ["날짜", "날짜"]] and g.pages(g._job(f))[0]["opt"]["item"] == "ul.list > li"


def test_validation(env):
    g = env[0].gather
    for bad in ({"kind": "price", "cfg": {}}, {"kind": "page", "cfg": {"urls": []}}, {"kind": "x"}, {"kind": "news", "cfg": {}},
                {"kind": "page", "cfg": {"urls": ["https://claude.ai/new"]}}, {"kind": "page", "cfg": {"urls": [f"https://a{i}.com" for i in range(7)]}},
                {"kind": "news", "cfg": {"query": "a b"}, "sched": {"mode": "daily", "time": "7시"}}):
        with pytest.raises(ValueError):
            g.add(bad)


def test_schedule_runs_once_a_day_and_waits_for_ego(env, monkeypatch):
    rt, box = env
    g = rt.gather
    jid = g.add({"kind": "news", "cfg": {"query": "전기요금 인상"}, "sched": {"mode": "weekly", "time": "07:30", "dow": 1}})["id"]
    box["pages"]["search.naver.com"] = {"items": [{"title": "전기요금 인상 발표", "link": "https://news.example.com/1"}]}
    tue = datetime(2026, 12, 8, 7, 31)
    assert g.tick(datetime(2026, 12, 8, 7, 29)) is None and g.tick(datetime(2026, 12, 7, 9, 0)) is None      # 시각 전, 다른 요일
    monkeypatch.setattr(rt.blog.ego, "ready", lambda: False)
    assert g.tick(tue) is None and g._job(jid)["last_auto"] is None                                          # 꺼져 있으면 오늘 몫을 남겨 둔다
    monkeypatch.setattr(rt.blog.ego, "ready", lambda: True)
    assert g.tick(tue) is None                                                                              # 15분 안에는 다시 안 본다
    g._retry_at = 0
    assert g.tick(tue) == jid and g.tick(datetime(2026, 12, 8, 9, 0)) is None                               # 하루 한 번
    assert g.rows(jid)["runs"][0]["auto"] == 1 and g.brief()["jobs"] == 1
    g.save(jid, {"on": False})
    assert g.tick(datetime(2026, 12, 15, 8, 0)) is None and g._job(jid)["sched"]["mode"] == "weekly"


def test_failure_is_recorded_not_raised(env):
    rt, box = env
    g = rt.gather
    jid = g.add({"kind": "reviews", "cfg": {"query": "강남역 국밥"}})["id"]
    rt.blog.ego.runner = lambda js, t: "@@EGO@@" + json.dumps({"error": "Ego Lite 창이 닫혔어요"})
    g.run(jid)
    v = g.view()["jobs"][0]
    assert v["last"]["state"] == "fail" and "닫혔" in v["last"]["msg"] and not v["running"]


def test_xlsx_and_api(env):
    rt, box = env
    c = create_app(rt).test_client()
    r = c.post("/api/gather/job", json={"kind": "price", "cfg": {"query": "NX300", "sites": ["joongna"]}})
    jid = r.get_json()["id"]
    assert c.post("/api/gather/job", json={"kind": "price", "cfg": {}}).status_code == 400
    box["pages"]["joongna"] = {"items": [{"title": "삼성 NX300 <렌즈 포함> & 가방", "price": 180000, "link": "https://web.joongna.com/product/1"}]}
    assert c.post(f"/api/gather/job/{jid}/run").status_code == 200
    v = c.get(f"/api/gather/job/{jid}/rows?sort=-price").get_json()
    assert v["rows"][0]["price"] == 180000 and c.get("/api/gather").get_json()["jobs"][0]["total"] == 1
    x = c.post(f"/api/gather/job/{jid}/xlsx", json={})
    assert x.status_code == 200 and "NX300" in x.headers["X-File-Name"]
    z = zipfile.ZipFile(io.BytesIO(x.data))
    sheet = z.read("xl/worksheets/sheet1.xml").decode()
    assert "&lt;렌즈 포함&gt; &amp; 가방" in sheet and "<v>180000</v>" in sheet
    try:
        import openpyxl
        ws = openpyxl.load_workbook(io.BytesIO(x.data)).active
        assert [c_.value for c_ in ws[1]][:3] == ["상품", "가격", "곳"] and ws["B2"].value == 180000
    except ImportError:
        pass
    assert c.get("/api/world").get_json()["apps"]["gather"]["jobs"] == 1
    assert c.put(f"/api/gather/job/{jid}", json={"name": "NX300 시세", "cfg": {"query": "NX300"}, "sched": {"mode": "daily", "time": "08:10"}}).get_json()["jobs"][0]["sched_text"] == "매일 08:10"
    assert c.delete(f"/api/gather/job/{jid}").get_json()["jobs"] == [] and c.get(f"/api/gather/job/{jid}/rows").status_code == 400


@pytest.mark.skipif(not shutil.which("node"), reason="node 없음")
def test_harvest_script_is_valid_module(tmp_path):
    ego = EgoLite(str(tmp_path), runner=lambda js, t: (open(tmp_path / "t.mjs", "w", encoding="utf-8").write(js), '@@EGO@@{"pages": []}')[1])
    ego.harvest([{"url": "https://example.com", "opt": {"mode": "auto"}}], G.HARVEST_JS)
    assert subprocess.run(["node", "--check", str(tmp_path / "t.mjs")], capture_output=True).returncode == 0


def _jpg(w=800, h=600):
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (w, h), (40, 90, 200)).save(b, "JPEG")
    return b.getvalue()


def test_topic_reads_body_and_keeps_photos(env, tmp_path):
    """주제 글·사진: 목록에서 찾은 새 글을 열어 본문과 사진을 보관하고, 다시 모을 때는 읽은 글을 또 열지 않는다."""
    rt, box = env
    g = rt.gather
    asked = []

    class R:
        def __init__(self, content, ok=True):
            self.content, self.ok = content, ok

    def http(method, url, **kw):
        asked.append((url, kw["headers"]["Referer"]))
        return R(_jpg(64, 64)) if "icon" in url else R(b"", False) if "blocked" in url else R(_jpg())
    g.http = http
    arts = {"m.blog.naver.com/cam1/11": {"ok": True, "title": "캐논 5D 클래식 색감 후기", "date": "2026-12-01T09:00:00+09:00", "site": "네이버 블로그",
                                          "text": "오래된 풀프레임의 색감을 다시 꺼내 봤다.\n" + "둘째 문단. " * 40,
                                          "imgs": [{"src": "https://postfiles.pstatic.net/a.jpg?type=w966", "alt": "샘플"}, {"src": "https://x.example.com/icon.png", "alt": ""},
                                                   {"src": "https://x.example.com/blocked.jpg", "alt": ""}, {"src": "http://192.168.0.10/in.jpg", "alt": ""}]},
            "news.example.com/a/1": {"ok": True, "wall": True, "text": "자동입력 방지", "imgs": []},
            "m.blog.naver.com/cam2/22": {"ok": True, "text": "짧음", "imgs": []}}
    real = rt.blog.ego.runner

    def runner(js, timeout):
        D = json.loads(js.split("const D = ", 1)[1].split(";\n", 1)[0])
        if "urls" in D:
            box["read"] = D["urls"]
            assert "ARTICLE" in js and ".click(" not in js
            return "@@EGO@@" + json.dumps({"pages": [dict({"url": u, "final": u}, **next((v for k, v in arts.items() if k in u), {"ok": False})) for u in D["urls"]]})
        return real(js, timeout)
    rt.blog.ego.runner = runner
    with pytest.raises(ValueError):
        g.add({"kind": "topic", "cfg": {}})
    jid = g.add({"kind": "topic", "cfg": {"query": "캐논 5D 색감", "per": 99, "imgs": 6}, "sched": {"mode": "daily", "time": "07:10"}})["id"]
    job = g._job(jid)
    assert job["cfg"]["per"] == G.PER_MAX and [p["type"] for p in g.pages(job)] == ["블로그", "뉴스"]
    box["pages"]["ssc=tab.blog"] = {"items": [{"title": "캐논 5D 클래식 색감 후기", "link": "https://blog.naver.com/cam1/11", "date": "", "desc": "색감"},
                                              {"title": "캐논 5D 색감 비교", "link": "https://blog.naver.com/cam2/22", "date": "", "desc": ""}]}
    box["pages"]["where=news"] = {"items": [{"title": "캐논 5D 색감 재조명", "link": "https://news.example.com/a/1", "date": "어제", "desc": "기사"}]}
    g.run(jid)
    assert "https://m.blog.naver.com/cam1/11" in box["read"] and len(box["read"]) == 3
    v = g.rows(jid)
    rows = {r["title"]: r for r in v["rows"]}
    a = rows["캐논 5D 클래식 색감 후기"]
    assert a["type"] == "블로그" and a["read"] and a["_n"] > 200 and len(a["_pics"]) == 1 and "body" not in a and a["date"] == "2026-12-01"
    assert not rows["캐논 5D 색감 재조명"].get("read") and v["tot"] == {"read": 1, "pics": 1} and "본문 1편·사진 1장" in v["job"]["last"]["msg"]
    assert all("192.168" not in u for u, _ in asked) and asked[0][1] == "https://m.blog.naver.com/cam1/11"       # 집 안 주소로는 요청하지 않는다
    full = g.row(jid, a["_id"])
    assert full["body"].startswith("오래된 풀프레임") and [bool(i.get("f")) for i in full["imgs"]] == [True, False, False]
    f = g.img_path(jid, full["imgs"][0]["f"])
    assert f and os.path.isfile(f) and g.img_path(jid, full["imgs"][0]["f"] + "_t") and g.img_path(jid, "../../x") is None
    from PIL import Image
    assert max(Image.open(g.img_path(jid, full["imgs"][0]["f"] + "_t")).size) <= G.THUMB_SIDE
    assert g.rows(jid, q="풀프레임")["match"] == 1                       # 본문에서도 찾는다
    # 다시 모으기: 읽은 글은 또 열지 않고, 짧게 읽힌 글과 (네이버가 아닌 사이트의) 사람 확인 화면이 뜬 글은 한 번 더만 본다
    g.run(jid)
    assert sorted(box["read"]) == ["https://m.blog.naver.com/cam2/22", "https://news.example.com/a/1"]
    box["read"] = None
    g.run(jid)
    assert box["read"] is None and g.row(jid, a["_id"])["body"].startswith("오래된")
    c = create_app(rt).test_client()
    assert c.get(f"/api/gather/job/{jid}/img/{full['imgs'][0]['f']}_t").mimetype == "image/jpeg" and c.get(f"/api/gather/job/{jid}/img/zz").status_code == 404
    assert c.get(f"/api/gather/job/{jid}/row/{a['_id']}").get_json()["job"]["name"] == "캐논 5D 색감"
    z = zipfile.ZipFile(io.BytesIO(c.post(f"/api/gather/job/{jid}/xlsx", json={}).data)).read("xl/worksheets/sheet1.xml").decode()
    assert "오래된 풀프레임" in z and "postfiles.pstatic.net" in z
    g.remove(jid)
    assert not os.path.isfile(f)


@pytest.mark.skipif(not shutil.which("node"), reason="node 없음")
def test_article_script_is_valid_module(tmp_path):
    ego = EgoLite(str(tmp_path), runner=lambda js, t: (open(tmp_path / "a.mjs", "w", encoding="utf-8").write(js), '@@EGO@@{"pages": []}')[1])
    ego.read_articles(["https://example.com/a"], G.ARTICLE_JS, {"imgs": 8})
    assert subprocess.run(["node", "--check", str(tmp_path / "a.mjs")], capture_output=True).returncode == 0


# ---------- 자동수집 ----------
from urllib.parse import unquote  # noqa: E402

from moa import gather_auto as GA  # noqa: E402
from moa import gather_cats as CATS  # noqa: E402


def test_category_table_is_three_levels_and_regions_resolve():
    t = CATS.tree()
    assert len(t["sectors"]) >= 8 and len(t["regions"]) == 17
    for s in t["sectors"]:
        assert len(s["groups"]) >= 3 and all(len(g["items"]) >= 2 for g in s["groups"])          # 분야 → 갈래 → 세부
        keys = [f"{g['id']}/{n}" for g in s["groups"] for n in g["items"]]
        assert len(keys) == len(set(keys)) and all(CATS.leaf(CATS.sector(s["id"]), k) for k in keys)
    food = CATS.sector("food")
    assert CATS.leaf(food, "korean/불고기")["q"] == "불고기" and CATS.leaf(food, "chinese/짜장면·짬뽕")["q"] == "중국집" and CATS.leaf(food, "korean/없는것") is None
    r = CATS.region({"sido": "서울", "sub": "강남구"})
    assert (r["term"], r["short"]) == ("서울 강남구", "강남") and "서울" in r["hits"]
    assert CATS.region({"sido": "부산", "sub": "중구"})["short"] == "부산 중구"                      # 이름만으로 한 곳이 안 정해지는 지역
    assert CATS.region({"sido": "서울", "sub": "성수동"})["custom"] and CATS.region({"sido": "없는도", "sub": "x"}) is None


def test_store_match_needs_name_and_place():
    hits = ["강남", "강남구", "서울"]
    assert GA.match_store({"title": "강남 불향 다녀옴", "desc": ""}, "불향", hits)
    assert not GA.match_store({"title": "부산 불향 후기", "desc": ""}, "불향", hits)                 # 다른 지역의 같은 이름
    assert not GA.match_store({"title": "강남 고기집 추천", "desc": ""}, "불향", hits)
    assert GA.match_store({"title": "한우불고기집 강남점 점심", "desc": ""}, "한우불고기집 강남점", [])
    assert GA.match_store({"title": "명륜진사갈비본가 후기", "desc": ""}, "명륜진사갈비본가", [])     # 긴 이름은 그 자체로 특정


@pytest.fixture
def auto_env(env):
    rt, box = env
    g = rt.gather

    class R:
        def __init__(self, content):
            self.content, self.ok = content, True
    g.http = lambda method, url, **kw: R(_jpg())
    box.update(stores={}, posts={}, wall=None, opened=[], scripts=[])

    def runner(js, timeout):
        box["scripts"].append(js)
        D = json.loads(js.split("const D = ", 1)[1].split(";\n", 1)[0])
        assert ".click(" not in js and "fill(" not in js
        if "urls" in D:
            box["opened"] += D["urls"]
            return "@@EGO@@" + json.dumps({"pages": [{"url": u, "final": u, "ok": True, "text": "가게 글 본문입니다. " * 20, "date": "2026-12-01",
                                                      "imgs": [{"src": f"https://img.example.com/{i}.jpg", "alt": ""} for i in range(2)]} for u in D["urls"]]})
        out = []
        for p in D["pages"]:
            q = unquote(p["url"].split("query=", 1)[1])
            if "place.naver.com" in p["url"]:
                assert "__APOLLO_STATE__" in js and p["opt"]["max"] == 3
                out.append({"url": p["url"], "ok": True, "wall": box["wall"] == "stores", "stores": [] if box["wall"] == "stores" else box["stores"].get(q, [])})
            else:
                out.append({"url": p["url"], "ok": True, "wall": box["wall"] == "posts", "items": [] if box["wall"] == "posts" else box["posts"].get(q, [])})
        return "@@EGO@@" + json.dumps({"pages": out})
    rt.blog.ego.runner = runner
    return rt, box


def _post(i, title, desc="", host="blog.naver.com"):
    return {"title": title, "link": f"https://{host}/user{i}/{1000 + i}", "date": "2026.12.0%d." % (i % 9 + 1), "desc": desc}


def test_auto_plan_finds_stores_then_posts_and_photos(auto_env, monkeypatch):
    rt, box = auto_env
    g, a = rt.gather, rt.gather.auto
    for bad in ({"cfg": {"sector": "food", "picks": []}}, {"cfg": {"sector": "food", "picks": ["korean/불고기"], "regions": []}},
                {"cfg": {"sector": "food", "picks": ["korean/불고기"], "regions": [{"sido": "달나라", "sub": "x"}]}}, {"cfg": {"sector": "x", "picks": ["a/b"]}},
                {"cfg": {"sector": "food", "picks": [f"korean/{n}" for n in CATS.tree()["sectors"][0]["groups"][0]["items"]], "regions": [{"sido": "서울", "sub": s} for s in ("강남구", "서초구", "송파구")]}}):
        with pytest.raises(ValueError):
            g.add(dict(bad, kind="auto"))
    jid = g.add({"kind": "auto", "cfg": {"sector": "food", "picks": ["korean/불고기", "korean/갈비", "korean/불고기"], "regions": [{"sido": "서울", "sub": "강남구"}],
                                         "per": 2, "stores": 3, "imgs": 99, "every": 12}})["id"]
    job = g._job(jid)
    assert job["name"] == "서울 강남구 불고기 외 1개" and job["cfg"]["imgs"] == 12 and job["cfg"]["picks"] == ["korean/불고기", "korean/갈비"]
    tg = a.targets(job)
    assert [t["place_q"] for t in tg] == ["서울 강남구 불고기", "서울 강남구 갈비"] and tg[1]["topic_q"] == "강남 갈비 맛집"
    box["stores"]["서울 강남구 불고기"] = [{"id": "111111", "name": "한우불고기집 강남점", "cat": "한식", "addr": "서울 강남구 테헤란로 1", "visit": 320, "blog": 55},
                                           {"id": "222222", "name": "불향", "cat": "소고기구이", "addr": "서울 강남구 역삼로 2"}, {"id": "333333", "name": "고기명가본점", "cat": "한식"},
                                           {"id": "444444", "name": "넷째집"}]
    box["posts"]["강남 한우불고기집 강남점"] = [_post(1, "한우불고기집 강남점 점심 특선"), _post(2, "한우불고기집 강남점 주차 정리", "강남역 근처"), _post(3, "한우불고기집 강남점 세 번째 글"),
                                               _post(4, "한우불고기집 강남점 카페 글", host="cafe.naver.com")]
    box["posts"]["강남 불향"] = [_post(5, "강남 불향 불고기 정식"), _post(6, "부산 불향 후기"), _post(7, "불향 좋은 고기집 추천")]
    box["posts"]["강남 고기명가본점"] = []
    assert a.due(job) is True
    g.run(jid)
    v = g.rows(jid)
    last = v["job"]["last"]
    assert last["stat"] == {"lists": 5, "stores": 3, "posts": 3, "opened": 3, "read": 3, "pics": 6} and "매장 3곳 찾음" in last["msg"] and "본문 3편·사진 6장" in last["msg"]
    titles = {r["title"]: r for r in v["rows"]}
    assert set(titles) == {"한우불고기집 강남점 점심 특선", "한우불고기집 강남점 주차 정리", "강남 불향 불고기 정식"}           # 매장당 2편, 다른 지역·카페 글은 뺌
    one = titles["강남 불향 불고기 정식"]
    assert one["store"] == "불향" and one["target"] == "서울 강남구 불고기" and one["read"] and len(one["_pics"]) == 2 and "body" not in one
    d = a.detail(jid)
    t0, t1 = d["targets"]
    assert [s["name"] for s in t0["stores"]] == ["한우불고기집 강남점", "불향", "고기명가본점"] and t0["stores"][0]["posts"] == 2 and t0["stores"][0]["thumbs"] and t0["found"]
    assert not t1["found"] and t1["stores"] == [] and t0["pics"] == 6
    sid = t0["stores"][1]["id"]
    assert g.rows(jid, store=sid)["match"] == 1 and g.rows(jid, tkey=t1["key"])["match"] == 0
    pr = d["job"]["auto"]
    assert (pr["targets"], pr["found"], pr["stores"], pr["posts"], pr["read"], pr["pics"]) == (2, 1, 3, 3, 3, 6) and pr["today"]["reads"] == 3 and pr["mb"] > 0
    # 한 바퀴 더: 갈비는 가게를 또 못 찾으면 '지역 + 세부' 글만 모은다
    job = g._job(jid)
    assert a.due(job) is False                                                                  # 주기(12시간) 안
    box["posts"]["강남 갈비 맛집"] = [_post(8, "강남 갈비 맛집 세 곳 비교"), _post(9, "제주 흑돼지")]
    g.run(jid)
    d = a.detail(jid)
    t1 = d["targets"][1]
    assert t1["found"] and [s["kind"] for s in t1["stores"]] == ["topic"] and t1["posts"] == 1 and "글만 모음" in d["job"]["last"]["msg"]
    assert g.rows(jid, tkey=t1["key"])["rows"][0]["store"] == ""
    with pytest.raises(ValueError):
        g.run(jid)                                                                              # 더 모을 것이 없다
    job = g._job(jid)
    later = datetime.now() + GA.timedelta(hours=13)
    assert a.due(job, later) is False and a.due(job, datetime.now() + GA.timedelta(days=11)) is True       # 가게 글은 열흘 뒤에 다시 찾는다
    # 하루 몫
    monkeypatch.setattr(GA, "DAY_READS", 4)
    assert a.left_today()[1] == 0 and a.due(job, datetime.now() + GA.timedelta(days=11, hours=0)) in (True, False)
    with pytest.raises(ValueError, match="오늘 자동수집 몫"):
        a.check(job)
    c = create_app(rt).test_client()
    assert len(c.get("/api/gather/auto/cats").get_json()["sectors"]) >= 8 and c.get(f"/api/gather/job/{jid}/auto").get_json()["targets"][0]["label"] == "서울 강남구 불고기"
    assert c.get(f"/api/gather/job/{jid}/rows?store={sid}").get_json()["match"] == 1
    z = zipfile.ZipFile(io.BytesIO(c.post(f"/api/gather/job/{jid}/xlsx", json={}).data)).read("xl/worksheets/sheet1.xml").decode()
    assert "불향" in z and "서울 강남구 불고기" in z and "가게 글 본문입니다" in z
    f = g.img_path(jid, g.row(jid, one["_id"])["imgs"][0]["f"])
    g.remove(jid)
    assert not os.path.isfile(f) and not rt.db.q("SELECT 1 FROM ga_stores") and not rt.db.q("SELECT 1 FROM ga_targets")


def test_auto_wall_holds_and_topic_sector_rotates(auto_env):
    rt, box = auto_env
    g, a = rt.gather, rt.gather.auto
    jid = g.add({"kind": "auto", "cfg": {"sector": "food", "picks": ["japanese/초밥"], "regions": [{"sido": "부산", "sub": "해운대구"}], "stores": 3}})["id"]
    box["wall"] = "stores"
    g.run(jid)
    job = g._job(jid)
    v = g.view()["jobs"][0]
    assert v["last"]["state"] == "wall" and "12시간 쉼" in v["last"]["msg"] and v["auto"]["hold"] and a.due(job, datetime.now() + GA.timedelta(hours=11)) is False
    assert box["opened"] == [] and a.due(job, datetime.now() + GA.timedelta(hours=13)) is True          # 넘기지 않고 쉰 뒤 다시
    lg = a.log()
    w = lg["walls"][0]
    assert (w["stage"], w["host"], w["day_lists"], w["day_reads"], w["cyc_lists"], w["held"]) == ("매장 찾기", "pcmap.place.naver.com", 0, 0, 0, True)
    assert lg["summary"]["n"] == 1 and lg["days"][-1]["walls"] == 1 and lg["days"][-1]["lists"] == 1 and len(lg["days"]) == 14 and lg["caps"]["reads"] == 100
    # 주제 분야: 가게 단계 없이 세부마다 글을 찾는다. 한 바퀴에 검색 화면 6개까지
    cam_groups = CATS.tree()["sectors"][3]["groups"]
    picks = [f"{gr['id']}/{n}" for gr in (cam_groups[1], cam_groups[2], cam_groups[0], cam_groups[3]) for n in gr["items"]]
    names = picks
    box["wall"] = None
    cam = g.add({"kind": "auto", "cfg": {"sector": "camera", "picks": picks, "per": 1}})["id"]
    assert len(a.targets(g._job(cam))) == len(names) > GA.LISTS
    box["posts"]["소니 풀프레임 미러리스"] = [_post(11, "소니 풀프레임 미러리스 입문기"), _post(12, "소니 풀프레임 미러리스 둘째 글")]
    g.run(cam)
    last = g.view()["jobs"][0]["last"]
    assert last["stat"]["lists"] == GA.LISTS and last["stat"]["posts"] == 1 and last["stat"]["read"] == 1
    assert sum(1 for s in rt.db.q("SELECT searched_ts FROM ga_stores WHERE job_id=?", (cam,)) if s["searched_ts"]) == GA.LISTS
    assert g.rows(cam)["rows"][0]["target"] == "소니 풀프레임" and a.has_work(g._job(cam))                # 남은 세부는 다음 바퀴에


@pytest.mark.skipif(not shutil.which("node"), reason="node 없음")
def test_stores_script_is_valid_module(tmp_path):
    ego = EgoLite(str(tmp_path), runner=lambda js, t: (open(tmp_path / "s.mjs", "w", encoding="utf-8").write(js), '@@EGO@@{"pages": []}')[1])
    ego.harvest([{"url": "https://pcmap.place.naver.com/restaurant/list?query=x", "opt": {"max": 8}}], GA.STORES_JS)
    assert subprocess.run(["node", "--check", str(tmp_path / "s.mjs")], capture_output=True).returncode == 0


def test_whole_province_is_one_target_and_cycle_uses_all_its_screens(auto_env):
    """시·도 전체는 대상 하나다. 대상이 여럿이면 한 바퀴의 화면 몫(6)이 남지 않게 가게 찾기와 글 찾기를 나눠 쓴다."""
    rt, box = auto_env
    g, a = rt.gather, rt.gather.auto
    r = CATS.region({"sido": "세종", "sub": "전체"})
    assert (r["label"], r["term"], r["short"], r["hits"]) == ("세종", "세종", "세종", ["세종"])
    one = g.add({"kind": "auto", "cfg": {"sector": "food", "picks": ["korean/삼겹살"], "regions": [{"sido": "세종", "sub": "전체"}], "stores": 3}})["id"]
    job = g._job(one)
    assert job["name"] == "세종 삼겹살" and [t["place_q"] for t in a.targets(job)] == ["세종 삼겹살"]
    g.remove(one)
    many = g.add({"kind": "auto", "cfg": {"sector": "food", "picks": ["korean/삼겹살"], "stores": 3, "per": 1,
                                         "regions": [{"sido": "세종", "sub": s} for s in ("고운동", "다정동", "대평동", "도담동", "보람동")]}})["id"]
    for t in a.targets(g._job(many)):
        box["stores"][t["place_q"]] = [{"id": "5%05d" % i, "name": f"{t['region'][-3:]}집{i}"} for i in range(3)]
    g.run(many)
    st = g.view()["jobs"][0]["last"]["stat"]
    assert st["lists"] == GA.LISTS and rt.db.one("SELECT COUNT(*) AS n FROM ga_targets WHERE job_id=? AND disc_ts IS NOT NULL", (many,))["n"] == 3      # 화면 12개 = 가게 찾기 3 + 글 찾기 9


def test_permission_prompts_are_denied_up_front_and_handoff_is_explained(tmp_path):
    """수집이 여는 사이트의 위치·알림 권한은 열기 전에 '거절'로 정한다. 그래도 Ego Lite가 사람에게 넘기면 무슨 일인지 알려 준다."""
    seen = []
    ego = EgoLite(str(tmp_path), runner=lambda js, t: (seen.append(js), '@@EGO@@{"pages": []}')[1])
    ego.harvest([{"url": "https://pcmap.place.naver.com/restaurant/list?query=x", "opt": {}}], GA.STORES_JS)
    ego.read_articles(["https://m.blog.naver.com/a/1"], G.ARTICLE_JS, {})
    for js in seen:
        assert "Browser.setPermission" in js and "'denied'" in js and "geolocation" in js and "granted" not in js and js.index("await deny(") < js.index("page.goto(")
    ego.runner = lambda js, t: "A browser permission prompt for location access has appeared.\nThe user now controls this task space. Wait for the user to handle the prompt."
    with pytest.raises(Exception, match="위치 권한"):
        ego.harvest([{"url": "https://pcmap.place.naver.com/restaurant/list?query=x", "opt": {}}], GA.STORES_JS)


def test_reads_stop_at_naver_wall_and_log_says_how_far_it_got(auto_env):
    """본문을 읽다 네이버가 사람 확인 화면을 띄우면 거기서 멈추고, 그날 몇 편째·그 바퀴 몇 번째였는지 적는다. 다른 사이트의 확인 화면은 적기만 한다."""
    rt, box = auto_env
    g, a = rt.gather, rt.gather.auto
    jid = g.add({"kind": "auto", "cfg": {"sector": "camera", "picks": ["mirrorless/소니 풀프레임", "lens/망원"], "per": 10}})["id"]
    box["posts"]["소니 풀프레임 미러리스"] = [_post(i, f"소니 풀프레임 미러리스 글 {i}", host="cam.tistory.com") for i in range(20, 30)]
    box["posts"]["망원렌즈"] = [_post(i, f"망원렌즈 후기 {i}") for i in range(40, 50)]
    real = rt.blog.ego.runner
    n = {"reads": 0}

    def runner(js, timeout):
        D = json.loads(js.split("const D = ", 1)[1].split(";\n", 1)[0])
        if "urls" not in D:
            return real(js, timeout)
        out = []
        for u in D["urls"]:
            n["reads"] += 1
            wall = n["reads"] == 4 and "tistory" in u or n["reads"] == 14                      # 4번째(다른 사이트)와 14번째(네이버)에서 사람 확인 화면
            out.append({"url": u, "final": u, "ok": True, "wall": bool(wall), "text": "" if wall else "본문 " * 60, "imgs": []})
        return "@@EGO@@" + json.dumps({"pages": out})
    rt.blog.ego.runner = runner
    g.run(jid)
    last = g.view()["jobs"][0]["last"]
    assert last["state"] == "wall" and last["stat"]["lists"] == 2 and last["stat"]["opened"] == 20 and n["reads"] == 20            # 10편씩 두 묶음, 둘째 묶음에서 멈춤
    lg = a.log()
    held = [w for w in lg["walls"] if w["held"]]
    other = [w for w in lg["walls"] if not w["held"]]
    assert len(other) == 1 and other[0]["host"] == "cam.tistory.com" and other[0]["cyc_reads"] == 3 and lg["summary"]["other"] == 1
    assert len(held) == 1 and (held[0]["stage"], held[0]["day_reads"], held[0]["cyc_reads"], held[0]["day_lists"]) == ("본문 읽기", 13, 13, 2)
    assert lg["summary"]["n"] == 1 and lg["summary"]["min_reads"] == 13 and lg["today"]["reads"] == 20 and lg["days"][-1]["reads"] == 20
    assert g._job(jid)["cols"]["hold"] and a.due(g._job(jid), datetime.now() + GA.timedelta(hours=7)) is False
    c = create_app(rt).test_client()
    assert c.get("/api/gather/auto/log").get_json()["summary"]["n"] == 1


def test_log_lists_runs_and_job_changes_split_by_auto(env):
    """v6.51 수집 로그: 모으기 한 번 한 번과 수집을 만들고·끄고·지운 일이 새것부터 보이고, 자동/직접으로 나뉜다."""
    rt, box = env
    g = rt.gather
    jid = g.add({"kind": "news", "cfg": {"query": "전기요금 인상"}, "sched": {"mode": "weekly", "time": "07:30", "dow": 1}})["id"]
    box["pages"]["search.naver.com"] = {"items": [{"title": "전기요금 인상 발표", "link": "https://news.example.com/1"}]}
    g._do(g._job(jid), True)
    g._do(g._job(jid), False)
    g.save(jid, {"on": False})
    L = g.log()
    acts = [(r["type"], r["act"], r["auto"]) for r in L["rows"]]
    assert ("event", "수집 만들기", False) in acts and ("event", "자동으로 모으기 끔", False) in acts
    runs = [r for r in L["rows"] if r["type"] == "run"]
    assert len(runs) == 2 and {r["auto"] for r in runs} == {True, False} and all(r["job"] == "전기요금 인상" and r["job_id"] == jid for r in runs)
    assert sum(r["new"] for r in runs) == 1 and L["today"]["auto"] == 1 and L["today"]["me"] == 3 and L["today"]["new"] == 1
    assert [r["auto"] for r in g.log(who="auto")["rows"]] == [True] and all(not r["auto"] for r in g.log(who="me")["rows"])
    assert g.log(before="2000-01-01T00:00:00")["rows"] == []
    g.remove(jid)
    L = g.log()
    assert L["rows"][0]["act"] == "수집 지우기" and L["rows"][0]["job"] == "전기요금 인상"
    c = create_app(rt).test_client()
    assert c.get("/api/gather/log?who=me").get_json()["rows"]


def test_polish_hide_find_copy_prevnext_and_stuck(env):
    """v6.52 수집 다듬기: 줄 빼기·되돌리기, 전체에서 찾기, 같은 설정으로 하나 더, 걸린 시간, 잇달아 실패 수, 멈춘 수집 풀기."""
    rt, box = env
    g = rt.gather
    jid = g.add({"kind": "news", "cfg": {"query": "전기요금 인상"}, "sched": {"mode": "off"}})["id"]
    box["pages"]["search.naver.com"] = {"items": [{"title": "전기요금 인상 발표", "link": "https://news.example.com/1"}, {"title": "전기요금 인상 반응", "link": "https://news.example.com/2"}]}
    g._do(g._job(jid), False)
    R = g.rows(jid)
    assert R["match"] == 2 and R["hidden"] == 0 and R["runs"][0]["ms"] is not None
    rid = R["rows"][0]["_id"]
    g.hide(jid, rid)
    R = g.rows(jid)
    assert R["match"] == 1 and R["hidden"] == 1 and all(f["row"] != rid for f in g.view()["fresh"])
    g._do(g._job(jid), False)                                   # 다시 모아도 뺀 줄은 새 항목으로 돌아오지 않는다
    assert g.rows(jid)["match"] == 1 and g.rows(jid)["runs"][0]["new_n"] == 0
    F = g.find("인상")
    assert len(F["rows"]) == 1 and F["rows"][0]["job"] == jid and "인상" in F["rows"][0]["hit"][F["rows"][0]["at"]:] and g.find("x")["rows"] == []
    assert g.unhide(jid)["n"] == 1 and g.rows(jid)["match"] == 2 and len(g.find("인상")["rows"]) == 2
    c = g.copy(jid)
    j2 = g._job(c["id"])
    assert j2["name"].endswith("복사") and j2["cfg"]["query"] == "전기요금 인상" and j2["sched"]["mode"] == "off"
    box["pages"]["search.naver.com"] = None
    b = next(j for j in g.view()["jobs"] if j["id"] == jid)
    assert b["streak"] == 0 and b["since"] is None and "rows" in g.view()["usage"]
    g.running[jid] = "2020-01-01T00:00:00"                      # 한 시간 넘게 안 끝난 수집은 풀어 주고 실패로 적는다
    g.tick(datetime(2026, 12, 9, 3, 0))
    assert jid not in g.running and g.rows(jid)["runs"][0]["state"] == "fail"
    assert next(j for j in g.view()["jobs"] if j["id"] == jid)["streak"] == 1 and g.log(bad=True)["rows"][0]["state"] == "fail"
    api = create_app(rt).test_client()
    assert api.get("/api/gather/find?q=인상").get_json()["rows"] and api.post(f"/api/gather/job/{jid}/row/{rid}/hide", json={"on": True}).get_json()["ok"]
