// 첫 만남. 방 안쪽 문을 향해 한 걸음씩 걸어 들어가는 네 장면. 고르는 대로 머리 위 이름과 방이 바뀐다.
import { icon } from './icons.js';
import { esc } from './md.js';
import { $, el, api, arr, toast, upload, coarse } from './ui.js';
import { Decor } from './decor.js';
const box = $('meet'), app = $('app'), bg = $('bg');
const TONES = { '차분하게': ['서두르지 않는 말', c => `${c}말씀하신 것부터 차례로 살펴보겠습니다. 급한 것 하나를 먼저 짚어 드릴게요.`],
  '다정하게': ['곁에 있는 말', c => `${c}오늘도 오셨네요. 제가 곁에서 하나씩 도와드릴게요.`],
  '시원하게': ['짧고 곧은 말', c => `${c}됩니다. 바로 하겠습니다. 결과부터 보여 드릴게요.`],
  '재치 있게': ['웃음 한 스푼', c => `${c}기다리고 있었습니다. 심심해서 창고 정리까지 해 둘 뻔했어요.`] };
const TRAITS = { '꼼꼼한': '두 번 확인해 두었습니다.', '솔직한': '아닌 것은 아니라고 말씀드릴게요.', '먼저 챙기는': '다음에 필요하실 것도 미리 꺼내 두었습니다.', '호기심 많은': '그 이야기, 조금 더 들려주세요.', '말수 적은': '', '끈질긴': '될 때까지 해 보겠습니다.' };
let H = {}, at = 0, talk = 0, live = false;
const call = () => H.call_me ? H.call_me + ', ' : '';
const speech = () => { const t = TONES[H.tone] || TONES['차분하게'], tr = arr(H.traits); let s = t[1](call()); if (tr.includes('말수 적은')) s = s.split(/(?<=[.!?])\s/)[0]; const more = tr.map(x => TRAITS[x]).filter(Boolean)[tr.length ? tr.filter(x => TRAITS[x]).length - 1 : 0]; return more ? s + ' ' + more : s; };

