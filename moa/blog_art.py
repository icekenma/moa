"""블로그 대표 그림(v6.03): 글마다 색·글꼴·짜임이 달라지게 그린다.

- 테마 10가지(바탕·글자·강조색·제목 글꼴) × 짜임 7가지. 글 번호로 고르므로 이웃한 글끼리 겹치지 않는다.
- 글꼴은 moa/assets/fonts 의 공개 글꼴(OFL: Black Han Sans, Do Hyeon, Jua, Nanum Myeongjo). 없으면 시스템 글꼴.
- 그림 바탕은 AI 삽화나 무료 사진. 글자는 여기서 직접 얹는다(그림 속 글자는 깨지기 쉬워서).
"""
import os
import re

FDIR = os.path.join(os.path.dirname(__file__), "assets", "fonts")
SYS = ("C:/Windows/Fonts/malgunbd.ttf", "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
       "/System/Library/Fonts/AppleSDGothicNeo.ttc")
SYS_R = ("C:/Windows/Fonts/malgun.ttf", "/usr/share/fonts/truetype/nanum/NanumGothic.ttf", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
         "/System/Library/Fonts/AppleSDGothicNeo.ttc")
DISPLAY = {"black": "BlackHanSans-Regular.ttf", "do": "DoHyeon-Regular.ttf", "jua": "Jua-Regular.ttf", "serif": "NanumMyeongjo-ExtraBold.ttf"}

# 이름, 바탕, 글자, 강조, 강조 위 글자, 옅은 면, 종이(밝은 카드 바탕), 제목 글꼴
THEMES = [
    dict(name="navy", bg="#0B1437", ink="#FFFFFF", acc="#FFE14D", on="#0B1437", soft="#DDE3F7", paper="#F3F5FC", font="black"),
    dict(name="paper", bg="#F4EFE6", ink="#1B1A17", acc="#D7352B", on="#FFFFFF", soft="#E6DDCB", paper="#FBF8F2", font="serif"),
    dict(name="forest", bg="#0E3B2E", ink="#F4FFF9", acc="#7CF2C4", on="#06281E", soft="#D6EEE3", paper="#F1F8F4", font="do"),
    dict(name="coral", bg="#FF6B5E", ink="#FFFFFF", acc="#1D2A5B", on="#FFFFFF", soft="#FFE1DC", paper="#FFF5F3", font="jua"),
    dict(name="ink", bg="#111315", ink="#FFFFFF", acc="#C6F432", on="#111315", soft="#E4E7EA", paper="#F5F6F7", font="black"),
    dict(name="sky", bg="#D9EEFF", ink="#0E2A4D", acc="#FF7A1A", on="#FFFFFF", soft="#BFDDF7", paper="#F2F9FF", font="do"),
    dict(name="plum", bg="#3A1E4D", ink="#FFF6FF", acc="#FFB5E8", on="#2A1238", soft="#EADCF2", paper="#F8F2FB", font="jua"),
    dict(name="sand", bg="#EADFC8", ink="#22331F", acc="#2F6B3F", on="#FFFFFF", soft="#DCCFAF", paper="#F8F3E7", font="serif"),
    dict(name="cobalt", bg="#1F4FE0", ink="#FFFFFF", acc="#FFFFFF", on="#1F4FE0", soft="#DCE6FF", paper="#F3F6FF", font="black"),
    dict(name="wine", bg="#4A1220", ink="#FFF4E6", acc="#E7B75F", on="#3A0C17", soft="#F0DFD0", paper="#FBF5EE", font="serif"),
]
LAYOUTS = 7


def theme(seed):
    return THEMES[(int(seed) * 7 + 3) % len(THEMES)]


