#!/usr/bin/env python3
"""
Мини-API Git/SSH для портала agentport.

Работает внутри контейнера `shell` (там есть gh, glab, ssh-keygen и том
agenthome с /root). Отдаёт порталу:

GET  /                         -> статус: SSH-ключ и список GitHub/GitLab хостов
                                  с признаком авторизации и активным device-потоком.
POST /ssh                      -> выпустить SSH-ключ ed25519 (или вернуть существующий).
                                  ?force=1 — перевыпустить.
POST /hosts?provider=gh|glab&host=…       -> добавить хост.
POST /hosts/delete?provider=gh|glab&host=… -> удалить хост.
POST /auth/gh?host=…           -> device-flow GitHub CLI.
POST /auth/token?provider=gh|glab&host=…  -> вход по токену.
POST /auth/cancel?provider=gh&host=…      -> отменить активный поток.

Каждый хост авторизуется отдельно: `gh auth login --hostname <host>` /
`glab auth login --hostname <host>` хранят свои токены в home gh/glab.
Слушает только внутреннюю сеть compose, снаружи — Caddy + Authelia.
Ничего секретного наружу не отдаёт: только публичный ключ и одноразовые коды.
"""
import json
import os
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

SSH_DIR = os.environ.get("SSH_DIR") or os.path.expanduser("~/.ssh")
KEY_PATH = os.path.join(SSH_DIR, "id_ed25519")
PUB_PATH = KEY_PATH + ".pub"
KEY_COMMENT = os.environ.get("SSH_KEY_COMMENT", "agentport")
SHARED_SSH_DIR = os.environ.get("SSH_SHARED_DIR") or ""
try:
    SHARED_SSH_UID = int(os.environ.get("SSH_SHARED_UID", "1000"))
    SHARED_SSH_GID = int(os.environ.get("SSH_SHARED_GID", "1000"))
except ValueError:
    SHARED_SSH_UID = SHARED_SSH_GID = 1000

GH_HOST = os.environ.get("GH_HOST", "github.com")
GLAB_HOST = os.environ.get("GLAB_HOST", "gitlab.com")
GIT_HOSTS_FILE = os.environ.get("AGENTPORT_GIT_HOSTS", "/root/.agentport/git-hosts.json")

HOST_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")
PROVIDERS = ("gh", "glab")

# ---------- device-flow: извлечение кода и ссылки из вывода ----------

_CODE_RE_NAMED = re.compile(r"one[- ]time code[^\w]{0,20}([A-Z0-9]{4}-[A-Z0-9]{4})", re.I)
_CODE_RE_BARE = re.compile(r"\b([A-Z0-9]{4}-[A-Z0-9]{4})\b")
_URL_RE = re.compile(r"https?://[^\s\"'<>]+")


def parse_flow(lines):
    """Возвращает (code, url) по строкам вывода device-flow, либо (None, None)."""
    code = None
    url = None
    for line in lines:
        if code is None:
            m = _CODE_RE_NAMED.search(line) or _CODE_RE_BARE.search(line)
            if m:
                code = m.group(1)
        if url is None:
            m = _URL_RE.search(line)
            if m and ("device" in m.group(0) or "github.com" in m.group(0)
                      or "gitlab.com" in m.group(0) or "oauth" in m.group(0)):
                url = m.group(0)
        if code and url:
            break
    return code, url


# ---------- команды ----------

def run(cmd, timeout=15, env=None, input=None):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, input=input)
    except Exception:
        return None


def ssh_state():
    exists = os.path.isfile(KEY_PATH) and os.path.isfile(PUB_PATH)
    fingerprint = None
    public_key = None
    if exists:
        try:
            with open(PUB_PATH, encoding="utf-8") as fh:
                public_key = fh.read().strip()
        except OSError:
            public_key = None
        r = run(["ssh-keygen", "-lf", PUB_PATH])
        if r and r.returncode == 0:
            fingerprint = r.stdout.strip()
    return {"exists": exists, "path": KEY_PATH, "fingerprint": fingerprint,
            "public_key": public_key}


