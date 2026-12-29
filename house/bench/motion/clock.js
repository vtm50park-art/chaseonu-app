// 시계를 집이 쥔다: 장면 코드가 보는 때(Date · performance · 타이머 · requestAnimationFrame · CSS 움직임)는 모두 __to(초) 로 옮긴 때다. 그래서 찍는 데 얼마가 걸리든 한 장도 빠지지 않는다.
(() => {
  let now = 0, n = 1, dot = null, flip = 0, raf = [], timers = [];
  const RD = Date, base = 1.7e12, born = new WeakMap(), err = [];
  class D extends RD { constructor(...a) { a.length ? super(...a) : super(base + now); } static now() { return base + now; } }
  window.Date = D;
  performance.now = () => now;
  let seed = 20260101;
  Math.random = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
  window.requestAnimationFrame = f => { raf.push([n, f]); return n++; };
  window.cancelAnimationFrame = i => { raf = raf.filter(x => x[0] !== i); };
  const later = rep => (f, ms = 0, ...a) => { timers.push({ i: n, f, a, at: now + Math.max(1, +ms || 0), rep: rep ? Math.max(1, +ms || 1) : 0 }); return n++; };
  window.setTimeout = later(false); window.setInterval = later(true);
  window.clearTimeout = window.clearInterval = i => { timers = timers.filter(x => x.i !== i); };
  const run = (f, ...a) => { try { typeof f === 'function' && f(...a); } catch (e) { err.push(String(e && e.message || e).slice(0, 200)); } };
  addEventListener('error', e => err.push(String(e.message).slice(0, 200)));
  window.__errors = err;
  window.__to = async sec => {
    const to = sec * 1000;
    for (let k = 0; k < 20000; k++) {
      const t = timers.filter(x => x.at <= to).sort((a, b) => a.at - b.at || a.i - b.i)[0];
      if (!t) break;
      now = Math.max(now, t.at);
      if (t.rep) t.at += t.rep; else timers = timers.filter(x => x !== t);
      run(t.f, ...t.a);
    }
    now = to;
    const q = raf; raf = [];
    q.forEach(x => run(x[1], now));
    if (window.__draw) run(window.__draw, sec);
    for (const a of document.getAnimations()) {
      if (!born.has(a)) born.set(a, now > 0 && a.startTime !== null && window.__ready ? now : 0);
      a.pause(); a.currentTime = now - born.get(a);
    }
    // 화면에 바뀐 것이 하나도 없으면 크롬이 새 장을 내주지 않아 찍기가 멎는다: 보이지 않는 점 하나를 늘 옮긴다
    if (!dot) { dot = document.createElement('i'); dot.style.cssText = 'position:fixed;top:0;width:2px;height:2px;background:rgba(0,0,0,.001);pointer-events:none;z-index:2147483647'; document.documentElement.append(dot); }
    dot.style.left = (flip ^= 1) * 3 + 'px';
    window.__ready = true;
    await document.fonts.ready;
    return err.length;
  };
})();
