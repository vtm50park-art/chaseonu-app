// 목록: 번호가 하나씩 톡 켜지고 글이 따라온다
(root, p, K) => {
  const box = K.el(root, `width:${K.W * .84}px;display:flex;flex-direction:column;gap:${K.U * 3}px`), head = p.text ? K.text(box, p.text, K.U * 9, `font-weight:900;letter-spacing:-.04em;color:${p.color};margin-bottom:${K.U * 1.5}px`, K.W * .84, 2) : null;
  const rows = p.items.map((s, i) => { const r = K.el(box, `display:flex;align-items:center;gap:${K.U * 3.4}px`), n = K.el(r, `flex:none;width:${K.U * 9}px;height:${K.U * 9}px;border-radius:50%;background:${p.color};color:${K.on(p.color)};font-weight:900;font-size:${K.U * 5}px;display:grid;place-items:center;line-height:1`, i + 1), x = K.text(r, s, K.U * 6, `font-weight:600;letter-spacing:-.02em;color:${p.ink}`, K.W * .84 - K.U * 13, 2); return { n, x }; });
  return (t, v) => { if (head) K.put(head, { o: K.at(v, 0, .35), y: K.mix(-K.U * 3, 0, K.at(v, 0, .5)) }); rows.forEach((r, i) => { const a = .35 + i * .4; K.put(r.n, { s: K.at(v, a, .35, 'back') }); K.put(r.x, { x: K.mix(K.U * 7, 0, K.at(v, a + .1, .45, 'expo')), o: K.at(v, a + .1, .25) }); }); };
}
