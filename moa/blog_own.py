"""내 자료 연동(v6.06): 우석World 안에 이미 있는 내 자료를 블로그 글감으로 자동으로 넣는다.

- 요리책(건강 > 식단)의 레시피 → '○○ 만드는 법' 글. 재료·분량·순서는 내 자료 그대로, 보관·영양 같은 보강만 웹에서 확인한다.
- 사진편집(AWS Album)의 사진 일기 → 나들이 기록 글. 일기 제목·본문·사진 메모가 뼈대이고, 내 사진이 글에 들어간다.
- 사진편집의 카메라별 사진 → '○○로 찍은 사진과 촬영 설정' 글. 평가가 끝난 사진 가운데 점수 높은 것을 쓴다.

지키는 것:
- 건강 자료 가운데 레시피만 쓴다. 몸 기록·검사 수치·식단 기록·기구 사진은 블로그로 가지 않는다.
- 사진은 얼굴이 잡힌 것·사람으로 묶인 것·휴지통에 있는 것을 빼고, 다시 저장하면서 촬영 위치 같은 꼬리 정보를 지운다.
- 사진편집 프로그램의 코드는 쓰지 않는다. 같은 노트북에서 그 프로그램이 열어 둔 주소로 목록과 줄인 그림만 읽는다.
- 비교 정리(v6.24): 지역·업종(과 가게 이름)을 적어 두면 '○○ ○○ 비교 정리' 글감이 된다. 직접 가 본 후기가 아니라 공개된 정보를 모아 견주는 글이고,
  글 첫머리에 그 사실을 밝힌다(서버가 빠지면 넣는다). 남의 후기 문장·사진은 쓰지 않고, 맛 순위를 매기지 않는다.
- 글감은 '내 자료'로 표시돼 후보에 바로 올라가고, 글은 다른 글과 똑같이 사람이 승인해야 발행된다.
"""
import json
import os
import re
import urllib.request

from .blog_usage import KINDS as USAGE_KINDS, Usage

SOURCE = "내 자료"
TEAM_SOURCE = "팀"                               # 블로그(팀)이 만든 글감 줄(team.py). 비교 정리 글감이면 아래 규칙(고지 문장·가 본 척 금지·자동 승인 제외)을 똑같이 탄다
KINDS = ("memo", "vibe", "usage", "compare", "diary", "recipe", "gear")
KIND_NAME = {"memo": "내 메모", "vibe": "바이브코딩 일지", "usage": "내 기록 사용기", "compare": "비교 정리", "recipe": "레시피", "diary": "사진 일기", "gear": "카메라별 사진"}
# 바이브코딩 일지(v7.26, 2026-12-11 사용자: "글감 섹션으로 내가 올해 Claude를 활용해서 진행했던 바이브코딩 따라 하기 관련 글은 어때" → "응"):
# 주제·메모·화면 캡처를 적어 두면 그것을 뼈대로 '따라 하기' 글을 쓴다. 우석World 프로젝트면 README 의 변경 기록 가운데 주제와 맞닿은 줄을 참고로 붙인다.
# 직장·업무 이야기, 계정·키, 판매 중인 프로그램, 블로그 자동화, 자동매매 세부는 글감 자료에서 걸러 낸다. 사람이 읽고 승인해야 나간다.
VIBE_HIDE = re.compile(r"블로그|네이버|검수|조사팀|작성팀|자동\s*발행|Ego|키|토큰|token|비밀번호|계좌|자동매매|주문|매수|매도|채용|인사혁신처|공무원|폐쇄망|업무|PhotoGrader|AWS Album|판매|크몽|사용자:", re.I)
VIBE_SHOTS = 6
PERSON = re.compile(r"사람|인물|얼굴|셀카|친구|가족|아이|아기|여자|남자|커플|우리|일행|부모|엄마|아빠|동료|손님")   # 사진 메모·제목에 이런 말이 있으면 기본으로 뺀다
GENERIC_SRC = "많이 해 먹는 집밥"                 # 처음부터 들어 있던 일반 레시피(직접 넣은 것보다 뒤에 쓴다)


