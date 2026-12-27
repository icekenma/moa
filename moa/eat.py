"""먹을 곳(v8.0): 지금 있는 자리 둘레의 음식점을 '실제로 내는 돈'으로 견준다.

- 가게: OpenStreetMap(열쇠 없이 바로) + 소상공인시장진흥공단 상가정보(공공데이터포털 열쇠를 넣으면). 네이버·카카오 지도 화면은 긁지 않는다.
- 가격: 행정안전부 착한가격업소(CSV 올리기 또는 열쇠) + 내가 적은 값. 모르는 가격은 지어내지 않고 '어림' 또는 '가격 모름'으로 둔다.
- 할인: 내가 확인한 것만 셈에 넣는다. 뉴스에서 찾은 것은 '확인 전' 후보로만 보여 준다.
- 위치는 서버에 남기지 않는다. 바깥 서비스에는 약 100m 단위로 뭉뚱그린 자리만 보낸다.
"""
import csv
import html
import io
import json
import math
import os
import re
import threading
import time
from datetime import date, datetime, timedelta
from itertools import product
from urllib.parse import unquote

import requests

from . import naverapi

UA = "WooseokWorld/1.0 (personal use; +https://github.com/icekenma/moa)"
OVERPASS = "https://overpass-api.de/api/interpreter"
REVERSE = "https://nominatim.openstreetmap.org/reverse"
TILE = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
SBIZ = "https://apis.data.go.kr/B553077/api/open/sdsc2/storeListInRadius"
GOOD_NS = "15172358/v1"                       # 행정안전부_착한가격업소 등록현황
GOOD_DOC = "https://infuser.odcloud.kr/oas/docs"
GOOD_API = "https://api.odcloud.kr/api"

R_MAX = 2000                                  # 상가정보 API의 반경 한도(m)
AREA_DAYS = {"osm": 14, "sbiz": 30}           # 같은 자리의 가게 목록을 다시 받는 간격
AREA_KEEP = 60
TILE_DAYS, TILE_KEEP = 30, 5000
WALK_M = 67                                   # 1분에 걷는 거리(m)
DETOUR = 1.3                                  # 직선거리 → 걷는 길 어림
DEAL_STALE = 30                               # 끝나는 날이 없는 할인은 확인한 지 이만큼 지나면 셈에서 뺀다
CAND_DAYS = 14
SCAN_CALLS, SCAN_HAND = 12, 3                 # 뉴스 검색: 한 번에 부르는 수, 하루에 직접 누를 수 있는 수

CATS = ["한식", "분식·간편식", "중식", "일식", "양식·아시안", "치킨·버거·피자", "카페·빵", "술집", "그 밖"]
SIDE = {"카페·빵", "술집"}                     # 한 끼 추천에서는 고를 때만 보인다
CAT_RULE = [
    ("치킨·버거·피자", r"치킨|통닭|버거|피자|chicken|burger|pizza|fried"),
    ("카페·빵", r"카페|커피|비알코올|빵|제과|도넛|아이스크림|디저트|cafe|coffee|bakery|ice_cream|donut"),
    ("술집", r"주점|호프|맥주|이자카야|요리 주점|포차|bar\b|pub"),
    ("분식·간편식", r"분식|김밥|만두|떡볶이|토스트|샌드위치|샐러드|간이|sandwich|gimbap|noodle_bar"),
    ("중식", r"중식|중국|마라|짜장|탕수육|chinese"),
    ("일식", r"일식|일본|초밥|스시|돈가스|돈까스|라멘|우동|횟집|japanese|sushi|ramen|udon"),
    ("양식·아시안", r"서양|양식|경양식|파스타|스테이크|이탈리|동남아|베트남|태국|인도|멕시|italian|western|steak|vietnamese|thai|indian|asian|mexican|pasta"),
    ("한식", r"한식|백반|국밥|찌개|해장|고기|구이|갈비|삼겹|족발|보쌈|국수|냉면|칼국수|곰탕|탕|찜|korean|barbecue|식당"),
]
BRANDS = ["롯데리아", "맥도날드", "버거킹", "맘스터치", "노브랜드버거", "KFC", "프랭크버거", "BBQ", "BHC", "교촌치킨", "굽네치킨", "처갓집", "푸라닭", "노랑통닭",
          "도미노피자", "피자헛", "미스터피자", "파파존스", "청년피자", "반올림피자", "서브웨이", "써브웨이", "이삭토스트", "본죽", "한솥", "김가네", "김밥천국", "바르다김선생",
          "역전우동", "홍콩반점", "새마을식당", "빽다방", "한신포차", "본가", "명륜진사갈비", "애슐리", "빕스", "아웃백", "쿠우쿠우", "신전떡볶이", "엽기떡볶이", "죠스떡볶이",
          "스타벅스", "투썸플레이스", "이디야", "메가커피", "컴포즈커피", "파리바게뜨", "뚜레쥬르", "던킨", "배스킨라빈스", "제일제면소", "계절밥상", "유가네닭갈비", "두끼", "홍루이젠"]
# 지역화폐: 확인한 것만 숫자를 적는다. 나머지 지역은 화면에서 사용자가 더한다.
REGION_PAYS = [{"id": "region-sejong", "name": "여민전", "kind": "region", "region": "세종", "pct": 9, "cap": 27000, "asof": "2026-01",
                "note": "2026년 1월 발표 기준. 월 발행액이 선착순이라 일찍 끝날 수 있어요"}]
CFG = {"wval": 100, "meal_min": 5000, "scan": True}
DOW = "월화수목금토일"

SCHEMA = """
CREATE TABLE IF NOT EXISTS eat_places(
  pid TEXT PRIMARY KEY, src TEXT NOT NULL, name TEXT NOT NULL, cat TEXT NOT NULL DEFAULT '그 밖', kind TEXT NOT NULL DEFAULT '',
  addr TEXT NOT NULL DEFAULT '', lat REAL NOT NULL, lon REAL NOT NULL, phone TEXT NOT NULL DEFAULT '', hours TEXT NOT NULL DEFAULT '', seen TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_eat_places_lat ON eat_places(lat);
CREATE TABLE IF NOT EXISTS eat_areas(key TEXT PRIMARY KEY, src TEXT NOT NULL, ts REAL NOT NULL, n INTEGER NOT NULL DEFAULT 0, region TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS eat_good(
  id INTEGER PRIMARY KEY, nkey TEXT NOT NULL, akey TEXT NOT NULL, name TEXT NOT NULL, addr TEXT NOT NULL, menus TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_eat_good ON eat_good(nkey);
CREATE TABLE IF NOT EXISTS eat_menu(id INTEGER PRIMARY KEY, pid TEXT NOT NULL, menu TEXT NOT NULL, price INTEGER NOT NULL, day TEXT NOT NULL, UNIQUE(pid, menu));
CREATE TABLE IF NOT EXISTS eat_notes(pid TEXT PRIMARY KEY, hide INTEGER NOT NULL DEFAULT 0, fav INTEGER NOT NULL DEFAULT 0, noregion INTEGER NOT NULL DEFAULT 0,
  hours TEXT NOT NULL DEFAULT '', memo TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS eat_deals(
  id INTEGER PRIMARY KEY, status TEXT NOT NULL, title TEXT NOT NULL, target TEXT NOT NULL DEFAULT '', pid TEXT NOT NULL DEFAULT '',
  kind TEXT NOT NULL, value INTEGER NOT NULL, max_off INTEGER NOT NULL DEFAULT 0, min_pay INTEGER NOT NULL DEFAULT 0,
  days TEXT NOT NULL DEFAULT '', t0 TEXT NOT NULL DEFAULT '', t1 TEXT NOT NULL DEFAULT '', d0 TEXT NOT NULL DEFAULT '', d1 TEXT NOT NULL DEFAULT '',
  way TEXT NOT NULL DEFAULT 'any', solo INTEGER NOT NULL DEFAULT 0, need TEXT NOT NULL DEFAULT '', url TEXT NOT NULL DEFAULT '',
  src TEXT NOT NULL DEFAULT 'mine', checked TEXT NOT NULL, ukey TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS eat_logs(
  id INTEGER PRIMARY KEY, ts TEXT NOT NULL, pid TEXT NOT NULL, name TEXT NOT NULL, menu TEXT NOT NULL DEFAULT '', price INTEGER NOT NULL,
  paid INTEGER NOT NULL, back INTEGER NOT NULL DEFAULT 0, pay_id TEXT NOT NULL DEFAULT '', tx_id INTEGER);
"""