def _sync_shared_ssh():
    """Копирует ключ в общий том для code/desktop (uid/gid 1000)."""
    if not SHARED_SSH_DIR or not os.path.isdir(SHARED_SSH_DIR):
        return
    for name, mode in (("id_ed25519", 0o600), ("id_ed25519.pub", 0o644)):
        src = os.path.join(SSH_DIR, name)
        if not os.path.isfile(src):
            continue
        dst = os.path.join(SHARED_SSH_DIR, name)
        try:
            with open(src, "rb") as rf, open(dst, "wb") as wf:
                wf.write(rf.read())
            os.chmod(dst, mode)
            if hasattr(os, "geteuid") and os.geteuid() == 0:
                os.chown(dst, SHARED_SSH_UID, SHARED_SSH_GID)
        except OSError:
            pass


def generate_ssh(force=False):
    """Выпускает ed25519-ключ без пароля. Не затирает существующий без force."""
    exists = os.path.isfile(KEY_PATH)
    if exists and not force:
        _sync_shared_ssh()
        return ssh_state()
    os.makedirs(SSH_DIR, mode=0o700, exist_ok=True)
    if force:
        for p in (KEY_PATH, PUB_PATH):
            try:
                os.remove(p)
            except OSError:
                pass
    r = run(["ssh-keygen", "-t", "ed25519", "-N", "", "-C", KEY_COMMENT,
             "-f", KEY_PATH, "-q"])
    if r is None or r.returncode != 0:
        detail = r.stderr.strip() if r else "ssh-keygen not found"
        raise RuntimeError(detail or "ssh-keygen failed")
    _sync_shared_ssh()
    return ssh_state()


# ---------- список хостов ----------

def default_hosts():
    return {"gh": [GH_HOST], "glab": [GLAB_HOST]}


