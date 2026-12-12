"""fish.audio 남은 크레딧과 예상 사용 기간(v7.72).

사용자 요청(2026-12-12): "fish.audio 남은 크레딧 및 예상 사용 기간도 앱에 보여줘".
- 앱은 fish.audio에 직접 접속하지 않는다(로그인은 Claude 앱 안 브라우저에만 있다). 남은 크레딧은 그림을 그리는 예약 작업이
  fish.audio 화면에서 읽어 알려 주거나(`report`, src "task"), 사람이 앱에서 직접 넣는다(src "me").
- 하루 사용량은 ① 실측(알려 받은 남은 양이 줄어든 만큼, 충전으로 늘어난 것은 빼고) ② 그린 그림 기준 어림
  (최근 7일 받은 한장요약·대표 삽화 × 장당 크레딧) ③ 계획 기준 어림(하루 쓰는 글 수 × 한장요약 1장) 순서로 고른다.
  어느 것으로 셌는지 늘 화면에 적는다. 숫자를 좋게 보이게 다듬지 않는다.
- 장당 크레딧은 사용자가 fish.audio 화면에서 고른 설정 기준 어림값이다(한장요약 GPT Image 2·1K·중간 약 650, 대표 삽화 Nano Banana 2.1·1K 약 450).
"""
import os
from datetime import datetime, timedelta

COST_SHEET = 650          # 한장요약 한 장(GPT Image 2 · 3:4 · 1K · 중간, v7.39 사용자가 고른 설정)
COST_COVER = 450          # 대표 삽화 한 장(Nano Banana 2.1 · 1:1 · 1K, v7.45)
RETRY = 1.3               # 글자가 틀려 한 번 더 그리는 경우까지 어림(계획 기준에서만)
WINDOW_D = 7              # 하루 사용량을 셀 기간
MIN_SPAN_H = 12           # 실측은 알려 받은 두 값 사이가 이만큼은 떨어져야 쓴다
LOW_DAYS = 3              # 남은 기간이 이보다 짧으면 하루 한 번 알린다
LOG_MAX = 200
KEY = "blog_fish_credit"


def _iso(t=None):
    return (t or datetime.now()).isoformat(timespec="seconds")


