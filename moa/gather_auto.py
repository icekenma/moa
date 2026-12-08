"""자동수집(v6.33): 분야 → (지역) → 갈래 → 세부를 고르면, 그 세부들을 돌아가며 주기적으로 모아 서버에 쌓는다.

- 사용자 요청(2026-12-08): "특정 카테고리를 선택하면 하위 카테고리를 대상으로 자동으로 주기적으로 수집해 서버에 쌓기. 맛집이면 지역도 고르고,
  한식 → 불고기를 고르면 그 지역 불고기집 관련 글과 사진을 저장. 매장당 검색 건수도 처음에 설정". 분류표는 `gather_cats.py`.
- 자동수집 하나는 ga_jobs의 kind "auto" 한 줄이다. 글·사진은 주제 수집과 같은 곳(ga_rows, data/gather/img)에 쌓여 결과 화면·엑셀을 그대로 쓴다.
- 대상(target) = 지역 × 세부. 가게를 찾는 분야(store)는 대상마다 네이버 플레이스 목록에서 가게를 찾고(ga_stores), 가게마다 블로그 글을 찾아
  새 글을 `per`편까지 올린 뒤 본문·사진을 읽는다. 주제 분야(topic)는 대상이 곧 검색어다(가게 단계 없음, ga_stores에 kind 'topic' 한 줄).
- 한 바퀴(cycle)의 몫과 하루 몫은 코드로 묶는다. 한 바퀴: 목록·검색 화면 `LISTS`개 + 글 `READS`편. 하루(자동수집 전체): 글 `DAY_READS`편·화면 `DAY_LISTS`개.
  사용자 결정(2026-12-08): "우선 속도를 올리고, 로그를 남겨 사람 확인 화면으로 어느 시점에 정지되는지 확인할 수 있게. 하루 100편 기준"
  → 하루 100편·한 바퀴 25편으로 올리고, 멈춘 시점을 `ga_walls`에 적어 화면(자동수집 › 속도·멈춤 기록)에서 본다. 더 올리려면 다시 사용자 확인.
- 사람 확인 화면이 뜨면 그 바퀴를 멈추고 `HOLD_H`시간 쉰다. 넘기는 길을 만들지 않는다. 읽기만 한다.
"""
import json
import os
import re
from datetime import datetime, timedelta
from urllib.parse import quote

from . import gather_cats as CATS

LISTS, READS = 12, 25            # 한 바퀴에 여는 목록·검색 화면 수, 글 수(2026-12-08 사용자 결정으로 6·12 → 12·25)
DAY_LISTS, DAY_READS = 50, 100   # 자동수집 전체의 하루 몫(같은 날 30·60 → 50·100, "하루에 100편 기준")
READ_CHUNK = 10                  # 글은 이만큼씩 나눠 연다(중간에 사람 확인 화면이 뜨면 거기서 멈추고, 그때까지 읽은 것은 남는다)
EVERY = {24: "하루 1번", 12: "하루 2번", 6: "하루 4번", 3: "3시간마다"}
EVERY_DEFAULT = 6                # 새 자동수집의 기본 주기: 하루 4번 × 25편 = 하루 몫 100편
PER = (1, 10, 3)                 # 가게(주제)마다 한 번에 올리는 새 글: 최소·최대·기본
STORES = (3, 20, 8)              # 대상(지역 × 세부)마다 찾는 가게 수
IMGS = (0, 12, 6)                # 글마다 보관하는 사진 수
MAX_TARGETS = 60                 # 자동수집 하나의 대상 수
MAX_PLANS = 8
AUTO_ROWS = 1500                 # 자동수집 하나가 쌓아 두는 글 수(넘으면 오래된 글과 사진부터 지움)
REDISC_D = 14                    # 가게 목록을 다시 찾는 간격(일)
RESEARCH_D = {"store": 10, "topic": 1}      # 같은 가게·주제의 글을 다시 찾는 간격(일)
HOLD_H = 12                      # 사람 확인 화면이 뜬 뒤 쉬는 시간
PLACE_URL = {"restaurant": "https://pcmap.place.naver.com/restaurant/list?query={q}", "place": "https://pcmap.place.naver.com/place/list?query={q}"}

