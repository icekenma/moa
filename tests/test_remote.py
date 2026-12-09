"""화면 리모콘: 켤 때 비밀번호, 10분 뒤 꺼짐, 누르기·굴리기만(키보드 없음), 화면 사진, API."""
import io
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from moa import remote as RM  # noqa: E402
from moa.app import create_app  # noqa: E402
from moa.auth import AuthError  # noqa: E402
from moa.db import DB  # noqa: E402
from moa.runtime import Runtime  # noqa: E402

PW = "tkfkd-9173"


class FakeScreen:
    def __init__(self, w=2560, h=1440):
        self.w, self.h, self.did, self.fail = w, h, [], False

    def size(self):
        return self.w, self.h

    def grab(self):
        if self.fail:
            raise OSError("screen grab failed")
        from PIL import Image
        return Image.new("RGB", (self.w, self.h), (30, 60, 90))

    def click(self, x, y, double=False, right=False):
        self.did.append(("click", x, y, double) + (("right",) if right else ()))

    def wheel(self, x, y, notches):
        self.did.append(("wheel", x, y, notches))


@pytest.fixture
def env(tmp_path, monkeypatch):
    rt = Runtime(DB(":memory:"), start_thread=False, data_dir=str(tmp_path))
    sent = []
    monkeypatch.setattr(rt, "notify", lambda msg, cat="info", title=None, **kw: sent.append((cat, msg, kw.get("link"))))
    scr = FakeScreen()
    rt.remote = RM.Remote(rt, scr)
    c = create_app(rt).test_client()
    assert c.post("/api/auth/setup", json={"password": PW}).status_code == 200
    monkeypatch.setattr(RM, "TAP_GAP", 0)
    return rt, scr, c, sent


def test_off_by_default_and_needs_password(env):
    rt, scr, c, sent = env
    s = c.get("/api/remote").get_json()
    assert s["ok"] and not s["on"] and s["min"] == RM.ARM_MIN and s["monitors"] == 1
    scr.monitors = lambda: 2
    assert c.get("/api/remote").get_json()["monitors"] == 2          # 모니터가 여러 대면 화면에 알린다(주 화면만 보임)
    assert c.get("/api/remote/frame").status_code == 400            # 꺼져 있으면 화면도 안 준다
    assert c.post("/api/remote/tap", json={"x": 0.5, "y": 0.5}).status_code == 400
    assert c.post("/api/remote/scroll", json={"x": 0.5, "y": 0.5, "dy": 3}).status_code == 400
    assert scr.did == []
    assert c.post("/api/remote/start", json={}).status_code == 403   # 비밀번호 없이 못 켠다
    r = c.post("/api/remote/start", json={"password": "wrong-pass"})
    assert r.status_code == 403 and r.get_json()["code"] == "password"
    assert not rt.remote.armed() and sent == []
    assert rt.auth.conf().get("fails") == 1                          # 틀린 횟수는 앱 잠금과 같이 센다


def test_start_notifies_and_expires(env, monkeypatch):
    rt, scr, c, sent = env
    s = c.post("/api/remote/start", json={"password": PW}).get_json()
    assert s["on"] and RM.ARM_MIN * 60 - 3 <= s["left"] <= RM.ARM_MIN * 60
    assert sent and sent[0][0] == "urgent" and sent[0][2] == "#remote"       # 켜질 때마다 끌 수 없는 알림
    assert c.get("/api/world").get_json()["apps"]["remote"]["on"] is True
    real = RM.time.time
    monkeypatch.setattr(RM.time, "time", lambda: real() + RM.ARM_MIN * 60 + 1)
    assert not rt.remote.armed()
    assert c.post("/api/remote/tap", json={"x": 0.1, "y": 0.1}).status_code == 400
    assert scr.did == []


