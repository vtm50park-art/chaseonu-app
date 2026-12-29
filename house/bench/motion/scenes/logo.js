// 로고 등장: 빛 점이 돌며 테두리를 그리고, 로고가 떠오른 뒤 빛이 훑는다. image 가 있으면 그림, 없으면 글
(root, p, K) => {
  const box = K.el(root, `position:relative;display:flex;flex-direction:column;align-items:center;gap:${K.U * 3}px;text-align:center`), S = K.U * 44, hold = K.el(box, `position:relative;width:${S}px;height:${S}px;display:grid;place-items:center`);
  const s = K.svg(hold, 'svg', { viewBox: '0 0 100 100', width: S, height: S, style: 'position:absolute;overflow:visible' }), ring = K.svg(s, 'circle', { cx: 50, cy: 50, r: 47, fill: 'none', stroke: p.color, 'stroke-width': .9, 'stroke-linecap': 'round', transform: 'rotate(-90 50 50)' }), dot = K.svg(s, 'circle', { r: 1.9, fill: p.ink }), L = 6.28318 * 47;
  const art = K.el(hold, 'position:relative;overflow:hidden;display:grid;place-items:center'), im = p.image ? K.el(art, `max-width:${S * .66}px;max-height:${S * .66}px;object-fit:contain`, '', 'img') : K.text(art, p.mark || [...p.text][0], S * .5, `font-weight:900;color:${p.color};line-height:1;padding:.05em .1em`, S * .8, 1);
  if (p.image) im.src = p.image;
  const shine = K.el(art, `position:absolute;inset:-20%;background:linear-gradient(105deg,transparent 42%,rgba(255,255,255,.85) 50%,transparent 58%);mix-blend-mode:${p.image ? 'soft-light' : 'overlay'}`);
  const n = p.text ? K.text(box, p.text, K.U * 9, `font-weight:800;letter-spacing:.02em;color:${p.ink}`, K.W * .84, 1) : null, cs = n ? K.chars(n) : [], sub = p.sub ? K.text(box, p.sub, K.U * 4, `font-weight:500;color:${p.ink}`, K.W * .8, 1) : null;
  return (t, v) => {
    const k = K.at(v, 0, 1, 'io'), g = -Math.PI / 2 + k * 6.28318; ring.style.strokeDasharray = `${L * k} ${L}`; dot.setAttribute('cx', 50 + 47 * Math.cos(g)); dot.setAttribute('cy', 50 + 47 * Math.sin(g)); dot.style.opacity = 1 - K.at(v, .95, .25);
    K.put(art, { s: K.mix(.4, 1, K.at(v, .35, .8, 'spring')), o: K.at(v, .35, .2) }); shine.style.transform = `translateX(${K.mix(-90, 90, K.at(v, 1.15, .7, 'io'))}%)`;
    cs.forEach((c, i) => K.put(c, { y: K.mix(K.U * 4, 0, K.at(v, .8 + i * .04, .45, 'back')), o: K.at(v, .8 + i * .04, .2) })); if (sub) sub.style.opacity = K.at(v, 1.3, .4);
  };
}
