// 작업대. 위에 큰 화면, 아래에 줄(겹치기 · 글 · 영상 · 소리), 왼쪽 재료함, 오른쪽 고른 컷. 휴대폰에서는 컷 카드 줄로 바뀐다.
import { icon } from './icons.js';
import { esc } from './md.js';
import { $, el, api, arr, here, small, menu, toast, say, upload, size, creditCard } from './ui.js';

const page = $('bench'), q = s => page.querySelector(s), qa = s => [...page.querySelectorAll(s)], enc = encodeURIComponent;
const ORDER = ['overlay', 'text', 'video', 'audio'], NAME = { overlay: '겹치기', text: '글', video: '영상', audio: '소리' };
const TOOL = { local: '이 PC', kling: '클링', dropshot: '드롭샷', topview: '탑뷰', elevenlabs: '일레븐랩스', upload: '올린 것', motion: '모션' }, toolOf = x => String((x && x.from && (x.from.tool || x.from.service)) || 'upload');
const STYLES = ['자막', '제목', '강조', '작게'], TRANS = [['cut', '컷'], ['dissolve', '디졸브'], ['fade', '페이드'], ['slide', '밀기']], WHERE = [['auto', '저절로'], ['top', '위'], ['center', '가운데'], ['lower', '아래쪽'], ['bottom', '맨 아래']], ROLE = [['music', '음악'], ['voice', '말소리'], ['sfx', '효과음']];
const SIZES = [['세로', '9:16'], ['가로', '16:9'], ['정사각', '1:1'], ['4:5', '4:5']], EXPORT = [['세로', '세로 2K'], ['가로', '가로 2K'], ['정사각', '정사각 2K']];
let list = [], doc = null, pick = '', T = 0, playing = false, Z = 60, mode = 'line', bin = [], scenes = null, side = 'bin', job = null, built = false, ghost = null, fitZ = true, made = null;

/* 시간 셈: 서버의 desk.py 와 같은 셈 */
const track = k => { const t = doc && doc.tracks.find(x => x.kind === k); return t ? t.clips : []; };
const len = c => c.out !== undefined ? Math.max(0, (c.out - c.in) / (c.speed || 1)) : +c.len || 0;
function lay() { const f = doc.fps || 30, out = []; let at = 0; for (const c of track('video')) { const n = Math.max(1, Math.round(len(c) * f)), t = c.trans || {}, p = out.at(-1), over = p && t.kind && t.kind !== 'cut' ? Math.min(Math.round((+t.sec || 0) * f), n >> 1, p.n >> 1) : 0; at -= over; out.push({ c, n, start: at, over, at: at / f, len: n / f }); at += n; } return out; }
const total = () => { if (!doc) return 0; const l = lay().at(-1); return l ? l.at + l.len : Math.max(0, ...['overlay', 'text', 'audio'].flatMap(k => track(k).map(c => c.at + len(c)))); };
const find = id => { for (const k of ORDER) { const i = track(k).findIndex(c => c.id === id); if (i >= 0) return { k, i, c: track(k)[i], at: k === 'video' ? lay()[i].at : track(k)[i].at }; } return null; };
const clock = s => { s = Math.max(0, s); return `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}.${Math.floor(s * 10 % 10)}`; };
const nm = n => String(n || '').replace(/^\d+_/, '').replace(/\.[a-z0-9]{2,4}$/i, ''); // 파일 이름을 사람이 부르는 이름으로
const small1 = v => +(+v).toFixed(2);

/* 서버 --------------------------------------------------------------- */
let line = Promise.resolve();
// 고치기는 차례로 보내고, 답으로 온 작업을 그대로 그린다.
function act(op, how = {}) { line = line.then(async () => { if (!doc) return; try { const r = await api(`/api/bench/${enc(doc.id)}/do`, 'POST', op); take(r.doc || r); if (how.pick !== false && r.clips && r.clips.length) { const f = r.clips.at(-1); if (find(f)) pick = f; } made = null; paint(); if (how.say) toast(how.say, { undo: () => back('undo') }); } catch (e) { toast(e.message); paint(); } }); return line; }
function back(w) { line = line.then(async () => { try { take(await api(`/api/bench/${enc(doc.id)}/${w}`, 'POST', {})); made = null; paint(); } catch (e) { toast(e.message); } }); return line; }
function take(r) { const d = r && (r.doc && r.doc.tracks ? { ...r, ...r.doc } : r); if (!d || !d.tracks) return; doc = d; if (pick && !find(pick)) pick = ''; T = Math.min(T, Math.max(0, total())); }
async function load() { try { list = arr(await api('/api/bench')); if (!list.length) list = [await api('/api/bench', 'POST', { name: '첫 작업' })]; let last = ''; try { last = localStorage.getItem('house.bench') || ''; } catch (e) {} await openDoc((list.find(x => x.id === (doc ? doc.id : last)) || list[0]).id); } catch (e) { toast(e.message); } loadBin(); }
async function openDoc(id) { if (!doc || doc.id !== id) { pick = ''; T = 0; made = null; fitZ = true; stop(); } try { take(await api('/api/bench/' + enc(id))); try { localStorage.setItem('house.bench', id); } catch (e) {} paint(); } catch (e) { toast(e.message); } }
async function loadBin() { try { bin = arr(await api('/api/bench/bin')); } catch (e) {} paintBin(); }
async function loadScenes() { try { const r = await api('/api/bench/motion'); scenes = arr(r.scenes || r); } catch (e) { scenes = []; } paintBin(); }

