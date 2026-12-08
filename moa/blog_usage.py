"""내 기록으로 쓰는 사용기(v6.37): 가계부에 이미 쌓인 숫자가 '실제로 써 봤다'는 근거가 되는 글감.

사용자 요청(2026-12-08): 직접 찍은 사진에는 한계가 있으니, 남의 사진 없이도 실사용기를 쓸 수 있는 분야로.
사진이 증거가 아니라 설명인 분야(카드·결제, 통신·구독, 생활비, 차량 유지비, 앱·서비스)는 '내 기록의 숫자'가 증거다.

- 사용자가 대상 이름 · 가계부에서 찾을 낱말 · 기간 · 한두 줄 소감을 적으면, 그 기간의 내 가계부 기록을 달마다 셈해 글감 자료와 그래프 카드를 만든다.
- 글감 자료에는 달마다 합친 숫자만 들어간다. 낱낱의 내역·가게 이름·메모·날짜는 나가지 않는다.
- 금액은 사람이 '금액 공개'를 켠 글감에만 들어간다. 꺼 두면 쓴 횟수와 달마다 늘고 준 비율만 쓴다(그래프도 횟수).
- 소감은 사용자가 적은 것만. 없는 경험을 보태지 않는 것은 내 메모 글과 같다(요청문 OWN_KIND["usage"]).
- 개인 소비 기록이 담긴 글이라 자동·한 번에 승인하지 않는다(Blog._auto_ok).
"""
import json
import re
from datetime import date

KINDS = {"card": "카드·결제", "telecom": "통신·인터넷", "sub": "구독 서비스", "living": "생활비", "car": "차량 유지비", "app": "앱·서비스", "other": "그 밖"}
CATEGORY = {"card": "finance", "telecom": "telecom", "sub": "consumer", "living": "housing", "car": "transport", "app": "tech", "other": "consumer"}
MONTHS = (3, 6, 12)
MIN_ROWS, MIN_MONTHS = 3, 2          # 이보다 적으면 '써 봤다'고 하기 어렵다


def _months(end_month, n):
    """end_month(YYYY-MM)까지 n개월(오래된 것부터)."""
    y, m = int(end_month[:4]), int(end_month[5:7])
    out = []
    for _ in range(n):
        out.append(f"{y:04d}-{m:02d}")
        m -= 1
        if not m:
            y, m = y - 1, 12
    return out[::-1]


def _won(v):
    return f"{int(round(v)):,}원"


