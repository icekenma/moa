"use strict";
/* 수집 앱(우석World): 노트북의 Ego Lite 브라우저로 원하는 정보를 모아 표로 본다. 화면만 여기 있고, 모으기·거르기·엑셀은 서버(moa/gather.py)가 한다.
   읽기만 하는 기능이다(주소를 열어 보이는 글자·링크를 읽음). 클래스 접두사 ga-. */
(function () {
  const IC = {
    box: '<path d="M4 8l8-4 8 4-8 4-8-4z"/><path d="M4 8v8l8 4 8-4V8"/><path d="M12 12v8"/>',
    rows: '<path d="M4 6h16M4 12h16M4 18h16"/><path d="M9 6v12"/>',
    add: '<circle cx="12" cy="12" r="8.5"/><path d="M12 8v8M8 12h8"/>',
  };
  const svg = (p, s = 20, w = 2) => `<svg width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${p}</svg>`;
  const GLOBE = svg('<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.8 3 2.8 15 0 18M12 3c-2.8 3-2.8 15 0 18"/>', 20, 1.8);
  // 갈래 그림: 직접 지정(과녁) · 뉴스(접힌 신문) · 후기(말풍선) · 가격(가격표)
  const KI = {
    topic: '<path d="M4 5h9v14H4z"/><path d="M7 9h3M7 12h3"/><rect x="13" y="9" width="7" height="10" rx="1"/><path d="M13 16l2.5-2.5L20 18"/>',
    page: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/>',
    news: '<path d="M5 5h11v14H7a2 2 0 0 1-2-2z"/><path d="M16 9h3v8a2 2 0 0 1-2 2"/><path d="M8 9h5M8 13h5"/>',
    reviews: '<path d="M4 6h16v10H11l-4 4v-4H4z"/><path d="M8 10h8M8 13h5"/>',
    price: '<path d="M4 4h8l8 8-8 8-8-8z"/><circle cx="9" cy="9" r="1.4"/>',
  };

  addApp({
    id: "gather", name: "수집", desc: "Ego Lite로 정보 모으기", home: "#gather", secs: ["gather"],
    tabs: [["gather/home", "수집함", IC.box], ["gather/rows", "결과", IC.rows], ["gather/new", "새 수집", IC.add]],
    skin: { meta: "#EDF0F7", vars: { "--deep": "#0F1A3D", "--deep2": "#1B2A5C", "--bg": "#EDF0F7", "--hl": "#FF4F74", "--solid": "#0F1A3D",
      "--on-deep": "#E8ECF8", "--on-deep2": "#A9B3D6", "--on-deep-strong": "#FFFFFF", "--sub-bg": "rgba(255,255,255,.08)" } },
    tile: { bg: "linear-gradient(160deg,#2747E0 0%,#0F1A3D 78%)", ink: "#FFFFFF", sub: "#C9D2F5", accent: "#FF8FA6" },
    live: (d) => (!d ? [] : !d.jobs ? ["모을 것을 하나 만들어 보세요"] : [d.running ? "지금 모으는 중" : d.new ? `오늘 새 항목 ${d.new}건` : d.runs ? "오늘 새 항목 없음" : "오늘은 아직 안 모았어요",
      `수집 ${d.jobs}개${d.auto ? ` · 자동 ${d.auto}개` : ""}`]),
    art: () => `<svg viewBox="0 0 120 120" fill="none" aria-hidden="true"><path d="M22 34h76l-9 58H31z" stroke="#fff" stroke-width="5" stroke-linejoin="round"/>
      <path d="M40 34c0-11 9-20 20-20s20 9 20 20" stroke="#fff" stroke-width="5"/><path d="M44 54h32M46 68h28M48 82h24" stroke="currentColor" stroke-width="6" stroke-linecap="round"/></svg>`,
  });

  const G = { v: null, sub: "home", job: null, rows: null, q: "", onlyNew: false, sort: "", kind: "topic", edit: null, timer: null, ask: 0, mode: "posts", art: null };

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
  const STATE = { ok: ["", ""], empty: ["맞는 항목 없음", "warn"], wall: ["사람 확인 필요", "bad"], fail: ["실패", "bad"] };

  function egoStrip(e) {
    if (!e || e.ready) return "";
    if (e.ready == null) return `<p class="ga-strip">노트북의 Ego Lite를 확인하는 중이에요</p>`;
    return `<div class="ga-strip bad"><b>${e.installed ? "노트북의 Ego Lite가 꺼져 있어요" : "노트북에 Ego Lite가 없어요"}</b>
      <span>${e.installed ? "켜 두면 정해 둔 시각에 알아서 모으고, '지금 모으기'도 눌러져요." : "lite.ego.app에서 받아 설치하고 첫 실행 안내를 마치면 여기서 바로 쓸 수 있어요."}</span></div>`;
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
    const lastTxt = j.running ? "지금 모으는 중…" : !L ? "아직 안 모았어요" : L.state === "ok" ? `${when(L.ts)} · ${L.n}건${L.new_n ? "" : " · 새 항목 없음"}` : `${when(L.ts)} · ${sl}`;
    return `<li class="ga-job ${j.on ? "" : "off"}" data-job="${j.id}">
      <a class="ga-jmain" href="#gather/rows?id=${j.id}">
        <span class="ga-glyph ga-k-${j.kind}">${svg(KI[j.kind], 20, 1.9)}</span>
        <span class="ga-jtxt"><b>${esc(j.name)}${L && L.state === "ok" && L.new_n && !j.running ? `<mark>새 ${L.new_n}</mark>` : ""}</b>
          <small>${esc(j.kind_name)} · ${esc(j.sched_text)}${j.on ? "" : " · 쉬는 중"}</small>
          <small class="ga-last ${j.running ? "go" : sc}">${j.running ? '<i class="ga-dot"></i>' : ""}${esc(lastTxt)}</small></span>
      </a>
      <button type="button" class="ga-run" data-run="${j.id}" ${j.running ? "disabled" : ""} aria-label="${esc(j.name)} 지금 모으기">${j.running ? "모으는 중" : "지금 모으기"}</button>
      ${L && L.stat && j.kind === "price" ? range(L.stat) : ""}
      ${L && L.msg && !j.running ? `<p class="ga-jmsg">${esc(L.msg)}</p>` : ""}
    </li>`;
  }

  function home(v) {
    const n = v.fresh.length, any = v.jobs.length;
    if (!any) return `${head("수집", "노트북의 Ego Lite가 대신 열어 보고 표로 모아 줘요")}${egoStrip(v.ego)}
      <section class="ga-start"><h2>무엇을 모을까요</h2>
        <p>갈래를 고르면 넣을 칸이 열려요. 만든 뒤 '지금 모으기'를 누르거나 시각을 정해 두면 돼요.</p>
        <div class="ga-kinds">${v.kinds.map((k) => `<a class="ga-kind" href="#gather/new?kind=${k.id}"><span class="ga-glyph ga-k-${k.id}">${svg(KI[k.id], 22, 1.9)}</span><b>${esc(k.name)}</b><small>${esc(k.desc)}</small></a>`).join("")}</div>
      </section>`;
    return `${head("수집", n ? "마지막으로 모았을 때 처음 보인 것들" : "마지막 수집에서 새로 보인 것은 없어요")}${egoStrip(v.ego)}
      ${n ? `<ol class="ga-fresh">${v.fresh.map((f) => `<li><a class="${f.pic ? "haspic" : ""}" ${f.kind === "topic" && f.read ? `href="#gather/read?id=${f.job}&row=${f.row}"` : f.link ? `href="${esc(f.link)}" target="_blank" rel="noopener"` : `href="#gather/rows?id=${f.job}"`}>
        <b>${esc(f.title)}</b>${f.price ? `<strong>${won(f.price)}</strong>` : f.pic ? `<span class="ga-fpic" data-pic>${pic(f.job, f.pic)}</span>` : ""}
        <small>${esc(f.job_name)}${f.src ? `, ${esc(f.src)}` : ""} <time>${esc(when(f.ts))}</time></small></a></li>`).join("")}</ol>` : ""}
      <section class="ga-sec"><div class="ga-sh"><h2>내 수집 ${v.jobs.length}개</h2><a class="ga-link" href="#gather/new">새로 만들기</a></div>
        <ul class="ga-jobs">${v.jobs.map(jobLine).join("")}</ul></section>
      <p class="ga-foot">주소를 열어 보이는 글자와 링크만 읽어요. 사람 확인 화면이 뜨면 넘기지 않고 멈춰요. 자동 실행은 수집마다 하루 한 번까지예요.</p>`;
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
    if (key === "price") return `<td class="num"><b>${won(v)}</b>${d.was ? `<small class="${v < d.was ? "dn" : "up"}">${v < d.was ? "내림" : "오름"} ${won(Math.abs(v - d.was))}</small>` : ""}</td>`;
    const t = esc(v == null ? "" : String(v));
    if (i === 0) return `<th scope="row">${d._new ? '<i class="ga-new" title="새 항목"></i>' : ""}${d.link ? `<a href="${esc(d.link)}" target="_blank" rel="noopener">${t || "(제목 없음)"}</a>` : t}</th>`;
    return `<td class="${key === "desc" ? "wide" : ""}">${t}</td>`;
  }

  function rowsView(v) {
    const jobs = v.jobs, R = G.rows;
    if (!jobs.length) return `${head("결과", "")}<section class="ga-empty"><h2>아직 모은 것이 없어요</h2><p>수집을 하나 만들면 결과가 여기에 표로 쌓여요.</p><a class="ga-btn main" href="#gather/new">새 수집 만들기</a></section>`;
    const pick = `<nav class="ga-pick" aria-label="수집 고르기">${jobs.map((j) => `<a href="#gather/rows?id=${j.id}" ${R && R.job.id === j.id ? 'aria-current="true"' : ""}>${esc(j.name)}</a>`).join("")}</nav>`;
    if (!R) return `${head("결과", "")}${pick}<p class="ga-note">불러오는 중…</p>`;
    const j = R.job, L = j.last, cols = R.cols, dir = G.sort.startsWith("-"), sk = G.sort.replace(/^-/, "");
    if (j.kind === "topic") return `${head("결과", "")}${pick}${jobHead(j, R)}${topicView(j, R)}${runLog(R)}`;
    const th = (c) => `<th scope="col" ${sk === c[0] ? `aria-sort="${dir ? "descending" : "ascending"}"` : ""}><button type="button" data-sort="${esc(c[0])}">${esc(c[1])}</button></th>`;
    const body = R.rows.map((d) => `<tr class="${d._gone ? "gone" : ""}">${cols.map((c, i) => cellOf(d, c[0], i)).join("")}<td class="day">${esc(d._first.slice(5).replace("-", "."))}</td></tr>`).join("");
    return `${head("결과", "")}${pick}${jobHead(j, R)}
      ${j.kind === "price" ? trend(R.runs) : ""}
      <div class="ga-tools"><label class="ga-find"><span class="ga-sr">결과에서 찾기</span><input type="search" id="gaQ" value="${esc(G.q)}" placeholder="결과에서 찾기" autocomplete="off" enterkeyhint="search"></label>
        <button type="button" class="ga-tog" data-new aria-pressed="${G.onlyNew}">새 항목만</button></div>
      ${R.match ? `<div class="ga-tw" tabindex="0" role="region" aria-label="${esc(j.name)} 결과 표"><table class="ga-tbl"><thead><tr>${cols.map(th).join("")}<th scope="col" ${sk === "_first" ? `aria-sort="${dir ? "descending" : "ascending"}"` : ""}><button type="button" data-sort="_first">처음 본 날</button></th></tr></thead><tbody>${body}</tbody></table></div>
        <p class="ga-note">${R.match}줄${R.shown < R.match ? ` 가운데 ${R.shown}줄만 보여요. 전부는 엑셀로 받을 수 있어요` : ""}. 흐리게 보이는 줄은 마지막 수집 때 더는 안 보인 것이에요.</p>`
        : `<section class="ga-empty"><h2>${j.total ? "찾는 줄이 없어요" : "아직 모은 줄이 없어요"}</h2><p>${j.total ? "찾는 말이나 '새 항목만'을 풀어 보세요." : "'지금 모으기'를 누르면 노트북의 Ego Lite가 열어 보고 채워요. 한 번에 1~2분쯤 걸려요."}</p></section>`}
      ${runLog(R)}`;
  }

  function jobHead(j, R) {
    const L = j.last;
    return `
      <section class="ga-jhead"><div class="ga-jt"><span class="ga-glyph ga-k-${j.kind}">${svg(KI[j.kind], 20, 1.9)}</span>
          <div><h2>${esc(j.name)}</h2><p>${esc(j.kind_name)} · ${esc(j.sched_text)}${L ? ` · 마지막 ${esc(when(L.ts))}` : ""}</p><p class="ga-opens">${j.opens.map(esc).join(", ")}</p></div></div>
        <div class="ga-acts"><button type="button" class="ga-btn main" data-run="${j.id}" ${j.running ? "disabled" : ""}>${j.running ? '<i class="ga-dot"></i>모으는 중' : "지금 모으기"}</button>
          <button type="button" class="ga-btn" data-xlsx="${j.id}" ${R.match ? "" : "disabled"}>엑셀로 받기</button><a class="ga-btn" href="#gather/new?id=${j.id}">설정</a></div>
        ${L && L.state !== "ok" ? `<p class="ga-jmsg ${STATE[L.state][1]}">${esc(STATE[L.state][0])}${L.msg ? `: ${esc(L.msg)}` : ""}</p>` : L && L.msg ? `<p class="ga-jmsg">${esc(L.msg)}</p>` : ""}
      </section>`;
  }
  const runLog = (R) => `${R.runs.length ? `<details class="ga-log"><summary>모은 기록 ${R.runs.length}번</summary><ul>${R.runs.map((r) => `<li><time>${esc(when(r.ts))}</time><span>${r.auto ? "자동" : "직접"}</span>
        <b class="${(STATE[r.state] || ["", ""])[1]}">${r.state === "ok" ? `${r.n}건${r.new_n ? `, 새 ${r.new_n}` : ""}` : esc((STATE[r.state] || [r.state])[0])}</b>${r.msg ? `<small>${esc(r.msg)}</small>` : ""}</li>`).join("")}</ul></details>` : ""}`;

  // 주제 글·사진: 글 묶음(제목·앞부분·사진 띠) 또는 사진만 모아 보기
  function topicView(j, R) {
    const T = R.tot || { read: 0, pics: 0 }, wall = G.mode === "pics";
    const tools = `<p class="ga-sum">글 <b>${R.match}</b>편 가운데 본문 보관 <b>${T.read}</b>편, 사진 <b>${T.pics}</b>장</p>
      <div class="ga-tools"><label class="ga-find"><span class="ga-sr">제목과 본문에서 찾기</span><input type="search" id="gaQ" value="${esc(G.q)}" placeholder="제목과 본문에서 찾기" autocomplete="off" enterkeyhint="search"></label>
        <button type="button" class="ga-tog" data-new aria-pressed="${G.onlyNew}">새 글만</button></div>
      <div class="ga-seg two" role="group" aria-label="보기 방식"><button type="button" data-mode="posts" aria-pressed="${!wall}">글</button><button type="button" data-mode="pics" aria-pressed="${wall}">사진</button></div>`;
    if (!R.match) return `${tools}<section class="ga-empty"><h2>${j.total ? "찾는 글이 없어요" : "아직 모은 글이 없어요"}</h2><p>${j.total ? "찾는 말이나 '새 글만'을 풀어 보세요." : "'지금 모으기'를 누르면 노트북의 Ego Lite가 글 목록을 찾고, 새 글을 하나씩 열어 본문과 사진을 보관해요. 글 여덟 편에 2~3분쯤 걸려요."}</p></section>`;
    if (wall) {
      const all = R.rows.flatMap((d) => d._pics.map((f) => [d, f]));
      return `${tools}${all.length ? `<div class="ga-wall">${all.map(([d, f]) => `<a href="#gather/read?id=${j.id}&row=${d._id}" data-pic aria-label="${esc(d.title)}">${pic(j.id, f, d.title)}</a>`).join("")}</div>`
        : `<section class="ga-empty"><h2>보관한 사진이 아직 없어요</h2><p>본문을 읽은 글부터 사진이 쌓여요.</p></section>`}`;
    }
    return `${tools}<ol class="ga-posts">${R.rows.map((d) => { const more = d._pics.length - 4;
      const meta = [d.type, d.site && d.type !== "블로그" ? d.site : d.src, d.date].filter(Boolean).map(esc).join(", ");
      return `<li class="${d._new ? "new" : ""}"><a href="${d.read ? `#gather/read?id=${j.id}&row=${d._id}` : esc(d.link)}" ${d.read ? "" : 'target="_blank" rel="noopener"'}>
        <b>${esc(d.title)}</b><small>${meta}</small>
        ${d._lead ? `<p>${esc(d._lead)}</p>` : ""}
        ${d._pics.length ? `<span class="ga-strip4">${d._pics.slice(0, 4).map((f, i) => `<span data-pic>${pic(j.id, f)}${i === 3 && more > 0 ? `<em>+${more}</em>` : ""}</span>`).join("")}</span>` : ""}
        <small class="ga-state">${d.read ? `본문 ${d._n.toLocaleString("ko-KR")}자${d._pics.length ? `, 사진 ${d._pics.length}장` : ""}` : d.tries ? "본문을 읽지 못했어요. 누르면 원문이 열려요" : "본문은 다음 수집 때 읽어요. 누르면 원문이 열려요"}</small></a></li>`; }).join("")}</ol>
      ${R.shown < R.match ? `<p class="ga-note">${R.match}편 가운데 ${R.shown}편만 보여요. 전부는 엑셀로 받을 수 있어요.</p>` : ""}`;
  }

  // 글 하나 읽기: 보관한 본문과 사진
  function readView() {
    const d = G.art;
    if (!d) return `<p class="ga-note">불러오는 중…</p>`;
    const meta = [d.type, d.site || d.src, d.date].filter(Boolean).map(esc).join(", ");
    const kept = (d.imgs || []).filter((im) => im.f), lost = (d.imgs || []).length - kept.length;
    return `<a class="ga-back" href="#gather/rows?id=${d.job.id}">${esc(d.job.name)} 목록으로</a>
      <article class="ga-read"><h1>${esc(d.title)}</h1><p class="ga-rmeta">${meta}</p>
        <div class="ga-acts"><a class="ga-btn main" href="${esc(d.link)}" target="_blank" rel="noopener">원문 열기</a></div>
        ${d.body ? `<div class="ga-body">${d.body.split("\n").map((p) => `<p>${esc(p)}</p>`).join("")}</div>` : `<p class="ga-note">본문은 아직 읽지 않았어요.</p>`}
        ${kept.length ? `<h2>사진 ${kept.length}장</h2><div class="ga-photos">${kept.map((im) => `<figure data-pic>${pic(d.job.id, im.f, im.alt, true)}${im.alt ? `<figcaption>${esc(im.alt)}</figcaption>` : ""}</figure>`).join("")}</div>` : ""}
        ${lost > 0 ? `<p class="ga-note">사진 ${lost}장은 받지 못해 주소만 남겼어요(엑셀의 '사진 주소' 칸).</p>` : ""}
      </article>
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
      reviews: () => f("가게 이름과 지역", inp("query", c.query, "나성동 양꼬치", "required"), "네이버 블로그 글 목록(제목·블로그·날짜·앞부분)을 모아요. 글 본문을 통째로 가져오지는 않아요.")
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
          ${E ? `<button type="button" class="ga-btn" data-onoff="${E.id}">${E.on ? "자동 실행 쉬기" : "자동 실행 다시 켜기"}</button><button type="button" class="ga-btn danger" data-del="${E.id}">수집 지우기</button>` : ""}</div>
      </form>`;
  }

  function draw() {
    const host = $("#gaApp");
    if (!host || !G.v) return;
    const keep = document.activeElement && document.activeElement.id === "gaQ" ? document.activeElement.selectionStart : null;
    host.innerHTML = ({ home, rows: rowsView, new: formView, read: readView }[G.sub] || home)(G.v);
    pics(host);
    if (keep != null && $("#gaQ")) { $("#gaQ").focus(); $("#gaQ").setSelectionRange(keep, keep); }
    const cur = $(".ga-pick [aria-current]", host), nav = $(".ga-pick", host);          // 고른 수집이 가려져 있으면 보이는 곳으로
    if (cur && nav) nav.scrollLeft = cur.offsetLeft - (nav.clientWidth - cur.offsetWidth) / 2;
  }
  async function loadRows() {
    if (!G.job) { G.rows = null; return; }
    const my = ++G.ask;
    const r = await GET(`/api/gather/job/${G.job}/rows?q=${encodeURIComponent(G.q)}&sort=${encodeURIComponent(G.sort)}${G.onlyNew ? "&new=1" : ""}`);
    if (my === G.ask) G.rows = r;
  }
  // 모으는 중이면 4초마다 다시 본다(끝나면 멈춤). 글을 넣는 중(새 수집 화면)에는 다시 그리지 않는다
  function watch() {
    clearTimeout(G.timer);
    if (!G.v || !G.v.jobs.some((j) => j.running)) return;
    G.timer = setTimeout(async () => {
      if (!$("#gaApp")) return;
      try {
        G.v = await GET("/api/gather");
        if (G.sub === "rows" && !G.v.jobs.some((j) => j.id === G.job && j.running)) await loadRows();
        else if (G.sub === "rows" && G.rows) G.rows.job = G.v.jobs.find((j) => j.id === G.job) || G.rows.job;
        if (G.sub !== "new" && G.sub !== "read") draw();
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
    if ((x = t("[data-run]"))) {
      x.disabled = true;
      try { G.v = await api("POST", `/api/gather/job/${x.dataset.run}/run`); toast("노트북의 Ego Lite가 모으기 시작했어요"); }
      catch (err) { x.disabled = false; throw err; }
      if (G.rows && G.rows.job.id === Number(x.dataset.run)) G.rows.job = G.v.jobs.find((j) => j.id === G.rows.job.id) || G.rows.job;
      draw(); return watch();
    }
    if ((x = t("[data-sort]"))) { const k = x.dataset.sort; G.sort = G.sort === k ? `-${k}` : G.sort === `-${k}` ? "" : k; await loadRows(); return draw(); }
    if ((x = t("[data-mode]"))) { G.mode = x.dataset.mode; return draw(); }
    if (t("[data-new]")) { G.onlyNew = !G.onlyNew; await loadRows(); return draw(); }
    if ((x = t("[data-xlsx]"))) {
      x.disabled = true;
      try { const blob = await apiBlob(`/api/gather/job/${x.dataset.xlsx}/xlsx`, { q: G.q, new: G.onlyNew, sort: G.sort });
        const d = new Date(), name = `${G.rows.job.name.replace(/[\\/:*?"<>|]+/g, " ").trim() || "수집"} ${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, "0")}${String(d.getDate()).padStart(2, "0")}.xlsx`;
        await bkSave(blob, name); }
      finally { x.disabled = false; }
      return;
    }
    if ((x = t("[data-kind]"))) { G.kind = x.dataset.kind; return draw(); }
    if ((x = t("[data-onoff]"))) { G.v = await api("PUT", `/api/gather/job/${x.dataset.onoff}`, { on: !G.edit.on }); G.edit = G.v.jobs.find((j) => j.id === G.edit.id); toast(G.edit.on ? "자동 실행을 다시 켰어요" : "자동 실행을 쉬어요"); return draw(); }
    if ((x = t("[data-del]"))) {
      if (x.dataset.sure !== "1") { x.dataset.sure = "1"; x.textContent = "모은 결과까지 지워요. 한 번 더 누르기"; return; }
      G.v = await api("DELETE", `/api/gather/job/${x.dataset.del}`); G.edit = null; G.rows = null; G.job = null; toast("수집을 지웠어요"); location.hash = "#gather/home";
    }
  }
  function onChange(e) {
    if (e.target.name !== "mode") return;
    const m = e.target.value;
    $("#gaWhen").hidden = m === "off"; $("#gaDow").hidden = m !== "weekly";
  }
  let qTimer = null;
  function onInput(e) {
    if (e.target.id !== "gaQ") return;
    G.q = e.target.value; clearTimeout(qTimer);
    qTimer = setTimeout(() => { loadRows().then(draw).catch(() => {}); }, 280);
  }
  async function onSubmit(e) {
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
      G.sub = ["home", "rows", "new", "read"].includes(h.sub) ? h.sub : "home";
      setTop("수집", {});
      const id = Number(h.params.get("id")) || null;
      if (G.sub === "rows") { if (id && id !== G.job) { G.q = ""; G.onlyNew = false; G.sort = ""; G.rows = null; } G.job = id || G.job; }
      if (G.sub === "new" && h.params.get("kind")) G.kind = h.params.get("kind");
      view.innerHTML = `<div class="ga-app" id="gaApp"><p class="ga-note">불러오는 중…</p></div>`;
      const host = $("#gaApp"), safe = (fn) => (e) => { Promise.resolve(fn(e)).catch((err) => { if (!err.shown) toast(err.message, true); }); };
      host.addEventListener("click", safe(onClick));
      host.addEventListener("change", onChange);
      host.addEventListener("input", onInput);
      host.addEventListener("submit", safe(onSubmit));
      if (G.sub === "read") { G.art = null; G.v = G.v || { jobs: [] }; draw(); G.art = await GET(`/api/gather/job/${id}/row/${Number(h.params.get("row"))}`); window.scrollTo(0, 0); return draw(); }
      G.v = await GET("/api/gather");
      G.edit = G.sub === "new" && id ? G.v.jobs.find((j) => j.id === id) || null : null;
      if (G.sub === "rows") { if (!G.v.jobs.some((j) => j.id === G.job)) G.job = G.v.jobs.length ? G.v.jobs[0].id : null; await loadRows(); }
      draw(); watch();
    },
  };
})();
