"""수집(v6.31): 노트북의 Ego Lite 브라우저로 원하는 정보를 모아 표로 쌓는다.

- 사용자 요청(2026-12-08): "에고라이트 브라우저를 활용해서 원하는 정보를 자동으로 수집하는 프로그램". 갈래는 넷:
  page(주소·항목을 직접 지정), news(뉴스·이슈·정책 공지), reviews(가게 후기 글 목록), price(가격·중고 시세).
- 읽기만 한다: 주소를 열고(검색 주소 포함) 화면에 보이는 글자·링크를 읽는 것까지. 글쓰기·버튼 누르기·로그인·구매는 하지 않는다.
- 사람 확인 화면(자동입력 방지 등)이 뜨면 넘기려 하지 않고 그 수집을 멈춘 뒤 알려 준다.
- 한 수집은 주소 6개까지, 자동 실행은 하루 한 번(매일·매주)까지. 더 잦게 돌리는 길을 만들지 않는다.
- Ego Lite는 블로그와 같은 것(`rt.blog.ego`)을 쓴다 → 한 번에 한 작업(잠금)이 그대로 지켜진다.
- 모은 자료는 서버 DB(ga_*)에만 둔다. 엑셀은 꾸러미 없이 직접 만든다(xlsx는 zip + xml).
"""
import hashlib
import io
import json
import re
import statistics
import threading
import time
import zipfile
from datetime import datetime, timedelta
from urllib.parse import quote, urlparse
from xml.sax.saxutils import escape as _x

