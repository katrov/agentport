// agentport service worker: свежая оболочка с сети + офлайн-фолбэк из кеша.
// Имя кеша меняется при обновлении стратегии/оболочки — старые ассеты удаляются.
const CACHE = "agentport-v3";
const CORE = ["/", "/manifest.json", "/icon-192.png", "/icon-512.png"];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE)
      .then((cache) => cache.addAll(CORE))
      .catch(() => {})
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

async function fresh(req) {
  const res = await fetch(req, {cache: "no-store"});
  if (res && res.ok) {
    const copy = res.clone();
    const url = new URL(req.url);
    const key = req.mode === "navigate" && url.pathname === "/" ? "/" : req;
    caches.open(CACHE).then((cache) => cache.put(key, copy)).catch(() => {});
  }
  return res;
}

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/") || url.pathname === "/sw.js") return;

  event.respondWith((async () => {
    try {
      return await fresh(req);
    } catch (e) {
      const hit = await caches.match(req);
      if (hit) return hit;
      if (req.mode === "navigate") {
        const shell = await caches.match("/");
        if (shell) return shell;
      }
      throw e;
    }
  })());
});

// Web Push: VAPID-ключи и отправка на waiting/done (см. /api/push/*).
self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch (e) {
    /* ignore */
  }
  const title = data.title || "agentport";
  const options = {
    body: data.body || "Агент ждёт ответа",
    icon: "/icon-192.png",
    badge: "/icon-192.png",
    tag: data.tag || "agentport",
    data: { url: data.url || "/" },
  };
  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const raw = (event.notification.data && event.notification.data.url) || "/";
  const url = typeof raw === "string" && raw.charAt(0) === "/" && !raw.startsWith("//") ? raw : "/";
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((list) => {
      for (const client of list) {
        let pathname = "";
        try { pathname = new URL(client.url).pathname; } catch (e) { continue; }
        if (client.url.startsWith(self.location.origin) &&
            (pathname === "/" || pathname === "/index.html") && "focus" in client) {
          // Не уводим весь портал на внутреннюю страницу: открываем её
          // в панели workspace, чтобы сайдбар остался на месте.
          if (url !== "/") client.postMessage({ type: "agentport:open-url", url });
          return client.focus();
        }
      }
      // Если портал закрыт, открываем приложение с сайдбаром и параметром open;
      // workspace откроет целевую страницу в панели.
      const target = url === "/" ? "/" : "/?open=" + encodeURIComponent(url);
      if (self.clients.openWindow) return self.clients.openWindow(target);
    })
  );
});
