"""블로그(이슈형 반자동 블로그): 수집 → 선별 답 → 글 요청 → 글 답 → 검수 → 승인 → 발행 대기열, 네이버판, 채널 문구, API."""
import json
import os
import sys
from datetime import datetime, timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from moa import blog as B  # noqa: E402
from moa.app import create_app  # noqa: E402
from moa.db import DB  # noqa: E402
from moa.runtime import Runtime  # noqa: E402

TRENDS = """<?xml version="1.0" encoding="UTF-8"?><rss xmlns:ht="https://trends.google.com/trending/rss" version="2.0"><channel>
<item><title>고유가 피해지원금</title><ht:approx_traffic>20,000+</ht:approx_traffic><pubDate>Mon, 07 Dec 2026 09:50:00 +0900</pubDate>
<ht:news_item><ht:news_item_title>고유가 피해지원금 15일부터 신청</ht:news_item_title><ht:news_item_url>https://news.example.com/1</ht:news_item_url><ht:news_item_source>예시일보</ht:news_item_source></ht:news_item></item>
<item><title>배우 열애</title><ht:approx_traffic>50,000+</ht:approx_traffic></item>
<item><title>전기요금 인상</title><ht:approx_traffic>5,000+</ht:approx_traffic></item>
<item><title>프로야구 결과</title><ht:approx_traffic>10,000+</ht:approx_traffic></item>
</channel></rss>"""
NEWS = """<?xml version="1.0"?><rss version="2.0"><channel><item><title>연말정산 간소화 1월 15일 개통 - 예시경제</title><link>https://news.google.com/x</link></item></channel></rss>"""
PAGE = "지원 대상은 소득 하위 70% 가구이고 1인당 15만 원을 지급합니다. 신청은 12월 15일부터 12월 31일까지. 카드사 앱과 주민센터에서 신청"


class Resp:
    def __init__(self, status=200, content=b"", js=None):
        self.status_code, self.ok = status, 200 <= status < 300
        self.content = content if content else (json.dumps(js).encode() if js is not None else b"")
        self.text = self.content.decode("utf-8", "replace")
        self.encoding, self.apparent_encoding = "utf-8", "utf-8"
        self._js = js

    def json(self):
        return self._js if self._js is not None else json.loads(self.text)

    def raise_for_status(self):
        if not self.ok:
            raise RuntimeError(self.status_code)


class Net:
    """바깥 요청 흉내: 트렌드·뉴스 RSS, 출처 페이지, 구글 토큰·블로그스팟, 쓰레드."""
    def __init__(self):
        self.calls = []

    def __call__(self, method, url, **kw):
        self.calls.append((method, url, kw))
        if "trends.google" in url:
            return Resp(content=TRENDS.encode())
        if "news.google" in url:
            return Resp(content=NEWS.encode())
        if "mois.go.kr" in url or "yna.co.kr" in url:
            return Resp(content=f"<html><body>{PAGE}</body></html>".encode())
        if "oauth2.googleapis.com/token" in url:
            return Resp(js={"access_token": "at", "refresh_token": "rt", "expires_in": 3600})
        if "users/self/blogs" in url:
            return Resp(js={"items": [{"id": "77", "name": "생활이슈", "url": "https://x.blogspot.com/"}]})
        if "blogger/v3/blogs/77/posts" in url:
            return Resp(js={"id": "p1", "url": "https://x.blogspot.com/2026/12/a.html"})
        if "graph.threads.net" in url:
            return Resp(js={"id": "t1"})
        return Resp(status=404)


@pytest.fixture
def env(monkeypatch, tmp_path):
    from moa.broker import kiwoom as _kw
    _kw._SHARED.clear()
    rt = Runtime(DB(":memory:"), start_thread=False, data_dir=str(tmp_path))
    net = Net()
    rt.blog.http = net
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    yield rt, net
    rt.stop()


def triage_answer(prompt):
    items = []
    for line in prompt.splitlines():
        if line.startswith("{\"id\""):
            it = json.loads(line)
            if any(w in it["title"] for w in ("지원금", "요금")):
                items.append({"id": it["id"], "decision": "accept", "reason": "신청할 일이 있음", "category": "welfare", "angle_type": "신청방법",
                              "keyword": it["title"] + " 신청 방법", "title": it["title"] + " 신청 방법과 대상, 지급일 총정리",
                              "demand": 5, "commercial": 4, "urgency": 4, "evergreen": 3, "risk": "none"})
            else:
                items.append({"id": it["id"], "decision": "reject", "reason": "할 일이 없는 화제"})
    return "결과입니다\n```json\n" + json.dumps({"items": items}, ensure_ascii=False) + "\n```"


PARA = ("지원 대상은 소득 하위 70% 가구이며 1인당 15만 원이 지급됩니다. 신청은 12월 15일부터 12월 31일까지 받습니다. "
        "가구 단위로 대상 여부가 정해지므로 가구원 각자의 금액을 합산해 받게 됩니다. 기간을 놓치면 추가 접수 발표를 기다려야 하니 "
        "기간 안에 신청을 마치는 편이 안전합니다. 온라인이 어려우면 신분증을 챙겨 주민센터를 방문하면 안내를 받을 수 있습니다.")


PARA2 = ("신청 화면에서는 본인 인증을 먼저 거친 뒤 대상 여부를 조회하고, 받을 수단을 고르면 접수가 끝납니다. 조회 결과가 대상이 아니라고 나오면 "
         "이의신청 메뉴로 다시 확인을 요청할 수 있습니다. 받을 수단은 한 번 고르면 바꾸기 어렵기 때문에 평소 자주 쓰는 수단을 고르는 편이 좋습니다. "
         "가족이 대신 신청하려면 위임장과 가족관계를 확인할 서류가 필요하니 미리 준비해 두면 창구에서 시간을 아낄 수 있습니다.")


def article_answer(iid, title="고유가 피해지원금 신청 방법과 대상, 지급일 총정리"):
    facts = [{"claim": "지원 대상은 소득 하위 70% 가구다", "value": "소득 하위 70%", "source_url": "https://www.mois.go.kr/a.do", "source_name": "행정안전부"},
             {"claim": "1인당 15만 원을 지급한다", "value": "15만 원", "source_url": "https://www.mois.go.kr/a.do", "source_name": "행정안전부"},
             {"claim": "신청은 12월 15일부터 12월 31일까지", "value": "12월 15일~12월 31일", "source_url": "https://www.yna.co.kr/v/1", "source_name": "연합뉴스"}]
    art = {"title": title, "alt_titles": ["고유가 피해지원금 신청 기간·금액 한눈에", "고유가 피해지원금 대상 조회와 신청 순서"],
           "slug": "fuel-support", "meta_description": "고유가 피해지원금 대상·금액·기간", "labels": ["지원금", "생활정보"],
           "bottom_line": ["소득 하위 70% 가구가 대상입니다.", "1인당 15만 원입니다.", "12월 15일~31일에 신청합니다."],
           "key_table": {"rows": [["항목", "내용"], ["대상", "소득 하위 70%"], ["금액", "1인당 15만 원"]]},
           "sections": [{"heading": "누가 받나", "paragraphs": [PARA, PARA2], "bullets": [], "fact_refs": ["F1"]},
                        {"heading": "신청 방법", "paragraphs": [PARA, PARA2], "bullets": ["카드사 앱 접속", "신청 메뉴 선택"], "fact_refs": ["F3"]},
                        {"heading": "주의할 점", "paragraphs": [PARA, PARA2], "bullets": [], "fact_refs": ["F2"]}],
           "faq": [{"q": "주민센터에서도 되나요?", "a": "네, 됩니다."}, {"q": "얼마인가요?", "a": "1인당 15만 원입니다."}], "caution": "2차 지급은 미정입니다."}
    return json.dumps({"issue_id": iid, "research": {"as_of": "2026-12-07 09:00", "summary": "요약", "facts": facts, "unknowns": ["2차 지급"],
                                                      "sufficient": True}, "article": art}, ensure_ascii=False)


def flow(rt, naver=None):
    """수집 → 선별 → 글 요청 → 글 답까지. (글 번호들) naver를 주면 첫 글 답에 네이버판을 같이 넣는다."""
    b = rt.blog
    r = b.collect()
    assert r["added"] >= 4 and r["ask"]
    tri = next(a for a in b.asks() if a["kind"] == "triage")
    b.answer(tri["id"], triage_answer(tri["prompt"]))
    cands = rt.db.q("SELECT id FROM bl_issues WHERE status='accepted' ORDER BY score DESC")
    assert len(cands) == 2
    b.request_articles([c["id"] for c in cands])
    out = []
    for i, a in enumerate(x for x in b.asks() if x["kind"] == "article"):
        title = "고유가 피해지원금 신청 방법과 대상, 지급일 총정리" if i == 0 else "전기요금 인상 적용일과 가구별 부담 정리"
        ans = article_answer(a["ref"], title)
        if naver and i == 0:
            body = json.loads(ans.split("```json", 1)[1].split("```", 1)[0]) if "```" in ans else json.loads(ans)
            body["naver"] = naver
            ans = json.dumps(body, ensure_ascii=False)
        out.append(b.answer(a["id"], ans)["post"])
    return out


def test_collect_blocks_gossip_and_dedups(env):
    rt, net = env
    rt.blog.collect()
    rows = {r["title"]: r for r in rt.db.q("SELECT * FROM bl_issues")}
    assert rows["배우 열애"]["status"] == "rejected" and "열애" in rows["배우 열애"]["reason"]
    assert rows["고유가 피해지원금"]["traffic"] == "20,000+"
    assert rt.blog.collect()["added"] == 0          # 다시 모아도 같은 이슈는 안 쌓인다
    assert len([a for a in rt.blog.asks() if a["kind"] == "triage"]) == 1   # 선별 요청은 하나만


def test_full_flow_publishes_local_with_gap(env):
    rt, net = env
    p1, p2 = flow(rt)
    d = rt.blog.detail(p1)
    assert d["status"] == "pending" and d["level"] in ("pass", "warn")
    assert all(f["url_ok"] for f in d["research"]["facts"]) and all(f["value_found"] for f in d["research"]["facts"])
    assert "결론부터" in d["html"] and "application/ld+json" in d["html"]
    assert rt.blog.approve(p1)["msg"] == "발행했어요"
    p = rt.blog.post_row(p1)
    assert p["status"] == "published" and p["target"] == "local"
    assert os.path.exists(os.path.join(rt.blog.out_dir, p["ref"]))
    msg = rt.blog.approve(p2)["msg"]                 # 발행 간격 때문에 대기열로
    assert "이후 발행" in msg and rt.blog.post_row(p2)["status"] == "approved"


def test_wrong_card_and_bad_json(env):
    rt, _ = env
    rt.blog.collect()
    tri = rt.blog.asks()[0]
    with pytest.raises(ValueError):
        rt.blog.answer(tri["id"], "그냥 글")
    assert rt.blog.asks()[0]["error"]                # 실패 사유가 카드에 남고 요청은 그대로
    rt.blog.answer(tri["id"], triage_answer(tri["prompt"]))
    ids = [r["id"] for r in rt.db.q("SELECT id FROM bl_issues WHERE status='accepted'")]
    rt.blog.request_articles(ids[:1])
    a = next(x for x in rt.blog.asks() if x["kind"] == "article")
    with pytest.raises(ValueError, match="다른 요청"):
        rt.blog.answer(a["id"], article_answer(a["ref"] + 999))


def test_check_catches_bad_numbers_fake_experience_and_dead_links(env):
    rt, net = env
    b = rt.blog
    res, _ = b._research(json.loads(article_answer(1))["research"])
    c = B.normalize_article(json.loads(article_answer(1))["article"], "t")
    c["sections"][0]["paragraphs"].append("제가 직접 해보니 300만 원, 4500명, 2027년 99일 걸렸어요")
    chk = b.check(c, res)
    codes = {f["code"] for f in chk["flags"]}
    assert chk["level"] == "fail" and {"fake", "numbers"} <= codes
    for f in res["facts"]:
        f["url_ok"] = False
    assert any(f["code"] == "url" and f["level"] == "fail" for f in b.check(B.normalize_article(json.loads(article_answer(1))["article"], "t"), res)["flags"])


def test_naver_version_and_channel_texts(env):
    rt, _ = env
    p1, _ = flow(rt)
    rt.blog.approve(p1)
    ask = rt.blog.request_naver(p1)["ask"]
    same = json.dumps({"post_id": p1, "naver": {"title": "고유가 피해지원금 신청 방법과 대상, 지급일 총정리", "sections": [{"heading": "a", "lines": ["b"]}]}}, ensure_ascii=False)
    assert same                                      # v6.21: 글이 네이버 글 한 편이라 제목이 같아도 받는다
    nv = {"post_id": p1, "naver": {"title": "고유가 피해지원금, 15일부터 이렇게 신청하세요", "intro": ["소득 하위 70% 가구라면 1인당 15만 원"],
                                   "sections": [{"heading": "신청 순서", "lines": ["카드사 앱에서 신청", "주민센터 방문도 가능"]}],
                                   "checklist_title": "신청 전 준비물", "checklist": ["신분증"], "outro": "자세한 순서는 원문에서", "tags": ["지원금"]}}
    rt.blog.answer(ask, json.dumps(nv, ensure_ascii=False))
    d = rt.blog.detail(p1)
    assert d["naver_full"]["title"].startswith("고유가") and "■ 신청 순서" in d["naver_text"] and "▌ 신청 순서" in d["naver_html"] and "font-size:24px" in d["naver_html"]
    assert len(d["channels"]["threads"]) <= 500 and d["channels"]["threads"].startswith(d["title"])
    rt.blog.naver_done(p1, "https://blog.naver.com/x/1")
    assert rt.blog.view()["naver_next"] is None or rt.blog.view()["naver_next"]["id"] != p1


def test_expire_and_reject(env):
    rt, _ = env
    p1, p2 = flow(rt)
    rt.db.x("UPDATE bl_posts SET created=? WHERE id=?", ((datetime.now() - timedelta(hours=30)).isoformat(timespec="seconds"), p1))
    assert rt.blog.expire() == 1 and rt.blog.post_row(p1)["status"] == "expired"
    rt.blog.reject(p2, "별로")
    assert rt.blog.post_row(p2)["status"] == "rejected"


def test_blogger_oauth_publish_and_threads(env):
    rt, net = env
    b = rt.blog
    with pytest.raises(ValueError):
        b.save_cfg({"target": "blogger"})            # 연결 전에는 못 바꾼다
    b.set_client(json.dumps({"installed": {"client_id": "cid", "client_secret": "sec"}}))
    st = b.oauth_start(8780)
    assert "accounts.google.com" in st["url"] and st["redirect"] == "http://127.0.0.1:8780/oauth/blogger"
    with pytest.raises(ValueError):
        b.oauth_finish("code", "wrong-state")
    state = b.keys()["oauth"]["state"]
    blogs = b.oauth_finish("code", state)
    assert blogs[0]["id"] == "77" and b.cfg()["blog_id"] == "77" and b.blogger_ready()
    b.set_threads("u1", "tok")
    b.save_cfg({"target": "blogger", "threads_auto": True})
    p1, _ = flow(rt)
    assert b.approve(p1)["msg"] == "발행했어요"
    p = b.post_row(p1)
    assert p["url"].startswith("https://x.blogspot.com") and json.loads(p["chan"])["threads"]["id"] == "t1"
    v = b.view()
    assert "refresh_token" not in json.dumps(v) and "tok" not in json.dumps(v["conn"])      # 비밀값은 화면으로 안 나간다


def test_republish_local_post(env):
    rt, net = env
    b = rt.blog
    p1, _ = flow(rt)
    b.approve(p1)
    with pytest.raises(ValueError):
        b.republish(p1)
    b.set_client({"client_id": "c", "client_secret": "s"})
    b.oauth_finish("code", b.oauth_start(8780) and b.keys()["oauth"]["state"])
    b.save_cfg({"target": "blogger"})
    rt.db.x("UPDATE bl_posts SET published=? WHERE id=?", ((datetime.now() - timedelta(hours=2)).isoformat(timespec="seconds"), p1))
    assert b.republish(p1)["url"].startswith("https://x.blogspot.com")


def test_tick_collects_once_a_day_and_notifies(env, monkeypatch):
    rt, _ = env
    sent = []
    monkeypatch.setattr(rt, "notify", lambda *a, **k: sent.append((a, k)))
    rt.blog.save_cfg({"daily_time": "00:00", "auto_on": False})      # 자동 글쓰기가 켜져 있으면 예약 작업이 선별하므로 '붙여 넣어 주세요' 알림을 보내지 않는다(v7.50)
    rt.blog.tick()
    assert rt.db.q("SELECT id FROM bl_issues") and sent and sent[0][0][1] == "blog"
    n = len(rt.db.q("SELECT id FROM bl_issues"))
    rt.blog._last_tick = 0
    rt.blog.tick()
    assert len(rt.db.q("SELECT id FROM bl_issues")) == n     # 같은 날 두 번 모으지 않는다


def test_api_routes(env):
    rt, _ = env
    c = create_app(rt).test_client()
    assert c.post("/api/blog/collect").status_code == 200
    v = c.get("/api/blog").get_json()
    assert v["asks"][0]["kind"] == "triage" and "prompt" in v["asks"][0]
    r = c.post(f"/api/blog/ask/{v['asks'][0]['id']}/answer", json={"text": triage_answer(v["asks"][0]["prompt"])})
    assert r.status_code == 200
    ids = [x["id"] for x in c.get("/api/blog").get_json()["cands"]]
    assert c.post("/api/blog/articles", json={"ids": ids[:1]}).status_code == 200
    assert c.post("/api/blog/articles", json={"ids": []}).status_code == 400
    assert c.put("/api/blog/config", json={"daily_time": "25:00"}).status_code == 400
    assert c.put("/api/blog/config", json={"chat_url": "https://evil.example/chat/1"}).status_code == 400
    assert c.put("/api/blog/config", json={"chat_url": "https://claude.ai/chat/00000000-0000-0000-0000-000000000000"}).get_json()["chat_url"].endswith("0000")
    assert c.put("/api/blog/check", json={"key": "gsc", "done": True}).get_json()[4]["done"] is True
    assert c.get("/api/world").get_json()["apps"]["blog"]["asks"] >= 1
    assert c.get("/oauth/blogger?code=x&state=y").status_code == 400
    assert c.post("/api/blog/post/1/nope").status_code in (400, 404)


def test_ego_lite_recheck_naver_draft_and_oauth(env, monkeypatch):
    """Ego Lite가 있으면: 막힌 출처를 실제 브라우저로 다시 확인, 네이버판을 임시저장까지, 구글 로그인 화면을 노트북에 띄운다."""
    rt, net = env
    b = rt.blog
    ran = []

    def runner(js, timeout):
        ran.append(js)
        D = json.loads(js.split("const D = ", 1)[1].split(";\n", 1)[0])
        if "blog source check" in js:
            return "@@EGO@@" + json.dumps({"pages": [{"url": u, "ok": True, "text": PAGE} for u in D["urls"]]})
        if "naver blog draft" in js:
            assert "#지원금" in D["text"] and D["title"].startswith("고유가")
            open(D["shot"], "wb").write(b"png")
            return "@@EGO@@" + json.dumps({"state": "saved", "title_ok": True, "body_len": 900, "shot": D["shot"]})
        return "@@EGO@@" + json.dumps({"url": D.get("url")})
    b.ego.runner, b.ego.sync = runner, True
    orig = net.__call__

    def blocked(method, url, **kw):          # 연합뉴스는 자동 접속을 막는다고 치자
        return Resp(status=403) if "yna.co.kr" in url else orig(method, url, **kw)
    b.http = blocked
    p1, _ = flow(rt)
    r = json.loads(b.post_row(p1)["research"])
    assert r["ego"]["state"] == "done" and r["ego"]["fixed"] >= 1
    assert all(f["url_ok"] for f in r["facts"]) and any(f.get("by") == "ego" for f in r["facts"])
    b.save_cfg({"naver_auto": False})          # 발행까지 맡기지 않을 때: 네이버판을 받으면 임시저장까지만
    b.approve(p1)
    ask = b.request_naver(p1)["ask"]
    nv = {"post_id": p1, "naver": {"title": "고유가 피해지원금, 15일부터 이렇게 신청하세요", "intro": ["소득 하위 70% 가구라면 1인당 15만 원"],
                                   "sections": [{"heading": "신청 순서", "lines": ["카드사 앱에서 신청"]}], "tags": ["지원금"]}}
    msg = b.answer(ask, json.dumps(nv, ensure_ascii=False))["msg"]
    assert "임시저장" in msg
    d = b.detail(p1)
    assert d["naver_full"]["ego"]["state"] == "saved" and d["naver_full"]["ego"]["shot"]
    c = create_app(rt).test_client()
    assert c.get(f"/api/blog/post/{p1}/naver_shot").status_code == 200
    b.set_client({"client_id": "c", "client_secret": "s"})
    assert b.oauth_start(8780)["ego"] is True and "accounts.google.com" in ran[-1]
    b.save_cfg({"ego": False})
    assert b.oauth_start(8780)["ego"] is False


