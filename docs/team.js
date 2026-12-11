"use strict";
/* 블로그(팀)(우석World, v6.65): 조사팀(C)·작성팀(A)·검수팀(B)이 글을 나눠 맡는 편집부 화면. 서버는 moa/team.py(/api/team).
   글 자체는 기존 블로그의 것이고, 여기는 누가 언제 무엇을 했는지를 회사처럼 보여 준다. 연결 키는 화면에 끝 4자리만 온다. 클래스 접두사 tm-. */
(function () {
  const IC = {
    office: '<path d="M3 20h18M5 20V9l7-5 7 5v11M10 20v-6h4v6"/>',
    drafts: '<path d="M6 3h9l4 4v14H6zM9 12h7M9 16h7M9 8h3"/>',
    appr: '<circle cx="12" cy="8" r="4"/><path d="M8 13h8l1 4H7zM5 21h14"/>',
    meet: '<path d="M4 5h16v11H9l-5 4z"/>',
    log: '<path d="M5 4h14v16H5zM9 9h6M9 13h6M9 17h3"/>',
    co: '<path d="M4 21V5l8-2v18M12 9l8 2v10M2 21h20M7 8h2M7 12h2M7 16h2M15 14h2M15 17h2"/>',
  };
  addApp({
    id: "team", hidden: true, name: "블로그(팀)", desc: "세 팀이 쓰고 검수하고 발행", home: "#team", secs: ["team"], icon: IC.co,
    tabs: [["team/office", "사무실", IC.office], ["team/drafts", "원고", IC.drafts], ["team/appr", "결재", IC.appr], ["team/meet", "회의", IC.meet], ["team/log", "일지", IC.log], ["team/co", "회사", IC.co]],
    skin: { meta: "#16313A", vars: { "--deep": "#16313A", "--deep2": "#24454F", "--bg": "#EEF1EF", "--hl": "#D6EE5A", "--solid": "#16313A",
      "--on-deep": "#EAF2EF", "--on-deep2": "#B7CBC6", "--on-deep-strong": "#FFFFFF", "--sub-bg": "rgba(255,255,255,.08)" } },
    tile: { bg: "linear-gradient(155deg,#24454F 0%,#16313A 70%)", ink: "#FFFFFF", sub: "#B7CBC6", accent: "#D6EE5A" },
    badge: (d) => (d ? d.todo : 0),
    live: (d) => (!d ? [] : [!d.open ? "업무 시작 전" : d.docs ? `결재 대기 ${d.docs}건` : d.doing ? `작업 중 ${d.doing}편` : "기다리는 중", `오늘 발행 ${d.pub}편`]),
    art: () => `<svg viewBox="0 0 120 120" fill="none" aria-hidden="true"><circle cx="38" cy="44" r="14" stroke="#fff" stroke-width="5"/><circle cx="82" cy="44" r="14" stroke="#fff" stroke-width="5"/>
      <circle cx="60" cy="78" r="14" fill="currentColor"/><path d="M38 62v8M82 62v8M60 96v8" stroke="#fff" stroke-width="5" stroke-linecap="round"/></svg>`,
  });

  const T = { v: null, sub: "office", arg: {}, log: { day: "", team: "", fail: 0, q: "" }, days: 30, det: {}, which: "team" };
  const NAME = { A: "작성팀", B: "검수팀", C: "조사팀", S: "총무", P: "발행", boss: "사장" }, SEAL = { A: "클", B: "챗", C: "제", S: "총", P: "발", boss: "나" };
  const hm = (s) => (s ? s.slice(11, 16) : ""), md = (s) => (s ? `${Number(s.slice(5, 7))}월 ${Number(s.slice(8, 10))}일` : "");
  const DOW = ["일", "월", "화", "수", "목", "금", "토"], dow = (s) => DOW[new Date(s + "T12:00:00").getDay()];
  const seal = (k, big) => `<span class="tm-seal k-${k}${big ? " big" : ""}">${SEAL[k] || "?"}</span>`;
  const pill = (t, c) => `<span class="tm-pill ${c || ""}">${esc(t)}</span>`;
  const origin = (o) => pill(o === "team" ? "팀" : "기존", o === "team" ? "o-team" : "o-solo");
  const h2 = (t, r) => `<div class="tm-h2"><h2>${esc(t)}</h2>${r ? `<span class="tm-meta">${r}</span>` : ""}</div>`;
  const kv = (k, v) => `<div class="tm-kv"><span>${esc(k)}</span><span>${v}</span></div>`;
  const stat = (n, l) => `<div class="tm-stat"><b>${esc(String(n))}</b><span>${esc(l)}</span></div>`;
  const stamp = (t, c) => `<span class="tm-stamp ${c || ""}">${esc(t)}</span>`;
  const usd = (n) => "$" + Number(n || 0).toFixed(Number(n) >= 1 ? 2 : Number(n) >= 0.01 || !Number(n) ? 3 : 4);
  const money = (v) => (v.money ? `<a class="tm-pill dk" href="#team/cost">경비 ${usd(v.money.month)} / $${v.money.cap}</a>` : "");
  const dur = (ms) => (ms >= 60000 ? `${Math.floor(ms / 60000)}분 ${Math.round((ms % 60000) / 1000)}초` : ms >= 1000 ? `${Math.round(ms / 1000)}초` : "");
  const head = (title, sub, pills, crumb, back) => `<header class="tm-head">${crumb ? `<a class="tm-crumb" href="${back || "#team/co"}">${back ? "‹ " : "회사 › "}${esc(crumb)}</a>` : ""}
    <h1>${esc(title)}</h1><p>${esc(sub)}</p>${pills ? `<div class="tm-pills">${pills}</div>` : ""}</header>`;
  const say = (who, at, text, foot) => `<div class="tm-say${who === "boss" ? " me" : ""}">${seal(who)}<div><span class="tm-meta"><b>${esc(who === "boss" ? "사장" : (T.v.teams[who] || {}).boss || NAME[who] || who)}</b>${who in T.v.teams ? ` · ${NAME[who]}` : ""} · ${esc(at)}</span>
    <div class="tm-bub k-${who}">${esc(text)}</div>${foot ? `<span class="tm-meta">${foot}</span>` : ""}</div></div>`;
  const empty = (t) => `<p class="tm-none">${esc(t)}</p>`;
  const closed = () => `<section class="tm-card tm-closed"><b>아직 업무를 시작하지 않았어요</b><p>총무에서 "업무 시작"을 누르면 세 팀이 일을 시작합니다. 그전에는 아무 글도 쓰거나 내보내지 않아요.</p><a class="tm-btn main" href="#team/admin">총무로 가기</a></section>`;

  // ---------- 사무실 ----------
  const downCard = (k, dn) => `<section class="tm-card tm-down"><div class="tm-row"><b>${seal(k)} ${NAME[k]}이 일을 못 하고 있어요</b>${pill(hm(dn.at) + "부터", "bad")}</div>
      <p class="tm-sub"><b>${esc(dn.why)}</b><br>${esc(dn.fix)}</p>
      <div class="tm-btns">${dn.link ? `<a class="tm-btn" href="${esc(dn.link)}"${dn.link[0] === "#" ? "" : ' target="_blank" rel="noopener"'}>${dn.link[0] === "#" ? "확인하러 가기" : "충전하러 가기"}</a>` : ""}<button type="button" class="tm-btn main" data-act="retry" data-k="${k}">다시 연결</button>${k === "C" ? `<button type="button" class="tm-btn" data-act="hand" data-k="C">내가 직접 묻기</button>` : ""}</div>
      <p class="tm-meta">그동안 다른 팀은 계속 일합니다. 연결되지 않아도 30분마다 스스로 다시 해 봅니다.</p></section>`;

  function office(v) {
    const why = {}; v.desks.forEach((d) => { why[d.team] = d.down; });
    const work = v.desks.filter((d) => d.busy).length, stale = !!(v.plan && v.plan.writer.stale), todo = v.docs.length + (v.report ? 1 : 0) + (v.fails ? 1 : 0) + (stale ? 1 : 0);
    const P = v.plan || { today: {}, writer: {}, teams: {}, works: [], head: "", sub: "" }, td = P.today, live = P.works.filter((w) => w.tone !== "boss");
    const tone = (t) => ({ on: "lime", bad: "bad", boss: "k-B" })[t] || "";
    const desk = (d) => { const p = d.plan; return `<div class="tm-card tm-desk">${seal(d.team, 1)}<div><div class="tm-row"><b>${NAME[d.team]} <i>${esc(v.teams[d.team].boss)}</i></b>${pill(d.state, p ? (p.tone === "on" ? "k-" + d.team : tone(p.tone)) : d.busy ? "k-" + d.team : "")}</div>
      ${p ? `<div class="tm-nx"><span>지금</span><b>${esc(p.now)}</b></div><div class="tm-nx"><span>다음</span><b>${esc(p.next)}${p.at ? ` <em>${esc(p.at)}</em>` : ""}</b></div>
        ${p.run ? `<div class="tm-run"><button type="button" class="tm-btn${p.run.can ? (d.team === "A" ? "" : " main") : " off"}" data-act="run" data-k="${d.team}"${p.run.can ? "" : " disabled"}>${esc(p.run.label)}</button>${d.team !== "B" ? `<button type="button" class="tm-btn" data-act="hand" data-k="${d.team}">내가 직접</button>` : ""}${p.run.why ? `<span class="tm-meta">${esc(p.run.why)}</span>` : ""}</div>` : ""}`
        : `<span class="tm-sub">${esc(d.why && d.team !== "A" ? d.why : d.last_what || "")}</span>`}
      <span class="tm-meta">${d.n ? `오늘 ${d.n}건 · 마지막 ${d.last}${d.last_what ? ` ${esc(d.last_what)}` : ""}` : "오늘 한 일이 아직 없어요"} · <a href="#team/log" data-logteam="${d.team}">업무일지</a></span></div></div>`; };
    const nowCard = () => `<section class="tm-card tm-now">${h2("지금 상황", `${hm(v.now)} 기준`)}
      <b class="tm-now-h">${esc(P.head)}</b>${P.sub ? `<p class="tm-sub">${esc(P.sub)}</p>` : ""}
      <div class="tm-stats tm-six">${stat(`${td.given}/${td.quota}`, "오늘 맡김")}${stat(td.doing, "진행 중")}${stat(td.boss, "결재 대기")}${stat(td.queue, "발행 대기")}${stat(td.pub, "발행")}${stat(td.dropped, "버림")}</div>
      ${P.works.length ? `<div class="tm-flow">${P.works.map((w) => `<a href="${w.stage === "rejected" ? "#team/appr" : `#team/draft?id=${w.id}`}">${seal(w.who)}<span><b>${esc(w.title || "제목 없음")}</b><br><span class="tm-meta">${esc(w.next)}</span></span>${w.at ? pill(w.at, tone(w.tone)) : ""}</a>`).join("")}</div>` : ""}
      ${v.open && !live.length && td.left <= 0 ? `<div class="tm-btns"><button type="button" class="tm-btn${td.can_more ? " main" : " off"}" data-act="more"${td.can_more ? "" : " disabled"}>오늘 한 편 더 맡기기</button><a class="tm-btn" href="#team/admin">하루 몫 바꾸기</a></div>
        <p class="tm-meta">누르면 조사팀이 1~2분 안에 글감 하나를 더 고릅니다(오늘 ${td.extra}편 더함, 하루 3편까지). 경비 한도는 그대로 지켜집니다.</p>` : ""}
      <p class="tm-meta">시각은 어림입니다: 작성팀은 매시 01·20·40분에 확인하고, 검수팀은 원고가 오면 1~3분 안에, 조사팀은 몫이 남아 있으면 30분마다 봅니다.</p></section>`;
    const msg = (m) => m.who === "sys" ? `<p class="tm-line"><span>${hm(m.at)} ${esc(m.text)}</span></p>`
      : say(m.who, hm(m.at), m.text, m.no ? `${esc(m.no)} · ${(m.tos || []).map((k) => `${NAME[k]} ${m.acks[k] ? hm(m.acks[k]) + " 읽음" : k === "A" ? "다음 확인 때 읽음(20분마다)" : !v.open ? "업무 중지" : why[k] ? "답하지 못함" : "답하는 중"}`).join(" · ")}` : "");
    return head("오늘의 사무실", "세 팀이 지금 무엇을 하고 있는지 봅니다.",
      pill(v.open ? (work ? `일하는 중 ${work}팀` : v.plan && v.plan.today.left <= 0 && !v.plan.works.length ? "오늘 몫 끝" : "세 팀 대기 중") : "업무 중지", v.open ? "lime" : "bad") + `<a class="tm-pill dk" href="#team/pub">오늘 발행 ${v.pub}편</a>` + `<a class="tm-pill dk" href="#team/appr">결재 대기 ${v.docs.length}건</a>` + money(v)) + `<div class="tm-body">
      ${v.open ? "" : closed()}
      ${v.open ? v.desks.filter((d) => d.down).map((d) => downCard(d.team, d.down)).join("") : ""}
      ${v.plan ? nowCard() : ""}
      <section class="tm-card tm-list">${h2("내가 할 일", `${todo}건`)}
        ${stale ? `<a href="#team/log" data-logteam="A"><span><b>작성팀이 ${P.writer.late}분째 확인하러 오지 않아요</b><br><span class="tm-meta">Claude 앱의 작성팀 예약 작업 3개와 노트북을 확인해 주세요</span></span><i>›</i></a>` : ""}
        ${v.docs.length ? `<a href="#team/appr"><span><b>결재 ${v.docs.length}건</b><br><span class="tm-meta">${esc(v.docs[0].title)}${v.docs.length > 1 ? ` 외 ${v.docs.length - 1}건` : ""}</span></span><i>›</i></a>` : ""}
        ${v.report ? `<a href="#team/report?day=${v.report}"><span><b>안 읽은 보고 1건</b><br><span class="tm-meta">${md(v.report)} 일일 업무 보고</span></span><i>›</i></a>` : ""}
        ${v.fails ? `<a href="#team/log" data-logfail="1"><span><b>오늘 실패 ${v.fails}건</b><br><span class="tm-meta">업무일지에서 경위서를 봅니다</span></span><i>›</i></a>` : ""}
        ${todo ? "" : empty("지금 정할 일이 없어요.")}</section>
      ${h2("오늘 일정")}<div class="tm-grid2">${v.sched.map((s) => `<div class="tm-sch${s.done ? " done" : ""}"><span>${esc(s.t)}</span><b>${esc(s.what)}</b><span>${s.done ? "끝남" : v.open ? "예정" : "업무 중지"}</span></div>`).join("")}
        <div class="tm-sch"><span>월요일</span><b>주간 회의</b><span>${v.open ? "예정" : "업무 중지"}</span></div><div class="tm-sch${stale ? " bad" : ""}"><span>${v.plan && v.open ? `다음 ${esc(P.writer.at)}` : "20분마다"}</span><b>작성팀 일감 확인</b><span>${v.plan && P.writer.last ? `마지막 ${hm(P.writer.last)} 확인` : "예약 작업"}</span></div></div>
      ${h2("자리")}${v.desks.map(desk).join("")}
      ${h2("사내 메신저", "팀이 실제로 한 말과 한 일")}
      ${v.msgs.length ? v.msgs.map(msg).join("") : empty("아직 오간 말이 없어요.")}
      <form class="tm-order" id="tmOrder"><label class="tm-hide" for="tmOrderIn">팀에 지시하기</label><input id="tmOrderIn" type="text" maxlength="300" placeholder="검수팀, 표가 든 글은 숫자를 한 번 더 봐 주세요" required><button type="submit">지시 보내기</button></form>
      <p class="tm-meta tm-pad">팀 이름을 부르면 그 팀에게, 안 부르면 세 팀 모두에게 갑니다. 지시는 그 팀의 다음 일감에 붙고 7일 동안 따릅니다.</p></div>`;
  }

  // ---------- 원고 ----------
  const stageCls = (s) => ({ draft: "k-A", rewrite: "k-A", review: "k-B", passed: "lime", ready: "lime", published: "", rejected: "bad", dropped: "" })[s] || "";
  function drafts(v) {
    const c = v.count;
    return head("원고", "글 한 편이 누구 손을 거쳐 나가는지 봅니다.",
      pill(`작성 ${c.draft + c.rewrite}`, "dk") + pill(`검수 ${c.review}`, c.review ? "lime" : "dk") + pill(`발행 대기 ${c.passed}`, "dk") + `<a class="tm-pill dk" href="#team/pub">발행 ${c.published} ›</a>`) + `<div class="tm-body">
      ${v.open ? "" : closed()}${v.b_ready && v.b_ready !== "업무 중지 중" && c.review ? `<p class="tm-warn">검수팀을 부를 수 없어요(${esc(v.b_ready)}). 검수 대기 글은 원고 화면에서 직접 통과시킬 수 있어요.</p>` : ""}
      <section class="tm-card tm-list">${v.works.length ? v.works.map((w) => `<a href="#team/draft?id=${w.id}"><span><b>${esc(w.title || "제목 없음")}</b><br><span class="tm-meta">${md(w.created)} ${hm(w.created)} 맡김${w.round ? ` · ${w.round}차` : ""}${w.published ? ` · ${hm(w.published)} 발행` : ""}</span>${w.next ? `<br><span class="tm-meta tm-nxl">다음: ${esc(w.next)}${w.at ? ` · ${esc(w.at)}` : ""}</span>` : ""}</span>${pill(w.label, stageCls(w.stage))}</a>`).join("")
        : empty("아직 맡긴 원고가 없어요. 글감이 모이면 조사팀이 골라 작성팀에 넘깁니다.")}</section></div>`;
  }
  function draft(v) {
    const w = v.work, ck = w.checks, ok = ck ? v.checks.filter(([k]) => ck[k]).length : 0;
    const canPass = (w.stage === "review" || w.stage === "rejected") && v.status === "pending", canHold = ["draft", "review", "rewrite", "passed", "rejected"].includes(w.stage) && w.post && v.status !== "published";
    return head("원고", "글 한 편이 누구 손을 거쳐 나가는지 봅니다.", "", "원고 목록", "#team/drafts") + `<div class="tm-body">
      <section class="tm-card"><div class="tm-row tm-meta"><span>원고 #${w.post || "-"}${w.round ? ` · ${w.round}차` : ""}</span>${origin("team")}</div>
        <h2 class="tm-doc-t">${esc(w.title || "")}</h2><div class="tm-pills in">${pill(w.label, stageCls(w.stage))}${v.level ? pill(v.level === "pass" ? "자동 검수 통과" : "자동 검수에 걸림", v.level === "pass" ? "" : "bad") : ""}</div>
        ${v.art && v.art !== "off" && w.post ? kv("대표 삽화", { done: "들어옴(fish.audio)", wait: "작성팀이 만드는 중. 들어오면 검수합니다", none: "없음. 무료 사진과 카드로 나갑니다" }[v.art]) : ""}${w.why ? kv("고른 이유", esc(w.why)) : ""}${(w.points || []).length ? kv("조사 메모", w.points.map(esc).join("<br>")) : ""}
        <div class="tm-steps">${v.events.length ? v.events.map((e) => `<div class="${e.ok ? "" : "bad"}">${seal(e.team)}<span><b>${esc(e.what)}</b><br><span class="tm-meta">${hm(e.at)}${dur(e.ms) ? " · " + dur(e.ms) : ""}${e.cost ? " · " + usd(e.cost) : ""}${e.ok ? "" : " · 실패"}</span></span></div>`).join("") : empty("작성팀이 초안을 쓰는 중이에요.")}</div></section>
      ${ck ? `<section class="tm-card">${h2("검수표", `검수팀 작성 · ${v.checks.length}개 중 ${ok}개 통과`)}${v.checks.map(([k, n]) => `<div class="tm-chk"><span>${esc(n)}</span>${pill(ck[k] ? "통과" : "보류", ck[k] ? "ok" : "bad")}</div>`).join("")}</section>` : ""}
      ${(w.comments || []).map((r) => `<section class="tm-card">${h2(`${r.round}차 검수 의견`, `${hm(r.at)} · ${r.pass ? "통과" : "고칠 것 있음"}`)}${r.summary ? say("B", hm(r.at), r.summary) : ""}
        ${r.items.map((x) => `<div class="tm-cm">${x.where ? `<mark>${esc(x.where)}</mark>` : ""}<p>${esc(x.say)}</p></div>`).join("")}${(r.auto || []).map((x) => `<div class="tm-cm"><mark>자동 검수</mark><p>${esc(x)}</p></div>`).join("")}</section>`).join("")}
      ${v.text ? `<section class="tm-card"><details class="tm-det"${T.det.text ? " open" : ""} data-det="text"><summary>원고 읽기</summary><div class="tm-text">${esc(v.text)}</div></details></section>` : ""}
      <div class="tm-btns">${canPass ? `<button type="button" class="tm-btn main" data-act="pass" data-id="${w.id}">내가 직접 통과시키기</button>` : ""}${canHold ? `<button type="button" class="tm-btn" data-act="hold" data-id="${w.id}">이 글 발행 멈춤</button>` : ""}
        ${w.post ? `<a class="tm-btn" href="#blog/post?id=${w.post}">블로그에서 글 보기</a>` : ""}</div>
      ${v.status === "published" ? `<p class="tm-meta tm-pad">이미 나간 글을 내리는 일은 네이버에서 직접 하셔야 합니다.</p>` : ""}</div>`;
  }

  // ---------- 결재 ----------
  function appr(v) {
    const open = v.docs.filter((d) => d.state === "open"), past = v.docs.filter((d) => d.state !== "open");
    const one = (d) => {
      const b = d.body || {}, op = `<label class="tm-lab" for="tmOp${d.id}">결재 의견</label><textarea id="tmOp${d.id}" rows="2" maxlength="300" placeholder="조건을 붙이거나 이유를 적습니다"></textarea>`;
      if (d.kind === "reject") return `<section class="tm-card"><div class="tm-row">${pill(b.hold ? "사장 확인이 필요한 글" : "검수 반려 보고", "bad")}<span class="tm-meta">${esc(d.no)}</span></div>
        <h2 class="tm-doc-t sm">${esc(d.title)}</h2>${say("B", hm(d.created), b.why || "")}${(b.items || []).map((x) => `<div class="tm-cm"><p>${esc(x)}</p></div>`).join("")}${op}
        <div class="tm-btns">${b.hold ? `<button type="button" class="tm-btn main" data-act="decide" data-id="${d.id}" data-do="publish">내가 승인해 발행</button>` : `<button type="button" class="tm-btn main" data-act="decide" data-id="${d.id}" data-do="rewrite">작성팀에 다시 쓰게 하기</button>`}
          <button type="button" class="tm-btn" data-act="decide" data-id="${d.id}" data-do="discard">글 버리기</button><a class="tm-btn" href="#blog/post?id=${b.post}">원고 보기</a></div></section>`;
      return `<section class="tm-card"><div class="tm-gian">기안문</div>
        <div class="tm-sign"><div><span>기안</span>${seal(d.by)}<b>상신</b><i>${md(d.created).replace("월 ", ".").replace("일", "")} ${hm(d.created)}</i></div><div><span>결재</span><span class="tm-slot">사장</span><b>&nbsp;</b><i>&nbsp;</i></div></div>
        ${kv("문서번호", esc(d.no))}${kv("기안", `${NAME[d.by]} ${esc((v.teams[d.by] || {}).boss || "")}`)}${kv("수신", "사장")}
        <h2 class="tm-doc-t">${esc(d.title)}</h2>${b.why ? kv("근거", esc(b.why)) : ""}${b.note ? kv("승인되면", "업무 노트에 추가: " + esc(b.note)) : ""}${op}
        <div class="tm-btns"><button type="button" class="tm-btn main" data-act="decide" data-id="${d.id}" data-do="approve">승인 도장 찍기</button><button type="button" class="tm-btn" data-act="decide" data-id="${d.id}" data-do="reject">반려</button>
          <button type="button" class="tm-btn" data-act="decide" data-id="${d.id}" data-do="return">보완해서 다시</button></div></section>`;
    };
    const word = { approved: ["승인", ""], rejected: ["반려", "gray"], returned: ["보완", "gray"] };
    return head("결재", "기안과 검수 반려처럼 사장이 정해야 하는 일만 옵니다.", pill(`기다리는 결재 ${open.length}건`, open.length ? "lime" : "dk") + pill(`처리한 문서 ${past.length}건`, "dk")) + `<div class="tm-body">
      ${open.length ? open.map(one).join("") : `<section class="tm-card">${empty("기다리는 결재가 없어요. 주간 회의의 제안과 검수팀이 반려한 글이 여기로 옵니다.")}</section>`}
      ${v.own ? `<a class="tm-card tm-link" href="#blog/today"><span><b>기존 블로그의 대화창 요청 ${v.own}건</b><br><span class="tm-meta">작성팀(예약 작업)이 다음 출근 때 처리합니다</span></span><i>›</i></a>` : ""}
      <section class="tm-card tm-list">${h2("결재 대장", `${past.length}건`)}${past.length ? past.map((d) => `<div><span><b>${esc(d.title)}</b><br><span class="tm-meta">${esc(d.no)} · ${NAME[d.by]} · ${md(d.decided)}${d.opinion ? " · " + esc(d.opinion) : ""}</span></span>${stamp(...(word[d.state] || ["처리", "gray"]))}</div>`).join("") : empty("아직 처리한 문서가 없어요.")}
        <p class="tm-meta">하루 한도 안의 발행은 검수팀 전결입니다. 기준을 바꾸는 제안과 검수팀이 통과시키지 못한 글만 사장 결재를 받습니다.</p></section></div>`;
  }

  // ---------- 회의·보고 ----------
  function meet(v) {
    const wk = v.meets.filter((m) => m.kind !== "standup"), st = v.meets.filter((m) => m.kind === "standup");
    const week = (m, i) => `<section class="tm-card"><div class="tm-row"><span class="tm-meta">${esc(m.no || "")}</span>${stamp("기록", "gray")}</div><h2 class="tm-doc-t">${md(m.day)} ${m.kind === "adhoc" ? "임시 회의" : "주간 회의"}</h2>${m.data.topic ? kv("안건", esc(m.data.topic)) : ""}
      ${kv("일시", `${md(m.day)} ${dow(m.day)}요일 ${hm(m.at)}`)}${kv("참석", ["A", "B", "C"].map((k) => { const t = m.data.talks.find((x) => x.team === k); return t && t.absent ? `<s>${NAME[k]}</s>` : seal(k); }).join(" "))}${kv("자료", esc(m.data.facts || ""))}
      ${i ? "" : m.data.talks.map((t) => (t.absent ? `<p class="tm-warn">${NAME[t.team]} 불참: ${esc(t.absent)}</p>` : say(t.team, hm(t.late || m.at), t.text, t.auto ? "숫자 보고(자동). 작성팀 발언은 다음 확인 때 덧붙습니다" : ""))).join("")}
      <div class="tm-decide"><b>결정</b>${(m.data.decisions || []).length ? m.data.decisions.map((d) => `<span>${esc(d)}</span>`).join("") : "<span>이번 회의에서 올린 제안이 없습니다.</span>"}</div></section>`;
    return head("회의", "월요일 주간 회의와 매일 아침 조회 기록입니다.", pill(`주간 회의 월요일 ${v.weekly}`, "dk") + pill(`아침 조회 ${v.standup}`, "dk")) + `<div class="tm-body">
      ${v.open ? `<form class="tm-order" id="tmMeet"><label class="tm-hide" for="tmMeetIn">임시 회의 안건</label><input id="tmMeetIn" type="text" maxlength="300" placeholder="안건을 적고 회의를 엽니다" required><button type="submit">임시 회의 소집</button></form>
        <p class="tm-meta tm-pad">조사팀·검수팀이 바로 발언하고(1분 안쪽), 작성팀 발언은 다음 확인 때 덧붙습니다. 하루 3번까지 열 수 있어요.</p>` : closed()}${wk.length ? week(wk[0], 0) : `<section class="tm-card">${empty("아직 열린 주간 회의가 없어요. 월요일 아침에 지난 7일 숫자를 놓고 엽니다.")}</section>`}
      ${st.length ? `<section class="tm-card">${h2("아침 조회", `${md(st[0].day)} ${hm(st[0].at)}`)}${st[0].data.rows.map((r) => `<div class="tm-stand">${seal(r.team)}<span><b>${NAME[r.team]}</b><br><i>어제</i> ${esc(r.y)}<br><i>오늘</i> ${esc(r.t)}<br><i>막힌 것</i> ${esc(r.b)}</span></div>`).join("")}</section>` : ""}
      ${wk.length > 1 ? h2("지난 회의") + wk.slice(1).map(week).join("") : ""}</div>`;
  }
  function report(v) {
    const r = v.report;
    if (!r) return head("일일 업무 보고", "하루를 마감하며 팀마다 올리는 보고서입니다.") + `<div class="tm-body"><section class="tm-card">${empty("아직 올라온 보고가 없어요.")}</section></div>`;
    const d = r.data;
    return head("일일 업무 보고", "하루를 마감하며 팀마다 올리는 보고서입니다.", pill(`${md(r.day)} ${dow(r.day)}요일`, "dk") + pill(`${hm(r.at)} 제출`, "dk"), "일일 업무 보고") + `<div class="tm-body">
      <section class="tm-card tm-row"><div><span class="tm-meta">편집부 종합</span><div class="tm-doc-t sm">${esc(d.sum)}</div></div>${stamp("확인")}</section>
      <div class="tm-stats">${stat(d.pub + "편", "발행")}${stat(usd(d.cost), "하루 경비")}</div>
      ${d.teams.map((t) => `<section class="tm-card"><div class="tm-row"><b>${seal(t.team)} ${NAME[t.team]}</b><span class="tm-meta">${t.first ? `첫 기록 ${t.first} · 마지막 ${t.last}` : "기록 없음"}</span></div>
        ${kv("한 일", esc(t.done))}${kv("못 한 일", esc(t.miss))}${kv("내일", esc(t.next))}${kv("쓴 경비", t.team === "A" ? "구독에 포함" : usd(t.cost))}</section>`).join("")}
      <div class="tm-btns"><a class="tm-btn" href="#team/office">사무실로</a><a class="tm-btn" href="#team/log" data-logday="${r.day}">이날 업무일지</a></div>
      ${v.days.length > 1 ? h2("지난 보고") + `<section class="tm-card tm-list">${v.days.filter((x) => x !== r.day).map((x) => `<a href="#team/report?day=${x}"><span><b>${md(x)} ${dow(x)}요일</b></span><i>›</i></a>`).join("")}</section>` : ""}</div>`;
  }

  // ---------- 업무일지 ----------
  function logView(v) {
    const L = T.log, c = v.count, chip = (k, t, n) => `<button type="button" class="tm-pill ${L.team === k && !L.fail ? "on" : "plain"}" data-act="logteam" data-k="${k}">${t} ${n}</button>`;
    const ent = (e) => {
      const d = e.detail || {}, more = d.req || d.why || d.url || d.points;
      return `<div class="tm-ent${e.ok ? "" : " bad"}"><span class="t">${hm(e.at)}</span>${seal(e.team)}<div><div class="tm-row"><b>${esc(e.what)}</b>${pill(e.ok ? "성공" : "실패", e.ok ? "ok" : "bad")}</div>
        <span class="tm-meta">${[e.post ? `원고 #${e.post}` : "", dur(e.ms), e.cost ? usd(e.cost) : "", d.in ? `읽은 글자 ${d.in} · 쓴 글자 ${d.out}` : ""].filter(Boolean).join(" · ") || NAME[e.team]}</span>
        ${e.ok || !d.why ? "" : `<div class="tm-why"><b>경위서</b><span>원인: ${esc(d.why)}</span><span>조치: ${esc(d.did || "")}</span><span>풀려면: ${esc(d.fix || "")}</span>${d.raw ? `<span class="tm-meta">원문: ${esc(d.raw)}</span>` : ""}</div>`}
        ${more && (d.req || d.points || d.url) ? `<details class="tm-det"${T.det["e" + e.id] ? " open" : ""} data-det="e${e.id}"><summary>${d.req ? "보낸 요청과 받은 답" : "자세히"}</summary>
          ${d.req ? `<p class="tm-raw"><b>보낸 요청</b>${esc(d.req)}</p>` : ""}${d.resp ? `<p class="tm-raw"><b>받은 답</b>${esc(d.resp)}</p>` : ""}${d.points ? `<p class="tm-raw"><b>조사 메모</b>${esc([d.why].concat(d.points).join("\n"))}</p>` : ""}${d.url ? `<p class="tm-raw"><b>글 주소</b>${esc(d.url)}</p>` : ""}</details>` : ""}
        ${e.post ? `<a class="tm-meta" href="#team/trail?post=${e.post}">이 글의 이력</a>` : ""}</div></div>`;
    };
    return head("업무일지", "팀이 한 일을 하나도 빼지 않고 시간순으로 적습니다.", pill(`${v.total}건`, "dk") + pill(`실패 ${v.fails}건`, v.fails ? "lime" : "dk") + pill(`쓴 경비 ${usd(v.cost)}`, "dk")) + `<div class="tm-body">
      <div class="tm-card tm-date"><button type="button" data-act="logday" data-d="-1" aria-label="전날">‹</button><b>${md(v.day)} ${dow(v.day)}요일</b><button type="button" data-act="logday" data-d="1" aria-label="다음 날"${v.day >= v.now.slice(0, 10) ? " disabled" : ""}>›</button></div>
      <form id="tmLogQ"><label class="tm-hide" for="tmLogIn">업무일지 검색</label><input class="tm-in" id="tmLogIn" type="search" value="${esc(L.q)}" placeholder="원고 번호나 한 일로 찾기"></form>
      <div class="tm-pills in">${chip("", "전체", v.total)}${chip("A", "작성팀", c.A)}${chip("B", "검수팀", c.B)}${chip("C", "조사팀", c.C)}${chip("P", "발행", c.P)}${chip("S", "총무", c.S)}
        <button type="button" class="tm-pill ${L.fail ? "on" : "plain"} bad-t" data-act="logfail">실패만 ${v.fails}</button></div>
      <section class="tm-card tm-ents">${v.events.length ? v.events.map(ent).join("") : empty(v.total ? "조건에 맞는 기록이 없어요." : "이날은 기록이 없어요.")}</section>
      <p class="tm-meta tm-pad">기록은 화면에서 지우거나 고칠 수 없습니다.</p></div>`;
  }
  function trail(v) {
    return head("글의 이력", "이 글이 어디서 나와 어떤 손을 거쳤는지 봅니다.", "", "실적", "#team/stats") + `<div class="tm-body"><section class="tm-card"><div class="tm-row"><b>글 #${v.id}</b>${origin(v.origin)}</div>
      <div class="tm-steps">${v.events.map((e) => `<div class="${e.ok ? "" : "bad"}">${seal(e.team)}<span><b>${esc(e.what)}</b><br><span class="tm-meta">${md(e.at)} ${hm(e.at)}</span></span></div>`).join("")}</div>
      <p class="tm-meta">${v.origin === "team" ? "블로그(팀)에서 조사·작성·검수를 거친 글입니다." : "기존 블로그에서 쓰고 사장이 직접 승인한 글입니다. 자세한 기록은 블로그의 로그 탭에 있어요."}</p></section>
      <div class="tm-btns"><a class="tm-btn" href="#blog/post?id=${v.id}">블로그에서 글 보기</a><a class="tm-btn" href="#team/stats">실적으로</a></div></div>`;
  }

  // ---------- 회사 ----------
  function co(v) {
    const menu = (to, ic, t, d, bad) => `<a href="#team/${to}"><i class="tm-ico"><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ic}</svg></i>
      <span><b>${t}</b><br><span class="tm-meta">${d}</span></span>${bad ? pill(bad, "bad") : ""}<i>›</i></a>`;
    return head("회사", "생활기준 편집부의 살림을 봅니다.") + `<div class="tm-body">
      <section class="tm-card"><div class="tm-co"><img src="mascot/other-red.webp" alt="" width="64" height="70"><div><div class="tm-doc-t sm">생활기준 편집부</div><span class="tm-meta">${v.since ? `${md(v.since)} 업무 시작` : "업무 시작 전"} · 사장 1, 팀장 3</span></div></div>
        <div class="tm-stats"><a class="tm-stat-a" href="#team/pub">${stat(v.total + "편", "팀이 발행한 글 ›")}</a>${stat(v.notes + "개", "업무 노트")}${stat(usd(v.cost), "이번 달 경비")}</div></section>
      <section class="tm-card tm-list">${menu("pub", '<path d="M5 3h10l4 4v14H5zM15 3v4h4M8 12l3 3 5-6"/>', "발행한 글", `팀 ${v.total}편. 올라간 글을 바로 엽니다`)}
        ${menu("people", '<circle cx="8" cy="9" r="3"/><circle cx="17" cy="10" r="2.5"/><path d="M2 20c0-3.5 3-5.5 6-5.5s6 2 6 5.5M15 15c3 0 6 1.5 6 5"/>', "인사", "팀장 3명, 근태, 맡은 일, 사장 평가")}
        ${menu("stats", '<path d="M4 20V10M10 20V4M16 20v-8M21 20H3"/>', "실적", "기존 블로그와 블로그(팀)을 견줘 봅니다")}
        ${menu("report", '<path d="M6 3h12v18H6zM9 8h6M9 12h6M9 16h4"/>', "일일 업무 보고", "하루를 마감하며 팀마다 올리는 보고서")}
        ${menu("cost", '<circle cx="12" cy="12" r="9"/><path d="M12 7v10M9 9.500h4.500a2 2 0 0 1 0 4h-3a2 2 0 0 0 0 4H15"/>', "경비 장부", `이번 달 ${usd(v.money.month)} / 총 한도 $${v.money.cap}`)}
        ${menu("lib", '<path d="M4 5h6v14H4zM10 7h5v12h-5zM16 9l4 1-2 9-4-1z"/>', "자료실", "사장 글투, 수달 캐릭터, 업무 노트")}
        ${menu("admin", '<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2 2M16.4 16.4l2 2M5.6 18.4l2-2M16.4 7.600l2-2"/>', "총무", "업무 시작과 중지, 근무 시간, 경비, 연결, 규정", v.bad.length ? `${v.bad.map((k) => NAME[k]).join("·")} 연결 확인` : "")}</section>
      <p class="tm-meta tm-pad">오늘 기록 ${v.today}건${v.fails ? `, 실패 ${v.fails}건` : ""}. 전체 기록은 아래 "일지" 탭에 있어요.</p></div>`;
  }
  function people(v) {
    const one = (p) => `<section class="tm-card"><div class="tm-co">${seal(p.team, 1)}<div><div class="tm-name">${esc(p.boss)}</div><span class="tm-meta">${esc(p.name)} · ${esc(p.model)}</span></div>${p.ready && p.ready !== "업무 중지 중" ? pill(p.ready, "bad") : ""}</div>
      ${kv("사번", p.no)}${kv("입사", p.joined ? md(p.joined) : "아직 일한 기록 없음")}${kv("근무", esc(p.hours))}${kv("맡은 일", esc(p.job))}
      <div class="tm-row"><b class="tm-sm">이번 주 가동</b><span class="tm-meta">일한 날 ${p.marks.filter((m) => m === "o").length} · 실패만 있던 날 ${p.marks.filter((m) => m === "x").length}</span></div>
      <div class="tm-week">${p.marks.map((m, i) => `<span class="m-${m === "o" ? "o" : m === "x" ? "x" : "n"}">${"월화수목금토일"[i]}</span>`).join("")}</div>
      <div class="tm-stats">${p.stats.map(([n, l]) => stat(n, l)).join("")}</div>
      ${p.note ? `<div class="tm-bub k-${p.team} wide"><b>업무 노트에 최근 적은 것</b><br>${esc(p.note)}</div>` : ""}
      ${kv("이번 달 경비", p.cap == null ? "구독에 포함" : `${usd(p.cost)} <span class="tm-meta">(세 팀 합계 한도 $${p.cap})</span>`)}
      ${kv("사장 평가", `칭찬 ${p.good} · 주의 ${p.bad}${p.last && p.last.text ? `<br><span class="tm-meta">${md(p.last.at)} ${esc(p.last.text)}</span>` : ""}`)}
      <label class="tm-hide" for="tmRate${p.team}">평가 내용</label><input class="tm-in" id="tmRate${p.team}" type="text" maxlength="200" placeholder="평가를 적으면 이 팀의 다음 일감에 붙습니다">
      <div class="tm-btns"><button type="button" class="tm-btn" data-act="rate" data-k="${p.team}" data-good="1">칭찬 남기기</button><button type="button" class="tm-btn" data-act="rate" data-k="${p.team}" data-good="0">주의 주기</button>
        <a class="tm-btn" href="#team/log" data-logteam="${p.team}">업무일지</a></div></section>`;
    return head("인사", "누가 무슨 일을 맡고, 얼마나 해냈는지 봅니다.", "", "인사") + `<div class="tm-body">${v.people.map(one).join("")}</div>`;
  }
  function stats(v) {
    const c = v.cmp, side = (k, name) => { const g = c[k]; return `<div class="tm-card tm-side ${k}"><div class="tm-row"><b>${name}</b>${origin(k)}</div><div class="n">${g.n}편</div>
      ${kv("편당 조회", g.views == null ? "아직 없음" : `${g.views.toLocaleString()}회<br><span class="tm-meta">${g.counted}편 기준</span>`)}${kv("고쳐 쓴 횟수", `편당 ${g.rewrites}번`)}${kv("한 번에 통과", g.first == null ? "-" : g.first + "%")}${kv("반려", g.rejected + "편")}</div>`; };
    const days = (n, t) => `<button type="button" class="tm-pill ${T.days === n ? "lime" : "dk"}" data-act="days" data-n="${n}">${t}</button>`;
    return head("실적", "기존 블로그와 블로그(팀)의 글을 같은 잣대로 견줍니다.", days(7, "7일") + days(30, "30일") + days(90, "90일"), "실적") + `<div class="tm-body">
      <div class="tm-grid2">${side("team", "블로그(팀)")}${side("solo", "기존 블로그")}</div>
      <p class="tm-meta tm-pad">조회수는 네이버 통계를 4시간마다 읽어 온 값입니다. 글 수가 적을 때는 차이를 믿기 어렵습니다. 같은 기간에 쓴 글끼리만 견줍니다.</p>
      <section class="tm-card tm-list">${h2("발행한 글", `${c.rows.length}편`)}${c.rows.length ? c.rows.map((r) => `<a href="#team/trail?post=${r.id}"><span><b>${esc(r.title)}</b><br><span class="tm-meta">${md(r.published)} · 조회 ${r.views == null ? "아직 없음" : r.views.toLocaleString()} · 고쳐 쓰기 ${r.rewrites}번</span></span>${origin(r.origin)}</a>`).join("") : empty("이 기간에 발행한 글이 없어요.")}</section></div>`;
  }
  function lib(v) {
    const keys = Object.keys((v.mascot && (v.mascot.have || v.mascot.keys)) || {}), n = Array.isArray(v.mascot && v.mascot.have) ? v.mascot.have.length : keys.length;
    return head("자료실", "팀이 글을 쓸 때 꺼내 쓰는 회사 자산입니다.", "", "자료실") + `<div class="tm-body">
      <section class="tm-card tm-list"><a href="#blog/chan"><span><b>사장 글투</b><br><span class="tm-meta">${v.voice ? "정해져 있음. 작성팀과 검수팀이 매번 참고" : "아직 정해지지 않음. 블로그 채널에서 넣을 수 있어요"}</span></span><i>›</i></a>
        <a href="#blog/chan"><span><b>수달 캐릭터 기준이</b><br><span class="tm-meta">갈래별 ${n || 9}종. 새 갈래가 생기면 작성팀이 만들어 넣습니다</span></span><i>›</i></a>
        <a href="#gather"><span><b>조사 자료</b><br><span class="tm-meta">수집 앱에서 모은 참고 글. 참고만 하고 베끼지 않습니다</span></span><i>›</i></a></section>
      <section class="tm-card">${h2("업무 노트", `쓰는 중 ${v.notes.filter((x) => !x.off).length}개`)}
        ${v.notes.length ? v.notes.map((x) => `<div class="tm-note${x.off ? " off" : ""}">${seal(x.team)}<span><b>${esc(x.text)}</b><br><span class="tm-meta">${md(x.at)}${x.src ? " · " + esc(x.src) : ""}${x.pin ? " · 고정" : ""}${x.off ? " · 안 씀" : ""}</span></span>
          <span class="tm-nb"><button type="button" data-act="note" data-id="${x.id}" data-pin="${x.pin ? 0 : 1}">${x.pin ? "고정 풀기" : "고정"}</button><button type="button" data-act="note" data-id="${x.id}" data-off="${x.off ? 0 : 1}">${x.off ? "다시 쓰기" : "안 쓰기"}</button></span></div>`).join("") : empty("아직 쌓인 노트가 없어요. 검수팀이 글을 보다가, 또는 회의 제안이 승인되면 생깁니다.")}
        <form id="tmNote" class="tm-order"><label class="tm-hide" for="tmNoteIn">노트 직접 적기</label><input id="tmNoteIn" type="text" maxlength="200" placeholder="제목은 22자 안쪽으로 쓴다" required><button type="submit">노트 더하기</button></form>
        <p class="tm-meta">노트는 최근 12개(고정 먼저)가 세 팀의 일감에 붙습니다. 회사 규정과 어긋나는 노트는 적히지 않습니다.</p></section></div>`;
  }
  function admin(v) {
    const c = v.cfg, tm = (k, t) => `<div class="tm-set"><label for="tmC_${k}">${t}</label><input id="tmC_${k}" data-cfg="${k}" type="time" value="${esc(c[k])}"></div>`;
    const num = (k, t, step, unit) => `<div class="tm-set"><label for="tmC_${k}">${t}</label><span><input id="tmC_${k}" data-cfg="${k}" type="number" inputmode="decimal" step="${step}" min="${v.limits[k] ? v.limits[k][0] : 0}" max="${v.limits[k] ? v.limits[k][1] : 1000}" value="${c[k]}">${unit}</span></div>`;
    const txt = (k, t) => `<div class="tm-set"><label for="tmC_${k}">${t}</label><input id="tmC_${k}" data-cfg="${k}" type="text" value="${esc(c[k])}" autocapitalize="off" spellcheck="false"></div>`;
    const key = (k) => `<div class="tm-key"><div class="tm-row"><b>${NAME[k]} 연결 키 <button type="button" class="tm-q" data-act="help" data-k="${k}">도움말</button></b>${pill(v.keys[k] ? (v.ready[k] && v.ready[k] !== "업무 중지 중" ? v.ready[k] : "연결됨 " + v.keys[k]) : "키 없음", v.keys[k] && (!v.ready[k] || v.ready[k] === "업무 중지 중") ? "ok" : "bad")}</div>
      ${v.down && v.down[k] && v.keys[k] ? `<p class="tm-sub"><b>${esc(v.down[k].why)}</b><br>${esc(v.down[k].fix)} <button type="button" class="tm-a" data-act="retry" data-k="${k}">다시 연결</button></p>` : ""}
      <form class="tm-order" data-keyform="${k}"><label class="tm-hide" for="tmKey${k}">${NAME[k]} 연결 키</label><input id="tmKey${k}" type="password" autocomplete="off" placeholder="${k === "B" ? "OpenAI 키를 붙여 넣기" : "Gemini 키를 붙여 넣기"}"><button type="submit">저장</button></form>
      <span class="tm-meta">오늘 ${usd(v.today[k])} · 이번 달 ${usd(v.spent[k])}${v.keys[k] ? ` · <button type="button" class="tm-a" data-act="keydel" data-k="${k}">키 지우기</button>` : ""}</span></div>`;
    return head("총무", "업무 시작과 중지, 근무 시간, 경비, 연결, 규정을 관리합니다.", "", "총무") + `<div class="tm-body">
      <section class="tm-card">${h2("운영 모드", "둘을 따로 켜고 끕니다")}
        <div class="tm-set"><span><b>기존 블로그</b><br><span class="tm-meta">선별, 예약 작업 글쓰기, 사장 승인 뒤 발행</span></span><button type="button" class="tm-sw${v.solo ? " on" : ""}" role="switch" aria-checked="${!!v.solo}" data-act="mode" data-m="solo" data-on="${v.solo ? 0 : 1}">${v.solo ? "켜짐" : "꺼짐"}</button></div>
        <div class="tm-set"><span><b>블로그(팀)</b><br><span class="tm-meta">조사, 작성, 검수, 통과하면 자동 발행</span></span><button type="button" class="tm-sw${v.open ? " on" : ""}" role="switch" aria-checked="${!!v.open}" data-act="power" data-on="${v.open ? 0 : 1}">${v.open ? "켜짐" : "꺼짐"}</button></div>
        <p class="tm-meta">두 모드는 글감을 나눠 쓰지 않습니다. 모은 이슈에서 각자 고르고, 하루 몫도 따로 셉니다. 같은 주제의 글이 이미 있으면 나중 쪽이 쓰지 않습니다. 발행 간격과 하루 발행 한도는 블로그 하나라 함께 씁니다.</p></section>
      <section class="tm-card"><div class="tm-row"><h2 class="tm-h">${v.open ? "비상 정지" : "업무 시작"}</h2>${pill(v.open ? "정상 근무 중" : "업무 중지", v.open ? "ok" : "bad")}</div>
        <p class="tm-sub">${v.open ? "누르면 조사, 작성 맡기기, 검수, 발행 대기열 올리기가 모두 멈춥니다. 다시 누를 때까지 팀은 어떤 글도 내보내지 않습니다." : "누르면 세 팀이 일을 시작합니다. 검수팀이 통과시킨 글은 사장 승인 없이 발행 대기열로 갑니다. 발행 간격과 하루 한도는 기존 블로그 설정을 그대로 따릅니다."}</p>
        <button type="button" class="tm-btn ${v.open ? "danger" : "main"}" data-act="power" data-on="${v.open ? 0 : 1}">${v.open ? "전 직원 업무 중지" : "업무 시작"}</button></section>
      <section class="tm-card">${h2("근무", "세 팀 모두 상시")}
        <div class="tm-set"><span>조사팀</span><span class="tm-meta">글감이 모이면 30분 안에</span></div><div class="tm-set"><span>작성팀</span><span class="tm-meta">20분마다 일감 확인(예약 작업)</span></div>
        <div class="tm-set"><span>검수팀</span><span class="tm-meta">원고가 올라오면 바로</span></div>${tm("standup", "아침 조회")}${tm("report", "일일 업무 보고")}${tm("weekly", "주간 회의(월요일)")}
        <p class="tm-meta">출퇴근 시각은 없습니다. 사장 말에는 조사팀·검수팀이 바로 답하고, 작성팀은 다음 확인 때 답합니다.</p></section>
      <section class="tm-card">${h2("운영 기준", "사장만 바꿈")}
        <div class="tm-set"><label for="tmC_topic">글감 분야</label><select id="tmC_topic" data-cfg="topic">${Object.entries(v.topics || {}).map(([k, t]) => `<option value="${k}"${c.topic === k ? " selected" : ""}>${esc(t)}</option>`).join("")}</select></div>
        ${(v.parts || []).includes("food") ? `<p class="tm-meta">맛집 비교 정리는 한 지역의 같은 업종 가게 2~3곳을 공개된 정보로 견주는 글입니다(방문 후기가 아닙니다). 실제 가게 이름이 나오므로 검수를 통과해도 자동으로 나가지 않고 결재에 올라옵니다.</p>
        <div class="tm-set"><label for="tmC_fg">맛집 글감 고르기</label><select id="tmC_fg" data-cfg="food_gather"><option value="0"${c.food_gather ? "" : " selected"}>조사팀이 전국에서 고름</option><option value="1"${c.food_gather ? " selected" : ""}>수집 앱 가게부터 봄</option></select></div>
        <p class="tm-meta">${c.food_gather ? `수집 앱 맛집 자동수집에 가게가 모인 지역·업종 ${v.food_stores || 0}곳을 조사팀이 먼저 보고, 그 가게 이름만 씁니다.` : "수집 앱 자료는 보지 않습니다. 조사팀이 지역·업종만 고르고, 견줄 가게는 작성팀이 공개 정보로 찾아 확인합니다."}</p>` : ""}
        ${(v.parts || []).includes("stock") ? `<p class="tm-meta">증권 일정·공시 정리는 전자공시(DART)에 올라온 배당·공모 청약·실적 발표·주주총회 같은 일정 공시를 정리하는 글입니다. 주가 전망이나 사라·팔라는 말은 쓰지 않고, 숫자와 날짜는 공시 원문에 있는 것만 씁니다. 실제 회사 이름이 나오므로 검수를 통과해도 자동으로 나가지 않고 결재에 올라옵니다.</p>` : ""}
        ${v.dart ? "" : `<p class="tm-meta">증권 글감을 고르려면 전자공시 인증키가 있어야 합니다(가계부 › 설정 › 전자공시).</p>`}
        ${num("daily", "하루에 맡길 글", 1, "편")}
        <div class="tm-set"><label for="tmC_art">팀 글 대표 삽화</label><select id="tmC_art" data-cfg="art"><option value="1"${c.art ? " selected" : ""}>fish.audio로 한 장</option><option value="0"${c.art ? "" : " selected"}>만들지 않음</option></select></div>${num("rounds", "다시 쓰게 할 횟수", 1, "번")}
        <div class="tm-set"><span>발행 한도·간격</span><span class="tm-meta">기존 블로그 설정을 따름 <a href="#blog/chan">보기</a></span></div></section>
      <section class="tm-card">${h2("경비", `이번 달 ${usd(v.money.month)} / $${v.money.cap}`)}
        <div class="tm-bar"><i style="width:${Math.min(100, v.money.month / v.money.cap * 100)}%"></i></div>
        ${num("total_cap", "한 달 총 한도(세 팀 합계)", 1, "달러")}${num("day_cap", "팀마다 하루 한도", 0.05, "달러")}
        <p class="tm-meta">총 한도에 닿으면 다음 달까지 조사팀·검수팀을 부르지 않습니다. 한 번 부를 때의 최악 비용을 미리 빼 보고, 넘을 것 같으면 부르지 않습니다. 작성팀은 Claude 구독 안에서 일해 따로 들지 않습니다.</p>
        <a class="tm-btn" href="#team/cost">경비 장부 보기</a></section>
      <section class="tm-card">${h2("연결", "키는 이 노트북에만 저장")}
        <div class="tm-key"><div class="tm-row"><b>작성팀 연결 <button type="button" class="tm-q" data-act="help" data-k="A">도움말</button></b>${pill("예약 작업으로 근무", "ok")}</div><span class="tm-meta">키가 필요 없습니다. Claude 구독 안에서 일합니다.</span></div>
        ${key("B")}${txt("b_model", "검수팀 모델")}${num("b_in", "읽기 값(100만 글자당)", 0.05, "달러")}${num("b_out", "쓰기 값(100만 글자당)", 0.05, "달러")}
        ${key("C")}${txt("c_model", "조사팀 모델")}${num("c_in", "읽기 값(100만 글자당)", 0.05, "달러")}${num("c_out", "쓰기 값(100만 글자당)", 0.05, "달러")}
        <p class="tm-meta">모델 이름과 값은 각 회사 안내에 맞춰 직접 고칠 수 있습니다. 값은 경비를 어림하는 데만 씁니다. 실제 청구액은 각 회사 화면에서 확인해 주세요.</p></section>
      <section class="tm-card">${h2("회사 규정", "회의나 기안으로 바꿀 수 없음")}${v.rules.map((r, i) => kv(`제${i + 1}조`, esc(r))).join("")}</section></div>`;
  }

  // 연결 도움말(팀마다): 무엇을 하는 팀인지, 키를 어디서 받는지, 돈이 얼마나 드는지, 안 될 때 어디를 보는지
  const HELP = {
    A: ["작성팀(클로드 팀장) 연결", `<p><b>하는 일</b> 조사팀이 고른 글감으로 초안을 쓰고, 검수팀 의견을 받아 고쳐 씁니다. 삽화와 수달 캐릭터도 맡습니다.</p>
      <p><b>연결 방법</b> 따로 할 일이 없습니다. Claude 예약 작업 "우석World 블로그(팀) 작성팀", "작성팀 2", "작성팀 3" 셋이 작성팀입니다. 팀이 맡긴 글만 따로 받아 쓰고, 기존 블로그의 요청과는 섞이지 않습니다.</p>
      <p><b>비용</b> Claude 구독에 포함됩니다. 따로 나가는 돈이 없습니다.</p>
      <p><b>근무</b> 예약 작업 "우석World 블로그(팀) 작성팀", "작성팀 2", "작성팀 3" 셋이 20분마다(매시 01·20·40분, 예약 작업 셋이 번갈아) 일감을 확인합니다. 맡은 글, 사장이 메신저에 쓴 말, 회의 발언을 그때 처리합니다. 더 자주는 돌릴 수 없어서 답이 최대 한 시간 늦을 수 있습니다.</p>
      <p><b>안 될 때</b></p><ul><li>원고가 계속 "작성 중"이면 예약 작업이 돌았는지 Claude 앱에서 확인합니다.</li><li>노트북이나 Claude 앱이 꺼져 있으면 작성팀은 일하지 못합니다.</li><li>기존 블로그의 오늘 탭에 대화창 요청이 쌓여 있는지 봅니다.</li></ul>`],
    B: ["검수팀(지피티 팀장) 연결", `<p><b>하는 일</b> 작성팀 원고를 규정·글투·제목·사실과 출처 네 가지로 보고 통과나 반려를 정합니다. 통과하면 승인 없이 발행 대기열로 갑니다.</p>
      <p><b>키 받는 방법</b></p><ol><li><a href="https://platform.openai.com/api-keys" target="_blank" rel="noopener">platform.openai.com</a>에 로그인합니다. ChatGPT와 같은 계정을 써도 됩니다.</li>
        <li>Billing(결제)에서 카드를 등록하고 5달러쯤 충전합니다. 자동 충전은 꺼 두면 충전한 만큼만 나갑니다.</li>
        <li>API keys에서 새 키를 만듭니다. 키는 한 번만 보이니 바로 복사합니다.</li><li>이 화면의 "OpenAI 키를 붙여 넣기" 칸에 붙이고 저장을 누릅니다.</li></ol>
      <p><b>비용</b> ChatGPT 구독료와 별개로, 쓴 만큼 냅니다. 하루 5편이면 한 달 8~15달러쯤으로 어림합니다. 이 화면의 하루·한 달 한도를 넘으면 검수팀을 더 부르지 않습니다.</p>
      <p><b>모델과 값</b> "검수팀 모델"은 OpenAI 안내에 나오는 모델 이름 그대로 적습니다. "읽기 값·쓰기 값"은 100만 토큰당 달러이고 경비를 어림하는 데만 씁니다. 실제 청구액은 OpenAI 화면에서 확인합니다.</p>
      <p><b>안 될 때</b></p><ul><li>상태가 "연결 오류 뒤 쉬는 중"이면 30분 뒤 다시 시도합니다. 이유는 일지 탭의 경위서에 적힙니다.</li><li>"401"은 키가 틀렸거나 지워진 것, "404"는 모델 이름이 틀린 것, "429"는 충전액이 없거나 너무 자주 부른 것입니다.</li>
        <li>검수팀을 못 부르는 동안에는 원고 화면에서 직접 통과시킬 수 있습니다.</li></ul>
      <p><b>보안</b> 키는 이 노트북에만 저장되고 화면에는 끝 4자리만 보입니다. 대화창이나 메신저에 붙여 넣지 마세요. 새어 나갔다고 생각되면 OpenAI 화면에서 그 키를 지우고 새로 만듭니다.</p>`],
    C: ["조사팀(제미나이 팀장) 연결", `<p><b>하는 일</b> 매일 아침 모아 둔 글감 가운데 지금 검색이 많을 것을 고르고, 글에 꼭 넣을 것과 확인할 것을 메모해 작성팀에 넘깁니다. 주간 회의에서 다음 주 주제를 제안합니다.</p>
      <p><b>키 받는 방법</b></p><ol><li><a href="https://aistudio.google.com/apikey" target="_blank" rel="noopener">aistudio.google.com</a>에 구글 계정으로 로그인합니다.</li>
        <li>"Get API key"(API 키 만들기)를 눌러 키를 만들고 복사합니다. 여기까지는 카드가 필요 없습니다.</li><li>이 화면의 "Gemini 키를 붙여 넣기" 칸에 붙이고 저장을 누릅니다.</li></ol>
      <p><b>비용</b> 무료 등급이 있는 모델은 하루 횟수 제한 안에서 무료입니다. 조사팀은 하루 한두 번만 일해서 무료로 될 가능성이 큽니다. 무료 한도를 넘기거나 유료 모델을 쓰면 구글에 결제 계정을 연결해야 합니다. 이 화면의 경비는 유료 값으로 어림한 숫자라, 무료 등급이면 실제로는 0원입니다.</p>
      <p><b>모델과 값</b> "조사팀 모델"은 구글 안내에 나오는 모델 이름 그대로 적습니다. 값은 경비 어림용입니다.</p>
      <p><b>안 될 때</b></p><ul><li>조사팀을 못 부르면 그날은 기존 선별 점수가 높은 순서로 글감을 고릅니다. 일은 멈추지 않습니다.</li><li>"400·403"은 키가 틀린 것, "404"는 모델 이름이 틀린 것, "429"는 무료 한도를 넘은 것입니다. 이유는 일지 탭의 경위서에 적힙니다.</li></ul>
      <p><b>보안</b> 키는 이 노트북에만 저장되고 화면에는 끝 4자리만 보입니다. 조사팀에 보내는 것은 글감 제목·갈래, 업무 노트, 회의 때의 글 제목과 조회수뿐입니다. 내 사진이나 가계부 같은 개인 자료는 보내지 않습니다. 무료 등급에서 보낸 내용을 구글이 어떻게 쓰는지는 구글 약관에서 확인해 주세요.</p>`],
  };

  function costView(v) {
    const c = v.cost, mx = Math.max(0.0001, ...c.days.map((d) => d.B + d.C));
    const team = (k) => { const t = c.teams[k]; return `<section class="tm-card"><div class="tm-row"><b>${seal(k)} ${NAME[k]}</b>${pill(t.ready && t.ready !== "업무 중지 중" ? t.ready : "부를 수 있음", t.ready && t.ready !== "업무 중지 중" ? "bad" : "ok")}</div>
      <div class="tm-stats">${stat(usd(t.today), `오늘 / 하루 한도 $${t.day_cap}`)}${stat(usd(t.month), "이번 달")}</div>
      ${kv("부른 횟수", `오늘 ${t.calls_today}번 (하루 ${c.limits.calls_day}번까지) · 이번 달 ${t.calls_month}번`)}${kv("쓴 토큰", `읽기 ${t.tin.toLocaleString()} · 쓰기 ${t.tout.toLocaleString()}`)}
      ${kv("모델과 값", `${esc(t.model)}<br><span class="tm-meta">100만 토큰당 읽기 $${t.p_in} · 쓰기 $${t.p_out}</span>`)}</section>`; };
    return head("경비 장부", "팀을 부를 때마다 든 돈을 그 자리에서 적습니다.", pill(`${c.month_label} ${usd(c.month)}`, "lime") + pill(`남은 한도 ${usd(c.left)}`, "dk") + pill(`오늘 ${usd(c.today)}`, "dk"), "경비 장부") + `<div class="tm-body">
      <section class="tm-card"><div class="tm-row"><span class="tm-meta">이번 달 쓴 돈 / 총 한도</span><span class="tm-meta">${c.pct}%</span></div>
        <div class="tm-big">${usd(c.month)} <i>/ $${c.cap}</i></div><div class="tm-bar${c.pct >= 80 ? " hot" : ""}"><i style="width:${Math.min(100, c.pct)}%"></i></div>
        <p class="tm-meta">화면은 20초마다 새로 읽습니다. 숫자는 호출 기록을 그때그때 더한 값입니다${c.check ? "" : " (팀별 합과 맞지 않는 기록이 있어요. 알려 주세요)"}.</p></section>
      ${team("B")}${team("C")}
      <section class="tm-card">${h2("날마다", "최근 14일")}${c.days.length ? `<div class="tm-cbars">${c.days.map((d) => `<div title="${d.day}"><span>${usd(d.B + d.C)}</span><i style="height:${Math.max(2, (d.B + d.C) / mx * 70)}px"></i><b>${Number(d.day.slice(8))}</b></div>`).join("")}</div>` : empty("아직 든 돈이 없어요.")}</section>
      <section class="tm-card tm-list">${h2("무슨 일에 들었나", c.month_label)}${c.kinds.length ? c.kinds.map((k) => `<div><span><b>${esc(k.what)}</b><br><span class="tm-meta">${k.n}번</span></span><b>${usd(k.cost)}</b></div>`).join("") : empty("아직 없어요.")}</section>
      <section class="tm-card tm-list">${h2("최근 호출", "20건")}${c.recent.length ? c.recent.map((r) => `<div><span>${seal(r.team)} <b>${esc(r.what)}</b><br><span class="tm-meta">${md(r.at)} ${hm(r.at)}${r.in != null ? ` · 읽기 ${r.in} · 쓰기 ${r.out}` : ""}${r.ok ? "" : " · 실패"}${r.assumed ? " · " + esc(r.assumed) : ""}</span></span><b>${usd(r.cost)}</b></div>`).join("") : empty("아직 부른 적이 없어요.")}</section>
      <section class="tm-card">${h2("이 숫자를 믿는 법")}
        <p class="tm-sub">이 장부는 각 회사가 답과 함께 알려 준 토큰 수에 총무의 값을 곱한 어림입니다. 실제 청구액은 각 회사 화면이 기준입니다.</p>
        ${kv("넘기 전에 멈춤", "한 번 부를 때의 최악 비용을 미리 빼 보고, 총 한도나 하루 한도를 넘을 것 같으면 부르지 않습니다")}
        ${kv("답 길이 상한", `한 번에 ${c.limits.out_max.toLocaleString()} 토큰까지. 부르는 쪽에도 같은 상한을 겁니다`)}
        ${kv("횟수 상한", `팀마다 하루 ${c.limits.calls_day}번, 한 시간 ${c.limits.calls_hour}번`)}
        ${kv("실패했을 때", `${c.limits.retry}분 쉬었다가 다시. 답을 못 받은 호출은 청구됐다고 보고 최악 비용으로 적습니다`)}
        ${kv("가장 확실한 한도", "OpenAI는 선불 충전에 자동 충전을 꺼 두면 충전액 이상 나가지 않습니다. 구글은 결제 계정을 연결하지 않으면 무료 등급 안에서만 됩니다")}
        <div class="tm-btns"><a class="tm-btn" href="https://platform.openai.com/usage" target="_blank" rel="noopener">OpenAI 실제 사용액</a><a class="tm-btn" href="https://aistudio.google.com/usage" target="_blank" rel="noopener">구글 실제 사용량</a></div></section></div>`;
  }

  function pubView(v) {
    const tab = (k, t) => `<button type="button" class="tm-pill ${v.which === k ? "lime" : "dk"}" data-act="which" data-k="${k}">${t}</button>`;
    const NV = { posted: ["네이버 올라감", ""], wait: ["네이버 차례 대기", "lime"], warn: ["네이버 멈춤", "bad"], ready: ["네이버 아직", "bad"], none: ["네이버판 없음", ""] };
    const row = (r) => `<div class="tm-pub"><div class="tm-row"><span class="tm-meta">${md(r.published)} ${hm(r.published)} 발행${r.published && r.published.slice(0, 10) === v.today ? " · 오늘" : ""}</span><span>${pill(NV[r.naver][0], NV[r.naver][1])} ${origin(r.origin)}</span></div>
      <b>${esc(r.title)}</b><span class="tm-meta">조회 ${r.views == null ? "아직 없음" : r.views.toLocaleString() + "회"}</span>
      ${r.naver === "warn" ? `<p class="tm-warn">네이버에는 아직 안 올라갔어요. 출처에서 확인되지 않은 숫자(${esc(r.warn.join(", "))})가 있어 사장 확인이 필요합니다.</p>` : r.naver === "ready" ? `<p class="tm-warn">네이버에는 아직 안 올라갔어요. 글 화면에서 '네이버에 발행'을 눌러야 합니다.</p>` : ""}
      <div class="tm-btns">${r.naver_url ? `<a class="tm-btn main" href="${esc(r.naver_url)}" target="_blank" rel="noopener">네이버에서 보기</a>` : ""}${r.blog_url ? `<a class="tm-btn${r.naver_url ? "" : " main"}" href="${esc(r.blog_url)}" target="_blank" rel="noopener">블로그스팟에서 보기</a>` : ""}${r.naver === "warn" || r.naver === "ready" ? `<a class="tm-btn" href="#blog/post?id=${r.id}">글 화면에서 확인</a>` : ""}<a class="tm-btn" href="#team/trail?post=${r.id}">이력</a></div></div>`;
    return head("발행한 글", "실제로 올라간 글입니다. 네이버에 올라갔는지는 글마다 표시합니다.", tab("team", `팀 ${v.count.team}`) + tab("solo", `기존 ${v.count.solo}`) + tab("all", `전체 ${v.count.team + v.count.solo}`), "발행한 글") + `<div class="tm-body">
      ${v.wait.length ? `<section class="tm-card tm-list">${h2("발행 대기", `${v.wait.length}편`)}${v.wait.map((w) => `<div><span><b>${esc(w.title)}</b><br><span class="tm-meta">검수 통과. 발행 간격(30분 이상)에 맞춰 차례로 올라갑니다</span></span>${pill("대기", "lime")}</div>`).join("")}</section>` : ""}
      <section class="tm-card">${h2(v.which === "team" ? "블로그(팀)이 발행한 글" : v.which === "solo" ? "기존 블로그가 발행한 글" : "발행한 글 전체", `${v.rows.length}편`)}
        ${v.rows.length ? v.rows.map(row).join("") : empty(v.which === "team" ? "팀이 발행한 글이 아직 없어요. 검수팀이 통과시키면 여기에 올라옵니다." : "발행한 글이 아직 없어요.")}</section>
      <p class="tm-meta tm-pad">최근 100편까지 보입니다. 두 쪽의 성적 비교는 회사 › 실적에 있어요.</p></div>`;
  }

  const VIEW = { office, cost: costView, pub: pubView, drafts, draft, appr, meet, report, log: logView, co, people, stats, lib, admin, trail };
  async function fetchView() {
    const s = T.sub;
    if (s === "trail") return Object.assign(await api("POST", "/api/team/trail", { id: Number(T.arg.post) }), { teams: {}, now: "" });
    const q = s === "draft" ? `?id=${Number(T.arg.id)}` : s === "report" && T.arg.day ? `?day=${encodeURIComponent(T.arg.day)}` : s === "stats" ? `?days=${T.days}` : s === "pub" ? `?which=${T.which}`
      : s === "log" ? `?day=${encodeURIComponent(T.log.day)}&team=${T.log.team}${T.log.fail ? "&fail=1" : ""}&q=${encodeURIComponent(T.log.q)}` : "";
    return GET(`/api/team/${s}${q}`);
  }
  // 아래 탭 아이콘 오른쪽 위의 숫자: 결재 대기 · 아직 안 본 실패 · 안 읽은 보고
  function badges(b) {
    if (!b) return;
    document.querySelectorAll(".tabbar .tm-bdg").forEach((x) => x.remove());
    for (const [k, n] of [["appr", b.appr], ["log", b.log], ["co", b.co]]) {
      const a = n > 0 && document.querySelector(`.tabbar a[href="#team/${k}"]`);
      if (a) a.insertAdjacentHTML("beforeend", `<i class="tm-bdg" aria-label="확인할 것 ${n}건">${n > 99 ? "99+" : n}</i>`);
    }
  }
  async function draw(keepForm) {
    const host = $("#tmApp");
    if (!host) return;
    const a = document.activeElement, busy = a && host.contains(a) && ["INPUT", "TEXTAREA"].includes(a.tagName);
    if (keepForm && (busy || [...host.querySelectorAll("textarea,input[type=text],input[type=password]")].some((x) => x.value && x.id !== "tmLogIn"))) return;      // 쓰는 중이면 다시 그리지 않는다
    T.v = await fetchView();
    const y = window.scrollY;
    host.innerHTML = VIEW[T.sub](T.v);
    badges(T.v.badges);
    if (keepForm) window.scrollTo(0, y);
  }
  const post = async (act, body, msg) => { const r = await api("POST", `/api/team/${act}`, body); if (msg) toast(msg); await draw(); return r; };
  // ---------- 내가 직접(v7.09): 조사팀이 연결이 안 되거나 작성팀 예약 시간을 기다리기 싫을 때, 대화창에 직접 묻고 답을 붙여 넣는다 ----------
  const H = { k: "C", v: null, q: null, msg: "" };
  async function copyPlain(text, ok) {
    try { await navigator.clipboard.writeText(text); toast(ok); return true; } catch (e) {
      const ta = document.createElement("textarea");
      ta.value = text; ta.setAttribute("readonly", ""); ta.style.cssText = "position:fixed;opacity:0;top:0";
      document.body.appendChild(ta); ta.select(); ta.setSelectionRange(0, text.length);
      let done = false;
      try { done = document.execCommand("copy"); } catch (x) { /* 안 되는 브라우저 */ }
      ta.remove(); toast(done ? ok : "복사하지 못했어요. 글을 길게 눌러 복사해 주세요", !done); return done;
    }
  }
  const handStep = (n, title, body) => `<div class="tm-hs"><b><i>${n}</i>${esc(title)}</b>${body}</div>`;
  function handHtml() {
    const v = H.v, chat = `<a class="tm-btn" href="${esc(v.chat)}" target="_blank" rel="noopener">대화창 열기</a>`;
    if (H.k === "C") {
      const q = H.q;
      return `<div class="tm-help tm-hand"><p>조사팀(제미나이) 대신 대화창에 직접 묻고, 받은 답을 붙여 넣으면 조사팀이 고른 것처럼 작성팀에 맡깁니다. 경비는 들지 않습니다.${v.c_why ? ` 지금 조사팀: <b>${esc(v.c_why)}</b>` : ""}</p>
        ${H.msg ? `<p class="tm-hmsg">${esc(H.msg)}</p>` : ""}
        ${handStep(1, "질의문 받기", q ? `<textarea class="tm-hq" readonly rows="5">${esc(q.prompt)}</textarea><div class="tm-btns"><button type="button" class="tm-btn main" data-h="copyc">질의문 복사</button>${chat}</div>`
          : `<p class="tm-meta">오늘 남은 몫 ${v.c_left}편${v.c_left ? "" : v.c_more ? " — 받으면 오늘 한 편을 더 맡깁니다" : " — 오늘은 더 맡길 수 없어요"}</p><div class="tm-btns"><button type="button" class="tm-btn main" data-h="askc"${!v.c_left && !v.c_more ? " disabled" : ""}>질의문 받기</button></div>`)}
        ${q ? handStep(2, "받은 답 붙여 넣기", `<textarea class="tm-in tm-ha" id="tmHandC" rows="5" placeholder="대화창 답을 통째로 붙여 넣어도 돼요"></textarea><div class="tm-btns"><button type="button" class="tm-btn main" data-h="ansc">답 넣기</button></div>`) : ""}</div>`;
    }
    const asks = v.asks, arts = v.arts || [];
    const artHtml = arts.length ? `<p><b>대표 그림을 기다리는 글</b> — 원고는 들어왔고 그림만 남았어요. 그림이 들어오면 1분 안에 검수팀이 봅니다.</p>` + arts.map((a) => `<section class="tm-ha-card"><div class="tm-row"><b>${esc(a.title || "제목 없음")}</b><span class="tm-pill dk">${a.must ? "그림 필수" : "대표 그림"}</span></div>
        <div class="tm-btns"><button type="button" class="tm-btn main" data-h="copyart" data-id="${a.post}">그림 설명 복사</button><a class="tm-btn" href="https://fish.audio/ko/app/image-video/" target="_blank" rel="noopener">fish.audio 열기</a></div>
        <input class="tm-in tm-ha" id="tmArtU${a.post}" type="url" inputmode="url" placeholder="만든 그림 주소(https://…) 붙여 넣기">
        <div class="tm-btns"><button type="button" class="tm-btn" data-h="arturl" data-id="${a.post}">주소로 넣기</button><label class="tm-btn">사진으로 넣기<input type="file" accept="image/*" hidden data-artfile="${a.post}"></label></div></section>`).join("") : "";
    return `<div class="tm-help tm-hand">${artHtml}<p>작성팀 예약 확인(다음 ${esc(v.a_next)})을 기다리지 않고, 요청문을 대화창에 붙여 넣어 받은 글을 직접 넣습니다. 복사한 요청은 1시간 동안 작성팀에 넘기지 않습니다. 삽화는 작성팀이 다음 확인 때 만듭니다.</p>
      ${H.msg ? `<p class="tm-hmsg">${esc(H.msg)}</p>` : ""}
      ${asks.length ? asks.map((a) => `<section class="tm-ha-card"><div class="tm-row"><b>${esc(a.title || "제목 없음")}</b><span class="tm-pill dk">${esc(a.kind)}</span></div>
        ${a.busy ? `<p class="tm-meta">작성팀이 지금 쓰고 있어요. 직접 쓰면 먼저 넣은 쪽이 들어갑니다.</p>` : a.mine ? `<p class="tm-meta">내가 쓰는 중</p>` : ""}
        <div class="tm-btns"><button type="button" class="tm-btn main" data-h="copya" data-id="${a.id}">요청문 복사</button>${chat}</div>
        <textarea class="tm-in tm-ha" id="tmHandA${a.id}" rows="3" placeholder="받은 답을 통째로 붙여 넣기"></textarea>
        <div class="tm-btns"><button type="button" class="tm-btn" data-h="ansa" data-id="${a.id}">답 넣기</button></div></section>`).join("")
        : `<p class="tm-meta">지금 작성팀 몫으로 열린 글 요청이 없어요. 조사팀이 글감을 맡기면 여기에 나옵니다.</p>`}</div>`;
  }
  async function handFile(e) {                // 사진으로 넣기: 휴대폰 사진첩에서 고른 그림
    const f = e.target.files && e.target.files[0], id = Number(e.target.dataset.artfile);
    if (!f) return;
    if (f.size > 12e6) { toast("12MB 이하 그림만 넣을 수 있어요", true); return; }
    const data = await new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = no; r.readAsDataURL(f); });
    toast("그림을 올리는 중이에요");
    H.v = await api("POST", "/api/team/hand_art", { post: id, data });
    H.msg = "그림을 넣었어요. 1분 안에 검수팀이 봅니다"; toast(H.msg); handDraw(); draw();
  }
  const handDraw = () => openSheet(H.k === "C" ? "조사팀 대신 내가 묻기" : "작성팀 대신 내가 쓰기", handHtml(), (body) => { const g = (fn) => (e) => { Promise.resolve(fn(e)).catch((err) => { if (!err.shown) toast(err.message, true); }); }; body.onclick = g(handClick); body.onchange = (e) => { if (e.target.dataset.artfile) g(handFile)(e); }; });
  async function handOpen(k) {
    H.k = k; H.q = null; H.msg = "";
    H.v = await api("POST", "/api/team/hand", {});
    handDraw();
  }
  async function handClick(e) {
    const b = e.target.closest("[data-h]");
    if (!b) return;
    const h = b.dataset.h, id = Number(b.dataset.id);
    if (h === "copyc") return copyPlain(H.q.prompt, "질의문을 복사했어요. 대화창에 붙여 넣어 주세요");
    if (h === "copyart") return copyPlain((H.v.arts.find((x) => x.post === id) || {}).prompt || "", "그림 설명을 복사했어요. fish.audio 이미지 칸에 붙여 넣어 주세요");
    if (h === "copya") {
      const a = H.v.asks.find((x) => x.id === id);
      await copyPlain(a.prompt, "요청문을 복사했어요. 대화창에 붙여 넣어 주세요");
      await api("POST", "/api/team/hand_take", { ask: id }); a.mine = true; return;
    }
    b.disabled = true;
    try {
      if (h === "askc") {
        b.textContent = "만드는 중";
        const r = await api("POST", "/api/team/hand_c", {});
        H.q = r.prompt ? r : null; H.msg = r.prompt ? "" : r.msg;
      } else if (h === "ansc") {
        const t = $("#tmHandC").value.trim();
        if (t.length < 5) { toast("받은 답을 붙여 넣어 주세요", true); return; }
        b.textContent = "넣는 중";
        const r = await api("POST", "/api/team/hand_c", { text: t });
        H.q = r.prompt ? r : null; H.msg = r.msg || "";
        if (r.asks) H.v = r;
        toast(r.msg || "넣었어요");
      } else if (h === "arturl") {
        const u = $("#tmArtU" + id).value.trim();
        if (!/^https:\/\//.test(u)) { toast("https 로 시작하는 그림 주소를 붙여 넣어 주세요", true); return; }
        b.textContent = "넣는 중";
        H.v = await api("POST", "/api/team/hand_art", { post: id, url: u });
        H.msg = "그림을 넣었어요. 1분 안에 검수팀이 봅니다"; toast(H.msg);
      } else if (h === "ansa") {
        const t = $("#tmHandA" + id).value.trim();
        if (t.length < 20) { toast("받은 답을 붙여 넣어 주세요", true); return; }
        b.textContent = "넣는 중";
        H.v = await api("POST", "/api/team/hand_answer", { ask: id, text: t });
        H.msg = "넣었어요. 검수팀이 1~3분 안에 봅니다"; toast(H.msg);
      }
      handDraw(); draw();
    } finally { if (b.isConnected) b.disabled = false; }
  }
  async function onClick(e) {
    const j = e.target.closest("[data-logteam],[data-logfail],[data-logday]");
    if (j) { T.log = { day: j.dataset.logday || "", team: j.dataset.logteam || "", fail: j.dataset.logfail ? 1 : 0, q: "" }; return; }
    const b = e.target.closest("[data-act]");
    if (!b) return;
    const d = b.dataset;
    if (d.act === "logteam") { T.log.team = d.k; T.log.fail = 0; return draw(); }
    if (d.act === "logfail") { T.log.fail = T.log.fail ? 0 : 1; return draw(); }
    if (d.act === "logday") { const t = new Date((T.v.day || "") + "T12:00:00"); t.setDate(t.getDate() + Number(d.d)); T.log.day = t.toISOString().slice(0, 10); return draw(); }
    if (d.act === "days") { T.days = Number(d.n); return draw(); }
    if (d.act === "which") { T.which = d.k; return draw(); }
    if (d.act === "help") { const h = HELP[d.k]; return openSheet(h[0], `<div class="tm-help">${h[1]}<p class="tm-help-x">사이트 화면이 바뀌면 메뉴 이름이 조금 다를 수 있습니다.</p></div>`); }
    b.disabled = true;
    try {
      if (d.act === "mode") {
        if (d.on !== "1" && !confirm("기존 블로그 모드를 끌까요? 선별과 예약 작업 글쓰기가 멈춥니다. 이미 쓴 글은 그대로 있고 직접 승인할 수 있어요.")) return;
        await post("mode", { mode: d.m, on: d.on === "1" }, d.on === "1" ? "기존 블로그 모드를 켰어요" : "기존 블로그 모드를 껐어요");
      } else if (d.act === "power") {
        if (d.on === "1" && !confirm("업무를 시작할까요? 검수팀이 통과시킨 글은 사장 승인 없이 발행 대기열로 갑니다.")) return;
        await post("power", { on: d.on === "1" }, d.on === "1" ? "업무를 시작했어요" : "모든 업무를 멈췄어요");
      } else if (d.act === "decide") {
        const op = $("#tmOp" + d.id);
        if (d.do === "discard" && !confirm("이 글을 버릴까요?")) return;
        await post("decide", { id: Number(d.id), action: d.do, opinion: op ? op.value : "" }, "결재했어요");
      } else if (d.act === "pass") { if (confirm("검수팀 없이 직접 통과시켜 발행 대기열에 올릴까요?")) await post("pass", { id: Number(d.id) }, "통과시켰어요");
      } else if (d.act === "hold") { if (confirm("이 글의 발행을 멈출까요?")) await post("hold", { id: Number(d.id) }, "발행을 멈췄어요");
      } else if (d.act === "rate") { const i = $("#tmRate" + d.k); await post("rate", { team: d.k, good: d.good === "1", text: i ? i.value : "" }, "평가를 남겼어요");
      } else if (d.act === "note") { await post("note_set", { id: Number(d.id), pin: d.pin == null ? null : d.pin === "1", off: d.off == null ? null : d.off === "1" });
      } else if (d.act === "more") { if (confirm("오늘 글 한 편을 더 맡길까요? 조사팀이 글감을 하나 더 고릅니다.")) await post("more", {}, "한 편 더 맡겼어요. 조사팀이 곧 고릅니다");
      } else if (d.act === "hand") { await handOpen(d.k);
      } else if (d.act === "run") {           // 지금 실행(v7.06): 함께 줄 지시를 적을 수 있다(작성팀은 지시가 꼭 있어야 함)
        const txt = prompt(d.k === "A" ? "작성팀에 남길 지시를 적어 주세요. 다음 확인 때 읽고 합니다." : `${NAME[d.k]}이 지금 바로 일합니다. 함께 줄 지시가 있으면 적어 주세요(비워 두어도 됩니다).`, "");
        if (txt === null) return;
        if (d.k === "A" && txt.trim().length < 2) return toast("지시를 적어 주세요");
        b.textContent = "부르는 중";
        const r = await post("run", { team: d.k, text: txt.trim() });
        if (r && r.ran) toast(r.ran.msg);
      } else if (d.act === "retry") {
        b.textContent = "연결해 보는 중";
        const r = await post("retry", { team: d.k });
        toast(r.retry && r.retry.ok ? `${NAME[d.k]} 다시 연결됐어요` : `아직 안 돼요: ${(r.retry && r.retry.why) || "다시 해 주세요"}`);
      } else if (d.act === "keydel") { if (confirm("연결 키를 지울까요?")) await post("key", { team: d.k, key: "" }, "키를 지웠어요"); }
    } finally { if (b.isConnected) b.disabled = false; }
  }
  async function onSubmit(e) {
    e.preventDefault();
    const f = e.target, i = f.querySelector("input");
    if (f.id === "tmOrder") { const t = i.value; i.value = ""; await post("order", { text: t }, "지시를 보냈어요"); }
    else if (f.id === "tmMeet") { const t = i.value; i.value = ""; toast("회의를 여는 중이에요. 1분쯤 걸려요"); await post("meet", { topic: t }, "회의록이 올라왔어요"); }
    else if (f.id === "tmNote") { const t = i.value; i.value = ""; await post("note", { text: t }, "노트를 더했어요"); }
    else if (f.id === "tmLogQ") { T.log.q = i.value.trim(); await draw(); }
    else if (f.dataset.keyform) { const k = i.value; i.value = ""; await post("key", { team: f.dataset.keyform, key: k }, "키를 저장했어요"); }
  }
  async function onChange(e) {
    const k = e.target.dataset && e.target.dataset.cfg;
    if (!k) return;
    try { await api("POST", "/api/team/cfg", { cfg: { [k]: e.target.value } }); toast("저장했어요"); }
    catch (err) { toast(err.message, true); err.shown = true; await draw(); throw err; }
  }

  pages.team = {
    every: 20000,
    async mount(h) {
      T.sub = VIEW[h.sub] ? h.sub : "office";
      T.arg = { id: h.params.get("id"), day: h.params.get("day"), post: h.params.get("post") };
      const sub = !["office", "drafts", "appr", "meet", "log", "co"].includes(T.sub);
      setTop("블로그(팀)", sub ? { back: T.sub === "draft" ? "#team/drafts" : T.sub === "trail" ? "#team/stats" : "#team/co" } : {});
      view.innerHTML = `<div class="tm-app" id="tmApp"><p class="tm-none">불러오는 중…</p></div>`;
      const host = $("#tmApp"), safe = (fn) => (e) => { Promise.resolve(fn(e)).catch((err) => { if (!err.shown) toast(err.message, true); }); };
      host.addEventListener("click", safe(onClick));
      host.addEventListener("submit", safe(onSubmit));
      host.addEventListener("change", safe(onChange));
      host.addEventListener("toggle", (e) => { const d = e.target; if (d.dataset && d.dataset.det) T.det[d.dataset.det] = d.open; }, true);
      await draw();
    },
    async refresh() {
      if (document.querySelector("#tmApp details[open]") && T.sub !== "draft") return;
      try { await draw(true); } catch (e) { if (e instanceof Locked || e instanceof NeedConnect) throw e; }
    },
  };
})();
