"""흐름도 카드(v6.14): 제목 + 한 줄 설명 + 번호가 붙은 칸 3~4개(칸 제목 · 그림 · 설명)를 화살표로 잇는다.
그림(아이콘)은 blog_icons 가 선과 면으로 직접 그린다(퍼 온 그림 없음). 생김새는 그 글의 카드 세트(blog_kit)를 따른다."""
from .blog_cards import W, _plain

ICONS = ("building", "calc", "chart", "check", "doc", "calendar", "money", "person", "alert", "search", "phone", "car", "shield", "clock", "home",
         "card", "heart", "medical", "bowl", "gift")


def flow(path, title, sub, steps):
    """steps = [{"title": 칸 제목, "desc": 설명, "icon": ICONS 가운데 하나}] 3~4개. 못 그리면 None."""
    from . import blog_icons as BI, blog_kit as K
    from .blog_cards import _dash
    done = _dash("flow", path, title, sub, steps)             # 앱 화면 수준 카드(v7.66)로 먼저. 못 그리면 아래 예전 세트로
    if done:
        return done
    p = K.Pen()
    steps = [x for x in (steps or []) if isinstance(x, dict) and x.get("title")][:4]
    if not p.ok or len(steps) < 3:
        return None
    st, h = p.st, 880
    p.open(W, h)
    y0 = p.title(_plain(title), _plain(sub) if sub else None)
    n, gap = len(steps), 42
    cw = (W - K.M * 2 - gap * (n - 1)) // n
    top, bot = y0 + 36, h - K.FOOT - 6
    hh, dh = 116, 186                                                         # 칸 머리 높이, 설명 높이
    fh, fd = p.font(31), p.font(26, "regular")
    for i, s in enumerate(steps):
        x = K.M + i * (cw + gap)
        b = [x, top, x + cw, bot]
        K.panel(p, b)
        fg = K.cap(p, b, hh)
        K.foot(p, b, dh)
        K.badge(p, x + cw / 2, top, 27, i + 1, ring=st["sheet"])
        lines = p.wrap(s["title"], fh, cw - 28, 2)
        cy = top + 30 + (hh - 30) / 2 - (len(lines) - 1) * 19
        for ln in lines:
            p.text(x + cw / 2, cy, ln, fh, fg, "mm")
            cy += 38
        icy = (top + hh + bot - dh) / 2
        BI.paste(p, str(s.get("icon") or ""), x + cw / 2, icy, min(92, (bot - dh - top - hh) / 2.5, (cw - 20) / 2.4))
        lines = p.wrap(s.get("desc") or "", fd, cw - 34, 4)
        cy = bot - dh / 2 - (len(lines) - 1) * 18
        for ln in lines:
            p.text(x + cw / 2, cy, ln, fd, st["ink"], "mm")
            cy += 36
        if i < n - 1:                                                         # 다음 칸으로 가는 화살표
            ax = x + cw + 13
            p.line([(ax, icy), (ax + gap - 26, icy)], st["head"], 6)
            p.poly([(ax + gap - 15, icy), (ax + gap - 30, icy - 12), (ax + gap - 30, icy + 12)], fill=st["head"])
    return p.save(path)
