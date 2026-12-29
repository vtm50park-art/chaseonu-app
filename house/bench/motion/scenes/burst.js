// 제목이 크게 터진다: 멀리서 내리꽂히고, 빛줄기와 조각이 퍼진다
(root, p, K, beat) => {
  const box = K.el(root, 'position:relative;display:grid;place-items:center;text-align:center');
  const s = K.svg(box, 'svg', { width: K.W, height: K.H, style: 'position:absolute;overflow:visible' }), cx = K.W / 2, cy = K.H / 2;
  const ray = [...Array(26)].map((_, i) => K.svg(s, 'line', { stroke: i % 3 ? p.color : p.ink, 'stroke-width': K.U * (.3 + K.rnd(i) * .7), 'stroke-linecap': 'round' }));
  const bit = [...Array(22)].map((_, i) => K.svg(s, 'rect', { width: K.U * (1 + K.rnd(i + 40) * 2.2), height: K.U * (1 + K.rnd(i + 70) * 1.4), fill: i % 2 ? p.color : p.color2 }));
  const ring = K.svg(s, 'circle', { cx, cy, fill: 'none', stroke: p.color });
  const sheen = `background:linear-gradient(170deg,${K.shade(p.color, .55)} 8%,${p.color} 42%,${K.shade(p.color, -.38)} 62%,${K.shade(p.color, .35)} 92%);-webkit-background-clip:text;color:transparent;`;
  const wrap = K.el(box, `position:relative;filter:drop-shadow(0 ${K.U * .7}px ${K.U * .2}px rgba(0,0,0,.55))`);
  const x = K.text(wrap, p.text, K.U * 25, `font-weight:900;letter-spacing:-.05em;line-height:1.04;padding:.02em .06em .1em;${p.shine === false ? `color:${p.color};` : sheen}`, K.W * .85, 2);
  const sub = p.sub ? K.text(box, p.sub, K.U * 5.6, `position:relative;margin-top:${K.U * 1.5}px;font-weight:600;color:${p.ink}`, K.W * .8, 1) : null;
  return (t, v) => {
    const a = K.at(v, 0, .26, 'in'), hit = v - .26, b = K.at(hit, 0, .7, 'spring'), shake = hit > 0 ? Math.exp(-hit * 11) * K.U * 1.6 : 0;
    K.put(wrap, { s: hit < 0 ? K.mix(3.4, .9, a) : K.mix(.9, 1, b) * (1 + .03 * beat(t)) + .012 * hit, r: hit < 0 ? K.mix(-7, 0, a) : 0, x: Math.sin(hit * 90) * shake, y: Math.cos(hit * 77) * shake, o: K.at(v, 0, .1, 'line') });
    const go = K.at(hit, 0, .75, 'expo'), R = Math.max(x.offsetWidth, x.offsetHeight) * .5;
    ray.forEach((l, i) => { const g = i / 26 * 6.283 + K.rnd(i) * .2, r0 = R * (.7 + go * .75), r1 = r0 + K.U * (6 + K.rnd(i) * 14) * (1 - go); l.setAttribute('x1', cx + Math.cos(g) * r0); l.setAttribute('y1', cy + Math.sin(g) * r0 * .7); l.setAttribute('x2', cx + Math.cos(g) * r1); l.setAttribute('y2', cy + Math.sin(g) * r1 * .7); l.style.opacity = hit > 0 && go < .985 ? 1 : 0; });
    bit.forEach((l, i) => { const g = K.rnd(i + 9) * 6.283, r = R * (.5 + go * (.8 + K.rnd(i + 3) * .9)), px = cx + Math.cos(g) * r, py = cy + Math.sin(g) * r * .75 + hit * hit * K.U * 16; l.setAttribute('transform', `translate(${px},${py}) rotate(${hit * 400 * (K.rnd(i) - .5)})`); l.style.opacity = hit > 0 ? 1 - K.at(hit, .35, .45, 'line') : 0; });
    ring.setAttribute('r', R * (.4 + go * 1.1)); ring.setAttribute('stroke-width', Math.max(0, K.U * 2.2 * (1 - go))); ring.style.opacity = hit > 0 ? .9 : 0;
    if (sub) K.put(sub, { y: K.mix(K.U * 3, 0, K.at(hit, .25, .4)), o: K.at(hit, .25, .3) });
  };
}
