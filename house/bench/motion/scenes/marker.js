// 자막 2: 밝은 종이 띠 위 글, 중요한 말에 형광펜이 그어진다. 글 속 [대괄호] 가 형광펜 자리
(root, p, K) => {
  const raw = p.text, x = K.text(root, raw.replace(/[[\]]/g, ''), K.U * 7.4, `font-weight:700;letter-spacing:-.03em;line-height:1.5;text-align:center;color:#151515`, K.W * .8, 3);
  const size = x.style.fontSize; x.textContent = ''; x.style.fontSize = size;
  const pens = [], line = K.el(x, 'background:#fdfcf7;box-decoration-break:clone;-webkit-box-decoration-break:clone;padding:.14em .42em .2em;box-shadow:0 .1em .5em rgba(0,0,0,.18)', '', 'span');
  raw.split(/(\[[^\]]+\])/).filter(Boolean).forEach(s => { if (s[0] !== '[') return line.append(s); const m = K.el(line, `background:linear-gradient(${K.a(p.color, .92)},${K.a(p.color, .92)}) no-repeat 0 78%/0% 46%;font-weight:900`, s.slice(1, -1), 'span'); pens.push(m); });
  return (t, v) => {
    x.style.clipPath = `inset(-20% ${100 - 100 * K.at(v, 0, .5, 'expo')}% -20% 0)`;
    pens.forEach((m, i) => { m.style.backgroundSize = 100 * K.at(v, .5 + i * .3, .45, 'io') + '% 46%'; });
  };
}
