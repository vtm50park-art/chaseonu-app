// 보관함. 만든 것과 받은 것이 날짜마다 큰 사진 벽으로 걸린다. 말로 찾고, 누르면 크게 열어 바로 다음 일로 넘긴다.
import { icon } from './icons.js';
import { esc } from './md.js';
import { $, el, api, arr, toast, small, here, size, clip, menu } from './ui.js';
const page = $('archive'), KIND = [['', '모두'], ['image', '사진'], ['video', '영상'], ['audio', '소리'], ['text', '글'], ['doc', '문서'], ['got', '받은 것']];
const TOOL = { studio: '사진관', local: '이 PC', kling: '클링', dropshot: '드롭샷', topview: '탑뷰', elevenlabs: '일레븐랩스', upload: '올린 것' }, enc = encodeURIComponent;
let built = false, list = [], cursor = '', kind = '', word = '', day = '', shelf = null, shelves = [], trash = false, seq = 0, busy = false, late = 0;
const q = s => page.querySelector(s);
const ms = t => t < 1e12 ? t * 1000 : t;
const dayOf = t => { const d = new Date(ms(t)); d.setHours(0, 0, 0, 0); return +d; };
const dayName = d => { const n = new Date(); n.setHours(0, 0, 0, 0); const k = Math.round((+n - d) / 864e5), x = new Date(d); return k === 0 ? '오늘' : k === 1 ? '어제' : (x.getFullYear() !== n.getFullYear() ? x.getFullYear() + '년 ' : '') + `${x.getMonth() + 1}월 ${x.getDate()}일`; };