function speak(node) {
  clearInterval(talk); const s = speech(); if (matchMedia('(prefers-reduced-motion: reduce)').matches) { node.textContent = s; return; }
  let i = 0; node.setAttribute('aria-label', s); node.textContent = ''; talk = setInterval(() => { i += 2; node.textContent = s.slice(0, i); if (i >= s.length) clearInterval(talk); }, 22);
}
const STEPS = [
  { ask: '제 이름을 지어 주세요', body: () => { const i = el(`<input class="write" maxlength="24" aria-label="이름" autocomplete="off" spellcheck="false" enterkeyhint="next">`); i.value = H.name || ''; i.oninput = () => { H.name = i.value.trim(); houseLook.set({ ...houseLook.get(), name: H.name }); }; return i; } },
  { ask: '어떻게 불러 드릴까요?', body: () => { const n = el(`<div><input class="write" maxlength="24" aria-label="부르는 말" autocomplete="off" spellcheck="false" enterkeyhint="next"><p class="line" aria-hidden="true"></p><input class="field" maxlength="200" aria-label="알아 둘 것" placeholder="하시는 일이나 좋아하시는 것" autocomplete="off"></div>`), [a, p, b] = n.children; a.value = H.call_me || ''; b.value = H.about || ''; const say = () => { p.textContent = H.call_me ? `「${H.call_me}, 오늘은 무엇부터 할까요?」` : '「오늘은 무엇부터 할까요?」'; }; say(); a.oninput = () => { H.call_me = a.value.trim(); say(); }; b.oninput = () => { H.about = b.value.trim(); }; return n; } },
  { ask: '어떤 사람이면 좋을까요?', body: () => {
    const n = el(`<div><p class="line talk"></p><div class="tones4" role="radiogroup" aria-label="말투">${Object.entries(TONES).map(([k, v]) => `<button role="radio" data-t="${k}"><b>${k}</b><span>${v[0]}</span></button>`).join('')}</div><div class="traits" role="group" aria-label="성격">${Object.keys(TRAITS).map(k => `<button data-k="${k}">${k}</button>`).join('')}</div></div>`), p = n.firstChild;
    const draw = () => { n.querySelectorAll('[data-t]').forEach(b => b.setAttribute('aria-checked', b.dataset.t === H.tone)); n.querySelectorAll('[data-k]').forEach(b => b.setAttribute('aria-pressed', arr(H.traits).includes(b.dataset.k))); speak(p); };
    n.onclick = e => { const b = e.target.closest('button'); if (!b) return; if (b.dataset.t) H.tone = b.dataset.t; else { const t = arr(H.traits), k = b.dataset.k; H.traits = t.includes(k) ? t.filter(x => x !== k) : [...t, k]; } draw(); }; draw(); return n; } },
  { ask: '얼굴과 방을 골라 주세요', body: () => {
    const n = el(`<div class="dress"><button class="ava" aria-label="얼굴 그림 고르기"></button><input type="file" accept="image/*" hidden><div class="suits6">${houseLook.data.presets.map(p => `<button data-p="${p.id}" aria-label="${p.name}"><img src="/static/scenes/${houseLook.data.themes[p.look.theme].scene}.svg" alt=""><span>${p.name}</span></button>`).join('')}</div></div>`), [a, f, s] = n.children;
    const draw = () => { const l = houseLook.get(); a.innerHTML = l.avatar ? `<img src="${esc(l.avatar)}" alt="">` : `${icon('person')}<span>얼굴 그림</span>`; s.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', houseLook.data.presets.find(p => p.id === b.dataset.p).look.theme === l.theme)); };
    a.onclick = () => f.click(); f.onchange = async () => { const x = f.files[0]; f.value = ''; if (!x) return; try { const r = await upload(x, x.name); Decor.change({ avatar: r.url }); draw(); } catch (e) { toast(e.message); } };
    s.onclick = e => { const b = e.target.closest('button'); if (b) { const l = houseLook.data.presets.find(p => p.id === b.dataset.p).look; Decor.change({ ...l }); draw(); } }; draw(); return n; } }
];
function push() { bg.style.setProperty('--walk', [1, 1.13, 1.3, 1][at]); houseLook.measure(); }
function paint(dir = 1) {
  clearInterval(talk); const s = STEPS[at], last = at === STEPS.length - 1;
  const n = el(`<form class="scene" style="--dir:${dir}"><div class="dashes" role="img" aria-label="${at + 1} / ${STEPS.length}">${STEPS.map((_, i) => `<i class="${i <= at ? 'on' : ''}"></i>`).join('')}</div><h2>${s.ask}</h2><div class="slot"></div>
    <div class="ctl">${at ? `<button type="button" class="ib" data-a="back" aria-label="뒤로">${icon('left')}</button>` : ''}<button type="button" class="skip" data-a="skip">건너뛰기</button><span class="grow"></span><button class="solid">${last ? '들어가기' : '다음'}</button></div></form>`);
  n.querySelector('.slot').append(s.body()); n.onsubmit = e => { e.preventDefault(); next(); };
  n.addEventListener('keydown', e => { if (e.key === 'Enter' && (e.isComposing || e.keyCode === 229)) e.preventDefault(); });
  n.onclick = e => { const a = (e.target.closest('[data-a]') || {}).dataset; if (!a) return; if (a.a === 'back') { at--; push(); paint(-1); } else next(); };
  n.querySelectorAll('.slot button').forEach(b => { b.type = 'button'; });
  box.replaceChildren(n); const f = n.querySelector('.slot input:not([type=file])'); if (f && !coarse.matches) f.focus({ preventScroll: true }); else n.querySelector('.solid').focus({ preventScroll: true });
}
async function next() {
  if (at < STEPS.length - 1) { at++; push(); paint(1); save({}); return; }
  live = false; await save({ done: true }); bg.classList.add('through'); box.classList.add('leave');
  setTimeout(() => { Meet.close(); }, matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 900);
}
async function save(more) {
  try { await api('/api/hello', 'PUT', { name: H.name || '', call_me: H.call_me || '', tone: H.tone || '', traits: arr(H.traits).join(', '), about: H.about || '', ...more }); if ((H.name || '') !== Decor.savedName) { Decor.savedName = H.name || ''; await Decor.keep(); } }
  catch (e) { toast(e.message); }
}
export const Meet = {
  async maybe() { let h; try { h = await api('/api/hello'); } catch (e) { return; } if (!h) return; H = { ...h, traits: typeof h.traits === 'string' ? h.traits.split(/,\s*/).filter(Boolean) : arr(h.traits) }; if (h.name && !houseLook.get().name) houseLook.set({ ...houseLook.get(), name: h.name }); if (h.done === false && !houseLook.plain) Meet.open(); },
  open() { at = 0; live = true; if (!H.name) H.name = houseLook.get().name; app.classList.add('meeting'); document.documentElement.classList.add('meeting'); $('hello').querySelector('h1').dataset.empty = '처음 뵙겠습니다'; houseLook.paint(); bg.classList.remove('through'); push(); box.classList.remove('leave'); box.hidden = false; paint(); },
  close() { clearInterval(talk); box.hidden = true; box.replaceChildren(); app.classList.remove('meeting'); document.documentElement.classList.remove('meeting'); bg.classList.remove('through'); bg.style.removeProperty('--walk'); $('hello').querySelector('h1').dataset.empty = '안녕하세요'; houseLook.paint(); if (!app.hidden && !coarse.matches) $('text').focus(); }
};
