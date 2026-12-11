"""블로그 개선 현황(v7.48, 2026-12-11 사용자: "자체적으로 발행한 블로그 글 통계 분석을 해서 개선 및 반영할 수 있는 인프라를 고심해서 설계해 앱에 반영,
진행 상황 및 향후 계획도 한눈에 알아볼 수 있게 별도 페이지").

네 겹으로 돈다(AI API를 부르지 않는다, 모두 앱 안의 셈):

1. 자료 — 네이버에 올린 내 글마다 '올린 지 며칠째 조회수'(bl_nstat의 날마다 적어 둔 누적 조회에서)와 글의 특징(제목 꼴·길이·갈래·유형·올린 시간대·
   대표 그림 컨셉·글자 틀·한장요약)을 그때그때 읽는다. 따로 적어 두지 않으므로 규칙을 바꾸면 지난 글에도 한꺼번에 적용된다.
2. 판정 — 특징(FACTORS)마다 글을 묶어 가운데 값을 견준다. 등급: 모으는 중(wait) → 차이 없음(flat)/참고(hint) → 뚜렷(firm).
   뚜렷 = 묶음마다 FIRM_G편 이상 + 가운데 값 RATIO배 이상 + 순위 검정(Mann–Whitney) p < FIRM_P. 문턱을 낮추지 않는다.
3. 반영 — 판정이 닿는 손잡이는 넷뿐이다:
   · hint   글 요청문에 '통계에서 배운 점' 한 줄(HINTS에 미리 적어 둔 문장만, 최대 HINT_MAX줄, 뚜렷일 때만 자동으로 넣고 뒤집히면 뺀다)
   · weight 대표 그림 컨셉 비중(blog_concept)
   · pick   선별 요청문의 갈래 성과 단락(점수가 비슷할 때만 쓰는 참고)
   · manual 사람이 정할 일(올리는 시간대·글감 분야) — 화면에 보여 주기만 한다
   · 카테고리(v7.56): 잘 되는 주제가 TOPIC_MIN편 이상 뭉치면 정기 점검이 그 주제의 하위 카테고리를 둔다(한 번에 TOPIC_NEW개, 모두 TOPIC_MAX개까지).
     만들기만 한다 — 카테고리·글을 지우거나 이미 올린 글을 옮기지 않는다. 사람이 끄면 다시 만들지 않는다
   승인·발행 관문, 하루 한도·간격, 검수, 숫자 확인, 글투, 사실 규칙에는 손대지 않는다. 배운 점은 사실·글투 규칙보다 아래다.
4. 기록 — REVIEW_D(14일)마다 정기 점검(review): 컨셉 비중과 배운 점을 고치고, 무엇을 왜 바꿨는지 이력(hist)에 남기고 한 번 알린다.

제안(사람이 눌러야 글감이 된다): 유입 검색어 가운데 전용 글이 없는 말, 올린 지 REFRESH_D일 지났고 지금도 읽히는 글의 '새 기준으로 다시 쓰기'.
이미 올린 네이버 글을 코드로 고치지 않는다(새 글로 쓴다).

숫자를 보기 좋게 꾸미지 않는다. 글이 적을 때는 '모으는 중'이라고 그대로 말하고, 조회수는 글감 영향이 가장 크다는 점을 화면에 적는다.
"""
import json
import re
import time
from datetime import date, datetime, timedelta
from statistics import median

REVIEW_D = 14          # 정기 점검 간격
WINDOW_D = 120         # 이만큼 안에 올린 글로만 견준다(오래된 글은 그때의 블로그 크기가 달라 섞지 않는다)
MIN_BASE = 10          # 그 나이의 글이 이만큼 있어야 그 지표를 쓴다
MIN_G = 4              # 묶음마다 이만큼 모여야 견준다
FIRM_G = 8             # '뚜렷'은 묶음마다 이만큼
FIRM_P = 0.1           # 순위 검정 p 값이 이보다 작아야 '뚜렷'
RATIO = 1.3            # 가운데 값이 이만큼 차이 나야 '차이 있음'
HINT_MAX = 3           # 요청문에 넣는 배운 점은 이만큼까지
STAGE_N = 20           # '자료 쌓기' 단계: 올린 지 7일 지난 글
REFRESH_D = 30         # 이만큼 지난 글부터 '새 기준으로 다시 쓰기' 후보
REFRESH_MIN = 3        # 그리고 최근 7일에 이만큼은 읽힌 글
TOPIC_MIN = 4          # 같은 주제어 글이 이만큼 모이고 그 묶음의 조회가 상위 카테고리 가운데 값 이상이면 주제 하위 카테고리 후보
TOPIC_NEW = 1          # 정기 점검 한 번에 새로 만드는 주제 카테고리는 이만큼
TOPIC_MAX = 8          # 주제 카테고리는 모두 합쳐 이만큼까지(잘게 쪼개 얇아지지 않게)
TOPIC_STOP = {"비교", "가격", "계산", "계산법", "기준", "달라지는", "이유", "영향", "대처", "예방", "한도", "할인", "할인율", "납부", "기한", "출시", "요금", "요금제",
              "지원", "제도", "정보", "유출", "개인정보", "방법", "발표", "강화", "확대", "인상", "인하", "국내", "전국", "수도권"}
FOOD_MIN = 2           # 맛집 지역(시·도)은 글이 이만큼 있어야 견준다
FOOD_TOP = 3           # 더 자주 고를 지역은 이만큼까지
Q_DAYS = 30            # 유입 검색어는 최근 이만큼
Q_MIN = 2              # 그 사이 이만큼은 들어온 말만(한 번 들어온 말은 우연이 많다)
Q_COVER = 0.6          # 검색어 낱말의 이만큼을 제목·키워드가 담고 있으면 '이미 다룬 글 있음'으로 본다
SOURCE = "내 통계"      # 개선 현황에서 사람이 올린 글감(bl_issues.source). 오래됐다고 후보에서 빼지 않는다(blog_supply.stale)
KEY = "blog_lab"
SLOT = ("오전(~12시)", "낮(12~18시)", "저녁(18시~)")
TMPL = ("밤하늘 금색", "흰 카드", "색 띠", "왼쪽 정렬", "포스터 테두리")

