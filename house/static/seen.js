// 대화 안에서 보기: 읽는 쪽 · 보는 때, 차선우가 일하는 크롬의 작은 화면, 사람이 한 번 눌러 줄 자리, 답 속의 시각과 쪽 번호.
import { icon } from './icons.js';
import { esc } from './md.js';
import { el, api, arr, here, small, toast, kindOf, nameOf, say } from './ui.js';
const J = new Map(), LIVE = /^(run|wait)$/, enc = encodeURIComponent, webs = /^browser_/;
let conv = '', page = null, lent = new Set();
const mmss = s => { s = Math.max(0, Math.round(s)); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60); return (h ? h + ':' + String(m).padStart(2, '0') : m) + ':' + String(s % 60).padStart(2, '0'); };
const at = a => !a || !a.total ? '' : a.unit === '초' ? `${mmss(a.n)} / ${mmss(a.total)}` : `${a.n}${a.unit || ''} / ${a.total}${a.unit || ''}`;

/* 도구 줄 아래의 진행 */
function step(r, t) {
  if (/^(watch|read_doc|see)$/.test(t.name)) {
    if (!t.look && t.state === 'start') { const j = [...J.values()].filter(x => LIVE.test(x.state) && !lent.has(x.id)).pop(); if (j) { t.look = j.id; lent.add(j.id); } }
    const j = t.look && J.get(+t.look); let b = r.querySelector(':scope>.see'); if (!j) { if (t.look && t.state !== 'start' && !t._asked) { t._asked = true; api('/api/see/' + t.look).then(x => { J.set(+x.id, x); step(r, t); }).catch(() => {}); } if (b) b.remove(); return; }
    if (!b) { b = el('<div class="see"></div>'); r.append(b); b.onclick = e => act(e, +t.look); }
    const live = LIVE.test(j.state), p = j.at && j.at.total ? Math.min(100, j.at.n / j.at.total * 100) : 0, key = [j.state, j.note, at(j.at), !!j.need].join('|'); if (b._k === key) return; b._k = key; b.dataset.st = j.state;
    if (live) { if (!b.querySelector('u')) b.innerHTML = '<u></u><span></span><button class="ib" data-a="stop" aria-label="보기 멈춤">' + icon('stop') + '</button>'; b.querySelector('u').style.setProperty('--p', p + '%'); b.querySelector('span').innerHTML = `<b>${esc(at(j.at))}</b>${esc(j.note || '')}`; }
    else if (j.need) b.innerHTML = `<span>${esc(j.need.do || j.note)}</span><button class="solid" data-a="need">${esc(j.need.label || '크롬에서 열기')}</button><button class="ghost" data-a="again">이어 보기</button>`;
    else if (j.state === 'done') b.innerHTML = `<button class="ghost" data-a="open">${icon(j.kind === 'doc' ? 'book' : 'eye')}본 것 펼치기</button>`;
    else b.innerHTML = `<span>${esc(j.error || j.note || '여기서 멈췄습니다')}</span><button class="ghost" data-a="again">이어 보기</button>`;
  } else if (webs.test(t.name)) peek(r, t);
}
async function act(e, id) {
  const b = e.target.closest('[data-a]'); if (!b) return; const a = b.dataset.a, j = J.get(id);
  try { if (a === 'open') return openSeen(id); if (a === 'need') { const w = open(j.need.url, '_blank', 'noopener'); return w; } b.disabled = true; await api(`/api/see/${id}/${a}`, 'POST', {}); } catch (x) { toast(x.message); b.disabled = false; }
}
function news(d) {
  const j = d.job; if (j) { const o = J.get(j.id) || {}; J.set(j.id, { ...o, ...j, cuts: arr(j.cuts).length ? j.cuts : o.cuts, text: j.text || o.text }); dispatchEvent(new CustomEvent('house:seenpaint')); if (dlg && dlg.open && dlg._id === j.id && j.state === 'done') openSeen(j.id); }
}
addEventListener('house:see', e => news(e.detail));

