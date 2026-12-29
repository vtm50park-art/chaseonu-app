// 낱말이 제 때에 터지는 글. p.words = [[초, 낱말], …] (없으면 박자나 고른 간격). 세 낱말씩 한 판, 판마다 앉는 모양이 다르다.
(root, p, K, beat) => {
  const ws = p.words, shots = [];
  for (let i = 0; i < ws.length;) { let n = 1, len = ws[i][1].length; while (n < 3 && i + n < ws.length && len + ws[i + n][1].length <= 9 && ws[i + n][0] - ws[i][0] < 1.6) len += ws[i + n++][1].length; shots.push(ws.slice(i, i + n)); i += n; }
  const box = K.el(root, `position:relative;width:${K.W}px;height:${K.H}px`);
  const pages = shots.map((g, k) => {
    const v = K.el(box, `position:absolute;inset:0;display:flex;flex-direction:column;justify-content:center;gap:${K.U * .5}px;align-items:${['center', 'flex-start', 'flex-end'][k % 3]};padding:0 ${K.W * .06}px;box-sizing:border-box`);
    const big = g.reduce((m, w, i) => w[1].length > g[m][1].length || i === 0 ? i : m, 0);
    return { v, from: g[0][0], to: shots[k + 1] ? shots[k + 1][0][0] : 1e9, items: g.map((w, i) => {
      const main = i === big, solid = main && k % 2 === 1;
      const x = K.text(v, w[1], K.U * (main ? 27 : 14), `font-weight:${main ? 900 : 600};letter-spacing:-.045em;line-height:1.02;color:${solid ? K.on(p.color) : main ? p.color : p.ink};${solid ? `background:${p.color};padding:.04em .16em .08em;` : ''}${!main && k % 3 === 2 ? `color:transparent;-webkit-text-stroke:${K.U * .28}px ${p.ink};` : ''}`, K.W * .88, 1);
      return { x, at: w[0], main, side: (k + i) % 2 ? 1 : -1 };
    }) };
  });
  return t => pages.forEach(g => {
    g.v.style.visibility = t >= g.from - .001 && t < g.to ? 'visible' : 'hidden';
    g.items.forEach(({ x, at, main, side }) => {
      const a = K.at(t, at, .16, 'back'), b = beat(t);
      x.style.visibility = t >= at - .001 && t < g.to ? 'visible' : 'hidden';
      K.put(x, main ? { s: K.mix(1.55, 1, a) * (1 + .035 * b), r: K.mix(side * -5, 0, a), o: K.at(t, at, .05, 'line') } : { x: K.mix(side * K.U * 26, 0, K.at(t, at, .2, 'expo')), o: K.at(t, at, .06, 'line') });
    });
  });
}
