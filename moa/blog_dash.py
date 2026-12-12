"""글 속 카드 — 앱 화면 수준으로(v7.66, 2026-12-12 사용자: 앱 통계 화면의 짙은 그래프 카드를 보여 주며
"이 정도밖에 안 되나, 최소한 앱에서 그래프 수준으로 확 퀄리티 올려줘").

우석World 앱 화면과 같은 말투로 그린다: 둥근 모서리의 짙은 카드(큰 숫자 하나가 주인공, 옅은 머리말, 가는 구분선, 아래 숫자 줄)와
흰 카드(가는 테두리, 짙은 글자, 강조색 숫자). 숫자 카드(그래프·한 장 정리·한 줄 정리)는 짙게, 목록·표 카드는 희게 — 글 안에서 번갈아 보인다.
글꼴은 Pretendard(assets/fonts, SIL OFL). 색은 글 번호로 돌아가는 여섯 벌(PALS, 첫째가 앱 색).

- 글자·숫자는 모두 여기서 직접 그린다. 값을 바꾸거나 지어 넣지 않는다(숫자 강조는 글에 있는 낱말의 굵기·색만 바꾼다).
- 함수 이름·인자는 blog_cards 의 것과 같다. blog_cards 가 먼저 여기를 부르고, 못 그리면(None) 예전 카드 세트로 그린다.
"""
import os
import re

W = 1200
S = 2
PAD = 64
FDIR = os.path.join(os.path.dirname(__file__), "assets", "fonts")
FONT = {"xb": "Pretendard-ExtraBold.otf", "sb": "Pretendard-SemiBold.otf", "r": "Pretendard-Regular.otf"}

# (이름, 짙은 바탕, 강조, 둘째 강조, 흰 카드에서 쓰는 짙은 강조, 그 옅은 색)
PALS = (("ink", "#14292F", "#D8F26A", "#F2A283", "#0E7466", "#E3F1EC"),
        ("navy", "#141C3A", "#FFD84D", "#8FB8FF", "#2447C8", "#E4EAFF"),
        ("plum", "#2A1A3A", "#F7A8D8", "#B8F2A0", "#9A2D86", "#F7E6F3"),
        ("forest", "#12301F", "#B9F27C", "#FFC27A", "#1E7A3E", "#E3F3E7"),
        ("coal", "#1B1D22", "#7FE3D0", "#FFB199", "#0F7A6C", "#E1F2EF"),
        ("wine", "#3A1620", "#FFC857", "#F6A5A5", "#A32B3F", "#FBE7EA"))
SEED = {"n": 0}          # blog_cards.use_theme 가 글 번호를 넣는다


def _mix(a, b, t):
    a, b = a.lstrip("#"), b.lstrip("#")
    return "#" + "".join(f"{round(int(a[i:i + 2], 16) * (1 - t) + int(b[i:i + 2], 16) * t):02X}" for i in (0, 2, 4))


def _plain(s):
    return re.sub(r"\*\*|__|`|==", "", str(s or "")).strip()


def _num(v):
    return f"{v:.1f}".rstrip("0").rstrip(".") if v != int(v) else f"{int(v):,}"