# 네이버 플레이스 목록 화면에서 가게 이름·분류·주소를 읽는다(읽기만). 화면이 품은 자료(__APOLLO_STATE__) → 없으면 보이는 목록.
STORES_JS = r"""(o) => {
  const res = { stores: [], how: '' };
  const text = document.body ? (document.body.innerText || '') : '';
  res.wall = /자동입력 방지|자동 입력 방지|로봇이 아닙니다|비정상적인 (접근|트래픽)|보안문자|captcha|unusual traffic|are you a robot/i.test(text.slice(0, 3000));
  const clean = (s) => String(s == null ? '' : s).replace(/<[^>]+>/g, '').replace(/\s+/g, ' ').trim();
  const seen = new Set();
  const push = (id, v) => { const name = clean(v.name); if (!name || name.length > 40 || seen.has(name)) return; seen.add(name);
    res.stores.push({ id: String(id || ''), name, cat: clean(Array.isArray(v.category) ? v.category.join(',') : v.category).slice(0, 40),
      addr: clean(v.roadAddress || v.commonAddress || v.address || v.fullAddress).slice(0, 80), visit: Number(String(v.visitorReviewCount || '').replace(/,/g, '')) || 0,
      blog: Number(String(v.blogCafeReviewCount || '').replace(/,/g, '')) || 0 }); };
  let st = null;
  try { st = window.__APOLLO_STATE__ || null; } catch (e) {}
  if (!st) { for (const s of document.scripts) { const t = s.textContent || ''; const i = t.indexOf('__APOLLO_STATE__'); if (i < 0) continue;
      const a = t.indexOf('{', i); if (a < 0) continue; let d = 0, q = false, esc = false, b = -1;
      for (let k = a; k < t.length; k++) { const c = t[k]; if (q) { if (esc) esc = false; else if (c === '\\') esc = true; else if (c === '"') q = false; continue; }
        if (c === '"') q = true; else if (c === '{') d++; else if (c === '}') { d--; if (!d) { b = k; break; } } }
      if (b > a) { try { st = JSON.parse(t.slice(a, b + 1)); } catch (e) {} } if (st) break; } }
  if (st && typeof st === 'object') {
    const order = [];                // 목록 차례: 첫 질의(ROOT_QUERY)에 적힌 차례를 먼저 따른다
    const walk = (x, d) => { if (!x || d > 7) return; if (Array.isArray(x)) { for (const y of x) walk(y, d + 1); return; }
      if (typeof x === 'object') { if (typeof x.__ref === 'string') order.push(x.__ref); else for (const y of Object.values(x)) walk(y, d + 1); } };
    walk(st.ROOT_QUERY, 0);
    for (const k of new Set([...order, ...Object.keys(st)])) { const v = st[k];
      if (!v || typeof v !== 'object' || typeof v.name !== 'string') continue;
      if (!/(Summary|ListItem|Place|Restaurant|Business|Hairshop|Hospital|Accommodation|Attraction)/i.test(k) || /Ad(Summary|ListItem|Item|Place|Business)|Panorama|Category|Menu|Theme|Filter|Keyword|Review|Image/i.test(k)) continue;
      const id = String(v.id || k.split(':').pop() || ''); if (!/^\d{5,}$/.test(id)) continue;
      push(id, v); }
    if (res.stores.length) res.how = 'state';
  }
  if (!res.stores.length) {          // 보이는 목록에서: 같은 묶음(ul) 안에 되풀이되는 칸, 첫 줄이 이름
    const NOT = /^(광고|예약|톡톡|쿠폰|네이버페이|새로오픈|영업|리뷰|별점|저장|상세주소|이미지수|방문자|블로그|TV|N예약|주문)/;
    const groups = new Map();
    for (const li of document.querySelectorAll('li')) { if (li.querySelector('li')) continue;
      const lines = (li.innerText || '').split(/\n+/).map((x) => x.replace(/\s+/g, ' ').trim()).filter(Boolean);
      if (lines.length < 2 || lines.length > 40) continue;
      const a = li.querySelector('a[href]'); const m = a && (a.getAttribute('href') || '').match(/\/(\d{6,})/);
      const one = (e) => (e.textContent || '').replace(/\s+/g, ' ').trim();
      const lead = a && [...a.querySelectorAll('*')].find((e) => !e.children.length && one(e).length >= 2 && one(e).length <= 40 && !NOT.test(one(e)));      // 링크 안 첫 낱말 칸이 이름
      const name = lead ? one(lead) : lines.find((x) => x.length >= 2 && x.length <= 40 && !NOT.test(x)); if (!name) continue;
      const ADDR = /(시|군|구|읍|면|동|로|길)\s/;
      const rest = lines.map((x) => (x.startsWith(name) ? x.slice(name.length).trim() : x)).filter((x) => x && x !== name);
      const p = li.parentElement; if (!groups.has(p)) groups.set(p, []);
      groups.get(p).push({ id: m ? m[1] : '', name, category: rest.find((x) => x.length <= 16 && !/\d{2,}/.test(x) && !NOT.test(x) && !ADDR.test(x + ' ')) || '', address: rest.find((x) => ADDR.test(x + ' ') && x.length <= 60) || '' }); }
    let best = []; for (const arr of groups.values()) if (arr.length > best.length) best = arr;
    if (best.length >= 3) { for (const v of best) push(v.id, v); res.how = 'list'; }
  }
  res.stores = res.stores.slice(0, o.max || 20);
  return res;
}"""


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _flat(s):
    return re.sub(r"\s+", "", str(s or "").lower())


def _int(v, lim):
    lo, hi, dv = lim
    try:
        return min(hi, max(lo, int(v if v not in (None, "") else dv)))
    except (TypeError, ValueError):
        raise ValueError("숫자로 넣어 주세요")


def match_store(it, name, hits):
    """검색에 걸린 글이 그 가게 글인지: 가게 이름이 제목·앞부분에 있고, 지점이 여럿일 수 있는 짧은 이름은 지역 낱말도 있어야 한다."""
    blob = _flat(str(it.get("title", "")) + str(it.get("desc", "")))
    toks = [_flat(t) for t in re.split(r"\s+", name) if len(t) >= 2] or [_flat(name)]
    if not toks[0] or toks[0] not in blob:
        return False
    near = any(_flat(h) in blob for h in hits or [])
    if len(toks) >= 2:
        return near or any(t in blob for t in toks[1:])
    return near or len(toks[0]) >= 5


