"""흐름도 카드(v6.14): 제목 띠 + 한 줄 설명 + 번호가 붙은 칸 3~4개(칸 제목 · 그림 · 설명)를 화살표로 잇는다.
그림(아이콘)은 선과 도형으로 직접 그린다(퍼 온 그림 없음). 색은 그 글의 카드 테마를 따른다."""
from .blog_cards import CARD, W, _fonts, _plain, _wrap

ICONS = ("building", "calc", "chart", "check", "doc", "calendar", "money", "person", "alert", "search", "phone", "car", "shield", "clock", "home")
S = 2                                           # 두 배로 그려 줄인다(선이 매끄럽게)


def _icon(d, name, cx, cy, ink, acc, r=74):
    """가운데 (cx, cy), 반지름 r 안에 선 그림을 그린다."""
    w = 9
    L = lambda pts, **k: d.line([(cx + x * r, cy + y * r) for x, y in pts], fill=k.get("fill", ink), width=k.get("width", w), joint="curve")      # noqa: E731
    B = lambda x0, y0, x1, y1, **k: d.rounded_rectangle([cx + x0 * r, cy + y0 * r, cx + x1 * r, cy + y1 * r], radius=k.get("rad", 10), fill=k.get("fill"), outline=k.get("outline", ink), width=k.get("width", w))   # noqa: E731
    C = lambda x, y, q, **k: d.ellipse([cx + (x - q) * r, cy + (y - q) * r, cx + (x + q) * r, cy + (y + q) * r], fill=k.get("fill"), outline=k.get("outline", ink), width=k.get("width", w))   # noqa: E731
    if name == "building":
        B(-.95, -.25, -.4, .9, fill="#FFFFFF"); B(-.4, -.9, .3, .9, fill=acc); B(.3, -.05, .95, .9, fill="#FFFFFF")
        for y in (-.6, -.25, .1, .45):
            for x in (-.22, .02):
                d.rectangle([cx + x * r, cy + y * r, cx + (x + .12) * r, cy + (y + .16) * r], fill=ink)
        for y in (.05, .4):
            d.rectangle([cx - .74 * r, cy + y * r, cx - .62 * r, cy + (y + .16) * r], fill=ink)
            d.rectangle([cx + .56 * r, cy + (y + .15) * r, cx + .68 * r, cy + (y + .31) * r], fill=ink)
    elif name == "calc":
        B(-.7, -.9, .45, .9, fill="#FFFFFF"); B(-.5, -.7, .25, -.3, fill=acc, width=6)
        for y in (-.05, .3, .62):
            for x in (-.48, -.2, .08):
                d.rectangle([cx + x * r, cy + y * r, cx + (x + .17) * r, cy + (y + .17) * r], fill=ink)
        for i, y in enumerate((.75, .52, .29)):
            d.ellipse([cx + .2 * r, cy + (y - .16) * r, cx + .98 * r, cy + (y + .16) * r], fill=acc if i % 2 == 0 else "#FFFFFF", outline=ink, width=7)
    elif name == "chart":
        for x, h, f in ((-.85, .35, "#FFFFFF"), (-.45, .7, acc), (-.05, 1.15, acc)):
            d.rectangle([cx + x * r, cy + (.75 - h) * r, cx + (x + .3) * r, cy + .75 * r], fill=f, outline=ink, width=7)
        L([(-1, .78), (.55, .78)]); C(.42, .2, .34, fill="#FFFFFF"); L([(.66, .46), (.95, .8)], width=13)
    elif name == "check":
        B(-.7, -.75, .55, .92, fill="#FFFFFF"); B(-.3, -.95, .15, -.6, fill=acc, width=7)
        for y in (-.3, .08, .46):
            L([(-.5, y), (-.4, y + .1), (-.24, y - .1)], width=7); L([(-.08, y), (.35, y)], width=7)
        C(.6, .62, .34, fill=ink); L([(.42, .62), (.55, .76), (.8, .48)], fill="#FFFFFF", width=9)
    elif name == "doc":
        B(-.6, -.9, .6, .9, fill="#FFFFFF")
        for y in (-.5, -.15, .2, .55):
            L([(-.36, y), (.36 if y < .5 else .05, y)], width=7)
        d.polygon([(cx + .6 * r, cy - .9 * r), (cx + .6 * r, cy - .5 * r), (cx + .2 * r, cy - .9 * r)], fill=acc)
    elif name == "calendar":
        B(-.85, -.65, .85, .85, fill="#FFFFFF"); d.rectangle([cx - .85 * r, cy - .65 * r, cx + .85 * r, cy - .25 * r], fill=ink)
        for x in (-.45, .45):
            L([(x, -.9), (x, -.5)], width=11)
        for y in (.0, .38):
            for x in (-.55, -.12, .31):
                d.rectangle([cx + x * r, cy + y * r, cx + (x + .24) * r, cy + (y + .22) * r], fill=acc if (x, y) == (-.12, .38) else "#D5DEE2")
    elif name == "money":
        for i, y in enumerate((.7, .42, .14, -.14)):
            d.ellipse([cx - .85 * r, cy + (y - .2) * r, cx + .25 * r, cy + (y + .2) * r], fill=acc if i % 2 else "#FFFFFF", outline=ink, width=7)
        C(.45, -.35, .5, fill="#FFFFFF"); L([(.3, -.5), (.38, -.12), (.45, -.38), (.52, -.12), (.6, -.5)], width=7); L([(.22, -.38), (.68, -.38)], width=6)
    elif name == "person":
        C(0, -.45, .36, fill=acc); d.pieslice([cx - .8 * r, cy + .02 * r, cx + .8 * r, cy + 1.6 * r], 180, 360, fill="#FFFFFF", outline=ink, width=w); L([(-.8, .82), (.8, .82)])
    elif name == "alert":
        d.polygon([(cx, cy - .9 * r), (cx + .98 * r, cy + .8 * r), (cx - .98 * r, cy + .8 * r)], fill=acc, outline=ink); L([(0, -.9), (.98, .8), (-.98, .8), (0, -.9)])
        L([(0, -.35), (0, .25)], width=13); C(0, .52, .08, fill=ink)
    elif name == "search":
        C(-.15, -.15, .62, fill="#FFFFFF"); C(-.15, -.15, .36, fill=acc, width=5); L([(.3, .3), (.85, .85)], width=17)
    elif name == "phone":
        B(-.5, -.95, .5, .95, fill="#FFFFFF", rad=22); d.rectangle([cx - .36 * r, cy - .7 * r, cx + .36 * r, cy + .55 * r], fill=acc); C(0, .75, .07, fill=ink)
    elif name == "car":
        d.polygon([(cx - .6 * r, cy - .1 * r), (cx - .38 * r, cy - .6 * r), (cx + .38 * r, cy - .6 * r), (cx + .6 * r, cy - .1 * r)], fill=acc, outline=ink); L([(-.6, -.1), (-.38, -.6), (.38, -.6), (.6, -.1)])
        B(-.95, -.12, .95, .45, fill="#FFFFFF", rad=16)
        for x in (-.55, .55):
            C(x, .5, .22, fill=ink)
    elif name == "shield":
        d.polygon([(cx, cy - .95 * r), (cx + .8 * r, cy - .6 * r), (cx + .7 * r, cy + .3 * r), (cx, cy + .95 * r), (cx - .7 * r, cy + .3 * r), (cx - .8 * r, cy - .6 * r)], fill=acc, outline=ink)
        L([(0, -.95), (.8, -.6), (.7, .3), (0, .95), (-.7, .3), (-.8, -.6), (0, -.95)]); L([(-.32, .0), (-.08, .26), (.36, -.24)], width=12)
    elif name == "clock":
        C(0, 0, .9, fill="#FFFFFF"); C(0, 0, .62, fill=acc, width=4); L([(0, -.5), (0, 0), (.36, .22)], width=11)
    else:   # home
        d.polygon([(cx - .95 * r, cy - .05 * r), (cx, cy - .92 * r), (cx + .95 * r, cy - .05 * r)], fill=acc, outline=ink); L([(-.95, -.05), (0, -.92), (.95, -.05)])
        B(-.68, -.08, .68, .88, fill="#FFFFFF"); B(-.18, .3, .18, .88, fill=acc, width=7)