# 손잡이 말(화면)
LEVER = {"hint": "뚜렷해지면 글 요청문에 자동 반영", "weight": "2주 점검 때 컨셉 비중에 자동 반영", "pick": "글감 고를 때 참고로 자동 반영",
         "manual": "사람이 정할 일(보여 주기만)"}
# 특징: (키, 이름, 손잡이, 풀이)
FACTORS = [
    ("tfront", "검색어를 제목 앞쪽에", "hint", "제목 맨 앞 15자 안에 검색어가 통째로 있는 글과 아닌 글"),
    ("tnum", "제목에 숫자", "hint", "제목에 금액·날짜·개수 같은 숫자가 있는 글과 없는 글"),
    ("tlen", "제목 길이", "hint", "제목 30자까지와 31자 이상"),
    ("tyear", "제목에 연도", "hint", "제목에 연도(2026·2027)가 있는 글과 없는 글"),
    ("body", "본문 길이", "hint", "본문 3,000자 미만과 이상(공백 빼고)"),
    ("concept", "대표 그림 컨셉", "weight", "수달 대표 그림의 그림 풍 다섯 가지"),
    ("tmpl", "대표 그림 글자 틀", "manual", "대표 그림에 글자를 얹는 짜임 다섯 가지(글 번호로 돌아감)"),
    ("sheet", "한장요약 그림", "manual", "fish.audio가 그린 한장요약과 앱이 그린 한장요약"),
    ("region", "맛집 지역", "pick", "가게 비교 글의 지역(시·도)별. 조회가 높은 지역을 조사팀이 더 자주 고른다"),
    ("cat", "갈래", "pick", "네이버 카테고리별"),
    ("kind", "글 유형", "manual", "정보 정리 · 가게 비교 · 흐름·증권 · 요즘 이야기 · 내 자료"),
    ("slot", "올린 시간대", "manual", "네이버에 올라간 시각"),
    ("wday", "평일·주말", "manual", "네이버에 올라간 요일"),
]
# 뚜렷할 때 요청문에 넣는 한 줄(이긴 묶음 → 문장). 여기에 없는 문장은 넣지 않는다. 사실·분량 규칙을 건드리는 문장을 두지 않는다
HINTS = {
    "tfront": {"앞쪽에 있음": "제목 맨 앞 15자 안에 검색어를 통째로 넣습니다(휴대폰 검색 결과에서 제목 뒤쪽은 잘립니다)."},
    "tnum": {"숫자 있음": "제목에 이 글의 핵심 숫자(금액·날짜·개수) 하나를 넣습니다. 사실 목록에 있는 숫자만 씁니다.",
             "숫자 없음": "제목은 숫자를 늘어놓지 말고 무엇을 알려 주는 글인지 말로 씁니다."},
    "tlen": {"30자까지": "제목은 25~30자로 짧게 씁니다.", "31자 이상": "제목은 31~40자로, 대상과 핵심 조건까지 풀어 씁니다."},
    "tyear": {"연도 있음": "해마다 바뀌는 제도·일정을 다루는 글이면 제목에 적용 연도를 넣습니다."},
    "body": {"3,000자 이상": "본문은 3,000자를 넘기되, 같은 말 되풀이가 아니라 경우별 계산·예외·할 일 순서로 채웁니다.",
             "3,000자 미만": "본문은 2,500~3,000자로 간결하게 씁니다(받는 최소 분량 2,200자는 그대로)."},
}
LEVEL = {"wait": "모으는 중", "flat": "차이 없음", "hint": "참고", "firm": "뚜렷"}
# 사람이 요청해 바꾼 것(조회수와 이어지는 것만). 점검이 자동으로 바꾼 것은 설정의 hist에 쌓인다
MANUAL = [
    ("2026-12-11", "개선 현황 페이지, 유입 검색어 글감, 새 기준으로 다시 쓰기", "발행 글 통계를 보고 고치는 틀을 앱에 넣음"),
    ("2026-12-11", "대표 그림 컨셉 5종 돌려 쓰기", "컨셉별 조회수를 2주마다 견줘 잘 되는 컨셉을 더 자주"),
    ("2026-12-11", "대표 그림 주인공을 수달로, 밝은 표정", "블로그 캐릭터를 한눈에 알아보게"),
    ("2026-12-11", "대표 그림 글자 틀 5종 · 한장요약 꾸밈 5종", "글마다 같은 모양이라 단조로워서"),
    ("2026-12-10", "글 가운데 한장요약 그림", "긴 글을 한 장으로 훑어볼 수 있게"),
]


def mannwhitney(a, b):
    """두 묶음의 순위 검정(양쪽, 정규 어림, 같은 값 보정). 글이 적으면 1."""
    n1, n2 = len(a), len(b)
    if n1 < 3 or n2 < 3:
        return 1.0
    allv = sorted([(v, 0) for v in a] + [(v, 1) for v in b])
    n, ranks, ties, i = n1 + n2, [0.0] * (n1 + n2), 0.0, 0
    while i < n:
        j = i
        while j + 1 < n and allv[j + 1][0] == allv[i][0]:
            j += 1
        for k in range(i, j + 1):
            ranks[k] = (i + j) / 2 + 1
        t = j - i + 1
        ties += t ** 3 - t
        i = j + 1
    r1 = sum(r for r, (_, g) in zip(ranks, allv) if g == 0)
    u = r1 - n1 * (n1 + 1) / 2
    mu = n1 * n2 / 2
    var = n1 * n2 / 12 * ((n + 1) - ties / (n * (n - 1)))
    if var <= 0:
        return 1.0
    z = (abs(u - mu) - 0.5) / var ** 0.5
    from math import erf, sqrt
    return round(max(0.0, min(1.0, 2 * (1 - 0.5 * (1 + erf(max(0.0, z) / sqrt(2)))))), 3)


def _med(xs):
    return round(median(xs), 1) if xs else None


def _toks(s):
    return {w for w in re.split(r"[^0-9A-Za-z가-힣]+", str(s or "").lower()) if len(w) >= 2}