/* 짓기 --------------------------------------------------------------- */
function build() {
  built = true;
  page.innerHTML = `
  <header class="bn-top"><button class="bn-name" aria-label="작업 고르기"><b></b>${icon('chev')}</button><span class="bn-job"></span><button class="pick-size ghost"></button><button class="ghost" data-a="preview">미리보기</button><button class="solid" data-a="export">내보내기</button></header>
  <aside class="bn-bin" aria-label="재료함"><header><div class="two" role="tablist"><button role="tab" data-side="bin">재료함</button><button role="tab" data-side="motion">모션</button></div><button class="ib" data-a="up" aria-label="파일 올리기">${icon('plus')}</button><button class="ib bn-x" data-a="down" aria-label="닫기">${icon('close')}</button><input type="file" multiple accept="video/*,image/*,audio/*" hidden></header><label class="find">${icon('search')}<input type="search" placeholder="찾기" aria-label="재료 찾기"></label><div class="bin-in"></div></aside>
  <section class="bn-view" aria-label="화면"><div class="mon"><div class="mon-in"></div></div><div class="play"><button class="ib" data-a="start" aria-label="처음으로">${icon('left')}</button><button class="ib big" data-a="play" aria-label="재생">${icon('play')}</button><time></time></div></section>
  <aside class="bn-in" aria-label="고른 컷"><header><h2></h2><button class="ib bn-x" data-a="down" aria-label="닫기">${icon('close')}</button></header><div class="in-in"></div></aside>
  <section class="bn-line" aria-label="줄"><div class="bn-bar"><button class="ib" data-a="undo" aria-label="되돌리기">${icon('again')}</button><button class="ib flip" data-a="redo" aria-label="다시 하기">${icon('again')}</button><i></i><button class="ghost" data-a="split">나누기</button><button class="ghost" data-a="text">글</button><button class="ghost motion" data-a="motion">모션</button><button class="ghost only-n" data-a="bin">재료함</button><button class="ghost" data-a="drop" aria-label="빼기">${icon('bin')}</button><span class="grow"></span><label class="zoom">${icon('zoom')}<input type="range" min="8" max="240" aria-label="줄 넓이"></label><button class="ghost flat" data-a="mode"></button></div><div class="lines"><div class="heads"></div><div class="roll" tabindex="0"><div class="tape"></div></div></div><div class="cards-row"></div><div class="tab"></div></section>
  <div class="bn-veil" data-a="down"></div>`;
  const file = q('input[type=file]'); file.onchange = () => { addFiles([...file.files]); file.value = ''; };
  page.addEventListener('click', e => {
    const b = e.target.closest('[data-a]'), s = e.target.closest('[data-side]'); if (s) { side = s.dataset.side; if (side === 'motion' && !scenes) loadScenes(); paintBin(); return; } if (!b) return;
    const a = b.dataset.a; ({ up: () => file.click(), play: toggle, start: () => { stop(); seek(0); }, undo: () => back('undo'), redo: () => back('redo'), split, drop: remove, text: addText, motion: () => { side = 'motion'; if (!scenes) loadScenes(); paintBin(); sheet('bin'); }, bin: () => { side = 'bin'; paintBin(); sheet('bin'); }, preview, export: () => exportMenu(b), down: () => sheet(''), mode: () => { mode = mode === 'line' ? 'table' : 'line'; paint(); }, inspect: () => sheet('in') }[a] || (() => {}))();
  });
  q('.bn-name').onclick = e => jobs(e.currentTarget); q('.pick-size').onclick = e => menu(e.currentTarget, SIZES.map(([v, r]) => ['image', `${v === r ? '' : v + ' '}${r}`, () => act({ op: 'set', size: v }, { pick: false })]));
  q('.find input').oninput = () => paintBin(); const z = q('.zoom input'); z.oninput = () => { fitZ = false; zoomTo(+z.value); };
  page.addEventListener('keydown', keys); page.addEventListener('dragover', e => { if (ghost || (e.dataTransfer && [...e.dataTransfer.types].includes('Files'))) e.preventDefault(); });
  page.addEventListener('drop', e => { const f = [...((e.dataTransfer || {}).files || [])]; if (f.length) { e.preventDefault(); addFiles(f); } });
  const roll = q('.roll'); roll.addEventListener('pointerdown', grab); roll.addEventListener('dragover', over); roll.addEventListener('dragleave', () => mark(null)); roll.addEventListener('drop', land);
  roll.addEventListener('wheel', e => { if (e.ctrlKey || e.metaKey) { e.preventDefault(); fitZ = false; zoomTo(Z * (e.deltaY < 0 ? 1.15 : .87)); } }, { passive: false });
  new ResizeObserver(() => { if (doc && fitZ) { fit(); paintLine(); } }).observe(roll);
}
function sheet(w) { w ? page.dataset.up = w : delete page.dataset.up; if (w) setTimeout(() => { const n = q(`.bn-${w} .bn-x`); if (n && n.offsetParent) n.focus({ preventScroll: true }); }, 40); }
async function addFiles(fs) { for (const f of fs) { const c = el(`<div class="mat busy"><span class="mat-t">${icon('up')}</span><b>${esc(f.name)}</b></div>`); q('.bin-in').prepend(c); try { await upload(f, f.name); } catch (e) { toast(`${f.name} · ${e.message}`); } c.remove(); } side = 'bin'; loadBin(); }
function jobs(at) {
  menu(at, [...list.map(x => [x.id === doc.id ? 'check' : 'video', x.id === doc.id ? doc.name : x.name, () => openDoc(x.id)]), ['plus', '새 작업', async () => { try { const d = await api('/api/bench', 'POST', { name: '새 작업' }); list = arr(await api('/api/bench')); await openDoc(d.id); } catch (e) { toast(e.message); } }],
    ['pen', '이름 바꾸기', () => { const b = q('.bn-name'), i = el('<input class="field bn-rename" maxlength="80" aria-label="작업 이름">'); i.value = doc.name; b.hidden = true; b.after(i); i.focus(); i.select(); let over = false; const end = ok => { if (over) return; over = true; const v = i.value.trim(); i.remove(); b.hidden = false; if (ok && v && v !== doc.name) act({ op: 'set', name: v }, { pick: false }).then(async () => { list = arr(await api('/api/bench')); }); }; i.onblur = () => end(true); i.onkeydown = e => { e.stopPropagation(); if (e.isComposing || e.keyCode === 229) return; if (e.key === 'Enter') end(true); if (e.key === 'Escape') end(false); }; }],
    ...(list.length > 1 ? [['bin', '지우기', async () => { const id = doc.id, n = doc.name; list = list.filter(x => x.id !== id); await openDoc(list[0].id); toast(`「${n}」 지웠습니다`, { undo: async () => { list = arr(await api('/api/bench')); openDoc(id); }, after: last => api('/api/bench/' + enc(id), 'DELETE', undefined, { keepalive: last }).catch(e => toast(e.message)) }); }]] : [])]);
}

