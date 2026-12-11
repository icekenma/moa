"""발행 시간표(v7.59, 2026-12-12 사용자: "발행 시각이랑 편수를 종류별로 세부적으로 설정할 수 있는 페이지를 추가해줘").

그전에는 글이 승인되는 대로(간격만 두고) 네이버에 나가서 오후 1~2시·저녁 7시에 몰렸다. 이 모듈은 글 종류마다
'몇 시에 몇 편'을 적어 두면 그 시각에만 네이버 발행 줄을 열어 준다.

- 종류(KINDS)는 개선 현황의 '글 유형'과 같은 갈래다(kind_key 하나로 가른다).
- 칸(slot) 하나는 {"t": "07:30", "n": 2}: 그 시각부터 n편. 같은 칸의 글은 네이버 간격(naver_gap_min)만큼 띄운다.
- 칸은 시각이 지나도 한동안(GRACE분, 또는 n편을 간격대로 다 올릴 때까지) 열려 있다. 그 안에 못 올린 몫은 버리고 다음 칸을 기다린다.
- 칸이 하나도 없는 종류는 예전처럼 승인되는 대로 나간다. 시간표를 꺼도 예전 방식이다.
- 글 화면에서 사람이 '네이버에 발행'을 직접 누른 글(nv["now"])은 시간표를 기다리지 않는다.
- **이 모듈은 줄을 늦출 뿐이다.** 네이버 하루 상한(naver_cap)·간격·사람 승인·숫자 확인·내 사진 확인은 그대로 blog.py 가 지킨다. 여기서 풀지 않는다.
  블로그스팟은 지금처럼 네이버에 올라간 뒤 blog_after_min 지나서 나간다.
"""
import json
from datetime import datetime, time as dtime, timedelta

from . import blog_prompts as PR

KEY = "blog_sched"
KINDS = (("info", "정보 정리", "지원금·세금·제도를 정리한 글"),
         ("trend", "요즘 이야기", "설문·통계를 읽어 주는 글"),
         ("explain", "흐름·증권", "경제 흐름 풀이, 공시 일정"),
         ("food", "가게 비교", "맛집·가게를 견준 글"),
         ("own", "내 자료", "레시피·사진·사용기·일지"))
NAMES = {k: n for k, n, _ in KINDS}
SLOT_MAX = 8            # 종류마다 칸 수
N_MAX = 5               # 칸 하나의 편수
GRACE = 90              # 칸이 열려 있는 시간(분)의 바닥
DAYS = 8                # 예정 시각을 어림할 때 내다보는 날 수


def kind_key(angle, link, source, triage):
    """글감 줄(bl_issues)의 값으로 글 종류를 가른다. 개선 현황(blog_lab)도 이 함수를 쓴다."""
    from .blog_own import SOURCE as OWN
    link = str(link or "")
    try:
        own = (json.loads(triage or "{}") or {}).get("own") or {}
    except (ValueError, TypeError):
        own = {}
    if own.get("kind") == "compare" or link.startswith("team:compare"):
        return "food"
    if angle == PR.EXPLAIN_ANGLE or link.startswith("team:stock"):
        return "explain"
    if angle == PR.TREND_ANGLE:
        return "trend"
    return "own" if str(source or "") == OWN else "info"


def when(at, now):
    """화면에 적는 시각: 오늘이면 18:00, 내일이면 '내일 07:30', 더 뒤면 '12/14 07:30'."""
    day = "" if at.date() == now.date() else "내일 " if at.date() == now.date() + timedelta(days=1) else f"{at.month}/{at.day} "
    return f"{day}{at:%H:%M}"


def _hm(t):
    h, m = str(t).split(":")
    return dtime(int(h), int(m))


