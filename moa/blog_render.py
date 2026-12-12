"""블로그 앱: 글 내용(JSON) → 발행용 HTML, 네이버판 붙여넣기 글, 채널별 짧은 문구(v5.74).
원본 HTML은 블로그 테마와 부딪히지 않게 인라인 스타일만 쓴다. 모든 글은 이스케이프한 뒤 **굵게**만 살린다."""
import json
import re
from html import escape

INK, MUTED, LINE, PANEL, ACCENT = "#1d2a36", "#5d6b78", "#dbe2e9", "#f2f6f9", "#0b6e79"
WARN_BG, WARN_LINE = "#fff7e8", "#efd6a6"
STEP_HINT = re.compile(r"방법|순서|단계|절차|하는 법")
DISCLOSURE = "이 글은 작성일 기준 내용입니다. 최신 내용은 공식 안내를 함께 확인하세요."   # AI 표기는 의무가 아니라 뺐다(사용자 결정 2026-12-07)


HL = ("#FFF5B1", "#E3FDC8")                    # 형광펜 두 색(노랑·연두)을 번갈아 쓴다


def t(text):
    """글자 → HTML. **굵게**, ==형광펜==(v6.12)."""
    s = re.sub(r"==(.+?)==", lambda m: f'<span style="background-color:{HL[len(m.group(1)) % 2]}">{m.group(1)}</span>', escape(text or ""))
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)


def plain(text):
    return re.sub(r"\*\*(.+?)\*\*|==(.+?)==", lambda m: m.group(1) or m.group(2), text or "")


def as_of_sentence(as_of, n_off, n_other):
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})", as_of or "")
    when = f"{int(m[1])}년 {int(m[2])}월 {int(m[3])}일 {int(m[4])}시 {m[5]}분" if m else (as_of or "")
    parts = [p for p in (f"공식 자료 {n_off}건" if n_off else "", f"보도 {n_other}건" if n_other else "") if p]
    return f"{when} 기준으로 {'과 '.join(parts) if parts else '공개 자료'}을 확인해 정리했습니다."


def sources_of(research):
    seen, out = set(), []
    for f in research.get("facts", []):
        if f["source_url"] in seen:
            continue
        seen.add(f["source_url"])
        out.append({"url": f["source_url"], "name": f["source_name"], "official": f.get("official", False)})
    return sorted(out, key=lambda s: not s["official"])


def plain_text(c):
    """검수용 전체 텍스트(표·FAQ 포함)."""
    parts = [c.get("title", ""), *c.get("bottom_line", [])]
    parts += [" ".join(r) for r in c.get("key_table", [])]
    for s in c.get("sections", []):
        parts += [s["heading"], *s["paragraphs"], *s["bullets"]]
    for f in c.get("faq", []):
        parts += [f["q"], f["a"]]
    parts.append(c.get("caution", ""))
    return "\n".join(p for p in parts if p)


def body_text(c):
    """분량 측정용(표·FAQ 제외)."""
    parts = list(c.get("bottom_line", []))
    for s in c.get("sections", []):
        parts += s["paragraphs"] + s["bullets"]
    parts.append(c.get("caution", ""))
    return "\n".join(parts)


