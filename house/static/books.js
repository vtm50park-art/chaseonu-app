// 긴 글. 왼쪽은 장과 설정집, 가운데는 책처럼 읽히는 원고, 오른쪽은 차선우. 쓰는 대로 흘러들고, 고른 문단만 다시 쓴다.
import { icon } from './icons.js';
import { esc } from './md.js';
import { $, el, api, arr, toast, menu, here, say } from './ui.js';
const page = $('books'), KIND = [['novel', '소설'], ['script', '대본'], ['book', '책'], ['essay', '수필']], ST = { empty: '', run: '쓰는 중', stopped: '쓰다 멈춤', done: '' };
const FMT = [['docx', '워드'], ['epub', '전자책'], ['pdf', 'PDF'], ['txt', '글 파일']], q = s => page.querySelector(s), num = n => (+n || 0).toLocaleString('ko-KR');
let built = false, books = [], B = null, C = null, note = '', run = null, late = 0, dirty = false, seq = 0, sel = null, made = 0, side = 'do', found = null, stick = true;

function font() { if (document.querySelector('[data-gowun]')) return; const l = el('<link rel="stylesheet" href="/static/fonts/gowun.css" data-gowun>'); document.head.append(l); }
function build() {
  built = true; font();
  page.innerHTML = `<div class="bk-list inner"><div class="hall"><h1>긴 글</h1></div><div class="bk-shelf"></div></div>
  <div class="bk-room" hidden><aside class="bk-l"><header><button class="ib" data-a="list" aria-label="작품 목록">${icon('left')}</button><input class="bk-name" maxlength="120" aria-label="작품 이름"><button class="ib bk-close" data-a="shut" aria-label="닫기">${icon('close')}</button></header><nav class="bk-ch" aria-label="장"></nav><button class="row" data-a="addch"><span class="ic">${icon('plus')}</span>장 더하기</button><div class="bk-base"><button class="row" data-a="bible"><span class="ic">${icon('book')}</span>설정집</button><button class="row" data-a="outline"><span class="ic">${icon('part')}</span>줄거리</button></div></aside>
  <section class="bk-m"><header class="bk-bar"><button class="ib only-s" data-a="left" aria-label="장과 설정집">${icon('side')}</button><span class="bk-now"></span><span class="bk-saved" role="status"></span><button class="ghost" data-a="vers">앞 판</button><button class="ghost" data-a="export">내보내기</button><button class="ghost only-s" data-a="right">쓰기</button></header>
   <div class="bk-paper"><article><h2 contenteditable="plaintext-only" role="textbox" aria-label="장 제목" spellcheck="false"></h2><div class="bk-text" contenteditable="plaintext-only" role="textbox" aria-multiline="true" aria-label="본문" spellcheck="false"></div></article></div><button class="ib bk-end" data-a="end" aria-label="쓰는 곳으로" hidden>${icon('down')}</button></section>
  <aside class="bk-r"><header><span class="face" data-face></span><b data-name></b><button class="ib bk-close" data-a="shut" aria-label="닫기">${icon('close')}</button></header><div class="bk-do"></div></aside>
  <div class="bk-veil" data-a="shut"></div><form class="bk-fix" hidden><input aria-label="고른 곳을 어떻게" placeholder="더 짧고 날카롭게" maxlength="400"><button class="solid">다시 쓰기</button></form></div>`;
  houseLook.paint();
  page.addEventListener('click', e => { const b = e.target.closest('[data-a]'); if (b) act(b.dataset.a, b); });
  const T = q('.bk-text'), H2 = q('article h2');
  T.oninput = () => { dirty = true; q('.bk-saved').textContent = ''; clearTimeout(late); late = setTimeout(save, 900); }; H2.oninput = () => { clearTimeout(H2.t); H2.t = setTimeout(() => put({ title: H2.textContent.trim() }), 900); };
  H2.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); T.focus(); } }; [T, H2].forEach(n => { n.onpaste = e => { e.preventDefault(); document.execCommand('insertText', false, e.clipboardData.getData('text/plain')); }; });
  q('.bk-name').onchange = e => patch({ title: e.target.value.trim() || B.title });
  document.addEventListener('selectionchange', () => { if ($('stage').dataset.view === 'books') { clearTimeout(picked.t); picked.t = setTimeout(picked, 160); } });
  const F = q('.bk-fix'); F.onsubmit = e => { e.preventDefault(); const s = sel, ask = F.firstElementChild.value.trim(); if (!s) return; F.firstElementChild.value = ''; hideFix(); write({ part: 'fix', from: s.from, to: s.to, ask }); }; F.onkeydown = e => { if (e.key === 'Escape') { hideFix(); T.focus(); } };
  const P = q('.bk-paper'); P.addEventListener('scroll', () => { stick = P.scrollHeight - P.scrollTop - P.clientHeight < 90; q('.bk-end').hidden = stick || !run; if (!F.hidden && !F.contains(document.activeElement)) picked(); }, { passive: true });
}
/* 글 자리: 글자 번호 ↔ 화면 자리 */
const body = () => { const t = q('.bk-text'); return t.childNodes.length === 1 && t.firstChild.nodeType === 3 ? t.firstChild.data : t.innerText.replace(/\n$/, ''); };
const setBody = s => { q('.bk-text').textContent = s; q('.bk-text').classList.toggle('none', !s); };
const offset = (node, at) => { const r = document.createRange(); r.selectNodeContents(q('.bk-text')); r.setEnd(node, at); return r.toString().length; };
function rangeOf(a, b) { const w = document.createTreeWalker(q('.bk-text'), 4), r = document.createRange(); let n, k = 0, ok = false; while ((n = w.nextNode())) { const e = k + n.length; if (!ok && a <= e) { r.setStart(n, a - k); ok = true; } if (ok && b <= e) { r.setEnd(n, b - k); return r; } k = e; } return ok ? (r.setEnd(q('.bk-text'), q('.bk-text').childNodes.length), r) : null; }
const hl = (name, rs) => { if (window.CSS && CSS.highlights) rs.length ? CSS.highlights.set(name, new Highlight(...rs)) : CSS.highlights.delete(name); };
function picked() {
  const F = q('.bk-fix'); if (!F || F.contains(document.activeElement)) return; const s = getSelection(), T = q('.bk-text');
  if (!B || !C || run || !s.rangeCount || s.isCollapsed || !T.contains(s.anchorNode) || !T.contains(s.focusNode)) return hideFix();
  const r = s.getRangeAt(0), from = offset(r.startContainer, r.startOffset), to = from + r.toString().length; if (to - from < 2) return hideFix(); sel = { from, to };
  const rs = r.getClientRects(), z = rs[rs.length - 1], o = q('.bk-room').getBoundingClientRect(), m = q('.bk-m').getBoundingClientRect(); if (!z || z.bottom < m.top + 50 || z.top > m.bottom) return hideFix();
  F.hidden = false; const w = F.offsetWidth; F.style.left = Math.max(m.left + 8, Math.min(m.right - w - 8, z.right - w / 2)) - o.left + 'px'; F.style.top = Math.min(m.bottom - 66, z.bottom + 10) - o.top + 'px'; hl('pick', []); F.firstElementChild.onfocus = () => { const g = rangeOf(sel.from, sel.to); g && hl('pick', [g]); };
}
const hideFix = () => { const f = q('.bk-fix'); if (f) f.hidden = true; hl('pick', []); };