class Sched:
    def __init__(self, blog):
        self.b, self.db = blog, blog.db

    # ---------- 설정 ----------
    def state(self):
        raw = self.db.get_setting(KEY) or {}
        kinds = {}
        for k, _, _ in KINDS:
            rows = []
            for s in (raw.get("kinds") or {}).get(k) or []:
                try:
                    rows.append({"t": _hm(s["t"]).strftime("%H:%M"), "n": max(1, min(N_MAX, int(s["n"])))})
                except (KeyError, TypeError, ValueError):
                    continue
            kinds[k] = sorted(rows, key=lambda s: s["t"])[:SLOT_MAX]
        return {"on": bool(raw.get("on")), "kinds": kinds}

    def save(self, data):
        """시간표 저장. data: {"on": bool, "kinds": {종류: [{"t": "HH:MM", "n": 편수}]}} — 준 것만 바꾼다."""
        st, data = self.state(), data or {}
        if "on" in data:
            st["on"] = bool(data["on"])
        for k, rows in (data.get("kinds") or {}).items():
            if k not in NAMES:
                raise ValueError("모르는 글 종류예요")
            out, seen = [], set()
            for s in rows or []:
                try:
                    t, n = _hm(s.get("t")).strftime("%H:%M"), int(s.get("n") or 1)
                except (AttributeError, TypeError, ValueError):
                    raise ValueError(f"{NAMES[k]}: 시각은 07:30 처럼 적어 주세요")
                if not 1 <= n <= N_MAX:
                    raise ValueError(f"{NAMES[k]}: 한 시각에 1~{N_MAX}편까지 넣을 수 있어요")
                if t in seen:
                    raise ValueError(f"{NAMES[k]}: {t}이 두 번 들어 있어요")
                seen.add(t)
                out.append({"t": t, "n": n})
            if len(out) > SLOT_MAX:
                raise ValueError(f"{NAMES[k]}: 시각은 {SLOT_MAX}개까지 넣을 수 있어요")
            st["kinds"][k] = sorted(out, key=lambda s: s["t"])
        cap, tot = int(self.b.cfg()["naver_cap"]), sum(s["n"] for rows in st["kinds"].values() for s in rows)
        if tot > cap:
            raise ValueError(f"시간표를 다 더하면 하루 {tot}편인데 네이버 하루 상한은 {cap}편이에요. 편수를 줄이거나 '채널'에서 상한을 올려 주세요")
        self.db.set_setting(KEY, st)
        return dict(self.view(), msg="발행 시간표를 저장했어요" + ("" if st["on"] else " (지금은 꺼져 있어요)"))

    def count(self, kind):
        """시간표가 켜져 있을 때 그 종류의 하루 편수(칸이 없으면 0)."""
        st = self.state()
        return sum(s["n"] for s in st["kinds"].get(kind) or []) if st["on"] else 0

    # ---------- 셈 ----------
    def kind_of(self, p):
        iss = self.db.one("SELECT angle, link, source, triage FROM bl_issues WHERE id=?", (p["issue_id"],)) if p["issue_id"] else None
        return kind_key(iss["angle"], iss["link"], iss["source"], iss["triage"]) if iss else "info"

    def _posted(self, day):
        """그날 네이버에 올라간 글의 (종류, 시각)."""
        out, d = [], day.isoformat()
        for r in self.db.q("SELECT id, issue_id, naver FROM bl_posts WHERE naver LIKE '%\"posted\"%'"):
            t = str((json.loads(r["naver"]) or {}).get("posted") or "")
            if t.startswith(d):
                out.append((self.kind_of(r), datetime.fromisoformat(t)))
        return out

    @staticmethod
    def _win(s, gap):
        return timedelta(minutes=max(GRACE, int(s["n"]) * gap + 30))

    def _usage(self, slots, times, day, gap):
        """그날 올라간 시각들을 칸에 나눠 담는다(이른 칸부터, 그 칸이 열려 있던 동안에 올라간 것만)."""
        used = [0] * len(slots)
        for t in sorted(times):
            for i, s in enumerate(slots):
                st = datetime.combine(day, _hm(s["t"]))
                if st <= t < st + self._win(s, gap) and used[i] < s["n"]:
                    used[i] += 1
                    break
        return used

    def plan(self, rows, now=None, first=False):
        """기다리는 글(rows: [(글 줄, 네이버판)])의 예정 시각 {글 번호: datetime}. first=True 면 맨 앞 하나만 [(글 번호, 시각, 종류)]로.
        네이버 간격·하루 상한을 함께 셈한다. 어림값이다(노트북이 꺼져 있던 시간은 모른다)."""
        from .blog import _now
        now = now or _now()
        c, st = self.b.cfg(), self.state()
        gap, cap = int(c["naver_gap_min"]), int(c["naver_cap"])
        posted = self._posted(now.date())
        last = self.b._naver_last()
        t = max(now, datetime.fromisoformat(last) + timedelta(minutes=gap)) if last else now
        q = {}
        for r, nv in rows:
            q.setdefault(self.kind_of(r), []).append((0 if nv.get("now") else 1, str(nv.get("want") or ""), r["id"]))
        for lst in q.values():
            lst.sort()
        used, day_n = {}, {now.date(): len(posted)}

        def slot_used(d, k):
            if (d, k) not in used:
                sl = st["kinds"][k]
                used[(d, k)] = self._usage(sl, [x for kk, x in posted if kk == k], d, gap) if d == now.date() else [0] * len(sl)
            return used[(d, k)]

        def cand(k, t0):
            """종류 k의 맨 앞 글이 t0 뒤로 가장 빨리 나갈 수 있는 시각과 그 칸."""
            if q[k][0][0] == 0 or not st["on"] or not st["kinds"][k]:
                return t0, None
            d, tt = t0.date(), t0
            for _ in range(DAYS):
                u = slot_used(d, k)
                for i, s in enumerate(st["kinds"][k]):
                    a = datetime.combine(d, _hm(s["t"]))
                    if u[i] < s["n"] and tt < a + self._win(s, gap):
                        return max(tt, a), (d, i)
                d += timedelta(days=1)
                tt = datetime.combine(d, dtime.min)
            return None, None

        out = {}
        for _ in range(80):
            if not any(q.values()):
                break
            if day_n.get(t.date(), 0) >= cap:          # 하루 상한을 채운 날은 다음 날로
                t = datetime.combine(t.date() + timedelta(days=1), dtime(0, 10))
                continue
            best = None
            for k, lst in q.items():
                if lst:
                    ct, si = cand(k, t)
                    if ct is not None and (best is None or (ct, lst[0]) < (best[0], best[3])):
                        best = (ct, k, si, lst[0])
            if not best:
                break
            ct, k, si, head = best
            if day_n.get(ct.date(), 0) >= cap:
                t = datetime.combine(ct.date() + timedelta(days=1), dtime(0, 10))
                continue
            if first:
                return [(head[2], ct, k)]
            q[k].pop(0)
            out[head[2]] = ct
            if si:
                slot_used(si[0], k)[si[1]] += 1
            day_n[ct.date()] = day_n.get(ct.date(), 0) + 1
            t = ct + timedelta(minutes=gap)
        return [] if first else out

    def pick(self, rows, now=None):
        """지금 올릴 글 하나. (글 줄·네이버판, None) 또는 (None, 기다리는 이유)."""
        from .blog import _now
        now = now or _now()
        if not self.state()["on"]:
            return sorted(rows, key=lambda x: (0 if x[1].get("now") else 1, x[1]["want"]))[0], None
        nx = self.plan(rows, now, first=True)
        if not nx:
            return None, "발행 시간표에 맞는 자리가 없어 기다려요"
        pid, at, k = nx[0]
        if at <= now + timedelta(seconds=30):
            return next(x for x in rows if x[0]["id"] == pid), None
        return None, f"발행 시간표: 다음은 {when(at, now)} {NAMES[k]} 글이에요"

    def brief(self):
        """오늘 화면의 한 줄: 켜짐 여부, 하루 편수, 다음 발행 예정."""
        from .blog import _now
        st = self.state()
        tot = sum(s["n"] for rows in st["kinds"].values() for s in rows)
        out = {"on": st["on"], "total": tot, "next": None, "kind": None}
        if st["on"]:
            wait = [(r, json.loads(r["naver"])) for r in self.db.q("SELECT * FROM bl_posts WHERE naver LIKE '%\"want\"%' ORDER BY id")]
            wait = [(r, nv) for r, nv in wait if nv.get("want") and not nv.get("posted")]
            nx = self.plan(wait, _now(), first=True) if wait else []
            if nx:
                out.update(next=when(nx[0][1], _now()), kind=NAMES[nx[0][2]])
        return out

    # ---------- 화면 ----------
    def view(self):
        from .blog import _now
        now, c, st = _now(), self.b.cfg(), self.state()
        gap = int(c["naver_gap_min"])
        posted = self._posted(now.date())
        wait = [(r, json.loads(r["naver"])) for r in self.db.q("SELECT * FROM bl_posts WHERE naver LIKE '%\"want\"%' ORDER BY id")]
        wait = [(r, nv) for r, nv in wait if nv.get("want") and not nv.get("posted")]
        eta = self.plan(wait, now) if wait else {}
        week = {}                                  # 지난 7일 종류별 실제 발행 수(하루 평균을 보여 주려고)
        since = (now - timedelta(days=7)).date().isoformat()
        for r in self.db.q("SELECT id, issue_id, naver FROM bl_posts WHERE naver LIKE '%\"posted\"%'"):
            t = str((json.loads(r["naver"]) or {}).get("posted") or "")
            if since <= t[:10] < now.date().isoformat():
                k = self.kind_of(r)
                week[k] = week.get(k, 0) + 1
        kinds = []
        for k, name, what in KINDS:
            sl = st["kinds"][k]
            u = self._usage(sl, [x for kk, x in posted if kk == k], now.date(), gap)
            mine = sorted(eta[r["id"]] for r, _ in wait if r["id"] in eta and self.kind_of(r) == k)
            kinds.append({"key": k, "name": name, "what": what, "total": sum(s["n"] for s in sl),
                          "slots": [dict(s, used=u[i], to=(datetime.combine(now.date(), _hm(s["t"])) + self._win(s, gap)).strftime("%H:%M")) for i, s in enumerate(sl)],
                          "today": sum(1 for kk, _ in posted if kk == k), "wait": sum(1 for r, _ in wait if self.kind_of(r) == k),
                          "next": when(mine[0], now) if mine else None, "avg7": round(week.get(k, 0) / 7, 1)})
        hours = [0] * 24                           # 시간표대로 나가면 시간대마다 몇 편인가
        for kd in kinds:
            for s in kd["slots"]:
                a = datetime.combine(now.date(), _hm(s["t"]))
                for j in range(s["n"]):
                    hours[(a + timedelta(minutes=gap * j)).hour] += 1
        try:
            tc = self.b.rt.team.cfg()
            team = {"on": bool(tc.get("research", tc.get("open"))), "daily": int(tc.get("daily") or 0)}
        except Exception:
            team = {"on": False, "daily": 0}
        tot = sum(kd["total"] for kd in kinds)
        return {"on": st["on"], "kinds": kinds, "total": tot, "cap": int(c["naver_cap"]), "gap": gap, "after": int(c["blog_after_min"]), "hours": hours,
                "today": len(posted), "wait": len(wait), "write": {"solo": int(c["auto_posts"]), "auto_on": bool(c["auto_on"]), "team": team},
                "limits": {"slots": SLOT_MAX, "n": N_MAX, "grace": GRACE}}
