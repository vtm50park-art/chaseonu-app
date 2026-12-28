// 앱 아이콘(차선우 엠블럼)·아이폰 시작 그림을 다시 굽는다(개발용, 5판 「앱 여는 장면」).
// 쓰는 법: (tools/chaseonu-app 에서) node scripts/make_launch_art.js
//   → static/icons/emblem-192.png · emblem-512.png · emblem-maskable-512.png · emblem-180.png(apple-touch-icon)
//   → static/icons/splash-<W>x<H>-<해시>.png 4장(아이폰 시작 그림) + index.html 의 이름 갈아 끼우기
// 재료: static/vtm-logo-bg.svg(공식 로고 원본, 육각 V 부분만 잘라 씀) + static/icons/face-512.png(원본 얼굴, 확대 없음).
// 시작 그림 = 실제 앱 「앱 여는 장면」 긴 판의 0초 장면(로고가 옅게 뜬 어두운 바탕) — 휴대폰이 그리는 시작 화면에서
// 앱 첫 장면으로 끊김 없이 이어지게. 이 스크립트는 정적 파일만 내주는 작은 서버를 띄우고 /api/ 는 답하지 않는다.
const { chromium } = require("playwright");
const http = require("http");
const fs = require("fs");
const path = require("path");
const crypto = require("crypto");

const APP = path.resolve(__dirname, "..");
const STATIC = path.join(APP, "static");
const ICONS = path.join(STATIC, "icons");
const TYPES = { ".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "text/javascript", ".svg": "image/svg+xml",
  ".png": "image/png", ".json": "application/json", ".woff2": "font/woff2", ".ico": "image/x-icon" };

function serve() {
  return new Promise((resolve) => {
    const srv = http.createServer((req, res) => {
      const u = new URL(req.url, "http://x");
      if (u.pathname.startsWith("/api/")) return; // 답하지 않음 → 여는 장면이 그대로 남는다
      let f = path.join(STATIC, decodeURIComponent(u.pathname === "/" ? "/index.html" : u.pathname));
      if (!f.startsWith(STATIC) || !fs.existsSync(f)) { res.writeHead(404); return res.end(); }
      res.writeHead(200, { "Content-Type": TYPES[path.extname(f)] || "application/octet-stream" });
      fs.createReadStream(f).pipe(res);
    });
    srv.listen(0, "127.0.0.1", () => resolve(srv));
  });
}

const logo = fs.readFileSync(path.join(STATIC, "vtm-logo-bg.svg"), "utf8")
  .replace(/viewBox="[^"]*"/, 'viewBox="77 -8 196 196"').replace(/ width="350" height="340"/, ' width="100%" height="100%"');
const faceUri = "data:image/png;base64," + fs.readFileSync(path.join(ICONS, "face-512.png")).toString("base64");

// 엠블럼: 어두운 남색 바탕 + 가운데 청록 빛 + VTM 육각 V(로고 결) + 오른쪽 아래 얼굴 원(청록 테, 폭 54% —
// 홈 화면 60px 에서도 얼굴이 보이게 검수 B2 하1 로 42% → 54%).
// maskable 은 안드로이드가 원·둥근 네모로 잘라도 그림이 안 잘리게 가운데 64% 안에만 그린다.
function emblemHtml(size, kind) {
  const safe = kind === "maskable" ? 0.64 : 0.86;
  const box = size * safe;
  const radius = kind === "any" ? "22%" : "0";
  return `<!doctype html><html><head><meta charset="utf-8"><style>
  html,body{margin:0;background:transparent}
  .ic{position:relative;width:${size}px;height:${size}px;border-radius:${radius};overflow:hidden;
    background:radial-gradient(60% 60% at 50% 44%, rgba(0,202,194,.22), rgba(110,139,255,.08) 55%, rgba(0,0,0,0) 80%),
      linear-gradient(170deg,#121A2E 0%,#0B0F17 50%,#070A11 100%)}
  .ic::after{content:"";display:${kind === "any" ? "block" : "none"};position:absolute;inset:0;border-radius:${radius};box-shadow:inset 0 0 0 ${Math.max(1, size / 160)}px rgba(169,184,255,.16)}
  .box{position:absolute;left:${(size - box) / 2}px;top:${(size - box) / 2}px;width:${box}px;height:${box}px}
  .hex{position:absolute;left:2%;top:0;width:66%;height:66%;filter:drop-shadow(0 0 ${size / 40}px rgba(0,252,241,.55))}
  .face{position:absolute;right:1%;bottom:1%;width:54%;height:54%;border-radius:50%;overflow:hidden;
    box-shadow:0 0 0 ${size / 64}px #0B0F17, 0 0 0 ${size / 64 + size / 90}px #00E4D9, 0 0 ${size / 18}px rgba(0,252,241,.55)}
  .face img{display:block;width:100%;height:100%;object-fit:cover}
  </style></head><body><div class="ic"><div class="box"><div class="hex">${logo}</div>
  <div class="face"><img src="${faceUri}"></div></div></div></body></html>`;
}

const SPLASHES = [[375, 667, 2], [390, 844, 3], [393, 852, 3], [430, 932, 3]];

(async () => {
  const b = await chromium.launch();
  try {
    for (const [name, size, kind, omitBg] of [["emblem-192.png", 192, "any", true], ["emblem-512.png", 512, "any", true],
      ["emblem-maskable-512.png", 512, "maskable", false], ["emblem-180.png", 180, "full", false]]) {
      const p = await b.newPage({ viewport: { width: size, height: size }, deviceScaleFactor: 1 });
      await p.setContent(emblemHtml(size, kind));
      await p.waitForTimeout(150);
      await p.screenshot({ path: path.join(ICONS, name), omitBackground: omitBg, clip: { x: 0, y: 0, width: size, height: size } });
      await p.close();
      console.log("icon", name);
    }
    const srv = await serve();
    const base = `http://127.0.0.1:${srv.address().port}`;
    let html = fs.readFileSync(path.join(STATIC, "index.html"), "utf8");
    for (const [w, h, dpr] of SPLASHES) {
      const p = await b.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: dpr, isMobile: true, hasTouch: true });
      await p.goto(`${base}/?splash=full`, { waitUntil: "load" });
      await p.evaluate(() => document.fonts.ready);
      await p.evaluate(() => document.getAnimations().forEach((a) => { a.pause(); a.currentTime = 0; }));
      await p.waitForTimeout(100);
      const buf = await p.screenshot();
      await p.close();
      const W = w * dpr, H = h * dpr;
      const tag = crypto.createHash("sha256").update(buf).digest("hex").slice(0, 8);
      for (const old of fs.readdirSync(ICONS)) if (old.startsWith(`splash-${W}x${H}-`)) fs.unlinkSync(path.join(ICONS, old));
      const name = `splash-${W}x${H}-${tag}.png`;
      fs.writeFileSync(path.join(ICONS, name), buf);
      html = html.replace(new RegExp(`/icons/splash-${W}x${H}(-[0-9a-f]{8})?\\.png`, "g"), `/icons/${name}`);
      console.log("splash", name);
    }
    fs.writeFileSync(path.join(STATIC, "index.html"), html);
    srv.close();
  } finally {
    await b.close();
  }
})().catch((e) => { console.error(e); process.exit(1); });
