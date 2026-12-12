"""한장요약 그림(v7.15, 2026-12-10 사용자: "우리도 첨부처럼 글 중간에 한장요약 이미지도 추가하자").

글 하나를 인포그래픽 한 장으로: 머리띠(작은 띠 제목 · 큰 숫자 줄 · 아랫줄 · 캐릭터) → 번호 붙은 칸 3~6개(표 · 확인 목록 · 순서 · 주의) → 맺음 띠.
글자와 숫자는 모두 앱이 그린다(그림 생성기는 한글·숫자를 틀린다). 내용은 글에 이미 있는 값(핵심 표·비교 표·계산 줄·흐름도·체크리스트·주의사항·한 줄 결론)에서만 고른다.
"""
import json
import math
import re

from . import blog_art as BA
from . import blog_render as R

W, K = 1200, 2                       # 결과 너비, 크게 그려 줄이는 배수
INK, LINE = (24, 32, 56), (214, 222, 238)
HOT, BLUE, GOLD = (226, 46, 74), (28, 76, 214), (255, 206, 46)
BANDS = [((40, 92, 214), (226, 236, 255)), ((32, 150, 104), (224, 245, 235)), ((118, 76, 214), (238, 232, 255)),
         ((230, 120, 26), (255, 240, 224)), ((20, 132, 168), (222, 243, 250)), ((200, 60, 96), (253, 230, 236))]
NUM = re.compile(r"(\d[\d,.]*\s*(?:억|만|천)?\s*(?:\d[\d,]*\s*)?(?:원|%p|%|배|개월|년|월|일|시간|분|곳|명|개|회|건|세|kg|km)|\d{1,2}:\d{2}(?:\s*[-~]\s*\d{1,2}:\d{2})?)")


def _f(kind, size):
    """kind: black(제목 글꼴) · bold · regular."""
    return BA.font("black" if kind == "black" else kind, int(size * K))


def _clean0(s, n=60):
    return re.sub(r"\s+", " ", R.plain(str(s or ""))).strip()[:n]


