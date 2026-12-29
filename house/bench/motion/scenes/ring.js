// 둥근 비율: 고리가 채워지고 가운데 숫자가 함께 오른다
(root, p, K) => {
  const S = K.U * 62, r = S * .42, L = 6.28318 * r, d = K.deci(p.value), box = K.el(root, `position:relative;width:${S}px;height:${S}px;display:grid;place-items:center`);
  const s = K.svg(box, 'svg', { viewBox: `0 0 ${S} ${S}`, width: S, height: S, style: 'position:absolute;transform:rotate(-90deg)' });
  K.svg(s, 'circle', { cx: S / 2, cy: S / 2, r, fill: K.a(p.back, .55), stroke: K.a(p.ink, .2), 'stroke-width': S * .05 });
  const c = K.svg(s, 'circle', { cx: S / 2, cy: S / 2, r, fill: 'none', stroke: p.color, 'stroke-width': S * .085, 'stroke-linecap': 'round', 'stroke-dasharray': `${L} ${L}` });
  const ticks = [...Array(60)].map((_, i) => K.svg(s, 'line', { x1: S / 2 + r * 1.13, x2: S / 2 + r * (i % 5 ? 1.16 : 1.19), y1: S / 2, y2: S / 2, stroke: p.ink, 'stroke-width': K.U * .25, transform: `rotate(${i * 6} ${S / 2} ${S / 2})` }));
  const mid = K.el(box, 'position:relative;text-align:center;display:flex;flex-direction:column;align-items:center'), x = K.text(mid, K.num(p.value, d) + '%', S * .24, `font-weight:900;letter-spacing:-.05em;line-height:1;color:${p.ink};white-space:nowrap;font-variant-numeric:tabular-nums`, S * .7, 1), n = p.text ? K.text(mid, p.text, S * .062, `margin-top:.5em;font-weight:600;color:${p.ink}`, S * .58, 2) : null;
  return (t, v) => { const k = K.at(v, .1, 1.3, 'io') * p.value; c.style.strokeDashoffset = L * (1 - k / 100); c.style.opacity = k > .1 ? 1 : 0; x.textContent = K.num(k, d) + '%'; ticks.forEach((l, i) => { l.style.opacity = i / 60 * 100 <= k ? 1 : .25; }); K.put(box, { s: K.mix(.85, 1, K.at(v, 0, .5, 'back')), o: K.at(v, 0, .2) }); if (n) n.style.opacity = K.at(v, .5, .4); };
}