class Usage:
    def __init__(self, blog):
        self.b = blog
        blog.db.x("""CREATE TABLE IF NOT EXISTS bl_usage(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, kind TEXT NOT NULL, words TEXT NOT NULL,
                     months INTEGER NOT NULL, good TEXT NOT NULL, bad TEXT NOT NULL, amounts INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL)""")

    def _today(self):
        from .blog import _now
        return _now().date()

    # ---------- 가계부에서 셈 ----------
    def stats(self, words, months, today=None):
        """낱말이 메모·결제 수단·분류 이름·카드 이름에 들어간 지출을, 지난달까지 months개월 동안 달마다 합친다(이번 달은 덜 끝나 빼고)."""
        today = today or self._today()
        first = date(today.year, today.month, 1)
        last = f"{first.year - (first.month == 1):04d}-{(first.month - 2) % 12 + 1:02d}"
        span = _months(last, int(months))
        cols = {r["name"] for r in self.b.db.q("PRAGMA table_info(transactions)")}
        has_card = "card_id" in cols and self.b.db.one("SELECT name FROM sqlite_master WHERE type='table' AND name='cards'")
        conds, args = [], []
        for w in words:
            like = f"%{w}%"
            c = "t.memo LIKE ? OR t.method LIKE ? OR IFNULL(c.name,'') = ?"
            args += [like, like, w]
            if has_card:
                c += " OR IFNULL(k.name,'') LIKE ?"
                args.append(like)
            conds.append(f"({c})")
        if not conds:
            return None
        sql = f"""SELECT substr(t.date,1,7) ym, COUNT(*) n, SUM(t.amount) amt FROM transactions t LEFT JOIN categories c ON c.id=t.category_id
                  {"LEFT JOIN cards k ON k.id=t.card_id" if has_card else ""}
                  WHERE t.kind='out' {"AND IFNULL(t.transfer,0)=0" if "transfer" in cols else ""} AND t.date >= ? AND t.date < ? AND ({" OR ".join(conds)})
                  GROUP BY ym"""
        rows = {r["ym"]: r for r in self.b.db.q(sql, [span[0] + "-01", first.isoformat()] + args)}
        per = [{"ym": ym, "n": int((rows.get(ym) or {}).get("n") or 0), "amt": int((rows.get(ym) or {}).get("amt") or 0)} for ym in span]
        used = [x for x in per if x["n"]]
        if not used:
            return {"months": per, "n": 0, "used": 0}
        tot = sum(x["amt"] for x in used)
        return {"months": per, "n": sum(x["n"] for x in used), "used": len(used), "total": tot, "avg": tot / len(used),
                "hi": max(used, key=lambda x: x["amt"]), "lo": min(used, key=lambda x: x["amt"]), "from": used[0]["ym"], "to": used[-1]["ym"]}

    def material(self, r, st):
        """글감 자료(요청문의 [내 자료])와 그래프 자료. 낱낱의 내역은 넣지 않는다."""
        amounts, ym = bool(r["amounts"]), lambda s: f"{int(s[:4])}년 {int(s[5:7])}월"
        used = [x for x in st["months"] if x["n"]]
        m = [f"[내 기록 사용기] {r['name']} · 갈래: {KINDS.get(r['kind'], '그 밖')}",
             f"기간: {ym(st['months'][0]['ym'])} ~ {ym(st['months'][-1]['ym'])} ({len(st['months'])}개월, 가계부에 기록된 달 {st['used']}개월)",
             f"이 기간 가계부에 남은 이용 기록: {st['n']}건"]
        if amounts:
            m += [f"쓴 돈 합계: {_won(st['total'])} · 기록이 있는 달 평균 {_won(st['avg'])}",
                  f"가장 많이 쓴 달: {ym(st['hi']['ym'])} {_won(st['hi']['amt'])} · 가장 적게 쓴 달: {ym(st['lo']['ym'])} {_won(st['lo']['amt'])}",
                  "달마다: " + " / ".join(f"{int(x['ym'][5:7])}월 {_won(x['amt'])}({x['n']}건)" for x in st["months"])]
        else:
            m.append("달마다 이용 횟수: " + " / ".join(f"{int(x['ym'][5:7])}월 {x['n']}건" for x in st["months"]))
            if len(used) >= 2 and used[0]["amt"]:
                ch = (used[-1]["amt"] - used[0]["amt"]) / used[0]["amt"] * 100
                m.append(f"처음 기록된 달과 비교한 마지막 달 지출 변화: {ch:+.0f}%")
            m.append("(금액 공개가 꺼진 글감입니다. 원 단위 금액은 쓰지 않습니다)")
        if r["good"]:
            m.append("직접 써 보고 좋았던 점: " + r["good"])
        if r["bad"]:
            m.append("직접 써 보고 아쉬웠던 점: " + r["bad"])
        m.append("(위 숫자는 블로그 주인의 가계부 기록을 달마다 합친 값입니다)")
        chart = {"title": f"{r['name']} · 달마다 " + ("쓴 돈" if amounts else "이용 횟수"),
                 "labels": [f"{int(x['ym'][5:7])}월" for x in st["months"]],
                 "values": [x["amt"] if amounts else x["n"] for x in st["months"]], "unit": "원" if amounts else "건"}
        return "\n".join(m), chart

    # ---------- 글감 목록 ----------
    def _clean(self, v, n):
        return re.sub(r"\s+", " ", str(v or "")).strip()[:n]

    def preview(self, words, months=6):
        ws = self._words(words)
        st = self.stats(ws, self._mon(months))
        if not st or not st["n"]:
            return {"ok": False, "msg": "가계부에서 이 낱말이 들어간 지출을 못 찾았어요. 메모·결제 수단·분류·카드 이름에 쓰인 낱말로 적어 주세요"}
        ok = st["n"] >= MIN_ROWS and st["used"] >= MIN_MONTHS
        return {"ok": ok, "n": st["n"], "used": st["used"], "total": st["total"], "avg": round(st["avg"]),
                "msg": (f"{st['used']}개월 · {st['n']}건 · 기록이 있는 달 평균 {_won(st['avg'])}" if ok else
                        f"기록이 {st['used']}개월 · {st['n']}건뿐이에요. {MIN_MONTHS}개월 · {MIN_ROWS}건은 있어야 사용기가 돼요")}

    def _words(self, words):
        ws = [self._clean(x, 20) for x in re.split(r"[,\n/]+", str(words or ""))]
        return list(dict.fromkeys(x for x in ws if len(x) >= 2))[:5]

    def _mon(self, months):
        try:
            m = int(months)
        except (TypeError, ValueError):
            m = 6
        return m if m in MONTHS else 6

    def add(self, name, kind, words, months=6, good="", bad="", amounts=False):
        from .blog import _iso
        name, good, bad = self._clean(name, 40), self._clean(good, 400), self._clean(bad, 400)
        kind = kind if kind in KINDS else "other"
        ws, months = self._words(words), self._mon(months)
        if len(name) < 2:
            raise ValueError("무엇의 사용기인지 이름을 적어 주세요(예: ○○카드, 알뜰폰 요금제, 넷플릭스)")
        if not ws:
            raise ValueError("가계부에서 찾을 낱말을 적어 주세요(메모·결제 수단·분류·카드 이름에 쓰인 말)")
        if len(good) + len(bad) < 6:
            raise ValueError("좋았던 점이나 아쉬웠던 점을 한 줄이라도 적어 주세요. 적은 소감만 글에 써요")
        pv = self.preview(",".join(ws), months)
        if not pv["ok"]:
            raise ValueError(pv["msg"])
        uid = self.b.db.x("INSERT INTO bl_usage(name, kind, words, months, good, bad, amounts, created) VALUES(?,?,?,?,?,?,?,?)",
                          (name, kind, json.dumps(ws, ensure_ascii=False), months, good, bad, 1 if amounts else 0, _iso()))
        return {"id": uid, "msg": f"사용기 글감을 저장했어요({pv['msg']}). 다음 글감 넣기 때 올라가요"}

    def delete(self, uid):
        self.b.db.x("DELETE FROM bl_usage WHERE id=?", (int(uid),))
        return {"ok": True}

    def rows(self):
        return [dict(r, words=json.loads(r["words"] or "[]"), amounts=bool(r["amounts"])) for r in self.b.db.q("SELECT * FROM bl_usage ORDER BY id DESC LIMIT 60")]

    def list(self, used):
        return [dict(r, used=f"own:usage:{r['id']}" in used, kind_name=KINDS.get(r["kind"], "그 밖")) for r in self.rows()]

    def candidates(self):
        """글감 넣기 때 쓰는 목록. 자료는 올리는 그 순간의 가계부로 셈한다(기록이 모자라면 건너뜀)."""
        out = []
        for r in reversed(self.rows()):
            st = self.stats(r["words"], r["months"])
            if not st or st["n"] < MIN_ROWS or st["used"] < MIN_MONTHS:
                continue
            mat, chart = self.material(dict(r, amounts=r["amounts"]), st)
            out.append({"key": f"usage:{r['id']}", "kind": "usage", "title": f"{r['name']} {len(st['months'])}개월 써 보니, 내 기록으로 본 실사용기",
                        "keyword": f"{r['name']} 후기", "category": CATEGORY.get(r["kind"], "consumer"), "angle": "내 기록 사용기",
                        "material": mat, "photos": [], "chart": chart})
        return out
