/* offline support: the page and data are fetched fresh when online, the last copy is used offline */
const CACHE = "bsic-booking-v2";
const CORE = ["./", "index.html", "staff.html", "data.json", "manifest.webmanifest", "icons/icon-192.png", "icons/icon-512.png",
  "center-aerial.jpg", "center-star.png", "moe-logo.png", "oq-logo.png", "robot3.png", "robot4.png"];
self.addEventListener("install", e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(CORE)).then(() => self.skipWaiting())); });
self.addEventListener("activate", e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener("fetch", e => {
  const req = e.request; if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;
  const fresh = req.mode === "navigate" || /\/(index\.html|staff\.html|data\.json)$/.test(url.pathname) || url.pathname.endsWith("/");
  if (fresh) {
    e.respondWith(fetch(req).then(r => { const copy = r.clone(); caches.open(CACHE).then(c => c.put(url.pathname.endsWith("data.json") ? "data.json" : req, copy)); return r; })
      .catch(() => caches.match(url.pathname.endsWith("data.json") ? "data.json" : req).then(r => r || caches.match("index.html"))));
  } else {
    e.respondWith(caches.match(req).then(r => r || fetch(req).then(n => { const copy = n.clone(); caches.open(CACHE).then(c => c.put(req, copy)); return n; })));
  }
});
