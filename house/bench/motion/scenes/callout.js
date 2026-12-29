// 제품 설명: 짚을 자리에 점이 켜지고 꺾은 선이 뻗어 설명이 붙는다. points = [[x, y, 제목, 설명], …] (0~1)
(root, p, K) => {
  const box = K.el(root, `position:relative;width:${K.W}px;height:${K.H}px`), s = K.svg(box, 'svg', { width: K.W, height: K.H, style: 'position:absolute;inset:0' }), used = [];
  const rows = p.points.map(([x, y, a, b], i) => {
    const X = x * K.W, Y = y * K.H, right = x < .5, c = K.el(box, `position:absolute;background:${K.a(p.back, .86)};border-left:${K.U * .7}px solid ${p.color};padding:${K.U * 1.6}px ${K.U * 2.4}px;box-sizing:border-box`);
    K.text(c, a, K.U * 5, `font-weight:800;color:${p.ink}`, K.W * .4, 2); if (b) K.text(c, b, K.U * 3.6, `margin-top:.35em;font-weight:500;color:${p.ink};opacity:.85`, K.W * .4, 3);
    let left = K.clamp(right ? Math.max(X + K.U * 13, K.W * .5) : Math.min(X - K.U * 13, K.W * .5) - c.offsetWidth, K.U * 4, K.W - c.offsetWidth - K.U * 4), top = K.clamp(Y - K.U * 12 - c.offsetHeight / 2, K.U * 4, K.H - c.offsetHeight - K.U * 4);
    for (let k = 0; k < 30; k++) { const hit = used.find(u => left < u[2] && left + c.offsetWidth > u[0] && top < u[3] && top + c.offsetHeight > u[1]); if (!hit) break; top = hit[3] + K.U * 2; }
    used.push([left, top, left + c.offsetWidth, top + c.offsetHeight]); c.style.left = left + 'px'; c.style.top = top + 'px';
    const ex = right ? left : left + c.offsetWidth, ey = top + c.offsetHeight / 2, path = K.svg(s, 'polyline', { points: `${X},${Y} ${X + (ex - X) * .5},${ey} ${ex},${ey}`, fill: 'none', stroke: p.color, 'stroke-width': K.U * .5 }), L = path.getTotalLength();
    path.style.strokeDasharray = `${L} ${L}`;
    return { c, path, L, right, dot: K.svg(s, 'circle', { cx: X, cy: Y, r: K.U * 1.3, fill: p.ink }), ring: K.svg(s, 'circle', { cx: X, cy: Y, fill: 'none', stroke: p.color, 'stroke-width': K.U * .5 }), at: i * .55 };
  });
  return (t, v) => rows.forEach(r => {
    const a = K.at(v, r.at, .25, 'back'); r.dot.setAttribute('r', Math.max(0, K.U * 1.3 * a)); const w = v > r.at ? (v - r.at) % 1.4 / 1.4 : 0; r.ring.setAttribute('r', K.U * (1.5 + 4 * w)); r.ring.style.opacity = v > r.at ? 1 - w : 0;
    r.path.style.strokeDashoffset = r.L * (1 - K.at(v, r.at + .15, .35, 'io')); r.path.style.opacity = v > r.at + .15 ? 1 : 0; const k = K.at(v, r.at + .42, .4, 'expo'); r.c.style.clipPath = r.right ? `inset(0 ${100 - 100 * k}% 0 0)` : `inset(0 0 0 ${100 - 100 * k}%)`;
  });
}