def test_tap_scroll_and_limits(env, monkeypatch):
    rt, scr, c, _ = env
    c.post("/api/remote/start", json={"password": PW})
    assert c.post("/api/remote/tap", json={"x": 0.5, "y": 0.25}).get_json()["taps"] == 1
    assert scr.did[-1] == ("click", 1280, 360, False)
    c.post("/api/remote/tap", json={"x": 1, "y": 1, "kind": "double"})
    assert scr.did[-1] == ("click", 2559, 1439, True)                 # 화면 끝은 안쪽으로
    c.post("/api/remote/tap", json={"x": 0.25, "y": 0.5, "kind": "right"})
    assert scr.did[-1] == ("click", 640, 720, False, "right")         # 꾹 누르기 = 오른쪽 누르기(메뉴)
    c.post("/api/remote/scroll", json={"x": 0.5, "y": 0.5, "dy": 3})
    assert scr.did[-1] == ("wheel", 1280, 720, -3)                    # 아래로 내려 보기 = 휠을 아래로
    n = len(scr.did)
    for bad in ({"x": 1.2, "y": 0.5}, {"x": -0.1, "y": 0.5}, {"x": "a", "y": 0.5}, {"x": 0.5, "y": 0.5, "kind": "drag"}, {"x": 0.5, "y": 0.5, "kind": "type"}):
        assert c.post("/api/remote/tap", json=bad).status_code == 400
    for bad in (0, 9, "x"):
        assert c.post("/api/remote/scroll", json={"x": 0.5, "y": 0.5, "dy": bad}).status_code == 400
    assert len(scr.did) == n
    monkeypatch.setattr(RM, "TAP_MAX", 5)
    assert c.post("/api/remote/tap", json={"x": 0.5, "y": 0.5}).status_code == 200
    assert c.post("/api/remote/tap", json={"x": 0.5, "y": 0.5}).status_code == 400      # 한 번 켠 동안의 횟수 상한
    monkeypatch.setattr(RM, "TAP_GAP", 60)
    monkeypatch.setattr(RM, "TAP_MAX", 300)
    assert c.post("/api/remote/tap", json={"x": 0.5, "y": 0.5}).status_code == 400      # 너무 빠른 누르기
    assert c.post("/api/remote/stop").get_json()["on"] is False
    assert c.get("/api/remote/frame").status_code == 400


def test_frame_is_jpeg_and_scaled(env):
    rt, scr, c, _ = env
    c.post("/api/remote/start", json={"password": PW})
    from PIL import Image
    r = c.get("/api/remote/frame?w=800")
    assert r.status_code == 200 and r.mimetype == "image/jpeg" and r.headers["Cache-Control"] == "no-store"
    assert Image.open(io.BytesIO(r.data)).size == (800, 450)
    assert Image.open(io.BytesIO(c.get("/api/remote/frame?w=99999").data)).width == RM.FRAME_W[1]
    assert Image.open(io.BytesIO(c.get("/api/remote/frame?w=10").data)).width == RM.FRAME_W[0]
    scr.fail = True
    rt.remote._frame = (0.0, 0, b"")
    r = c.get("/api/remote/frame?w=800")
    assert r.status_code == 400 and "잠겨" in r.get_json()["error"]


def test_remote_needs_app_lock_from_outside(env):
    """밖에서 오는 요청은 접속 토큰 + 열린 세션이 있어야 하고, 그래도 켜려면 비밀번호를 다시 넣어야 한다."""
    rt, scr, c, _ = env
    out = {"REMOTE_ADDR": "100.64.0.9"}
    assert c.get("/api/remote", environ_overrides=out).status_code == 401
    assert c.post("/api/remote/start", json={"password": PW}, environ_overrides=out).status_code == 401
    assert not rt.remote.armed()