/* 재료함과 모션 ------------------------------------------------------- */
const thumb = (x, w = 160) => here(x.thumb) ? `<img src="${esc(small(here(x.thumb), w))}" alt="" loading="lazy" decoding="async">` : x.kind === 'video' && here(x.url) ? `<video src="${esc(here(x.url))}#t=0.5" muted preload="metadata" playsinline tabindex="-1"></video>` : x.kind === 'image' && here(x.url) ? `<img src="${esc(small(here(x.url), w))}" alt="" loading="lazy">` : icon(x.kind === 'audio' ? 'voice' : 'file');
function paintBin() {
  if (!built) return; qa('[data-side]').forEach(b => b.setAttribute('aria-selected', b.dataset.side === side)); q('.bn-bin .find').hidden = side !== 'bin'; q('.bn-bin [data-a=up]').hidden = side !== 'bin'; const box = q('.bin-in');
  if (side === 'motion') { box.className = 'bin-in scenes'; box.replaceChildren(...(scenes || []).map(sceneCard)); if (scenes && !scenes.length) box.append(el('<p class="none">아직 비어 있습니다</p>')); return; }
  const w = q('.bn-bin .find input').value.trim().toLowerCase(), l = bin.filter(x => !w || `${x.name} ${TOOL[toolOf(x)] || ''} ${(x.from || {}).prompt || ''}`.toLowerCase().includes(w));
  box.className = 'bin-in'; box.replaceChildren(...l.map(x => { const n = el(`<div class="mat ${esc(x.kind)}" draggable="true"><button class="mat-t" aria-label="${esc(x.name)} 놓기">${thumb(x)}${x.sec ? `<i>${small1(x.sec)}초</i>` : ''}<em class="t-${esc(toolOf(x))}">${esc(TOOL[toolOf(x)] || toolOf(x))}</em></button><b>${esc(nm(x.name))}</b></div>`); n.ondragstart = e => { ghost = { add: x, kind: x.kind, len: x.sec || 4 }; e.dataTransfer.effectAllowed = 'copy'; e.dataTransfer.setData('text/plain', x.name); }; n.ondragend = () => { ghost = null; mark(null); }; n.querySelector('button').onclick = () => { put(x); }; return n; }));
  if (!l.length) box.append(el(`<p class="none">${w ? '그런 건 안 보입니다' : '만든 것과 올린 것이 여기 모입니다'}</p>`));
}
function put(x, more = {}) { const v = track('video'), at = pick && find(pick) && find(pick).k === 'video' ? find(pick).i + 2 : v.length + 1; sheet(''); return act({ op: 'add', path: x.path || x.id, from: x.from, name: x.name, ...(x.kind === 'audio' ? { at: small1(T) } : { index: at }), ...more }); }
const still = matchMedia('(prefers-reduced-motion: reduce)');
const eye = new IntersectionObserver(es => es.forEach(e => { const v = e.target; if (e.isIntersecting && !still.matches && matchMedia('(hover:none)').matches) v.play().catch(() => {}); else if (!e.isIntersecting) v.pause(); }), { threshold: .6 });
function sceneCard(s) {
  const n = el(`<div class="mat scene-c" draggable="true"><button class="mat-t" aria-label="${esc(s.name)}">${here(s.preview) ? `<video src="${esc(here(s.preview))}#t=0.6" muted loop playsinline preload="metadata" tabindex="-1"></video>` : icon('layers')}</button><b>${esc(s.name)}</b></div>`), v = n.querySelector('video');
  if (v) { n.onmouseenter = () => v.play().catch(() => {}); n.onmouseleave = () => { v.pause(); v.currentTime = .6; }; n.onfocusin = n.onmouseenter; n.onfocusout = n.onmouseleave; eye.observe(v); }
  n.ondragstart = e => { ghost = { scene: s, kind: 'overlay', len: s.len || 3 }; e.dataTransfer.effectAllowed = 'copy'; e.dataTransfer.setData('text/plain', s.name); }; n.ondragend = () => { ghost = null; mark(null); }; n.querySelector('button').onclick = () => tune(s); return n;
}
const first = s => Object.fromEntries(arr(s.fields).map(f => [f.key, f.value]));
const playUrl = (s, v) => `${s.play || `/api/bench/motion/${enc(s.id)}/play`}?v=${enc(JSON.stringify(v))}&w=${doc.size[0]}&h=${doc.size[1]}`;
// 모션 하나를 고르면 그 자리에서 바꿔 보고, 얹거나 끌어다 놓는다. c 가 있으면 이미 얹은 것을 고친다.
function tune(s, c) {
  const vals = { ...first(s), ...((c && c.from && c.from.values) || {}) }, box = c ? q('.in-in') : q('.bin-in'); if (!c) box.className = 'bin-in tuning';
  const f = x => { const a = `data-v="${esc(x.key)}" aria-label="${esc(x.label)}"`, v = vals[x.key]; return `<label class="fld"><span>${esc(x.label)}</span>${x.type === 'choice' ? `<span class="pick"><select ${a}>${arr(x.options).map(o => { const id = o.id ?? o, l = o.label ?? o; return `<option value="${esc(id)}"${String(id) === String(v) ? ' selected' : ''}>${esc(l)}</option>`; }).join('')}</select></span>` : x.type === 'number' ? `<input type="range" ${a} min="${x.min ?? 0}" max="${x.max ?? 10}" step="${x.step ?? .1}" value="${v}"><output>${v}</output>` : x.type === 'color' ? `<input type="color" ${a} value="${esc(v || '#d3a86c')}">` : `<textarea class="area" rows="${String(v || '').length > 20 ? 2 : 1}" ${a}>${esc(v || '')}</textarea>`}</label>`; };
  const n = el(`<form class="tune">${c ? '' : `<button type="button" class="ghost back-m">${icon('left')}모션</button>`}<div class="stagelet" style="aspect-ratio:${doc.size[0]}/${doc.size[1]}">${s.live === false || !s.play ? (here(s.preview) ? `<video src="${esc(here(s.preview))}" autoplay muted loop playsinline></video>` : '') : `<iframe title="${esc(s.name)}" src="${esc(playUrl(s, vals))}"></iframe>`}</div><h3>${esc(s.name)}</h3>${arr(s.fields).map(f).join('')}${c ? '' : '<button class="solid">얹기</button>'}</form>`);
  let t = 0; n.oninput = e => { const k = e.target.dataset.v; if (!k) return; vals[k] = e.target.type === 'range' ? +e.target.value : e.target.value; if (e.target.type === 'range') { e.target.nextElementSibling.textContent = vals[k]; e.target.style.setProperty('--p', (vals[k] - e.target.min) / (e.target.max - e.target.min) * 100 + '%'); } const fr = n.querySelector('iframe'); if (fr) fr.contentWindow.postMessage({ values: vals }, location.origin); clearTimeout(t); if (c) t = setTimeout(() => act({ op: 'motion', clip: c.id, scene: s.id, values: vals, at: c.at }), 500); };
  n.querySelectorAll('input[type=range]').forEach(r => r.style.setProperty('--p', (r.value - r.min) / (r.max - r.min) * 100 + '%'));
  n.onsubmit = e => { e.preventDefault(); if (!c) { sheet(''); act({ op: 'motion', scene: s.id, values: vals, at: small1(T) }).then(() => { side = 'motion'; paintBin(); }); } };
  if (!c) { n.draggable = false; const st = n.querySelector('.stagelet'); st.draggable = true; st.ondragstart = e => { ghost = { scene: s, values: vals, kind: 'overlay', len: s.len || 3 }; e.dataTransfer.setData('text/plain', s.name); }; st.ondragend = () => { ghost = null; mark(null); }; n.querySelector('.back-m').onclick = () => paintBin(); }
  c ? box.replaceChildren(n) : box.replaceChildren(n);
}