/* 전용 크롬의 작은 화면 */
let clock = 0;
function peek(r, t) {
  let b = r.querySelector(':scope>.peek'); const mine = page && page.conv === conv && t.state === 'start';
  if (!mine) { if (b) b.remove(); return; }
  if (!b) { document.querySelectorAll('.peek').forEach(x => x.remove()); b = el('<button class="peek" aria-label="크롬 화면 크게 보기"><span class="pk-bar"><i></i><i></i><i></i><b></b></span><img alt=""></button>'); b.onclick = () => bigPeek(); r.append(b); }
  b.querySelector('b').textContent = host(page.url) || page.title || ''; const im = b.querySelector('img'), u = here(page.shot); if (u && im._u !== page.n) { im._u = page.n; im.src = u + (u.includes('?') ? '&' : '?') + 'n=' + page.n; }
  tickOn();
}
const host = u => { try { return new URL(u).host.replace(/^www\./, ''); } catch (e) { return ''; } };
function tickOn() { if (clock) return; clock = setInterval(() => { const b = document.querySelector('.peek'); if (!b && !(pd && pd.open)) { clearInterval(clock); clock = 0; return; } if (document.hidden || !page) return; page.n++; [b && b.querySelector('img'), pd && pd.open && pd.querySelector('img')].filter(Boolean).forEach(i => { if (i._busy) return; i._busy = true; const k = new Image(), u = here(page.shot); k.onload = () => { i.src = k.src; i._busy = false; }; k.onerror = () => { i._busy = false; }; k.src = u + (u.includes('?') ? '&' : '?') + 'n=' + page.n; }); }, 1200); }
let pd = null;
function bigPeek() { if (!pd) { pd = el(`<dialog id="peekBig" aria-label="크롬 화면"><header><b></b><button class="ib" aria-label="닫기">${icon('close')}</button></header><img alt="지금 크롬 화면"></dialog>`); document.body.append(pd); pd.onclick = e => { if (e.target === pd || e.target.closest('.ib')) pd.close(); }; } pd.querySelector('b').textContent = page.title || host(page.url); pd.querySelector('img').src = here(page.shot) + '?n=' + page.n; pd.showModal(); tickOn(); }

/* 사람인지 묻는 자리: 그 부분이 크게 뜨고, 누르신 자리가 그 창으로 그대로 간다 */
let H = new Map(), hd = null, now = null, timer = 0, laid = 0;
function human(h) {
  if (!h) return; if (h.done) { H.delete(h.id); if (now === h.id) { now = null; hd && hd.close(); say('고맙습니다. 이어서 하겠습니다'); toast('고맙습니다. 이어서 하겠습니다'); } bell(); return; }
  const had = H.has(h.id); H.set(h.id, h); bell(); if (now === h.id) return ratio(); if (!had && (String(h.conv) === conv || !conv)) show(h.id);
}
function bell() { const b = document.getElementById('ask1') || el(`<button id="ask1" class="ghost">${icon('zoom')}<span>한 번만 눌러 주세요</span></button>`); if (!H.size) { b.remove(); return; } b.onclick = () => show([...H.keys()].pop()); if (!b.isConnected) document.getElementById('brainBtn').before(b); }
const ratio = () => { const h = H.get(now), i = hd.querySelector('.hm-pic'); if (h) { i.style.aspectRatio = `${h.w} / ${h.h}`; i.style.setProperty('--w', h.w); i.style.setProperty('--ar', h.w / h.h); hd.querySelector('small').textContent = h.title || ''; } };
function show(id) {
  if (!hd) {
    hd = el(`<dialog id="human" aria-labelledby="hmT"><header><div><h2 id="hmT">여기 한 번만 눌러 주세요</h2><small></small></div><button class="ib" data-x aria-label="닫기">${icon('close')}</button></header><div class="hm-pic" tabindex="0"><img alt="눌러 주실 자리" draggable="false"></div><form><input class="field" autocomplete="off" aria-label="적을 글" placeholder="적을 글이 있으면 여기에"><button class="ghost">적기</button></form><footer><button class="ghost" data-skip>다 됐습니다</button></footer></dialog>`); document.body.append(hd);
    const P = hd.querySelector('.hm-pic'), pt = e => { const r = P.getBoundingClientRect(); return [Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)), Math.max(0, Math.min(1, (e.clientY - r.top) / r.height))].map(v => +v.toFixed(4)); }; let d = null;
    P.onpointerdown = e => { e.preventDefault(); d = pt(e); P.setPointerCapture(e.pointerId); }; P.onpointercancel = () => { d = null; };
    P.onpointerup = e => { if (!d) return; const u = pt(e), a = d; d = null; const far = Math.hypot((u[0] - a[0]) * P.offsetWidth, (u[1] - a[1]) * P.offsetHeight) > 10, k = el('<i class="tap"></i>'); k.style.left = u[0] * 100 + '%'; k.style.top = u[1] * 100 + '%'; P.append(k); setTimeout(() => k.remove(), 600); send(far ? { x: a[0], y: a[1], x2: u[0], y2: u[1] } : { x: u[0], y: u[1] }); };
    const f = hd.querySelector('form'); f.onsubmit = e => { e.preventDefault(); const i = f.firstElementChild; send(i.value ? { text: i.value } : { key: 'Enter' }); i.value = ''; };
    hd.querySelector('[data-x]').onclick = () => hd.close(); hd.querySelector('[data-skip]').onclick = () => send({ skip: true }); hd.onclose = () => { clearInterval(timer); now = null; };
  }
  now = id; ratio(); if (!hd.open) hd.showModal(); hd.querySelector('.hm-pic').focus({ preventScroll: true }); shot(); clearInterval(timer); timer = setInterval(shot, 900); say('여기 한 번만 눌러 주세요');
}
function shot() { const h = H.get(now); if (!h || document.hidden) return; const k = new Image(), id = now; k.onload = () => { if (id === now) hd.querySelector('img').src = k.src; }; k.src = here(h.shot) + '?n=' + ++laid; }
async function send(b) { try { await api('/api/human/' + now, 'POST', b); setTimeout(shot, 160); } catch (e) { toast(e.message); } }
addEventListener('house:human', e => human(e.detail));