/* 오가기 */
const where = () => { const m = location.hash.match(/^#\/books(?:\/(\d+))?(?:\/(\d+))?/) || []; return [m[1], m[2]]; };
async function open() { if (!built) build(); const [b, c] = where(); if (!b) return shelf(); await openBook(b, c); }
async function shelf() {
  await save(); B = C = null; run = null; q('.bk-room').hidden = true; q('.bk-list').hidden = false; page.classList.remove('in');
  try { books = arr(await api('/api/books')); } catch (e) { toast(e.message); }
  const f = q('.bk-shelf'); f.replaceChildren(...books.map(x => { const n = el(`<article class="bk"><a href="#/books/${x.id}"><small>${esc(x.label)}</small><b>${esc(x.title)}</b><span>${x.chapters}장 · ${num(x.words)}자${x.busy ? ' · 쓰는 중' : ''}</span></a><button class="ib" aria-label="${esc(x.title)} 더 보기" aria-haspopup="menu">${icon('more')}</button></article>`); n.lastChild.onclick = e => menu(e.currentTarget, [['bin', '치우기', async () => { try { await api('/api/books/' + x.id, 'DELETE'); shelf(); toast(`「${x.title}」 치웠습니다`, { undo: async () => { await api(`/api/books/${x.id}/restore`, 'POST', {}); shelf(); } }); } catch (er) { toast(er.message); } }]]); return n; }), el(`<button class="bk new">${icon('plus')}<b>새 작품</b></button>`));
  f.lastChild.onclick = e => fresh(e.currentTarget);
}
function fresh(at) {
  const f = el(`<form class="bk new"><input class="field" placeholder="작품 이름" aria-label="작품 이름" maxlength="120"><div class="seg" role="radiogroup" aria-label="종류">${KIND.map(([v, t], i) => `<button type="button" role="radio" data-v="${v}" aria-checked="${!i}">${t}</button>`).join('')}</div><button class="solid">짓기</button></form>`); let k = 'novel';
  at.replaceWith(f); f.firstChild.focus(); f.querySelector('.seg').onclick = e => { const b = e.target.closest('[data-v]'); if (b) { k = b.dataset.v; f.querySelectorAll('[data-v]').forEach(x => x.setAttribute('aria-checked', x === b)); } };
  f.onsubmit = async e => { e.preventDefault(); try { const r = await api('/api/books', 'POST', { title: f.firstChild.value.trim() || '새 작품', kind: k, chapters: [{ title: '1장' }] }); location.hash = '#/books/' + r.book.id; } catch (x) { toast(x.message); } };
}
async function openBook(id, ch) {
  const my = ++seq; if (B && String(B.id) !== String(id)) { await save(); found = null; }
  let b; try { b = await api('/api/books/' + id); } catch (e) { toast(e.message); location.hash = '#/books'; return; } if (my !== seq) return;
  B = b; run = b.busy; note = b.busy ? b.busy.note : ''; q('.bk-list').hidden = true; q('.bk-room').hidden = false; page.classList.add('in'); page.scrollTop = 0; q('.bk-name').value = B.title; houseLook.paint();
  const want = ch || (b.busy && b.busy.chapter) || (arr(b.chapters).findLast(x => x.words) || b.chapters[0] || {}).id; if (want) await openCh(want); else { C = null; paper(); } list(); right();
}
async function openCh(id) { if (C && String(C.id) !== String(id)) await save(); const b = B; try { const c = await api(`/api/books/${b.id}/chapters/${id}`); if (B !== b && (!B || B.id !== b.id)) return; C = c; dirty = false; stick = !!run && run.chapter === c.id; paper(); if (stick) end(); else q('.bk-paper').scrollTop = 0; } catch (e) { toast(e.message); } list(); right(); }
async function reload() { if (!B) return; try { const b = await api('/api/books/' + B.id); if (B && b.id === B.id) { B = b; run = b.busy; list(); } } catch (e) {} }
function paper() {
  const H2 = q('article h2'); if (document.activeElement !== H2) H2.textContent = C ? C.title || `${B.chapters.findIndex(x => x.id === C.id) + 1}장` : ''; setBody(C ? C.text : ''); const live = !!run && !!C && run.chapter === C.id && /body|again/.test(run.part);
  q('.bk-text').contentEditable = C && !live ? 'plaintext-only' : 'false'; if (C && !live && q('.bk-text').contentEditable !== 'plaintext-only') q('.bk-text').contentEditable = 'true'; page.classList.toggle('writing', live); count(); hideFix();
}
function count() { q('.bk-now').textContent = C ? `${num(body().length)}자` : ''; }
const end = () => { const p = q('.bk-paper'); p.scrollTop = p.scrollHeight; stick = true; q('.bk-end').hidden = true; };
async function save() { clearTimeout(late); if (!dirty || !C || !B) return; const b = B.id, c = C.id, text = body(); dirty = false; try { const r = await api(`/api/books/${b}/chapters/${c}`, 'PUT', { text }); if (C && C.id === c) { C.text = text; C.state = r.chapter.state; q('.bk-saved').textContent = '저장됨'; const x = B.chapters.find(y => y.id === c); if (x) x.words = text.length; list(); count(); } } catch (e) { dirty = true; q('.bk-saved').textContent = e.message; } }
async function put(o) { if (!C) return; try { await api(`/api/books/${B.id}/chapters/${C.id}`, 'PUT', o); Object.assign(C, o); Object.assign(B.chapters.find(x => x.id === C.id) || {}, o); list(); q('.bk-saved').textContent = '저장됨'; } catch (e) { toast(e.message); } }
async function patch(o) { try { const r = await api('/api/books/' + B.id, 'PATCH', o); B = r.book; q('.bk-saved').textContent = '저장됨'; list(); return true; } catch (e) { toast(e.message); return false; } }
function list() {
  if (!B) return; const n = q('.bk-ch'); if (n.classList.contains('moving')) return;
  n.replaceChildren(...arr(B.chapters).map((c, i) => { const on = C && C.id === c.id, r = el(`<div class="ch${on ? ' on' : ''}${c.state === 'run' ? ' run' : ''}" draggable="true" data-c="${c.id}"><a href="#/books/${B.id}/${c.id}" ${on ? 'aria-current="page"' : ''}><i>${i + 1}</i><span><b>${esc(c.title || `${i + 1}장`)}</b><small>${c.state === 'run' ? '쓰는 중' : c.words ? num(c.words) + '자' + (ST[c.state] ? ' · ' + ST[c.state] : '') : c.plan ? '장면표 있음' : '빈 장'}</small></span></a><button class="ib" aria-label="${i + 1}장 더 보기" aria-haspopup="menu">${icon('more')}</button></div>`);
    r.lastChild.onclick = e => menu(e.currentTarget, [...(i ? [['up', '위로', () => move(i, i - 1)]] : []), ...(i < B.chapters.length - 1 ? [['down', '아래로', () => move(i, i + 1)]] : []), ['bin', '장 빼기', async () => { try { await api(`/api/books/${B.id}/chapters/${c.id}`, 'DELETE'); if (C && C.id === c.id) { dirty = false; C = null; } await openBook(B.id); toast(`「${c.title || i + 1 + '장'}」 뺐습니다. 글은 남아 있습니다`); } catch (x) { toast(x.message); } }]]);
    r.ondragstart = e => { e.dataTransfer.setData('text/plain', String(i)); e.dataTransfer.effectAllowed = 'move'; n.classList.add('moving'); }; r.ondragend = () => { n.classList.remove('moving'); list(); }; r.ondragover = e => { e.preventDefault(); r.classList.add('over'); }; r.ondragleave = () => r.classList.remove('over'); r.ondrop = e => { e.preventDefault(); n.classList.remove('moving'); const f = +e.dataTransfer.getData('text/plain'); if (f !== i) move(f, i); };
    return r; }));
}
const move = (a, b) => { const l = B.chapters.map(c => ({ id: c.id })); l.splice(b, 0, l.splice(a, 1)[0]); B.chapters.splice(b, 0, B.chapters.splice(a, 1)[0]); list(); patch({ chapters: l }); };

/* 오른쪽: 차선우에게 */
function right() {
  const D = q('.bk-do'); if (!B) return; const act0 = D.contains(document.activeElement) && document.activeElement.dataset.k; const had = D.querySelector('[data-k=ask]') ? D.querySelector('[data-k=ask]').value : '';
  if (run) { D.innerHTML = `<div class="bk-run"><p><i></i><b>${esc(note || '집필하는 중')}</b></p><button class="ghost" data-a="stop">${icon('stop')}멈춤</button></div>`; return; }
  if (side === 'bible') {
    const b = B.bible || {}, one = arr(b.people); D.innerHTML = `<h3>인물</h3><div class="pp">${one.map((x, i) => person(x, i)).join('')}</div><button class="ghost" data-a="addpp">${icon('plus')}인물 더하기</button>${[['world', '세계'], ['rules', '규칙'], ['threads', '떡밥'], ['note', '그 밖']].map(([k, t]) => `<label class="bx"><h3>${t}</h3><textarea rows="3" data-b="${k}">${esc(flat(b[k]))}</textarea></label>`).join('')}<label class="bx"><h3>문체</h3><textarea rows="2" data-b="style">${esc(B.style || '')}</textarea></label><div class="acts"><button class="solid" data-a="mkbible">설정집 채우기</button><button class="ghost" data-a="back">닫기</button></div>`;
    D.onchange = keepBible; return;
  }
  D.onchange = null;
  if (side === 'outline') { D.innerHTML = `<label class="bx"><h3>줄거리</h3><textarea rows="14" data-o>${esc(B.outline || '')}</textarea></label><label class="bx"><h3>어떻게</h3><textarea rows="2" data-k="ask" placeholder="열두 장, 마지막에 반전 하나">${esc(had)}</textarea></label><div class="acts"><button class="solid" data-a="mkoutline">줄거리와 장 나누기</button><button class="ghost" data-a="back">닫기</button></div>`; D.querySelector('[data-o]').onchange = e => patch({ outline: e.target.value }); return; }
  if (side === 'vers') { D.innerHTML = '<h3>앞 판</h3><div class="vs"></div><div class="acts"><button class="ghost" data-a="back">닫기</button></div>'; versions(); return; }
  const c = C && B.chapters.find(x => x.id === C.id), blank = !C || !body().trim();
  D.innerHTML = `<textarea rows="3" data-k="ask" placeholder="${blank ? '이 장에서 벌어질 일' : '이어서 무엇이 벌어지나'}" aria-label="어떻게 쓸지">${esc(had)}</textarea><div class="acts"><button class="solid" data-a="body">${blank ? '쓰기' : '이어 쓰기'}</button>${blank ? '' : '<button class="ghost" data-a="again">이 장 새로</button>'}</div>
   <label class="len"><span>길이</span><input type="range" min="1000" max="12000" step="500" value="${B.words}" aria-label="장 길이"><output>${num(B.words)}자</output></label>
   ${C ? `<label class="bx"><h3>장면표</h3><textarea rows="5" data-p placeholder="비워 두면 차선우가 짭니다">${esc(C.plan || (c && c.plan) || '')}</textarea></label><div class="acts"><button class="ghost" data-a="plan">장면표 짜기</button><button class="ghost" data-a="cuts"${blank && !C.plan ? ' disabled' : ''}>영상 컷으로</button></div>` : ''}
   <div class="acts"><button class="ghost" data-a="check">앞뒤 맞춰 보기</button></div><div class="fd"></div>`;
  const r = D.querySelector('.len input'), o = D.querySelector('output'), p = D.querySelector('[data-p]'); r.oninput = () => { o.textContent = num(r.value) + '자'; r.style.setProperty('--f', (r.value - 1000) / 110 + '%'); }; r.oninput(); r.onchange = () => patch({ words: +r.value }); if (p) p.onchange = () => put({ plan: p.value }); if (act0) { const k = D.querySelector(`[data-k="${act0}"]`); k && k.focus(); }
  finds();
}
const flat = v => Array.isArray(v) ? v.map(x => typeof x === 'string' ? x : Object.values(x).join(' · ')).join('\n') : v && typeof v === 'object' ? Object.entries(v).map(([a, b]) => `${a}: ${b}`).join('\n') : v || '';
const person = (x, i) => `<div class="p1" data-i="${i}"><input data-f="name" value="${esc(x.name || '')}" placeholder="이름" aria-label="이름"><input data-f="age" value="${esc(x.age || '')}" placeholder="나이" aria-label="나이"><button class="ib" data-a="droppp" aria-label="빼기">${icon('close')}</button><textarea data-f="about" rows="2" placeholder="바라는 것 · 약점 · 겉모습" aria-label="인물 설명">${esc(x.about || '')}</textarea><input data-f="talk" value="${esc(x.talk || '')}" placeholder="말투" aria-label="말투"></div>`;
function keepBible() { const D = q('.bk-do'), b = { ...B.bible, people: [...D.querySelectorAll('.p1')].map(n => Object.fromEntries([...n.querySelectorAll('[data-f]')].map(i => [i.dataset.f, i.value.trim()]))).filter(p => p.name || p.about) }; let style; D.querySelectorAll('[data-b]').forEach(t => { const k = t.dataset.b; if (k === 'style') style = t.value; else if (t.value !== String(flat(b[k])) ) b[k] = t.value; }); return patch({ bible: b, style }); }
async function versions() {
  const box = q('.vs'); if (!C) { box.innerHTML = '<p class="dim">장을 고르면 앞 판이 나옵니다</p>'; return; } let l; try { l = arr(await api(`/api/books/${B.id}/chapters/${C.id}/versions`)); } catch (e) { toast(e.message); return; }
  box.innerHTML = l.length ? '' : '<p class="dim">고치거나 새로 쓰면 앞 판이 여기 남습니다</p>'; const ch = C.id;
  l.forEach(v => { const n = el(`<button class="v1"><b>${esc(v.why)}</b><small>${new Date(v.time * 1000).toLocaleString('ko-KR', { month: 'long', day: 'numeric', hour: 'numeric', minute: '2-digit' })} · ${num(v.words)}자</small><span>${esc(v.head)}</span></button>`); n.onclick = async () => { box.querySelectorAll('.v1').forEach(x => x.classList.toggle('on', x === n)); try { const o = await api(`/api/books/${B.id}/chapters/${ch}/versions/${v.id}`); if (!C || C.id !== ch) return; await save(); setBody(o.text); q('.bk-text').contentEditable = 'false'; box.querySelectorAll('.solid').forEach(x => x.remove()); const b = el('<button class="solid">이 판으로</button>'); b.onclick = async () => { try { const r = await api(`/api/books/${B.id}/chapters/${ch}/versions`, 'POST', { id: v.id }); C = r.chapter; side = 'do'; dirty = false; paper(); reload(); right(); toast('이 판으로 되돌렸습니다'); } catch (e) { toast(e.message); } }; n.after(b); } catch (e) { toast(e.message); } }; box.append(n); });
}
async function finds() {
  const D = q('.fd'); if (!D) return; if (!found) { try { found = await api(`/api/books/${B.id}/check`); } catch (e) { return; } } if (!q('.fd')) return; const l = arr(found.found), r = arr(found.repeats); if (!found.time && !l.length) return;
  q('.fd').innerHTML = `<h3>앞뒤 맞춤</h3>${l.map((x, i) => `<button class="f1" data-n="${i}"><b>${esc(x.title || '')}</b><span>${esc(x.why)}</span>${x.how ? `<small>${esc(x.how)}</small>` : ''}</button>`).join('') || '<p class="dim">어긋난 곳이 안 보입니다</p>'}${r.length ? `<h3>자주 나온 말</h3><p class="rp">${r.slice(0, 14).map(x => `<span>${esc(Array.isArray(x) ? x[0] : x.text || x.words || x)}${Array.isArray(x) || x.n || x.count ? `<sup>${Array.isArray(x) ? x[1] : x.n || x.count}</sup>` : ''}</span>`).join('')}</p>` : ''}`;
  q('.fd').onclick = async e => { const b = e.target.closest('[data-n]'); if (!b) return; const x = l[+b.dataset.n]; page.dataset.up = ''; if (!C || C.id !== x.chapter) await openCh(x.chapter); let a = x.from, z = x.to; if (x.where) { const k = body().indexOf(x.where); if (k >= 0) { a = k; z = k + x.where.length; } } if (a != null) spot(a, z); };
}
function spot(a, b) { const r = rangeOf(a, b); if (!r) return; const p = q('.bk-paper'), y = r.getBoundingClientRect().top - p.getBoundingClientRect().top; p.scrollTo({ top: p.scrollTop + y - p.clientHeight * .36, behavior: 'smooth' }); hl('spot', [r]); clearTimeout(spot.t); spot.t = setTimeout(() => hl('spot', []), 4200); }

async function write(o) { await save(); if (!B) return; hideFix(); try { const r = await api(`/api/books/${B.id}/write`, 'POST', { chapter: C ? C.id : 'next', ...o }); run = { chapter: r.chapter, part: r.part }; note = note || '여는 중'; side = 'do'; if (/body|again|fix/.test(r.part)) page.dataset.up = ''; if (r.chapter && (!C || C.id !== r.chapter)) { await reload(); await openCh(r.chapter); } else { stick = true; paper(); if (/body|again/.test(r.part)) end(); right(); } } catch (e) { toast(e.message); } }
const ask = () => (q('[data-k=ask]') || { value: '' }).value.trim();
async function act(a, b) {
  if (a === 'list') location.hash = '#/books'; else if (a === 'shut') page.dataset.up = ''; else if (a === 'left' || a === 'right') page.dataset.up = a; else if (a === 'end') end();
  else if (a === 'bible' || a === 'outline' || a === 'vers') { side = side === a ? 'do' : a; page.dataset.up = 'right'; if (side === 'do' && C) paper(); right(); }
  else if (a === 'back') { side = 'do'; if (C) { paper(); } right(); }
  else if (a === 'addch') { try { const r = await api(`/api/books/${B.id}/chapters`, 'POST', { title: `${B.chapters.length + 1}장` }); B = r.book; location.hash = `#/books/${B.id}/${B.chapters.at(-1).id}`; } catch (e) { toast(e.message); } }
  else if (a === 'body' || a === 'again') write({ part: a, ask: ask() }); else if (a === 'plan' || a === 'check') write({ part: a, ask: ask() }); else if (a === 'mkbible') { await keepBible(); write({ part: 'bible' }); } else if (a === 'mkoutline') write({ part: 'outline', ask: ask() });
  else if (a === 'stop') { try { await api(`/api/books/${B.id}/stop`, 'POST', {}); note = '멈추는 중'; right(); } catch (e) { toast(e.message); } }
  else if (a === 'addpp') { q('.pp').insertAdjacentHTML('beforeend', person({}, 0)); q('.pp').lastElementChild.querySelector('input').focus(); } else if (a === 'droppp') { b.closest('.p1').remove(); keepBible(); }
  else if (a === 'export') menu(b, FMT.map(([f, t]) => ['save', t, async () => { await save(); q('.bk-saved').textContent = '묶는 중'; try { const r = await api(`/api/books/${B.id}/export`, 'POST', { fmt: f }), u = here(r.file && r.file.url); q('.bk-saved').textContent = '보관함에도 두었습니다'; if (u) { const l = el(`<a href="${esc(u)}" download="${esc(r.file.name || B.title)}"></a>`); document.body.append(l); l.click(); l.remove(); } } catch (e) { q('.bk-saved').textContent = ''; toast(e.message); } }]));
  else if (a === 'cuts') { b.disabled = true; b.textContent = '컷으로 나누는 중'; await save(); try { const r = await api(`/api/books/${B.id}/chapters/${C.id}/cuts`, 'POST', { ask: ask() }); dispatchEvent(new CustomEvent('house:cuts', { detail: r })); } catch (e) { toast(e.message); right(); } }
}
/* 흐름: 쓰는 대로 */
async function news(d) {
  if (!d) { if (B && $('stage').dataset.view === 'books') { await reload(); if (C && !dirty) await openCh(C.id); } return; }
  if (!B || !built || d.id !== B.id) { if (built && !B && d.changed && $('stage').dataset.view === 'books') { clearTimeout(made); made = setTimeout(() => { if (!B && !where()[0]) shelf(); }, 300); } return; }
  if (d.delta != null) { if (C && C.id === d.chapter) { const t = q('.bk-text'), n = body().length; if (d.at > n) return openCh(C.id); if (d.at < n) setBody(body().slice(0, d.at)); if (t.firstChild) t.firstChild.appendData(d.delta); else setBody(d.delta); t.classList.remove('none'); count(); if (stick) end(); else q('.bk-end').hidden = false; } return; }
  if (d.trim) { if (C && C.id === d.chapter && body().length > d.at) setBody(body().slice(0, d.at)); return; }
  if (d.state === 'run') { const was = !!run; run = { chapter: d.chapter, part: d.part }; note = d.note || note; if (C && C.id === d.chapter && d.clear) setBody(''); if (!was) { paper(); reload(); } right(); return; }
  if (d.state) { run = null; note = ''; if (d.part === 'check') found = null; await reload(); if (C) { const keep = q('.bk-paper').scrollTop; await openCh(C.id); q('.bk-paper').scrollTop = keep; } else right(); if (d.part === 'bible' || d.part === 'outline') { side = d.part; right(); } if (d.state === 'fail') toast(d.text, { ms: 6000 }); else say(d.state === 'done' ? '다 썼습니다' : '멈췄습니다'); if (d.fixed) spot(d.fixed.from, d.fixed.to); return; }
  if (d.changed && !dirty && !run) { clearTimeout(made); made = setTimeout(reload, 250); }
}
addEventListener('house:book', e => news(e.detail)); addEventListener('pagehide', () => { if (dirty) save(); });
export const Books = { open, close() { if (built && B) save(); if (built) hideFix(); } };
