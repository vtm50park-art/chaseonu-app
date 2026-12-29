// 인테리어. 바꾸면 그 자리에서 보이고, 잠깐 뒤 집에 저장된다.
import { icon } from './icons.js';
import { esc } from './md.js';
import { small, $, el, api, arr, toast, upload, kindOf, menu } from './ui.js';
const box = $('decor'), DATA = houseLook.data, app = $('app');
let saved = [], past = [], shown = false, t = 0, mark = null, sending = 0;
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

function apply(l) { houseLook.set(l); paint(); clearTimeout(t); t = setTimeout(send, 350); }
async function send() { sending++; try { await api('/api/look', 'PUT', houseLook.get()); } catch (e) { toast(e.message); } setTimeout(() => { sending--; }, 400); }
// 한 번 끌어서 바꾼 것은 한 걸음으로 친다.
function change(p, step = true) {
  const now = houseLook.get(); if (step || !mark) { past.push(now); if (past.length > 60) past.shift(); mark = step ? null : now; }
  const n = { ...now, ...p, bg: { ...now.bg, ...(p.bg || {}) } }; if (p.theme && !p.bg && now.bg.kind === 'scene') n.bg.url = ''; if (p.theme && !('accent' in p)) n.accent = ''; apply(n);
}
const endDrag = () => { mark = null; };
function back() { const l = past.pop(); if (l) apply(l); }

async function load() { try { const l = await api('/api/look'); if (l && Object.keys(l).length) { houseLook.set(l); paint(); } } catch (e) {} }
addEventListener('house:saidlook', e => { const l = e.detail; if (sending > 0 || !l || same(houseLook.clean(l), houseLook.get())) return; past.push(houseLook.get()); houseLook.set({ ...houseLook.get(), ...l }); paint(); });

const thumb = l => { const th = DATA.themes[l.theme === 'system' ? 'lobby' : l.theme] || DATA.themes.lobby, b = l.bg || {}; const src = (b.kind === 'image' || b.kind === 'scene') && b.url ? b.url : `/static/scenes/${th.scene}.svg`; return { src: /^\/(?!\/)/.test(src) ? src : '', acc: l.accent || th.accent, bg: th.bg, ink: th.ink }; };
const card = (name, l, cur) => { const x = thumb(l), n = el(`<button class="suit" aria-pressed="${cur}"><span class="shot">${x.src && l.bg.kind !== 'none' && l.bg.kind !== 'color' ? (x.src.startsWith('/static/scenes/') ? houseLook.pic(x.src.slice(15, -4), '220px') : `<img src="${esc(small(x.src, 220))}" alt="" loading="lazy">`) : ''}<u></u></span><b>${esc(name)}</b></button>`); n.querySelector('.shot').style.background = x.bg; n.querySelector('u').style.background = x.acc; return n; };
const presetOf = l => DATA.presets.find(p => p.look.theme === l.theme && p.look.font === l.font && p.look.radius === l.radius && p.look.density === l.density && p.look.layout === l.layout && !l.accent && l.bg.kind === 'scene' && !l.bg.url);

