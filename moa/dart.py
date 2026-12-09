"""금융감독원 전자공시(OpenDART) 최근 공시 제목.

인증키는 사용자가 설정 화면에서 직접 넣는다(설정의 dart.api_key, 가려서 보관). 키가 없으면 아무것도 하지 않는다.
공시검색(list.json)을 회사 지정 없이 최근 며칠만 받아(주요사항보고 B · 거래소공시 I), 종목코드별로 제목을 묶어 둔다.
AI 추천 후보와 보유 종목 재료 확인에 '최근 공시'로 붙인다. 제목만 쓰고 본문은 받지 않는다.

일정 공시(v6.96, 블로그(팀)의 증권 일정·공시 정리 글감): 배당·주주총회·실적 발표·증자·공모 청약처럼 날짜가 있는 공시만 골라 주고(`schedule`),
고른 공시 하나의 원문 글자를 받아 준다(`document`). 둘 다 읽기만 하고, 사고파는 판단에는 쓰지 않는다.
"""
import io
import re
import threading
import time
from datetime import datetime, timedelta

import requests

URL = "https://opendart.fss.or.kr/api/list.json"
TYPES = ("B", "I")          # 주요사항보고 · 거래소공시(공급계약, 실적, 증자, 거래정지 같은 주가에 바로 닿는 것)
DAYS = 4                    # 주말을 끼어도 마지막 거래일이 들어오게
MAX_PAGES = 12              # 유형마다(한 장 100건)
TTL = 1800                  # 30분에 한 번만 다시 받는다
DOC_URL = "https://opendart.fss.or.kr/api/document.xml"
# 일정 공시: (갈래, 이름, 보고서 이름에 들어가는 말). 위에서부터 먼저 맞는 것
SCHED = (("dividend", "배당", r"배당결정"), ("ipo", "공모 청약", r"증권신고서\(지분증권\)"), ("earnings", "실적 발표", r"결산실적공시예고|영업\(잠정\)실적"),
         ("meeting", "주주총회", r"주주총회소집결의|주주총회소집공고"), ("bonus", "무상증자", r"무상증자결정"), ("rights", "유상증자", r"유상증자결정"),
         ("split", "주식 분할·병합", r"주식분할결정|주식병합결정"), ("buyback", "자기주식", r"자기주식취득결정|주식소각결정"), ("record", "기준일", r"주주명부폐쇄|기준일"))
SCHED_Q = (("I", "Y", None), ("B", "Y", None), ("C", None, "C001"))      # (공시 유형, 시장, 세부 유형): 거래소공시·주요사항보고는 유가증권시장만, 공모(지분증권 신고서)는 시장을 가리지 않는다
SCHED_DAYS = 6
SCHED_PAGES = 15
SCHED_TTL = 3600            # 일정 공시는 한 시간에 한 번만 다시 받는다
DOC_MAX = 9000              # 원문에서 쓰는 글자 수
VIEW = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo="


def sched_kind(report):
    """보고서 이름 → (갈래, 이름). 일정 공시가 아니면 None."""
    for k, label, pat in SCHED:
        if re.search(pat, str(report or "")):
            return k, label
    return None