/* 줄 ----------------------------------------------------------------- */
const HEAD = 14; // 줄 앞 여백
const x2t = x => (x - HEAD) / Z, t2x = t => HEAD + t * Z;
function fit() { const w = q('.roll').clientWidth; if (w) Z = Math.max(8, Math.min(240, (w - 60) / Math.max(4, total() + .5))); }
function zoomTo(z) { const r = q('.roll'), at = t2x(T) - r.scrollLeft; Z = Math.max(8, Math.min(240, z)); paintLine(); r.scrollLeft = t2x(T) - at; }
// 겹치는 것은 한 층 아래로
function lanes(cs) { const ends = []; return cs.map(c => { let i = ends.findIndex(e => e <= c.at + .001); if (i < 0) i = ends.length; ends[i] = c.at + len(c); return i; }); }
const beats = () => track('audio').flatMap(c => arr(c.beats).filter(b => b >= c.in && b <= c.out).map(b => c.at + (b - c.in) / (c.speed || 1)));
function paintLine() {
  if (!built || !doc) return; const tape = q('.tape'), W = Math.max(q('.roll').clientWidth - 2, t2x(total()) + 200), V = lay(), hs = []; tape.style.width = W + 'px'; q('.zoom input').value = Z; q('.zoom input').style.setProperty('--p', (Z - 8) / 232 * 100 + '%');
  const step = [.5, 1, 2, 5, 10, 30, 60].find(s => s * Z > 58) || 120, bs = beats(); let h = `<div class="ruler">${Array.from({ length: Math.ceil((W - HEAD) / Z / step) }, (_, i) => `<span style="left:${t2x(i * step)}px">${clock(i * step).replace(/\.0$/, '')}</span>`).join('')}</div>`;
  for (const k of ORDER) {
    const cs = track(k), ln = k === 'video' ? cs.map(() => 0) : lanes(cs), n = Math.max(1, ...ln.map(i => i + 1)), H = k === 'video' ? 70 : k === 'audio' ? 46 : 34; hs.push([k, n * H + 8]);
    h += `<div class="row-t r-${k}" data-k="${k}" style="height:${n * H + 8}px">${k === 'audio' && Z > 16 ? `<div class="beats">${bs.map(b => `<i style="left:${t2x(b)}px"></i>`).join('')}</div>` : ''}${cs.map((c, i) => { const at = k === 'video' ? V[i].at : c.at, w = Math.max(6, len(c) * Z), t = toolOf(c); return `<div class="clip k-${k}${c.id === pick ? ' on' : ''}${c.from && c.from.tool === 'motion' ? ' mo' : ''}" data-id="${c.id}" tabindex="0" role="button" aria-label="${esc(`${NAME[k]} ${i + 1} ${c.name || c.text}`)}" style="left:${t2x(at)}px;width:${w}px;top:${4 + ln[i] * H}px;height:${H - 5}px">${k === 'video' && w > 40 ? `<span class="film">${thumb(c, 120)}</span>` : ''}${k === 'audio' ? wave(c, w) : ''}<span class="lb">${k === 'video' ? `<b>${i + 1}</b>` : ''}${esc(nm(c.name) || c.text || '')}</span>${k === 'video' && w > 90 && t !== 'upload' ? `<em class="t-${esc(t)}">${esc(TOOL[t] || t)}</em>` : ''}${k === 'video' && c.trans && V[i].over ? `<u style="width:${V[i].over / (doc.fps || 30) * Z}px"></u>` : ''}<i class="h l"></i><i class="h r"></i></div>`; }).join('')}</div>`;
  }
  tape.innerHTML = h + '<div class="spot" hidden></div><div class="now"><i></i></div>'; q('.heads').innerHTML = '<span></span>' + hs.map(([k, H]) => `<b style="height:${H}px">${NAME[k]}</b>`).join(''); now();
}
// 소리 모양. 서버가 wave(0~1 줄)를 주면 그대로, 없으면 고른 결로.
function wave(c, w) { const n = Math.max(4, Math.min(400, Math.floor(w / 4))), W = arr(c.wave), s = c.sec || c.out; let d = ''; for (let i = 0; i < n; i++) { const t = c.in + (c.out - c.in) * i / n, v = W.length ? W[Math.min(W.length - 1, Math.floor(t / s * W.length))] : .45; const y = Math.max(.06, v) * 15; d += `M${i * 4 + 2} ${16 - y}V${16 + y}`; } return `<svg class="wv" viewBox="0 0 ${n * 4} 32" preserveAspectRatio="none" aria-hidden="true"><path d="${d}"/></svg>`; }
function now() { const n = q('.now'); if (n) n.style.transform = `translateX(${t2x(T)}px)`; q('.play time').textContent = `${clock(T)} / ${clock(total())}`; }
const edges = no => [0, T, ...lay().flatMap(x => x.c.id === no ? [] : [x.at, x.at + x.len]), ...['overlay', 'text', 'audio'].flatMap(k => track(k).filter(c => c.id !== no).flatMap(c => [c.at, c.at + len(c)])), ...beats()];
// 가까운 자리(앞뒤 끝, 지금 자리, 박자)에 착 붙는다.
function snap(t, no, L = 0) { let best = t, d = 9 / Z, hit = null; for (const e of edges(no)) for (const o of L ? [0, L] : [0]) if (Math.abs(t + o - e) < d) { d = Math.abs(t + o - e); best = e - o; hit = e; } return [Math.max(0, best), hit]; }
function mark(t) { const s = q('.spot'); if (!s) return; s.hidden = t == null; if (t != null) s.style.transform = `translateX(${t2x(t)}px)`; }

function grab(e) {
  if (e.button) return; const roll = q('.roll'), box = roll.getBoundingClientRect(), X = ev => ev.clientX - box.left + roll.scrollLeft, n = e.target.closest('.clip');
  if (!n) { if (e.pointerType === 'touch' && !e.target.closest('.ruler')) { const x0 = e.clientX; roll.addEventListener('pointerup', u => { if (Math.abs(u.clientX - x0) < 6) { pick = ''; seek(x2t(X(u))); paint(); } }, { once: true }); return; } const was = playing; stop(); if (pick) { pick = ''; paint(); } const mv = ev => seek(x2t(X(ev))); mv(e); roll.setPointerCapture(e.pointerId); const up = () => { roll.removeEventListener('pointermove', mv); if (was) play(); }; roll.addEventListener('pointermove', mv); roll.addEventListener('pointerup', up, { once: true }); roll.addEventListener('pointercancel', up, { once: true }); return; }
  const id = n.dataset.id, f = find(id), side = e.target.classList.contains('h') ? (e.target.classList.contains('l') ? 'l' : 'r') : ''; if (pick !== id) { pick = id; qa('.clip.on').forEach(x => x.classList.remove('on')); n.classList.add('on'); inspect(); cards(); }
  const x0 = X(e), L = len(f.c), c = f.c, sp = c.speed || 1; let moved = false, res = null; if (e.pointerType === 'touch' && !side) { /* 손가락으로는 살짝 기다렸다 끈다 */ let held = false; const t = setTimeout(() => { held = true; go(); }, 260), cancel = () => { if (!held) clearTimeout(t); }; roll.addEventListener('pointerup', cancel, { once: true }); roll.addEventListener('pointercancel', cancel, { once: true }); roll.addEventListener('scroll', cancel, { once: true }); return; }
  e.preventDefault(); n.focus({ preventScroll: true }); go();
  function go() {
    roll.setPointerCapture(e.pointerId); n.classList.add('drag');
    const mv = ev => {
      const dx = (X(ev) - x0) / Z; if (!moved && Math.abs(X(ev) - x0) < 4) return; moved = true; let hit = null;
      if (side) {      // 끝을 잡아 자르기
        const top = c.kind === 'image' ? 600 : +(c.sec || 1e4); let d;
        if (side === 'r') { [d, hit] = snap(f.at + L + dx, id); d = Math.max(.1, d - f.at); if (c.out !== undefined) d = Math.min(d, (top - c.in) / sp); n.style.width = d * Z + 'px'; res = c.out !== undefined ? { op: 'trim', clip: id, out: small1(c.in + d * sp) } : { op: 'edit', clip: id, len: small1(d) }; }
        else { [d, hit] = snap(f.at + dx, id); d = Math.min(d - f.at, L - .1); if (c.in !== undefined) d = Math.max(d, -c.in / sp); d = Math.max(d, -f.at); n.style.left = t2x(f.at + d) + 'px'; n.style.width = (L - d) * Z + 'px'; res = c.in !== undefined ? { op: 'trim', clip: id, in: small1(c.in + d * sp) } : { op: 'edit', clip: id, at: small1(f.at + d), len: small1(L - d) }; }
        if (f.k === 'video') seek(side === 'r' ? f.at + Math.max(0, d - .05) : f.at + Math.max(0, d), true);
      } else if (f.k === 'video') {      // 차례 바꾸기
        const t = f.at + dx, V = lay().filter(v => v.c.id !== id), mid = t + L / 2; let to = V.findIndex(v => mid < v.at + v.len / 2); if (to < 0) to = V.length; n.style.transform = `translate(${dx * Z}px,-3px)`; const v = V[to], l = V.at(-1); hit = v ? v.at : l ? l.at + l.len : 0; res = to === f.i ? null : { op: 'move', clip: id, to: to + 1 };
      } else { let t; [t, hit] = snap(f.at + dx, id, L); n.style.left = t2x(t) + 'px'; res = { op: 'move', clip: id, at: small1(t) }; }
      mark(hit);
    };
    const up = () => { roll.removeEventListener('pointermove', mv); roll.removeEventListener('pointercancel', no); mark(null); n.classList.remove('drag'); if (res) act(res); else { paintLine(); } }; const no = () => { res = null; roll.removeEventListener('pointerup', up); up(); };
    roll.addEventListener('pointermove', mv); roll.addEventListener('pointerup', up, { once: true }); roll.addEventListener('pointercancel', no, { once: true });
  }
}
// 재료와 모션을 끌어다 놓기
function spotOf(e) { const r = q('.roll'), t = x2t(e.clientX - r.getBoundingClientRect().left + r.scrollLeft), k = (e.target.closest('.row-t') || {}).dataset, to = ghost.kind === 'audio' ? 'audio' : ghost.kind === 'overlay' ? 'overlay' : k && k.k === 'overlay' ? 'overlay' : 'video'; if (to === 'video') { const V = lay(); let i = V.findIndex(v => t < v.at + v.len / 2); if (i < 0) i = V.length; return { to, index: i + 1, show: V[i] ? V[i].at : total() }; } const [at] = snap(Math.max(0, t), '', 0); return { to, at: small1(at), show: at }; }
function over(e) { if (!ghost) return; e.preventDefault(); mark(spotOf(e).show); }
function land(e) { if (!ghost) return; e.preventDefault(); e.stopPropagation(); const s = spotOf(e), g = ghost; ghost = null; mark(null); if (g.scene) act({ op: 'motion', scene: g.scene.id, values: g.values || first(g.scene), at: s.at }); else act({ op: 'add', path: g.add.path || g.add.id, from: g.add.from, name: g.add.name, ...(s.to === 'video' ? { index: s.index } : { track: s.to, at: s.at }) }); }

