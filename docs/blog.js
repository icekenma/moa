"use strict";
/* 블로그 앱(우석World, v5.74): 이슈형 반자동 블로그. 앱이 요청문을 만들고 → Claude 대화창에 붙여 넣고 → 답을 앱에 붙여 넣으면
   검수·발행·채널 문구까지 이어진다. AI API를 부르지 않는다. 서버는 moa/blog.py(/api/blog). 비밀값(구글·쓰레드 토큰)은 화면에 오지 않는다. */
(function () {
  const IC = {
    today: '<path d="M4 6h16M4 12h10M4 18h7"/><path d="M17 15l2 2 4-4"/>',
    posts: '<path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5M9 13h7M9 17h5"/>',
    chan: '<circle cx="6" cy="12" r="2.5"/><circle cx="18" cy="6" r="2.5"/><circle cx="18" cy="18" r="2.5"/><path d="M8.2 10.9l7.6-3.8M8.2 13.1l7.6 3.8"/>',
    guide: '<path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z"/><path d="M4 19V5M9 8h6"/>',
    stats: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
    log: '<path d="M8 6h12M8 12h12M8 18h12"/><circle cx="4" cy="6" r="1.2"/><circle cx="4" cy="12" r="1.2"/><circle cx="4" cy="18" r="1.2"/>',
    lab: '<path d="M3 17l5-5 4 3 8-9"/><path d="M15 6h5v5"/><circle cx="8" cy="12" r="1.3"/><circle cx="12" cy="15" r="1.3"/>',
  };
  const svg = (p, s = 18, w = 2) => `<svg width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${p}</svg>`;

  addApp({
    id: "blog", name: "블로그", desc: "이슈 글 쓰기·발행", home: "#blog", secs: ["blog"],
    icon: '<path d="M6 3h9l4 4v14H6z"/><path d="M15 3v4h4M9 12h7M9 16h5"/>',
    tabs: [["blog/today", "오늘", IC.today], ["blog/posts", "글", IC.posts], ["blog/chan", "채널", IC.chan], ["blog/log", "로그", IC.log], ["blog/stats", "통계", IC.stats], ["blog/lab", "개선", IC.lab]],
    skin: { meta: "#0B2B30", vars: { "--deep": "#0B2B30", "--deep2": "#12404A", "--bg": "#E9EFEB", "--hl": "#D4F25C", "--solid": "#0B2B30",
      "--on-deep": "#E6F0EC", "--on-deep2": "#9DB8B4", "--on-deep-strong": "#FFFFFF", "--sub-bg": "rgba(255,255,255,.08)" } },
    tile: { bg: "linear-gradient(155deg,#12404A 0%,#0B2B30 70%)", ink: "#FFFFFF", sub: "#BFD6D1", accent: "#D4F25C" },
    badge: (d) => (d ? d.pending : 0),
    live: (d) => (!d ? [] : [d.solo === false ? "자동 글쓰기 꺼짐" : d.asks ? `대화창 요청 ${d.asks}건` : d.pending ? `승인 대기 ${d.pending}편` : d.reviewing ? `검수 중 ${d.reviewing}편` : "오늘 할 일 없음",
      `오늘 발행 ${d.today}/${d.cap}${d.target === "local" ? " · 테스트 저장" : ""}`]),
    art: () => `<svg viewBox="0 0 120 120" fill="none" aria-hidden="true"><rect x="26" y="18" width="62" height="80" rx="8" stroke="#fff" stroke-width="5"/>
      <path d="M38 42h38M38 56h38M38 70h22" stroke="#fff" stroke-width="5" stroke-linecap="round"/><path d="M70 92l26-26 10 10-26 26H70z" fill="currentColor"/></svg>`,
  });

  const B = { v: null, sub: "today", tab: "pending", post: null, open: {}, picks: null, det: {} };
  const STATUS = { pending: ["승인 대기", "wait"], approved: ["발행 예정", "go"], publishing: ["발행 중", "go"], published: ["발행됨", "done"],
    rejected: ["반려", "off"], expired: ["만료", "off"], failed: ["발행 실패", "bad"] };
  const LEVEL = { pass: ["점검 통과", "pass"], warn: ["확인 필요", "warn"], fail: ["점검 실패", "fail"] };    // 앱의 자동 점검(규칙·숫자). 검수팀(챗GPT) 결과와 헷갈리지 않게 v7.24부터 '점검'
  const rvPill = (R) => R.busy ? pill(`검수 중${R.round > 1 ? ` · ${R.round}차` : ""}`, "go") : R.fixed ? pill("검수 의견 반영 · 직접 확인", "pass") : R.passed ? pill("검수팀 통과 · 직접 확인", "pass") : pill("검수팀 의견 있음", "warn");
  const ANGLE_ICON = { "신청방법": "✍︎", "대상조회": "⌕", "금액계산": "₩", "일정정리": "◷", "변경점": "↻", "대처요령": "!", "비교": "⇄" };
  const hm = (s) => (s ? s.slice(11, 16) : "");
  // 예정 시각을 '오늘 14:30 · 1시간 20분 뒤'처럼. 지났으면 '곧'
  const whenLeft = (iso) => {
    if (!iso) return "";
    const t = new Date(iso), m = Math.round((t - Date.now()) / 60000), same = t.toDateString() === new Date().toDateString();
    const day = same ? "오늘" : `${t.getMonth() + 1}/${t.getDate()}`, hhmm = iso.slice(11, 16);
    if (m <= 1) return `${day} ${hhmm} · 곧`;
    return `${day} ${hhmm} · ${m >= 60 ? `${Math.floor(m / 60)}시간${m % 60 ? ` ${m % 60}분` : ""}` : `${m}분`} 뒤`;
  };
  const leftOnly = (iso) => { const m = Math.round((new Date(iso) - Date.now()) / 60000); return m <= 0 ? "곧" : m >= 60 ? `${Math.floor(m / 60)}시간${m % 60 ? ` ${m % 60}분` : ""}` : `${m}분`; };
  const md = (s) => (s ? `${Number(s.slice(5, 7))}/${Number(s.slice(8, 10))}` : "");
  const pill = (txt, cls) => `<span class="bl-pill ${cls}">${esc(txt)}</span>`;

  async function copyText(text, ok) {
    try { await navigator.clipboard.writeText(text); toast(ok || "복사했어요"); return true; }
    catch (e) {
      const ta = document.createElement("textarea");
      ta.value = text; ta.setAttribute("readonly", ""); ta.style.cssText = "position:fixed;opacity:0;top:0";
      document.body.appendChild(ta); ta.select(); ta.setSelectionRange(0, text.length);
      let done = false;
      try { done = document.execCommand("copy"); } catch (x) { /* 안 되는 브라우저 */ }
      ta.remove();
      toast(done ? (ok || "복사했어요") : "복사하지 못했어요. 글을 길게 눌러 복사해 주세요", !done);
      return done;
    }
  }
  // 네이버 스마트에디터에 붙일 때 굵기·소제목이 살아 있게 HTML로 복사(안 되면 글자만)
  async function copyRich(html, text, ok) {
    try {
      if (!window.ClipboardItem) throw new Error("no");
      await navigator.clipboard.write([new ClipboardItem({ "text/html": new Blob([html], { type: "text/html" }), "text/plain": new Blob([text], { type: "text/plain" }) })]);
      toast(ok || "서식째 복사했어요");
    } catch (e) { await copyText(text, (ok || "복사했어요") + " (글자만)"); }
  }

  // ---------- 대화창 요청 카드: 실제 순서가 있는 3단계 ----------
  const KIND_HELP = {
    triage: "오늘 모은 이슈 중 글로 쓸 만한 것을 골라 달라는 요청이에요",
    article: "자료를 찾아 확인하고 글까지 쓰는 요청이에요. 웹 검색이 켜진 대화창에서 하세요",
    rewrite: "검수에서 걸린 점을 고쳐 다시 써 달라는 요청이에요",
    naver: "네이버용으로 다시 쓴 원고(제목·구성 다르게)를 받는 요청이에요",
  };
  function askCard(a) {
    const st = B.open[a.id] || 0;   // 0: 복사 전 · 1: 복사함 · 2: 붙여넣기 칸 열림
    const step = (n, title, body, on) => `<li class="bl-step${on ? " now" : ""}${st > n ? " done" : ""}"><span class="bl-sn">${st > n ? "✓" : n + 1}</span><div><b>${title}</b>${body}</div></li>`;
    return `<article class="bl-ask" data-ask="${a.id}">
      <header><span class="bl-kind k-${a.kind}">${esc(a.kind_name)}</span><h3>${esc(a.label || "")}</h3><button type="button" class="bl-x" data-cancel="${a.id}" aria-label="이 요청 취소">${svg('<path d="M6 6l12 12M18 6L6 18"/>', 16)}</button></header>
      <p class="bl-sub">${esc(KIND_HELP[a.kind] || "")}</p>
      ${a.error ? `<p class="bl-err">지난번 붙여 넣은 답: ${esc(a.error)}</p>` : ""}
      <ol class="bl-steps">
        ${step(0, "요청문 복사", `<button type="button" class="bl-btn ${st === 0 ? "main" : ""}" data-copy="${a.id}">요청문 복사 <small>${(a.prompt.length / 1000).toFixed(1)}천 자</small></button>`, st === 0)}
        ${step(1, "Claude 대화창에 붙여 넣기", `<a class="bl-btn ${st === 1 ? "main" : ""}" href="${esc((B.v && B.v.cfg.chat_url) || "https://claude.ai/new")}" target="_blank" rel="noopener" data-went="${a.id}">${B.v && B.v.cfg.chat_url ? "고정 대화방 열기" : "새 대화 열기"}</a>`, st === 1)}
        ${step(2, "받은 답 전체를 붙여 넣기", `<textarea class="bl-paste" id="blAns${a.id}" rows="${st >= 2 ? 6 : 2}" placeholder="대화창 답을 설명까지 통째로 붙여 넣어도 돼요" aria-label="받은 답"></textarea>
          <button type="button" class="bl-btn ${st >= 1 ? "main" : ""}" data-answer="${a.id}">앱에 반영</button>`, st >= 1)}
      </ol></article>`;
  }

  // ---------- 묶음 요청(v6.08): 열린 요청을 한 번에 복사하고 답도 한 번에 반영 ----------
  const BUNDLE_ARTICLES = 2;        // 글 작성은 한 묶음에 2건까지(3건씩 묶었더니 답이 기준 분량의 절반으로 줄었다, 2026-12-07)
  function bundleAsks(asks) {
    let n = 0;
    return asks.filter((a) => a.kind !== "article" || ++n <= BUNDLE_ARTICLES);
  }
  function bundleText(list) {
    return `[우석World 블로그 · 묶음 요청 ${list.length}건]
아래 ${list.length}개의 요청을 위에서부터 차례로, 서로 섞지 말고 따로따로 처리합니다. 각 요청의 규칙과 답변 형식은 그 요청문에 적힌 대로입니다.

■ 답하는 방법
- 답 전체를 코드블록 하나에 담습니다. 그 안은 요청 순서대로 답 ${list.length}개가 든 JSON 배열 하나입니다: [ {첫 요청의 답}, {둘째 요청의 답}, … ]
- 코드블록을 여러 개로 나누지 않고, 코드블록 밖에는 아무 설명도 쓰지 않습니다(한 번만 복사해서 붙여 넣기 위해서입니다).
- 배열 안 각 답의 모양은 그 요청문이 정한 "답변 형식" 그대로입니다. 맨 앞 번호 키(issue_id 또는 post_id)는 요청문에 적힌 값 그대로 둡니다(앱이 이 번호로 어느 요청의 답인지 맞춥니다).
- 글 작성 요청은 요청마다 따로 웹 검색을 합니다. 한 요청의 사실을 다른 요청의 글에 쓰지 않습니다.
- 묶음이라고 줄여 쓰지 않습니다. 요청문마다 정한 분량(글 본문 1,500자 이상, 네이버판 2,500자 이상)을 각각 지킵니다. 분량이 모자라면 앱이 보강 요청을 다시 만듭니다.
- 길이 때문에 한 번에 다 못 내면, 끝낸 답까지만 넣고 배열을 닫습니다. "계속"이라고 하면 남은 답만 같은 방식(코드블록 하나, 배열 하나)으로 냅니다.

${list.map((a, i) => `━━━━━━━━ 요청 ${i + 1}/${list.length} (${a.kind_name}) ━━━━━━━━\n${a.prompt}`).join("\n\n")}`;
  }
  function bundleCard(asks) {
    if (asks.length < 2) return "";
    const list = bundleAsks(asks), st = B.open.bundle || 0, len = bundleText(list).length;
    const cnt = (k) => list.filter((a) => a.kind === k).length, fix = cnt("rewrite") + cnt("naver");
    const head = [cnt("triage") ? `이슈 선별 ${cnt("triage")}건` : "", cnt("article") ? `새 글 ${cnt("article")}건` : "", fix ? `받은 글 보강 ${fix}건` : ""].filter(Boolean).join(" · ");
    const tag = { triage: "선별", article: "새 글", rewrite: "보강(다시 쓰기)", naver: "글 보강" };
    const step = (n, title, body, on) => `<li class="bl-step${on ? " now" : ""}${st > n ? " done" : ""}"><span class="bl-sn">${st > n ? "✓" : n + 1}</span><div><b>${title}</b>${body}</div></li>`;
    return `<article class="bl-ask bl-bundle">
      <header><span class="bl-kind k-bundle">한 번에</span><h3>열린 요청 ${list.length}건 묶어서 처리</h3></header>
      <p class="bl-sub"><b>${head}</b></p>
      <ul class="bl-blist">${list.map((a) => `<li><span class="k-${a.kind}">${tag[a.kind] || esc(a.kind_name)}</span><em>${esc(a.label || "")}</em><button type="button" class="bl-x" data-cancel="${a.id}" aria-label="이 요청 지우기">${svg('<path d="M6 6l12 12M18 6L6 18"/>', 15)}</button></li>`).join("")}</ul>
      ${fix ? `<p class="bl-sub">보강은 이미 받은 글(승인 대기에 있는 글)이 분량 같은 기준에 못 미쳐 앱이 만든 요청이에요. 새 글이 아니에요. 보강 없이 지금 글 그대로 쓰려면 지우면 돼요.</p>
        <button type="button" class="bl-btn ghost" data-cancelfix>보강 ${fix}건 모두 지우기</button>` : ""}
      <p class="bl-sub">${""}${asks.length > list.length ? ` <b>· 글 작성은 한 번에 ${BUNDLE_ARTICLES}건까지라 남은 ${asks.length - list.length}건은 다음 묶음으로 해요</b>` : ""}</p>
      <ol class="bl-steps">
        ${step(0, "묶음 요청문 복사", `<button type="button" class="bl-btn ${st === 0 ? "main" : ""}" data-bcopy>묶음 요청문 복사 <small>${(len / 1000).toFixed(1)}천 자</small></button>`, st === 0)}
        ${step(1, "Claude 대화창에 붙여 넣기", `<a class="bl-btn ${st === 1 ? "main" : ""}" href="${esc((B.v && B.v.cfg.chat_url) || "https://claude.ai/new")}" target="_blank" rel="noopener" data-bwent>${B.v && B.v.cfg.chat_url ? "고정 대화방 열기" : "새 대화 열기"}</a>`, st === 1)}
        ${step(2, "받은 답 전체를 붙여 넣기", `<textarea class="bl-paste" id="blAnsBundle" rows="${st >= 2 ? 6 : 2}" placeholder="답 코드블록을 한 번 복사해 붙여 넣어요. 답이 나뉘어 왔으면 받은 만큼 먼저 넣어도 돼요" aria-label="받은 답"></textarea>
          <button type="button" class="bl-btn ${st >= 1 ? "main" : ""}" data-banswer>한꺼번에 반영</button>`, st >= 1)}
      </ol></article>`;
  }

  // ---------- 오늘(v6.36): 겉으로는 한 문장 + 자동 흐름 다섯 단계 + 내 차례. 나머지는 접어 둔다 ----------
  const opened = (k, def) => (k in B.det ? B.det[k] : def) ? " open" : "";
  function flowRows(v) {
    const c = v.cfg, F = v.flow || {}, A = v.auto || { now: {} }, S = v.supply || {}, last = v.last || {}, P = v.posts;
    const auto = A.on, nextAuto = auto && F.next_auto ? whenLeft(F.next_auto).split(" · ")[0].replace("오늘 ", "") : "";
    const triage = v.asks.filter((a) => a.kind === "triage").length, writeAsks = v.asks.filter((a) => a.kind !== "triage").length;
    const relaxed = v.cands.filter((x) => x.relaxed).length, nvToday = F.naver_today || 0, nb = F.next_naver;
    const collectedToday = last.at && last.at.slice(0, 10) === new Date().toLocaleDateString("sv-SE");
    return [
      { k: "모으기", st: collectedToday ? "done" : "wait",
        t: collectedToday ? `${hm(last.at)} 모음 · 새 이슈 ${last.added ?? 0}건` : `매일 ${c.daily_time}에 모아요`,
        s: S.tries ? `다시 모으기 ${S.tries}회` : (v.on ? "" : "자동 모으기 꺼짐") },
      { k: "고르기", st: triage ? "now" : v.cands.length ? "done" : S.short ? "warn" : "wait",
        t: triage ? `선별 기다림 ${triage}건` : v.cands.length ? `글감 ${v.cands.length}개${relaxed ? ` · 기준 낮춤 ${relaxed}` : ""}` : S.short ? "글감 없음" : "남은 글감 없음",
        s: triage ? (auto ? `${nextAuto} 자동 처리` : "직접 처리") : S.short ? `${S.short}개 더 필요 · 글감 지키기 작동` : v.cands.length ? "" : "오늘 쓸 만큼은 이미 골랐어요", jump: v.cands.length ? "bl-s-cands" : triage ? "bl-s-asks" : "" },
      { k: "쓰기", st: writeAsks ? "now" : !A.nolimit && A.wrote >= A.posts ? "done" : "wait",
        t: A.nolimit ? `오늘 ${A.wrote}편 · 제한 없음` : `오늘 ${A.wrote}/${A.posts}편`, s: !auto ? "자동 글쓰기 꺼짐" : writeAsks ? `요청 ${writeAsks}건 · ${nextAuto} 처리` : A.now.posts ? (v.cands.length ? `${nextAuto}에 ${A.now.posts}편` : "글감이 생기면 써요") : A.wrote >= A.posts ? "오늘 몫 끝" : `${nextAuto} 확인` },
      { k: "승인", st: P.pending.length ? "you" : P.queue.length || F.naver ? "done" : "wait",
        t: P.pending.length ? `내 차례 ${P.pending.length}편` : "대기 없음", s: c.auto_approve ? "점검 통과 글 자동 승인" : P.pending.length ? "읽고 승인" : "", jump: P.pending.length ? "bl-s-pend" : "" },
      { k: "네이버", st: nb ? "now" : nvToday ? "done" : "wait",
        t: `오늘 ${nvToday}/${c.naver_cap}편`, s: nb ? `다음 ${whenLeft(nb).split(" · ")[0].replace("오늘 ", "")}` : `간격 ${c.naver_gap_min}분`, jump: nb ? "bl-s-nq" : "" },
    ];
  }
  function today(v) {
    const c = v.cfg, P = v.posts, A = v.auto || { now: {} }, S = v.supply || {}, F = v.flow || {};
    const asks = v.asks, cands = v.cands, pend = P.pending, nq = v.naver_queue || [];
    if (!B.picks) B.picks = new Set(cands.slice(0, c.pick).map((x) => x.id));
    const rows = flowRows(v), goal = Math.max(1, A.posts || 1), nvToday = F.naver_today || 0;
    const next = F.next_auto ? whenLeft(F.next_auto).split(" · ")[0].replace("오늘 ", "") : "";
    const meN = (v.rvg || []).filter((p) => needMe(p).length).length, waitN = (v.rvg || []).length - meN;
    const onNv = (p) => !!(p.naver && p.naver.posted), qNv = P.queue.filter(onNv), qRest = P.queue.filter((p) => !onNv(p));
    const head = pend.length ? [`승인할 글 ${pend.length}편이 있어요`, "읽어 보고 승인하면 네이버까지 차례대로 올라가요"]
      : meN ? [`확인할 글 ${meN}편이 있어요`, "숫자·사진 같은 확인이 끝나야 네이버에 올라가요"]
      : !A.on ? ["자동 글쓰기가 꺼져 있어요", asks.length ? "요청문을 직접 대화창에 붙여 넣어 처리해요" : "채널 탭에서 켜면 알아서 써요"]
      : nq.length ? ["네이버 발행을 기다리는 중", `다음 글이 ${whenLeft(nq[0].eta.naver).split(" · ")[1] || "곧"} 올라가요`]
      : A.work ? ["알아서 돌아가는 중", `${next} 자동 글쓰기가 ${asks.length ? `요청 ${asks.length}건을` : `글 ${A.now.posts}편을`} 처리해요`]
      : S.short ? ["글감을 채우는 중", S.msg]
      : A.wrote >= A.posts ? ["오늘 몫을 다 썼어요", `내일 ${c.daily_time}에 다시 모아요`]
      : ["알아서 돌아가는 중", next ? `다음 확인 ${next}` : "할 일이 생기면 알려 드려요"];
    const pct = Math.min(100, Math.round((nvToday / goal) * 100));
    const supply = S.short || S.relaxed || (S.log || []).length;
    return `<section class="bl-hero bl-hero2">
        <span class="bl-live${A.on ? "" : " off"}"><i></i>${A.on ? "자동 운영" : "수동 운영"}</span>
        <div><h1>${esc(head[0])}</h1><p class="bl-hero-s">${esc(head[1])}</p></div>
        <div class="bl-goal" role="img" aria-label="오늘 네이버 발행 ${nvToday}편, 목표 ${goal}편">
          <div class="bl-goal-h"><span>오늘 네이버 <em>${nvToday > goal ? `목표 ${goal}편을 넘겼어요` : `목표 ${goal}편`}</em></span><b>${nvToday}<i>${nvToday > goal ? "편" : `/${goal}편`}</i></b></div>
          <div class="bl-goal-bar"><span style="width:${pct}%"></span></div>
        </div>
      </section>
      ${stuckCard(v)}
      ${helpCard(v)}
      ${fishCard(v)}
      ${c.target !== "blogger" ? `<p class="bl-warnline">원본 블로그가 아직 연결되지 않았어요. <a href="#blog/chan">채널에서 연결</a></p>` : ""}
      <section class="bl-run" aria-label="자동 흐름">
        <ol>${rows.map((r, i) => `<li class="f-${r.st}">${r.jump ? `<a href="#blog/today" data-jump="${r.jump}">` : "<div>"}
          <span class="bl-fdot">${r.st === "done" ? "✓" : i + 1}</span><span class="bl-fk">${r.k}</span>
          <span class="bl-ft"><b>${esc(r.t)}</b>${r.s ? `<small>${esc(r.s)}</small>` : ""}</span>${r.jump ? "</a>" : "</div>"}</li>`).join("")}</ol>
      </section>
      ${supply ? `<details class="bl-supply${S.short ? " short" : ""}"${opened("supply", false)} data-det="supply">
        <summary><span class="bl-sp-t"><b>글감 지키기</b><small>${esc(S.msg || "")}${S.relaxed ? ` · 기준 낮춤 ${S.relaxed}개` : ""}</small></span>
          ${S.next_relax ? `<span class="bl-sp-n">${new Date(S.next_relax) <= Date.now() ? "곧" : esc(hm(S.next_relax))}<small>기준 낮춤</small></span>` : ""}</summary>
        <p class="bl-sub">글감이 모자라면 ${S.every || 30}분마다 다시 모아요. 2시간째 모자라면 점수 기준을 10점, 4시간째엔 20점 낮춰 선별에서 '쓸 만하다'였던 이슈를 채택해요(최저 50점). 낮춰 채택한 글감엔 <span class="bl-tag lo">기준 낮춤</span>이 붙고, 글 검수·승인은 그대로예요.</p>
        ${(S.log || []).length ? `<ol class="bl-splog">${S.log.map((x) => `<li><time>${esc(x.at)}</time><span>${esc(x.msg)}</span></li>`).join("")}</ol>` : ""}
      </details>` : ""}
      ${pend.length ? `<section class="bl-sec" id="bl-s-pend"><h2>내 차례 · 승인 <small>${c.expire_h}시간 지나면 닫혀요${c.auto_approve ? " · 점검 통과 글은 10분 뒤 자동 승인" : ""}</small></h2>
        ${pend.filter((p) => p.level === "pass" && !p.rv).length > 1 ? `<button type="button" class="bl-btn main wide" data-bulkok>점검 통과 ${pend.filter((p) => p.level === "pass" && !p.rv).length}편 한 번에 승인</button>` : ""}
        ${pend.map(postCard).join("")}</section>` : ""}
      ${(v.rvg || []).length ? `<details class="bl-fold" id="bl-s-prep"${opened("prep", false)} data-det="prep"><summary><b>${meN ? `내 확인 필요 ${meN}편${waitN ? ` · 준비 중 ${waitN}편` : ""}` : `준비 중 ${v.rvg.length}편`}</b><small>${meN ? "확인이 필요한 글은 기다려도 넘어오지 않아요" : "삽화·한장요약·검수가 끝나면 내 차례로 와요"}</small></summary>
        ${[...v.rvg].sort((a, b) => needMe(b).length - needMe(a).length).map(prepCard).join("")}</details>` : ""}
      ${(v.fishq || []).length ? fishNote(v.fishq) : ""}
      ${asks.length ? `<details class="bl-fold" id="bl-s-asks"${opened("asks", !A.on)} data-det="asks"><summary><b>대화창 요청 ${asks.length}건</b><small>${A.on ? `${next} 자동 글쓰기가 처리해요 · 급하면 직접` : "직접 처리"}</small></summary>
        ${bundleCard(asks)}${asks.length > 1 ? `<details class="bl-more bl-each"><summary>하나씩 처리하기 (${asks.length}건)</summary>${asks.map(askCard).join("")}</details>` : asks.map(askCard).join("")}</details>` : ""}
      ${cands.length ? `<details class="bl-fold" id="bl-s-cands"${opened("cands", false)} data-det="cands"><summary><b>글감 후보 ${cands.length}개</b><small>점수 높은 순 · 자동 글쓰기가 위에서부터 써요</small></summary>
        <ul class="bl-cands">${cands.map((x) => `<li${x.relaxed ? ' class="lo"' : ""}><label><input type="checkbox" data-pick="${x.id}" ${B.picks.has(x.id) ? "checked" : ""}>
          <span class="bl-score">${x.score ?? "–"}</span><span class="bl-ct"><b>${esc(x.title_s || x.title)}</b>
          <small>${x.relaxed ? '<span class="bl-tag lo">기준 낮춤</span> ' : ""}${esc(x.angle || "")}${x.traffic ? ` · 검색 ${esc(x.traffic)}` : ""} · ${esc(x.source)}</small></span></label>
          <button type="button" class="bl-x" data-skip="${x.id}" aria-label="이 이슈 빼기">${svg('<path d="M6 6l12 12M18 6L6 18"/>', 15)}</button></li>`).join("")}</ul>
        <button type="button" class="bl-btn wide" data-articles>고른 ${B.picks.size}개 지금 글 요청 만들기</button></details>` : ""}
      ${nq.length || qRest.length ? `<details class="bl-fold" id="bl-s-nq"${opened("nq", false)} data-det="nq"><summary><b>${nq.length || qRest.length ? `발행 예정 ${Math.max(nq.length, qRest.length)}편` : `발행 예정 0편`}</b><small>네이버 간격 ${c.naver_gap_min}분 · 하루 ${c.naver_cap}편까지</small></summary>
        ${nq.length ? `<ol class="bl-tl">${nq.map((p) => `<li><time>${esc(whenLeft(p.eta.naver).split(" · ")[0])}<small>${esc(whenLeft(p.eta.naver).split(" · ")[1] || "")}</small></time><a href="#blog/post?id=${p.id}">${esc(p.title)}</a></li>`).join("")}</ol>
        ${nq[0].eta.hold ? `<p class="bl-warnline">${esc(nq[0].eta.hold)}</p>` : ""}` : ""}
        ${qRest.length ? `<div class="bl-qlist">${qRest.map(postCard).join("")}</div>` : ""}</details>` : ""}
      ${v.sched ? `<a class="bl-lab-row" href="#blog/sched"><span><b>발행 시간표 · ${v.sched.on ? `하루 ${v.sched.total}편` : "꺼짐"}</b><small>${v.sched.on ? (v.sched.next ? `다음 ${esc(v.sched.next)} ${esc(v.sched.kind)} 글` : "기다리는 글이 없어요") : "승인되는 대로 올라가요 · 종류별 시각과 편수 정하기"}</small></span>${svg('<path d="M9 6l6 6-6 6"/>', 16)}</a>` : ""}
      ${v.lab ? `<a class="bl-lab-row" href="#blog/lab"><span><b>개선 현황 · ${esc(v.lab.stage)}</b><small>${esc(v.lab.note)} · 다음 점검 ${md(v.lab.next)}${v.lab.todo ? ` · 누를 일 ${v.lab.todo}건` : ""}</small></span>${svg('<path d="M9 6l6 6-6 6"/>', 16)}</a>` : ""}
      <div class="bl-tools"><button type="button" class="bl-btn soft" data-collect>${v.on ? "지금 이슈 모으기" : "지금 이슈 모으기(자동 모으기 꺼짐)"}</button>
        <a class="bl-btn soft" href="#blog/issues">모은 이슈 전체</a></div>`;
  }

  // ---------- 도우미(v7.19): 블로그(팀)을 합친 자리. 조사팀(제미나이)·검수팀(챗GPT)을 켜고 끈다 ----------
  function helpCard(v) {
    const H = v.helpers;
    if (!H) return "";
    const row = (k, name, on, does, why, key) => `<div class="bl-hp-r${on ? " on" : ""}">
        <span class="bl-hp-t"><b>${name}</b><small>${does}</small>${on && why ? `<em>${esc(why)}</em>` : !key ? `<em>연결 키가 없어요 · 자세히에서 넣어요</em>` : ""}</span>
        <button type="button" class="bl-hp-sw" data-helper="${k}" aria-pressed="${on}" aria-label="${name} ${on ? "끄기" : "켜기"}"><i></i></button></div>`;
    const rv = (v.rvg || []).filter((p) => p.rv && p.rv.busy).length;
    return `<section class="bl-hp" aria-label="도우미">
      ${row("review", "검수팀", H.review, H.review ? `새 글을 한 번 봐요 · 의견이 있으면 자동으로 한 번 고쳐 써요${rv ? ` · 지금 ${rv}편 보는 중` : ""}` : "꺼짐 · 새 글은 내가 읽고 승인해요", H.b_why, H.b_key)}
      ${row("research", "조사팀", H.research, H.research ? `글감을 하루 ${H.daily}편 더 골라요 · 오늘 ${H.picked_today}편` : "꺼짐 · 기본 글감만 써요", H.c_why, H.c_key)}
      <a class="bl-hp-f" href="#team/office"><span>${esc(H.month_label)} 도우미 비용 <b>$${Number(H.month).toFixed(2)}</b> / $${H.cap}</span><span>자세한 기록 ›</span></a></section>`;
  }

  // v7.76: fish.audio 남은 크레딧·예상 사용 기간(사용자: "fish오디오 남은 크레딧 및 예상사용기간도 앱에 보여줘")
  // 남은 양은 그림 그리는 예약 작업이 fish.audio 화면에서 읽어 알려 주거나 내가 직접 넣는다. 하루 사용량은 실측 → 받은 그림 → 계획 순서로 어림(기준을 늘 적는다)
  function fishCard(v) {
    const F = v.fish || {}, n = (x) => Number(x || 0).toLocaleString("ko-KR");
    const md = (s) => (s ? `${+s.slice(5, 7)}/${+s.slice(8, 10)}` : "");
    const per = F.per_day ? `하루 약 <b>${n(F.per_day)}</b>` : "하루 사용량은 아직 몰라요";
    if (!F.have) {
      return `<section class="bl-fc none" aria-label="fish.audio 크레딧">
        <div class="bl-fc-h"><span class="bl-fc-k">fish.audio 크레딧</span><button type="button" class="bl-fc-in" data-fishset>남은 양 넣기</button></div>
        <p class="bl-fc-big"><b>아직 몰라요</b></p>
        <p class="bl-fc-s">${per}${F.basis ? ` · ${esc(F.basis)}` : ""}<br>그림을 그리는 작업이 fish.audio 화면의 남은 크레딧을 알려 주면 여기에 남은 기간이 나와요. 지금 아는 숫자가 있으면 직접 넣어 주세요.</p></section>`;
    }
    const days = F.days, low = days != null && days < (F.low_days || 3);
    const pct = days == null ? 0 : Math.max(3, Math.min(100, (days / 14) * 100));
    const left = days == null ? "기간은 하루 사용량이 쌓이면 나와요" : days >= 1 ? `약 <b>${days >= 10 ? Math.round(days) : days}일</b> 쓸 수 있어요 · ${md(F.until)}쯤 바닥` : `<b>하루 안에</b> 바닥날 수 있어요`;
    return `<section class="bl-fc${low ? " low" : ""}${F.stale ? " stale" : ""}" aria-label="fish.audio 크레딧">
      <div class="bl-fc-h"><span class="bl-fc-k">fish.audio 크레딧</span><button type="button" class="bl-fc-in" data-fishset>남은 양 고치기</button></div>
      <p class="bl-fc-big"><b>${F.est ? "약 " : ""}${n(F.now)}</b><i>남음</i></p>
      <p class="bl-fc-d">${left}</p>
      <div class="bl-fc-bar" role="img" aria-label="2주 기준 남은 기간"><span style="width:${pct}%"></span><em>2주</em></div>
      <p class="bl-fc-s">${per}${F.basis ? ` · ${esc(F.basis)}` : ""}<br>${md(F.at)} ${esc((F.at || "").slice(11, 16))} ${F.src === "me" ? "직접 넣은" : "작업이 알려 준"} 값 ${n(F.last)}${F.spent_since ? `에서 그 뒤 받은 그림 ${n(F.spent_since)}만큼 빼서 어림` : ""}${F.stale ? " · 이틀 넘게 새로 안 들어왔어요" : ""}</p>
    </section>`;
  }

  // v7.42: '준비 중' 글 — 기다리지 않고 내가 직접(대화창에 고쳐 쓰기 요청, fish.audio에 한장요약·삽화 요청)
  // 준비 중인 이유 가운데 사람이 해야 풀리는 것(v7.50: 기다리면 되는 것과 섞여 있어 숫자 확인 글이 닫힐 때까지 묻혀 있었다)
  const NEED_ME = /숫자 확인|지도에 없는|내 사진 확인|검수 결재/;
  const needMe = (p) => (p.prep || []).filter((x) => NEED_ME.test(x));
  function prepCard(p) {
    const can = (p.prep || []).some((x) => /다시 쓰는 중|보강 중|한장요약|삽화/.test(x)), me = needMe(p);
    return `<div class="bl-prep${me.length ? " me" : ""}">${me.length ? `<p class="bl-prep-me"><b>내 확인이 필요해요</b> ${esc(me.join(" · "))}<a href="#blog/post?id=${p.id}">글 화면에서 확인</a></p>` : ""}${postCard(p)}${can ? `<button type="button" class="bl-btn bl-prep-go" data-prephand="${p.id}">내가 직접 하기</button>` : ""}</div>`;
  }
  // 승인했는데 네이버에 올라가지 않은 글(v7.50)
  function stuckCard(v) {
    const S = v.naver_stuck || [];
    if (!S.length) return "";
    const K = { need: ["확인 필요", "wait"], fail: ["올리다 멈춤", "bad"], idle: ["안 누름", "off"] };
    return `<section class="bl-card bl-stuck"><h2>네이버에 안 올라간 글 <small>${S.length}편 · 글 화면에서 확인하고 올려요</small></h2>
      <ul>${S.slice(0, 6).map((x) => `<li><a href="#blog/post?id=${x.id}"><span><b>${esc(x.title)}</b><small>${esc(x.why)}</small></span><em class="bl-pill ${K[x.kind][1]}">${K[x.kind][0]}</em></a></li>`).join("")}</ul>
      ${S.length > 6 ? `<p class="bl-sub">외 ${S.length - 6}편은 글 › 발행 예정에서 봐요.</p>` : ""}</section>`;
  }

  function prepSheet(h) {
    const blk = (k, title, body) => `<section class="bl-ph" data-ph="${k}"><h3>${title}</h3>${body}</section>`;
    const parts = [];
    const jobs = [h.ask && "고쳐 쓰기", h.art && "대표 삽화", h.sheet && "한장요약"].filter(Boolean);
    if (h.claude) parts.push(blk("claude", "Claude에게 지금 시키기", `<p class="bl-sub">지시문을 복사해 Claude 대화창(노트북이 연결된 대화)에 붙여 넣으면, Claude가 이 글의 ${jobs.join("·")}를 바로 해요. 예약 작업을 기다리지 않아도 돼요.</p>
      <div class="bl-btns"><button type="button" class="bl-btn main" data-phcopy="claude">지시문 복사</button><a class="bl-btn" href="${esc(h.chat_url)}" target="_blank" rel="noopener">Claude 대화창 열기</a></div>`));
    const manual = [];
    if (h.ask) manual.push(`<p class="bl-sub"><b>${esc(h.ask.kind)} 요청문</b>을 대화창에 붙여 넣고 받은 답(JSON 전체)을 넣어요.</p>
      <div class="bl-btns"><button type="button" class="bl-btn" data-phcopy="ask">요청문 복사</button></div>
      <textarea class="bl-in" id="blPhAns" rows="4" placeholder="받은 답을 통째로 붙여 넣어요"></textarea>
      <button type="button" class="bl-btn wide" data-phdo="ask">답 넣기</button>`);
    if (h.sheet) manual.push(`<p class="bl-sub"><b>한장요약</b>: 그림 주소를 넣거나, 기다리지 않고 앱이 그린 한장요약으로 써요.</p>
      <input class="bl-in" id="blPhSheet" type="url" inputmode="url" placeholder="https://platform.r2.fish.audio/tasks/…" autocomplete="off">
      <div class="bl-btns"><button type="button" class="bl-btn" data-phdo="sheet">그림 넣기</button><button type="button" class="bl-btn" data-phdo="sheetoff">앱이 그린 한장요약으로 쓰기</button></div>`);
    if (h.art) manual.push(`<p class="bl-sub"><b>대표 삽화</b> 그림 주소를 넣어요.</p>
      <input class="bl-in" id="blPhArt" type="url" inputmode="url" placeholder="https://platform.r2.fish.audio/tasks/…" autocomplete="off">
      <button type="button" class="bl-btn wide" data-phdo="art">그림 넣기</button>`);
    if (manual.length) parts.push(`<details class="bl-ph bl-ph-more"><summary>직접 붙여 넣기</summary>${manual.join("")}</details>`);
    const rest = (h.why || []).filter((x) => !/다시 쓰는 중|보강 중|한장요약|삽화/.test(x));
    if (rest.length) parts.push(blk("rest", "내가 확인할 것", `<p class="bl-sub">${rest.map(esc).join(" · ")} — 글 화면에서 확인해요.</p><a class="bl-btn wide" href="#blog/post?id=${h.post}">글 화면 열기</a>`));
    return `<div class="bl-phs"><p class="bl-sub"><b>${esc(h.title)}</b></p>${parts.join("") || `<p class="bl-sub">지금 직접 할 수 있는 일이 없어요(검수 중이면 1~3분 안에 끝나요).</p>`}</div>`;
  }

  function postCard(p) {
    // v7.68: 화면의 상태는 네이버 기준. 네이버에 올라갔으면 '발행됨', 승인됐는데 아직 안 올라갔으면 '발행 예정'(블로그스팟 상황은 보여 주지 않는다)
    const nvUp = p.status === "approved" && p.naver && p.naver.posted, P_ = p.nvplan;
    const [st, sc] = nvUp ? ["발행됨", "done"] : P_ ? (P_.at ? ["발행 예정", "go"] : P_.kind === "fail" ? ["올리다 멈춤", "bad"] : ["발행 보류", "wait"]) : STATUS[p.status] || [p.status, ""], [lv, lc] = LEVEL[p.level] || ["", ""];
    const when = nvUp ? `${md(p.naver.posted)} ${hm(p.naver.posted)}` : P_ ? `승인 ${p.approved && new Date(p.approved).toDateString() !== new Date().toDateString() ? md(p.approved) + " " : ""}${hm(p.approved || p.published || "")}` : p.status === "published" ? `${md(p.published)} ${hm(p.published)}` : p.status === "approved" ? `승인 ${hm(p.approved)}` : `${md(p.created)} ${hm(p.created)}`;
    const nv = p.status !== "published" && !(p.naver && (p.naver.posted || p.naver.want)) ? "" : p.naver && p.naver.posted ? pill("네이버 ✓", "done") : p.naver && p.naver.ego === "saved" ? pill("네이버 임시저장", "go") : P_ ? "" : pill("네이버 안 올림", "wait");
    return `<a class="bl-post${p.thumb ? " has-th" : ""} st-${p.status}" href="#blog/post?id=${p.id}">
      ${p.thumb ? `<img class="bl-th" alt="" data-nimg="${esc(p.thumb)}" data-npid="${p.id}">` : ""}
      <div class="bl-pt">${pill(st, sc)}${p.prep && p.prep.length ? pill(p.prep.slice(0, 2).join(" · "), "go") : p.rv ? rvPill(p.rv) : ""}${!p.rv && (p.status === "pending" || p.status === "failed") ? pill(lv, lc) : ""}${nv}<span class="bl-when">${when}</span></div>
      <b>${esc(p.title)}</b>
      ${P_ ? (P_.run || (p.naver && p.naver.ego === "running") ? `<small class="bl-eta bl-nvat"><span class="bl-dot"></span><b>지금 네이버에 올리는 중이에요</b> (1~3분)</small>`
        : P_.at ? `<small class="bl-eta bl-nvat">네이버 발행 <b>${esc(whenLeft(P_.at))}</b>${P_.hold ? ` <i>${esc(P_.hold)}</i>` : ""}${p.naver && p.naver.now && p.naver.want ? ` <em class="bl-nvreq">즉시 발행 요청함</em>` : ""}</small>`
        : `<small class="bl-eta bl-nvhold ${P_.kind}">네이버 발행 시각 미정 · <b>${esc(P_.why)}</b>${P_.kind === "need" ? " → 눌러서 확인하면 발행 차례에 들어가요" : ""}</small>`) : ""}
      ${p.status === "pending" && p.expires ? `<small class="bl-eta${new Date(p.expires) - Date.now() < 4 * 3600e3 ? " soon" : ""}">${leftOnly(p.expires)} 뒤 닫혀요</small>` : ""}
      ${p.views != null ? `<small class="bl-views">네이버 조회 <b>${Number(p.views).toLocaleString("ko-KR")}</b></small>` : ""}
      ${p.grade != null ? `<small class="bl-views">채점 <b>${p.grade}</b>점</small>` : ""}
      ${p.status === "pending" && p.flags.length ? `<ul class="bl-flags">${p.flags.map((f) => `<li class="${f.level}">${esc(f.msg)}</li>`).join("")}${p.nflags > p.flags.length ? `<li>외 ${p.nflags - p.flags.length}건</li>` : ""}</ul>` : ""}
      ${p.error && p.status !== "published" ? `<small class="bl-err">${esc(p.error)}</small>` : ""}
      ${!p.flags.length && p.bottom.length && p.status === "pending" ? `<small>${esc(p.bottom[0])}</small>` : ""}</a>`;
  }

  // ---------- 글 목록 ----------
  function posts(v) {
    const tabs = [["pending", "대기"], ...((v.rvg || []).length ? [["review", "준비 중"]] : []), ["queue", "발행 예정"], ["done", "발행됨"], ["closed", "닫힘"]];
    // 네이버에 이미 올라간 글은 블로그스팟을 기다리는 중이어도 '발행됨'에 둔다(v6.46: 네이버가 먼저라 '발행 예정'에 있으면 안 올라간 것처럼 보였다)
    const onNv = (p) => !!(p.naver && p.naver.posted), at = (p) => (onNv(p) ? p.naver.posted : p.published) || p.published || "";
    // v7.68: 네이버 기준 — 블로그스팟에만 나가고 네이버에는 아직인 글(nvplan 있음)도 '발행 예정'에 둔다. 예정 시각이 있는 글이 위로(이른 순), 보류 글은 그 아래
    const late = (p) => !onNv(p) && !!p.nvplan, qk = (p) => (p.nvplan && p.nvplan.at) || `9${p.approved || ""}`;
    const P = { ...v.posts, review: [...(v.rvg || [])].sort((a, b) => needMe(b).length - needMe(a).length),
      queue: [...v.posts.queue.filter((p) => !onNv(p)), ...v.posts.done.filter(late)].sort((x, y) => (qk(x) > qk(y) ? 1 : -1)),
      done: [...v.posts.queue.filter(onNv), ...v.posts.done.filter((p) => !late(p))].sort((x, y) => (at(y) > at(x) ? 1 : -1)) };
    if (!B.tabSet && !(P[B.tab] || []).length) B.tab = (tabs.find(([k]) => P[k].length) || ["pending"])[0];      // 처음 들어오면 글이 있는 탭부터
    const q = (B.pq || "").trim().toLowerCase(), nf = B.pnv || "all";
    let list = P[B.tab] || [];
    const nvOf = (p) => (p.naver && p.naver.posted ? "done" : "wait");
    const cnt = { all: list.length, wait: list.filter((p) => nvOf(p) === "wait").length, done: list.filter((p) => nvOf(p) === "done").length };
    if (B.tab === "done" && nf !== "all") list = list.filter((p) => nvOf(p) === nf);
    if (q) list = list.filter((p) => `${p.title} ${p.keyword || ""}`.toLowerCase().includes(q));
    const total = B.tab === "done" ? list.reduce((a, p) => a + (p.views || 0), 0) : 0;
    return `<div class="bl-seg" role="group" aria-label="글 상태">${tabs.map(([k, l]) => `<button type="button" data-tab="${k}" aria-pressed="${B.tab === k}">${l}<small>${P[k].length}</small></button>`).join("")}</div>
      <div class="bl-find"><input class="bl-in" id="blFind" type="search" placeholder="제목으로 찾기" value="${esc(B.pq || "")}" aria-label="제목으로 찾기">
        ${B.tab === "done" ? `<div class="bl-st-per" role="group" aria-label="네이버 상태">${[["all", "전체"], ["wait", "네이버 안 올림"], ["done", "네이버 완료"]].map(([k, l]) => `<button type="button" data-pnv="${k}" aria-pressed="${nf === k}">${l} ${cnt[k]}</button>`).join("")}</div>` : ""}</div>
      ${B.tab === "done" && total ? `<p class="bl-sub">보이는 글 ${list.length}편 · 네이버 조회 모두 ${total.toLocaleString("ko-KR")}회</p>` : ""}
      ${list.length ? list.map(B.tab === "review" ? prepCard : B.tab === "queue" ? queueCard : postCard).join("") : (B.tab === "pending" || B.tab === "review") && (v.fishq || []).length ? "" : `<section class="bl-empty"><p>${q ? "찾는 글이 없어요" : { pending: "승인할 글이 없어요", review: "검수 중인 글이 없어요", queue: "발행 기다리는 글이 없어요", done: "아직 발행한 글이 없어요", closed: "닫힌 글이 없어요" }[B.tab]}</p></section>`}
      ${(B.tab === "pending" || B.tab === "review") && (v.fishq || []).length ? fishNote(v.fishq) : ""}
      <a class="bl-link" href="#blog/issues">모은 이슈 전체 보기</a>`;
  }

  // v7.69: 발행 예정 글마다 관리 단추(사용자: "발행 예정 탭의 경우 글감마다 즉시발행, 버리기 버튼 등 관리할 수 있는 버튼")
  // 즉시 발행 = 글 화면 '네이버에 발행'과 같은 길(시간표·한장요약 기다리기 건너뜀, 하루 상한·간격·숫자 확인은 그대로) · 보류 = 자동으로 올라가는 줄에서 빼기 · 버리기 = 네이버에 안 올림
  function queueCard(p) {
    const nv = p.naver || {}, P_ = p.nvplan || {}, run = nv.ego === "running";
    const tone = run ? "run" : P_.at ? "go" : P_.kind === "fail" ? "bad" : "wait", fish = P_.kind === "fish";
    // v7.70: fish.audio 그림이 다 들어오기 전에는 즉시 발행도 올리지 않는다 — 누르면 맨 앞 차례만 잡아 두고, 그림이 오면 바로 올라간다
    // v7.71: 즉시 발행을 이미 눌렀으면 단추를 막고 언제 올라가는지 적는다(같은 단추가 그대로 살아 있어 눌린 건지 모르던 것)
    const asked = nv.now && nv.want;
    const go = run ? `<button type="button" class="bl-btn main" disabled><span class="bl-dot"></span>올리는 중</button>`
      : fish && asked ? `<button type="button" class="bl-btn main" disabled>그림 오면 바로 올라가요</button>`
      : asked ? `<button type="button" class="bl-btn main" disabled>요청됨${P_.at ? ` · ${hm(P_.at)} 발행` : ""}</button>`
      : `<button type="button" class="bl-btn main" data-qnow="${p.id}">${fish ? "그림 오면 바로 발행" : P_.kind === "fail" ? "다시 발행" : P_.kind === "need" && nv.warn ? "숫자 확인하고 발행" : "즉시 발행"}</button>`;
    return `<div class="bl-qi q-${tone}">${postCard(p)}
      <div class="bl-qact" role="group" aria-label="이 글 관리">${go}
        ${!run && nv.want ? `<button type="button" class="bl-btn" data-qhold="${p.id}">${asked ? "요청 취소" : "보류"}</button>` : ""}
        ${run ? "" : `<button type="button" class="bl-btn ghost" data-qdrop="${p.id}">버리기</button>`}</div></div>`;
  }

  // v7.68: 그림을 기다리는 글은 목록 대신 한 줄로만(펼치면 제목). 그림이 다 들어오면 저절로 목록에 나타난다
  function fishNote(list) {
    return `<details class="bl-fishq"><summary>fish.audio 그림 기다리는 글 ${list.length}편<small>그림이 다 들어오면 목록에 보여요</small></summary>
      <ul>${list.map((p) => `<li><a href="#blog/post?id=${p.id}">${esc(p.title)}</a><small>${esc(String(p.fish).replace("fish.audio ", ""))}</small></li>`).join("")}</ul></details>`;
  }

  // ---------- 글 상세 ----------
  // 채점(v6.38): 그 분야에서 잘 읽히는 글을 만점으로 놓고 견준 점수. 발행·승인에는 영향을 주지 않는다.
  function gradeCard(g) {
    if (!g) return "";
    const tone = g.total >= 80 ? "hi" : g.total >= 60 ? "mid" : "lo", n = (v) => (typeof v === "number" ? v.toLocaleString("ko-KR") : v);
    const m = g.model || { n: 0, need: 20 };
    const trust = m.trust ? `내 글 ${m.n}편의 조회수와 점수가 같이 움직여요(맞는 정도 ${m.rho}). 기준 아래 글은 승인 전에 걸러요.`
      : `네이버에 올린 지 3일 지난 내 글 ${m.n}/${m.need}편${m.young ? `(아직 3일 안 된 글 ${m.young}편)` : ""}${m.rho != null ? ` · 점수와 조회수가 맞는 정도 ${m.rho}` : ""}. ${m.learned ? "배점을 내 조회수에 맞춰 고치고 있어요. " : "10편부터 배점을 고쳐요. "}아직 승인에는 영향을 주지 않아요.`;
    return `<section class="bl-card bl-grade ${tone}"><h2>채점 <small>'${esc(g.bench.name)}' 분야에서 잘 읽히는 글이 100점</small></h2>
        <div class="bl-gr-top"><b class="bl-gr-n">${g.total}<small>점</small></b>
          ${g.tips.length ? `<ul class="bl-gr-tips">${g.tips.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>` : `<p class="bl-sub">기준에 거의 닿았어요.</p>`}</div>
        <details class="bl-gr-more"><summary>항목별 점수</summary>
          <ul class="bl-gr-items">${g.items.map((i) => `<li><span>${esc(i.name)}</span><i style="--w:${Math.round(i.pts / i.max * 100)}"></i><em>${n(i.got)} / ${n(i.want)}${esc(i.unit)}</em><b>${i.pts}<small>/${i.max}</small></b></li>`).join("")}</ul>
          <p class="bl-sub">가운데 숫자는 내 글 / 만점 기준이에요. ${esc(g.bench.note)}</p></details>
        <p class="bl-gr-trust ${m.trust ? "on" : ""}"><b>${m.trust ? "믿을 만함" : "기준을 맞추는 중"}</b> ${trust}</p>
        ${g.gate != null ? `<p class="bl-err">기준 점수 아래라 한 번에·자동 승인에서 빠져요. 직접 승인은 할 수 있어요.</p>` : ""}</section>`;
  }
  function detail(p) {
    const [st, sc] = STATUS[p.status] || [p.status, ""], [lv, lc] = LEVEL[p.level] || ["", ""];
    const R = p.research || {}, facts = R.facts || [];
    const editable = ["pending", "rejected", "expired", "failed"].includes(p.status);
    const titles = [p.title, ...p.alts];
    const asks = (B.v ? B.v.asks : []).filter((a) => a.ref === p.id && (a.kind === "rewrite" || a.kind === "naver"));
    const mark = (f) => f.url_ok == null ? `<i class="q" title="확인 안 함">?</i>` : !f.url_ok ? `<i class="x" title="주소가 안 열림">✕</i>` : f.value_found === false ? `<i class="w" title="값을 못 찾음">!</i>` : `<i class="o" title="${f.by === "ego" ? "Ego Lite로 확인" : "주소·값 확인"}">✓</i>`;
    const ch = p.channels, cd = p.chan || {}, pub = p.status === "published";
    const chRow = (k, name, body) => `<div class="bl-ch"><div class="bl-chh"><b>${name}</b>${cd[k] ? pill(`${md(cd[k].at)} 올림`, "done") : ""}
      <button type="button" class="bl-tg" data-mark="${k}" aria-pressed="${!!cd[k]}">${cd[k] ? "올림 취소" : "올렸어요"}</button></div>${body}</div>`;
    return `<section class="bl-dhead">
        <div class="bl-pt">${pill(st, sc)}${p.rv ? `<a href="#team/trail?post=${p.id}" style="text-decoration:none">${pill(p.rv.busy ? "검수 중 · 이력" : "검수 이력", p.rv.busy ? "go" : "warn")}</a>` : ""}${pill(lv, lc)}${p.keyword ? `<span class="bl-when">키워드 ${esc(p.keyword)}</span>` : ""}</div>
        <h1>${esc(p.title)}</h1>
        ${p.url ? `<a class="bl-url" href="${esc(p.url)}" target="_blank" rel="noopener">${esc(p.url)}</a>` : pub && p.target === "local" ? `<small>테스트 저장으로 발행됨(노트북 data/blog_out)</small>` : ""}
        ${p.error ? `<p class="bl-err">${esc(p.error)}</p>` : ""}
        ${p.status === "approved" && p.eta && p.eta.blog ? `<p class="bl-eta big">블로그 발행 예정 <b>${whenLeft(p.eta.blog)}</b></p>` : ""}
        ${p.eta && p.eta.naver ? `<p class="bl-eta big">네이버 발행 예정 <b>${whenLeft(p.eta.naver)}</b>${p.eta.hold ? `<i>${esc(p.eta.hold)}</i>` : ""}</p>` : ""}
        ${p.status === "pending" && p.expires ? `<p class="bl-eta big${new Date(p.expires) - Date.now() < 4 * 3600e3 ? " soon" : ""}">승인하지 않으면 <b>${leftOnly(p.expires)} 뒤</b> 닫혀요</p>` : ""}
        ${pendNav(p)}
        ${p.views != null ? `<p class="bl-sub">네이버 조회 <b>${Number(p.views).toLocaleString("ko-KR")}</b> · <a href="#blog/stats">통계 보기</a></p>` : ""}
      </section>
      ${rvCard(p)}
      ${asks.map(askCard).join("")}
      ${gradeCard(p.grade)}
      ${p.check.flags && p.check.flags.length ? `<section class="bl-card"><h2>검수 결과 <small>본문 ${p.check.chars.toLocaleString("ko-KR")}자</small></h2>
        <ul class="bl-flags big">${p.check.flags.map((f) => `<li class="${f.level}">${esc(f.msg)}</li>`).join("")}</ul></section>` : ""}
      ${editable && !(p.rv && p.rv.busy) ? `<section class="bl-card"><h2>제목 고르기</h2><div class="bl-titles">${titles.map((t, i) => `<label><input type="radio" name="blTitle" value="${esc(t)}" ${i === 0 ? "checked" : ""}><span>${esc(t)}<small>${t.length}자</small></span></label>`).join("")}</div>
        <div class="bl-row"><button type="button" class="bl-btn main" data-approve>${nvGo(p) ? "승인하고 네이버에 발행" : B.v && B.v.cfg.target === "blogger" ? "승인하고 발행" : "승인(테스트 저장)"}</button>
        <button type="button" class="bl-btn" data-rewrite>다시 쓰기 요청</button><button type="button" class="bl-btn ghost" data-reject>반려</button></div>
        ${nvGo(p) ? `<p class="bl-sub">승인하면 아래 '네이버에 올라갈 모습' 그대로 노트북의 Ego Lite가 네이버 블로그에 발행해요. 오늘 ${B.v.naver.today}/${B.v.cfg.naver_cap}개 올림.</p>`
          : p.naver_full && p.naver_full.warn && p.naver_full.warn.length ? `<p class="bl-err">네이버판에 근거 자료에서 못 찾은 숫자가 있어요: ${esc(p.naver_full.warn.join(", "))}. 승인한 뒤 아래 '숫자 확인하고 발행'으로 올려요</p>` : ""}</section>` : ""}
      ${ownPick(p)}
      ${shopCard(p)}
      ${editable ? nvPrev(p) : ""}
      ${pub && p.target === "local" && B.v && B.v.conn.blogger ? `<section class="bl-card"><h2>원본 블로그로 다시 보내기</h2><p class="bl-sub">테스트 저장으로 나간 글이에요. 연결한 블로그스팟에 올릴 수 있어요.</p><button type="button" class="bl-btn main" data-republish>블로그스팟에 발행</button></section>` : ""}
      ${pub ? `<section class="bl-card"><h2>다른 채널</h2>
        <div class="bl-ch"><div class="bl-chh"><b>네이버 블로그</b>${p.naver_full ? (p.naver_full.posted ? pill(`${md(p.naver_full.posted)} 올림`, "done") : pill("원고 준비됨", "go")) : pill("원고 없음", "wait")}</div>
          ${!p.naver_full ? `<p class="bl-sub">네이버는 자동으로 올리지 않아요. 원본과 제목·구성이 다른 원고를 받아 직접 붙여 넣어요.</p>
            ${p.asks.includes("naver") ? "" : `<button type="button" class="bl-btn main" data-naver>네이버판 요청 만들기</button>`}`
          : `<p class="bl-nt">${esc(p.naver_full.title)}</p>${p.naver_full.warn && p.naver_full.warn.length ? `<p class="bl-err">근거 확인할 숫자: ${esc(p.naver_full.warn.join(", "))}</p>` : ""}${(p.naver_full.tone || []).length ? `<p class="bl-sub">기계가 쓴 티 나는 표현: ${esc(p.naver_full.tone.join(", "))}</p>` : ""}
            ${p.naver_full.posted && p.naver_full.url ? `<a class="bl-url" href="${esc(p.naver_full.url)}" target="_blank" rel="noopener">${esc(p.naver_full.url)}</a>` : ""}
            ${nvPub(p)}
            ${B.v && B.v.cfg.naver_auto ? `<details class="bl-more"><summary>직접 올릴 때 쓰는 도구</summary>` : ""}
            ${egoNaver(p)}
            <div class="bl-row"><button type="button" class="bl-btn" data-ncopy="title">제목 복사</button><button type="button" class="bl-btn ${egoOn(p) ? "" : "main"}" data-ncopy="body">본문 복사(서식)</button><button type="button" class="bl-btn" data-ncopy="tags">태그 복사</button></div>
            ${p.naver_full.posted ? "" : `<div class="bl-row"><input class="bl-in" id="blNurl" type="url" placeholder="올린 네이버 글 주소(없어도 돼요)"><button type="button" class="bl-btn" data-ndone>올렸어요</button></div>`}
            ${B.v && B.v.cfg.naver_auto ? `</details>` : ""}`}
        </div>
        ${p.url ? chRow("threads", "쓰레드", `<pre class="bl-pre">${esc(ch.threads)}</pre><div class="bl-row"><button type="button" class="bl-btn" data-ccopy="threads">복사</button>${B.v && B.v.conn.threads && !cd.threads ? `<button type="button" class="bl-btn main" data-thpost>지금 게시</button>` : ""}</div>`)
          + chRow("pin", "핀터레스트", `<pre class="bl-pre">${esc(ch.pin.title)}\n\n${esc(ch.pin.desc)}</pre><div class="bl-row"><button type="button" class="bl-btn" data-ccopy="pin">제목·설명 복사</button><a class="bl-btn" href="https://www.pinterest.com/pin-creation-tool/" target="_blank" rel="noopener">핀 만들기</a></div>`)
          + chRow("insta", "인스타그램", `<pre class="bl-pre">${esc(ch.insta)}</pre><div class="bl-row"><button type="button" class="bl-btn" data-ccopy="insta">캡션 복사</button></div>`)
          : `<p class="bl-sub">쓰레드·핀터레스트·인스타 문구는 원본 블로그 주소가 생기면 만들어져요.</p>`}
      </section>` : ""}
      ${editable ? "" : nvPrev(p)}
      <section class="bl-card"><h2>${p.naver_full ? "원본 글 미리 보기" : "미리 보기"}</h2><div class="bl-prev">${p.html}</div></section>
      <section class="bl-card"><h2>근거 ${facts.length}개 <small>${R.as_of ? `${esc(R.as_of)} 기준` : ""}</small></h2>
        <ol class="bl-facts">${facts.map((f) => `<li>${mark(f)}<div><b>${esc(f.claim)}</b>${f.value ? `<small>값: ${esc(f.value)}</small>` : ""}
          <a href="${esc(f.source_url)}" target="_blank" rel="noopener">${esc(f.source_name)}${f.official ? " · 공식" : ""}</a></div></li>`).join("")}</ol>
        ${R.ego ? `<p class="bl-ego">${R.ego.state === "running" ? `<span class="bl-dot"></span>Ego Lite가 안 열린 출처 ${R.ego.n}곳을 실제 브라우저로 다시 여는 중`
          : R.ego.state === "done" ? `Ego Lite로 다시 확인: ${R.ego.n}곳 중 ${R.ego.fixed}곳 열림` : `Ego Lite 확인 실패: ${esc(R.ego.msg || "")}`}</p>` : ""}
        ${(R.unknowns || []).length ? `<p class="bl-sub">아직 모르는 것: ${esc(R.unknowns.join(" / "))}</p>` : ""}
        <p class="bl-sub">✓ 주소가 열리고 값도 찾음 · ! 열렸지만 값을 못 찾음 · ✕ 안 열림 · ? 확인 안 함</p></section>
      ${p.issue && p.issue.title ? `<p class="bl-foot">이슈: ${esc(p.issue.title)} · ${esc(p.issue.source || "")}${p.issue.traffic ? ` · 검색 ${esc(p.issue.traffic)}` : ""} · 다시 쓴 횟수 ${p.rewrites}</p>` : ""}`;
  }

  function rvCard(p) {           // 검수팀이 본 결과(v7.19). 보는 중이면 승인 단추 대신 이 안내만
    const R = p.rv;
    if (!R) return "";
    const items = (R.items || []).length ? `<ul class="bl-flags big">${R.items.map((x) => `<li class="${x.startsWith("(다듬기)") ? "" : "warn"}">${esc(x)}</li>`).join("")}</ul>` : "";
    if (R.busy) return `<section class="bl-card bl-rv"><h2>검수팀이 보는 중 <small>${R.round}차 원고</small></h2>
      <p class="bl-sub">${R.stage === "rewrite" ? "검수팀 의견대로 작성 작업이 고쳐 쓰는 중이에요(20분마다 확인)." : "1~2분 안에 검수팀이 봐요."} 통과하면 바로 발행 대기열로 가고, 끝내 통과하지 못하면 여기서 직접 정해요.</p>
      ${R.summary ? `<p class="bl-sub">지난 의견: ${esc(R.summary)}</p>` : ""}${items}</section>`;
    if (R.passed) return `<section class="bl-card bl-rv ok"><h2>검수팀 통과 <small>${R.rounds}번 봄</small></h2>
      <p class="bl-sub">검수팀은 통과시켰어요. 가게 비교·증권·내 사진 글은 직접 읽고 승인해야 나가요.</p>${R.summary ? `<p class="bl-sub">${esc(R.summary)}</p>` : ""}</section>`;
    return `<section class="bl-card bl-rv"><h2>검수팀 의견 <small>${R.rounds}번 고쳐도 통과 못 함</small></h2>
      ${R.summary ? `<p>${esc(R.summary)}</p>` : ""}${items}
      <p class="bl-sub">확인 안 된 내용이 남아 있어 그대로 승인하면 틀린 정보가 나갈 수 있어요.</p>
      ${R.doc ? `<div class="bl-row"><button type="button" class="bl-btn main" data-rvdo="rewrite">의견대로 다시 쓰게</button><button type="button" class="bl-btn soft" data-rvdo="discard">버리기</button></div>` : ""}</section>`;
  }

  // ---------- 네이버 발행(v5.87): 글마다 사람이 승인해야만 올린다 ----------
  function pendNav(p) {           // 승인 대기 글 사이를 바로 넘긴다
    const ids = p.pending_ids || [], i = ids.indexOf(p.id);
    if (p.status !== "pending" || ids.length < 2 || i < 0) return "";
    return `<nav class="bl-pnav" aria-label="승인 대기 글 넘기기"><a class="bl-btn${i ? "" : " off"}" ${i ? `href="#blog/post?id=${ids[i - 1]}"` : ""}>이전</a><span>승인 대기 ${i + 1}/${ids.length}</span><a class="bl-btn${i < ids.length - 1 ? "" : " off"}" ${i < ids.length - 1 ? `href="#blog/post?id=${ids[i + 1]}"` : ""}>다음</a></nav>`;
  }
  const nvGo = (p) => !!(B.v && B.v.cfg.naver_auto && p.naver_full && !p.naver_full.posted && !(p.naver_full.warn || []).length);
  // 내 사진 확인(v6.07): 얼굴 찾기는 멀리 찍힌 사람을 놓친다. 그래서 글에 넣을 사진은 사람이 한 번 보고 확정한다
  const ownNeed = (p) => !!((p.own_photos || []).length && !p.own_ok && p.naver_full && !p.naver_full.posted);
  function ownPick(p) {
    const ph = p.own_photos || [];
    if (!ph.length || !p.naver_full || p.naver_full.posted) return "";
    return `<section class="bl-card bl-ownp"><h2>내 사진 확인 <small>${p.own_ok ? "확정함" : "확인 전"}</small></h2>
      <p class="bl-sub">${p.own_ok ? "체크된 사진이 글에 들어가요. 바꾸려면 다시 고르고 확정해요." : "글에 넣을 사진을 골라 주세요. <b>사람 얼굴이 보이는 사진은 체크를 풀어 주세요.</b> 확정하기 전에는 네이버에 올리지 않아요."}</p>
      <div class="bl-ownp-g">${ph.map((x) => `<label><input type="checkbox" data-ownph="${x.id}" ${x.drop ? "" : "checked"}><img alt="" data-nimg="${esc(x.name)}"><span>${esc(x.note || "메모 없음")}</span></label>`).join("")}</div>
      <div class="bl-row"><button type="button" class="bl-btn ${p.own_ok ? "" : "main"}" data-ownok>${p.own_ok ? "다시 확정" : "이 사진으로 확정"}</button></div></section>`;
  }
  // 가게 비교 글에 내가 찍은 가게 사진(v7.21): 가게마다 넣으면 글에서 그 가게 구역 소제목 아래에 들어간다
  function shopCard(p) {
    const S = p.shop;
    if (!S || !(S.shops || []).length) return "";
    const any = S.shops.some((x) => x.photos.length);
    if (!S.can && !any) return "";
    return `<section class="bl-card bl-shop"><h2>가게 사진 <small>내가 찍은 것만 · 가게마다 ${S.max}장</small></h2>
      ${S.can ? `<label class="bl-shop-ok"><input type="checkbox" id="blShopMine" ${B.shopMine ? "checked" : ""}><span>내가 직접 찍은 사진이에요<small>남의 사진·지도 앱 캡처는 넣지 않아요. 사람 얼굴이 보이면 빼 주세요. 촬영 위치 정보는 지워서 넣어요.</small></span></label>` : ""}
      <ul class="bl-shop-l">${S.shops.map((x) => `<li><div class="bl-shop-h"><b>${esc(x.name)}${x.naver ? (x.naver.ok ? `<small class="bl-shop-nv ok">네이버 지도 있음</small>` : `<small class="bl-shop-nv no">네이버 지도에 없음 · 글에서 빼요</small>`) : ""}</b><span class="bl-shop-btns"><a class="bl-btn soft bl-shop-map" href="https://map.naver.com/p/search/${encodeURIComponent(x.map || x.name)}" target="_blank" rel="noopener">네이버 지도</a>${S.can && x.photos.length < S.max ? `<label class="bl-btn soft bl-shop-add">사진 넣기<input type="file" accept="image/*" multiple hidden data-shopadd="${esc(x.name)}"></label>` : ""}</span></div>
        ${x.photos.length ? `<div class="bl-shop-g">${x.photos.map((f) => `<figure><img alt="${esc(x.name)} 사진" data-nimg="${esc(f)}">${S.can ? `<button type="button" class="bl-shop-x" data-shopdel="${esc(f)}" aria-label="이 사진 빼기">${svg('<path d="M6 6l12 12M18 6L6 18"/>', 14, 2.6)}</button>` : ""}</figure>`).join("")}</div>`
          : `<p class="bl-sub">아직 사진 없음</p>`}${x.addr ? `<a class="bl-shop-addr" href="https://map.naver.com/p/search/${encodeURIComponent(x.addr)}" target="_blank" rel="noopener">지도에 안 나오면 주소로 찾기 · ${esc(x.addr)}</a>` : ""}</li>`).join("")}</ul>
      <p class="bl-sub">넣은 사진은 글에서 그 가게 소제목 바로 아래에 '가게 이름 · 직접 찍은 사진'과 함께 들어가요. 아래 '네이버에 올라갈 모습'에서 바로 확인할 수 있어요.</p></section>`;
  }
  async function shrink(file) {   // 휴대폰 사진을 1600px JPEG로 줄인다(올리는 시간을 줄이고, 그림판을 거치며 촬영 정보도 빠진다)
    const url = URL.createObjectURL(file);
    try {
      const im = await new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = no; i.src = url; });
      const k = Math.min(1, 1600 / Math.max(im.naturalWidth, im.naturalHeight));
      const c = document.createElement("canvas");
      c.width = Math.round(im.naturalWidth * k); c.height = Math.round(im.naturalHeight * k);
      c.getContext("2d").drawImage(im, 0, 0, c.width, c.height);
      return c.toDataURL("image/jpeg", 0.88);
    } finally { URL.revokeObjectURL(url); }
  }
  const ownKeep = () => [...document.querySelectorAll("[data-ownph]:checked")].map((x) => Number(x.dataset.ownph));
  function nvPrev(p) {
    if (!p.naver_full || !(p.naver_prev || []).length) return "";
    const c = p.naver_cat || {};
    return `<section class="bl-card"><h2>네이버에 올라갈 모습 <small>${esc(c.sub_new || c.name || "")}</small></h2>
      ${p.art_wait ? `<p class="bl-warnline bl-artw">${esc(p.art_wait.msg)}</p>` : ""}
      ${sheetAi(p)}
      ${c.sub_new ? `<p class="bl-sub">이 갈래 글이 3개가 돼서, 이번 글부터 '${esc(c.top)}' 아래에 '${esc(c.sub_new)}' 카테고리를 만들어 넣어요.</p>` : ""}
      <div class="bl-nvp"><h3>${esc(p.naver_full.title)}</h3>${p.naver_prev.map((b) => b.img ? `<img alt="" data-nimg="${esc(b.img)}">` : b.html).join("")}
      ${(p.naver_full.tags || []).length ? `<p class="bl-nvt">${p.naver_full.tags.map((x) => `<span>#${esc(x)}</span>`).join("")}</p>` : ""}</div></section>`;
  }
  function sheetAi(p) {           // 한장요약을 fish.audio 가 통째로 그렸나(v7.27)
    const S = p.sheet_ai;
    if (!S || p.naver_full.posted) return "";
    if (S.on) return `<p class="bl-sub bl-sai">한장요약: fish.audio가 그린 그림을 써요. 그림 속 가게 이름·숫자를 한 번 봐 주세요. <button type="button" class="bl-link" data-saioff="1">앱이 그린 걸로</button></p>
      ${S.cover ? `<div class="bl-saih"><p class="bl-sub">대표 이미지: 한장요약 위쪽 제목 띠를 잘라 만들었어요(${Math.round((S.head || 0.28) * 100)}% 높이${S.head_how === "given" ? "" : S.head_how === "hand" ? ", 직접 맞춤" : ", 앱이 어림"}). 글자가 잘렸거나 아래 칸이 보이면 맞춰 주세요.</p>
        <div><button type="button" class="bl-btn soft" data-saihead="-0.01">${svg('<path d="M6 15l6-6 6 6"/>', 16, 2.4)}위에서 자르기</button><button type="button" class="bl-btn soft" data-saihead="0.01">${svg('<path d="M6 9l6 6 6-6"/>', 16, 2.4)}아래까지 넣기</button></div></div>` : ""}`;
    if (S.off && S.file) return `<p class="bl-sub bl-sai">한장요약: 앱이 그린 그림을 써요. <button type="button" class="bl-link" data-saioff="0">fish.audio 그림으로</button></p>`;
    return `<p class="bl-sub bl-sai">한장요약: ${S.fail >= 2 ? "fish.audio 그림의 글자가 맞지 않아 앱이 그린 그림을 써요" : "fish.audio 그림을 기다리는 동안 앱이 그린 그림이 들어가 있어요"}.</p>`;
  }
  async function nvImgs() {       // 그림은 로그인 머리글이 있어야 받아져서 따로 받아 끼운다(다시 그릴 때는 받아 둔 것을 쓴다)
    const cache = B.nimg || (B.nimg = {});
    for (const im of document.querySelectorAll("img[data-nimg]:not([src])")) {
      const pid = im.dataset.npid || (B.post && B.post.id);
      if (!pid) continue;
      const k = `${pid}/${im.dataset.nimg}`;
      try {
        if (!cache[k]) {
          const res = await fetch(apiBase() + `/api/blog/post/${k.replace("/", "/naver_img/")}`, { headers: authHeaders() });
          if (!res.ok) { im.remove(); continue; }
          cache[k] = URL.createObjectURL(await res.blob());
        }
        im.src = cache[k];
      } catch (e) { im.remove(); }
    }
  }
  function nvPub(p) {
    const n = p.naver_full, e = n.ego || {}, on = egoOn(p);
    if (n.posted || !(B.v && B.v.cfg.naver_auto)) return "";
    if (e.state === "running") return `<div class="bl-egobox"><div class="bl-chh"><b>네이버 발행</b>${pill("작업 중", "go")}</div><p class="bl-sub"><span class="bl-dot"></span>노트북 Ego Lite가 네이버 글쓰기에 채우는 중이에요(1~2분)</p></div>`;
    if (n.want) return `<div class="bl-egobox"><div class="bl-chh"><b>네이버 발행</b>${pill("승인됨 · 대기", "go")}</div><p class="bl-sub">${p.eta && p.eta.naver ? `<b>${whenLeft(p.eta.naver)}</b> 예정 · ` : ""}${esc(p.naver_wait || "곧 올려요")}</p>
      <div class="bl-row"><button type="button" class="bl-btn" data-ncancel>대기 취소</button></div></div>`;
    return `<div class="bl-egobox"><div class="bl-chh"><b>네이버 발행</b>${e.state === "dry" ? pill("직전까지 확인함", "done") : e.state === "publish_unknown" ? pill("확인 필요", "bad") : ""}</div>
      <p class="bl-sub">${e.msg && ["dry", "publish_unknown", "fail", "filled", "login"].includes(e.state) ? esc(e.msg) : `누르면 노트북의 Ego Lite가 카테고리·태그·그림까지 넣어 발행해요. 오늘 ${B.v.naver.today}/${B.v.cfg.naver_cap}개 올림.`}</p>
      <div class="bl-row"><button type="button" class="bl-btn main" data-npub>${(n.warn || []).length ? "숫자 확인하고 발행" : "네이버에 발행"}</button>
        <button type="button" class="bl-btn" data-ndry ${on ? "" : "disabled"}>올리기 직전까지만 해 보기</button>
        ${e.shot ? `<button type="button" class="bl-btn" data-nshot>채운 화면 보기</button>` : ""}</div></div>`;
  }

  // ---------- Ego Lite ----------
  const egoOn = (p) => !!(p && p.ego && p.ego.on && p.ego.ready);
  function egoNaver(p) {
    const e = p.naver_full.ego || {}, on = egoOn(p);
    const S = { saved: ["임시저장됨", "done"], filled: ["채움 · 저장 전", "wait"], login: ["네이버 로그인 필요", "bad"], fail: ["실패", "bad"] };
    const [lb, cl] = S[e.state] || [];
    if (p.naver_full.posted) return "";
    if (["dry", "publish_unknown", "published"].includes(e.state)) e.msg = "";
    return `<div class="bl-egobox">
      <div class="bl-chh"><b>임시저장만 하기</b>${lb ? pill(lb, cl) : ""}</div>
      <p class="bl-sub">${e.state === "running" ? `<span class="bl-dot"></span>노트북 Ego Lite가 네이버 글쓰기에 제목·본문·태그를 채우는 중이에요`
        : e.msg ? esc(e.msg) : on ? "내 네이버 로그인으로 글쓰기 화면에 채우고 '저장'까지 눌러요. 발행은 네이버 블로그 앱의 임시저장 글에서 직접 해요" : p.ego && !p.ego.installed ? "노트북에 Ego Lite를 깔면 이 단계를 대신해 줘요(채널 탭)" : `Ego Lite와 아직 연결되지 않았어요${p.ego && p.ego.msg ? `: ${esc(p.ego.msg)}` : ""}. 켜 둔 상태면 '연결 확인'을 눌러 주세요`}</p>
      <div class="bl-row">${e.state !== "running" ? `<button type="button" class="bl-btn ${on ? "main" : ""}" data-negov ${on ? "" : "disabled"}>${e.state ? "다시 채우기" : "임시저장 맡기기"}</button>` : ""}
        ${!on && p.ego && p.ego.installed && e.state !== "running" ? `<button type="button" class="bl-btn" data-egotest>연결 확인</button>` : ""}
        ${e.shot ? `<button type="button" class="bl-btn" data-nshot>채운 화면 보기</button>` : ""}
        ${e.state === "saved" ? `<a class="bl-btn" href="https://m.blog.naver.com/" target="_blank" rel="noopener">네이버 블로그 열기</a>` : ""}</div></div>`;
  }
  function egoCard(v) {
    const e = v.conn.ego || {}, c = v.cfg;
    const st = e.ready ? pill("준비됨", "done") : e.ready == null ? pill("확인 중", "wait") : e.installed ? pill("꺼져 있음", "bad") : pill("설치 전", "wait");
    return `<section class="bl-card bl-egocard"><h2>Ego Lite ${st}</h2>
      <p class="bl-sub">노트북의 에이전트 브라우저예요. 내 크롬 로그인을 그대로 쓰고, 따로 떨어진 공간에서 일해서 내 탭을 건드리지 않아요. 켜 두면 블로그가 기본으로 이렇게 써요.</p>
      <ul class="bl-uses">
        <li><b>출처 다시 확인</b><span>자동 접속을 막아 안 열린 출처를 실제 브라우저로 열어 값 대조</span></li>
        <li><b>네이버 발행</b><span>승인한 글을 내 로그인으로 글쓰기에 채우고 카테고리·태그·그림을 넣어 발행</span></li>
        <li><b>구글 로그인 띄우기</b><span>원본 블로그 연결 때 휴대폰에서 눌러도 노트북에 동의 화면이 떠요</span></li>
      </ul>
      ${e.ready ? "" : `<p class="bl-err">${esc(e.msg || "")}</p>`}
      <label class="bl-sw"><input type="checkbox" data-cfg="ego" ${c.ego ? "checked" : ""}><span>Ego Lite 쓰기(기본)</span></label>
      <label class="bl-sw"><input type="checkbox" data-cfg="naver_auto" ${c.naver_auto ? "checked" : ""}><span>승인한 글을 네이버에 발행까지(하루 ${c.naver_cap}개, ${c.naver_gap_min}분 간격)</span></label>
      <p class="bl-sub">글마다 내가 승인해야만 올라가요. 네이버는 허락 없는 자동화로 기계적인 글을 반복해 올리면 이용을 제한할 수 있어서, 상한을 낮게 두고 승인 단계를 없애지 않았어요.${v.naver && v.naver.subs.length ? ` 만든 하위 카테고리: ${esc(v.naver.subs.join(", "))}` : ""}</p>
      <label class="bl-sw"><input type="checkbox" data-cfg="ego_naver" ${c.ego_naver ? "checked" : ""}><span>발행을 끄면: 네이버판을 받을 때 임시저장까지</span></label>
      <div class="bl-row"><button type="button" class="bl-btn" data-egotest>연결 확인</button>${e.installed ? "" : `<a class="bl-btn main" href="${esc(e.download || "https://lite.ego.app/")}" target="_blank" rel="noopener">설치 파일 받기</a>`}</div>
      ${e.installed ? "" : `<p class="bl-sub">노트북에서 설치 → 처음 실행 때 크롬 자료 가져오기 → 끝나면 '연결 확인'. 네이버·구글에는 Ego Lite 안에서 한 번 로그인돼 있어야 해요.</p>`}</section>`;
  }

  // ---------- 채널 ----------
  function chan(v) {
    const c = v.cfg, k = v.conn;
    const step = (n, done, title, body) => `<li class="bl-step${done ? " done" : ""}"><span class="bl-sn">${done ? "✓" : n}</span><div><b>${title}</b>${body}</div></li>`;
    const onLaptop = /^(localhost|127\.0\.0\.1)$/.test(location.hostname);
    const egoReady = !!(k.ego && k.ego.ready && c.ego);
    const pix = `<section class="bl-card"><h2>글 사이 그림 ${pill(k.pixabay ? "카드 + 무료 사진" : "카드만", k.pixabay ? "done" : "wait")}</h2>
        <p class="bl-sub">네이버에 임시저장할 때 대표 카드와 체크리스트 카드를 직접 그려 넣어요. Pixabay 키를 넣으면 글 갈래에 맞는 무료 사진도 두 장 넣어요(pixabay.com 가입 → API 문서 화면에 내 키가 보여요).</p>
        <div class="bl-row"><input class="bl-in" id="blPix" type="password" autocomplete="off" placeholder="${k.pixabay ? "키가 들어 있어요(바꾸려면 새 키)" : "Pixabay API 키"}"><button type="button" class="bl-btn" data-pix>넣기</button>
        <a class="bl-btn" href="https://pixabay.com/api/docs/" target="_blank" rel="noopener">키 받는 곳</a></div></section>`;
    const voice = `<section class="bl-card"><h2>내 글투 ${pill(v.voice ? "적용 중" : "비어 있음", v.voice ? "done" : "wait")}</h2>
        <p class="bl-sub">글 작성·다시 쓰기·네이버판 요청문에 그대로 들어가요. 내가 쓴 글처럼 읽히게 하는 안내예요. 고치면 다음 요청문부터 적용돼요.</p>
        <textarea class="bl-in bl-voice" id="blVoice" rows="9" placeholder="예: 결론과 숫자부터 쓴다. 문장은 짧게, '~입니다'로 끝낸다. '알아보겠습니다' 같은 말은 쓰지 않는다.">${esc(v.voice || "")}</textarea>
        <div class="bl-row"><button type="button" class="bl-btn" data-voice>글투 저장</button></div></section>`;
    const nvOn = !!(c.naver_auto && k.ego && k.ego.ready && c.ego), nvMenu = (v.naver.menu || []), nvMiss = nvMenu.filter((m) => !m.no).length;
    const blogger = `<section class="bl-card"><h2>원본 블로그 · 블로그스팟 ${k.blogger ? pill("연결됨", "done") : pill("연결 전", "wait")}</h2>
        <p class="bl-sub">글은 여기에 먼저 올라가고, 다른 채널은 이 주소로 이어져요. 구글이 공식으로 열어 둔 글쓰기 통로를 써요.</p>
        ${k.blogger_exp ? `<p class="bl-sub"><b>구글 로그인은 ${esc(k.blogger_exp.slice(5, 10).replace("-", "월 "))}일 ${esc(k.blogger_exp.slice(11, 13))}시쯤 풀려요.</b> 하루 전에 알림을 보내요. 그 전에 2단계를 다시 눌러 두면 끊기지 않아요.</p>` : ""}
        <ol class="bl-steps">
          ${step(1, k.client, "구글 클라우드에서 OAuth 클라이언트 만들기", `<p class="bl-sub">Blogger API 사용 설정 → 사용자 인증 정보 → OAuth 클라이언트 ID(데스크톱 앱) → JSON 내려받기. 가이드 4장 1단계.</p>
            <div class="bl-row"><a class="bl-btn" href="https://console.cloud.google.com/apis/library/blogger.googleapis.com" target="_blank" rel="noopener">Blogger API 열기</a><button type="button" class="bl-btn ${k.client ? "" : "main"}" data-client>JSON 붙여넣기</button></div>`)}
          ${step(2, k.blogger || (k.blogs || []).length, "구글 로그인(노트북에서)", `<p class="bl-sub">로그인 뒤 노트북 주소(127.0.0.1)로 돌아오기 때문에 노트북에서 동의해야 해요.${egoReady ? " 누르면 노트북 Ego Lite에 동의 화면이 떠요." : onLaptop ? "" : " 휴대폰이면 링크를 복사해 노트북에서 여세요."}</p>
            <div class="bl-row"><button type="button" class="bl-btn ${k.client && !k.blogger ? "main" : ""}" data-oauth ${k.client ? "" : "disabled"}>${egoReady ? "노트북에 구글 로그인 띄우기" : onLaptop ? "구글 로그인 열기" : "로그인 링크 복사"}</button></div>`)}
          ${step(3, !!c.blog_id, "발행할 블로그 고르기", (k.blogs || []).length ? `<div class="bl-row"><select class="bl-in" id="blBlog">${k.blogs.map((b) => `<option value="${esc(b.id)}" ${b.id === c.blog_id ? "selected" : ""}>${esc(b.name)} · ${esc(b.url)}</option>`).join("")}</select><button type="button" class="bl-btn" data-pickblog>정하기</button></div>` : `<p class="bl-sub">로그인하면 내 블로그 목록이 나와요.</p>`)}
        </ol>
        <div class="bl-opt"><span>발행 대상</span><div class="bl-seg sm" role="group" aria-label="발행 대상">
          <button type="button" data-target="local" aria-pressed="${c.target === "local"}">테스트 저장</button><button type="button" data-target="blogger" aria-pressed="${c.target === "blogger"}" ${k.blogger ? "" : "disabled"}>블로그스팟</button></div></div>
        ${k.blogger || k.client ? `<button type="button" class="bl-link" data-disc="blogger">원본 블로그 연결 끊기</button>` : ""}</section>`;
    const threads = `<section class="bl-card"><h2>쓰레드 ${k.threads ? pill("연결됨", "done") : pill("연결 전", "wait")}</h2>
        <p class="bl-sub">원본이 발행되면 요약 + 링크 하나를 올려요(500자, 링크 1개). Meta 개발자 앱에서 threads_content_publish 권한의 장기 토큰을 받아 넣어요. 토큰은 45일이 지나면 앱이 스스로 연장해요.</p>
        ${k.threads ? `<p class="bl-sub">사용자 ${esc(k.threads_user)} · ${md(k.threads_set)} 넣음</p>
          <label class="bl-sw"><input type="checkbox" data-cfg="threads_auto" ${c.threads_auto ? "checked" : ""}><span>원본 발행 뒤 자동 게시</span></label>
          <button type="button" class="bl-link" data-disc="threads">쓰레드 연결 끊기</button>`
        : `<div class="bl-row"><input class="bl-in" id="blThU" placeholder="쓰레드 사용자 ID" inputmode="numeric" autocomplete="off"><input class="bl-in" id="blThT" placeholder="장기 액세스 토큰" autocomplete="off"></div>
          <button type="button" class="bl-btn" data-thset>쓰레드 연결</button>`}</section>`;
    const naver = `<section class="bl-card"><h2>네이버 블로그</h2>
        <p class="bl-sub">네이버는 글쓰기 API가 없어요. ${nvOn ? `글을 승인하면 Ego Lite가 내 로그인으로 카테고리·태그·그림까지 넣어 발행해요(하루 ${c.naver_cap}개, ${c.naver_gap_min}분 간격).` : "서식째 복사해 붙여 넣어요. Ego Lite를 켜 두면 발행까지 대신해요."}</p>
        <h3 class="bl-auto-h">카테고리 <small>글 갈래에 맞춰 골라 넣어요</small></h3>
        <ul class="bl-own-list">${nvMenu.map((m) => `<li><b>${m.no ? "연결됨" : "번호 모름"}</b><span>${esc(m.name)}</span><small>${m.no ? "" : "기본 카테고리로 올라가요"}</small></li>`).join("")}</ul>
        ${v.naver.subs.length ? `<p class="bl-sub">만든 하위 카테고리: ${esc(v.naver.subs.join(", "))}. 같은 갈래 글이 3편이 되면 하위 카테고리를 만들어요.</p>` : `<p class="bl-sub">같은 갈래 글이 3편이 되면 하위 카테고리를 만들어요.</p>`}
        <div class="bl-row"><input class="bl-in" id="blNvId" value="${esc(v.naver.blog || "")}" placeholder="네이버 블로그 아이디" autocomplete="off" autocapitalize="off" aria-label="네이버 블로그 아이디"><button type="button" class="bl-btn ${nvMiss ? "main" : ""}" data-nvmenu>네이버 메뉴 맞추기</button></div>
        <p class="bl-sub">없는 카테고리는 만들고, 주제분류와 상단 메뉴를 맞춘 뒤 카테고리 번호를 읽어 와요. 지우는 일은 하지 않아요. 노트북의 Ego Lite로 하고 1~3분 걸려요.</p></section>`;
    const search = `<section class="bl-card"><h2>검색 등록</h2>
        <div class="bl-links">
          <a href="https://search.google.com/search-console" target="_blank" rel="noopener"><b>구글 서치콘솔</b><small>사이트맵 sitemap.xml 제출</small></a>
          <a href="https://searchadvisor.naver.com/" target="_blank" rel="noopener"><b>네이버 서치어드바이저</b><small>RSS(/feeds/posts/default?alt=rss)·사이트맵 제출</small></a>
          <a href="https://www.bing.com/webmasters" target="_blank" rel="noopener"><b>Bing 웹마스터도구</b><small>서치콘솔에서 가져오기</small></a>
        </div></section>`;
    const cfgCard = `<section class="bl-card"><h2>운영 기준</h2>
        <div class="bl-focus"><h3 class="bl-auto-h">다루는 주제 <small>${(c.focus || []).length ? "고른 갈래의 이슈만 채택해요" : "고르지 않으면 모든 갈래를 다뤄요"}</small></h3>
          <div class="bl-lg-kinds wrap" role="group" aria-label="다루는 주제">${Object.entries(v.focus_cats || {}).map(([k, n]) => `<button type="button" data-focus="${k}" aria-pressed="${(c.focus || []).includes(k)}">${n}</button>`).join("")}</div>
          <p class="bl-sub">고른 갈래 밖의 이슈는 점수가 높아도 후보에서 빠져요(사유에 '주제 밖'으로 적혀요). 내 메모·내 자료 글감에는 적용되지 않아요.</p></div>
        <form class="bl-form" id="blCfg">
          <label class="bl-sw"><input type="checkbox" data-on ${v.on ? "checked" : ""}><span>매일 자동으로 이슈 모으기</span></label>
          <label><span>모으는 시각</span><input class="bl-in" name="daily_time" type="time" value="${esc(c.daily_time)}"></label>
          <label><span>미리 고를 이슈 수</span><input class="bl-in" name="pick" type="number" min="1" max="6" value="${c.pick}"></label>
          <label><span>최소 점수(30~90)</span><input class="bl-in" name="min_score" type="number" min="30" max="90" value="${c.min_score}"></label>
          <label><span>블로그스팟 하루 발행 상한(1~20)</span><input class="bl-in" name="publish_cap" type="number" min="1" max="20" value="${c.publish_cap}"></label>
          <label><span>발행 간격(분)</span><input class="bl-in" name="gap_min" type="number" min="20" max="240" value="${c.gap_min}"></label>
          <label class="bl-sw"><input type="checkbox" data-cfg="mascot" ${c.mascot ? "checked" : ""}><span>블로그 캐릭터 넣기 <small>대표 그림에 수달 딱지, 글 첫머리에 움짤</small></span></label>
          <label class="bl-sw"><input type="checkbox" data-cfg="head_art" ${c.head_art ? "checked" : ""}><span>소제목을 띠 그림으로 <small>번호 딱지와 작은 캐릭터가 들어간 소제목. 끄면 초록 글자 소제목</small></span></label>
          <label class="bl-sw"><input type="checkbox" data-cfg="grade_gate" ${c.grade_gate ? "checked" : ""}><span>채점을 승인에 쓰기 <small>믿을 만해진 뒤에만. 기준 점수 아래 글은 한 번에·자동 승인에서 빼고 보강을 요청해요</small></span></label>
          <label class="bl-sw"><input type="checkbox" data-cfg="naver_first" ${c.naver_first ? "checked" : ""}><span>네이버에 먼저 올리기 <small>블로그스팟은 그 뒤에</small></span></label>
          <label><span>네이버 뒤 블로그스팟까지(분)</span><input class="bl-in" name="blog_after_min" type="number" min="0" max="2880" value="${c.blog_after_min}"></label>
          <label class="wide"><span>글 끝 안내 한 줄 <small>다른 채널로 이어지는 통로. 비우면 안 붙어요</small></span><input class="bl-in" name="follow_text" maxlength="80" placeholder="예: 새 글 소식은 쓰레드에서 받아 보세요" value="${esc(c.follow_text || "")}"></label>
          <label class="wide"><span>그 주소</span><input class="bl-in" name="follow_url" type="url" inputmode="url" placeholder="https://…" value="${esc(c.follow_url || "")}" autocomplete="off"></label>
          <label><span>네이버 하루 발행 상한(1~20)</span><input class="bl-in" name="naver_cap" type="number" min="1" max="20" value="${c.naver_cap}"></label>
          <label><span>네이버 발행 간격(분)</span><input class="bl-in" name="naver_gap_min" type="number" min="1" max="240" value="${c.naver_gap_min}"></label>
          <label><span>채점 기준 점수(30~90)</span><input class="bl-in" name="grade_min" type="number" min="30" max="90" value="${c.grade_min}"></label>
          <label><span>승인 대기 만료(시간)</span><input class="bl-in" name="expire_h" type="number" min="6" max="72" value="${c.expire_h}"></label>
          <label class="bl-sw"><input type="checkbox" name="verify_urls" ${c.verify_urls ? "checked" : ""}><span>출처 주소를 열어 값 확인</span></label>
          <label class="wide"><span>고정 대화방 주소 <small>요청문을 붙여 넣을 Claude 대화방. 비우면 새 대화</small></span>
            <input class="bl-in" name="chat_url" type="url" inputmode="url" placeholder="https://claude.ai/chat/…" value="${esc(c.chat_url || "")}" autocomplete="off"></label>
          <label class="wide"><span>상시 페이지 <small>한 줄에 하나: 제목 | 주소 | 키워드,키워드</small></span>
            <textarea class="bl-in" name="links" rows="3" placeholder="연말정산 총정리 | https://… | 연말정산,세금">${esc((c.links || []).map((l) => `${l.title} | ${l.url} | ${(l.keywords || []).join(",")}`).join("\n"))}</textarea></label>
          <button type="submit" class="bl-btn main wide">기준 저장</button>
        </form></section>`;
    const a = v.auto, o = v.own, wait = (l) => (l || []).filter((x) => !x.used).length;
    const left = ["recipe", "diary", "gear"].filter((x) => (o.left || {})[x] != null).reduce((n, x) => n + o.left[x], 0);
    const egoSt = (k.ego || {}).ready ? ["준비됨", "done"] : (k.ego || {}).ready == null ? ["확인 중", "wait"] : ["꺼져 있음", "bad"];
    const items = [
      { k: "memo", tab: "write", g: "글감 넣기", title: "내 메모", sum: wait(o.memos) ? `글감 대기 ${wait(o.memos)}건` : "직접 해 본 일을 적으면 글이 돼요", st: wait(o.memos) ? [`${wait(o.memos)}`, "go"] : null, html: memoBox(v) },
      { k: "vibe", tab: "write", g: "글감 넣기", title: "바이브코딩 일지", sum: wait(o.vibes) ? `글감 대기 ${wait(o.vibes)}건` : "Claude로 앱 만든 과정을 따라 하기 글로", st: wait(o.vibes) ? [`${wait(o.vibes)}`, "go"] : null, html: vibeBox(v) },
      { k: "usage", tab: "write", g: "글감 넣기", title: "내 기록 사용기", sum: wait(o.usages) ? `글감 대기 ${wait(o.usages)}건` : "가계부 숫자로 쓰는 실사용기, 사진이 필요 없어요", st: wait(o.usages) ? [`${wait(o.usages)}`, "go"] : null, html: usageBox(v) },
      { k: "cmp", tab: "write", g: "글감 넣기", title: "비교 정리 글감", sum: wait(o.cmps) ? `글감 대기 ${wait(o.cmps)}건` : "지역·업종으로 가게를 견주는 글", st: wait(o.cmps) ? [`${wait(o.cmps)}`, "go"] : null, html: cmpBox(v) },
      { k: "own", tab: "write", g: "글감 넣기", title: "레시피·사진 글감", sum: c.own_on ? `하루 ${c.own_day}건${left ? ` · 남은 글감 ${left}` : ""}` : "쉬는 중", st: c.own_on ? ["켜짐", "done"] : ["꺼짐", "wait"], html: ownSet(v) },
      { k: "auto", tab: "write", g: "자동화와 기준", title: "자동 글쓰기", sum: `매일 ${a.times} · 오늘 글 ${a.nolimit ? `${a.wrote}편(제한 없음)` : `${a.wrote}/${a.posts}`}`, st: a.on ? ["켜짐", "done"] : ["쉼", "wait"], html: autoCard(v) },
      { k: "cfg", tab: "write", g: "자동화와 기준", title: "운영 기준", sum: `${c.daily_time} 이슈 모음 · 최소 ${c.min_score}점 · 네이버 하루 ${c.naver_cap}편`, st: v.on ? null : ["모으기 꺼짐", "wait"], html: cfgCard },
      { k: "voice", tab: "write", g: "자동화와 기준", title: "내 글투", sum: v.voice ? "요청문에 들어가는 글 습관" : "넣으면 내가 쓴 글처럼 읽혀요", st: v.voice ? ["적용 중", "done"] : ["비어 있음", "wait"], html: voice },
      { k: "naver", tab: "conn", g: "발행하는 곳", title: "네이버 블로그", sum: nvMiss ? `카테고리 ${nvMiss}개 번호 모름` : `하루 ${c.naver_cap}편 · ${c.naver_gap_min}분 간격`, st: nvMiss ? ["메뉴 맞추기", "warn"] : nvOn ? ["승인하면 발행", "done"] : ["직접 붙여넣기", "go"], html: naver },
      { k: "blogger", tab: "conn", g: "발행하는 곳", title: "블로그스팟", sum: k.blogger_exp ? `구글 로그인 ${k.blogger_exp.slice(5, 10).replace("-", "/")}까지` : "네이버 뒤에 올라가는 원본 블로그", st: k.blogger ? ["연결됨", "done"] : ["연결 전", "wait"], html: blogger },
      { k: "threads", tab: "conn", g: "발행하는 곳", title: "쓰레드", sum: "원본 발행 뒤 요약과 링크", st: k.threads ? ["연결됨", "done"] : ["연결 전", "wait"], html: threads },
      { k: "ego", tab: "conn", g: "도구", title: "Ego Lite", sum: "노트북에서 네이버 발행·출처 확인", st: egoSt, html: egoCard(v) },
      { k: "pix", tab: "conn", g: "도구", title: "글 사이 그림", sum: k.pixabay ? "카드와 무료 사진" : "Pixabay 키를 넣으면 사진도 들어가요", st: k.pixabay ? ["사진 포함", "done"] : ["카드만", "wait"], html: pix },
      { k: "search", tab: "conn", g: "도구", title: "검색 등록", sum: "구글·네이버·Bing에 블로그 알리기", st: null, html: search },
    ];
    B.items = items;
    const tab = B.chTab === "conn" ? "conn" : "write", mine = items.filter((x) => x.tab === tab), need = (t) => items.filter((x) => x.tab === t && x.st && ["warn", "bad"].includes(x.st[1])).length;
    const groups = [...new Set(mine.map((x) => x.g))];
    const row = (x) => `<li><button type="button" class="bl-set-row" data-sheet="${x.k}"><span class="bl-set-t"><b>${x.title}</b><small>${esc(x.sum)}</small></span>${x.st ? pill(x.st[0], x.st[1]) : ""}${svg('<path d="M9 6l6 6-6 6"/>', 16)}</button></li>`;
    return `<div class="bl-seg" role="group" aria-label="채널 설정 묶음">${[["write", "글쓰기"], ["conn", "연결"]].map(([t, l]) => `<button type="button" data-chtab="${t}" aria-pressed="${tab === t}">${l}${need(t) ? `<small class="bl-need">${need(t)}</small>` : ""}</button>`).join("")}</div>
      ${groups.map((g) => `<section class="bl-set"><h2>${g}</h2><ul>${mine.filter((x) => x.g === g).map(row).join("")}</ul></section>`).join("")}
      <a class="bl-link" href="#blog/guide">운영 가이드 보기</a>`;
  }

  // 채널의 항목 하나를 아래에서 올라오는 창으로 연다(v6.26). 다시 그릴 때는 내용만 바꾸고 스크롤 자리를 지킨다.
  function showSheet(fresh) {
    const x = (B.items || []).find((i) => i.k === B.sheet);
    if (!x) { B.sheet = null; return; }
    const html = `<div class="bl-app bl-insheet">${x.html}</div>`;
    if (fresh || !sheet.open) return openSheet(x.title, html);
    const body = $("#sheetBody"), y = body.scrollTop;
    body.innerHTML = html;
    body.scrollTop = y;
  }

  // ---------- 자동 글쓰기(예약 작업) 설정 (v6.05) ----------
  function autoCard(v) {
    const a = v.auto, c = v.cfg, when = (t) => String(t || "").slice(5, 16).replace("T", " ");
    const runs = (a.runs || []).map((r) => `<li><b>${esc(when(r.at))}</b><span>글 ${r.wrote}편 · 삽화 ${r.art}장${r.asks ? ` · 요청 ${r.asks}건` : ""}</span>${r.note ? `<small>${esc(r.note)}</small>` : ""}</li>`).join("");
    return `<section class="bl-card bl-auto"><h2>자동 글쓰기</h2>
        <p class="bl-sub">Claude 예약 작업이 매일 <b>${esc(a.times)}</b>에 노트북에서 요청문을 읽고 글을 써서 승인 대기에 올려요. 할 일이 없으면 바로 끝나요. 승인·발행은 하지 않아요.</p>
        <div class="bl-auto-now"><div><small>오늘 쓴 글</small><b>${a.wrote}<i>${a.nolimit ? " 제한 없음" : `/${a.posts}`}</i></b></div><div><small>오늘 삽화</small><b>${a.art_made}<i>/${a.art}</i></b></div><div><small>다음 실행에서</small><b>${a.on ? `글 ${a.now.posts} · 삽화 ${a.now.art}` : "쉼"}</b></div></div>
        <form class="bl-form" id="blAuto">
          <label class="bl-sw"><input type="checkbox" data-cfg="auto_on" ${c.auto_on ? "checked" : ""}><span>자동으로 글 쓰기</span></label>
          <label class="bl-sw"><input type="checkbox" data-cfg="auto_nolimit" ${c.auto_nolimit ? "checked" : ""}><span>하루 편수 제한 없이 쓰기 <small>글감이 있는 만큼, 실행 한 번에 ${a.run_max || 6}편까지</small></span></label>
          <label><span>하루에 쓸 글(1~6)${c.auto_nolimit ? " <small>제한 없음을 켜 둔 동안은 쓰지 않아요</small>" : ""}</span><input class="bl-in" name="auto_posts" type="number" min="1" max="6" value="${c.auto_posts}"></label>
          <label><span>그중 오전에(1~6)</span><input class="bl-in" name="auto_morning" type="number" min="1" max="6" value="${c.auto_morning}"></label>
          <label><span>하루 삽화(0~20) <small>fish.audio 크레딧, 글마다 한 장이면 글 수 이상으로</small></span><input class="bl-in" name="auto_art" type="number" min="0" max="20" value="${c.auto_art}"></label>
          <label><span>그중 오전에(0~20)</span><input class="bl-in" name="auto_art_morning" type="number" min="0" max="20" value="${c.auto_art_morning}"></label>
          <button type="submit" class="bl-btn main wide">자동 글쓰기 저장</button>
        </form>
        <a class="bl-lab-row" href="#blog/sched"><span><b>발행 시간표</b><small>글 종류마다 올릴 시각과 편수 정하기</small></span>${svg('<path d="M9 6l6 6-6 6"/>', 16)}</a>
        <h3 class="bl-auto-h">자동 승인 <small>선택 기능 · 기본 꺼짐</small></h3>
        <div class="bl-form">
          <label class="bl-sw"><input type="checkbox" data-cfg="auto_approve" ${c.auto_approve ? "checked" : ""}><span>점검 통과 글 자동 승인 <small>올라온 지 10분 뒤. 숫자·내 사진 확인이 남은 글, 검수팀이 본 글은 빼요</small></span></label>
          <label class="bl-sw"><input type="checkbox" data-cfg="auto_approve_naver" ${c.auto_approve_naver ? "checked" : ""} ${c.auto_approve ? "" : "disabled"}><span>자동 승인한 글을 네이버에도 올리기 <small>꺼 두면 네이버는 글마다 직접 눌러요</small></span></label>
          <label class="bl-sw"><input type="checkbox" data-cfg="trend_auto" ${c.trend_auto ? "checked" : ""} ${c.auto_approve ? "" : "disabled"}><span>'요즘 이야기' 글도 자동 승인 <small>통계를 읽어 주는 글(하루 한 편). 꺼 두면 직접 읽고 승인해요</small></span></label>
        </div>
        <p class="bl-sub">걸린 점이 있는 글(확인 필요·검수 실패), 보강 요청이 열린 글, 내 사진이 들어가는 글은 자동 승인하지 않아요. 근거를 못 찾은 숫자가 있는 네이버판도 직접 확인해야 올라가요.${c.auto_approve_naver ? ` <b class="bl-err">네이버는 사람이 보지 않고 자동으로 올리는 글을 이용제한 사유로 볼 수 있어요.</b>` : ""}</p>
        <p class="bl-sub">실행 시각(${esc(a.times)})은 앱에서 못 바꿔요. Claude 대화방에 "자동 글쓰기 시각을 ○시로 바꿔줘"라고 말하면 돼요. 이슈를 모으는 시각·점수 기준은 '운영 기준'에 있어요.</p>
        ${runs ? `<h3 class="bl-auto-h">최근 실행</h3><ul class="bl-auto-runs">${runs}</ul>` : `<p class="bl-sub">아직 실행 기록이 없어요.</p>`}</section>`;
  }

  // ---------- 내 자료 글감(레시피·사진) 연동 (v6.06) ----------
  function memoBox(v) {
    const memos = v.own.memos || [], c = v.cfg;
    return `<section class="bl-card bl-own"><h2>내 메모</h2>
        <div class="bl-memo"><p class="bl-sub">직접 해 본 일을 적으면 그것을 뼈대로 글을 써요. 저장하면 다음 글감 넣기 때 가장 먼저 올라가요.</p>
          <input class="bl-in" id="blMemoT" maxlength="80" placeholder="제목 (예: 자동차세 연납 직접 신청해 봄)" aria-label="메모 제목">
          <textarea class="bl-paste" id="blMemoB" rows="5" maxlength="4000" placeholder="무엇을 했고, 어디서 막혔고, 얼마 들었고, 그래서 어떻게 정했는지 적어 주세요. 문장이 거칠어도 괜찮아요. 적은 내용만 글에 써요(지어내지 않아요)." aria-label="메모 내용"></textarea>
          <button type="button" class="bl-btn main" data-memoadd>메모 저장</button>
          ${memos.length ? `<ul class="bl-own-list">${memos.slice(0, 8).map((m) => `<li><b>${m.used ? "글감 됨" : "대기"}</b><span>${esc(m.title)}</span>${m.used ? `<small>${esc(m.created.slice(5, 10))}</small>` : `<button type="button" class="bl-x" data-memodel="${m.id}" aria-label="메모 지우기">${svg('<path d="M6 6l12 12M18 6L6 18"/>', 14)}</button>`}</li>`).join("")}</ul>` : ""}
        </div>
        <label class="bl-sw"><input type="checkbox" data-cfg="own_memo" ${c.own_memo ? "checked" : ""}><span>메모를 글감으로 올리기</span></label></section>`;
  }
  // ---------- 바이브코딩 일지(v7.26): Claude로 앱을 만든 과정 → '따라 하기' 글. 캡처는 사람이 확인한 것만 ----------
  function vibeShots() {
    const L = B.vibeShots || [];
    return L.length ? `<div class="bl-vb-g">${L.map((x, i) => `<figure><img alt="" src="${x.data}"><input class="bl-in" data-vibenote="${i}" maxlength="80" value="${esc(x.note || "")}" placeholder="이 화면 설명" aria-label="캡처 ${i + 1} 설명"><button type="button" class="bl-shop-x" data-vibedrop="${i}" aria-label="캡처 빼기">${svg('<path d="M6 6l12 12M18 6L6 18"/>', 14, 2.6)}</button></figure>`).join("")}</div>` : "";
  }
  function vibeBox(v) {
    const L = v.own.vibes || [], c = v.cfg, projs = [...new Set(["우석World", ...L.map((x) => x.project)])];
    return `<section class="bl-card bl-own"><h2>바이브코딩 일지</h2>
        <div class="bl-memo bl-vibe"><p class="bl-sub">Claude로 앱을 만든 과정을 적으면 '따라 하기' 글을 써요. 적은 내용만 쓰고, 우석World면 변경 기록에서 실제로 바뀐 기능을 찾아 차례를 맞춰요. 직장 업무·키·판매 앱·블로그 자동화 이야기는 빼요.</p>
          <input class="bl-in" id="blVbP" maxlength="40" list="blVbPL" placeholder="프로젝트 (예: 우석World)" aria-label="프로젝트"><datalist id="blVbPL">${projs.map((x) => `<option value="${esc(x)}">`).join("")}</datalist>
          <input class="bl-in" id="blVbT" maxlength="80" placeholder="글 주제 (예: Claude로 가계부 앱 만들기 ① 첫 요청)" aria-label="글 주제">
          <textarea class="bl-paste" id="blVbB" rows="7" maxlength="5000" aria-label="메모" placeholder="① 무엇을 왜 만들고 싶었나&#10;② Claude에게 처음 한 요청(그대로 붙여도 돼요)&#10;③ 나온 결과, 막힌 점, 고친 방법&#10;④ 걸린 시간·든 비용(있으면)&#10;문장이 거칠어도 괜찮아요. 적은 내용만 글에 써요."></textarea>
          <label class="bl-btn soft bl-vb-add">화면 캡처 넣기 (최대 6장)<input type="file" accept="image/*" multiple hidden data-vibefile></label>
          <div id="blVbS">${vibeShots()}</div>
          <label class="bl-shop-ok"><input type="checkbox" id="blVbOk"><span>캡처에 업무 화면·금액·이름·계정·키가 보이지 않아요<small>캡처를 넣을 때만 필요해요. 글에 넣기 전에 한 번 더 고를 수 있어요.</small></span></label>
          <button type="button" class="bl-btn main" data-vibeadd>일지 저장</button>
          ${L.length ? `<ul class="bl-own-list">${L.slice(0, 8).map((m) => `<li><b>${m.used ? "글감 됨" : "대기"}</b><span>${esc(m.project)} · ${esc(m.title)}${m.shots ? ` · 캡처 ${m.shots}` : ""}</span>${m.used ? `<small>${esc(m.created.slice(5, 10))}</small>` : `<button type="button" class="bl-x" data-vibedel="${m.id}" aria-label="일지 지우기">${svg('<path d="M6 6l12 12M18 6L6 18"/>', 14)}</button>`}</li>`).join("")}</ul>` : ""}
        </div>
        <label class="bl-sw"><input type="checkbox" data-cfg="own_vibe" ${c.own_vibe ? "checked" : ""}><span>일지를 글감으로 올리기</span></label></section>`;
  }
  // ---------- 내 기록 사용기(v6.37): 가계부 숫자가 '실제로 써 봤다'는 근거, 그래프가 사진을 대신한다 ----------
  function usageBox(v) {
    const us = v.own.usages || [], c = v.cfg, K = v.own.usage_kinds || [], pv = B.usagePv;
    return `<section class="bl-card bl-own"><h2>내 기록 사용기</h2>
        <div class="bl-memo bl-use"><p class="bl-sub">카드·통신·구독·생활비처럼 가계부에 기록이 쌓인 것은 그 숫자가 '써 봤다'는 근거예요. 달마다 합친 그래프가 사진 대신 들어가요.</p>
          <div class="bl-cmp-row">
            <input class="bl-in" id="blUseN" maxlength="40" placeholder="이름 (예: 알뜰폰 요금제)" aria-label="사용기 대상 이름">
            <select class="bl-in" id="blUseK" aria-label="갈래">${K.map(([k, n]) => `<option value="${k}">${esc(n)}</option>`).join("")}</select>
          </div>
          <div class="bl-use-row">
            <input class="bl-in" id="blUseW" maxlength="100" placeholder="가계부에서 찾을 낱말, 쉼표로 (예: 통신비, 요금)" aria-label="가계부에서 찾을 낱말">
            <select class="bl-in" id="blUseM" aria-label="기간"><option value="3">3개월</option><option value="6" selected>6개월</option><option value="12">12개월</option></select>
          </div>
          <button type="button" class="bl-btn" data-usepv>가계부에서 찾아보기</button>
          ${pv ? `<p class="bl-use-pv${pv.ok ? "" : " no"}"><b>${pv.ok ? "찾았어요" : "모자라요"}</b><span>${esc(pv.msg)}</span></p>` : ""}
          <textarea class="bl-paste" id="blUseG" rows="2" maxlength="400" placeholder="써 보고 좋았던 점 (한두 줄, 적은 것만 글에 써요)" aria-label="좋았던 점"></textarea>
          <textarea class="bl-paste" id="blUseB" rows="2" maxlength="400" placeholder="써 보고 아쉬웠던 점 (선택)" aria-label="아쉬웠던 점"></textarea>
          <label class="bl-sw"><input type="checkbox" id="blUseA"><span>금액도 공개하기 <small>끄면 이용 횟수와 늘고 준 비율만 써요. 그래프도 횟수로 그려요</small></span></label>
          <button type="button" class="bl-btn main" data-useadd>사용기 글감 저장</button>
          <p class="bl-sub">글에는 달마다 합친 숫자만 나가요. 낱낱의 내역·가게 이름·메모·날짜는 나가지 않아요. 지난달까지 2개월·3건 이상 기록이 있어야 하고, 이 글은 자동 승인되지 않아요.</p>
          ${us.length ? `<ul class="bl-own-list">${us.slice(0, 8).map((m) => `<li><b>${m.used ? "글감 됨" : "대기"}</b><span>${esc(m.name)} · ${esc(m.kind_name)} · ${m.months}개월${m.amounts ? " · 금액 공개" : ""}</span>${m.used ? `<small>${esc(m.created.slice(5, 10))}</small>` : `<button type="button" class="bl-x" data-usedel="${m.id}" aria-label="사용기 글감 지우기">${svg('<path d="M6 6l12 12M18 6L6 18"/>', 14)}</button>`}</li>`).join("")}</ul>` : ""}
        </div>
        <label class="bl-sw"><input type="checkbox" data-cfg="own_usage" ${c.own_usage ? "checked" : ""}><span>사용기 글감을 올리기</span></label></section>`;
  }
  function cmpBox(v) {
    const cmps = v.own.cmps || [], c = v.cfg;
    return `<section class="bl-card bl-own"><h2>비교 정리 글감</h2>
        <div class="bl-memo bl-cmp"><p class="bl-sub">지역과 업종을 적으면 공개된 정보로 가게를 견주는 글을 써요.</p>
          <div class="bl-cmp-row">
            <input class="bl-in" id="blCmpA" maxlength="30" placeholder="지역 (예: 세종 ○○동)" aria-label="지역">
            <input class="bl-in" id="blCmpW" maxlength="30" placeholder="업종 (예: 양꼬치)" aria-label="업종">
          </div>
          <input class="bl-in" id="blCmpS" maxlength="100" placeholder="가게 이름 2~3곳, 쉼표로 (비우면 알아서 3곳)" aria-label="견줄 가게 이름">
          <input class="bl-in" id="blCmpN" maxlength="300" placeholder="견줄 때 볼 점 (선택. 예: 주차, 단체석, 늦게까지 여는지)" aria-label="견줄 때 볼 점">
          <button type="button" class="bl-btn main" data-cmpadd>비교 글감 저장</button>
          <p class="bl-sub">직접 가 본 후기가 아니라는 문장이 글 첫머리에 들어가요. 남의 후기 문장·사진은 쓰지 않고 맛 순위도 매기지 않아요. 확인 못 한 값은 '확인 필요'로 적고, 이 글은 자동 승인되지 않아요.</p>
          ${cmps.length ? `<ul class="bl-own-list">${cmps.slice(0, 8).map((m) => `<li><b>${m.used ? "글감 됨" : "대기"}</b><span>${esc(m.area)} ${esc(m.what)}${m.shops.length ? ` · ${esc(m.shops.join(", "))}` : ""}</span>${m.used ? `<small>${esc(m.created.slice(5, 10))}</small>` : `<button type="button" class="bl-x" data-cmpdel="${m.id}" aria-label="비교 글감 지우기">${svg('<path d="M6 6l12 12M18 6L6 18"/>', 14)}</button>`}</li>`).join("")}</ul>` : ""}
        </div>
        <label class="bl-sw"><input type="checkbox" data-cfg="own_compare" ${c.own_compare ? "checked" : ""}><span>비교 글감을 올리기</span></label></section>`;
  }
  function ownSet(v) {
    const o = v.own, c = v.cfg, names = { memo: "내 메모", vibe: "바이브코딩 일지", usage: "내 기록 사용기", compare: "비교 정리", recipe: "레시피", diary: "사진 일기", gear: "카메라별 사진" };
    const left = Object.keys(names).filter((k) => o.left[k] != null).map((k) => `${names[k]} ${o.left[k]}`).join(" · ");
    const stat = { accepted: "쓸 차례", drafting: "쓰는 중", drafted: "글 됨", skipped: "건너뜀", rejected: "뺌" };
    const rec = (o.recent || []).map((r) => `<li><b>${esc(r.kind || "")}</b><span>${esc(r.title)}</span><small>${esc(String(r.at || "").slice(5, 10))} · ${stat[r.status] || esc(r.status)}</small></li>`).join("");
    return `<section class="bl-card bl-own"><h2>레시피·사진 글감</h2>
        <p class="bl-sub">우석World에 있는 내 자료를 날마다 글감으로 올려요. 자동 글쓰기가 그 글감부터 쓰고, 발행은 다른 글처럼 승인해야 돼요.</p>
        <form class="bl-form" id="blOwn">
          <label class="bl-sw"><input type="checkbox" data-cfg="own_on" ${c.own_on ? "checked" : ""}><span>내 자료를 글감으로 올리기 <small>메모·비교 글감도 함께 멈춰요</small></span></label>
          <label class="bl-sw"><input type="checkbox" data-cfg="own_recipe" ${c.own_recipe ? "checked" : ""}><span>요리책 레시피 <small>건강 › 식단의 요리책</small></span></label>
          <label class="bl-sw"><input type="checkbox" data-cfg="own_diary" ${c.own_diary ? "checked" : ""}><span>사진 일기 <small>제목·본문이 있는 날, 내 사진이 글에 들어가요</small></span></label>
          <label class="bl-sw"><input type="checkbox" data-cfg="own_gear" ${c.own_gear ? "checked" : ""}><span>카메라별 사진 <small>평가가 끝난 사진 가운데 점수 높은 것</small></span></label>
          <label><span>하루 글감 수(0~3)</span><input class="bl-in" name="own_day" type="number" min="0" max="3" value="${c.own_day}"></label>
          <label><span>글감 점수(50~99) <small>높으면 먼저 써요</small></span><input class="bl-in" name="own_score" type="number" min="50" max="99" value="${c.own_score}"></label>
          <button type="submit" class="bl-btn main">저장</button>
          <button type="button" class="bl-btn" data-own-sync>지금 글감 1건 올리기</button>
        </form>
        <p class="bl-sub">${left ? `남은 글감: ${left}${o.at ? ` (${esc(String(o.at).slice(5, 16).replace("T", " "))} 기준)` : ""}. ` : ""}얼굴이 잡힌 사진은 쓰지 않고, 촬영 위치 정보는 지워서 넣어요. 몸 기록·식단 기록·검사 수치는 블로그로 가지 않아요.</p>
        ${(o.errors || []).length ? `<p class="bl-sub bl-own-err">${esc(o.errors.join(" / "))}</p>` : ""}
        ${rec ? `<h3 class="bl-auto-h">최근 올린 글감</h3><ul class="bl-own-list">${rec}</ul>` : ""}</section>`;
  }

  // ---------- 통계(v6.10~): 요약 · 글 · 유입 · 방문자 ----------
  // ---------- 로그(v6.40): 앱이 한 일을 날짜별로. 직접·자동을 나눠 보고, 줄을 누르면 세부가 열린다 ----------
  const logGet = (before) => { const f = B.lf || {}; return GET(`/api/blog/log?who=${f.who || ""}&kind=${f.kind || ""}&q=${encodeURIComponent(f.q || "")}${before ? `&before=${before}` : ""}`); };
  function logs() {
    const L = B.lg || { rows: [], today: {}, kinds: {} }, f = B.lf || {}, T = L.today || {};
    const WHO = { me: ["직접", "me"], auto: ["자동", "auto"], task: ["예약 작업", "task"] };
    const val = (v) => (v == null ? "" : typeof v === "object" ? JSON.stringify(v, null, 1).replace(/[{}\[\]"]/g, "").replace(/\n\s*\n/g, "\n").trim() : String(v));
    const days = [];
    for (const r of L.rows) { const d = r.ts.slice(0, 10); if (!days.length || days[days.length - 1][0] !== d) days.push([d, []]); days[days.length - 1][1].push(r); }
    const row = (r) => `<li class="bl-lg ${r.ok ? "" : "bad"}"><details><summary><time>${r.ts.slice(11, 16)}</time><span class="bl-lg-who ${WHO[r.who][1]}">${WHO[r.who][0]}</span>
        <span class="bl-lg-t"><b>${esc(r.title)}</b><small>${esc(L.kinds[r.kind] || r.kind)}${r.post ? ` · ${esc(r.post)}` : ""}</small></span></summary>
        <dl class="bl-lg-d"><dt>한 일</dt><dd>${esc(r.act)}${r.ok ? "" : " (안 됨)"}</dd><dt>누가</dt><dd>${r.who === "me" ? "화면에서 직접 누름" : r.who === "task" ? "자동 글쓰기 예약 작업" : "앱이 알아서(주기 작업)"}</dd>
          <dt>시각</dt><dd>${esc(r.ts.replace("T", " "))}${r.ms >= 1000 ? ` · ${(r.ms / 1000).toFixed(1)}초 걸림` : ""}</dd>
          ${r.pid ? `<dt>글</dt><dd><a href="#blog/post?id=${r.pid}">${esc(r.post || `${r.pid}번 글`)}</a></dd>` : ""}
          ${Object.entries(r.detail || {}).map(([k, v]) => (val(v) ? `<dt>${esc(k)}</dt><dd><pre>${esc(val(v))}</pre></dd>` : "")).join("")}</dl></details></li>`;
    const chip = (attr, v, label, cur) => `<button type="button" ${attr}="${v}" aria-pressed="${(cur || "") === v}">${label}</button>`;
    return `<section class="bl-lg-sum" aria-label="오늘 한 일"><div><small>오늘 직접</small><b>${T.me || 0}</b></div><div><small>오늘 자동</small><b>${T.auto || 0}</b>${T.task ? `<i>예약 작업 ${T.task}</i>` : ""}</div><div class="${T.fail ? "bad" : ""}"><small>안 된 일</small><b>${T.fail || 0}</b></div></section>
      <div class="bl-seg" role="group" aria-label="누가 했는지">${chip("data-lgwho", "", "전체", f.who)}${chip("data-lgwho", "me", "직접", f.who)}${chip("data-lgwho", "auto", "자동", f.who)}</div>
      <div class="bl-lg-kinds" role="group" aria-label="갈래">${chip("data-lgkind", "", "모두", f.kind)}${Object.entries(L.kinds).map(([k, n]) => chip("data-lgkind", k, n, f.kind)).join("")}</div>
      <input class="bl-in" id="blLgQ" type="search" value="${esc(f.q || "")}" placeholder="기록에서 찾기 (글 제목, 한 일)" aria-label="기록에서 찾기">
      ${days.length ? days.map(([d, rs]) => `<section class="bl-lg-day"><h2>${Number(d.slice(5, 7))}월 ${Number(d.slice(8, 10))}일 <small>${rs.length}건</small></h2><ul>${rs.map(row).join("")}</ul></section>`).join("")
        : `<p class="bl-empty">아직 적힌 기록이 없어요. 이 버전부터 앱이 한 일이 여기에 쌓여요.</p>`}
      ${L.more ? `<button type="button" class="bl-btn wide" data-lgmore="${L.rows[L.rows.length - 1].id}">더 보기</button>` : ""}
      <p class="bl-sub">줄을 누르면 세부가 열려요. 예약 작업이 도는 동안(최대 45분) 화면에서 직접 누른 것도 '예약 작업'으로 적힐 수 있어요. 기록은 60일 동안 둬요.${L.task_on ? " 지금 예약 작업이 도는 중이에요." : ""}</p>`;
  }

  // ===== 개선 현황(v7.48): 발행 글 통계 → 판정 → 반영 → 기록. 서버는 moa/blog_lab.py(/api/blog/lab) =====
  const LAB_HEAD = {
    data: (L) => ["자료를 모으는 중이에요", `올린 지 7일 지난 글이 ${L.stages[0].note.split("/")[1] || "20편"} 모이면 특징별 비교를 믿을 수 있어요. 그때까지는 아무것도 바꾸지 않아요.`],
    first: () => ["곧 첫 비교가 나와요", "7일 조회가 쌓인 글이 조금 더 모이면 특징별로 견준 결과가 아래에 채워져요."],
    auto: () => ["견주는 중이에요", "차이가 뚜렷한 것이 나오면 글 요청문과 대표 그림 컨셉에 알아서 반영해요. 지금은 참고 수준이에요."],
    grade: () => ["통계가 글쓰기에 반영되고 있어요", "2주마다 점검해서 계속 맞는 것은 두고, 뒤집힌 것은 빼요."],
    loop: () => ["2주마다 점검하며 고쳐 가요", "점검 → 반영 → 지켜보기 → 뒤집히면 되돌림을 되풀이해요."],
  };
  const LAB_SHORT = { data: "자료 쌓기", first: "첫 비교", auto: "자동 반영", grade: "채점 신뢰", loop: "되풀이" };
  const LAB_PILL = { wait: "off", flat: "", hint: "wait", firm: "done" };
  // ---------- 발행 시간표(v7.59): 종류마다 '몇 시에 몇 편' ----------
  const scDraft = (S) => ({ on: S.on, kinds: Object.fromEntries(S.kinds.map((k) => [k.key, k.slots.map((x) => ({ t: x.t, n: x.n }))])) });
  const scTotal = (D) => Object.values(D.kinds).reduce((a, rows) => a + rows.reduce((x, y) => x + y.n, 0), 0);
  const scDirty = () => !!(B.sc && B.scd) && JSON.stringify(scDraft(B.sc).kinds) !== JSON.stringify(B.scd.kinds);
  function scHours(D, gap) {
    const hours = Array.from({ length: 24 }, () => []);
    for (const [k, rows] of Object.entries(D.kinds)) for (const s of rows) {
      const [h, m] = s.t.split(":").map(Number);
      for (let j = 0; j < s.n; j++) hours[Math.floor((h * 60 + m + gap * j) / 60) % 24].push(k);
    }
    return hours;
  }
  const scSpan = (min) => (min >= 60 && min % 60 === 0 ? `${min / 60}시간` : `${min}분`);
  function sched() {
    const S = B.sc, D = B.scd;
    if (!S || !D) return `<section class="bl-card"><p class="bl-sub">읽는 중이에요…</p></section>`;
    const tot = scTotal(D), hours = scHours(D, S.gap), dirty = scDirty(), nowH = new Date().getHours();
    const name = Object.fromEntries(S.kinds.map((k) => [k.key, k.name]));
    const say = hours.map((ks, h) => (ks.length ? `${h}시 ${ks.length}편` : "")).filter(Boolean).join(", ");
    const h1 = D.on ? (tot ? `하루 ${tot}편, 정한 시각에 올려요` : "시각을 넣으면 그때만 올려요") : tot ? "시간표가 꺼져 있어요" : "언제 몇 편 올릴지 정해 보세요";
    const h2 = D.on
      ? `종류마다 정한 시각이 되면 네이버에 올려요.`
      : `지금은 승인되는 대로 ${S.gap}분 간격으로 올라가요. 시각을 넣고 켜면 그 시각에만 올려요.`;
    const hero = `<section class="bl-sc-hero">
        <div class="bl-sc-top"><p class="bl-lab-k">발행 시간표</p>
          <label class="bl-sc-on"><span>${D.on ? "켜짐" : "꺼짐"}</span><input type="checkbox" data-scon ${D.on ? "checked" : ""} aria-label="발행 시간표 켜기"><i aria-hidden="true"></i></label></div>
        <h1>${esc(h1)}</h1>
        <p class="bl-lab-s">${esc(h2)}</p>
        <div class="bl-sc-day${tot ? "" : " bl-sc-none"}" role="img" aria-label="${tot ? `시간대별 발행 편수: ${esc(say)}` : "아직 넣은 시각이 없어요"}">
          <div class="bl-sc-cols">${hours.map((ks, h) => `<span class="${h === nowH ? "now" : ""}">${ks.map((k) => `<i class="k-${k}"></i>`).join("")}</span>`).join("")}</div>
          <div class="bl-sc-axis"><span>0시</span><span>6시</span><span>12시</span><span>18시</span><span>24시</span></div>
        </div>
        ${tot ? `<ul class="bl-sc-legend">${S.kinds.filter((k) => D.kinds[k.key].length).map((k) => `<li class="k-${k.key}"><i></i>${esc(k.name)} <b>${D.kinds[k.key].reduce((a, x) => a + x.n, 0)}</b></li>`).join("")}</ul>` : ""}
        <dl class="bl-lab-nums">
          <div><dt>오늘 올린 글</dt><dd>${S.today}<small>편</small></dd></div>
          <div><dt>기다리는 글</dt><dd>${S.wait}<small>편</small></dd></div>
          <div><dt>하루 상한</dt><dd>${S.cap}<small>편</small></dd></div>
          <div><dt>글 사이 간격</dt><dd>${S.gap}<small>분</small></dd></div>
        </dl>
      </section>`;
    const kinds = S.kinds.map((k) => {
      const rows = D.kinds[k.key], n = rows.reduce((a, x) => a + x.n, 0);
      const foot = [`오늘 ${k.today}편 올림`, k.wait ? `기다리는 글 ${k.wait}편${k.next ? ` · 다음 ${k.next}` : ""}` : "기다리는 글 없음", `지난 7일 하루 평균 ${k.avg7}편`];
      return `<section class="bl-card bl-sc-kind k-${k.key}">
        <h2><i class="bl-sc-dot"></i>${esc(k.name)} <small>${esc(k.what)}</small><em>${n ? `하루 ${n}편` : "정한 시각 없음"}</em></h2>
        ${rows.length ? `<ul class="bl-sc-slots">${rows.map((s, i) => `<li>
          <input type="time" class="bl-in" value="${s.t}" data-sct="${k.key}:${i}" aria-label="${esc(k.name)} 발행 시각 ${i + 1}">
          <div class="bl-sc-step"><button type="button" data-scn="${k.key}:${i}:-1" aria-label="한 편 줄이기" ${s.n <= 1 ? "disabled" : ""}>${svg('<path d="M6 12h12"/>', 16, 2.4)}</button>
            <b>${s.n}<small>편</small></b>
            <button type="button" data-scn="${k.key}:${i}:1" aria-label="한 편 늘리기" ${s.n >= S.limits.n ? "disabled" : ""}>${svg('<path d="M12 6v12M6 12h12"/>', 16, 2.4)}</button></div>
          <button type="button" class="bl-sc-x" data-scx="${k.key}:${i}" aria-label="${s.t} 지우기">${svg('<path d="M6 6l12 12M18 6L6 18"/>', 16, 2.2)}</button>
        </li>`).join("")}</ul>` : `<p class="bl-sub">정한 시각이 없어요. 이 종류는 승인되는 대로 올라가요.</p>`}
        <div class="bl-sc-row"><button type="button" class="bl-btn soft" data-sca="${k.key}" ${rows.length >= S.limits.slots ? "disabled" : ""}>시각 더하기</button>
          <p class="bl-sub">${foot.map(esc).join(" · ")}</p></div>
      </section>`;
    }).join("");
    const W = S.write, wsum = (W.auto_on ? W.solo : 0) + (W.team.on ? W.team.daily : 0);
    const gapNote = !tot ? "" : W.auto_on && W.nolimit ? "기본 글쓰기는 편수 제한 없이 써요. 시간표보다 많이 쓴 글은 다음 시각·다음 날로 밀려요." : wsum > tot ? `쓰는 글이 시간표보다 ${wsum - tot}편 많아요. 남는 글은 다음 날 시각으로 밀려요.` : wsum < tot ? `쓰는 글이 시간표보다 ${tot - wsum}편 적어요. 빈 시각은 그냥 지나가요.` : "쓰는 글과 시간표가 같아요.";
    const write = `<section class="bl-card">
        <h2>하루에 쓰는 글 <small>시간표는 쓴 글이 나가는 때만 정해요</small></h2>
        <div class="bl-form">
          <label><span>기본 글쓰기(1~6편) <small>${W.nolimit ? "지금은 제한 없이 써요(설정 › 자동 글쓰기)" : "정보·요즘 이야기·흐름·내 자료"}</small></span><input class="bl-in" type="number" min="1" max="6" value="${W.solo}" data-scw="solo" ${W.auto_on ? "" : "disabled"}></label>
          <label><span>조사팀 글감(0~20편) <small>가게 비교·증권 등</small></span><input class="bl-in" type="number" min="0" max="20" value="${W.team.daily}" data-scw="team" ${W.team.on ? "" : "disabled"}></label>
        </div>
        <p class="bl-sub">${!W.auto_on ? "자동 글쓰기가 꺼져 있어요. " : ""}${!W.team.on ? "조사팀이 꺼져 있어요. " : ""}하루 ${wsum}편을 쓰고 있어요. ${esc(gapNote)}</p>
      </section>`;
    const C = S.cfg, R = S.caps, num = (k, label, hint, unit) => `<label><span>${label} <small>${hint}</small></span>
          <input class="bl-in" type="number" inputmode="numeric" name="${k}" min="${R[k][0]}" max="${R[k][1]}" value="${k === "grace" ? S.grace : C[k]}" aria-label="${label}(${unit})"></label>`;
    const detail = `<section class="bl-card">
        <h2>세부 설정 <small>상한·간격·기다리는 시간</small></h2>
        <form class="bl-form" id="blScSet">
          ${num("naver_cap", "네이버 하루 상한", `${R.naver_cap[0]}~${R.naver_cap[1]}편`, "편")}
          ${num("naver_gap_min", "네이버 글 사이 간격", `${R.naver_gap_min[0]}~${R.naver_gap_min[1]}분`, "분")}
          ${num("grace", "시각이 지난 뒤 올려 주는 시간", `${R.grace[0]}~${R.grace[1]}분`, "분")}
          ${num("blog_after_min", "블로그스팟은 네이버 뒤", `${R.blog_after_min[0]}~${R.blog_after_min[1]}분`, "분")}
          ${num("publish_cap", "블로그스팟 하루 상한", `${R.publish_cap[0]}~${R.publish_cap[1]}편`, "편")}
          ${num("gap_min", "블로그스팟 글 사이 간격", `${R.gap_min[0]}~${R.gap_min[1]}분`, "분")}
          <label class="bl-sw"><input type="checkbox" name="hand_now" ${S.hand_now ? "checked" : ""}><span>직접 누른 글은 바로 올리기 <small>글 화면의 '네이버에 발행'을 누른 글은 시간표를 기다리지 않아요</small></span></label>
          <button type="submit" class="bl-btn main wide">세부 설정 저장</button>
        </form>
        <p class="bl-sub">상한과 간격은 시간표가 꺼져 있어도 적용돼요.${C.naver_gap_min < 30 ? ` <b class="bl-err">네이버 간격이 ${C.naver_gap_min}분이에요. 짧은 간격으로 여러 편을 잇달아 올리면 네이버가 자동 게시로 보고 이용을 제한할 수 있어요.</b>` : " 네이버 간격을 30분보다 짧게 하면 자동 게시로 보일 위험이 커져요."}</p>
      </section>`;
    const rules = `<section class="bl-card">
        <h2>이렇게 움직여요</h2>
        <ul class="bl-sc-rules">
          <li>한 시각에 여러 편이면 그 시각부터 ${S.gap}분 간격으로 올려요.</li>
          <li>시각이 지나도 ${S.grace}분 동안은 올려요. 그 안에 준비된 글이 없으면 다음 시각을 기다려요.</li>
          <li>시각이 없는 종류는 시간표가 켜져 있어도 승인되는 대로 올려요.</li>
          <li>하루 상한과 간격, 숫자·내 사진 확인은 시간표와 상관없이 늘 지켜요.</li>
          <li>'요즘 이야기'는 여기 적은 편수만큼 글감을 골라요(하루 3편까지).</li>
        </ul>
      </section>`;
    const bar = `<div class="bl-sc-bar${dirty ? " dirty" : ""}">
        <p>${dirty ? "<b>저장하지 않은 변경이 있어요</b>" : `<b>하루 ${tot}편</b>`}<small>네이버 상한 ${S.cap}편 가운데</small></p>
        ${dirty ? `<button type="button" class="bl-btn on-dark" data-screset>되돌리기</button>` : `<button type="button" class="bl-btn on-dark" data-scfill>지금 기준으로 채우기</button>`}
        <button type="button" class="bl-btn bl-sc-save" data-scsave ${dirty ? "" : "disabled"}>저장</button>
      </div>`;
    const sug = !tot && S.suggest && S.suggest.total ? `<section class="bl-card bl-sc-sug">
        <h2>지금 발행 기준 <small>하루 ${S.suggest.total}편</small></h2>
        <p class="bl-sub">${esc(S.suggest.note)}. 시간표를 켜면 이 숫자로 먼저 채워져요.</p>
        <ul class="bl-sc-sugl">${S.kinds.filter((k) => (S.suggest.kinds[k.key] || []).length).map((k) => `<li class="k-${k.key}"><i class="bl-sc-dot"></i><b>${esc(k.name)}</b><span>${S.suggest.kinds[k.key].map((x) => `${x.t}${x.n > 1 ? ` ${x.n}편` : ""}`).join(" · ")}</span></li>`).join("")}</ul>
      </section>` : "";
    return hero + sug + kinds + write + detail + rules + bar;
  }

  function lab() {
    const L = B.lab;
    if (!L) return `<section class="bl-card"><p class="bl-sub">읽는 중이에요…</p></section>`;
    const nf = (x) => (x == null ? "–" : Number(x).toLocaleString("ko-KR"));
    const dd = (n) => (n <= 0 ? "오늘" : n === 1 ? "내일" : `${n}일 뒤`);
    const now = L.stages.find((x) => x.state === "now") || L.stages[L.stages.length - 1];
    const [h1, h2] = (LAB_HEAD[now.key] || LAB_HEAD.loop)(L);
    const s0 = L.stages[0], b = L.base, m = L.metric;
    const trend = b.d7 != null && b.prev7 ? Math.round((b.d7 / b.prev7 - 1) * 100) : null;
    const hero = `<section class="bl-lab-hero">
        <p class="bl-lab-k">블로그 개선 현황</p>
        <h1>${esc(h1)}</h1>
        <p class="bl-lab-s">${esc(h2)}</p>
        <ol class="bl-lab-track" aria-label="진행 단계">${L.stages.map((x, i) => `<li class="${x.state}"${x.state === "now" ? ' aria-current="step"' : ""}>
          <i>${x.state === "done" ? svg('<path d="M5 12l5 5 9-10"/>', 13, 3) : i + 1}</i><b>${LAB_SHORT[x.key]}</b><small>${x.state === "done" ? "끝" : x.when ? `${md(x.when)}쯤` : esc(x.tag || "")}</small></li>`).join("")}</ol>
        ${s0.state !== "done" ? `<div class="bl-lab-meter" role="img" aria-label="${esc(s0.note)}"><div><span>${esc(s0.note)}</span><b>${s0.pct}%</b></div><p><i style="width:${s0.pct}%"></i></p></div>` : ""}
        <dl class="bl-lab-nums">
          <div><dt>올린 글</dt><dd>${nf(b.posts)}<small>편</small></dd></div>
          <div><dt>${m.key === "v3" ? "3일 조회" : "7일 조회"}<span>가운데 값</span></dt><dd>${b.median == null ? "–" : nf(b.median)}<small>${b.median == null ? "" : "회"}</small></dd></div>
          <div><dt>검색 유입</dt><dd>${b.search == null ? "–" : b.search}<small>${b.search == null ? "" : "%"}</small></dd></div>
          <div><dt>지난 7일</dt><dd>${nf(b.d7)}<small>${trend == null ? "회" : `회 ${trend >= 0 ? "+" : ""}${trend}%`}</small></dd></div>
        </dl>
      </section>`;
    const plan = `<section class="bl-card"><h2>앞으로 <small>날짜는 어림이에요</small></h2>
        <ol class="bl-lab-plan">${L.plan.map((x) => `<li><time datetime="${x.when}"><b>${md(x.when)}</b><small>${dd(x.in)}</small></time><p>${esc(x.text)}</p></li>`).join("")}</ol></section>`;
    // 견주는 특징
    const order = { firm: 0, hint: 1, flat: 2, wait: 3 };
    const fs = [...L.factors].sort((a, c) => order[a.level] - order[c.level]);
    const cnt = (k) => L.factors.filter((f) => f.level === k).length;
    const B_open = B.labOpen || (B.labOpen = {});
    const frow = (f) => {
      const mx = Math.max(1, ...f.groups.map((g) => g.med || 0));
      const one = f.level === "wait" ? (f.groups.length ? f.groups.map((g) => `${g.label} ${g.n}편`).join(" · ") : "아직 해당 글 없음") : f.level === "flat" ? "차이가 작아요" : `'${f.best}' 쪽이 ${f.ratio}배`;
      return `<details class="bl-lab-f ${f.level}" ${B_open[f.key] ? "open" : ""}><summary data-labf="${f.key}"><span><b>${esc(f.name)}</b><small>${esc(one)}</small></span><em class="bl-pill ${LAB_PILL[f.level]}">${esc(f.level_text)}</em></summary>
          <div class="bl-lab-fb"><p class="bl-sub">${esc(f.what)}. ${esc(f.text)}</p>
          ${f.groups.length ? `<ul class="bl-st-rows">${f.groups.map((g) => `<li class="${g.label === f.best && f.level !== "flat" ? "s" : ""}"><span>${esc(g.label)}<small>${g.n}편${g.n < L.rules.min_g ? ` · ${L.rules.min_g}편 필요` : ""}</small></span><i style="--w:${Math.round((g.med || 0) / mx * 100)}%"></i><b>${nf(g.med)}</b></li>`).join("")}</ul>` : ""}
          <p class="bl-lab-lever ${f.lever}">${esc(f.lever_text)}</p></div></details>`;
    };
    const facts = `<section class="bl-card"><h2>지금 견주는 것 <small>${m.key ? esc(m.name) + " 가운데 값" : "조회수 모으는 중"}</small></h2>
        ${!m.key ? `<p class="bl-warnline">올린 지 3일 지난 글이 ${L.rules.min_base}편 모이면 견주기 시작해요. 지금 ${b.aged3}편이에요.</p>` : m.early ? `<p class="bl-warnline">7일 조회가 쌓인 글이 아직 ${b.aged7}편이라 3일 조회로 미리 보는 중이에요.</p>` : ""}
        <p class="bl-lab-tally"><span class="${cnt("firm") ? "firm" : ""}">뚜렷 ${cnt("firm")}</span><span class="${cnt("hint") ? "hint" : ""}">참고 ${cnt("hint")}</span><span>차이 없음 ${cnt("flat")}</span><span>모으는 중 ${cnt("wait")}</span></p>
        <div class="bl-lab-fs">${fs.map(frow).join("")}</div>
        <p class="bl-sub">조회수는 무엇보다 글감이 좌우해요. 여기서는 같은 블로그 안에서 글 꼴만 견주고, 특징이 12개라 우연히 차이가 나 보이는 것도 섞일 수 있어 '뚜렷'만 반영해요.</p></section>`;
    // 반영 중
    const A = L.applied, wmx = Math.max(1, ...A.weights.map((w) => w.w));
    const applied = `<section class="bl-card"><h2>반영 중인 것</h2>
        <div class="bl-lab-ap"><h3>글 요청문 안내 <small>최대 ${L.rules.hint_max}줄</small></h3>
          ${A.hints.length ? `<ul class="bl-lab-hints">${A.hints.map((h) => `<li><p><b>${esc(h.text)}</b><small>${md(h.since)}부터 · ${esc(h.basis)}</small></p><button type="button" class="bl-btn" data-labhint="${h.key}">끄기</button></li>`).join("")}</ul>`
            : `<p class="bl-sub">아직 없어요. 뚜렷한 차이가 나오면 여기에 한 줄씩 생기고, 그 뒤 쓰는 글부터 적용돼요.</p>`}
          ${A.off.length ? `<p class="bl-sub">꺼 둔 것: ${A.off.map((o) => `${esc(o.name)} <button type="button" class="bl-lab-link" data-labhint="${o.key}" data-on="1">다시 켜기</button>`).join(" · ")}</p>` : ""}</div>
        <div class="bl-lab-ap"><h3>대표 그림 컨셉 비중</h3>
          <ul class="bl-st-rows">${A.weights.map((w) => `<li class="s"><span>${esc(w.name)}</span><i style="--w:${Math.round(w.w / wmx * 100)}%"></i><b>${w.w}%</b></li>`).join("")}</ul></div>
        <div class="bl-lab-ap"><h3>늘 하는 것</h3>
          <ul class="bl-lab-always"><li>글 끝에 내가 올린 관련 글 2~3편을 이어요</li><li>${A.food && A.food.top.length ? `맛집 글감은 조회가 높은 ${esc(A.food.top.join("·"))} 쪽을 더 자주 골라요(새 지역도 계속 시험)` : `맛집은 같은 시·도 글이 3편 모이면 '○○ 맛집' 카테고리로 나누고, 지역별 조회가 모이면 잘 되는 지역을 더 자주 골라요${A.food && Object.keys(A.food.count).length ? ` (지금 ${Object.entries(A.food.count).sort((a, c) => c[1] - a[1]).map(([k, n]) => `${esc(k)} ${n}`).join(" · ")}편)` : ""}`}</li><li>${A.pick ? "글감을 고를 때 조회가 높은 갈래를 참고해요" : "갈래별 조회가 모이면 글감 고를 때 참고해요(두 갈래 이상, 갈래마다 " + L.rules.min_g + "편)"}</li></ul></div></section>`;
    // 카테고리(v7.56): 카테고리별 성과와, 점검이 스스로 나눈 주제 카테고리
    const C = A.cats || { table: [], cand: [], topics: [], off: [] }, cmx = Math.max(1, ...C.table.map((x) => x.d7 || 0));
    const catCard = `<section class="bl-card"><h2>카테고리 <small>최근 7일 조회 · 2주 점검 때 스스로 고쳐요</small></h2>
        ${C.table.length ? `<ul class="bl-st-rows">${C.table.map((x) => `<li class="s"><span>${esc(x.name)}<small>글 ${x.n}편${x.med != null ? ` · 글당 ${nf(x.med)}회` : ""}${x.share != null ? ` · 비중 ${x.share}%` : ""}${x.thin ? " · 글이 적어요" : ""}</small></span><i style="--w:${Math.round((x.d7 || 0) / cmx * 100)}%"></i><b>${nf(x.d7)}</b></li>`).join("")}</ul>` : `<p class="bl-sub">아직 네이버에 올린 글이 없어요.</p>`}
        <div class="bl-lab-ap"><h3>스스로 나눈 주제 카테고리 <small>최대 ${L.rules.topic_max}개</small></h3>
          ${C.topics.length ? `<ul class="bl-lab-hints">${C.topics.map((t) => `<li><p><b>${esc(t.top)} › ${esc(t.name)}</b><small>${md(t.since)}부터 · ${esc(t.basis)}</small></p><button type="button" class="bl-btn" data-labcat="${esc(t.name)}">끄기</button></li>`).join("")}</ul>`
            : `<p class="bl-sub">아직 없어요. 같은 주제 글이 ${L.rules.topic_min}편 이상 모이고 그 글들의 조회가 같은 카테고리 평균 이상이면, 점검 때 그 주제를 따로 나눠요.</p>`}
          ${C.cand.length ? `<p class="bl-sub">다음 점검 후보: ${C.cand.slice(0, 3).map((c) => `${esc(c.name)}(${c.n}편, 글당 ${nf(c.med)}회)`).join(" · ")}</p>` : ""}
          ${C.off.length ? `<p class="bl-sub">꺼 둔 것: ${C.off.map((o) => `${esc(o)} <button type="button" class="bl-lab-link" data-labcat="${esc(o)}" data-on="1">다시 켜기</button>`).join(" · ")}</p>` : ""}</div>
        <p class="bl-sub">갈래 하위 카테고리와 '○○ 맛집'은 글이 3편 모이면 생겨요. 만들기만 하고, 카테고리를 지우거나 올린 글을 옮기지는 않아요.</p></section>`;
    // 내가 누를 일
    const T = L.todo;
    const todo = `<section class="bl-card"><h2>내가 누르면 되는 일</h2>
        <div class="bl-lab-ap"><h3>검색어에서 찾은 글감 <small>최근 30일 · 전용 글이 없는 말</small></h3>
          ${T.queries.length ? `<ul class="bl-lab-todo">${T.queries.map((q) => `<li><p><b>${esc(q.q)}</b><small>${q.cv}회 들어옴${q.post ? ` · 지금은 '${esc(q.post.title.slice(0, 22))}…' 글이 받는 중` : ""}</small></p>
              ${q.added ? `<em class="bl-pill go">올림</em>` : `<button type="button" class="bl-btn" data-labq="${esc(q.q)}">글감으로</button>`}</li>`).join("")}</ul>`
            : `<p class="bl-sub">${T.qn ? `들어온 검색어 ${T.qn}개는 모두 이미 다룬 글이 있어요.` : "아직 검색어로 들어온 기록이 없어요."}</p>`}</div>
        <div class="bl-lab-ap"><h3>새 기준으로 다시 쓰기 <small>올린 지 ${L.rules.refresh_d}일 지났고 지금도 읽히는 글</small></h3>
          ${T.refresh.length ? `<ul class="bl-lab-todo">${T.refresh.map((r) => `<li><p><b>${esc(r.title)}</b><small>올린 지 ${r.age}일 · 최근 7일 ${nf(r.d7)}회${r.year ? " · 제목에 연도" : ""}</small></p>
              ${r.added ? `<em class="bl-pill go">올림</em>` : `<button type="button" class="bl-btn" data-labrf="${r.pid}">다시 쓰기</button>`}</li>`).join("")}</ul>`
            : `<p class="bl-sub">아직 없어요.${T.refresh_from && T.refresh_from > L.today ? ` ${md(T.refresh_from)}부터 후보가 나오기 시작해요.` : ""} 올라간 글은 고치지 않고, 새 글로 써서 관련 글로 이어요.</p>`}</div></section>`;
    // 기록
    const KIND = { review: ["점검", "go"], hint_on: ["자동 반영", "done"], hint_off: ["되돌림", "wait"], cat: ["카테고리", "done"], manual: ["요청 반영", ""] };
    const hist = `<section class="bl-card"><h2>바꾼 기록</h2>
        <ol class="bl-lab-hist">${L.hist.map((h) => `<li><time>${md(h.at)}</time><div><em class="bl-pill ${(KIND[h.kind] || ["", ""])[1]}">${(KIND[h.kind] || ["기록"])[0]}</em><p><b>${esc(h.text)}</b>${h.why ? `<small>${esc(h.why)}</small>` : ""}</p></div></li>`).join("")}</ol></section>`;
    const R = L.rules;
    const foot = `<section class="bl-card"><details class="bl-lab-rules"><summary>판정 기준과 손대지 않는 것</summary>
          <ul><li>견주는 글: 최근 ${R.window}일 안에 네이버에 올린 글, 올린 지 7일째 조회수(가운데 값)</li>
          <li>참고: 묶음마다 ${R.min_g}편 이상, ${R.ratio}배 이상 차이</li>
          <li>뚜렷: 묶음마다 ${R.firm_g}편 이상, ${R.ratio}배 이상, 순위 검정 p ${R.p} 미만. 이때만 자동 반영</li>
          <li>바뀌는 것: 글 요청문 안내(미리 정해 둔 문장만), 대표 그림 컨셉 비중, 글감 고를 때 참고</li>
          <li>손대지 않는 것: 글 승인·발행, 하루 한도·간격, 검수, 숫자 확인, 글투, 사실 규칙. 이미 올라간 글</li></ul></details>
        <div class="bl-st-foot"><p class="bl-sub">${L.at ? `${md(L.at)} 점검함. ` : ""}다음 정기 점검 ${md(L.next)}(${L.every}일마다).</p><button type="button" class="bl-btn" data-labrev>지금 점검</button></div></section>`;
    return hero + plan + facts + applied + catCard + todo + hist + foot;
  }

  // 대표 그림 컨셉 2주 점검(v7.46): 컨셉마다 쓰는 비중과, 네이버에 올린 지 7일 지난 글의 7일 조회수
  function coverCard(c) {
    if (!c) return "";
    const nf = (x) => (x == null ? "–" : Number(x).toLocaleString("ko-KR"));
    const top = Math.max(1, ...c.concepts.map((r) => r.avg || 0));
    const row = (r, w) => `<li><span>${esc(r.name)}<small>${r.n ? `${r.n}편 · 중앙 ${nf(r.med)}회` : "아직 7일 지난 글 없음"}${w && r.w != null ? ` · 비중 ${r.w}%` : ""}</small></span><i style="--w:${Math.round((r.avg || 0) / top * 100)}%"></i><b>${r.avg == null ? "–" : nf(r.avg)}</b></li>`;
    const ttop = Math.max(1, ...c.templates.map((r) => r.avg || 0));
    return `<section class="bl-card"><h2>대표 그림 컨셉 <small>올린 지 ${c.age}일 조회 평균</small></h2>
      <ul class="bl-st-rows">${c.concepts.map((r) => row(r, true)).join("")}</ul>
      <p class="bl-sub">${c.last ? `${esc(md(c.last.at))} 점검: ${esc(c.last.note)}<br>` : ""}${c.next ? `다음 점검 ${esc(md(c.next))}. ` : ""}${c.every}일마다 컨셉마다 ${c.min}편 이상 모이면 1등 비중을 키우고, 나머지도 조금씩 계속 써서 견줘요.${c.young ? ` 아직 7일 안 된 글 ${c.young}편.` : ""} 조회수는 글감 영향이 훨씬 커서 편수가 쌓일수록 믿을 만해요.</p>
      <details class="bl-st-more"><summary>글자 틀(템플릿)별로 보기</summary>
        <ul class="bl-st-rows">${c.templates.map((r) => `<li><span>${esc(r.name)}<small>${r.n ? `${r.n}편` : "아직 없음"}</small></span><i style="--w:${Math.round((r.avg || 0) / ttop * 100)}%"></i><b>${r.avg == null ? "–" : nf(r.avg)}</b></li>`).join("")}</ul></details>
      <div class="bl-st-foot"><a class="bl-link" href="#blog/lab">개선 현황에서 모두 보기</a><button type="button" class="bl-btn" data-covrev>지금 점검</button></div></section>`;
  }

  function stats() {
    const s = B.st || {}, T = s.total, nf = (x) => Number(x || 0).toLocaleString("ko-KR"), last = s.last || {}, nd = s.nd || [];
    const tab = B.stab || "sum", per = B.stp || 7;
    const upd = last.at ? `${md(last.at)} ${hm(last.at)} 읽음` : "아직 읽지 않음";
    const foot = `<section class="bl-card"><div class="bl-st-foot"><p class="bl-sub">${upd}. 하루 서너 번 자동으로 읽어요.${last.error ? `<br><span class="bl-err">${esc(last.error)}</span>` : ""}${last.more ? `<br><span class="bl-err">유입·방문자: ${esc(last.more)}</span>` : ""}</p>
        <button type="button" class="bl-btn" data-stpull>지금 읽기</button></div>
        <a class="bl-link" href="#blog/guide">운영 가이드 보기</a></section>`;
    const seg = `<div class="bl-seg bl-st-seg" role="group" aria-label="통계 갈래">${[["sum", "요약"], ["posts", "글"], ["in", "유입"], ["who", "방문자"], ["goal", "목표"]].map(([k, l]) => `<button type="button" data-stab="${k}" aria-pressed="${tab === k}">${l}</button>`).join("")}</div>`;
    if (tab === "goal") return `${seg}${goal()}`;
    if (!T) return `${seg}<section class="bl-card"><h2>네이버 통계</h2><p class="bl-sub">${s.blog ? "아직 읽은 기록이 없어요. '지금 읽기'를 누르면 글마다 조회수와 유입 경로를 가져와요." : "네이버 블로그가 아직 연결되지 않았어요. 채널 › 연결 › 네이버 블로그에서 '네이버 메뉴 맞추기'를 먼저 해 주세요."}</p></section>${foot}`;
    const pick = `<div class="bl-st-per" role="group" aria-label="기간">${[[1, "오늘"], [7, "7일"], [30, "30일"]].map(([k, l]) => `<button type="button" data-stp="${k}" aria-pressed="${per === k}">${l}</button>`).join("")}</div>`;
    const days = nd.slice(-per), sum = (k) => days.reduce((a, d) => a + (d[k] || 0), 0);
    const merge = (key, id) => { const m = new Map(); for (const d of days) for (const r of d[key] || []) { const o = m.get(r[id]) || { ...r, cv: 0 }; o.cv += r.cv; m.set(r[id], o); } return [...m.values()].sort((a, b) => b.cv - a.cv); };
    const refs = merge("ref", "name"), qs = merge("q", "q"), urls = merge("ref_urls", "url");
    const refAll = refs.reduce((a, r) => a + r.cv, 0), refSearch = refs.filter((r) => r.search).reduce((a, r) => a + r.cv, 0);
    const share = refAll ? Math.round(refSearch / refAll * 100) : null;
    const bar = (rows, name, cls) => { const mx = Math.max(1, ...rows.map((r) => r.cv)); return `<ul class="bl-st-rows">${rows.map((r) => `<li class="${cls ? cls(r) : ""}"><span>${name(r)}</span><i style="--w:${Math.round(r.cv / mx * 100)}%"></i><b>${nf(r.cv)}</b></li>`).join("")}</ul>`; };
    const none = (t) => `<p class="bl-sub">${t}</p>`;
    let body = "";
    if (tab === "sum") {
      const D = s.daily || [], mx = Math.max(1, ...D.map((d) => d.views)), best = s.posts[0], q7 = (() => { const m = new Map(); for (const d of nd.slice(-7)) for (const r of d.q || []) m.set(r.q, (m.get(r.q) || 0) + r.cv); return [...m.entries()].sort((a, b) => b[1] - a[1])[0]; })();
      const r7 = (() => { let a = 0, b = 0; for (const d of nd.slice(-7)) for (const r of d.ref || []) { a += r.cv; if (r.search) b += r.cv; } return a ? Math.round(b / a * 100) : null; })();
      body = `<section class="bl-st-hero">
        <p class="bl-st-k">오늘 네이버 조회</p>
        <p class="bl-st-n">${T.d1 == null ? "–" : nf(T.d1)}</p>
        <p class="bl-st-s">${T.d1 == null ? "오늘부터 적기 시작했어요. 내일부터 보여요." : `최근 7일 ${nf(T.d7)}회${r7 != null ? ` · 검색으로 들어온 비율 ${r7}%` : ""}`}</p>
        ${D.length ? `<div class="bl-st-bars" role="img" aria-label="날마다 조회수. 그날 올린 글과 그전에 올린 글로 나눔">${D.map((d, i) => `<i class="${i === D.length - 1 ? "now" : ""}" style="--h:${Math.max(3, Math.round(d.views / mx * 100))}%" title="${d.day} ${d.views}회${d.new != null ? ` · 그날 올린 글 ${d.new}회` : ""}">${d.new && d.views ? `<b style="height:${Math.round(d.new / d.views * 100)}%"></b>` : ""}<em>${d.views || ""}</em><span>${d.day.slice(8)}</span></i>`).join("")}</div>
        <p class="bl-st-key"><span class="n"></span>그날 올린 글 <span class="o"></span>그전에 올린 글${(() => { const t = D[D.length - 1]; return t && t.new != null && t.views ? ` · 오늘은 ${nf(t.new)}회 / ${nf(t.views - t.new)}회` : ""; })()}</p>` : ""}
        <dl class="bl-st-sum"><div><dt>누적 조회</dt><dd>${nf(T.views)}</dd></div><div><dt>올린 글</dt><dd>${nf(T.posts)}</dd></div><div><dt>글당 평균</dt><dd>${T.avg}</dd></div></dl>
      </section>
      <section class="bl-card"><h2>눈여겨볼 것</h2><ul class="bl-st-note">
        ${best && best.views ? `<li>가장 많이 본 글은 <b>${esc(best.title)}</b> (${nf(best.views)}회)</li>` : "<li>아직 조회가 잡힌 글이 없어요</li>"}
        ${r7 != null ? `<li>최근 7일 유입의 <b>${r7}%</b>가 검색에서 왔어요${r7 < 30 ? " — 아직 검색에 덜 잡혀 있어요" : ""}</li>` : ""}
        ${q7 ? `<li>가장 많이 들어온 검색어는 <b>${esc(q7[0])}</b> (${q7[1]}회)</li>` : ""}
        ${s.cats.length > 1 && s.cats[0].avg ? `<li>글당 조회가 가장 높은 갈래는 <b>${esc(s.cats[0].name)}</b> (평균 ${s.cats[0].avg}회)</li>` : ""}
        ${T.zero ? `<li>아직 조회가 0인 글 ${T.zero}개</li>` : ""}</ul></section>
      <section class="bl-card"><h2>갈래마다 <small>글당 평균 조회</small></h2>
        ${bar(s.cats.map((c) => ({ ...c, cv: c.avg })), (c) => `${esc(c.name)}<small>${c.posts ? `${c.posts}개 · 모두 ${nf(c.views)}회` : "아직 글 없음"}</small>`)}</section>
      ${coverCard(s.cover)}
      ${s.google ? `<section class="bl-card"><h2>구글 검색 <small>블로그스팟 · 최근 28일</small></h2>
        <dl class="bl-st-sum light"><div><dt>클릭</dt><dd>${nf(s.google.clicks)}</dd></div><div><dt>노출</dt><dd>${nf(s.google.impr)}</dd></div><div><dt>글</dt><dd>${nf(s.google.posts)}</dd></div></dl></section>` : ""}`;
    } else if (tab === "posts") {
      const by = B.stsort || "views", list = [...s.posts].sort((a, b) => (b[by] || 0) - (a[by] || 0) || b.views - a.views), pmx = Math.max(1, ...list.map((p) => p[by] || 0));
      body = `<section class="bl-card"><h2>글마다 조회수 <small>${T.posts}개</small></h2>
        <div class="bl-st-per" role="group" aria-label="차례">${[["views", "누적 순"], ["d1", "오늘 순"]].map(([k, l]) => `<button type="button" data-stsort="${k}" aria-pressed="${by === k}">${l}</button>`).join("")}</div>
        <ol class="bl-st-posts">${list.map((p) => `<li style="--w:${((p[by] || 0) / pmx).toFixed(3)}">
          <a href="${p.pid ? `#blog/post?id=${p.pid}` : esc(p.url)}" ${p.pid ? "" : 'target="_blank" rel="noopener"'}><b>${esc(p.title)}</b>
          <small>${esc((p.added || "").slice(5).replace("-", "/"))} · ${esc(p.cat || "기타")}${p.likes ? ` · 공감 ${p.likes}` : ""}${p.comments ? ` · 댓글 ${p.comments}` : ""}</small></a>
          <span class="bl-st-v"><b>${nf(p.views)}</b>${p.d1 ? `<em>오늘 ${nf(p.d1)}</em>` : ""}</span></li>`).join("")}</ol></section>`;
    } else if (tab === "in") {
      // 유입 경로 그래프(v7.74, 사용자: "유입경로도 통계쪽에 그래프로 알기쉽게 보여줘"): 네이버가 준 경로를 네 묶음으로 모아 비율 띠와 날마다 쌓은 막대로
      const GR = [["s", "검색", "검색 결과에서 눌러 들어옴"], ["h", "홈판 추천", "네이버 앱 첫 화면에 추천돼 들어옴"], ["b", "블로그 안", "블로그 홈·이웃·다른 글에서 들어옴"], ["a", "AI 답변", "ChatGPT·퍼플렉시티 같은 AI 답변의 링크로 들어옴"], ["e", "그 밖", "주소 직접 입력, 다른 사이트 등"]];
      const AI = /chatgpt|openai|perplexity|gemini|bard\.google|copilot|claude\.ai|wrtn|뤼튼|clova|cue\.search|ai\s*브리핑|genspark|felo\.ai|you\.com|phind/i;      // AI 답변에서 온 유입(v7.75)
      const grp = (r) => (AI.test(r.name) ? "a" : r.search ? "s" : /메인|홈판|홈피드/.test(r.name) ? "h" : /블로그/.test(r.name) ? "b" : "e");
      const tally = (ds) => { const o = { s: 0, h: 0, b: 0, a: 0, e: 0 }; for (const d of ds) for (const r of d.ref || []) o[grp(r)] += r.cv; return o; };
      const G = tally(days), gAll = GR.reduce((a, [k]) => a + G[k], 0), pc = (n) => (gAll ? Math.round(n / gAll * 100) : 0);
      const top = GR.map(([k, l]) => ({ k, l, n: G[k] })).sort((a, b) => b.n - a.n)[0];
      const dd = nd.slice(-14).map((d) => { const o = tally([d]); return { day: d.day, o, tot: o.s + o.h + o.b + o.a + o.e }; }), dmx = Math.max(1, ...dd.map((d) => d.tot));
      const flow = !gAll ? "" : `<section class="bl-st-hero bl-in-hero">
        <p class="bl-st-k">유입 경로 · ${per === 1 ? "오늘" : `최근 ${per}일`}</p>
        <p class="bl-st-n">${pc(top.n)}<small>%</small><span>${esc(top.l)}</span></p>
        <p class="bl-st-s">모두 ${nf(gAll)}회 가운데 ${GR.filter(([k]) => G[k]).map(([k, l]) => `${l} ${nf(G[k])}회`).join(" · ")}</p>
        <div class="bl-in-split" role="img" aria-label="${GR.map(([k, l]) => `${l} ${pc(G[k])}%`).join(", ")}">${GR.filter(([k]) => G[k]).map(([k]) => `<i class="${k}" style="flex:${G[k]}"></i>`).join("")}</div>
        <ul class="bl-in-leg">${GR.map(([k, l, t]) => `<li><i class="${k}"></i><span>${l}<small>${t}</small></span><b>${pc(G[k])}%</b></li>`).join("")}</ul>
        ${dd.filter((d) => d.tot).length > 1 ? `<p class="bl-in-cap">날마다 <small>최근 ${dd.length}일</small></p>
        <div class="bl-in-bars" role="img" aria-label="날마다 유입 경로별 조회">${dd.map((d, i) => `<div class="${i === dd.length - 1 ? "now" : ""}">${d.tot ? `<em>${nf(d.tot)}</em>` : ""}<p style="height:${d.tot ? Math.max(4, Math.round(d.tot / dmx * 100)) : 2}%">${d.tot ? GR.filter(([k]) => d.o[k]).reverse().map(([k]) => `<i class="${k}" style="flex:${d.o[k]}"></i>`).join("") : `<i class="z" style="flex:1"></i>`}</p><span>${d.day.slice(8)}</span></div>`).join("")}</div>` : ""}
      </section>`;
      const aiRefs = refs.filter((r) => AI.test(r.name)), aiUrls = urls.filter((r) => AI.test(r.url)), aiN = aiRefs.reduce((a, r) => a + r.cv, 0);
      const aiAll = nd.reduce((a, d) => a + (d.ref || []).filter((r) => AI.test(r.name)).reduce((x, r) => x + r.cv, 0), 0);
      const aiCard = `<section class="bl-card"><h2>AI 답변에서 들어온 조회 <small>${per === 1 ? "오늘" : `최근 ${per}일`} · ${nf(aiN)}회</small></h2>
        ${aiRefs.length ? bar(aiRefs.slice(0, 8), (r) => esc(r.name), () => "s") : none(aiAll ? `이 기간에는 없어요. 적어 둔 기간 전체로는 ${nf(aiAll)}회예요.` : "아직 없어요. ChatGPT·퍼플렉시티·제미나이 같은 AI가 답에 이 블로그 글을 링크로 달고, 읽는 사람이 그 링크를 누르면 여기에 잡혀요.")}
        ${aiUrls.length ? `<ul class="bl-st-urls">${aiUrls.slice(0, 5).map((r) => `<li><a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.url.replace(/^https?:\/\//, "").slice(0, 70))}</a><b>${nf(r.cv)}</b></li>`).join("")}</ul>` : ""}
        <p class="bl-sub">셀 수 있는 것은 눌러서 들어온 조회뿐이에요. AI가 글을 인용만 하고 아무도 누르지 않은 횟수, 네이버 AI 브리핑에 실린 횟수는 네이버 통계에 따로 나오지 않아 여기서도 셀 수 없어요.</p></section>`;
      body = `${pick}${flow}${aiCard}
      <section class="bl-card"><h2>경로별로 자세히 <small>${per === 1 ? "오늘" : `최근 ${per}일`} · ${nf(refAll)}회</small></h2>
        ${share != null ? `<div class="bl-st-split" role="img" aria-label="검색 ${share}%"><i style="--w:${share}%"></i></div><p class="bl-st-leg"><span class="s">검색 ${share}%</span><span>그 밖 ${100 - share}%</span></p>` : ""}
        ${refs.length ? bar(refs.slice(0, 12), (r) => esc(r.name), (r) => (r.search ? "s" : "")) : none("이 기간에 잡힌 유입이 없어요.")}</section>
      <section class="bl-card"><h2>검색어 <small>네이버 검색으로 들어온 말</small></h2>
        ${qs.length ? bar(qs.slice(0, 20), (r) => esc(r.q), () => "s") : none("아직 검색어로 들어온 기록이 없어요. 검색에 잡히기 시작하면 여기에 쌓여요.")}</section>
      ${urls.length ? `<section class="bl-card"><h2>상세 유입 주소 <small>많은 순</small></h2>
        <ul class="bl-st-urls">${urls.slice(0, 8).map((r) => `<li><a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.url.replace(/^https?:\/\//, "").slice(0, 70))}</a><b>${nf(r.cv)}</b></li>`).join("")}</ul></section>` : ""}`;
    } else {
      const dm = new Map(); for (const d of days) for (const r of d.demo || []) { const o = dm.get(r.age) || { age: r.age, m: 0, f: 0 }; o.m += r.m; o.f += r.f; dm.set(r.age, o); }
      const tot = dm.get("total") || { m: 0, f: 0 }, ages = [...dm.values()].filter((r) => r.age !== "total" && (r.m + r.f)), amx = Math.max(1, ...ages.map((r) => r.m + r.f));
      const pc = days.reduce((a, d) => a + ((d.device || {}).pc || 0), 0), mo = days.reduce((a, d) => a + ((d.device || {}).mobile || 0), 0), mp = pc + mo ? Math.round(mo / (pc + mo) * 100) : null;
      const sex = tot.m + tot.f ? Math.round(tot.m / (tot.m + tot.f) * 100) : null;
      body = `${pick}
      <section class="bl-card"><h2>방문 <small>${per === 1 ? "오늘" : `최근 ${per}일`}</small></h2>
        <dl class="bl-st-sum light four"><div><dt>조회</dt><dd>${nf(sum("cv"))}</dd></div><div><dt>방문자</dt><dd>${days.some((d) => d.uv != null) ? nf(sum("uv")) : "–"}</dd></div><div><dt>공감</dt><dd>${nf(sum("like"))}</dd></div><div><dt>댓글</dt><dd>${nf(sum("comment"))}</dd></div></dl>
        <p class="bl-sub">방문자 수는 네이버가 하루가 끝난 뒤에 줘서 오늘 치는 빠져 있어요. 이웃 증감 ${days.reduce((a, d) => a + (d.rel || 0), 0)}명.</p></section>
      <section class="bl-card"><h2>성별 · 나이 <small>조회 기준</small></h2>
        ${sex != null ? `<div class="bl-st-split" role="img" aria-label="남성 ${sex}%"><i style="--w:${sex}%"></i></div><p class="bl-st-leg"><span class="s">남성 ${sex}%</span><span>여성 ${100 - sex}%</span></p>` : ""}
        ${ages.length ? `<ul class="bl-st-rows">${ages.map((r) => `<li class="s"><span>${esc((s.ages || {})[r.age] || r.age)}</span><i style="--w:${Math.round((r.m + r.f) / amx * 100)}%"></i><b>${nf(r.m + r.f)}</b></li>`).join("")}</ul>` : none("로그인한 방문자가 아직 적어 나이대가 잡히지 않았어요.")}</section>
      <section class="bl-card"><h2>기기</h2>
        ${mp != null ? `<div class="bl-st-split" role="img" aria-label="모바일 ${mp}%"><i style="--w:${mp}%"></i></div><p class="bl-st-leg"><span class="s">모바일 ${mp}% (${nf(mo)})</span><span>PC ${100 - mp}% (${nf(pc)})</span></p>` : none("아직 기록이 없어요.")}</section>`;
    }
    return `${seg}${body}${foot}`;
  }

  // ---------- 목표(v7.20): 월 100만 원 로드맵 — 달마다 목표 대비 실적 + 단계별 체크리스트 ----------
  const nfk = (x) => Number(x || 0).toLocaleString("ko-KR");
  const won = (n) => (n == null ? "–" : n >= 10000 ? `${+(n / 10000).toFixed(n % 10000 ? 1 : 0)}만 원` : `${nfk(n)}원`);
  const mon = (m) => `${Number(m.slice(5, 7))}월`;
  function goal() {
    const G = B.goal;
    if (!G) return `<p class="bl-empty">불러오는 중…</p>`;
    const M = G.months, cur = G.this, open = M.filter((x) => x.past || x.now);
    const sel = B.gm || (cur ? cur.month : (open[open.length - 1] || M[0]).month), sm = M.find((x) => x.month === sel) || M[0];
    const pct = (a, b) => (b ? Math.min(100, Math.round((a || 0) / b * 100)) : 0);
    const act = cur && cur.actual != null ? cur.actual : null;
    const old = G.old, oldSt = !old ? null : old.per >= G.old_ok ? ["순항", "ok"] : old.per < G.old_bad ? ["점검", "bad"] : ["주의", "mid"];
    const hero = `<section class="bl-st-hero bl-gl-hero">
      <p class="bl-st-k">${cur ? `${mon(cur.month)} 실적` : "로드맵 기간 밖"}<span class="bl-gl-of">최종 목표 월 ${won(G.goal)} · 2027년 6월</span></p>
      <p class="bl-st-n">${act == null ? "–" : won(act)}</p>
      <p class="bl-st-s">${cur ? (cur.goal ? `이번 달 목표 ${won(cur.goal)} · ${act == null ? "실적 아직 안 적음" : `${pct(act, cur.goal)}% 달성`}` : "이번 달은 기반 다지기 — 수익 목표 없음") : ""}</p>
      ${cur && cur.goal ? `<div class="bl-gl-track" role="img" aria-label="이번 달 목표 대비 ${pct(act, cur.goal)}%"><i style="--w:${pct(act, cur.goal)}%"></i></div>` : ""}
      <dl class="bl-st-sum"><div><dt>네이버 하루 평균</dt><dd>${cur && cur.avg != null ? nfk(cur.avg) : "–"}<small> / ${cur ? nfk(cur.goal_views) : "–"}</small></dd></div>
        <div><dt>조회 어림 수익</dt><dd>${cur && cur.guess != null ? won(cur.guess) : "–"}</dd></div>
        <div><dt>이번 달 남은 날</dt><dd>${G.left_days}일</dd></div></dl></section>`;
    const mx = G.goal;
    const ladder = `<section class="bl-card"><h2>달마다 목표 대비 실적 <small>막대 끝 = 월 ${won(mx)}</small></h2>
      <ol class="bl-gl-months">${M.map((x) => `<li class="${x.now ? "now" : x.past ? "past" : ""}"><span class="bl-gl-m">${mon(x.month)}${x.now ? "<em>지금</em>" : ""}</span>
        <span class="bl-gl-bar" style="--g:${pct(x.goal, mx)}%;--a:${pct(x.actual, mx)}%"><i class="g"></i><i class="a"></i></span>
        <span class="bl-gl-v"><b>${x.actual == null ? (x.past || x.now ? "–" : "") : won(x.actual)}</b><small>${x.goal ? `목표 ${won(x.goal)}` : "기반"}</small></span>
        <span class="bl-gl-vw">네이버 하루 ${x.avg != null ? `<b>${nfk(x.avg)}</b>` : "–"} / ${nfk(x.goal_views)}회${x.guess != null ? ` · 어림 ${won(x.guess)}` : ""}</span></li>`).join("")}</ol>
      <p class="bl-gl-key"><span class="g"></span>목표 <span class="a"></span>실적(직접 적은 금액)</p></section>`;
    const sig = `<section class="bl-card"><h2>점검 지표</h2>
      <div class="bl-gl-sig">
        <div><small>예전 글 1편당 하루 조회</small><b>${old ? old.per : "–"}<i>회</i></b>${oldSt ? `<span class="bl-gl-pill ${oldSt[1]}">${oldSt[0]}</span>` : ""}
          <p>${old ? `${md(old.day)}${old.full ? "" : "(오늘, 진행 중)"} 그전 글 ${old.posts}편이 ${nfk(old.views)}회` : "통계가 쌓이면 보여요"}. ${G.old_ok}회 이상이면 계속, ${G.old_bad}회 밑이면 발행량을 줄이고 원인을 봐요.</p></div>
        <div><small>${cur ? mon(cur.month) + " " : ""}네이버 하루 평균</small><b>${cur && cur.avg != null ? nfk(cur.avg) : "–"}<i>회</i></b>${cur && cur.avg != null ? `<span class="bl-gl-pill ${cur.avg >= cur.goal_views ? "ok" : "mid"}">${cur.avg >= cur.goal_views ? "목표 넘음" : `목표 ${nfk(cur.goal_views)}회`}</span>` : ""}
          <p>${cur && cur.days ? `${cur.days}일치 · 모두 ${nfk(cur.views)}회` : "아직 이번 달 기록이 없어요"}. 어림 수익은 조회 × ${G.rate}원(애드포스트 + 제휴 기본 시나리오)이에요.</p></div>
      </div></section>`;
    const rev = sm.rev || {};
    const inputs = `<section class="bl-card"><h2>수익원별 실적 적기</h2>
      <div class="bl-gl-mpick"><label for="blGoalM">달</label><select id="blGoalM" class="bl-in" data-gm>${(open.length ? open : [M[0]]).map((x) => `<option value="${x.month}" ${x.month === sel ? "selected" : ""}>${x.month.slice(0, 4)}년 ${mon(x.month)}</option>`).join("")}</select></div>
      <ul class="bl-gl-src">${G.sources.map((s) => `<li><div><b>${esc(s.name)}</b><small>${esc(s.how)} · 6월 목표 ${won(s.goal)}</small></div>
        <label class="bl-gl-in"><input class="bl-in" inputmode="numeric" data-grev="${s.key}" value="${rev[s.key] != null ? nfk(rev[s.key]) : ""}" placeholder="0" aria-label="${esc(s.name)} ${mon(sel)} 수익(원)"><span>원</span></label></li>`).join("")}</ul>
      <button type="button" class="bl-btn main wide" data-gsave>${mon(sel)} 실적 저장</button>
      <p class="bl-sub">애드포스트·애드센스·쇼핑커넥트·쿠팡·크몽 화면에서 본 그 달 금액을 적어 주세요. 앱이 수익을 읽어 오는 길은 없어서, 적지 않은 달은 어림으로 채우지 않고 비워 둬요.</p></section>`;
    const stages = G.stages.map((st, i) => `<section class="bl-card bl-gl-stage ${st.now ? "now" : st.past ? "past" : ""}"><details data-det="gl-${st.key}" ${(B.det["gl-" + st.key] ?? st.now) ? "open" : ""}>
      <summary><span class="bl-gl-sn">${st.done === st.items.length ? "✓" : i}</span><span class="bl-gl-st"><b>${esc(st.name)}${st.now ? "<em>지금</em>" : ""}</b><small>${mon(st.from)}${st.to !== st.from ? `~${mon(st.to)}` : ""} · ${esc(st.aim)}</small></span>
        <span class="bl-gl-cnt">${st.done}/${st.items.length}</span></summary>
      <i class="bl-gl-prog" style="--w:${pct(st.done, st.items.length)}%"></i>
      <ul class="bl-checks">${st.items.map((x) => `<li><label><input type="checkbox" data-gcheck="${x.key}" ${x.done ? "checked" : ""} ${x.auto ? "disabled" : ""}><span>${esc(x.text)}${x.auto ? "<small>앱이 숫자를 보고 체크</small>" : ""}</span></label></li>`).join("")}</ul></details></section>`).join("");
    return `${hero}${ladder}${sig}<h2 class="bl-gl-h">단계별 체크리스트</h2>${stages}${inputs}
      <p class="bl-sub bl-gl-foot">구성: 네이버 30만 + 블로그스팟 25만 + 리뷰·비교 글 20만 + 크몽 25만 = 월 100만 원. 매달 말 실적을 적고, 뒤처진 수익원에 다음 달 시간을 몰아주세요.</p>`;
  }

  // ---------- 가이드 ----------
  function guide(v) {
    const areas = [...new Set(v.checks.map((x) => x.area))], done = v.checks.filter((x) => x.done).length;
    return `<section class="bl-card bl-guide"><h2>생성글 다채널 게시 가이드</h2>
        <p class="bl-sub">원본 허브(블로그스팟) + 네이버 재작성판 + SNS 요약 링크 + 검색 등록. 플랫폼별 규칙·할 일·하지 말 것을 11쪽에 정리했어요.</p>
        <a class="bl-btn main" href="blog/guide.pdf" target="_blank" rel="noopener">가이드 PDF 열기</a></section>
      <section class="bl-card"><h2>하루 흐름</h2>
        <ol class="bl-flow">
          <li><b>이슈 모으기</b><span>매일 정한 시각에 자동(구글 트렌드·뉴스). 알림이 와요</span></li>
          <li><b>선별 요청 1번</b><span>요청문 복사 → 대화창 → 답 붙여넣기</span></li>
          <li><b>글 요청 2~3번</b><span>고른 이슈마다. 웹 검색이 켜진 대화창에서</span></li>
          <li><b>검수 보고 승인</b><span>숫자 근거·출처 주소·베끼기·중복을 앱이 먼저 확인</span></li>
          <li><b>채널 옮기기</b><span>네이버판 붙여넣기, 쓰레드는 자동, 핀은 복사</span></li>
        </ol></section>
      <section class="bl-card"><h2>시작 체크리스트 <small>${done}/${v.checks.length}</small></h2>
        ${areas.map((a) => `<h3 class="bl-ah">${esc(a)}</h3><ul class="bl-checks">${v.checks.filter((x) => x.area === a).map((x) => `<li><label>
          <input type="checkbox" data-check="${x.key}" ${x.done ? "checked" : ""} ${x.auto ? "disabled" : ""}><span>${esc(x.text)}${x.auto ? "<small>앱이 연결 상태로 체크</small>" : ""}</span></label></li>`).join("")}</ul>`).join("")}</section>`;
  }

  async function issues() {
    const d = await GET("/api/blog/issues?f=all"), ST = { new: "선별 전", accepted: "채택", drafting: "글 요청 중", drafted: "글 됨", rejected: "버림", skipped: "건너뜀" };
    return `<ul class="bl-iss">${d.rows.map((r) => `<li><span class="bl-pill ${r.status === "rejected" || r.status === "skipped" ? "off" : r.status === "drafted" ? "done" : "wait"}">${ST[r.status] || r.status}</span>
      <div><b>${esc(r.title)}</b><small>${esc(r.source)}${r.traffic ? ` · ${esc(r.traffic)}` : ""}${r.score != null ? ` · ${r.score}점` : ""} · ${md(r.fetched)}${r.reason ? ` · ${esc(r.reason)}` : ""}</small></div></li>`).join("") || `<li><div>아직 모은 이슈가 없어요</div></li>`}</ul>`;
  }

  // ---------- 그리기 ----------
  async function draw() {
    const host = $("#blApp");
    if (!host) return;
    clearTimeout(B.pollT);
    if (B.sub === "post") {
      host.innerHTML = detail(B.post);
      nvImgs();
      const nvf = B.post.naver_full || {};
      const busy = (nvf.ego || {}).state === "running" || (nvf.want && !nvf.posted) || ((B.post.research || {}).ego || {}).state === "running";
      if (busy) B.pollT = setTimeout(() => { if ($("#blApp") === host) reload().catch(() => {}); }, 5000);
      return;
    }
    if (B.sub === "chan" && B.v.conn.ego && B.v.conn.ego.ready == null && (!B.sheet || B.sheet === "ego")) B.pollT = setTimeout(() => { if ($("#blApp") === host) reload().catch(() => {}); }, 5000);
    if (B.sub === "issues") { host.innerHTML = await issues(); return; }
    host.innerHTML = ({ today, posts, chan, guide, stats, lab, sched, log: logs }[B.sub] || today)(B.v);
    nvImgs();
    if (B.sheet) { if (B.sub === "chan") showSheet(); else closeSheet(); }
  }
  // 갈래별 캐릭터(v6.60): 서버가 받아 둔 영상에서 장면을 뽑아 보내면 서버가 움짤로 만든다(서버에는 영상을 푸는 도구가 없어서 화면이 대신 한다)
  let mascotBusy = false;
  async function mascotBuild() {
    if (mascotBusy) return [];
    mascotBusy = true;
    const done = [];
    try {
      const st = await GET("/api/blog/mascot");
      for (const key of st.pending || []) {
        const res = await fetch(apiBase() + `/api/blog/mascot/${key}/video`, { headers: authHeaders() });
        if (!res.ok) continue;
        const v = document.createElement("video");
        v.muted = true; v.playsInline = true; v.src = URL.createObjectURL(await res.blob());
        await new Promise((ok, no) => { v.onloadeddata = ok; v.onerror = no; setTimeout(no, 15000); });
        const c = document.createElement("canvas"); c.width = c.height = 360;
        const g = c.getContext("2d"), frames = [];
        for (let t = 0; t < Math.min(v.duration, 6) - 0.05 && frames.length < 60; t += 0.1) {
          await new Promise((ok) => { v.onseeked = ok; v.currentTime = t; setTimeout(ok, 1500); });
          g.drawImage(v, 0, 0, 360, 360);
          frames.push(c.toDataURL("image/jpeg", 0.86));
        }
        URL.revokeObjectURL(v.src);
        done.push(await api("POST", `/api/blog/mascot/${key}/frames`, { frames }));
      }
    } finally { mascotBusy = false; }
    return done;
  }
  window.blogMascotBuild = mascotBuild;

  async function reload(full) {
    B.v = await GET("/api/blog");
    {     // v7.19·v7.38: 준비가 덜 된 글(검수 중·다시 쓰는 중·삽화/한장요약 기다림·확인 필요)은 '내 차례'에서 빼서 '준비 중'에 둔다
      // v7.68: fish.audio 그림(한장요약·대표 삽화)이 다 들어오기 전인 글은 글 목록에 보이지 않는다(사용자: "fish오디오 그림 반영이 모두 완료된 경우에만 여기 목록에")
      const all = B.v.posts.pending || [], pend = all.filter((p) => !p.fish);
      const prep = (p) => (p.prep && p.prep.length) || (p.rv && p.rv.busy);
      B.v.fishq = all.filter((p) => p.fish);
      B.v.rvg = pend.filter(prep);
      B.v.posts.pending = pend.filter((p) => !prep(p));
    }
    if (full) B.picks = null;
    if (B.sub === "post" && B.post) B.post = await GET(`/api/blog/post/${B.post.id}`);
    if (B.sub === "lab") B.lab = await GET("/api/blog/lab");
    if (B.sub === "sched") { const keep = scDirty(); B.sc = await GET("/api/blog/sched"); if (!keep || !B.scd) B.scd = scDraft(B.sc); }
    if (B.sub === "stats") B.st = await GET("/api/blog/stats");
    if (B.sub === "stats" && B.stab === "goal") B.goal = await GET("/api/blog/goal");
    if (B.sub === "log") B.lg = await logGet();
    await draw();
  }
  const act = async (fn, ok, full) => { const r = await run(fn, ok); await reload(full); return r; };

  function parseLinks(text) {
    return String(text || "").split("\n").map((l) => l.split("|").map((x) => x.trim())).filter((x) => x[1] && x[1].startsWith("http"))
      .map(([title, url, kw]) => ({ title, url, keywords: (kw || "").split(",").map((w) => w.trim()).filter(Boolean) }));
  }

  async function onClick(e) {
    const t = (sel) => e.target.closest(sel);
    let b;
    if ((b = t("[data-copy]"))) {
      const a = B.v.asks.find((x) => x.id === Number(b.dataset.copy));
      if (a && await copyText(a.prompt, "요청문을 복사했어요. 대화창에 붙여 넣어 주세요")) { B.open[a.id] = Math.max(1, B.open[a.id] || 0); draw(); }
      return;
    }
    if ((b = t("[data-bcopy]"))) {
      if (await copyText(bundleText(bundleAsks(B.v.asks)), "묶음 요청문을 복사했어요. 대화창에 붙여 넣어 주세요")) { B.open.bundle = Math.max(1, B.open.bundle || 0); draw(); }
      return;
    }
    if ((b = t("[data-bwent]"))) { B.open.bundle = 2; setTimeout(draw, 300); return; }
    if (B.sub === "sched" && B.scd && B.sc) {      // 발행 시간표: 고치는 동안은 화면 안에서만 바뀌고, 저장을 눌러야 서버에 간다
      const D = B.scd;
      if ((b = t("[data-sca]"))) {
        const rows = D.kinds[b.dataset.sca], last = rows[rows.length - 1];
        const mins = last ? Math.min(23 * 60 + 30, Number(last.t.slice(0, 2)) * 60 + Number(last.t.slice(3)) + 180) : 9 * 60;
        let tt = `${String(Math.floor(mins / 60)).padStart(2, "0")}:${String(mins % 60).padStart(2, "0")}`;
        while (rows.some((x) => x.t === tt)) tt = `${tt.slice(0, 3)}${String((Number(tt.slice(3)) + 10) % 60).padStart(2, "0")}`;
        rows.push({ t: tt, n: 1 });
        rows.sort((x, y) => x.t.localeCompare(y.t));
        return draw();
      }
      if ((b = t("[data-scn]"))) { const [k, i, d] = b.dataset.scn.split(":"); const s = D.kinds[k][Number(i)]; s.n = Math.max(1, Math.min(B.sc.limits.n, s.n + Number(d))); return draw(); }
      if ((b = t("[data-scx]"))) { const [k, i] = b.dataset.scx.split(":"); D.kinds[k].splice(Number(i), 1); return draw(); }
      if (t("[data-screset]")) { B.scd = scDraft(B.sc); return draw(); }
      if (t("[data-scfill]")) {                   // 지난 며칠 실제로 올라간 편수·시각으로 채운다(저장은 따로)
        const G = B.sc.suggest;
        if (!G || !G.total) { toast("채울 기준이 아직 없어요", true); return; }
        if (scTotal(D) && !confirm("지금 넣은 시각을 지우고 지금 발행 기준으로 다시 채울까요?")) return;
        for (const [k, rows] of Object.entries(G.kinds)) D.kinds[k] = rows.map((x) => ({ t: x.t, n: x.n }));
        toast("지금 발행 기준으로 채웠어요. 고친 뒤 저장을 눌러 주세요"); return draw();
      }
      if (t("[data-scsave]")) {
        const r = await run(() => api("PUT", "/api/blog/sched", { on: D.on, kinds: D.kinds }), null);
        B.sc = r; B.scd = scDraft(r); toast(r.msg); return draw();
      }
    }
    if ((b = t("[data-banswer]"))) {
      const text = $("#blAnsBundle").value;
      if (!text.trim()) return toast("받은 답을 먼저 붙여 넣어 주세요", true);
      b.disabled = true; b.textContent = "반영하는 중…";
      try {
        const r = await run(() => api("POST", "/api/blog/asks/bundle", { text }), null);
        const bad = r.results.filter((x) => !x.ok);
        toast(r.msg + (bad.length ? ` — ${bad[0].msg}` : ""), !!bad.length);
        if (!r.left) delete B.open.bundle;
        await reload(true);
      } catch (err) { await reload(); }
      return;
    }
    if ((b = t("[data-went]"))) { B.open[b.dataset.went] = 2; setTimeout(draw, 300); return; }
    if ((b = t("[data-answer]"))) {
      const id = Number(b.dataset.answer), text = $(`#blAns${id}`).value;
      if (!text.trim()) return toast("받은 답을 먼저 붙여 넣어 주세요", true);
      b.disabled = true; b.textContent = "반영하는 중…";
      try {
        const r = await run(() => api("POST", `/api/blog/ask/${id}/answer`, { text }), null);
        toast(r.msg); delete B.open[id];
        if (r.post && B.sub !== "post") { location.hash = `#blog/post?id=${r.post}`; return; }
        await reload(r.kind === "triage");
      } catch (err) { await reload(); }
      return;
    }
    if ((b = t("[data-rvdo]")) && B.post && B.post.rv && B.post.rv.doc) {      // 검수팀이 끝내 통과시키지 못한 글(v7.24): 결재 문서를 여기서 바로 처리
      const a = b.dataset.rvdo;
      b.disabled = true;
      await act(() => api("POST", "/api/team/decide", { id: B.post.rv.doc, action: a }), a === "rewrite" ? "검수팀 의견대로 다시 쓰게 했어요" : "버렸어요").catch(() => {});
      if (a === "discard") location.hash = "#blog/today";
      return;
    }
    if ((b = t("[data-prephand]"))) {
      const id = +b.dataset.prephand;
      try { B.ph = await api("POST", `/api/blog/post/${id}/prep_hand`, {}); } catch (e) { return; }
      openSheet("내가 직접 하기", prepSheet(B.ph));
      return;
    }
    if ((b = t("[data-phcopy]"))) {
      const H = B.ph, k = b.dataset.phcopy;
      if (!H) return;
      const txt = { claude: H.claude, ask: H.ask && H.ask.prompt, sheet: H.sheet && H.sheet.prompt, art: H.art && H.art.prompt }[k];
      await copyText(txt || "", k === "claude" ? "지시문을 복사했어요. Claude 대화창에 붙여 넣어요" : "요청문을 복사했어요");
      if (k === "ask" || (k === "claude" && H.ask)) api("POST", `/api/blog/post/${H.post}/prep_hand`, { take: H.ask.id }).catch(() => {});
      return;
    }
    if ((b = t("[data-phdo]"))) {
      const H = B.ph, k = b.dataset.phdo;
      if (!H) return;
      const val = (sel) => ($(sel) || {}).value ? $(sel).value.trim() : "";
      const job = { ask: () => api("POST", `/api/blog/ask/${H.ask.id}/answer`, { text: val("#blPhAns") }),
        sheet: () => api("POST", `/api/blog/post/${H.post}/sheet_ai`, { url: val("#blPhSheet") }),
        sheetoff: () => api("POST", `/api/blog/post/${H.post}/sheet_ai_off`, { off: true }),
        art: () => api("POST", `/api/blog/post/${H.post}/art`, { urls: [val("#blPhArt")] }) }[k];
      if (k !== "sheetoff" && !val({ ask: "#blPhAns", sheet: "#blPhSheet", art: "#blPhArt" }[k])) return toast("먼저 붙여 넣어 주세요", true);
      b.disabled = true;
      const ok = await act(job, { ask: "답을 넣었어요", sheet: "한장요약을 넣었어요", sheetoff: "앱이 그린 한장요약으로 써요", art: "삽화를 넣었어요" }[k]).then(() => true).catch(() => false);
      b.disabled = false;
      if (ok) { try { B.ph = await api("POST", `/api/blog/post/${H.post}/prep_hand`, {}); openSheet("내가 직접 하기", prepSheet(B.ph)); } catch (e) { /* 글이 준비 끝 */ } }
      return;
    }
    if ((b = t("[data-saihead]"))) {            // 대표 이미지로 자를 높이 맞추기(v7.60): 받아 둔 미리보기 그림을 버리고 다시 받는다
      await run(() => api("POST", `/api/blog/post/${B.post.id}/sheet_head`, { d: Number(b.dataset.saihead) }), null);
      for (const k of Object.keys(B.nimg || {})) if (k.startsWith(`${B.post.id}/`)) { URL.revokeObjectURL(B.nimg[k]); delete B.nimg[k]; }
      return void await reload();
    }
    if ((b = t("[data-saioff]"))) {
      return void await act(() => api("POST", `/api/blog/post/${B.post.id}/sheet_ai_off`, { off: b.dataset.saioff === "1" }), "바꿨어요").catch(() => {});
    }
    if ((b = t("[data-shopdel]"))) {
      return void await act(() => api("POST", `/api/blog/post/${B.post.id}/shop_photo_del`, { name: b.dataset.shopdel }), "사진을 뺐어요").catch(() => {});
    }
    if ((b = t("[data-helper]"))) {
      const k = b.dataset.helper, on = b.getAttribute("aria-pressed") !== "true";
      b.disabled = true;
      await act(() => api("POST", "/api/team/helpers", { [k]: on }));
      toast(`${k === "review" ? "검수팀" : "조사팀"}을 ${on ? "켰어요" : "껐어요"}`);
      return;
    }
    if ((b = t("[data-bulkok]"))) {
      if (!confirm("검수를 통과한 글을 모두 승인할까요? 승인하면 순서대로 발행돼요. 걸린 점이 있는 글은 남겨 둬요.")) return;
      b.disabled = true;
      const r = await act(() => api("POST", "/api/blog/approve_bulk")).catch(() => null);
      if (r) toast(r.msg);
      return;
    }
    if ((b = t("[data-cancelfix]"))) { if (confirm("보강 요청을 모두 지울까요? 글은 지금 상태 그대로 승인 대기에 남아요.")) { const r = await act(() => api("POST", "/api/blog/asks/cancel_fixes")); if (r) toast(r.msg); } return; }
    if ((b = t("[data-cancel]"))) { if (confirm("이 요청을 취소할까요?")) await act(() => api("POST", `/api/blog/ask/${b.dataset.cancel}/cancel`), "취소했어요"); return; }
    if ((b = t("[data-collect]"))) { b.disabled = true; b.textContent = "모으는 중…"; const r = await run(() => api("POST", "/api/blog/collect")).catch(() => null); if (r) toast(r.msg); await reload(true); return; }
    if ((b = t("[data-skip]"))) { await act(() => api("POST", `/api/blog/issue/${b.dataset.skip}/skip`), "뺐어요"); B.picks.delete(Number(b.dataset.skip)); return; }
    if ((b = t("[data-articles]"))) {
      const ids = [...B.picks];
      if (!ids.length) return toast("글로 만들 이슈를 골라 주세요", true);
      await act(() => api("POST", "/api/blog/articles", { ids }), `글 요청 ${ids.length}건을 만들었어요`, true); window.scrollTo(0, 0); return;
    }
    if ((b = t("[data-tab]")) && b.closest(".bl-seg")) { B.tab = b.dataset.tab; B.tabSet = true; return draw(); }
    if ((b = t("[data-pnv]"))) { B.pnv = b.dataset.pnv; return draw(); }
    if ((b = t("[data-jump]"))) { e.preventDefault(); const el = document.getElementById(b.dataset.jump) || [...document.querySelectorAll(".bl-card h2")].find((h) => h.textContent.trim().startsWith(b.dataset.jump)); if (el && el.tagName === "DETAILS") { el.open = true; if (el.dataset.det) B.det[el.dataset.det] = true; } if (el) (el.closest(".bl-card") || el).scrollIntoView({ behavior: "smooth", block: "start" }); return; }
    if ((b = t("[data-ownok]"))) {
      const keep = ownKeep();
      if (!confirm(keep.length ? `체크한 사진 ${keep.length}장을 글에 넣어요. 사람 얼굴이 보이는 사진은 없나요?` : "내 사진 없이 올릴까요? 무료 사진이 대신 들어가요.")) return;
      B.nimg = {};
      return void await act(() => api("POST", `/api/blog/post/${B.post.id}/own_photos`, { keep }), "사진을 확정했어요").catch(() => {});
    }
    if ((b = t("[data-stab]"))) { B.stab = b.dataset.stab; if (B.stab === "goal") { await draw(); B.goal = await GET("/api/blog/goal"); } return draw(); }
    if ((b = t("[data-gsave]"))) {
      const sel = $("#blGoalM").value, rev = {};
      for (const el of document.querySelectorAll("[data-grev]")) rev[el.dataset.grev] = el.value.replace(/[^0-9]/g, "");
      const r = await run(() => api("PUT", "/api/blog/goal/rev", { month: sel, rev }), "실적을 저장했어요").catch(() => null);
      if (r) B.goal = r;
      return draw();
    }
    if ((b = t("[data-stp]"))) { B.stp = Number(b.dataset.stp); return draw(); }
    if ((b = t("[data-stsort]"))) { B.stsort = b.dataset.stsort; return draw(); }
    if ((b = t("[data-labf]"))) { (B.labOpen || (B.labOpen = {}))[b.dataset.labf] = !b.parentElement.open; return; }
    if ((b = t("[data-labrev]"))) {
      b.disabled = true; b.textContent = "점검 중…";
      const r = await run(() => api("POST", "/api/blog/lab/review"), "점검했어요").catch(() => null);
      if (r) B.lab = r;
      return draw();
    }
    if ((b = t("[data-labq]")) || (b = t("[data-labrf]"))) {
      const body = b.dataset.labq != null ? { kind: "q", q: b.dataset.labq } : { kind: "refresh", pid: Number(b.dataset.labrf) };
      b.disabled = true;
      const r = await run(() => api("POST", "/api/blog/lab/topic", body), null).catch(() => null);
      if (r) toast(r.msg);
      B.lab = await GET("/api/blog/lab?fresh=1");
      return draw();
    }
    if ((b = t("[data-labcat]"))) {
      const r = await run(() => api("POST", "/api/blog/lab/cat", { name: b.dataset.labcat, on: b.dataset.on === "1" }), b.dataset.on === "1" ? "다시 켰어요" : "껐어요").catch(() => null);
      if (r) B.lab = r;
      return draw();
    }
    if ((b = t("[data-labhint]"))) {
      const r = await run(() => api("POST", "/api/blog/lab/hint", { key: b.dataset.labhint, on: b.dataset.on === "1" }), b.dataset.on === "1" ? "다시 켰어요" : "껐어요").catch(() => null);
      if (r) B.lab = r;
      return draw();
    }
    if ((b = t("[data-covrev]"))) {
      const r = await run(() => api("POST", "/api/blog/cover/review"), "점검했어요").catch(() => null);
      if (r && B.st) { B.st.cover = r; draw(); }
      return;
    }
    if ((b = t("[data-stpull]"))) {
      b.disabled = true; b.textContent = "읽는 중…";
      const r = await run(() => api("POST", "/api/blog/stats/pull"), null).catch(() => null);
      if (r) toast(r.msg);
      const was = ((B.st || {}).last || {}).tried;
      for (let i = 0; i < 20; i++) {          // 뒤에서 읽으니 끝날 때까지 잠깐씩 다시 본다(최대 1분)
        await new Promise((ok) => setTimeout(ok, 3000));
        if (B.sub !== "stats") return;
        const st = await GET("/api/blog/stats");
        if ((st.last || {}).tried !== was && ((st.last || {}).at || (st.last || {}).error)) { B.st = st; break; }
      }
      return void await reload();
    }
    if ((b = t("[data-vibedrop]"))) { (B.vibeShots || []).splice(Number(b.dataset.vibedrop), 1); const box = $("#blVbS"); if (box) box.innerHTML = vibeShots(); return; }
    if ((b = t("[data-vibedel]"))) { if (confirm("이 일지를 지울까요?")) await act(() => api("DELETE", `/api/blog/vibe/${b.dataset.vibedel}`), "지웠어요", true).catch(() => {}); return; }
    if ((b = t("[data-vibeadd]"))) {
      document.querySelectorAll("[data-vibenote]").forEach((x) => { (B.vibeShots || [])[Number(x.dataset.vibenote)].note = x.value; });
      b.disabled = true;
      const r = await act(() => api("POST", "/api/blog/vibe", { project: $("#blVbP").value, title: $("#blVbT").value, body: $("#blVbB").value,
        shots: B.vibeShots || [], ok: $("#blVbOk").checked }), null, true).catch(() => null);
      b.disabled = false;
      if (r) { B.vibeShots = []; toast(r.msg); }
      return;
    }
    if ((b = t("[data-memoadd]"))) {
      const r = await act(() => api("POST", "/api/blog/memo", { title: $("#blMemoT").value, body: $("#blMemoB").value }), null, true).catch(() => null);
      if (r) toast(r.msg);
      return;
    }
    if ((b = t("[data-chtab]"))) { B.chTab = b.dataset.chtab; return draw(); }
    if ((b = t("[data-focus]"))) { const cur = new Set(B.v.cfg.focus || []); cur.has(b.dataset.focus) ? cur.delete(b.dataset.focus) : cur.add(b.dataset.focus); await act(() => api("PUT", "/api/blog/config", { focus: [...cur] }), null, true); return; }
    if ((b = t("[data-lgwho]"))) { B.lf = { ...(B.lf || {}), who: b.dataset.lgwho }; B.lg = await logGet(); return draw(); }
    if ((b = t("[data-lgkind]"))) { B.lf = { ...(B.lf || {}), kind: b.dataset.lgkind }; B.lg = await logGet(); return draw(); }
    if ((b = t("[data-lgmore]"))) { const m = await logGet(b.dataset.lgmore); B.lg = { ...m, rows: [...B.lg.rows, ...m.rows] }; return draw(); }
    if ((b = t("[data-sheet]"))) { B.sheet = b.dataset.sheet; return showSheet(true); }
    if ((b = t("[data-nvmenu]")) && !b.disabled) {
      const id = ($("#blNvId").value || "").trim();
      if (!id) return toast("네이버 블로그 아이디를 적어 주세요", true);
      if (!confirm("네이버 블로그의 카테고리·주제분류·상단 메뉴를 앱 기준에 맞출까요? 없는 카테고리는 만들고, 지우는 일은 하지 않아요.")) return;
      b.disabled = true; b.textContent = "맞추는 중… (1~3분)";
      const r = await act(() => api("POST", "/api/blog/ego/naver_menu", { blog: id }), null, true).catch(() => null);
      if (r) toast(r.state === "login" ? "네이버 로그인이 필요해요. 노트북 Ego Lite에서 로그인한 뒤 다시 눌러 주세요" : `카테고리 ${(r.nos || []).length}개의 번호를 읽었어요`, r.state === "login");
      return;
    }
    if ((b = t("[data-usepv]"))) {
      B.usagePv = await run(() => api("POST", "/api/blog/usage/preview", { words: $("#blUseW").value, months: $("#blUseM").value })).catch(() => null);
      const keep = { n: $("#blUseN").value, k: $("#blUseK").value, w: $("#blUseW").value, m: $("#blUseM").value, g: $("#blUseG").value, b: $("#blUseB").value, a: $("#blUseA").checked };
      await draw();
      [["#blUseN", keep.n], ["#blUseK", keep.k], ["#blUseW", keep.w], ["#blUseM", keep.m], ["#blUseG", keep.g], ["#blUseB", keep.b]].forEach(([q, val]) => { const el = $(q); if (el) el.value = val; });
      if ($("#blUseA")) $("#blUseA").checked = keep.a;
      return;
    }
    if ((b = t("[data-useadd]"))) {
      const r = await act(() => api("POST", "/api/blog/usage", { name: $("#blUseN").value, kind: $("#blUseK").value, words: $("#blUseW").value, months: $("#blUseM").value,
        good: $("#blUseG").value, bad: $("#blUseB").value, amounts: $("#blUseA").checked }), null, true).catch(() => null);
      if (r) { B.usagePv = null; toast(r.msg); }
      return;
    }
    if ((b = t("[data-usedel]"))) { if (confirm("이 사용기 글감을 지울까요?")) await act(() => api("DELETE", `/api/blog/usage/${b.dataset.usedel}`), "지웠어요", true).catch(() => {}); return; }
    if ((b = t("[data-cmpadd]"))) {
      const r = await act(() => api("POST", "/api/blog/cmp", { area: $("#blCmpA").value, what: $("#blCmpW").value, shops: $("#blCmpS").value, note: $("#blCmpN").value }), null, true).catch(() => null);
      if (r) toast(r.msg);
      return;
    }
    if ((b = t("[data-cmpdel]"))) { if (confirm("이 비교 글감을 지울까요?")) await act(() => api("DELETE", `/api/blog/cmp/${b.dataset.cmpdel}`), "지웠어요", true).catch(() => {}); return; }
    if ((b = t("[data-memodel]"))) { if (confirm("이 메모를 지울까요?")) await act(() => api("DELETE", `/api/blog/memo/${b.dataset.memodel}`), "지웠어요", true).catch(() => {}); return; }
    if ((b = t("[data-own-sync]")) && !b.disabled) { b.disabled = true; return void await act(() => api("POST", "/api/blog/own/sync"), "내 자료에서 글감을 찾아 올렸어요", true).catch(() => {}); }
    if ((b = t("[data-approve]"))) {
      if (ownNeed(B.post)) { toast("먼저 '내 사진 확인'에서 글에 넣을 사진을 확정해 주세요"); const c = $(".bl-ownp"); if (c) c.scrollIntoView({ behavior: "smooth", block: "center" }); return; }
      const title = ($("input[name=blTitle]:checked") || {}).value;
      b.disabled = true;
      const rest = (B.post.pending_ids || []).filter((x) => x !== B.post.id);
      const r = await run(() => api("POST", `/api/blog/post/${B.post.id}/approve`, { title })).catch(() => null);
      if (r) toast(r.msg + (rest.length ? ` · 다음 대기 글로 넘어가요(${rest.length}건 남음)` : ""));
      if (r && rest.length) { location.hash = `#blog/post?id=${rest[0]}`; return; }
      return reload();
    }
    if ((b = t("[data-rewrite]"))) {
      openSheet("다시 쓰기 요청", `<label class="field">고칠 점(비우면 검수에서 걸린 점만)<textarea id="blRw" rows="4" placeholder="예: 도입부를 더 짧게, 표에 신청 기간 추가"></textarea></label>
        <button type="button" class="btn dark wide" id="blRwGo">요청 만들기</button>`, () => {
        $("#blRwGo").onclick = async () => { await act(() => api("POST", `/api/blog/post/${B.post.id}/rewrite`, { instruction: $("#blRw").value }), "다시 쓰기 요청을 만들었어요"); closeSheet(); window.scrollTo(0, 0); };
      });
      return;
    }
    if ((b = t("[data-reject]"))) {
      if (!confirm("이 글을 반려할까요?")) return;
      const rest = (B.post.pending_ids || []).filter((x) => x !== B.post.id);
      await act(() => api("POST", `/api/blog/post/${B.post.id}/reject`, {}), "반려했어요");
      if (rest.length) location.hash = `#blog/post?id=${rest[0]}`;
      return;
    }
    if ((b = t("[data-republish]"))) { const r = await act(() => api("POST", `/api/blog/post/${B.post.id}/republish`)); toast(r.msg); return; }
    if ((b = t("[data-naver]"))) { await act(() => api("POST", `/api/blog/post/${B.post.id}/naver`), "네이버판 요청을 만들었어요"); window.scrollTo(0, 0); return; }
    if ((b = t("[data-ncopy]"))) {
      const n = B.post.naver_full, k = b.dataset.ncopy;
      if (k === "title") return copyText(n.title, "제목을 복사했어요");
      if (k === "tags") return copyText((n.tags || []).join(" "), "태그를 복사했어요");
      return copyRich(B.post.naver_html, B.post.naver_text, "본문을 서식째 복사했어요. 스마트에디터에 붙여 넣어 주세요");
    }
    if ((b = t("[data-npub]"))) {
      if (ownNeed(B.post)) { toast("먼저 '내 사진 확인'에서 글에 넣을 사진을 확정해 주세요"); return; }
      const w = (B.post.naver_full.warn || []).join(", ");
      if (!confirm(w ? `근거 자료에서 찾지 못한 숫자가 있어요: ${w}\n이 숫자가 맞는지 확인했다면 발행할까요? 발행하면 바로 공개돼요.` : "이 글을 네이버 블로그에 발행할까요? 발행하면 바로 공개돼요.")) return;
      b.disabled = true; const r = await act(() => api("POST", `/api/blog/post/${B.post.id}/naver_publish`, { ack: !!w })); toast(r.msg); return; }
    if ((b = t("[data-ndry]"))) { b.disabled = true; const r = await act(() => api("POST", `/api/blog/post/${B.post.id}/naver_dry`)); toast(r.msg); return; }
    if ((b = t("[data-fishset]"))) {
      const cur = (B.v && B.v.fish && B.v.fish.now) || "";
      const x = prompt("fish.audio 화면에 보이는 남은 크레딧을 숫자로 넣어 주세요", cur ? String(cur) : "");
      if (x == null || !String(x).trim()) return;
      await act(() => api("POST", "/api/blog/fish_credit", { credits: String(x).replace(/[^0-9]/g, "") }), "남은 크레딧을 적었어요").catch(() => {});
      return;
    }
    if ((b = t("[data-qnow]")) && !b.disabled) {
      const id = Number(b.dataset.qnow), p = ((B.v && B.v.posts && [...B.v.posts.queue, ...B.v.posts.done]) || []).find((x) => x.id === id) || {};
      const nv = p.naver || {}, P_ = p.nvplan || {};
      const ask = P_.kind === "fish" ? `「${p.title || "이 글"}」\n${P_.why}\n그림이 들어오는 대로 맨 앞 차례로 바로 네이버에 발행할까요? 발행하면 바로 공개돼요.`
        : nv.warn ? `${P_.why || "근거 자료에서 찾지 못한 숫자가 있어요"}\n이 숫자가 맞는지 확인했다면 지금 발행할까요? 발행하면 바로 공개돼요.` : `「${p.title || "이 글"}」\n지금 네이버에 발행할까요? 발행하면 바로 공개돼요.`;
      if (!confirm(ask)) return;
      b.disabled = true; b.textContent = "올리는 중…";
      const r = await act(() => api("POST", `/api/blog/post/${id}/naver_now`, { ack: !!nv.warn })).catch(() => null);
      if (r) toast(r.msg);
      if (!r) { b.disabled = false; b.textContent = "즉시 발행"; }
      return;
    }
    if ((b = t("[data-qhold]"))) {
      if (!confirm(b.textContent.trim() === "요청 취소" ? "즉시 발행 요청을 취소할까요? 이 글은 자동으로 올라가지 않고, 여기서 '즉시 발행'을 다시 누를 때까지 기다려요." : "이 글을 보류할까요? 자동으로 네이버에 올라가지 않고, 여기서 '즉시 발행'을 누를 때까지 기다려요.")) return;
      await act(() => api("POST", `/api/blog/post/${b.dataset.qhold}/naver_cancel`), "보류했어요. '즉시 발행'으로 언제든 올릴 수 있어요").catch(() => {});
      return;
    }
    if ((b = t("[data-qdrop]"))) {
      if (!confirm("이 글을 버릴까요? 네이버에 올리지 않고 발행 예정에서 빠져요.")) return;
      const r = await act(() => api("POST", `/api/blog/post/${b.dataset.qdrop}/naver_drop`)).catch(() => null);
      if (r) toast(r.msg);
      return;
    }
    if ((b = t("[data-ncancel]"))) { await act(() => api("POST", `/api/blog/post/${B.post.id}/naver_cancel`), "대기를 취소했어요"); return; }
    if ((b = t("[data-negov]"))) { b.disabled = true; const r = await act(() => api("POST", `/api/blog/post/${B.post.id}/naver_ego`)); toast(r.msg); return; }
    if ((b = t("[data-nshot]"))) {
      const res = await fetch(apiBase() + `/api/blog/post/${B.post.id}/naver_shot?t=${Date.now()}`, { headers: authHeaders() });
      if (!res.ok) return toast("화면 사진이 없어요", true);
      const u = URL.createObjectURL(await res.blob());
      openSheet("Ego Lite가 채운 화면", `<img class="bl-shot" src="${u}" alt="네이버 글쓰기 화면">`);
      return;
    }
    if ((b = t("[data-voice]"))) { await act(() => api("PUT", "/api/blog/voice", { text: ($("#blVoice") || {}).value || "" }), "글투를 저장했어요. 다음 요청문부터 들어가요"); await reload(); return; }
    if ((b = t("[data-pix]"))) { await act(() => api("PUT", "/api/blog/pixabay", { key: ($("#blPix") || {}).value || "" }), "넣었어요. 다음 임시저장부터 사진도 들어가요"); await reload(); return; }
    if ((b = t("[data-egotest]"))) { b.disabled = true; b.textContent = "확인하는 중…"; const r = await act(() => api("POST", "/api/blog/ego/test")); toast(r.ok ? "Ego Lite와 연결돼 있어요" : r.msg, !r.ok); reload().catch(() => {}); return; }
    if ((b = t("[data-ndone]"))) { await act(() => api("POST", `/api/blog/post/${B.post.id}/naver_done`, { url: ($("#blNurl") || {}).value || "" }), "네이버에 올림으로 표시했어요"); return; }
    if ((b = t("[data-ccopy]"))) {
      const c = B.post.channels, k = b.dataset.ccopy;
      return copyText(k === "pin" ? `${c.pin.title}\n\n${c.pin.desc}\n${c.pin.link}` : c[k], "복사했어요");
    }
    if ((b = t("[data-thpost]"))) { b.disabled = true; await act(() => api("POST", `/api/blog/post/${B.post.id}/threads`, {}), "쓰레드에 올렸어요").catch(() => {}); return; }
    if ((b = t("[data-mark]"))) { await act(() => api("POST", `/api/blog/post/${B.post.id}/mark`, { ch: b.dataset.mark, done: b.getAttribute("aria-pressed") !== "true" })); return; }
    if ((b = t("[data-client]"))) {
      openSheet("OAuth 클라이언트 JSON", `<label class="field">내려받은 client_secret_….json 파일 내용을 통째로 붙여 넣어요<textarea id="blCj" rows="7" placeholder='{"installed":{"client_id":"…","client_secret":"…"}}'></textarea></label>
        <p class="tiny">노트북 서버 DB에만 저장되고 화면·백업 파일로는 나가지 않아요.</p><button type="button" class="btn dark wide" id="blCjGo">넣기</button>`, () => {
        $("#blCjGo").onclick = async () => { await act(() => api("PUT", "/api/blog/client", { json: $("#blCj").value }), "넣었어요. 이제 구글 로그인을 해 주세요"); closeSheet(); };
      });
      return;
    }
    if ((b = t("[data-oauth]"))) {
      const r = await run(() => api("POST", "/api/blog/oauth"));
      if (r.ego) toast("노트북 Ego Lite에 구글 동의 화면을 띄웠어요. 계정을 고르고 허용을 눌러 주세요");
      else if (/^(localhost|127\.0\.0\.1)$/.test(location.hostname)) window.open(r.url, "_blank", "noopener");
      else await copyText(r.url, "로그인 링크를 복사했어요. 15분 안에 노트북 브라우저에서 열어 주세요");
      return;
    }
    if ((b = t("[data-pickblog]"))) { await act(() => api("PUT", "/api/blog/blog", { id: $("#blBlog").value }), "발행할 블로그를 정했어요"); return; }
    if ((b = t("[data-target]")) && !b.disabled) { await act(() => api("PUT", "/api/blog/config", { target: b.dataset.target }), b.dataset.target === "blogger" ? "이제 블로그스팟으로 발행해요" : "테스트 저장으로 바꿨어요"); return; }
    if ((b = t("[data-disc]"))) { if (confirm("연결을 끊을까요? 넣어 둔 토큰이 지워져요.")) await act(() => api("DELETE", `/api/blog/conn/${b.dataset.disc}`), "연결을 끊었어요"); return; }
    if ((b = t("[data-thset]"))) { await act(() => api("PUT", "/api/blog/threads", { user_id: $("#blThU").value, token: $("#blThT").value }), "쓰레드를 연결했어요"); return; }
  }
  async function onChange(e) {
    const x = e.target;
    if (x.id === "blFind") { B.pq = x.value; return draw(); }
    if (x.dataset.sct && B.scd) {
      const [k, i] = x.dataset.sct.split(":"), rows = B.scd.kinds[k];
      if (!x.value) { x.value = rows[Number(i)].t; return; }
      if (rows.some((s, j) => j !== Number(i) && s.t === x.value)) { toast("같은 시각이 이미 있어요", true); x.value = rows[Number(i)].t; return; }
      rows[Number(i)].t = x.value;
      rows.sort((a, c) => a.t.localeCompare(c.t));
      return draw();
    }
    if (x.hasAttribute("data-scon") && B.scd) {
      B.scd.on = x.checked;
      try { const was = scTotal(B.scd); const r = await run(() => api("PUT", "/api/blog/sched", { on: B.scd.on, kinds: B.scd.kinds }), null); B.sc = r; B.scd = scDraft(r); toast(r.on ? (!was && r.total ? r.msg : "발행 시간표를 켰어요") : "발행 시간표를 껐어요"); }
      catch (err) { B.scd.on = !x.checked; throw err; }
      finally { draw(); }
      return;
    }
    if (x.dataset.scw) {
      const n = Number(x.value);
      if (x.dataset.scw === "solo") await run(() => api("PUT", "/api/blog/config", { auto_posts: n }), "하루 글 수를 바꿨어요");
      else await run(() => api("POST", "/api/team/cfg", { cfg: { daily: n } }), "조사팀 하루 글 수를 바꿨어요");
      return reload();
    }
    if (x.id === "blLgQ") { B.lf = { ...(B.lf || {}), q: x.value.trim() }; B.lg = await logGet(); return draw(); }
    if (x.dataset.pick) { const id = Number(x.dataset.pick); x.checked ? B.picks.add(id) : B.picks.delete(id); const btn = $("[data-articles]"); if (btn) btn.textContent = `고른 ${B.picks.size}개 지금 글 요청 만들기`; return; }
    if (x.dataset.check) { B.v.checks = await run(() => api("PUT", "/api/blog/check", { key: x.dataset.check, done: x.checked })); return draw(); }
    if (x.dataset.cfg) { await act(() => api("PUT", "/api/blog/config", { [x.dataset.cfg]: x.checked }), x.checked ? "켰어요" : "껐어요").catch(() => {}); return; }
    if (x.dataset.gcheck) { const r = await run(() => api("PUT", "/api/blog/goal/check", { key: x.dataset.gcheck, done: x.checked })).catch(() => null); if (r) B.goal = r; return draw(); }
    if (x.hasAttribute("data-gm")) { B.gm = x.value; return draw(); }
    if (x.id === "blShopMine") { B.shopMine = x.checked; return; }
    if (x.hasAttribute("data-vibefile")) {
      document.querySelectorAll("[data-vibenote]").forEach((y) => { (B.vibeShots || [])[Number(y.dataset.vibenote)].note = y.value; });
      const L = B.vibeShots || (B.vibeShots = []);
      for (const f of [...(x.files || [])].slice(0, Math.max(0, 6 - L.length))) {
        try { L.push({ data: await shrink(f), note: "" }); } catch (err) { toast("그림을 읽지 못했어요", true); }
      }
      x.value = "";
      const box = $("#blVbS");
      if (box) box.innerHTML = vibeShots();
      return;
    }
    if (x.dataset.shopadd && B.post) {
      const files = [...(x.files || [])];
      if (!files.length) return;
      if (!B.shopMine) { toast("'내가 직접 찍은 사진이에요'를 먼저 체크해 주세요", true); x.value = ""; return; }
      let n = 0;
      for (const f of files) {
        try {
          const data = await shrink(f);
          await api("POST", `/api/blog/post/${B.post.id}/shop_photo`, { shop: x.dataset.shopadd, data, mine: true });
          n++;
        } catch (err) { toast(String((err && err.message) || "사진을 넣지 못했어요"), true); break; }
      }
      if (n) toast(`${x.dataset.shopadd}에 사진 ${n}장을 넣었어요`);
      return void await reload();
    }
    if (x.hasAttribute("data-on")) { await act(() => api("PUT", "/api/blog/on", { on: x.checked }), x.checked ? "매일 자동으로 모아요" : "자동 수집을 껐어요"); }
  }
  async function onSubmit(e) {
    if (!["blCfg", "blAuto", "blOwn", "blScSet"].includes(e.target.id)) return;
    e.preventDefault();
    const f = e.target, n = (k) => Number(f.elements[k].value);
    if (f.id === "blScSet") {                     // 발행 시간표 › 세부 설정: 상한·간격은 블로그 설정으로, 기다리는 시간·직접 누른 글은 시간표 설정으로 한 번에
      const r = await run(() => api("PUT", "/api/blog/sched", { grace: n("grace"), hand_now: f.elements.hand_now.checked,
        cfg: { naver_cap: n("naver_cap"), naver_gap_min: n("naver_gap_min"), blog_after_min: n("blog_after_min"), publish_cap: n("publish_cap"), gap_min: n("gap_min") } }), null);
      const keep = scDirty() ? B.scd : null;
      B.sc = r; B.scd = keep || scDraft(r); toast("세부 설정을 저장했어요");
      return void draw();
    }
    if (f.id === "blOwn") {
      return void await act(() => api("PUT", "/api/blog/config", { own_day: n("own_day"), own_score: n("own_score") }), "저장했어요", true).catch(() => {});
    }
    if (f.id === "blAuto") {
      return void await act(() => api("PUT", "/api/blog/config", { auto_posts: n("auto_posts"), auto_morning: n("auto_morning"), auto_art: n("auto_art"), auto_art_morning: n("auto_art_morning") }), "자동 글쓰기 설정을 저장했어요. 다음 실행부터 적용돼요", true).catch(() => {});
    }
    await act(() => api("PUT", "/api/blog/config", { daily_time: f.elements.daily_time.value, pick: n("pick"), min_score: n("min_score"), publish_cap: n("publish_cap"),
      gap_min: n("gap_min"), follow_text: f.elements.follow_text.value, follow_url: f.elements.follow_url.value, blog_after_min: n("blog_after_min"), naver_cap: n("naver_cap"), naver_gap_min: n("naver_gap_min"), expire_h: n("expire_h"), grade_min: n("grade_min"), verify_urls: f.elements.verify_urls.checked, chat_url: f.elements.chat_url.value.trim(), links: parseLinks(f.elements.links.value) }), "기준을 저장했어요", true).catch(() => {});
  }

  pages.blog = {
    async mount(h) {
      B.sub = ["today", "posts", "chan", "guide", "stats", "lab", "sched", "log", "post", "issues"].includes(h.sub) ? h.sub : "today";
      const back = B.sub === "post" ? "#blog/posts" : B.sub === "issues" ? "#blog/posts" : B.sub === "sched" ? "#blog/today" : null;
      setTop(B.sub === "post" ? "글 보기" : B.sub === "issues" ? "모은 이슈" : B.sub === "sched" ? "발행 시간표" : "블로그", back ? { back } : {});
      if (B.sub === "sched") B.scd = null;
      view.innerHTML = `<div class="bl-app" id="blApp"><p class="bl-sub">불러오는 중…</p></div>`;
      const host = $("#blApp");
      const safe = (fn) => (e) => { fn(e).catch((err) => { if (!err.shown) toast(err.message, true); }); };
      host.addEventListener("click", safe(onClick));
      host.addEventListener("change", safe(onChange));
      host.addEventListener("submit", safe(onSubmit));
      host.addEventListener("toggle", (e) => { const d = e.target; if (d.dataset && d.dataset.det) B.det[d.dataset.det] = d.open; }, true);
      if (!B.sheetOn) {                           // 채널 항목 창(공용 시트) 안에서 누른 것도 같은 처리로 보낸다
        B.sheetOn = true;
        const body = $("#sheetBody"), mine = (fn) => (e) => { if (B.sheet) safe(fn)(e); };
        body.addEventListener("click", mine(onClick));
        body.addEventListener("change", mine(onChange));
        body.addEventListener("submit", mine(onSubmit));
        sheet.addEventListener("close", () => { B.sheet = null; });
        window.addEventListener("hashchange", () => { if (B.sheet) closeSheet(); });
      }
      mascotBuild().catch(() => {});          // 새로 받은 갈래별 캐릭터 영상이 있으면 움짤로 만든다(뒤에서, 한 번)
      B.sheet = null;
      B.post = null;
      if (B.sub === "post") B.post = await GET(`/api/blog/post/${Number(h.params.get("id"))}`);
      await reload(B.sub === "today");
    },
  };
})();
