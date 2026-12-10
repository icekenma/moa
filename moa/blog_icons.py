"""흐름도 카드의 그림(v7.0): 선과 면으로 직접 그리는 아이콘 15개. 퍼 온 그림이 없다.

한 벌로 보이게 지키는 것(2026-12-10 사용자: "아이콘이 너무 초보 같다, 대폭 개선"):
- 모든 아이콘이 같은 틀을 쓴다: 옅은 둥근 바탕 → 살짝 어긋난 그림자(강조색을 옅게) → 본체(같은 굵기의 선, 끝과 모서리는 둥글게) → 작은 반짝임.
- 색은 넷뿐이다: 선(세트의 머리색), 강조색, 강조색을 옅게 한 색, 흰 면. 세트가 바뀌면 색만 바뀐다.
- 좌표는 가운데가 (0, 0)이고 반지름이 1인 칸 기준. 본체는 ±0.8 안에 그린다. 네 배로 그려 줄인다.
"""
import math

NAMES = ("building", "calc", "chart", "check", "doc", "calendar", "money", "person", "alert", "search", "phone", "car", "shield", "clock", "home",
         "card", "heart", "medical", "bowl", "gift")
LINE = 0.082                # 기본 선 굵기(반지름 대비)
SHIFT = (0.075, 0.095)      # 그림자가 어긋나는 만큼
UP = 2                      # 붓 크기의 몇 배로 그렸다가 줄일지


def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _mix(a, b, t):
    a, b = _hex(a), _hex(b)
    return "#%02X%02X%02X" % tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def _bez(p0, p1, p2, n=14):
    """2차 곡선의 점들(p0 빼고 p2까지)."""
    return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0], (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]) for t in (i / n for i in range(1, n + 1))]


def _arc(x, y, q, a0, a1, n=20):
    return [(x + math.cos(math.radians(a0 + (a1 - a0) * i / n)) * q, y + math.sin(math.radians(a0 + (a1 - a0) * i / n)) * q) for i in range(n + 1)]


class G:
    """아이콘 하나를 그리는 판. flat 이 있으면 그림자를 그리는 중이다(한 색으로, 자잘한 것은 빼고)."""

    def __init__(self, px, ink, acc, soft, paper="#FFFFFF"):
        from PIL import Image, ImageDraw
        self.n = int(px * 2.5)
        self.im = Image.new("RGBA", (self.n, self.n), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.im)
        self.r, self.c = px, self.n / 2
        self.ink, self.acc, self.soft, self.paper = ink, acc, soft, paper
        self.tint = _mix(acc, "#FFFFFF", 0.58)
        r_, g_, b_ = _hex(acc)
        self.mark = paper if (0.299 * r_ + 0.587 * g_ + 0.114 * b_) < 120 else ink      # 강조색 면 위에 얹는 표시: 강조색이 짙으면 흰색으로
        self.flat, self.dx, self.dy, self.ang = None, 0.0, 0.0, 0.0

    def P(self, x, y):
        if self.ang:
            a = math.radians(self.ang)
            x, y = x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)
        return (self.c + (x + self.dx) * self.r, self.c + (y + self.dy) * self.r)

    def stroke(self, pts, w=LINE, color=None, closed=False, detail=False):
        if self.flat and detail:
            return
        color, px, wp = self.flat or color or self.ink, [self.P(*p) for p in pts], max(1, w * self.r)
        self.d.line(px + ([px[0]] if closed else []), fill=color, width=round(wp), joint="curve")
        for x, y in px:                                  # 끝과 꺾이는 곳을 둥글게
            self.d.ellipse([x - wp / 2, y - wp / 2, x + wp / 2, y + wp / 2], fill=color)

    def poly(self, pts, fill=None, line=True, w=LINE, detail=False):
        if self.flat and detail:
            return
        if fill or self.flat:
            self.d.polygon([self.P(*p) for p in pts], fill=self.flat or fill)
        if line:
            self.stroke(pts, w, closed=True)

    def circle(self, x, y, q, **kw):
        self.poly(_arc(x, y, q, 0, 360, 48)[:-1], **kw)

    def oval(self, x, y, qx, qy, **kw):
        self.poly([(x + math.cos(math.radians(a)) * qx, y + math.sin(math.radians(a)) * qy) for a in range(0, 360, 8)], **kw)

    def box(self, x0, y0, x1, y1, rad=0.08, rads=None, **kw):
        """둥근 네모. rads = (왼쪽 위, 오른쪽 위, 오른쪽 아래, 왼쪽 아래) 모서리마다."""
        tl, tr, br, bl = rads or (rad,) * 4
        pts = []
        for (cx, cy, q, a0) in ((x1 - tr, y0 + tr, tr, -90), (x1 - br, y1 - br, br, 0), (x0 + bl, y1 - bl, bl, 90), (x0 + tl, y0 + tl, tl, 180)):
            pts += _arc(cx, cy, q, a0, a0 + 90, 6) if q > 0 else [(cx, cy)]
        self.poly(pts, **kw)

    def tick(self, x, y, s, w=LINE, color=None, detail=True):
        self.stroke([(x - s, y), (x - s * 0.28, y + s * 0.72), (x + s, y - s * 0.72)], w, color, detail=detail)

    def star(self, x, y, s, fill):
        self.poly([(x + math.cos(math.pi / 4 * i - math.pi / 2) * (s if i % 2 == 0 else s * 0.34), y + math.sin(math.pi / 4 * i - math.pi / 2) * (s if i % 2 == 0 else s * 0.34)) for i in range(8)],
                  fill=fill, line=False, detail=True)


