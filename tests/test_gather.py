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

    r = g.add({"kind": "reviews", "cfg": {"query": "나성동 양꼬치"}})["id"]
    box["pages"]["search.naver.com"] = {"items": [
        {"title": "세종 나성동 양꼬치 다녀온 날", "link": "https://blog.naver.com/someone/223", "date": "2026.11.30.", "desc": "주차는 건물 지하"},
        {"title": "나성동 양꼬치 지도", "link": "https://map.naver.com/p/1", "date": "", "desc": ""}]}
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
    jid = g.add({"kind": "reviews", "cfg": {"query": "나성동 국밥"}})["id"]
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
    # 다시 모으기: 읽은 글은 또 열지 않고, 짧게 읽힌 글은 한 번 더만, 사람 확인이 떴던 글은 다시 본다
    g.run(jid)
    assert sorted(box["read"]) == ["https://m.blog.naver.com/cam2/22", "https://news.example.com/a/1"]
    g.run(jid)
    assert box["read"] == ["https://news.example.com/a/1"] and g.row(jid, a["_id"])["body"].startswith("오래된")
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