class D:
    """두 배로 그려 줄이는 붓. 치수는 줄인 뒤 기준."""

    def __init__(self, dark=True):
        from PIL import Image, ImageDraw
        _, bg, a, b, deep, tint = PALS[int(SEED["n"] or 0) % len(PALS)]
        self.dark = dark
        if dark:
            self.bg, self.fg, self.acc, self.acc2 = bg, "#FFFFFF", a, b
            self.mute, self.line, self.track = _mix(bg, "#FFFFFF", 0.62), _mix(bg, "#FFFFFF", 0.16), _mix(bg, "#FFFFFF", 0.09)
            self.dim = _mix(a, bg, 0.56)
        else:
            self.bg, self.fg, self.acc, self.acc2 = "#FFFFFF", bg, deep, _mix(deep, "#FFFFFF", 0.35)
            self.mute, self.line, self.track = _mix(bg, "#FFFFFF", 0.42), _mix(bg, "#FFFFFF", 0.86), tint
            self.dim = _mix(deep, "#FFFFFF", 0.62)
        self.tint, self.deep, self.night, self.pop = tint, deep, bg, a
        self.im = Image.new("RGB", (8, 8))
        self.d = ImageDraw.Draw(self.im)
        self._fc = {}
        self.ok = all(os.path.isfile(os.path.join(FDIR, f)) for f in FONT.values())
        self.w = self.h = 0

    def open(self, h):
        from PIL import Image, ImageDraw
        self.w, self.h = W, int(h)
        self.im = Image.new("RGB", (W * S, self.h * S), "#FFFFFF")
        self.d = ImageDraw.Draw(self.im)
        if self.dark:
            self.rr([0, 0, W, self.h], 52, fill=self.bg)
        else:
            self.rr([1.5, 1.5, W - 1.5, self.h - 1.5], 50, fill=self.bg, line=_mix(self.night, "#FFFFFF", 0.8), lw=3)
        return self

    def f(self, size, w="sb"):
        from PIL import ImageFont
        k = (size, w)
        if k not in self._fc:
            self._fc[k] = ImageFont.truetype(os.path.join(FDIR, FONT[w]), int(size * S))
        return self._fc[k]

    def tw(self, t, f):
        return self.d.textlength(t, font=f) / S

    def text(self, x, y, t, f, fill, anchor="lm"):
        self.d.text((x * S, y * S), t, font=f, fill=fill, anchor=anchor)

    def rr(self, b, r, fill=None, line=None, lw=0):
        b = [v * S for v in b]
        if b[2] - b[0] < 1 or b[3] - b[1] < 1:
            return
        self.d.rounded_rectangle(b, radius=max(0, min(r * S, (b[2] - b[0]) / 2, (b[3] - b[1]) / 2)), fill=fill, outline=line, width=max(1, round(lw * S)) if line else 0)

    def oval(self, b, fill=None, line=None, lw=0):
        self.d.ellipse([v * S for v in b], fill=fill, outline=line, width=max(1, round(lw * S)) if line else 0)

    def hl(self, x0, y, x1, c=None, lw=2):
        self.d.line([(x0 * S, y * S), (x1 * S, y * S)], fill=c or self.line, width=max(1, round(lw * S)))

    def vl(self, x, y0, y1, c=None, lw=2):
        self.d.line([(x * S, y0 * S), (x * S, y1 * S)], fill=c or self.line, width=max(1, round(lw * S)))

    def tick(self, x, y, s, c, lw=None):
        self.d.line([((x + s * 0.24) * S, (y + s * 0.53) * S), ((x + s * 0.44) * S, (y + s * 0.71) * S), ((x + s * 0.77) * S, (y + s * 0.32) * S)], fill=c, width=round((lw or s * 0.12) * S), joint="curve")

    def wrap(self, t, f, width, n):
        from . import blog_cards as BC
        return BC._wrap(self.d, _plain(t), f, width * S, n)

    def bal(self, t, f, width, n):
        """줄 길이가 고르게 나뉘도록(마지막 줄에 한 낱말만 남지 않게) 줄을 나눈다."""
        lines = self.wrap(t, f, width, n)
        if len(lines) < 2 or lines[-1].endswith("…"):
            return lines
        w = width
        while w > width * 0.55:
            nxt = self.wrap(t, f, w - 24, n)
            if len(nxt) != len(lines) or nxt[-1].endswith("…"):
                break
            lines, w = nxt, w - 24
        return lines

    def one(self, t, f, width):
        return (self.wrap(t, f, width, 1) or [""])[0]

    def fit(self, t, sizes, w, weight="xb"):
        """한 줄에 들어가는 가장 큰 글자."""
        for sz in sizes:
            f = self.f(sz, weight)
            if self.tw(t, f) <= w:
                return f, sz
        return self.f(sizes[-1], weight), sizes[-1]

    def rich(self, x, y, line, f, fb, fill, hot):
        """한 줄을 쓰되 숫자가 든 낱말은 굵게·강조색으로."""
        sp = self.tw(" ", f)
        for wd in line.split(" "):
            num = bool(re.search(r"\d", wd))
            self.text(x, y, wd, fb if num else f, hot if num else fill)
            x += self.tw(wd, fb if num else f) + sp

    def head(self, title, right=None, y=PAD):
        """카드 머리말(왼쪽 위 제목, 오른쪽에 작은 알약). 내용이 시작할 y."""
        f = self.f(38, "xb")
        rw = 0
        if right:
            fr = self.f(26, "sb")
            rw = self.tw(right, fr) + 44
            self.rr([W - PAD - rw, y - 4, W - PAD, y + 46], 25, fill=self.track)
            self.text(W - PAD - rw / 2, y + 21, right, fr, self.acc if not self.dark else self.fg, "mm")
        self.text(PAD, y + 21, self.one(title, f, W - PAD * 2 - rw - 20), f, self.fg if not self.dark else _mix(self.bg, "#FFFFFF", 0.86))
        return y + 46 + 34

    def save(self, path):
        from PIL import Image
        self.im.resize((self.w, self.h), Image.LANCZOS).save(path, "PNG", optimize=True)
        return path


