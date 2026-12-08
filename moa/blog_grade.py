"""블로그 글 채점(v6.38): 그 분야에서 잘 읽히는 네이버 블로그 글을 만점 기준으로 놓고, 내 글을 항목별로 견준다.

- 사용자 요청(2026-12-08): "네이버 블로그 리뷰 기준, 조회수가 섹터별로 잘 나오는 리뷰를 만점으로 가정하고 채점".
- 남의 글 조회수는 공개되지 않는다. 그래서 '잘 나오는 글'은 이렇게 잡는다(숨기지 않고 화면에 적는다):
  ① 수집 앱이 그 분야 검색에서 찾아 읽어 둔 글(검색에 걸려 나온 글) ② 그중 공감·댓글 수를 읽은 글이 넉넉하면 그 상위 30%.
  분야에 읽어 둔 글이 MIN_N편이 안 되면 미리 정해 둔 기본 기준(DEFAULT)을 쓴다.
- 만점 값: 분량·그림 수·소제목 수·구체 숫자는 기준 글들의 상위 25% 값(p75), 제목 길이·문장 길이·핵심어 빈도는 가운데 값.
- 수집 글의 본문·사진은 읽기만 하고 숫자(길이·개수)만 낸다. 문장이나 사진을 블로그 글로 옮기지 않는다.
- AI API를 쓰지 않는다. 채점은 발행·승인에 영향을 주지 않는다(참고용).
"""
import json
import re
from statistics import median

MIN_N = 8                 # 분야에 읽어 둔 글이 이만큼은 있어야 수집 글로 기준을 잡는다
TOP_SHARE = 0.3           # 공감·댓글 상위 몇 %를 '잘 나오는 글'로 보나
SECT_OF = {"tax": "money", "welfare": "money", "policy": "money", "finance": "money", "telecom": "money", "housing": "estate", "tech": "tech", "consumer": "tech",
           "food": "food", "travel": "trip", "photo": "camera", "recipe": "cook", "transport": "car", "weather": "money", "other": "money"}
SECT_NAME = {"food": "맛집", "trip": "여행·나들이", "town": "동네 생활", "camera": "카메라·사진", "money": "지원금·생활 정보", "tech": "IT·가전", "car": "자동차",
             "cook": "요리·레시피", "estate": "부동산·동네", "hobby": "취미·여가"}
REVIEW = {"food", "trip", "town", "cook", "camera", "hobby"}        # 직접 찍은 사진이 글의 값을 정하는 분야
# 기본 기준: chars 본문 글자(공백 빼고), imgs 그림 수, heads 소제목 수, facts 구체 숫자 수, title 제목 길이, sent 문장 길이, kw 핵심어 빈도(1,000자당)
DEFAULT = {"review": {"chars": 1800, "imgs": 18, "heads": 5, "facts": 12, "title": 28, "sent": 38, "kw": 4.0},
           "info": {"chars": 2200, "imgs": 8, "heads": 6, "facts": 18, "title": 30, "sent": 45, "kw": 3.0}}
FACT = re.compile(r"\d[\d,.]*\s?(?:원|만\s?원|천\s?원|억|%|시|분|개|명|인분|g|kg|ml|L|km|m|층|호|번|일|월|년|회|곳|장|평|㎡)")
SENT = re.compile(r"[^.!?\n]{6,}[.!?\n]")