/* 고치기 ------------------------------------------------------------- */
function split() { const f = pick && find(pick); if (f && f.k !== 'video' && T > f.at && T < f.at + len(f.c)) return act({ op: 'split', clip: pick, at: small1(T) }); act({ op: 'split', at: small1(T) }); }
function remove() { if (!pick) return toast('뺄 컷을 먼저 골라 주세요'); const f = find(pick), n = nm(f.c.name) || f.c.text; pick = ''; act({ op: 'drop', clip: f.c.id }, { pick: false, say: `「${String(n).slice(0, 20)}」 뺐습니다` }); }
function addText() { act({ op: 'text', text: '여기에 글', at: small1(T), len: 3, style: '자막' }).then(() => { sheet('in'); const t = q('.in-in textarea'); if (t) { t.focus(); t.select(); } }); }
function keys(e) {
  if (e.target.closest('input,textarea,select') || e.isComposing) return; const k = e.key, m = e.ctrlKey || e.metaKey; let did = true;
  if (k === ' ' && !e.target.closest('button:not(.clip)')) toggle(); else if (m && k.toLowerCase() === 'z') back(e.shiftKey ? 'redo' : 'undo'); else if (m && k.toLowerCase() === 'y') back('redo'); else if (!m && k.toLowerCase() === 's') split(); else if (k === 'Delete' || k === 'Backspace') remove(); else if (k === 'ArrowLeft' || k === 'ArrowRight') { stop(); seek(T + (k === 'ArrowLeft' ? -1 : 1) * (e.shiftKey ? 1 : 1 / (doc.fps || 30))); } else if (k === 'Home') seek(0); else if (k === 'End') seek(total()); else if (k === 'Enter' && e.target.classList.contains('clip')) { pick = e.target.dataset.id; paint(); sheet('in'); } else if (k === 'Escape' && page.dataset.up) sheet(''); else did = false; if (did) e.preventDefault();
}

/* 화면: 고친 것이 바로 보이게 집 안 파일을 그 자리에서 이어 튼다. 정확한 완성 모습은 「미리보기」. */
const pool = new Map(); let raf = 0, t0 = 0, T0 = 0;
function media(c, tag) { let m = pool.get(c.id); if (!m || m._u !== c.url) { if (m) m.remove(); m = document.createElement(tag); m._u = c.url; if (tag !== 'img') { m.preload = 'auto'; m.playsInline = true; m.setAttribute('playsinline', ''); } m.src = tag === 'img' ? small(here(c.url), 1080) : here(c.url); pool.set(c.id, m); } return m; }
const gain = db => Math.min(1, 10 ** ((+db || 0) / 20));
function show(quiet) {
  if (!built || !doc) return; const box = q('.mon-in'), use = new Set(), V = lay(), put = (c, local, tag, z, css, vol) => { const m = media(c, tag); use.add(c.id); if (m.parentNode !== box) box.append(m); m.style.cssText = `z-index:${z};${css}`; if (tag !== 'img') { const want = c.in + local * (c.speed || 1); m.playbackRate = c.speed || 1; m.muted = !!c.mute || vol === 0; m.volume = Math.max(0, Math.min(1, vol)); if (!playing) { m.pause(); if (Math.abs(m.currentTime - want) > .02 && m.readyState) m.currentTime = want; else if (!m.readyState) m.onloadedmetadata = () => { m.currentTime = c.in + Math.max(0, T - m._at) * (c.speed || 1); }; } else { if (Math.abs(m.currentTime - want) > .25) m.currentTime = want; if (m.paused) m.play().catch(() => {}); } m._at = T - local; } };
  if (made) { q('.mon').classList.add('made'); } else {
    q('.mon').classList.remove('made'); const lk = c => { const l = c.look || {}; return `filter:brightness(${1 + (+l.bright || 0)}) contrast(${+l.contrast || 1}) saturate(${l.sat ?? 1}) sepia(${Math.max(0, +l.warm || 0) * .35});`; }, fd = (c, x, L) => Math.min(1, c.fade_in ? x / c.fade_in : 1, c.fade_out ? (L - x) / c.fade_out : 1);
    V.forEach((v, i) => { const x = T - v.at; if (x < -.001 || x >= v.len + (i === V.length - 1 && T >= total() - .001 ? .01 : 0)) return; const nx = V[i + 1], k = v.over ? Math.min(1, x / (v.over / doc.fps)) : 1, sl = v.c.trans && /slide/.test(v.c.trans.kind) && k < 1; put(v.c, Math.max(0, Math.min(x, v.len - .03)), v.c.kind === 'image' ? 'img' : 'video', i + 1, `${lk(v.c)}object-fit:${v.c.fit === 'fill' || (doc.fit === 'fill' && v.c.fit !== 'whole') ? 'cover' : 'contain'};object-position:${(v.c.cx ?? .5) * 100}% ${(v.c.cy ?? .5) * 100}%;${sl ? `transform:translateX(${(1 - k) * 100}%)` : `opacity:${k}`}`, gain(v.c.vol) * fd(v.c, x, v.len) * k); });
    track('overlay').forEach((c, i) => { const x = T - c.at; if (x < 0 || x >= len(c)) return; const b = c.box, full = b === 'full' || !b; if (!here(c.url)) return; put(c, x, c.kind === 'image' ? 'img' : 'video', 60 + i, `${lk(c)}object-fit:contain;opacity:${c.opacity ?? 1};${full ? '' : `inset:auto;left:${b.x * 100}%;top:${b.y * 100}%;width:${b.w * 100}%;height:auto;transform:translate(-50%,-50%);`}`, c.mute ? 0 : gain(c.vol)); });
    const voice = track('audio').some(c => c.role === 'voice' && T >= c.at && T < c.at + len(c)); track('audio').forEach(c => { const x = T - c.at; if (x < 0 || x >= len(c) || T >= total()) return; put(c, x, 'audio', 0, 'display:none', c.mute ? 0 : gain(c.vol) * fd(c, x, len(c)) * (voice && c.role === 'music' && doc.duck ? gain(-doc.duck) : 1)); });
  }
  for (const [id, m] of pool) if (!use.has(id)) { if (m.pause) m.pause(); m.remove(); if (pool.size > 24 || !find(id)) { m.removeAttribute('src'); pool.delete(id); } }
  if (playing) { const nx = V.find(v => v.at > T && v.at - T < 2); if (nx && nx.c.kind !== 'image') { const m = media(nx.c, 'video'); if (m.readyState && Math.abs(m.currentTime - nx.c.in) > .1 && !m.parentNode) m.currentTime = nx.c.in; } }
  box.querySelectorAll('.say').forEach(n => n.remove()); if (!made) track('text').forEach(c => { if (T < c.at || T >= c.at + len(c)) return; const y = c.y ?? { top: .15, center: .5, lower: .66, bottom: .8 }[c.where] ?? (c.style === '제목' ? .15 : c.style === '강조' ? .66 : .8), z = { 자막: 5.8, 제목: 11.5, 강조: 8.4, 작게: 3.6 }[c.style] || 5.8; const n = el(`<div class="say" data-id="${c.id}" style="left:${(c.x ?? .5) * 100}%;top:${y * 100}%;font-size:${z * (c.scale || 1)}cqmin;color:#${c.color || (c.style === '강조' ? 'FFE14A' : 'fff')}"></div>`); n.textContent = c.text; box.append(n); });
  now(); if (!quiet && playing) { const r = q('.roll'), x = t2x(T); if (x > r.scrollLeft + r.clientWidth - 60 || x < r.scrollLeft) r.scrollLeft = x - 80; }
}
function seek(t, quiet) { T = Math.max(0, Math.min(total(), t)); if (playing) { t0 = performance.now(); T0 = T; } if (made) made = null, monitor(); show(quiet); }
function play() { if (!total()) return; if (made) { const v = q('.made-v'); if (v) v.play(); return; } if (T >= total() - .05) T = 0; playing = true; t0 = performance.now(); T0 = T; btn(); const f = () => { if (!playing) return; T = T0 + (performance.now() - t0) / 1000; if (T >= total()) { T = total(); stop(); return; } show(); raf = requestAnimationFrame(f); }; f(); }
function stop() { if (!playing) return; playing = false; cancelAnimationFrame(raf); btn(); show(); }
const toggle = () => { if (made) { const v = q('.made-v'); v && (v.paused ? v.play() : v.pause()); } else playing ? stop() : play(); };
const btn = () => { const b = q('[data-a=play]'); b.innerHTML = icon(playing ? 'pause' : 'play'); b.setAttribute('aria-label', playing ? '멈춤' : '재생'); };
function monitor() { const m = q('.mon-in'); m.style.setProperty('--ar', doc.size[0] / doc.size[1]); const old = q('.made-v'); if (old) old.remove(); if (made) { [...pool.values()].forEach(x => { x.pause && x.pause(); x.remove(); }); m.querySelectorAll('.say').forEach(n => n.remove()); const v = el(`<video class="made-v" src="${esc(here(made.url))}" controls playsinline autoplay></video>`); m.append(v); } }

