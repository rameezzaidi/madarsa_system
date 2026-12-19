/* Madrasa Pro — Service Worker */
const VERSION = "madrasa-v3";
const PRECACHE = [
  "/offline",
  "/static/css/app.css",
  "/static/js/app.js",
  "/static/js/scan.js",
  "/static/js/jsQR.js",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
  "/static/fonts/noto-nastaliq-urdu-arabic-400-normal.woff2",
  "/static/fonts/noto-nastaliq-urdu-arabic-700-normal.woff2",
  "/static/fonts/amiri-arabic-400-normal.woff2",
  "/static/fonts/amiri-arabic-700-normal.woff2",
  "/static/fonts/orbitron-latin-500-normal.woff2",
  "/static/fonts/orbitron-latin-800-normal.woff2"
];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(VERSION).then((c) => c.addAll(PRECACHE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== location.origin || url.pathname.startsWith("/api/")) return;

  // صفحات: پہلے نیٹ ورک، نہ ہو تو آف لائن صفحہ
  if (req.mode === "navigate") {
    e.respondWith(fetch(req).catch(() => caches.match("/offline")));
    return;
  }
  // سٹیٹک فائلیں: پہلے کیش
  if (url.pathname.startsWith("/static/")) {
    e.respondWith(
      caches.match(req).then((hit) => hit || fetch(req).then((res) => {
        const copy = res.clone();
        caches.open(VERSION).then((c) => c.put(req, copy));
        return res;
      }))
    );
  }
});
