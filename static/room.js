/* 13판 23절 화면: 줄 선 말 · 새 방 · 사용자 메모장 · 작업용 깃허브·버셀 · 메모 백업 · 차선우 전용 표시
   app.js 가 window.__chaseonu 로 꺼내 준 것만 쓴다. 글은 언제나 textContent 로(남의 글이 화면을 바꾸지 못하게). */
(() => {
  "use strict";
  const A = window.__chaseonu;
  if (!A) return;
  const { S, $, api, toast } = A;
  const NO_MEMO = "열쇠·비밀번호처럼 보이거나 크롬 칸에 넣은 값이라 적지 않았습니다";
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
  const btn = (cls, text, go, aria) => { const b = el("button", cls, text); b.type = "button"; if (aria) b.setAttribute("aria-label", aria); b.addEventListener("click", () => go(b)); return b; };
  const say = (e, d) => { if (!e || e.status !== 401) toast((e && e.data && e.data.message) || d); };
  const n = (v) => Number(v || 0).toLocaleString("ko-KR");

  // ---------------- 일하는 중에도 입력(㉒) ----------------
  const box = el("div", "sayq"); box.id = "sayQueue"; box.hidden = true; box.setAttribute("role", "group"); box.setAttribute("aria-label", "대기 중인 말");
  $("sendForm").prepend(box);
  const more = btn("send sayq-send", "", () => A.send(), "대기 줄에 넣기"); more.id = "btnQueue"; more.hidden = true;
  more.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5M6 11l6-6 6 6"/></svg>';
  $("btnSend").before(more);
  let rows = [], firing = false, shownKey = "";
  function sync() { more.hidden = !(S.streaming && $("input").value.trim()); $("input").placeholder = S.streaming ? "일하는 중에도 말씀하세요" : "차선우 특보에게 말하기"; }
  function draw(list) {
    rows = Array.isArray(list) ? list : [];
    const key = JSON.stringify(rows) + (rows.some((q) => q.status === "now") ? nowSay() : "");
    if (key === shownKey) return;
    shownKey = key;
    box.textContent = "";
    box.hidden = !rows.length;
    rows.forEach((q, i) => {
      const li = el("div", "sayq-row is-" + q.status);
      const t = el("div", "sayq-t");
      t.append(el("span", "sayq-k", q.status === "now" ? nowSay() : q.status === "held" ? "멈춰 있음 · 누르시면 보냅니다" : q.status === "film" ? "앞 영상이 끝나면 만듭니다" : `대기 중 · ${i + 1}번째`), el("span", "sayq-x", q.text));
      const b = el("div", "sayq-b");
      if (q.status !== "now" && q.status !== "film") b.append(btn("mini primary", "지금 보내기", (x) => now(q, x), `「${q.text.slice(0, 30)}」 지금 보내기`));
      b.append(btn("mini", "취소", (x) => drop(q, x), `「${q.text.slice(0, 30)}」 취소`));
      li.append(t, b);
      box.append(li);
    });
    A.fitComposer();
  }
  // 「지금 보내기」 가 실제로 언제 반영되는지: 글을 쓰는 중이면 그 글을 다 쓴 뒤, 아니면 하던 단계가 끝난 뒤
  function nowSay() { return S.streaming && S.writeAt && performance.now() - S.writeAt < 4000 ? "쓰고 있는 글을 다 쓴 뒤 반영합니다" : "지금 하던 단계가 끝나면 반영합니다"; }
  setInterval(() => { if (rows.some((q) => q.status === "now")) draw(rows); }, 1000);
  function used(id) { draw(rows.filter((q) => q.id !== id)); }
  async function add(text) {
    if (!text.trim()) return;
    if (S.atts.length || S.vids.length) return toast("사진·영상은 지금 답이 끝난 뒤 보내 주세요");
    if (S.convId == null) return toast("대화를 여는 중입니다 · 잠시 뒤 다시 보내 주세요");
    // 15판: 글은 바로 비운다 — 줄에 넣는 사이 Enter 를 한 번 더 누르거나 이어 쳐도 같은 글이 두 번 들어가지 않게. 못 넣으면 앞에 도로 붙인다
    const put = (v) => { $("input").value = v; A.autoGrow(); sync(); A.updateSend(); };
    if ($("input").value === text) put("");
    try {
      const r = await api("POST", "/api/queue", { conv_id: S.convId, text, think: !!S.think, force_image: !!S.drawMode });
      if (r.stop_word) return S.streaming ? A.stop() : await api("POST", "/api/chat/stop", { conv_id: r.conv_id });      // 「그만」·「멈춰」 한마디는 줄에 서지 않고 바로 멈춘다
      draw(r.queue);
      if (!S.streaming) next();
    } catch (e) { put(text + ($("input").value ? "\n" + $("input").value : "")); say(e, e.data && e.data.error === "queue_full" ? "대기 중인 말이 20개입니다 · 몇 개 취소한 뒤 보내 주세요" : "대기 줄에 넣지 못했습니다 · 글은 그대로 있습니다"); }
  }
  async function now(q, b) {
    b.disabled = true;
    try {
      const r = await api("POST", `/api/queue/${q.id}/now`, {});
      draw(r.queue);
      if (r.how === "send") fire(q);
    } catch (e) { b.disabled = false; if (e.status === 404) pull(); else say(e, "보내지 못했습니다"); }
  }
  async function drop(q, b) {
    b.disabled = true;
    try { draw((await api("DELETE", `/api/queue/${q.id}`)).queue); } catch (e) { if (e.status === 404) { toast("이미 보낸 말입니다"); pull(); } else { b.disabled = false; say(e, "취소하지 못했습니다"); } }
  }
  async function pull() {
    if (S.convId == null) return draw([]);
    const id = S.convId;
    try { const r = await api("GET", `/api/queue/${id}`); if (id === S.convId) draw(r.queue); } catch (e) { /* 다음 확인 때 */ }
  }
  function fire(q) {
    if (S.streaming || firing) return;
    draw(rows.filter((x) => x.id !== q.id));
    A.send(q);
  }
  // 답이 끝남 → 줄 맨 앞의 말씀을 이어서 보낸다(화면이 닫혀 있으면 앱이 대신)
  async function next() {
    if (S.streaming || firing) return;
    firing = true;
    try { await pull(); } finally { firing = false; }
    const q = rows.find((x) => x.status === "now") || rows.find((x) => x.status === "wait");
    if (!q || S.streaming) return;
    const st = A.B.st;
    if (st && st.state === "running" && st.conv_id === S.convId && st.task_id) return;      // 끝까지 하기 고리가 도는 중 — 그 일이 끝나면 앱이 보낸다
    fire(q);
  }
  $("input").addEventListener("input", sync);

  // ---------------- 새 방(⑦) ----------------
  const menu = btn("menu-item", "", askMove); menu.id = "menuRoom";
  const pct = el("b", "state", ""); menu.append(el("span", "", "새 방으로"), pct);
  $("menuThink").before(menu);
  async function askMove() {
    if (S.convId == null) return toast("열린 대화가 없습니다");
    if (S.streaming) return toast("답을 받는 중입니다 · 끝난 뒤 옮겨 주세요");
    if (S.movedTo) { A.closeMenu(); return A.openConv(S.movedTo); }
    if (!(await A.confirmSheet("새 방으로 옮길까요?", "나누신 대화와 남은 지시를 그대로 가지고 새 방에서 이어 갑니다. 이 방은 지우지 않고 그대로 둡니다.", "옮기기"))) return;
    try { const r = await api("POST", `/api/conversations/${S.convId}/move`, {}); A.closeMenu(); await A.refreshConvs(); await A.openConv(r.id); } catch (e) { say(e, "옮기지 못했습니다"); }
  }
  function moved(to, fresh, line) {
    S.movedTo = to || null;
    const old = document.querySelector("#msgs .room-moved");
    if (!to) { if (old) old.remove(); return; }
    if (old || S.streaming) return;
    const w = el("section", "room-moved"); w.setAttribute("role", "status");
    w.append(el("span", "", fresh ? "대화가 길어져 새 방으로 옮겼습니다 — 이어서 하겠습니다." : "이 방은 새 방으로 이어졌습니다. 보내시는 말씀은 새 방으로 갑니다."), ...(line ? [el("span", "room-line", line)] : []), btn("mini primary", "새 방 열기", () => A.openConv(S.movedTo)));
    $("msgs").append(w);
    A.scrollEnd();
    if (fresh) A.refreshConvs().catch(() => {});
  }
  function opened(c) { S.movedTo = null; draw([]); moved(c.moved_to, false, c.moved_line); pull(); }
  // 옮긴 방에서 말씀하시면 새 방을 열고 거기로 보낸다
  async function hop() { if (!S.movedTo) return; const to = S.movedTo; await A.openConv(to); }

  // ---------------- 위 띠와 함께 오는 것 ----------------
  // 결정 26: 유료 도구가 켜져 있는 동안만 띠 맨 아래에 한 줄. 줄이 생기고 사라져도 보시던 대화와 단추는 제자리에 둔다
  function paid(list) {
    const p = document.getElementById("paidMark"), chat = document.getElementById("chat");
    if (!p) return;
    const on = Array.isArray(list) ? list.filter((x) => x && x.n > 0) : [], n = on.reduce((a, x) => a + x.n, 0);
    const text = !n ? "" : on.length === 1 ? `유료 도구 켜짐 · ${on[0].label} · ${n}건` : on.length === 2 ? `유료 도구 켜짐 · ${on.map((x) => `${x.label} ${x.n}건`).join(" · ")}` : `유료 도구 켜짐 · ${on.length}가지 · ${n}건`;
    const long = p.querySelector(".paid-long");
    if (long.textContent === text && p.hidden === !n) return;
    const top = chat.getBoundingClientRect().top;
    long.textContent = text;
    p.querySelector(".paid-short").textContent = n ? `유료 켜짐 ${n}건` : "";
    p.hidden = !n;
    p.title = text;
    chat.scrollTop += Math.round(chat.getBoundingClientRect().top - top);
  }
  function band(st) {
    paid(st && st.paid);
    const r = st && st.rev;
    if (!r || r.conv_id !== S.convId) return;
    if (!firing) draw(r.queue);
    const tk = st.task_id != null && S.tasks[String(st.task_id)];
    if (tk && ["running", "waiting", "blocked"].includes(st.state) && tk.status !== (st.state === "blocked" ? "blocked" : "active")) { tk.status = st.state === "blocked" ? "blocked" : "active"; stops(); }
    if (r.moved_to && !S.movedTo) moved(r.moved_to, true, r.moved_line);
    const mv = document.querySelector("#msgs .room-moved");
    if (mv && r.moved_line && !mv.querySelector(".room-line")) mv.append(el("span", "room-line", r.moved_line));      // 옮긴 바로 그 순간에는 아직 세는 중일 수 있다
    pct.textContent = r.room ? `${Math.min(999, r.room.pct || 0)}%` : "";
    menu.setAttribute("aria-label", r.room ? `새 방으로 · 이 방 길이 ${r.room.pct}%` : "새 방으로");
  }

  // ---------------- 답 밑의 표시 ----------------
  // 눌러 적으신 뒤 대화를 새로 열면 단추 대신 「적었습니다」 로(지금 메모장에 있는 줄과 견준다)
  const memoKey = (x) => String(x || "").replace(/[\s.!?~…,「」"'“”]+/g, "").toLowerCase();
  let memoNow = null, memoAt = 0;
  const memoLines = () => { if (!memoNow || Date.now() - memoAt > 2000) { memoAt = Date.now(); memoNow = api("GET", "/api/memo").then((r) => r.lines).catch(() => []); } return memoNow; };
  // 표시 하나를 바로 그 자리에서 다른 표시(들)로 바꾼다
  function swap(p, list) { const hold = document.createElement("div"); list.forEach((x) => chip(hold, x)); p.replaceWith(...hold.childNodes); }
  function chip(wrap, t, live) {
    if (!t) return false;
    if (t.type === "memo") {
      const p = el("p", "memo-chip"), x = el("span", "", "메모장에 적었습니다"), row = el("span", "memo-done");      // 단추만 있을 때와 높이가 같아, 눌러도 아래 단추들이 움직이지 않는다
      p.append(el("span", "", `「${t.text}」`), row); row.append(btn("mini", "지우기", async (b) => {
        b.disabled = true;
        try { await api("DELETE", `/api/memo/${t.id}`); } catch (e) { if (e.status !== 404) { b.disabled = false; return say(e, "지우지 못했습니다"); } }
        x.textContent = "메모장에서 지웠습니다"; b.remove();
      }), x);
      wrap.append(p);
      return true;
    }
    if (t.type === "memo_ask") {      // 단서가 있는 말씀: 적힐 글을 곁에 보이고, 누르셔야 적는다
      const p = el("p", "memo-chip");
      p.append(el("span", "", `「${t.text}」`), btn("mini", "메모장에 적기", async (b) => {
        b.disabled = true;
        try { const r = await api("POST", "/api/memo", { text: t.text }); swap(p, [{ type: "memo", id: r.line.id, text: r.line.text }]); } catch (e) { b.disabled = false; e.status === 400 ? toast(NO_MEMO) : say(e, "적지 못했습니다"); }
      }, `메모장에 적기 — ${t.text.slice(0, 60)}`));
      wrap.append(p);
      if (!live) memoLines().then((l) => {
        const had = l.find((x) => memoKey(x.text) === memoKey(t.text));
        if (!had || !p.isConnected) return;
        swap(p, [{ type: "memo", id: had.id, text: had.text }]);
      });
      return true;
    }
    if (t.type === "memo_more") {      // 넷째부터는 접어 둔다
      const p = el("p", "memo-chip memo-more"), rows = Array.isArray(t.texts) ? t.texts : [];
      p.append(btn("mini", `외 ${rows.length}개 더`, () => swap(p, rows.map((x) => ({ type: "memo_ask", text: x }))), `메모장에 적을 말씀 ${rows.length}개 더 보기`));
      wrap.append(p);
      return true;
    }
    if (t.type === "memo_rest") { const p = el("p", "memo-chip memo-rest"); p.append(el("span", "", `나머지 ${t.n}개는 설정에서 적어 주세요`)); wrap.append(p); return true; }
    if (t.type === "said_now") {      // 새로 열었을 때: 그 말씀은 답 안 제자리에 보이므로, 답 앞에 따로 남은 같은 말은 숨긴다
      if (t.at != null) for (const m of [...document.querySelectorAll("#msgs .msg.user")].reverse().slice(0, 6)) if (!m.hidden && (m.querySelector(".bubble") || {}).textContent === t.text) { m.hidden = true; break; }
      return true;
    }
    if (t.type === "room") {
      if (t.line) wrap.append(el("p", "room-line", t.line));
      const d = el("details", "room-memo"), s = el("summary", "", "앞 방에서 가져온 인수인계 메모"), lb = el("div", "room-memo-t room-left"), pre = el("div", "room-memo-t");
      // 꺾쇠 제목은 화면에서 평범한 제목으로(두뇌에 가는 글·파일은 그대로)
      const fill = (box, lines) => { box.textContent = ""; for (const x of lines) { const m = x.match(/^\[(.+)\]$/); box.append(m ? el("b", "room-h", m[1].replace(/ — 새 것이 위$/, " (새 것부터)")) : el("span", "room-row", x.replace(/^차선우: /, ""))); } };
      fill(pre, String(t.memo || "").split("\n").slice(1));
      d.append(s, lb, pre); lb.hidden = true;
      d.addEventListener("toggle", async () => {      // 남은 지시부터 — 저장해 둔 글이 아니라 지금 장부에서
        if (!d.open) return;
        try { const l = (await api("GET", "/api/orders")).orders.filter((o) => o.kind === "do" && o.state === "open"); lb.hidden = !l.length; fill(lb, [`[남은 지시 ${n(l.length)}개]`, ...l.map((o) => `- ${o.text}${o.said ? ` (${o.said.replace("확인 전", "확인\u00a0전")})` : ""}`)]); } catch (e) { /* 메모만 보인다 */ }
      });
      const row = el("p", "room-from"); row.append(btn("mini", "앞 방 보기", () => A.openConv(t.from)));
      wrap.append(d, row);
      return true;
    }
    return false;
  }

  // ---------------- 멈춤 카드는 하나만 살아 있게 ----------------
  function stops() {
    const all = [...document.querySelectorAll("#msgs .task-box.stop")];
    all.forEach((b, i) => {
      const t = S.tasks[b.dataset.task], live = i === all.length - 1 && !!t && t.status === "blocked", w = b.closest(".msg");
      b.hidden = !live;
      let line = w.querySelector(".stop-old");
      if (live) { if (line) line.remove(); w.classList.remove("is-old-stop"); w.hidden = false; return; }
      w.classList.add("is-old-stop");
      if (!line) { line = el("p", "stop-old"); b.before(line); }
      const same = all.filter((x, k) => x.dataset.task === b.dataset.task && !(k === all.length - 1 && t && t.status === "blocked"));
      w.hidden = same[same.length - 1] !== b;                 // 같은 일로 여러 번 멈췄으면 한 줄에 모은다
      line.textContent = `${same.length > 1 ? `앞서 ${same.length}번 멈췄던 일` : "앞서 멈췄던 일"} · ${(t && t.goal) || "맡은 일"}`;
    });
  }

  // ---------------- 메인 PC 는 지금 차선우 전용(⑭) ----------------
  const off = el("div", "use-bar use-off"); off.id = "useOff"; off.setAttribute("role", "note"); off.hidden = true;
  const od = el("span", "use-dot"); od.setAttribute("aria-hidden", "true");
  off.append(od, el("span", "use-text", "메인 PC 전용 꺼짐 · 다른 일 켜 둠"));
  $("useBar").after(off);
  function use(s) { off.hidden = !(s && s.enabled && !s.up && s.suppressed); }

  // ---------------- 설정 ----------------
  const often = $("pageOften"), conn = $("connGroup");
  const group = (title) => { const g = el("section", "group"); g.append(el("h3", "", title)); const c = el("div", "card"); g.append(c); return [g, c]; };
  const [mg, mc] = group("본부장 메모장");
  const ml = el("ul", "memo-list"), mp = el("p", "hint memo-path", "이 PC 의 차선우 데이터 폴더 안 「맞춤」 폴더에만 저장합니다. 새 판으로 바꿔도 그대로 남습니다."), mf = el("form", "memo-form"), mi = el("input", "memo-in"), mb = el("button", "btn", "적기");
  mc.append(el("p", "hint", "고쳐 주신 말과 자주 쓰시는 말의 뜻입니다. 차선우 특보가 답하기 전과 새 방에서 맨 먼저 읽습니다. 「앞으로 …」 「항상 …」 「… 하지 마」 처럼 말씀하시면 답 밑에 [메모장에 적기] 단추가 뜨고, 누르실 때만 적습니다. 「메모해: …」 「…. 메모해 줘」 처럼 끊어 말씀하시면 바로 적습니다."), ml, mf, mp);
  mi.type = "text"; mi.maxLength = 200; mi.placeholder = "예: 답은 세 줄 안으로"; mi.setAttribute("aria-label", "메모장에 적을 말"); mb.type = "submit"; mf.append(mi, mb);
  function drawMemo(lines) {
    ml.textContent = "";
    if (!lines.length) ml.append(el("li", "memo-none", "아직 적힌 말이 없습니다"));
    for (const r of lines.slice().reverse()) {
      const li = el("li");
      li.append(el("span", "memo-t", r.text), btn("mini", "지우기", async (b) => { b.disabled = true; try { drawMemo((await api("DELETE", `/api/memo/${r.id}`)).lines); } catch (e) { b.disabled = false; say(e, "지우지 못했습니다"); } }, `「${r.text.slice(0, 30)}」 지우기`));
      ml.append(li);
    }
  }
  mf.addEventListener("submit", async (e) => {
    e.preventDefault();
    const t = mi.value.trim(); if (!t) return;
    try { drawMemo((await api("POST", "/api/memo", { text: t })).lines); mi.value = ""; } catch (x) { x.status === 400 ? toast(x.data && x.data.error === "memo_short" ? "두 글자 이상 적어 주세요" : NO_MEMO) : say(x, "적지 못했습니다"); }
  });
  // 16판 지시 장부: 보고, 끝냄·지우기만 한다(적는 칸 없음 — 앱이 말씀에서 옮긴다)
  const [og, oc] = group("지시 장부");
  const on = el("p", "hint order-n"), ol = el("ul", "memo-list order-list order-left"), FEW = 6;
  let orders = [], allLeft = false;
  const fold = (cls) => { const d = el("details", "order-done " + cls), sm = el("summary"), t = el("span"), u = el("ul", "memo-list order-list"); sm.append(t); d.append(sm, u); return { d, t, u }; };
  const fRule = fold("order-rule"), fHeld = fold("order-held"), fMaybe = fold("order-maybe"), fDone = fold("order-end");
  const flip = () => { allLeft = !allLeft; drawOrders(orders); og.scrollIntoView({ block: "nearest" }); };
  const rest = btn("btn ghost order-more", "", flip), less = btn("mini order-less", "접기", flip, "남은 지시 여섯 개만 보기"), undo = el("p", "order-undo"); undo.setAttribute("role", "status"); undo.hidden = true;
  const wipe = () => btn("mini order-wipe", "모두 비우기", async (b) => { b.disabled = true; try { const r = await api("POST", "/api/orders/clear", {}); drawOrders(r.orders); gone(r.ids, `확실하지 않은 말씀 ${n(r.ids.length)}개를 비웠습니다`); } catch (e) { say(e, "비우지 못했습니다"); } b.disabled = false; }, "확실하지 않은 말씀 모두 비우기");
  fMaybe.u.before(wipe()); fMaybe.d.append(wipe());
  const FEWER = 30;      // 확실하지 않은 말씀은 새 것부터 이만큼만 그린다(수와 비우기는 전부)
  oc.append(el("p", "hint", "시키신 일과 고쳐 달라고 하신 말을 말씀 그대로 적어 두고, 어느 방에서든 차선우 특보가 먼저 읽습니다. [끝냄] 을 누르시거나 「로고 끝났어」 처럼 짧게 끝맺어 말씀하신 것, 앱 기록으로 완료된 일만 끝난 것으로 바뀝니다. 일을 시작시키지는 않습니다."), on, less, ol, rest, fRule.d, fHeld.d, fMaybe.d, fDone.d);
  $("settings").append(undo);      // 화면 아래에 붙박이 — 어디를 지우셔도 보인다
  // 지운 것은 10분 안에 되돌릴 수 있다
  function gone(ids, text) {
    undo.textContent = ""; undo.hidden = !ids.length;
    undo.append(el("span", "", text), btn("mini", "되돌리기", async (b) => { b.disabled = true; try { const r = await api("POST", "/api/orders/undo", { ids }); drawOrders(r.orders); undo.hidden = true; toast(!r.back ? "시간이 지나 되돌리지 못했습니다" : r.back < ids.length ? `${n(r.back)}개만 되돌렸습니다` : "되돌렸습니다"); } catch (e) { b.disabled = false; say(e, "되돌리지 못했습니다"); } }));
  }
  const orderGo = (how, id, body, after) => async (b) => { b.disabled = true; try { drawOrders((await api(how, `/api/orders/${id}`, body)).orders); if (after) after(); } catch (e) { b.disabled = false; if (e.status === 404) toast("이미 지운 줄입니다"); else say(e, "바꾸지 못했습니다"); } };
  function orderRow(r, box) {
    const li = el("li"), t = el("span", "memo-t", r.text), a = r.text.slice(0, 30), g = el("span", "order-btns"), end = r.state !== "open" && r.state !== "held";
    const mark = end ? r.why : r.said || (r.kind === "paste" ? "붙여 넣으신 글이 섞였을 수 있는 말씀" : "");
    if (mark) t.append(el("small", "order-why", mark));
    g.append(end ? btn("mini", "되돌리기", orderGo("POST", r.id, { state: "open" }), `「${a}」 남은 지시로 되돌리기`) : btn("mini", "끝냄", orderGo("POST", r.id, { state: "done" }), `「${a}」 끝냄`),
      btn("mini", "지우기", orderGo("DELETE", r.id, undefined, () => gone([r.id], `「${a}${r.text.length > 30 ? "…" : ""}」 지웠습니다`)), `「${a}」 지우기`));
    li.append(t, g); box.append(li);
  }
  function drawOrders(rows) {
    orders = rows;
    const live = rows.filter((r) => r.state === "open").reverse(), left = live.filter((r) => r.kind === "do");      // 차선우가 말하는 「남은 지시」 와 같은 수
    on.textContent = left.length ? `남은 지시 ${n(left.length)}개` : "남은 지시가 없습니다";
    ol.textContent = ""; (allLeft ? left : left.slice(0, FEW)).forEach((r) => orderRow(r, ol));
    rest.hidden = left.length <= FEW; less.hidden = !allLeft || rest.hidden; rest.textContent = allLeft ? "접기" : `나머지 ${n(left.length - FEW)}개 더 보기`;
    const put = (f, list, title) => { f.d.hidden = !list.length; f.t.textContent = `${title} ${n(list.length)}개`; f.u.textContent = ""; (f === fMaybe ? list.slice(0, FEWER) : list).forEach((r) => orderRow(r, f.u)); if (f === fMaybe && list.length > FEWER) f.u.append(el("li", "memo-none", `앞선 ${n(list.length - FEWER)}개는 줄여 두었습니다`)); };
    put(fRule, live.filter((r) => r.kind === "rule"), "늘 지키라고 하신 말씀");
    put(fHeld, rows.filter((r) => r.state === "held").reverse(), "멈추신 일");
    put(fMaybe, live.filter((r) => r.kind === "maybe" || r.kind === "paste"), "지시인지 확실하지 않은 말씀");
    put(fDone, rows.filter((r) => r.state === "done" || r.state === "dropped").reverse(), "끝난 지시");
  }
  const [rg, rc] = group("대화 길이 · 새 방");
  const rn = el("dl", "room-kv"), rf = el("form", "memo-form"), ri = el("input", "memo-in"), rl = el("label", "room-ratio"), rs = el("div", "switch-row"), sw = btn("switch", "", () => put({ auto: sw.getAttribute("aria-checked") !== "true" }), "길어지면 스스로 옮기기");
  sw.setAttribute("role", "switch");
  ri.type = "number"; ri.min = 20; ri.max = 90; ri.step = 1; ri.inputMode = "numeric"; ri.id = "roomRatio"; rl.htmlFor = "roomRatio"; rl.append("한 번에 읽는 길이의 ", el("span", "nb", "몇 %에서"), " 옮길까요");
  const rb = el("button", "btn", "저장"); rb.type = "submit"; rf.append(rl, ri, rb);
  rs.append(el("span", "", "길어지면 스스로 옮기기"), sw);
  rc.append(el("p", "hint", "대화가 이 길이에 닿고 조용해지면 나누신 대화와 남은 지시를 가지고 새 방에서 이어 갑니다. 옛 방은 지우지 않습니다. 토큰은 두뇌가 글을 세는 단위이고, 「약」 은 앱이 넉넉하게 어림한 값입니다."), rn, rf, rs);
  function drawRoom(r) {
    rn.textContent = "";
    const kv = (k, v) => rn.append(el("dt", "", k), el("dd", "", v));
    if (r.size != null) kv("지금 이 방", `약 ${n(r.size)}토큰`);
    kv("새 방으로 옮길 때", `약 ${n(r.limit)}토큰`);
    kv("한 번에 읽는 길이", `${n(r.ctx)}토큰`);
    kv("두뇌가 읽을 수 있는 길이", r.model_ctx ? `${n(r.model_ctx)}토큰` : "아직 재지 못함");
    ri.value = Math.round(r.ratio * 100);
    sw.setAttribute("aria-checked", r.auto ? "true" : "false");
  }
  const roomNow = () => api("GET", "/api/room" + (S.convId != null ? `/${S.convId}` : "")).then(drawRoom);
  async function put(b) { try { await api("PUT", "/api/room", b); await roomNow(); toast("바꿨습니다"); } catch (e) { e.status === 400 ? toast("20에서 90 사이로 적어 주세요") : say(e, "바꾸지 못했습니다"); } }
  rf.addEventListener("submit", (e) => { e.preventDefault(); put({ ratio: Number(ri.value) / 100 }); });
  conn.after(mg, og, rg);

  // 작업용 깃허브·버셀 · 메모 백업(메인 PC 화면 8091 에서만 보이는 칸 안)
  const wk = el("div", "card"); wk.id = "workKeysCard";
  const cardLine = el("span"); cardLine.id = "workCardLine"; cardLine.dataset.on = "올리기와 배포는 매번 카드에서 ✅ 를 누르셔야 합니다."; cardLine.dataset.off = "올리기와 배포는 시키시면 묻지 않고 바로 합니다."; cardLine.textContent = cardLine.dataset.off;
  wk.append(el("h4", "card-title", "작업용 깃허브·버셀"), el("p", "hint", "차선우 특보가 만든 결과물을 올릴 때 씁니다. 차선우 전용 계정의 열쇠만 넣어 주세요. 회사 계정이나 본부장님 개인 계정의 열쇠는 넣지 않습니다. 열쇠는 이 PC 안에만 저장하고 화면에는 끝 4자만 보입니다. "));
  wk.querySelector(".hint").append(cardLine);
  const GUIDE = {
    github: { url: "https://github.com/settings/personal-access-tokens/new", steps: ["차선우 전용 깃허브 계정으로 로그인한 창에서 엽니다.", "저장소를 고르는 칸에서 「모든 저장소」 말고 「고른 저장소만」 쪽을 누르고, 결과물을 올릴 저장소 하나만 고릅니다.", "그 저장소의 내용(파일)을 읽고 쓰는 권한만 켭니다.", "만들어진 열쇠는 한 번만 보이니 바로 아래 칸에 붙여 넣습니다."] },
    vercel: { url: "https://vercel.com/account/tokens", steps: ["차선우 전용 버셀 계정으로 로그인한 창에서 엽니다.", "이름과 쓸 기간을 정하고, 범위는 차선우 전용 계정(또는 프로젝트 하나)만 고릅니다.", "만들어진 열쇠는 한 번만 보이니 바로 아래 칸에 붙여 넣습니다."] },
  };
  const keyForm = (site, name) => {
    const f = el("form", "key-form"), lab = el("label", "field"), i = el("input"), st = el("p", "mkey-now", "아직 없음"), b = el("button", "btn wide", `${name} 열쇠 저장`);
    f.noValidate = true; f.autocomplete = "off"; i.type = "password"; i.autocomplete = "off"; i.spellcheck = false; i.id = site + "WorkKey"; i.placeholder = "열쇠 붙여 넣기"; b.type = "submit";
    lab.append(el("span", "", `${name} 접근 열쇠`), i);
    const g = el("ol", "key-steps"), er = el("p", "form-msg key-err"), go = el("a", "btn ghost wide key-go", `${name}에서 열쇠 만들기`);
    GUIDE[site].steps.forEach((x) => g.append(el("li", "", x)));
    go.href = GUIDE[site].url; go.target = "_blank"; go.rel = "noopener noreferrer"; er.setAttribute("role", "alert");
    f.append(el("p", "key-name", name), g, go, lab, st, b, er);
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      const v = i.value.trim(); er.textContent = "";
      if (!v) { er.textContent = "열쇠를 붙여 넣어 주세요"; return; }
      try { const r = await api("PUT", "/api/work-keys", { [site]: v }); i.value = ""; drawKeys(r.keys); toast("저장했습니다 · 화면에는 끝 4자만 보입니다"); } catch (x) { er.textContent = x.status === 400 ? "열쇠 모양이 맞지 않습니다. 앞뒤가 잘리지 않았는지 보고 다시 붙여 넣어 주세요" : "저장하지 못했습니다. 다시 눌러 주세요"; }
    });
    const drawOne = (k) => {
      st.textContent = "";
      if (!k || !k.set) { st.textContent = "아직 없음"; return; }
      const m = el("span", "", k.mask); m.dataset.brand = ""; m.translate = false;
      st.append("저장됨 · ", m, btn("mini mkey-del", "지우기", async () => { try { drawKeys((await api("PUT", "/api/work-keys", { [site]: "" })).keys); toast("지웠습니다"); } catch (x) { say(x, "지우지 못했습니다"); } }, `${name} 열쇠 지우기`));
    };
    return [f, drawOne];
  };
  const [gf, gDraw] = keyForm("github", "깃허브"), [vf, vDraw] = keyForm("vercel", "버셀");
  wk.append(gf, vf);
  function drawKeys(k) { gDraw((k || {}).github); vDraw((k || {}).vercel); }
  const bk = el("div", "card"); bk.id = "backupCard";
  const bi = el("input"), bl = el("label", "field"), bs = el("p", "mkey-now"), bf = el("form", "key-form"), bo = el("button", "btn wide", "이 저장소로 백업 켜기"), br = el("div", "row");
  bi.type = "text"; bi.id = "backupRepo"; bi.placeholder = "계정/저장소"; bi.spellcheck = false; bi.autocapitalize = "off"; bo.type = "submit"; bf.noValidate = true;
  bl.append(el("span", "", "비공개 저장소"), bi);
  br.append(btn("btn", "지금 백업", async (b) => { b.disabled = true; try { drawBackup((await api("POST", "/api/backup/run", {})).backup); } catch (e) { say(e, "백업하지 못했습니다"); } b.disabled = false; }), btn("btn ghost", "끄기", async () => { try { drawBackup((await api("PUT", "/api/backup", { on: false })).backup); } catch (e) { say(e, "끄지 못했습니다"); } }));
  const be = el("p", "form-msg key-err"); be.setAttribute("role", "alert");      // 켜지 못한 까닭은 사라지지 않게 칸 밑에
  bf.append(bl, bs, be, bo, br);
  bk.append(el("h4", "card-title", "메모 백업"), el("p", "hint", "본부장 메모장과 인수인계 메모만 하루 한 번, 그리고 새 방으로 옮길 때 올립니다. 대화 기록은 올리지 않습니다. 열쇠·비밀번호·계좌·전화번호처럼 보이는 줄은 빼고, 저장소가 비공개로 확인될 때만 올립니다. 비밀번호라는 말 없이 적으신 값은 알아보지 못할 수 있습니다."), bf);
  let bwait = 0;
  function drawBackup(b) {
    b = b || {};
    clearTimeout(bwait);
    const first = b.on && !b.at && b.ok == null;
    if (first && !$("settings").hidden) bwait = setTimeout(async () => { try { drawBackup((await api("GET", "/api/work-keys")).backup); } catch (e) { /* 다음에 여실 때 다시 읽는다 */ } }, 2000);      // 첫 백업이 끝나면 그 자리에서 바뀐다
    if (b.repo && document.activeElement !== bi) bi.value = b.repo;
    br.hidden = !b.on;
    bs.textContent = !b.on ? "꺼져 있습니다" : `켜져 있습니다${b.at ? ` · ${A.fmtTime(b.at)}` : ""}${b.line ? ` · ${b.line}` : ""}${first ? " · 첫 백업을 올리는 중입니다" : ""}`;
    bs.classList.toggle("bad", b.ok === false && !!b.on);
    bo.textContent = b.on ? "저장소 바꾸기" : "이 저장소로 백업 켜기";
  }
  bf.addEventListener("submit", async (e) => {
    e.preventDefault();
    const repo = bi.value.trim(); be.textContent = "";
    if (!repo) { be.textContent = "저장소를 「계정/저장소」 로 적어 주세요"; return; }
    if (!(await A.confirmSheet("✅ 이 저장소로 백업을 켤까요?", `${repo} 에 메모장과 인수인계 메모를 하루 한 번 올립니다. 다음부터는 묻지 않습니다.`, "켜기"))) return;
    bo.disabled = true;
    try { drawBackup((await api("PUT", "/api/backup", { on: true, repo })).backup); toast("백업을 켰습니다"); } catch (x) { be.textContent = `${br.hidden ? "켜지" : "바꾸지"} 않았습니다. ${(x.data && x.data.message) || "다시 눌러 주세요."}`; }
    bo.disabled = false;
  });
  $("modelKeysCard").after(wk, bk);
  // 휴대폰에서 연 설정: 메인 PC 화면에서만 넣는 칸이 무엇인지 남겨 둔다(여기서 넣는 길은 없다)
  const [pg, pc] = group("메인 PC 화면에서 넣는 것"); pc.id = "pcOnlyCard"; pg.hidden = true;
  pc.append(el("p", "hint", "아래 칸은 열쇠를 지키려고 메인 PC 화면의 설정에서만 넣습니다. 휴대폰에서는 넣을 수 없습니다."));
  const pl = el("ul", "pc-list"); ["모델 사이트 열쇠", "차선우 크롬 프로필 자리", "작업용 깃허브·버셀", "메모 백업"].forEach((x) => pl.append(el("li", "", x))); pc.append(pl);
  rg.after(pg);
  async function settings() {
    undo.hidden = true;
    pg.hidden = !!S.admin; be.textContent = "";
    try { drawMemo((await api("GET", "/api/memo")).lines); drawOrders((await api("GET", "/api/orders")).orders); await roomNow(); } catch (e) { /* 빈 칸 그대로 */ }
    if (S.admin) try { const r = await api("GET", "/api/work-keys"); drawKeys(r.keys); drawBackup(r.backup); } catch (e) { /* 메인 PC 화면이 아님 */ }
  }
  window.ROOM = { used, stops, add, next, sync, band, chip, opened, hop, use, settings, busy: () => firing };
  sync();
})();
