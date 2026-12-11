"""대표 그림 템플릿 다섯 가지(v7.43, 2026-12-11 사용자: "글마다 메인 사진 템플릿이 동일해서 너무 단조로워. 유형마다 혹은 랜덤으로 5종 정도").

0 night  — 위쪽 사진 + 아래 남색 어둠 + 노란 그러데이션 큰 줄 + 아이콘 줄(v7.05 원래 모양, blog_art.thumb)
1 card   — 사진 위에 흰 카드: 색 알약 머리말, 짙은 큰 줄과 형광 밑줄, 회색 아랫줄, 옅은 원 아이콘
2 band   — 위 사진, 아래 색 면(비스듬한 경계): 흰 큰 줄, 아랫줄은 흰 알약, 흰 선 아이콘
3 side   — 사진 전체 + 왼쪽에서 어두워지는 그늘: 왼쪽 정렬 큰 줄 뒤에 형광펜 막대, 강조색 머리말 줄
4 poster — 두꺼운 색 테두리 안의 사진 + 아래 흰 상자: 검은 큰 줄, 노란 밑줄, 위쪽 가운데 머리말 리본

글자·숫자·아이콘은 모두 여기서 직접 그린다(그림 생성기는 한글·숫자를 틀린다). 바탕 사진은 같은 fish.audio 그림(사물이 위쪽 절반)이다.
고르는 법은 `pick(seed, cat)`: 글 번호로 돌아가며(이웃한 글끼리 겹치지 않게) 고른다.
"""

NAMES = ("night", "card", "band", "side", "poster")
LABEL = {"night": "밤하늘 금색", "card": "흰 카드", "band": "색 띠", "side": "왼쪽 정렬", "poster": "포스터 테두리"}
# 템플릿마다 고르는 강조색 묶음(글 번호로 돌아감): (강조, 강조 위 글자, 옅은 강조)
ACCENTS = (("#FF5A36", "#FFFFFF", "#FFE3DA"), ("#1F6FEB", "#FFFFFF", "#DCE8FF"), ("#12A27A", "#FFFFFF", "#D5F3E8"),
           ("#7B3FE4", "#FFFFFF", "#E9DDFF"), ("#E0A100", "#1A1405", "#FFF1C2"))


def pick(seed, cat=""):
    """글 번호로 템플릿 번호(0~4). 이웃한 글은 늘 다르다."""
    return int(seed or 0) % len(NAMES)