def flow(path, title, sub, steps):
    """steps = [{"title": 칸 제목, "desc": 설명, "icon": ICONS 가운데 하나}] 3~4개. 못 그리면 None."""
    F = _fonts()
    steps = [x for x in (steps or []) if isinstance(x, dict) and x.get("title")][:4]
    if not F or len(steps) < 3:
        return None
    from PIL import Image, ImageDraw
    w, h, m = W * S, 880 * S, 44 * S
    ink, acc, soft = CARD["head"], CARD["acc"], CARD["soft"]
    f = lambda size, b=False: F(size * S, b)                                  # noqa: E731
    im = Image.new("RGB", (w, h), CARD["paper"])
    d = ImageDraw.Draw(im)
    ft, fs, fh, fd, fn = f(56, True), f(30, True), f(34, True), f(28), f(34, True)
    d.rounded_rectangle([m, 36 * S, w - m, 136 * S], radius=50 * S, fill=ink)
    t = _wrap(d, _plain(title), ft, w - m * 2 - 80 * S, 1)[0]
    d.text(((w - d.textlength(t, font=ft)) / 2, 50 * S), t, font=ft, fill="#FFFFFF")
    y0 = 160 * S
    if sub:
        s = _wrap(d, _plain(sub), fs, w - m * 2 - 200 * S, 1)[0]
        sw = d.textlength(s, font=fs)
        d.rounded_rectangle([(w - sw) / 2 - 36 * S, y0, (w + sw) / 2 + 36 * S, y0 + 58 * S], radius=29 * S, fill=soft)
        d.text(((w - sw) / 2, y0 + 10 * S), s, font=fs, fill=ink)
        y0 += 58 * S
    n, gap = len(steps), 44 * S
    cw = (w - m * 2 - gap * (n - 1)) // n
    top, bot = y0 + 52 * S, h - 40 * S
    hh, dh = 128 * S, 196 * S                                                 # 칸 머리 높이, 설명 높이
    for i, st in enumerate(steps):
        x = m + i * (cw + gap)
        d.rounded_rectangle([x, top, x + cw, bot], radius=22 * S, fill="#FFFFFF", outline=ink, width=3 * S)
        d.rounded_rectangle([x, top, x + cw, top + hh], radius=22 * S, fill=ink)
        d.rectangle([x, top + hh - 24 * S, x + cw, top + hh], fill=ink)
        d.rounded_rectangle([x + 3 * S, bot - dh, x + cw - 3 * S, bot - 3 * S], radius=20 * S, fill=soft)
        d.rectangle([x + 3 * S, bot - dh, x + cw - 3 * S, bot - dh + 24 * S], fill=soft)
        d.ellipse([x + cw / 2 - 30 * S, top - 30 * S, x + cw / 2 + 30 * S, top + 30 * S], fill=acc, outline=CARD["paper"], width=5 * S)
        nw = d.textlength(str(i + 1), font=fn)
        d.text((x + cw / 2 - nw / 2, top - 22 * S), str(i + 1), font=fn, fill=ink)
        lines = _wrap(d, _plain(st["title"]), fh, cw - 28 * S, 2)
        ty = top + 36 * S + (0 if len(lines) > 1 else 22 * S)
        for ln in lines:
            d.text((x + (cw - d.textlength(ln, font=fh)) / 2, ty), ln, font=fh, fill="#FFFFFF")
            ty += 40 * S
        icy = (top + hh + bot - dh) / 2
        _icon(d, str(st.get("icon") or ""), x + cw / 2, icy, ink, acc, r=min(78 * S, (bot - dh - top - hh) / 2 - 22 * S))
        lines = _wrap(d, _plain(st.get("desc") or ""), fd, cw - 30 * S, 4)
        ty = bot - dh + (dh - len(lines) * 40 * S) / 2
        for ln in lines:
            d.text((x + (cw - d.textlength(ln, font=fd)) / 2, ty), ln, font=fd, fill=ink)
            ty += 40 * S
        if i < n - 1:                                                         # 다음 칸으로 가는 화살표
            ax = x + cw + 6 * S
            d.line([ax, icy, ax + gap - 16 * S, icy], fill=ink, width=7 * S)
            d.polygon([(ax + gap - 6 * S, icy), (ax + gap - 24 * S, icy - 13 * S), (ax + gap - 24 * S, icy + 13 * S)], fill=ink)
    im.resize((W, h // S), Image.LANCZOS).save(path, "PNG", optimize=True)
    return path