/* 오른쪽: 고른 컷 ------------------------------------------------------ */
function inspect() {
  const box = q('.in-in'), h = q('.bn-in h2'), f = pick && find(pick); if (box.contains(document.activeElement) && box._id === (pick || '-') && /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) return; box._id = pick || '-';
  const row = (l, x) => `<label class="fld"><span>${l}</span>${x}</label>`, sl = (l, k, v, a, b, s, u = '') => row(l, `<input type="range" data-r="${k}" min="${a}" max="${b}" step="${s}" value="${v}" aria-label="${l}"><output>${v}${u}</output>`), sel = (l, k, v, o) => row(l, `<span class="pick"><select data-s="${k}" aria-label="${l}">${o.map(([i, t]) => `<option value="${i}"${i === v ? ' selected' : ''}>${t}</option>`).join('')}</select></span>`), num = (l, k, v) => row(l, `<input class="field" type="number" step="0.1" min="0" data-m="${k}" value="${small1(v)}" aria-label="${l}">`);
  if (!f) { h.textContent = '작업 전체'; box.innerHTML = `<section>${sel('크기', 'size', (SIZES.find(s => s[0] === ({ '0.56': '세로', '1.78': '가로', '1.00': '정사각', '0.80': '4:5' })[(doc.size[0] / doc.size[1]).toFixed(2)]) || ['세로'])[0], SIZES.map(s => [s[0], s[0] === s[1] ? s[0] : `${s[0]} ${s[1]}`]))}${sel('초당 장', 'fps', String(doc.fps), [['24', '24'], ['30', '30'], ['60', '60']])}</section><section><h3>소리</h3>${sl('말할 때 음악', 'duck', +doc.duck || 0, 0, 24, 1, ' dB 낮춤')}</section><section><h3>그림</h3>${sl('필름 결', 'grain', +doc.grain || 0, 0, 1, .05)}</section><p class="hint">컷을 누르면 그 컷의 값이 나옵니다</p>`; wire(null); return; }
  const c = f.c, k = f.k, fr = c.from || {}, lk = c.look || {}; h.textContent = k === 'video' ? `${f.i + 1}번 컷` : fr.tool === 'motion' ? '모션' : NAME[k];
  if (fr.tool === 'motion') { const s = arr(scenes).find(x => x.id === fr.scene); if (s) return tune(s, c); if (!scenes) { loadScenes().then(inspect); } }
  const made1 = /video|overlay/.test(k) && c.kind !== 'audio' && fr.tool && fr.tool !== 'upload' && fr.tool !== 'motion';
  box.innerHTML = `${k === 'text' ? `<section><textarea class="area" rows="3" data-t="text" aria-label="글">${esc(c.text)}</textarea><div class="chips4" role="radiogroup" aria-label="모양">${STYLES.map(s => `<button role="radio" aria-checked="${c.style === s}" data-style="${s}">${s}</button>`).join('')}</div>${sel('자리', 'where', c.where || 'auto', WHERE)}${sl('크기', 'scale', +(c.scale || 1), .5, 2, .05)}${row('색', `<input type="color" data-color value="#${(c.color || 'FFFFFF').toLowerCase()}" aria-label="색">`)}</section><section>${num('시작', 'at', c.at)}${num('길이', 'len', len(c))}</section>` : `<section class="who-made"><b>${esc(nm(c.name))}</b><small>${esc([TOOL[toolOf(c)] || toolOf(c), fr.model && fr.model !== toolOf(c) ? fr.model : '', fr.seed != null ? '씨앗 ' + fr.seed : ''].filter(Boolean).join(' · '))}</small></section>
    ${made1 ? `<section class="remake"><textarea class="area" rows="3" aria-label="만들 말">${esc(fr.prompt || '')}</textarea><div><button class="solid" data-re="">다시 만들기</button><button class="ghost" data-re="menu">다른 도구로</button></div></section>` : ''}
    <section><h3>길이</h3>${c.kind === 'image' ? num('초', 'len', len(c)) : `${num('시작', 'in', c.in)}${num('끝', 'out', c.out)}${sl('빠르기', 'speed', +(c.speed || 1), .25, 4, .05, '배')}`}${k !== 'video' ? num('놓인 때', 'at', c.at) : ''}</section>
    ${k === 'video' ? `<section><h3>들어올 때</h3>${sel('전환', 'trans', (c.trans || {}).kind || 'cut', TRANS)}${c.trans ? sl('길이', 'transsec', +c.trans.sec, .1, 2, .1, '초') : ''}</section>` : ''}
    ${k === 'audio' ? `<section>${sel('갈래', 'role', c.role || 'voice', ROLE)}</section>` : ''}
    ${k === 'audio' || c.sound ? `<section><h3>소리</h3>${sl('음량', 'db', +(c.vol || 0), -40, 12, 1, ' dB')}${sl('서서히 켜기', 'fin', +(c.fade_in || 0), 0, 5, .1, '초')}${sl('서서히 끄기', 'fout', +(c.fade_out || 0), 0, 5, .1, '초')}<div class="acts2"><button class="ghost" data-mute aria-pressed="${!!c.mute}">${c.mute ? '소리 켜기' : '소리 끄기'}</button>${k === 'video' && !c.mute ? '<button class="ghost" data-off>소리 떼기</button>' : ''}</div></section>` : ''}
    ${k !== 'audio' ? `<section><h3>그림</h3>${sel('맞춤', 'fit', c.fit || 'whole', [['whole', '잘리지 않게'], ['fill', '채우기']])}${k === 'overlay' ? sl('진하기', 'opacity', +(c.opacity ?? 1), 0, 1, .05) : ''}${sl('밝기', 'bright', +(lk.bright || 0), -.4, .4, .02)}${sl('또렷함', 'contrast', +(lk.contrast || 1), .5, 1.6, .02)}${sl('색 진하기', 'sat', +(lk.sat ?? 1), 0, 2, .02)}${sl('따뜻함', 'warm', +(lk.warm || 0), -1, 1, .05)}</section>` : ''}`}`;
  wire(c, k);
}
function wire(c, k) {
  const box = q('.in-in'), id = c && c.id, S = { bright: 'look', contrast: 'look', sat: 'look', warm: 'look' };
  const op = (n, v) => !c ? n === 'duck' ? { op: 'duck', db: v } : n === 'grain' ? { op: 'grain', amount: v } : { op: 'set', [n]: v } : S[n] ? { op: 'look', clip: id, [n]: v } : n === 'speed' ? { op: 'speed', clip: id, speed: v } : n === 'db' ? { op: 'volume', clip: id, db: v } : n === 'fin' ? { op: 'fade', clip: id, in: v } : n === 'fout' ? { op: 'fade', clip: id, out: v } : n === 'transsec' ? { op: 'trans', clip: id, kind: c.trans.kind, sec: v } : n === 'trans' ? { op: 'trans', clip: id, kind: v } : n === 'fit' ? { op: 'fit', clip: id, fit: v } : n === 'at' && k !== 'text' ? { op: 'move', clip: id, at: v } : n === 'in' || n === 'out' || (n === 'len' && k !== 'text') ? { op: 'trim', clip: id, [n]: v, ...(n === 'in' ? { keep_at: true } : {}) } : { op: 'edit', clip: id, [n]: v };
  box.querySelectorAll('[data-r]').forEach(r => { const n = r.dataset.r, o = r.nextElementSibling, u = o.textContent.replace(/^[-\d.]+/, ''), p = () => r.style.setProperty('--p', (r.value - r.min) / (r.max - r.min) * 100 + '%'); p(); let t = 0; r.oninput = () => { o.textContent = +r.value + u; p(); clearTimeout(t); t = setTimeout(() => act(op(n, +r.value)), 220); }; });
  box.querySelectorAll('[data-s]').forEach(s => { s.onchange = () => { const v = s.dataset.s === 'fps' ? +s.value : s.value; s.blur(); act(op(s.dataset.s, v)); }; }); box.querySelectorAll('[data-m]').forEach(i => { i.onchange = () => act(op(i.dataset.m, +i.value)); });
  const t = box.querySelector('[data-t]'); if (t) { let w = 0; t.oninput = () => { clearTimeout(w); w = setTimeout(() => t.value.trim() && act({ op: 'edit', clip: id, text: t.value }), 320); }; } const col = box.querySelector('[data-color]'); if (col) col.onchange = () => act({ op: 'edit', clip: id, color: col.value });
  box.onclick = e => { const b = e.target.closest('button'); if (!b || !c) return; const d = b.dataset; if (d.style) act({ op: 'edit', clip: id, style: d.style }); else if ('mute' in d) act({ op: 'volume', clip: id, mute: !c.mute }); else if ('off' in d) act({ op: 'sound', clip: id }); else if (d.re === '') remake([id], toolOf(c), b.closest('.remake').firstElementChild.value); else if (d.re === 'menu') toolsMenu(b, [id], b.closest('.remake').firstElementChild.value); };
}
const toolsMenu = (at, ids, prompt) => menu(at, ['local', 'kling', 'dropshot', 'topview'].map(t => ['video', TOOL[t], () => remake(ids, t, prompt)]));
async function remake(ids, tool, prompt) { sheet(''); try { got(await api(`/api/bench/${enc(doc.id)}/remake`, 'POST', { clips: ids, tool, prompt })); } catch (e) { toast(e.message); } }