def _num(v):
    """조사 값 그대로 글자로(56.4 → '56.4', 69.0 → '69'). 값을 반올림하거나 바꾸지 않는다."""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def build(nv, keyword="", calc_rows=None, wide=False):
    """글(naver 답)에서 한장요약 내용을 고른다. 칸이 셋보다 적으면 None. wide = fish.audio 에 통째로 맡길 때(칸 글자를 자르지 않는다)."""
    _clean = (lambda s_, n=60: _clean0(s_, n * 3)) if wide else _clean0      # noqa: E731
    th = dict(BA.thumb_of(nv, keyword))
    raw = nv.get("thumb") if isinstance(nv.get("thumb"), dict) else {}
    th.update({k: raw[k] for k in ("top", "big", "sub") if raw.get(k)})      # 대표 그림용 글자 수 제한(14~18자) 없이 원래 글로
    panels = []
    if calc_rows:
        panels.append({"title": "얼마나 달라질까?", "kind": "table", "head": ["경우", "결과"],
                       "rows": [[_clean(r["case"], 26), _clean(r["result"], 36)] for r in calc_rows[:5]]})
    cmp_ = nv.get("compare") or {}
    if cmp_.get("head") and len(cmp_.get("rows") or []) >= 2:
        panels.append({"title": "한눈에 비교", "kind": "table", "head": [_clean(x, 20) for x in cmp_["head"][:4]],
                       "rows": [[_clean(c, 24) for c in r[:4]] for r in cmp_["rows"][:5]]})
    kt = nv.get("key_table") or []
    kt = kt.get("rows") if isinstance(kt, dict) else kt
    if isinstance(kt, list) and len(kt) >= 2 and len(panels) < 2:
        panels.append({"title": "핵심 정리", "kind": "table", "head": ["항목", "내용"],
                       "rows": [[_clean(r[0], 16), _clean(r[1], 30)] for r in kt[:5] if isinstance(r, (list, tuple)) and len(r) >= 2]})
    fl = nv.get("flow") or {}
    if len(fl.get("steps") or []) >= 3:
        panels.append({"title": _clean(fl.get("title") or "이렇게 하면 됩니다", 18), "kind": "steps",
                       "items": [_clean(s.get("title"), 20) for s in fl["steps"][:4] if isinstance(s, dict)]})
    if nv.get("checklist"):
        panels.append({"title": _clean(nv.get("checklist_title") or "확인할 것", 18), "kind": "check", "items": [_clean(x, 34) for x in nv["checklist"][:5]]})
    cau = _clean(nv.get("caution"), 400)
    if cau:
        sents = [x.strip() for x in re.split(r"(?<=[.!?])\s+", cau) if len(x.strip()) > 4][:4]
        panels.append({"title": "꼭 알아둘 점", "kind": "warn", "items": [x[:46] for x in sents]})
    if nv.get("key3") and len(panels) < 6:                 # 핵심 3가지: 제목만으로는 짧으면(낱말 하나) 첫 줄까지 붙인다
        k3 = []
        for x in nv["key3"][:3]:
            if isinstance(x, dict):
                t, pt = _clean(x.get("title"), 20), [_clean(y, 40) for y in (x.get("points") or [])][:1]
                k3.append(f"{t}: {pt[0]}" if pt and len(t) < 10 else t)
        k3 = [x for x in k3 if x]
        panels.append({"title": "핵심 요약", "kind": "check", "items": k3})
    panels = [p for p in panels if p.get("rows") or p.get("items")][:6]
    if len(panels) < 3:                                    # v7.68: 조사 숫자(stats, 요즘 이야기 글)로 칸을 채운다 — 칸이 모자라 한장요약도 대표 삽화도 없이 남던 글
        extra = []                                         # (칸이 이미 셋 이상인 글은 그대로라 예전 그림의 지문이 바뀌지 않는다)
        for st in (nv.get("stats") or [])[:2]:
            if not isinstance(st, dict):
                continue
            unit = str(st.get("unit") or "")
            rows = [[_clean(r[0], 20), _clean(f"{_num(r[1])}{unit}", 16)] for r in (st.get("rows") or [])[:5]
                    if isinstance(r, (list, tuple)) and len(r) >= 2 and str(r[0]).strip()]
            if len(rows) >= 2:
                extra.append({"title": _clean(st.get("title") or "조사 결과", 18), "kind": "table", "head": ["항목", "값"], "rows": rows})
        at = next((i for i, x in enumerate(panels) if x.get("title") == "핵심 요약"), len(panels))
        panels = (panels[:at] + extra + panels[at:])[:6]
    if len(panels) < 3:
        return None
    return {"chip": _clean(th.get("top") or keyword, 22), "big": _clean(th.get("big"), 16), "sub": _clean(th.get("sub"), 26),
            "panels": panels, "foot": _clean(nv.get("one_line"), 60)}