# ── 아이콘 15개. 저마다 본체만 그린다(바탕·그림자·반짝임은 틀이 한다) ─────────────────
def _building(g):                               # 기관: 박공지붕과 기둥
    g.box(-.86, .64, .86, .8, .03, fill=g.tint)
    g.box(-.74, .48, .74, .64, .03, fill=g.paper)
    for x in (-.48, -.16, .16, .48):
        g.box(x - .075, -.14, x + .075, .48, .02, fill=g.paper, w=.055)
    g.box(-.7, -.3, .7, -.14, .02, fill=g.paper)
    g.poly([(-.8, -.3), (0, -.8), (.8, -.3)], fill=g.acc)
    g.circle(0, -.47, .085, fill=g.paper, w=.05, detail=True)


def _calc(g):                                   # 계산기
    g.box(-.52, -.8, .52, .8, .13, fill=g.paper)
    g.box(-.36, -.62, .36, -.3, .06, fill=g.tint, w=.055)
    g.stroke([(.0, -.46), (.24, -.46)], .07, detail=True)
    for y in (-.06, .22, .5):
        for x in (-.28, -.02):
            g.box(x - .09, y - .09, x + .09, y + .09, .045, fill=g.ink, line=False, detail=True)
    g.box(.15, -.15, .37, .03, .045, fill=g.ink, line=False, detail=True)
    g.box(.15, .13, .37, .59, .06, fill=g.acc, w=.05, detail=True)


def _chart(g):                                  # 오르는 막대와 추세선
    g.box(-.62, .28, -.34, .7, .04, fill=g.paper)
    g.box(-.14, .0, .14, .7, .04, fill=g.tint)
    g.box(.34, -.34, .62, .7, .04, fill=g.acc)
    g.stroke([(-.8, .7), (.8, .7)])
    g.stroke([(-.72, -.14), (-.36, -.44), (-.06, -.3), (.46, -.72)], .075, detail=True)
    g.stroke([(.2, -.76), (.5, -.76), (.5, -.46)], .075, detail=True)


def _check(g):                                  # 점검표와 확인 딱지
    g.box(-.56, -.66, .56, .82, .1, fill=g.paper)
    g.box(-.24, -.84, .24, -.54, .08, fill=g.acc)
    for i, y in enumerate((-.24, .1, .44)):
        g.box(-.4, y - .1, -.2, y + .1, .04, fill=g.tint if i < 2 else g.paper, w=.05, detail=True)
        if i < 2:
            g.tick(-.3, y, .065, .045)
        g.stroke([(-.04, y), (.34 if i != 1 else .2, y)], .06, detail=True)
    g.circle(.5, .6, .29, fill=g.acc)
    g.tick(.5, .61, .13, .08, g.mark)


