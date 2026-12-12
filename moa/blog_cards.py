"""블로그 글 사이에 넣을 그림(v5.85): ① 앱이 직접 그리는 정보 카드(제목·요약, 체크리스트) ② 무료 사진(Pixabay, 키가 있을 때).
카드의 생김새(세트 10벌)는 blog_kit.py, 여기는 카드마다 무엇을 어디에 놓을지.

- 뉴스·제품 사진을 퍼 오지 않는다(저작권). 카드는 글 내용으로 그리고, 사진은 Pixabay 이용 조건(출처 표기 없이 써도 됨) 안에서만 쓴다.
- Pillow가 없거나 글꼴을 못 찾으면 카드는 건너뛴다(글 올리기는 그대로 된다).
"""
import os
import re

W, H = 1200, 675
PAD = 72
BG, INK, SUB, ACC, LINE = "#0E3B43", "#FFFFFF", "#B9D4D2", "#35D39A", "#1B5560"
FONTS = (("C:/Windows/Fonts/malgunbd.ttf", "C:/Windows/Fonts/malgun.ttf"),
         ("/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf", "/usr/share/fonts/truetype/nanum/NanumGothic.ttf"),
         ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
         ("/System/Library/Fonts/AppleSDGothicNeo.ttc", "/System/Library/Fonts/AppleSDGothicNeo.ttc"))
# 글 갈래 → Pixabay 검색어(영어가 결과가 많다). 제품·사람 이름으로는 찾지 않는다(엉뚱한 상표 사진이 나온다)
PHOTO_Q = {"finance": "money saving coins", "tax": "tax calculator documents", "welfare": "family support hands", "consumer": "shopping cart store",
           "telecom": "smartphone hand", "housing": "apartment building city", "transport": "city traffic road", "travel": "travel airport suitcase",
           "weather": "sky clouds weather", "tech": "gadget technology desk", "policy": "government building documents", "recipe": "korean food cooking", "food": "restaurant table food", "photo": "camera photography", "other": "city life people"}


CARD = {"head": "#0E3B43", "paper": "#F3F7F6", "soft": "#DCEBE8", "acc": "#A9DCCB"}      # use_theme()로 글마다 바뀐다


# 카드 꾸밈 그림(v6.93, 사용자: "글에 고정으로 들어가는 첨부 이미지도 fish.audio에서 퀄리티 좋게 10세트 만들어 블로그·블로그(팀) 모두 쓰게").
# 세트 = 대표 그림의 테마 10가지와 하나씩 짝이다. 그림은 가장자리에만 장식이 있고 가운데가 빈 배경으로, 카드의 네 귀퉁이에 놓는다.
# 카드 본체(제목 꾸밈·칸·번호 딱지·점·체크·표)도 세트마다 다르다(v6.95, blog_kit.SETS). 글자·표·숫자는 직접 그린다(그림 생성기는 한글과 숫자를 틀리게 그린다).
# 그림은 data/cardbg/<테마>.jpg, 없으면 민무늬 종이에 같은 생김새로.
CARD_BG_DIR = None
CARD_SETS = (
    ("navy", "남색과 노란색의 작은 별, 나침반, 종이비행기"),
    ("paper", "먹색 붓 터치와 붉은 매화 가지, 한지 질감(도장이나 글씨는 그리지 않는다)"),      # 낙관 도장은 글자 비슷한 무늬가 생겨 뺐다
    ("forest", "짙은 초록과 연두색의 잎사귀와 고사리 줄기"),
    ("coral", "산호색 꽃잎과 남색 작은 열매 가지"),
    ("ink", "연필, 종이 클립, 형광 연두색 마스킹테이프 같은 문구류"),
    ("sky", "하늘색 구름과 주황색 연, 작은 새"),
    ("plum", "자주색과 분홍색의 원, 세모, 물결선 같은 기하학 도형"),
    ("sand", "올리브 가지와 크라프트 종이 테이프, 마른 풀"),
    ("cobalt", "파란 물결선과 물방울, 작은 조약돌"),
    ("wine", "와인색 리본과 금색 반짝이 별"),
)
CARD_BG_PROMPT = ("블로그 정보 카드의 배경으로 쓸 그림. 화면 가운데의 넓은 영역(전체의 75% 이상)은 무늬가 전혀 없는 아주 밝은 미색 여백으로 완전히 비워 둔다. "
                  "네 귀퉁이에만 {장식} 장식을 보기 좋게 그린다(귀퉁이마다 화면 너비의 6분의 1쯤). 납작한 벡터 일러스트, 차분하고 고급스러운 문구 디자인. 글자, 숫자, 로고, 사람, 동물 없음.")


def card_bg(name):
    f = os.path.join(CARD_BG_DIR, f"{name}.jpg") if CARD_BG_DIR and name else None
    return f if f and os.path.isfile(f) else None


def _dash(name, *a, **k):
    """앱 화면 수준 카드(blog_dash, v7.66)로 먼저 그린다. 못 그리면(글꼴 없음·오류) None → 부르는 쪽이 예전 카드 세트로 그린다."""
    if CARD.get("style", "dash") != "dash":
        return None
    try:
        from . import blog_dash as DS
        return getattr(DS, name)(*a, **k)
    except Exception:
        return None


def use_theme(seed):
    """이 글의 카드 세트를 정한다(대표 그림과 같은 테마). 카드 생김새는 blog_kit.SETS."""
    try:
        from . import blog_dash as DS
        DS.SEED["n"] = int(seed or 0)
    except Exception:
        pass
    try:
        from . import blog_art as A
        CARD.update(A.card_colors(seed))
        CARD["set"] = A.theme(seed)["name"]
        CARD["bg"] = card_bg(CARD["set"])
    except Exception:
        CARD["set"] = CARD["bg"] = None


def _fonts():
    try:
        from PIL import ImageFont
    except Exception:
        return None
    for bold, reg in FONTS:
        if os.path.isfile(bold) and os.path.isfile(reg):
            return lambda size, b=False: ImageFont.truetype(bold if b else reg, size)
    return None


def _wrap(draw, text, font, width, max_lines):
    """낱말 단위로 줄을 나눈다(한 낱말이 줄보다 길면 글자 단위). 넘치면 …"""
    lines, cur = [], ""
    for w in re.sub(r"\s+", " ", text).strip().split(" "):
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= width:
            cur = t
            continue
        if cur:
            lines.append(cur)
        cur = ""
        for ch in w:
            if draw.textlength(cur + ch, font=font) > width:
                lines.append(cur)
                cur = ch
            else:
                cur += ch
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        while lines[-1] and draw.textlength(lines[-1] + "…", font=font) > width:
            lines[-1] = lines[-1][:-1]
        lines[-1] += "…"
    return lines


def _plain(s):
    return re.sub(r"\*\*|__|`", "", str(s or "")).strip()