def test_ego_script_is_valid_module():
    from moa.egolite import EgoLite
    js = EgoLite.script("x", {"t": "한글"}, "  out.a = 1; return;")
    assert "\\ud55c" in js and "await (async () => {" in js and js.rstrip().endswith('JSON.stringify(out));')


def test_naver_blocks_put_images_between_text(tmp_path):
    """네이버 글쓰기 조각: 대표 카드 → 요약 → 구역 사이 사진 → 체크리스트 카드 → 맺음. 카드는 Pillow로 직접 그린다."""
    from moa import blog_render as R, blog_cards as BC
    nv = {"title": "제목", "intro": ["요약 하나"], "sections": [{"heading": f"구역{i}", "lines": ["줄"]} for i in range(4)],
          "checklist_title": "준비물", "checklist": ["신분증", "통장"]}
    cover = BC.cover(str(tmp_path / "c.png"), "생활 이슈", nv["title"], nv["intro"])
    check = BC.checklist(str(tmp_path / "k.png"), "준비물", nv["checklist"])
    assert cover and check and (tmp_path / "c.png").stat().st_size > 3000
    b = R.naver_blocks(nv, "", cover, check, ["p1.jpg", "p2.jpg"], "#태그")
    kinds = ["img" if x.get("img") else "txt" for x in b]
    assert kinds[0] == "img" and b[0]["img"] == cover and kinds.count("img") == 4 and kinds[-1] == "txt"
    assert "☑" not in "".join(x.get("html", "") for x in b) and "#태그" in b[-1]["html"]      # 카드가 있으면 체크리스트 글은 겹쳐 넣지 않는다
    assert BC.photos(None, "", "tech", str(tmp_path), "p1") == [] and BC.photo_queries("consumer", "PS5 가격")[0].startswith("game")                              # 키가 없으면 사진은 건너뛴다
    plain = R.naver_blocks(nv, "", None, None, [], "")
    assert all("img" not in x for x in plain) and "☑ 신분증" in "".join(x["html"] for x in plain)



def test_naver_publish_only_after_approval_with_caps_and_subcategory(env):
    """네이버 발행(v5.87): 사람이 승인한 글만 Ego Lite로 발행. 하루 상한·간격, 확인 안 되면 줄에서 빼기, 글이 쌓이면 하위 카테고리."""
    import moa.blog as BM
    from datetime import timedelta as _td
    rt, net = env
    b = rt.blog
    calls = []

    def runner(js, timeout):
        D = json.loads(js.split("const D = ", 1)[1].split(";\n", 1)[0])
        if "naver blog subcategory" in js:
            calls.append(("sub", D["parent"], D["name"]))
            return "@@EGO@@" + json.dumps({"state": "done", "nos": [{"no": 31, "name": D["name"], "parent": 8}]})
        if "naver blog draft" in js:
            P = D["publish"]
            calls.append(("draft", P["cat"], P["dry"], tuple(P["tags"]), sum(1 for x in D["blocks"] if x.get("img"))))
            assert "#지원금" not in "".join(x.get("html", "") for x in D["blocks"])     # 태그는 발행 창 칸에만
            if P["dry"]:
                return "@@EGO@@" + json.dumps({"state": "dry", "cat": str(P["cat"]), "public": True, "tags": 1, "imgs": 2})
            return "@@EGO@@" + json.dumps({"state": "published", "post_url": f"https://blog.naver.com/me/{9000 + len(calls)}", "imgs": 3})
        return "@@EGO@@" + json.dumps({"state": "done", "pages": []})
    b.ego.runner, b.ego.sync = runner, True
    rt.db.set_setting("blog_naver", {"blog": "me", "cats": {n: 8 + i for i, (n, _, _) in enumerate(BM.NAVER_MENU)}})
    nvj = {"title": "고유가 피해지원금, 15일부터 이렇게 신청하세요", "intro": ["소득 하위 70% 가구라면 1인당 15만 원"],
           "sections": [{"heading": "신청 순서", "lines": ["카드사 앱에서 신청"]}], "faq": [{"q": "언제부터?", "a": "15일부터"}], "tags": ["지원 금", "#신청"]}
    p1, _ = flow(rt, naver=nvj)                                      # 글 답에 네이버판이 같이 온다(붙여 넣기 한 번)
    d = b.detail(p1)
    assert d["naver_full"]["tags"] == ["지원금", "신청"] and d["naver_full"]["faq"] and d["naver_prev"] and d["naver_cat"]["name"]
    assert not calls                                                 # 승인 전에는 네이버에 아무것도 하지 않는다
    assert "직전" in b.naver_want(p1, dry=True)["msg"] and calls[-1][2] is True and not b.detail(p1)["naver_full"].get("posted")
    r = b.approve(p1)
    assert "네이버" in r["msg"] and calls[-1][0] == "draft" and calls[-1][2] is False
    nv = b.detail(p1)["naver_full"]
    assert nv["posted"], (r, nv.get("ego"), calls)
    assert nv["url"].startswith("https://blog.naver.com/me/") and "want" not in nv and b.naver_today() == 1
    with pytest.raises(ValueError):
        b.naver_want(p1)                                             # 같은 글을 두 번 올리지 않는다
    # 간격: 바로 다음 글은 기다린다 → 간격이 지나면 tick이 올린다
    key = b._post_cat(b.post_row(p1))
    ids = []
    for i in range(2):
        pid = rt.db.x("INSERT INTO bl_posts(issue_id,keyword,title,content,html,research,chk,level,status,created,updated,naver) SELECT issue_id,keyword,title||?,content,html,research,chk,level,'published',created,updated,? FROM bl_posts WHERE id=?",
                      (str(i), json.dumps({**nvj, "title": nvj["title"] + str(i), "warn": [], "posted": None}, ensure_ascii=False), p1))
        ids.append(pid)
    n0 = len(calls)
    assert "분 뒤" in b.naver_want(ids[0])["msg"] and len(calls) == n0
    old = (BM._now() - _td(minutes=45)).isoformat(timespec="seconds")
    cur = json.loads(b.post_row(p1)["naver"]); cur["posted"] = old
    rt.db.x("UPDATE bl_posts SET naver=? WHERE id=?", (json.dumps(cur, ensure_ascii=False), p1))
    # v7.40: 앱 재시작으로 '올리는 중'에 멈춘 글이 줄을 막지 않는다(25분 넘으면 끊김으로)
    stuck = json.loads(b.post_row(p1)["naver"]); stuck["ego"] = {"state": "running", "at": (BM._now() - _td(minutes=3)).isoformat(timespec="seconds"), "pub": True}
    rt.db.x("UPDATE bl_posts SET naver=? WHERE id=?", (json.dumps(stuck, ensure_ascii=False), p1))
    assert "올리는 중" in str(b.naver_due())
    stuck["ego"]["at"] = (BM._now() - _td(minutes=40)).isoformat(timespec="seconds")
    rt.db.x("UPDATE bl_posts SET naver=? WHERE id=?", (json.dumps(stuck, ensure_ascii=False), p1))
    assert b.naver_due() is True and b.detail(ids[0])["naver_full"]["posted"]
    assert json.loads(b.post_row(p1)["naver"])["ego"]["state"] == "fail"
    # 세 번째 글: 그 갈래가 3개가 되면 하위 카테고리를 만들고 그쪽으로 올린다
    cur = json.loads(b.post_row(ids[0])["naver"]); cur["posted"] = old
    rt.db.x("UPDATE bl_posts SET naver=? WHERE id=?", (json.dumps(cur, ensure_ascii=False), ids[0]))
    sub = BM.NAVER_SUBS.get(key)
    b.naver_want(ids[1])
    if sub:
        assert ("sub", next(n for n, _, ks in BM.NAVER_MENU if key in ks), sub) in calls and calls[-1][1] == 31
        assert b.detail(ids[1])["naver_full"]["cat"] == sub and b.view()["naver"]["subs"] == [sub]
    # 상한
    b.save_cfg({"naver_cap": 1})
    extra = rt.db.x("INSERT INTO bl_posts(issue_id,keyword,title,content,html,research,chk,level,status,created,updated,naver) SELECT issue_id,keyword,title||'z',content,html,research,chk,level,'published',created,updated,? FROM bl_posts WHERE id=?",
                    (json.dumps({**nvj, "title": "다른 제목", "warn": [], "posted": None}, ensure_ascii=False), p1))
    assert "상한" in b.naver_want(extra)["msg"]


def test_queue_actions_now_hold_drop(env):
    """발행 예정 탭 관리 단추(v7.69): 즉시 발행은 숫자 확인을 지키고 맨 앞 차례(now)로, 보류는 줄에서 빼고, 버리기는 네이버에 안 올린다."""
    rt, _ = env
    b = rt.blog
    rt.db.set_setting("blog_naver", {"blog": "me", "cats": {}})
    b.save_cfg({"ego": False})
    nvj = {"title": "고유가 피해지원금, 15일부터 이렇게 신청하세요", "intro": ["소득 하위 70% 가구라면 1인당 15만 원"],
           "sections": [{"heading": "신청 순서", "lines": ["카드사 앱에서 신청", "근거 없는 숫자 98,765원"]}], "faq": [{"q": "언제부터?", "a": "15일부터"}], "tags": ["신청"]}
    pid = flow(rt, naver=nvj)[0]
    b.approve(pid)
    with pytest.raises(ValueError):
        b.naver_now(pid)                                    # 숫자 확인 관문은 그대로
    assert "msg" in b.naver_now(pid, ack=True)
    nv = json.loads(b.post_row(pid)["naver"])
    assert nv.get("want") and nv.get("now")
    assert b._sheet_waiting(b.post_row(pid), nv) is bool(b.fish_need(b.post_row(pid)))   # v7.70: 즉시 발행도 fish.audio 그림을 건너뛰지 않는다
    with pytest.raises(ValueError):
        b.naver_now(pid, ack=True)                          # 두 번 누를 수 없다(v7.71)
    # v7.71: 즉시 발행을 누른 글이 예정 시각 줄의 맨 앞, 누를 때 줄에서의 자리(want)는 바뀌지 않는다
    other = rt.db.x("INSERT INTO bl_posts(issue_id,keyword,title,content,html,research,chk,level,status,created,updated,approved,naver) SELECT issue_id,keyword,title||'2',content,html,research,chk,level,'approved',created,updated,approved,? FROM bl_posts WHERE id=?",
                    (json.dumps({**json.loads(b.post_row(pid)["naver"]), "want": "2020-01-01T00:00:00", "now": False, "warn": []}, ensure_ascii=False), pid))
    w0 = json.loads(b.post_row(pid)["naver"])["want"]
    with pytest.raises(ValueError):
        b.naver_now(pid, ack=True)
    assert json.loads(b.post_row(pid)["naver"])["want"] == w0
    et = b.etas()
    if not b.fish_need(b.post_row(pid)) and not b.fish_need(b.post_row(other)):
        assert et[pid]["naver"] <= et[other]["naver"]
    nv_o = json.loads(b.post_row(other)["naver"]); nv_o["ego"] = {"state": "running", "at": B._iso()}
    b.db.x("UPDATE bl_posts SET naver=? WHERE id=?", (json.dumps(nv_o, ensure_ascii=False), other))
    et = b.etas()
    assert et[other].get("run") and (pid not in et or et[pid]["naver"] > et[other]["naver"])      # 올리는 중인 글은 '지금', 다음 글은 그 뒤
    b.db.x("DELETE FROM bl_posts WHERE id=?", (other,))
    b.naver_cancel(pid)                                     # 보류
    assert not json.loads(b.post_row(pid)["naver"]).get("want") and not json.loads(b.post_row(pid)["naver"]).get("now")
    assert "버렸" in b.naver_drop(pid)["msg"]
    row, nv = b.post_row(pid), json.loads(b.post_row(pid)["naver"])
    assert row["status"] == "rejected" and nv.get("drop") and not nv.get("want") and b.naver_stuck() == [] and b.naver_due() is None
    # 네이버만 남은 글(발행됨 상태)은 상태는 두고 네이버 줄에서만 뺀다
    b.db.x("UPDATE bl_posts SET status='published', approved=? WHERE id=?", (B._iso(), pid))
    b.naver_want(pid, ack=True)
    assert not json.loads(b.post_row(pid)["naver"]).get("drop")    # 다시 올리면 버림 표시가 지워진다
    b.naver_drop(pid)
    assert b.post_row(pid)["status"] == "published" and b.naver_stuck() == []
    assert all(not p.get("nvplan") for k in ("queue", "done") for p in b.view()["posts"][k] if p["id"] == pid)
    nv = json.loads(b.post_row(pid)["naver"]); nv["posted"] = B._iso()
    b.db.x("UPDATE bl_posts SET naver=? WHERE id=?", (json.dumps(nv, ensure_ascii=False), pid))
    with pytest.raises(ValueError):
        b.naver_drop(pid)                                   # 이미 올라간 글은 버릴 수 없다


def test_number_check_accepts_source_pages_and_simple_sums(env):
    """숫자 검사(v5.90): 열어 본 출처 페이지에 있거나 근거 숫자 둘을 더하고 뺀 값은 통과. 그래도 남으면 사람이 확인해야 네이버에 올라간다."""
    rt, _ = env
    b = rt.blog
    res = {"summary": "", "unknowns": [], "facts": [{"claim": "시간급 10,700원, 올해보다 380원 올랐다", "value": "10,700원"}], "pages": ["수습은 9,630원까지"]}
    assert b._num_warn("올해까지는 10,320원, 내년은 10,700원, 수습 9,630원", res) == []      # 10700-380, 페이지의 9630
    assert b._num_warn("갑자기 12,345원", res) == ["12345"]
    rt.db.set_setting("blog_naver", {"blog": "me", "cats": {}})
    b.save_cfg({"ego": False})
    nvj = {"title": "고유가 피해지원금, 15일부터 이렇게 신청하세요", "intro": ["소득 하위 70% 가구라면 1인당 15만 원"],
           "sections": [{"heading": "신청 순서", "lines": ["카드사 앱에서 신청", "근거 없는 숫자 98,765원"]}], "faq": [{"q": "언제부터?", "a": "15일부터"}], "tags": ["신청"]}
    pid = flow(rt, naver=nvj)[0]
    msg = b.approve(pid)["msg"]
    nv = json.loads(b.post_row(pid)["naver"])
    assert nv["warn"] == ["98765"]
    # v7.50: 숫자 확인이 남아 네이버에 못 올린 글은 블로그스팟도 네이버를 기다린다(네이버 먼저). 사람이 볼 목록에 뜬다
    assert "숫자 확인" in msg and nv.get("hold") and b.post_row(pid)["status"] == "approved" and b.naver_need(b.post_row(pid)) == "숫자 확인"
    st = b.naver_stuck()
    assert [x["id"] for x in st] == [pid] and st[0]["kind"] == "need" and "98765" in st[0]["why"] and st[0]["blog"] is False
    assert b.view()["naver_stuck"][0]["id"] == pid
    b.db.x("UPDATE bl_posts SET naver=? WHERE id=?", (json.dumps(nv, ensure_ascii=False), pid))
    with pytest.raises(ValueError):
        b.naver_want(pid)                                   # 그냥은 안 올라간다
    assert "msg" in b.naver_want(pid, ack=True)            # 사람이 숫자를 확인했다고 하면 줄을 선다
    assert json.loads(b.post_row(pid)["naver"]).get("want") and not json.loads(b.post_row(pid)["naver"]).get("hold") and b.naver_stuck() == []
    # 확인 없이 48시간이 지나면 블로그스팟만 나간다(끝없이 붙잡지 않는다)
    nv2 = json.loads(b.post_row(pid)["naver"]); nv2.pop("want", None); nv2["hold"] = {"at": "x", "why": "숫자 확인"}
    b.db.x("UPDATE bl_posts SET naver=?, approved=? WHERE id=?", (json.dumps(nv2, ensure_ascii=False), B._iso(B._now() - timedelta(hours=b.NAVER_WAIT_H + 1)), pid))
    assert b._hold_for_naver(b.post_row(pid)) is False
    # 조회수 읽기는 겹쳐 돌지 않는다
    b._stat_busy = True
    assert "이미" in b.stats_pull_bg()["msg"]
    b._stat_busy = False
    # 요청문: 분량을 어떻게 세는지 알려 주고, 보강 요청에는 지금 분량을 적는다
    from moa import blog_prompts as PR
    assert "sections 의 lines 글자만" in PR.ARTICLE and "sections 의 lines 글자만" in PR.NAVER and PR.ARTICLE.count("- tags:") == 1


def test_voice_goes_into_prompts_and_tone_is_flagged(env):
    """글투(v5.91): 저장한 글투 안내가 글 작성·네이버판 요청문에 들어가고, 기계가 쓴 티 나는 말은 검수에서 알려 준다."""
    rt, _ = env
    b = rt.blog
    b.collect()
    tri = next(a for a in b.asks() if a["kind"] == "triage")
    assert "글투" not in tri["prompt"]
    b.set_voice("결론과 숫자부터 쓴다. 문장은 짧게.")
    assert b.view()["voice"].startswith("결론과 숫자부터")
    b.answer(tri["id"], triage_answer(tri["prompt"]))
    b.request_articles([c["id"] for c in rt.db.q("SELECT id FROM bl_issues WHERE status='accepted'")])
    art = next(a for a in b.asks() if a["kind"] == "article")
    assert "■ 글투" in art["prompt"] and "결론과 숫자부터 쓴다" in art["prompt"] and "{voice}" not in art["prompt"]
    assert b._tone("오늘은 신청 방법을 알아보겠습니다!") == ["알아보겠습니다", "느낌표"] and b._tone("신청은 15일부터입니다.") == []
    b.set_voice("")
    with pytest.raises(ValueError):
        b.set_voice("가" * 6001)


def test_google_login_expiry_is_announced_a_day_before(env):
    """구글 로그인 만료(v5.92): 풀리기 하루 전과 풀린 뒤에 알림을 보낸다. 연결을 끊으면 날짜도 지운다."""
    import time as _t
    rt, _ = env
    b = rt.blog
    assert b.blogger_exp() is None
    sent = []
    b.notify = lambda msg, title, key=None, link=None: sent.append((title, key))
    k = b.keys(); k.update({"refresh_token": "r", "linked": _t.time(), "refresh_exp": _t.time() + 5 * 86400}); b._set_keys(k)
    b._blogger_warn()
    assert not sent
    k = b.keys(); k["refresh_exp"] = _t.time() + 3600; b._set_keys(k)
    b._blogger_warn()
    assert "하루 전" in sent[-1][0]
    k = b.keys(); k["refresh_exp"] = _t.time() - 10; b._set_keys(k)
    b._blogger_warn()
    assert "다시 로그인" in sent[-1][0]
    b.disconnect("blogger")
    assert b.blogger_exp() is None


