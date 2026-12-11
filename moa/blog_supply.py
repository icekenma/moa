"""글감 지키기(v6.36): 그날 쓸 글감이 모자라면 앱이 알아서 채운다.

사용자 요청(2026-12-08): "이슈 채택 0건에 글감도 없으면 30분 단위 등으로 이슈 모으기를 다시 하고,
그래도 몇 시간 동안 없으면 허들을 조금 낮춰서 채택하고(대신 표시) 글감으로 등록하는 스마트한 기능".

흐름(런타임 tick → Supply.tick, 하루 단위로 새로 시작)
1. 모자람 = 오늘 더 쓸 글 수 - 열린 글 요청 - 채택 후보. 0이면 아무것도 하지 않는다.
2. 모자라면 EVERY_MIN(30분)마다 다시 모은다. 선별 요청이 아직 열려 있으면(예약 작업이 답하기 전) 기다린다.
3. 모자란 채로 STEPS의 시간이 지나면 기준을 한 단계씩 낮춰, 선별에서 '채택'이었지만 점수가 모자라 버린 이슈를 다시 올린다.
   이유 칸에 MARK('기준 낮춤')를 붙여 화면에 표시한다. 선별이 버린(reject)·위험 높음·해당자 적음 이슈는 올리지 않는다.
4. 뉴스 이슈 후보는 STALE_H가 지나면 후보에서 뺀다(며칠 지난 뉴스를 뒤늦게 쓰지 않게). 시즌 주제는 더 오래, 내 자료는 빼지 않는다.
기준을 낮춰도 글 검수·사람 승인·발행 상한은 그대로다.
"""
from datetime import datetime, timedelta

EVERY_MIN = 30              # 다시 모으는 간격(분)
UNTIL_H = 20                # 이 시각(시) 뒤로는 다시 모으지 않는다(마지막 자동 글쓰기 20:40)
STEPS = ((2, 10), (4, 20))  # (모자란 채로 지난 시간, 낮추는 점수): 1단계·2단계
FLOOR = 50                  # 아무리 낮춰도 이 점수 밑은 올리지 않는다
RELAX_DAYS = 2              # 기준 낮춤은 최근 이틀 안에 모은 이슈만
STALE_H = 72                # 뉴스 이슈 후보는 3일이 지나면 뺀다
STALE_SEASON_D = 14         # 시즌 주제 후보는 2주
MARK = "기준 낮춤"
LOG_MAX = 16


