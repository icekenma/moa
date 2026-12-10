"""웹수집기 연결(v7.23): 노트북에서 따로 도는 '웹데이터 자동수집기'(WebCollector) 결과를 수집 앱에 비춰 본다.

- 사용자 요청(2026-12-11): "완성되면 우석World와도 호환되도록". 웹수집기는 Edge를 직접 움직여(쪽 넘기기·상세 열기·첨부 받기·로그인 유지)
  모으는 별도 프로그램이고, 우석World는 그 결과를 **읽기만** 한다: 웹수집기의 연결 주소(/link/v1, 연결 키)에서 수집 목록·실행 기록·줄·파일을 받아
  수집 앱의 수집(kind 'wc')으로 비춘다. 우석World에서 웹수집기 수집을 실행시키거나 고치는 길은 만들지 않는다(수집 앱의 '읽기만' 선을 지킨다).
- 연결은 같은 노트북 안(127.0.0.1·localhost)으로만. 연결 키는 서버 DB 설정 `gather_wc`에만 두고 화면에는 끝 4자리만, 백업 내보내기에서 지운다.
- 받는 쪽 몫: SYNC_MIN분마다(꺼져 있으면 OFF_MIN분 간격으로만 다시 봄), 한 번에 수집마다 줄 ROWS_MAX까지, 사진은 줄마다 IMGS_MAX장(줄여 보관).
  사진이 아닌 첨부파일은 옮겨 담지 않고, 열 때 웹수집기에서 그때 받아 넘겨 준다(`file`).
- 보관본이 내 참고 자료라는 선은 그대로다(블로그 글감·그림·발행으로 넘기는 길 없음).
"""
import hashlib
import io
import json
import os
import re
import threading
import time
from datetime import datetime
from urllib.parse import urlparse

SYNC_MIN = 5            # 켜져 있을 때 받아 오는 간격(분)
OFF_MIN = 15            # 웹수집기가 꺼져 있으면 이 간격으로만 다시 본다
PAGE = 200              # 한 번에 받는 줄 수
ROWS_MAX = 2000         # 한 번 받아 올 때 수집마다 받는 줄 수 상한
IMGS_MAX = 6            # 줄마다 옮겨 담는 사진 수
IMG_BYTES = 15 * 1024 * 1024
FILE_BYTES = 60 * 1024 * 1024
IMG_EXT = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp")
STATE = {"ok": "ok", "blocked": "wall", "error": "fail", "stopped": "fail"}
DEFAULT_URL = "http://127.0.0.1:8765"


def _now():
    return datetime.now().isoformat(timespec="seconds")


def local_url(u):
    """같은 노트북 안 주소만 받는다(http://127.0.0.1:포트, http://localhost:포트)."""
    u = str(u or "").strip().rstrip("/") or DEFAULT_URL
    p = urlparse(u)
    if p.scheme != "http" or p.hostname not in ("127.0.0.1", "localhost") or p.path not in ("", "/") or p.query:
        raise ValueError("웹수집기 주소는 같은 노트북 안 주소만 넣을 수 있어요(예: http://127.0.0.1:8765)")
    return f"http://{p.hostname}:{p.port or 80}"


def _text(v):
    if isinstance(v, list):
        return "\n".join(str(x) for x in v if x not in (None, ""))
    return "" if v is None else str(v)