def html(c, research, links=None, jsonld=True):
    srcs = sources_of(research)
    n_off = sum(1 for s in srcs if s["official"])
    h = [f'<div style="color:{INK};line-height:1.8;font-size:16px;word-break:keep-all;">',
         f'<p style="margin:0 0 18px;color:{MUTED};font-size:14px;">{escape(as_of_sentence(research.get("as_of", ""), n_off, len(srcs) - n_off))}</p>']
    if c.get("bottom_line"):
        h.append(f'<div style="background:{PANEL};border:1px solid {LINE};border-radius:12px;padding:18px 20px;margin:0 0 28px;">'
                 f'<p style="margin:0 0 8px;font-weight:700;color:{ACCENT};font-size:15px;">결론부터</p><ul style="margin:0;padding-left:20px;">'
                 + "".join(f'<li style="margin:4px 0;">{t(b)}</li>' for b in c["bottom_line"]) + "</ul></div>")
    if c.get("key_table"):
        h.append('<table style="width:100%;border-collapse:collapse;margin:0 0 32px;font-size:15px;">' + "".join(
            f'<tr><th scope="row" style="text-align:left;vertical-align:top;width:32%;padding:10px 12px;background:{PANEL};border:1px solid {LINE};font-weight:600;">{t(k)}</th>'
            f'<td style="padding:10px 12px;border:1px solid {LINE};">{t(v)}</td></tr>' for k, v in c["key_table"]) + "</table>")
    h2 = f'font-size:21px;line-height:1.4;margin:36px 0 12px;padding-bottom:8px;border-bottom:2px solid {INK};'
    for s in c.get("sections", []):
        h.append(f'<h2 style="{h2}">{t(s["heading"])}</h2>')
        h += [f'<p style="margin:0 0 14px;">{t(p)}</p>' for p in s["paragraphs"]]
        if s["bullets"]:
            tag = "ol" if STEP_HINT.search(s["heading"]) else "ul"
            h.append(f'<{tag} style="margin:0 0 16px;padding-left:22px;">' + "".join(f'<li style="margin:6px 0;">{t(b)}</li>' for b in s["bullets"]) + f"</{tag}>")
    if c.get("caution"):
        h.append(f'<div style="background:{WARN_BG};border:1px solid {WARN_LINE};border-radius:12px;padding:16px 20px;margin:32px 0;">'
                 f'<p style="margin:0 0 6px;font-weight:700;">확인이 필요한 부분</p><p style="margin:0;">{t(c["caution"])}</p></div>')
    if c.get("faq"):
        h.append(f'<h2 style="{h2}">자주 묻는 질문</h2>' + "".join(
            f'<h3 style="font-size:17px;margin:20px 0 6px;">Q. {t(f["q"])}</h3><p style="margin:0 0 10px;">{t(f["a"])}</p>' for f in c["faq"]))
    if links:
        h.append(f'<div style="border-top:1px solid {LINE};margin:36px 0 0;padding-top:16px;"><p style="margin:0 0 8px;font-weight:700;">함께 보면 좋은 페이지</p>'
                 '<ul style="margin:0;padding-left:20px;">' + "".join(f'<li style="margin:4px 0;"><a href="{escape(l["url"])}">{escape(l["title"])}</a></li>' for l in links) + "</ul></div>")
    if srcs:
        h.append(f'<div style="border-top:1px solid {LINE};margin:28px 0 0;padding-top:16px;font-size:14px;"><p style="margin:0 0 8px;font-weight:700;">출처</p><ol style="margin:0;padding-left:20px;">'
                 + "".join(f'<li style="margin:4px 0;word-break:break-all;"><a href="{escape(s["url"])}" rel="nofollow noopener" target="_blank">{escape(s["name"])}</a>'
                           + (f' <span style="color:{ACCENT};font-weight:600;">(공식)</span>' if s["official"] else "") + "</li>" for s in srcs) + "</ol></div>")
    h.append(f'<p style="margin:24px 0 0;color:{MUTED};font-size:13px;">{escape(DISCLOSURE)}</p></div>')
    if jsonld:
        graph = [{"@type": "Article", "headline": c["title"][:110], "description": c.get("meta_description", ""),
                  "dateModified": (research.get("as_of") or "").replace(" ", "T"), "inLanguage": "ko-KR"}]
        if c.get("faq"):
            graph.append({"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": f["q"],
                          "acceptedAnswer": {"@type": "Answer", "text": f["a"]}} for f in c["faq"]]})
        h.append('<script type="application/ld+json">' + json.dumps({"@context": "https://schema.org", "@graph": graph},
                                                                   ensure_ascii=False).replace("</", "<\\/") + "</script>")
    return "\n".join(h)


def document(title, body, desc=""):
    """로컬 발행(테스트 저장)용 완전한 HTML 문서."""
    return (f'<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{escape(title)}</title><meta name="description" content="{escape(desc)}"><style>body{{margin:0;background:#fff;'
            f'font-family:-apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Malgun Gothic",sans-serif}}main{{max-width:720px;margin:0 auto;'
            f'padding:28px 20px 64px}}h1{{font-size:28px;line-height:1.35;margin:0 0 14px;color:{INK};word-break:keep-all}}a{{color:{ACCENT}}}</style>'
            f'</head><body><main><h1>{escape(title)}</h1>\n{body}\n</main></body></html>')