def test_unsupported_server_and_no_password(tmp_path):
    rt = Runtime(DB(":memory:"), start_thread=False, data_dir=str(tmp_path))
    rt.remote = RM.Remote(rt, None)
    if os.name != "nt":
        assert rt.remote.screen is None
        with pytest.raises(RM.RemoteError):
            rt.remote.start(PW)
    scr = FakeScreen()
    rt.remote = RM.Remote(rt, scr)
    create_app(rt)
    with pytest.raises(RM.RemoteError):          # 앱 비밀번호가 없으면 켤 수 없다
        rt.remote.start(PW)
    rt.auth.setup(PW)
    with pytest.raises(AuthError):
        rt.remote.start("")
    assert not rt.remote.armed()


def test_no_keyboard_path():
    """글자 입력을 만들지 않는다: 서버 코드에 키보드 입력 호출이 없고, 화면에도 글자를 보내는 길이 없다."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    src = open(os.path.join(root, "moa", "remote.py"), encoding="utf-8").read()
    code = "\n".join(ln.split("#", 1)[0] for ln in src.split('"""', 2)[2].splitlines())
    for word in ("keybd_event", "SendInput", "VkKeyScan", "pyautogui", "keyboard", "typewrite", "WM_CHAR", "WM_KEYDOWN"):
        assert word not in code, word
    assert RM.KINDS == ("tap", "double", "right")
    js = open(os.path.join(root, "docs", "remote.js"), encoding="utf-8").read()
    assert set(re.findall(r'"/api/remote/([a-z]+)', js)) <= {"tap", "scroll", "stop", "start", "audio"}          # audio = 소리 듣기 켜고 끄기(v6.60, 글자 입력 아님)
    assert "/api/remote/frame" in js


def test_fish_login_note_links_to_remote(env):
    rt, scr, c, sent = env
    c.post("/api/blog/auto/log", json={"wrote": 1, "art": 0, "asks": 2, "note": "fish.audio 로그인이 풀려 있어 삽화를 못 만듦"})
    assert [s for s in sent if s[0] == "blog" and s[2] == "#remote"]
    n = len(sent)
    c.post("/api/blog/auto/log", json={"wrote": 1, "art": 1, "asks": 1, "note": ""})
    assert len(sent) == n


def test_audio_only_while_armed_and_streams_chunks(env, monkeypatch):
    """v6.60 소리 듣기: 리모콘이 켜져 있을 때만 켜지고, 조각 번호를 따라 이어 받는다. 끄면 멈춘다. 마이크를 여는 코드는 없다."""
    import struct, time as _t
    from moa import remote_audio as RA
    rt, scr, c, sent = env
    r = rt.remote
    with pytest.raises(RM.RemoteError):
        r.audio_set(True)                                   # 꺼져 있으면 못 켠다

    class Src:
        ch, bits, is_float, step, n = 2, 16, False, 3, 0
        def open(self): return 16000
        def read(self):
            self.n += 1
            return struct.pack("<4h", 100, 300, -50, 50) * 2400 if self.n < 40 else b""
        def close(self): self.closed = True
    src = Src()
    r.audio = RA.Audio(source=lambda: src, keep=r.armed)
    r.start(PW, "test")
    assert r.audio_set(True)["audio"] is True
    _t.sleep(0.6)
    d = r.audio_read(0)
    seq, rate = struct.unpack("<II", d[:8])
    assert seq >= 1 and rate == 16000 and len(d) > 8 and struct.unpack("<h", d[8:10])[0] == 200      # 두 채널 평균
    assert struct.unpack("<II", r.audio_read(seq)[:8])[0] >= seq
    r.stop()
    _t.sleep(0.15)
    assert not r.audio.on() and r.state()["audio"] is False
    with pytest.raises(RM.RemoteError):
        r.audio_read(0)
    assert RA.to_pcm16(struct.pack("<4f", 0.5, 0.5, 2.0, 2.0), 2, 32, True, 1) == struct.pack("<2h", 16383, 32767)
    code = open(RA.__file__, encoding="utf-8").read()
    assert "eCapture" not in code and "waveIn" not in code and "0x00020000" in code      # 되받기만, 마이크 길 없음
