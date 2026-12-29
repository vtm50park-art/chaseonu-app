// 이름 띠: 색 막대가 서고 이름과 하는 일이 옆으로 밀려 나온다
(root, p, K) => {
  const left = p.align !== 'right', box = K.el(root, `position:absolute;${left ? 'left' : 'right'}:${K.W * .06}px;top:${K.H * .5}px;transform:translateY(-50%);display:flex;flex-direction:${left ? 'row' : 'row-reverse'};align-items:stretch;gap:${K.U * 1.8}px`);
  const bar = K.el(box, `width:${K.U * 1.1}px;background:${p.color};transform-origin:bottom`), hold = K.el(box, 'overflow:hidden;display:flex;flex-direction:column;align-items:' + (left ? 'flex-start' : 'flex-end'));
  const n = K.text(hold, p.text, K.U * 8.4, `font-weight:800;letter-spacing:-.03em;color:${p.ink};background:${K.a(p.back, .82)};padding:.12em .34em .16em`, K.W * .78, 1);
  const s = p.sub ? K.text(hold, p.sub, K.U * 4.3, `font-weight:500;color:${K.on(p.color)};background:${p.color};padding:.28em .66em .34em`, K.W * .78, 1) : null;
  return (t, v) => {
    bar.style.transform = `scaleY(${K.at(v, 0, .35, 'expo')})`;
    const d = left ? -1 : 1;
    K.put(n, { x: d * K.mix(n.offsetWidth * 1.05, 0, K.at(v, .18, .55, 'expo')) });
    if (s) K.put(s, { x: d * K.mix(s.offsetWidth * 1.05, 0, K.at(v, .32, .55, 'expo')) });
  };
}
