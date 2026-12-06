#!/usr/bin/env python3
"""
Шлюз входа в DSH web.

DSH при старте печатает одноразовую ссылку с токеном и требует её для
первого входа. Этот сервис читает текущий токен из файла и отдаёт
редирект на /?token=... — портал ведёт на /go, а браузер получает cookie.

Слушает только внутреннюю сеть compose.
"""
import http.server
import urllib.parse

TOKEN_FILE = "/run/dsh-token"


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        try:
            with open(TOKEN_FILE, encoding="utf-8") as fh:
                token = fh.read().strip()
        except OSError:
            token = ""

        if not token:
            self.send_error(503, "dsh is starting")
            return

        self.send_response(302)
        self.send_header("Location", "/?token=" + urllib.parse.quote(token))
        self.end_headers()

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} {fmt % args}", flush=True)


if __name__ == "__main__":
    http.server.ThreadingHTTPServer(("0.0.0.0", 8091), Handler).serve_forever()