def _pen(dark=True):
    try:
        p = D(dark)
        return p if p.ok else None
    except Exception:
        return None


# ───────────────────────── 숫자 그래프(조사·내 기록) ─────────────────────────
def _draw(fn, dark, est):
    """높이를 미리 알 수 없는 카드: 넉넉한 판에 그린 뒤 실제 높이로 자른다. fn(p) 는 내용의 아래쪽 y 를 돌려준다."""
    from PIL import Image, ImageDraw
    p = _pen(dark)
    if not p:
        return None
    p.w, p.h = W, est
    p.im = Image.new("RGB", (W * S, est * S), "#FFFFFF")
    p.d = ImageDraw.Draw(p.im)
    bottom = fn(p, measure=True)                      # 1) 높이 재기(같은 코드로 한 번 그려 본다)
    if bottom is None:
        return None
    p.open(int(bottom))
    fn(p, measure=False)                              # 2) 맞는 높이의 카드에 다시 그린다
    return p


def hbars(path, title, rows, unit="%", source=""):
    """조사 숫자 그래프: 가장 큰 값을 크게, 아래에 막대. 값은 글의 근거 자료에 있는 숫자다."""
    pairs = []
    for r in rows or []:
        try:
            pairs.append((_plain(r[0])[:22], max(0.0, float(r[1]))))
        except (TypeError, ValueError, IndexError):
            continue
    pairs = pairs[:6]
    if len(pairs) < 2 or not any(v for _, v in pairs):
        return None
    mx = max(v for _, v in pairs)
    hot = next(i for i, (_, v) in enumerate(pairs) if v == mx)
    return _graph(path, _plain(title)[:26], pairs, _plain(unit)[:4], _plain(source)[:46], pairs[hot][0], _num(mx), _num, hot)


def bars(path, title, labels, values, unit=""):
    """내 기록 그래프: 달마다 막대(가계부를 달마다 합친 값). 큰 숫자는 가장 최근 달."""
    pairs = [(str(a), max(0, float(b or 0))) for a, b in zip(labels or [], values or [])][:12]
    if len(pairs) < 2 or not any(v for _, v in pairs):
        return None

    def val(v):
        if unit == "원":
            return (f"{v / 10000:.1f}".rstrip("0").rstrip(".") + "만") if v >= 10000 else f"{int(v):,}"
        return f"{int(v):,}"
    last = len(pairs) - 1
    return _graph(path, _plain(title)[:28], pairs, "" if unit == "원" and pairs[last][1] >= 10000 else unit, "", f"가장 최근 · {pairs[last][0]}",
                  val(pairs[last][1]) + ("원" if unit == "원" and pairs[last][1] >= 10000 else ""), val, last)


