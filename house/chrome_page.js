// 크롬 손이 화면마다(안쪽 화면도) 따로 떨어진 자리(isolated world)에 올리는 눈. 페이지가 쓰는 것은 건드리지 않는다.
(() => {
  if (globalThis.__eye) return;
  const eye = globalThis.__eye = { els: [], moved: 0 };
  const up = (e) => e.parentElement || (e.getRootNode && e.getRootNode().host) || null;      // 그림자 안에서 밖으로
  const roots = function* (r) { yield r; for (const e of r.querySelectorAll("*")) if (e.shadowRoot) yield* roots(e.shadowRoot); };
  const watch = new MutationObserver((l) => { eye.moved += l.length; });
  const seen = new WeakSet();
  const see = () => { for (const r of roots(document)) if (!seen.has(r)) { seen.add(r); watch.observe(r, { subtree: true, childList: true, attributes: true, characterData: true }); } };
  for (const t of ["input", "change", "scroll", "fullscreenchange"]) document.addEventListener(t, () => { eye.moved++; }, true);
  const tidy = (t, n = 90) => String(t || "").replace(/\s+/g, " ").trim().slice(0, n);
  const shown = (e) => {
    const r = e.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return null;
    const s = getComputedStyle(e.src instanceof Element ? e.src : e);
    return s.visibility === "hidden" || s.display === "none" || +s.opacity === 0 && !(e.matches("input") && /checkbox|radio|file/.test(e.type)) ? null : r;
  };
  const byId = (e, ids) => String(ids || "").split(/\s+/).map((i) => i && e.getRootNode().getElementById && e.getRootNode().getElementById(i)).filter(Boolean).map((x) => x.innerText).join(" ");
  const name = (e) => {
    const lab = e.labels && e.labels.length ? [...e.labels].map((x) => x.innerText).join(" ") : "";
    const pic = e.querySelector && e.querySelector("img[alt],svg title,[aria-label]");
    return tidy(e.getAttribute("aria-label") || byId(e, e.getAttribute("aria-labelledby")) || lab || (e.matches("input[type=submit],input[type=button],input[type=reset]") ? e.value : "") || (e.matches("input,select,textarea") ? "" : e.innerText) || e.getAttribute("placeholder") || e.title || e.getAttribute("alt") || (pic && (pic.getAttribute("alt") || pic.getAttribute("aria-label") || pic.textContent)) || e.name || "");
  };
  const PICK = "a[href],button,input:not([type=hidden]),select,textarea,summary,option[role],[role=button],[role=link],[role=tab],[role=menuitem],[role=menuitemcheckbox],[role=menuitemradio],[role=option],[role=checkbox],[role=radio],[role=switch],[role=combobox],[role=textbox],[role=slider],[role=treeitem],[contenteditable=''],[contenteditable=true],[onclick],[tabindex]:not([tabindex='-1']),[draggable=true],label[for],video,audio,canvas";
  const kind = (e) => {
    const r = e.getAttribute("role"), t = e.tagName.toLowerCase();
    if (e.isContentEditable || r === "textbox") return "입력칸";
    if (t === "input") return { checkbox: "체크", radio: "고르기", file: "파일 칸", submit: "단추", button: "단추", reset: "단추", image: "단추", range: "막대", color: "색", date: "날짜칸" }[e.type] || "입력칸";
    return { a: "링크", button: "단추", select: "선택칸", textarea: "입력칸", summary: "펼치기", video: "영상", audio: "소리", canvas: "그림판", label: "이름표" }[t] || { link: "링크", tab: "탭", option: "고를 것", menuitem: "메뉴", checkbox: "체크", radio: "고르기", switch: "켜고 끄기", combobox: "선택칸", slider: "막대" }[r] || (e.draggable ? "끌 것" : "단추");
  };
  // 이 화면에서 누를 수 있는 것과 글. x0,y0 = 이 화면이 놓인 자리, w,h = 보이는 창
  eye.look = (max) => {
    see();
    const els = [], out = [], W = innerWidth, H = innerHeight;
    for (const r of roots(document)) for (const e of r.querySelectorAll(PICK)) {
      const b = shown(e);
      if (!b || els.length >= max) continue;
      if (e.matches("[tabindex],[onclick],label") && !e.matches("a,button,input,select,textarea,[role]") && e.querySelector("a,button,input,select,textarea")) continue;
      const n = name(e), k = kind(e), it = { k, n, x: b.x, y: b.y, w: b.width, h: b.height, in: b.bottom > 0 && b.top < H && b.right > 0 && b.left < W };
      if (e.matches("input,textarea,select")) it.v = e.type === "password" ? (e.value ? "••••" : "") : e.tagName === "SELECT" ? tidy((e.selectedOptions[0] || {}).text) : /checkbox|radio/.test(e.type) ? (e.checked ? "켜짐" : "꺼짐") : e.type === "file" ? [...e.files].map((f) => f.name).join(", ") : tidy(e.value, 60);
      else if (k === "입력칸") it.v = tidy(e.innerText, 60);
      const c = e.getAttribute("aria-checked") || e.getAttribute("aria-selected") || e.getAttribute("aria-expanded");
      if (c === "true") it.on = 1;
      if (e.disabled || e.getAttribute("aria-disabled") === "true") it.off = 1;
      if (e.href) it.u = String(e.href).slice(0, 300);
      if (e.tagName === "SELECT") it.o = [...e.options].slice(0, 30).map((o) => tidy(o.text, 40));
      els.push(e); out.push(it);
    }
    eye.els = els;
    const fr = [...roots(document)].flatMap((r) => [...r.querySelectorAll("iframe,frame")]).filter((f) => { const b = shown(f); return b && b.width > 20 && b.height > 20 && /^https?:/.test(f.src || ""); }).length;
    return { fr, items: out, w: W, h: H, sy: scrollY, sh: (document.scrollingElement || document.body || {}).scrollHeight || 0, dpr: devicePixelRatio };
  };
  // 보이는 글(그림자 안쪽까지)
  eye.text = (max) => {
    let t = document.body ? document.body.innerText : "";
    for (const r of roots(document)) if (r !== document) t += "\n" + [...r.children].map((c) => c.innerText || "").join("\n");
    return t.replace(/[ \t ]+/g, " ").replace(/\s*\n\s*\n\s*/g, "\n").trim().slice(0, max);
  };
  const deep = (x, y) => { let e = document.elementFromPoint(x, y); while (e && e.shadowRoot) { const i = e.shadowRoot.elementFromPoint(x, y); if (!i || i === e) break; e = i; } return e; };
  const holds = (a, b) => { for (let e = b; e; e = up(e)) if (e === a) return true; return false; };
  // 그 요소를 보이는 자리로 옮기고 누를 점을 고른다. 다른 것이 덮고 있으면 cover
  eye.spot = async (i) => {
    const e = eye.els[i];
    if (!e || !e.isConnected) return { gone: 1 };
    e.scrollIntoView({ block: "center", inline: "center", behavior: "instant" });
    let b = e.getBoundingClientRect();
    for (let k = 0; k < 12; k++) { await new Promise((r) => setTimeout(r, 40)); const c = e.getBoundingClientRect(); if (Math.abs(c.x - b.x) + Math.abs(c.y - b.y) < 1) { b = c; break; } b = c; }      // 움직임이 멎을 때까지
    const pts = [[.5, .5], [.25, .5], [.75, .5], [.5, .25], [.5, .75], [.1, .1], [.9, .9]].map(([p, q]) => [b.x + b.width * p, b.y + b.height * q]).filter(([x, y]) => x >= 0 && y >= 0 && x < innerWidth && y < innerHeight);
    const hit = pts.find(([x, y]) => { const t = deep(x, y); return t && (holds(e, t) || holds(t, e) && t.tagName === "LABEL"); });
    const at = hit || pts[0] || [b.x + b.width / 2, b.y + b.height / 2], c = !hit && pts.length ? deep(...pts[0]) : null;
    return { x: at[0], y: at[1], cover: c ? tidy(c.innerText || c.className || c.tagName, 60) || c.tagName : pts.length ? "" : "창 밖", off: !!e.disabled, n: name(e), k: kind(e), u: e.href || "", drag: !!e.closest("[draggable=true],a[href],img") };
  };
  eye.at = (x, y) => { let e = deep(x, y); if (!e) return {}; const f = e.tagName === "IFRAME" || e.tagName === "FRAME"; const c = e.closest(PICK) || e; return { frame: f, n: name(c), k: kind(c), u: c.href || "", tag: c.tagName }; };
  eye.press = (i) => { eye.els[i].click(); return 1; };
  eye.focus = (i) => { const e = eye.els[i]; e.focus({ preventScroll: true }); const a = e.getRootNode().activeElement; return a === e || holds(a, e) || holds(e, a); };
  eye.sel = (i) => { const e = eye.els[i]; e.focus({ preventScroll: true }); if (e.select && !/^(checkbox|radio|file|range|color|date|time|month|week|number|email|datetime-local)$/.test(e.type)) e.select(); else if (e.select) { try { e.select(); } catch (x) { /* 못 고르는 칸 */ } } else if (e.isContentEditable) { const r = document.createRange(); r.selectNodeContents(e); const s = getSelection(); s.removeAllRanges(); s.addRange(r); } return 1; };
  eye.val = (i) => { const e = eye.els[i]; return e.value !== undefined && !e.isContentEditable ? String(e.value) : e.innerText; };
  // 자판으로 안 들어가는 칸(날짜·막대·잠긴 틀): 값을 놓고 바뀌었다고 알린다
  eye.put = (i, v) => { const e = eye.els[i]; if (e.isContentEditable) e.textContent = v; else { const p = Object.getOwnPropertyDescriptor(e.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype, "value"); p.set.call(e, v); } for (const t of ["input", "change"]) e.dispatchEvent(new Event(t, { bubbles: true, composed: true })); return eye.val(i); };
  eye.choose = (i, v) => {
    const e = eye.els[i];
    if (e.tagName !== "SELECT") return { custom: 1 };
    const w = tidy(v).toLowerCase(), os = [...e.options], o = os.find((x) => tidy(x.text).toLowerCase() === w || x.value === v) || os.find((x) => tidy(x.text).toLowerCase().includes(w));
    if (!o) return { no: os.slice(0, 40).map((x) => tidy(x.text, 40)) };
    if (e.multiple) o.selected = true; else e.value = o.value;
    if (!o.selected) o.selected = true;
    for (const t of ["input", "change"]) e.dispatchEvent(new Event(t, { bubbles: true }));
    return { ok: tidy(o.text) };
  };
  // 바뀌었는지 견주는 표
  eye.mark = () => { see(); let v = 0; for (const r of roots(document)) for (const e of r.querySelectorAll("input,textarea,select,details,dialog,video,audio")) { const s = String(e.type === "checkbox" || e.type === "radio" ? e.checked : e.value ?? e.open ?? e.paused); for (let i = 0; i < s.length; i++) v = (v * 31 + s.charCodeAt(i)) | 0; } const a = document.activeElement; return [eye.moved, location.href, Math.round(scrollX), Math.round(scrollY), v, a ? a.tagName + "|" + (a.id || a.name || "") : ""].join("\u0001"); };
  // 사람인지 묻는 자리가 이 화면에 떠 있나
  eye.human = () => {
    const big = (e, w, h) => { const b = shown(e); return b && b.width >= w && b.height >= h && b.bottom > 0 && b.right > 0 && b.top < innerHeight + scrollY + 4000 ? { x: b.x, y: b.y, w: b.width, h: b.height } : null; };
    for (const r of roots(document)) for (const f of r.querySelectorAll("iframe")) {
      const s = f.src || "", t = f.title || "";
      const pop = /recaptcha\/(api2|enterprise)\/bframe|hcaptcha\.com.*frame=challenge|arkoselabs|funcaptcha|captcha-delivery\.com|geetest/i.test(s);
      const box = /recaptcha\/(api2|enterprise)\/anchor/i.test(s) && !/size=invisible/.test(s) || /hcaptcha\.com.*frame=checkbox(?!-invisible)/i.test(s) || /challenges\.cloudflare\.com/i.test(s) || /human verification|보안 확인|사람 확인/i.test(t);
      const b = pop ? big(f, 200, 150) : box ? big(f, 120, 40) : null;
      if (!b) continue;
      if (box && !pop) {      // 이미 풀린 네모 칸은 답이 적혀 있다
        const a = f.closest("form,div,body") || document, v = [...(a.querySelectorAll("[name=g-recaptcha-response],[name=h-captcha-response],[name=cf-turnstile-response]").length ? a : document).querySelectorAll("[name=g-recaptcha-response],[name=h-captcha-response],[name=cf-turnstile-response]")];
        if (v.length && v.some((x) => x.value)) continue;
      }
      return b;
    }
    const w = /사람인지 확인|로봇이 아닙니다|로봇이 아님을|자동\s*입력\s*방지|보안\s*문자를?\s*입력|verify (that )?you('re| are) (a )?human|i'?m not a robot|are you a robot|press (&|and) hold|checking (if the site connection|your browser)/i;
    for (const r of roots(document)) for (const e of r.querySelectorAll("h1,h2,h3,p,label,span,div,button,legend")) {
      if (e.children.length > 3 || !w.test(e.textContent || "") || (e.textContent || "").length > 200 || !shown(e)) continue;
      // 그 말 바로 곁에 누르거나 적는 자리가 있을 때만(글에 그 말이 나올 뿐이면 아니다)
      let c = e; for (let i = 0; i < 4 && c && !/^(BODY|HTML|MAIN|ARTICLE)$/.test(c.tagName) && (c.textContent || "").length < 400; i++, c = up(c)) if (c.querySelector && c.querySelector("img,canvas,input,button,svg,iframe") || c.tagName === "BUTTON") { 
        const g = document.createRange(); g.selectNodeContents(c);      // 넓은 줄 전체가 아니라 글과 누를 자리만
        const b = big(c.tagName === "BUTTON" ? c : { getBoundingClientRect: () => g.getBoundingClientRect(), matches: () => false, src: c }, 60, 24); if (b) return b; }
    }
    return null;
  };
  see();
})()