def _doc(g):                                    # 서류: 접힌 귀, 머리 띠, 도장
    g.poly([(-.52, -.74)] + _arc(-.46, -.74, .06, 180, 270, 4) + [(.2, -.8), (.52, -.48)] + _arc(.46, .74, .06, 0, 90, 4) + _arc(-.46, .74, .06, 90, 180, 4), fill=g.paper)
    g.poly([(.2, -.8), (.2, -.48), (.52, -.48)], fill=g.tint, detail=True)
    g.box(-.34, -.58, -.02, -.42, .04, fill=g.acc, line=False, detail=True)
    for y, x1 in ((-.2, .34), (.02, .34), (.24, .1)):
        g.stroke([(-.34, y), (x1, y)], .06, detail=True)
    g.circle(.26, .5, .17, fill=g.acc, w=.05, detail=True)
    g.stroke([(-.34, .5), (-.06, .5)], .06, detail=True)


def _calendar(g):                               # 달력: 고리 둘, 표시한 날
    g.box(-.7, -.56, .7, .76, .12, fill=g.paper)
    g.box(-.7, -.56, .7, -.2, rads=(.12, .12, 0, 0), fill=g.acc)
    for x in (-.36, .36):
        g.stroke([(x, -.74), (x, -.44)], .1)
    for y in (.08, .44):
        for x in (-.4, 0, .4):
            if (x, y) != (0, .44):
                g.box(x - .1, y - .1, x + .1, y + .1, .04, fill=g.tint, line=False, detail=True)
    g.circle(0, .44, .18, fill=g.acc, w=.055, detail=True)
    g.tick(0, .45, .075, .05, g.mark)


def _money(g):                                  # 동전 더미와 큰 동전
    for i in range(3):
        y = .56 - i * .24
        g.oval(-.28, y + .14, .44, .13, fill=g.tint, w=.06)
        g.poly([(-.72, y), (.16, y), (.16, y + .14), (-.72, y + .14)], fill=g.tint, line=False)
        g.stroke([(-.72, y), (-.72, y + .14)], .06)
        g.stroke([(.16, y), (.16, y + .14)], .06)
        g.oval(-.28, y, .44, .13, fill=g.paper if i < 2 else g.acc, w=.06)
    g.circle(.36, -.32, .43, fill=g.acc)
    g.stroke(_arc(.36, -.32, .31, 0, 360, 40), .04, color=g.mark, detail=True)
    g.stroke([(.2, -.45), (.28, -.18), (.36, -.4), (.44, -.18), (.52, -.45)], .055, color=g.mark, detail=True)
    g.stroke([(.17, -.34), (.55, -.34)], .04, color=g.mark, detail=True)


def _person(g):                                 # 사람: 머리와 어깨
    g.poly([(-.66, .8)] + _bez((-.66, .8), (-.66, .16), (0, .14)) + _bez((0, .14), (.66, .16), (.66, .8)), fill=g.paper)
    g.poly([(-.18, .17), (0, .44), (.18, .17)], fill=g.tint, w=.055, detail=True)
    g.box(.2, .46, .46, .62, .04, fill=g.acc, w=.045, detail=True)
    g.circle(0, -.32, .31, fill=g.acc)
    g.stroke(_arc(0, -.32, .2, 200, 250, 6), .055, color=g.paper, detail=True)


def _alert(g):                                  # 주의: 둥근 세모와 느낌표
    g.poly([(0, -.7), (.78, .62), (-.78, .62)], fill=g.acc, w=.11)
    g.stroke([(0, -.26), (0, .16)], .13, color=g.mark, detail=True)
    g.circle(0, .4, .075, fill=g.mark, line=False, detail=True)


def _search(g):                                 # 돋보기
    g.stroke([(.26, .26), (.7, .7)], .21)
    g.stroke([(.46, .46), (.66, .66)], .085, color=g.acc, detail=True)
    g.circle(-.12, -.12, .52, fill=g.paper, w=.095)
    g.circle(-.12, -.12, .36, fill=g.tint, line=False, detail=True)
    g.stroke(_arc(-.12, -.12, .25, 195, 255, 8), .07, color=g.paper, detail=True)


def _phone(g):                                  # 휴대폰: 살짝 기울인 화면
    g.ang = -8
    g.box(-.42, -.8, .42, .8, .15, fill=g.paper)
    g.box(-.31, -.6, .31, .58, .05, fill=g.tint, w=.05, detail=True)
    g.box(-.31, -.6, .31, -.38, rads=(.05, .05, 0, 0), fill=g.acc, w=.05, detail=True)
    g.circle(-.15, -.16, .09, fill=g.paper, w=.045, detail=True)
    g.stroke([(.02, -.2), (.2, -.2)], .05, detail=True)
    g.stroke([(.02, -.1), (.12, -.1)], .05, detail=True)
    g.box(-.2, .18, .2, .4, .11, fill=g.acc, w=.05, detail=True)
    g.stroke([(-.09, .69), (.09, .69)], .05, detail=True)
    g.ang = 0


