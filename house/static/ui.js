// 여러 화면이 함께 쓰는 작은 것들.
import { icon } from './icons.js';
import { esc } from './md.js';
export const $ = id => document.getElementById(id);
export function el(html) { const t = document.createElement('template'); t.innerHTML = html.trim(); return t.content.firstElementChild; }
export const coarse = matchMedia('(hover:none) and (pointer:coarse)');
export const phone = matchMedia('(max-width:819px)');
export const arr = x => Array.isArray(x) ? x : x == null ? [] : Array.isArray(x.items) ? x.items : [x];

export class Fail extends Error { constructor(m, code) { super(m); this.code = code; } }
export async function api(path, method = 'GET', body, more = {}) {
  const h = {}; if (method !== 'GET') h['X-House'] = '1';
  let raw = body;
  if (body !== undefined && !(body instanceof Blob)) { h['Content-Type'] = 'application/json'; raw = JSON.stringify(body); }
  let r;
  try { r = await fetch(path, { method, headers: { ...h, ...more.headers }, body: raw, credentials: 'same-origin', keepalive: more.keepalive, signal: more.signal }); }
  catch (e) { if (e.name === 'AbortError') throw e; throw new Fail('집과 잠시 끊겼습니다. 다시 눌러 주세요', 0); }
  let j = null; try { j = await r.json(); } catch (e) {}
  if (r.status === 401 && !more.open) dispatchEvent(new Event('house:out'));
  if (!r.ok || (j && j.ok === false && (j.error || j.message))) throw new Fail((j && (j.error || j.message)) || '하다가 멈췄습니다. 다시 눌러 주세요', r.status);
  return j;
}

export const say = t => { $('sr').textContent = ''; setTimeout(() => { $('sr').textContent = t; }, 30); };

// 아래 줄: 되돌리기, 또는 짧은 소식.
export function toast(text, { undo, after, ms = undo ? 5000 : 2600 } = {}) {
  const n = el(`<div class="back"><span>${esc(text)}</span>${undo ? '<button type="button">되돌리기</button>' : ''}<i></i></div>`);
  n.querySelector('i').style.animationDuration = ms + 'ms';
  let over = false; const end = run => { if (over) return; over = true; clearTimeout(t); flushers.delete(go); n.remove(); run && run(); };
  const go = (last) => end(() => after && after(last));
  const t = setTimeout(() => go(false), ms); if (after) flushers.add(go);
  if (undo) n.querySelector('button').onclick = () => end(undo);
  $('undo').append(n); while ($('undo').children.length > 3 && !undo) $('undo').firstElementChild.remove();
  return end;
}
const flushers = new Set();
addEventListener('pagehide', () => [...flushers].forEach(f => f(true)));

// 크레딧 승인 카드. 여러 컷이면 lines 로 한 장에 묶고, 아래에 합을 적는다.
export function creditCard(c, done) {
  const say1 = e => { const num = typeof e === 'number' || /^[\d.,]+$/.test(e || ''); return `${esc(num ? Number(String(e).replace(/,/g, '')).toLocaleString('ko-KR') : e || '')}${num ? '<small>크레딧</small>' : ''}`; }, ls = arr(c.lines);
  const n = el(`<section class="credit ${esc(c.state || 'wait')}" aria-label="크레딧 승인"><span class="svc">${esc(ls.length ? '바깥에서 만들기' : c.service || '')}</span><p class="what">${esc(c.what || '')}</p><p class="est">${say1(c.estimate ?? c.total)}</p>${ls.length ? `<ul>${ls.map(l => `<li><b>${esc(l.service)}</b><span>${esc(l.what || '')}${l.count ? ` ${l.count}컷` : ''}</span><em>${say1(l.estimate)}</em></li>`).join('')}</ul>` : ''}</section>`);
  if (c.state && c.state !== 'wait') { n.append(el(`<div class="end">${icon(c.state === 'ok' ? 'check' : 'close')}${c.state === 'ok' ? '승인했습니다' : '이번에는 넘어갔습니다'}</div>`)); return n; }
  const a = el('<div class="act"><button type="button" class="solid">승인</button><button type="button" class="ghost">안 함</button></div>');
  [...a.children].forEach((b, i) => { b.onclick = async () => { [...a.children].forEach(x => { x.disabled = true; }); try { await api('/api/credit/' + encodeURIComponent(c.id), 'POST', { ok: i === 0 }); done({ ...c, state: i === 0 ? 'ok' : 'no' }); } catch (x) { [...a.children].forEach(y => { y.disabled = false; }); toast(x.message); } }; });
  n.append(a); return n;
}

