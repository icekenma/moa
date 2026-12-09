"""카드 세트 10벌(v6.95): 글 사이 카드(표·핵심 3가지·한 장 정리·비교 표·한 줄 정리·체크리스트·흐름도·그래프)의 생김새를 세트마다 다르게 그린다.

- 세트 = 대표 그림 테마 10가지(`blog_art.THEMES`)와 하나씩 짝. 세트마다 제목 꾸밈·칸 모양·번호 딱지·점·체크·표 모양·색이 따로다.
- fish.audio에서 받은 가장자리 그림(`data/cardbg/<테마>.jpg`)은 네 귀퉁이에 또렷하게 놓고, 제목은 위 두 귀퉁이 사이에 둔다.
  그림이 없으면 민무늬 종이에 같은 생김새로 그린다.
- 글자·숫자·표는 모두 여기서 직접 그린다(그림 생성기에 맡기지 않는다: 한글·숫자가 틀린다).
- 두 배 크기로 그려 줄인다(둥근 모서리·원이 매끄럽게). 치수는 줄인 뒤 기준으로 적는다.
"""
import math

from . import blog_cards as BC

S = 2
TH = 168                    # 제목 자리 높이
M = 46                      # 카드 가장자리에서 판까지
IN = 32                     # 판 안쪽 여백
FOOT = 50                   # 판 아래 여백
ART_K = 0.70                # 가장자리 그림을 카드 너비의 몇 배로 놓을지
TITLE_W = 640               # 제목이 쓸 수 있는 너비(위 두 귀퉁이 그림 사이)

