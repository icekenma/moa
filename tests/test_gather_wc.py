"""웹수집기 연결(v7.23): 같은 노트북 주소만, 읽기만, 줄 비추기·다시 받아도 겹치지 않음, 파일은 그 줄의 것만, 키는 화면·백업에 안 나감."""
import io
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from moa import gather_wc as W  # noqa: E402
from moa.db import DB  # noqa: E402
from moa.runtime import Runtime  # noqa: E402

TOK = "wc_" + "a" * 32


def _png():
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (400, 300), (200, 120, 40)).save(b, "PNG")
    return b.getvalue()


class Res:
    def __init__(self, code=200, data=None, raw=b"", ctype="application/json"):
        self.status_code, self._d, self.content, self.headers = code, data, raw, {"Content-Type": ctype}

    def json(self):
        if self._d is None:
            raise ValueError("no json")
        return self._d


@pytest.fixture
def env(tmp_path):
    rt = Runtime(DB(":memory:"), start_thread=False, data_dir=str(tmp_path))
    box = {"jobs": [{"id": "j1", "name": "공지 게시판", "mode": "list", "url": "https://example.go.kr/board", "cols": ["제목", "날짜", "첨부", "첨부_파일"],
                     "schedule": "매일 09:00", "next_run": "2026-12-12 09:00", "rows": 2, "running": False}],
           "runs": [{"id": 1, "started": "2026-12-11 09:00:01", "status": "ok", "trigger": "schedule", "total": 2, "new": 2, "message": "1쪽"}],
           "rows": [{"id": 1, "run_id": 1, "key": "k1", "first_seen": "2026-12-11 09:00:02", "data": {"제목": "공고 1", "날짜": "2026-12-10", "첨부": ["https://example.go.kr/f1"],
                                                                                                  "첨부_파일": ["downloads/공지/20261211/a.hwp", "downloads/공지/20261211/p.png"], "_idx": 0}},
                    {"id": 2, "run_id": 1, "key": "k2", "first_seen": "2026-12-11 09:00:03", "data": {"제목": "공고 2", "날짜": "2026-12-10"}}],
           "calls": [], "token": TOK, "up": True}

    def http(method, url, params=None, headers=None, **kw):
        box["calls"].append((method, url, dict(params or {})))
        assert method == "GET"
        if not box["up"]:
            raise OSError("refused")
        if (headers or {}).get("X-Link-Token") != box["token"]:
            return Res(401, {"error": "연결 키가 맞지 않습니다"})
        path = url.split("8765", 1)[1]
        p = params or {}
        if path == "/link/v1/info":
            return Res(data={"app": "WebCollector", "version": "1.1.0"})
        if path == "/link/v1/jobs":
            return Res(data={"jobs": box["jobs"]})
        if path == "/link/v1/runs":
            return Res(data={"runs": [r for r in box["runs"] if r["id"] > int(p["after"])]})
        if path == "/link/v1/rows":
            return Res(data={"rows": [r for r in box["rows"] if r["id"] > int(p["after"]) and r["run_id"] <= int(p["upto_run"])][: int(p["limit"])]})
        if path == "/link/v1/file":
            return Res(raw=_png() if p["p"].endswith(".png") else b"HWP", ctype="application/octet-stream")
        return Res(404, {"error": "없음"})
    rt.gather.wc.http = http
    return rt, box


def test_only_local_address_and_key_shape(env):
    rt, _ = env
    with pytest.raises(ValueError):
        W.local_url("http://192.168.0.10:8765")
    with pytest.raises(ValueError):
        W.local_url("https://127.0.0.1:8765")
    assert W.local_url("http://localhost:8765/") == "http://localhost:8765"
    with pytest.raises(ValueError):
        rt.gather.wc.connect({"url": "http://127.0.0.1:8765", "token": "abc"})