function build() {
  built = true;
  page.innerHTML = `<div class="inner"><div class="hall"><h1>보관함</h1>
    <form class="hunt" role="search">${icon('search')}<input type="search" placeholder="지난주에 만든 밤바다 영상" aria-label="말로 찾기" enterkeyhint="search" autocomplete="off"><button class="solid">찾기</button></form></div>
    <div class="ar-shelves" aria-label="책꽂이"></div>
    <div class="ar-bar"><div class="tabs" role="radiogroup" aria-label="종류">${KIND.map(([v, t]) => `<button role="radio" data-k="${v}" aria-checked="${v === ''}">${t}</button>`).join('')}</div><button class="ib" data-more aria-label="더 보기" aria-haspopup="menu">${icon('more')}</button></div>
    <div class="ar-days" aria-label="날짜"></div><div class="ar-wall"></div><p class="wall-end"></p></div>`;
  const f = q('.hunt'), i = f.querySelector('input');
  f.onsubmit = e => { e.preventDefault(); word = i.value.trim(); day = ''; load(); };
  i.oninput = () => { clearTimeout(late); late = setTimeout(() => { if (i.value.trim() !== word) { word = i.value.trim(); day = ''; load(); } }, 420); };
  q('.tabs').onclick = e => { const b = e.target.closest('[data-k]'); if (!b) return; kind = b.dataset.k; q('.tabs').querySelectorAll('button').forEach(x => x.setAttribute('aria-checked', x === b)); load(); };
  q('[data-more]').onclick = e => menu(e.currentTarget, [['plus', '책꽂이 만들기', newShelf], [trash ? 'left' : 'bin', trash ? '보관함으로' : '치운 것 보기', () => { trash = !trash; load(); }]]);
  q('.ar-days').onclick = e => { const b = e.target.closest('[data-day]'); if (!b) return; day = day === b.dataset.day ? '' : b.dataset.day; load(); };
  new IntersectionObserver(es => es[0].isIntersecting && cursor && !busy && load(true), { root: page, rootMargin: '600px' }).observe(q('.wall-end'));
}
const url = more => { const p = new URLSearchParams({ n: 60 }); if (word) p.set('q', word); if (kind) p.set('kind', kind); if (day) p.set('day', day); if (shelf) p.set('shelf', shelf.id); if (trash) p.set('trash', 1); if (more) p.set('cursor', cursor); return '/api/archive?' + p; };
async function load(more) {
  if (!built) return; const my = ++seq; busy = true; page.classList.add('finding');
  try { const r = await api(url(more)); if (my !== seq) return; list = more ? [...list, ...arr(r.items)] : arr(r.items); cursor = r.cursor || ''; paint(); }
  catch (e) { if (my === seq) { q('.wall-end').innerHTML = `<span>${esc(e.message)}</span><button class="ghost">다시</button>`; q('.wall-end button').onclick = () => load(more); } }
  finally { if (my === seq) { busy = false; page.classList.remove('finding'); } }
}
async function loadShelves() { try { shelves = arr(await api('/api/shelves')); } catch (e) { return; } paintShelves(); }
function paintShelves() {
  const b = q('.ar-shelves'); b.hidden = !shelves.length; if (b.querySelector('input')) return;
  b.replaceChildren(...shelves.map(s => { const n = el(`<button class="ar-shelf" aria-pressed="${!!shelf && shelf.id === s.id}">${here(s.thumb) ? `<img src="${esc(small(s.thumb, 240))}" alt="" loading="lazy">` : ''}<span><b>${esc(s.name)}</b><small>${esc([s.label, s.count + '개'].filter(Boolean).join(' · '))}</small></span></button>`); n.onclick = () => { shelf = shelf && shelf.id === s.id ? null : s; paintShelves(); load(); }; return n; }));
}
function newShelf() {
  const b = q('.ar-shelves'); b.hidden = false; const f = el('<form class="ar-new"><input class="field" maxlength="40" placeholder="책꽂이 이름" aria-label="책꽂이 이름"><button class="solid">만들기</button></form>'); b.prepend(f); f.firstChild.focus();
  f.onsubmit = async e => { e.preventDefault(); const name = f.firstChild.value.trim(); if (!name) return; try { await api('/api/shelves', 'POST', { name }); f.remove(); loadShelves(); } catch (x) { toast(x.message); } };
  f.onkeydown = e => { if (e.key === 'Escape') { f.remove(); paintShelves(); } };
}
const label = x => TOOL[x.tool] || x.tool || (x.from === 'got' ? '받은 것' : '');
function tile(x, at) {
  const pic = here(x.thumb) || (x.kind === 'image' && here(x.url)), n = el(`<button class="ar k-${esc(x.kind)}${at === 0 && pic && /image|video/.test(x.kind) && !word ? ' lead' : ''}" data-id="${x.id}">${pic ? `<img src="${esc(small(pic, at === 0 ? 720 : 420))}" alt="" loading="lazy" decoding="async">` : `<span class="ar-ic">${icon({ audio: 'voice', video: 'video' }[x.kind] || 'file')}</span>`}${x.kind === 'video' ? `<i class="ar-play">${icon('play')}</i>` : ''}<span class="ar-t"><b>${esc(x.title)}</b>${!pic && x.line ? `<small>${esc(x.line)}</small>` : ''}</span></button>`);
  n.onclick = () => openItem(x.id); return n;
}
function paint() {
  const w = q('.ar-wall'), f = document.createDocumentFragment(), days = [];
  if (word) { const g = el('<section class="ar-day"><div class="ar-grid"></div></section>'); list.forEach((x, i) => g.lastChild.append(tile(x, i + 1))); f.append(g); }
  else { let last = null, g = null, i = 0; for (const x of list) { const d = dayOf(x.time); if (d !== last) { last = d; i = 0; days.push(d); g = el(`<section class="ar-day" data-d="${d}"><h2>${dayName(d)}</h2><div class="ar-grid"></div></section>`); f.append(g); } g.lastChild.append(tile(x, i++)); } }
  w.replaceChildren(f);
  const D = q('.ar-days'); D.hidden = !!word || !days.length; if (!day) D.replaceChildren(...days.slice(0, 40).map(d => { const x = new Date(d), iso = `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`; return el(`<button data-day="${iso}">${dayName(d)}</button>`); }));
  D.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', b.dataset.day === day));
  q('.wall-end').textContent = list.length ? '' : word || kind || day || shelf ? '그런 건 안 보입니다' : trash ? '치운 것이 없습니다' : '사진관이나 대화에서 만든 것이 여기에 걸립니다';
}

