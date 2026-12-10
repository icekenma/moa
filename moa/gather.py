"""수집(v6.31): 노트북의 Ego Lite 브라우저로 원하는 정보를 모아 표로 쌓는다. 웹수집기 프로그램 결과도 비춰 본다(v7.23, gather_wc.py, 읽기만).

- 사용자 요청(2026-12-08): "에고라이트 브라우저를 활용해서 원하는 정보를 자동으로 수집하는 프로그램". 갈래는 넷:
  page(주소·항목을 직접 지정), news(뉴스·이슈·정책 공지), reviews(가게 후기 글 목록), price(가격·중고 시세).
- 주제 글·사진(topic, v6.32): 사용자가 "수집의 핵심은 관련 섹터의 글과 사진"이라고 했다(2026-12-08). 주제어로 블로그·뉴스 글 목록을 찾고,
  새 글을 하나씩 열어 본문과 사진을 노트북에 보관한다(내 참고 자료). 보관한 남의 글·사진을 블로그 글감·그림으로 넘기는 길은 만들지 않는다.
- 읽기만 한다: 주소를 열고(검색 주소 포함) 화면에 보이는 글자·링크를 읽는 것까지. 글쓰기·버튼 누르기·로그인·구매는 하지 않는다.
- 사람 확인 화면(자동입력 방지 등)이 뜨면 넘기려 하지 않고 그 수집을 멈춘 뒤 알려 준다.
- 한 수집은 주소 6개까지, 자동 실행은 하루 한 번(매일·매주)까지. 더 잦게 돌리는 길을 만들지 않는다.
- Ego Lite는 블로그와 같은 것(`rt.blog.ego`)을 쓴다 → 한 번에 한 작업(잠금)이 그대로 지켜진다.
- 모은 자료는 서버 DB(ga_*)에만 둔다. 엑셀은 꾸러미 없이 직접 만든다(xlsx는 zip + xml).
"""
import hashlib
import io
import json
import os
import re
import shutil
import statistics
import tempfile
import threading
import time
import zipfile
from datetime import datetime, timedelta
from urllib.parse import quote, urlparse
from xml.sax.saxutils import escape as _x

KINDS = {
    "auto": ("자동수집", "분야와 분류를 고르면 돌아가며 모아요"),
    "topic": ("주제 글·사진", "주제어로 블로그·뉴스 글을 찾아 본문과 사진까지"),
    "page": ("직접 지정", "주소와 뽑을 항목을 내가 정해요"),
    "news": ("뉴스·공지", "검색어로 최신 기사, 주소로 공지 게시판"),
    "reviews": ("가게 후기", "가게 이름으로 블로그 후기 글 목록"),
    "price": ("가격·시세", "제품 이름으로 신품가·중고 시세"),
    "wc": ("웹수집기", "노트북의 웹수집기 프로그램 결과(읽기만)"),
}
NO_NEW = ("auto", "wc")          # '새 수집'에서 고르는 갈래가 아닌 것(자동수집은 따로, 웹수집기는 그 프로그램에서 만든다)
PRICE_SITES = {
    "bunjang": ("번개장터", "https://m.bunjang.co.kr/search/products?q={q}"),
    "joongna": ("중고나라", "https://web.joongna.com/search/{q}"),
    "danawa": ("다나와(신품)", "https://search.danawa.com/dsearch.php?query={q}"),
}
NEWS_URL = "https://search.naver.com/search.naver?where=news&sort=1&query={q}"       # sort=1: 최신순
BLOG_URL = "https://search.naver.com/search.naver?ssc=tab.blog.all&sm=tab_jum&query={q}"
TOPIC_FROM = {"blog": "블로그", "news": "뉴스"}
PER_RUN, PER_MAX = 8, 12       # 주제: 한 번에 새로 열어 읽는 글 수(기본·상한)
IMGS, IMGS_MAX = 8, 12         # 글 하나에서 보관하는 사진 수(기본·상한)
BODY_MAX = 12000               # 글 하나에서 보관하는 본문 글자 수
TOPIC_ROWS = 400               # 주제 수집 하나가 쌓아 두는 글 수(넘으면 오래된 글과 그 사진부터 지움)
IMG_SIDE, THUMB_SIDE, IMG_MIN = 1280, 360, 240
MAX_URLS = 6
MAX_ROWS = 3000          # 수집 하나가 쌓아 두는 줄 수(넘으면 오래 안 보인 줄부터 지움)
RETRY_MIN = 15           # 자동 실행 때 Ego Lite가 꺼져 있으면 이 간격으로만 다시 본다
BLOCK_HOSTS = ("claude.ai", "anthropic.com", "claude.com")      # 대화창을 자동으로 조작하는 길은 만들지 않는다
DOW = "월화수목금토일"
BLOGS = ("blog.naver.com", "tistory.com", "brunch.co.kr", "velog.io", "post.naver.com")
COLS = {
    "auto": [("title", "제목"), ("store", "매장"), ("target", "분류"), ("src", "출처"), ("date", "날짜")],
    "topic": [("title", "제목"), ("type", "갈래"), ("src", "출처"), ("date", "날짜")],
    "news": [("title", "제목"), ("src", "출처"), ("date", "날짜"), ("desc", "요약")],
    "reviews": [("title", "글 제목"), ("src", "블로그"), ("date", "날짜"), ("desc", "앞부분")],
    "price": [("title", "상품"), ("price", "가격"), ("src", "곳")],
    "page": [("title", "제목"), ("desc", "내용")],
}

