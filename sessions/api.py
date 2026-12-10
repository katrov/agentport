#!/usr/bin/env python3
"""
Мини-API статуса и управления tmux-сессиями агентов.

GET  /                          -> {"sessions": [...], "available": [...], "services": {...}}
POST /kill?name=                -> убить сессию
POST /start?name=               -> создать сессию
POST /send?name=&key=           -> отправить клавишу в tmux
GET  /capture?name=&lines=200   -> текст последнего вывода
PUT  /upload?name=file.txt      -> загрузить файл в /workspace

Слушает только внутреннюю сеть compose, доступ идёт через Caddy + Authelia.
"""
import json
import os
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

# Только фиксированные клавиши, без произвольного текста.
SEND_KEYS = {
    "ctrl-c": "C-c", "ctrl-d": "C-d", "ctrl-l": "C-l", "ctrl-z": "C-z",
    "esc": "Escape", "tab": "Tab", "enter": "Enter", "backspace": "BSpace",
    "up": "Up", "down": "Down", "left": "Left", "right": "Right",
    "home": "Home", "end": "End", "pageup": "PageUp", "pagedown": "PageDown",
}

UPLOAD_DIR = "/workspace"
MAX_UPLOAD = 200 * 1024 * 1024


def tmux(*args):
    try:
        return subprocess.run(
            ["tmux", *args], capture_output=True, text=True, timeout=15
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


def capture_session(name, lines):
    lines = max(10, min(lines, 5000))
    res = tmux("capture-pane", "-p", "-t", name, "-S", f"-{lines}")
    if res is None or res.returncode != 0:
        return None
    return res.stdout


class Handler(BaseHTTPRequestHandler):
    def _send(self, payload, status=200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _qs(self):
        return parse_qs(urlparse(self.path).query)

    def do_GET(self):  # noqa: N802
        path = urlparse(self.path).path
        if path in ("/", "/api/sessions", "/api/sessions/"):
            self._send({"sessions": running_sessions(), "available": available_tools(), "services": services_status()})
            return
        if path.endswith("/capture"):
            q = self._qs()
            name = (q.get("name") or [""])[0]
            if name not in ALLOWED:
                self._send({"status": "error", "message": "unknown agent"}, 400)
                return
            try:
                lines = int((q.get("lines") or ["200"])[0])
            except ValueError:
                lines = 200
            output = capture_session(name, lines)
            if output is None:
                self._send({"status": "error", "message": "session not found"}, 404)
                return
            self._send({"output": output})
            return
        self.send_error(404)

    def do_POST(self):  # noqa: N802
        url = urlparse(self.path)
        path = url.path
        if path.startswith("/api/sessions"):
            path = path[len("/api/sessions"):] or "/"

        q = parse_qs(url.query)
        name = (q.get("name") or [""])[0]
        if name not in ALLOWED:
            self._send({"status": "error", "message": "unknown agent"}, 400)
            return

        if path == "/kill":
            kill_session(name)
        elif path == "/start":
            start_session(name)
        elif path == "/send":
            key = (q.get("key") or [""])[0]
            if key not in SEND_KEYS:
                self._send({"status": "error", "message": "unknown key"}, 400)
                return
            if name not in running_sessions():
                self._send({"status": "error", "message": "session not running"}, 404)
                return
            tmux("send-keys", "-t", name, SEND_KEYS[key])
        else:
            self.send_error(404)
            return

        self._send({"sessions": running_sessions(), "available": available_tools(), "services": services_status()})

    def do_PUT(self):  # noqa: N802
        path = urlparse(self.path).path
        if not path.endswith("/upload"):
            self.send_error(404)
            return

        raw = (self._qs().get("name") or [""])[0]
        safe = os.path.basename(raw)
        if not safe or safe in (".", ".."):
            self._send({"status": "error", "message": "bad filename"}, 400)
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0:
            self._send({"status": "error", "message": "empty body"}, 411)
            return
        if length > MAX_UPLOAD:
            self._send({"status": "error", "message": "file too large"}, 413)
            return

        os.makedirs(UPLOAD_DIR, exist_ok=True)
        dest = os.path.join(UPLOAD_DIR, safe)
        tmp = dest + ".part"
        remaining = length
        try:
            with open(tmp, "wb") as fh:
                while remaining > 0:
                    chunk = self.rfile.read(min(65536, remaining))
                    if not chunk:
                        break
                    fh.write(chunk)
                    remaining -= len(chunk)
            os.replace(tmp, dest)
        except OSError:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            self._send({"status": "error", "message": "write failed"}, 500)
            return

        self._send({"status": "ok", "path": dest, "size": length})

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} {fmt % args}", flush=True)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8092), Handler).serve_forever()
