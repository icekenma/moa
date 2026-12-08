"""블로그 수행 기록(v6.40): 앱이 블로그 일을 하면서 한 일을 한 줄씩 적어 두고, 로그 탭에서 본다.

- 사용자 요청(2026-12-08): "앱이 수행한 기록을 자세하고 일목요연하게. 직접 수행·자동 수행을 구분해서 세부 정보까지."
- 누가 했나(who): me = 화면에서 직접 누름, auto = 앱이 알아서(주기 작업), task = 자동 글쓰기 예약 작업.
  · 화면 요청 안에서 일어난 일은 me. 다만 예약 작업이 시작을 알린 뒤(GET /api/blog/auto) 끝을 알릴 때까지(최대 TASK_MIN분)는 task로 적는다.
    그 사이에 사람이 직접 누른 것도 task로 적힐 수 있다(구분할 방법이 없다. 화면에도 그렇게 적는다).
  · 화면 요청 밖(주기 작업·뒤에서 도는 일)은 auto. 화면에서 시작해 뒤에서 도는 일은 시작한 쪽을 따른다.
- 적는 방법: 아래 SPEC의 함수들을 감싼다. 한 일이 없는 호출(올릴 글이 없음 등)은 적지 않는다.
- 비밀값(토큰·키)을 다루는 함수는 감싸지 않는다. 긴 글(답 본문)은 길이만 적는다. KEEP_DAYS일·KEEP_ROWS줄까지만 둔다.
"""
import json
import threading
import time

TASK_MIN = 45
KEEP_DAYS = 60
KEEP_ROWS = 6000
WHO = {"me": "직접", "auto": "자동", "task": "예약 작업"}
KINDS = {"collect": "모으기", "write": "쓰기", "approve": "승인", "publish": "발행", "stats": "통계", "set": "설정", "etc": "기타"}

# 함수 이름 → (갈래, 한 일 이름, 글 번호가 몇 번째 인자인지 또는 None)
SPEC = {
    "collect": ("collect", "이슈 모으기", None), "skip_issue": ("collect", "이슈 빼기", None), "request_articles": ("write", "글 요청 만들기", None),
    "answer": ("write", "답 반영", None), "answer_bundle": ("write", "묶음 답 반영", None), "cancel": ("write", "요청 지우기", None), "cancel_fixes": ("write", "보강 요청 모두 지우기", None),
    "request_naver": ("write", "글 보강 요청", 0), "request_rewrite": ("write", "다시 쓰기 요청", 0), "add_art": ("write", "삽화 넣기", 0),
    "approve": ("approve", "승인", 0), "reject": ("approve", "반려", 0), "republish": ("approve", "다시 발행 대기", 0), "expire": ("approve", "승인 대기 만료", None),
    "publish_due": ("publish", "블로그스팟 발행", None), "naver_due": ("publish", "네이버 발행 시작", None), "naver_done": ("publish", "네이버 발행 결과", 0),
    "naver_want": ("publish", "네이버 발행 대기", 0), "naver_cancel": ("publish", "네이버 발행 취소", 0), "post_threads": ("publish", "쓰레드 게시", 0), "mark_channel": ("publish", "채널 올림 표시", 0),
    "save_cfg": ("set", "설정 바꿈", None), "set_voice": ("set", "내 글투 저장", None), "naver_menu": ("set", "네이버 메뉴 맞추기", None), "naver_cats_apply": ("set", "네이버 카테고리 읽음", None),
    "auto_log": ("write", "자동 글쓰기 실행 요약", None),
}
SUB = {"own": {"sync": ("collect", "내 자료 글감 넣기", None), "memo_add": ("collect", "메모 저장", None), "cmp_add": ("collect", "비교 글감 저장", None), "confirm": ("approve", "내 사진 확인", 0)},
       "stats": {"pull": ("stats", "네이버 조회수 읽기", None)}, "grade": {"calibrate": ("stats", "채점 기준 맞추기", None)}}


