// 대화 화면과 집의 뼈대.
import { icon } from './icons.js';
import { doing, doingOf, span } from './doing.js';
import { blocks, esc } from './md.js';
import { $, el, api, arr, small, creditCard, menu, closeMenu, toast, say, clip, kindOf, nameOf, upload, size, icons, coarse, phone } from './ui.js';
import { Store } from './store.js';
import { Decor } from './decor.js';
import { Meet } from './meet.js';
import { Teach } from './teach.js';
import { Studio } from './studio.js';
import { Bench } from './bench.js';
import { Archive } from './archive.js';
import { Books } from './books.js';
import { Seen } from './seen.js';

const S = { state: null, convs: [], gone: new Set(), id: null, busy: false, files: [], queue: null, drafts: new Map(), view: 'chat' };
const app = $('app'), stage = $('stage'), scroll = $('scroll'), thread = $('thread'), text = $('text');
icons();
houseLook.paint();

/* 문 ------------------------------------------------------------------ */
let making = false;
function gate(make) {
  making = make; closeStream(); Store.stop();
  document.querySelectorAll('dialog[open]').forEach(d => d.close());
  app.hidden = true; $('gate').hidden = false; Meet.close(); frame();
  $('pwLabel').textContent = make ? '새 비밀번호' : '비밀번호';
  $('gateGo').textContent = make ? '정하고 들어가기' : '들어가기';
  $('pw').autocomplete = make ? 'new-password' : 'current-password';
  $('pw').value = ''; $('gateErr').textContent = '';
  if (!coarse.matches) $('pw').focus();
}
$('gateForm').onsubmit = async e => {
  e.preventDefault(); const password = $('pw').value, go = $('gateGo');
  if (!password) { $('gateErr').textContent = '비밀번호를 적어 주세요.'; $('pw').focus(); return; }
  go.disabled = true; $('gateErr').textContent = '';
  try {
    await api(making ? '/api/setup' : '/api/login', 'POST', { password }, { open: true });
    await boot();
  } catch (x) { $('gateErr').textContent = x.code === 401 ? '비밀번호가 다릅니다. 다시 적어 주세요.' : x.message; $('pw').select(); }
  go.disabled = false;
};
$('pwEye').onclick = () => { const on = $('pw').type === 'password'; $('pw').type = on ? 'text' : 'password'; $('pwEye').setAttribute('aria-pressed', on); $('pw').focus(); };
addEventListener('house:out', () => { if ($('gate').hidden) gate(false); });

async function boot() {
  let st;
  try { st = await api('/api/state', 'GET', undefined, { open: true }); }
  catch (e) { if (e.code === 401) return gate(false); setTimeout(boot, 1500); return; }
  S.state = st; if (st.hello && st.hello.call_me) { try { localStorage.setItem('house.call', st.hello.call_me); } catch (e) {} houseLook.paint(); }
  if (!st.login) return gate(!st.setup);
  $('gate').hidden = true; app.hidden = false;
  paintBrain(); paintPace(); Store.start(); await Decor.load(); frame(); Seen.start(st);
  await loadConvs(); route(); Meet.maybe();
}
function paintBrain() {
  const b = (S.state && S.state.brain) || {}; $('brainBtn').hidden = !b.name;
  const now = pairOf().find(x => x.name === b.name); $('brainBtn').lastElementChild.textContent = now ? now.label : b.name || ''; $('brainBtn').title = b.name || ''; $('brainBtn').classList.toggle('off', b.ok === false);
}

// 두뇌 둘을 오간다: 깊게(천천히 깊이) · 빠르게. 옆에는 잰 속도.
function pairOf() {
  const b = (S.state && S.state.brain) || {}, sp = b.speeds || {}; let p = arr(b.pair).map(x => typeof x === 'string' ? x : x.name);
  if (p.length < 2) { const k = Object.keys(sp).sort((x, y) => (sp[x].tps || 0) - (sp[y].tps || 0)); p = k.length >= 2 ? [k[0], k[k.length - 1]] : []; }
  return p.slice(0, 2).map((name, i) => ({ name, label: i ? '빠르게' : '깊게', speed: sp[name] }));
}
const cps = s => s && (s.chars || s.tps) ? `초당 ${Math.round(s.chars || s.tps * 1.3)}자` : '';
function flipMenu(e) {
  const at = $('brainBtn'), b = (S.state && S.state.brain) || {}, p = pairOf(); if (!p.length) return settings();
  menu(at, [...p.map(x => [x.name === b.name ? 'check' : 'brain', [x.label, cps(x.speed)].filter(Boolean).join(' · '), async () => {
    if (x.name === b.name) return; at.classList.add('turning');
    try { await api('/api/settings', 'PUT', p.some(y => y.name === b.name) ? { flip: true } : { brain: x.name }); S.state = await api('/api/state'); } catch (err) { toast(err.message); } at.classList.remove('turning'); paintBrain();
  }]), ['gear', '두뇌 더 보기', settings]]);
}

// 그림과 영상의 갈래. 말씀에 「빨리 · 실사로 · 최고 화질로」 가 있으면 그 말씀이 먼저다.
const PACE = [['fast', '빠르게', '시안용, 가장 빠름'], ['real', '실사', '보통 때'], ['best', '최고로', '오래 걸려도 공들여']];
const paceNow = () => PACE.find(x => x[0] === (S.state || {}).draw_pace) || PACE[1];
const paintPace = () => { $('pace').lastElementChild.textContent = paceNow()[1]; };
$('pace').onclick = () => menu($('pace'), PACE.map(([k, t, d]) => [k === paceNow()[0] ? 'check' : 'image', `${t} · ${d}`, async () => { try { await api('/api/settings', 'PUT', { draw_pace: k }); S.state.draw_pace = k; paintPace(); } catch (e) { toast(e.message); } }]));

