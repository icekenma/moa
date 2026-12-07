"""moa 실행: python run.py  →  http://127.0.0.1:8780

종료 코드 3은 "업데이트했으니 다시 띄워 달라"는 뜻이다(run.bat이 처리).
"""
import argparse
from urllib.parse import quote
import os
import webbrowser

from moa.app import access_token, create_app
from moa.db import DB
from moa.runtime import Runtime
from moa.updater import Updater

BASE = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1", help="기본은 이 PC에서만. 휴대폰은 tailscale serve로 연결")
    ap.add_argument("--port", type=int, default=8780)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    os.makedirs(os.path.join(BASE, "data"), exist_ok=True)
    db = DB(os.path.join(BASE, "data", "moa.db"))
    rt = Runtime(db, data_dir=os.path.join(BASE, "data"))
    rt.port = a.port
    updater = Updater(rt, BASE)
    from moa.ship import AlbumShip, git_reader      # 사진편집 프로그램 수정분 자동 배달
    rt.ship = AlbumShip(db, os.path.join(BASE, "data"), BASE, rt.album, git=git_reader(updater.git_path, BASE) if updater.available else None)
    app = create_app(rt, updater)
    updater.start()
    rt.ship.start()
    rt.prep.start()                                   # 장 마감 뒤 넓게 훑기 · 장 시작 전 리서치
    url = f"http://127.0.0.1:{a.port}"
    print(f"moa 실행 중: {url}  (끄려면 이 창을 닫으세요)")
    print(f"휴대폰 접속 토큰: {access_token(db)}")
    if a.host not in ("127.0.0.1", "localhost", "::1"):
        print("[주의] --host를 바꾸면 같은 와이파이의 다른 기기에도 암호화 없이(http) 열려요. 휴대폰은 tailscale serve 연결을 권해요")
    if updater.available:
        ver = open(os.path.join(BASE, "VERSION"), encoding="utf-8").read().strip() if os.path.exists(os.path.join(BASE, "VERSION")) else "?"
        print(f"버전 v{ver} · GitHub 자동 업데이트 {'켜짐' if rt.settings.get('auto_update') else '꺼짐'}")
    else:
        print("자동 업데이트 꺼짐: Git 또는 GitHub 연결이 없어요")
    pub = rt.settings.get("public_url")
    if pub:
        print(f"휴대폰 연결 주소: https://icekenma.github.io/moa/#connect?server={quote(pub, safe='')}&token={access_token(db)}")
    if not a.no_browser:
        webbrowser.open(url)
    try:  # 응답에 서버 종류·버전을 드러내지 않는다
        from werkzeug.serving import WSGIRequestHandler
        WSGIRequestHandler.server_version, WSGIRequestHandler.sys_version = "moa", ""
    except Exception:
        pass
    app.run(host=a.host, port=a.port, debug=False, use_reloader=False, threaded=True)


if __name__ == "__main__":
    main()