def _car(g):                                    # 자동차 옆모습
    g.poly([(-.84, .34), (-.84, .12)] + _bez((-.84, .12), (-.82, 0), (-.5, -.04)) + [(-.3, -.44), (.28, -.44), (.5, -.04)] + _bez((.5, -.04), (.84, 0), (.84, .16)) + [(.84, .34)], fill=g.acc)
    g.poly([(-.34, -.06), (-.22, -.32), (-.03, -.32), (-.03, -.06)], fill=g.paper, w=.05, detail=True)
    g.poly([(.09, -.06), (.09, -.32), (.2, -.32), (.34, -.06)], fill=g.paper, w=.05, detail=True)
    g.stroke([(.62, .12), (.74, .12)], .07, color=g.paper, detail=True)
    for x in (-.46, .46):
        g.circle(x, .36, .2, fill=g.ink)
        g.circle(x, .36, .075, fill=g.paper, line=False, detail=True)
    g.stroke([(-.16, .62), (.16, .62)], .05, detail=True)
    g.stroke([(.76, .62), (.88, .62)], .05, detail=True)


def _shield(g):                                 # 방패와 확인 표시
    right = [(0, -.82)] + _bez((0, -.82), (.34, -.6), (.68, -.58)) + [(.68, -.06)] + _bez((.68, -.06), (.64, .52), (0, .84))
    left = [(-x, y) for x, y in reversed(right[1:-1])]
    g.poly(right + left, fill=g.paper)
    g.poly(right + [(0, .84)], fill=g.tint, line=False, detail=True)
    g.stroke(right + left, closed=True, detail=True)
    g.circle(0, -.02, .34, fill=g.acc, detail=True)
    g.tick(0, -.01, .15, .09, g.mark)


def _clock(g):                                  # 시계
    g.circle(0, 0, .74, fill=g.paper, w=.095)
    g.circle(0, 0, .55, fill=g.tint, line=False, detail=True)
    for a in (0, 90, 180, 270):
        c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
        g.stroke([(c * .43, s * .43), (c * .53, s * .53)], .06, detail=True)
    g.stroke([(0, -.34), (0, 0), (.24, .15)], .09, detail=True)
    g.circle(0, 0, .075, fill=g.acc, w=.045, detail=True)


def _home(g):                                   # 집
    g.box(.34, -.68, .54, -.28, .03, fill=g.paper)
    g.box(-.6, -.06, .6, .78, rads=(0, 0, .07, .07), fill=g.paper)
    g.poly([(-.84, -.04), (0, -.78), (.84, -.04)], fill=g.acc)
    g.box(-.15, .26, .15, .78, rads=(.15, .15, 0, 0), fill=g.acc, detail=True)
    g.box(.26, .14, .46, .34, .03, fill=g.tint, w=.05, detail=True)
    g.box(-.46, .14, -.26, .34, .03, fill=g.tint, w=.05, detail=True)


def _card(g):                                  # 카드: 칩과 띠
    g.ang = -6
    g.box(-.78, -.5, .78, .5, .12, fill=g.paper)
    g.box(-.78, -.3, .78, -.12, 0, fill=g.ink, line=False, detail=True)
    g.box(-.58, .02, -.26, .26, .05, fill=g.acc, w=.05, detail=True)
    g.stroke([(.1, .3), (.56, .3)], .06, detail=True)
    g.stroke(_arc(.36, .12, .1, -50, 50, 6), .045, detail=True)
    g.stroke(_arc(.36, .12, .18, -50, 50, 6), .045, detail=True)
    g.ang = 0


def _heart(g):                                 # 손 위의 하트(나눔·기부)
    g.poly([(0, .06)] + _bez((0, .06), (-.62, -.3), (-.38, -.62)) + _bez((-.38, -.62), (-.12, -.78), (0, -.48))
           + _bez((0, -.48), (.12, -.78), (.38, -.62)) + _bez((.38, -.62), (.62, -.3), (0, .06)), fill=g.acc)
    g.stroke(_arc(-.2, -.46, .1, 200, 260, 5), .05, color=g.paper, detail=True)
    g.poly([(-.82, .36), (-.4, .3)] + _bez((-.4, .3), (-.1, .26), (.12, .36)) + [(.36, .36)] + _bez((.36, .36), (.5, .44), (.36, .5))
           + [(.02, .5), (.62, .5)] + _bez((.62, .5), (.8, .4), (.86, .46)) + [(.52, .78), (-.82, .78)], fill=g.paper)


