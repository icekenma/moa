"""월 100만 원 로드맵(v7.20): 블로그 › 통계 › 목표.

사용자 요청(2026-12-10): "월수익 100만 원 파이프라인이 목표, 현실적으로 가장 빠른 방향으로 로드맵을 설계"한 것을
우석World 블로그 섹션에 단계별 체크리스트 + 월별 목표 대비 실적 화면으로 넣기.

- 수익원 넷(네이버 블로그 · 블로그스팟 · 리뷰·비교 글 · 크몽)과 2027년 6월까지의 달마다 목표는 아래 상수 한 곳.
- 실적은 사용자가 그 달 각 서비스 화면에서 본 금액을 직접 적는다(애드포스트·애드센스·쇼핑커넥트·쿠팡·크몽 수익을 읽어 오는 길은 없다).
- 네이버 조회수는 통계(bl_nday)에서 그대로 읽고, 여기서 낸 금액은 '어림'(조회 × RATE)이라고 화면에 적는다. 실적 칸을 어림으로 채우지 않는다.
- 숫자를 좋게 보이게 다듬지 않는다(목표를 실적에 맞춰 내리지 않는다). 목표·단계를 바꾸면 README에 남긴다.
"""
import json
from datetime import timedelta

GOAL = 1_000_000                 # 목표 월 수익(원)
RATE = 3.5                       # 조회 1회당 원(애드포스트 + 제휴, 2026-12-10 기본 시나리오 어림)
OLD_OK, OLD_BAD = 3.0, 2.0       # 예전 글 1편당 하루 조회: 이 이상이면 순항, 이 미만이면 점검

SOURCES = [   # 키, 이름, 무엇으로 버는지, 2027-06 목표(원)
    ("naver", "네이버 블로그", "애드포스트 + 쇼핑커넥트", 300_000),
    ("spot", "블로그스팟 '생활기준'", "애드센스 + 쿠팡", 250_000),
    ("review", "리뷰·비교 글", "구매 의도가 높은 글의 제휴 수익", 200_000),
    ("kmong", "크몽 PhotoGrader Pro", "판매 수익", 250_000),
]
SRC_KEYS = [k for k, *_ in SOURCES]

MONTHS = [    # 달, 월 수익 목표, 네이버 하루 평균 조회 목표
    ("2026-12", 0, 300),
    ("2027-01", 50_000, 700),
    ("2027-02", 100_000, 1_000),
    ("2027-03", 300_000, 1_500),
    ("2027-04", 500_000, 2_000),
    ("2027-05", 700_000, 2_500),
    ("2027-06", 1_000_000, 3_000),
]

STAGES = [    # 키, 이름, 기간(처음 달, 끝 달), 목표 한 줄, 할 일[(키, 글, 자동 확인)]
    ("s0", "기반 다지기", ("2026-12", "2026-12"), "수익이 나기 전에 깔아 둘 것",
     [("s0_jobs", "공무원 겸직허가가 필요한지 확인", None),
      ("s0_bc", "브랜드 커넥트 가입 → 스페이스 개설 → 쇼핑커넥트 활성화", None),
      ("s0_cp", "쿠팡파트너스 가입", None),
      ("s0_ap", "애드포스트 신청 조건 확인(개설 기간·글 수·방문자)", None),
      ("s0_note", "제휴 글 맨 위 대가성 문구 자동 삽입", None),
      ("s0_pace", "하루 발행을 5편 안팎으로 줄이고 품질 올리기", None),
      ("s0_auto", "1월 진천 출퇴근 전에 발행·통계가 손 안 대고 돌게 하기", None)]),
    ("s1", "네이버 하루 1,000회", ("2027-01", "2027-02"), "월 10만 원",
     [("s1_mix", "글 비율을 이슈형 70% · 리뷰·비교 30%로", None),
      ("s1_focus", "최근 글 10편 중 7편 이상을 한 카테고리로(블로그 지수)", None),
      ("s1_kmong", "크몽에 PhotoGrader Pro 등록", None),
      ("s1_old", "예전 글 1편당 하루 조회 3회 이상 유지", "old"),
      ("s1_1k", "네이버 하루 평균 조회 1,000회", "k1")]),
    ("s2", "채널 늘리기", ("2027-03", "2027-04"), "월 30~50만 원",
     [("s2_spot", "블로그스팟 연결", "blogger"),
      ("s2_ads", "블로그스팟 애드센스 승인", None),
      ("s2_cp", "쿠팡 링크는 블로그스팟에 집중", None),
      ("s2_top", "조회 상위 10% 글 다시 쓰기 + 상품 링크 보강", None),
      ("s2_clip", "네이버 클립(숏폼)으로 홈피드 유입 늘리기", None)]),
    ("s3", "수익 단가 올리기", ("2027-05", "2027-06"), "월 70~100만 원",
     [("s3_big", "가전·IT·카메라처럼 수수료가 큰 상품 비교 글 늘리기", None),
      ("s3_kmong", "크몽 후기가 쌓이면 가격 올리고 파생 상품(보정 프리셋 등) 더하기", None),
      ("s3_run", "자동화 점검만 하는 운영으로 넘어가기", None),
      ("s3_goal", "월 수익 100만 원", "goal")]),
]
ITEM_KEYS = {k for *_, items in STAGES for k, _, _ in items}
MAX_WON = 100_000_000            # 한 칸에 적을 수 있는 가장 큰 금액(오타 막기)


