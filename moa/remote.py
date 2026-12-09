"""화면 리모콘(v6.47): 휴대폰에서 노트북 화면을 보고 '누르기'만 한다.

왜 있나: 예약 작업이 쓰는 Claude 앱 안 브라우저는 사람이 직접 누른 클릭에서만 로그인 창(팝업)을 연다.
그래서 fish.audio 구글 로그인처럼 '버튼 한두 번'이 필요한 일을 밖에서 할 길이 없었다(2026-12-09 사용자 요청).

지킬 것(풀지 않는다):
- 누르기·두 번 누르기·오른쪽 누르기(꾹 누르기, v6.48 사용자 요청)·스크롤만. 글자 입력(키보드)은 만들지 않는다 — 이 노트북에는 키움 로그인과 가계부가 있다.
- 켤 때마다 앱 비밀번호를 다시 확인하고(열려 있는 세션만으로는 못 켠다), ARM_MIN분 뒤 저절로 꺼진다. 연장도 비밀번호로만.
- 켜질 때마다 '꼭 알아야 할 것' 알림을 보낸다(끌 수 없는 갈래). 본인이 켠 게 아니면 바로 알 수 있게.
- 화면 사진은 저장하지 않는다(메모리에서 만들어 보내고 버린다).
"""
import io
import os
import threading
import time
from contextlib import contextmanager
from datetime import datetime

from .auth import AuthError

ARM_MIN = 10                 # 한 번 켜면 이 시간(분) 뒤 저절로 꺼진다
FRAME_W = (480, 1920)        # 보내는 화면 사진 너비(최소, 최대)
FRAME_GAP = 0.3              # 화면 사진은 이 간격(초)보다 잦게 새로 찍지 않는다
TAP_GAP = 0.2                # 누르기 사이 최소 간격(초)
TAP_MAX = 300                # 한 번 켠 동안 누를 수 있는 횟수
SCROLL_MAX = 5               # 한 번에 굴리는 칸 수
KINDS = ("tap", "double", "right")     # right = 오른쪽 누르기(휴대폰에서는 꾹 누르기 → 메뉴)


class RemoteError(ValueError):
    pass


class _WinScreen:
    """윈도우 주 모니터: 화면 찍기와 마우스 누르기·굴리기. 키보드 입력은 없다."""

    def __init__(self):
        import ctypes
        self.ct = ctypes
        self.u = ctypes.windll.user32
        try:
            self.u.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
            self.u.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            self._dpi = True
        except Exception:
            self._dpi = False

    @contextmanager
    def _real(self):
        """화면 배율(125%·150%)과 상관없이 실제 화면 점 단위로 재고 누른다(찍은 사진과 같은 단위). 안 되는 윈도우면 그대로 둔다."""
        old = None
        if self._dpi:
            try:
                old = self.u.SetThreadDpiAwarenessContext(self.ct.c_void_p(-4))
            except Exception:
                old = None
        try:
            yield
        finally:
            if old:
                try:
                    self.u.SetThreadDpiAwarenessContext(self.ct.c_void_p(old))
                except Exception:
                    pass

    def size(self):
        with self._real():
            return int(self.u.GetSystemMetrics(0)), int(self.u.GetSystemMetrics(1))

    def monitors(self):
        try:
            return max(1, int(self.u.GetSystemMetrics(80)))
        except Exception:
            return 1

    def _go(self, x, y):
        """실제 마우스처럼 그 자리로 '옮겨 간' 뒤 잠깐 머문다. 곧바로 누르면 작업표시줄 같은 곳은 마우스가 온 줄 몰라 안 눌린다(v6.49)."""
        self.u.SetCursorPos(int(x) - 1 if int(x) > 0 else 1, int(y))
        time.sleep(0.03)
        self.u.SetCursorPos(int(x), int(y))
        time.sleep(0.08)

    def grab(self):
        from PIL import ImageGrab
        return ImageGrab.grab()

    def click(self, x, y, double=False, right=False):
        down, up = (0x0008, 0x0010) if right else (0x0002, 0x0004)      # 오른쪽 / 왼쪽 누름·뗌
        with self._real():
            self._go(x, y)
            for _ in range(2 if double else 1):
                self.u.mouse_event(down, 0, 0, 0, 0)
                time.sleep(0.05)                                        # 사람 손처럼 눌렀다 뗀다
                self.u.mouse_event(up, 0, 0, 0, 0)
                if double:
                    time.sleep(0.07)

    def wheel(self, x, y, notches):
        with self._real():
            self._go(x, y)
            self.u.mouse_event(0x0800, 0, 0, int(notches) * 120, 0)


def _screen():
    if os.name != "nt":
        return None
    try:
        return _WinScreen()
    except Exception:
        return None


