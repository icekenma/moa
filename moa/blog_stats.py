"""블로그 통계(v6.10): 네이버 블로그에 올린 글의 조회수를 글마다 읽어 날마다 적어 두고, 통계 화면에 쓸 값을 만든다.

- 읽는 곳: 내 블로그의 모바일 글 목록(m.blog.naver.com/api/blogs/<아이디>/post-list). 글마다 누적 조회수(readCount)·공감·댓글이 들어 있다.
  먼저 그냥 읽어 보고, 조회수가 안 오면 노트북 Ego Lite(내 로그인)로 같은 목록을 읽는다. 읽기만 한다.
- 네이버는 누적 조회수만 주므로, 하루에 한 줄씩 적어 둔 값의 차이로 '그날 늘어난 조회'를 센다(적기 시작한 다음 날부터 보인다).
- 하루 몇 번만 읽는다(PULL_GAP_H). 실패해도 그 시간 안에는 다시 하지 않는다.
"""
import json
import re
from datetime import datetime, timedelta
from html import unescape

PULL_GAP_H = 4
PAGES = 4                                     # 한 번에 30개씩, 최근 120개까지
AGES = {"01": "12세 이하", "02": "13~18", "03": "19~24", "04": "25~29", "05": "30~34", "06": "35~39", "07": "40~44", "08": "45~49", "09": "50~54", "10": "55~59", "11": "60세 이상"}


def stat_sets(text):
    """네이버 통계 답 → {자료 이름: 줄 목록(dict) 또는 값}. 모양이 다르면 {}."""
    try:
        lst = ((json.loads(text or "") or {}).get("result") or {}).get("statDataList") or []
    except (ValueError, AttributeError):
        return {}
    out = {}
    for sd in lst:
        if not isinstance(sd, dict) or not sd.get("dataId"):
            continue
        d = sd.get("data") or {}
        rows = d.get("rows")
        if isinstance(rows, dict) and rows:
            n = max((len(v) for v in rows.values() if isinstance(v, list)), default=0)
            out[sd["dataId"]] = [{k: (v[i] if isinstance(v, list) and i < len(v) else None) for k, v in rows.items()} for i in range(n)]
        elif "value" in d:
            out[sd["dataId"]] = d["value"]
    return out