/* 컷 표와 휴대폰의 컷 카드 --------------------------------------------- */
function table() {
  const box = q('.tab'), V = lay(), on = new Set(arr(box._on).filter(i => V.some(v => v.c.id === i))); box._on = [...on];
  box.innerHTML = `<div class="cut-tab" tabindex="0"><table><thead><tr><th><input type="checkbox" aria-label="모두 고르기"></th><th></th><th>장면</th><th>쓸 구간</th><th>길이</th><th>빠르기</th><th>전환</th><th>도구</th></tr></thead><tbody>${V.map((v, i) => { const c = v.c; return `<tr data-id="${c.id}" class="${c.id === pick ? 'on' : ''}"><td><input type="checkbox" ${on.has(c.id) ? 'checked' : ''} aria-label="${i + 1}번 고르기"></td><td><button class="tt" aria-label="${i + 1}번 컷 보기"><b>${i + 1}</b>${thumb(c, 90)}</button></td><td class="nm">${esc((c.from || {}).prompt || nm(c.name))}</td><td class="iv"><input type="number" step="0.1" data-f="in" value="${small1(c.in)}" aria-label="시작">~<input type="number" step="0.1" data-f="out" value="${small1(c.out)}" aria-label="끝"></td><td class="nv">${small1(len(c))}초</td><td><input type="number" step="0.05" min="0.25" max="4" data-f="speed" value="${c.speed || 1}" aria-label="빠르기"></td><td><select data-f="trans" aria-label="전환">${TRANS.map(([a, b]) => `<option value="${a}"${((c.trans || {}).kind || 'cut') === a ? ' selected' : ''}>${b}</option>`).join('')}</select></td><td class="nv">${esc(TOOL[toolOf(c)] || toolOf(c))}</td></tr>`; }).join('')}</tbody></table></div><div class="tab-do"${on.size ? '' : ' hidden'}><span>${on.size}컷 골랐습니다</span><button class="solid">다시 만들기</button><button class="ghost">다른 도구로</button></div>`;
  box.onchange = e => { const i = e.target, tr = i.closest('tr[data-id]'); if (i.type === 'checkbox') { if (!tr) box._on = i.checked ? V.map(v => v.c.id) : []; else i.checked ? on.add(tr.dataset.id) : on.delete(tr.dataset.id), box._on = [...on]; table(); return; } const f = i.dataset.f, clip = tr.dataset.id; act(f === 'speed' ? { op: 'speed', clip, speed: +i.value } : f === 'trans' ? { op: 'trans', clip, kind: i.value } : { op: 'trim', clip, [f]: +i.value }); };
  box.onclick = e => { const t = e.target.closest('.tt'); if (t) { pick = t.closest('tr').dataset.id; seek(find(pick).at); paint(); } }; const [re, ot] = box.querySelectorAll('.tab-do button'); re.onclick = () => remake([...on], 'local', ''); ot.onclick = () => toolsMenu(ot, [...on], '');
}
function cards() {
  const box = q('.cards-row'); if (!box || !doc) return; const V = lay(), f = pick && find(pick), i = f && f.k === 'video' ? f.i : -1, others = ['text', 'overlay', 'audio'].flatMap(k => track(k).map(c => ({ k, c })));
  box.innerHTML = `<div class="cc">${V.map((v, n) => `<button class="card-c${n === i ? ' on' : ''}" data-id="${v.c.id}">${thumb(v.c, 160)}<b>${n + 1}</b><small>${small1(v.len)}초</small></button>`).join('')}<button class="card-c plus" data-a="bin" aria-label="재료함">${icon('plus')}</button></div>${others.length ? `<div class="oo">${others.map(({ k, c }) => `<button class="chip-c${c.id === pick ? ' on' : ''}" data-id="${c.id}">${icon(k === 'audio' ? 'voice' : k === 'text' ? 'pen' : 'layers')}<span>${esc(nm(c.name) || c.text)}</span></button>`).join('')}</div>` : ''}
    ${f ? `<div class="cut-ed">${f.c.kind !== 'image' && f.c.in !== undefined ? `<div class="duo" style="--a:${f.c.in / f.c.sec * 100}%;--b:${f.c.out / f.c.sec * 100}%"><input type="range" min="0" max="${f.c.sec}" step="0.05" value="${f.c.in}" aria-label="시작"><input type="range" min="0" max="${f.c.sec}" step="0.05" value="${f.c.out}" aria-label="끝"></div>` : ''}<div class="act-c">${i >= 0 ? `<button class="ghost" data-mv="-1"${i ? '' : ' disabled'} aria-label="앞으로">${icon('left')}</button><button class="ghost" data-mv="1"${i < V.length - 1 ? '' : ' disabled'} aria-label="뒤로">${icon('right')}</button>` : ''}<button class="ghost" data-a="split">나누기</button><button class="ghost" data-a="inspect">고치기</button><button class="ghost" data-a="drop" aria-label="빼기">${icon('bin')}</button></div></div>` : ''}`;
  box.onclick = e => { const c = e.target.closest('[data-id]'), m = e.target.closest('[data-mv]'); if (c) { pick = c.dataset.id; stop(); seek(find(pick).at + .01); paint(); } if (m) act({ op: 'move', clip: pick, to: i + 1 + +m.dataset.mv }); };
  const d = box.querySelectorAll('.duo input'); d.forEach((r, n) => { r.oninput = () => { if (n ? +r.value < +d[0].value + .1 : +r.value > +d[1].value - .1) r.value = n ? +d[0].value + .1 : +d[1].value - .1; r.parentNode.style.setProperty(n ? '--b' : '--a', r.value / f.c.sec * 100 + '%'); const m = pool.get(f.c.id); if (m && m.readyState) m.currentTime = +r.value; }; r.onchange = () => act({ op: 'trim', clip: f.c.id, [n ? 'out' : 'in']: +r.value }); });
  const on = box.querySelector('.card-c.on'); if (on) on.parentNode.scrollLeft = on.offsetLeft - on.parentNode.clientWidth / 2 + 40;
}