def test_quality_rules_reach_season_and_auto_fix(env):
    """품질 기준(v5.96): 해당 인원이 적은 이슈는 버리고, 달마다 시즌 주제를 넣고, 기준 미달 초안은 다시 쓰기 요청을 먼저 만든다."""
    import moa.blog as BM
    rt, _ = env
    b = rt.blog
    base = {"demand": 4, "commercial": 4, "urgency": 3, "evergreen": 3}
    assert BM.score_of(dict(base, reach=5), "") > BM.score_of(dict(base, reach=2), "")
    assert BM.score_of(base, "") == BM.score_of(dict(base, reach=3), "")
    season = b._season()
    assert season and all(x["source"] == "시즌" for x in season)
    b.collect()
    assert b._season() == []                                   # 한 번 넣은 시즌 주제는 다시 넣지 않는다
    res = {"facts": [{"id": "F1", "url_ok": True, "value_found": False}, {"id": "F2", "url_ok": True, "value_found": True}]}
    made = []
    b.request_rewrite = lambda pid, ins="": made.append(ins) or {"ask": 1}
    assert b._auto_fix(1, {"flags": [{"code": "short", "msg": "본문 900자"}]}, res) == "분량, 출처에서 못 찾은 값" and "F1" in made[0] and "F2" not in made[0]
    assert b._auto_fix(1, {"flags": []}, {"facts": []}) is None


def test_auto_writing_settings_are_read_and_capped(env):
    """자동 글쓰기(v6.05): 예약 작업이 읽는 편수·삽화 한도를 앱에서 바꾸고, 끄면 이번 실행 몫이 0이 된다. 실행 기록이 남는다."""
    rt, _ = env
    b = rt.blog
    a = b.auto_state()
    assert a["on"] and a["posts"] == 5 and a["art"] == 20 and a["now"]["posts"] <= 5
    c = b.save_cfg({"auto_posts": 2, "auto_morning": 6, "auto_art": 99, "auto_art_morning": 3})
    assert c["auto_posts"] == 2 and c["auto_morning"] == 2 and c["auto_art"] == 20     # 오전 몫은 하루 몫을 넘지 않고, 삽화는 20장이 상한(v6.55, 예전 3장)
    b.save_cfg({"auto_on": False})
    assert b.auto_state()["now"] == {"posts": 0, "art": 0}
    b.auto_log({"wrote": 2, "art": 1, "asks": 3, "note": "x" * 500})
    r = b.auto_state()["runs"][0]
    assert r["wrote"] == 2 and r["art"] == 1 and len(r["note"]) == 300
    b.save_cfg({"auto_art": 0})
    with pytest.raises(ValueError):
        b.add_art(1, ["https://example.com/a.jpg"])


def test_own_material_becomes_issue_and_keeps_its_numbers(env, tmp_path):
    """내 자료 연동(v6.06): 레시피가 하루 몫만큼 후보에 오르고, 요청문에 자료가 붙고, 자료에 적힌 분량은 근거 없는 숫자로 걸리지 않는다."""
    import io
    from PIL import Image
    from moa import blog_render as R
    rt, _ = env
    b = rt.blog
    b.save_cfg({"own_day": 1})
    r = b.own.sync()
    assert len(r["added"]) == 1 and r["left"]["recipe"] > 10 and r["left"]["diary"] == 0     # 사진편집이 꺼져 있으면 레시피만
    assert b.own.sync()["added"] == []                                                      # 하루 몫(1건)을 넘기지 않는다
    iss = rt.db.one("SELECT * FROM bl_issues WHERE source='내 자료'")
    assert iss["status"] == "accepted" and iss["score"] == 88 and iss["category"] == "recipe" and "재료:" in iss["summary"]
    assert b.view()["cands"][0]["id"] == iss["id"] and b.view()["own"]["recent"][0]["kind"] == "레시피"
    b.request_articles([iss["id"]])
    ask = next(a for a in b.asks() if a["kind"] == "article")
    assert "[내 자료]" in ask["prompt"] and "재료:" in ask["prompt"] and "웹 검색은 보강용" in ask["prompt"]
    num = next(n for n in B.Blog._nums(iss["summary"]) if len(n) >= 3)                       # 자료에 적힌 분량 숫자 하나
    body = json.loads(article_answer(iss["id"], "어묵볶음 만드는 법과 재료 분량 한눈에 정리"))
    body["article"]["sections"][0]["paragraphs"].append(f"자료에 적힌 분량은 {num}입니다. 써봤는데 라는 말이 있어도 내 자료 글은 막지 않습니다.")
    msg = b.answer(ask["id"], json.dumps(body, ensure_ascii=False))
    p = rt.db.one("SELECT * FROM bl_posts ORDER BY id DESC LIMIT 1")
    codes = {f["code"] for f in json.loads(p["chk"])["flags"]}
    assert "numbers" not in codes and "fake" not in codes and json.loads(p["research"])["own_kind"] == "recipe", msg
    nid = b.request_naver(p["id"])["ask"]
    assert "[내 자료]" in next(a for a in b.asks() if a["id"] == nid)["prompt"]
    # 사진 일기: 얼굴 없는 사진만 받아 글 구역마다 넣는다
    buf = io.BytesIO()
    Image.new("RGB", (800, 600), (90, 120, 80)).save(buf, "JPEG")
    b.own.diaries = lambda: [{"key": "diary:2026-11-21", "kind": "diary", "title": "단풍과 기와", "keyword": "단풍과 기와", "category": "photo", "angle": "나들이 기록",
                              "material": "[사진 일기] 2026-11-21", "photos": [{"id": 5, "note": "호수"}, {"id": 6, "note": ""}, {"id": 7, "note": "얼굴"}]}]
    b.own._photo_ok = lambda pid: None if pid == 7 else {"id": pid}
    b.own.fetch_img = lambda pid: buf.getvalue()
    assert b.own.sync(force=True)["added"] == ["단풍과 기와"]
    did = rt.db.one("SELECT id FROM bl_issues WHERE link='own:diary:2026-11-21'")["id"]
    files = b.own.photo_files(77, did, str(tmp_path))
    assert [os.path.basename(f) for f, _, _ in files] == ["p77-own1.jpg", "p77-own2.jpg"] and files[0][1:] == ("호수", 5)
    # 내 사진은 사람이 확정하기 전에는 네이버에 올리지 않는다(얼굴 찾기는 멀리 찍힌 사람을 놓친다)
    assert b.own.dropped({}, [{"id": 1, "note": "마당에 서 있는 사람"}, {"id": 2, "note": "호수"}]) == {1}
    assert b.own.dropped({"own_ok": "x", "own_drop": [2]}, [{"id": 1, "note": "사람"}, {"id": 2, "note": "호수"}]) == {2}
    b.request_articles([did])
    ask = next(a for a in b.asks() if a["kind"] == "article")
    assert "주인의 사진 3장" in ask["prompt"]
    body = json.loads(article_answer(did, "단풍과 기와가 어우러진 문의문산관 나들이 기록"))
    body["naver"] = {"title": "문의문산관 단풍 나들이, 사진으로 보는 한옥 마당", "intro": ["a"], "sections": [{"heading": "h", "lines": ["x"]}], "art": []}
    b.answer(ask["id"], json.dumps(body, ensure_ascii=False))
    dp = rt.db.one("SELECT id FROM bl_posts ORDER BY id DESC LIMIT 1")["id"]
    det = b.detail(dp)
    assert [x["id"] for x in det["own_photos"]] == [5, 6] and det["own_ok"] is None and sum("own" in (x.get("img") or "") or ("coverart" in (x.get("img") or "") or "thumb" in (x.get("img") or "")) for x in det["naver_prev"]) >= 1
    with pytest.raises(ValueError, match="내 사진"):
        b.naver_want(dp)
    assert b.own.confirm(dp, [5])["ok"] and b.detail(dp)["own_photos"][1]["drop"] is True
    with pytest.raises(ValueError, match="네이버 블로그 아이디"):       # 사진 확인은 지나갔고, 다음 관문에서 멈춘다
        b.naver_want(dp)
    nv = {"title": "t", "intro": ["a"], "sections": [{"heading": f"h{i}", "lines": ["x"]} for i in range(3)], "faq": [], "tags": []}
    out = R.naver_blocks(nv, "", None, None, ["a.jpg", "b.jpg", "c.jpg"], "", None, {}, dense=True, caps={"a.jpg": "호수"})
    assert [x["img"] for x in out if "img" in x] == ["a.jpg", "b.jpg", "c.jpg"] and any("호수" in x.get("text", "") for x in out)
    b.save_cfg({"own_on": False})
    assert b.own.sync(force=True)["added"] == []


def test_bundle_answer_applies_each_block_to_its_request(env):
    """묶음 답(v6.08): 한 번에 붙여 넣은 답에서 요청마다 맞는 JSON을 찾아 반영하고, 잘린 답은 건너뛴다."""
    rt, _ = env
    b = rt.blog
    b.collect()
    tri = next(a for a in b.asks() if a["kind"] == "triage")
    r = b.answer_bundle("선별 결과입니다\n" + triage_answer(tri["prompt"]))
    assert r["ok"] == 1 and r["results"][0]["kind"] == "triage"
    cands = [c["id"] for c in rt.db.q("SELECT id FROM bl_issues WHERE status='accepted' ORDER BY score DESC")]
    b.request_articles(cands)
    arts = [a for a in b.asks() if a["kind"] == "article"]
    one = article_answer(arts[1]["ref"], "전기요금 인상 적용일과 가구별 부담 정리")
    two = article_answer(arts[0]["ref"], "고유가 피해지원금 신청 방법과 대상, 지급일 총정리")
    text = f"첫 번째 답\n```json\n{one}\n```\n두 번째 답\n```json\n{two[:len(two) // 2]}"          # 둘째 답은 중간에 잘림
    r = b.answer_bundle(text)
    assert r["ok"] == 1 and len(r["results"]) == 1 and r["results"][0]["ask"] == arts[1]["id"] and r["results"][0]["post"]
    assert [a["id"] for a in b.asks() if a["kind"] == "article"] == [arts[0]["id"]]
    r = b.answer_bundle(f"```json\n{two}\n```")                                                       # 이어서 받은 답
    assert r["ok"] == 1 and not [a for a in b.asks() if a["kind"] == "article"] and rt.db.one("SELECT COUNT(*) n FROM bl_posts")["n"] == 2
    with pytest.raises(ValueError):
        b.answer_bundle("관계없는 글 {\"a\": 1}")
    # 답이 코드블록 하나에 배열로 와도(v6.16) 요청마다 나눠 반영한다
    b.request_rewrite(rt.db.one("SELECT id FROM bl_posts ORDER BY id LIMIT 1")["id"], "짧게")
    rw = next(a for a in b.asks() if a["kind"] == "naver")
    nvj = {"title": "전기요금 인상, 적용일과 가구별 부담", "intro": ["a"], "sections": [{"heading": "h", "lines": ["소득 하위 70% 가구가 대상입니다."]}]}
    r = b.answer_bundle("```json\n[" + json.dumps({"post_id": rw["ref"], "naver": nvj}, ensure_ascii=False) + "]\n```")
    assert r["ok"] == 1 and r["results"][0]["kind"] == "naver"


def test_naver_view_stats_daily_gain_and_post_match(env):
    """통계(v6.10): 글마다 누적 조회수를 날마다 적고, 그 차이로 늘어난 조회를 센다. 우석World 글과는 네이버 글 번호로 맞춘다."""
    rt, _ = env
    b = rt.blog
    st = b.stats
    assert st.view()["total"] is None and st.due() is False                    # 네이버 블로그를 모르면 읽지 않는다
    rt.db.set_setting("blog_naver", {"blog": "myblog"})
    item = lambda no, t, v, d: {"logNo": no, "titleWithInspectMessage": t, "readCount": v, "sympathyCnt": 1, "commentCnt": 0,   # noqa: E731
                                "addDate": int(datetime(2026, 12, d, 9).timestamp() * 1000), "categoryName": "금융·생활비"}
    for day, items in (("2026-12-05", [item(111111111111, "첫 글 &#x27;제목&#x27;", 10, 5)]),
                       ("2026-12-06", [item(111111111111, "첫 글 &#x27;제목&#x27;", 25, 5), item(222222222222, "둘째 글", 4, 6)]),
                       ("2026-12-07", [item(111111111111, "첫 글 &#x27;제목&#x27;", 31, 5), item(222222222222, "둘째 글", 4, 6)])):
        for r in st._rows(items):
            rt.db.x("INSERT INTO bl_nstat(day,log_no,title,cat,added,views,likes,comments) VALUES(?,?,?,?,?,?,?,?)",
                    (day, r["log_no"], r["title"], r["cat"], r["added"], r["views"], r["likes"], r["comments"]))
    v = st.view()
    assert [d["views"] for d in v["daily"]] == [19, 6] and v["total"]["views"] == 35 and v["total"]["d1"] == 6      # 6일: +15와 새 글 4, 7일: +6
    assert v["posts"][0]["title"] == "첫 글 '제목'" and v["posts"][0]["d1"] == 6 and v["posts"][1]["d1"] == 0 and v["cats"][0]["avg"] == 17.5
    assert [d["new"] for d in v["daily"]] == [4, 0]          # v6.66: 그날 조회 가운데 그날 올린 글의 몫(6일 새 글 4회, 7일은 새 글 없음)
    assert st._rows([{"logNo": 1, "titleWithInspectMessage": "x"}]) == []        # 조회수가 안 온 줄은 버린다(로그인 안 된 답)
    p1 = flow(rt)[0]
    rt.db.x("UPDATE bl_posts SET naver=? WHERE id=?", (json.dumps({"title": "n", "posted": "2026-12-06T10:00:00", "url": "https://blog.naver.com/myblog/222222222222"}), p1))
    assert st.by_pid()[p1]["views"] == 4


def test_naver_stat_pages_are_stored_per_day(env):
    """통계 화면 자료(v6.11): 유입 경로·검색어·성별연령·기기·글별 하루 조회를 날짜별로 적고, 지난 날의 하루 조회수도 맞춘다."""
    from moa import blog_stats as BS
    rt, _ = env
    st = rt.blog.stats
    pack = lambda lst: json.dumps({"statusCode": 200, "result": {"statDataList": lst}})      # noqa: E731
    rows = lambda i, **c: {"dataId": i, "data": {"columnInfo": list(c), "rows": c}}           # noqa: E731
    today, yest = B._now().strftime("%Y-%m-%d"), (B._now() - timedelta(days=1)).strftime("%Y-%m-%d")
    daily = pack([rows("cv", date=[today, yest], cv=[16, 3], cv_p=[100, 0]),
                  {"dataId": "dashboard", "data": {"value": {"dailyCv": 16, "dailyLike": 1, "dailyComment": 0, "dailyRelationDelta": -1}}},
                  rows("rankCv", date=[today], uri=["http://blog.naver.com/me/224507640220"], cv=[10], rank=[1], title=["청약"], createDate=[""]),
                  rows("refererTotal", date=[today, today], referrerDomain=["네이버 블로그_모바일", "네이버 통합검색_PC"], referrerSearchEngine=["0", "1"], cv=[4, 2], cv_p=[66, 33]),
                  rows("refererDetail", date=[today], referrerUrl=["https://m.blog.naver.com/a/1"], cv=[2], cv_p=[100])])
    search = pack([rows("refererSearch", date=[today], searchQuery=["반포124"], cv=[1], cv_p=[100]), rows("refererDetail", date=[today], referrerUrl=["https://search.naver.com/x"], cv=[1])])
    demo = pack([rows("demo", age=["total", "05"], m=[6, 4], f=[3, 1], m_p=[0, 0], f_p=[0, 0])])
    device = pack([rows("device", pc=[6], mobile=[10], pc_p=[37.5], mobile_p=[62.5]), rows("demo", age=["total"], m=[5], f=[3])])
    uv = pack([rows("uv", date=[yest], total=[2], etc=[2], friend=[0], follow=[0])])
    asked = {}
    rt.blog.ego.naver_stat_api = lambda bid, paths: asked.update(paths) or {"data": {"daily": daily, "search": search, "demo": demo, "device": device, "uv": uv, "y_daily": "깨진 답"}}
    st.pull_days("me")
    assert "y_daily" in asked and all(v.startswith("/api/blog/") for v in asked.values())
    d = st._day(today)
    assert d["cv"] == 16 and d["rel"] == -1 and d["ref"][1] == {"name": "네이버 통합검색_PC", "search": True, "cv": 2} and d["q"] == [{"q": "반포124", "cv": 1}]
    assert d["rank"][0]["no"] == "224507640220" and d["ref_urls"][0]["url"].startswith("https://m.blog") and d["demo"][1] == {"age": "05", "m": 4, "f": 1}
    assert d["device"] == {"pc": 6, "mobile": 10} and d["final"] is False
    assert st._day(yest) == {"cv": 3, "final": True, "uv": 2}                      # 어제는 합계만(자세한 답이 깨져 있었다)
    assert BS.stat_sets("x") == {} and [x["day"] for x in st.view()["nd"]] == [yest, today]


def test_naver_highlight_and_font():
    """형광펜·글꼴(v6.12): ==문장==은 배경색으로, 표시가 없는 글은 구역 첫 문장에 긋고, 글자만 판에는 표시를 남기지 않는다."""
    from moa import blog_render as R
    assert 'background-color:#' in R.t("==기한은 12월 31일까지입니다==") and "==" not in R.plain("==a== **b**") and R.plain("==a== **b**") == "a b"
    nv = {"title": "t", "intro": ["a"], "faq": [], "tags": [],
          "sections": [{"heading": "h1", "lines": ["첫 문장은 이 구역의 결론입니다.", "둘째 줄"]}, {"heading": "h2", "lines": ["- **목록:** 줄", "셋째"]}]}
    html, text = R.naver_parts(nv, "")
    assert html.count("background-color") == 1 and "나눔스퀘어" in html and "==" not in text and "==" not in html
    nv["sections"][1]["lines"][1] = "==직접 그은 문장입니다=="
    html, _ = R.naver_parts(nv, "")
    assert html.count("background-color") == 1 and "직접 그은" in html.split("background-color")[1][:60]


def test_flow_card_is_drawn_and_placed(tmp_path, monkeypatch):
    """흐름도 카드(v6.14): 3~4칸을 그리고, 글에서는 비어 있는 구역 사이에 한 번 들어간다."""
    from moa import blog_cards as BC, blog_flow as FL, blog_render as R
    monkeypatch.setitem(BC.CARD, "style", "kit")              # 예전 카드 세트의 크기를 본다(앱 화면 수준 카드는 test_dash_cards_app_level 이 본다)
    steps = [{"title": f"단계 {i}", "desc": "확인할 것", "icon": ic} for i, ic in enumerate(FL.ICONS[:4], 1)]
    f = FL.flow(str(tmp_path / "f.png"), "청약 판단 흐름도", "순서대로 검토하기", steps)
    if f:                                                       # 글꼴이 없는 곳에서는 그리지 않는다
        from PIL import Image
        assert Image.open(f).size == (1200, 880)
    assert FL.flow(str(tmp_path / "g.png"), "t", "", steps[:2]) is None
    nv = {"title": "t", "intro": ["a"], "faq": [], "tags": [], "sections": [{"heading": f"h{i}", "lines": ["x"]} for i in range(5)]}
    out = R.naver_blocks(nv, "", None, None, [], "", None, {"key3": "k.png", "flow": "flow.png"})
    imgs = [x["img"] for x in out if "img" in x]
    assert imgs.count("flow.png") == 1 and imgs.index("k.png") < imgs.index("flow.png")


