"""웹 서버와 API."""
import hmac
import json
import os
import secrets
from datetime import date, datetime
from urllib.parse import quote as urlquote

from flask import Flask, Response, jsonify, make_response, request, send_from_directory

from .assets import AssetError
from .broker.brokers import OrderError
from .ledger import LedgerError
from .market import Cache
from .settings import MASK
from .trading import backtest as BT
from .trading.strategy import STRATEGIES
from .aipick import RULE_WARM as AP_RULE_WARM

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")
FORWARD_HEADERS = ("X-Forwarded-For", "X-Forwarded-Host", "Forwarded", "Tailscale-User-Login",
                   "CF-Connecting-IP", "X-Real-IP", "Ngrok-Trace-Id")
VERSION = "0.1"


def access_token(db):
    tok = db.get_setting("access_token")
    if not tok:
        tok = secrets.token_urlsafe(24)
        db.set_setting("access_token", tok)
    return tok


LOCAL_HOSTS = ("127.0.0.1", "localhost", "[::1]", "::1")


def is_local_direct():
    """이 PC 브라우저에서 바로 연 요청인지(터널·프록시를 거치지 않음).

    주소만 보면 안 된다. 다른 사이트가 이 PC 브라우저를 시켜 보낸 요청(CSRF)이나,
    남의 도메인을 127.0.0.1로 돌려 붙이는 수법(DNS 리바인딩)은 이 PC 요청처럼 보이기 때문이다.
    그래서 접속 주소(Host)가 이 PC이고, 다른 사이트에서 온 요청이 아닐 때만 믿는다.
    """
    if request.remote_addr not in ("127.0.0.1", "::1"):
        return False
    if any(request.headers.get(h) for h in FORWARD_HEADERS):
        return False
    host = (request.host or "").lower()
    host = host if host.startswith("[") and host.endswith("]") else host.rsplit(":", 1)[0] if host.count(":") == 1 else host
    if host not in LOCAL_HOSTS and not host.startswith("[::1]"):
        return False
    if request.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site"):
        return False
    origin = request.headers.get("Origin")
    if origin:
        oh = origin.split("://", 1)[-1].lower()
        oh = oh.rsplit(":", 1)[0] if oh.count(":") == 1 else oh
        if oh not in LOCAL_HOSTS and not oh.startswith("[::1]"):
            return False
    return True