def cover(path, chip, title, points):
    """대표 카드: 갈래 표시 · 제목 · 요약 세 줄."""
    F = _fonts()
    if not F:
        return None
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 14, H], fill=ACC)
    y = PAD
    if chip:
        f = F(30, True)
        w = d.textlength(chip, font=f)
        d.rounded_rectangle([PAD, y, PAD + w + 36, y + 52], radius=26, fill=ACC)
        d.text((PAD + 18, y + 7), chip, font=f, fill=BG)
        y += 84
    ft = F(62, True)
    for ln in _wrap(d, _plain(title), ft, W - PAD * 2, 3):
        d.text((PAD, y), ln, font=ft, fill=INK)
        y += 82
    y += 14
    d.line([PAD, y, W - PAD, y], fill=LINE, width=3)
    y += 30
    fp = F(34)
    for p in [x for x in points if x][:3]:
        if y > H - PAD - 40:
            break
        d.ellipse([PAD, y + 12, PAD + 18, y + 30], fill=ACC)
        for ln in _wrap(d, _plain(p), fp, W - PAD * 2 - 40, 2):
            d.text((PAD + 40, y), ln, font=fp, fill=SUB)
            y += 48
        y += 10
    im.save(path, "PNG", optimize=True)
    return path


def _pen():
    """카드 세트 붓(blog_kit). 글꼴이 없으면 (None, K)."""
    from . import blog_kit as K
    p = K.Pen()
    return (p if p.ok else None), K


def _fit(K, hs, gap=0, minh=540, extra=0):
    """줄 높이들로 카드 높이를 정한다. 판이 남으면 줄을 조금씩 늘리고 가운데에 둔다. (카드 높이, 줄 높이들, 첫 줄 y)"""
    need = sum(hs) + gap * (len(hs) - 1)
    h = max(minh, K.TH + K.IN * 2 + need + K.FOOT + extra)
    free = h - K.TH - K.IN * 2 - K.FOOT - extra - need
    add = min(24, free / len(hs))
    return int(h), [x + add for x in hs], K.TH + K.IN + (free - add * len(hs)) / 2


def _lines(p, x, y, rh, lines, f, lh, fill, mid=False):
    """한 칸(위 y, 높이 rh) 안에 여러 줄을 세로 가운데로."""
    cy = y + rh / 2 - (len(lines) - 1) * lh / 2
    for ln in lines:
        p.text(x, cy, ln, f, fill, "mm" if mid else "lm")
        cy += lh


def _mix(a, b, t):
    a, b = a.lstrip("#"), b.lstrip("#")
    return "#" + "".join(f"{round(int(a[i:i + 2], 16) * (1 - t) + int(b[i:i + 2], 16) * t):02X}" for i in (0, 2, 4))


def _rich(p, x, y, rh, lines, f, fb, lh, fill, hot):
    """한 칸 안에 여러 줄을 세로 가운데로 쓰되, 숫자가 든 낱말은 굵게·강조색으로(v7.64)."""
    cy = y + rh / 2 - (len(lines) - 1) * lh / 2
    sp = p.tw(" ", f)
    for ln in lines:
        cx = x
        for wd in ln.split(" "):
            num = bool(re.search(r"\d", wd))
            p.text(cx, cy, wd, fb if num else f, hot if num else fill, "lm")
            cx += p.tw(wd, fb if num else f) + sp
        cy += lh


def checklist(path, title, items):
    """체크리스트 카드(v7.64 다시 디자인: 글자를 키우고, 줄마다 옅은 알약 바탕 + 큰 체크. 선으로 가르는 세트는 줄만)."""
    done = _dash("checklist", path, title, items)
    if done:
        return done
    p, K = _pen()
    items = [x for x in (items or []) if _plain(x)][:7]
    if not p or not items:
        return None
    st = p.st
    f = p.font(36)
    flat = st["cap"] == "line"
    x0, x1 = K.M + K.IN + 4, W - K.M - K.IN - 4
    rows = [p.wrap(it, f, x1 - x0 - 110, 2) for it in items]
    gap = 0 if flat else 12
    h, hs, y = _fit(K, [len(r) * 48 + 36 for r in rows], gap)
    p.open(W, h)
    top = p.title(_plain(title)[:28])
    K.panel(p, [K.M, top, W - K.M, h - K.FOOT])
    for i, (r, rh) in enumerate(zip(rows, hs)):
        if flat:
            if i:
                K.rule(p, x0, y, x1)
        else:
            p.box([x0, y, x1, y + rh], fill=st["soft"] if i % 2 == 0 else _mix(st["soft"], st["sheet"], 0.55), r=min(22, rh / 2))
        K.check(p, x0 + (0 if flat else 22), y + rh / 2 - 21, 42)
        _lines(p, x0 + (64 if flat else 86), y, rh, r, f, 48, st["head"])
        y += rh + gap
    return p.save(path)


def table(path, title, rows):
    """한눈에 보기 카드: 항목 · 내용 표(원본 글의 핵심 표에서)."""
    done = _dash("table", path, title, rows)
    if done:
        return done
    p, K = _pen()
    rows = [(str(r[0]), str(r[1])) for r in (rows or []) if isinstance(r, (list, tuple)) and len(r) >= 2 and r[0] and r[1]][:7]
    if not p or len(rows) < 2:
        return None
    fk, fv = p.font(34), p.font(34, "regular")              # v7.64: 글자를 키우고 값의 숫자는 굵게·강조색으로
    x0 = K.M + K.IN
    iw = W - x0 * 2
    kw = min(340, max(190, int(max(p.tw(_plain(k), fk) for k, _ in rows)) + 60))
    cells = [(p.wrap(k, fk, kw - 52, 2), p.wrap(v, fk, iw - kw - 52, 3)) for k, v in rows]
    T = p.st["table"]
    h, hs, y = _fit(K, [max(len(a), len(b)) * 46 + 38 for a, b in cells], T.get("gap", 0))
    p.open(W, h)
    top = p.title(_plain(title)[:26])
    K.panel(p, [K.M, top, W - K.M, h - K.FOOT])
    for (ka, va), ry, rh in zip(cells, K.grid(p, x0, y, [kw, iw - kw], hs), hs):
        _lines(p, x0 + 26, ry, rh, ka, fk, 46, T["kfg"])
        _rich(p, x0 + kw + 26, ry, rh, va, fv, fk, 46, p.st["ink"], p.st["hot"])
    return p.save(path)


STAT = re.compile(r"^(.{2,}?)[\s:·]+((?:약\s*)?[0-9][0-9,.]*\s*(?:%p|%|만\s?원|억\s?원|천\s?원|원|명|건|배|일|개월|주|년|시간|분|회|편|곳|개|위|점|세|살|km|kg|g)?(?:\s?[~+-]|\s?이상|\s?이하|\s?미만|\s?초과|\s?안팎|\s?내외)?)$")


def _stat(text):
    """'놓친 투자 기회 22.5%' → ('놓친 투자 기회', '22.5%'). 끝이 숫자 값이 아니면 (글 전체, '')."""
    t = _plain(text)
    m = STAT.match(t)
    return (m.group(1).strip(), m.group(2).strip()) if m and len(m.group(2)) <= 12 else (t, "")