function build() {
  const seg = (k, o, label) => `<section><h3>${label}</h3><div class="seg" role="radiogroup" aria-label="${label}" data-seg="${k}">${Object.entries(o).map(([v, x]) => `<button role="radio" data-v="${v}">${x}</button>`).join('')}</div></section>`;
  const bar = (k, label, min, max, st) => `<label class="slide"><span>${label}</span><input type="range" data-r="${k}" min="${min}" max="${max}" step="${st}"><output></output></label>`;
  box.innerHTML = `<header><h2>인테리어</h2><button class="ghost" data-a="back">${icon('again')}되돌리기</button><button class="ib" data-a="x" aria-label="닫기">${icon('close')}</button></header><div class="decor-body">
  <section><h3>꾸밈 여섯 벌</h3><div class="suits" data-s="presets"></div></section>
  <section data-s="mineBox"><h3>저장한 꾸밈</h3><div class="suits" data-s="mine"></div><form class="save"><input class="field" placeholder="지금 꾸밈 이름" aria-label="지금 꾸밈 이름" maxlength="40"><button class="ghost">저장</button></form></section>
  <section><h3>색</h3><div class="tones" role="radiogroup" aria-label="색">${[['system', { label: '기기 따라' }], ...Object.entries(DATA.themes)].map(([k, v]) => `<button role="radio" data-tone="${k}"><i></i>${v.label}</button>`).join('')}</div>
    <div class="acc"><span>강조색</span><div data-s="acc"></div><label class="own"><input type="color" aria-label="강조색 고르기">${icon('brush')}</label></div></section>
  <section><h3>배경</h3><div class="backs" data-s="backs"></div><input type="file" accept="image/*,video/*" hidden>${bar('dim', '어둡기', 0, .95, .05)}${bar('blur', '흐림', 0, 40, 1)}</section>
  <section><h3>글꼴</h3><div class="fonts" role="radiogroup" aria-label="글꼴">${Object.entries(DATA.fonts).map(([k, v]) => `<button role="radio" data-font="${k}"><b>가나 Aa</b><span>${v}</span></button>`).join('')}</div></section>
  <section><h3>모양</h3>${bar('scale', '크기', .85, 1.35, .05)}${bar('radius', '모서리', 0, 32, 1)}</section>
  ${seg('density', DATA.density, '촘촘함')}${seg('motion', DATA.motion, '움직임')}${seg('layout', DATA.layout, '배치')}
  <section><h3>주인공</h3><div class="who"><button class="ava" aria-label="얼굴 그림 바꾸기"></button><div><input class="field" data-t="name" aria-label="이름" placeholder="이름" maxlength="24"><input class="field" data-t="greeting" aria-label="첫인사" placeholder="첫인사" maxlength="80"></div></div><input type="file" accept="image/*" hidden><div class="seg" data-seg="face" role="radiogroup" aria-label="얼굴" style="margin-top:12px"><button role="radio" data-v="small">작게</button><button role="radio" data-v="hide">숨기기</button><button role="radio" data-v="big">크게</button></div></section>
  <section><h3>직접 손보기</h3><textarea class="area code-area" data-t="css" aria-label="꾸밈 글" rows="5" spellcheck="false" placeholder="CSS"></textarea></section></div>`;
  const q = s => box.querySelector(s), files = box.querySelectorAll('input[type=file]');
  q('[data-a=back]').onclick = back; q('[data-a=x]').onclick = () => { dispatchEvent(new Event('house:home')); };
  DATA.presets.forEach(p => { const n = card(p.name, p.look, false); n.dataset.id = p.id; n.onclick = () => change({ ...p.look }); q('[data-s=presets]').append(n); });
  box.querySelectorAll('[data-tone]').forEach(b => { const x = DATA.themes[b.dataset.tone] || { bg: 'linear-gradient(135deg,#0c0e11 50%,#eff1f3 50%)', accent: '#d3a86c' }; b.firstChild.style.background = x.bg; b.firstChild.style.borderColor = x.accent; b.onclick = () => change({ theme: b.dataset.tone }); });
  ['', '#d3a86c', '#e2574c', '#e98a3a', '#5fb58a', '#4f9fd8', '#b7bdc4'].forEach(c => { const n = el(`<button data-acc="${c}" aria-label="${c ? '강조색 ' + c : '기본 강조색'}"></button>`); n.onclick = () => change({ accent: c }); q('[data-s=acc]').append(n); });
  const own = q('.own input'); own.oninput = () => change({ accent: own.value }, false); own.onchange = endDrag;
  const B = q('[data-s=backs]'); const bk = (key, label, inner, run) => { const n = el(`<button data-back="${key}">${inner}<span>${label}</span></button>`); n.onclick = run; B.append(n); };
  bk('none', '민무늬', '<i></i>', () => change({ bg: { kind: 'none', url: '' } }));
  Object.entries(DATA.scenes).filter(([k]) => k !== 'day' || houseLook.own('day')).forEach(([k, v]) => bk(k, v, houseLook.pic(k, '180px'), () => change({ bg: { kind: 'scene', url: `/static/scenes/${k}.svg` } })));
  bk('own', '내 그림·영상', icon('plus'), () => files[0].click());
  files[0].onchange = async e => { const f = e.target.files[0]; e.target.value = ''; if (!f) return; try { const r = await upload(f, f.name); change({ bg: { kind: kindOf(r.url, r.kind) === 'video' || /^video/.test(f.type) ? 'video' : 'image', url: r.url } }); } catch (x) { toast(x.message); } };
  q('.ava').onclick = e => houseLook.get().avatar ? menu(e.currentTarget, [['image', '다른 그림', () => files[1].click()], ['person', '처음 얼굴로', () => change({ avatar: '' })]]) : files[1].click();
  files[1].onchange = async e => { const f = e.target.files[0]; e.target.value = ''; if (!f) return; try { const r = await upload(f, f.name); change({ avatar: r.url }); } catch (x) { toast(x.message); } };
  box.querySelectorAll('[data-r]').forEach(r => { r.oninput = () => { const v = +r.value, k = r.dataset.r; change(k === 'dim' || k === 'blur' ? { bg: { [k]: v } } : { [k]: v }, false); }; r.onchange = endDrag; });
  box.querySelectorAll('[data-seg]').forEach(s => { s.onclick = e => { const v = e.target.dataset.v; if (v) { if (s.dataset.seg === 'layout') try { localStorage.removeItem('house.side'); } catch (x) {} change({ [s.dataset.seg]: v }); } }; });
  box.querySelectorAll('[data-font]').forEach(b => { b.onclick = () => change({ font: b.dataset.font }); });
  box.querySelectorAll('[data-t]').forEach(i => { i.oninput = () => change({ [i.dataset.t]: i.value }, false); i.onchange = endDrag; });
  q('.save').onsubmit = async e => { e.preventDefault(); const i = q('.save input'), name = i.value.trim(); if (!name) { i.focus(); return; } try { await api('/api/looks', 'POST', { name, look: houseLook.get() }); i.value = ''; await mine(); toast(`「${name}」 저장했습니다`); } catch (x) { toast(x.message); } };
}
async function mine() {
  try { saved = arr(await api('/api/looks')); } catch (e) { saved = []; }
  const b = box.querySelector('[data-s=mine]'); b.hidden = !saved.length;
  b.replaceChildren(...saved.map(s => { const l = houseLook.clean(s.look || s), n = card(s.name, l, false); n.onclick = async () => { clearTimeout(t); past.push(houseLook.get()); try { const r = await api(`/api/looks/${encodeURIComponent(s.id)}/use`, 'POST', {}); houseLook.set((r && (r.look || (r.theme && r))) || s.look || await api('/api/look')); paint(); } catch (e) { past.pop(); toast(e.message); } }; const w = el('<div class="kept"></div>'), x = el(`<button class="ib" type="button" aria-label="${esc(s.name)} 지우기">${icon('close')}</button>`); w.append(n, x); x.onclick = () => { w.hidden = true; toast(`「${s.name}」 지웠습니다`, { undo: () => { w.hidden = false; }, after: async () => { try { await api('/api/looks/' + encodeURIComponent(s.id), 'DELETE'); } catch (e) { toast(e.message); } mine(); } }); }; return w; }));
}
function paint() {
  if (!box.firstChild) return; const l = houseLook.get(), q = s => box.querySelector(s), chk = (s, k, v) => box.querySelectorAll(s).forEach(b => b.setAttribute('aria-checked', b.dataset[k] === v));
  q('[data-a=back]').disabled = !past.length; const cur = presetOf(l); box.querySelectorAll('[data-s=presets] .suit').forEach(b => b.setAttribute('aria-pressed', !!cur && b.dataset.id === cur.id));
  chk('[data-tone]', 'tone', l.theme); chk('[data-font]', 'font', l.font); ['density', 'motion', 'layout', 'face'].forEach(k => chk(`[data-seg=${k}] button`, 'v', l[k]));
  const base = (DATA.themes[l.theme] || DATA.themes.lobby).accent; box.querySelectorAll('[data-acc]').forEach(b => { b.style.background = b.dataset.acc || base; b.setAttribute('aria-pressed', b.dataset.acc === l.accent); });
  if (document.activeElement !== q('.own input')) q('.own input').value = l.accent || base;
  const bk = l.bg.kind === 'scene' ? (l.bg.url.match(/([a-z]+)\.svg/) || [])[1] || (DATA.themes[l.theme] || DATA.themes.lobby).scene : l.bg.kind === 'image' || l.bg.kind === 'video' ? 'own' : 'none'; box.querySelectorAll('[data-back]').forEach(b => b.setAttribute('aria-pressed', b.dataset.back === bk));
  box.querySelectorAll('[data-r]').forEach(r => { const k = r.dataset.r, v = k === 'dim' || k === 'blur' ? l.bg[k] : l[k]; if (document.activeElement !== r) r.value = v; r.style.setProperty('--p', (v - r.min) / (r.max - r.min) * 100 + '%'); r.nextElementSibling.textContent = k === 'dim' || k === 'scale' ? Math.round(v * 100) + '%' : Math.round(v); });
  box.querySelectorAll('[data-t]').forEach(i => { if (document.activeElement !== i) i.value = l[i.dataset.t]; });
  const a = q('.ava'); a.innerHTML = l.avatar ? `<img src="${esc(l.avatar)}" alt="">` : `<img src="${houseLook.data.who.face}" alt="">`;
}
export const Decor = {
  load, change, keep: () => { clearTimeout(t); return send(); }, savedName: null,
  show(on) { shown = on; app.classList.toggle('decorating', on); if (on) { if (!box.firstChild) build(); paint(); mine(); } }
};