def _graph(path, title, pairs, unit, source, hero_lab, hero_val, fmt, hot_i):
    n = len(pairs)
    mx = max(v for _, v in pairs) or 1
    cols = n <= 12 and all(len(lab) <= (4 if n > 6 else 7) for lab, _ in pairs)      # 이름이 짧으면 세로 막대(앱 그래프처럼), 길면 가로 막대

    def body(p, measure):
        fnum, _ = p.fit(hero_val, (196, 170, 146, 124), W - PAD * 2 - 220, "xb")
        y = p.head(title)
        cy = y + 96
        p.text(PAD - 6, cy, hero_val, fnum, p.acc)
        if unit:
            p.text(PAD + p.tw(hero_val, fnum) + 6, cy + 36, unit, p.f(76, "xb"), p.acc)
        y = cy + 122
        p.rr([PAD, y - 9, PAD + 18, y + 9], 5, fill=p.acc)
        p.text(PAD + 32, y, p.one(hero_lab, p.f(38, "sb"), W - PAD * 2 - 40), p.f(38, "sb"), p.fg)
        y += 56
        if cols:
            top, hh = y + 66, 300
            base = top + hh
            slot = (W - PAD * 2) / n
            bw = min(132, slot * 0.66)
            fv, fl = p.f(34 if n <= 6 else 24, "xb"), p.f(28 if n <= 6 else 22, "sb")
            for i, (lab, v) in enumerate(pairs):
                cx = PAD + slot * i + slot / 2
                bh = max(12, hh * v / mx) if v else 6
                col = (p.acc if i == hot_i else p.dim) if v else p.track
                p.rr([cx - bw / 2, base - bh, cx + bw / 2, base], min(18, bw / 3), fill=col)
                if bh > 22:
                    p.d.rectangle([(cx - bw / 2) * S, (base - 12) * S, (cx + bw / 2) * S, base * S], fill=col)      # 바닥은 반듯하게
                if v:
                    p.text(cx, base - bh - 28, fmt(v), fv, p.acc if i == hot_i else p.fg, "mm")
                p.text(cx, base + 36, lab, fl, p.fg if i == hot_i else p.mute, "mm")
            p.hl(PAD, base, W - PAD, p.line, 2)
            y = base + 80
        else:
            fl, fv = p.f(34, "sb"), p.f(40, "xb")
            lab_w = 330
            vw = max(p.tw(fmt(v) + unit, fv) for _, v in pairs)
            bx0, bx1 = PAD + lab_w, W - PAD - vw - 28
            y += 10
            for i, (lab, v) in enumerate(pairs):
                lines = p.wrap(lab, fl, lab_w - 24, 2)
                rh = 96 if len(lines) == 1 else 118
                cyr = y + rh / 2
                p.hl(PAD, y, W - PAD)
                for j, ln in enumerate(lines):
                    p.text(PAD, cyr + (j - (len(lines) - 1) / 2) * 42, ln, fl, p.fg if i == hot_i else _mix(p.bg, "#FFFFFF", 0.8))
                p.rr([bx0, cyr - 14, bx1, cyr + 14], 14, fill=p.track)
                p.rr([bx0, cyr - 14, bx0 + max(28, (bx1 - bx0) * v / mx), cyr + 14], 14, fill=p.acc if i == hot_i else p.dim)
                p.text(W - PAD, cyr, fmt(v) + unit, fv, p.acc if i == hot_i else p.fg, "rm")
                y += rh
            y += 4
        if source:
            p.hl(PAD, y, W - PAD)
            p.text(PAD, y + 46, "자료", p.f(26, "sb"), p.mute)
            p.text(PAD + p.tw("자료", p.f(26, "sb")) + 18, y + 46, p.one(source, p.f(26, "r"), W - PAD * 2 - 90), p.f(26, "r"), p.mute)
            return y + 92
        return y + PAD - 24
    p = _draw(body, True, 1500)
    return p.save(path) if p else None


# ───────────────────────── 핵심 3가지 ─────────────────────────
STAT = re.compile(r"^(.{2,}?)[\s:·]+((?:약\s*)?[0-9][0-9,.]*\s*(?:%p|%|만\s?원|억\s?원|천\s?원|원|명|건|배|일|개월|주|년|시간|분|회|편|곳|개|위|점|세|살|km|kg|g)?(?:\s?[~+-]|\s?이상|\s?이하|\s?미만|\s?초과|\s?안팎|\s?내외)?)$")


