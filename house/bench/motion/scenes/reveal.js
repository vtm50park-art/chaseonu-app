// 차분한 제목 등장: 가는 줄이 그어지고 글이 줄 뒤에서 한 글자씩 올라온다
(root, p, K) => {
  const box = K.el(root, `display:flex;flex-direction:column;align-items:center;text-align:center;gap:${K.U * 2.4}px`);
  const top = p.kicker ? K.text(box, p.kicker, K.U * 3.6, `font-weight:500;letter-spacing:.32em;color:${p.color};padding-left:.32em`, K.W * .84, 1) : null;
  const l1 = K.el(box, `height:${Math.max(1, K.U * .22)}px;width:${K.W * .5}px;background:${p.color}`);
  const hold = K.el(box, 'overflow:hidden;padding:0 .1em'), x = K.text(hold, p.text, K.U * 12.5, `font-weight:300;letter-spacing:-.02em;line-height:1.2;color:${p.ink}`, K.W * .86, 2);
  const cs = K.chars(x), l2 = K.el(box, `height:${Math.max(1, K.U * .22)}px;width:${K.W * .5}px;background:${p.color}`);
  const sub = p.sub ? K.text(box, p.sub, K.U * 4.4, `font-weight:400;color:${p.ink}`, K.W * .8, 2) : null;
  return (t, v) => {
    for (const l of [l1, l2]) l.style.transform = `scaleX(${K.at(v, 0, .8, 'expo')})`;
    cs.forEach((c, i) => K.put(c, { y: K.mix(K.U * 18, 0, K.at(v, .25 + i * .035, .7, 'expo')) }));
    if (top) { top.style.opacity = K.at(v, .1, .6); top.style.letterSpacing = K.mix(.6, .32, K.at(v, .1, 1, 'expo')) + 'em'; }
    if (sub) K.put(sub, { o: K.at(v, .8, .6), y: K.mix(K.U * 1.5, 0, K.at(v, .8, .6)) });
  };
}
