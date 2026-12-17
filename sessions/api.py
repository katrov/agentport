#!/usr/bin/env python3
"""
Мини-API статуса и управления tmux-сессиями агентов.

GET  /                          -> {"sessions": [...], "available": [...],
                                    "statuses": {...}, "activity": {...}}
POST /kill?name=                -> убить сессию
POST /start?name=               -> создать сессию
POST /send?name=&key=           -> отправить клавишу в tmux
POST /status?name=&state=       -> статус агента: working|waiting|done|unknown
POST /restore                   -> восстановить сессии и агентов с resume
GET  /capture?name=&lines=200   -> текст последнего вывода
GET  /api/clipboard             -> серверный буфер обмена
PUT  /api/clipboard             -> сохранить текст в буфер
GET  /api/sys                   -> диск/память/load/uptime
PUT  /upload?name=file.txt      -> загрузить файл в /workspace

Слушает только внутреннюю сеть compose, доступ идёт через Caddy + Authelia.
"""
import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

BINARIES = {
    "claude": "claude", "codex": "codex", "qwen": "qwen", "dsh": "dsh",
    "cursor-agent": "cursor-agent", "kimi": "kimi", "devin": "devin",
    "agy": "agy", "glm": "glm", "gigachat": "gigachat", "opencode": "opencode", "omp": "omp",
    "hermes": "hermes",
    "shell": "bash",
}

ALLOWED = {
    "claude", "codex", "qwen", "dsh", "cursor-agent", "kimi",
    "devin", "agy", "glm", "opencode", "omp", "hermes", "shell",
}


def session_base(name):
    """База инструмента для экземпляра: claude-2 -> claude."""
    if name in BINARIES:
        return name
    base = re.sub(r"-\d+$", "", name)
    return base if base in BINARIES else None


MAX_INSTANCES = 5


def session_ok(name):
    if not name or len(name) > 64 or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
        return False
    return session_base(name) is not None


def instance_count(base):
    """Сколько живых сессий у инструмента (claude, claude-2, ...)."""
    return sum(1 for s in running_sessions()
               if s == base or s.startswith(base + "-"))

# Только фиксированные клавиши, без произвольного текста.
SEND_KEYS = {
    "ctrl-c": "C-c", "ctrl-d": "C-d", "ctrl-l": "C-l", "ctrl-z": "C-z",
    "esc": "Escape", "tab": "Tab", "enter": "Enter", "backspace": "BSpace",
    "up": "Up", "down": "Down", "left": "Left", "right": "Right",
    "home": "Home", "end": "End", "pageup": "PageUp", "pagedown": "PageDown",
}

UPLOAD_DIR = "/workspace"
PROJECTS_DIR = os.environ.get("AGENTPORT_PROJECTS", "/workspace/projects")
MAX_UPLOAD = 200 * 1024 * 1024

CLIPBOARD_FILE = os.environ.get("AGENTPORT_CLIPBOARD", "/root/.agentport/clipboard.txt")
MAX_CLIPBOARD = 100 * 1024

# Статусы агентов: working / waiting / done / unknown.
STATES = {"working", "waiting", "done", "unknown"}
STATUSES = {}
STATUS_LOCK = threading.Lock()

# Восстановление сессий после рестарта.
STATE_FILE = os.environ.get("AGENTPORT_STATE", "/root/.agentport/sessions.json")
RESURRECT_RESTORE = "/opt/tmux-plugins/tmux-resurrect/scripts/restore.sh"
RESUME = {
    "claude": "claude --resume",
    "codex": "codex resume",
    "opencode": "opencode --continue",
    "kimi": "kimi --continue",
    "hermes": "hermes --resume",
    "cursor-agent": "cursor-agent --continue",
    "omp": "omp --resume",
}

# Web Push: ключи и подписки живут в home агентов (том agenthome).
VAPID_FILE = os.environ.get("AGENTPORT_VAPID", "/root/.agentport/vapid.json")
SUBS_FILE = os.environ.get("AGENTPORT_PUSH_SUBS", "/root/.agentport/push-subs.json")
PUSH_SENDER = os.environ.get("AGENTPORT_PUSH_SENDER", "/opt/push/send.js")


