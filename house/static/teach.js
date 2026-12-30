// 가르치기. 가르친 것과 저절로 배운 것이 같은 카드로 놓인다.
import { icon } from './icons.js';
import { esc } from './md.js';
import { $, el, api, arr, toast, upload } from './ui.js';
const page = $('teach'); let kind = 'remember', list = [], tab = '', q = '', built = false; const away = new Set();
const self = x => /self|auto|스스로|저절로/i.test(String(x.source || x.from || ''));
const isFile = x => !!x.path || /folder|file|doc|자료|파일/i.test(String(x.kind || ''));
const KIND = { remember: '기억할 것', way: '일하는 법', taste: '취향', steps: '하는 순서', folder: '자료',  file: '자료' };
// 순서 카드에서 확실하지 않은 줄은 눈에 띄게
const HOW = { remember: '알아 두었으면 하는 것', way: '이럴 때는 이렇게', taste: '좋아하시는 것', steps: '화면 녹화를 여기에 놓거나, 사용법 영상 링크를 붙이거나, 하는 순서를 한 줄씩\n열기 suno.com/create\n넣기 「Lyrics」 ← {가사}\n누르기 「Create」' };
const lines = x => x.kind === 'steps' ? String(x.text).split('\n').map(t => /확실하지 않음/.test(t) ? `<mark>${esc(t)}</mark>` : esc(t)).join('\n') : esc(x.text);
const date = t => { const d = new Date(typeof t === 'number' ? (t < 1e12 ? t * 1000 : t) : t); return Number.isNaN(+d) ? '' : `${d.getMonth() + 1}월 ${d.getDate()}일`; };
async function load() { try { list = arr(await api('/api/learned')); paint(); } catch (e) { toast(e.message); } }
function build() {
  built = true;
  page.innerHTML = `<div class="inner"><div class="hall"><h1>가르치기</h1>
    <form class="tell"><textarea rows="2" placeholder="알아 두었으면 하는 것" aria-label="가르칠 것"></textarea><div class="bar"><button type="button" class="ghost file">${icon('clip')}자료 넣기</button><input type="file" multiple hidden><div class="what" role="radiogroup" aria-label="종류"><button type="button" role="radio" data-w="remember" aria-checked="true">기억할 것</button><button type="button" role="radio" data-w="way" aria-checked="false">일하는 법</button><button type="button" role="radio" data-w="taste" aria-checked="false">취향</button><button type="button" role="radio" data-w="steps" aria-checked="false">하는 순서</button></div><span class="grow"></span><button class="solid" disabled>가르치기</button></div></form></div>
    <div class="sift"><div class="tabs" role="radiogroup" aria-label="배운 길">${[['', '모두'], ['me', '가르친 것'], ['self', '저절로 배운 것']].map(([v, t]) => `<button role="radio" data-tab="${v}" aria-checked="${v === tab}">${t}<sup></sup></button>`).join('')}</div><label class="find">${icon('search')}<input type="search" placeholder="찾기" aria-label="배운 것 찾기"></label></div>
    <div class="cards"></div><p class="wall-end"></p></div><div class="drop-here" aria-hidden="true"><p>여기에 놓으면 배웁니다</p></div>`;
  const f = page.querySelector('.tell'), t = f.querySelector('textarea'), b = f.querySelector('.solid'), file = f.querySelector('input');
  t.oninput = () => { b.disabled = !t.value.trim(); t.style.height = 'auto'; t.style.height = t.scrollHeight + 'px'; };
  t.onkeydown = e => { if (e.key === 'Enter' && kind !== 'steps' && !e.shiftKey && !e.isComposing && e.keyCode !== 229 && !matchMedia('(hover:none)').matches) { e.preventDefault(); f.requestSubmit(); } };
  f.onsubmit = async e => { e.preventDefault(); const v = t.value.trim(); if (!v) return; b.disabled = true; try { await api('/api/learned', 'POST', { text: v, kind }); t.value = ''; t.style.height = ''; await load(); } catch (x) { toast(x.message); b.disabled = false; } t.focus(); };
  f.querySelector('.what').onclick = e => { const w = e.target.dataset.w; if (!w) return; kind = w; f.querySelectorAll('[data-w]').forEach(n => n.setAttribute('aria-checked', n.dataset.w === w)); t.placeholder = HOW[w]; t.rows = w === 'steps' ? 5 : 2; };
  f.querySelector('.file').onclick = () => file.click(); file.onchange = () => { files([...file.files]); file.value = ''; };
  page.addEventListener('click', e => { const x = e.target.closest('[data-tab]'); if (x) { tab = x.dataset.tab; page.querySelectorAll('[data-tab]').forEach(n => n.setAttribute('aria-checked', n === x)); paint(); } });
  page.querySelector('.find input').oninput = e => { q = e.target.value.trim().toLowerCase(); paint(); };
  let d = 0; const has = e => e.dataTransfer && [...e.dataTransfer.types].includes('Files');
  page.addEventListener('dragenter', e => { if (has(e)) { e.preventDefault(); d++; page.classList.add('drag'); } }); page.addEventListener('dragover', e => has(e) && e.preventDefault());
  page.addEventListener('dragleave', e => { if (has(e) && --d <= 0) { d = 0; page.classList.remove('drag'); } }); page.addEventListener('drop', e => { if (!has(e)) return; e.preventDefault(); d = 0; page.classList.remove('drag'); files([...e.dataTransfer.files]); });
}
async function files(fs) {
  for (const f of fs) {
    const c = el(`<article class="lesson busy"><span class="k">${/\.(mp4|webm|mov|mkv|m4v|avi)$/i.test(f.name) ? '하는 순서' : '자료'}</span><p>${icon('file')}${esc(f.name)}</p><u></u></article>`); page.querySelector('.cards').prepend(c);
    try { const r = await upload(f, f.name, p => { c.querySelector('u').style.width = p * 100 + '%'; }); await api('/api/learned', 'POST', { text: f.name, kind: 'folder', file: r.id }); } catch (e) { toast(`${f.name} · ${e.message}`); } c.remove();
  }
  load();
}
function paint() {
  const all = list.filter(x => !away.has(x.id)), n = { '': all.length, me: all.filter(x => !self(x)).length }; n.self = n[''] - n.me;
  page.querySelectorAll('[data-tab]').forEach(b => { b.lastElementChild.textContent = n[b.dataset.tab] || ''; });
  const show = all.filter(x => (!tab || (tab === 'self') === self(x)) && (!q || String(x.text).toLowerCase().includes(q))).sort((a, b) => (+b.time || Date.parse(b.time) || 0) - (+a.time || Date.parse(a.time) || 0));
  page.querySelector('.cards').replaceChildren(...show.map(card)); page.querySelector('.wall-end').textContent = show.length ? '' : q ? '그런 건 안 보입니다' : tab === 'self' ? '대화하며 배운 것이 여기에 놓입니다' : '아직 비어 있습니다';
}
function card(x) {
  const c = el(`<article class="lesson"><span class="k">${esc(x.label || KIND[x.kind] || x.kind || '기억할 것')}</span><p>${isFile(x) ? icon('file') : ''}${lines(x)}</p><footer><span>${[self(x) ? '저절로 배움' : '가르침', x.state, date(x.time)].filter(Boolean).join(' · ')}</span><button class="ib" aria-label="고치기">${icon('pen')}</button><button class="ib" aria-label="지우기">${icon('bin')}</button></footer></article>`), [ed, rm] = c.querySelectorAll('button');
  ed.onclick = () => {
    const t = el('<textarea class="area" aria-label="고칠 글"></textarea>'); t.value = x.text; c.querySelector('p').replaceWith(t); c.classList.add('edit'); t.style.height = t.scrollHeight + 4 + 'px'; t.focus(); let over = false;
    const end = async ok => { if (over) return; over = true; const v = t.value.trim(); if (ok && v && v !== x.text) { const old = x.text; x.text = v; try { await api('/api/learned/' + encodeURIComponent(x.id), 'PATCH', { text: v }); } catch (e) { x.text = old; toast(e.message); } } c.replaceWith(card(x)); };
    t.onblur = () => end(true); t.onkeydown = e => { if (e.isComposing || e.keyCode === 229) return; if (e.key === 'Enter' && (x.kind !== 'steps' || e.ctrlKey) && !e.shiftKey) { e.preventDefault(); end(true); } if (e.key === 'Escape') end(false); };
  };
  rm.onclick = () => { away.add(x.id); paint(); toast(`「${String(x.text).slice(0, 24)}」 지웠습니다`, { undo: () => { away.delete(x.id); paint(); }, after: async last => { try { await api('/api/learned/' + encodeURIComponent(x.id), 'DELETE', undefined, { keepalive: last }); list = list.filter(y => y.id !== x.id); } catch (e) { toast(e.message); } away.delete(x.id); paint(); } }); };
  return c;
}
addEventListener('house:learned', () => { if (built && $('stage').dataset.view === 'teach' && !page.querySelector('.lesson.edit')) load(); });
export const Teach = { open() { if (!built) build(); load(); if (matchMedia('(hover:hover)').matches) page.querySelector('textarea').focus({ preventScroll: true }); } };