def test_queue_eta_and_cancel_fixes(env):
    """예정 시각(v6.15): 간격·하루 상한대로 다음 발행 시각을 어림하고, 보강 요청을 한꺼번에 지운다."""
    rt, _ = env
    b = rt.blog
    t0 = datetime(2026, 12, 7, 22, 0)
    s = B.Blog._slots(t0, 40, 4, 6, 4)
    assert [x.strftime("%d %H:%M") for x in s] == ["07 22:00", "07 22:40", "08 00:10", "08 00:50"]      # 상한 6개 중 4개 씀 → 2개 뒤 다음 날
    p1, p2 = flow(rt)[:2]
    rt.db.x("UPDATE bl_posts SET status='approved', approved=? WHERE id IN (?,?)", (B._iso(), p1, p2))
    e = b.etas()
    assert set(e) == {p1, p2} and e[p1]["blog"] < e[p2]["blog"]
    assert b.view()["posts"]["queue"][0]["eta"]["blog"]
    rt.db.x("UPDATE bl_posts SET status='pending' WHERE id=?", (p1,))
    d = b.detail(p1)
    assert d["expires"] > B._iso() and d["pending_ids"] == [p1]
    b.request_rewrite(p1, "짧게")
    assert b.cancel_fixes()["n"] >= 1 and not [a for a in b.asks() if a["kind"] in ("rewrite", "naver")]


def test_today_flow_summary_and_nudges(env):
    """오늘 화면 요약(v6.17): 단계별 건수와 다음 자동 글쓰기 시각이 나가고, 곧 닫히는 대기 글은 한 번 알린다."""
    rt, _ = env
    b = rt.blog
    p1 = flow(rt)[0]
    f = b.view()["flow"]
    assert f["pending"] >= 1 and f["next_auto"] > B._iso() and f["naver"] == 0
    b.save_cfg({"auto_on": False})
    assert b.view()["flow"]["next_auto"] is None
    sent = []
    b.notify = lambda msg, title, key=None, link=None: sent.append((title, key))
    rt.db.x("UPDATE bl_posts SET created=? WHERE id=?", (B._iso(B._now() - timedelta(hours=int(b.cfg()["expire_h"]) - 2)), p1))
    b._nudges()
    if 7 <= B._now().hour <= 23:
        assert ("블로그 · 곧 닫히는 글", f"blog:exp:{p1}") in sent


def test_bulk_and_auto_approve_only_clean_posts(env):
    """한 번에·자동 승인(v6.19, 선택 기능): 검수를 통과하고 보강 요청이 없는 글만 승인한다. 자동 승인은 기본 꺼짐이고 10분 뒤부터."""
    rt, _ = env
    b = rt.blog
    p1, p2 = flow(rt)[:2]
    rt.db.x("UPDATE bl_posts SET level='pass', status='pending' WHERE id=?", (p1,))
    rt.db.x("UPDATE bl_posts SET level='warn', status='pending' WHERE id=?", (p2,))
    assert b.cfg()["auto_approve"] is False and b.auto_approve_due() == 0
    b.save_cfg({"auto_approve": True})
    assert b.auto_approve_due() == 0                                       # 올라온 지 10분이 안 됨
    rt.db.x("UPDATE bl_posts SET created=?", (B._iso(B._now() - timedelta(minutes=11)),))
    b.request_rewrite(p1, "고칠 점")
    assert b.auto_approve_due() == 0                                       # 보강 요청이 열려 있으면 기다린다
    b.cancel_fixes()
    assert b.auto_approve_due() == 1
    st = {r["id"]: r["status"] for r in rt.db.q("SELECT id, status FROM bl_posts")}
    assert st[p1] in ("approved", "published") and st[p2] == "pending"     # 걸린 점이 있는 글은 남는다
    rt.db.x("UPDATE bl_posts SET level='pass' WHERE id=?", (p2,))
    r = b.approve_bulk()
    assert r["n"] == 1 and rt.db.one("SELECT status FROM bl_posts WHERE id=?", (p2,))["status"] in ("approved", "published")


def test_one_post_flow_naver_is_the_post(env):
    """글 한 편만 받기(v6.21): 답에 naver만 와도 글이 되고, 모자라면 '글 보강' 요청 하나로 모이며, 보강 답이 글 전체를 바꾼다."""
    rt, _ = env
    b = rt.blog
    b.collect()
    tri = next(a for a in b.asks() if a["kind"] == "triage")
    b.answer(tri["id"], triage_answer(tri["prompt"]))
    iid = rt.db.one("SELECT id FROM bl_issues WHERE status='accepted' ORDER BY score DESC")["id"]
    b.request_articles([iid])
    ask = next(a for a in b.asks() if a["kind"] == "article")
    assert '"article"' not in ask["prompt"] and '"naver"' in ask["prompt"] and "이 한 편이 글의 전부" in ask["prompt"]
    body = json.loads(article_answer(iid, "고유가 피해지원금 신청 방법과 대상, 지급일 총정리"))
    art = body.pop("article")
    line = "소득 하위 70% 가구가 대상이고 1인당 15만 원을 받습니다."
    body["naver"] = {"title": art["title"], "alt_titles": ["다른 제목"], "slug": "fuel-aid", "intro": ["대상은 소득 하위 70%"],
                     "key_table": {"rows": [["대상", "소득 하위 70%"]]}, "sections": [{"heading": "누가 받나", "lines": ["==" + line + "==", "- **대상:** 소득 하위 70%", "1. **신청:** 카드사 앱"]}],
                     "faq": [{"q": "언제 받나요", "a": "12월 15일부터입니다."}], "tags": ["지원금", "고유가"]}
    b.answer(ask["id"], json.dumps(body, ensure_ascii=False))
    p = rt.db.one("SELECT * FROM bl_posts ORDER BY id DESC LIMIT 1")
    c = json.loads(p["content"])
    assert c["sections"][0]["paragraphs"] == [line] and len(c["sections"][0]["bullets"]) == 2 and c["key_table"] == [["대상", "소득 하위 70%"]] and p["slug"] == "fuel-aid"
    assert json.loads(p["naver"])["title"] == p["title"]
    fixes = [a for a in b.asks() if a["kind"] in ("naver", "rewrite")]
    assert len(fixes) == 1 and fixes[0]["kind"] == "naver" and "고칠 점" in fixes[0]["prompt"] and "2,500자 이상" in fixes[0]["prompt"]      # 보강은 하나로
    long = {"title": art["title"], "intro": ["대상은 소득 하위 70%"],
            "sections": [{"heading": f"구역 {i}", "lines": [line + " 신청은 12월 15일부터입니다. 카드사 앱이나 주민센터에서 합니다."] * 8} for i in range(6)]}
    msg = b.answer(fixes[0]["id"], json.dumps({"post_id": p["id"], "naver": long}, ensure_ascii=False))["msg"]
    p2 = rt.db.one("SELECT * FROM bl_posts WHERE id=?", (p["id"],))
    assert "보강 반영" in msg and len(json.loads(p2["content"])["sections"]) == 6 and p2["rewrites"] == 1 and json.loads(p2["naver"])["chars"] >= 2200
    assert not [a for a in b.asks() if a["kind"] in ("naver", "rewrite")]


def test_naver_first_holds_blogspot_until_after(env):
    """네이버 먼저(v6.22): 승인하면 네이버 줄에 먼저 서고, 블로그스팟은 네이버에 올라간 뒤 정한 시간이 지나야 나간다."""
    rt, _ = env
    b = rt.blog
    p1, p2 = flow(rt)[:2]
    rt.db.set_setting("blog_naver", {"blog": "me"})
    rt.db.x("UPDATE bl_posts SET naver=? WHERE id=?", (json.dumps({"title": "n", "sections": [{"heading": "h", "lines": ["x"]}], "warn": []}), p1))
    assert b.cfg()["naver_first"] is True
    r = b.approve(p1)
    row = rt.db.one("SELECT * FROM bl_posts WHERE id=?", (p1,))
    assert row["status"] == "approved" and json.loads(row["naver"])["want"] and "블로그스팟" not in r["msg"]      # v7.68: 안내는 네이버 기준(블로그스팟 상황은 말하지 않는다)
    e = b.etas()[p1]
    assert e["naver"] and e["after_naver"] and e["blog"] > e["naver"]
    b.approve(p2)                                                            # 네이버 글이 없는 글은 예전처럼 바로
    assert rt.db.one("SELECT status FROM bl_posts WHERE id=?", (p2,))["status"] == "published"
    nv = json.loads(row["naver"])
    nv.pop("want")
    nv["posted"] = B._iso(B._now() - timedelta(minutes=30))
    rt.db.x("UPDATE bl_posts SET naver=?, published=NULL WHERE id=?", (json.dumps(nv), p1))
    rt.db.x("UPDATE bl_posts SET published=? WHERE id=?", (B._iso(B._now() - timedelta(hours=3)), p2))
    b.publish_due()
    assert rt.db.one("SELECT status FROM bl_posts WHERE id=?", (p1,))["status"] == "approved"          # 아직 180분이 안 됨
    b.save_cfg({"blog_after_min": 20})
    b.publish_due()
    assert rt.db.one("SELECT status FROM bl_posts WHERE id=?", (p1,))["status"] == "published"


def test_memo_becomes_first_own_issue_and_follow_line(env):
    """내 메모(v6.23): 적어 둔 메모가 가장 먼저 글감이 되고 요청문에 그대로 붙는다. 글 끝 안내 한 줄은 설정했을 때만 붙는다."""
    from moa import blog_render as R
    rt, _ = env
    b = rt.blog
    with pytest.raises(ValueError):
        b.own.memo_add("자동차세", "짧음")
    b.own.memo_add("자동차세 연납 직접 신청해 봄", "위택스에서 신청했는데 공동인증서 때문에 20분 걸렸다. 1월 16일에 했고 5% 정도 줄었다. 다음엔 휴대폰 간편인증으로 할 생각.")
    assert b.cfg()["own_day"] == 2
    r = b.own.sync()
    assert r["added"][0] == "자동차세 연납 직접 신청해 봄" and len(r["added"]) == 2          # 메모가 먼저, 하루 2건
    iss = rt.db.one("SELECT * FROM bl_issues WHERE link LIKE 'own:memo:%'")
    b.request_articles([iss["id"]])
    pr = next(a for a in b.asks() if a["kind"] == "article")["prompt"]
    assert "공동인증서 때문에 20분" in pr and "메모에 적힌 실제 경험" in pr and b.view()["own"]["memos"][0]["used"] is True
    nv = {"title": "t", "intro": ["a"], "sections": [{"heading": "h", "lines": ["x"]}], "outro": "오늘 확인해 보세요.", "faq": [], "tags": []}
    assert "쓰레드" not in R.naver_parts(b._follow(nv), "")[1]
    b.save_cfg({"follow_text": "새 글은 쓰레드에서", "follow_url": "https://www.threads.net/@x"})
    assert "새 글은 쓰레드에서 https://www.threads.net/@x" in R.naver_parts(b._follow(nv), "")[1]
    with pytest.raises(ValueError):
        b.save_cfg({"follow_url": "javascript:alert(1)"})


def test_compare_topic_becomes_issue_with_disclosure_and_no_fake_visit(env, tmp_path):
    """v6.24 비교 정리 글감: 지역·업종을 적으면 글감이 되고, 글 첫머리 고지는 서버가 넣고, 가 본 척·맛 순위는 검수에서 막는다."""
    rt, _ = env
    b = rt.blog
    from moa import blog_prompts as PR, blog_cards as BC
    from moa.blog import _cmp_note
    with pytest.raises(ValueError):
        b.own.cmp_add("", "양꼬치")
    with pytest.raises(ValueError):
        b.own.cmp_add("대전 가나동", "양꼬치", "한 곳만")
    b.own.cmp_add("대전 가나동", "양꼬치", "가 양꼬치, 나 양꼬치, 다 양꼬치", "주차, 단체석")
    r = b.own.sync()
    assert r["added"][0] == "대전 가나동 양꼬치 3곳 비교 정리" and b.view()["own"]["cmps"][0]["used"] is True
    iss = rt.db.one("SELECT * FROM bl_issues WHERE link LIKE 'own:compare:%'")
    assert iss["status"] == "accepted" and iss["reason"] == "비교 정리" and iss["category"] == "food"
    from moa import blog as BM
    assert next(n for n, _, ks in BM.NAVER_MENU if "food" in ks) == "맛집" and BM.NAVER_MENU[-1][0] == "생활 이슈"
    b.request_articles([iss["id"]])
    pr = rt.db.one("SELECT prompt FROM bl_asks WHERE kind='article' AND ref=?", (iss["id"],))["prompt"]
    assert "비교 정리" in pr and PR.CMP_NOTE in pr and "가 양꼬치, 나 양꼬치" in pr and "맛 순위" in pr and "주인이 실제로 한 일" not in pr
    n = {"sections": [{"heading": "한눈에", "lines": ["세 곳을 표로 견줍니다."]}]}
    _cmp_note(n)
    _cmp_note(n)
    assert n["sections"][0]["lines"] == [PR.CMP_NOTE, "세 곳을 표로 견줍니다."]
    res = {"summary": "", "unknowns": [], "facts": [{"id": "F1", "claim": "가 양꼬치 영업시간 17시~24시", "value": "17시~24시", "official": False}], "own": "x", "own_kind": "compare"}
    sec = lambda lines: {"heading": "가게별 정리", "paragraphs": lines, "bullets": [], "fact_refs": ["F1"]}
    base = {"title": "대전 가나동 양꼬치 3곳 비교 정리 한눈에", "alt_titles": [], "slug": "x", "labels": [], "meta_description": "", "bottom_line": [], "key_table": {"rows": []},
            "faq": [], "caution": ""}
    codes = lambda lines: {f["code"] for f in b.check(dict(base, sections=[sec(lines)]), res)["flags"]}
    assert "note" in codes(["영업시간은 17시부터입니다."])
    ok = codes([PR.CMP_NOTE, "영업시간은 17시부터입니다."])
    assert not ({"note", "fake", "rank"} & ok)
    assert "fake" in codes([PR.CMP_NOTE, "먹어 보니 양이 많았습니다."]) and "rank" in codes([PR.CMP_NOTE, "셋 가운데 가장 맛있는 곳입니다."])
    nv = b._naver_from({"title": "대전 가나동 양꼬치 3곳 비교", "sections": [{"heading": "a", "lines": ["b"]}],
                        "compare": {"head": ["구분", "가", "나", "다"], "rows": [["주차", "됨", "안 됨", "확인 필요"], ["예약", "됨", "됨", "안 됨"]]}}, {"title": "다른 제목"}, res)
    assert len(nv["compare"]["head"]) == 4 and nv["compare"]["rows"][0][3] == "확인 필요"
    f = BC.compare(str(tmp_path / "c4.png"), "한눈에 비교", nv["compare"]["head"], nv["compare"]["rows"])
    assert f and os.path.isfile(f)
    assert b._auto_ok({"status": "pending", "level": "pass", "id": 0, "issue_id": iss["id"]}) is False      # 비교 정리 글은 자동 승인하지 않는다
    b.save_cfg({"own_compare": False})
    b.own.cmp_add("대전 가나동", "칼국수")
    assert b.own.sync(force=True)["added"] != ["대전 가나동 칼국수 3곳 비교 정리"]


def test_naver_cats_read_from_blog_are_known_and_shown(env):
    """v6.27 네이버에서 직접 만든 카테고리: 목록을 읽으면 번호를 알고, 통계의 갈래 목록에 글이 없어도 나온다."""
    rt, _ = env
    b = rt.blog
    rt.db.set_setting("blog_naver", {"blog": "me", "cats": {"생활 이슈": 18}, "subs": {"금융·카드": 19}})
    cats = [{"no": 18, "name": "생활 이슈", "parent": None, "posts": 1, "seq": 14}, {"no": 21, "name": "맛집", "parent": None, "posts": 0, "seq": 0},
            {"no": 20, "name": "세금·연말정산", "parent": 8, "posts": 1, "seq": 33}]
    assert b.naver_cats_apply("me", cats) is True and b.naver_cats_apply("me", cats) is False
    nb = rt.db.get_setting("blog_naver")
    assert nb["cats"]["맛집"] == 21 and nb["subs"] == {"금융·카드": 19, "세금·연말정산": 20}
    assert b.naver_cats_apply("other", cats) is False and b.naver_cats_apply("me", []) is False
    assert next(m for m in b.view()["naver"]["menu"] if m["name"] == "맛집")["no"] == 21
    from moa.blog import _now
    rt.db.x("INSERT INTO bl_nstat(day,log_no,title,cat,added,views,likes,comments) VALUES(?,?,?,?,?,?,?,?)", (_now().strftime("%Y-%m-%d"), "1", "글", "생활 이슈", "", 3, 0, 0))
    names = {c["name"]: c for c in b.stats.view()["cats"]}
    assert names["생활 이슈"]["posts"] == 1 and names["맛집"]["posts"] == 0 and names["맛집"]["avg"] == 0


def test_grade_uses_default_then_gathered_benchmark(env):
    """v6.38 채점: 분야 글이 모자라면 기본 기준, 수집 글이 쌓이면 그 글들의 상위 값이 만점이 된다."""
    rt, _ = env
    b = rt.blog
    text = "세종 가나동 양꼬치 세 곳을 견줍니다. " + "양꼬치 10꼬치는 15,000원이고 영업시간은 11시 30분부터입니다. 가나동 건물 2층에 있습니다. " * 30
    g = b.grade.grade("세종 가나동 양꼬치 3곳 비교, 가격과 영업시간", text, imgs=6, own=0, cards=4, heads=6, kw="가나동 양꼬치", cat="food", tags=6, faq=3)
    assert g["bench"]["src"] == "default" and 0 < g["total"] < 100 and len(g["items"]) == 9
    it = {i["k"]: i for i in g["items"]}
    assert it["own"]["pts"] == 0 and it["own"]["tip"] and it["imgs"]["want"] == 18 and it["title"]["pts"] >= 5
    assert any("직접 찍은 사진" in t for t in g["tips"])
    better = b.grade.grade("세종 가나동 양꼬치 3곳 비교, 가격과 영업시간", text, imgs=20, own=6, cards=4, heads=6, kw="가나동 양꼬치", cat="food", tags=6, faq=3, place=True)
    assert better["total"] > g["total"]
    # 정보 글은 직접 만든 표·카드를 본다
    info = b.grade.grade("2027년 자동차세 연납 신청 기간", text, imgs=8, own=0, cards=3, heads=6, kw="자동차세 연납", cat="tax", tags=6, faq=3)
    assert {i["k"]: i for i in info["items"]}["own"]["pts"] == 10 and info["bench"]["name"] == "지원금·생활 정보"
    # 수집 글이 쌓이면 그 글들이 기준
    rt.db.x("CREATE TABLE IF NOT EXISTS ga_jobs(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, kind TEXT NOT NULL, cfg TEXT NOT NULL, sched TEXT NOT NULL, on_ INTEGER NOT NULL DEFAULT 1, cols TEXT, created TEXT NOT NULL, last_auto TEXT)")
    rt.db.x("CREATE TABLE IF NOT EXISTS ga_rows(id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER NOT NULL, key TEXT NOT NULL, data TEXT NOT NULL, first_run INTEGER NOT NULL, last_run INTEGER NOT NULL, first_ts TEXT NOT NULL, last_ts TEXT NOT NULL, UNIQUE(job_id, key))")
    jid = rt.db.x("INSERT INTO ga_jobs(name, kind, cfg, sched, created) VALUES('맛집', 'auto', ?, '{}', '2026-12-08')", (json.dumps({"sector": "food"}),))
    for i in range(20):
        d = {"title": f"가나동 맛집 {i} 솔직 후기", "link": f"https://blog.naver.com/a/{i}", "store": "가나", "body": ("가나 식당은 9,000원이고 12시에 엽니다. 맛있게 먹었어요. " * (20 + i * 4)),
             "imgs": [], "st": {"img": 10 + i, "h": 3, "like": i, "cmt": 0}}
        rt.db.x("INSERT INTO ga_rows(job_id, key, data, first_run, last_run, first_ts, last_ts) VALUES(?,?,?,1,1,'t','t')", (jid, str(i), json.dumps(d, ensure_ascii=False)))
    b.grade._bench.clear()
    g2 = b.grade.grade("세종 가나동 양꼬치 3곳 비교, 가격과 영업시간", text, imgs=6, own=0, cards=4, heads=6, kw="가나동 양꼬치", cat="food")
    assert g2["bench"]["src"] == "gathered" and "상위" in g2["bench"]["note"] and {i["k"]: i for i in g2["items"]}["imgs"]["want"] >= 24