def font(kind, size):
    """제목 글꼴(kind) 또는 본문 글꼴('bold'/'regular')."""
    from PIL import ImageFont
    paths = [os.path.join(FDIR, DISPLAY[kind])] if kind in DISPLAY else []
    paths += list(SYS_R if kind == "regular" else SYS)
    for p in paths:
        if os.path.isfile(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return None


def _plain(s):
    return re.sub(r"\*\*|__|`", "", str(s or "")).strip()


_MISS = {}                                       # (글꼴 파일, 글자) → 그 글꼴에 없는 글자인가


def safe_text(text, f):
    """이 글꼴에 없는 글자를 바꾼다(v6.89). 제목용 글꼴에는 가운뎃점(·) 같은 문장 부호가 없어 네모(□)로 찍힌다
    (2026-12-09 실제: 대표 그림에 '위치□일정 확인'). 가운뎃점·불릿은 빈칸으로, 긴 줄표는 '-'로, 그 밖에 없는 글자는 뺀다."""
    if not f or not text:
        return text
    try:
        none = bytes(f.getmask("\uffff"))        # 없는 글자를 찍으면 나오는 네모
    except Exception:
        return text
    out = []
    for ch in str(text):
        if ch.isspace():
            out.append(ch)
            continue
        key = (getattr(f, "path", ""), ch)
        if key not in _MISS:
            try:
                _MISS[key] = bytes(f.getmask(ch)) == none      # 네모가 빈 그림인 글꼴도 있다(보이는 글자가 빈 그림이면 없는 글자다)
            except Exception:
                _MISS[key] = False
        if not _MISS[key]:
            out.append(ch)
        elif ch in "·ㆍ・•∙‧‥…":
            out.append(" ")
        elif ch in "–—―~∼":
            out.append("-")
    return re.sub(r" {2,}", " ", "".join(out)).strip()


def _dark(hexc):
    r, g, b = (int(hexc[i:i + 2], 16) for i in (1, 3, 5))
    return (r * 299 + g * 587 + b * 114) / 1000 < 140


def cover(path, art, lines, seed=0, chip=""):
    """대표 그림(1200×1200). lines = 큰 글 2줄. 실패하면 None."""
    try:
        from PIL import Image, ImageDraw, ImageFilter
    except Exception:
        return None
    lines = [_plain(x)[:14] for x in (lines or []) if _plain(x)][:2]
    if not lines or not art or not os.path.isfile(art) or not font("bold", 20):
        return None
    th, lay, S = theme(seed), (int(seed) * 3 + 1) % LAYOUTS, 1200
    src = Image.open(art).convert("RGB")
    im = Image.new("RGB", (S, S), th["bg"])
    d = ImageDraw.Draw(im)

    def fill(w, h):
        k = max(w / src.width, h / src.height)
        t = src.resize((int(src.width * k) + 1, int(src.height * k) + 1))
        x0, y0 = (t.width - w) // 2, (t.height - h) // 2
        return t.crop((x0, y0, x0 + w, y0 + h))

    lines = [x for x in (safe_text(x, font(th["font"], 100)) for x in lines) if x] or lines      # 제목 글꼴에 없는 글자(가운뎃점 등)가 네모로 찍히지 않게
    chip = safe_text(chip, font("bold", 34)) if chip else chip

    def fit(text, size, width, kind=None):
        f = font(kind or th["font"], size)
        while size > 52 and d.textlength(text, font=f) > width:
            size -= 4
            f = font(kind or th["font"], size)
        return f

    def title(x, y, width, align="left", s1=132, s2=112, ink=None, band=True):
        """첫 줄은 큰 글, 둘째 줄은 강조 띠(또는 밑줄). 그린 뒤 아래 끝 y 를 돌려준다."""
        ink = ink or th["ink"]
        f1 = fit(lines[0], s1, width)
        w1 = d.textlength(lines[0], font=f1)
        ox = {"left": x, "center": x + (width - w1) / 2, "right": x + width - w1}[align]
        d.text((ox, y), lines[0], font=f1, fill=ink)
        y += int(f1.size * 1.18)
        if len(lines) > 1:
            f2 = fit(lines[1], s2, width - (72 if band else 0))
            w2 = d.textlength(lines[1], font=f2)
            ox = {"left": x + (36 if band else 0), "center": x + (width - w2) / 2, "right": x + width - w2 - (36 if band else 0)}[align]
            if band:
                d.rounded_rectangle([ox - 36, y + 8, ox + w2 + 36, y + f2.size + 46], radius=14, fill=th["acc"])
                d.text((ox, y + 14), lines[1], font=f2, fill=th["on"])
                y += f2.size + 60
            else:
                d.text((ox, y), lines[1], font=f2, fill=th["acc"] if th["acc"] != th["ink"] else ink)
                y += int(f2.size * 1.2)
        return y

    def tag(x, y, text, fg=None, bgc=None):
        if not text:
            return
        f = font("bold", 34)
        w = d.textlength(text, font=f)
        d.rounded_rectangle([x, y, x + w + 44, y + 62], radius=31, fill=bgc or th["acc"])
        d.text((x + 22, y + 9), text, font=f, fill=fg or th["on"])

    if lay == 0:                                   # 위 그림(둥근 모서리) + 아래 가운데 제목
        ph = fill(S - 120, 620)
        m = Image.new("L", ph.size, 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, ph.width, ph.height], radius=36, fill=255)
        im.paste(ph, (60, 60), m)
        tag(92, 92, chip)
        title(80, 716, S - 160, "center")
    elif lay == 1:                                 # 그림 꽉 채움 + 아래 어두운 띠 + 왼쪽 제목
        im.paste(fill(S, S), (0, 0))
        shade = Image.new("RGB", (S, S), th["bg"] if _dark(th["bg"]) else "#101214")
        mask = Image.new("L", (S, S), 0)
        md = ImageDraw.Draw(mask)
        for yy in range(S):
            md.line([0, yy, S, yy], fill=int(max(0, min(240, (yy - 330) * 0.44))))
        im.paste(shade, (0, 0), mask)
        d = ImageDraw.Draw(im)
        tag(70, 70, chip)
        title(70, 740, S - 140, "left", 126, 104, ink="#FFFFFF")
    elif lay == 2:                                 # 왼쪽 색 판 + 오른쪽 그림 + 세로 강조 줄
        pw = 660
        im.paste(fill(S - pw, S), (pw, 0))
        d.rectangle([pw - 16, 0, pw, S], fill=th["acc"])
        tag(60, 90, chip)
        y = title(60, 400, pw - 130, "left", 112, 94)
        d.rectangle([60, y + 30, 200, y + 40], fill=th["ink"])
    elif lay == 3:                                 # 동그란 그림 + 왼쪽 아래 제목
        r = 350
        ph = fill(r * 2, r * 2)
        m = Image.new("L", ph.size, 0)
        ImageDraw.Draw(m).ellipse([0, 0, r * 2, r * 2], fill=255)
        d.ellipse([S - r * 2 - 96, 34, S - 96 + 0, 34 + r * 2], fill=th["acc"])
        im.paste(ph, (S - r * 2 - 60, 0), m)
        tag(70, 90, chip, fg=th["bg"], bgc=th["ink"])
        title(70, 790, S - 140, "left", 130, 106)
    elif lay == 4:                                 # 비스듬히 자른 그림 + 아래 제목
        ph = fill(S, 760)
        m = Image.new("L", ph.size, 0)
        ImageDraw.Draw(m).polygon([(0, 0), (S, 0), (S, 560), (0, 760)], fill=255)
        im.paste(ph, (0, 0), m)
        d.line([(0, 772), (S, 572)], fill=th["acc"], width=16)
        tag(70, 70, chip)
        title(70, 800, S - 140, "right", 124, 104)
    elif lay == 5:                                 # 잡지풍: 기울인 사진 카드 + 큰 제목
        card = fill(720, 520)
        frame = Image.new("RGBA", (760, 560), (255, 255, 255, 255))
        frame.paste(card, (20, 20))
        frame = frame.rotate(-5, expand=True, resample=Image.BICUBIC)
        sh = Image.new("RGBA", frame.size, (0, 0, 0, 0))
        sh.paste((0, 0, 0, 90), (0, 0, frame.width, frame.height), frame.split()[3])
        sh = sh.filter(ImageFilter.GaussianBlur(14))
        im.paste(sh, (250, 96), sh)
        im.paste(frame, (236, 70), frame)
        d = ImageDraw.Draw(im)
        d.rectangle([70, 700, S - 70, 706], fill=th["ink"])
        tag(70, 90, chip)
        title(70, 736, S - 140, "left", 136, 108, band=False)
    else:                                          # 그림 꽉 채움 + 가운데 이름표 상자
        im.paste(fill(S, S).filter(ImageFilter.GaussianBlur(2)), (0, 0))
        veil = Image.new("RGB", (S, S), "#000000")
        im.paste(veil, (0, 0), Image.new("L", (S, S), 70))
        d = ImageDraw.Draw(im)
        d.rectangle([110, 330, S - 110, 870], fill=th["bg"])
        d.rectangle([134, 354, S - 134, 846], outline=th["acc"], width=6)
        tag(170, 390, chip)
        title(170, 500, S - 340, "center", 116, 96)
    im.save(path, "JPEG", quality=90)
    return path