def _short(v, n=80):
    if isinstance(v, (int, float, bool)) or v is None:
        return v
    if isinstance(v, str):
        return v if len(v) <= n else f"(글자 {len(v):,}자)"
    if isinstance(v, (list, tuple)):
        return [_short(x, 40) for x in v[:12]] + ([f"… 외 {len(v) - 12}"] if len(v) > 12 else [])
    if isinstance(v, dict):
        return {str(k): _short(x, 60) for k, x in list(v.items())[:16] if not any(s in str(k).lower() for s in ("token", "secret", "key", "password"))}
    return str(type(v).__name__)


def _nothing(name, r):
    """한 일이 없는 호출인가(적지 않는다)."""
    if r is None or r is False or r == 0 or r == [] or r == {}:
        return True
    if name == "naver_due":
        return r is not True                       # 기다리는 이유(글자)는 한 일이 아니다
    if isinstance(r, dict):
        if name == "sync" and not r.get("added"):
            return True
        if name in ("expire", "publish_due") and not any(v for v in r.values() if isinstance(v, (int, list)) and v):
            return "msg" not in r
    return False


def _say(label, r):
    if isinstance(r, dict):
        for k in ("msg", "note", "title"):
            if isinstance(r.get(k), str) and r[k]:
                return r[k][:160]
        if r.get("added"):
            return f"{label}: {', '.join(str(x) for x in r['added'][:3])}"[:160]
        if "n" in r:
            return f"{label}: {r['n']}건"
    if isinstance(r, (int, float)) and not isinstance(r, bool):
        return f"{label}: {r}건"
    return label


