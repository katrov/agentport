#!/usr/bin/env python3
"""
Управление питанием тяжёлых сервисов через Docker API.

Работает через docker-socket-proxy (allowlist): start/stop сервисов из
белого списка, env apply, бэкапы и обновление системы. Само обновление
запускается отдельным одноразовым helper-контейнером, который переживает
пересоздание power и получает raw docker.sock только на время запуска.

Слушает только внутреннюю сеть powernet, куда не подключены контейнеры агентов.
"""
import concurrent.futures
import datetime
import json
import os
import re
import secrets as _secrets
import shlex
import shutil
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

from shared.agentport_http import audit as audit_write
from shared.agentport_http import same_origin
from shared.git_auth import HOST_RE as GIT_HOST_RE
from shared.git_auth import PROVIDERS as GIT_PROVIDERS

DOCKER_HOST = os.environ.get("DOCKER_HOST", "http://docker-proxy:2375").rstrip("/")
PROJECT = os.environ.get("COMPOSE_PROJECT", "agentport")
ALLOWED = {"desktop", "browser", "dsh", "hermes"}
RESTART_SERVICES = {"caddy", "shell"}
# browser-cdp делит network namespace с browser: стартует после него и
# останавливается вместе с ним, поэтому отдельно в white-list не нужен.
SERVICE_COMPANIONS = {"browser": ("browser-cdp",)}
STATUS_SERVICES = ("shell", "desktop", "browser", "dsh", "hermes", "files", "code")
SLEEP_SERVICES = [s.strip() for s in os.environ.get("SLEEP_SERVICES", "desktop,browser,dsh,hermes").split(",") if s.strip()]
SLEEP_AT = os.environ.get("SLEEP_AT", "03:00").strip()
BIND = os.environ.get("AGENTPORT_POWER_BIND", "0.0.0.0")
PORT = int(os.environ.get("AGENTPORT_POWER_PORT", "8093"))

REPO = os.environ.get("AGENTPORT_REPO", "/opt/agentport")
ENV_FILE = os.path.join(REPO, ".env")
GLOBAL_ENV_FILE = os.path.join(REPO, ".env.global")
COMPOSE_FILE = os.path.join(REPO, "compose.yaml")
ENV_APPLY = os.environ.get("AGENTPORT_ENV_APPLY", "1") != "0"
SECRETS_DIR = os.path.join(REPO, "secrets")
CONNECTORS_APPLY = os.environ.get("AGENTPORT_CONNECTORS_APPLY", "1") != "0"
BROKER_PUBLIC_URL = os.environ.get(
    "AGENTPORT_BROKER_PUBLIC_URL", "http://connector-broker:8096"
).rstrip("/")
SECRET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
SECRET_KIND_RE = re.compile(r"^[A-Za-z0-9._-]{1,32}$")
HEADER_NAME_RE = re.compile(r"^[A-Za-z0-9-]{1,64}$")
ENV_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
CONNECTOR_TYPES = ("http", "mcp")
FIGMA_MCP_CONNECTOR_ID = "figma-developer-mcp"
FIGMA_MCP_UPSTREAM = "http://figma-developer-mcp:3333"
FIGMA_MCP_SECRET_ID = "FIGMA_API_KEY"
GIT_AUTH_URL = os.environ.get(
    "AGENTPORT_GIT_AUTH_URL", "http://git-auth-helper:8098"
).rstrip("/")
UPDATE_CONTAINER = "agentport-update"
UPDATE_LOG = os.path.join(REPO, ".agentport-update.log")
UPDATE_RC = os.path.join(REPO, ".agentport-update.rc")


def compose_env():
    """Окружение для docker CLI/Compose.

    Python-API ходит в Docker по HTTP, поэтому в power DOCKER_HOST задан как
    http://docker-proxy:2375. Docker CLI такой схемы не понимает и падает с
    «invalid bind address format» — для CLI нужен tcp://.
    """
    env = os.environ.copy()
    host = env.get("DOCKER_HOST", "").rstrip("/")
    if host.startswith("http://"):
        env["DOCKER_HOST"] = "tcp://" + host[len("http://"):]
    elif host.startswith("https://"):
        env["DOCKER_HOST"] = "tcp://" + host[len("https://"):]
        env.setdefault("DOCKER_TLS_VERIFY", "1")
    return env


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
    "SSH_PORT": ("SSH-порт", False, r"^[0-9]{2,5}$"),
    "CADDY_GLOBAL": ("Caddy (local_certs)", False, r"^(local_certs)?$"),
    "SHELL_MEM": ("RAM shell", False, r"^[0-9]+[mg]$"),
    "SHELL_CPUS": ("CPU shell", False, r"^[0-9]+(?:\.[0-9]+)?$"),
    "DESKTOP_MEM": ("RAM desktop", False, r"^[0-9]+[mg]$"),
    "DESKTOP_CPUS": ("CPU desktop", False, r"^[0-9]+(?:\.[0-9]+)?$"),
    "DESKTOP_WIDTH": ("Ширина desktop", False,
                      r"^(?:[3-9][0-9]{2}|[1-9][0-9]{3}|1[0-5][0-9]{3}|16(?:[0-2][0-9]{2}|3[0-7][0-9]|38[0-4]))$"),
    "DESKTOP_HEIGHT": ("Высота desktop", False,
                       r"^(?:[3-9][0-9]{2}|[1-9][0-9]{3}|1[0-5][0-9]{3}|16(?:[0-2][0-9]{2}|3[0-7][0-9]|38[0-4]))$"),
    "DESKTOP_LANG": ("Язык desktop", False, r"^(ru_RU|en_US)\.UTF-8$"),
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

GLOBAL_ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
GLOBAL_ENV_SECRET_RE = re.compile(
    r"(?:^|_)(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|PASS|CREDENTIALS?|AUTH)(?:_|$)", re.I)
GLOBAL_ENV_RESERVED = {
    "PATH", "HOME", "HOSTNAME", "USER", "LOGNAME", "SHELL", "PWD", "OLDPWD",
    "SHLVL", "_", "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY",
    "DBUS_SESSION_BUS_ADDRESS", "PUID", "PGID", "TITLE", "TERM",
    "DOCKER_HOST", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH",
    "COMPOSE_PROJECT", "COMPOSE_FILE", "BROWSER_CDP_URL",
    "GH_HOST", "GLAB_HOST", "GIT_SSH_COMMAND",
    "SSH_SHARED_DIR", "SSH_SHARED_UID", "SSH_SHARED_GID",
    "HERMES_WEB_USER", "SUBFOLDER", "SELKIES_DESKTOP", "NO_DECOR",
    "FILE_MANAGER_PATH", "CHROME_CLI",
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
    "http_proxy", "https_proxy", "all_proxy", "no_proxy",
    "AGENTPORT_REPO",
}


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


def _quote_global_env(value):
    escaped = (value.replace("\\", "\\\\")
               .replace('"', '\\"')
               .replace("$", "$$"))
    return f'"{escaped}"'


def _unquote_global_env(raw):
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] == '"':
        s = raw[1:-1]
        out = []
        i = 0
        while i < len(s):
            ch = s[i]
            if ch == "\\" and i + 1 < len(s):
                nxt = s[i + 1]
                if nxt in ("\\", '"', "$"):
                    out.append(nxt)
                elif nxt == "n":
                    out.append("\n")
                elif nxt == "r":
                    out.append("\r")
                elif nxt == "t":
                    out.append("\t")
                else:
                    out.append(nxt)
                i += 2
                continue
            if ch == "$" and i + 1 < len(s) and s[i + 1] == "$":
                out.append("$")
                i += 2
                continue
            out.append(ch)
            i += 1
        return "".join(out)
    if len(raw) >= 2 and raw[0] == raw[-1] == "'":
        s = raw[1:-1]
        out = []
        i = 0
        while i < len(s):
            if s[i] == "\\" and i + 1 < len(s) and s[i + 1] == "'":
                out.append("'")
                i += 2
            else:
                out.append(s[i])
                i += 1
        return "".join(out)
    if " #" in raw:
        raw = raw.split(" #", 1)[0]
    return raw.strip()


def read_global_env():
    values = {}
    try:
        with open(GLOBAL_ENV_FILE, encoding="utf-8") as fh:
            for line in fh:
                line = line.rstrip("\n")
                if not line or line.lstrip().startswith("#") or "=" not in line:
                    continue
                key, _, raw = line.partition("=")
                key = key.strip()
                if GLOBAL_ENV_KEY_RE.fullmatch(key):
                    values[key] = _unquote_global_env(raw)
    except OSError:
        pass
    return values


def write_global_env(key, value):
    if not GLOBAL_ENV_KEY_RE.fullmatch(key):
        raise ValueError("bad key")
    if any(ch in value for ch in "\r\n\x00"):
        raise ValueError("bad value")
    lines = []
    try:
        with open(GLOBAL_ENV_FILE, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        lines = []
    encoded = key + "=" + _quote_global_env(value)
    found = False
    for i, line in enumerate(lines):
        if line.startswith(key + "="):
            lines[i] = encoded
            found = True
            break
    if not found:
        lines.append(encoded)
    os.makedirs(os.path.dirname(GLOBAL_ENV_FILE) or ".", exist_ok=True)
    tmp = GLOBAL_ENV_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines).rstrip("\n") + "\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, GLOBAL_ENV_FILE)