def stat(text):
    """'놓친 투자 기회 22.5%' → ('놓친 투자 기회', '22.5%'). 끝이 숫자 값이 아니면 (글 전체, '')."""
    t = _plain(text)
    m = STAT.match(t)
    return (m.group(1).strip(), m.group(2).strip()) if m and len(m.group(2)) <= 12 else (t, "")


def key3(path, title, items):
    """핵심 3가지(흰 카드): 칸마다 번호·제목, 그 아래 '작은 이름 / 큰 값'. 끝이 숫자인 줄만 큰 값으로 올리고, 아니면 글 그대로."""
    items = [x for x in (items or []) if isinstance(x, dict) and x.get("title")][:3]
    if len(items) < 2:
        return None
    n = len(items)
    gap = 40
    cw = (W - PAD * 2 - gap * (n - 1)) / n

    def body(p, measure):
        y0 = p.head(_plain(title)[:22], f"{n}가지")
        ft, fl, ftx = p.f(36, "xb"), p.f(27, "sb"), p.f(30, "sb")
        bottom = y0
        for i, it in enumerate(items):
            x = PAD + i * (cw + gap)
            if i:
                p.vl(x - gap / 2, y0 + 4, p.h - PAD + 6 if not measure else y0 + 10)
            p.oval([x, y0 + 2, x + 54, y0 + 56], fill=p.night)
            p.text(x + 27, y0 + 29, str(i + 1), p.f(28, "xb"), p.pop, "mm")
            y = y0 + 86
            for ln in p.wrap(it["title"], ft, cw, 2):
                p.text(x, y + 22, ln, ft, p.fg)
                y += 46
            y += 14
            for j, pt in enumerate([q for q in (it.get("points") or [])[:3] if _plain(q)]):
                lab, val = stat(pt)
                p.hl(x, y, x + cw)
                if val:
                    for ln in p.wrap(lab, fl, cw, 2):
                        p.text(x, y + 38, ln, fl, p.mute)
                        y += 34
                    fv, sz = p.fit(val, (62, 54, 46, 40), cw, "xb")
                    p.text(x - 2, y + 52, val, fv, p.acc if j == 0 else p.fg)
                    y += 104
                else:
                    y += 22
                    for ln in p.wrap(pt, ftx, cw, 3):
                        p.text(x, y + 20, ln, ftx, p.fg)
                        y += 42
                    y += 18
            bottom = max(bottom, y)
        return bottom + PAD - 22
    p = _draw(body, False, 1400)
    return p.save(path) if p else None


# ───────────────────────── 한 줄 정리 ─────────────────────────
def oneline(path, text):
    """핵심 한 줄 정리(짙은 카드): 큰 따옴표와 큰 글, 숫자가 든 낱말은 강조색."""
    text = _plain(text)
    if len(text) < 6:
        return None

    def body(p, measure):
        f, fb = p.f(60, "sb"), p.f(60, "xb")
        p.text(PAD - 8, PAD + 78, "“", p.f(240, "xb"), p.acc)
        p.text(PAD + 150, PAD + 22, "핵심 한 줄 정리", p.f(30, "sb"), p.mute)
        y = PAD + 150
        for ln in p.bal(text, fb, W - PAD * 2 - 20, 4):
            p.rich(PAD, y + 30, ln, f, fb, p.fg, p.acc)
            y += 86
        p.rr([PAD, y + 26, PAD + 96, y + 34], 4, fill=p.acc)
        return y + 34 + PAD
    p = _draw(body, True, 900)
    return p.save(path) if p else None


