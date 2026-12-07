"""블로그 글 사이에 넣을 그림(v5.85): ① 앱이 직접 그리는 정보 카드(제목·요약, 체크리스트) ② 무료 사진(Pixabay, 키가 있을 때).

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
           "weather": "sky clouds weather", "tech": "gadget technology desk", "policy": "government building documents", "other": "city life people"}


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


def checklist(path, title, items):
    """체크리스트 카드(밝은 바탕)."""
    F = _fonts()
    if not F or not items:
        return None
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (W, H), "#F3F7F6")
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 132], fill=BG)
    d.text((PAD, 36), _plain(title)[:28], font=F(50, True), fill=INK)
    y, f = 172, F(34)
    for it in items[:7]:
        if y > H - 70:
            break
        d.rounded_rectangle([PAD, y + 4, PAD + 34, y + 38], radius=8, outline="#0E3B43", width=4)
        d.line([PAD + 8, y + 22, PAD + 15, y + 30, PAD + 27, y + 12], fill="#12A873", width=5)
        for ln in _wrap(d, _plain(it), f, W - PAD * 2 - 60, 2):
            d.text((PAD + 56, y), ln, font=f, fill="#17313A")
            y += 46
        y += 20
    im.save(path, "PNG", optimize=True)
    return path


def table(path, title, rows):
    """한눈에 보기 카드: 항목 · 내용 표(원본 글의 핵심 표에서)."""
    F = _fonts()
    rows = [(str(r[0]), str(r[1])) for r in (rows or []) if isinstance(r, (list, tuple)) and len(r) >= 2 and r[0] and r[1]][:7]
    if not F or len(rows) < 2:
        return None
    from PIL import Image, ImageDraw
    fk, fv = F(30, True), F(30)
    tmp = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    kw = min(330, max(170, int(max(tmp.textlength(_plain(k), font=fk) for k, _ in rows)) + 56))
    lines = [(_wrap(tmp, _plain(k), fk, kw - 48, 2), _wrap(tmp, _plain(v), fv, W - PAD * 2 - kw - 48, 3)) for k, v in rows]
    hs = [max(len(a), len(b)) * 42 + 34 for a, b in lines]
    h = max(H, 150 + sum(hs) + 50)
    im = Image.new("RGB", (W, h), "#F3F7F6")
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 116], fill=BG)
    d.text((PAD, 32), _plain(title)[:26], font=F(46, True), fill=INK)
    y = 150
    for (ka, va), rh in zip(lines, hs):
        d.rectangle([PAD, y, PAD + kw, y + rh - 6], fill="#DCEBE8")
        d.rectangle([PAD + kw, y, W - PAD, y + rh - 6], fill="#FFFFFF")
        for i, ln in enumerate(ka):
            d.text((PAD + 24, y + 14 + i * 42), ln, font=fk, fill="#0E3B43")
        for i, ln in enumerate(va):
            d.text((PAD + kw + 24, y + 14 + i * 42), ln, font=fv, fill="#17313A")
        y += rh
    im.save(path, "PNG", optimize=True)
    return path


def photos(http, key, category, out_dir, prefix, n=2, seed=0):
    """Pixabay에서 갈래에 맞는 가로 사진 n장을 받아 저장한다. 키가 없거나 실패하면 []."""
    have = [f for f in (os.path.join(out_dir, f"{prefix}-photo{i + 1}.jpg") for i in range(n)) if os.path.isfile(f)]
    if have or not key or n <= 0:
        return have
    q = PHOTO_Q.get(category or "other", PHOTO_Q["other"])
    try:
        r = http("GET", "https://pixabay.com/api/", params={"key": key, "q": q, "image_type": "photo", "orientation": "horizontal",
                                                           "safesearch": "true", "per_page": 30, "min_width": 1000}, timeout=15)
        hits = (r.json() or {}).get("hits", [])
    except Exception:
        return []
    out = []
    for i in range(min(n, len(hits))):
        h = hits[(seed * 7 + i * 5) % len(hits)]          # 글마다 다른 사진이 나오게 글 번호로 고른다
        url = h.get("largeImageURL") or h.get("webformatURL")
        try:
            b = http("GET", url, timeout=20).content
            if len(b) < 5000:
                continue
            f = os.path.join(out_dir, f"{prefix}-photo{i + 1}.jpg")
            with open(f, "wb") as fh:
                fh.write(b)
            out.append(f)
        except Exception:
            continue
    return out