def load_hosts():
    """Возвращает {"gh": [...], "glab": [...]}, не теряя сконфигурированные хосты."""
    defaults = default_hosts()
    try:
        with open(GIT_HOSTS_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return defaults
    if not isinstance(data, dict):
        return defaults
    out = {}
    for provider in PROVIDERS:
        raw = data.get(provider)
        hosts = [h for h in raw if isinstance(h, str) and HOST_RE.fullmatch(h)] if isinstance(raw, list) else []
        # Значение из .env всегда считается настроенным хостом по умолчанию.
        default = defaults[provider][0]
        if default not in hosts:
            hosts.insert(0, default)
        out[provider] = hosts
    return out


def save_hosts(hosts):
    try:
        os.makedirs(os.path.dirname(GIT_HOSTS_FILE) or ".", exist_ok=True)
        tmp = GIT_HOSTS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(hosts, fh)
        os.chmod(tmp, 0o600)
        os.replace(tmp, GIT_HOSTS_FILE)
    except OSError:
        pass


def valid_host(host):
    return bool(host) and bool(HOST_RE.fullmatch(host))


# ---------- статусы/логин ----------

# Статус авторизации проверяем быстро: если API-хост недоступен (например, из-за
# VPN), ждать 15 секунд на каждый хост слишком долго — страница «Git · SSH»
# выглядела бы зависшей.
STATUS_TIMEOUT = 8


def auth_status(provider, host):
    """True, если CLI авторизован для хоста. False, если нет или CLI недоступен."""
    if provider == "gh":
        r = run(["gh", "api", "user", "--hostname", host, "--jq", ".login"], timeout=STATUS_TIMEOUT)
    else:
        r = run(["glab", "api", "user", "--hostname", host, "--jq", ".username"], timeout=STATUS_TIMEOUT)
    return bool(r and r.returncode == 0)


def auth_login(provider, host):
    if provider == "gh":
        r = run(["gh", "api", "user", "--hostname", host, "--jq", ".login"], timeout=STATUS_TIMEOUT)
    else:
        r = run(["glab", "api", "user", "--hostname", host, "--jq", ".username"], timeout=STATUS_TIMEOUT)
    if r and r.returncode == 0:
        name = r.stdout.strip()
        return name or None
    return None


def flow_key(provider, host):
    return f"{provider}:{host}"


# ---------- активные device-потоки ----------

_flows = {}
_flows_lock = threading.Lock()


def _start_flow(provider, host, argv, env=None, force=False):
    key = flow_key(provider, host)
    with _flows_lock:
        existing = _flows.get(key)
        if existing and existing["proc"].poll() is None:
            if not force:
                return existing
            try:
                existing["proc"].terminate()
            except OSError:
                pass
            existing["done"] = True
            existing["error"] = "replaced by a new attempt"

    proc = subprocess.Popen(
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        env=env,
    )
    state = {
        "provider": provider,
        "host": host,
        "proc": proc,
        "lines": [],
        "code": None,
        "url": None,
        "done": False,
        "ok": False,
        "error": None,
        "started_at": time.time(),
    }
    with _flows_lock:
        _flows[key] = state

    def reader():
        try:
            for line in proc.stdout:
                line = line.rstrip("\n").rstrip("\r")
                state["lines"].append(line)
                if not state["code"] or not state["url"]:
                    code, url = parse_flow(state["lines"])
                    state["code"] = state["code"] or code
                    state["url"] = state["url"] or url
            rc = proc.wait()
            state["done"] = True
            state["ok"] = rc == 0
            if rc != 0:
                tail = "\n".join(state["lines"][-10:]).strip()
                state["error"] = tail or f"process exited with code {rc}"
        except Exception as exc:  # noqa: BLE001
            state["done"] = True
            state["error"] = str(exc)

    threading.Thread(target=reader, daemon=True).start()
    return state


def flow_snapshot(state):
    if state is None:
        return None
    return {
        "active": state["proc"].poll() is None,
        "done": state["done"],
        "ok": state["ok"],
        "code": state["code"],
        "url": state["url"],
        "error": state["error"],
        "transcript": list(state["lines"][-20:]),
    }


def _wait_for_code(state, timeout=8):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if state["code"] and state["url"]:
            return
        if state["done"]:
            return
        time.sleep(0.15)


def start_gh_flow(host, force=False):
    if auth_status("gh", host) and not force:
        return None, "already"
    argv = [
        "gh", "auth", "login",
        "--hostname", host,
        "--git-protocol", "ssh",
        "--web",
        "--skip-ssh-key",
    ]
    state = _start_flow("gh", host, argv, force=force)
    _wait_for_code(state)
    return state, None


def cancel_flow(provider, host):
    key = flow_key(provider, host)
    with _flows_lock:
        state = _flows.get(key)
    if state and state["proc"].poll() is None:
        try:
            state["proc"].terminate()
        except OSError:
            pass
        state["done"] = True
        state["error"] = "cancelled by user"


def token_login(provider, host, token):
    """Логин по готовому токену для конкретного хоста."""
    token = (token or "").strip()
    if not token or len(token) > 8192:
        return False, "пустой или слишком длинный токен"
    if provider == "gh":
        r = run(["gh", "auth", "login", "--with-token", "--hostname", host,
                 "--git-protocol", "ssh"], timeout=30, input=token + "\n")
    else:
        r = run(["glab", "auth", "login", "--hostname", host, "--stdin"],
                timeout=30, input=token + "\n")
    if r and r.returncode == 0:
        return True, ""
    text = ""
    if r:
        text = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
    return False, (text[-600:] or "CLI не смог войти по токену")


def add_host(provider, host):
    if provider not in PROVIDERS or not valid_host(host):
        return False, "bad host"
    hosts = load_hosts()
    if host not in hosts[provider]:
        hosts[provider].append(host)
        save_hosts(hosts)
    return True, ""


def remove_host(provider, host):
    if provider not in PROVIDERS:
        return False, "bad provider"
    hosts = load_hosts()
    default = default_hosts()[provider][0]
    if host == default:
        return False, "нельзя удалить хост по умолчанию из .env"
    hosts[provider] = [h for h in hosts[provider] if h != host]
    save_hosts(hosts)
    return True, ""


def full_status():
    result = {"ssh": ssh_state()}
    for provider in PROVIDERS:
        provider_hosts = []
        for host in load_hosts()[provider]:
            # Один вызов CLI вместо двух: и факт авторизации, и логин.
            login = auth_login(provider, host)
            provider_hosts.append({
                "host": host,
                "authed": login is not None,
                "login": login,
                "flow": flow_snapshot(_flows.get(flow_key(provider, host))),
            })
        result[provider] = {"default": default_hosts()[provider][0], "hosts": provider_hosts}
    return result


# ---------- HTTP ----------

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


def same_origin(headers):
    """Проверяет Origin/Sec-Fetch-Site для браузерных мутаций."""
    origin = headers.get("Origin")
    if not origin:
        return True
    site = (headers.get("Sec-Fetch-Site") or "").lower()
    if site and site not in ("same-origin", "none"):
        return False
    try:
        parsed = urlparse(origin)
    except ValueError:
        return False
    host = headers.get("Host") or ""
    return parsed.scheme in ("http", "https") and bool(host) and parsed.netloc.lower() == host.lower()


class Handler(BaseHTTPRequestHandler):
    timeout = 15

    def _csrf(self):
        if self.headers.get("X-Agentport") == "1" and same_origin(self.headers):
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
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        if not self._rate():
            return
        path = urlparse(self.path).path
        if path in ("/", "/api/git", "/api/git/"):
            self._send(full_status())
            return
        self.send_error(404)

    def do_POST(self):  # noqa: N802
        if not self._rate():
            return
        if not self._csrf():
            return
        url = urlparse(self.path)
        path = url.path
        self._audit("git", "path=" + path)
        if path.startswith("/api/git"):
            path = path[len("/api/git"):] or "/"
        q = parse_qs(url.query)
        provider = (q.get("provider") or [""])[0]
        host = (q.get("host") or [""])[0].strip()
        force = (q.get("force") or ["0"])[0] in ("1", "true", "yes")

        if path == "/ssh":
            try:
                self._send({"ok": True, **generate_ssh(force)})
            except RuntimeError as exc:
                self._send({"ok": False, "error": str(exc)}, 500)
            return

        if path == "/hosts":
            ok, detail = add_host(provider, host)
            if not ok:
                self._send({"ok": False, "error": detail}, 400)
                return
            self._send({"ok": True, **full_status()})
            return

        if path == "/hosts/delete":
            ok, detail = remove_host(provider, host)
            if not ok:
                self._send({"ok": False, "error": detail}, 400)
                return
            self._send({"ok": True, **full_status()})
            return

        if path == "/auth/cancel":
            if provider not in PROVIDERS or not valid_host(host):
                self._send({"ok": False, "error": "bad provider/host"}, 400)
                return
            cancel_flow(provider, host)
            self._send(full_status())
            return

        if path == "/auth/token":
            if provider not in PROVIDERS or not valid_host(host):
                self._send({"ok": False, "error": "bad provider/host"}, 400)
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length <= 0 or length > 8192:
                self._send({"ok": False, "error": "bad request"}, 400)
                return
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                token = str(payload.get("token") or "").strip()
            except Exception:
                self._send({"ok": False, "error": "bad json"}, 400)
                return
            ok, detail = token_login(provider, host, token)
            if ok:
                self._send({"ok": True, **full_status()})
            else:
                self._send({"ok": False, "error": detail}, 400)
            return

        if path == "/auth/gh":
            if not valid_host(host):
                self._send({"ok": False, "error": "bad host"}, 400)
                return
            try:
                _, already = start_gh_flow(host, force)
            except FileNotFoundError:
                self._send({"ok": False, "error": "CLI not installed"}, 500)
                return
            if already:
                self._send({"ok": True, "already": True, **full_status()})
                return
            self._send({"ok": True, "already": False, **full_status()})
            return

        self.send_error(404)

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} {fmt % args}", flush=True)


if __name__ == "__main__":
    BIND = os.environ.get("BIND", "0.0.0.0")
    PORT = int(os.environ.get("PORT", "8094"))
    ThreadingHTTPServer((BIND, PORT), Handler).serve_forever()