def test_mirror_rows_runs_files_and_no_duplicates(env):
    rt, box = env
    g = rt.gather
    g.wc.kick = lambda: True
    st = g.wc.connect({"url": "http://127.0.0.1:8765", "token": TOK})
    assert st["on"] and st["key"].endswith(TOK[-4:]) and TOK not in json.dumps(g.view(), ensure_ascii=False)
    got = g.wc.sync()
    assert got == {"jobs": 1, "rows": 2}
    v = g.view()
    j = next(x for x in v["jobs"] if x["kind"] == "wc")
    assert j["name"] == "공지 게시판" and j["sched_text"] == "매일 09:00" and j["last"]["state"] == "ok" and j["last"]["new_n"] == 2 and j["last"]["auto"] == 1
    R = g.rows(j["id"])
    assert [c[1] for c in R["cols"]] == ["제목", "날짜", "첨부", "파일"]
    r1 = next(r for r in R["rows"] if r["title"] == "공고 1")
    assert r1["files"][0]["n"] == "a.hwp" and r1["imgs"][0]["f"] and r1["_new"] and not r1["_gone"]
    assert g.img_path(j["id"], r1["imgs"][0]["f"] + "_t")
    # 다시 받아도 겹치지 않는다
    assert g.wc.sync() == {"jobs": 1, "rows": 0} and g.rows(j["id"])["match"] == 2
    # 새 실행 → 새 줄만
    box["runs"].append({"id": 2, "started": "2026-12-12 09:00:01", "status": "blocked", "trigger": "schedule", "total": 0, "message": "사람 확인"})
    box["runs"].append({"id": 3, "started": "2026-12-12 10:00:01", "status": "ok", "trigger": "manual", "total": 1, "message": ""})
    box["rows"].append({"id": 3, "run_id": 3, "key": "k3", "first_seen": "2026-12-12 10:00:02", "data": {"제목": "공고 3"}})
    assert g.wc.sync()["rows"] == 1
    R = g.rows(j["id"])
    assert [r["title"] for r in R["rows"] if r["_new"]] == ["공고 3"] and [r["state"] for r in R["runs"]][:2] == ["ok", "wall"]
    # 파일: 그 줄에 적힌 것만 받아 준다
    data, name, _ = g.wc.file(j["id"], r1["_id"], "downloads/공지/20261211/a.hwp")
    assert data == b"HWP" and name == "a.hwp"
    with pytest.raises(ValueError):
        g.wc.file(j["id"], r1["_id"], "downloads/../results.db")
    xl, _n = g.export(j["id"])
    assert xl[:2] == b"PK"


def test_read_only_no_run_no_add_and_remove_is_remembered(env):
    rt, box = env
    g = rt.gather
    g.wc.kick = lambda: True
    g.wc.connect({"url": "http://127.0.0.1:8765", "token": TOK})
    g.wc.sync()
    jid = next(x["id"] for x in g.view()["jobs"] if x["kind"] == "wc")
    n = len(box["calls"])
    g.run(jid)                      # '새로 받기' = 다시 받아 오기만. 웹수집기에 실행을 시키지 않는다
    assert all(c[1].split("8765", 1)[1].startswith("/link/v1/") for c in box["calls"])
    assert not any("/api/run" in c[1] for c in box["calls"][n:])
    with pytest.raises(ValueError):
        g.add({"kind": "wc", "cfg": {}})
    with pytest.raises(ValueError):
        g.copy(jid)
    assert not g.due(g._job(jid))
    g.remove(jid)
    g.wc.sync()
    assert not [x for x in g.view()["jobs"] if x["kind"] == "wc"]
    # 웹수집기에서 지운 수집: 결과는 남고 표시만
    g.wc.connect({"url": "http://127.0.0.1:8765", "token": TOK})
    g.wc.sync()
    box["jobs"] = []
    g.wc.sync()
    j = next(x for x in g.view()["jobs"] if x["kind"] == "wc")
    assert j["wc"]["gone"] and j["total"] == 2


def test_off_and_down_messages(env):
    rt, box = env
    g = rt.gather
    g.wc.kick = lambda: True
    g.wc.connect({"url": "http://127.0.0.1:8765", "token": TOK})
    box["up"] = False
    assert g.wc.sync() is None and g.wc.status()["ok"] is False and "꺼져" in g.wc.status()["msg"]
    box["up"], box["token"] = True, "wc_" + "b" * 32
    assert g.wc.sync() is None and "키" in g.wc.status()["msg"]
    g.wc.off()
    assert g.wc.sync() is None and not g.wc.status()["on"]
    jid = None
    for x in g.view()["jobs"]:
        jid = x["id"]
    if jid:
        with pytest.raises(ValueError):
            g.run(jid)


def test_api_routes(env):
    rt, box = env
    from moa.app import create_app
    rt.gather.wc.kick = lambda: True
    c = create_app(rt).test_client()
    assert c.post("/api/gather/wc", json={"url": "http://10.0.0.1:8765", "token": TOK}).status_code == 400
    r = c.post("/api/gather/wc", json={"url": "http://127.0.0.1:8765", "token": TOK})
    assert r.status_code == 200 and TOK not in r.get_data(as_text=True)
    rt.gather.wc.sync()
    v = c.get("/api/gather").get_json()
    j = next(x for x in v["jobs"] if x["kind"] == "wc")
    assert v["wc"]["jobs"] == 1 and TOK not in json.dumps(v)
    row = c.get(f"/api/gather/job/{j['id']}/rows").get_json()["rows"]
    rid = next(x["_id"] for x in row if x.get("files"))
    f = c.post(f"/api/gather/job/{j['id']}/row/{rid}/file", json={"p": "downloads/공지/20261211/a.hwp"})
    assert f.status_code == 200 and f.data == b"HWP" and "a.hwp" in f.headers["X-File-Name"]
    assert c.post(f"/api/gather/job/{j['id']}/row/{rid}/file", json={"p": "downloads/x.hwp"}).status_code == 400
    assert c.post("/api/gather/wc/off").status_code == 200 and c.post("/api/gather/wc/sync").status_code == 400