class Remote:
    def __init__(self, rt, screen=None):
        self.rt = rt
        self.db = rt.db
        self.screen = screen if screen is not None else _screen()
        self._lock = threading.Lock()
        self._until = 0.0
        self._taps = 0
        self._last_tap = 0.0
        self._frame = (0.0, 0, b"")          # (찍은 시각, 너비, JPEG)
        from .remote_audio import Audio
        self.audio = Audio(keep=self.armed)   # 소리 듣기(v6.60): 리모콘이 켜져 있는 동안만 돈다

    # ---------- 상태 ----------
    def armed(self):
        return time.time() < self._until

    def state(self):
        on = self.armed()
        return {"ok": self.screen is not None, "on": on, "left": max(0, int(self._until - time.time())) if on else 0,
                "min": ARM_MIN, "taps": self._taps if on else 0, "tap_max": TAP_MAX, "monitors": self._monitors(), "audio": bool(on and self.audio.on())}

    def _monitors(self):
        try:
            return int(getattr(self.screen, "monitors", lambda: 1)()) if self.screen is not None else 0
        except Exception:
            return 1

    def brief(self):
        s = self.state()
        return {"ok": s["ok"], "on": s["on"], "left": s["left"]}

    def _log(self, msg):
        try:
            self.db.log("system", "info", msg, datetime.now().isoformat(timespec="seconds"))
        except Exception:
            pass

    # ---------- 켜기·끄기 ----------
    def start(self, password, who=""):
        if self.screen is None:
            raise RemoteError("이 서버에서는 화면 리모콘을 쓸 수 없어요(윈도우 노트북에서만 돼요)")
        auth = getattr(self.rt, "auth", None)
        if auth is None or not auth.is_set():
            raise RemoteError("앱 비밀번호를 먼저 만들어 주세요(설정 › 보안)")
        if not str(password or ""):
            raise AuthError("앱 비밀번호를 넣어 주세요")
        auth.verify(password)                 # 틀리면 AuthError(횟수·막기는 앱 잠금과 같이 센다)
        with self._lock:
            self._until = time.time() + ARM_MIN * 60
            self._taps = 0
            self._frame = (0.0, 0, b"")
        self._log(f"화면 리모콘을 {ARM_MIN}분 동안 켰어요 ({str(who)[:60] or '알 수 없는 기기'})")
        self.rt.notify(f"화면 리모콘이 켜졌어요. {ARM_MIN}분 뒤 저절로 꺼져요. 본인이 켠 게 아니면 앱 비밀번호와 접속 토큰을 바꾸세요",
                       "urgent", "화면 리모콘", link="#remote")
        return self.state()

    def stop(self):
        was = self.armed()
        with self._lock:
            self._until = 0.0
            self._frame = (0.0, 0, b"")
        self.audio.stop()
        if was:
            self._log(f"화면 리모콘을 껐어요(누른 횟수 {self._taps})")
        return self.state()

    # ---------- 소리(v6.60): 노트북에서 나가는 소리만(마이크 아님), 저장하지 않는다 ----------
    def audio_set(self, on):
        self._need()
        from .remote_audio import AudioError
        if on:
            try:
                self.audio.start()
            except AudioError as e:
                raise RemoteError(str(e))
            self._log("화면 리모콘: 소리 듣기를 켰어요")
        else:
            self.audio.stop()
        return self.state()

    def audio_read(self, after=0):
        self._need()
        if not self.audio.on():
            raise RemoteError(self.audio.error or "소리 듣기가 꺼져 있어요")
        return self.audio.read(after)

    def _need(self):
        if self.screen is None:
            raise RemoteError("이 서버에서는 화면 리모콘을 쓸 수 없어요")
        if not self.armed():
            raise RemoteError("리모콘이 꺼져 있어요. 비밀번호를 넣고 다시 켜 주세요")

    # ---------- 화면 ----------
    def frame(self, width=0):
        """지금 화면(주 모니터)을 JPEG로. 저장하지 않는다."""
        self._need()
        try:
            w = int(width or 0)
        except (TypeError, ValueError):
            w = 0
        w = max(FRAME_W[0], min(FRAME_W[1], w or 1280))
        with self._lock:
            at, fw, data = self._frame
            if data and fw == w and time.time() - at < FRAME_GAP:
                return data
            try:
                img = self.screen.grab()
            except Exception:
                raise RemoteError("노트북 화면을 읽지 못했어요. 화면이 잠겨 있거나 꺼져 있으면 보이지 않아요")
            if img.width > w:
                img = img.resize((w, max(1, round(img.height * w / img.width))))
            buf = io.BytesIO()
            img.convert("RGB").save(buf, "JPEG", quality=60)
            data = buf.getvalue()
            self._frame = (time.time(), w, data)
            return data

    # ---------- 누르기·굴리기 ----------
    @staticmethod
    def _unit(v, name):
        try:
            f = float(v)
        except (TypeError, ValueError):
            raise RemoteError(f"{name} 자리가 올바르지 않아요")
        if not 0.0 <= f <= 1.0:
            raise RemoteError(f"{name} 자리가 화면 밖이에요")
        return f

    def _point(self, x, y):
        fx, fy = self._unit(x, "가로"), self._unit(y, "세로")
        sw, sh = self.screen.size()
        return min(sw - 1, int(fx * sw)), min(sh - 1, int(fy * sh))

    def _count(self):
        now = time.time()
        if now - self._last_tap < TAP_GAP:
            raise RemoteError("너무 빨리 눌렀어요. 잠깐 쉬었다 눌러 주세요")
        if self._taps >= TAP_MAX:
            raise RemoteError(f"한 번 켠 동안 {TAP_MAX}번까지만 누를 수 있어요. 껐다가 다시 켜 주세요")
        self._last_tap = now
        self._taps += 1

    def tap(self, x, y, kind="tap"):
        self._need()
        if kind not in KINDS:
            raise RemoteError("할 수 없는 동작이에요")
        with self._lock:
            px, py = self._point(x, y)
            self._count()
            self.screen.click(px, py, double=(kind == "double"), right=(kind == "right"))
            self._frame = (0.0, 0, b"")
        return {"ok": True, "taps": self._taps}

    def scroll(self, x, y, dy):
        self._need()
        try:
            n = int(dy)
        except (TypeError, ValueError):
            raise RemoteError("굴릴 칸 수가 올바르지 않아요")
        if n == 0 or abs(n) > SCROLL_MAX:
            raise RemoteError(f"한 번에 {SCROLL_MAX}칸까지만 굴려요")
        with self._lock:
            px, py = self._point(x, y)
            self._count()
            self.screen.wheel(px, py, -n)        # dy>0 = 아래로 내려 보기
            self._frame = (0.0, 0, b"")
        return {"ok": True, "taps": self._taps}