# 페이지 안에서 도는 읽기 함수(글자·링크만 읽는다). o = {mode, item, fields, max}
HARVEST_JS = r"""(o) => {
  const T = (el) => (el ? (el.innerText || el.textContent || '') : '').replace(/\s+/g, ' ').trim();
  const abs = (h) => { try { return new URL(h, location.href).href; } catch (e) { return ''; } };
  const vis = (el) => !!(el && (el.offsetParent || (el.getClientRects && el.getClientRects().length)));
  const MAX = o.max || 80, res = { items: [], cols: null, how: '' };
  const body = T(document.body);
  res.wall = /자동입력 방지|자동 입력 방지|로봇이 아닙니다|비정상적인 (접근|트래픽)|보안문자|captcha|unusual traffic|are you a robot/i.test(body.slice(0, 3000));
  const PRICE = /(\d{1,3}(?:,\d{3})+|\d{4,9})\s*원/;
  const DATE = /(\d{4}[.\-\/]\s?\d{1,2}[.\-\/]\s?\d{1,2}\.?|\d{1,2}[.\-\/]\d{1,2}\.?(?=\s|$)|\d+\s?(?:분|시간|일|주|개월|달)\s?전|어제|방금)/;
  // 1) 내가 정한 항목: 줄 고르는 칸(item) + 뽑을 칸(fields)
  if (o.item) {
    res.how = 'fields';
    const fs = (o.fields || []).filter((f) => f && f.name);
    for (const el of [...document.querySelectorAll(o.item)].slice(0, MAX)) {
      const r = {};
      if (!fs.length) { r.title = T(el).slice(0, 300); }
      for (const f of fs) {
        const t = f.sel ? el.querySelector(f.sel) : el;
        r[f.name] = !t ? '' : f.attr ? (f.attr === 'href' || f.attr === 'src' ? abs(t.getAttribute(f.attr) || '') : (t.getAttribute(f.attr) || '')) : T(t).slice(0, 400);
      }
      let a = null;                       // 줄의 링크: 뽑는 칸 가운데 링크인 첫 칸 → 없으면 줄 안 첫 링크
      for (const f of fs) { const t = f.sel ? el.querySelector(f.sel) : null; a = t && (t.matches('a[href]') ? t : t.querySelector('a[href]')); if (a) break; }
      a = a || (el.matches('a[href]') ? el : el.querySelector('a[href]'));
      r.link = r.link || (a ? abs(a.getAttribute('href')) : '');
      if (Object.values(r).some((v) => v)) res.items.push(r);
    }
    return res;
  }
  const skipZone = (el) => !!el.closest('nav,header,footer,aside,[role=navigation],[role=banner],[role=contentinfo]');
  const anchors = [...document.querySelectorAll('a[href]')].filter((a) => vis(a) && /^https?:/.test(abs(a.getAttribute('href'))));
  // 한 항목의 칸: 위로 올라가되, 다른 글로 가는 링크(짧은 꼬리표 링크는 빼고)가 섞이기 전까지만
  const alone = (c, href, short) => [...c.querySelectorAll('a[href]')].every((x) => abs(x.getAttribute('href')) === href || T(x).length < short);
  const cardOf = (a, href, lim, test) => { let c = a, best = null;
    for (let i = 0; i < 6 && c && c !== document.body; i++) { if (T(c).length > lim || !alone(c, href, 8)) break; if (!test || test(T(c))) best = c; c = c.parentElement; }
    return best; };
  const lines = (el) => (el.innerText || el.textContent || '').split(/\n+/).map((x) => x.replace(/\s+/g, ' ').trim()).filter(Boolean);
  // 2) 가격: 값이 적힌 칸을 품은 링크
  if (o.mode === 'price') {
    res.how = 'price';
    const seen = new Set();
    for (const a of anchors) {
      const href = abs(a.getAttribute('href'));
      if (seen.has(href)) continue;
      let card = PRICE.test(T(a)) ? a : null;
      if (!card) { let c = a.parentElement; for (let i = 0; i < 4 && c && c !== document.body; i++) { const t = T(c); if (t.length > 420 || !alone(c, href, 4)) break; if (PRICE.test(t)) { card = c; break; } c = c.parentElement; } }
      if (!card) continue;
      const text = T(card), m = text.match(PRICE);
      const img = card.querySelector('img[alt]');
      const pick = (el) => lines(el).find((x) => x.length >= 4 && !PRICE.test(x) && !DATE.test(x) && !/^[\d,.\s원]+$/.test(x)) || '';
      let title = pick(a) || pick(card);
      if (title.length < 4 && img) title = (img.getAttribute('alt') || '').trim();
      if (title.length < 4) title = text.replace(PRICE, ' ').trim();
      title = title.slice(0, 140);
      if (title.length < 4) continue;
      seen.add(href);
      res.items.push({ title, price: Number(m[1].replace(/,/g, '')), link: href, text: text.slice(0, 240) });
      if (res.items.length >= MAX * 2) break;
    }
    return res;
  }
  // 3) 표가 뚜렷한 페이지(직접 지정에서 항목을 안 정했을 때)
  if (o.mode === 'auto') {
    let bt = null, bn = 0;
    for (const t of document.querySelectorAll('table')) { if (!vis(t)) continue; const n = [...t.rows].filter((r) => r.cells.length >= 2).length; if (n > bn) { bn = n; bt = t; } }
    if (bt && bn >= 4) {
      res.how = 'table';
      const rows = [...bt.rows].filter((r) => r.cells.length >= 2);
      const head = rows[0] && [...rows[0].cells].every((c) => c.tagName === 'TH') ? rows.shift() : (bt.tHead && bt.tHead.rows[0]) || null;
      const n = Math.min(8, Math.max(...rows.slice(0, 10).map((r) => r.cells.length)));
      res.cols = [...Array(n)].map((_, i) => (head && head.cells[i] ? T(head.cells[i]).slice(0, 20) : '') || ('칸' + (i + 1)));
      for (const r of rows.slice(0, MAX)) {
        if (head && r === head) continue;
        const it = {}; [...r.cells].slice(0, n).forEach((c, i) => { it['c' + i] = T(c).slice(0, 300); });
        const a = r.querySelector('a[href]'); it.link = a ? abs(a.getAttribute('href')) : '';
        if (Object.keys(it).some((k) => k !== 'link' && it[k])) res.items.push(it);
      }
      if (res.items.length >= 3) return res;
      res.items = []; res.cols = null;
    }
  }
  // 4) 글 목록: 제목처럼 보이는 링크. auto는 같은 모양으로 가장 많이 되풀이되는 링크 묶음만
  res.how = 'list';
  let cand = anchors.filter((a) => { const n = T(a).length; return n >= 8 && n <= 180 && !skipZone(a); });
  if (o.mode === 'auto') {
    const sig = (a) => { let s = [], c = a; for (let i = 0; i < 3 && c; i++) { s.push(c.tagName + '.' + String(c.className || '').split(/\s+/).slice(0, 2).join('.')); c = c.parentElement; } return s.join('<'); };
    const g = new Map();
    for (const a of cand) { const k = sig(a); if (!g.has(k)) g.set(k, []); g.get(k).push(a); }
    let best = null, score = 0;
    for (const arr of g.values()) { if (arr.length < 3) continue; const avg = arr.reduce((s, a) => s + Math.min(T(a).length, 60), 0) / arr.length; const sc = arr.length * avg; if (sc > score) { score = sc; best = arr; } }
    if (best) cand = best;
  }
  const seen = new Set();
  for (const a of cand) {
    const href = abs(a.getAttribute('href')), title = T(a).slice(0, 180);
    if (seen.has(href) || seen.has(title)) continue;
    const card = cardOf(a, href, 700, (t) => t.length > title.length) || a;
    const text = T(card);
    const dm = text.replace(title, ' ').match(DATE);
    let desc = text.replace(title, ' ').replace(dm ? dm[1] : '\u0000', ' ').replace(/\s+/g, ' ').trim();
    seen.add(href); seen.add(title);
    res.items.push({ title, link: href, date: dm ? dm[1].trim() : '', desc: desc.slice(0, 200) });
    if (res.items.length >= MAX * 3) break;
  }
  return res;
}"""


# 글 하나를 연 페이지 안에서 도는 읽기 함수: 본문 글자와 본문 안 사진 주소. o = {imgs}
ARTICLE_JS = r"""(o) => {
  const T = (el) => (el ? (el.innerText || el.textContent || '') : '');
  const abs = (h) => { try { return new URL(h, location.href).href; } catch (e) { return ''; } };
  const meta = (...qs) => { for (const q of qs) { const m = document.querySelector(q); const v = m && (m.getAttribute('content') || '').trim(); if (v) return v; } return ''; };
  const res = { title: meta('meta[property="og:title"]', 'meta[name="title"]') || document.title, site: meta('meta[property="og:site_name"]'),
    date: meta('meta[property="article:published_time"]', 'meta[name="article:published_time"]', 'meta[property="og:article:published_time"]', 'meta[itemprop="datePublished"]'), imgs: [] };
  let nImg = 0;
  const head = (document.body ? T(document.body) : '').slice(0, 3000);
  res.wall = /자동입력 방지|자동 입력 방지|로봇이 아닙니다|비정상적인 (접근|트래픽)|보안문자|captcha|unusual traffic|are you a robot/i.test(head);
  // 본문 칸: 널리 쓰이는 본문 칸 이름 → 없으면 문단 글자가 가장 많이 모인 칸
  let box = null, loose = false;
  const ZONE = 'nav,header,footer,aside,form,[role=navigation],[role=banner],[role=contentinfo]';
  for (const q of ['.se-main-container', '#postViewArea', '.post_ct', '#dic_area', '#newsct_article', '#articleBodyContents', '#articeBody', '[itemprop="articleBody"]',
                   '.article_view', '.article-body', '.article_body', '.tt_article_useless_p_margin', '.entry-content', '.post-content', 'article']) {
    const el = document.querySelector(q); if (el && T(el).trim().length > 80) { box = el; break; } }
  if (!box) { let score = 0;
    for (const el of document.querySelectorAll('div,section,td,main')) { if (el.closest('nav,header,footer,aside')) continue;
      let n = 0; for (const c of el.children) { if (/^(P|BR|H2|H3|BLOCKQUOTE|FIGURE)$/.test(c.tagName)) n += T(c).trim().length + 20; }
      if (n > score) { score = n; box = el; } }
    if (score < 150) { box = document.querySelector('main') || document.body; loose = true; } }
  const dateIn = T(box.closest('article,main,body') || box).match(/\d{4}[.\-\/]\s?\d{1,2}[.\-\/]\s?\d{1,2}/);
  if (!res.date && dateIn) res.date = dateIn[0];
  // 본문 칸을 못 찾아 페이지 전체를 볼 때는 메뉴·머리·꼬리 칸을 빼고 문단만 읽는다
  const raw = loose ? [...box.querySelectorAll('p,h1,h2,h3,li,blockquote,figcaption')].filter((el) => !el.closest(ZONE)).map(T).join('\n') : T(box);
  res.text = raw.split(/\n+/).map((x) => x.replace(/[\s\u200b]+/g, ' ').trim()).filter((x) => x.length > 1).join('\n').slice(0, o.max || 12000);
  const seen = new Set(), JUNK = /sticker|emoticon|emoji|icon|profile|logo|blank|spacer|btn_|button|banner|ad[sx]?[._\/-]|loading|\.svg(\?|$)|\.gif(\?|$)/i;
  for (const im of box.querySelectorAll('img')) {
    if (loose && im.closest(ZONE)) continue;
    let u = im.getAttribute('data-lazy-src') || im.getAttribute('data-src') || im.getAttribute('data-original') || im.currentSrc || im.getAttribute('src') || '';
    u = abs(u);
    if (!/^https?:/.test(u) || JUNK.test(u)) continue;
    const w = im.naturalWidth || Number(im.getAttribute('width')) || 0, h = im.naturalHeight || Number(im.getAttribute('height')) || 0;
    const lazy = /type=w\d+_blur|type=w80/.test(u);
    if (!lazy && ((w && w < 240) || (h && h < 160))) continue;
    try { const x = new URL(u); if (/pstatic\.net$/.test(x.hostname) && x.searchParams.has('type')) { x.searchParams.set('type', 'w966'); u = x.href; } } catch (e) {}
    if (seen.has(u)) continue; seen.add(u);
    nImg++;
    if (res.imgs.length >= (o.imgs || 8)) continue;          // 보관은 정한 장수까지만, 개수는 끝까지 센다(글 채점 기준용)
    const fig = im.closest('figure'), cap = fig && fig.querySelector('figcaption');
    res.imgs.push({ src: u, alt: ((cap ? T(cap) : '') || im.getAttribute('alt') || '').replace(/\s+/g, ' ').trim().slice(0, 120) });
  }
  // 글의 짜임 숫자(v6.38, 블로그 글 채점 기준용): 그림·소제목·영상·지도·표 개수와, 화면에 보이면 공감·댓글 수
  const num = (q) => { const el = document.querySelector(q); const m = el && T(el).replace(/,/g, '').match(/\d+/); return m ? Number(m[0]) : null; };
  if (!loose) res.st = { img: nImg, h: box.querySelectorAll('.se-sectionTitle, .se-quotation, h2, h3').length, vid: box.querySelectorAll('.se-video, video, iframe[src*="youtube"]').length,
    map: box.querySelectorAll('.se-placesMap, .se-map, .se-place').length, tbl: box.querySelectorAll('.se-table, table').length,
    like: num('.u_likeit_list_count, .u_likeit_text._count, em.u_cnt._count'), cmt: num('#commentCount, ._commentCount, .btn_comment em, .comment_count') };
  if (!res.imgs.length) { const og = meta('meta[property="og:image"]'); if (og && !JUNK.test(og)) res.imgs.push({ src: abs(og), alt: '' }); }
  return res;
}"""