def doc_text(raw):
    """document.xml이 준 압축 파일(또는 글자)에서 읽을 글자만. 표의 칸은 ' | '로 잇는다."""
    import zipfile
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            names = sorted(z.namelist(), key=lambda n: -z.getinfo(n).file_size)
            raw = z.read(names[0]) if names else b""
    except Exception:
        pass
    if isinstance(raw, bytes):
        for enc in ("utf-8", "euc-kr", "cp949"):
            try:
                raw = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            raw = raw.decode("utf-8", "ignore")
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.S | re.I)
    t = re.sub(r"</(TD|TH|TE|TU)>", " | ", t, flags=re.I)
    t = re.sub(r"</(TR|P|TITLE|TABLE)>|<BR\s*/?>", "\n", t, flags=re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = t.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    lines = [re.sub(r"[ \t\u3000]+", " ", ln).strip(" |") for ln in t.split("\n")]
    return "\n".join(ln for ln in lines if ln)[:DOC_MAX]


class Dart:
    def __init__(self, rt, get=None):
        self.rt = rt
        self._get = get or (lambda params: requests.get(URL, params=params, timeout=8).json())
        self._lock = threading.Lock()
        self._at, self._map, self.note = 0.0, {}, None
        self._get_doc = lambda params: requests.get(DOC_URL, params=params, timeout=15).content
        self._sat, self._sched, self.snote = 0.0, [], None

    def key(self):
        return str((self.rt.settings.all().get("dart") or {}).get("api_key") or "").strip()

    def configured(self):
        return bool(self.key())

    def _load(self):
        key, now = self.key(), datetime.now()
        out, n = {}, 0
        for ty in TYPES:
            for page in range(1, MAX_PAGES + 1):
                d = self._get({"crtfc_key": key, "bgn_de": (now - timedelta(days=DAYS)).strftime("%Y%m%d"), "end_de": now.strftime("%Y%m%d"),
                               "pblntf_ty": ty, "page_no": page, "page_count": 100})
                st = str(d.get("status") or "")
                if st == "013":                         # 조회된 자료 없음
                    break
                if st != "000":
                    raise RuntimeError(f"DART 응답 {st}: {d.get('message') or ''}"[:120])
                for r in d.get("list") or []:
                    code = str(r.get("stock_code") or "").strip()
                    if len(code) == 6:
                        dt = str(r.get("rcept_dt") or "")
                        out.setdefault(code, []).append((dt, f"{dt[4:6]}-{dt[6:8]} {str(r.get('report_nm') or '').strip()}"[:70]))
                        n += 1
                if page >= int(d.get("total_page") or 1):
                    break
        for code in out:
            out[code] = [t for _, t in sorted(set(out[code]), reverse=True)]
        self.note = {"ok": True, "n": n, "codes": len(out), "at": now.isoformat(timespec="seconds")}
        return out

    def recent(self):
        """종목코드 → 최근 공시 제목들(새것부터). 키가 없거나 못 받으면 빈 사전(직전에 받은 것이 있으면 그것)."""
        if not self.configured():
            return {}
        with self._lock:
            if time.time() - self._at >= TTL:
                self._at = time.time()                  # 실패해도 30분 안에는 다시 부르지 않는다
                try:
                    self._map = self._load()
                except Exception as e:
                    self.note = {"ok": False, "error": str(e)[:160], "at": datetime.now().isoformat(timespec="seconds")}
            return self._map

    def titles(self, code, n=4):
        return (self.recent().get(str(code)) or [])[:n]

    def status(self, fresh=False):
        if fresh:
            self._at = 0.0
        m = self.recent()
        return {"configured": self.configured(), "note": self.note, "sample": {k: v[:2] for k, v in list(m.items())[:3]}}

    # ---------- 일정 공시(블로그(팀) 증권 글감) ----------
    def _load_sched(self):
        key, now = self.key(), datetime.now()
        seen, out = set(), []
        for ty, cls, detail in SCHED_Q:
            for page in range(1, SCHED_PAGES + 1):
                q = {"crtfc_key": key, "bgn_de": (now - timedelta(days=SCHED_DAYS)).strftime("%Y%m%d"), "end_de": now.strftime("%Y%m%d"), "pblntf_ty": ty, "page_no": page, "page_count": 100}
                if cls:
                    q["corp_cls"] = cls
                if detail:
                    q["pblntf_detail_ty"] = detail
                d = self._get(q)
                st = str(d.get("status") or "")
                if st == "013":
                    break
                if st != "000":
                    raise RuntimeError(f"DART 응답 {st}: {d.get('message') or ''}"[:120])
                for r in d.get("list") or []:
                    report, no = str(r.get("report_nm") or "").strip(), str(r.get("rcept_no") or "").strip()
                    k = sched_kind(report)
                    if not k or not re.fullmatch(r"\d{14}", no) or no in seen:
                        continue
                    seen.add(no)
                    out.append({"rcept_no": no, "corp": str(r.get("corp_name") or "").strip()[:40], "code": str(r.get("stock_code") or "").strip(), "cls": str(r.get("corp_cls") or ""),
                                "kind": k[0], "label": k[1], "report": report[:80], "date": str(r.get("rcept_dt") or ""), "url": VIEW + no})
                if page >= int(d.get("total_page") or 1):
                    break
        out.sort(key=lambda x: x["rcept_no"], reverse=True)
        self.snote = {"ok": True, "n": len(out), "at": now.isoformat(timespec="seconds")}
        return out

    def schedule(self):
        """최근 며칠의 일정 공시(새것부터). 키가 없거나 못 받으면 빈 목록(직전에 받은 것이 있으면 그것)."""
        if not self.configured():
            return []
        with self._lock:
            if time.time() - self._sat >= SCHED_TTL:
                self._sat = time.time()                 # 실패해도 한 시간 안에는 다시 부르지 않는다
                try:
                    self._sched = self._load_sched()
                except Exception as e:
                    self.snote = {"ok": False, "error": str(e)[:160], "at": datetime.now().isoformat(timespec="seconds")}
            return list(self._sched)

    def document(self, rcept_no):
        """공시 하나의 원문 글자(앞에서 DOC_MAX자). 못 받으면 빈 글."""
        if not self.configured() or not re.fullmatch(r"\d{14}", str(rcept_no or "")):
            return ""
        try:
            return doc_text(self._get_doc({"crtfc_key": self.key(), "rcept_no": str(rcept_no)}))
        except Exception:
            return ""