SETS = {
    "navy": dict(font="black", paper="#F7F6F0", head="#0B1437", acc="#FFD43B", soft="#DDE3F7", ink="#1A2142", hot="#1B3FCB", line="#C5CDEB", sheet="#FFFFFF",
                 panel=dict(r=20, line="#0B1437", lw=3), cap="fill", capfg="#FFFFFF", badge="circle", bfill="#FFD43B", bfg="#0B1437", bullet="star", bcol="#1B3FCB",
                 check=dict(shape="circle", fill="#0B1437", tick="#FFD43B"), bar=("#B9C3EC", "#0B1437"),
                 table=dict(head="#0B1437", hfg="#FFFFFF", kfg="#0B1437", alt="#EEF1FB", val="#FFFFFF", r=14, frame=("#0B1437", 2))),
    "paper": dict(font="serif", paper="#F8F6EF", head="#1B1A17", acc="#D7352B", soft="#EFE8DA", ink="#2A2823", hot="#C5281C", line="#B9AE98", sheet="#FFFDF8",
                  panel=dict(r=0, line="#1B1A17", lw=2, inner="#B9AE98"), cap="line", badge="square", bfill="#D7352B", bfg="#FFFFFF", bullet="dot", bcol="#D7352B",
                  check=dict(shape="square", r=0, line="#1B1A17", tick="#D7352B"), bar=("#D9CFBB", "#D7352B"),
                  table=dict(hfg="#1B1A17", kfg="#1B1A17", rule=("#B9AE98", 1.5), bold="#1B1A17", r=0)),
    "forest": dict(font="do", paper="#F4F5EE", head="#0E3B2E", acc="#3DBE8B", soft="#D6EEE3", ink="#183A30", hot="#0B7A4B", line="#BBDCCD", sheet="#FFFFFF",
                   panel=dict(r=38, leaf=True, line="#0E3B2E", lw=3), cap="fill", capfg="#F4FFF9", badge="leaf", bfill="#3DBE8B", bfg="#06281E", bullet="leaf", bcol="#2FA877",
                   check=dict(shape="leaf", fill="#3DBE8B", tick="#06281E"), bar=("#9ADBC0", "#0E3B2E"),
                   table=dict(head="#0E3B2E", hfg="#F4FFF9", kfg="#0E3B2E", key="#D6EEE3", val="#F3FAF6", gap=8, r=18)),
    "coral": dict(font="jua", paper="#F8F6F1", head="#1D2A5B", acc="#FF6B5E", soft="#FFE1DC", ink="#222B4F", hot="#E8483A", line="#F6C9C2", sheet="#FFFFFF",
                  panel=dict(r=34, shadow=(0, 9, "#FFCDC5")), cap="soft", badge="flower", bfill="#FF6B5E", bfg="#1D2A5B", bullet="berry", bcol="#FF6B5E",
                  check=dict(shape="circle", fill="#FF6B5E", tick="#FFFFFF"), bar=("#FFC2BA", "#FF6B5E"),
                  table=dict(head="#1D2A5B", hfg="#FFFFFF", kfg="#C93A2E", key="#FFE1DC", val="#FFF6F4", gap=8, r=26)),
    "ink": dict(font="black", paper="#F6F5F0", head="#111315", acc="#C6F432", soft="#ECEEF0", ink="#1B1D20", hot="#111315", line="#111315", sheet="#FFFFFF",
                panel=dict(r=6, line="#111315", lw=4, shadow=(9, 9, "#111315")), cap="fill", capfg="#C6F432", badge="block", bfill="#C6F432", bfg="#111315", bullet="square", bcol="#C6F432",
                check=dict(shape="square", r=4, fill="#C6F432", line="#111315", tick="#111315"), bar=("#CFD4D9", "#111315"), mark="#C6F432",
                table=dict(head="#111315", hfg="#C6F432", kfg="#111315", key="#F1F3F5", rule=("#111315", 2), vline=("#111315", 2), frame=("#111315", 3), r=0)),
    "sky": dict(font="do", paper="#F7F6F0", head="#0E2A4D", acc="#FF7A1A", soft="#D9EEFF", ink="#17355C", hot="#E36206", line="#BFDDF7", sheet="#FFFFFF",
                panel=dict(r=30, blur="#8DB7DD"), cap="soft", badge="circle", bfill="#FF7A1A", bfg="#FFFFFF", bullet="kite", bcol="#FF7A1A",
                check=dict(shape="circle", fill="#FF7A1A", tick="#FFFFFF"), bar=("#BFDDF7", "#FF7A1A"),
                table=dict(head="#D9EEFF", hfg="#0E2A4D", kfg="#C25300", alt="#F2F9FF", val="#FFFFFF", r=22, frame=("#BFDDF7", 2))),
    "plum": dict(font="jua", paper="#F8F6F1", head="#3A1E4D", acc="#F29BD4", soft="#F3E4F5", ink="#34203F", hot="#A02C8C", line="#DCC6E6", sheet="#FFFFFF",
                 panel=dict(r=12, line="#3A1E4D", lw=3, shadow=(9, 9, "#F29BD4")), cap="fill", capfg="#FFF6FF", badge="duo", bfill="#3A1E4D", bfg="#FFFFFF", bullet="tri", bcol="#C254A6",
                 check=dict(shape="square", r=9, fill="#3A1E4D", tick="#F29BD4"), bar=("#E7C3EA", "#3A1E4D"),
                 table=dict(head="#3A1E4D", hfg="#FFFFFF", kfg="#3A1E4D", key="#F3E4F5", val="#FBF7FD", gap=5, cgap=5, r=6)),
    "sand": dict(font="serif", paper="#F5F4EE", head="#22331F", acc="#2F6B3F", soft="#EFE5CE", ink="#2B3A27", hot="#2F6B3F", line="#8FA07A", sheet="#FFFCF4",
                 panel=dict(r=14, dash="#6F8A5C", line="#E3D7BA", lw=2), cap="line", badge="ring", bfill="#FFFCF4", bfg="#2F6B3F", bullet="leaf", bcol="#2F6B3F", dashed=True,
                 check=dict(shape="circle", line="#2F6B3F", tick="#2F6B3F"), bar=("#DCCFAF", "#2F6B3F"), kraft="#D9BC92",
                 table=dict(head="#EADFC8", hfg="#22331F", kfg="#2F6B3F", key="#F6EEDC", rule=("#8FA07A", 1.5), dash=True, r=0)),
    "cobalt": dict(font="black", paper="#F7F6F0", head="#1F4FE0", acc="#62B6F0", soft="#DCE6FF", ink="#14275E", hot="#1F4FE0", line="#C4D2F7", sheet="#FFFFFF",
                   panel=dict(r=10, line="#C4D2F7", lw=2, side=("#1F4FE0", 10)), cap="fill", capfg="#FFFFFF", badge="drop", bfill="#1F4FE0", bfg="#FFFFFF", bullet="drop", bcol="#1F4FE0",
                   check=dict(shape="square", r=9, fill="#1F4FE0", tick="#FFFFFF"), bar=("#C4D2F7", "#1F4FE0"),
                   table=dict(head="#1F4FE0", hfg="#FFFFFF", kfg="#1F4FE0", rule=("#C4D2F7", 1.5), keybar="#1F4FE0", r=8)),
    "wine": dict(font="serif", paper="#F7F6F0", head="#4A1220", acc="#C99A3B", soft="#F3E6D6", ink="#3A1A22", hot="#8E1B32", line="#D9BE8A", sheet="#FFFBF4",
                 panel=dict(r=8, line="#C99A3B", lw=2.5, inner="#E2CB9B"), cap="fill", capfg="#F3D9A4", badge="diamond", bfill="#C99A3B", bfg="#4A1220", bullet="star", bcol="#C99A3B",
                 check=dict(shape="square", r=4, fill="#4A1220", tick="#E7B75F"), bar=("#E9D3B0", "#4A1220"),
                 table=dict(head="#4A1220", hfg="#F3D9A4", kfg="#4A1220", alt="#FBF3E6", val="#FFFBF4", rule=("#D9BE8A", 1.5), frame=("#C99A3B", 2), r=6)),
}
DEFAULT = "forest"
LEAF = (True, False, True, False)      # 잎 모양: 왼쪽 위·오른쪽 아래만 둥글다


