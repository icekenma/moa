"""시세·브로커·엔진을 설정대로 묶고, 백그라운드에서 엔진을 돌린다."""
import threading
import time
from datetime import date, datetime

import requests

from .assets import Assets
from .broker.brokers import KiwoomBroker, PaperBroker
from .broker.demo import DemoFeed
from .broker.kiwoom import KiwoomClient, KiwoomFeed
from .inbox import Inbox
from .ledger import Ledger
from .market import Market
from .myaccount import AccountView
from .settings import Settings
from .trading.dca import DcaEngine
from .trading.scalp import ScalpEngine


class Runtime:
    def __init__(self, db, start_thread=True, data_dir=None):
        self.db = db
        self.data_dir = data_dir
        self.port = 8780                   # run.py가 실제 포트로 바꾼다(블로그 구글 로그인이 이 노트북 주소로 돌아온다)
        db.x("CREATE TABLE IF NOT EXISTS notify_log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, cat TEXT NOT NULL, title TEXT, msg TEXT NOT NULL, sent INTEGER NOT NULL DEFAULT 0)")
        _log = db.log

        def log_and_tell(engine, level, msg, ts):          # 엔진 오류는 기록과 함께 휴대폰으로도(같은 오류는 1시간에 한 번)
            _log(engine, level, msg, ts)
            if level == "error":
                try:
                    self.notify(str(msg)[:180], "urgent", "우석World · 엔진 오류", key="err:" + str(msg)[:60], quiet_min=60)
                except Exception:
                    pass
        db.log = log_and_tell
        self.settings = Settings(db)
        self.ledger = Ledger(db)
        self.account = AccountView(self.settings, fx=lambda: self.market.yh_quote("USDKRW=X")["price"])
        self.inbox = Inbox(db, self.ledger, self.settings)
        from .fixed import Fixed
        self.fixed = Fixed(self)
        self.inbox.fixed = self.fixed
        self.market = Market(self, data_dir or ".")
        from .invest import Invest
        self.invest = Invest(self)
        from .ai import AI
        self.ai = AI(self)
        from .aipick import AIPick
        self.aipick = AIPick(self)
        from .dividend import Dividend
        self.dividend = Dividend(self)
        from .evolution import Evolution
        self.evolution = Evolution(self)
        from .autotrade import AutoTrade
        from .replay import Replay
        self.replay = Replay(self)        # 다시 돌려 보기(지난 실제 추천을 바꾼 플랜 값으로)
        from .chatbridge import ChatBridge
        self.chat = ChatBridge(self)      # 자동 개선 AI 복기를 대화창으로 주고받기(질의 → 답 올리기)
        from .fire import Fire
        self.fire = Fire(self)            # 파이어(일찍 은퇴) 계획 — 개인 자료는 DB에만
        from .blog import Blog
        self.blog = Blog(self, data_dir)  # 블로그(이슈형 반자동 블로그) — 대화창으로 글을 받는다(API 안 씀)
        from .team import Team
        self.team = Team(self)            # 블로그(팀): 조사·작성·검수 세 팀이 글을 나눠 맡는다(글은 블로그의 것, 여기는 누가 무엇을 했는지)
        from .gather import Gather
        self.gather = Gather(self, data_dir)        # 수집: Ego Lite로 원하는 정보를 모아 표로(읽기만, 자동은 하루 한 번까지)
        from .eat import Eat
        self.eat = Eat(self, data_dir)    # 먹을 곳: 둘레 음식점을 할인까지 넣은 '실제로 내는 돈'으로 견준다
        from .rulebt import RuleBT
        self.rulebt = RuleBT(self)        # 규칙 추천 과거 시험(AI 안 씀, 스윙·국내)
        from .calmdays import CalmDays
        self.calm = CalmDays(self)        # 지수가 평범했던 날 비율(성적 분석의 참고 카드)
        from .trial import Trial
        self.trial = Trial(self)          # 2주 점검(투자 부분 개선 효과를 숫자로)
        from .healthalert import HealthAlert
        self.hlalert = HealthAlert(self)   # 건강관리 알림(시간표·약·연속 기록·보스·검진·레벨업)
        from .webpush import WebPush
        self.push = WebPush(self)          # 앱 알림(웹 푸시): 홈 화면 앱으로 바로
        self.autotrade = AutoTrade(self)
        from .selfimprove import SelfImprove
        self.selfimp = SelfImprove(self)   # 자동 개선(복기 → 개선안 → 실험 → 승격 → 지켜보기·되돌리기)
        from .payoff import Payoff
        self.payoff = Payoff(self)
        from .trading.sweep import SweepJob
        self.sweep = SweepJob(self, data_dir or ".")
        from .backup import Backup
        self.backup = Backup(self, data_dir)
        self.assets = Assets(db, self.value_of, kiwoom_on=lambda: self.account.configured())
        from .health import Health
        self.health = Health(db)
        from .album import Album
        self.album = Album(db)
        from .remote import Remote
        self.remote = Remote(self)      # 화면 리모콘: 휴대폰에서 노트북 화면 보고 누르기만(켤 때마다 비밀번호, 10분)
        from .myview import MyView
        self.myview = MyView(self)      # 내 의견: 메모 · 제외 목록 · 추천 평가
        from .agenda import Agenda
        self.agenda = Agenda(self)      # 챙길 일 모음 · 캘린더 내보내기(읽기 전용 주소)
        from .riskview import RiskView
        self.riskview = RiskView(self)  # 계좌 전체 위험 보기(읽기 전용)
        from .trend import Trend
        self.trend = Trend(self)        # 검색량 추이(사용자가 네이버 키를 넣었을 때만)
        from .dart import Dart
        self.dart = Dart(self)          # 전자공시 제목(사용자가 인증키를 넣었을 때만)
        from .prep import Prep
        self.prep = Prep(self)          # 넓게 훑기 · 장 시작 전 리서치(돌리는 것은 run.py에서 시작)
        self.ship = None                       # run.py가 붙인다(저장소·data 폴더가 있어야 해서)
        self.feed = None
        self.brokers = {}
        self.errors = {}
        self._feed_key = None
        self._lock = threading.RLock()
        self.rebuild()
        self.scalp = ScalpEngine(self)
        if self.settings.get("scalp_state") != "stopped":  # 화면이 없어진 엔진이 몰래 돌지 않게
            self.settings.update({"scalp_state": "stopped"})
        self.dca = DcaEngine(self)
        self._stop = threading.Event()
        self._last_dca = 0.0
        self._thread = None
        if start_thread:
            self._thread = threading.Thread(target=self._loop, name="moa-engine", daemon=True)
            self._thread.start()
            self.market.warm()

    # ---------- 구성 ----------
    def _client(self, engine):
        k = self.settings.get("kiwoom")[engine]
        return KiwoomClient(k["appkey"], k["secretkey"], k["mock"])

    def rebuild(self):
        with self._lock:
            s = self.settings.all()
            self.errors = {}
            key = (s["data_source"], s["demo_speed"], repr(s["kiwoom"]), repr(s["kiwoom_view"]))
            if key != self._feed_key or self.feed is None:
                feed = None
                if s["data_source"] == "kiwoom":
                    for eng in ("scalp", "dca"):  # 주문 계좌 키 → 없으면 내 계좌(조회 전용) 키로 시세만 받는다
                        k = s["kiwoom"][eng]
                        if k.get("appkey") and k.get("secretkey"):
                            feed = KiwoomFeed(self._client(eng))
                            break
                    if feed is None and self.account.configured():
                        feed = KiwoomFeed(self.account.client())
                    if feed is None:
                        self.errors["feed"] = "키움 시세를 쓰려면 설정에서 키움 키를 넣어 주세요. 지금은 가상 시세로 돌아요"
                if feed is None:
                    feed = DemoFeed(s["demo_speed"])
                self.feed = feed
                self._feed_key = key if not self.errors.get("feed") else None
            brokers = {}
            for eng in ("scalp", "dca"):
                try:
                    if s["trade_mode"][eng] == "kiwoom":
                        client = self._client(eng)
                        if not client.mock and not s["real_orders_allowed"][eng]:
                            raise RuntimeError("키움 실전 주문이 꺼져 있어요. 설정에서 실전 주문을 허용해 주세요")
                        brokers[eng] = KiwoomBroker(client, self.feed)
                    else:
                        brokers[eng] = PaperBroker(self.db, eng, self.feed, s["costs"], s["paper_start_cash"][eng])
                except Exception as e:
                    brokers[eng] = None
                    self.errors[eng] = str(e)
            self.brokers = brokers

    def value_of(self, engine):
        if engine == "kiwoom":
            return self.account.total()
        b = self.brokers.get(engine)
        if b is None:
            raise RuntimeError(self.errors.get(engine) or "계좌가 준비되지 않았어요")
        return b.cash() + sum(h["qty"] * h["price"] for h in b.positions())

    # ---------- 휴대폰 알림(ntfy) ----------
    # 갈래(cat): urgent 꼭 알아야 할 것(손실 한도·주문 실패·보안·엔진 오류) / real 실전 매매·실전 플랜 변화 / daily 장 마감 요약
    #           / paper 모의 매매 하나하나(기본 끔: 요약으로 충분) / ledger 가계부 자동 기록 / info 그 밖(가격 알림·배당·고정비·복기)
    NOTIFY_CATS = {"urgent": ("꼭 알아야 할 것", 5, "rotating_light"), "real": ("실전 자동매매", 4, "chart_with_upwards_trend"),
                   "daily": ("장 마감 요약", 3, "bar_chart"), "paper": ("모의 매매 하나하나", 2, "test_tube"),
                   "ledger": ("가계부 자동 기록", 2, "receipt"), "health": ("건강관리", 3, "seedling"), "blog": ("블로그", 3, "memo"),
                   "info": ("그 밖의 알림", 3, "bell")}
    # 알림 제목 앞 표시: 아이폰 알림 배너는 색을 바꿀 수 없어, 앱마다 다른 그림 문자로 한눈에 가른다
    NOTIFY_MARK = {"urgent": "🚨", "real": "📈", "daily": "📊", "paper": "🧪", "ledger": "🧾", "health": "🌿", "blog": "📝", "info": "🔔"}
    NOTIFY_OFF = ("paper",)          # 기본으로 꺼 둔 갈래

    def notify_on(self, cat):
        conf = self.settings.get("notify") or {}
        return bool(conf.get(cat, cat not in self.NOTIFY_OFF)) or cat == "urgent"

    NOTIFY_LINK = {"urgent": "#invest/auto", "real": "#invest/auto", "daily": "#invest/atlog", "paper": "#invest/auto", "ledger": "#ledger/list", "health": "#health/today", "blog": "#blog/today"}

    def notify(self, msg, cat="info", title=None, key=None, quiet_min=0, force=False, link=None):
        """휴대폰으로 알린다(앱 알림 + ntfy, 켜 둔 쪽 모두). key를 주면 같은 key는 quiet_min분(0이면 하루) 안에 한 번만 보낸다.
        보낸 것·걸러진 것 모두 알림 기록에 남는다. link: 알림을 누르면 열 화면(#구역/화면)."""
        topic = self.settings.get("ntfy_topic")
        now = time.time()
        if key:
            seen = self._notified = getattr(self, "_notified", {})
            last = seen.get(key)
            if last and now - last < (quiet_min or 1440) * 60:
                return False
            seen[key] = now
            if len(seen) > 500:
                for k in sorted(seen, key=seen.get)[:200]:
                    seen.pop(k, None)
        label, prio, tag = self.NOTIFY_CATS.get(cat, self.NOTIFY_CATS["info"])
        push = getattr(self, "push", None)
        devs = push.count() if push is not None else 0
        on = bool(topic or devs) and (force or self.notify_on(cat))
        mark = self.NOTIFY_MARK.get(cat, "🔔")
        # 제목은 짧게(앱 이름은 배너에 따로 나온다) → 배너에 본문이 더 보인다. 앞에 앱 표시(건강 🌿, 투자 📈 …)
        title = str(title or label).replace("우석World · ", "")
        if not title.startswith(mark) and not title[:1] in "🌿📈📊🧪🧾🚨🔔📝":
            title = f"{mark} {title}"
        nid = None
        try:
            nid = self.db.x("INSERT INTO notify_log(ts,cat,title,msg,sent) VALUES(?,?,?,?,?)",
                            (datetime.now().isoformat(timespec="seconds"), cat, title, msg, 1 if on else 0))
            self.db.x("DELETE FROM notify_log WHERE id < (SELECT MAX(id) FROM notify_log) - 300")
        except Exception:
            pass
        if not on:
            return False
        if devs:
            try:
                push.send(title, msg, link or self.NOTIFY_LINK.get(cat, "./"), tag=key or cat, urgent=cat == "urgent", nid=nid)
            except Exception:
                pass
        if not topic:
            return True
        body = {"topic": topic, "message": msg, "title": title, "priority": prio, "tags": [tag]}
        url = (self.settings.get("public_url") or "").strip()
        if url:
            body["click"] = url

        def send():
            try:
                requests.post("https://ntfy.sh/", json=body, timeout=6)
            except Exception:
                pass
        threading.Thread(target=send, daemon=True).start()
        return True

    def notify_log(self, n=40):
        return self.db.q("SELECT id, ts, cat, title, msg, sent FROM notify_log ORDER BY id DESC LIMIT ?", (n,))

    def notify_one(self, nid):
        return self.db.one("SELECT id, ts, cat, title, msg, sent FROM notify_log WHERE id=?", (int(nid),))

    # ---------- 반복 ----------
    def _loop(self):
        while not self._stop.is_set():
            try:
                with self._lock:
                    # 단타 엔진은 화면에서 뺐다(AI 탭 자동매매로 대체 예정). 엔진은 멈춘 채로 둔다.
                    try:
                        self.aipick.check()  # AI 추천 종목 자동 익절·손절(5초마다)
                        self.aipick.evaluate()  # AI 추천 성적 채점(4분마다)
                    except Exception as e:
                        self.db.log("system", "error", f"AI 익절·손절 확인 오류: {e}", datetime.now().isoformat(timespec="seconds"))
                    try:
                        self.autotrade.tick()  # AI 자동매매: 보유 종목 감시·새 매수(5초마다)
                    except Exception as e:
                        self.db.log("system", "error", f"AI 자동매매 오류: {e}", datetime.now().isoformat(timespec="seconds"))
                    if time.time() - self._last_dca > 30:
                        self._last_dca = time.time()
                        try:
                            self.invest.check_alerts()  # 가격 알림
                        except Exception as e:
                            self.db.log("system", "error", f"가격 알림 확인 오류: {e}", datetime.now().isoformat(timespec="seconds"))
                        try:
                            self.fixed.run()  # 고정 지출 자동 기록·알림(5분마다)
                        except Exception as e:
                            self.db.log("system", "error", f"고정 지출 처리 오류: {e}", datetime.now().isoformat(timespec="seconds"))
                        try:
                            self.backup.auto_due()  # 하루 한 번 자동 백업
                        except Exception as e:
                            self.db.log("system", "error", f"자동 백업 오류: {e}", datetime.now().isoformat(timespec="seconds"))
                        try:
                            self.dividend.daily_due()  # 하루 한 번 배당 자료 모으기(뒤에서)
                        except Exception as e:
                            self.db.log("system", "error", f"배당 자료 모으기 오류: {e}", datetime.now().isoformat(timespec="seconds"))
                        try:
                            self.trial.tick()  # 2주 점검 중간·끝 알림(한 번씩)
                        except Exception as e:
                            self.db.log("system", "error", f"2주 점검 오류: {e}", datetime.now().isoformat(timespec="seconds"))
                        try:
                            self.blog.tick()  # 블로그: 하루 한 번 수집·만료·발행 대기열(1분에 한 번)
                        except Exception as e:
                            self.db.log("system", "error", f"블로그 오류: {e}", datetime.now().isoformat(timespec="seconds"))
                        try:
                            self.team.tick()  # 블로그(팀): 원고 따라가기·검수·조회·보고(1분에 한 번, 업무 중지면 아무것도 안 함)
                        except Exception as e:
                            self.db.log("system", "error", f"블로그(팀) 오류: {e}", datetime.now().isoformat(timespec="seconds"))
                        try:
                            self.gather.tick()  # 수집: 정해 둔 시각이 지난 것 하나씩(1분에 한 번)
                        except Exception as e:
                            self.db.log("system", "error", f"수집 오류: {e}", datetime.now().isoformat(timespec="seconds"))
                        try:
                            self.eat.tick()  # 먹을 곳: 하루 한 번 할인 소식 찾기(뒤에서)
                        except Exception as e:
                            self.db.log("system", "error", f"먹을 곳 오류: {e}", datetime.now().isoformat(timespec="seconds"))
                        try:
                            self.hlalert.tick()  # 건강관리 알림(1분에 한 번)
                        except Exception as e:
                            self.db.log("system", "error", f"건강 알림 오류: {e}", datetime.now().isoformat(timespec="seconds"))
                        self.dca.run_due(datetime.now())
                        if datetime.now().strftime("%H:%M") >= "15:40":
                            self.dca.snapshot(date.today())
            except Exception as e:
                try:
                    self.db.log("system", "error", f"엔진 반복 중 오류: {e}", datetime.now().isoformat(timespec="seconds"))
                except Exception:
                    pass
            self._stop.wait(1.0 if self.feed and self.feed.kind == "demo" else 3.0)

    def stop(self):
        self._stop.set()
