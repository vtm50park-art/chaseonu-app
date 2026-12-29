// 장면이 쓰는 연장. 짧은 변 = 540 칸(U = 1/100). 모든 장면은 (때, 값) 만으로 그려지는 함수라 어느 때든 곧바로 찍을 수 있다.
const K = (() => {
  const W = innerWidth, H = innerHeight, U = Math.min(W, H) / 100, tall = H > W * 1.1;
  const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
  const ease = {
    line: x => x, out: x => 1 - (1 - x) ** 3, in: x => x ** 3, io: x => x < .5 ? 4 * x ** 3 : 1 - (-2 * x + 2) ** 3 / 2,
    expo: x => x >= 1 ? 1 : 1 - 2 ** (-10 * x), back: x => 1 + 2.7 * (x - 1) ** 3 + 1.7 * (x - 1) ** 2,
    spring: x => x >= 1 ? 1 : 1 - Math.exp(-6.5 * x) * Math.cos(11 * x),
  };
  const mix = (a, b, k) => a + (b - a) * k;
  const at = (t, from, dur, e = 'out') => (typeof e === 'function' ? e : ease[e])(clamp((t - from) / Math.max(.001, dur)));
  const el = (up, css = '', text = '', tag = 'div') => { const x = document.createElement(tag); x.style.cssText = css; if (text !== '') x.textContent = text; up && up.append(x); return x; };
  const svg = (up, tag, a = {}) => { const x = document.createElementNS('http://www.w3.org/2000/svg', tag); for (const k in a) x.setAttribute(k, a[k]); up && up.append(x); return x; };
  // 글: 낱말 가운데서 끊지 않고, 줄 길이를 고르게, 넘치면 글자를 줄인다
  const text = (up, s, size, css = '', max = W * .88, lines = 3) => {
    const x = el(up, `font-size:${size}px;line-height:1.16;max-width:${max}px;word-break:keep-all;overflow-wrap:normal;text-wrap:balance;white-space:pre-line;width:max-content;${css}`, String(s));
    x.dataset.text = 1;
    const lh = () => parseFloat(getComputedStyle(x).lineHeight) || size * 1.16, pad = () => { const c = getComputedStyle(x); return parseFloat(c.paddingTop) + parseFloat(c.paddingBottom); };
    for (let z = size, k = 0; k < 40 && (x.scrollWidth > max + 1 || x.offsetHeight - pad() > lh() * (lines + .4) || lone(x)); k++) x.style.fontSize = (z *= .95) + 'px';
    return x;
  };
  // 두 줄 이상인데 어느 줄이 두 글자 이하인가
  const rowsOf = x => {
    const r = document.createRange(), out = [], w = document.createTreeWalker(x, 4);
    for (let nd; (nd = w.nextNode());) for (let i = 0; i < nd.data.length; i++) {
      if (/\s/.test(nd.data[i])) continue;
      r.setStart(nd, i); r.setEnd(nd, i + 1);
      const b = r.getBoundingClientRect(), l = out[out.length - 1];
      if (l && Math.abs(l.y - b.y) < b.height * .6) l.n++; else out.push({ y: b.y, n: 1 });
    }
    return out;
  };
  const lone = x => { const r = rowsOf(x); return r.length > 1 && !x.textContent.includes('\n') && r.some(l => l.n <= 2); };
  // 낱말마다 쪼개기(줄 모양은 그대로)
  const words = x => { const s = x.textContent; x.textContent = ''; return s.split(/(\s+)/).filter(Boolean).map(w => { if (/^\s+$/.test(w)) { x.append(w); return null; } const b = el(x, 'display:inline-block;white-space:pre', w, 'span'); return b; }).filter(Boolean); };
  const chars = x => words(x).flatMap(w => { const s = w.textContent; w.textContent = ''; return [...s].map(c => el(w, 'display:inline-block', c, 'span')); });
  const put = (x, o) => { x.style.transform = `translate(${o.x || 0}px,${o.y || 0}px) rotate(${o.r || 0}deg) scale(${o.sx ?? o.s ?? 1},${o.sy ?? o.s ?? 1})`; if (o.o !== undefined) x.style.opacity = clamp(o.o); };
  const rgb = c => { const v = parseInt(String(c).replace('#', ''), 16); return [v >> 16 & 255, v >> 8 & 255, v & 255]; };
  const a = (c, o) => `rgba(${rgb(c)},${o})`;
  const dark = c => { const [r, g, b] = rgb(c); return r * .299 + g * .587 + b * .114 < 140; };
  const on = c => dark(c) ? '#ffffff' : '#111111';
  const shade = (c, k) => '#' + rgb(c).map(v => Math.round(clamp(k > 0 ? v + (255 - v) * k : v * (1 + k), 0, 255)).toString(16).padStart(2, '0')).join('');
  const num = (v, d) => Number(v).toLocaleString('ko-KR', { minimumFractionDigits: d, maximumFractionDigits: d });
  const deci = v => (String(v).split('.')[1] || '').length;
  const rnd = i => { const x = Math.sin(i * 127.1 + 11.7) * 43758.5453; return x - Math.floor(x); };
  return { W, H, U, tall, clamp, ease, mix, at, el, svg, text, words, chars, put, a, on, dark, shade, num, deci, rnd, rowsOf, lone };
})();
// 화면 칸이나 두뇌가 준 값을 장면이 쓰는 꼴로. 목록은 한 줄에 하나: 「이름 | 값」 · 「0.3, 0.4 | 이름 | 설명」
K.fix = p => {
  p = { ...p };
  const rows = v => (Array.isArray(v) ? v : String(v ?? '').split('\n').map(s => s.trim()).filter(Boolean).map(s => s.includes('|') ? s.split('|').map(x => x.trim()) : /^(.*\S)\s+(-?[\d,.]+)$/.test(s) ? [RegExp.$1, RegExp.$2] : [s, ''])).slice(0, 24);
  const n = v => { const x = Number(String(v ?? 0).replace(/,/g, '')); return Number.isFinite(x) ? x : 0; };
  if ('rows' in p) { p.rows = rows(p.rows).map(r => [String(r[0]), p.numbers ? n(r[1]) : String(r[1] ?? '')]); if (!p.rows.length) p.rows = [['', p.numbers ? 0 : '']]; if (p.numbers && p.rows.length < 2) p.rows.push(p.rows[0]); }
  if ('points' in p) p.points = rows(p.points).map(r => typeof r[0] === 'string' && r[0].includes(',') ? [...r[0].split(',').map(n), ...r.slice(1)] : r).map(r => [K.clamp(n(r[0])), K.clamp(n(r[1])), String(r[2] ?? ''), String(r[3] ?? '')]);
  if ('items' in p) p.items = (Array.isArray(p.items) ? p.items : String(p.items).split('\n')).map(s => String(s).trim()).filter(Boolean).slice(0, 12);
  for (const k of ['value', 'from']) if (k in p) p[k] = n(p[k]);
  if ('value' in p && 'max' in p) p.value = K.clamp(p.value, 0, p.max);
  return p;
};
// 낱말의 때: 받은 것 그대로 → 박자마다 하나 → 고른 간격
K.timing = (p, words, B, sec) => {
  if (words && words.length) return [...words].sort((a, b) => a[0] - b[0]);
  const ws = String(p.text || ' ').trim().split(/\s+/); let b = B.filter(x => x >= 0 && x < sec - .25);
  while (b.length > 1 && b.length >= 2 * ws.length) b = b.filter((_, i) => i % 2 === 0);
  if (b.length >= ws.length) return ws.map((w, i) => [b[i], w]);
  const gap = Math.min(.55, (sec - .6) / ws.length); return ws.map((w, i) => [.05 + gap * i, w]);
};
window.__check = () => {      // 글이 화면 밖으로 나갔나, 한두 글자만 떨어졌나
  const out = [];
  document.querySelectorAll('[data-text]').forEach(x => {
    if (!x.textContent.trim() || getComputedStyle(x).visibility === 'hidden') return;
    const b = x.getBoundingClientRect();
    if (b.left < -1 || b.top < -1 || b.right > innerWidth + 1 || b.bottom > innerHeight + 1) out.push(['cut', x.textContent.slice(0, 40)]);
    if (K.lone(x)) out.push(['lone', x.textContent.slice(0, 40)]);
  });
  return out;
};
