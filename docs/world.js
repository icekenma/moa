"use strict";
/* 우석World 첫 화면: 내가 만든 앱들이 모이는 곳. 앱은 app.js의 addApp()으로 등록한 순서대로 타일이 된다. */
(function () {
  const GLOBE = `<svg viewBox="0 0 200 200" fill="none" stroke="currentColor" stroke-width="1.2" aria-hidden="true">
    <circle cx="100" cy="100" r="92"/><ellipse cx="100" cy="100" rx="92" ry="34"/><ellipse cx="100" cy="100" rx="92" ry="66"/>
    <ellipse cx="100" cy="100" rx="34" ry="92"/><ellipse cx="100" cy="100" rx="66" ry="92"/><path d="M8 100h184M100 8v184"/></svg>`;
  const GEAR = `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>`;
  const DOW = ["일", "월", "화", "수", "목", "금", "토"];

  // 가계부 타일: 이번 달 지출과 자동매매 상태, 오른쪽 그림은 막대 + 오르는 선
  const ledger = APPS.find((a) => a.id === "ledger");
  ledger.live = (d) => (d ? [`${d.month}월 지출 ${won(d.expense)}원`, d.auto ? `자동매매 ${d.auto}개 가동 중` : ""] : []);
  ledger.art = () => `<svg viewBox="0 0 120 120" fill="none" aria-hidden="true">
    <rect x="14" y="70" width="16" height="36" rx="4" fill="currentColor" opacity=".28"/><rect x="38" y="54" width="16" height="52" rx="4" fill="currentColor" opacity=".42"/>
    <rect x="62" y="62" width="16" height="44" rx="4" fill="currentColor" opacity=".58"/><rect x="86" y="34" width="16" height="72" rx="4" fill="currentColor"/>
    <path d="M14 46l26-14 22 10 34-26" stroke="#fff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/><circle cx="96" cy="16" r="5" fill="#fff"/></svg>`;

  const apps = appsInOrder;            // 앱 차례는 app.js의 APP_ORDER 한 곳(위쪽 바로가기 줄과 같다)
  // v7.19: 블로그(팀)을 블로그에 합쳐 타일이 홀수가 되면 블로그(메인)를 한 줄 전체로
  const tiles = (live) => { const L = apps(); return L.map((a) => tile(a, (live || {})[a.id], L.length % 2 === 1 && a.id === "blog")).join(""); };

  const tile = (a, d, main) => {
    const t = a.tile || {}, lines = (a.live ? a.live(d) : []).filter(Boolean);
    return `<a class="wd-app${main ? " wd-main" : ""}" href="${a.home}" data-app="${a.id}" style="--tb:${t.bg || "#10243A"};--ti:${t.ink || "#fff"};--ts:${t.sub || "#C5CEDB"};--ta:${t.accent || "#FFD84D"}">
      ${a.badge && a.badge(d) > 0 ? `<b class="wd-bdg" aria-label="확인할 것 ${a.badge(d)}건">${a.badge(d) > 99 ? "99+" : a.badge(d)}</b>` : ""}
      <span class="wd-art">${a.art ? a.art(d) : ""}</span>
      <span class="wd-name">${esc(a.name)}</span>
      <span class="wd-desc">${esc(a.desc || "")}</span>
      <span class="wd-live">${lines.length ? lines.map((x, i) => `<span class="${i ? "dim" : ""}">${esc(x)}</span>`).join("") : `<span class="dim">열기</span>`}</span>
    </a>`;
  };

  pages.world = {
    every: 60000,
    async mount() {
      setTop("우석World", {});
      const now = new Date(), live = memo.get("world") || {};
      const many = apps().length > 4;           // 앱이 많으면 첫 화면 높이에 타일을 모두 맞춘다(v6.50: 아래 타일이 잘려 보였다)
      view.innerHTML = `<div class="wd${many ? " wd-fit" : ""}"><div class="wd-first">
        <header class="wd-head">
          <div class="wd-globe">${GLOBE}</div>
          <a class="wd-set" href="#settings" aria-label="설정">${GEAR}</a>
          <p class="wd-date">${now.getMonth() + 1}월 ${now.getDate()}일 ${DOW[now.getDay()]}요일</p>
          <h1 class="wd-mark">우석World</h1>
          <img class="wd-otter" src="mascot/other.webp" alt="" width="92" height="100" decoding="async">
        </header>
        <nav class="wd-apps" id="wdApps" aria-label="앱" ${many ? "data-many" : ""}>${tiles(live)}</nav></div>
        <section class="wd-todo" id="wdTodo" hidden></section>
        <p class="wd-foot" id="wdFoot">앱 ${apps().length}개${live.version ? ` · v${esc(live.version)}` : ""}</p>
      </div>`;
      this.refresh().catch(() => {});
    },
    async refresh() {
      let d;
      try { d = await GET("/api/world"); }
      catch (e) { if (e instanceof Locked || e instanceof NeedConnect) throw e; return; }   // 예전 서버: 타일만 보여 준다
      const host = $("#wdApps");
      if (!host) return;
      memo.set("world", Object.assign({ version: d.version }, d.apps));
      host.innerHTML = tiles(d.apps);
      if (d.version && $("#wdFoot")) $("#wdFoot").textContent = `앱 ${apps().length}개 · v${d.version}`;
      this.todo().catch(() => {});
    },
    // 첫 화면 아래: 블로그 현황(메인 기능). '챙길 일'은 아래 작은 단추로 바꿔 볼 수 있다.
    async todo() {
      const box = $("#wdTodo");
      if (!box) return;
      if (store.get("wdLow") === "agenda") return this.agenda();
      let v;
      try { v = await GET("/api/blog"); } catch (e) { return this.agenda(); }      // 블로그가 없는 예전 서버
      const c = v.cfg, P = v.posts || {}, asks = v.asks || [], pend = P.pending || [], queue = P.queue || [], done = P.done || [];
      const hm = (t) => (t ? t.slice(11, 16) : ""), md = (t) => (t ? `${Number(t.slice(5, 7))}월 ${Number(t.slice(8, 10))}일` : "");
      const nvWait = done.filter((p) => p.naver && !p.naver.posted && p.naver.want).length;
      const rows = [];
      if (asks.length) rows.push(["now", "지금", `대화창에 붙여 넣을 요청 ${asks.length}건`, asks.map((a) => a.kind_name).join(" · "), "#blog/today"]);
      if (pend.length) rows.push(["now", "지금", `승인 기다리는 글 ${pend.length}편`, pend[0].title, pend.length === 1 ? `#blog/post?id=${pend[0].id}` : "#blog/posts"]);
      if (!asks.length && !pend.length) rows.push(["", "지금", "할 일 없음", v.last && v.last.at ? `마지막 이슈 모음 ${md(v.last.at)} ${hm(v.last.at)} · 매일 ${c.daily_time}에 모아요` : `매일 ${c.daily_time}에 이슈를 모아요`, "#blog/today"]);
      rows.push(["", "오늘", `원본 ${v.today}/${c.publish_cap}편 · 네이버 ${v.naver ? v.naver.today : 0}/${c.naver_cap}편 발행`,
        [queue.length ? `발행 대기 ${queue.length}편${v.next_slot ? `(${hm(v.next_slot)} 이후)` : ""}` : "", nvWait ? `네이버 대기 ${nvWait}편` : "", c.target === "local" ? "원본은 테스트 저장 중" : ""].filter(Boolean).join(" · "), "#blog/posts"]);
      if (v.conn && v.conn.blogger_exp) rows.push(["", md(v.conn.blogger_exp), "구글 로그인이 풀리는 날", `${hm(v.conn.blogger_exp)}쯤 · 그 전에 채널 탭에서 다시 로그인`, "#blog/chan"]);
      if (v.conn && !v.conn.blogger) rows.push(["now", "연결", "블로그스팟이 연결돼 있지 않아요", "채널 탭에서 구글 로그인", "#blog/chan"]);
      if (v.conn && v.conn.ego && !v.conn.ego.ready) rows.push(["now", "연결", "노트북 Ego Lite가 꺼져 있어요", "켜야 네이버에 올라가요", "#blog/chan"]);
      done.slice(0, 2).forEach((p) => rows.push(["", md(p.published), p.title, p.naver && p.naver.posted ? "네이버에도 올림" : p.naver ? "네이버는 아직" : "원본만", `#blog/post?id=${p.id}`]));
      box.hidden = false;
      box.innerHTML = `<div class="wd-th"><h2>블로그 현황</h2><a class="wd-tb" href="#blog">블로그 열기</a></div>
        <ul class="wd-tl">${rows.map(([cl, when, title, note, href]) => `<li class="${cl}"><time>${esc(when)}</time><span><b>${esc(title)}</b>${note ? `<small>${esc(note)}</small>` : ""}</span>
          <a class="wd-go" href="${esc(href)}" aria-label="${esc(title)} 보기">보기</a></li>`).join("")}</ul>
        <p class="wd-tm"><button type="button" class="wd-sw" id="wdSw">챙길 일(납부·운동) 보기</button></p>`;
      box.onclick = (e) => { if (e.target.closest("#wdSw")) { store.set("wdLow", "agenda"); this.todo(); } };
    },
    // 챙길 일: 앱들이 아는 날짜 있는 일을 모아 보여 주고, 한 줄씩 AI 비서(피클 등)에 맡길 문구로 넘긴다
    async agenda() {
      const box = $("#wdTodo");
      if (!box) return;
      const d = await GET("/api/agenda");
      const hand = async (text) => {
        if (!text) return;
        try { if (navigator.share) { await navigator.share({ text }); return; } } catch (e) { if (e && e.name === "AbortError") return; }
        try { await navigator.clipboard.writeText(text); toast("복사했어요. 피클에 붙여 넣으세요"); } catch (e) { toast("복사하지 못했어요", true); }
      };
      box.hidden = false;
      box.innerHTML = `<div class="wd-th"><h2>챙길 일</h2>
          ${d.share ? `<button type="button" class="wd-tb" id="wdAll">오늘·내일 맡기기</button>` : ""}<button type="button" class="wd-tb ghost" id="wdCal">캘린더 연결</button></div>
        ${d.items.length ? `<ul class="wd-tl">${d.items.map((x, i) => `<li class="${x.dday === 0 ? "now" : ""}"><time>${esc(x.when)}</time><span><b>${esc(x.title)}</b>${x.note ? `<small>${esc(x.note)}</small>` : ""}</span>
            ${x.ask ? `<button type="button" class="wd-go" data-i="${i}" aria-label="${esc(x.title)} 맡기기">맡기기</button>` : ""}</li>`).join("")}</ul>${d.more ? `<p class="wd-tm">그 밖에 ${d.more}건은 캘린더에서 볼 수 있어요</p>` : ""}`
          : `<p class="wd-tm">앞으로 7일 동안 챙길 일이 없어요</p>`}
        <p class="wd-tm"><button type="button" class="wd-sw" id="wdSw">블로그 현황 보기</button></p>`;
      box.onclick = (e) => {
        if (e.target.closest("#wdSw")) { store.set("wdLow", "blog"); return this.todo(); }
        const b = e.target.closest("[data-i]");
        if (b) return hand(d.items[Number(b.dataset.i)].ask);
        if (e.target.closest("#wdAll")) return hand(d.share);
        if (e.target.closest("#wdCal")) this.calSheet(d);
      };
    },
    calSheet(d) {
      const base = (typeof apiBase === "function" ? apiBase() : "") || location.origin;
      const url = () => base.replace(/\/$/, "") + d.path, cal = () => url().replace(/^https?:/, "webcal:");
      const draw = () => `<div class="wd-cs">
          <p class="small">아이폰 캘린더에 구독해 두면 납부일·운동·투자 알림이 캘린더에 들어가요. 휴대폰 캘린더를 읽는 AI 비서(피클 등)가 이 일정도 함께 챙길 수 있어요.</p>
          <a class="btn dark wide" id="wdSub" href="${esc(cal())}">아이폰 캘린더에 구독하기</a>
          <button type="button" class="btn wide" id="wdCopy">주소 복사</button>
          <div class="sec-title">캘린더에 넣을 것</div>
          ${Object.entries(d.kinds).map(([k, v]) => `<label class="check"><input type="checkbox" data-k="${k}" ${d.conf[k] ? "checked" : ""}> ${esc(v)}</label>`).join("")}
          <label class="check"><input type="checkbox" data-k="amount" ${d.conf.amount ? "checked" : ""}> 금액도 함께 넣기</label>
          <p class="tiny">이 주소는 읽기 전용이고 앱 접속 토큰과 다른 값이에요. 주소를 아는 사람은 위 일정을 볼 수 있으니, 새어 나갔다 싶으면 새로 만드세요. 금액과 건강 일정은 기본으로 빼 뒀어요. 노트북과 같은 Tailscale에 연결된 기기에서만 열려요. 그래서 구독할 때 저장 위치를 iCloud가 아니라 '나의 iPhone'으로 골라 주세요(iCloud는 애플 서버가 대신 받아 와서 이 주소에 닿지 못해요).</p>
          <button type="button" class="btn wide" id="wdRenew">주소 새로 만들기(예전 주소 끊기)</button></div>`;
      const mount = (el) => {
        el.querySelectorAll("[data-k]").forEach((c) => { c.onchange = async () => { d = await api("PUT", "/api/agenda", { [c.dataset.k]: c.checked }); this.agenda(); }; });
        $("#wdCopy").onclick = async () => { try { await navigator.clipboard.writeText(url()); toast("주소를 복사했어요"); } catch (e) { toast("복사하지 못했어요", true); } };
        $("#wdRenew").onclick = async () => { d = await api("PUT", "/api/agenda", { renew: true }); $("#wdSub").href = cal(); toast("새 주소를 만들었어요. 캘린더에서 다시 구독해 주세요"); };
      };
      openSheet("캘린더 연결", draw(), mount);
    },
  };
})();