def read_url(u):
    """글을 열 주소: 네이버 블로그는 PC 주소가 안쪽 틀이라 본문이 안 보인다 → 모바일 주소로 연다."""
    m = re.match(r"https?://(?:m\.)?blog\.naver\.com/([A-Za-z0-9_\-]+)/(\d+)", u or "")
    if m:
        return f"https://m.blog.naver.com/{m.group(1)}/{m.group(2)}"
    m = re.match(r"https?://(?:m\.)?blog\.naver\.com/PostView\.(?:naver|nhn)\?(.*)", u or "")
    if m:
        q = dict(x.split("=", 1) for x in m.group(1).split("&") if "=" in x)
        if q.get("blogId") and q.get("logNo"):
            return f"https://m.blog.naver.com/{q['blogId']}/{q['logNo']}"
    return u


def _public_host(u):
    """사진을 받아도 되는 바깥 주소인지(내 노트북·집 안 주소로 요청이 나가지 않게)."""
    h = _host(u)
    if not h or "." not in h or h == "localhost" or h.endswith((".local", ".internal", ".lan")):
        return False
    return not re.fullmatch(r"[\d.]+|\[?[0-9a-f:]+\]?", h)


STUCK_MIN = 60


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _toks(s):
    return [t for t in re.split(r"[\s,/·]+", str(s or "").lower()) if len(t) >= 2]


def _title(s):
    """링크에 붙어 읽힌 안내 글자('새 창 열림' 등)를 제목에서 뗀다."""
    return re.sub(r"\s*(새\s*창\s*(으로\s*)?열(림|기)|새창열림|바로가기)\s*$", "", str(s or "")).strip()


def _flat(s):
    return re.sub(r"\s+", "", str(s or "").lower())


def _host(u):
    try:
        return (urlparse(u).hostname or "").removeprefix("www.").removeprefix("m.")
    except Exception:
        return ""


def _words(v):
    if isinstance(v, str):
        v = re.split(r"[,\n]+", v)
    return [str(x).strip() for x in (v or []) if str(x).strip()][:12]


def _urls(v):
    if isinstance(v, str):
        v = re.split(r"[\s,]+", v)
    out = []
    for u in v or []:
        u = str(u).strip()
        if not u:
            continue
        if not re.match(r"^https?://", u):
            u = "https://" + u
        h = _host(u)
        if not h or "." not in h:
            raise ValueError(f"주소 모양이 아니에요: {u[:60]}")
        if any(h == b or h.endswith("." + b) for b in BLOCK_HOSTS):
            raise ValueError("Claude 대화창은 수집 대상으로 둘 수 없어요")
        if u not in out:
            out.append(u)
    if len(out) > MAX_URLS:
        raise ValueError(f"주소는 한 수집에 {MAX_URLS}개까지예요")
    return out


def xlsx(title, head, rows):
    """엑셀 파일(bytes). 첫 줄은 굵은 머리글, 숫자는 숫자 칸으로. 꾸러미 없이 zip + xml로 만든다."""
    def col(i):
        s = ""
        i += 1
        while i:
            i, r = divmod(i - 1, 26)
            s = chr(65 + r) + s
        return s

    def cell(r, c, v, bold=False):
        ref = f"{col(c)}{r}"
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return f'<c r="{ref}"><v>{v}</v></c>'
        v = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", "" if v is None else str(v))[:32000]
        st = ' s="1"' if bold else ""
        return f'<c r="{ref}" t="inlineStr"{st}><is><t xml:space="preserve">{_x(v)}</t></is></c>'

    lines = ["<row r=\"1\">" + "".join(cell(1, i, h, True) for i, h in enumerate(head)) + "</row>"]
    for n, r in enumerate(rows, 2):
        lines.append(f'<row r="{n}">' + "".join(cell(n, i, v) for i, v in enumerate(r)) + "</row>")
    widths = []
    for i, h in enumerate(head):
        w = max([len(str(h))] + [len(str(r[i])) for r in rows[:200] if i < len(r) and r[i] is not None])
        widths.append(f'<col min="{i + 1}" max="{i + 1}" width="{min(60, max(8, int(w * 1.7) + 2))}" customWidth="1"/>')
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    sheet = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet {ns}><sheetViews><sheetView workbookViewId="0">'
             f'<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>{"".join(widths)}</cols>'
             f'<sheetData>{"".join(lines)}</sheetData></worksheet>')
    name = re.sub(r"[\[\]:*?/\\]", " ", title)[:31] or "수집"
    files = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                               '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                               '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                               '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                               '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                       '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook {ns} xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                           f'<sheets><sheet name="{_x(name)}" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                                      '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
                                      '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>',
        "xl/styles.xml": f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet {ns}><fonts count="2"><font><sz val="11"/><name val="맑은 고딕"/></font>'
                         '<font><b/><sz val="11"/><name val="맑은 고딕"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
                         '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
                         '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs></styleSheet>',
        "xl/worksheets/sheet1.xml": sheet,
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)
    return buf.getvalue()


