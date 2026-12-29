// 선 그래프: 선이 왼쪽에서 그려지고 끝점이 빛난다
(root, p, K) => {
  const R = p.rows, vs = R.map(r => r[1]), hi = Math.max(...vs), lo = Math.min(...vs), w = K.W * .84, h = Math.min(K.H * .38, w * .7), pad = K.U * 3, d = Math.max(...vs.map(K.deci));
  const box = K.el(root, `width:${w}px`), head = p.text ? K.text(box, p.text, K.U * 7, `font-weight:800;letter-spacing:-.03em;color:${p.ink};margin-bottom:${K.U * 3}px`, w, 2) : null;
  const s = K.svg(box, 'svg', { width: w, height: h, style: 'overflow:visible;display:block' }), pt = R.map((r, i) => [pad + (w - 2 * pad) * i / (R.length - 1), h * .16 + (h * .78) * (1 - (r[1] - lo) / (hi - lo || 1))]);
  for (let i = 0; i < 4; i++) K.svg(s, 'line', { x1: 0, x2: w, y1: h * (.16 + .26 * i), y2: h * (.16 + .26 * i), stroke: K.a(p.ink, .22), 'stroke-width': 1 });
  const g = K.svg(K.svg(s, 'defs'), 'linearGradient', { id: 'gl', x1: 0, x2: 0, y1: 0, y2: 1 }); K.svg(g, 'stop', { offset: 0, 'stop-color': p.color, 'stop-opacity': .5 }); K.svg(g, 'stop', { offset: 1, 'stop-color': p.color, 'stop-opacity': 0 });
  const D = pt.map((q, i) => (i ? 'L' : 'M') + q).join(' '), area = K.svg(s, 'path', { d: `${D} L${pt.at(-1)[0]},${h} L${pt[0][0]},${h} Z`, fill: 'url(#gl)' }), path = K.svg(s, 'path', { d: D, fill: 'none', stroke: p.color, 'stroke-width': K.U * 1.1, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' });
  const L = path.getTotalLength(), halo = K.svg(s, 'circle', { fill: K.a(p.color, .35) }), dot = K.svg(s, 'circle', { r: K.U * 1.5, fill: p.ink, stroke: p.color, 'stroke-width': K.U * .7 });
  path.style.strokeDasharray = `${L} ${L}`;
  const tag = K.text(box, K.num(vs.at(-1), d) + (p.unit || ''), K.U * 7.4, `position:absolute;left:0;top:0;font-weight:900;color:${p.color};white-space:nowrap;font-variant-numeric:tabular-nums`, w, 1);
  box.style.position = 'relative';
  const names = K.el(box, `position:relative;height:${K.U * 7}px;margin-top:${K.U * 2}px`), step = Math.max(1, Math.ceil(R.length / 6));
  R.forEach((r, i) => { if (i % step && i !== R.length - 1 || i !== R.length - 1 && R.length - 1 - i < step) return; const x = K.text(names, r[0], K.U * 3.8, `position:absolute;top:0;font-weight:500;color:${p.ink};white-space:nowrap`, w * .3, 1); x.style.left = K.clamp(pt[i][0] - x.offsetWidth / 2, 0, w - x.offsetWidth) + 'px'; });
  const off = s.getBoundingClientRect().top - box.getBoundingClientRect().top;
  return (t, v) => {
    const k = K.at(v, .3, 1.5, 'io'), q = path.getPointAtLength(L * k), f = K.clamp((q.x - pad) / (w - 2 * pad)) * (R.length - 1), i = Math.min(R.length - 2, Math.floor(f));
    path.style.strokeDashoffset = L * (1 - k); area.style.clipPath = `inset(-50% ${100 - (q.x / w) * 100}% 0 0)`;
    for (const c of [dot, halo]) { c.setAttribute('cx', q.x); c.setAttribute('cy', q.y); c.style.opacity = K.at(v, .25, .1); }
    halo.setAttribute('r', K.U * (2.6 + 1.2 * Math.sin(v * 5)));
    tag.textContent = K.num(R.length > 1 ? K.mix(vs[i], vs[i + 1], f - i) : vs[0], d) + (p.unit || '');
    tag.style.transform = `translate(${K.clamp(q.x - tag.offsetWidth / 2, 0, w - tag.offsetWidth)}px,${off + q.y - tag.offsetHeight - K.U * 3}px)`; tag.style.opacity = K.at(v, .3, .2);
    if (head) K.put(head, { o: K.at(v, 0, .4) });
  };
}
