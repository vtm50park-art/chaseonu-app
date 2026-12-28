/* 14판: 사진 여러 장 보내기 · 끊긴 답 이어 보기
   - pack: 투명이 필요 없는 사진(아이폰 캡처 PNG 포함)은 JPEG 0.85, 장당 600KB 이하. 모델에게 넘길 작은 판도 여기서 만든다
     (서버는 표준 라이브러리만 써서 사진을 줄이지 못하고, 화면은 이미 사진을 펼쳐 놓고 있다. 받은 원본에서 바로 줄이므로 두 번 뭉개지지도 않는다).
   - send: 한 요청이 정한 크기를 넘으면 한 장씩 올려 두고 번호만 싣는다. 몇 장째에서 왜 안 됐는지 돌려준다.
   - follow·join: 끊겨도 서버는 답을 끝까지 만든다 — 1초마다 물어 이어 보인다. */
(() => {
  "use strict";
  const A = window.__chaseonu;
  if (!A) return;
  const { S, $, api } = A;
  const C = { request_kb: 900, model_edge: 1120, model_pixels: 940800 };
  const OVER = 600 * 1024, QUIET = 20000;
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const set = (o) => { for (const k of Object.keys(C)) if (Number(o[k]) > 0) C[k] = Number(o[k]); };
  const key = () => [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join("");
  const only = (url) => url.slice(url.indexOf(",") + 1);
  const bytes = (url) => only(url).length * 0.75;

  // ---------------- 줄이기 ----------------
  function draw(src, w0, h0, k, white) {
    const c = document.createElement("canvas");
    c.width = Math.max(1, Math.round(w0 * k)); c.height = Math.max(1, Math.round(h0 * k));
    const g = c.getContext("2d");
    if (white) { g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height); }
    g.imageSmoothingQuality = "high";
    g.drawImage(src, 0, 0, c.width, c.height);
    return c;
  }
  function seeThrough(c) {
    const d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
    for (let i = 3; i < d.length; i += 4) if (d[i] < 250) return true;
    return false;
  }
  function pack(src, kind, edge) {
    const w0 = src.width || src.naturalWidth, h0 = src.height || src.naturalHeight, long = Math.max(w0, h0);
    let c = draw(src, w0, h0, Math.min(1, edge / long), kind !== "png"), url = "";
    if (kind === "png") {
      if (seeThrough(c)) url = c.toDataURL("image/png");            // 투명한 그림은 그대로(600KB 를 넘으면 흰 바탕 JPEG)
      if (!url || bytes(url) > OVER) { url = ""; c = draw(src, w0, h0, Math.min(1, edge / long), true); }
    }
    for (const [e, q] of [[edge, 0.85], [edge, 0.75], [edge, 0.65], [1400, 0.7], [1200, 0.65]]) {
      if (url && bytes(url) <= OVER) break;
      if (e < Math.max(c.width, c.height)) c = draw(src, w0, h0, e / long, true);
      url = c.toDataURL("image/jpeg", q);
    }
    const k = Math.min(1, C.model_edge / long, Math.sqrt(C.model_pixels / (w0 * h0)));
    const small = Math.max(w0, h0) * k < Math.max(c.width, c.height) - 1 ? only(draw(src, w0, h0, k, true).toDataURL("image/jpeg", 0.85)) : null;
    if (src.close) src.close();
    return { url, w: c.width, h: c.height, small };
  }
  // 접속 길이 한 장도 크다고 할 때만: 더 작게
  async function tighter(a, step) {
    const im = new Image(); im.src = a.dataUrl; await im.decode();
    const [e, q] = step === 1 ? [1200, 0.7] : [900, 0.6];
    return { img: only(draw(im, im.naturalWidth, im.naturalHeight, Math.min(1, e / Math.max(im.naturalWidth, im.naturalHeight)), true).toDataURL("image/jpeg", q)), small: step === 1 ? a.small : null };
  }

  // ---------------- 보내기 ----------------
  const bad = (n, code) => Object.assign(new Error(code), { photo: n, code });
  const post = (req, path, o) => fetch(path, { method: "POST", credentials: "same-origin", signal: req.ctrl.signal, headers: { "Content-Type": "application/json", "X-Chaseonu": "1" }, body: JSON.stringify(o) });
  async function one(req, a, n, conv) {
    let img = a.b64, small = a.small || null, tries = 0, step = 0;
    for (;;) {
      const both = small && img.length + small.length < C.request_kb * 1024 - 300;
      let r;
      try { r = await post(req, "/api/photos", Object.assign({ conv_id: conv, image: img }, both ? { small } : {})); } catch (e) {
        if (req.ctrl.signal.aborted) throw bad(n, "stopped");
        if (++tries >= 3) throw bad(n, "net");
        if (tries === 2) ({ img, small } = await tighter(a, 1));      // 크기 때문에 말없이 끊는 길도 있다
        await wait(700 * tries); continue;
      }
      const d = await r.json().catch(() => ({}));
      if (r.ok) {
        if (small && !both) await post(req, "/api/photos", { conv_id: conv, id: d.id, small }).catch(() => {});
        return d.id;
      }
      if (r.status === 413 && step < 2) { ({ img, small } = await tighter(a, ++step)); continue; }
      if (r.status >= 500 && ++tries < 3) { await wait(700 * tries); continue; }
      throw bad(n, d.error || (r.status === 413 ? "too_large" : "http_" + r.status));
    }
  }
  async function send(req, base, atts, tell) {
    const o = Object.assign({ req: req.key }, base);
    if (!atts.length) return post(req, "/api/chat", o);
    const whole = Object.assign({ images: atts.map((a) => a.b64), smalls: atts.map((a) => a.small || null) }, o);
    if (new Blob([JSON.stringify(whole)]).size <= C.request_kb * 1024) {
      try { const r = await post(req, "/api/chat", whole); if (r.status !== 413) return r; } catch (e) {
        if (req.ctrl.signal.aborted || (await live("req=" + req.key).catch(() => ({ known: false }))).known) throw e;
      }
    }
    for (let again = 0; ; again++) {
      req.loading = true;
      const photos = [];
      for (let i = 0; i < atts.length; i++) {
        tell(`사진 ${atts.length}장 중 ${i + 1}번째 올리는 중`);
        photos.push(await one(req, atts[i], i + 1, o.conv_id == null ? null : o.conv_id));
      }
      req.loading = false;
      tell("답을 고르고 있습니다");
      const r = await post(req, "/api/chat", Object.assign({ photos }, o));
      if (r.status !== 404 || again) return r;                     // 올려 둔 사이 앱이 다시 켜졌으면 한 번만 다시 올린다
    }
  }
  function why(e, ERR) {
    if (e.code === "stopped") return "보내기 전에 멈췄습니다";
    if (["too_large", "image_too_large"].includes(e.code)) return `사진이 너무 커서 못 보냈습니다 — ${e.photo}장째`;
    if (e.code === "net") return `사진을 올리다 연결이 끊겼습니다 — ${e.photo}장째`;
    return `${(ERR[e.code] || "사진을 보내지 못했습니다.").replace(/\.$/, "")} — ${e.photo}장째`;
  }
  // 입력 칸 안 한 줄
  const line = Object.assign(document.createElement("p"), { id: "photoErr", className: "attach-note err", hidden: true });
  line.setAttribute("role", "alert");
  $("attachNote").after(line);
  function say(text) { line.textContent = text; line.hidden = !text; A.fitComposer(); }

  // ---------------- 끊긴 답 이어 보기 ----------------
  async function live(q) {
    const r = await fetch("/api/chat/live?" + q, { credentials: "same-origin", headers: { "X-Chaseonu": "1" }, signal: AbortSignal.timeout ? AbortSignal.timeout(8000) : undefined });
    if (!r.ok) throw Object.assign(new Error("live"), { status: r.status });
    return r.json();
  }
  // 신호(3초마다)조차 20초 동안 없으면 끊긴 것이다(와이파이 바뀜·화면 잠금 뒤에는 오류도 안 오고 멎어 있다)
  function watch(req, p) {
    clearTimeout(req.wd);
    return Promise.race([p, new Promise((_, no) => { req.wd = setTimeout(() => { no(new Error("quiet")); req.ctrl.abort(); }, QUIET); })]).finally(() => clearTimeout(req.wd));
  }
  /** 서버가 이 답을 알면 끝날 때까지 이어 보이고 true. 모르면(보냄이 닿지 않음) false. */
  async function follow(req, v) {
    let miss = 0, known = req.userMsgId != null, tag = null;
    try { for (;;) {
      if (req.left || (req.userStopped && req.ctrl.signal.aborted && miss)) return true;
      let r = null;
      const conv = req.conv || S.convId;
      try { r = await live([req.key && "req=" + req.key, conv && "conv=" + conv, req.userMsgId != null && !req.plain && "uid=" + req.userMsgId].filter(Boolean).join("&")); miss = 0; } catch (e) {
        if (e.status === 401) { api("GET", "/api/model").catch(() => {}); return known; }
        if (e.status && e.status < 500) return known;
        if (++miss >= (known ? 600 : 10)) return known;
      }
      if (r) {
        if (!r.known) return known;
        known = req.joined = true;                      // 이어 보는 동안에는 다른 대화를 여실 수 있다
        if (r.user_msg_id != null && r.user_msg_id !== req.userMsgId) v.start(r.user_msg_id, r.conv_id);
        if (!r.running) return true;
        v.set(r.text);
        if (r.now) v.pt.textContent = r.now;
      }
      if (!tag && known && !req.plain) {
        tag = Object.assign(document.createElement("p"), { className: "ko-note" });
        tag.append(Object.assign(document.createElement("span"), { className: "shimmer", textContent: "연결이 끊겨 이어서 받는 중" }));
        v.body.after(tag);
      }
      await wait(r ? 1000 : 1500);
    } } finally { if (tag) tag.remove(); }              // 어느 길로 끝나든 「이어서 받는 중」 은 걷는다
  }
  /** 이어 본 답이 끝남 → 저장된 답(카드·안내까지)으로 갈아 끼운다. */
  async function settle(req, bot, restore) {
    for (let i = 0; i < 6; i++) {
      await A.maybeRefreshConv(Infinity);
      if ([...document.querySelectorAll("#msgs .msg.bot[data-mid]")].some((m) => Number(m.dataset.mid) > (req.after != null ? req.after : req.userMsgId || 0))) { bot.remove(); return; }
      await wait(600);
    }
    A.note(bot, "답이 저장되지 않았습니다. 다시 보내 주세요." + (restore ? restore() : ""), true);
  }
  /** 대화를 다시 열었는데 아직 답을 만드는 중 */
  async function join(c) {
    if (S.streaming) return;
    const last = c.messages.filter((m) => m.role === "user").pop();
    const bot = A.addMsg("assistant", "", ""), body = bot.querySelector(".md");
    bot.classList.add("streaming");
    const p = Object.assign(document.createElement("p"), { className: "pending" }), pt = Object.assign(document.createElement("span"), { className: "shimmer", textContent: "답을 만드는 중" });
    p.append(pt); body.before(p);
    const req = { ctrl: new AbortController(), timer: null, userStopped: false, conv: c.id, userMsgId: last ? last.id : null, joined: true, plain: true, after: Math.max(0, ...c.messages.map((m) => m.id)) };
    S.req = req;
    A.setStreaming(true);
    A.scrollEnd(true);
    await follow(req, { bot, pt, body, start: (id) => { req.userMsgId = id; }, set: (t) => { if (t) { p.remove(); body.innerHTML = window.__chaseonuMd(t); A.scrollEnd(); } } });
    if (req.left) return;
    clearTimeout(req.timer);
    if (S.req === req) S.req = null;
    p.remove(); bot.classList.remove("streaming");
    A.setStreaming(false);
    $("btnSend").disabled = false;
    await settle(req, bot);
    A.bandPoll().then(() => { if (window.ROOM) window.ROOM.next(); });
  }
  /** 이어 보는 중이면 다른 대화로 갈 수 있다(답은 서버가 끝까지 만든다). */
  function leave() {
    if (!S.req || !S.req.joined) return false;
    S.req.left = true; S.req = null;
    A.setStreaming(false);
    $("btnSend").disabled = false;
    return true;
  }
  async function stopLater(req) {
    for (let i = 0; i < 40; i++) {
      await wait(1500);
      try { await api("POST", "/api/chat/stop", Object.assign({ req: req.key || null, conv_id: req.conv || null }, req.userMsgId != null ? { user_msg_id: req.userMsgId } : {})); return; } catch (e) { if (e.status) return; }
    }
  }
  window.PHOTO = { set, key, pack, send, why, say, watch, follow, settle, join, leave, stopLater };
})();
