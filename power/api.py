#!/usr/bin/env python3
"""
Управление питанием тяжёлых сервисов через docker-socket-proxy.

POST /?service=desktop&action=stop|start
Разрешены только whitelisted сервисы; proxy даёт доступ лишь к containers.
"""
import datetime
import json
import os
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PROXY = os.environ.get("DOCKER_PROXY", "http://docker-proxy:2375")
PROJECT = os.environ.get("COMPOSE_PROJECT", "agentport")
ALLOWED = {"desktop", "dsh", "hermes"}
SLEEP_SERVICES = [s.strip() for s in os.environ.get("SLEEP_SERVICES", "desktop,dsh,hermes").split(",") if s.strip()]
SLEEP_AT = os.environ.get("SLEEP_AT", "03:00").strip()


def container_id(service):
    try:
        with urllib.request.urlopen(f"{PROXY}/containers/json?all=1", timeout=4) as res:
            items = json.load(res)
    except Exception:
        return None
    for item in items:
        labels = item.get("Labels") or {}
        if (labels.get("com.docker.compose.service") == service
                and labels.get("com.docker.compose.project") == PROJECT):
            return item.get("Id")
    return None


def is_running(cid):
    try:
        with urllib.request.urlopen(f"{PROXY}/containers/{cid}/json", timeout=4) as res:
            data = json.load(res)
        return bool((data.get("State") or {}).get("Running"))
    except Exception:
        return False


def stop_service(service):
    cid = container_id(service)
    if cid is None or not is_running(cid):
        return False
    return call(f"/containers/{cid}/stop?t=8")


def sleep_services(only=None):
    targets = [only] if only in ALLOWED else SLEEP_SERVICES
    done = {}
    for svc in targets:
        done[svc] = stop_service(svc)
    return done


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


def call(path):
    req = urllib.request.Request(f"{PROXY}{path}", method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            return res.status < 300
    except Exception:
        return False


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
            ok = call(f"/containers/{cid}/stop?t=8")
        else:
            ok = call(f"/containers/{cid}/start")

        self._send({"ok": ok, "service": service, "action": action})

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} {fmt % args}", flush=True)


if __name__ == "__main__":
    threading.Thread(target=scheduler, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8093), Handler).serve_forever()
