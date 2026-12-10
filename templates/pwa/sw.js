/* CarFlow service worker (rendered by project.pwa.service_worker).
 *
 * - Pages: network first; when the network fails, the cached offline page.
 * - Static files: stale-while-revalidate.
 * - Private files (/media/), APIs, admin, auth and non-GET requests are
 *   never cached: data is always read live from the server.
 * - Web Push: shows notifications and opens their link on click.
 */
const CONFIG = {{ config|safe }};
const CACHE = "carflow-" + CONFIG.version;

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE)
      .then((cache) => cache.addAll(CONFIG.precache))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys.filter((key) => key.startsWith("carflow-") && key !== CACHE).map((key) => caches.delete(key))
      ))
      .then(() => self.clients.claim())
  );
});

// The page asks for a fresh offline page after the language changes.
self.addEventListener("message", (event) => {
  if (event.data === "refresh-offline") {
    event.waitUntil(caches.open(CACHE).then((cache) => cache.add(CONFIG.offlineUrl)));
  }
});

function isBypassed(url) {
  return url.pathname.includes("/api/") || CONFIG.bypassPrefixes.some((prefix) => url.pathname.startsWith(prefix));
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || isBypassed(url)) return;

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(() =>
        caches.match(CONFIG.offlineUrl).then((cached) => cached || Response.error())
      )
    );
    return;
  }

  if (url.pathname.startsWith(CONFIG.staticUrl)) {
    event.respondWith(
      caches.open(CACHE).then((cache) =>
        cache.match(request).then((cached) => {
          const network = fetch(request)
            .then((response) => {
              if (response.ok) cache.put(request, response.clone());
              return response;
            })
            .catch(() => cached);
          return cached || network;
        })
      )
    );
  }
});

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch (error) {
    data = { body: event.data ? event.data.text() : "" };
  }
  const title = data.title || "CarFlow";
  event.waitUntil(
    self.registration.showNotification(title, {
      body: data.body || "",
      icon: CONFIG.defaultIcon,
      badge: CONFIG.badgeIcon,
      tag: data.tag || undefined,
      renotify: Boolean(data.tag),
      lang: data.lang || undefined,
      dir: data.dir || "auto",
      data: { url: data.url || "/" },
    })
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const target = new URL((event.notification.data && event.notification.data.url) || "/", self.location.origin);
  if (target.origin !== self.location.origin) return;
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
      for (const client of windows) {
        if (client.url === target.href && "focus" in client) return client.focus();
      }
      return self.clients.openWindow(target.href);
    })
  );
});