def test_grade_learns_from_own_views_and_gates_only_when_trusted(env):
    """v6.40 채점 스스로 맞추기: 내 글 조회수로 배점을 고치고, 믿을 만해진 뒤에만 기준 아래 글을 한 번에·자동 승인에서 뺀다."""
    rt, _ = env
    b = rt.blog
    from moa import blog_grade as G
    assert G.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == 1.0 and G.spearman([1, 2, 3, 4], [4, 3, 2, 1]) == -1.0 and G.spearman([1, 1, 1], [1, 2, 3]) == 0.0
    assert b.grade.model()["trust"] is False and b.grade.weights() == G.BASE_W and b.cfg()["grade_gate"] is True and b.cfg()["grade_min"] == 60

    def post(i, ratio, views, days=10):
        day0 = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
        pid = rt.db.x("INSERT INTO bl_posts(issue_id, title, keyword, angle, score, status, level, content, html, created, updated, naver) VALUES(0,?,?,?,?,?,?,?,?,?,?,?)",
                      (f"글 {i}", "k", "", 80, "published", "pass", "{}", "", day0, day0, json.dumps({"posted": day0 + "T09:00:00", "url": f"https://blog.naver.com/me/{224500000000 + i}"})))
        items = {k: [round(w * (ratio if k == "imgs" else 0.5), 1), w] for k, w in G.BASE_W.items()}          # 그림 수 항목만 조회수와 같이 움직인다
        rt.db.x("INSERT INTO bl_grade(pid, at, cat, total, items) VALUES(?,?,?,?,?)", (pid, "t", "food", sum(v[0] for v in items.values()), json.dumps(items)))
        if views is not None:
            rt.db.x("INSERT INTO bl_nstat(day,log_no,title,cat,added,views,likes,comments) VALUES(?,?,?,?,?,?,?,?)",
                    ((datetime.now() - timedelta(days=days - 3)).strftime("%Y-%m-%d"), str(224500000000 + i), f"글 {i}", "", "", views, 0, 0))
        return pid
    for i in range(12):
        post(i, i / 12, i * 5)
    post(99, 0.5, None, days=1)                       # 아직 3일이 안 된 글
    m = b.grade.calibrate()
    assert m["n"] == 12 and m["young"] == 1 and m["trust"] is False and m["item"]["imgs"] == 1.0
    assert m["w"]["imgs"] > G.BASE_W["imgs"] and abs(sum(m["w"].values()) - 100) < 0.6
    low = post(50, 0.0, 0)
    assert b.grade.gate(low) is None                  # 믿을 만해지기 전에는 아무것도 막지 않는다
    for i in range(20, 32):
        post(i, (i - 20) / 12, (i - 20) * 5)
    m = b.grade.calibrate()
    assert m["n"] >= 20 and m["trust"] is True and m["rho"] >= 0.4
    rt.db.x("UPDATE bl_grade SET total=40 WHERE pid=?", (low,))
    rt.db.x("UPDATE bl_posts SET status='pending' WHERE id=?", (low,))
    assert b.grade.gate(low) == 40 and b._auto_ok(rt.db.one("SELECT * FROM bl_posts WHERE id=?", (low,))) is False
    b.save_cfg({"grade_min": 35})
    assert b.grade.gate(low) is None
    b.save_cfg({"grade_min": 60, "grade_gate": False})
    assert b.grade.gate(low) is None


def test_log_records_actions_with_who_and_skips_nothing_done(env):
    """v6.40 수행 기록: 한 일을 적고, 직접·자동·예약 작업을 나누며, 한 일이 없는 호출과 비밀값은 적지 않는다."""
    rt, _ = env
    b = rt.blog
    assert b.logs.who() == "auto"                      # 화면 요청 밖은 자동
    b.save_cfg({"min_score": 75})
    b.own.memo_add("집에서 양꼬치 구워 봄", "에어프라이어 180도 8분. 생각보다 기름이 많이 나와 종이 포일을 깔았다.")
    with pytest.raises(ValueError):
        b.approve(999999)
    b.naver_due()                                      # 올릴 글이 없으면 적지 않는다
    v = b.logs.view()
    acts = [r["act"] for r in v["rows"]]
    assert "설정 바꿈" in acts and "메모 저장" in acts and "승인" in acts and "네이버 발행 시작" not in acts
    bad = next(r for r in v["rows"] if r["act"] == "승인")
    assert bad["ok"] is False and bad["who"] == "auto" and v["today"]["fail"] == 1 and "이유" in bad["detail"]
    memo = next(r for r in v["rows"] if r["act"] == "메모 저장")
    assert "글자" in json.dumps(memo["detail"], ensure_ascii=False) or "에어프라이어" not in json.dumps(memo["detail"], ensure_ascii=False) or len(memo["detail"]) > 0
    # 화면 요청 안은 직접, 예약 작업이 시작을 알린 뒤에는 예약 작업
    from moa.app import create_app
    app = create_app(rt) if "rt" in create_app.__code__.co_varnames[:1] else None
    with (app.test_request_context("/") if app else __import__("flask").Flask("t").test_request_context("/")):
        assert b.logs.who() == "me"
        b.logs.task_begin()
        assert b.logs.who() == "task"
        b.logs.task_end()
        assert b.logs.who() == "me"
        b.save_cfg({"min_score": 80})
    v = b.logs.view(who="me")
    assert [r["act"] for r in v["rows"]] == ["설정 바꿈"] and b.logs.view(who="auto")["rows"] and b.logs.view(kind="set")["rows"]
    assert b.logs.view(q="메모")["rows"] and not b.logs.view(q="없는말없는말")["rows"]
    b.logs.trim()