# ───────────────────────── 체크리스트 ─────────────────────────
def checklist(path, title, items):
    items = [_plain(x) for x in (items or []) if _plain(x)][:7]
    if not items:
        return None

    def body(p, measure):
        y = p.head(_plain(title)[:26], f"{len(items)}가지")
        f = p.f(36, "sb")
        for i, it in enumerate(items):
            lines = p.wrap(it, f, W - PAD * 2 - 84, 2)
            rh = 92 + (len(lines) - 1) * 48
            if i:
                p.hl(PAD, y, W - PAD)
            cy = y + rh / 2
            p.oval([PAD, cy - 25, PAD + 50, cy + 25], fill=p.acc)
            p.tick(PAD, cy - 25, 50, "#FFFFFF")
            for j, ln in enumerate(lines):
                p.text(PAD + 80, cy + (j - (len(lines) - 1) / 2) * 48, ln, f, p.fg)
            y += rh
        return y + PAD - 26
    p = _draw(body, False, 1400)
    return p.save(path) if p else None


# ───────────────────────── 한눈에 보기 표 ─────────────────────────
def table(path, title, rows):
    rows = [(_plain(r[0]), _plain(r[1])) for r in (rows or []) if isinstance(r, (list, tuple)) and len(r) >= 2 and r[0] and r[1]][:7]
    if len(rows) < 2:
        return None

    def body(p, measure):
        y = p.head(_plain(title)[:26])
        fk, fv, fb = p.f(30, "sb"), p.f(36, "sb"), p.f(36, "xb")
        kw = min(330, max(180, max(p.tw(k, fk) for k, _ in rows) + 50))
        for i, (k, v) in enumerate(rows):
            ka, va = p.wrap(k, fk, kw - 30, 2), p.wrap(v, fb, W - PAD * 2 - kw, 3)
            rh = max(len(ka) * 40, len(va) * 50) + 46
            p.hl(PAD, y, W - PAD, p.line if i else _mix(p.night, "#FFFFFF", 0.25), 2 if i else 3)
            cy = y + rh / 2
            for j, ln in enumerate(ka):
                p.text(PAD, cy + (j - (len(ka) - 1) / 2) * 40, ln, fk, p.mute)
            for j, ln in enumerate(va):
                p.rich(PAD + kw, cy + (j - (len(va) - 1) / 2) * 50, ln, fv, fb, p.fg, p.acc)
            y += rh
        return y + PAD - 30
    p = _draw(body, False, 1500)
    return p.save(path) if p else None


# ───────────────────────── 비교 표 ─────────────────────────
def compare(path, title, head, rows):
    head = [_plain(x) for x in (head or [])][:4]
    k = len(head)
    rows = [[_plain(c) for c in r[:k]] for r in (rows or []) if isinstance(r, (list, tuple)) and len(r) >= k][:7]
    if k < 3 or len(rows) < 2:
        return None

    def body(p, measure):
        y = p.head(_plain(title)[:26], f"{k - 1}곳" if k - 1 >= 2 else None)
        iw = W - PAD * 2
        first = 250 if k == 3 else 186
        rest = (iw - first) / (k - 1)
        xs = [PAD] + [PAD + first + rest * j for j in range(k - 1)]
        fh = p.f(30 if k == 3 else 26, "xb")
        fk, fv = p.f(27 if k == 3 else 24, "sb"), p.f(31 if k == 3 else 27, "sb")
        lh = 42 if k == 3 else 38
        hl_ = [p.wrap(c, fh, (first if j == 0 else rest) - 30, 2) for j, c in enumerate(head)]
        hh = max(len(c) for c in hl_) * 38 + 40
        p.rr([PAD - 16, y, W - PAD + 16, y + hh], 22, fill=p.night)
        for j, c in enumerate(hl_):
            for i2, ln in enumerate(c):
                p.text(xs[j] + (0 if j == 0 else 6), y + hh / 2 + (i2 - (len(c) - 1) / 2) * 38, ln, fh if j else p.f(24, "sb"), "#FFFFFF" if j else _mix(p.night, "#FFFFFF", 0.62))
        y += hh + 6
        for ri, r in enumerate(rows):
            cells = [p.wrap(c, fk if j == 0 else fv, (first if j == 0 else rest) - 30, 3) for j, c in enumerate(r)]
            rh = max(len(c) for c in cells) * lh + 44
            if ri:
                p.hl(PAD, y, W - PAD)
            for j, c in enumerate(cells):
                unk = j and "".join(c).replace(" ", "") in ("확인필요", "-", "정보없음")
                for i2, ln in enumerate(c):
                    p.text(xs[j] + (0 if j == 0 else 6), y + rh / 2 + (i2 - (len(c) - 1) / 2) * lh, ln, fk if j == 0 else fv, p.mute if j == 0 else _mix(p.night, "#FFFFFF", 0.6) if unk else p.fg)
            y += rh
        return y + PAD - 30
    p = _draw(body, False, 1700)
    return p.save(path) if p else None