class WebCollectorLink:
    def __init__(self, gather, http=None):
        self.g = gather
        self.db = gather.db
        self.http = http                 # 시험용: http(method, url, **kw) -> 응답
        self._mu = threading.Lock()
        self._next = 0.0
        self.st = {"ok": None, "msg": "", "at": None, "version": "", "busy": False}

    # ---------- 설정 ----------
    def cfg(self):
        s = self.db.get_setting("gather_wc") or {}
        return {"on": bool(s.get("on")), "url": s.get("url") or DEFAULT_URL, "token": s.get("token") or "", "skip": list(s.get("skip") or [])}

    def _put(self, **kw):
        c = self.cfg()
        c.update(kw)
        self.db.set_setting("gather_wc", c)
        return c

    def status(self):
        c = self.cfg()
        n = (self.db.one("SELECT COUNT(*) AS n FROM ga_jobs WHERE kind='wc'") or {"n": 0})["n"]
        return {"on": c["on"], "url": c["url"], "key": ("…" + c["token"][-4:]) if c["token"] else "", "ok": self.st["ok"], "msg": self.st["msg"],
                "at": self.st["at"], "version": self.st["version"], "busy": self.st["busy"], "jobs": n, "every": SYNC_MIN}

    def connect(self, d):
        d = d or {}
        url = local_url(d.get("url"))
        tok = str(d.get("token") or "").strip() or self.cfg()["token"]
        if not re.fullmatch(r"wc_[A-Za-z0-9_\-]{20,80}", tok):
            raise ValueError("연결 키는 웹수집기 › 설정 › 우석World 연결에 나오는 'wc_'로 시작하는 값이에요")
        info = self._get(url, tok, "/link/v1/info")
        if info.get("app") != "WebCollector":
            raise ValueError("그 주소에서 웹수집기를 찾지 못했어요")
        self._put(on=True, url=url, token=tok, skip=[])
        self.st.update(ok=True, msg=f"웹수집기 {info.get('version', '')}와 연결했어요", version=str(info.get("version", "")))
        self.kick()
        return self.status()

    def off(self):
        self._put(on=False)
        self.st.update(ok=None, msg="연결을 껐어요. 받아 둔 결과는 그대로 있어요")
        return self.status()

    def forget(self, wc_id):
        """우석World에서 지운 웹수집기 수집은 다시 가져오지 않는다(연결을 새로 하면 풀린다)."""
        c = self.cfg()
        if wc_id and wc_id not in c["skip"]:
            self._put(skip=(c["skip"] + [wc_id])[-200:])

    # ---------- 웹수집기에 묻기 ----------
    def _req(self, url, tok, path, params=None, stream=False):
        import requests
        fn = self.http or requests.request
        try:
            r = fn("GET", url + path, params=params or {}, timeout=(3, 30), headers={"X-Link-Token": tok}, stream=stream)
        except Exception:
            raise ConnectionError("웹수집기가 꺼져 있어요. 노트북에서 웹수집기(start.bat)를 켜 두세요")
        if r.status_code in (401, 403):
            try:
                msg = r.json().get("error")
            except Exception:
                msg = ""
            raise PermissionError(msg or "연결 키가 맞지 않아요")
        if r.status_code != 200:
            raise ConnectionError(f"웹수집기가 답하지 않아요({r.status_code})")
        return r

    def _get(self, url, tok, path, params=None):
        r = self._req(url, tok, path, params)
        try:
            return r.json()
        except ValueError:
            raise ConnectionError("웹수집기의 답을 읽지 못했어요")

    # ---------- 받아 오기 ----------
    def tick(self):
        c = self.cfg()
        if not c["on"] or time.time() < self._next or self.st["busy"]:
            return
        self.kick()

    def kick(self):
        """뒤에서 한 번 받아 온다(같은 때 하나만)."""
        if self.st["busy"]:
            return False
        self._next = time.time() + SYNC_MIN * 60
        threading.Thread(target=self.sync, daemon=True, name="gather-wc").start()
        return True

    def sync(self):
        c = self.cfg()
        if not c["on"] or not self._mu.acquire(blocking=False):
            return None
        self.st["busy"] = True
        got = {"jobs": 0, "rows": 0}
        try:
            jobs = self._get(c["url"], c["token"], "/link/v1/jobs").get("jobs") or []
            seen = set()
            for wj in jobs:
                if wj.get("id") in c["skip"]:
                    continue
                seen.add(wj["id"])
                jid = self._mirror(wj)
                got["jobs"] += 1
                got["rows"] += self._pull(c, jid, wj)
            for r in self.db.q("SELECT id, cfg FROM ga_jobs WHERE kind='wc'"):           # 웹수집기에서 지운 수집: 결과는 남기고 표시만
                cfg = json.loads(r["cfg"])
                if cfg.get("wc") not in seen and not cfg.get("gone"):
                    cfg["gone"] = True
                    self.db.x("UPDATE ga_jobs SET cfg=?, on_=0 WHERE id=?", (json.dumps(cfg, ensure_ascii=False), r["id"]))
            self.st.update(ok=True, msg=f"수집 {got['jobs']}개를 확인했어요" + (f", 새 줄 {got['rows']}건" if got["rows"] else ", 새 줄 없음"), at=_now())
            return got
        except (ConnectionError, PermissionError) as e:
            self.st.update(ok=False, msg=str(e), at=_now())
            self._next = time.time() + OFF_MIN * 60
            return None
        except Exception as e:          # 모르는 오류도 화면에 남기고 다음 차례에 다시
            self.st.update(ok=False, msg=f"받아 오다 멈췄어요: {str(e)[:160]}", at=_now())
            return None
        finally:
            self.st["busy"] = False
            self._mu.release()

    def _mirror(self, wj):
        """웹수집기 수집 하나 → ga_jobs(kind 'wc') 한 줄. 열 이름은 w0, w1 …으로(우석World 칸 이름과 겹치지 않게)."""
        row = None
        for r in self.db.q("SELECT id, cfg FROM ga_jobs WHERE kind='wc'"):
            if json.loads(r["cfg"]).get("wc") == wj["id"]:
                row = r
                break
        old = json.loads(row["cfg"]) if row else {}
        names = [str(n) for n in wj.get("cols") or [] if not str(n).endswith("_파일")]
        cols = list(old.get("cols") or [])
        known = {c["name"] for c in cols}
        for n in names:
            if n not in known:
                cols.append({"id": f"w{len(cols)}", "name": n})
                known.add(n)
        cfg = {"wc": wj["id"], "mode": wj.get("mode", ""), "url": wj.get("url", ""), "cols": cols, "sched_text": wj.get("schedule") or "직접 실행",
               "next": wj.get("next_run"), "running": bool(wj.get("running")), "cur_run": old.get("cur_run", 0), "cur_row": old.get("cur_row", 0),
               "runs": old.get("runs", {}), "gone": False}
        name = str(wj.get("name") or "웹수집기")[:40]
        sched = json.dumps({"mode": "off", "time": "07:30", "dow": 0})
        if row:
            self.db.x("UPDATE ga_jobs SET name=?, cfg=?, on_=1 WHERE id=?", (name, json.dumps(cfg, ensure_ascii=False), row["id"]))
            return row["id"]
        return self.db.x("INSERT INTO ga_jobs(name,kind,cfg,sched,on_,created) VALUES(?,?,?,?,1,?)", (name, "wc", json.dumps(cfg, ensure_ascii=False), sched, _now()))

    def _save_cfg(self, jid, cfg):
        self.db.x("UPDATE ga_jobs SET cfg=? WHERE id=?", (json.dumps(cfg, ensure_ascii=False), jid))

    def _pull(self, c, jid, wj):
        cfg = json.loads(self.db.one("SELECT cfg FROM ga_jobs WHERE id=?", (jid,))["cfg"])
        runs = cfg.get("runs") or {}
        for r in self._get(c["url"], c["token"], "/link/v1/runs", {"job": wj["id"], "after": cfg.get("cur_run", 0)}).get("runs") or []:
            st = STATE.get(r.get("status"), "fail")
            if st == "ok" and not r.get("total"):
                st = "empty"
            rid = self.db.x("INSERT INTO ga_runs(job_id,ts,auto,state,n,new_n,msg) VALUES(?,?,?,?,?,?,?)",
                            (jid, str(r.get("started") or _now()).replace(" ", "T"), int(r.get("trigger") == "schedule"), st, int(r.get("total") or 0), 0, str(r.get("message") or "")[:240]))
            runs[str(r["id"])] = rid
            cfg["cur_run"] = max(int(cfg.get("cur_run") or 0), int(r["id"]))
        runs = dict(sorted(runs.items(), key=lambda kv: int(kv[0]))[-150:])
        cfg["runs"] = runs
        self._save_cfg(jid, cfg)
        if not runs:
            return 0
        upto = max(int(k) for k in runs)
        names = {c2["name"]: c2["id"] for c2 in cfg["cols"]}
        added, fresh = 0, {}
        while added < ROWS_MAX:
            rows = self._get(c["url"], c["token"], "/link/v1/rows", {"job": wj["id"], "after": cfg.get("cur_row", 0), "upto_run": upto, "limit": PAGE}).get("rows") or []
            if not rows:
                break
            for r in rows:
                gr = runs.get(str(r["run_id"])) or max(runs.values())
                d = self._row(c, jid, r, names)
                key = f"wc:{r['id']}"           # 같은 줄 거르기는 웹수집기가 한다(가격 기록처럼 같은 값을 매번 쌓는 수집도 있다)
                ts = str(r.get("first_seen") or _now()).replace(" ", "T")
                if not self.db.one("SELECT id FROM ga_rows WHERE job_id=? AND key=?", (jid, key)):
                    self.db.x("INSERT INTO ga_rows(job_id,key,data,first_run,last_run,first_ts,last_ts) VALUES(?,?,?,?,?,?,?)",
                              (jid, key, json.dumps(d, ensure_ascii=False), gr, gr, ts, ts))
                    fresh[gr] = fresh.get(gr, 0) + 1
                    added += 1
                cfg["cur_row"] = max(int(cfg.get("cur_row") or 0), int(r["id"]))
            self._save_cfg(jid, cfg)
            if len(rows) < PAGE:
                break
        for gr, n in fresh.items():
            self.db.x("UPDATE ga_runs SET new_n=new_n+? WHERE id=?", (n, gr))
        self.db.x("DELETE FROM ga_runs WHERE job_id=? AND id NOT IN (SELECT id FROM ga_runs WHERE job_id=? ORDER BY id DESC LIMIT 120)", (jid, jid))
        return added

    def _row(self, c, jid, r, names):
        data = r.get("data") or {}
        d, files, imgs = {}, [], []
        for k, v in data.items():
            if k.startswith("_"):
                continue
            if k.endswith("_파일"):
                for p in (v if isinstance(v, list) else [v]):
                    p = str(p or "")
                    if p.startswith("downloads/"):
                        (imgs if p.lower().endswith(IMG_EXT) else files).append(p)
                continue
            if k in names:
                d[names[k]] = _text(v)[:4000]
        vals = [d.get(c2) for c2 in sorted(names.values(), key=lambda x: int(x[1:]))]
        d["title"] = next((v for v in vals if v and not v.startswith(("http://", "https://", "javascript:"))), "")[:200]
        links = [v for v in [_text(data.get("상세주소"))] + vals if v and v.startswith(("http://", "https://"))]
        d["link"] = links[0] if links else ""
        if files:
            d["files"] = [{"n": p.rsplit("/", 1)[-1], "p": p} for p in files]
        if imgs:
            d["imgs"] = [x for x in (self._img(c, jid, r["id"], p) for p in imgs[:IMGS_MAX]) if x]
            for p in imgs[IMGS_MAX:]:
                d.setdefault("files", []).append({"n": p.rsplit("/", 1)[-1], "p": p})
        return d

    def _img(self, c, jid, wid, p):
        """사진 파일은 줄여서 옮겨 담는다(수집 앱의 사진 보관과 같은 모양: 긴 변 1280 + 작은 그림 360)."""
        from PIL import Image
        from .gather import IMG_SIDE, THUMB_SIDE
        try:
            r = self._req(c["url"], c["token"], "/link/v1/file", {"p": p})
            raw = r.content
            if not 0 < len(raw) <= IMG_BYTES:
                return {"p": p}
            pic = Image.open(io.BytesIO(raw))
            pic.load()
            pic = pic.convert("RGB")
            name = hashlib.sha1(f"wc:{jid}:{wid}:{p}".encode()).hexdigest()[:16]
            d = os.path.join(self.g.img_dir, str(int(jid)))
            os.makedirs(d, exist_ok=True)
            big = pic.copy()
            big.thumbnail((IMG_SIDE, IMG_SIDE))
            big.save(os.path.join(d, name + ".jpg"), "JPEG", quality=84)
            pic.thumbnail((THUMB_SIDE, THUMB_SIDE))
            pic.save(os.path.join(d, name + "_t.jpg"), "JPEG", quality=78)
            return {"f": name, "p": p, "w": big.size[0], "h": big.size[1]}
        except (ConnectionError, PermissionError):
            raise
        except Exception:
            return {"p": p}

    # ---------- 첨부파일 열기 ----------
    def file(self, jid, rid, p):
        """그 줄에 적힌 첨부파일만 웹수집기에서 받아 넘겨 준다(아무 경로나 받지 않는다)."""
        job = self.g._job(jid)
        if job["kind"] != "wc":
            raise ValueError("웹수집기 수집이 아니에요")
        r = self.db.one("SELECT data FROM ga_rows WHERE id=? AND job_id=?", (rid, jid))
        if not r:
            raise ValueError("없는 줄이에요")
        d = json.loads(r["data"])
        if p not in [f["p"] for f in d.get("files") or []] + [im.get("p") for im in d.get("imgs") or []]:
            raise ValueError("이 줄의 파일이 아니에요")
        c = self.cfg()
        if not c["token"]:
            raise ValueError("웹수집기 연결이 없어요")
        try:
            res = self._req(c["url"], c["token"], "/link/v1/file", {"p": p})
        except (ConnectionError, PermissionError) as e:
            raise ValueError(str(e))
        raw = res.content
        if len(raw) > FILE_BYTES:
            raise ValueError("파일이 너무 커요. 노트북의 웹수집기에서 여세요")
        return raw, p.rsplit("/", 1)[-1], res.headers.get("Content-Type") or "application/octet-stream"