class Stats:
    def __init__(self, blog):
        self.b = blog
        blog.db.x("CREATE TABLE IF NOT EXISTS bl_nday(day TEXT PRIMARY KEY, data TEXT NOT NULL)")      # 네이버 통계 화면의 하루치(조회·방문자·유입·검색어·성별연령·기기)
        blog.db.x("""CREATE TABLE IF NOT EXISTS bl_nstat(day TEXT NOT NULL, log_no TEXT NOT NULL, title TEXT, cat TEXT, added TEXT,
                     views INTEGER NOT NULL DEFAULT 0, likes INTEGER NOT NULL DEFAULT 0, comments INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(day, log_no))""")

    # ---------- 읽기 ----------
    def _blog_id(self):
        bid = str((self.b.db.get_setting("blog_naver") or {}).get("blog") or "")
        return bid if re.fullmatch(r"[A-Za-z0-9_\-]{2,40}", bid) else ""

    def _plain(self, bid):
        out = []
        for page in range(1, PAGES + 1):
            r = self.b.http("GET", f"https://m.blog.naver.com/api/blogs/{bid}/post-list", params={"categoryNo": 0, "itemCount": 30, "page": page},
                            headers={"Referer": f"https://m.blog.naver.com/{bid}", "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15"}, timeout=12)
            items = ((r.json() or {}).get("result") or {}).get("items") or []
            out += items
            if len(items) < 30:
                break
        return out

    @staticmethod
    def _rows(items):
        rows = []
        for x in items or []:
            if not isinstance(x, dict) or not x.get("logNo") or x.get("readCount") is None:
                continue
            try:
                added = datetime.fromtimestamp(int(x.get("addDate")) / 1000).strftime("%Y-%m-%d") if x.get("addDate") else ""
            except (ValueError, OSError, TypeError):
                added = ""
            rows.append({"log_no": str(x["logNo"]), "title": unescape(str(x.get("titleWithInspectMessage") or x.get("title") or ""))[:120],
                         "cat": str(x.get("categoryName") or "")[:40], "added": added, "views": max(0, int(x.get("readCount") or 0)),
                         "likes": max(0, int(x.get("sympathyCnt") or 0)), "comments": max(0, int(x.get("commentCnt") or 0))})
        return rows

    def pull(self):
        """지금 조회수를 읽어 오늘 줄에 적는다. {n, via} 또는 ValueError."""
        from .blog import _iso, _now
        bid = self._blog_id()
        if not bid:
            raise ValueError("네이버 블로그 아이디를 아직 몰라요. 채널 탭에서 '네이버 메뉴 맞추기'를 한 번 해 주세요")
        self.b.db.set_setting("blog_nstat_last", dict(self.b.db.get_setting("blog_nstat_last") or {}, tried=_iso()))
        rows, via, err = [], "", ""
        try:
            rows, via = self._rows(self._plain(bid)), "바로 읽기"
        except Exception as e:
            err = str(e)[:120]
        if not rows and self.b.ego.ready():
            try:
                got = self.b.ego.naver_stats(bid, PAGES)
                rows, via = self._rows(got.get("items")), "Ego Lite"
                self.b.naver_cats_apply(bid, got.get("cats"))          # 네이버에서 만든 카테고리도 알아 둔다
            except Exception as e:
                err = str(e)[:120]
        if not rows:
            msg = "조회수를 읽지 못했어요" + (f"({err})" if err else "") + ". Ego Lite가 켜져 있고 네이버에 로그인돼 있는지 확인해 주세요"
            self.b.db.set_setting("blog_nstat_last", {"tried": _iso(), "error": msg})
            raise ValueError(msg)
        day = _now().strftime("%Y-%m-%d")
        for r in rows:
            self.b.db.x("INSERT OR REPLACE INTO bl_nstat(day,log_no,title,cat,added,views,likes,comments) VALUES(?,?,?,?,?,?,?,?)",
                        (day, r["log_no"], r["title"], r["cat"], r["added"], r["views"], r["likes"], r["comments"]))
        more = ""
        if self.b.ego.ready():                    # 유입 경로·검색어·방문자는 통계 화면에서(내 로그인 필요)
            try:
                self.pull_days(bid)
            except Exception as e:
                more = str(e)[:120]
        self.b.db.set_setting("blog_nstat_last", {"tried": _iso(), "at": _iso(), "n": len(rows), "via": via, "more": more})
        return {"n": len(rows), "via": via, "msg": f"글 {len(rows)}개의 조회수를 읽었어요"}

    # ---------- 통계 화면의 하루치(v6.11) ----------
    def _day(self, day):
        r = self.b.db.one("SELECT data FROM bl_nday WHERE day=?", (day,))
        try:
            return json.loads(r["data"]) if r else {}
        except ValueError:
            return {}

    def _save_day(self, day, d):
        self.b.db.x("INSERT OR REPLACE INTO bl_nday(day, data) VALUES(?,?)", (day, json.dumps(d, ensure_ascii=False)))

    @staticmethod
    def _int(v):
        try:
            return max(0, int(float(v)))
        except (TypeError, ValueError):
            return 0

    def _fill(self, day, sets, final):
        """하루치 자료 묶음(daily·search·demo·device의 답)을 그날 줄에 적는다."""
        I, d = self._int, self._day(day)
        dash = sets.get("dashboard") if isinstance(sets.get("dashboard"), dict) else {}
        if dash:
            d.update(cv=I(dash.get("dailyCv")), like=I(dash.get("dailyLike")), comment=I(dash.get("dailyComment")))
            try:
                d["rel"] = int(dash.get("dailyRelationDelta") or 0)
            except (TypeError, ValueError):
                d["rel"] = 0
        if isinstance(sets.get("refererTotal"), list):
            d["ref"] = [{"name": str(r.get("referrerDomain"))[:60], "search": str(r.get("referrerSearchEngine")) == "1", "cv": I(r.get("cv"))}
                        for r in sets["refererTotal"] if r.get("referrerDomain") and I(r.get("cv"))][:30]
        if isinstance(sets.get("refererDetail"), list) and "refererSearch" not in sets:
            d["ref_urls"] = [{"url": str(r.get("referrerUrl"))[:300], "cv": I(r.get("cv"))} for r in sets["refererDetail"] if r.get("referrerUrl") and I(r.get("cv"))][:20]
        if isinstance(sets.get("refererSearch"), list):
            d["q"] = [{"q": str(r.get("searchQuery"))[:80], "cv": I(r.get("cv"))} for r in sets["refererSearch"] if r.get("searchQuery") and I(r.get("cv"))][:50]
        if isinstance(sets.get("rankCv"), list):
            d["rank"] = [{"no": (re.search(r"(\d{9,})", str(r.get("uri") or "")) or [None, ""])[1], "title": str(r.get("title") or "")[:120], "cv": I(r.get("cv"))}
                         for r in sets["rankCv"] if I(r.get("cv"))][:50]
        if isinstance(sets.get("demo"), list) and "device" not in sets:
            d["demo"] = [{"age": str(r.get("age")), "m": I(r.get("m")), "f": I(r.get("f"))} for r in sets["demo"] if r.get("age")]
        if isinstance(sets.get("device"), list) and sets["device"]:
            d["device"] = {"pc": I(sets["device"][0].get("pc")), "mobile": I(sets["device"][0].get("mobile"))}
        d["final"] = bool(final)
        self._save_day(day, d)

    def pull_days(self, bid):
        """오늘 치와(아직 마감 전이면) 어제 치 통계 화면 자료를 읽어 적는다. 지난 15일의 하루 조회수·방문자수도 같이 맞춘다."""
        from .blog import _now
        D, Y = _now().strftime("%Y-%m-%d"), (_now() - timedelta(days=1)).strftime("%Y-%m-%d")
        q = lambda path, day, extra="": f"/api/blog/{path}?timeDimension=DATE&startDate={day}{extra}&exclude="      # noqa: E731
        want = {"daily": q("daily/cv", D), "search": q("user/referer/search", D), "demo": q("user/demoCv", D), "device": q("user/device/mobile", D), "uv": q("visit/uv", D)}
        if not self._day(Y).get("final"):
            want.update({"y_daily": q("daily/cv", Y), "y_search": q("user/referer/search", Y), "y_demo": q("user/demoCv", Y), "y_device": q("user/device/mobile", Y)})
        r = self.b.ego.naver_stat_api(bid, want)
        if r.get("error"):
            raise ValueError(r["error"])
        got = {k: stat_sets(v) for k, v in (r.get("data") or {}).items()}
        if not got.get("daily"):
            raise ValueError("통계 화면 자료를 읽지 못했어요")
        for pre, day, final in (("", D, False), ("y_", Y, True)):
            if not got.get(pre + "daily"):
                continue
            for name in ("daily", "search", "demo", "device"):
                self._fill(day, got.get(pre + name) or {}, final)
        for key, col, src in (("cv", "cv", (got["daily"].get("cv") or [])), ("uv", "total", ((got.get("uv") or {}).get("uv") or []))):
            for row in src if isinstance(src, list) else []:                    # 지난 15일의 하루 합계(네이버가 센 값)
                day = str(row.get("date") or "")
                if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) and (day != D or key == "cv"):
                    d = self._day(day)
                    if d.get(key) != self._int(row.get(col)):
                        d[key] = self._int(row.get(col))
                        d.setdefault("final", day < D)
                        self._save_day(day, d)

    def due(self):
        """지금 자동으로 읽을 때인가(아침 7시~밤 12시, 지난 시도에서 PULL_GAP_H시간 뒤)."""
        from .blog import _now
        if not self._blog_id() or not 7 <= _now().hour <= 23:
            return False
        t = (self.b.db.get_setting("blog_nstat_last") or {}).get("tried")
        try:
            return not t or _now() - datetime.fromisoformat(t) >= timedelta(hours=PULL_GAP_H)
        except ValueError:
            return True

    # ---------- 화면에 쓸 값 ----------
    def _latest(self):
        d = self.b.db.one("SELECT MAX(day) d FROM bl_nstat")
        return (d or {}).get("d")

    def by_pid(self):
        """우석World 글 번호 → 네이버 조회수. 네이버 주소의 글 번호로 맞추고, 주소가 없으면 제목으로 맞춘다."""
        day = self._latest()
        if not day:
            return {}
        rows = self.b.db.q("SELECT log_no, title, views FROM bl_nstat WHERE day=?", (day,))
        by_no, by_title = {r["log_no"]: r for r in rows}, {re.sub(r"\s+", "", r["title"] or ""): r for r in rows}
        out = {}
        for p in self.b.db.q("SELECT id, naver FROM bl_posts WHERE naver IS NOT NULL"):
            try:
                nv = json.loads(p["naver"] or "null") or {}
            except ValueError:
                continue
            if not nv.get("posted"):
                continue
            m = re.search(r"(\d{9,})", str(nv.get("url") or ""))
            r = (by_no.get(m.group(1)) if m else None) or by_title.get(re.sub(r"\s+", "", str(nv.get("title") or "")))
            if r:
                out[p["id"]] = {"views": r["views"], "log_no": r["log_no"]}
        return out

    def view(self):
        from .blog import _now
        last = self.b.db.get_setting("blog_nstat_last") or {}
        bid = self._blog_id()
        days = [r["day"] for r in self.b.db.q("SELECT DISTINCT day FROM bl_nstat ORDER BY day")]
        out = {"blog": bid, "last": last, "days": len(days), "posts": [], "daily": [], "cats": [], "total": None, "google": None}
        perf = self.b.db.get_setting("blog_perf") or {}
        if perf.get("cats"):
            c = perf["cats"].values()
            out["google"] = {"at": perf.get("at"), "posts": sum(x.get("posts", 0) for x in c), "clicks": sum(x.get("clicks", 0) for x in c), "impr": sum(x.get("impr", 0) for x in c)}
        since = (_now() - timedelta(days=30)).strftime("%Y-%m-%d")
        nd = []
        for r in self.b.db.q("SELECT day, data FROM bl_nday WHERE day >= ? ORDER BY day", (since,)):
            try:
                nd.append(dict(json.loads(r["data"]), day=r["day"]))
            except ValueError:
                continue
        out["nd"], out["ages"] = nd, AGES
        try:
            out["cover"] = self.b.concept.view()        # 대표 그림 컨셉 2주 점검(v7.46)
        except Exception:
            out["cover"] = None
        if not days:
            return out
        snap = {d: {r["log_no"]: r for r in self.b.db.q("SELECT * FROM bl_nstat WHERE day=?", (d,))} for d in days[-15:]}
        use = days[-15:]

        def gain(d_now, d_prev):
            """d_prev → d_now 사이에 늘어난 조회(글마다). 그 사이에 새로 올린 글은 전체 조회가 늘어난 것."""
            g = {}
            for no, r in snap[d_now].items():
                old = snap[d_prev].get(no)
                if old:
                    g[no] = max(0, r["views"] - old["views"])
                elif (r["added"] or "") > d_prev:
                    g[no] = r["views"]
            return g
        gains = {use[i]: gain(use[i], use[i - 1]) for i in range(1, len(use))}
        out["daily"] = [{"day": d, "views": sum(g.values())} for d, g in gains.items()][-14:]
        cur, today = snap[use[-1]], use[-1]
        nmap = {x["day"]: x for x in nd}
        if any("cv" in x for x in nd):            # 네이버가 센 하루 조회수가 있으면 그것을 쓴다(적어 둔 값의 차이보다 정확)
            out["daily"] = [{"day": x["day"], "views": x.get("cv", 0)} for x in nd if "cv" in x][-15:]
        # 그날 조회 가운데 '그날 올린 글'의 몫(v6.66): 글마다의 그날 조회는 네이버 순위표가 있으면 그것, 없으면 적어 둔 값의 차이. 둘 다 없는 날은 모름(None)
        born = {no: str(r["added"] or "")[:10] for d in use for no, r in snap[d].items()}
        for x in out["daily"]:
            rank = (nmap.get(x["day"]) or {}).get("rank")
            per = {r["no"]: r.get("cv", 0) for r in rank if r.get("no")} if rank else gains.get(x["day"])
            x["new"] = None if per is None else min(x["views"], sum(v for no, v in per.items() if born.get(no) == x["day"]))
        rank_today = {r["no"]: r["cv"] for r in (nmap.get(today) or {}).get("rank") or [] if r.get("no")}
        week = _now() - timedelta(days=7)
        pid = {v["log_no"]: k for k, v in self.by_pid().items()}
        for no, r in cur.items():
            d7 = sum(g.get(no, 0) for d, g in gains.items() if d > week.strftime("%Y-%m-%d")) if gains else None
            out["posts"].append({"log_no": no, "title": r["title"], "cat": r["cat"], "added": r["added"], "views": r["views"], "likes": r["likes"], "comments": r["comments"],
                                 "d1": rank_today.get(no, 0) if today in nmap and "rank" in nmap[today] else (gains[today].get(no, 0) if today in gains else None), "d7": d7,
                                 "url": f"https://blog.naver.com/{bid}/{no}" if bid else "", "pid": pid.get(no)})
        out["posts"].sort(key=lambda x: (-x["views"], x["added"]))
        cats = {}
        for p in out["posts"]:
            c = cats.setdefault(p["cat"] or "기타", {"name": p["cat"] or "기타", "posts": 0, "views": 0})
            c["posts"] += 1
            c["views"] += p["views"]
        for name in ((self.b.db.get_setting("blog_naver") or {}).get("cats") or {}):      # 아직 글이 없는 카테고리도 보여 준다
            cats.setdefault(name, {"name": name, "posts": 0, "views": 0})
        out["cats"] = sorted(({**c, "avg": round(c["views"] / c["posts"], 1) if c["posts"] else 0} for c in cats.values()), key=lambda c: (-c["avg"], -c["posts"]))
        n, tot = len(out["posts"]), sum(p["views"] for p in out["posts"])
        out["total"] = {"day": today, "posts": n, "views": tot, "avg": round(tot / n, 1) if n else 0,
                        "d1": nmap[today]["cv"] if "cv" in (nmap.get(today) or {}) else (sum(gains[today].values()) if today in gains else None),
                        "uv": (nmap.get(today) or {}).get("uv"),
                        "d7": sum(x["views"] for x in out["daily"][-7:]) if out["daily"] else None,
                        "zero": sum(1 for p in out["posts"] if p["views"] == 0)}
        return out