# ───────────────────────── 경우별 계산 ─────────────────────────
def calc(path, title, rows):
    rows = [r for r in (rows or []) if isinstance(r, dict) and r.get("case") and r.get("result")][:6]
    if len(rows) < 2:
        return None

    def body(p, measure):
        y = p.head(_plain(title)[:24], f"{len(rows)}가지 경우")
        fc, ff, fn = p.f(38, "xb"), p.f(30, "r"), p.f(26, "r")
        rw = 430
        lw = W - PAD * 2 - 76 - rw - 30
        for i, r in enumerate(rows):
            case = p.wrap(r["case"], fc, lw, 2)
            form = p.wrap(r.get("formula") or "", ff, lw, 2) if r.get("formula") else []
            big = _plain(r["result"])
            parts = [big]
            fr, sz = p.fit(big, (58, 50, 44, 38), rw, "xb")
            if p.tw(big, fr) > rw:                      # 긴 값은 쉼표마다 한 줄씩
                parts = [x.strip() for x in re.split(r",\s+", big) if x.strip()][:3] or [big]
                fr, sz = p.fit(max(parts, key=len), (38, 34, 30), rw, "xb")
                parts = [p.one(x, fr, rw) for x in parts]
            note = p.one(r.get("note") or "", fn, rw) if r.get("note") else ""
            lh_ = len(case) * 50 + len(form) * 40 + (8 if form else 0)
            rh = max(lh_, len(parts) * sz * 1.25 + (36 if note else 0)) + 52
            p.hl(PAD, y, W - PAD, p.line if i else _mix(p.night, "#FFFFFF", 0.25), 2 if i else 3)
            cy = y + rh / 2
            p.oval([PAD, cy - 27, PAD + 54, cy + 27], fill=p.night)
            p.text(PAD + 27, cy, str(i + 1), p.f(28, "xb"), p.pop, "mm")
            ty = cy - lh_ / 2 + 25
            for ln in case:
                p.text(PAD + 76, ty, ln, fc, p.fg)
                ty += 50
            ty += 4
            for ln in form:
                p.text(PAD + 76, ty - 4, ln, ff, p.mute)
                ty += 40
            ry = cy - (len(parts) * sz * 1.25 + (36 if note else 0)) / 2 + sz * 0.62
            for ln in parts:
                p.text(W - PAD, ry, ln, fr, p.acc, "rm")
                ry += sz * 1.25
            if note:
                p.text(W - PAD, ry - sz * 0.3 + 8, note, fn, p.mute, "rm")
            y += rh
        return y + PAD - 30
    p = _draw(body, False, 1900)
    return p.save(path) if p else None