# ---------- 네이버판: 스마트에디터에 붙여 넣을 글(서식 있는 HTML + 글자만) ----------
# 네이버 글쓰기(스마트에디터)는 붙여 넣을 때 h3·문단 간격을 버리고 글자 크기·색·굵기·빈 줄만 남긴다(2026-12-07 실제 발행 화면).
# 그래서 소제목은 큰 글자+색, 구역 사이는 빈 줄, 본문은 16px로 직접 준다.
_NV_GAP = "<p><br></p>"
NV_FONT = "'나눔스퀘어',NanumSquare,nanumsquare,sans-serif"      # 스마트에디터의 '나눔스퀘어'(2026-12-07 사용자가 고른 글꼴)


def hl_sections(n):
    """형광펜 표시가 하나도 없는 글(예전 글)은 구역마다 첫 문장(그 구역의 결론)에 형광펜을 긋는다. 표시가 있으면 그대로."""
    secs = n.get("sections", [])
    if any("==" in str(x) for s in secs for x in s.get("lines", [])):
        return secs
    out = []
    for s in secs:
        lines = [str(x) for x in s.get("lines", [])]
        if lines and not re.match(r"\s*(-|\d+\.)\s", lines[0]) and 8 <= len(lines[0]) <= 110:
            lines = ["==" + lines[0].replace("**", "") + "=="] + lines[1:]
        out.append(dict(s, lines=lines))
    return out


# 계산 줄(v7.07): '- 경우: 식 = 결과' 또는 '- 경우: 값' 줄을 읽어 계산 카드로 모은다(사용자: "가독성이 너무 떨어진다, 한눈에 들어오게")
_AMT = r"(?:\d[\d,.]*\s*(?:억|만|천)\s*)*(?:\d[\d,.]*\s*)?(?:원|%p|%|배|개월|년|일|시간|명|곳)"


def calc_row(x):
    """계산 줄이면 {"case","formula","result","note"}, 아니면 None. formula 가 빈 줄은 값만 있는 줄(혼자서는 카드가 되지 않는다)."""
    s = plain(str(x)).strip()
    m = re.match(r"^[-•]\s*(.{2,40}?)\s*:\s*(.+)$", s)
    if not m:
        return None
    case, rest = m.group(1).strip(), m.group(2).strip()
    eq = re.split(r"\s*(?<![=<>!])=(?!=)\s*", rest, maxsplit=1)
    if len(eq) == 2:
        mm = re.match(r"^(" + _AMT + r")\s*(.*)$", eq[1])
        if not mm or not re.search(r"\d", eq[0]):
            return None
        note = re.sub(r"^(이|가|을|를|은|는|만큼|의)\s*", "", mm.group(2)).strip(" .")
        return {"case": case, "formula": eq[0].strip(), "result": mm.group(1).strip(), "note": note[:24]}
    if len(rest) <= 40 and re.search(_AMT, rest):
        return {"case": case, "formula": "", "result": rest.rstrip("."), "note": ""}
    return None


def calc_runs(lines):
    """줄 목록에서 계산 카드로 그릴 묶음: [(시작, 끝(포함 안 함), 줄들)]. 이어진 계산 줄 가운데 식(=)이 있는 줄이 둘 이상인 묶음만."""
    out, i, n = [], 0, len(lines)
    while i < n:
        if calc_row(lines[i]):
            j = i
            while j < n and calc_row(lines[j]):
                j += 1
            rows = [calc_row(x) for x in lines[i:j]]
            if sum(1 for r in rows if r["formula"]) >= 2:
                out.append((i, j, rows))
            i = j
        else:
            i += 1
    return out


NOTE_KEYS = ("직접 방문한 후기가 아니라", "권유가 아닙니다")


def lead_note(n):
    """첫 구역 첫머리의 고지(방문 후기 아님·투자 권유 아님)를 꺼내 글 맨 위로 올린다(v7.14, 검수팀이 '고지를 맨 첫 줄로'를 되풀이해서).
    (고지 글, 고지를 뺀 n). 고지가 없으면 ("", n)."""
    secs = n.get("sections") if isinstance(n, dict) else None
    if not isinstance(secs, list) or not secs or not isinstance(secs[0], dict):
        return "", n
    lines = [str(x) for x in (secs[0].get("lines") or [])] if isinstance(secs[0].get("lines"), list) else []
    for i, x in enumerate(lines[:2]):
        if any(k in plain(x) for k in NOTE_KEYS):
            return plain(x).strip("= "), dict(n, sections=[dict(secs[0], lines=lines[:i] + lines[i + 1:])] + list(secs[1:]))
    return "", n


