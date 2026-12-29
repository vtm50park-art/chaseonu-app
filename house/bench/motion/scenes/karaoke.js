// 자막 1: 말하는 낱말만 색 칸으로 짚어 간다
(root, p, K) => {
  const x = K.text(root, p.words.map(w => w[1]).join(' '), K.U * 8.2, `font-weight:800;letter-spacing:-.025em;line-height:1.42;text-align:center;color:${p.ink};text-shadow:0 0 ${K.U * .8}px rgba(0,0,0,.85),0 ${K.U * .3}px ${K.U * .5}px rgba(0,0,0,.7)`, K.W * .86, 2);
  const ws = K.words(x);
  ws.forEach(w => { w.style.padding = '.02em .18em .06em'; w.style.margin = '0 -.1em'; w.style.borderRadius = '.2em'; });
  const at = p.words.flatMap(w => w[1].split(/\s+/).filter(Boolean).map((_, i) => w[0] + i * .12));
  return t => ws.forEach((w, i) => {
    const on = t >= at[i] - .001 && (i + 1 >= ws.length || t < at[i + 1]), done = t >= at[i];
    w.style.background = on ? p.color : 'transparent'; w.style.color = on ? K.on(p.color) : p.ink; w.style.textShadow = on ? 'none' : ''; w.style.opacity = done ? 1 : .45;
    K.put(w, { s: on ? K.mix(.92, 1.06, K.at(t, at[i], .12, 'back')) : 1 });
  });
}
