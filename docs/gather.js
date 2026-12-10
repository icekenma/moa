"use strict";
/* 수집 앱(우석World): 노트북의 Ego Lite 브라우저로 원하는 정보를 모아 표로 본다. 화면만 여기 있고, 모으기·거르기·엑셀은 서버(moa/gather.py)가 한다.
   읽기만 하는 기능이다(주소를 열어 보이는 글자·링크를 읽음). 클래스 접두사 ga-. */
(function () {
  const IC = {
    box: '<path d="M4 8l8-4 8 4-8 4-8-4z"/><path d="M4 8v8l8 4 8-4V8"/><path d="M12 12v8"/>',
    rows: '<path d="M4 6h16M4 12h16M4 18h16"/><path d="M9 6v12"/>',
    add: '<circle cx="12" cy="12" r="8.5"/><path d="M12 8v8M8 12h8"/>',
    auto: '<path d="M4 12a8 8 0 0 1 14-5.3L20 9"/><path d="M20 4v5h-5"/><path d="M20 12a8 8 0 0 1-14 5.3L4 15"/><path d="M4 20v-5h5"/>',
  };
  // 자동수집 분야 그림
  const SI = {
    food: '<path d="M4 11h16a8 8 0 0 1-16 0z"/><path d="M9 4c-1 1.5 1 2.5 0 4M14 4c-1 1.5 1 2.5 0 4"/>',
    trip: '<path d="M12 21s-6-5.5-6-10a6 6 0 0 1 12 0c0 4.5-6 10-6 10z"/><circle cx="12" cy="11" r="2"/>',
    town: '<path d="M4 10l1.5-5h13L20 10"/><path d="M5 10v9h14v-9M4 10h16"/><path d="M10 19v-5h4v5"/>',
    camera: '<path d="M4 8h3l1.5-2h7L17 8h3v11H4z"/><circle cx="12" cy="13" r="3.2"/>',
    money: '<circle cx="12" cy="12" r="8.5"/><path d="M8.5 9l1.8 6 1.7-5 1.7 5 1.8-6M8 12h8"/>',
    tech: '<rect x="7" y="3" width="10" height="18" rx="2"/><path d="M11 18h2"/>',
    car: '<path d="M4 16v-3l2-5h12l2 5v3z"/><path d="M4 13h16"/><circle cx="8" cy="16.5" r="1.5"/><circle cx="16" cy="16.5" r="1.5"/>',
    cook: '<path d="M5 10h14v6a3 3 0 0 1-3 3H8a3 3 0 0 1-3-3z"/><path d="M3 10h18M9 6c0-1 1-1 1-2M14 6c0-1 1-1 1-2"/>',
    estate: '<path d="M5 20V6l7-3v17M12 9l7 2v9M4 20h16"/>',
    hobby: '<path d="M3 19L12 5l9 14z"/><path d="M12 5v14M9 19l3-5 3 5"/>',
  };
  const svg = (p, s = 20, w = 2) => `<svg width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${p}</svg>`;
  const GLOBE = svg('<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.8 3 2.8 15 0 18M12 3c-2.8 3-2.8 15 0 18"/>', 20, 1.8);
  // 갈래 그림: 직접 지정(과녁) · 뉴스(접힌 신문) · 후기(말풍선) · 가격(가격표)
  const KI = {
    auto: IC.auto,
    topic: '<path d="M4 5h9v14H4z"/><path d="M7 9h3M7 12h3"/><rect x="13" y="9" width="7" height="10" rx="1"/><path d="M13 16l2.5-2.5L20 18"/>',
    page: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/>',
    news: '<path d="M5 5h11v14H7a2 2 0 0 1-2-2z"/><path d="M16 9h3v8a2 2 0 0 1-2 2"/><path d="M8 9h5M8 13h5"/>',
    reviews: '<path d="M4 6h16v10H11l-4 4v-4H4z"/><path d="M8 10h8M8 13h5"/>',
    price: '<path d="M4 4h8l8 8-8 8-8-8z"/><circle cx="9" cy="9" r="1.4"/>',
    // 웹수집기: 창 하나 + 집게(따로 도는 프로그램)
    wc: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 9h18"/><path d="M8 13h8M8 16h5"/>',
  };

  addApp({
    id: "gather", name: "수집", desc: "Ego Lite로 정보 모으기", home: "#gather", secs: ["gather"], icon: IC.box,
    tabs: [["gather/home", "수집함", IC.box], ["gather/auto", "자동수집", IC.auto], ["gather/rows", "결과", IC.rows], ["gather/log", "로그", '<path d="M8 6h12M8 12h12M8 18h12"/><circle cx="4" cy="6" r="1.2"/><circle cx="4" cy="12" r="1.2"/><circle cx="4" cy="18" r="1.2"/>'], ["gather/new", "새 수집", IC.add]],
    skin: { meta: "#EDF0F7", vars: { "--deep": "#0F1A3D", "--deep2": "#1B2A5C", "--bg": "#EDF0F7", "--hl": "#FF4F74", "--solid": "#0F1A3D",
      "--on-deep": "#E8ECF8", "--on-deep2": "#A9B3D6", "--on-deep-strong": "#FFFFFF", "--sub-bg": "rgba(255,255,255,.08)" } },
    tile: { bg: "linear-gradient(160deg,#2747E0 0%,#0F1A3D 78%)", ink: "#FFFFFF", sub: "#C9D2F5", accent: "#FF8FA6" },
    live: (d) => (!d ? [] : !d.jobs ? ["모을 것을 하나 만들어 보세요"] : [d.running ? "지금 모으는 중" : d.new ? `오늘 새 항목 ${d.new}건` : d.runs ? "오늘 새 항목 없음" : "오늘은 아직 안 모았어요",
      `수집 ${d.jobs}개${d.auto ? ` · 자동 ${d.auto}개` : ""}`]),
    art: () => `<svg viewBox="0 0 120 120" fill="none" aria-hidden="true"><path d="M22 34h76l-9 58H31z" stroke="#fff" stroke-width="5" stroke-linejoin="round"/>
      <path d="M40 34c0-11 9-20 20-20s20 9 20 20" stroke="#fff" stroke-width="5"/><path d="M44 54h32M46 68h28M48 82h24" stroke="currentColor" stroke-width="6" stroke-linecap="round"/></svg>`,
  });

  const G = { v: null, sub: "home", job: null, rows: null, q: "", onlyNew: false, sort: "", kind: "topic", edit: null, timer: null, ask: 0, mode: "posts", art: null,
    cats: null, av: "list", w: null, plan: null, store: null, tkey: null, psort: "", fq: "", find: null, lf: {}, lg: null };

  // 보관한 사진: 접속 토큰이 있어야 받을 수 있어 img 주소로 바로 못 건다 → 보일 때 받아서 끼운다
  const picCache = new Map();
  const picUrl = (key) => { if (!picCache.has(key)) picCache.set(key, fetch(apiBase() + `/api/gather/job/${key}`, { headers: authHeaders() })
    .then((r) => { if (!r.ok) throw new Error("사진 없음"); return r.blob(); }).then((b) => URL.createObjectURL(b)).catch((e) => { picCache.delete(key); throw e; })); return picCache.get(key); };
  const io = "IntersectionObserver" in window ? new IntersectionObserver((es) => es.forEach((e) => { if (!e.isIntersecting) return; io.unobserve(e.target); fill(e.target); }), { rootMargin: "400px" }) : null;
  function fill(img) { picUrl(img.dataset.ga).then((u) => { img.src = u; img.classList.add("in"); }).catch(() => { img.closest("[data-pic]")?.classList.add("gone"); }); }
  function pics(root) { $$("img[data-ga]:not([src])", root).forEach((img) => (io ? io.observe(img) : fill(img))); }
  const pic = (job, f, alt = "", big = false) => `<img data-ga="${job}/img/${esc(f)}${big ? "" : "_t"}" alt="${esc(alt)}" decoding="async">`;
  const won = (n) => `${Number(n || 0).toLocaleString("ko-KR")}원`;
  const hm = (ts) => (ts || "").slice(11, 16);
  const when = (ts) => { if (!ts) return ""; const d = ts.slice(0, 10), t = new Date(); const today = `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`;
    return d === today ? `오늘 ${hm(ts)}` : `${Number(d.slice(5, 7))}월 ${Number(d.slice(8, 10))}일 ${hm(ts)}`; };
  const head = (title, sub) => `<header class="ga-head"><div><h1>${esc(title)}</h1>${sub ? `<p>${esc(sub)}</p>` : ""}</div><a class="ga-ico" href="#world" aria-label="우석World 첫 화면으로">${GLOBE}</a></header>`;
  const span = (ms) => { const t = Math.round(ms / 1000); return t < 60 ? `${t}초` : `${Math.floor(t / 60)}분${t % 60 ? ` ${t % 60}초` : ""}`; };
  const since = (ts) => { const m = Math.max(0, Math.floor((Date.now() - new Date(ts).getTime()) / 60000)); return m < 1 ? "방금 시작" : `${m}분째`; };
  const STATE = { ok: ["", ""], empty: ["맞는 항목 없음", "warn"], wall: ["사람 확인 필요", "bad"], fail: ["실패", "bad"] };

  function egoStrip(e) {
    if (!e || e.ready) return "";
    if (e.ready == null) return `<p class="ga-strip">노트북의 Ego Lite를 확인하는 중이에요</p>`;
    return `<div class="ga-strip bad"><b>${e.installed ? "노트북의 Ego Lite가 꺼져 있어요" : "노트북에 Ego Lite가 없어요"}</b>
      <span>${e.installed ? "켜 두면 정해 둔 시각에 알아서 모으고, '지금 모으기'도 눌러져요." : "lite.ego.app에서 받아 설치하고 첫 실행 안내를 마치면 여기서 바로 쓸 수 있어요."}</span></div>`;
  }

  // 웹수집기 연결(v7.23): 노트북에서 따로 도는 웹수집기 프로그램의 결과를 읽어 온다. 실행·설정은 그 프로그램에서만
  function wcCard(v) {
    const w = v.wc || {};
    const st = !w.on ? "연결 안 됨" : w.busy ? "받아 오는 중…" : w.ok === false ? w.msg : w.ok ? `${w.msg}${w.at ? ` · ${when(w.at)}` : ""}` : "연결해 두었어요. 곧 받아 와요";
    return `<section class="ga-wc ${!w.on ? "" : w.ok === false ? "bad" : "on"}" aria-labelledby="gaWcT">
      <div class="ga-wch"><span class="ga-glyph ga-k-wc">${svg(KI.wc, 20, 1.9)}</span>
        <div><h2 id="gaWcT">웹수집기 연결</h2><p>노트북에서 따로 도는 웹수집기 프로그램의 결과를 여기로 받아 와요. 수집 실행과 설정은 그 프로그램에서 해요.</p></div></div>
      <p class="ga-wcst"><i aria-hidden="true"></i>${esc(st)}</p>
      ${w.on ? `<div class="ga-acts"><button type="button" class="ga-btn main" data-wcsync ${w.busy ? "disabled" : ""}>지금 받아 오기</button><button type="button" class="ga-btn" data-wcoff>연결 끄기</button></div>
        <p class="ga-note">켜져 있으면 ${w.every || 5}분마다 새 결과를 받아 와요. 받은 수집 ${w.jobs || 0}개, 연결 키 ${esc(w.key)}</p>`
      : `<form id="gaWcForm" class="ga-form ga-wcf">
          <label class="ga-f"><span>웹수집기 주소</span><input type="text" name="url" value="${esc(w.url || "http://127.0.0.1:8765")}" inputmode="url" autocomplete="off" spellcheck="false"></label>
          <label class="ga-f"><span>연결 키</span><input type="text" name="token" placeholder="${w.key ? `비워 두면 예전 키(${esc(w.key)})` : "wc_로 시작하는 값"}" autocomplete="off" spellcheck="false"><small>웹수집기 › 설정 › 우석World 연결을 켜면 주소와 키가 나와요. 우석World 서버와 같은 노트북에서 켜 두세요.</small></label>
          <button type="submit" class="ga-btn main">연결하기</button></form>`}
    </section>`;
  }

  // 가격 범위 띠: 가장 싼 값 ─ 중간값 ─ 가장 비싼 값
  function range(st) {
    if (!st) return "";
    const span = Math.max(1, st.max - st.min), at = Math.round((st.med - st.min) / span * 100);
    return `<div class="ga-range" role="img" aria-label="최저 ${won(st.min)}, 중간 ${won(st.med)}, 최고 ${won(st.max)}">
      <span>${won(st.min)}</span><i><b style="left:${at}%"></b></i><span>${won(st.max)}</span><em>중간 ${won(st.med)} · ${st.n}건</em></div>`;
  }

  function jobLine(j) {
    const L = j.last, [sl, sc] = L ? STATE[L.state] || ["", ""] : ["", ""];
    const wc = j.kind === "wc" ? j.wc || {} : null;
    const lastTxt = wc && wc.running ? "웹수집기가 모으는 중" : j.running ? `지금 모으는 중${j.since ? ` · ${since(j.since)}` : "…"}` : !L ? "아직 안 모았어요" : L.state === "ok" ? `${when(L.ts)} · ${L.n}건${L.new_n ? "" : " · 새 항목 없음"}` : `${when(L.ts)} · ${sl}`;
    return `<li class="ga-job ${j.on ? "" : "off"}" data-job="${j.id}">
      <a class="ga-jmain" href="${j.kind === "auto" ? `#gather/auto?id=${j.id}` : `#gather/rows?id=${j.id}`}">
        <span class="ga-glyph ga-k-${j.kind}">${svg(KI[j.kind], 20, 1.9)}</span>
        <span class="ga-jtxt"><b>${esc(j.name)}${L && L.state === "ok" && L.new_n && !j.running ? `<mark>새 ${L.new_n}</mark>` : ""}</b>
          <small>${esc(j.kind_name)} · ${esc(j.sched_text)}${j.on || wc ? (j.next && j.kind !== "auto" && !j.running ? ` · 다음 ${esc(when(j.next))}` : "") : " · 쉬는 중"}</small>
          <small class="ga-last ${j.running ? "go" : sc}">${j.running ? '<i class="ga-dot"></i>' : ""}${esc(lastTxt)}</small></span>
      </a>
      ${wc ? `<button type="button" class="ga-run" data-run="${j.id}" ${wc.busy || wc.gone ? "disabled" : ""} aria-label="${esc(j.name)} 결과 새로 받기">${wc.busy ? "받는 중" : "새로 받기"}</button>`
        : `<button type="button" class="ga-run" data-run="${j.id}" ${j.running ? "disabled" : ""} aria-label="${esc(j.name)} 지금 모으기">${j.running ? "모으는 중" : "지금 모으기"}</button>`}
      ${wc && wc.gone ? `<p class="ga-jmsg warn">웹수집기에서 지운 수집이에요. 받아 둔 결과만 남아 있어요.</p>` : ""}
      ${L && L.stat && j.kind === "price" ? range(L.stat) : ""}
      ${j.streak >= 2 && !j.running ? `<p class="ga-jmsg bad">${j.streak}번 잇달아 못 모았어요. ${L && L.state === "wall" ? "사람 확인 화면이 떠요. 잠시 쉬었다가 다시 해 보세요." : "주소나 검색어가 바뀌었는지 설정을 확인해 보세요."}</p>` : ""}
      ${L && L.msg && !j.running ? `<p class="ga-jmsg ${L.state === "ok" ? "" : (STATE[L.state] || ["", ""])[1]}">${esc(L.msg)}</p>` : ""}
    </li>`;
  }

  function home(v) {
    const n = v.fresh.length, any = v.jobs.length;
    if (!any) return `${head("수집", "노트북의 Ego Lite가 대신 열어 보고 표로 모아 줘요")}${egoStrip(v.ego)}
      <section class="ga-start"><h2>무엇을 모을까요</h2>
        <p>갈래를 고르면 넣을 칸이 열려요. 만든 뒤 '지금 모으기'를 누르거나 시각을 정해 두면 돼요.</p>
        <div class="ga-kinds">${v.kinds.map((k) => `<a class="ga-kind" href="#gather/new?kind=${k.id}"><span class="ga-glyph ga-k-${k.id}">${svg(KI[k.id], 22, 1.9)}</span><b>${esc(k.name)}</b><small>${esc(k.desc)}</small></a>`).join("")}</div>
      </section>${wcCard(v)}`;
    const F = G.find, U = v.usage || {};
    const mark = (f) => { const a = esc(f.hit.slice(0, f.at)), b = esc(f.hit.slice(f.at, f.at + f.len)), c = esc(f.hit.slice(f.at + f.len)); return `${a}<mark>${b}</mark>${c}`; };
    const found = G.fq && G.fq.trim().length >= 2 ? (!F || F.q !== G.fq.trim() ? `<p class="ga-note ga-fnote">찾는 중…</p>` : F.rows.length
      ? `<p class="ga-note ga-fnote">'${esc(F.q)}' ${F.rows.length}건${F.more ? " 넘게 나왔어요. 말을 더 넣어 좁혀 보세요" : ""}</p><ol class="ga-fresh ga-found">${F.rows.map((f) => `<li><a ${(f.kind === "topic" || f.kind === "auto") && f.read ? `href="#gather/read?id=${f.job}&row=${f.row}"` : f.link ? `href="${esc(f.link)}" target="_blank" rel="noopener"` : `href="#gather/rows?id=${f.job}"`}>
          <b>${esc(f.title || "(제목 없음)")}</b>${f.price ? `<strong>${won(f.price)}</strong>` : ""}<p>${mark(f)}</p><small>${esc(f.job_name)} <time>${esc(when(f.ts))}</time></small></a></li>`).join("")}</ol>`
      : `<section class="ga-empty"><h2>'${esc(F.q)}'이 든 것이 없어요</h2><p>낱말을 줄이거나 다른 말로 찾아 보세요.</p></section>`) : "";
    return `${head("수집", G.fq ? "모은 것 전체에서 찾아요" : n ? "마지막으로 모았을 때 처음 보인 것들" : "마지막 수집에서 새로 보인 것은 없어요")}${egoStrip(v.ego)}
      <div class="ga-tools ga-all"><label class="ga-find"><span class="ga-sr">모은 것 전체에서 찾기</span><input type="search" id="gaQ" value="${esc(G.fq || "")}" placeholder="모은 것 전체에서 찾기" autocomplete="off" enterkeyhint="search"></label></div>
      ${found}
      ${n && !found ? `<ol class="ga-fresh">${v.fresh.map((f) => `<li><a class="${f.pic ? "haspic" : ""}" ${(f.kind === "topic" || f.kind === "auto") && f.read ? `href="#gather/read?id=${f.job}&row=${f.row}"` : f.link ? `href="${esc(f.link)}" target="_blank" rel="noopener"` : `href="#gather/rows?id=${f.job}"`}>
        <b>${esc(f.title)}</b>${f.price ? `<strong>${won(f.price)}</strong>` : f.pic ? `<span class="ga-fpic" data-pic>${pic(f.job, f.pic)}</span>` : ""}
        <small>${esc(f.job_name)}${f.src ? `, ${esc(f.src)}` : ""} <time>${esc(when(f.ts))}</time></small></a></li>`).join("")}</ol>` : ""}
      <section class="ga-sec"><div class="ga-sh"><h2>내 수집 ${v.jobs.length}개</h2><a class="ga-link" href="#gather/new">새로 만들기</a></div>
        <ul class="ga-jobs">${v.jobs.map(jobLine).join("")}</ul></section>
      ${wcCard(v)}
      <p class="ga-foot">주소를 열어 보이는 글자와 링크만 읽어요. 사람 확인 화면이 뜨면 넘기지 않고 멈춰요. 정해 둔 시각의 자동 실행은 수집마다 하루 한 번, 자동수집은 하루 몫 안에서 돌아요.${U.rows ? ` 지금 ${U.rows.toLocaleString("ko-KR")}줄, 사진 ${Number(U.pics || 0).toLocaleString("ko-KR")}장(${U.mb || 0}MB)을 보관하고 있어요.` : ""}</p>`;
  }

  // 가격 흐름: 모을 때마다의 최저~최고 띠와 중간값 선
  function trend(runs) {
    const pts = runs.filter((r) => r.stat).slice(0, 20).reverse();
    if (pts.length < 2) return pts.length ? range(pts[0].stat) : "";
    const W = 400, H = 110, pl = 8, pr = 8, pt = 8, pb = 20;
    const lo = Math.min(...pts.map((p) => p.stat.min)), hi = Math.max(...pts.map((p) => p.stat.max));
    const x = (i) => pl + i / (pts.length - 1) * (W - pl - pr), y = (v) => pt + (hi - v) / (hi - lo || 1) * (H - pt - pb);
    const band = pts.map((p, i) => `${x(i).toFixed(1)},${y(p.stat.max).toFixed(1)}`).concat(pts.map((p, i) => `${x(i).toFixed(1)},${y(p.stat.min).toFixed(1)}`).reverse()).join(" ");
    const med = pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.stat.med).toFixed(1)}`).join("");
    const a = pts[0].stat.med, b = pts[pts.length - 1].stat.med, diff = b - a;
    return `<figure class="ga-trend"><figcaption><b>중간값 ${won(b)}</b><span class="${diff < 0 ? "dn" : diff > 0 ? "up" : ""}">${diff ? `${pts.length}번 모으는 동안 ${diff > 0 ? "+" : "−"}${won(Math.abs(diff))}` : "변동 없음"}</span></figcaption>
      <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="모을 때마다의 가격 범위와 중간값"><polygon points="${band}" class="ga-band"/><path d="${med}" class="ga-med"/>
      ${pts.map((p, i) => `<circle cx="${x(i).toFixed(1)}" cy="${y(p.stat.med).toFixed(1)}" r="${i === pts.length - 1 ? 4 : 2.2}" class="ga-pt"/>`).join("")}
      <text x="${pl}" y="${H - 4}">${esc(when(pts[0].ts))}</text><text x="${W - pr}" y="${H - 4}" text-anchor="end">${esc(when(pts[pts.length - 1].ts))}</text></svg>
      <p>옅은 띠는 그때 보인 가장 싼 값부터 가장 비싼 값까지예요.</p></figure>`;
  }

  function cellOf(d, key, i) {
    const v = d[key];
    if (key === "_files") return `<td class="ga-wcfiles">${(d.imgs || []).map((im) => im.f ? `<button type="button" class="ga-wcpic" data-pic data-wcfile="${esc(im.p)}" data-row="${d._id}" aria-label="사진 원본 받기">${pic(G.rows.job.id, im.f)}</button>` : "").join("")}
      ${(d.files || []).concat((d.imgs || []).filter((im) => !im.f).map((im) => ({ n: (im.p || "").split("/").pop(), p: im.p }))).map((f) => `<button type="button" class="ga-link" data-wcfile="${esc(f.p)}" data-row="${d._id}">${esc(f.n)}</button>`).join("")}</td>`;
    if (key === "price") return `<td class="num"><b>${won(v)}</b>${d.was ? `<small class="${v < d.was ? "dn" : "up"}">${v < d.was ? "내림" : "오름"} ${won(Math.abs(v - d.was))}</small>` : ""}</td>`;
    const t = esc(v == null ? "" : String(v));
    if (i === 0) return `<th scope="row">${d._new ? '<i class="ga-new" title="새 항목"></i>' : ""}${d.link ? `<a href="${esc(d.link)}" target="_blank" rel="noopener">${t || "(제목 없음)"}</a>` : t}</th>`;
    if (G.rows && G.rows.job.kind === "wc") return `<td><div class="ga-clip">${t}</div></td>`;          // 웹수집기 칸은 본문·주소가 길 수 있어 세 줄까지
    return `<td class="${key === "desc" ? "wide" : ""}">${t}</td>`;
  }

  function rowsView(v) {
    const jobs = v.jobs, R = G.rows;
    if (!jobs.length) return `${head("결과", "")}<section class="ga-empty"><h2>아직 모은 것이 없어요</h2><p>수집을 하나 만들면 결과가 여기에 표로 쌓여요.</p><a class="ga-btn main" href="#gather/new">새 수집 만들기</a></section>`;
    const pick = `<nav class="ga-pick" aria-label="수집 고르기">${jobs.map((j) => `<a href="#gather/rows?id=${j.id}" ${R && R.job.id === j.id ? 'aria-current="true"' : ""}>${esc(j.name)}</a>`).join("")}</nav>`;
    if (!R) return `${head("결과", "")}${pick}<p class="ga-note">불러오는 중…</p>`;
    const j = R.job, L = j.last, cols = R.cols, dir = G.sort.startsWith("-"), sk = G.sort.replace(/^-/, "");
    if (j.kind === "topic" || j.kind === "auto") return `${head("결과", "")}${egoStrip(v.ego)}${pick}${jobHead(j, R)}${topicView(j, R)}${hiddenNote(R)}${runLog(R)}`;
    const strip = j.kind === "wc" ? "" : egoStrip(v.ego);
    const th = (c) => `<th scope="col" ${sk === c[0] ? `aria-sort="${dir ? "descending" : "ascending"}"` : ""}><button type="button" data-sort="${esc(c[0])}">${esc(c[1])}</button></th>`;
    const body = R.rows.map((d) => `<tr class="${d._gone ? "gone" : ""}">${cols.map((c, i) => cellOf(d, c[0], i)).join("")}<td class="day">${esc(d._first.slice(5).replace("-", "."))}</td><td class="x"><button type="button" data-hide="${d._id}" aria-label="이 줄 빼기">×</button></td></tr>`).join("");
    return `${head("결과", "")}${strip}${pick}${jobHead(j, R)}
      ${j.kind === "price" ? trend(R.runs) : ""}
      <div class="ga-tools"><label class="ga-find"><span class="ga-sr">결과에서 찾기</span><input type="search" id="gaQ" value="${esc(G.q)}" placeholder="결과에서 찾기" autocomplete="off" enterkeyhint="search"></label>
        <button type="button" class="ga-tog" data-new aria-pressed="${G.onlyNew}">새 항목만</button></div>
      ${R.match ? `<div class="ga-tw" tabindex="0" role="region" aria-label="${esc(j.name)} 결과 표"><table class="ga-tbl"><thead><tr>${cols.map(th).join("")}<th scope="col" ${sk === "_first" ? `aria-sort="${dir ? "descending" : "ascending"}"` : ""}><button type="button" data-sort="_first">처음 본 날</button></th><th scope="col"><span class="ga-sr">빼기</span></th></tr></thead><tbody>${body}</tbody></table></div>
        <p class="ga-note">${R.match}줄${R.shown < R.match ? ` 가운데 ${R.shown}줄만 보여요. 전부는 엑셀로 받을 수 있어요` : ""}. ${j.kind === "wc" ? "파일 이름을 누르면 노트북의 웹수집기에서 받아 와요." : "흐리게 보이는 줄은 마지막 수집 때 더는 안 보인 것이에요."} 상관없는 줄은 ×로 뺄 수 있어요.</p>`
        : `<section class="ga-empty"><h2>${j.total ? "찾는 줄이 없어요" : "아직 모은 줄이 없어요"}</h2><p>${j.total ? "찾는 말이나 '새 항목만'을 풀어 보세요." : j.kind === "wc" ? "웹수집기에서 이 수집을 실행하면 몇 분 안에 여기로 받아 와요." : "'지금 모으기'를 누르면 노트북의 Ego Lite가 열어 보고 채워요. 한 번에 1~2분쯤 걸려요."}</p></section>`}
      ${hiddenNote(R)}${runLog(R)}`;
  }
  const hiddenNote = (R) => (R.hidden ? `<p class="ga-note ga-hid">뺀 것 ${R.hidden}개는 안 보여요. <button type="button" class="ga-link" data-unhide="${R.job.id}">모두 되돌리기</button></p>` : "");

  function jobHead(j, R) {
    const L = j.last;
    return `
      <section class="ga-jhead"><div class="ga-jt"><span class="ga-glyph ga-k-${j.kind}">${svg(KI[j.kind], 20, 1.9)}</span>
          <div><h2>${esc(j.name)}</h2><p>${esc(j.kind_name)} · ${esc(j.sched_text)}${L ? ` · 마지막 ${esc(when(L.ts))}` : ""}</p><p class="ga-opens">${j.opens.map(esc).join(", ")}</p></div></div>
        <div class="ga-acts">${j.kind === "wc" ? `<button type="button" class="ga-btn main" data-run="${j.id}" ${j.wc.busy || j.wc.gone ? "disabled" : ""}>${j.wc.busy ? `<i class="ga-dot"></i>받아 오는 중` : "결과 새로 받기"}</button>`
          : `<button type="button" class="ga-btn main" data-run="${j.id}" ${j.running ? "disabled" : ""}>${j.running ? `<i class="ga-dot"></i>모으는 중${j.since ? ` · ${since(j.since)}` : ""}` : "지금 모으기"}</button>`}
          <button type="button" class="ga-btn" data-xlsx="${j.id}" ${R.match ? "" : "disabled"}>엑셀로 받기</button>${j.kind === "auto" ? `<a class="ga-btn" href="#gather/auto?id=${j.id}">${esc(j.auto.unit)}별 보기</a>` : j.kind === "wc" ? `<button type="button" class="ga-btn" data-wcdel="${j.id}">여기서 빼기</button>` : `<a class="ga-btn" href="#gather/new?id=${j.id}">설정</a>`}</div>
        ${j.kind === "wc" ? `<p class="ga-note">수집 실행과 설정은 노트북의 웹수집기에서 해요. ${j.wc.running ? "지금 웹수집기가 모으는 중이에요." : ""}</p>` : ""}
        ${L && L.state !== "ok" ? `<p class="ga-jmsg ${STATE[L.state][1]}">${esc(STATE[L.state][0])}${L.msg ? `: ${esc(L.msg)}` : ""}</p>` : L && L.msg ? `<p class="ga-jmsg">${esc(L.msg)}</p>` : ""}
      </section>`;
  }
  const runLog = (R) => `${R.runs.length ? `<details class="ga-log"><summary>모은 기록 ${R.runs.length}번</summary><ul>${R.runs.map((r) => `<li><time>${esc(when(r.ts))}</time><span>${r.auto ? "자동" : "직접"}</span>
        <b class="${(STATE[r.state] || ["", ""])[1]}">${r.state === "ok" ? `${r.n}건${r.new_n ? `, 새 ${r.new_n}` : ""}` : esc((STATE[r.state] || [r.state])[0])}${r.ms ? ` · ${span(r.ms)}` : ""}</b>${r.msg ? `<small>${esc(r.msg)}</small>` : ""}</li>`).join("")}</ul></details>` : ""}`;

  // 주제 글·사진: 글 묶음(제목·앞부분·사진 띠) 또는 사진만 모아 보기
  function topicView(j, R) {
    const T = R.tot || { read: 0, pics: 0 }, wall = G.mode === "pics";
    const only = G.store || G.tkey ? (R.rows[0] && (G.store ? R.rows[0].store || R.rows[0].target : R.rows[0].target)) || "고른 대상" : "";
    const tools = `${only ? `<p class="ga-only"><span>${esc(only)} 글만 보는 중</span><a href="#gather/rows?id=${j.id}">전체 보기</a></p>` : ""}<p class="ga-sum">글 <b>${R.match}</b>편 가운데 본문 보관 <b>${T.read}</b>편, 사진 <b>${T.pics}</b>장</p>
      <div class="ga-tools"><label class="ga-find"><span class="ga-sr">제목과 본문에서 찾기</span><input type="search" id="gaQ" value="${esc(G.q)}" placeholder="제목과 본문에서 찾기" autocomplete="off" enterkeyhint="search"></label>
        <button type="button" class="ga-tog" data-new aria-pressed="${G.onlyNew}">새 글만</button></div>
      <div class="ga-seg two" role="group" aria-label="보기 방식"><button type="button" data-mode="posts" aria-pressed="${!wall}">글</button><button type="button" data-mode="pics" aria-pressed="${wall}">사진</button></div>
      ${wall ? "" : `<label class="ga-psort"><span>차례</span><select id="gaPsort" aria-label="글 차례">${[["", "새로 찾은 순"], ["pics", "사진 많은 순"], ["len", "본문 긴 순"], ["read", "본문 보관한 글 먼저"]].map(([k, l]) => `<option value="${k}" ${G.psort === k ? "selected" : ""}>${l}</option>`).join("")}</select></label>`}`;
    if (!R.match) return `${tools}<section class="ga-empty"><h2>${j.total ? "찾는 글이 없어요" : "아직 모은 글이 없어요"}</h2><p>${j.total ? "찾는 말이나 '새 글만'을 풀어 보세요." : "'지금 모으기'를 누르면 노트북의 Ego Lite가 글 목록을 찾고, 새 글을 하나씩 열어 본문과 사진을 보관해요. 글 여덟 편에 2~3분쯤 걸려요."}</p></section>`;
    if (wall) {
      const all = R.rows.flatMap((d) => d._pics.map((f) => [d, f]));
      return `${tools}${all.length ? `<div class="ga-wall">${all.map(([d, f]) => `<a href="#gather/read?id=${j.id}&row=${d._id}" data-pic aria-label="${esc(d.title)}">${pic(j.id, f, d.title)}</a>`).join("")}</div>`
        : `<section class="ga-empty"><h2>보관한 사진이 아직 없어요</h2><p>본문을 읽은 글부터 사진이 쌓여요.</p></section>`}`;
    }
    const ord = G.psort === "pics" ? (a, b) => b._pics.length - a._pics.length : G.psort === "len" ? (a, b) => b._n - a._n : G.psort === "read" ? (a, b) => (b.read ? 1 : 0) - (a.read ? 1 : 0) : null;
    const list = ord ? R.rows.slice().sort(ord) : R.rows;
    return `${tools}<ol class="ga-posts">${list.map((d) => { const more = d._pics.length - 4;
      const meta = [d.store || d.target, d.type, d.site && d.type !== "블로그" ? d.site : d.src, d.date].filter(Boolean).map(esc).join(", ");
      return `<li class="${d._new ? "new" : ""}"><a href="${d.read ? `#gather/read?id=${j.id}&row=${d._id}` : esc(d.link)}" ${d.read ? "" : 'target="_blank" rel="noopener"'}>
        <b>${esc(d.title)}</b><small>${meta}</small>
        ${d._lead ? `<p>${esc(d._lead)}</p>` : ""}
        ${d._pics.length ? `<span class="ga-strip4">${d._pics.slice(0, 4).map((f, i) => `<span data-pic>${pic(j.id, f)}${i === 3 && more > 0 ? `<em>+${more}</em>` : ""}</span>`).join("")}</span>` : ""}
        <small class="ga-state">${d.read ? `본문 ${d._n.toLocaleString("ko-KR")}자${d._pics.length ? `, 사진 ${d._pics.length}장` : ""}` : d.tries ? "본문을 읽지 못했어요. 누르면 원문이 열려요" : "본문은 다음 수집 때 읽어요. 누르면 원문이 열려요"}</small></a><button type="button" class="ga-x" data-hide="${d._id}" aria-label="${esc(d.title)} 빼기">×</button></li>`; }).join("")}</ol>
      ${R.shown < R.match ? `<p class="ga-note">${R.match}편 가운데 ${R.shown}편만 보여요. 전부는 엑셀로 받을 수 있어요.</p>` : ""}`;
  }

  // 글 하나 읽기: 보관한 본문과 사진
  function readView() {
    const d = G.art;
    if (!d) return `<p class="ga-note">불러오는 중…</p>`;
    const meta = [d.store || d.target, d.type, d.site || d.src, d.date].filter(Boolean).map(esc).join(", ");
    const kept = (d.imgs || []).filter((im) => im.f), lost = (d.imgs || []).length - kept.length;
    return `<a class="ga-back" href="#gather/rows?id=${d.job.id}">${esc(d.job.name)} 목록으로</a>
      <article class="ga-read"><h1>${esc(d.title)}</h1><p class="ga-rmeta">${meta}</p>
        <div class="ga-acts"><a class="ga-btn main" href="${esc(d.link)}" target="_blank" rel="noopener">원문 열기</a><button type="button" class="ga-btn" data-copy>본문 복사</button><button type="button" class="ga-btn" data-hide="${d._id}" data-job="${d.job.id}" data-back="1">이 글 빼기</button></div>
        ${d.body ? `<div class="ga-body">${d.body.split("\n").map((p) => `<p>${esc(p)}</p>`).join("")}</div>` : `<p class="ga-note">본문은 아직 읽지 않았어요.</p>`}
        ${kept.length ? `<h2>사진 ${kept.length}장</h2><div class="ga-photos">${kept.map((im) => `<figure data-pic>${pic(d.job.id, im.f, im.alt, true)}${im.alt ? `<figcaption>${esc(im.alt)}</figcaption>` : ""}</figure>`).join("")}</div>` : ""}
        ${lost > 0 ? `<p class="ga-note">사진 ${lost}장은 받지 못해 주소만 남겼어요(엑셀의 '사진 주소' 칸).</p>` : ""}
      </article>
      ${d._of > 1 ? `<nav class="ga-pn" aria-label="앞뒤 글">${d._prev ? `<a class="ga-btn" href="#gather/read?id=${d.job.id}&row=${d._prev}">앞 글</a>` : `<span class="ga-btn" aria-disabled="true">앞 글</span>`}<em>${d._at} / ${d._of}</em>${d._next ? `<a class="ga-btn" href="#gather/read?id=${d.job.id}&row=${d._next}">다음 글</a>` : `<span class="ga-btn" aria-disabled="true">다음 글</span>`}</nav>` : ""}
      <p class="ga-foot">${esc(d._first)}에 보관한 참고용 사본이에요. 글과 사진의 권리는 글쓴이에게 있어요.</p>`;
  }

  const DOW = ["월", "화", "수", "목", "금", "토", "일"];
  function formView(v) {
    const E = G.edit, kind = E ? E.kind : G.kind, c = (E && E.cfg) || {}, s = (E && E.sched) || { mode: "daily", time: "07:30", dow: 0 };
    const f = (label, inner, help) => `<label class="ga-f"><span>${label}</span>${inner}${help ? `<small>${help}</small>` : ""}</label>`;
    const inp = (name, val, ph, extra = "") => `<input name="${name}" type="text" value="${esc(val || "")}" placeholder="${esc(ph || "")}" autocomplete="off" ${extra}>`;
    const area = (name, val, ph, rows = 3) => `<textarea name="${name}" rows="${rows}" placeholder="${esc(ph || "")}" autocomplete="off" spellcheck="false">${esc(val || "")}</textarea>`;
    const urls = (c.urls || []).join("\n");
    const tp = v.topic, num = (name, val, max) => `<input name="${name}" type="number" inputmode="numeric" min="${name === "imgs" ? 0 : 1}" max="${max}" value="${val}">`;
    const body = {
      topic: () => f("주제어", inp("query", c.query, "풀프레임 미러리스 입문"), "넓은 말보다 섹터를 좁힌 말이 잘 걸려요. 낱말이 절반 넘게 들어간 글만 남겨요.")
        + `<fieldset class="ga-f"><legend>찾을 곳</legend><div class="ga-checks">${tp.from.map((p) => `<label><input type="checkbox" name="from" value="${p.id}" ${!c.from || c.from.includes(p.id) ? "checked" : ""}><span>${esc(p.name)}</span></label>`).join("")}</div></fieldset>`
        + `<div class="ga-two">${f("한 번에 읽을 새 글", num("per", c.per ?? tp.per, tp.per_max), `${tp.per_max}편까지`)}${f("글마다 사진", num("imgs", c.imgs ?? tp.imgs, tp.imgs_max), `${tp.imgs_max}장까지, 0이면 글만`)}</div>`
        + `<details class="ga-adv" ${urls ? "open" : ""}><summary>글 목록 주소를 더 넣기</summary>${f("글 목록 주소", area("urls", urls, "https://example.com/category/camera"), `한 줄에 하나, ${v.max_urls}개까지. 그 목록의 글도 같이 읽어요.`)}</details>`
        + f("빼고 싶은 말", inp("skip", (c.skip || []).join(", "), "체험단, 협찬, 판매"), "쉼표로 나눠요.")
        + f("꼭 들어갈 말", inp("must", (c.must || []).join(", "), "비워도 돼요")),
      price: () => f("제품 이름", inp("query", c.query, "캐논 5D Mark II", "required"), "이름에 든 낱말이 절반 넘게 들어간 글만 남겨요.")
        + `<fieldset class="ga-f"><legend>볼 곳</legend><div class="ga-checks">${v.price_sites.map((p) => `<label><input type="checkbox" name="sites" value="${p.id}" ${!c.sites || c.sites.includes(p.id) ? "checked" : ""}><span>${esc(p.name)}</span></label>`).join("")}</div></fieldset>`
        + `<div class="ga-two">${f("가격 아래쪽(원)", inp("min", c.min || "", "100000", 'inputmode="numeric"'))}${f("가격 위쪽(원)", inp("max", c.max || "", "비우면 제한 없음", 'inputmode="numeric"'))}</div>`
        + f("빼고 싶은 말", inp("skip", (c.skip || []).join(", "), "삽니다, 케이스, 배터리"), "쉼표로 나눠요. 이 말이 든 글은 빼요."),
      news: () => f("검색어", inp("query", c.query, "근로장려금 신청"), "네이버 뉴스를 최신순으로 열어 읽어요.")
        + f("공지 게시판 주소", area("urls", urls, "https://www.moef.go.kr/nw/nes/nesdta.do"), `한 줄에 하나, ${v.max_urls}개까지. 글 목록을 알아서 찾아 읽어요. 검색어와 주소 중 하나만 넣어도 돼요.`)
        + f("꼭 들어갈 말", inp("must", (c.must || []).join(", "), "비워도 돼요"), "쉼표로 나눠요. 모두 들어간 글만 남겨요."),
      reviews: () => f("가게 이름과 지역", inp("query", c.query, "강남역 양꼬치", "required"), "네이버 블로그 글 목록(제목·블로그·날짜·앞부분)을 모아요. 글 본문을 통째로 가져오지는 않아요.")
        + f("빼고 싶은 말", inp("skip", (c.skip || []).join(", "), "체험단, 협찬"), "쉼표로 나눠요."),
      page: () => f("주소", area("urls", urls, "https://example.go.kr/board/list", 3), `한 줄에 하나, ${v.max_urls}개까지. 표나 글 목록을 알아서 찾아 읽어요.`)
        + `<details class="ga-adv" ${c.item ? "open" : ""}><summary>뽑을 항목을 직접 정하기</summary>
          ${f("줄 고르는 칸(CSS)", inp("item", c.item, "ul.list > li"), "한 줄에 해당하는 칸이에요. 비우면 알아서 찾아요.")}
          ${f("뽑을 칸", area("fields", (c.fields || []).map((x) => [x.name, x.sel, x.attr].filter(Boolean).join(" | ")).join("\n"), "제목 | a.tit\n날짜 | .date\n그림 | img | src", 4), "한 줄에 '이름 | 칸(CSS) | 속성' 순서예요. 속성을 비우면 글자를 읽어요.")}</details>`
        + f("꼭 들어갈 말", inp("must", (c.must || []).join(", "), "비워도 돼요")),
    }[kind]();
    return `${head(E ? "수집 고치기" : "새 수집", "")}
      <form class="ga-form" id="gaForm" novalidate>
        ${E ? "" : `<div class="ga-kseg" role="radiogroup" aria-label="수집 갈래">${v.kinds.map((k) => `<button type="button" role="radio" aria-checked="${k.id === kind}" data-kind="${k.id}"><span class="ga-glyph ga-k-${k.id}">${svg(KI[k.id], 18, 1.9)}</span>${esc(k.name)}</button>`).join("")}</div>
          <p class="ga-note">${esc(v.kinds.find((k) => k.id === kind).desc)}</p>`}
        <section class="ga-sheet">${body}${f("이름", inp("name", E ? E.name : "", "비우면 검색어·주소로 붙여요"))}</section>
        <section class="ga-sheet"><fieldset class="ga-f"><legend>언제 모을까요</legend>
          <div class="ga-seg" role="radiogroup">${[["off", "누를 때만"], ["daily", "매일"], ["weekly", "매주"]].map(([m, l]) => `<label><input type="radio" name="mode" value="${m}" ${s.mode === m ? "checked" : ""}><span>${l}</span></label>`).join("")}</div></fieldset>
          <div class="ga-two" id="gaWhen" ${s.mode === "off" ? "hidden" : ""}>${f("시각", `<input name="time" type="time" value="${esc(s.time)}">`)}
            <label class="ga-f" id="gaDow" ${s.mode === "weekly" ? "" : "hidden"}><span>요일</span><select name="dow">${DOW.map((d, i) => `<option value="${i}" ${s.dow === i ? "selected" : ""}>${d}요일</option>`).join("")}</select></label></div>
          <p class="ga-note">그 시각에 노트북과 Ego Lite가 켜져 있어야 해요. 꺼져 있었다면 켠 뒤 15분 안에 그날 몫을 모아요.</p></section>
        <div class="ga-acts"><button type="submit" class="ga-btn main">${E ? "저장" : "만들고 바로 모으기"}</button>
          ${E ? `<button type="button" class="ga-btn" data-onoff="${E.id}">${E.on ? "자동 실행 쉬기" : "자동 실행 다시 켜기"}</button><button type="button" class="ga-btn" data-dup="${E.id}">같은 설정으로 하나 더</button><button type="button" class="ga-btn danger" data-del="${E.id}">수집 지우기</button>` : ""}</div>
      </form>`;
  }


  // ================= 자동수집: 분야 → (지역) → 갈래 → 세부를 골라 두면 돌아가며 모은다 =================
  const plans = (v) => v.jobs.filter((j) => j.kind === "auto");
  const secOf = (id) => G.cats.sectors.find((s) => s.id === id);
  const newW = () => ({ sector: null, sido: "서울", regions: [], group: null, picks: [], per: G.cats.limits.per[2], stores: G.cats.limits.stores[2], imgs: G.cats.limits.imgs[2], every: G.cats.limits.every_default || 12, edit: null });
  async function autoMount(h) {
    if (!G.cats) G.cats = await GET("/api/gather/auto/cats");
    const id = Number(h.params.get("id")) || null, edit = Number(h.params.get("edit")) || null;
    G.plan = null;
    if (h.params.get("log")) { G.log = await GET("/api/gather/auto/log"); G.logDay = null; G.av = "log"; return; }
    if (edit) { const j = G.v.jobs.find((x) => x.id === edit && x.kind === "auto"); if (j) { const c = j.cfg, s = secOf(c.sector);
      G.w = Object.assign(newW(), { sector: c.sector, regions: (c.regions || []).slice(), sido: (c.regions && c.regions[0] && c.regions[0].sido) || "서울", picks: c.picks.slice(),
        group: c.picks[0].split("/")[0] || s.groups[0].id, per: c.per, stores: c.stores, imgs: c.imgs, every: c.every, edit, on: j.on }); G.av = "wiz"; return; } }
    if (id) { G.plan = await GET(`/api/gather/job/${id}/auto`); G.av = "plan"; return; }
    if (h.params.get("new") || !plans(G.v).length) { if (!G.w || G.w.edit) G.w = newW(); G.av = "wiz"; return; }
    G.av = "list";
  }
  const pct = (a, b) => (b ? Math.min(100, Math.round(a / b * 100)) : 0);
  const meter = (label, a, b, tail) => `<div class="ga-meter"><span>${label}</span><i><b style="width:${pct(a, b)}%"></b></i><em>${tail}</em></div>`;
  function planState(j) {
    const A = j.auto;
    if (j.running) return ['<i class="ga-dot"></i>지금 한 바퀴 도는 중', "go"];
    if (!j.on) return ["쉬는 중이에요. 켜면 이어서 모아요", ""];
    if (A.hold) return [`${A.why || "쉬는 중"} · ${when(A.hold)}부터 다시`, "bad"];
    if (A.today.reads >= A.today.cap) return ["오늘 몫을 다 썼어요. 내일 이어서 모아요", "warn"];
    return [j.next ? `다음 바퀴 ${when(j.next)}쯤` : "", ""];
  }
  function planCard(j) {
    const A = j.auto, [st, sc] = planState(j), store = A.mode === "store";
    return `<li class="ga-plan ${j.on ? "" : "off"}">
      <a class="ga-phead" href="#gather/auto?id=${j.id}"><span class="ga-glyph ga-s">${svg(SI[A.sector] || IC.auto, 20, 1.9)}</span>
        <span class="ga-jtxt"><b>${esc(j.name)}</b><small>${esc(A.sector_name)}, ${esc(A.every)}${A.regions.length ? `, 지역 ${A.regions.length}곳` : ""}, 세부 ${A.picks.length}개</small></span></a>
      ${store ? meter(`${esc(A.unit)} 찾기`, A.found, A.targets, `${A.found}/${A.targets} 분류`) : ""}
      ${meter("글 찾기", A.searched, A.units || A.targets, store ? `${A.searched}/${A.units}곳` : `${A.searched}/${A.units} 주제`)}
      ${meter("본문·사진", A.read, A.posts, `${A.read}/${A.posts}편`)}
      <p class="ga-pnum">쌓인 글 <b>${A.posts.toLocaleString("ko-KR")}</b>편, 사진 <b>${A.pics.toLocaleString("ko-KR")}</b>장${A.mb ? `, ${A.mb}MB` : ""}</p>
      ${st ? `<p class="ga-last ${sc}">${st}</p>` : ""}
      <div class="ga-acts"><button type="button" class="ga-btn main" data-run="${j.id}" ${j.running ? "disabled" : ""}>지금 한 바퀴</button><a class="ga-btn" href="#gather/rows?id=${j.id}">글·사진 보기</a></div>
    </li>`;
  }
  function autoList(v) {
    const P = plans(v), L = G.cats.limits, used = P.length ? P[0].auto.today.reads : 0;
    return `${head("자동수집", "골라 둔 분류를 돌아가며 모아 서버에 쌓아요")}${egoStrip(v.ego)}
      <a class="ga-day" href="#gather/auto?log=1" aria-label="속도·멈춤 기록 보기"><span>오늘 읽은 글</span><i><b style="width:${pct(used, L.day.reads)}%"></b></i><em>${used}/${L.day.reads}편</em><u>속도·멈춤 기록</u></a>
      <ul class="ga-plans">${P.map(planCard).join("")}</ul>
      ${P.length < L.max_plans ? `<a class="ga-btn" href="#gather/auto?new=1">자동수집 더 만들기</a>` : ""}
      <p class="ga-foot">한 바퀴에 목록·검색 화면 ${L.cycle.lists}개와 글 ${L.cycle.reads}편까지, 하루에는 자동수집 전체로 글 ${L.day.reads}편까지 읽어요. 사람 확인 화면이 뜨면 넘기지 않고 ${L.hold_h}시간 쉬고, 뜬 시점은 '속도·멈춤 기록'에 남아요.</p>`;
  }

  // 만들기: 차례대로 고르는 한 장
  function estimate(w, s) {
    const L = G.cats.limits, T = w.picks.length * (s.region ? w.regions.length : 1), perDay = 24 / w.every;
    if (!T) return null;
    if (s.mode === "store") {
      const units = T * w.stores, posts = units * w.per;
      // 한 바퀴의 몫(목록·검색 화면, 글)을 다 쓴다고 보고 센다. 걸리는 날은 주기마다 따로 보여 준다
      const lists = T + units, cyc = Math.max(Math.ceil(lists / L.cycle.lists), Math.ceil(posts / L.cycle.reads));
      const days = (pd) => Math.max(1, Math.ceil(Math.max(cyc / pd, posts / L.day.reads, lists / L.day.lists)));
      return { T, text: `분류 ${T}개 × ${s.unit} ${w.stores}곳 × 글 ${w.per}편 = 글 최대 ${posts.toLocaleString("ko-KR")}편`, days,
        why: Math.ceil(posts / L.cycle.reads) >= Math.ceil(lists / L.cycle.lists) ? `한 번 돌 때 글을 ${L.cycle.reads}편까지 읽어요` : `한 번 돌 때 목록·검색 화면을 ${L.cycle.lists}개까지 열어요` };
    }
    const each = Math.max(1, Math.floor(L.cycle.lists / s.srcs)), cyc = Math.ceil(T / each);
    const days = (pd) => Math.max(1, Math.ceil(Math.max(cyc / pd, T * s.srcs / L.day.lists, T * w.per / L.day.reads)));
    return { T, text: `주제 ${T}개, 돌 때마다 주제당 새 글 ${w.per}편까지`, days, why: `한 번 돌 때 주제 ${each}개씩 찾아요` };
  }
  const stepper = (key, label, lim, val, help) => `<div class="ga-stepper"><div><b>${label}</b>${help ? `<small>${help}</small>` : ""}</div>
    <span><button type="button" data-step="${key}:-1" ${val <= lim[0] ? "disabled" : ""} aria-label="${label} 줄이기">−</button><output>${val}</output><button type="button" data-step="${key}:1" ${val >= lim[1] ? "disabled" : ""} aria-label="${label} 늘리기">+</button></span></div>`;
  function wizard() {
    const w = G.w, C = G.cats, L = C.limits, s = w.sector ? secOf(w.sector) : null;
    const step = (n, title, done, body, sum) => `<li class="ga-step ${done ? "done" : ""}"><h2><i>${n}</i>${title}${sum ? `<small>${sum}</small>` : ""}</h2>${body}</li>`;
    let n = 0;
    const out = [];
    // ① 분야
    out.push(step(++n, "분야", !!s, s && !w.pickSector
      ? `<div class="ga-chosen"><span class="ga-glyph ga-s">${svg(SI[s.id], 20, 1.9)}</span><div><b>${esc(s.name)}</b><small>${esc(s.desc)}</small></div>${w.edit ? "" : `<button type="button" class="ga-link" data-wsec="">바꾸기</button>`}</div>`
      : `<div class="ga-secs">${C.sectors.map((x) => `<button type="button" data-wsec="${x.id}" aria-pressed="${w.sector === x.id}"><span class="ga-glyph ga-s">${svg(SI[x.id], 20, 1.9)}</span><b>${esc(x.name)}</b><small>${esc(x.desc)}</small></button>`).join("")}</div>`));
    if (!s) return out;
    // ② 지역(가게·동네 분야만)
    if (s.region) {
      const subs = (C.regions.find((r) => r.sido === w.sido) || { subs: [] }).subs, has = (sub) => w.regions.some((r) => r.sido === w.sido && r.sub === sub);
      out.push(step(++n, "지역", w.regions.length > 0, `
        <div class="ga-sidos" role="group" aria-label="시·도">${C.regions.map((r) => { const k = w.regions.filter((x) => x.sido === r.sido).length;
          return `<button type="button" data-wsido="${r.sido}" aria-pressed="${w.sido === r.sido}">${r.sido}${k ? `<i>${k}</i>` : ""}</button>`; }).join("")}</div>
        <div class="ga-chips"><button type="button" class="all" data-wsub="전체" aria-pressed="${has("전체")}">${w.sido} 전체</button>${subs.map((x) => `<button type="button" data-wsub="${esc(x)}" aria-pressed="${has(x)}">${esc(x)}</button>`).join("")}</div>
        <div class="ga-addrow"><label class="ga-sr" for="gaWCustom">${w.sido} 안 동네·상권 직접 넣기</label><input id="gaWCustom" type="text" maxlength="20" placeholder="${w.sido} 안 동네·상권을 직접 (예: 역 이름, 동 이름)" autocomplete="off" enterkeyhint="done"><button type="button" class="ga-btn" id="gaWAdd">넣기</button></div>
        ${w.regions.length ? `<div class="ga-picked">${w.regions.map((r, i) => `<button type="button" data-wrm="${i}" aria-label="${esc(r.sido)} ${esc(r.sub)} 빼기">${esc(r.sido)} ${esc(r.sub)}<i>×</i></button>`).join("")}</div>${w.regions.length > 3 ? `<p class="ga-note">고른 지역마다 따로 찾아요. 시·도를 통째로 보려면 '전체' 하나만 고르는 편이 훨씬 빨라요.</p>` : ""}` : ""}`,
        w.regions.length ? `${w.regions.length}곳` : "한 곳 이상"));
      if (!w.regions.length) return out;
    }
    // ③ 갈래 → 세부
    const g = s.groups.find((x) => x.id === w.group) || s.groups[0], inG = (gid) => w.picks.filter((p) => p.startsWith(gid + "/")).length, allOn = g.items.every((x) => w.picks.includes(`${g.id}/${x}`));
    out.push(step(++n, "분류", w.picks.length > 0, `
      <div class="ga-groups" role="tablist" aria-label="갈래">${s.groups.map((x) => `<button type="button" role="tab" data-wg="${x.id}" aria-selected="${x.id === g.id}">${esc(x.name)}${inG(x.id) ? `<i>${inG(x.id)}</i>` : ""}</button>`).join("")}</div>
      <div class="ga-chips">${g.items.map((x) => `<button type="button" data-wl="${g.id}/${esc(x)}" aria-pressed="${w.picks.includes(`${g.id}/${x}`)}">${esc(x)}</button>`).join("")}
        <button type="button" class="all" data-wall="${g.id}" aria-pressed="${allOn}">${esc(g.name)} 전부</button></div>
      ${w.picks.length ? `<div class="ga-picked">${w.picks.map((p) => `<button type="button" data-wl="${esc(p)}" aria-label="${esc(p.split("/")[1])} 빼기">${esc(p.split("/")[1])}<i>×</i></button>`).join("")}</div>` : ""}`,
      w.picks.length ? `세부 ${w.picks.length}개` : "세부를 한 개 이상"));
    if (!w.picks.length) return out;
    // ④ 수집량
    const e = estimate(w, s), over = e.T > L.max_targets;
    out.push(step(++n, "수집량", true, `
      ${stepper("per", s.mode === "store" ? `${s.unit}당 글` : "주제당 새 글", L.per, w.per, s.mode === "store" ? `${s.unit} 하나에서 한 번에 찾아 올리는 글 수` : "주제를 돌 때마다 새로 올리는 글 수")}
      ${s.mode === "store" ? stepper("stores", `분류마다 ${s.unit}`, L.stores, w.stores, `지역 × 세부 하나에서 찾는 ${s.unit} 수`) : ""}
      ${stepper("imgs", "글마다 사진", L.imgs, w.imgs, "0이면 글만 보관")}
      <div class="ga-stepper"><div><b>주기</b><small>노트북과 Ego Lite가 켜져 있을 때 돌아요</small></div>
        <span class="ga-every">${L.every.map(([h, t]) => `<button type="button" data-wevery="${h}" aria-pressed="${w.every === h}">${t.replace("하루 ", "").replace("마다", "")}</button>`).join("")}</span></div>
      <p class="ga-est ${over ? "bad" : ""}">${over ? `지역 × 세부가 ${e.T}개예요. 자동수집 하나에 ${L.max_targets}개까지라 줄이거나 나눠 주세요.` : `${e.text}.<br>처음 한 번 다 도는 데 ${L.every.map(([h, t]) => `<span class="${w.every === h ? "on" : ""}">${t} ${e.days(24 / h)}일</span>`).join(", ")}. ${e.why}.`}</p>`));
    out.ok = !over;
    return out;
  }
  function wizView() {
    const w = G.w, steps = wizard();
    return `${head(w.edit ? "자동수집 고치기" : "자동수집 만들기", w.edit ? "" : "차례대로 고르면 그 분류를 돌아가며 모아요")}
      ${!w.edit && plans(G.v).length ? `<a class="ga-back" href="#gather/auto">자동수집 목록으로</a>` : ""}
      <ol class="ga-steps">${steps.join("")}</ol>
      ${steps.ok ? `<div class="ga-acts"><button type="button" class="ga-btn main" id="gaWGo">${w.edit ? "저장" : "자동수집 시작"}</button>
        ${w.edit ? `<button type="button" class="ga-btn" data-wonoff="${w.edit}">${w.on ? "쉬기" : "다시 켜기"}</button><button type="button" class="ga-btn danger" data-del="${w.edit}">지우기</button>` : ""}</div>` : ""}`;
  }
  function planView() {
    const D = G.plan, j = D.job, A = j.auto, [st, sc] = planState(j), store = A.mode === "store";
    const regions = [...new Set(D.targets.map((t) => t.region))];
    const one = (t) => { const ss = t.stores.filter((x) => x.kind === "store"), tp = t.stores.find((x) => x.kind === "topic");
      const sum = !t.found ? (t.note ? esc(t.note) : "아직 찾기 전") : store && ss.length ? `${esc(A.unit)} ${ss.length}곳, 글 ${t.posts}편, 사진 ${t.pics}장` : `글 ${t.posts}편, 사진 ${t.pics}장`;
      return `<details class="ga-target" ${ss.some((x) => x.posts) ? "open" : ""}><summary><b>${esc(store ? t.leaf : t.label)}</b><small>${esc(t.group)}</small><em>${sum}</em></summary>
        ${tp ? `<a class="ga-store" href="#gather/rows?id=${j.id}&tkey=${encodeURIComponent(t.key)}"><span><b>${store ? "가게 구분 없이 모은 글" : "이 주제 글"}</b><small>${tp.searched ? `글 ${tp.posts}편, 본문 ${tp.read}편, 사진 ${tp.pics}장` : "아직 찾기 전"}</small></span>
          ${tp.thumbs.length ? `<span class="ga-thumbs">${tp.thumbs.slice(0, 3).map((f) => `<span data-pic>${pic(j.id, f)}</span>`).join("")}</span>` : ""}</a>` : ""}
        ${ss.map((x) => `<a class="ga-store" href="#gather/rows?id=${j.id}&store=${x.id}"><span><b>${esc(x.name)}</b><small>${[x.cat, x.addr].filter(Boolean).map(esc).join(", ")}</small>
          <small class="ga-state">${x.searched ? (x.posts ? `글 ${x.posts}편, 본문 ${x.read}편, 사진 ${x.pics}장` : "맞는 글을 못 찾았어요") : "글 찾기 전"}</small></span>
          ${x.thumbs.length ? `<span class="ga-thumbs">${x.thumbs.slice(0, 3).map((f) => `<span data-pic>${pic(j.id, f)}</span>`).join("")}</span>` : ""}</a>`).join("")}
        ${!tp && !ss.length && t.found ? `<p class="ga-note">찾은 ${esc(A.unit)}이 없어요.</p>` : ""}</details>`; };
    return `<a class="ga-back" href="#gather/auto">자동수집 목록으로</a>
      <section class="ga-jhead"><div class="ga-jt"><span class="ga-glyph ga-s">${svg(SI[A.sector] || IC.auto, 20, 1.9)}</span>
        <div><h2>${esc(j.name)}</h2><p>${esc(A.sector_name)}, ${esc(A.every)}${j.last ? `, 마지막 ${esc(when(j.last.ts))}` : ""}</p></div></div>
        <div class="ga-nums"><div><b>${A.targets}</b><small>분류</small></div>${store ? `<div><b>${A.stores}</b><small>${esc(A.unit)}</small></div>` : ""}<div><b>${A.posts.toLocaleString("ko-KR")}</b><small>글</small></div><div><b>${A.pics.toLocaleString("ko-KR")}</b><small>사진</small></div></div>
        ${st ? `<p class="ga-last ${sc}">${st}</p>` : ""}
        <div class="ga-acts"><button type="button" class="ga-btn main" data-run="${j.id}" ${j.running ? "disabled" : ""}>지금 한 바퀴</button><a class="ga-btn" href="#gather/rows?id=${j.id}">글·사진 보기</a><a class="ga-btn" href="#gather/auto?edit=${j.id}">설정</a></div>
        ${j.last && j.last.msg ? `<p class="ga-jmsg ${j.last.state === "ok" ? "" : (STATE[j.last.state] || ["", ""])[1]}">${esc(j.last.msg)}</p>` : ""}
      </section>
      ${regions.map((r) => `<section class="ga-sec">${r ? `<div class="ga-sh"><h2>${esc(r)}</h2></div>` : ""}${D.targets.filter((t) => t.region === r).map(one).join("")}</section>`).join("")}`;
  }

  // 속도·멈춤 기록: 날마다 읽은 글 수와, 사람 확인 화면이 뜬 시점(그날 몇 편째·그 바퀴 몇 번째)
  function logChart(L) {
    const D = L.days, cap = L.caps.reads, W = 400, H = 156, pl = 30, pr = 8, pt = 20, pb = 22, n = D.length;
    const top = Math.max(cap, ...D.map((d) => d.reads)), bw = (W - pl - pr) / n, y = (v) => pt + (1 - v / top) * (H - pt - pb), base = H - pb;
    const best = D.reduce((m, d) => (d.reads > m.reads ? d : m), D[0]), sel = G.logDay || D[n - 1].day;
    const bar = (d, i) => { const x = pl + i * bw + 1, w = bw - 2, h = Math.max(d.reads ? 2 : 0, base - y(d.reads)), r = Math.min(4, w / 2, h);
      const label = `${Number(d.day.slice(5, 7))}월 ${Number(d.day.slice(8))}일: 글 ${d.reads}편, 화면 ${d.lists}개${d.walls ? `, 사람 확인 화면 ${d.walls}번` : ""}`;
      return `<g class="ga-bar ${d.day === sel ? "on" : ""}" data-logday="${d.day}" role="button" tabindex="0" aria-label="${label}"><title>${label}</title>
        <rect x="${(pl + i * bw).toFixed(1)}" y="${pt - 14}" width="${bw.toFixed(1)}" height="${H - pt + 14}" fill="transparent"/>
        ${h ? `<path d="M${x.toFixed(1)},${base} v${-(h - r).toFixed(1)} q0,${-r} ${r},${-r} h${(w - 2 * r).toFixed(1)} q${r},0 ${r},${r} v${(h - r).toFixed(1)} z" class="v"/>` : `<rect x="${x.toFixed(1)}" y="${base - 1}" width="${w.toFixed(1)}" height="1" class="z"/>`}
        ${d.walls ? `<path d="M${(x + w / 2).toFixed(1)},${(y(d.reads) - 13).toFixed(1)} l5,9 h-10 z" class="w"/>` : ""}
        ${(d === best && d.reads) || (i === n - 1 && d.reads) ? `<text x="${(x + w / 2).toFixed(1)}" y="${(y(d.reads) - (d.walls ? 17 : 5)).toFixed(1)}" text-anchor="middle" class="val">${d.reads}</text>` : ""}</g>`; };
    const xl = (i, t) => `<text x="${(pl + i * bw + bw / 2).toFixed(1)}" y="${H - 6}" text-anchor="middle">${t}</text>`;
    const md = (d) => `${Number(d.day.slice(5, 7))}.${Number(d.day.slice(8))}`;
    const s = D.find((d) => d.day === sel) || D[n - 1];
    return `<figure class="ga-logchart"><figcaption><b>최근 ${n}일 동안 하루에 읽은 글</b></figcaption>
      <svg viewBox="0 0 ${W} ${H}" role="group" aria-label="날마다 읽은 글 수 막대그래프">
        <line x1="${pl}" x2="${W - pr}" y1="${base}" y2="${base}" class="ax"/><line x1="${pl}" x2="${W - pr}" y1="${y(cap)}" y2="${y(cap)}" class="cap"/>
        <text x="${pl - 5}" y="${base + 3}" text-anchor="end">0</text><text x="${pl - 5}" y="${y(cap) + 3}" text-anchor="end">${cap}</text>
        ${D.map(bar).join("")}${xl(0, md(D[0]))}${xl(Math.floor(n / 2), md(D[Math.floor(n / 2)]))}${xl(n - 1, "오늘")}</svg>
      <p class="ga-key"><span><i class="k1"></i>읽은 글</span><span><i class="k2"></i>사람 확인 화면이 뜬 날</span><span><i class="k3"></i>하루 몫 ${cap}편</span></p>
      <p class="ga-daysel"><b>${Number(s.day.slice(5, 7))}월 ${Number(s.day.slice(8))}일</b> 글 ${s.reads}편, 목록·검색 화면 ${s.lists}개, ${s.runs}바퀴${s.walls ? `, 사람 확인 화면 ${s.walls}번` : ""}</p>
      <details class="ga-log"><summary>표로 보기</summary><ul>${D.slice().reverse().map((d) => `<li><time>${d.day.slice(5).replace("-", ".")}</time><span>${d.runs}바퀴</span><b class="${d.walls ? "bad" : ""}">글 ${d.reads}편, 화면 ${d.lists}개${d.walls ? `, 멈춤 ${d.walls}번` : ""}</b></li>`).join("")}</ul></details></figure>`;
  }
  function logView() {
    const L = G.log, S = L.summary, C = L.caps;
    const sum = !S.n
      ? `<p><b>아직 네이버의 사람 확인 화면이 뜬 적이 없어요.</b></p>${S.clean_days ? `<p>멈춤 없이 가장 많이 읽은 날은 글 ${S.clean_max}편이에요.</p>` : `<p>자동수집이 돌기 시작하면 여기에 쌓여요.</p>`}`
      : `<p><b>사람 확인 화면이 ${S.n}번 떴어요.</b> 뜬 시점은 그날 평균 글 ${S.avg_reads}편·화면 ${S.avg_lists}개째였고, 가장 빨랐을 때는 글 ${S.min_reads}편·화면 ${S.min_lists}개째였어요.</p>
         <p>${Object.entries(S.by_stage).map(([k, v]) => `${esc(k)} 때 ${v}번`).join(", ")}.${S.clean_days ? ` 멈춤 없이 지나간 날 가운데 가장 많이 읽은 날은 ${S.clean_max}편이에요.` : ""}</p>`;
    return `<a class="ga-back" href="#gather/auto">자동수집 목록으로</a>
      ${head("속도·멈춤 기록", "얼마나 읽었을 때 사람 확인 화면이 뜨는지 봐요")}
      <div class="ga-day2">${meter("오늘 글", L.today.reads, C.reads, `${L.today.reads}/${C.reads}편`)}${meter("오늘 화면", L.today.lists, C.lists, `${L.today.lists}/${C.lists}개`)}</div>
      <section class="ga-sumbox ${S.n ? "hit" : ""}">${sum}</section>
      ${logChart(L)}
      <section class="ga-sec"><div class="ga-sh"><h2>멈춘 기록</h2></div>
        ${L.walls.length ? `<ol class="ga-walls">${L.walls.map((w) => `<li class="${w.held ? "" : "soft"}"><div><time>${esc(when(w.ts))}</time><b>${esc(w.stage)}</b><span>${esc(w.host)}</span></div>
          <p>${w.held ? `그날 글 <b>${w.day_reads}</b>편·화면 <b>${w.day_lists}</b>개를 연 뒤였고, 그 바퀴에서는 글 ${w.cyc_reads}편·화면 ${w.cyc_lists}개째였어요. ${C.hold_h}시간 쉬었어요.`
            : `네이버가 아닌 사이트의 자체 확인 화면이에요. 그 글만 건너뛰고 계속 모았어요.`}</p><small>${esc(w.job)}</small></li>`).join("")}</ol>`
          : `<p class="ga-note">기록이 없어요. 사람 확인 화면이 뜨면 그때까지 연 글·화면 수와 함께 여기에 남아요.</p>`}</section>
      <p class="ga-foot">한 바퀴에 글 ${C.cycle_reads}편·화면 ${C.cycle_lists}개, 하루에 글 ${C.reads}편·화면 ${C.lists}개까지 열어요. 기록을 보고 몫을 올리거나 내리고 싶으면 대화창에서 말해 주세요.</p>`;
  }
  const autoView = (v) => (G.av === "wiz" ? wizView() : G.av === "plan" && G.plan ? planView() : G.av === "log" && G.log ? logView() : autoList(v));

  async function autoClick(e) {
    const t = (sel) => e.target.closest(sel), w = G.w;
    let x;
    if (G.av === "log") { const b = t("[data-logday]"); if (!b) return false; G.logDay = b.dataset.logday; const y0 = window.scrollY; draw(); window.scrollTo(0, y0); return true; }
    if (G.av !== "wiz" || !w) return false;
    if ((x = t("[data-wsec]"))) { const id = x.dataset.wsec;
      if (!id) { w.pickSector = true; } else { if (id !== w.sector) { w.picks = []; w.group = secOf(id).groups[0].id; } w.sector = id; w.pickSector = false; } }
    else if ((x = t("[data-wsido]"))) w.sido = x.dataset.wsido;
    else if ((x = t("[data-wsub]"))) { const sub = x.dataset.wsub, i = w.regions.findIndex((r) => r.sido === w.sido && r.sub === sub);
      if (i >= 0) w.regions.splice(i, 1);
      else { w.regions = w.regions.filter((r) => r.sido !== w.sido || (sub !== "전체" && r.sub !== "전체")); w.regions.push({ sido: w.sido, sub }); } }   // '전체'와 그 시·도의 동·구는 함께 두지 않는다
    else if (t("#gaWAdd")) { const v = ($("#gaWCustom").value || "").trim(); if (!v) return true; if (!w.regions.some((r) => r.sido === w.sido && r.sub === v)) w.regions.push({ sido: w.sido, sub: v }); }
    else if ((x = t("[data-wrm]"))) w.regions.splice(Number(x.dataset.wrm), 1);
    else if ((x = t("[data-wg]"))) w.group = x.dataset.wg;
    else if ((x = t("[data-wl]"))) { const k = x.dataset.wl, i = w.picks.indexOf(k); if (i >= 0) w.picks.splice(i, 1); else w.picks.push(k); }
    else if ((x = t("[data-wall]"))) { const g = secOf(w.sector).groups.find((y) => y.id === x.dataset.wall), keys = g.items.map((y) => `${g.id}/${y}`), all = keys.every((k) => w.picks.includes(k));
      w.picks = w.picks.filter((k) => !keys.includes(k)); if (!all) w.picks.push(...keys); }
    else if ((x = t("[data-step]"))) { const [k, d] = x.dataset.step.split(":"), lim = G.cats.limits[k]; w[k] = Math.min(lim[1], Math.max(lim[0], w[k] + Number(d))); }
    else if ((x = t("[data-wevery]"))) w.every = Number(x.dataset.wevery);
    else if ((x = t("[data-wonoff]"))) { G.v = await api("PUT", `/api/gather/job/${w.edit}`, { on: !w.on }); w.on = !w.on; toast(w.on ? "다시 켰어요" : "쉬어요"); }
    else if (t("#gaWGo")) {
      const body = { kind: "auto", cfg: { sector: w.sector, picks: w.picks, regions: w.regions, per: w.per, stores: w.stores, imgs: w.imgs, every: w.every } };
      if (w.edit) { G.v = await api("PUT", `/api/gather/job/${w.edit}`, body); toast("저장했어요"); const id = w.edit; G.w = null; location.hash = `#gather/auto?id=${id}`; return true; }
      const r = await api("POST", "/api/gather/job", body);
      G.v = r.view; G.w = null;
      try { G.v = await api("POST", `/api/gather/job/${r.id}/run`); toast("만들었어요. 첫 바퀴를 돌기 시작했어요"); } catch (err) { toast(`만들었어요. ${err.message}`, true); }
      location.hash = `#gather/auto?id=${r.id}`; return true;
    }
    else return false;
    const y = window.scrollY; draw(); window.scrollTo(0, y);
    return true;
  }

  // ---------- 로그(v6.51): 모으기 한 번 한 번과 수집을 만들고·고치고·지운 일. 자동/직접을 나눠 본다 ----------
  const logGet = (before) => GET(`/api/gather/log?who=${(G.lf || {}).who || ""}${(G.lf || {}).bad ? "&bad=1" : ""}${before ? `&before=${encodeURIComponent(before)}` : ""}`);
  const STAT_KO = { opened: "연 글", lists: "연 목록 화면", stores: "찾은 곳", posts: "새 글", read: "본문 보관", pics: "사진 보관", walls: "사람 확인 화면", min: "가장 싼 값", med: "가운데 값", max: "가장 비싼 값", n: "값 개수" };
  function histView() {
    const L = G.lg || { rows: [], today: {} }, T = L.today || {}, f = G.lf || {};
    const ST = { ok: ["모음", ""], empty: ["맞는 항목 없음", "warn"], wall: ["사람 확인 화면에 막힘", "bad"], fail: ["실패", "bad"] };
    const days = [];
    for (const r of L.rows) { const d = r.ts.slice(0, 10); if (!days.length || days[days.length - 1][0] !== d) days.push([d, []]); days[days.length - 1][1].push(r); }
    const title = (r) => (r.type === "event" ? r.act : r.state === "ok" ? (r.new ? `새 항목 ${r.new}건` : `${r.n}건 확인, 새 항목 없음`) : ST[r.state] ? ST[r.state][0] : r.state);
    const row = (r) => `<li class="ga-lg ${r.state === "fail" || r.state === "wall" ? "bad" : r.state === "empty" ? "warn" : ""}"><details><summary><time>${r.ts.slice(11, 16)}</time><span class="ga-lg-who ${r.auto ? "auto" : "me"}">${r.auto ? "자동" : "직접"}</span>
        <span class="ga-lg-t"><b>${esc(title(r))}</b><small>${esc(r.job || "")}</small></span></summary>
        <dl class="ga-lg-d"><dt>한 일</dt><dd>${esc(r.act)}</dd><dt>누가</dt><dd>${r.auto ? "앱이 정해 둔 시각에 알아서" : "화면에서 직접 누름"}</dd><dt>시각</dt><dd>${esc(r.ts.replace("T", " "))}</dd>
          ${r.job ? `<dt>수집</dt><dd>${r.job_id && r.type === "run" ? `<a href="#gather/rows?id=${r.job_id}">${esc(r.job)}</a>` : esc(r.job)}</dd>` : ""}
          ${r.type === "run" ? `<dt>결과</dt><dd>${esc(ST[r.state] ? ST[r.state][0] : r.state)} · 확인 ${r.n}건 · 새 항목 ${r.new}건</dd>` : ""}
          ${r.ms ? `<dt>걸린 시간</dt><dd>${span(r.ms)}</dd>` : ""}
          ${r.msg ? `<dt>내용</dt><dd>${esc(r.msg)}</dd>` : ""}
          ${Object.entries(r.stat || {}).filter(([k, v]) => STAT_KO[k] && typeof v === "number" && v).map(([k, v]) => `<dt>${STAT_KO[k]}</dt><dd>${Number(v).toLocaleString("ko-KR")}</dd>`).join("")}</dl></details></li>`;
    const chip = (v, label) => `<button type="button" data-lgwho="${v}" aria-pressed="${(f.who || "") === v}">${label}</button>`;
    return `${head("로그", "모은 기록을 자동과 직접으로 나눠 봐요")}
      <section class="ga-lg-sum" aria-label="오늘 모은 기록"><div><small>오늘 자동</small><b>${T.auto || 0}</b></div><div><small>오늘 직접</small><b>${T.me || 0}</b></div><div><small>새 항목</small><b>${T.new || 0}</b></div><div class="${T.bad ? "bad" : ""}"><small>안 된 일</small><b>${T.bad || 0}</b></div></section>
      <div class="ga-seg two ga-lg-seg" role="group" aria-label="누가 했는지">${chip("", "전체")}${chip("auto", "자동")}${chip("me", "직접")}</div>
      <div class="ga-tools ga-lg-tools"><button type="button" class="ga-tog" data-lgbad aria-pressed="${!!f.bad}">안 된 것만</button></div>
      ${days.length ? days.map(([d, rs]) => `<section class="ga-lg-day"><h2>${Number(d.slice(5, 7))}월 ${Number(d.slice(8, 10))}일 <small>${rs.length}건</small></h2><ul>${rs.map(row).join("")}</ul></section>`).join("")
        : `<section class="ga-empty"><h2>${f.bad || f.who ? "고른 조건에 맞는 기록이 없어요" : "아직 기록이 없어요"}</h2><p>${f.bad ? "안 된 일이 없었어요." : f.who ? "거르기를 풀어 보세요." : "모으기를 한 번 돌리면 여기에 쌓여요."}</p></section>`}
      ${L.more ? `<button type="button" class="ga-btn" data-lgmore="${esc(L.rows[L.rows.length - 1].ts)}">더 보기</button>` : ""}
      <p class="ga-note ga-lg-foot">줄을 누르면 세부가 열려요. 수집을 만들고·고치고·지운 일은 이 버전부터 적혀요.</p>`;
  }

  function draw() {
    const host = $("#gaApp");
    if (!host || !G.v) return;
    const keep = document.activeElement && document.activeElement.id === "gaQ" ? document.activeElement.selectionStart : null;
    host.innerHTML = ({ home, rows: rowsView, new: formView, read: readView, auto: autoView, log: histView }[G.sub] || home)(G.v);
    pics(host);
    if (keep != null && $("#gaQ")) { $("#gaQ").focus(); $("#gaQ").setSelectionRange(keep, keep); }
    const cur = $(".ga-pick [aria-current]", host), nav = $(".ga-pick", host);          // 고른 수집이 가려져 있으면 보이는 곳으로
    if (cur && nav) nav.scrollLeft = cur.offsetLeft - (nav.clientWidth - cur.offsetWidth) / 2;
  }
  async function loadRows() {
    if (!G.job) { G.rows = null; return; }
    const my = ++G.ask;
    const r = await GET(`/api/gather/job/${G.job}/rows?q=${encodeURIComponent(G.q)}&sort=${encodeURIComponent(G.sort)}${G.onlyNew ? "&new=1" : ""}${G.store ? `&store=${G.store}` : ""}${G.tkey ? `&tkey=${encodeURIComponent(G.tkey)}` : ""}`);
    if (my === G.ask) G.rows = r;
  }
  // 모으는 중이면 4초마다 다시 본다(끝나면 멈춤). 글을 넣는 중(새 수집 화면)에는 다시 그리지 않는다
  function watch() {
    clearTimeout(G.timer);
    if (!G.v || !(G.v.jobs.some((j) => j.running) || (G.v.wc && G.v.wc.busy))) return;
    G.timer = setTimeout(async () => {
      if (!$("#gaApp")) return;
      try {
        const was = G.v.jobs.filter((j) => j.running).map((j) => j.id);
        G.v = await GET("/api/gather");
        for (const j of G.v.jobs) { if (!was.includes(j.id) || j.running || !j.last) continue;          // 방금 끝난 수집을 알려 준다
          const L = j.last; toast(L.state === "ok" ? `${j.name}: ${L.new_n ? `새 항목 ${L.new_n}건을 모았어요` : "다 봤어요. 새 항목은 없어요"}` : `${j.name}: ${(STATE[L.state] || [L.state])[0]}`, L.state !== "ok" && L.state !== "empty"); }
        if (G.sub === "log") G.lg = await logGet();
        if (G.sub === "rows" && !G.v.jobs.some((j) => j.id === G.job && j.running) && !(G.rows && G.rows.job.kind === "wc" && G.v.wc.busy)) await loadRows();
        else if (G.sub === "rows" && G.rows) G.rows.job = G.v.jobs.find((j) => j.id === G.job) || G.rows.job;
        if (G.sub === "auto" && G.av === "plan" && G.plan) G.plan = await GET(`/api/gather/job/${G.plan.job.id}/auto`);
        if (G.sub !== "new" && G.sub !== "read" && !(G.sub === "auto" && G.av === "wiz")) draw();
      } catch (e) { /* 다음에 다시 */ }
      watch();
    }, 4000);
  }
  async function reload() {
    G.v = await GET("/api/gather");
    if (G.sub === "rows") {
      if (!G.v.jobs.some((j) => j.id === G.job)) G.job = G.v.jobs.length ? G.v.jobs[0].id : null;
      await loadRows();
    }
    draw(); watch();
  }

  function readForm(el, kind) {
    const fd = new FormData(el), g = (k) => String(fd.get(k) || "").trim();
    const cfg = { query: g("query"), urls: g("urls"), must: g("must"), skip: g("skip") };
    if (kind === "price") Object.assign(cfg, { sites: fd.getAll("sites"), min: g("min"), max: g("max") });
    if (kind === "topic") Object.assign(cfg, { from: fd.getAll("from"), per: g("per"), imgs: g("imgs") });
    if (kind === "page") Object.assign(cfg, { item: g("item"), fields: g("fields").split("\n").map((ln) => ln.split("|").map((x) => x.trim())).filter((p) => p[0]).map(([name, sel, attr]) => ({ name, sel: sel || "", attr: attr || "" })) });
    return { kind, name: g("name"), cfg, sched: { mode: g("mode") || "off", time: g("time") || "07:30", dow: Number(g("dow") || 0) } };
  }

  async function onClick(e) {
    const t = (sel) => e.target.closest(sel);
    let x;
    if ((x = t("[data-lgwho]"))) { G.lf = { ...(G.lf || {}), who: x.dataset.lgwho }; G.lg = await logGet(); return draw(); }
    if (t("[data-lgbad]")) { G.lf = { ...(G.lf || {}), bad: !(G.lf || {}).bad }; G.lg = await logGet(); return draw(); }
    if ((x = t("[data-hide]"))) {
      const jid = Number(x.dataset.job) || G.job, rid = Number(x.dataset.hide);
      x.disabled = true;
      await api("POST", `/api/gather/job/${jid}/row/${rid}/hide`, { on: true });
      toast("뺐어요. 결과 아래에서 되돌릴 수 있어요");
      if (x.dataset.back) { const nx = G.art && (G.art._next || G.art._prev); location.hash = nx ? `#gather/read?id=${jid}&row=${nx}` : `#gather/rows?id=${jid}`; return; }
      const y = window.scrollY; await loadRows(); draw(); window.scrollTo(0, y); return;
    }
    if ((x = t("[data-unhide]"))) { const r = await api("POST", `/api/gather/job/${x.dataset.unhide}/unhide`, {}); toast(`${r.n}개를 되돌렸어요`); await loadRows(); return draw(); }
    if (t("[data-copy]")) { const d = G.art; if (!d || !d.body) return toast("복사할 본문이 없어요", true);
      try { await navigator.clipboard.writeText(`${d.title}\n${d.link}\n\n${d.body}`); toast("제목·주소·본문을 복사했어요"); } catch (err) { toast("복사하지 못했어요. 화면에서 길게 눌러 복사해 주세요", true); } return; }
    if ((x = t("[data-dup]"))) { x.disabled = true; const r = await api("POST", `/api/gather/job/${x.dataset.dup}/copy`, {}); G.v = r.view; toast("하나 더 만들었어요. 고친 뒤 저장해 주세요"); location.hash = `#gather/new?id=${r.id}`; return; }
    if ((x = t("[data-lgmore]"))) { const m = await logGet(x.dataset.lgmore); G.lg = { ...m, rows: [...G.lg.rows, ...m.rows] }; return draw(); }
    if (G.sub === "auto" && !t("[data-del]") && await autoClick(e)) return;
    if ((x = t("[data-run]"))) {
      x.disabled = true;
      const isWc = (G.v.jobs.find((j) => j.id === Number(x.dataset.run)) || {}).kind === "wc";
      try { G.v = await api("POST", `/api/gather/job/${x.dataset.run}/run`); toast(isWc ? "웹수집기에서 새 결과를 받아 오는 중이에요" : "노트북의 Ego Lite가 모으기 시작했어요"); }
      catch (err) { x.disabled = false; throw err; }
      if (G.rows && G.rows.job.id === Number(x.dataset.run)) G.rows.job = G.v.jobs.find((j) => j.id === G.rows.job.id) || G.rows.job;
      if (G.plan && G.plan.job.id === Number(x.dataset.run)) G.plan.job = G.v.jobs.find((j) => j.id === G.plan.job.id) || G.plan.job;
      draw(); return watch();
    }
    if ((x = t("[data-sort]"))) { const k = x.dataset.sort; G.sort = G.sort === k ? `-${k}` : G.sort === `-${k}` ? "" : k; await loadRows(); return draw(); }
    if ((x = t("[data-mode]"))) { G.mode = x.dataset.mode; return draw(); }
    if (t("[data-new]")) { G.onlyNew = !G.onlyNew; await loadRows(); return draw(); }
    if ((x = t("[data-xlsx]"))) {
      x.disabled = true;
      try { const blob = await apiBlob(`/api/gather/job/${x.dataset.xlsx}/xlsx`, { q: G.q, new: G.onlyNew, sort: G.sort, store: G.store, tkey: G.tkey });
        const d = new Date(), name = `${G.rows.job.name.replace(/[\\/:*?"<>|]+/g, " ").trim() || "수집"} ${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, "0")}${String(d.getDate()).padStart(2, "0")}.xlsx`;
        await bkSave(blob, name); }
      finally { x.disabled = false; }
      return;
    }
    if ((x = t("[data-wcfile]"))) {
      const blob = await apiBlob(`/api/gather/job/${G.rows.job.id}/row/${x.dataset.row}/file`, { p: x.dataset.wcfile });
      return bkSave(blob, x.dataset.wcfile.split("/").pop());
    }
    if (t("[data-wcsync]")) { await api("POST", "/api/gather/wc/sync"); toast("웹수집기에서 받아 오는 중이에요"); await reload(); return; }
    if (t("[data-wcoff]")) { await api("POST", "/api/gather/wc/off"); toast("웹수집기 연결을 껐어요. 받아 둔 결과는 그대로예요"); await reload(); return; }
    if ((x = t("[data-wcdel]"))) {
      if (x.dataset.sure !== "1") { x.dataset.sure = "1"; x.textContent = "받아 둔 결과를 지워요. 한 번 더 누르기"; return; }
      G.v = await api("DELETE", `/api/gather/job/${x.dataset.wcdel}`); G.rows = null; G.job = null; toast("뺐어요. 웹수집기의 수집과 결과는 그대로예요"); location.hash = "#gather/home"; return;
    }
    if ((x = t("[data-kind]"))) { G.kind = x.dataset.kind; return draw(); }
    if ((x = t("[data-onoff]"))) { G.v = await api("PUT", `/api/gather/job/${x.dataset.onoff}`, { on: !G.edit.on }); G.edit = G.v.jobs.find((j) => j.id === G.edit.id); toast(G.edit.on ? "자동 실행을 다시 켰어요" : "자동 실행을 쉬어요"); return draw(); }
    if ((x = t("[data-del]"))) {
      if (x.dataset.sure !== "1") { x.dataset.sure = "1"; x.textContent = "모은 결과까지 지워요. 한 번 더 누르기"; return; }
      G.v = await api("DELETE", `/api/gather/job/${x.dataset.del}`); const wasAuto = G.sub === "auto"; G.edit = null; G.rows = null; G.job = null; G.w = null; G.plan = null; toast("수집을 지웠어요"); location.hash = wasAuto ? "#gather/auto" : "#gather/home";
    }
  }
  function onChange(e) {
    if (e.target.id === "gaPsort") { G.psort = e.target.value; return draw(); }
    if (e.target.name !== "mode") return;
    const m = e.target.value;
    $("#gaWhen").hidden = m === "off"; $("#gaDow").hidden = m !== "weekly";
  }
  let qTimer = null;
  function onInput(e) {
    if (e.target.id !== "gaQ") return;
    clearTimeout(qTimer);
    if (G.sub === "home") {          // 수집함: 모은 것 전체에서 찾기
      G.fq = e.target.value; const q = G.fq.trim();
      if (q.length < 2) { G.find = null; return draw(); }
      qTimer = setTimeout(() => { GET(`/api/gather/find?q=${encodeURIComponent(q)}`).then((r) => { if (G.fq.trim() === r.q) { G.find = r; draw(); } }).catch(() => {}); }, 320);
      return draw();
    }
    G.q = e.target.value;
    qTimer = setTimeout(() => { loadRows().then(draw).catch(() => {}); }, 280);
  }
  async function onSubmit(e) {
    if (e.target.id === "gaWcForm") {
      e.preventDefault();
      const fd = new FormData(e.target), b = e.target.querySelector("button[type=submit]");
      b.disabled = true;
      try { await api("POST", "/api/gather/wc", { url: fd.get("url"), token: fd.get("token") }); toast("웹수집기와 연결했어요. 결과를 받아 오는 중이에요"); await reload(); }
      finally { b.disabled = false; }
      return;
    }
    if (e.target.id !== "gaForm") return;
    e.preventDefault();
    const E = G.edit, d = readForm(e.target, E ? E.kind : G.kind);
    if (E) { G.v = await api("PUT", `/api/gather/job/${E.id}`, d); toast("저장했어요"); location.hash = `#gather/rows?id=${E.id}`; return; }
    const r = await api("POST", "/api/gather/job", d);
    G.v = r.view;
    try { G.v = await api("POST", `/api/gather/job/${r.id}/run`); toast("만들었어요. 노트북의 Ego Lite가 모으기 시작했어요"); }
    catch (err) { toast(`만들었어요. ${err.message}`, true); }
    location.hash = `#gather/rows?id=${r.id}`;
  }

  pages.gather = {
    async mount(h) {
      G.sub = ["home", "rows", "new", "read", "auto", "log"].includes(h.sub) ? h.sub : "home";
      setTop("수집", {});
      const id = Number(h.params.get("id")) || null;
      if (G.sub === "rows") { if (id && id !== G.job) { G.q = ""; G.onlyNew = false; G.sort = ""; G.rows = null; } G.job = id || G.job;
        G.store = Number(h.params.get("store")) || null; G.tkey = h.params.get("tkey") || null; }
      if (G.sub === "new" && h.params.get("kind")) G.kind = h.params.get("kind");
      view.innerHTML = `<div class="ga-app" id="gaApp"><p class="ga-note">불러오는 중…</p></div>`;
      const host = $("#gaApp"), safe = (fn) => (e) => { Promise.resolve(fn(e)).catch((err) => { if (!err.shown) toast(err.message, true); }); };
      host.addEventListener("click", safe(onClick));
      host.addEventListener("change", onChange);
      host.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && e.target.matches && e.target.matches("[data-logday]")) { e.preventDefault(); e.target.dispatchEvent(new MouseEvent("click", { bubbles: true })); } });
      host.addEventListener("input", onInput);
      host.addEventListener("submit", safe(onSubmit));
      if (G.sub === "read") { G.art = null; G.v = G.v || { jobs: [] }; draw(); G.art = await GET(`/api/gather/job/${id}/row/${Number(h.params.get("row"))}`); window.scrollTo(0, 0); return draw(); }
      G.v = await GET("/api/gather");
      if (G.sub === "auto") { await autoMount(h); draw(); return watch(); }
      if (G.sub === "log") G.lg = await logGet();
      G.edit = G.sub === "new" && id ? G.v.jobs.find((j) => j.id === id) || null : null;
      if (G.sub === "rows") { if (!G.v.jobs.some((j) => j.id === G.job)) G.job = G.v.jobs.length ? G.v.jobs[0].id : null; await loadRows(); }
      draw(); watch();
    },
  };
})();