def _mix(c1, c2, k):
    a, b = (tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) if isinstance(c, str) else tuple(c) for c in (c1, c2))
    return tuple(round(a[i] * (1 - k) + b[i] * k) for i in range(3))


def split_heading(text):
    """소제목을 (번호, 큰 글, 작은 글)로. '3. 완공 일정 | 하남드림 2030년 목표' → ('3', '완공 일정', '하남드림 2030년 목표'). 가르는 표시(| : - —)가 없으면 작은 글은 빈칸."""
    t = _plain(text)
    m = re.match(r"\s*(\d{1,2})\s*[.)]\s*(.*)", t)
    num, t = (m.group(1), m.group(2)) if m else ("", t)
    for sep in (" | ", "|", " — ", " – ", " - ", ": "):
        if sep in t:
            a, b = (x.strip() for x in t.split(sep, 1))
            if 2 <= len(a) <= 18 and len(b) >= 2:
                return num, a, b
    return num, t.strip(), ""


def heading(path, text, seed=0, mascot=None, accent=None):
    """소제목 띠(1200×240, v6.92): 번호 딱지 + 큰 글 + 오른쪽에 작은 캐릭터. 색과 글꼴은 그 글의 대표 그림(theme)과 맞춘다.
    글자는 한두 줄로 줄여 넣고, 넘치면 글자를 줄인다. 실패하면 None(그때는 글자 소제목 그대로)."""
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None
    num, main, _ = split_heading(text)
    if not main or not font("bold", 20):
        return None
    th = theme(seed)
    W, H, S = 1200, 240, 2                        # 두 배로 그려 줄인다(가장자리를 매끄럽게)
    lum = lambda c: c[0] * 0.299 + c[1] * 0.587 + c[2] * 0.114      # noqa: E731
    acc = tuple(accent) if accent else _mix(th["acc"], th["acc"], 0)
    if lum(acc) > 170:                            # 강조색이 밝으면(노랑·연두·흰색) 그 글의 바탕색을 쓴다(밝은 띠 위에서 흰 숫자가 안 보인다)
        acc = _mix(th["bg"], th["bg"], 0)
    if lum(acc) > 170:
        acc = _mix(th["ink"], th["ink"], 0)
    if lum(acc) > 170:
        acc = (31, 45, 61)
    panel, ink = _mix(acc, "#FFFFFF", 0.90), _mix(acc, "#101820", 0.72)
    im = Image.new("RGB", (W * S, H * S), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 10 * S, W * S - 1, (H - 10) * S], radius=34 * S, fill=panel)
    d.rounded_rectangle([0, 10 * S, 16 * S, (H - 10) * S], radius=8 * S, fill=acc)          # 왼쪽 띠
    for i in range(7):                             # 오른쪽 점무늬(캐릭터 뒤)
        for j in range(4):
            x, y = (W - 330 + i * 46) * S, (46 + j * 46) * S
            d.ellipse([x, y, x + 9 * S, y + 9 * S], fill=_mix(acc, "#FFFFFF", 0.72))
    x = 54 * S
    if num:                                       # 번호 딱지
        f = font(th["font"], 92 * S)
        n = safe_text(num.zfill(2), f)
        w = int(d.textlength(n, font=f))
        d.rounded_rectangle([x, 58 * S, x + w + 44 * S, 182 * S], radius=26 * S, fill=acc)
        d.text((x + 22 * S, 120 * S), n, font=f, fill=(255, 255, 255), anchor="lm")
        x += w + 44 * S + 34 * S
    right = (W - (300 if mascot else 60)) * S
    size, lines = 76, [main]
    while size >= 40:
        f = font(th["font"], size * S)
        t = safe_text(main, f)
        if d.textlength(t, font=f) <= right - x:
            lines = [t]
            break
        ws = t.split(" ")
        if len(ws) > 1 and size <= 62:           # 두 줄로: 가운데에 가장 가까운 띄어쓰기에서 나눈다
            k = min(range(1, len(ws)), key=lambda i: abs(len(" ".join(ws[:i])) - len(t) / 2))
            two = [" ".join(ws[:k]), " ".join(ws[k:])]
            if max(d.textlength(v, font=f) for v in two) <= right - x:
                lines = two
                break
        size -= 4
    else:
        f = font(th["font"], 40 * S)
        t = safe_text(main, f)
        while len(t) > 4 and d.textlength(t + "…", font=f) > right - x:
            t = t[:-1]
        lines = [t.rstrip() + "…"]
    gap = int(size * S * 1.18)
    y0 = H * S // 2 - gap * (len(lines) - 1) // 2
    for i, v in enumerate(lines):
        d.text((x, y0 + i * gap), v, font=f, fill=ink, anchor="lm")
    if len(lines) == 1:                           # 글 아래 짧은 밑줄
        d.rounded_rectangle([x, y0 + int(size * S * 0.62), x + 96 * S, y0 + int(size * S * 0.62) + 8 * S], radius=4 * S, fill=acc)
    if mascot and os.path.isfile(mascot):
        try:
            m = Image.open(mascot).convert("RGBA")
            k = (H - 34) * S / m.height
            m = m.resize((max(1, int(m.width * k)), (H - 34) * S), Image.LANCZOS)
            cx = (W - 150) * S
            d.ellipse([cx - 104 * S, (H // 2 - 96) * S, cx + 104 * S, (H // 2 + 96) * S], fill=_mix(acc, "#FFFFFF", 0.97))
            im.paste(m, (cx - m.width // 2, (H - 12) * S - m.height), m)
        except Exception:
            pass
    im = im.resize((W, H), Image.LANCZOS)
    im.save(path)
    return path


def card_colors(seed):
    """본문 카드(표·핵심 3가지·한 줄 정리)에 쓸 색: 머리띠는 어두운 쪽, 바탕은 그 테마의 밝은 종이색."""
    th = theme(seed)
    lum = lambda c: sum(int(c[i:i + 2], 16) * k for i, k in ((1, 299), (3, 587), (5, 114))) / 1000          # noqa: E731
    head = min((th["bg"], th["ink"], th["acc"]), key=lum)       # 머리띠 위에 흰 글씨를 얹으므로 셋 중 가장 어두운 색(v6.57: coral 테마에서 흰 띠에 흰 글씨가 되던 것)
    if lum(head) > 110:
        head = "#1F2937"
    acc = th["acc"] if not _dark(th["acc"]) and th["acc"] != "#FFFFFF" else th["soft"]
    return {"head": head, "paper": th["paper"], "soft": th["soft"], "acc": acc, "font": th["font"]}


# ---------- 썸네일형 대표 그림(v7.05) ----------
# 2026-12-10 사용자: "앞으로 블로그 글 메인 이미지는 첨부 파일 이상의 퀄리티로 항상" — 사실적인 장면 바탕 + 아래쪽 어둠 + 큰 세 줄(흰 머리말 · 노란 큰 줄 · 흰 아랫줄)
# + 노란 붓 밑줄 + 핵심 항목 아이콘 줄. 글자·숫자는 여기서 직접 그린다(그림 생성기는 한글·숫자를 틀린다).
THUMB_ICONS = ("building", "calc", "chart", "check", "doc", "calendar", "money", "person", "alert", "search", "phone", "car", "shield", "clock", "home",
               "card", "heart", "medical", "bowl", "gift")
GOLD = ((255, 244, 140), (255, 205, 40), (255, 168, 0))          # 큰 줄의 노란 그러데이션(위 → 가운데 → 아래)
NIGHT = (8, 16, 44)                                              # 아래쪽 어둠 색(테마 바탕이 밝을 때)


def thumb_of(nv, keyword=""):
    """글의 썸네일 글(top·big·sub·icons). 답에 thumb 가 없던 글은 cover 두 줄로 만든다."""
    t = nv.get("thumb") if isinstance(nv.get("thumb"), dict) else {}
    big, top, sub = _plain(t.get("big") or ""), _plain(t.get("top") or ""), _plain(t.get("sub") or "")
    icons = [{"label": _plain(x.get("label"))[:5], "icon": x.get("icon") if x.get("icon") in THUMB_ICONS else "check"}
             for x in (t.get("icons") or []) if isinstance(x, dict) and _plain(x.get("label") or "")][:5]
    if not big:
        cv = [_plain(x) for x in (nv.get("cover") or []) if _plain(x)]
        if not cv:
            w = str(keyword or nv.get("title") or "").split()
            cv = [" ".join(w[:max(1, len(w) // 2)]), " ".join(w[max(1, len(w) // 2):])]
        top, big, sub = "", cv[0], (cv[1] if len(cv) > 1 else "")
    return {"top": top[:18], "big": big[:12], "sub": sub[:18], "icons": icons if len(icons) >= 3 else []}


def _fit_font(d, text, kind, size, width, low=40):
    f = font(kind, size)
    while size > low and d.textlength(text, font=f) > width:
        size -= 4
        f = font(kind, size)
    return f


def thumb(path, art, t, seed=0, chip=""):
    """썸네일형 대표 그림(1200×1200). t = thumb_of(...). 실패하면 None."""
    try:
        from PIL import Image, ImageDraw, ImageFilter, ImageChops
    except Exception:
        return None
    if not art or not os.path.isfile(art) or not font("black", 40) or not t or not t.get("big"):
        return None
    from . import blog_thumbs as BT                                # v7.43: 템플릿 다섯 가지(글 번호로 돌아가며). 0은 아래 원래 모양
    kind = BT.pick(seed)
    if kind:
        try:
            if BT.draw(kind, path, art, t, seed, chip):
                return path
        except Exception:
            pass                                                   # 못 그리면 원래 모양으로
    th, S = theme(seed), 1200
    src = Image.open(art).convert("RGB")
    k = max(S / src.width, S / src.height)
    src = src.resize((int(src.width * k) + 1, int(src.height * k) + 1), Image.LANCZOS)
    x0 = (src.width - S) // 2
    im = src.crop((x0, 0, x0 + S, S))                              # 위쪽을 살린다(사물은 위쪽 절반에)
    night = tuple(int(th["bg"][i:i + 2], 16) for i in (1, 3, 5)) if _dark(th["bg"]) else NIGHT
    night = tuple(max(0, int(c * 0.55)) for c in night)
    icons = t.get("icons") or []
    top_dark = 0.40 if icons else 0.48                             # 어둠이 시작하는 높이
    ramp = Image.linear_gradient("L").resize((1, S))
    ramp = ramp.point(lambda v: int(max(0, min(246, (v / 255 - top_dark) / 0.34 * 246))))
    im = Image.composite(Image.new("RGB", (S, S), night), im, ramp.resize((S, S)))
    vig = Image.radial_gradient("L").resize((S, S)).point(lambda v: int(max(0, (v - 150) * 0.9)))
    im = Image.composite(Image.new("RGB", (S, S), (0, 0, 0)), im, vig)
    d = ImageDraw.Draw(im)

    def safe(x, f):
        return safe_text(x, f) or x

    def shadowed(xy, text, f, fill, stroke=7):
        """흐린 그림자 → 짙은 테두리 → 글자."""
        sh = Image.new("L", (S, S), 0)
        ImageDraw.Draw(sh).text((xy[0] + 6, xy[1] + 10), text, font=f, fill=200, stroke_width=stroke + 4, stroke_fill=200, anchor="mt")
        im.paste(Image.new("RGB", (S, S), (0, 0, 0)), (0, 0), sh.filter(ImageFilter.GaussianBlur(14)))
        dd = ImageDraw.Draw(im)
        dd.text(xy, text, font=f, fill=fill, stroke_width=stroke, stroke_fill=(10, 14, 30), anchor="mt")

    def gold(xy, text, f):
        """노란 그러데이션 글자 + 둘레 빛."""
        m = Image.new("L", (S, S), 0)
        ImageDraw.Draw(m).text(xy, text, font=f, fill=255, anchor="mt")
        bb = m.getbbox() or (0, 0, S, S)
        glow = Image.new("L", (S, S), 0)
        ImageDraw.Draw(glow).text(xy, text, font=f, fill=110, stroke_width=10, stroke_fill=110, anchor="mt")
        im.paste(Image.new("RGB", (S, S), (255, 160, 0)), (0, 0), glow.filter(ImageFilter.GaussianBlur(30)))
        sh = Image.new("L", (S, S), 0)
        ImageDraw.Draw(sh).text((xy[0] + 6, xy[1] + 12), text, font=f, fill=220, stroke_width=12, stroke_fill=220, anchor="mt")
        im.paste(Image.new("RGB", (S, S), (0, 0, 0)), (0, 0), sh.filter(ImageFilter.GaussianBlur(10)))
        ImageDraw.Draw(im).text(xy, text, font=f, fill=(20, 16, 6), stroke_width=9, stroke_fill=(20, 16, 6), anchor="mt")
        g = Image.new("RGB", (1, 3))
        for i, c in enumerate(GOLD):
            g.putpixel((0, i), c)
        g = g.resize((S, max(2, bb[3] - bb[1])), Image.BICUBIC)
        layer = Image.new("RGB", (S, S), GOLD[1])
        layer.paste(g, (0, bb[1]))
        im.paste(layer, (0, 0), m)
        hi = Image.new("L", (S, S), 0)                              # 글자 위쪽 반짝임
        ImageDraw.Draw(hi).rectangle([0, bb[1], S, bb[1] + (bb[3] - bb[1]) * 0.28], fill=70)
        im.paste(Image.new("RGB", (S, S), (255, 255, 255)), (0, 0), ImageChops.multiply(hi, m))
        return bb

    def swoosh(cx, y, w):
        """가운데가 두껍고 끝이 가는 노란 붓 밑줄."""
        import math
        up, lo = [], []
        for i in range(41):
            u = i / 40
            x = cx - w / 2 + w * u
            yy = y - math.sin(u * math.pi) * 10
            th_ = 2 + math.sin(u * math.pi) ** 0.8 * 9
            up.append((x, yy - th_))
            lo.append((x, yy + th_))
        poly = up + lo[::-1]
        gl = Image.new("L", (S, S), 0)
        ImageDraw.Draw(gl).polygon(poly, fill=170)
        im.paste(Image.new("RGB", (S, S), (255, 190, 0)), (0, 0), gl.filter(ImageFilter.GaussianBlur(12)))
        ImageDraw.Draw(im).polygon(poly, fill=(255, 212, 50))

    fb = _fit_font(d, safe(t["big"], font("black", 170)), "black", 128 if len(t["big"]) <= 7 else 114, S - 140, 76)   # v7.45: 글자를 줄여 그림(수달)이 덜 가려지게. v7.52: 큰 줄이 과하고 머리말이 작다고 해서 다시 맞춤
    big = safe(t["big"], fb)
    ft = _fit_font(d, safe(t["top"], font("black", 104)), "black", 104, S - 120, 56) if t.get("top") else None
    fs = _fit_font(d, safe(t["sub"], font("black", 66)), "black", 66, S - 140, 42) if t.get("sub") else None
    hb = fb.size
    total = (ft.size + 18 if ft else 0) + hb + 58 + (fs.size if fs else 0)
    bottom = (S - 214) if icons else (S - 80)
    y = bottom - total
    if ft:
        shadowed((S // 2, y), safe(t["top"], ft), ft, (255, 255, 255))
        y += ft.size + 18
    bb = gold((S // 2, y - int(hb * 0.06)), big, fb)
    y += hb + 12
    swoosh(S // 2, y + 8, min(S - 220, int((bb[2] - bb[0]) * 0.9)))
    y += 46
    if fs:
        shadowed((S // 2, y), safe(t["sub"], fs), fs, (255, 255, 255))
    if icons:                                                      # 아이콘 줄: 칸마다 그림 + 이름, 칸 사이 가는 줄
        from . import blog_icons as BI
        n = len(icons)
        cw = (S - 100) / n
        y0 = S - 196
        fl = font("black", 44)
        dd = ImageDraw.Draw(im)
        for i, it in enumerate(icons):
            cx = 50 + cw * i + cw / 2
            ic = BI.render(it["icon"], 50, "#0B1437", "#FFD43B", "#22325F")
            im.paste(ic, (int(cx - ic.width / 2), int(y0 + 54 - ic.height / 2)), ic)
            lab = safe(it["label"], fl)
            f2 = _fit_font(dd, lab, "black", 44, cw - 16, 30)
            dd = ImageDraw.Draw(im)
            dd.text((cx, y0 + 124), lab, font=f2, fill=(255, 255, 255), stroke_width=5, stroke_fill=(10, 14, 30), anchor="mt")
            if i:
                dd.line([(50 + cw * i, y0 + 16), (50 + cw * i, y0 + 168)], fill=(120, 132, 170), width=2)
    if chip:                                                       # 갈래 딱지(왼쪽 위, 작게)
        fc = font("bold", 32)
        chip = safe(chip, fc)
        w = d.textlength(chip, font=fc)
        dd = ImageDraw.Draw(im)
        dd.rounded_rectangle([44, 44, 44 + w + 40, 100], radius=28, fill=(255, 212, 50))
        dd.text((64, 72), chip, font=fc, fill=(12, 16, 36), anchor="lm")
    im.save(path, "JPEG", quality=92)
    return path