class Supply:
    def __init__(self, blog):
        self.b = blog

    # ---------- 상태 ----------
    def _now(self):
        from .blog import _now
        return _now()

    def state(self):
        """오늘의 글감 지키기 상태. 날짜가 바뀌면 새로 시작한다."""
        day = self._now().strftime("%Y-%m-%d")
        st = self.b.db.get_setting("blog_supply") or {}
        if st.get("day") != day:
            st = {"day": day, "since": None, "step": 0, "tries": 0, "last": None, "relaxed": 0, "stale": 0, "done": False, "log": []}
        return st

    def _save(self, st):
        st["log"] = st.get("log", [])[-LOG_MAX:]
        self.b.db.set_setting("blog_supply", st)

    def _log(self, st, msg):
        st.setdefault("log", []).append({"at": self._now().strftime("%H:%M"), "msg": msg})

    def need(self):
        """오늘 더 쓸 글과 쓸 거리를 견준다. short가 0보다 크면 글감이 모자라다."""
        a = self.b.auto_state()
        left = max(0, int(a["posts"]) - int(a["wrote"]))
        one = lambda sql: (self.b.db.one(sql) or {"n": 0})["n"]       # noqa: E731
        asks = one("SELECT COUNT(*) n FROM bl_asks WHERE kind='article' AND status='open'")
        cands = one("SELECT COUNT(*) n FROM bl_issues WHERE status='accepted'")
        return {"left": left, "asks": asks, "cands": cands, "short": max(0, left - asks - cands)}

    # ---------- 반복 ----------
    def tick(self):
        st = self.state()
        n, c = self._now(), self.b.cfg()
        gone = self.stale()
        if gone:
            st["stale"] = st.get("stale", 0) + gone
            self._log(st, f"며칠 지난 뉴스 후보 {gone}건을 뺐어요")
        on = c["auto_on"] and self.b.db.get_setting("blog_on") is not False and n.strftime("%H:%M") >= c["daily_time"]
        if not on:
            return self._done(st)
        need = self.need()
        if not need["short"]:
            if st.get("since"):
                self._log(st, "글감이 채워졌어요")
                st["since"], st["step"] = None, 0
            return self._done(st)
        if not st.get("since"):
            st["since"] = n.isoformat(timespec="seconds")
            self._log(st, f"오늘 쓸 글감이 {need['short']}개 모자라요. {EVERY_MIN}분마다 다시 모을게요")
        waited = (n - datetime.fromisoformat(st["since"])).total_seconds() / 3600
        for i, (h, gap) in enumerate(STEPS, 1):
            if waited >= h and st.get("step", 0) < i:
                st["step"] = i
                got = self.relax(i, gap, need["short"])
                st["relaxed"] = st.get("relaxed", 0) + len(got)
                mins = int(c["min_score"])
                if got:
                    self._log(st, f"{h}시간째 모자라 기준을 {mins}점 → {max(FLOOR, mins - gap)}점으로 낮춰 {len(got)}개 채택했어요")
                    self.b.notify(f"글감이 {h}시간째 모자라 기준을 낮춰 {len(got)}개를 채택했어요: " + ", ".join(got[:3]) + ". 후보에 '기준 낮춤' 표시가 붙어요",
                                  "블로그 · 글감 보충", key=f"blog:relax:{st['day']}:{i}")
                else:
                    self._log(st, f"{h}시간째 모자라 기준을 {max(FLOOR, mins - gap)}점까지 낮춰 봤지만 올릴 이슈가 없었어요")
                need = self.need()
        if not need["short"]:
            return self._done(st)
        if n.hour >= UNTIL_H:
            if not st.get("done"):
                st["done"] = True
                self._log(st, f"오늘은 여기까지예요. 다시 모으기 {st.get('tries', 0)}회에도 글감이 {need['short']}개 모자랐어요")
            return self._done(st)
        busy = self.b.db.one("SELECT id FROM bl_asks WHERE kind='triage' AND status='open'")
        last = datetime.fromisoformat(st["last"]) if st.get("last") else None
        if not busy and (not last or n - last >= timedelta(minutes=EVERY_MIN)):
            st["tries"], st["last"] = st.get("tries", 0) + 1, n.isoformat(timespec="seconds")
            try:
                r = self.b.collect()
                self._log(st, f"다시 모으기 {st['tries']}회째: 새 이슈 {r['added']}건" + (" → 선별 대기" if r.get("ask") else ""))
            except Exception as e:
                self._log(st, f"다시 모으기 {st['tries']}회째 실패: {str(e)[:60]}")
        return self._done(st)

    def _done(self, st):
        self._save(st)
        return st

    # ---------- 기준 낮춤 ----------
    def relax(self, step, gap, k):
        """선별에서 '채택'이었지만 점수가 모자라 버린 최근 이슈를 점수 높은 순으로 k개까지 다시 올린다. 돌려주는 값: 올린 제목들."""
        mins = int(self.b.cfg()["min_score"])
        floor = max(FLOOR, mins - gap)
        since = (self._now() - timedelta(days=RELAX_DAYS)).isoformat(timespec="seconds")
        rows = self.b.db.q("""SELECT id, title, title_s, score FROM bl_issues WHERE status='rejected' AND fetched >= ? AND score IS NOT NULL
                              AND score >= ? AND score < ? AND keyword IS NOT NULL AND keyword != '' AND reason LIKE '점수 미달%'
                              ORDER BY score DESC, id DESC LIMIT ?""", (since, floor, mins, max(1, int(k))))
        for r in rows:
            self.b.db.x("UPDATE bl_issues SET status='accepted', reason=? WHERE id=?", (f"{MARK} {step}단계: {r['score']}점(기준 {mins}점)", r["id"]))
        return [r["title_s"] or r["title"] for r in rows]

    # ---------- 오래된 후보 ----------
    def stale(self):
        """뉴스 이슈 후보는 STALE_H, 시즌 주제는 STALE_SEASON_D가 지나면 후보에서 뺀다. 내 자료는 그대로. 돌려주는 값: 뺀 수."""
        from .blog_own import SOURCE
        n = self._now()
        news = (n - timedelta(hours=STALE_H)).isoformat(timespec="seconds")
        season = (n - timedelta(days=STALE_SEASON_D)).isoformat(timespec="seconds")
        from .blog_lab import SOURCE as LAB            # 개선 현황에서 사람이 올린 글감도 빼지 않는다(v7.48)
        rows = self.b.db.q("""SELECT id FROM bl_issues WHERE status='accepted' AND source != ? AND source != ?
                              AND ((source = '시즌' AND fetched < ?) OR (source != '시즌' AND fetched < ?))""", (SOURCE, LAB, season, news))
        for r in rows:
            self.b.db.x("UPDATE bl_issues SET status='skipped', reason='오래돼 후보에서 뺐어요' WHERE id=?", (r["id"],))
        return len(rows)

    # ---------- 화면 ----------
    def view(self):
        """화면의 '글감 지키기' 한 줄과 오늘 기록."""
        st, need = self.state(), self.need()
        c = self.b.cfg()
        nxt = None
        if need["short"] and st.get("since") and self._now().hour < UNTIL_H:
            since = datetime.fromisoformat(st["since"])
            step = next((i for i, (h, _) in enumerate(STEPS, 1) if st.get("step", 0) < i), None)
            if step:
                nxt = (since + timedelta(hours=STEPS[step - 1][0])).isoformat(timespec="seconds")
        if not need["short"]:
            msg = "오늘 몫은 채웠어요"
        elif st.get("done"):
            msg = "오늘은 글감이 모자란 채로 마쳤어요"
        elif st.get("since"):
            msg = f"글감 {need['short']}개 모자람 · {EVERY_MIN}분마다 다시 모으는 중"
        else:
            msg = f"글감 {need['short']}개 모자람 · {c['daily_time']} 뒤부터 채워요"
        return {"short": need["short"], "left": need["left"], "cands": need["cands"], "asks": need["asks"], "msg": msg,
                "tries": st.get("tries", 0), "step": st.get("step", 0), "relaxed": st.get("relaxed", 0), "next_relax": nxt,
                "every": EVERY_MIN, "log": list(reversed(st.get("log", [])))[:8]}