def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def draw(kind, path, art, t, seed=0, chip=""):
    """kind = 1~4. 실패하면 None(부르는 쪽이 원래 모양으로 그린다)."""
    from PIL import Image, ImageDraw, ImageFilter
    from . import blog_art as BA
    from . import blog_icons as BI
    S = 1200
    src = Image.open(art).convert("RGB")
    acc, on, soft = ACCENTS[(int(seed) // len(NAMES)) % len(ACCENTS)]
    A, ON, SOFT = _hex(acc), _hex(on), _hex(soft)
    icons = t.get("icons") or []

    def safe(x, f):
        return BA.safe_text(x, f) or x

    def fit(d, text, kind_, size, width, low=40):
        return BA._fit_font(d, safe(text, BA.font(kind_, size)), kind_, size, width, low)

    def cover_crop(w, h, top=0.0):
        k = max(w / src.width, h / src.height)
        im = src.resize((int(src.width * k) + 1, int(src.height * k) + 1), Image.LANCZOS)
        x0 = (im.width - w) // 2
        y0 = int((im.height - h) * top)
        return im.crop((x0, y0, x0 + w, y0 + h))

    def shadow(im, box, r, blur=26, alpha=90, dy=14):
        m = Image.new("L", im.size, 0)
        ImageDraw.Draw(m).rounded_rectangle([box[0], box[1] + dy, box[2], box[3] + dy], radius=r, fill=alpha)
        im.paste(Image.new("RGB", im.size, (0, 0, 0)), (0, 0), m.filter(ImageFilter.GaussianBlur(blur)))

    def icon_row(im, y0, x0, x1, ink, acc_, soft_, lab, lab_stroke=None, sep=None, size=58):
        if not icons:
            return
        n = len(icons)
        cw = (x1 - x0) / n
        d = ImageDraw.Draw(im)
        fl = BA.font("black", 46)
        for i, it in enumerate(icons):
            cx = x0 + cw * i + cw / 2
            ic = BI.render(it["icon"], size, ink, acc_, soft_)
            im.paste(ic, (int(cx - ic.width / 2), int(y0 + 58 - ic.height / 2)), ic)
            name = safe(it["label"], fl)
            f2 = BA._fit_font(d, name, "black", 46, cw - 14, 30)
            d = ImageDraw.Draw(im)
            kw = {"stroke_width": 4, "stroke_fill": lab_stroke} if lab_stroke else {}
            d.text((cx, y0 + 138), name, font=f2, fill=lab, anchor="mt", **kw)
            if sep and i:
                d.line([(x0 + cw * i, y0 + 18), (x0 + cw * i, y0 + 176)], fill=sep, width=2)

    def chip_tag(im, x, y, bg, fg):
        if not chip:
            return
        fc = BA.font("bold", 30)
        c = safe(chip, fc)
        d = ImageDraw.Draw(im)
        w = d.textlength(c, font=fc)
        d.rounded_rectangle([x, y, x + w + 36, y + 52], radius=26, fill=bg)
        d.text((x + 18, y + 26), c, font=fc, fill=fg, anchor="lm")

    IC_H = 200 if icons else 0                                      # 아이콘 줄 높이(그림 + 이름)
    if kind == 1:                                                   # 흰 카드
        im = cover_crop(S, S)
        d = ImageDraw.Draw(im)
        ft = fit(d, t["top"], "black", 50, S - 260, 34) if t.get("top") else None
        fb = fit(d, t["big"], "black", 160 if len(t["big"]) <= 7 else 140, S - 180, 84)
        fs = fit(d, t["sub"], "black", 60, S - 200, 38) if t.get("sub") else None
        h = 48 + (ft.size + 30 + 24 if ft else 0) + fb.size + 18 + (fs.size + 26 if fs else 0) + IC_H + 36
        top_y = S - 44 - h
        box = [44, top_y, S - 44, S - 44]
        shadow(im, box, 44)
        d = ImageDraw.Draw(im)
        d.rounded_rectangle(box, radius=44, fill=(255, 255, 255))
        y = top_y + 48
        if ft:
            tt = safe(t["top"], ft)
            w = d.textlength(tt, font=ft)
            d.rounded_rectangle([S / 2 - w / 2 - 30, y, S / 2 + w / 2 + 30, y + ft.size + 30], radius=(ft.size + 30) // 2, fill=A)
            d.text((S / 2, y + 15), tt, font=ft, fill=ON, anchor="mt")
            y += ft.size + 30 + 24
        big = safe(t["big"], fb)
        bw = d.textlength(big, font=fb)
        d.rounded_rectangle([S / 2 - bw / 2 - 14, y + int(fb.size * 0.58), S / 2 + bw / 2 + 14, y + int(fb.size * 0.96)], radius=12, fill=SOFT)
        d.text((S / 2, y - int(fb.size * 0.04)), big, font=fb, fill=(17, 19, 24), anchor="mt")
        y += fb.size + 18
        if fs:
            d.text((S / 2, y), safe(t["sub"], fs), font=fs, fill=(88, 94, 104), anchor="mt")
            y += fs.size + 26
        icon_row(im, y - 6, 90, S - 90, "#1A1D24", acc, soft, (40, 44, 52), sep=(226, 229, 234))
        chip_tag(im, 56, 56, A, ON)
    elif kind == 2:                                                 # 색 띠
        im = cover_crop(S, S)
        d = ImageDraw.Draw(im)
        ft = fit(d, t["top"], "black", 60, S - 200, 38) if t.get("top") else None
        fb = fit(d, t["big"], "black", 170 if len(t["big"]) <= 7 else 150, S - 140, 86)
        fs = fit(d, t["sub"], "black", 52, S - 300, 34) if t.get("sub") else None
        h = 64 + (ft.size + 14 if ft else 0) + fb.size + 20 + (fs.size + 26 + 26 if fs else 0) + IC_H + 30
        cut = S - h
        m = Image.new("L", (S, S), 0)
        ImageDraw.Draw(m).polygon([(0, cut + 40), (S, cut - 40), (S, S), (0, S)], fill=255)
        sh = m.filter(ImageFilter.GaussianBlur(18)).point(lambda v: int(v * 0.5))
        im.paste(Image.new("RGB", (S, S), (0, 0, 0)), (0, -10), sh)
        im.paste(Image.new("RGB", (S, S), A), (0, 0), m)
        d = ImageDraw.Draw(im)
        y = cut + 64
        if ft:
            d.text((S / 2, y), safe(t["top"], ft), font=ft, fill=ON, anchor="mt")
            y += ft.size + 14
        dark = tuple(max(0, int(c * 0.55)) for c in A)
        d.text((S / 2 + 6, y + 8), safe(t["big"], fb), font=fb, fill=dark, anchor="mt")
        d.text((S / 2, y), safe(t["big"], fb), font=fb, fill=ON, anchor="mt")
        y += fb.size + 20
        if fs:
            sb = safe(t["sub"], fs)
            w = d.textlength(sb, font=fs)
            d.rounded_rectangle([S / 2 - w / 2 - 28, y, S / 2 + w / 2 + 28, y + fs.size + 26], radius=(fs.size + 26) // 2, fill=ON)
            d.text((S / 2, y + 13), sb, font=fs, fill=A, anchor="mt")
            y += fs.size + 26 + 26
        icon_row(im, y - 10, 60, S - 60, acc, "#FFD43B", "#FFFFFF", ON, size=54)
        chip_tag(im, 48, 48, (255, 255, 255), A)
    elif kind == 3:                                                 # 왼쪽 정렬 + 형광펜
        im = cover_crop(S, S, top=0.0)
        g = Image.linear_gradient("L").rotate(90, expand=True).resize((S, S))       # 왼쪽이 어둡게
        im = Image.composite(Image.new("RGB", (S, S), (10, 12, 20)), im, g.point(lambda v: int(min(225, v * 1.0))))
        low = Image.linear_gradient("L").resize((S, S)).point(lambda v: int(max(0, (v - 100) * 1.5)))
        im = Image.composite(Image.new("RGB", (S, S), (10, 12, 20)), im, low)
        d = ImageDraw.Draw(im)
        x = 80
        ft = fit(d, t["top"], "black", 64, S - 260, 40) if t.get("top") else None
        fb = fit(d, t["big"], "black", 176 if len(t["big"]) <= 7 else 156, S - 2 * x - 20, 84)
        fs = fit(d, t["sub"], "black", 64, S - 2 * x, 40) if t.get("sub") else None
        h = (ft.size + 30 if ft else 0) + fb.size + 28 + (fs.size if fs else 0)
        y = S - (IC_H + 70 if icons else 110) - h
        if ft:
            d.rectangle([x, y + 6, x + 12, y + ft.size], fill=A)
            d.text((x + 32, y), safe(t["top"], ft), font=ft, fill=(255, 255, 255), anchor="lt")
            y += ft.size + 30
        big = safe(t["big"], fb)
        bw = d.textlength(big, font=fb)
        d.rectangle([x - 14, y + int(fb.size * 0.52), x + bw + 18, y + int(fb.size * 1.02)], fill=A)
        d.text((x, y - int(fb.size * 0.05)), big, font=fb, fill=(255, 255, 255), anchor="lt", stroke_width=3, stroke_fill=(10, 12, 20))
        y += fb.size + 28
        if fs:
            d.text((x, y), safe(t["sub"], fs), font=fs, fill=(232, 235, 242), anchor="lt")
        icon_row(im, S - IC_H - 40, 60, S - 60, "#0E1018", acc, "#F2F4F8", (255, 255, 255), lab_stroke=(10, 12, 20), sep=(70, 76, 92))
        chip_tag(im, 80, 64, A, ON)
    elif kind == 4:                                                 # 포스터 테두리
        im = Image.new("RGB", (S, S), A)
        pad = 46
        d = ImageDraw.Draw(im)
        ft = fit(d, t["top"], "black", 50, S - 300, 34) if t.get("top") else None
        fb = fit(d, t["big"], "black", 140 if len(t["big"]) <= 7 else 124, S - 2 * pad - 80, 78)
        fs = fit(d, t["sub"], "black", 50, S - 2 * pad - 80, 32) if t.get("sub") else None
        bh = 60 + fb.size + 40 + (fs.size + 20 if fs else 0) + IC_H + 20
        ph_h = S - 2 * pad - 22 - bh
        photo = cover_crop(S - 2 * pad, ph_h)
        m = Image.new("L", photo.size, 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, photo.width - 1, photo.height - 1], radius=30, fill=255)
        im.paste(photo, (pad, pad), m)
        d = ImageDraw.Draw(im)
        box = [pad, pad + ph_h + 22, S - pad, S - pad]
        d.rounded_rectangle(box, radius=30, fill=(255, 255, 255))
        if ft:                                                      # 사진과 상자 사이에 걸친 리본
            tt = safe(t["top"], ft)
            w = d.textlength(tt, font=ft)
            ry = box[1] - (ft.size + 30) // 2 - 6
            d.rounded_rectangle([S / 2 - w / 2 - 34, ry, S / 2 + w / 2 + 34, ry + ft.size + 30], radius=12, fill=(17, 19, 24))
            d.text((S / 2, ry + 15), tt, font=ft, fill=(255, 255, 255), anchor="mt")
        y = box[1] + 60
        big = safe(t["big"], fb)
        bw = d.textlength(big, font=fb)
        d.text((S / 2, y), big, font=fb, fill=(17, 19, 24), anchor="mt")
        uy = y + fb.size + 4
        d.rounded_rectangle([S / 2 - bw / 2, uy, S / 2 + bw / 2, uy + 14], radius=7, fill=(255, 205, 40))
        y = uy + 36
        if fs:
            d.text((S / 2, y), safe(t["sub"], fs), font=fs, fill=(80, 86, 96), anchor="mt")
            y += fs.size + 20
        icon_row(im, y - 8, pad + 40, S - pad - 40, "#12141C", acc, soft, (40, 44, 52), sep=(228, 230, 236), size=50)
        chip_tag(im, pad + 22, pad + 22, (255, 255, 255), A)
    else:
        return None
    im.save(path, "JPEG", quality=92)
    return path