def _nv(text, size=16, color="#222222", bold=False):
    # 색·굵기를 줄마다 직접 준다: 안 주면 바로 앞 소제목의 초록·굵게가 다음 문단에 묻어난다(2026-12-07 실제 화면)
    st = f"font-family:{NV_FONT};font-size:{size}px;color:{color};font-weight:{700 if bold else 400};"
    body = f"<b>{text}</b>" if bold else text
    return f'<p style="line-height:1.8"><span style="{st}">{body}</span></p>'


def _nv_outro(n, url):
    o = str(n.get("outro") or "").strip()
    if not url and "원문" in o:              # 붙일 원문 주소가 없으면 '원문에서 확인' 문장은 뺀다
        o = ""
    return o or ("자세한 신청 순서와 출처는 원문에서 확인하세요" if url else "")


def naver_parts(n, url):
    """(html, text). 링크는 앱이 붙인다(원본이 발행된 뒤)."""
    hs, ts = [], []
    note, n = lead_note(n)
    if note:
        hs.append(_nv("ⓘ " + t(note), 14, "#5b6470"))
        ts.append(note)
    for line in n.get("intro", []):
        hs.append(_nv("✔ " + t(line), 19, "#1f2d3d", True))
        ts.append(plain(line))
    for s in hl_sections(n):
        hs += [_NV_GAP, _NV_GAP, _nv("▌ " + t(s.get("heading", "")), 24, "#00a86b", True), _NV_GAP]
        ts += ["", f"■ {plain(s.get('heading', ''))}"]
        for ln in s.get("lines", []):
            hs.append(_nv(t(ln)))
            ts.append(plain(ln))
    if n.get("checklist"):
        title = n.get("checklist_title") or "체크리스트"
        hs += [_NV_GAP, _NV_GAP, _nv("▌ " + t(title), 24, "#00a86b", True), _NV_GAP]
        hs += [_nv("☑ " + t(x)) for x in n["checklist"]]
        ts += ["", f"■ {plain(title)}", *[f"✓ {plain(x)}" for x in n["checklist"]]]
    fh, ft = _nv_faq(n)
    hs += fh
    ts += ft
    outro = _nv_outro(n, url)
    if outro:
        hs += [_NV_GAP, _nv(t(outro))]
        ts += ["", plain(outro)]
    if n.get("ask"):                              # 읽는 사람에게 묻는 한 줄(댓글을 부르는 질문)
        hs += [_NV_GAP, _nv("💬 " + t(n["ask"]), 17, "#1f2d3d", True)]
        ts += ["", plain(n["ask"])]
    if url:
        hs.append(f'<p><a href="{escape(url)}">{escape(url)}</a></p>')
        ts.append(url)
    hs += [_NV_GAP, _nv(escape(DISCLOSURE), 13, "#8a8f98")]
    ts += ["", DISCLOSURE]
    return "".join(hs), "\n".join(ts).strip()


def _nv_faq(n):
    faq = [x for x in (n.get("faq") or []) if isinstance(x, dict) and x.get("q") and x.get("a")][:4]
    if not faq:
        return [], []
    hs, ts = [_NV_GAP, _NV_GAP, _nv("▌ 자주 묻는 질문", 24, "#00a86b", True), _NV_GAP], ["", "■ 자주 묻는 질문"]
    for x in faq:
        hs += [_nv("Q. " + t(x["q"]), 17, "#0E3B43", True), _nv("A. " + t(x["a"])), _NV_GAP]
        ts += ["Q. " + plain(x["q"]), "A. " + plain(x["a"]), ""]
    return hs[:-1], ts[:-1]


