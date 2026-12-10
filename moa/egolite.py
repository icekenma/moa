"""Ego Lite 브라우저(citrolabs/ego-lite) 연결: 노트북에 깔린 Ego Lite를 우석World가 직접 부려 쓴다(v5.74).

- Ego Lite는 내 크롬 로그인 상태를 그대로 쓰는 크로미움 브라우저이고, `ego-browser nodejs`로 자바스크립트 작업을 받는다.
  작업은 브라우저 안의 따로 떨어진 공간(Space)에서 돌아 내가 쓰는 탭을 건드리지 않는다.
- 우석World는 작업 파일(.mjs, UTF-8)을 data/ego/에 쓰고 `ego-browser nodejs < 파일`로 돌린 뒤, 마지막 줄의 @@EGO@@{json}을 읽는다.
- 한 번에 한 작업만(잠금). 오래 걸리니 화면 요청은 뒤에서 돌리고(job) 상태만 돌려준다.
- 설치 직후에는 이미 켜 둔 우석World 서버의 PATH에 ego-browser가 없을 수 있어 윈도 사용자 PATH(레지스트리)도 찾아본다.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime

MARK = "@@EGO@@"
DOWNLOAD = "https://lite.ego.app/"


def _win_user_paths():
    if sys.platform != "win32":
        return []
    try:
        import winreg
        out = []
        for root, key in ((winreg.HKEY_CURRENT_USER, "Environment"),
                          (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
            try:
                with winreg.OpenKey(root, key) as k:
                    out += os.path.expandvars(winreg.QueryValueEx(k, "Path")[0]).split(";")
            except OSError:
                pass
        return [p for p in out if p]
    except Exception:
        return []


class EgoError(RuntimeError):
    pass


# 수집이 여는 사이트가 위치·알림 권한을 물으면 Ego Lite가 작업을 멈추고 사람에게 넘긴다(2026-12-08 실제: 네이버 플레이스 목록이 위치를 물어
# "permission prompt for location access has appeared"로 끝남). 수집에는 필요 없는 권한이라, Ego Lite 안내대로 주소를 열기 전에 그 사이트에만
# '거절'로 정해 둔다(이번 작업 동안만 유효). 허용(granted)으로 바꾸지 않는다.
_DENY_JS = r"""
  const deny = async (u) => { try { const { targetInfo } = await page.cdp('Target.getTargetInfo'); const origin = new URL(u).origin;
      for (const name of ['geolocation', 'notifications']) { try { await page.cdp('Browser.setPermission', { permission: { name }, setting: 'denied', origin, browserContextId: targetInfo.browserContextId }); } catch (e) {} }
    } catch (e) {} };"""
HANDOFF = "now controls this task space"       # Ego Lite가 작업을 사람에게 넘겼을 때 찍는 글


# 네이버 블로그 관리 화면(안쪽 틀 papermain)에서 쓰는 도우미. 저장 버튼은 한 번만 누른다(다시 누르면 새 항목이 두 번 생긴다)
_ADMIN_JS = r"""
  const base = 'https://admin.blog.naver.com/';
  // 관리 화면은 안쪽 틀(papermain)에서 돈다. 틀 안에서 함수를 돌리는 도우미(틀이 없으면 그 문서에서)
  const pe = (fn, arg) => page.evaluate(([src, a]) => { const f = document.getElementById('papermain'); const w = f ? f.contentWindow : window;
    return w.eval('(' + src + ')')(a); }, [fn.toString(), arg === undefined ? null : arg]);
  const frameOff = () => page.evaluate(() => { const f = document.getElementById('papermain'); if (!f) return { x: 0, y: 0 }; const b = f.getBoundingClientRect(); return { x: b.left, y: b.top }; });
  const quiet = async () => {
    await page.evaluate(() => { window.__al = window.__al || []; window.alert = (m) => { window.__al.push(String(m)); }; window.confirm = (m) => { window.__al.push('confirm: ' + m); return true; }; });
    await pe(() => { const T = window.parent; window.__mk = 1; window.alert = (m) => { T.__al.push(String(m)); }; window.confirm = (m) => { T.__al.push('confirm: ' + m); return true; };
      window.addEventListener('error', (e) => { T.__al.push('error: ' + e.message); }); return 1; }); };
  const alerts = () => page.evaluate(() => (window.__al || []).splice(0));
  const waitTree = async () => { for (let i = 0; i < 40; i++) { try { if (await pe(() => !!document.querySelector('#tree li'))) return true; } catch (e) {} await page.waitForTimeout(500); } return false; };
  const names = (sel) => pe((q) => [...document.querySelectorAll(q)].map((x) => (x.childNodes[0] ? x.childNodes[0].textContent : x.innerText).trim()), sel);
  const clickAt = async (find, arg, label) => {
    const has = await pe(find, arg); if (!has) return false;
    await page.waitForTimeout(250);
    const o = await frameOff(); const r = await pe(find, arg);
    await page.mouse.click(o.x + r.x, o.y + r.y, { label }); await page.waitForTimeout(500); return true; };
  const byText = ([q, t]) => { const el = [...document.querySelectorAll(q)].find((x) => (x.childNodes[0] ? x.childNodes[0].textContent : x.innerText).trim() === t && x.offsetParent);
    if (!el) return null; el.scrollIntoView({ block: 'center' }); const b = el.getBoundingClientRect(); return { x: b.left + Math.min(b.width / 2, 30), y: b.top + b.height / 2 }; };
  const byCss = (q) => { const el = [...document.querySelectorAll(q)].find((x) => x.offsetParent); if (!el) return null; el.scrollIntoView({ block: 'center' });
    const b = el.getBoundingClientRect(); return { x: b.left + b.width / 2, y: b.top + b.height / 2 }; };
  const clickText = (sel, text, label) => clickAt(byText, [sel, text], label);
  // 저장 뒤 틀이 다시 불렸는지(표시 __mk가 사라짐) 본다
  const settled = async () => { for (let i = 0; i < 30; i++) { await page.waitForTimeout(700); let mk = 0; try { mk = await pe(() => window.__mk || 0); } catch (e) { mk = 0; } if (!mk) return true; } return false; };
  const CAT = '#tree span._categoryName';
  out.before = await names(CAT);
  const setName = async (name) => {
    await clickAt(byCss, '#category_name', 'category name');
    await pe(() => { const i = document.getElementById('category_name'); i.focus(); i.select(); return 1; });
    await page.keyboard.insertText(name);
    await pe(() => { const i = document.getElementById('category_name'); if (typeof onKeyUp === 'function') onKeyUp(i.value);
      i.dispatchEvent(new Event('keyup', { bubbles: true })); i.dispatchEvent(new Event('change', { bubbles: true })); i.blur(); return 1; });
    await page.waitForTimeout(400); };
  const okBtn = () => { const el = [...document.querySelectorAll('a,button,input[type=button],input[type=submit],input[type=image]')].find((x) => x.offsetParent && ((x.innerText || x.value || x.alt || '').trim() === '확인'));
    if (!el) return null; el.scrollIntoView({ block: 'center' }); const b = el.getBoundingClientRect(); return { x: b.left + b.width / 2, y: b.top + b.height / 2, tag: el.outerHTML.slice(0, 160) }; };
