// 막대 그래프: 바닥에서 차례로 자라고 값이 따라 오른다. 가장 큰 것(또는 pick)만 색
(root, p, K) => {
  const R = p.rows, top = Math.max(...R.map(r => r[1])), pick = p.pick ?? R.findIndex(r => r[1] === top), w = K.W * .84, h = Math.min(K.H * .42, w * .8), d = Math.max(...R.map(r => K.deci(r[1])));
  const box = K.el(root, `width:${w}px`), head = p.text ? K.text(box, p.text, K.U * 7, `font-weight:800;letter-spacing:-.03em;color:${p.ink};margin-bottom:${K.U * 4}px`, w, 2) : null;
  const row = K.el(box, `height:${h}px;display:flex;align-items:flex-end;gap:${w * .22 / R.length}px;border-bottom:${Math.max(1, K.U * .3)}px solid ${K.a(p.ink, .6)}`);
  const cols = R.map((r, i) => { const c = K.el(row, 'flex:1 1 0;min-width:0;height:100%;display:flex;flex-direction:column;justify-content:flex-end;align-items:center'); return { v: K.text(c, K.num(r[1], d) + (p.unit || ''), K.U * 5, `font-weight:800;color:${i === pick ? p.color : p.ink};margin-bottom:.25em;white-space:nowrap;font-variant-numeric:tabular-nums`, w / R.length * 1.05, 1), b: K.el(c, `width:100%;background:${i === pick ? p.color : K.a(p.ink, .5)};border-radius:${K.U * .8}px ${K.U * .8}px 0 0`), n: r[1], h: r[1] / top * h * .82 }; });
  const names = K.el(box, `display:flex;gap:${w * .22 / R.length}px;margin-top:${K.U * 1.6}px`);
  R.forEach((r, i) => { const c = K.el(names, 'flex:1 1 0;min-width:0;display:flex;justify-content:center;text-align:center'); K.text(c, r[0], K.U * 4, `font-weight:${i === pick ? 800 : 500};color:${p.ink}`, w / R.length * .98, 2); });
  return (t, v) => {
    if (head) K.put(head, { o: K.at(v, 0, .4), x: K.mix(-K.U * 3, 0, K.at(v, 0, .5)) });
    cols.forEach((c, i) => { const k = K.at(v, .25 + i * .12, .8, 'expo'); c.b.style.height = c.h * k + 'px'; c.v.textContent = K.num(c.n * k, d) + (p.unit || ''); c.v.style.opacity = K.at(v, .25 + i * .12, .2); });
  };
}
