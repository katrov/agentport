#!/usr/bin/env python3
"""
Управление питанием тяжёлых сервисов через Docker API.

Работает через docker-socket-proxy (allowlist) и умеет только две операции:
start/stop для сервисов из белого списка. Raw docker.sock в контейнер не монтируется.

Слушает только внутреннюю сеть powernet, куда не подключены контейнеры агентов.
"""
import datetime
import json
import os
import re
import shlex
import subprocess
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

DOCKER_HOST = os.environ.get("DOCKER_HOST", "http://docker-proxy:2375").rstrip("/")
PROJECT = os.environ.get("COMPOSE_PROJECT", "agentport")
ALLOWED = {"desktop", "browser", "antigravity", "dsh", "hermes"}
STATUS_SERVICES = ("desktop", "browser", "antigravity", "dsh", "hermes", "files", "code")
SLEEP_SERVICES = [s.strip() for s in os.environ.get("SLEEP_SERVICES", "desktop,browser,antigravity,dsh,hermes").split(",") if s.strip()]
SLEEP_AT = os.environ.get("SLEEP_AT", "03:00").strip()
BIND = os.environ.get("AGENTPORT_POWER_BIND", "0.0.0.0")
PORT = int(os.environ.get("AGENTPORT_POWER_PORT", "8093"))

REPO = os.environ.get("AGENTPORT_REPO", "/opt/agentport")
ENV_FILE = os.path.join(REPO, ".env")
COMPOSE_FILE = os.path.join(REPO, "compose.yaml")
ENV_APPLY = os.environ.get("AGENTPORT_ENV_APPLY", "1") != "0"