/* 만들기: 미리보기 · 내보내기 · 컷 다시 만들기 ----------------------------- */
async function preview() { try { stop(); got(await api(`/api/bench/${enc(doc.id)}/preview`, 'POST', {})); } catch (e) { toast(e.message); } }
function exportMenu(at) { const run = (preset, codec) => async () => { try { stop(); got(await api(`/api/bench/${enc(doc.id)}/export`, 'POST', { preset, codec })); } catch (e) { toast(e.message); } }, r = doc.size[0] / doc.size[1], me = r < .7 ? '세로' : r > 1.3 ? '가로' : '정사각', o = [...EXPORT].sort((a, b) => (b[0] === me) - (a[0] === me)); menu(at, [...o.map(([p, n]) => ['save', n, run(p, 'h264')]), ['save', `${o[0][1]} · 작은 파일`, run(o[0][0], 'hevc')]]); }
function got(r) { const j = r && r.job; if (j) news({ bench: doc.id, job: typeof j === 'object' ? j : { id: j, state: 'queue' } }); }
function news(d) {
  if (!d) { if ($('stage').dataset.view === 'bench' && doc) openDoc(doc.id); return; } if (d.bin) loadBin(); if (!doc || (d.bench && d.bench !== doc.id) || !built) return;
  if (d.changed && !page.querySelector('.clip.drag')) openDoc(doc.id); const j = d.job; if (!j) return;
  job = { ...(job && job.id === j.id ? job : {}), ...j }; if (job.state === 'done') { if (job.kind === 'preview' && here(job.url)) { made = job; monitor(); show(); job = null; } else if (job.kind === 'remake') { toast('새 컷으로 바꿔 끼웠습니다'); job = null; loadBin(); } say('다 됐습니다'); } else if (job.state === 'stop') job = null; paintJob();
}
function paintJob() {
  const n = q('.bn-job'); page.classList.toggle('asking', !!(job && job.credit && job.credit.state === 'wait')); q('.bn-ask') && q('.bn-ask').remove(); if (!job) { n.replaceChildren(); return; }
  if (job.credit && job.credit.state === 'wait') { const w = el('<div class="bn-ask"></div>'); w.append(creditCard(job.credit, c => { job.credit = c; if (c.state === 'no') job = null; paintJob(); })); page.append(w); n.replaceChildren(); return; }
  if (/^(fail|error)/.test(job.state)) { const w = job.why || {}; n.innerHTML = `<b>${esc(w.text || job.error || '만들다가 멈췄습니다')}</b><button class="ghost">닫기</button>`; n.lastChild.onclick = () => { job = null; paintJob(); }; return; }
  if (job.state === 'done') { n.innerHTML = `<a class="ghost" href="${esc(here(job.url))}" download="${esc(job.name || '완성.mp4')}">${icon('save')}내려받기${job.size ? ` ${size(job.size)}` : ''}</a><button class="ib" aria-label="닫기">${icon('close')}</button>`; n.lastChild.onclick = () => { job = null; paintJob(); }; return; }
  n.innerHTML = `<i style="--p:${(+job.progress || 0) * 100}%"></i><b>${{ preview: '미리보기', export: '내보내는 중', remake: '컷 다시 만드는 중' }[job.kind] || '만드는 중'} ${Math.round((+job.progress || 0) * 100)}%</b><button class="ib" aria-label="중단">${icon('stop')}</button>`; n.lastChild.onclick = async () => { try { await api(`/api/bench/${enc(doc.id)}/jobs/${enc(job.id)}/stop`, 'POST', {}); job = null; paintJob(); } catch (e) { toast(e.message); } };
}
function paint() {
  if (!built || !doc) return; page.dataset.mode = mode; q('.bn-name b').textContent = doc.name; const r = doc.size[0] / doc.size[1]; q('.pick-size').textContent = r < .6 ? '9:16' : r < .9 ? '4:5' : r < 1.2 ? '1:1' : '16:9'; q('[data-a=undo]').disabled = doc.undo === false; q('[data-a=redo]').disabled = doc.redo === false; q('[data-a=mode]').textContent = mode === 'line' ? '컷 표' : '줄'; q('.bn-line [data-a=drop]').disabled = !pick;
  if (fitZ) fit(); monitor(); paintLine(); inspect(); cards(); if (mode === 'table') table(); show(true); paintJob();
}
addEventListener('house:benchnews', e => news(e.detail));
// 사진관에서 넘어온 것
addEventListener('house:bench', async e => { const x = e.detail; location.hash = '#/bench'; for (let i = 0; i < 40 && !doc; i++) await new Promise(o => setTimeout(o, 100)); await loadBin(); const b = bin.find(y => y.url === x.url || y.id === x.id); put(b || { path: x.path || x.id, name: x.name, kind: x.kind, from: x.from }); });
export const Bench = { open() { if (!built) { build(); btn(); } load(); }, close() { if (built) stop(); } };