# ---------- 작은 도구 ----------
def norm(s):
    """가게 이름 견주기용: 괄호·지점 이름·빈칸·기호를 뺀다."""
    s = re.sub(r"\([^)]*\)", "", str(s or ""))
    s = re.sub(r"\s+\S{1,10}점$", "", s.strip())
    return re.sub(r"[^0-9a-z가-힣]", "", s.lower())


def road_key(addr):
    """도로명 + 건물번호('한누리대로 123-4'). 못 찾으면 빈 값."""
    m = re.search(r"([가-힣0-9.·]+(?:로|길))\s*(\d+(?:-\d+)?)", str(addr or ""))
    return f"{m.group(1)}{m.group(2)}" if m else ""


def in_region(word, text):
    """행정구역 이름으로만 견준다('세종대로'는 세종이 아니다)."""
    w = str(word or "").strip()
    return bool(w) and any(t == w or re.fullmatch(re.escape(w) + r"(?:특별시|광역시|특별자치시|특별자치도|도|시|군|구)", t) for t in str(text or "").split()[:3])


def dist_m(a, b, c, d):
    p = math.pi / 180
    h = math.sin((c - a) * p / 2) ** 2 + math.cos(a * p) * math.cos(c * p) * math.sin((d - b) * p / 2) ** 2
    return 12742000 * math.asin(math.sqrt(h))


def cat_of(*words):
    s = " ".join(str(w or "") for w in words).lower()
    for name, rx in CAT_RULE:
        if re.search(rx, s):
            return name
    return "그 밖"


def _num(v, lo=0, hi=10_000_000):
    try:
        n = int(float(str(v if v not in (None, "") else 0).replace(",", "")))
    except ValueError:
        raise ValueError("숫자로 넣어 주세요")
    if not lo <= n <= hi:
        raise ValueError(f"{lo:,}에서 {hi:,} 사이로 넣어 주세요")
    return n


def _hm(v):
    v = str(v or "").strip()
    if not v:
        return ""
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", v)
    if not m or int(m.group(1)) > 24 or int(m.group(2)) > 59:
        raise ValueError("시각은 11:30처럼 넣어 주세요")
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def _day(v):
    v = str(v or "").strip()
    if v:
        try:
            datetime.strptime(v, "%Y-%m-%d")
        except ValueError:
            raise ValueError("날짜는 2026-12-31처럼 넣어 주세요")
    return v


def _in_span(now, t0, t1):
    """시각 구간 안인가. 자정을 넘는 구간(18:00~02:00)도 본다."""
    if not t0 and not t1:
        return True
    n, a, b = now.strftime("%H:%M"), t0 or "00:00", t1 or "24:00"
    return a <= n < b if a <= b else (n >= a or n < b)


OSM_DAY = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]


def open_state(hours, now):
    """'open' | 'closed' | ''(모름). 'Mo-Fr 10:00-20:00; Sa off' 같은 흔한 꼴만 읽고, 못 읽으면 모른다고 한다."""
    s = str(hours or "").strip()
    if not s:
        return ""
    if s == "24/7":
        return "open"
    got = {}
    for part in [p.strip() for p in s.split(";") if p.strip()]:
        m = re.fullmatch(r"((?:Mo|Tu|We|Th|Fr|Sa|Su)(?:\s*[-,]\s*(?:Mo|Tu|We|Th|Fr|Sa|Su))*)?\s*(off|closed|\d{1,2}:\d{2}\s*-\s*\d{1,2}:\d{2}(?:\s*,\s*\d{1,2}:\d{2}\s*-\s*\d{1,2}:\d{2})*)", part)
        if not m:
            return ""
        days = []
        for tok in re.split(r"\s*,\s*", m.group(1)) if m.group(1) else ["Mo-Su"]:
            ab = [OSM_DAY.index(x.strip()) for x in tok.split("-")]
            days += [ab[0]] if len(ab) == 1 else [(ab[0] + i) % 7 for i in range((ab[1] - ab[0]) % 7 + 1)]
        spans = [] if m.group(2) in ("off", "closed") else [tuple(f"{int(h):02d}:{mm}" for h, mm in re.findall(r"(\d{1,2}):(\d{2})", x)) for x in m.group(2).split(",")]
        for d in days:
            got[d] = spans
    n, wd = now.strftime("%H:%M"), now.weekday()
    if any((a <= n < b) if a < b else n >= a for a, b in got.get(wd, [])):
        return "open"
    if any(a >= b and n < b for a, b in got.get((wd - 1) % 7, [])):     # 어제 밤에 열어 자정을 넘긴 가게
        return "open"
    return "closed" if wd in got else ""


