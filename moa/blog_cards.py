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
           "weather": "sky clouds weather", "tech": "gadget technology desk", "policy": "government building documents", "recipe": "korean food cooking", "food": "restaurant table food", "photo": "camera photography", "other": "city life people"}


CARD = {"head": "#0E3B43", "paper": "#F3F7F6", "soft": "#DCEBE8", "acc": "#A9DCCB"}      # use_theme()로 글마다 바뀐다


# 카드 꾸밈 그림(v6.93, 사용자: "글에 고정으로 들어가는 첨부 이미지도 fish.audio에서 퀄리티 좋게 10세트 만들어 블로그·블로그(팀) 모두 쓰게").
# 세트 = 대표 그림의 테마 10가지와 하나씩 짝이다. 그림은 가장자리에만 장식이 있고 가운데가 빈 배경으로, 카드의 네 귀퉁이에 옅게 깐다.
# 글자·표·숫자는 지금처럼 직접 그린다(그림 생성기는 한글과 숫자를 틀리게 그린다). 그림은 data/cardbg/<테마>.jpg, 없으면 민무늬.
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


def use_theme(seed):
    """이 글의 카드 색과 꾸밈 그림을 정한다(대표 그림과 같은 테마)."""
    try:
        from . import blog_art as A
        CARD.update(A.card_colors(seed))
        CARD["bg"] = card_bg(A.theme(seed)["name"])
    except Exception:
        CARD["bg"] = None


def _canvas(w, h):
    """카드 바탕. 꾸밈 그림이 있으면 그 네 귀퉁이를 카드 귀퉁이에 옅게 깔고(안쪽으로 갈수록 흐려진다), 가운데는 종이색 그대로 둔다."""
    from PIL import Image
    im = Image.new("RGB", (w, h), CARD["paper"])
    f = CARD.get("bg")
    if not f:
        return im
    try:
        art = Image.open(f).convert("RGB")
        c = int(min(w, h) * 0.30)                 # 귀퉁이 한 변
        k = c / (min(art.size) * 0.42)            # 그림의 귀퉁이 42%를 그 크기로
        art = art.resize((max(c * 2, int(art.width * k)), max(c * 2, int(art.height * k))), Image.LANCZOS)
        fade = Image.linear_gradient("L").resize((c, c))                     # 위→아래 0→255
        for fx, fy in ((0, 0), (1, 0), (0, 1), (1, 1)):
            piece = art.crop((art.width - c if fx else 0, art.height - c if fy else 0, art.width if fx else c, art.height if fy else c))
            gx = fade.rotate(90 if fx else 270)   # 바깥쪽이 진하고 안쪽이 0
            gy = fade if fy else fade.rotate(180)
            from PIL import ImageChops
            mask = ImageChops.multiply(gx, gy).point(lambda v: min(255, int(v * 2.3)))
            im.paste(piece, ((w - c) if fx else 0, (h - c) if fy else 0), mask)
    except Exception:
        pass
    return im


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
    im = _canvas(W, H)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 132], fill=CARD["head"])
    d.text((PAD, 36), _plain(title)[:28], font=F(50, True), fill=INK)
    y, f = 172, F(34)
    for it in items[:7]:
        if y > H - 70:
            break
        d.rounded_rectangle([PAD, y + 4, PAD + 34, y + 38], radius=8, outline=CARD["head"], width=4)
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
    im = _canvas(W, h)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 116], fill=CARD["head"])
    d.text((PAD, 32), _plain(title)[:26], font=F(46, True), fill=INK)
    y = 150
    for (ka, va), rh in zip(lines, hs):
        d.rectangle([PAD, y, PAD + kw, y + rh - 6], fill=CARD["soft"])
        d.rectangle([PAD + kw, y, W - PAD, y + rh - 6], fill="#FFFFFF")
        for i, ln in enumerate(ka):
            d.text((PAD + 24, y + 14 + i * 42), ln, font=fk, fill="#0E3B43")
        for i, ln in enumerate(va):
            d.text((PAD + kw + 24, y + 14 + i * 42), ln, font=fv, fill="#17313A")
        y += rh
    im.save(path, "PNG", optimize=True)
    return path