def delete_global_env(key):
    try:
        with open(GLOBAL_ENV_FILE, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return
    keep = [line for line in lines if not line.startswith(key + "=")]
    tmp = GLOBAL_ENV_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write("\n".join(keep).rstrip("\n") + "\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, GLOBAL_ENV_FILE)


def global_env_secret(key):
    return bool(GLOBAL_ENV_SECRET_RE.search(key))


def validate_global_env(key, value):
    if not key or not GLOBAL_ENV_KEY_RE.fullmatch(key):
        return "bad key"
    if key in ENV_FIELDS or key in ENV_READONLY:
        return "key is managed in .env"
    if key in read_env():
        return "key is already in .env"
    if key in GLOBAL_ENV_RESERVED or key.startswith(("DOCKER_", "COMPOSE_", "AGENTPORT_")):
        return "reserved key"
    if len(value) > 8192 or any(ch in value for ch in "\r\n\x00"):
        return "bad value"
    return ""


def env_payload():
    values = read_env()
    items = []
    for key, (label, secret, _pattern) in ENV_FIELDS.items():
        items.append({"key": key, "label": label, "secret": secret,
                      "value": values.get(key, ""), "has": key in values})
    readonly = [{"key": key, "value": values.get(key, "")} for key in ENV_READONLY if key in values]
    global_items = [{"key": key, "value": value, "secret": global_env_secret(key),
                     "has": True} for key, value in read_global_env().items()]
    return {"items": items, "readonly": readonly, "global": global_items, "repo": REPO,
            "compose": os.path.isfile(COMPOSE_FILE)}


def apply_env(recreate_agents=False, force_caddy=False):
    if not ENV_APPLY:
        return {"applying": False, "reason": "apply disabled"}
    if not os.path.isfile(ENV_FILE) or not os.path.isfile(COMPOSE_FILE):
        return {"applying": False, "reason": "нет .env или compose.yaml (проверь AGENTPORT_REPO_PATH)"}
    try:
        check = subprocess.run(["bash", "scripts/check-env.sh"], cwd=REPO,
                               env=compose_env(),
                               capture_output=True, text=True, timeout=60)
    except Exception as exc:  # noqa: BLE001
        return {"applying": False, "reason": str(exc)}
    if check.returncode != 0:
        return {"applying": False, "reason": (check.stderr or check.stdout or "check-env failed")[-600:]}
    try:
        migrate = subprocess.run(["bash", "scripts/migrate.sh"], cwd=REPO,
                                 env=compose_env(),
                                 capture_output=True, text=True, timeout=120)
    except Exception as exc:  # noqa: BLE001
        return {"applying": False, "reason": str(exc)}
    if migrate.returncode != 0:
        return {"applying": False, "reason": (migrate.stderr or migrate.stdout or "migrate failed")[-600:]}
    values = read_env()
    gui = values.get("GUI", "0") == "1"
    hermes = values.get("HERMES", "0") == "1"
    base = ["docker", "compose", "--project-directory", REPO,
            "--project-name", _project_name()]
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
    if recreate_agents:
        # Глобальные переменные (.env.global) читают только агентские сервисы.
        # caddy/auth-proxy/authelia не трогаем, чтобы портал и его API не падали
        # на время пересоздания (иначе пользователь видит «API недоступен»).
        # force_caddy включает их, когда в том же пакете менялись и .env-поля:
        # это режим «Применить всё заново» после ручной правки или ошибки.
        agent_services = ["shell", "files", "code", "dsh", "git-auth-helper"]
        if force_caddy:
            agent_services += ["caddy", "auth-proxy", "authelia"]
        if gui:
            agent_services.extend(["desktop", "browser", "browser-cdp"])
        if hermes:
            agent_services.append("hermes")
        up_cmd = base + profiles + ["up", "-d", "--no-build", "--force-recreate",
                                    "--remove-orphans"] + agent_services
        steps = [shlex.join(pull_cmd), shlex.join(up_cmd)]
    else:
        services = ["caddy", "auth-proxy", "authelia", "files", "code", "dsh"]
        if gui:
            services.extend(["desktop", "browser", "browser-cdp"])
        if hermes:
            services.append("hermes")
        up_cmd = base + profiles + ["up", "-d", "--no-build", "--remove-orphans"] + services
        force_recreate = ["caddy", "auth-proxy", "authelia"]
        if gui:
            force_recreate.append("browser-cdp")
        steps = [shlex.join(pull_cmd), shlex.join(up_cmd),
                 shlex.join(base + profiles + ["up", "-d", "--force-recreate",
                                               "--no-deps"] + force_recreate)]
    if not gui:
        steps.append(shlex.join(base + ["--profile", "gui", "stop", "desktop",
                                        "browser-cdp", "browser"]))
    if not hermes:
        steps.append(shlex.join(base + ["--profile", "hermes", "stop", "hermes"]))
    log_path = os.path.join(REPO, ".env-apply.log")
    try:
        with open(log_path, "ab") as log:
            log.write(f"\n== apply {datetime.datetime.now().isoformat()} ==\n".encode())
            subprocess.Popen(["/bin/sh", "-c", " ; ".join(steps)],
                             cwd=REPO, env=compose_env(),
                             stdout=log, stderr=log, start_new_session=True)
    except OSError as exc:
        return {"applying": False, "reason": str(exc)}
    return {"applying": True, "reason": "применяется"}


def parse_env_batch(payload):
    """Проверить пакет изменений из /env.html до записи файлов.

    Возвращает (error, (env_updates, global_updates, delete_env, delete_global)).
    Проверка выполняется целиком заранее: при ошибке не пишется ни один ключ.
    """
    if not isinstance(payload, dict):
        return "bad payload", None
    env_updates = payload.get("env") or {}
    global_updates = payload.get("global") or {}
    delete_env = payload.get("delete_env") or []
    delete_global = payload.get("delete_global") or []
    if not isinstance(env_updates, dict) or not isinstance(global_updates, dict):
        return "bad payload", None
    if not isinstance(delete_env, list) or not isinstance(delete_global, list):
        return "bad payload", None

    clean_env = {}
    for key, value in env_updates.items():
        if not isinstance(key, str) or key not in ENV_FIELDS:
            return "unknown key", None
        if not isinstance(value, str):
            return "bad value: " + key, None
        if not re.fullmatch(ENV_FIELDS[key][2], value):
            return "bad value: " + key, None
        clean_env[key] = value
    clean_delete_env = []
    for key in delete_env:
        if not isinstance(key, str) or key not in ENV_FIELDS:
            return "unknown key", None
        if key in clean_env:
            return "conflict: " + key, None
        clean_delete_env.append(key)

    clean_global = {}
    for key, value in global_updates.items():
        if not isinstance(key, str) or not isinstance(value, str):
            return "bad global value", None
        error = validate_global_env(key, value)
        if error:
            return error + (": " + key if key else ""), None
        clean_global[key] = value
    current_global = read_global_env()
    clean_delete_global = []
    for key in delete_global:
        if not isinstance(key, str):
            return "bad key", None
        if key in clean_global:
            return "conflict: " + key, None
        if key not in current_global:
            return "unknown key: " + key, None
        clean_delete_global.append(key)
    return "", (clean_env, clean_global, clean_delete_env, clean_delete_global)


def env_batch(payload):
    """Записать пакет изменений .env/.env.global без перезапуска сервисов.

    Возвращает (ok, result|error). В result есть audit-список действий.
    Применение выполняет отдельный POST /api/env/apply.
    """
    error, clean = parse_env_batch(payload)
    if error:
        return False, error
    env_updates, global_updates, delete_env_keys, delete_global_keys = clean
    audit = []
    for key, value in env_updates.items():
        write_env(key, value)
        audit.append(("env.set", "key=" + key))
    for key in delete_env_keys:
        delete_env(key)
        audit.append(("env.del", "key=" + key))
    for key, value in global_updates.items():
        write_global_env(key, value)
        audit.append(("env.global.set", "key=" + key))
    for key in delete_global_keys:
        delete_global_env(key)
        audit.append(("env.global.del", "key=" + key))

    changed_env = bool(env_updates or delete_env_keys)
    changed_global = bool(global_updates or delete_global_keys)
    if not changed_env and not changed_global:
        return True, {"saved": False, "applying": False,
                      "reason": "нет изменений", "audit": audit}
    return True, {"saved": True, "applying": False,
                  "reason": "saved", "audit": audit}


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


def docker_request(method, path, data=None):
    """HTTP-клиент к docker-socket-proxy (allowlist), без raw-socket."""
    body = None
    headers = {}
    if data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(DOCKER_HOST + path, data=body, headers=headers,
                                 method=method)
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


def _self_container():
    items = docker_json("/containers/json?all=1") or []
    host = socket.gethostname()
    for item in items:
        if (item.get("Id") or "").startswith(host):
            return item
    for item in items:
        if (item.get("Labels") or {}).get("com.docker.compose.service") == "power":
            return item
    return None


def _host_repo_dir(item):
    labels = (item or {}).get("Labels") or {}
    path = labels.get("com.docker.compose.project.working_dir") or ""
    if not path:
        files = labels.get("com.docker.compose.project.config_files") or ""
        if files:
            path = os.path.dirname(files.split(",")[0])
    return path if os.path.isabs(path) else ""


def update_helper_body(item, force=False):
    host_repo = _host_repo_dir(item)
    if not host_repo:
        raise ValueError("не удалось определить путь репозитория на хосте")
    image = (item or {}).get("Image")
    if not image:
        raise ValueError("не удалось определить образ power")
    try:
        owner = os.stat(REPO)
        uid, gid = owner.st_uid, owner.st_gid
    except OSError:
        uid, gid = 0, 0
    force_value = "1" if force else "0"
    script = """#!/usr/bin/env bash
set -u
cd __REPO__ || exit 1
exec >> .agentport-update.log 2>&1
GUI="$(sed -n 's/^GUI=//p' .env 2>/dev/null | tail -1)"; GUI="${GUI:-0}"
HERMES="$(sed -n 's/^HERMES=//p' .env 2>/dev/null | tail -1)"; HERMES="${HERMES:-0}"
PROFILE_ARGS=()
[ "$GUI" = 1 ] && PROFILE_ARGS+=(--profile gui)
[ "$HERMES" = 1 ] && PROFILE_ARGS+=(--profile hermes)
COMPOSE=(docker compose)
BACKUP=""
IMAGE_MAP="/tmp/agentport-update-images.$$"
STARTED_MARKER="/tmp/agentport-update-started.$$"
PREV_COMMIT=""
REPO_CHANGED=0
rc=0

finish() {
  local code="$1"
  chown -R __UID__:__GID__ __REPO__ 2>/dev/null || true
  echo "$code" > .agentport-update.rc
  rm -f "$IMAGE_MAP" "$STARTED_MARKER" 2>/dev/null || true
  exit "$code"
}

restore_repo_config() {
  if [ "$REPO_CHANGED" = 1 ] && [ -n "$PREV_COMMIT" ]; then
    echo "restoring repo to $PREV_COMMIT"
    git -c safe.directory='*' reset --hard "$PREV_COMMIT" || echo "WARN: git reset failed"
  fi
  if [ -n "$BACKUP" ] && [ -f "$BACKUP/config.tgz" ]; then
    echo "restoring config from $BACKUP/config.tgz"
    tar xzf "$BACKUP/config.tgz" -C . || echo "WARN: config restore failed"
  fi
}

rollback() {
  echo "== rollback =="
  restore_repo_config
  if [ -f "$IMAGE_MAP" ]; then
    while IFS=$'\\t' read -r ref id; do
      [ -n "$ref" ] && [ -n "$id" ] || continue
      case "$ref" in *@*) continue ;; esac
      docker tag "$id" "$ref" 2>/dev/null || true
    done < "$IMAGE_MAP"
  fi
  GUI2="$(sed -n 's/^GUI=//p' .env 2>/dev/null | tail -1)"; GUI2="${GUI2:-0}"
  HERMES2="$(sed -n 's/^HERMES=//p' .env 2>/dev/null | tail -1)"; HERMES2="${HERMES2:-0}"
  P=()
  [ "$GUI2" = 1 ] && P+=(--profile gui)
  [ "$HERMES2" = 1 ] && P+=(--profile hermes)
  docker compose "${P[@]}" up -d --remove-orphans --force-recreate --no-build || echo "WARN: rollback compose failed"
  if [ -f scripts/pod-sync.sh ]; then bash scripts/pod-sync.sh || true; fi
  echo "ROLLBACK: previous code/images restored; backup: ${BACKUP:-unknown}"
  echo "Data volumes are not restored automatically; use the backup if needed."
}

echo "== backup =="
if ! ./backup.sh; then
  echo "ERROR: backup failed, update aborted"
  finish 1
fi
BACKUP="$(ls -1dt backups/*/ 2>/dev/null | head -1 || true)"
echo "backup: ${BACKUP:-unknown}"

if git -c safe.directory='*' rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  PREV_COMMIT="$(git -c safe.directory='*' rev-parse HEAD 2>/dev/null || true)"
fi
"${COMPOSE[@]}" "${PROFILE_ARGS[@]}" config --images 2>/dev/null | sort -u | while IFS= read -r ref; do
  [ -n "$ref" ] || continue
  id="$(docker image inspect -f '{{.Id}}' "$ref" 2>/dev/null || true)"
  [ -n "$id" ] && printf '%s\\t%s\\n' "$ref" "$id" >> "$IMAGE_MAP"
done

if [ -n "$PREV_COMMIT" ]; then
  if git -c safe.directory='*' diff --quiet 2>/dev/null && git -c safe.directory='*' diff --cached --quiet 2>/dev/null; then
    if git -c safe.directory='*' pull --ff-only; then
      NEW_COMMIT="$(git -c safe.directory='*' rev-parse HEAD 2>/dev/null || true)"
      if [ -n "$NEW_COMMIT" ] && [ "$NEW_COMMIT" != "$PREV_COMMIT" ]; then REPO_CHANGED=1; fi
    else
      echo "WARN: git pull failed, continuing with current repo"
    fi
  else
    echo "WARN: local changes in repo, skipping git pull"
  fi
fi

echo "== update =="
rm -f "$STARTED_MARKER"
export AGENTPORT_UPDATE_STARTED_MARKER="$STARTED_MARKER"
MARKER_SUPPORTED=0
grep -q "AGENTPORT_UPDATE_STARTED_MARKER" update.sh 2>/dev/null && MARKER_SUPPORTED=1
./update.sh > /tmp/agentport-update.out 2>&1
UPDATE_RC=$?
cat /tmp/agentport-update.out
if [ "$UPDATE_RC" -ne 0 ]; then
  if grep -q "FORCE=1" /tmp/agentport-update.out; then
    echo "Update refused because of active tmux sessions; restoring repo/config only"
    restore_repo_config
    rc=$UPDATE_RC
    finish "$rc"
  fi
  if [ "$MARKER_SUPPORTED" = 1 ] && [ ! -f "$STARTED_MARKER" ]; then
    echo "update.sh failed before changing containers; restoring repo/config only"
    restore_repo_config
    rc=$UPDATE_RC
    finish "$rc"
  fi
  echo "ERROR: update.sh exited with $UPDATE_RC"
  rollback
  rc=$UPDATE_RC
  finish "$rc"
fi

echo "== health check =="
HEALTH_RC=0
if [ -f scripts/update-health.sh ]; then
  bash scripts/update-health.sh || HEALTH_RC=$?
else
  echo "WARN: scripts/update-health.sh is missing; fallback check"
  for svc in caddy power shell; do
    cid="$("${COMPOSE[@]}" "${PROFILE_ARGS[@]}" ps -q "$svc" 2>/dev/null | head -1 || true)"
    if [ -z "$cid" ] || [ "$(docker inspect -f '{{.State.Status}}' "$cid" 2>/dev/null || true)" != "running" ]; then
      echo "WARN: fallback health failed for $svc"
      HEALTH_RC=1
    fi
  done
fi
if [ "$HEALTH_RC" -ne 0 ]; then
  echo "ERROR: health check failed"
  rollback
fi
rc=$HEALTH_RC
finish "$rc"
"""
    script = (script.replace("__REPO__", shlex.quote(host_repo))
              .replace("__UID__", str(uid)).replace("__GID__", str(gid)))
    return {
        "Image": image,
        "Entrypoint": ["bash", "-c", script],
        "WorkingDir": host_repo,
        "Env": [
            "DOCKER_HOST=unix:///var/run/docker.sock",
            "FORCE=" + force_value,
            "AGENTPORT_REPO=" + host_repo,
            "TZ=" + os.environ.get("TZ", "Europe/Moscow"),
            "HOME=/root",
        ],
        "Labels": {"agentport.update": "1"},
        "HostConfig": {
            "Binds": [
                host_repo + ":" + host_repo + ":rw",
                "/var/run/docker.sock:/var/run/docker.sock",
            ],
            "AutoRemove": True,
            "NetworkMode": "bridge",
        },
    }


def update_start(force=False):
    status, body = docker_request("GET", f"/containers/{UPDATE_CONTAINER}/json")
    if status == 200:
        try:
            state = (json.loads(body) or {}).get("State") or {}
        except ValueError:
            state = {}
        if state.get("Running"):
            return {"ok": False, "error": "обновление уже идёт", "running": True}, 409
        # AutoRemove обычно уже удалил контейнер; если нет — пробуем убрать.
        docker_request("DELETE", f"/containers/{UPDATE_CONTAINER}?force=1")
    item = _self_container()
    if item is None:
        return {"ok": False, "error": "не удалось найти контейнер power"}, 500
    try:
        spec = update_helper_body(item, force)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}, 400
    for path in (UPDATE_RC, UPDATE_LOG):
        try:
            os.unlink(path)
        except OSError:
            pass
    status, body = docker_request(
        "POST", f"/containers/create?name={UPDATE_CONTAINER}", spec)
    if status not in (200, 201):
        return {"ok": False, "error": f"Docker create failed: {status}"}, 502
    try:
        cid = (json.loads(body) or {}).get("Id")
    except ValueError:
        cid = None
    if not cid:
        return {"ok": False, "error": "Docker не вернул id контейнера"}, 502
    status, _ = docker_request("POST", f"/containers/{cid}/start")
    if status not in (200, 204, 304):
        return {"ok": False, "error": f"Docker start failed: {status}"}, 502
    return {"ok": True, "running": True, "container": UPDATE_CONTAINER}, 200


@lru_cache(maxsize=1)
def version_info():
    """Версия из VERSION и короткий commit репозитория (если доступен)."""
    version = ""
    try:
        with open(os.path.join(REPO, "VERSION"), encoding="utf-8") as fh:
            version = fh.read().strip()
    except OSError:
        pass
    commit = ""
    try:
        proc = subprocess.run(
            ["git", "-c", "safe.directory=*", "-C", REPO, "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=5,
        )
        if proc.returncode == 0:
            commit = proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return {"version": version, "commit": commit}


def update_status():
    running = False
    exists = False
    status, body = docker_request("GET", f"/containers/{UPDATE_CONTAINER}/json")
    if status == 200:
        exists = True
        try:
            state = (json.loads(body) or {}).get("State") or {}
            running = bool(state.get("Running"))
        except ValueError:
            pass
    rc = None
    try:
        with open(UPDATE_RC, encoding="utf-8") as fh:
            rc = int(fh.read().strip())
    except (OSError, ValueError):
        pass
    log = ""
    try:
        with open(UPDATE_LOG, encoding="utf-8", errors="replace") as fh:
            log = fh.read()[-12000:]
    except OSError:
        pass
    if running:
        state_name = "running"
    elif rc == 0:
        state_name = "done"
    elif rc is not None:
        state_name = "failed"
    elif exists:
        state_name = "stopped"
    else:
        state_name = "idle"
    return {"ok": True, "state": state_name, "running": running,
            "rc": rc, "log": log, **version_info()}


def _project_from_items(items):
    """Compose-проект берём из меток собственного контейнера power.

    Это надёжнее переменной окружения: проект мог быть запущен с другим
    именем через COMPOSE_PROJECT_NAME/-p, а метка у контейнера всегда верная.
    """
    host = socket.gethostname()
    for item in items or ():
        if (item.get("Id") or "").startswith(host):
            labels = item.get("Labels") or {}
            project = labels.get("com.docker.compose.project")
            if project:
                return project
    return PROJECT


def _project_name(items=None):
    if items is None:
        items = docker_json("/containers/json?all=1") or []
    return _project_from_items(items)


def container_id(service):
    items = docker_json("/containers/json?all=1")
    if not isinstance(items, list):
        return None
    project = _project_from_items(items)
    for item in items:
        labels = item.get("Labels") or {}
        if (labels.get("com.docker.compose.service") == service
                and labels.get("com.docker.compose.project") == project):
            return item.get("Id")
    return None


def container_list():
    """Список контейнеров agentport (для страницы логов в управлении)."""
    items = docker_json("/containers/json?all=1") or []
    project = _project_from_items(items)
    out = []
    for item in items:
        labels = item.get("Labels") or {}
        if labels.get("com.docker.compose.project") != project:
            continue
        service = labels.get("com.docker.compose.service")
        if not service:
            continue
        names = item.get("Names") or []
        out.append({
            "service": service,
            "name": names[0].lstrip("/") if names else "",
            "state": item.get("State", ""),
            "status": item.get("Status", ""),
        })
    out.sort(key=lambda c: c["service"])
    return out


def _demux_logs(body):
    """Разбирает мультиплексированный поток docker logs (stdout+stderr)."""
    out = []
    i = 0
    n = len(body)
    while i + 8 <= n:
        size = int.from_bytes(body[i + 4:i + 8], "big")
        i += 8
        chunk = body[i:i + size]
        i += size
        try:
            out.append(chunk.decode("utf-8", "replace"))
        except Exception:  # noqa: BLE001
            pass
    return "".join(out)


def services_payload():
    """Детальная информация по всем контейнерам проекта для страницы сервисов."""
    items = docker_json("/containers/json?all=1") or []
    project = _project_from_items(items)
    out = []
    for item in items:
        labels = item.get("Labels") or {}
        if labels.get("com.docker.compose.project") != project:
            continue
        service = labels.get("com.docker.compose.service")
        if not service:
            continue
        cid = item.get("Id")
        info = docker_json(f"/containers/{cid}/json") or {}
        state = info.get("State") or {}
        health = (state.get("Health") or {}).get("Status") or ""
        names = item.get("Names") or []
        running = bool(state.get("Running", item.get("State") == "running"))
        out.append({
            "service": service,
            "name": names[0].lstrip("/") if names else "",
            "state": item.get("State", ""),
            "status": item.get("Status", ""),
            "health": health,
            "running": running,
            "image": item.get("Image", ""),
            "restarts": info.get("RestartCount", 0),
            "started_at": state.get("StartedAt", ""),
            "managed": service in ALLOWED,
        })
    out.sort(key=lambda item: item["service"])
    return {
        "services": out,
        "allowed": sorted(ALLOWED),
        "sleep": {"at": SLEEP_AT, "services": SLEEP_SERVICES},
    }


def container_logs(service, tail=200, since=None):
    """Хвост логов контейнера через docker-socket-proxy (без raw-socket)."""
    cid = container_id(service)
    if cid is None:
        return None
    query = f"stdout=1&stderr=1&tail={int(tail)}"
    if isinstance(since, int) and since > 0:
        query += f"&since={since}"
    status, body = docker_request("GET", f"/containers/{cid}/logs?{query}")
    if status < 200 or status >= 300 or not body:
        return ""
    return _demux_logs(body)


def vpn_status():
    """Состояние ручного VPN-режима и содержимое compose.vpn.yaml."""
    cfg = os.path.join(REPO, "compose.vpn.yaml")
    enabled = os.path.isfile(os.path.join(REPO, ".agentport-vpn.enabled"))
    needs_down = os.path.isfile(os.path.join(REPO, ".agentport-vpn.needs-down"))
    services = []
    dns = []
    if os.path.isfile(cfg):
        try:
            with open(cfg, encoding="utf-8") as fh:
                lines = fh.read().splitlines()
        except OSError:
            lines = []
        section = None
        current = None
        dns_indent = None
        for line in lines:
            if not line.strip():
                continue
            indent = len(line) - len(line.lstrip())
            stripped = line.strip()
            if indent == 0:
                section = stripped.rstrip(":")
                current = None
                dns_indent = None
                continue
            if section != "services":
                continue
            if indent == 2 and stripped.endswith(":"):
                current = stripped[:-1]
                if current not in services:
                    services.append(current)
                dns_indent = None
                continue
            if not current:
                continue
            if stripped == "dns:":
                dns_indent = indent
            elif stripped.startswith("dns_search:"):
                dns_indent = None
            elif dns_indent is not None and indent > dns_indent and stripped.startswith("- "):
                value = stripped[2:].strip().strip('"')
                if value and value not in dns:
                    dns.append(value)
            elif dns_indent is not None and indent <= dns_indent:
                dns_indent = None
    return {
        "enabled": enabled,
        "needs_down": needs_down,
        "config": os.path.isfile(cfg),
        "services": services,
        "dns": dns,
    }


def _run_cmd(cmd, timeout=60):
    try:
        proc = subprocess.run(cmd, cwd=REPO, env=compose_env(),
                              capture_output=True, text=True, timeout=timeout)
        out = ((proc.stdout or "") + (proc.stderr or "")).strip()
        return proc.returncode == 0, out
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


def compose_services():
    """Сервисы, объявленные в текущем compose-проекте (для поиска orphans)."""
    values = read_env()
    base = ["docker", "compose", "--project-directory", REPO,
            "--project-name", _project_name()]
    if values.get("GUI", "0") == "1":
        base += ["--profile", "gui"]
    if values.get("HERMES", "0") == "1":
        base += ["--profile", "hermes"]
    for compose_file in (values.get("COMPOSE_FILE") or "compose.yaml").split(":"):
        if not compose_file:
            continue
        path = compose_file if os.path.isabs(compose_file) else os.path.join(REPO, compose_file)
        base += ["-f", path]
    try:
        proc = subprocess.run(base + ["config", "--services"], cwd=REPO,
                              env=compose_env(), capture_output=True, text=True,
                              timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return {line.strip() for line in (proc.stdout or "").splitlines() if line.strip()}


def _disk_usage(path):
    try:
        use = shutil.disk_usage(path)
    except OSError:
        return None
    percent = round(use.used * 100 / use.total) if use.total else 0
    return {"total": use.total, "used": use.used, "free": use.free, "percent": percent}


_BACKUP_LOCK = threading.Lock()
_BACKUP_JOB = {"running": False, "started": 0, "finished": 0, "ok": None,
               "output": "", "backup": None}


def _backup_root():
    return os.path.join(REPO, "backups")


def list_backups():
    root = _backup_root()
    if not os.path.isdir(root):
        return []
    out = []
    for name in os.listdir(root):
        if not re.fullmatch(r"\d{8}-\d{6}", name):
            continue
        path = os.path.join(root, name)
        if not os.path.isdir(path):
            continue
        files = []
        total = 0
        try:
            entries = sorted(os.listdir(path))
        except OSError:
            continue
        for fname in entries:
            fpath = os.path.join(path, fname)
            if not os.path.isfile(fpath):
                continue
            try:
                size = os.path.getsize(fpath)
                mtime = int(os.path.getmtime(fpath))
            except OSError:
                continue
            files.append({"name": fname, "size": size, "mtime": mtime})
            total += size
        try:
            created = int(os.path.getmtime(path))
        except OSError:
            created = 0
        out.append({"name": name, "created": created, "total": total, "files": files})
    out.sort(key=lambda item: item["name"], reverse=True)
    return out


def backup_job():
    with _BACKUP_LOCK:
        return dict(_BACKUP_JOB)


def start_backup():
    with _BACKUP_LOCK:
        if _BACKUP_JOB["running"]:
            return {"ok": False, "error": "бэкап уже выполняется", "job": dict(_BACKUP_JOB)}
        _BACKUP_JOB.update({"running": True, "started": int(time.time()), "finished": 0,
                            "ok": None, "output": "", "backup": None})
    threading.Thread(target=_run_backup, daemon=True).start()
    return {"ok": True, "started": True}


def _run_backup():
    ok = False
    output = ""
    backup = None
    try:
        proc = subprocess.run(["bash", "backup.sh"], cwd=REPO, env=compose_env(),
                              capture_output=True, text=True, timeout=3600)
        output = ((proc.stdout or "") + (proc.stderr or "")).strip()[-8000:]
        ok = proc.returncode == 0
        if ok:
            backups = list_backups()
            backup = backups[0]["name"] if backups else None
    except Exception as exc:  # noqa: BLE001
        output = str(exc)
    with _BACKUP_LOCK:
        _BACKUP_JOB.update({"running": False, "finished": int(time.time()), "ok": ok,
                            "output": output, "backup": backup})


def backup_file_path(name, fname):
    if not re.fullmatch(r"\d{8}-\d{6}", name or ""):
        return None
    if not re.fullmatch(r"[A-Za-z0-9._-]+", fname or "") or fname in (".", ".."):
        return None
    path = os.path.join(_backup_root(), name, fname)
    return path if os.path.isfile(path) else None


def delete_backup(name):
    if not re.fullmatch(r"\d{8}-\d{6}", name or ""):
        return False, "bad backup name"
    path = os.path.join(_backup_root(), name)
    if not os.path.isdir(path):
        return False, "backup not found"
    shutil.rmtree(path)
    return True, ""


SITE_FIELDS = (
    ("APP_HOST", "APP_PORT", "Портал", "app"),
    ("CLI_HOST", "CLI_PORT", "Терминал (CLI)", "cli"),
    ("GUI_HOST", "GUI_PORT", "GUI", "gui"),
    ("DSH_HOST", "DSH_PORT", "DeepSeek Harness", "dsh"),
    ("FILES_HOST", "FILES_PORT", "Файлы", "files"),
    ("CODE_HOST", "CODE_PORT", "VS Code", "code"),
    ("HERMES_HOST", "HERMES_PORT", "Hermes", "hermes"),
    ("AUTH_HOST", "", "Authelia", "auth"),
)


def _dir_size(path):
    total = 0
    if not os.path.isdir(path):
        return 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


def docker_usage_payload():
    """Сводка использования Docker и диска для обслуживания."""
    containers = docker_json("/containers/json?all=1&size=1") or []
    project = _project_from_items(containers)
    project_containers = [
        item for item in containers
        if (item.get("Labels") or {}).get("com.docker.compose.project") == project
    ]
    services = compose_services()
    cleanup_items = []
    for item in project_containers:
        labels = item.get("Labels") or {}
        service = labels.get("com.docker.compose.service") or ""
        if not service:
            continue
        state = item.get("State", "")
        names = item.get("Names") or []
        cleanup_items.append({
            "id": item.get("Id", ""),
            "name": names[0].lstrip("/") if names else "",
            "service": service,
            "state": state,
            "status": item.get("Status", ""),
            "image": item.get("Image", ""),
            "created": item.get("Created", 0),
            "size": item.get("SizeRw"),
            "running": state == "running",
            "orphan": bool(services is not None and service not in services),
            "oneoff": str(labels.get("com.docker.compose.oneoff", "")).lower() == "true",
            "removable": state != "running",
        })
    cleanup_items.sort(key=lambda c: (not c["orphan"], c["service"], c["name"]))
    images = docker_json("/images/json") or []
    images = images if isinstance(images, list) else []
    dangling = 0
    image_size = 0
    unused_images = []
    used_image_ids = {item.get("ImageID") for item in containers if item.get("ImageID")}
    for image in images:
        try:
            image_size += int(image.get("Size") or 0)
        except (TypeError, ValueError):
            pass
        tags = image.get("RepoTags") or []
        is_dangling = not tags or all(str(tag).startswith("<none>") for tag in tags)
        if is_dangling:
            dangling += 1
        try:
            usage_count = int(image.get("Containers"))
        except (TypeError, ValueError):
            usage_count = -1
        is_unused = usage_count == 0 if usage_count >= 0 else image.get("Id") not in used_image_ids
        if is_unused:
            unused_images.append(image)
    unused_image_size = 0
    for image in unused_images:
        try:
            unused_image_size += int(image.get("Size") or 0)
        except (TypeError, ValueError):
            pass
    unused_tagged = sum(
        1 for image in unused_images
        if any(not str(tag).startswith("<none>") for tag in (image.get("RepoTags") or []))
    )

    system = docker_json("/system/df") or {}
    system = system if isinstance(system, dict) else {}
    image_usage = system.get("ImageUsage") if isinstance(system.get("ImageUsage"), dict) else {}
    build_usage = system.get("BuildCacheUsage") if isinstance(system.get("BuildCacheUsage"), dict) else {}
    volume_usage = system.get("VolumeUsage") if isinstance(system.get("VolumeUsage"), dict) else {}
    image_reclaimable = image_usage.get("Reclaimable")
    if not isinstance(image_reclaimable, int):
        image_reclaimable = unused_image_size

    volume_usage_items = volume_usage.get("Items")
    if not isinstance(volume_usage_items, list):
        volume_usage_items = []
    volume_usage_by_name = {}
    for item in volume_usage_items:
        if isinstance(item, dict) and item.get("Name"):
            volume_usage_by_name[item["Name"]] = item.get("UsageData") or {}

    volumes_data = docker_json("/volumes") or {}
    volumes = volumes_data.get("Volumes") if isinstance(volumes_data, dict) else []
    volumes = volumes or []
    project_volumes = []
    volume_size = 0
    has_volume_size = False
    unused_volumes = []
    for vol in (volume_usage_items or volumes):
        if not isinstance(vol, dict):
            continue
        labels = vol.get("Labels") or {}
        usage = vol.get("UsageData") or volume_usage_by_name.get(vol.get("Name")) or {}
        usage = usage if isinstance(usage, dict) else {}
        refs = usage.get("RefCount")
        try:
            refs = int(refs) if refs is not None else None
        except (TypeError, ValueError):
            refs = None
        if refs == 0:
            size = usage.get("Size")
            if not isinstance(size, int):
                size = None
            unused_volumes.append({
                "name": vol.get("Name", ""),
                "size": size,
                "created": vol.get("CreatedAt") or "",
                "project": labels.get("com.docker.compose.project") == project,
            })
    unused_volumes.sort(key=lambda item: item["name"])
    volume_reclaimable = volume_usage.get("Reclaimable")
    if not isinstance(volume_reclaimable, int):
        volume_reclaimable = sum(item["size"] for item in unused_volumes if isinstance(item["size"], int))

    for vol in volumes:
        if not isinstance(vol, dict):
            continue
        labels = vol.get("Labels") or {}
        usage = vol.get("UsageData") or volume_usage_by_name.get(vol.get("Name")) or {}
        usage = usage if isinstance(usage, dict) else {}
        size = usage.get("Size") if isinstance(usage, dict) else None
        if isinstance(size, int):
            has_volume_size = True
            volume_size += size
        if labels.get("com.docker.compose.project") == project:
            project_volumes.append({
                "name": vol.get("Name", ""),
                "size": size if isinstance(size, int) else None,
            })
    project_volumes.sort(key=lambda item: item["name"])

    backups_dir = os.path.join(REPO, "backups")
    return {
        "disk": _disk_usage(REPO),
        "containers": {
            "total": len(containers),
            "running": sum(1 for item in containers if item.get("State") == "running"),
            "project": len(project_containers),
            "project_running": sum(
                1 for item in project_containers if item.get("State") == "running"),
        },
        "images": {
            "total": len(images),
            "size": image_size,
            "dangling": dangling,
            "unused": len(unused_images),
            "unused_tagged": unused_tagged,
            "unused_size": unused_image_size,
            "reclaimable": image_reclaimable,
        },
        "build_cache": {
            "total_size": build_usage.get("TotalSize", 0) if isinstance(build_usage, dict) else 0,
            "reclaimable": build_usage.get("Reclaimable", 0) if isinstance(build_usage, dict) else 0,
            "total": build_usage.get("TotalCount", 0) if isinstance(build_usage, dict) else 0,
            "active": build_usage.get("ActiveCount", 0) if isinstance(build_usage, dict) else 0,
        },
        "volumes": {
            "total": len(volumes),
            "size": volume_size if has_volume_size else None,
            "project": project_volumes,
            "unused": len(unused_volumes),
        },
        "unused_volumes": {
            "items": unused_volumes,
            "reclaimable": volume_reclaimable,
            "available": bool(volume_usage_items or any(
                isinstance(vol.get("UsageData"), dict) for vol in volumes if isinstance(vol, dict)
            )),
        },
        "networks": {"project": len(_docker_networks())},
        "cleanup": {
            "compose_services": sorted(services) if services is not None else None,
            "containers": cleanup_items,
        },
        "backups": {
            "path": backups_dir,
            "exists": os.path.isdir(backups_dir),
            "size": _dir_size(backups_dir),
        },
    }


POWER_EVENT_INTERVALS = {
    "status": 3.0,
    "services": 3.0,
    "update": 1.0,
    "backups": 1.5,
}


def power_event_snapshot(stream):
    """Снимок для SSE-потока страниц управления."""
    if stream == "update":
        return update_status()
    if stream == "backups":
        return {"ok": True, "backups": list_backups(), "job": backup_job()}
    if stream == "services":
        return services_payload()
    services, health = services_state()
    return {"services": services, "health": health}


def prune_dangling_images():
    filters = quote(json.dumps({"dangling": ["true"]}))
    status, body = docker_request("POST", "/images/prune?filters=" + filters)
    if status < 200 or status >= 300:
        error = f"Docker API: HTTP {status}" if status else "Docker API недоступен"
        return {"ok": False, "error": error}
    try:
        data = json.loads(body)
    except ValueError:
        data = {}
    return {
        "ok": True,
        "space_reclaimed": data.get("SpaceReclaimed", 0),
        "deleted": len(data.get("ImagesDeleted") or []),
    }


def prune_unused_images():
    """Удаляет все неиспользуемые образы Docker (dangling и tagged)."""
    filters = quote(json.dumps({"dangling": ["false"]}))
    status, body = docker_request("POST", "/images/prune?filters=" + filters)
    if status < 200 or status >= 300:
        error = f"Docker API: HTTP {status}" if status else "Docker API недоступен"
        return {"ok": False, "error": error}
    try:
        data = json.loads(body)
    except ValueError:
        data = {}
    return {
        "ok": True,
        "space_reclaimed": data.get("SpaceReclaimed", 0),
        "deleted": len(data.get("ImagesDeleted") or []),
    }


def prune_build_cache():
    """Удаляет неиспользуемый build cache Docker."""
    status, body = docker_request("POST", "/build/prune")
    if status < 200 or status >= 300:
        error = f"Docker API: HTTP {status}" if status else "Docker API недоступен"
        return {"ok": False, "error": error}
    try:
        data = json.loads(body)
    except ValueError:
        data = {}
    return {
        "ok": True,
        "space_reclaimed": data.get("SpaceReclaimed", 0),
        "deleted": len(data.get("CachesDeleted") or []),
    }


def remove_unused_volumes(names):
    """Удаляет только явно выбранные тома с RefCount == 0."""
    names = {name for name in (names or []) if name}
    if not names:
        return {"ok": False, "error": "не выбраны тома"}
    system = docker_json("/system/df") or {}
    if not isinstance(system, dict):
        return {"ok": False, "error": "Docker API недоступен"}
    volume_usage = system.get("VolumeUsage") if isinstance(system.get("VolumeUsage"), dict) else {}
    items = volume_usage.get("Items")
    if not isinstance(items, list):
        return {"ok": False, "error": "Docker не вернул список томов"}
    allowed = set()
    for vol in items:
        if not isinstance(vol, dict):
            continue
        name = vol.get("Name") or ""
        usage = vol.get("UsageData") if isinstance(vol.get("UsageData"), dict) else {}
        try:
            refs = int(usage.get("RefCount"))
        except (TypeError, ValueError):
            refs = None
        if name in names and refs == 0:
            allowed.add(name)
    if not allowed:
        return {"ok": False, "error": "выбранные тома не найдены или используются"}
    deleted = []
    errors = []
    for name in sorted(allowed):
        status, _ = docker_request("DELETE", "/volumes/" + quote(name, safe=""))
        if 200 <= status < 300:
            deleted.append(name)
        else:
            errors.append({"name": name, "error": f"Docker API: HTTP {status}"})
    return {"ok": True, "deleted": deleted, "errors": errors}


def remove_old_containers(ids=None, orphans=False):
    """Удаляет только остановленные контейнеры проекта agentport.

    ids — явный список container id; orphans=True — все остановленные
    контейнеры с меткой compose-проекта, сервис которых отсутствует в текущем
    compose-файле. Запущенные контейнеры никогда не удаляются.
    """
    ids = {cid for cid in (ids or []) if cid}
    if not ids and not orphans:
        return {"ok": False, "error": "не выбраны контейнеры"}
    items = docker_json("/containers/json?all=1") or []
    project = _project_from_items(items)
    services = compose_services() if orphans else None
    if orphans and services is None:
        return {"ok": False, "error": "не удалось определить сервисы compose"}
    allowed = []
    skipped = []
    for item in items:
        labels = item.get("Labels") or {}
        if labels.get("com.docker.compose.project") != project:
            continue
        cid = item.get("Id", "")
        service = labels.get("com.docker.compose.service") or ""
        if ids and cid not in ids:
            continue
        if orphans and (not service or service in services):
            continue
        names = item.get("Names") or []
        name = names[0].lstrip("/") if names else cid
        if item.get("State") == "running":
            skipped.append({"name": name, "reason": "running"})
            continue
        allowed.append((cid, name))
    deleted = []
    errors = []
    for cid, name in allowed:
        status, _ = docker_request("DELETE", f"/containers/{cid}?v=0")
        if 200 <= status < 300:
            deleted.append(name)
        else:
            errors.append({"name": name, "error": f"Docker API: HTTP {status}"})
    return {"ok": True, "deleted": deleted, "skipped": skipped, "errors": errors}


def _site_list(values=None):
    values = values if values is not None else read_env()
    local_http = values.get("LOCAL_HTTP", "0") == "1"
    sites = []
    for host_key, port_key, label, site_id in SITE_FIELDS:
        host = values.get(host_key, "")
        port = values.get(port_key, "") if port_key else ""
        if not host:
            continue
        if local_http:
            if not port:
                continue
            url = f"http://localhost:{port}"
        else:
            url = f"https://{host}"
        sites.append({"id": site_id, "label": label, "host": host,
                      "port": port, "url": url})
    return local_http, sites


def _parse_openssl_date(value):
    raw = (value or "").replace(" GMT", "").strip()
    if not raw:
        return None, None
    try:
        dt = datetime.datetime.strptime(raw, "%b %d %H:%M:%S %Y")
        dt = dt.replace(tzinfo=datetime.UTC)
    except ValueError:
        return None, raw
    days = int((dt - datetime.datetime.now(datetime.UTC)).total_seconds() // 86400)
    return days, dt.isoformat()


def _tls_certificate(host):
    if not shutil.which("openssl"):
        return {"host": host, "error": "openssl не найден"}
    try:
        proc = subprocess.run(
            ["openssl", "s_client", "-connect", "caddy:443",
             "-servername", host, "-showcerts"],
            input="", text=True, capture_output=True, timeout=6)
    except Exception as exc:  # noqa: BLE001
        return {"host": host, "error": str(exc)}
    out = proc.stdout or ""
    match = re.search(
        r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", out, re.S)
    if not match:
        detail = ((proc.stderr or "") + (proc.stdout or "")).strip()[-200:]
        return {"host": host, "error": detail or "сертификат не получен"}
    try:
        proc2 = subprocess.run(
            ["openssl", "x509", "-noout", "-subject", "-issuer", "-enddate"],
            input=match.group(0), text=True, capture_output=True, timeout=5)
    except Exception as exc:  # noqa: BLE001
        return {"host": host, "error": str(exc)}
    data = {}
    for line in (proc2.stdout or "").splitlines():
        if "=" in line:
            key, _, value = line.partition("=")
            data[key.strip()] = value.strip()
    days_left, expires = _parse_openssl_date(data.get("notAfter", ""))
    return {
        "host": host,
        "subject": data.get("subject", ""),
        "issuer": data.get("issuer", ""),
        "not_after": expires or data.get("notAfter", ""),
        "days_left": days_left,
    }


def _ca_info():
    path = os.path.join(REPO, "caddy-root.crt")
    if not os.path.isfile(path):
        return {"exists": False}
    if not shutil.which("openssl"):
        return {"exists": True, "error": "openssl не найден"}
    try:
        proc = subprocess.run(
            ["openssl", "x509", "-noout", "-subject", "-issuer", "-enddate",
             "-fingerprint", "-sha256", "-in", path],
            text=True, capture_output=True, timeout=5)
    except Exception as exc:  # noqa: BLE001
        return {"exists": True, "error": str(exc)}
    data = {}
    for line in (proc.stdout or "").splitlines():
        if "=" in line:
            key, _, value = line.partition("=")
            data[key.strip()] = value.strip()
    days_left, expires = _parse_openssl_date(data.get("notAfter", ""))
    return {
        "exists": True,
        "subject": data.get("subject", ""),
        "issuer": data.get("issuer", ""),
        "fingerprint": data.get("sha256 Fingerprint", ""),
        "not_after": expires or data.get("notAfter", ""),
        "days_left": days_left,
    }


def _docker_networks():
    items = docker_json("/networks") or []
    project = _project_name()
    out = []
    for item in items:
        labels = item.get("Labels") or {}
        if labels.get("com.docker.compose.project") != project:
            continue
        configs = (item.get("IPAM") or {}).get("Config") or []
        subnet = configs[0].get("Subnet", "") if configs else ""
        out.append({
            "name": item.get("Name", ""),
            "subnet": subnet,
            "driver": item.get("Driver", ""),
            "internal": bool(item.get("Internal")),
        })
    out.sort(key=lambda item: item["name"])
    return out


def docker_proxy_reachable():
    """Быстрая проверка TCP-доступа к docker-proxy без запроса к Docker API."""
    parsed = urlparse(DOCKER_HOST)
    if not parsed.hostname:
        return False
    port = parsed.port or (443 if parsed.scheme == "https" else 2375)
    try:
        with socket.create_connection((parsed.hostname, port), timeout=2):
            return True
    except OSError:
        return False


def health_payload():
    disk = _disk_usage(REPO)
    docker = docker_proxy_reachable()
    return {"ok": docker, "docker": docker, "disk": disk}


def network_payload():
    values = read_env()
    local_http, sites = _site_list(values)
    certificates = []
    if not local_http:
        hosts = []
        for site in sites:
            host = site["host"]
            if host and host not in hosts:
                hosts.append(host)
        if hosts:
            workers = min(8, len(hosts))
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
                certificates = list(pool.map(_tls_certificate, hosts))
    return {
        "local_http": local_http,
        "sites": sites,
        "certificates": certificates,
        "ca": _ca_info(),
        "networks": _docker_networks(),
        "vpn": vpn_status(),
        "domain": {
            "name": values.get("DOMAIN", ""),
            "acme_email": values.get("ACME_EMAIL", ""),
            "caddy_global": values.get("CADDY_GLOBAL", ""),
        },
        "note": "Записи в /etc/hosts и доверие к CA проверяются на хосте: "
                "./scripts/doctor.sh.",
    }


def diagnostics_payload():
    """Сводка проверок обслуживания агентпорта для экрана «Диагностика»."""
    checks = []

    ver = docker_json("/version") or {}
    checks.append({
        "id": "docker",
        "label": "Docker API",
        "state": "ok" if ver.get("Version") else "error",
        "detail": ver.get("Version") or "недоступен",
        "output": "",
    })

    ok, out = _run_cmd(["docker", "compose", "config", "-q"], 30)
    checks.append({
        "id": "compose",
        "label": "Compose config",
        "state": "ok" if ok else "error",
        "detail": "валиден" if ok else "ошибка",
        "output": out[-2000:],
    })

    ok, out = _run_cmd(["bash", "scripts/check-env.sh"], 60)
    checks.append({
        "id": "env",
        "label": ".env",
        "state": "ok" if ok else "error",
        "detail": (out.splitlines()[-1] if out else ("OK" if ok else "ошибка")),
        "output": out[-2000:],
    })

    values = read_env()
    expected = ["power", "docker-proxy", "caddy", "auth-proxy", "authelia",
                "shell", "files", "code", "dsh"]
    if values.get("GUI", "0") == "1":
        expected += ["desktop", "browser", "browser-cdp"]
    if values.get("HERMES", "0") == "1":
        expected.append("hermes")
    containers = container_list()
    running = {c["service"] for c in containers if c.get("state") == "running"}
    missing = [name for name in expected if name not in running]
    checks.append({
        "id": "services",
        "label": "Контейнеры",
        "state": "ok" if not missing else "error",
        "detail": "все запущены" if not missing else "не запущены: " + ", ".join(missing),
        "output": "",
    })

    _, health = services_state()
    unhealthy = [name for name, value in health.items() if value == "unhealthy"]
    starting = [name for name, value in health.items() if value == "starting"]
    health_state = "error" if unhealthy else ("warn" if starting else "ok")
    health_detail = "все здоровы" if health_state == "ok" else (
        ("нездоровы: " + ", ".join(unhealthy)) if unhealthy else
        ("запускаются: " + ", ".join(starting)))
    checks.append({
        "id": "health",
        "label": "Healthcheck",
        "state": health_state,
        "detail": health_detail,
        "output": "",
    })

    vpn = vpn_status()
    if vpn["enabled"] or vpn["config"]:
        parts = ["включён" if vpn["enabled"] else "конфиг есть"]
        if vpn["services"]:
            parts.append("сервисы: " + ", ".join(vpn["services"]))
        if vpn["needs_down"]:
            parts.append("нужно пересоздать сети")
        vpn_state = "warn" if vpn["needs_down"] else "ok"
        vpn_detail = "; ".join(parts)
    else:
        vpn_state, vpn_detail = "ok", "выключен"
    checks.append({
        "id": "vpn",
        "label": "VPN-режим",
        "state": vpn_state,
        "detail": vpn_detail,
        "output": "",
    })

    disk = _disk_usage(REPO)
    if disk:
        disk_state = "error" if disk["percent"] >= 95 else (
            "warn" if disk["percent"] >= 85 else "ok")
        disk_detail = "{}% занято, свободно {} ГБ".format(
            disk["percent"], round(disk["free"] / 1073741824, 1))
    else:
        disk_state, disk_detail = "warn", "не удалось определить"
    checks.append({
        "id": "disk",
        "label": "Диск",
        "state": disk_state,
        "detail": disk_detail,
        "output": "",
    })

    return {
        "ok": all(check["state"] != "error" for check in checks),
        "checks": checks,
        "generated": int(time.time()),
        "note": "Проверки уровня хоста (CA в системе, /etc/hosts, порты) недоступны "
                "из контейнера — запусти ./scripts/doctor.sh на хосте.",
    }


def is_running(cid):
    data = docker_json(f"/containers/{cid}/json") or {}
    return bool((data.get("State") or {}).get("Running"))


def services_state():
    """Состояние веб-сервисов и их healthcheck по Docker API."""
    status = {name: False for name in STATUS_SERVICES}
    health = {}
    running = {}
    items = docker_json("/containers/json?all=1") or []
    project = _project_from_items(items)
    for item in items:
        labels = item.get("Labels") or {}
        if labels.get("com.docker.compose.project") != project:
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


def start_service(service):
    """Стартует сервис и его спутники (browser-cdp) в правильном порядке."""
    cid = container_id(service)
    if cid is None:
        return False
    if not is_running(cid) and not docker_post(f"/containers/{cid}/start"):
        return False
    for name in SERVICE_COMPANIONS.get(service, ()):
        cid = container_id(name)
        if cid is None:
            return False
        if not is_running(cid) and not docker_post(f"/containers/{cid}/start"):
            return False
    return True


def stop_service(service):
    """Останавливает спутники, затем сам сервис."""
    for name in SERVICE_COMPANIONS.get(service, ()):
        cid = container_id(name)
        if cid is not None and is_running(cid):
            if not docker_post(f"/containers/{cid}/stop?t=8"):
                return False
    cid = container_id(service)
    if cid is None or not is_running(cid):
        return False
    return docker_post(f"/containers/{cid}/stop?t=8")


def sleep_services(only=None):
    targets = [only] if only in ALLOWED else SLEEP_SERVICES
    return {svc: stop_service(svc) for svc in targets}


def _restart_later(cid):
    time.sleep(1)
    if not docker_post(f"/containers/{cid}/restart?t=10"):
        # На случай, если прокси не разрешает restart, делаем stop+start.
        docker_post(f"/containers/{cid}/stop?t=10")
        time.sleep(2)
        docker_post(f"/containers/{cid}/start")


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



# ---------------------------------------------------------------------------
# Секреты и подключения (универсальный брокер).
# Секция не читает и не изменяет .env/.env.global — это отдельный слой.
# ---------------------------------------------------------------------------

def _secrets_dir(create=False):
    if create:
        os.makedirs(SECRETS_DIR, mode=0o700, exist_ok=True)
        try:
            os.chmod(SECRETS_DIR, 0o700)
        except OSError:
            pass
    return SECRETS_DIR


def _atomic_private(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp." + str(os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _read_json_file(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _secret_value_path(sid):
    return os.path.join(SECRETS_DIR, sid + ".value")


def _secret_meta_path(sid):
    return os.path.join(SECRETS_DIR, sid + ".meta.json")


def _connector_path(cid):
    return os.path.join(SECRETS_DIR, cid + ".connector.json")


def read_secret_meta(sid):
    if not SECRET_ID_RE.fullmatch(sid or ""):
        return None
    meta = _read_json_file(_secret_meta_path(sid))
    if not meta or meta.get("id") != sid:
        return None
    return meta


def secret_configured(sid):
    try:
        return os.path.getsize(_secret_value_path(sid)) > 0
    except OSError:
        return False


def write_secret(sid, kind, value):
    sid = str(sid or "").strip()
    if not SECRET_ID_RE.fullmatch(sid):
        raise ValueError("bad secret id")
    kind = str(kind or "api-key").strip()
    if not SECRET_KIND_RE.fullmatch(kind):
        raise ValueError("bad kind")
    if not isinstance(value, str):
        raise ValueError("bad value")
    value = value.strip()
    if not value or len(value) > 8192 or any(ch in value for ch in "\r\n\x00"):
        raise ValueError("bad value")
    _secrets_dir(create=True)
    _atomic_private(_secret_value_path(sid), value)
    meta = {"id": sid, "kind": kind, "updated_at": int(time.time())}
    _atomic_private(_secret_meta_path(sid), json.dumps(meta, ensure_ascii=False))
    return meta


def delete_secret(sid):
    if not SECRET_ID_RE.fullmatch(sid or ""):
        raise ValueError("bad secret id")
    for path in (_secret_value_path(sid), _secret_meta_path(sid)):
        try:
            os.unlink(path)
        except OSError:
            pass


def list_secrets():
    try:
        names = sorted(os.listdir(SECRETS_DIR))
    except OSError:
        names = []
    items = []
    for name in names:
        if not name.endswith(".meta.json"):
            continue
        sid = name[: -len(".meta.json")]
        if not SECRET_ID_RE.fullmatch(sid):
            continue
        meta = read_secret_meta(sid)
        if meta:
            items.append(meta)
    return items


def read_connector(cid):
    if not SECRET_ID_RE.fullmatch(cid or ""):
        return None
    data = _read_json_file(_connector_path(cid))
    if not data or data.get("id") != cid:
        return None
    return data


def list_connectors():
    try:
        names = sorted(os.listdir(SECRETS_DIR))
    except OSError:
        names = []
    items = []
    for name in names:
        if not name.endswith(".connector.json"):
            continue
        cid = name[: -len(".connector.json")]
        if not SECRET_ID_RE.fullmatch(cid):
            continue
        data = read_connector(cid)
        if data:
            items.append(data)
    return items


def ensure_signing_key():
    path = os.path.join(SECRETS_DIR, ".signing-key")
    try:
        with open(path, encoding="utf-8") as fh:
            if fh.read().strip():
                return
    except OSError:
        pass
    _secrets_dir(create=True)
    _atomic_private(path, _secrets.token_hex(32))


def _connector_string_list(value, field):
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("bad " + field)
    out = []
    for item in value:
        text = str(item).strip()
        if not text or len(text) > 256:
            raise ValueError("bad " + field)
        if text not in out:
            out.append(text)
    return out


def _normalize_connector(data, existing=None):
    if not isinstance(data, dict):
        raise ValueError("bad body")
    cid = str(data.get("id") or "").strip()
    if not SECRET_ID_RE.fullmatch(cid):
        raise ValueError("bad connector id")
    ctype = str(data.get("type") or "http").strip()
    if ctype not in CONNECTOR_TYPES:
        raise ValueError("unsupported connector type")
    upstream = str(data.get("upstream") or "").strip()
    parsed = urlparse(upstream)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("bad upstream")
    if parsed.username or parsed.password:
        raise ValueError("upstream must not contain credentials")
    if parsed.query or parsed.fragment:
        raise ValueError("upstream must not contain query or fragment")
    raw_auth = data.get("auth") or {}
    if not isinstance(raw_auth, dict):
        raise ValueError("bad auth")
    auth = {}
    secret_id = str(raw_auth.get("secret") or "").strip()
    if secret_id:
        if not SECRET_ID_RE.fullmatch(secret_id):
            raise ValueError("bad auth secret")
        auth["secret"] = secret_id
    kind = str(raw_auth.get("kind") or "header").strip()
    if kind != "header":
        raise ValueError("unsupported auth kind")
    auth["kind"] = kind
    header = str(raw_auth.get("header") or "Authorization").strip()
    if not HEADER_NAME_RE.fullmatch(header):
        raise ValueError("bad auth header")
    auth["header"] = header
    if "scheme" in raw_auth:
        scheme = str(raw_auth.get("scheme") or "").strip()
    else:
        scheme = "Bearer"
    if scheme and not re.fullmatch(r"^[A-Za-z0-9._-]{1,32}$", scheme):
        raise ValueError("bad auth scheme")
    auth["scheme"] = scheme
    raw_allow = data.get("allow") or {}
    if not isinstance(raw_allow, dict):
        raise ValueError("bad allow")
    allow = {
        "models": _connector_string_list(raw_allow.get("models"), "allow.models"),
        "tools": _connector_string_list(raw_allow.get("tools"), "allow.tools"),
        "paths": _connector_string_list(raw_allow.get("paths"), "allow.paths"),
    }
    for path in allow["paths"]:
        if not path.startswith("/"):
            raise ValueError("bad allow.paths")
    raw_env_inject = data.get("env_inject") or {}
    if not isinstance(raw_env_inject, dict):
        raise ValueError("bad env_inject")
    env_inject = {
        "tools": _connector_string_list(
            raw_env_inject.get("tools"), "env_inject.tools"
        ),
    }
    raw_env = raw_env_inject.get("env") or {}
    if not isinstance(raw_env, dict):
        raise ValueError("bad env_inject.env")
    env = {}
    for key, value in raw_env.items():
        name = str(key).strip()
        if not ENV_NAME_RE.fullmatch(name):
            raise ValueError("bad env name")
        if (not isinstance(value, str) or len(value) > 2048
                or any(ch in value for ch in "\r\n\x00")):
            raise ValueError("bad env value")
        env[name] = value
    env_inject["env"] = env
    if "public" in data:
        if not isinstance(data.get("public"), bool):
            raise ValueError("bad public")
        public = data["public"]
    else:
        public = bool(existing.get("public", False)) if existing else False
    conf = {
        "id": cid,
        "type": ctype,
        "upstream": upstream,
        "auth": auth,
        "allow": allow,
        "env_inject": env_inject,
        "public": public,
        "enabled": bool(data.get("enabled", True)),
    }
    if existing:
        conf["broker_token"] = (str(existing.get("broker_token") or "")
                                or _secrets.token_hex(24))
        conf["revocation_epoch"] = int(existing.get("revocation_epoch") or 0)
    else:
        conf["broker_token"] = (str(data.get("broker_token") or "").strip()
                                or _secrets.token_hex(24))
        conf["revocation_epoch"] = 0
    return conf


def write_connector(data):
    raw_id = str((data or {}).get("id") or "").strip()
    existing = read_connector(raw_id) if SECRET_ID_RE.fullmatch(raw_id) else None
    conf = _normalize_connector(data, existing=existing)
    ensure_signing_key()
    _secrets_dir(create=True)
    _atomic_private(_connector_path(conf["id"]),
                    json.dumps(conf, ensure_ascii=False, indent=2))
    return conf


def delete_connector(cid):
    if not SECRET_ID_RE.fullmatch(cid or ""):
        raise ValueError("bad connector id")
    try:
        os.unlink(_connector_path(cid))
    except OSError:
        pass


def revoke_connector(cid):
    conf = read_connector(cid)
    if conf is None:
        raise ValueError("connector not found")
    conf["revocation_epoch"] = int(conf.get("revocation_epoch") or 0) + 1
    _atomic_private(_connector_path(cid),
                    json.dumps(conf, ensure_ascii=False, indent=2))
    return conf


def rotate_connector_token(cid):
    conf = read_connector(cid)
    if conf is None:
        raise ValueError("connector not found")
    conf["broker_token"] = _secrets.token_hex(24)
    _atomic_private(_connector_path(cid),
                    json.dumps(conf, ensure_ascii=False, indent=2))
    return conf


def connector_record(conf):
    item = dict(conf)
    item["base_url"] = BROKER_PUBLIC_URL + "/c/" + conf["id"]
    return item


def connector_running():
    if not CONNECTORS_APPLY:
        return None
    items = docker_json("/containers/json?all=1")
    if items is None:
        return False
    project = _project_from_items(items)
    for item in items:
        labels = item.get("Labels") or {}
        if (labels.get("com.docker.compose.service") == "connector-broker"
                and labels.get("com.docker.compose.project") == project):
            return (item.get("State") or "").lower() == "running"
    return False


def secrets_payload():
    items = []
    for meta in list_secrets():
        sid = meta["id"]
        used_by = secret_used_by(sid)
        items.append({
            "id": sid,
            "kind": meta.get("kind", "api-key"),
            "configured": secret_configured(sid),
            "used_by": used_by,
            "updated_at": meta.get("updated_at"),
        })
    return {"items": items}


def secret_used_by(sid):
    return [c["id"] for c in list_connectors()
            if (c.get("auth") or {}).get("secret") == sid]


def connectors_payload():
    return {
        "items": [connector_record(conf) for conf in list_connectors()],
        "broker_url": BROKER_PUBLIC_URL,
        "running": connector_running(),
    }


def apply_connectors():
    if not CONNECTORS_APPLY:
        return {"applying": False, "reason": "apply disabled"}
    if not os.path.isfile(ENV_FILE) or not os.path.isfile(COMPOSE_FILE):
        return {"applying": False,
                "reason": "нет .env или compose.yaml (проверь AGENTPORT_REPO_PATH)"}
    values = read_env()
    base = ["docker", "compose", "--project-directory", REPO,
            "--project-name", _project_name()]
    for compose_file in (values.get("COMPOSE_FILE") or "compose.yaml").split(":"):
        if not compose_file:
            continue
        path = compose_file if os.path.isabs(compose_file) else os.path.join(REPO, compose_file)
        base += ["-f", path]
    cmd = base + [
        "--profile", "connectors", "up", "-d", "--no-build",
        "connector-broker", "figma-developer-mcp",
    ]
    try:
        proc = subprocess.run(cmd, cwd=REPO, env=compose_env(),
                              capture_output=True, text=True, timeout=180)
    except Exception as exc:  # noqa: BLE001
        return {"applying": False, "reason": str(exc)[-600:]}
    if proc.returncode != 0:
        return {"applying": False,
                "reason": (proc.stderr or proc.stdout or "connector-broker failed")[-600:]}
    return {"applying": True, "reason": "connector-broker и figma-developer-mcp запущены"}


def ensure_figma_mcp_connector():
    """Создать/поддерживать публичный внутренний MCP-коннектор Figma.

    Сервис figma-developer-mcp доступен только брокеру; агенты ходят через
    /c/figma-developer-mcp/mcp. Публичность нужна, чтобы глобальный MCP был
    доступен всем агентам без раздачи broker-токенов по их конфигам.
    """
    if not secret_configured(FIGMA_MCP_SECRET_ID):
        return None
    existing = read_connector(FIGMA_MCP_CONNECTOR_ID)
    desired = {
        "id": FIGMA_MCP_CONNECTOR_ID,
        "type": "mcp",
        "upstream": FIGMA_MCP_UPSTREAM,
        "public": True,
    }
    if existing is None:
        return write_connector({
            **desired,
            "enabled": True,
            "auth": {},
            "allow": {},
            "env_inject": {},
        })
    current = dict(existing)
    current.update(desired)
    # enabled сохраняем: если пользователь отключил коннектор, не включаем
    # обратно и не пишем глобальные MCP-настройки (реестр его не покажет).
    current["enabled"] = bool(existing.get("enabled", True))
    if all(existing.get(k) == v for k, v in desired.items()):
        return existing
    return write_connector(current)


def _ensure_default_connectors():
    """Создать Figma MCP-коннектор и применить compose (брокер + сервис)."""
    try:
        conf = ensure_figma_mcp_connector()
    except Exception as exc:  # noqa: BLE001
        print(f"default connectors: {exc}", flush=True)
        return False
    if conf is None:
        return True
    if not CONNECTORS_APPLY:
        return True
    # Всегда применяем: так обновляются образ/конфиг уже запущенного
    # connector-broker и поднимается figma-developer-mcp. Если всё уже
    # актуально, compose up — быстрый no-op.
    result = apply_connectors()
    if not result.get("applying"):
        print(f"default connectors: {result.get('reason')}", flush=True)
        return False
    return True


def _default_connectors_worker():
    """Фоновый старт: дождаться секрета, создать коннектор и применить compose."""
    for _ in range(24):
        if not secret_configured(FIGMA_MCP_SECRET_ID):
            return
        if _ensure_default_connectors():
            return
        time.sleep(5)


def _git_secret_value(sid):
    """Прочитать значение секрета для одноразового входа через git-auth-helper."""
    if not isinstance(sid, str) or not SECRET_ID_RE.fullmatch(sid):
        raise ValueError("bad secret id")
    try:
        with open(_secret_value_path(sid), encoding="utf-8") as fh:
            token = fh.read().strip()
    except OSError:
        raise ValueError("secret is not configured") from None
    if not token:
        raise ValueError("secret is not configured")
    if len(token) > 8192:
        raise ValueError("token too long")
    return token


def _git_error_text(text, token):
    value = str(text or "")
    if token:
        value = value.replace(token, "***")
    return value[:600] or "git-auth failed"


def _git_auth_helper_login(provider, host, token):
    """Отправить токен доверенному git-auth-helper (сеть net_power)."""
    body = json.dumps({
        "provider": provider,
        "host": host,
        "token": token,
    }).encode("utf-8")
    req = urllib.request.Request(
        GIT_AUTH_URL + "/login",
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Agentport": "1",
        },
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=90) as resp:
            raw = resp.read(65536)
    except urllib.error.HTTPError as exc:
        error = ""
        try:
            payload = json.loads(exc.read(65536).decode("utf-8"))
            if isinstance(payload, dict):
                error = str(payload.get("error") or "")
        except (OSError, ValueError, UnicodeDecodeError):
            pass
        return False, _git_error_text(error or f"git-auth helper HTTP {exc.code}", token)
    except Exception as exc:  # noqa: BLE001
        print(f"git-auth helper: {exc}", flush=True)
        return False, "git-auth helper unavailable"
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return False, "git-auth helper returned invalid response"
    if not isinstance(payload, dict) or not payload.get("ok"):
        error = payload.get("error") if isinstance(payload, dict) else ""
        return False, _git_error_text(error or "git-auth failed", token)
    return True, {
        "login": str(payload.get("login") or ""),
        "provider": provider,
        "host": host,
    }


def git_secret_login(sid, provider, host):
    """Войти в gh/glab, используя значение выбранного секрета."""
    if provider not in GIT_PROVIDERS:
        return False, "bad provider"
    if not isinstance(host, str) or not GIT_HOST_RE.fullmatch(host):
        return False, "bad host"
    try:
        token = _git_secret_value(sid)
    except ValueError as exc:
        return False, str(exc)
    return _git_auth_helper_login(provider, host, token)


RATE_LIMIT = 60
RATE_WINDOW = 60
RATE: dict[str, list[float]] = {}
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
    protocol_version = "HTTP/1.1"

    def _csrf(self):
        if self.headers.get("X-Agentport") == "1" and same_origin(self.headers):
            return True
        self._send({"status": "error", "message": "csrf"}, 403)
        return False

    def _audit(self, action, detail=""):
        audit_write(action, detail, self.headers.get("Remote-User", "-"))

    def _rate(self):
        key = self.headers.get("Remote-User") or self.client_address[0]
        if rate_ok(key):
            return True
        self._send({"status": "error", "message": "rate limit"}, 429)
        return False

    def _json_body(self, limit=1024 * 1024):
        try:
            length = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            raise ValueError("empty body")
        if length > limit:
            raise ValueError("body too large")
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ValueError("bad json") from None
        if not isinstance(data, dict):
            raise ValueError("bad body")
        return data

    def _send(self, payload, status=200):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _sse_power(self, stream):
        """SSE-поток со снимками состояния; клиент получает изменения без polling."""
        interval = POWER_EVENT_INTERVALS.get(stream, 3.0)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        last = None
        last_sent = time.time()
        try:
            while True:
                try:
                    payload = power_event_snapshot(stream)
                    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True)
                except Exception as exc:  # noqa: BLE001
                    encoded = json.dumps({"ok": False, "error": str(exc)},
                                         ensure_ascii=False)
                if encoded != last:
                    self.wfile.write(b"data: " + encoded.encode("utf-8") + b"\n\n")
                    self.wfile.flush()
                    last = encoded
                    last_sent = time.time()
                elif time.time() - last_sent >= 15:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    last_sent = time.time()
                time.sleep(interval)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    def _send_file(self, path, download_name):
        try:
            size = os.path.getsize(path)
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition",
                             'attachment; filename="' + download_name + '"')
            self.send_header("Content-Length", str(size))
            self.end_headers()
            with open(path, "rb") as fh:
                shutil.copyfileobj(fh, self.wfile)
        except OSError:
            self._send({"ok": False, "error": "file not found"}, 404)

    def do_GET(self):  # noqa: N802
        if not self._rate():
            return
        path = urlparse(self.path).path
        if path == "/healthz":
            payload = health_payload()
            self._send(payload, 200 if payload["ok"] else 503)
            return
        if path == "/api/env":
            self._send({"ok": True, **env_payload()})
            return
        if path == "/api/secrets":
            self._send({"ok": True, **secrets_payload()})
            return
        if path == "/api/connectors":
            self._send({"ok": True, **connectors_payload()})
            return
        if path == "/api/power/events":
            q = parse_qs(urlparse(self.path).query)
            stream = (q.get("stream") or ["status"])[0]
            if stream not in POWER_EVENT_INTERVALS:
                self._send({"ok": False, "error": "unknown stream"}, 400)
                return
            self._sse_power(stream)
            return
        if path == "/api/power/status":
            services, health = services_state()
            self._send({"services": services, "health": health})
            return
        if path == "/api/power/containers":
            self._send({"containers": container_list()})
            return
        if path == "/api/power/services":
            self._send(services_payload())
            return
        if path == "/api/power/logs":
            q = parse_qs(urlparse(self.path).query)
            service = (q.get("service") or [""])[0]
            try:
                tail = int((q.get("tail") or ["200"])[0])
            except ValueError:
                tail = 200
            tail = max(10, min(tail, 2000))
            try:
                since = int((q.get("since") or ["0"])[0])
            except ValueError:
                since = 0
            logs = container_logs(service, tail, since if since > 0 else None)
            if logs is None:
                self._send({"ok": False, "error": "container not found"}, 404)
                return
            self._send({"ok": True, "service": service, "logs": logs})
            return
        if path == "/api/power/diagnostics":
            self._send(diagnostics_payload())
            return
        if path == "/api/power/network":
            self._send(network_payload())
            return
        if path == "/api/power/docker":
            self._send(docker_usage_payload())
            return
        if path == "/api/power/backups":
            self._send({"ok": True, "backups": list_backups(), "job": backup_job()})
            return
        if path == "/api/power/backups/download":
            q = parse_qs(urlparse(self.path).query)
            backup = (q.get("backup") or [""])[0]
            fname = (q.get("file") or [""])[0]
            fpath = backup_file_path(backup, fname)
            if fpath is None:
                self._send({"ok": False, "error": "file not found"}, 404)
                return
            self._send_file(fpath, fname)
            return
        if path == "/api/power/update":
            self._send(update_status())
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
        scope = (q.get("scope") or [""])[0]
        if scope == "global":
            error = validate_global_env(key, value)
            if error:
                self._send({"ok": False, "reason": error}, 400)
                return
            write_global_env(key, value)
            self._audit("env.global.set", "key=" + key)
            result = apply_env(recreate_agents=True)
            self._send({"ok": True, **result, **env_payload()})
            return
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
        q = parse_qs(url.query)
        if url.path == "/api/power/backups":
            name = (q.get("name") or [""])[0]
            ok, error = delete_backup(name)
            if not ok:
                status = 404 if error == "backup not found" else 400
                self._send({"ok": False, "error": error}, status)
                return
            self._audit("backup.delete", "name=" + name)
            self._send({"ok": True})
            return
        if url.path == "/api/secrets":
            sid = (q.get("id") or [""])[0]
            used_by = secret_used_by(sid)
            if used_by:
                self._send({"ok": False,
                            "reason": "secret is used by connectors: "
                                      + ", ".join(used_by)}, 400)
                return
            try:
                delete_secret(sid)
            except ValueError as exc:
                self._send({"ok": False, "reason": str(exc)}, 400)
                return
            self._audit("secrets.del", "id=" + sid)
            self._send({"ok": True, **secrets_payload()})
            return
        if url.path == "/api/connectors":
            cid = (q.get("id") or [""])[0]
            try:
                delete_connector(cid)
            except ValueError as exc:
                self._send({"ok": False, "reason": str(exc)}, 400)
                return
            self._audit("connectors.del", "id=" + cid)
            self._send({"ok": True, **connectors_payload()})
            return
        if url.path != "/api/env":
            self.send_error(404)
            return
        key = (q.get("key") or [""])[0]
        scope = (q.get("scope") or [""])[0]
        if scope == "global":
            if key not in read_global_env():
                self._send({"ok": False, "reason": "unknown key"}, 400)
                return
            delete_global_env(key)
            self._audit("env.global.del", "key=" + key)
            result = apply_env(recreate_agents=True)
            self._send({"ok": True, **result, **env_payload()})
            return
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
        if path == "/api/secrets/git-auth":
            try:
                data = self._json_body(limit=16 * 1024)
            except ValueError as exc:
                self._send({"ok": False, "error": str(exc)}, 400)
                return
            sid = str(data.get("id") or "").strip()
            provider = str(data.get("provider") or "").strip()
            host = str(data.get("host") or "").strip()
            ok, detail = git_secret_login(sid, provider, host)
            safe_sid = sid if SECRET_ID_RE.fullmatch(sid) else "?"
            safe_provider = provider if provider in GIT_PROVIDERS else "?"
            safe_host = host if GIT_HOST_RE.fullmatch(host) else "?"
            self._audit(
                "git.secret_auth",
                f"provider={safe_provider} host={safe_host} secret={safe_sid} ok={int(ok)}",
            )
            if not ok:
                self._send({"ok": False, "error": detail}, 400)
                return
            self._send({"ok": True, **detail})
            return
        if path == "/api/secrets":
            try:
                data = self._json_body()
                sid = str(data.get("id") or "").strip()
                write_secret(sid, data.get("kind"), data.get("value"))
            except ValueError as exc:
                self._send({"ok": False, "reason": str(exc)}, 400)
                return
            self._audit("secrets.set", "id=" + sid)
            if sid == FIGMA_MCP_SECRET_ID:
                threading.Thread(target=_ensure_default_connectors, daemon=True).start()
            self._send({"ok": True, **secrets_payload()})
            return
        if path == "/api/connectors":
            try:
                data = self._json_body()
                conf = write_connector(data)
            except ValueError as exc:
                self._send({"ok": False, "reason": str(exc)}, 400)
                return
            self._audit("connectors.set", "id=" + conf["id"])
            result = apply_connectors()
            self._send({"ok": True, "apply": result, **connectors_payload()})
            return
        if path == "/api/connectors/apply":
            self._audit("connectors.apply")
            result = apply_connectors()
            self._send({"ok": True, "apply": result, **connectors_payload()})
            return
        if path in ("/api/connectors/revoke", "/api/connectors/rotate-token"):
            q = parse_qs(url.query)
            cid = (q.get("id") or [""])[0]
            try:
                if path.endswith("/revoke"):
                    revoke_connector(cid)
                    self._audit("connectors.revoke", "id=" + cid)
                else:
                    rotate_connector_token(cid)
                    self._audit("connectors.rotate-token", "id=" + cid)
            except ValueError as exc:
                self._send({"ok": False, "reason": str(exc)}, 400)
                return
            self._send({"ok": True, **connectors_payload()})
            return
        if path == "/api/env/batch":
            try:
                data = self._json_body(limit=64 * 1024)
            except ValueError as exc:
                self._send({"ok": False, "reason": str(exc)}, 400)
                return
            ok, result = env_batch(data)
            if not ok:
                self._send({"ok": False, "reason": result}, 400)
                return
            for action, detail in result.pop("audit", []):
                self._audit(action, detail)
            self._send({"ok": True, **result, **env_payload()})
            return
        if path == "/api/env/apply":
            self._audit("env.apply")
            result = apply_env(recreate_agents=True, force_caddy=True)
            self._send({"ok": True, **result, **env_payload()})
            return
        if path.startswith("/api/power"):
            path = path[len("/api/power"):] or "/"

        q = parse_qs(url.query)
        service = (q.get("service") or [""])[0]
        action = (q.get("action") or [""])[0]

        if path == "/restart":
            if service not in RESTART_SERVICES:
                self._send({"ok": False, "error": "bad service"}, 400)
                return
            cid = container_id(service)
            if cid is None:
                self._send({"ok": False, "error": "container not found"}, 404)
                return
            self._audit("restart", f"service={service}")
            threading.Thread(target=_restart_later, args=(cid,), daemon=True).start()
            self._send({"ok": True, "service": service, "restarting": True})
            return

        if path == "/backups":
            self._audit("backup.start")
            self._send(start_backup())
            return

        if path == "/update":
            force = (q.get("force") or [""])[0] in ("1", "true", "yes")
            result, code = update_start(force)
            if result.get("ok"):
                self._audit("update.start", "force=" + ("1" if force else "0"))
            self._send(result, code)
            return

        if path == "/containers/cleanup":
            raw_ids = (q.get("ids") or [""])[0]
            ids = [cid for cid in raw_ids.split(",") if cid]
            orphans = (q.get("orphans") or [""])[0] in ("1", "true", "yes")
            result = remove_old_containers(ids, orphans)
            if result.get("ok"):
                self._audit("containers.cleanup",
                            f"deleted={len(result.get('deleted') or [])} "
                            f"orphans={int(orphans)}")
            self._send(result, 200 if result.get("ok") else 400)
            return

        if path == "/cleanup":
            action = (q.get("action") or [""])[0]
            if action == "images":
                self._audit("cleanup", "images")
                self._send(prune_dangling_images())
            elif action == "images-unused":
                self._audit("cleanup", "images-unused")
                self._send(prune_unused_images())
            elif action == "build-cache":
                self._audit("cleanup", "build-cache")
                self._send(prune_build_cache())
            else:
                self._send({"ok": False, "error": "unknown action"}, 400)
            return

        if path == "/volumes/cleanup":
            raw_names = (q.get("names") or [""])[0]
            names = [name for name in raw_names.split(",") if name]
            result = remove_unused_volumes(names)
            if result.get("ok"):
                self._audit("volumes.cleanup", "deleted=" + str(len(result.get("deleted") or [])))
            self._send(result, 200 if result.get("ok") else 400)
            return

        if path == "/sleep":
            self._audit("sleep", "service=" + service)
            done = sleep_services(service if service in ALLOWED else None)
            self._send({"ok": True, "stopped": done})
            return

        if path not in ("", "/"):
            self.send_error(404)
            return

        if service not in ALLOWED or action not in ("start", "stop", "restart"):
            self._send({"ok": False, "error": "bad request"}, 400)
            return

        items = docker_json("/containers/json?all=1")
        if items is None:
            self._send({"ok": False, "error": "Docker API недоступен"}, 503)
            return
        service_id = None
        project = _project_from_items(items)
        for item in items:
            labels = item.get("Labels") or {}
            if (labels.get("com.docker.compose.service") == service
                    and labels.get("com.docker.compose.project") == project):
                service_id = item.get("Id")
                break
        if service_id is None:
            self._send({"ok": False,
                        "error": f"container {service} not found (project {project})"}, 404)
            return

        self._audit("power", f"service={service} action={action}")
        if action == "restart":
            ok = True
            if is_running(service_id):
                ok = stop_service(service)
            if ok:
                ok = start_service(service)
        elif action == "stop":
            ok = stop_service(service)
        else:
            ok = start_service(service)

        self._send({"ok": ok, "service": service, "action": action})

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} {fmt % args}", flush=True)


if __name__ == "__main__":
    threading.Thread(target=_default_connectors_worker, daemon=True).start()
    threading.Thread(target=scheduler, daemon=True).start()
    print(f"power api on {BIND}:{PORT}, repo={REPO}", flush=True)
    ThreadingHTTPServer((BIND, PORT), Handler).serve_forever()