# ---------- 할인 글 읽기(규칙으로만, AI 안 씀) ----------
def parse_deal(text, today=None):
    """붙여 넣은 할인 안내에서 대상·할인·기간·요일·시간을 읽는다. 못 읽은 칸은 비워 둔다(사람이 확인하고 저장)."""
    today = today or date.today()
    t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", str(text or "")))).strip()
    out = {"title": t[:60], "target": "", "kind": "", "value": 0, "days": "", "t0": "", "t1": "", "d0": "", "d1": "", "way": "any", "need": "", "min_pay": 0, "max_off": 0}
    flat = t.lower().replace(" ", "")
    for b in BRANDS:
        if b.lower() in flat:
            out["target"] = b
            break
    m = re.search(r"(\d{1,2})\s*(?:%|퍼센트|프로)\s*(?:를|을)?\s*(?:즉시|추가|특별)?\s*(?:할인|세일|off|캐시백|페이백)", t, re.I) or re.search(r"할인[^0-9%]{0,8}(\d{1,2})\s*%", t) or re.search(r"반값|반\s*가격", t)
    w = re.search(r"(\d[\d,]*)\s*(천|만)?\s*원\s*(?:을|를)?\s*(?:즉시|추가)?\s*(?:할인|쿠폰)", t)
    p = re.search(r"(\d[\d,]{2,})\s*원\s*(?:에|으로|특가|판매|균일)", t)
    if m:
        out["kind"], out["value"] = "pct", int(m.group(1)) if m.groups() else 50
    elif w:
        out["kind"], out["value"] = "won", int(w.group(1).replace(",", "")) * {"천": 1000, "만": 10000}.get(w.group(2), 1)
    elif p:
        out["kind"], out["value"] = "price", int(p.group(1).replace(",", ""))
    m = re.search(r"(\d[\d,]*)\s*(천|만)?\s*원\s*이상", t)
    if m:
        out["min_pay"] = int(m.group(1).replace(",", "")) * {"천": 1000, "만": 10000}.get(m.group(2), 1)
    m = re.search(r"최대\s*(\d[\d,]*)\s*(천|만)?\s*원", t)
    if m:
        out["max_off"] = int(m.group(1).replace(",", "")) * {"천": 1000, "만": 10000}.get(m.group(2), 1)

    def mk(y, mo, d):
        try:
            y = int(y) if y else today.year
            r = date(y + 2000 if y < 100 else y, int(mo), int(d))
        except ValueError:
            return None
        return r
    D = r"(?:(\d{4}|\d{2})\s*[년.\-/]\s*)?(\d{1,2})\s*[월.\-/]\s*(\d{1,2})\s*일?"
    TAIL = r"\s*\.?\s*(?:\([월화수목금토일]\))?\s*"
    m = re.search(D + TAIL + r"(?:~|∼|–|부터|에서|-)\s*" + r"(?:" + D + r"|(\d{1,2})\s*일)", t)
    if m:
        a = mk(m.group(1), m.group(2), m.group(3))
        b = mk(m.group(4) or m.group(1), m.group(5), m.group(6)) if m.group(5) else mk(m.group(1), m.group(2), m.group(7))
        if a and b:
            if b < a and not m.group(4):
                b = mk(a.year + 1, b.month, b.day)
            out["d0"], out["d1"] = a.isoformat(), b.isoformat()
    else:
        m = re.search(D + TAIL + r"까지", t)
        b = mk(m.group(1), m.group(2), m.group(3)) if m else None
        if not m:
            m = re.search(r"(?<!\d)(\d{1,2})일까지", t)
            b = mk("", today.month, m.group(1)) if m else None
            if b and b < today and today.day > 20:           # 월말 기사에서 '5일까지'는 다음 달
                n = today.replace(day=1) + timedelta(days=32)
                b = mk(n.year, n.month, m.group(1))
        elif b and not m.group(1) and (today - b).days > 180:
            b = mk(today.year + 1, b.month, b.day)
        if b:
            out["d1"] = b.isoformat()
    if re.search(r"평일", t):
        out["days"] = "01234"
    elif re.search(r"주말", t):
        out["days"] = "56"
    else:
        ds = sorted({str(DOW.index(x)) for x in re.findall(r"([월화수목금토일])요일", t)})
        if ds and re.search(r"매주|마다|요일에|요일\s*(?:할인|특가|한정)", t):
            out["days"] = "".join(ds)
    m = re.search(r"(오전|오후)?\s*(\d{1,2})\s*(?:시|:(\d{2}))\s*(?:(\d{1,2})분)?\s*(?:~|∼|–|부터|-)\s*(오전|오후)?\s*(\d{1,2})\s*(?:시|:(\d{2}))", t)
    if m:
        def h24(ap, h):
            h = int(h)
            return h + 12 if ap == "오후" and h < 12 else h
        h0, h1 = h24(m.group(1), m.group(2)), h24(m.group(5), m.group(6))
        if h1 <= h0 and h1 < 12 and not m.group(5):
            h1 += 12
        if h0 <= 24 and h1 <= 24:
            out["t0"], out["t1"] = f"{h0:02d}:{m.group(3) or m.group(4) or '00'}", f"{h1:02d}:{m.group(7) or '00'}"
    if re.search(r"포장|테이크\s*아웃|픽업|방문", t) and not re.search(r"매장\s*식사", t):
        out["way"] = "out"
    if re.search(r"배달", t) and out["way"] == "any":
        out["need"] = "배달 주문"
    m = re.search(r"([가-힣A-Za-z]{2,8}(?:카드|페이|멤버십))", t)
    if m:
        out["need"] = m.group(1)
    elif re.search(r"앱|어플", t):
        out["need"] = "앱 주문·쿠폰"
    elif re.search(r"쿠폰", t):
        out["need"] = "쿠폰"
    return out


def read_good(rows):
    """착한가격업소 표(칸 이름이 해마다 조금씩 다르다) → [(이름, 주소, [[메뉴, 가격]…])]. 음식점만."""
    out = []
    for r in rows:
        r = {re.sub(r"\s", "", str(k or "")): str(v if v is not None else "").strip() for k, v in r.items()}
        pick = lambda *ws: next((r[k] for w in ws for k in r if w in k and r[k]), "")   # noqa: E731
        kind = pick("구분") + " " + pick("업종")
        if re.search(r"미용|이용업|세탁|목욕|숙박|개인서비스", kind) and not re.search(r"외식|식당|한식|중식|일식|양식|음식", kind):
            continue
        name, addr = pick("업소명", "상호"), pick("주소", "소재지")
        menus = []
        for k in r:
            m = re.search(r"(?:품목|메뉴)(?:명)?(\d+)$", k)
            if not m or "가격" in k and "착한가격" not in k:
                continue
            price = next((r[x] for x in r if re.search(r"가격" + m.group(1) + r"$", x) and x != k), "")
            price = re.sub(r"[^\d]", "", price.split(".")[0])
            if r[k] and price and 500 <= int(price) <= 300000:
                menus.append([r[k][:30], int(price)])
        if name and addr and menus:
            out.append((name[:60], addr[:120], menus))
    return out


