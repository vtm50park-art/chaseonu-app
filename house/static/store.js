// 창고(찾기·받기), 받는 중 줄, 내 모델(진열장·자리·한 벌).
import { icon } from './icons.js';
import { blocks, esc } from './md.js';
import { small, $, el, api, arr, menu, toast, say, size, count, left, here, nameOf, clip } from './ui.js';

export const KINDS = [
  ['brain', '두뇌', 'brain'], ['image', '그림', 'image'], ['lora', 'LoRA', 'layers'], ['video', '영상', 'video'], ['upscale', '확대', 'zoom'], ['controlnet', 'ControlNet', 'person'],
  ['vae', 'VAE', 'part'], ['text_encoder', '글 인코더', 'part'], ['embedding', '임베딩', 'part'], ['workflow', '워크플로', 'part'], ['voice', '목소리', 'voice'], ['eye', '보는 눈', 'eye']];
const ALIAS = { llm: 'brain', gguf: 'brain', chat: 'brain', checkpoint: 'image', model: 'image', img: 'image', diffusion: 'image', unet: 'image', upscaler: 'upscale', esrgan: 'upscale', encoder: 'text_encoder', clip: 'text_encoder', te: 'text_encoder', textualinversion: 'embedding', workflows: 'workflow', control: 'controlnet', tts: 'voice', vision: 'eye', locon: 'lora', '두뇌': 'brain', '그림 모델': 'image', '그림': 'image', '영상 모델': 'video', '영상': 'video', '확대': 'upscale', '글 인코더': 'text_encoder', '임베딩': 'embedding', '워크플로': 'workflow', '목소리': 'voice', '보는 눈': 'eye' };
const kid = k => { const x = String(k || '').toLowerCase(); return ALIAS[x] || x; };
const kindRow = k => KINDS.find(x => x[0] === kid(k)) || [kid(k), k || '모델', 'part'];
const rankOf = k => { const i = KINDS.findIndex(x => x[0] === k); return i < 0 ? 99 : i; };
export const SLOTS = [
  ['brain', '두뇌', 'brain', ['brain']], ['eye', '보는 눈', 'eye', ['brain']],
  ['image_real', '그림 · 실사', 'image', ['image']], ['image_art', '그림 · 그림체', 'brush', ['image']], ['image_person', '그림 · 인물', 'person', ['image']],
  ['video', '영상', 'video', ['video']], ['upscale', '확대', 'zoom', ['upscale']], ['voice', '목소리', 'voice', ['voice']], ['loras', 'LoRA', 'layers', ['lora']]];
