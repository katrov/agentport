#!/usr/bin/env python3
"""
Управление питанием тяжёлых сервисов через Docker API.

Работает напрямую с /var/run/docker.sock и умеет только две операции:
start/stop для сервисов из белого списка. Никакого универсального Docker API
наружу не отдаётся.

Слушает только внутреннюю сеть powernet, куда не подключены контейнеры агентов.
"""
import datetime
import json
import os
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

DOCKER_SOCKET = os.environ.get("DOCKER_SOCKET", "/var/run/docker.sock")
PROJECT = os.environ.get("COMPOSE_PROJECT", "agentport")
ALLOWED = {"desktop", "dsh", "hermes"}
SLEEP_SERVICES = [s.strip() for s in os.environ.get("SLEEP_SERVICES", "desktop,dsh,hermes").split(",") if s.strip()]
SLEEP_AT = os.environ.get("SLEEP_AT", "03:00").strip()


def _dechunk(data):
    out = b""
    while True:
        line, _, rest = data.partition(b"\r\n")
        try:
            size = int(line.split(b";")[0], 16)
        except ValueError:
            break
        if size == 0:
            break
        out += rest[:size]
        data = rest[size + 2:]
    return out


def docker_request(method, path):
    """Минимальный HTTP-клиент поверх unix-сокета Docker."""
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(30)
    try:
        sock.connect(DOCKER_SOCKET)
        request = (
            f"{method} {path} HTTP/1.1\r\n"
            "Host: docker\r\n"
            "Connection: close\r\n"
            "Content-Length: 0\r\n\r\n"
        )
        sock.sendall(request.encode())
        chunks = []
        while True:
            data = sock.recv(65536)
            if not data:
                break
            chunks.append(data)
    finally:
        sock.close()

    raw = b"".join(chunks)
    head, _, body = raw.partition(b"\r\n\r\n")
    try:
        status = int(head.split(b" ", 2)[1])
    except (IndexError, ValueError):
        return 0, b""
    if b"transfer-encoding: chunked" in head.lower():
        body = _dechunk(body)
    return status, body


def docker_json(path):
    status, body = docker_request("GET", path)
    if status >= 400:
        return None
    try:
        return json.loads(body)
    except ValueError:
        return None


def docker_post(path):
    status, _ = docker_request("POST", path)
    return 0 < status < 300


def container_id(service):
    items = docker_json("/containers/json?all=1") or []
    for item in items:
        labels = item.get("Labels") or {}
        if (labels.get("com.docker.compose.service") == service
                and labels.get("com.docker.compose.project") == PROJECT):
            return item.get("Id")
    return None


def is_running(cid):
    data = docker_json(f"/containers/{cid}/json") or {}
    return bool((data.get("State") or {}).get("Running"))


def stop_service(service):
    cid = container_id(service)
    if cid is None or not is_running(cid):
        return False
    return docker_post(f"/containers/{cid}/stop?t=8")


def sleep_services(only=None):
    targets = [only] if only in ALLOWED else SLEEP_SERVICES
    return {svc: stop_service(svc) for svc in targets}


def scheduler():
    if not SLEEP_AT:
        return
    try:
        hh, mm = [int(x) for x in SLEEP_AT.split(":")]
    except ValueError:
        print(f"bad SLEEP_AT: {SLEEP_AT}", flush=True)
        return
    last_day = None
    while True:
        now = datetime.datetime.now()
        if now.hour == hh and now.minute == mm and last_day != now.date():
            last_day = now.date()
            print(f"auto-sleep: {SLEEP_SERVICES}", flush=True)
            sleep_services()
        time.sleep(30)


class Handler(BaseHTTPRequestHandler):
    def _send(self, payload, status=200):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):  # noqa: N802
        url = urlparse(self.path)
        path = url.path
        if path.startswith("/api/power"):
            path = path[len("/api/power"):] or "/"

        q = parse_qs(url.query)
        service = (q.get("service") or [""])[0]
        action = (q.get("action") or [""])[0]

        if path == "/sleep":
            done = sleep_services(service if service in ALLOWED else None)
            self._send({"ok": True, "stopped": done})
            return

        if path not in ("", "/"):
            self.send_error(404)
            return

        if service not in ALLOWED or action not in ("start", "stop"):
            self._send({"ok": False, "error": "bad request"}, 400)
            return

        cid = container_id(service)
        if cid is None:
            self._send({"ok": False, "error": "container not found"}, 404)
            return

        if action == "stop":
            ok = docker_post(f"/containers/{cid}/stop?t=8")
        else:
            ok = docker_post(f"/containers/{cid}/start")

        self._send({"ok": ok, "service": service, "action": action})

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} {fmt % args}", flush=True)


if __name__ == "__main__":
    threading.Thread(target=scheduler, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8093), Handler).serve_forever()
