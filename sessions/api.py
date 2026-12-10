#!/usr/bin/env python3
"""
Мини-API статуса и управления tmux-сессиями агентов.

GET  /            -> {"sessions": [...]}
POST /kill?name=  -> убить сессию (освободить память)
POST /start?name= -> создать сессию заново

Слушает только внутреннюю сеть compose, доступ идёт через Caddy + Authelia.
"""
import json
import shutil
import subprocess
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

BINARIES = {
    "claude": "claude", "codex": "codex", "qwen": "qwen", "dsh": "dsh",
    "cursor-agent": "cursor-agent", "kimi": "kimi", "devin": "devin",
    "agy": "agy", "glm": "glm", "opencode": "opencode", "omp": "omp",
    "hermes": "hermes",
    "shell": "bash",
}

SERVICES = {
    "desktop": "http://desktop:3000/",
    "dsh": "http://dsh:3080/",
    "hermes": "http://hermes:9120/",
    "files": "http://files:5000/",
    "code": "http://code:3000/",
}

ALLOWED = {
    "claude", "codex", "qwen", "dsh", "cursor-agent", "kimi",
    "devin", "agy", "glm", "opencode", "omp", "hermes", "shell",
}


def tmux(*args):
    try:
        return subprocess.run(
            ["tmux", *args], capture_output=True, text=True, timeout=10
        )
    except Exception:
        return None


def available_tools():
    found = [name for name, binary in BINARIES.items() if shutil.which(binary)]
    if "glm" in found and not shutil.which("claude"):
        found.remove("glm")
    return found


def services_status():
    status = {}
    for name, url in SERVICES.items():
        try:
            urllib.request.urlopen(url, timeout=1.5)
            status[name] = True
        except urllib.error.HTTPError:
            status[name] = True
        except Exception:
            status[name] = False
    return status


def running_sessions():
    res = tmux("list-sessions", "-F", "#{session_name}")
    if res is None or res.returncode != 0:
        return []
    return [line.strip() for line in res.stdout.splitlines() if line.strip()]


def kill_session(name):
    tmux("kill-session", "-t", name)


def start_session(name):
    if name in running_sessions():
        return
    cmd = "bash -lc '" + name + "; exec bash'"
    tmux("new-session", "-d", "-s", name, cmd)


class Handler(BaseHTTPRequestHandler):
    def _send(self, payload, status=200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        path = urlparse(self.path).path
        if path in ("/", "/api/sessions", "/api/sessions/"):
            self._send({"sessions": running_sessions(), "available": available_tools(), "services": services_status()})
            return
        self.send_error(404)

    def do_POST(self):  # noqa: N802
        url = urlparse(self.path)
        path = url.path
        if path.startswith("/api/sessions"):
            path = path[len("/api/sessions"):] or "/"

        name = (parse_qs(url.query).get("name") or [""])[0]
        if name not in ALLOWED:
            self._send({"status": "error", "message": "unknown agent"}, 400)
            return

        if path == "/kill":
            kill_session(name)
        elif path == "/start":
            start_session(name)
        else:
            self.send_error(404)
            return

        self._send({"sessions": running_sessions(), "available": available_tools(), "services": services_status()})

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} {fmt % args}", flush=True)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8092), Handler).serve_forever()
