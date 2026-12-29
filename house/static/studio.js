// 사진관. 왼쪽은 프리셋 벽, 가운데는 뷰파인더와 결과, 오른쪽은 촬영 설정. 좁은 화면에서는 두 판이 아래에서 올라온다.
import { icon } from './icons.js';
import { esc } from './md.js';
import { creditCard, $, el, api, arr, here, small, menu, toast, say, upload, size, nameOf } from './ui.js';

const page = $('studio'), q = s => page.querySelector(s), qa = s => [...page.querySelectorAll(s)];
const enc = encodeURIComponent, same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

/* 고를 것. 서버가 options 로 되는 것만 알려 주면 그것으로 바뀐다. */
const BASE = {
  framing: [['full', '전신'], ['knee', '무릎 위'], ['half', '상반신'], ['close', '클로즈업'], ['detail', '부분']],
  facing: [['front', '정면'], ['45', '45도'], ['side', '측면'], ['back', '후면']],
  angle: [['high', '위에서'], ['eye', '눈높이'], ['low', '아래에서']],
  lens: [['24', '24'], ['35', '35'], ['50', '50'], ['85', '85'], ['135', '135']],
  light: [['natural', '자연광'], ['studio', '스튜디오'], ['back', '역광'], ['night', '야간'], ['cinema', '시네마틱']],
  ratio: [['9:16', '9:16'], ['4:5', '4:5'], ['1:1', '1:1'], ['16:9', '16:9'], ['custom', '직접']],
  quality: [['fast', '빠르게', 'FAST'], ['standard', '보통', 'STANDARD'], ['master', '최고로', 'MASTER']],
  fix: [['face', '얼굴'], ['hands', '손'], ['body', '전신 비율']],
  motion: [['subtle', '가만히 숨 쉬기'], ['runway', '런웨이 걷기'], ['turn', '돌아서기'], ['pose', '자세 바꾸기'], ['street', '거리 걷기'], ['beauty', '얼굴 가까이'], ['fabric', '원단·제품'], ['dance', '춤'], ['sing', '노래하기'], ['daily', '일상 몸짓'], ['act', '연기']],
  camera: [['still', '고정'], ['in', '돌리 인'], ['out', '돌리 아웃'], ['left', '왼쪽 트래킹'], ['right', '오른쪽 트래킹'], ['orbit', '오빗'], ['follow', '앞에서 따라가기'], ['behind', '뒤에서 따라가기'], ['up', '크레인 업'], ['down', '크레인 다운'], ['tilt', '틸트 업'], ['hand', '핸드헬드'], ['whip', '휩 팬'], ['slider', '슬라이더']],
  sound: [['none', '없이'], ['room', '현장음'], ['voice', '말소리'], ['music', '음악']],
  tool: [['local', '이 PC']],
};
const LABEL = { framing: '구도', facing: '방향', angle: '각도', lens: '렌즈', light: '빛', ratio: '비율' }, KEYS = Object.keys(LABEL);
const pick = (o, k) => {
  const src = o && ((o.shot && o.shot[k]) || o[k]); if (!Array.isArray(src)) return BASE[k].map(([id, label, sub]) => ({ id, label, sub }));
  return src.map(x => { const v = typeof x === 'object' ? x : { id: x }, b = BASE[k].find(y => y[0] === String(v.id)) || []; return { sub: b[2], ...v, id: String(v.id), label: v.label || b[1] || String(v.id) }; });
};
// 아직 찍은 사진이 없는 자리는 방 사진을 흐리게 깐 빈 자리다.
const pic = p => small(here(p && p.thumb), 640), EMPTY = '<em class="bare-shot"></em>';

const isVid = p => (p.for || 'image') === 'video';

const N = { preset: '', prompt: '', quality: 'standard', shot: { framing: 'full', facing: 'front', angle: 'eye', lens: '85', light: 'natural', ratio: '4:5' }, loras: [], fix: {}, seed: '', refs: [], cuts: [], image: '' };
let tab = 'image', cut = 0, table = false; const kept = {};
const VID = () => tab === 'video', C = () => N.cuts[cut] || N.cuts[0] || {};
const freshCut = (x = {}) => ({ prompt: '', seconds: 5, framing: 'full', lens: '50', light: 'natural', motion: 'subtle', camera: 'still', sound: 'none', tool: 'local', ...x });
let presets = [], opt = {}, jobs = [], days = [], list = [], day = '', shown = null, plan = null, built = false, planT, wait = 0, pair = false, mode = '';
const P = () => presets.find(p => p.id === N.preset);
const ratio = () => { const s = N.shot; if (s.ratio === 'custom') return (+s.w || 1) / (+s.h || 1); const [a, b] = String(s.ratio).split(':'); return (+a / +b) || .8; };

