/* 차선우 특보 2판 — 화면 스크립트 (외부 라이브러리 없음, 인라인 스크립트 없음)
   1판 기능(로그인·첫 설정·허용 대기·스트리밍·생각하기·멈춤·지난 대화·설정) 그대로 + 2판(도구 칩·도구 설정·시트·그림 보기). */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const APP_VER = (() => { try { return new URL(document.currentScript.src).searchParams.get("v") || ""; } catch (e) { return ""; } })();
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const S = {
    vids: [],          // 5판 초기판: 넣은 영상(조각 올리기 상태)
    convId: null,
    streaming: false,
    req: null,       // 지금 받는 답 하나 {ctrl, timer, userStopped} — 멈춤 시계는 이 요청에만 묶는다(2bf1696)
    think: localStorage.getItem("think") === "1",
    convs: [],
    tools: null,      // null = 도구 서버 없음(404), [] = 있음
    servers: [],
    stick: true,      // 사용자가 대화 맨 아래를 보고 있는지
    local: false,     // 메인 PC 관리 화면인지(도구 서버 추가·지우기·추가 도구 켜기는 여기서만)
    sendAt: 0,        // 보낸 시각 — 보낸 직후 새어 들어온 누름이 「멈춤」이 되지 않게
    atts: [],         // 3판: 보낼 사진 [{id, dataUrl, b64, bytes}] — 화면에서 긴 변 1600px 로 줄인 것
    vision: null,     // 3판: 지금 모델이 사진을 보는지(서버 /api/model). true 일 때만 사진 버튼이 켜짐
    hands: {},        // 4판: 손 카드 id → 카드(서버가 준 것)
    tasks: {},        // 6판: 끝까지 하기 일 id → 일(목표·단계·멈춤 이유)
    admin: false,     // 5판: 관리 포트(8091) 메인 PC 화면 — 바깥 도구 연결 칸은 여기서만
    conn: null,       // 5판: /api/connectors 결과
  };

  // ---------------- 공통 ----------------
  async function api(method, path, body) {
    const opt = { method, credentials: "same-origin", headers: { "X-Chaseonu": "1" } };
    if (body !== undefined) {
      opt.headers["Content-Type"] = "application/json";
      opt.body = JSON.stringify(body);
    }
    const r = await fetch(path, opt);
    let data = {};
    try { data = await r.json(); } catch (e) { /* 빈 응답 */ }
    if (r.status === 401 && !path.startsWith("/api/login") && !path.startsWith("/api/setup")) {
      boot();
      throw Object.assign(new Error("unauthorized"), { status: 401, data });
    }
    if (!r.ok && r.status !== 202) throw Object.assign(new Error(data.error || "error"), { status: r.status, data });
    return Object.assign(data, { _status: r.status });
  }

  let toastTimer = null;
  function hideToast() { clearTimeout(toastTimer); $("toast").hidden = true; }
  // 알림 자리: 누를 것·쓸 칸을 덮지 않는다.
  //  대화 중 = 떠 있는 입력 칸 바로 위 빈 여백(대화 글 아래 여백 안, 보내기·칩 줄은 안 덮음)
  //  설정 = 보이는 입력 칸·단추·스위치와 안 겹치는 높이를 아래부터 찾음(없으면 지금 쓰는 칸만 피함)
  function placeToast(t) {
    const inApp = !$("app").hidden;
    const inSettings = inApp && !$("settings").hidden;
    const h = t.offsetHeight, H = window.innerHeight;
    const sab = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--sab")) || 0;
    if (inApp && !inSettings) {
      const box = document.querySelector(".glass-box").getBoundingClientRect();
      return Math.max(8, box.top - h - 10);
    }
    const bottomTop = H - sab - 20 - h;
    if (!inSettings) return bottomTop;
    // 5판 REWORK: 설정에서는 머리 줄(「설정」 제목 줄) 높이에 — 그 줄 오른쪽은 비어 있어 글을 덮지 않는다
    const headR = document.querySelector("#settings .panel-head").getBoundingClientRect();
    t.classList.add("in-head");
    const hh = t.offsetHeight;
    if (hh <= headR.height + 6) return Math.max(4, headR.top + (headR.height - hh) / 2);
    t.classList.remove("in-head");
    const minTop = document.querySelector(".tabs").getBoundingClientRect().bottom + 8;
    const fields = [...$("settings").querySelectorAll("input, textarea, button, summary, [role=switch]")]
      .filter((el) => el.getClientRects().length && !el.closest("[hidden]"))
      .map((el) => el.getBoundingClientRect()).filter((r) => r.bottom > minTop && r.top < H);
    const free = (y) => fields.every((r) => y + h <= r.top - 4 || y >= r.bottom + 4);
    for (let y = bottomTop; y >= minTop; y -= 4) if (free(y)) return y;
    const f = document.activeElement && $("settings").contains(document.activeElement) ? document.activeElement.getBoundingClientRect() : null;
    if (f && f.top - h - 8 >= minTop) return f.top - h - 8;
    if (f && f.bottom + 8 + h <= bottomTop + h) return f.bottom + 8;
    return bottomTop;
  }
  function toast(msg) {
    const t = $("toast");
    t.textContent = msg;
    t.classList.remove("on-composer", "in-head");
    t.style.left = t.style.width = t.style.height = "";
    t.style.visibility = "hidden";
    t.hidden = false;
    t.style.top = placeToast(t) + "px";
    t.style.bottom = "auto";
    t.style.visibility = "";
    t.style.animation = "none"; void t.offsetWidth; t.style.animation = "";
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { t.hidden = true; }, 2400);
  }

  // 받침 따라 을/를 (한글이 아니면 숫자·영문 읽는 소리 기준으로 대강)
  function eulReul(word) {
    const ch = String(word || "").trim().slice(-1);
    const c = ch.charCodeAt(0);
    if (c >= 0xAC00 && c <= 0xD7A3) return (c - 0xAC00) % 28 ? "을" : "를";
    if (/[013678]/.test(ch) || /[lmnLMN]/.test(ch)) return "을";
    return "를";
  }
  const p2 = (x) => String(x).padStart(2, "0");
  function dayStart(d) { const x = new Date(d); x.setHours(0, 0, 0, 0); return x.getTime(); }
  function fmtTime(ts) {
    if (!ts) return "";
    const d = new Date(ts * 1000);
    const n = new Date();
    if (d.toDateString() === n.toDateString()) return `오늘 ${p2(d.getHours())}:${p2(d.getMinutes())}`;
    return `${d.getMonth() + 1}월 ${d.getDate()}일 ${p2(d.getHours())}:${p2(d.getMinutes())}`;
  }
  function shortTime(ts) {
    const d = new Date(ts * 1000);
    const today = dayStart(Date.now());
    if (dayStart(d) === today) return `${p2(d.getHours())}:${p2(d.getMinutes())}`;
    if (dayStart(d) === today - 86400000) return `어제 ${p2(d.getHours())}:${p2(d.getMinutes())}`;
    return `${d.getMonth() + 1}월 ${d.getDate()}일`;
  }
  // 날짜 묶음: 오늘 · 어제 · 이번 주(월요일부터) · 이전
  function groupOf(ts) {
    const t = ts * 1000;
    const today = dayStart(Date.now());
    if (t >= today) return "오늘";
    if (t >= today - 86400000) return "어제";
    const now = new Date(today);
    const monday = today - ((now.getDay() + 6) % 7) * 86400000;
    if (t >= monday) return "이번 주";
    return "이전";
  }

  function guessDeviceName() {
    const u = navigator.userAgent;
    if (/iPhone/.test(u)) return "아이폰";
    if (/iPad/.test(u)) return "아이패드";
    if (/Android/.test(u)) return "안드로이드 폰";
    if (/Windows/.test(u)) return "윈도 PC";
    if (/Mac OS X/.test(u)) return "맥";
    return "내 기기";
  }

  function svg(path, cls) {
    const ns = "http://www.w3.org/2000/svg";
    const s = document.createElementNS(ns, "svg");
    s.setAttribute("viewBox", "0 0 24 24");
    s.setAttribute("aria-hidden", "true");
    if (cls) s.setAttribute("class", cls);
    const p = document.createElementNS(ns, "path");
    p.setAttribute("d", path);
    s.append(p);
    return s;
  }
  const ICON = {
    web_search: "M12 3a9 9 0 100 18 9 9 0 000-18zM3 12h18M12 3c2.5 2.6 3.8 5.6 3.8 9s-1.3 6.4-3.8 9c-2.5-2.6-3.8-5.6-3.8-9S9.5 5.6 12 3z",
    comfy_image: "M4 5h16v14H4zM4 15l4.5-4.5 4 4 2.5-2.5L20 17M15.5 9.5h.01",
    files_read: "M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2z",
    method_shelf: "M5 4.5h5a2 2 0 012 2v13a2 2 0 00-2-2H5zM19 4.5h-5a2 2 0 00-2 2v13a2 2 0 012-2h5z",      // 공법 책장(펼친 책)
    memory_shelf: "M3.5 12a8.5 8.5 0 102.6-6.1M3.5 4v4h4M12 7.5V12l3 2",      // 16판 지난 대화 찾기(되감는 시계)
    tool: "M14.7 6.3a4 4 0 00-5.4 5.4L4 17v3h3l5.3-5.3a4 4 0 005.4-5.4l-2.6 2.6-2.4-.6-.6-2.4z",
    check: "M5 12.5l4.5 4.5L19 7.5",
    alert: "M12 8v5M12 16.5h.01M10.3 3.9L2.6 17.5A2 2 0 004.3 20.5h15.4a2 2 0 001.7-3L13.7 3.9a2 2 0 00-3.4 0z",
    chev: "M6 9l6 6 6-6",
    chevR: "M9 6l6 6-6 6",
    copy: "M9 9h10v10H9zM5 15V5h10",
    more: "M5 12h.01M12 12h.01M19 12h.01",
    // 4판 손 도구
    term: "M4 5.5h16a1 1 0 011 1v11a1 1 0 01-1 1H4a1 1 0 01-1-1v-11a1 1 0 011-1zM7 10l3 2.2L7 14.4M12.5 14.5H17",
    file: "M7 3.5h7l4 4V20a.5.5 0 01-.5.5h-10A.5.5 0 016.5 20V4a.5.5 0 01.5-.5zM14 3.5V8h4M9.5 12.5h5M9.5 16h5",
    down: "M12 4v10.5M7.5 10l4.5 4.5 4.5-4.5M5 19.5h14",
    brush: "M14.5 4.5l5 5-7.8 7.8a3 3 0 01-2.1.9H6.5v-3.1a3 3 0 01.9-2.1zM12.5 6.5l5 5M4 20.5h4",
    hand: "M8 12.5V6.8a1.4 1.4 0 012.8 0v4.7M10.8 11V5.4a1.4 1.4 0 012.8 0V11M13.6 11V6.6a1.4 1.4 0 012.8 0v6.6c0 3.7-2.6 6.3-6 6.3-2.2 0-3.6-1-4.8-2.6l-2.2-3a1.4 1.4 0 012.2-1.7L8 14",
    // 5판 바깥 도구
    film: "M4 5.5h16a1 1 0 011 1v11a1 1 0 01-1 1H4a1 1 0 01-1-1v-11a1 1 0 011-1zM8 5.5v13M16 5.5v13M3 9.5h5M3 14.5h5M16 9.5h5M16 14.5h5",
    spark: "M3.5 5.5h17v11h-17zM10 8.5v5l4.2-2.5zM8 20h8",
    wave: "M3 12h2M7 8.5v7M11 5v14M15 8v8M19 10.5v3M21 12h0",
    mail: "M3.5 6.5h17v11h-17zM3.5 7l8.5 6.5L20.5 7",
    cut: "M6.5 8.5a2.5 2.5 0 100-5 2.5 2.5 0 000 5zM6.5 20.5a2.5 2.5 0 100-5 2.5 2.5 0 000 5zM8.6 7.2L20 17.5M8.6 16.8L20 6.5",
    globe: "M3.5 5h17v14h-17zM3.5 9.2h17M6.2 7.1h.01M8.6 7.1h.01M9 13.5l2.2 1.1 1 2.4 2.6-5.6z",      // 9판 크롬 손
    plug: "M9 3.5v4M15 3.5v4M6.5 7.5h11v3.5a5.5 5.5 0 01-11 0zM12 16.5v4",
  };
  const TOOL_LABEL = { web_search: "웹 검색", comfy_image: "그림", comfy_video: "영상 만들기", files_read: "자료", memory_shelf: "지난 대화 찾기", method_shelf: "공법 책장", pc_hands: "PC 손", comfy_hands: "그림 준비 손", model_hands: "모델·엔진 손", browser_hands: "크롬 손", self_hands: "스스로 고치기", my_tools: "직접 만든 도구",
    kling: "클링", topview: "탑뷰", elevenlabs: "ElevenLabs", google: "구글", media_edit: "편집" };
  const TOOL_ICON = { browser_hands: "globe", pc_hands: "hand", comfy_hands: "brush", pc_run: "term", pc_write_file: "file", comfy_setup: "down", comfy_edit: "brush",
    model_hands: "down", brain_model: "down", brain_compare: "down", comfy_install: "down", self_hands: "brush", self_fix: "brush", self_tool: "tool", my_tools: "tool", my_tool: "tool", comfy_video: "film", kling: "film", topview: "spark", elevenlabs: "wave", google: "mail", media_edit: "cut" };
  const toolIcon = (name) => ICON[name] || ICON[TOOL_ICON[name]] || ICON.tool;
  // 기본 도구(웹 검색·그림·자료)는 입력 칸 칩과 설정 맨 앞에, 사용자이 추가한 서버의 도구는 「도구 서버 추가·관리」 안 그 서버 줄 밑에
  const isBuiltinTool = (t) => String(t.server_id || "").startsWith("builtin");
  // 고유명사(ElevenLabs 같은 회사·제품 이름)는 따로 묶어 둔다 — 설정의 「영어 낱말 없음」 검수가 고유명사는 셈하지 않게(data-brand)
  const BRAND_RX = /(ElevenLabs)/;
  // 숫자 묶음(488/500 · 19,990 · 0.5초 · 60 크레딧)은 줄을 넘겨 쪼개지 않게 span.nb 로 묶는다
  const NB_RX = /([0-9][0-9,.]*(?:\/[0-9][0-9,.]*)?(?:\s?(?:크레딧|초|MB|KB|GB|바이트))?(?:\(월 지급분\))?)/;
  // 줄을 넘겨 쪼개면 안 되는 말 덩어리: 「(이번 8 포함)」 · 「새 파일로(원본 그대로)」
  const KEEP_RX = /(\(이번 [0-9][0-9,]*(?:·다른 카드 [0-9][0-9,]*)? 포함\)|새 파일로\(원본 그대로\)(?: · 0원)?|원본 그대로 · 0원)/; // 「· 0원」만 줄 끝에 떨어지지 않게
  function brandNb(el, text) {
    el.textContent = "";
    for (const chunk of String(text).split(KEEP_RX)) {
      if (!chunk) continue;
      if (KEEP_RX.test(chunk)) { const b = document.createElement("span"); b.className = "nb"; b.textContent = chunk; el.append(b); continue; }
      brandNbPart(el, chunk);
    }
    return el;
  }
  function brandNbPart(el, text) {
    for (const part of String(text).split(NB_RX)) {
      if (!part) continue;
      if (NB_RX.test(part) && /^[0-9]/.test(part)) { const b = document.createElement("span"); b.className = "nb"; b.textContent = part; el.append(b); }
      else { const t = document.createElement("span"); brandText(t, part); el.append(...t.childNodes); }
    }
    return el;
  }
  function brandText(el, text) {
    el.textContent = "";
    for (const part of String(text).split(BRAND_RX)) {
      if (!part) continue;
      if (BRAND_RX.test(part)) { const b = document.createElement("span"); b.dataset.brand = ""; b.translate = false; b.textContent = part; el.append(b); }
      else el.append(document.createTextNode(part));
    }
    return el;
  }

  // ---------------- 안전한 마크다운 ----------------
  // 1) 글 전체를 먼저 HTML 이스케이프 2) 정해진 태그만 끼운다 → 모델 답에 든 HTML·스크립트는 글자로만 보인다
  // 3) 짝이 안 맞는 ** · __ · * 표시(스트리밍 중·멈춘 답)는 기호를 지워 깔끔히 보인다
  function esc(s) {
    return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function inline(raw) {
    const parts = esc(raw).split(/(`[^`\n]+`)/g);
    return parts.map((p, i) => {
      if (i % 2 === 1) return "<code>" + p.slice(1, -1) + "</code>";
      return p
        .replace(/\*\*([^*\n]+?)\*\*/g, "<strong>$1</strong>")
        .replace(/__([^_\n]+?)__/g, "<strong>$1</strong>")
        .replace(/(^|[^*\w])\*(?!\s)([^*\n]+?)\*(?!\*)/g, "$1<em>$2</em>")
        .replace(/(^|[^_\w])_(?!\s)([^_\n]+?)_(?!\w)/g, "$1<em>$2</em>")
        // 짝 없는 표시 정리
        .replace(/\*\*+/g, "").replace(/__+/g, "")
        .replace(/(^|\s)\*(?=\S)/g, "$1").replace(/(\S)\*(?=\s|$)/g, "$1")
        .replace(/`+$/g, "");
    }).join("");
  }
  const KO_NOTES = ["일부 문장이 잘려 다시 물어봐 주세요.", "답이 깨져서 나왔습니다. 다시 물어봐 주세요."];      // 10판: 앱이 붙인 끝 안내(ko_only.py NOTE·NOTE_ALL) — 옅은 글씨로
  const METHOD_LINE = /^[「*_]*쓴 공법\s*:\s*[^\n]{1,60}$/;      // 답 끝 「쓴 공법: ○○」 도 작은 흐린 글씨로
  // 결정 39: 답 맨 위의 앱 기록 줄은 차선우 말과 달리 보이게(글은 서버 say_truth.py 가 짓는다)
  const RECORD = /^(PC 에서 돌린 명령: \d+건|받은 파일: \d+개|(실제|그때 본) 목록(\(.+?\))?: (파일 )?\d+개)/;
  function recordLine(p, raw) {                     // 파일 이름의 _ 나 * 가 꾸밈 글자로 사라지지 않게 글자 그대로. 줄은 이름 사이에서만 바뀐다
    const after = (raw.match(/ \(그 뒤 명령 \d+건을 더 돌려 지금과 다를 수 있음\)$/) || [""])[0];      // 목록을 본 뒤 더 돌렸다는 말은 이름과 따로
    raw = raw.slice(0, raw.length - after.length);
    const list = /^(실제|그때 본) 목록/.test(raw), head = list ? raw.match(RECORD)[0] : raw;
    const bits = list ? raw.slice(head.length).trim().split(" · ").filter(Boolean) : [];
    if (bits.length && /^폴더 \d+개/.test(bits[0])) { const m = bits[0].match(/^폴더 \d+개/)[0]; p.append(head + " · " + m); bits[0] = bits[0].slice(m.length).trim(); }
    else p.append(head);
    const show = bits.filter(Boolean);
    show.forEach((x, i) => p.append(" ", Object.assign(document.createElement("span"), { className: "rec-name", textContent: x.replace(/ 외 (\d+개)$/, " 외\u00a0$1") + (i < show.length - 1 ? " ·" : "") })));
    if (after) p.append(Object.assign(document.createElement("span"), { className: "rec-after", textContent: after }));
    p.classList.add("rec-line");
    return p;
  }
  function recordLines(body, src) {
    const raw = String(src || "").split("\n\n");
    for (const [i, p] of [...body.children].entries()) {
      if (!RECORD.test(raw[i] || "") || !RECORD.test(p.textContent)) break;      // 맨 위에 잇달아 있는 것만
      p.textContent = "";
      recordLine(p, raw[i]);
    }
  }
  function pcZero(wrap) {                          // 결정 40: 돌린 것이 없으면 모든 답의 이름 줄에 작은 글씨로(서버가 기록을 보고 알려 준 답에만)
    const h = wrap.querySelector(".bot-head");      // 이름 줄 옆이라 답의 높이가 늘지 않는다(그림이 화면 밖으로 밀리지 않게)
    if (h && !h.querySelector(".rec-zero")) h.append(Object.assign(document.createElement("span"), { className: "rec-zero", textContent: "PC 에서 돌린 명령: 0건" }));
    return wrap;
  }
  function md(src) {
    const lines = String(src || "").replace(/\r\n?/g, "\n").split("\n");
    const out = [];
    let para = [];
    let list = null; // {type, items}
    const flushPara = () => {
      if (para.length) out.push((para.length === 1 && KO_NOTES.includes(para[0].trim()) ? '<p class="ko-note">' : "<p>") + para.map(inline).join("<br>") + "</p>");
      para = [];
    };
    const flushList = () => {
      if (list) out.push(`<${list.type}>` + list.items.map((x) => "<li>" + inline(x) + "</li>").join("") + `</${list.type}>`);
      list = null;
    };
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      const fence = line.match(/^\s*```\s*([\w+#.-]{0,20})/);
      if (fence) {
        flushPara(); flushList();
        const lang = fence[1] ? esc(fence[1]) : "코드";
        const code = [];
        i++;
        while (i < lines.length && !/^\s*```/.test(lines[i])) { code.push(lines[i]); i++; }
        out.push('<div class="codeblock"><div class="code-head"><span class="code-lang">' + lang +
          '</span><button class="code-copy" type="button">복사</button></div><pre><code>' +
          esc(code.join("\n")) + "</code></pre></div>");
        continue;
      }
      let m;
      if ((m = line.match(/^\s*[-*+]\s+(.*)$/))) {
        flushPara();
        if (!list || list.type !== "ul") { flushList(); list = { type: "ul", items: [] }; }
        list.items.push(m[1]);
        continue;
      }
      if ((m = line.match(/^\s*\d+[.)]\s+(.*)$/))) {
        flushPara();
        if (!list || list.type !== "ol") { flushList(); list = { type: "ol", items: [] }; }
        list.items.push(m[1]);
        continue;
      }
      if ((m = line.match(/^(#{1,4})\s+(.*)$/))) {
        flushPara(); flushList();
        out.push((m[1].length <= 2 ? "<h3>" : "<h4>") + inline(m[2]) + (m[1].length <= 2 ? "</h3>" : "</h4>"));
        continue;
      }
      if ((m = line.match(/^\s*>\s?(.*)$/))) {
        flushPara(); flushList();
        out.push("<blockquote>" + inline(m[1]) + "</blockquote>");
        continue;
      }
      // 9판: 「찾은 결과는 표 그대로」 — | 칸 | 칸 | 다음 줄이 |---|---| 이면 표로
      if (/^\s*\|.*\|\s*$/.test(line) && /^\s*\|(\s*:?-{2,}:?\s*\|)+\s*$/.test(lines[i + 1] || "")) {
        flushPara(); flushList();
        const cells = (t) => t.trim().replace(/^\||\|$/g, "").split("|").map((x) => inline(x.trim()));
        const head = cells(line), rows = [];
        i += 2;
        while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) { rows.push(cells(lines[i])); i++; }
        i--;
        out.push('<div class="md-table"><table><thead><tr>' + head.map((x) => "<th>" + x + "</th>").join("") + "</tr></thead><tbody>" +
          rows.map((r) => "<tr>" + head.map((_h, k) => "<td>" + (r[k] || "") + "</td>").join("") + "</tr>").join("") + "</tbody></table></div>");
        continue;
      }
      if (!line.trim()) { flushPara(); flushList(); continue; }
      flushList();
      if (METHOD_LINE.test(line.trim())) { flushPara(); out.push('<p class="ko-note">' + inline(line.trim()) + "</p>"); continue; }
      para.push(line);
    }
    flushPara(); flushList();
    return out.join("");
  }

  // 새로 붙은 글자에 「잉크 마름」 등장을 입힌다. ranges = [{from, to, t}] (글자 위치, 시작 시각)
  const INK_MS = 640;
  function applyInk(root, ranges, now) {
    const live = ranges.filter((r) => now - r.t < INK_MS);
    if (!live.length || reduceMotion) return;
    const tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const nodes = [];
    let n;
    while ((n = tw.nextNode())) nodes.push(n);
    let pos = 0;
    for (const node of nodes) {
      const s = pos, e = pos + node.data.length;
      pos = e;
      if (node.parentElement && node.parentElement.closest(".code-head")) continue;
      const segs = live.filter((r) => r.from < e && r.to > s).sort((a, b) => a.from - b.from);
      if (!segs.length) continue;
      const frag = document.createDocumentFragment();
      let cur = s;
      for (const r of segs) {
        const a = Math.max(r.from, cur), b = Math.min(r.to, e);
        if (a > cur) frag.append(node.data.slice(cur - s, a - s));
        if (b > a) {
          const sp = document.createElement("span");
          sp.className = "ink";
          sp.textContent = node.data.slice(a - s, b - s);
          sp.style.animationDelay = -(now - r.t) + "ms";
          frag.append(sp);
          cur = b;
        }
      }
      if (cur < e) frag.append(node.data.slice(cur - s));
      node.replaceWith(frag);
    }
  }

  // ---------------- 시트(아래에서 올라오는 확인·입력 칸) ----------------
  let sheetDone = null;
  let sheetGen = 0, sheetHideTimer = null, sheetOpenedAt = 0;
  function sheet({ title, text, input, value, placeholder, actions }) {
    return new Promise((resolve) => {
      if (sheetDone) sheetDone(null);
      $("sheetTitle").textContent = title || "";
      $("sheetText").textContent = text || "";
      const inp = $("sheetInput");
      inp.hidden = !input;
      inp.value = value || "";
      inp.placeholder = placeholder || "";
      const box = $("sheetActions");
      box.textContent = "";
      for (const a of actions) {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "sheet-btn" + (a.kind ? " " + a.kind : "") + (a.gapBefore ? " gap-before" : "");
        b.textContent = a.label;
        b.addEventListener("click", () => finish(a.key));
        box.append(b);
      }
      const sh = $("sheet");
      const gen = ++sheetGen;
      clearTimeout(sheetHideTimer);
      sh.classList.remove("closing");
      sh.hidden = false;
      $("sheetScrim").hidden = false;
      sheetOpenedAt = performance.now();
      const primary = actions.find((a) => a.kind === "primary" || a.kind === "danger");
      inp.onkeydown = (e) => { if (e.key === "Enter" && !e.isComposing && primary) { e.preventDefault(); finish(primary.key); } };
      if (input) setTimeout(() => { inp.focus(); inp.select(); }, 60);
      else setTimeout(() => box.querySelector("button") && box.querySelector("button").focus({ preventScroll: true }), 60);
      function finish(key) {
        sheetDone = null;
        const v = inp.value;
        sh.classList.add("closing");
        $("sheetScrim").hidden = true;
        sheetHideTimer = setTimeout(() => {
          if (gen !== sheetGen) return; // 그사이 다른 시트가 열렸으면 손대지 않음
          sh.hidden = true; sh.classList.remove("closing");
          KEYS.cursor();
        }, reduceMotion ? 0 : 200);
        resolve(key === null ? null : { key, value: v });
      }
      sheetDone = finish;
    });
  }
  $("sheetScrim").addEventListener("click", () => {
    if (performance.now() - sheetOpenedAt < 350) return; // 열린 직후 손 떼며 생긴 클릭은 무시
    if (sheetDone) sheetDone(null);
  });
  // 길게 누르기로 시트를 연 뒤, 손을 뗄 때 생기는 클릭 하나를 먹는다(덮개에 떨어져 바로 닫히지 않게)
  function swallowReleaseClick() {
    const kill = (e) => { e.stopPropagation(); e.preventDefault(); };
    const onUp = () => {
      document.removeEventListener("pointerup", onUp, true);
      document.removeEventListener("touchend", onUp, true);
      document.addEventListener("click", kill, true);
      setTimeout(() => document.removeEventListener("click", kill, true), 450);
    };
    document.addEventListener("pointerup", onUp, true);
    document.addEventListener("touchend", onUp, true);
  }
  async function confirmSheet(title, text, okLabel, danger) {
    const r = await sheet({ title, text, actions: [
      { key: "ok", label: okLabel, kind: danger ? "danger" : "primary" },
      { key: "no", label: "그만두기", gapBefore: !!danger },
    ] });
    return !!(r && r.key === "ok");
  }
  async function promptSheet(title, value, placeholder) {
    const r = await sheet({ title, input: true, value, placeholder, actions: [
      { key: "ok", label: "저장", kind: "primary" },
      { key: "no", label: "그만두기" },
    ] });
    if (!r || r.key !== "ok") return null;
    const v = r.value.trim();
    return v || null;
  }

  // ---------------- 그림 크게 보기 ----------------
  function openViewer(src) {
    $("viewerImg").src = src;
    $("viewer").hidden = false;
    $("viewerClose").focus({ preventScroll: true });
  }
  function closeViewer() { $("viewer").hidden = true; $("viewerImg").removeAttribute("src"); KEYS.cursor(); }
  // 그림이 실제로 그려진 칸 안을 누르면 그대로, 그 밖 검은 곳을 누르면 닫힘(그림은 화면에 맞춰 contain)
  function onPicture(img, e) {
    const r = img.getBoundingClientRect(), nw = img.naturalWidth, nh = img.naturalHeight;
    if (!nw || !nh) return false;
    const s = Math.min(r.width / nw, r.height / nh), w = nw * s, h = nh * s;
    const x = r.left + (r.width - w) / 2, y = r.top + (r.height - h) / 2;
    return e.clientX >= x && e.clientX <= x + w && e.clientY >= y && e.clientY <= y + h;
  }
  $("viewer").addEventListener("click", (e) => { if (e.target.id === "viewerImg" && onPicture(e.target, e)) return; closeViewer(); });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (!$("viewer").hidden) closeViewer();
    else if (sheetDone) sheetDone(null);
    else if ($("drawer").classList.contains("open")) closeMenu();
    else if (!$("settings").hidden) closeSettings();
    // 15판: 열린 것이 없으면 Esc = 지금 답 멈춤(「멈춤」 단추와 같은 길). 누르고 있어 되풀이된 Esc 와 한글 조합을 지우는 Esc 는 아니다
    else if (e.repeat || e.isComposing || e.keyCode === 229 || $("app").hidden) return;
    else if (S.streaming) stop();
    else if (document.activeElement && document.activeElement.closest(".hand")) $("input").focus({ preventScroll: true });
  });

  // ---------------- 잠금 화면 ----------------
  function hello() {
    const h = new Date().getHours();
    if (h >= 5 && h < 11) return "좋은 아침입니다, 본부장님";
    if (h >= 11 && h < 18) return "본부장님, 오늘도 곁에 있겠습니다";
    if (h >= 18 && h < 23) return "오늘 하루도 수고 많으셨습니다";
    return "늦은 시간에도 곁에 있겠습니다";
  }
  // ---------------- 앱 여는 장면(5판, 모양은 app.css 「앱 여는 장면」) ----------------
  // 긴 판 = 홈 화면 앱으로 그날 처음 열 때(장면 1.26초 + 넘김 약 0.51초). 짧은 판 = 같은 날 두 번째부터·브라우저 탭(0.28초 + 넘김 약 0.32초).
  // 장면이 도는 동안에도 상태·대화 불러오기는 뒤에서 그대로 진행되고, 둘 다 끝난 때 넘어간다(장면이 로딩을 늦추지 않음).
  // 넘김: ① 이름·인사·빛 원을 먼저 지우고 ② 얼굴 원을 다음 화면(채팅 빈 화면·머리줄·잠금 화면)의 얼굴 자리로
  // 날려 붙인 뒤 ③ 장면 바탕을 걷는다. 장면 바탕이 불투명한 동안에는 뒤 화면이 보이지 않으므로, 얼굴이 두 자리에 동시에
  // 보이거나 인사가 채팅 글과 겹치는 순간이 없다. 얼굴 자리를 못 찾으면 예전처럼 페이드 + 살짝 줌.
  // 화면을 누르면 바로 넘김(불러오기가 아직이면 마지막 장면으로 건너뛰고 끝나는 즉시 넘김).
  // 시험·검수용 길: ?nosplash=1 (장면 없이 바로) · ?splash=full / ?splash=short (판 고정, 날짜 기록 안 함).
  const intro = (() => {
    const q = new URLSearchParams(location.search);
    const today = (() => { const d = new Date(); return `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`; })();
    const standalone = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
    let seen = null;
    try { seen = localStorage.getItem("introDay"); } catch (e) { /* 저장소 막힘 — 긴 판 */ }
    let mode = q.get("nosplash") === "1" ? "none" : (q.get("splash") === "full" || q.get("splash") === "short") ? q.get("splash")
      : (standalone && seen !== today) ? "full" : "short";
    if (mode === "full" && !q.get("splash")) { try { localStorage.setItem("introDay", today); } catch (e) { /* 다음에도 긴 판이면 그만 */ } }
    const minMs = mode === "none" ? 0 : reduceMotion ? 600 : mode === "full" ? 1260 : 280;
    const sp = $("splash");
    if (sp && mode === "short") sp.classList.add("is-short");
    if (sp && mode === "none") sp.hidden = true;
    return { mode, until: performance.now() + minMs, wanted: false, timer: null };
  })();
  // 다음 화면에서 지금 보이는 얼굴(넘김 때 장면 얼굴이 날아가 붙을 자리)
  function introTarget() {
    const sels = !$("app").hidden ? ["#empty .empty-face .face", ".top-who .face"] : !$("gate").hidden ? [".gate-face .face"] : [];
    for (const sel of sels) {
      const el = document.querySelector(sel);
      if (!el || !el.offsetWidth) continue;
      const r = el.getBoundingClientRect();
      if (r.width > 0 && r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth) return r;
    }
    return null;
  }
  function finishSplash() {
    const sp = $("splash");
    if (!sp || sp.hidden || sp.classList.contains("out")) return;
    sp.classList.add("out");
    const done = () => { sp.hidden = true; };
    if (reduceMotion) return done();
    const face = sp.querySelector(".splash-face");
    // 뒤 화면의 들어오는 애니(빈 화면 올라오기 등)는 장면 뒤에서 이미 돌았으므로 끝 자리로 맞춘 뒤 얼굴 자리를 잰다
    const host = !$("app").hidden ? $("app") : $("gate");
    if (host && host.getAnimations) host.getAnimations({ subtree: true }).forEach((a) => {
      try { if (isFinite(a.effect.getComputedTiming().endTime)) a.finish(); } catch (e) { /* 무시 */ }
    });
    const to = introTarget();
    if (!face || !to || !sp.animate) {   // 얼굴 자리를 못 찾음 → 페이드 + 살짝 줌(app.css .splash.out)
      sp.classList.add("plain");
      return setTimeout(done, 260);
    }
    const full = intro.mode === "full" && !intro.tapped;   // 눌러서 넘기면 짧은 넘김
    const tFade = full ? 140 : 110, tFly = full ? 300 : 200, tOut = full ? 140 : 120;
    const fr = face.getBoundingClientRect();
    const dx = (to.left + to.width / 2) - (fr.left + fr.width / 2), dy = (to.top + to.height / 2) - (fr.top + fr.height / 2);
    const k = to.width / fr.width;
    const ease = "cubic-bezier(.55, 0, .2, 1)";
    sp.querySelectorAll(".intro-name, .intro-hello, .intro-ring, .intro-logo").forEach((el) =>
      el.animate([{ opacity: getComputedStyle(el).opacity }, { opacity: 0 }], { duration: tFade, easing: "ease-out", fill: "forwards" }));
    sp.classList.add("leaving"); // 빛 번짐(::before)도 같이 지움
    face.animate([{ transform: "none" }, { transform: `translate(${dx}px, ${dy}px) scale(${k})`, boxShadow: "0 0 0 1px rgba(255, 255, 255, 0.16)" }],
      { duration: tFly, delay: tFade * 0.5, easing: ease, fill: "forwards" });
    const out = sp.animate([{ opacity: 1 }, { opacity: 0 }], { duration: tOut, delay: tFade * 0.5 + tFly, easing: "linear", fill: "forwards" });
    out.onfinish = done;
    setTimeout(done, 2500); // 혹시 onfinish 가 안 와도
  }
  function hideSplash() {
    intro.wanted = true;
    clearTimeout(intro.timer);
    const left = intro.until - performance.now();
    if (left > 0) intro.timer = setTimeout(finishSplash, left);
    else finishSplash();
  }
  if ($("splash")) $("splash").addEventListener("pointerdown", () => {
    const sp = $("splash");
    sp.getAnimations({ subtree: true }).forEach((a) => { try { a.finish(); } catch (e) { /* 무한 애니 없음 */ } });
    intro.until = 0;
    intro.tapped = true;
    if (intro.wanted) hideSplash();
  });
  let waitTimer = null;
  function showGate(mode, st) {
    $("app").hidden = true;
    $("gate").hidden = false;
    hideSplash();
    $("gateHello").textContent = mode === "setup" ? "처음 오셨네요, 본부장님" : hello();
    const setupHere = mode === "setup" && !(st && st.setup_local_only && !st.local);
    $("setupForm").hidden = !setupHere;
    $("setupElsewhere").hidden = !(mode === "setup" && !setupHere);
    if (st && st.admin_port) $("setupElsewhere").querySelector("b").textContent = `127.0.0.1:${st.admin_port}`;
    $("loginForm").hidden = mode !== "login";
    $("waitBox").hidden = mode !== "wait";
    $("gateMsg").textContent = "";
    clearInterval(waitTimer);
    if (mode === "setup") {
      $("setupName").value = $("setupName").value || guessDeviceName();
    }
    if (mode === "login") {
      $("loginName").value = $("loginName").value || guessDeviceName();
      const known = !!(st && st.device_status !== "unknown");
      $("loginName").hidden = known;
      $("loginNameHint").hidden = known;
      if (st && st.locked_until) lockMsg(st.locked_until);
    }
    if (mode === "wait") {
      $("waitCode").textContent = (st && st.device_code) || "----";
      waitTimer = setInterval(async () => {
        try {
          const s = await (await fetch("/api/state", { credentials: "same-origin" })).json();
          if (s.logged_in) { clearInterval(waitTimer); boot(); }
          else if (!s.waiting_approval) { clearInterval(waitTimer); boot(); }
        } catch (e) { /* 잠시 뒤 다시 */ }
      }, 3000);
    }
  }
  function lockMsg(until) {
    const min = Math.max(1, Math.ceil((until * 1000 - Date.now()) / 60000));
    $("gateMsg").textContent = `여러 번 틀려 잠겼습니다. 약 ${min}분 뒤 다시 해 주세요.`;
  }

  $("setupForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const a = $("setupPw").value, b = $("setupPw2").value;
    if (a.length < 8) { $("gateMsg").textContent = "비밀번호는 8자 이상으로 정해 주세요."; return; }
    if (a !== b) { $("gateMsg").textContent = "두 비밀번호가 다릅니다."; $("setupPw2").value = ""; $("setupPw2").focus(); return; }
    try {
      await api("POST", "/api/setup", { password: a, device_name: $("setupName").value });
      $("setupPw").value = $("setupPw2").value = "";
      boot();
    } catch (err) {
      $("gateMsg").textContent = err.data && err.data.error === "setup_local_only"
        ? "첫 비밀번호는 메인 PC 관리 화면에서 정해 주세요." : "설정하지 못했습니다. 다시 해 주세요.";
    }
  });

  $("loginForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const r = await api("POST", "/api/login", { password: $("loginPw").value, device_name: $("loginName").value });
      $("loginPw").value = "";
      if (r.device_status === "pending") showGate("wait", { device_code: r.device_code });
      else boot();
    } catch (err) {
      $("loginPw").value = "";
      const d = err.data || {};
      if (d.error === "locked") lockMsg(d.locked_until);
      else if (d.error === "wrong_password") $("gateMsg").textContent = `비밀번호가 다릅니다. (${d.remaining}번 더 틀리면 15분 잠김)`;
      else if (err.status) $("gateMsg").textContent = "들어가지 못했습니다. 다시 해 주세요.";
      else $("gateMsg").textContent = "서버에 닿지 않습니다. 잠시 뒤 다시 해 주세요.";
    }
  });

  // ---------------- 시작 ----------------
  async function boot() {
    let st;
    try {
      st = await (await fetch("/api/state", { credentials: "same-origin" })).json();
    } catch (e) {
      $("gate").hidden = false;
      hideSplash();
      $("gateMsg").textContent = "서버에 닿지 않습니다. 잠시 뒤 다시 열어 주세요.";
      return;
    }
    if (!st.setup_done) return showGate("setup", st);
    if (st.waiting_approval) return showGate("wait", st);
    if (!st.logged_in) return showGate("login", st);
    S.local = !!st.local;
    S.admin = !!st.admin_here;
    $("gate").hidden = true;
    $("app").hidden = false;
    renderThink();
    fitComposer();
    await Promise.all([refreshConvs(), loadTools(), loadModel()]);
    startUseWatch();
    startBand();
    const kept = takeDraft();
    const last = kept ? Number(kept.conv || 0) : Number(localStorage.getItem("conv") || 0);
    if (last && S.convs.some((c) => c.id === last)) {
      await openConv(last);
      for (let i = 0; kept && kept.text && S.convId !== last && i < 4; i++) { await new Promise((r) => setTimeout(r, 1000)); await openConv(last); }      // 쓰시던 글이 다른 대화로 가지 않게
    } else newChat(true);
    if (kept) putDraft(kept);
    hideSplash();
    KEYS.cursor(true);
    connectReturn();
  }

  // 5판: 로그인 화면에서 돌아옴(/#connect=<이름>:<결과>) → 한 줄 알림 + 설정 열기. 주소의 표시는 바로 지운다.
  const CONN_NAME = { kling: "클링", topview: "탑뷰", elevenlabs: "ElevenLabs", dropshot: "드롭샷", google: "구글" };
  const CONN_ERR = {
    company_account: "회사 계정은 연결할 수 없습니다 — 본부장 개인 구글로 다시 연결해 주세요",
    denied: "로그인 화면에서 허용하지 않아 연결하지 않았습니다",
    bad_state: "로그인 시간이 지났습니다 — 연결 버튼을 다시 눌러 주세요",
    no_email: "구글 계정 메일을 확인하지 못해 연결하지 않았습니다",
    token_refused: "로그인 마무리가 거절됐습니다 — 다시 눌러 주세요",
    unreachable: "로그인 서버에 닿지 않습니다",
  };
  async function connectReturn() {
    const m = /^#connect=([a-z]+):([a-z_]+)$/.exec(location.hash || "");
    if (!m) return;
    history.replaceState(null, "", location.pathname);
    const nm = CONN_NAME[m[1]] || "바깥 도구";
    if (S.admin) await openSettings().catch(() => {});   // 설정을 먼저 열고(열 때 알림을 지우므로) 그다음 한 줄 알림
    toast(m[2] === "ok" ? `${nm} 연결됐습니다` : (CONN_ERR[m[2]] || `${nm} 연결하지 못했습니다`));
  }

  // ---------------- 생각하기 ----------------
  function renderThink() {
    $("btnThink").setAttribute("aria-pressed", S.think ? "true" : "false");
    $("btnThink").querySelector(".pill-text").textContent = S.think ? "생각 켬" : "생각 끔";
    $("menuThinkState").textContent = S.think ? "켬" : "끔";
    $("menuThinkState").classList.toggle("on", S.think);
  }
  function toggleThink() {
    S.think = !S.think;
    localStorage.setItem("think", S.think ? "1" : "0");
    renderThink();
    toast(S.think ? "생각하기 켬 · 답이 조금 느려집니다" : "생각하기 끔 · 빠르게 답합니다");
  }
  $("btnThink").addEventListener("click", toggleThink);
  $("menuThink").addEventListener("click", toggleThink);

  // ---------------- 도구 칩(입력 칸) ----------------
  let toolsAgain = null, toolsTry = 0;
  async function loadTools() {
    try {
      const r = await api("GET", "/api/tools");
      S.tools = Array.isArray(r.tools) ? r.tools : [];
      S.servers = Array.isArray(r.servers) ? r.servers : [];
      S.slots = r.slots || S.slots || null;      // 결정 55: 못 받아도 칸은 그대로 두고 다시 읽는다(조용히 숨기지 않는다)
      S.limitMax = Number(r.limit_max) > 0 ? Number(r.limit_max) : null; // 상한 최대(횟수) — 서버가 알려 준 값만 씀
    } catch (e) {
      if (e.status === 404) { S.tools = null; S.servers = []; }      // 도구가 없는 서버. 잠깐 못 읽은 것이면 보시던 칸을 그대로 둔다
    }
    renderToolChips();
    clearTimeout(toolsAgain);
    if (S.tools && S.slots) toolsTry = 0;
    else if (toolsTry < 8) toolsAgain = setTimeout(loadTools, Math.min(30000, 2000 * 2 ** toolsTry++));
  }
  function renderToolChips() {
    const box = $("toolChips");
    box.textContent = "";
    const list = (S.tools || []).filter((t) => isBuiltinTool(t) && !t.hand && !t.v5 && !["memory_shelf", "method_shelf"].includes(t.name));   // 지난 대화 찾기·공법 책장도 설정에서만 · 손 도구·5판 바깥 도구는 설정에서만 켜고 끔
    for (const t of list) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "tool-toggle";
      b.dataset.tool = t.name;
      const draw = t.name === "comfy_image";   // 5판 그림 정직 ②: 「그림」 칩 = 이번에 보내는 말은 반드시 그림으로(모델 판단 없이)
      b.setAttribute("aria-pressed", (draw ? !!S.drawMode && t.enabled : t.enabled) ? "true" : "false");
      const label = t.name === "comfy_video" ? "영상" : t.label || TOOL_LABEL[t.name] || t.name;      // 12판: 393 에서 칩 네 개가 다 보이게 짧게(설정에는 「영상 만들기」)
      b.title = label + (t.enabled ? " 켜짐" : " 꺼짐");
      // 그림 칩은 「도구 켜짐」이 아니라 「보내는 말마다 그림」 모드 — 켜지면 청록 칩 + 입력창 안내 글로 늘 보이게
      if (draw) {
        const on = !!S.drawMode && t.enabled;
        b.classList.toggle("is-mode", on);
        b.title = on ? "그림 모드 켜짐 — 보내는 말마다 그림을 그립니다(누르면 끔)" : "그림 모드 꺼짐 — 누르면 보내는 말마다 그림을 그립니다";
      }
      const inn = document.createElement("span");
      inn.className = "in";
      const tx = document.createElement("span");
      tx.textContent = label;
      inn.append(svg(toolIcon(t.name)), tx);
      b.append(inn);
      b.addEventListener("click", () => {
        if (!draw) return setTool(t.name, !t.enabled);
        S.drawMode = !S.drawMode;
        toast(S.drawMode ? "그림 켬 — 보내는 말마다 그림을 그립니다" : "그림 끔");
        if (S.drawMode && !t.enabled) setTool(t.name, true); else renderToolChips();
      });
      box.append(b);
      const k = { comfy_image: "image", comfy_video: "video" }[t.name];
      if (k) box.append(slotChip(k));
    }
    // 결정 55: 그림 모델 · 영상 모델 두 칸은 도구 목록이나 고르신 값을 못 읽었어도 언제나 있다
    for (const k of ["image", "video"]) if (!box.querySelector(`[data-slot="${k}"]`)) box.append(slotChip(k));
    box.hidden = false;
    requestAnimationFrame(() => box.classList.toggle("more", box.scrollWidth > box.clientWidth + 2));
    drawModeMark(list.some((t) => t.name === "comfy_image" && t.enabled) && !!S.drawMode);
  }
  // ---------------- 결정 46 「그림 모델 · 영상 모델」 고르는 칸 ----------------
  const SLOT_KO = { image: "그림 모델", video: "영상 모델" };
  const slotSay = (ok) => ok === true ? "됨" : ok === false ? "안 됨" : "확인 전";
  function slotChip(kind) {
    const now = (S.slots && S.slots[kind]) || {}, b = document.createElement("button");
    b.type = "button"; b.className = "tool-toggle slot-chip"; b.dataset.slot = kind;
    b.setAttribute("aria-haspopup", "dialog");
    b.setAttribute("aria-label", `${SLOT_KO[kind]} 고르기, 지금 ${now.label || "알아서"}`);
    b.title = `${SLOT_KO[kind]}: ${now.label || "알아서"}`;
    const inn = document.createElement("span"); inn.className = "in";
    const nm = document.createElement("span"); nm.append(kind === "video" ? "영상" : "그림", Object.assign(document.createElement("i"), { textContent: " 모델" })); inn.append(nm);
    if (now.label) b.classList.add("is-set");
    inn.append(Object.assign(document.createElement("small"), { textContent: now.label || "알아서" }));
    if (now.pick) {      // 결정 56: 고르신 모델로 지금 그릴 수 있나
      const m = slotSay(now.ok), lamp = Object.assign(document.createElement("em"), { className: "slot-lamp" });      // 좁은 칸에는 점 하나, 말은 읽어 주는 이름에
      lamp.setAttribute("aria-hidden", "true"); inn.append(lamp);
      b.classList.toggle("no-go", now.ok === false); b.classList.toggle("not-yet", m === "확인 전"); b.title += ` (${m})`; b.setAttribute("aria-label", b.getAttribute("aria-label") + `, ${m}`);
      if (now.ok === "look") slotLook(kind);
    }
    b.append(inn);
    b.addEventListener("click", () => { if (!S.tools || !S.slots) { toolsTry = 0; loadTools(); } openSlots(kind); });
    return b;
  }
  // 고르신 것을 아직 안 본 채 창이 열렸으면 한 번 본다. 받는 중이면 다 받을 때까지 스스로 다시 본다
  const slotWait = {};
  function slotLook(kind, ms = 0) {
    if (slotWait[kind]) { if (ms) return; clearTimeout(slotWait[kind]); }
    slotWait[kind] = setTimeout(async () => {
      let r = null;
      try { r = await api("GET", `/api/model-slot/${kind}`); } catch (e) { r = null; }
      slotWait[kind] = 0;
      if (r) slotSeen(kind, r);
    }, ms);
  }
  function slotSeen(kind, r) {
    const st = r.state || {};
    const was = (S.slots && S.slots[kind]) || {};
    if (was.pick && was.pick === r.pick && was.ok === false && st.ok === true && slotKind !== kind) toast(`${r.pick_label}: 이제 ${kind === "video" ? "뽑을" : "그릴"} 수 있습니다`);
    S.slots = S.slots || {}; S.slots[kind] = { pick: r.pick, label: r.pick_label, ok: r.pick ? st.ok === undefined ? null : st.ok : "" };
    renderToolChips();
    if (slotKind === kind && slotDraw) slotDraw(r);
    for (const [b, x] of slotBtns) {      // 누르신 「받기」 는 다 받거나 멈출 때까지 받는 중으로 남는다
      if (!b.isConnected) { slotBtns.delete(b); continue; }
      if (x.kind !== kind || x.key && x.key !== r.pick) continue;
      if (st.getting) { b.disabled = true; b.textContent = slotGoing(st); } else { slotBtns.delete(b); b.disabled = st.ok === true; b.textContent = st.ok === true ? "받았습니다" : x.was; }
    }
    if (st.getting) slotLook(kind, 3000);
  }
  const slotBtns = new Map();
  const slotGoing = (st) => st.wait && S.confirmOn ? "받기 카드에서 눌러 주세요" : (st.shared ? "같이 쓰는 파일을 받는 중입니다" : "받는 중입니다") + (st.progress ? " " + st.progress : "");      // 카드를 꺼 두셨으면 앱이 곧바로 시작한다
  async function slotGet(kind, key, btn) {
    if (S.streaming) return toast("답이 끝난 뒤 눌러 주세요");
    const was = btn.textContent; btn.disabled = true; btn.textContent = "확인하는 중";
    try {
      if (!S.convId) { const c = await api("POST", "/api/conversations", {}); await openConv(c.id); refreshConvs().catch(() => {}); }
      const r = await api("POST", `/api/conversations/${S.convId}/model-slot/${kind}`, { key });
      Object.assign(S.hands, r.hands);
      if (r.msg) appendMsgRow(r.msg); else toast(r.text);
      for (const id of Object.keys(r.hands)) if (S.hands[id].status === "running") pollHand(+id);
      bandPoll(); slotLook(kind);
      if (Object.keys(r.hands).length) { btn.textContent = slotGoing({ wait: Object.values(r.hands)[0].status === "pending" }); slotBtns.set(btn, { kind, key, was }); return; }      // 다시 「받기」 로 돌아오지 않는다
    } catch (e) { if (e.status !== 401) toast("받기 전 확인을 하지 못했습니다"); }
    btn.disabled = false; btn.textContent = was;
  }
  let slotKind = "", slotDraw = null;
  function closeSlots() {
    const d = $("slotBox"); if (!d) return;
    d.remove(); slotKind = ""; slotDraw = null;
    const c = document.querySelector(`.slot-chip[data-slot="${d.dataset.slot}"]`); if (c) c.focus({ preventScroll: true });
  }
  async function openSlots(kind) {
    if ($("slotBox")) $("slotBox").remove();
    slotKind = kind;
    const el = (n, c, t) => Object.assign(document.createElement(n), c ? { className: c } : {}, t != null ? { textContent: t } : {});
    const d = el("div", "slot-wrap"); d.id = "slotBox"; d.dataset.slot = kind;
    const box = el("section", "slot-box"); box.setAttribute("role", "dialog"); box.setAttribute("aria-modal", "true"); box.setAttribute("aria-label", SLOT_KO[kind]);
    const head = el("div", "slot-head"), x = el("button", "icon-btn"), list = el("div", "slot-list");
    x.type = "button"; x.setAttribute("aria-label", "닫기"); x.append(svg("M6 6l12 12M18 6L6 18")); x.addEventListener("click", closeSlots);
    head.append(el("h2", "slot-title", SLOT_KO[kind]), x);
    list.setAttribute("role", "radiogroup"); list.setAttribute("aria-label", SLOT_KO[kind]);
    list.append(el("p", "slot-note", "모델 폴더를 보는 중입니다"));
    box.append(head, list); d.append(box); document.body.append(d);
    d.addEventListener("click", (e) => { if (e.target === d) closeSlots(); });
    d.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeSlots(); return; }
      if (e.key !== "Tab") return;                       // 열려 있는 동안은 이 칸 안에서만
      const f = [...box.querySelectorAll("button")], a = document.activeElement;
      if (e.shiftKey && a === f[0]) { e.preventDefault(); f[f.length - 1].focus(); } else if (!e.shiftKey && a === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
    });
    x.focus({ preventScroll: true });
    const save = async (body) =>      // 고른 줄이 바로 초록으로 바뀐다 — 알림을 띄우면 그 줄을 덮는다
      {
      try { slotSeen(kind, await api("PUT", `/api/model-slot/${kind}`, body)); return true; }
      catch (e) { if (e.status !== 401) toast("바꾸지 못했습니다. 다시 눌러 주세요"); return false; }
    };
    slotDraw = draw;
    function draw(r) {
      if (slotKind !== kind || !d.isConnected) return;
      const at = list.scrollTop, had = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.k : null;
      list.textContent = "";
      const row = (key, name, sub, why, need, node, ok) => {
        const on = r.pick === key, w = el("div", "slot-row" + (on ? " on" : "")), b = el("button", "slot-pick"), t = el("span", "slot-t");
        b.type = "button"; b.dataset.k = key; b.setAttribute("role", "radio"); b.setAttribute("aria-checked", on ? "true" : "false");
        t.append(el("b", "", name)); if (sub) t.append(el("small", "", sub));
        b.append(el("i", "slot-dot"), t);
        const st = key && on ? r.state || {} : null;      // 고르신 줄에는 지금 그릴 수 있는지까지
        need = need || [];
        if (st) { ok = st.ok; why = st.why; need = st.need || []; node = st.node; }
        const lack = need.length && /^같이 쓰는 파일이 없습니다/.test(why || "");      // 파일 이름은 고르신 줄에만 펼친다
        const say = !lack ? why : on ? "같이 쓰는 파일이 없습니다" : `파일 ${need.length}개 · ${fmtSize(need.reduce((a, x) => a + x.size, 0))} 필요`;
        if (say) t.append(el("small", "slot-why", say));
        w.append(b);
        if (key) { const m = slotSay(ok); w.append(el("em", "slot-mark" + (ok === true ? "" : ok === false ? " no" : " yet"), m)); b.setAttribute("aria-label", [name, sub, m, say].filter(Boolean).join(", ")); }
        b.addEventListener("click", () => save({ pick: key }));
        if (key && r.base === key) w.append(el("span", "slot-base is", "기본"));
        else if (key && on) { const s = el("button", "slot-base", "기본으로 삼기"); s.type = "button"; s.addEventListener("click", () => save({ base: key })); w.append(s); }
        if (on && (need.length || node === "gguf")) {      // 같은 자리에서 바로 받는다
          const n = el("div", "slot-need"), u = el("ul"), g = el("button", "slot-get"), sum = need.reduce((a, x) => a + x.size, 0), going = st && st.getting, more = going && st.shared && st.rest > 0;
          for (const x of need) { const li = el("li"); li.append(el("span", "", x.file), el("span", "slot-size", fmtSize(x.size))); u.append(li); }
          if (!need.length) u.append(el("li", "", "GGUF 모델을 여는 부품"));
          g.type = "button"; g.textContent = more ? `나머지 받기 ${fmtSize(st.rest)}` : going ? slotGoing(st) : kind === "video" && why && need.length ? `쓸 수 있는 모델 받기 ${fmtSize(sum)}` : sum ? `받기 ${fmtSize(sum)}` : "받기"; g.disabled = !!going && !more;
          if (more) u.append(el("li", "", slotGoing(st)));
          g.addEventListener("click", () => slotGet(kind, key, g));
          n.append(u, g); w.append(n);
        }
        list.append(w);
      };
      row("", "알아서", `부탁에 맞는 모델을 폴더에서 골라 씁니다`, "");
      for (const g of r.gone || []) {
        const w = el("div", "slot-row gone" + (r.pick === g.key ? " on" : "")), t = el("span", "slot-t"), b = el("button", "slot-base", "받기");
        t.append(el("b", "", g.label), el("small", "", "아직 없음")); b.type = "button";
        b.addEventListener("click", () => { closeSlots(); if (S.streaming) { toast("답을 받는 중입니다. 끝난 뒤 눌러 주세요"); return; } $("input").value = g.ask; $("input").dispatchEvent(new Event("input", { bubbles: true })); $("sendForm").requestSubmit(); });
        w.append(el("i", "slot-dot"), t, b); list.append(w);
      }
      for (const m of r.rows || []) row(m.key, m.label, [m.family, m.size ? fmtSize(m.size) : ""].filter(Boolean).join(" · "), m.why, m.need, m.node, m.ok);
      if (r.why || !(r.rows || []).length) list.append(el("p", "slot-note", r.why ? r.why + "." : `모델 폴더에 ${kind === "video" ? "영상" : "그림"} 모델이 아직 없습니다.`));
      list.scrollTop = at;
      if (!box.contains(document.activeElement)) { const all = [...list.querySelectorAll(".slot-pick")], b = all.find((y) => y.dataset.k === (had != null ? had : r.pick)) || x; b.focus({ preventScroll: true }); }      // 누른 단추가 새로 그려져 사라져도 Esc·Tab 이 이 칸에 남게
    }
    try { slotSeen(kind, await api("GET", `/api/model-slot/${kind}`)); }
    catch (e) { if (e.status !== 401 && d.isConnected) { list.textContent = ""; list.append(el("p", "slot-note", "모델 폴더를 읽지 못했습니다. 닫았다가 다시 눌러 주세요.")); } }
  }
  // 그림 모드 표시: 입력칸 테두리 청록 + 안내 글 「그림으로 그릴 내용을 말씀하세요」(꺼지면 원래 글)
  function drawModeMark(on) {
    $("sendForm").classList.toggle("draw-mode", on);
    $("input").placeholder = on ? "그림으로 그릴 내용을 말씀하세요" : "차선우 특보에게 말하기";
  }
  async function setTool(name, enabled) {
    const t = S.tools && S.tools.find((x) => x.name === name);
    if (!t) return;
    const before = t.enabled;
    t.enabled = enabled;
    renderToolChips(); renderToolList();
    try {
      await api("PUT", `/api/tools/${encodeURIComponent(name)}`, { enabled });
      toast(`${t.label || TOOL_LABEL[name] || name} ${enabled ? "켬" : "끔"}`);
    } catch (e) {
      t.enabled = before;
      renderToolChips(); renderToolList();
      const nc = e && e.data && e.data.error === "not_connected";
      toast(adminOnly(e) ? "이 도구는 메인 PC 화면에서 켭니다" : (nc ? "먼저 연결해 주세요" : "도구를 바꾸지 못했습니다"));
    }
  }

  // ---------------- 대화 목록 ----------------
  async function refreshConvs() {
    const r = await api("GET", "/api/conversations");
    S.convs = r.conversations || [];
    renderConvs();
    renderResume();
  }
  function renderConvs() {
    const nav = $("convList");
    nav.textContent = "";
    if (!S.convs.length) {
      const p = document.createElement("p");
      p.className = "conv-none";
      p.textContent = "아직 대화가 없습니다. 첫 말을 보내면 여기에 쌓입니다.";
      nav.append(p);
      return;
    }
    const order = ["오늘", "어제", "이번 주", "이전"];
    const groups = new Map(order.map((k) => [k, []]));
    for (const c of S.convs) groups.get(groupOf(c.updated_at || c.created_at)).push(c);
    for (const k of order) {
      const list = groups.get(k);
      if (!list.length) continue;
      const h = document.createElement("h3");
      h.className = "conv-group-title";
      h.textContent = k;
      const ul = document.createElement("ul");
      ul.className = "conv-group";
      for (const c of list) ul.append(convItem(c));
      nav.append(h, ul);
    }
    const hint = document.createElement("p");
    hint.className = "conv-hint";
    hint.textContent = matchMedia("(hover: hover) and (pointer: fine)").matches
      ? "이름 바꾸기·지우기는 대화 줄의 … 단추나 오른쪽 클릭으로 합니다."
      : "이름 바꾸기·지우기는 대화 줄을 길게 누르면 나옵니다.";
    nav.append(hint);
  }
  function convItem(c) {
    const li = document.createElement("li");
    li.className = "conv" + (c.id === S.convId ? " active" : "");
    li.dataset.conv = c.id;
    const open = document.createElement("button");
    open.type = "button";
    open.className = "conv-open";
    const t = document.createElement("span"); t.className = "conv-title"; t.textContent = c.title;
    const tm = document.createElement("span"); tm.className = "conv-time"; tm.textContent = shortTime(c.updated_at || c.created_at);
    open.append(t, tm);
    let timer = null, startX = 0, startY = 0, longFired = false;
    const cancel = () => { clearTimeout(timer); timer = null; li.classList.remove("pressing"); };
    open.addEventListener("pointerdown", (e) => {
      if (e.pointerType === "mouse") return;
      longFired = false; startX = e.clientX; startY = e.clientY;
      li.classList.add("pressing");
      timer = setTimeout(() => { longFired = true; cancel(); if (navigator.vibrate) navigator.vibrate(8); swallowReleaseClick(); convMenu(c); }, 480);
    });
    open.addEventListener("pointermove", (e) => { if (timer && (Math.abs(e.clientX - startX) > 8 || Math.abs(e.clientY - startY) > 8)) cancel(); });
    open.addEventListener("pointerup", cancel);
    open.addEventListener("pointercancel", cancel);
    open.addEventListener("contextmenu", (e) => { e.preventDefault(); if (!longFired && !sheetDone) convMenu(c); });
    open.addEventListener("click", (e) => {
      if (longFired) { longFired = false; e.preventDefault(); return; }
      closeMenu(); openConv(c.id);
    });
    const more = document.createElement("button");
    more.type = "button";
    more.className = "conv-more";
    more.setAttribute("aria-label", `「${c.title}」 이름 바꾸기·지우기`);
    more.append(svg(ICON.more));
    more.addEventListener("click", () => convMenu(c));
    li.append(open, more);
    return li;
  }
  async function convMenu(c) {
    const r = await sheet({ title: c.title, actions: [
      { key: "rename", label: "이름 바꾸기" },
      { key: "close", label: "닫기" },
      { key: "delete", label: "이 대화 지우기", kind: "danger", gapBefore: true },
    ] });
    if (!r) return;
    if (r.key === "rename") {
      const v = await promptSheet("대화 이름", c.title, "새 이름");
      if (v && v !== c.title) {
        try { await api("PATCH", `/api/conversations/${c.id}`, { title: v }); toast("이름을 바꿨습니다"); refreshConvs(); }
        catch (e) { toast("이름을 바꾸지 못했습니다"); }
      }
    } else if (r.key === "delete") {
      if (!(await confirmSheet("이 대화를 지울까요?", "지우면 되돌릴 수 없습니다.", "지우기", true))) return;
      try {
        await api("DELETE", `/api/conversations/${c.id}`);
        if (S.convId === c.id) newChat(true);
        toast("대화를 지웠습니다");
        refreshConvs();
      } catch (e) { toast("답을 쓰는 중에는 지울 수 없습니다"); }
    }
  }

  // 빈 화면의 「이어 하기」: 지금 대화가 아닌 가장 최근 대화
  function renderResume() {
    const c = S.convs.find((x) => x.id !== S.convId && x.title && x.title !== "새 대화");
    $("resume").hidden = !c;
    if (c) {
      $("resumeTitle").textContent = c.title;
      $("resume").dataset.conv = c.id;
    }
  }
  $("resume").addEventListener("click", () => { const id = Number($("resume").dataset.conv); if (id) openConv(id); });
  document.querySelectorAll(".prompt").forEach((b) => b.addEventListener("click", () => {
    $("input").value = b.textContent;
    autoGrow(); updateSend();
    $("input").focus();
  }));

  // 새 대화: 미리 만들지 않는다 → 첫 말을 보낼 때 서버가 그 말로 제목을 짓는다(1판 「새 대화」 굳음 해결)
  function newChat(quiet) {
    if (S.streaming && !window.PHOTO.leave()) return toast("답을 받는 중입니다 · 멈춘 뒤 여세요");
    S.convId = null;
    if (window.ROOM) window.ROOM.opened({});
    localStorage.removeItem("conv");
    $("msgs").textContent = "";
    $("empty").hidden = false;
    markActive();
    renderResume();
    closeMenu();
    if (!quiet) $("input").focus({ preventScroll: true });
    letGo(); tightLevel(0); fitEmpty();
  }

  function markActive() {
    document.querySelectorAll("#convList .conv").forEach((li) => li.classList.toggle("active", Number(li.dataset.conv) === S.convId));
  }

  async function reloadConvKeepScroll() {
    if (S.convId == null || S.streaming) return;
    const ch = $("chat");
    const top = ch.scrollTop;
    await openConv(S.convId);
    S.stick = false;
    const keep = () => { ch.scrollTop = top; };
    keep(); requestAnimationFrame(keep); setTimeout(keep, 80);
  }
  async function openConv(id) {
    if (S.streaming && !window.PHOTO.leave()) return toast("답을 받는 중입니다");
    let c;
    try { c = await api("GET", `/api/conversations/${id}`); } catch (e) { toast("대화를 열지 못했습니다"); return; }
    S.convId = c.id;
    setTimeout(() => { try { if (B.lastOk) bandPoll(); } catch (e) { /* 띠 준비 전 */ } }, 0);   // 7판 r2: 띠는 연 대화 기준이라 대화를 바꾸면 바로 다시 묻는다
    localStorage.setItem("conv", c.id);
    letGo();
    $("msgs").textContent = "";
    $("empty").hidden = c.messages.length > 0;
    S.hands = c.hands && typeof c.hands === "object" ? c.hands : {};
    S.tasks = c.tasks && typeof c.tasks === "object" ? c.tasks : {};
    for (const m of c.messages) { const w = addMsg(m.role, m.content, m.thinking, m.status, m.tools, m.images, m.image_sizes, m.videos); w.dataset.mid = m.id; if (m.pc0) pcZero(w); }
    c.messages.forEach((m, i) => {      // 결정 46: 이미 다시 보내셔서 답까지 온 [다시 보내기] 는 새로 열어도 되살아나지 않는다
      const t = m.role === "assistant" && (m.tools || []).find((x) => x && x.type === "say_again" && x.btn); if (!t) return;
      const j = c.messages.findIndex((x, k) => k > i && x.role === "user" && (x.content || "") === ((c.messages[i - 1] || {}).content || ""));
      if (j < 0 || !c.messages.slice(j + 1).some((x) => x.role === "assistant")) return;
      const el = document.querySelector(`#msgs .msg[data-mid="${m.id}"] .say-again .mini`); if (el) { el.disabled = true; el.textContent = "다시 보냈습니다"; }
    });
    markActive();
    renderResume();
    S.stick = true;
    scrollEnd(true);
    if (window.ROOM) window.ROOM.opened(c);
    headOfTable();
    KEYS.cursor(true);
    if (c.streaming) window.PHOTO.join(c);      // 14판: 아직 만들고 있는 답이면 이어서 보인다
  }

  // ---------------- 말풍선 ----------------
  function addMsg(role, content, thinking, status, tools, images, sizes, videos) {
    const wrap = document.createElement("div");
    wrap.className = "msg " + (role === "user" ? "user" : "bot");
    if (role === "user") {
      const raw = Array.isArray(images) ? images : [];
      const sz = Array.isArray(sizes) ? sizes : [];
      const pics = [], picSizes = [];
      raw.forEach((x, i) => { const ok = safePhoto(x); if (ok) { pics.push(ok); picSizes.push(sz[i]); } });
      if (pics.length) wrap.append(photoGrid(pics, picSizes));
      const vs = Array.isArray(videos) ? videos.filter((v) => v && typeof v === "object") : [];
      if (vs.length) wrap.append(videoList(vs));
      if (content || (!pics.length && !vs.length)) {
        const b = document.createElement("div");
        b.className = "bubble";
        b.textContent = content;
        wrap.append(b);
      }
    } else {
      const head = document.createElement("div");
      head.className = "bot-head";
      const face = document.createElement("span");
      face.className = "face face-28";
      const fimg = document.createElement("img");
      fimg.src = "/icons/face-96.png"; fimg.alt = ""; fimg.width = 28; fimg.height = 28;
      face.append(fimg);
      const who = document.createElement("span"); who.className = "who"; who.textContent = "차선우 특보";
      head.append(face, who);
      const th = document.createElement("details");
      th.className = "think";
      const sm = document.createElement("summary");
      const smText = document.createElement("span"); smText.className = "think-label"; smText.textContent = "생각한 내용";
      sm.append(svg(ICON.chevR), smText);
      const tb = document.createElement("div"); tb.className = "think-body"; tb.textContent = thinking || "";
      th.append(sm, tb);
      th.hidden = !thinking;
      const row = document.createElement("div"); row.className = "tools-row"; row.hidden = true;
      const srcs = document.createElement("div"); srcs.className = "tsrc-wrap";
      const body = document.createElement("div"); body.className = "md"; body.innerHTML = weave(content, Array.isArray(tools) ? tools.filter((t) => t && t.type === "said_now" && t.at != null) : []); recordLines(body, content);
      const gal = document.createElement("div"); gal.className = "gallery"; gal.hidden = true;
      wrap.append(head, th, row, srcs, body, gal);
      const avs = Array.isArray(videos) ? videos.filter((v) => v && typeof v === "object") : [];
      if (avs.length) body.before(videoList(avs));   // 드라이브에서 받아 살펴본 영상(첫 장면 · 길이 · 크기)
      if (Array.isArray(tools)) for (const t of tools) {
        if (window.ROOM && window.ROOM.chip(wrap, t)) continue;      // 13판 23절: 메모장 표시 · 인수인계 메모
        if (t && t.type === "hand") handCard(wrap, t.hand_id);
        else if (t && t.type === "browser") browserStep(wrap, t);
        else if (t && t.type === "notice") note(wrap, t.text, false, t.more);     // 말씀이 아주 길어 줄여 읽은 때 한 줄
        else if (t && t.type === "video_offer") videoOffer(wrap, t);
        else if (t && t.type === "model_find") modelFind(wrap, t);
        else if (t && t.type === "brain_table") brainTable(wrap, t);
        else if (t && t.type === "model_offer") modelOffer(wrap, t);
        else if (t && t.type === "say_again") sayAgain(wrap, t);
        else if (t && t.type === "model_acts") modelActs(wrap, t);
        else if (t && (t.type === "model_pick" || t.type === "paid_which")) continue;      // 번호를 고르셨다는 표시(화면에는 글과 카드로 이미 보임)
        else if (t && t.type === "task") {     // 6판: 고리가 띄운 다음 걸음 — 모델 글은 「차선우 설명」(결과 칸과 따로)
          wrap.classList.add("task-step");
          if (String(content || "").trim() && !wrap.querySelector(".task-kicker")) {
            body.before(Object.assign(document.createElement("p"), { className: "task-kicker", textContent: "차선우 설명 · 다음 걸음" }));
          }
        }
        else if (t && (t.type === "task_block" || t.type === "task_done")) taskNote(wrap, body, t);
        else if (t && t.type === "hand_result") {
          // 손 작업 결과 줄: 모델에게 넘기는 글 대신 카드 결과 상자로 보인다
          body.hidden = true;
          wrap.classList.add("hand-result-msg");
          const h = S.hands[String(t.hand_id)];
          if (h && h.args && h.fn === "comfy_setup" && (h.args._pick || h.args.items)) { wrap.hidden = true; continue; }      // 13판: 받은 결과는 바로 위 카드에 한 번만
          if (h && h.plan && (h.plan.v5 || h.plan.browser)) { wrap.hidden = true; continue; }   // 5판: 결과는 위 카드 안에 이미 있음
          const up = [...document.querySelectorAll("#msgs .msg")].filter((m) => !m.hidden).pop();
          if (h && (WORK_FNS.includes(h.fn) || SELF_FNS.includes(h.fn) || h.fn === "brain_compare") && document.querySelector(`#msgs .hand[data-hid="${h.id}"]`)) { wrap.hidden = true; continue; }      // 올리기·배포·스스로 고치기 결과는 카드에 한 번만
          if (h && h.fn === "pc_run" && up && up.querySelector(`.hand[data-hid="${h.id}"]`)) { wrap.hidden = true; continue; }      // 바로 위 카드 안에 같은 결과가 있다
          if (h) {
            const cap = document.createElement("p"); cap.className = "hand-res-cap";
            // 경로가 든 제목은 경로 조각마다 끊고 끝 두 낱말은 한 덩어리(「보기」 두 글자 낙하 금지 — 앱 폴더 경로 길이에 따라 생김)
            cap.append("실행 결과 · ", renderPath(h.summary || h.label || "손 작업"));
            wrap.append(cap, handResultBox(h));
          }
        } else toolResult(wrap, t);
      }
      if (status === "stopped") note(wrap, String(content || "").trim() ? "멈춘 답입니다(여기까지 저장)." : "멈췄습니다.");
    }
    $("msgs").append(wrap);
    return wrap;
  }
  // 13판 ㉒: 답 도중에 하신 말씀을 그 자리(그때까지 나온 글과 그 뒤 답 사이)에 끼워 그린다. 새로 고쳐도 같은 차례
  function weave(text, marks) {
    if (!marks || !marks.length) return md(text);
    const all = [...String(text || "")];
    let from = 0, out = "";
    for (const m of marks) {
      let at = Math.max(from, Math.min(all.length, Number(m.at) || 0));
      for (let d = 0; d <= 40; d++) {        // 문단 사이로 맞춘다(문장 한가운데가 갈라지지 않게)
        const hit = [at + d, at - d].find((i) => i > from && i < all.length && all[i] === "\n" && all[i + 1] === "\n");
        if (hit != null) { at = hit; break; }
      }
      out += md(all.slice(from, at).join("")) + `<p class="said-now"><b>방금 하신 말씀</b><span>${esc(m.text)}</span></p>`;
      from = at;
    }
    return out + md(all.slice(from).join(""));
  }
  function note(wrap, text, err, more) {
    const n = document.createElement("div");
    n.className = "note" + (err ? " err" : "");
    n.textContent = text;
    if (more) {                                  // 줄인 이름·남은 알림은 펼치면 전체
      const d = document.createElement("details"); d.className = "note-more";
      d.append(Object.assign(document.createElement("summary"), { textContent: "전체 보기" }), Object.assign(document.createElement("p"), { textContent: more }));
      n.append(d);
    }
    wrap.append(n);
  }

  // 12판: 영상을 부탁하셨는데 시작된 것이 없는 답 — 답 글 밑에 따로 한 줄. 누르시기 전에는 아무것도 하지 않는다
  function videoOffer(wrap, t) {
    const p = document.createElement("p"); p.className = "vid-offer";
    const s = document.createElement("span"); s.textContent = t.why || "영상은 시작되지 않았습니다 ·";
    const b = Object.assign(document.createElement("button"), { type: "button", className: "mini primary", textContent: "지금 만들기" });
    b.addEventListener("click", async () => {
      b.disabled = true; b.textContent = "시작하는 중";
      try {
        const r = await api("POST", `/api/messages/${wrap.dataset.mid}/video`, {});
        Object.assign(S.hands, r.hands);
        p.remove();
        for (const c of r.chips) c.type === "hand" ? handCard(wrap, c.hand_id) : c.type === "video_offer" ? videoOffer(wrap, c) : note(wrap, c.text);
        scrollEnd(); refreshUse(); bandPoll();
      } catch (e) {
        b.disabled = false; b.textContent = "지금 만들기";
        if (e.status !== 401) toast("영상을 시작하지 못했습니다 · 다시 눌러 주세요");
      }
    });
    p.append(s, b); wrap.append(p);
  }

  // 13판: 모델 열쇠·크롬 자리·작업용 열쇠는 메인 PC 화면(8091)에서만 넣는다 → 휴대폰에서는 막다른 단추 대신 어느 칸인지 남는 글로
  const PC_BOX = { place: "차선우 크롬 프로필 자리", work: "작업용 깃허브·버셀" };
  function pcLine(site, text) {
    const t = String(text || ""), box = `「${PC_BOX[site] || "모델 사이트 열쇠"}」 칸`, only = `메인 PC 화면 설정에서 넣어 주세요 — ${box}`;
    if (S.admin || (t.includes("메인 PC") && t.includes("「"))) return t;
    if (/설정 → /.test(t)) return t.replace(/설정 → .*$/, `메인 PC 화면 설정 ${box}에 넣어 주세요`);
    if (/설정에/.test(t)) return t.replace(/(메인 PC (화면 |의 )?)?설정에/, `메인 PC 화면 설정 ${box}에`);
    return t ? `${t.replace(/[.\s]+$/, "")}. ${only}` : only;
  }
  const pcNote = (site) => Object.assign(document.createElement("p"), { className: "mf-note pc-only", textContent: pcLine(site) });
  // 13판 안내 줄·카드 공통: 글 한 줄 + 단추 하나
  function askLine(cls, text, label, go) {
    const p = document.createElement("p"); p.className = "vid-offer " + cls;
    if (!label) { p.append(Object.assign(document.createElement("span"), { textContent: text })); return p; }
    const b = Object.assign(document.createElement("button"), { type: "button", className: "mini primary", textContent: label });
    b.addEventListener("click", () => go(b, p));
    p.append(Object.assign(document.createElement("span"), { textContent: text }), b);
    return p;
  }
  // 13판: 「받겠습니다」 라고 말만 하고 시작된 것이 없는 답 — 누르시기 전에는 아무것도 하지 않는다
  function modelOffer(wrap, t) {
    wrap.append(askLine("mod-offer", t.why || "받기는 시작되지 않았습니다 ·", t.ask ? "" : "지금 받기", async (b, p) => {
      if (!wrap.dataset.mid) return toast("답이 끝난 뒤 눌러 주세요");
      b.disabled = true; b.textContent = "찾는 중";
      try {
        const r = await api("POST", `/api/messages/${wrap.dataset.mid}/model`, {});
        Object.assign(S.hands, r.hands);
        p.remove();
        for (const c of r.chips) c.type === "hand" ? handCard(wrap, c.hand_id) : c.type === "model_find" ? modelFind(wrap, c) : c.type === "model_offer" ? modelOffer(wrap, c) : c.type === "model_acts" ? modelActs(wrap, c) : note(wrap, c.text);
        scrollEnd(); headOfTable(); refreshUse(); bandPoll();
      } catch (e) {
        b.disabled = false; b.textContent = "지금 받기";
        if (e.status !== 401) toast("시작하지 못했습니다 · 다시 눌러 주세요");
      }
    }));
  }
  // 13판: 같은 말을 되풀이해 끊은 답 — 카드 하나. 누르시면 같은 말씀을 다시 보낸다
  function sayAgain(wrap, t) {
    const el = document.createElement("section"); el.className = "say-again"; el.setAttribute("role", "status");
    el.append(askLine("", t.text, t.btn || "다시 해 보기", (b) => {
      if (S.streaming) return toast("답을 받는 중입니다");
      b.disabled = true;
      if (t.btn) {      // 결정 45 [다시 보내기]: 입력 칸(쓰시던 글·넣어 두신 사진)은 건드리지 않고 그 말씀 그대로. of = 사진·영상이 붙은 말씀 번호(서버가 그것을 붙인다)
        b.textContent = "다시 보냈습니다";
        const q = { again: true, text: t.say, of: t.of, back: () => { b.disabled = false; b.textContent = t.btn; } };
        send(q).then(() => { if (!q.sent) q.back(); });
        return;
      }
      sayFromBand(S.convId, t.say || "다시 해 줘");
    }));
    if (t.find) el.querySelector(".vid-offer").append(Object.assign(document.createElement("button"), { type: "button", className: "mini", textContent: "모델 바로 찾기", onclick: (e) => modelAgain({ query: t.find, kind: t.kind }, e.currentTarget) }));
    if (t.sub) el.append(Object.assign(document.createElement("p"), { className: "say-again-sub", textContent: t.sub }));
    wrap.append(el);
  }
  // 결정 35: 앱이 바로 받기 시작한 번호는 표의 글과 단추도 같이 바뀐다(「아직 받지 않았습니다」 가 남지 않게)
  function syncFind() {
    const st = {};
    for (const h of Object.values(S.hands || {}).sort((a, b) => a.id - b.id)) {
      if (!h || h.fn !== "comfy_setup" || !h.args) continue;
      const have = h.status === "failed" && /이미 받아 (둔|두)|같은 이름의 모델이 이미/.test(String(h.result || ""));
      const v = h.status === "running" ? "go" : h.status === "done" || have ? "got" : "";
      const each = Array.isArray(h.args.items) ? (h.dl && Array.isArray(h.dl.items) ? h.dl.items : h.progress && Array.isArray(h.progress.items) ? h.progress.items : []) : [];      // 여러 개를 한 카드로 받을 때는 파일마다의 결과
      (Array.isArray(h.args.items) ? h.args.items : [h.args]).forEach((x, i) => {
        const e = each[i] && each[i].state;
        if (x && x.url) st[x.url] = e === "ok" ? "got" : (e === "fail" || e === "unsure") ? (each[i].why === "have" ? "got" : "") : v;
      });
    }
    document.querySelectorAll(".mfind").forEach((el) => {
      const say = el.querySelector(".mf-say"), by = { go: [], got: [] };
      el.querySelectorAll(".mf-get[data-url]").forEach((b) => {
        const v = st[b.dataset.url];
        if (v) { by[v].push(b.dataset.n); b.textContent = v === "go" ? "받는 중" : "받아 둠"; b.disabled = true; b.dataset.st = v; }
        else if (b.dataset.st) { delete b.dataset.st; b.textContent = `${b.dataset.n}번 받기`; b.disabled = el.classList.contains("old"); }
      });
      if (!say || !say.dataset.say) return;
      const ns = (l) => l.map((n) => n + "번").join(", ");
      say.textContent = by.go.length ? `${ns(by.go)} 받는 중입니다.` : by.got.length ? `${ns(by.got)} 받아 두었습니다.` : say.dataset.say;
    });
  }
  // 13판 모델 찾기 표: 후보마다 이름 + 여덟 칸 + 「N번 받기」. 새 표가 뜨면 앞 표의 단추는 잠근다
  function modelFind(wrap, t) {
    if (t.id != null) { const c = wrap.querySelector(`.tools-row [data-tid="${CSS.escape(String(t.id))}"].running`); if (c) { c.remove(); const row = wrap.querySelector(".tools-row"); row.hidden = !row.children.length; } }
    const rows = Array.isArray(t.rows) ? t.rows : [];
    if (rows.length) document.querySelectorAll(".mfind").forEach((x) => { if (x.dataset.fid !== t.fid) { x.classList.add("old"); x.querySelectorAll(".mf-get").forEach((b) => { b.disabled = true; }); } });
    const el = document.createElement("section"); el.className = "mfind"; el.dataset.fid = t.fid; el.setAttribute("aria-label", "모델 찾기 결과");
    const hd = document.createElement("p"); hd.className = "mf-head";
    hd.append(svg(ICON.down), Object.assign(document.createElement("span"), { textContent: rows.length ? (t.loose || t.other_kind ? `비슷한 모델 ${rows.length}개` : `「${t.query}」 후보 ${rows.length}개`) : "모델 찾기" }));
    el.append(hd);
    if (rows.length && t.loose) el.append(Object.assign(document.createElement("p"), { className: "mf-scope", textContent: `말씀하신 이름은 없어 「${t.loose}」로 찾았습니다.` }));
    if (rows.length && t.other_kind) el.append(Object.assign(document.createElement("p"), { className: "mf-scope mf-other", textContent: t.other_kind }));
    el.append(Object.assign(document.createElement("p"), { className: "mf-say", textContent: rows.length ? (S.confirmOn ? "아직 받지 않았습니다. 번호를 누르시면 받기 카드가 뜹니다." : "아직 받지 않았습니다. 번호를 누르시면 바로 받습니다.") : t.line || "찾은 모델이 없습니다." }));
    const list = document.createElement("div"); list.className = "mf-rows";      // 세 칸 높이를 가장 큰 칸에 맞춘다
    for (const r of rows) {
      const c = document.createElement("article"); c.className = "mf-row" + (r.fits === true ? " fit" : r.fits === false ? " nofit" : "");
      const top = document.createElement("div"); top.className = "mf-top";
      const nm = document.createElement("h4"); nm.append(Object.assign(document.createElement("b"), { textContent: String(r.n) }), Object.assign(document.createElement("span"), { textContent: r.name }));
      top.append(nm);
      const dl = document.createElement("dl"); dl.className = "mf-cells";
      for (const [k, v, cls] of [["사이트", r.site_label], ["종류", r.kind_label], ["바탕 모델", r.base], ["지금 모델과", r.fits === true ? "맞음" : r.fits === false ? (r.kind === "lora" ? "안 맞음" : "다른 계열") : "모릅니다", r.fits === true ? "ok" : r.fits === false ? "no" : ""],
        ["크기", r.size_text], ["받은 수", r.downloads_text], ["평점", r.rating_text], ["주소 지문", r.print]]) {
        const d = document.createElement("div");
        d.append(Object.assign(document.createElement("dt"), { textContent: k }), Object.assign(document.createElement("dd"), { className: cls || "", textContent: v == null || v === "" ? "모름" : String(v) }));
        dl.append(d);
      }
      c.append(top, dl);
      for (const n of r.notes || []) c.append(Object.assign(document.createElement("p"), { className: "mf-note", textContent: n }));
      const acts = document.createElement("div"); acts.className = "mf-acts";
      const get = Object.assign(document.createElement("button"), { type: "button", className: "mini primary mf-get", textContent: r.have ? "받아 둠" : `${r.n}번 받기` });
      get.disabled = !!r.have;
      if (r.url && !r.have) { get.dataset.url = r.url; get.dataset.n = r.n; }
      get.addEventListener("click", () => modelGet(t.fid, r.n, get));
      const see = Object.assign(document.createElement("button"), { type: "button", className: "mini", textContent: r.gated ? "동의 페이지 열기" : "모델 페이지" });
      see.addEventListener("click", () => { if (/^https?:\/\//.test(String(r.page || ""))) window.open(r.page, "_blank", "noopener,noreferrer"); });
      acts.append(get, see); c.append(acts); list.append(c);
    }
    if (rows.length) el.append(list);
    (t.keys || []).forEach((k, i) => el.append(askLine("mf-key", pcLine((t.key_sites || [])[i], k), S.admin ? "설정 열기" : "", () => openModelKeys((t.key_sites || [])[i]))));
    for (const k of t.scope || []) el.append(Object.assign(document.createElement("p"), { className: "mf-scope", textContent: k }));
    if (Array.isArray(t.acts) && t.acts.length) modelActs(el, t);
    for (const k of t.down || []) el.append(Object.assign(document.createElement("p"), { className: "mf-note", textContent: k }));
    wrap.append(el);
    const mine = el.querySelector(".mf-say"); if (rows.length) mine.dataset.say = mine.textContent; requestAnimationFrame(syncFind);
    syncFind();
  }
  // 스스로 키우기: 찾기 표(첫 칸이 허가 조건) · 나란히 잰 표. 서버가 지은 글만 그린다(누를 것은 모델 페이지 하나)
  // 긴 모델 이름은 「/」 뒤·「:」 앞에서 줄을 바꾸고(판 이름이 갈라지지 않게), 가운뎃점은 앞말에, 숫자 사이 화살표는 양쪽에 붙인다
  function soft(el, v) {
    el.textContent = ""; el.classList.add("nm");
    String(v == null ? "" : v).replace(/ · /g, "\u00a0· ").replace(/(\d\S?) → (?=\d)/g, "$1\u00a0→\u00a0").split(/(\S*[/:]\S*)/).forEach((w, i) => {
      if (i % 2 === 0 || /^https?:/.test(w) || w.length < 12) { el.append(w); return; }
      w.split(/(?<=\/)|(?=:)/).forEach((p, k) => {
        if (k) el.append(document.createElement("wbr"));
        if (p[0] === ":") el.append(Object.assign(document.createElement("span"), { className: "nb", textContent: p })); else el.append(p);
      });
    });
    return el;
  }
  function brainTable(wrap, t) {
    const E = (tag, cls, text) => { const x = document.createElement(tag); if (cls) x.className = cls; if (text != null) soft(x, text); return x; };
    if (t.id != null) { const c = wrap.querySelector(`.tools-row [data-tid="${CSS.escape(String(t.id))}"].running`); if (c) { c.remove(); const row = wrap.querySelector(".tools-row"); row.hidden = !row.children.length; } }
    const el = E("section", "mfind btab"); el.setAttribute("aria-label", t.title || "모델 표");
    const hd = E("p", "mf-head"); hd.append(svg(ICON.down), E("span", "", t.title));
    el.append(hd, E("p", t.kind === "find" ? "mf-say" : "bt-say", t.say));
    if (t.memo) el.append(E("p", "bt-memo", t.memo));
    const gate = (cells, quote, ko) => {      // 허가 조건 관문: 됩니다 / 안 됩니다 / 모름 + 한국어 까닭 + 접은 원문
      const g = E("div", "bt-gate"), dl = E("dl");
      for (const [k, v, c] of cells) { const d = E("div", c); d.append(E("dt", "", k), E("dd", "", v)); dl.append(d); }
      g.append(dl);
      for (const k of ko || []) g.append(E("p", "bt-why", k));
      if ((quote || []).length) g.append(lazyDetails("hand-raw bt-quote", "허가서 원문 펼치기", () => { const b = E("div"); for (const q of quote) { const p = E("blockquote", "", q); p.lang = "en"; b.append(p); } return b; }, false));
      return g;
    };
    if (t.kind === "find") {
      const list = E("div", "bt-rows");
      for (const r of t.rows || []) {
        const c = E("article", "mf-row"), nm = E("h4"); nm.append(E("b", "", r.n), E("span", "", r.name));
        c.append(nm, gate(r.cells.slice(0, 2), r.quote, r.ko));
        const dl = E("dl", "mf-cells");
        for (const [k, v, cl] of r.cells.slice(2)) { const d = E("div"); d.append(E("dt", "", k), E("dd", cl, v)); dl.append(d); }
        c.append(dl);
        if (r.others) c.append(E("p", "mf-scope", `다른 크기: ${r.others}`));
        for (const n of r.notes || []) c.append(E("p", "mf-note", n));
        const acts = E("div", "mf-acts"), see = E("button", "mini", "원래 사이트 보기(영어)"), go = E("button", "mini primary", r.off || "지금 것과 비교하기"); see.type = go.type = "button"; go.disabled = !!r.off;
        go.addEventListener("click", () => brainPress(t.fid, r.n, go));
        see.addEventListener("click", () => { if (/^https?:\/\//.test(String(r.page || ""))) window.open(r.page, "_blank", "noopener,noreferrer"); });
        acts.append(go, see); c.append(acts); list.append(c);
      }
      if (list.childNodes.length) el.append(list);
    } else {
      const names = E("dl", "bt-names");
      for (const [k, v] of [["지금", t.now], ["새것", t.new]]) names.append(E("dt", "", k), E("dd", "", v));
      const tb = E("table", "bt"), h = E("tr"); h.append(E("th", "", "시험"), E("th", "", "지금"), E("th", "", "새것"));
      const th = E("thead"), body = E("tbody"); th.append(h);
      for (const [k, a, b, win] of t.table || []) { const tr = E("tr"); tr.append(E("th", "", k), E("td", win === "old" ? "win" : "", a), E("td", win === "new" ? "win" : "", b)); tr.firstChild.scope = "row"; body.append(tr); }
      tb.append(th, body);
      el.append(names, tb);
      if ((t.videos || []).length) el.append(videoList(t.videos, true));
      for (const p of t.pairs || []) {
        const g = E("div", "bt-pair");
        for (const [k, s] of [["지금", p.now], ["새것", p.new]]) {
          const f = E("figure"), src = s && s.img ? safeImage("/api/images/" + s.img) : "";
          if (src) { const b = E("button"); b.type = "button"; b.setAttribute("aria-label", `${k} · ${p.text} 크게 보기`); const im = E("img"); im.src = src; im.alt = `${k} 모델이 그린 ${p.text}`; im.loading = "lazy"; b.append(im); b.addEventListener("click", () => openViewer(src)); f.append(b); }
          f.append(E("figcaption", "", `${k} · ${(s && s.text) || "못 그림"}`)); g.append(f);
        }
        el.append(E("p", "mf-scope", p.text), g);
      }
    }
    if (t.foot) el.append(E("p", "mf-scope bt-foot", t.foot));
    if ((t.more || []).length) el.append(lazyDetails("hand-raw bt-quote", "자세히 보기", () => { const b = E("div"); for (const m of t.more) b.append(E("p", "mf-scope", m)); return b; }, false));
    if (t.kind !== "find") el.append(gate(t.licence || [], t.quote, t.ko));
    wrap.append(el);
  }
  // 표의 「지금 것과 비교하기」 → 서버가 적어 둔 그 줄로 ✅ 카드 한 장(두뇌를 거치지 않음)
  async function brainPress(fid, n, btn) {
    if (S.streaming) return toast("답이 끝난 뒤 눌러 주세요");
    btn.disabled = true;
    const was = btn.textContent; btn.textContent = "확인하는 중";
    try {
      const r = await api("POST", `/api/conversations/${S.convId}/brain-compare`, { fid, n });
      Object.assign(S.hands, r.hands);
      if (r.msg) appendMsgRow(r.msg);
      const id = Object.keys(r.hands)[0], ms = [...document.querySelectorAll("#msgs .msg")], old = !r.msg && id && !(ms.length && ms[ms.length - 1].querySelector(`.hand[data-hid="${CSS.escape(id)}"]`));
      if (old) requestAnimationFrame(() => jumpCard(S.convId, id)); else { S.stick = true; scrollEnd(true); }      // 새 카드는 말로 띄운 카드와 같은 길(scrollEnd → keepWarn)로 자리를 맞춘다
      bandPoll();
    } catch (e) { if (e.status !== 401) toast(e.status === 404 ? "이 표는 오래되어 쓸 수 없습니다. 다시 찾아 주세요" : "카드를 띄우지 못했습니다. 다시 눌러 주세요"); }
    btn.disabled = false; btn.textContent = was;
  }
  // 13판: 글 밑의 「다음에 할 것」 단추들 — 사라지는 알림 대신 대화에 남는다
  function modelActs(wrap, t) {
    const box = document.createElement("div"); box.className = "mf-next";
    const pc = [];
    for (const a of Array.isArray(t.acts) ? t.acts : []) {
      if (a.do === "keys" && !S.admin) { pc.push(pcNote(a.site)); continue; }
      const b = Object.assign(document.createElement("button"), { type: "button", className: "mini" + (box.childNodes.length ? "" : " primary"), textContent: String(a.label || "") });
      b.addEventListener("click", () => {
        if (a.do === "open") { if (/^https?:\/\//.test(String(a.url || ""))) window.open(a.url, "_blank", "noopener,noreferrer"); }
        else if (a.do === "keys") openModelKeys(a.site);
        else if (a.do === "slot_get") slotGet(a.kind, a.key, b);
        else if (a.do === "slot_other") { if (S.streaming) return toast("답이 끝난 뒤 눌러 주세요"); $("input").value = a.kind === "video" ? "다른 모델로 뽑아 줘" : "다른 모델로 그려 줘"; $("input").dispatchEvent(new Event("input", { bubbles: true })); $("sendForm").requestSubmit(); }
        else if (a.do === "find") modelAgain(a, b);
        else if (a.do === "pick") modelGet(a.fid, a.n, b, { force: !!a.force, small: !!a.small });
      });
      box.append(b);
    }
    if (box.childNodes.length) wrap.append(box);
    wrap.append(...pc);
  }
  async function modelAgain(a, btn) {
    if (S.streaming) return toast("답이 끝난 뒤 눌러 주세요");
    const was = btn.textContent; btn.disabled = true; btn.textContent = a.hand ? "펴는 중" : "찾는 중";
    try {
      const r = await api("POST", `/api/conversations/${S.convId}/model-find`, a.hand ? { hand: a.hand } : { query: a.query, kind: a.kind });
      const old = r.msg && document.querySelector(`#msgs .msg[data-mid="${CSS.escape(String(r.msg.id))}"]`);
      if (old) { btn.disabled = false; btn.textContent = was; return old.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "center" }); }
      if (r.msg) { appendMsgRow(r.msg); S.stick = true; scrollEnd(true); }
      headOfTable();
    } catch (e) { if (e.status !== 401) toast("다시 찾지 못했습니다"); }
    btn.disabled = false; btn.textContent = was;
  }
  // 표가 뜨면 맨 아래가 아니라 표 머리(「후보 3개」)를 위 띠 바로 밑에 — 1번부터 보이게. 그 뒤에 새 말이 붙었으면 두지 않는다
  function headOfTable() {
    const ms = [...document.querySelectorAll("#msgs .msg")].filter((m) => !m.hidden && m.offsetHeight), last = ms[ms.length - 1], el = last && last.querySelector(".mfind");
    if (!el || last.querySelector(".hand")) return;
    const go = () => {
      const edge = Math.max(0, ...[$("sband"), $("useBar")].filter((x) => x && !x.hidden && x.offsetWidth).map((x) => (x.closest(".band-wrap, .top-stack") || x).getBoundingClientRect().bottom));
      S.keepTop = false; $("chat").scrollTop += el.getBoundingClientRect().top - edge - 12; S.stick = false;
    };
    go(); requestAnimationFrame(() => requestAnimationFrame(go));
  }
  const ITEM_WORD = { wait: "기다림", run: "하는 중", ok: "끝", fail: "못 받음", unsure: "확인 안 됨", stop: "중단함" };
  function modelItems(items) {
    const ol = document.createElement("ol"); ol.className = "mf-items";
    for (const s of items) {
      const li = document.createElement("li"); li.className = "st-" + s.state;
      li.append(Object.assign(document.createElement("span"), { className: "mf-in", textContent: s.name || "모델" }), Object.assign(document.createElement("b"), { textContent: ITEM_WORD[s.state] || "" }));
      const sub = [s.line, s.engine, s.tried, s.why].filter((x, i, a) => x && a.indexOf(x) === i).join(" · ");
      if (sub) li.append(Object.assign(document.createElement("small"), { textContent: sub }));
      ol.append(li);
    }
    return ol;
  }
  function modelDone(box, h) {
    const d = h.dl, many = d.items.length > 1, p = (c, t) => box.append(Object.assign(document.createElement("p"), { className: c, textContent: t }));
    if (many) box.append(modelItems(d.items));      // 「3개 중 2개 끝」 은 바로 윗줄에 한 번만
    else {
      const s = d.items[0] || {};
      if (h.status === "done" || s.state === "unsure") {
        p("hand-dl", ["받음", d.size_text, d.kind].filter(Boolean).join(" · "));
        for (const x of [s.engine, s.tried]) if (x) p("mf-fact" + (s.state === "unsure" && x === s.why ? " warn" : ""), x);
        const w = document.createElement("p"); w.className = "hand-where"; w.append(oneLine(String(d.target || ""))); box.append(w);
      } else if (!h.block) for (const x of String(h.result || "").split("\n").filter((y) => y.trim())) p("mf-fact", x);
    }
    if (d.again && h.can_approve !== false && !h.block) {
      const b = Object.assign(document.createElement("button"), { type: "button", className: "mini primary", textContent: many ? "실패한 것만 다시" : (d.items[0] || {}).state === "unsure" ? "다시 확인" : "다시 받기" });
      b.addEventListener("click", () => handRetry(h.id, b));
      const a = document.createElement("div"); a.className = "mf-next"; a.append(b); box.append(a);
      const n = ((d.found || {}).rows || []).length;      // 다 막히면 앱이 찾아 둔 것 — 누르시기 전에는 접어 둔다
      if (n) { const o = Object.assign(document.createElement("button"), { type: "button", className: "mini", textContent: `찾아 둔 다른 후보 ${n}개 보기` }); o.addEventListener("click", () => modelAgain({ hand: h.id }, o)); a.append(o); }
      else if (d.looked && many) p("mf-fact", d.looked);
    }
  }
  function modelImgs(box, h) {
    for (const src of (Array.isArray(h.images) ? h.images : []).map(safeImage).filter(Boolean)) {
      const g = document.createElement("div"), b = document.createElement("button"), im = document.createElement("img");
      g.className = "gallery single mf-try"; b.type = "button"; b.setAttribute("aria-label", "시험 그림 크게 보기");
      im.src = src; im.alt = "시험 그림"; im.loading = "lazy"; b.append(im); b.addEventListener("click", () => openViewer(src)); g.append(b); box.append(g);
      const of = ((h.dl || {}).items || []).find((s) => s.img && src.endsWith("/" + s.img));
      if (of) box.append(Object.assign(document.createElement("p"), { className: "mf-of", textContent: `${of.name} 시험 그림` }));
    }
    return box;
  }
  async function modelGet(fid, n, btn, more) {
    if (S.streaming) return toast("답이 끝난 뒤 눌러 주세요");
    btn.disabled = true;
    const was = btn.textContent; btn.textContent = "확인하는 중";
    try {
      const r = await api("POST", `/api/conversations/${S.convId}/model-pick`, Object.assign({ fid, n }, more));
      Object.assign(S.hands, r.hands);
      if (r.msg) appendMsgRow(r.msg);
      const id = Object.keys(r.hands)[0];
      if (id) requestAnimationFrame(() => jumpCard(S.convId, id)); else { S.stick = true; scrollEnd(true); }
      bandPoll();
    } catch (e) { if (e.status !== 401) toast("받기 전 확인을 하지 못했습니다"); }
    btn.disabled = false; btn.textContent = was;
    syncFind();
  }

  // 도구 칩(답 위): tool_start → 「웹에서 찾는 중」, tool_result → 「웹 검색 · 결과 3개」(누르면 출처)
  // 공법 책장: 한 답에서 찾고·읽고·몇 쪽을 더 읽어도 칩은 하나 — 「광고 영상 공법 읽음」(찾기만 했으면 「… 찾음」)
  function methodText(summary) {
    const s = String(summary || ""), read = s.match(/^(.+?) (?:카드|원문 \d+쪽)$/), found = s.match(/^찾은 공법: ([^,]+)/);
    return read ? [2, read[1] + " 읽음"] : found ? [1, found[1] + " 찾음"] : [0, "공법 살펴봄"];
  }
  function toolChip(wrap, id, tool) {
    const row = wrap.querySelector(".tools-row");
    if (tool === "method_shelf") {
      const one = row.querySelector('[data-method]');
      if (one) return one;
    }
    let chip = id != null ? row.querySelector(`[data-tid="${CSS.escape(String(id))}"]`) : null;
    if (!chip) {
      chip = document.createElement("button");
      chip.type = "button";
      chip.className = "tchip";
      if (tool === "method_shelf") chip.dataset.method = "0"; else if (id != null) chip.dataset.tid = String(id);
      row.append(chip);
      row.hidden = false;
    }
    return chip;
  }
  function chipFace(chip, icon, text, extra) {
    chip.textContent = "";
    const inn = document.createElement("span");
    inn.className = "in";
    const tx = document.createElement("span");
    tx.textContent = text;
    if (extra === "run") tx.className = "shimmer";
    inn.append(svg(icon), tx);
    if (extra === "chev") inn.append(svg(ICON.chev, "chev"));
    chip.append(inn);
  }
  function toolStart(wrap, ev) {
    const chip = toolChip(wrap, ev.id, ev.tool);
    chip.className = "tchip running";
    chip.disabled = true;
    chipFace(chip, toolIcon(ev.tool), ev.label || `${TOOL_LABEL[ev.tool] || "도구"} 쓰는 중`, "run");
  }
  // 3판: 보낸 사진 — 서버 보기 경로(잠금 그대로 거침) 또는 방금 화면에서 줄인 data:image
  function safePhoto(x) {
    if (typeof x !== "string") return null;
    if (/^\/api\/attachments\/\d{1,18}\/[0-9a-f]{32}\.(jpg|png|webp)$/.test(x)) return x;
    if (/^data:image\/(jpeg|png);base64,[A-Za-z0-9+/=]+$/.test(x)) return x;
    return null;
  }
  // 저장 때 잰 가로·세로로 자리를 미리 잡는다 → 사진이 늦게 와도 대화 길이가 안 바뀜
  function photoGrid(pics, sizes) {
    const g = document.createElement("div");
    g.className = "msg-photos" + (pics.length === 1 ? " single" : "");
    pics.forEach((src, i) => {
      const b = document.createElement("button");
      b.type = "button";
      b.setAttribute("aria-label", "보낸 사진 크게 보기");
      const im = document.createElement("img");
      const wh = sizes && sizes[i];
      if (Array.isArray(wh) && wh[0] > 0 && wh[1] > 0) { im.width = wh[0]; im.height = wh[1]; }
      // 다 불러온 뒤에도, 바닥을 보고 있던 경우에만 다시 바닥으로
      im.addEventListener("load", () => { if (S.stick) scrollEnd(); });
      im.src = src; im.alt = "보낸 사진"; im.decoding = "async";
      b.append(im);
      b.addEventListener("click", () => openViewer(src));
      g.append(b);
    });
    return g;
  }
  function safeImage(x) { return typeof x === "string" && /^\/api\/images\/[A-Za-z0-9._-]{1,120}$/.test(x) ? x : null; }
  function safeUrl(x) {
    try { const u = new URL(String(x)); return /^https?:$/.test(u.protocol) ? u : null; } catch (e) { return null; }
  }
  // 4판: 손 도구가 카드 없이 거절된 것(보호 경로·먼저 깔아야 함·사진 없음) — 칩 대신 짧은 안내 상자(긴 글도 줄바꿈)
  function handRefuse(wrap, ev) {
    let box = wrap.querySelector(".hands");
    if (!box) { box = document.createElement("div"); box.className = "hands"; const gal = wrap.querySelector(".gallery"); if (gal) gal.after(box); else wrap.append(box); }
    const el = document.createElement("div"); el.className = "hand-refuse"; el.setAttribute("role", "status");
    el.append(svg(ICON.alert));
    const t = document.createElement("div"); t.className = "hand-refuse-in";
    const k = document.createElement("span"); k.className = "hand-refuse-k"; k.textContent = `${ev.label || "손 작업"} · ${S.confirmOn ? "카드를 띄우지 않았습니다" : "하지 않았습니다"}`;
    const m = document.createElement("p"); m.textContent = String(ev.summary || "");
    t.append(k, m);
    if (ev.more) t.append(lazyDetails("sf-more", "차선우에게 돌려준 말 펼치기", () => Object.assign(document.createElement("p"), { className: "sf-raw", textContent: String(ev.more) }), false));
    el.append(t); box.append(el);
  }
  // 칩 글: 요약이 도구 이름으로 시작하면 이름을 한 번만(「클링 · 클링 연결이 끊겼습니다」 → 「클링 연결이 끊겼습니다」),
  // 연결이 끊긴 안내에는 다음 할 일을 붙인다
  function chipText(label, summary) {
    if (!summary) return label;
    let t = String(summary).startsWith(label) ? String(summary) : `${label} · ${summary}`;
    if (/연결이 끊겼습니다$/.test(t)) t += " · 메인 PC 설정에서 다시 연결";
    return t;
  }
  function toolResult(wrap, ev) {
    if (!ev || typeof ev !== "object") return;
    if (ev.refused) { handRefuse(wrap, ev); return; }
    const chip = toolChip(wrap, ev.id, ev.tool);
    if (ev.quiet) { const box = chip.parentNode; chip.remove(); box.hidden = !box.childElementCount; return; }      // 까닭은 답 글이 말한다
    chip.disabled = false;
    const label = ev.label || TOOL_LABEL[ev.tool] || "도구";
    if (ev.tool === "method_shelf" && (ev.ok !== false || chip.dataset.said)) {
      const [rank, text] = ev.ok === false ? [-1, ""] : methodText(ev.summary);
      if (rank >= Number(chip.dataset.method)) { chip.dataset.method = String(rank); chip.dataset.said = text; }
      chip.className = "tchip done";
      chip.disabled = true;
      chipFace(chip, ICON.method_shelf, chip.dataset.said || text);
      return;
    }
    if (ev.ok === false) {
      chip.className = "tchip fail";
      chip.disabled = true;
      chipFace(chip, ICON.alert, chipText(label, ev.summary || "도구가 응답하지 않았습니다"));
      return;
    }
    const sources = (Array.isArray(ev.sources) ? ev.sources : []).map((s) => ({ s, u: safeUrl(s && s.url) })).filter((x) => x.u);
    chip.className = "tchip done";
    chipFace(chip, toolIcon(ev.tool), chipText(label, ev.summary), sources.length ? "chev" : null);
    if (sources.length) {
      const ul = document.createElement("ul");
      ul.className = "tsrc";
      ul.hidden = true;
      ul.id = "src" + Math.random().toString(36).slice(2, 9);
      for (const { s, u } of sources) {
        const li = document.createElement("li");
        const a = document.createElement("a");
        a.href = u.href;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        const t = document.createElement("span"); t.className = "src-title"; t.textContent = (s.title && String(s.title)) || u.hostname;
        const h = document.createElement("span"); h.className = "src-host"; h.textContent = u.hostname.replace(/^www\./, "");
        a.append(t, h);
        li.append(a);
        ul.append(li);
      }
      wrap.querySelector(".tsrc-wrap").append(ul);
      chip.setAttribute("aria-expanded", "false");
      chip.setAttribute("aria-controls", ul.id);
      chip.onclick = () => {
        const open = chip.getAttribute("aria-expanded") !== "true";
        chip.setAttribute("aria-expanded", open ? "true" : "false");
        ul.hidden = !open;
      };
    } else {
      chip.disabled = true;
    }
    const imgs = (Array.isArray(ev.images) ? ev.images : []).map(safeImage).filter(Boolean);
    if (imgs.length) {
      const gal = wrap.querySelector(".gallery");
      const wh = Array.isArray(ev.image_sizes) ? ev.image_sizes : [];
      for (const [i, src] of imgs.entries()) {
        const b = document.createElement("button");
        b.type = "button";
        b.setAttribute("aria-label", "그림 크게 보기");
        const [w, h] = Array.isArray(wh[i]) ? wh[i].map(Number) : [];
        const fit = (x, y) => { const r = x > 0 && y > 0 ? x / y : 1; b.style.setProperty("--r", r.toFixed(4)); b.classList.toggle("wide", r > 1.15); b.classList.toggle("tall", r < 0.9);
          gal.classList.toggle("tall", ![...gal.children].some((c) => !c.classList.contains("tall"))); };
        fit(w, h);      // 그림이 오기 전에 자리를 잡는다(글이 밀려나지 않게). 옛 답처럼 크기를 모르면 정사각 자리부터
        const im = document.createElement("img");
        im.src = src; im.alt = "차선우 특보가 만든 그림"; im.loading = "lazy";
        im.addEventListener("load", () => { fit(im.naturalWidth, im.naturalHeight); if (S.stick) scrollEnd(); });
        b.append(im);
        b.addEventListener("click", () => openViewer(src));
        if (ev.good === true) gal.insertBefore(b, gal.children[i] || null);      // 다시 그려 전신이 된 그림을 먼저 보인다
        else gal.append(b);
      }
      gal.classList.toggle("single", gal.children.length === 1);
      gal.classList.toggle("many", gal.children.length > 2);
      gal.classList.toggle("tall", ![...gal.children].some((c) => !c.classList.contains("tall")));
      gal.style.setProperty("--n", Math.min(4, gal.children.length));
      gal.hidden = false;
      if (typeof ev.made_with === "string" && ev.made_with) {      // 결정 46: 무엇으로 그렸나 — 그림 바로 아래 한 줄(여러 번 그렸으면 다른 이름만 더한다)
        let n = gal.nextElementSibling;
        if (!n || !n.classList.contains("made-with")) { n = document.createElement("p"); n.className = "made-with"; n.dataset.names = "[]"; gal.after(n); }
        const names = JSON.parse(n.dataset.names);
        if (!names.includes(ev.made_with)) names.push(ev.made_with);
        n.dataset.names = JSON.stringify(names); n.textContent = "그린 모델: " + names.join(", ");
      }
    }
  }

  // ---------------- 9판 크롬 손: 화면 사진 작게 + 주소 + 한 줄 요약 ----------------
  function safeShot(n) { return typeof n === "string" && /^bs_\d{8}_\d{6}_[0-9a-f]{8}\.jpg$/.test(n) ? "/api/browser-shots/" + n : null; }
  function shotButton(name) {
    const src = safeShot(name);
    if (!src) return null;
    const b = document.createElement("button"); b.type = "button"; b.className = "bshot"; b.setAttribute("aria-label", "크롬 화면 사진 크게 보기");
    const im = document.createElement("img"); im.src = src; im.alt = "크롬 화면"; im.decoding = "async";
    im.addEventListener("error", () => { b.disabled = true; b.textContent = ""; b.append(Object.assign(document.createElement("span"), { textContent: "오래된 사진이라 지웠습니다" })); });
    b.append(im); b.addEventListener("click", () => openViewer(src));
    return b;
  }
  function shotRow(x) {      // 사진 | 한 줄 요약 · 주소
    const row = document.createElement("div"); row.className = "bres";
    const b = shotButton(x.shot);
    if (b) row.append(b); else row.classList.add("noshot");
    const t = document.createElement("div"); t.className = "bres-t";
    const s = document.createElement("p"); s.className = "bres-sum"; s.textContent = x.summary || "화면 봄"; t.append(s);
    if (x.hint) { const g = document.createElement("p"); g.className = "bres-title"; g.textContent = x.hint; t.append(g); }
    if (x.open_fail) {      // 13판: 크롬이 안 뜬 카드 — 할 일 단추 하나, 원문은 펼칠 때만
      const b = Object.assign(document.createElement("button"), { type: "button", className: "mini primary bres-again", textContent: x.open_fail === "link" ? "다시 잇기" : "다시 열기" });
      b.addEventListener("click", async () => {
        if (x.open_fail === "link" && S.admin) {      // 결정 54: 메인 PC 화면에서는 짝을 새로 맺고 크롬까지 연 뒤에 이어 간다
          b.disabled = true; b.textContent = "잇는 중";
          try { const r = await api("PUT", "/api/browser-place", { again: true }); if (!(r.link || {}).on) { toast((r.link || {}).hint || "아직 이어지지 않았습니다"); return; } } catch (e) { toast("잇지 못했습니다"); return; } finally { b.disabled = false; b.textContent = "다시 잇기"; }
        }
        sayFromBand(S.convId, "크롬 다시 열어 줘");
      });
      if (!["own", "missing", "unlike"].includes(x.open_fail)) t.append(b);
      else if (!S.admin) { if (!String(x.hint || "").includes("메인 PC")) t.append(pcNote("place")); }
      else t.append(Object.assign(document.createElement("button"), { type: "button", className: "mini primary bres-again", textContent: "설정 열기", onclick: () => openModelKeys("place") }));      // 자리를 고쳐야 하는 까닭 — 다시 눌러도 같다
      if (x.open_fail === "link" && S.admin) t.append(Object.assign(document.createElement("button"), { type: "button", className: "mini bres-again", textContent: "넣는 법 보기", onclick: () => openModelKeys("place") }));
      if (x.raw) t.append(lazyDetails("hand-rawout", "원문 펼치기", () => rawPre(x.raw), false));
    }
    if (x.title && !String(x.summary || "").includes(x.title)) { const h = document.createElement("p"); h.className = "bres-title"; h.textContent = x.title; t.append(h); }
    if (x.url) { const u = document.createElement("p"); u.className = "bres-url"; u.append(oneLine(plainUrl(x.url))); t.append(u); }
    if (x.login) { const g = document.createElement("p"); g.className = "bres-login"; g.textContent = "로그인 화면입니다. 크롬 창에서 한 번 로그인하신 뒤, 여기에 「로그인했어」라고 말씀해 주세요. 이어서 하겠습니다."; t.append(g); }
    if (x.ask_pw) { const g = document.createElement("p"); g.className = "bres-login"; g.textContent = "비밀번호를 넣는 화면입니다. 크롬 창에서 직접 넣어 주세요."; t.append(g); }
    row.append(t);
    return row;
  }
  // xn-- 주소를 사람이 읽는 꼴로(브라우저 자체 기능이 없어 퓨니코드 풀이를 직접). 못 풀면 그대로
  function puny(s) {
    const out = []; let n = 128, i = 0, bias = 72; const k0 = s.lastIndexOf("-");
    for (const c of k0 > 0 ? s.slice(0, k0) : "") out.push(c.codePointAt(0));
    let first = true;
    for (let p = k0 > 0 ? k0 + 1 : 0; p < s.length;) {
      const old = i; let w = 1;
      for (let k = 36; ; k += 36) {
        const c = s.charCodeAt(p++), d = c - 48 < 10 && c >= 48 ? c - 22 : c - 97;
        if (!(d >= 0 && d < 36)) throw new Error("puny");
        i += d * w; const t = k <= bias ? 1 : k >= bias + 26 ? 26 : k - bias;
        if (d < t) break; w *= 36 - t;
      }
      const len = out.length + 1; let delta = first ? Math.floor((i - old) / 700) : (i - old) >> 1; first = false;
      delta += Math.floor(delta / len); let k = 0; while (delta > 455) { delta = Math.floor(delta / 35); k += 36; }
      bias = k + Math.floor((36 * delta) / (delta + 38)); n += Math.floor(i / len); i %= len; out.splice(i++, 0, n);
    }
    return String.fromCodePoint(...out);
  }
  function plainUrl(u) {
    const t = String(u || "").replace(/^https?:\/\//, "");
    const k = t.indexOf("/"), host = k < 0 ? t : t.slice(0, k);
    try { return host.split(".").map((x) => (x.startsWith("xn--") ? puny(x.slice(4).replace(/:\d+$/, "")) + (x.match(/:\d+$/) || [""])[0] : x)).join(".") + (k < 0 ? "" : t.slice(k)); } catch (e) { return t; }
  }
  function redLine(text) {
    const w = document.createElement("p"); w.className = "hand-warn red"; w.setAttribute("role", "alert");
    w.append(svg(ICON.alert), Object.assign(document.createElement("span"), { textContent: text }));
    return w;
  }
  function stopSiteBtn() {
    const b = document.createElement("button"); b.type = "button"; b.className = "bstop"; b.setAttribute("aria-label", "그만 · 사이트 허용 풀기");
    b.append(pauseGlyph(), Object.assign(document.createElement("span"), { textContent: "그만" }));
    b.addEventListener("click", async () => {
      b.disabled = true;
      try { await api("POST", "/api/browser/stop", { conv_id: S.convId }); toast(S.confirmOn ? "멈췄습니다 · 사이트 허용도 풀었습니다" : "멈췄습니다"); markSites([]); }
      catch (e) { b.disabled = false; if (e.status !== 401) toast("멈추지 못했습니다"); }
      bandPoll();
    });
    return b;
  }
  // 「허용 중」 표시와 「그만」 버튼은 지금 허용된 사이트에만(서버가 상태 띠와 함께 알려 준 목록)
  function markSites(list) {
    S.sites = Array.isArray(list) ? list : [];
    document.querySelectorAll("#chat [data-bsites]").forEach((el) => {
      const on = el.dataset.bsites.split(" ").some((h) => S.sites.includes(h));
      if (el.dataset.on === String(on)) return;
      el.dataset.on = String(on); el.textContent = "";
      if (on) el.append(Object.assign(document.createElement("span"), { className: "bopen-t", textContent: S.confirmOn ? "이 대화에서 허용 중" : "크롬 손 쓰는 중" }), stopSiteBtn());
      el.hidden = !on;
    });
  }
  function markSitesAgain() { document.querySelectorAll("#chat [data-bsites]").forEach((el) => { delete el.dataset.on; }); markSites(S.sites || []); }
  function openLine(hosts) {
    const el = document.createElement("div"); el.className = "bopen"; el.dataset.bsites = hosts.filter(Boolean).join(" "); el.hidden = true;
    requestAnimationFrame(() => markSites(S.sites || []));
    return el;
  }
  // 이어서 한 동작들: 카드 한 장에 마지막 화면만 크게, 앞의 동작은 「한 일 N가지」 안에
  function browserStep(wrap, step) {
    if (!step || typeof step !== "object") return;
    let box = wrap.querySelector(".hands");
    if (!box) { box = document.createElement("div"); box.className = "hands"; const gal = wrap.querySelector(".gallery"); if (gal) gal.after(box); else wrap.append(box); }
    let el = box.lastElementChild && box.lastElementChild.classList.contains("brun") ? box.lastElementChild : null;
    if (!el) { el = document.createElement("section"); el.className = "hand brun is-done"; el.setAttribute("aria-label", "크롬 손이 한 일"); el._steps = []; box.append(el); }
    el._steps.push(step);
    renderRun(el);
  }
  function runLive(el) {      // 아직 이어서 일하는 중인 카드인가(이 대화의 맨 끝 카드 + 띠가 「진행 중」)
    const all = document.querySelectorAll("#chat .brun");
    if (all[all.length - 1] !== el) return false;
    const m = el.closest(".msg"), ms = [...document.querySelectorAll("#msgs .msg")].filter((x) => !x.hidden);
    if (m && ms.indexOf(m) < ms.length - 1) return false;      // 뒤에 답·카드·새 말이 이미 붙음 = 끝난 일
    if (S.streaming || (B.st && B.st.state === "running" && B.st.conv_id === S.convId)) return true;
    return !!el._grewAt && el._grewAt > (B.stAt || 0);      // 띠 소식보다 나중에 자란 카드 = 아직 하는 중(끝났는지는 다음 띠 소식이 말해 줌)
  }
  function refreshLive() {
    document.querySelectorAll("#chat .brun").forEach((el) => { if (el._steps && el.dataset.live !== String(runLive(el))) renderRun(el); });
  }
  function renderRun(el) {
    const st = el._steps, last = st[st.length - 1], onSite = st.filter((x) => x.fn !== "browser_calc" && !x.stale).length, sums = st.filter((x) => x.fn === "browser_calc").length;      // 계산과, 하지 않고 다시 본 것은 사이트에서 한 일로 세지 않는다
    const seen = [...st].reverse().find((x) => x.shot) || last;
    const wasOpen = !!el.querySelector(".brun-all[open]");
    el.textContent = "";
    if (st.some((x) => x.google)) el.append(redLine("회사 구글 화면입니다"));
    const body = document.createElement("div"); body.className = "hand-body";
    const top = document.createElement("div"); top.className = "hand-top";
    const k = document.createElement("span"); k.className = "hand-kicker";
    k.append(svg(ICON.globe), Object.assign(document.createElement("span"), { textContent: "크롬 손이 한 일" }));
    top.append(k, Object.assign(document.createElement("span"), { className: "hand-state", textContent: `${onSite || st.length}가지` }));
    // 끝난 카드의 굵은 줄 = 어디서 몇 가지를 했는지. 하는 중이면 지금 하는 일
    const place = (([...st].reverse().find((x) => x.title) || {}).title || "").trim();
    const sumT = st.length === 1 || last.login || !last.ok ? last.summary : runLive(el) ? `지금 · ${last.summary}` : onSite ? `${place || "크롬"}에서 ${onSite}가지를 했습니다${sums ? ` · 계산 ${sums}번` : ""}` : last.summary;
    el.dataset.live = String(runLive(el));
    body.append(top, shotRow(Object.assign({}, seen, { summary: sumT, login: last.login, ask_pw: last.ask_pw, hint: last.hint })));
    if (st.length > 1) body.append(lazyDetails("hand-out brun-all", "한 일 모두 펼치기", () => {
      const ol = document.createElement("ol"); ol.className = "brun-list";
      for (const x of st) { const li = document.createElement("li"); if (!x.ok) li.className = "bad"; li.textContent = (x.ok ? "" : "안 됨 · ") + x.summary; ol.append(li); }
      return ol;
    }, wasOpen));
    body.append(openLine([...new Set(st.map((x) => x.host))]));
    el.append(body);
  }
  // 고리가 일하는 동안 같은 말(한 일 카드)이 자라면 그 카드만 새로 그린다
  async function refreshRun(mid) {
    const w = document.querySelector(`#msgs .msg[data-mid="${CSS.escape(String(mid))}"]`);
    if (!w) return;
    try {
      const c = await api("GET", `/api/conversations/${S.convId}`);
      const m = (c.messages || []).find((x) => x.id === mid);
      if (!m || c.id !== S.convId) return;
      const el = w.querySelector(".brun");
      const steps = (m.tools || []).filter((t) => t && t.type === "browser");
      if (el && steps.length) { if (steps.length > el._steps.length) el._grewAt = Date.now(); el._steps = steps; renderRun(el); scrollEnd(); }
    } catch (e) { /* 다음 확인 때 */ }
  }
  function siteNames(b) {
    const l = Array.isArray(b.names) && b.names.length ? b.names : [{ show: b.site || "" }];
    return l.filter((x) => x && x.show);
  }
  // 끝난 카드의 윗줄: 사이트로 나갔는지 안 나갔는지. 앱이 센 수(sent)로만 말하고, 모르면 모른다고 적는다
  function sentLine(h) {
    const b = h.browser || {}, w = document.createElement("p"), n = Number(b.sent) || 0;
    const ok = n > 0 && h.status !== "canceled";
    const none = h.status === "canceled" || b.gone || b.not_done;
    w.className = "hand-warn " + (ok ? "sent" : "nosent");
    const t = ok ? "사이트로 보냈습니다" + (Number(b.lost) ? ` · ${b.lost}건은 끊겨 보내지 않았습니다` : "") : none ? "사이트에 보내지 않았습니다" : "사이트에 보냈는지 확인하지 못했습니다";
    w.append(svg(ok ? ICON.check || ICON.globe : ICON.alert), Object.assign(document.createElement("span"), { textContent: t }));
    return w;
  }
  const heldAddr = (x) => { const t = plainUrl(x.site + x.path); try { return decodeURI(t); } catch (e) { return t; } };
  const hasDel = (b) => b.held.items.some((x) => x.kind === "지우기");
  function heldTitle(b, live, off, sent) {
    const n = b.held.n, d = hasDel(b);
    if (live) return d ? (n > 1 ? `지우기가 든 요청 ${n}건을 보낼까요` : "지울까요") : n > 1 ? `요청 ${n}건을 사이트로 보낼까요` : "사이트로 보낼까요";
    return (sent ? "보낸 요청" : "보내지 않은 요청") + (n > 1 ? ` ${n}건` : "");
  }
  // 세 줄이 넘는 글: 낱말 사이에서 끊고 「…」 + 「글 모두 펼치기」(펼치면 원문 전부)
  function fitWords(dd) {
    if (dd.classList.contains("open") || !dd.isConnected || !dd.clientWidth) return false;
    const full = dd._full; dd.textContent = full;
    const over = () => dd.scrollHeight > dd.clientHeight + 2;
    if (!over()) return false;
    const w = full.includes(" ") ? full.split(" ") : [...full], sep = full.includes(" ") ? " " : "";
    let a = 0, z = w.length;
    while (a < z) { const m = (a + z + 1) >> 1; dd.textContent = w.slice(0, m).join(sep) + " …"; if (over()) z = m - 1; else a = m; }
    if (!a) { const c = [...full]; let x = 0, y = c.length; while (x < y) { const m = (x + y + 1) >> 1; dd.textContent = c.slice(0, m).join("") + "…"; if (over()) y = m - 1; else x = m; } dd.textContent = c.slice(0, x).join("") + "…"; }
    else dd.textContent = w.slice(0, a).join(sep).replace(/[\s·›]+$/, "") + " …";
    return true;
  }
  function longLine(dd) {
    dd._full = dd.textContent; dd.dataset.long = "1";
    requestAnimationFrame(() => {
      if (!fitWords(dd)) return;
      const m = document.createElement("button"); m.type = "button"; m.className = "more"; m.textContent = "글 모두 펼치기";
      m.addEventListener("click", () => { const o = dd.classList.toggle("open"); m.textContent = o ? "접기" : "글 모두 펼치기"; if (o) dd.textContent = dd._full; else fitWords(dd); });
      dd.after(Object.assign(document.createElement("dt")), Object.assign(document.createElement("dd"), { className: "more-row" }));
      dd.nextElementSibling.nextElementSibling.append(m); keepWarn();
    });
  }
  addEventListener("resize", () => requestAnimationFrame(() => document.querySelectorAll("dd[data-long]").forEach((d) => { const r = d.nextElementSibling && d.nextElementSibling.nextElementSibling; if (!d._full) return; if (r && r.className === "more-row") fitWords(d); else if (d.scrollHeight > d.clientHeight + 2) longLine(d); })));
  // 9판: %EC%9C… 로 적힌 주소는 무엇이 나가는지 읽을 수 없다 → 풀어 읽은 글을 먼저 보이고 원래 주소는 목록 맨 아래에.
  //  덩어리마다 따로 풀어 한 곳이 깨져 있어도 나머지는 읽히고, 글 방향을 뒤집거나 안 보이는 글자는 □ 로 드러낸다
  function readAddr(u) {
    return String(u).replace(/(?:%[0-9a-f]{2})+/gi, (m) => { try { return decodeURIComponent(m); } catch (e) { return m; } })
      .replace(/[\u0000-\u001f\u007f-\u009f\u00ad\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]/g, "□");
  }
  // 사이트 이름은 줄 끝에서 쪼개지지 않게 한 덩어리로(폭보다 길 때만 접힘)
  function addrNodes(t) {
    const m = /^(https?:\/\/[^\/?#]*)(.*)$/is.exec(t);
    return m ? [Object.assign(document.createElement("span"), { className: "addr-host", textContent: m[1] }), m[2]] : [t];
  }
  function addrRows(dl, name, urls) {
    const add = (k, cls, v) => dl.append(Object.assign(document.createElement("dt"), { textContent: k }), Object.assign(document.createElement("dd"), { className: cls, textContent: v }));
    for (const u of urls) { add(name, "full", ""); dl.lastElementChild.append(...addrNodes(readAddr(u))); }
    // 원래 주소(%EC…)는 읽을 수 없는 글이라 접어 둔다
    return () => { const raw = urls.filter((u) => readAddr(u) !== u); if (raw.length) dl.append(lazyDetails("addr-raw", "원래 주소 펼치기", () => { const b = document.createElement("div"); for (const u of raw) b.append(Object.assign(document.createElement("p"), { className: "full", textContent: u })); return b; }, false)); };
  }
  // 화면이 바뀌어 다시 여쭙는 카드: 맨 위(접히지 않는 자리)에 아직 안 눌렀다는 것과 무엇이 달라졌는지
  function againLine(h, b) {
    const g = b.again && typeof b.again === "object" ? b.again : { n: Number(b.still) || 0, kind: "" };
    const grew = g.grew && g.kind !== "who", click = h.fn === "browser_click", many = g.n >= 2 && g.kind !== "who", no = click ? "누르지" : "하지";
    const w = document.createElement("div"); w.className = "hand-warn again"; w.setAttribute("role", "alert");
    const box = document.createElement("div"), p = (t, c) => box.append(Object.assign(document.createElement("p"), { textContent: t, className: c || "" }));
    p(many ? `${g.kind === "num" && !grew ? "숫자가" : "화면이"} 계속 바뀌어 ${no} 못했습니다. 크롬 창에서 직접 ${click ? "눌러" : "해"} 주세요` : `화면이 바뀌어 아직 ${no} 않았습니다`, "again-t");
    if (g.kind === "who") { p(`앞 카드: ${g.a}`); p(`지금: ${g.b}`, "now"); }
    else if (grew) p("목록에 새 줄이 생겼습니다");
    else if (g.kind === "num") p(many ? `${g.a} → ${g.b}` : `숫자만 바뀌었습니다: ${g.a} → ${g.b}`);
    else if (g.kind === "same") p("줄의 글은 그대로입니다. 화면을 만졌거나 둘레의 글이 바뀌었습니다");
    else p("대상을 다시 봐 주세요");
    if (b.unknown) p(b.unknown);      // 낮은 창에서도 접히지 않게 여기서 말한다(아래 칸에는 되풀이하지 않음)
    w.append(svg(ICON.alert), box);
    return w;
  }
  // 2분 안에 같은 버튼(같은 주소)의 요청을 이미 보냈을 때: 맨 위 노란 칸
  function justLine(b) {
    const w = document.createElement("div"); w.className = "hand-warn again just"; w.setAttribute("role", "alert");
    const at = b.just.indexOf(". "), box = document.createElement("div");
    box.append(Object.assign(document.createElement("p"), { className: "again-t", textContent: at < 0 ? b.just : b.just.slice(0, at) }));
    if (at >= 0) box.append(Object.assign(document.createElement("p"), { textContent: b.just.slice(at + 2) }));
    w.append(svg(ICON.alert), box);
    return w;
  }
  const giveUp = (b) => { const g = b && b.again && typeof b.again === "object" ? b.again : { n: Number(b && b.still) || 0, kind: "" }; return !!(b && b.again) && g.n >= 2 && g.kind !== "who"; };      // 눌러도 또 안 될 카드
  const riskAsk = (w) => `열기만 해도 ${w || "바뀔"} 수 있는 주소입니다`;
  // 「이 줄을 삭제할까요」: 무엇을 묻는지 제목만 보고 알게. 뜻이 뚜렷한 말만 풀어 쓰고 나머지는 버튼 글자 그대로
  function askTitle(b) {
    const t = String(b.target || "").trim(), m = /^(삭제|환불|탈퇴|차단|해지|폐기|초기화|정지|발송|승인|반려|거절|결제)(하기|처리)?$/.exec(t);
    if (b.row && m) return `이 줄을 ${m[1]}할까요`;
    return t ? `${b.row ? "이 줄의 " : ""}「${t}」 버튼을 누를까요` : "이 버튼을 누를까요";
  }
  const FACES = new Map();      // 카드에 보였던 대상(이 화면이 켜져 있는 동안만). 끝난 카드에 누구 것이었는지 — 서버·DB 에는 남기지 않으므로 새로 열면 없다
  function browserFace(body, h, b) {
    if (h.fn === "browser_click" && b.danger && !b.held) {
      if (h.status === "pending" && (b.row || b.about)) { FACES.delete(h.id); FACES.set(h.id, { row: b.row, about: b.about, unknown: b.unknown }); if (FACES.size > 40) FACES.delete(FACES.keys().next().value); }
      else if (FACES.has(h.id)) b = Object.assign({}, b, FACES.get(h.id));
    }
    const ask = h.status === "pending" && h.fn === "browser_click" && b.danger && !b.held && !b.retry && !b.confirm && !(b.hosts && b.hosts.length);
    const names = siteNames(b), live = h.status === "pending" || h.status === "running", off = h.status === "canceled";
    const sum = document.createElement("p"); sum.className = "hand-sum";
    const open = b.hosts && b.hosts.length;
    sum.append(Object.assign(document.createElement("span"), { className: "hand-sum-t",
      textContent: b.held && b.view && live ? "화면이 열리며 스스로 보내려 해서 막았습니다" : b.held ? heldTitle(b, live, off, h.browser && h.browser.sent > 0) : b.risky && live ? riskAsk(b.risk) : b.pwsite && live ? "이 사이트에 비밀번호를 넣을까요" : b.retry ? (live ? "다시 누를까요" : off ? "다시 누르지 않은 일" : "다시 누른 일") : open ? (live ? "이 사이트를 맡겨 주세요" : off ? "맡기지 않으신 사이트" : "맡기신 사이트") : (b.confirm ? "사이트가 다시 묻습니다 — 확인 누르기" : ask ? askTitle(b) : b.act) }));
    body.append(sum);
    if (open) {
      const s = document.createElement("div"); s.className = "bsite";      // 끝까지 다 보이게(긴 주소 끝을 가리면 비슷한 이름에 속음)
      for (const x of names) {
        s.append(Object.assign(document.createElement("p"), { className: "bsite-n", textContent: x.show }));
        if (x.real) s.append(Object.assign(document.createElement("p"), { className: "bsite-r", textContent: `실제 주소 ${x.real}` }));
        if (x.odd) s.append(Object.assign(document.createElement("p"), { className: "bsite-w", textContent: "비슷하게 생긴 다른 나라 글자가 섞인 주소입니다" }));
      }
      body.append(s);
      if (live) body.append(Object.assign(document.createElement("p"), { className: "bdesc", textContent: b.view ? "이번 대화 동안 보고 읽습니다(파일 받기 포함)" : "이번 대화 동안 보고·누르고·입력합니다" }));
    }
    const pwOne = b.pwsite && live && !open;      // 처음 비밀번호를 넣는 사이트: 주소는 여기 크게 한 번만
    if (pwOne) {
      const s = document.createElement("div"); s.className = "bsite pw";
      s.append(Object.assign(document.createElement("p"), { className: "bsite-k", textContent: "비밀번호를 넣을 사이트" }), Object.assign(document.createElement("p"), { className: "bsite-n", textContent: b.pwsite }));
      if (names.some((x) => x.odd)) s.append(Object.assign(document.createElement("p"), { className: "bsite-w", textContent: "비슷하게 생긴 다른 나라 글자가 섞인 주소입니다" }));
      body.append(s);
    }
    const dl = document.createElement("dl"); dl.className = "hand-face";
    const kv = (k, v, cls) => { if (!v) return; const dd = document.createElement("dd"); dd.textContent = v; if (cls) dd.className = cls; dl.append(Object.assign(document.createElement("dt"), { textContent: k, className: cls === "lo" ? "lo" : "" }), dd); };
    if (b.held) {
      if (live) body.append(Object.assign(document.createElement("p"), { className: "bdesc", textContent: "확인 카드가 켜져 있어 멈췄습니다. 설정에서 끄시면 바로 갑니다" }));
      if (live) body.append(Object.assign(document.createElement("p"), { className: "bdesc", textContent: b.view && !b.held.can_query ? "보기 전용 판이라 보내지 않습니다. 닫아 주세요" : b.held.can_query ? "찾아보기만 하는 일이면 「조회예요」를 눌러 주세요. 지금 보내고, 찾는 글·쪽수만 다른 같은 조회는 묻지 않습니다"
        : b.held.items.some((x) => x.kind) ? "되돌릴 수 없을 수 있어 나갈 때마다 여쭙니다" : "무슨 일을 하는 요청인지 알 수 없어 나갈 때마다 여쭙니다" }));
      kv(b.held.late ? "앞에서 한 일" : "한 일", b.act, "strong");
      const row = (x) => { const dd = document.createElement("dd"); dd.className = "addr"; dd.append(oneLine(heldAddr(x))); dl.append(Object.assign(document.createElement("dt"), { textContent: x.how }), dd); };
      b.held.items.slice(0, 2).forEach(row);
      const known = b.held.can_query || b.held.items.some((x) => x.kind);      // 이름을 모른다면서 이름을 보이지 않게
      const ops = known ? [...new Set(b.held.items.map((x) => x.op).filter(Boolean))].slice(0, 3) : [];
      if (b.held.n < 2) kv("작업 이름", ops.join(" · "));
      body.append(dl);
      if (b.held.n > 2) body.append(lazyDetails("hand-out held-all", `요청 ${b.held.n}건 모두 펼치기`, () => {
        const ol = document.createElement("ol"); ol.className = "brun-list";
        for (const x of b.held.items) ol.append(Object.assign(document.createElement("li"), { textContent: `${x.how} · ${heldAddr(x)}${known && x.op ? " · " + x.op : ""}` }));
        if (b.held.n > b.held.items.length) ol.append(Object.assign(document.createElement("li"), { textContent: `그 밖에 ${b.held.n - b.held.items.length}건` }));
        return ol;
      }, false));
      return;
    }
    if (b.retry) { if (live) kv("까닭", b.why, "warn"); kv(live ? "다시 할 일" : "한 일", b.act); }
    if (b.confirm) kv("물음", b.confirm[1], "warn");
    if (open && !(b.full && b.act === "사이트 열기")) kv(live ? "먼저 할 일" : off ? "하려던 일" : "먼저 한 일", b.act);      // 아래 「열 주소」 와 같은 말이면 한 번만
    if (b.full) { addrRows(dl, "열 주소", [b.full])(); dl.classList.add("web-face"); }      // 9판: 웹을 읽은 뒤 — 물음표 뒤까지 전부
    if (b.words && live) { kv("까닭", b.words, "why"); dl.classList.add("web-face"); }
    if (b.put) { kv("넣을 글", b.put, "full"); dl.classList.add("web-face"); }
    if (b.confirm) kv("누른 것", b.target || b.act);
    if (b.ask && !b.confirm) kv("물음", b.ask, "warn");
    if (b.send) {
      kv(live ? "보낼 글" : "넣은 글", b.send, "clamp");
      longLine(dl.lastElementChild);
    }
    if (b.field && !b.send) kv("어느 칸", b.field);
    // 「대상」 은 그 줄(번호·이름). 화면 제목은 아래 「화면」 으로. 줄이 없는 화면만 제목·둘레 글이 대상
    const pick = /(?:^| · )(골라 둔 것 \d+개\(.*\))$/.exec(b.about || ""), head = pick && b.row ? b.about.slice(0, pick.index) : b.about || "";
    const dim = !b.row && !!b.unknown;      // 줄 글도 이름도 못 읽음: 화면 제목을 대상으로 적지 않는다
    if (b.row || head && !dim) { kv("대상", b.row || head, "clamp"); longLine(dl.lastElementChild); }
    if (h.fn === "browser_click" && b.danger && !b.held && !live && !off && !b.row && !b.about) kv("대상", "고객 정보일 수 있어 기록에 남기지 않았습니다");
    const again = !!b.again && h.status === "pending";
    if (b.unknown && (dim || !again)) kv(dim ? "대상" : "확인", again ? "이름이나 번호를 읽지 못한 줄" : b.unknown, "warn");
    if (pick && b.row) { kv("고른 것", pick[1], "clamp"); longLine(dl.lastElementChild); }
    if (!open && !pwOne) kv("사이트", names.map((x) => x.show + (x.real ? ` (실제 주소 ${x.real})` : "")).join(" · "));
    const scr = b.row || dim ? [...new Set([head, b.page].filter(Boolean))].filter((x, i, l) => !l.some((y, j) => j !== i && y.includes(x))).join(" · ") : b.page;
    if (scr) { kv("화면", scr, b.send || again ? "lo" : "clamp"); if (!b.send && !again) longLine(dl.lastElementChild); }
    // 위의 붉은 줄·맨 윗줄과 같은 말이면 빼기
    if (b.danger && b.why && !b.confirm && !b.retry && !/^화면이 바뀌었습니다|^버튼 글자에 「/.test(b.why)) kv("이유", b.why, b.send ? "lo" : "");
    if (dl.children.length) body.append(dl);
  }

  // ---------------- 4판 손 도구: 실행 전 확인 카드 ----------------
  // 차선우가 손 도구를 부르면 서버는 실행하지 않고 카드만 만든다. 사용자이 ✅ 실행을 눌러야만 실행되고, ⏸ 취소면 아무 일도 없다.
  // ✅·⏸ 는 서버가 「비밀번호 + 허용된 기기 세션」이라고 알려 준 카드(can_approve)에만 그린다(서버도 같은 세션만 받는다).
  const HAND_ICON = { pc_run: ICON.term, pc_write_file: ICON.file, comfy_setup: ICON.down, comfy_edit: ICON.brush, comfy_video: ICON.film, brain_model: ICON.down, brain_compare: ICON.down, comfy_install: ICON.down, self_fix: ICON.brush, self_tool: ICON.tool, my_tool: ICON.tool,
    "": "M9 6.5h10.5M9 12h10.5M9 17.5h10.5M4.5 5.2h1.6v2.6H4.5zM4.5 10.7h1.6v2.6H4.5zM4.5 16.2h1.6v2.6H4.5z" };
  const V5_ICON = { kling: ICON.film, topview: ICON.spark, elevenlabs: ICON.wave, google: ICON.mail, media_edit: ICON.cut };
  const HAND_STATE = { pending: "확인 기다림", running: "실행 중", done: "끝남", failed: "실패", canceled: "취소함", stopped: "중단함" };
  const handPolls = new Map();
  function fmtBytes(n) {
    if (n == null || !isFinite(n)) return "알 수 없음";
    const u = [["GB", 1073741824], ["MB", 1048576], ["KB", 1024]];
    for (const [k, v] of u) if (n >= v) return (n / v).toFixed(1) + k;
    return n + "B";
  }
  // 6판 REWORK: 「취소」(아직 안 돈 카드)는 X 모양, 「중단」(도는 중)만 ⏸ 모양
  // 6판: 명령 여러 개를 한 카드에 — 읽기 묶음(batch) · 앱 확인을 붙인 옮기기(checked) · 앱이 만든 확인 카드(appcheck)
  const LIST_KINDS = ["batch", "checked", "appcheck"];
  function roleLabel(r) {
    if (r === "main") return "차선우 명령";
    if (/^before:/.test(r)) return "앱 확인 · 옮기기 전";
    if (/^after:/.test(r)) return "앱 확인 · 옮긴 뒤";
    return "앱 확인";
  }
  function cancelGlyph() {
    const s = pauseGlyph();
    s.querySelector("path").setAttribute("d", "M7 7l6 6M13 7l-6 6");
    return s;
  }
  function pauseGlyph(cls) {
    const ns = "http://www.w3.org/2000/svg";
    const s = document.createElementNS(ns, "svg");
    s.setAttribute("viewBox", "0 0 20 20"); s.setAttribute("class", cls || "glyph");
    s.setAttribute("role", "img"); s.setAttribute("aria-label", "⏸");
    const r = document.createElementNS(ns, "rect");
    r.setAttribute("x", "1.5"); r.setAttribute("y", "1.5"); r.setAttribute("width", "17"); r.setAttribute("height", "17"); r.setAttribute("rx", "5");
    const p = document.createElementNS(ns, "path"); p.setAttribute("d", "M8 6.5v7M12 6.5v7");
    s.append(r, p);
    return s;
  }
  function checkGlyph() {
    const ns = "http://www.w3.org/2000/svg";
    const s = document.createElementNS(ns, "svg");
    s.setAttribute("viewBox", "0 0 20 20"); s.setAttribute("class", "glyph ok");
    s.setAttribute("role", "img"); s.setAttribute("aria-label", "✅");
    const r = document.createElementNS(ns, "rect");
    r.setAttribute("x", "1.5"); r.setAttribute("y", "1.5"); r.setAttribute("width", "17"); r.setAttribute("height", "17"); r.setAttribute("rx", "5");
    const p = document.createElementNS(ns, "path"); p.setAttribute("d", "M6 10.3l2.7 2.7L14.2 7.4");
    s.append(r, p);
    return s;
  }
  function kv(dl, k, v, cls, isPath) {
    const dt = document.createElement("dt"); dt.textContent = k;
    const dd = document.createElement("dd"); if (cls) dd.className = cls;
    if (isPath) { dd.classList.add("path"); dd.append(oneLine(v)); } else dd.textContent = v;
    dl.append(dt, dd);
  }
  // 7판 B(가): 카드 안 경로·명령·옵션·파일 이름 글은 「한 줄 + 가로 밀기 + 끝 흐림(밀 수 있을 때만)」 하나의 문법(.one-line).
  //  줄바꿈 자체를 없앤다 — 낱말 중간 끊김·한두 글자 낙하가 생길 자리가 없다. 일반 한국어 문장은 줄바꿈하되 keep-all.
  //  oneLine(글) = 블록 한 줄 칸(명령 원문·실행 줄·대상 줄·실행 위치 줄) · renderPath(글) = 문장 속 경로·옵션 낱말만 한 줄 덩어리(inline)
  const FILE_WORD_RX = /^[\w.-]{2,}\.[A-Za-z][A-Za-z0-9]{1,11}[)\]」』,.:;…]*$/;
  function isPathWord(w) {
    if (w.length < 4) return false;
    if (/[A-Za-z]:[\\/]|^https?:\/\//.test(w)) return true;                       // 드라이브 경로 · 주소
    if (w.includes("\\") && /[A-Za-z가-힣]/.test(w)) return true;                    // \ 가 든 경로
    if (w.includes("/") && w.split("/").some((x) => /[A-Za-z]/.test(x)) && /[A-Za-z]{2,}/.test(w)) return true;   // /tmp/… (숫자 29/20,000 은 아님)
    return FILE_WORD_RX.test(w);                                                    // 파일 이름(확장자)
  }
  // 옵션(-Filter · (-LiteralPath) · --flag)·PowerShell 명령 이름(Get-ChildItem)도 한 덩어리
  const isCodeWord = (w) => isPathWord(w) || /(^|[(\[「])--?[A-Za-z]/.test(w) || /^[A-Z][a-z]+-[A-Z][A-Za-z]+/.test(w);
  function oneLine(text, cls) {
    const el = document.createElement("span"); el.className = "one-line" + (cls ? " " + cls : "");
    el.textContent = String(text == null ? "" : text).replace(/\s*\n\s*/g, " ");
    fadeSoon(el);
    return el;
  }
  function renderPath(v) {
    const f = document.createDocumentFragment();
    const toks = String(v == null ? "" : v).split(/(\s+)/).filter((x) => x !== "");
    // 경로·옵션 낱말(과 그 뒤에 붙는 짧은 끝 낱말 — 「… 옮기기」의 「기」 낙하 금지)은 한 줄 덩어리 하나로
    for (let i = 0; i < toks.length; i++) {
      const w = toks[i];
      if (/^\s+$/.test(w) || !isCodeWord(w)) { f.append(w); continue; }
      let txt = w;
      while (i + 2 < toks.length && /^\s+$/.test(toks[i + 1]) && isCodeWord(toks[i + 2])) { txt += " " + toks[i + 2]; i += 2; }
      // 경로 뒤 남은 말이 짧으면(「파일 목록 보기」 「옮기기」처럼 12자 안) 같은 덩어리로 — 꼬리 낱말 하나만 다음 줄로 떨어지지 않게
      const rest = toks.slice(i + 1).join("");
      if (rest.trim() && rest.trim().length <= 12 && !/[.!?。]\s*$/.test(w)) { txt += rest.replace(/\s+$/, ""); i = toks.length; }
      const k = document.createElement("span"); k.className = "one-line inl"; k.textContent = txt; fadeSoon(k);
      f.append(k);
    }
    return f;
  }
  // 끝 흐림: 밀 수 있는(넘친) 칸에만, 끝까지 밀면 걷는다. 칸 크기가 바뀌거나 밀 때마다 다시 잰다(공용 하나)
  const fadeRO = typeof ResizeObserver === "function" ? new ResizeObserver((es) => es.forEach((e) => fadeCheck(e.target))) : null;
  function fadeCheck(el) {
    if (!el || !el.isConnected) return;
    const open = el.classList.contains("open");
    const more = !open && el.scrollWidth - el.clientWidth - el.scrollLeft > 1;
    el.classList.toggle("can-more", more);
    el.classList.toggle("can-less", !open && el.scrollLeft > 1);
    moreBtn(el);
  }
  // 펼친 칸의 마지막 두 낱말 사이 띄어쓰기를 줄바꿈 없는 띄어쓰기로(「보여 주 / 기」·「주기」 한두 글자 낙하 금지). 접으면 원래대로
  function glueTail(el, on) {
    if (!on) { if (el._glue) { const [n, i] = el._glue; if (n.isConnected && n.data[i] === "\u00a0") n.data = n.data.slice(0, i) + " " + n.data.slice(i + 1); el._glue = null; } return; }
    const tw = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); let n, lastN = null;
    while ((n = tw.nextNode())) if (n.data.trim()) lastN = n;
    if (!lastN) return;
    const t = lastN.data.replace(/\s+$/, ""), i = t.lastIndexOf(" ");
    if (i > 0 && t.length - i - 1 <= 12) { lastN.data = lastN.data.slice(0, i) + "\u00a0" + lastN.data.slice(i + 1); el._glue = [lastN, i]; }
  }
  // 8판 r1: 한 줄 칸이 카드 폭보다 길면(끝 흐림) 바로 뒤에 「펼치기」 — 누르면 줄바꿈된 전체가 카드 안에 보이고 「접기」로 되돌림
  function moreBtn(el) {
    if (el.closest && el.closest("button")) return;
    const open = el.classList.contains("open");
    const need = open || el.classList.contains("can-more") || el.classList.contains("can-less");
    let b = el._moreBtn;
    if (!need && !b) return;
    if (!b) {
      b = document.createElement("button"); b.type = "button"; b.className = "ol-more";
      b.addEventListener("click", (e) => {
        e.preventDefault(); e.stopPropagation();
        el.classList.toggle("open"); el.scrollLeft = 0; glueTail(el, el.classList.contains("open")); fadeCheck(el);
      });
      el._moreBtn = b; el.after(b);
    }
    b.hidden = !need;
    b.textContent = open ? "접기" : "펼치기";
    b.setAttribute("aria-expanded", open ? "true" : "false");
  }
  function fadeSoon(el) {
    requestAnimationFrame(() => { fadeCheck(el); if (fadeRO && el.isConnected) fadeRO.observe(el); });
  }
  document.addEventListener("scroll", (e) => { const t = e.target; if (t && t.classList && t.classList.contains("one-line")) fadeCheck(t); }, true);
  // 화면에 새로 들어온 글자에서 경로·옵션 낱말을 찾아 renderPath 로 바꾼다 — 상태 띠·카드·실패 줄·확인 줄·완료 줄·표 전부 한 길.
  const PATH_SKIP = "pre, code, textarea, input, script, style, svg, .one-line, .nb, .note-more, .work-url, .nm, .web-face .full, [contenteditable]";
  function pathifyTree(root) {
    if (!root || root.nodeType !== 1 && root.nodeType !== 3) return;
    const nodes = [];
    if (root.nodeType === 3) nodes.push(root);
    else {
      if (root.closest && root.closest(PATH_SKIP)) return;
      const tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      let n; while ((n = tw.nextNode())) nodes.push(n);
    }
    for (const n of nodes) {
      const p = n.parentElement;
      if (!p || p.closest(PATH_SKIP)) continue;
      if (!n.data.split(/\s+/).some(isCodeWord)) continue;
      n.replaceWith(renderPath(n.data));
    }
  }
  function markOneLines(n) {    // 새로 붙은 한 줄 칸(.one-line·.hand-pre)은 흐림을 다시 잰다(접힌 칸을 펼친 때 등)
    if (n.nodeType !== 1) return;
    const els = n.matches(".one-line, .hand-pre") ? [n] : n.querySelectorAll(".one-line, .hand-pre");
    els.forEach((el) => fadeSoon(el));
  }
  new MutationObserver((ms) => {
    for (const m of ms) {
      if (m.type === "characterData") { pathifyTree(m.target); continue; }
      for (const n of m.addedNodes) { pathifyTree(n); if (n.isConnected) markOneLines(n); }
    }
  }).observe(document.documentElement, { childList: true, subtree: true, characterData: true });
  document.addEventListener("toggle", (e) => { if (e.target && e.target.open) e.target.querySelectorAll(".one-line, .hand-pre").forEach(fadeSoon); }, true);

  function rawPre(text) {
    if (String(text == null ? "" : text).trim() === "(출력 없음)") {   // 7판 r2: 고정폭 칸 안 한국어가 벌어져 보이지 않게
      return Object.assign(document.createElement("p"), { className: "hand-noout", textContent: "출력 없음" });
    }
    const pre = document.createElement("pre"); pre.className = "hand-pre one-line blk";   // 줄마다 한 줄(접지 않음) + 끝 흐림
    const code = document.createElement("code"); code.textContent = text;
    pre.append(code);
    return pre;
  }
  // 「원문 펼치기」 안: 도구마다 카드에 꼭 보여야 할 것(명령 원문 전체 · 경로·크기·앞부분 · 주소·크기·저장 경로 · git 주소 · 사진·프롬프트·강도)
  function handRaw(h) {
    const box = document.createElement("div"); box.className = "hand-raw-in";
    const a = h.args || {}, p = h.plan || {};
    const dl = document.createElement("dl"); dl.className = "hand-kv";
    if (p.v5) {   // 5판 카드: 서버가 정한 줄(예상 크레딧·받는 사람·파일 이름 원문 등) + 명령·주소 원문
      // 같은 이름 줄은 한 번만.
      // 값이 다른 줄 안에 이미 들어 있으면 빼고, 아니면 「 · 」로 이어 한 줄. 경고(warn) 결은 남긴다
      const rows = [], src = Array.isArray(p.v5.rows) ? p.v5.rows : [];
      for (const r of src) {
        if (!Array.isArray(r)) continue;
        const k = String(r[0]), v = String(r[1] == null ? "" : r[1]), warn = r[2] === "warn";
        const same = rows.find((x) => x.k === k);
        if (!same) { rows.push({ k, v, warn }); continue; }
        if (!same.v.includes(v) && !v.includes(same.v)) same.v = warn ? `${v} · ${same.v}` : `${same.v} · ${v}`;
        else if (v.length > same.v.length) same.v = v;
        same.warn = same.warn || warn;
      }
      for (const x of rows) kv(dl, x.k, x.v, x.warn ? "warn" : "");
      box.append(dl);
      if (p.v5.raw) { const cap = document.createElement("p"); cap.className = "hand-cap"; cap.textContent = p.v5.kind === "download" ? "주소 원문" : "명령 원문"; box.append(cap, rawPre(p.v5.raw)); }
      return box;
    }
    if (h.kind === "continue") {
      const ol = document.createElement("ol"); ol.className = "hand-list";
      // 남은 일도 카드 굵은 줄과 같은 쉬운 한국어로(그 아래 작게 원문)
      for (const c of Array.isArray(a) ? a : []) {
        const li = document.createElement("li");
        const b = document.createElement("b"); b.textContent = c.reading || c.label || "손 작업";
        const t = document.createElement("span"); t.append(renderPath(c.brief || ""));
        li.append(b, t); ol.append(li);
      }
      box.append(ol);
      const n = document.createElement("p"); n.className = "hand-note";
      n.textContent = "「계속」을 누르면 이 일들이 카드로 하나씩 다시 뜹니다. 그 카드마다 「실행」을 또 눌러야 실행됩니다.";
      box.append(n);
      return box;
    }
    if (LIST_KINDS.includes(h.kind)) {
      kv(dl, "작업 폴더", p.cwd || "손 폴더", "", true);
      kv(dl, h.kind === "batch" ? "묶음" : "명령", h.kind === "batch" ? `읽기만 하는 명령 ${(Array.isArray(a) ? a : []).length}개 · ✅ 한 번에 하나씩 차례로`
        : `${(Array.isArray(a) ? a : []).length}개 · ✅ 한 번에 하나씩 차례로 · 앱 확인 명령은 읽기만(-LiteralPath)`);
      box.append(dl);
      (Array.isArray(a) ? a : []).forEach((c, i) => {
        const cap = document.createElement("p"); cap.className = "hand-cap"; cap.textContent = `명령 ${i + 1} 원문` + (c.role ? ` · ${roleLabel(c.role)}` : "");
        box.append(cap, rawPre(c.command || ""));
      });
      return box;
    }
    if (h.fn === "pc_run") {
      kv(dl, "작업 폴더", p.cwd || "손 폴더", "", true);
      kv(dl, "시간 상한", `${p.timeout_min || 10}분 · 출력 앞 8천 자`);
      box.append(dl, rawPre(a.command || ""));
    } else if (h.fn === "pc_write_file") {
      kv(dl, "경로", p.target || a.path || "", "", true);
      kv(dl, "크기", `${Number(p.bytes || 0).toLocaleString("ko-KR")}바이트${p.exists ? " · 이미 있는 파일을 덮어씀" : " · 새 파일"}`, p.exists ? "warn" : "");
      box.append(dl);
      const cap = document.createElement("p"); cap.className = "hand-cap"; cap.textContent = a.content_cut ? "앞부분 미리 보기" : "내용";
      box.append(cap, rawPre(a.content || ""));
    } else if (h.fn === "comfy_setup" && a.action === "prepare_people") {
      const pp = p.prep || { nodes: [], models: [] };
      (pp.nodes || []).forEach((n) => kv(dl, "받을 부품", `${n.ko || "그림 엔진 부품"} (판 고정)`));
      (pp.models || []).forEach((m) => kv(dl, "받을 모델", `${m.ko || "찾기 모델"} (지문 확인)`));
      box.append(dl);
    } else if (h.fn === "comfy_setup") {
      if (p.action === "download_model") {
        kv(dl, "주소", p.url || a.url || "", "", true);
        kv(dl, "크기", p.size ? fmtBytes(p.size) : "받기 시작하면 표시");
        kv(dl, "저장 경로", p.target || "", "", true);
      } else if (p.action === "download_video_models") {
        kv(dl, "저장 폴더", p.folder || "", "", true);
        if (p.labels_line) kv(dl, "묶음", p.labels_line);
        if (p.raw_line) kv(dl, "받는 방법", p.raw_line);
        (p.rows || []).forEach((r) => kv(dl, String(r[1]), String(r[0]), "", true));
      } else if (p.action === "save_workflow") {
        kv(dl, "저장 경로", p.target || "", "", true);
        kv(dl, "크기", `${Number(p.bytes || 0).toLocaleString("ko-KR")}바이트 · 노드 ${p.nodes || 0}개${p.exists ? " · 덮어씀" : ""}`, p.exists ? "warn" : "");
        box.append(dl, rawPre(p.preview || ""));
        return box;
      } else {
        kv(dl, "git 주소", p.git_url || a.git_url || "", "", true);
        kv(dl, "설치 위치", p.target || "", "", true);
      }
      box.append(dl);
    } else if (MODEL_FNS.includes(h.fn)) {
      (p.rows || []).forEach((r) => kv(dl, String(r[0]), String(r[1]), "", /[\\/]/.test(String(r[1]))));
      box.append(dl);
    } else if (h.fn === "comfy_video") {
      (p.raw_rows || []).forEach((r) => kv(dl, String(r[0]), String(r[1])));
      if (a.image) kv(dl, "첫 그림 파일", String(a.image).replace(/^attach:/, ""), "", true);
      if (a.video) kv(dl, "마무리할 파일", String(a.video), "", true);
      (Array.isArray(h.videos) ? h.videos : []).forEach((v) => kv(dl, "저장한 파일", String(v.name || ""), "", true));
      if (a.prompt) kv(dl, "움직임 설명", String(a.prompt));
      (Array.isArray(a.loras) ? a.loras : []).forEach((x) => kv(dl, "LoRA", `${(x && x.name) || x}${x && x.strength != null ? " · 세기 " + x.strength : ""}`));
      box.append(dl);
    } else if (h.fn === "comfy_edit") {
      // 8판 r1: 쉬운 한국어만 — 사용자 말 · 바꾸는 정도(숫자 없이). 엔진에 보낼 영어 설명·워크플로 파일 이름은 카드에 안 보임
      kv(dl, "고칠 내용", a.prompt ? (p.ask || "넣은 사진을 고쳐 그립니다") : "그림은 그대로 · 글자만 바꿈");
      kv(dl, "바꾸는 정도", a.prompt ? (p.strength_plain || "보통으로 바꿈") : "그림은 그대로");
      box.append(dl);
      const src = safePhoto(p.photo);
      if (src) {
        const b = document.createElement("button"); b.type = "button"; b.className = "hand-photo";
        b.setAttribute("aria-label", "고칠 사진 크게 보기");
        const im = document.createElement("img"); im.src = src; im.alt = "고칠 사진"; im.loading = "lazy";
        b.append(im); b.addEventListener("click", () => openViewer(src));
        box.append(b);
      }
    }
    return box;
  }
  // 접힌 칸 안의 글은 펼칠 때만 만든다(접힌 채로 숨은 글이 자리를 차지하지 않게 — 겹침 검수와 화면 읽기 기준을 같게)
  function lazyDetails(cls, label, build, open) {
    const d = document.createElement("details"); d.className = cls;
    const sm = document.createElement("summary");
    const st = document.createElement("span"); st.textContent = label;
    sm.append(svg(ICON.chevR), st);
    d.append(sm);
    const fill = () => {
      st.textContent = d.open ? label.replace(/펼치기|자세히 보기/, "접기") : label;
      const old = d.querySelector(":scope > .lazy");
      if (d.open && !old) { const c = build(); c.classList.add("lazy"); d.append(c); }
      else if (!d.open && old) old.remove();
    };
    d.addEventListener("toggle", fill);
    if (open) { d.open = true; fill(); }
    return d;
  }
  // 7판 A: 모델 받기 진행 한 줄 — 몇 % · 받은 크기/전체 · 속도
  // 두뇌 모델(brain_model) · 그림 엔진 설치(comfy_install) — 진행 칩 「모델 받는 중 3.2 / 16.4 GB · 약 12분 남음」과 끝난 단계 목록
  const MODEL_FNS = ["brain_model", "brain_compare", "comfy_install", "self_fix", "self_tool"];
  // 스스로 고치기 카드: 파일마다 「전 → 후」 앞 20줄 · 설정 칸 · 만드는 도구의 코드 전체
  const SELF_FNS = ["self_fix", "self_tool", "my_tool"];
  // ⟨숨은 글자 200B⟩ · ⟨빈칸 40개⟩ · ⟨앞 120자는 그대로⟩ 는 앱이 붙인 표시라 다른 색으로
  function sfText(el, t) {
    for (const x of String(t).split(/(⟨[^⟨⟩]{1,24}⟩)/)) if (x) el.append(/^⟨.*⟩$/.test(x) ? Object.assign(document.createElement("mark"), { className: /숨은 글자|빈칸/.test(x) ? "odd" : "", textContent: x }) : x);
    return el;
  }
  function selfRows(rows) {
    const box = document.createElement("div"); box.className = "sf-rows";
    const pad = Math.min(...(rows || []).filter((r) => String(r[2]).trim()).map((r) => /^ */.exec(r[2])[0].length), 99);      // 모두 똑같이 들여 쓴 만큼은 뺀다
    for (const r of rows || []) {
      const add = r[0] === "+", p = document.createElement("p"); p.className = add ? "add" : "del";
      p.append(Object.assign(document.createElement("b"), { textContent: add ? "후" : "전" }), sfText(document.createElement("code"), String(r[2]).trim() ? String(r[2]).slice(pad) : "(빈 줄)"));
      box.append(p);
    }
    return box;
  }
  // 앞은 쉬운 말(글의 전·후, 설정의 한국어 이름과 단위, 「화면 모양 파일 1곳」), 그 아래 영어 파일 이름과 코드 원문
  function selfFace(body, h) {
    const s = (h.plan && h.plan.self) || {}, wrap = document.createElement("div"); wrap.className = "self-face";
    const plain = document.createElement("div"); plain.className = "sf-plain";
    const head = (t) => plain.append(Object.assign(document.createElement("p"), { className: "sf-what", textContent: t }));
    const pair = (a, b) => plain.append(selfRows([["-", 0, a], ["+", 0, b]]));
    for (const r of s.settings || []) { head(r.ko || r.key); pair(r.before, r.after); }
    for (const f of s.files || []) { const w = f.plain || {}; if ((w.pairs || []).length) { head(w.label); w.pairs.forEach((x) => pair(x[0], x[1])); } else if (w.label) head(w.label + (f.new ? "" : "을 바꿉니다")); }
    if (plain.children.length) wrap.append(plain);
    if ((s.files || []).length || (s.settings || []).length) wrap.append(Object.assign(document.createElement("p"), { className: "sf-cap", textContent: "원문" }));
    for (const f of s.files || []) {
      const sec = document.createElement("section"), cap = document.createElement("p"); cap.className = "sf-file";
      cap.append(oneLine(f.file), Object.assign(document.createElement("span"), { textContent: f.new ? "새 파일" : `${f.rows.length ? f.rows[0][1] : ""}번째 줄부터` + (f.rows.length + f.more > 6 ? ` · 모두 ${f.rows.length + f.more}줄` : "") }));
      sec.append(cap, selfRows(f.rows));
      if (f.more) sec.append(lazyDetails("sf-more", `나머지 ${f.more}줄 펼치기`, () => selfRows(f.all), false));
      wrap.append(sec);
    }
    for (const r of s.settings || []) {
      const p = document.createElement("p"); p.className = "sf-key"; p.append(oneLine(r.key)); p.append(sfText(document.createElement("span"), `${r.raw[0]} → ${r.raw[1]}`)); wrap.append(p);
    }
    if (s.code) {
      const mk = () => { const p = document.createElement("pre"); p.className = "sf-code"; p.tabIndex = 0; p.append(sfText(document.createElement("code"), s.code)); return p; };
      if (s.fold) wrap.append(lazyDetails("sf-more", "도구 코드 펼치기", mk, false));
      else wrap.append(Object.assign(document.createElement("p"), { className: "sf-cap", textContent: `코드 전체 · ${s.code.replace(/\n$/, "").split("\n").length}줄` }), mk());
    }
    if (wrap.children.length) body.append(wrap);
  }
  // 안 됐을 때: 까닭(한국어) → 하실 말씀. 영어 원문은 접어 둔다
  function selfWhy(h) {
    const w = h.why, box = document.createElement("div"); box.className = "sf-why";
    box.append(Object.assign(document.createElement("p"), { textContent: `까닭: ${w.ko}` }), Object.assign(document.createElement("p"), { className: "say", textContent: w.say }));
    if (w.raw) box.append(lazyDetails("sf-more", "까닭 원문 펼치기", () => Object.assign(document.createElement("p"), { className: "sf-raw", textContent: w.raw }), false));
    return box;
  }
  // 끝난 고침: 「화면 새로 고치기」(글·모양만 바뀌었을 때) · 「되돌리기」(두뇌 없이, 확인 한 번 뒤 바로)
  function laterLine(s) {
    const n = Number(s.later_n) || 0, t = (s.later || []).map((x) => `「${x}」`);
    return !n ? "" : n <= t.length ? ` 그 뒤에 고친 ${t.join(" · ")}도 함께 되돌아갑니다.` : ` 그 뒤에 고친 ${t.join(" · ")} 밖에 ${n - t.length}가지도 함께 되돌아갑니다.`;
  }
  function selfDone(h) {
    const s = h.self || {}, box = document.createElement("div"); box.className = "sf-acts";
    const btn = (label, cls, go) => { const b = document.createElement("button"); b.type = "button"; b.className = "hand-block-btn " + cls; b.textContent = label; b.addEventListener("click", () => go(b)); box.append(b); };
    if (s.n) box.append(Object.assign(document.createElement("p"), { className: "sf-no", textContent: `${s.n}번 고침` }));
    if (s.reload && s.state !== "undone") btn("화면 새로 고치기", "", () => location.reload());
    if (s.can_undo) btn("되돌리기", "ghost", async (b) => {
      const t = `「${h.summary}」 고치기 바로 전으로 돌아갑니다.` + laterLine(s) + (s.restart ? " 앱이 잠깐 꺼졌다 켜집니다." : "");
      if (await confirmSheet("전으로 되돌릴까요", t, "되돌리기")) selfUndo(h.id, b);
    });
    if (s.stuck) {      // 단추로는 못 되돌린다: 사라지는 알림이 아니라 카드 안에 다음 길까지
      const p = document.createElement("div"); p.className = "sf-why";
      p.append(Object.assign(document.createElement("p"), { textContent: s.stuck }));
      if ((s.stuck_files || []).length) p.append(lazyDetails("sf-more", `따로 바뀐 ${s.stuck_what || "파일"} 펼치기`, () => Object.assign(document.createElement("p"), { className: "sf-raw", textContent: s.stuck_files.join(" · ") }), false));
      box.append(p);
    }
    if (s.state === "undone") box.append(Object.assign(document.createElement("p"), { className: "hand-note", textContent: "되돌린 고침입니다." }));
    return box.children.length ? box : null;
  }
  async function selfUndo(id, b) {
    b.disabled = true;
    try {
      const h = await api("POST", `/api/hands/${id}/self-undo`, {});
      S.hands[String(h.id)] = h;
      const wrap = document.querySelector(`.hand[data-hid="${CSS.escape(String(id))}"]`), msg = wrap && wrap.closest(".msg");
      if (msg) { handCard(msg, h.id); requestAnimationFrame(() => jumpCard(S.convId, h.id)); }
      pollHand(h.id); toast("되돌리는 중입니다"); bandPoll();
    } catch (e) {
      b.disabled = false;
      if (e.status === 401) return;
      try { const h = await api("GET", `/api/hands/${id}`); updateHand(h); if (h.self && h.self.stuck) return; } catch (x) { /* 아래 알림으로 */ }
      toast(String((e.data && e.data.message) || "되돌리지 못했습니다").slice(0, 80));
    }
  }
  function fmtLeft(s) {
    if (s == null || !isFinite(s)) return "";
    if (s < 60) return "1분 안에 끝남";
    const m = Math.round(s / 60);
    return m < 60 ? `약 ${m}분 남음` : `약 ${Math.floor(m / 60)}시간${m % 60 ? ` ${m % 60}분` : ""} 남음`;
  }
  function dlChipText(g) {
    const u = (g.total || g.n) >= 1073741824 / 10 ? [1073741824, "GB"] : [1048576, "MB"];
    const f = (n) => (n / u[0]).toFixed(1);
    return [`${g.message || "모델 받는 중"} ${f(g.n || 0)}${g.total ? " / " + f(g.total) : ""} ${u[1]}`, fmtLeft(g.eta)].filter(Boolean).join(" · ");
  }
  function modelSteps(h) {
    const box = document.createElement("div"); box.className = "hand-steps";
    const steps = h.dl && Array.isArray(h.dl.steps) ? h.dl.steps : [];
    if (h.status === "done") box.append(Object.assign(document.createElement("p"), { className: "hand-dl", textContent: String(h.result || "").split("\n")[0] }));
    const ul = document.createElement("ul");
    for (const s of steps) {
      const li = document.createElement("li");
      const b = document.createElement("b"); b.textContent = s.name || "";
      const t = document.createElement("span"); t.append(renderPath(String(s.note || "")));
      li.append(b, t); ul.append(li);
    }
    if (steps.length) box.append(ul);
    if (h.dl && h.dl.next && (h.status === "failed" || h.status === "stopped")) box.append(Object.assign(document.createElement("p"), { className: "hand-next", textContent: h.dl.next }));
    const b = h.block;
    if (b && b.line) {
      const n = document.createElement("div"); n.className = "hand-block";
      const p = document.createElement("p"); p.className = "hand-block-line"; p.textContent = h.fn === "comfy_install" && b.why !== "vc" ? pcLine("", b.line) : b.line;
      const acts = document.createElement("div"); acts.className = "hand-block-acts";
      const btn = (label, go) => {
        const x = document.createElement("button"); x.type = "button"; x.className = "task-btn hand-page-btn";
        x.append(Object.assign(document.createElement("span"), { className: "in", textContent: label }));
        x.addEventListener("click", go); acts.append(x);
      };
      if (/^https?:\/\//.test(String(b.page || ""))) btn(b.button || "모델 페이지 열기", () => window.open(b.page, "_blank", "noopener,noreferrer"));
      if (h.fn === "comfy_install" && b.why !== "vc" && S.admin) btn("설정 바로 가기", () => openModelKeys());
      n.append(p, acts); box.append(n);
    }
    return box;
  }
  function dlProgText(g) {
    const pct = g.total ? Math.max(0, Math.min(100, Math.floor((g.n / g.total) * 100))) : null;
    return [g.message || "내려받는 중", pct != null ? `${pct}%` : "", g.total ? `${fmtBytes(g.n)} / ${fmtBytes(g.total)}` : fmtBytes(g.n),
      g.speed ? `${fmtBytes(g.speed)}/초` : "", g.eta != null ? fmtLeft(g.eta) : ""].filter(Boolean).join(" · ");
  }
  // 7판 A: 모델 받기 결과 — 막힘(동의 필요: 주소 + 다시 받기 / 열쇠: 설정 바로 가기) · 받은 크기·위치
  // 7판 r1: 동의 = 「허깅페이스 모델 페이지에서 사용 동의 버튼을 한 번 눌러 주세요」 + 「모델 페이지 열기」(멈춤 띠와 같은 모양)
  //  + 「동의한 뒤 다시 받기」 / 열쇠 = 사이트·경우별 한 줄 + 「설정 바로 가기」 + 「다시 받기」(열쇠를 넣거나 바꾼 뒤에만 살아 있음)
  function modelBlockBox(h) {
    const b = h.block || {};
    const box = document.createElement("div"); box.className = "hand-block";
    const line = document.createElement("p"); line.className = "hand-block-line";
    const acts = document.createElement("div"); acts.className = "hand-block-acts";
    const retry = (label, ok, hint) => {
      const r = document.createElement("button"); r.type = "button"; r.className = "hand-block-btn ghost"; r.textContent = label;
      r.disabled = !ok; if (!ok && hint) r.title = hint;
      if (ok) r.addEventListener("click", () => handRetry(h.id, r));
      acts.append(r);
    };
    if (b.why === "gated") {
      line.textContent = "허깅페이스 모델 페이지에서 사용 동의 버튼을 한 번 눌러 주세요";
      box.append(line);
      if (/^https?:\/\//.test(String(b.page || ""))) {
        const go = document.createElement("button"); go.type = "button"; go.className = "task-btn hand-page-btn";
        go.append(Object.assign(document.createElement("span"), { className: "in", textContent: "모델 페이지 열기" }));
        go.addEventListener("click", () => window.open(b.page, "_blank", "noopener,noreferrer"));
        acts.append(go);
      }
      retry("동의한 뒤 다시 받기", b.retry_ok !== false);
    } else {
      line.textContent = b.line || (b.why === "auth" ? "로그인이 필요한 주소라 받지 못했습니다" : "모델 사이트 열쇠를 설정에서 확인해 주세요");
      if (b.why !== "auth") line.textContent = pcLine(b.site, line.textContent);
      box.append(line);
      if (b.why !== "auth") {
        const g = document.createElement("button"); g.type = "button"; g.className = "task-btn hand-page-btn";
        g.append(Object.assign(document.createElement("span"), { className: "in", textContent: "설정 바로 가기" }));
        g.addEventListener("click", () => openModelKeys(b.site));
        if (S.admin) acts.append(g);
        retry("다시 받기", !!b.retry_ok, "열쇠를 넣거나 바꾼 뒤에 다시 받을 수 있습니다");
        const n = document.createElement("p"); n.className = "hand-block-note";
        n.textContent = b.retry_ok ? "열쇠를 저장했습니다 — 「다시 받기」를 눌러 주세요" : "열쇠를 넣거나 바꾸면 「다시 받기」가 켜집니다";
        box.append(acts, n);
        return box;
      }
    }
    if (acts.childNodes.length) box.append(acts);
    return box;
  }
  async function handRetry(id, btn) {
    btn.disabled = true;
    try {
      const h = await api("POST", `/api/hands/${id}/retry`, {});
      S.hands[String(h.id)] = h;
      const wrap = document.querySelector(`.hand[data-hid="${CSS.escape(String(id))}"]`);
      const msg = wrap && wrap.closest(".msg");
      if (msg) { handCard(msg, h.id); requestAnimationFrame(() => jumpCard(S.convId, h.id)); }
      if (h.status === "running") { pollHand(h.id); toast("다시 시작했습니다"); }
      else toast("새 카드를 띄웠습니다 · ✅ 를 눌러야 받습니다");
      bandPoll();
    } catch (e) {
      btn.disabled = false;
      const m = e.data && e.data.message;
      if (e.status !== 401) toast(m ? String(m).slice(0, 60) : "다시 받지 못했습니다");
    }
  }
  async function openModelKeys(site) {
    if ($("settings").hidden) await openSettings();
    const pc = $("connGroup").hidden, c = $(pc ? "pcOnlyCard" : site === "place" ? "placeCard" : "modelKeysCard");
    if (!c) return;
    c.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: c.offsetHeight > innerHeight * 0.7 ? "start" : "center" });
    c.classList.remove("flash"); void c.offsetWidth; c.classList.add("flash");
    if (!pc) setTimeout(() => { c.classList.remove("flash"); $(site === "place" ? ($("linkBox").hidden ? "placeIn" : "linkAgain") : site === "civitai" ? "cvKey" : "hfKey").focus({ preventScroll: true }); }, 600);
  }
  function plainWhere(t) {   // 8판 r1: 「실행: 컴퓨터 · 사용자 · 작업 폴더」 → 쉬운 말
    return String(t || "").replace(/^실행: 컴퓨터 /, "실행한 곳: ").replace(" · 사용자 ", " · 계정 ").replace(" · 작업 폴더 ", " · 폴더 ");
  }
  // 12판 영상 만들기 결과: 「5초 영상 12분 34초」 + 바로 재생. inCard = 만들기 카드 안(영상·까닭은 아래 결과 칸에 한 번만)
  function videoResult(h, inCard) {
    const ok = h.status === "done", box = document.createElement("div");
    box.className = "hand-res vres " + (ok ? "good" : "bad") + (h.summary === "완성본" ? " film" : "");
    const line = document.createElement("p"); line.className = "hand-res-line";
    const lines = String(h.result || "").split("\n").filter((x) => x.trim());
    const head = ok ? String(h.result_plain || h.result_summary || "영상이 나왔습니다") : h.status === "stopped" ? "영상 만들기를 중단했습니다" : `영상이 나오지 않았습니다${h.result_summary ? " · " + h.result_summary : ""}`;
    line.append(svg(ok ? ICON.check : ICON.alert), brandNb(document.createElement("span"), head));
    box.append(line);
    if (inCard) return box;
    const vs = Array.isArray(h.videos) ? h.videos : [];
    if (vs.length) box.append(videoList(vs, !!(h.plan && h.plan.pair)));
    // 첫 줄은 위에 이미 있음 · 둘째 줄(저장한 파일 이름)은 만들기 카드의 「원문 펼치기」 안에 — 남는 것은 알려 드릴 말
    const say = ok ? lines.slice(2) : h.status === "stopped" ? lines.map((t) => t.replace(/^중단했습니다\. /, "")) : lines;
    for (const t of say) box.append(brandNb(Object.assign(document.createElement("p"), { className: "hand-res-plain" }), t));
    if (h.raw && String(h.raw).trim()) box.append(lazyDetails("hand-rawout", "엔진이 적은 원문 펼치기", () => rawPre(h.raw), false));
    return box;
  }
  // 12판 받기 카드: 빠른 시험용 · 화질용 · 둘 다 가운데 고르기(크기와 한 줄 설명). 디스크가 모자라도 단추는 막지 않고 얼마를 비우면 되는지 적는다
  function setPick(h, el) {
    const cs = h.plan.choices, now = setOf(h), fits = cs.find((c) => !c.short), short = (cs.find((c) => c.sets === now) || {}).short;
    const g = document.createElement("div"); g.className = "vpick"; g.setAttribute("role", "radiogroup"); g.setAttribute("aria-label", "받을 묶음");
    for (const c of cs) {
      const b = document.createElement("button"); b.type = "button"; b.className = "vpick-b"; b.setAttribute("role", "radio"); b.setAttribute("aria-checked", String(c.sets === now));
      const t = document.createElement("span"); t.className = "vpick-t";
      t.append(Object.assign(document.createElement("b"), { textContent: c.label }), Object.assign(document.createElement("small"), { textContent: short && c === fits ? "이쪽은 지금 받을 수 있습니다" : c.about }));
      b.append(t, Object.assign(document.createElement("span"), { className: "vpick-n nb", textContent: c.size }));
      b.addEventListener("click", () => { S.setAsk = Object.assign(S.setAsk || {}, { [h.id]: c.sets }); renderHand(el, h); });
      g.append(b);
    }
    return g;
  }
  const setOf = (h) => (S.setAsk && S.setAsk[h.id]) || (h.args || {}).sets;
  const WORK_FNS = ["work_upload", "work_deploy"];
  // 올리기·배포가 끝남: 한 일 한 줄 + 주소(모두 보이게) + [열어 보기]
  function workDone(box, h) {
    const url = (String(h.result || "").match(/(?:저장소|주소): (https:\/\/(?:github\.com\/|[a-z0-9-]+(?:\.[a-z0-9-]+)*\.vercel\.app(?=\s|$))[^\s<>"']*)/i) || ["", ""])[1];      // 깃허브·버셀 주소만 누를 수 있다
    box.append(Object.assign(document.createElement("p"), { className: "hand-res-plain", textContent: h.result_summary || "" }));
    if (!url) box.append(Object.assign(document.createElement("p"), { className: "work-url", textContent: String(h.result || "").split("\n").slice(1).join(" ") }));
    if (url) {
      const link = (cls, text) => Object.assign(document.createElement("a"), { className: cls, href: url, target: "_blank", rel: "noopener noreferrer", textContent: text });
      const p = document.createElement("p"); p.className = "work-url"; p.append(link("", url.replace(/^https:\/\//, ""))); p.dataset.brand = ""; p.translate = false;
      const a = document.createElement("div"); a.className = "mf-next"; a.append(link("mini primary work-open", "열어 보기"));
      box.append(p, a);
    }
    box.append(lazyDetails("hand-rawout", "결과 원문 펼치기", () => rawPre(h.result), false));
    return box;
  }
  function handResultBox(h, inCard) {
    if (h.fn === "comfy_video") return videoResult(h, inCard);
    const box = document.createElement("div");
    const many = h.fn === "comfy_setup" && h.dl && Array.isArray(h.dl.items) && h.dl.items.length > 1, some = many && h.status !== "done" && h.dl.items.some((s) => s.state === "ok");
    box.className = "hand-res " + (h.status === "done" ? "good" : some ? "some" : "bad");
    const line = document.createElement("p"); line.className = "hand-res-line";
    const secs = h.seconds != null && !(h.browser && h.browser.held) && !(h.plan && h.plan.paid_key && h.status === "done") && !(h.fn === "comfy_setup" && h.status !== "done" && Number(h.seconds) < 1) && !(SELF_FNS.includes(h.fn) && Number(h.seconds) < 1) ? ` · ${h.seconds}초` : "";
    line.append(svg(h.status === "done" ? ICON.check : ICON.alert));
    const t = document.createElement("span");
    const heldBro = h.status === "done" && h.browser && h.browser.held;      // 결정 44: 사이트로 아직 안 나간 것은 「성공」 이 아니다
    if (heldBro) { box.className = "hand-res some"; line.textContent = ""; line.append(svg(ICON.alert)); }
    const head = heldBro ? "아직 보내지 않았습니다" : h.status === "done" ? (h.plan && h.plan.paid_key ? h.state_text || "끝남" : "성공") : (h.state_text || HAND_STATE[h.status] || "실패");
    // 6판 0절: 실패 원인 한 줄은 프로그램 출력에서 뽑은 오류 문장(error_line) — 모델 글 아님
    const cause = h.fn === "pc_run" && h.status !== "done" && h.error_line ? h.error_line : "";
    // 8판 r1: 「실패 · 실패(종료 코드 1)」 같은 같은 말 반복 없애고 쉬운 말로
    let rs = String(h.result_summary || "").replace(/^실패\(종료 코드 (-?\d+)\)$/, "프로그램이 오류로 끝남($1번)");
    if (rs.startsWith(head)) rs = rs.slice(head.length).replace(/^[\s·(]+/, "").replace(/\)$/, "");
    if (h.browser) rs = "";      // 크롬 손: 왜 안 됐는지는 아래 굵은 줄에 한 번만
    const extra = cause ? ` · ${cause}` : (rs && h.status !== "done" && rs !== head && !head.includes(rs) ? ` · ${rs}` : "");
    t.textContent = many && h.dl.head ? h.dl.head + secs : (h.source === "app" ? "앱 안내(명령 출력 아님) · " : "") + head + extra + secs;
    line.append(t);
    box.append(line);
    if (h.child_line && inCard) box.append(Object.assign(document.createElement("p"), { className: "hand-res-plain hand-engine", textContent: String(h.child_line) }));      // 결정 35: 아동 표시로 쓰지 않음·받지 않음
    if (h.swap_line && inCard) box.append(Object.assign(document.createElement("p"), { className: "hand-res-plain hand-engine", textContent: String(h.swap_line) }));      // 10판: 「그림 엔진을 켰습니다」 — 카드에 한 번만
    if (h.browser && typeof h.browser === "object") {      // 9판 크롬 손: 화면 사진 작게 + 주소 + 한 줄 요약
      if (h.browser.google) box.append(redLine("회사 구글 화면입니다"));
      box.append(shotRow(h.browser));
      return box;
    }
    if (WORK_FNS.includes(h.fn) && h.status === "done") return workDone(box, h);
    const av = h.app_verify;
    if (av && typeof av === "object") {   // 앱이 만든 확인 명령(-LiteralPath)의 판정 — 명령의 종료 코드와 따로
      const ok = av.state === true, pend = av.state === "pending";
      if (!ok && !pend && h.status === "done") {
        box.className = "hand-res bad";
        line.textContent = ""; line.append(svg(ICON.alert), Object.assign(document.createElement("span"), { textContent: "명령은 끝났지만 앱 확인 실패" + secs }));
      }
      const v = document.createElement("p"); v.className = "hand-verify " + (ok ? "good" : pend ? "pend" : "bad");
      v.textContent = ok ? `앱 확인: 확인됨 — ${(av.paths || []).join("; ")}` : pend ? `앱 확인: 이름 ${(av.names || []).length}개를 정했습니다 — ${S.confirmOn ? "이름마다 확인 카드를 띄웠습니다" : "이름마다 확인하고 있습니다"}`
        : `앱 확인: ${av.why || "확인되지 않았습니다"}`;
      box.append(v);
    }
    if (h.why && h.status === "failed") box.append(selfWhy(h));
    if (MODEL_FNS.includes(h.fn)) box.append(modelSteps(h));
    if (h.self) { const d = selfDone(h); if (d) box.append(d); }
    if (h.fn === "comfy_setup" && h.block && h.status === "failed") box.append(modelBlockBox(h));
    if (h.fn === "comfy_edit" && h.text_guard && h.text_guard.line && h.status === "done") {   // 8판: 글자 지키기 한 줄
      const g = document.createElement("p"); g.className = "hand-textguard"; g.textContent = h.text_guard.line;
      box.append(g);
    }
    if (h.fn === "comfy_setup" && h.dl && Array.isArray(h.dl.items)) {
      modelDone(box, h);
      return modelImgs(box, h);
    }
    if (h.fn === "comfy_setup" && h.dl && h.status === "done") {
      const d = document.createElement("p"); d.className = "hand-dl";
      d.textContent = `받음 · ${h.dl.size_text || fmtBytes(h.dl.bytes)}${h.dl.kind ? " · " + h.dl.kind : ""}${h.dl.listed === true ? " · 그림 엔진 목록에 보임" : ""}`;
      const w = document.createElement("p"); w.className = "hand-where"; w.append(oneLine(String(h.dl.target || "")));
      box.append(d, w);
    }
    if (h.where_line && !LIST_KINDS.includes(h.kind)) {   // 카드마다 실제로 돈 컴퓨터·사용자·작업 폴더(pc_hands 가 실행 직후 잰 값)
      const w = document.createElement("p"); w.className = "hand-where"; w.append(oneLine(plainWhere(h.where_line)));
      box.append(w);
    }
    if (LIST_KINDS.includes(h.kind) && Array.isArray(h.items) && h.items.length) {
      const ol = document.createElement("ol"); ol.className = "hand-items";
      for (const it of h.items) {
        const li = document.createElement("li"); li.className = it.ok ? "ok" : "bad";
        if (it.role) li.append(Object.assign(document.createElement("p"), { className: "hand-role" + (it.role === "main" ? " main" : ""), textContent: roleLabel(it.role) }));
        const c = document.createElement("code"); c.className = "one-line"; c.textContent = it.command || ""; fadeSoon(c);
        const r = document.createElement("p"); r.className = "hand-item-res";
        r.textContent = (it.ok ? "성공" : "실패") + (it.error_line ? ` · ${it.error_line}` : "") + (it.ok && !String(it.output || "").trim() ? " · 출력 없음" : "");
        li.append(c, r);
        if (it.where_line) { const w = document.createElement("p"); w.className = "hand-where"; w.append(oneLine(it.where_line)); li.append(w); }
        if (String(it.output || "").trim()) li.append(rawPre(it.output));
        // 정리 전 원문(CLIXML·_x000D_ 그대로)은 명령마다 「출력 원문 펼치기」 안에만
        if (it.raw && it.raw.trim() && it.raw.trim() !== String(it.output || "").trim()) li.append(lazyDetails("hand-rawout", "출력 원문 펼치기", () => rawPre(it.raw), false));
        ol.append(li);
      }
      box.append(ol);
      return box;
    }
    const imgs = (Array.isArray(h.images) ? h.images : []).map(safeImage).filter(Boolean);
    if (imgs.length) {
      const g = document.createElement("div"); g.className = "gallery" + (imgs.length === 1 ? " single" : "");
      for (const src of imgs) {
        const b = document.createElement("button"); b.type = "button"; b.setAttribute("aria-label", "그림 크게 보기");
        const im = document.createElement("img"); im.src = src; im.alt = "고친 그림"; im.loading = "lazy";
        b.append(im); b.addEventListener("click", () => openViewer(src)); g.append(b);
      }
      box.append(g);
    }
    const isV5 = !!(h.plan && h.plan.v5);
    if (h.paid_say) box.append(Object.assign(document.createElement("p"), { className: "hand-res-plain paid-say", textContent: String(h.paid_say) }));      // 결정 26: 맡긴 것이 끝남·실패
    if (isV5 && h.result_plain) {   // 5판 REWORK: 코드 글꼴 결과 줄 대신 쉬운 문장(숫자는 줄을 넘겨 쪼개지 않게)
      box.append(brandNb(Object.assign(document.createElement("p"), { className: "hand-res-plain" }), String(h.result_plain)));
    }
    const out = String(h.result || "").replace(/^[^\n]*\n?/, "");
    if (out.trim() && !MODEL_FNS.includes(h.fn)) {
      box.append(lazyDetails("hand-out", isV5 ? "받은 원문 보기" : "출력 보기", () => rawPre(out + (h.truncated ? "\n…(앞 8천 자까지)" : "")),
        !isV5 && out.length < 240));
    }
    // 6판: 정리 전 원문(_x000D_·CLIXML 그대로)은 여기에만 — 정리본과 다를 때
    if (h.raw && h.raw.trim() && h.raw.trim() !== out.trim()) box.append(lazyDetails("hand-rawout", "출력 원문 펼치기", () => rawPre(h.raw), false));
    return box;
  }
  // 「번호만 다른 것도 조회예요」 — 고르신 때에만, 카드에 보인 그 번호 칸 하나만
  function numChoice(h, name, small) {
    S.numAsk = S.numAsk || {};
    const l = document.createElement("label"), i = document.createElement("input"); l.className = "bnum"; i.type = "checkbox"; i.checked = !!S.numAsk[h.id];
    const say = () => { S.numAsk[h.id] = i.checked; small.textContent = i.checked ? "번호 달라도 됨" : "같은 건 안 물음"; };
    i.addEventListener("change", say); say();
    const t = document.createElement("span"); t.append("번호만 다른 것도 조회예요 ", Object.assign(document.createElement("small"), { textContent: `(${name.replace(/^[?@]/, "").slice(0, 24)})` }));
    l.append(i, t);
    return l;
  }
  // 「조회예요」 로 기억한 것을 푸는 자리
  function askAgainLine(h) {
    const el = document.createElement("div"); el.className = "bopen again";
    const b = document.createElement("button"); b.type = "button"; b.className = "bstop"; b.textContent = "다시 묻기";
    b.setAttribute("aria-label", "이 조회를 다시 묻기");
    b.addEventListener("click", async () => {
      b.disabled = true;
      try { updateHand(await api("POST", `/api/hands/${h.id}/ask-again`, {})); toast("다음부터 다시 여쭙니다"); }
      catch (e) { b.disabled = false; if (e.status !== 401) toast("바꾸지 못했습니다"); }
    });
    el.append(Object.assign(document.createElement("span"), { className: "bopen-t", textContent: h.query_num ? "번호만 다른 조회도 묻지 않음" : "이것과 같은 조회는 묻지 않음" }), b);
    return el;
  }
  function renderHand(el, h) {
    const bro = h.plan && h.plan.browser;
    el.textContent = "";
    el.className = `hand is-${h.status}` + (h.kind === "continue" ? " is-continue" : "") + (LIST_KINDS.includes(h.kind) ? " is-batch is-" + h.kind : "");
    el.dataset.hid = h.id;
    const past = onlyPast(h);      // 지난 대화 찾기뿐인 카드: 이 PC 안에서 찾는 일이라 빨간 줄·빨간 테두리를 두지 않고, 끝나면 한 줄로 접는다
    if (past && !h.again && !["pending", "running"].includes(h.status)) {
      el.classList.add("is-line");
      const p = document.createElement("p"); p.className = "hand-line";
      p.append(svg(ICON.memory_shelf), Object.assign(document.createElement("span"), { textContent: "지난 대화 찾기 · " + (h.status === "done" ? "허용하셔서 찾았습니다" : h.state_text || (h.status === "canceled" ? "닫으셔서 찾지 않았습니다" : h.status === "stopped" ? "중단하셨습니다" : "하지 못했습니다")) }));
      el.append(p);
      return;
    }
    const p0 = h.plan || {}, a0 = h.args || {};
    const unsure = Array.isArray(p0.unsure) && p0.unsure.length > 0;
    // 서버 빨간 줄(「회사 운영 폴더를 건드립니다」·「차선우 앱 폴더를 건드립니다」)은 글 그대로 한 줄씩. unsure 에도 같은 글이 섞여
    // 오므로, 그 밖의 것이 남을 때만 「경로를 다 읽지 못했습니다」를 따로 보인다
    // 10판: ComfyUI 켜기 예고 줄은 누르시기 전에만. 끝난 뒤에는 결과 칸(handResultBox)에 실제로 일어난 일을 평범한 한 줄로
    const told = Array.isArray(p0.comfy_reds) && !["pending", "running"].includes(h.status) ? p0.comfy_reds : [];
    const reds = (Array.isArray(p0.red_lines) ? p0.red_lines : []).map(String).filter((x) => x && !told.includes(x) && !(h.status === "done" && x.startsWith("진짜 비밀번호면 올리지 마세요")));
    const unsureRest = unsure ? p0.unsure.map(String).filter((x) => !reds.includes(x) && !(Array.isArray(p0.red_lines) && p0.red_lines.includes(x))) : [];
    const alive = h.status === "pending" || h.status === "running";      // 끝난 카드에는 경고를 남기지 않는다(누를 단추가 없다)
    const noWord = h.status === "running" ? "중단" : bro && bro.held && bro.view ? "닫기" : "취소";
    if (bro && bro.just && h.status === "pending") el.append(justLine(bro));
    if (bro && bro.again && h.status === "pending") el.append(againLine(h, bro));
    if (h.outside && alive && !past) {
      const w = document.createElement("p"); w.className = "hand-warn"; w.setAttribute("role", "alert");
      w.append(svg(ICON.alert));
      const t = document.createElement("span");
      t.textContent = h.kind === "web" ? `웹에서 읽은 글이 시킨 일일 수 있습니다. 시키신 일과 다르면 「${noWord}」${noWord === "중단" ? "을" : "를"} 눌러 주세요`
        : `이 대화는 바깥 글을 읽었습니다. ${h.web ? "웹에서 읽은 글이 시킨 일이면" : "시키신 일과 다르면"} 「${noWord}」${noWord === "중단" ? "을" : "를"} 눌러 주세요`;
      w.append(t);
      el.append(w);
    }
    if (h.web && !h.outside && alive) el.append(redLine(`웹에서 읽은 글이 시킨 일일 수 있습니다. 시키신 일과 다르면 「${noWord}」${noWord === "중단" ? "을" : "를"} 눌러 주세요`));      // 9판: 크롬 손 카드
    const over = bro && (bro.held || bro.retry) && !["pending", "running"].includes(h.status);
    if (over) el.append(sentLine(h));      // 기다릴 때 쓴 「아직 보내지 않았습니다」 를 남기지 않고, 실제로 일어난 일만
    // 결정 26: 유료 카드는 맨 위 노란 줄에 「한 건만 · 얼마」 — 빨간 줄과 같은 셈으로, 이 줄을 보시기 전에는 「실행」 을 받지 않는다(redsFirst)
    el.classList.toggle("is-paid", !!p0.paid_line && alive);
    if (p0.paid_line && alive) {
      const w = document.createElement("p"); w.className = "hand-warn paid"; w.setAttribute("role", "note");
      const [a, b] = String(p0.paid_line).split(" — "), t = el.ownerDocument.createElement("span");
      t.append(Object.assign(document.createElement("b"), { className: "nb", textContent: a }), " — ");
      (b || "").split(" · ").forEach((x, i) => { if (i) t.append(" · "); t.append(Object.assign(document.createElement("span"), { className: "nb", textContent: x })); });
      w.append(t); el.append(w);
    }
    const cancelSaid = (h.outside || h.web) && SELF_FNS.includes(h.fn);      // 위의 웹 글 경고가 이미 취소를 말했다
    for (let r of alive ? reds : []) {
      if (cancelSaid && !(r = r.replace(/ ?직접 시키신 일이 아니면 취소를 눌러 주세요$/, ""))) continue;
      if (bro && (bro.held || bro.retry) && h.status !== "pending" && /^사이트에 아직/.test(r)) continue;
      const w = document.createElement("p"); w.className = "hand-warn red"; w.setAttribute("role", "alert");
      w.append(svg(ICON.alert));
      const t = document.createElement("span"); t.textContent = r; w.append(t);
      if (bro && bro.google && h.status === "pending" && /^회사 구글/.test(r)) t.textContent = r + ". 시키신 일이 아니면 취소해 주세요";
      el.append(w);
    }
    if (unsureRest.length && alive) {
      const w = document.createElement("p"); w.className = "hand-warn"; w.setAttribute("role", "alert");
      w.append(svg(ICON.alert));
      const t = document.createElement("span");
      const keep = document.createElement("span"); keep.className = "nobr"; keep.textContent = "보호 구역을 건드릴 수 있음";
      t.append("경로를 다 읽지 못했습니다 — ", keep);
      w.append(t);
      el.append(w);
    }
    const body = document.createElement("div"); body.className = "hand-body";
    const top = document.createElement("div"); top.className = "hand-top";
    const kick = document.createElement("span"); kick.className = "hand-kicker";
    const v5 = h.plan && h.plan.v5;
    if (bro) kick.append(svg(ICON.globe)); else kick.append(svg((v5 && (v5.kind === "download" ? ICON.down : V5_ICON[v5.group])) || HAND_ICON[h.fn] || ICON.tool));
    // 검수 B 하4: 끝난 카드는 끝난 말로
    const kt = document.createElement("span");
    kt.textContent = ["done", "failed", "stopped"].includes(h.status) ? "차선우가 한 일" : h.status === "canceled" ? "차선우가 하려던 일" : h.status === "running" ? "차선우가 하고 있는 일" : "차선우가 하려는 일";
    kick.append(kt);
    const state = document.createElement("span"); state.className = "hand-state"; state.textContent = h.state_text || (h.status === "failed" && h.dl && Array.isArray(h.dl.items) && h.dl.items.some((s) => s.state === "ok") ? "일부 끝남" : h.status === "done" && h.browser && h.browser.held ? "멈춤" : HAND_STATE[h.status] || h.status);
    if (state.textContent === "일부 끝남") el.classList.add("is-some");
    if (h.kind === "web" && (h.oks || []).some(Boolean) && h.status === "failed") state.classList.add("part");
    top.append(kick, state);
    // 굵은 줄 = 서버가 인자를 읽어 쓴 쉬운 한국어 「무엇을·어디에」. 그 아래 = 명령 원문 첫 줄·대상(근거), 차선우 설명(참고)
    const sum = document.createElement("p"); sum.className = "hand-sum";
    // 제목은 짧게: 서버가 짧은 제목(short_summary 등)을 주면 그것을, 긴 읽기(경로 통째)는 아래 작은 글씨로.
    // 짧은 제목이 없으면 굵은 제목을 두 줄까지만 보이고(넘치면 …) 전체는 그 아래 작은 글씨 + 원문 펼치기에
    const full = String(h.summary || h.label || "손 작업");
    const short = [p0.short_summary, p0.summary_short, p0.short_title, h.short_summary].find((x) => typeof x === "string" && x.trim());
    const sumT = document.createElement("span"); sumT.className = "hand-sum-t"; sumT.textContent = short ? String(short) : full;
    if (!short) sumT.title = full;
    sum.append(sumT);
    if (h.danger) { const tg = document.createElement("span"); tg.className = "hand-tag danger"; tg.textContent = (v5 && v5.tag) || "지움"; sum.append(" ", tg); }
    if (bro) { body.append(top); browserFace(body, h, bro); } else if (h.kind === "web") { body.append(top); webFace(body, h); } else body.append(top, sum);
    if (Array.isArray(h.web_urls) && h.web_urls.length && ["pending", "running"].includes(h.status)) {      // 9판: 웹을 읽은 뒤의 손 카드 — 주소 전체를 얼굴에
      const dl = document.createElement("dl"); dl.className = "hand-face web-face";
      addrRows(dl, "주소", h.web_urls)();
      body.append(dl);
    }
    if (!bro && h.kind !== "web" && (short && String(short) !== full || (!short && full.length > 48))) {
      const fl = document.createElement("p"); fl.className = "hand-target hand-full"; fl.append(oneLine(full));
      body.append(fl);
    }
    // 5판 REWORK: 카드 얼굴(원문 펼치기 전)에 네 칸 — 무엇을 · 얼마 · 누구에게 · 어떤 파일
    if (v5 && Array.isArray(v5.face) && v5.face.length) {
      const dl = document.createElement("dl"); dl.className = "hand-face";
      for (const r of v5.face) {
        if (!Array.isArray(r)) continue;
        const dt = document.createElement("dt"); dt.textContent = String(r[0]);
        let ddText = String(r[1] == null ? "" : r[1]);
        // 검수 B 하5: 휴대폰 폭에서는 「얼마」를 「예상 ○ 크레딧 · 오늘 ○/상한」까지만(괄호 속 대기 몫·이번 달 누계는 원문에)
        if (String(r[0]) === "얼마" && matchMedia("(max-width: 520px)").matches) ddText = ddText.replace(/\s*\([^)]*\)/g, "").replace(/\s*·\s*이번 달[^·]*$/, "");
        const dd = brandNb(document.createElement("dd"), ddText);
        if (r[2] === "warn") dd.className = "warn";
        dl.append(dt, dd);
      }
      body.append(dl);
    }
    // 12판: 영상 만들기(종류·크기·첫 그림) · 영상 모델 받기(받을 용량·남은 디스크) — 펼치기 전에 먼저
    const vrows = h.fn === "comfy_video" ? p0.rows : a0.action === "download_models" && h.status !== "pending" && h.status !== "canceled" ? null : p0.size_rows;      // 받는 중·끝난 뒤에는 밑의 진행 목록이 같은 이름을 보인다
    const picks = h.status === "pending" && Array.isArray(p0.choices) && p0.choices.length ? p0.choices : null;
    if (picks) body.append(setPick(h, el));
    if (Array.isArray(vrows) && vrows.length) {
      const pick = picks && picks.find((c) => c.sets === setOf(h));
      const dl = document.createElement("dl"); dl.className = "hand-face";
      for (const r of vrows) {
        const v = !pick ? r[1] : r[0] === "받을 용량" ? pick.size : r[0] === "디스크" ? pick.room : r[1];
        if (r[0] === "받는 시간" && h.status !== "pending" || pick && r[0] === "받을 용량") continue;
        const dd = MODEL_FNS.includes(h.fn) ? soft(document.createElement("dd"), v) : brandNb(document.createElement("dd"), String(v));
        if (r[0] === "디스크" && /더 비우시면/.test(String(v))) dd.className = "warn";
        dl.append(Object.assign(document.createElement("dt"), { textContent: String(r[0]) }), dd);
      }
      body.append(dl);
    }
    if (LIST_KINDS.includes(h.kind) && Array.isArray(h.args)) {   // 6판: 묶은·앱 확인 카드는 얼굴에 명령 원문 전부(펼치지 않아도)
      const ol = document.createElement("ol"); ol.className = "hand-cmds"; ol.setAttribute("aria-label", "이 카드의 명령 원문");
      for (const c of h.args) {
        const li = document.createElement("li");
        if (c.role) li.append(Object.assign(document.createElement("span"), { className: "hand-role" + (c.role === "main" ? " main" : ""), textContent: roleLabel(c.role) }));
        const cd = document.createElement("code"); cd.className = "one-line"; cd.textContent = c.command || ""; fadeSoon(cd); li.append(cd); ol.append(li);
      }
      body.append(ol);
    }
    if (SELF_FNS.includes(h.fn)) selfFace(body, h);
    const v5t = v5 ? (p0.v5 && p0.v5.target_line) || "" : "";
    const tline = h.kind === "continue" || LIST_KINDS.includes(h.kind) ? "" : (v5t || p0.target_line || (h.fn === "pc_run" ? p0.target : (h.fn === "pc_write_file" ? p0.target : "")) || "");
    if (tline) {
      const sub = document.createElement("p");
      if ((v5 && v5.kind !== "edit" && v5.kind !== "download") || h.fn === "comfy_edit" || MODEL_FNS.includes(h.fn) || (h.args && h.args.action === "prepare_people")) { sub.className = "hand-target plain"; sub.textContent = tline; }
      else { sub.className = "hand-target"; sub.append(oneLine(tline)); }
      body.append(sub);
    }
    if (p0.key_line) {   // 7판 A: 어느 사이트 열쇠를 쓰는지(가린 꼴만)
      const kl = document.createElement("p"); kl.className = "hand-keyline"; kl.textContent = p0.key_line;
      body.append(kl);
    }
    if ((h.fn === "comfy_edit" || MODEL_FNS.includes(h.fn) || (h.args && ["prepare_people", "download_video_models"].includes(h.args.action))) && (picks ? /best/.test(setOf(h)) : p0.text_line) && (!SELF_FNS.includes(h.fn) || h.status === "pending")) {   // 8판: 사진 속 글자는 원본 그대로 · 글자 바꾸기
      const tl = document.createElement("p"); tl.className = "hand-textline"; tl.textContent = picks ? p0.license : p0.text_line;
      body.append(tl);
    }
    if (p0.model_summary && p0.model_summary !== h.summary) {
      const ms = document.createElement("p"); ms.className = "hand-model";
      ms.textContent = `차선우 설명: ${p0.model_summary}`;
      body.append(ms);
    }
    if (v5 && v5.note) {   // 1080p — 사용자 확인(마기2 1080p 고정)
      const hd = document.createElement("p"); hd.className = "hand-hd"; hd.setAttribute("role", "note");
      hd.append(svg(ICON.alert));
      const t = document.createElement("span"); t.textContent = v5.note; hd.append(t);
      body.append(hd);
    }
    // 검수 B 5판 초기판 중1: PC 도 원문은 닫아 둔다(열려 있으면 카드 머리가 위 띠 밑으로 숨음). 펼치면 글자도 「접기」로
    const openRaw = false;
    const raw = lazyDetails("hand-raw", h.kind === "continue" ? "남은 일 펼치기" : SELF_FNS.includes(h.fn) ? "자세히 펼치기" : MODEL_FNS.includes(h.fn) ? "자세히 보기" : "원문 펼치기", () => handRaw(h), openRaw);
    raw.addEventListener("toggle", () => { if (raw.open) requestAnimationFrame(() => revealActions(el)); });
    if (!bro && h.kind !== "web" && h.fn !== "cuts_permit") body.append(raw);      // 17판 시작 카드: 얼굴에 전부 있어 펼칠 원문이 없다
    if (h.status === "running") {
      const pr = document.createElement("div"); pr.className = "hand-prog";
      const bar = document.createElement("div"); bar.className = "hand-bar";
      const fill = document.createElement("span");
      const g = h.progress || {};
      const pct = g.total ? Math.max(0, Math.min(100, Math.floor((g.n / g.total) * 100))) : null;
      if (pct == null) bar.classList.add("indet"); else fill.style.width = Math.max(2, pct) + "%";
      bar.append(fill);
      const mine = h.fn === "comfy_setup" && (a0._pick || a0.items);      // 13판 받기: 같은 숫자를 두 번 쓰지 않게 글 한 줄만, 여럿이면 목록
      if (mine && Array.isArray(g.items)) pr.append(modelItems(g.items));
      if (g.dl && g.n != null && !mine) {      // 내려받는 중: 진행 칩(받은 GB / 전체 GB · 남은 시간)
        const c = document.createElement("p"); c.className = "dl-chip"; c.setAttribute("role", "status");
        c.append(svg(ICON.down), Object.assign(document.createElement("span"), { textContent: dlChipText(g) }));
        pr.append(c);
      }
      const tx = document.createElement("p"); tx.className = "hand-prog-text";
      tx.textContent = (h.fn === "comfy_setup" && g.total && (g.dl || a0.action !== "install_node")) ? dlProgText(g).replace(/(\d(?:분|시간)) 남음$|1분 안에 끝남$/, (x) => a0.action === "download_video_models" ? x + "(추정)" : x)
        : mine ? [g.message, g.dl && g.n ? fmtBytes(g.n) : ""].filter(Boolean).join(" · ")
        : g.dl ? [g.total ? `${Math.floor((g.n / g.total) * 100)}%` : "", g.speed ? `${fmtBytes(g.speed)}/초` : ""].filter(Boolean).join(" · ") || g.message
        : h.fn === "comfy_setup" && g.total ? `${g.message || "받는 중"} · ${g.n}초`
        : (h.fn === "pc_run" && g.n != null ? `이 명령 실행 중 · ${g.n}초` : (g.message || "실행 중"));
      pr.append(bar, tx);
      if (h.fn === "comfy_video" && /남음\(추정\)|안\(추정\)/.test(tx.textContent)) pr.append(Object.assign(document.createElement("p"), { className: "hand-prog-note", textContent: a0.finish ? "남은 시간에는 영상으로 바꾸는 시간과 마무리 시간이 빠져 있습니다." : "남은 시간에는 영상으로 바꾸는 시간이 빠져 있습니다." }));
      body.append(pr);
      if (h.fn === "comfy_video" && Array.isArray(h.videos) && h.videos.length) {      // 나란히: 먼저 나온 것은 기다리지 않고 바로
        body.append(Object.assign(document.createElement("p"), { className: "hand-prog-note", textContent: "먼저 나온 것부터 보실 수 있습니다." }), videoList(h.videos));
      }
    }
    if (h.status === "done" || h.status === "failed" || h.status === "stopped") {
      if (h.kind === "continue") {
        const n = document.createElement("p"); n.className = "hand-note"; n.textContent = S.confirmOn ? "아래에 카드로 하나씩 띄웠습니다." : "아래에서 하나씩 이어 합니다.";
        body.append(n);
      } else if (h.kind === "web") { if (h.result && !(h.oks || []).some((x) => !x)) body.append(Object.assign(document.createElement("p"), { className: "hand-note", textContent: h.result })); }
      else body.append(handResultBox(h, true));
      if (bro && bro.held && h.query_on) body.append(askAgainLine(h));
      if (bro && bro.hosts && bro.hosts.length) body.append(openLine(bro.hosts));
    }
    if (h.status === "canceled" && h.result && h.kind !== "web") body.append(Object.assign(document.createElement("p"), { className: "hand-note", textContent: h.result }));      // 앱이 하지 않은 까닭 한 줄
    if (h.can_approve && (h.status === "pending" || h.status === "running") && !(h.self && h.self.settling)) {
      const act = document.createElement("div"); act.className = "hand-actions";
      const no = document.createElement("button"); no.type = "button"; no.className = "hand-btn no";
      no.setAttribute("aria-label", h.status === "running" ? "⏸ 중단" : "⏸ 취소");
      no.append(h.status === "running" ? pauseGlyph() : cancelGlyph(), Object.assign(document.createElement("span"), { textContent: h.status === "running" ? "중단" : "취소" }));
      no.addEventListener("click", () => handCancel(h.id, no));
      act.append(no);
      if (h.status === "pending") {
        // 지움·바깥 글·경로 판정 불가 카드는 실행 버튼도 위험 모양 + 말을 바꾼다(손가락이 한 번 멈추게)
        const risky = !!(h.danger || h.outside && !past || unsure || (bro && bro.google));
        el.classList.toggle("is-risk", risky);   // 6판: 위험은 카드 테두리·글로(승인 버튼은 언제나 초록)
        const okLabel = h.kind === "continue" ? "계속" : h.kind === "web" ? webOk(h) : ((v5 && v5.ok_label) || (bro && (bro.held ? (hasDel(bro) ? (bro.held.n > 1 ? "모두 보내기" : "지우기 보내기") : "보내기") : bro.risky ? "그래도 열기" : bro.confirm ? "확인 누르기" : bro.danger ? bro.ok || "누르기" : "허용")) || (h.danger ? "지우기 실행" : p0.ok_label || (risky ? "확인 후 실행" : "실행")));
        const ok = document.createElement("button"); ok.type = "button"; ok.className = "hand-btn ok" + (risky ? " risk" : "");
        ok.dataset.hid = String(h.id);
        ok.setAttribute("aria-label", "✅ " + okLabel);
        ok.append(checkGlyph(), Object.assign(document.createElement("span"), { textContent: okLabel }));
        ok.addEventListener("click", () => handApprove(h.id, ok, p0.choices && p0.choices.length ? { sets: setOf(h) } : undefined));
        if (bro && bro.held && bro.held.can_query) {      // 9판 r2: 조회까지 보내기 방식으로 하는 사이트 — 한 번 알려 주시면 그 주소는 다시 묻지 않음
          const qy = document.createElement("button"); qy.type = "button"; qy.className = "hand-btn no ask"; qy.dataset.hid = String(h.id);
          const q2 = document.createElement("span"); q2.className = "two";
          q2.append(Object.assign(document.createElement("b"), { textContent: "조회예요" }), Object.assign(document.createElement("small"), { textContent: "같은 건 안 물음" })); qy.append(q2);
          qy.setAttribute("aria-label", "이건 조회예요 — 보내고 같은 조회는 묻지 않기");
          const nb = bro.held.num ? numChoice(h, bro.held.num, q2.lastElementChild) : null;
          if (nb) body.append(nb);
          qy.addEventListener("click", () => handApprove(h.id, qy, nb && S.numAsk[h.id] ? { query: true, num: true } : { query: true }));
          act.classList.add("three"); act.append(qy);
        }
        // 보기 전용: 화면이 스스로 낸 요청은 「조회예요」 로만 보낼 수 있다
        if (bro && bro.held && bro.view) { act.classList.remove("three"); if (!bro.held.can_query) act.classList.add("one"); no.lastElementChild.textContent = "닫기"; no.setAttribute("aria-label", "닫기"); }
        else act.append(ok);
        if (giveUp(bro) && !bro.held) ok.classList.add("soft");      // 세 번째부터: 눌러도 또 안 될 수 있어 초록을 물린다(크롬에서 직접 하시라는 말은 맨 위 노란 칸에)
      } else act.classList.add("one");
      if (h.status === "pending") body.append(Object.assign(document.createElement("p"), { className: "hand-keys", textContent: "키보드로 고르기 — ↑ 누르고 ← → 로 고른 뒤 Enter" }));
      body.append(act);
    }
    el.append(body);
  }
  // 원문을 펼친 뒤에도 ✅·⏸ 가 떠 있는 입력 칸 밑에 숨지 않게 대화를 올린다
  function revealActions(el) {
    const act = el.querySelector(".hand-actions") || el;
    const box = document.querySelector(".glass-box");
    if (!act || !box) return;
    const over = act.getBoundingClientRect().bottom - (box.getBoundingClientRect().top - 12);
    if (over > 0) $("chat").scrollBy({ top: over, behavior: reduceMotion ? "auto" : "smooth" });
  }
  // 9판: 웹을 읽은 뒤의 카드 — 하려는 것을 목록으로 그대로. 기다리는 동안은 온전한 값, 끝난 뒤에는 앱이 남긴 줄(보낸 값은 저장하지 않음)
  const WEB_NAME = { send: "도구에 보내기", open: "주소 열기", search: "웹에서 찾기", file: "자료 읽기", past: "지난 대화 찾기" };
  const webIn = (x) => x.kind === "file" || x.kind === "past";      // 바깥으로 나가지 않는 것
  const WEB_RANK = ["send", "open", "search", "file", "past"];      // 바깥으로 나가는 것을 자료 읽기보다 위에
  const GOOGLE_ASK = { gmail_list: "메일을 찾아도 될까요", gmail_read: "메일을 읽어도 될까요", drive_list: "드라이브 목록을 봐도 될까요", drive_read: "드라이브 파일을 읽어도 될까요",
    drive_download: "드라이브 파일을 받아도 될까요", calendar_list: "일정을 봐도 될까요" };
  function onlyPast(h) { const its = h.kind === "web" ? ((h.plan || {}).web_ask || {}).items || [] : []; return its.length > 0 && its.every((x) => x.kind === "past"); }
  function webOk(h) {      // 지우기·결제가 될 수 있는 주소가 든 카드는 버튼도 그렇게
    const its = ((h.plan || {}).web_ask || {}).items || [], bad = its.filter((x) => x.risk).length, f = its.filter(webIn).length;
    return !bad ? "허용" : f ? (its.length > bad + f ? "그래도 모두 하기" : "그래도 열고 읽기") : its.length > bad ? "그래도 열고 보내기" : "그래도 열기";
  }
  function webTitle(items, h) {
    if (h.status === "running") return "허용하신 일을 하고 있습니다";
    if (h.status === "canceled") return "하지 않은 일";
    if (h.status !== "pending") return "허용하신 일";
    const inn = items.filter(webIn), what = inn.length && inn.every((x) => x.kind === "past") ? "지난 대화" : inn.some((x) => x.kind === "past") ? "자료와 지난 대화" : inn.length && inn.every((x) => x.app) ? "앱 파일" : inn.some((x) => x.app) ? "자료와 앱 파일" : "자료";
    const mix = inn.some((x) => x.kind === "past");
    const out = items.length - inn.length, one = items[0] || {}, n = items.length, bad = items.filter((x) => x.risk);
    if (bad.length) {      // 지우기·결제가 될 수 있는 주소가 섞이면 그것부터
      const w = bad.some((x) => x.risk === "결제될") ? "결제될" : bad.some((x) => x.risk === "지워질") ? "지워질" : "바뀔", o = out - bad.length, f = n - out;
      if (n === 1) return riskAsk(w);
      return `열기만 해도 ${w} 수 있는 주소를 ${bad.length > 1 ? bad.length + "개 " : ""}열${o || f ? "고 " : "까요"}${o ? `바깥으로 ${o}가지를 ${f ? "보내고 " : "보낼까요"}` : ""}${f ? (mix ? `${what}를 볼까요` : `${what} ${f}가지를 읽을까요`) : ""}`;
    }
    if (items.every((x) => x.engine)) return n > 1 ? `이 PC 밖에서 그림 ${n}가지를 그려도 될까요` : "이 PC 밖에서 그림을 그려도 될까요";
    if (n === 1) return one.google ? GOOGLE_ASK[one.fn] || "구글에서 읽어도 될까요" : one.app ? "앱 파일을 봐도 될까요" : one.list ? "자료 목록을 봐도 될까요"
      : { file: "이 자료를 읽어도 될까요", past: "지난 대화에서 찾아봐도 될까요", open: "이 주소를 열어도 될까요", search: "이 말로 찾아봐도 될까요", send: `${one.label || "연결한 도구"}에 보내도 될까요` }[one.kind] || "이렇게 해도 될까요";
    return !out ? (mix ? `${what}를 봐도 될까요` : `${what} ${n}가지를 읽어도 될까요`) : out === n ? `바깥으로 ${n}가지를 보내도 될까요` : `바깥으로 ${out}가지 보내고 ${mix ? `${what}를 봐도` : `${what} ${n - out}가지를 읽어도`} 될까요`;
  }
  function webFace(body, h) {
    const alive = h.status === "pending" || h.status === "running", oks = Array.isArray(h.oks) ? h.oks : [];
    const items = (((h.plan || {}).web_ask || {}).items || []).map((x, i) => Object.assign({ at: i }, x)).sort((a, b) => WEB_RANK.indexOf(a.kind) - WEB_RANK.indexOf(b.kind) || a.at - b.at);
    const sum = document.createElement("p"); sum.className = "hand-sum";
    sum.append(Object.assign(document.createElement("span"), { className: "hand-sum-t", textContent: webTitle(items, h) }));
    body.append(sum);
    const dl = document.createElement("dl"); dl.className = "hand-face web-face"; dl.dataset.items = items.length;
    const dd = (cls, txt) => { const e = document.createElement("dd"); e.className = cls; e.textContent = txt; dl.append(e); };
    const last = [];
    for (const it of items) {
      if (it.kind === "open") {
        last.push(addrRows(dl, WEB_NAME.open, [it.text || ""]));
        if (alive && it.why) dd("why", it.why);
        if (it.new && alive) dd("sub", "이번 대화 동안 이 사이트를 크롬으로 보고 읽습니다(파일 받기 포함)");
      } else if (it.engine) {      // 이 PC 밖 그림 엔진: 영상 카드와 같은 차림
        const kv = (k, v) => { dl.append(Object.assign(document.createElement("dt"), { textContent: k })); dd("full", v); };
        kv("보낼 곳", it.engine);
        if (it.said) kv("하신 말씀", it.said);
        for (const r of it.rows || []) kv(r[0], readAddr(r[1]));
        if (alive && it.why) dd("why", it.why);
        if (!alive) dd("sub", h.status === "canceled" ? "보내려던 글은 저장하지 않았습니다" : "보낸 글은 저장하지 않았습니다");
      } else {
        dl.append(Object.assign(document.createElement("dt"), { textContent: it.google ? "내 구글 읽기" : it.app ? "앱 파일" : it.list ? "자료 목록" : WEB_NAME[it.kind] || "할 일" }));
        if (it.kind === "send" || it.google) {
          dd("strong", it.label || "연결한 도구");
          for (const r of it.rows || []) dd("full sub", r[0] ? `${r[0]}: ${readAddr(r[1])}` : readAddr(r[1]));
          if (alive && !(it.rows || []).length) dd("sub", it.google ? "전체" : "보내는 값 없음");
        } else if (it.text) dd("full", it.text);
        if (alive && it.why && it.kind !== "open") dd("why", it.why);
        if (!alive && it.kept === false) dd("sub", h.status === "canceled" ? "보내려던 말은 저장하지 않았습니다" : "보낸 말은 저장하지 않았습니다");
      }
      if (!alive && oks.length > 1 && oks.some((x) => !x)) dd("sub " + (oks[it.at] ? "did" : "not"), oks[it.at] ? "했습니다" : "하지 못했습니다");
    }
    last.forEach((f) => f());
    body.append(dl);
    const say = (t) => body.append(Object.assign(document.createElement("p"), { className: "bdesc small", textContent: t }));
    if (h.status === "running" && onlyPast(h)) say("이 PC 안에서만 찾습니다.");
    else if (alive && onlyPast(h)) say("웹 글을 읽은 뒤라 한 번 여쭙니다. 이 PC 안에서만 찾고 밖으로 보내지 않습니다.");
    if (h.status === "pending" && items.every(webIn) && items.some((x) => x.kind === "past")) say("허용하시면 이어서 답하고, 이 대화에서는 다시 여쭙지 않습니다.");
    else if (h.status === "pending") say("허용하시면 이어서 답합니다." + (items.some((x) => x.kind === "file") ? ` 자료와 구글${items.some((x) => x.app) ? "·앱 파일" : ""} 읽기는 이 대화에서 다시 여쭙지 않습니다` : ""));
    if (h.status === "canceled" && h.result) say(h.result);
    if (h.again) {      // 앱이 닫은 카드: 사용자이 다시 적지 않으셔도 되게
      const act = document.createElement("div"); act.className = "hand-actions one";
      const b = document.createElement("button"); b.type = "button"; b.className = "hand-btn ok"; b.textContent = "다시 하기";
      b.addEventListener("click", async () => {      // 한 번만: 누르는 즉시 잠그고, 다른 기기에서 이미 하셨는지 서버에 물은 뒤 보낸다
        if (b.disabled) return;
        if (S.streaming) return toast("답을 받는 중입니다");
        b.disabled = true;
        let now;
        try { now = await api("GET", `/api/hands/${h.id}`); } catch (e) { b.disabled = false; return toast("연결을 확인한 뒤 다시 눌러 주세요"); }
        const text = now.again;
        updateHand(Object.assign({}, now, { again: "" }));
        if (text) sayFromBand(h.conv_id, text); else toast("이미 다시 하신 부탁입니다");
      });
      act.append(b); body.append(act);
    }
  }
  function handCard(wrap, id) {
    const h = S.hands[String(id)];
    if (!h) return;
    let box = wrap.querySelector(".hands");
    if (!box) {
      box = document.createElement("div"); box.className = "hands";
      const gal = wrap.querySelector(".gallery");
      if (gal) gal.after(box); else wrap.append(box);
    }
    let el = box.querySelector(`[data-hid="${CSS.escape(String(id))}"]`);
    if (!el) { el = document.createElement("section"); el.setAttribute("aria-label", "실행 전 확인 카드"); box.append(el); }
    if (h.fn === "comfy_setup") { const mf = [...wrap.querySelectorAll(".mfind")].pop(); if (mf) mf.after(box); }      // 받기 카드는 표 아래 — 화면이 멈추는 자리에 결과가 보이게
    renderHand(el, h);
    syncFind();
    if (h.status === "running") pollHand(h.id);
    if (h.status === "pending" && S.streaming) document.querySelector(".chat-col").classList.add("low-anchor");
    // 위 띠는 3초마다 묻는다 — 카드가 뜨는 그 장면부터 「승인 기다림」 으로 바꿔, 뒤늦게 띠가 두꺼워지며 단추 자리를 밀지 않게
    if (h.status === "pending" && S.streaming && B.st && !(B.st.state === "waiting" && B.st.card_id === h.id)) { S.cardAt = performance.now(); B.st = Object.assign({}, B.st, { state: "waiting", conv_id: S.convId, other_conv: false, card_id: h.id, pending_n: 1, text: "", step_name: "", step_n: 0 }); renderBand(); }
    // 카드가 뜬 뒤 위 띠·입력 칸 높이가 뒤따라 바뀐다 — 자리 잡을 때까지 몇 번 더 맞춘다(손으로 미셨으면 하지 않음)
    if (h.status === "pending") for (const ms of [0, 60, 200, 450, 700, 1000, 1600]) setTimeout(() => { if (el.isConnected && S.keepTop) scrollEnd(); }, ms);
  }
  function updateHand(h) {
    if (!h || h.id == null) return;
    S.hands[String(h.id)] = Object.assign(S.hands[String(h.id)] || {}, h);
    document.querySelectorAll(`.hand[data-hid="${CSS.escape(String(h.id))}"]`).forEach((el) => {
      const back = KEYS.holdCard(el);
      const fit = el.matches(".tight, .redlow, .redpage") || !!el.querySelector(".hand-face.cut");
      renderHand(el, S.hands[String(h.id)]);
      if (fit && S.stick) { S.keepTop = true; keepWarn(); }      // 다시 그리면 줄인 것이 풀린다 — 빨간 줄과 단추가 같이 보이게 도로 맞춘다
      back();
    });
    if (!document.querySelector("#chat .hand.is-pending")) tightLevel(0);
    syncFind();
  }
  function appendMsgRow(m) {
    if (!m || S.convId == null || m.conv_id !== S.convId) return;
    if (document.querySelector(`#msgs .msg[data-mid="${CSS.escape(String(m.id))}"]`)) return;
    const w = addMsg(m.role, m.content, m.thinking, m.status, m.tools, null); if (m.pc0) pcZero(w);
    w.dataset.mid = m.id;
    scrollEnd();
  }
  function pollHand(id) {
    if (handPolls.has(id)) return;
    let lost = 0;
    const tick = async () => {
      let h;
      try { h = await api("GET", `/api/hands/${id}`); } catch (e) {
        const me = (S.hands[String(id)] || {}).self;
        if (me && me.settling && e.status !== 401 && ++lost < 200) { handPolls.set(id, setTimeout(tick, 1500)); return; }      // 스스로 고친 뒤 앱이 껐다 켜지는 사이
        handPolls.delete(id); return;
      }
      lost = 0; updateHand(h);
      if (B.st && B.st.state === "running" && B.st.card_id === h.id && h.progress && h.fn !== "pc_run") {      // 명령의 숫자는 초다 — 띠가 파일 크기로 읽지 않게
        if (MODEL_FNS.includes(h.fn) || !B.st.progress || Number(h.progress.n) >= Number(B.st.progress.n)) B.st.progress = h.progress;
        else updateHand(Object.assign({}, h, { progress: B.st.progress }));   // 늦게 온 옛 값으로 되돌아가지 않게(둘 다 큰 값)
        if (h.fn === "comfy_video") B.st.work_msg = h.progress.message || B.st.work_msg;
        renderBand();
      }
      if (h.status === "running") { handPolls.set(id, setTimeout(tick, 700)); return; }
      handPolls.delete(id);
      hideToast();   // 「실행을 시작했습니다」 알림이 끝난 카드 옆에 남지 않게
      appendMsgRow(h.result_msg);
      refreshUse();
      bandPoll();
    };
    handPolls.set(id, setTimeout(tick, 400));
  }
  async function handApprove(id, btn, extra) {
    if (redsFirst(btn)) return;
    btn.disabled = true;
    try {
      const h = await api("POST", `/api/hands/${id}/approve`, extra || {});
      if (h.new_hands) Object.assign(S.hands, h.new_hands);
      updateHand(h);
      if (h.kind === "continue") appendMsgRow(h.result_msg);
      else { pollHand(id); toast("실행을 시작했습니다"); }
      refreshUse();
      bandPoll();
    } catch (e) {
      btn.disabled = false;
      const err = e.data && e.data.error;
      if (err === "hand_busy") toast("다른 손 작업이 끝난 뒤 눌러 주세요");
      else if (err === "not_pending") { toast("이미 처리된 카드입니다"); try { updateHand(await api("GET", `/api/hands/${id}`)); } catch (x) { /* 없음 */ } }
      else if (e.status !== 401) toast("실행하지 못했습니다");
    }
    KEYS.cursor();      // 누르신 단추는 사라졌다 — 커서는 입력 칸으로
  }
  async function handCancel(id, btn) {
    btn.disabled = true;
    try {
      const h = await api("POST", `/api/hands/${id}/cancel`, {});
      updateHand(h.stopping ? Object.assign({}, h, { progress: Object.assign({}, h.progress || {}, { message: "멈추는 중" }) }) : h);
      toast(h.stopping ? "중단하고 있습니다" : "취소했습니다 · 아무것도 실행하지 않았습니다");
      bandPoll();
    } catch (e) {
      btn.disabled = false;
      if (e.status !== 401) toast("이미 처리된 카드입니다");
    }
    KEYS.cursor();
  }

  // ---------------- 4판 올스톱 깃발 표시 ----------------
  let useTimer = null;
  async function refreshUse() {
    let s;
    try { s = await api("GET", "/api/in-use"); } catch (e) { return; }
    $("useBar").hidden = !(s && s.enabled && s.up);
    if (window.ROOM) window.ROOM.use(s);
    $("app").classList.toggle("in-use", !$("useBar").hidden);
    fitComposer();
  }
  $("btnUseRelease").addEventListener("click", async () => {
    try {
      const s = await api("POST", "/api/in-use/release", {});
      $("useBar").hidden = !(s && s.up);
      if (window.ROOM) window.ROOM.use(s);
      $("app").classList.toggle("in-use", !$("useBar").hidden);
      toast("다른 일을 다시 켰습니다");
    } catch (e) { if (e.status !== 401) toast("바꾸지 못했습니다"); }
  });
  function startUseWatch() {
    clearInterval(useTimer);
    refreshUse();
    useTimer = setInterval(() => { if (!document.hidden && !$("app").hidden) refreshUse(); }, 30000);
  }

  // ---------------- 결정 55 새 판이 켜지면 열려 있던 창도 새 화면으로 ----------------
  //  서버가 상태 답에 지금 화면 판(ui)을 적어 준다. 이 창의 판과 다르면 스스로 한 번 새로 고친다.
  //  답을 받는 중 · 글을 치시는 중 · 사진을 넣어 두신 때 · 다른 칸을 여신 때는 끝날 때까지 기다린다. 쓰시던 글은 이 탭 안에만 잠깐 두었다가 되돌리고 바로 지운다.
  const DRAFT = "uiDraft", TRIED = "uiTried";
  //  새로 고쳤는데도 옛 화면이 오면(그 순간 연결이 끊겨 저장본이 뜬 때) 1분·3분 뒤 두 번 더 해 보고, 그동안 띠에도 알린다. 끝없이 되풀이하지 않는다.
  let uiNew = "", typedAt = 0, composing = false, choosing = 0;
  for (const id of ["fileInput", "videoInput"]) {      // 파일 고르는 창을 여신 때부터 고르시거나 닫으실 때까지
    $(id).addEventListener("click", () => { choosing = Date.now(); });
    for (const n of ["change", "cancel"]) $(id).addEventListener(n, () => { choosing = 0; typedAt = Date.now(); });
  }
  const uiTried = () => { try { const t = JSON.parse(sessionStorage.getItem(TRIED) || "null"); return t && t.v === uiNew ? t : { v: uiNew, n: 0, at: 0 }; } catch (e) { return { v: uiNew, n: 0, at: 0 }; } };
  for (const n of ["input", "keydown", "pointerdown", "wheel", "touchmove"]) window.addEventListener(n, () => { typedAt = Date.now(); }, { capture: true, passive: true });      // 손을 대고 계신 동안
  $("input").addEventListener("compositionstart", () => { composing = true; });
  $("input").addEventListener("compositionend", () => { composing = false; typedAt = Date.now(); });
  function saveDraft() {
      const i = $("input"), c = $("chat");
      sessionStorage.setItem(DRAFT, JSON.stringify({ conv: S.convId, text: i.value, a: i.selectionStart, b: i.selectionEnd, on: document.activeElement === i, draw: !!S.drawMode, top: S.stick ? -1 : c.scrollTop }));
  }
  function uiBusy() {
    const shut = (id) => !$(id) || $(id).hidden;
    return S.streaming || S.picking || Date.now() - choosing < 600000 || B.joining || B.refreshing || S.atts.length || S.vids.length || composing || Date.now() - typedAt < 4000
      || (B.st && B.st.follow) || (window.ROOM && window.ROOM.busy && window.ROOM.busy()) || $("resultsDialog").open || !!$("slotBox") || !["settings", "sheet", "viewer"].every(shut)
      || $("drawer").classList.contains("open") || !getSelection().isCollapsed || [...document.querySelectorAll("video, audio")].some((x) => !x.paused) || [...document.querySelectorAll("#msgs textarea, #msgs input[type=text]")].some((x) => x.value);
  }
  function uiCheck() {
    if (!uiNew || $("app").hidden || uiBusy()) return;
    try {
      const t = uiTried();
      if (t.n >= 3 || Date.now() - t.at < [0, 60000, 180000][t.n]) return;
      sessionStorage.setItem(TRIED, JSON.stringify({ v: uiNew, n: t.n + 1, at: Date.now() }));
      saveDraft();
    } catch (e) { if ($("input").value) return; }      // 저장소가 막힌 창: 쓰시던 글이 있으면 새로 고치지 않는다
    uiNew = "";
    location.reload();
  }
  function takeDraft() {
    try { const d = JSON.parse(sessionStorage.getItem(DRAFT) || "null"); sessionStorage.removeItem(DRAFT); return d; } catch (e) { return null; }
  }
  function putDraft(d) {
    const i = $("input");
    if (d.draw) { S.drawMode = true; renderToolChips(); }
    if (d.text && !i.value) { i.value = d.text; autoGrow(); updateSend(); }
    if (d.on) { i.focus({ preventScroll: true }); try { i.setSelectionRange(d.a, d.b); } catch (e) { /* 자리만 못 되돌림 */ } }
    if (d.top >= 0) requestAnimationFrame(() => { S.stick = false; $("chat").scrollTop = d.top; });
  }

  // ---------------- 6판 상태 띠(화면 맨 위 고정) ----------------
  //  진행 중(지금 하는 일 · N단계 중 M번째 · 시작 후 경과 — 초 단위) / 사용자 승인 기다림 · 카드 N(초록 바로 가기)
  //  / 멈춤 · 이유 · 필요한 것(주황) / 대기 중 / 서버가 30초 넘게 대답 없음 → 연결 끊김 — 다시 연결 중
  //  서버 확인은 10초마다(진행·승인 기다림일 때는 3초), 경과 초는 화면이 1초마다 센다.
  const B = { st: null, lastOk: 0, timer: null, tick: null, skew: 0, rev: 0, refreshing: false };
  function fmtElapsed(sec) {
    const s = Math.max(0, Math.floor(sec));
    if (s < 60) return `${s}초`;
    const m = Math.floor(s / 60);
    if (m < 60) return `${m}분 ${s % 60}초`;
    return `${Math.floor(m / 60)}시간 ${m % 60}분`;
  }
  function startBand() {
    clearInterval(B.tick);
    B.lastOk = Date.now();
    bandPoll();
    B.tick = setInterval(() => { renderBand(); uiCheck(); }, 1000);
  }
  async function bandPoll() {
    clearTimeout(B.timer);
    if ($("app").hidden) return;
    const asked = performance.now();
    try {
      const st = await api("GET", `/api/status?ui=${encodeURIComponent(APP_VER)}` + (S.convId != null ? `&conv=${S.convId}` : ""));
      uiNew = st.ui && APP_VER && st.ui !== APP_VER ? st.ui : "";
      if (asked < S.cardAt && st.state === "running" && B.st && B.st.state === "waiting") return bandPoll();      // 카드가 뜨기 전에 물은 답 — 버리고 다시 묻는다
      madeSay(st.made);
      if (typeof st.confirm_on === "boolean") S.confirmOn = st.confirm_on;
      B.st = st; B.lastOk = B.stAt = Date.now(); B.skew = Date.now() / 1000 - Number(st.ts || 0);
      // 7판 r1: 모델 받기 진행은 한 소스 — 띠가 받은 값을 카드에도 같이 넣어 두 곳 숫자가 늘 같게
      const hc = st.card_id != null && S.hands[String(st.card_id)];
      if (hc && st.progress && hc.status === "running" && !MODEL_FNS.includes(hc.fn)) {
        if (!hc.progress || Number(st.progress.n) >= Number(hc.progress.n)) updateHand(Object.assign({}, hc, { progress: st.progress }));
        else st.progress = hc.progress;
      }
      if (window.ROOM) window.ROOM.band(st);
      if (st.rev && st.rev.conv_id === S.convId) { maybeRefreshConv(st.rev.msg); syncHands(st.rev.hands); syncBrowser(st.rev); }
      if (st.follow && !S.streaming) joinFollow();
    } catch (e) { if (e.status === 401) return; }
    renderBand();
    refreshLive();
    requestAnimationFrame(keepWarn);      // 띠가 뜨거나 두꺼워진 뒤에도
    const fast = B.st && (B.st.state === "running" || B.st.state === "waiting" || (B.st.paid || []).length);
    const down = Date.now() - B.lastOk > 10000;
    B.timer = setTimeout(bandPoll, down ? 4000 : (fast ? (B.st.next ? 1000 : 3000) : 10000));
  }
  // 12판: 다른 대화를 보시는 동안 끝난 영상 — 한 번 알리고, 띠가 비어 있으면 그 대화로 가는 단추도
  function madeSay(m) {
    const get = (k) => Number(localStorage.getItem(k) || 0), put = (k) => localStorage.setItem(k, String((m && m.id) || 0));
    if (localStorage.getItem("madeOpen") == null) { put("madeOpen"); put("madeSeen"); }      // 이 기기에서 처음 — 전에 끝난 것은 알리지 않는다
    if (m && m.conv_id === S.convId && m.id > get("madeOpen")) put("madeOpen");
    B.made = m && m.id > get("madeOpen") ? m : null;                                          // 새로 고쳐도 그 대화를 여실 때까지 띠에 남는다
    if (!B.made || m.id <= get("madeSeen")) return;
    put("madeSeen");
    toast(m.ok ? "다른 대화의 영상이 다 나왔습니다" : "다른 대화의 영상이 나오지 않았습니다");
  }
  // 고리가 대화에 새 말·새 카드를 붙였으면 다시 그린다
  async function maybeRefreshConv(maxMid) {
    if (S.streaming || B.refreshing || !maxMid) return;
    const have = Math.max(0, ...[...document.querySelectorAll("#msgs .msg[data-mid]")].map((m) => Number(m.dataset.mid) || 0));
    if (maxMid <= have) return;
    B.refreshing = true;
    try {
      const c = await api("GET", `/api/conversations/${S.convId}`);
      if (c.id !== S.convId || S.streaming) return;
      Object.assign(S.hands, c.hands || {});
      S.tasks = c.tasks || S.tasks;
      for (const h of Object.values(c.hands || {})) updateHand(h);
      let added = false;
      for (const m of c.messages) {
        if (m.id <= have || document.querySelector(`#msgs .msg[data-mid="${CSS.escape(String(m.id))}"]`)) continue;
        const w = addMsg(m.role, m.content, m.thinking, m.status, m.tools, m.images, m.image_sizes, m.videos); w.dataset.mid = m.id; if (m.pc0) pcZero(w);
        added = true;
      }
      if (added) { $("empty").hidden = true; refreshLive(); scrollEnd(); }
    } catch (e) { /* 다음 확인 때 */ } finally { B.refreshing = false; }
  }
  // 결정 36: 앱이 손 작업 결과를 보고 이어 답하는 중 — 그 답에 붙어서 보이고, 보내기 단추는 「멈춤」 이 된다
  async function joinFollow() {
    if (B.joining) return;
    B.joining = true;
    try {
      const c = await api("GET", `/api/conversations/${S.convId}`);
      if (c.id !== S.convId || S.streaming || !c.streaming) return;
      await maybeRefreshConv(Math.max(0, ...c.messages.map((m) => m.id)));
      if (c.id === S.convId && !S.streaming) window.PHOTO.join(c);
    } catch (e) { /* 다음 확인 때 */ } finally { B.joining = false; }
  }
  function syncBrowser(rev) {      // 9판: 허용된 사이트 표시 · 고리가 하는 일 카드
    markSites(rev.sites);
    const b = Array.isArray(rev.browser) ? rev.browser : [];
    const key = b.join(":");
    if (b.length === 2 && B.run !== key) { B.run = key; refreshRun(b[0]); }
  }
  // 다른 기기에서 ✅·⏸ 한 카드도 이 화면에서 새로고침 없이 같이 바뀌게
  async function syncHands(list) {
    if (!Array.isArray(list)) return;
    for (const [id, status, say] of list) {      // say: 유료 카드의 상태 글(「맡김 · 만드는 중」 → 「끝남」)
      const h = S.hands[String(id)];
      if (!h || h.status === status && (say === undefined || say === (h.state_text || ""))) continue;
      try { updateHand(await api("GET", `/api/hands/${id}`)); } catch (e) { continue; }
      if (status === "running") pollHand(id);
    }
  }
  function bandSet(cls, head, sub, btn) {
    const el = $("sband");
    el.className = "sband " + cls;
    $("sbandHead").textContent = head;
    $("sbandSub").textContent = sub || "";
    $("sbandSub").hidden = !sub;
    const b = $("sbandBtn");
    b.hidden = !btn;
    if (btn) { $("sbandBtnT").textContent = btn.label; b.className = "sband-btn " + (btn.cls || ""); b.onclick = btn.go; b.setAttribute("aria-label", btn.aria || btn.label); }
  }
  // 7판 r2: 띠가 다른 대화의 일을 보일 때는 맨 앞에 「다른 대화: <제목>」 — 누르면 그 대화로
  function bandConv(st) {
    const c = $("sbandConv");
    if (!c) return;
    const other = !!(st && st.other_conv && st.conv_id != null && st.conv_id !== S.convId);
    c.hidden = !other;
    $("sband").classList.toggle("is-other", other);
    if (!other) { c.onclick = null; return; }
    c.textContent = `다른 대화: ${String(st.conv_title || "제목 없는 대화").slice(0, 40)}`;
    c.setAttribute("aria-label", `다른 대화 「${st.conv_title || ""}」 로 가기`);
    c.onclick = () => openConv(st.conv_id);
  }
  function renderBand() {
    if (!$("sband")) return;
    const st = B.st;
    bandConv(st && Date.now() - B.lastOk <= 30000 ? st : null);
    if (!B.lastOk || Date.now() - B.lastOk > 30000) {
      return bandSet("is-down", "연결 끊김 — 다시 연결 중", `마지막 확인 ${fmtElapsed((Date.now() - B.lastOk) / 1000)} 전 · 앱이 켜지면 바로 이어집니다`);
    }
    if (!st) return bandSet("is-idle", "대기 중", "");
    const nowS = Date.now() / 1000 - B.skew;
    const steps = st.step_n ? `${st.step_n}단계 중 ${st.step_i}번째` : "";
    // 띠 아래 줄은 짧게: 일이 있으면 지금 단계 이름, 없으면 카드의 짧은 제목(길면 「카드 N」만 — 긴 이름은 카드 쪽에)
    const what = st.step_name || (st.text && st.text.length <= 22 ? st.text : (st.card_id ? `카드 ${st.card_id}` : st.text || ""));
    if (st.state === "running") {
      // 띠의 시계 = 이번 지시를 받은 때부터(13판 ⑬ — 새 말씀마다 0 부터), 카드의 시계 = 이 명령(「이 명령 실행 중」)
      const el = st.started_at ? `이번 지시 시작 후 ${fmtElapsed(nowS - st.started_at)}` : "";
      if (st.quiet_sec >= 180 && st.work_msg) st.work_msg = String(st.work_msg).replace(/ · \d+분째 새 소식 없음$/, "") + ` · ${Math.floor(st.quiet_sec / 60)}분째 새 소식 없음`;
      // 8판: 그림을 기다리는 동안 「그리는 중 ○초」(서버가 준 그림 시작 시각으로 이 화면이 1초마다 셈)
      if (st.drawing_since) {
        // 「시작 후 ○초」보다 그리는 시간이 길게 보이지 않게(같은 시계·같은 내림)
        const ds = Math.max(0, Math.floor(Math.min(nowS - st.drawing_since, st.started_at ? nowS - st.started_at : Infinity)));
        return bandSet("is-run", ["진행 중", steps, el].filter(Boolean).join(" · "), `그리는 중 ${ds}초${st.drawing_n > 1 ? ` · ${st.drawing_n}장` : ""}`);
      }
      // 영상·사진 고치기의 숫자는 단계 수다 — 언제나 서버가 지은 말로만(바이트로 읽지 않게)
      if (st.work_msg) return bandSet("is-run", ["진행 중", steps, el].filter(Boolean).join(" · "), `${what} · ${st.work_msg}`);
      if (st.progress && st.progress.dl) return bandSet("is-run", ["진행 중", steps, el].filter(Boolean).join(" · "), `${what} · ${dlProgText(st.progress)}`);
      if (st.progress && st.progress.message && !st.progress.total) return bandSet("is-run", ["진행 중", steps, el].filter(Boolean).join(" · "), `${what} · ${st.progress.message}`);
      if (st.progress && st.progress.total) return bandSet("is-run", ["진행 중", steps, el].filter(Boolean).join(" · "), `${what} · ${dlProgText(st.progress)}`);
      return bandSet("is-run", ["진행 중", steps, el].filter(Boolean).join(" · "), what);
    }
    if (st.state === "waiting") {
      const more = st.pending_n > 1 ? ` 외 ${st.pending_n - 1}장` : "";
      const slim = (st.paid || []).length && innerWidth <= 520 && innerHeight < 640;      // 낮은 폰 화면에서 「유료 켜짐」 과 한 줄에
      return bandSet("is-wait" + (slim ? " slim" : ""), slim ? `승인 기다림 · 카드 ${st.card_id}` : `본부장님 승인 기다림 · 카드 ${st.card_id}${more}`, [steps, st.step_name || (st.text && st.text.length <= 22 ? st.text : "")].filter(Boolean).join(" · "),
        { label: `카드 ${st.card_id} 보기`, cls: "go", aria: `카드 ${st.card_id} 로 바로 가기`, go: () => jumpCard(st.conv_id, st.card_id) });
    }
    if (st.state === "blocked") {
      const pc = !!(st.button && st.button.open === "model_keys" && !S.admin), b = st.button && st.button.label && !pc ? st.button : null;
      // 멈춤 카드가 이 대화에 있으면 까닭은 카드에만(같은 말 두 번 금지)
      const card = st.conv_id === S.convId && [...document.querySelectorAll(`.task-box.stop[data-task="${CSS.escape(String(st.task_id))}"]`)].some((e) => e.getClientRects().length);
      if (card) return bandSet("is-stop", `멈춤 · ${st.goal && st.goal.length <= 24 ? st.goal : "맡기신 일"}`, "까닭과 필요한 것은 멈춤 카드에 있습니다", b ? { label: b.label, cls: "warn", go: () => taskButton(st.conv_id, b) } : null);
      return bandSet("is-stop", `멈춤 · ${st.why_short || st.why || "이유를 적지 못했습니다"}`, pc ? pcLine("", st.need) : st.need || "",
        b ? { label: b.label, cls: "warn", go: () => taskButton(st.conv_id, b) } : null);
    }
    if (B.made && B.made.conv_id !== S.convId) {
      const m = B.made;
      return bandSet("is-idle", m.ok ? "영상이 다 나왔습니다" : "영상이 나오지 않았습니다", `다른 대화: ${m.title}`, { label: "보기", cls: "go", aria: "그 영상이 있는 대화로 가기", go: () => { B.made = null; openConv(m.conv_id); } });
    }
    if (uiNew && uiTried().n) return bandSet("is-stop", "새 판이 켜졌고, 이 창은 옛 화면입니다", "새로 고침(F5)을 누르시거나 앱을 껐다 켜 주세요. 쓰시던 글은 먼저 복사해 두세요");
    return bandSet("is-idle", "대기 중", st.done_line ? "방금 일을 마쳤습니다 · 결과는 대화의 「완료」 상자에" : "");
  }
  async function jumpCard(convId, hid) {
    if (convId != null && convId !== S.convId) await openConv(convId);
    const el = document.querySelector(`.hand[data-hid="${CSS.escape(String(hid))}"]`);
    if (!el) return toast("카드를 찾지 못했습니다");
    el.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "center" });
    el.classList.remove("flash"); void el.offsetWidth; el.classList.add("flash");
    setTimeout(() => el.classList.remove("flash"), 1800);
  }
  // 멈춤 버튼: 말 보내기(6판) · 7판 모델 받기 — 모델 페이지 열기(url) · 설정 열기(open=model_keys)
  function taskButton(convId, b) {
    if (b && b.url && /^https?:\/\//.test(b.url)) return window.open(b.url, "_blank", "noopener,noreferrer");
    if (b && b.open === "model_keys") return openModelKeys();
    return sayFromBand(convId, (b && (b.say || b.label)) || "");
  }
  async function sayFromBand(convId, text) {
    if (S.streaming) return toast("답을 받는 중입니다");
    if (convId != null && convId !== S.convId) await openConv(convId);
    $("input").value = text;
    autoGrow();
    updateSend();
    send();
  }
  // 멈춤·완료 줄(대화 안): 서버 기록(일)으로 그린다 — 왜 · 해 본 것(실제 카드) · 필요한 것 + 버튼 하나 / 완료 한 줄
  function taskNote(wrap, body, t) {
    const task = S.tasks[String(t.task_id)];
    wrap.classList.add(t.type === "task_block" ? "task-stop" : "task-done");
    if (!task) return;
    body.hidden = true;
    const box = document.createElement("div");
    box.className = "task-box " + (t.type === "task_block" ? "stop" : "done");
    const hd = document.createElement("p"); hd.className = "task-head";
    hd.append(svg(t.type === "task_block" ? ICON.alert : ICON.check));
    const ht = document.createElement("span");
    box.append(hd);
    if (t.type === "task_done") {
      ht.textContent = "완료";
      hd.append(ht);
      const p = document.createElement("p"); p.className = "task-line";
      const say = String(task.done_line || "").replace(/^완료 — /, "").split("\n");
      while (say.length > 1 && RECORD.test(say[0])) box.append(recordLine(document.createElement("p"), say.shift()));
      p.append(renderPath(say.join("\n")));
      box.append(p);
      wrap.append(box);
      return;
    }
    const b = task.blocked || {};
    ht.textContent = `멈춤 — ${task.goal}`;
    hd.append(ht);
    const dl = document.createElement("dl"); dl.className = "task-kv";
    const row = (k, v) => { const dt = document.createElement("dt"); dt.textContent = k; const dd = document.createElement("dd"); dd.append(renderPath(v)); dl.append(dt, dd); };
    row("왜", b.why || "");
    const tried = Array.isArray(b.tried) ? b.tried : [];
    tried.forEach((x, i) => row(tried.length > 1 ? `해 본 것 ${i + 1}` : "해 본 것", (x.cards || []).length ? `${x.text} (카드 ${x.cards.join(", ")})` : x.text));
    const pcOnly = !!(b.button && b.button.open === "model_keys" && !S.admin);
    row("필요한 것", pcOnly ? pcLine(b.site, b.need) : b.need || "");
    box.append(dl);
    const bt = pcOnly ? null : b.button;
    if (bt && bt.label) {
      const btn = document.createElement("button"); btn.type = "button"; btn.className = "task-btn";
      btn.append(Object.assign(document.createElement("span"), { className: "in", textContent: bt.label }));
      btn.addEventListener("click", () => taskButton(task.conv_id, bt));
      box.append(btn);
    }
    wrap.append(box);
    box.dataset.task = t.task_id;
    if (window.ROOM) queueMicrotask(window.ROOM.stops);      // 13판: 살아 있는 멈춤 카드는 하나(옛 것은 한 줄)
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden && !$("app").hidden) bandPoll(); });

  // 코드 복사
  $("msgs").addEventListener("click", async (e) => {
    const b = e.target.closest(".code-copy");
    if (!b) return;
    const code = b.closest(".codeblock").querySelector("pre code").textContent;
    try { await navigator.clipboard.writeText(code); toast("복사했습니다"); }
    catch (err) { toast("복사하지 못했습니다"); }
  });

  // 17판: 맨 아래가 여러 컷 영상의 완성본이면 그 영상의 윗부분이 위 띠에 가리지 않는 자리까지만 내린다
  function showFilm() {
    const ms = [...document.querySelectorAll("#msgs .msg")].filter((m) => !m.hidden).slice(-3), at = ms.map((m) => !!m.querySelector(".film video")).lastIndexOf(true);
    if (at < 0 || ms.slice(at + 1).some((m) => m.classList.contains("user") || m.querySelector(".hand"))) return;
    const by = ms[at].querySelector(".film video").getBoundingClientRect().top - bandEdge() - 24;
    if (by < 0) $("chat").scrollTop += by;
  }
  function scrollEnd(force) {
    const c = $("chat");
    if (force || S.stick) { c.scrollTop = c.scrollHeight; S.keepTop = true; keepWarn(); showFilm(); }
    fitEmpty();
  }
  // 위 띠 아래 끝(띠를 접었으면 대화 칸 위 끝)
  function bandEdge() {
    const b = [$("sband"), $("useBar")].filter((x) => x && !x.hidden && x.offsetWidth).map((x) => (x.closest(".band-wrap, .top-stack") || x).getBoundingClientRect().bottom);
    return b.length ? Math.max(0, ...b) : $("chat").getBoundingClientRect().top;
  }
  // 15판: 빈 화면 — 위 띠와 입력 칸 사이에 남은 높이로 정한다(기기 이름이 아니라). 모자라면 얼굴 작게 → 얼굴 없이 → 자주 쓰는 말 한 줄로 → 제목과 이어 하기만
  function fitEmpty() {
    const e = $("empty"), box = document.querySelector(".glass-box"), c = $("chat");
    if (e.hidden || !e.offsetWidth || !box) return;
    const edge = bandEdge(), end = box.getBoundingClientRect().top, low = e.querySelector(".starters");
    let first = null;
    for (const lv of ["", "e1", "e1 e2", "e1 e2 e3", "e1 e2 e3 e4"]) {
      e.className = ("empty " + lv).trim();
      first = [...e.children].find((x) => x.offsetHeight);
      if (low.offsetTop + low.offsetHeight - first.offsetTop <= end - edge - 28) break;
    }
    // 자리(offsetTop)는 떠오르는 움직임과 상관없다. 띠와 위 가장자리 스며듦(20px)에 가린 만큼만 내리고, 입력 칸에 가린 만큼만 올린다
    const at = restTop(e), top = at + first.offsetTop - edge - 20, over = at + low.offsetTop + low.offsetHeight - end + 8;
    const by = top < 0 ? top : over > 0 ? Math.min(over, top) : 0;
    if (Math.abs(by) > 1) c.scrollTop += by;
  }
  // 9판 r1: 낮은 창에서 확인 기다리는 카드의 윗줄(빨간 줄)이 위 띠 밑에 숨지 않게 — 띠 아래 12px 부터 보이게 내린다.
  //  카드가 길어 다 안 들어가면 버튼보다 빨간 줄이 먼저. 사용자이 손으로 밀면 더는 움직이지 않는다
  // 떠오르는 움직임을 뺀 제자리 윗줄 — 움직이는 중에 재면 다 자리 잡은 뒤 빨간 줄이 띠 밑에 숨는다
  function restTop(el) {
    const chat = $("chat"); let y = 0, a = el;
    while (a && a !== chat && chat.contains(a)) { y += a.offsetTop + (a === el ? 0 : a.clientTop); a = a.offsetParent; }
    if (a !== chat) y -= chat.offsetTop;
    return chat.getBoundingClientRect().top + chat.clientTop + y - chat.scrollTop;
  }
  // 낮은 창에서 카드가 다 안 들어가면 가운데 칸만 밀어 보게 줄인다 — 빨간 줄과 승인 버튼은 언제나 같이 보이게
  //  그래도 모자라면 같은 말을 두 번 적은 줄을 접는다(tight). 가려진 것이 있으면 몇 가지인지 아래에 적는다
  function fitCard(el, edge) {
    const f = el.querySelector(".hand-face"), box = document.querySelector(".glass-box"), last = el.querySelector(".hand-actions");
    if (!box || !last) return;
    const room = box.getBoundingClientRect().top - edge - 12 - 16, over = () => last.getBoundingClientRect().bottom - el.getBoundingClientRect().top - room;
    const at = f ? f.scrollTop : 0;
    let more = el.querySelector(".face-more");
    if (el.querySelector(".hand-raw[open]") || el.classList.contains("redlow")) {      // 원문을 펼치셨으면 줄이지 않는다(줄이 반만 보이던 것). 빨간 줄을 단추 위로 모은 카드도 — 나머지는 위로 밀어 보신다
      el.classList.remove("tight");
      if (f) { f.style.maxHeight = ""; f.classList.remove("cut", "cut-over"); }
      if (more) more.hidden = true;
      return;
    }
    for (const tight of [false, true]) {
      el.classList.toggle("tight", tight);
      if (f) { f.style.maxHeight = ""; f.classList.remove("cut", "cut-over"); }
      if (more) more.hidden = true;
      if (over() <= 0) return;
      if (!f) continue;
      if (!more) {
        more = document.createElement("button"); more.type = "button"; more.className = "face-more";
        more.addEventListener("click", () => { const end = faceEnd(f); f.scrollTo({ top: end ? 0 : f.scrollTop + f.clientHeight - 24, behavior: reduceMotion ? "auto" : "smooth" }); });
        f.addEventListener("scroll", () => faceMore(f, more), { passive: true });
        f.after(more);
      }
      more.hidden = false; more.classList.remove("over"); f.classList.remove("cut-over");
      let h = f.offsetHeight - over();
      if (h < 96 && !tight) continue;
      const lap = el.getBoundingClientRect().bottom - last.getBoundingClientRect().bottom - 8;      // 단추 밑 여백까지 입력 칸 위에(테두리가 밑으로 들어가지 않게)
      if (!tight && lap > 0 && h - lap >= 96) h -= lap;
      // 목록이 아닌 카드에서 그 단추 자리 때문에 빨간 줄이 밀리면 단추를 칸 오른쪽 아래에 얹는다(자리를 차지하지 않음)
      if (h < 44 && !f.dataset.items) { more.classList.add("over"); h = f.offsetHeight - over(); if (h >= f.offsetHeight) { more.hidden = true; return; } f.classList.add("cut-over"); }
      f.style.maxHeight = Math.max(tight ? 44 : 52, h) + "px"; f.classList.add("cut"); f.scrollTop = at;
      faceMore(f, more);
      return;
    }
  }
  // 끝: 다 내렸거나, 내린 뒤 한 줄도 안 되게 남음(소수점·여백 몇 px 때문에 「더 있음」 이 남지 않게)
  function faceEnd(f) { const left = f.scrollHeight - f.clientHeight - f.scrollTop; return left <= 2 || left < 20 && f.scrollTop > 2; }
  function faceMore(f, more) {
    const end = faceEnd(f), bottom = f.getBoundingClientRect().bottom;
    const n = f.dataset.items ? [...f.querySelectorAll("dt")].filter((d) => d.getBoundingClientRect().top + 20 > bottom).length : 0;
    more.textContent = end ? "맨 위로" : n ? `아래로 ${n}가지 더 있음` : "아래로 더 있음";
    more.classList.toggle("end", end);
  }
  function keepWarn() {
    if (!S.keepTop) return;
    const cards = document.querySelectorAll("#chat .hand.is-pending"), el = cards[cards.length - 1];
    if (!el || !el.offsetWidth) return tightLevel(0);
    // 카드 뒤에 새 말이나 답이 붙었으면 카드에 붙들리지 않는다 — 맨 아래 새 답을 보인다
    const msgs = [...document.querySelectorAll("#msgs .msg")].filter((m) => !m.hidden && m.offsetHeight);
    if (!msgs.length || msgs[msgs.length - 1] !== el.closest(".msg")) return tightLevel(0);
    levelCard(el);
  }
  // 새로 뜬 카드의 대화는 입력 칸 쪽에 붙인다(app.css .low-anchor) — 카드 위로 글이 이어 붙어도 위 빈자리로 자라 단추가 움직이지 않는다. 대화를 새로 열거나 말씀을 보내시면 푼다
  const letGo = () => document.querySelector(".chat-col").classList.remove("low-anchor");
  // 떠오르는 움직임(밀림·0.985배)이 도는 동안에도 끝난 모양으로 잰다 — 재는 사이만 끝으로 보냈다가 되돌린다(뜨는 순간 자리를 잘못 세어 모양이 바뀌던 것)
  function steady(el, f) {
    const run = [];
    for (const x of [el, el.closest(".msg")]) for (const a of x && x.getAnimations ? x.getAnimations() : []) {
      try { const end = a.effect.getComputedTiming().endTime; if (isFinite(end) && a.currentTime < end) { run.push([a, a.currentTime]); a.currentTime = end; } } catch (e) { /* 없으면 그대로 */ }
    }
    try { return f(); } finally { for (const [a, t] of run) a.currentTime = t; }
  }
  // 15판: 빨간 줄과 승인 단추가 한 화면에 다 보일 때까지 한 단계씩 — ① 위 띠 한 줄 ② 빨간 줄을 단추 바로 위로 ③ 위 띠 접기 ④ 머리 줄도 접고 단추를 붙박이로(빨간 줄이 화면보다 길 때 — 한 화면씩 보신다)
  function levelCard(el) {
    steady(el, () => {
      for (let lv = 0; lv < 5; lv++) {
        tightLevel(lv, el);
        placeCard(el);
        if (redsShown(el)) break;
      }
    });
  }
  function tightLevel(lv, el) {
    const app = $("app").classList;
    app.toggle("low-card", lv > 0); app.toggle("no-band", lv > 2); app.toggle("red-page", lv > 3);
    document.querySelectorAll("#chat .hand.redlow, #chat .hand.redpage").forEach((x) => { if (x !== el || lv < 2) x.classList.remove("redlow"); if (x !== el || lv < 4) x.classList.remove("redpage"); });
    if (el && lv > 1) el.classList.add("redlow");
    if (el && lv > 3) el.classList.add("redpage");
  }
  const redsOf = (el) => [...el.querySelectorAll(":scope > .hand-warn, .hand-sum:has(.hand-tag.danger), .bsite-w")].filter((x) => x.offsetHeight);
  // 글을 읽을 수 있는 자리: 위 띠(와 스며듦) 아래 ~ 입력 칸(붙박이 단추) 위
  function redZone(el) {
    const end = document.querySelector(".glass-box").getBoundingClientRect().top - 1, page = el.classList.contains("redpage") && el.querySelector(".hand-actions");
    return [bandEdge() + ($("app").classList.contains("no-band") ? 2 : 10), page ? Math.min(end, page.getBoundingClientRect().top) : end];
  }
  function redsShown(el) {
    const [top, end] = redZone(el), act = el.querySelector(".hand-actions"), ok = (x, z) => { const q = x.getBoundingClientRect(); return q.top >= top && q.bottom <= z; };
    return redsOf(el).every((x) => ok(x, end)) && (!act || ok(act, document.querySelector(".glass-box").getBoundingClientRect().top - 1));
  }
  // 보신 빨간 줄은 여기 한 곳에서만 센다: 카드가 다 떠올라 0.5초 넘게 가만히 있는 동안 읽을 수 있는 자리에 든 만큼(줄마다 위에서 아래까지 0~1).
  //  떠오르는 중이거나 휙 지나간 줄, 설정·서랍 같은 것이 덮은 동안, 방금 옮겨 보인 자리는 세지 않는다. 차례로 다 보였으면 본 것 — 승인은 이 셈 하나로만 열린다(redsFirst)
  const covered = () => $("app").hidden || document.hidden || !$("splash").hidden || !$("settings").hidden || !$("viewer").hidden || !!sheetDone || $("drawer").classList.contains("open");
  const still = {};
  setInterval(() => {
    if (covered()) { for (const k of Object.keys(still)) delete still[k]; return; }
    document.querySelectorAll("#chat .hand.is-pending").forEach((el) => {
      const id = el.dataset.hid, z = redZone(el), at = [...redsOf(el)].map((x) => Math.round(x.getBoundingClientRect().top)).concat(z.map(Math.round), el.offsetHeight).join();
      const rising = [el, el.closest(".msg")].some((x) => x && x.getAnimations && x.getAnimations().some((a) => a.playState === "running" && isFinite(a.effect.getComputedTiming().endTime)));
      if (rising) { delete still[id]; return; }
      if (!still[id] || still[id].at !== at) { still[id] = { at, t: performance.now() }; return; }
      if (performance.now() - still[id].t < 500) return;      // 0.1초마다 보므로 실제로는 0.5~0.6초
      const seen = (S.redSeen = S.redSeen || {})[id] = S.redSeen[id] || new Map();
      for (const x of redsOf(el)) {
        const q = x.getBoundingClientRect(), a = Math.max(0, (z[0] - q.top) / q.height), b = Math.min(1, (z[1] - q.top) / q.height);
        if (b <= a) continue;
        const all = [...(seen.get(x.textContent) || []), [a, b]].sort((m, n) => m[0] - n[0]), out = [all[0].slice()], gap = 1 / q.height;
        for (const v of all) { const l = out[out.length - 1]; if (v[0] <= l[1] + gap) l[1] = Math.max(l[1], v[1]); else out.push(v.slice()); }
        seen.set(x.textContent, out);
      }
      const ok = el.querySelector(".hand-btn.ok.held");
      if (ok) { ok.classList.remove("held"); if (!unseen(el)) redToast("다 보셨습니다 · 이제 누르시면 됩니다"); }
      moreRed(el);
    });
  }, 100);
  // 붙박이 단추: 다 보시기 전에는 「빨간 줄 더 보기」
  function moreRed(el) {
    const ok = el.querySelector(".hand-btn.ok"), more = el.classList.contains("redpage") && !!unseen(el);
    if (!ok || more === ok.classList.contains("more-red")) return;
    if (!ok.dataset.name) ok.dataset.name = ok.getAttribute("aria-label") || "";
    ok.classList.toggle("more-red", more);
    ok.setAttribute("aria-label", more ? "빨간 줄 더 보기" : ok.dataset.name);
  }
  function redToast(t) {      // 입력 칸 위에 얹는다 — 빨간 줄도 단추도 덮지 않게
    toast(t);
    const b = document.querySelector(".glass-box").getBoundingClientRect();
    $("toast").style.top = Math.max(b.top + 2, b.top + (b.height - $("toast").offsetHeight) / 2) + "px";
  }
  // 아직 덜 보신 첫 빨간 줄과 그 안에서 못 보신 자리(0~1)
  function unseen(el) {
    const seen = (S.redSeen || {})[el.dataset.hid] || new Map();
    for (const x of redsOf(el)) {
      const v = seen.get(x.textContent) || [], px = 2 / x.offsetHeight;
      if (v.length !== 1 || v[0][0] > px || v[0][1] < 1 - px) return { x, at: !v.length || v[0][0] > px ? 0 : v[0][1] };
    }
    return null;
  }
  function redsFirst(btn) {
    const el = btn.closest(".hand.is-pending");
    if (!el) return false;
    const gap = performance.now() - (el._press || 0); el._press = performance.now();
    if (!unseen(el)) return !!el._stopped && gap < 200;      // 한 번 막힌 카드는 마구 누르시던 손이 멈춘 뒤에만
    el._stopped = true;
    if (btn.classList.contains("held")) return true;          // 보여 드린 자리를 보실 동안(0.5~0.6초) — 단추가 잠깐 흐려져 있다
    btn.classList.add("held");
    if (!covered() && steady(el, () => redsShown(el))) return true;      // 이미 다 보이는 자리다(막 떠오른 카드) — 잠깐만
    S.keepTop = false;
    if (!el.classList.contains("redpage")) levelCard(el);      // 먼저 빨간 줄과 단추가 같이 보이는 자리로
    if (el.classList.contains("redpage")) {      // 줄이 화면보다 길면 못 보신 데부터 한 화면씩
      const u = unseen(el), [top, end] = redZone(el), q = u.x.getBoundingClientRect(), last = Math.max(...redsOf(el).map((x) => x.getBoundingClientRect().bottom));
      const from = q.top + u.at * q.height - (u.at ? 22 : 0) - top;      // 끊긴 줄이 다시 온전히 보이게 한 줄 겹쳐
      $("chat").scrollTop += Math.min(from, Math.max(last - end + 2, q.top - top));
      moreRed(el);
      redToast(end - top < 24 ? "화면이 낮아 빨간 줄이 보이지 않습니다 · 키보드를 내리신 뒤 눌러 주세요" : "빨간 줄을 이어서 보여 드립니다");
    } else redToast(redsOf(el).every((x) => x.classList.contains("paid")) ? "금액 줄을 먼저 보여 드립니다 · 보신 뒤 다시 눌러 주세요" : "빨간 줄을 먼저 보여 드립니다 · 보신 뒤 다시 눌러 주세요");
    return true;
  }
  function placeCard(el) {
    const edge = bandEdge();
    fitCard(el, edge);
    // 맨 아래가 기본, 그러면 윗줄이 띠에 가릴 때만 그만큼 위에서 멈춤. 늘 처음부터 다시 셈해 앞서 올려 둔 몫이 남지 않게(승인 버튼이 입력 칸 밑에 숨던 것)
    //  그래도 다 못 들어가는 창에서는 승인·취소 단추가 먼저 보이게
    const c = $("chat"), act = el.querySelector(".hand-actions"), bx = document.querySelector(".glass-box");
    const low = act && bx ? restTop(el) + act.getBoundingClientRect().bottom - el.getBoundingClientRect().top - bx.getBoundingClientRect().top + 12 : -1e6;
    const want = Math.min(c.scrollHeight - c.clientHeight, c.scrollTop + Math.max(restTop(el) - edge - 12, low));
    if (Math.abs(want - c.scrollTop) > 1) c.scrollTop = want;
    if (el.classList.contains("redpage")) { c.scrollTop += Math.min(...redsOf(el).map((x) => x.getBoundingClientRect().top)) - redZone(el)[0]; moreRed(el); }      // 화면보다 긴 빨간 줄은 첫 줄부터
  }
  for (const ev of ["wheel", "touchmove", "pointerdown", "keydown"]) $("chat").addEventListener(ev, () => { S.keepTop = false; }, { passive: true });
  addEventListener("resize", () => requestAnimationFrame(() => { keepWarn(); fitEmpty(); }));
  $("chat").addEventListener("scroll", () => {
    const c = $("chat");
    S.stick = c.scrollHeight - c.scrollTop - c.clientHeight < 120 || !!S.keepTop;      // keepWarn 이 올려 둔 것은 바닥에 있는 것으로 친다
  }, { passive: true });

  // ---------------- 15판: Enter 보내기 · 입력 칸 커서 · 카드를 글쇠로 ----------------
  const KEYS = (() => {
    const inp = $("input"), now = () => performance.now(), vv = window.visualViewport;
    const HANGUL = /[\u1100-\u11FF\u3130-\u318F\uAC00-\uD7A3]$/;

    // ---- 어떤 키보드인가 ----
    // 브라우저는 키보드가 붙었는지 알려 주지 않는다. 그래서 ① 넓은 화면인지(짧은 변 600 이상 — 휴대폰은 눕혀도 393 이라 언제나 아님)
    // ② 화면 키보드가 화면을 줄였는지(150px 넘게 — 아이패드가 하드웨어 키보드 때 띄우는 띠 약 70px 는 아님) ③ 진짜 글쇠가 눌렸는지로 가른다.
    let large = false;      // 한 번 넓은 화면이었으면 계속 — 화면 키보드가 창 높이를 줄여도 휴대폰으로 바뀌지 않게
    const small = () => !(large = large || Math.min(screen.width, screen.height) >= 600);
    const big = () => !small() && innerWidth >= 768;
    const mouse = matchMedia("(hover: hover) and (pointer: fine)");
    let kind = null, fullW = 0, fullH = 0, autoAt = -1e9, tapAt = -1e9;
    try { kind = localStorage.getItem("kbd"); } catch (e) { /* 저장소 막힘 — 모름으로 */ }
    // 카드의 「키보드로 고르기」 한 줄은 하드웨어 키보드로 가려진 태블릿에서만(PC 화면은 전과 같게)
    const mark = () => { const on = kind === "hard" && big() && !mouse.matches, h = document.documentElement.classList; if (h.contains("kb-hard") !== on) { h.toggle("kb-hard", on); requestAnimationFrame(() => scrollEnd()); } };
    const setKind = (k) => { if (k === kind) return; kind = k; mark(); try { localStorage.setItem("kbd", k); } catch (e) { /* 이번만 */ } };
    const softUp = () => fullH - (vv ? vv.height * vv.scale : innerHeight) > 150;
    // 커서를 저절로 둘 화면: PC, 또는 화면 키보드를 쓰는 것으로 알려지지 않은 넓은 화면
    const typing = () => (mouse.matches && (!small() || !navigator.maxTouchPoints)) || (big() && kind !== "soft");
    function measure() {
      if (innerWidth !== fullW) { fullW = innerWidth; fullH = 0; }
      fullH = Math.max(fullH, innerHeight);
      mark();
      if (!big() || document.activeElement !== inp || !softUp()) return;
      setKind("soft");
      if (now() - autoAt < 1500 && tapAt < autoAt) inp.blur();      // 앱이 스스로 둔 커서 때문에 화면 키보드가 떴다 — 바로 내리고, 다음부터 스스로 두지 않는다
    }
    measure();
    addEventListener("resize", measure);
    if (vv) vv.addEventListener("resize", measure);
    addEventListener("pointerdown", () => { tapAt = now(); }, { capture: true, passive: true });

    // ---- 커서를 입력 칸에 ----
    // force: 앱을 열거나 대화를 바꿀 때. 아니면(답이 끝남·창을 닫음) 커서가 아무 데도 없을 때만 — 카드 단추에 두신 커서나 고르신 글은 건드리지 않는다
    function cursor(force) {
      setTimeout(() => {
        if (!typing() || $("app").hidden || document.hidden) return;
        if (!$("viewer").hidden || sheetDone || $("drawer").classList.contains("open") || !$("settings").hidden) return;
        const a = document.activeElement, idle = !a || a === document.body || a === $("btnSend") || a.id === "btnQueue" || !a.getClientRects().length;
        if (a === inp || !(idle || (force && !a.matches("input, textarea, select") && !a.closest(".hand")))) return;
        const sel = getSelection();
        if (!force && sel && !sel.isCollapsed) return;
        autoAt = now();
        inp.focus({ preventScroll: true });
      }, 0);
    }

    // ---- Enter = 보내기 (화면 키보드·하드웨어 키보드 똑같이) · 줄바꿈은 Shift+Enter ----
    // 한 번 누른 Enter 가 오는 꼴(기기마다 다름)
    //  크롬 PC·하드웨어 키보드: keydown Enter(13). 한글 조합 중이면 keydown(229·isComposing) → compositionend → 맥·윈도우는 keydown(13) 이 한 번 더
    //  안드로이드 화면 키보드: keydown(Unidentified·229) → beforeinput 줄바꿈, 또는 keydown Enter(13)
    //  사파리: compositionend 가 먼저 → keydown(229·isComposing=false)
    // 그래서 ① 조합 중이면 끝 글자가 굳은 뒤에 보내고 ② 한 번 누름은 used 로 한 번만 센다. 붙여 넣은 줄바꿈(insertFromPaste)은 손대지 않는다.
    const E = { comp: false, word: "", endAt: -1e9, want: 0, t: 0, used: false, usedT: 0, shift: false, line: false, strip: false };
    const isEnter = (e) => e.key === "Enter" || e.keyCode === 13 || e.code === "Enter" || e.code === "NumpadEnter";
    function fire() {
      E.want = 0; clearTimeout(E.t);
      if (E.used) return;
      E.used = true; clearTimeout(E.usedT);
      E.usedT = setTimeout(() => { E.used = false; }, 500);
      send();
    }
    // sure: 글쇠가 조합기에 먹히지 않고 넘어온 진짜 Enter. 아니면 한글일 때만 보낸다(한자·일본어·중국어 고르기를 끝내는 Enter 는 고르기만)
    function later(sure) {
      E.want = sure ? 2 : Math.max(E.want, 1);
      clearTimeout(E.t);
      E.t = setTimeout(() => {
        const ok = E.want === 2 || HANGUL.test(E.word);
        E.want = 0;
        if (!ok) return;
        if (E.comp) { inp.blur(); inp.focus({ preventScroll: true }); }      // 조합이 끝났다는 말이 오지 않는 키보드 — 칸을 잠깐 놓아 끝 글자를 굳힌다
        fire();
      }, E.comp ? 250 : 0);
    }
    inp.addEventListener("compositionstart", () => { E.comp = true; E.word = ""; });
    inp.addEventListener("compositionupdate", (e) => { E.word = e.data || ""; });
    inp.addEventListener("compositionend", (e) => { E.comp = false; E.word = e.data || E.word; E.endAt = now(); if (E.want) later(E.want === 2); });
    inp.addEventListener("keydown", (e) => {
      E.line = false;
      if (!isEnter(e)) { E.used = false; return; }
      if (e.shiftKey && (E.shift || !softUp())) { E.line = true; return; }      // 아이패드 화면 키보드는 첫 글자 대문자 상태에서 shiftKey 를 참이라 한다 — 그때는 진짜 Shift 를 눌렀을 때만
      if (e.repeat) return e.preventDefault();                                   // 누르고 있어도 한 번
      if (E.comp || e.isComposing) { if (e.keyCode === 13) e.preventDefault(); return later(e.keyCode === 13); }
      if (e.keyCode !== 229) { e.preventDefault(); return fire(); }
      if (now() - E.endAt < 300 && HANGUL.test(E.word)) { e.preventDefault(); later(true); }      // 사파리: 방금 조합을 끝낸 그 Enter
    });
    inp.addEventListener("keyup", (e) => { E.line = false; if (isEnter(e) && !E.want) E.used = false; });
    inp.addEventListener("beforeinput", (e) => {
      if (!["insertLineBreak", "insertParagraph"].includes(e.inputType) && !(e.data === "\n" && /^insert(Text|CompositionText)$/.test(e.inputType))) return;
      if (E.line) { E.line = false; return; }
      if (e.cancelable) e.preventDefault(); else E.strip = true;
      if (E.comp || E.strip) later(true); else fire();
    });
    inp.addEventListener("input", () => {
      if (!E.strip) return;
      E.strip = false;
      const p = inp.selectionStart;
      if (inp.value[p - 1] === "\n") { inp.value = inp.value.slice(0, p - 1) + inp.value.slice(p); inp.setSelectionRange(p - 1, p - 1); }
    });

    // ---- 확인 카드를 글쇠로 ----
    // 커서는 스스로 카드로 가지 않는다(치던 Enter 가 허락이 되지 않게). 빈 입력 칸의 ↑ 나 Shift+Tab 으로 가면 먼저 「취소」 에 선다 → ← → 로 고르고 Enter. ↓·Esc 는 입력 칸으로
    const btns = (c) => [...c.querySelectorAll(".hand-actions .hand-btn")].filter((b) => !b.disabled && b.getClientRects().length);
    const cards = () => [...document.querySelectorAll("#chat .hand.is-pending")].filter((c) => btns(c).length);
    function toCard(c) {
      if (!c) return false;
      btns(c)[0].focus({ preventScroll: true });
      S.keepTop = true; keepWarn();                 // 빨간 줄과 단추가 같이 보이는 자리로
      if (cards().pop() !== c || !steady(c, () => redsShown(c))) revealActions(c);
      return true;
    }
    inp.addEventListener("keydown", (e) => {
      if (e.isComposing || E.comp || e.ctrlKey || e.metaKey || e.altKey) return;
      if ((e.key === "Tab" && e.shiftKey) || (e.key === "ArrowUp" && !e.shiftKey && !inp.value)) { if (toCard(cards().pop())) e.preventDefault(); }
    });
    $("chat").addEventListener("keydown", (e) => {
      const b = e.target.closest && e.target.closest(".hand.is-pending .hand-actions .hand-btn"), way = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -1, ArrowDown: 1 }[e.key];
      if (!b || !way || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return;
      e.preventDefault();
      const c = b.closest(".hand"), list = btns(c), all = cards();
      if (e.key === "ArrowLeft" || e.key === "ArrowRight") { const n = list[list.indexOf(b) + way]; if (n) n.focus({ preventScroll: true }); }
      else { const n = all[all.indexOf(c) + way]; if (n) toCard(n); else if (way > 0) inp.focus({ preventScroll: true }); }
    });
    /** 카드를 다시 그려도 커서가 그 단추에 남게. 글이나 상태가 달라졌으면 남기지 않는다(바뀐 것을 모르고 누르시지 않게). */
    function holdCard(el) {
      const a = document.activeElement;
      if (!a || !el.contains(a) || !a.classList.contains("hand-btn")) return () => {};
      const face = () => el.className.replace(/ (tight|redlow|redpage|flash)\b/g, "") + "\n" + [...el.querySelectorAll(".hand-warn, .hand-body > *:not(.face-more)")].map((x) => x.textContent).join("\n"), was = face(), name = a.getAttribute("aria-label"), run = el.classList.contains("is-running");
      return () => {
        const same = run ? el.classList.contains("is-running") : face() === was;
        const n = same && [...el.querySelectorAll(".hand-btn")].find((b) => b.getAttribute("aria-label") === name);
        if (n) n.focus({ preventScroll: true }); else cursor();
      };
    }
    document.addEventListener("keydown", (e) => {
      if (e.key === "Shift") E.shift = true;
      // 진짜 글쇠: 화면 키보드는 code 가 비어 있거나(안드로이드) 화면을 줄인 채로 온다(아이패드)
      if (/^(Key|Digit|Arrow|Tab|Escape|Shift)/.test(e.code || "") && !softUp()) setKind("hard");
      // 누르고 있어 되풀이된 Enter·스페이스는 카드·확인 창의 단추를 누르지 못한다
      if (e.repeat && (e.key === "Enter" || e.key === " ") && e.target.closest && e.target.closest(".hand button, .sheet button")) e.preventDefault();
    }, true);
    document.addEventListener("keyup", (e) => { if (e.key === "Shift") E.shift = false; }, true);
    addEventListener("blur", () => { E.shift = false; });
    return { cursor, big, holdCard };
  })();

  // ---------------- 보내기·멈춤 ----------------
  function updateSend() {
    const b = $("btnSend");
    b.classList.toggle("is-blank", !S.streaming && !$("input").value.trim() && !S.atts.length && !S.vids.length);
  }
  function setStreaming(on) {
    S.streaming = on;
    const b = $("btnSend");
    b.classList.toggle("stop", on);
    b.setAttribute("aria-label", on ? "멈춤" : "보내기");
    b.querySelector(".sr").textContent = on ? "멈춤" : "보내기";
    b.type = on ? "button" : "submit";
    updateSend();
    if (window.ROOM) window.ROOM.sync();
    if (!on) KEYS.cursor();
  }

  // 14판: 위 띠의 말을 답 자리의 말과 같게(띠는 3초마다 묻는다 — 그 사이 다른 말을 하지 않게)
  function bandSay(t) {
    const st = B.st;
    if (!st || st.state !== "running" || st.conv_id !== S.convId || st.task_id != null || st.text === t) return;
    st.text = t; renderBand();
  }
  // q: 줄 서 있던 말씀(13판 ㉒) — 입력 칸은 건드리지 않고 그 글로 보낸다
  async function send(q) {
    const text = q ? q.text : $("input").value;
    if (S.streaming) return q || !window.ROOM ? undefined : window.ROOM.add(text);
    if (!text.trim() && !S.atts.length && !S.vids.length) return;
    if (S.movedTo && window.ROOM) {      // 새 방을 여는 동안 글이 입력 칸에 남아 있다 — 그사이 한 번 더 눌러도 두 번 보내지 않게
      if (!q && S.hopping) return;
      if (!q) S.hopping = true;
      try { await window.ROOM.hop(); } finally { if (!q) S.hopping = false; }
    }
    if ((S.picking && !q) || S.atts.some((a) => !a.b64)) return toast("사진을 준비하고 있습니다 · 잠시 뒤 보내 주세요");
    if (S.vids.some((v) => !v.done && !v.err)) return toast("영상을 올리는 중입니다 · 다 올라가면 보내 주세요");
    if (S.vids.some((v) => v.err)) return toast("올리지 못한 영상을 빼고 다시 넣어 주세요");
    window.PHOTO.say("");
    const atts = q ? [] : S.atts.slice();
    const vids = q ? [] : S.vids.slice();
    if (!q) {
      $("input").value = "";
      autoGrow();
      clearAtts();
      S.vids = []; renderTray(); updateSend();
    }
    hideToast();
    letGo();
    $("empty").hidden = true;
    if (q && q.again) q.sent = true;
    const userWrap = addMsg("user", text, "", "", null, atts.map((a) => a.dataUrl), atts.map((a) => [a.w, a.h]), vids.map(vidPublic));
    // 보내기가 실패하면(409·연결 끊김) 넣어 둔 글과 사진을 입력 칸에 되살린다
    // 돌려주는 값 = 실제로 되살린 것만 말하는 안내 문장(되살린 게 없으면 빈 글)
    const restore = () => {
      let t = false, p = false;
      if (q) { if (q.back) q.back(); return ""; }
      if (!$("input").value && text.trim()) { $("input").value = text; autoGrow(); t = true; }
      if (atts.length && !S.atts.length && S.vision === true) { S.atts = atts.slice(); renderTray(); p = true; }
      if (vids.length && !S.vids.length) { S.vids = vids.slice(); renderTray(); p = true; }
      updateSend();
      const thing = vids.length && !atts.length ? "영상" : (vids.length ? "사진·영상" : "사진");
      const what = t && p ? `글과 ${thing}은` : t ? "글은" : p ? `${thing}은` : "";
      return what ? ` 보내려던 ${what} 입력 칸에 되살렸습니다.` : "";
    };
    const bot = addMsg("assistant", "", "");
    bot.classList.add("streaming");
    const body = bot.querySelector(".md");
    const th = bot.querySelector("details.think");
    const thBody = bot.querySelector(".think-body");
    const thLabel = bot.querySelector(".think-label");
    const pending = document.createElement("p");
    pending.className = "pending";
    const pt = document.createElement("span");
    pt.className = "shimmer";
    pt.textContent = S.think ? "생각하고 있습니다" : "답을 고르고 있습니다";
    pending.append(pt);
    body.before(pending);
    S.stick = true;
    scrollEnd(true);
    S.sendAt = performance.now();
    setStreaming(true);
    const wasNew = !S.convId;
    let acc = "", thinkAcc = "", ended = null, raf = 0;
    const ranges = [];
    let shownLen = 0;
    const marks = [];                    // 13판 ㉒ 도중에 「지금 보내기」 하신 말씀과 그때까지 나온 글 길이
    const paint = () => {
      raf = 0;
      body.innerHTML = weave(acc, marks); recordLines(body, acc);
      const len = body.textContent.length;
      const now = performance.now();
      if (len > shownLen) ranges.push({ from: shownLen, to: len, t: now });
      shownLen = len;
      while (ranges.length && now - ranges[0].t > INK_MS) ranges.shift();
      applyInk(body, ranges, now);
      scrollEnd();
    };
    const again = Object.assign(document.createElement("p"), { className: "ko-note" });
    again.append(Object.assign(document.createElement("span"), { className: "shimmer", textContent: "한국어로 다시 쓰는 중" }));
    const dropPending = () => { if (pending.isConnected) pending.remove(); };
    const handle = (ev) => {
      if (ev.type === "start") {
        // 서버가 새 대화 id 를 주면(없는 대화였거나 새 대화) 화면의 지금 대화를 그것으로 바꾼다
        if (ev.conv_id && S.convId !== ev.conv_id) { S.convId = ev.conv_id; localStorage.setItem("conv", ev.conv_id); }
        if (ev.user_msg_id != null) { req.userMsgId = ev.user_msg_id; userWrap.dataset.mid = ev.user_msg_id; }
        if (q && q.of) {      // 다시 보낸 말씀에 붙어 온 사진·영상을 새 말풍선에도
          const pics = (ev.images || []).map(safePhoto).filter(Boolean);
          if (ev.videos && ev.videos.length) userWrap.prepend(videoList(ev.videos));
          if (pics.length) userWrap.prepend(photoGrid(pics, []));
        }
        refreshUse();    // 전용 표시 줄도 답이 시작될 때 — 카드가 뜬 뒤에 띠가 자라지 않게
        bandPoll();      // 13판 ⑫⑬ 답이 시작되면 띠도 바로 「진행 중 · 이번 지시 시작 후 0초」
      } else if (ev.type === "reading") {        // 14판: 첫 글자 전 신호 — 무엇을 하는 중인지
        if (ev.text) { pt.textContent = ev.text; bandSay(ev.text); }
      } else if (ev.type === "thinking") {
        dropPending();
        thinkAcc += ev.t || "";
        if (th.hidden) { th.hidden = false; thLabel.textContent = "생각하는 중"; thLabel.className = "think-label shimmer"; }
        thBody.textContent = thinkAcc;
      } else if (ev.type === "delta") {
        dropPending();
        if (thLabel.classList.contains("shimmer")) { thLabel.className = "think-label"; thLabel.textContent = "생각한 내용"; }
        if (!acc) bandSay("답 쓰는 중");
        acc += ev.t || "";
        S.writeAt = performance.now();       // 지금 글을 쓰는 중(「지금 보내기」 안내가 사실대로 나오게)
        if (!raf) raf = requestAnimationFrame(paint);
      } else if (ev.type === "rewriting") {     // 10판: 앞 글은 그대로 두고 한 줄만
        dropPending();
        again.remove();
        if (ev.on) { body.after(again); scrollEnd(); }
      } else if (ev.type === "replace") {       // 10판: 다시 받은 글이 다 왔다 — 한 번에 갈아 끼운다(글자 번지는 등장 없이)
        dropPending();
        acc = ev.t || "";
        ranges.length = 0; shownLen = Infinity;
        if (!raf) raf = requestAnimationFrame(paint);
      } else if (ev.type === "tool_start") {
        dropPending();
        toolStart(bot, ev);
        scrollEnd();
      } else if (ev.type === "tool_result") {
        toolResult(bot, ev);
        scrollEnd();
      } else if (ev.type === "video" && ev.video && typeof ev.video === "object") {
        dropPending();
        body.before(videoList([ev.video]));     // 드라이브에서 받아 살펴본 영상(다시 불러올 때와 같은 칸)
        scrollEnd();
      } else if (ev.type === "notice") {
        if (ev.swap) for (const n of bot.querySelectorAll(".note")) if (n.textContent === ev.swap) n.remove();      // 다 된 부탁은 새 줄로 바꿔 놓는다
        note(bot, ev.text, false, ev.more);
        scrollEnd();
      } else if (ev.type === "video_offer") {
        videoOffer(bot, ev);
        scrollEnd();
      } else if (ev.type === "model_find" || ev.type === "model_offer" || ev.type === "say_again") {
        dropPending();
        (ev.type === "model_find" ? modelFind : ev.type === "model_offer" ? modelOffer : sayAgain)(bot, ev);
        scrollEnd();
      } else if (ev.type === "brain_table") {
        dropPending();
        brainTable(bot, ev);
        scrollEnd();
      } else if (ev.type === "model_acts") {
        dropPending();
        modelActs(bot, ev);
        scrollEnd();
      } else if (ev.type === "said_now") {
        dropPending();
        marks.push({ at: [...acc].length, text: ev.text });
        S.writeAt = 0;
        if (window.ROOM) window.ROOM.used(ev.qid);
        if (!raf) raf = requestAnimationFrame(paint);
      } else if (window.ROOM && window.ROOM.chip(bot, ev, true)) {
        scrollEnd();
      } else if (ev.type === "browser_busy") {
        dropPending();
      } else if (ev.type === "browser_step" && ev.step) {
        dropPending();
        browserStep(bot, ev.step);
        scrollEnd();
      } else if (ev.type === "hand_card" && ev.hand && ev.hand.id != null) {
        dropPending();
        hideToast();   // 앞 카드의 알림(「실행을 시작했습니다」 등)이 새 카드와 어긋나 보이지 않게
        S.hands[String(ev.hand.id)] = ev.hand;
        handCard(bot, ev.hand.id);
        scrollEnd();
      } else if (ev.type === "done" || ev.type === "stopped") {
        ended = ev.type;
        if (ev.slots && JSON.stringify(ev.slots) !== JSON.stringify(S.slots)) { S.slots = ev.slots; renderToolChips(); }      // 결정 46: 말로 고르셨거나, 그려 보고 됨 · 안 됨이 바뀌었다
        if (ev.pc0) pcZero(bot);
        if (ev.msg_id != null) bot.dataset.mid = ev.msg_id;   // 6판: 상태 띠가 새 말을 다시 붙일 때 겹치지 않게
      } else if (ev.type === "saved") {
        if (ev.msg_id != null) bot.dataset.mid = ev.msg_id;
      } else if (ev.type === "error") {
        ended = "error";
        if (q && q.back) q.back();           // 다시 보낸 것이 오류로 끝나면 단추를 다시 누르실 수 있게
        note(bot, ev.error && String(ev.error).indexOf("upstream_") === 0 ? "엔진에서 답을 받지 못했습니다. 메인 PC 엔진이 켜져 있는지 확인한 뒤 다시 보내 주세요." : "답을 받지 못했습니다. 다시 보내 주세요.", true);
      }
    };
    const req = { ctrl: new AbortController(), timer: null, userStopped: false, key: window.PHOTO.key() };
    S.req = req;
    const ctrl = req.ctrl;
    try {
      // 14판: 한 요청에 다 못 실으면 사진만 한 장씩 먼저 올리고 번호를 싣는다(photo.js)
      const r = await window.PHOTO.send(req, q && !q.again ? { queue_id: q.id } : Object.assign({ conv_id: S.convId, text, think: S.think }, S.drawMode ? { force_image: true } : {}, q && q.of ? { again: q.of } : {},
        vids.length ? { videos: vids.map((v) => v.id) } : {}), atts, (t) => { pt.textContent = t; });
      if (r.status === 401) { boot(); return; }
      if (!r.ok) {
        let d = {}; try { d = await r.json(); } catch (e) { /* 없음 */ }
        if (PHOTO_ERR[d.error]) {
          ended = "error";
          if (d.error === "no_vision" || d.error === "vision_unknown") { S.vision = d.error === "no_vision" ? false : null; }
          note(bot, PHOTO_ERR[d.error] + restore(), true);   // 사진을 못 보는 모델이면 사진은 되살리지 않음 → 「글은」만
          if (d.error === "no_vision" || d.error === "vision_unknown") updateAttach();
          return;
        }
        if (q && d.error === "queue_gone") { userWrap.remove(); bot.remove(); ended = "gone"; return; }      // 다른 화면이나 앱이 이미 보냈다
        throw new Error(d.error || "http_" + r.status);
      }
      const reader = r.body.getReader();
      const dec = new TextDecoder();
      let buf = "";
      // 한 줄에 사건 하나: SSE(data: {...}) 와 NDJSON({...}) 둘 다 읽는다
      const line = (ln) => {
        let s = ln.trim();
        if (s.startsWith("data:")) s = s.slice(5).trim();
        if (!s.startsWith("{")) return;
        let ev; try { ev = JSON.parse(s); } catch (e) { return; }
        handle(ev);
      };
      for (;;) {
        const { value, done } = await window.PHOTO.watch(req, reader.read());
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let k;
        while ((k = buf.indexOf("\n")) >= 0) { line(buf.slice(0, k)); buf = buf.slice(k + 1); }
      }
      if (buf.trim()) line(buf);
      if (!ended) throw new Error("cut");        // 끝났다는 말 없이 끊김
    } catch (e) {
      if (e.photo) { ended = "error"; userWrap.remove(); bot.remove(); $("empty").hidden = !!$("msgs").children.length; restore(); window.PHOTO.say(window.PHOTO.why(e, PHOTO_ERR)); }      // 아무것도 보내지 않았다 — 입력 칸 한 줄에 까닭
      else if (req.userStopped) ended = "stopped";
      else if (await window.PHOTO.follow(req, { bot, pt, body, set: (t) => { if (t && t !== acc) handle({ type: "replace", t }); }, start: (id, conv) => handle({ type: "start", user_msg_id: id, conv_id: conv }) })) ended = req.left ? "left" : req.userStopped ? "stopped" : "followed";
      else { ended = "error"; note(bot, "연결이 끊겼습니다. 다시 보내 주세요." + restore(), true); }
    } finally {
      if (ended === "left") return;      // 이어 보던 중 다른 대화를 여셨다 — 화면은 이미 그 대화의 것
      clearTimeout(req.timer);           // 이 요청의 멈춤 시계는 여기서 끝(다음 요청을 건드리지 않음)
      if (S.req === req) S.req = null;
      if (raf) cancelAnimationFrame(raf);
      dropPending();
      again.remove();
      paint();
      if (thLabel.classList.contains("shimmer")) { thLabel.className = "think-label"; thLabel.textContent = "생각한 내용"; }
      bot.querySelectorAll(".tchip.running").forEach((c) => { c.className = "tchip fail"; chipFace(c, ICON.alert, "도구가 응답하지 않았습니다"); });
      bot.classList.remove("streaming");
      if (ended === "stopped" && req.userStopped) note(bot, acc.trim() ? "멈췄습니다(여기까지 저장)." : "멈췄습니다.");
      if (!acc && ended === "done" && !bot.querySelector(".gallery:not([hidden]), .mfind, .say-again, .note, .bres, .hand")) sayAgain(bot, Object.assign({ text: "답이 오지 않았습니다.", btn: "다시 보내기", say: text.trim() ? text : "보낸 것을 다시 봐 줘" }, atts.length || vids.length ? { of: req.userMsgId } : {}));      // 카드가 답인 때는 적지 않는다. 결정 45: 보통은 서버가 이 줄을 보낸다
      setStreaming(false);
      $("btnSend").disabled = false;
      // 답이 짧게 끝나도 마지막 줄이 떠 있는 입력 칸 밑에 숨지 않게 한 번 더 바닥으로
      requestAnimationFrame(() => { scrollEnd(); headOfTable(); });
      if (ended === "followed") await window.PHOTO.settle(req, bot, restore);
      refreshConvs().then(() => fixTitle(wasNew, text)).catch(() => {});
      refreshUse();
      bandPoll().then(() => { if (window.ROOM && ended !== "error") window.ROOM.next(); });
    }
  }
  // 예전 판에서 「새 대화」로 굳은 대화면 첫 말로 이름을 붙인다
  function fixTitle(wasNew, text) {
    const c = S.convs.find((x) => x.id === S.convId);
    if (!c || c.title !== "새 대화") return;
    const t = text.replace(/\s+/g, " ").trim().slice(0, 24);
    if (!t) return;
    api("PATCH", `/api/conversations/${c.id}`, { title: t }).then(refreshConvs).catch(() => {});
  }

  async function stop() {
    const req = S.req;
    if (!S.streaming || !req || req.userStopped) return;
    req.userStopped = true;
    $("btnSend").disabled = true;
    // 서버가 4초 안에 멈춤을 알려 오지 않으면 이 요청만 끊는다(다른 요청에는 영향 없음)
    req.timer = setTimeout(() => { if (S.req === req) req.ctrl.abort(); }, 4000);
    try {
      // 서버가 준 user_msg_id 를 같이 보내 그 답만 멈춘다(늦게 도착한 멈춤이 다음 답을 끊지 않게)
      const r = await api("POST", "/api/chat/stop", Object.assign({ conv_id: S.convId, req: req.key }, req.userMsgId != null ? { user_msg_id: req.userMsgId } : {}));
      if (r.stopped === false) { clearTimeout(req.timer); req.userStopped = false; $("btnSend").disabled = false; }      // 멈춘 것이 없다(이미 끝났거나 다른 답) — 「멈췄습니다」 라고 하지 않는다
      if (req.loading) req.ctrl.abort();         // 아직 올리는 중이면 보내지 않고 끝
    } catch (e) {
      req.ctrl.abort();
      window.PHOTO.stopLater(req);               // 화면이 끊겨도 답은 계속 만들어지므로, 멈춤은 닿을 때까지 다시 보낸다
    }
  }

  $("sendForm").addEventListener("submit", (e) => { e.preventDefault(); send(); });
  $("btnSend").addEventListener("click", (e) => {
    if (!S.streaming) return;
    e.preventDefault();
    if (performance.now() - S.sendAt < 600) return; // 보낸 직후 겹쳐 들어온 누름(그림 닫기 탭 등)은 멈춤으로 치지 않음
    stop();
  });
  function autoGrow() {
    const t = $("input");
    t.style.height = "auto";
    t.style.height = Math.min(t.scrollHeight + 2, window.innerHeight * 0.4, KEYS.big() && window.visualViewport ? Math.max(76, visualViewport.height * (visualViewport.height < 560 ? 0.28 : 0.4)) : Infinity) + "px";      // 태블릿: 화면 키보드 위에 남은 높이의 40%(낮으면 28%)까지 — 앞 대화가 보이게
  }
  $("input").addEventListener("input", () => { autoGrow(); updateSend(); });
  function growArea(t) { t.style.height = "auto"; t.style.height = (t.scrollHeight + 2) + "px"; }
  function growAll() { ["persona", "memory"].forEach((id) => growArea($(id))); }
  ["persona", "memory"].forEach((id) => $(id).addEventListener("input", () => growArea($(id))));

  // ---------------- 3판 사진 넣기 ----------------
  // 받는 것: jpg·png·webp(파일 머리 바이트로 확인 — 서버도 다시 확인) · 한 장 10MB · 한 번에 4장.
  // 긴 변 1600px 로 줄여(위치 정보 같은 사진 속 부가 정보도 이때 빠짐) data: 접두어 없는 base64 로 보낸다.
  const ATT_MAX = 4, ATT_MB = 10, ATT_EDGE = 1600;
  const PHOTO_ERR = {
    no_vision: "지금 모델은 사진을 못 봅니다. 사진 없이 다시 보내 주세요.",
    vision_unknown: "엔진에 닿지 않아 사진을 보내지 못했습니다. 메인 PC 엔진을 확인해 주세요.",
    too_many_images: `사진은 한 번에 ${ATT_MAX}장까지 보낼 수 있습니다.`,
    image_too_large: `사진 한 장은 ${ATT_MB}MB 까지 보낼 수 있습니다.`,
    image_type: "jpg·png·webp 사진만 보낼 수 있습니다.",
    image_dims: "사진이 너무 큽니다(긴 변 1600 이하).",
    heic: "HEIC 사진은 jpg 로 바꿔 올려 주세요.",
    bad_image: "사진을 읽지 못했습니다. 다시 넣어 주세요.",
    too_large: "사진이 너무 커서 보내지 못했습니다.",
  };
  async function loadModel() {
    try { const r = await api("GET", "/api/model"); S.vision = r.vision === true ? true : r.vision === false ? false : null; if (r.photo) window.PHOTO.set(r.photo); }
    catch (e) { if (e.status === 401) return; S.vision = null; }
    updateAttach();
  }
  function updateAttach() {
    const on = S.vision === true;
    $("btnAttach").disabled = !on;
    $("btnAttach").setAttribute("aria-label", on ? "사진 넣기" : "사진 넣기 (지금은 쓸 수 없음)");
    const n = $("attachNote");
    n.textContent = S.vision === false ? "지금 모델은 사진을 못 봅니다" : S.vision === null ? "엔진에 닿지 않아 지금은 사진을 넣을 수 없습니다" : "";
    n.hidden = on;
    if (!on && S.atts.length) clearAtts();
  }
  function renderTray() {
    const t = $("attachTray");
    t.textContent = "";
    for (const a of S.atts) {
      const d = document.createElement("div");
      d.className = "att" + (a.b64 ? "" : " busy");
      const im = document.createElement("img");
      im.alt = "넣은 사진"; if (a.dataUrl) im.src = a.dataUrl;
      const x = document.createElement("button");
      x.type = "button"; x.className = "att-del"; x.setAttribute("aria-label", "이 사진 빼기");
      const inn = document.createElement("span"); inn.className = "in";
      inn.append(svg("M6 6l12 12M18 6L6 18"));
      x.append(inn);
      x.addEventListener("click", () => {
        S.atts = S.atts.filter((y) => y !== a);
        renderTray(); updateSend();
        (S.atts.length ? t.querySelector(".att-del") : $("input")).focus({ preventScroll: true });
      });
      d.append(im, x);
      t.append(d);
    }
    for (const v of S.vids) t.append(vidTile(v));
    t.hidden = !S.atts.length && !S.vids.length;
    fitComposer();
  }
  let flashTimer = 0;
  function flashNote() {
    const n = $("attachNote");
    if (n.hidden) return;
    n.classList.add("flash");
    clearTimeout(flashTimer);
    flashTimer = setTimeout(() => n.classList.remove("flash"), 1400);
  }
  function clearAtts() { S.atts = []; renderTray(); updateSend(); }
  async function sniff(f) {
    const b = new Uint8Array(await f.slice(0, 16).arrayBuffer());
    const at = (i, str) => [...str].every((c, k) => b[i + k] === c.charCodeAt(0));
    if (b[0] === 0xff && b[1] === 0xd8 && b[2] === 0xff) return "jpg";
    if (b[0] === 0x89 && at(1, "PNG")) return "png";
    if (at(0, "RIFF") && at(8, "WEBP")) return "webp";
    if (at(4, "ftyp") && ["heic", "heix", "hevc", "hevx", "heim", "heis", "mif1", "msf1"].some((x) => at(8, x))) return "heic";
    return null;
  }
  function readUrl(f) {
    return new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(r.result); r.onerror = rej; r.readAsDataURL(f); });
  }
  async function decode(f) {
    if ("createImageBitmap" in window) { try { return await createImageBitmap(f); } catch (e) { /* 아래로 */ } }
    const url = await readUrl(f);
    return await new Promise((res, rej) => { const im = new Image(); im.onload = () => res(im); im.onerror = rej; im.src = url; });
  }
  async function shrink(f, kind) {
    return window.PHOTO.pack(await decode(f), kind, ATT_EDGE);      // 14판: 장당 600KB 이하 + 모델용 작은 판
  }
  async function addFiles(list) {
    const files = [...(list || [])];
    if (!files.length) return;
    if (S.vision !== true) { flashNote(); return; }   // 안내는 입력 칸 안 한 줄 한 곳에만(아래 알림과 겹쳐 두 번 뜨지 않게)
    if (S.streaming) { toast("답을 받는 중입니다 · 끝난 뒤 넣어 주세요"); return; }
    // 15판: 고르신 순간부터 준비 중으로 센다 — 종류를 알아보는 사이 Enter 를 치셔도 글만 먼저 나가지 않게. 어떻게 끝나든 반드시 푼다
    S.picking = (S.picking || 0) + 1;
    try { await takeFiles(files); } finally { S.picking--; }
  }
  const inTime = (p, ms) => Promise.race([p, new Promise((_, no) => setTimeout(() => no(new Error("slow")), ms))]);
  async function takeFiles(files) {
    let over = 0;
    window.PHOTO.say("");
    for (const f of files) {
      if (S.atts.length >= ATT_MAX) { over++; continue; }
      let kind;
      try { kind = await inTime(sniff(f), 15000); } catch (e) { toast("사진을 읽지 못했습니다"); continue; }
      if (kind === "heic") { toast("HEIC 사진은 jpg 로 바꿔 올려 주세요"); continue; }
      if (!kind) { toast("jpg·png·webp 사진만 넣을 수 있습니다"); continue; }
      if (f.size > ATT_MB * 1024 * 1024) { toast(`사진 한 장은 ${ATT_MB}MB 까지 넣을 수 있습니다`); continue; }
      const a = { dataUrl: "", b64: "" };
      S.atts.push(a);
      renderTray();
      try {
        const r = await inTime(shrink(f, kind), 60000);
        a.dataUrl = r.url; a.w = r.w; a.h = r.h; a.small = r.small;
        a.b64 = a.dataUrl.slice(a.dataUrl.indexOf(",") + 1);
      } catch (e) {
        S.atts = S.atts.filter((y) => y !== a);
        toast("사진을 읽지 못했습니다");
      }
      renderTray();
      updateSend();
    }
    if (over) toast(`사진은 한 번에 ${ATT_MAX}장까지 넣을 수 있습니다`);
  }
  $("btnAttach").addEventListener("click", () => { if (S.vision === true) $("fileInput").click(); });

  // ---------------- 5판 초기판 영상 넣기(mp4·mov·webm, 한 개 4GB) ----------------
  // 조각으로 나눠 올린다(휴대폰 터널에서도) — 끊기면 서버에 받은 데까지 묻고 그 자리부터 이어서.
  // 모델은 사진을 못 봐도 영상은 넣을 수 있다(모델에게는 경로·길이·해상도 글 한 줄 + 볼 수 있으면 장면 3장).
  const VID_MAX = 2, VID_GB = 4;
  const fmtSize = (n) => { n = Number(n) || 0; const u = [["GB", 1024 ** 3], ["MB", 1024 ** 2], ["KB", 1024]];
    for (const [k, d] of u) if (n >= d) { const v = n / d; return (v < 100 ? v.toFixed(1) : v.toFixed(0)) + k; } return n + "B"; };
  const fmtDur = (d) => { d = Number(d) || 0; if (d <= 0) return "길이 모름"; const t = Math.round(d); return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, "0")}`; };
  const isVideo = (f) => /\.(mp4|m4v|mov|webm)$/i.test(f.name || "") || /^video\/(mp4|quicktime|webm|x-m4v)$/.test(f.type || "");
  function vidPublic(v) {
    return { thumb: v.thumb || null, thumb_size: v.thumbSize || [0, 0], duration: v.dur, size: v.size, name: v.name, kind: "attach" };
  }
  function safeThumb(x) {
    return typeof x === "string" && /^\/api\/(attachments\/\d{1,18}\/[0-9a-f]{32}\.jpg|uploads\/[0-9a-f]{32}\/thumb)$/.test(x) ? x : null;
  }
  function vidTile(v) {
    const d = document.createElement("div");
    d.className = "att vid" + (v.done ? "" : " busy") + (v.err ? " err" : "");
    d.dataset.vid = v.key;
    const th = safeThumb(v.thumb);
    if (th) { const im = document.createElement("img"); im.alt = "넣은 영상 첫 장면"; im.src = th; d.append(im); }
    else { const ph = document.createElement("span"); ph.className = "vid-ph"; ph.append(svg(ICON.film)); d.append(ph); }
    const meta = document.createElement("span"); meta.className = "vid-meta";
    const bar = document.createElement("span"); bar.className = "vid-bar"; const fill = document.createElement("i"); bar.append(fill);
    d.append(meta, bar);
    vidPaint(d, v);
    const x = document.createElement("button");
    x.type = "button"; x.className = "att-del"; x.setAttribute("aria-label", "이 영상 빼기");
    const inn = document.createElement("span"); inn.className = "in";
    inn.append(svg("M6 6l12 12M18 6L6 18"));
    x.append(inn);
    x.addEventListener("click", () => {
      v.cancel = true;
      S.vids = S.vids.filter((y) => y !== v);
      if (v.id) api("DELETE", `/api/uploads/${v.id}`).catch(() => {});
      renderTray(); updateSend();
      ((S.atts.length || S.vids.length) ? $("attachTray").querySelector(".att-del") : $("input")).focus({ preventScroll: true });
    });
    d.append(x);
    return d;
  }
  function vidPaint(d, v) {
    const meta = d.querySelector(".vid-meta"), fill = d.querySelector(".vid-bar i");
    const pct = v.size ? Math.floor((v.received / v.size) * 100) : 0;
    meta.textContent = v.err ? "올리지 못함" : v.done ? `${fmtDur(v.dur)} · ${fmtSize(v.size)}` : `${pct}% · ${fmtSize(v.size)}`;
    fill.style.width = (v.done ? 100 : pct) + "%";
    d.querySelector(".vid-bar").hidden = !!v.done || !!v.err;
    d.setAttribute("aria-label", v.err ? `영상 ${v.name} 올리지 못함` : v.done ? `영상 ${v.name} · ${fmtDur(v.dur)} · ${fmtSize(v.size)}` : `영상 ${v.name} 올리는 중 ${pct}%`);
  }
  function vidRepaint(v) {
    const d = $("attachTray").querySelector(`[data-vid="${v.key}"]`);
    if (!d) return;
    if (v.done || v.err) { d.replaceWith(vidTile(v)); updateSend(); } else vidPaint(d, v);
  }
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  async function vidUpload(v) {
    let r0;
    try { r0 = await api("POST", "/api/uploads", { name: v.name, size: v.size, type: v.type }); }
    catch (e) {
      v.err = true; vidRepaint(v);
      const c = e.data && e.data.error;
      toast(c === "video_too_large" ? `영상 한 개는 ${VID_GB}GB 까지 넣을 수 있습니다` : c === "video_type" ? "mp4·mov·webm 영상만 넣을 수 있습니다" : "영상을 올리지 못했습니다");
      return;
    }
    v.id = r0.id; v.received = r0.received || 0;
    const chunk = Math.max(256 * 1024, Number(r0.chunk) || 8 * 1024 * 1024);
    let fails = 0;
    while (!v.cancel && v.received < v.size) {
      const end = Math.min(v.size, v.received + chunk);
      try {
        const res = await fetch(`/api/uploads/${v.id}`, {
          method: "PUT", credentials: "same-origin",
          headers: { "X-Chaseonu": "1", "X-Upload-Offset": String(v.received), "Content-Type": "application/octet-stream" },
          body: v.file.slice(v.received, end),
        });
        let j = {}; try { j = await res.json(); } catch (e) { /* 없음 */ }
        if (res.status === 401) { v.err = true; vidRepaint(v); boot(); return; }
        if (res.ok) {
          fails = 0;
          v.received = Number(j.received) || end;
          if (j.done) { v.done = true; v.dur = j.duration; v.thumb = j.thumb; v.thumbSize = j.thumb_size; v.err = !!j.error;
            if (j.error) toast("영상으로 읽을 수 없는 파일입니다"); }
        } else if (res.status === 409 && j.received != null) {
          v.received = Number(j.received);            // 받은 데까지 맞추고 이어서
        } else throw new Error("http_" + res.status);
      } catch (e) {
        if (v.cancel) return;
        fails++;
        if (fails > 40) { v.err = true; vidRepaint(v); toast("영상을 올리다 끊겼습니다 · 빼고 다시 넣어 주세요"); return; }
        await sleep(Math.min(8000, 500 * fails));
        try { const st = await api("GET", `/api/uploads/${v.id}`); v.received = Number(st.received) || 0;
          if (st.done) { v.done = true; v.dur = st.duration; v.thumb = st.thumb; v.thumbSize = st.thumb_size; v.err = !!st.error; } }
        catch (x) { /* 다음 시도에서 다시 */ }
      }
      vidRepaint(v);
    }
    if (!v.cancel && v.received >= v.size && !v.done) {   // 마지막 조각 응답을 놓쳤으면 상태로 마무리
      try { const st = await api("GET", `/api/uploads/${v.id}`); if (st.done) { v.done = true; v.dur = st.duration; v.thumb = st.thumb; v.thumbSize = st.thumb_size; v.err = !!st.error; } }
      catch (x) { v.err = true; }
    }
    vidRepaint(v);
  }
  let vidSeq = 0;
  function addVideos(list) {
    const files = [...(list || [])].filter(isVideo);
    if (!files.length) return;
    if (S.streaming) { toast("답을 받는 중입니다 · 끝난 뒤 넣어 주세요"); return; }
    for (const f of files) {
      if (S.vids.length >= VID_MAX) { toast(`영상은 한 번에 ${VID_MAX}개까지 넣을 수 있습니다`); break; }
      if (f.size > VID_GB * 1024 ** 3) { toast(`영상 한 개는 ${VID_GB}GB 까지 넣을 수 있습니다`); continue; }
      const v = { key: "v" + (++vidSeq), file: f, name: f.name || "영상", size: f.size, type: f.type || "", received: 0, done: false, err: false };
      S.vids.push(v);
      renderTray(); updateSend();
      vidUpload(v);
    }
  }
  function fmtTook(s) {
    s = Math.round(Number(s) || 0);
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
    return (h ? `${h}시간 ` : "") + (h || m ? `${m}분 ` : "") + `${s % 60}초 걸림`;
  }
  function videoList(vs, pair) {
    const g = document.createElement("div");
    g.className = "msg-videos";
    if (pair && vs.length > 1) g.classList.add("pair", Number(vs[0].width) > Number(vs[0].height) ? "wide" : "tall");      // 나란히: 세로·정사각은 좌우 반반, 가로는 좁은 화면에서 위아래로
    const last = vs[vs.length - 1], same = pair && last.width > 0 && last.height > 0 ? last.width / last.height : 0;      // 두 판의 크기 표가 조금 달라도 칸은 같은 크기로
    for (const v of vs) {
      const f = document.createElement("figure"); f.className = "msg-video";
      if (pair && v.label) f.append(Object.assign(document.createElement("p"), { className: "mv-tag" }));
      if (pair && v.label) f.firstChild.append(Object.assign(document.createElement("b"), { textContent: v.label }), Object.assign(document.createElement("span"), { className: "nb", textContent: v.took != null ? fmtTook(v.took) : "" }));
      const box = document.createElement("span"); box.className = "mv-frame";
      if (typeof v.src === "string" && /^\/api\/videos\/cv_[A-Za-z0-9_.]{10,60}$/.test(v.src)) {      // 12판: 이 PC 에서 만든 영상 — 바로 재생(앞뒤로 넘기기)
        const el = document.createElement("video"), w = Number(v.width) || 0, hh = Number(v.height) || 0;
        el.controls = true; el.playsInline = true; el.loop = true; el.preload = "metadata"; el.setAttribute("aria-label", "만든 영상");
        const fit = (a, b) => { if (same) f.style.setProperty("--vr", String(same)); else if (a > 0 && b > 0) f.style.setProperty("--vr", String(a / b)); };
        fit(w, hh);
        el.addEventListener("loadedmetadata", () => { fit(el.videoWidth, el.videoHeight); if (S.stick) scrollEnd(); });
        el.src = v.src + "#t=0.001";      // 아이폰도 첫 장면이 보이게
        f.classList.add("made"); box.append(el);
        const cap = document.createElement("figcaption");
        cap.append(Object.assign(document.createElement("span"), { className: "nb", textContent: [v.duration ? fmtDur(v.duration) : "", w ? `${w}×${hh}` : "", v.size ? fmtSize(v.size) : ""].filter(Boolean).join(" · ") }));
        if (v.made_with) cap.append(Object.assign(document.createElement("span"), { className: "mv-with", textContent: "뽑은 모델: " + v.made_with }));      // 결정 46
        f.append(box, cap); g.append(f);
        continue;
      }
      const th = safeThumb(v.thumb);
      if (th) {
        const im = document.createElement("img"); im.alt = (v.kind === "analysis" ? "드라이브 영상" : "보낸 영상") + " 첫 장면"; im.decoding = "async";
        const wh = v.thumb_size; if (Array.isArray(wh) && wh[0] > 0 && wh[1] > 0) { im.width = wh[0]; im.height = wh[1]; }
        im.addEventListener("load", () => { if (S.stick) scrollEnd(); });
        im.src = th; box.append(im);
      } else { const ph = document.createElement("span"); ph.className = "vid-ph"; ph.append(svg(ICON.film)); box.append(ph); }
      const play = document.createElement("span"); play.className = "mv-play"; play.append(svg("M9 7.5v9l7.5-4.5z")); box.append(play);
      const cap = document.createElement("figcaption");
      const a = document.createElement("span"); a.className = "nb"; a.textContent = `${fmtDur(v.duration)} · ${fmtSize(v.size)}`;
      cap.append(a);
      if (v.kind === "analysis") { const k = document.createElement("span"); k.className = "nb"; k.textContent = ` · 장면 ${v.frames || 0}장`; cap.append(k); }
      if (v.name) { const n = document.createElement("span"); n.className = "mv-name"; n.textContent = v.name; cap.append(n); }
      f.append(box, cap);
      g.append(f);
    }
    return g;
  }
  $("btnVideo").addEventListener("click", () => { if (!S.streaming) $("videoInput").click(); });
  $("videoInput").addEventListener("change", (e) => { const fl = [...e.target.files]; e.target.value = ""; addVideos(fl); });
  $("fileInput").addEventListener("change", (e) => { const fl = [...e.target.files]; e.target.value = ""; addFiles(fl); });
  // 붙여넣기(입력 칸): 그림 파일이 있으면 사진으로, 글은 그대로
  $("input").addEventListener("paste", (e) => {
    const fl = [...((e.clipboardData && e.clipboardData.files) || [])].filter((f) => /^image\//.test(f.type));
    if (!fl.length) return;
    e.preventDefault();
    addFiles(fl);
  });
  // 끌어다 놓기: 창 전체에서 파일 놓기를 막아
  // 대화 화면(.main) 안에 놓을 때만 사진으로 넣고, 왼쪽 메뉴·설정·잠금 화면 등 밖에 놓으면 무시한다.
  let dragDepth = 0;
  const hasFiles = (e) => e.dataTransfer && [...(e.dataTransfer.types || [])].includes("Files");
  const inChat = (e) => !$("app").hidden && $("settings").hidden && e.target instanceof Element && !!e.target.closest(".main");
  const dropOff = () => { dragDepth = 0; $("sendForm").classList.remove("drop"); };
  window.addEventListener("dragenter", (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    dragDepth++;
    $("sendForm").classList.toggle("drop", S.vision === true && inChat(e));
  });
  window.addEventListener("dragover", (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    const ok = S.vision === true && inChat(e);
    e.dataTransfer.dropEffect = ok ? "copy" : "none";
    $("sendForm").classList.toggle("drop", ok);
  });
  window.addEventListener("dragleave", (e) => { if (!hasFiles(e)) return; dragDepth = Math.max(0, dragDepth - 1); if (!dragDepth) dropOff(); });
  window.addEventListener("drop", (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    const ok = inChat(e);
    dropOff();
    if (ok) {
      const all = [...e.dataTransfer.files];
      const vs = all.filter(isVideo);
      if (vs.length) addVideos(vs);
      const ps = all.filter((f) => !isVideo(f));
      if (ps.length || !vs.length) addFiles(ps);
    }
  });
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible" && !$("app").hidden) loadModel(); });
  // 바탕 로고 숨쉬기: 탭이 안 보이면 멈춤(app.css .is-away)
  const markAway = () => document.documentElement.classList.toggle("is-away", document.hidden);
  document.addEventListener("visibilitychange", markAway);
  markAway();
  // 화면(시작·잠금·대화·설정)마다 로고 층이 따로 있으므로, 화면이 바뀔 때 숨쉬기를 같은 시계로 맞춘다(처음부터 다시 시작하지 않게)
  const syncBreath = () => requestAnimationFrame(() => {
    const t = document.timeline && document.timeline.currentTime;
    if (t == null) return;
    document.querySelectorAll(".bg-logo img").forEach((im) => im.getAnimations().forEach((a) => { a.currentTime = t; }));
  });
  ["splash", "app", "gate", "settings"].forEach((id) => {
    const el = $(id);
    if (el) new MutationObserver(syncBreath).observe(el, { attributes: true, attributeFilter: ["hidden"] });
  });
  // 로고 비켜 서기: 휴대폰·태블릿(1023 이하)에서 반투명 상자(대화의 손 카드·거절 상자, 설정의 칸)가
  // 로고 자리에 보이는 채로 걸치면 그 화면의 로고를 숨긴다(app.css .backdrop.dodge). PC 는 로고가 대화 칸 한가운데 크게
  // 있어 늘 걸치므로 그대로 둔다(검수에서 차이가 눈에 띄지 않음). 상자 바깥 빈자리로 스크롤되면 로고가 다시 보인다.
  const DODGE = [["app", "chat", "#chat .hand, #chat .hand-refuse"], ["settings", "panelBody", ".panel-body .card"]];
  const narrowMq = matchMedia("(max-width: 1023px)");
  const vis = (a, b) => { const l = Math.max(a.left, b.left), r = Math.min(a.right, b.right), t = Math.max(a.top, b.top), bt = Math.min(a.bottom, b.bottom); return r > l && bt > t ? { left: l, right: r, top: t, bottom: bt } : null; };
  function dodgeLogo() {
    for (const [scr, box, sel] of DODGE) {
      const screen = $(scr), scroller = $(box);
      const bd = screen && screen.querySelector(":scope > .backdrop");
      if (!bd) continue;
      let hit = false;
      if (narrowMq.matches && !screen.hidden && scroller) {
        const img = bd.querySelector(".bg-logo img");
        // 로고 그림 자리(흐림 번짐 몫 조금 더) ∩ 스크롤 칸의 보이는 자리
        const ir = img.getBoundingClientRect(), pad = 6;
        const lr = vis({ left: ir.left - pad, right: ir.right + pad, top: ir.top - pad, bottom: ir.bottom + pad }, scroller.getBoundingClientRect());
        if (lr) for (const el of scroller.querySelectorAll(sel)) { if (el.offsetParent !== null && vis(el.getBoundingClientRect(), lr)) { hit = true; break; } }
      }
      bd.classList.toggle("dodge", hit);
    }
  }
  let dodgeQ = 0;
  const dodgeSoon = () => { if (!dodgeQ) dodgeQ = requestAnimationFrame(() => { dodgeQ = 0; dodgeLogo(); }); };
  for (const [scr, box] of DODGE) {
    const scroller = $(box), screen = $(scr);
    if (scroller) {
      scroller.addEventListener("scroll", dodgeSoon, { passive: true });
      new MutationObserver(dodgeSoon).observe(scroller, { childList: true, subtree: true, attributes: true, attributeFilter: ["hidden", "open", "class"] });
    }
    if (screen) new MutationObserver(dodgeSoon).observe(screen, { attributes: true, attributeFilter: ["hidden"] });
  }
  window.addEventListener("resize", dodgeSoon);
  if (window.visualViewport) visualViewport.addEventListener("resize", dodgeSoon);
  narrowMq.addEventListener("change", dodgeSoon);
  if (window.ResizeObserver) { const ro = new ResizeObserver(dodgeSoon); for (const [, box] of DODGE) if ($(box)) ro.observe($(box)); }
  dodgeSoon();

  // 떠 있는 입력 칸의 실제 높이(안전 영역 포함)를 대화 아래 여백으로
  function fitComposer() {
    const h = $("composer").offsetHeight;
    if (h) document.documentElement.style.setProperty("--comp-h", h + "px");
  }
  if ("ResizeObserver" in window) new ResizeObserver(() => { fitComposer(); scrollEnd(); }).observe($("composer"));
  if ("ResizeObserver" in window) { const ro = new ResizeObserver(() => { if (S.stick) keepWarn(); }); for (const id of ["sband", "useBar"]) if ($(id)) ro.observe($(id)); }      // 띠 높이가 바뀌면 카드도 다시 맞춘다

  // ---------------- 메뉴 ----------------
  const wide = matchMedia("(min-width: 1024px)");
  function openMenu() {
    hideToast();
    refreshConvs().catch(() => {});
    $("drawer").classList.add("open");
    $("scrim").hidden = false;
    setTimeout(() => $("menuNew").focus({ preventScroll: true }), 50);
  }
  function closeMenu() {
    const was = $("drawer").classList.contains("open");
    $("drawer").classList.remove("open");
    $("scrim").hidden = true;
    if (was) KEYS.cursor(true);
  }
  $("btnMenu").addEventListener("click", openMenu);
  $("btnCloseMenu").addEventListener("click", closeMenu);
  $("scrim").addEventListener("click", closeMenu);
  $("btnRefresh").addEventListener("click", async () => {
    if (S.streaming || S.req || S.picking || composing || B.joining || B.refreshing || (B.st && B.st.follow)
        || window.ROOM?.busy?.() || S.atts.length || S.vids.length
        || [...document.querySelectorAll("#msgs textarea, #msgs input[type=text]")].some(x => x.value)) {
      if (!await confirmSheet("새로고침할까요?", "진행 중인 연결이 끊기거나 첨부와 편집 내용이 사라질 수 있습니다.", "새로고침", true)) return;
    }
    try { saveDraft(); } catch (e) {
      if ($("input").value) return toast("작성 중인 글을 저장할 수 없어 새로고침을 멈췄습니다.");
    }
    location.reload();
  });

  $("menuResults").addEventListener("click", async () => {
    closeMenu();
    if (S.admin) {
      try {
        const data = await api("POST", "/api/results/open", {});
        if (data.errors) toast("일부 파일을 연결하지 못했습니다. 원본은 그대로 있습니다.");
        return;
      } catch (e) {
        if (e.status === 401) return;
        toast("탐색기를 열 수 없어 앱에서 보여 드립니다.");
      }
    }
    const dlg = $("resultsDialog"), list = $("resultsList"), note = $("resultsNote");
    list.replaceChildren();
    note.textContent = "목록을 불러오고 있습니다.";
    dlg.showModal();
    async function show() {
      try {
        const data = await api("GET", "/api/results");
        if (!dlg.open) return;
        const groups = new Map();
        for (const item of data.items) {
          if (!groups.has(item.day)) {
            const section = document.createElement("details"), heading = document.createElement("summary");
            heading.textContent = item.day;
            section.open = !groups.size;
            section.append(heading);
            groups.set(item.day, section);
          }
          const link = document.createElement("a");
          link.href = "/api/" + item.kind + "/" + encodeURIComponent(item.name);
          link.target = "_blank";
          link.rel = "noopener";
          link.textContent = (item.kind === "images" ? "그림 · " : "영상 · ") + item.name;
          groups.get(item.day).append(link);
        }
        list.replaceChildren(...groups.values());
        note.textContent = (data.busy ? "정리 중입니다." : "앱에서 볼 수 있는 그림과 영상 " + data.items.length + "개")
          + " · 전체 폴더는 PC 관리 화면에서 열 수 있습니다." + (data.errors ? " 일부 파일 연결에 실패했습니다." : "");
        if (data.busy) setTimeout(() => { if (dlg.open) show(); }, 2000);
      } catch (e) {
        if (e.status === 401) dlg.close();
        note.textContent = "목록을 불러오지 못했습니다.";
      }
    }
    await show();
  });
  $("btnNew").addEventListener("click", () => newChat());
  $("menuNew").addEventListener("click", () => newChat());
  wide.addEventListener("change", () => closeMenu());

  // ---------------- 설정 ----------------
  function setTab(second) {
    $("tabsIn").classList.toggle("second", second);
    $("tabOften").setAttribute("aria-selected", second ? "false" : "true");
    $("tabRare").setAttribute("aria-selected", second ? "true" : "false");
    $("pageOften").hidden = second;
    $("pageRare").hidden = !second;
    $("panelBody").scrollTop = 0;
  }
  $("tabOften").addEventListener("click", () => { setTab(false); growAll(); });
  $("tabRare").addEventListener("click", () => setTab(true));

  function engineText(s) {
    if (s.engine_ok === true) return "엔진 연결됨 · 정상";
    if (s.engine_ok === false) return "엔진에 닿지 않습니다 · 메인 PC 엔진을 확인해 주세요";
    return "엔진: 메인 PC 안 대화 모델";
  }
  async function openSettings() {
    hideToast();
    closeMenu();
    const p = $("settings");
    p.classList.remove("closing");
    p.hidden = false;
    setTab(false);
    const s = await api("GET", "/api/settings");
    $("persona").value = s.persona;
    $("persona").dataset.def = s.persona_default;
    $("memory").value = s.memory;
    $("modelInfo").textContent = engineText(s);
    const raw = [];
    if (s.model) raw.push(`모델 ${s.model}`);
    if (Number(s.num_ctx) > 0) raw.push(`기억 길이 ${Number(s.num_ctx).toLocaleString("ko-KR")}`);
    $("engineRaw").textContent = raw.join(" · ");
    $("engineMore").hidden = !raw.length;
    growAll();
    if (S.convId) {
      try {
        const c = await api("GET", `/api/conversations/${S.convId}`);
        $("convSummary").textContent = c.summary || "아직 요약이 없습니다. 대화가 길어지면 앞부분을 요약합니다.";
      } catch (e) { $("convSummary").textContent = "열린 대화가 없습니다."; }
    } else $("convSummary").textContent = "열린 대화가 없습니다.";
    await api("GET", "/api/confirm_cards").then((r) => renderConfirm(r.on)).catch(() => {});
    await loadTools();
    renderToolList();
    $("connGroup").hidden = !S.admin;
    if (S.admin) await refreshConnectors().catch(() => { $("connGroup").hidden = true; });
    if (window.ROOM) await window.ROOM.settings();
    await refreshDevices();
    await refreshLoginLog();
  }
  function closeSettings() {
    hideToast();
    const p = $("settings");
    p.classList.add("closing");
    setTimeout(() => { p.hidden = true; p.classList.remove("closing"); KEYS.cursor(); }, reduceMotion ? 0 : 200);
  }

  // 설정 「도구」 칸
  function renderToolList() {
    const ul = $("toolList");
    ul.textContent = "";
    const toolRow = (t) => {
        const li = document.createElement("li");
        const ic = document.createElement("span"); ic.className = "tool-ico"; ic.append(svg(toolIcon(t.name)));
        const meta = document.createElement("span"); meta.className = "tool-meta";
        const nm = document.createElement("span"); nm.className = "tool-name"; brandText(nm, t.label || TOOL_LABEL[t.name] || t.name);
        if (!isBuiltinTool(t)) nm.dataset.user = ""; // 추가 서버 이름·도구 이름은 서버가 준 그대로
        const srv = S.servers.find((x) => x.id === t.server_id || x.id === `${t.server_id}:${t.name}`);
        const sub = document.createElement("span"); sub.className = "tool-sub";
        const extra = !isBuiltinTool(t);
        sub.textContent = (t.enabled ? "켜짐" : (extra ? "꺼짐 · 추가한 도구는 처음엔 꺼져 있습니다" : "꺼짐")) + (!extra && srv ? ` · ${srv.name}` : "");
        if (t.name === "browser_hands") sub.textContent = !t.enabled ? "꺼짐" : S.confirmOn ? (t.act ? "켜짐 · 사이트마다 카드에서 허용" : "켜짐 · 보기만 · 카드에서 허용") : `켜짐 · ${t.act ? "직접 누르고 입력" : "보기만"} · 묻지 않고 바로`; else if (t.hand) sub.textContent = (t.enabled ? "켜짐" : "꺼짐") + (S.confirmOn ? " · 실행 전 카드에서 확인" : " · 묻지 않고 바로"); else if (t.name === "memory_shelf") sub.textContent = t.enabled ? "켜짐 · 전에 하신 말씀을 찾아 이어 답함" : "꺼짐 · 대화는 그대로 남아 있음"; else if (t.name === "method_shelf") { sub.textContent = t.enabled ? "켜짐 · 광고·영상·그림을 우리 회사 순서대로 만듦" : "꺼짐 · 회사 순서 없이 만듦"; sub.classList.add("fit"); } // 「실행」 두 글자 낙하 — 짧게
        if (t.v5) sub.textContent = t.connected === false ? "연결 안 됨 · 메인 PC 관리 화면에서 연결"
          : (!t.enabled ? "꺼짐" : "켜짐" + (t.name === "media_edit" ? (S.confirmOn ? " · 편집 전 카드에서 확인 · 0원" : " · 묻지 않고 바로 · 0원") : S.confirmOn ? " · 만들기·보내기 전 카드에서 확인" : t.name === "google" ? " · 묻지 않고 바로" : " · 말씀하시면 묻지 않고 바로 · 크레딧 듦"));
        meta.append(nm, sub);
        if (t.suspect) {
          const w = document.createElement("span"); w.className = "tool-warn";
          w.textContent = "주의 — 바깥으로 보낼 수 있는 도구일 수 있음";
          meta.append(w);
        }
        const sw = document.createElement("button");
        sw.type = "button"; sw.className = "switch"; sw.setAttribute("role", "switch");
        sw.setAttribute("aria-checked", t.enabled ? "true" : "false");
        sw.setAttribute("aria-label", `${nm.textContent} 켜고 끄기`);
        sw.addEventListener("click", () => setTool(t.name, !t.enabled));
        if ((t.admin_only || t.v5 || !isBuiltinTool(t)) && !S.local && !t.enabled) { sw.disabled = true; sw.title = "메인 PC 화면에서 켭니다"; }
        if (t.v5 && t.connected === false && !t.enabled) { sw.disabled = true; sw.title = "먼저 연결합니다"; }
        li.append(ic, meta, sw);
        return li;
    };
    const builtin = (S.tools || []).filter(isBuiltinTool);
    $("toolEmpty").hidden = builtin.length > 0;
    for (const t of builtin) ul.append(toolRow(t));
    const sl = $("serverList");
    sl.textContent = "";
    for (const s of S.servers) {
      const li = document.createElement("li");
      const meta = document.createElement("div"); meta.className = "s-meta";
      const nm = document.createElement("span"); nm.className = "s-name";
      const nt = document.createElement("span"); nt.textContent = s.name; nt.dataset.user = "";
      nm.append(nt);
      if (s.builtin) { const b = document.createElement("span"); b.className = "badge"; b.textContent = "기본"; nm.append(b); }
      if (s.paid) { const b = document.createElement("span"); b.className = "badge pending"; b.textContent = "유료"; nm.append(b); }
      const cmd = document.createElement("span"); cmd.className = "s-cmd"; cmd.dataset.user = "";
      cmd.textContent = [s.command].concat(Array.isArray(s.args) ? s.args : (s.args ? [String(s.args)] : [])).join(" ");
      meta.append(nm);
      if (!s.builtin) meta.append(cmd);
      if (s.paid) {
        const cost = document.createElement("span"); cost.className = "s-cost";
        const times = (n) => (n == null ? "-" : Number(n).toLocaleString("ko-KR") + "번");
        cost.textContent = `하루 최대 ${times(s.daily_limit)} · 한 번에 최대 ${times(s.per_call_limit)}`;
        meta.append(cost);
      }
      li.append(meta);
      const own = (S.tools || []).filter((t) => !isBuiltinTool(t) && String(t.server_id) === String(s.id));
      if (own.length) {
        const tl = document.createElement("ul"); tl.className = "tool-list sub";
        for (const t of own) tl.append(toolRow(t));
        meta.append(tl);
      }
      if (!s.builtin && S.local && s.checked === false) {
        const ck = document.createElement("button");
        ck.type = "button"; ck.className = "mini"; ck.textContent = "도구 목록 받기";
        ck.addEventListener("click", async () => {
          ck.disabled = true; ck.textContent = "받는 중";
          try {
            await api("POST", `/api/mcp-servers/${encodeURIComponent(s.id)}/check`);
            toast("도구 목록을 받았습니다 · 처음엔 꺼져 있습니다");
          } catch (e) {
            toast(adminOnly(e) ? "메인 PC 화면에서 받을 수 있습니다" : "도구 목록을 받지 못했습니다");
          }
          await loadTools(); renderToolList();
        });
        const pend = document.createElement("span"); pend.className = "s-cost"; pend.textContent = "아직 도구 목록을 받지 않았습니다";
        meta.append(pend);
        li.append(ck);
      }
      if (!s.builtin && S.local) {
        const del = document.createElement("button");
        del.type = "button"; del.className = "mini danger"; del.textContent = "서버 지우기";
        del.addEventListener("click", async () => {
          if (!(await confirmSheet(`「${s.name}」 서버를 지울까요?`, "이 서버의 도구도 함께 빠집니다.", "지우기", true))) return;
          try { await api("DELETE", `/api/mcp-servers/${encodeURIComponent(s.id)}`); toast("서버를 지웠습니다"); await loadTools(); renderToolList(); }
          catch (e) { toast(adminOnly(e) ? "메인 PC 화면에서 지울 수 있습니다" : "지우지 못했습니다"); }
        });
        li.append(del);
      }
      sl.append(li);
    }
    sl.hidden = !S.servers.length;
    const mxt = S.limitMax ? ` · 최대 ${S.limitMax.toLocaleString("ko-KR")}번` : "";
    $("mcpDaily").placeholder = "필수" + mxt; $("mcpPer").placeholder = "필수" + mxt;
    // 휴대폰(터널) 화면에서는 추가 폼 대신 안내
    $("mcpForm").hidden = !S.local;
    $("mcpAdminOnly").hidden = S.local;
  }
  const adminOnly = (e) => e && (e.status === 403) && e.data && e.data.error === "admin_only";
  $("mcpPaid").addEventListener("click", () => {
    const on = $("mcpPaid").getAttribute("aria-checked") !== "true";
    $("mcpPaid").setAttribute("aria-checked", on ? "true" : "false");
    $("mcpLimits").hidden = !on;
    $("mcpMsg").textContent = "";
  });
  $("mcpForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const msg = $("mcpMsg");
    msg.textContent = "";
    ["mcpName", "mcpCmd", "mcpDaily", "mcpPer"].forEach((id) => $(id).classList.remove("bad"));
    const name = $("mcpName").value.trim(), command = $("mcpCmd").value.trim();
    // 인자는 줄마다 하나(앞뒤 공백만 걷음) → JSON 배열. 「C:\Program Files\…」 같은 경로도 한 인자로
    const args = $("mcpArgs").value.split(/\r?\n/).map((x) => x.trim()).filter(Boolean);
    const paid = $("mcpPaid").getAttribute("aria-checked") === "true";
    if (!name) { $("mcpName").classList.add("bad"); msg.textContent = "이름을 넣어 주세요."; return; }
    if (!command) { $("mcpCmd").classList.add("bad"); msg.textContent = "명령을 넣어 주세요."; return; }
    const body = { name, command, args, paid };
    if (paid) {
      const d = Number($("mcpDaily").value), pc = Number($("mcpPer").value);
      const empty = !$("mcpDaily").value.trim() || !$("mcpPer").value.trim();
      const badD = !(Number.isInteger(d) && d > 0), badP = !(Number.isInteger(pc) && pc > 0);
      if (badD || badP) {
        if (badD) $("mcpDaily").classList.add("bad");
        if (badP) $("mcpPer").classList.add("bad");
        msg.textContent = empty ? "유료 도구는 상한을 꼭 넣어야 저장됩니다" : "상한은 1 이상의 횟수(번)로 넣어 주세요";
        return;
      }
      if (S.limitMax && (d > S.limitMax || pc > S.limitMax)) {
        if (d > S.limitMax) $("mcpDaily").classList.add("bad");
        if (pc > S.limitMax) $("mcpPer").classList.add("bad");
        msg.textContent = `한도는 최대 ${S.limitMax.toLocaleString("ko-KR")}번까지 넣을 수 있습니다`;
        return;
      }
      body.daily_limit = d; body.per_call_limit = pc;
    }
    try {
      await api("POST", "/api/mcp-servers", body);
      $("mcpForm").reset();
      $("mcpPaid").setAttribute("aria-checked", "false");
      $("mcpLimits").hidden = true;
      toast("도구 서버를 추가했습니다");
      await loadTools(); renderToolList();
    } catch (err) {
      const code = err.data && err.data.error;
      if (code === "limit_required") { msg.textContent = "유료 도구는 상한을 꼭 넣어야 저장됩니다"; $("mcpDaily").classList.add("bad"); $("mcpPer").classList.add("bad"); }
      else if (code === "limit_too_large") {
        const mx = Number(err.data.max) || S.limitMax || 0;
        msg.textContent = mx > 0 ? `한도는 최대 ${mx.toLocaleString("ko-KR")}번까지 넣을 수 있습니다` : "한도가 너무 큽니다. 더 작은 횟수로 넣어 주세요";
        $("mcpDaily").classList.add("bad"); $("mcpPer").classList.add("bad");
      }
      else if (code === "limit_invalid") { msg.textContent = "상한은 1 이상의 횟수(번)로 넣어 주세요"; $("mcpDaily").classList.add("bad"); $("mcpPer").classList.add("bad"); }
      else if (adminOnly(err)) msg.textContent = "도구 서버 추가는 메인 PC 화면에서 합니다";
      else if (err.status === 404) msg.textContent = "도구 서버가 아직 준비되지 않았습니다.";
      else msg.textContent = "추가하지 못했습니다. 입력을 확인해 주세요.";
    }
  });

  // ---------------- 5판 바깥 도구 연결(관리 포트 8091 화면에서만) ----------------
  const fmtN = (v) => Number(v || 0).toLocaleString("ko-KR", { maximumFractionDigits: 1 });
  const CONN_ORDER = ["kling", "topview", "elevenlabs", "dropshot", "google"];
  const CONN_ICON = { kling: "film", topview: "spark", elevenlabs: "wave", dropshot: "film", google: "mail" };
  async function refreshConnectors() {
    const c = await api("GET", "/api/connectors");
    S.conn = c;
    renderConnectors();
    renderModelKeys(c.model_keys);
    renderPlace(await api("GET", "/api/browser-place"));
  }
  // 연결 칸 버튼(「끊기」「클링 연결」「ElevenLabs 연결」…)은 같은 역할 — 가장 긴 말에 맞춰 네 개 폭을 같게(검수 B r3 중1:
  // 「ElevenLabs 연결」만 132px, 나머지 112px 이던 것). 숨어 있을 때는 잴 수 없으니 보일 때(ResizeObserver) 다시
  function equalConnBtns() {
    const bs = [...document.querySelectorAll("#connList .conn-btn")];
    if (!bs.length) return;
    bs.forEach((b) => { b.style.minWidth = ""; });
    const w = Math.max(...bs.map((b) => b.getBoundingClientRect().width));
    if (w > 0) bs.forEach((b) => { b.style.minWidth = Math.ceil(w) + "px"; });
  }
  if (window.ResizeObserver) new ResizeObserver(() => equalConnBtns()).observe($("connList"));
  function renderModelKeys(k) {
    const one = (id, v) => {   // 가린 열쇠(hf_••••abcd)는 고유 표기라 data-brand 로 묶는다(설정 「영어 낱말 없음」 검수가 세지 않게)
      const el = $(id); el.textContent = "";
      if (!(v && v.set)) { el.textContent = "아직 없음"; return; }
      const b = document.createElement("span"); b.dataset.brand = ""; b.translate = false; b.textContent = v.mask;
      el.append("저장됨 · ", b);
    };
    one("hfKeyNow", (k || {}).hf); one("cvKeyNow", (k || {}).civitai);
  }
  async function saveModelKey(site, input) {
    const v = $(input).value.trim();
    if (!v) { $("mkeyMsg").textContent = "열쇠를 붙여 넣어 주세요"; return; }
    try {
      const r = await api("PUT", "/api/model-keys", { [site]: v });
      $(input).value = "";
      renderModelKeys(r.keys);
      $("mkeyMsg").textContent = "저장했습니다 · 화면에는 끝 4자만 보입니다";
      // 7판 r3: 열쇠 저장이 끝나면 지금 대화 화면 전체를 서버에서 다시 받아 그린다(새로고침과 같은 결과, 스크롤 유지) —
      //  같은 실패를 보여 주는 모든 자리(카드·실행 결과 메시지)가 한 번에 바뀌게
      await reloadConvKeepScroll();
      bandPoll();
    } catch (e) { $("mkeyMsg").textContent = e.status === 400 ? "열쇠 모양이 맞지 않습니다" : "저장하지 못했습니다"; }
  }
  // 13판: 차선우 크롬 프로필 자리 — 저장 전에 서버가 자리만 보고, 안 되면 까닭 한 줄
  let linkTimer = 0;
  async function linkWatch() {      // 카드가 보이는 동안만 몇 초마다 다시 읽는다 — 확장을 넣으시면 저절로 「이어져 있습니다」
    if ($("linkBox").hidden || !$("linkBox").offsetParent) { clearInterval(linkTimer); linkTimer = 0; return; }
    if (document.hidden || $("linkAgain").disabled) return;
    try { renderPlace(await api("GET", "/api/browser-place")); } catch (e) { /* 다음에 다시 */ }
  }
  function renderPlace(r) {
    const k = r.link, old = $("placeOld");
    if (k && $("linkBox").hidden) { old.open = false; old.firstElementChild.hidden = false; }      // 옛 칸은 없애지 않고 접어 둔다
    $("linkBox").hidden = $("linkTitle").hidden = !k;
    if (k) {      // 결정 54: 로그인해 두신 차선우 크롬에 확장으로 잇는다
      $("linkNow").textContent = k.on ? "이어져 있습니다" + (k.name ? ` · 크롬 이름 「${k.name}」` : "") : k.paired ? "차선우 크롬과 연결이 끊겼습니다" : "아직 잇지 않았습니다. 그 전까지는 따로 연 크롬 창에서 일합니다"; $("linkNow").classList.toggle("ok", !!k.on);
      if ($("linkDir").dataset.dir !== (k.folder || "")) { $("linkDir").dataset.dir = k.folder || ""; $("linkDir").textContent = k.folder || ""; } $("linkHow").hidden = !!k.on; $("linkAgain").textContent = k.paired ? "다시 잇기" : "잇기";
      if (k.on || k.hint || k.lost) $("linkMsg").textContent = k.on ? "" : k.hint || "앱을 한 번 껐다 켜 주세요";
      if (!linkTimer) linkTimer = setInterval(linkWatch, 3000);
    }
    const el = $("placeNow"), p = document.createElement("span"); el.textContent = ""; p.dataset.brand = ""; p.translate = false; p.textContent = r.path;
    el.append(r.mine ? "지금 자리(저장하신 것) · " : "지금 자리(처음 그대로) · ", p); $("placeFirst").disabled = !r.mine;
  }
  async function savePlace(v) {
    const m = $("placeMsg"); m.classList.remove("ok"); m.textContent = "";
    try { renderPlace(await api("PUT", "/api/browser-place", { path: v })); $("placeIn").value = ""; m.classList.add("ok"); m.textContent = "저장했습니다 · 다음에 크롬을 여실 때부터 이 자리를 씁니다"; }
    catch (e) { if (e.status !== 401) m.textContent = (e.data && e.data.message) || "저장하지 못했습니다"; }
  }
  $("placeForm").addEventListener("submit", (e) => { e.preventDefault(); const v = $("placeIn").value.trim(); if (v) savePlace(v); else { $("placeMsg").classList.remove("ok"); $("placeMsg").textContent = "프로필 경로를 붙여 넣어 주세요"; } });
  $("linkCopy").addEventListener("click", async () => { try { await navigator.clipboard.writeText($("linkDir").dataset.dir || ""); toast("폴더 자리를 복사했습니다 · 폴더 고르는 창의 위쪽 주소 칸에 붙여 넣어 주세요"); } catch (e) { toast("복사하지 못했습니다"); } });
  $("linkAgain").addEventListener("click", async () => {
    const b = $("linkAgain"); b.disabled = true; $("linkMsg").textContent = "차선우 크롬을 찾는 중입니다";
    try { renderPlace(await api("PUT", "/api/browser-place", { again: true })); } catch (e) { $("linkMsg").textContent = "잇지 못했습니다"; } finally { b.disabled = false; }
  });
  $("placeFirst").addEventListener("click", () => savePlace(""));
  $("placeCopy").addEventListener("click", async () => { try { await navigator.clipboard.writeText("chrome://version"); toast("복사했습니다 · 차선우 크롬 창 주소 칸에 붙여 넣어 주세요"); } catch (e) { toast("복사하지 못했습니다 · 주소 칸에 chrome://version 이라고 적어 주세요"); } });
  $("hfKeyForm").addEventListener("submit", (e) => { e.preventDefault(); saveModelKey("hf", "hfKey"); });
  $("cvKeyForm").addEventListener("submit", (e) => { e.preventDefault(); saveModelKey("civitai", "cvKey"); });
  function renderConnectors() {
    const c = S.conn;
    if (!c) return;
    // 맨 위 빨간 줄: 서버 warnings[] 가 있으면 글 그대로(초기판 서버는 보통 비움)
    const cw = $("connWarn"); cw.textContent = "";
    const warns = (Array.isArray(c.warnings) ? c.warnings : []).map(String);
    for (const w of [...new Set(warns)]) {
      const p = document.createElement("p"); p.className = "risk-line conn-warn-line"; p.setAttribute("role", "alert");
      p.append(svg(ICON.alert)); p.append(brandText(document.createElement("span"), w)); // 고유명사(ElevenLabs)는 data-brand 로 묶음(4판 R1-13)
      cw.append(p);
    }
    cw.hidden = !cw.childElementCount;
    // 맨 위: 「오늘 클링 ○/500 · 오늘 탑뷰 ○/100 · 오늘 ElevenLabs ○/20,000」 + 이번 달 차선우 누계
    const mt = $("usageMeters");
    mt.textContent = "";
    for (const k of ["kling", "topview", "elevenlabs", "dropshot"]) {
      const v = c.credits[k] || {};
      const li = document.createElement("li"); li.className = "meter"; li.dataset.p = k;
      const pct = 0;      // 하루 한도로 막지 않는다
      if (pct >= 100) li.classList.add("full");
      const lab = brandText(Object.assign(document.createElement("span"), { className: "meter-lab" }), `오늘 ${v.label || CONN_NAME[k]}`);
      const val = document.createElement("span"); val.className = "meter-val";
      const b = document.createElement("b"); b.textContent = fmtN(v.today);
      val.append(b, document.createTextNode(" 씀"));
      const bar = document.createElement("span"); bar.className = "meter-bar";
      const fill = document.createElement("i"); fill.style.width = Math.max(pct > 0 ? 3 : 0, pct) + "%"; bar.append(fill);
      // 「오늘 ○」 = 확정 + ✅ 기다리는 카드 예약(카드와 같은 기준). 그 몫은 작게 「확인 기다림 60 포함」
      //
      const pend = document.createElement("span"); pend.className = "meter-pend";
      pend.textContent = v.pending > 0 ? `확인 기다림 ${fmtN(v.pending)} 포함` : "확인 기다림 없음";
      const mo = document.createElement("span"); mo.className = "meter-month";
      mo.textContent = v.monthly_grant ? `이번 달 ${fmtN(v.month)}/${fmtN(v.monthly_grant)}(월 지급분)` : `이번 달 누계 ${fmtN(v.month)}`;
      li.append(lab, val, pend, bar, mo);
      li.setAttribute("aria-label", `오늘 ${v.label || CONN_NAME[k]} ${fmtN(v.today)} 씀` + (v.pending > 0 ? ` (확인 기다림 ${fmtN(v.pending)} 포함)` : "") +
        (v.monthly_grant ? ` · 이번 달 ${fmtN(v.month)}/${fmtN(v.monthly_grant)}(월 지급분)` : ` · 이번 달 차선우 누계 ${fmtN(v.month)}`));
      mt.append(li);
    }
    // 연결 줄 4개
    const ul = $("connList");
    ul.textContent = "";
    for (const k of CONN_ORDER) {
      const st = c.connectors[k] || {};
      const li = document.createElement("li"); li.dataset.conn = k;
      const ic = document.createElement("span"); ic.className = "tool-ico"; ic.append(svg(ICON[CONN_ICON[k]]));
      const meta = document.createElement("span"); meta.className = "tool-meta";
      const nm = brandText(Object.assign(document.createElement("span"), { className: "tool-name" }), CONN_NAME[k]);
      const sub = document.createElement("span"); sub.className = "tool-sub";
      // dead = 도구가 로그인이 풀린 것(401·갱신 실패)을 확인 → 「다시 로그인 필요」 + 버튼 「다시 연결」
      const dead = !st.connected && !!st.dead;
      if (st.connected) {
        sub.textContent = "연결됨" + (st.kind === "api_key" ? " · 열쇠" : "") + (st.account_hint ? ` · ${st.account_hint}` : "");
        sub.classList.add("on");
      } else if (dead) { sub.textContent = "다시 로그인 필요 · 로그인이 풀렸습니다"; sub.classList.add("dead"); }
      else sub.textContent = k === "google" ? "연결 안 됨 · 본부장 개인 구글만" : "연결 안 됨 · 브이티엠 계정";
      meta.append(nm, sub);
      if (k !== "google") {      // 결정 26
        for (const [cls, t] of [["wide", "보기는 언제나 · 크레딧은 승인하실 때만"], ["slim", "크레딧은 승인하실 때만"]]) meta.append(Object.assign(document.createElement("span"), { className: "tool-sub nb paid-off " + cls, textContent: t }));
      }
      if (k === "elevenlabs" && !st.connected) {
        const kb = document.createElement("button"); kb.type = "button"; kb.className = "link-btn"; kb.textContent = "열쇠로 연결";
        kb.addEventListener("click", () => { $("elevenKeyForm").hidden = false; $("elevenKey").focus(); });
        meta.append(kb);
      }
      const btn = document.createElement("button"); btn.type = "button";
      btn.className = "mini conn-btn" + (st.connected ? " danger" : " primary");
      brandText(btn, st.connected ? "끊기" : (dead ? "다시 연결" : `${CONN_NAME[k]} 연결`));
      btn.setAttribute("aria-label", st.connected ? `${CONN_NAME[k]} 연결 끊기` : (dead ? `${CONN_NAME[k]} 다시 연결` : `${CONN_NAME[k]} 연결`));
      btn.addEventListener("click", () => (st.connected ? connDisconnect(k, btn) : connConnect(k, btn)));
      li.append(ic, meta, btn);
      ul.append(li);
    }
    equalConnBtns();
    $("swGSend").setAttribute("aria-checked", c.google.allow_send ? "true" : "false");
    $("swGDelete").setAttribute("aria-checked", c.google.allow_delete ? "true" : "false");
    // 되돌릴 수 없는 일을 여는 스위치 — 켜지면 위험 색 + 한 줄
    const onList = [c.google.allow_send ? "지메일 보내기" : "", c.google.allow_delete ? "드라이브 지우기" : ""].filter(Boolean);
    $("gRiskLine").hidden = !onList.length;
    // 「카드 뒤)」 한두 글자가 다음 줄로 떨어지지 않게 덩어리마다 줄바꿈 금지
    const rl = $("gRiskLine"); rl.textContent = "";
    if (onList.length) {
      const a = document.createElement("span"); a.className = "nb"; a.textContent = `켜짐 — ${onList.join("·")} 가능`;
      const b = document.createElement("span"); b.className = "nb"; b.textContent = S.confirmOn ? "(매번 ✅ 누른 뒤에만)" : "(카드 없이 바로)";
      rl.append(a, " ", b);
    }
    renderDaily();
  }
  function renderDaily() {
    const c = S.conn, tb = $("dailyTable");
    tb.textContent = "";
    const days = {};
    for (const k of ["kling", "topview", "elevenlabs", "dropshot"]) for (const d of (c.daily[k] || [])) (days[d.day] = days[d.day] || {})[k] = d;
    const head = document.createElement("tr");
    for (const h of ["날짜", "클링", "탑뷰", "ElevenLabs", "드롭샷"]) head.append(brandText(document.createElement("th"), h));
    tb.append(head);
    const keys = Object.keys(days).sort().reverse();
    if (!tb.querySelector("colgroup")) {
      const cg = document.createElement("colgroup");
      for (let i = 0; i < 5; i++) cg.append(document.createElement("col"));
      tb.prepend(cg);
    }
    if (!keys.length) {
      const tr = document.createElement("tr"); const td = document.createElement("td"); td.colSpan = 5; td.className = "empty";
      td.textContent = "아직 쓴 날이 없습니다"; tr.append(td); tb.append(tr);
      $("dailyNote").hidden = true;
      return;
    }
    let anyCheck = false;
    for (const day of keys) {
      const tr = document.createElement("tr");
      const d0 = document.createElement("td"); d0.textContent = day.slice(5).replace("-", "."); tr.append(d0);
      for (const k of ["kling", "topview", "elevenlabs", "dropshot"]) {
        const td = document.createElement("td"); const v = days[day][k];
        td.textContent = v ? fmtN(v.total) + (v.needs_check ? " *" : "") : "0";
        if (v && v.needs_check) { td.title = "확인 필요(같은 계정을 다른 방도 씀)"; anyCheck = true; }
        tr.append(td);
      }
      tb.append(tr);
    }
    // 별표 설명은 마우스를 올려야만 보였다 — 휴대폰에서도 보이게 표 아래 한 줄
    $("dailyNote").hidden = !anyCheck;
  }
  async function connConnect(k, btn) {
    if (k === "google" && !(await confirmSheet("구글 연결", "본부장 개인 구글로 연결합니다. 회사 계정은 거절됩니다. 구글 권한상 보내기도 가능한 권한입니다. " + (S.conn.google.allow_send ? "「지메일 보내기」가 켜져 있어 " + (S.confirmOn ? "보낼 때마다 ✅ 를 누르셔야 보냅니다. " : "보내라고 하신 메일은 다시 여쭙지 않고 바로 보냅니다. ") + "원하지 않으시면 설정에서 끄세요." : "「지메일 보내기」가 꺼져 있어 보내지 않습니다."), "연결"))) return;
    btn.disabled = true;
    try {
      const r = await api("POST", `/api/connectors/${k}/connect`, {});
      if (typeof r.auth_url === "string" && /^https?:\/\//.test(r.auth_url)) { location.href = r.auth_url; return; }
      toast("연결 주소를 받지 못했습니다");
    } catch (e) {
      const code = e.data && e.data.error;
      if (k === "elevenlabs" && (code === "no_registration" || code === "register_refused")) {
        $("elevenKeyForm").hidden = false;
        toast("로그인 연결이 막혀 열쇠로 연결합니다 — 아래 칸에 넣어 주세요");
      } else if (code === "no_client") toast("구글 OAuth 클라이언트가 아직 없습니다 — 본부장 손 단계 먼저");
      else toast((e.data && e.data.message) || "연결하지 못했습니다");
    }
    btn.disabled = false;
  }
  // 로그인 화면이 작은 창으로 끝나거나(탑뷰) 뒤로 오셔도 「연결됨」 이 바로 보이게
  const connBack = () => { if (!document.hidden && S.admin && $("connList") && $("connList").offsetParent) refreshConnectors().catch(() => {}); };
  addEventListener("pageshow", connBack); addEventListener("focus", connBack);
  async function connDisconnect(k, btn) {
    if (!(await confirmSheet(`${CONN_NAME[k]} 끊을까요?`, "차선우가 이 도구를 쓰지 않게 하고, 이 PC 에 둔 로그인 기록(토큰·열쇠)도 지웁니다. 다시 쓰려면 「연결」을 누르세요.", "끊기", true))) return;
    btn.disabled = true;
    try {
      const r = await api("POST", `/api/connectors/${k}/disconnect`, {});
      toast(`${CONN_NAME[k]} 연결을 끊었습니다`);
      connMsg(r.message);   // 서버 안내 글 그대로
    } catch (e) { toast("끊지 못했습니다"); connMsg(e.data && e.data.message); }
    await refreshConnectors().catch(() => {});
    await loadTools(); renderToolList();
  }
  // 연결 칸 아래 안내 한 줄(서버 message 글 그대로, 고유명사 표시)
  function connMsg(m) {
    const el = $("connMsg");
    if (!m) { el.hidden = true; el.textContent = ""; return; }
    // 검수 B 하2: 「「클링 연결」을 누르세요」에서 「을」만 떨어지지 않게 마지막 「…」부터 끝까지 한 덩어리
    const t = String(m), k = t.lastIndexOf("「");
    if (k > 0) { brandText(el, t.slice(0, k)); const nb = document.createElement("span"); nb.className = "nb"; brandText(nb, t.slice(k)); el.append(nb); }
    else brandText(el, t);
    el.hidden = false;
  }
  $("elevenKeyForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const inp = $("elevenKey"), msg = $("elevenKeyMsg");
    const key = inp.value.trim();
    msg.textContent = "";
    if (!key) { msg.textContent = "열쇠를 넣어 주세요"; return; }
    try {
      await api("POST", "/api/connectors/elevenlabs/key", { key });
      inp.value = "";
      $("elevenKeyForm").hidden = true;
      toast("ElevenLabs 열쇠를 넣었습니다");
      await refreshConnectors(); await loadTools(); renderToolList();
    } catch (err) {
      inp.value = "";
      // 서버가 글을 주면 그대로
      const m = err && err.data && err.data.message;
      if (m) brandText(msg, String(m)); else msg.textContent = err && err.status === 409 ? "이미 연결돼 있습니다" : "열쇠 형식이 맞지 않습니다";
    }
  });
  // 결정 32: 확인 카드 켜기·끄기(기본 꺼짐)
  function renderConfirm(on) {
    S.confirmOn = on === true;
    $("swConfirm").setAttribute("aria-checked", S.confirmOn ? "true" : "false");
    $("confirmLine").textContent = S.confirmOn ? "켜짐. 명령·받기·사이트 열기·보내기 전에 카드가 뜨고, 「실행」 을 누르셔야 합니다." : "꺼짐. 결제·로그인·글 올리기까지 묻지 않고 바로 합니다. 비밀번호 가리기와 미성년 모델 거르기는 그대로입니다.";
    $("gCardLine").textContent = S.confirmOn ? "켜 두어도 매번 카드에서 ✅ 를 눌러야 보내거나 지웁니다." : "켜 두면 확인 카드 없이 바로 보내거나 지웁니다.";
    if (S.conn) renderConnectors();
    renderToolList();
    const w = document.getElementById("workCardLine"); if (w) w.textContent = S.confirmOn ? w.dataset.on : w.dataset.off;
    markSitesAgain();
  }
  $("swConfirm").addEventListener("click", async () => {
    const b = $("swConfirm"); b.disabled = true;
    try { const r = await api("PUT", "/api/confirm_cards", { on: !S.confirmOn }); renderConfirm(r.on); toast(r.on ? "이제 카드로 여쭙겠습니다" : "이제 묻지 않고 바로 하겠습니다"); }
    catch (e) { toast("바꾸지 못했습니다"); }
    b.disabled = false;
  });
  async function gSwitch(key, el) {
    const on = el.getAttribute("aria-checked") !== "true";
    el.disabled = true;
    try {
      const r = await api("PUT", "/api/connectors/google/switches", { [key]: on });
      S.conn.google.allow_send = r.allow_send; S.conn.google.allow_delete = r.allow_delete;
      renderConnectors();
      toast(r.reconnect_needed ? "켰습니다 · 권한을 받으려면 「구글 연결」을 한 번 더 눌러 주세요"
        : `${key === "allow_send" ? "지메일 보내기" : "드라이브 지우기"} ${on ? (S.confirmOn ? "켬 · ✅ 카드 뒤에만" : "켬 · 카드 없이 바로") : "끔"}`);
    } catch (e) { toast("바꾸지 못했습니다"); }
    el.disabled = false;
  }
  $("swGSend").addEventListener("click", () => gSwitch("allow_send", $("swGSend")));
  $("swGDelete").addEventListener("click", () => gSwitch("allow_delete", $("swGDelete")));

  async function refreshDevices() {
    const r = await api("GET", "/api/devices");
    const ul = $("deviceList");
    ul.textContent = "";
    for (const d of r.devices) {
      const li = document.createElement("li");
      const top = document.createElement("div"); top.className = "d-top";
      const nm = document.createElement("span"); nm.className = "d-name"; nm.textContent = d.name; nm.dataset.user = "";
      top.append(nm);
      const bd = document.createElement("span");
      bd.className = "badge" + (d.status === "pending" ? " pending" : "");
      bd.textContent = d.status === "pending" ? `허용 대기 · 코드 ${d.code}` : "등록됨";
      top.append(bd);
      if (d.id === r.current) { const me = document.createElement("span"); me.className = "badge me"; me.textContent = "지금 이 기기"; top.append(me); }
      const meta = document.createElement("div"); meta.className = "d-meta";
      meta.textContent = `처음 ${fmtTime(d.created_at)} · 마지막 ${fmtTime(d.last_seen)}`;
      const btns = document.createElement("div"); btns.className = "d-btns";
      if (d.status === "pending") {
        const ok = document.createElement("button"); ok.type = "button"; ok.className = "mini"; ok.textContent = "허용";
        ok.addEventListener("click", async () => {
          if (!(await confirmSheet(`「${d.name}」${eulReul(d.name)} 허용할까요?`, `그 기기 화면의 확인 코드가 ${d.code} 인지 먼저 보세요. 허용하면 그 기기에서 들어올 수 있습니다.`, "허용"))) return;
          await api("POST", `/api/devices/${d.id}/approve`); refreshDevices();
        });
        btns.append(ok);
      }
      const rn = document.createElement("button"); rn.type = "button"; rn.className = "mini"; rn.textContent = "이름 바꾸기";
      rn.addEventListener("click", async () => {
        const v = await promptSheet("기기 이름", d.name, "새 이름");
        if (v) { await api("PATCH", `/api/devices/${d.id}`, { name: v }); refreshDevices(); }
      });
      const del = document.createElement("button"); del.type = "button"; del.className = "mini danger";
      del.textContent = d.status === "pending" ? "거절" : "지우기";
      del.addEventListener("click", async () => {
        const self = d.id === r.current;
        if (!(await confirmSheet(self ? "지금 이 기기를 지울까요?" : `「${d.name}」${eulReul(d.name)} 지울까요?`,
          self ? "지우면 바로 나가지고, 다시 허용을 받아야 합니다." : "그 기기는 다시 허용을 받아야 들어올 수 있습니다.", del.textContent, true))) return;
        const x = await api("DELETE", `/api/devices/${d.id}`);
        if (x.self) location.reload(); else refreshDevices();
      });
      btns.append(rn, del);
      li.append(top, meta, btns);
      ul.append(li);
    }
  }
  async function refreshLoginLog() {
    const r = await api("GET", "/api/login-log");
    const ul = $("loginLog");
    ul.textContent = "";
    const names = { ok: "들어옴", pending: "허용 대기", wrong: "비밀번호 틀림", locked: "잠김 중 시도", setup: "첫 설정",
      pw_wrong: "비밀번호 바꾸기 틀림" };
    for (const a of r.attempts.slice(0, 10)) {
      const li = document.createElement("li");
      const l = document.createElement("span");
      l.textContent = (names[a.result] || "기타") + " · " + (a.local ? "메인 PC" : (a.device_name || "처음 보는 기기"));
      const t = document.createElement("span"); t.textContent = fmtTime(a.ts);
      li.append(l, t); ul.append(li);
    }
    if (r.locked_until) {
      const li = document.createElement("li");
      li.textContent = `처음 보는 기기 로그인 잠김 — ${fmtTime(r.locked_until)} 까지 (쓰던 기기·메인 PC 는 따로)`;
      ul.prepend(li);
    }
  }
  $("menuSettings").addEventListener("click", () => openSettings().catch(() => {}));
  $("btnCloseSettings").addEventListener("click", closeSettings);
  $("savePersona").addEventListener("click", async () => {
    await api("PUT", "/api/settings/persona", { persona: $("persona").value }); toast("성격 문장을 저장했습니다");
  });
  $("resetPersona").addEventListener("click", async () => {
    if (await confirmSheet("기본안으로 되돌릴까요?", "저장을 눌러야 반영됩니다.", "되돌리기")) { $("persona").value = $("persona").dataset.def || ""; growArea($("persona")); }
  });
  $("saveMemory").addEventListener("click", async () => {
    const r = await api("PUT", "/api/settings/memory", { memory: $("memory").value });
    $("memory").value = r.memory; growArea($("memory")); toast("기억을 저장했습니다");
  });
  $("clearMemory").addEventListener("click", async () => {
    if (!(await confirmSheet("차선우 기억을 모두 비울까요?", "대화 기록은 남고, 대화를 넘나드는 기억만 비워집니다.", "비우기", true))) return;
    await api("PUT", "/api/settings/memory", { memory: "" });
    $("memory").value = ""; growArea($("memory")); toast("기억을 비웠습니다");
  });
  $("pwForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    ["pwOld", "pwNew", "pwNew2"].forEach((id) => $(id).classList.remove("bad"));
    const n = $("pwNew").value;
    if (n.length < 8) { $("pwNew").classList.add("bad"); $("pwNew").focus(); return toast("새 비밀번호는 8자 이상으로 정해 주세요"); }
    if (n !== $("pwNew2").value) { $("pwNew2").value = ""; $("pwNew2").classList.add("bad"); $("pwNew2").focus(); return toast("새 비밀번호 두 개가 다릅니다"); }
    try {
      await api("POST", "/api/password", { old: $("pwOld").value, new: n });
      $("pwOld").value = $("pwNew").value = $("pwNew2").value = "";
      toast("바꿨습니다 · 다른 기기는 다시 로그인");
    } catch (err) {
      const d = (err && err.data) || {};
      if (d.error === "password_length") { $("pwNew").classList.add("bad"); $("pwNew").focus(); return toast("새 비밀번호는 8자 이상으로 정해 주세요"); }
      if (!err.status) return toast("서버에 닿지 않습니다 · 다시 해 주세요");
      // 틀린 칸(지금 비밀번호)만 비운다
      $("pwOld").value = ""; $("pwOld").classList.add("bad"); $("pwOld").focus();
      if (d.error === "locked") toast("여러 번 틀려 잠시 잠겼습니다");
      else toast(d.remaining != null ? `지금 비밀번호가 다릅니다 · ${d.remaining}번 남음` : "지금 비밀번호가 다릅니다");
    }
  });
  $("btnLogout").addEventListener("click", async () => {
    if (!(await confirmSheet("이 기기에서 나갈까요?", "다시 들어올 때 비밀번호가 필요합니다.", "나가기", true))) return;
    try { await api("POST", "/api/logout"); } catch (e) { /* 무시 */ }
    location.reload();
  });

  // ---------------- 휴대폰 키보드·화면 높이 ----------------
  function fitViewport() {
    const vv = window.visualViewport;
    const h = vv ? vv.height : window.innerHeight;
    document.documentElement.style.setProperty("--app-h", h + "px");
    if (vv && vv.offsetTop) window.scrollTo(0, 0);
    $("app").classList.toggle("low", h < 560 && KEYS.big());      // 태블릿 가로 + 화면 키보드: 위 띠를 한 줄로
  }
  if (window.visualViewport) {
    visualViewport.addEventListener("resize", () => { fitViewport(); scrollEnd(); });
    visualViewport.addEventListener("scroll", fitViewport);
  }
  window.addEventListener("resize", fitViewport);
  // 15판: 돌리면 폭이 바뀐다 — 입력 중인 글은 그대로 두고 칸 높이만 다시. 돌린 직후 옛 높이를 알려 주는 기기가 있어 한 번 더 맞춘다
  let lastW = window.innerWidth;
  window.addEventListener("resize", () => { if (window.innerWidth !== lastW) { lastW = window.innerWidth; autoGrow(); } });
  window.addEventListener("orientationchange", () => { for (const ms of [120, 450]) setTimeout(() => { fitViewport(); autoGrow(); scrollEnd(); }, ms); });
  fitViewport();
  updateSend();

  if ("serviceWorker" in navigator) {
    // 판 번호: 서버가 index.html 을 내보낼 때 붙인 이 스크립트 주소의 ?v=<판>(server.py APP_VER 한 곳) → sw 캐시 이름도 같은 판
    window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js" + (APP_VER ? `?v=${APP_VER}` : "")).catch(() => {}));
  }

  // 시험용으로 마크다운 렌더러만 꺼내 둔다(데이터 없음)
  window.__chaseonuMd = md;
  // 13판 23절 화면(room.js)이 쓰는 것만 꺼내 둔다
  window.__chaseonu = { S, B, $, api, toast, send, openConv, closeMenu, refreshConvs, confirmSheet, fitComposer, autoGrow, updateSend, scrollEnd, fmtTime, addMsg, setStreaming, bandPoll, note, maybeRefreshConv, stop };
  window.__chaseonuView = (src) => openViewer(src); // 시험용: 그림 크게 보기 열기

  boot();
})();