const SITE = { hf: '허깅페이스', huggingface: '허깅페이스', civitai: '씨비타이' };
const BASES = ['SDXL', 'Pony', 'Illustrious', 'NoobAI', 'Flux', 'SD 1.5', 'SD 3.5', 'Qwen', 'Wan', 'Hunyuan', 'LTX', 'Llama', 'Gemma', 'Mistral'];
const SORTS = [['downloads', '많이 받은'], ['trend', '요즘 뜨는'], ['likes', '많이 좋아한'], ['new', '새로 나온']];
const usedBy = m => arr(m.used_by).flatMap(x => typeof x === 'string' ? x.split(',') : [x.slot || x.id]).map(s => String(s).trim()).filter(Boolean);
// 바깥 그림은 집을 거쳐 가져온다. 화면이 바깥을 직접 부르지 않는다.
const seen = u => here(u) || (/^https:\/\//.test(u || '') ? '/api/store/thumb?url=' + encodeURIComponent(u) : '');
const pic = (u, m = {}) => seen(u) ? `<img data-n="${esc(m.name || '')}" data-k="${esc(m.kind || '')}" src="${esc(small(seen(u), m.big ? 1080 : 320))}" alt="" loading="lazy" decoding="async" draggable="false">` : '';
// 그림이 없는 모델은 이름을 크게 새긴 판으로 건다.
const plate = m => `<span class="plate" style="--bx:${[...String(m.name || m.ref || '')].reduce((a, c) => (a * 31 + c.charCodeAt(0)) % 101, 7)}%" aria-hidden="true">${icon(kindRow(m.kind)[2])}<b>${esc(String(m.name || nameOf(m.ref || '')).split('/').pop().replace(/[-_.]?(gguf|safetensors)$/i, '').replace(/[-_]+/g, ' ').slice(0, 36))}</b></span>`;

// 그림이 오다 만 자리는 이름판으로 바꾼다.
document.addEventListener('error', e => { const i = e.target; if (i.tagName !== 'IMG') return; if (i.dataset.n !== undefined) i.outerHTML = i.closest('.th') ? icon('layers') : plate({ name: i.dataset.n, kind: i.dataset.k }); else if (i.closest('.it-strip')) i.closest('button').remove(); }, true);

/* 받는 중 줄 ------------------------------------------------------------ */
const J = new Map(); let es = null, tries = 0, wide = false, more = false;
const ST = { queue: '차례 기다림', wait: '차례 기다림', run: '', get: '', check: '맞는지 보는 중', verify: '맞는지 보는 중', place: '자리에 놓는 중', use: '끼우는 중', pause: '멈춰 둠', done: '다 받음', ok: '다 받음', fail: '받다가 멈췄습니다', error: '받다가 멈췄습니다', cancel: '취소함' };
const NORM = { running: 'run', downloading: 'run', active: 'run', queued: 'queue', waiting: 'queue', pending: 'queue', verifying: 'check', checking: 'check', placing: 'place', installing: 'place', paused: 'pause', complete: 'done', completed: 'done', finished: 'done', failed: 'fail', cancelled: 'cancel', canceled: 'cancel', '받는 중': 'run', '멈춤': 'pause', '끝': 'done' };
const stOf = j => NORM[j.state] || j.state || 'run', isOver = j => /^(done|ok|cancel)$/.test(stOf(j));
function job(j) {
  if (!j || j.id == null) return; const old = J.get(j.id), n = { ...old, ...j }; J.set(j.id, n);
  if (isOver(n)) {
    if (old && !isOver(old) && stOf(n) !== 'cancel') { toast(`${n.name} 다 받았습니다`); say(`${n.name} 다 받았습니다`); loadShelf().then(() => { if (view === 'shelf') paintShelf(); }); hits.forEach(h => { if ((n.ref && h.ref.split('@')[0] === n.ref.split('@')[0]) || h.name === n.name) h.have = true; }); if (view === 'store') marks(); dispatchEvent(new Event('house:brain')); }
    if (stOf(n) === 'cancel' || !old || isOver(old)) J.delete(j.id); else setTimeout(() => { J.delete(j.id); paintJobs(); }, 4000);
  }
  paintJobs(); marks();
}
function rowOf(j, slim) {
  const s = stOf(j), pc = j.total ? Math.min(100, Math.floor(j.got / j.total * 100)) : 0, go = s === 'run' || s === 'get';
  const st = go ? [`${size(j.got)} / ${size(j.total)}`, j.speed ? size(j.speed) + '/초' : '', typeof j.left === 'string' ? j.left : left(j.left)].filter(Boolean).join(' · ') : (j.need ? j.need.do : ST[s] ?? s) + (!j.need && (j.error || j.note) ? ' · ' + (j.error || j.note) : '');
  return { s, pc, go, st };
}
function paintJobs() {
  const box = $('jobs'), all = [...J.values()]; box.hidden = !all.length; if (!all.length) { box.replaceChildren(); more = false; return; }
  const lead = all.find(j => /^(run|get)$/.test(stOf(j))) || all[0], list = more ? all : [lead];
  let wrap = box.firstElementChild; if (!wrap) { wrap = el('<div class="list" role="list" aria-label="받는 중"></div>'); box.append(wrap); }
  const have = new Map([...wrap.children].map(n => [n.dataset.id, n])); 
  list.forEach((j, i) => {
    const r = rowOf(j); let n = have.get(String(j.id));
    if (!n) { n = el(`<div class="jobline" role="listitem" data-id="${esc(j.id)}"><u></u><span class="pc"></span><span class="txt"><b></b><span class="st"></span></span><span class="tail"></span></div>`); }
    have.delete(String(j.id)); if (wrap.children[i] !== n) wrap.insertBefore(n, wrap.children[i] || null);
    n.classList.toggle('bad', r.s === 'fail' || r.s === 'error');
    n.querySelector('u').style.width = r.pc + '%'; n.querySelector('.pc').textContent = j.total ? r.pc + '%' : '끼우기'; n.querySelector('b').textContent = j.name || ''; n.querySelector('.st').textContent = r.st;
    const key = r.s + needKey(j.error || j.note) + ((j.need || {}).label || '') + (i === 0 ? all.length + '|' + more : ''), t = n.querySelector('.tail');
    if (t.dataset.key !== key) {
      t.dataset.key = key; t.replaceChildren(); t.style.cssText = 'display:flex;align-items:center;gap:2px';
      const b = (ic, label, act) => { const x = el(`<button class="ib" aria-label="${label}">${icon(ic)}</button>`); x.onclick = () => tell(j.id, act); t.append(x); };
      if (i === 0 && all.length > 1) { const m = el(`<button class="more-jobs" aria-expanded="${more}">${more ? '접기' : `모두 ${all.length}`}</button>`); m.onclick = () => { more = !more; paintJobs(); }; t.append(m); }
      if (j.need) { const nd = j.need; if (nd.what === 'key') { const x = el('<button class="more-jobs">열쇠 넣기</button>'); x.onclick = () => dispatchEvent(new Event('house:keys')); t.append(x); } if (/^https:/.test(nd.url || '')) t.append(el(`<a class="more-jobs" href="${esc(nd.url)}" target="_blank" rel="noopener noreferrer">${esc(nd.label || '열기')}</a>`)); if (!nd.url && nd.what !== 'key') b('play', '이어받기', 'resume'); }
      else if (r.go || r.s === 'queue') b('pause', '멈춤', 'pause'); else if (r.s === 'pause') b('play', '이어받기', 'resume'); else if (/^(fail|error)$/.test(r.s)) { const k = needKey(j.error || j.note), x = el(`<button class="more-jobs">${k ? '열쇠 넣기' : '이어받기'}</button>`); x.onclick = () => k ? dispatchEvent(new Event('house:keys')) : tell(j.id, 'resume'); t.append(x); if (k) b('play', '이어받기', 'resume'); }
      if (!isOver(j)) b('close', '취소', 'cancel');
    }
  });
  have.forEach(n => n.remove());
}
async function tell(id, act) { try { await api('/api/store/jobs/' + encodeURIComponent(id), 'POST', { do: act }); const j = J.get(id); if (j) { if (act === 'cancel') J.delete(id); else j.state = act === 'pause' ? 'pause' : 'run'; paintJobs(); marks(); } } catch (e) { toast(e.message); } }

function stream() {
  if (es) es.close(); es = new EventSource('/api/events');
  es.onopen = () => { tries = 0; jobsNow(); dispatchEvent(new CustomEvent('house:studio')); dispatchEvent(new CustomEvent('house:benchnews')); dispatchEvent(new CustomEvent('house:book')); };
  es.onerror = () => { es && es.close(); clearTimeout(stream.t); stream.t = setTimeout(stream, Math.min(10000, 600 * 2 ** tries++)); };
  const on = (k, f) => es.addEventListener(k, e => { try { f(JSON.parse(e.data)); } catch (x) {} });
  on('job', d => job(d.job || d));
  on('look', d => { if (d.job || d.delta != null || d.clear) { dispatchEvent(new CustomEvent('house:see', { detail: d })); return; } const l = d.look || d; dispatchEvent(new CustomEvent('house:saidlook', { detail: l })); });
  const again = () => { clearTimeout(again.t); again.t = setTimeout(() => loadShelf().then(() => { if (view === 'shelf') paintShelf(); marks(); }), 180); }; on('shelf', again); on('slots', d => { slotNow = d.slots || slotNow; again(); view === 'shelf' && loadSets(); }); on('learned', () => dispatchEvent(new Event('house:learned'))); on('sets', () => view === 'shelf' && loadSets());
  on('hello', () => dispatchEvent(new Event('house:hello')));
  on('archive', d => dispatchEvent(new CustomEvent('house:kept', { detail: d }))); on('shelves', d => dispatchEvent(new CustomEvent('house:kept', { detail: d })));
  on('book', d => dispatchEvent(new CustomEvent('house:book', { detail: d }))); on('human', d => dispatchEvent(new CustomEvent('house:human', { detail: d.human })));
  on('bench', d => dispatchEvent(new CustomEvent('house:benchnews', { detail: d })));
  on('studio', d => dispatchEvent(new CustomEvent('house:studio', { detail: d })));
  on('brain', () => dispatchEvent(new Event('house:brain')));
}
async function jobsNow() { try { const l = arr(await api('/api/store/jobs')), ids = new Set(l.map(j => j.id)); [...J.keys()].forEach(k => { if (!ids.has(k)) J.delete(k); }); l.forEach(j => { if (!isOver(j)) J.set(j.id, { ...J.get(j.id), ...j }); }); paintJobs(); marks(); } catch (e) {} }

/* 창고 ----------------------------------------------------------------- */
let view = '', hits = [], cursor = null, seq = 0, built = false, busy = false;
const SET = { steps: '걸음 수', cfgScale: '따르는 힘', cfg: '따르는 힘', sampler: '그리는 방식', scheduler: '차례', Size: '크기', size: '크기', clipSkip: '클립 건너뛰기', seed: '씨앗', strength: '세기', weight: '세기' };
const Q = { site: 'all', q: '', kind: '', base: '', sort: 'downloads' };
const store = $('store');
const urlish = s => /^(https?:\/\/)?(www\.)?(huggingface\.co|hf\.co|civitai\.(com|red|green))\/\S+/i.test(s.trim());
function buildStore() {
  built = true;
  store.innerHTML = `<div class="inner"><div class="hall">
    <h1>창고</h1>
    <form class="hunt" role="search">${icon('search')}<input type="search" placeholder="이름이나 주소" aria-label="모델 찾기" autocomplete="off" spellcheck="false" enterkeyhint="search"><button class="solid">찾기</button></form>
    </div>
    <div class="sift"><div class="tabs" role="radiogroup" aria-label="사이트">${[['all', '모두'], ['hf', '허깅페이스'], ['civitai', '씨비타이']].map(([v, t]) => `<button role="radio" data-site="${v}" aria-checked="${v === Q.site}">${t}</button>`).join('')}</div>
      <label class="pick"><span>바탕</span><select data-k="base"><option value="">모두</option>${BASES.map(b => `<option>${b}</option>`).join('')}</select></label>
      <label class="pick"><span>순서</span><select data-k="sort">${SORTS.map(([v, t]) => `<option value="${v}">${t}</option>`).join('')}</select></label></div>
    <div class="kinds" role="radiogroup" aria-label="종류"><button role="radio" data-kind="" aria-checked="true">모든 종류</button>${KINDS.slice(0, 10).map(([k, t, i]) => `<button role="radio" data-kind="${k}" aria-checked="false">${icon(i)}${t}</button>`).join('')}</div>
    <div class="wall" aria-live="off"></div><p class="wall-end" role="status"></p></div>`;
  const inp = store.querySelector('.hunt input');
  store.querySelector('.hunt').onsubmit = e => { e.preventDefault(); const v = inp.value.trim(); if (urlish(v)) { byUrl(v); return; } Q.q = v; hunt(); };
  let t = 0; inp.oninput = () => { clearTimeout(t); const v = inp.value.trim(); if (urlish(v)) { t = setTimeout(() => byUrl(v), 250); return; } t = setTimeout(() => { if (v !== Q.q) { Q.q = v; hunt(); } }, 550); };
  store.addEventListener('click', e => {
    const s = e.target.closest('[data-site]'), k = e.target.closest('[data-kind]');
    if (s) { Q.site = s.dataset.site; store.querySelectorAll('[data-site]').forEach(b => b.setAttribute('aria-checked', b === s)); hunt(); }
    if (k) { Q.kind = k.dataset.kind; store.querySelectorAll('[data-kind]').forEach(b => b.setAttribute('aria-checked', b === k)); hunt(); }
  });
  store.querySelectorAll('select').forEach(s => { s.onchange = () => { Q[s.dataset.k] = s.value; hunt(); }; });
  new IntersectionObserver(e => { if (e[0].isIntersecting && cursor && !busy) hunt(true); }, { root: store, rootMargin: '900px' }).observe(store.querySelector('.wall-end'));
  hunt();
}
function byUrl(u) { const ref = /^https?:/i.test(u) ? u : 'https://' + u; showItem({ site: /civitai/i.test(u) ? 'civitai' : 'hf', ref, name: nameOf(ref), url: ref }); }
const FAMILY = ["SD 1.5", "SDXL 계열", "SD 3", "Flux 1", "Flux 2 Dev", "Flux 2 Klein", "Qwen-Image", "Z-Image", "Chroma", "Lumina 2", "HiDream", "AuraFlow", "Anima", "Wan", "LTX", "Hunyuan 영상", "Mochi"];
const needKey = t => /열쇠|로그인|동의|gated|401|403/i.test(t || '');
function help(at, text, again) { at.innerHTML = `<span>${esc(text)}</span> `; const k = needKey(text), b = el(`<button class="ghost" type="button">${k ? '열쇠 넣기' : '다시 해 보기'}</button>`); b.onclick = () => { if (k) { D.open && D.close(); dispatchEvent(new Event('house:keys')); } else again(); }; at.append(b); }
async function hunt(next) {
  const my = ++seq, wall = store.querySelector('.wall'), end = store.querySelector('.wall-end'); busy = true;
  if (!next) { hits = []; cursor = null; end.textContent = ''; wall.innerHTML = '<div class="tile ghosted"></div>'.repeat(12); store.scrollTop = Math.min(store.scrollTop, store.querySelector('.sift').offsetTop); }
  const p = new URLSearchParams({ site: Q.site, q: Q.q, kind: Q.kind, sort: Q.sort, base: Q.base }); if (next && cursor) p.set('cursor', cursor);
  try {
    const r = await api('/api/store/search?' + p); if (my !== seq) return;
    if (!next) wall.replaceChildren();
    const got = arr(r).filter(m => !Q.base || !m.base || String(m.base).toLowerCase().replace(/[\s.]/g, '').includes(Q.base.toLowerCase().replace(/[\s.]/g, '')));
    cursor = (r && r.cursor) || null; hits.push(...got); wall.append(...got.map(tile)); marks();
    end.textContent = hits.length ? '' : '그런 건 안 보입니다';
    if (r && r.note) help(end, r.note, () => hunt());
  } catch (e) { if (my !== seq) return; if (!next) wall.replaceChildren(); help(end, e.message, () => hunt(next)); }
  busy = false;
}
function tile(m) {
  const n = el(`<article class="tile" data-ref="${esc(m.ref)}"><button class="face-btn">${pic(m.thumb, m) || plate(m)}<span class="tag">${esc(kindRow(m.kind)[1])}</span>
    <span class="foot"><b>${esc(m.name || m.ref)}</b><span class="by">${esc([m.by, SITE[m.site]].filter(Boolean).join(' · '))}</span><span class="nums">${m.base ? `<i>${esc(m.base)}</i>` : ''}${m.size ? `<i>${esc(size(m.size))}</i>` : ''}<i>${icon('down')}${count(m.downloads)}</i><i>${icon('heart')}${count(m.likes)}</i></span></span></button>
    <button class="take"></button></article>`);
  n._m = m;
  n.firstElementChild.onclick = () => showItem(m); n.querySelector('.take').onclick = () => m.have ? go('#/shelf') : take(m, null, true); return n;
}
const go = h => { location.hash = h; };
const jobOf = m => [...J.values()].findLast(j => (m._job != null && j.id === m._job) || (j.ref && m.ref && j.ref.split('@')[0] === m.ref.split('@')[0]) || (j.name && (j.name === m.name || j.name.startsWith(m.name + " "))));
function marks() {
  if (!built) return;
  store.querySelectorAll('.tile .take').forEach(b => { const m = b.parentNode._m; if (!m) return; const j = jobOf(m), s = j && stOf(j), t = m.have ? '가지고 있음' : j && !isOver(j) ? (s === 'pause' ? '멈춰 둠' : rowOf(j).pc + '%') : '받아서 끼우기'; if (b.textContent !== t) b.textContent = t; b.classList.toggle('got', !!m.have); b.disabled = !m.have && !!j && !isOver(j); });
}
async function take(m, file, use) {
  try {
    const r = await api('/api/store/get', 'POST', { site: m.site, ref: m.ref, ...(file ? { file } : {}), use: !!use }); const j = r && (r.job || r); if (j && j.id != null && j.id !== m.ref) { m._job = j.id; job({ name: m.name, ref: m.ref, got: 0, total: m.size, state: 'queue', ...j }); } else jobsNow(); return true;
  } catch (e) { toast(e.message); return false; }
}

/* 자세히 */
const D = $('item'); let shot = 0;
D.addEventListener('click', e => { if (e.target === D) D.close(); });
async function showItem(m) {
  D.innerHTML = `<div class="it"><button class="ib it-x" aria-label="닫기">${icon('close')}</button><div class="it-pics"><div class="it-big">${pic(m.thumb, m) || plate(m)}</div></div><div class="it-side"><h2>${esc(m.name || m.ref)}</h2><p class="by">${esc([m.by, SITE[m.site]].filter(Boolean).join(' · '))}</p><div class="it-wait"><div id="itRun"></div></div></div></div>`;
  D.querySelector('.it-x').onclick = () => D.close(); if (!D.open) D.showModal();
  const my = ++shot; let r; try { r = await api('/api/store/item?' + new URLSearchParams({ site: m.site, ref: m.ref })); } catch (e) { if (my === shot) help(D.querySelector('.it-wait'), e.message, () => showItem(m)); return; }
  if (my !== shot || !D.open) return; const d = { ...m, ...(r.item || {}), ...r }; paintItem(d, m);
}
function paintItem(d, m) {
  const vs = arr(d.versions), side = D.querySelector('.it-side'); let vi = 0, file = null;
  const pics = v => { const l = [...arr(v && (v.images || v.pics)), ...arr(d.images || d.examples || d.pics)].map(x => typeof x === 'string' ? { url: x } : { ...x, url: x.url || x.src }).filter(x => x.kind !== 'video').map(x => ({ ...x, url: seen(x.url) })).filter(x => x.url); return l.length ? l.filter((x, i) => l.findIndex(y => y.url === x.url) === i) : seen(d.thumb) ? [{ url: seen(d.thumb) }] : []; };
  const draw = () => {
    const v = vs[vi] || null, files = arr((v && v.files) || d.files), sets = (v && (v.settings || v.recommended)) || d.settings || d.recommended || d.advice, trig = arr((v && v.trigger) || d.trigger).flatMap(x => String(x).split(/,\s*/)).filter(Boolean), P = pics(v);
    const rank = f => ({ '좋음': 0, '빠듯': 1, '큼': 2 }[f.fits] ?? 1);
    if (!file || !files.includes(file)) file = files.find(f => f.pick || f.best) || [...files].sort((a, b) => rank(a) - rank(b) || (b.size || 0) - (a.size || 0))[0] || null;
    const big = D.querySelector('.it-pics'); big.innerHTML = `<div class="it-big">${P[0] ? `<button aria-label="크게 보기">${pic(P[0].url, { ...d, big: 1 })}</button>` : plate(d)}</div>${P.length > 1 ? `<div class="it-strip">${P.slice(0, 24).map((x, i) => `<button aria-label="예시 ${i + 1}" ${i ? '' : 'aria-current="true"'}><img src="${esc(x.url)}" alt="" loading="lazy"></button>`).join('')}</div>` : ''}`;
    let at = 0; const bb = big.querySelector('.it-big button'); if (bb) bb.onclick = () => dispatchEvent(new CustomEvent('house:zoom', { detail: { list: P, at } }));
    big.querySelectorAll('.it-strip button').forEach((b, i) => { b.onclick = () => { at = i; bb.firstChild.src = P[i].url; big.querySelectorAll('.it-strip button').forEach(x => x.toggleAttribute('aria-current', false)); b.setAttribute('aria-current', 'true'); }; });
    const pairs = sets && typeof sets === 'object' && !Array.isArray(sets) ? Object.entries(sets).filter(([, x]) => x != null && x !== '') : [];
    side.innerHTML = `<h2>${esc(d.name || d.ref)}</h2><p class="by">${esc([d.by, SITE[d.site]].filter(Boolean).join(' · '))}</p>
      <p class="facts">${[kindRow((v && v.kind) || d.kind)[1], (v && v.base) || d.base, d.downloads != null && `받은 수 ${count(d.downloads)}`, d.licence].filter(Boolean).map(x => `<span>${esc(x)}</span>`).join('')}</p>
      ${vs.length > 1 ? `<label class="pick full"><span>판</span><select>${vs.map((x, i) => `<option value="${i}" ${i === vi ? 'selected' : ''}>${esc(x.name || x.id)}</option>`).join('')}</select></label>` : ''}
      ${files.length ? `<h3>파일</h3><div class="files" role="radiogroup" aria-label="파일">${files.map((f, i) => `<button role="radio" aria-checked="${f === file}" data-i="${i}"><span class="fn">${esc(nameOf(f.file || f.name))}</span><span class="fs">${esc(size(f.size))}</span>${f.fits ? `<span class="fit f${rank(f)}">${esc(f.fits)}</span>` : ''}${f.why ? `<small>${esc(f.why)}</small>` : ''}</button>`).join('')}</div>` : ''}
      ${pairs.length || (typeof sets === 'string' && sets) ? `<h3>추천 설정</h3>${pairs.length ? `<dl>${pairs.map(([k, x]) => `<div><dt>${esc(SET[k] || k)}</dt><dd>${esc(Array.isArray(x) ? x.join(', ') : x)}</dd></div>`).join('')}</dl>` : `<p class="desc">${esc(sets)}</p>`}` : ''}
      ${trig.length ? `<h3>부르는 말</h3><div class="trig">${trig.map(t => `<button data-t="${esc(t)}">${esc(t)}${icon('copy')}</button>`).join('')}</div>` : ''}
      ${d.desc || d.description || d.note ? `<h3>소개</h3><div class="desc md">${blocks(String(d.desc || d.description || d.note).slice(0, 6000)).join('')}</div>` : ''}
      <div class="it-act">${d.have ? '<button class="solid" data-a="shelf">내 모델에서 보기</button>' : '<button class="solid" data-a="use">받아서 끼우기</button><button class="ghost" data-a="get">받기만</button>'}</div>`;
    const sel = side.querySelector('select'); if (sel) sel.onchange = () => { vi = +sel.value; file = null; draw(); };
    side.querySelectorAll('.files button').forEach(b => { b.onclick = () => { file = files[+b.dataset.i]; side.querySelectorAll('.files button').forEach(x => x.setAttribute('aria-checked', x === b)); }; });
    side.querySelectorAll('[data-t]').forEach(b => { b.onclick = async () => { if (await clip(b.dataset.t)) { b.classList.add('ok'); setTimeout(() => b.classList.remove('ok'), 1200); } }; });
    side.querySelectorAll('[data-a]').forEach(b => { b.onclick = async () => { if (b.dataset.a === 'shelf') { D.close(); go('#/shelf'); return; } b.disabled = true; const x = hits.find(h => h.ref === m.ref) || { ...m, ...d }; const c = { ...x, ref: v ? String(d.ref || m.ref).split('@')[0] + '@' + v.id : d.ref || m.ref }; if (await take(c, file && (file.file || file.name), b.dataset.a === 'use')) { x._job = c._job; marks(); D.close(); } b.disabled = false; }; });
  };
  draw();
}

/* 내 모델 --------------------------------------------------------------- */
let shelf = [], sets = [], slotNow = null; const page = $('shelf'); let held = null;
async function loadShelf() { try { const r = await api('/api/shelf'); shelf = arr(r.items || r); if (r.slots) slotNow = r.slots; } catch (e) {} setTimeout(cardMarks, 0); arr(slotNow && slotNow.loras).forEach(l => { const m = shelf.find(x => usedBy(x).includes('loras') && (x.key === l.key || x.name === l.name)); if (m) m.strength = l.strength; }); }
async function loadSets() { try { sets = arr(await api('/api/sets')); } catch (e) { sets = []; } paintSets(); }
const inSlot = s => shelf.filter(m => usedBy(m).includes(s) && !away.has(m.id)), away = new Set();
const slotsFor = m => SLOTS.filter(s => s[3].includes(kid(m.kind)));
async function plug(m, slot, body = {}) {
  try { const r = await api(`/api/shelf/${encodeURIComponent(m.id)}/use`, 'POST', { slot, ...body }); if (r && r.job) { job(r.job); toast(r.text || `${m.name} 끼우는 중`); return true; } if (!body.off && slot !== 'loras') shelf.forEach(x => { if (x !== m) x.used_by = usedBy(x).filter(s => s !== slot); }); const u = usedBy(m).filter(s => s !== slot); if (!body.off) u.push(slot); m.used_by = u; await loadShelf(); paintShelf(); if (slot === 'brain') dispatchEvent(new Event('house:brain')); return true; }
  catch (e) { toast(e.message); return false; }
}
async function unplug(m, slot) { if (await plug(m, slot, { off: true })) toast(`${m.name} 뺐습니다`, { undo: () => plug(m, slot, slot === 'loras' && m.strength != null ? { strength: m.strength } : {}) }); }
function remove(m) {
  away.add(m.id); paintShelf();
  toast(`${m.name} 치웠습니다`, { undo: () => { away.delete(m.id); paintShelf(); }, after: async () => { try { await api(`/api/shelf/${encodeURIComponent(m.id)}/remove`, 'POST', {}); shelf = shelf.filter(x => x.id !== m.id); hits.forEach(h => { if (h.name === m.name) h.have = false; }); } catch (e) { toast(e.message); } away.delete(m.id); paintShelf(); marks(); } });
}
function rename(m, n) {
  const b = n.querySelector('.foot b'), i = el('<input class="field" aria-label="이름표">'); i.value = m.name; const f = n.querySelector('.face-btn'); f.after(i); i.focus(); i.select(); let over = false;
  const end = async ok => { if (over) return; over = true; const t = i.value.trim(); i.remove(); sig = ''; if (ok && t && t !== m.name) { const old = m.name; m.name = b.textContent = t; try { await api('/api/shelf/' + encodeURIComponent(m.id), 'PATCH', { name: t }); paintShelf(); } catch (e) { m.name = b.textContent = old; toast(e.message); } } };
  i.onkeydown = e => { if (e.isComposing) return; if (e.key === 'Enter') end(true); if (e.key === 'Escape') { e.stopPropagation(); end(false); } }; i.onblur = () => end(true);
}
function cardMenu(m, n, at) {
  const used = usedBy(m), it = []; const ss = slotsFor(m); if (ss.length) it.push(['', '끼울 자리']);
  ss.forEach(s => used.includes(s[0]) ? s[0] !== 'brain' && it.push(['check', s[1] + '에서 빼기', () => unplug(m, s[0])]) : it.push([s[2], s[1], () => plug(m, s[0], s[0] === 'loras' ? { strength: m.strength ?? .8 } : {}).then(ok => ok && say(`${s[1]} 자리에 끼웠습니다`))]));
  if (kid(m.kind) === 'lora' && m.fits === false) { if (m.swap) it.push(['image', `${m.swap.name} 와 함께 끼우기`, () => plug(m, 'loras', { with: m.swap.id, strength: m.strength ?? .8 })]); else if (m.find) it.push(['store', '맞는 그림 모델 찾기', () => seek(kid(m.find.kind), m.find.q)]); }
  if (m.ask_kind) it.push(['brush', '계열 고르기', () => setTimeout(() => menu(at, FAMILY.map(f => ['', f, () => plug(m, ss[0][0], { kind: m.kind, family: f })])), 0)]);
  if (kid(m.kind) === 'image') it.push(['image', '견본 새로 그리기', () => dispatchEvent(new CustomEvent('house:ask', { detail: `「${m.name}」 모델로 견본 한 장 그려서 표지로 걸어 줘` }))]);
  it.push(['', '모델'], ['pen', '이름 바꾸기', () => rename(m, n)], ['bin', '치우기', () => remove(m)]); menu(at, it);
}
let setText = '', setOn = false; // 적던 이름은 진열장이 새로 그려져도 남는다
function paintSets() {
  const b = page.querySelector('.sets'); if (!b) return;
  b.replaceChildren(...sets.map(s => { const n = el(`<button class="set${s.on || s.used || s.current ? ' on' : ''}">${icon('layers')}<span>${esc(s.name)}</span></button>`); n.oncontextmenu = e => { e.preventDefault(); menu(n, [['bin', '지우기', async () => { try { await api('/api/sets/' + encodeURIComponent(s.id), 'DELETE'); loadSets(); } catch (x) { toast(x.message); } }]]); }; n.onclick = async () => { n.disabled = true; try { await api(`/api/sets/${encodeURIComponent(s.id)}/use`, 'POST', {}); sets.forEach(x => { x.on = x === s; }); await loadShelf(); paintShelf(); await loadSets(); dispatchEvent(new Event("house:brain")); toast(`「${s.name}」 한 벌로 갈아입었습니다`); } catch (e) { toast(e.message); } n.disabled = false; }; return n; }));
  const add = el(`<form class="set new">${icon('plus')}<input placeholder="지금 한 벌 저장" aria-label="한 벌 이름" maxlength="40"></form>`); const i = add.lastChild; i.value = setText; i.oninput = () => { setText = i.value; }; i.onfocus = () => { setOn = true; }; i.onblur = () => { if (i.isConnected) setOn = false; }; if (setOn) requestAnimationFrame(() => i.isConnected && i.focus({ preventScroll: true }));
  add.onsubmit = async e => { e.preventDefault(); const name = i.value.trim(); if (!name) { i.focus(); return; } try { await api('/api/sets', 'POST', { name }); i.value = setText = ''; await loadSets(); toast(`「${name}」 저장했습니다`); } catch (x) { toast(x.message); } }; b.append(add);
}
// 같은 모습이면 다시 그리지 않는다. 막대를 끄는 손 밑에서 화면이 바뀌지 않게.
let sig = ''; const sigOf = () => JSON.stringify([shelf, [...away]]);
function paintShelf() {
  const list = shelf.filter(m => !away.has(m.id)), top = page.scrollTop, sum = list.reduce((a, m) => a + (+m.size || 0), 0);
  if (page.contains(document.activeElement) && document.activeElement.matches('input:not([type=range])')) return;
  if (page.querySelector('input[type=range]:active') || held) return;
  const now = sigOf(); if (now === sig && page.firstChild) return; sig = now;
  page.innerHTML = `<div class="inner"><div class="hall"><h1>내 모델</h1><p class="total">${list.length}개${sum ? ' · ' + size(sum) : ''}</p>${list.some(m => kid(m.kind) === 'image' && !m.thumb) ? '<button class="ghost samples">견본 그리기</button>' : ''}</div><div class="sets"></div><div class="bays"></div><div class="racks"></div></div>`;
  const sm = page.querySelector('.samples'); if (sm) sm.onclick = () => dispatchEvent(new CustomEvent('house:ask', { detail: '사진이 없는 그림 모델마다 견본을 한 장씩 그려서 표지로 걸어 줘' }));
  const bays = page.querySelector('.bays');
  SLOTS.forEach(([id, name, ic, kinds]) => {
    const ms = inSlot(id), multi = id === 'loras', m = ms[0];
    const n = el(multi ? `<section class="bay loras" data-slot="loras"><h3>${name}</h3><div class="lora-list"></div></section>` : `<section class="bay${m ? ' full' : ''}" data-slot="${id}"><button class="niche" aria-label="${esc(name)} ${m ? esc(m.name) : '비어 있음'}">${m ? pic(m.thumb, m) || plate(m) : `<span class="void">${icon(ic)}</span>`}</button><h3>${name}</h3><p>${m ? esc(m.name) : '비어 있음'}</p></section>`);
    if (multi) {
      const L = n.lastChild; ms.forEach(x => {
        const w = +(x.strength ?? .8), r = el(`<div class="lora"><span class="th">${pic(x.thumb, x) || icon('layers')}</span><b>${esc(x.name)}</b><input type="range" min="0" max="2" step="0.05" value="${w}" aria-label="${esc(x.name)} 세기"><output>${w.toFixed(2)}</output><button class="ib" aria-label="빼기">${icon('close')}</button></div>`);
        const g = r.querySelector('input'), o = r.querySelector('output'), fill = () => g.style.setProperty('--p', g.value / 2 * 100 + '%'); fill();
        g.oninput = () => { o.textContent = (+g.value).toFixed(2); fill(); }; g.onchange = async () => { x.strength = +g.value; sig = sigOf(); try { await api(`/api/shelf/${encodeURIComponent(x.id)}/use`, 'POST', { slot: 'loras', strength: x.strength }); } catch (e) { toast(e.message); } };
        r.querySelector('.ib').onclick = () => unplug(x, 'loras'); if (x.fits === false) { const s = el(`<small>${esc(x.fits_to || '지금 모델')} 와 계열이 달라 쉬는 중 <button>${x.swap ? esc(x.swap.name) + ' 로 바꾸기' : '맞는 모델 찾기'}</button></small>`); s.lastChild.onclick = () => x.swap ? plug(x, 'loras', { with: x.swap.id, strength: x.strength ?? .8 }) : seek(kid((x.find || {}).kind || 'image'), (x.find || {}).q); r.append(s); } L.append(r);
      });
      const add = el(`<button class="lora add">${icon('plus')}LoRA 끼우기</button>`); add.onclick = () => choose('loras', kinds, add); L.append(add);
    } else n.firstChild.onclick = () => choose(id, kinds, n.firstChild, m);
    n.ondragover = e => { if (held && kinds.includes(kid(held.kind))) { e.preventDefault(); n.classList.add('over'); } }; n.ondragleave = e => { if (!n.contains(e.relatedTarget)) n.classList.remove('over'); };
    n.ondrop = e => { e.preventDefault(); n.classList.remove('over'); if (held) plug(held, id, multi ? { strength: held.strength ?? .8 } : {}); };
    bays.append(n);
  });
  const racks = page.querySelector('.racks'), groups = new Map(); list.forEach(m => { const k = kid(m.kind); groups.has(k) ? groups.get(k).push(m) : groups.set(k, [m]); });
  [...groups].sort((a, b) => rankOf(a[0]) - rankOf(b[0])).forEach(([k, ms]) => {
    const g = el(`<section class="rack"><h2>${esc(kindRow(k)[1])}<span>${ms.length}</span></h2><div class="wall"></div></section>`);
    ms.forEach(m => {
      const u = usedBy(m).map(s => (SLOTS.find(x => x[0] === s) || [])[1]).filter(Boolean);
      const n = el(`<article class="tile mine" draggable="true"><button class="face-btn" aria-haspopup="menu" aria-expanded="false">${pic(m.thumb, m) || plate(m)}${u.length ? `<span class="tag on">${esc(u.join(', '))}</span>` : ''}<span class="foot"><b>${esc(m.name)}</b><span class="nums"><i>${esc(size(m.size))}</i>${m.base ? `<i>${esc(m.base)}</i>` : ''}${m.trigger && String(m.trigger).length ? `<i class="tr">${esc(arr(m.trigger).join(', '))}</i>` : ''}</span></span></button></article>`);
      n.firstChild.onclick = () => cardMenu(m, n, n.firstChild);
      n.ondragstart = e => { held = m; e.dataTransfer.effectAllowed = 'copy'; e.dataTransfer.setData('text/x-model', String(m.id)); n.classList.add('held'); page.classList.add('holding'); SLOTS.forEach(s => page.querySelector(`[data-slot="${s[0]}"]`).classList.toggle('can', s[3].includes(kid(m.kind)))); };
      n.ondragend = () => { held = null; setTimeout(paintShelf, 60); n.classList.remove('held'); page.classList.remove('holding'); page.querySelectorAll('.can,.over').forEach(x => x.classList.remove('can', 'over')); }; g.lastChild.append(n);
    }); racks.append(g);
  });
  paintSets(); page.scrollTop = top;
}
function seek(kind, q) {
  Q.kind = kind; Q.q = q || ''; const was = built; if (!built) buildStore(); store.querySelector('.hunt input').value = Q.q; store.querySelectorAll('[data-kind]').forEach(b => b.setAttribute('aria-checked', b.dataset.kind === Q.kind)); if (was) hunt(); go('#/store');
}
addEventListener('house:hunt', e => { const v = String(e.detail || ''); seek('', urlish(v) ? '' : v); if (urlish(v)) byUrl(v); });
function choose(slot, kinds, at, now) {
  const ms = shelf.filter(m => !away.has(m.id) && kinds.includes(kid(m.kind)) && !usedBy(m).includes(slot)), it = ms.map(m => ['', m.name, () => plug(m, slot, slot === 'loras' ? { strength: m.strength ?? .8 } : {})]);
  if (now) slot !== 'brain' && it.push(['close', '빼기', () => unplug(now, slot)]); if (kinds[0] !== 'voice') it.push(['store', '창고에서 찾기', () => seek(kinds[0], '')]); menu(at, it);
}

// 대화 안의 모델 카드. 가진 것은 눌러서 끼우고, 창고 것은 눌러서 자세히 본다.
function cards(list) {
  const box = el('<div class="pickers" role="list"></div>');
  list.forEach(c => {
    const now = () => (c.mine && shelf.find(x => x.id === c.id)) || c, m = now();
    const n = el(`<div class="picker" role="listitem"><button class="face-btn">${pic(m.thumb, m) || plate(m)}<span class="tag"></span><span class="foot"><b>${esc(m.name || m.ref)}</b><span class="nums"><i>${esc(kindRow(m.kind)[1])}</i>${m.base ? `<i>${esc(m.base)}</i>` : ''}${m.size ? `<i>${esc(size(m.size))}</i>` : ''}</span></span></button><button class="plugit"></button></div>`), b = n.lastChild;
    n._mark = () => { const x = now(), u = c.mine ? usedBy(x).map(s => (SLOTS.find(y => y[0] === s) || [])[1]).filter(Boolean) : []; n.classList.toggle('on', !!u.length); const t = n.querySelector('.tag'); t.textContent = u.join(', '); t.hidden = !u.length; b.textContent = c.mine ? (u.length ? '자리 바꾸기' : '끼우기') : c.have || hits.some(h => h.ref === c.ref && h.have) ? '이미 있음' : '받기'; };
    const act = async () => {
      if (!c.mine) { showItem(c); return; }
      if (!shelf.length) await loadShelf(); const x = shelf.find(y => y.id === c.id); if (!x) { toast('지금은 없는 모델입니다'); return; }
      const ss = slotsFor(x), used = usedBy(x), put = s => plug(x, s[0], s[0] === 'loras' ? { strength: x.strength ?? .8 } : {}).then(ok => ok && toast(`${x.name} · ${s[1]} 자리에 끼웠습니다`));
      if (ss.length === 1 && !used.length) { put(ss[0]); return; }
      menu(b, ss.map(s => used.includes(s[0]) ? ['check', s[1] + '에서 빼기', () => unplug(x, s[0])] : [s[2], s[1] + ' 자리에', () => put(s)]));
    };
    n.firstChild.onclick = () => { const x = now(); if (!c.mine) showItem(c); else if (here(x.thumb)) dispatchEvent(new CustomEvent('house:zoom', { detail: { url: x.thumb, name: x.name } })); else act(); };
    b.onclick = act; n._mark(); box.append(n);
  });
  return box;
}
const cardMarks = () => document.querySelectorAll('.picker').forEach(n => n._mark && n._mark());

export const Store = {
  cards,
  start() { tries = 0; stream(); loadShelf(); },
  stop() { if (es) es.close(); es = null; clearTimeout(stream.t); J.clear(); paintJobs(); view = ''; },
  async open(v) { view = v; if (v === 'store') { if (!built) buildStore(); if (matchMedia('(hover:hover)').matches) store.querySelector('.hunt input').focus({ preventScroll: true }); } else if (v === 'shelf') { paintShelf(); await loadShelf(); paintShelf(); loadSets(); } }
};
