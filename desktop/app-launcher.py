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
import shutil
import subprocess
import urllib.parse

BROWSER = (
    shutil.which("google-chrome")
    or shutil.which("google-chrome-stable")
    or shutil.which("chromium")
    or shutil.which("chromium-browser")
)

APPS = {
    "cursor": ["/usr/bin/cursor", "--no-sandbox", "/workspace"],
    "antigravity": ["/usr/bin/antigravity", "--no-sandbox", "/workspace"],
}
if BROWSER:
    APPS["browser"] = [
        BROWSER,
        "--no-sandbox",
        "--new-window",
        "--no-first-run",
        "--no-default-browser-check",
    ]

SESSION_ENV = "DISPLAY=:1 XAUTHORITY=/config/.XDG/Xauthority HOME=/config"


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        url = urllib.parse.urlparse(self.path)

        if url.path != "/launch":
            self.send_error(404)
            return

        query = urllib.parse.parse_qs(url.query)
        app = (query.get("app") or ["desktop"])[0]
        target = (query.get("url") or [""])[0].strip()

        parts = list(APPS.get(app, []))
        if app == "browser" and parts:
            if target:
                parsed = urllib.parse.urlparse(target)
                if (parsed.scheme not in ("http", "https")
                        or not parsed.netloc
                        or len(target) > 2000
                        or "\n" in target):
                    target = ""
            parts.append(target or "about:blank")

        if parts:
            cmd = " ".join(shlex.quote(part) for part in parts)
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