class Own:
    def __init__(self, blog):
        self.b = blog
        self.fetch_img = self._fetch_img          # 시험에서 바꿔 끼운다
        self.usage = Usage(blog)                  # 내 기록으로 쓰는 사용기(v6.37)
        blog.db.x("CREATE TABLE IF NOT EXISTS bl_cmp(id INTEGER PRIMARY KEY AUTOINCREMENT, area TEXT NOT NULL, what TEXT NOT NULL, shops TEXT NOT NULL, note TEXT NOT NULL, created TEXT NOT NULL)")
        blog.db.x("CREATE TABLE IF NOT EXISTS bl_memo(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT NOT NULL, created TEXT NOT NULL)")
        blog.db.x("CREATE TABLE IF NOT EXISTS bl_vibe(id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL, shots TEXT NOT NULL, created TEXT NOT NULL)")

    # ---------- 내 메모(v6.23): 직접 겪은 일을 짧게 적어 두면 그것을 뼈대로 글을 쓴다 ----------
    def memo_list(self):
        used = self._used()
        return [dict(r, used=f"own:memo:{r['id']}" in used) for r in self.b.db.q("SELECT * FROM bl_memo ORDER BY id DESC LIMIT 60")]

    def memo_add(self, title, body):
        from .blog import _iso
        title, body = str(title or "").strip()[:80], str(body or "").strip()[:4000]
        if len(title) < 2 or len(body) < 30:
            raise ValueError("제목과 30자 이상의 메모를 적어 주세요(무엇을 했고, 어땠고, 그래서 어떻게 정했는지)")
        mid = self.b.db.x("INSERT INTO bl_memo(title, body, created) VALUES(?,?,?)", (title, body, _iso()))
        return {"id": mid, "msg": "메모를 저장했어요. 다음 글감 넣기 때 가장 먼저 글감으로 올라가요"}

    def memo_del(self, mid):
        self.b.db.x("DELETE FROM bl_memo WHERE id=?", (int(mid),))
        return {"ok": True}

    def memos(self):
        return [{"key": f"memo:{r['id']}", "kind": "memo", "title": r["title"], "keyword": r["title"], "category": "other", "angle": "직접 해 본 기록",
                 "material": f"[내 메모] {r['title']} ({r['created'][:10]} 적음)\n{r['body']}", "photos": []} for r in self.b.db.q("SELECT * FROM bl_memo ORDER BY id")]

    # ---------- 바이브코딩 일지(v7.26) ----------
    def _vibe_dir(self):
        d = os.path.join(self.b.ego.dir, "img", "vibe")
        os.makedirs(d, exist_ok=True)
        return d

    def vibe_list(self):
        used = self._used()
        return [{"id": r["id"], "project": r["project"], "title": r["title"], "created": r["created"], "shots": len(json.loads(r["shots"] or "[]")),
                 "used": f"own:vibe:{r['id']}" in used} for r in self.b.db.q("SELECT * FROM bl_vibe ORDER BY id DESC LIMIT 60")]

    def vibe_add(self, project, title, body, shots=None, ok=False):
        import base64
        import io
        from PIL import Image, ImageOps
        from .blog import _iso
        project, title, body = str(project or "").strip()[:40], str(title or "").strip()[:80], str(body or "").strip()[:5000]
        if len(project) < 2 or len(title) < 4 or len(body) < 60:
            raise ValueError("프로젝트 이름, 글 주제, 60자 이상의 메모를 적어 주세요(무엇을 만들고 싶었고, Claude에게 어떻게 요청했고, 무엇이 막혔고, 어떻게 고쳤는지)")
        shots = list(shots or [])[:VIBE_SHOTS]
        if shots and not ok:
            raise ValueError("캡처에 업무 화면·금액·이름·키가 보이지 않는지 확인하고 체크해 주세요")
        vid = self.b.db.x("INSERT INTO bl_vibe(project, title, body, shots, created) VALUES(?,?,?,?,?)", (project, title, body, "[]", _iso()))
        saved = []
        for i, sh in enumerate(shots, 1):
            data = sh.get("data") if isinstance(sh, dict) else sh
            note = str((sh.get("note") if isinstance(sh, dict) else "") or "").strip()[:80]
            try:
                im = ImageOps.exif_transpose(Image.open(io.BytesIO(base64.b64decode(str(data or "").split(",", 1)[-1])))).convert("RGB")
            except Exception:
                continue
            im.thumbnail((1600, 1600))
            f = f"v{vid}-{i}.jpg"
            im.save(os.path.join(self._vibe_dir(), f), "JPEG", quality=88)     # exif 를 넘기지 않아 촬영 정보가 남지 않는다
            saved.append({"id": vid * 100 + i, "file": f, "note": note})
        self.b.db.x("UPDATE bl_vibe SET shots=? WHERE id=?", (json.dumps(saved, ensure_ascii=False), vid))
        return {"id": vid, "msg": f"바이브코딩 일지를 저장했어요(캡처 {len(saved)}장). 다음 글감 넣기 때 올라가요"}

    def vibe_del(self, vid):
        r = self.b.db.one("SELECT shots FROM bl_vibe WHERE id=?", (int(vid),))
        for sh in json.loads((r or {}).get("shots") or "[]") if r else []:
            try:
                os.remove(os.path.join(self._vibe_dir(), sh["file"]))
            except OSError:
                pass
        self.b.db.x("DELETE FROM bl_vibe WHERE id=?", (int(vid),))
        return {"ok": True}

    def _repo_notes(self, title, body):
        """우석World 의 README 변경 기록 가운데 주제와 맞닿은 줄(가린 말이 든 줄은 뺀다)."""
        f = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "README.md")
        try:
            lines = [x.strip("- ").strip() for x in open(f, encoding="utf-8").read().splitlines() if re.match(r"\s*-\s*.+\(v\d+\.\d+", x)]
        except OSError:
            return []
        words = {w for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", title + " " + body[:400]) if w not in ("우석World", "Claude", "만들기", "바이브코딩", "따라", "하기")}
        hit = [x for x in lines if not VIBE_HIDE.search(x) and any(w in x for w in words)]
        return [x[:200] for x in hit[:20]]

    def vibes(self):
        out = []
        for r in self.b.db.q("SELECT * FROM bl_vibe ORDER BY id"):
            shots = json.loads(r["shots"] or "[]")
            mat = f"[바이브코딩 일지] 프로젝트: {r['project']} · 글 주제: {r['title']} ({r['created'][:10]} 적음)\n{r['body']}"
            if shots:
                mat += "\n[화면 캡처 차례] " + " / ".join(f"{i}. {s.get('note') or '설명 없음'}" for i, s in enumerate(shots, 1))
            if re.sub(r"\s+", "", r["project"]).lower() in ("우석world", "moa"):
                notes = self._repo_notes(r["title"], r["body"])
                if notes:
                    mat += "\n[저장소 변경 기록(참고만: 실제로 바뀐 기능 이름과 차례 확인용)]\n" + "\n".join("- " + x for x in notes)
            out.append({"key": f"vibe:{r['id']}", "kind": "vibe", "title": r["title"], "keyword": r["title"], "category": "tech", "angle": "직접 해 본 기록",
                        "material": mat, "photos": shots})
        return out

    # ---------- 비교 정리 글감(v6.24): 지역 + 업종(+ 가게 이름). 방문 후기가 아니라 공개 정보를 모아 견주는 글 ----------
    def cmp_list(self):
        self.b.db.x("UPDATE bl_issues SET category='food' WHERE source=? AND link LIKE 'own:compare:%' AND category='consumer'", (SOURCE,))      # v6.24에 올린 글감을 맛집 갈래로
        used = self._used()
        return [dict(r, shops=json.loads(r["shops"] or "[]"), used=f"own:compare:{r['id']}" in used) for r in self.b.db.q("SELECT * FROM bl_cmp ORDER BY id DESC LIMIT 60")]

    def cmp_add(self, area, what, shops="", note=""):
        from .blog import _iso
        clean = lambda v, n: re.sub(r"\s+", " ", str(v or "")).strip()[:n]
        area, what, note = clean(area, 30), clean(what, 30), clean(note, 300)
        names = list(dict.fromkeys(x for x in (clean(x, 30) for x in re.split(r"[,\n/]+", str(shops or ""))) if len(x) >= 2))
        if len(area) < 2 or len(what) < 2:
            raise ValueError("지역과 업종을 적어 주세요(예: 지역 '세종 ○○동', 업종 '양꼬치')")
        if len(names) == 1 or len(names) > 3:
            raise ValueError("가게 이름은 비워 두거나 2~3곳을 쉼표로 나눠 적어 주세요(표 한 장에 3곳까지 들어가요)")
        cid = self.b.db.x("INSERT INTO bl_cmp(area, what, shops, note, created) VALUES(?,?,?,?,?)", (area, what, json.dumps(names, ensure_ascii=False), note, _iso()))
        return {"id": cid, "msg": "비교 글감을 저장했어요. 다음 글감 넣기 때 글감으로 올라가요"}

    def cmp_del(self, cid):
        self.b.db.x("DELETE FROM bl_cmp WHERE id=?", (int(cid),))
        return {"ok": True}

    def compares(self):
        out = []
        for r in self.b.db.q("SELECT * FROM bl_cmp ORDER BY id"):
            names = json.loads(r["shops"] or "[]")
            n = len(names) or 3
            m = [f"[비교 정리] 지역: {r['area']} · 업종: {r['what']}",
                 "견줄 가게: " + (", ".join(names) if names else f"정해 두지 않음(공개 정보가 가장 잘 확인되는 {n}곳을 고릅니다)")]
            if r["note"]:
                m.append("견줄 때 볼 점: " + r["note"])
            out.append({"key": f"compare:{r['id']}", "kind": "compare", "title": f"{r['area']} {r['what']} {n}곳 비교 정리", "keyword": f"{r['area']} {r['what']}",
                        "category": "food", "angle": "비교 정리", "material": "\n".join(m), "photos": []})
        return out

    # ---------- 사진편집 프로그램에서 읽기 ----------
    def _aj(self, path):
        try:
            code, j = self.b.rt.album._get(path)
        except Exception:
            return None
        return j if code == 200 and isinstance(j, dict) else None

    def _fetch_img(self, pid):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.b.rt.album.port}/t/{int(pid)}/1600", timeout=20) as r:
            return r.read()

    def _photo_ok(self, pid):
        """글에 써도 되는 사진인가: 얼굴·사람이 없고, 지워지지 않았고, 파일이 있다. 맞으면 사진 정보, 아니면 None."""
        d = self._aj(f"/api/photo/{int(pid)}")
        if not d or d.get("trashed") or d.get("missing") or int(d.get("faces") or 0) > 0 or d.get("people"):
            return None
        return d

    # ---------- 글감 후보 ----------
    def recipes(self):
        rows = self.b.rt.health.recipes()
        rows.sort(key=lambda r: (str(r.get("src") or "") == GENERIC_SRC, -int(r.get("fav") or 0), -int(r.get("cooked") or 0), r["id"]))
        out = []
        for r in rows:
            ing, steps = r.get("ingredients") or [], r.get("steps") or []
            if len(ing) < 2 or len(steps) < 2:
                continue
            head = " · ".join(x for x in (r.get("time"), r.get("serves")) if x)
            m = [f"[요리] {r['title']}" + (f" ({head})" if head else ""), "재료: " + ", ".join(ing), "만드는 법:"]
            m += [f"{i}. {s}" for i, s in enumerate(steps, 1)]
            if r.get("memo"):
                m.append("메모: " + r["memo"])
            if r.get("tags"):
                m.append("꼬리표: " + ", ".join(r["tags"]))
            out.append({"key": f"recipe:{r['id']}", "kind": "recipe", "title": f"{r['title']} 만드는 법", "keyword": f"{r['title']} 레시피",
                        "category": "recipe", "angle": "레시피", "material": "\n".join(m), "photos": []})
        return out

    def diaries(self):
        d = self._aj("/api/diary/all")
        out = []
        for e in sorted((d or {}).get("entries") or [], key=lambda x: str(x.get("date")), reverse=True):
            title, body = str(e.get("title") or "").strip(), str(e.get("body") or "").strip()
            if not title or len(body) < 60:
                continue
            ph = []
            for it in (e.get("items") or [])[:14]:
                if isinstance(it, dict) and it.get("id") and self._photo_ok(it["id"]):
                    ph.append({"id": int(it["id"]), "note": str(it.get("note") or "")[:60]})
                if len(ph) >= 8:
                    break
            if len(ph) < 2:
                continue
            place = (str(e.get("place") or "").split() or [""])[0]         # 시·도까지만(집 근처 동 이름이 글에 나가지 않게)
            m = [f"[사진 일기] {e.get('date')} · {title}", "본문: " + body]
            if place:
                m.append("지역: " + place)
            m.append("사진(글에 들어가는 차례): " + " / ".join(f"{i}) {p['note'] or '메모 없음'}" for i, p in enumerate(ph, 1)))
            out.append({"key": f"diary:{e.get('date')}", "kind": "diary", "title": title, "keyword": title, "category": "photo", "angle": "나들이 기록",
                        "material": "\n".join(m), "photos": ph})
        return out

    def gears(self):
        cams = [c for c in ((self._aj("/api/cameras") or {}).get("cameras") or []) if isinstance(c, dict) and c.get("camera") and int(c.get("n") or 0) >= 15]
        if not cams:
            return []
        allp = (self._aj("/api/photos") or {}).get("photos") or []
        out = []
        for c in sorted(cams, key=lambda x: -int(x.get("n") or 0)):
            name = str(c["camera"])
            mine = sorted((p for p in allp if p.get("camera") == name and p.get("score") is not None and not p.get("trashed")), key=lambda p: -float(p["score"]))
            ph, lines = [], []
            for p in mine[:14]:
                d = self._photo_ok(p["id"])
                if not d:
                    continue
                note = str(d.get("title") or p.get("title") or "")[:60]
                ph.append({"id": int(p["id"]), "note": note})
                lines.append(f"{len(ph)}) \"{note}\"" + "".join(f" · {x}" for x in (d.get("lens"), d.get("expo"), d.get("comment")) if x))
                if len(ph) >= 6:
                    break
            if len(ph) < 4:
                continue
            dates = sorted(str(p.get("date")) for p in allp if p.get("camera") == name and p.get("date"))
            span = f" ({dates[0][:7]} ~ {dates[-1][:7]})" if dates else ""
            m = [f"[카메라] {name} · 이 카메라로 찍어 둔 사진 {int(c['n'])}장{span}", "사진(글에 들어가는 차례, 제목 · 렌즈 · 촬영 설정 · 한줄평):"] + lines
            out.append({"key": "gear:" + re.sub(r"[^a-z0-9]+", "", name.lower()), "kind": "gear", "title": f"{name} 로 찍은 사진 {len(ph)}장과 촬영 설정",
                        "keyword": f"{name} 사진", "category": "photo", "angle": "장비 기록", "material": "\n".join(m), "photos": ph})
        return out

    def candidates(self, kind):
        return {"memo": self.memos, "vibe": self.vibes, "usage": self.usage.candidates, "compare": self.compares, "recipe": self.recipes, "diary": self.diaries, "gear": self.gears}[kind]()

    # ---------- 글감 넣기 ----------
    def _used(self):
        return {r["link"] for r in self.b.db.q("SELECT link FROM bl_issues WHERE source=?", (SOURCE,))}

    def sync(self, force=False):
        """오늘 몫만큼 내 자료 글감을 후보에 올린다. force면 오늘 몫과 상관없이 1건 더. 돌려주는 값: {added:[제목], left:{종류: 남은 수}}"""
        from .blog import _iso, _now, norm_key
        c = self.b.cfg()
        kinds = [k for k in KINDS if c.get("own_" + k)]
        if not c["own_on"] or not kinds:
            return {"added": [], "left": {}, "msg": "내 자료 연동이 꺼져 있어요"}
        day = _now().strftime("%Y-%m-%d")
        today = (self.b.db.one("SELECT COUNT(*) n FROM bl_issues WHERE source=? AND fetched LIKE ?", (SOURCE, day + "%")) or {"n": 0})["n"]
        want = 1 if force else max(0, int(c["own_day"]) - today)
        used, pool, errs = self._used(), {}, []
        for k in kinds:
            try:
                pool[k] = [x for x in self.candidates(k) if "own:" + x["key"] not in used]
            except Exception as e:
                pool[k] = []
                errs.append(f"{KIND_NAME[k]}: {e}"[:100])
        total = (self.b.db.one("SELECT COUNT(*) n FROM bl_issues WHERE source=?", (SOURCE,)) or {"n": 0})["n"]
        added = []
        for i in range(want):
            rest = ["recipe", "gear"] if (total + i) % 2 == 0 else ["gear", "recipe"]      # 새 사진 일기가 있으면 그것부터, 나머지는 번갈아
            order = [x for x in ["memo", "vibe", "usage", "compare", "diary"] + rest if x in kinds]      # 직접 적은 메모·비교 글감이 가장 먼저
            k = next((x for x in order if pool.get(x)), None)
            if not k:
                break
            x = pool[k].pop(0)
            self.b.db.x("""INSERT INTO bl_issues(source,title,link,summary,traffic,related,nkey,pub_at,fetched,status,reason,category,angle,keyword,title_s,score,triage)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (SOURCE, x["title"], "own:" + x["key"], x["material"][:6000], "", "[]", norm_key(x["title"]), None, _iso(), "accepted",
                         KIND_NAME[x["kind"]], x["category"], x["angle"], x["keyword"], x["title"], int(c["own_score"]),
                         json.dumps({"own": {"kind": x["kind"], "photos": x["photos"], "chart": x.get("chart")}}, ensure_ascii=False)))
            added.append(x["title"])
        left = {k: len(v) for k, v in pool.items()}
        st = {"at": _iso(), "left": left, "added": added, "errors": errs}
        self.b.db.set_setting("blog_own_stat", st)
        return dict(st, msg=(f"내 자료 글감 {len(added)}건을 후보에 올렸어요" if added else "새로 올릴 내 자료 글감이 없어요"))

    def state(self):
        c = self.b.cfg()
        rows = self.b.db.q("SELECT id, title, reason, status, fetched FROM bl_issues WHERE source=? ORDER BY id DESC LIMIT 6", (SOURCE,))
        st = self.b.db.get_setting("blog_own_stat") or {}
        return {"on": bool(c["own_on"]), "day": c["own_day"], "kinds": {k: bool(c["own_" + k]) for k in KINDS}, "left": st.get("left") or {}, "at": st.get("at"),
                "errors": st.get("errors") or [], "memos": self.memo_list(), "vibes": self.vibe_list(), "usages": self.usage.list(self._used()), "usage_kinds": list(USAGE_KINDS.items()), "cmps": self.cmp_list(), "recent": [{"id": r["id"], "title": r["title"], "kind": r["reason"], "status": r["status"], "at": r["fetched"]} for r in rows]}

    # ---------- 글에 붙는 것 ----------
    def meta(self, issue_id):
        """이 이슈가 내 자료 글감이면 {"kind", "photos", "material"}, 아니면 None."""
        r = self.b.db.one("SELECT source, summary, triage FROM bl_issues WHERE id=?", (issue_id,)) if issue_id else None
        if not r or r["source"] not in (SOURCE, TEAM_SOURCE):
            return None
        try:
            o = (json.loads(r["triage"] or "{}") or {}).get("own") or {}
        except ValueError:
            o = {}
        if r["source"] == TEAM_SOURCE and o.get("kind") != "compare":      # 블로그(팀) 글감은 비교 정리 글감만 내 자료 규칙을 탄다(v6.84). 나머지 팀 글감은 뉴스 이슈다
            return None
        return {"kind": o.get("kind") or "recipe", "photos": o.get("photos") or [], "material": r["summary"] or "", "chart": o.get("chart")}

    def dropped(self, nv, photos):
        """글에 넣지 않을 사진 번호. 사람이 확정했으면 그 선택, 아니면 메모에 사람을 가리키는 말이 있는 사진."""
        if (nv or {}).get("own_ok"):
            return {int(x) for x in (nv.get("own_drop") or [])}
        return {int(p["id"]) for p in photos if PERSON.search(str(p.get("note") or ""))}

    def confirm(self, pid, keep):
        """사람이 글에 넣을 내 사진을 확정한다(v6.07). 얼굴 찾기는 멀리 찍힌 사람을 놓치므로, 확정 전에는 네이버에 올리지 않는다."""
        from .blog import _iso
        p = self.b.post_row(pid)
        nv = json.loads(p["naver"] or "null")
        m = self.meta(p["issue_id"])
        if not nv or not m or not m["photos"]:
            raise ValueError("내 사진이 들어가는 글이 아니에요")
        if nv.get("posted"):
            raise ValueError("이미 네이버에 올린 글이에요")
        keep = {int(x) for x in (keep or [])}
        nv["own_drop"] = [int(x["id"]) for x in m["photos"] if int(x["id"]) not in keep]
        nv["own_ok"] = _iso()
        self.b.db.x("UPDATE bl_posts SET naver=?, updated=? WHERE id=?", (json.dumps(nv, ensure_ascii=False), _iso(), p["id"]))
        n = len(m["photos"]) - len(nv["own_drop"])
        return {"ok": True, "msg": f"내 사진 {n}장을 넣기로 했어요" if n else "내 사진 없이 올리기로 했어요(무료 사진이 들어가요)"}

    def photo_files(self, pid, issue_id, out_dir):
        """이 글의 내 사진을 받아 저장한다(다시 저장하면서 촬영 정보는 지워진다). [(파일, 메모, 사진 번호)]. 받아 둔 것은 다시 받지 않는다."""
        from . import blog_cards as BC
        m = self.meta(issue_id)
        out = []
        for i, ph in enumerate((m or {}).get("photos") or [], 1):
            f = os.path.join(out_dir, f"p{int(pid)}-own{i}.jpg")
            if not os.path.isfile(f):
                try:
                    if ph.get("file"):                    # 바이브코딩 일지의 화면 캡처(v7.26): 받아 둔 파일
                        with open(os.path.join(self._vibe_dir(), os.path.basename(ph["file"])), "rb") as fh:
                            BC.save_art(fh.read(), f)
                        out.append((f, str(ph.get("note") or ""), int(ph["id"])))
                        continue
                    if not self._photo_ok(ph["id"]):          # 넣은 뒤에 얼굴이 잡혔거나 지운 사진은 뺀다
                        continue
                    BC.save_art(self.fetch_img(ph["id"]), f)
                except Exception:
                    continue
            out.append((f, str(ph.get("note") or ""), int(ph["id"])))
        return out