class Gather:
    def __init__(self, rt, data_dir=None, http=None):
        self.rt = rt
        self.img_dir = os.path.join(data_dir or tempfile.gettempdir(), "gather", "img")
        self.http = http                 # 시험용: http(method, url, **kw) -> 응답
        self.db = db = rt.db
        self.running = {}            # job_id -> 시작 시각
        self._retry_at = 0.0
        self._mu = threading.Lock()
        db.x("""CREATE TABLE IF NOT EXISTS ga_jobs(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, kind TEXT NOT NULL,
                cfg TEXT NOT NULL, sched TEXT NOT NULL, on_ INTEGER NOT NULL DEFAULT 1, cols TEXT, created TEXT NOT NULL, last_auto TEXT)""")
        db.x("""CREATE TABLE IF NOT EXISTS ga_runs(id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER NOT NULL, ts TEXT NOT NULL, auto INTEGER NOT NULL DEFAULT 0,
                state TEXT NOT NULL, n INTEGER NOT NULL DEFAULT 0, new_n INTEGER NOT NULL DEFAULT 0, stat TEXT, msg TEXT NOT NULL DEFAULT '')""")
        db.x("""CREATE TABLE IF NOT EXISTS ga_rows(id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER NOT NULL, key TEXT NOT NULL, data TEXT NOT NULL,
                first_run INTEGER NOT NULL, last_run INTEGER NOT NULL, first_ts TEXT NOT NULL, last_ts TEXT NOT NULL, UNIQUE(job_id, key))""")
        db.x("CREATE INDEX IF NOT EXISTS ix_ga_rows_job ON ga_rows(job_id, last_run)")
        from .gather_auto import Auto
        db.x("CREATE TABLE IF NOT EXISTS ga_events(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, auto INTEGER NOT NULL DEFAULT 0, act TEXT NOT NULL, job_id INTEGER, job TEXT NOT NULL DEFAULT '', msg TEXT NOT NULL DEFAULT '')")
        try:
            db.x("ALTER TABLE ga_runs ADD COLUMN ms INTEGER")          # 걸린 시간(v6.52)
        except Exception:
            pass
        self._usage = (0.0, None)
        for r in db.q("SELECT id, data FROM ga_rows WHERE data LIKE '%새 창 열림%' OR data LIKE '%새창열림%'"):          # 예전에 모은 줄의 제목도 고친다(v6.54)
            d = json.loads(r["data"])
            t = _title(d.get("title"))
            if d.get("title") and t and t != d["title"]:
                d["title"] = t
                db.x("UPDATE ga_rows SET data=? WHERE id=?", (json.dumps(d, ensure_ascii=False), r["id"]))
        for _name, _act in (("add", "수집 만들기"), ("save", "수집 고치기"), ("remove", "수집 지우기")):      # 수집을 만들고 고치고 지운 일도 로그에 적는다(v6.51)
            setattr(self, _name, self._logged(getattr(self, _name), _name, _act))
        self.auto = Auto(self)           # 자동수집: 분류를 골라 두면 돌아가며 모은다(gather_auto.py)
        from .gather_wc import WebCollectorLink
        self.wc = WebCollectorLink(self)    # 웹수집기 결과 비춰 보기(읽기만, gather_wc.py)

    @property
    def ego(self):
        return self.rt.blog.ego

    # ---------- 수집 정의 ----------
    def _clean(self, d, old=None):
        d = dict(d or {})
        kind = (old or {}).get("kind") or d.get("kind")
        if kind == "auto":
            return self.auto.clean(d, old)
        if kind == "wc":
            raise ValueError("웹수집기 수집은 노트북의 웹수집기 프로그램에서 만들고 고쳐요. 여기서는 결과를 받아 보기만 해요")
        if kind not in KINDS:
            raise ValueError("수집 갈래를 골라 주세요")
        c = d.get("cfg") or {}
        cfg = {"query": str(c.get("query") or "").strip()[:60], "urls": _urls(c.get("urls")), "must": _words(c.get("must")), "skip": _words(c.get("skip"))}
        if kind == "topic":
            cfg["from"] = [f for f in (c.get("from") or list(TOPIC_FROM)) if f in TOPIC_FROM]
            for k, dv, mx in (("per", PER_RUN, PER_MAX), ("imgs", IMGS, IMGS_MAX)):
                try:
                    cfg[k] = min(mx, max(0 if k == "imgs" else 1, int(c.get(k) if c.get(k) not in (None, "") else dv)))
                except (TypeError, ValueError):
                    raise ValueError("글 수·사진 수는 숫자로 넣어 주세요")
            if not cfg["query"] and not cfg["urls"]:
                raise ValueError("주제어나 글 목록 주소 중 하나는 넣어 주세요")
            if cfg["query"] and not cfg["from"] and not cfg["urls"]:
                raise ValueError("찾을 곳(블로그·뉴스)을 하나 이상 골라 주세요")
        elif kind == "page":
            cfg["item"] = str(c.get("item") or "").strip()[:200]
            fs = []
            for f in (c.get("fields") or [])[:8]:
                n = str((f or {}).get("name") or "").strip()[:20]
                if n:
                    fs.append({"name": n, "sel": str(f.get("sel") or "").strip()[:200], "attr": str(f.get("attr") or "").strip()[:30]})
            cfg["fields"] = fs
            if not cfg["urls"]:
                raise ValueError("수집할 주소를 하나 이상 넣어 주세요")
        elif kind == "price":
            cfg["sites"] = [s for s in (c.get("sites") or list(PRICE_SITES)) if s in PRICE_SITES] or list(PRICE_SITES)
            for k in ("min", "max"):
                try:
                    cfg[k] = max(0, int(float(str(c.get(k) or 0).replace(",", ""))))
                except ValueError:
                    raise ValueError("가격 범위는 숫자로 넣어 주세요")
            if not cfg["query"]:
                raise ValueError("제품 이름을 넣어 주세요")
        elif kind == "reviews":
            if not cfg["query"]:
                raise ValueError("가게 이름(지역과 함께)을 넣어 주세요")
        elif not cfg["query"] and not cfg["urls"]:
            raise ValueError("검색어나 공지 게시판 주소 중 하나는 넣어 주세요")
        s = d.get("sched") or {}
        mode = s.get("mode") if s.get("mode") in ("off", "daily", "weekly") else "off"
        tm = str(s.get("time") or "07:30")
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", tm):
            raise ValueError("시각은 07:30처럼 넣어 주세요")
        sched = {"mode": mode, "time": tm, "dow": min(6, max(0, int(s.get("dow") or 0)))}
        name = str(d.get("name") or "").strip()[:40] or cfg["query"] or _host((cfg["urls"] or [""])[0]) or KINDS[kind][0]
        return name, kind, cfg, sched

    # ---------- 로그(v6.51): 모으기 한 번(ga_runs)과 수집을 만들고·고치고·지운 일(ga_events)을 한 줄로 이어 본다. 자동/직접을 나눈다 ----------
    def _logged(self, fn, name, act):
        def run(*a, **k):
            jid = a[0] if name != "add" and a and isinstance(a[0], int) else None
            d = (a[0] if name == "add" else a[1] if len(a) > 1 else None) or {}
            job = ""
            if jid:
                try:
                    job = self._job(jid)["name"]
                except Exception:
                    job = ""
            r = fn(*a, **k)
            what = act
            if name == "save" and isinstance(d, dict) and set(d) <= {"on"}:
                what = "자동으로 모으기 켬" if d.get("on") else "자동으로 모으기 끔"
            try:
                if name == "add" and isinstance(r, dict) and r.get("id"):
                    jid, job = r["id"], self._job(r["id"])["name"]
                self.db.x("INSERT INTO ga_events(ts, auto, act, job_id, job, msg) VALUES(?,?,?,?,?,?)", (_now(), 0, what, jid, str(job or (d.get("name") if isinstance(d, dict) else "") or "")[:60], ""))
                self.db.x("DELETE FROM ga_events WHERE id <= (SELECT MAX(id) FROM ga_events) - 2000")
            except Exception:
                pass
            return r
        return run

    def log(self, who="", before="", n=120, bad=False):
        """수집 로그: 새것부터. who = '' 전체 | 'me' 직접 | 'auto' 자동. before = 이 시각보다 앞의 것(더 보기)."""
        n = max(20, min(300, int(n or 120)))
        cond, args = [], []
        if who == "me":
            cond.append("auto=0")
        elif who == "auto":
            cond.append("auto=1")
        if before:
            cond.append("ts < ?")
            args.append(str(before)[:19])
        w = (" AND " + " AND ".join(cond)) if cond else ""
        out = []
        wr = w.replace('auto', 'r.auto').replace('ts <', 'r.ts <') + (" AND r.state IN ('fail','wall','empty')" if bad else "")
        for r in self.db.q(f"SELECT r.id, r.ts, r.auto, r.state, r.n, r.new_n, r.stat, r.msg, r.job_id, r.ms, j.name, j.kind FROM ga_runs r LEFT JOIN ga_jobs j ON j.id=r.job_id WHERE 1=1{wr} ORDER BY r.ts DESC, r.id DESC LIMIT ?", (*args, n + 1)):
            try:
                stat = json.loads(r["stat"]) if r["stat"] else {}
            except ValueError:
                stat = {}
            out.append({"key": f"r{r['id']}", "ts": r["ts"], "auto": bool(r["auto"]), "type": "run", "act": "모으기", "state": r["state"], "n": r["n"], "new": r["new_n"],
                        "job": r["name"] or "(지운 수집)", "job_id": r["job_id"] if r["name"] else None, "kind": r["kind"] or "", "msg": r["msg"] or "", "stat": stat if isinstance(stat, dict) else {}, "ms": r["ms"]})
        for r in ([] if bad else self.db.q(f"SELECT * FROM ga_events WHERE 1=1{w} ORDER BY ts DESC, id DESC LIMIT ?", (*args, n + 1))):
            out.append({"key": f"e{r['id']}", "ts": r["ts"], "auto": bool(r["auto"]), "type": "event", "act": r["act"], "state": "ok", "n": 0, "new": 0, "job": r["job"], "job_id": r["job_id"], "kind": "", "msg": r["msg"], "stat": {}})
        out.sort(key=lambda x: (x["ts"], x["key"]), reverse=True)
        more = len(out) > n
        today = _now()[:10]
        c = self.db.one("SELECT SUM(auto=1) AS a, SUM(auto=0) AS m, SUM(state IN ('fail','wall')) AS bad, SUM(new_n) AS new FROM ga_runs WHERE ts >= ?", (today,)) or {}
        ev = (self.db.one("SELECT COUNT(*) AS n FROM ga_events WHERE ts >= ?", (today,)) or {"n": 0})["n"]
        return {"rows": out[:n], "more": more, "today": {"auto": int(c.get("a") or 0), "me": int(c.get("m") or 0) + int(ev or 0), "bad": int(c.get("bad") or 0), "new": int(c.get("new") or 0)}}

    def add(self, d):
        name, kind, cfg, sched = self._clean(d)
        if (self.db.one("SELECT COUNT(*) AS n FROM ga_jobs WHERE kind!='wc'") or {"n": 0})["n"] >= 40:
            raise ValueError("수집은 40개까지 둘 수 있어요. 안 쓰는 것을 지워 주세요")
        if kind == "auto" and (self.db.one("SELECT COUNT(*) AS n FROM ga_jobs WHERE kind='auto'") or {"n": 0})["n"] >= self.auto.limits()["max_plans"]:
            raise ValueError("자동수집은 8개까지 둘 수 있어요. 안 쓰는 것을 지워 주세요")
        jid = self.db.x("INSERT INTO ga_jobs(name,kind,cfg,sched,on_,created) VALUES(?,?,?,?,1,?)",
                        (name, kind, json.dumps(cfg, ensure_ascii=False), json.dumps(sched), _now()))
        return {"id": jid, "view": self.view()}

    def save(self, jid, d):
        old = self._job(jid)
        if set(d or {}) <= {"on"}:
            self.db.x("UPDATE ga_jobs SET on_=? WHERE id=?", (1 if d.get("on") else 0, jid))
            return self.view()
        name, kind, cfg, sched = self._clean(d, old)
        self.db.x("UPDATE ga_jobs SET name=?, cfg=?, sched=?, on_=? WHERE id=?",
                  (name, json.dumps(cfg, ensure_ascii=False), json.dumps(sched), 1 if d.get("on", old["on"]) else 0, jid))
        return self.view()

    def remove(self, jid):
        self._job(jid)
        if jid in self.running:
            raise ValueError("지금 모으는 중이에요. 끝난 뒤에 지워 주세요")
        if self._job(jid)["kind"] == "wc":
            self.wc.forget(self._job(jid)["cfg"].get("wc"))
        for t in ("ga_rows", "ga_runs", "ga_targets", "ga_stores"):
            self.db.x(f"DELETE FROM {t} WHERE job_id=?", (jid,))
        shutil.rmtree(os.path.join(self.img_dir, str(int(jid))), ignore_errors=True)
        self.db.x("DELETE FROM ga_jobs WHERE id=?", (jid,))
        return self.view()

    def _job(self, jid):
        r = self.db.one("SELECT * FROM ga_jobs WHERE id=?", (jid,))
        if not r:
            raise ValueError("없는 수집이에요")
        r["cfg"], r["sched"], r["on"] = json.loads(r["cfg"]), json.loads(r["sched"]), bool(r.pop("on_"))
        r["cols"] = json.loads(r["cols"]) if r.get("cols") else None
        return r

    # ---------- 열 주소·거르기 ----------
    def pages(self, job):
        """이 수집이 여는 주소들: [{url, src, opt}]"""
        k, c = job["kind"], job["cfg"]
        if k in NO_NEW:
            return []
        q = quote(c.get("query") or "")
        out = []
        if k == "price":
            out = [{"url": PRICE_SITES[s][1].format(q=q), "src": PRICE_SITES[s][0], "opt": {"mode": "price", "max": 60}} for s in c.get("sites") or []]
        elif k == "topic":
            if c.get("query") and "blog" in (c.get("from") or []):
                out.append({"url": BLOG_URL.format(q=q), "src": "", "as": "reviews", "type": "블로그", "opt": {"mode": "list", "max": 60}})
            if c.get("query") and "news" in (c.get("from") or []):
                out.append({"url": NEWS_URL.format(q=q), "src": "", "as": "news", "type": "뉴스", "opt": {"mode": "list", "max": 60}})
            out += [{"url": u, "src": _host(u), "as": "site", "type": "사이트", "opt": {"mode": "auto", "max": 40}} for u in c.get("urls") or []]
        elif k == "reviews":
            out = [{"url": BLOG_URL.format(q=q), "src": "", "opt": {"mode": "list", "max": 60}}]
        elif k == "news":
            if c.get("query"):
                out.append({"url": NEWS_URL.format(q=q), "src": "", "opt": {"mode": "list", "max": 60}})
            out += [{"url": u, "src": _host(u), "opt": {"mode": "auto", "max": 60}} for u in c.get("urls") or []]
        else:
            opt = {"mode": "auto", "max": 100, "item": c.get("item") or "", "fields": c.get("fields") or []}
            out = [{"url": u, "src": _host(u), "opt": opt} for u in c.get("urls") or []]
        return out[:MAX_URLS]

    def refine(self, job, page, items):
        """페이지에서 읽은 것 → 표에 넣을 줄. 검색어와 상관없는 링크(메뉴·광고)를 걸러 낸다."""
        k, c = page.get("as") or job["kind"], job["cfg"]
        must = [_flat(w) for w in c.get("must") or []]
        skip = [_flat(w) for w in c.get("skip") or []]
        toks = [_flat(t) for t in _toks(c.get("query"))]
        from_search = bool(toks) and ("search.naver.com" in page["url"] or k == "price")
        need = (len(toks) + 1) // 2
        out = []
        for it in items or []:
            if not isinstance(it, dict):
                continue
            it = {kk: (v if isinstance(v, (int, float)) else str(v or "").strip()) for kk, v in it.items()}
            if it.get("title"):
                it["title"] = _title(it["title"])
            blob = _flat(" ".join(str(v) for kk, v in it.items() if kk != "link"))
            name = _flat(it.get("title") or blob)
            if skip and any(w in blob for w in skip):
                continue
            if must and not all(w in blob for w in must):
                continue
            if from_search and not must and sum(1 for t in toks if t in (name if k == "price" else blob)) < need:
                continue
            link, h = it.get("link") or "", _host(it.get("link") or "")
            if k == "reviews" and not any(h == b or h.endswith("." + b) for b in BLOGS):
                continue
            if k == "news" and from_search and (not h or h.endswith("search.naver.com") or h in ("naver.com", "help.naver.com", "nid.naver.com")):
                continue
            if k == "price":
                p = int(it.get("price") or 0)
                if p < 1000 or (c.get("min") and p < c["min"]) or (c.get("max") and p > c["max"]):
                    continue
                it = {"title": it["title"], "price": p, "src": page.get("src") or h, "link": link}
            if page.get("type"):
                it["type"] = page["type"]
            elif k in ("news", "reviews"):
                src = h
                if k == "reviews" and h.endswith("blog.naver.com"):
                    m = re.search(r"blog\.naver\.com/([A-Za-z0-9_\-]+)", link)
                    src = m.group(1) if m else h
                it = {"title": it.get("title", ""), "src": src, "date": it.get("date", ""), "desc": it.get("desc", "")[:160 if k == "reviews" else 200], "link": link}
            elif k == "site":
                if not link or not it.get("title"):
                    continue
                it = {"title": it.get("title") or it.get("c1") or it.get("c0") or "", "src": h, "date": it.get("date", ""), "desc": it.get("desc", "")[:200], "link": link}
            elif "src" not in it and len(job["cfg"].get("urls") or []) > 1:
                it["src"] = page.get("src") or ""
            out.append(it)
        return out

    @staticmethod
    def _key(it):
        base = it.get("link") or json.dumps({k: v for k, v in it.items() if k != "price"}, ensure_ascii=False, sort_keys=True)
        return hashlib.sha1(base.encode("utf-8")).hexdigest()[:20]

    # ---------- 실행 ----------
    def run(self, jid, auto=False):
        """화면의 '지금 모으기'. 뒤에서 돌리고 바로 돌아온다."""
        job = self._job(jid)
        if job["kind"] == "wc":           # 웹수집기 수집은 그 프로그램이 모은다. 여기서는 결과를 지금 다시 받아 오기만
            if not self.wc.cfg()["on"]:
                raise ValueError("웹수집기 연결이 꺼져 있어요. 수집함 맨 아래 '웹수집기 연결'에서 켜 주세요")
            self.wc.kick()
            return self.view()
        with self._mu:
            if jid in self.running:
                raise ValueError("이미 모으는 중이에요")
            if not auto and not self.ego.ready():
                st = self.ego.status(fresh=True)
                if not st["ready"]:
                    raise ValueError(st["msg"] if st["installed"] else "노트북에 Ego Lite가 없어요. 블로그 › 채널 탭에서 설치 안내를 볼 수 있어요")
            if not auto and job["kind"] == "auto":
                self.auto.check(job)
            self.running[jid] = _now()
        self.ego.job(lambda: self._do(job, auto))
        return self.view()

    def _do(self, job, auto):
        jid = job["id"]
        t0, start = time.time(), _now()
        try:
            if job["kind"] == "auto":
                self.auto.cycle(job, auto)
                return
            pages = self.pages(job)
            got = self.ego.harvest(pages, HARVEST_JS, name=f"gather {jid}")
            rid = self._store(job, pages, got, auto)
            if job["kind"] == "topic":
                self._read_new(job, rid)
        except Exception as e:
            self.db.x("INSERT INTO ga_runs(job_id,ts,auto,state,msg) VALUES(?,?,?,?,?)", (jid, _now(), int(auto), "fail", str(e)[:240]))
        finally:
            try:          # 걸린 시간을 이번 기록에 적는다
                self.db.x("UPDATE ga_runs SET ms=? WHERE id=(SELECT MAX(id) FROM ga_runs WHERE job_id=? AND ts>=?)", (int((time.time() - t0) * 1000), jid, start))
            except Exception:
                pass
            self.running.pop(jid, None)

    def _store(self, job, pages, got, auto):
        jid, now = job["id"], _now()
        rows, notes, walls, cols = [], [], 0, None
        for pg, res in zip(pages, got or []):
            label = pg.get("src") or pg.get("type") or _host(pg["url"])
            if not res.get("ok"):
                notes.append(f"{label}: 열지 못함")
                continue
            if res.get("wall") and not res.get("items"):
                walls += 1
                notes.append(f"{label}: 사람 확인 화면이 떠서 멈춤")
                continue
            part = self.refine(job, pg, res.get("items"))
            if res.get("cols") and not cols:
                cols = res["cols"]
            if not part:
                notes.append(f"{label}: 맞는 항목 없음")
            rows += part
        seen, uniq = set(), []
        for it in rows:
            k = self._key(it)
            if k not in seen:
                seen.add(k)
                uniq.append((k, it))
        state = "ok" if uniq else ("wall" if walls else "empty")
        stat = None
        if job["kind"] == "price" and uniq:
            ps = sorted(it["price"] for _, it in uniq)
            stat = {"min": ps[0], "med": int(statistics.median(ps)), "max": ps[-1], "n": len(ps)}
        rid = self.db.x("INSERT INTO ga_runs(job_id,ts,auto,state,n,stat,msg) VALUES(?,?,?,?,?,?,?)",
                        (jid, now, int(auto), state, len(uniq), json.dumps(stat) if stat else None, " · ".join(notes)[:240]))
        new_n = 0
        for k, it in uniq:
            old = self.db.one("SELECT id, data FROM ga_rows WHERE job_id=? AND key=?", (jid, k))
            if old:
                prev = json.loads(old["data"])
                if job["kind"] == "price" and prev.get("price") and prev["price"] != it.get("price"):
                    it["was"] = prev["price"]
                elif prev.get("was"):
                    it["was"] = prev["was"]
                for keep in ("body", "imgs", "read", "tries", "site", "st", "hide"):          # 이미 읽어 둔 본문·사진은 그대로 둔다
                    if keep in prev:
                        it[keep] = prev[keep]
                if prev.get("read") and prev.get("date") and not it.get("date"):
                    it["date"] = prev["date"]
                self.db.x("UPDATE ga_rows SET data=?, last_run=?, last_ts=? WHERE id=?", (json.dumps(it, ensure_ascii=False), rid, now, old["id"]))
            else:
                new_n += 1
                self.db.x("INSERT INTO ga_rows(job_id,key,data,first_run,last_run,first_ts,last_ts) VALUES(?,?,?,?,?,?,?)",
                          (jid, k, json.dumps(it, ensure_ascii=False), rid, rid, now, now))
        self.db.x("UPDATE ga_runs SET new_n=? WHERE id=?", (new_n, rid))
        if cols and job["kind"] == "page":
            self.db.x("UPDATE ga_jobs SET cols=? WHERE id=?", (json.dumps(cols, ensure_ascii=False), jid))
        over = (self.db.one("SELECT COUNT(*) AS n FROM ga_rows WHERE job_id=?", (jid,)) or {"n": 0})["n"] - (TOPIC_ROWS if job["kind"] == "topic" else MAX_ROWS)
        if over > 0:
            for old in self.db.q("SELECT id, data FROM ga_rows WHERE job_id=? ORDER BY first_run, id LIMIT ?", (jid, over)):
                self._drop_files(jid, json.loads(old["data"]))
                self.db.x("DELETE FROM ga_rows WHERE id=?", (old["id"],))
        self.db.x("DELETE FROM ga_runs WHERE job_id=? AND id NOT IN (SELECT id FROM ga_runs WHERE job_id=? ORDER BY id DESC LIMIT 120)", (jid, jid))
        return rid

    # ---------- 주제: 새 글을 열어 본문·사진 보관 ----------
    def _read_new(self, job, rid, limit=None, oldest=False, write=True):
        """아직 안 읽은 글을 최근 것부터(oldest면 먼저 찾은 것부터) limit개까지 열어 본문과 사진을 보관한다. 실패한 글은 두 번까지만 다시 본다.
        돌려주는 값: {opened, done, pics, walls, wall_list, err}. write면 그 수집 기록(ga_runs)에 결과 글을 적는다.
        wall_list는 사람 확인 화면이 뜬 글들 [(이번 묶음에서 몇 번째, 주소)] — 자동수집이 '어느 시점에 멈췄는지' 적는 데 쓴다."""
        jid, c = job["id"], job["cfg"]
        out = {"opened": 0, "done": 0, "pics": 0, "walls": 0, "wall_list": [], "err": ""}
        limit = min(PER_MAX, int(limit or c.get("per") or PER_RUN))
        todo = []
        for r in self.db.q(f"SELECT id, data FROM ga_rows WHERE job_id=? ORDER BY {'first_run, id' if oldest else 'first_run DESC, id'}", (jid,)):
            d = json.loads(r["data"])
            if d.get("read") or d.get("hide") or int(d.get("tries") or 0) >= 2 or not d.get("link"):
                continue
            todo.append((r["id"], d))
            if len(todo) >= limit:
                break
        if not todo:
            return out
        out["opened"] = len(todo)
        try:
            got = self.ego.read_articles([read_url(d["link"]) for _, d in todo], ARTICLE_JS, {"imgs": int(c.get("imgs", IMGS)), "max": BODY_MAX}, name=f"gather read {jid}")
        except Exception as e:
            out["err"] = f"글 본문을 읽지 못함: {e}"[:200]
            if write:
                self.db.x("UPDATE ga_runs SET msg=? WHERE id=?", (out["err"], rid))
            return out
        done = walls = pics = 0
        for i, ((row_id, d), res) in enumerate(zip(todo, got or [])):
            text = str(res.get("text") or "").strip() if res.get("ok") else ""
            if res.get("wall") and len(text) < 200:
                walls += 1
                out["wall_list"].append((i, res.get("final") or d["link"]))
                if not _host(res.get("final") or d["link"]).endswith("naver.com"):       # 네이버가 아닌 사이트의 자체 확인 화면: 두 번까지만 다시 본다
                    d["tries"] = int(d.get("tries") or 0) + 1
                    self.db.x("UPDATE ga_rows SET data=? WHERE id=?", (json.dumps(d, ensure_ascii=False), row_id))
                continue                     # 네이버의 사람 확인 화면: 시도 횟수를 올리지 않고 다음 수집 때 다시 본다
            if len(text) < 80:
                d["tries"] = int(d.get("tries") or 0) + 1
            else:
                d["body"], d["read"] = text[:BODY_MAX], _now()
                d["imgs"] = self._save_imgs(jid, row_id, res.get("imgs") or [], res.get("final") or d["link"], int(c.get("imgs", IMGS)))
                if isinstance(res.get("st"), dict):
                    d["st"] = {k: res["st"].get(k) for k in ("img", "h", "vid", "map", "tbl", "like", "cmt")}
                if res.get("date") and not d.get("date"):
                    d["date"] = str(res["date"])[:10]
                if res.get("site"):
                    d["site"] = str(res["site"])[:40]
                done += 1
                pics += sum(1 for im in d["imgs"] if im.get("f"))
            self.db.x("UPDATE ga_rows SET data=? WHERE id=?", (json.dumps(d, ensure_ascii=False), row_id))
        out.update(done=done, pics=pics, walls=walls)
        if write:
            run = self.db.one("SELECT msg, stat FROM ga_runs WHERE id=?", (rid,)) or {"msg": ""}
            note = f"본문 {done}편·사진 {pics}장 보관" + (f" · 사람 확인 화면 {walls}편은 다음에" if walls else "")
            self.db.x("UPDATE ga_runs SET msg=?, stat=? WHERE id=?", ((" · ".join(x for x in (note, run["msg"]) if x))[:240], json.dumps({"read": done, "pics": pics}), rid))
        return out

    def _get(self, url, referer):
        import requests
        fn = self.http or requests.request
        return fn("GET", url, timeout=15, stream=False, headers={"Referer": referer, "Accept": "image/avif,image/webp,image/*,*/*;q=0.8",
                  "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"})

    def _save_imgs(self, jid, row_id, imgs, referer, limit):
        """본문 사진을 노트북에 줄여 보관(긴 변 1280, 작은 그림 360). 못 받은 사진은 주소만 남긴다."""
        from PIL import Image
        d = os.path.join(self.img_dir, str(int(jid)))
        out = []
        for im in imgs[:limit]:
            src = str(im.get("src") or "")
            it = {"src": src, "alt": str(im.get("alt") or "")[:120]}
            if _public_host(src):
                try:
                    r = self._get(src, referer)
                    raw = r.content if getattr(r, "ok", False) else b""
                    if 0 < len(raw) <= 15 * 1024 * 1024:
                        pic = Image.open(io.BytesIO(raw))
                        pic.load()
                        if min(pic.size) < IMG_MIN:
                            continue                  # 아이콘·꾸밈 그림
                        pic = pic.convert("RGB")
                        name = hashlib.sha1(f"{row_id}:{src}".encode()).hexdigest()[:16]
                        os.makedirs(d, exist_ok=True)
                        big = pic.copy()
                        big.thumbnail((IMG_SIDE, IMG_SIDE))
                        big.save(os.path.join(d, name + ".jpg"), "JPEG", quality=84)
                        pic.thumbnail((THUMB_SIDE, THUMB_SIDE))
                        pic.save(os.path.join(d, name + "_t.jpg"), "JPEG", quality=78)
                        it.update(f=name, w=big.size[0], h=big.size[1])
                except Exception:
                    pass
                time.sleep(0 if self.http else 0.25)
            out.append(it)
        return out

    def _drop_files(self, jid, d):
        for im in d.get("imgs") or []:
            if im.get("f"):
                for tail in (".jpg", "_t.jpg"):
                    try:
                        os.remove(os.path.join(self.img_dir, str(int(jid)), im["f"] + tail))
                    except OSError:
                        pass

    def img_path(self, jid, name):
        if not re.fullmatch(r"[0-9a-f]{16}(_t)?", name or ""):
            return None
        f = os.path.join(self.img_dir, str(int(jid)), name + ".jpg")
        return f if os.path.isfile(f) else None

    def row(self, jid, row_id):
        """글 하나 전체(본문·사진)."""
        job = self._job(jid)
        r = self.db.one("SELECT id, data, first_ts, last_ts FROM ga_rows WHERE job_id=? AND id=?", (jid, row_id))
        if not r:
            raise ValueError("없는 글이에요")
        d = json.loads(r["data"])
        d.update(_id=r["id"], _first=r["first_ts"][:10], _last=r["last_ts"][:10], job={"id": jid, "name": job["name"]})
        ids = [x["id"] for x in self.db.q("SELECT id FROM ga_rows WHERE job_id=? AND data LIKE '%\"read\": \"%' AND data NOT LIKE '%\"hide\": 1%' ORDER BY first_run DESC, id", (jid,))]
        if row_id in ids:          # 목록과 같은 차례로 앞·뒤 글(본문을 보관한 글끼리)
            i = ids.index(row_id)
            d.update(_prev=ids[i - 1] if i else None, _next=ids[i + 1] if i + 1 < len(ids) else None, _at=i + 1, _of=len(ids))
        return d

    def hide(self, jid, row_id, on=True):
        """결과에서 빼기(되돌릴 수 있다). 줄은 남겨 두어 다음 수집 때 '새 항목'으로 다시 올라오지 않게 한다."""
        self._job(jid)
        r = self.db.one("SELECT id, data FROM ga_rows WHERE job_id=? AND id=?", (jid, row_id))
        if not r:
            raise ValueError("없는 줄이에요")
        d = json.loads(r["data"])
        if on:
            d["hide"] = 1
        else:
            d.pop("hide", None)
        self.db.x("UPDATE ga_rows SET data=? WHERE id=?", (json.dumps(d, ensure_ascii=False), r["id"]))
        return {"ok": True}

    def unhide(self, jid):
        self._job(jid)
        n = 0
        for r in self.db.q("SELECT id, data FROM ga_rows WHERE job_id=? AND data LIKE '%\"hide\": 1%'", (jid,)):
            d = json.loads(r["data"])
            if d.pop("hide", None):
                self.db.x("UPDATE ga_rows SET data=? WHERE id=?", (json.dumps(d, ensure_ascii=False), r["id"]))
                n += 1
        return {"ok": True, "n": n}

    def copy(self, jid):
        """같은 설정으로 하나 더 만든다(이름 끝에 '복사', 자동 실행은 꺼 둔다)."""
        job = self._job(jid)
        if job["kind"] == "auto":
            raise ValueError("자동수집은 '자동수집 더 만들기'로 만들어 주세요")
        if job["kind"] == "wc":
            raise ValueError("웹수집기 수집은 그 프로그램에서 복사해 주세요")
        return self.add({"kind": job["kind"], "name": (job["name"][:36] + " 복사"), "cfg": job["cfg"], "sched": dict(job["sched"], mode="off")})

    def find(self, q, limit=60):
        """모은 것 전체에서 찾기: 제목·본문·그 밖의 칸. 수집을 가리지 않는다."""
        q = str(q or "").strip()[:40]
        if len(q) < 2:
            return {"q": q, "rows": [], "more": False}
        names = {r["id"]: r for r in self.db.q("SELECT id, name, kind FROM ga_jobs")}
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        out = []
        for r in self.db.q("SELECT id, job_id, data, first_ts FROM ga_rows WHERE data LIKE ? ESCAPE '\\' ORDER BY id DESC LIMIT 400", (like,)):
            d, j = json.loads(r["data"]), names.get(r["job_id"])
            if not j or d.get("hide"):
                continue
            title = str(d.get("title") or d.get("c0") or next((str(v) for k, v in d.items() if k != "link" and isinstance(v, str) and v), ""))
            text = " ".join(str(v) for k, v in d.items() if k not in ("link", "imgs", "st", "key", "tkey", "sid", "read", "tries", "hide") and isinstance(v, str))
            i = text.lower().find(q.lower())
            if i < 0:          # 주소나 사진 정보에만 걸린 것은 뺀다
                continue
            a = max(0, i - 40)
            out.append({"job": j["id"], "job_name": j["name"], "kind": j["kind"], "row": r["id"], "title": title[:120], "hit": ("…" if a else "") + text[a:i + len(q) + 80].replace("\n", " "),
                        "at": i - a + (1 if a else 0), "len": len(q), "link": d.get("link") or "", "read": bool(d.get("read")), "price": d.get("price"), "ts": r["first_ts"]})
            if len(out) > limit:
                break
        return {"q": q, "rows": out[:limit], "more": len(out) > limit}

    def usage(self):
        """보관한 양: 줄 수, 사진 수, 사진 크기(MB). 폴더를 훑으므로 10분에 한 번만 다시 센다."""
        at, val = self._usage
        if val is None or time.time() - at > 600:
            pics = size = 0
            for root, _dirs, files in os.walk(self.img_dir):
                for f in files:
                    try:
                        size += os.path.getsize(os.path.join(root, f))
                    except OSError:
                        continue
                    pics += 0 if f.endswith("_t.jpg") else 1
            val = {"pics": pics, "mb": round(size / 1048576, 1)}
            self._usage = (time.time(), val)
        return dict(val, rows=(self.db.one("SELECT COUNT(*) AS n FROM ga_rows") or {"n": 0})["n"])

    # ---------- 자동 실행(1분에 한 번 불린다) ----------
    def due(self, job, now=None):
        now = now or datetime.now()
        if job["kind"] == "wc":
            return False
        if job["kind"] == "auto":
            return self.auto.due(job, now)
        s = job["sched"]
        if not job["on"] or s["mode"] == "off" or job.get("last_auto") == now.strftime("%Y-%m-%d"):
            return False
        if s["mode"] == "weekly" and now.weekday() != s["dow"]:
            return False
        return now.strftime("%H:%M") >= s["time"]

    def tick(self, now=None):
        now = now or datetime.now()
        try:
            self.wc.tick()              # 웹수집기 결과 받아 오기(5분마다, 뒤에서)
        except Exception:
            pass
        for jid, ts in list(self.running.items()):          # 한 시간 넘게 안 끝난 수집은 멈춘 것으로 보고 풀어 준다(다른 수집이 계속 밀리지 않게)
            try:
                old = (datetime.now() - datetime.fromisoformat(ts)).total_seconds() > STUCK_MIN * 60
            except ValueError:
                old = True
            if old:
                self.running.pop(jid, None)
                self.db.x("INSERT INTO ga_runs(job_id,ts,auto,state,msg) VALUES(?,?,?,?,?)", (jid, _now(), 1, "fail", f"{STUCK_MIN}분 넘게 끝나지 않아 멈춘 것으로 봤어요"))
        if self.running:
            return None
        ids = [r["id"] for r in self.db.q("SELECT id FROM ga_jobs WHERE on_=1 ORDER BY id")]
        for jid in ids:
            job = self._job(jid)
            if not self.due(job, now):
                continue
            if time.time() < self._retry_at:
                return None
            if not self.ego.ready():            # 꺼져 있으면 오늘 몫을 버리지 않고 RETRY_MIN분 뒤에 다시 본다
                self._retry_at = time.time() + RETRY_MIN * 60
                return None
            # 먼저 적는다(실패해도 같은 날·같은 주기 안에 다시 돌지 않게). 자동수집은 시각까지 적어 주기를 잰다
            self.db.x("UPDATE ga_jobs SET last_auto=? WHERE id=?", (now.isoformat(timespec="seconds") if job["kind"] == "auto" else now.strftime("%Y-%m-%d"), jid))
            try:
                self.run(jid, auto=True)
            except ValueError:
                return None
            return jid
        return None

    def next_at(self, job, now=None):
        now = now or datetime.now()
        if job["kind"] == "wc":
            return job["cfg"].get("next")
        if job["kind"] == "auto":
            return self.auto.next_at(job, now)
        s = job["sched"]
        if not job["on"] or s["mode"] == "off":
            return None
        h, m = map(int, s["time"].split(":"))
        for add in range(0, 8):
            d = (now + timedelta(days=add)).replace(hour=h, minute=m, second=0, microsecond=0)
            if s["mode"] == "weekly" and d.weekday() != s["dow"]:
                continue
            if add == 0 and job.get("last_auto") == now.strftime("%Y-%m-%d"):
                continue
            if add == 0 and d < now:
                return now.isoformat(timespec="minutes")          # 시각이 지났고 오늘 몫이 남음 → 곧
            return d.isoformat(timespec="minutes")
        return None

    # ---------- 보기 ----------
    def cols_of(self, job):
        if job["kind"] == "wc":
            cols = [[c["id"], c["name"]] for c in job["cfg"].get("cols") or []] or [["title", "제목"]]
            if self.db.one("""SELECT 1 AS x FROM ga_rows WHERE job_id=? AND (data LIKE '%"files":%' OR data LIKE '%"imgs":%') LIMIT 1""", (job["id"],)):
                cols.append(["_files", "파일"])
            return cols
        if job["kind"] != "page":
            return [list(c) for c in COLS[job["kind"]]]
        c = job["cfg"]
        if c.get("item") and c.get("fields"):
            cols = [[f["name"], f["name"]] for f in c["fields"] if f["name"] != "link"]
        elif job.get("cols"):
            cols = [[f"c{i}", n] for i, n in enumerate(job["cols"])]
        else:
            cols = [list(x) for x in COLS["page"]]
        if len(c.get("urls") or []) > 1:
            cols.append(["src", "곳"])
        return cols

    def _sched_text(self, s):
        return "돌아가며" if s["mode"] == "auto" else "수동" if s["mode"] == "off" else f"매일 {s['time']}" if s["mode"] == "daily" else f"매주 {DOW[s['dow']]} {s['time']}"

    def _brief_job(self, job):
        jid = job["id"]
        last = self.db.one("SELECT id, ts, state, n, new_n, msg, stat, auto FROM ga_runs WHERE job_id=? ORDER BY id DESC LIMIT 1", (jid,))
        if last and last.get("stat"):
            last["stat"] = json.loads(last["stat"])
        total = (self.db.one("SELECT COUNT(*) AS n FROM ga_rows WHERE job_id=?", (jid,)) or {"n": 0})["n"]
        streak = 0
        for r in self.db.q("SELECT state FROM ga_runs WHERE job_id=? ORDER BY id DESC LIMIT 10", (jid,)):          # 잇달아 안 된 횟수
            if r["state"] not in ("fail", "wall"):
                break
            streak += 1
        more = {"since": self.running.get(jid), "streak": streak}
        if job["kind"] == "auto":
            pr = self.auto.progress(job)
            return {"id": jid, "name": job["name"], "kind": "auto", "kind_name": f"자동수집 {pr['sector_name']}", "on": job["on"], "cfg": job["cfg"], "sched": job["sched"],
                    "sched_text": pr["every"], "next": self.next_at(job), "last": last, "total": total, "running": jid in self.running, "opens": ["네이버 플레이스", "블로그"] if pr["mode"] == "store" else ["블로그", "뉴스"],
                    "auto": pr, **more}
        if job["kind"] == "wc":
            c = job["cfg"]
            return {"id": jid, "name": job["name"], "kind": "wc", "kind_name": "웹수집기", "on": job["on"], "cfg": {"mode": c.get("mode"), "url": c.get("url")}, "sched": job["sched"],
                    "sched_text": c.get("sched_text") or "직접 실행", "next": c.get("next"), "last": last, "total": total, "running": False, "opens": ["웹수집기"],
                    "wc": {"gone": bool(c.get("gone")), "running": bool(c.get("running")), "busy": self.wc.st["busy"]}, **more}
        return {"id": jid, "name": job["name"], "kind": job["kind"], "kind_name": KINDS[job["kind"]][0], "on": job["on"], "cfg": job["cfg"], "sched": job["sched"],
                "sched_text": self._sched_text(job["sched"]), "next": self.next_at(job), "last": last, "total": total, "running": jid in self.running,
                "opens": list(dict.fromkeys(p.get("type") if p.get("as") in ("reviews", "news") and job["kind"] == "topic" else _host(p["url"]) for p in self.pages(job))), **more}

    def view(self):
        jobs = [self._brief_job(self._job(r["id"])) for r in self.db.q("SELECT id FROM ga_jobs ORDER BY id DESC")]
        names = {j["id"]: j for j in jobs}
        fresh = []
        for r in self.db.q("""SELECT r.id, r.job_id, r.data, r.first_ts FROM ga_rows r JOIN (SELECT job_id, MAX(id) AS rid FROM ga_runs WHERE state='ok' GROUP BY job_id) x
                              ON x.job_id=r.job_id AND r.first_run=x.rid ORDER BY r.id DESC LIMIT 60"""):
            d, j = json.loads(r["data"]), names.get(r["job_id"])
            if d.get("hide"):
                continue
            if not j or sum(1 for f in fresh if f["job"] == j["id"]) >= 4:
                continue
            fresh.append({"job": j["id"], "job_name": j["name"], "kind": j["kind"], "title": d.get("title") or d.get("c0") or next((str(v) for k, v in d.items() if k != "link" and v), ""),
                          "price": d.get("price"), "src": d.get("src") or "", "link": d.get("link") or "", "ts": r["first_ts"], "row": r["id"],
                          "read": bool(d.get("read")), "pic": next((im["f"] for im in d.get("imgs") or [] if im.get("f")), None)})
        st = self.ego.status() if self.ego.runner or self.ego._st else {"installed": None, "ready": None, "msg": "확인 중"}
        if st.get("ready") is None and not self.ego.runner:
            self.ego.job(lambda: self.ego.status())           # 첫 확인은 뒤에서(노드 프로세스가 떠 몇 초 걸린다)
        return {"jobs": jobs, "fresh": fresh[:14], "usage": self.usage(), "ego": {"installed": st.get("installed"), "ready": st.get("ready"), "msg": st.get("msg", "")},
                "kinds": [{"id": k, "name": v[0], "desc": v[1]} for k, v in KINDS.items() if k not in NO_NEW], "wc": self.wc.status(),
                "price_sites": [{"id": k, "name": v[0]} for k, v in PRICE_SITES.items()], "max_urls": MAX_URLS,
                "topic": {"from": [{"id": k, "name": v} for k, v in TOPIC_FROM.items()], "per": PER_RUN, "per_max": PER_MAX, "imgs": IMGS, "imgs_max": IMGS_MAX}}

    def rows(self, jid, q="", only_new=False, sort="", limit=600, full=False, store=None, tkey=None):
        job = self._job(jid)
        b = self._brief_job(job)
        last_ok = self.db.one("SELECT MAX(id) AS rid FROM ga_runs WHERE job_id=? AND state='ok'", (jid,))["rid"] or 0
        out, hidden = [], 0
        ql = _flat(q)
        topic = job["kind"] in ("topic", "auto")
        for r in self.db.q("SELECT id, data, first_run, last_run, first_ts, last_ts FROM ga_rows WHERE job_id=? ORDER BY first_run DESC, id", (jid,)):
            d = json.loads(r["data"])
            d["_id"] = r["id"]
            if d.get("hide"):
                hidden += 1
                continue
            if (store and d.get("sid") != store) or (tkey and d.get("tkey") != tkey):
                continue
            new = bool(last_ok) and r["first_run"] == last_ok
            if only_new and not new:
                continue
            if ql and ql not in _flat(" ".join(str(v) for v in d.values())):
                continue
            d.update(_new=new, _gone=job["kind"] != "wc" and bool(last_ok) and r["last_run"] < last_ok, _first=r["first_ts"][:10], _last=r["last_ts"][:10])
            if topic and not full:           # 목록에는 본문 앞부분과 사진 이름만
                body = d.pop("body", "") or ""
                d.update(_n=len(body), _lead=(body[:220].replace("\n", " ") if body else d.get("desc", "")), _pics=[im["f"] for im in d.pop("imgs", None) or [] if im.get("f")])
            out.append(d)
        cols = self.cols_of(job)
        key, desc = (sort[1:], True) if sort.startswith("-") else (sort, False)
        if key and key in {c[0] for c in cols} | {"_first"}:
            num = key == "price"
            out.sort(key=lambda d: ((d.get(key) or 0) if num else str(d.get(key) or "")), reverse=desc)
        runs = []
        for r in self.db.q("SELECT ts, state, n, new_n, stat, msg, auto, ms FROM ga_runs WHERE job_id=? ORDER BY id DESC LIMIT 30", (jid,)):
            r["stat"] = json.loads(r["stat"]) if r["stat"] else None
            runs.append(r)
        tot = None
        if topic and not full:
            tot = {"read": sum(1 for d in out if d.get("read")), "pics": sum(len(d["_pics"]) for d in out)}
        return {"job": b, "cols": cols, "rows": out[:limit], "shown": min(len(out), limit), "match": len(out), "runs": runs, "tot": tot, "hidden": hidden}

    def export(self, jid, q="", only_new=False, sort="", store=None, tkey=None):
        v = self.rows(jid, q, only_new, sort, limit=MAX_ROWS, full=True, store=store, tkey=tkey)
        cols, kind = v["cols"], v["job"]["kind"]
        kind = "topic" if kind == "auto" else kind
        cols = [c for c in cols if c[0] != "_files"]
        extra = ["이전 가격"] if kind == "price" else ["본문", "사진 수", "사진 주소"] if kind == "topic" else ["파일"] if kind == "wc" else []
        head = [c[1] for c in cols] + extra + ["링크", "처음 본 날", "마지막 확인"]
        body = []
        for d in v["rows"]:
            more = ([d.get("was") or ""] if kind == "price" else [d.get("body", ""), len(d.get("imgs") or []), "\n".join(im["src"] for im in d.get("imgs") or [])] if kind == "topic"
                    else ["\n".join(f["n"] for f in d.get("files") or []) + ("\n" if d.get("files") and d.get("imgs") else "") + "\n".join((im.get("p") or "").rsplit("/", 1)[-1] for im in d.get("imgs") or [])] if kind == "wc" else [])
            body.append([d.get(c[0], "") for c in cols] + more + [d.get("link", ""), d["_first"], d["_last"]])
        name = re.sub(r'[\\/:*?"<>|]+', " ", v["job"]["name"]).strip() or "수집"
        return xlsx(name, head, body), f"{name} {datetime.now():%Y%m%d}.xlsx"

    def brief(self):
        n = (self.db.one("SELECT COUNT(*) AS n FROM ga_jobs") or {"n": 0})["n"]
        if not n:
            return {"jobs": 0}
        today = datetime.now().strftime("%Y-%m-%d")
        r = self.db.one("SELECT COALESCE(SUM(new_n),0) AS new, COUNT(*) AS runs FROM ga_runs WHERE ts>=?", (today,))
        auto = (self.db.one("SELECT COUNT(*) AS n FROM ga_jobs WHERE on_=1 AND sched NOT LIKE '%\"off\"%'") or {"n": 0})["n"]
        return {"jobs": n, "auto": auto, "new": r["new"], "runs": r["runs"], "running": len(self.running)}