def key3(path, title, items):
    """핵심 3가지 카드(v7.64 다시 디자인): 칸마다 짙은 머리(번호·제목) + 줄마다 '항목 … 값'. 끝이 숫자인 줄은 값을 오른쪽에 크게 강조한다.
    items = [{"title":..,"points":[..]}]"""
    done = _dash("key3", path, title, items)
    if done:
        return done
    p, K = _pen()
    items = [x for x in (items or []) if isinstance(x, dict) and x.get("title")][:3]
    if not p or len(items) < 2:
        return None
    st = p.st
    n, gap = len(items), 24
    cw = (W - K.M * 2 - gap * (n - 1)) // n
    fh, fp, fv = p.font(36), p.font(28, "regular"), p.font(38)
    pad = 26
    cells = []
    for it in items:
        tf = next((f for f in (fh, p.font(33), p.font(30)) if p.tw(_plain(it["title"]), f) <= cw - pad * 2 - 62), None)      # 한 줄에 들어가는 가장 큰 글자(한 글자만 다음 줄로 넘어가지 않게)
        tl = [_plain(it["title"])] if tf else p.wrap(it["title"], p.font(32), cw - pad * 2 - 62, 2)
        tf = tf or p.font(32)
        pts = []
        for x in (it.get("points") or [])[:3]:
            if not _plain(x):
                continue
            lab, val = _stat(x)
            if val and p.tw(val, fv) <= cw * 0.52:
                pts.append((p.wrap(lab, fp, cw - pad * 2 - p.tw(val, fv) - 18, 2), val))
            else:
                pts.append((p.wrap(_plain(x), fp, cw - pad * 2 - 30, 3), ""))
        cells.append((tl, pts, tf))
    HC = max(96 + (len(tl) - 1) * 44 for tl, _, _ in cells)             # 머리 높이
    row = lambda pt: max(74, len(pt[0]) * 38 + 30)                       # noqa: E731
    ph = max(300, HC + 14 + max(sum(row(pt) for pt in pts) for _, pts, _ in cells) + 18)
    h = K.TH + ph + K.FOOT + 8
    p.open(W, h)
    top = p.title(_plain(title)[:20])
    for i, (tl, pts, tf) in enumerate(cells):
        x = K.M + i * (cw + gap)
        b = [x, top, x + cw, top + ph]
        K.panel(p, b)
        fg = K.cap(p, b, HC)
        K.badge(p, x + pad + 26, top + HC / 2, 25, i + 1, ring=st["sheet"] if st["cap"] == "fill" else None)
        ty = top + HC / 2 - (len(tl) - 1) * 22
        for ln in tl:
            p.text(x + pad + 66, ty, ln, tf, fg, "lm")
            ty += 44
        y = top + HC + 14
        for j, (lab, val) in enumerate(pts):
            rh = row((lab, val))
            if j:
                K.rule(p, x + pad, y, x + cw - pad)
            cy = y + rh / 2
            if val:
                for k, ln in enumerate(lab):
                    p.text(x + pad, cy + (k - (len(lab) - 1) / 2) * 38, ln, fp, st["ink"], "lm")
                p.text(x + cw - pad, cy, val, fv, st["hot"], "rm")
            else:
                K.bullet(p, x + pad + 9, cy - (len(lab) - 1) * 19, 7.5)
                for k, ln in enumerate(lab):
                    p.text(x + pad + 30, cy + (k - (len(lab) - 1) / 2) * 38, ln, fp, st["ink"], "lm")
            y += rh
    return p.save(path)