/* 답 속의 시각 · 쪽 번호 */
const T = /(?<![\d:.])(\d{1,2}:)?([0-5]?\d):([0-5]\d)(?![\d:])/g, Pg = /(?<!\d)(\d{1,4})\s?쪽(?!지|수)/g, sec = t => t.split(':').reduce((a, b) => a * 60 + +b, 0);
function refs(node, src) {
  if (!src) return; const rx = src.kind === 'doc' ? Pg : T, w = document.createTreeWalker(node, 4, { acceptNode: n => n.parentElement.closest('a,code,pre,.at-ref') ? 2 : 1 }), hit = []; let n; while ((n = w.nextNode())) if (n.data.match(rx)) hit.push(n);
  hit.forEach(n => { const f = document.createDocumentFragment(); let k = 0; for (const m of n.data.matchAll(rx)) { f.append(n.data.slice(k, m.index)); const b = el(`<button type="button" class="at-ref">${esc(m[0])}</button>`); b.onclick = () => jump(src, src.kind === 'doc' ? +m[1] : sec(m[0])); f.append(b); k = m.index + m[0].length; } f.append(n.data.slice(k)); n.replaceWith(f); });
}
const linkIn = t => (String(t || '').match(/https?:\/\/[^\s<>"')]+/) || [])[0];
function source(u) { // 이 답이 본 것: 바로 앞 말씀에 붙은 파일이나 링크
  if (!u) return null; const f = arr(u.files).find(x => /video|audio/.test(kindOf(x.url, x.kind)) || /\.(pdf|docx?|hwpx?|pptx?|xlsx?|txt|md)$/i.test(x.name || x.url)); if (f) { const k = kindOf(f.url, f.kind); return { kind: /video|audio/.test(k) ? k : 'doc', url: f.url, name: f.name || nameOf(f.url) }; }
  const l = linkIn(u.text); return l ? { kind: 'link', url: l, name: host(l) } : null;
}
function jump(src, n) { if (src.kind === 'doc') return openPage(src, n); const id = [...J.values()].filter(j => j.state === 'done' && (j.title === src.name || src.kind === 'link')).pop(); openSeen(id && id.id, src, n); }
let dlg = null;
async function openSeen(id, src, to) {
  let j = id && J.get(id); if (id) try { j = await api('/api/see/' + id); J.set(id, j); } catch (e) { if (!src) return toast(e.message); }
  if (!dlg) { dlg = el('<dialog id="seen" aria-label="본 것"></dialog>'); document.body.append(dlg); dlg.onclose = () => dlg.replaceChildren(); dlg.onclick = e => { if (e.target === dlg) dlg.close(); }; } dlg._id = id;
  const film = src && /video|audio/.test(src.kind) ? here(src.url) : '', cuts = arr(j && j.cuts), says = arr(j && j.says), link = src && src.kind === 'link' ? src.url : '';
  dlg.innerHTML = `<header><h2>${esc((j && j.title) || (src && src.name) || '')}</h2>${link ? '<a class="ghost" target="_blank" rel="noopener">원본에서 열기</a>' : ''}<button class="ib" data-x aria-label="닫기">${icon('close')}</button></header>${film ? `<${src.kind} src="${esc(film)}" controls playsinline></${src.kind}>` : cuts.some(c => here(c.pic)) ? '<img class="sn-now" alt="">' : ''}${cuts.length ? `<div class="sn-cuts">${cuts.map((c, i) => `<button data-c="${i}"${here(c.pic) ? '' : ' class="np"'}>${here(c.pic) ? `<img src="${esc(small(c.pic, 320))}" alt="" loading="lazy">` : ''}<b>${mmss(c.start)}</b></button>`).join('')}</div>` : ''}<div class="sn-t"></div>`;
  const m = dlg.querySelector('video,audio'), now1 = dlg.querySelector('.sn-now'), tx = dlg.querySelector('.sn-t'), a = dlg.querySelector('header a');
  const go = s => { if (m) { const f = () => { m.currentTime = s; m.play().catch(() => {}); }; m.readyState ? f() : m.addEventListener('loadedmetadata', f, { once: true }); } if (a) a.href = goTo(link, s); let k = cuts.findLastIndex(c => c.start <= s + .05); if (k < 0 && cuts.length) k = 0; const c = cuts[k]; if (c) { dlg.querySelectorAll('[data-c]').forEach((b, i) => { b.setAttribute('aria-current', i === k); if (i === k) b.scrollIntoView({ block: 'nearest', inline: 'center' }); }); if (now1 && here(c.pic)) now1.src = c.pic; const d = [c.shot, c.camera, c.light, c.color].filter(Boolean).join(' · '); tx.innerHTML = `<p class="sn-c"><b>${mmss(c.start)} ~ ${mmss(c.end)}</b> ${esc(d)}</p>${c.what ? `<p>${esc(c.what)}</p>` : ''}${c.say || c.words ? `<blockquote>${esc(c.say || c.words)}</blockquote>` : ''}`; } else if (says.length) tx.innerHTML = says.map(x => { const [s0, , t0] = Array.isArray(x) ? x : [x.start, x.end, x.text]; return `<p><b>${mmss(s0)}</b> ${esc(t0 || '')}</p>`; }).join(''); else if (j && j.text) tx.innerHTML = `<pre>${esc(j.text)}</pre>`; };
  dlg.querySelectorAll('[data-c]').forEach(b => { b.onclick = () => go(cuts[+b.dataset.c].start); }); dlg.querySelector('[data-x]').onclick = () => dlg.close(); if (!dlg.open) dlg.showModal(); go(to || 0); if (m && to == null) m.pause();
}
let pg = null;
async function openPage(src, n) {
  if (!pg) { pg = el('<dialog id="docPage" aria-label="문서"></dialog>'); document.body.append(pg); pg.onclick = e => { if (e.target === pg) pg.close(); }; pg.onkeydown = e => { if (e.key === 'ArrowLeft') pg._go(-1); if (e.key === 'ArrowRight') pg._go(1); }; }
  let r; try { r = await api(`/api/see/page?file=${enc(nameOf(src.url))}&n=${n}`); } catch (e) { toast(e.message); return; }
  pg.innerHTML = `<header><h2>${esc(src.name)}</h2><button class="ib" data-g="-1" aria-label="앞 쪽"${r.n <= 1 ? ' disabled' : ''}>${icon('left')}</button><b>${r.n}${r.total ? ` / ${r.total}` : ''}</b><button class="ib" data-g="1" aria-label="다음 쪽"${r.total && r.n >= r.total ? ' disabled' : ''}>${icon('right')}</button><a class="ib" href="${esc(here(src.url))}" download="${esc(src.name)}" aria-label="내려받기">${icon('save')}</a><button class="ib" data-x aria-label="닫기">${icon('close')}</button></header><div class="dp">${here(r.pic) ? `<img src="${esc(here(r.pic))}" alt="${r.n}쪽">` : `<pre>${esc(r.text || '')}</pre>`}</div>`;
  pg._go = d => { const m = r.n + d; if (m >= 1 && (!r.total || m <= r.total)) openPage(src, m); }; pg.querySelectorAll('[data-g]').forEach(b => { b.onclick = () => pg._go(+b.dataset.g); }); pg.querySelector('[data-x]').onclick = () => pg.close(); if (!pg.open) pg.showModal();
}
const goTo = (u, s) => { try { const x = new URL(u); if (/youtu\.?be/.test(x.host)) { const id = x.host === 'youtu.be' ? x.pathname.slice(1) : x.searchParams.get('v') || (x.pathname.match(/shorts\/([\w-]+)/) || [])[1]; if (id) return `https://www.youtube.com/watch?v=${enc(id)}&t=${Math.round(s)}s`; } } catch (e) {} return u; };

export const Seen = {
  step, refs, source, human, room(id) { conv = String(id || ''); page = null; const h = [...H.values()].find(x => String(x.conv) === conv); if (h && now !== h.id) show(h.id); },
  page(d) { page = { n: 1, ...page, ...d, conv }; if (d.done) page = null; }, async start(st) { H.clear(); arr(st && st.human).forEach(human); try { arr(await api('/api/see/jobs')).forEach(j => J.set(j.id, j)); } catch (e) {} }
};
