/* ULTRAKILL Web Offline Shell Service Worker */
const SHELL_CACHE = "ultrakill-shell-v1";

self.addEventListener("install", (event) => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== SHELL_CACHE).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("message", (event) => {
  const data = event.data || {};
  if (data.type === "CACHE_SHELL" && Array.isArray(data.urls)) {
    event.waitUntil(
      (async () => {
        const cache = await caches.open(SHELL_CACHE);
        let ok = 0;
        for (const u of data.urls) {
          try {
            const resp = await fetch(u, { cache: "no-store" });
            if (resp && resp.ok) {
              await cache.put(u, resp.clone());
              ok++;
            }
          } catch (_) {}
        }
        if (event.source && typeof event.source.postMessage === "function") {
          event.source.postMessage({ type: "CACHE_SHELL_DONE", count: ok, total: data.urls.length });
        }
      })()
    );
  } else if (data.type === "CLEAR_SHELL") {
    event.waitUntil(caches.delete(SHELL_CACHE));
  }
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  // Never intercept Cloudflare Functions / auth endpoints or giant chunk parts (stored in OPFS instead)
  if (url.pathname.startsWith("/api/") || /\.part\d+$/.test(url.pathname)) return;

  // Match ignoring search params for chapter launchers like /prelude/?scene=Level%200-1
  event.respondWith(
    fetch(req)
      .then((resp) => {
        if (resp && resp.ok && (resp.type === "basic" || resp.type === "cors")) {
          const clone = resp.clone();
          caches.open(SHELL_CACHE).then((cache) => cache.put(req, clone)).catch(() => {});
        }
        return resp;
      })
      .catch(async () => {
        const cache = await caches.open(SHELL_CACHE);
        const exact = await cache.match(req);
        if (exact) return exact;
        const noQuery = await cache.match(url.origin + url.pathname);
        if (noQuery) return noQuery;
        if (url.pathname.endsWith("/")) {
          const idx = await cache.match(url.origin + url.pathname + "index.html");
          if (idx) return idx;
        }
        return new Response("Offline resource not cached. Download all chapters in Settings while online.", {
          status: 503,
          statusText: "Offline",
          headers: { "Content-Type": "text/plain; charset=utf-8" }
        });
      })
  );
});