def key3(path, title, items):
    """핵심 3가지 카드: 세 칸에 번호·제목·짧은 줄 2~3개. items = [{"title":..,"points":[..]}]"""
    F = _fonts()
    items = [x for x in (items or []) if isinstance(x, dict) and x.get("title")][:3]
    if not F or len(items) < 2:
        return None
    from PIL import Image, ImageDraw
    h = 700
    im = _canvas(W, h)
    d = ImageDraw.Draw(im)
    ft = F(54, True)
    head = _plain(title)[:20]
    tw = d.textlength(head, font=ft)
    d.rectangle([(W - tw) / 2 - 14, 98, (W + tw) / 2 + 14, 124], fill=CARD["acc"])
    d.text(((W - tw) / 2, 52), head, font=ft, fill="#0E3B43")
    n, gap = len(items), 26
    cw = (W - PAD * 2 - gap * (n - 1)) // n
    fh, fp, fn = F(40, True), F(27), F(40, True)
    for i, it in enumerate(items):
        x = PAD + i * (cw + gap)
        d.rounded_rectangle([x, 170, x + cw, h - 60], radius=26, fill="#FFFFFF", outline=CARD["head"], width=4)
        d.ellipse([x + 24, 194, x + 88, 258], fill=CARD["head"])
        nw = d.textlength(str(i + 1), font=fn)
        d.text((x + 56 - nw / 2, 201), str(i + 1), font=fn, fill="#FFFFFF")
        y = 286
        for ln in _wrap(d, _plain(it["title"]), fh, cw - 56, 2):
            d.text((x + 28, y), ln, font=fh, fill="#0E3B43")
            y += 54
        y += 14
        d.line([x + 28, y, x + cw - 28, y], fill="#B9D4D2", width=3)
        y += 26
        for pt in (it.get("points") or [])[:3]:
            if y > h - 130:
                break
            d.ellipse([x + 30, y + 13, x + 42, y + 25], fill="#12A873")
            for ln in _wrap(d, _plain(pt), fp, cw - 86, 3):
                d.text((x + 56, y), ln, font=fp, fill="#17313A")
                y += 38
            y += 16
    im.save(path, "PNG", optimize=True)
    return path


def onepage(path, title, items, total=None):
    """한 장 정리 카드(v6.41): 글 전체를 한 장으로. items = [{"name","big","lines":[..2줄]}] 3~6개, total = {"label","value","note"} 또는 None.
    두 칸 격자에 번호·이름·큰 숫자·짧은 줄 두 개, 맨 아래에 합계 띠."""
    F = _fonts()
    items = [x for x in (items or []) if isinstance(x, dict) and x.get("name") and x.get("big")][:6]
    if not F or len(items) < 3:
        return None
    from PIL import Image, ImageDraw
    tot = total if isinstance(total, dict) and total.get("value") else None
    rows, gap, ch = (len(items) + 1) // 2, 22, 250
    top = 190
    h = top + rows * ch + (rows - 1) * gap + (240 if tot else 0) + 70
    im = _canvas(W, h)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 150], fill=CARD["head"])
    ft = F(58, True)
    head = _plain(title)[:22]
    d.text(((W - d.textlength(head, font=ft)) / 2, 42), head, font=ft, fill="#FFFFFF")
    cw = (W - PAD * 2 - gap) // 2
    fn, fname, fbig, fl = F(30, True), F(34, True), F(46, True), F(25)
    for i, it in enumerate(items):
        last_alone = i == len(items) - 1 and len(items) % 2 == 1          # 홀수면 마지막 칸은 한 줄을 다 쓴다
        x, y = PAD + (i % 2) * (cw + gap), top + (i // 2) * (ch + gap)
        w = W - PAD * 2 if last_alone else cw
        d.rounded_rectangle([x, y, x + w, y + ch], radius=24, fill="#FFFFFF", outline="#C9D9D6", width=3)
        d.rounded_rectangle([x, y, x + w, y + 70], radius=24, fill=CARD["soft"])
        d.rectangle([x, y + 46, x + w, y + 70], fill=CARD["soft"])
        d.ellipse([x + 20, y + 12, x + 66, y + 58], fill=CARD["head"])
        d.text((x + 43 - d.textlength(str(i + 1), font=fn) / 2, y + 16), str(i + 1), font=fn, fill="#FFFFFF")
        d.text((x + 82, y + 14), (_wrap(d, _plain(it["name"]), fname, w - 110, 1) or [""])[0], font=fname, fill="#0E3B43")
        big = _plain(it["big"])
        fb = next((f for f in (fbig, F(40, True), F(35, True), F(30, True)) if d.textlength(big, font=f) <= w - 56), None)      # 한 줄에 들어가는 가장 큰 글자로
        d.text((x + 28, y + (88 if fb in (fbig, None) else 94)), big if fb else (_wrap(d, big, F(30, True), w - 56, 1) or [""])[0], font=fb or F(30, True), fill="#C8321E")
        yy = y + 156
        for ln in [str(v) for v in (it.get("lines") or [])][:2]:
            d.text((x + 28, yy), (_wrap(d, _plain(ln), fl, w - 56, 1) or [""])[0], font=fl, fill="#33484D")
            yy += 38
    if tot:
        y = top + rows * ch + (rows - 1) * gap + 34
        d.rounded_rectangle([PAD, y, W - PAD, y + 206], radius=28, fill="#FFF6DD", outline="#5A3A12", width=4)
        fa, fv, fz = F(30, True), F(60, True), F(24)
        lab = _plain(tot.get("label") or "합계")[:20]
        d.text((PAD + 36, y + 24), lab, font=fa, fill="#3A2A12")
        val = (_wrap(d, _plain(tot["value"]), fv, W - PAD * 2 - 72, 1) or [""])[0]
        d.text((PAD + 36, y + 62), val, font=fv, fill="#C8321E")
        if tot.get("note"):
            d.text((PAD + 36, y + 152), (_wrap(d, _plain(tot["note"]), fz, W - PAD * 2 - 72, 1) or [""])[0], font=fz, fill="#5A4A32")
    im.save(path, "PNG", optimize=True)
    return path


def bars(path, title, labels, values, unit=""):
    """내 기록 그래프 카드(v6.37): 달마다 막대. 값은 가계부를 달마다 합친 것이고, 막대 위에 값을 적는다."""
    F = _fonts()
    pairs = [(str(a), max(0, float(b or 0))) for a, b in zip(labels or [], values or [])][:12]
    if not F or len(pairs) < 2 or not any(v for _, v in pairs):
        return None
    from PIL import Image, ImageDraw
    im = _canvas(W, H)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 108], fill=CARD["head"])
    d.text((PAD, 30), _plain(title)[:28], font=F(44, True), fill=INK)
    top, base = 170, H - 92
    n, gap = len(pairs), 18
    bw = (W - PAD * 2 - gap * (n - 1)) / n
    mx = max(v for _, v in pairs)
    fv, fl = F(24 if n > 8 else 28, True), F(26)
    d.line([PAD - 8, base, W - PAD + 8, base], fill="#9FB8B4", width=3)

    def val(v):
        if unit == "원":
            return (f"{v / 10000:.2f}".rstrip("0").rstrip(".") + "만") if v >= 10000 else f"{int(v):,}"
        return f"{int(v)}{unit}"
    for i, (lab, v) in enumerate(pairs):
        x = PAD + i * (bw + gap)
        h = 0 if not mx else (base - top - 40) * v / mx
        if v:
            d.rounded_rectangle([x, base - h, x + bw, base], radius=min(14, int(bw / 3)), fill=CARD["head"] if v == mx else CARD["acc"])
            t = val(v)
            tw = d.textlength(t, font=fv)
            d.text((x + (bw - tw) / 2, base - h - 36), t, font=fv, fill="#0E3B43")
        lw = d.textlength(lab, font=fl)
        d.text((x + (bw - lw) / 2, base + 16), lab, font=fl, fill="#17313A")
    im.save(path, "PNG", optimize=True)
    return path


