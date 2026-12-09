"use strict";
/* 화면 리모콘(우석World): 휴대폰에서 노트북 화면을 보고 누르기만 한다(글자 입력 없음). 화면만 여기 있고, 찍기·누르기는 서버(moa/remote.py)가 한다.
   켤 때마다 앱 비밀번호를 다시 넣고 10분 뒤 저절로 꺼진다. 클래스 접두사 rm-. */
(function () {
  const ICON = '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/><path d="M10 8l5 2.2-2.1.8-.8 2.1z"/>';
  addApp({
    id: "remote", name: "리모콘", desc: "노트북 화면 보고 누르기", home: "#remote", secs: ["remote"], icon: ICON,
    skin: { meta: "#14171C", vars: { "--deep": "#14171C", "--deep2": "#22272F", "--bg": "#14171C", "--hl": "#FFB224", "--solid": "#14171C",
      "--on-deep": "#E9ECF1", "--on-deep2": "#9AA3B2", "--on-deep-strong": "#FFFFFF", "--sub-bg": "rgba(255,255,255,.08)" } },
    tile: { bg: "linear-gradient(155deg,#3A4150 0%,#14171C 72%)", ink: "#FFFFFF", sub: "#C5CBD6", accent: "#FFB224" },
    live: (d) => (!d ? [] : !d.ok ? ["이 서버에서는 쓸 수 없어요"] : d.on ? ["지금 켜져 있어요", `${Math.ceil(d.left / 60)}분 뒤 꺼짐`] : ["꺼져 있어요", "켤 때 비밀번호 확인"]),
    art: () => `<svg viewBox="0 0 120 120" fill="none" aria-hidden="true"><rect x="14" y="22" width="92" height="60" rx="8" stroke="#fff" stroke-width="5"/>
      <path d="M44 100h32M60 82v18" stroke="#fff" stroke-width="5" stroke-linecap="round"/><path d="M50 40l26 11-11 4-4 11z" fill="currentColor"/></svg>`,
  });

  const R = { s: null, zoom: 1, kind: "tap", last: { x: 0.5, y: 0.5 }, url: "", busy: false, poll: 0, tick: 0, err: "", gen: 0, hold: 0, held: 0, at: null };
  const HOLD_MS = 550, HOLD_MOVE = 10;        // 꾹 누르기: 이 시간 동안 이만큼(픽셀) 안 움직이면 오른쪽 누르기
  const ZOOMS = [[1, "맞춤"], [2, "2배"], [3, "3배"]];
  const mmss = (n) => `${Math.floor(n / 60)}:${String(n % 60).padStart(2, "0")}`;
  const host = () => $("#rmApp");
  const alive = () => { const h = host(); return !!h && h.isConnected; };
  function stopTimers() { clearInterval(R.poll); clearInterval(R.tick); R.poll = R.tick = 0; }

  // 소리 듣기(v6.60): 노트북에서 나가는 소리를 조각으로 받아 이어 튼다. 누른 손길 안에서 소리 장치를 열어야 휴대폰이 틀어 준다
  function soundOff() {
    clearTimeout(R.sndT); R.sndT = 0; R.snd = false;
    if (R.ctx) { try { R.ctx.close(); } catch (e) { /* 이미 닫힘 */ } R.ctx = null; }
  }
  async function soundSet(on) {
    if (!on) { soundOff(); try { await api("POST", "/api/remote/audio", { on: false }); } catch (e) { /* 리모콘이 이미 꺼짐 */ } return; }
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return toast("이 브라우저에서는 소리를 틀 수 없어요", true);
    R.ctx = new AC();
    try { await R.ctx.resume(); await api("POST", "/api/remote/audio", { on: true }); }
    catch (e) { soundOff(); return toast(e.message || "소리를 켜지 못했어요", true); }
    R.snd = true; R.seq = 0; R.next = 0;
    note("소리 듣기를 켰어요. 노트북에서 소리가 날 때만 들려요(마이크 소리는 안 들려요).");
    const pull = async () => {
      if (!R.snd || !alive()) return soundOff();
      try {
        const res = await fetch(apiBase() + `/api/remote/audio?after=${R.seq}`, { headers: authHeaders(), cache: "no-store" });
        if (!res.ok) throw new Error("끊김");
        const buf = await res.arrayBuffer(), dv = new DataView(buf);
        R.seq = dv.getUint32(0, true);
        const rate = dv.getUint32(4, true) || 16000, n = (buf.byteLength - 8) >> 1;
        if (n > 0 && R.ctx) {
          const ab = R.ctx.createBuffer(1, n, rate), ch = ab.getChannelData(0);
          for (let i = 0; i < n; i++) ch[i] = dv.getInt16(8 + i * 2, true) / 32768;
          const src = R.ctx.createBufferSource(); src.buffer = ab; src.connect(R.ctx.destination);
          const now = R.ctx.currentTime;
          if (R.next < now + 0.05 || R.next > now + 1.5) R.next = now + 0.25;          // 처음이거나 밀렸으면 조금 뒤부터 다시 잇는다
          src.start(R.next); R.next += n / rate;
        }
        R.fail = 0;
      } catch (e) { R.fail = (R.fail || 0) + 1; if (R.fail >= 5) { soundOff(); const b = $("[data-a=sound]", host()); if (b) { b.setAttribute("aria-pressed", "false"); b.textContent = "소리 듣기"; } return note("소리가 끊겼어요. 다시 켜 주세요."); } }
      R.sndT = setTimeout(pull, 180);
    };
    pull();
  }
  function dropFrame() { if (R.url) { URL.revokeObjectURL(R.url); R.url = ""; } }

  const head = (chip) => `<header class="rm-head"><div><h1>화면 리모콘</h1><p>노트북 화면을 보고 누르기만 해요</p></div>${chip}</header>`;

  function drawOff(s) {
    stopTimers(); dropFrame(); soundOff();
    const h = host();
    if (!s.ok) { h.innerHTML = head(`<span class="rm-chip">쓸 수 없음</span>`) + `<section class="rm-card"><h2>이 서버에서는 쓸 수 없어요</h2><p>화면 리모콘은 윈도우 노트북에서 도는 우석World에서만 돼요.</p></section>`; return; }
    h.innerHTML = head(`<span class="rm-chip">꺼짐</span>`) + `<form class="rm-card" id="rmStart" autocomplete="off">
      <h2>${s.min}분 동안 켜기</h2>
      <p>켜면 노트북의 주 화면이 여기 보이고, 화면을 누르면 노트북에서 그 자리가 눌려요.</p>
      <label class="rm-field">앱 비밀번호<input id="rmPw" type="password" autocomplete="current-password" enterkeyhint="go" required value="${esc(pwGet())}"></label>
      <button type="button" class="rm-btn keep" data-a="keep" aria-pressed="${!!pwGet()}">${pwGet() ? "저장된 비밀번호 지우기" : "비밀번호 저장"}</button>
      <p class="rm-foot" id="rmFoot" aria-live="polite"></p>
      <button type="submit" class="rm-btn main">켜기</button>
      <ul class="rm-notes">
        <li>누르기·두 번 누르기·꾹 누르기(오른쪽 누르기)·스크롤만 돼요. 글자 입력은 없어요.</li>
        <li>비밀번호를 저장하면 이 기기에만 남아요. 이 기기를 남이 쓰면 리모콘도 켤 수 있으니, 그럴 땐 지우세요.</li>
        <li>켤 때마다 알림이 가요. 본인이 켠 게 아니면 비밀번호와 접속 토큰을 바꾸세요.</li>
        <li>노트북 화면이 잠겨 있거나 꺼져 있으면 보이지 않아요.</li>
      </ul></form>`;
  }

  function drawOn(s) {
    const h = host();
    h.innerHTML = head(`<span class="rm-chip on"><i></i><b id="rmLeft">${mmss(s.left)}</b></span>`) + `
      <div class="rm-bar" role="toolbar" aria-label="리모콘 조작">
        <div class="rm-seg" role="group" aria-label="크기">${ZOOMS.map(([z, t]) => `<button type="button" data-zoom="${z}" aria-pressed="${R.zoom === z}">${t}</button>`).join("")}</div>
        <div class="rm-seg" role="group" aria-label="누르는 방식"><button type="button" data-kind="tap" aria-pressed="${R.kind === "tap"}">한 번</button><button type="button" data-kind="double" aria-pressed="${R.kind === "double"}">두 번</button></div>
        <div class="rm-seg" role="group" aria-label="스크롤"><button type="button" data-scroll="-3" aria-label="위로 굴리기">▲</button><button type="button" data-scroll="3" aria-label="아래로 굴리기">▼</button></div>
        <button type="button" class="rm-btn snd" data-a="sound" aria-pressed="${!!R.snd}">${R.snd ? "소리 끄기" : "소리 듣기"}</button>
        <button type="button" class="rm-btn off" data-a="stop">끄기</button>
      </div>
      ${s.monitors > 1 ? `<p class="rm-strip">모니터가 ${s.monitors}대예요. 여기에는 주 화면만 보여서, 다른 화면에 뜬 창은 보이지 않아요.</p>` : ""}
      <div class="rm-screen" id="rmScreen"><img id="rmImg" alt="노트북 화면" draggable="false"><i class="rm-dot" id="rmDot" hidden></i><p class="rm-wait" id="rmWait">화면을 받는 중…</p></div>
      <p class="rm-foot" id="rmFoot">화면을 누르면 노트북에서 그 자리가 눌려요. 꾹 누르면 오른쪽 누르기(메뉴), 스크롤은 마지막으로 누른 자리에서 굴려요.</p>`;
    applyZoom();
    stopTimers();
    let left = s.left;
    R.tick = setInterval(() => {
      if (!alive()) return stopTimers();
      left -= 1;
      const el = $("#rmLeft"); if (el) el.textContent = mmss(Math.max(0, left));
      if (left <= 0) load();
    }, 1000);
    R.poll = setInterval(() => { if (!alive()) return stopTimers(); if (!document.hidden) frame(); }, 1300);
    frame();
  }

  function applyZoom() {
    const img = $("#rmImg"), box = $("#rmScreen");
    if (!img || !box) return;
    img.style.width = `${R.zoom * 100}%`;
    box.classList.toggle("zoomed", R.zoom > 1);
  }

  async function frame() {
    if (R.busy || !alive() || !$("#rmImg")) return;
    R.busy = true;
    const gen = R.gen, box = $("#rmScreen");
    const w = Math.min(1920, Math.max(480, Math.round((box ? box.clientWidth : 400) * R.zoom * Math.min(2, window.devicePixelRatio || 1))));
    try {
      const res = await fetch(apiBase() + `/api/remote/frame?w=${w}`, { headers: authHeaders(), cache: "no-store" });
      if (!res.ok) { const d = await res.json().catch(() => ({})); throw Object.assign(new Error(d.error || "화면을 받지 못했어요"), { status: res.status }); }
      const blob = await res.blob();
      if (gen !== R.gen || !alive()) return;
      const img = $("#rmImg"); if (!img) return;
      const old = R.url; R.url = URL.createObjectURL(blob); img.src = R.url;
      if (old) URL.revokeObjectURL(old);
      const wt = $("#rmWait"); if (wt) wt.hidden = true;
      note("");
    } catch (e) {
      if (!alive()) return;
      if (e.status === 401) return load();
      note(e.message || "화면을 받지 못했어요");
      if (/꺼져 있어요/.test(e.message || "")) load();
    } finally { R.busy = false; }
  }
  function note(msg) {
    const f = $("#rmFoot"); if (!f || R.err === msg) return;
    R.err = msg; f.classList.toggle("bad", !!msg);
    f.textContent = msg || "화면을 누르면 노트북에서 그 자리가 눌려요. 꾹 누르면 오른쪽 누르기(메뉴), 스크롤은 마지막으로 누른 자리에서 굴려요.";
  }

  function mark(x, y, alt) {
    const d = $("#rmDot"), img = $("#rmImg"); if (!d || !img) return;
    d.classList.toggle("alt", !!alt);
    d.style.left = `${img.offsetLeft + x * img.clientWidth}px`; d.style.top = `${img.offsetTop + y * img.clientHeight}px`;
    d.hidden = false; d.classList.remove("go"); void d.offsetWidth; d.classList.add("go");
  }

  const spot = (img, e) => { const r = img.getBoundingClientRect(); return { x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) }; };
  async function press(p, kind) {
    R.last = p; mark(p.x, p.y, kind === "right");
    await api("POST", "/api/remote/tap", { x: p.x, y: p.y, kind });
    setTimeout(frame, 350); setTimeout(frame, 1100);
  }
  // 꾹 누르기 → 오른쪽 누르기(메뉴). 손가락이 움직이거나(화면 밀기) 일찍 떼면 그만둔다. 뗄 때 따라오는 '한 번 누르기'는 건너뛴다.
  const holdOff = () => { clearTimeout(R.hold); R.hold = 0; R.at = null; };
  function onDown(e) {
    const img = e.target.closest("#rmImg");
    holdOff();
    if (!img || !img.clientWidth || (e.pointerType === "mouse" && e.button !== 0)) return;
    const p = spot(img, e);
    R.at = { x: e.clientX, y: e.clientY };
    R.hold = setTimeout(() => {
      holdOff(); R.held = Date.now();
      if (navigator.vibrate) navigator.vibrate(12);
      press(p, "right").catch((err) => { if (!(err instanceof Locked)) toast(err.message, true); });
    }, HOLD_MS);
  }
  function onMove(e) { if (R.at && Math.hypot(e.clientX - R.at.x, e.clientY - R.at.y) > HOLD_MOVE) holdOff(); }
  function onMenu(e) {            // PC에서 마우스 오른쪽 단추, 휴대폰의 길게 누르기 메뉴
    const img = e.target.closest("#rmImg"); if (!img) return;
    e.preventDefault();
    if (Date.now() - R.held < 1200) return;            // 꾹 누르기가 이미 보냈다
    holdOff(); R.held = Date.now();
    press(spot(img, e), "right").catch((err) => { if (!(err instanceof Locked)) toast(err.message, true); });
  }

  async function onClick(e) {
    const img = e.target.closest("#rmImg");
    if (img && img.clientWidth) {
      if (Date.now() - R.held < 700) return;          // 꾹 누른 손을 뗄 때 생기는 누르기
      return press(spot(img, e), R.kind);
    }
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.a === "keep") return keepToggle();
    if (b.dataset.zoom) { R.zoom = Number(b.dataset.zoom); $$("[data-zoom]", host()).forEach((x) => x.setAttribute("aria-pressed", String(Number(x.dataset.zoom) === R.zoom))); applyZoom(); R.gen += 1; frame(); }
    else if (b.dataset.kind) { R.kind = b.dataset.kind; $$("[data-kind]", host()).forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.kind === R.kind))); }
    else if (b.dataset.scroll) { await api("POST", "/api/remote/scroll", { x: R.last.x, y: R.last.y, dy: Number(b.dataset.scroll) }); setTimeout(frame, 350); }
    else if (b.dataset.a === "sound") { b.disabled = true; try { await soundSet(!R.snd); } finally { b.disabled = false; b.setAttribute("aria-pressed", String(!!R.snd)); b.textContent = R.snd ? "소리 끄기" : "소리 듣기"; } }
    else if (b.dataset.a === "stop") { b.disabled = true; soundOff(); R.s = await api("POST", "/api/remote/stop", {}); drawOff(R.s); }
  }

  // 비밀번호 저장: 이 기기 브라우저에만 둔다(서버·저장소로 가지 않는다). 틀리면 저절로 지운다.
  const PW_KEY = "moa_rm_pw";
  function pwGet() { try { return localStorage.getItem(PW_KEY) || ""; } catch (e) { return ""; } }
  function pwSet(v) { try { v ? localStorage.setItem(PW_KEY, v) : localStorage.removeItem(PW_KEY); return true; } catch (e) { return false; } }
  function keepDraw() { const b = $("[data-a=keep]", host()); if (!b) return; b.setAttribute("aria-pressed", String(!!pwGet())); b.textContent = pwGet() ? "저장된 비밀번호 지우기" : "비밀번호 저장"; }
  function say(msg) { R.err = null; note(msg); const f = $("#rmFoot", host()); if (f) f.classList.remove("bad"); }
  function keepToggle() {
    R.err = null;
    const pw = $("#rmPw", host());
    if (pwGet()) { pwSet(""); if (pw) pw.value = ""; keepDraw(); return say("저장된 비밀번호를 지웠어요."); }
    if (!pw || !pw.value) { if (pw) pw.focus(); return note("비밀번호를 먼저 넣어 주세요."); }
    if (!pwSet(pw.value)) return note("이 브라우저에서는 저장할 수 없어요.");
    keepDraw(); say("이 기기에 저장했어요. 다음부터는 켜기만 누르면 돼요.");
  }

  async function onSubmit(e) {
    if (e.target.id !== "rmStart") return;
    e.preventDefault();
    const pw = $("#rmPw"), btn = $("button[type=submit]", e.target);
    btn.disabled = true;
    try { R.s = await api("POST", "/api/remote/start", { password: pw.value }); R.zoom = 1; R.kind = "tap"; R.last = { x: 0.5, y: 0.5 }; drawOn(R.s); }
    catch (err) { if (pwGet() && pw.value === pwGet()) { pwSet(""); keepDraw(); } pw.value = ""; pw.focus(); throw err; }
    finally { if (btn.isConnected) btn.disabled = false; }
  }

  async function load() {
    if (!alive()) return;
    R.gen += 1;
    try { R.s = await GET("/api/remote"); }
    catch (err) {
      stopTimers();
      if (err.code === "old_server") return oldServerBox(host(), load);
      if (!(err instanceof Locked)) host().innerHTML = head(`<span class="rm-chip">연결 안 됨</span>`) + `<section class="rm-card"><h2>노트북에 닿지 않아요</h2><p>${esc(err.message)}</p><button type="button" class="rm-btn" data-a="retry">다시 확인</button></section>`;
      return;
    }
    if (R.s.on) drawOn(R.s); else drawOff(R.s);
  }

  pages.remote = {
    async mount() {
      setTop("화면 리모콘", {});
      stopTimers(); dropFrame(); holdOff(); R.err = "";
      view.innerHTML = `<div class="rm-app" id="rmApp"><p class="rm-wait">확인하는 중…</p></div>`;
      const safe = (fn) => (e) => { Promise.resolve(fn(e)).catch((err) => { if (!(err instanceof Locked)) toast(err.message, true); if (/꺼져 있어요/.test(err.message || "")) load(); }); };
      host().addEventListener("click", safe(async (e) => { if (e.target.closest("[data-a=retry]")) return load(); return onClick(e); }));
      host().addEventListener("submit", safe(onSubmit));
      host().addEventListener("pointerdown", onDown);
      host().addEventListener("pointermove", onMove);
      ["pointerup", "pointercancel", "pointerleave"].forEach((t) => host().addEventListener(t, holdOff));
      host().addEventListener("contextmenu", onMenu);
      await load();
    },
  };
})();
