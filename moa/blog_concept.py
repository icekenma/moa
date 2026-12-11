"""대표 그림 컨셉 돌려 쓰기와 2주 점검(v7.46, 2026-12-11 사용자: "대표이미지 컨셉을 여러 버전으로 써 가면서
2주에 한 번 정도 점검(컨셉별 조회수) 하면서 조회수 도움 되는 컨셉으로 개선하는 방식으로 운영하고 싶어").

- 모든 컨셉에서 수달이 주인공이다(참조 그림 그대로). 컨셉은 그림 풍과 구도만 다르다.
- 글마다 처음 대표 그림 설명을 만들 때 컨셉 하나를 비중대로 뽑아 적어 둔다(같은 글은 늘 같은 컨셉).
- 2주마다: 네이버에 올린 지 7일 지난 글의 '7일 조회수'를 컨셉별로 모아 비교한다.
  컨셉마다 3편 이상 모인 것끼리만 견준다. 1등은 비중을 키우고, 뒤처진 컨셉도 최소 8%는 남겨 계속 견준다(한 번 운으로 지우지 않게).
- 같은 표에 대표 그림 템플릿(글자 얹는 틀 5종)별 7일 조회수도 함께 보여 준다(참고용).
- 조회수는 글감·시기 영향이 훨씬 크다: 점검은 컨셉 비중만 바꾸고 글 승인·발행 규칙에는 손대지 않는다.
"""
import json
import random
import re
from datetime import date, timedelta

REVIEW_D, AGE_D, MIN_N, FLOOR, BEST_X, KEEP = 14, 7, 3, 0.08, 1.5, 800

CONCEPTS = {
    "figure": {"name": "도자기 피규어 사진",
               "style": "반짝이는 도자기 피규어처럼 만들어 실제로 찍은 고급 사진처럼 사실적으로. 위쪽 배경은 밝고 따뜻한 햇살 조명(어둡거나 침침한 실내 아님), 얕은 심도."},
    "anim": {"name": "3D 애니메이션",
             "style": "둥글고 폭신한 질감의 밝은 3D 애니메이션 영화 한 장면처럼. 화사한 파스텔 배경과 부드럽고 밝은 조명."},
    "flat": {"name": "플랫 일러스트",
             "style": "굵은 외곽선과 선명한 단색을 쓴 깔끔한 플랫 일러스트(스티커 느낌). 배경은 밝은 단색에 단순한 도형 몇 개."},
    "react": {"name": "리액션 클로즈업",
              "style": "수달의 얼굴과 상반신을 크게 잡은 클로즈업. 깜짝 놀라 눈을 크게 뜨고 입을 벌리거나 엄지를 치켜든 과장된 반응, 주제 사물은 손에 들거나 옆에 작게. 밝은 단색 배경, 선명한 조명."},
    "mini": {"name": "미니어처 실사",
             "style": "주제 사물을 크게 찍은 밝은 실사 사진 속에 작은 수달 피규어가 사물 옆에서 신나게 가리키는 장면(사물이 크게, 수달은 작게). 밝은 자연광."},
}


TMPL_NAMES = ("밤하늘 금색", "흰 카드", "색 띠", "왼쪽 정렬", "포스터 테두리")   # blog_thumbs.NAMES 차례 그대로


def _median(xs):
    s = sorted(xs)
    n = len(s)
    return (s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2) if n else 0