def onepage(path, title, items, total=None):
    """한 장 정리 카드(v6.41): 글 전체를 한 장으로. items = [{"name","big","lines":[..2줄]}] 3~6개, total = {"label","value","note"} 또는 None.
    두 칸 격자에 번호·이름·큰 숫자·짧은 줄 두 개, 맨 아래에 합계 띠."""
    done = _dash("onepage", path, title, items, total)
    if done:
        return done
    p, K = _pen()
    items = [x for x in (items or []) if isinstance(x, dict) and x.get("name") and x.get("big")][:6]
    if not p or len(items) < 3:
        return None
    st = p.st
    tot = total if isinstance(total, dict) and total.get("value") else None
    rows, gap, ch, hc = (len(items) + 1) // 2, 24, 244, 66
    h = K.TH + rows * ch + (rows - 1) * gap + (228 if tot else 0) + K.FOOT + 8
    p.open(W, h)
    top = p.title(_plain(title)[:22])
    cw = (W - K.M * 2 - gap) // 2
    fname, fl = p.font(32), p.font(26, "regular")
    for i, it in enumerate(items):
        last_alone = i == len(items) - 1 and len(items) % 2 == 1          # 홀수면 마지막 칸은 한 줄을 다 쓴다
        x, y = K.M + (i % 2) * (cw + gap), top + (i // 2) * (ch + gap)
        w = W - K.M * 2 if last_alone else cw
        b = [x, y, x + w, y + ch]
        K.panel(p, b)
        fg = K.cap(p, b, hc)
        K.badge(p, x + 46, y + hc / 2, 21, i + 1, ring="#FFFFFF" if st["cap"] == "fill" else None)
        p.text(x + 84, y + hc / 2, p.one(it["name"], fname, w - 112), fname, fg, "lm")
        big = _plain(it["big"])
        fb = next((f for f in (p.font(46), p.font(40), p.font(35), p.font(30)) if p.tw(big, f) <= w - 60), None)      # 한 줄에 들어가는 가장 큰 글자로
        p.text(x + 30, y + hc + 46, big if fb else p.one(big, p.font(30), w - 60), fb or p.font(30), st["hot"], "lm")
        yy = y + hc + 100
        for ln in [str(v) for v in (it.get("lines") or [])][:2]:
            p.text(x + 30, yy, p.one(ln, fl, w - 60), fl, st["ink"], "lm")
            yy += 37
    if tot:
        y = top + rows * ch + (rows - 1) * gap + 32
        K.panel(p, [K.M, y, W - K.M, y + 190], fill=st["soft"])
        p.text(K.M + 38, y + 40, _plain(tot.get("label") or "합계")[:20], p.font(29), st["ink"], "lm")
        fv = p.font(58)
        p.text(K.M + 38, y + 100, p.one(tot["value"], fv, W - K.M * 2 - 76), fv, st["hot"], "lm")
        if tot.get("note"):
            fz = p.font(24, "regular")
            p.text(K.M + 38, y + 158, p.one(tot["note"], fz, W - K.M * 2 - 76), fz, st["ink"], "lm")
    return p.save(path)


def bars(path, title, labels, values, unit=""):
    """내 기록 그래프 카드(v6.37): 달마다 막대. 값은 가계부를 달마다 합친 것이고, 막대 위에 값을 적는다."""
    done = _dash("bars", path, title, labels, values, unit)
    if done:
        return done
    p, K = _pen()
    pairs = [(str(a), max(0, float(b or 0))) for a, b in zip(labels or [], values or [])][:12]
    if not p or len(pairs) < 2 or not any(v for _, v in pairs):
        return None
    st = p.st
    p.open(W, H)
    y0 = p.title(_plain(title)[:28])
    K.panel(p, [K.M, y0, W - K.M, H - K.FOOT])
    x0, x1 = K.M + K.IN + 14, W - K.M - K.IN - 14
    top, base = y0 + 74, H - K.FOOT - 70
    n, gap = len(pairs), 16
    bw = (x1 - x0 - gap * (n - 1)) / n
    mx = max(v for _, v in pairs)
    fv, fl = p.font(22 if n > 8 else 27), p.font(24, "regular")
    rad = min(st["panel"].get("r", 0), 12, bw / 3)

    def val(v):
        if unit == "원":
            return (f"{v / 10000:.2f}".rstrip("0").rstrip(".") + "만") if v >= 10000 else f"{int(v):,}"
        return f"{int(v)}{unit}"
    for i, (lab, v) in enumerate(pairs):
        x = x0 + i * (bw + gap)
        bh = 0 if not mx else (base - top) * v / mx
        if v:
            p.box([x, base - max(bh, 6), x + bw, base], fill=st["bar"][1 if v == mx else 0], r=rad)
            if rad:
                p.box([x, base - min(bh, rad), x + bw, base], fill=st["bar"][1 if v == mx else 0])      # 바닥 쪽은 반듯하게
            p.text(x + bw / 2, base - bh - 22, val(v), fv, st["hot"] if v == mx else st["ink"], "mm")
        p.text(x + bw / 2, base + 30, lab, fl, st["ink"], "mm")
    p.line([(x0 - 10, base), (x1 + 10, base)], st["head"], 3)
    return p.save(path)


def _lum(c):
    c = c.lstrip("#")
    r, g, b = (int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _on(st, bg):
    """짙은 바탕(bg) 위에 얹을 강조색: 세트 강조색이 잘 안 보이면 옅은 색으로."""
    return st["acc"] if abs(_lum(st["acc"]) - _lum(bg)) >= 0.28 else st["soft"]


def _num(v):
    return f"{v:.1f}".rstrip("0").rstrip(".") if v != int(v) else str(int(v))


def hbars(path, title, rows, unit="%", source=""):
    """조사 숫자 그래프 카드(v7.57 '요즘 이야기', v7.64 다시 디자인: 사용자 "글 안 첨부 그림이 너무 기본 디자인이야, 세련되게").
    위쪽 짙은 띠에 가장 큰 값을 크게(숫자가 주인공), 아래에 항목마다 옅은 길 위의 막대와 오른쪽에 줄 맞춘 값. 값은 글의 근거 자료에 있는 숫자다."""
    done = _dash("hbars", path, title, rows, unit, source)
    if done:
        return done
    p, K = _pen()
    pairs = []
    for r in rows or []:
        try:
            pairs.append((_plain(r[0])[:22], max(0.0, float(r[1]))))
        except (TypeError, ValueError, IndexError):
            continue
    pairs = pairs[:6]
    if not p or len(pairs) < 2 or not any(v for _, v in pairs):
        return None
    st = p.st
    mx = max(v for _, v in pairs)
    top_lab = next(lab for lab, v in pairs if v == mx)
    unit = _plain(unit)[:4]
    fl, fv, fs, fbig, fu, fk = p.font(36), p.font(44), p.font(24, "regular"), p.font(118, "display"), p.font(54, "display"), p.font(46)
    HERO, row_h, src = 216, 112, _plain(source)[:44]
    y0 = K.TH
    h = y0 + HERO + 26 + len(pairs) * row_h + (74 if src else 22) + K.FOOT
    p.open(W, h)
    p.title(_plain(title)[:24])
    box = [K.M, y0, W - K.M, h - K.FOOT]
    K.panel(p, box)
    P = st["panel"]
    lw = P.get("lw", 0) if P.get("line") else 0
    hero = [box[0] + lw, box[1] + lw, box[2] - lw, box[1] + HERO]
    p.clip([box[0] + lw, box[1] + lw, box[2] - lw, box[3] - lw], max(0, P.get("r", 0) - lw), lambda: p.box(hero, fill=st["head"]), bool(P.get("leaf")))
    hi = _on(st, st["head"])
    fg = st.get("capfg", "#FFFFFF") if st["cap"] == "fill" and st.get("capfg", "").lower() != hi.lower() else "#FFFFFF"
    x0, x1 = box[0] + K.IN + 14, box[2] - K.IN - 14
    big = _num(mx)
    bw = p.tw(big, fbig)
    cy = y0 + HERO / 2 + 4
    p.text(x0, cy, big, fbig, hi, "lm")
    p.text(x0 + bw + 8, cy + 26, unit, fu, hi, "lm")
    lx = x0 + bw + 8 + p.tw(unit, fu) + 44
    p.line([(lx - 22, cy - 50), (lx - 22, cy + 50)], hi, 3)
    tl = p.wrap(top_lab, fk, x1 - lx, 2)
    for i, ln in enumerate(tl):
        p.text(lx, cy + (i - (len(tl) - 1) / 2) * 52, ln, fk, fg, "lm")
    lab_w = 330
    bx0, bx1 = x0 + lab_w, x1 - 170
    y = y0 + HERO + 26
    for i, (lab, v) in enumerate(pairs):
        hot = v == mx
        cyr = y + row_h / 2
        if i:
            K.rule(p, x0, y, x1)
        lines = p.wrap(lab, fl, lab_w - 24, 2)
        for j, ln in enumerate(lines):
            p.text(x0, cyr + (j - (len(lines) - 1) / 2) * 42, ln, fl, st["head"] if hot else st["ink"], "lm")
        p.box([bx0, cyr - 15, bx1, cyr + 15], fill=st["soft"], r=15)                       # 옅은 길
        bw2 = max(30, (bx1 - bx0) * (v / mx if mx else 0))
        p.box([bx0, cyr - 15, bx0 + bw2, cyr + 15], fill=st["bar"][1] if hot else st["bar"][0], r=15)
        p.text(x1, cyr, _num(v) + unit, fv, st["hot"] if hot else st["ink"], "rm")
        y += row_h
    if src:
        K.rule(p, x0, y + 4, x1)
        tag = "자료"
        ft = p.font(22)
        tw_ = p.tw(tag, ft)
        p.box([x0, y + 22, x0 + tw_ + 28, y + 60], fill=st["soft"], r=19)
        p.text(x0 + 14 + tw_ / 2, y + 41, tag, ft, st["head"], "mm")
        p.text(x0 + tw_ + 42, y + 41, src, fs, st["ink"], "lm")
    return p.save(path)


def oneline(path, text):
    """핵심 한 줄 정리 카드(v7.64 다시 디자인): 짙은 판 위에 큰 따옴표와 큰 글. 숫자가 든 낱말은 강조색으로 — 글 안의 다른 흰 카드들 사이에서 맺음말로 눈에 띄게."""
    done = _dash("oneline", path, text)
    if done:
        return done
    p, K = _pen()
    text = _plain(text)
    if not p or len(text) < 6:
        return None
    st = p.st
    fb = p.font(56)
    x0, x1 = K.M + K.IN + 64, W - K.M - K.IN - 64
    lines = p.wrap(text, fb, x1 - x0, 4)
    LH = 82
    h = max(520, K.TH + 150 + len(lines) * LH + 96 + K.FOOT)
    p.open(W, h)
    top = p.title("핵심 한 줄 정리")
    box = [K.M, top, W - K.M, h - K.FOOT]
    K.panel(p, box, fill=st["head"])
    hi = _on(st, st["head"])
    fg = st.get("capfg", "#FFFFFF") if st["cap"] == "fill" and st.get("capfg", "").lower() != hi.lower() else "#FFFFFF"      # 바탕 글은 강조색과 달라야 숫자가 산다
    qx, qy = x0, top + 62                                # 따옴표: 둥근 점 + 꼬리 둘
    for k in (0, 1):
        cx = qx + 20 + k * 56
        p.oval([cx - 20, qy - 2, cx + 20, qy + 38], fill=hi)
        p.poly([(cx - 20, qy + 18), (cx - 20, qy + 4), (cx + 12, qy - 26), (cx + 22, qy - 18), (cx - 2, qy + 8)], fill=hi)
    y = top + 150 + (h - K.FOOT - top - 150 - 96 - len(lines) * LH) / 2 + LH / 2
    sp = p.tw(" ", fb)
    for ln in lines:
        x = x0
        for wd in ln.split(" "):
            p.text(x, y, wd, fb, hi if re.search(r"\d", wd) else fg, "lm")
            x += p.tw(wd, fb) + sp
        y += LH
    p.box([x0, h - K.FOOT - 62, x0 + 96, h - K.FOOT - 54], fill=hi, r=4)
    return p.save(path)


def compare(path, title, head, rows):
    """비교 표 카드(3~4칸): head = ["구분","A","B"(,"C")], rows = [[..,..,..]]"""
    done = _dash("compare", path, title, head, rows)
    if done:
        return done
    p, K = _pen()
    head = [str(x) for x in (head or [])][:4]
    k = len(head)
    rows = [[str(c) for c in r[:k]] for r in (rows or []) if isinstance(r, (list, tuple)) and len(r) >= k][:7]
    if not p or k < 3 or len(rows) < 2:
        return None
    fk, fv = (p.font(31), p.font(31, "regular")) if k == 3 else (p.font(27), p.font(27, "regular"))      # v7.64: 글자를 키움, '확인 필요'는 옅게
    x0 = K.M + K.IN
    iw = W - x0 * 2
    first = 290 if k == 3 else 196
    rest = (iw - first) // (k - 1)
    cw = [first] + [rest] * (k - 2) + [iw - first - rest * (k - 2)]
    cells = [[p.wrap(c, fk if (j == 0 or ri == 0) else fv, cw[j] - 36, 3) for j, c in enumerate(r)] for ri, r in enumerate([head] + rows)]
    T = p.st["table"]
    LH = 42 if k == 3 else 38
    h, hs, y = _fit(K, [max(len(c) for c in r) * LH + 36 for r in cells], T.get("gap", 0))
    dim = _mix(p.st["ink"], p.st["sheet"], 0.48)
    p.open(W, h)
    top = p.title(_plain(title)[:26])
    K.panel(p, [K.M, top, W - K.M, h - K.FOOT])
    for ri, (r, ry, rh) in enumerate(zip(cells, K.grid(p, x0, y, cw, hs, head=True), hs)):
        x = x0
        for j, c in enumerate(r):
            unk = ri and j and "".join(c).replace(" ", "") in ("확인필요", "-", "정보없음")
            _lines(p, x + 18, ry, rh, c, fk if (j == 0 or ri == 0) else fv, LH, T["hfg"] if ri == 0 else (T["kfg"] if j == 0 else dim if unk else p.st["ink"]))
            x += cw[j]
    return p.save(path)


# 글 갈래별 색(대표 그림이 글마다 달라 보이게): (바탕, 띠, 띠 글자)
PALETTES = {"tax": ("#0A1230", "#FFE600", "#0A1230"), "welfare": ("#0A1230", "#FFE600", "#0A1230"), "policy": ("#14213D", "#FCA311", "#14213D"),
            "finance": ("#0B3D2E", "#7CF2C4", "#06281E"), "telecom": ("#102A43", "#6CD4FF", "#0B1F33"), "housing": ("#3B1F2B", "#FFB4A2", "#2A141D"),
            "tech": ("#2A1245", "#FFB020", "#1C0B30"), "consumer": ("#4A1D1D", "#FFD166", "#331212"), "transport": ("#1E2329", "#6CD4FF", "#12161A"),
            "weather": ("#0F2F4A", "#9BE7FF", "#0A2033"), "travel": ("#123C3A", "#FFD27D", "#0B2625"), "food": ("#3A1A12", "#FFC857", "#2A120C"), "other": ("#1E2329", "#C6F432", "#12161A")}


def cover_art(path, art, lines, category="other", variant=0):
    """그림(삽화·사진) 위에 큰 제목을 얹은 대표 그림(정사각형). 갈래마다 색이, 글마다 짜임(variant 0~2)이 다르다.
    0 = 위쪽 그림 + 아래 제목, 1 = 그림을 꽉 채우고 아래에 제목, 2 = 왼쪽 색 판에 제목 + 오른쪽 그림."""
    F = _fonts()
    lines = [_plain(x)[:14] for x in (lines or []) if _plain(x)][:2]
    if not F or not lines or not os.path.isfile(art):
        return None
    from PIL import Image, ImageDraw
    bg, band, ink = PALETTES.get(category or "other", PALETTES["other"])
    S = 1200
    im = Image.new("RGB", (S, S), bg)
    src = Image.open(art).convert("RGB")

    def fill(w, h):
        k = max(w / src.width, h / src.height)
        t = src.resize((int(src.width * k) + 1, int(src.height * k) + 1))
        x0, y0 = (t.width - w) // 2, (t.height - h) // 2
        return t.crop((x0, y0, x0 + w, y0 + h))
    d = ImageDraw.Draw(im)

    def fit(text, size, width):
        f = F(size, True)
        while size > 56 and d.textlength(text, font=f) > width:
            size -= 6
            f = F(size, True)
        return f

    def title(x, y, width, center, s1=128, s2=118):
        f1 = fit(lines[0], s1, width)
        w1 = d.textlength(lines[0], font=f1)
        d.text((x + (width - w1) / 2 if center else x, y), lines[0], font=f1, fill="#FFFFFF")
        if len(lines) > 1:
            y += f1.size + 70
            f2 = fit(lines[1], s2, width - 80)
            w2 = d.textlength(lines[1], font=f2)
            bx = x + (width - w2) / 2 if center else x + 40
            d.rectangle([bx - 40, y - 14, bx + w2 + 40, y + f2.size + 40], fill=band)
            d.text((bx, y), lines[1], font=f2, fill=ink)
    v = int(variant) % 3
    if v == 0:
        im.paste(fill(S - 120, 640), (60, 60))
        title(80, 724, S - 160, True)
    elif v == 1:
        im.paste(fill(S, S), (0, 0))
        shade = Image.new("RGB", (S, S), bg)
        mask = Image.new("L", (S, S), 0)
        md = ImageDraw.Draw(mask)
        for yy in range(S):
            md.line([0, yy, S, yy], fill=int(max(0, min(235, (yy - 380) * 0.42))))
        im.paste(shade, (0, 0), mask)
        d = ImageDraw.Draw(im)
        title(70, 760, S - 140, False, 120, 108)
    else:
        pw = 680
        im.paste(fill(S - pw, S), (pw, 0))
        d.rectangle([pw - 14, 0, pw, S], fill=band)
        title(56, 420, pw - 120, False, 110, 96)
    im.save(path, "JPEG", quality=90)
    return path


def save_art(data, path, max_side=1600):
    """받은 그림 파일을 확인해 JPG로 저장한다(그림이 아니면 ValueError)."""
    import io
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception:
        raise ValueError("그림 파일이 아니에요")
    if im.width < 400 or im.height < 300:
        raise ValueError("그림이 너무 작아요")
    im = im.convert("RGB")
    k = max_side / max(im.size)
    if k < 1:
        im = im.resize((int(im.width * k), int(im.height * k)))
    im.save(path, "JPEG", quality=90)
    return path


# 제목·키워드에 이런 말이 있으면 그 물건·장면 사진을 먼저 찾는다(상표 이름으로는 찾지 않고, 무슨 종류인지로만)
TOPIC_Q = (("최저임금|월급|급여|임금|연봉|시급", "paycheck salary wallet"), ("연금|노후|퇴직", "retirement savings elderly couple"),
           ("보험료|실손|자동차보험", "insurance contract signing"), ("사기|피싱|해킹|유출|보이스", "cyber security lock laptop"),
           ("우박|차량 피해|침수", "car windshield rain"), ("청약|분양|입주", "new apartment construction"),
           ("게임|플레이스테이션|닌텐도|PS5|엑스박스|콘솔", "game controller gaming"), ("휴대폰|스마트폰|갤럭시|아이폰|요금제", "smartphone hand"),
           ("노트북|컴퓨터|태블릿|PC", "laptop computer desk"), ("전기요금|가스요금|난방|전기세", "light bulb electricity bill"),
           ("연말정산|세금|환급|종합소득|부가세", "tax calculator documents"), ("카드|대출|금리|예금|적금|이자", "bank credit card coins"),
           ("지원금|수당|바우처|복지|장려금", "piggy bank family savings"), ("아파트|전세|월세|청약|임대", "apartment building keys"),
           ("기차|KTX|버스|지하철|교통카드|택시", "train station subway"), ("항공|비행기|여권|여행|숙박", "airplane travel suitcase"),
           ("자동차|전기차|주유|기름값|하이패스", "car road driving"), ("택배|배달|배송", "delivery box parcel"),
           ("병원|건강보험|실손|검진|약", "health insurance stethoscope"), ("한파|폭설|눈|태풍|장마|폭염|미세먼지", "weather storm sky"),
           ("쇼핑|할인|세일|쿠폰|가격", "shopping bags sale"))


def photo_queries(category, text):
    """사진 두 장의 검색어: 첫 장은 제목에 맞는 장면(있으면), 둘째 장은 글 갈래."""
    cat = PHOTO_Q.get(category or "other", PHOTO_Q["other"])
    hit = next((q for pat, q in TOPIC_Q if re.search(pat, text or "", re.I)), None)
    return [hit, cat] if hit and hit != cat else [cat, PHOTO_Q["other"] if cat != PHOTO_Q["other"] else "notebook desk coffee"]


def photos(http, key, category, out_dir, prefix, n=2, seed=0, text="", queries=None):
    """Pixabay에서 가로 사진 n장을 받아 저장한다(검색어마다 한 장). 받아 둔 것이 있으면 다시 받지 않는다. 키가 없거나 실패하면 []."""
    import hashlib
    out = []
    qs = [re.sub(r"[^A-Za-z0-9 ]+", " ", str(q)).strip()[:60] for q in (queries or [])]      # 글마다 뽑은 검색어(영어)가 있으면 그것부터
    qs = [q for q in qs if len(q) >= 3] + photo_queries(category, text)
    qs = list(dict.fromkeys(qs))
    for i, q in enumerate(qs):
        if len(out) >= max(0, n):
            break
        f = os.path.join(out_dir, f"{prefix}-photo{i + 1}-{hashlib.md5(q.encode()).hexdigest()[:6]}.jpg")
        if os.path.isfile(f):
            out.append(f)
            continue
        if not key:
            continue
        try:
            r = http("GET", "https://pixabay.com/api/", params={"key": key, "q": q, "image_type": "photo", "orientation": "horizontal",
                                                               "safesearch": "true", "per_page": 30, "min_width": 1000}, timeout=15)
            hits = (r.json() or {}).get("hits", [])
            if not hits:
                continue
            h = hits[(seed * 7 + i * 5) % len(hits)]       # 글마다 다른 사진이 나오게 글 번호로 고른다
            b = http("GET", h.get("largeImageURL") or h.get("webformatURL"), timeout=20).content
            if len(b) < 5000:
                continue
            with open(f, "wb") as fh:
                fh.write(b)
            out.append(f)
        except Exception:
            continue
    return out


# ---------- 블로그 캐릭터(v6.55): ㄱ자 자를 든 수달 '기준이'. 대표 그림 오른쪽 위에 둥근 딱지로 찍고, 글 첫머리에 움짤을 넣는다 ----------
MASCOT_DIR = os.path.join(os.path.dirname(__file__), "assets", "mascot")


MASCOT_OF = {"tax": "tax", "welfare": "welfare", "policy": "policy", "finance": "finance", "housing": "housing", "tech": "tech", "telecom": "tech",
             "consumer": "consumer", "food": "food", "recipe": "food"}          # 글 갈래 → 손에 든 것(v6.59). 그 밖은 돋보기(other)


MASCOT_PLAIN = {"transport", "weather", "travel", "photo", "other", "diary", "gear", "memo", "compare", "usage"}      # 따로 만들지 않고 돋보기를 쓰는 갈래
MASCOT_EXTRA = None                              # 나중에 받은 캐릭터를 두는 폴더(data/mascot). Blog 가 정해 준다(v6.60)
MASCOT_PROMPT = ("참조 이미지의 수달 캐릭터와 똑같은 얼굴, 몸, 그림체, 자주색 목도리, 목도리 매듭의 기역(ㄱ) 모양 금색 핀을 그대로 유지한다. 캐릭터 한 마리만 화면 가운데에 정면으로 서 있다. "
                 "바뀌는 점 한 가지: 손에 든 물건을 바꾼다. {물건} 굵은 외곽선의 단순한 납작 일러스트, 배경은 아무것도 없는 밝은 크림색, 발아래 옅은 그림자. 글자, 숫자, 로고, 말풍선 없음.")
MASCOT_MOTION = ("수달 캐릭터가 제자리에 서서 손에 든 물건을 가볍게 두 번 들어 올려 보이고, 눈을 한 번 깜빡이며 고개를 살짝 끄덕인다. 마지막에는 처음 자세로 돌아온다. 손에 든 물건은 바뀌지 않는다. "
                 "카메라는 고정, 확대나 이동 없음. 배경은 변하지 않는 밝은 크림색. 그림체와 외곽선, 색을 그대로 유지. 글자 없음, 소리 없음.")


# 맛집 글은 업종에 따라 캐릭터를 나눈다(v6.90, 사용자: "맛집용 수달을 하나로 하지 말고 5종 정도 종류별로", 같은 날 "5종 추가로 더" → 10종). 위에서부터 먼저 맞는 것. 그림이 아직 없으면 숟가락·포크(food)
FOOD_KINDS = (
    ("food_sea", "맛집 · 해산물·회", "한 손에 초밥 두 점이 놓인 작은 나무 접시를 들어 보이고 있다.",
     r"횟집|물회|초밥|스시|오마카세|해물|해산물|조개|굴|생선|장어|매운탕|대게|킹크랩|새우|낙지|쭈꾸미|주꾸미|아구|아귀|복어|참치|연어|꼬막|전복"),
    ("food_china", "맛집 · 중식·만두", "한 손에 만두가 담긴 작은 대나무 찜통을 받쳐 들어 보이고 있다.",
     r"중식|중국집|짜장|짬뽕|탕수육|마라|훠궈|딤섬|만두|양장피|깐풍"),
    ("food_pizza", "맛집 · 피자·버거·양식", "한 손에 치즈가 늘어지는 피자 한 조각을 들어 보이고 있다.",
     r"피자|버거|파스타|양식|샌드위치|타코|리조또|리소토"),
    ("food_chicken", "맛집 · 치킨·분식", "한 손에 바삭하게 튀긴 닭다리 하나를 들어 보이고 있다.",
     r"치킨|통닭|닭강정|닭꼬치|떡볶이|분식|김밥|튀김|순대|핫도그|돈가스|돈까스"),
    ("food_pub", "맛집 · 술집·안주", "한 손에 꼬치구이 두 개를 들어 보이고 있다.",
     r"술집|호프|이자카야|포차|주점|안주|맥주|와인|막걸리|하이볼|전집"),
    ("food_dessert", "맛집 · 빵·디저트", "한 손에 딸기가 올라간 조각 케이크 접시를 들어 보이고 있다.",
     r"디저트|베이커리|빵집|케이크|도넛|마카롱|와플|빙수|아이스크림|젤라또"),
    ("food_cafe", "맛집 · 카페", "한 손에 김이 나는 커피잔을 받침 접시와 함께 들어 보이고 있다.",
     r"카페|커피|브런치|찻집"),
    ("food_korean", "맛집 · 한식·백반", "한 손에 나물이 색색으로 올라간 비빔밥 그릇을 받쳐 들어 보이고 있다.",
     r"백반|한정식|비빔밥|쌈밥|보리밥|솥밥|기사식당|가정식|한식"),
    ("food_noodle", "맛집 · 면·국물", "한 손에 김이 모락모락 나는 국수 그릇을 받쳐 들고, 그릇에는 젓가락이 걸쳐져 있다.",
     r"국수|칼국수|냉면|라멘|라면|우동|쌀국수|수제비|국밥|해장국|찌개|전골|탕(?!수육)"),
    ("food_meat", "맛집 · 고기구이", "한 손에 든 집게로 잘 구운 고기 한 점을 집어 들어 보이고 있다.",
     r"고기|구이|삼겹|목살|갈비|불고기|한우|소고기|양꼬치|곱창|막창|대창|족발|보쌈|스테이크|바비큐|숯불"),
)


# 소제목 띠에 넣는 작은 캐릭터 자세(v6.92, 사용자: "소제목 부분도 디자인을 입히고 마스코트도 작게"). 그림만(움짤 없음), data/mascot/gijun-pose_*.png
POSES = (
    ("pose_point", "한 손을 옆으로 쭉 뻗어 화면 왼쪽을 손가락으로 가리키고 있다. 손에는 아무것도 들지 않았다."),
    ("pose_thumb", "한 손으로 엄지를 척 들어 올려 보이고 있다. 손에는 아무것도 들지 않았다."),
    ("pose_memo", "한 손에 작은 수첩을, 다른 손에 연필을 들고 무언가 적고 있다."),
    ("pose_idea", "한 손 검지를 위로 들어 올리고 있고, 머리 위에 작은 노란 전구 하나가 떠 있다."),
)


def head_mascots(cat=None, team=False):
    """소제목 띠에 차례로 넣을 캐릭터 그림(png) 목록: 그 글 갈래의 캐릭터 → 받아 둔 자세들. 팀 글은 빨간 목도리판."""
    one = (lambda k: mascot_team(k, "png")) if team else (lambda k: _mascot_file(mascot_key(k), "png"))
    out = [one(cat)] + [one(k) for k, _ in POSES if _mascot_file(k, "png")]
    return [x for x in out if x]


def mascot_pick(cat, text=""):
    """이 글에 쓸 캐릭터 갈래. 맛집(food) 글은 제목·키워드의 업종 낱말로 나눈 캐릭터가 있으면 그것, 없으면 갈래 그대로."""
    if str(cat or "") == "food":
        for key, _, _, rx in FOOD_KINDS:
            if re.search(rx, str(text or "")) and _mascot_file(key, "png") and _mascot_file(key, "gif"):
                return key
    return cat


def _mascot_file(key, ext):
    for d in (MASCOT_EXTRA, MASCOT_DIR):
        if d and os.path.isfile(os.path.join(d, f"gijun-{key}.{ext}")):
            return os.path.join(d, f"gijun-{key}.{ext}")
    return None


def mascot_key(cat, ext="png"):
    """이 갈래의 캐릭터: 갈래 이름으로 받아 둔 것이 있으면 그것, 없으면 정해 둔 짝, 그것도 없으면 돋보기."""
    cat = str(cat or "")
    if re.fullmatch(r"[a-z_]{2,20}", cat) and _mascot_file(cat, ext):
        return cat
    return MASCOT_OF.get(cat, "other")


def mascot_gif(cat=None):
    return _mascot_file(mascot_key(cat, "gif"), "gif")


def mascot_cut(src, dst):
    """배경(밝은 크림색)을 걷어 낸 캐릭터 그림(png, 440px)을 만든다."""
    from PIL import Image, ImageDraw, ImageFilter
    raw = Image.open(src).convert("RGB")
    im = raw.filter(ImageFilter.MedianFilter(3))
    W, H = im.size
    KEY, al = (255, 0, 255), None
    for th in (30, 40, 50, 60):
        m = im.copy()
        for xy in ((0, 0), (W - 1, 0), (0, H - 1), (W - 1, H - 1), (W // 2, 2), (2, H // 2), (W - 3, H // 2), (W // 2, H - 3)):
            if m.getpixel(xy) != KEY:
                ImageDraw.floodfill(m, xy, KEY, thresh=th)
        from PIL import ImageChops
        al = ImageChops.difference(m, Image.new("RGB", (W, H), KEY)).convert("L").point(lambda v: 255 if v else 0)
        bb = al.getbbox()
        if bb and (bb[2] - bb[0]) * (bb[3] - bb[1]) < W * H * 0.45:
            break
    al = al.filter(ImageFilter.GaussianBlur(1.2))
    out = raw.convert("RGBA")
    out.putalpha(al)
    out = out.crop(al.getbbox() or (0, 0, W, H))
    out.thumbnail((440, 440), Image.LANCZOS)
    out.save(dst)
    return dst


TEAM_RED = (200, 50, 31)                          # 블로그(팀) 글 표시 색(v6.81): 수달 목도리, 대표 그림 테두리, 딱지 테


def red_scarf(im):
    """수달의 자주색 목도리만 빨강으로 바꾼 그림(같은 크기·같은 투명도). 색상환에서 자주색 언저리만 옮기므로 털·물건·배경은 그대로다."""
    from PIL import Image, ImageChops
    alpha = im.split()[3] if im.mode == "RGBA" else None
    h, s, v = im.convert("RGB").convert("HSV").split()
    mask = ImageChops.multiply(h.point(lambda x: 255 if 192 <= x <= 240 else 0), s.point(lambda x: 255 if x >= 28 else 0))
    red = Image.merge("HSV", (h.point(lambda x: 254), s.point(lambda x: min(255, int(x * 1.2) + 45)), v.point(lambda x: min(255, int(x * 1.95))))).convert("RGB")
    out = Image.composite(red, im.convert("RGB"), mask)
    if alpha:
        out.putalpha(alpha)
    return out


def mascot_team(cat=None, ext="png"):
    """블로그(팀) 글에 쓰는 빨간 목도리 수달 파일(gijunred-갈래.png|gif). 처음 쓸 때 원래 그림에서 만들어 두고 다시 쓴다. 못 만들면 원래 그림."""
    key = mascot_key(cat, ext)
    src = _mascot_file(key, ext)
    if not src or not MASCOT_EXTRA:
        return src
    dst = os.path.join(MASCOT_EXTRA, f"gijunred-{key}.{ext}")
    try:
        if os.path.isfile(dst) and os.path.getmtime(dst) >= os.path.getmtime(src):
            return dst
        from PIL import Image, ImageSequence
        os.makedirs(MASCOT_EXTRA, exist_ok=True)
        im = Image.open(src)
        if ext == "gif":
            frames = [red_scarf(f.convert("RGB")) for f in ImageSequence.Iterator(im)]
            pal = frames[0].quantize(colors=64, method=Image.MEDIANCUT)
            q = [f.quantize(palette=pal, dither=Image.NONE) for f in frames]
            q[0].save(dst + ".tmp", format="GIF", save_all=True, append_images=q[1:], duration=im.info.get("duration") or 100, loop=0, optimize=True)
        else:
            red_scarf(im.convert("RGBA")).save(dst + ".tmp", format="PNG")
        os.replace(dst + ".tmp", dst)
        return dst
    except Exception:
        return src


def frame(path, color=TEAM_RED):
    """대표 그림 둘레에 색 테두리를 두른다(그 자리에서 고쳐 쓴다). 블로그(팀) 글을 한눈에 가르는 표시."""
    if not path or not os.path.isfile(path):
        return path
    from PIL import Image, ImageDraw
    im = Image.open(path).convert("RGB")
    w = max(12, int(min(im.size) * 0.017))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, im.width - 1, im.height - 1], outline=color, width=w)
    d.rectangle([w, w, im.width - 1 - w, im.height - 1 - w], outline=(255, 255, 255), width=max(2, w // 5))      # 안쪽 흰 줄: 사진 위에서도 테두리가 묻히지 않게
    im.save(path, quality=92) if path.lower().endswith((".jpg", ".jpeg")) else im.save(path)
    return path


def mascot_stamp(path, cat=None, team=False):
    """대표 그림 파일의 오른쪽 위에 캐릭터 딱지를 찍는다(그 자리에서 고쳐 쓴다). 갈래에 맞는 물건을 든 수달. 실패하면 그대로 둔다. team: 빨간 목도리·빨간 테."""
    src = mascot_team(cat, "png") if team else _mascot_file(mascot_key(cat), "png")
    if not path or not os.path.isfile(path) or not src:
        return path
    from PIL import Image, ImageDraw
    im = Image.open(path).convert("RGB")
    m = Image.open(src).convert("RGBA")
    d = max(150, int(min(im.size) * 0.2))                      # 딱지 지름
    pad = int(min(im.size) * (0.04 if team else 0.03))
    x0, y0 = im.width - d - pad, pad
    S = 4                                                       # 가장자리를 매끄럽게: 크게 그려 줄인다
    badge = Image.new("RGBA", (d * S, d * S), (0, 0, 0, 0))
    bd = ImageDraw.Draw(badge)
    bd.ellipse([0, 0, d * S - 1, d * S - 1], fill=(TEAM_RED + (255,)) if team else (217, 178, 95, 255))
    bd.ellipse([5 * S, 5 * S, d * S - 1 - 5 * S, d * S - 1 - 5 * S], fill=(249, 245, 233, 255))
    badge = badge.resize((d, d), Image.LANCZOS)
    k = (d * 0.86) / max(m.size)
    m = m.resize((int(m.width * k), int(m.height * k)), Image.LANCZOS)
    hole = Image.new("L", (d, d), 0)
    ImageDraw.Draw(hole).ellipse([5, 5, d - 6, d - 6], fill=255)
    layer = Image.new("RGBA", (d, d), (0, 0, 0, 0))
    layer.paste(m, ((d - m.width) // 2, (d - m.height) // 2 + int(d * 0.03)), m)
    badge.paste(layer, (0, 0), Image.composite(layer.split()[3], Image.new("L", (d, d), 0), hole))
    im.paste(badge, (x0, y0), badge)
    im.save(path, quality=92) if path.lower().endswith((".jpg", ".jpeg")) else im.save(path)
    return path


def calc(path, title, rows):
    """계산 카드(v7.07, 2026-12-10 사용자: "가독성이 너무 떨어진다, 같은 내용이라도 한눈에 들어오게"): 글 속 '- 경우: 식 = 결과' 줄들을 한 장으로.
    줄마다 왼쪽에 경우(굵게)와 식(작게), 오른쪽에 결과(크게, 강조색). rows = [{"case","formula","result","note"}] 2~6개."""
    done = _dash("calc", path, title, rows)
    if done:
        return done
    p, K = _pen()
    rows = [r for r in (rows or []) if isinstance(r, dict) and r.get("case") and r.get("result")][:6]
    if not p or len(rows) < 2:
        return None
    st = p.st
    fc, ff, fr, fn = p.font(40), p.font(32, "regular"), p.font(54), p.font(28, "regular")      # 휴대폰에서 1/3로 줄어 보여서 크게
    x0, x1 = K.M + K.IN + 6, W - K.M - K.IN - 6
    rw = min(470, max(280, int(max(p.tw(_plain(r["result"]), fr) for r in rows if r.get("formula")) + 20) if any(r.get("formula") for r in rows) else 340))
    lw = x1 - x0 - 70 - rw - 28
    cells = []
    for r in rows:
        case = p.wrap(_plain(r["case"]), fc, lw, 2)
        form = p.wrap(_plain(r.get("formula") or ""), ff, lw, 2) if r.get("formula") else []
        big = _plain(r["result"])
        f = next((x for x in (fr, p.font(46), p.font(40)) if p.tw(big, x) <= rw), None)
        if not f:                                  # 값만 있는 긴 줄("A 구간 99만 원, B 구간 79만 원")은 쉼표마다 한 줄씩
            parts = [x.strip() for x in re.split(r",\s+", big) if x.strip()]
            f = next((x for x in (p.font(38), p.font(34), p.font(30)) if len(parts) <= 3 and all(p.tw(y, x) <= rw for y in parts)), None)
            res = parts if f else p.wrap(big, p.font(32), rw, 3)
            f = f or p.font(32)
        else:
            res = [big]
        note = p.one(_plain(r.get("note") or ""), fn, rw) if r.get("note") else ""
        lh = len(case) * 52 + len(form) * 42 + (8 if form else 0)
        rh = len(res) * (f.size / K.S * 1.3) + (38 if note else 0)
        cells.append((case, form, res, f, note, max(lh, rh) + 48))
    h, hs, y = _fit(K, [c[5] for c in cells])
    p.open(W, h)
    top = p.title(_plain(title)[:24])
    K.panel(p, [K.M, top, W - K.M, h - K.FOOT])
    for i, ((case, form, res, f, note, _), rh) in enumerate(zip(cells, hs)):
        if i:
            K.rule(p, x0, y, x1)
        K.badge(p, x0 + 24, y + rh / 2, 23, i + 1)
        lx = x0 + 70
        need = len(case) * 52 + len(form) * 42 + (8 if form else 0)
        cy = y + (rh - need) / 2 + 26
        for ln in case:
            p.text(lx, cy, ln, fc, st["head"], "lm")
            cy += 52
        cy += 4 if form else 0
        for ln in form:
            p.text(lx, cy, ln, ff, st["ink"], "lm")
            cy += 42
        rx = x1 - 4
        need = len(res) * (f.size / K.S * 1.3) + (38 if note else 0)
        ry = y + (rh - need) / 2 + (f.size / K.S * 1.3) / 2
        for ln in res:
            p.text(rx, ry, ln, f, st["hot"], "rm")
            ry += f.size / K.S * 1.3
        if note:
            p.text(rx, ry - (f.size / K.S * 1.3) / 2 + 22, note, fn, st["ink"], "rm")
        y += rh
    return p.save(path)