class Auto:
    def __init__(self, g):
        self.g = g
        self._cc = {}
        self.db = db = g.db
        # 사람 확인 화면이 뜬 시점 기록: 그날 몇 편·몇 화면째였는지, 그 바퀴에서 몇 번째 요청이었는지(어느 속도까지 괜찮은지 보려는 것)
        db.x("""CREATE TABLE IF NOT EXISTS ga_walls(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, job_id INTEGER NOT NULL, run_id INTEGER, stage TEXT NOT NULL,
                host TEXT NOT NULL DEFAULT '', url TEXT NOT NULL DEFAULT '', day_reads INTEGER NOT NULL DEFAULT 0, day_lists INTEGER NOT NULL DEFAULT 0,
                cyc_reads INTEGER NOT NULL DEFAULT 0, cyc_lists INTEGER NOT NULL DEFAULT 0, held INTEGER NOT NULL DEFAULT 1)""")
        db.x("""CREATE TABLE IF NOT EXISTS ga_targets(job_id INTEGER NOT NULL, tkey TEXT NOT NULL, disc_ts TEXT, disc_n INTEGER NOT NULL DEFAULT 0,
                tries INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '', PRIMARY KEY(job_id, tkey))""")
        db.x("""CREATE TABLE IF NOT EXISTS ga_stores(id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER NOT NULL, tkey TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'store',
                pid TEXT NOT NULL DEFAULT '', name TEXT NOT NULL, cat TEXT NOT NULL DEFAULT '', addr TEXT NOT NULL DEFAULT '', rank INTEGER NOT NULL DEFAULT 0,
                visit INTEGER NOT NULL DEFAULT 0, blogn INTEGER NOT NULL DEFAULT 0, found_ts TEXT NOT NULL, searched_ts TEXT, UNIQUE(job_id, tkey, name))""")

    # ---------- 설정 ----------
    def clean(self, d, old=None):
        c = (d or {}).get("cfg") or {}
        oc = (old or {}).get("cfg") or {}
        sec = CATS.sector(oc.get("sector") or c.get("sector"))
        if not sec:
            raise ValueError("분야를 골라 주세요")
        picks = []
        for p in c.get("picks") or []:
            lf = CATS.leaf(sec, p)
            if lf and lf["key"] not in picks:
                picks.append(lf["key"])
        if not picks:
            raise ValueError("세부 분류를 하나 이상 골라 주세요")
        regions = []
        if sec["region"]:
            for r in c.get("regions") or []:
                rg = CATS.region(r)
                if not rg:
                    raise ValueError("지역을 다시 골라 주세요")
                if rg["key"] not in [x["key"] for x in regions]:
                    regions.append(rg)
            if not regions:
                raise ValueError("지역을 하나 이상 골라 주세요")
        n = len(picks) * max(1, len(regions))
        if n > MAX_TARGETS:
            raise ValueError(f"지역 × 세부가 {n}개예요. 자동수집 하나에 {MAX_TARGETS}개까지라 나눠서 만들어 주세요")
        try:
            every = int(c.get("every") or EVERY_DEFAULT)
        except (TypeError, ValueError):
            every = EVERY_DEFAULT
        if every not in EVERY:
            raise ValueError("주기를 골라 주세요")
        skip = c.get("skip")
        skip = [w.strip() for w in (re.split(r"[,\n]+", skip) if isinstance(skip, str) else skip or []) if str(w).strip()][:12]
        cfg = {"sector": sec["id"], "picks": picks, "regions": [{"sido": r["sido"], "sub": r["sub"]} for r in regions],
               "per": _int(c.get("per"), PER), "stores": _int(c.get("stores"), STORES), "imgs": _int(c.get("imgs"), IMGS), "every": every, "skip": skip}
        name = str((d or {}).get("name") or "").strip()[:40]
        if not name:
            first = CATS.leaf(sec, picks[0])["name"]
            where = (regions[0]["label"] + (f" 외 {len(regions) - 1}곳" if len(regions) > 1 else "") + " ") if regions else ""
            name = f"{where}{first}" + (f" 외 {len(picks) - 1}개" if len(picks) > 1 else "")
        return name, "auto", cfg, {"mode": "auto", "time": "00:00", "dow": 0}

    def targets(self, job):
        c = job["cfg"]
        sec = CATS.sector(c["sector"])
        regs = [CATS.region(r) for r in c.get("regions") or []] if sec["region"] else [None]
        out = []
        for rg in regs:
            if sec["region"] and not rg:
                continue
            for p in c["picks"]:
                lf = CATS.leaf(sec, p)
                if not lf:
                    continue
                q = lf["q"]
                out.append({"key": f"{rg['key'] if rg else '-'}|{lf['key']}", "label": f"{rg['label']} {lf['name']}" if rg else lf["name"], "group": lf["group"], "leaf": lf["name"],
                            "region": rg["label"] if rg else "", "hits": rg["hits"] if rg else [], "short": rg["short"] if rg else "",
                            "place_q": f"{rg['term']} {q}" if rg else q,
                            "topic_q": (f"{rg['short']} {q}" if rg else q) + (f" {sec['tail']}" if sec["mode"] == "store" and sec.get("tail") else "")})
        return out

    # ---------- 몫 ----------
    def used_today(self, now=None):
        day = (now or datetime.now()).strftime("%Y-%m-%d")
        lists = reads = 0
        for r in self.db.q("SELECT r.stat FROM ga_runs r JOIN ga_jobs j ON j.id=r.job_id WHERE j.kind='auto' AND r.ts>=? AND r.stat IS NOT NULL", (day,)):
            st = json.loads(r["stat"])
            lists += int(st.get("lists") or 0)
            reads += int(st.get("opened") or 0)
        return {"lists": lists, "reads": reads}

    def left_today(self, now=None):
        u = self.used_today(now)
        return max(0, DAY_LISTS - u["lists"]), max(0, DAY_READS - u["reads"])

    def state(self, job):
        return job.get("cols") if isinstance(job.get("cols"), dict) else {}

    def _set_state(self, jid, st):
        self.db.x("UPDATE ga_jobs SET cols=? WHERE id=?", (json.dumps(st, ensure_ascii=False), jid))

    def hold(self, job, now=None):
        h = self.state(job).get("hold")
        return h if h and h > (now or datetime.now()).isoformat(timespec="seconds") else None

    # ---------- 할 일 고르기 ----------
    def _sync(self, job, tg):
        jid, sec = job["id"], CATS.sector(job["cfg"]["sector"])
        have = {r["tkey"] for r in self.db.q("SELECT tkey FROM ga_targets WHERE job_id=?", (jid,))}
        for t in tg:
            if t["key"] not in have:
                self.db.x("INSERT INTO ga_targets(job_id,tkey) VALUES(?,?)", (jid, t["key"]))
            if sec["mode"] == "topic":
                self._topic_row(jid, t)

    def _topic_row(self, jid, t):
        if not self.db.one("SELECT 1 AS x FROM ga_stores WHERE job_id=? AND tkey=? AND kind='topic'", (jid, t["key"])):
            self.db.x("INSERT OR IGNORE INTO ga_stores(job_id,tkey,kind,name,found_ts) VALUES(?,?,'topic',?,?)", (jid, t["key"], t["label"], _now()))
            self.db.x("UPDATE ga_targets SET disc_ts=COALESCE(disc_ts, ?) WHERE job_id=? AND tkey=?", (_now(), jid, t["key"]))

    def _to_discover(self, job, tg, now):
        if CATS.sector(job["cfg"]["sector"])["mode"] != "store":
            return []
        st = {r["tkey"]: r for r in self.db.q("SELECT * FROM ga_targets WHERE job_id=?", (job["id"],))}
        old = (now - timedelta(days=REDISC_D)).isoformat(timespec="seconds")
        new = [t for t in tg if not (st.get(t["key"]) or {}).get("disc_ts")]
        stale = sorted((t for t in tg if (st.get(t["key"]) or {}).get("disc_ts") and st[t["key"]]["disc_ts"] < old), key=lambda t: st[t["key"]]["disc_ts"])
        return new + stale

    def _to_search(self, job, tg, now):
        keys = {t["key"] for t in tg}
        out = []
        for s in self.db.q("SELECT * FROM ga_stores WHERE job_id=? ORDER BY (searched_ts IS NOT NULL), searched_ts, rank, id", (job["id"],)):
            if s["tkey"] not in keys:
                continue
            if s["searched_ts"] and s["searched_ts"] > (now - timedelta(days=RESEARCH_D[s["kind"]])).isoformat(timespec="seconds"):
                continue
            out.append(s)
        return out

    def _unread(self, jid):
        """아직 본문을 안 읽은 글 수(두 번 실패한 글은 뺀다). 1분마다 불리니 글 내용을 풀지 않고 센다."""
        return (self.db.one("SELECT COUNT(*) AS n FROM ga_rows WHERE job_id=? AND data NOT LIKE '%\"read\": \"%' AND data NOT LIKE '%\"tries\": 2%' AND data NOT LIKE '%\"hide\": 1%'", (jid,)) or {"n": 0})["n"]

    def has_work(self, job, now=None):
        now = now or datetime.now()
        tg = self.targets(job)
        self._sync(job, tg)
        return bool(self._to_discover(job, tg, now) or self._to_search(job, tg, now) or self._unread(job["id"]))

    def due(self, job, now=None):
        now = now or datetime.now()
        if not job["on"] or self.hold(job, now):
            return False
        last = job.get("last_auto") or ""
        if len(last) > 10 and last > (now - timedelta(hours=int(job["cfg"].get("every") or EVERY_DEFAULT))).isoformat(timespec="seconds"):
            return False
        ll, lr = self.left_today(now)
        return ll > 0 and lr > 0 and self.has_work(job, now)

    def next_at(self, job, now=None):
        now = now or datetime.now()
        if not job["on"]:
            return None
        t = now
        last = job.get("last_auto") or ""
        if len(last) > 10:
            t = max(t, datetime.fromisoformat(last) + timedelta(hours=int(job["cfg"].get("every") or EVERY_DEFAULT)))
        h = self.hold(job, now)
        if h:
            t = max(t, datetime.fromisoformat(h))
        if min(self.left_today(now)) <= 0:
            t = max(t, (now + timedelta(days=1)).replace(hour=0, minute=5, second=0, microsecond=0))
        return t.isoformat(timespec="minutes")

    def check(self, job):
        """직접 누른 '지금 한 바퀴': 하루 몫이 남았는지만 본다(주기는 건너뛴다)."""
        ll, lr = self.left_today()
        if ll <= 0 or lr <= 0:
            raise ValueError(f"오늘 자동수집 몫(글 {DAY_READS}편)을 다 썼어요. 내일 이어서 모아요")
        if not self.has_work(job):
            raise ValueError("지금은 새로 모을 것이 없어요. 가게 글은 열흘마다, 주제 글은 하루마다 다시 찾아요")

    # ---------- 한 바퀴 ----------
    def cycle(self, job, auto):
        from . import gather as GM
        g, jid, c, now = self.g, job["id"], job["cfg"], datetime.now()
        sec = CATS.sector(c["sector"])
        day_l, day_r = self.left_today(now)
        lists_left, reads_left = min(LISTS, day_l), min(READS, day_r)
        used0 = self.used_today(now)               # 이 바퀴 전까지 오늘 쓴 몫(멈춘 시점을 적을 때 쓴다)
        tg = self.targets(job)
        tmap = {t["key"]: t for t in tg}
        self._sync(job, tg)
        self.db.x("UPDATE ga_jobs SET last_auto=? WHERE id=?", (now.isoformat(timespec="seconds"), jid))      # 직접 돌린 바퀴도 주기를 새로 잰다
        rid = self.db.x("INSERT INTO ga_runs(job_id,ts,auto,state) VALUES(?,?,?,'ok')", (jid, _now(), int(auto)))
        stat = {"lists": 0, "stores": 0, "posts": 0, "opened": 0, "read": 0, "pics": 0}
        notes, wall = [], False

        def hit(stage, url, lists_before, reads_before, held=True):
            """사람 확인 화면이 뜬 시점을 적는다: 이번 바퀴에서 그 요청 앞에 연 화면·글 수, 오늘 전체로는 몇 번째였는지."""
            self.db.x("INSERT INTO ga_walls(ts,job_id,run_id,stage,host,url,day_reads,day_lists,cyc_reads,cyc_lists,held) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                      (_now(), jid, rid, stage, GM._host(url), str(url)[:300], used0["reads"] + reads_before, used0["lists"] + lists_before, reads_before, lists_before, int(held)))
        try:
            # 1) 가게 찾기: 아직 가게를 모르는 대상부터. 이번 바퀴의 화면 몫이 글 찾기로 다 차지 않으면 그만큼 대상을 더 찾는다
            #    (v6.34: 한 바퀴에 한 대상씩만 찾아, 대상이 많으면 화면 몫이 남는데도 대상 수만큼 바퀴가 걸렸다)
            disc = self._to_discover(job, tg, now)
            n, avail, pend = 0, lists_left, len(self._to_search(job, tg, now))
            while n < len(disc) and avail > 0 and pend < avail:
                n, avail, pend = n + 1, avail - 1, pend + c["stores"]
            if n:
                take = disc[:n]
                pages = [{"url": PLACE_URL[sec.get("place") or "place"].format(q=quote(t["place_q"])), "opt": {"max": c["stores"]}} for t in take]
                got = g.ego.harvest(pages, STORES_JS, name=f"gather auto stores {jid}")
                base = stat["lists"]
                stat["lists"] += len(pages)
                lists_left -= len(pages)
                for i, (t, res) in enumerate(zip(take, got or [])):
                    r = self._save_stores(jid, t, res or {}, c["stores"])
                    if r is None:
                        if not wall:
                            hit(f"{sec['unit']} 찾기", pages[i]["url"], base + i, 0)
                        wall = True
                    else:
                        stat["stores"] += r["new"]
                        if not r["found"]:
                            notes.append(f"{t['label']}: {sec['unit']}을 못 찾아 글만 모음" if self.db.one("SELECT 1 AS x FROM ga_stores WHERE job_id=? AND tkey=? AND kind='topic'", (jid, t["key"])) else f"{t['label']}: {sec['unit']} 못 찾음")
            # 2) 가게(주제)마다 글 찾기
            if not wall and lists_left > 0:
                todo, pages = [], []
                for s in self._to_search(job, tg, now):
                    t = tmap[s["tkey"]]
                    srcs = (sec.get("from") or ["blog"]) if s["kind"] == "topic" else ["blog"]
                    if len(pages) + len(srcs) > lists_left:
                        break
                    q = t["topic_q"] if s["kind"] == "topic" else f"{t['short']} {s['name']}"
                    for src in srcs:
                        pages.append({"url": (GM.NEWS_URL if src == "news" else GM.BLOG_URL).format(q=quote(q)), "as": "news" if src == "news" else "reviews",
                                      "type": "뉴스" if src == "news" else "블로그", "opt": {"mode": "list", "max": 40}, "_s": s, "_q": q})
                    todo.append(s)
                if pages:
                    got = g.ego.harvest(pages, GM.HARVEST_JS, name=f"gather auto posts {jid}")
                    base = stat["lists"]
                    stat["lists"] += len(pages)
                    added = {}
                    for i, (pg, res) in enumerate(zip(pages, got or [])):
                        s, t = pg["_s"], tmap[pg["_s"]["tkey"]]
                        if res.get("wall") and not res.get("items"):
                            if not wall:
                                hit("글 찾기", pg["url"], base + i, 0)
                            wall = True
                            continue
                        if not res.get("ok"):
                            continue
                        like = {"id": jid, "kind": "topic", "cfg": {"query": pg["_q"] if s["kind"] == "topic" else "", "must": [], "skip": c.get("skip") or [], "urls": []}}
                        for it in g.refine(like, pg, res.get("items")):
                            if added.get(s["id"], 0) >= c["per"]:
                                break
                            if s["kind"] == "store" and not match_store(it, s["name"], t["hits"]):
                                continue
                            it.update(sid=s["id"], store=s["name"] if s["kind"] == "store" else "", tkey=t["key"], target=t["label"])
                            key = g._key(it)
                            if self.db.one("SELECT 1 AS x FROM ga_rows WHERE job_id=? AND key=?", (jid, key)):
                                continue
                            ts = _now()
                            self.db.x("INSERT INTO ga_rows(job_id,key,data,first_run,last_run,first_ts,last_ts) VALUES(?,?,?,?,?,?,?)", (jid, key, json.dumps(it, ensure_ascii=False), rid, rid, ts, ts))
                            added[s["id"]] = added.get(s["id"], 0) + 1
                    if not wall:
                        for s in todo:
                            self.db.x("UPDATE ga_stores SET searched_ts=? WHERE id=?", (_now(), s["id"]))
                    stat["posts"] = sum(added.values())
            # 3) 새 글 읽기(본문·사진): 먼저 찾은 글부터
            #    READ_CHUNK편씩 나눠 연다. 네이버의 사람 확인 화면이 뜨면 거기서 멈춘다(남은 글은 다음 바퀴에)
            while not wall and reads_left - stat["opened"] > 0:
                r = g._read_new(job, rid, limit=min(READ_CHUNK, reads_left - stat["opened"]), oldest=True, write=False)
                if not r["opened"]:
                    break
                for i, url in r["wall_list"]:
                    naver = GM._host(url).endswith("naver.com")
                    if naver and not wall:
                        hit("본문 읽기", url, stat["lists"], stat["opened"] + i)
                        wall = True
                    elif not naver:
                        hit("본문 읽기", url, stat["lists"], stat["opened"] + i, held=False)      # 그 사이트 자체의 확인 화면: 적기만 하고 쉬지는 않는다
                stat["opened"] += r["opened"]
                stat["read"] += r["done"]
                stat["pics"] += r["pics"]
                if r.get("err"):
                    notes.append(r["err"])
                    break
        except Exception as e:
            notes.append(str(e)[:160])
            self.db.x("UPDATE ga_runs SET state='fail' WHERE id=?", (rid,))
        st = dict(self.state(job))
        if wall:
            st.update(hold=(now + timedelta(hours=HOLD_H)).isoformat(timespec="seconds"), why="네이버가 사람 확인 화면을 띄워 쉬는 중")
            notes.insert(0, f"사람 확인 화면이 떠서 {HOLD_H}시간 쉼")
            self.db.x("UPDATE ga_runs SET state='wall' WHERE id=? AND state='ok'", (rid,))
        else:
            st.pop("hold", None)
            st.pop("why", None)
        self._set_state(jid, st)
        head = " · ".join(x for x in (f"{sec['unit']} {stat['stores']}곳 찾음" if stat["stores"] else "", f"새 글 {stat['posts']}편" if stat["posts"] else "",
                                      f"본문 {stat['read']}편·사진 {stat['pics']}장 보관" if stat["read"] else "") if x) or "새로 모은 것 없음"
        self.db.x("UPDATE ga_runs SET n=?, new_n=?, stat=?, msg=? WHERE id=?", (stat["posts"], stat["posts"], json.dumps(stat), " · ".join([head] + notes)[:240], rid))
        over = (self.db.one("SELECT COUNT(*) AS n FROM ga_rows WHERE job_id=?", (jid,)) or {"n": 0})["n"] - AUTO_ROWS
        if over > 0:
            for old in self.db.q("SELECT id, data FROM ga_rows WHERE job_id=? ORDER BY first_run, id LIMIT ?", (jid, over)):
                g._drop_files(jid, json.loads(old["data"]))
                self.db.x("DELETE FROM ga_rows WHERE id=?", (old["id"],))
        self.db.x("DELETE FROM ga_runs WHERE job_id=? AND id NOT IN (SELECT id FROM ga_runs WHERE job_id=? ORDER BY id DESC LIMIT 120)", (jid, jid))
        return rid

    def _save_stores(self, jid, t, res, limit):
        """찾은 가게를 적는다. 돌려주는 값: {found, new}(found 0이면 못 찾음), 사람 확인 화면이면 None."""
        stores = [s for s in (res.get("stores") or []) if isinstance(s, dict) and str(s.get("name") or "").strip()] if res.get("ok") else []
        if res.get("wall") and not stores:
            return None
        now = _now()
        tr = self.db.one("SELECT tries FROM ga_targets WHERE job_id=? AND tkey=?", (jid, t["key"])) or {"tries": 0}
        if not stores:
            tries = tr["tries"] + 1
            # 두 번 못 찾으면 그 대상은 '지역 + 세부' 글만 모은다(가게 단계 없이). 다음 다시 찾기 때 가게가 나오면 그때부터 가게별로
            if tries >= 2:
                self._topic_row(jid, t)
                self.db.x("UPDATE ga_targets SET disc_ts=?, disc_n=0, tries=?, note=? WHERE job_id=? AND tkey=?", (now, tries, "목록을 읽지 못해 글만 모음", jid, t["key"]))
            else:
                self.db.x("UPDATE ga_targets SET tries=?, note=? WHERE job_id=? AND tkey=?", (tries, str(res.get("err") or "목록에서 못 찾음")[:80], jid, t["key"]))
            return {"found": 0, "new": 0}
        n = 0
        for i, s in enumerate(stores[:limit]):
            name = re.sub(r"\s+", " ", str(s["name"])).strip()[:40]
            old = self.db.one("SELECT id FROM ga_stores WHERE job_id=? AND tkey=? AND name=?", (jid, t["key"], name))
            vals = (str(s.get("id") or "")[:20], str(s.get("cat") or "")[:40], str(s.get("addr") or "")[:80], i + 1, int(s.get("visit") or 0), int(s.get("blog") or 0))
            if old:
                self.db.x("UPDATE ga_stores SET pid=?, cat=?, addr=?, rank=?, visit=?, blogn=? WHERE id=?", vals + (old["id"],))
            else:
                self.db.x("INSERT INTO ga_stores(job_id,tkey,kind,pid,cat,addr,rank,visit,blogn,name,found_ts) VALUES(?,?,'store',?,?,?,?,?,?,?,?)", (jid, t["key"]) + vals + (name, now))
                n += 1
        self.db.x("UPDATE ga_targets SET disc_ts=?, disc_n=?, tries=0, note='' WHERE job_id=? AND tkey=?", (now, len(stores[:limit]), jid, t["key"]))
        return {"found": len(stores[:limit]), "new": n}

    # ---------- 보기 ----------
    def _counts(self, jid):
        """가게(주제)별·전체 글·본문·사진 수. 화면이 자주 부르니, 글이 바뀌지 않았으면(줄 수·마지막 번호·전체 크기가 같으면) 앞서 센 값을 쓴다."""
        k = self.db.one("SELECT COUNT(*) AS n, COALESCE(MAX(id),0) AS m, COALESCE(SUM(LENGTH(CAST(data AS BLOB))),0) AS b FROM ga_rows WHERE job_id=?", (jid,))
        key = (k["n"], k["m"], k["b"])
        hit = self._cc.get(jid)
        if hit and hit[0] == key:
            return hit[1], hit[2]
        by, tot = {}, {"posts": 0, "read": 0, "pics": 0}
        for r in self.db.q("SELECT data FROM ga_rows WHERE job_id=? ORDER BY id DESC", (jid,)):
            d = json.loads(r["data"])
            b = by.setdefault(d.get("sid"), {"posts": 0, "read": 0, "pics": 0, "thumbs": []})
            fs = [im["f"] for im in d.get("imgs") or [] if im.get("f")]
            for x in (b, tot):
                x["posts"] += 1
                x["read"] += 1 if d.get("read") else 0
                x["pics"] += len(fs)
            if len(b["thumbs"]) < 4:
                b["thumbs"] += fs[: 4 - len(b["thumbs"])]
        self._cc[jid] = (key, by, tot)
        return by, tot

    def progress(self, job):
        jid, c = job["id"], job["cfg"]
        sec = CATS.sector(c["sector"])
        tg = self.targets(job)
        keys = {t["key"] for t in tg}
        found = sum(1 for r in self.db.q("SELECT tkey, disc_ts FROM ga_targets WHERE job_id=?", (jid,)) if r["tkey"] in keys and r["disc_ts"])
        stores = [s for s in self.db.q("SELECT kind, tkey, searched_ts FROM ga_stores WHERE job_id=?", (jid,)) if s["tkey"] in keys]
        _, tot = self._counts(jid)
        u = self.used_today()
        size = 0
        try:
            with os.scandir(os.path.join(self.g.img_dir, str(int(jid)))) as it:
                size = sum(e.stat().st_size for e in it if e.is_file())
        except OSError:
            pass
        return {"sector": sec["id"], "sector_name": sec["name"], "mode": sec["mode"], "unit": sec["unit"], "targets": len(tg), "found": found if sec["mode"] == "store" else len(tg),
                "stores": sum(1 for s in stores if s["kind"] == "store"), "searched": sum(1 for s in stores if s["searched_ts"]), "units": len(stores),
                "posts": tot["posts"], "read": tot["read"], "pics": tot["pics"], "mb": round(size / 1048576, 1), "every": EVERY[int(c.get("every") or EVERY_DEFAULT)],
                "hold": self.hold(job), "why": self.state(job).get("why") if self.hold(job) else "", "today": {"reads": u["reads"], "cap": DAY_READS},
                "picks": [CATS.leaf(sec, p)["name"] for p in c["picks"] if CATS.leaf(sec, p)], "regions": [CATS.region(r)["label"] for r in c.get("regions") or [] if CATS.region(r)]}

    def detail(self, jid):
        job = self.g._job(jid)
        if job["kind"] != "auto":
            raise ValueError("자동수집이 아니에요")
        tg = self.targets(job)
        self._sync(job, tg)
        by, _ = self._counts(jid)
        st = {r["tkey"]: r for r in self.db.q("SELECT * FROM ga_targets WHERE job_id=?", (jid,))}
        rows = self.db.q("SELECT * FROM ga_stores WHERE job_id=? ORDER BY tkey, kind DESC, rank, id", (jid,))
        targets = []
        for t in tg:
            mine = [s for s in rows if s["tkey"] == t["key"]]
            ss = []
            for s in mine:
                b = by.get(s["id"]) or {"posts": 0, "read": 0, "pics": 0, "thumbs": []}
                ss.append({"id": s["id"], "kind": s["kind"], "name": s["name"], "cat": s["cat"], "addr": s["addr"], "visit": s["visit"], "blogn": s["blogn"],
                           "searched": s["searched_ts"], "posts": b["posts"], "read": b["read"], "pics": b["pics"], "thumbs": b["thumbs"]})
            r = st.get(t["key"]) or {}
            targets.append({"key": t["key"], "label": t["label"], "group": t["group"], "leaf": t["leaf"], "region": t["region"], "found": bool(r.get("disc_ts")), "note": r.get("note") or "",
                            "stores": ss, "posts": sum(s["posts"] for s in ss), "read": sum(s["read"] for s in ss), "pics": sum(s["pics"] for s in ss)})
        return {"job": self.g._brief_job(job), "targets": targets}

    def log(self, days=14):
        """속도·멈춤 기록: 날마다 연 글·화면 수와, 사람 확인 화면이 뜬 시점들."""
        now = datetime.now()
        since = (now - timedelta(days=days - 1)).strftime("%Y-%m-%d")
        per = {}
        for r in self.db.q("SELECT r.ts, r.stat FROM ga_runs r JOIN ga_jobs j ON j.id=r.job_id WHERE j.kind='auto' AND r.ts>=? AND r.stat IS NOT NULL", (since,)):
            st, d = json.loads(r["stat"]), per.setdefault(r["ts"][:10], {"reads": 0, "lists": 0, "runs": 0, "walls": 0})
            d["reads"] += int(st.get("opened") or 0)
            d["lists"] += int(st.get("lists") or 0)
            d["runs"] += 1
        names = {j["id"]: j["name"] for j in self.db.q("SELECT id, name FROM ga_jobs")}
        walls = []
        for w in self.db.q("SELECT * FROM ga_walls ORDER BY id DESC LIMIT 60"):
            w["job"] = names.get(w["job_id"], "지운 자동수집")
            w["held"] = bool(w["held"])
            walls.append(w)
            if w["held"] and w["ts"][:10] in per:
                per[w["ts"][:10]]["walls"] += 1
        out_days = []
        for i in range(days - 1, -1, -1):
            day = (now - timedelta(days=i)).strftime("%Y-%m-%d")
            out_days.append(dict(per.get(day) or {"reads": 0, "lists": 0, "runs": 0, "walls": 0}, day=day))
        held = [w for w in walls if w["held"]]
        clean = [d["reads"] for d in out_days if d["reads"] and not d["walls"]]
        summ = {"n": len(held), "other": len(walls) - len(held), "by_stage": {}, "clean_max": max(clean) if clean else 0, "clean_days": len(clean)}
        for w in held:
            summ["by_stage"][w["stage"]] = summ["by_stage"].get(w["stage"], 0) + 1
        if held:
            summ.update(min_reads=min(w["day_reads"] for w in held), avg_reads=round(sum(w["day_reads"] for w in held) / len(held)),
                        min_lists=min(w["day_lists"] for w in held), avg_lists=round(sum(w["day_lists"] for w in held) / len(held)), last=held[0]["ts"])
        u = self.used_today(now)
        return {"days": out_days, "walls": walls, "summary": summ, "today": u, "caps": {"reads": DAY_READS, "lists": DAY_LISTS, "cycle_reads": READS, "cycle_lists": LISTS, "hold_h": HOLD_H}}

    def limits(self):
        return {"per": list(PER), "stores": list(STORES), "imgs": list(IMGS), "every": [[k, v] for k, v in EVERY.items()], "max_targets": MAX_TARGETS,
                "cycle": {"lists": LISTS, "reads": READS}, "day": {"lists": DAY_LISTS, "reads": DAY_READS}, "max_plans": MAX_PLANS, "every_default": EVERY_DEFAULT, "hold_h": HOLD_H}