# ───────────────────────── 한 장 정리 ─────────────────────────
def onepage(path, title, items, total=None):
    items = [x for x in (items or []) if isinstance(x, dict) and x.get("name") and x.get("big")][:6]
    if len(items) < 3:
        return None
    tot = total if isinstance(total, dict) and total.get("value") else None

    def body(p, measure):
        y0 = p.head(_plain(title)[:22], f"{len(items)}가지")
        gap = 28
        cw = (W - PAD * 2 - gap) / 2
        ch = 232
        fn_, fl = p.f(30, "sb"), p.f(27, "r")
        for i, it in enumerate(items):
            alone = i == len(items) - 1 and len(items) % 2 == 1
            x, y = PAD + (i % 2) * (cw + gap), y0 + (i // 2) * (ch + gap)
            w = W - PAD * 2 if alone else cw
            p.rr([x, y, x + w, y + ch], 30, fill=p.track)
            p.text(x + 30, y + 44, f"{i + 1:02d}", p.f(26, "xb"), p.acc)
            p.text(x + 78, y + 44, p.one(it["name"], fn_, w - 110), fn_, _mix(p.bg, "#FFFFFF", 0.82))
            big = _plain(it["big"])
            fb, _ = p.fit(big, (56, 48, 42, 36, 30), w - 60, "xb")
            p.text(x + 28, y + 108, p.one(big, fb, w - 60), fb, p.fg if i else p.acc)
            yy = y + 164
            for ln in [str(v) for v in (it.get("lines") or [])][:2]:
                p.text(x + 30, yy, p.one(ln, fl, w - 60), fl, p.mute)
                yy += 36
        y = y0 + ((len(items) + 1) // 2) * (ch + gap) - gap
        if tot:
            y += 36
            p.hl(PAD, y, W - PAD)
            p.text(PAD, y + 50, _plain(tot.get("label") or "합계")[:20], p.f(28, "sb"), p.mute)
            fv, _ = p.fit(_plain(tot["value"]), (72, 62, 52, 44), W - PAD * 2, "xb")
            p.text(PAD - 2, y + 118, p.one(tot["value"], fv, W - PAD * 2), fv, p.acc)
            y += 160
            if tot.get("note"):
                p.text(PAD, y + 12, p.one(tot["note"], p.f(26, "r"), W - PAD * 2), p.f(26, "r"), p.mute)
                y += 44
        return y + PAD - 14
    p = _draw(body, True, 1800)
    return p.save(path) if p else None


# ───────────────────────── 흐름도 ─────────────────────────
def flow(path, title, sub, steps):
    """순서 카드(흰 카드): 번호 · 아이콘 · 칸 제목 · 설명을 화살표로 잇는다. 아이콘은 blog_icons 가 직접 그린다."""
    from . import blog_icons as BI
    steps = [x for x in (steps or []) if isinstance(x, dict) and x.get("title")][:4]
    if len(steps) < 3:
        return None
    n = len(steps)
    gap = 44
    cw = (W - PAD * 2 - gap * (n - 1)) / n

    def body(p, measure):
        y0 = p.head(_plain(title)[:24], _plain(sub)[:18] if sub else f"{n}단계")
        ft, fd = p.f(32, "xb"), p.f(26, "r")
        px = min(72, cw / 3.4)
        bottom = y0
        for i, st in enumerate(steps):
            x = PAD + i * (cw + gap)
            cx = x + cw / 2
            p.rr([x, y0, x + cw, y0 + 250], 30, fill=p.track)
            p.oval([x + 18, y0 + 18, x + 64, y0 + 64], fill=p.night)
            p.text(x + 41, y0 + 41, str(i + 1), p.f(24, "xb"), p.pop, "mm")
            try:
                ic = BI.render(str(st.get("icon") or ""), int(px * S), p.night, p.acc, "#FFFFFF")
                p.im.paste(ic, (int(cx * S - ic.width / 2), int((y0 + 132) * S - ic.height / 2)), ic)
            except Exception:
                pass
            if i < n - 1:
                ax, ay = x + cw + gap / 2, y0 + 125
                p.d.line([((ax - 9) * S, (ay - 13) * S), ((ax + 7) * S, ay * S), ((ax - 9) * S, (ay + 13) * S)], fill=p.acc, width=5 * S, joint="curve")
            y = y0 + 250 + 36
            for ln in p.wrap(st["title"], ft, cw, 2):
                p.text(cx, y, ln, ft, p.fg, "mm")
                y += 42
            y += 6
            for ln in p.wrap(st.get("desc") or "", fd, cw, 4):
                p.text(cx, y, ln, fd, p.mute, "mm")
                y += 36
            bottom = max(bottom, y)
        return bottom + PAD - 22
    p = _draw(body, False, 1200)
    return p.save(path) if p else None
