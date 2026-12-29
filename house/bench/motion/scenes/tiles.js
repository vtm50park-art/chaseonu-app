// 화면 전환 2: 네모 타일이 물결처럼 뒤집히며 덮고 다시 걷힌다
(root, p, K) => {
  const n = K.W < K.H ? 6 : 10, z = K.W / n, m = Math.ceil(K.H / z), box = K.el(root, 'position:absolute;inset:0;overflow:hidden'), all = [];
  for (let y = 0; y < m; y++) for (let x = 0; x < n; x++) all.push([K.el(box, `position:absolute;left:${x * z - .5}px;top:${y * z - .5}px;width:${z + 1}px;height:${z + 1}px;background:${(x + y) % 2 ? p.color : K.shade(p.color, -.12)}`), (x / n + y / m) / 2]);
  return (t, v, sec) => { const k = t / sec; all.forEach(([c, d]) => { const a = K.at(k, d * .22, .22, 'io'), b = K.at(k, .56 + d * .22, .22, 'io'); K.put(c, { s: b > 0 ? 1 - b : a, r: b > 0 ? 90 * b : -90 * (1 - a) }); }); };
}