def draw(path, data, mascot=None, accent=None):
    """한장요약 그림을 그려 path 에 저장. 실패하면 None."""
    try:
        from PIL import Image, ImageDraw, ImageFilter
    except Exception:
        return None
    if not data or not _f("bold", 20):
        return None
    S = W * K
    im = Image.new("RGB", (S, 9000), (250, 251, 255))
    d = ImageDraw.Draw(im)
    acc = accent or BLUE

    def tw(t, f):
        return d.textlength(t, font=f)

    def wrap(t, f, width, n=3):
        out, cur = [], ""
        for w in str(t).split(" "):
            nxt = (cur + " " + w).strip()
            if tw(nxt, f) <= width:
                cur = nxt
                continue
            if cur:
                out.append(cur)
            while w and tw(w, f) > width:                # 한 낱말이 줄보다 길면 글자 단위로
                k = len(w)
                while k > 1 and tw(w[:k], f) > width:
                    k -= 1
                out.append(w[:k])
                w = w[k:]
            cur = w
        if cur:
            out.append(cur)
        if len(out) > n:
            out = out[:n]
            out[-1] = out[-1][:-1] + "…"
        return out

    def rich(dd, x, y, t, f, fb, color, hot, width, n=3, lh=1.42):
        """숫자·금액은 굵게·강조색으로. 줄을 나눠 그리고 아래 끝 y 를 돌려준다."""
        for ln in wrap(t, fb, width, n):
            cx = x
            for part in NUM.split(ln):
                if not part:
                    continue
                is_n = bool(NUM.fullmatch(part))
                ff = fb if is_n else f
                dd.text((cx, y), part, font=ff, fill=hot if is_n else color)
                cx += tw(part, ff)
            y += int(f.size * lh)
        return y

    # ---- 머리띠 ----
    x0 = 56 * K
    m = None
    if mascot:
        try:
            m = Image.open(mascot).convert("RGBA")
            mh = 360 * K
            m = m.resize((int(m.width * mh / m.height), mh), Image.LANCZOS)
        except Exception:
            m = None
    textw = S - x0 * 2 - (m.width + 10 * K if m else 0)
    fc = _f("black", 32)
    sf = lambda t: (BA.safe_text(re.sub(r"\s*·\s*", ", ", t), _f("black", 40)) or t) if t else ""      # noqa: E731  제목 글꼴에 없는 글자(가운뎃점 등)는 바꿔 쓴다
    chip, big, sub = sf(data.get("chip") or ""), sf(data.get("big") or ""), sf(data.get("sub") or "")
    fbig = _f("black", 100)
    while fbig.size > 56 * K and tw(big, fbig) * 1.06 > textw:
        fbig = _f("black", fbig.size / K - 4)
    fs = _f("black", 52)
    while sub and fs.size > 30 * K and tw(sub, fs) > textw:
        fs = _f("black", fs.size / K - 3)
    need = 46 * K + (fc.size + 50 * K if chip else 0) + int(fbig.size * 1.3) + (int(fs.size * 1.3) if sub else 0) + 40 * K
    hh = max(need, (m.height + 30 * K) if m else 0)
    top = Image.new("RGB", (S, hh), (234, 242, 255))
    g = Image.linear_gradient("L").rotate(90).resize((S, hh))
    im.paste(Image.composite(Image.new("RGB", (S, hh), (212, 228, 255)), top, g), (0, 0))
    d = ImageDraw.Draw(im)
    for i in range(14):                               # 빛살
        a = -0.9 + i * 0.13
        d.line([(int(S * 0.84), int(hh * 0.55)), (int(S * 0.84 + math.cos(a) * S), int(hh * 0.55 + math.sin(a) * S))], fill=(224, 237, 255), width=26 * K)
    y = 46 * K
    if chip:
        w = tw(chip, fc)
        d.rounded_rectangle([x0, y, x0 + w + 56 * K, y + fc.size + 26 * K], radius=40 * K, fill=(18, 36, 86))
        d.text((x0 + 28 * K, y + 11 * K), chip, font=fc, fill=(255, 255, 255))
        y += fc.size + 50 * K
    cx = x0
    for part in NUM.split(big):                        # 큰 줄: 숫자는 조금 더 크게, 강조색
        if not part:
            continue
        is_n = bool(NUM.fullmatch(part))
        ff = _f("black", fbig.size / K * (1.06 if is_n else 1.0))
        dy = fbig.size - ff.size
        d.text((cx + 4 * K, y + 6 * K + dy), part, font=ff, fill=(10, 20, 60))
        d.text((cx, y + dy), part, font=ff, fill=acc if is_n else INK)
        cx += tw(part, ff)
    y += int(fbig.size * 1.3)
    if sub:
        cx = x0
        for part in NUM.split(sub):
            if not part:
                continue
            is_n = bool(NUM.fullmatch(part))
            if is_n:
                d.rectangle([cx, y + int(fs.size * 0.72), cx + tw(part, fs), y + int(fs.size * 1.02)], fill=GOLD)
            d.text((cx, y), part, font=fs, fill=HOT if is_n else INK)
            cx += tw(part, fs)
    if m:                                              # 캐릭터(오른쪽 아래에 붙여)
        sh = Image.new("RGBA", m.size, (0, 0, 0, 0))
        sh.putalpha(m.split()[3].point(lambda v: int(v * 0.25)))
        sh = sh.filter(ImageFilter.GaussianBlur(14 * K))
        mx = S - m.width - 40 * K
        im.paste((40, 60, 120), (mx + 12 * K, hh - m.height + 10 * K), sh)
        im.paste(m, (mx, hh - m.height), m)
    d = ImageDraw.Draw(im)

    # ---- 칸 ----
    y = hh + 34 * K
    gap, pad = 26 * K, 34 * K
    cw = (S - x0 * 2 - gap) // 2
    fh, fb, fr = _f("black", 38), _f("bold", 29), _f("regular", 29)
    lt = int(fb.size * 1.32)

    def colws(p, inner):
        """표 칸 너비: 글이 긴 칸에 더 주되 칸마다 최소 22%."""
        n = len(p["head"])
        cell = lambda r, ci: str(r[ci]) if ci < len(r) else ""      # noqa: E731
        want = [max(tw(cell(r, ci), fb) for r in [p["head"]] + p["rows"]) + 30 * K for ci in range(n)]
        # 숫자 칸(금액·비율)은 한 줄에 다 들어가게 바닥을 두고, 나머지는 글 길이에 비례(칸마다 최소 18%, 3칸 이상이면 첫 칸 최대 30%)
        floor = [max([tw(cell(r, ci), fb) + 30 * K for r in p["rows"] if NUM.fullmatch(cell(r, ci).strip() or "x")] or [0]) for ci in range(n)]
        tot = sum(want) or 1
        ws = [max(f, inner * 0.18, inner * w / tot) for w, f in zip(want, floor)]
        if n >= 3:
            ws[0] = min(ws[0], inner * 0.30)
        k = inner / sum(ws)
        return [x * k for x in ws]

    def panel_h(p, w):
        inner = w - pad * 2
        h = 104 * K
        if p["kind"] == "table":
            cws = colws(p, inner)
            for r in [p["head"]] + p["rows"]:
                h += max(len(wrap(str(c), fb, cws[ci] - 24 * K, 2)) for ci, c in enumerate(r)) * lt + 26 * K
        elif p["kind"] == "steps":
            for it in p["items"]:
                h += len(wrap(it, fb, inner - 80 * K, 2)) * lt + 40 * K
        else:
            for it in p["items"]:
                h += len(wrap(it, fb, inner - 64 * K, 2)) * int(fb.size * 1.42) + 16 * K
        return h + pad

    def panel(p, i, x, y, w, h):
        band, soft = BANDS[i % len(BANDS)]
        sh = Image.new("L", (w + 60 * K, h + 60 * K), 0)
        ImageDraw.Draw(sh).rounded_rectangle([30 * K, 36 * K, w + 30 * K, h + 30 * K], radius=30 * K, fill=60)
        im.paste((30, 40, 80), (x - 30 * K, y - 30 * K), sh.filter(ImageFilter.GaussianBlur(14 * K)))
        dd = ImageDraw.Draw(im)
        dd.rounded_rectangle([x, y, x + w, y + h], radius=30 * K, fill=(255, 255, 255), outline=soft, width=4 * K)
        dd.rounded_rectangle([x, y, x + w, y + 84 * K], radius=30 * K, fill=band)
        dd.rectangle([x, y + 50 * K, x + w, y + 84 * K], fill=band)
        dd.ellipse([x + 22 * K, y + 14 * K, x + 78 * K, y + 70 * K], fill=(255, 255, 255))
        dd.text((x + 50 * K, y + 43 * K), str(i + 1), font=_f("black", 34), fill=band, anchor="mm")
        t, ft = sf(p["title"]), fh
        while ft.size > 26 * K and tw(t, ft) > w - 120 * K:
            ft = _f("black", ft.size / K - 2)
        dd.text((x + 96 * K, y + 42 * K), t, font=ft, fill=(255, 255, 255), anchor="lm")
        inner, ix, cy = w - pad * 2, x + pad, y + 104 * K
        if p["kind"] == "table":
            cws, t0 = colws(p, inner), cy
            for ri, r in enumerate([p["head"]] + p["rows"]):
                rh = max(len(wrap(str(c), fb, cws[ci] - 24 * K, 2)) for ci, c in enumerate(r)) * lt + 26 * K
                dd.rectangle([ix, cy, ix + inner, cy + rh], fill=soft if ri == 0 else ((248, 250, 255) if ri % 2 == 0 else (255, 255, 255)))
                for ci, c in enumerate(r):
                    tx, yy = ix + sum(cws[:ci]) + 12 * K, cy + 13 * K
                    for ln in wrap(str(c), fb, cws[ci] - 24 * K, 2):
                        isn = bool(NUM.search(ln)) and ri > 0 and ci > 0
                        dd.text((tx, yy), ln, font=fb if (ri == 0 or ci == 0 or isn) else fr,
                                fill=band if ri == 0 else (HOT if isn and ci == len(r) - 1 else (acc if isn else INK)))
                        yy += lt
                dd.line([ix, cy + rh, ix + inner, cy + rh], fill=LINE, width=2 * K)
                cy += rh
            dd.rectangle([ix, t0, ix + inner, cy], outline=LINE, width=2 * K)
        elif p["kind"] == "steps":                     # 순서: 번호 동그라미를 세로 줄로 잇는다
            n = len(p["items"])
            for si, it in enumerate(p["items"]):
                ls = wrap(it, fb, inner - 80 * K, 2)
                rh = len(ls) * lt + 40 * K
                cxm = ix + 24 * K
                if si < n - 1:
                    dd.line([cxm, cy + 30 * K, cxm, cy + rh + 20 * K], fill=soft, width=6 * K)
                dd.ellipse([cxm - 22 * K, cy + 4 * K, cxm + 22 * K, cy + 48 * K], fill=band)
                dd.text((cxm, cy + 26 * K), str(si + 1), font=_f("black", 24), fill=(255, 255, 255), anchor="mm")
                yy = cy + 8 * K
                for ln in ls:
                    dd.text((ix + 70 * K, yy), ln, font=fb, fill=INK)
                    yy += lt
                cy += rh
        else:
            for it in p["items"]:
                if p["kind"] == "warn":
                    dd.polygon([(ix + 20 * K, cy + 4 * K), (ix + 40 * K, cy + 38 * K), (ix, cy + 38 * K)], fill=(255, 196, 40))
                    dd.text((ix + 20 * K, cy + 25 * K), "!", font=_f("black", 22), fill=INK, anchor="mm")
                else:
                    dd.rounded_rectangle([ix, cy + 4 * K, ix + 38 * K, cy + 42 * K], radius=9 * K, fill=band)
                    dd.line([(ix + 9 * K, cy + 23 * K), (ix + 17 * K, cy + 32 * K), (ix + 30 * K, cy + 14 * K)], fill=(255, 255, 255), width=5 * K)
                cy = rich(dd, ix + 58 * K, cy, it, fr, fb, INK, HOT, inner - 64 * K, 2) + 16 * K

    ps, i = data["panels"], 0
    wide = lambda p: p["kind"] == "table" and len(p["head"]) >= 3      # noqa: E731  칸이 셋 이상인 표는 한 줄을 다 쓴다
    while i < len(ps):
        if i + 1 < len(ps) and not wide(ps[i]) and not wide(ps[i + 1]):
            h = max(panel_h(ps[i], cw), panel_h(ps[i + 1], cw))
            panel(ps[i], i, x0, y, cw, h)
            panel(ps[i + 1], i + 1, x0 + cw + gap, y, cw, h)
            i += 2
        else:
            w = S - x0 * 2
            h = panel_h(ps[i], w)
            panel(ps[i], i, x0, y, w, h)
            i += 1
        y += h + gap
    d = ImageDraw.Draw(im)
    foot = data.get("foot") or ""
    if foot:                                           # 맺음 띠: 전구 + 한 줄 결론
        ffb, ffr = _f("bold", 34), _f("regular", 34)
        ls = wrap(foot, ffb, S - x0 * 2 - 200 * K, 2)
        fhh = len(ls) * int(ffb.size * 1.4) + 60 * K
        d.rounded_rectangle([x0, y, S - x0, y + fhh], radius=min(fhh // 2, 80 * K), fill=(230, 239, 255), outline=(190, 210, 245), width=3 * K)
        bx, by = x0 + 70 * K, y + fhh // 2
        d.ellipse([bx - 30 * K, by - 38 * K, bx + 30 * K, by + 18 * K], fill=GOLD)
        d.rectangle([bx - 14 * K, by + 18 * K, bx + 14 * K, by + 38 * K], fill=(120, 130, 160))
        rich(d, x0 + 140 * K, y + 30 * K, foot, ffr, ffb, INK, acc, S - x0 * 2 - 200 * K, 2, 1.4)
        y += fhh + 30 * K
    y += 20 * K
    out = im.crop((0, 0, S, y)).resize((W, y // K), Image.LANCZOS)
    out.save(path, "PNG")
    return path


# ---------- fish.audio 에 통째로 맡기는 한장요약(v7.27, 2026-12-11 사용자: "이거 이미지 통째로 fish오디오에 요청해서 받아오라니깐, 폰트 이쁘게 해서") ----------
# 요청문은 앱이 만든다(글자는 따옴표 안 그대로). 그린 그림의 글자가 요청과 한 글자라도 다르면 쓰지 않는다(작성 작업이 확대해 맞춰 보고, 사람이 승인 전에 본다).
PANEL_COLORS = ["코발트 블루", "짙은 녹색", "보라", "주황", "청록", "남색"]


def texts(data):
    """그림에 들어가야 하는 글자 전부(맞춰 보기용)."""
    out = [data["chip"], data["big"], data["sub"]]
    for p in data["panels"]:
        out.append(p["title"])
        if p["kind"] == "table":
            out += [x for x in p["head"]] + [c for r in p["rows"] for c in r]
        else:
            out += list(p["items"])
    out.append(data.get("foot") or "")
    return [x for x in dict.fromkeys(str(x).strip() for x in out) if x]


# fish.audio 한장요약 템플릿 다섯 가지(v7.43, 사용자: "한장요약 템플릿도 5종 정도 관리해 줘"). 글 번호로 돌아가며 고른다(`sheet_style`).
# 글자 규칙(따옴표 안 그대로, 다른 글자 없음, 인물·상표·간판·국기 없음)은 모든 템플릿에 똑같이 붙는다.
SHEET_STYLES = [
    dict(name="매거진", look="고급 매거진·카드뉴스 스타일, 흰 바탕, 둥근 모서리 카드, 은은한 그림자, 넉넉한 여백",
         title="아주 굵고 둥근 고딕(지마켓 산스 Bold 느낌)", label="남색 알약 라벨", head="머리띠",
         panels=["코발트 블루", "짙은 녹색", "보라", "주황", "청록", "남색"], foot="노란 띠에 전구 아이콘과 한 줄"),
    dict(name="다크 네온", look="짙은 남색에서 검정으로 이어지는 그러데이션 바탕, 반투명 유리 카드(글래스모피즘), 카드 테두리에 은은한 형광 빛, 글자는 흰색",
         title="아주 굵은 고딕(흰색, 형광 그림자)", label="형광 민트 테두리 알약 라벨", head="형광 제목 줄",
         panels=["형광 민트", "라임", "하늘", "분홍", "노랑", "보라"], foot="빛나는 가는 띠에 전구 아이콘과 한 줄"),
    dict(name="파스텔 노트", look="크림색 종이 질감 바탕, 마스킹테이프로 붙인 파스텔 메모지 카드, 손그림 별·화살표 낙서, 따뜻하고 귀여운 분위기",
         title="둥글고 귀여운 굵은 고딕", label="연분홍 마스킹테이프 라벨", head="파스텔 메모지 머리",
         panels=["연분홍", "하늘", "연두", "라벤더", "살구", "민트"], foot="연노랑 메모지에 전구 낙서와 한 줄"),
    dict(name="굵은 에디토리얼", look="흰 바탕, 검정 굵은 테두리의 각진 카드, 평면 색면, 노랑과 검정의 강한 대비, 큼직한 번호, 포스터 같은 느낌",
         title="아주 두껍고 각진 고딕", label="검정 바탕에 노란 글자 라벨", head="굵은 색면 머리",
         panels=["노랑", "검정", "빨강", "노랑", "검정", "빨강"], foot="검정 띠에 노란 글자 한 줄"),
    dict(name="미니멀", look="아주 옅은 회색 바탕, 강조색은 청록 한 가지, 가는 선과 얇은 선 아이콘, 그림자 없이 여백과 가는 구분선으로 나눈 깔끔한 인포그래픽",
         title="굵고 단정한 고딕", label="청록 글자에 밑줄 라벨", head="가는 청록 제목 줄",
         panels=["청록", "짙은 청록", "청록", "짙은 청록", "청록", "짙은 청록"], foot="가는 청록 선 위에 한 줄"),
]


def sheet_style(seed):
    """글 번호로 한장요약 템플릿 번호(0~4). 대표 그림 템플릿과는 두 칸 어긋나게 돈다."""
    return (int(seed or 0) + 2) % len(SHEET_STYLES)


def fish_prompt(data, subject="", style=0):
    q = lambda x: "'" + str(x).replace("'", "’") + "'"      # noqa: E731
    st = SHEET_STYLES[int(style or 0) % len(SHEET_STYLES)]
    lines = [f"세로형 한국어 인포그래픽 한 장(블로그용 '한장요약' 카드). {st['look']}. "
             "글자는 아래 따옴표 안의 한국어를 한 글자도 바꾸지 말고 정확히 그대로 쓰고(맞춤법을 고치거나 줄이지 않는다), 그 밖의 글자·숫자·로고·워터마크는 넣지 않는다. "
             f"제목은 {st['title']}, 본문은 깔끔하고 읽기 쉬운 고딕(프리텐다드 느낌), 금액·시간·숫자는 굵게 강조. 실존 인물·상표·가게 간판·국기는 그리지 않는다.",
             f"[맨 위 제목 띠] 그림 높이의 맨 위 약 {round(HEAD * 100)}%를 가로 끝에서 끝까지 쓰는 제목 띠 한 덩어리. 왼쪽에 {st['label']} {q(data['chip'])}, 그 아래 아주 큰 제목 {q(data['big'])}, 그 아래 부제 {q(data['sub'])}."
             + (f" 오른쪽에 주제({subject})를 보여 주는 크고 먹음직스럽거나 또렷한 그림 하나(글자 없음, 템플릿 분위기에 맞게)." if subject else " 오른쪽에 주제를 보여 주는 또렷한 그림 하나(글자 없음).")
             + " 이 제목 띠만 따로 잘라 블로그 대표 이미지로 쓴다: 띠 안의 글자와 그림이 띠 밖으로 넘치거나 잘리지 않게 하고, 띠 아래에는 빈 줄을 조금 둔 뒤 첫 카드를 시작해 띠가 끝나는 곳이 또렷이 보이게 한다."]
    for i, p in enumerate(data["panels"]):
        no = "①②③④⑤⑥"[i]
        head = f"[{i + 1}번 카드: {st['panels'][i % 6]} {st['head']} {q(no + ' ' + p['title'])}]"
        if p["kind"] == "table":
            lines.append(head + f" {len(p['head'])}열 표, 머리줄 " + " / ".join(q(x) for x in p["head"]) + ".")
            lines += ["- " + " / ".join(q(c) for c in r) for r in p["rows"]]
        elif p["kind"] == "steps":
            lines.append(head + " 번호 동그라미로 이은 순서: " + ", ".join(q(x) for x in p["items"]))
        elif p["kind"] == "warn":
            lines.append(head + " 주의 아이콘과 함께 목록: " + ", ".join(q(x) for x in p["items"]))
        else:
            lines.append(head + " 체크 표시 목록: " + ", ".join(q(x) for x in p["items"]))
    if data.get("foot"):
        lines.append(f"[맨 아래] {st['foot']} {q(data['foot'])}")
    lines.append("카드가 둘씩 나란히 놓일 수 있으면 나란히, 표가 넓으면 한 줄 전체를 쓴다.")
    return "\n".join(lines)


# ---------- 제목 띠를 잘라 대표 이미지로(v7.60, 2026-12-12 사용자: "글 하나에 이미지 두 개를 fish.audio에 요청하지 말고 한장요약 하나만 요청해서,
# 대표 이미지는 한장요약 상단 타이틀 이미지를 활용해서 구성") ----------
HEAD = 0.28                  # 요청문에 적는 제목 띠 높이, 끝나는 곳을 못 찾았을 때의 자리
HEAD_LO, HEAD_HI = 0.12, 0.6  # 받는 범위


def head_cut(im):
    """한장요약 그림에서 제목 띠가 끝나는 높이(그림 높이에 대한 비율)와 찾았는지. 첫 카드의 윗변처럼 가로로 길게 이어진 경계를 찾는다.
    실제 그림 10장으로 맞춰 봤을 때 7장쯤 맞았다 — 그리는 쪽이 눈으로 잰 값(head)을 주면 그 값을 쓰고, 이것은 그 값이 없을 때만 쓴다."""
    from PIL import ImageChops
    g = im.convert("L").resize((400, max(80, round(im.height * 400 / im.width))))
    w, h = g.size
    px = g.tobytes()
    dv = ImageChops.difference(g.crop((0, 0, w, h - 1)), g.crop((0, 1, w, h))).tobytes()
    frac = [sum(1 for x in dv[y * w:(y + 1) * w] if x > 22) / w for y in range(h - 1)]
    hit = next((y for y in range(int(h * 0.2), int(h * 0.36)) if frac[y] >= 0.5), None)
    if hit is None:
        return HEAD - 0.02, False

    def calm(y):                              # 줄 안의 밝기가 고르면 빈 바탕(띠와 카드 사이)
        row = px[y * w:(y + 1) * w]
        m = sum(row) / w
        return (sum((x - m) ** 2 for x in row) / w) ** 0.5 < 14

    top = hit
    while top > hit - int(h * 0.035) and top > 0 and calm(top - 1):
        top -= 1
    return round(((top + hit) / 2 if top < hit else hit - 1) / h, 4), True


def head_cover(path, sheet, head, t=None, seed=0):
    """대표 이미지: 한장요약의 제목 띠(위에서 head 비율까지)를 폭 1200으로 맞추고, 아이콘 줄(있으면)을 앱이 그려 아래에 붙인다. 실패하면 None."""
    from PIL import Image, ImageDraw, ImageFilter, ImageStat
    from . import blog_art as BA
    from . import blog_icons as BI
    src = Image.open(sheet).convert("RGB")
    head = max(HEAD_LO, min(HEAD_HI, float(head or HEAD)))
    band = src.crop((0, 0, src.width, max(40, round(src.height * head))))
    S = 1200
    if band.width != S:
        band = band.resize((S, round(band.height * S / band.width)), Image.LANCZOS)
        if src.width < S:                     # 1K 그림을 키웠으면 살짝 또렷하게
            band = band.filter(ImageFilter.UnsharpMask(radius=1.4, percent=60, threshold=2))
    icons = (t or {}).get("icons") or []
    if not icons or not BA.font("black", 40):
        band.save(path, "JPEG", quality=92)
        return path
    edge = tuple(int(v) for v in ImageStat.Stat(band.crop((0, band.height - 14, S, band.height))).mean)      # 띠 아랫변의 색에 맞춘다
    dark = (edge[0] * 299 + edge[1] * 587 + edge[2] * 114) / 1000 < 140
    bg = tuple(max(0, int(c * 0.82)) for c in edge) if dark else (255, 255, 255)
    ink, lab, soft, sep = ("#0E1018", (255, 255, 255), "#F2F4F8", tuple(min(255, c + 46) for c in bg)) if dark else ("#12141C", (34, 38, 46), "#EEF1F5", (226, 229, 234))
    from .blog_thumbs import ACCENTS, NAMES
    acc = ACCENTS[(int(seed) // len(NAMES)) % len(ACCENTS)][0]
    IC_H = 196
    im = Image.new("RGB", (S, band.height + IC_H), bg)
    im.paste(band, (0, 0))
    d = ImageDraw.Draw(im)
    x0, x1, y0 = 70, S - 70, band.height + 14
    cw = (x1 - x0) / len(icons)
    for i, it in enumerate(icons):
        cx = x0 + cw * i + cw / 2
        ic = BI.render(it["icon"], 46, ink, acc, soft)
        im.paste(ic, (int(cx - ic.width / 2), int(y0 + 56 - ic.height / 2)), ic)
        name = BA.safe_text(it["label"], BA.font("black", 40)) or it["label"]
        f2 = BA._fit_font(d, name, "black", 40, cw - 14, 28)
        d = ImageDraw.Draw(im)
        d.text((cx, y0 + 122), name, font=f2, fill=lab, anchor="mt")
        if i:
            d.line([(x0 + cw * i, y0 + 22), (x0 + cw * i, y0 + 156)], fill=sep, width=2)
    im.save(path, "JPEG", quality=92)
    return path


def data_key(data):
    import hashlib
    return hashlib.sha1(json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]