/* 하나 열기 */
let dlg = null, item = null;
async function openItem(id) {
  let x; try { x = await api('/api/archive/' + id); } catch (e) { toast(e.message); return; }
  if (!dlg) { dlg = el('<dialog id="keep" aria-label="보관함에서 꺼내기"></dialog>'); document.body.append(dlg); dlg.onclose = () => { dlg.replaceChildren(); item = null; }; dlg.onclick = e => { if (e.target === dlg) dlg.close(); }; dlg.onkeydown = e => { if (/INPUT|TEXTAREA|VIDEO|AUDIO/.test(e.target.tagName)) return; if (e.key === 'ArrowLeft') step(-1); if (e.key === 'ArrowRight') step(1); }; }
  item = x; draw(); if (!dlg.open) dlg.showModal();
}
const step = d => { const i = list.findIndex(y => y.id === item.id), n = list[i + d]; if (i >= 0 && n) openItem(n.id); };
function draw() {
  const x = item, u = here(x.url), i = list.findIndex(y => y.id === x.id);
  const big = x.kind === 'image' && u ? `<img src="${esc(small(u, 1600))}" alt="${esc(x.title)}">` : x.kind === 'video' && u ? `<video src="${esc(u)}" controls playsinline autoplay muted loop></video>` : x.kind === 'audio' && u ? `<div class="kp-snd">${icon('voice')}<audio src="${esc(u)}" controls></audio></div>` : x.kind === 'text' && x.text ? `<pre class="kp-txt">${esc(x.text)}</pre>` : here(x.thumb) ? `<img src="${esc(here(x.thumb))}" alt="">` : `<div class="kp-snd">${icon('file')}</div>`;
  const chips = arr(x.tags).map(t => `<span class="tg">${esc(t)}<button aria-label="${esc(t)} 빼기" data-tag="${esc(t)}">${icon('close')}</button></span>`).join('');
  dlg.innerHTML = `<div class="kp"><div class="kp-big">${big}${i > 0 ? `<button class="ib nav l" aria-label="앞 것">${icon('left')}</button>` : ''}${i >= 0 && i < list.length - 1 ? `<button class="ib nav r" aria-label="다음 것">${icon('right')}</button>` : ''}</div>
   <div class="kp-side"><header><button class="ib kp-x" aria-label="닫기">${icon('close')}</button></header><textarea class="kp-title" rows="1" maxlength="80" aria-label="제목">${esc(x.title)}</textarea>${x.line ? `<p class="kp-line">${esc(x.line)}</p>` : ''}
   <p class="kp-by">${esc([label(x), x.model, size(x.size), new Date(ms(x.time)).toLocaleString('ko-KR', { month: 'long', day: 'numeric', hour: 'numeric', minute: '2-digit' })].filter(Boolean).join(' · '))}</p>
   ${x.trash ? '<div class="kp-do"><button class="solid" data-a="restore">되돌리기</button></div>' : `<div class="kp-do">${/image|video|audio/.test(x.kind) && u ? `<button class="solid" data-a="bench">${icon('film')}작업대로</button>` : ''}${x.kind === 'image' && u ? `<button class="ghost" data-a="studio">${icon('cam')}사진관으로</button>` : ''}${u ? `<button class="ghost" data-a="chat">${icon('clip')}대화에 붙이기</button>` : ''}</div>`}
   ${x.prompt ? `<section><h3>적은 글<button class="ib" data-a="copy" aria-label="복사">${icon('copy')}</button></h3><p class="kp-pr">${esc(x.prompt)}</p></section>` : ''}
   <section><h3>이름표</h3><div class="kp-tags">${chips}<input placeholder="더하기" aria-label="이름표 더하기" maxlength="40"></div></section>
   <section><h3>책꽂이</h3><div class="kp-sh">${shelves.map(s => `<button aria-pressed="${arr(x.shelves).some(y => y.id === s.id)}" data-s="${s.id}">${esc(s.name)}</button>`).join('') || '<small>오른쪽 위에서 책꽂이를 만들면 여기서 꽂습니다</small>'}</div></section>
   <footer>${u ? `<a class="ghost" href="${esc(u)}" download="${esc(x.title)}">${icon('save')}내려받기</a>` : ''}<button class="ghost" data-a="open">폴더 열기</button>${x.conv ? '<button class="ghost" data-a="conv">만든 대화로</button>' : ''}${x.trash ? '' : '<button class="ghost" data-a="trash">치우기</button>'}</footer></div></div>`;
  const t = dlg.querySelector('.kp-title'), fit = () => { t.style.height = 'auto'; t.style.height = t.scrollHeight + 'px'; }; requestAnimationFrame(fit); t.oninput = fit; t.onkeydown = e => { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); t.blur(); } }; t.onchange = () => patch({ title: t.value.trim() || x.title });
  const add = dlg.querySelector('.kp-tags input'); add.onkeydown = e => { if (e.key === 'Enter' && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); const v = add.value.trim(); if (v) patch({ tags: [...arr(x.tags), v] }, true); } };
  dlg.querySelector('.kp').onclick = async e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.matches('.kp-x')) dlg.close(); else if (b.matches('.l')) step(-1); else if (b.matches('.r')) step(1);
    else if (b.dataset.tag) patch({ tags: arr(x.tags).filter(y => y !== b.dataset.tag) });
    else if (b.dataset.s) { const id = +b.dataset.s, now = arr(x.shelves).map(y => y.id); await patch({ shelves: now.includes(id) ? now.filter(y => y !== id) : [...now, id] }); loadShelves(); }
    else go(b.dataset.a, x, b);
  };
}
async function patch(o, again) { try { const r = await api('/api/archive/' + item.id, 'PATCH', o); item = r.item || item; const i = list.findIndex(y => y.id === item.id); if (i >= 0) { Object.assign(list[i], { title: item.title, tags: item.tags, line: item.line }); const n = q(`[data-id="${item.id}"] .ar-t b`); if (n) n.textContent = item.title; } draw(); if (again) dlg.querySelector('.kp-tags input').focus(); } catch (e) { toast(e.message); } }
async function go(a, x, b) {
  const send = (k, d) => { dlg.close(); dispatchEvent(new CustomEvent(k, { detail: d })); };
  if (a === 'bench') send('house:bench', { url: x.url, path: x.path, name: x.title, kind: x.kind, from: { tool: x.tool || 'upload', prompt: x.prompt, model: x.model } });
  else if (a === 'studio') send('house:tostudio', { url: x.url, name: x.title });
  else if (a === 'chat') send('house:attach', { url: x.url, name: x.title });
  else if (a === 'conv') { dlg.close(); location.hash = '#/c/' + x.conv; }
  else if (a === 'copy') { if (await clip(x.prompt)) { b.innerHTML = icon('check'); setTimeout(() => { b.innerHTML = icon('copy'); }, 1400); } }
  else if (a === 'open') { try { await api(`/api/archive/${x.id}/open`, 'POST', {}); toast('이 PC 화면에 폴더를 열었습니다'); } catch (e) { toast(e.message); } }
  else if (a === 'trash' || a === 'restore') { try { await api(`/api/archive/${x.id}/${a}`, 'POST', {}); dlg.close(); load(); toast(a === 'trash' ? `「${x.title}」 치웠습니다` : `「${x.title}」 되돌렸습니다`, a === 'trash' ? { undo: async () => { try { await api(`/api/archive/${x.id}/restore`, 'POST', {}); load(); } catch (e) { toast(e.message); } } } : {}); } catch (e) { toast(e.message); } }
}
let soon = 0; const news = () => { if ($('stage').dataset.view !== 'archive') return; clearTimeout(soon); soon = setTimeout(() => { if (page.scrollTop < 500 && !(dlg && dlg.open)) load(); loadShelves(); }, 900); };
addEventListener('house:kept', news);
export const Archive = { open() { if (!built) build(); load(); loadShelves(); } };