def _p(vals, q):
    v = sorted(vals)
    if not v:
        return 0
    i = (len(v) - 1) * q
    lo, hi = int(i), min(int(i) + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (i - lo)


def kw_tokens(kw):
    return [t for t in re.split(r"[\s,·/]+", str(kw or "")) if len(t) >= 2][:4]


def features(title, text, imgs, heads, kw):
    """글 하나의 숫자들. 수집 글과 내 글에 같은 자로 잰다."""
    body = re.sub(r"\s+", "", text or "")
    n = len(body)
    sents = [len(re.sub(r"\s+", " ", s).strip()) for s in SENT.findall((text or "") + "\n")]
    toks = kw_tokens(kw)
    hits = min((text or "").count(t) for t in toks) if toks else 0          # 핵심어의 낱말이 모두 몇 번씩은 나오는지
    title = str(title or "").strip()
    front = bool(toks) and all(t in title[:22] for t in toks[:2])
    return {"chars": n, "imgs": int(imgs or 0), "heads": int(heads or 0), "facts": len(FACT.findall(text or "")), "title": len(title),
            "sent": round(median(sents), 1) if sents else 0, "kw": round(hits * 1000 / n, 2) if n else 0, "kw_n": hits, "front": front}


class Grade:
    def __init__(self, blog):
        self.b = blog
        self._bench = {}                  # 분야 → (만든 시각, 기준)

    # ---------- 만점 기준 ----------
    def _gathered(self, sect):
        """수집 앱이 그 분야에서 읽어 둔 글들의 숫자."""
        out = []
        try:
            jobs = self.b.db.q("SELECT id, kind, cfg FROM ga_jobs WHERE kind='auto'")
        except Exception:
            return out
        for j in jobs:
            try:
                if (json.loads(j["cfg"] or "{}").get("sector")) != sect:
                    continue
            except ValueError:
                continue
            for r in self.b.db.q("SELECT data FROM ga_rows WHERE job_id=? ORDER BY id DESC LIMIT 600", (j["id"],)):
                try:
                    d = json.loads(r["data"])
                except ValueError:
                    continue
                body = d.get("body") or ""
                if len(body) < 300 or "blog.naver.com" not in str(d.get("link") or ""):
                    continue
                st = d.get("st") if isinstance(d.get("st"), dict) else {}
                f = features(d.get("title"), body, st.get("img") or len(d.get("imgs") or []), st.get("h") or 0, d.get("store") or d.get("target") or "")
                f["counted"] = bool(st)                      # 그림·소제목을 끝까지 센 글인가(v6.38부터 읽은 글)
                f["eng"] = (int(st.get("like") or 0) + int(st.get("cmt") or 0)) if st and (st.get("like") is not None or st.get("cmt") is not None) else None
                out.append(f)
        return out

    def bench(self, cat):
        sect = SECT_OF.get(cat, "money")
        kind = "review" if sect in REVIEW else "info"
        hit = self._bench.get(sect)
        from .blog import _now
        now = _now()
        if hit and (now - hit[0]).total_seconds() < 1800:
            return hit[1]
        base = dict(DEFAULT[kind])
        rows = self._gathered(sect)
        out = {"sect": sect, "name": SECT_NAME.get(sect, sect), "kind": kind, "n": len(rows), "src": "default", "want": base,
               "note": f"'{SECT_NAME.get(sect, sect)}' 분야에서 읽어 둔 글이 {len(rows)}편이라 기본 기준을 썼어요. 수집 › 자동수집에서 이 분야 글이 {MIN_N}편 넘게 쌓이면 그 글들이 기준이 돼요."}
        if len(rows) >= MIN_N:
            eng = [r for r in rows if r["eng"] is not None]
            good, how = rows, f"수집한 '{out['name']}' 글 {len(rows)}편"
            if len(eng) >= MIN_N * 2:                        # 공감·댓글을 읽은 글이 넉넉하면 그 상위만 본다
                eng.sort(key=lambda r: -r["eng"])
                good = eng[:max(MIN_N, int(len(eng) * TOP_SHARE))]
                how = f"수집한 '{out['name']}' 글 {len(eng)}편 중 공감·댓글 상위 {len(good)}편"
            want = dict(base)
            want["chars"] = int(_p([r["chars"] for r in good], 0.75))
            want["facts"] = max(3, int(_p([r["facts"] for r in good], 0.75)))
            for k in ("title", "sent", "kw"):
                vals = [r[k] for r in good if r[k]]
                if vals:
                    want[k] = round(median(vals), 1)
            full = [r for r in good if r["counted"]]
            if len(full) >= MIN_N:                           # 그림·소제목은 끝까지 센 글이 넉넉할 때만 수집 값으로
                want["imgs"] = max(3, int(_p([r["imgs"] for r in full], 0.75)))
                want["heads"] = max(2, int(_p([r["heads"] for r in full], 0.75)))
            out.update(src="gathered", want=want, used=len(good),
                       note=how + "을 만점 기준으로 했어요. 남의 글 조회수는 공개되지 않아, 검색에 걸려 나온 글과 공감·댓글 수로 대신 봐요."
                       + ("" if len(full) >= MIN_N else " 그림·소제목 수는 아직 기본 기준이에요(새로 읽는 글부터 세요)."))
        self._bench[sect] = (now, out)
        return out

    # ---------- 내 글 채점 ----------
    def grade(self, title, text, imgs, own, cards, heads, kw, cat, tags=0, faq=0, place=False):
        """imgs 그림 전체 수, own 내가 찍은 사진 수, cards 직접 만든 카드·표 수."""
        bn = self.bench(cat)
        w, f = bn["want"], features(title, text, imgs, heads, kw)
        review = bn["kind"] == "review"
        items = []

        def add(k, name, got, want, mx, ratio, tip, unit=""):
            pts = round(mx * max(0.0, min(1.0, ratio)), 1)
            items.append({"k": k, "name": name, "got": got, "want": want, "unit": unit, "pts": pts, "max": mx, "tip": tip if pts < mx * 0.8 else ""})

        add("chars", "분량", f["chars"], w["chars"], 15, f["chars"] / max(1, w["chars"]), f"본문이 {max(0, w['chars'] - f['chars']):,}자 모자라요", "자")
        add("imgs", "그림 수", f["imgs"], w["imgs"], 20, f["imgs"] / max(1, w["imgs"]), f"그림을 {max(0, w['imgs'] - f['imgs'])}장 더 넣으면 기준에 닿아요", "장")
        if review:
            add("own", "직접 찍은 사진", own, 5, 10, own / 5, "이 분야는 직접 찍은 사진이 가장 큰 차이를 만들어요. 내 사진을 넣어 보세요", "장")
        else:
            add("own", "직접 만든 표·카드", cards, 3, 10, cards / 3, "핵심을 표나 카드 그림으로 한 장 더 정리해 보세요", "장")
        add("facts", "구체 정보", f["facts"], w["facts"], 15, f["facts"] / max(1, w["facts"]), "값·시간·기간 같은 구체 숫자가 기준보다 적어요", "개")
        add("heads", "소제목", f["heads"], w["heads"], 10, f["heads"] / max(1, w["heads"]), f"소제목을 {max(0, w['heads'] - f['heads'])}개 더 나누면 읽기 쉬워요", "개")
        tl = 1 - min(1.0, abs(f["title"] - w["title"]) / max(1.0, w["title"]) * 1.5)          # 제목 길이: 기준에서 멀수록 깎는다
        add("title", "제목", f["title"], w["title"], 10, tl * 0.5 + (0.5 if f["front"] else 0.0),
            ("핵심어를 제목 앞쪽에 두세요. " if not f["front"] else "") + (f"제목 길이는 {int(w['title'])}자 안팎이 기준이에요" if tl < 0.6 else ""), "자")
        lo, hi = w["kw"] * 0.5, w["kw"] * 2.2
        kr = 1.0 if lo <= f["kw"] <= hi else (f["kw"] / lo if f["kw"] < lo and lo else max(0.3, hi / f["kw"]) if f["kw"] else 0.0)
        add("kw", "핵심어", f["kw_n"], round(w["kw"] * f["chars"] / 1000) if f["chars"] else 0, 10, kr,
            "본문에 핵심어가 너무 자주 나와요. 줄여 주세요" if f["kw"] > hi else "본문에 핵심어가 기준보다 적게 나와요", "번")
        add("sent", "문장 길이", f["sent"], w["sent"], 5, 1.0 if f["sent"] <= w["sent"] * 1.2 else w["sent"] * 1.2 / max(1, f["sent"]), "문장이 기준보다 길어요. 끊어 주세요", "자")
        extra = (2 if tags >= 5 else 1 if tags else 0) + (1 if faq else 0) + (2 if place or not review else 0)
        add("extra", "태그·자주 묻는 것" + ("·지도" if review else ""), extra, 5, 5, extra / 5,
            "태그 5개 이상" + (", 가게 지도(장소)" if review and not place else "") + (", 자주 묻는 것" if not faq else "") + "을 채워 보세요", "점")
        total = round(sum(i["pts"] for i in items))
        tips = [i["tip"] for i in sorted(items, key=lambda i: i["pts"] - i["max"]) if i["tip"]][:3]
        return {"total": total, "items": items, "tips": tips, "bench": {k: bn[k] for k in ("name", "src", "n", "note")}}