let open = null;
export function menu(anchor, items) {
  closeMenu();
  const m = el('<div class="menu" role="menu"></div>');
  items.forEach(([ic, label, run]) => {
    if (!run) { m.append(el(`<p>${esc(label)}</p>`)); return; }
    const b = el(`<button type="button" role="menuitem">${ic ? icon(ic) : ''}<span>${esc(label)}</span></button>`);
    b.onclick = () => { closeMenu(); run(); }; m.append(b);
  });
  (anchor.closest('dialog') || document.body).append(m);
  const r = anchor.getBoundingClientRect(), w = m.offsetWidth, h = m.offsetHeight;
  m.style.left = Math.max(8, Math.min(innerWidth - w - 8, r.right - w)) + 'px';
  m.style.top = (r.bottom + h + 8 > innerHeight ? Math.max(8, r.top - h - 4) : r.bottom + 4) + 'px';
  anchor.setAttribute('aria-expanded', 'true'); open = { m, anchor, top: r.top };
  const bs = [...m.querySelectorAll('button')]; bs[0] && bs[0].focus({ preventScroll: true });
  m.onkeydown = e => {
    const i = bs.indexOf(document.activeElement);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); bs[(i + (e.key === 'ArrowDown' ? 1 : -1) + bs.length) % bs.length].focus(); }
    else if (e.key === 'Escape' || e.key === 'Tab') { e.preventDefault(); e.stopPropagation(); closeMenu(); anchor.focus(); }
  };
}
export function closeMenu() { if (!open) return; open.m.remove(); open.anchor.setAttribute('aria-expanded', 'false'); open = null; }
addEventListener('pointerdown', e => { if (open && !open.m.contains(e.target)) { if (open.anchor.contains(e.target)) { addEventListener('click', x => { x.stopPropagation(); x.preventDefault(); }, { capture: true, once: true }); } closeMenu(); } }, true);
addEventListener('scroll', e => { if (open && !open.m.contains(e.target) && Math.abs(open.anchor.getBoundingClientRect().top - open.top) > 6) closeMenu(); }, true);

export function size(n) {
  if (n == null || n === '') return '';
  if (typeof n === 'string' && !/^\d+$/.test(n)) return n;
  n = +n; if (n >= 1e9) return (n / 1e9).toFixed(n >= 1e11 ? 0 : 1) + ' GB'; if (n >= 1e6) return Math.round(n / 1e6) + ' MB'; return Math.max(1, Math.round(n / 1e3)) + ' KB';
}
export function count(n) { n = +n || 0; return n >= 1e4 ? (n / 1e4).toFixed(n >= 1e5 ? 0 : 1).replace(/\.0$/, '') + '만' : n.toLocaleString('ko-KR'); }
export function left(s) { s = +s; if (!Number.isFinite(s) || s <= 0) return ''; if (s < 60) return Math.ceil(s) + '초 남음'; if (s < 3600) return Math.ceil(s / 60) + '분 남음'; return Math.floor(s / 3600) + '시간 ' + Math.ceil(s % 3600 / 60) + '분 남음'; }
export async function clip(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch (e) {}
  const t = document.createElement('textarea'); t.value = text; t.style.cssText = 'position:fixed;top:0;opacity:0'; (document.querySelector('dialog[open]') || document.body).append(t); t.select();
  let ok = false; try { ok = document.execCommand('copy'); } catch (e) {} t.remove(); return ok;
}
export function kindOf(url, given) {
  if (given === 'image' || given === 'video' || given === 'audio') return given;
  const x = String(url || '').split(/[?#]/)[0].toLowerCase();
  if (/\.(png|jpe?g|webp|gif|avif|bmp|svg)$/.test(x)) return 'image';
  if (/\.(mp4|webm|mov|m4v)$/.test(x)) return 'video';
  if (/\.(mp3|wav|m4a|ogg|flac|opus)$/.test(x)) return 'audio';
  return 'file';
}
// 이 집 안의 주소만 그림으로 건다.
export const here = u => typeof u === 'string' && (/^\/(?!\/)/.test(u) || u.startsWith('blob:')) ? u : '';
// 목록에서는 줄인 그림. 집 안 파일(/media/)과 거쳐 오는 그림(/api/store/thumb)에 폭을 붙인다.
export const small = (u, w) => u && /^\/(media\/|api\/store\/thumb)/.test(u) && !/\.(svg|gif|mp4|webm|mov)(\?|$)/i.test(u) ? `${u}${u.includes('?') ? '&' : '?'}w=${w * (devicePixelRatio > 1 ? 2 : 1) > 1600 ? 1600 : w * (devicePixelRatio > 1 ? 2 : 1)}` : u;
export const nameOf = u => { try { return decodeURIComponent(String(u).split(/[?#]/)[0].split('/').pop()); } catch (e) { return String(u); } };
export async function upload(file, name, on) {
  return new Promise((ok, no) => {
    const x = new XMLHttpRequest(); x.open('POST', '/api/files');
    x.setRequestHeader('X-House', '1'); x.setRequestHeader('X-Name', encodeURIComponent(name || file.name || '파일'));
    x.setRequestHeader('Content-Type', file.type || 'application/octet-stream');
    x.upload.onprogress = e => e.lengthComputable && on && on(e.loaded / e.total);
    x.onload = () => { let j; try { j = JSON.parse(x.responseText); } catch (e) {} x.status < 300 && j && j.url ? ok(j) : no(new Fail((j && j.error) || '올리다가 멈췄습니다', x.status)); };
    x.onerror = () => no(new Fail('올리다가 멈췄습니다', 0)); x.send(file); (on || (() => {})).xhr = x;
  });
}
export function icons(root = document) { root.querySelectorAll('[data-icon]').forEach(n => { n.innerHTML = icon(n.dataset.icon); }); }
