"""화면 리모콘 소리(v6.60): 노트북 스피커로 나가는 소리를 받아 휴대폰에서 듣는다.

- 윈도우의 '나가는 소리 되받기'(WASAPI loopback)만 쓴다. 마이크는 열지 않는다.
- 저장하지 않는다. 최근 몇 초만 메모리에 두었다가 보내고 버린다.
- 새 라이브러리 없이 ctypes 로 윈도우 기능을 직접 부른다. 안 되는 컴퓨터면 켜지지 않고 이유를 돌려준다.
- 보내는 모양: 한 채널, 16비트, 약 16kHz(원래 소리를 건너뛰며 줄인 것 — 듣는 용도).
"""
import array
import struct
import threading
import time
from collections import deque

KEEP = 48                     # 메모리에 두는 조각 수(조각 하나가 약 0.2초)
CHUNK_S = 0.2
OUT_HZ = 16000


class AudioError(ValueError):
    pass


def to_pcm16(raw, channels, bits, is_float, step):
    """섞인 소리(raw: 여러 채널) → 한 채널 16비트. step 프레임마다 하나만 남긴다."""
    if bits == 32 and is_float:
        a = array.array("f")
        scale = 32767.0
    elif bits == 16:
        a = array.array("h")
        scale = 1.0
    elif bits == 32:
        a = array.array("i")
        scale = 1.0 / 65536.0
    else:
        return b""
    a.frombytes(raw[:len(raw) - len(raw) % (a.itemsize * channels)])
    out = array.array("h")
    stride = channels * step
    if channels >= 2:
        left, right = a[0::stride], a[1::stride]
        for i in range(min(len(left), len(right))):
            v = int((left[i] + right[i]) * 0.5 * scale)
            out.append(32767 if v > 32767 else -32768 if v < -32768 else v)
    else:
        for x in a[0::stride]:
            v = int(x * scale)
            out.append(32767 if v > 32767 else -32768 if v < -32768 else v)
    return out.tobytes()


