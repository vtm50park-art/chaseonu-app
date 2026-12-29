// 첫인사. 방 안쪽 문 앞에서 먼저 인사하고, 방 하나를 고르면 그 문으로 들어간다.
import { $, el, api, toast, coarse } from './ui.js';
import { Decor } from './decor.js';
const box = $('meet'), app = $('app'), bg = $('bg'), root = document.documentElement, big = $('hello').querySelector('h1'), D = houseLook.data;
let H = {};
function paint() {
  const n = el(`<form class="scene"><h2>방을 골라 주세요</h2><div class="suits6" role="radiogroup" aria-label="방">${D.presets.map(p => `<button type="button" role="radio" data-p="${p.id}">${houseLook.pic(D.themes[p.look.theme].scene, '220px', { eager: true })}<span>${p.name}</span></button>`).join('')}</div><button class="solid">들어가기</button></form>`);
  const draw = () => n.querySelectorAll('[data-p]').forEach(b => b.setAttribute('aria-checked', D.presets.find(p => p.id === b.dataset.p).look.theme === houseLook.get().theme));
  n.onclick = e => { const b = e.target.closest('[data-p]'); if (b) { Decor.change({ ...D.presets.find(p => p.id === b.dataset.p).look }); draw(); } };
  n.onsubmit = e => { e.preventDefault(); enter(); };
  box.replaceChildren(n); draw(); n.querySelector('.solid').focus({ preventScroll: true });
}
async function enter() {
  bg.classList.add('through'); box.classList.add('leave');
  setTimeout(Meet.close, matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 900);
  try { await api('/api/hello', 'PUT', { ...(H.name ? {} : { name: D.who.name }), ...(H.call_me ? {} : { call_me: D.who.call }), done: true }); await Decor.keep(); } catch (e) { toast(e.message); }
}
export const Meet = {
  async maybe() { try { H = (await api('/api/hello')) || {}; } catch (e) { return; } if (H.done === false && !houseLook.plain) Meet.open(); },
  open() { big.dataset.say = `${H.call_me || D.who.call}, ${houseLook.get().name}입니다.`; app.classList.add('meeting'); root.classList.add('meeting'); houseLook.paint(); bg.classList.remove('through'); bg.style.setProperty('--walk', 1); box.classList.remove('leave'); box.hidden = false; paint(); },
  close() { box.hidden = true; box.replaceChildren(); delete big.dataset.say; app.classList.remove('meeting'); root.classList.remove('meeting'); bg.classList.remove('through'); bg.style.removeProperty('--walk'); houseLook.paint(); if (!app.hidden && !coarse.matches) $('text').focus(); }
};
