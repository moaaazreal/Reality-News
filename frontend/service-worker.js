/* Reality News — Service Worker
   Role: website shell + static asset cache + offline fallback.
   (News/archive data caching is IndexedDB's job — api.js) */

const CACHE_NAME = "reality-news-shell-v1.5.0";
/* Dec 23 archive-only redesign: shell = archive pages (+ old news URLs are
   redirect stubs kept so cached clients don't break). REALIGORA = merged
   events+topics page. */
const SHELL_ASSETS = [
  "./", "./index.html", "./offline.html", "./404.html",
  "./archive/index.html", "./archive/realigora.html", "./archive/topic.html",
  "./archive/event.html", "./archive/timelines.html",
  "./archive/timeline.html", "./archive/years.html", "./archive/year.html",
  "./archive/decade.html",
  "./about.html", "./contact.html", "./editorial-policy.html", "./privacy-policy.html",
  "./terms.html", "./advertising.html", "./corrections.html", "./signin.html",
  "./favicon.svg", "./favicon.ico", "./assets/js/ad-shield.js", "./assets/icons/icon-192.png", "./assets/icons/icon-512.png", "./auth/callback.html",
  "./my-library.html", "./my-activity.html", "./profile.html",
  "./assets/css/style.css",
  "./assets/js/config.js", "./assets/js/db.js", "./assets/js/api.js",
  "./assets/js/user.js", "./assets/js/ui.js", "./assets/js/main.js", "./assets/js/archive.js"
];

self.addEventListener("install", (e) => {
  e.waitUntil(
    caches.open(CACHE_NAME).then((c) => c.addAll(SHELL_ASSETS).catch(() => {})).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);

  /* Skip: ads, external scripts, data JSON (IndexedDB flow handles it) */
  if (url.pathname.includes("/data/") || url.pathname.endsWith(".json")) return;
  if (!url.origin.includes(self.location.origin)) return;

  /* Static assets: cache-first */
  if (url.pathname.includes("/assets/")) {
    e.respondWith(
      caches.match(e.request).then((hit) => hit || fetch(e.request).then((res) => {
        const copy = res.clone();
        caches.open(CACHE_NAME).then((c) => c.put(e.request, copy));
        return res;
      }))
    );
    return;
  }

  /* Pages: network-first, offline fallback */
  if (e.request.mode === "navigate") {
    e.respondWith(
      fetch(e.request)
        .then((res) => {
          const copy = res.clone();
          caches.open(CACHE_NAME).then((c) => c.put(e.request, copy));
          return res;
        })
        .catch(() => caches.match(e.request).then((hit) => hit || caches.match("./offline.html")))
    );
  }
});
