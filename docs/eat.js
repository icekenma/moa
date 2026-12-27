"use strict";
/* 먹을 곳(우석World, v8.0): 지금 자리 둘레의 음식점을 '실제로 내는 돈'으로 견준다. 셈은 서버(moa/eat.py)가 한다.
   위치는 이 기기에만 둔다(localStorage의 마지막 자리). 지도 그림은 노트북이 OpenStreetMap에서 받아 준다. */
(function () {
  const IC = {
    map: '<path d="M12 21s7-6.1 7-11.5A7 7 0 0 0 5 9.500C5 14.900 12 21 12 21z"/><path d="M9.700 7v2.600a1.500 1.500 0 0 0 1.500 1.500M11.200 7v6.500M14 7v6.500"/>',
    deal: '<path d="M4 4h8l8.500 8.500-8 8L4 12z"/><circle cx="8.500" cy="8.500" r="1.300"/>',
    pay: '<rect x="3" y="6" width="18" height="13" rx="2"/><path d="M3 10.500h18M7 15h4"/>',
    data: '<ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v12c0 1.700 3.100 3 7 3s7-1.300 7-3V6M5 12c0 1.700 3.100 3 7 3s7-1.300 7-3"/>',
    here: '<circle cx="12" cy="12" r="3.500"/><path d="M12 2v4M12 18v4M2 12h4M18 12h4"/>',
  };
  const svg = (p, s = 20) => `<svg width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${p}</svg>`;

  addApp({
    id: "eat", name: "먹을 곳", desc: "할인까지 셈한 내 주변 식당", home: "#eat", secs: ["eat"], icon: IC.map,
    tabs: [["eat/map", "추천", IC.map], ["eat/deals", "할인", IC.deal], ["eat/pays", "내 혜택", IC.pay], ["eat/data", "자료", IC.data]],
    skin: { meta: "#F0F2EC", vars: { "--deep": "#14342A", "--deep2": "#1E4739", "--bg": "#F0F2EC", "--hl": "#FFD60A", "--solid": "#14342A",
      "--on-deep": "#F0F2EC", "--on-deep2": "#A9C2B6", "--on-deep-strong": "#FFFFFF", "--sub-bg": "rgba(255,255,255,.09)" } },
    tile: { bg: "#FFD60A", ink: "#14342A", sub: "#4A4A12", accent: "#D7261E" },
    live: (d) => (!d ? [] : [d.saved ? `이번 달 ${won(d.saved)}원 아낌` : d.deals ? `지금 쓸 할인 ${d.deals}개` : "지금 자리에서 찾아보기", d.cands ? `확인할 할인 소식 ${d.cands}건` : ""]),
    art: () => `<svg viewBox="0 0 120 120" fill="none" aria-hidden="true"><path d="M20 26h44l38 38-40 40-42-42z" fill="#D7261E"/><circle cx="38" cy="44" r="6" fill="#FFD60A"/><path d="M56 82l22-22M57 63h.1M77 79h.1" stroke="#fff" stroke-width="7" stroke-linecap="round"/></svg>`,
  });

  const E = { v: null, d: null, sub: "map", cat: "", way: "in", min: 10, sort: "best", at: null, me: null, c: null, z: 16, busy: false, err: "", sel: "", more: 20, moved: false };
  const MIN_R = { 5: 260, 10: 515, 20: 1030, 30: 1545 };
  const DOW = "월화수목금토일";
  const KIND = { card: "카드", member: "멤버십", region: "지역화폐" };
  const SRC = { good: "착한가격업소", mine: "내가 적은 값", deal: "행사 가격", guess: "주변 같은 종류의 가운데 값" };
  const host = () => $("#etApp");
  const w = (n) => `${won(n)}원`;
  const md = (s) => (s ? `${Number(s.slice(5, 7))}월 ${Number(s.slice(8, 10))}일` : "");
  const known = (p) => p.psrc && p.psrc !== "guess";
  const naver = (p) => `https://map.naver.com/p/search/${encodeURIComponent(`${p.name} ${(p.addr || (E.d && E.d.region) || "").split(" ").slice(1, 2).join("")}`.trim())}`;

  /* ---------- 지도(직접 만든 작은 지도: 바깥 스크립트를 쓰지 않는다) ---------- */
  const T = 256, tiles = new Map();
  const px = (lat, lon, z) => { const n = T * 2 ** z, s = Math.sin(lat * Math.PI / 180); return [(lon + 180) / 360 * n, (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * n]; };
  const ll = (x, y, z) => { const n = T * 2 ** z; return [Math.atan(Math.sinh(Math.PI * (1 - 2 * y / n))) * 180 / Math.PI, x / n * 360 - 180]; };
  let queue = [], live = 0;
  function tileUrl(k) {
    if (tiles.has(k)) { const v = tiles.get(k); tiles.delete(k); tiles.set(k, v); return v; }
    const p = new Promise((ok, no) => { queue.push([k, ok, no]); pump(); });
    tiles.set(k, p); p.catch(() => tiles.delete(k));
    if (tiles.size > 220) { const [old, v] = tiles.entries().next().value; tiles.delete(old); v.then((u) => URL.revokeObjectURL(u)).catch(() => {}); }
    return p;
  }
  function pump() {
    while (live < 6 && queue.length) {
      const [k, ok, no] = queue.pop(); live += 1;        // 가장 최근에 필요한 조각부터
      fetch(apiBase() + `/api/eat/tile/${k}`, { headers: authHeaders() }).then((r) => { if (!r.ok) throw new Error("tile"); return r.blob(); })
        .then((b) => ok(URL.createObjectURL(b))).catch(no).finally(() => { live -= 1; pump(); });
    }
  }
  function drawMap() {
    const el = $("#etMap"); if (!el || !E.c) return;
    const W = el.clientWidth, H = el.clientHeight, z = E.z, [cx, cy] = px(E.c[0], E.c[1], z), x0 = cx - W / 2, y0 = cy - H / 2;
    const lay = $("#etTiles"), want = new Set();
    for (let tx = Math.floor(x0 / T); tx <= Math.floor((x0 + W) / T); tx += 1) for (let ty = Math.floor(y0 / T); ty <= Math.floor((y0 + H) / T); ty += 1) {
      const k = `${z}/${tx}/${ty}`; want.add(k);
      let im = lay.querySelector(`[data-k="${k}"]`);
      if (!im) {
        im = document.createElement("img"); im.alt = ""; im.draggable = false; im.dataset.k = k; lay.appendChild(im);
        tileUrl(k).then((u) => { im.src = u; im.classList.add("in"); }).catch(() => { im.remove(); });
      }
      im.style.transform = `translate(${Math.round(tx * T - x0)}px,${Math.round(ty * T - y0)}px)`;
    }
    $$("img", lay).forEach((im) => { if (!want.has(im.dataset.k)) im.remove(); });
    queue = queue.filter(([k, , no]) => { if (want.has(k)) return true; no(new Error("skip")); return false; });
    pins(x0, y0, W, H, z);
  }
  function label(p) {
    if (p.open === "closed") return "";
    if (p.net != null) return `${p.psrc === "guess" ? "약 " : ""}${won(p.net)}`;
    return p.pct ? `${p.pct}% 할인` : p.won ? `${won(p.won)}원 할인` : "";
  }
  function pins(x0, y0, W, H, z) {
    const el = $("#etPins"), L = E.d ? shown() : [], box = [], out = [], best = top3(L).map((p) => p.pid);
    const order = L.filter((p) => p.pid === E.sel).concat(L.filter((p) => p.pid !== E.sel && best.includes(p.pid)), L.filter((p) => p.pid !== E.sel && !best.includes(p.pid)));
    order.forEach((p) => {
      const [X, Y] = px(p.lat, p.lon, z), x = X - x0, y = Y - y0;
      if (x < -20 || y < -10 || x > W + 20 || y > H + 40) return;
      const t = label(p), wd = t.length * 8 + 20, b = [x - wd / 2, y - 34, x + wd / 2, y];
      const free = t && !box.some((q) => b[0] < q[2] + 3 && b[2] > q[0] - 3 && b[1] < q[3] + 3 && b[3] > q[1] - 3);
      const cls = p.pid === E.sel ? " sel" : "", k = best.indexOf(p.pid);
      if (free) { box.push(b); out.push(`<button type="button" class="et-pin${cls}${k === 0 ? " one" : ""}${p.psrc === "guess" ? " guess" : ""}" data-pid="${esc(p.pid)}" style="left:${x}px;top:${y}px" aria-label="${esc(p.name)} ${esc(t)}">${esc(t)}</button>`); }
      else out.push(`<button type="button" class="et-dot${cls}${p.open === "closed" ? " off" : ""}" data-pid="${esc(p.pid)}" style="left:${x}px;top:${y}px" aria-label="${esc(p.name)}"></button>`);
    });
    if (E.me) { const [X, Y] = px(E.me[0], E.me[1], z); out.push(`<i class="et-me" style="left:${X - x0}px;top:${Y - y0}px"></i>`); }
    if (E.at) { const [X, Y] = px(E.at[0], E.at[1], z), r = MIN_R[E.min] / (156543.034 * Math.cos(E.at[0] * Math.PI / 180) / 2 ** z); out.unshift(`<i class="et-ring" style="left:${X - x0}px;top:${Y - y0}px;width:${2 * r}px;height:${2 * r}px"></i>`); }
    el.innerHTML = out.reverse().join("");
  }
  function mapEvents(el) {
    const P = new Map(); let gap = 0, pan = false, raf = 0;
    const paint = () => { if (!raf) raf = requestAnimationFrame(() => { raf = 0; drawMap(); }); };
    const spread = () => { const [a, b] = [...P.values()]; return Math.hypot(a.x - b.x, a.y - b.y); };
    el.addEventListener("pointerdown", (e) => { if (e.target.closest(".et-ctl")) return; P.set(e.pointerId, { x: e.clientX, y: e.clientY, sx: e.clientX, sy: e.clientY }); if (P.size === 2) { gap = spread(); pan = true; } });
    el.addEventListener("pointermove", (e) => {
      const p = P.get(e.pointerId); if (!p) return;
      const dx = e.clientX - p.x, dy = e.clientY - p.y; p.x = e.clientX; p.y = e.clientY;
      if (P.size === 2) { const g = spread(); if (g > gap * 1.45) { gap = g; zoom(1); } else if (g < gap / 1.45) { gap = g; zoom(-1); } return; }
      if (!pan && Math.hypot(p.x - p.sx, p.y - p.sy) < 7) return;
      if (!pan) { pan = true; try { el.setPointerCapture(e.pointerId); } catch (err) { /* 이미 뗌 */ } }
      const [X, Y] = px(E.c[0], E.c[1], E.z); E.c = ll(X - dx, Y - dy, E.z); paint();
      if (!E.moved) { E.moved = true; again(); }
    });
    const up = (e) => { P.delete(e.pointerId); if (!P.size) setTimeout(() => { pan = false; }, 0); };
    el.addEventListener("pointerup", up); el.addEventListener("pointercancel", up);
    el.addEventListener("click", (e) => { if (pan) { e.stopPropagation(); e.preventDefault(); } }, true);
    el.addEventListener("wheel", (e) => { e.preventDefault(); if (Date.now() - (el._w || 0) > 180) { el._w = Date.now(); zoom(e.deltaY < 0 ? 1 : -1); } }, { passive: false });
    if ("ResizeObserver" in window) new ResizeObserver(paint).observe(el);
  }
  function zoom(d) { const z = Math.min(18, Math.max(12, E.z + d)); if (z !== E.z) { E.z = z; drawMap(); } }
  function again() { const b = $("#etAgain"); if (b) b.hidden = !E.moved; }

  /* ---------- 자료 받기 ---------- */
  function locate() {
    return new Promise((ok, no) => {
      if (!navigator.geolocation) return no(new Error("이 브라우저는 위치를 알려 주지 않아요. 지도를 움직여 '이 자리에서 찾기'를 눌러 주세요"));
      navigator.geolocation.getCurrentPosition((g) => ok([g.coords.latitude, g.coords.longitude]),
        (e) => no(new Error(e.code === 1 ? "위치 사용이 꺼져 있어요. 휴대폰 설정에서 켜거나, 지도를 움직여 '이 자리에서 찾기'를 눌러 주세요" : "위치를 찾지 못했어요. 지도를 움직여 '이 자리에서 찾기'를 눌러 주세요")),
        { enableHighAccuracy: true, timeout: 12000, maximumAge: 60000 });
    });
  }
  async function find(at) {
    if (at) { E.at = at; E.c = at; E.moved = false; store.set("eatAt", at.map((x) => x.toFixed(4)).join(",")); }
    if (!E.at) return;
    const no = (E.no = (E.no || 0) + 1);
    E.busy = true; E.err = ""; again(); drawMap(); list();
    try { const d = await api("POST", "/api/eat/near", { lat: E.at[0], lon: E.at[1], r: MIN_R[E.min], way: E.way }); if (no !== E.no) return; E.d = d; }
    catch (e) { if (e instanceof Locked || e instanceof NeedConnect || e.code === "old_server") throw e; if (no === E.no) E.err = e.message; }
    finally { if (no === E.no) E.busy = false; }
    if (E.sub !== "map" || !host()) return;
    if (E.cat && E.d && !E.d.cats.includes(E.cat)) E.cat = "";
    drawMap(); bar(); list();
  }
  async function goMe() {
    const b = $("#etMe"); if (b) b.disabled = true;
    try { E.me = await locate(); await find(E.me); }
    catch (e) { if (e instanceof Locked || e instanceof NeedConnect || e.code === "old_server") throw e; if (!E.d) { E.err = e.message; list(); } else toast(e.message, true); }
    finally { if (b && b.isConnected) b.disabled = false; }
  }

  /* ---------- 추천 화면 ---------- */
  const shown = () => (E.d ? E.d.places.filter((p) => (E.cat ? p.cat === E.cat : !E.d.side.includes(p.cat))) : []);
  const top3 = (L) => L.filter((p) => known(p) && p.open !== "closed").slice(0, 3);
  function sorted(L) {
    const end = (p) => (p.open === "closed" ? 1 : 0);
    if (E.sort === "near") return [...L].sort((a, b) => end(a) - end(b) || a.m - b.m);
    if (E.sort === "off") { const v = (p) => (p.price && p.net != null ? (p.price - p.net) / p.price : (p.pct || 0) / 100); return [...L].sort((a, b) => end(a) - end(b) || v(b) - v(a) || b.won - a.won || a.m - b.m); }
    return L;
  }
  const state = (p) => (p.open === "open" ? `<span class="et-open">영업 중</span>` : p.open === "closed" ? `<span class="et-shut">지금 닫음</span>` : "");
  function receipt(p) {
    return `<dl class="et-bill"><div><dt>${esc(p.menu || p.cat)}${p.psrc === "guess" ? " (어림)" : ""}</dt><dd>${w(p.price)}</dd></div>
      ${p.lines.filter((x) => !x.back).map((x) => `<div class="cut"><dt>${esc(x.name)}${x.need ? `<small>${esc(x.need)} 필요</small>` : ""}</dt><dd>−${w(-x.won)}</dd></div>`).join("")}
      ${p.back ? `<div class="sum"><dt>계산대에서 내는 돈</dt><dd>${w(p.paid)}</dd></div>${p.lines.filter((x) => x.back).map((x) => `<div class="cut"><dt>${esc(x.name)}</dt><dd>−${w(-x.won)}</dd></div>`).join("")}` : ""}
      <div class="tot"><dt>실제로 쓰는 돈</dt><dd>${w(p.net)}</dd></div></dl>`;
  }
  function row(p) {
    const cut = p.price && p.net != null && p.net < p.price, live = p.deals.filter((d) => !d.off);
    return `<li><button type="button" class="et-row${p.open === "closed" ? " off" : ""}" data-pid="${esc(p.pid)}"><span class="et-rn"><b>${esc(p.name)}</b>
      <small>${[esc(p.kind || p.cat), `걸어서 ${p.walk}분`].join(", ")} ${state(p)}</small>${live.length ? `<em>${esc(live[0].title)}</em>` : ""}</span>
      <span class="et-rp">${p.net != null ? `${cut ? `<s>${won(p.price)}</s>` : ""}<b class="${p.psrc === "guess" ? "guess" : cut ? "cut" : ""}">${p.psrc === "guess" ? "약 " : ""}${w(p.net)}</b>` : p.pct ? `<b class="cut">${p.pct}% 할인</b>` : p.won ? `<b class="cut">${w(p.won)} 할인</b>` : `<small>가격 모름</small>`}</span></button></li>`;
  }
  function bar() {
    const b = $("#etBar"); if (!b) return;
    const seg = (k, cur, L) => `<div class="et-seg" role="group">${L.map(([v, t]) => `<button type="button" data-${k}="${v}" aria-pressed="${String(v) === String(cur)}">${t}</button>`).join("")}</div>`;
    b.innerHTML = `<div class="et-opts">${seg("min", E.min, [[5, "5분"], [10, "10분"], [20, "20분"], [30, "30분"]])}${seg("way", E.way, [["in", "매장"], ["out", "포장"]])}</div>
      <div class="et-cats" role="group" aria-label="음식 종류">${[["", "전체"]].concat((E.d ? E.d.cats : []).map((c) => [c, c])).map(([v, t]) => `<button type="button" data-cat="${esc(v)}" aria-pressed="${v === E.cat}">${esc(t)}</button>`).join("")}</div>`;
  }
  function list() {
    const el = $("#etList"); if (!el) return;
    if (E.busy && !E.d) { el.innerHTML = `<p class="et-say">이 둘레의 음식점을 모으고 있어요. 처음 가는 곳은 20초쯤 걸려요.</p>`; return; }
    if (E.err) { el.innerHTML = `<section class="et-card"><h2>아직 찾지 못했어요</h2><p>${esc(E.err)}</p><button type="button" class="et-btn" data-a="me">내 위치로 다시 찾기</button></section>`; return; }
    if (!E.d) { el.innerHTML = `<p class="et-say">위치를 확인하고 있어요.</p>`; return; }
    const d = E.d, L = shown(), T3 = top3(L), S = sorted(L);
    const head = `<div class="et-h"><h2>${E.busy ? "다시 찾는 중" : `${esc(d.at)}, 지금 가장 아끼는 곳`}</h2><small>${esc(d.region || "")}</small></div>`;
    const first = T3[0];
    const none = `<section class="et-card"><h2>가격을 아는 가게가 아직 없어요</h2><p>지금은 할인과 거리만으로 순서를 매겼어요. 착한가격업소 자료를 넣거나, 가게를 눌러 메뉴 가격을 적으면 실제로 쓰는 돈으로 견줘 드려요.</p>
        ${d.good_n ? "" : `<a class="et-btn" href="#eat/data">착한가격업소 자료 넣기</a>`}</section>`;
    el.innerHTML = `${d.say.map((x) => `<p class="et-warn">${esc(x)}</p>`).join("")}${L.length ? head : ""}
      ${!L.length ? `<section class="et-card"><h2>이 둘레에는 가게가 없어요</h2><p>걷는 시간을 늘리거나 지도를 옮겨 다시 찾아 보세요.</p></section>` : first ? `
      <section class="et-best"><button type="button" class="et-bh" data-pid="${esc(first.pid)}"><span><b>${esc(first.name)}</b><small>${esc(first.kind || first.cat)}, 걸어서 ${first.walk}분 ${state(first)}</small></span><strong>${won(first.net)}<i>원</i></strong></button>
        ${receipt(first)}<p class="et-why">걷는 1분을 ${d.wval}원으로 쳐서 거리까지 견줬어요. 가격 출처는 ${esc(SRC[first.psrc])}예요.${first.pay ? ` ${esc(first.pay_name)} 가맹점인지는 결제 전에 확인하세요.` : ""}</p>
        <div class="et-acts"><a class="et-btn" href="${esc(naver(first))}" target="_blank" rel="noopener">네이버 지도</a><button type="button" class="et-btn dark" data-ate="${esc(first.pid)}">여기서 먹었어요</button></div></section>` : none}
      ${L.length ? `<div class="et-h"><h2>둘레 음식점 ${L.length}곳</h2><select id="etSort" aria-label="정렬"><option value="best">아끼는 순</option><option value="off">할인 큰 순</option><option value="near">가까운 순</option></select></div>
      <ul class="et-rows">${S.slice(0, E.more).map(row).join("")}</ul>${S.length > E.more ? `<button type="button" class="et-btn wide" data-a="more">더 보기</button>` : ""}
      <p class="et-foot">가격을 아는 곳 ${d.known}곳이에요. '약'이 붙은 값은 주변 같은 종류 메뉴의 가운데 값이에요. 가게와 지도 자료: © OpenStreetMap 기여자${d.has_key ? ", 소상공인시장진흥공단" : ""}.${d.hidden ? ` <button type="button" class="et-link" data-a="unhide">숨긴 가게 ${d.hidden}곳 다시 보기</button>` : ""}</p>` : ""}`;
    const s = $("#etSort"); if (s) s.value = E.sort;
  }

  /* ---------- 가게 시트 ---------- */
  function placeSheet(pid) {
    const p = E.d && E.d.places.find((x) => x.pid === pid); if (!p) return;
    E.sel = pid; E.c = [p.lat, p.lon]; drawMap();
    const h = (p.hours.match(/^(\d\d:\d\d)-(\d\d:\d\d)/) || []);
    openSheet(p.name, `<div class="et-sh"><p class="et-sub">${esc(p.kind || p.cat)}, 걸어서 ${p.walk}분 ${state(p)}${p.good ? ` <span class="et-tag">착한가격업소</span>` : ""}</p>
      ${p.addr ? `<p class="et-sub">${esc(p.addr)}</p>` : ""}
      ${p.net != null ? receipt(p) + `<p class="et-why">가격 출처는 ${esc(SRC[p.psrc])}예요.</p>` : `<p class="et-why">메뉴 가격을 적으면 할인까지 셈해 드려요.</p>`}
      <div class="et-acts"><a class="et-btn" href="${esc(naver(p))}" target="_blank" rel="noopener">네이버 지도</a>${p.phone ? `<a class="et-btn" href="tel:${esc(p.phone.replace(/[^\d+]/g, ""))}">전화</a>` : ""}<button type="button" class="et-btn dark" data-ate="${esc(pid)}">여기서 먹었어요</button></div>
      <h3>할인</h3>${p.deals.length ? `<ul class="et-mini">${p.deals.map((d) => `<li><span>${esc(d.title)}${d.need ? `<small>${esc(d.need)} 필요</small>` : ""}</span><small>${esc(d.off || (d.way !== "any" && d.way !== E.way ? (d.way === "out" ? "포장만" : "매장만") : d.d1 ? `${md(d.d1)}까지` : "지금 가능"))}</small></li>`).join("")}</ul>` : `<p class="et-sub">아는 할인이 없어요.</p>`}
      <button type="button" class="et-btn wide" data-a="deal">이 가게 할인 적기</button>
      <h3>메뉴 가격</h3>${p.menus.length ? `<ul class="et-mini">${p.menus.map((m) => `<li><span>${esc(m.menu)}<small>${esc(SRC[m.src])}${m.day ? `, ${md(m.day)}` : ""}</small></span><b>${w(m.price)}</b>${m.src === "mine" ? `<button type="button" class="et-x" data-delmenu="${esc(m.menu)}" aria-label="${esc(m.menu)} 지우기">×</button>` : ""}</li>`).join("")}</ul>` : ""}
      <form id="etMenu" class="et-in2"><input name="menu" placeholder="메뉴" maxlength="30" required aria-label="메뉴"><input name="price" inputmode="numeric" placeholder="가격" required aria-label="가격"><button class="et-btn">적기</button></form>
      <details><summary>영업시간과 표시 바꾸기</summary><form id="etNote" class="et-form"><div class="et-two"><label>여는 시각<input name="t0" type="time" value="${h[1] || ""}"></label><label>닫는 시각<input name="t1" type="time" value="${h[2] || ""}"></label></div>
        <fieldset><legend>쉬는 요일</legend>${days("off", [..."MoTuWeThFrSaSu".matchAll(/../g)].map((m, i) => (new RegExp(`${m[0]} off`).test(p.hours) ? i : "")).join(""))}</fieldset>
        <label class="et-ck"><input type="checkbox" name="noregion" ${p.noregion ? "checked" : ""}> 지역화폐가 안 되는 가게</label><button class="et-btn wide">저장</button></form>
        <button type="button" class="et-link" data-a="hide">이 가게 숨기기</button></details></div>`, (el) => {
      const done = async (msg) => { toast(msg); await find(); if (sheet.open) placeSheet(pid); };
      wire(el, async (e) => {
        const b = e.target.closest("button"); if (!b) return;
        if (b.dataset.ate) return ateSheet(pid);
        if (b.dataset.a === "deal") return dealSheet({ pid, place: p.name });
        if (b.dataset.a === "hide") { await api("POST", "/api/eat/note", { pid, hide: true }); closeSheet(); toast("숨겼어요"); return find(); }
        if (b.dataset.delmenu) { await api("POST", "/api/eat/menu", { pid, menu: b.dataset.delmenu, delete: true }); return done("지웠어요"); }
      }, async (f, d) => {
        if (f.id === "etMenu") { await api("POST", "/api/eat/menu", { pid, menu: d.get("menu"), price: d.get("price") }); return done("적었어요"); }
        await api("POST", "/api/eat/note", { pid, t0: d.get("t0"), t1: d.get("t1"), off: d.getAll("off").join(""), noregion: !!d.get("noregion") }); return done("저장했어요");
      });
    });
  }
  // 시트 안의 누르기·보내기를 한 번에: 보내는 동안 단추를 막고, 실패하면 이유를 알린다
  function wire(el, click, submit) {
    const bad = (e) => { if (!(e instanceof Locked)) toast(e.message, true); };
    const box = el.firstElementChild;
    box.addEventListener("click", (e) => { Promise.resolve(click(e)).catch(bad); });
    box.addEventListener("submit", (e) => {
      e.preventDefault(); const b = $("button:not([type=button])", e.target); if (b) b.disabled = true;
      Promise.resolve(submit(e.target, new FormData(e.target))).catch(bad).finally(() => { if (b && b.isConnected) b.disabled = false; });
    });
  }
  const days = (name, on) => `<div class="et-days">${[...DOW].map((x, i) => `<label><input type="checkbox" name="${name}" value="${i}" ${on.includes(String(i)) ? "checked" : ""}><span>${x}</span></label>`).join("")}</div>`;

  async function ateSheet(pid) {
    const p = E.d.places.find((x) => x.pid === pid); if (!p) return;
    if (!E.v) E.v = await GET("/api/eat");
    const v = E.v;
    openSheet("먹은 것 적기", `<div class="et-sh"><form id="etAte" class="et-form"><p class="et-sub">${esc(p.name)}</p>
      <label>메뉴<input name="menu" maxlength="30" value="${esc(p.psrc === "guess" ? "" : p.menu)}"></label>
      <div class="et-two"><label>할인 전 가격<input name="price" inputmode="numeric" value="${p.psrc === "guess" ? "" : p.price || ""}"></label><label>낸 돈<input name="paid" inputmode="numeric" required value="${p.psrc === "guess" ? "" : p.paid || ""}"></label></div>
      <label>결제 수단<select name="pay"><option value="">그 밖</option>${v.pays.filter((x) => x.kind !== "member").map((x) => `<option value="${esc(x.id)}" ${x.id === p.pay ? "selected" : ""}>${esc(x.name)}</option>`).join("")}</select></label>
      <label>돌려받는 돈(캐시백·청구 할인)<input name="back" inputmode="numeric" value="${p.psrc === "guess" ? "" : p.back || ""}"></label>
      <label class="et-ck"><input type="checkbox" name="ledger" ${v.inbox_card ? "" : "checked"}> 가계부에도 넣기</label>
      ${v.inbox_card ? `<p class="et-why">카드 문자가 가계부에 자동으로 들어오고 있어 꺼 뒀어요. 켜면 두 번 적힐 수 있어요.</p>` : ""}<button class="et-btn dark wide">적기</button></form></div>`, (el) => {
      wire(el, () => {}, async (f, d) => {
        const id = d.get("pay"), r = await api("POST", "/api/eat/ate", { pid, menu: d.get("menu"), price: d.get("price"), paid: d.get("paid"), back: d.get("back"), pay: id, pay_name: (v.pays.find((x) => x.id === id) || {}).name || "", ledger: !!d.get("ledger") });
        E.v = null; closeSheet(); toast(r.dup ? "적었어요. 가계부에는 같은 금액이 이미 있어 넣지 않았어요" : r.ledger ? "적었어요. 가계부에도 넣었어요" : "적었어요"); await find();
      });
    });
  }

  /* ---------- 할인 ---------- */
  const val = (d) => (d.kind === "pct" ? `${d.value}%` : d.kind === "won" ? `−${w(d.value)}` : w(d.value));
  const when = (d) => [d.d0 || d.d1 ? `${md(d.d0)}${d.d0 ? "부터 " : ""}${d.d1 ? `${md(d.d1)}까지` : ""}` : "", d.days ? [...d.days].map((x) => DOW[x]).join("·") + "요일" : "", d.t0 || d.t1 ? `${d.t0 || "00:00"}~${d.t1 || "24:00"}` : "", d.way === "out" ? "포장만" : d.way === "in" ? "매장만" : "", d.need].filter(Boolean).join(", ") || "기간 안 적힘";
  function dealSheet(d = {}) {
    const g = (k) => esc(d[k] || "");
    openSheet(d.id ? (d.status === "cand" ? "할인 소식 확인" : "할인 고치기") : "할인 적기", `<div class="et-sh">
      ${d.status === "cand" ? `<p class="et-why">뉴스에서 규칙으로 읽은 값이라 틀릴 수 있어요. 기사를 보고 맞으면 저장하세요.</p>${d.url ? `<a class="et-btn wide" href="${g("url")}" target="_blank" rel="noopener">기사 열기</a>` : ""}` : !d.id ? `<form id="etPaste" class="et-form"><label>안내 글 붙여 넣기<textarea name="text" rows="3" placeholder="예: 버거킹 와퍼 30% 할인, 12월 28일~1월 3일, 앱 쿠폰"></textarea></label><button class="et-btn wide">글에서 채우기</button></form>` : ""}
      <form id="etDeal" class="et-form"><label>${d.pid ? "가게" : "가게나 브랜드 이름"}<input name="target" value="${esc(d.target || "")}" placeholder="${esc(d.place || "버거킹")}" ${d.pid ? "disabled" : "required"}></label>
        <label>제목<input name="title" maxlength="60" value="${g("title")}" placeholder="비우면 알아서 붙여요"></label>
        <div class="et-two"><label>방식<select name="kind"><option value="pct">몇 % 할인</option><option value="won">몇 원 할인</option><option value="price">행사 가격</option></select></label><label>값<input name="value" inputmode="numeric" required value="${d.value || ""}"></label></div>
        <div class="et-two"><label>시작<input type="date" name="d0" value="${g("d0")}"></label><label>끝<input type="date" name="d1" value="${g("d1")}"></label></div>
        <fieldset><legend>되는 요일(비우면 날마다)</legend>${days("days", d.days || "")}</fieldset>
        <div class="et-two"><label>몇 시부터<input type="time" name="t0" value="${g("t0")}"></label><label>몇 시까지<input type="time" name="t1" value="${g("t1")}"></label></div>
        <div class="et-two"><label>최소 주문<input name="min_pay" inputmode="numeric" value="${d.min_pay || ""}"></label><label>최대 할인<input name="max_off" inputmode="numeric" value="${d.max_off || ""}"></label></div>
        <label>어디서<select name="way"><option value="any">매장·포장 모두</option><option value="in">매장만</option><option value="out">포장만</option></select></label>
        <label>필요한 것<input name="need" maxlength="40" value="${g("need")}" placeholder="앱 쿠폰, 특정 카드"></label>
        <label class="et-ck"><input type="checkbox" name="solo" ${d.solo ? "checked" : ""}> 다른 할인과 같이 못 써요</label>
        <button class="et-btn dark wide">${d.status === "cand" ? "맞아요, 추천에 넣기" : "저장"}</button></form>
      ${d.id ? `<button type="button" class="et-btn wide" data-a="del">${d.status === "cand" ? "틀려요, 버리기" : "지우기"}</button>` : ""}</div>`, (el) => {
      $("[name=kind]", el).value = d.kind || "pct"; $("[name=way]", el).value = d.way || "any";
      const after = async (msg) => { closeSheet(); toast(msg); if (E.sub === "map") return find(); draw(); };
      wire(el, async (e) => { if (e.target.closest("[data-a=del]")) { E.v = await api("DELETE", `/api/eat/deal/${d.id}`); return after(d.status === "cand" ? "버렸어요" : "지웠어요"); } }, async (f, fd) => {
        if (f.id === "etPaste") {
          const r = await api("POST", "/api/eat/parse", { text: fd.get("text") });
          if (!r.value) toast("할인 값을 읽지 못했어요. 직접 넣어 주세요", true);
          return dealSheet(Object.assign(r, { pid: d.pid, place: d.place }));
        }
        const o = Object.fromEntries(fd); o.days = fd.getAll("days").join(""); o.solo = !!fd.get("solo"); o.id = d.id || 0; o.pid = d.pid || ""; o.url = d.url || "";
        E.v = await api("POST", "/api/eat/deal", o); return after(d.status === "cand" ? "추천에 넣었어요" : "저장했어요");
      });
    });
  }
  function dealsHtml(v) {
    const item = (d) => `<li><button type="button" class="et-deal${d.off && d.status === "on" ? " off" : ""}" data-deal="${d.id}"><strong>${esc(val(d))}</strong><span><b>${esc(d.title)}</b><small>${esc(when(d))}</small>${d.status === "on" && d.off ? `<em>${esc(d.off)}</em>` : ""}</span></button>${d.off === "다시 확인 필요" ? `<button type="button" class="et-btn" data-recheck="${d.id}">아직 해요</button>` : ""}</li>`;
    const s = v.scan;
    return `<div class="et-h"><h2>쓰는 할인 ${v.deals.length}개</h2><button type="button" class="et-btn dark" data-a="new">할인 적기</button></div>
      ${v.deals.length ? `<ul class="et-deals">${v.deals.map(item).join("")}</ul>` : `<section class="et-card"><p>아직 적은 할인이 없어요. 가게 앞 안내문이나 문자를 보고 적거나, 글을 붙여 넣으면 칸을 채워 드려요.</p></section>`}
      <div class="et-h"><h2>확인할 소식 ${v.cands.length}건</h2>${v.naver ? `<button type="button" class="et-btn" data-a="scan">지금 찾기</button>` : ""}</div>
      ${v.cands.length ? `<ul class="et-deals">${v.cands.map(item).join("")}</ul>` : `<section class="et-card"><p>${v.naver ? "새 할인 소식이 없어요. 날마다 오전 10시 뒤에 둘레 프랜차이즈의 할인 기사를 한 번 찾아요." : "설정 › AI에 네이버 검색 키를 넣으면 프랜차이즈 할인 기사를 날마다 찾아 드려요."}</p></section>`}
      <p class="et-foot">확인할 소식은 추천 셈에 들어가지 않아요. 눌러서 맞다고 하면 그때부터 들어가요.${s && s.at ? ` 마지막으로 찾은 때는 ${md(s.at)} ${esc(s.at.slice(11, 16))}, 새 소식 ${s.found}건${s.err ? `(${esc(s.err)})` : ""}이에요.` : ""}</p>`;
  }

  /* ---------- 내 혜택 ---------- */
  function paySheet(p = { kind: "card" }) {
    const g = (k) => esc(p[k] || "");
    openSheet(p.id ? "혜택 고치기" : "혜택 더하기", `<div class="et-sh"><form id="etPay" class="et-form">
      <label>종류<select name="kind"><option value="card">카드 할인</option><option value="member">멤버십 할인</option><option value="region">지역화폐</option></select></label>
      <label>이름<input name="name" required maxlength="30" value="${g("name")}" list="etCards" placeholder="카드번호는 적지 마세요"></label><datalist id="etCards">${(E.v.cards || []).map((c) => `<option value="${esc(c)}">`).join("")}</datalist>
      <div class="et-two"><label>몇 %<input name="pct" inputmode="numeric" required value="${p.pct || ""}"></label><label>한 달 한도(원)<input name="cap" inputmode="numeric" value="${p.cap || ""}" placeholder="없으면 비워요"></label></div>
      <label>되는 가게<input name="target" value="${g("target")}" placeholder="비우면 모든 음식점, 여러 곳은 쉼표로"></label>
      <div class="et-two"><label>지역(지역화폐)<input name="region" value="${g("region")}" placeholder="부산"></label><label>최소 결제<input name="min_pay" inputmode="numeric" value="${p.min_pay || ""}"></label></div>
      <button class="et-btn dark wide">저장</button></form>${p.id ? `<button type="button" class="et-btn wide" data-a="del">지우기</button>` : ""}</div>`, (el) => {
      $("[name=kind]", el).value = p.kind;
      wire(el, async (e) => { if (e.target.closest("[data-a=del]")) { E.v = await api("POST", "/api/eat/pay", { id: p.id, delete: true }); closeSheet(); toast("지웠어요"); draw(); } },
        async (f, d) => { E.v = await api("POST", "/api/eat/pay", Object.assign(Object.fromEntries(d), { id: p.id || "" })); closeSheet(); toast("저장했어요"); draw(); });
    });
  }
  function paysHtml(v) {
    return `<section class="et-save"><p>이번 달 아낀 돈</p><strong>${won(v.month.saved)}<i>원</i></strong><small>${v.month.n ? `${v.month.n}번 먹고 ${w(v.month.net)} 썼어요` : "추천 화면에서 '여기서 먹었어요'를 누르면 쌓여요"}</small></section>
      <div class="et-h"><h2>쓰는 혜택</h2><button type="button" class="et-btn dark" data-a="newpay">혜택 더하기</button></div>
      <ul class="et-pays">${v.pays.map((p) => `<li class="${p.on && !p.done ? "" : "off"}"><button type="button" class="et-pn" data-pay="${esc(p.id)}"><b>${esc(p.name)} ${p.pct}%</b><small>${KIND[p.kind]}${p.region ? `, ${esc(p.region)}` : ""}${p.target ? `, ${esc(p.target)}` : ""}${p.cap ? `, 이번 달 ${w(p.left)} 남음` : ""}</small>${p.old ? `<em>해가 바뀌었어요. 올해 조건을 확인해 주세요</em>` : ""}${p.note ? `<small>${esc(p.note)}</small>` : ""}</button>
        <label class="et-sw"><input type="checkbox" data-on="${esc(p.id)}" ${p.on ? "checked" : ""} aria-label="${esc(p.name)} 쓰기"><i></i></label>${p.kind === "region" ? `<button type="button" class="et-link" data-empty="${esc(p.id)}">${p.empty && p.done ? "이번 달 다시 쓸 수 있어요" : "이번 달 다 썼어요"}</button>` : ""}</li>`).join("")}</ul>
      <p class="et-foot">카드와 지역화폐는 한 번에 하나만 결제할 수 있어서 더 아끼는 쪽 하나만 셈해요. 멤버십은 함께 셈해요.</p>
      ${v.logs.length ? `<div class="et-h"><h2>먹은 기록</h2></div><ul class="et-mini et-card">${v.logs.map((l) => `<li><span>${esc(l.name)}<small>${md(l.ts)}${l.menu ? `, ${esc(l.menu)}` : ""}</small></span><b>${w(l.paid - l.back)}</b><button type="button" class="et-x" data-dellog="${l.id}" aria-label="${esc(l.name)} 기록 지우기">×</button></li>`).join("")}</ul>` : ""}`;
  }

  /* ---------- 자료 ---------- */
  function dataHtml(v) {
    const g = v.good;
    return `<section class="et-card"><h2>메뉴 가격: 착한가격업소</h2><p>${g ? `${g.n.toLocaleString("ko-KR")}곳을 ${md(g.at)}에 넣었어요. 행정안전부가 석 달마다 새로 올려요.` : "행정안전부가 공개하는 자료예요. 가게마다 메뉴와 가격이 있어 순위를 매기는 바탕이 돼요."}</p>
        <a class="et-btn wide" href="https://www.data.go.kr/data/15172358/fileData.do" target="_blank" rel="noopener">공공데이터포털에서 CSV 받기</a>
        <label class="et-btn dark wide et-file">받은 CSV 넣기<input type="file" id="etGood" accept=".csv,text/csv"></label>${v.key ? `<button type="button" class="et-btn wide" data-a="pull">열쇠로 바로 받기</button>` : ""}</section>
      <section class="et-card"><h2>가게 목록 넓히기: 상가정보</h2><p>${v.key ? `열쇠(${esc(v.key)})를 쓰고 있어요.` : "지금은 OpenStreetMap만 써서 빠진 가게가 많을 수 있어요. 공공데이터포털에서 '상가(상권)정보' 활용신청을 하고 일반 인증키를 넣으면 등록된 음식점이 모두 나와요. 무료예요."}</p>
        <a class="et-btn wide" href="https://www.data.go.kr/data/15012005/openapi.do" target="_blank" rel="noopener">활용신청하러 가기</a>
        <form id="etKey" class="et-in2"><input name="key" type="password" autocomplete="off" placeholder="일반 인증키" aria-label="일반 인증키"><button class="et-btn dark">저장</button></form></section>
      <section class="et-card"><h2>추천 기준</h2><form id="etCfg" class="et-form"><label>걷는 1분의 값(원)<input name="wval" inputmode="numeric" value="${v.cfg.wval}"></label><p class="et-why">100원이면 10분 더 걷는 가게는 1,000원 넘게 싸야 앞에 와요.</p>
        <label>한 끼로 볼 가장 싼 메뉴(원)<input name="meal_min" inputmode="numeric" value="${v.cfg.meal_min}"></label><label class="et-ck"><input type="checkbox" name="scan" ${v.cfg.scan ? "checked" : ""}> 날마다 할인 기사 찾기</label><button class="et-btn dark wide">저장</button></form></section>
      <p class="et-foot">내 위치는 노트북에 저장하지 않아요. 가게를 찾을 때만 OpenStreetMap과 공공데이터에 약 100m 단위로 뭉뚱그려 보내요. 지도 그림은 보는 구역만큼 OpenStreetMap에서 받아요.</p>`;
  }

  /* ---------- 화면 틀 ---------- */
  function draw() {
    const el = host(); if (!el || E.sub === "map" || !E.v) return;
    const [t, h] = { deals: ["할인", dealsHtml], pays: ["내 혜택", paysHtml], data: ["자료", dataHtml] }[E.sub];
    el.innerHTML = `<h1 class="et-t">${t}</h1>${h(E.v)}`;
  }
  async function onClick(e) {
    const b = e.target.closest("button"); if (!b) return;
    const D = b.dataset;
    if (D.pid) return placeSheet(D.pid);
    if (D.ate) return ateSheet(D.ate);
    if (D.zoom) return zoom(Number(D.zoom));
    if ("cat" in D) { E.cat = D.cat; E.more = 20; bar(); list(); return drawMap(); }
    if (D.min) { E.min = Number(D.min); store.set("eatMin", D.min); E.more = 20; E.z = { 5: 17, 10: 16, 20: 15, 30: 14 }[E.min]; bar(); return find(); }
    if (D.way) { E.way = D.way; bar(); return find(); }
    if (D.deal) return dealSheet(E.v.deals.concat(E.v.cands).find((x) => x.id === Number(D.deal)));
    if (D.recheck) { E.v = await api("POST", `/api/eat/deal/${D.recheck}/check`); return draw(); }
    if (D.pay) return paySheet(E.v.pays.find((x) => x.id === D.pay));
    if (D.empty) { const p = E.v.pays.find((x) => x.id === D.empty); E.v = await api("POST", "/api/eat/pay", { id: p.id, empty: !(p.empty && p.done) }); return draw(); }
    if (D.dellog) { E.v = await api("DELETE", `/api/eat/log/${D.dellog}`); toast("지웠어요"); return draw(); }
    if (D.a === "me") return goMe();
    if (D.a === "here") return find(E.c);
    if (D.a === "more") { E.more += 30; return list(); }
    if (D.a === "unhide") { await api("POST", "/api/eat/unhide"); return find(); }
    if (D.a === "new") return dealSheet();
    if (D.a === "newpay") return paySheet();
    if (D.a === "scan" || D.a === "pull") {
      const t = b.textContent; b.disabled = true; b.textContent = D.a === "scan" ? "찾는 중" : "받는 중";
      try { E.v = await api("POST", D.a === "scan" ? "/api/eat/scan" : "/api/eat/good"); toast(D.a === "scan" ? `새 소식 ${E.v.scan.found}건을 찾았어요` : "받았어요"); return draw(); }
      finally { if (b.isConnected) { b.disabled = false; b.textContent = t; } }
    }
  }
  async function onChange(e) {
    const t = e.target;
    if (t.id === "etSort") { E.sort = t.value; return list(); }
    if (t.dataset.on) { E.v = await api("POST", "/api/eat/pay", { id: t.dataset.on, on: t.checked }); return draw(); }
    if (t.id === "etGood" && t.files[0]) { const f = new FormData(); f.append("file", t.files[0]); toast("넣는 중이에요"); try { E.v = await api("POST", "/api/eat/good", f, true); toast(`${E.v.good.n.toLocaleString("ko-KR")}곳을 넣었어요`); } finally { draw(); } }
  }
  async function onSubmit(e) {
    e.preventDefault(); const d = new FormData(e.target);
    if (e.target.id === "etKey") E.v = await api("PUT", "/api/eat/cfg", { key: d.get("key") });
    else if (e.target.id === "etCfg") E.v = await api("PUT", "/api/eat/cfg", { wval: d.get("wval"), meal_min: d.get("meal_min"), scan: !!d.get("scan") });
    else return;
    toast("저장했어요"); draw();
  }

  pages.eat = {
    async mount(h) {
      E.sub = ["map", "deals", "pays", "data"].includes(h.sub) ? h.sub : "map";
      setTop("먹을 곳", {});
      document.documentElement.dataset.eat = E.sub;
      view.innerHTML = `<div class="et-app${E.sub === "map" ? " et-on" : ""}" id="etApp"><p class="et-say">불러오는 중이에요.</p></div>`;
      const safe = (fn) => (e) => { Promise.resolve(fn(e)).catch((err) => { if (!(err instanceof Locked)) toast(err.message, true); }); };
      host().addEventListener("click", safe(onClick)); host().addEventListener("change", safe(onChange)); host().addEventListener("submit", safe(onSubmit));
      E.v = await GET("/api/eat");
      if (E.sub !== "map") return draw();
      E.min = MIN_R[store.get("eatMin")] ? Number(store.get("eatMin")) : E.min;
      host().innerHTML = `<div class="et-map" id="etMap"><div class="et-tiles" id="etTiles"></div><div class="et-pins" id="etPins"></div>
          <div class="et-ctl et-zoom"><button type="button" data-zoom="1" aria-label="지도 크게">+</button><button type="button" data-zoom="-1" aria-label="지도 작게">−</button><button type="button" id="etMe" data-a="me" aria-label="내 위치로">${svg(IC.here)}</button></div>
          <button type="button" class="et-ctl et-again" id="etAgain" data-a="here" hidden>이 자리에서 찾기</button><small class="et-osm">© OpenStreetMap</small></div>
        <div class="et-body"><div id="etBar"></div><div id="etList"></div></div>`;
      const last = (store.get("eatAt") || "").split(",").map(Number);
      if (!E.c) E.c = last.length === 2 && last[0] ? last : [37.5663, 126.9779];
      mapEvents($("#etMap")); drawMap(); bar(); list();
      if (E.d) return again();                 // 다른 탭에 다녀왔으면 보던 자리 그대로
      goMe().catch((err) => { if (err.code === "old_server") oldServerBox($("#etList"), () => route()); else if (!(err instanceof Locked)) { E.err = err.message; list(); } });
    },
  };
})();