def create_app(rt, updater=None):
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024

    err_seen = {}

    @app.errorhandler(Exception)
    def on_error(e):
        code = getattr(e, "code", None)
        if isinstance(code, int) and 400 <= code < 600 and not isinstance(e, (ValueError, RuntimeError)):
            return jsonify(error=str(getattr(e, "description", e))), code
        known = (LedgerError, AssetError, OrderError, BT.DataError, ValueError, RuntimeError)
        if isinstance(e, known):
            return jsonify(error=str(e)), 400
        import time as _t
        import requests as _rq
        net = isinstance(e, (_rq.RequestException, ConnectionError, TimeoutError))
        # 같은 오류가 화면 새로고침마다 되풀이될 수 있어(시세는 몇 초마다 다시 받는다) 5분에 한 번만 로그에 남긴다
        key, now = (request.path, type(e).__name__), _t.time()
        if now - err_seen.get(key, 0) > 300:
            if len(err_seen) > 300:
                err_seen.clear()
            err_seen[key] = now
            if not net:
                app.logger.exception(e)
            try:
                rt.db.log("system", "error", f"{request.method} {request.path} 처리 실패: {type(e).__name__}: {str(e)[:300]}",
                          datetime.now().isoformat(timespec="seconds"))
            except Exception:
                pass
        if net:  # 바깥 서버(시세·증권사·AI)에 못 닿은 것: 앱 잘못이 아니므로 다시 시도하면 된다
            return jsonify(error="바깥 서버(시세·증권사)에 연결하지 못했어요. 잠시 뒤 다시 시도해 주세요", code="upstream"), 502
        # 내부 오류 문구에는 경로·키 같은 것이 섞일 수 있어 화면에는 종류만 보내고, 자세한 내용은 로그에 남긴다
        return jsonify(error=f"처리하지 못했어요 ({type(e).__name__}). 자세한 내용은 로그에 남겼어요"), 500

    def body():
        return request.get_json(silent=True) or {}

    token = access_token(rt.db)

    def cors_origin():
        origin = request.headers.get("Origin")
        if origin and origin.rstrip("/") in [o.rstrip("/") for o in rt.settings.get("allowed_origins")]:
            return origin
        return None

    from .auth import Auth, AuthError, Throttle
    auth = Auth(rt.db, rt.notify)
    rt.auth = auth
    throttle = Throttle()
    OPEN_PATHS = {"/api/ping", "/api/auth/state", "/api/auth/setup", "/api/auth/unlock"}  # 토큰만 있으면 되는 곳

    def client_id():
        xff = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        return xff or request.headers.get("Tailscale-User-Login") or request.remote_addr or "?"

    @app.before_request
    def guard():
        if not request.path.startswith("/api/"):
            return None
        if request.method == "OPTIONS":  # CORS 사전 요청
            resp = make_response("", 204)
            origin = cors_origin()
            if origin:
                resp.headers["Access-Control-Allow-Origin"] = origin
                resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
                resp.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type, X-Moa-Session, ngrok-skip-browser-warning"
                resp.headers["Access-Control-Expose-Headers"] = "X-File-Name"
                resp.headers["Access-Control-Max-Age"] = "600"
                resp.headers["Vary"] = "Origin"
            return resp
        if is_local_direct():
            return None
        who = client_id()
        w = throttle.wait(who)
        if w:
            return jsonify(error=f"접속 시도가 너무 많아요. {w}초 뒤에 다시 해 주세요", code="throttle", wait=w), 429
        got = request.headers.get("Authorization", "")
        got = got[7:] if got.startswith("Bearer ") else ""
        if not got or not hmac.compare_digest(got.encode(), token.encode()):
            if throttle.fail(who):
                rt.db.log("system", "error", f"틀린 접속 토큰이 반복돼 {who}의 접속을 10분 막았어요", datetime.now().isoformat(timespec="seconds"))
                rt.notify("틀린 접속 토큰으로 여러 번 접속을 시도했어요", "urgent", "우석World · 보안")
            return jsonify(error="접속 토큰이 맞지 않아요. 설정에서 토큰을 다시 넣어 주세요", code="auth"), 401
        throttle.ok(who)
        # 접속 토큰은 맞음 → 이제 앱 비밀번호(잠금) 확인. 문자 자동 기록(단축어)은 넣기만 하므로 토큰만으로 받는다.
        if request.path in OPEN_PATHS or (request.path == "/api/inbox" and request.method == "POST"):
            return None
        if not auth.is_set():
            return jsonify(error="앱 비밀번호를 먼저 만들어 주세요", code="setup"), 401
        if not auth.valid(request.headers.get("X-Moa-Session")):
            return jsonify(error="잠겨 있어요. 비밀번호를 넣어 주세요", code="locked"), 401
        return None

    @app.errorhandler(AuthError)
    def on_auth_error(e):
        return jsonify(error=str(e), code="password", wait=e.wait), 403

    @app.after_request
    def add_cors(resp):
        origin = cors_origin()
        if origin and request.path.startswith("/api/"):
            resp.headers["Access-Control-Allow-Origin"] = origin
            resp.headers["Vary"] = "Origin"
            resp.headers["Access-Control-Expose-Headers"] = "X-File-Name"
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        # 공통 보안 머리말
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(self), payment=()")
        resp.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        return resp

    # ---------- 앱 비밀번호·잠금 ----------
    def sess():
        return request.headers.get("X-Moa-Session")

    def ua_label():
        return (request.headers.get("User-Agent") or "")[:80]

    @app.get("/api/auth/state")
    def auth_state():
        local = is_local_direct()
        return jsonify({**auth.state(sess()), "local": local, "required": not local})

    @app.post("/api/auth/setup")
    def auth_setup():
        return jsonify(session=auth.setup(body().get("password"), ua_label()), **auth.state())

    @app.post("/api/auth/unlock")
    def auth_unlock():
        return jsonify(session=auth.unlock(body().get("password"), ua_label()), lock_after=auth.lock_after())

    @app.post("/api/auth/lock")
    def auth_lock():
        auth.lock(sess(), everywhere=bool(body().get("everywhere")))
        return jsonify(ok=True)

    @app.post("/api/auth/change")
    def auth_change():
        d = body()
        auth.change(d.get("current"), d.get("new"), sess())
        return jsonify(ok=True)

    @app.put("/api/auth/options")
    def auth_options():
        auth.set_lock_after(int(body().get("lock_after") or 0))
        return jsonify(auth.state(sess()))

    @app.post("/api/auth/reset")
    def auth_reset():
        if not is_local_direct():
            return jsonify(error="비밀번호 초기화는 서버 PC(노트북)에서만 할 수 있어요"), 403
        auth.reset()
        return jsonify(ok=True)

    # ---------- 백업·되돌리기 ----------
    def confirm_password():
        """되돌리기·전체 사본처럼 무거운 일은 바깥(휴대폰)에서 할 때 비밀번호를 한 번 더 확인한다."""
        if is_local_direct() or not auth.is_set():
            return None
        try:
            auth.verify(body().get("password"))
        except AuthError as e:
            return jsonify(error=str(e), code="password", wait=e.wait), 403
        return None

    @app.get("/api/backup")
    def backup_status():
        return jsonify({**rt.backup.status(), "local": is_local_direct(), "need_password": auth.is_set() and not is_local_direct(),
                        "can_restart": bool(updater)})

    @app.post("/api/backup")
    def backup_create():
        return jsonify(rt.backup.create("manual", note=body().get("note") or ""))

    @app.put("/api/backup/config")
    def backup_config():
        try:
            return jsonify(rt.backup.set_conf(body(), local=is_local_direct()))
        except PermissionError as e:
            return jsonify(error=str(e)), 403

    @app.delete("/api/backup/<name>")
    def backup_delete(name):
        rt.backup.delete(name)
        return jsonify(ok=True)

    @app.post("/api/backup/<name>/download")
    def backup_download(name):
        full = bool(body().get("full"))
        if full:
            bad = confirm_password()
            if bad:
                return bad
        data = rt.backup.export(name, full=full)
        resp = make_response(data)
        resp.headers["Content-Type"] = "application/octet-stream"
        resp.headers["Content-Disposition"] = f'attachment; filename="{name}"'
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.post("/api/backup/upload")
    def backup_upload():
        f = request.files.get("file")
        if not f:
            return jsonify(error="백업 파일(.db)을 골라 주세요"), 400
        return jsonify(rt.backup.upload(f.stream))

    @app.post("/api/backup/<name>/restore")
    def backup_restore(name):
        bad = confirm_password()
        if bad:
            return bad
        out = rt.backup.restore(name)
        if updater:                            # 되돌린 데이터로 모든 기능을 새로 띄운다(run.bat이 바로 다시 실행)
            rt.stop()
            threading.Timer(1.0, updater.exit_fn).start()
        return jsonify({**out, "restart": bool(updater)})

    # ---------- 화면(GitHub Pages와 같은 파일을 이 서버도 그대로 준다) ----------
    @app.get("/")
    def index():
        return send_from_directory(WEB, "index.html")

    @app.get("/<path:p>")
    def web(p):
        if p.startswith("api/"):
            return jsonify(error="없는 주소예요"), 404
        return send_from_directory(WEB, p)

    # ---------- 연결 ----------
    def version():
        try:
            with open(os.path.join(os.path.dirname(WEB), "VERSION"), encoding="utf-8") as f:
                return f.read().strip()
        except OSError:
            return VERSION

    def build():
        return (updater.state.get("current") if updater else "") or ""

    @app.get("/api/ping")
    def ping():
        return jsonify(ok=True, app="moa", version=version(), build=build(), local=is_local_direct())

    # ---------- 업데이트 ----------
    @app.get("/api/update")
    def update_status():
        if not updater:
            return jsonify(available=False, message="업데이트 기능이 꺼져 있어요", version=version())
        return jsonify({**updater.status(), "version": version()})

    @app.post("/api/update/check")
    def update_check():
        if not updater:
            raise RuntimeError("업데이트 기능이 꺼져 있어요")
        d = body()
        if d.get("apply"):
            ok, msg = updater.apply()
            return jsonify({**updater.status(), "applied": ok, "msg": msg, "version": version()})
        return jsonify({**updater.check(), "version": version()})

    @app.put("/api/update/auto")
    def update_auto():
        rt.settings.update({"auto_update": bool(body().get("auto"))})
        return jsonify(ok=True)

    @app.get("/api/connect-info")
    def connect_info():
        if not is_local_direct():
            return jsonify(error="이 정보는 서버 PC에서만 볼 수 있어요"), 403
        return jsonify(token=token, public_url=rt.settings.get("public_url"),
                       pages_url="https://icekenma.github.io/moa/",
                       allowed_origins=rt.settings.get("allowed_origins"))

    @app.post("/api/connect-info/rotate")
    def rotate():
        nonlocal token
        if not is_local_direct():
            return jsonify(error="토큰은 서버 PC에서만 바꿀 수 있어요"), 403
        token = secrets.token_urlsafe(24)
        rt.db.set_setting("access_token", token)
        auth.lock(everywhere=True)  # 토큰을 바꾸면 열려 있던 기기도 모두 잠근다
        return jsonify(token=token)

    # ---------- 홈 ----------
    @app.get("/api/home")
    def home():
        month = date.today().strftime("%Y-%m")
        sc = rt.scalp.status()
        dc = rt.dca.status()
        acct = rt.account.snapshot() if rt.account.configured() else {"configured": False}
        return jsonify(
            account={k: acct.get(k) for k in ("configured", "ok", "error", "total", "eval", "pnl", "pnl_pct", "cash", "updated_at", "server")},
            ledger=rt.ledger.summary(month), recent=rt.ledger.recent(5),
            assets=rt.assets.overview(),
            scalp={k: sc[k] for k in ("state", "mode_label", "today", "error", "data_source")},
            ai=rt.aipick.today(), auto=rt.autotrade.brief(), payoff=rt.payoff.brief(),
            dca={"schedule": dc["schedule"], "monthly": dc["monthly"], "value": dc["value"],
                 "gain": dc["gain"], "gain_pct": dc["gain_pct"], "plans": len(dc["plans"])},
            feed_error=rt.errors.get("feed"))

    # ---------- 가계부 ----------
    @app.get("/api/ledger")
    def ledger():
        month = request.args.get("month") or date.today().strftime("%Y-%m")
        try:
            soon = [x for x in rt.fixed.summary()["upcoming"] if 0 <= x["d"] <= 5 and x["status"] == "due" and x["kind"] == "out"]
        except Exception:
            soon = []
        return jsonify(fixed_soon=soon[:5], summary=rt.ledger.summary(month), rows=rt.ledger.rows(month, request.args.get("kind")),
                       categories=rt.ledger.categories())

    @app.get("/api/ledger/trend")
    def ledger_trend():
        return jsonify(rt.ledger.trend(max(1, min(24, int(request.args.get("months") or 6)))))

    @app.get("/api/timeline")
    def timeline():
        """홈 > 최근 활동: 가계부·주문·적립·엔진·업데이트 기록을 시간순으로."""
        items = []
        for t in rt.db.q("SELECT t.*, c.name AS category FROM transactions t LEFT JOIN categories c "
                         "ON c.id=t.category_id ORDER BY t.id DESC LIMIT 20"):
            items.append({"ts": t["created_at"], "kind": "ledger", "title": t["memo"] or t["category"] or "내역",
                          "sub": f"{t['category'] or '분류 없음'} · {t['date'][5:].replace('-', '.')}",
                          "amount": None if t.get("transfer") else (t["amount"] if t["kind"] == "in" else -t["amount"]),
                          "tx": {k: t.get(k) for k in ("id", "date", "kind", "amount", "memo", "category", "method", "transfer")}})
        eng_name = {"scalp": "기본 계좌", "dca": "적립"}
        for o in rt.db.q("SELECT * FROM orders ORDER BY id DESC LIMIT 20"):
            items.append({"ts": o["ts"], "kind": "order", "title": f"{o['name'] or o['code']} {'매수' if o['side'] == 'buy' else '매도'}",
                          "sub": f"{eng_name.get(o['engine'], o['engine'])} · {o['qty']}주 · {o['msg']}",
                          "side": o["side"], "price": o["fill_price"],
                          "order": {k: o.get(k) for k in ("ts", "engine", "mode", "code", "name", "side", "qty", "price", "status",
                                                           "fill_price", "broker_no", "msg")}})
        for r in rt.db.q("SELECT r.*, p.name FROM dca_runs r LEFT JOIN dca_plans p ON p.id=r.plan_id "
                         "WHERE r.status != 'done' ORDER BY r.id DESC LIMIT 10"):
            items.append({"ts": r["run_ts"], "kind": "warn", "title": f"{r['name'] or '적립'} 매수 {'건너뜀' if r['status'] == 'skipped' else '실패'}",
                          "sub": r["msg"], "href": "#invest/dca"})
        for l in rt.db.q("SELECT * FROM engine_log WHERE level != 'info' OR engine='system' ORDER BY id DESC LIMIT 20"):
            items.append({"ts": l["ts"], "kind": "update" if l["engine"] == "system" and l["level"] == "info" else "warn",
                          "title": {"system": "시스템", "scalp": "단타 엔진", "dca": "적립"}.get(l["engine"], l["engine"]),
                          "sub": l["msg"]})
        items.sort(key=lambda x: x["ts"] or "", reverse=True)
        return jsonify(items[:60])

    @app.post("/api/tx")
    def tx_add():
        return jsonify(id=rt.ledger.add(body()))

    @app.put("/api/tx/<int:tid>")
    def tx_put(tid):
        rt.ledger.update(tid, body())
        return jsonify(ok=True)

    @app.delete("/api/tx/<int:tid>")
    def tx_del(tid):
        rt.ledger.delete(tid)
        return jsonify(ok=True)

    @app.post("/api/categories")
    def cat_save():
        return jsonify(id=rt.ledger.save_category(body()))

    @app.delete("/api/categories/<int:cid>")
    def cat_del(cid):
        rt.ledger.delete_category(cid)
        return jsonify(ok=True)

    # ---------- 자산 ----------
    @app.get("/api/assets")
    def assets():
        o = rt.assets.overview()
        o["goal"] = rt.settings.get("networth_goal")
        return jsonify(o)

    @app.post("/api/accounts")
    def acct_save():
        return jsonify(id=rt.assets.save(body()))

    @app.delete("/api/accounts/<int:aid>")
    def acct_del(aid):
        rt.assets.delete(aid)
        return jsonify(ok=True)

    # ---------- 갚기 목표 ----------
    @app.get("/api/payoff")
    def payoff_get():
        return jsonify(rt.payoff.state())

    @app.put("/api/payoff")
    def payoff_set():
        return jsonify(rt.payoff.set_goal(body()))

    @app.post("/api/payoff/log")
    def payoff_add():
        return jsonify(rt.payoff.add(body()))

    @app.delete("/api/payoff/log/<int:lid>")
    def payoff_del(lid):
        return jsonify(rt.payoff.delete(lid))

    @app.put("/api/goal")
    def goal():
        rt.settings.update({"networth_goal": max(0, int(body().get("goal") or 0))})
        return jsonify(ok=True)

    # ---------- 주식 ----------
    stocks_cache = Cache()

    @app.get("/api/stocks")
    def stocks():
        # 키움 계좌면 잔고 조회가 1~2초 걸려서, 직전 결과를 바로 주고 뒤에서 새로 받는다
        d = dict(stocks_cache.get("s", 2, stocks_payload, stale=60))
        d["orders"] = rt.db.q("SELECT * FROM orders ORDER BY id DESC LIMIT 30")
        return jsonify(d)

    def stocks_payload():
        out = []
        st = rt.settings.all()
        same = (st["trade_mode"]["scalp"] == st["trade_mode"]["dca"] == "kiwoom"
                and st["kiwoom"]["scalp"].get("appkey") == st["kiwoom"]["dca"].get("appkey")
                and bool(st["kiwoom"]["scalp"].get("mock")) == bool(st["kiwoom"]["dca"].get("mock")))
        for eng, label in (("scalp", "기본 계좌"), ("dca", "장기투자 계좌")):
            b = rt.brokers.get(eng)
            item = {"engine": eng, "label": label, "error": rt.errors.get(eng),
                    "mode_label": b.label if b else None, "holdings": [], "cash": None}
            if eng == "dca" and same and b:  # 두 엔진이 같은 키움 계좌 키를 쓰면 한 번만 조회해 겹쳐 보이지 않게
                item.update(same_as="scalp", cash=out[0]["cash"], error=out[0]["error"])
                out.append(item)
                continue
            if b:
                try:
                    item["cash"] = b.cash()
                    for h in b.positions():
                        h["value"] = int(h["qty"] * h["price"])
                        h["pnl"] = int((h["price"] - h["avg_price"]) * h["qty"])
                        h["pnl_pct"] = round((h["price"] / h["avg_price"] - 1) * 100, 2) if h["avg_price"] else 0
                        item["holdings"].append(h)
                except Exception as e:
                    item["error"] = f"잔고 조회 실패: {e}"
                cl = getattr(b, "client", None)
                if cl is not None:  # 키움 계좌면 미국주식 잔고·달러 예수금도
                    try:
                        item["us_holdings"] = cl.us_holdings()
                        item["us_cash"] = cl.us_cash()
                    except Exception as e:
                        item["us_error"] = f"미국 잔고 조회 실패: {e}"
            out.append(item)
        return dict(accounts=out, data_source=rt.feed.kind,
                    market_open=rt.feed.market_open(), now=rt.feed.now().isoformat(timespec="minutes"))

    @app.get("/api/quote/<code>")
    def quote(code):
        return jsonify(rt.feed.quote(code))

    @app.post("/api/order")
    def order():
        d = body()
        eng = d.get("engine")
        b = rt.brokers.get(eng)
        if b is None:
            raise OrderError(rt.errors.get(eng) or "계좌를 골라 주세요")
        if d.get("market") == "us":
            return us_order(eng, b, d)
        code = "".join(ch for ch in str(d.get("code", "")) if ch.isalnum())
        if len(code) != 6:
            raise OrderError("종목코드 6자리를 넣어 주세요")
        try:
            qty = int(d.get("qty") or 0)
            price = int(str(d["price"]).replace(",", "")) if d.get("price") not in (None, "") else None
        except ValueError:
            raise OrderError("수량과 가격은 숫자로 넣어 주세요")
        if qty <= 0:
            raise OrderError("수량은 1주 이상이어야 해요")
        side = d.get("side")
        if side not in ("buy", "sell"):
            raise OrderError("매수인지 매도인지 골라 주세요")
        with rt._lock:
            res = (b.buy if side == "buy" else b.sell)(code, qty, price)
            rt.db.x("INSERT INTO orders(ts,engine,mode,code,name,side,qty,price,status,fill_price,broker_no,msg) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (rt.feed.now().isoformat(timespec="seconds"), eng, b.mode, code, res["name"], side, qty, price,
                     res["status"], res["fill_price"], res.get("broker_no", ""), "직접 주문"))
        stocks_cache.d.clear()
        return jsonify(res)

    # ---------- 미국주식 주문(키움 계좌만) ----------
    def us_client(b):
        cl = getattr(b, "client", None)
        if cl is None:
            raise OrderError("미국 주식은 키움 계좌로만 주문할 수 있어요. 설정 → 계좌 연결 → 자동매매 주문 계좌에서 주문 방식을 '키움으로 주문'으로 바꿔 주세요")
        return cl

    def us_sym(x):
        sym = (x or "").strip().upper()
        if not sym or len(sym) > 10 or not all(ch.isalnum() or ch in ".-" for ch in sym):
            raise OrderError("미국 종목 기호(예: AAPL)를 넣어 주세요")
        return sym

    def us_hint(msg):
        """키움 미국 주문 거절 사유에 바로 할 일을 붙인다(계좌 쪽 설정이라 앱에서 대신 못 하는 것들)."""
        tips = [("571771", "키움에서 '해외증권 위험고지' 확인이 한 번 필요해요. 영웅문S# → 메뉴 → 해외주식 → 해외주식 위험고지(또는 키움 홈페이지 → 해외주식 → 위험고지 확인)에서 동의한 뒤 다시 주문하세요."),
                ("위험고지", "키움에서 '해외증권 위험고지' 확인이 한 번 필요해요. 영웅문S# 해외주식 메뉴에서 동의한 뒤 다시 주문하세요."),
                ("주문가능", "달러가 부족해요. 영웅문S#에서 환전하거나 '원화주문(통합증거금)' 서비스를 신청하세요."),
                ("증거금", "달러가 부족해요. 영웅문S#에서 환전하거나 '원화주문(통합증거금)' 서비스를 신청하세요."),
                ("약정", "해외주식 거래 약정(신청)이 필요해요. 영웅문S# → 해외주식 → 해외주식 거래 신청을 먼저 해 주세요.")]
        for k, t in tips:
            if k in msg:
                return f"{t}\n(키움 응답: {msg})"
        return msg

    def us_order(eng, b, d):
        cl = us_client(b)
        sym = us_sym(d.get("code"))
        try:
            qty = int(d.get("qty") or 0)
            price = float(str(d["price"]).replace(",", "")) if d.get("price") not in (None, "") else None
        except ValueError:
            raise OrderError("수량과 가격은 숫자로 넣어 주세요")
        if qty <= 0:
            raise OrderError("수량은 1주 이상이어야 해요")
        if price is not None and price <= 0:
            raise OrderError("가격을 확인해 주세요")
        side = d.get("side")
        if side not in ("buy", "sell"):
            raise OrderError("매수인지 매도인지 골라 주세요")
        exch = d.get("exch") or d.get("exchange") or None  # ND/NY/NA 또는 공개 시세의 거래소 이름(NMS 등)을 힌트로
        with rt._lock:
            try:
                no, exch = cl.us_order(side, sym, qty, price, exch)
            except Exception as e:
                raise OrderError(us_hint(str(e)))
            est = price
            if est is None:
                try:
                    est = cl.us_quote(sym, exch)["price"]
                except Exception:
                    est = None
            name = d.get("name") or sym
            rt.db.x("INSERT INTO orders(ts,engine,mode,code,name,side,qty,price,status,fill_price,broker_no,msg) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (rt.feed.now().isoformat(timespec="seconds"), eng, b.mode, sym, name, side, qty, price,
                     "accepted", est, f"{no}|{exch}", "미국 직접 주문(달러)"))
        stocks_cache.d.clear()
        return jsonify(status="accepted", fill_price=est, broker_no=no, name=name, market="us", exch=exch)

    @app.get("/api/us/quote/<sym>")
    def us_quote_api(sym):
        """주문 창용 미국 현재가: 키움 실시간 → 안 되면 공개 시세(지연)."""
        sym = us_sym(sym)
        eng = request.args.get("engine")
        cl = getattr(rt.brokers.get(eng), "client", None) or rt.market.kr_client()
        if cl is not None:
            try:
                return jsonify(cl.us_quote(sym))
            except Exception as e:
                err = str(e)
        else:
            err = "키움 연결 없음"
        q = dict(rt.market.yh_quote(sym))
        q.update(delayed=True, live=False, note=err)
        return jsonify(q)

    # ---------- 미체결 주문·취소 ----------
    def same_account():
        st = rt.settings.all()
        return (st["trade_mode"]["scalp"] == st["trade_mode"]["dca"] == "kiwoom"
                and st["kiwoom"]["scalp"].get("appkey") == st["kiwoom"]["dca"].get("appkey")
                and bool(st["kiwoom"]["scalp"].get("mock")) == bool(st["kiwoom"]["dca"].get("mock")))

    def settle_orders(eng, ok_kr, ok_us, items, cl=None):
        """오늘 '접수' 주문을 키움 체결 내역과 맞춰 실제 체결가·체결 수량을 반영한다.
        체결 내역 조회가 안 되면 미체결 목록에 없는 주문을 체결로만 표시한다(가격은 예상가 유지)."""
        today = rt.feed.now().date().isoformat()
        open_nos = {str(o["ord_no"]).lstrip("0") for o in items}
        engines = ("scalp", "dca") if eng == "scalp" and same_account() else (eng,)
        rows = rt.db.q("SELECT id, code, qty, broker_no, msg FROM orders WHERE status IN ('accepted','partial') AND ts >= ? "
                       "AND engine IN (%s)" % ",".join("?" * len(engines)), (today,) + engines)
        if not rows:
            return
        fills = {"kr": None, "us": None}
        if cl is not None:
            try:
                fills["kr"] = cl.fills_today()
            except Exception:
                pass
            if any(not str(o["code"]).isdigit() for o in rows):
                try:
                    fills["us"] = cl.us_fills_today()
                except Exception:
                    pass
        for o in rows:
            no = str(o["broker_no"] or "").split("|")[0].lstrip("0")
            us = not str(o["code"]).isdigit()
            if not no:
                continue
            f = (fills["us"] if us else fills["kr"])
            if f is not None and no in f:
                st = "filled" if f[no]["qty"] >= o["qty"] else "partial"
                unit = "달러" if us else "원"
                px = f[no]["price"]
                msg = (o["msg"] or "").split(" · 체결")[0] + f" · 체결 {f[no]['qty']}주 {px:,.2f}{unit}" if us else \
                      (o["msg"] or "").split(" · 체결")[0] + f" · 체결 {f[no]['qty']}주 {px:,.0f}{unit}"
                rt.db.x("UPDATE orders SET status=?, fill_price=?, msg=? WHERE id=?", (st, px, msg, o["id"]))
            elif ((us and ok_us) or (not us and ok_kr)) and no not in open_nos:  # 체결 내역엔 아직 없지만 미체결도 아님
                rt.db.x("UPDATE orders SET status='filled' WHERE id=?", (o["id"],))

    @app.get("/api/orders/open")
    def orders_open():
        out, errors = [], {}
        for eng in ("scalp", "dca"):
            if eng == "dca" and same_account():
                continue
            b = rt.brokers.get(eng)
            if b is None:
                continue
            mine, ok_kr, ok_us = [], False, False
            try:
                mine += [dict(o, engine=eng, market="kr") for o in b.unfilled()]
                ok_kr = True
            except Exception as e:
                errors[eng] = f"미체결 조회 실패: {e}"
            cl = getattr(b, "client", None)
            if cl is not None:
                try:
                    mine += [dict(o, engine=eng) for o in cl.us_unfilled()]
                    ok_us = True
                except Exception as e:
                    errors.setdefault(eng, f"미국 미체결 조회 실패: {e}")
                try:
                    settle_orders(eng, ok_kr, ok_us, mine, cl)
                except Exception:
                    pass
            out += mine
        return jsonify(items=out, errors=errors)

    @app.post("/api/orders/cancel")
    def orders_cancel():
        d = body()
        eng = d.get("engine")
        b = rt.brokers.get(eng)
        if b is None:
            raise OrderError(rt.errors.get(eng) or "계좌를 골라 주세요")
        ord_no = "".join(ch for ch in str(d.get("ord_no", "")) if ch.isalnum())
        us = d.get("market") == "us"
        code = us_sym(d.get("code")) if us else "".join(ch for ch in str(d.get("code", "")) if ch.isalnum())
        if not ord_no or (not us and len(code) != 6):
            raise OrderError("취소할 주문을 다시 골라 주세요")
        with rt._lock:
            if us:
                try:
                    no = us_client(b).us_cancel(ord_no, code, d.get("exch") if d.get("exch") in ("ND", "NY", "NA") else None)
                except OrderError:
                    raise
                except Exception as e:
                    raise OrderError(str(e))
                rt.db.x("UPDATE orders SET status='cancelled' WHERE broker_no LIKE ? AND engine=?", (ord_no + "|%", eng))
            else:
                no = b.cancel(ord_no, code)
            rt.db.x("UPDATE orders SET status='cancelled' WHERE broker_no=? AND engine=?", (ord_no, eng))
            rt.db.x("INSERT INTO orders(ts,engine,mode,code,name,side,qty,price,status,fill_price,broker_no,msg) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (rt.feed.now().isoformat(timespec="seconds"), eng, b.mode, code, d.get("name") or code,
                     d.get("side") if d.get("side") in ("buy", "sell") else "buy", int(d.get("left") or 0), None,
                     "cancel", None, no, f"주문 취소(원주문 {ord_no})"))
        stocks_cache.d.clear()
        return jsonify(ok=True, ord_no=no)

    # ---------- 문자·알림톡 자동 기록 ----------
    @app.post("/api/inbox")
    def inbox_in():
        """아이폰 단축어가 문자를 받는 순간 보내는 곳. 금융 알림이 아니면 저장하지 않는다."""
        d = request.get_json(silent=True)
        if d is None:  # 단축어가 본문을 그냥 텍스트로 보낸 경우
            d = {"text": request.get_data(as_text=True)}
        text = str(d.get("text") or d.get("message") or "")[:2000]
        if not text.strip():
            raise ValueError("메시지 내용이 비어 있어요")
        r = rt.inbox.ingest(text, (d.get("source") or "sms")[:20])
        if not r:
            return jsonify(ok=True, financial=False)
        if r.get("status") == "added":
            sign = "+" if r["action"] in ("income", "cancel") else "-"
            rt.notify(f"{r['merchant'] or r['issuer']} {sign}{r['amount']:,}원 자동 기록", "ledger")
        return jsonify(ok=True, financial=True, item=r)

    @app.get("/api/inbox")
    def inbox_list():
        return jsonify(rt.inbox.list())

    @app.post("/api/inbox/<int:iid>/apply")
    def inbox_apply(iid):
        d = body()
        return jsonify(rt.inbox.apply(iid, d.get("category"), transfer=bool(d.get("transfer"))))

    @app.post("/api/inbox/<int:iid>/ignore")
    def inbox_ignore(iid):
        rt.inbox.ignore(iid)
        return jsonify(ok=True)

    @app.post("/api/inbox/import")
    def inbox_import():
        if request.files.get("file"):
            text = request.files["file"].read().decode("utf-8-sig", errors="replace")
        else:
            text = str(body().get("text") or "")
        if not text.strip():
            raise ValueError("가져올 내용이 없어요")
        return jsonify(rt.inbox.import_bulk(text[:5_000_000]))

    @app.put("/api/inbox/names")
    def inbox_names():
        names = [n.strip()[:20] for n in (body().get("names") or []) if isinstance(n, str) and len(n.strip()) >= 2][:5]
        rt.settings.update({"my_names": names})
        return jsonify(names=names, retagged=rt.inbox.retag())

    @app.put("/api/inbox/auto")
    def inbox_auto():
        d = body()
        rt.settings.update({"inbox_auto": {k: bool(d[k]) for k in ("card", "income", "outflow") if k in d}})
        return jsonify(ok=True)

    # ---------- 계좌 연결(한곳에서 보기) ----------
    @app.get("/api/connections")
    def connections():
        acct = rt.account.snapshot() if rt.account.configured() else {"configured": False}
        last = rt.db.one("SELECT received_at FROM inbox ORDER BY id DESC LIMIT 1")
        s = rt.settings.all()
        return jsonify(
            kiwoom=acct,
            banks=rt.inbox.bank_status(),
            inbox={"last_at": last["received_at"] if last else None, **{k: v for k, v in rt.inbox.list(1).items() if k != "items"}},
            trading={e: {"mode": s["trade_mode"][e], "label": (rt.brokers[e].label if rt.brokers.get(e) else None),
                         "error": rt.errors.get(e)} for e in ("scalp", "dca")})

    # ---------- 시세(국내·미국) ----------
    def mkt_arg(m):
        if m not in ("kr", "us"):
            raise ValueError("시장은 kr 또는 us예요")
        return m

    def sym_arg(m, s):
        s = (s or "").strip().upper()
        if m == "kr":
            s = "".join(ch for ch in s if ch.isalnum())
            if len(s) != 6:
                raise ValueError("국내 종목코드는 6자리예요")
        elif not s or len(s) > 12 or not all(ch.isalnum() or ch in ".-^=" for ch in s):
            raise ValueError("미국 종목 기호를 확인해 주세요")
        return s

    @app.get("/api/market/overview")
    def market_overview():
        return jsonify(rt.market.overview(mkt_arg(request.args.get("mkt", "kr"))))

    @app.get("/api/market/quote/<m>/<sym>")
    def market_quote(m, sym):
        m = mkt_arg(m); sym = sym_arg(m, sym)
        q = dict(rt.market.kr_quote(sym) if m == "kr" else rt.market.us_live(sym))
        q["watched"] = sym in rt.market.watch()[m]
        q["holding"] = rt.market.holding(sym) if m == "kr" else rt.market.us_holding(sym)
        if m == "us" and not q.get("fx"):
            try:
                q["fx"] = rt.market.yh_quote("USDKRW=X")["price"]
            except Exception:
                q["fx"] = None
        return jsonify(q)

    @app.get("/api/market/chart/<m>/<sym>")
    def market_chart(m, sym):
        m = mkt_arg(m); sym = sym_arg(m, sym)
        rng = request.args.get("range", "1d")
        if rng not in ("1d", "1m", "3m", "1y"):
            raise ValueError("기간을 골라 주세요")
        return jsonify(rt.market.kr_chart(sym, rng) if m == "kr" else rt.market.yh_chart(sym, rng))

    @app.get("/api/market/search")
    def market_search():
        m = mkt_arg(request.args.get("mkt", "kr"))
        q = (request.args.get("q") or "").strip()[:30]
        if not q:
            return jsonify([])
        return jsonify(rt.market.kr_search(q) if m == "kr" else rt.market.us_search(q))

    @app.get("/api/market/picks")
    def market_picks():
        m = mkt_arg(request.args.get("mkt", "kr"))
        syms = [x.strip().upper()[:12] for x in (request.args.get("syms") or "").split(",") if x.strip()]
        return jsonify(rt.market.picks(m, syms))

    @app.post("/api/market/watch")
    def market_watch():
        d = body()
        m = mkt_arg(d.get("mkt")); sym = sym_arg(m, d.get("sym"))
        return jsonify(rt.market.set_watch(m, sym, bool(d.get("on"))))

    @app.get("/api/market/diag")
    def market_diag():
        return app.response_class(json.dumps(rt.market.diag(), ensure_ascii=False, default=str, indent=1),
                                  mimetype="application/json")

    # ---------- 내 의견: 메모 · 제외 목록 · 추천 평가 ----------
    @app.get("/api/myview")
    def myview_get():
        return jsonify(rt.myview.view())

    @app.post("/api/myview/note")
    def myview_note():
        try:
            return jsonify(rt.myview.add_note(body()))
        except ValueError as e:
            return jsonify(error=str(e)), 400

    @app.delete("/api/myview/note/<int:nid>")
    def myview_note_del(nid):
        return jsonify(rt.myview.del_note(nid))

    @app.post("/api/myview/block")
    def myview_block():
        try:
            return jsonify(rt.myview.add_block(body()))
        except ValueError as e:
            return jsonify(error=str(e)), 400

    @app.delete("/api/myview/block/<mkt>/<sym>")
    def myview_block_del(mkt, sym):
        return jsonify(rt.myview.del_block(mkt, sym))

    @app.post("/api/ai/vote")
    def ai_vote():
        try:
            return jsonify(rt.myview.vote(body()))
        except ValueError as e:
            return jsonify(error=str(e)), 400

    # ---------- 챙길 일 · 캘린더 내보내기 ----------
    @app.get("/api/agenda")
    def agenda_get():
        return jsonify(dict(rt.agenda.brief(), path=f"/cal/{rt.agenda.token()}.ics"))

    @app.put("/api/agenda")
    def agenda_put():
        d = request.get_json(silent=True) or {}
        rt.agenda.save_conf(d)
        if d.get("renew"):
            rt.agenda.token(renew=True)            # 예전 구독 주소는 이때부터 끊긴다
        return jsonify(dict(rt.agenda.brief(), path=f"/cal/{rt.agenda.token()}.ics"))

    @app.get("/cal/<tok>.ics")
    def agenda_ics(tok):
        # 캘린더 앱은 머리글(Authorization)을 못 붙여서, 주소에 든 읽기 전용 열쇠로만 확인한다(앱 접속 토큰과 다른 값)
        if not rt.agenda.token_ok(tok):
            return "", 404
        return app.response_class(rt.agenda.ics(), mimetype="text/calendar", headers={"Cache-Control": "no-store"})

    # ---------- 계좌 전체 위험 보기(읽기 전용) ----------
    @app.get("/api/risk")
    def risk_view():
        return jsonify(rt.riskview.snapshot())

    # ---------- 전자공시(DART): 연결 상태 ----------
    @app.get("/api/dart")
    def dart_status():
        return jsonify(dict(rt.dart.status(fresh=request.args.get("fresh") == "1"), trend=rt.trend.status()))

    @app.post("/api/trend/test")
    def trend_test():
        r = rt.trend.ratios(["삼성전자"])
        try:                                     # v7.33: 같은 키로 가게 찾기(지역 검색)도 되는지
            loc = {"ok": True, "n": len(rt.blog._local("스타벅스 강남구"))}
        except Exception as e:                   # noqa: BLE001
            loc = {"ok": False, "error": str(e)[:120]}
        return jsonify(dict(rt.trend.status(), sample=r, local=loc))

    # ---------- 장 시작 전 준비: 넓게 훑기 · 리서치 메모 ----------
    @app.get("/api/prep")
    def prep_status():
        return jsonify(rt.prep.status("us" if request.args.get("mkt") == "us" else "kr"))

    @app.post("/api/prep/scan")
    def prep_scan():
        if rt.market.kr_client() is None:
            return jsonify(error="키움 계좌를 연결해야 훑을 수 있어요"), 400
        started = rt.prep._spawn("scan", lambda: rt.prep.scan("kr"))
        return jsonify(ok=True, started=started)

    @app.put("/api/prep")
    def prep_conf():
        d = request.get_json(silent=True) or {}
        rt.settings.update({"prep": {k: bool(d[k]) for k in ("scan", "brief") if k in d}})
        return jsonify(rt.prep.status("kr"))

    # ---------- 노트북의 공인 IP(키움 IP 등록용) ----------
    @app.get("/api/net/ip")
    def net_ip():
        from .netinfo import public_ip
        ip, at = public_ip(force=request.args.get("force") == "1")
        if not ip:
            raise ValueError("노트북의 인터넷 주소를 알아내지 못했어요. 노트북 인터넷 연결을 확인해 주세요")
        return jsonify(ip=ip, at=datetime.fromtimestamp(at).isoformat(timespec="seconds"))

    # ---------- 내 계좌(조회 전용) ----------
    @app.get("/api/myaccount")
    def myaccount():
        return jsonify(rt.account.snapshot(force=request.args.get("force") == "1"))

    @app.post("/api/myaccount/test")
    def myaccount_test():
        if not rt.account.configured():
            raise ValueError("설정에서 내 계좌 앱키와 시크릿키를 먼저 넣어 주세요")
        s = rt.account.snapshot(force=True)
        if not s.get("ok"):
            raise RuntimeError(s.get("error") or "연결하지 못했어요")
        return jsonify(s)

    # ---------- 단타 ----------
    @app.get("/api/scalp")
    def scalp():
        s = rt.settings.all()
        st = rt.scalp.status()
        st["config"] = {k: s[k] for k in ("strategy", "exit", "risk", "watchlist", "costs")}
        st["strategies"] = {k: v["label"] for k, v in STRATEGIES.items()}
        st["names"] = {c: rt.feed.name(c) for c in s["watchlist"]}
        return jsonify(st)

    @app.post("/api/scalp/control")
    def scalp_control():
        with rt._lock:
            rt.scalp.control(body().get("action"))
        return jsonify(ok=True)

    @app.put("/api/scalp/config")
    def scalp_config():
        d = body()
        patch = {}
        if "strategy" in d:
            if d["strategy"].get("name") not in STRATEGIES:
                raise ValueError("전략을 골라 주세요")
            patch["strategy"] = d["strategy"]
        for k in ("exit", "risk"):
            if k in d:
                patch[k] = d[k]
        if "watchlist" in d:
            wl = []
            for c in d["watchlist"]:
                c = "".join(ch for ch in str(c) if ch.isalnum())
                if len(c) == 6 and c not in wl:
                    wl.append(c)
            if not wl:
                raise ValueError("감시 종목을 하나 이상 넣어 주세요")
            patch["watchlist"] = wl[:30]
        rt.settings.update(patch)
        return jsonify(ok=True)

    @app.post("/api/backtest")
    def backtest():
        s = rt.settings.all()
        cfg = {k: s[k] for k in ("strategy", "exit", "risk", "costs")}
        if request.files.get("file"):
            code = (request.form.get("code") or "CSV").strip()[:12]
            if request.form.get("strategy"):
                import json
                over = json.loads(request.form["strategy"])
                cfg["strategy"] = over
            text = request.files["file"].read().decode("utf-8-sig", errors="replace")
            days = BT.parse_csv(text)
            data = {d: {code: bars} for d, bars in days.items()}
        else:
            d = body()
            if d.get("strategy"):
                cfg["strategy"] = d["strategy"]
            if d.get("exit"):
                cfg["exit"] = d["exit"]
            if d.get("risk"):
                cfg["risk"] = d["risk"]
            n = max(5, min(250, int(d.get("days") or 60)))
            data = BT.demo_dataset(s["watchlist"], n)
        if not data:
            raise BT.DataError("백테스트할 분봉이 없어요")
        res = BT.run(data, cfg)
        res["trades"] = res["trades"][-300:]
        return jsonify(res)

    # ---------- 투자 화면(홈·호가·캔들·체결·정보·랭킹·알림) ----------
    @app.get("/api/invest/home")
    def invest_home():
        return jsonify(rt.invest.home())

    @app.get("/api/invest/book/<m>/<sym>")
    def invest_book(m, sym):
        m = mkt_arg(m)
        return jsonify(rt.invest.orderbook(m, sym_arg(m, sym)))

    @app.get("/api/invest/ticks/<m>/<sym>")
    def invest_ticks(m, sym):
        m = mkt_arg(m)
        return jsonify(rt.invest.ticks(m, sym_arg(m, sym)))

    @app.get("/api/invest/candles/<m>/<sym>")
    def invest_candles(m, sym):
        m = mkt_arg(m)
        try:
            n = int(request.args.get("n") or 120)
        except ValueError:
            n = 120
        return jsonify(rt.invest.candles(m, sym_arg(m, sym), request.args.get("tf", "d"), n))

    @app.get("/api/invest/info/<m>/<sym>")
    def invest_info(m, sym):
        m = mkt_arg(m)
        return jsonify(rt.invest.info(m, sym_arg(m, sym)))

    @app.get("/api/invest/rank")
    def invest_rank():
        return jsonify(rt.invest.ranking(mkt_arg(request.args.get("mkt", "kr")), request.args.get("kind", "value")))

    @app.get("/api/invest/alerts")
    def invest_alerts():
        return jsonify(rt.invest.alerts())

    @app.post("/api/invest/alerts")
    def invest_alert_add():
        return jsonify(id=rt.invest.add_alert(body()))

    @app.delete("/api/invest/alerts/<int:aid>")
    def invest_alert_del(aid):
        rt.invest.del_alert(aid)
        return jsonify(ok=True)

    # ---------- 고정 지출·구독 ----------
    from .fixed import FixedError

    def fixed_call(fn, *a):
        try:
            return fn(*a)
        except FixedError as e:
            raise ValueError(str(e))

    @app.get("/api/fixed")
    def fixed_get():
        rt.fixed.run()
        return jsonify(summary=rt.fixed.summary(), items=rt.fixed.list(), suggest=rt.fixed.suggestions(),
                       cards=[{"id": c["id"], "name": c["name"]} for c in rt.fixed.cards() if c["active"]])

    @app.post("/api/fixed")
    def fixed_save():
        return jsonify(id=fixed_call(rt.fixed.save, body()))

    @app.delete("/api/fixed/<int:rid>")
    def fixed_del(rid):
        rt.fixed.delete(rid)
        return jsonify(ok=True)

    @app.post("/api/fixed/dismiss")
    def fixed_dismiss():
        rt.fixed.dismiss(body().get("key"))
        return jsonify(ok=True)

    @app.post("/api/fixed/<int:rid>/mark")
    def fixed_mark(rid):
        d = body()
        st = d.get("status") if d.get("status") in ("skipped", "paid") else "skipped"
        from datetime import date as _d
        due = _d.fromisoformat(d.get("due"))
        r = rt.db.one("SELECT * FROM recurring WHERE id=?", (rid,))
        if not r:
            raise ValueError("고정 지출을 찾지 못했어요")
        rt.fixed._hit(rid, due, None, st, r["amount"] if st == "paid" else 0)
        return jsonify(ok=True)

    # ---------- 카드 실적·청구 ----------
    @app.get("/api/cards")
    def cards_get():
        return jsonify(rt.fixed.card_overview())

    @app.get("/api/cards/simple")
    def cards_simple():
        return jsonify([{"id": c["id"], "name": c["name"], "kind": c["kind"]} for c in rt.fixed.cards() if c["active"]])

    @app.post("/api/cards")
    def cards_save():
        return jsonify(id=fixed_call(rt.fixed.save_card, body()))

    @app.delete("/api/cards/<int:cid>")
    def cards_del(cid):
        rt.fixed.delete_card(cid)
        return jsonify(ok=True)

    @app.get("/api/cards/<int:cid>/txs")
    def cards_txs(cid):
        return jsonify(rt.fixed.card_txs(cid, request.args.get("start", "0000"), request.args.get("end", "9999")))

    # ---------- Claude AI 도우미 ----------
    @app.get("/api/ai/status")
    def ai_status():
        return jsonify(rt.ai.status())

    @app.get("/api/ai/daily")
    def ai_daily():
        return jsonify(rt.ai.daily(int(request.args.get("days", 8))))

    @app.post("/api/ai/enabled")
    def ai_enabled():
        return jsonify(rt.ai.set_enabled(bool(body().get("on"))))

    @app.get("/api/ai/meter")
    def ai_meter():
        w = request.args.get("web")
        return jsonify(rt.ai.meter(request.args.get("kind") or "chat", request.args.get("model"),
                                   None if w is None else w == "1"))

    @app.get("/api/ai/credit")
    def ai_credit():
        return jsonify(rt.ai.credit())

    @app.post("/api/ai/credit")
    def ai_credit_set():
        from .ai import AIError
        try:
            return jsonify(rt.ai.set_credit(body().get("usd")))
        except AIError as e:
            raise ValueError(str(e))

    @app.post("/api/ai/test")
    def ai_test():
        from .ai import AIError
        try:
            return jsonify(rt.ai.test())
        except AIError as e:
            raise ValueError(str(e))

    @app.get("/api/ai/pick/estimate")
    def ai_pick_estimate():
        return jsonify(rt.aipick.estimate("us" if request.args.get("mkt") == "us" else "kr", request.args.get("h") or "day"))

    @app.get("/api/ai/learn")
    def ai_learn():
        return jsonify(rt.aipick.learn_view(request.args.get("h") or "day"))

    @app.put("/api/ai/learn")
    def ai_learn_set():
        d = body()
        if "auto" in d:
            rt.db.set_setting("ai_learn_auto", bool(d["auto"]))
        from .aipick import _lkey, hz
        h = hz(d.get("h") or request.args.get("h"))
        if d.get("clear"):
            old = rt.aipick.lessons(h)  # 규칙만 지우고, 몇 판째인지는 이어 간다(판별 성적 비교용)
            rt.db.set_setting(_lkey(h), {"ver": old.get("ver") or 0, "n": old.get("n") or 0, "hist": old.get("hist") or []})
        return jsonify(rt.aipick.learn_view(h))

    @app.get("/api/ai/stats")
    def ai_stats():
        if request.args.get("refresh"):
            rt.aipick.evaluate(force=True)
        return jsonify(rt.aipick.stats(int(request.args.get("days") or 0), request.args.get("mkt") or "",
                                       request.args.get("model") or "", request.args.get("h") or "day", request.args.get("kind") or ""))

    @app.get("/api/ai/picks")
    def ai_picks():
        return jsonify(rt.aipick.history())

    @app.get("/api/ai/picks/<int:pid>")
    def ai_pick_one(pid):
        return jsonify(rt.aipick.detail(pid))

    @app.get("/api/ai/guards")
    def ai_guards():
        return jsonify(rt.aipick.guards())

    @app.post("/api/ai/guards")
    def ai_guard_add():
        return jsonify(rt.aipick.add_guard(body()))

    @app.delete("/api/ai/guards/<int:gid>")
    def ai_guard_del(gid):
        return jsonify(rt.aipick.cancel_guard(gid))

    # ---------- 배당 ----------
    @app.get("/api/div/universe")
    def div_universe():
        return jsonify(rt.dividend.universe(force=request.args.get("refresh") == "1"))

    @app.get("/api/div/info/<mkt>/<sym>")
    def div_info(mkt, sym):
        return jsonify(rt.dividend.info(mkt, sym, force=request.args.get("refresh") == "1"))

    @app.post("/api/div/custom")
    def div_custom_add():
        d = body()
        return jsonify(rt.dividend.add_custom(d.get("mkt"), d.get("sym"), d.get("name") or ""))

    @app.delete("/api/div/custom/<mkt>/<sym>")
    def div_custom_del(mkt, sym):
        rt.dividend.remove_custom(mkt, sym)
        return jsonify(ok=True)

    @app.get("/api/notify")
    def notify_info():
        return jsonify(cats=[{"key": k, "label": v[0], "on": rt.notify_on(k), "fixed": k == "urgent"} for k, v in rt.NOTIFY_CATS.items()],
                       topic=bool(rt.settings.get("ntfy_topic")), log=rt.notify_log(), push=rt.push.info(request.args.get("ep")))

    @app.post("/api/notify/test")
    def notify_test():
        if not rt.settings.get("ntfy_topic") and not rt.push.count():
            return jsonify({"error": "알림 받을 곳이 없어요. '이 휴대폰에서 알림 받기'를 켜거나 ntfy 토픽을 넣어 주세요"}), 400
        rt.notify("시험 알림이에요. 이 글이 보이면 알림이 잘 가고 있어요.", "info", "우석World · 시험 알림", force=True, link="#settings/trading")
        return jsonify(ok=True)

    @app.get("/api/notify/<int:nid>")
    def notify_one(nid):
        r = rt.notify_one(nid)
        return (jsonify(r), 200) if r else (jsonify({"error": "알림을 찾지 못했어요"}), 404)

    @app.get("/api/health/alerts")
    def health_alerts():
        return jsonify(rt.hlalert.view())

    @app.post("/api/health/alerts")
    def health_alerts_set():
        return jsonify(rt.hlalert.set(body()))

    @app.post("/api/health/alerts/test")
    def health_alerts_test():
        if not rt.settings.get("ntfy_topic") and not rt.push.count():
            return jsonify({"error": "알림 받을 곳이 없어요. 투자 › 자동매매 › 알림에서 '이 휴대폰에서 받기'를 먼저 켜 주세요"}), 400
        rt.notify("건강관리 시험 알림이에요. 이 글이 배너에 보이면 잘 오고 있어요.", "health", "시험 알림", force=True, link="#health/today")
        return jsonify(ok=True)

    @app.post("/api/push/sub")
    def push_sub():
        d = body()
        try:
            return jsonify(rt.push.add(d.get("sub"), request.headers.get("User-Agent", "")))
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

    @app.post("/api/push/unsub")
    def push_unsub():
        return jsonify(rt.push.remove(body().get("endpoint")))

    @app.get("/api/evo")
    def evo_all():
        return jsonify(rt.evolution.all())

    # ---------- 건강관리 ----------
    @app.get("/api/health")
    def health_all():
        return jsonify(rt.health.overview(request.args.get("week") or None))

    @app.post("/api/health/body")
    def health_body():
        return jsonify(date=rt.health.save_body(body()))

    @app.delete("/api/health/body/<day>")
    def health_body_del(day):
        rt.health.delete_body(day)
        return jsonify(ok=True)

    @app.post("/api/health/check")
    def health_check():
        rt.health.set_check(body())
        return jsonify(ok=True)

    @app.post("/api/health/workout")
    def health_workout():
        rt.health.set_workout(body())
        return jsonify(ok=True)

    @app.put("/api/health/config")
    def health_cfg():
        return jsonify(cfg=rt.health.save_cfg(body()))

    @app.post("/api/health/lab")
    def health_lab():
        return jsonify(id=rt.health.save_lab(body()))

    @app.delete("/api/health/lab/<int:lid>")
    def health_lab_del(lid):
        rt.health.delete_lab(lid)
        return jsonify(ok=True)

    @app.post("/api/health/follow")
    def health_follow():
        return jsonify(id=rt.health.save_follow(body()))

    @app.delete("/api/health/follow/<int:fid>")
    def health_follow_del(fid):
        rt.health.delete_follow(fid)
        return jsonify(ok=True)

    @app.get("/api/health/calendar")
    def health_calendar():
        try:
            return jsonify(rt.health.calendar(request.args.get("month") or None))
        except ValueError as e:
            return jsonify(error=str(e)), 400

    @app.get("/api/health/recipes")
    def health_recipes():
        return jsonify(recipes=rt.health.recipes())

    @app.post("/api/health/recipe")
    def health_recipe_save():
        d = body()
        try:
            if "fav" in d and d.get("id") and len(d) == 2:
                rt.health.fav_recipe(d["id"], d["fav"])
                return jsonify(ok=True)
            return jsonify(id=rt.health.save_recipe(d))
        except ValueError as e:
            return jsonify(error=str(e)), 400

    @app.delete("/api/health/recipe/<int:rid>")
    def health_recipe_del(rid):
        rt.health.delete_recipe(rid)
        return jsonify(ok=True)

    @app.post("/api/health/meal")
    def health_meal():
        try:
            return jsonify(id=rt.health.save_meal(body()))
        except ValueError as e:
            return jsonify(error=str(e)), 400

    @app.delete("/api/health/meal/<int:mid>")
    def health_meal_del(mid):
        rt.health.delete_meal(mid)
        return jsonify(ok=True)

    @app.post("/api/health/photo-folder")
    def health_photo_folder():
        # 이 컴퓨터의 '사진\\moa_gym_photos' 폴더에 놓인 기구 사진을 한꺼번에 넣는다(폴더는 정해져 있고 바깥에서 고를 수 없다)
        return jsonify(rt.health.import_folder())

    @app.get("/api/health/photo/<key>")
    def health_photo(key):
        b = rt.health.photo(key, thumb=request.args.get("s") == "thumb")
        if b is None:
            return jsonify(error="사진이 없어요"), 404
        return Response(b, mimetype="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    @app.post("/api/health/photo/<key>")
    def health_photo_save(key):
        return jsonify(updated=rt.health.save_photo(key, body()))

    @app.delete("/api/health/photo/<key>")
    def health_photo_del(key):
        rt.health.delete_photo(key)
        return jsonify(ok=True)

    @app.get("/api/health/export")
    def health_export():
        return jsonify(rt.health.export())

    @app.post("/api/health/import")
    def health_import():
        return jsonify(added=rt.health.import_(body().get("data")))

    # ---------- 사진편집 ----------
    def _jpeg(data, name=None, mime="image/jpeg", cache=False):
        h = {"Cache-Control": "private, max-age=86400" if cache else "no-store"}
        if name:
            h["Content-Disposition"] = "attachment; filename*=UTF-8''" + urlquote(name)
            h["X-File-Name"] = urlquote(name)
        return Response(data, mimetype=mime, headers=h)

    @app.get("/api/photo/app")
    def photo_app():
        st = rt.album.status(fresh=request.args.get("fresh") == "1")
        if getattr(rt, "ship", None):
            st["ship"] = rt.ship.status()
        return jsonify(st)

    @app.get("/api/photo/app/ship")
    def photo_app_ship():
        """프로그램 자동 배달 상태와 잠그는 열쇠(공개해도 되는 쪽). 푸는 열쇠는 내보내지 않는다."""
        ship = getattr(rt, "ship", None)
        if not ship:
            return jsonify(error="자동 배달이 꺼져 있어요"), 400
        return jsonify(pub=ship.public(), status=ship.status())

    @app.post("/api/photo/app/https")
    def photo_app_https():
        return jsonify(rt.album.make_https())

    @app.put("/api/photo/app")
    def photo_app_url():
        return jsonify(rt.album.set_url(body().get("url")))

    # ---------- 우석World 첫 화면: 앱마다 한 줄 ----------
    @app.get("/api/world")
    def world():
        out = {}
        try:
            month = datetime.now().strftime("%Y-%m")
            sm = rt.ledger.summary(month)
            runs = rt.db.one("SELECT COUNT(*) AS n FROM at_runs WHERE status='running' AND lab_id IS NULL") or {"n": 0}
            out["ledger"] = {"month": int(month[5:]), "expense": sm.get("expense", 0), "auto": runs["n"]}
        except Exception:
            out["ledger"] = None
        try:
            out["health"] = rt.health.brief()
        except Exception:
            out["health"] = None
        try:
            out["photo"] = rt.album.brief()
        except Exception:
            out["photo"] = None
        try:
            out["fire"] = rt.fire.brief()
        except Exception:
            out["fire"] = None
        try:
            out["blog"] = rt.blog.brief()
        except Exception:
            out["blog"] = None
        try:
            out["team"] = rt.team.brief()
        except Exception:
            out["team"] = None
        try:
            out["gather"] = rt.gather.brief()
        except Exception:
            out["gather"] = None
        try:
            out["remote"] = rt.remote.brief()
        except Exception:
            out["remote"] = None
        try:
            out["eat"] = rt.eat.brief()
        except Exception:
            out["eat"] = None
        return jsonify(apps=out, version=version())

    @app.get("/api/div/events")
    def div_events():
        return jsonify(rt.dividend.events())

    @app.get("/api/div/history/<mkt>/<sym>")
    def div_history(mkt, sym):
        return jsonify(rows=rt.dividend.history("us" if mkt == "us" else "kr", sym))

    @app.get("/api/div/mine")
    def div_mine():
        return jsonify(rt.dividend.mine())

    @app.post("/api/div/simulate")
    def div_simulate():
        return jsonify(rt.dividend.run_sim(body()))

    @app.put("/api/div/goal")
    def div_goal():
        rt.dividend.set_goal(body().get("goal"))
        return jsonify(goal=rt.dividend.goal())

    @app.get("/api/div/plans")
    def div_plans():
        return jsonify(rt.dividend.plans())

    @app.delete("/api/div/plans/<int:pid>")
    def div_plan_del(pid):
        rt.dividend.delete_plan(pid)
        return jsonify(ok=True)

    # AI 요청은 화면 연결과 따로 뒤에서 끝까지 돈다(작업). 휴대폰이 화면을 끄거나 연결이 잠깐 끊겨도
    # 결과(추천 저장·비용 기록)가 사라지지 않고, 화면은 같은 작업에 다시 붙어 이어 받는다.
    import threading
    import time as _time
    jobs, jobs_lock = {}, threading.Lock()

    def job_start(kind, d):
        d = dict(d or {}, _user=True)       # 화면에서 누른 요청(설정·화면에서 고른 엔진을 그대로 쓴다)
        now = _time.time()
        job = {"id": secrets.token_urlsafe(12), "events": [], "done": False, "cancel": False, "at": now, "cv": threading.Condition()}
        with jobs_lock:
            for k in [k for k, v in jobs.items() if v["done"] and now - v["at"] > 900]:
                jobs.pop(k, None)
            jobs[job["id"]] = job

        def push(ev):
            with job["cv"]:
                job["events"].append(ev)
                job["cv"].notify_all()

        def run():
            try:
                for ev in rt.ai.stream(kind, d):
                    if job["cancel"]:
                        break
                    push(ev)
            except Exception as e:
                app.logger.exception(e)
                push({"t": "error", "msg": f"AI 처리 중 오류가 났어요 ({type(e).__name__})"})
            finally:
                with job["cv"]:
                    job["done"], job["at"] = True, _time.time()
                    job["cv"].notify_all()
        threading.Thread(target=run, daemon=True).start()
        return job

    def job_follow(job, start=0, head=True):
        if head:
            yield json.dumps({"t": "job", "id": job["id"]}) + "\n"
        i = max(0, start)
        while True:
            with job["cv"]:
                if i >= len(job["events"]) and not job["done"]:
                    job["cv"].wait(5)
                chunk, done = job["events"][i:], job["done"]
            if chunk:
                for ev in chunk:
                    yield json.dumps(ev, ensure_ascii=False) + "\n"
                i += len(chunk)
            elif done:
                break
            else:  # 조용한 동안에도 5초마다 신호를 보내 중간 연결이 끊기지 않게 한다
                yield '{"t":"ping"}\n'

    NDJSON = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}

    @app.post("/api/ai/ask")
    def ai_ask():
        d = body()
        return app.response_class(job_follow(job_start(d.get("kind"), d)), mimetype="application/x-ndjson", headers=NDJSON)

    @app.get("/api/ai/job/<jid>")
    def ai_job(jid):
        job = jobs.get(jid)
        if not job:
            return jsonify(error="작업을 찾지 못했어요(끝난 지 오래됐거나 서버가 다시 켜졌어요)"), 404
        return app.response_class(job_follow(job, int(request.args.get("from") or 0), head=False), mimetype="application/x-ndjson", headers=NDJSON)

    @app.post("/api/ai/job/<jid>/cancel")
    def ai_job_cancel(jid):
        job = jobs.get(jid)
        if job:
            job["cancel"] = True
        return jsonify(ok=True)

    # ---------- AI 자동매매 ----------
    @app.get("/api/auto")
    def auto_home():
        return jsonify(rt.autotrade.overview())

    @app.get("/api/auto/brief")
    def auto_brief():
        return jsonify(rt.autotrade.brief())

    @app.post("/api/auto/plan")
    def auto_plan():
        return jsonify(rt.autotrade.preview(body()))

    @app.post("/api/auto/runs")
    def auto_create():
        with rt._lock:
            return jsonify(rt.autotrade.create(body()))

    @app.get("/api/auto/runs/<int:rid>/flow")
    def auto_flow(rid):
        try:
            return jsonify(rt.autotrade.flow(rid))
        except ValueError as e:
            return jsonify({"error": str(e)}), 404

    @app.get("/api/auto/runs/<int:rid>")
    def auto_detail(rid):
        return jsonify(rt.autotrade.detail(rid))

    @app.post("/api/auto/runs/<int:rid>/control")
    def auto_control(rid):
        with rt._lock:
            return jsonify(rt.autotrade.control(rid, body().get("action")))

    @app.put("/api/auto/runs/<int:rid>/params")
    def auto_params(rid):
        with rt._lock:
            return jsonify(rt.autotrade.edit(rid, body()))

    @app.get("/api/auto/marks/<mkt>/<sym>")
    def auto_marks(mkt, sym):
        return jsonify(rt.autotrade.marks("us" if mkt == "us" else "kr", sym))

    @app.get("/api/auto/history")
    def auto_history():
        return jsonify(rt.autotrade.history(request.args.to_dict()))

    @app.get("/api/fire")
    def fire_view():
        return jsonify(rt.fire.view())

    @app.put("/api/fire")
    def fire_save():
        try:
            return jsonify(rt.fire.save(body()))
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

    # ---------- 화면 리모콘(v6.47): 휴대폰에서 노트북 화면 보고 누르기만. 켤 때마다 앱 비밀번호 ----------
    @app.get("/api/remote")
    def remote_state():
        return jsonify(rt.remote.state())

    @app.post("/api/remote/start")
    def remote_start():
        return jsonify(rt.remote.start(body().get("password"), ua_label()))

    @app.post("/api/remote/stop")
    def remote_stop():
        return jsonify(rt.remote.stop())

    @app.get("/api/remote/frame")
    def remote_frame():
        return Response(rt.remote.frame(request.args.get("w")), mimetype="image/jpeg")

    @app.post("/api/remote/audio")
    def remote_audio_set():
        return jsonify(rt.remote.audio_set(bool(body().get("on"))))

    @app.get("/api/remote/audio")
    def remote_audio():
        return Response(rt.remote.audio_read(request.args.get("after")), mimetype="application/octet-stream", headers={"Cache-Control": "no-store"})

    @app.post("/api/remote/tap")
    def remote_tap():
        d = body()
        return jsonify(rt.remote.tap(d.get("x"), d.get("y"), d.get("kind") or "tap"))

    @app.post("/api/remote/scroll")
    def remote_scroll():
        d = body()
        return jsonify(rt.remote.scroll(d.get("x"), d.get("y"), d.get("dy")))

    # ---------- 수집(Ego Lite로 원하는 정보 모으기, v6.31) ----------
    def _ga(fn, *a, **kw):
        try:
            return jsonify(fn(*a, **kw))
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

    # ---------- 먹을 곳(v8.0, eat.py) ----------
    @app.get("/api/eat")
    def eat_view():
        return jsonify(rt.eat.view())

    @app.post("/api/eat/near")          # 위치가 주소줄·접속 기록에 남지 않게 본문으로 받는다
    def eat_near():
        return _ga(rt.eat.near, body())

    @app.put("/api/eat/cfg")
    def eat_cfg():
        return _ga(rt.eat.save_cfg, body())

    @app.post("/api/eat/pay")
    def eat_pay():
        return _ga(rt.eat.save_pay, body())

    @app.post("/api/eat/deal")
    def eat_deal():
        return _ga(rt.eat.save_deal, body())

    @app.delete("/api/eat/deal/<int:did>")
    def eat_deal_del(did):
        return _ga(rt.eat.del_deal, did)

    @app.post("/api/eat/deal/<int:did>/check")
    def eat_deal_check(did):
        return _ga(rt.eat.recheck, did)

    @app.post("/api/eat/parse")
    def eat_parse():
        from .eat import parse_deal
        return _ga(parse_deal, str(body().get("text") or "")[:3000])

    @app.post("/api/eat/scan")
    def eat_scan():
        return _ga(rt.eat.scan, True)

    @app.post("/api/eat/note")
    def eat_note():
        return _ga(rt.eat.note, body())

    @app.post("/api/eat/unhide")
    def eat_unhide():
        return _ga(rt.eat.unhide)

    @app.post("/api/eat/menu")
    def eat_menu():
        return _ga(rt.eat.menu, body())

    @app.post("/api/eat/ate")
    def eat_ate():
        return _ga(rt.eat.ate, body())

    @app.delete("/api/eat/log/<int:lid>")
    def eat_log_del(lid):
        return _ga(rt.eat.del_log, lid)

    @app.post("/api/eat/good")
    def eat_good():
        f = request.files.get("file")
        return _ga(rt.eat.good_file, f.stream.read(30_000_000)) if f else _ga(rt.eat.good_pull)

    @app.get("/api/eat/tile/<int:z>/<int:x>/<int:y>")
    def eat_tile(z, x, y):
        raw = rt.eat.tile(z, x, y)
        if not raw:
            return jsonify({"error": "지도 그림을 받지 못했어요"}), 404
        return Response(raw, mimetype="image/png")

    @app.get("/api/gather")
    def gather_view():
        return jsonify(rt.gather.view())

    @app.post("/api/gather/job")
    def gather_add():
        return _ga(rt.gather.add, body())

    @app.put("/api/gather/job/<int:jid>")
    def gather_save(jid):
        return _ga(rt.gather.save, jid, body())

    @app.delete("/api/gather/job/<int:jid>")
    def gather_del(jid):
        return _ga(rt.gather.remove, jid)

    @app.post("/api/gather/job/<int:jid>/run")
    def gather_run(jid):
        return _ga(rt.gather.run, jid)

    @app.get("/api/gather/job/<int:jid>/rows")
    def gather_rows(jid):
        a = request.args
        return _ga(rt.gather.rows, jid, a.get("q", ""), a.get("new") == "1", a.get("sort", ""), store=a.get("store", type=int), tkey=a.get("tkey") or None)

    @app.get("/api/gather/log")
    def gather_log():
        a = request.args
        return _ga(rt.gather.log, a.get("who", ""), a.get("before", ""), bad=a.get("bad") == "1")

    @app.get("/api/gather/find")
    def gather_find():
        return _ga(rt.gather.find, request.args.get("q", ""))

    @app.post("/api/gather/job/<int:jid>/copy")
    def gather_copy(jid):
        return _ga(rt.gather.copy, jid)

    @app.post("/api/gather/job/<int:jid>/row/<int:rid>/hide")
    def gather_hide(jid, rid):
        return _ga(rt.gather.hide, jid, rid, bool(body().get("on", True)))

    @app.post("/api/gather/job/<int:jid>/unhide")
    def gather_unhide(jid):
        return _ga(rt.gather.unhide, jid)

    @app.get("/api/gather/auto/cats")
    def gather_cats():
        from .gather_cats import tree
        return jsonify(dict(tree(), limits=rt.gather.auto.limits()))

    @app.get("/api/gather/auto/log")
    def gather_auto_log():
        return _ga(rt.gather.auto.log)

    @app.get("/api/gather/job/<int:jid>/auto")
    def gather_auto(jid):
        return _ga(rt.gather.auto.detail, jid)

    @app.get("/api/gather/job/<int:jid>/row/<int:rid>")
    def gather_row(jid, rid):
        return _ga(rt.gather.row, jid, rid)

    @app.get("/api/gather/job/<int:jid>/img/<name>")
    def gather_img(jid, name):
        f = rt.gather.img_path(jid, name)
        if not f:
            return jsonify({"error": "없는 사진이에요"}), 404
        with open(f, "rb") as fh:
            return Response(fh.read(), mimetype="image/jpeg", headers={"Cache-Control": "private, max-age=604800"})

    @app.post("/api/gather/job/<int:jid>/xlsx")
    def gather_xlsx(jid):
        d = body()
        try:
            data, name = rt.gather.export(jid, d.get("q", ""), bool(d.get("new")), d.get("sort", ""), store=d.get("store") or None, tkey=d.get("tkey") or None)
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        return Response(data, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Cache-Control": "no-store", "X-File-Name": urlquote(name)})

    # 웹수집기 연결(v7.23, gather_wc.py): 노트북의 웹수집기 결과를 읽어 오기만 한다
    @app.get("/api/gather/wc")
    def gather_wc_status():
        return jsonify(rt.gather.wc.status())

    @app.post("/api/gather/wc")
    def gather_wc_connect():
        return _ga(rt.gather.wc.connect, body())

    @app.post("/api/gather/wc/off")
    def gather_wc_off():
        return _ga(rt.gather.wc.off)

    @app.post("/api/gather/wc/sync")
    def gather_wc_sync():
        if not rt.gather.wc.cfg()["on"]:
            return jsonify({"error": "웹수집기 연결이 꺼져 있어요"}), 400
        rt.gather.wc.kick()
        return jsonify(rt.gather.wc.status())

    @app.post("/api/gather/job/<int:jid>/row/<int:rid>/file")
    def gather_wc_file(jid, rid):
        try:
            data, name, ctype = rt.gather.wc.file(jid, rid, str(body().get("p") or ""))
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        return Response(data, mimetype=ctype, headers={"Cache-Control": "no-store", "X-File-Name": urlquote(name)})

    # ---------- 블로그(이슈형 반자동 블로그, v5.74) ----------
    def _blog(fn, *a):
        try:
            return jsonify(fn(*a))
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

    @app.get("/api/blog")
    def blog_view():
        return jsonify(rt.blog.view())

    @app.post("/api/blog/collect")
    def blog_collect():
        return _blog(rt.blog.collect)

    @app.put("/api/blog/config")
    def blog_config():
        return _blog(rt.blog.save_cfg, body())

    @app.get("/api/blog/auto")
    def blog_auto():
        rt.blog.logs.task_begin()                 # 자동 글쓰기 예약 작업이 시작할 때 읽는 주소: 여기부터 끝 보고까지 한 일은 '예약 작업'으로 적는다
        return _blog(rt.blog.auto_state)

    @app.post("/api/blog/auto/log")
    def blog_auto_log():
        try:
            return _blog(rt.blog.auto_log, body())
        finally:
            rt.blog.logs.task_end()

    @app.get("/api/blog/log")
    def blog_log():
        a = request.args
        return _blog(rt.blog.logs.view, a.get("who", ""), a.get("kind", ""), a.get("q", ""), int(a.get("before") or 0))

    @app.get("/api/blog/stats")
    def blog_stats():
        return _blog(rt.blog.stats.view)

    @app.get("/api/blog/sched")
    def blog_sched():
        return _blog(rt.blog.sched.view)

    @app.put("/api/blog/sched")
    def blog_sched_save():
        return _blog(rt.blog.sched.save, body())

    @app.get("/api/blog/lab")
    def blog_lab():
        return _blog(rt.blog.lab.view, request.args.get("fresh") == "1")

    @app.post("/api/blog/lab/review")
    def blog_lab_review():
        return _blog(rt.blog.lab.review)

    @app.post("/api/blog/lab/topic")
    def blog_lab_topic():
        d = body()
        return _blog(rt.blog.lab.add_topic, d.get("kind"), d.get("q"), d.get("pid"))

    @app.post("/api/blog/lab/cat")
    def blog_lab_cat():
        d = body()
        return _blog(rt.blog.lab.topic_off, d.get("name"), bool(d.get("on")))

    @app.post("/api/blog/lab/hint")
    def blog_lab_hint():
        d = body()
        return _blog(rt.blog.lab.hint_off, d.get("key"), bool(d.get("on")))

    @app.post("/api/blog/cover/review")
    def blog_cover_review():
        return _blog(rt.blog.concept.review)

    @app.get("/api/blog/goal")
    def blog_goal():
        return _blog(rt.blog.goal.view)

    @app.put("/api/blog/goal/check")
    def blog_goal_check():
        return _blog(rt.blog.goal.check, body().get("key"), body().get("done"))

    @app.put("/api/blog/goal/rev")
    def blog_goal_rev():
        return _blog(rt.blog.goal.set_rev, body().get("month"), body().get("rev"))

    @app.post("/api/blog/stats/pull")
    def blog_stats_pull():
        return _blog(rt.blog.stats_pull_bg)

    @app.post("/api/blog/memo")
    def blog_memo_add():
        d = body()
        return _blog(rt.blog.own.memo_add, d.get("title"), d.get("body"))

    @app.delete("/api/blog/memo/<int:mid>")
    def blog_memo_del(mid):
        return _blog(rt.blog.own.memo_del, mid)

    @app.post("/api/blog/vibe")
    def blog_vibe_add():
        d = body()
        return _blog(rt.blog.own.vibe_add, d.get("project"), d.get("title"), d.get("body"), d.get("shots"), bool(d.get("ok")))

    @app.delete("/api/blog/vibe/<int:vid>")
    def blog_vibe_del(vid):
        return _blog(rt.blog.own.vibe_del, vid)

    @app.post("/api/blog/usage")
    def blog_usage_add():
        d = body()
        return _blog(rt.blog.own.usage.add, d.get("name"), d.get("kind"), d.get("words"), d.get("months"), d.get("good"), d.get("bad"), bool(d.get("amounts")))

    @app.post("/api/blog/usage/preview")
    def blog_usage_preview():
        d = body()
        return _blog(rt.blog.own.usage.preview, d.get("words"), d.get("months"))

    @app.delete("/api/blog/usage/<int:uid>")
    def blog_usage_del(uid):
        return _blog(rt.blog.own.usage.delete, uid)

    @app.post("/api/blog/cmp")
    def blog_cmp_add():
        d = body()
        return _blog(rt.blog.own.cmp_add, d.get("area"), d.get("what"), d.get("shops"), d.get("note"))

    @app.delete("/api/blog/cmp/<int:cid>")
    def blog_cmp_del(cid):
        return _blog(rt.blog.own.cmp_del, cid)

    @app.post("/api/blog/own/sync")
    def blog_own_sync():
        return _blog(rt.blog.own.sync, True)

    @app.put("/api/blog/on")
    def blog_on():
        rt.db.set_setting("blog_on", bool(body().get("on")))
        return jsonify(ok=True)

    @app.post("/api/blog/ask/<int:aid>/answer")
    def blog_answer(aid):
        return _blog(rt.blog.answer, aid, body().get("text", ""))

    @app.post("/api/blog/approve_bulk")
    def blog_approve_bulk():
        return _blog(rt.blog.approve_bulk)

    @app.post("/api/blog/asks/cancel_fixes")
    def blog_cancel_fixes():
        return _blog(rt.blog.cancel_fixes)

    @app.post("/api/blog/asks/bundle")
    def blog_answer_bundle():
        return _blog(rt.blog.answer_bundle, body().get("text", ""))

    @app.post("/api/blog/ask/<int:aid>/cancel")
    def blog_cancel(aid):
        return _blog(rt.blog.cancel, aid)

    @app.post("/api/blog/articles")
    def blog_articles():
        return _blog(rt.blog.request_articles, body().get("ids") or [])

    @app.post("/api/blog/issue/<int:iid>/skip")
    def blog_skip(iid):
        return _blog(rt.blog.skip_issue, iid)

    @app.get("/api/blog/issues")
    def blog_issues():
        return jsonify(rows=rt.blog.issues(request.args.get("f", "all")))

    @app.get("/api/blog/post/<int:pid>")
    def blog_post(pid):
        return _blog(rt.blog.detail, pid)

    @app.post("/api/blog/post/<int:pid>/<act>")
    def blog_post_act(pid, act):
        d = body()
        acts = {"approve": lambda: rt.blog.approve(pid, d.get("title")), "reject": lambda: rt.blog.reject(pid, d.get("why", "")),
                "rewrite": lambda: rt.blog.request_rewrite(pid, d.get("instruction", "")), "naver": lambda: rt.blog.request_naver(pid),
                "naver_done": lambda: rt.blog.naver_done(pid, d.get("url", "")), "republish": lambda: rt.blog.republish(pid),
                "threads": lambda: rt.blog.post_threads(pid, d.get("text")), "naver_ego": lambda: rt.blog.naver_ego(pid),
                "naver_publish": lambda: rt.blog.naver_want(pid, ack=bool(d.get("ack")), now=True), "own_photos": lambda: rt.blog.own.confirm(pid, d.get("keep") or []), "naver_dry": lambda: rt.blog.naver_want(pid, dry=True), "naver_cancel": lambda: rt.blog.naver_cancel(pid),
                "naver_now": lambda: rt.blog.naver_now(pid, ack=bool(d.get("ack"))), "naver_drop": lambda: rt.blog.naver_drop(pid),
                "shop_photo": lambda: rt.blog.shop_photo_add(pid, d.get("shop"), d.get("data"), bool(d.get("mine"))), "shop_photo_del": lambda: rt.blog.shop_photo_del(pid, d.get("name")),
                "place_check": lambda: {"chk": rt.blog.place_check(pid, True)}, "prep_hand": lambda: rt.blog.prep_hand(pid, d.get("take")),
                "sheet_ai": lambda: (rt.blog.fish.report(d.get("credits")), rt.blog.sheet_ai_set(pid, d.get("url"), d.get("fail"), d.get("head")))[1], "sheet_head": lambda: rt.blog.sheet_head(pid, d.get("head"), d.get("d")), "sheet_ai_off": lambda: rt.blog.sheet_ai_off(pid, d.get("off", True)),
                "recheck": lambda: {"ok": bool(rt.blog.ego_recheck(pid))}, "mark": lambda: rt.blog.mark_channel(pid, d.get("ch"), d.get("done", True))}
        if act not in acts:
            return jsonify(error="없는 주소예요"), 404
        return _blog(acts[act])

    @app.get("/api/blog/post/<int:pid>/naver_img/<name>")
    def blog_naver_img(pid, name):
        try:
            f = rt.blog.naver_img(pid, name)
        except ValueError as e:
            return jsonify(error=str(e)), 404
        if not os.path.isfile(f):
            return jsonify(error="없는 그림이에요"), 404
        return send_from_directory(os.path.dirname(f), os.path.basename(f), max_age=3600)

    @app.get("/api/blog/post/<int:pid>/naver_shot")
    def blog_naver_shot(pid):
        f = rt.blog.naver_shot(pid)
        if not os.path.exists(f):
            return jsonify(error="화면 사진이 없어요"), 404
        return send_from_directory(os.path.dirname(f), os.path.basename(f), max_age=0)

    @app.post("/api/blog/ego/naver_menu")
    def blog_ego_naver_menu():
        d = body()
        return _blog(lambda: rt.blog.naver_menu(d.get("blog"), d.get("renames")))

    @app.post("/api/blog/ego/naver_topic")
    def blog_ego_naver_topic():
        d = body()
        return _blog(lambda: rt.blog.naver_topic(d.get("blog"), d.get("seq") or 33))

    @app.post("/api/blog/ego/peek")
    def blog_ego_peek():
        d = body()
        return _blog(lambda: rt.blog.ego_peek(d.get("url"), d.get("steps"), d.get("n")))

    @app.get("/api/blog/ego/peek.png")
    def blog_ego_peek_png():
        f = os.path.join(rt.blog.ego.dir, "peek.png")
        if not os.path.isfile(f):
            return jsonify(error="화면 사진이 없어요"), 404
        return send_from_directory(os.path.dirname(f), os.path.basename(f), max_age=0)

    @app.post("/api/blog/ego/test")
    def blog_ego_test():
        return _blog(rt.blog.ego_test)

    @app.put("/api/blog/check")
    def blog_check():
        return _blog(rt.blog.set_check, body().get("key"), body().get("done"))

    @app.put("/api/blog/pixabay")
    def blog_pixabay():
        return _blog(rt.blog.set_pixabay, body().get("key"))

    @app.post("/api/blog/post/<int:pid>/art")
    def blog_post_art(pid):
        d = body()
        rt.blog.fish.report(d.get("credits"))          # v7.76: 예약 작업이 fish.audio 화면의 남은 크레딧을 같이 알려 주면 적는다(없으면 무시)
        return _blog(rt.blog.add_art, pid, d.get("urls") or [])

    @app.get("/api/blog/fish_credit")
    def blog_fish_credit():
        return _blog(rt.blog.fish.view)

    @app.post("/api/blog/fish_credit")
    def blog_fish_credit_set():      # 남은 크레딧 알리기: 예약 작업(src task) 또는 사람이 앱에서 직접(src me)
        d = body()
        if d.get("src") == "task":
            rt.blog.fish.report(d.get("credits"), "task")
            return _blog(rt.blog.fish.view)
        return _blog(rt.blog.fish.set, d.get("credits"))

    @app.get("/api/blog/local")
    def blog_local():          # v7.35: 네이버 지역 검색 결과 보기(읽기만, 가게 확인이 왜 안 맞는지 볼 때)
        return _blog(lambda: {"items": rt.blog._local(str(request.args.get("q") or "")[:60])})

    @app.get("/api/blog/sheet_todo")
    def blog_sheet_todo():
        return _blog(rt.blog.sheet_todo, 2, True)          # 예약 작업이 받아 가는 길: 내준 글은 잠깐 다시 내주지 않는다

    @app.post("/api/blog/fish")
    def blog_fish():
        return _blog(rt.blog.fish_fetch, body().get("urls") or [])

    @app.get("/api/blog/mascot")
    def blog_mascot():
        return _blog(rt.blog.mascot_state)

    @app.post("/api/blog/mascot")
    def blog_mascot_add():
        b = body()
        return _blog(rt.blog.mascot_add, b.get("key"), b.get("image"), b.get("video"))

    @app.get("/api/blog/cardbg")
    def blog_cardbg():
        return _blog(rt.blog.cardbg_state)

    @app.post("/api/blog/cardbg")
    def blog_cardbg_add():
        b = body()
        return _blog(rt.blog.cardbg_add, b.get("key"), b.get("image"))

    @app.post("/api/blog/mascot/pose")
    def blog_mascot_pose():
        b = body()
        return _blog(rt.blog.mascot_pose, b.get("key"), b.get("image"))

    @app.get("/api/blog/mascot/<key>/video")
    def blog_mascot_video(key):
        try:
            f = rt.blog.mascot_video(key)
        except ValueError as e:
            return jsonify(error=str(e)), 404
        return send_from_directory(os.path.dirname(f), os.path.basename(f), max_age=0)

    @app.post("/api/blog/mascot/<key>/frames")
    def blog_mascot_frames(key):
        return _blog(rt.blog.mascot_frames, key, body().get("frames") or [])

    # ---------- 블로그(팀): 조사·작성·검수 세 팀(moa/team.py) ----------
    @app.get("/api/team/desk")
    def team_desk():
        return _blog(rt.team.desk)

    @app.get("/api/team/art")
    def team_art():
        return _blog(rt.team.art_todo)

    @app.get("/api/team/<tab>")
    def team_view(tab):
        return _blog(rt.team.view, tab, request.args.to_dict())

    @app.post("/api/team/<act>")
    def team_act(act):
        b, t = body(), rt.team
        fn = {"order": lambda: t.order(b.get("text")), "power": lambda: t.power(b.get("on")), "mode": lambda: t.mode(b.get("mode"), b.get("on")), "cfg": lambda: t.save_cfg(b.get("cfg") or {}),
              "key": lambda: t.set_key(b.get("team"), b.get("key")), "decide": lambda: t.decide(b.get("id"), b.get("action"), b.get("opinion")),
              "pass": lambda: t.pass_by_boss(b.get("id")), "hold": lambda: t.hold(b.get("id")), "rate": lambda: t.rate(b.get("team"), b.get("good"), b.get("text")),
              "note": lambda: t.note_add("S", b.get("text"), "사장이 직접 적음"), "note_set": lambda: t.note_set(b.get("id"), b.get("pin"), b.get("off")),
              "trail": lambda: t.trail(b.get("id")), "reply": lambda: t.reply(b.get("text"), b.get("msg"), b.get("meet")),
              "meet": lambda: {"id": t.meeting("adhoc", b.get("topic"))}, "more": t.more, "retry": lambda: t.retry(b.get("team")),
              "run": lambda: t.run(b.get("team"), b.get("text")),
              "helpers": lambda: t.helpers_set(b.get("research"), b.get("review")),
              "hand": t.hand, "hand_take": lambda: t.hand_take(b.get("ask")), "hand_answer": lambda: t.hand_answer(b.get("ask"), b.get("text")),
              "hand_c": lambda: t.hand_c(b.get("text")), "hand_art": lambda: t.hand_art(b.get("post"), b.get("url"), b.get("data"))}.get(act)
        if not fn:
            return jsonify({"error": "없는 동작이에요"}), 404
        return _blog(fn)

    @app.put("/api/blog/voice")
    def blog_voice():
        return _blog(rt.blog.set_voice, body().get("text"))

    @app.put("/api/blog/client")
    def blog_client():
        return _blog(rt.blog.set_client, body().get("json", ""))

    @app.post("/api/blog/oauth")
    def blog_oauth():
        return _blog(rt.blog.oauth_start, getattr(rt, "port", 8780))

    @app.put("/api/blog/blog")
    def blog_pick():
        return _blog(rt.blog.pick_blog, body().get("id"))

    @app.post("/api/blog/blogs")
    def blog_blogs():
        return _blog(lambda: {"blogs": rt.blog.blogs(refresh=True)})

    @app.put("/api/blog/threads")
    def blog_threads():
        d = body()
        return _blog(rt.blog.set_threads, d.get("user_id", ""), d.get("token", ""))

    @app.delete("/api/blog/conn/<what>")
    def blog_disconnect(what):
        return _blog(rt.blog.disconnect, what)

    @app.get("/oauth/blogger")
    def blog_oauth_back():
        """구글 로그인 뒤 돌아오는 곳(이 노트북 브라우저). /api 밖이라 토큰 검사를 받지 않고, 대신 한 번 쓰는 state로 확인한다."""
        page = ('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>블로그 연결</title>'
                '<body style="font-family:-apple-system,Segoe UI,Malgun Gothic,sans-serif;max-width:520px;margin:12vh auto;padding:0 20px;color:#0C2E33">'
                '<h1 style="font-size:22px">{h}</h1><p style="line-height:1.6">{p}</p></body>')
        if request.args.get("error"):
            return page.format(h="연결하지 않았어요", p="구글 화면에서 취소했거나 허용하지 않았어요. 우석World 블로그 › 채널에서 다시 시도해 주세요."), 400
        try:
            blogs = rt.blog.oauth_finish(request.args.get("code", ""), request.args.get("state", ""))
        except ValueError as e:
            from html import escape as _esc
            return page.format(h="연결하지 못했어요", p=_esc(str(e))), 400
        names = ", ".join(b["name"] for b in blogs) or "(블로그 없음)"
        from html import escape as _esc
        return page.format(h="원본 블로그를 연결했어요", p=f"블로그: {_esc(names)}<br>이 창은 닫고 휴대폰의 우석World 블로그 › 채널에서 발행할 블로그와 발행 대상을 확인해 주세요.")

    @app.get("/api/rulebt")
    def rulebt_view():
        """AI 없이 거래 시험: 규칙 추천의 지금까지 성적(실제 추천을 채점한 것)과 마지막 과거 시험 결과."""
        live = {}
        for h in ("day", "swing"):
            st = rt.aipick.rule_stats(None, h)
            live[h] = {k: st[k] for k in ("n", "wins", "win_rate", "avg_pct")}
        at = rt.autotrade
        return jsonify(on=not rt.ai.configured(), auto=at.auto_on(), live=live, warm=AP_RULE_WARM, last=rt.rulebt.last())

    @app.post("/api/rulebt")
    def rulebt_start():
        d = body()
        try:
            return jsonify(rt.rulebt.start(d.get("days"), d.get("top")))
        except (ValueError, TypeError) as e:
            return jsonify({"error": str(e)}), 400

    @app.get("/api/rulebt/<jid>")
    def rulebt_job(jid):
        try:
            return jsonify(rt.rulebt.job(jid))
        except ValueError as e:
            return jsonify({"error": str(e)}), 404

    @app.get("/api/replay")
    def replay_sources():
        return jsonify(sources=rt.replay.sources())

    @app.post("/api/replay")
    def replay_start():
        d = body()
        try:
            return jsonify(rt.replay.start(d.get("run_id"), d.get("days") or 30, d.get("change") or {}))
        except (ValueError, TypeError) as e:
            return jsonify({"error": str(e)}), 400

    @app.get("/api/replay/<jid>")
    def replay_job(jid):
        try:
            return jsonify(rt.replay.job(jid))
        except ValueError as e:
            return jsonify({"error": str(e)}), 404

    @app.get("/api/auto/trial")
    def auto_trial():
        return jsonify(rt.trial.view())

    @app.post("/api/auto/trial/restart")
    def auto_trial_restart():
        return jsonify(rt.trial.restart())

    @app.get("/api/market/calm")
    def market_calm():
        try:
            return jsonify(rt.calm.view(request.args.get("years", 3), request.args.get("band", 1)))
        except ValueError:
            return jsonify({"error": "기간·폭을 숫자로 주세요"}), 400

    @app.get("/api/auto/ana")
    def auto_ana():
        return jsonify(items=rt.autotrade.anas())

    @app.get("/api/si")
    def si_view():
        return jsonify(rt.selfimp.view())

    @app.post("/api/si")
    def si_set():
        return jsonify(rt.selfimp.set(body()))

    @app.post("/api/si/ask")
    def si_ask():
        d = body()
        try:
            kind = d.get("kind")
            arg = {"run_id": int(d.get("run_id") or 0), "auto": True} if kind == "auto" else {"horizon": d.get("horizon") or "day"}
            rt.chat.create(kind, arg, "화면에서 직접 만든 질의")
            return jsonify(rt.selfimp.view())
        except (ValueError, TypeError) as e:
            return jsonify({"error": str(e)}), 400

    @app.post("/api/si/ask/<int:aid>/answer")
    def si_answer(aid):
        try:
            r = rt.chat.answer(aid, body().get("text"))
            return jsonify(result=r["result"], view=rt.selfimp.view())
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

    @app.get("/api/si/asks/bundle")
    def si_bundle():
        return jsonify(rt.chat.bundle())

    @app.post("/api/si/asks/bundle")
    def si_bundle_answer():
        try:
            r = rt.chat.answer_bundle(body().get("text"))
            return jsonify(dict(r, view=rt.selfimp.view()))
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

    @app.post("/api/si/ask/<int:aid>/cancel")
    def si_ask_cancel(aid):
        rt.chat.cancel(aid)
        return jsonify(rt.selfimp.view())

    @app.get("/api/auto/journal")
    def auto_journal():
        q = request.args
        try:
            if q.get("day"):
                return jsonify(rt.autotrade.journal_day(q.get("day"), q.get("mode") or "", q.get("mkt") or ""))
            return jsonify(rt.autotrade.journal(q.get("month") or None, q.get("mode") or "", q.get("mkt") or ""))
        except ValueError as e:
            return jsonify(error=str(e)), 400

    @app.get("/api/auto/lab")
    def auto_labs():
        return jsonify(rt.autotrade.labs())

    @app.post("/api/auto/lab/auto")
    def auto_lab_switch():
        with rt._lock:
            rt.autotrade.auto_set(bool(body().get("on")))
            return jsonify(rt.autotrade.labs())

    @app.post("/api/auto/lab")
    def auto_lab_create():
        with rt._lock:
            return jsonify(rt.autotrade.lab_create(body()))

    @app.post("/api/auto/lab/<int:lab>/control")
    def auto_lab_control(lab):
        with rt._lock:
            return jsonify(rt.autotrade.lab_control(lab, body().get("action")))

    @app.post("/api/auto/runs/<int:rid>/budget")
    def auto_budget(rid):
        with rt._lock:
            return jsonify(rt.autotrade.budget(rid, body()))

    @app.post("/api/auto/runs/<int:rid>/review")
    def auto_review(rid):
        with rt._lock:
            rt.autotrade.review(rid)
            return jsonify(rt.autotrade.detail(rid))

    @app.post("/api/auto/proposals/<int:pid>")
    def auto_decide(pid):
        d = body()
        with rt._lock:
            return jsonify(rt.autotrade.decide(pid, d.get("action"), d.get("keys") if isinstance(d.get("keys"), list) else None))

    @app.post("/api/auto/runs/<int:rid>/export")
    def auto_export(rid):
        return app.response_class(rt.autotrade.export_csv(rid), mimetype="text/csv",
                                  headers={"Content-Disposition": f'attachment; filename="auto_{rid}.csv"'})

    # ---------- 단타 조건 대량 훑기(vectorbt) ----------
    @app.get("/api/sweep")
    def sweep_status():
        return jsonify(rt.sweep.status())

    @app.post("/api/sweep")
    def sweep_start():
        from .trading.sweep import SweepError
        try:
            return jsonify(rt.sweep.start(body()))
        except SweepError as e:
            raise ValueError(str(e))

    @app.post("/api/sweep/stop")
    def sweep_stop():
        rt.sweep.stop()
        return jsonify(ok=True)

    @app.post("/api/sweep/apply")
    def sweep_apply():
        st = rt.sweep.status()
        rid = body().get("id")
        r = next((x for x in st.get("top") or [] if x["id"] == rid), None)
        if not r:
            raise ValueError("적용할 조건을 다시 골라 주세요")
        name = st["strategy"]
        p = dict(r["params"])
        hold = p.pop("max_hold_min", None)
        patch = {"strategy": {"name": name, name: p}}
        if hold:
            patch["exit"] = {"max_hold_min": hold}
        rt.settings.update(patch)
        return jsonify(ok=True, strategy=name, params=p, max_hold_min=hold)

    # ---------- 적립식 ----------
    @app.get("/api/dca")
    def dca():
        return jsonify(rt.dca.status())

    @app.get("/api/dca/plans")
    def dca_brief():
        return jsonify(rt.dca.brief())

    @app.get("/api/dca/outlook")
    def dca_outlook():
        return jsonify(rt.dividend.dca_outlook())

    @app.post("/api/dca/draft")
    def dca_draft():
        return jsonify(rt.dca.draft(body()))

    @app.post("/api/dca/plans/bulk")
    def dca_bulk():
        return jsonify(rt.dca.save_many(body()))

    @app.post("/api/dca/plans")
    def dca_save():
        return jsonify(id=rt.dca.save_plan(body()))

    @app.delete("/api/dca/plans/<int:pid>")
    def dca_del(pid):
        rt.dca.delete_plan(pid)
        return jsonify(ok=True)

    @app.put("/api/dca/plans/<int:pid>/enabled")
    def dca_enabled(pid):
        rt.dca.set_enabled(pid, bool(body().get("enabled")))
        return jsonify(ok=True)

    @app.post("/api/dca/plans/<int:pid>/run")
    def dca_run(pid):
        with rt._lock:
            return jsonify(results=rt.dca.run_due(force_plan_id=pid))

    @app.put("/api/dca/config")
    def dca_config():
        d = body()
        patch = {}
        if d.get("mode") in ("fixed", "rebalance"):
            patch["dca_mode"] = d["mode"]
        if "auto" in d:
            patch["dca_auto"] = bool(d["auto"])
        rt.settings.update(patch)
        return jsonify(ok=True)

    # ---------- 설정 ----------
    @app.get("/api/settings")
    def settings_get():
        return jsonify(rt.settings.public())

    @app.put("/api/settings")
    def settings_put():
        stocks_cache.d.clear()
        d = body()
        allowed = {"data_source", "demo_speed", "trade_mode", "kiwoom", "kiwoom_view", "real_orders_allowed", "paper_start_cash",
                   "costs", "holidays", "ntfy_topic", "notify", "dca_window", "public_url", "allowed_origins", "ai", "dart", "naver"}
        patch = {k: v for k, v in d.items() if k in allowed}
        # v7.34: 전자공시·네이버 검색 키 — 화면의 '저장'이 이 두 칸을 버리고 있었다(키가 저장되지 않음). 글자 칸만 받는다.
        for k, keys in (("dart", ("api_key",)), ("naver", ("client_id", "client_secret"))):
            if k in patch:
                v = patch[k] if isinstance(patch[k], dict) else {}
                patch[k] = {x: str(v[x]).strip() for x in keys if isinstance(v.get(x), str)}
        if patch.get("data_source") not in (None, "demo", "kiwoom"):
            raise ValueError("시세 출처를 골라 주세요")
        rt.settings.update(patch)
        with rt._lock:
            rt.rebuild()
        return jsonify(settings=rt.settings.public(), errors=rt.errors)

    @app.post("/api/paper/reset")
    def paper_reset():
        stocks_cache.d.clear()
        eng = body().get("engine")
        b = rt.brokers.get(eng)
        if not b or b.mode != "paper":
            raise ValueError("앱 내 모의 계좌만 초기화할 수 있어요")
        if eng == "scalp" and rt.scalp.open_trades():
            raise ValueError("단타 엔진이 종목을 들고 있어요. 엔진을 멈춘 뒤 초기화해 주세요")
        b.reset(rt.settings.get("paper_start_cash")[eng])
        return jsonify(ok=True)

    @app.post("/api/kiwoom/test")
    def kiwoom_test():
        eng = body().get("engine")
        if eng not in ("scalp", "dca"):
            raise ValueError("계좌를 골라 주세요")
        c = rt._client(eng)
        c.token()
        cash = c.cash()
        q = c.quote("005930")
        return jsonify(ok=True, server="모의투자" if c.mock else "실전", cash=cash, sample=q)

    return app