"""


class EgoLite:
    def __init__(self, data_dir=None, runner=None):
        self.dir = os.path.join(data_dir or tempfile.gettempdir(), "ego")
        self.runner = runner            # 시험용: runner(js, timeout) -> stdout 글
        self.lock = threading.Lock()
        self._st = None
        self._st_at = 0.0
        self.sync = False               # 시험용: 뒤에서 돌리지 않고 바로

    # ---------- 찾기·상태 ----------
    def exe(self):
        p = shutil.which("ego-browser")
        if p:
            return p
        for d in _win_user_paths():
            for name in ("ego-browser.cmd", "ego-browser.exe", "ego-browser.bat", "ego-browser"):
                f = os.path.join(d, name)
                if os.path.isfile(f):
                    return f
        return None

    def status(self, fresh=False):
        """{installed, ready, path, msg} — 10분 동안 기억(확인할 때마다 노드 프로세스가 뜨므로)."""
        keep = 600 if (self._st or {}).get("ready") else 30      # 안 된다는 결과는 30초만 기억(켠 뒤 10분 동안 꺼진 것으로 보이던 것)
        if not fresh and self._st and time.time() - self._st_at < keep:
            return self._st
        if self.runner:
            st = {"installed": True, "ready": True, "path": "(test)", "msg": "준비됨"}
        else:
            p = self.exe()
            if not p:
                st = {"installed": False, "ready": False, "path": "", "msg": "노트북에 Ego Lite가 없어요"}
            else:
                try:
                    out = self._exec(p, f'console.log("{MARK}" + JSON.stringify({{ok: true}}));', 40)
                    ok = MARK in out
                    st = {"installed": True, "ready": ok, "path": p, "msg": "준비됨" if ok else ("Ego Lite가 응답하지 않아요. 앱을 켜 두세요" + (f" (ego-browser 출력: {self.last_out[-160:]})" if getattr(self, "last_out", "") else " (ego-browser 출력 없음)"))}
                except Exception as e:
                    st = {"installed": True, "ready": False, "path": p, "msg": f"Ego Lite를 켜 주세요({str(e)[:80]})"}
        st["at"] = datetime.now().isoformat(timespec="seconds")
        self._st, self._st_at = st, time.time()
        return st

    def ready(self):
        try:
            return bool(self.status()["ready"])
        except Exception:
            return False

    # ---------- 실행 ----------
    def _exec(self, exe, js, timeout):
        """작업을 돌리고 stdout+stderr 글을 돌려준다. 먼저 표준입력으로 넘기고(맥·Git Bash 방식),
        결과 표시가 없으면 윈도 cmd 방식 `ego-browser nodejs -e "<코드>"`로 한 번 더 돌린다(2026-12-07: 윈도에서
        표준입력 방식이 아무것도 찍지 않아 '응답하지 않아요'로 보였다. 공식 윈도 안내는 -e 방식)."""
        os.makedirs(self.dir, exist_ok=True)
        fn = os.path.join(self.dir, f"task-{datetime.now():%Y%m%d-%H%M%S}-{os.getpid()}-{threading.get_ident() % 10000}.mjs")
        with open(fn, "w", encoding="utf-8") as f:
            f.write(js)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            with open(fn, "rb") as fin:
                r = subprocess.run([exe, "nodejs"], stdin=fin, capture_output=True, timeout=timeout, creationflags=flags)
            out = (r.stdout or b"").decode("utf-8", "replace") + "\n" + (r.stderr or b"").decode("utf-8", "replace")
            if MARK not in out and HANDOFF not in out:          # 사람에게 넘어간 작업은 다시 돌리지 않는다(같은 창이 두 번 뜬다)
                # 코드를 명령줄에 통째로 넣으면 cmd가 따옴표·특수문자를 깨뜨리니, 작업 파일을 불러오는 한 줄만 넘긴다(도우미 함수는 전역이라 보인다)
                url = "file:///" + os.path.abspath(fn).replace("\\", "/").lstrip("/")
                r2 = subprocess.run([exe, "nodejs", "-e", f"await import('{url}')"], stdin=subprocess.DEVNULL, capture_output=True,
                                    timeout=timeout, creationflags=flags)
                out2 = (r2.stdout or b"").decode("utf-8", "replace") + "\n" + (r2.stderr or b"").decode("utf-8", "replace")
                if MARK in out2 or not out.strip():
                    r, out = r2, out2
        finally:
            try:
                os.remove(fn)
            except OSError:
                pass
        if r.returncode and MARK not in out:
            raise EgoError(out.strip()[-300:] or f"ego-browser 종료 코드 {r.returncode}")
        self.last_out = out.strip()[-300:]
        return out

    def run(self, js, timeout=180):
        """작업 하나를 돌리고 마지막 @@EGO@@ 결과(dict)를 돌려준다."""
        if not self.lock.acquire(timeout=timeout):
            raise EgoError("다른 Ego Lite 작업이 끝나길 기다리다 멈췄어요")
        try:
            if self.runner:
                out = self.runner(js, timeout)
            else:
                exe = self.exe()
                if not exe:
                    raise EgoError("노트북에 Ego Lite(ego-browser)가 없어요. lite.ego.app에서 설치하고 첫 실행 안내를 마쳐 주세요")
                out = self._exec(exe, js, timeout)
        except subprocess.TimeoutExpired:
            raise EgoError(f"Ego Lite 작업이 {timeout}초 안에 끝나지 않았어요")
        finally:
            self.lock.release()
        line = next((ln for ln in reversed(out.splitlines()) if ln.startswith(MARK)), None)
        if not line and HANDOFF in out:
            what = "위치 권한" if "location access" in out else "알림 권한" if "notifications" in out else "권한"
            raise EgoError(f"사이트가 {what}을 묻는 창을 띄워 Ego Lite가 멈췄어요. Ego Lite 오른쪽 위 'Needs attention'에서 그 창을 '차단'으로 닫은 뒤 다시 모아 주세요")
        if not line:
            raise EgoError("Ego Lite 결과를 읽지 못했어요: " + out.strip()[-200:])
        res = json.loads(line[len(MARK):])
        if res.get("error"):
            raise EgoError(res["error"])
        return res

    def job(self, fn):
        """화면 요청이 기다리지 않게 뒤에서 돌린다(시험에서는 바로)."""
        if self.sync:
            fn()
            return
        threading.Thread(target=fn, daemon=True, name="ego-job").start()

    @staticmethod
    def script(name, data, body):
        """작업 하나: 공간을 열고 body를 돌린 뒤 결과를 찍는다. 실패해도 결과 줄은 남긴다."""
        return ("const D = " + json.dumps(data, ensure_ascii=True) + ";\n"
                "const out = {};\n"
                "let task = null;\n"
                "try {\n"
                f"  task = await taskSpace({json.dumps(name, ensure_ascii=True)} + ' ' + Date.now());\n"
                "  const page = task.page('p1');\n"
                "  await (async () => {\n"
                f"{body}\n"
                "  })();\n"
                "} catch (e) { out.error = String((e && e.message) || e).slice(0, 400); }\n"
                "try { if (task && !out.handoff) await task.finish({ keep: out.keep || [] }); } catch (e) { out.finish_error = String(e).slice(0, 120); }\n"
                f"console.log({json.dumps(MARK)} + JSON.stringify(out));\n")

    # ---------- 작업들 ----------
    def read_pages(self, urls, per=20000):
        """실제 브라우저(내 로그인·쿠키)로 페이지를 열어 본문 글자를 읽는다. 자동 접속을 막는 사이트용."""
        body = """
  out.pages = [];
  for (const u of D.urls) {
    try {
      await page.goto(u, { timeout: 25000 });
      try { await page.waitForLoadState('load', { timeout: 8000 }); } catch (e) {}
      const text = await page.evaluate((n) => (document.body ? document.body.innerText : '').slice(0, n), D.per);
      out.pages.push({ url: u, ok: true, final: await page.url(), text });
    } catch (e) { out.pages.push({ url: u, ok: false, err: String((e && e.message) || e).slice(0, 160) }); }
  }"""
        return self.run(self.script("blog source check", {"urls": list(urls)[:6], "per": per}, body), timeout=60 + 35 * len(urls))["pages"]

    def open_keep(self, url, name="woosuk world"):
        """노트북 Ego Lite에 주소를 열어 두고 사람에게 넘긴다(구글 로그인 동의처럼 사람이 눌러야 하는 화면)."""
        body = """
  await page.goto(D.url, { timeout: 30000 });
  out.url = await page.url();
  out.keep = ['p1'];"""
        return self.run(self.script(name, {"url": url}, body), timeout=60)

    def peek(self, url, n=60000, steps=None, shot=None):
        """화면 구조 읽기(자동화를 짜기 전에): 주소를 열어 접근성 스냅샷·iframe 주소·HTML 앞부분을 돌려준다.
        steps(있으면 차례로): {"frame": css}=그 iframe 주소로 들어가기, {"click": css}, {"text": "단추 글자"}=그 글자의 단추 누르기,
        {"wait": ms}, {"html": css}=그 요소들의 HTML을 out.parts에, {"js": 식}=페이지에서 계산한 값을 out.parts에. shot=화면 사진 저장 경로."""
        body = r"""
  await page.goto(D.url, { timeout: 40000 });
  try { await page.waitForLoadState('load', { timeout: 15000 }); } catch (e) {}
  await page.waitForTimeout(1500);
  out.parts = []; out.steps = [];
  await page.evaluate(() => { window.__al = []; window.alert = (m) => { window.__al.push(String(m)); }; window.confirm = (m) => { window.__al.push('confirm: ' + m); return false; }; });
  for (const s of (D.steps || [])) {
    try {
      if (s.frame) { const src = await page.evaluate((q) => { const f = document.querySelector(q); return f ? f.src : ''; }, s.frame);
        if (src) { await page.goto(src, { timeout: 40000 }); await page.waitForTimeout(2500); } out.steps.push('frame ' + (src || 'none')); }
      else if (s.click) { const r = await page.evaluate((q) => { const el = [...document.querySelectorAll(q)].find((x) => x.offsetParent); if (!el) return null; el.scrollIntoView({ block: 'center' });
          const b = el.getBoundingClientRect(); return { x: b.left + b.width / 2, y: b.top + b.height / 2 }; }, s.click);
        if (r) await page.mouse.click(r.x, r.y, { label: 'probe click' }); out.steps.push('click ' + s.click + (r ? ' ok' : ' none')); await page.waitForTimeout(900); }
      else if (s.text) { const r = await page.evaluate((t) => { const el = [...document.querySelectorAll('button,a,[role=button]')].find((x) => x.offsetParent && (x.innerText || '').trim() === t); if (!el) return null;
          el.scrollIntoView({ block: 'center' }); const b = el.getBoundingClientRect(); return { x: b.left + b.width / 2, y: b.top + b.height / 2 }; }, s.text);
        if (r) await page.mouse.click(r.x, r.y, { label: 'probe click' }); out.steps.push('text ' + s.text + (r ? ' ok' : ' none')); await page.waitForTimeout(900); }
      else if (s.wait) { await page.waitForTimeout(Math.min(Number(s.wait) || 0, 15000)); }
      else if (s.html) { out.parts.push({ q: s.html, html: await page.evaluate(([q, n]) => [...document.querySelectorAll(q)].slice(0, 6).map((x) => x.outerHTML.slice(0, n)), [s.html, s.n || 6000]) }); }
      else if (s.js) { out.parts.push({ js: s.js, val: await page.evaluate((src) => { try { return JSON.parse(JSON.stringify(eval(src))); } catch (e) { return 'ERR ' + e; } }, s.js) }); }
    } catch (e) { out.steps.push('ERR ' + String((e && e.message) || e).slice(0, 160)); }
  }
  out.url = await page.url();
  out.alerts = await page.evaluate(() => window.__al || []).catch(() => []);
  try { out.snap = String(await page.snapshot()).slice(0, D.n); } catch (e) { out.snap_err = String(e).slice(0, 200); }
  out.dom = await page.evaluate((n) => ({
    title: document.title,
    frames: [...document.querySelectorAll('iframe,frame')].map((f) => ({ id: f.id, name: f.name, src: f.src })),
    html: document.documentElement.outerHTML.slice(0, n),
  }), D.n);
  if (D.shot) { try { out.shot = await page.screenshot({ path: D.shot }); } catch (e) { out.shot_err = String(e).slice(0, 160); } }"""
        return self.run(self.script("woosuk world peek", {"url": url, "n": n, "steps": steps or [], "shot": (shot or "").replace("\\", "/")}, body), timeout=150)

    def harvest(self, pages, fn_js, name="gather"):
        """수집(v6.31, moa/gather.py): 주소를 차례로 열어 페이지 안에서 읽기 함수(fn_js)를 돌린 결과를 돌려준다. 읽기만 한다
        (누르기·입력 없음). 늦게 뜨는 목록을 위해 아래로 두 번 내려 본 뒤 읽는다. 사람 확인 화면은 넘기지 않고 wall로 알린다."""
        body = "  const HARVEST = " + fn_js + ";" + _DENY_JS + r"""
  out.pages = [];
  for (const pg of D.pages) {
    const r = { url: pg.url, ok: false };
    try {
      await deny(pg.url);
      await page.goto(pg.url, { timeout: 30000 });
      try { await page.waitForLoadState('load', { timeout: 12000 }); } catch (e) {}
      await page.waitForTimeout(1500);
      for (let i = 0; i < 2; i++) { await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight)); await page.waitForTimeout(900); }
      const got = await page.evaluate(HARVEST, pg.opt);
      Object.assign(r, got, { ok: true, final: await page.url(), title: await page.evaluate(() => document.title.slice(0, 120)) });
    } catch (e) { r.err = String((e && e.message) || e).slice(0, 200); }
    out.pages.push(r);
    await page.waitForTimeout(1200);
  }"""
        data = {"pages": [{"url": p["url"], "opt": p.get("opt") or {}} for p in list(pages)[:12]]}        # 수집 한 번의 주소 수는 부르는 쪽(gather.MAX_URLS, gather_auto.LISTS)이 정한다. 여기는 그 최댓값
        return self.run(self.script(name, data, body), timeout=60 + 60 * len(data["pages"]))["pages"]

    def read_articles(self, urls, fn_js, opt=None, name="gather read"):
        """수집의 주제 글·사진(v6.32): 글 주소를 하나씩 열어 본문 글자와 본문 안 사진 주소를 읽는다. 읽기만 한다(누르기·입력 없음).
        늦게 뜨는 사진을 위해 끝까지 세 번에 나눠 내려 본 뒤 읽는다. 한 번에 12편까지."""
        body = "  const ARTICLE = " + fn_js + ";" + _DENY_JS + r"""
  out.pages = [];
  for (const u of D.urls) {
    const r = { url: u, ok: false };
    try {
      await deny(u);
      await page.goto(u, { timeout: 30000 });
      try { await page.waitForLoadState('load', { timeout: 12000 }); } catch (e) {}
      await page.waitForTimeout(1200);
      for (let i = 1; i <= 3; i++) { await page.evaluate((k) => window.scrollTo(0, document.body.scrollHeight * k / 3), i); await page.waitForTimeout(700); }
      const got = await page.evaluate(ARTICLE, D.opt);
      Object.assign(r, got, { ok: true, final: await page.url() });
    } catch (e) { r.err = String((e && e.message) || e).slice(0, 200); }
    out.pages.push(r);
    await page.waitForTimeout(1500);
  }"""
        data = {"urls": list(urls)[:12], "opt": opt or {}}
        return self.run(self.script(name, data, body), timeout=60 + 45 * len(data["urls"]))["pages"]

    def naver_stats(self, blog_id, pages=4):
        """내 블로그 글 목록(모바일)을 내 로그인으로 읽어 글마다 누적 조회수를 돌려준다(v6.10). 읽기만 한다."""
        body = r"""
  await page.goto('https://m.blog.naver.com/' + D.blog, { timeout: 40000 });
  try { await page.waitForLoadState('load', { timeout: 15000 }); } catch (e) {}
  await page.waitForTimeout(1200);
  await page.evaluate(([blog, pages]) => {
    window.__st = { done: false, items: [], err: '' };
    (async () => {
      try {
        for (let p = 1; p <= pages; p++) {
          const r = await fetch('/api/blogs/' + blog + '/post-list?categoryNo=0&itemCount=30&page=' + p, { credentials: 'include' });
          const j = await r.json();
          const it = (j.result && j.result.items) || [];
          for (const x of it) window.__st.items.push({ logNo: String(x.logNo), titleWithInspectMessage: x.titleWithInspectMessage || '', readCount: x.readCount,
            commentCnt: x.commentCnt, sympathyCnt: x.sympathyCnt, addDate: x.addDate, categoryName: x.categoryName || '' });
          if (it.length < 30) break;
        }
      } catch (e) { window.__st.err = String(e).slice(0, 160); }
      try {                                       // 카테고리 목록(이름·번호·상위)도 같이 읽는다(v6.27). 읽기만 한다
        const r = await fetch('/api/blogs/' + blog + '/category-list', { credentials: 'include' });
        const j = await r.json();
        window.__st.cats = ((j.result && j.result.mylogCategoryList) || []).filter((c) => !c.divisionLine && c.categoryNo > 0)
          .map((c) => ({ no: c.categoryNo, name: c.categoryName || '', parent: c.parentCategoryNo || null, posts: c.postCnt || 0, seq: c.directorySeq || 0 }));
      } catch (e) { /* 목록을 못 읽어도 조회수는 쓴다 */ }
      window.__st.done = true;
    })();
  }, [D.blog, D.pages]);
  for (let i = 0; i < 40; i++) {
    await page.waitForTimeout(500);
    if (await page.evaluate(() => !!(window.__st && window.__st.done))) break;
  }
  const st = await page.evaluate(() => window.__st || {});
  out.items = st.items || [];
  out.cats = st.cats || [];
  if (st.err) out.error = st.err;"""
        return self.run(self.script("woosuk world blog stats", {"blog": blog_id, "pages": int(pages)}, body), timeout=90)

    def naver_stat_api(self, blog_id, paths):
        """네이버 블로그 통계 화면(내 로그인)에서 통계 자료를 읽는다(v6.11). paths: {이름: '/api/blog/...'} → out.data {이름: 받은 글자}. 읽기만 한다."""
        body = r"""
  await page.goto('https://admin.blog.naver.com/' + D.blog + '/stat/today', { timeout: 40000 });
  try { await page.waitForLoadState('load', { timeout: 15000 }); } catch (e) {}
  await page.waitForTimeout(1500);
  const src = await page.evaluate(() => { const f = document.querySelector('#statmain'); return f ? f.src : ''; });
  if (!src || src.indexOf('https://blog.stat.naver.com/') !== 0) { out.error = '통계 화면을 열지 못했어요(네이버 로그인 확인)'; return; }
  await page.goto(src, { timeout: 40000 });
  await page.waitForTimeout(1500);
  await page.evaluate((paths) => {
    window.__sd = { left: Object.keys(paths).length, data: {} };
    for (const k of Object.keys(paths)) {
      fetch(paths[k], { credentials: 'include' }).then((r) => r.text()).then((t) => { window.__sd.data[k] = t.slice(0, 80000); })
        .catch((e) => { window.__sd.data[k] = ''; }).then(() => { window.__sd.left -= 1; });
    }
  }, D.paths);
  for (let i = 0; i < 40; i++) {
    await page.waitForTimeout(500);
    if (await page.evaluate(() => !!(window.__sd && window.__sd.left <= 0))) break;
  }
  out.data = await page.evaluate(() => (window.__sd || {}).data || {});"""
        paths = {str(k): str(v) for k, v in (paths or {}).items() if str(v).startswith("/api/blog/")}
        return self.run(self.script("woosuk world blog stat pages", {"blog": blog_id, "paths": paths}, body), timeout=120)

    def naver_menu(self, blog_id, cats, renames=None, off=("prologueUseYN", "mapviewUseYN", "libraryUseYN", "memologUseYN")):
        """네이버 블로그 관리 화면에서 카테고리를 만들고(있으면 그대로) 상단 메뉴에 올린다. 지우는 일은 하지 않는다.
        cats: [{name, seq(주제분류 번호, 없으면 0)}] 순서대로. renames: {옛 이름: 새 이름}. off: 끌 메뉴 체크 상자 id.
        알림창(alert·confirm)은 페이지 안에서 받아 적어 out.alerts로 돌려준다(브라우저 창이 뜨면 작업이 멈춘다)."""
        body = _ADMIN_JS + r"""  out.log = [];
  // ---- 1) 카테고리
  await page.goto(base + 'AdminMain.naver?blogId=' + D.blog + '&Redirect=Categoryinfo', { timeout: 40000 });
  if (/nid\.naver\.com/.test(await page.url())) { out.state = 'login'; out.handoff = true; await task.handOff(); return; }
  if (!(await waitTree())) throw new Error('category screen did not load');
  await page.waitForTimeout(1200); await quiet();
  let changed = false;
  for (const [from, to] of Object.entries(D.renames || {})) {
    const cur = await names(CAT);
    if (cur.includes(from) && !cur.includes(to) && await clickText(CAT, from, 'category ' + from)) { await setName(to); changed = true; out.log.push('rename ' + from + ' > ' + to); }
  }
  for (const c of D.cats) {
    let cur = await names(CAT);
    if (!cur.includes(c.name)) {
      await clickText('#tree li.first-child span', '카테고리 전체보기', 'all categories');
      const n0 = cur.length;
      await clickAt(byCss, 'img._addCategoryView', 'add category');
      await page.waitForTimeout(700);
      cur = await names(CAT);
      if (cur.length !== n0 + 1) { out.log.push('add failed ' + c.name); continue; }
      await setName(c.name); changed = true; out.log.push('add ' + c.name);
    } else { await clickText(CAT, c.name, 'category ' + c.name); }
    if (c.seq) {
      const ok = await pe((id) => { const r = document.getElementById('seq' + id); if (!r) return 'none'; if (r.checked) return 'same'; r.click(); return 'set'; }, c.seq);
      if (ok === 'set') { changed = true; out.log.push('topic ' + c.name + ' ' + c.seq); }
      await page.waitForTimeout(300);
    }
  }
  out.staged = await names(CAT);
  if (changed) {
    out.ok_btn = (await pe(okBtn) || {}).tag || null;
    await clickAt(okBtn, null, 'save categories');
    out.cat_reloaded = await settled();
    out.alerts_cat = await alerts();
    // 저장은 한 번만 누른다: 반응이 늦다고 다시 저장하면 새 카테고리가 두 번 만들어진다(2026-12-07 실제로 겹쳐 만들어짐)
  }
  await page.goto(base + 'AdminMain.naver?blogId=' + D.blog + '&Redirect=Categoryinfo', { timeout: 40000 });
  await waitTree(); await page.waitForTimeout(1000);
  out.cats = await names(CAT);
  // ---- 2) 상단 메뉴
  await page.goto(base + D.blog + '/config/topmenu', { timeout: 40000 });
  if (!(await waitTree())) throw new Error('top menu screen did not load');
  await page.waitForTimeout(1200); await quiet();
  const SEL = 'ul.admin_selected_category li';
  const picked = () => pe((q) => [...document.querySelectorAll(q)].map((x) => x.innerText.replace(/[×xX✕]\s*$/, '').trim()), SEL);
  let tchanged = false;
  for (const id of D.off) {
    const r = await pe((i) => { const c = document.getElementById(i); if (!c || !c.checked) return false; c.click(); return true; }, id);
    if (r) { tchanged = true; out.log.push('off ' + id); }
  }
  for (const c of D.cats) {
    const cur = await picked();
    if (cur.some((t) => t.includes(c.name)) || !out.cats.includes(c.name)) continue;
    if (!(await clickText('#tree li:not(.first-child) span', c.name, 'menu category ' + c.name))) { out.log.push('menu not found ' + c.name); continue; }
    await clickAt(byCss, 'a.btnSelect', 'select for top menu');
    await page.waitForTimeout(500); tchanged = true; out.log.push('menu ' + c.name);
  }
  out.menu_staged = await picked();
  if (tchanged) {
    await clickAt(byCss, 'a.submit', 'save top menu');
    out.menu_reloaded = await settled();
    out.alerts_menu = await alerts();
  }
  await page.goto(base + D.blog + '/config/topmenu', { timeout: 40000 });
  await waitTree(); await page.waitForTimeout(1000);
  out.menu = await picked();
  try { out.nos = await pe(() => gsCategory.result.list.map((c) => ({ no: c.categoryNo, name: c.categoryName }))); } catch (e) { out.nos = []; }
  out.checks = await pe((ids) => Object.fromEntries(ids.concat(['tagUseYN']).map((i) => [i, !!(document.getElementById(i) || {}).checked])), D.off);
  out.state = 'done';"""
        return self.run(self.script("naver blog menu", {"blog": blog_id, "cats": cats, "renames": renames or {}, "off": list(off)}, body), timeout=300)

    def naver_subcat(self, blog_id, parent, name, seq=0):
        """parent 카테고리 아래에 하위 카테고리 name을 만든다(있으면 그대로). 지우거나 옮기지 않는다. 반환: {state, nos:[{no,name,parent}]}"""
        body = _ADMIN_JS + r"""
  out.log = [];
  await page.goto(base + 'AdminMain.naver?blogId=' + D.blog + '&Redirect=Categoryinfo', { timeout: 40000 });
  if (/nid\.naver\.com/.test(await page.url())) { out.state = 'login'; out.handoff = true; await task.handOff(); return; }
  if (!(await waitTree())) throw new Error('category screen did not load');
  await page.waitForTimeout(1200); await quiet();
  const cur = await names(CAT);
  out.before = cur;
  if (!cur.includes(D.parent)) throw new Error('parent category not found');
  if (!cur.includes(D.name)) {
    if (!(await clickText(CAT, D.parent, 'category ' + D.parent))) throw new Error('parent not clickable');
    await clickAt(byCss, 'img._addCategoryView', 'add category');
    await page.waitForTimeout(700);
    const after = await names('#tree span._categoryName');
    const child = await pe(([par]) => { const li = [...document.querySelectorAll('#tree > li')].find((x) => { const s = x.querySelector(':scope > div span._categoryName'); return s && s.textContent.trim() === par; });
      return li ? li.querySelectorAll(':scope > ul > li').length : -1; }, [D.parent]);
    out.log.push('children under parent: ' + child + ', total ' + after.length);
    if (child < 1 || after.length !== cur.length + 1) throw new Error('child was not created under parent');
    await setName(D.name);
    if (D.seq) await pe((id) => { const r = document.getElementById('seq' + id); if (r && !r.checked) r.click(); return 1; }, D.seq);
    out.staged = await names(CAT);
    if (!out.staged.includes(D.name)) throw new Error('name was not applied');
    await clickAt(okBtn, null, 'save categories');
    out.reloaded = await settled();
    out.alerts = await alerts();
    await page.goto(base + 'AdminMain.naver?blogId=' + D.blog + '&Redirect=Categoryinfo', { timeout: 40000 });
    await waitTree(); await page.waitForTimeout(1000);
  }
  out.cats = await names(CAT);
  await page.goto(base + D.blog + '/config/topmenu', { timeout: 40000 });
  await waitTree(); await page.waitForTimeout(800);
  try { out.nos = await pe(() => gsCategory.result.list.map((c) => ({ no: c.categoryNo, name: c.categoryName, parent: c.parentCategoryNo }))); } catch (e) { out.nos = []; }
  out.state = out.cats.includes(D.name) ? 'done' : 'not saved';"""
        return self.run(self.script("naver blog subcategory", {"blog": blog_id, "parent": parent, "name": name, "seq": int(seq or 0)}, body), timeout=240)

    def naver_topic(self, blog_id, seq):
        """기본 설정 › 블로그 정보의 '블로그 주제'를 고르고 저장한다(다른 칸은 건드리지 않음)."""
        body = r"""
  const pe = (fn, arg) => page.evaluate(([src, a]) => { const f = document.getElementById('papermain'); const w = f ? f.contentWindow : window;
    return w.eval('(' + src + ')')(a); }, [fn.toString(), arg === undefined ? null : arg]);
  const frameOff = () => page.evaluate(() => { const f = document.getElementById('papermain'); if (!f) return { x: 0, y: 0 }; const b = f.getBoundingClientRect(); return { x: b.left, y: b.top }; });
  const clickAt = async (find, arg, label) => { if (!(await pe(find, arg))) return false; await page.waitForTimeout(250);
    const o = await frameOff(); const r = await pe(find, arg); await page.mouse.click(o.x + r.x, o.y + r.y, { label }); await page.waitForTimeout(600); return true; };
  const byCss = (q) => { const el = [...document.querySelectorAll(q)].find((x) => x.offsetParent); if (!el) return null; el.scrollIntoView({ block: 'center' });
    const b = el.getBoundingClientRect(); return { x: b.left + b.width / 2, y: b.top + b.height / 2 }; };
  const cur = () => pe(() => ((document.getElementById('showBlogThemeList') || {}).innerText || '').trim());
  const open = async () => { await page.goto('https://admin.blog.naver.com/' + D.blog + '/config/bloginfo', { timeout: 40000 });
    for (let i = 0; i < 40; i++) { try { if (await pe(() => !!document.getElementById('showBlogThemeList'))) break; } catch (e) {} await page.waitForTimeout(500); }
    await page.waitForTimeout(1500); };
  await open();
  if (/nid\.naver\.com/.test(await page.url())) { out.state = 'login'; out.handoff = true; await task.handOff(); return; }
  await page.evaluate(() => { window.__al = []; });
  await pe(() => { const T = window.parent; window.alert = (m) => { T.__al.push(String(m)); }; window.confirm = (m) => { T.__al.push('confirm: ' + m); return true; }; return 1; });
  out.before = await cur();
  out.want = await pe((q) => { const r = document.querySelector('input[name=theme][data-directoryseq="' + q + '"]'); const l = r && document.querySelector('label[for=' + r.id + ']'); return l ? l.textContent.trim() : ''; }, D.seq);
  if (!out.want) throw new Error('topic not found');
  if (out.before !== out.want) {
    await clickAt(byCss, '#showBlogThemeList', 'open topic list');
    const id = await pe((q) => document.querySelector('input[name=theme][data-directoryseq="' + q + '"]').id, D.seq);
    if (!(await clickAt(byCss, 'label[for=' + id + ']', 'pick topic'))) { await pe((i) => { document.getElementById(i).click(); return 1; }, id); }
    out.staged = await cur();
    const save = () => { const el = [...document.querySelectorAll('button,a,input[type=submit],input[type=button],input[type=image]')].filter((x) => x.offsetParent && !x.disabled && /^(확인|저장)$/.test((x.innerText || x.value || x.alt || '').trim())).pop();
      if (!el) return null; el.scrollIntoView({ block: 'center' }); const b = el.getBoundingClientRect(); return { x: b.left + b.width / 2, y: b.top + b.height / 2, tag: el.outerHTML.slice(0, 160) }; };
    out.save_btn = ((await pe(save)) || {}).tag || null;
    await clickAt(save, null, 'save blog info');
    await page.waitForTimeout(2500);
    out.layer = await pe(() => { const b = document.getElementById('confirmSubmitBtn'); return !!(b && b.offsetParent); }).catch(() => false);
    if (out.layer) { await clickAt(byCss, '#confirmSubmitBtn', 'confirm save'); await page.waitForTimeout(2500); }
    out.alerts = await page.evaluate(() => window.__al || []).catch(() => []);
    await open();
  }
  out.after = await cur();
  out.state = out.after === out.want ? 'done' : 'not saved';"""
        return self.run(self.script("naver blog topic", {"blog": blog_id, "seq": str(seq)}, body), timeout=180)

    def naver_draft(self, title, text, html, shot, write_url=None, blocks=None, publish=None):
        """네이버 블로그 글쓰기 화면을 열어 제목·본문(서식)·그림을 채운다. publish가 없으면 '저장'(임시저장)까지.
        publish={"cat": 카테고리 번호, "tags": [...], "blog": 아이디, "dry": bool}이면 발행 창을 열어 카테고리·전체공개·태그를 맞추고
        '발행'을 누른다(dry면 누르기 직전까지만 하고 화면 사진을 남긴다). 사용자가 그 글을 승인했을 때만 부른다.
        반환: {state: published|saved|filled|login|dry|publish_unknown, post_url, title_ok, body_len, imgs, shot, url}"""
        body = r"""
  await page.goto(D.write || 'https://blog.naver.com/GoBlogWrite.naver', { timeout: 40000 });
  try { await page.waitForLoadState('load', { timeout: 15000 }); } catch (e) {}
  if (/nid\.naver\.com/.test(await page.url())) {
    out.state = 'login'; out.handoff = true; await task.handOff(); return;
  }
  // 편집기가 mainFrame 안에 있으면 그 주소로 바로 연다(같은 네이버 블로그 주소)
  const inner = await page.evaluate(() => { const f = document.querySelector('#mainFrame'); return f ? f.src : ''; });
  if (inner) { await page.goto(inner, { timeout: 40000 }); }
  await page.waitForSelector('.se-documentTitle', { timeout: 30000 });
  await page.waitForTimeout(1500);
  // '작성 중인 글이 있어요' 창은 새로 쓰기(취소), 도움말 창은 닫기
  await page.evaluate(() => {
    const q = (s) => document.querySelector(s);
    const c = q('.se-popup-button-cancel'); if (c) c.click();
    const h = q('.se-help-panel-close-button'); if (h) h.click();
  });
  await page.waitForTimeout(600);
  await page.click('.se-documentTitle .se-text-paragraph', { label: 'title field' });
  await page.keyboard.insertText(D.title);
  await page.click('.se-component.se-text .se-text-paragraph', { label: 'body field' });
  out.imgs = 0; out.img_log = [];
  const nImg = () => page.evaluate(() => document.querySelectorAll('.se-component.se-image').length);
  // 글 맨 끝 문단을 눌러 커서를 문서 끝에 둔다(그림을 넣은 뒤에는 그림이 선택돼 있다)
  const toEnd = async () => {
    const r = await page.evaluate(() => { const ps = document.querySelectorAll('.se-main-container .se-component.se-text .se-text-paragraph'); const el = ps[ps.length - 1];
      if (!el) return null; el.scrollIntoView({ block: 'center' }); const b = el.getBoundingClientRect(); return { x: b.right - 6, y: b.top + b.height / 2 }; });
    if (r) { await page.mouse.click(r.x, r.y, { label: 'end of body' }); await page.keyboard.press('Control+End'); await page.waitForTimeout(200); } };
  const addImage = async (file) => {
    const n0 = await nImg();
    const btn = await page.evaluate(() => { const b = document.querySelector('button.se-image-toolbar-button') || document.querySelector('button[data-name="image"]');
      if (!b) return null; const r = b.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; });
    if (!btn) { out.img_log.push('no image button'); return false; }
    const chooser = page.waitForFileChooser({ timeout: 10000 });
    await page.mouse.click(btn.x, btn.y, { label: 'add photo' });
    const fc = await chooser; await fc.setFiles(file);
    for (let i = 0; i < 40; i++) { await page.waitForTimeout(500); if ((await nImg()) > n0) { await page.waitForTimeout(1200); return true; } }
    out.img_log.push('upload timeout'); return false; };
  // 가게 위치(v7.04): 편집기의 '장소'로 네이버 지도 장소를 붙인다. 이름으로 찾아 주소가 맞는 결과를 고른다. 못 붙이면 지도 링크 글이 대신 들어간다
  out.places = 0; out.places_want = 0; out.place_log = [];
  // 본문에 들어간 지도·장소 조각 수(편집기 바깥 틀 이름이 바뀌어도 세지게 조각 이름만 본다, v7.13)
  const nPlace = () => page.evaluate(() => [...document.querySelectorAll('[class*="se-component"]')].filter((c) => /(^|\s)se-component(\s|$)/.test(c.className || '') && /place|map/i.test(c.className || '')).length);
  const vis = (sel, re) => page.evaluate(([sel, src]) => { const rx = src ? new RegExp(src) : null;
    const el = [...document.querySelectorAll(sel)].find((x) => x.offsetParent && (!rx || rx.test(((x.innerText || '') + ' ' + (x.getAttribute('placeholder') || '') + ' ' + (x.getAttribute('aria-label') || '')).trim())));
    if (!el) return null; el.scrollIntoView({ block: 'center' }); const r = el.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; }, [sel, re || '']);
  const closePlace = async () => { const c = await vis('button', '^(취소|닫기)$') || await vis('[class*="popup"] button[class*="close"], [class*="layer"] button[class*="close"]'); if (c) await page.mouse.click(c.x, c.y, { label: 'close place popup' }); await page.waitForTimeout(400); };
  const addPlace = async (pl) => {
    const n0 = await nPlace();
    const btn = await vis('button[data-name="map"], button[data-name="place"], button.se-map-toolbar-button, button.se-place-toolbar-button') || await vis('button', '^장소');
    if (!btn) { out.place_log.push('no place button'); return false; }
    await page.mouse.click(btn.x, btn.y, { label: 'add place' });
    let inp = null;
    for (let i = 0; i < 20 && !inp; i++) { await page.waitForTimeout(300); inp = await vis('input', '장소|검색|업체|주소'); }
    if (!inp) { out.place_log.push(pl.name + ': no search box'); await closePlace(); return false; }
    // 주소가 맞는 줄만 고른다(v7.22, 2026-12-11: 대구 '장원식당' 글에 서울 중구의 같은 이름 가게가 붙음 — 이름 + '중구'만 맞아도 통과하던 탓).
    // 시·도(대구광역시 = 대구)와 구·군이 맞고, 도로명이나 번지까지 하나는 맞아야 붙인다. 못 찾으면 지도 링크 글로 대신한다.
    const REG = { '서울특별시': '서울', '부산광역시': '부산', '대구광역시': '대구', '인천광역시': '인천', '광주광역시': '광주', '대전광역시': '대전', '울산광역시': '울산',
      '세종특별자치시': '세종', '경기도': '경기', '강원도': '강원', '강원특별자치도': '강원', '충청북도': '충북', '충청남도': '충남', '전라북도': '전북', '전북특별자치도': '전북',
      '전라남도': '전남', '경상북도': '경북', '경상남도': '경남', '제주특별자치도': '제주' };
    const toks = (pl.addr || '').split(/\s+/).filter(Boolean);
    const want = {
      reg: toks.length ? [toks[0], REG[toks[0]] || toks[0].replace(/(특별자치시|특별자치도|특별시|광역시|도)$/, '')].filter((x) => x.length >= 2) : [],
      area: toks.slice(1).find((w) => /(구|군|시)$/.test(w)) || '',
      road: toks.filter((w) => /(로|길)$/.test(w) || /\d+(번)?길$/.test(w)),
      num: toks.filter((w) => /^\d+(-\d+)?$/.test(w)),
    };
    const pick = async () => page.evaluate(([name, want]) => {
      const norm = (s) => String(s || '').replace(/\s+/g, '');
      const items = [...document.querySelectorAll('li, [class*="item"]')].filter((x) => x.offsetParent && x.childElementCount && (x.innerText || '').length < 400
        && !x.closest('.se-main-container') && !x.closest('.se-documentTitle'));
      let best = null, bs = 0, near = '';
      for (const it of items) {
        const tx = it.innerText || ''; const nt = norm(tx);
        const nameOk = nt.includes(norm(name));
        const regOk = !want.reg.length || want.reg.some((r) => nt.includes(norm(r)));
        const areaOk = !want.area || nt.includes(norm(want.area));
        const roadOk = want.road.some((r) => nt.includes(norm(r))), numOk = want.num.some((r) => nt.includes(norm(r)));
        const ok = nameOk && regOk && areaOk && (roadOk || numOk || (!want.road.length && !want.num.length));
        if (nameOk && !near) near = tx.replace(/\s+/g, ' ').slice(0, 60);
        if (!ok) continue;
        const sc = 2 + (want.reg.length ? 1 : 0) + (want.area ? 1 : 0) + (roadOk ? 2 : 0) + (numOk ? 1 : 0);
        if (sc > bs || (sc === bs && best && tx.length < (best.innerText || '').length)) { best = it; bs = sc; }
      }
      if (!best) return { score: 0, n: items.length, near };
      // 결과 줄의 '추가' 버튼은 마우스를 올리거나 줄을 고르기 전에는 숨어 있다(크기 0, 2026-12-10 실제 편집기) → 그럴 땐 줄 자체를 누른다
      const add = [...best.querySelectorAll('button')].find((b) => /추가|선택/.test(b.innerText || ''));
      const ar = add && add.getBoundingClientRect();
      const tgt = ar && ar.width > 0 && ar.height > 0 ? add : best;
      tgt.scrollIntoView({ block: 'center' }); const r = tgt.getBoundingClientRect();
      return { score: bs, n: items.length, x: r.left + Math.min(r.width / 2, 80), y: r.top + r.height / 2, row: tgt === best, w: Math.round(r.width), text: (best.innerText || '').replace(/\s+/g, ' ').slice(0, 60) };
    }, [pl.name, want]);
    let hit = null;
    const qs = [[pl.name, want.reg[1] || '', want.area].filter(Boolean).join(' '), pl.name, [pl.name, ...want.road.slice(0, 1)].join(' ')];
    for (const q of [...new Set(qs)]) {
      await page.mouse.click(inp.x, inp.y, { label: 'place search box' });
      await page.keyboard.press('Control+A'); await page.keyboard.insertText(q); await page.keyboard.press('Enter');
      for (let i = 0; i < 12; i++) { await page.waitForTimeout(500); hit = await pick(); if (hit && hit.x) break; }
      if (hit && hit.x) break;
    }
    if (!hit || !hit.x) { out.place_log.push(pl.name + ': no matching result (' + JSON.stringify(hit || {}) + ')'); await closePlace(); return false; }
    await page.mouse.move(hit.x, hit.y);
    await page.waitForTimeout(300);
    await page.mouse.click(hit.x, hit.y, { label: 'pick place' });
    await page.waitForTimeout(700);
    if (hit.row) {                                  // 줄을 고르면 '추가' 버튼이 나타난다
      const add = await vis('button', '^(\\+\\s*)?(추가|선택)$');
      if (add) { await page.mouse.click(add.x, add.y, { label: 'add place' }); await page.waitForTimeout(600); }
    }
    const ok = await vis('button', '^(확인|등록|완료)$');
    if (ok) { await page.mouse.click(ok.x, ok.y, { label: 'confirm place' }); }
    for (let i = 0; i < 16; i++) { await page.waitForTimeout(400); if ((await nPlace()) > n0) { out.place_log.push(pl.name + ': ok (' + hit.text + ')'); return true; } }
    const seen = await page.evaluate(() => [...document.querySelectorAll('button, a[role="button"]')].filter((x) => x.offsetParent && !x.closest('.se-main-container'))
      .map((x) => ((x.innerText || x.getAttribute('aria-label') || '').trim() + '@' + (x.className || '').toString().slice(0, 30))).filter((t) => t.length > 1).slice(-14).join(' | ') + ' || comps=' + [...document.querySelectorAll('[class*="se-component"]')].filter((c) => /(^|\s)se-component(\s|$)/.test(c.className || '')).map((c) => (c.className || '').toString().replace(/se-component|se-l-default|se-section/g, '').trim().slice(0, 25)).slice(-6).join(','));
    out.place_log.push(pl.name + ': not inserted (row=' + !!hit.row + ' w=' + hit.w + '; ' + seen.slice(0, 600) + ')'); await closePlace(); return false; };
  if (D.blocks && D.blocks.length) {
    let first = true;
    for (const b of D.blocks) {
      if (b.place) {
        out.places_want += 1;
        let done = false;
        try { if (!first) await toEnd(); done = await addPlace(b.place); } catch (e) { out.place_log.push(String((e && e.message) || e).slice(0, 120)); }
        if (done) { out.places += 1; await toEnd(); first = false; continue; }
        await toEnd();                       // 못 붙였으면 지도 링크 글을 넣는다(아래로 이어짐)
      }
      if (b.img) {
        try { if (await addImage(b.img)) out.imgs += 1; } catch (e) { out.img_log.push(String((e && e.message) || e).slice(0, 120)); }
        await toEnd(); first = false; continue;
      }
      if (!first) await toEnd();
      await page.keyboard.paste({ text: b.text, html: b.html });
      await page.waitForTimeout(700); first = false;
    }
  } else {
    await page.keyboard.paste({ text: D.text, html: D.html });
  }
  await page.waitForTimeout(1500);
  const st = await page.evaluate(() => ({
    title: (document.querySelector('.se-documentTitle') || {}).innerText || '',
    body: [...document.querySelectorAll('.se-component.se-text')].map((x) => x.innerText).join('\n').length,
  }));
  out.title_ok = st.title.replace(/\s/g, '').includes(D.title.replace(/\s/g, '').slice(0, 10));
  out.body_len = st.body;
  try {   // 형광펜·글꼴이 편집기에 남았는지(v6.12 확인용)
    out.style = await page.evaluate(() => { const els = [...document.querySelectorAll('.se-component.se-text span')];
      const bg = els.filter((x) => { const c = getComputedStyle(x).backgroundColor; return c && c !== 'rgba(0, 0, 0, 0)' && c !== 'transparent' && c !== 'rgb(255, 255, 255)'; });
      const ff = {}; for (const x of els.slice(0, 400)) { const k = (String(x.className).match(/se-ff-[a-z0-9]+/) || [getComputedStyle(x).fontFamily.slice(0, 30)])[0]; ff[k] = (ff[k] || 0) + 1; }
      return { hl: bg.length, hl_sample: bg[0] ? bg[0].outerHTML.slice(0, 200) : '', fonts: ff }; });
  } catch (e) {}
  out.state = 'filled';
  const P = D.publish;
  if (P && out.title_ok && out.body_len > 200) {
    const pt = (q) => page.evaluate((sel) => { const el = [...document.querySelectorAll(sel)].find((x) => x.offsetParent); if (!el) return null; el.scrollIntoView({ block: 'center' });
      const b = el.getBoundingClientRect(); return { x: b.left + b.width / 2, y: b.top + b.height / 2 }; }, q);
    const tap = async (q, label) => { const r = await pt(q); if (!r) return false; await page.mouse.click(r.x, r.y, { label }); await page.waitForTimeout(700); return true; };
    out.plog = [];
    try {
      await page.evaluate(() => window.scrollTo(0, 0));
      if (!(await tap('button[class*="publish_btn"]', 'open publish settings'))) throw new Error('no publish button');
      for (let i = 0; i < 12 && !(await pt('button[data-testid="seOnePublishBtn"]')); i++) await page.waitForTimeout(400);
      // 카테고리: 글쓰기 주소로 이미 골라져 있다. 다르면 목록에서 고른다
      const curCat = () => page.evaluate(() => { const el = document.querySelector('[class*="option_category"] [data-testid^="categoryItemText_"]'); return el ? el.getAttribute('data-testid').split('_')[1] : ''; });
      if (P.cat && (await curCat()) !== String(P.cat)) {
        await tap('[class*="option_category"] button[class*="selectbox_button"]', 'open category list');
        const ok = await tap('[class*="option_category"] [role="menu"] [data-testid="categoryItemText_' + P.cat + '"], [class*="option_category"] li [data-testid="categoryItemText_' + P.cat + '"]', 'pick category');
        out.plog.push('category ' + (ok ? 'picked' : 'not in list'));
      }
      out.cat = await curCat();
      await page.evaluate(() => { const r = document.getElementById('open_public'); if (r && !r.checked) r.click(); });
      // 태그: 한 개씩 넣고 Enter
      if ((P.tags || []).length && (await tap('#tag-input', 'tag field'))) {
        for (const tg of P.tags.slice(0, 10)) { await page.keyboard.insertText(tg); await page.keyboard.press('Enter'); await page.waitForTimeout(250); }
        out.tags = await page.evaluate(() => (((document.querySelector('[class*="tag_area"]') || {}).innerText || '').match(/#/g) || []).length);
      }
      out.public = await page.evaluate(() => !!(document.getElementById('open_public') || {}).checked);
      if (P.dry) {
        out.state = 'dry';
      } else if (P.cat && out.cat !== String(P.cat)) {
        out.plog.push('category mismatch: stop before publish');
      } else {
        await page.evaluate(() => { window.__al = []; window.alert = (m) => { window.__al.push(String(m)); }; window.confirm = (m) => { window.__al.push('confirm: ' + m); return true; }; });
        if (!(await tap('button[data-testid="seOnePublishBtn"]', 'publish post'))) throw new Error('no confirm button');
        out.state = 'publish_unknown';
        for (let i = 0; i < 45; i++) {
          await page.waitForTimeout(1000);
          let u = ''; try { u = await page.url(); } catch (e) { continue; }
          const m = u.match(/logNo=(\d+)/) || u.match(/blog\.naver\.com\/[^/?#]+\/(\d{6,})/);
          if (m && !/postwrite|PostWriteForm|Redirect=Write/i.test(u)) { out.state = 'published'; out.log_no = m[1]; out.post_url = 'https://blog.naver.com/' + P.blog + '/' + m[1]; break; }
        }
        try { out.alerts = await page.evaluate(() => window.__al || []); } catch (e) {}
      }
    } catch (e) { out.plog.push(String((e && e.message) || e).slice(0, 160)); }
  }
  if (out.state === 'filled' && out.title_ok && out.body_len > 200) {
    const saved = await page.evaluate(() => {
      const b = [...document.querySelectorAll('button')].find((x) => /^저장/.test((x.innerText || '').trim()) && !/발행/.test(x.innerText));
      if (!b) return false; b.click(); return true;
    });
    if (saved) { await page.waitForTimeout(2500); out.state = 'saved'; }
  }
  try { out.shot = await page.screenshot({ path: D.shot }); } catch (e) {}
  out.url = await page.url();
  if (!['saved', 'published', 'dry'].includes(out.state)) out.keep = ['p1'];"""
        return self.run(self.script("naver blog draft", {"title": title, "text": text, "html": html, "shot": shot.replace("\\", "/"), "write": write_url, "publish": publish,
                                                          "blocks": [({"img": b["img"].replace("\\", "/")} if b.get("img") else b) for b in (blocks or [])]}, body), timeout=420)