class Log:
    def __init__(self, blog):
        self.b = blog
        self._tl = threading.local()
        blog.db.x("""CREATE TABLE IF NOT EXISTS bl_log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, who TEXT NOT NULL, kind TEXT NOT NULL, act TEXT NOT NULL,
                  title TEXT NOT NULL, ok INTEGER NOT NULL DEFAULT 1, pid INTEGER, ms INTEGER NOT NULL DEFAULT 0, detail TEXT NOT NULL DEFAULT '{}')""")
        blog.db.x("CREATE INDEX IF NOT EXISTS ix_bl_log_ts ON bl_log(ts)")
        self._wrap(blog, SPEC)
        for attr, spec in SUB.items():
            if getattr(blog, attr, None) is not None:
                self._wrap(getattr(blog, attr), spec)
        tick = blog.tick

        def tick_auto(*a, **k):                    # 주기 작업 안에서 일어난 일은 자동
            prev, self._tl.who = getattr(self._tl, "who", None), "auto"
            try:
                return tick(*a, **k)
            finally:
                self._tl.who = prev
        blog.tick = tick_auto
        job = blog.ego.job

        def job_as(fn):                            # 뒤에서 도는 일은 시작한 쪽(직접·자동)을 따른다
            who = self.who()

            def run():
                self._tl.who = who
                try:
                    return fn()
                finally:
                    self._tl.who = None
            return job(run)
        blog.ego.job = job_as

    # ---------- 누가 ----------
    def who(self):
        w = getattr(self._tl, "who", None)
        if w:
            return w
        try:
            from flask import has_request_context
            req = has_request_context()
        except Exception:
            req = False
        if not req:
            return "auto"
        return "task" if self.task_on() else "me"

    def as_auto(self, on=True):
        self._tl.who = "auto" if on else None

    def task_on(self):
        from datetime import datetime
        from .blog import _now
        t = (self.b.db.get_setting("blog_task_run") or {}).get("start")
        try:
            return bool(t) and (_now() - datetime.fromisoformat(t)).total_seconds() < TASK_MIN * 60
        except ValueError:
            return False

    def task_begin(self):
        from .blog import _iso
        self.b.db.set_setting("blog_task_run", {"start": _iso()})

    def task_end(self):
        self.b.db.set_setting("blog_task_run", {})

    # ---------- 적기 ----------
    def add(self, kind, act, title, ok=True, pid=None, ms=0, detail=None, who=None):
        from .blog import _iso
        try:
            self.b.db.x("INSERT INTO bl_log(ts, who, kind, act, title, ok, pid, ms, detail) VALUES(?,?,?,?,?,?,?,?,?)",
                        (_iso(), who or self.who(), kind, act, str(title)[:200], 1 if ok else 0, pid, int(ms), json.dumps(detail or {}, ensure_ascii=False)[:3000]))
        except Exception:
            pass

    def _wrap(self, obj, spec):
        for name, (kind, label, pix) in spec.items():
            fn = getattr(obj, name, None)
            if not callable(fn) or getattr(fn, "_logged", False):
                continue
            setattr(obj, name, self._make(fn, name, kind, label, pix))

    def _make(self, fn, name, kind, label, pix):
        def run(*a, **k):
            t0 = time.time()
            pid = a[pix] if pix is not None and len(a) > pix and isinstance(a[pix], int) else None
            try:
                r = fn(*a, **k)
            except ValueError as e:                # 사람이 볼 실패(이유가 적힌 것)만 적는다
                self.add(kind, label, f"{label} 안 됨: {e}"[:200], ok=False, pid=pid, ms=(time.time() - t0) * 1000, detail={"넘긴 값": _short(list(a)), "이유": str(e)[:300]})
                raise
            if not _nothing(name, r):
                if pid is None and isinstance(r, dict) and isinstance(r.get("id"), int) and name in ("answer",):
                    pid = None
                self.add(kind, label, _say(label, r), pid=pid, ms=(time.time() - t0) * 1000, detail={"넘긴 값": _short(list(a) + ([k] if k else [])), "결과": _short(r)})
            return r
        run._logged = True
        return run

    def trim(self):
        from datetime import timedelta
        from .blog import _iso, _now
        self.b.db.x("DELETE FROM bl_log WHERE ts < ?", (_iso(_now() - timedelta(days=KEEP_DAYS)),))
        self.b.db.x("DELETE FROM bl_log WHERE id <= (SELECT COALESCE(MAX(id), 0) FROM bl_log) - ?", (KEEP_ROWS,))

    # ---------- 보기 ----------
    def view(self, who="", kind="", q="", before=0, n=120):
        from .blog import _now
        w, args = [], []
        if who == "me":
            w.append("who='me'")
        elif who == "auto":
            w.append("who IN ('auto','task')")
        if kind in KINDS:
            w.append("kind=?")
            args.append(kind)
        if q:
            w.append("(title LIKE ? OR detail LIKE ?)")
            args += [f"%{q[:40]}%"] * 2
        if before:
            w.append("id < ?")
            args.append(int(before))
        rows = self.b.db.q(f"SELECT * FROM bl_log {'WHERE ' + ' AND '.join(w) if w else ''} ORDER BY id DESC LIMIT ?", (*args, int(min(300, max(20, n))) + 1))
        more = len(rows) > n
        rows = rows[:n]
        titles = {}
        for pid in {r["pid"] for r in rows if r["pid"]}:
            p = self.b.db.one("SELECT title FROM bl_posts WHERE id=?", (pid,))
            titles[pid] = p["title"] if p else ""
        today = _now().strftime("%Y-%m-%d")
        cnt = {r["who"]: r["n"] for r in self.b.db.q("SELECT who, COUNT(*) n FROM bl_log WHERE ts >= ? GROUP BY who", (today,))}
        fail = (self.b.db.one("SELECT COUNT(*) n FROM bl_log WHERE ts >= ? AND ok=0", (today,)) or {}).get("n", 0)
        return {"rows": [{"id": r["id"], "ts": r["ts"], "who": r["who"], "kind": r["kind"], "act": r["act"], "title": r["title"], "ok": bool(r["ok"]), "pid": r["pid"],
                          "post": titles.get(r["pid"], ""), "ms": r["ms"], "detail": json.loads(r["detail"] or "{}")} for r in rows],
                "more": more, "kinds": KINDS, "task_on": self.task_on(),
                "today": {"me": cnt.get("me", 0), "auto": cnt.get("auto", 0) + cnt.get("task", 0), "task": cnt.get("task", 0), "fail": fail}}