ENV_FIELDS = {
    "DOMAIN": ("Домен", False, r"^(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$"),
    "ACME_EMAIL": ("Email", False, r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
    "TZ": ("Часовой пояс", False, r"^[A-Za-z0-9_+\-/]+$"),
    "TWO_FACTOR": ("2FA (0/1)", False, r"^[01]$"),
    "HERMES": ("Hermes (0/1)", False, r"^[01]$"),
    "SHELL_IMAGE": ("Образ shell", False, r"^[A-Za-z0-9._/@:-]+$"),
    "SHELL_TARGET": ("Таргет сборки shell", False, r"^(shell|hermes)$"),
    "GIGACHAT_CREDENTIALS": ("GigaChat Authorization Key", True, r"^[A-Za-z0-9+/=_.:-]{0,8192}$"),
    "GIGACHAT_SCOPE": ("GigaChat scope", False, r"^[A-Za-z0-9_]{0,64}$"),
    "GIGACHAT_MODEL": ("GigaChat model", False, r"^[A-Za-z0-9._-]{0,64}$"),
    "GUI": ("GUI (0/1)", False, r"^[01]$"),
    "WITH_IDES": ("IDE в GUI (0/1)", False, r"^[01]$"),
    "SSH_PORT": ("SSH-порт", False, r"^[0-9]{2,5}$"),
    "CADDY_GLOBAL": ("Caddy (local_certs)", False, r"^(local_certs)?$"),
    "SHELL_MEM": ("RAM shell", False, r"^[0-9]+[mg]$"),
    "SHELL_CPUS": ("CPU shell", False, r"^[0-9]+(?:\.[0-9]+)?$"),
    "DESKTOP_MEM": ("RAM desktop", False, r"^[0-9]+[mg]$"),
    "DESKTOP_CPUS": ("CPU desktop", False, r"^[0-9]+(?:\.[0-9]+)?$"),
    "SLEEP_AT": ("Автосон HH:MM", False, r"^$|^([01][0-9]|2[0-3]):[0-5][0-9]$"),
    "SLEEP_SERVICES": ("Сервисы автосна", False, r"^[a-z0-9_,-]*$"),
    "HERMES_WEB_PASSWORD": ("Пароль Hermes", True, r"^.{8,}$"),
    "GLM_API_KEY": ("Z.ai API key", True, r"^.{0,300}$"),
    "APP_PORT": ("Порт портала (localhost)", False, r"^[0-9]{2,5}$"),
    "CLI_PORT": ("Порт CLI (localhost)", False, r"^[0-9]{2,5}$"),
    "GUI_PORT": ("Порт GUI (localhost)", False, r"^[0-9]{2,5}$"),
    "DSH_PORT": ("Порт DSH (localhost)", False, r"^[0-9]{2,5}$"),
    "FILES_PORT": ("Порт файлов (localhost)", False, r"^[0-9]{2,5}$"),
    "CODE_PORT": ("Порт VS Code (localhost)", False, r"^[0-9]{2,5}$"),
    "HERMES_PORT": ("Порт Hermes (localhost)", False, r"^[0-9]{2,5}$"),
}
ENV_READONLY = ["APP_HOST", "CLI_HOST", "GUI_HOST", "DSH_HOST", "FILES_HOST",
                "HERMES_HOST", "CODE_HOST", "AUTH_HOST", "AGENTPORT_REPO_PATH",
                "LOCAL_HTTP", "COMPOSE_FILE", "CADDYFILE",
                "DSH_PUBLIC_URL", "DSH_TRUSTED_HOST", "HERMES_PUBLIC_URL"]


def read_env():
    values = {}
    try:
        with open(ENV_FILE, encoding="utf-8") as fh:
            for line in fh:
                line = line.rstrip("\n")
                if not line or line.lstrip().startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                values[key.strip()] = value
    except OSError:
        pass
    return values


def write_env(key, value):
    lines = []
    try:
        with open(ENV_FILE, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        lines = []
    found = False
    for i, line in enumerate(lines):
        if line.startswith(key + "="):
            lines[i] = f"{key}={value}"
            found = True
            break
    if not found:
        lines.append(f"{key}={value}")
    os.makedirs(os.path.dirname(ENV_FILE) or ".", exist_ok=True)
    tmp = ENV_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines).rstrip("\n") + "\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, ENV_FILE)


def delete_env(key):
    try:
        with open(ENV_FILE, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return
    keep = [line for line in lines if not line.startswith(key + "=")]
    tmp = ENV_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write("\n".join(keep).rstrip("\n") + "\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, ENV_FILE)


def env_payload():
    values = read_env()
    items = []
    for key, (label, secret, _pattern) in ENV_FIELDS.items():
        items.append({"key": key, "label": label, "secret": secret,
                      "value": values.get(key, ""), "has": key in values})
    readonly = [{"key": key, "value": values.get(key, "")} for key in ENV_READONLY if key in values]
    return {"items": items, "readonly": readonly, "repo": REPO,
            "compose": os.path.isfile(COMPOSE_FILE)}


def apply_env():
    if not ENV_APPLY:
        return {"applying": False, "reason": "apply disabled"}
    if not os.path.isfile(ENV_FILE) or not os.path.isfile(COMPOSE_FILE):
        return {"applying": False, "reason": "нет .env или compose.yaml (проверь AGENTPORT_REPO_PATH)"}
    try:
        check = subprocess.run(["bash", "scripts/check-env.sh"], cwd=REPO,
                               capture_output=True, text=True, timeout=60)
    except Exception as exc:  # noqa: BLE001
        return {"applying": False, "reason": str(exc)}
    if check.returncode != 0:
        return {"applying": False, "reason": (check.stderr or check.stdout or "check-env failed")[-600:]}
    try:
        migrate = subprocess.run(["bash", "scripts/migrate.sh"], cwd=REPO,
                                 capture_output=True, text=True, timeout=120)
    except Exception as exc:  # noqa: BLE001
        return {"applying": False, "reason": str(exc)}
    if migrate.returncode != 0:
        return {"applying": False, "reason": (migrate.stderr or migrate.stdout or "migrate failed")[-600:]}
    values = read_env()
    gui = values.get("GUI", "0") == "1"
    hermes = values.get("HERMES", "0") == "1"
    services = ["caddy", "auth-proxy", "authelia", "files", "code", "dsh"]
    if gui:
        services.extend(["desktop", "browser", "antigravity"])
    if hermes:
        services.append("hermes")
    base = ["docker", "compose", "--project-directory", REPO,
            "--project-name", PROJECT]
    for compose_file in (values.get("COMPOSE_FILE") or "compose.yaml").split(":"):
        if not compose_file:
            continue
        path = compose_file if os.path.isabs(compose_file) else os.path.join(REPO, compose_file)
        base += ["-f", path]
    profiles = []
    if gui:
        profiles += ["--profile", "gui"]
    if hermes:
        profiles += ["--profile", "hermes"]
    pull_cmd = base + profiles + ["pull", "--ignore-pull-failures"]
    up_cmd = base + profiles + ["up", "-d", "--no-build"] + services
    steps = [shlex.join(pull_cmd), shlex.join(up_cmd),
             shlex.join(base + profiles + ["up", "-d", "--force-recreate",
                                           "--no-deps", "caddy", "auth-proxy", "authelia"])]
    if not gui:
        steps.append(shlex.join(base + ["--profile", "gui", "stop", "desktop", "browser", "antigravity"]))
    if not hermes:
        steps.append(shlex.join(base + ["--profile", "hermes", "stop", "hermes"]))
    log_path = os.path.join(REPO, ".env-apply.log")
    try:
        with open(log_path, "ab") as log:
            log.write(f"\n== apply {datetime.datetime.now().isoformat()} ==\n".encode())
            subprocess.Popen(["/bin/sh", "-c", " ; ".join(steps)],
                             cwd=REPO, stdout=log, stderr=log, start_new_session=True)
    except OSError as exc:
        return {"applying": False, "reason": str(exc)}
    return {"applying": True, "reason": "применяется"}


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
    """HTTP-клиент к docker-socket-proxy (allowlist), без raw-socket."""
    req = urllib.request.Request(DOCKER_HOST + path, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except (urllib.error.URLError, OSError):
        return 0, b""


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


def services_state():
    """Состояние веб-сервисов и их healthcheck по Docker API."""
    status = {name: False for name in STATUS_SERVICES}
    health = {}
    running = {}
    items = docker_json("/containers/json?all=1") or []
    for item in items:
        labels = item.get("Labels") or {}
        if labels.get("com.docker.compose.project") != PROJECT:
            continue
        service = labels.get("com.docker.compose.service")
        if service in status and item.get("State") == "running":
            status[service] = True
            running[service] = item.get("Id")
    for name, cid in running.items():
        if not cid:
            continue
        data = docker_json(f"/containers/{cid}/json") or {}
        state = data.get("State") or {}
        if not state.get("Running"):
            status[name] = False
            continue
        value = (state.get("Health") or {}).get("Status")
        if value:
            health[name] = value
    return status, health


def services_status():
    """Состояние веб-сервисов по Docker API (power видит контейнеры)."""
    return services_state()[0]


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



RATE_LIMIT = 60
RATE_WINDOW = 60
RATE = {}
RATE_LOCK = threading.Lock()


def rate_ok(key):
    now = time.time()
    with RATE_LOCK:
        bucket = RATE.setdefault(key, [])
        bucket[:] = [t for t in bucket if now - t < RATE_WINDOW]
        if len(bucket) >= RATE_LIMIT:
            return False
        bucket.append(now)
        return True


class Handler(BaseHTTPRequestHandler):
    timeout = 15

    def _csrf(self):
        if self.headers.get("X-Agentport") == "1":
            return True
        self._send({"status": "error", "message": "csrf"}, 403)
        return False

    def _audit(self, action, detail=""):
        user = self.headers.get("Remote-User", "-")
        line = f"{time.strftime('%Y-%m-%dT%H:%M:%S')} user={user} action={action} {detail}\n"
        try:
            with open("/var/log/agentport-audit.log", "a", encoding="utf-8") as fh:
                fh.write(line)
        except OSError:
            pass

    def _rate(self):
        key = self.headers.get("Remote-User") or self.client_address[0]
        if rate_ok(key):
            return True
        self._send({"status": "error", "message": "rate limit"}, 429)
        return False

    def _send(self, payload, status=200):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        if not self._rate():
            return
        path = urlparse(self.path).path
        if path == "/api/env":
            self._send({"ok": True, **env_payload()})
            return
        if path == "/api/power/status":
            services, health = services_state()
            self._send({"services": services, "health": health})
            return
        self.send_error(404)

    def do_PUT(self):  # noqa: N802
        if not self._rate():
            return
        if not self._csrf():
            return
        url = urlparse(self.path)
        if url.path != "/api/env":
            self.send_error(404)
            return
        q = parse_qs(url.query)
        key = (q.get("key") or [""])[0]
        value = (q.get("value") or [""])[0]
        field = ENV_FIELDS.get(key)
        if field is None:
            self._send({"ok": False, "reason": "unknown key"}, 400)
            return
        if not re.fullmatch(field[2], value):
            self._send({"ok": False, "reason": "bad value"}, 400)
            return
        write_env(key, value)
        self._audit("env.set", "key=" + key)
        result = apply_env()
        self._send({"ok": True, **result, **env_payload()})

    def do_DELETE(self):  # noqa: N802
        if not self._rate():
            return
        if not self._csrf():
            return
        url = urlparse(self.path)
        if url.path != "/api/env":
            self.send_error(404)
            return
        q = parse_qs(url.query)
        key = (q.get("key") or [""])[0]
        if key not in ENV_FIELDS:
            self._send({"ok": False, "reason": "unknown key"}, 400)
            return
        delete_env(key)
        self._audit("env.del", "key=" + key)
        result = apply_env()
        self._send({"ok": True, **result, **env_payload()})

    def do_POST(self):  # noqa: N802
        if not self._rate():
            return
        if not self._csrf():
            return
        url = urlparse(self.path)
        path = url.path
        if path == "/api/env/apply":
            self._audit("env.apply")
            result = apply_env()
            self._send({"ok": True, **result, **env_payload()})
            return
        if path.startswith("/api/power"):
            path = path[len("/api/power"):] or "/"

        q = parse_qs(url.query)
        service = (q.get("service") or [""])[0]
        action = (q.get("action") or [""])[0]

        if path == "/sleep":
            self._audit("sleep", "service=" + service)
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

        self._audit("power", f"service={service} action={action}")
        if action == "stop":
            ok = docker_post(f"/containers/{cid}/stop?t=8")
        else:
            ok = docker_post(f"/containers/{cid}/start")

        self._send({"ok": ok, "service": service, "action": action})

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} {fmt % args}", flush=True)


if __name__ == "__main__":
    threading.Thread(target=scheduler, daemon=True).start()
    print(f"power api on {BIND}:{PORT}, repo={REPO}", flush=True)
    ThreadingHTTPServer((BIND, PORT), Handler).serve_forever()