/* 사람 그림자: 고른 구도와 방향을 그 자리에서 보여 준다 */
const BODY = {
  front: '<ellipse cx="30" cy="13" rx="9" ry="11"/><path d="M26 22h8v6c9 1 15 4 16 12l4 41-6 1-7-29-1 20 4 31-3 53h-8l-3-49-3 49h-8l-3-53 4-31-1-20-7 29-6-1 4-41c1-8 7-11 16-12z"/>',
  side: '<path d="M21 12c0-7 5-10 10-10s9 4 9 9l3 5-3 1c0 5-2 7-6 7l1 5c7 4 8 14 6 24l-3 21 3 28-2 50h8v6H31l-1-54-6-30 2-23c-4-13-3-23 1-29l-1-4c-3-1-5-3-5-6z"/>',
  back: '<path d="M18 12C18 4 24 1 30 1s12 3 12 11l1 18c5 2 7 5 7 10l4 41-6 1-7-29-1 20 4 31-3 53h-8l-3-49-3 49h-8l-3-53 4-31-1-20-7 29-6-1 4-41c0-5 2-8 7-10z"/>',
};
const body = f => f === '45' ? `<g transform="translate(5) scale(.83 1)">${BODY.front}</g>` : BODY[f] || BODY.front;
const CROP = { full: [-10, 178], knee: [-6, 122], half: [-5, 74], close: [-5, 40], detail: [28, 34] };
const fig = (frame, face) => { const [y, h] = CROP[frame] || CROP.full, w = h * .8; return `<svg viewBox="${30 - w / 2} ${y} ${w} ${h}" aria-hidden="true"><g vector-effect="non-scaling-stroke">${body(face).replace(/<(ellipse|path) /g, '<$1 vector-effect="non-scaling-stroke" ')}</g></svg>`; };
const angled = a => ({ high: '<path d="M4 6l11 8M15 14l-4.500-.6M15 14l-1.800-4M8 20h12"/>', eye: '<path d="M3 12h13M16 12l-3.500-3M16 12l-3.500 3M20 6v12"/>', low: '<path d="M4 18l11-8M15 10l-4.500.6M15 10l-1.800 4M8 4h12"/>' }[a] || '<path d="M4 12h16"/>');
const line = d => `<svg class="i" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
const shape = id => { const [a, b] = id.split(':').map(Number); if (!b) return line('<path d="M4 9V4h5M20 15v5h-5M4 4l6 6M20 20l-6-6"/>'); const k = 17 / Math.max(a, b); return line(`<rect x="${12 - a * k / 2}" y="${12 - b * k / 2}" width="${a * k}" height="${b * k}" rx="1.500"/>`); };

/* 짓기 ---------------------------------------------------------------- */
function build() {
  built = true;
  page.innerHTML = `
  <aside class="st-wall" aria-label="프리셋"><header><div class="two" role="tablist" aria-label="사진관"><button role="tab" data-t="image">사진</button><button role="tab" data-t="video">영상</button></div><button class="ib" data-a="bring" aria-label="프리셋 불러오기">${icon('up')}</button><button class="ib st-x" data-a="down" aria-label="닫기">${icon('close')}</button><input type="file" accept=".json,application/json" hidden></header><div class="walls"></div></aside>
  <section class="st-mid">
    <header class="st-bar"><div class="two small" role="tablist" aria-label="사진관"><button role="tab" data-t="image">사진</button><button role="tab" data-t="video">영상</button></div><div class="days" role="radiogroup" aria-label="날짜"></div><button class="ib" data-a="folder" aria-label="결과 폴더 열기">${line('<path d="M3.500 18V6.500a1 1 0 0 1 1-1h4.700l2 2.500h8.300a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1h-15a1 1 0 0 1-1-1z"/>')}</button><button class="ib" data-a="again" aria-label="새로고침">${icon('again')}</button></header>
    <div class="st-view"><div class="frame"></div></div>
    <div class="cuts" hidden></div>
    <div class="st-run" role="status"></div>
    <div class="strip" aria-label="결과"></div>
    <form class="st-say"><div class="refs"></div><textarea rows="1" placeholder="무엇을 찍을까요" aria-label="찍을 장면"></textarea><p class="est"></p>
      <div class="bar"><button type="button" class="ib" data-a="ref" aria-label="참고 사진 넣기">${icon('clip')}</button><input type="file" accept="image/*" multiple hidden><button type="button" class="hand" data-a="wall" aria-label="프리셋 고르기"><img alt=""></button><button type="button" class="hand sum" data-a="set"><span></span></button><span class="grow"></span><button class="solid">찍기</button></div></form>
  </section>
  <aside class="st-set" aria-label="촬영 설정"><header><h2>촬영 설정</h2><button class="ib st-x" data-a="down" aria-label="닫기">${icon('close')}</button></header><div class="set-in"></div></aside>
  <div class="st-veil" data-a="down"></div>`;
  const t = q('textarea'), f = q('.st-say'), [bring, ref] = qa('input[type=file]');
  const grow = () => { t.style.height = 'auto'; t.style.height = Math.min(t.scrollHeight, 150) + 'px'; };
  t.oninput = () => { N.prompt = t.value; grow(); changed(); };
  t.onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.keyCode !== 229 && !matchMedia('(hover:none)').matches) { e.preventDefault(); f.requestSubmit(); } };
  f.onsubmit = e => { e.preventDefault(); make(); };
  bring.onchange = async () => { const x = bring.files[0]; bring.value = ''; if (!x) return; try { const p = await api('/api/studio/presets/import', 'POST', JSON.parse(await x.text())); await loadPresets(); toast(`「${(p && p.name) || x.name}」 들여놓았습니다`); } catch (e) { toast(e instanceof SyntaxError ? '프리셋 파일을 골라 주세요' : e.message); } };
  ref.onchange = () => { refs([...ref.files]); ref.value = ''; };
  page.addEventListener('paste', e => { const fs = [...(e.clipboardData || {}).files || []].filter(x => /^image/.test(x.type)); if (fs.length) { e.preventDefault(); refs(fs); } });
  page.addEventListener('dragover', e => { if (e.dataTransfer && [...e.dataTransfer.types].includes('Files')) e.preventDefault(); });
  page.addEventListener('drop', e => { const fs = [...(e.dataTransfer || {}).files || []].filter(x => /^image/.test(x.type)); if (fs.length) { e.preventDefault(); refs(fs); } });
  page.addEventListener('keydown', e => { if (e.key === 'Escape' && page.dataset.up) { e.preventDefault(); sheet(''); } });
  page.addEventListener('click', e => {
    const tb = e.target.closest('[data-t]'); if (tb) return turn(tb.dataset.t);
    const b = e.target.closest('[data-a]'); if (!b) return; const a = b.dataset.a;
    if (a === 'wall' || a === 'set') sheet(a); else if (a === 'down') sheet(''); else if (a === 'ref') ref.click(); else if (a === 'bring') bring.click();
    else if (a === 'again') refresh(b); else if (a === 'folder') folder();
  });
  setInterval(tick, 500);
}
// 사진과 영상은 같은 틀을 쓰고, 고른 것은 저마다 기억한다.
function turn(t) {
  if (t === tab) return; kept[tab] = structuredClone({ ...N }); tab = t; shown = null; pair = false; mode = ''; plan = null; page.dataset.tab = t;
  if (kept[t]) Object.assign(N, kept[t]); else { N.preset = ''; const p = presets.find(x => isVid(x) === VID()); if (p) wear(p); }
  q('.st-say textarea').placeholder = VID() ? '무슨 이야기인가요' : '무엇을 찍을까요'; wall(); settings(); cuts(); refRow(); loadResults(); paint(); changed();
}
function sheet(w) { const was = page.dataset.up; w ? page.dataset.up = w : delete page.dataset.up; const n = w ? q(w === 'wall' ? '.st-wall .st-x' : '.st-set .st-x') : was && q(`[data-a=${was}]`); if (n) setTimeout(() => n.focus({ preventScroll: true }), 40); }
async function folder() { try { await api('/api/studio/open', 'POST', { id: shown ? shown.id : '', day }); toast('폴더를 열었습니다'); } catch (e) { toast(e.message); } }
async function refresh(b) { b && b.classList.add('turn'); await load(); b && setTimeout(() => b.classList.remove('turn'), 500); }

/* 가져오기 ------------------------------------------------------------- */
async function load() { await Promise.all([loadPresets(), loadOptions(), loadJobs(), loadResults()]); paint(); changed(); }
async function loadPresets() { try { presets = arr(await api('/api/studio/presets')); if (!P() && !opt.now) { const f = presets.find(x => isVid(x) === VID()); if (f) wear(f); } wall(); } catch (e) { toast(e.message); } }
async function loadOptions() { try { opt = (await api('/api/studio/options')) || {}; if (opt.now) take(opt.now); } catch (e) { opt = {}; } settings(); }
async function loadJobs() { try { jobs = arr(await api('/api/studio/jobs')); jobs.forEach(j => { j.at = Date.now(); }); } catch (e) {} }
async function loadResults(d = day) {
  try { const r = await api('/api/studio/results?for=' + tab + (d ? '&day=' + enc(d) : '')); list = arr(r).filter(x => (x.kind === 'video') === VID()); days = Array.isArray(r.days) ? r.days.map(x => typeof x === 'object' ? x : { day: x }) : days; day = r.day || d || (days[0] && days[0].day) || ''; if (shown) shown = list.find(x => x.id === shown.id) || shown; } catch (e) {}
  strip(); daysRow();
}
// 말로 바꾼 것도, 프리셋을 고른 것도 여기로 들어온다.
function take(n) {
  for (const k of ['preset', 'quality', 'seed', 'prompt']) if (n[k] !== undefined && n[k] !== null) N[k] = k === 'prompt' ? n[k] : String(n[k]);
  if (n.shot) { N.shot = { ...N.shot, ...n.shot }; if (n.shot.lens) N.shot.lens = String(n.shot.lens).replace(/mm$/, ''); }
  if (n.loras) N.loras = arr(n.loras).map(x => ({ model: .8, words: [], ...x, model: +(x.model ?? x.strength ?? .8) }));
  if (n.cuts) { N.cuts = arr(n.cuts).map(freshCut); cut = Math.min(cut, Math.max(0, N.cuts.length - 1)); } if (n.image !== undefined) N.image = n.image;
  if (n.fix) N.fix = { ...n.fix }; if (n.refs) N.refs = arr(n.refs);
}
function wear(p) { take({ quality: 'standard', loras: [], ...p, preset: p.id, prompt: undefined, fix: p.fix || fixOf(p) }); if (isVid(p)) { cut = 0; N.cuts = (arr(p.cuts).length ? arr(p.cuts) : [{}]).map(c => freshCut({ motion: p.motion, camera: p.camera, seconds: p.seconds, ...c })); cuts(); } }
const fixOf = p => { const s = p.stages || {}, o = {}; ['face', 'hands'].forEach(k => { if (!p.stages || s[k]) o[k] = (s[k] && s[k].denoise) || .35; }); return o; };
const sent = () => ({ preset: N.preset, prompt: N.prompt.trim(), shot: N.shot, quality: N.quality, loras: N.loras.map(({ id, model, clip, words }) => ({ id, model, ...(clip === undefined ? {} : { clip }), words })), fix: N.fix, seed: N.seed === '' ? null : +N.seed, refs: N.refs.filter(r => r.id).map(({ id, role }) => ({ id, role })), ...(VID() ? { for: 'video', cuts: N.cuts, image: N.image || null } : {}), ...(N.model ? { model: N.model } : {}) });

function changed() {
  sync(); finder(); if (VID()) cuts(); clearTimeout(planT);
  planT = setTimeout(async () => { const my = ++wait; try { const r = await api('/api/studio/plan', 'POST', sent()); if (my === wait) plan = r; } catch (e) { if (my === wait) plan = null; } if (my === wait) est(); }, 260);
}
function est() {
  const n = q('.st-say .est'), p = plan; if (!p) { n.textContent = ''; return; }
  const m = +p.memory_gb, all = +(p.memory_total_gb || opt.memory_gb || 0), notes = arr(p.notes).map(x => typeof x === 'object' ? x.text : x).filter(Boolean);
  const cr = arr(p.credits), sec = p.length || (VID() ? N.cuts.reduce((a, c) => a + +c.seconds, 0) : 0);
  n.innerHTML = `<b>${p.width}×${p.height}</b>${sec ? `<span>${N.cuts.length}컷 ${+sec.toFixed(1)}초</span>` : `<span>${p.steps}걸음</span>`}<span>약 ${took(p.seconds)}</span>${m ? `<span class="${all && m > all * .9 ? 'hot' : ''}">메모리 ${m.toFixed(m < 10 ? 1 : 0)}${all ? ` / ${all}` : ''} GB</span>` : ''}${cr.map(x => `<em>${esc(x.service)} ${esc(num(x.estimate))}</em>`).join('')}${notes.map(x => `<em>${esc(x)}</em>`).join('')}`;
}
const num = e => typeof e === 'number' ? `약 ${e.toLocaleString('ko-KR')} 크레딧` : e || '';
const took = s => { s = Math.max(0, Math.round(+s || 0)); return s < 60 ? s + '초' : `${Math.floor(s / 60)}분${s % 60 ? ' ' + s % 60 + '초' : ''}`; };
const clock = s => { s = Math.max(0, Math.floor(s)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };

/* 벽 ------------------------------------------------------------------ */
function wall() {
  q('.walls').replaceChildren(...presets.filter(p => isVid(p) === VID()).map(p => {
    const miss = arr(p.needs).length, n = el(`<article class="pre"><button class="pre-b" aria-pressed="false">${pic(p) ? `<img src="${esc(pic(p))}" alt="" loading="lazy" decoding="async">` : EMPTY}<span><b>${esc(p.name)}</b><small>${esc(p.say || p.label || (p.builtin ? '' : '내 프리셋'))}</small>${miss ? `<i>더 끼울 것 ${miss}</i>` : ''}</span></button><button class="ib" aria-label="${esc(p.name)} 더 보기">${icon('more')}</button></article>`);
    n._p = p; const [b, more] = n.querySelectorAll('button'); const im = n.querySelector('.pre-b img'); if (im) im.onerror = () => { im.outerHTML = EMPTY; };
    b.onclick = () => { wear(p); shown = null; pair = false; mode = ''; settings(); paint(); changed(); if (page.dataset.up) sheet(''); };
    more.onclick = () => tools(more, p, n); return n;
  })); sync();
}
function tools(at, p, n) {
  const run = async (f, text) => { try { const r = await f(); await loadPresets(); if (text) toast(text); return r; } catch (e) { toast(e.message); } }, u = '/api/studio/presets/' + enc(p.id);
  const v = Array.isArray(p.versions) ? p.versions.map(x => typeof x === 'object' ? x : { version: x }) : Array.from({ length: Math.max(0, (+p.versions || 1) - 1) }, (_, i) => ({ version: i + 1 }));
  menu(at, [
    ['copy', '복제', () => run(() => api('/api/studio/presets', 'POST', { from: p.id }), `「${p.name}」 하나 더 두었습니다`)],
    ...(p.builtin ? [] : [['pen', '이름 바꾸기', () => rename(n, p)]]),
    ...(v.length ? [['again', '앞 모습으로', () => menu(at, v.slice(-8).reverse().map(x => ['again', x.label || (x.at || x.time ? stamp(x.at || x.time) : `${x.version}번째 모습`), () => run(() => api(u + '/restore', 'POST', { version: x.version }), '앞 모습으로 돌렸습니다').then(() => { if (p.id === N.preset && P()) { wear(P()); settings(); changed(); } })]))]] : []),
    ['save', '내보내기', () => { const a = el(`<a href="${u}/export" download="${esc(p.name)}.json"></a>`); document.body.append(a); a.click(); a.remove(); }],
    ...(p.builtin ? [] : [['bin', '지우기', () => { n.hidden = true; const back = presets; presets = presets.filter(x => x !== p); if (N.preset === p.id && presets[0]) { wear(presets[0]); settings(); changed(); } wall(); toast(`「${p.name}」 지웠습니다`, { undo: () => { presets = back; wall(); }, after: last => api(u, 'DELETE', undefined, { keepalive: last }).catch(e => { toast(e.message); loadPresets(); }) }); }]]),
  ]);
}
const stamp = t => { const d = new Date(typeof t === 'number' && t < 1e12 ? t * 1000 : t); return Number.isNaN(+d) ? '' : `${d.getMonth() + 1}월 ${d.getDate()}일 ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`; };
function rename(n, p) {
  const i = el('<input class="field" aria-label="프리셋 이름" maxlength="60">'); i.value = p.name; n.querySelector('.pre-b').append(i); n.classList.add('naming'); i.focus(); i.select(); let over = false;
  const end = async ok => { if (over) return; over = true; const v = i.value.trim(); if (ok && v && v !== p.name) { try { await api('/api/studio/presets/' + enc(p.id), 'PATCH', { name: v }); p.name = v; loadPresets(); } catch (e) { toast(e.message); } } wall(); };
  i.onclick = e => e.stopPropagation(); i.onblur = () => end(true); i.onkeydown = e => { e.stopPropagation(); if (e.isComposing || e.keyCode === 229) return; if (e.key === 'Enter') { e.preventDefault(); end(true); } if (e.key === 'Escape') end(false); };
}

/* 설정 판 -------------------------------------------------------------- */
function settings() {
  const box = q('.set-in'), g = {}; KEYS.concat('quality', 'fix').forEach(k => { g[k] = pick(opt, k); });
  const face = { framing: x => fig(x.id, 'front'), facing: x => fig('full', x.id), angle: x => line(angled(x.id)), lens: () => '', light: x => `<i class="lamp" data-l="${esc(x.id)}"></i>`, ratio: x => shape(x.id) };
  const M = opt.model || arr(opt.models).find(m => m.on) || null, L = arr(opt.loras);
  const G = VID() ? ['ratio'] : KEYS, one = C(), sel = (k, l) => `<label class="line-pick"><span>${l}</span><span class="pick"><select data-c="${k}">${pick(opt, k).map(x => `<option value="${esc(x.id)}"${String(one[k]) === x.id ? ' selected' : ''}>${esc(x.label)}</option>`).join('')}</select></span></label>`;
  const cutPart = VID() ? `<section class="one-cut"><h3>${cut + 1}번 컷</h3><textarea class="area" rows="2" data-c="prompt" placeholder="이 컷에서 일어나는 일" aria-label="이 컷에서 일어나는 일">${esc(one.prompt || '')}</textarea><label class="pull"><span>길이</span><input type="range" min="1" max="${+(opt.longest || 12)}" step="0.5" data-c="seconds" value="${+one.seconds}" aria-label="길이"><output>${+one.seconds}초</output></label>${sel('motion', '움직임')}${sel('camera', '카메라')}${sel('framing', '구도')}${sel('lens', '렌즈')}${sel('light', '빛')}${sel('sound', '소리')}${sel('tool', '도구')}</section>` : '';
  box.innerHTML = `${cutPart}<section><h3>품질</h3><div class="grade" role="radiogroup" aria-label="품질">${g.quality.map(x => `<button role="radio" data-k="quality" data-v="${esc(x.id)}"><b>${esc(x.label)}</b><small>${esc(x.sub || '')}</small></button>`).join('')}</div></section>
  ${G.map(k => g[k].length ? `<section><h3>${LABEL[k]}${k === 'lens' ? '<small>mm</small>' : ''}</h3><div class="opts o-${k}" role="radiogroup" aria-label="${LABEL[k]}">${g[k].map(x => `<button role="radio" data-k="${k}" data-v="${esc(x.id)}">${face[k](x)}<span>${esc(x.label)}</span></button>`).join('')}</div>${k === 'ratio' ? '<div class="own" hidden><input type="number" inputmode="numeric" min="64" max="8192" step="8" data-n="w" aria-label="너비"><span>×</span><input type="number" inputmode="numeric" min="64" max="8192" step="8" data-n="h" aria-label="높이"></div>' : ''}</section>` : '').join('')}
  <section><h3>모델 자리</h3><button class="seat">${M && here(M.thumb) ? `<img src="${esc(M.thumb)}" alt="">` : icon('image')}<span><b>${esc(M ? M.name : '비어 있음')}</b><small>${esc(M ? [M.label, M.family].filter(Boolean).join(' · ') : '모델을 끼우면 바로 찍습니다')}</small></span>${icon('chev')}</button></section>
  <section class="sticks"><h3>LoRA</h3><div class="on"></div>${L.length ? `<button class="more">${icon('plus')}LoRA 끼우기</button>` : ''}</section>
  ${g.fix.length && !VID() ? `<section><h3>보정</h3><div class="fixes">${g.fix.map(x => `<div class="fix" data-f="${esc(x.id)}"><label class="sw"><span>${esc(x.label)}</span><input type="checkbox" role="switch"></label><input type="range" min="0.05" max="1" step="0.05" aria-label="${esc(x.label)} 보정 세기"></div>`).join('')}</div></section>` : ''}
  <section><h3>씨앗</h3><div class="seed"><input class="field" type="number" inputmode="numeric" min="0" placeholder="찍을 때마다 새로" aria-label="씨앗">${shown && shown.seed != null ? '<button class="ghost">보고 있는 것과 같게</button>' : ''}</div></section>
  <section class="keep"><form><input class="field" maxlength="60" placeholder="프리셋 이름" aria-label="프리셋 이름"><button class="ghost">저장</button></form><button class="ghost over" hidden>고친 대로 덮어쓰기</button></section>`;
  box.onclick = e => {
    const b = e.target.closest('[data-k]'); if (!b) return; const { k, v } = b.dataset;
    if (k === 'quality') N.quality = v; else { N.shot = { ...N.shot, [k]: v }; if (v === 'custom' && !N.shot.w) Object.assign(N.shot, { w: (plan && plan.width) || 1024, h: (plan && plan.height) || 1280 }); }
    shown = null; pair = false; paint(); changed();
  };
  box.querySelectorAll('[data-c]').forEach(i => { const k = i.dataset.c, set = () => { const c = C(); c[k] = k === 'seconds' ? +i.value : i.value; if (k === 'seconds') { i.nextElementSibling.textContent = c.seconds + '초'; i.style.setProperty('--p', (c.seconds - i.min) / (i.max - i.min) * 100 + '%'); } changed(); }; i.oninput = set; if (k === 'seconds') i.style.setProperty('--p', (one.seconds - i.min) / (i.max - i.min) * 100 + '%'); });
  box.querySelectorAll('[data-n]').forEach(i => { i.onchange = () => { N.shot = { ...N.shot, [i.dataset.n]: Math.max(64, Math.min(8192, +i.value || 1024)) }; changed(); }; });
  box.querySelectorAll('.fix').forEach(n => { const f = n.dataset.f, [c, r] = n.querySelectorAll('input'); c.onchange = () => { c.checked ? N.fix[f] = +r.value || .4 : delete N.fix[f]; changed(); }; r.oninput = () => { N.fix[f] = +r.value; changed(); }; });
  box.querySelector('.seat').onclick = () => (M ? seats : () => { location.hash = '#/shelf'; })(box.querySelector('.seat'));
  const add = box.querySelector('.more'); if (add) add.onclick = () => { const rest = L.filter(l => !N.loras.some(x => x.id === l.id)); menu(add, rest.length ? rest.map(l => [l.fits === false ? 'part' : 'layers', [l.name, (l.group || l.kind_label), l.fits === false ? '바탕이 다름' : ''].filter(Boolean).join(' · '), () => { N.loras.push({ id: l.id, name: l.name, model: +(l.model ?? .8), ...((l.two || l.clip === true) ? { clip: typeof l.clip === 'number' ? l.clip : .8 } : {}), words: arr(l.words) }); sticks(); changed(); }]) : [['', '모두 끼웠습니다']]); };
  const sd = box.querySelector('.seed input'), eq = box.querySelector('.seed button'); sd.oninput = () => { N.seed = sd.value.replace(/\D/g, ''); changed(); }; if (eq) eq.onclick = () => { N.seed = String(shown.seed); changed(); };
  const kf = box.querySelector('.keep form'); kf.onsubmit = async e => { e.preventDefault(); const i = kf.firstElementChild, name = i.value.trim(); if (!name) return i.focus(); try { const p = await api('/api/studio/presets', 'POST', { ...sent(), from: N.preset, name }); i.value = ''; if (p && p.id) N.preset = p.id; await loadPresets(); toast(`「${name}」 저장했습니다`); changed(); } catch (x) { toast(x.message); } };
  box.querySelector('.over').onclick = async () => { const p = P(); try { await api('/api/studio/presets/' + enc(p.id), 'PATCH', { shot: N.shot, quality: N.quality, loras: sent().loras, fix: N.fix }); await loadPresets(); toast(`「${p.name}」 고쳤습니다`); changed(); } catch (x) { toast(x.message); } };
  sticks(); sync();
}
function seats(at) {
  const ms = arr(opt.models);
  menu(at, [...ms.map(m => ['image', [m.label, m.name].filter(Boolean).join(' · '), async () => { try { await api('/api/studio/plan', 'POST', { ...sent(), model: m.id || m.slot }); N.model = m.id || m.slot; await loadOptions(); changed(); } catch (e) { toast(e.message); } }]), ['shelf', '내 모델에서 갈아 끼우기', () => { location.hash = '#/shelf'; }], ['store', '창고에서 찾기', () => { location.hash = '#/store'; }]]);
}
function sticks() {
  const box = q('.sticks .on'); if (!box) return; const L = arr(opt.loras);
  box.replaceChildren(...N.loras.map(x => {
    const l = L.find(y => y.id === x.id) || {}, words = [...new Set([...arr(l.words), ...arr(x.words)])], two = (l.two || l.clip === true) || x.clip !== undefined;
    const n = el(`<div class="stick"><header><b>${esc(l.name || x.name || x.id)}</b><small>${esc((l.group || l.kind_label) || '')}</small><button class="ib" aria-label="빼기">${icon('close')}</button></header>${two ? '' : `<div class="pull"><input type="range" min="0" max="2" step="0.05" aria-label="세기"><output></output></div>`}${two ? `<div class="pull"><span>그림</span><input type="range" min="0" max="2" step="0.05" aria-label="그림 세기"><output></output></div><div class="pull"><span>글</span><input type="range" min="0" max="2" step="0.05" aria-label="글 세기"><output></output></div>` : ''}${words.length ? `<div class="words">${words.map(w => `<button aria-pressed="${arr(x.words).includes(w)}">${esc(w)}</button>`).join('')}</div>` : ''}${l.note || l.fits === false ? `<p>${esc(l.note || '바탕이 달라 약하게 걸립니다')}</p>` : ''}</div>`);
    n.querySelectorAll('.pull').forEach((p, i) => { const r = p.querySelector('input'), o = p.querySelector('output'), k = i ? 'clip' : 'model', set = () => { o.textContent = (+r.value).toFixed(2); r.style.setProperty('--p', r.value / r.max * 100 + '%'); }; r.value = x[k] ?? .8; set(); r.oninput = () => { x[k] = +r.value; set(); changed(); }; });
    n.querySelector('.ib').onclick = () => { N.loras = N.loras.filter(y => y !== x); sticks(); changed(); };
    n.querySelectorAll('.words button').forEach(b => { b.onclick = () => { const w = b.textContent, on = b.getAttribute('aria-pressed') !== 'true'; b.setAttribute('aria-pressed', on); x.words = on ? [...arr(x.words), w] : arr(x.words).filter(y => y !== w); changed(); }; }); return n;
  }));
}
const nameFor = (k, v) => (pick(opt, k).find(x => x.id === String(v)) || {}).label || v;
function sync() {
  if (!built) return; const p = P();
  qa('.pre').forEach(n => { const on = n._p.id === N.preset; n.classList.toggle('on', on); n.firstElementChild.setAttribute('aria-pressed', on); });
  qa('.set-in [data-k]').forEach(b => b.setAttribute('aria-checked', String(b.dataset.k === 'quality' ? N.quality : N.shot[b.dataset.k]) === b.dataset.v));
  const own = q('.own'); if (own) { own.hidden = N.shot.ratio !== 'custom'; own.querySelectorAll('input').forEach(i => { if (i !== document.activeElement) i.value = N.shot[i.dataset.n] || ''; }); }
  qa('.fix').forEach(n => { const v = N.fix[n.dataset.f], [c, r] = n.querySelectorAll('input'), k = v === true ? .4 : +v || 0; c.checked = !!k; r.disabled = !k; if (r !== document.activeElement) r.value = k || .4; r.style.setProperty('--p', k * 100 + '%'); });
  const sd = q('.seed input'); if (sd && sd !== document.activeElement) sd.value = N.seed;
  const t = q('.st-say textarea'); if (t !== document.activeElement && t.value !== N.prompt) { t.value = N.prompt; }
  q('.sum span').innerHTML = VID() ? `${cut + 1}번 컷 <em>${+C().seconds}초</em>` : `${esc(nameFor('framing', N.shot.framing))} <em>${esc(N.shot.lens)}mm</em>`; qa('[data-t]').forEach(b => b.setAttribute('aria-selected', b.dataset.t === tab)); q('.sum').setAttribute('aria-label', '촬영 설정'); if (p) { const u = pic(p), im = q('.hand img'); im.hidden = !u; if (u) im.src = u; im.parentNode.classList.toggle('bare', !u); }
  const ov = q('.over'); if (ov) { const d = p && !p.builtin && !(KEYS.every(k => String((p.shot || {})[k] ?? N.shot[k]) === String(N.shot[k])) && (p.quality || 'standard') === N.quality && same(arr(p.loras).map(l => [l.id, +(l.model ?? l.strength ?? .8), l.clip]), N.loras.map(l => [l.id, l.model, l.clip]))); ov.hidden = !d; }
}

/* 뷰파인더와 결과 -------------------------------------------------------- */
const live = () => jobs.filter(j => /^(run|queue|wait|start|busy)/.test(String(j.state)));
function paint() { strip(); finder(); running(); }
function finder() {
  if (!built) return; const f = q('.frame'), p = P(), s = VID() ? { ...N.shot, facing: 'front', angle: 'eye', framing: C().framing, lens: C().lens, light: C().light } : N.shot, j = live()[0], r = j && !shown ? null : shown;
  const key = JSON.stringify([r && r.id, r && r.url, pair, !!j, j && j.preview, p && pic(p), s, VID() && [cut, C()], N.image]); if (f._k === key) return; f._k = key;
  const [w, h] = r && r.w ? [r.w, r.h] : r && r.width ? [r.width, r.height] : [ratio(), 1]; f.style.setProperty('--ar', w / h);
  f.className = 'frame' + (r ? ' got' : '') + (j && !r ? ' busy' : '');
  if (r && r.kind === 'video') f.innerHTML = `<video src="${esc(here(r.url))}" controls playsinline loop></video>`;
  else if (r && pair && here(r.before)) {
    f.innerHTML = `<img src="${esc(here(r.url))}" alt="뒤"><img class="was" src="${esc(here(r.before))}" alt="앞"><u></u><span class="l">앞</span><span class="r">뒤</span><input type="range" min="0" max="100" value="50" step="0.5" aria-label="앞뒤 비교">`;
    const i = f.querySelector('input'); i.oninput = () => f.style.setProperty('--x', i.value + '%'); i.oninput();
  } else if (r) { f.innerHTML = `<button aria-label="크게 보기"><img src="${esc(here(r.url))}" alt="${esc(r.name || '찍은 사진')}"></button>`; f.firstElementChild.onclick = () => { const l = list.filter(x => x.kind !== 'video'); dispatchEvent(new CustomEvent('house:zoom', { detail: { list: l.length ? l : [r], at: Math.max(0, l.indexOf(r)) } })); }; }
  else {
    const pre = (j && here(j.preview)) || (VID() && cut === 0 && here(imageUrl())); const z = { 24: 1, 35: 1.12, 50: 1.26, 85: 1.5, 135: 1.85 }[s.lens] || 1.2;
    f.innerHTML = `${pre || pic(p) ? `<img class="scene-art" src="${esc(pre || pic(p))}" alt="" style="--z:${pre ? 1 : z}">` : EMPTY + (j ? '' : `<strong class="first">${VID() ? '움직일 장면을 적으면 여기에 나옵니다' : '무엇을 찍을지 적으면 여기에 나옵니다'}</strong>`)}<i class="mk"></i><p>${(VID() ? [`${cut + 1}번 컷`, nameFor('motion', C().motion), nameFor('camera', C().camera), s.lens + 'mm', nameFor('light', s.light)] : [nameFor('framing', s.framing), nameFor('facing', s.facing), nameFor('angle', s.angle), s.lens + 'mm', nameFor('light', s.light)]).map(x => `<span>${esc(x)}</span>`).join('')}</p>`;
  }
}
/* 까닭 여덟 갈래. 저마다 바로 할 수 있는 단추 하나. */
const go = h => () => { location.hash = h; };
const WHY = [
  [/맞음|model|compat|fit/i, '지금 모델과 맞지 않는 짝입니다', '모델 고르기', go('#/shelf')],
  [/파일|file|missing/i, '파일이 하나 더 있어야 합니다', '창고에서 찾기', go('#/store')],
  [/메모리|memory|oom|vram/i, '그래픽 메모리가 모자라 멈췄습니다', '가볍게 다시', () => { N.quality = 'fast'; changed(); make(); }],
  [/엔진|이음|connect|comfy|engine/i, '그림 엔진과 끊겼습니다', '다시 잇기', null],
  [/노드|node/i, '부품이 하나 더 있어야 합니다', '부품 넣기', null],
  [/틀|flow|graph/i, '작업 틀에서 멈췄습니다', '틀 새로 짜기', null],
  [/보호|guard|safe|protect/i, '그런 건 안 보입니다', '', null],
  [/./, '찍다가 멈췄습니다', '다시 찍기', null],
];
function reason(j) {
  const w = j.why || {}, k = WHY.find(x => x[0].test(`${w.code || ''} ${w.kind || '그 밖'}`)), safe = k[2] === '', fx = w.fix && typeof w.fix === 'object' ? w.fix : { label: typeof w.fix === 'string' ? w.fix : '' };
  if (safe) return { text: k[1] };
  const act = fx.go ? go(fx.go) : fx.path ? async () => { try { await api(fx.path, 'POST', fx.body || {}); again(j); } catch (e) { toast(e.message); } } : /^https:/.test(fx.url || '') ? () => open(fx.url, '_blank', 'noopener') : k[3] || (() => again(j));
  return { text: w.text || k[1], more: fx.label && fx.label.length > 14 ? fx.label : '', label: fx.label && fx.label.length <= 14 ? fx.label : k[2], act };
}
async function again(j) { try { put(await api('/api/studio/make', 'POST', { ...sent(), again: j.id })); } catch (e) { toast(e.message); } }
function running() {
  if (!built) return; const n = q('.st-run'), run = live(), j = run[0], last = jobs.filter(x => /^(fail|error)/.test(String(x.state)) && !x.seen).at(-1), miss = arr((P() || {}).needs);
  if (j && j.credit && (j.credit.state || 'wait') === 'wait') { if (n._j !== 'cr' + j.credit.id) { n._j = 'cr' + j.credit.id; n.className = 'st-run'; n.replaceChildren(creditCard(j.credit, c => { j.credit = c; if (c.state === 'no') j.state = 'stop'; running(); })); } return; }
  if (j) {
    const st = arr(j.stages).length ? arr(j.stages).map(x => typeof x === 'object' ? x.label || x.name : x) : arr(plan && plan.stages).map(x => typeof x === 'object' ? x.label || x.name : x), at = typeof j.stage === 'number' ? j.stage : Math.max(0, st.indexOf(j.stage)), part = j.steps ? Math.min(1, j.step / j.steps) : 0;
    if (n._j !== j.id) { n._j = j.id; n.className = 'st-run going'; n.innerHTML = `<ol></ol><div><b></b><span></span><time></time><button class="ghost">${icon('stop')}중단</button></div>`; n.querySelector('button').onclick = async e => { e.target.disabled = true; try { await api(`/api/studio/jobs/${enc(live()[0].id)}/stop`, 'POST', {}); } catch (x) { toast(x.message); e.target.disabled = false; } }; }
    const ol = n.querySelector('ol'); if (ol.children.length !== st.length) ol.innerHTML = st.map(x => `<li><u></u><span>${esc(x)}</span></li>`).join('');
    [...ol.children].forEach((li, i) => { li.className = i < at ? 'done' : i === at ? 'now' : ''; li.firstChild.style.setProperty('--p', i < at ? '100%' : i === at ? part * 100 + '%' : '0%'); });
    n.querySelector('b').textContent = /^(queue|wait)/.test(j.state) ? '차례를 기다립니다' : (typeof j.stage === 'string' ? j.stage : st[at]) || '준비'; n.querySelector('span').textContent = [j.steps ? `${j.step}/${j.steps}` : '', run.length > 1 ? `다음 ${run.length - 1}` : ''].filter(Boolean).join(' · '); tick(); return;
  }
  n._j = null; n.className = 'st-run';
  if (mode === 'name' && shown) { n.innerHTML = '<form><input class="field" maxlength="60" placeholder="프리셋 이름" aria-label="프리셋 이름"><button class="solid">저장</button><button type="button" class="ib" aria-label="닫기">' + icon('close') + '</button></form>'; const f = n.firstChild, i = f.firstChild; i.focus(); f.lastChild.onclick = () => { mode = ''; running(); }; f.onsubmit = async e => { e.preventDefault(); const name = i.value.trim(); if (!name) return i.focus(); try { await api('/api/studio/save', 'POST', { job: shown.job || shown.id, name }); mode = ''; await loadPresets(); toast(`「${name}」 저장했습니다`); running(); } catch (x) { toast(x.message); } }; return; }
  if (last) { const r = reason(last); n.classList.add('why'); n.innerHTML = `<p>${esc(r.text)}${r.more ? `<small>${esc(r.more)}</small>` : ''}</p>${r.label ? `<button class="solid">${esc(r.label)}</button>` : ''}<button class="ib" aria-label="닫기">${icon('close')}</button>`; const seen = () => { last.seen = true; running(); }; n.lastChild.onclick = seen; if (r.label) n.children[1].onclick = () => { last.seen = true; running(); r.act(); }; return; }
  if (shown) {
    const v = shown.kind === 'video', two = here(shown.before);
    n.innerHTML = `${v ? '' : `<button class="ghost" data-d="pair" aria-pressed="${pair}">${two ? '앞뒤 비교' : '비교해 찍기'}</button>`}<button class="ghost" data-d="name">이 설정 저장</button>${v ? '<button class="ghost" data-d="bench">작업대로</button>' : '<button class="ghost" data-d="video">영상으로</button>'}<button class="ib" data-d="more" aria-label="더 보기">${icon('more')}</button>`;
    n.onclick = e => { const b = e.target.closest('[data-d]'); if (!b) return; const d = b.dataset.d; if (d === 'pair') { if (two) { pair = !pair; paint(); } else vs(b); } else if (d === 'more') extra(b); else if (d === 'video') { const im = shown; turn('video'); N.image = { id: im.id, url: im.url }; refRow(); paint(); changed(); } else if (d === 'bench') dispatchEvent(new CustomEvent('house:bench', { detail: shown })); else { mode = d; running(); } }; return;
  }
  n.onclick = null;
  if (miss.length) { const x = miss[0], t = typeof x === 'object' ? x.label || x.name || x.file : x; n.classList.add('why'); n.innerHTML = `<p>${esc(t)}${miss.length > 1 ? ` 말고 ${miss.length - 1}개 더` : ''} 끼우면 됩니다</p><button class="solid">받아서 끼우기</button>`; n.lastChild.onclick = () => { dispatchEvent(new CustomEvent('house:hunt', { detail: (x && (x.url || x.q)) || t })); }; return; }
  n.innerHTML = '';
}
function vs(at) {
  const f = c => async () => { try { put(await api('/api/studio/compare', 'POST', { job: shown.job || shown.id, change: c })); shown = null; paint(); } catch (e) { toast(e.message); } };
  menu(at, [['layers', 'LoRA 없이', f({ loras: [] })], ['person', '보정 없이', f({ fix: {} })], ['zoom', '최고 품질로', f({ quality: 'master' })], ['gear', '지금 설정으로', f(sent())]]);
}
function extra(at) {
  menu(at, [
    ['again', '이 설정으로 돌아가기', () => { const s = shown; take(s.settings || s); if (s.seed != null) N.seed = String(s.seed); shown = null; settings(); paint(); changed(); }],
    ['save', '내려받기', () => { const a = el(`<a href="${esc(here(shown.url))}" download="${esc(shown.name || nameOf(shown.url))}"></a>`); document.body.append(a); a.click(); a.remove(); }],
    ['store', '폴더 열기', folder], ['image', '다시 뷰파인더로', () => { shown = null; pair = false; settings(); paint(); }],
  ]);
}
function tick() { const j = built && live()[0], t = j && q('.st-run time'); if (!t) return; const e = (+j.elapsed || 0) + (/^(queue|wait)/.test(j.state) ? 0 : (Date.now() - (j.at || Date.now())) / 1000); t.textContent = clock(e); }
function strip() {
  const box = q('.strip'), sig = JSON.stringify([list.map(r => [r.id, r.thumb, r.url]), shown && shown.id]); if (box._s === sig) return; box._s = sig;
  box.replaceChildren(...list.map(r => { const n = el(`<button aria-label="${esc(r.name || '결과')}" aria-current="${!!shown && shown.id === r.id}">${r.kind === 'video' && !r.thumb ? `<video src="${esc(here(r.url))}#t=0.1" muted preload="metadata"></video>` : `<img src="${esc(small(here(r.thumb) || here(r.url), 160))}" alt="" loading="lazy">`}${r.kind === 'video' ? icon('play') : ''}</button>`); n.onclick = () => { shown = r; pair = !!here(r.before) && r.kind !== 'video' && !!r.compare; mode = ''; settings(); paint(); }; return n; }));
}
function daysRow() {
  q('.days').replaceChildren(...days.slice(0, 14).map(d => { const n = el(`<button role="radio" aria-checked="${d.day === day}">${esc(dayName(d.day))}${d.n ? `<sup>${d.n}</sup>` : ''}</button>`); n.onclick = async () => { day = d.day; shown = null; await loadResults(day); paint(); }; return n; }));
}
const dayName = d => { const x = new Date(d + 'T00:00'), t = new Date(); t.setHours(0, 0, 0, 0); const k = Math.round((t - x) / 864e5); return k === 0 ? '오늘' : k === 1 ? '어제' : Number.isNaN(k) ? d : `${x.getMonth() + 1}월 ${x.getDate()}일`; };

/* 찍기 ---------------------------------------------------------------- */
// 컷 표: 카드 줄이 기본, 「표로」 를 누르면 한눈에 고치는 표.
const imageUrl = () => { const x = N.image && (N.image.url || (list.find(r => r.id === N.image) || {}).url); return x || ''; };
function cuts() {
  if (!built) return; const box = q('.cuts'); box.hidden = !VID(); page.classList.toggle('tabled', VID() && table); if (!VID()) return;
  const key = JSON.stringify([N.cuts, cut, table, opt.tool]); if (box._k === key) return; const typing = table && box.contains(document.activeElement) && document.activeElement.matches('input,select,textarea'); box._k = key; if (typing) return;
  const cols = [['motion', '움직임'], ['camera', '카메라'], ['framing', '구도'], ['lens', '렌즈'], ['light', '빛'], ['sound', '소리'], ['tool', '도구']];
  if (table) {
    box.innerHTML = `<div class="cut-tab" tabindex="0"><table><thead><tr><th></th><th>장면</th><th>길이</th>${cols.map(c => `<th>${c[1]}</th>`).join('')}<th></th></tr></thead><tbody>${N.cuts.map((c, i) => `<tr data-i="${i}" class="${i === cut ? 'on' : ''}"><td>${i + 1}</td><td><input data-c="prompt" value="${esc(c.prompt)}" aria-label="${i + 1}번 장면"></td><td><input data-c="seconds" type="number" min="1" max="30" step="0.5" value="${+c.seconds}" aria-label="${i + 1}번 길이"></td>${cols.map(([k, l]) => `<td><select data-c="${k}" aria-label="${i + 1}번 ${l}">${pick(opt, k).map(x => `<option value="${esc(x.id)}"${String(c[k]) === x.id ? ' selected' : ''}>${esc(x.label)}</option>`).join('')}</select></td>`).join('')}<td><button class="ib" data-x aria-label="${i + 1}번 빼기">${icon('close')}</button></td></tr>`).join('')}</tbody></table></div>`;
    box.oninput = e => { const tr = e.target.closest('tr'), k = e.target.dataset.c; if (!tr || !k) return; const c = N.cuts[+tr.dataset.i]; c[k] = k === 'seconds' ? +e.target.value || 1 : e.target.value; clearTimeout(cuts.t); cuts.t = setTimeout(() => { settings(); changed(); }, 300); };
    box.onfocusin = e => { const tr = e.target.closest('tr[data-i]'); if (tr && +tr.dataset.i !== cut) { cut = +tr.dataset.i; box.querySelectorAll('tr').forEach(x => x.classList.toggle('on', x === tr)); settings(); finder(); sync(); } };
  } else { box.oninput = box.onfocusin = null; box.innerHTML = `<div class="cut-row">${N.cuts.map((c, i) => `<button class="cut" data-i="${i}" draggable="true" aria-pressed="${i === cut}" style="--n:${Math.max(1.6, Math.min(4, c.seconds / 2.4))}"><b>${i + 1}</b><span>${esc(c.prompt || nameFor('motion', c.motion))}</span><small>${+c.seconds}초 · ${esc(nameFor('camera', c.camera))}${c.tool && c.tool !== 'local' ? ` · ${esc(nameFor('tool', c.tool))}` : ''}</small></button>`).join('')}</div>`; }
  box.append(el(`<div class="cut-do"><button class="ghost" data-do="add">${icon('plus')}컷</button><button class="ghost" data-do="table" aria-pressed="${table}">${table ? '카드로' : '표로'}</button>${!table && N.cuts.length > 1 ? `<button class="ib" data-do="cut" aria-label="${cut + 1}번 컷 더 보기">${icon('more')}</button>` : ''}</div>`));
  box.onclick = e => { const d = e.target.closest('[data-do]'), c = e.target.closest('.cut'), x = e.target.closest('[data-x]');
    if (c) { cut = +c.dataset.i; shown = null; settings(); paint(); changed(); } else if (x) drop(+x.closest('tr').dataset.i);
    else if (d && d.dataset.do === 'add') { N.cuts.splice(cut + 1, 0, freshCut({ ...C(), prompt: '' })); cut = Math.min(cut + 1, N.cuts.length - 1); settings(); changed(); } else if (d && d.dataset.do === 'table') { table = !table; document.activeElement.blur(); cuts(); }
    else if (d) menu(d, [['left', '앞으로', () => move(cut, cut - 1)], ['right', '뒤로', () => move(cut, cut + 1)], ['copy', '하나 더', () => { N.cuts.splice(cut + 1, 0, { ...C() }); cut++; settings(); changed(); }], ['bin', '빼기', () => drop(cut)]]); };
  let from = -1; box.ondragstart = e => { const c = e.target.closest('.cut'); if (c) { from = +c.dataset.i; e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', String(from)); } }; box.ondragover = e => { if (from >= 0) e.preventDefault(); }; box.ondrop = e => { const c = e.target.closest('.cut'); if (c && from >= 0) { e.preventDefault(); e.stopPropagation(); move(from, +c.dataset.i); } from = -1; };
  const on = box.querySelector('.cut[aria-pressed=true]'); if (on) { const r = on.parentElement; r.scrollLeft = Math.max(0, on.offsetLeft - r.clientWidth / 2 + on.offsetWidth / 2); }
}
function move(a, b) { if (b < 0 || b >= N.cuts.length || a === b) return; N.cuts.splice(b, 0, N.cuts.splice(a, 1)[0]); cut = b; settings(); changed(); }
function drop(i) { if (N.cuts.length < 2) return; const old = N.cuts.slice(), o = cut; N.cuts.splice(i, 1); cut = Math.min(cut, N.cuts.length - 1); settings(); changed(); toast(`${i + 1}번 컷 뺐습니다`, { undo: () => { N.cuts = old; cut = o; settings(); changed(); } }); }

async function make() {
  const b = q('.st-say .solid'); if (b.disabled) return; b.disabled = true; if (page.dataset.up) sheet('');
  jobs.forEach(j => { j.seen = true; });
  try { const r = await api(VID() ? '/api/studio/video' : '/api/studio/make', 'POST', sent()); shown = null; mode = ''; pair = false; put(r); say('찍기 시작했습니다'); } catch (e) { toast(e.message); }
  b.disabled = false;
}
function put(r) { let j = r && r.job; if (j == null) return; if (typeof j !== 'object') j = { id: j, state: 'queue' }; j.at = Date.now(); const i = jobs.findIndex(x => x.id === j.id); i < 0 ? jobs.push(j) : jobs[i] = { ...j, ...jobs[i] }; if (built) paint(); }
async function news(d) {
  if (!d) { if ($('stage').dataset.view === 'studio') load(); return; }
  if (d.now) { const np = presets.find(x => x.id === d.now.preset), w = d.now.for || (np ? isVid(np) ? 'video' : 'image' : ''); if (w && built) turn(w); take(d.now); if (built) { shown = null; settings(); wall(); paint(); changed(); } }
  if (d.presets && built) loadPresets(); if (d.options && built) loadOptions().then(changed);
  const j = d.job || (d.id ? d : null); if (!j) return; j.at = Date.now();
  const i = jobs.findIndex(x => x.id === j.id), old = jobs[i]; i < 0 ? jobs.push(j) : jobs[i] = { ...old, ...j }; if (!built) return;
  if (/^done/.test(j.state) && (!old || !/^done/.test(old.state))) { const all = arr(j.results || j.result), same = all.filter(x => x.kind === j.kind), rs = same.length ? [same.find(x => x.cut == null) || same[0]] : all; day = ''; await loadResults(); const got = rs[0] && (list.find(x => x.id === (rs[0].id || rs[0])) || (rs[0].url && rs[0])); shown = got || list.find(x => x.job === j.id) || null; pair = !!shown && !!here(shown.before) && !!shown.compare; settings(); loadPresets(); say('다 찍었습니다'); }
  paint();
}
async function refs(fs) {
  for (const f of fs) { const r = { role: N.refs.length ? 'pose' : 'face', url: URL.createObjectURL(f), busy: true }; N.refs.push(r); refRow(); try { const u = await upload(f, f.name); Object.assign(r, { id: u.id, url: u.url, busy: false }); } catch (e) { N.refs = N.refs.filter(x => x !== r); toast(e.message); } refRow(); changed(); }
}
const ROLE = [['face', '얼굴'], ['pose', '자세'], ['cloth', '옷'], ['mood', '분위기']];
function refRow() {
  const st = VID() && N.image && imageUrl(), first = st ? [(() => { const n = el(`<div class="ref"><span class="as"><img src="${esc(small(here(st), 160))}" alt=""><span>첫 장면</span></span><button type="button" class="ib" aria-label="빼기">${icon('close')}</button></div>`); n.querySelector('button').onclick = () => { N.image = ''; refRow(); changed(); paint(); }; return n; })()] : [];
  q('.refs').replaceChildren(...first, ...N.refs.map(r => { const n = el(`<div class="ref${r.busy ? ' busy' : ''}"><button type="button" class="as"><img src="${esc(here(r.url))}" alt=""><span>${ROLE.find(x => x[0] === r.role)[1]}</span></button><button type="button" class="ib" aria-label="빼기">${icon('close')}</button></div>`), [as, x] = n.querySelectorAll('button'); as.onclick = () => menu(as, ROLE.map(([v, t]) => [v === r.role ? 'check' : 'image', t, () => { r.role = v; refRow(); changed(); }])); x.onclick = () => { N.refs = N.refs.filter(y => y !== r); refRow(); changed(); }; return n; }));
}
addEventListener('house:studio', e => news(e.detail));
const ready = async () => { location.hash = '#/studio'; for (let i = 0; i < 50 && !(built && presets.length); i++) await new Promise(o => setTimeout(o, 60)); };
// 보관함의 사진을 참고로, 긴 글의 컷 표를 영상으로
addEventListener('house:tostudio', async e => { await ready(); turn('image'); try { const x = e.detail, b = await (await fetch(x.url)).blob(); await refs([new File([b], x.name || '사진', { type: b.type })]); } catch (er) { toast('사진을 옮기다가 멈췄습니다. 다시 눌러 주세요'); } });
const FRAME = [[/전신|풍경|넓/, 'full'], [/무릎/, 'knee'], [/상반신|허리/, 'half'], [/얼굴|클로즈/, 'close'], [/손|물건|소품/, 'detail']], MOVE = [[/다가/, 'in'], [/멀어/, 'out'], [/따라/, 'follow'], [/옆/, 'right'], [/손에|흔들/, 'hand']];
addEventListener('house:cuts', async e => { await ready(); turn('video'); const like = (l, s) => (l.find(x => x[0].test(s || '')) || [])[1]; cut = 0; N.prompt = e.detail.title || ''; N.cuts = arr(e.detail.cuts).map(c => freshCut({ prompt: c.prompt || c.what || '', seconds: Math.max(1, Math.round(c.sec || 5)), ...(like(FRAME, c.shot) ? { framing: like(FRAME, c.shot) } : {}), ...(BASE.camera.some(b => b[0] === like(MOVE, c.camera)) ? { camera: like(MOVE, c.camera) } : {}) })); settings(); cuts(); changed(); paint(); toast(`${N.cuts.length}컷을 옮겨 두었습니다`); });
export const Studio = { open() { if (!built) build(); load(); } };