def naver_blocks(n, url, cover=None, check=None, photos=(), tags="", table=None, extra=None, dense=False, caps=None):
    """네이버 글쓰기에 차례로 넣을 조각: {"html","text"} 또는 {"img": 경로}.
    대표 카드 → 요약 → (한눈에 보기 표 카드) → 구역(사이사이 사진) → 체크리스트 카드 → 자주 묻는 질문 → 맺음."""
    out, ph, extra, caps = [], list(photos), dict(extra or {}), dict(caps or {})
    heads = dict(extra.get("heads") or {})        # 소제목 띠 그림(v6.92): {"s0": 경로, …, "check": 경로, "faq": 경로}. 없는 자리는 글자 소제목 그대로

    def photo():                                 # 사진 한 장(+ 내 사진이면 아래에 짧은 설명)
        f = ph.pop(0)
        out.append({"img": f})
        if caps.get(f):
            out.append({"html": _nv(t(caps[f]), 13, "#8a8f98"), "text": plain(caps[f])})

    def line(x):                                 # "- 라벨: 내용" 은 점 목록으로(라벨은 굵게, v7.07), "1. …" 은 그대로
        x = str(x)
        if not x.startswith("- "):
            return _nv(t(x))
        y = x[2:].strip()
        m = re.match(r"^([^:*=]{2,24}?)\s*:\s*(.+)$", y)
        if m and "**" not in y:
            return _nv(f"• <strong>{t(m.group(1))}</strong>: {t(m.group(2))}")
        return _nv("• " + t(y))

    def body(hs, ts, lines, key):
        """구역 본문(v7.07): 계산 줄 묶음은 계산 카드로, 문장과 목록이 바뀌는 자리·문장 두 줄마다 한 줄을 띄운다."""
        runs = {a: (b, rows) for a, b, rows in calc_runs(lines)}
        i, prev, prose = 0, None, 0
        while i < len(lines):
            if i in runs and extra.get("calc_card"):
                b, rows = runs[i]
                f = extra["calc_card"](rows, f"{key}-{i}")
                if f:
                    txt(hs + [_NV_GAP] if hs and prev else hs, ts)
                    out.append({"img": f, "alt": "; ".join(f"{r['case']}: {r['formula'] + ' = ' if r['formula'] else ''}{r['result']}" for r in rows)})
                    hs, ts, prev, prose, i = [], [], None, 0, b
                    continue
            x = str(lines[i])
            kind = "list" if re.match(r"\s*(-|•|\d+\.)\s", x) else "text"
            if prev and (kind != prev or (kind == "text" and prose >= 2)):
                hs.append(_NV_GAP)
                prose = 0
            prose = prose + 1 if kind == "text" else 0
            hs.append(line(x))
            ts.append(plain(x))
            prev, i = kind, i + 1
        txt(hs + [_NV_GAP], ts)

    def txt(hs, ts):
        if hs:
            out.append({"html": "".join(hs), "text": "\n".join(ts)})
    if cover:
        out.append({"img": cover})
    note, n = lead_note(n)
    if note:                                     # 고지는 요약보다 먼저, 작고 차분하게
        txt([_nv("ⓘ " + t(note), 14, "#5b6470")], [note])
    txt([_nv("✔ " + t(x), 19, "#1f2d3d", True) for x in n.get("intro", [])] + [_NV_GAP], [plain(x) for x in n.get("intro", [])])
    if extra.get("mascot"):                      # 블로그 캐릭터 움짤(v6.55): 요약 바로 아래
        out.append({"img": extra["mascot"]})
    if extra.get("onepage"):                     # 한 장 정리(v6.41): 글 전체를 그림 한 장으로 맨 위에. 이때 '한눈에 보기' 표는 글 끝으로 보낸다
        txt([_NV_GAP, _nv("▌ 한 장 정리", 24, "#00a86b", True)], ["", "■ 한 장 정리"])
        out.append({"img": extra["onepage"]})
    elif table:
        out.append({"img": table})
    if extra.get("chart"):                       # 내 기록 사용기: 가계부를 달마다 합친 그래프(사진 대신 증거)
        out.append({"img": extra["chart"]})
    stat_imgs = list(extra.get("stats") or [])   # 조사 숫자 그래프(v7.57 '요즘 이야기'): 첫 장은 요약 바로 뒤, 둘째 장은 구역 한가운데
    if stat_imgs:
        out.append({"img": stat_imgs.pop(0)})
    secs = hl_sections(n)
    places = [x for x in (extra.get("places") or []) if isinstance(x, dict) and x.get("name")]
    left = list(places)

    def place(pl):                               # 네이버 지도 장소(편집기의 '장소'로 붙인다). 못 붙이면 아래 글(지도 링크)이 대신 들어간다
        from urllib.parse import quote
        u = "https://map.naver.com/p/search/" + quote(f"{pl['name']} {pl.get('addr', '')}")
        out.append({"place": {"name": pl["name"], "addr": pl.get("addr", "")},
                    "html": _nv(f'📍 {t(pl["name"])} · {t(pl.get("addr", ""))} <a href="{escape(u)}">네이버 지도에서 보기</a>', 16, "#1f2d3d"),
                    "text": f"📍 {pl['name']} · {pl.get('addr', '')} 네이버 지도 {u}"})
    shop_ph = {k: list(v) for k, v in (extra.get("shop_photos") or {}).items() if v}
    key_of = lambda x: re.sub(r"\s+", "", str(x))      # noqa: E731

    def shop_pics(name):                         # 내가 찍은 가게 사진(v7.21). 사진 아래 '가게 · 직접 찍은 사진' 글은 넣지 않는다(v7.41, 사용자: "굳이 필요 없으니 빼 줘")
        for f in shop_ph.pop(name, []):
            out.append({"img": f, "alt": f"{name} 사진"})

    def shops_in(s):                             # 이 구역 제목에 이름이 든 가게의 사진
        for name in [n for n in list(shop_ph) if key_of(n) and key_of(n) in key_of(s.get("heading", ""))]:
            shop_pics(name)

    def _here(i, s):                             # 가게 이름이 제목에 있는 구역(가게별 정리) 끝에 그 가게 지도를
        key = re.sub(r"\s+", "", str(s.get("heading", "")))
        for pl in [x for x in left if re.sub(r"\s+", "", x["name"]) in key]:
            place(pl)
            left.remove(pl)
    mid = {1: extra.get("key3"), 2: extra.get("compare")}        # 첫 구역 뒤에 핵심 3가지, 둘째 구역 뒤에 비교 표
    if extra.get("flow") and len(secs) > 1:      # 흐름도는 셋째 구역 뒤(구역이 적으면 마지막 구역 앞, 비어 있는 자리)
        k = next((i for i in (3, 2, 1, len(secs) - 1) if 0 < i < len(secs) and not mid.get(i)), None)
        if k:
            mid[k] = extra["flow"]
    # 한장요약(v7.15 글 한가운데 → v7.76 첫 구역 바로 뒤, 사용자: "한장요약 위치가 글 중간인데 앞부분에 두는 건 어떨지").
    # 요약 바로 아래는 피한다: 대표 이미지가 이 그림의 맨 위 제목 띠라 한 화면에 같은 띠가 두 번 보인다.
    # 첫 구역 뒤 자리에 핵심 3가지 카드가 있으면 내용이 겹치므로(한장요약이 key3 등을 모은 그림) 그 카드는 다음 빈 자리로 옮긴다.
    sheet_at = 1 if extra.get("sheet") and len(secs) > 1 else -1
    stat_at = max(1, (len(secs) + 1) // 2) if stat_imgs and len(secs) > 1 else -1
    if sheet_at == 1 and stat_at == 1 and len(secs) > 2:
        stat_at = 2
    if sheet_at == 1 and mid.get(1):
        k = next((i for i in range(2, len(secs)) if not mid.get(i)), None)
        if k:
            mid[k] = mid.pop(1)
    for i, s in enumerate(secs):
        if i == stat_at:
            out.append({"img": stat_imgs.pop(0)})
        if i == sheet_at:
            out.append({"img": extra["sheet"], "alt": "한장요약"})
            txt([_nv("한장요약", 13, "#8a8f98")], ["한장요약"])
        if i and mid.get(i):
            out.append({"img": mid[i]})
            if dense and ph:
                photo()
        elif i and ph and (dense or i % 2 == 1 or len(secs) <= 2):      # 그 밖에는 구역 두 개마다(짧은 글·내 사진 글은 구역마다) 사진 한 장
            photo()
        hd = str(s.get("heading", ""))
        hd = hd if re.match(r"\s*\d", hd) else f"{i + 1}. {hd}"          # 구역에 번호를 붙인다(v6.41). 이미 숫자로 시작하면 그대로
        if heads.get(f"s{i}"):                   # 띠 그림에 번호와 큰 글이 들어간다. '|' 뒤의 풀이는 글자로 남긴다
            from .blog_art import split_heading
            sub = split_heading(hd)[2]
            out.append({"img": heads[f"s{i}"]})
            shops_in(s)
            body(([_nv(t(sub), 20, "#1f2d3d", True), _NV_GAP] if sub else []), ["", "■ " + plain(hd)], s.get("lines", []), f"s{i}")
            _here(i, s)
            continue
        if any(key_of(n) and key_of(n) in key_of(s.get("heading", "")) for n in shop_ph):
            txt([_NV_GAP, _nv("▌ " + t(hd), 24, "#00a86b", True), _NV_GAP], ["", "■ " + plain(hd)])
            shops_in(s)
            body([], [], s.get("lines", []), f"s{i}")
        else:
            body([_NV_GAP, _nv("▌ " + t(hd), 24, "#00a86b", True), _NV_GAP], ["", "■ " + plain(hd)], s.get("lines", []), f"s{i}")
        _here(i, s)
    if left or shop_ph:                          # 구역 제목에 이름이 없던 가게는 '가게 위치'로 모아서(사진이 있으면 지도 위에)
        head = "가게 위치" if left else "가게 사진"
        txt([_NV_GAP, _nv("▌ " + head, 24, "#00a86b", True), _NV_GAP], ["", "■ " + head])
        for pl in list(left):
            shop_pics(pl["name"])
            place(pl)
            left.remove(pl)
        for name in list(shop_ph):
            shop_pics(name)
    while dense and ph:                          # 내 사진은 남기지 않고 모두 넣는다
        photo()
    if extra.get("onepage") and table:
        txt([_NV_GAP, _nv("▌ 한눈에 보기", 24, "#00a86b", True)], ["", "■ 한눈에 보기"])
        out.append({"img": table})
    if n.get("checklist"):
        title = n.get("checklist_title") or "체크리스트"
        if heads.get("check"):
            out.append({"img": heads["check"]})
        else:
            txt([_NV_GAP, _nv("▌ " + t(title), 24, "#00a86b", True), _NV_GAP], ["", "■ " + plain(title)])
        if check:
            out.append({"img": check})
        else:
            txt([_nv("☑ " + t(x)) for x in n["checklist"]], ["✓ " + plain(x) for x in n["checklist"]])
    if extra.get("one"):
        out.append({"img": extra["one"]})
    hs, ts = _nv_faq(n)
    if hs and heads.get("faq"):                  # 자주 묻는 질문도 띠 그림으로(글자 소제목 세 조각을 뺀다)
        out.append({"img": heads["faq"]})
        hs = hs[4:]
    outro = _nv_outro(n, url)
    if outro:
        hs += [_NV_GAP, _nv(t(outro))]
        ts += ["", plain(outro)]
    if n.get("ask"):                              # 읽는 사람에게 묻는 한 줄(댓글을 부르는 질문)
        hs += [_NV_GAP, _nv("💬 " + t(n["ask"]), 17, "#1f2d3d", True)]
        ts += ["", plain(n["ask"])]
    if url:
        hs.append(f'<p><a href="{escape(url)}">{escape(url)}</a></p>')
        ts.append(url)
    links = [(a, b) for a, b in (extra.get("links") or []) if a and str(b).startswith("http")][:3]
    if links:                                    # 내가 올린 관련 글로 잇는다(v6.41). 남의 글은 넣지 않는다
        hs += [_NV_GAP, _nv("▌ 함께 보면 좋은 글", 20, "#00a86b", True)] + [f'<p>→ <a href="{escape(b)}">{escape(a)}</a></p>' for a, b in links]
        ts += ["", "■ 함께 보면 좋은 글"] + [f"→ {a} {b}" for a, b in links]
    hs += [_NV_GAP, _nv(escape(DISCLOSURE), 13, "#8a8f98")]
    ts += ["", DISCLOSURE]
    if tags:
        hs += [_NV_GAP, f'<p><span style="font-size:15px;color:#222222;font-weight:400">{escape(tags)}</span></p>']
        ts += ["", tags]
    txt(hs, ts)
    return out


# ---------- 채널별 짧은 문구(AI 없이 원본에서 만든다) ----------
def channel_texts(c, url):
    title, bl = c.get("title", ""), [plain(b) for b in c.get("bottom_line", [])][:3]
    tags = " ".join("#" + re.sub(r"\s+", "", x) for x in c.get("labels", [])[:5] if x)
    link = url or "(발행 후 원본 주소가 붙어요)"
    threads = f"{title}\n\n" + "\n".join(f"• {b}" for b in bl) + f"\n\n자세히 보기 {link}"
    if len(threads) > 500:            # 쓰레드는 500자까지
        threads = threads[:500 - len(link) - 12].rstrip() + f"…\n\n자세히 보기 {link}"
    pin = {"title": title[:100], "desc": (plain(c.get("meta_description", "")) or " ".join(bl))[:480], "link": url or ""}
    insta = f"{title}\n\n" + "\n".join(f"✔ {b}" for b in bl) + "\n\n자세한 신청 순서는 프로필 링크에서 확인하세요.\n\n" + tags
    return {"threads": threads, "pin": pin, "insta": insta.strip()}
