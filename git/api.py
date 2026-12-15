#!/usr/bin/env python3
"""
Мини-API Git/SSH для портала agentport.

Работает внутри контейнера `shell` (там есть gh, glab, ssh-keygen и том
agenthome с /root). Отдаёт порталу:

GET  /                         -> статус: есть ли SSH-ключ, авторизованы ли gh/glab,
                                  активные device-потоки.
POST /ssh                      -> выпустить SSH-ключ ed25519 (или вернуть существующий).
                                  ?force=1 — перевыпустить.
POST /auth/gh                  -> device-flow GitHub CLI (код и ссылка).
POST /auth/glab                -> не поддерживается glab 1.53; используй токен.
POST /auth/token?provider=gh|glab -> вход по готовому токену (gh --with-token / glab --stdin).
POST /auth/cancel?provider=gh  -> отменить активный поток.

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

# ---------- device-flow: извлечение кода и ссылки из вывода ----------

# "First copy your one-time code: DEDD-8283" и похожие формы.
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


def auth_status(provider):
    """True, если CLI авторизован. False, если нет или CLI недоступен."""
    if provider == "gh":
        cmd = ["gh", "auth", "status"]
    else:
        cmd = ["glab", "auth", "status"]
    r = run(cmd, timeout=15)
    return bool(r and r.returncode == 0)


def auth_login(provider):
    """Логин пользователя для UI, либо None."""
    if provider == "gh":
        r = run(["gh", "api", "user", "--jq", ".login"], timeout=15)
    else:
        r = run(["glab", "api", "user", "--jq", ".username"], timeout=15)
    if r and r.returncode == 0:
        name = r.stdout.strip()
        return name or None
    return None


# ---------- активные device-потоки ----------

_flows = {}
_flows_lock = threading.Lock()


def _start_flow(provider, argv, env=None, force=False):
    with _flows_lock:
        existing = _flows.get(provider)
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
        _flows[provider] = state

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


def start_gh_flow(force=False):
    if auth_status("gh") and not force:
        return None, "already"
    argv = [
        "gh", "auth", "login",
        "--hostname", GH_HOST,
        "--git-protocol", "ssh",
        "--web",
        "--skip-ssh-key",
    ]
    state = _start_flow("gh", argv, force=force)
    _wait_for_code(state)
    return state, None


def cancel_flow(provider):
    with _flows_lock:
        state = _flows.get(provider)
    if state and state["proc"].poll() is None:
        try:
            state["proc"].terminate()
        except OSError:
            pass
        state["done"] = True
        state["error"] = "cancelled by user"


def token_login(provider, token):
    """Логин по готовому токену: gh --with-token / glab --stdin."""
    token = (token or "").strip()
    if not token or len(token) > 8192:
        return False, "пустой или слишком длинный токен"
    if provider == "gh":
        r = run(["gh", "auth", "login", "--with-token", "--hostname", GH_HOST,
                 "--git-protocol", "ssh"], timeout=30, input=token + "\n")
    else:
        r = run(["glab", "auth", "login", "--hostname", GLAB_HOST, "--stdin"],
                timeout=30, input=token + "\n")
    if r and r.returncode == 0:
        return True, ""
    text = ""
    if r:
        text = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
    return False, (text[-600:] or "CLI не смог войти по токену")


def full_status():
    gh_flow = flow_snapshot(_flows.get("gh"))
    glab_flow = flow_snapshot(_flows.get("glab"))
    gh_authed = auth_status("gh")
    glab_authed = auth_status("glab")
    return {
        "ssh": ssh_state(),
        "gh": {"authed": gh_authed, "login": auth_login("gh") if gh_authed else None, "flow": gh_flow},
        "glab": {"authed": glab_authed, "login": auth_login("glab") if glab_authed else None, "flow": glab_flow},
    }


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
        force = (q.get("force") or ["0"])[0] in ("1", "true", "yes")

        if path == "/ssh":
            try:
                self._send({"ok": True, **generate_ssh(force)})
            except RuntimeError as exc:
                self._send({"ok": False, "error": str(exc)}, 500)
            return

        if path == "/auth/cancel":
            if provider not in ("gh", "glab"):
                self._send({"ok": False, "error": "bad provider"}, 400)
                return
            cancel_flow(provider)
            self._send(full_status())
            return

        if path == "/auth/token":
            if provider not in ("gh", "glab"):
                self._send({"ok": False, "error": "bad provider"}, 400)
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
            ok, detail = token_login(provider, token)
            if ok:
                self._send({"ok": True, **full_status()})
            else:
                self._send({"ok": False, "error": detail}, 400)
            return

        if path in ("/auth/gh", "/auth/glab"):
            kind = "gh" if path.endswith("gh") else "glab"
            if kind == "glab":
                self._send({"ok": False,
                            "error": "glab 1.53 не поддерживает device-code — используй токен GitLab"}, 400)
                return
            try:
                _, already = start_gh_flow(force)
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
