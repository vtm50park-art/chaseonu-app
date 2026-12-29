// 화면 전환 3: 가운데서 원이 퍼져 덮고, 구멍이 열리며 다음 장면이 나온다
(root, p, K) => {
  const s = K.svg(root, 'svg', { width: K.W, height: K.H, style: 'position:absolute;inset:0' }), R = Math.hypot(K.W, K.H) / 2 * 1.04, cx = K.W / 2, cy = K.H / 2, f = [p.color2, p.color].map(c => K.svg(s, 'path', { fill: c, 'fill-rule': 'evenodd' })), o = r => r > .5 ? `M${cx - r},${cy}a${r},${r} 0 1,0 ${2 * r},0a${r},${r} 0 1,0 ${-2 * r},0Z` : '';
  return (t, v, sec) => { const k = t / sec; f.forEach((c, i) => c.setAttribute('d', o(R * K.at(k, i * .08, .38, 'io')) + o(R * K.at(k, .54 + (1 - i) * .08, .38, 'in')))); };
}