KINDS = {
    "page": ("직접 지정", "주소와 뽑을 항목을 내가 정해요"),
    "news": ("뉴스·공지", "검색어로 최신 기사, 주소로 공지 게시판"),
    "reviews": ("가게 후기", "가게 이름으로 블로그 후기 글 목록"),
    "price": ("가격·시세", "제품 이름으로 신품가·중고 시세"),
}
PRICE_SITES = {
    "bunjang": ("번개장터", "https://m.bunjang.co.kr/search/products?q={q}"),
    "joongna": ("중고나라", "https://web.joongna.com/search/{q}"),
    "danawa": ("다나와(신품)", "https://search.danawa.com/dsearch.php?query={q}"),
}
NEWS_URL = "https://search.naver.com/search.naver?where=news&sort=1&query={q}"       # sort=1: 최신순
BLOG_URL = "https://search.naver.com/search.naver?ssc=tab.blog.all&sm=tab_jum&query={q}"
MAX_URLS = 6
MAX_ROWS = 3000          # 수집 하나가 쌓아 두는 줄 수(넘으면 오래 안 보인 줄부터 지움)
RETRY_MIN = 15           # 자동 실행 때 Ego Lite가 꺼져 있으면 이 간격으로만 다시 본다
BLOCK_HOSTS = ("claude.ai", "anthropic.com", "claude.com")      # 대화창을 자동으로 조작하는 길은 만들지 않는다
DOW = "월화수목금토일"
BLOGS = ("blog.naver.com", "tistory.com", "brunch.co.kr", "velog.io", "post.naver.com")
COLS = {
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


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _toks(s):
    return [t for t in re.split(r"[\s,/·]+", str(s or "").lower()) if len(t) >= 2]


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
    def __init__(self, rt):
        self.rt = rt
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

    @property
    def ego(self):
        return self.rt.blog.ego

    # ---------- 수집 정의 ----------
    def _clean(self, d, old=None):
        d = dict(d or {})
        kind = (old or {}).get("kind") or d.get("kind")
        if kind not in KINDS:
            raise ValueError("수집 갈래를 골라 주세요")
        c = d.get("cfg") or {}
        cfg = {"query": str(c.get("query") or "").strip()[:60], "urls": _urls(c.get("urls")), "must": _words(c.get("must")), "skip": _words(c.get("skip"))}
        if kind == "page":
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

    def add(self, d):
        name, kind, cfg, sched = self._clean(d)
        if (self.db.one("SELECT COUNT(*) AS n FROM ga_jobs") or {"n": 0})["n"] >= 40:
            raise ValueError("수집은 40개까지 둘 수 있어요. 안 쓰는 것을 지워 주세요")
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
        for t in ("ga_rows", "ga_runs"):
            self.db.x(f"DELETE FROM {t} WHERE job_id=?", (jid,))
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
        q = quote(c.get("query") or "")
        out = []
        if k == "price":
            out = [{"url": PRICE_SITES[s][1].format(q=q), "src": PRICE_SITES[s][0], "opt": {"mode": "price", "max": 60}} for s in c.get("sites") or []]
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
        k, c = job["kind"], job["cfg"]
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
            elif k in ("news", "reviews"):
                src = h
                if k == "reviews" and h.endswith("blog.naver.com"):
                    m = re.search(r"blog\.naver\.com/([A-Za-z0-9_\-]+)", link)
                    src = m.group(1) if m else h
                it = {"title": it.get("title", ""), "src": src, "date": it.get("date", ""), "desc": it.get("desc", "")[:160 if k == "reviews" else 200], "link": link}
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
        with self._mu:
            if jid in self.running:
                raise ValueError("이미 모으는 중이에요")
            if not auto and not self.ego.ready():
                st = self.ego.status(fresh=True)
                if not st["ready"]:
                    raise ValueError(st["msg"] if st["installed"] else "노트북에 Ego Lite가 없어요. 블로그 › 채널 탭에서 설치 안내를 볼 수 있어요")
            self.running[jid] = _now()
        self.ego.job(lambda: self._do(job, auto))
        return self.view()

    def _do(self, job, auto):
        jid = job["id"]
        try:
            pages = self.pages(job)
            got = self.ego.harvest(pages, HARVEST_JS, name=f"gather {jid}")
            self._store(job, pages, got, auto)
        except Exception as e:
            self.db.x("INSERT INTO ga_runs(job_id,ts,auto,state,msg) VALUES(?,?,?,?,?)", (jid, _now(), int(auto), "fail", str(e)[:240]))
        finally:
            self.running.pop(jid, None)

    def _store(self, job, pages, got, auto):
        jid, now = job["id"], _now()
        rows, notes, walls, cols = [], [], 0, None
        for pg, res in zip(pages, got or []):
            label = pg.get("src") or _host(pg["url"])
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
                self.db.x("UPDATE ga_rows SET data=?, last_run=?, last_ts=? WHERE id=?", (json.dumps(it, ensure_ascii=False), rid, now, old["id"]))
            else:
                new_n += 1
                self.db.x("INSERT INTO ga_rows(job_id,key,data,first_run,last_run,first_ts,last_ts) VALUES(?,?,?,?,?,?,?)",
                          (jid, k, json.dumps(it, ensure_ascii=False), rid, rid, now, now))
        self.db.x("UPDATE ga_runs SET new_n=? WHERE id=?", (new_n, rid))
        if cols and job["kind"] == "page":
            self.db.x("UPDATE ga_jobs SET cols=? WHERE id=?", (json.dumps(cols, ensure_ascii=False), jid))
        over = (self.db.one("SELECT COUNT(*) AS n FROM ga_rows WHERE job_id=?", (jid,)) or {"n": 0})["n"] - MAX_ROWS
        if over > 0:
            self.db.x("DELETE FROM ga_rows WHERE id IN (SELECT id FROM ga_rows WHERE job_id=? ORDER BY last_run, id LIMIT ?)", (jid, over))
        self.db.x("DELETE FROM ga_runs WHERE job_id=? AND id NOT IN (SELECT id FROM ga_runs WHERE job_id=? ORDER BY id DESC LIMIT 120)", (jid, jid))
        return rid

    # ---------- 자동 실행(1분에 한 번 불린다) ----------
    def due(self, job, now=None):
        now = now or datetime.now()
        s = job["sched"]
        if not job["on"] or s["mode"] == "off" or job.get("last_auto") == now.strftime("%Y-%m-%d"):
            return False
        if s["mode"] == "weekly" and now.weekday() != s["dow"]:
            return False
        return now.strftime("%H:%M") >= s["time"]

    def tick(self, now=None):
        now = now or datetime.now()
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
            self.db.x("UPDATE ga_jobs SET last_auto=? WHERE id=?", (now.strftime("%Y-%m-%d"), jid))     # 먼저 적는다(실패해도 같은 날 다시 돌지 않게)
            try:
                self.run(jid, auto=True)
            except ValueError:
                return None
            return jid
        return None

    def next_at(self, job, now=None):
        now = now or datetime.now()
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
        return "수동" if s["mode"] == "off" else f"매일 {s['time']}" if s["mode"] == "daily" else f"매주 {DOW[s['dow']]} {s['time']}"

    def _brief_job(self, job):
        jid = job["id"]
        last = self.db.one("SELECT id, ts, state, n, new_n, msg, stat, auto FROM ga_runs WHERE job_id=? ORDER BY id DESC LIMIT 1", (jid,))
        if last and last.get("stat"):
            last["stat"] = json.loads(last["stat"])
        total = (self.db.one("SELECT COUNT(*) AS n FROM ga_rows WHERE job_id=?", (jid,)) or {"n": 0})["n"]
        return {"id": jid, "name": job["name"], "kind": job["kind"], "kind_name": KINDS[job["kind"]][0], "on": job["on"], "cfg": job["cfg"], "sched": job["sched"],
                "sched_text": self._sched_text(job["sched"]), "next": self.next_at(job), "last": last, "total": total, "running": jid in self.running,
                "opens": [_host(p["url"]) for p in self.pages(job)]}

    def view(self):
        jobs = [self._brief_job(self._job(r["id"])) for r in self.db.q("SELECT id FROM ga_jobs ORDER BY id DESC")]
        names = {j["id"]: j for j in jobs}
        fresh = []
        for r in self.db.q("""SELECT r.job_id, r.data, r.first_ts FROM ga_rows r JOIN (SELECT job_id, MAX(id) AS rid FROM ga_runs WHERE state='ok' GROUP BY job_id) x
                              ON x.job_id=r.job_id AND r.first_run=x.rid ORDER BY r.id DESC LIMIT 60"""):
            d, j = json.loads(r["data"]), names.get(r["job_id"])
            if not j or sum(1 for f in fresh if f["job"] == j["id"]) >= 4:
                continue
            fresh.append({"job": j["id"], "job_name": j["name"], "kind": j["kind"], "title": d.get("title") or d.get("c0") or next((str(v) for k, v in d.items() if k != "link" and v), ""),
                          "price": d.get("price"), "src": d.get("src") or "", "link": d.get("link") or "", "ts": r["first_ts"]})
        st = self.ego.status() if self.ego.runner or self.ego._st else {"installed": None, "ready": None, "msg": "확인 중"}
        if st.get("ready") is None and not self.ego.runner:
            self.ego.job(lambda: self.ego.status())           # 첫 확인은 뒤에서(노드 프로세스가 떠 몇 초 걸린다)
        return {"jobs": jobs, "fresh": fresh[:14], "ego": {"installed": st.get("installed"), "ready": st.get("ready"), "msg": st.get("msg", "")},
                "kinds": [{"id": k, "name": v[0], "desc": v[1]} for k, v in KINDS.items()],
                "price_sites": [{"id": k, "name": v[0]} for k, v in PRICE_SITES.items()], "max_urls": MAX_URLS}

    def rows(self, jid, q="", only_new=False, sort="", limit=600):
        job = self._job(jid)
        b = self._brief_job(job)
        last_ok = self.db.one("SELECT MAX(id) AS rid FROM ga_runs WHERE job_id=? AND state='ok'", (jid,))["rid"] or 0
        out = []
        ql = _flat(q)
        for r in self.db.q("SELECT data, first_run, last_run, first_ts, last_ts FROM ga_rows WHERE job_id=? ORDER BY first_run DESC, id", (jid,)):
            d = json.loads(r["data"])
            new = bool(last_ok) and r["first_run"] == last_ok
            if only_new and not new:
                continue
            if ql and ql not in _flat(" ".join(str(v) for v in d.values())):
                continue
            d.update(_new=new, _gone=bool(last_ok) and r["last_run"] < last_ok, _first=r["first_ts"][:10], _last=r["last_ts"][:10])
            out.append(d)
        cols = self.cols_of(job)
        key, desc = (sort[1:], True) if sort.startswith("-") else (sort, False)
        if key and key in {c[0] for c in cols} | {"_first"}:
            num = key == "price"
            out.sort(key=lambda d: ((d.get(key) or 0) if num else str(d.get(key) or "")), reverse=desc)
        runs = []
        for r in self.db.q("SELECT ts, state, n, new_n, stat, msg, auto FROM ga_runs WHERE job_id=? ORDER BY id DESC LIMIT 30", (jid,)):
            r["stat"] = json.loads(r["stat"]) if r["stat"] else None
            runs.append(r)
        return {"job": b, "cols": cols, "rows": out[:limit], "shown": min(len(out), limit), "match": len(out), "runs": runs}

    def export(self, jid, q="", only_new=False, sort=""):
        v = self.rows(jid, q, only_new, sort, limit=MAX_ROWS)
        cols = v["cols"]
        head = [c[1] for c in cols] + (["이전 가격"] if v["job"]["kind"] == "price" else []) + ["링크", "처음 본 날", "마지막 확인"]
        body = []
        for d in v["rows"]:
            body.append([d.get(c[0], "") for c in cols] + ([d.get("was") or ""] if v["job"]["kind"] == "price" else []) + [d.get("link", ""), d["_first"], d["_last"]])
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