class Lab:
    def __init__(self, blog):
        self.b = blog
        self._cache = (0.0, None)

    # ---------- 1. 자료 ----------
    def _today(self):
        from .blog import _now
        return _now().date()

    def _state(self):
        s = self.b.db.get_setting(KEY) or {}
        return {"at": s.get("at") or "", "hints": dict(s.get("hints") or {}), "off": list(s.get("off") or []), "hist": list(s.get("hist") or []),
                "topics": dict(s.get("topics") or {}), "topic_off": list(s.get("topic_off") or [])}

    def _save(self, s):
        s["hist"] = s["hist"][:60]
        self.b.db.set_setting(KEY, s)
        self._cache = (0.0, None)

    def samples(self):
        """네이버에 올린 내 글(최근 WINDOW_D일): 특징과 올린 지 1·3·7·14일째 조회수(그 날짜에 적어 둔 값이 있을 때만)."""
        from .blog_grade import kw_tokens
        from . import blog_prompts as PR
        from . import blog_thumbs as BT
        from .blog_own import SOURCE as OWN
        today = self._today()
        since = (today - timedelta(days=WINDOW_D)).isoformat()
        snap = {}
        for r in self.b.db.q("SELECT day, log_no, views, cat FROM bl_nstat WHERE day >= ? ORDER BY day", ((today - timedelta(days=WINDOW_D + 20)).isoformat(),)):
            snap.setdefault(r["log_no"], []).append((r["day"], int(r["views"] or 0), r["cat"] or ""))
        cmap = self.b.db.get_setting("blog_cover_concept") or {}
        sheets = self.b.db.get_setting("blog_sheet_ai") or {}
        try:
            from .blog_concept import CONCEPTS
        except ImportError:
            CONCEPTS = {}
        out = []
        for p in self.b.db.q("""SELECT p.id, p.issue_id, p.research, p.title, p.keyword, p.naver, i.category, i.angle, i.link, i.source, i.triage
                                FROM bl_posts p LEFT JOIN bl_issues i ON i.id=p.issue_id WHERE p.naver LIKE '%"posted"%'"""):
            try:
                nv = json.loads(p["naver"] or "null") or {}
                at = datetime.fromisoformat(str(nv.get("posted") or ""))
            except ValueError:
                continue
            m = re.search(r"(\d{9,})", str(nv.get("url") or ""))
            if not m or at.date().isoformat() < since:
                continue
            rows = snap.get(m.group(1)) or []

            def v_at(d, rows=rows, day0=at.date()):
                cut = (day0 + timedelta(days=d)).isoformat()
                lim = (day0 + timedelta(days=d + 2)).isoformat()       # 그날 못 읽었으면 이틀 뒤까지만 대신 쓴다(더 늦은 값은 부풀려지므로 버림)
                return next((v for day, v, _ in rows if cut <= day <= lim), None)
            title = str(nv.get("title") or p["title"] or "").strip()
            toks = kw_tokens(p["keyword"])
            link, src = str(p["link"] or ""), str(p["source"] or "")
            try:
                own = (json.loads(p["triage"] or "{}") or {}).get("own") or {}
            except ValueError:
                own = {}
            kind = ("가게 비교" if own.get("kind") == "compare" or link.startswith("team:compare")
                    else "흐름·증권" if p["angle"] == PR.EXPLAIN_ANGLE or link.startswith("team:stock")
                    else "요즘 이야기" if p["angle"] == PR.TREND_ANGLE
                    else "내 자료" if src == OWN else "정보 정리")
            body = len(re.sub(r"\s+", "", " ".join(map(str, list(nv.get("intro") or []) + [x for sec in nv.get("sections") or [] for x in (sec.get("lines") or [])]
                                                         + [str(q.get("a") or "") for q in nv.get("faq") or [] if isinstance(q, dict)]))))
            sh = sheets.get(str(p["id"])) if isinstance(sheets, dict) else None
            ck = cmap.get(str(p["id"]))
            now = rows[-1][1] if rows else None
            wk = (today - timedelta(days=7)).isoformat()
            old = next((v for day, v, _ in reversed(rows) if day <= wk), None)
            out.append({
                "pid": p["id"], "title": title, "keyword": p["keyword"] or "", "url": nv.get("url"), "posted": at.isoformat(timespec="minutes"), "age": (today - at.date()).days,
                "catkey": p["category"] or "", "v1": v_at(1), "v3": v_at(3), "v7": v_at(7), "v14": v_at(14), "now": now,
                "d7": (now - old) if now is not None and old is not None else (now if now is not None and (today - at.date()).days <= 7 else None),
                "f": {"tfront": ("앞쪽에 있음" if all(t in title[:15] for t in toks[:2]) else "뒤쪽·없음") if toks else None,
                      "tnum": "숫자 있음" if re.search(r"\d", re.sub(r"20\d\d년?", "", title)) else "숫자 없음",
                      "tlen": "30자까지" if len(title) <= 30 else "31자 이상",
                      "tyear": "연도 있음" if re.search(r"20\d\d", title) else "연도 없음",
                      "body": ("3,000자 이상" if body >= 3000 else "3,000자 미만") if body else None,
                      "concept": (CONCEPTS.get(ck) or {}).get("name"),
                      "tmpl": TMPL[BT.pick(p["id"])] if BT.pick(p["id"]) < len(TMPL) else None,
                      "sheet": "fish.audio 그림" if sh and sh.get("file") and not sh.get("off") else "앱이 그린 것",
                      "cat": (rows[-1][2] if rows else "") or None,
                      "kind": kind,
                      "region": self.b.food_region(p) if kind == "가게 비교" else None,
                      "slot": SLOT[0 if at.hour < 12 else 1 if at.hour < 18 else 2],
                      "wday": "주말" if at.weekday() >= 5 else "평일"}})
        out.sort(key=lambda x: x["posted"])
        return out

    # ---------- 2. 판정 ----------
    @staticmethod
    def metric(rows):
        n7, n3 = sum(1 for r in rows if r["v7"] is not None), sum(1 for r in rows if r["v3"] is not None)
        if n7 >= MIN_BASE:
            return {"key": "v7", "name": "올린 지 7일 조회", "n": n7, "early": False}
        if n3 >= MIN_BASE:
            return {"key": "v3", "name": "올린 지 3일 조회", "n": n3, "early": True}
        return {"key": None, "name": "올린 지 7일 조회", "n": n7, "early": False}

    def factor(self, key, rows, mk):
        """특징 하나의 판정: 묶음별 편수·가운데 값·평균, 가장 높은 묶음과 나머지를 견준 배수·p·등급."""
        g = {}
        for r in rows:
            lab, v = r["f"].get(key), r.get(mk) if mk else None
            if lab is not None and v is not None:
                g.setdefault(lab, []).append(v)
        groups = sorted(({"label": k, "n": len(v), "med": _med(v), "avg": round(sum(v) / len(v), 1)} for k, v in g.items()), key=lambda x: (-(x["med"] or 0), -x["n"]))
        out = {"groups": groups, "level": "wait", "best": None, "ratio": None, "p": None, "text": "", "need": None}
        ok = [x for x in groups if x["n"] >= MIN_G]
        if not mk:
            out["text"] = "견줄 조회수가 아직 없어요."
            return out
        if len(groups) < 2 or not ok:
            out["text"] = "묶음이 둘 이상 되고 묶음마다 4편은 모여야 견줘요."
            out["need"] = MIN_G
            return out
        best = ok[0]
        rest = [v for k, vs in g.items() if k != best["label"] for v in vs]
        if len(rest) < MIN_G:
            out["text"] = f"견줄 다른 묶음이 {len(rest)}편뿐이에요({MIN_G}편 필요)."
            out["need"] = MIN_G
            return out
        mb, mr = median(g[best["label"]]), median(rest)
        ratio = round((mb + 1) / (mr + 1), 2)
        p = mannwhitney(g[best["label"]], rest)
        firm = ratio >= RATIO and best["n"] >= FIRM_G and len(rest) >= FIRM_G and p < FIRM_P
        out.update(best=best["label"], ratio=ratio, p=p, rest_n=len(rest), rest_med=_med(rest),
                   level="firm" if firm else "hint" if ratio >= RATIO else "flat")
        if out["level"] == "flat":
            out["text"] = f"묶음끼리 가운데 값 차이가 {ratio}배로 작아요({best['n']}편·{len(rest)}편)."
        else:
            out["text"] = (f"'{best['label']}' 글이 나머지보다 {ratio}배(가운데 값 {_med(g[best['label']])}회 · 나머지 {_med(rest)}회, {best['n']}편·{len(rest)}편)."
                           + ("" if firm else f" 아직 참고 수준이에요(뚜렷 = 묶음마다 {FIRM_G}편 이상, 지금 {best['n']}·{len(rest)}편)."))
        return out

    def analyze(self, rows=None):
        rows = self.samples() if rows is None else rows
        m = self.metric(rows)
        fs = []
        for key, name, lever, what in FACTORS:
            f = self.factor(key, rows, m["key"])
            f.update(key=key, name=name, lever=lever, lever_text=LEVER[lever], what=what, level_text=LEVEL[f["level"]])
            fs.append(f)
        return rows, m, fs

    # ---------- 3. 반영 ----------
    def learn_block(self):
        """글 요청문에 붙는 '통계에서 배운 점'. 없으면 빈 글."""
        h = [v["text"] for v in self._state()["hints"].values() if v.get("text")][:HINT_MAX]
        if not h:
            return ""
        return ("\n■ 내 블로그 통계에서 배운 점(참고)\n위의 사실·글투·금지 규칙이 먼저입니다. 그 범위 안에서 아래를 따릅니다.\n"
                + "\n".join("- " + x for x in h) + "\n")

    def pick_block(self):
        """선별 요청문에 붙는 갈래 성과(네이버 조회). 두 갈래 이상이 MIN_G편씩 모였을 때만."""
        rows = self.samples()
        mk = self.metric(rows)
        if not mk["key"]:
            return ""
        g = {}
        for r in rows:
            if r["catkey"] and r.get(mk["key"]) is not None:
                g.setdefault(r["catkey"], []).append(r[mk["key"]])
        ok = sorted(((k, v) for k, v in g.items() if len(v) >= MIN_G), key=lambda x: -median(x[1]))
        if len(ok) < 2:
            return ""
        return (f"\n[내 블로그 네이버 조회] 갈래(category)별 글 한 편의 {mk['name']} 가운데 값입니다. 점수가 비슷할 때만 참고해 조회가 높은 갈래를 고르세요(기준을 낮추는 이유는 아닙니다).\n"
                + "\n".join(f"- {k}: 글 {len(v)}편, 가운데 값 {_med(v)}회" for k, v in ok) + "\n")

    # ---------- 카테고리도 스스로 고친다(v7.56, 2026-12-11 사용자: "카테고리 분류도 블로그 활성화 목적에 부합하는 방향으로 지속 자체 개선") ----------
    def topic_of(self, keyword, title=""):
        """이 글이 들어갈 주제 하위 카테고리 이름(점검이 만들어 둔 것 가운데, 키워드·제목에 그 말이 있으면). 없으면 None."""
        text = f"{keyword or ''} {title or ''}"
        return next((t for t in self._state()["topics"] if t in text), None)

    def topic_names(self):
        return set(self._state()["topics"])

    def cats(self, rows=None):
        """카테고리별 성과와 주제 카테고리 후보. 후보 = 같은 주제어(키워드 낱말)의 글이 TOPIC_MIN편 이상이고 그 묶음의 가운데 조회가 같은 상위 카테고리 가운데 값 이상."""
        from .blog import GENERIC, NAVER_MENU, NAVER_SUBS, SIDO
        rows = self.samples() if rows is None else rows
        mk = self.metric(rows)["key"]
        tot7 = sum(r["d7"] or 0 for r in rows) or 0
        g = {}
        for r in rows:
            g.setdefault(r["f"].get("cat") or "분류 없음", []).append(r)
        table = sorted(({"name": k, "n": len(v), "med": _med([x[mk] for x in v if mk and x.get(mk) is not None]),
                         "d7": sum(x["d7"] or 0 for x in v), "share": round(sum(x["d7"] or 0 for x in v) / tot7 * 100) if tot7 else None,
                         "thin": len(v) <= 2 and min(x["age"] for x in v) >= 30} for k, v in g.items()), key=lambda x: (-(x["d7"] or 0), -x["n"]))
        s = self._state()
        top_of = lambda key: next((n for n, _, keys in NAVER_MENU if key in keys), NAVER_MENU[-1][0])      # noqa: E731
        taken = {n for n, _, _ in NAVER_MENU} | set(NAVER_SUBS.values()) | set(s["topics"]) | set(s["topic_off"])
        by_top, tok = {}, {}
        for r in rows:
            if r["f"].get("kind") == "가게 비교" or not r["catkey"]:
                continue                                    # 맛집은 지역으로 나눈다
            top = top_of(r["catkey"])
            if mk and r.get(mk) is not None:
                by_top.setdefault(top, []).append(r[mk])
            for t in {w for w in re.split(r"[^0-9A-Za-z가-힣]+", r["keyword"]) if len(w) >= 2 and not re.search(r"\d", w)
                      and w not in GENERIC and w not in TOPIC_STOP and w not in SIDO}:
                tok.setdefault((top, t), []).append(r)
        cand = []
        for (top, t), rs in tok.items():
            vals = [x[mk] for x in rs if mk and x.get(mk) is not None]
            if len(rs) < TOPIC_MIN or t in taken or any(t in n or n in t for n in taken) or len(vals) < TOPIC_MIN or not by_top.get(top):
                continue
            if median(vals) >= median(by_top[top]):
                cand.append({"name": t, "top": top, "n": len(rs), "med": _med(vals), "base": _med(by_top[top])})
        cand.sort(key=lambda x: (-x["n"], -(x["med"] or 0)))
        return {"table": table, "cand": cand, "topics": [dict(v, name=k) for k, v in s["topics"].items()], "off": s["topic_off"], "metric": mk}

    def topic_off(self, name, on=False):
        """사람이 주제 카테고리 하나를 끈다(그 뒤 글은 원래 카테고리로, 점검이 다시 만들지 않는다). 네이버에 이미 만든 카테고리는 지우지 않는다."""
        s = self._state()
        name = str(name or "")
        if on:
            s["topic_off"] = [x for x in s["topic_off"] if x != name]
        elif name in s["topics"] or name:
            t = s["topics"].pop(name, None)
            if name not in s["topic_off"]:
                s["topic_off"].append(name)
            if t:
                s["hist"].insert(0, {"at": self._today().isoformat(), "kind": "cat", "text": f"주제 카테고리 '{name}'을 껐어요(새 글은 원래 카테고리로)", "why": "사람이 끔"})
        self._save(s)
        return self.view(fresh=True)

    def food_plan(self, rows=None):
        """맛집 글의 지역별 조회: [{region, n, med}] (조회 자료가 있는 글만, 가운데 값 높은 순)와 더 자주 고를 지역.
        잘 되는 지역 = 글이 FOOD_MIN편 이상이고 가운데 값이 전체 맛집 글 가운데 값보다 높은 곳. 두 지역 이상 견줄 수 있을 때만 낸다."""
        rows = self.samples() if rows is None else rows
        mk = self.metric(rows)["key"]
        food = [r for r in rows if r["f"].get("region")]
        cnt = {}
        for r in food:
            cnt[r["f"]["region"]] = cnt.get(r["f"]["region"], 0) + 1
        g = {}
        for r in food:
            if mk and r.get(mk) is not None:
                g.setdefault(r["f"]["region"], []).append(r[mk])
        stat = sorted(({"region": k, "n": len(v), "med": _med(v)} for k, v in g.items()), key=lambda x: (-x["med"], -x["n"]))
        ok = [x for x in stat if x["n"] >= FOOD_MIN]
        allv = [v for vs in g.values() for v in vs]
        top = [x["region"] for x in ok if x["med"] > median(allv)][:FOOD_TOP] if len(ok) >= 2 else []
        return {"metric": mk, "count": cnt, "stat": stat, "top": top}

    def food_block(self):
        """조사팀 맛집 글감 요청문에 붙는 지역 안내. 견줄 자료가 없으면 지금까지 쓴 지역만 알려 고루 고르게 한다."""
        fp = self.food_plan()
        if not fp["count"]:
            return ""
        used = ", ".join(f"{k} {n}편" for k, n in sorted(fp["count"].items(), key=lambda x: -x[1]))
        if not fp["top"]:
            return (f"[내 블로그 맛집 글 지역] 지금까지 쓴 시·도: {used}. 지역별 조회를 견줄 만큼 글이 모이지 않았다. 같은 시·도에 몰리지 않게 고루 고른다"
                    f"(시·도마다 글이 {FOOD_MIN}편은 있어야 견줄 수 있다).\n\n")
        name = {"v7": "7일", "v3": "3일"}.get(fp["metric"], "")
        lines = "\n".join(f"- {x['region']}: 글 {x['n']}편, 올린 지 {name} 조회 가운데 값 {x['med']}회" for x in fp["stat"])
        return (f"[내 블로그 맛집 글 지역별 조회] 아래 안내가 '지역을 고루 섞는다'보다 먼저다.\n{lines}\n"
                f"- 조회가 높은 시·도: {', '.join(fp['top'])}. 이번에 고르는 글감의 절반 이상은 이 시·도 안에서 고른다(동·역·상권과 업종은 이미 다룬 것과 겹치지 않게 바꾼다).\n"
                f"- 나머지는 아직 안 써 봤거나 글이 {FOOD_MIN}편이 안 되는 시·도에서 고른다(새 지역도 계속 시험해야 견줄 수 있다). 글감이 1개뿐이면 세 번에 한 번은 새 지역.\n\n")

    def due(self):
        at = self._state()["at"]
        try:
            return not at or date.fromisoformat(at[:10]) + timedelta(days=REVIEW_D) <= self._today()
        except ValueError:
            return True

    def review(self, auto=False):
        """정기 점검: 컨셉 비중과 배운 점을 고치고 이력에 남긴다. 처음 한 번은 기준선만 적는다."""
        s = self._state()
        first = not s["at"]
        today = self._today().isoformat()
        rows, m, fs = self.analyze()
        notes, changed = [], 0
        try:
            cv = self.b.concept.review(quiet=True)
            cn = (cv.get("last") or {}).get("note") or ""
            if cn:
                notes.append("대표 그림 컨셉: " + cn)
                changed += 0 if "그대로" in cn else 1
        except Exception as e:
            notes.append(f"대표 그림 컨셉 점검을 못 했어요({str(e)[:60]})")
        by = {f["key"]: f for f in fs}
        for key, h in list(s["hints"].items()):           # 뒤집혔거나 차이가 사라진 배운 점은 뺀다
            f = by.get(key)
            if f and (f["level"] == "flat" or (f["level"] in ("hint", "firm") and f["best"] != h.get("label"))):
                s["hints"].pop(key)
                s["hist"].insert(0, {"at": today, "kind": "hint_off", "text": f"요청문에서 뺌: {h.get('text')}", "why": f["text"]})
                changed += 1
        for f in sorted((f for f in fs if f["level"] == "firm" and f["lever"] == "hint"), key=lambda f: -(f["ratio"] or 0)):
            text = (HINTS.get(f["key"]) or {}).get(f["best"])
            if not text or f["key"] in s["off"] or f["key"] in s["hints"] or len(s["hints"]) >= HINT_MAX:
                continue
            s["hints"][f["key"]] = {"label": f["best"], "text": text, "since": today, "basis": f["text"]}
            s["hist"].insert(0, {"at": today, "kind": "hint_on", "text": f"요청문에 넣음: {text}", "why": f["text"]})
            changed += 1
        try:                                               # 카테고리: 잘 되는 주제가 뭉쳐 있으면 그 주제의 하위 카테고리를 만든다(다음 그 주제 글이 올라갈 때 네이버에 생긴다)
            self._save(s)
            cs = self.cats(rows)
            for c in cs["cand"][:TOPIC_NEW]:
                if len(s["topics"]) >= TOPIC_MAX:
                    break
                why = f"'{c['name']}' 글 {c['n']}편, {m['name']} 가운데 값 {c['med']}회(같은 상위 카테고리 {c['base']}회)"
                s["topics"][c["name"]] = {"top": c["top"], "since": today, "basis": why}
                s["hist"].insert(0, {"at": today, "kind": "cat", "text": f"'{c['top']}' 아래 주제 카테고리 '{c['name']}'을 두기로 함(다음 그 주제 글부터)", "why": why})
                notes.append(f"카테고리: '{c['name']}' 주제를 따로 나눔")
                changed += 1
        except Exception as e:      # noqa: BLE001
            notes.append(f"카테고리 점검을 못 했어요({str(e)[:60]})")
        seen = sum(1 for f in fs if f["level"] != "wait")
        found = [f for f in fs if f["level"] in ("hint", "firm")]
        head = ("처음 기록(기준선)" if first else "정기 점검") + f": 올린 글 {len(rows)}편, 견준 특징 {seen}/{len(fs)}개"
        if found:
            head += ", 차이가 보인 것 " + " · ".join(f"{f['name']}({f['level_text']})" for f in found[:4])
        s["hist"].insert(0, {"at": today, "kind": "review", "text": head, "changed": changed, "seen": seen, "metric": m["key"], "why": " / ".join(notes) or ("지표: " + m["name"] if m["key"] else "견줄 조회수가 아직 모이지 않았어요")})
        s["at"] = today
        self._save(s)
        if auto and not first:
            self.b.notify(head + (f". 바꾼 것 {changed}건" if changed else ". 바꾼 것 없음"), "블로그 2주 점검", key="lab-" + today, link="#blog/lab")
        return self.view()

    def hint_off(self, key, on=False):
        """사람이 배운 점 하나를 끈다(다시 켜기 전에는 자동으로 다시 넣지 않는다)."""
        s = self._state()
        key = str(key or "")
        if key not in HINTS:
            raise ValueError("없는 항목이에요")
        today = self._today().isoformat()
        if on:
            s["off"] = [k for k in s["off"] if k != key]
        else:
            h = s["hints"].pop(key, None)
            if key not in s["off"]:
                s["off"].append(key)
            if h:
                s["hist"].insert(0, {"at": today, "kind": "hint_off", "text": f"요청문에서 뺌: {h.get('text')}", "why": "사람이 끔"})
        self._save(s)
        return self.view()

    # ---------- 제안(사람이 눌러야 글감이 된다) ----------
    def _issue_links(self):
        return {r["link"] for r in self.b.db.q("SELECT link FROM bl_issues WHERE source=? AND status NOT IN ('rejected')", (SOURCE,))}

    def queries(self, rows=None):
        """최근 Q_DAYS일 네이버 검색으로 Q_MIN번 이상 들어온 말. 그 말을 직접 다룬 글이 있는지 함께."""
        from .blog import norm_key
        rows = self.samples() if rows is None else rows
        since = (self._today() - timedelta(days=Q_DAYS)).isoformat()
        agg = {}
        for r in self.b.db.q("SELECT data FROM bl_nday WHERE day >= ?", (since,)):
            try:
                for x in (json.loads(r["data"]) or {}).get("q") or []:
                    q = str(x.get("q") or "").strip()
                    if len(q) >= 2 and q != "기타":
                        agg[q] = agg.get(q, 0) + int(x.get("cv") or 0)
            except (ValueError, TypeError):
                continue
        have, out = self._issue_links(), []
        posts = [(r, _toks(r["title"] + " " + r["keyword"]), re.sub(r"\s+", "", (r["title"] + r["keyword"]).lower())) for r in rows]

        def hit(t, pt):                       # 숫자만인 낱말은 똑같을 때만 맞는 것으로(10 ↔ 10,700원 같은 엉뚱한 짝을 막는다)
            if t.isdigit():
                return t in pt
            return any(not w.isdigit() and (t in w or w in t) for w in pt)
        for q, cv in sorted(agg.items(), key=lambda x: (-x[1], x[0])):
            if cv < Q_MIN:
                continue
            qt, flat = _toks(q), re.sub(r"\s+", "", q.lower())
            tot = sum(len(t) for t in qt) or 1
            best, score = None, 0.0
            for r, pt, pflat in posts:
                sc = 1.0 if flat in pflat else sum(len(t) for t in qt if hit(t, pt)) / tot      # 낱말 길이로 무게를 준 겹침
                if sc > score:
                    best, score = r, sc
            out.append({"q": q, "cv": cv, "covered": score >= Q_COVER, "post": {"pid": best["pid"], "title": best["title"]} if best and score >= 0.4 else None,
                        "added": "lab:q:" + norm_key(q) in have})
        return out

    def refresh(self, rows=None):
        """올린 지 REFRESH_D일 지났고 지금도 읽히는 글(최근 7일 조회 REFRESH_MIN회 이상, 많은 순). 새 기준으로 다시 쓸 후보."""
        rows = self.samples() if rows is None else rows
        old = [r for r in rows if r["age"] >= REFRESH_D and (r["d7"] or 0) >= REFRESH_MIN]      # 새 글은 늘 요즘 조회가 많으니 오래된 글끼리만 본다
        if not old:
            return []
        have = self._issue_links()
        out = [{"pid": r["pid"], "title": r["title"], "age": r["age"], "d7": r["d7"], "now": r["now"], "year": bool(re.search(r"20\d\d", r["title"])),
                "added": f"lab:refresh:{r['pid']}" in have} for r in old]
        return sorted(out, key=lambda x: (-x["d7"], -x["age"]))[:8]

    def add_topic(self, kind, q=None, pid=None):
        """제안을 글감(채택 후보)으로 올린다. 사람이 누를 때만."""
        from .blog import _iso, norm_key
        rows = self.samples()
        if kind == "q":
            q = re.sub(r"\s+", " ", str(q or "")).strip()[:60]
            hit = next((x for x in self.queries(rows) if x["q"] == q), None)
            if not hit:
                raise ValueError("최근 유입 검색어에 없는 말이에요")
            link, title, keyword = "lab:q:" + norm_key(q), q, q
            near = next((r for r in rows if hit["post"] and r["pid"] == hit["post"]["pid"]), None)
            cat = (near or {}).get("catkey") or "other"
            summary = (f"내 블로그에 '{q}' 검색으로 들어온 사람이 있었습니다(최근 {Q_DAYS}일 {hit['cv']}회)."
                       + (f" 지금은 '{near['title']}' 글이 그 검색을 받고 있지만 이 검색어를 직접 다루지는 않습니다." if near else "")
                       + " 이 검색어로 찾는 사람이 알고 싶은 것을 답하는 글을 새로 씁니다.")
            reason, tri = "유입 검색어", {"lab": {"kind": "q", "near": (near or {}).get("pid")}}
        elif kind == "refresh":
            old = next((r for r in rows if r["pid"] == int(pid or 0)), None)
            if not old or old["age"] < REFRESH_D:
                raise ValueError(f"올린 지 {REFRESH_D}일 지난 글만 다시 쓸 수 있어요")
            link, title, keyword = f"lab:refresh:{old['pid']}", old["title"], old["keyword"] or old["title"]
            cat = old["catkey"] or "other"
            summary = (f"이전 글: \"{old['title']}\" ({old['posted'][:10]} 발행, {old.get('url') or ''}). "
                       f"올린 지 {old['age']}일이 지났고 요즘도 읽힙니다(최근 7일 {old['d7']}회). 지금 기준으로 새 글을 씁니다.")
            reason, tri = "새 기준으로 다시 쓰기", {"lab": {"kind": "refresh", "pid": old["pid"]}}
        else:
            raise ValueError("없는 종류예요")
        if self.b.db.one("SELECT id FROM bl_issues WHERE link=? AND status NOT IN ('rejected')", (link,)):
            raise ValueError("이미 글감으로 올렸어요")
        iid = self.b.db.x("""INSERT INTO bl_issues(source,title,link,summary,traffic,related,nkey,pub_at,fetched,status,reason,category,angle,keyword,title_s,score,triage)
                             VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                          (SOURCE, title, link, summary, "", "[]", norm_key(title), None, _iso(), "accepted", reason, cat, "", keyword, title, 90,
                           json.dumps(tri, ensure_ascii=False)))
        self._cache = (0.0, None)
        return {"ok": True, "issue": iid, "msg": "글감으로 올렸어요. 다음 글쓰기 때 먼저 써요"}

    def topic_block(self, iss):
        """개선 현황에서 올린 글감의 요청문 꼬리(없으면 빈 글)."""
        link = str(dict(iss).get("link") or "")
        if dict(iss).get("source") != SOURCE:
            return ""
        if link.startswith("lab:refresh:"):
            return ("\n■ 새 기준으로 다시 쓰는 글\n" + str(dict(iss).get("summary") or "") + "\n"
                    "- 이전 글을 고치는 것이 아니라 새 글 한 편입니다. 이전 글의 문장을 되풀이하지 않고 처음부터 새로 씁니다.\n"
                    "- 1단계에서 지금 기준의 공식 자료를 새로 확인합니다. 이전 글 뒤에 바뀐 금액·날짜·대상·절차가 있으면 첫 구역에서 \"무엇이 바뀌었나\"부터 답합니다.\n"
                    "- 바뀐 것이 확인되지 않으면 바뀌었다고 쓰지 않습니다. 확인된 것이 3개 미만이면 sufficient 를 false 로 합니다.\n"
                    "- 제목에는 지금 적용되는 연도·기준을 넣어 이전 글과 구별되게 합니다.\n")
        if link.startswith("lab:q:"):
            return ("\n■ 유입 검색어에서 나온 글감\n" + str(dict(iss).get("summary") or "") + "\n"
                    "- 이 검색어를 넣은 사람이 가장 먼저 알고 싶은 것 하나를 intro 첫 줄에서 답합니다.\n"
                    "- 검색어가 가리키는 대상이 분명하지 않거나 공식 자료로 확인되는 사실이 3개 미만이면 sufficient 를 false 로 합니다.\n")
        return ""

    # ---------- 4. 화면 ----------
    def view(self, fresh=False):
        if not fresh and self._cache[1] is not None and time.time() - self._cache[0] < 300:
            return self._cache[1]
        from .blog_concept import CONCEPTS
        s = self._state()
        today = self._today()
        rows, m, fs = self.analyze()
        n7 = sum(1 for r in rows if r["v7"] is not None)
        n3 = sum(1 for r in rows if r["v3"] is not None)
        days = sorted(date.fromisoformat(r["posted"][:10]) for r in rows)
        mk = m["key"]
        vals = [r[mk] for r in rows if mk and r.get(mk) is not None]
        nd = []
        for r in self.b.db.q("SELECT day, data FROM bl_nday WHERE day >= ? ORDER BY day", ((today - timedelta(days=15)).isoformat(),)):
            try:
                nd.append(dict(json.loads(r["data"]), day=r["day"]))
            except ValueError:
                continue
        wk = (today - timedelta(days=7)).isoformat()
        cur, prev = [x for x in nd if x["day"] > wk], [x for x in nd if x["day"] <= wk]
        ref_all = sum(r.get("cv", 0) for x in cur for r in x.get("ref") or [])
        ref_s = sum(r.get("cv", 0) for x in cur for r in x.get("ref") or [] if r.get("search"))
        base = {"posts": len(rows), "aged7": n7, "aged3": n3, "median": _med(vals), "d7": sum(x.get("cv", 0) for x in cur) if cur else None,
                "prev7": sum(x.get("cv", 0) for x in prev) if len(prev) >= 5 else None, "search": round(ref_s / ref_all * 100) if ref_all else None,
                "zero": sum(1 for r in rows if r["now"] == 0 and r["age"] >= 2),
                "rate": round(sum(1 for d in days if d > today - timedelta(days=7)) / 7, 1) if days else 0}
        try:
            nxt = (date.fromisoformat(s["at"][:10]) + timedelta(days=REVIEW_D)) if s["at"] else today
        except ValueError:
            nxt = today
        # 단계
        eta1 = (days[STAGE_N - 1] + timedelta(days=7)) if len(days) >= STAGE_N else None
        g = self.b.grade.model()
        auto_done = any(h.get("kind") in ("hint_on", "cat") or (h.get("kind") == "review" and h.get("changed")) for h in s["hist"])
        compared = any(h.get("kind") == "review" and h.get("metric") == "v7" and h.get("seen") for h in s["hist"])
        first_at = max(nxt, eta1) if eta1 else None
        stages = [
            {"key": "data", "name": "자료 쌓기", "done": n7 >= STAGE_N, "note": f"올린 지 7일 지난 글 {n7}/{STAGE_N}편",
             "when": None if n7 >= STAGE_N else (eta1.isoformat() if eta1 else None), "tag": "" if eta1 else "글이 모이면", "pct": min(100, round(n7 / STAGE_N * 100))},
            {"key": "first", "name": "첫 비교", "done": compared, "note": "정기 점검에서 특징별 7일 조회를 처음 견줘 기록해요",
             "when": None if compared or not first_at else first_at.isoformat(), "tag": ""},
            {"key": "auto", "name": "자동 반영 시작", "done": auto_done, "note": f"묶음마다 {FIRM_G}편 이상에서 차이가 뚜렷하면 요청문·컨셉 비중에 반영", "when": None, "tag": "뚜렷해지면"},
            {"key": "grade", "name": "채점 믿을 만함", "done": bool(g["trust"]), "note": f"내 글 {g['n']}/{g['need']}편" + (f" · 점수와 조회수가 맞는 정도 {g['rho']}" if g["rho"] is not None else ""),
             "when": None, "tag": f"{g['n']}/{g['need']}편"},
            {"key": "loop", "name": "2주마다 되풀이", "done": False, "note": "점검 → 반영 → 지켜보기 → 뒤집히면 되돌림", "when": None, "tag": "2주마다"},
        ]
        now_i = next((i for i, x in enumerate(stages) if not x["done"]), len(stages) - 1)
        for i, x in enumerate(stages):
            x["state"] = "done" if x["done"] else "now" if i == now_i else "next"
        # 앞으로
        plan = []
        if days:
            plan.append((days[0] + timedelta(days=7), "첫 글이 올린 지 7일이 돼요. 이때부터 7일 조회 자료가 날마다 쌓여요"))
            plan.append((days[0] + timedelta(days=REFRESH_D), f"첫 글이 올린 지 {REFRESH_D}일. '새 기준으로 다시 쓰기' 후보가 나오기 시작해요"))
        if len(days) >= MIN_BASE:
            plan.append((days[MIN_BASE - 1] + timedelta(days=7), f"7일 지난 글 {MIN_BASE}편. 특징별 첫 비교가 7일 조회 기준으로 바뀌어요"))
        if eta1:
            plan.append((eta1, f"7일 지난 글 {STAGE_N}편. 자료 쌓기 단계가 끝나요"))
        plan.append((nxt, "정기 점검: 대표 그림 컨셉 비중을 고치고, 뚜렷한 차이는 글 요청문에 넣어요"))
        plan.append((nxt + timedelta(days=REVIEW_D), "다음 정기 점검: 지난번에 넣은 것이 계속 맞는지 보고, 뒤집혔으면 빼요"))
        plan = [{"when": d.isoformat(), "text": t, "in": (d - today).days} for d, t in sorted(plan, key=lambda x: x[0]) if d >= today][:6]
        # 반영 중
        w = self.b.concept.plan()["weights"]
        applied = {"hints": [dict(v, key=k) for k, v in s["hints"].items()], "off": [{"key": k, "name": next((n for kk, n, _, _ in FACTORS if kk == k), k)} for k in s["off"]],
                   "weights": [{"name": c["name"], "w": round(w.get(k, 0) * 100)} for k, c in CONCEPTS.items()],
                   "pick": bool(self.pick_block()), "related": True, "food": self.food_plan(rows), "cats": self.cats(rows)}
        qs = self.queries(rows)
        rf = self.refresh(rows)
        hist = sorted(s["hist"] + [{"at": d, "kind": "manual", "text": t, "why": y} for d, t, y in MANUAL], key=lambda h: h.get("at") or "", reverse=True)[:30]
        out = {"at": s["at"], "next": nxt.isoformat(), "every": REVIEW_D, "today": today.isoformat(), "metric": m, "base": base, "stages": stages, "factors": fs,
               "applied": applied, "todo": {"queries": [x for x in qs if not x["covered"]][:8], "covered": sum(1 for x in qs if x["covered"]), "qn": len(qs),
                                            "refresh": rf, "refresh_from": (days[0] + timedelta(days=REFRESH_D)).isoformat() if days else None},
               "hist": hist, "plan": plan,
               "rules": {"min_g": MIN_G, "firm_g": FIRM_G, "ratio": RATIO, "p": FIRM_P, "window": WINDOW_D, "hint_max": HINT_MAX, "refresh_d": REFRESH_D, "min_base": MIN_BASE, "topic_min": TOPIC_MIN, "topic_max": TOPIC_MAX}}
        self._cache = (time.time(), out)
        return out

    def brief(self):
        """'오늘' 화면에 놓는 한 줄."""
        v = self.view()
        st = next((x for x in v["stages"] if x["state"] == "now"), v["stages"][-1])
        return {"stage": st["name"], "note": st["note"], "next": v["next"], "found": sum(1 for f in v["factors"] if f["level"] in ("hint", "firm")),
                "todo": len(v["todo"]["queries"]) + len([x for x in v["todo"]["refresh"] if not x["added"]])}