/* 길: #/ · #/c/번호 · #/store · #/shelf · #/look ------------------------- */
const ROOMS = { teach: Teach, studio: Studio, bench: Bench, archive: Archive, books: Books };
const TITLES = { store: '창고', shelf: '내 모델', look: '인테리어', teach: '가르치기', studio: '사진관', bench: '작업대', archive: '보관함', books: '긴 글' };
// 배경 그림은 언제나 방 한가운데에 맞춘다.
const frame = () => { const r = app.hidden || !stage.offsetWidth ? null : stage.getBoundingClientRect(), d = document.documentElement.style; d.setProperty('--bl', r ? r.left + 'px' : '0px'); d.setProperty('--br', r ? Math.max(0, innerWidth - r.right) + 'px' : '0px'); houseLook.measure(); };
new ResizeObserver(frame).observe(stage);
function route() {
  if (app.hidden) return;
  const h = location.hash, m = h.match(/^#\/c\/(.+)$/), v = (h.match(/^#\/(studio|bench|archive|books|store|shelf|look|teach)/) || [])[1];
  app.classList.remove('drawer'); closeMenu(); if (v !== 'bench') Bench.close(); if (v !== 'books') Books.close();
  document.querySelectorAll('[data-go]').forEach(a => { const on = a.dataset.go === v; a.classList.toggle('on', on); on ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'); });
  Decor.show(v === 'look');
  if (v === 'look') { S.view = 'chat'; stage.dataset.view = 'chat'; if (!S.id) openConv(null); paintTitle(); }
  else if (v) { stage.dataset.view = S.view = v; $('title').textContent = TITLES[v]; if (ROOMS[v]) { Store.open(''); ROOMS[v].open(); } else Store.open(v); paintRooms(); }
  else { stage.dataset.view = S.view = 'chat'; openConv(m ? decodeURIComponent(m[1]) : null); }
  houseLook.room(v && v !== 'look' ? v : ''); stage.style.setProperty('--sc', 0); setTimeout(houseLook.measure, 350);
}
// 방 이름이 놓인 위쪽은 사진이 보이고, 내리면 글이 읽히게 덮인다.
document.querySelectorAll('.page').forEach(n => n.addEventListener('scroll', () => stage.style.setProperty('--sc', Math.min(1, n.scrollTop / 90).toFixed(2)), { passive: true }));
addEventListener('hashchange', route);
const go = h => { if (location.hash === h || (h === '#/' && !location.hash)) route(); else location.hash = h; };

/* 대화방 --------------------------------------------------------------- */
const when = x => { if (!x) return 0; if (typeof x === 'number') return x < 1e12 ? x * 1000 : x; const n = Date.parse(x); return Number.isNaN(n) ? (+x < 1e12 ? +x * 1000 : +x) || 0 : n; };
async function loadConvs() { try { S.convs = arr(await api('/api/convs')).map(c => ({ ...c, id: String(c.id) })); } catch (e) { return; } paintRooms(); }
function paintRooms() {
  const q = $('find').value.trim().toLowerCase(), box = $('rooms'); if (box.querySelector('input')) return;
  const list = S.convs.filter(c => !S.gone.has(c.id) && (!q || (c.title || '새 대화').toLowerCase().includes(q))).sort((a, b) => when(b.updated) - when(a.updated));
  const day = new Date(); day.setHours(0, 0, 0, 0); const d0 = +day, D = 864e5; let last = ''; const f = document.createDocumentFragment();
  for (const c of list) {
    const t = when(c.updated), g = t >= d0 || !t ? '오늘' : t >= d0 - D ? '어제' : t >= d0 - 7 * D ? '지난 7일' : '그 전';
    if (g !== last) { f.append(el(`<h3>${last = g}</h3>`)); }
    const r = el(`<div class="room"><a href="#/c/${encodeURIComponent(c.id)}">${esc(c.title || '새 대화')}</a><button class="ib" aria-label="더 보기" aria-haspopup="menu" aria-expanded="false">${icon('more')}</button></div>`);
    if (c.id === S.id && S.view === 'chat') { r.classList.add('on'); r.firstChild.setAttribute('aria-current', 'page'); }
    r.lastChild.onclick = e => menu(e.currentTarget, [['pen', '이름 바꾸기', () => rename(c, r)], ['bin', '지우기', () => dropConv(c)]]);
    f.append(r);
  }
  if (!list.length && q) f.append(el('<p class="none">그런 건 안 보입니다</p>'));
  box.replaceChildren(f);
}
$('find').oninput = paintRooms;
function rename(c, row) {
  const i = el('<input aria-label="대화 이름" maxlength="80">'); i.value = c.title || ''; row.replaceChildren(i); i.focus(); i.select();
  let done = false;
  const end = async keep => {
    if (done) return; done = true; const t = i.value.trim(), old = c.title; i.remove();
    if (keep && t && t !== old) { c.title = t; paintRooms(); paintTitle(); try { await api('/api/convs/' + encodeURIComponent(c.id), 'PATCH', { title: t }); } catch (e) { c.title = old; toast(e.message); } }
    paintRooms(); paintTitle();
  };
  i.onkeydown = e => { if (e.isComposing || e.keyCode === 229) return; if (e.key === 'Enter') { e.preventDefault(); end(true); } else if (e.key === 'Escape') { e.stopPropagation(); end(false); } };
  i.onblur = () => end(true);
}
function dropConv(c) {
  S.gone.add(c.id); const was = S.id === c.id; if (was) go('#/'); paintRooms();
  toast(`「${c.title || '새 대화'}」 지웠습니다`, {
    undo: () => { S.gone.delete(c.id); paintRooms(); if (was) go('#/c/' + encodeURIComponent(c.id)); },
    after: async last => { try { await api('/api/convs/' + encodeURIComponent(c.id), 'DELETE', undefined, { keepalive: last }); S.convs = S.convs.filter(x => x.id !== c.id); } catch (e) { S.gone.delete(c.id); paintRooms(); toast(e.message); } }
  });
}
function paintTitle() { const c = S.convs.find(x => x.id === S.id); if (S.view === 'chat') $('title').textContent = S.id ? (c && c.title) || '새 대화' : ''; }

/* 대화 글 -------------------------------------------------------------- */
// 글은 V(보이는 것) 하나마다 틀 하나. 길면 끝의 60개만 걸고 위로 올릴 때 더 건다.
const CHUNK = 60; let V = [], first = 0, stream = null, tries = 0, run = null, turn = 0, syncing = null, early = [];

function normal(list) {
  const out = [];
  for (const m of arr(list)) {
    if (m.role === 'tool') {   // 도구 글은 바로 앞 답 안의 줄로 넣는다
      let p = out[out.length - 1]; if (!p || p.role !== 'assistant') { p = { id: 't' + m.id, role: 'assistant', text: '', tools: [] }; out.push(p); }
      const ts = arr(m.tools).length ? arr(m.tools) : [{ name: m.name || '도구', label: m.label || m.name || '도구', state: 'done', summary: m.text, media: arr(m.files).map(f => f.url) }];
      ts.forEach(t => { if (!p.tools.some(x => x.name === t.name && x.summary === t.summary)) p.tools.push(t); });
    } else out.push({ ...m, tools: arr(m.tools).map(t => ({ ...t })), files: arr(m.files) });
  }
  return out;
}

function openConv(id) {
  if (id === S.id && (id || V.length === 0) && stage.dataset.ready) { paintRooms(); return; }
  stage.dataset.ready = '1';
  S.drafts.set(S.id || '', text.value); closeStream();
  Seen.room(id); S.id = id; V = []; first = 0; thread.replaceChildren(); setBusy(false); setQueue(null); stick = true;
  text.value = S.drafts.get(id || '') || ''; grow(); goState();
  stage.classList.toggle('empty', !id); $('toEnd').hidden = true;
  paintRooms(); paintTitle();
  if (id) connect(); else if (!coarse.matches && !location.hash.startsWith('#/look')) text.focus();
}

/* 흐름 */
function closeStream() { turn++; if (stream) stream.close(); stream = null; clearTimeout(closeStream.t); line(''); early = []; syncing = null; }
const line = t => { $('line').textContent = t; };
// 먼저 지금까지의 글을 받고, 그 번호(seq) 뒤부터 흐름을 잇는다. 그래서 빠지거나 겹치는 토막이 없다.
let seq = 0;
async function connect() {
  const my = ++turn, id = S.id; if (stream) stream.close(); stream = null; clearTimeout(closeStream.t);
  const live = () => my === turn && S.id === id;
  const retry = () => { if (!live()) return; const wait = Math.min(8000, 400 * 2 ** tries++); if (tries > 1) line('다시 잇는 중'); clearTimeout(closeStream.t); closeStream.t = setTimeout(() => live() && connect(), wait); };
  if (!await sync()) { retry(); return; }
  if (!live()) return;
  return new Promise(ready => {
    const es = stream = new EventSource(`/api/convs/${encodeURIComponent(id)}/events?after=${seq}`);
    es.onopen = () => { beat = Date.now(); if (live()) { tries = 0; line(''); ready(); } }; es.addEventListener('ping', () => { beat = Date.now(); });
    es.onerror = e => { if (e.data !== undefined) return; es.close(); retry(); };
    for (const k of ['text', 'think', 'tool', 'progress', 'note', 'credit', 'done', 'title', 'error', 'page', 'human'])
      es.addEventListener(k, e => { if (e.data === undefined || !live()) return; beat = Date.now(); const n = +e.lastEventId || 0; if (n && n <= seq) return; let d = {}; try { d = JSON.parse(e.data); } catch (x) {} if (syncing) early.push([k, d, n]); else { if (n) seq = n; event(k, d); } });
  });
}
addEventListener('online', () => { if (S.id && !app.hidden) connect(); });
let hiddenAt = 0;
document.addEventListener('visibilitychange', () => { if (document.hidden) hiddenAt = Date.now(); else if (S.id && !app.hidden && Date.now() - hiddenAt > 25000) connect(); });

async function sync() {
  if (syncing) return syncing; const id = S.id, my = turn; let good = true;
  syncing = (async () => {
    let c; try { c = await api('/api/convs/' + encodeURIComponent(id)); }
    catch (e) { if (e.code === 404 && my === turn) { syncing = null; history.replaceState(null, '', '#/'); route(); } good = e.code === 404; return; }
    if (my !== turn) return; seq = Math.max(+c.seq || 0, c.seq == null ? seq : 0);
    const list = normal(c.messages), old = new Map(V.map(v => [v.m.id, v])), nv = [];
    for (const m of list) {
      const v = old.get(m.id);
      if (v) { const had = v.m.tools || []; m.tools.forEach((t, i) => { const h = had[i]; if (h && h.name === t.name && t.at == null) t.at = h.at; }); v.m = m; old.delete(m.id); nv.push(v); }
      else nv.push(make(m));
    }
    for (const v of old.values()) if (v.temp || (v.note && !v.old) || (v.credit && !list.length)) nv.push(v); else if (v.el) v.el.remove();
    const cards = [...arr(c.credits), ...arr(c.cards), ...arr(c.credit), ...list.flatMap(m => arr(m.credits))];
    const keep = V.filter(v => v.credit); V = nv.filter(v => !v.credit);
    keep.forEach(v => { const at = V.findIndex(x => x.m.id === v.after); at >= 0 ? V.splice(at + 1, 0, v) : V.push(v); });
    first = Math.max(0, Math.min(first && first < V.length ? first : V.length - CHUNK, V.length - CHUNK));
    lay(); cards.forEach(credit);
    if (c.title) { const x = S.convs.find(k => k.id === id); if (x && x.title !== c.title) { x.title = c.title; paintRooms(); } else if (!x) loadConvs(); paintTitle(); }
    if (c.busy && c.busy_for != null) began = Date.now() - c.busy_for * 1000;
    setBusy(!!c.busy);
    const e = early; early = []; syncing = null; e.forEach(([k, d, n]) => { if (n && n <= seq) return; if (n) seq = n; event(k, d); });
    settle();
  })();
  const p = syncing; try { await p; } finally { if (syncing === p) syncing = null; } return good;
}

function current(id) {
  let v = V.find(x => x.m.id === id && x.m.role === 'assistant');
  if (!v) { v = make({ id, role: 'assistant', text: '', think: '', tools: [], files: [] }); V.push(v); mount(v); }
  return v;
}
function event(k, d) {
  if (k !== 'progress') Promise.resolve().then(pace);
  if (k === 'text' || k === 'think') { const v = current(d.id); v.m[k] = (v.m[k] || '') + (d.delta || ''); v.now = k; setBusy(true); hint = ''; dirty(v); }
  else if (k === 'tool') {
    let v = V.find(x => x.m.id === d.id && x.m.role === 'assistant');
    if (!v) { const l = V[V.length - 1]; v = l && l.m.role === 'assistant' && S.busy && d.message === undefined && !d.id ? l : current(d.id); }
    const ts = v.m.tools || (v.m.tools = []); let t = null;
    if (d.state !== 'start') t = ts.findLast(x => x.name === d.name && x.state === 'start');
    if (t) Object.assign(t, { label: d.label || t.label, state: d.state, summary: d.summary || t.summary, media: arr(d.media), models: arr(d.models), sec: d.sec });
    else ts.push({ name: d.name, label: d.label, state: d.state, summary: d.summary, media: arr(d.media), at: d.at ?? (v.m.text || '').length });
    v.now = 'tool'; if (d.state === 'start') setBusy(true); dirty(v);
  }
  else if (k === 'progress') { const v = V.find(x => x.m.id === d.id), t = v && arr(v.m.tools).findLast(x => x.name === d.name && x.state === 'start'); if (t) { t.summary = d.summary || t.summary; dirty(v); } }
  else if (k === 'note') { setBusy(true); hint = d.text || ''; pace(); }
  else if (k === 'credit') credit(d.card || d);
  else if (k === 'human') { handed = !!d.human; Seen.human(d.human); }
  else if (k === 'page') { Seen.page(d); V.forEach(v => v.now && dirty(v)); }
  else if (k === 'title') loadConvs().then(paintTitle);
  else if (k === 'done') { setBusy(false); V.forEach(v => { if (v.now) { v.now = ''; dirty(v); } }); say('답을 마쳤습니다'); sync().then(() => { loadConvs().then(paintTitle); nextUp(); }); }
  else if (k === 'error') { const v = { m: { id: 'n' + Math.random() }, note: d.text || d.error || '답이 중간에 멈췄습니다' }; V.push(v); mount(v); sync(); }
}

/* 틀 만들기 */
const make = m => ({ m, el: null, parts: new Map(), open: {} });
function build(v) {
  if (v.note) { const n = el(`<div class="msg note" role="alert"><span>${esc(v.note)}</span></div>`), u = V.slice(0, V.indexOf(v)).findLast(x => x.m.role === 'user'); if (u && u.m.text && !arr(u.m.files).length) { const b = el(`<button class="retry">${icon('again')}다시 보내기</button>`); b.onclick = () => { V.splice(V.indexOf(v), 1); n.remove(); post(u.m.text, []); }; n.append(b); } return n; }
  if (v.credit) return card(v);
  if (v.m.role === 'user') return user(v);
  const n = el(`<article class="msg a"><button type="button" class="face by" data-face data-open data-src="${esc(houseLook.face())}" aria-label="크게 보기"><img src="${esc(houseLook.face())}" alt=""></button><div class="body"></div><div class="acts"><button class="ib" aria-label="답 복사">${icon('copy')}</button></div></article>`);
  n.querySelector('.acts button').onclick = async e => { const b = e.currentTarget; if (await clip(runText(v))) { b.innerHTML = icon('check'); setTimeout(() => { b.innerHTML = icon('copy'); }, 1400); } };
  return n;
}
function runText(v) { let i = V.indexOf(v), out = []; while (i >= 0 && V[i].m.role === 'assistant') out.unshift(V[i--].m.text || ''); return out.filter(Boolean).join('\n\n'); }
function mount(v) {
  const i = V.indexOf(v); if (i < first) return;
  if (!v.el) { v.el = build(v); if (v.m.role === 'assistant') fill(v); }
  let nx = null; for (let j = i + 1; j < V.length; j++) if (V[j].el && V[j].el.parentNode === thread) { nx = V[j].el; break; }
  if (v.el.nextSibling !== nx || v.el.parentNode !== thread) thread.insertBefore(v.el, nx);
  stage.classList.toggle('empty', !S.id && !V.length);
}
function lay() {
  const want = new Set(V.slice(first).map(v => v.el).filter(Boolean));
  [...thread.children].forEach(n => { if (!want.has(n)) n.remove(); });
  for (let i = V.length - 1; i >= first; i--) { const v = V[i]; if (v.el && v.m.role === 'assistant') fill(v); mount(v); }
}
function user(v) {
  const m = v.m, t = m.text || '', long = t.length > 900 || t.split('\n').length > 14;
  const n = el('<article class="msg u"></article>');
  if (arr(m.files).length) n.append(media(m.files.map(f => ({ url: f.url, name: f.name, kind: f.kind }))));
  if (t) { const s = el(`<div class="said${long ? ' long' : ''}"></div>`); s.textContent = t; n.append(s); if (long) { const b = el('<button class="unfold">펼치기</button>'); b.onclick = () => { b.textContent = s.classList.toggle('open') ? '접기' : '펼치기'; }; n.append(b); } }
  if (v.failed) { const b = el(`<button class="retry">${icon('again')}다시 보내기</button>`); b.onclick = () => { V.splice(V.indexOf(v), 1); n.remove(); post(v.sent.text, v.sent.files); }; n.append(b); }
  return n;
}
let pend = new Set(), raf = 0, lastPaint = 0;
function dirty(v) { pend.add(v); if (!raf) raf = requestAnimationFrame(tick); }
function tick(t) {
  raf = 0; if (t - lastPaint < 45 && pend.size) { raf = requestAnimationFrame(tick); return; } lastPaint = t;
  const p = pend; pend = new Set(); p.forEach(v => { if (V.includes(v)) { mount(v); if (v.el && v.m.role === 'assistant') fill(v); } }); settle();
}
// 답 하나 = 생각 · (글 · 도구 줄 · 그림)… 순서대로. 이미 있는 토막은 그대로 두고 바뀐 것만 고친다.
function fill(v) {
  const m = v.m, box = v.el.querySelector('.body'), want = [];
  v.el.classList.toggle('live', !!v.now);
  if (m.think) want.push(['think', p => {
    if (!p) { p = el(`<div class="fold"><button aria-expanded="false">${icon('chev')}<span></span></button><div hidden></div></div>`); p.firstChild.onclick = () => { const o = p.lastChild.hidden; p.lastChild.hidden = !o; p.firstChild.setAttribute('aria-expanded', o); if (o) p.lastChild.textContent = v.m.think; }; }
    p.querySelector('span').textContent = v.now === 'think' ? '생각하는 중' : '생각'; if (!p.lastChild.hidden && p.lastChild.textContent !== m.think) p.lastChild.textContent = m.think; return p;
  }]);
  const ts = arr(m.tools).map((t, i) => ({ t, i, at: Math.min(t.at ?? 0, (m.text || '').length) })).concat((v.cards || []).map(c => ({ c, i: 1e6 + +c.id || 0, at: Math.min(c.at, (m.text || '').length) }))).sort((a, b) => a.at - b.at || a.i - b.i);
  const src = Seen.source((V.slice(0, V.indexOf(v)).findLast(x => x.m.role === 'user') || {}).m); let pos = 0, i = 0, k = 0; const txt = m.text || '';
  const words = s => { if (s.trim()) { const key = 'x' + k++; want.push([key, p => write(p, s, src)]); } };
  while (i < ts.length) {
    const at = ts[i].at; words(txt.slice(pos, at)); pos = at; if (ts[i].c) { const c = ts[i++].c, st = c.state; want.push(['c' + c.id, p => { if (p && p.dataset.st === st) return p; const n = card({ credit: { ...c } }); n.dataset.st = st; return n; }]); continue; }
    const g = []; while (i < ts.length && ts[i].at === at && !ts[i].c) g.push(ts[i++]);
    want.push(['g' + g[0].i, p => steps(p, g.map(x => x.t), v, g[0].i)]);
    const med = g.flatMap(x => arr(x.t.media)).filter(Boolean); if (med.length) want.push(['m' + g[0].i, p => { const key = JSON.stringify(med); if (p && p.dataset.key === key) return p; const n = media(med.map(u => typeof u === 'string' ? { url: u } : u)); n.dataset.key = key; return n; }]);
    const ms = g.flatMap(x => arr(x.t.models)); if (ms.length) want.push(['k' + g[0].i, p => { const key = ms.map(x => x.id || x.ref).join(); if (p && p.dataset.key === key) return p; const n = Store.cards(ms); n.dataset.key = key; return n; }]);
  }
  words(txt.slice(pos));
  if (m.error) want.push(['e', p => { p = p || el('<div class="note"></div>'); p.textContent = m.error; return p; }]);
  if (arr(m.files).length) want.push(['f', p => p || media(m.files)]);
  let at = box.firstChild; const seen = new Set();
  for (const [key, make] of want) {
    seen.add(key); const old = v.parts.get(key), n = make(old);
    if (old && old !== n) { if (at === old) at = old.nextSibling; old.remove(); }
    v.parts.set(key, n); if (n === at) at = at.nextSibling; else box.insertBefore(n, at);
  }
  v.parts.forEach((n, key) => { if (!seen.has(key)) { n.remove(); v.parts.delete(key); } });
  v.el.lastElementChild.hidden = !txt;
}
function write(p, s, src) {
  if (!p) { p = el('<div class="md"></div>'); p._b = []; }
  if (p._s === s) return p; p._s = s; const b = blocks(s);
  b.forEach((h, i) => { if (p._b[i] === h) return; const n = el(h); Seen.refs(n, src); p.children[i] ? p.children[i].replaceWith(n) : p.append(n); });
  while (p.children.length > b.length) p.lastChild.remove(); p._b = b; return p;
}
function steps(p, ts, v, base) {
  if (!p) p = el('<div class="steps"></div>');
  ts.forEach((t, i) => {
    let r = p.children[i];
    if (!r) {
      r = el(`<div class="step"><button aria-expanded="false"><span class="dot"></span><b></b><span class="sum"></span><span class="took"></span>${icon('chev')}</button></div>`);
      r.firstChild.onclick = () => { const o = r.querySelector(':scope>.more'); if (o) { o.remove(); } else r.firstChild.after(detail(r._t)); r.firstChild.setAttribute('aria-expanded', !o); };
      p.append(r);
    }
    r._t = t; const st = t.state === 'start' && !S.busy ? 'fail' : t.state, sum = String(t.summary || '').replace(/\s+/g, ' ').slice(0, 240);
    if (r.dataset.st !== st) { r.dataset.st = st; r.className = 'step ' + st; r.querySelector('.dot').innerHTML = st === 'start' ? '<em></em>' : icon(st === 'fail' ? 'close' : 'check'); }
    r.querySelector('b').textContent = t.label || t.name || '도구'; r.querySelector('.sum').textContent = sum || (st === 'start' ? doingOf(t) : '');
    r.querySelector('.took').textContent = st !== 'start' && t.sec >= 1 ? span(t.sec) : '';
    const o = r.querySelector(':scope>.more'); if (o) o.replaceWith(detail(t)); Seen.step(r, t);
  });
  while (p.children.length > ts.length) p.lastChild.remove(); return p;
}
const detail = t => el(`<div class="more"><code>${esc(t.name || '')} · ${t.state === 'start' ? doingOf(t) : t.state === 'fail' ? '멈춤' : '됨'}</code>${esc(t.summary || '')}</div>`);

function media(list) {
  list = list.filter(f => f && f.url); const vis = list.filter(f => /image|video/.test(kindOf(f.url, f.kind)));
  const n = el(`<div class="media${vis.length < 2 ? ' one' : ''}"></div>`);
  list.forEach(f => {
    const k = kindOf(f.url, f.kind), u = esc(f.url), nm = f.name || nameOf(f.url);
    if (k === 'image') {
      const p = el(`<figure class="pic"><button type="button" aria-label="크게 보기"><img src="${small(u, 720)}" alt="${esc(nm)}" decoding="async"></button><a class="ib" href="${u}" download="${esc(nm)}" aria-label="내려받기">${icon('save')}</a></figure>`);
      p.firstChild.onclick = () => zoom(list.filter(x => kindOf(x.url, x.kind) === 'image'), f); n.append(p);
    } else if (k === 'video') n.append(el(`<figure class="pic"><video src="${u}" controls playsinline preload="metadata"></video><a class="ib" href="${u}" download="${esc(nm)}" aria-label="내려받기">${icon('save')}</a></figure>`));
    else if (k === 'audio') n.append(el(`<audio class="full" src="${u}" controls preload="metadata"></audio>`));
    else n.append(el(`<div class="full"><a class="paper" href="${u}" download="${esc(nm)}">${icon('file')}<span>${esc(nm)}</span></a></div>`));
  });
  return n;
}

/* 크레딧 */
function credit(c) {
  if (!c || !c.id) return; let v = V.find(x => x.credit && x.credit.id === c.id);
  if (v) { v.credit = { ...v.credit, ...c }; const n = card(v); v.el && v.el.replaceWith(n); v.el = n; settle(); return; }
  // 답하던 자리에 카드를 놓는다.
  const l = V.findLast(x => x.m.role === 'assistant'), had = V.find(x => (x.cards || []).some(k => k.id === c.id));
  if (had || (l && V.indexOf(l) > V.findLastIndex(x => x.m.role === 'user'))) { const h = had || l; if (had) Object.assign(h.cards.find(k => k.id === c.id), c); else { (h.cards = h.cards || []).push({ state: 'wait', ...c, at: (h.m.text || '').length }); say('크레딧 승인을 기다립니다'); } dirty(h); return; }
  v = { m: { id: 'c' + c.id }, credit: { state: 'wait', ...c }, after: l && l.m.id }; V.push(v); mount(v); settle();
  if (v.credit.state === 'wait') say('크레딧 승인을 기다립니다');
}
const card = v => { const n = creditCard(v.credit, credit); n.classList.add('msg'); return n; };

/* 스크롤: 위를 보고 계시면 끌어내리지 않는다 */
let stick = true, lastTop = 0;
const gap = () => scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight;
// 방금 위로 올리셨으면(스크롤 소식이 아직 안 왔어도) 그대로 둔다.
function settle() { if (stick && scroll.scrollTop < lastTop - 1 && gap() > 4) stick = false; if (stick) { scroll.scrollTop = scroll.scrollHeight; lastTop = scroll.scrollTop; } $('toEnd').hidden = stick || gap() < 60; }
scroll.addEventListener('scroll', () => {
  const t = scroll.scrollTop, g = gap(); if (t < lastTop - 1 && g > 4) stick = false; else if (g < 24) stick = true; lastTop = t; $('toEnd').hidden = stick || g < 60;
  if (t < 500 && first > 0) { const h = scroll.scrollHeight; const to = first; first = Math.max(0, first - CHUNK); for (let i = to - 1; i >= first; i--) mount(V[i]); scroll.scrollTop = t + scroll.scrollHeight - h; lastTop = scroll.scrollTop; }
}, { passive: true });
new ResizeObserver(() => $('app').style.setProperty('--dockh', $('dock').offsetHeight + 'px')).observe($('dock'), { box: 'border-box' });
new ResizeObserver(settle).observe(thread); new ResizeObserver(settle).observe(scroll);
$('toEnd').onclick = () => { stick = true; settle(); };
thread.addEventListener('click', async e => {
  const c = e.target.closest('[data-copy]'); if (c) { if (await clip(c.closest('.code').querySelector('code').textContent)) { c.textContent = '복사됨'; setTimeout(() => { c.textContent = '복사'; }, 1400); } return; }
  const i = e.target.closest('img[data-zoom]'); if (i) zoom([{ url: i.getAttribute('src'), name: i.alt }], null);
});

/* 말씀 */
let began = 0, beat = 0, hint = '', handed = false, part = { key: '', at: 0 }, beatTimer = 0;
function setBusy(b) {
  const was = S.busy; S.busy = b; $('stop').hidden = !b;
  if (b && !was) { if (!began) began = Date.now(); beat = Date.now(); part = { key: '', at: 0 }; }
  if (b && !run) { run = el('<div id="run"><i aria-hidden="true"></i><b role="status"></b><span></span><time></time></div>'); $('dock').insertBefore(run, $('say')); clearInterval(beatTimer); beatTimer = setInterval(pace, 100); }
  if (!b) { began = 0; hint = ''; handed = false; if (run) { run.remove(); run = null; clearInterval(beatTimer); } }
  if (was && !b) V.forEach(v => v.m.role === 'assistant' && v.el && fill(v));
  if (b) pace(); goState(); settle();
}
// 상태 줄: 하는 일 · 진행 · 그 일에 걸린 시간 · 모두 걸린 시간. 집에서 소식(15초마다 한 번은 온다)이 끊기면 줄도 멈추고 다시 잇는다.
function pace() {
  if (!run || !S.busy) return; const now = Date.now(), lost = now - beat > 40000, last = V.findLast(x => x.m.role === 'assistant' && x.m.tools), u = V.findLast(x => x.m.role === 'user');
  const mine = last && V.indexOf(last) > V.indexOf(u) ? last : null, d = doing(mine && mine.m, mine && mine.now, (u && u.m.text) || '');
  if (handed) Object.assign(d, { say: '한 번 눌러 주시길 기다리는 중', more: '', key: 'h' }); else if (V.some(x => (x.credit && x.credit.state === 'wait') || (x.cards || []).some(c => c.state === 'wait'))) Object.assign(d, { say: '승인 기다리는 중', more: '', key: 'c' });
  if (part.key !== d.key) part = { key: d.key, at: part.key ? now : 0 };
  const say = lost ? '연결을 다시 잇는 중' : d.say, more = lost ? '' : d.more || hint, [bar, b, s, t] = run.children, put = (n, x) => { if (n.textContent !== x) n.textContent = x; };
  put(b, say); put(s, [more, part.at && !lost && part.at - began > 2000 ? span((now - part.at) / 1000) : ''].filter(Boolean).join(' · ')); put(t, span((now - began) / 1000)); t.title = '말씀하신 뒤 지난 시간';
  run.classList.toggle('lost', lost); if (!lost) bar.style.setProperty('--x', (now / 1500 % 1).toFixed(3));
  if (lost && now - (pace.t || 0) > 8000) { pace.t = now; connect(); }
}
function goState() { $('go').disabled = !(text.value.trim() || S.files.length); $('go').setAttribute('aria-label', S.busy ? '다음 말씀으로 두기' : '보내기'); }
function grow() { text.style.height = 'auto'; text.style.height = Math.max(text.scrollHeight, 0) + 'px'; }
text.addEventListener('input', () => { grow(); goState(); });
text.addEventListener('keydown', e => { if (e.key !== 'Enter' || e.shiftKey || e.isComposing || e.keyCode === 229 || coarse.matches) return; e.preventDefault(); submit(); });
$('say').onsubmit = e => { e.preventDefault(); submit(); };
$('say').addEventListener('pointerdown', e => { if (e.target === $('say') || e.target.className === 'grow') { e.preventDefault(); text.focus(); } });
$('go').addEventListener('pointerdown', e => e.preventDefault());

async function submit() {
  const t = text.value.trim(), files = S.files; if (!t && !files.length) return;
  text.value = ''; S.files = []; chips(); grow(); goState();
  if (S.busy) { setQueue(S.queue ? { text: [S.queue.text, t].filter(Boolean).join('\n'), files: [...S.queue.files, ...files] } : { text: t, files }); return; }
  await post(t, files);
}
async function post(t, files) {
  const got = (await Promise.all(files.map(f => f.wait.catch(() => null)))).filter(Boolean);
  if (!t && !got.length) return;
  stick = true;
  if (!S.id) {
    try { const c = { ...arr(await api('/api/convs', 'POST', {}))[0] }; c.id = String(c.id); S.convs.unshift(c); S.drafts.delete(''); S.id = c.id; Seen.room(c.id); stage.classList.remove('empty'); history.replaceState(null, '', location.hash.startsWith('#/look') ? '#/look' : '#/c/' + encodeURIComponent(c.id)); paintRooms(); paintTitle(); await Promise.race([connect(), new Promise(r => setTimeout(r, 2500))]); }
    catch (e) { text.value = t; S.files = files; chips(); grow(); goState(); toast(e.message); return; }
  }
  const id = S.id, v = make({ id: 'tmp' + Date.now(), role: 'user', text: t, files: got }); v.temp = true; v.sent = { text: t, files }; V.push(v); mount(v); setBusy(true); settle();
  try {
    const r = await api(`/api/convs/${encodeURIComponent(id)}/send`, 'POST', { text: t, files: got.map(f => f.id) });
    v.temp = false; const m = r && r.message;
    if (m && m.id != null) { const twin = V.find(x => x !== v && x.m.id === m.id); if (twin) { V.splice(V.indexOf(v), 1); v.el.remove(); } else v.m = { ...v.m, ...m, files: arr(m.files).length ? m.files : got }; }
  } catch (e) { if (S.id !== id) return; v.failed = true; const n = user(v); v.el.replaceWith(n); v.el = n; if (!V.some(x => x.now)) setBusy(false); say(e.message); }
}
function setQueue(q) {
  S.queue = q; const n = $('next'); n.hidden = !q; if (!q) { n.replaceChildren(); return; }
  n.innerHTML = `<span><b>다음 말씀</b>${esc(q.text || `파일 ${q.files.length}개`)}</span><button class="ib" type="button" aria-label="고치기">${icon('pen')}</button><button class="ib" type="button" aria-label="빼기">${icon('close')}</button>`;
  n.children[1].onclick = unqueue; n.children[2].onclick = () => setQueue(null);
}
function unqueue() { const q = S.queue; if (!q) return; setQueue(null); text.value = [q.text, text.value].filter(Boolean).join('\n'); S.files = [...q.files, ...S.files]; chips(); grow(); goState(); text.focus(); }
function nextUp() { const q = S.queue; if (q && !S.busy) { setQueue(null); post(q.text, q.files); } }
$('stop').onclick = async () => {
  unqueue(); $('stop').disabled = true; const id = S.id;
  try { await api(`/api/convs/${encodeURIComponent(id)}/stop`, 'POST', {}); } catch (e) { toast(e.message); }
  $('stop').disabled = false; setTimeout(() => { if (S.id === id && S.busy) sync(); }, 900);
};

/* 붙이기 */
function add(list) {
  for (const f of list) {
    const x = { file: f, name: f.name || '붙인 그림.png', p: 0, prev: /^image\//.test(f.type) ? URL.createObjectURL(f) : '' }; const on = p => { x.p = p; if (x.el) x.el.querySelector('u').style.width = p * 100 + '%'; };
    x.wait = upload(f, x.name, on); x.xhr = () => on.xhr; S.files.push(x);
    x.wait.then(r => { x.done = r; chips(); }, () => { x.bad = true; chips(); });
  }
  chips(); goState();
}
function chips() {
  $('chips').replaceChildren(...S.files.map(x => {
    const n = el(`<div class="chip${x.bad ? ' bad' : ''}">${x.prev ? `<img src="${x.prev}" alt="">` : icon('file')}<span>${esc(x.bad ? '올리다 멈춤 · ' + x.name : x.name)}</span><button type="button" class="ib" aria-label="빼기">${icon('close')}</button>${x.done || x.bad ? '' : `<u style="width:${x.p * 100}%"></u>`}</div>`);
    n.querySelector('button').onclick = () => { S.files.splice(S.files.indexOf(x), 1); const r = x.xhr(); if (!x.done && r) r.abort(); x.wait.catch(() => {}); chips(); goState(); text.focus(); }; if (x.bad) { const r = el(`<button type="button" class="ib redo" aria-label="다시 올리기">${icon('again')}</button>`); r.onclick = () => { const i = S.files.indexOf(x); S.files.splice(i, 1); add([x.file]); }; n.append(r); } x.el = n; return n;
  })); settle();
}
$('clip').onclick = () => $('file').click();
$('file').onchange = e => { add([...e.target.files]); e.target.value = ''; if (!coarse.matches) text.focus(); };
text.addEventListener('paste', e => { const f = [...(e.clipboardData || {}).files || []]; if (f.length && !e.clipboardData.getData('text/plain')) { e.preventDefault(); add(f); } });
let depth = 0; const hasFile = e => S.view === 'chat' && e.dataTransfer && [...e.dataTransfer.types].includes('Files');
stage.addEventListener('dragenter', e => { if (hasFile(e)) { e.preventDefault(); depth++; stage.classList.add('drag'); } });
stage.addEventListener('dragover', e => { if (hasFile(e)) e.preventDefault(); });
stage.addEventListener('dragleave', e => { if (hasFile(e) && --depth <= 0) { depth = 0; stage.classList.remove('drag'); } });
stage.addEventListener('drop', e => { if (!hasFile(e)) return; e.preventDefault(); depth = 0; stage.classList.remove('drag'); add([...e.dataTransfer.files]); text.focus(); });

addEventListener('house:seenpaint', () => V.forEach(v => arr(v.m.tools).some(t => /^(watch|read_doc|see)$/.test(t.name)) && dirty(v)));
// 보관함 · 작업대에서 건네받은 것을 말씀 칸에 붙인다
addEventListener('house:attach', async e => { const x = e.detail; go('#/'); try { const b = await (await fetch(x.url)).blob(), ext = (x.url.split('?')[0].match(/\.\w+$/) || [''])[0]; add([new File([b], x.name + (x.name.endsWith(ext) ? '' : ext), { type: b.type })]); text.focus(); } catch (er) { toast('붙이다가 멈췄습니다. 다시 눌러 주세요'); } });

/* 크게 보기 */
let pics = [], at = 0;
export function zoom(list, one) { pics = list; at = Math.max(0, list.indexOf(one)); show(); $('view').showModal(); }
addEventListener('house:zoom', e => { pics = e.detail.list; at = e.detail.at || 0; show(); $('view').showModal(); });
function show() { const p = pics[at]; $('view').classList.remove('zoom'); $('viewImg').src = p.url; $('viewImg').alt = p.name || ''; $('viewName').textContent = (pics.length > 1 ? `${at + 1} / ${pics.length}  ` : '') + (p.name || nameOf(p.url)); $('viewSave').href = p.url; $('viewSave').download = p.name || nameOf(p.url); $('viewPrev').hidden = $('viewNext').hidden = pics.length < 2; }
const step = d => { if (pics.length > 1) { at = (at + d + pics.length) % pics.length; show(); } };
$('viewPrev').onclick = () => step(-1); $('viewNext').onclick = () => step(1); $('viewClose').onclick = () => $('view').close();
$('viewImg').onclick = () => $('view').classList.toggle('zoom');
$('viewBox').onclick = e => { if (e.target === $('viewBox')) $('view').close(); };
$('view').onkeydown = e => { if (e.key === 'ArrowLeft') step(-1); else if (e.key === 'ArrowRight') step(1); };
let tx = 0; $('viewBox').addEventListener('touchstart', e => { tx = e.touches.length === 1 ? e.touches[0].clientX : 0; }, { passive: true });
$('viewBox').addEventListener('touchend', e => { if (!tx || $('view').classList.contains('zoom')) return; const d = e.changedTouches[0].clientX - tx; if (Math.abs(d) > 60) step(d < 0 ? 1 : -1); }, { passive: true });

/* 얼굴 크게 보기: 누른 자리에서 가운데로 커진다. 바깥 · Esc · 뒤로 가기로 닫히고, 다른 방으로 가면 닫힌다 */
const FV = $('faceView'), fvi = FV.firstElementChild; let faceFrom = null, facePushed = false;
const faceBox = () => { const a = faceFrom && faceFrom.isConnected && faceFrom.getBoundingClientRect(), b = fvi.getBoundingClientRect(); return a && a.width && b.width ? `translate(${a.left + a.width / 2 - b.left - b.width / 2}px,${a.top + a.height / 2 - b.top - b.height / 2}px) scale(${a.width / b.width})` : 'scale(.86)'; };
const slow = () => matchMedia('(prefers-reduced-motion: reduce)').matches || houseLook.get().motion === 'off' ? 1 : 340;
document.addEventListener('pointerover', e => { if (e.target.closest && e.target.closest('[data-open]') && !houseLook.get().avatar) new Image().src = houseLook.data.who.full; }, { once: true });
document.addEventListener('click', async e => {
  const f = e.target.closest('[data-open]'); if (!f || FV.open) return; faceFrom = f; const l = houseLook.get(); fvi.src = l.avatar || houseLook.data.who.full; fvi.alt = l.name; try { await fvi.decode(); } catch (x) {}
  FV.classList.remove('off'); FV.showModal(); history.pushState({ face: 1 }, ''); facePushed = true;
  fvi.animate([{ transform: faceBox(), borderRadius: '50%', opacity: .3 }, { transform: 'none', borderRadius: '0', opacity: 1 }], { duration: slow(), easing: 'cubic-bezier(.22,.8,.3,1)' });
});
async function faceShut(back = true) {
  if (!FV.open || FV.classList.contains('off')) return; FV.classList.add('off'); const p = facePushed; facePushed = false;
  try { await fvi.animate([{ transform: 'none', opacity: 1 }, { transform: faceBox(), opacity: 0 }], { duration: slow() * .7, easing: 'ease-in', fill: 'forwards' }).finished; } catch (x) {}
  FV.close(); fvi.getAnimations().forEach(a => a.cancel()); if (p && back && history.state && history.state.face) history.back();
}
FV.onclick = () => faceShut(); FV.addEventListener('cancel', e => { e.preventDefault(); faceShut(); });
addEventListener('popstate', () => faceShut(false)); addEventListener('hashchange', () => { facePushed = false; if (FV.open) FV.close(); });

/* 설정 */
addEventListener('house:home', () => go(S.id ? '#/c/' + encodeURIComponent(S.id) : '#/'));
let conf = null, savedT = 0;
const saved = t => { $('setSaved').textContent = t; clearTimeout(savedT); savedT = setTimeout(() => { $('setSaved').textContent = ''; }, 1600); };
async function put(body) { try { const r = await api('/api/settings', 'PUT', body); if (r && r.brains) conf = r; saved('저장됨'); return true; } catch (e) { saved(e.message); return false; } }
async function settings() {
  loadWho(); if (!$('settings').open) $('settings').showModal();
  try { conf = await api('/api/settings'); } catch (e) { saved(e.message); return; }
  paintSettings();
  let k = null; try { k = await api('/api/keys'); } catch (e) {} keys(k);
}
function paintSettings() {
  const bs = arr(conf.brains), B = $('setBrains'); B.hidden = !bs.length;
  B.lastElementChild.replaceChildren(...bs.map(b => {
    const n = el(`<button role="radio" aria-checked="${b.name === conf.brain}" tabindex="${b.name === conf.brain ? 0 : -1}"><span>${esc(b.name)}</span><small>${esc([size(b.size), b.speed && b.speed.tps && `초당 ${Math.round(b.speed.chars || b.speed.tps * 1.3)}자`].filter(Boolean).join(' · '))}</small></button>`);
    n.onclick = async () => { const old = conf.brain; conf.brain = b.name; paintSettings(); if (await put({ brain: b.name })) { S.state.brain = { ...S.state.brain, name: b.name }; paintBrain(); api('/api/state').then(s => { S.state = s; paintBrain(); }).catch(() => {}); } else { conf.brain = old; paintSettings(); } };
    return n;
  }));
  if (document.activeElement !== $('persona')) $('persona').value = conf.persona || '';
  const ts = arr(conf.tools); $('setTools').hidden = !ts.length;
  $('setTools').lastElementChild.replaceChildren(...ts.map(t => {
    const n = el(`<label class="${t.ok === false ? 'off' : ''}"><span>${esc(t.label || t.id)}</span><input type="checkbox" class="sw" role="switch" ${t.on ? 'checked' : ''}></label>`);
    n.lastChild.onchange = async e => { t.on = e.target.checked; if (!await put({ tools: ts.map(x => ({ id: x.id, on: !!x.on })) })) { t.on = !t.on; e.target.checked = t.on; } }; return n;
  }));
  links(); const mt = arr(conf.my_tools); $('setMine').hidden = !mt.length;
  $('setMine').lastElementChild.replaceChildren(...mt.map(t => { const n = el(`<label><span>${esc(t.description || t.name)}</span><button type="button" class="ib" aria-label="치우기">${icon('close')}</button></label>`); n.lastChild.onclick = async () => { try { await api('/api/my_tools/' + encodeURIComponent(t.name), 'DELETE'); n.remove(); } catch (e) { saved(e.message); } }; return n; }));
  const th = houseLook.get().theme; [...$('setTheme').children].forEach(b => b.setAttribute('aria-checked', b.dataset.v === th));
}
const PLACES = { kling: '클링', topview: '탑뷰', dropshot: '드롭샷', elevenlabs: '일레븐랩스', google: '구글' };
function links() {
  const c = conf.connect || {}, ids = Object.keys(c).filter(k => PLACES[k]); $('setLinks').hidden = !ids.length;
  $('setLinks').lastElementChild.replaceChildren(...ids.map(k => {
    const n = el(`<div class="place"><span>${PLACES[k]}</span>${c[k] ? `<em>${icon('check')}이어짐</em>` : ''}<button type="button" class="ghost">${c[k] ? '다시 잇기' : '잇기'}</button></div>`);
    n.lastChild.onclick = async () => { const w = open('', '_blank'); try { const r = await api('/api/connect/' + k, 'POST', {}); if (r.url && /^https?:/.test(r.url)) { if (w) { w.opener = null; w.location = r.url; } else location.assign(r.url); addEventListener('focus', () => $('settings').open && settings(), { once: true }); } else { w && w.close(); saved(r.text || ''); } } catch (e) { w && w.close(); saved(e.message); } }; return n;
  }));
}
function keys(k) {
  $('setKeys').hidden = !k; if (!k) return;
  const names = { hf: '허깅페이스', huggingface: '허깅페이스', civitai: '씨비타이' }, ids = (Array.isArray(k) ? k.map(x => x.id || x.site) : Object.keys(k)).filter(x => names[x]);
  const has = id => { const v = Array.isArray(k) ? k.find(x => (x.id || x.site) === id) : k[id]; return !!(v && typeof v === 'object' ? v.have ?? v.set ?? v.on : v); };
  $('setKeys').lastElementChild.replaceChildren(...ids.map(id => {
    const n = el(`<label><span>${names[id]}</span><input class="field" type="password" autocomplete="off" placeholder="${has(id) ? '넣어 두었습니다' : '열쇠 붙여 넣기'}"></label>`), i = n.lastChild;
    i.onchange = async () => { if (!i.value.trim()) return; try { await api('/api/keys', 'PUT', { [id]: i.value.trim() }); i.value = ''; i.placeholder = '넣어 두었습니다'; saved('저장됨'); } catch (e) { saved(e.message); } }; return n;
  }));
}
function radios(box) { box.addEventListener('keydown', e => { const d = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key]; if (!d) return; e.preventDefault(); const b = [...box.querySelectorAll('[role=radio]')], i = b.indexOf(document.activeElement); const n = (i + d + b.length) % b.length; b[n].click(); (box.querySelectorAll('[role=radio]')[n] || b[n]).focus(); }); }
// 앱으로 설치: 크롬이 내주는 설치 창을 단추로 연다. 못 여는 브라우저에서는 그 기기의 길을 한 줄로 알려 준다.
let install = null; const appRow = $('setApp'), appBtn = appRow.querySelector('button'), appOn = () => matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
const appSay = on => { const e = appRow.querySelector('em'); e.hidden = !on; e.innerHTML = on ? `${icon('check')}설치됨` : ''; appBtn.hidden = on; if (on) appRow.querySelector('.hint').hidden = true; };
addEventListener('beforeinstallprompt', e => { e.preventDefault(); install = e; appSay(false); }); addEventListener('appinstalled', () => { install = null; appSay(true); }); appSay(appOn());
appBtn.onclick = async () => {
  if (install) { const e = install; install = null; e.prompt(); await e.userChoice; return; }
  const u = navigator.userAgent, p = appRow.querySelector('.hint');
  p.textContent = /iPhone|iPad/.test(u) ? '사파리 아래 공유 단추에서 「홈 화면에 추가」를 누르면 됩니다' : /Android/.test(u) ? '크롬 오른쪽 위 ⋮ 에서 「홈 화면에 추가」를 누르면 됩니다' : '주소 칸 오른쪽 끝의 설치 그림을 누르면 됩니다. 이미 깔려 있으면 「앱에서 열기」로 보입니다'; p.hidden = false;
};
radios($('setBrains').lastElementChild); radios($('setTheme'));
$('setTheme').onclick = e => { const v = e.target.dataset.v; if (!v) return; Decor.change({ theme: v }); [...$('setTheme').children].forEach(b => b.setAttribute('aria-checked', b.dataset.v === v)); };
// 이름 · 부르는 말 · 말투
let who = {}, wt = 0; const due = new Set(); const whoIn = [...document.querySelectorAll('[data-h]')];
const drawWho = () => { whoIn.forEach(i => { if (i !== document.activeElement) i.value = who[i.dataset.h] || (i.dataset.h === 'name' ? houseLook.get().name : ''); }); $('setWho').querySelectorAll('.traits button').forEach(b => b.setAttribute('aria-pressed', b.textContent === who.tone)); };
$('setWho').querySelector('.traits').innerHTML = ['차분하게', '다정하게', '시원하게', '재치 있게'].map(t => `<button type="button">${t}</button>`).join('');
const loadWho = async () => { if (due.size) return; try { who = (await api('/api/hello')) || {}; drawWho(); } catch (e) {} };
const keepWho = async k => { clearTimeout(wt); if (k) due.add(k); if (!due.size) return; const o = Object.fromEntries([...due].map(x => [x, who[x]])); due.clear(); try { await api('/api/hello', 'PUT', o); $('setSaved').textContent = '저장됨'; setTimeout(() => { $('setSaved').textContent = ''; }, 1400); } catch (e) { toast(e.message); } };
whoIn.forEach(i => { const k = i.dataset.h; i.oninput = () => { who[k] = i.value.trim(); if (k === 'name') houseLook.set({ ...houseLook.get(), name: who.name }); due.add(k); drawWho(); clearTimeout(wt); wt = setTimeout(keepWho, 800); }; i.onblur = () => keepWho(); });
$('setWho').querySelector('.traits').onclick = e => { const b = e.target.closest('button'); if (b) { who.tone = b.textContent; drawWho(); keepWho('tone'); } };
addEventListener('house:hello', loadWho);
let pt = 0; const keepPersona = () => { clearTimeout(pt); if (conf && $('persona').value !== (conf.persona || '')) { conf.persona = $('persona').value; put({ persona: conf.persona }); } };
$('persona').oninput = () => { clearTimeout(pt); pt = setTimeout(keepPersona, 900); }; $('persona').onblur = keepPersona;
$('settings').addEventListener('close', keepPersona);
$('settings').addEventListener('click', e => { if (e.target === $('settings')) $('settings').close(); });
addEventListener('house:zoom', e => zoom([e.detail], e.detail));
addEventListener('house:ask', e => { if (S.busy && S.id) { toast('지금 하는 일이 끝난 뒤에 눌러 주세요'); return; } location.hash = S.id ? '#/c/' + S.id : '#/'; setTimeout(() => post(e.detail, []), 120); });
addEventListener('house:keys', () => settings().then(() => { const k = $('setKeys'); k.scrollIntoView({ block: 'center' }); const i = k.querySelector('input'); i && i.focus(); }));
$('setClose').onclick = () => $('settings').close(); $('setBtn').onclick = () => { app.classList.remove('drawer'); settings(); }; $('brainBtn').onclick = flipMenu;
$('again').onclick = () => { $('settings').close(); go('#/'); Meet.open(); };
$('logout').onclick = async () => { try { await api('/api/logout', 'POST', {}); } catch (e) {} S.id = null; S.convs = []; V = []; S.files = []; S.drafts.clear(); chips(); text.value = ''; delete stage.dataset.ready; thread.replaceChildren(); gate(false); };

/* 뼈대 */
const startNew = () => { if (S.id || S.view !== 'chat' || location.hash.startsWith('#/look')) { if (location.hash.startsWith('#/look')) openConv(null); go('#/'); } else { app.classList.remove('drawer'); } text.focus(); setTimeout(() => text.focus(), 60); };
$('newBtn').onclick = $('newTop').onclick = startNew;
// 왼쪽 위 얼굴이나 이름을 길게 누르면 방만 남고, 다시 누르면 돌아온다.
const blank = () => { if ($('blank')) return; const b = el('<button id="blank" aria-label="돌아가기"></button>'); document.documentElement.classList.add('blank'); document.querySelectorAll('video,audio').forEach(m => !m.closest('#bg') && m.pause()); document.activeElement && document.activeElement.blur(); document.body.append(b); let ready = false; setTimeout(() => { ready = true; }, 350); const back = e => { e.preventDefault(); if (!ready) return; b.remove(); document.documentElement.classList.remove('blank'); removeEventListener('keydown', back, true); }; b.onclick = back; addEventListener('keydown', back, true); };
[document.querySelector('.brand'), $('title'), $('sideShow'), $('hello').querySelector('h1')].forEach(n => { let t = 0, did = false, x = 0, y = 0; const off = () => clearTimeout(t);
  n.addEventListener('pointerdown', e => { did = false; x = e.clientX; y = e.clientY; off(); t = setTimeout(() => { did = true; blank(); }, 480); }); n.addEventListener('pointermove', e => { if (Math.hypot(e.clientX - x, e.clientY - y) > 12) off(); });
  ['pointerup', 'pointercancel', 'pointerleave'].forEach(k => n.addEventListener(k, off)); n.addEventListener('click', e => { if (did) { e.preventDefault(); e.stopImmediatePropagation(); did = false; } }, true); n.addEventListener('contextmenu', e => { if (did || coarse.matches) e.preventDefault(); }); n.draggable = false; });
$('fresh').onclick = () => location.reload();
$('sideHide').onclick = () => { if (phone.matches) app.classList.remove('drawer'); else { app.classList.add('wide'); keepSide('1'); $('sideShow').focus(); } };
$('sideShow').onclick = () => { if (phone.matches) { app.classList.add('drawer'); $('sideHide').focus(); } else { app.classList.remove('wide'); keepSide('0'); $('sideHide').focus(); } };
const keepSide = v => { try { localStorage.setItem('house.side', v); } catch (e) {} };
let layoutWas = '';
addEventListener('house:look', e => { const l = e.detail.layout; if (l !== layoutWas) { let k = null; if (!layoutWas) try { k = localStorage.getItem('house.side'); } catch (x) {} app.classList.toggle('wide', k ? k === '1' : l === 'wide'); layoutWas = l; } });
dispatchEvent(new CustomEvent('house:look', { detail: houseLook.get() }));
$('veil').onclick = () => app.classList.remove('drawer');
$('side').addEventListener('click', e => { if (e.target.closest('a')) app.classList.remove('drawer'); });
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && app.classList.contains('drawer')) { app.classList.remove('drawer'); $('sideShow').focus(); }
  if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 'k' && !app.hidden) { e.preventDefault(); if (phone.matches) app.classList.add('drawer'); else app.classList.remove('wide'); $('find').focus(); $('find').select(); }
});
// 휴대폰 자판이 올라오면 남은 높이에 맞춘다.
const vv = window.visualViewport;
if (vv) { const fit = () => { if (Math.abs(vv.scale - 1) > .02) return; const k = innerHeight - vv.height > 80; document.documentElement.style.setProperty('--h', k ? vv.height + 'px' : ''); if (k) scrollTo(0, 0); settle(); }; vv.addEventListener('resize', fit); vv.addEventListener('scroll', fit); }
addEventListener('house:brain', () => api('/api/state').then(s => { S.state = s; paintBrain(); }).catch(() => {}));
boot();