def tmux(*args):
    try:
        return subprocess.run(
            ["tmux", *args], capture_output=True, text=True, timeout=15
        )
    except Exception:
        return None


def _audit(action, detail=""):
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
    print(f"audit {stamp} action={action} {detail}".rstrip(), flush=True)


def _read_clipboard():
    try:
        with open(CLIPBOARD_FILE, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def _load_vapid():
    try:
        with open(VAPID_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        if data.get("publicKey") and data.get("privateKey"):
            return data
    except (OSError, ValueError):
        pass
    return None


def _load_subs():
    try:
        with open(SUBS_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    return [s for s in data if isinstance(s, dict) and s.get("endpoint")]


def _save_subs(subs):
    try:
        os.makedirs(os.path.dirname(SUBS_FILE), exist_ok=True)
        with open(SUBS_FILE, "w", encoding="utf-8") as fh:
            json.dump(subs, fh)
    except OSError:
        pass


def _send_push(subscription, payload, vapid):
    if not os.path.isfile(PUSH_SENDER):
        return 1
    message = json.dumps({
        "subscription": subscription,
        "payload": payload,
        "publicKey": vapid["publicKey"],
        "privateKey": vapid["privateKey"],
        "subject": os.environ.get("AGENTPORT_VAPID_SUBJECT", "mailto:agentport@localhost"),
    })
    try:
        proc = subprocess.run(
            ["node", PUSH_SENDER], input=message, text=True, capture_output=True, timeout=15
        )
        return proc.returncode
    except Exception:
        return 1


def push_status():
    """Диагностика Web Push: VAPID, подписки и наличие отправителя."""
    return {
        "vapid": bool(_load_vapid()),
        "subscriptions": len(_load_subs()),
        "sender": os.path.isfile(PUSH_SENDER),
    }


def push_test():
    """Отправляет тестовое push-уведомление всем подписчикам."""
    vapid = _load_vapid()
    subs = _load_subs()
    if not vapid:
        return {"ok": False, "sent": 0, "total": len(subs),
                "error": "VAPID-ключи не созданы"}
    if not os.path.isfile(PUSH_SENDER):
        return {"ok": False, "sent": 0, "total": len(subs),
                "error": "push-sender не найден"}
    if not subs:
        return {"ok": False, "sent": 0, "total": 0,
                "error": "Нет подписок — включи уведомления в браузере"}
    payload = {"title": "agentport", "body": "Тестовое уведомление",
               "tag": "agentport-test", "url": "/"}
    sent = 0
    alive = []
    for sub in subs:
        rc = _send_push(sub, payload, vapid)
        if rc == 0:
            sent += 1
            alive.append(sub)
        elif rc == 2:
            continue  # подписка мертва (410/404)
        else:
            alive.append(sub)
    if len(alive) != len(subs):
        _save_subs(alive)
    return {"ok": sent > 0, "sent": sent, "total": len(subs),
            "dead_removed": len(subs) - len(alive)}


def push_notify(name, state):
    """Отправляет push подписчикам (в фоне, ошибки не ломают статус)."""
    vapid = _load_vapid()
    subs = _load_subs()
    if not vapid or not subs:
        return
    label = "ждёт ответа" if state == "waiting" else "закончил"
    payload = {"title": "agentport", "body": f"{name} {label}",
               "tag": "agentport-" + name, "url": "/"}
    alive = []
    for sub in subs:
        if _send_push(sub, payload, vapid) == 2:
            continue  # подписка мертва (410/404)
        alive.append(sub)
    if len(alive) != len(subs):
        _save_subs(alive)


def system_info():
    """Диск / память / load / uptime контейнера для страницы статуса."""
    info = {}
    try:
        du = shutil.disk_usage("/workspace")
        info["disk"] = {"total": du.total, "used": du.used, "free": du.free}
    except OSError:
        pass
    try:
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("MemTotal:"):
                    info["mem_total"] = int(line.split()[1]) * 1024
                elif line.startswith("MemAvailable:"):
                    info["mem_avail"] = int(line.split()[1]) * 1024
    except (OSError, ValueError):
        pass
    try:
        info["load"] = list(os.getloadavg())
    except (AttributeError, OSError):
        pass
    try:
        with open("/proc/uptime", encoding="utf-8") as fh:
            info["uptime"] = int(float(fh.read().split()[0]))
    except (OSError, ValueError):
        pass
    return info


def available_tools():
    found = [name for name, binary in BINARIES.items() if shutil.which(binary)]
    if "glm" in found and not shutil.which("claude"):
        found.remove("glm")
    return found


# Что нужно инструменту для старта. hard=True — без кредов инструмент не
# запустится (сразу завершится); иначе показываем как подсказку.
TOOL_REQUIREMENTS = {
    "gigachat": ([("GIGACHAT_CREDENTIALS", "GigaChat Authorization Key")], True),
    "glm": ([("GLM_API_KEY", "Z.ai API key")], False),
    "claude": ([("ANTHROPIC_API_KEY", "API-ключ Anthropic (или вход через claude /login)")], False),
    "cursor-agent": ([("CURSOR_API_KEY", "CURSOR_API_KEY (или вход через agent login)")], False),
}


def missing_credentials():
    """Каких обязательных кредов не хватает каждому инструменту."""
    out = {}
    for tool, (vars_, hard) in TOOL_REQUIREMENTS.items():
        missing = []
        for var, label in vars_:
            if not os.environ.get(var):
                missing.append({"var": var, "label": label})
        if missing:
            out[tool] = {"hard": hard, "missing": missing}
    return out


def running_sessions():
    """Живые tmux-сессии (панель не помечена как завершившаяся).

    С remain-on-exit завершившийся агент оставляет сессию с мёртвой панелью;
    такие сессии не считаем запущенными, чтобы UI не показывал ложный статус.
    """
    res = tmux("list-panes", "-a", "-F", "#{session_name}\t#{pane_dead}")
    if res is None or res.returncode != 0:
        return []
    states = {}
    for line in res.stdout.splitlines():
        name, _, dead = line.partition("\t")
        if not name:
            continue
        dead = dead.strip()
        if name not in states or dead == "0":
            states[name] = dead
    return [name for name, dead in states.items() if dead != "1"]


def session_activity():
    """Время последней активности по каждой tmux-сессии (epoch)."""
    res = tmux("list-sessions", "-F", "#{session_name} #{session_activity}")
    out = {}
    if res is None or res.returncode != 0:
        return out
    for line in res.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            try:
                out[parts[0]] = int(parts[-1])
            except ValueError:
                pass
    return out


def project_list():
    try:
        os.makedirs(PROJECTS_DIR, exist_ok=True)
        items = os.listdir(PROJECTS_DIR)
    except OSError:
        return []
    out = [name for name in items
           if re.fullmatch(r"[a-z0-9-]{1,40}", name)
           and os.path.isdir(os.path.join(PROJECTS_DIR, name))]
    return sorted(out)


def session_projects():
    res = tmux("list-sessions", "-F", "#{session_name}\t#{@project}")
    out = {}
    if res is None or res.returncode != 0:
        return out
    for line in res.stdout.splitlines():
        name, _, project = line.partition("\t")
        if name:
            out[name] = project
    return out


def statuses_snapshot():
    with STATUS_LOCK:
        return {name: dict(value) for name, value in STATUSES.items()}


# SSE-подписчики: каждый — queue.Queue, куда падают события статусов/сессий.
EVENT_SUBSCRIBERS = []
EVENT_LOCK = threading.Lock()


def emit(kind, payload=None):
    event = {"kind": kind, "ts": int(time.time())}
    if payload:
        event.update(payload)
    with EVENT_LOCK:
        subscribers = list(EVENT_SUBSCRIBERS)
    for subscriber in subscribers:
        try:
            subscriber.put_nowait(event)
        except Exception:
            pass


def session_mouse(name):
    """Состояние режима мыши у tmux-сессии: off = режим выделения текста."""
    res = tmux("show-options", "-t", name, "mouse")
    if res is None or res.returncode != 0:
        return "on"
    out = (res.stdout or "").strip()
    if not out:
        return "on"
    return "off" if out.endswith("off") else "on"


def status_payload():
    sessions = running_sessions()
    _persist_running(sessions)
    return {
        "sessions": sessions,
        "available": available_tools(),
        "statuses": statuses_snapshot(),
        "activity": session_activity(),
        "projects": project_list(),
        "session_projects": session_projects(),
        "requirements": missing_credentials(),
        "mouse": {name: session_mouse(name) for name in sessions},
    }


def set_status(name, state):
    with STATUS_LOCK:
        previous = STATUSES.get(name, {}).get("state")
        STATUSES[name] = {"state": state, "updated": int(time.time())}
    emit("status", {"name": name, "state": state, "previous": previous})
    if state in ("waiting", "done") and previous != state:
        threading.Thread(target=push_notify, args=(name, state), daemon=True).start()


def clear_status(name):
    with STATUS_LOCK:
        STATUSES.pop(name, None)


def kill_session(name):
    tmux("kill-session", "-t", name)
    # Некоторые CLI (например GigaChat) переживают SIGHUP — добиваем сессию.
    if name in running_sessions():
        tmux("kill-session", "-t", name)
    clear_status(name)
    _forget_saved(name)
    _audit("kill", f"name={name}")
    emit("kill", {"name": name})


def start_session(name, resume=False, project=None):
    if name in running_sessions():
        return
    # Осталась мёртвая сессия (remain-on-exit) — освобождаем имя и стартуем заново.
    has = tmux("has-session", "-t", name)
    if has is not None and has.returncode == 0:
        tmux("kill-session", "-t", name)
    clear_status(name)
    base = session_base(name) or name
    tool = RESUME.get(base) if resume else None
    if not tool:
        tool = BINARIES.get(base, base)
    cmd = "bash -lc '" + tool + "'"
    args = ["new-session", "-d", "-s", name]
    if project:
        args += ["-c", os.path.join(PROJECTS_DIR, project)]
    args.append(cmd)
    tmux(*args)
    if project:
        tmux("set-option", "-t", name, "@project", project)
    _audit("start", f"name={name} resume={1 if resume else 0}")
    emit("start", {"name": name, "resume": bool(resume)})


def _read_saved():
    try:
        with open(STATE_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        sessions = data.get("sessions") if isinstance(data, dict) else None
    except (OSError, ValueError):
        return []
    return [name for name in (sessions or []) if name in ALLOWED]


def _write_saved(sessions):
    try:
        os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
        with open(STATE_FILE, "w", encoding="utf-8") as fh:
            json.dump({"sessions": sessions, "updated": int(time.time())}, fh)
    except OSError:
        pass


def _persist_running(sessions):
    if sessions:
        _write_saved(sessions)


def _forget_saved(name):
    saved = _read_saved()
    if name in saved:
        _write_saved([n for n in saved if n != name])


def _pane_command(name):
    res = tmux("display-message", "-p", "-t", name, "#{pane_current_command}")
    if res is None or res.returncode != 0:
        return ""
    return res.stdout.strip()


def _resume_in_pane(name):
    if _pane_command(name) not in ("bash", "sh", "dash", "zsh", "fish"):
        return
    command = RESUME.get(name)
    if not command:
        return
    tmux("send-keys", "-t", name, command)
    tmux("send-keys", "-t", name, "Enter")


def restore_layout():
    """Восстанавливает раскладку/скроллбек из tmux-resurrect (best-effort)."""
    if not os.path.isfile(RESURRECT_RESTORE):
        return False
    marker = "/tmp/agentport-restore.done"
    try:
        os.remove(marker)
    except OSError:
        pass
    cmd = f"sh -c 'bash {RESURRECT_RESTORE} >/tmp/resurrect-restore.log 2>&1; touch {marker}'"
    tmux("new-session", "-d", "-s", "__agentport_restore__", cmd)
    for _ in range(40):
        if os.path.exists(marker):
            break
        time.sleep(0.25)
    tmux("kill-session", "-t", "__agentport_restore__")
    return os.path.exists(marker)


def restore_sessions():
    """Поднимает раскладку и перезапускает агентов с resume-командами."""
    _audit("restore")
    restore_layout()
    running = set(running_sessions())
    for name in list(running):
        if name.startswith("__agentport"):
            tmux("kill-session", "-t", name)
            running.discard(name)
    for name in _read_saved():
        if name.startswith("__agentport"):
            continue
        if name in running:
            _resume_in_pane(name)
        else:
            start_session(name, resume=True)
    _persist_running(running_sessions())
    emit("restore", {"sessions": running_sessions()})


def capture_session(name, lines):
    lines = max(10, min(lines, 5000))
    res = tmux("capture-pane", "-p", "-t", name, "-S", f"-{lines}")
    if res is None or res.returncode != 0:
        return None
    return res.stdout



RATE_LIMIT = 300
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

    protocol_version = "HTTP/1.1"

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

    def _qs(self):
        return parse_qs(urlparse(self.path).query)

    def _sse(self):
        """Отдаёт поток событий (text/event-stream) до отключения клиента."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        subscriber = queue.Queue(maxsize=200)
        with EVENT_LOCK:
            EVENT_SUBSCRIBERS.append(subscriber)
        try:
            self.wfile.write(b"event: hello\ndata: {}\n\n")
            self.wfile.flush()
            while True:
                try:
                    event = subscriber.get(timeout=15)
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    continue
                data = f"event: {event.get('kind', 'message')}\ndata: {json.dumps(event)}\n\n"
                self.wfile.write(data.encode("utf-8"))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with EVENT_LOCK:
                if subscriber in EVENT_SUBSCRIBERS:
                    EVENT_SUBSCRIBERS.remove(subscriber)

    def do_GET(self):  # noqa: N802
        if not self._rate():
            return
        path = urlparse(self.path).path
        if path in ("/", "/api/sessions", "/api/sessions/"):
            self._send(status_payload())
            return
        if path == "/api/whoami":
            # Пользователь, которым вошёл в портал (Remote-User от auth-proxy).
            self._send({"user": self.headers.get("Remote-User") or "admin"})
            return
        if path == "/api/clipboard":
            self._send({"text": _read_clipboard()})
            return
        if path == "/api/push/key":
            vapid = _load_vapid()
            self._send({"key": vapid["publicKey"] if vapid else None})
            return
        if path == "/api/push/status":
            self._send(push_status())
            return
        if path == "/api/sys":
            self._send({"sys": system_info(), "sessions": len(running_sessions())})
            return
        if path == "/api/sessions/events":
            self._sse()
            return
        if path == "/api/sessions/wait":
            q = self._qs()
            name = (q.get("name") or [""])[0]
            if name not in ALLOWED:
                self._send({"status": "error", "message": "unknown agent"}, 400)
                return
            try:
                timeout = int((q.get("timeout") or ["300"])[0])
            except ValueError:
                timeout = 300
            timeout = max(1, min(timeout, 3600))
            mode = (q.get("for") or ["exit"])[0].lower()
            if mode not in ("exit", "done"):
                mode = "exit"
            started = time.time()
            deadline = started + timeout
            while time.time() < deadline:
                if name not in running_sessions():
                    self._send({"ok": True, "exited": True, "gone": True,
                                "state": statuses_snapshot().get(name, {}).get("state")})
                    return
                if mode == "done":
                    state = statuses_snapshot().get(name, {}).get("state")
                    if state == "done":
                        self._send({"ok": True, "done": True, "state": state})
                        return
                elif time.time() - started >= 1.5:
                    if _pane_command(name) in ("bash", "sh", "dash", "zsh", "fish"):
                        self._send({"ok": True, "exited": True,
                                    "state": statuses_snapshot().get(name, {}).get("state")})
                        return
                time.sleep(0.5)
            self._send({"ok": False, "timeout": True,
                        "state": statuses_snapshot().get(name, {}).get("state")}, 408)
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
        if not self._rate():
            return
        if not self._csrf():
            return
        url = urlparse(self.path)
        path = url.path
        if path == "/api/status":
            path = "/status"
        elif path.startswith("/api/sessions"):
            path = path[len("/api/sessions"):] or "/"

        if path in ("/api/push/subscribe", "/api/push/unsubscribe"):
            try:
                length = int(self.headers.get("Content-Length", "0") or 0)
            except ValueError:
                length = 0
            raw = self.rfile.read(length) if length > 0 else b""
            try:
                body = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                body = None
            if not isinstance(body, dict) or not body.get("endpoint"):
                self._send({"status": "error", "message": "bad body"}, 400)
                return
            endpoint = body["endpoint"]
            subs = [s for s in _load_subs() if s.get("endpoint") != endpoint]
            if path == "/api/push/subscribe":
                subs.append(body)
            _save_subs(subs)
            self._send({"status": "ok", "count": len(subs)})
            return

        if path == "/api/push/test":
            self._send(push_test())
            return

        if path == "/restore":
            try:
                restore_sessions()
            except Exception as exc:  # noqa: BLE001
                self._send({"status": "error", "message": str(exc)}, 500)
                return
            self._send(status_payload())
            return

        q = parse_qs(url.query)
        name = (q.get("name") or [""])[0]
        if not session_ok(name):
            self._send({"status": "error", "message": "unknown agent"}, 400)
            return

        if path == "/mouse":
            state = (q.get("state") or [""])[0]
            if state not in ("on", "off"):
                self._send({"status": "error", "message": "unknown state"}, 400)
                return
            tmux("set-option", "-t", name, "mouse", state)
            self._send({"status": "ok", "name": name, "mouse": state})
            return

        if path == "/status":
            state = (q.get("state") or ["unknown"])[0].lower()
            if state not in STATES:
                self._send({"status": "error", "message": "unknown state"}, 400)
                return
            set_status(name, state)
            self._send({"status": "ok", "name": name, "state": state})
            return

        if path == "/type":
            text = (q.get("text") or [""])[0]
            if not text:
                try:
                    length = int(self.headers.get("Content-Length", "0") or 0)
                except ValueError:
                    length = 0
                if 0 < length <= MAX_CLIPBOARD:
                    text = self.rfile.read(length).decode("utf-8", "replace")
            if not text:
                self._send({"status": "error", "message": "empty text"}, 400)
                return
            if name not in running_sessions():
                self._send({"status": "error", "message": "session not found"}, 404)
                return
            enter = (q.get("enter") or ["1"])[0] not in ("0", "false", "no")
            tmux("send-keys", "-l", "-t", name, "--", text)
            if enter:
                tmux("send-keys", "-t", name, "Enter")
            emit("type", {"name": name, "chars": len(text)})
            self._send({"status": "ok", "name": name, "chars": len(text)})
            return

        if path == "/kill":
            kill_session(name)
        elif path == "/start":
            base = session_base(name)
            project = (q.get("project") or [""])[0]
            if project and (not re.fullmatch(r"[a-z0-9-]{1,40}", project)
                            or not os.path.isdir(os.path.join(PROJECTS_DIR, project))):
                self._send({"status": "error", "message": "unknown project"}, 400)
                return
            if base and name not in running_sessions() and instance_count(base) >= MAX_INSTANCES:
                self._send({"status": "error", "message": "limit reached",
                            "limit": MAX_INSTANCES}, 409)
                return
            start_session(name, project=project or None)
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

        self._send(status_payload())

    def do_PUT(self):  # noqa: N802
        if not self._rate():
            return
        if not self._csrf():
            return
        path = urlparse(self.path).path
        if path == "/api/clipboard":
            try:
                length = int(self.headers.get("Content-Length", "0") or 0)
            except ValueError:
                length = 0
            if length <= 0 or length > MAX_CLIPBOARD:
                self._send({"status": "error", "message": "bad size"}, 400)
                return
            data = self.rfile.read(length).decode("utf-8", "replace")
            try:
                os.makedirs(os.path.dirname(CLIPBOARD_FILE), exist_ok=True)
                with open(CLIPBOARD_FILE, "w", encoding="utf-8") as fh:
                    fh.write(data)
            except OSError:
                self._send({"status": "error", "message": "write failed"}, 500)
                return
            self._send({"status": "ok", "size": len(data)})
            return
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
    BIND = os.environ.get("BIND", "0.0.0.0")
    PORT = int(os.environ.get("PORT", "8092"))
    ThreadingHTTPServer((BIND, PORT), Handler).serve_forever()
