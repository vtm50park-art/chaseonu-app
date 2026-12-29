// 자막 3: 검은 화면 창에 한 글자씩 찍힌다
(root, p, K) => {
  const box = K.el(root, `background:${K.a(p.back, .9)};border:${Math.max(1, K.U * .22)}px solid ${p.color};padding:${K.U * 3}px ${K.U * 4}px;box-shadow:${K.U * 1.2}px ${K.U * 1.2}px 0 ${p.color}`);
  const x = K.text(box, p.text, K.U * 6.6, `font-weight:600;letter-spacing:-.01em;line-height:1.45;color:${p.ink}`, K.W * .76, 4), cs = K.chars(x);
  const bar = K.el(x, `display:inline-block;width:.5em;height:.95em;background:${p.color};vertical-align:-.12em;margin-left:-.5em;transform:translateX(.58em)`, '', 'span');
  return (t, v) => {
    const n = Math.floor(K.clamp((v - .25) * 18, 0, cs.length));
    cs.forEach((c, i) => { c.style.opacity = i < n ? 1 : 0; });
    const c = cs[Math.max(0, n - 1)], a = c.getBoundingClientRect(), b = x.getBoundingClientRect(), k = b.width / x.offsetWidth || 1;
    bar.style.cssText += `;position:absolute;left:0;top:0;margin:0;transform:translate(${((n ? a.right : a.left) - b.left) / k + 2}px,${(a.top - b.top) / k + a.height / k * .1}px);opacity:${n < cs.length || v % .8 < .4 ? 1 : 0}`;
    x.style.position = 'relative';
    K.put(box, { sy: K.at(v, 0, .25, 'expo') });
  };
}