def _paper(w, h, st, name):
    """카드 바탕. 가장자리 그림이 있으면 그 종이색을 바탕으로 쓰고 네 귀퉁이를 또렷하게 놓는다(안쪽 끝에서만 흐려진다)."""
    from PIL import Image, ImageChops
    f = BC.card_bg(name)
    if not f:
        return Image.new("RGB", (w, h), st["paper"])
    try:
        art = Image.open(f).convert("RGB")
        cx, cy = art.width // 2, art.height // 2
        im = Image.new("RGB", (w, h), art.crop((cx - 24, cy - 24, cx + 24, cy + 24)).resize((1, 1), Image.BOX).getpixel((0, 0)))
        k = ART_K * w / art.width
        art = art.resize((max(8, int(art.width * k)), max(8, int(art.height * k))), Image.LANCZOS)
        cw, ch = min(int(art.width * 0.40), w // 2), min(int(art.height * 0.47), h // 2)
        g = Image.linear_gradient("L")                                      # 위 0 → 아래 255
        ramp = lambda im_: im_.point(lambda v: min(255, int((255 - v) / 0.22)))                         # noqa: E731  안쪽 22%에서만 흐려진다
        my, mx = ramp(g.resize((cw, ch))), ramp(g.rotate(90, expand=True).resize((cw, ch)))             # 위 귀퉁이·왼쪽 귀퉁이 기준
        for fx, fy in ((0, 0), (1, 0), (0, 1), (1, 1)):
            piece = art.crop((art.width - cw if fx else 0, art.height - ch if fy else 0, art.width if fx else cw, art.height if fy else ch))
            mask = ImageChops.multiply(mx.transpose(Image.FLIP_LEFT_RIGHT) if fx else mx, my.transpose(Image.FLIP_TOP_BOTTOM) if fy else my)
            im.paste(piece, ((w - cw) if fx else 0, (h - ch) if fy else 0), mask)
        return im
    except Exception:
        return Image.new("RGB", (w, h), st["paper"])


class Pen:
    """두 배로 그리는 붓. 치수는 줄인 뒤 기준으로 준다."""

    def __init__(self, name=None):
        from PIL import Image, ImageDraw
        self.name = name if name in SETS else (BC.CARD.get("set") if BC.CARD.get("set") in SETS else DEFAULT)
        self.st = SETS[self.name]
        self.im = Image.new("RGB", (8, 8))
        self.d = ImageDraw.Draw(self.im)
        self._sys, self._fc = BC._fonts(), {}
        self.ok = bool(self._sys)
        self.w = self.h = 0

    def open(self, w, h):
        from PIL import ImageDraw
        self.w, self.h = int(w), int(h)
        self.im = _paper(self.w * S, self.h * S, self.st, self.name)
        self.d = ImageDraw.Draw(self.im)
        return self

    def font(self, size, kind="bold"):
        k = (size, kind)
        if k not in self._fc:
            f = None
            if kind == "display":
                try:
                    from . import blog_art as A
                    f = A.font(self.st["font"], int(size * S))
                except Exception:
                    f = None
            self._fc[k] = f or self._sys(int(size * S), kind != "regular")
        return self._fc[k]

    def tw(self, t, f):
        return self.d.textlength(t, font=f) / S

    def wrap(self, t, f, width, n):
        return BC._wrap(self.d, BC._plain(t), f, width * S, n)

    def one(self, t, f, width):
        return (self.wrap(t, f, width, 1) or [""])[0]

    def text(self, x, y, t, f, fill, anchor="la"):
        self.d.text((x * S, y * S), t, font=f, fill=fill, anchor=anchor)

    def box(self, b, fill=None, line=None, lw=0, r=0, corners=None):
        b = [v * S for v in b]
        if b[2] - b[0] < 1 or b[3] - b[1] < 1:
            return
        rr = max(0, min(r * S, (b[2] - b[0]) / 2, (b[3] - b[1]) / 2))
        kw = dict(radius=rr, fill=fill, outline=line, width=max(1, round(lw * S)) if line else 0)
        try:
            self.d.rounded_rectangle(b, **kw, **({"corners": corners} if corners else {}))
        except TypeError:                                                   # 오래된 Pillow에는 모서리 고르기가 없다 → 네 모서리 모두 둥글게
            self.d.rounded_rectangle(b, **kw)

    def oval(self, b, fill=None, line=None, lw=0):
        self.d.ellipse([v * S for v in b], fill=fill, outline=line, width=max(1, round(lw * S)) if line else 0)

    def line(self, pts, fill, lw=2):
        self.d.line([(x * S, y * S) for x, y in pts], fill=fill, width=max(1, round(lw * S)), joint="curve")

    def poly(self, pts, fill=None, line=None, lw=0):
        self.d.polygon([(x * S, y * S) for x, y in pts], fill=fill, outline=line, width=max(1, round(lw * S)) if line else 0)

    def dash(self, x0, y0, x1, y1, fill, lw=2, on=11, off=8):
        """가로나 세로 점선."""
        n = max(1, int((abs(x1 - x0) + abs(y1 - y0)) // (on + off)))
        for i in range(n + 1):
            a = i * (on + off)
            if x0 == x1:
                if y0 + a < y1:
                    self.line([(x0, y0 + a), (x0, min(y1, y0 + a + on))], fill, lw)
            elif x0 + a < x1:
                self.line([(x0 + a, y0), (min(x1, x0 + a + on), y0)], fill, lw)

    def shape(self, b, r, leaf=False, **kw):
        """칸 모양: 둥근 네모, 또는 잎(왼쪽 위·오른쪽 아래만 크게 둥글다)."""
        self.box(b, r=r, corners=LEAF if leaf else None, **kw)

    def clip(self, b, r, fn, leaf=False):
        """fn이 그린 것 가운데 칸 모양 안쪽만 남긴다."""
        from PIL import Image, ImageDraw
        old = self.im
        self.im = old.copy()
        self.d = ImageDraw.Draw(self.im)
        try:
            fn()
            m = Image.new("L", old.size, 0)
            md = ImageDraw.Draw(m)
            bb = [v * S for v in b]
            rr = max(0, min(r * S, (bb[2] - bb[0]) / 2, (bb[3] - bb[1]) / 2))
            try:
                md.rounded_rectangle(bb, radius=rr, fill=255, **({"corners": LEAF} if leaf else {}))
            except TypeError:
                md.rounded_rectangle(bb, radius=rr, fill=255)
            old.paste(self.im, (0, 0), m)
        finally:
            self.im = old
            self.d = ImageDraw.Draw(old)

    def blur(self, b, r, color, spread=16, dy=10):
        """부드러운 그림자."""
        from PIL import Image, ImageDraw, ImageFilter
        pad = spread * 3
        x0, y0 = int((b[0] - pad) * S), int((b[1] - pad + dy) * S)
        w, h = int((b[2] - b[0] + pad * 2) * S), int((b[3] - b[1] + pad * 2) * S)
        m = Image.new("L", (w, h), 0)
        ImageDraw.Draw(m).rounded_rectangle([pad * S, pad * S, w - pad * S, h - pad * S], radius=r * S, fill=120)
        m = m.filter(ImageFilter.GaussianBlur(spread * S / 2))
        self.im.paste(Image.new("RGB", (w, h), color), (x0, y0), m)

    def save(self, path):
        from PIL import Image
        self.im.resize((self.w, self.h), Image.LANCZOS).save(path, "PNG", optimize=True)
        return path

    # ── 제목 ─────────────────────────────────────────────
    def title(self, text, sub=None):
        """위 두 귀퉁이 그림 사이에 제목을 세트 방식으로 그린다. 내용이 시작할 y를 돌려준다."""
        text = BC._plain(text)
        f, size, lines = None, 0, []
        for size in (58, 52, 46):
            f = self.font(size, "display")
            text2 = _safe(text, f)
            if self.tw(text2, f) <= TITLE_W:
                lines = [text2]
                break
        else:
            size = 42
            f = self.font(size, "display")
            lines = self.wrap(_safe(text, f), f, TITLE_W, 2)
        cy = TH / 2 + 2 - (20 if sub else 0)
        w = max(self.tw(ln, f) for ln in lines)
        h = len(lines) * size * 1.2
        TITLES[self.name](self, self.w / 2, cy, lines, f, size, w, h)
        if not sub:
            return TH
        fs = self.font(26)
        s = self.one(sub, fs, self.w - 2 * M - 320)
        sw = self.tw(s, fs)
        y = cy + h / 2 + (34 if self.name in ("forest", "sky", "plum", "sand", "wine") else 26)
        self.box([self.w / 2 - sw / 2 - 26, y, self.w / 2 + sw / 2 + 26, y + 46], fill=self.st["soft"], r=23)
        self.text(self.w / 2, y + 23, s, fs, self.st["head"], "mm")
        return max(TH, y + 46 + 22)

    def lines(self, cx, cy, lines, f, size, fill):
        y = cy - (len(lines) - 1) * size * 0.6
        for ln in lines:
            self.text(cx, y, ln, f, fill, "mm")
            y += size * 1.2


def _safe(text, f):
    try:
        from . import blog_art as A
        return A.safe_text(text, f)
    except Exception:
        return text


def _star(p, cx, cy, r, fill, k=0.36):
    """뾰족한 끝이 네 개인 별."""
    pts = []
    for i in range(8):
        a, q = math.pi / 4 * i - math.pi / 2, (r if i % 2 == 0 else r * k)
        pts.append((cx + math.cos(a) * q, cy + math.sin(a) * q))
    p.poly(pts, fill=fill)


def _leaf(p, cx, cy, r, fill, line=None, lw=0):
    p.box([cx - r, cy - r, cx + r, cy + r], fill=fill, line=line, lw=lw, r=r * 0.92, corners=LEAF)


def _drop(p, cx, cy, r, fill):
    p.oval([cx - r, cy - r * 0.72, cx + r, cy + r * 1.28], fill=fill)
    p.poly([(cx, cy - r * 1.5), (cx + r * 0.86, cy - r * 0.1), (cx - r * 0.86, cy - r * 0.1)], fill=fill)


def _diamond(p, cx, cy, r, fill):
    p.poly([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)], fill=fill)


def _flower(p, cx, cy, r, fill, n=6):
    for i in range(n):
        a = math.pi * 2 / n * i - math.pi / 2
        x, y = cx + math.cos(a) * r * 0.62, cy + math.sin(a) * r * 0.62
        p.oval([x - r * 0.46, y - r * 0.46, x + r * 0.46, y + r * 0.46], fill=fill)


def _wave(p, x0, x1, y, amp, per, fill, lw):
    n = max(2, int((x1 - x0) / 4))
    p.line([(x0 + (x1 - x0) * i / n, y + math.sin((x1 - x0) * i / n / per * math.pi * 2) * amp) for i in range(n + 1)], fill, lw)


# ── 제목 꾸밈 10가지: (붓, 가운데 x, 가운데 y, 줄들, 글꼴, 크기, 글 너비, 글 높이) ─────────
def _t_navy(p, cx, cy, lines, f, size, w, h):               # 노란 형광 밑칠 + 양옆 별
    st = p.st
    y = cy - (len(lines) - 1) * size * 0.6
    for ln in lines:
        lw = p.tw(ln, f)
        p.box([cx - lw / 2 - 14, y + size * 0.06, cx + lw / 2 + 14, y + size * 0.50], fill=st["acc"], r=5)
        y += size * 1.2
    p.lines(cx, cy, lines, f, size, st["head"])
    for sx in (-1, 1):
        _star(p, cx + sx * (w / 2 + 50), cy - 4, 17, st["head"])
        _star(p, cx + sx * (w / 2 + 78), cy + 16, 8, st["acc"])


def _t_paper(p, cx, cy, lines, f, size, w, h):              # 먹 붓 밑줄 + 붉은 네모 하나
    st = p.st
    p.lines(cx, cy, lines, f, size, st["head"])
    y = cy + h / 2 + 4
    p.poly([(cx - w / 2 - 26, y - 1), (cx - w / 2 + 40, y - 4), (cx + w / 2 + 6, y - 1), (cx + w / 2 + 22, y + 1), (cx + w / 2 + 4, y + 3), (cx - w / 2 + 30, y + 5), (cx - w / 2 - 24, y + 4)], fill=st["head"])
    p.box([cx + w / 2 + 30, y - 12, cx + w / 2 + 48, y + 6], fill=st["acc"])


def _t_forest(p, cx, cy, lines, f, size, w, h):             # 짙은 초록 알약 + 연두 안줄
    st = p.st
    b = [cx - w / 2 - 48, cy - h / 2 - 12, cx + w / 2 + 48, cy + h / 2 + 12]
    p.box(b, fill=st["head"], r=999)
    p.box([b[0] + 7, b[1] + 7, b[2] - 7, b[3] - 7], line=st["acc"], lw=2, r=999)
    p.lines(cx, cy, lines, f, size, "#F4FFF9")


def _t_coral(p, cx, cy, lines, f, size, w, h):              # 남색 글 + 산호색 구슬 줄
    st = p.st
    p.lines(cx, cy - 6, lines, f, size, st["head"])
    y, n = cy + h / 2 + 8, max(5, int((w + 40) // 24))
    x0 = cx - (n - 1) * 12
    for i in range(n):
        q = 6 if i % 2 == 0 else 4
        p.oval([x0 + i * 24 - q, y - q, x0 + i * 24 + q, y + q], fill=st["acc"] if i % 2 == 0 else st["head"])


def _t_ink(p, cx, cy, lines, f, size, w, h):                # 형광펜으로 칠한 글
    st = p.st
    y = cy - (len(lines) - 1) * size * 0.6
    for ln in lines:
        lw = p.tw(ln, f)
        p.poly([(cx - lw / 2 - 14, y - size * 0.46), (cx + lw / 2 + 26, y - size * 0.46), (cx + lw / 2 + 14, y + size * 0.56), (cx - lw / 2 - 26, y + size * 0.56)], fill=st["acc"])
        y += size * 1.2
    p.lines(cx, cy, lines, f, size, st["head"])


def _t_sky(p, cx, cy, lines, f, size, w, h):                # 흰 구름
    st = p.st
    b = [cx - w / 2 - 52, cy - h / 2 - 12, cx + w / 2 + 52, cy + h / 2 + 12]
    p.blur(b, 40, "#8DB7DD", spread=12, dy=8)
    for dx, dy, q in ((58, 2, 30), (104, -8, 40), (156, 4, 28)):
        p.oval([b[0] + dx - q, b[1] + dy - q, b[0] + dx + q, b[1] + dy + q], fill="#FFFFFF")
    for dx, dy, q in ((70, 2, 26), (118, -4, 32)):
        p.oval([b[2] - dx - q, b[1] + dy - q, b[2] - dx + q, b[1] + dy + q], fill="#FFFFFF")
    p.box(b, fill="#FFFFFF", r=999)
    p.lines(cx, cy, lines, f, size, st["head"])


def _t_plum(p, cx, cy, lines, f, size, w, h):               # 자주색 판 + 분홍 그림자 + 도형
    st = p.st
    b = [cx - w / 2 - 40, cy - h / 2 - 12, cx + w / 2 + 40, cy + h / 2 + 12]
    p.box([b[0] + 9, b[1] + 9, b[2] + 9, b[3] + 9], fill=st["acc"], r=12)
    p.box(b, fill=st["head"], r=12)
    p.lines(cx, cy, lines, f, size, "#FFF6FF")
    p.poly([(b[0] - 40, b[1] + 6), (b[0] - 14, b[1] + 6), (b[0] - 27, b[1] - 18)], fill="#C254A6")
    p.oval([b[2] + 22, b[3] - 16, b[2] + 44, b[3] + 6], line=st["head"], lw=4)


def _t_sand(p, cx, cy, lines, f, size, w, h):               # 크라프트 이름표 + 바느질 선
    st = p.st
    b = [cx - w / 2 - 44, cy - h / 2 - 14, cx + w / 2 + 44, cy + h / 2 + 14]
    p.box(b, fill=st["kraft"], r=5)
    i = [b[0] + 8, b[1] + 8, b[2] - 8, b[3] - 8]
    for a, c in (((i[0], i[1]), (i[2], i[1])), ((i[0], i[3]), (i[2], i[3]))):
        p.dash(a[0], a[1], c[0], c[1], "#8A6A3E", 1.5, 9, 7)
    for x in (i[0], i[2]):
        p.dash(x, i[1], x, i[3], "#8A6A3E", 1.5, 9, 7)
    p.lines(cx, cy, lines, f, size, st["head"])
    p.oval([b[0] + 16, cy - 6, b[0] + 28, cy + 6], fill=p.st["paper"])


def _t_cobalt(p, cx, cy, lines, f, size, w, h):             # 파란 글 + 물결 두 줄
    st = p.st
    p.lines(cx, cy - 6, lines, f, size, st["head"])
    y = cy + h / 2 + 4
    _wave(p, cx - w / 2 - 10, cx + w / 2 + 10, y, 4.5, 40, st["acc"], 4)
    _wave(p, cx - w / 2 + 14, cx + w / 2 - 14, y + 11, 4.5, 40, st["head"], 3)


def _t_wine(p, cx, cy, lines, f, size, w, h):               # 와인색 리본 + 금색 가는 줄
    st = p.st
    b = [cx - w / 2 - 46, cy - h / 2 - 12, cx + w / 2 + 46, cy + h / 2 + 12]
    for sx in (-1, 1):
        x = b[0] if sx < 0 else b[2]
        p.poly([(x + sx * -22, b[1] + 12), (x + sx * 40, b[1] + 12), (x + sx * 22, (b[1] + b[3]) / 2 + 12), (x + sx * 40, b[3] + 12), (x + sx * -22, b[3] + 12)], fill="#2E0A13")
    p.box(b, fill=st["head"])
    p.line([(b[0], b[1] + 7), (b[2], b[1] + 7)], st["acc"], 1.5)
    p.line([(b[0], b[3] - 7), (b[2], b[3] - 7)], st["acc"], 1.5)
    p.lines(cx, cy, lines, f, size, "#FFF4E6")


TITLES = {"navy": _t_navy, "paper": _t_paper, "forest": _t_forest, "coral": _t_coral, "ink": _t_ink, "sky": _t_sky, "plum": _t_plum, "sand": _t_sand, "cobalt": _t_cobalt, "wine": _t_wine}


# ── 칸 · 딱지 · 점 · 체크 · 줄 · 표 ────────────────────────────
def panel(p, b, fill=None):
    """칸(또는 큰 판) 하나를 세트 방식으로 그린다."""
    P, st = p.st["panel"], p.st
    r, leaf = P.get("r", 0), bool(P.get("leaf"))
    fill = fill or st["sheet"]
    if P.get("blur"):
        p.blur(b, r, P["blur"])
    if P.get("shadow"):
        dx, dy, c = P["shadow"]
        p.shape([b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy], r, leaf, fill=c)
    p.shape(b, r, leaf, fill=fill, line=P.get("line"), lw=P.get("lw", 0))
    if P.get("dash"):
        i = [b[0] + 9, b[1] + 9, b[2] - 9, b[3] - 9]
        p.dash(i[0] + 6, i[1], i[2] - 6, i[1], P["dash"], 1.8)
        p.dash(i[0] + 6, i[3], i[2] - 6, i[3], P["dash"], 1.8)
        p.dash(i[0], i[1] + 6, i[0], i[3] - 6, P["dash"], 1.8)
        p.dash(i[2], i[1] + 6, i[2], i[3] - 6, P["dash"], 1.8)
    if P.get("inner"):
        p.box([b[0] + 8, b[1] + 8, b[2] - 8, b[3] - 8], line=P["inner"], lw=1.2, r=max(0, r - 5))
    if P.get("side"):
        c, w = P["side"]
        p.clip(b, r, lambda: p.box([b[0], b[1], b[0] + w, b[3]], fill=c), leaf)


def cap(p, b, hc, fill=None):
    """칸 머리(위쪽 hc만큼). 그 위에 얹을 글자색을 돌려준다."""
    st, P = p.st, p.st["panel"]
    kind = st["cap"]
    if kind in ("fill", "soft"):
        c = fill or (st["head"] if kind == "fill" else st["soft"])
        lw = P.get("lw", 0) if P.get("line") and kind == "soft" else 0
        p.clip([b[0] + lw, b[1] + lw, b[2] - lw, b[3] - lw], max(0, P.get("r", 0) - lw), lambda: p.box([b[0], b[1], b[2], b[1] + hc], fill=c), bool(P.get("leaf")))
        return st.get("capfg", "#FFFFFF") if kind == "fill" else st["head"]
    rule(p, b[0] + 20, b[1] + hc, b[2] - 20, strong=True)
    return st["head"]


def foot(p, b, hf):
    """칸 아래쪽 옅은 자리(설명 글). 선으로 가르는 세트는 줄만 긋는다."""
    st, P = p.st, p.st["panel"]
    if st["cap"] == "line":
        rule(p, b[0] + 20, b[3] - hf, b[2] - 20)
        return
    lw = P.get("lw", 0) if P.get("line") else 0
    p.clip([b[0] + lw, b[1] + lw, b[2] - lw, b[3] - lw], max(0, P.get("r", 0) - lw), lambda: p.box([b[0], b[3] - hf, b[2], b[3]], fill=st["soft"]), bool(P.get("leaf")))


def rule(p, x0, y, x1, strong=False):
    st = p.st
    c = st["head"] if strong and st["cap"] == "line" else st["line"]
    if st.get("dashed"):
        p.dash(x0, y, x1, y, c, 2)
    else:
        p.line([(x0, y), (x1, y)], c, 2.5 if strong else 2)


def _badge_shape(p, kind, cx, cy, r, fill, st):
    if kind == "square":
        p.box([cx - r * 0.9, cy - r * 0.9, cx + r * 0.9, cy + r * 0.9], fill=fill, r=3)
    elif kind == "leaf":
        _leaf(p, cx, cy, r, fill)
    elif kind == "flower":
        _flower(p, cx, cy, r * 1.12, fill)
    elif kind == "block":
        p.box([cx - r * 0.9, cy - r * 0.9, cx + r * 0.9, cy + r * 0.9], fill=fill, r=4)
    elif kind == "drop":
        _drop(p, cx, cy - r * 0.12, r * 0.9, fill)
    elif kind == "diamond":
        _diamond(p, cx, cy, r * 1.18, fill)
    else:
        p.oval([cx - r, cy - r, cx + r, cy + r], fill=fill)


def badge(p, cx, cy, r, text, ring=None):
    """번호 딱지. ring = 딱지 둘레에 두를 색(짙은 머리 위에 얹을 때)."""
    st = p.st
    kind = st["badge"]
    if kind == "block":
        _badge_shape(p, kind, cx + 5, cy + 5, r, st["head"], st)
        _badge_shape(p, kind, cx, cy, r + 3.5, st["head"], st)
    elif kind == "duo":
        p.oval([cx - r + 6, cy - r + 6, cx + r + 6, cy + r + 6], fill=st["acc"])
    if ring:
        _badge_shape(p, kind, cx, cy, r + 5, ring, st)
    if kind == "ring":
        p.oval([cx - r, cy - r, cx + r, cy + r], fill=st["bfill"], line=st["bfg"], lw=3.5)
    elif kind == "flower":
        _badge_shape(p, kind, cx, cy, r, st["bfill"], st)
        p.oval([cx - r * 0.62, cy - r * 0.62, cx + r * 0.62, cy + r * 0.62], fill="#FFFFFF")
    else:
        _badge_shape(p, kind, cx, cy, r, st["bfill"], st)
    f = p.font(r * {"flower": 0.95, "diamond": 1.0, "drop": 1.0}.get(kind, 1.1), "display")
    p.text(cx, cy + (r * 0.14 if kind == "drop" else 0), str(text), f, st["bfg"], "mm")


def bullet(p, cx, cy, r=7):
    st = p.st
    kind, c = st["bullet"], st["bcol"]
    if kind == "star":
        _star(p, cx, cy, r * 1.5, c, 0.4)
    elif kind == "leaf":
        _leaf(p, cx, cy, r * 1.05, c)
    elif kind == "berry":
        p.oval([cx - r, cy - r, cx + r, cy + r], fill=c)
        p.oval([cx - r * 0.36, cy - r * 0.36, cx + r * 0.36, cy + r * 0.36], fill=st["head"])
    elif kind == "square":
        p.box([cx - r, cy - r, cx + r, cy + r], fill=c, line=st["head"], lw=2)
    elif kind == "kite":
        _diamond(p, cx, cy, r * 1.25, c)
    elif kind == "tri":
        p.poly([(cx - r, cy + r * 0.85), (cx + r, cy + r * 0.85), (cx, cy - r)], fill=c)
    elif kind == "drop":
        _drop(p, cx, cy - r * 0.1, r * 0.82, c)
    else:
        p.oval([cx - r * 0.8, cy - r * 0.8, cx + r * 0.8, cy + r * 0.8], fill=c)


def check(p, x, y, s=36):
    """체크 표시(왼쪽 위가 x, y)."""
    C = p.st["check"]
    b = [x, y, x + s, y + s]
    if C["shape"] == "circle":
        p.oval(b, fill=C.get("fill"), line=C.get("line"), lw=3.5)
    elif C["shape"] == "leaf":
        _leaf(p, x + s / 2, y + s / 2, s / 2, C.get("fill"))
    else:
        p.box(b, fill=C.get("fill"), line=C.get("line"), lw=3 if C.get("r", 0) else 2.5, r=C.get("r", 0))
    p.line([(x + s * 0.24, y + s * 0.53), (x + s * 0.43, y + s * 0.71), (x + s * 0.77, y + s * 0.31)], C["tick"], s * 0.125)


def grid(p, x, y, cws, hs, head=False):
    """표 바탕(색·줄)을 세트 방식으로 그린다. 줄마다 위쪽 y를 돌려준다. 글자는 부르는 쪽이 얹는다."""
    st, T = p.st, p.st["table"]
    wt, gap, cg, r = sum(cws), T.get("gap", 0), T.get("cgap", 0), T.get("r", 0)
    ys, yy = [], y
    for h in hs:
        ys.append(yy)
        yy += h + gap
    bottom = yy - gap

    def row(i):
        ry, h = ys[i], hs[i]
        if head and i == 0:
            if T.get("head"):
                p.box([x, ry, x + wt, ry + h], fill=T["head"])
        else:
            n = i - (1 if head else 0)
            c = T.get("alt") if (T.get("alt") and n % 2 == 1) else T.get("val")
            if c:
                p.box([x, ry, x + wt, ry + h], fill=c)
            if T.get("key"):
                p.box([x, ry, x + cws[0], ry + h], fill=T["key"])
            if T.get("keybar"):
                p.box([x, ry + 9, x + 6, ry + h - 9], fill=T["keybar"], r=3)
        if cg:
            cx = x
            for w in cws[:-1]:
                cx += w
                p.box([cx - cg, ry, cx, ry + h], fill=st["sheet"])
    if gap:
        for i in range(len(hs)):
            p.clip([x, ys[i], x + wt, ys[i] + hs[i]], r, lambda i=i: row(i))
    else:
        p.clip([x, y, x + wt, bottom], r, lambda: [row(i) for i in range(len(hs))])
        if T.get("rule"):
            c, lw = T["rule"]
            for i in range(1, len(hs)):
                if head and i == 1 and T.get("head"):
                    continue
                if T.get("dash"):
                    p.dash(x, ys[i], x + wt, ys[i], c, lw)
                else:
                    p.line([(x, ys[i]), (x + wt, ys[i])], c, lw)
        if T.get("vline"):
            c, lw = T["vline"]
            cx = x
            for w in cws[:-1]:
                cx += w
                p.line([(cx, y), (cx, bottom)], c, lw)
        if T.get("bold"):
            for yy2 in (y, bottom) + ((ys[1],) if head and len(ys) > 1 else ()):
                p.line([(x, yy2), (x + wt, yy2)], T["bold"], 3 if yy2 in (y, bottom) else 2)
        if T.get("frame"):
            c, lw = T["frame"]
            p.box([x, y, x + wt, bottom], line=c, lw=lw, r=r)
    return ys
