// 꾸밈을 화면에 입힌다. 화면이 그려지기 전에 먼저 돌고, 그 뒤로는 값이 바뀔 때마다 다시 입힌다.
// 어떤 색·어떤 그림이 와도 글자 대비가 4.5 아래로 내려가지 않게 색과 덮개를 스스로 맞춘다.
(function () {
  const D = window.HOUSE_LOOKS, root = document.documentElement;
  const plain = new URLSearchParams(location.search).has('plain');
  const deviceLight = matchMedia('(prefers-color-scheme: light)');
  const sheet = 'adoptedStyleSheets' in document ? new CSSStyleSheet() : null;
  if (sheet) document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
  let look = structuredClone(D.default), seen = null, seenKey = '', turn = 0, watch = 0;

  const hex = s => {
    s = String(s || '').trim(); let m;
    if ((m = s.match(/^#?([0-9a-f]{3})$/i))) return [...m[1]].map(c => parseInt(c + c, 16));
    if ((m = s.match(/^#?([0-9a-f]{6})/i))) return [0, 2, 4].map(i => parseInt(m[1].slice(i, i + 2), 16));
    return null;
  };
  const str = c => '#' + c.map(v => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, '0')).join('');
  const lum = c => { const f = c.map(v => (v /= 255) <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4); return .2126 * f[0] + .7152 * f[1] + .0722 * f[2]; };
  const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + .05) / (Math.min(x, y) + .05); };
  const mix = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t);
  // 색을 흰 쪽·검은 쪽으로 조금씩 옮겨 바탕 모두와 대비를 맞춘다.
  const fit = (c, on, want) => {
    const pole = lum(on[0]) > .18 ? [0, 0, 0] : [255, 255, 255];
    for (let t = 0; t <= 1; t += .04) { const x = mix(c, pole, t); if (on.every(b => ratio(x, b) >= want)) return x; }
    return pole;
  };
  // 배경에서 가장 거슬리는 점 위에 바탕색을 얼마나 덮어야 글자가 읽히나.
  const veil = (texts, bg, spot) => {
    for (let a = 0; a < 1; a += .02) { const b = mix(spot, bg, a); if (texts.every(t => ratio(t, b) >= 4.7)) return a; }
    return 1;
  };
  const num = (v, lo, hi, d) => { v = parseFloat(v); return Number.isFinite(v) ? Math.max(lo, Math.min(hi, v)) : d; };
  const local = u => typeof u === 'string' && /^\/(?!\/)/.test(u) ? u : '';

  function clean(x) {
    // 아무도 손대지 않은 첫 값이면 이 집의 기본 꾸밈으로 연다.
    if (x && x.theme === 'dark' && !x.layout && !x.font && x.accent === '#c8a45c' && !x.css && (!x.bg || x.bg.kind === 'none')) x = { ...x, ...D.default, name: x.name, greeting: x.greeting, avatar: x.avatar };
    const d = D.default, b = Object.assign({}, d.bg, x && x.bg), o = Object.assign({}, d, x || {});
    if (o.theme === 'dark') o.theme = 'lobby'; if (o.theme === 'light') o.theme = 'day';
    if (o.theme !== 'system' && !D.themes[o.theme]) o.theme = d.theme;
    o.accent = hex(o.accent) ? str(hex(o.accent)) : '';
    let dim = parseFloat(b.dim); if (dim > 1) dim /= 100;
    b.dim = num(dim, 0, .95, 0); b.blur = num(b.blur, 0, 60, 0);
    if (!['none', 'color', 'scene', 'image', 'video'].includes(b.kind)) b.kind = b.url ? 'image' : 'scene';
    const sc0 = String(b.url).match(/^(?:\/static\/scenes\/)?([a-z]+)(?:\.svg)?$/); if (b.kind === 'scene' || (sc0 && b.url && D.scenes[sc0[1]])) { b.kind = 'scene'; b.url = sc0 && D.scenes[sc0[1]] ? `/static/scenes/${sc0[1]}.svg` : ''; }
    if ((b.kind === 'image' || b.kind === 'video') && !local(b.url)) b.kind = 'none';
    o.bg = b;
    if (!D.fonts[o.font]) o.font = d.font;
    let sc = parseFloat(o.scale); if (sc > 10) sc /= 100; o.scale = num(sc, .85, 1.35, 1);
    const old = { compact: 'tight', cozy: 'normal', comfortable: 'normal', roomy: 'wide' };
    if (!D.density[o.density]) o.density = old[o.density] || 'normal';
    o.radius = num(o.radius, 0, 32, 14);
    if (!D.motion[o.motion]) o.motion = o.motion === false || o.motion === 0 ? 'off' : 'full';
    if (!D.layout[o.layout]) o.layout = 'side';
    ['name', 'avatar', 'greeting', 'css'].forEach(k => { o[k] = String(o[k] ?? '').trim(); });
    let f0 = ''; try { f0 = localStorage.getItem('house.face') || ''; } catch (e) {} o.face = ['small', 'hide', 'big'].includes(o.face) ? o.face : ['small', 'hide', 'big'].includes(f0) ? f0 : 'small';
    o.avatar = local(o.avatar); o.name = o.name || D.who.name;
    return o;
  }
  const themeId = l => l.theme === 'system' ? (deviceLight.matches ? 'day' : 'lobby') : l.theme;

  function colors(l) {
    const t = D.themes[themeId(l)], set = (k, v) => root.style.setProperty('--' + k, v);
    const bg = hex(t.bg), up = hex(t.up), up2 = hex(t.up2), side = hex(t.side), all = [up2, up, bg, side];
    const acc = hex(l.accent) || hex(t.accent), ink = hex(t.ink), dim = fit(hex(t.dim), all, 4.7), gold = fit(acc, all, 4.7);
    const dark = [16, 13, 9], white = [255, 255, 255];
    const inOn = ratio(dark, acc) >= ratio(white, acc) ? dark : white;
    // 채운 단추는 바탕과도 구분되고, 그 위 글자도 읽혀야 한다.
    const fill = ratio(acc, up) < 1.6 ? gold : acc, fillIn = ratio(dark, fill) >= ratio(white, fill) ? dark : white;
    ['bg', 'side', 'up', 'up2', 'line', 'line2'].forEach(k => set(k, t[k]));
    set('ink', str(ink)); set('dim', str(dim)); set('gold', str(fill)); set('gold-t', str(gold));
    set('gold-in', str(ratio(fill, inOn) > ratio(fill, fillIn) ? inOn : fillIn));
    set('bad', str(fit(t.light ? [170, 52, 32] : [236, 138, 118], all, 4.7)));
    set('good', str(fit(t.light ? [40, 110, 60] : [140, 200, 150], all, 4.7)));
    root.dataset.theme = t.light ? 'light' : 'dark'; root.dataset.palette = themeId(l);
    const m = document.querySelector('meta[name="theme-color"]'); if (m) m.content = t.bg;
    // 덮개: 본 적 없는 그림이면 가장 나쁜 경우로 잡아 둔다.
    const has = l.bg.kind !== 'none' && l.bg.kind !== 'color', bad = t.light ? [0, 0, 0] : white;
    set('v-read', has ? Math.max(veil([ink, dim, gold], bg, (seen && seen.all) || bad), l.bg.dim).toFixed(2) : '1');
    set('v-name', has ? veil([ink], bg, (seen && seen.home) || bad).toFixed(2) : '0');
    set('v-home', has ? l.bg.dim.toFixed(2) : '0');
  }

  // 화면에 실제로 보이는 만큼만 잘라(cover) 가장 밝은 점(밝은 꾸밈이면 가장 어두운 점)을 찾는다.
  let pen = null;
  function spotAt(el, light, rect) {
    const n = 110, hold = document.getElementById('bg'), bx = hold.offsetLeft, vw = hold.offsetWidth, vh = hold.offsetHeight, nw = el.naturalWidth || el.videoWidth, nh = el.naturalHeight || el.videoHeight;
    if (!nw || !nh || !vw || !vh) return null;
    if (!pen) { const c = document.createElement('canvas'); c.width = c.height = n; pen = c.getContext('2d', { willReadFrequently: true }); }
    const k = Math.max(vw / nw, vh / nh), ox = (vw - nw * k) / 2, oy = (vh - nh * k) / 2 - (parseFloat(hold.style.getPropertyValue('--lift')) || 0) * vh / 100; let r = rect || { left: bx, top: 0, width: vw, height: vh };
    const wk = parseFloat(hold.style.getPropertyValue('--walk')) || 1; if (rect && wk !== 1) { const cx = bx + vw / 2, cy = vh * .54; r = { left: cx + (rect.left - cx) / wk, top: cy + (rect.top - cy) / wk, width: rect.width / wk, height: rect.height / wk }; }
    pen.fillStyle = str(hex(D.themes[themeId(look)].bg)); pen.fillRect(0, 0, n, n);
    try { const fx = n / r.width, fy = n / r.height; pen.drawImage(el, (ox + bx - r.left) * fx, (oy - r.top) * fy, nw * k * fx, nh * k * fy); } catch (e) { return null; }
    let p; try { p = pen.getImageData(0, 0, n, n).data; } catch (e) { return null; }
    let best = null, bl = light ? 2 : -1;
    for (let i = 0; i < p.length; i += 4) { const q = [p[i], p[i + 1], p[i + 2]], y = lum(q); if (light ? y < bl : y > bl) { bl = y; best = q; } }
    return best;
  }
  const union = l => { let o = null; l.forEach(n => { const r = n.getBoundingClientRect(); if (r.width < 4 || r.height < 4) return; o = o ? { left: Math.min(o.left, r.left), top: Math.min(o.top, r.top), right: Math.max(o.right, r.right), bottom: Math.max(o.bottom, r.bottom) } : { left: r.left, top: r.top, right: r.right, bottom: r.bottom }; }); return o && { ...o, width: o.right - o.left, height: o.bottom - o.top }; };
  // 글이 흐르는 기둥만 본다. 양옆의 등불과 벽은 그대로 남는다.
  const column = () => { const s = document.getElementById('stage'), r = s && s.getBoundingClientRect(); if (!r || r.width < 1000 || s.dataset.view !== 'chat') return null; const t = document.getElementById('dock').getBoundingClientRect(); return t.width ? { left: t.left - 14, top: r.top, width: t.width + 28, height: r.height } : null; };
  const box = id => { const e = document.getElementById(id), r = e && e.getBoundingClientRect(); return r && r.width > 4 && r.height > 4 ? r : null; };
  // 지금 화면에서 사진 위에 바로 놓이는 큰 글자 자리.
  const heads = () => { const s = document.getElementById('stage'), v = s && s.dataset.view; if (!v || v === 'chat') return union(document.querySelectorAll('#helloText>*')); const h = document.querySelector(`#${v} .hall h1`), g = h && document.createRange(), r = h && (g.selectNodeContents(h), g.getBoundingClientRect()); if (!r || !r.width) return null; const t = s.getBoundingClientRect().top; root.style.setProperty('--hb', Math.round(r.bottom - t + (h.closest('.page').scrollTop || 0)) + 'px'); root.style.setProperty('--hr', Math.round(r.right - s.getBoundingClientRect().left) + 'px'); return { left: r.left, top: r.top, width: r.width, height: r.height }; };
  function measure(grow) {
    let el = document.querySelector('#bg>.now'); if (!el) return; if (el.tagName === 'PICTURE') el = el.querySelector('img');
    const light = D.themes[themeId(look)].light, all0 = spotAt(el, light, column()), home0 = spotAt(el, light, heads());
    // 영상은 다음 장면이 더 밝을 수 있어 여유를 둔다.
    const far = light ? [0, 0, 0] : [255, 255, 255], room = c => el.tagName === 'VIDEO' && c ? mix(c, far, .4) : c, all = room(all0), home = room(home0);
    seen = grow && seen ? { all: worse(seen.all, all, light), home: worse(seen.home, home, light) } : { all, home };
    colors(look);
  }
  function worse(a, b, light) { return !a ? b : !b ? a : (light ? lum(b) < lum(a) : lum(b) > lum(a)) ? b : a; }

  /* 실사 사진. house/tools/photos.py 가 구워 둔 벌에서 화면에 맞는 것 하나만 받는다. 아직 없는 자리는 그림으로. */
  const PH = window.HOUSE_PHOTOS || {}, INSTEAD = { day: 'gallery' };
  const row = (name, side) => { const p = PH[name] || PH[INSTEAD[name]]; return p && (p[side] || p.w || p.m); };
  const of = (name, side) => { const p = PH[name] ? name : INSTEAD[name], k = PH[p] && PH[p][side] ? side : PH[p] && PH[p].w ? 'w' : 'm'; return (f) => Object.entries(row(name, side).s).map(([w, h]) => `/static/photos/${p}_${k}_${w}.${h[f]}.${f} ${w}w`).join(', '); };
  // 목록이나 액자에 넣을 그림 한 장. sizes 는 화면에 놓이는 폭.
  function pic(name, sizes = '320px', { side = 'w', alt = '', cls = '', eager = false, other = '' } = {}) {
    const p = row(name, side), src = other || `/static/scenes/${name}.svg`, a = `alt="${alt}" class="${cls}" decoding="async" ${eager ? 'fetchpriority="high"' : 'loading="lazy"'}`;
    if (!p) return `<img src="${src}" ${a}>`; const s = of(name, side), last = s('webp').split(', ')[0].split(' ')[0];
    return `<picture style="background:url(${p.b}) center/cover"><source type="image/avif" srcset="${s('avif')}" sizes="${sizes}"><source type="image/webp" srcset="${s('webp')}" sizes="${sizes}"><img src="${last}" ${a}></picture>`;
  }
  let room = '';
  function photoBack(name, holder) {
    const vw = holder.offsetWidth || innerWidth, vh = innerHeight, side = vw / vh < .9 ? 'm' : 'w', p = row(name, side); if (!p) return null;
    const need = Math.max(vw, vh * p.r), dpr = devicePixelRatio || 1, cap = side === 'm' ? 1080 : 1672, d = document.createElement('div');
    d.innerHTML = pic(name, Math.floor(Math.min(need, cap / dpr)) + 'px', { side, eager: true }); return d.firstElementChild;
  }

  function backdrop(l) {
    const holder = document.getElementById('bg'); if (!holder) return;
    let url = '';
    const mine = l.bg.kind === 'scene' && !l.bg.url && room && row(room, 'w') && !D.themes[themeId(l)].light ? room : '';
    if (l.bg.kind === 'scene') url = mine ? `/static/scenes/${mine}.svg` : l.bg.url || `/static/scenes/${D.themes[themeId(l)].scene}.svg`;
    else if (l.bg.kind === 'image' || l.bg.kind === 'video') url = l.bg.url;
    const tn = row(D.themes[themeId(l)].scene, 'w') || row('lobby', 'w'); root.style.setProperty('--blank', tn ? `url(${tn.b})` : 'none');
    const key = l.bg.kind + '|' + url + '|' + themeId(l);
    root.style.setProperty('--blur', l.bg.blur + 'px');
    root.dataset.bg = url ? l.bg.kind : 'none';
    if (key === seenKey) return; seenKey = key;
    const my = ++turn; clearInterval(watch); seen = null;
    if (!url) { holder.replaceChildren(); return; }
    const ph = l.bg.kind === 'scene' ? photoBack(url.slice(15, -4), holder) : null, el = ph ? ph.querySelector('img') : document.createElement(l.bg.kind === 'video' ? 'video' : 'img'), top = ph || el;
    const show = () => {
      if (my !== turn) return;
      [...holder.children].forEach(o => o.classList.toggle('now', o === top)); measure();
      [...holder.children].forEach(o => o !== top && setTimeout(() => o.remove(), 500));
      requestAnimationFrame(() => { top.classList.add('in', 'got'); });
    };
    if (l.bg.kind === 'video') {
      Object.assign(el, { muted: true, loop: true, autoplay: true, playsInline: true }); el.setAttribute('muted', '');
      el.addEventListener('loadeddata', () => {
        show(); if (matchMedia('(prefers-reduced-motion: reduce)').matches || look.motion === 'off') el.pause(); else el.play().catch(() => {});
        watch = setInterval(() => { if (document.hidden || el.paused) return; measure(true); }, 140);
      }, { once: true });
    } else { el.alt = ''; el.decoding = 'async'; el.addEventListener('load', show, { once: true }); }
    el.addEventListener('error', () => { if (my === turn) { top.remove(); root.dataset.bg = 'none'; } });
    if (!ph) el.src = url; holder.append(top); if (ph) { if (!holder.querySelector('.now')) top.classList.add('in'); if (el.complete && el.naturalWidth) show(); }
  }

  function paint() {
    const l = look;
    colors(l); backdrop(l);
    root.style.setProperty('--scale', l.scale);
    root.style.setProperty('--r', l.radius + 'px');
    root.dataset.font = l.font; root.dataset.density = l.density; root.dataset.motion = l.motion; root.dataset.layout = l.layout; root.dataset.face = l.face;
    if (sheet) try { sheet.replaceSync(l.css.replace(/@import[^;]*;?/gi, '').replace(/url\(\s*(['"]?)\s*(?:[a-z][a-z0-9+.-]*:)?\/\//gi, 'url($1about:')); } catch (e) {}
    const name = l.name; document.title = name;
    document.querySelectorAll('[data-name]').forEach(n => { n.textContent = n.dataset.say || name; n.classList.toggle('saying', !!n.dataset.say); });
    let call = D.who.call; try { call = localStorage.getItem('house.call') || call; } catch (e) {}
    document.querySelectorAll('[data-hail]').forEach(n => { n.textContent = n.dataset.say || l.greeting || `${call}, 오셨습니까?`; n.classList.toggle('saying', !!n.dataset.say); });
    document.querySelectorAll('[data-face]:not(html)').forEach(n => {
      if (n.dataset.face === 'full' && l.face !== 'big') { n.replaceChildren(); delete n.dataset.src; return; }
      const on = l.avatar || D.who[n.dataset.face || 'face'];
      if (n.dataset.src === on) return; n.dataset.src = on;
      if (n.dataset.face === 'full' && !l.avatar && row('face', 'm')) { n.innerHTML = pic('face', '(max-width:819px) min(100vw,520px), 34vw', { side: 'm', alt: '', eager: true }); n.querySelector('img').alt = name; return; }
      const i = new Image(); i.src = on; i.alt = n.dataset.face === 'full' ? name : ''; n.replaceChildren(i);
    });
    dispatchEvent(new CustomEvent('house:look', { detail: l }));
  }
  let later = 0; const again = () => { clearTimeout(later); later = setTimeout(() => measure(), 120); };
  addEventListener('resize', again);
  deviceLight.addEventListener('change', () => look.theme === 'system' && paint());

  window.houseLook = {
    plain, data: D, ratio: (a, b) => ratio(hex(a), hex(b)), clean,
    get: () => structuredClone(look), face: () => look.avatar || D.who.face,
    set(x, keep = true) { if (plain) return; look = clean(x); if (keep) try { localStorage.setItem('house.look', JSON.stringify(look)); localStorage.setItem('house.face', look.face); } catch (e) {} paint(); },
    paint, measure: again, pic, has: n => !!row(n, 'w'), own: n => !!PH[n],
    room(n) { if (n === room) return; room = n; const h = document.getElementById('bg'); const up = ['store', 'shelf', 'teach', 'archive', 'books'].includes(n); if (h) { h.style.setProperty('--lift', up ? '26' : '0'); h.classList.toggle('lift', up); } backdrop(look); again(); }
  };
  if (!plain) try { const s = JSON.parse(localStorage.getItem('house.look')); if (s) look = clean(s); } catch (e) {}
  paint();
})();