class Goal:
    def __init__(self, blog):
        self.b = blog

    # ---------- 저장 ----------
    def _st(self):
        d = self.b.db.get_setting("blog_goal") or {}
        return {"done": dict(d.get("done") or {}), "rev": dict(d.get("rev") or {})}

    def _save(self, d):
        self.b.db.set_setting("blog_goal", d)

    def check(self, key, done):
        if key not in ITEM_KEYS:
            raise ValueError("없는 항목이에요")
        if key in {k for *_, items in STAGES for k, _, au in items if au}:
            raise ValueError("이 항목은 앱이 숫자를 보고 체크해요")
        d = self._st()
        d["done"][key] = bool(done)
        self._save(d)
        return self.view()

    def set_rev(self, month, rev):
        if month not in {m for m, *_ in MONTHS}:
            raise ValueError("로드맵 기간(2026년 12월~2027년 6월) 안의 달만 적을 수 있어요")
        clean = {}
        for k, v in (rev or {}).items():
            if k not in SRC_KEYS:
                continue
            if v in (None, ""):
                continue
            try:
                n = int(float(str(v).replace(",", "").strip()))
            except ValueError:
                raise ValueError("금액은 숫자로 적어 주세요")
            if n < 0 or n > MAX_WON:
                raise ValueError("금액이 너무 커요. 원 단위로 적어 주세요")
            clean[k] = n
        d = self._st()
        if clean:
            d["rev"][month] = clean
        else:
            d["rev"].pop(month, None)
        self._save(d)
        return self.view()

    # ---------- 네이버 조회 ----------
    def _month_views(self):
        """달마다 {합계, 적힌 날 수, 하루 평균}. 네이버가 센 하루 조회(cv)만 쓴다."""
        out = {}
        for r in self.b.db.q("SELECT day, data FROM bl_nday WHERE day >= ? ORDER BY day", (MONTHS[0][0] + "-01",)):
            try:
                cv = json.loads(r["data"]).get("cv")
            except ValueError:
                continue
            if cv is None:
                continue
            m = out.setdefault(r["day"][:7], {"views": 0, "days": 0})
            m["views"] += int(cv)
            m["days"] += 1
        for m in out.values():
            m["avg"] = round(m["views"] / m["days"]) if m["days"] else 0
        return out

    def _old_per_post(self):
        """예전 글 1편당 하루 조회: 가장 최근의 다 끝난 날(없으면 오늘) 조회 중 그전에 올린 글 몫 ÷ 그날 전에 올린 글 수."""
        from .blog import _now
        try:
            s = self.b.stats.view()
        except Exception:      # 통계가 비어 있거나 읽기 실패 — 지표만 비운다
            return None
        daily = [x for x in (s.get("daily") or []) if x.get("new") is not None]
        if not daily:
            return None
        today = _now().strftime("%Y-%m-%d")
        done = [x for x in daily if x["day"] < today]
        x = (done or daily)[-1]
        n = sum(1 for p in s.get("posts") or [] if str(p.get("added") or "")[:10] and str(p.get("added"))[:10] < x["day"])
        if not n:
            return None
        old = max(0, x["views"] - x["new"])
        return {"day": x["day"], "views": old, "posts": n, "per": round(old / n, 1), "full": x["day"] < today}

    # ---------- 화면 ----------
    def view(self):
        from .blog import _now
        st, now = self._st(), _now()
        cur = now.strftime("%Y-%m")
        mv = self._month_views()
        months = []
        for m, won, views in MONTHS:
            rev = st["rev"].get(m) or {}
            v = mv.get(m) or {}
            months.append({"month": m, "goal": won, "goal_views": views, "rev": rev, "actual": sum(rev.values()) if rev else None,
                           "views": v.get("views"), "avg": v.get("avg"), "days": v.get("days", 0),
                           "guess": round(v["views"] * RATE) if v.get("views") else None, "now": m == cur, "past": m < cur})
        stage_now = next((s[0] for s in STAGES if s[2][0] <= cur <= s[2][1]), STAGES[0][0] if cur < STAGES[0][2][0] else STAGES[-1][0])
        old = self._old_per_post()
        this = next((x for x in months if x["now"]), None)
        auto = {"blogger": bool(self.b.blogger_ready()), "old": bool(old and old["full"] and old["per"] >= OLD_OK),
                "k1": any((x["avg"] or 0) >= 1000 and x["days"] >= 7 for x in months),
                "goal": any((x["actual"] or 0) >= GOAL for x in months)}
        stages = []
        for key, name, (a, b), aim, items in STAGES:
            rows = [{"key": k, "text": t, "auto": bool(au), "done": auto[au] if au else bool(st["done"].get(k))} for k, t, au in items]
            stages.append({"key": key, "name": name, "from": a, "to": b, "aim": aim, "items": rows, "done": sum(r["done"] for r in rows),
                           "now": key == stage_now, "past": b < cur})
        last_rev = next((x for x in reversed(months) if x["actual"] is not None), None)
        return {"goal": GOAL, "rate": RATE, "old_ok": OLD_OK, "old_bad": OLD_BAD, "today": now.strftime("%Y-%m-%d"),
                "sources": [{"key": k, "name": n, "how": h, "goal": g, "now": ((this or {}).get("rev") or {}).get(k)} for k, n, h, g in SOURCES],
                "months": months, "stages": stages, "stage": stage_now, "old": old, "this": this, "last_rev": last_rev,
                "left_days": (now.replace(day=28) + timedelta(days=4)).replace(day=1).toordinal() - now.toordinal()}