class Concepts:
    def __init__(self, blog):
        self.b = blog

    # ---------- 고르기 ----------
    def plan(self):
        p = self.b.db.get_setting("blog_cover_plan") or {}
        w = {k: float((p.get("weights") or {}).get(k, 0) or 0) for k in CONCEPTS}
        if sum(w.values()) <= 0:
            w = {k: 1 / len(CONCEPTS) for k in CONCEPTS}
        return {"weights": w, "at": p.get("at") or "", "hist": p.get("hist") or []}

    def of(self, pid):
        """이 글의 컨셉(처음이면 비중대로 뽑아 적어 둔다)."""
        m = self.b.db.get_setting("blog_cover_concept") or {}
        k = m.get(str(pid))
        if k in CONCEPTS:
            return k
        w = self.plan()["weights"]
        k = random.Random(f"cover-{pid}-{len(m)}").choices(list(w), weights=list(w.values()))[0]
        m[str(pid)] = k
        if len(m) > KEEP:
            for old in sorted(m, key=lambda x: int(x) if x.isdigit() else 0)[:len(m) - KEEP]:
                m.pop(old, None)
        self.b.db.set_setting("blog_cover_concept", m)
        if not self.plan()["at"]:
            self._save(w, None)
        return k

    def style(self, pid):
        k = self.of(pid)
        return k, CONCEPTS[k]

    # ---------- 점검 ----------
    def _views7(self):
        """네이버에 올린 지 7일 지난 글: {글 번호: 7일 조회수}. 아직 7일 안 된 글 수도."""
        out, young = {}, 0
        for p in self.b.db.q("SELECT id, naver FROM bl_posts WHERE naver LIKE '%\"posted\"%'"):
            try:
                nv = json.loads(p["naver"] or "null") or {}
                day0 = date.fromisoformat(str(nv.get("posted") or "")[:10])
            except ValueError:
                continue
            m = re.search(r"(\d{9,})", str(nv.get("url") or ""))
            if not m:
                continue
            r = self.b.db.one("SELECT views FROM bl_nstat WHERE log_no=? AND day>=? ORDER BY day LIMIT 1",
                              (m.group(1), (day0 + timedelta(days=AGE_D)).isoformat()))
            if r:
                out[p["id"]] = int(r["views"] or 0)
            else:
                young += 1
        return out, young

    def table(self):
        from . import blog_thumbs as BT
        v7, young = self._views7()
        cmap = self.b.db.get_setting("blog_cover_concept") or {}
        w = self.plan()["weights"]

        def rows(keyf, names):
            g = {}
            for pid, v in v7.items():
                k = keyf(pid)
                if k is not None:
                    g.setdefault(k, []).append(v)
            return [{"key": k, "name": n, "n": len(g.get(k, [])), "avg": round(sum(g.get(k, [])) / len(g[k]), 1) if g.get(k) else None,
                     "med": _median(g.get(k, [])) if g.get(k) else None, "w": round(w.get(k, 0) * 100) if k in w else None} for k, n in names]
        conc = rows(lambda pid: cmap.get(str(pid)), [(k, c["name"]) for k, c in CONCEPTS.items()])
        tmpl = rows(lambda pid: BT.pick(pid), list(enumerate(TMPL_NAMES[:len(BT.NAMES)])))
        for r in tmpl:
            r["w"] = None
        return {"concepts": conc, "templates": tmpl, "young": young, "judged": sum(1 for pid in v7 if str(pid) in cmap)}

    def due(self):
        at = self.plan()["at"]
        try:
            return not at or date.fromisoformat(at[:10]) + timedelta(days=REVIEW_D) <= date.fromisoformat(self._today())
        except ValueError:
            return True

    def _today(self):
        from .blog import _now
        return _now().strftime("%Y-%m-%d")

    def review(self, quiet=False):
        """2주 점검: 컨셉별 7일 조회수로 비중을 고친다. 고친 내용을 알림으로 알린다(quiet면 알림 없이 — 개선 현황의 정기 점검이 한 번에 알린다)."""
        t = self.table()
        ok = {r["key"]: r for r in t["concepts"] if r["n"] >= MIN_N}
        old = self.plan()["weights"]
        if len(ok) < 2:
            self._save(old, {"at": self._today(), "note": f"견줄 만큼 모이지 않았어요(7일 지난 글 {t['judged']}편, 컨셉마다 {MIN_N}편 필요). 비중은 그대로.", "rows": t["concepts"]})
            return self.view()
        # 평균은 한 편이 크게 터지면 끌려가므로 평균과 중앙값을 반씩 섞어 점수로 쓴다
        score = {k: (r["avg"] + r["med"]) / 2 for k, r in ok.items()}
        top = max(score.values()) or 1
        best = max(score, key=score.get)
        raw = {}
        for k in CONCEPTS:
            raw[k] = max(FLOOR, score[k] / top) if k in score else 1 / len(CONCEPTS) * 2   # 아직 덜 모인 컨셉은 넉넉히 계속 쓴다
        raw[best] *= BEST_X
        tot = sum(raw.values())
        w = {k: raw[k] / tot for k in CONCEPTS}
        low = [k for k in w if w[k] < FLOOR]               # 바닥 비중(8%)은 고친 뒤에도 지킨다
        if low:
            rest = sum(v for k, v in w.items() if k not in low)
            w = {k: FLOOR if k in low else w[k] / rest * (1 - FLOOR * len(low)) for k in w}
        lo = min(w, key=w.get)
        note = (f"1등 {CONCEPTS[best]['name']}(7일 평균 {ok[best]['avg']}회) 비중 {round(old[best] * 100)}% → {round(w[best] * 100)}%. "
                f"가장 낮은 {CONCEPTS[lo]['name']} {round(w[lo] * 100)}%.")
        self._save(w, {"at": self._today(), "note": note, "rows": t["concepts"]})
        if not quiet:
            self.b.notify(f"대표 그림 컨셉 2주 점검: {note}", "블로그 대표 그림 점검", key="cover-review", link="#blog/lab")
        return self.view()

    def _save(self, w, rep):
        p = self.plan()
        hist = ([rep] if rep else []) + p["hist"]
        self.b.db.set_setting("blog_cover_plan", {"weights": w, "at": (rep or {}).get("at") or p["at"] or self._today(), "hist": hist[:12]})

    def view(self):
        p = self.plan()
        t = self.table()
        try:
            nxt = (date.fromisoformat(p["at"][:10]) + timedelta(days=REVIEW_D)).isoformat() if p["at"] else None
        except ValueError:
            nxt = None
        return {**t, "at": p["at"], "next": nxt, "last": (p["hist"] or [None])[0], "every": REVIEW_D, "age": AGE_D, "min": MIN_N}
