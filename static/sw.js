/* 차선우 특보 service worker — 앱 껍데기(정적 파일)만 다룬다.
   /api/ 와 대화는 절대 캐시하지 않는다. 정적 파일도 늘 네트워크 먼저(수정 즉시 반영), 끊겼을 때만 저장본. */
// 판 번호는 서버 한 곳(server.py APP_VER) — 등록 주소 /sw.js?v=<판> 에서 읽는다. 판이 바뀌면 캐시 이름이 바뀌어 옛 판 껍데기를 지운다
const VER = new URL(self.location.href).searchParams.get("v") || "0";
const CACHE = "chaseonu-shell-v" + VER;
const SHELL = ["/", "/app.css?v=" + VER, "/app.js?v=" + VER, "/room.css?v=" + VER, "/room.js?v=" + VER, "/photo.js?v=" + VER, "/fonts/pretendard.css", "/manifest.json", "/noise.png", "/favicon.ico", "/vtm-logo-bg.svg",
  "/icons/face-96.png", "/icons/face-512.png", "/icons/emblem-192.png", "/icons/emblem-512.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const req = e.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/")) return; // 대화·설정은 언제나 서버로 바로
  e.respondWith(
    fetch(req).then((res) => {
      if (res.ok && res.type === "basic") {
        const copy = res.clone();
        caches.open(CACHE).then((c) => c.put(req, copy));
      }
      return res;
    }).catch(() => caches.match(req).then((r) => r || caches.match("/")))
  );
});