class _WinLoopback:
    """기본 출력 장치로 나가는 소리를 읽는다(읽는 쪽에서 next() 를 되풀이해 부른다)."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.ct, self.wt = ctypes, wintypes
        self.ole = ctypes.windll.ole32
        self.objs = []

    def _guid(self, s):
        ct = self.ct

        class GUID(ct.Structure):
            _fields_ = [("a", ct.c_ulong), ("b", ct.c_ushort), ("c", ct.c_ushort), ("d", ct.c_ubyte * 8)]
        g = GUID()
        hr = self.ole.CLSIDFromString(ct.c_wchar_p(s), ct.byref(g))
        if hr != 0:
            raise AudioError("소리 장치 이름을 읽지 못했어요")
        return g

    def _call(self, obj, index, restype, *argtypes):
        ct = self.ct
        vtbl = ct.cast(obj, ct.POINTER(ct.POINTER(ct.c_void_p))).contents
        proto = ct.WINFUNCTYPE(restype, ct.c_void_p, *argtypes)
        fn = proto(vtbl[index])
        return lambda *a: fn(obj, *a)

    def open(self):
        ct = self.ct
        self.ole.CoInitializeEx(None, 0)
        self.ole.CoCreateInstance.argtypes = [ct.c_void_p, ct.c_void_p, ct.c_ulong, ct.c_void_p, ct.POINTER(ct.c_void_p)]
        self.ole.CoCreateInstance.restype = ct.c_long
        self.ole.CoTaskMemFree.argtypes = [ct.c_void_p]
        HR = ct.c_long
        enum = ct.c_void_p()
        hr = self.ole.CoCreateInstance(ct.byref(self._guid("{BCDE0395-E52F-467C-8E3D-C4579291692E}")), None, 23,
                                       ct.byref(self._guid("{A95664D2-9614-4F35-A746-DE8DB63617E6}")), ct.byref(enum))
        if hr != 0 or not enum:
            raise AudioError("소리 장치를 찾지 못했어요")
        self.objs.append(enum)
        dev = ct.c_void_p()
        hr = self._call(enum, 4, HR, ct.c_int, ct.c_int, ct.POINTER(ct.c_void_p))(0, 0, ct.byref(dev))      # 나가는 소리(eRender), 기본 장치
        if hr != 0 or not dev:
            raise AudioError("노트북에 소리 나가는 장치(스피커)가 없어요")
        self.objs.append(dev)
        client = ct.c_void_p()
        hr = self._call(dev, 3, HR, ct.c_void_p, ct.c_ulong, ct.c_void_p, ct.POINTER(ct.c_void_p))(
            ct.byref(self._guid("{1CB9AD4C-DBFA-4C32-B178-C2F568A703B2}")), 23, None, ct.byref(client))
        if hr != 0 or not client:
            raise AudioError("소리 장치를 열지 못했어요")
        self.objs.append(client)
        pwfx = ct.c_void_p()
        hr = self._call(client, 8, HR, ct.POINTER(ct.c_void_p))(ct.byref(pwfx))
        if hr != 0 or not pwfx:
            raise AudioError("소리 모양을 읽지 못했어요")
        head = ct.string_at(pwfx, 18)
        tag, ch, rate, _avg, align, bits, cb = struct.unpack("<HHIIHHH", head)
        is_float = tag == 3
        if tag == 0xFFFE and cb >= 22:                       # 확장 모양: 뒤쪽 SubFormat 첫 두 바이트가 3이면 실수
            is_float = struct.unpack("<H", ct.string_at(pwfx.value + 24, 2))[0] == 3
        hr = self._call(client, 3, HR, ct.c_int, ct.c_ulong, ct.c_longlong, ct.c_longlong, ct.c_void_p, ct.c_void_p)(
            0, 0x00020000, 10_000_000, 0, pwfx, None)        # 함께 쓰기, 되받기(loopback), 버퍼 1초
        self.ole.CoTaskMemFree(pwfx)
        if hr != 0:
            raise AudioError(f"소리 되받기를 켜지 못했어요(0x{hr & 0xFFFFFFFF:08X})")
        cap = ct.c_void_p()
        hr = self._call(client, 14, HR, ct.c_void_p, ct.POINTER(ct.c_void_p))(ct.byref(self._guid("{C8ADBD64-E71E-48A0-A4DE-185C395CD317}")), ct.byref(cap))
        if hr != 0 or not cap:
            raise AudioError("소리를 읽는 길을 열지 못했어요")
        self.objs.append(cap)
        if self._call(client, 10, HR)() != 0:
            raise AudioError("소리 되받기를 시작하지 못했어요")
        self.client, self.cap = client, cap
        self.ch, self.rate, self.align, self.bits, self.is_float = ch, rate, align, bits, is_float
        self.step = max(1, round(rate / OUT_HZ))
        self.out_rate = int(rate / self.step)
        self._next = self._call(cap, 5, HR, ct.POINTER(ct.c_uint))
        self._get = self._call(cap, 3, HR, ct.POINTER(ct.c_void_p), ct.POINTER(ct.c_uint), ct.POINTER(ct.c_ulong), ct.c_void_p, ct.c_void_p)
        self._rel = self._call(cap, 4, HR, ct.c_uint)
        return self.out_rate

    def read(self):
        """지금까지 쌓인 소리(섞인 원래 모양). 아무 소리도 안 나면 빈 값."""
        ct = self.ct
        out = []
        n = ct.c_uint(0)
        while self._next(ct.byref(n)) == 0 and n.value:
            data, frames, flags = ct.c_void_p(), ct.c_uint(0), ct.c_ulong(0)
            if self._get(ct.byref(data), ct.byref(frames), ct.byref(flags), None, None) != 0:
                break
            size = frames.value * self.align
            out.append(b"\x00" * size if (flags.value & 2) or not data else ct.string_at(data, size))
            self._rel(frames.value)
        return b"".join(out)

    def close(self):
        ct = self.ct
        try:
            if getattr(self, "client", None):
                self._call(self.client, 11, ct.c_long)()
        except Exception:
            pass
        for o in reversed(self.objs):
            try:
                self._call(o, 2, ct.c_ulong)()
            except Exception:
                pass
        self.objs = []
        try:
            self.ole.CoUninitialize()
        except Exception:
            pass


def _source():
    import os
    return _WinLoopback() if os.name == "nt" else None


class Audio:
    """켜면 읽는 줄(thread)이 돌며 최근 소리를 조각으로 쌓는다. 끄거나 keep() 이 거짓이면 멈춘다."""

    def __init__(self, source=None, keep=lambda: True):
        self.make = source or _source
        self.keep = keep
        self._buf = deque(maxlen=KEEP)
        self._seq = 0
        self._on = False
        self._th = None
        self._lock = threading.Lock()
        self.rate = OUT_HZ
        self.error = ""

    def on(self):
        return self._on and self._th is not None and self._th.is_alive()

    def start(self):
        if self.on():
            return
        src = self.make()
        if src is None:
            raise AudioError("이 서버에서는 소리를 받을 수 없어요(윈도우 노트북에서만 돼요)")
        ready, self.error, self._on = threading.Event(), "", True
        with self._lock:
            self._buf.clear()

        def run():
            try:
                self.rate = src.open()
            except Exception as e:
                self.error = str(e) if isinstance(e, AudioError) else f"소리를 켜지 못했어요: {e}"[:160]
                self._on = False
                ready.set()
                try:
                    src.close()
                except Exception:
                    pass
                return
            ready.set()
            pend, last = b"", time.time()
            try:
                while self._on and self.keep():
                    time.sleep(0.02)
                    raw = src.read()
                    if raw:
                        pend += to_pcm16(raw, src.ch, src.bits, src.is_float, src.step)
                    if pend and (len(pend) >= int(self.rate * CHUNK_S) * 2 or time.time() - last > CHUNK_S * 2):
                        with self._lock:
                            self._seq += 1
                            self._buf.append((self._seq, pend))
                        pend, last = b"", time.time()
            except Exception as e:
                self.error = f"소리가 끊겼어요: {e}"[:160]
            finally:
                self._on = False
                try:
                    src.close()
                except Exception:
                    pass
        self._th = threading.Thread(target=run, name="remote-audio", daemon=True)
        self._th.start()
        ready.wait(5)
        if self.error:
            raise AudioError(self.error)

    def stop(self):
        self._on = False
        with self._lock:
            self._buf.clear()

    def read(self, after=0):
        """after 뒤의 조각들을 이어서: 앞 8바이트 = 마지막 조각 번호, 소리 빠르기(Hz). 뒤는 16비트 한 채널 소리."""
        try:
            after = int(after or 0)
        except (TypeError, ValueError):
            after = 0
        with self._lock:
            got = [(s, b) for s, b in self._buf if s > after]
            if after <= 0 or (got and got[0][0] > after + 1 and len(got) > 10):
                got = got[-3:]                        # 처음이거나 많이 밀렸으면 가장 최근 것만(늦게 들리지 않게)
            seq = got[-1][0] if got else max(after, 0) if after <= self._seq else self._seq
        return struct.pack("<II", seq, self.rate) + b"".join(b for _, b in got)