def oneline(path, text):
    """핵심 한 줄 정리 카드."""
    F = _fonts()
    text = _plain(text)
    if not F or len(text) < 6:
        return None
    from PIL import Image, ImageDraw
    im = _canvas(W, H)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([48, 48, W - 48, H - 48], radius=36, fill="#FFFFFF")
    fr = F(40, True)
    lab = "핵심 한 줄 정리"
    lw = d.textlength(lab, font=fr)
    d.rounded_rectangle([(W - lw) / 2 - 40, 92, (W + lw) / 2 + 40, 168], radius=14, fill=CARD["head"])
    d.text(((W - lw) / 2, 106), lab, font=fr, fill="#FFFFFF")
    fb = F(58, True)
    lines = _wrap(d, text, fb, W - 240, 4)
    y = 215 + max(0, (4 - len(lines)) * 40)
    for ln in lines:
        d.text((120, y), ln, font=fb, fill="#0E3B43")
        y += 82
    im.save(path, "PNG", optimize=True)
    return path


def compare(path, title, head, rows):
    """비교 표 카드(3~4칸): head = ["구분","A","B"(,"C")], rows = [[..,..,..]]"""
    F = _fonts()
    head = [str(x) for x in (head or [])][:4]
    k = len(head)
    rows = [[str(c) for c in r[:k]] for r in (rows or []) if isinstance(r, (list, tuple)) and len(r) >= k][:7]
    if not F or k < 3 or len(rows) < 2:
        return None
    from PIL import Image, ImageDraw
    fk, fv = (F(28, True), F(28)) if k == 3 else (F(25, True), F(25))
    tmp = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    first = 330 if k == 3 else 210
    rest = (W - PAD * 2 - first) // (k - 1)
    cw = [first] + [rest] * (k - 1)
    cells = [[_wrap(tmp, _plain(c), fk if (j == 0 or ri == 0) else fv, cw[j] - 40, 3) for j, c in enumerate(r)] for ri, r in enumerate([head] + rows)]
    hs = [max(len(c) for c in r) * 40 + 32 for r in cells]
    h = max(H, 150 + sum(hs) + 50)
    im = _canvas(W, h)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 116], fill=CARD["head"])
    d.text((PAD, 32), _plain(title)[:26], font=F(46, True), fill=INK)
    y = 150
    for ri, (r, rh) in enumerate(zip(cells, hs)):
        x = PAD
        for j, c in enumerate(r):
            d.rectangle([x, y, x + cw[j] - 4, y + rh - 6], fill=CARD["head"] if ri == 0 else (CARD["soft"] if j == 0 else "#FFFFFF"))
            for i, ln in enumerate(c):
                d.text((x + 20, y + 14 + i * 40), ln, font=fk if (j == 0 or ri == 0) else fv, fill="#FFFFFF" if ri == 0 else ("#0E3B43" if j == 0 else "#17313A"))
            x += cw[j]
        y += rh
    im.save(path, "PNG", optimize=True)
    return path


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
