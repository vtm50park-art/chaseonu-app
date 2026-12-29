// 화면 전환 1: 색 판 세 장이 비스듬히 쓸고 지나간다. 가운데 때에 화면이 다 덮인다
(root, p, K) => {
  const W = K.W * 1.9, cs = [p.color2, p.ink, p.color].map((c, i) => K.el(root, `position:absolute;top:-10%;height:120%;width:${W}px;left:${(K.W - W) / 2}px;background:${c}`));
  const x = p.text ? K.text(cs[2], p.text, K.U * 14, `position:absolute;left:50%;top:50%;font-weight:900;color:${K.on(p.color)}`, K.W * .8, 1) : null;
  return (t, v, sec) => cs.forEach((c, i) => { const k = t / sec, d = .07 * i, a = K.at(k, d, .36, 'io'), b = K.at(k, .5 + (2 - i) * .07, .36, 'io'); c.style.transform = `translateX(${(-(1 - a) + b) * (K.W + W) / 2 * 1.12}px) skewX(-12deg)`; if (x && i === 2) x.style.transform = 'translate(-50%,-50%) skewX(12deg)'; });
}
