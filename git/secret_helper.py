#!/usr/bin/env python3
"""Доверенный helper для входа gh/glab по токену из «Секретов и подключений».

Power читает выбранный секрет и передаёт токен сюда по внутренней сети
net_power. Helper работает с общим HOME, но не монтирует каталог secrets,
поэтому сторонние CLI не могут прочитать остальные секреты. Значение токена
не возвращается в ответе и не пишется в логи.
"""

from __future__ import annotations

import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from shared.agentport_http import same_origin
from shared.git_auth import (
    MAX_TOKEN_LEN,
    PROVIDERS,
    auth_login,
    load_git_hosts,
    redact_token,
    token_login,
    valid_host,
)

HOME = os.environ.get("HOME", "/root")
XDG_CONFIG_HOME = os.environ.get("XDG_CONFIG_HOME") or os.path.join(HOME, ".config")
GH_CONFIG_DIR = os.environ.get("GH_CONFIG_DIR") or os.path.join(XDG_CONFIG_HOME, "gh")
GLAB_CONFIG_DIR = os.environ.get("GLAB_CONFIG_DIR") or os.path.join(
    XDG_CONFIG_HOME, "glab-cli"
)
GH_HOST = os.environ.get("GH_HOST", "github.com")
GLAB_HOST = os.environ.get("GLAB_HOST", "gitlab.com")
GIT_HOSTS_FILE = os.environ.get("AGENTPORT_GIT_HOSTS", "/root/.agentport/git-hosts.json")

CONFIG_FILES = {
    "gh": os.path.join(GH_CONFIG_DIR, "hosts.yml"),
    "glab": os.path.join(GLAB_CONFIG_DIR, "config.yml"),
}
MAX_BODY = 32 * 1024


def _hosts():
    return load_git_hosts(GIT_HOSTS_FILE, GH_HOST, GLAB_HOST)


def _read_file(path):
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except FileNotFoundError:
        return None
    except OSError:
        return False


def _restore_file(path, data):
    try:
        if data is None:
            try:
                os.unlink(path)
            except FileNotFoundError:
                pass
            return
        if data is False:
            return
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(data)
        os.chmod(path, 0o600)
    except OSError:
        pass


def login_with_token(provider, host, token, allowed_hosts=None, config_files=None):
    """Выполнить вход и, при неудаче, восстановить прежний конфиг CLI."""
    if provider not in PROVIDERS:
        return False, "bad provider"
    if not valid_host(host):
        return False, "bad host"
    if allowed_hosts is None:
        allowed_hosts = _hosts()
    if host not in (allowed_hosts.get(provider) or []):
        return False, "хост не добавлен в Git · SSH для этого провайдера"
    token = (token or "").strip()
    if not token or len(token) > MAX_TOKEN_LEN:
        return False, "пустой или слишком длинный токен"

    if config_files is None:
        config_files = CONFIG_FILES
    path = config_files.get(provider)
    backup = _read_file(path) if path else None

    ok, detail = token_login(provider, host, token)
    login = auth_login(provider, host) if ok else None
    if ok and login:
        return True, {"login": login, "provider": provider, "host": host}

    if path:
        _restore_file(path, backup)
    if not ok:
        return False, redact_token(detail, token) or "CLI не смог войти по токену"
    return False, "CLI не подтвердил вход по токену; прежние учётные данные восстановлены"


class Handler(BaseHTTPRequestHandler):
    timeout = 60

    def _json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _csrf(self):
        if self.headers.get("X-Agentport") == "1" and same_origin(self.headers):
            return True
        self._json(403, {"ok": False, "error": "forbidden"})
        return False

    def do_GET(self):  # noqa: N802
        if urlparse(self.path).path == "/healthz":
            self._json(200, {"ok": True})
            return
        self._json(404, {"ok": False, "error": "not found"})

    def do_POST(self):  # noqa: N802
        if not self._csrf():
            return
        if urlparse(self.path).path != "/login":
            self._json(404, {"ok": False, "error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_BODY:
            self._json(400, {"ok": False, "error": "bad request"})
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._json(400, {"ok": False, "error": "bad json"})
            return
        if not isinstance(payload, dict):
            self._json(400, {"ok": False, "error": "bad json"})
            return
        provider = str(payload.get("provider") or "").strip()
        host = str(payload.get("host") or "").strip()
        token = payload.get("token")
        if not isinstance(token, str):
            token = ""
        ok, detail = login_with_token(provider, host, token)
        if ok:
            self._json(200, {"ok": True, **detail})
            return
        self._json(400, {"ok": False, "error": detail})

    def log_message(self, fmt, *args):
        # В строке запроса нет тела/токена; тело не логируем.
        print(f"git-auth-helper: {fmt % args}", flush=True)


def main():
    port = int(os.environ.get("AGENTPORT_GIT_AUTH_PORT", "8098"))
    bind = os.environ.get("AGENTPORT_GIT_AUTH_BIND", "0.0.0.0")
    print(f"git-auth-helper on {bind}:{port}", flush=True)
    ThreadingHTTPServer((bind, port), Handler).serve_forever()


if __name__ == "__main__":
    sys.exit(main())
