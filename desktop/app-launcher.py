#!/usr/bin/env python3
"""
Минимальный лаунчер приложений внутри desktop-контейнера.

Портал вызывает GET /launch?app=cursor, лаунчер поднимает приложение
в уже существующей X-сессии Selkies (DISPLAY=:1) от пользователя abc
и отвечает редиректом на сам рабочий стол.

Слушает только внутреннюю сеть compose; наружу порт не публикуется.
"""
import http.server
import shlex
import subprocess
import urllib.parse

APPS = {
    "cursor": ["/usr/bin/cursor", "--no-sandbox"],
    "antigravity": ["/usr/bin/antigravity", "--no-sandbox"],
}

SESSION_ENV = "DISPLAY=:1 XAUTHORITY=/config/.XDG/Xauthority HOME=/config"


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        url = urllib.parse.urlparse(self.path)

        if url.path != "/launch":
            self.send_error(404)
            return

        app = (urllib.parse.parse_qs(url.query).get("app") or ["desktop"])[0]

        if app in APPS:
            cmd = " ".join(shlex.quote(part) for part in APPS[app])
            subprocess.Popen(
                ["su", "-s", "/bin/sh", "abc", "-c",
                 f"{SESSION_ENV} setsid {cmd} >/dev/null 2>&1 &"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

        self.send_response(302)
        self.send_header("Location", "/")
        self.end_headers()

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} {fmt % args}", flush=True)


if __name__ == "__main__":
    http.server.ThreadingHTTPServer(("0.0.0.0", 8090), Handler).serve_forever()
