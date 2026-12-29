// 숫자 오름: 큰 숫자가 굴러 올라가 멎고, 아래 줄이 채워진다
(root, p, K, beat) => {
  const d = K.deci(p.value), full = (p.before || '') + K.num(p.value, d) + (p.unit || '');
  const box = K.el(root, `display:flex;flex-direction:column;align-items:center;gap:${K.U * 1.6}px;text-align:center`);
  const top = p.text ? K.text(box, p.text, K.U * 6, `font-weight:600;color:${p.ink}`, K.W * .84, 2) : null;
  const x = K.text(box, full, K.U * 27, `font-weight:900;letter-spacing:-.05em;font-variant-numeric:tabular-nums;color:${p.color};line-height:1;white-space:nowrap`, K.W * .88, 1);
  x.style.width = x.offsetWidth + 'px';
  const rail = K.el(box, `width:${K.W * .5}px;height:${K.U * 1.1}px;border-radius:9em;background:${K.a(p.ink, .22)};overflow:hidden`), bar = K.el(rail, `height:100%;border-radius:9em;background:${p.color};transform-origin:left`);
  const sub = p.sub ? K.text(box, p.sub, K.U * 4.2, `font-weight:500;color:${p.ink};opacity:.85`, K.W * .8, 2) : null;
  return (t, v) => {
    const k = K.at(v, .15, 1.3, 'expo');
    x.textContent = (p.before || '') + K.num(K.mix(p.from || 0, p.value, k), d) + (p.unit || '');
    K.put(x, { s: K.mix(.7, 1, K.at(v, 0, .5, 'back')) * (1 + .05 * Math.max(0, 1 - Math.abs(v - 1.5) * 6)), o: K.at(v, 0, .15) });
    bar.style.transform = `scaleX(${k})`;
    if (top) K.put(top, { o: K.at(v, 0, .4), y: K.mix(K.U * 2, 0, K.at(v, 0, .4)) });
    if (sub) sub.style.opacity = .85 * K.at(v, 1.1, .4);
  };
}