class FishCredit:
    def __init__(self, blog):
        self.b = blog
        self.db = blog.db

    # ---------- 기록 ----------
    def _st(self):
        st = self.db.get_setting(KEY) or {}
        st.setdefault("log", [])
        return st

    def report(self, credits, src="task"):
        """남은 크레딧 한 번 알리기. 숫자가 아니면 조용히 무시한다(그림을 넘기는 길에 덧붙여 오므로 그림 처리를 막지 않는다)."""
        try:
            n = int(round(float(str(credits).replace(",", "").strip())))
        except (TypeError, ValueError):
            return None
        if n < 0 or n > 100_000_000:
            return None
        st = self._st()
        st["log"].append({"at": _iso(), "n": n, "src": "me" if src == "me" else "task"})
        st["log"] = st["log"][-LOG_MAX:]
        self.db.set_setting(KEY, st)
        return n

    def set(self, credits):
        if self.report(credits, "me") is None:
            raise ValueError("남은 크레딧을 숫자로 넣어 주세요")
        return self.view()

    # ---------- 그린 그림 ----------
    def _drawn(self, since):
        """since 뒤에 받은 fish.audio 그림 [(시각, 크레딧)]: 한장요약(받은 시각) + 대표 삽화(파일 시각)."""
        out = []
        for st in (self.db.get_setting("blog_sheet_ai") or {}).values():
            try:
                if st.get("file") and st.get("at") and datetime.fromisoformat(st["at"]) > since:
                    out.append((datetime.fromisoformat(st["at"]), COST_SHEET))
            except (TypeError, ValueError):
                pass
        d = os.path.join(self.b.ego.dir, "img")
        try:
            names = os.listdir(d)
        except OSError:
            names = []
        for f in names:
            if "-art" in f and f.startswith("p") and f.endswith(".jpg"):
                try:
                    t = datetime.fromtimestamp(os.path.getmtime(os.path.join(d, f)))
                except OSError:
                    continue
                if t > since:
                    out.append((t, COST_COVER))
        return sorted(out)

    # ---------- 셈 ----------
    def _measured(self, log, now):
        """알려 받은 값으로 센 하루 사용량. 충전(늘어남)은 빼고 줄어든 만큼만 더한다."""
        start = now - timedelta(days=WINDOW_D)
        pts = [(datetime.fromisoformat(x["at"]), int(x["n"])) for x in log if x.get("at")]
        before = [p for p in pts if p[0] <= start][-1:]
        pts = before + [p for p in pts if p[0] > start]
        if len(pts) < 2:
            return None
        span = (pts[-1][0] - pts[0][0]).total_seconds() / 86400
        if span * 24 < MIN_SPAN_H:
            return None
        used = sum(max(0, a[1] - b[1]) for a, b in zip(pts, pts[1:]))
        return used / span

    def _plan(self):
        c = self.b.cfg()
        per = int(c.get("auto_posts") or 0) if c.get("auto_on") else 0
        t = getattr(self.b.rt, "team", None)
        try:
            if t and t.cfg().get("research"):
                per += int(t.cfg().get("daily") or 0)
        except Exception:      # noqa: BLE001
            pass
        return per, per * COST_SHEET * RETRY

    def view(self, now=None):
        now = now or datetime.now()
        st = self._st()
        log = st["log"]
        last = log[-1] if log else None
        drawn = self._drawn(now - timedelta(days=WINDOW_D))
        days_seen = WINDOW_D
        if drawn:                                   # 그림을 받기 시작한 지 7일이 안 됐으면 그 날수로 나눈다(하루 이상)
            days_seen = max(1.0, min(WINDOW_D, (now - drawn[0][0]).total_seconds() / 86400))
        drawn_day = sum(c for _, c in drawn) / days_seen if drawn else 0
        per_posts, plan_day = self._plan()
        meas = self._measured(log, now)
        if meas is not None and meas > 0:
            per_day, basis = meas, "실측(알려 받은 남은 크레딧이 줄어든 만큼)"
        elif drawn_day:
            per_day, basis = drawn_day, f"최근 {round(days_seen)}일 받은 그림 기준 어림(한장요약 {COST_SHEET}·삽화 {COST_COVER}/장)"
        elif plan_day:
            per_day, basis = plan_day, f"계획 기준 어림(하루 글 {per_posts}편 × 한장요약 {COST_SHEET}, 다시 그리기 포함)"
        else:
            per_day, basis = 0, ""
        out = {"have": bool(last), "per_day": int(round(per_day)), "basis": basis, "plan_day": int(round(plan_day)),
               "drawn7": len(drawn), "cost": {"sheet": COST_SHEET, "cover": COST_COVER}, "low_days": LOW_DAYS,
               "hist": [{"at": x["at"], "n": x["n"], "src": x.get("src")} for x in log[-14:]]}
        if not last:
            return out
        at = datetime.fromisoformat(last["at"])
        spent = sum(c for _, c in self._drawn(at))       # 마지막으로 알려 받은 뒤 받은 그림만큼 빼서 지금 남은 양을 어림한다
        now_n = max(0, int(last["n"]) - spent)
        out.update(last=int(last["n"]), at=last["at"], src=last.get("src"), spent_since=spent, now=now_n, est=spent > 0)
        if per_day > 0:
            days = now_n / per_day
            out.update(days=round(days, 1), until=(now + timedelta(days=days)).strftime("%Y-%m-%d"))
        out["stale"] = (now - at).total_seconds() > 2 * 86400
        return out

    def tick(self, now=None):
        """남은 기간이 LOW_DAYS 아래로 내려가면 하루 한 번 알린다(구매는 사람이)."""
        try:
            v = self.view(now)
        except Exception:      # noqa: BLE001
            return
        if v.get("days") is None or v["days"] >= LOW_DAYS:
            return
        day = (now or datetime.now()).strftime("%Y-%m-%d")
        self.b.notify(f"fish.audio 크레딧이 약 {v['now']:,} 남아 {v['days']}일쯤 쓸 수 있어요. 바닥나면 한장요약·삽화를 못 만들어 네이버 발행도 멈춰요",
                      "블로그 · fish.audio 크레딧", key="blog:fishlow:" + day, link="#blog/today")

