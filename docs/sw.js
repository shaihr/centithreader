const SHELL_CACHE = "centithreader-shell-v7";
const DATA_CACHE = "centithreader-data-v1";

const SHELL_ASSETS = [
  "./",
  "./index.html",
  "./index.css",
  "./app.js",
  "./manifest.webmanifest",
  "./icons/icon.svg",
  "./icons/icon-192.png",
  "./icons/icon-512.png",
  "./icons/apple-touch-icon.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(SHELL_CACHE)
      .then((cache) => cache.addAll(SHELL_ASSETS))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((k) => k !== SHELL_CACHE && k !== DATA_CACHE)
            .map((k) => caches.delete(k))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;

  const url = new URL(req.url);

  // Version manifest: network-first so updates are detected promptly when online
  if (url.pathname.endsWith("/data/version.json")) {
    event.respondWith(
      fetch(req, { cache: "no-store" })
        .then((res) => {
          if (res.ok) {
            const copy = res.clone();
            caches.open(DATA_CACHE).then((c) => c.put("./data/version.json", copy));
          }
          return res;
        })
        .catch(() => caches.open(DATA_CACHE).then((c) => c.match("./data/version.json")))
    );
    return;
  }

  // Encrypted archive: serve cached versioned hash immediately, or fetch & cache
  if (url.pathname.endsWith("/data/archive.enc")) {
    event.respondWith(
      caches.open(DATA_CACHE).then(async (cache) => {
        const exactMatch = await cache.match(req);
        if (exactMatch && url.searchParams.has("v")) {
          return exactMatch;
        }
        try {
          const fresh = await fetch(req);
          if (fresh.ok) {
            await cache.put(req, fresh.clone());
            await cache.put("./data/archive.enc", fresh.clone());
          }
          return fresh;
        } catch (err) {
          const fallback = exactMatch || (await cache.match("./data/archive.enc"));
          if (fallback) return fallback;
          throw err;
        }
      })
    );
    return;
  }

  // Google Fonts: cache-first for fast offline typography
  const isGoogleFont =
    url.hostname === "fonts.googleapis.com" || url.hostname === "fonts.gstatic.com";

  if (isGoogleFont) {
    event.respondWith(
      caches.open(SHELL_CACHE).then(async (cache) => {
        const cached = await cache.match(req);
        const networkPromise = fetch(req)
          .then((res) => {
            if (res && (res.ok || res.type === "opaque")) {
              cache.put(req, res.clone());
            }
            return res;
          })
          .catch(() => cached);
        return cached || networkPromise;
      })
    );
    return;
  }

  // App shell (HTML/CSS/JS/icons): network-first when online, instant cache fallback offline
  if (url.origin === self.location.origin) {
    event.respondWith(
      caches.open(SHELL_CACHE).then(async (cache) => {
        try {
          const fresh = await fetch(req);
          if (fresh && fresh.ok) {
            cache.put(req, fresh.clone());
          }
          return fresh;
        } catch {
          const cached = await cache.match(req);
          if (cached) return cached;
          return cache.match("./index.html");
        }
      })
    );
  }
});
