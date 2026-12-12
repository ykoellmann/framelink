// Minimal service worker — enables PWA "Add to Home Screen". Pages are network-first so an update shows up at once.
const CACHE = "framelink-v2";
const OFFLINE = ["/", "/static/icon-192.png"];

self.addEventListener("install", e => {
  self.skipWaiting();
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(OFFLINE)));
});

self.addEventListener("activate", e =>
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))))
);

self.addEventListener("fetch", e => {
  if (e.request.url.includes("/api/")) {
    e.respondWith(fetch(e.request).catch(() => new Response("{}", { headers: { "Content-Type": "application/json" }})));
  } else {
    // Network first, the cache only as a fallback when the frame is unreachable
    e.respondWith(fetch(e.request).then(r => {
      const copy = r.clone();
      caches.open(CACHE).then(c => c.put(e.request, copy)).catch(() => {});
      return r;
    }).catch(() => caches.match(e.request)));
  }
});