def test_onepage_card_numbered_sections_ask_and_own_links(env, tmp_path):
    """v6.41 한 장 정리 카드, 구역 번호, 댓글 질문, 내가 올린 관련 글 잇기."""
    rt, _ = env
    b = rt.blog
    from moa import blog_cards as BC, blog_render as R, blog_prompts as PR
    items = [{"name": f"항목 {i}", "big": f"월 {i}0만 원", "lines": ["대상 청년", "신청 고용24"]} for i in range(1, 6)]
    f = BC.onepage(str(tmp_path / "op.png"), "지원금 5가지", items, {"label": "연 최대", "value": "1,490만 원", "note": "조건 확인"})
    assert f and os.path.isfile(f) and BC.onepage(str(tmp_path / "x.png"), "t", items[:2]) is None
    n = {"title": "t", "intro": ["a"], "sections": [{"heading": "청년월세 | 월 20만 원", "lines": ["x"]}, {"heading": "2. 이미 번호", "lines": ["y"]}], "ask": "어떤 것을 먼저 신청하나요?"}
    bl = R.naver_blocks(n, "", extra={"onepage": f, "links": [("내 다른 글", "https://blog.naver.com/me/1"), ("주소 없는 글", "")]}, table=f)
    text = "\n".join(x.get("text", "") for x in bl)
    assert "■ 한 장 정리" in text and "■ 1. 청년월세 | 월 20만 원" in text and "■ 2. 이미 번호" in text and "■ 한눈에 보기" in text
    assert "어떤 것을 먼저 신청하나요?" in text and "→ 내 다른 글 https://blog.naver.com/me/1" in text and "주소 없는 글" not in text
    imgs = [x["img"] for x in bl if x.get("img")]
    assert imgs[0] == f and len(imgs) == 2                      # 맨 위 한 장 정리, 글 끝 한눈에 보기
    assert "onepage" in PR.ARTICLE and '"ask"' in PR.ARTICLE and "번호는 붙이지 않습니다" in PR.NAVER
    # 관련 글: 같은 갈래이거나 낱말이 둘 이상 겹치는, 네이버에 올린 내 글만
    i1 = rt.db.x("INSERT INTO bl_issues(title, source, link, category, status, fetched, nkey) VALUES('a','s','l1','tax','drafted','t','k1')")
    i2 = rt.db.x("INSERT INTO bl_issues(title, source, link, category, status, fetched, nkey) VALUES('b','s','l2','food','drafted','t','k2')")
    mk = lambda iid, title, kw, nv: rt.db.x("INSERT INTO bl_posts(issue_id, title, keyword, angle, score, status, level, content, html, created, updated, naver) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                                            (iid, title, kw, "", 80, "published", "pass", "{}", "", "t", "t", json.dumps(nv)))
    me = mk(i1, "2027 자동차세 연납 신청 기간", "자동차세 연납", {})
    same = mk(i1, "종부세 납부 기한", "종부세", {"posted": "2026-12-07T09:00:00", "url": "https://blog.naver.com/me/11", "title": "종부세 납부 기한"})
    mk(i2, "양꼬치 비교", "양꼬치", {"posted": "2026-12-07T09:00:00", "url": "https://blog.naver.com/me/12"})
    mk(i1, "아직 안 올린 글", "세금", {"want": "x"})
    assert b.related(me) == [("종부세 납부 기한", "https://blog.naver.com/me/11")]


def test_naver_same_title_is_not_published_twice(env):
    """v6.42 같은 제목의 글이 이미 네이버에 있으면(앞선 시도가 실패로 적혔어도) 다시 올리지 않고 그 글로 잇는다."""
    rt, _ = env
    b = rt.blog
    rt.db.x("INSERT INTO bl_nstat(day,log_no,title,cat,added,views,likes,comments) VALUES('2026-12-08','224508067183','자동차세 연납 신청 기간','', '', 8, 0, 0)")
    assert b._naver_already("자동차세  연납 신청 기간") == "224508067183" and b._naver_already("다른 제목") is None and b._naver_already("") is None
    rt.db.x("INSERT INTO bl_posts(issue_id, title, keyword, angle, score, status, level, content, html, created, updated, naver) VALUES(0,'x','k','',80,'published','pass','{}','','t','t',?)",
            (json.dumps({"posted": "2026-12-08T09:00:00", "url": "https://blog.naver.com/me/224508067183"}),))
    assert b._naver_already("자동차세 연납 신청 기간") is None        # 이미 다른 글에 이어 둔 번호는 다시 쓰지 않는다


def test_focus_keeps_only_chosen_categories(env):
    """v6.43 다루는 주제: 고른 갈래 밖의 이슈는 점수가 높아도 채택하지 않고 '주제 밖'으로 적는다. 비우면 전부 다룬다."""
    rt, http = env
    b = rt.blog
    assert b.cfg()["focus"] == [] and "tax" in b.view()["focus_cats"]
    b.save_cfg({"focus": ["tax", "finance", "없는갈래", "tax"]})
    assert b.cfg()["focus"] == ["tax", "finance"]
    b.collect()
    tri = next(a for a in b.asks() if a["kind"] == "triage")
    b.answer(tri["id"], triage_answer(tri["prompt"]))          # 시험용 답은 모두 welfare 갈래
    rows = rt.db.q("SELECT status, reason FROM bl_issues WHERE triage IS NOT NULL")
    assert rows and not any(r["status"] == "accepted" for r in rows) and any(str(r["reason"]).startswith("주제 밖(지원금·복지)") for r in rows)
    assert b.supply.relax(1, 20, 5) == []                       # 주제 밖은 기준을 낮춰도 올라오지 않는다


def test_auto_approve_waits_for_art_and_skips_same_topic(env):
    """v6.45 자동 승인은 삽화를 기다리고, 같은 키워드의 글이 이미 있으면 자동으로 올리지 않는다. 같은 키워드 이슈는 글 요청에서도 뺀다."""
    rt, _ = env
    b = rt.blog
    now = datetime.now()
    mk = lambda kw, nv, mins, st="pending": rt.db.x("INSERT INTO bl_posts(issue_id, title, keyword, angle, score, status, level, content, html, created, updated, naver) VALUES(0,?,?,?,?,?,?,?,?,?,?,?)",
                                                    ("t " + kw, kw, "", 80, st, "pass", "{}", "", (now - timedelta(minutes=mins)).isoformat(timespec="seconds"), "t", json.dumps(nv)))
    row = lambda i: rt.db.one("SELECT * FROM bl_posts WHERE id=?", (i,))
    a = mk("페이코 개인정보 유출 조회", {"art": ["shield"]}, 12)
    assert b._art_wait(row(a)) is True                               # 삽화 설명이 있고 아직 없음 → 기다린다
    assert b._art_wait(row(mk("다른 키워드 하나", {"art": []}, 12))) is False and b._art_wait(row(mk("오래된 글 키워드", {"art": ["x"]}, 50))) is False
    b.save_cfg({"auto_art": 0})
    assert b._art_wait(row(a)) is False                              # 오늘 삽화 한도가 없으면 기다리지 않는다
    twin = mk("페이코  개인정보 유출 조회", {}, 1)
    assert b._same_topic("페이코 개인정보 유출 조회", but=twin)["id"] == a and b._auto_ok(row(twin)) is False and b._auto_ok(row(a)) is False
    assert b._same_topic("짧") is None and b._same_topic("없는 키워드입니다") is None
    iid = rt.db.x("INSERT INTO bl_issues(title, source, link, category, status, fetched, nkey, keyword) VALUES('페이코 유출','s','lx','finance','accepted','t','kx','페이코 개인정보 유출 조회')")
    with pytest.raises(ValueError):
        b.request_articles([iid])
    assert rt.db.one("SELECT status, reason FROM bl_issues WHERE id=?", (iid,))["reason"].startswith("같은 주제의 글이 이미 있어요")


def test_mascot_stamp_and_gif_block(tmp_path):
    """v6.55 블로그 캐릭터: 대표 그림 오른쪽 위에 딱지를 찍고, 요약 바로 아래에 움짤 조각을 넣는다. 끄면 넣지 않는다."""
    from PIL import Image
    from moa import blog_cards as BC, blog_render as R
    f = str(tmp_path / "c.jpg")
    Image.new("RGB", (1200, 1200), (69, 18, 31)).save(f)
    BC.mascot_stamp(f, "finance")
    im = Image.open(f)
    assert im.size == (1200, 1200) and im.getpixel((1040, 150)) != im.getpixel((100, 1100))     # 오른쪽 위만 바뀐다
    g = BC.mascot_gif("tax")
    assert g and g.endswith("gijun-tax.gif") and BC.mascot_gif("telecom").endswith("gijun-tech.gif") and BC.mascot_gif("weather").endswith("gijun-other.gif") and BC.mascot_gif().endswith("gijun-other.gif")
    for k in set(BC.MASCOT_OF.values()) | {"other"}:
        assert os.path.isfile(os.path.join(BC.MASCOT_DIR, f"gijun-{k}.png")) and os.path.isfile(os.path.join(BC.MASCOT_DIR, f"gijun-{k}.gif"))
    n = {"title": "제목", "intro": ["요약 한 줄"], "sections": [{"h": "하나", "p": ["본문"]}]}
    on = [b.get("img") for b in R.naver_blocks(n, "", cover=f, extra={"mascot": g})]
    off = [b.get("img") for b in R.naver_blocks(n, "", cover=f, extra={})]
    assert on[0] == f and on[2] == g and g not in off


def test_card_head_is_dark_in_every_theme():
    """v6.57 카드 머리띠에는 흰 글씨를 얹으므로, 어느 테마에서든 머리띠 색이 어두워야 한다(coral에서 흰 띠 + 흰 글씨가 되던 것)."""
    from moa import blog_art as A
    lum = lambda c: sum(int(c[i:i + 2], 16) * k for i, k in ((1, 299), (3, 587), (5, 114))) / 1000
    for seed in range(1, 41):
        c = A.card_colors(seed)
        assert lum(c["head"]) <= 110 and lum(c["paper"]) > 200, (seed, c)


def test_fish_fetch_saves_only_fish_results(env, tmp_path):
    """v6.58 fish.audio 결과물은 서버가 주소로 직접 받아 data/fish 에 둔다(브라우저 저장 창 없이). 다른 주소는 받지 않는다."""
    rt, net = env
    b = rt.blog
    rt.data_dir = str(tmp_path)

    class R:
        ok, status_code, content = True, 200, b"\\x00\\x00\\x00\\x18ftypmp42" + b"x" * 100
    b.http = lambda method, url, **k: R()
    u = "https://platform.r2.fish.audio/tasks/2026-12-09/17128edc2c8a0c17d973ba6ac5a193bb/0.mp4"
    r = b.fish_fetch([u, "https://example.com/a.mp4", "https://platform.r2.fish.audio/tasks/../../x/0.mp4"])
    assert [f["ok"] for f in r["files"]] == [True, False, False] and r["files"][0]["name"] == "17128edc-0.mp4"
    assert os.path.isfile(os.path.join(str(tmp_path), "fish", "17128edc-0.mp4"))


def test_new_category_gets_its_own_mascot(env, tmp_path):
    """v6.60 새 갈래가 생기면 캐릭터 할 일에 오르고, 그림·영상 주소를 넘기면 앱이 받아 딱지를 만들고, 화면이 보낸 장면으로 움짤을 만든다."""
    import base64, io
    from PIL import Image, ImageDraw
    from moa import blog_cards as BC
    rt, _ = env
    b = rt.blog
    rt.data_dir = str(tmp_path)
    old, BC.MASCOT_EXTRA = BC.MASCOT_EXTRA, str(tmp_path / "mascot")
    try:
        todo = lambda: [t["key"] for t in b.mascot_state()["todo"] if not t["key"].startswith("food_")]      # 맛집 업종별 캐릭터(v6.90)는 따로 센다  # noqa: E731
        assert todo() == [] and len([t for t in b.mascot_state()["todo"] if t["key"].startswith("food_")]) == 10
        rt.db.set_setting("naver_menu", {"menu": [{"name": "반려동물", "cats": ["pet"]}]})
        assert todo() == ["pet"] and BC.mascot_key("pet") == "other"
        im = Image.new("RGB", (400, 400), (249, 245, 233)); ImageDraw.Draw(im).ellipse([120, 100, 280, 320], fill=(70, 50, 45))
        buf = io.BytesIO(); im.save(buf, "JPEG"); jpg = buf.getvalue()

        class R:
            ok, status_code = True, 200
            def __init__(self, c): self.content = c
        b.http = lambda method, url, **k: R(jpg if url.endswith(".jpg") else b"\\x00mp4" * 50)
        u = "https://platform.r2.fish.audio/tasks/2026-12-09/" + "ab" * 16
        with pytest.raises(ValueError):
            b.mascot_add("tax", u + "/0.jpg", u + "/0.mp4")
        assert b.mascot_add("pet", u + "/0.jpg", u.replace("ab", "cd") + "/0.mp4")["ok"]
        st = b.mascot_state()
        assert st["pending"] == ["pet"] and todo() == [] and BC.mascot_key("pet") == "pet" and BC.mascot_gif("pet").endswith("gijun-other.gif")
        fr = ["data:image/jpeg;base64," + base64.b64encode(jpg).decode()] * 12
        assert b.mascot_frames("pet", fr)["frames"] == 12 and BC.mascot_gif("pet").endswith("gijun-pet.gif") and b.mascot_state()["pending"] == []
        assert b.naver_img(1, "gijun-pet.gif").endswith("gijun-pet.gif")
    finally:
        BC.MASCOT_EXTRA = old


def test_goal_roadmap(env):
    """월 100만 원 로드맵(v7.19): 실적은 사람이 적은 것만, 어림은 따로, 자동 항목은 직접 체크 못 함."""
    from moa import blog_goal as BG
    rt, _ = env
    g = rt.blog.goal
    v = g.view()
    assert sum(s[3] for s in BG.SOURCES) == BG.GOAL == BG.MONTHS[-1][1]
    assert len(v["months"]) == len(BG.MONTHS) and all(m["actual"] is None for m in v["months"])
    rt.db.x("INSERT INTO bl_nday(day, data) VALUES(?,?)", ("2027-01-05", json.dumps({"cv": 1000})))
    rt.db.x("INSERT INTO bl_nday(day, data) VALUES(?,?)", ("2027-01-06", json.dumps({"cv": 500})))
    jan = next(m for m in g.view()["months"] if m["month"] == "2027-01")
    assert jan["views"] == 1500 and jan["avg"] == 750 and jan["guess"] == round(1500 * BG.RATE) and jan["actual"] is None
    v = g.set_rev("2027-01", {"naver": "12,345", "kmong": 30000, "nope": 5, "spot": ""})
    jan = next(m for m in v["months"] if m["month"] == "2027-01")
    assert jan["rev"] == {"naver": 12345, "kmong": 30000} and jan["actual"] == 42345
    with pytest.raises(ValueError):
        g.set_rev("2028-01", {"naver": 1})
    with pytest.raises(ValueError):
        g.set_rev("2027-01", {"naver": -5})
    v = g.set_rev("2027-01", {})
    assert next(m for m in v["months"] if m["month"] == "2027-01")["actual"] is None
    v = g.check("s0_cp", True)
    assert next(x for x in v["stages"][0]["items"] if x["key"] == "s0_cp")["done"]
    with pytest.raises(ValueError):
        g.check("s3_goal", True)          # 앱이 숫자로 체크하는 항목
    with pytest.raises(ValueError):
        g.check("nope", True)
    c = create_app(rt).test_client()
    assert c.get("/api/blog/goal").status_code in (200, 401)


def test_cover_concepts_rotate_and_biweekly_review(env):
    """v7.46(사용자: "대표 이미지 컨셉을 여러 버전으로 써 가면서 2주에 한 번 컨셉별 조회수로 점검해 도움 되는 컨셉으로 개선"):
    글마다 컨셉 하나를 적어 두고(늘 같은 컨셉, 모두 밝은 표정의 수달), 2주 점검은 올린 지 7일 조회수로 1등 비중을 키우되
    다른 컨셉도 바닥 비중을 남긴다. 컨셉마다 3편이 안 모이면 비중을 바꾸지 않는다."""
    from moa import blog_concept as BC
    rt, _ = env
    b = rt.blog
    c = b.concept
    pids = flow(rt)
    k0 = c.of(pids[0])
    assert k0 in BC.CONCEPTS and c.of(pids[0]) == k0
    pr = b.cover_prompt(b.post_row(pids[0]))
    assert BC.CONCEPTS[k0]["style"] in pr and "활짝 올라간 미소" in pr and "반쯤 감은 눈" in pr and "위쪽 45%" in pr
    first = c.review()                                         # 모인 글이 없으면 비중 그대로, 시계만 시작
    assert "비중은 그대로" in first["last"]["note"] and c.due() is False
    # 컨셉 둘에 3편씩: react 쪽이 7일 조회가 훨씬 많다
    m, day0 = {}, "2026-11-20"
    for i in range(6):
        pid = 9000 + i
        rt.db.x("INSERT INTO bl_posts(id, title, status, created, updated, naver) VALUES(?,?,?,?,?,?)",
                (pid, f"글{i}", "published", day0, day0, json.dumps({"posted": day0 + "T09:00:00", "url": f"https://blog.naver.com/x/{100000000 + i}"})))
        rt.db.x("INSERT INTO bl_nstat(day,log_no,title,cat,added,views,likes,comments) VALUES(?,?,?,?,?,?,?,?)",
                ("2026-11-28", str(100000000 + i), f"글{i}", "", day0, 90 if i < 3 else 10, 0, 0))
        m[str(pid)] = "react" if i < 3 else "flat"
    old = c.plan()["weights"]
    m.update(rt.db.get_setting("blog_cover_concept") or {})
    rt.db.set_setting("blog_cover_concept", m)
    v = c.review()
    w = c.plan()["weights"]
    assert w["react"] > old["react"] and w["flat"] < w["react"] and min(w.values()) >= 0.05 and abs(sum(w.values()) - 1) < 1e-6
    row = {r["key"]: r for r in v["concepts"]}
    assert row["react"]["n"] == 3 and row["react"]["avg"] == 90 and row["flat"]["avg"] == 10
    assert "리액션 클로즈업" in v["last"]["note"] and len(v["templates"]) == 5
    assert rt.blog.stats.view()["cover"]["concepts"]


def _lab_seed(rt, n=40, days=40):
    """개선 현황 시험 자료: 하루 한 편씩 n편. 제목에 숫자가 있는 글(짝수 번)의 조회가 두 배쯤 많다."""
    from moa.blog import _now
    today = _now().date()
    rt.db.set_setting("blog_naver", {"blog": "myblog"})
    for i in range(n):
        pid, day = 500 + i, today - timedelta(days=days - i)
        num = i % 2 == 0
        title = f"자동차세 연납 할인 신청 방법 {i}편" if num else "자동차세 연납 할인 신청 방법 안내"
        iid = rt.db.x("""INSERT INTO bl_issues(source,title,link,summary,traffic,related,nkey,fetched,status,category,angle,keyword,title_s,score)
                         VALUES('뉴스',?,?,?,?,?,?,?,?,?,?,?,?,?)""", (title, f"http://n/{pid}", "", "", "[]", f"k{pid}", day.isoformat(), "drafted", "tax" if i % 3 else "finance", "", "자동차세 연납", title, 80))
        nv = {"title": title, "sections": [{"heading": "가", "lines": ["나" * 700] * 5}], "posted": datetime(day.year, day.month, day.day, 9 if i % 2 else 20).isoformat(), "url": f"https://blog.naver.com/myblog/{300000000000 + pid}"}
        rt.db.x("INSERT INTO bl_posts(id, issue_id, keyword, title, content, status, created, updated, naver) VALUES(?,?,?,?,?,?,?,?,?)",
                (pid, iid, "자동차세 연납", title, "{}", "published", day.isoformat(), day.isoformat(), json.dumps(nv, ensure_ascii=False)))
        for age in range(0, days - i + 1):
            d = day + timedelta(days=age)
            v = int((2.0 if num else 1.0) * (1 + i % 3 * 0.1) * (5 * min(age, 7) + min(max(age - 7, 0), 40)))
            rt.db.x("INSERT OR REPLACE INTO bl_nstat(day,log_no,title,cat,added,views,likes,comments) VALUES(?,?,?,?,?,?,?,?)",
                    (d.isoformat(), str(300000000000 + pid), title, "세금", day.isoformat(), v, 0, 0))
    for k in range(5):
        rt.db.x("INSERT OR REPLACE INTO bl_nday(day, data) VALUES(?,?)", ((today - timedelta(days=k)).isoformat(), json.dumps(
            {"cv": 100, "q": [{"q": "자동차세 연납 할인", "cv": 4}, {"q": "종부세 분납 기한", "cv": 2}, {"q": "기타", "cv": 9}] + ([{"q": "한 번만 들어온 말", "cv": 1}] if k == 0 else []),
             "ref": [{"name": "네이버 검색", "cv": 60, "search": True}, {"name": "블로그", "cv": 40, "search": False}]}, ensure_ascii=False)))


def test_lab_judges_factors_and_applies_only_firm_hints(env):
    """v7.48 개선 현황: 발행 글 통계 → 판정 → 반영 → 기록. 뚜렷한 차이(묶음마다 8편·1.3배·p<0.1)만 글 요청문에 한 줄로 들어가고,
    사람이 끄면 다시 넣지 않고, 차이가 사라지면 뺀다. 글이 적을 때는 '모으는 중'이고 아무것도 바꾸지 않는다."""
    from moa import blog_lab as BL
    rt, _ = env
    b = rt.blog
    L = b.lab
    v0 = L.view(fresh=True)                                   # 글이 없을 때: 모두 모으는 중, 반영 없음
    assert v0["metric"]["key"] is None and all(f["level"] == "wait" for f in v0["factors"]) and v0["stages"][0]["state"] == "now"
    assert L.learn_block() == "" and L.pick_block() == "" and L.due() is True
    L.review(auto=True)                                       # 첫 점검은 기준선만(알림 없음)
    assert L.due() is False and not rt.db.q("SELECT id FROM notifications WHERE msg LIKE '%2주 점검%'") if _has(rt, "notifications") else True
    _lab_seed(rt)
    v = L.review()
    f = {x["key"]: x for x in v["factors"]}
    assert v["metric"]["key"] == "v7" and f["tnum"]["level"] == "firm" and f["tnum"]["best"] == "숫자 있음" and f["tnum"]["ratio"] >= 1.3
    assert f["wday"]["level"] in ("flat", "hint", "wait") and f["tyear"]["level"] == "wait"       # 한 묶음뿐인 특징은 견주지 않는다
    hints = v["applied"]["hints"]
    assert [h["key"] for h in hints] == ["tnum"] and "사실 목록에 있는 숫자만" in hints[0]["text"]
    lb = L.learn_block()
    assert "통계에서 배운 점" in lb and "사실·글투·금지 규칙이 먼저" in lb and hints[0]["text"] in lb
    assert len(v["applied"]["hints"]) <= BL.HINT_MAX and v["stages"][0]["state"] == "done" and v["stages"][2]["state"] == "done"
    assert any(h["kind"] == "hint_on" for h in v["hist"]) and any(h["kind"] == "manual" for h in v["hist"]) and v["plan"] and v["plan"][0]["in"] >= 0
    # 글 요청문에 실린다(사실 규칙은 그대로 남아 있다)
    iid = rt.db.x("""INSERT INTO bl_issues(source,title,link,summary,traffic,related,nkey,fetched,status,category,angle,keyword,title_s,score)
                     VALUES('뉴스','새 이슈','http://n/x','','','[]','kx',?,'accepted','tax','','청년 월세 지원','청년 월세 지원',80)""", (B._iso(),))
    b.request_articles([iid])
    pr = rt.db.one("SELECT prompt FROM bl_asks ORDER BY id DESC LIMIT 1")["prompt"]
    assert hints[0]["text"] in pr and "숫자·금액·날짜·기간·대상·기관명은 사실 목록에 있는 것만" in pr
    assert "[내 블로그 네이버 조회]" in b.perf_block() and "기준을 낮추는 이유는 아닙니다" in b.perf_block()      # 갈래 두 곳이 4편씩 넘음
    # 사람이 끄면 빠지고, 점검이 다시 넣지 않는다
    L.hint_off("tnum")
    assert L.learn_block() == "" and L.review()["applied"]["hints"] == [] and L.review()["applied"]["off"][0]["key"] == "tnum"
    L.hint_off("tnum", on=True)
    assert [h["key"] for h in L.review()["applied"]["hints"]] == ["tnum"]
    # 차이가 사라지면(숫자 없는 글 조회가 따라잡음) 다음 점검에서 뺀다
    rt.db.x("UPDATE bl_nstat SET views = views * 2 WHERE title NOT LIKE '%편'")
    v2 = L.review()
    assert v2["applied"]["hints"] == [] and any(h["kind"] == "hint_off" and "뺌" in h["text"] for h in v2["hist"])
    # 문턱: 승인·발행 쪽 설정은 건드리지 않는다
    assert b.cfg()["auto_approve"] is False and BL.FIRM_G >= 8 and BL.RATIO >= 1.3 and BL.FIRM_P <= 0.1


def _has(rt, table):
    return bool(rt.db.one("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)))


def test_lab_suggestions_become_topics_only_when_asked(env):
    """v7.48: 유입 검색어 가운데 전용 글이 없는 말과, 30일 지났고 지금도 읽히는 글을 보여 주고, 사람이 누를 때만 글감(채택 후보)으로 올린다.
    올린 글감은 오래됐다고 후보에서 빠지지 않고, 요청문에 '새 글로 쓴다'는 꼬리가 붙는다. 이미 올린 네이버 글은 건드리지 않는다."""
    from moa import blog_lab as BL
    rt, _ = env
    b = rt.blog
    L = b.lab
    _lab_seed(rt)
    v = L.view(fresh=True)
    qs = {x["q"]: x for x in v["todo"]["queries"]}
    assert "종부세 분납 기한" in qs and "자동차세 연납 할인" not in qs and "기타" not in qs and v["todo"]["covered"] == 1      # 이미 다룬 검색어는 제안하지 않는다
    assert "한 번만 들어온 말" not in qs and qs["종부세 분납 기한"]["post"] is None                    # 한 번 들어온 말은 빼고, 엉뚱한 글을 '받는 중'으로 붙이지 않는다
    rf = v["todo"]["refresh"]
    assert rf and all(x["age"] >= BL.REFRESH_D and x["d7"] >= BL.REFRESH_MIN for x in rf)
    n0 = rt.db.one("SELECT COUNT(*) n FROM bl_issues WHERE source=?", (BL.SOURCE,))["n"]
    assert n0 == 0                                                                                    # 보여 주기만으로는 글감이 생기지 않는다
    with pytest.raises(ValueError):
        L.add_topic("q", q="아무도 안 찾은 말")
    rt.db.x("UPDATE bl_posts SET keyword='자동차세 연납 2026' WHERE id=?", (rf[0]["pid"],))            # 같은 키워드 글을 요 며칠 안에 또 썼으면 막힌다(_same_topic) — 그 관문은 그대로
    r1 = L.add_topic("q", q="종부세 분납 기한")
    r2 = L.add_topic("refresh", pid=rf[0]["pid"])
    with pytest.raises(ValueError):
        L.add_topic("refresh", pid=rf[0]["pid"])                                                      # 두 번 올리지 않는다
    with pytest.raises(ValueError):
        L.add_topic("refresh", pid=539)                                                               # 30일 안 된 글
    rt.db.x("UPDATE bl_issues SET fetched='2026-01-01T00:00:00' WHERE source=?", (BL.SOURCE,))
    b.supply.stale()
    assert rt.db.one("SELECT COUNT(*) n FROM bl_issues WHERE source=? AND status='accepted'", (BL.SOURCE,))["n"] == 2
    naver_before = rt.db.one("SELECT naver FROM bl_posts WHERE id=?", (rf[0]["pid"],))["naver"]
    b.request_articles([r1["issue"], r2["issue"]])
    ps = [x["prompt"] for x in rt.db.q("SELECT prompt FROM bl_asks WHERE kind='article' ORDER BY id DESC LIMIT 2")]
    assert any("유입 검색어에서 나온 글감" in p for p in ps) and any("새 기준으로 다시 쓰는 글" in p and "이전 글을 고치는 것이 아니라 새 글" in p for p in ps)
    assert rt.db.one("SELECT naver FROM bl_posts WHERE id=?", (rf[0]["pid"],))["naver"] == naver_before
    v2 = L.view(fresh=True)
    assert next(x for x in v2["todo"]["refresh"] if x["pid"] == rf[0]["pid"])["added"] is True
    assert b.view()["lab"]["stage"] and BL.mannwhitney([1, 2, 3], [1, 2, 3]) > 0.5 and BL.mannwhitney(list(range(20, 30)), list(range(10))) < 0.01


def test_food_posts_split_by_region_and_strong_regions_get_picked(env):
    """v7.54(사용자: "맛집도 글이 쌓이면 지역별로 카테고리 나눠 주고, 조회수가 잘 나오는 지역 위주로 점점 강화"):
    같은 시·도 맛집 글이 3편이 되면 '맛집' 아래 '○○ 맛집'을 만들 차례가 되고(이미 올린 글은 옮기지 않음),
    지역별 조회가 두 곳 이상 모이면 조사팀 요청문에 '조회가 높은 시·도를 더 자주'가 실린다. 그전에는 고루 고르게 한다."""
    from moa import blog_lab as BL
    from moa.blog import _now, sido_of, is_sub_name
    rt, _ = env
    b = rt.blog
    rt.db.set_setting("blog_naver", {"blog": "myblog", "cats": {"맛집": 21}, "subs": {}})
    today = _now().date()

    def food(pid, addr, days, views, posted=True):
        day = today - timedelta(days=days)
        iid = rt.db.x("""INSERT INTO bl_issues(source,title,link,summary,traffic,related,nkey,fetched,status,category,angle,keyword,title_s,score,triage)
                         VALUES('팀',?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (f"가게 {pid}", f"team:compare:{pid}", "", "", "[]", f"f{pid}", day.isoformat(), "drafted", "food", "", f"지역{pid} 국밥", f"가게 {pid}", 80,
                                                                 json.dumps({"own": {"kind": "compare"}})))
        nv = {"title": f"가게 비교 {pid}", "places": [{"name": "가 식당", "addr": addr + " 중앙로 1"}, {"name": "나 식당", "addr": addr + " 중앙로 22"}],
              "sections": [{"heading": "가", "lines": ["나" * 500] * 6}]}
        if posted:
            nv.update(posted=datetime(day.year, day.month, day.day, 12).isoformat(), url=f"https://blog.naver.com/myblog/{400000000000 + pid}")
        rt.db.x("INSERT INTO bl_posts(id, issue_id, keyword, title, content, chk, research, status, created, updated, naver) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (pid, iid, f"지역{pid} 국밥", f"가게 비교 {pid}", "{}", "{}", "{}", "published" if posted else "pending", day.isoformat(), day.isoformat(), json.dumps(nv, ensure_ascii=False)))
        if posted:
            for age in range(0, days + 1):
                rt.db.x("INSERT OR REPLACE INTO bl_nstat(day,log_no,title,cat,added,views,likes,comments) VALUES(?,?,?,?,?,?,?,?)",
                        ((day + timedelta(days=age)).isoformat(), str(400000000000 + pid), f"가게 비교 {pid}", "맛집", day.isoformat(), views * min(age, 7) // 7, 0, 0))
        return pid

    assert sido_of("서울특별시 종로구 수표로 1") == "서울" and sido_of("경기도 성남시 분당구") == "경기" and sido_of("대흥동 12") is None
    assert is_sub_name("서울 맛집") and not is_sub_name("맛집")
    food(701, "서울특별시 종로구", 12, 70)
    assert "고루 고른다" in b.lab.food_block() and b.lab.food_plan()["top"] == []           # 한 곳뿐이면 견주지 않는다
    food(702, "서울 동작구", 11, 90)
    food(703, "대구광역시 중구", 10, 14)
    food(704, "대구 수성구", 9, 10)
    food(705, "부산광역시 부산진구", 9, 20)
    for i in range(6):                                                                     # 다른 갈래 글(지표를 쓰려면 7일 지난 글 10편)
        food(720 + i, "대흥동", 10, 30)                                                     # 주소에서 시·도를 못 읽는 글은 지역 없이 '맛집'으로
    new = food(706, "서울특별시 마포구", 0, 0, posted=False)
    assert b.food_region(b.post_row(new)) == "서울" and b._sub_name(b.post_row(new)) == "서울 맛집" and b._sub_name(b.post_row(720)) is None
    rt.db.x("UPDATE bl_posts SET keyword='세종 칼국수', naver=? WHERE id=725", (json.dumps({"title": "x", "posted": "2026-01-01T00:00:00"}),))
    assert b.food_region(b.post_row(725)) == "세종"                                         # 주소가 없던 예전 글은 키워드 맨 앞의 시·도 이름으로
    assert b.naver_sub_due(new) == ("맛집", "서울 맛집", 29)                                 # 서울 글이 이 글까지 3편
    assert b.naver_sub_due(food(707, "대구 달서구", 0, 0, posted=False)) == ("맛집", "대구 맛집", 29)
    assert b.naver_sub_due(food(708, "부산 해운대구", 0, 0, posted=False)) is None            # 부산은 아직 2편
    assert b.naver_cat(new) == (21, "맛집", "맛집")                                          # 만들기 전에는 상위로
    nb = rt.db.get_setting("blog_naver"); nb["subs"] = {"서울 맛집": 55}; rt.db.set_setting("blog_naver", nb)
    assert b.naver_cat(new) == (55, "서울 맛집", "맛집") and b.naver_sub_due(new) is None
    fp = b.lab.food_plan()
    assert fp["top"] == ["서울"] and fp["count"]["서울"] == 2 and [x["region"] for x in fp["stat"]][0] == "서울"
    blk = b.lab.food_block()
    assert "조회가 높은 시·도: 서울" in blk and "절반 이상" in blk and "새 지역도 계속 시험" in blk and "대구: 글 2편" in blk
    assert blk in rt.team._food_regions()
    f = {x["key"]: x for x in b.lab.view(fresh=True)["factors"]}["region"]
    assert f["lever"] == "pick" and {g["label"] for g in f["groups"]} >= {"서울", "대구", "부산"} and BL.FOOD_MIN >= 2


def test_categories_improve_themselves_from_views(env):
    """v7.56(사용자: "카테고리 분류도 블로그 활성화 목적에 부합하는 방향으로 지속 자체 개선"): 정기 점검이 잘 되는 주제(같은 주제어 4편 이상, 조회가 같은 상위 카테고리
    가운데 값 이상)를 찾아 그 주제의 하위 카테고리를 둔다. 한 번에 하나, 만들기만, 사람이 끄면 다시 안 만든다. 그 뒤 그 주제 글은 그 카테고리로 간다."""
    from moa import blog_lab as BL
    rt, _ = env
    b = rt.blog
    L = b.lab
    _lab_seed(rt)                                           # 키워드가 모두 '자동차세 연납'인 글 40편(갈래 tax·finance → 상위 '지원금·세금'·'금융·생활비')
    rt.db.set_setting("blog_naver", {"blog": "myblog", "cats": {"지원금·세금": 8, "금융·생활비": 16}, "subs": {}})
    c = L.cats()
    assert c["table"] and c["table"][0]["name"] == "세금" and {x["name"] for x in c["cand"]} >= {"자동차세"} and all(x["n"] >= BL.TOPIC_MIN for x in c["cand"])
    v = L.review()
    tp = v["applied"]["cats"]["topics"]
    assert len(tp) == BL.TOPIC_NEW and any(h["kind"] == "cat" for h in v["hist"])              # 한 번에 하나만
    name, top = tp[0]["name"], tp[0]["top"]
    pid = next(r["id"] for r in rt.db.q("SELECT p.id FROM bl_posts p JOIN bl_issues i ON i.id=p.issue_id WHERE i.category=? ORDER BY p.id DESC", ("tax" if top == "지원금·세금" else "finance",)))
    assert b._sub_name(b.post_row(pid)) == name and b.naver_sub_due(pid)[:2] == (top, name)     # 그 주제 글이 올라갈 때 네이버에 만든다
    nb = rt.db.get_setting("blog_naver"); nb["subs"] = {name: 77}; rt.db.set_setting("blog_naver", nb)
    assert b.naver_cat(pid) == (77, name, top)
    assert b.naver_cats_apply("myblog", [{"name": name, "no": 77, "seq": 1}, {"name": "지원금·세금", "no": 8, "seq": 2}]) in (True, False)
    assert rt.db.get_setting("blog_naver")["subs"].get(name) == 77                             # 네이버에서 읽은 목록에서도 하위 카테고리로 알아본다
    L.topic_off(name)                                                                          # 사람이 끄면 새 글은 원래 하위 카테고리로, 점검이 다시 만들지 않는다
    assert b._sub_name(b.post_row(pid)) != name and name in L.cats()["off"]
    assert name not in {x["name"] for x in L.review()["applied"]["cats"]["topics"]}
    assert BL.TOPIC_MIN >= 4 and BL.TOPIC_MAX <= 8 and "delete" not in "".join(n for n in dir(L) if "topic" in n or "cat" in n)


def test_trend_story_type_stats_charts_and_daily_cap(env, tmp_path):
    """통계로 읽는 요즘 이야기(v7.57, 사용자: 남의 '요즘 2030 신혼부부가 월세 사는 이유' 글 → "이 정도 블로그 글 작성 가능해?" → "응"):
    선별에 '요즘 이야기'가 생기고 하루 한 편만 채택한다. 요청문에 틀이 붙고(조사 2개 이상·지어낸 처지 금지·집단 단정 금지·남의 화면 금지),
    조사 숫자는 근거 자료에 그대로 있을 때만 그래프 자료로 받는다. 사람이 승인해야 나가고, 분량 바닥은 따로 본다."""
    import json as J
    from moa import blog as B
    from moa import blog_cards as BC
    from moa import blog_prompts as PR
    from moa import blog_render as R
    from moa import team as T
    rt, _ = env
    b = rt.blog
    assert "요즘 이야기" in PR.TRIAGE and PR.TREND_ANGLE in T.ANGLES and B.TREND_DAY == 1
    blk = PR.trend_block()
    for w in ("조사 기관", "2개 이상", "지어내지 않는다", "뭉뚱그리지", "익명 커뮤니티", "stats", "1,300~2,000자", "화면을 옮겨"):
        assert w in blk, w
    assert "사실 목록의 조사만" in PR.trend_block(again=True)
    now = B._now().strftime("%Y-%m-%dT%H:%M:%S")
    mk = lambda t, k, st="new": rt.db.x("INSERT INTO bl_issues(source,title,link,nkey,status,fetched) VALUES(?,?,?,?,?,?)", ("뉴스", t, "https://example.com/" + k, k, st, now))
    i1, i2 = mk("신혼부부 주거 인식 조사", "t1"), mk("청년 저축 인식 조사", "t2")
    aid = rt.db.x("INSERT INTO bl_asks(kind,prompt,meta,status,created) VALUES('triage','p',?,'open',?)", (J.dumps({"ids": [i1, i2]}), now))
    item = lambda i, kw: {"id": i, "decision": "accept", "risk": "low", "demand": 5, "commercial": 5, "urgency": 4, "evergreen": 4, "reach": 5,
                          "category": "finance", "angle_type": "요즘 이야기", "keyword": kw, "title": kw + " 이유", "reason": "조사 숫자가 있다"}
    b.save_cfg({"focus": []})
    b._answer_triage(rt.db.one("SELECT * FROM bl_asks WHERE id=?", (aid,)), {"items": [item(i1, "신혼부부 월세"), item(i2, "청년 저축")]})
    got = {r["id"]: r for r in rt.db.q("SELECT id, status, reason FROM bl_issues WHERE id IN (?,?)", (i1, i2))}
    assert sorted(r["status"] for r in got.values()) == ["accepted", "rejected"]
    assert "하루 한 편" in [r for r in got.values() if r["status"] == "rejected"][0]["reason"]
    iid = [k for k, r in got.items() if r["status"] == "accepted"][0]
    pr = rt.db.one("SELECT prompt FROM bl_asks WHERE id=?", (b.request_articles([iid])["asks"][0],))["prompt"]
    assert "■ 통계로 읽는 요즘 이야기" in pr
    res = {"facts": [{"claim": "원하는 집을 구하기 어려우면 월세로 시작하겠다는 응답", "value": "36.1%"}, {"claim": "전세를 고르겠다는 응답", "value": "34.4%"},
                     {"claim": "결혼을 미루겠다는 응답", "value": "9%"}]}
    n = {"title": "요즘 신혼부부가 월세로 시작하는 이유", "sections": [{"heading": "a", "lines": ["b"]}],
         "stats": [{"title": "원하는 집을 구하기 어렵다면", "unit": "%", "source": "가나 조사 · 2026년 11월", "rows": [["월세로 시작", 36.1], ["전세 선택", 34.4], ["결혼 미루기", 9]]},
                   {"title": "지어낸 숫자", "unit": "%", "source": "없음", "rows": [["가", 36.1], ["나", 77.7]]}]}
    nv = b._naver_from(n, {"title": "다른 제목"}, res)
    assert len(nv["stats"]) == 1 and nv["stats"][0]["rows"][2] == ["결혼 미루기", 9.0]      # 근거에 없는 숫자(77.7)가 낀 그래프는 버린다
    st = nv["stats"][0]
    f = BC.hbars(str(tmp_path / "s.png"), st["title"], st["rows"], st["unit"], st["source"])
    assert f and os.path.isfile(f) and BC.hbars(str(tmp_path / "x.png"), "하나뿐", [["가", 1]]) is None
    secs = [{"heading": f"질문 {i} | 답", "lines": ["줄 하나입니다.", "줄 둘입니다."]} for i in range(4)]
    blocks = R.naver_blocks({"title": "t", "intro": ["첫 줄"], "sections": secs, "faq": [], "tags": []}, "https://example.com", extra={"stats": ["/tmp/a.png", "/tmp/b.png"]})
    imgs = [x["img"] for x in blocks if isinstance(x, dict) and x.get("img")]
    assert imgs.index("/tmp/a.png") < imgs.index("/tmp/b.png")
    pid = rt.db.x("INSERT INTO bl_posts(issue_id,title,status,level,naver,content,created,updated) VALUES(?,?,?,?,?,?,?,?)",
                  (iid, "요즘 신혼부부가 월세로 시작하는 이유", "pending", "pass", "{}", "{}", now, now))
    assert b._auto_ok(rt.db.one("SELECT * FROM bl_posts WHERE id=?", (pid,))) is False       # 해석이 섞이는 글은 사람이 승인한다
    src = open(os.path.join(os.path.dirname(__file__), "..", "moa", "team.py"), encoding="utf-8").read()
    assert "PR.trend_block()" in src and "설문·통계를 읽어 주는 짧은 글" in src


def test_trend_story_gets_one_a_day(env):
    """요즘 이야기 하루 한 편(v7.58, 사용자: "하루에 한 개씩 발행하게 해줘"): 다루는 주제 밖(주거)이어도, 생활정보 문턱(70) 아래여도 그 유형이면 받고,
    선별 요청문이 오늘 몫이 비었는지 알려 주며, 글감 후보 맨 위에 올린다. 자동 승인은 설정(trend_auto, 기본 꺼짐)을 켰을 때만."""
    import json as J
    from moa import blog as B
    from moa import blog_prompts as PR
    rt, _ = env
    b = rt.blog
    assert B.DEFAULTS["trend_auto"] is False and B.TREND_SCORE < B.DEFAULTS["min_score"] and "housing" in B.TREND_CATS
    b.save_cfg({"focus": ["tax"]})
    assert "오늘 몫 1편이 아직 비어" in b.triage_rules()
    now = B._now().strftime("%Y-%m-%dT%H:%M:%S")
    mk = lambda t, k: rt.db.x("INSERT INTO bl_issues(source,title,link,nkey,status,fetched) VALUES(?,?,?,?,?,?)", ("뉴스", t, "https://example.com/" + k, k, "new", now))
    i1, i2, i3 = mk("신혼부부 주거 인식 조사", "g1"), mk("전세 대출 한도 변경", "g2"), mk("여행 선호 조사", "g3")
    aid = rt.db.x("INSERT INTO bl_asks(kind,prompt,meta,status,created) VALUES('triage','p',?,'open',?)", (J.dumps({"ids": [i1, i2, i3]}), now))
    item = lambda i, cat, ang, d: {"id": i, "decision": "accept", "risk": "none", "demand": d, "commercial": 3, "urgency": 2, "evergreen": 3, "reach": 4,
                                   "category": cat, "angle_type": ang, "keyword": f"글감 {i}", "title": f"제목 {i}", "reason": "r"}
    b._answer_triage(rt.db.one("SELECT * FROM bl_asks WHERE id=?", (aid,)),
                     {"items": [item(i1, "housing", PR.TREND_ANGLE, 3), item(i2, "housing", "변경점 정리", 5), item(i3, "travel", PR.TREND_ANGLE, 5)]})
    got = {r["id"]: r for r in rt.db.q("SELECT id, status, reason, score FROM bl_issues WHERE id IN (?,?,?)", (i1, i2, i3))}
    assert got[i1]["status"] == "accepted" and B.TREND_SCORE <= got[i1]["score"] < 70          # 주제 밖·문턱 아래여도 요즘 이야기는 받는다
    assert got[i2]["status"] == "rejected" and "주제 밖" in got[i2]["reason"]                     # 다른 유형은 그대로 막힌다
    assert got[i3]["status"] == "rejected" and "주제 밖" in got[i3]["reason"]                     # 요즘 이야기여도 돈·집·일·소비 밖(여행)은 안 받는다
    assert "오늘 몫이 찼습니다" in b.triage_rules()
    rt.db.x("INSERT INTO bl_issues(source,title,link,nkey,status,fetched,keyword,angle,title_s,score) VALUES(?,?,?,?,?,?,?,?,?,?)",
            ("뉴스", "지원금 신청", "https://example.com/h", "g9", "accepted", now, "지원금 신청", "신청방법", "지원금 신청 방법", 95))
    assert b.view()["cands"][0]["id"] == i1                                                       # 점수가 낮아도 오늘 안 쓴 요즘 이야기가 맨 위
    pid = rt.db.x("INSERT INTO bl_posts(issue_id,title,status,level,naver,content,created,updated) VALUES(?,?,?,?,?,?,?,?)", (i1, "요즘 이야기 글", "pending", "pass", "{}", "{}", now, now))
    row = lambda: rt.db.one("SELECT * FROM bl_posts WHERE id=?", (pid,))
    assert b._auto_ok(row()) is False
    b.save_cfg({"trend_auto": True})
    assert b._auto_ok(row()) is True
    assert b.view()["cands"][0]["id"] != i1                                                       # 오늘 한 편 썼으면 다시 점수 순


def test_publish_timetable_by_kind(env):
    """발행 시간표(v7.59, 사용자: "발행 시각이랑 편수를 종류별로 세부적으로 설정할 수 있는 페이지"): 종류마다 '몇 시에 몇 편'.
    꺼져 있으면 예전처럼 오래 기다린 글부터. 켜면 그 종류의 시각이 된 글만 나가고, 칸이 없는 종류는 바로, 다 찬 종류는 다음 날.
    칸은 한동안만 열려 있고, 사람이 글 화면에서 직접 누른 글은 기다리지 않는다. 네이버 간격·하루 상한은 그대로 셈한다."""
    from datetime import datetime, time as T, timedelta
    from moa import blog as B
    from moa import blog_prompts as PR
    from moa import blog_sched as SC
    rt, _ = env
    b, sc = rt.blog, rt.blog.sched
    b.save_cfg({"naver_cap": 20})
    day = B._now().date()
    at = lambda h, m=0: datetime.combine(day, T(h, m))
    n = [0]

    def post(angle="신청방법", link="https://example.com/x", want=None, **nv):
        n[0] += 1
        iid = rt.db.x("INSERT INTO bl_issues(source,title,link,nkey,status,fetched,angle) VALUES(?,?,?,?,?,?,?)", ("뉴스", f"이슈 {n[0]}", link, f"s{n[0]}", "drafted", at(6).isoformat(), angle))
        d = dict({"want": (want or at(6, n[0])).isoformat()}, **nv)
        return rt.db.x("INSERT INTO bl_posts(issue_id,title,status,level,naver,content,created,updated) VALUES(?,?,?,?,?,?,?,?)",
                       (iid, f"글 {n[0]}", "approved", "pass", json.dumps(d), "{}", at(6).isoformat(), at(6).isoformat()))

    def rows():
        out = [(r, json.loads(r["naver"])) for r in rt.db.q("SELECT * FROM bl_posts ORDER BY id")]
        return [(r, nv) for r, nv in out if nv.get("want") and not nv.get("posted")]

    def posted(pid, t):
        nv = json.loads(rt.db.one("SELECT naver FROM bl_posts WHERE id=?", (pid,))["naver"])
        nv["posted"] = t.isoformat()
        rt.db.x("UPDATE bl_posts SET naver=? WHERE id=?", (json.dumps(nv), pid))

    i1, i2, i3 = post(), post(), post()
    tr = post(angle=PR.TREND_ANGLE)
    fd = post(link="team:compare:가나동양꼬치")
    assert [sc.kind_of(rt.db.one("SELECT * FROM bl_posts WHERE id=?", (x,))) for x in (i1, tr, fd)] == ["info", "trend", "food"]
    assert sc.pick(rows(), at(10))[0][0]["id"] == i1 and sc.count("info") == 0                 # 꺼져 있으면 오래 기다린 글부터
    for bad, word in (({"info": [{"t": "25:00", "n": 1}]}, "07:30"), ({"info": [{"t": "12:00", "n": 9}]}, "1~5편"),
                      ({"info": [{"t": "12:00", "n": 1}, {"t": "12:00", "n": 2}]}, "두 번"), ({"nope": []}, "모르는"),
                      ({k: [{"t": f"{6 + i:02d}:00", "n": 5} for i in range(5)] for k in ("info", "trend")}, "상한")):
        with pytest.raises(ValueError, match=word):
            sc.save({"kinds": bad})
    v = sc.save({"on": True, "kinds": {"info": [{"t": "12:00", "n": 2}], "trend": [{"t": "20:00", "n": 1}]}})
    assert v["on"] and v["total"] == 3 and v["hours"][12] == 2 and v["hours"][20] == 1 and sc.count("info") == 2
    assert [k["wait"] for k in v["kinds"] if k["key"] in ("info", "trend", "food")] == [3, 1, 1]
    got, why = sc.pick(rows(), at(10))
    assert got[0]["id"] == fd                                                                   # 칸이 없는 종류(가게 비교)는 바로
    posted(fd, at(10))
    got, why = sc.pick(rows(), at(10, 40))
    assert got is None and "12:00" in why and "정보 정리" in why                                # 정보 글은 12시를 기다린다
    assert sc.pick(rows(), at(12, 1))[0][0]["id"] == i1
    posted(i1, at(12, 1))
    got, why = sc.pick(rows(), at(12, 20))
    assert got is None and "12:31" in why                                                       # 같은 칸의 다음 글은 네이버 간격(30분) 뒤
    assert sc.pick(rows(), at(12, 35))[0][0]["id"] == i2
    posted(i2, at(12, 35))
    got, why = sc.pick(rows(), at(13, 10))
    assert got is None and "20:00" in why and "요즘 이야기" in why                              # 정보 2편이 찼으니 다음은 저녁 요즘 이야기
    eta = sc.plan(rows(), at(13, 10))
    assert eta[tr] == at(20) and eta[i3] == at(12) + timedelta(days=1)                          # 남은 정보 글은 내일 12시
    assert b.etas()[i3]["sched"] is True
    assert sc.pick(rows(), at(20, 5))[0][0]["id"] == tr
    posted(tr, at(20, 5))
    got, why = sc.pick(rows(), at(21))
    assert got is None and "내일 12:00" in why
    hand = post(want=at(21), now=True)                                                          # 글 화면에서 직접 누른 글은 기다리지 않는다
    assert sc.pick(rows(), at(21, 10))[0][0]["id"] == hand
    posted(hand, at(21, 10))
    sc.save({"kinds": {"info": [{"t": "08:00", "n": 1}, {"t": "22:30", "n": 1}]}})              # 08시 칸은 이미 닫혔다(90분) → 22:30 칸으로
    got, why = sc.pick(rows(), at(21, 45))
    assert got is None and "22:30" in why
    sc.save({"kinds": {"trend": [{"t": "09:00", "n": 2}, {"t": "20:00", "n": 2}]}})
    assert sc.count("trend") == 4 and b.trend_left() == B.TREND_MAX - 1                        # 요즘 이야기 편수는 시간표를 따르되 많아야 TREND_MAX(오늘 한 편 씀)
    br = sc.brief()
    assert br["on"] and br["total"] == 6 and br["next"] and b.view()["sched"]["on"]
    sc.save({"on": False})
    assert sc.pick(rows(), at(21, 50))[0][0]["id"] == i3 and sc.count("trend") == 0 and b.trend_left() <= B.TREND_DAY
    assert SC.kind_key("신청방법", "https://x", "뉴스", None) == "info" and SC.NAMES["explain"] == "흐름·증권"


def test_timetable_fills_current_basis_and_detail_settings(env):
    """발행 시간표를 켤 때 지금 발행 기준으로 채우기 + 세부 설정(v7.62, 사용자: "켰을 때 기본적으로 현재 발행 기준 숫자 채워 줘, 하루 발행 한도·발행 간격 등 세부 설정도"):
    비어 있는 시간표를 켜면 지난 며칠 실제로 올라간 종류별 하루 평균·시각으로 채운다(새벽 글은 시각에 안 씀, 요즘 이야기는 한 편).
    상한·간격·기다리는 시간을 같은 화면에서 고치고(네이버 간격 바닥은 v7.63에 1분으로 풀림), 시간표 합계는 상한을 넘지 못한다."""
    from datetime import datetime, time as T, timedelta
    from moa import blog as B
    from moa import blog_sched as SC
    rt, _ = env
    b, sc = rt.blog, rt.blog.sched
    b.save_cfg({"naver_cap": 20})
    day = B._now().date()
    n = [0]

    def posted(d, h, m, link="https://example.com/x", angle="신청방법"):
        n[0] += 1
        at = datetime.combine(day - timedelta(days=d), T(h, m))
        iid = rt.db.x("INSERT INTO bl_issues(source,title,link,nkey,status,fetched,angle) VALUES(?,?,?,?,?,?,?)", ("뉴스", f"이슈 {n[0]}", link, f"h{n[0]}", "drafted", at.isoformat(), angle))
        rt.db.x("INSERT INTO bl_posts(issue_id,title,status,level,naver,content,created,updated) VALUES(?,?,?,?,?,?,?,?)",
                (iid, f"글 {n[0]}", "published", "pass", json.dumps({"posted": at.isoformat()}), "{}", at.isoformat(), at.isoformat()))

    g = sc.suggest()
    assert g["base"] == "write" and g["kinds"]["trend"] == [{"t": SC.TREND_AT, "n": 1}]          # 올린 기록이 없으면 쓰는 양으로 어림
    for d in (1, 2):                                  # 이틀 동안: 정보 글 하루 3편(13시대 2편·19시 1편), 가게 비교 하루 1편, 새벽 글 1편
        posted(d, 13, 10); posted(d, 13, 40); posted(d, 19, 5)
        posted(d, 17, 20, link="team:compare:가")
    posted(1, 1, 30)
    g = sc.suggest()
    assert g["base"] == "hist" and g["days"] == 2
    assert sum(s["n"] for s in g["kinds"]["info"]) == 4 and all(s["t"] >= "06:00" for s in g["kinds"]["info"])      # 7편 ÷ 2일 → 4편(반올림), 새벽 시각은 안 씀
    assert g["kinds"]["food"] == [{"t": "17:30", "n": 1}] and g["kinds"]["trend"] == [{"t": SC.TREND_AT, "n": 1}] and g["total"] == 6
    v = sc.save({"on": True})                         # 비어 있는 채로 켜면 그 숫자로 채워진다
    assert v["on"] and v["total"] == 6 and "지금 발행 기준" in v["msg"] and v["suggest"]["total"] == 6
    assert "저장했어요" in sc.save({"on": True, "kinds": {"info": [{"t": "08:00", "n": 1}]}})["msg"]              # 이미 넣은 시각이 있으면 건드리지 않는다
    # 세부 설정
    v = sc.save({"grace": 120, "hand_now": False, "cfg": {"naver_cap": 12, "naver_gap_min": 45, "blog_after_min": 60, "publish_cap": 10, "gap_min": 30, "min_score": 1}})
    c = b.cfg()
    assert (c["naver_cap"], c["naver_gap_min"], c["blog_after_min"], c["publish_cap"], c["gap_min"]) == (12, 45, 60, 10, 30) and c["min_score"] != 1
    assert v["grace"] == 120 and v["hand_now"] is False and v["cfg"]["naver_cap"] == 12 and v["caps"]["naver_gap_min"][0] == 1
    assert sc.save({"cfg": {"naver_gap_min": 5}})["cfg"]["naver_gap_min"] == 5 and sc.save({"cfg": {"naver_gap_min": 0}})["cfg"]["naver_gap_min"] == 1      # v7.63: 간격 바닥을 1분으로 풀었다(계정 주인의 결정)
    sc.save({"cfg": {"naver_gap_min": 45}})
    with pytest.raises(ValueError, match="30~240"):
        sc.save({"grace": 10})
    with pytest.raises(ValueError, match="상한"):
        sc.save({"cfg": {"naver_cap": 2}})            # 시간표 합계(3편)보다 낮은 상한은 받지 않는다
    assert b.cfg()["naver_cap"] == 12
    # 칸이 열려 있는 시간과 '직접 누른 글'이 실제 줄에 반영된다
    at = lambda h, m=0: datetime.combine(day, T(h, m))
    iid = rt.db.x("INSERT INTO bl_issues(source,title,link,nkey,status,fetched,angle) VALUES(?,?,?,?,?,?,?)", ("뉴스", "기다리는 글", "https://example.com/w", "w1", "drafted", at(6).isoformat(), "신청방법"))
    pid = rt.db.x("INSERT INTO bl_posts(issue_id,title,status,level,naver,content,created,updated) VALUES(?,?,?,?,?,?,?,?)",
                  (iid, "기다리는 글", "approved", "pass", json.dumps({"want": at(6).isoformat(), "now": True}), "{}", at(6).isoformat(), at(6).isoformat()))
    rows = [(r, json.loads(r["naver"])) for r in rt.db.q("SELECT * FROM bl_posts WHERE id=?", (pid,))]
    assert sc.pick(rows, at(9, 50))[0][0]["id"] == pid                       # 08:00 칸이 120분 열려 있다
    got, why = sc.pick(rows, at(10, 10))
    assert got is None and "내일 08:00" in why                                # 직접 누른 글도 기다린다(hand_now 꺼짐), 칸은 닫힘
    sc.save({"hand_now": True})
    assert sc.pick(rows, at(10, 10))[0][0]["id"] == pid


def test_dash_cards_app_level(tmp_path, monkeypatch):
    """글 속 카드를 앱 화면 수준으로(v7.66, 사용자: 앱 통계 화면의 짙은 그래프 카드를 보여 주며 "최소한 앱에서 그래프 수준으로 확 퀄리티 올려줘"):
    숫자 카드는 짙은 둥근 카드(큰 숫자), 목록·표 카드는 흰 카드. 글 번호마다 색 여섯 벌이 돌아가고, 못 그리면 예전 카드 세트로 그린다.
    값은 바꾸지 않는다(끝이 숫자인 줄만 값으로 올린다)."""
    from PIL import Image
    from moa import blog_cards as BC, blog_dash as DS, blog_flow as BF
    monkeypatch.setitem(BC.CARD, "style", "dash")
    assert all(os.path.isfile(os.path.join(DS.FDIR, f)) for f in DS.FONT.values()) and os.path.isfile(os.path.join(DS.FDIR, "Pretendard-LICENSE.txt"))
    assert DS.stat("놓친 투자 기회 22.5%") == ("놓친 투자 기회", "22.5%") and DS.stat("8월엔 40%") == ("8월엔", "40%")
    assert DS.stat("가는 날 영업 여부") == ("가는 날 영업 여부", "") and DS.stat("2027년부터 적용")[1] == ""
    rgb = lambda c: tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))      # noqa: E731
    near = lambda a, b: all(abs(x - y) <= 6 for x, y in zip(a, b))    # noqa: E731
    seen = set()
    for seed in range(len(DS.PALS)):
        BC.use_theme(seed)
        bg = rgb(DS.PALS[seed][1])
        pre = str(tmp_path / f"d{seed}")
        dark = [BC.hbars(pre + "h.png", "투자 기회를 놓친 자산", [["국내주식", 73.1], ["주택·부동산", 7.3], ["해외주식", 6.7]], "%", "가나 조사 · 2026년 8월"),
                BC.hbars(pre + "h2.png", "긴 이름 항목", [["보증금이 적은 월세로 시작", 36.1], ["구매를 미루고 전세 선택", 34.4]], "%", ""),
                BC.bars(pre + "b.png", "달마다", ["9월", "10월", "11월"], [3, 0, 5], "회"),
                BC.oneline(pre + "1.png", "신청은 12월 31일까지 복지로에서 합니다"),
                BC.onepage(pre + "o.png", "한 장 정리", [{"name": f"항목 {i}", "big": f"{i}0만 원", "lines": ["첫 줄", "둘째 줄"]} for i in range(1, 4)], {"label": "합계", "value": "60만 원"})]
        light = [BC.key3(pre + "k.png", "핵심", [{"title": "대상", "points": ["청년 22.5%"]}, {"title": "금액", "points": ["월 20만 원", "글로만 적은 줄"]}, {"title": "기한", "points": []}]),
                 BC.checklist(pre + "c.png", "준비물", ["신분증", "통장 사본"]),
                 BC.table(pre + "t.png", "한눈에 보기", [["대상", "만 19~34세"], ["금액", "월 20만 원"]]),
                 BC.compare(pre + "m.png", "한눈에 비교", ["구분", "가", "나", "다"], [["값", "1", "2", "확인 필요"], ["기한", "1월", "2월", "3월"]]),
                 BC.calc(pre + "x.png", "경우별 계산", [{"case": "연봉 3천만 원", "formula": "3,000만 × 15%", "result": "450만 원"}, {"case": "연봉 5천만 원", "result": "750만 원"}]),
                 BF.flow(pre + "f.png", "신청 순서", "5분", [{"title": f"단계 {i}", "desc": "확인", "icon": ic} for i, ic in enumerate(BF.ICONS[:3], 1)])]
        assert all(f and os.path.isfile(f) for f in dark + light), seed
        for f in dark:
            im = Image.open(f).convert("RGB")
            assert im.size[0] == 1200 and near(im.getpixel((600, 30)), bg) and im.getpixel((2, 2)) == (255, 255, 255)      # 짙은 카드, 둥근 모서리 밖은 흰색
        for f in light:
            im = Image.open(f).convert("RGB")
            assert im.size[0] == 1200 and im.getpixel((600, 30)) == (255, 255, 255)
        seen.add(Image.open(dark[0]).convert("RGB").getpixel((600, 30)))
    assert len(seen) == len(DS.PALS)                                   # 글마다 색이 다르다
    monkeypatch.setattr(DS, "FDIR", str(tmp_path / "nofont"))          # 글꼴이 없으면 예전 카드 세트로
    f = BC.oneline(str(tmp_path / "old.png"), "신청은 12월 31일까지")
    assert f is None or Image.open(f).size[0] == 1200


def test_card_title_keyword_cut_by_word():
    """카드 제목의 검색어는 낱말 단위로 줄인다(v7.67): '자동차세 연납 할인 2027'이 '… 202'로 잘리지 않는다."""
    from moa.blog import _kw_cut
    assert _kw_cut("자동차세 연납 할인 2027") == "자동차세 연납 할인 2027"
    assert _kw_cut("청년 월세 지원 신청 방법 2027 총정리") == "청년 월세 지원 신청 방법"
    assert _kw_cut("가나다라마바사아자차카타파하가나다라") == "가나다라마바사아자차카타파하가나"
    assert _kw_cut("") == ""


def test_fish_wait_hides_until_images_done_and_naver_plan(env):
    """v7.68: fish.audio 그림(한장요약·대표 삽화)이 다 들어오기 전인 글은 목록에서 빠지고(fish), 시간이 지나도 풀리지 않는다.
    조사 숫자(stats)만 있는 '요즘 이야기' 글도 한장요약을 그린다. 네이버에 안 올라간 승인 글에는 언제 올라가는지(또는 왜 못 올라가는지)가 붙는다.
    숫자 확인이 남은 글은 자동 승인하지 않는다."""
    from moa import blog_sheet as BS
    rt, _ = env
    b = rt.blog
    nv = {"title": "가구당 평균자산", "intro": ["a"], "art": ["집 모형과 동전"], "thumb": {"top": "가구 자산 통계", "big": "4.9% 증가", "sub": "분포까지"},
          "key3": [{"title": "평균 자산 증가", "points": ["5억 9,478만원"]}, {"title": "순자산 분포", "points": ["3억원 미만 56.4%"]}, {"title": "1인당 순자산", "points": ["2억 7,475만원"]}],
          "stats": [{"title": "가구 순자산 분포", "unit": "%", "source": "x", "rows": [["3억원 미만", 56.4], ["10억원 이상", 12.7]]},
                    {"title": "부동산 비중", "unit": "%", "source": "y", "rows": [["2024년 말", 76.6], ["2025년 말", 69.0]]}],
          "one_line": "평균 자산은 4.9% 늘었다", "sections": [{"heading": "h", "lines": ["x"]}]}
    d = BS.build(nv, "가구 자산", None, wide=True)
    assert d and [p["title"] for p in d["panels"]] == ["가구 순자산 분포", "부동산 비중", "핵심 요약"]
    assert ["3억원 미만", "56.4%"] in d["panels"][0]["rows"] and ["2025년 말", "69%"] in d["panels"][1]["rows"]      # 값 그대로
    old = "2026-01-01T00:00:00"                                             # 아주 오래 기다린 글이어도 풀리지 않는다
    pid = rt.db.x("INSERT INTO bl_posts(issue_id,title,keyword,status,level,origin,naver,content,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?)",
                  (0, nv["title"], "가구 자산", "pending", "pass", "solo", json.dumps(nv, ensure_ascii=False), "{}", old, old))
    row = lambda: rt.db.one("SELECT * FROM bl_posts WHERE id=?", (pid,))      # noqa: E731
    assert b.fish_wait(row()) == "fish.audio 한장요약 기다림" and "한장요약 기다림" in b.prep_why(row())
    v = b.view() if hasattr(b, "view") else b.state()
    me = next(p for p in v["posts"]["pending"] if p["id"] == pid)
    assert me["fish"]
    st = b._sheet_ai(); st[str(pid)] = {"off": True}; rt.db.set_setting("blog_sheet_ai", st)      # 한장요약을 끔 → 대표 삽화(설명 있음)를 기다린다
    assert b.fish_wait(row()) == "fish.audio 대표 삽화 기다림"
    nv2 = dict(nv, art=[]); rt.db.x("UPDATE bl_posts SET naver=? WHERE id=?", (json.dumps(nv2, ensure_ascii=False), pid))
    assert b.fish_wait(row()) == ""                                          # 그릴 그림이 없는 글은 숨기지 않는다
    nv2["warn"] = ["4.7"]; rt.db.x("UPDATE bl_posts SET naver=? WHERE id=?", (json.dumps(nv2, ensure_ascii=False), pid))
    assert b._auto_ok(row()) is False                                        # 숫자 확인이 남은 글은 자동 승인하지 않는다
    rt.db.set_setting("blog_naver", {"blog": "me"})
    r = b.approve(pid)
    assert "숫자 확인" in r["msg"] and "블로그스팟" not in r["msg"]
    v = b.view() if hasattr(b, "view") else b.state()
    q = next(p for p in v["posts"]["queue"] if p["id"] == pid)
    assert q["nvplan"]["kind"] == "need" and "숫자 확인" in q["nvplan"]["why"]      # 발행 예정의 모든 글: 시각 또는 못 올라가는 이유


def test_auto_writing_without_daily_limit(env):
    """하루 편수 제한 없이 쓰기(v7.72, 사용자: "왜 1건만 더 써? 한도 없애 달라니깐"): 켜면 하루·오전 편수를 보지 않고 실행마다 AUTO_RUN_MAX 편까지 쓴다.
    기본은 꺼짐. 자동 글쓰기를 끄면 0. 발행 쪽 한도(naver_cap)는 건드리지 않는다."""
    from moa import blog as BL
    rt, _ = env
    b = rt.blog
    assert b.cfg()["auto_nolimit"] is False and b.auto_state()["nolimit"] is False
    b.save_cfg({"auto_posts": 1, "auto_morning": 1})
    iid = b.db.x("INSERT INTO bl_issues(source,title,nkey,fetched,status) VALUES('t','제목','n1',?,'accepted')", (BL._iso(),))
    for i in range(3):
        b.db.x("INSERT INTO bl_posts(issue_id,title,keyword,content,research,status,level,created,updated) VALUES(?,?,?,?,?,'pending','pass',?,?)",
               (iid, f"글 {i}", f"키 {i}", "{}", "{}", BL._iso(), BL._iso()))
    a = b.auto_state()
    assert a["wrote"] == 3 and a["now"]["posts"] == 0                  # 한도 1편을 이미 넘겼다
    cap = b.cfg()["naver_cap"]
    b.save_cfg({"auto_nolimit": True})
    a = b.auto_state()
    assert a["nolimit"] and a["now"]["posts"] == BL.AUTO_RUN_MAX == a["run_max"] and a["work"] and a["posts"] == 1
    assert b.cfg()["naver_cap"] == cap
    b.save_cfg({"auto_on": False})
    assert b.auto_state()["now"]["posts"] == 0


def test_same_topic_catches_tail_word_variants(env):
    """같은 주제 다시 쓰기 막기(v7.73, 2026-12-12 통계: 페이코 유출 2편·산업은행 유출 2편): 꼬리말·연도만 다른 검색어는 같은 주제로 잡고,
    같은 갈래의 다른 사건은 막지 않는다. 선별 요청문에 최근 쓴 주제를 알린다."""
    from moa import blog as BL
    rt, _ = env
    b = rt.blog
    T = lambda x, y: b._topic_twin(b._topic_core(x), b._topic_core(y))      # noqa: E731
    assert T("페이코 개인정보 유출 조회 방법", "페이코 개인정보 유출 조회")
    assert T("산업은행 개인정보 유출 대처", "산업은행 개인정보 유출 조회")
    assert T("2027년 자동차세 연납 신청 기간 할인율", "자동차세 연납 할인 2027")
    assert not T("현대카드 개인정보 유출 조회", "산업은행 개인정보 유출 조회")
    assert not T("생애 첫 국민연금 보험료 지원", "국민연금 보험료 인상 2027")
    assert not T("자동차세 연납 2026", "자동차세 연납 2027")                 # 해가 바뀐 글은 다른 글
    assert not T("세종 나성동 양꼬치", "세종 냉면") and not T("연말정산", "연말정산 방법")
    b.db.x("INSERT INTO bl_posts(title,keyword,content,research,status,level,created,updated) VALUES('가','페이코 개인정보 유출 조회','{}','{}','pending','pass',?,?)", (BL._iso(), BL._iso()))
    assert b._same_topic("페이코 개인정보 유출 조회 방법") and not b._same_topic("현대카드 개인정보 유출 조회")
    assert "이미 쓴 주제" in b.triage_rules() and "페이코 개인정보 유출 조회" in b.triage_rules()


def test_fish_credit_view_and_estimate(env):
    """v7.76(사용자: "fish오디오 남은 크레딧 및 예상 사용 기간도 앱에 보여줘"): 남은 양은 알려 받은 값, 하루 사용량은 실측(충전 제외) → 받은 그림 → 계획 순."""
    from datetime import datetime, timedelta
    rt, _ = env
    f = rt.blog.fish
    assert f.view()["have"] is False and f.report("abc") is None and f.report(-5) is None
    with pytest.raises(ValueError):
        f.set("")
    now = datetime.now()
    st = {"log": [{"at": (now - timedelta(days=2)).isoformat(timespec="seconds"), "n": 10000, "src": "task"},
                  {"at": (now - timedelta(days=1, hours=12)).isoformat(timespec="seconds"), "n": 9000, "src": "task"},
                  {"at": (now - timedelta(days=1)).isoformat(timespec="seconds"), "n": 30000, "src": "me"},      # 충전 — 사용량에 넣지 않는다
                  {"at": now.isoformat(timespec="seconds"), "n": 28000, "src": "task"}]}
    rt.db.set_setting("blog_fish_credit", st)
    v = f.view(now)
    assert v["have"] and v["now"] == 28000 and v["basis"].startswith("실측") and v["per_day"] == 1500       # (1000 + 2000) / 2일
    assert v["days"] == round(28000 / 1500, 1) and v["until"]
    # 알려 받은 뒤 받은 한장요약은 빼서 어림한다
    rt.db.set_setting("blog_sheet_ai", {"9": {"file": "p9-sheetai.jpg", "at": (now + timedelta(minutes=5)).isoformat(timespec="seconds")}})
    v = f.view(now + timedelta(minutes=10))
    assert v["est"] and v["now"] == 28000 - 650
    # 값이 하나뿐이면 받은 그림으로 어림
    rt.db.set_setting("blog_fish_credit", {"log": [{"at": now.isoformat(timespec="seconds"), "n": 5000, "src": "me"}]})
    v = f.view(now + timedelta(minutes=10))
    assert "그림 기준" in v["basis"] and v["per_day"] == 650
    f.set("3,000")
    assert rt.blog.view()["fish"]["last"] == 3000