def _medical(g):                               # 구급함
    g.box(-.26, -.66, .26, -.4, .08, fill=g.tint)
    g.box(-.78, -.46, .78, .66, .14, fill=g.paper)
    g.box(-.12, -.22, .12, .44, .03, fill=g.acc, line=False, detail=True)
    g.box(-.34, .0, .34, .22, .03, fill=g.acc, line=False, detail=True)
    g.stroke([(-.78, -.18), (-.56, -.18)], .05, detail=True)
    g.stroke([(.56, -.18), (.78, -.18)], .05, detail=True)


def _bowl(g):                                  # 김이 나는 그릇(음식)
    for x in (-.24, 0, .24):
        g.stroke(_bez((x, -.2), (x - .12, -.42), (x, -.6)), .06, detail=True)
    g.poly([(-.8, -.02), (.8, -.02)] + _bez((.8, -.02), (.72, .6), (0, .62)) + _bez((0, .62), (-.72, .6), (-.8, -.02)), fill=g.acc)
    g.stroke([(-.86, -.02), (.86, -.02)], .09)
    g.box(-.28, .62, .28, .76, .04, fill=g.paper)
    g.stroke(_arc(-.36, .2, .2, 110, 160, 5), .05, color=g.paper, detail=True)


def _gift(g):                                  # 선물 상자
    g.box(-.68, -.18, .68, .76, .06, fill=g.paper)
    g.box(-.78, -.4, .78, -.12, .05, fill=g.acc)
    g.box(-.1, -.4, .1, .76, 0, fill=g.tint, w=.05, detail=True)
    g.poly([(0, -.4)] + _bez((0, -.4), (-.5, -.86), (-.42, -.48)) + [(0, -.4)], fill=g.tint, w=.06)
    g.poly([(0, -.4)] + _bez((0, -.4), (.5, -.86), (.42, -.48)) + [(0, -.4)], fill=g.tint, w=.06)


ICONS = {"building": _building, "calc": _calc, "chart": _chart, "check": _check, "doc": _doc, "calendar": _calendar, "money": _money, "person": _person,
         "alert": _alert, "search": _search, "phone": _phone, "car": _car, "shield": _shield, "clock": _clock, "home": _home,
         "card": _card, "heart": _heart, "medical": _medical, "bowl": _bowl, "gift": _gift}


def render(name, px, ink, acc, soft, paper="#FFFFFF"):
    """아이콘 하나를 투명 바탕의 그림으로(한 변 = 반지름 px의 2.5배). 모르는 이름은 집."""
    from PIL import Image
    fn = ICONS.get(name) or _home
    g = G(px * UP, ink, acc, soft, paper)
    g.circle(0, .03, .98, fill=soft, line=False)                       # 옅은 둥근 바탕
    g.stroke(_arc(0, .03, 1.1, 200, 250, 10), .035, color=_mix(acc, soft, .45))
    g.stroke(_arc(0, .03, 1.1, 20, 55, 8), .035, color=_mix(acc, soft, .45))
    g.flat, (g.dx, g.dy) = _mix(soft, ink, .17), SHIFT                 # 어긋난 그림자(바탕보다 한 톤 짙게)
    fn(g)
    g.flat, g.dx, g.dy, g.ang = None, 0.0, 0.0, 0.0
    fn(g)                                                              # 본체
    g.star(.92, -.66, .13, acc)                                        # 반짝임
    g.circle(1.04, -.36, .035, fill=ink, line=False)
    g.circle(-1.0, .44, .05, line=True, w=.035)
    return g.im.resize((g.n // UP, g.n // UP), Image.LANCZOS)


def paste(pen, name, cx, cy, r):
    """붓(blog_kit.Pen)의 그림 위에, 줄인 뒤 기준 좌표 (cx, cy)에 반지름 r로 놓는다."""
    from . import blog_kit as K
    st = pen.st
    im = render(name, int(r * K.S), st["head"], st["acc"], st["soft"], "#FFFFFF")
    pen.im.paste(im, (int(cx * K.S - im.width / 2), int(cy * K.S - im.height / 2)), im)