class Eat:
    def __init__(self, rt, data_dir=None):
        self.rt, self.db = rt, rt.db
        self.dir = os.path.join(data_dir, "eat") if data_dir else None
        self.http = requests.request
        self.now = datetime.now
        self._area_lock, self._scan_lock = threading.Lock(), threading.Lock()
        self._fail = {}                      # 받지 못한 곳은 5분 쉬고 다시 본다
        self._nomi = 0.0
        with self.db.lock:
            self.db.conn.executescript(SCHEMA)
            self.db.conn.commit()

    # ---------- 설정 ----------
    def cfg(self):
        return dict(CFG, **(self.db.get_setting("eat_cfg") or {}))

    def _key(self):
        return (self.db.get_setting("eat_keys") or {}).get("data", "")

    def pays(self):
        ps = self.db.get_setting("eat_pays")
        if ps is None:                       # 처음에는 확인된 지역화폐만 켜 둔다(그 지역에서만 셈에 들어간다)
            ps = [dict(p, on=True) for p in REGION_PAYS]
        month = self.now().strftime("%Y-%m")
        used = {r["pay_id"]: r["s"] for r in self.db.q("SELECT pay_id, SUM(back) AS s FROM eat_logs WHERE ts>=? GROUP BY pay_id", (month,))}
        out = []
        for p in ps:
            p = dict({"cap": 0, "region": "", "target": "", "min_pay": 0, "note": "", "asof": "", "on": True, "empty": ""}, **p)
            p["used"] = used.get(p["id"], 0)
            p["left"] = max(0, p["cap"] - p["used"]) if p["cap"] else None
            p["done"] = p["empty"] == month or p["left"] == 0          # 이번 달은 끝
            p["old"] = bool(p["asof"]) and p["asof"][:4] < month[:4]   # 해가 바뀌면 조건을 다시 봐야 한다
            out.append(p)
        return out

    def save_cfg(self, d):
        c = self.cfg()
        if "wval" in d:
            c["wval"] = _num(d["wval"], 0, 1000)
        if "meal_min" in d:
            c["meal_min"] = _num(d["meal_min"], 0, 50000)
        if "scan" in d:
            c["scan"] = bool(d["scan"])
        self.db.set_setting("eat_cfg", c)
        if "key" in d:
            k = str(d["key"] or "").strip()
            self.db.set_setting("eat_keys", {"data": unquote(k) if "%" in k else k})
            self._fail.clear()
        return self.view()

    def save_pay(self, d):
        ps = [{k: v for k, v in p.items() if k not in ("used", "left", "done", "old")} for p in self.pays()]
        pid = str(d.get("id") or "")
        cur = next((p for p in ps if p["id"] == pid), None)
        if d.get("delete"):
            ps = [p for p in ps if p["id"] != pid]
        elif cur and set(d) <= {"id", "on", "empty"}:
            if "on" in d:
                cur["on"] = bool(d["on"])
            if "empty" in d:
                cur["empty"] = self.now().strftime("%Y-%m") if d["empty"] else ""
        else:
            name = str(d.get("name") or "").strip()[:30]
            if not name:
                raise ValueError("이름을 넣어 주세요")
            if d.get("kind") not in ("card", "member", "region"):
                raise ValueError("종류를 골라 주세요")
            if d["kind"] == "region" and not str(d.get("region") or "").strip():
                raise ValueError("쓸 수 있는 지역을 넣어 주세요(예: 부산)")
            new = {"id": pid or f"p{int(time.time() * 1000)}", "name": name, "kind": d["kind"], "pct": _num(d.get("pct"), 1, 100), "cap": _num(d.get("cap")),
                   "min_pay": _num(d.get("min_pay")), "region": str(d.get("region") or "").strip()[:20], "target": str(d.get("target") or "").strip()[:120],
                   "note": str(d.get("note") or "").strip()[:120], "asof": self.now().strftime("%Y-%m"), "on": cur["on"] if cur else True, "empty": cur["empty"] if cur else ""}
            if cur:
                ps[ps.index(cur)] = new
            else:
                ps.append(new)
        self.db.set_setting("eat_pays", ps)
        return self.view()

    # ---------- 가게 모으기 ----------
    def _get(self, method, url, **kw):
        kw.setdefault("timeout", 25)
        kw["headers"] = dict({"User-Agent": UA}, **(kw.get("headers") or {}))
        r = self.http(method, url, **kw)
        if r.status_code != 200:
            raise RuntimeError(f"응답 {r.status_code}")
        return r

    def _osm(self, lat, lon, r):
        q = f'[out:json][timeout:20];nwr(around:{r},{lat},{lon})[amenity~"^(restaurant|fast_food|food_court|cafe|bar|pub)$"][name];out center 600;'
        out = []
        for e in self._get("POST", OVERPASS, data={"data": q}).json().get("elements", []):
            t, c = e.get("tags") or {}, e.get("center") or e
            name = t.get("name:ko") or t.get("name")
            if not name or "lat" not in c:
                continue
            addr = " ".join(x for x in (t.get("addr:city"), t.get("addr:district"), t.get("addr:street"), t.get("addr:housenumber")) if x)
            kind = (t.get("cuisine") or "").replace(";", " ")
            cat = cat_of(kind, name) if kind or cat_of(name) != "그 밖" else cat_of({"cafe": "cafe", "bar": "pub", "pub": "pub"}.get(t.get("amenity"), ""))
            out.append((f"o{e['type'][0]}{e['id']}", "osm", name[:60], cat, "", addr[:120], c["lat"], c["lon"], (t.get("phone") or "")[:30], (t.get("opening_hours") or "")[:160]))
        return out

    def _sbiz(self, lat, lon, r):
        out, page = [], 1
        while page <= 5:
            res = self._get("GET", SBIZ, params={"serviceKey": self._key(), "pageNo": page, "numOfRows": 1000, "radius": r, "cx": lon, "cy": lat, "indsLclsCd": "I2", "type": "json"})
            try:
                b = res.json().get("body") or {}
            except ValueError:                # 열쇠가 틀리면 XML로 답한다
                raise RuntimeError("공공데이터 열쇠를 확인해 주세요(상가(상권)정보 활용신청이 됐는지도)")
            items = b.get("items") or []
            for x in items:
                try:
                    la, lo = float(x["lat"]), float(x["lon"])
                except (KeyError, TypeError, ValueError):
                    continue
                name = f"{x.get('bizesNm') or ''} {x.get('brchNm') or ''}".strip()
                kind = f"{x.get('indsMclsNm') or ''} {x.get('indsSclsNm') or ''}".strip()
                out.append((f"s{x['bizesId']}", "sbiz", name[:60], cat_of(x.get("indsSclsNm")) if cat_of(x.get("indsSclsNm")) != "그 밖" else cat_of(kind, name),
                            (x.get("indsSclsNm") or "")[:40], (x.get("rdnmAdr") or x.get("lnoAdr") or "")[:120], la, lo, "", ""))
            if len(items) < 1000 or page * 1000 >= int(b.get("totalCount") or 0):
                break
            page += 1
        return out

    def _region(self, lat, lon):
        """이 자리의 시·도와 동 이름(지역화폐를 쓸 수 있는 곳인지 본다)."""
        wait = 1.1 - (time.time() - self._nomi)
        if wait > 0:
            time.sleep(wait)
        self._nomi = time.time()
        a = self._get("GET", REVERSE, params={"lat": lat, "lon": lon, "format": "jsonv2", "zoom": 16, "accept-language": "ko"}, timeout=10).json().get("address") or {}
        big = a.get("province") or a.get("state") or a.get("city") or ""
        mid = a.get("city") or a.get("county") or ""
        small = a.get("quarter") or a.get("suburb") or a.get("borough") or a.get("neighbourhood") or a.get("village") or a.get("town") or ""
        return " ".join(dict.fromkeys(x for x in (big, mid, small) if x))

    def _load(self, lat, lon, r):
        """가게 목록이 없거나 오래됐으면 받는다. (지역 이름, 알릴 말들)"""
        la, lo = round(lat, 3), round(lon, 3)
        rr = min(R_MAX, (600 if r <= 500 else 1100 if r <= 1000 else R_MAX))      # 자리를 뭉뚱그린 만큼 조금 넓게
        say, region = [], ""
        with self._area_lock:
            for src in ["osm"] + (["sbiz"] if self._key() else []):
                key = f"{src}:{la}:{lo}:{rr}"
                old = self.db.one("SELECT * FROM eat_areas WHERE key=?", (key,))
                region = region or (old or {}).get("region", "")
                if old and time.time() - old["ts"] < AREA_DAYS[src] * 86400:
                    continue
                if time.time() - self._fail.get(src, (0, ""))[0] < 300:
                    say.append(self._fail[src][1])
                    continue
                try:
                    rows = getattr(self, f"_{src}")(la, lo, rr)
                except Exception as e:      # noqa: BLE001
                    msg = str(e) if isinstance(e, RuntimeError) and "열쇠" in str(e) else {"osm": "OpenStreetMap에서 가게를 받지 못했어요. 5분 뒤 다시 받아요", "sbiz": "상가정보를 받지 못했어요. 5분 뒤 다시 받아요"}[src]
                    self._fail[src] = (time.time(), msg)
                    say.append(msg)
                    continue
                ts = self.now().isoformat(timespec="seconds")
                with self.db.lock:
                    # 이번에 안 나온 가게(문 닫음·이름 바뀜)는 이 둘레에서 뺀다. 내 기록이 있는 가게는 남긴다
                    keep = {x[0] for x in rows}
                    for p in self._near(la, lo, rr * 0.95, src):
                        if p["pid"] not in keep:
                            self.db.conn.execute("DELETE FROM eat_places WHERE pid=? AND pid NOT IN (SELECT pid FROM eat_menu UNION SELECT pid FROM eat_notes)", (p["pid"],))
                    self.db.conn.executemany("INSERT OR REPLACE INTO eat_places(pid,src,name,cat,kind,addr,lat,lon,phone,hours,seen) VALUES(?,?,?,?,?,?,?,?,?,?,?)", [x + (ts,) for x in rows])
                    self.db.conn.execute("INSERT OR REPLACE INTO eat_areas(key,src,ts,n,region) VALUES(?,?,?,?,?)", (key, src, time.time(), len(rows), region))
                    self.db.conn.execute("DELETE FROM eat_areas WHERE key NOT IN (SELECT key FROM eat_areas ORDER BY ts DESC LIMIT ?)", (AREA_KEEP,))
                    self.db.conn.commit()
            if not region and time.time() - self._fail.get("region", (0, ""))[0] > 300:
                try:
                    region = self._region(la, lo)
                    self.db.x("UPDATE eat_areas SET region=? WHERE key LIKE ?", (region, f"%:{la}:{lo}:%"))
                except Exception:      # noqa: BLE001
                    self._fail["region"] = (time.time(), "")
        return region, say

    def _near(self, lat, lon, r, src=None):
        dy, dx = r / 111000, r / (111000 * max(0.2, math.cos(math.radians(lat))))
        rows = self.db.q("SELECT * FROM eat_places WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?" + (" AND src=?" if src else ""),
                         (lat - dy, lat + dy, lon - dx, lon + dx) + ((src,) if src else ()))
        for p in rows:
            p["m"] = dist_m(lat, lon, p["lat"], p["lon"])
        return [p for p in rows if p["m"] <= r]

    @staticmethod
    def _merge(rows):
        """두 곳에서 온 같은 가게를 하나로: 상가정보를 앞세우고 영업시간·전화는 OSM 것으로 채운다."""
        by, out = {}, []
        for p in sorted(rows, key=lambda x: (x["src"] != "sbiz", x["m"])):
            k = norm(p["name"])
            same = next((q for q in by.get(k, []) if q["src"] != p["src"] and dist_m(q["lat"], q["lon"], p["lat"], p["lon"]) < 80), None) if k else None
            if same:
                same["hours"], same["phone"] = same["hours"] or p["hours"], same["phone"] or p["phone"]
                same.setdefault("also", []).append(p["pid"])
                continue
            by.setdefault(k, []).append(p)
            out.append(p)
        return out

    # ---------- 가격 ----------
    def _prices(self, places):
        """가게마다 아는 메뉴 가격. 내가 적은 값이 착한가격업소 값보다 앞선다."""
        mine, good = {}, {}
        for r in self.db.q("SELECT * FROM eat_menu"):
            mine.setdefault(r["pid"], []).append(r)
        keys = {norm(p["name"]) for p in places}
        for r in self.db.q("SELECT * FROM eat_good"):
            if r["nkey"] in keys:
                good.setdefault(r["nkey"], []).append(r)
        for p in places:
            ms = {}
            rk = road_key(p["addr"])
            for g in good.get(norm(p["name"]), []):
                if rk and g["akey"] and rk == g["akey"]:              # 이름과 도로명 주소가 다 맞을 때만 같은 가게로 본다
                    for n, v in json.loads(g["menus"]):
                        ms[n] = {"menu": n, "price": v, "src": "good"}
                    p["good"] = True
            for pid in [p["pid"]] + p.get("also", []):
                for r in mine.get(pid, []):
                    ms[r["menu"]] = {"menu": r["menu"], "price": r["price"], "src": "mine", "day": r["day"]}
            p["menus"] = sorted(ms.values(), key=lambda x: x["price"])

    # ---------- 할인 ----------
    def _live(self, d, now):
        """지금 쓸 수 있는 할인인가. 못 쓰면 이유."""
        today = now.strftime("%Y-%m-%d")
        if d["d0"] and today < d["d0"]:
            return "아직 시작 전"
        if d["d1"] and today > d["d1"]:
            return "끝남"
        if not d["d1"] and (now.date() - date.fromisoformat(d["checked"][:10])).days > DEAL_STALE:
            return "다시 확인 필요"
        if d["days"] and str(now.weekday()) not in d["days"]:
            return "오늘은 해당 요일 아님"
        if not _in_span(now, d["t0"], d["t1"]):
            return "지금은 시간 아님"
        return ""

    @staticmethod
    def _hits(target, p, pid=""):
        if pid:
            return pid == p["pid"] or pid in p.get("also", [])
        n = norm(p["name"])
        return any(norm(w) and norm(w) in n for w in str(target or "").split(","))

    @staticmethod
    def _off(d, price):
        """할인 하나가 깎아 주는 돈(원)."""
        if price < d.get("min_pay", 0):
            return 0
        v = price * d["value"] // 100 if d["kind"] == "pct" else d["value"]
        cap = d.get("max_off") or 0
        return min(price, v if not cap else min(v, cap))

    def best(self, price, deals, pays):
        """가장 적게 내는 조합: 매장 할인 하나 + 멤버십 하나 + 결제 수단 하나.
        결제 수단(카드·지역화폐)은 한 번에 하나만 쓸 수 있으므로 겹쳐 더하지 않는다."""
        members, cards = [p for p in pays if p["kind"] == "member"], [p for p in pays if p["kind"] != "member"]
        top = None
        for d, m, c in product([None] + deals, [None] + members, [None] + cards):
            if d and d["solo"] and (m or (c and c["kind"] == "card")):
                continue
            cur, lines = price, []
            if d:
                v = self._off(d, cur)
                if not v:
                    continue
                cur -= v
                lines.append({"name": d["title"], "won": -v, "need": d["need"], "id": d["id"]})
            back = 0
            for p in (m, c):
                if not p:
                    continue
                if cur < p["min_pay"]:
                    break
                v = cur * p["pct"] // 100
                if p["cap"]:
                    v = min(v, p["left"])
                if not v:
                    break
                if p["kind"] == "member":
                    cur -= v
                    lines.append({"name": p["name"], "won": -v, "pay": p["id"]})
                else:                       # 카드 할인·지역화폐는 내고 나서 돌려받는 돈으로 본다
                    back = v
                    lines.append({"name": f"{p['name']} {'캐시백' if p['kind'] == 'region' else '할인'}", "won": -v, "pay": p["id"], "back": True})
            else:
                r = {"net": cur - back, "paid": cur, "back": back, "pay": c["id"] if c else "", "pay_name": c["name"] if c else "", "lines": lines}
                if top is None or (r["net"], len(lines)) < (top["net"], len(top["lines"])):
                    top = r
        return top

    # ---------- 추천 ----------
    def near(self, d):
        try:
            lat, lon = float(d["lat"]), float(d["lon"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("위치를 알 수 없어요")
        if not (33 <= lat <= 39.5 and 124 <= lon <= 132):
            raise ValueError("우리나라 안에서만 찾을 수 있어요")
        r = min(R_MAX, max(200, int(d.get("r") or 700)))
        way = "out" if d.get("way") == "out" else "in"
        now, cfg = self.now(), self.cfg()
        region, say = self._load(lat, lon, r)
        rows = self._merge(self._near(lat, lon, r))
        notes = {n["pid"]: n for n in self.db.q("SELECT * FROM eat_notes")}
        for p in rows:
            p["note"] = next((notes[x] for x in [p["pid"]] + p.get("also", []) if x in notes), None)
        hidden = sum(1 for p in rows if p["note"] and p["note"]["hide"])
        rows = [p for p in rows if not (p["note"] and p["note"]["hide"])]
        self._prices(rows)
        deals = self.db.q("SELECT * FROM eat_deals WHERE status='on'")
        for x in deals:
            x["off"] = self._live(x, now)
        pays = [p for p in self.pays() if p["on"] and not p["done"]]

        # 가격을 모르는 가게의 어림값: 이 둘레에서 아는 같은 종류 메뉴의 가운데 값(세 곳 이상일 때만)
        def meal(p):
            ok = [m for m in p["menus"] if m["price"] >= cfg["meal_min"]]
            return ok[0] if ok else (p["menus"][-1] if p["menus"] else None)
        pool = {}
        for p in rows:
            m = meal(p)
            if m:
                pool.setdefault(p["cat"], []).append(m["price"])
        mid = {c: sorted(v)[len(v) // 2] for c, v in pool.items() if len(v) >= 3}

        out = []
        for p in rows:
            nt = p["note"] or {}
            place_region = p["addr"] if re.match(r"[가-힣]+(?:시|도)(?:\s|$)", p["addr"]) else region
            mine = [x for x in pays if (x["kind"] != "region" or (in_region(x["region"], place_region) and not nt.get("noregion"))) and (not x["target"] or self._hits(x["target"], p))]
            all_deals = [x for x in deals if self._hits(x["target"], p, x["pid"])]
            use = [x for x in all_deals if not x["off"] and x["way"] in ("any", way)]
            m = meal(p)
            price, src = (m["price"], m["src"]) if m else (mid.get(p["cat"]), "guess") if p["cat"] in mid else (None, "")
            walk = max(1, round(p["m"] * DETOUR / WALK_M))
            b = self.best(price, [x for x in use if x["kind"] != "price"], mine) if price else None
            # '얼마에 파는 행사'는 그 메뉴 하나의 값이다. 다른 메뉴에서 깎아 주는 돈으로 셈하지 않고, 따로 견줘 더 싸면 그 메뉴를 추천한다
            for x in use:
                if x["kind"] == "price" and x["value"] >= cfg["meal_min"]:
                    o = self.best(x["value"], [], [] if x["solo"] else mine)
                    if b is None or src == "guess" or o["net"] < b["net"]:
                        b, price, src, m = o, x["value"], "deal", {"menu": x["title"]}
            top = max((x["value"] for x in use if x["kind"] == "pct"), default=0)
            won = max((x["value"] for x in use if x["kind"] == "won"), default=0)
            state = open_state(nt.get("hours") or p["hours"], now)
            out.append({"pid": p["pid"], "name": p["name"], "cat": p["cat"], "kind": p["kind"], "addr": p["addr"], "lat": p["lat"], "lon": p["lon"], "phone": p["phone"],
                        "hours": nt.get("hours") or p["hours"], "open": state, "m": round(p["m"]), "walk": walk, "fav": bool(nt.get("fav")), "noregion": bool(nt.get("noregion")),
                        "memo": nt.get("memo", ""), "good": bool(p.get("good")), "menus": p["menus"][:12], "menu": (m or {}).get("menu", ""), "price": price, "psrc": src,
                        "net": b["net"] if b else None, "paid": b["paid"] if b else None, "back": b["back"] if b else 0, "pay": b["pay"] if b else "", "pay_name": b["pay_name"] if b else "",
                        "lines": b["lines"] if b else [], "pct": top, "won": won, "deals": [{k: x[k] for k in ("id", "title", "off", "need", "way", "d1", "url")} for x in all_deals],
                        "score": (b["net"] + walk * cfg["wval"]) if b else None})
        # 차례: 가격을 아는 곳 → 어림 → 모르는 곳. 닫힌 곳은 맨 뒤
        rank = {"good": 0, "mine": 0, "deal": 0, "guess": 1, "": 2}
        out.sort(key=lambda x: (x["open"] == "closed", rank[x["psrc"]], x["score"] if x["score"] is not None else 0, -x["pct"], -x["won"], x["m"]))
        good_n = (self.db.one("SELECT COUNT(*) AS n FROM eat_good") or {"n": 0})["n"]
        return {"at": now.strftime("%H:%M"), "region": region, "way": way, "r": r, "places": out[:400], "total": len(out), "hidden": hidden, "say": list(dict.fromkeys(say)),
                "cats": [c for c in CATS if any(p["cat"] == c for p in out)], "side": sorted(SIDE), "known": sum(1 for p in out if rank[p["psrc"]] == 0), "good_n": good_n,
                "has_key": bool(self._key()), "wval": cfg["wval"]}

    # ---------- 가게에 적기 ----------
    def _place(self, pid):
        p = self.db.one("SELECT * FROM eat_places WHERE pid=?", (str(pid or ""),))
        if not p:
            raise ValueError("없는 가게예요. 지도를 다시 불러와 주세요")
        return p

    def note(self, d):
        p = self._place(d.get("pid"))
        n = self.db.one("SELECT * FROM eat_notes WHERE pid=?", (p["pid"],)) or {"hide": 0, "fav": 0, "noregion": 0, "hours": "", "memo": ""}
        for k in ("hide", "fav", "noregion"):
            if k in d:
                n[k] = 1 if d[k] else 0
        if "memo" in d:
            n["memo"] = str(d["memo"] or "").strip()[:200]
        if "t0" in d or "t1" in d:
            a, b = _hm(d.get("t0")), _hm(d.get("t1"))
            if bool(a) != bool(b):
                raise ValueError("여는 시각과 닫는 시각을 함께 넣어 주세요")
            off = [OSM_DAY[int(x)] for x in str(d.get("off") or "") if x in "0123456"]
            n["hours"] = "; ".join([f"{a}-{b}"] + [f"{x} off" for x in off]) if a else ""
        self.db.x("INSERT OR REPLACE INTO eat_notes(pid,hide,fav,noregion,hours,memo) VALUES(?,?,?,?,?,?)", (p["pid"], n["hide"], n["fav"], n["noregion"], n["hours"], n["memo"]))
        return {"ok": True}

    def menu(self, d):
        p, name = self._place(d.get("pid")), str(d.get("menu") or "").strip()[:30]
        if not name:
            raise ValueError("메뉴 이름을 넣어 주세요")
        if d.get("delete"):
            self.db.x("DELETE FROM eat_menu WHERE pid=? AND menu=?", (p["pid"], name))
        else:
            self.db.x("INSERT OR REPLACE INTO eat_menu(pid,menu,price,day) VALUES(?,?,?,?)", (p["pid"], name, _num(d.get("price"), 100, 1_000_000), self.now().strftime("%Y-%m-%d")))
        return {"ok": True}

    def unhide(self):
        self.db.x("UPDATE eat_notes SET hide=0")
        return {"ok": True}

    def ate(self, d):
        """먹은 것 적기: 낸 돈·돌려받을 돈. 가계부에는 사용자가 고를 때만, 같은 날 같은 금액이 이미 있으면 넣지 않는다."""
        p, now = self._place(d.get("pid")), self.now()
        paid = _num(d.get("paid"), 1, 10_000_000)
        back, menu = _num(d.get("back")), str(d.get("menu") or "").strip()[:30]
        price = _num(d.get("price")) or paid
        if back > paid:
            raise ValueError("돌려받는 돈이 낸 돈보다 많아요")
        tx, dup, today = None, False, now.strftime("%Y-%m-%d")
        if d.get("ledger"):
            dup = bool(self.db.one("SELECT 1 AS x FROM transactions WHERE date=? AND kind='out' AND amount=? LIMIT 1", (today, paid)))
            if not dup:
                c = self.db.one("SELECT id FROM categories WHERE kind='out' AND name IN ('외식','식비') ORDER BY name='외식' DESC LIMIT 1")
                tx = self.rt.ledger.add({"date": today, "kind": "out", "amount": paid, "category_id": c["id"] if c else None, "memo": p["name"], "method": str(d.get("pay_name") or "")[:20]})
        self.db.x("INSERT INTO eat_logs(ts,pid,name,menu,price,paid,back,pay_id,tx_id) VALUES(?,?,?,?,?,?,?,?,?)",
                  (now.isoformat(timespec="seconds"), p["pid"], p["name"], menu, price, paid, back, str(d.get("pay") or "")[:40], tx))
        if menu and price:
            self.menu({"pid": p["pid"], "menu": menu, "price": price})
        return {"ok": True, "ledger": bool(tx), "dup": dup}

    def del_log(self, lid):
        self.db.x("DELETE FROM eat_logs WHERE id=?", (lid,))
        return self.view()

    # ---------- 할인 적기 ----------
    def save_deal(self, d):
        did = int(d.get("id") or 0)
        cur = self.db.one("SELECT * FROM eat_deals WHERE id=?", (did,)) if did else None
        if did and not cur:
            raise ValueError("없는 할인이에요")
        pid = str(d.get("pid") or "")
        if pid:
            self._place(pid)
        title, target = str(d.get("title") or "").strip()[:60], str(d.get("target") or "").strip()[:120]
        if not target and not pid:
            raise ValueError("어느 가게 할인인지 넣어 주세요")
        if len(norm(target)) < 2 and not pid:
            raise ValueError("가게 이름을 두 글자 이상 넣어 주세요")
        if d.get("kind") not in ("pct", "won", "price"):
            raise ValueError("할인 방식을 골라 주세요")
        val = _num(d.get("value"), 1, 100 if d["kind"] == "pct" else 1_000_000)
        d0, d1, t0, t1 = _day(d.get("d0")), _day(d.get("d1")), _hm(d.get("t0")), _hm(d.get("t1"))
        if d0 and d1 and d1 < d0:
            raise ValueError("끝나는 날이 시작하는 날보다 빨라요")
        url = str(d.get("url") or "").strip()[:400]
        if url and not re.match(r"https?://", url):
            raise ValueError("주소는 http로 시작해야 해요")
        name = target or self._place(pid)["name"]
        auto = f"{name} {val}% 할인" if d["kind"] == "pct" else f"{name} {val:,}원 할인" if d["kind"] == "won" else f"{name} {val:,}원"
        row = dict(status="on", title=title or auto, target=target, pid=pid, kind=d["kind"], value=val, max_off=_num(d.get("max_off")), min_pay=_num(d.get("min_pay")),
                   days="".join(sorted(set(x for x in str(d.get("days") or "") if x in "0123456"))), t0=t0, t1=t1, d0=d0, d1=d1,
                   way=d.get("way") if d.get("way") in ("any", "in", "out") else "any", solo=1 if d.get("solo") else 0, need=str(d.get("need") or "").strip()[:40], url=url,
                   src=cur["src"] if cur else "mine", checked=self.now().strftime("%Y-%m-%d"), ukey=cur["ukey"] if cur else "")
        if cur:
            self.db.x(f"UPDATE eat_deals SET {','.join(k + '=?' for k in row)} WHERE id=?", tuple(row.values()) + (did,))
        else:
            self.db.x(f"INSERT INTO eat_deals({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values()))
        return self.view()

    def del_deal(self, did):
        """후보를 버릴 때는 흔적을 남겨 같은 기사가 다시 올라오지 않게 한다."""
        cur = self.db.one("SELECT * FROM eat_deals WHERE id=?", (did,))
        if cur and cur["ukey"]:
            self.db.x("UPDATE eat_deals SET status='off' WHERE id=?", (did,))
        else:
            self.db.x("DELETE FROM eat_deals WHERE id=?", (did,))
        return self.view()

    def recheck(self, did):
        self.db.x("UPDATE eat_deals SET checked=? WHERE id=?", (self.now().strftime("%Y-%m-%d"), did))
        return self.view()

    # ---------- 뉴스에서 할인 후보 찾기(네이버 공식 검색 API) ----------
    def _naver(self):
        n = self.rt.settings.get("naver") or {}
        return n.get("client_id"), n.get("client_secret")

    def scan(self, hand=False):
        cid, sec = self._naver()
        if not cid or not sec:
            raise ValueError("설정 › AI에 네이버 검색 키를 넣으면 뉴스에서 할인 소식을 찾아요")
        today = self.now().strftime("%Y-%m-%d")
        st = self.db.get_setting("eat_scan") or {}
        n = st.get("hand", 0) if st.get("day") == today else 0
        if hand and n >= SCAN_HAND:
            raise ValueError(f"직접 찾기는 하루 {SCAN_HAND}번까지예요")
        if not self._scan_lock.acquire(blocking=False):
            raise ValueError("지금 찾고 있어요")
        try:
            self.db.set_setting("eat_scan", {"day": today, "hand": n + (1 if hand else 0), "auto": True if not hand else (st.get("day") == today and st.get("auto", False)),
                                             "at": self.now().isoformat(timespec="minutes"), "found": 0, "err": ""})
            names = {norm(r["name"]) for r in self.db.q("SELECT name FROM eat_places")}
            near = [b for b in BRANDS if any(norm(b) in x for x in names)]
            if len(near) > SCAN_CALLS - 2:           # 둘레에 있는 브랜드를 날마다 돌아가며 본다
                k = self.now().timetuple().tm_yday * (SCAN_CALLS - 2) % len(near)
                near = (near[k:] + near[:k])[:SCAN_CALLS - 2]
            found, err = 0, ""
            for q in [f"{b} 할인" for b in near] + ["외식 프랜차이즈 할인 행사", "버거 치킨 피자 할인 이벤트"]:
                try:
                    r = naverapi.call("news", cid, sec, {"query": q, "display": 20, "sort": "date"}, http=self.http)
                    if r.status_code != 200:
                        err = f"네이버 검색 응답 {r.status_code}"
                        break
                    items = r.json().get("items") or []
                except Exception:      # noqa: BLE001
                    err = "네이버 검색에 닿지 못했어요"
                    break
                for it in items:
                    found += self._cand(it)
            self._prune()
            self.db.set_setting("eat_scan", dict(self.db.get_setting("eat_scan"), found=found, err=err))
        finally:
            self._scan_lock.release()
        return self.view()

    def _cand(self, it):
        now = self.now()
        try:
            pub = datetime.strptime(it.get("pubDate", ""), "%a, %d %b %Y %H:%M:%S %z").replace(tzinfo=None)
        except ValueError:
            return 0
        if (now - pub).days > CAND_DAYS:
            return 0
        clean = lambda s: html.unescape(re.sub(r"<[^>]+>", "", s or ""))      # noqa: E731
        title = clean(it.get("title"))
        if re.search(r"주가|실적|매출|배당|가맹점주|소송|인상", title):
            return 0
        head, p = parse_deal(title, pub.date()), parse_deal(title + ". " + clean(it.get("description")), pub.date())
        # 대상은 제목에 있어야 한다(본문에 다른 브랜드가 섞여 나온다)
        if not head["target"] or not p["value"] or (p["d1"] and p["d1"] < now.strftime("%Y-%m-%d")):
            return 0
        ukey = f"{norm(head['target'])}:{p['kind']}:{p['value']}:{p['d1']}"
        if self.db.one("SELECT 1 AS x FROM eat_deals WHERE ukey=? AND checked>=?", (ukey, (now - timedelta(days=60)).strftime("%Y-%m-%d"))):
            return 0
        url = it.get("originallink") or it.get("link") or ""
        self.db.x("INSERT INTO eat_deals(status,title,target,kind,value,max_off,min_pay,days,t0,t1,d0,d1,way,need,url,src,checked,ukey) VALUES('cand',?,?,?,?,?,?,?,?,?,?,?,?,?,?,'news',?,?)",
                  (title[:60], head["target"], p["kind"], p["value"], p["max_off"], p["min_pay"], p["days"], p["t0"], p["t1"], p["d0"], p["d1"], p["way"], p["need"],
                   url[:400] if re.match(r"https?://", url) else "", now.strftime("%Y-%m-%d"), ukey))
        return 1

    def _prune(self):
        now = self.now()
        self.db.x("DELETE FROM eat_deals WHERE status='cand' AND (checked<? OR (d1<>'' AND d1<?))", ((now - timedelta(days=CAND_DAYS)).strftime("%Y-%m-%d"), now.strftime("%Y-%m-%d")))
        self.db.x("DELETE FROM eat_deals WHERE status='off' AND checked<?", ((now - timedelta(days=60)).strftime("%Y-%m-%d"),))

    def tick(self):
        """하루 한 번(오전 10시 뒤) 뉴스에서 후보를 찾는다. 실패해도 그날은 다시 하지 않는다. 매매 순환을 붙잡지 않게 뒤에서 돈다."""
        now = self.now()
        if now.hour < 10 or not self.cfg()["scan"] or not all(self._naver()):
            return False
        st = self.db.get_setting("eat_scan") or {}
        if st.get("day") == now.strftime("%Y-%m-%d") and st.get("auto"):
            return False
        if not self.db.one("SELECT 1 AS x FROM eat_places LIMIT 1"):       # 아직 한 번도 안 쓴 앱이면 부르지 않는다
            return False

        def go():
            try:
                self.scan()
            except Exception as e:      # noqa: BLE001
                self.db.log("system", "error", f"할인 소식 찾기 오류: {e}", datetime.now().isoformat(timespec="seconds"))
        threading.Thread(target=go, daemon=True).start()
        return True

    # ---------- 착한가격업소 ----------
    def _put_good(self, rows, src):
        got = read_good(rows)
        if not got:
            raise ValueError("업소명·주소·메뉴·가격 칸을 찾지 못했어요. 착한가격업소 CSV가 맞는지 확인해 주세요")
        with self.db.lock:
            self.db.conn.execute("DELETE FROM eat_good")
            self.db.conn.executemany("INSERT INTO eat_good(nkey,akey,name,addr,menus) VALUES(?,?,?,?,?)", [(norm(n), road_key(a), n, a, json.dumps(m, ensure_ascii=False)) for n, a, m in got])
            self.db.conn.commit()
        self.db.set_setting("eat_good_at", {"at": self.now().strftime("%Y-%m-%d"), "n": len(got), "src": src})
        return self.view()

    def good_file(self, raw):
        for enc in ("utf-8-sig", "cp949"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise ValueError("글자를 읽지 못했어요. CSV 파일을 올려 주세요")
        return self._put_good(list(csv.DictReader(io.StringIO(text))), "file")

    def good_pull(self):
        """공공데이터포털의 자동 변환 API로 받는다(열쇠 + 활용신청 필요)."""
        if not self._key():
            raise ValueError("공공데이터 열쇠를 먼저 넣어 주세요")
        try:
            paths = list((self._get("GET", GOOD_DOC, params={"namespace": GOOD_NS}).json().get("paths") or {}))
            rows, page = [], 1
            while paths and page <= 30:
                b = self._get("GET", GOOD_API + paths[-1], params={"page": page, "perPage": 1000, "serviceKey": self._key()}).json()
                rows += b.get("data") or []
                if len(b.get("data") or []) < 1000:
                    break
                page += 1
        except Exception:      # noqa: BLE001
            raise ValueError("받지 못했어요. 활용신청이 됐는지 확인하거나 CSV 파일로 올려 주세요")
        return self._put_good(rows, "api")

    # ---------- 지도 그림 ----------
    def tile(self, z, x, y):
        """OpenStreetMap 지도 조각을 받아 30일 보관한다(보는 만큼만 받고, 미리 잔뜩 받지 않는다)."""
        if not (11 <= z <= 19 and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
            return None
        f = os.path.join(self.dir, "tiles", f"{z}_{x}_{y}.png") if self.dir else None
        if f and os.path.exists(f) and time.time() - os.path.getmtime(f) < TILE_DAYS * 86400:
            with open(f, "rb") as fh:
                return fh.read()
        try:
            raw = self._get("GET", TILE.format(z=z, x=x, y=y), timeout=12).content
            if raw[:4] != b"\x89PNG":
                raise RuntimeError("그림이 아님")
        except Exception:      # noqa: BLE001
            if f and os.path.exists(f):           # 못 받으면 오래된 것이라도
                with open(f, "rb") as fh:
                    return fh.read()
            return None
        if f:
            os.makedirs(os.path.dirname(f), exist_ok=True)
            tmp = f"{f}.{threading.get_ident()}.tmp"
            with open(tmp, "wb") as fh:
                fh.write(raw)
            os.replace(tmp, f)
            self._tile_n = getattr(self, "_tile_n", 0) + 1
            if self._tile_n % 200 == 0:
                fs = sorted((e for e in os.scandir(os.path.dirname(f)) if e.name.endswith(".png")), key=lambda e: e.stat().st_mtime)
                for e in fs[:max(0, len(fs) - TILE_KEEP)]:
                    os.remove(e.path)
        return raw

    # ---------- 화면 ----------
    def view(self):
        now = self.now()
        deals = self.db.q("SELECT * FROM eat_deals WHERE status<>'off' ORDER BY d1='', d1, id DESC")
        names = {r["pid"]: r["name"] for r in self.db.q("SELECT pid, name FROM eat_places WHERE pid IN (SELECT pid FROM eat_deals WHERE pid<>'')")}
        for d in deals:
            d["off"], d["place"] = self._live(d, now), names.get(d["pid"], "")
        month = now.strftime("%Y-%m")
        logs = self.db.q("SELECT * FROM eat_logs ORDER BY id DESC LIMIT 60")
        s = self.db.one("SELECT COUNT(*) AS n, COALESCE(SUM(price),0) AS price, COALESCE(SUM(paid-back),0) AS net FROM eat_logs WHERE ts>=?", (month,))
        key, card = self._key(), []
        try:
            card = [r["name"] for r in self.db.q("SELECT name FROM cards WHERE active=1")]
        except Exception:      # noqa: BLE001
            pass
        return {"deals": [d for d in deals if d["status"] == "on"], "cands": [d for d in deals if d["status"] == "cand"], "pays": self.pays(), "cards": card, "logs": logs,
                "month": {"n": s["n"], "saved": max(0, s["price"] - s["net"]), "net": s["net"]}, "cfg": self.cfg(), "key": f"끝 4자리 {key[-4:]}" if key else "",
                "good": self.db.get_setting("eat_good_at"), "scan": self.db.get_setting("eat_scan"), "naver": all(self._naver()), "cats": CATS,
                "inbox_card": bool((self.rt.settings.get("inbox_auto") or {}).get("card")), "places": (self.db.one("SELECT COUNT(*) AS n FROM eat_places") or {"n": 0})["n"]}

    def brief(self):
        now = self.now()
        on = [d for d in self.db.q("SELECT * FROM eat_deals WHERE status='on'") if not self._live(d, now)]
        c = self.db.one("SELECT COUNT(*) AS n FROM eat_deals WHERE status='cand'")["n"]
        s = self.db.one("SELECT COALESCE(SUM(price-paid+back),0) AS s FROM eat_logs WHERE ts>=?", (now.strftime("%Y-%m"),))["s"]
        return {"deals": len(on), "cands": c, "saved": max(0, s)}
