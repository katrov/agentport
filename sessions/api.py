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

Агентский фасад:
GET  /api/agent/capabilities    -> команды, браузер, уведомления, UI-клиенты
POST /api/agent/open            -> {"url": "https://..."} в общий браузер
POST /api/agent/notify          -> {"title","body","url","tag"} + SSE/Web Push
POST /api/agent/ui              -> open/focus/page/project для workspace

Слушает только внутреннюю сеть compose, доступ идёт через Caddy + Authelia.
"""
import hashlib
import hmac
import json
import os
import queue
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse
from urllib.request import Request, urlopen

from shared.agentport_http import audit as audit_write
from shared.agentport_http import same_origin

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import delivery  # noqa: E402
import orchestrator  # noqa: E402
import policies  # noqa: E402
import team_runtime  # noqa: E402
import tool_models  # noqa: E402
import workflow_engine  # noqa: E402
import workflow_schedules  # noqa: E402

BINARIES = {
    "claude": "claude", "codex": "codex", "qwen": "qwen", "dsh": "dsh",
    "grok": "grok", "kimi": "kimi", "devin": "devin",
    "agy": "agy", "glm": "glm", "gigachat": "gigachat", "opencode": "opencode", "omp": "omp",
    "hermes": "hermes",
    "shell": "bash",
    # Лёгкие редакторы терминала (не агенты): доступны как CLI-сессии.
    "nvim": "nvim", "helix": "hx", "micro": "micro",
}

ALLOWED = {
    "claude", "codex", "qwen", "dsh", "grok", "kimi",
    "devin", "agy", "glm", "opencode", "omp", "hermes", "shell",
    "nvim", "helix", "micro",
}

# Редакторы — не агенты: их нельзя назначать лидом, воркером или исполнителем задачи.
EDITOR_TOOLS = {"nvim", "helix", "micro"}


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
AGENT_MAX_JSON = 64 * 1024

# Агентский фасад AgentPort: им пользуются CLI `agentport`, skill и внешние
# агенты. Здесь только проверка и нормализация входных данных; вся работа с
# браузером/UI — в соответствующих сервисах.
AGENT_TOOL_RE = re.compile(r"^[a-z0-9][a-z0-9:._-]{0,63}$")
AGENT_SESSION_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
AGENT_PROJECT_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{0,39}$")
AGENT_PAGE_RE = re.compile(r"^/[A-Za-z0-9._-]{1,80}\.html(?:\?[A-Za-z0-9_=&%./-]{0,300})?$")
AGENT_SKILL_PATH = os.environ.get("AGENTPORT_SKILL", "/etc/agentport/skills/agentport/SKILL.md")

# Статусы агентов: working / waiting / done / unknown.
STATES = {"working", "waiting", "done", "unknown"}
STATUSES: dict[str, dict] = {}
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
    "grok": "grok --continue",
    "omp": "omp --resume",
}

DSH_HEADLESS_PATCH = os.environ.get(
    "AGENTPORT_DSH_HEADLESS_PATCH", "/opt/sessions/dsh-headless.patch.yml",
)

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


def _audit(action, detail="", user="-"):
    line = audit_write(action, detail, user)
    print("audit " + line, flush=True)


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


def push_custom(payload):
    """Отправляет произвольный push всем подписчикам и чистит мёртвые."""
    vapid = _load_vapid()
    subs = _load_subs()
    if not vapid or not subs or not os.path.isfile(PUSH_SENDER):
        return {"ok": False, "sent": 0, "total": len(subs)}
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


def sse_clients():
    with EVENT_LOCK:
        return len(EVENT_SUBSCRIBERS)


def _agent_session(value, field="session"):
    value = str(value or "").strip()
    if value and not AGENT_SESSION_RE.fullmatch(value):
        raise ValueError(f"bad {field}")
    return value


def _agent_page(value):
    value = str(value or "").strip()
    if not value or len(value) > 512 or not AGENT_PAGE_RE.fullmatch(value):
        raise ValueError("bad page")
    return value


def agent_notification(data):
    """Нормализует уведомление от агента для SSE и Web Push."""
    if not isinstance(data, dict):
        raise ValueError("bad body")
    title = str(data.get("title") or "AgentPort").strip()
    body = str(data.get("body") or data.get("message") or "").strip()
    if not title or not body:
        raise ValueError("title and body required")
    if len(title) > 120 or len(body) > 2000:
        raise ValueError("notification too long")
    if any(ch in title for ch in "\r\n"):
        raise ValueError("bad title")
    url = str(data.get("url") or "/").strip()
    if (len(url) > 512 or not url.startswith("/") or url.startswith("//")
            or any(ch in url for ch in "\r\n\t")):
        raise ValueError("bad url")
    tag = str(data.get("tag") or "agentport-agent").strip()
    if not re.fullmatch(r"[a-z0-9._-]{1,64}", tag):
        raise ValueError("bad tag")
    source = _agent_session(data.get("source"), "source")
    out = {"title": title, "body": body, "url": url, "tag": tag}
    if source:
        out["source"] = source
    return out


def agent_ui_command(data):
    """Проверяет команду агенту для уже открытого workspace."""
    if not isinstance(data, dict):
        raise ValueError("bad body")
    action = str(data.get("action") or "").strip().lower()
    if action not in ("open", "focus", "page", "project"):
        raise ValueError("unknown action")
    out = {"action": action}
    source = _agent_session(data.get("source"), "source")
    if source:
        out["source"] = source

    if action in ("open", "focus"):
        tool = str(data.get("tool") or "").strip()
        if not AGENT_TOOL_RE.fullmatch(tool):
            raise ValueError("tool required")
        out["tool"] = tool
        session = _agent_session(data.get("session"))
        if session:
            out["session"] = session
        if action == "open":
            project = str(data.get("project") or "").strip()
            if project:
                if not AGENT_PROJECT_RE.fullmatch(project):
                    raise ValueError("bad project")
                if not os.path.isdir(os.path.join(PROJECTS_DIR, project)):
                    raise ValueError("project not found")
                out["project"] = project
            page = str(data.get("page") or "").strip()
            if page:
                out["page"] = _agent_page(page)
        return out

    if action == "page":
        out["path"] = _agent_page(data.get("path") or data.get("page"))
        return out

    project = str(data.get("project") or data.get("slug") or "").strip()
    if not project or not AGENT_PROJECT_RE.fullmatch(project):
        raise ValueError("project required")
    if not os.path.isdir(os.path.join(PROJECTS_DIR, project)):
        raise ValueError("project not found")
    out["project"] = project
    return out


def open_shared_url(url):
    """Открывает URL в общем браузере через open-url (или напрямую по CDP)."""
    url = str(url or "").strip()
    parsed = urlparse(url)
    if (len(url) > 2048 or parsed.scheme not in ("http", "https") or not parsed.netloc
            or any(ch.isspace() for ch in url)):
        raise ValueError("bad url")
    binary = os.environ.get("AGENTPORT_OPEN_URL_BIN") or shutil.which("open-url")
    if binary:
        try:
            proc = subprocess.run([binary, url], capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.SubprocessError) as exc:
            raise RuntimeError(str(exc)) from exc
        if proc.returncode != 0:
            raise RuntimeError((proc.stderr or "").strip() or "open-url failed")
        return "open-url"

    cdp = os.environ.get("BROWSER_CDP_URL", "http://127.0.0.1:9222").rstrip("/")
    req = Request(f"{cdp}/json/new?{quote(url, safe='')}", method="PUT")
    try:
        with urlopen(req, timeout=8) as response:  # noqa: S310 - только внутренний CDP
            response.read()
    except Exception as exc:  # noqa: BLE001 - пробрасываем текст ошибки в API
        raise RuntimeError(f"shared browser unavailable: {exc}") from exc
    return "cdp"


def _audit_url(url):
    """URL для аудита: без query/fragment/userinfo, чтобы не писать секреты."""
    parsed = urlparse(url)
    host = parsed.netloc.rsplit("@", 1)[-1]
    return (f"{parsed.scheme}://{host}{parsed.path}")[:300]


def agent_capabilities():
    """Короткая карта возможностей для CLI/skill и внешних агентов."""
    return {
        "ok": True,
        "name": "agentport",
        "browser": {
            "cdp": os.environ.get("BROWSER_CDP_URL", "http://127.0.0.1:9222"),
            "tabs": "agentport browser tabs",
            "screenshot": "agentport screenshot [path] [--url <substring>]",
        },
        "notifications": {
            "command": "agentport notify <message> [--title <title>] [--url <url>]",
            "push": push_status(),
        },
        "ui": {
            "actions": ["open", "focus", "page", "project"],
            "sse_clients": sse_clients(),
        },
        "commands": [
            "agentport open <url>",
            "agentport screenshot [path] [--url <substring>]",
            "agentport browser tabs",
            "agentport notify <message> [--title <title>] [--url <url>]",
            "agentport panel open <tool> [--session <name>] [--project <slug>]",
            "agentport panel focus <tool> [--session <name>]",
            "agentport page <path>",
            "agentport project open <slug>",
            "agentport upload <file> [--name <name>]",
            "agentport capabilities",
            "agentport skill",
            "agentport status|start|stop|wait|capture|send|watch",
            "agentport team list|show|create|lead|start|members|member|remove-member|settings|run|pause|resume|events|message",
            "agentport task list|show|create|assign|accept|progress|ask|done|fail|cancel|reopen|enqueue|review|prune|attempts",
            "agentport models <tool>",
            "agentport workspace <task>",
            "agentport integration queue",
            "agentport workflow list|show|create|run|runs|cancel",
        ],
        "skill": AGENT_SKILL_PATH if os.path.isfile(AGENT_SKILL_PATH) else None,
    }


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
    "grok": ([("GROK_BUILD_API_KEY", "Grok Build API-ключ (или вход через grok login)")], False),
}


def _read_json_file(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _has_tool_auth(tool):
    """Есть ли у инструмента ключ в окружении или файловый логин."""
    home = os.path.expanduser("~")
    if tool == "grok":
        if any(os.environ.get(v) for v in ("GROK_BUILD_API_KEY", "GROK_API_KEY")):
            return True
        grok_home = os.environ.get("GROK_HOME") or os.path.join(home, ".grok")
        return bool(_read_json_file(os.path.join(grok_home, "auth.json")))
    if tool == "claude":
        if any(os.environ.get(v) for v in ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN")):
            return True
        for path in (
            os.path.join(home, ".claude", ".credentials.json"),
            os.path.join(home, ".claude", "credentials.json"),
        ):
            if _read_json_file(path):
                return True
        if _read_json_file(os.path.join(home, ".claude.json")).get("oauthAccount"):
            return True
        return False
    return True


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


def session_meta():
    """Возвращает project/team/task/workspace/role по каждой tmux-сессии."""
    res = tmux(
        "list-sessions", "-F",
        "#{session_name}\t#{@project}\t#{@team}\t#{@task}\t#{@workspace}\t#{@role}",
    )
    out = {}
    if res is None or res.returncode != 0:
        return out
    for line in res.stdout.splitlines():
        parts = line.split("\t")
        name = parts[0]
        if not name:
            continue
        out[name] = {
            "project": parts[1] if len(parts) > 1 else "",
            "team": parts[2] if len(parts) > 2 else "",
            "task": parts[3] if len(parts) > 3 else "",
            "workspace": parts[4] if len(parts) > 4 else "",
            "role": parts[5] if len(parts) > 5 else "",
        }
    return out


def statuses_snapshot():
    with STATUS_LOCK:
        return {name: dict(value) for name, value in STATUSES.items()}


# SSE subscribers are bounded queues. Keep a short replay window so a client
# can resume after reconnect, and turn overflow into an explicit full sync.
EVENT_SUBSCRIBERS: list[queue.Queue] = []
EVENT_HISTORY: deque[dict] = deque(maxlen=500)
EVENT_NEXT_ID = 0
EVENT_LOCK = threading.Lock()


def _resync_event(event_id):
    return {"kind": "orchestration", "ts": int(time.time()), "event_id": event_id, "resync": True}


def _queue_resync(subscriber, event_id):
    try:
        while True:
            subscriber.get_nowait()
    except queue.Empty:
        pass
    try:
        subscriber.put_nowait(_resync_event(event_id))
    except queue.Full:
        pass


def emit(kind, payload=None):
    global EVENT_NEXT_ID
    event = {"kind": kind, "ts": int(time.time())}
    if payload:
        event.update(payload)
    with EVENT_LOCK:
        EVENT_NEXT_ID += 1
        event["event_id"] = EVENT_NEXT_ID
        EVENT_HISTORY.append(event)
        subscribers = list(EVENT_SUBSCRIBERS)
        for subscriber in subscribers:
            try:
                subscriber.put_nowait(event)
            except queue.Full:
                _queue_resync(subscriber, EVENT_NEXT_ID)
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
        "session_meta": session_meta(),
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


def kill_session(name, user="-"):
    tmux("kill-session", "-t", name)
    # Некоторые CLI (например GigaChat) переживают SIGHUP — добиваем сессию.
    if name in running_sessions():
        tmux("kill-session", "-t", name)
    clear_status(name)
    _forget_saved(name)
    _audit("kill", f"name={name}", user=user)
    emit("kill", {"name": name})


def _connector_env_prefix(base):
    """Shell-префикс для capability-env подключений; пусто без бинарника."""
    if not base or not shutil.which("agentport-env"):
        return ""
    return 'eval "$(agentport-env ' + base + ' 2>/dev/null)"; '


def start_session(name, resume=False, project=None, user="-", team=None, task=None,
                  workspace=None, role=None, env=None, model=None, prompt=None):
    if name in running_sessions():
        if role:
            raise RuntimeError("session busy")
        return
    # Осталась мёртвая сессия (remain-on-exit) — освобождаем имя и стартуем заново.
    has = tmux("has-session", "-t", "=" + name)
    if has is not None and has.returncode == 0:
        if role and name in running_sessions():
            raise RuntimeError("session busy")
        tmux("kill-session", "-t", name)
    clear_status(name)
    base = session_base(name) or name
    tool = RESUME.get(base) if resume else None
    if not tool:
        tool = BINARIES.get(base, base)
    if base == "dsh" and role and prompt is not None:
        # У DSH нет встроенного интерактивного TUI-профиля. Для задач
        # используем официальный headless-профиль: агент получает задание
        # аргументом, выполняет его и завершается.
        invocation = _connector_env_prefix(base) + "dsh --profile headless"
        if os.path.isfile(DSH_HEADLESS_PATCH):
            invocation += " --patch " + shlex.quote(DSH_HEADLESS_PATCH)
        invocation += " " + shlex.quote(" ".join(prompt.splitlines()))
    else:
        invocation = _connector_env_prefix(base) + tool
        for arg in tool_models.model_arguments(base, model):
            invocation += " " + shlex.quote(arg)
        if base == "grok" and role in ("lead", "worker", "reviewer"):
            # Управляемая сессия Grok Build: доверяем рабочему каталогу и не
            # останавливаемся на подтверждениях инструментов.
            invocation += " --trust --always-approve"
    cmd = "bash -lc " + shlex.quote(invocation)
    env = dict(env or {})
    if model:
        env.setdefault("AGENTPORT_MODEL", model)
    args = ["new-session", "-d", "-s", name]
    cwd = workspace or (os.path.join(PROJECTS_DIR, project) if project else None)
    if cwd:
        args += ["-c", cwd]
    for key, value in env.items():
        args.extend(["-e", f"{key}={value}"])
    result = tmux(*args, cmd)
    if role and (result is None or result.returncode):
        raise RuntimeError(f"cannot start {name}")
    opts = {}
    if project:
        opts["@project"] = project
    if team:
        opts["@team"] = team
    if task:
        opts["@task"] = task
        if env.get("AGENTPORT_TASK_ATTEMPT"):
            opts["@attempt"] = str(env["AGENTPORT_TASK_ATTEMPT"])
    if workspace:
        opts["@workspace"] = workspace
    if role:
        opts["@role"] = role
    if model:
        opts["@model"] = model
    for key, value in opts.items():
        result = tmux("set-option", "-t", "=" + name + ":", key, value)
        if role and (result is None or result.returncode):
            tmux("kill-session", "-t", name)
            raise RuntimeError(f"cannot set {key} for {name}")
    _audit("start", f"name={name} resume={1 if resume else 0}", user=user)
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
    base = session_base(name)
    if base:
        command = _connector_env_prefix(base) + command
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


def restore_sessions(user="-"):
    """Поднимает раскладку и перезапускает агентов с resume-командами."""
    _audit("restore", user=user)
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
            start_session(name, resume=True, user=user)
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


def lead_prompt(team):
    tid = team.get("id", "")
    goal = (team.get("goal") or "не задана").strip()
    projects = ", ".join(team.get("projects") or [])
    return (
        f"Ты — лид команды «{team.get('slug', '')}» (id {tid}). Цель: {goal}. "
        f"Проекты: {projects}. Доска: agentport team show {tid}. "
        f"Создавай задачи: agentport task create --team {tid} --title ... --brief ... "
        "--repos project/repo --scopes 'project/repo:src/**' "
        "--role <роль участника> --priority 0..3 --depends-on <id,id>. "
        "При активном запуске оставь назначения планировщику. Вручную: agentport task assign <id> --tool <tool>. "
        "Сначала прочитай доску и состав, при необходимости создай план для текущего запуска. "
        "Не выполняй задачи сам. Проверяй результаты и вопросы через agentport team events "
        f"{tid}. Не создавай дубликаты. При необходимости решения пользователя вызови agentport notify."
    )


def _send_assignment(session, prompt):
    # CLI в интерактивной панели не подтверждает приём через send-keys.
    # Фактическое начало работы подтверждается отдельно через task accept.
    # Grok Build стартует TUI медленнее остальных CLI.
    time.sleep(2.5 if session_base(session) == "grok" else 1.2)
    target = "=" + session + ":"
    if session not in running_sessions():
        raise RuntimeError(f"{session} exited before prompt delivery")
    result = tmux("send-keys", "-l", "-t", target, " ".join(prompt.splitlines()))
    if result is None or result.returncode:
        raise RuntimeError(f"cannot deliver prompt to {session}")
    # TUI-агенты вставляют длинный текст в строку ввода асинхронно; Enter,
    # отправленный сразу следом, может потеряться и задача останется в claimed.
    time.sleep(1.0)
    result = tmux("send-keys", "-t", target, "Enter")
    if result is None or result.returncode:
        raise RuntimeError(f"cannot deliver prompt to {session}")


def _stop_worker(task):
    owner = task["owner_session"]
    if not owner or owner not in running_sessions():
        return
    meta = (TeamRuntime.snapshot() or {}).get(owner)
    if not meta:
        raise RuntimeError("Не удалось подтвердить сессию исполнителя")
    if (meta["task"] == task["id"] and meta["team"] == task["team_id"] and meta["role"] == "worker"
            and meta["attempt"] in (0, task["attempt"])):
        kill_session(owner)
        if owner in running_sessions():
            raise RuntimeError(f"cannot stop {owner}")


def _launch_worker(task, workspace, env):
    session = task["owner_session"]
    if task.get("plan"):
        prompt = (
            f"Ты планировщик команды. Прочитай CONTEXT.md и TASK.md. Разбей задачу {task['id']} "
            "на подзадачи и создай их через agentport task create. "
            f"Обязательно указывай --team {task['team_id']} и --parent {task['id']}, для связей — "
            "--depends-on <id,id>, для исполнителя — --role <роль участника>. "
            "Подзадачи должны покрывать весь объём и не дублировать друг друга. "
            f"Не выполняй подзадачи сам и не пиши код. Когда план готов, вызови agentport task done {task['id']}."
        )
    else:
        prompt = (
            f"Ты исполнитель. Сначала выполни agentport task accept {task['id']}. "
            "Если команда отклонена, остановись. Иначе прочитай CONTEXT.md, TASK.md и env.json "
            "в текущем каталоге, выполни задачу в указанных worktree, проверь и закоммить изменения. "
            f"Сообщай прогресс: agentport task progress {task['id']} --message 'текст', "
            f"вопрос лиду: agentport task ask {task['id']} --message 'вопрос'. "
            f"Запиши итог в RESULT.md и вызови agentport task done {task['id']} "
            f"или при ошибке agentport task fail {task['id']} --summary с причиной."
        )
    is_dsh = session_base(session) == "dsh"
    start_session(session, project=task["project"], workspace=workspace,
                  team=task["team_id"], task=task["id"], role="worker",
                  env=env, model=task["model"], prompt=prompt if is_dsh else None)
    try:
        if not is_dsh:
            _send_assignment(session, prompt)
    except RuntimeError:
        _stop_worker(task)
        raise


def _launch_reviewer(task_id, session, tool, model, team):
    """Запускает сессию ревьюера для готовой задачи, ожидающей review."""
    task = orchestrator.get_task(task_id)
    if not task or task["reviewer_session"] != session:
        raise ValueError("reviewer assignment lost")
    env = {
        "AGENTPORT_TEAM_ID": team["id"], "AGENTPORT_TEAM_ROLE": "reviewer",
        "AGENTPORT_TASK_ID": task_id, "AGENTPORT_REVIEWER_SESSION": session,
        "AGENTPORT_TASK_ATTEMPT": str(task["attempt"]),
    }
    prompt = (
        f"Ты ревьюер задачи {task_id} команды {team['slug']}. Прочитай задачу "
        f"(`agentport task show {task_id}`), её worktree (`agentport workspace {task_id}`) "
        "и результат, затем реши: одобрить или отклонить. "
        f"`agentport task review {task_id} --decision approved|rejected --summary 'обоснование'`."
    )
    is_dsh = session_base(session) == "dsh"
    start_session(session, project=team["project"], team=team["id"], task=task_id, role="reviewer",
                  env=env, model=model, prompt=prompt if is_dsh else None)
    try:
        if not is_dsh:
            _send_assignment(session, prompt)
    except RuntimeError:
        kill_session(session)
        raise


def allocate_lead_session(tool, preferred, team_id):
    """Свободное имя сессии для лида; чужую сессию не переиспользуем."""
    running = set(running_sessions())
    meta = session_meta()
    chosen = preferred or tool
    if chosen and session_ok(chosen):
        if chosen in running:
            owner = meta.get(chosen) or {}
            if owner.get("team") == team_id and owner.get("role") == "lead":
                return chosen
        else:
            return chosen
    if tool not in running:
        return tool
    for i in range(2, MAX_INSTANCES + 1):
        name = f"{tool}-{i}"
        if name not in running:
            return name
    raise RuntimeError("no free session slots")


def allocate_worker_session(tool, preferred):
    """Свободная сессия воркера; занятую чужую не переиспользуем."""
    running = set(running_sessions())
    if sum(session_base(name) == tool for name in running) >= MAX_INSTANCES:
        raise RuntimeError("no free session slots")
    if preferred:
        if not session_ok(preferred):
            raise ValueError("bad session")
        if preferred in running:
            raise ValueError("session busy")
        return preferred
    if tool not in running:
        return tool
    for i in range(2, MAX_INSTANCES + 1):
        name = f"{tool}-{i}"
        if name not in running:
            return name
    raise RuntimeError("no free session slots")



def _validate_agent(tool, model):
    if tool == "shell" or tool in EDITOR_TOOLS or tool not in available_tools():
        raise ValueError("tool unavailable")
    if model and not tool_models.valid_model(tool, model):
        raise ValueError("unknown model")


def _start_lead(team):
    preferred = team["lead_session"]
    tool = team["lead_tool"] or session_base(preferred)
    model = team["lead_model"]
    if preferred and session_base(preferred) != tool:
        raise ValueError("session/tool mismatch")
    _validate_agent(tool, model)
    session = allocate_lead_session(tool, preferred, team["id"])
    started = session not in running_sessions()
    if started:
        env = {
            "AGENTPORT_TEAM_ID": team["id"], "AGENTPORT_TEAM_SLUG": team["slug"],
            "AGENTPORT_TEAM_ROLE": "lead", "AGENTPORT_TEAM_GOAL": team["goal"],
            "AGENTPORT_PROJECTS": json.dumps(team["projects"]),
        }
        prompt = lead_prompt(team)
        is_dsh = session_base(session) == "dsh"
        start_session(session, project=team["project"], team=team["id"], role="lead",
                      env=env, model=model, prompt=prompt if is_dsh else None)
        try:
            if not is_dsh:
                _send_assignment(session, prompt)
        except RuntimeError:
            kill_session(session)
            raise
    if session != preferred or not team["lead_tool"]:
        orchestrator.set_lead(team["id"], session, tool, model)
    return {"started": started, "session": session, "tool": tool, "model": model}


class TeamRuntime:
    launch = staticmethod(_launch_worker)
    start_lead = staticmethod(_start_lead)
    launch_reviewer = staticmethod(_launch_reviewer)

    @staticmethod
    def snapshot():
        result = tmux("list-panes", "-a", "-F", "#{session_name}\t#{pane_dead}\t#{@team}\t#{@task}\t#{@role}"
                      "\t#{window_activity}\t#{@attempt}\t#{pane_current_command}\t#{session_attached}\t#{window_active}\t#{pane_active}")
        if result is None:
            return None
        if result.returncode:
            return {} if "no server running" in result.stderr or "No such file" in result.stderr else None
        states = statuses_snapshot()
        candidates = {}
        for line in result.stdout.splitlines():
            name, dead, team, task, role, activity, attempt, command, attached, window, pane = line.split("\t", 10)
            if dead != "0":
                continue
            candidates.setdefault(name, []).append({
                "team": team, "task": task, "role": role, "activity": int(activity or 0),
                "state": states.get(name, {}).get("state"), "attempt": int(attempt or 0),
                "command": command, "attached": attached != "0",
                "managed": bool(team and task and role in ("worker", "lead")),
                "active": window == "1" and pane == "1",
            })
        panes = {}
        for name, items in candidates.items():
            # A worker may legitimately work in a non-active tmux window. Prefer
            # managed metadata over the currently visible pane, otherwise the
            # scheduler would mistake a live worker for an exited session.
            panes[name] = max(items, key=lambda item: (item["managed"], item["active"], item["activity"]))
            panes[name].pop("managed", None)
            panes[name].pop("active", None)
        return panes

    @staticmethod
    def available(member):
        tool = member["tool"]
        if tool == "shell" or tool not in available_tools():
            return False
        requirement = missing_credentials().get(tool)
        if requirement and requirement.get("hard"):
            return False
        if tool in ("claude", "grok"):
            return _has_tool_auth(tool)
        return True

    @staticmethod
    def stop_worker(task):
        _stop_worker(task)

    @staticmethod
    def allocate(tool):
        try:
            return allocate_worker_session(tool, "")
        except RuntimeError:
            # Освобождаем только закончившуюся управляемую сессию. Пользовательские панели не трогаем.
            for name, pane in (TeamRuntime.snapshot() or {}).items():
                if session_base(name) != tool or pane["role"] != "worker" or pane["attached"]:
                    continue
                task = orchestrator.get_task(pane["task"])
                if (task and task["member_id"] and task["owner_session"] == name and task["attempt"] == pane["attempt"]
                        and task["status"] not in team_runtime.ACTIVE and time.time() - task["updated_at"] > 5):
                    _stop_worker(task)
                    return allocate_worker_session(tool, "")
            raise

    @staticmethod
    def notify_lead(team, pending):
        session = team["lead_session"]
        pane = (TeamRuntime.snapshot() or {}).get(session)
        if not pane or pane["team"] != team["id"] or pane["role"] != "lead" or pane["command"] in ("sh", "bash", "zsh", "fish", "dash"):
            raise RuntimeError("Нет активной панели лида")
        # В терминал идут только системные идентификаторы. Текст сообщений читается из журнала.
        text = (f"Проверь события до №{pending[0]['id']}: agentport team events {team['id']}. "
                f"Обнови план и проверь результаты через agentport team show {team['id']}. "
                "При вопросе ответь исполнителю через agentport send <session> --text 'ответ'.")
        _send_assignment(session, text)

    @staticmethod
    def publish(event):
        team = event["team_id"]
        emit("orchestration", {"team": team, "id": event["id"], "task": event["task_id"], "action": event["kind"]})
        texts = {
            "attention": "Команде требуется решение", "completed": "Все задачи запуска выполнены",
            "ask": "Исполнитель задал вопрос", "stalled": "Проверьте состояние исполнителя",
            "conflict": "Слияние дало конфликт", "review": "Задача ожидает review",
            "failed": "Задача завершилась с ошибкой",
        }
        if event["kind"] in texts:
            url = "/team.html?team=" + team
            if event["task_id"]:
                url += "&task=" + event["task_id"]
            payload = {"title": "AgentPort", "body": texts[event["kind"]], "url": url, "tag": team}
            emit("notify", payload)
            threading.Thread(target=push_custom, args=(payload,), daemon=True).start()
        if event["kind"] in WEBHOOK_EVENTS:
            threading.Thread(target=_send_webhook, args=(dict(event),), daemon=True).start()


WEBHOOK_EVENTS = ("attention", "ask", "failed", "completed")


def _send_webhook(event):
    """Отправляет HTTP POST JSON на webhook_url команды при ключевых событиях."""
    try:
        team = orchestrator.get_team(event["team_id"])
    except Exception:  # noqa: BLE001
        return
    url = ((team or {}).get("webhook_url") or "").strip()
    if not url or not url.startswith(("http://", "https://")):
        return
    body = json.dumps({
        "event": event["kind"],
        "id": event.get("id"),
        "team_id": event["team_id"],
        "team_slug": (team or {}).get("slug", ""),
        "task_id": event.get("task_id", ""),
        "message": event.get("message", ""),
        "created_at": event.get("created_at"),
    }, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "agentport-webhook/1.0",
        "X-AgentPort-Event": str(event["kind"]),
    }
    secret = ((team or {}).get("webhook_secret") or "").strip()
    if secret:
        sig = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
        headers["X-AgentPort-Signature"] = "sha256=" + sig
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            resp.read(1024)
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write(f"webhook error ({event['team_id']}): {exc}\n")


def _stop_team_sessions(team_id):
    """Останавливает все управляемые tmux-сессии удаляемой команды."""
    for name, info in (TeamRuntime.snapshot() or {}).items():
        if info.get("team") == team_id:
            kill_session(name)


scheduler = team_runtime.Scheduler(TeamRuntime())


def _public_team(team):
    """Return a team API view without ever disclosing the webhook secret."""
    if not team:
        return team
    view = dict(team)
    secret = view.pop("webhook_secret", None)
    view["webhook_secret_configured"] = bool(secret)
    return view


def _public_teams(teams):
    return [_public_team(team) for team in teams]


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

    def _json_body(self, limit=AGENT_MAX_JSON):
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

    def _agent_post(self, path):
        """Агентские действия: браузер, уведомления и команды workspace."""
        path = path.rstrip("/") or "/api/agent"
        try:
            if path == "/api/agent/open":
                data = self._json_body()
                url = str(data.get("url") or "").strip()
                via = open_shared_url(url)
                self._audit("agent.open", f"url={_audit_url(url)}")
                self._send({"ok": True, "via": via, "url": url})
                return
            if path == "/api/agent/notify":
                payload = agent_notification(self._json_body())
                emit("notify", payload)
                threading.Thread(target=push_custom, args=(payload,), daemon=True).start()
                self._audit("agent.notify", f"title={payload['title'][:120]}")
                self._send({
                    "ok": True,
                    "sse_clients": sse_clients(),
                    "push": push_status(),
                })
                return
            if path == "/api/agent/ui":
                command = agent_ui_command(self._json_body())
                emit("ui", command)
                self._audit(
                    "agent.ui",
                    f"action={command['action']} tool={command.get('tool', '-')} "
                    f"project={command.get('project', command.get('path', '-'))}",
                )
                self._send({
                    "ok": True,
                    "action": command["action"],
                    "sse_clients": sse_clients(),
                })
                return
        except ValueError as exc:
            self._send({"ok": False, "error": str(exc)}, 400)
            return
        except RuntimeError as exc:
            self._send({"ok": False, "error": str(exc)}, 502)
            return
        self.send_error(404)

    def _orch_get(self, path, q):
        path = path.rstrip("/") or path
        try:
            if path == "/api/models":
                tool = (q.get("tool") or [""])[0].strip()
                if not tool:
                    self._send({"error": "tool required"}, 400)
                    return
                if tool not in available_tools():
                    self._send({"error": "tool unavailable"}, 400)
                    return
                refresh = (q.get("refresh") or [""])[0].strip().lower() in ("1", "true", "yes")
                if refresh:
                    with tool_models._lock:
                        tool_models._cache.pop(tool.lower(), None)
                self._send(tool_models.models_for(tool))
                return
            if path == "/api/teams":
                self._send({"teams": _public_teams(orchestrator.list_teams())})
                return
            if path == "/api/workflows":
                team_id = (q.get("team") or [None])[0]
                self._send({"workflows": workflow_engine.list_workflows(team_id)})
                return
            if path == "/api/workflow-runs":
                self._send({"runs": workflow_engine.list_runs()})
                return
            if path == "/api/schedules":
                self._send({"schedules": workflow_schedules.list_schedules()})
                return
            if path.startswith("/api/schedules/"):
                schedule = workflow_schedules.get(path[len("/api/schedules/"):])
                if not schedule:
                    self._send({"error": "schedule not found"}, 404)
                    return
                self._send({"schedule": schedule})
                return
            if path.startswith("/api/workflows/"):
                rest = path[len("/api/workflows/"):]
                if rest.endswith("/runs"):
                    workflow_id = rest[:-len("/runs")].rstrip("/")
                    self._send({"runs": workflow_engine.list_runs(workflow_id=workflow_id)})
                    return
                workflow = workflow_engine.get_workflow(rest)
                if not workflow:
                    self._send({"error": "workflow not found"}, 404)
                    return
                self._send({"workflow": workflow, "runs": workflow_engine.list_runs(workflow_id=rest)})
                return
            if path.startswith("/api/workflow-runs/"):
                run = workflow_engine.get_run(path[len("/api/workflow-runs/"):])
                if not run:
                    self._send({"error": "workflow run not found"}, 404)
                    return
                self._send({"run": run})
                return
            if path == "/api/teams/backup":
                self._send(orchestrator.backup_info())
                return
            if path == "/api/teams/backup/download":
                info = orchestrator.create_backup()
                bak_path = info["backup_path"]
                with open(bak_path, "rb") as fh:
                    raw = fh.read()
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", 'attachment; filename="teams.db"')
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(raw)
                return
            if path.startswith("/api/teams/"):
                rest = path[len("/api/teams/"):]
                bits = rest.split("/")
                team_id = bits[0]
                if len(bits) >= 2 and bits[1] == "worktrees":
                    self._send({"worktrees": orchestrator.worktrees_for_team(team_id)})
                    return
                if len(bits) >= 2 and bits[1] == "integration":
                    self._send({"queue": orchestrator.integration_for_team(team_id)})
                    return
                if len(bits) >= 2 and bits[1] == "stats":
                    self._send({"stats": orchestrator.team_stats(team_id)})
                    return
                if len(bits) >= 2 and bits[1] == "policy":
                    self._send({"policy": policies.get(team_id)})
                    return
                team = orchestrator.get_team(team_id)
                if not team:
                    self._send({"error": "team not found"}, 404)
                    return
                self._send({
                    "team": _public_team(team),
                    "tasks": orchestrator.list_tasks(team_id=team["id"]),
                    "members": orchestrator.members(team_id),
                    "events": orchestrator.events(team_id),
                    "run": orchestrator.latest_run(team_id),
                })
                return
            if path == "/api/tasks":
                team = (q.get("team") or [None])[0]
                status = (q.get("status") or [None])[0]
                self._send({"tasks": orchestrator.list_tasks(team_id=team, status=status)})
                return
            if path.startswith("/api/tasks/"):
                rest = path[len("/api/tasks/"):]
                if rest.endswith("/attempts"):
                    task = orchestrator.get_task(rest[: -len("/attempts")])
                    if not task:
                        self._send({"error": "task not found"}, 404)
                        return
                    self._send({"attempts": orchestrator.task_attempts(task["id"])})
                    return
                task = orchestrator.get_task(rest)
                if not task:
                    self._send({"error": "task not found"}, 404)
                    return
                self._send({
                    "task": task,
                    "worktrees": orchestrator.workspaces_for_task(task["id"]),
                    "attempts": orchestrator.task_attempts(task["id"]),
                    "deliveries": delivery.list_deliveries(task["id"]),
                    "events": orchestrator.events(task["team_id"], task["id"]),
                })
                return
            if path.startswith("/api/workspaces/"):
                self._send({
                    "worktrees": orchestrator.workspaces_for_task(path[len("/api/workspaces/"):]),
                })
                return
            if path == "/api/integration/queue":
                self._send({"queue": orchestrator.integration_queue()})
                return
            if path == "/api/deliveries":
                self._send({"deliveries": delivery.list_deliveries()})
                return
            if path.startswith("/api/deliveries/"):
                item = delivery.list_deliveries()
                delivery_id = path[len("/api/deliveries/"):]
                found = next((row for row in item if row["id"] == delivery_id), None)
                if not found:
                    self._send({"error": "delivery not found"}, 404)
                    return
                self._send({"delivery": found})
                return
            if path == "/api/repos":
                project = (q.get("project") or [""])[0]
                self._send({"repos": orchestrator.sync_repos(project) if project else []})
                return
        except Exception as exc:  # noqa: BLE001
            self._send({"error": str(exc)}, 500)
            return
        self.send_error(404)

    def _review_authorized(self, task):
        """Allow human review or the member/session assigned as reviewer."""
        user = (self.headers.get("Remote-User") or "").strip()
        if not user or user == "-":
            return False
        team = orchestrator.get_team(task["team_id"]) or {}
        # human_review deliberately keeps the existing human decision flow:
        # any authenticated portal user may make that decision.
        if team.get("human_review"):
            return True
        identity = user.casefold()
        for member in orchestrator.members(task["team_id"]):
            if identity in {str(member.get("id", "")).casefold(),
                            str(member.get("name", "")).casefold()}:
                if member.get("id") == task.get("reviewer_id"):
                    return True
        session = (self.headers.get("X-Agentport-Session") or "").strip()
        return bool(session and session == task.get("reviewer_session"))


    def _orch_post(self, path, q):
        norm_path = path.rstrip("/") or path
        if norm_path == "/api/teams/backup":
            try:
                self._send({"ok": True, **orchestrator.create_backup()})
            except Exception as exc:
                self._send({"error": str(exc)}, 500)
            return
        if norm_path == "/api/teams/backup/restore":
            try:
                length = int(self.headers.get("Content-Length", "0") or 0)
            except ValueError:
                self._send({"error": "invalid content-length"}, 400)
                return
            if length <= 0 or length > 100 * 1024 * 1024:
                self._send({"error": "invalid backup size"}, 400)
                return
            raw = self.rfile.read(length)
            try:
                info = orchestrator.restore_backup(raw)
            except ValueError as exc:
                self._send({"error": str(exc)}, 400)
                return
            except Exception as exc:
                self._send({"error": str(exc)}, 500)
                return
            self._send({"ok": True, **info})
            return
        try:
            body = self._json_body()
        except ValueError:
            self._send({"error": "bad body"}, 400)
            return
        path = norm_path
        parts = path.split("/")
        try:
            if len(parts) == 5 and parts[1:3] == ["api", "deliveries"] and parts[4] == "refresh":
                self._send({"delivery": delivery.refresh(parts[3])})
                return
            if len(parts) == 5 and parts[1:3] == ["api", "tasks"] and parts[4] == "delivery":
                task = orchestrator.get_task(parts[3])
                if not task:
                    raise KeyError("task not found")
                item = delivery.publish(
                    parts[3], body.get("repo_id", ""), body.get("provider", ""),
                    body.get("base_branch", ""), body.get("title", ""), body.get("body", ""),
                    bool(body.get("draft", False)),
                )
                self._send({"delivery": item})
                return
            if path == "/api/workflows":
                workflow = workflow_engine.create_workflow(
                    body.get("team_id", ""), body.get("name", ""), body.get("definition"),
                    body.get("enabled", True),
                )
                self._send({"workflow": workflow})
                return
            if len(parts) == 5 and parts[1:3] == ["api", "workflows"] and parts[4] == "run":
                run = workflow_engine.run_workflow(parts[3], body.get("input", {}))
                self._send({"run": run})
                return
            if len(parts) == 5 and parts[1:3] == ["api", "workflow-runs"] and parts[4] == "cancel":
                run = workflow_engine.cancel_run(parts[3])
                self._send({"run": run})
                return
            if path == "/api/schedules":
                schedule = workflow_schedules.create(
                    body.get("workflow_id", ""), body.get("interval_seconds"), body.get("first_run_at"),
                )
                self._send({"schedule": schedule})
                return
            if len(parts) == 5 and parts[1:3] == ["api", "schedules"] and parts[4] in ("enable", "disable"):
                schedule = workflow_schedules.set_enabled(parts[3], parts[4] == "enable")
                self._send({"schedule": schedule})
                return
            if path == "/api/teams":
                projects = body.get("projects")
                if projects is None:
                    projects = body.get("project", "")
                lead_session = (body.get("lead_session") or "").strip()
                lead_tool = (body.get("lead_tool") or "").strip()
                lead_model = (body.get("lead_model") or "").strip()
                if not lead_tool and lead_session:
                    lead_tool = session_base(lead_session) or ""
                if lead_model and not tool_models.valid_model(lead_tool, lead_model):
                    self._send({"error": "unknown model"}, 400)
                    return
                team = orchestrator.create_team(
                    body.get("slug", ""), projects,
                    body.get("goal", ""), lead_session, lead_tool, lead_model,
                )
                self._send({"team": _public_team(team)})
                return
            if len(parts) == 5 and parts[1:3] == ["api", "teams"] and parts[4] == "lead":
                session = (body.get("session") or "").strip()
                tool = (body.get("tool") or "").strip()
                model = (body.get("model") or "").strip()
                if not tool and session:
                    tool = session_base(session) or ""
                if model and not tool_models.valid_model(tool, model):
                    self._send({"error": "unknown model"}, 400)
                    return
                team = orchestrator.set_lead(
                    parts[3], session, tool, model,
                )
                self._send({"team": _public_team(team)})
                return
            if len(parts) == 5 and parts[1:3] == ["api", "teams"] and parts[4] == "policy":
                self._send({"policy": policies.set_policy(parts[3], body.get("policy", body))})
                return
            if len(parts) == 5 and parts[1:3] == ["api", "teams"] and parts[4] == "update":
                team = orchestrator.update_team(
                    parts[3], body.get("slug"), body.get("projects"), body.get("goal"),
                    body.get("max_parallel"), body.get("auto_integrate"), body.get("budget_seconds"),
                    body.get("require_review"), body.get("max_attempts"),
                    body.get("run_budget_seconds"), body.get("reviewer_role"),
                    body.get("webhook_url"), body.get("webhook_secret"),
                    body.get("test_command"), body.get("require_tests"),
                    body.get("human_review"),
                )
                self._send({"team": _public_team(team)})
                return
            if len(parts) == 5 and parts[1:3] == ["api", "teams"]:
                team_id, action = parts[3], parts[4]
                team = orchestrator.get_team(team_id)
                if not team:
                    raise KeyError("team not found")
                if action == "start":
                    result = _start_lead(team)
                    emit("ui", {"action": "open", "tool": result["tool"], "session": result["session"]})
                elif action == "member":
                    if body.get("enabled", True):
                        _validate_agent(body.get("tool"), body.get("model"))
                    result = {"member": orchestrator.change_member(team_id, body)}
                elif action == "remove-member":
                    orchestrator.change_member(team_id, body, remove=True)
                    result = {"removed": True}
                elif action in ("run", "pause", "resume"):
                    result = {"run": orchestrator.control_run(team_id, action)}
                elif action == "message":
                    result = {"event": orchestrator.message(team_id, body.get("message"))}
                elif action == "delete":
                    result = orchestrator.delete_team(team_id, stop_sessions=_stop_team_sessions)
                elif action == "reset-failed":
                    result = orchestrator.reset_failed_tasks(team_id)
                else:
                    self.send_error(404)
                    return
                self._send(result)
                return
            if path == "/api/tasks":
                task = orchestrator.create_task(
                    body.get("team_id", ""), body.get("title", ""),
                    body.get("brief", ""), body.get("repos"), body.get("write_scopes"),
                    depends_on=body.get("depends_on"), role=body.get("role", ""), priority=body.get("priority", 2),
                    base_branch=body.get("base_branch", ""), draft=body.get("draft", False),
                    parent_id=body.get("parent_id", ""), plan=body.get("plan", False),
                )
                self._send({"task": task})
                return
            if len(parts) == 5 and parts[1:3] == ["api", "tasks"]:
                task_id, action = parts[3], parts[4]
                if action == "assign":
                    task = orchestrator.get_task(task_id)
                    if not task:
                        self._send({"error": "task not found"}, 404)
                        return
                    tool = (body.get("tool") or "").strip()
                    session = (body.get("session") or "").strip()
                    model = (body.get("model") or "").strip()
                    if session:
                        base = session_base(session) or ""
                        if tool and base and tool != base:
                            self._send({"error": "session/tool mismatch"}, 400)
                            return
                        tool = tool or base
                    if not tool:
                        self._send({"error": "tool required"}, 400)
                        return
                    if tool == "shell" or tool in EDITOR_TOOLS or tool not in available_tools():
                        self._send({"error": "tool unavailable"}, 400)
                        return
                    if model and not tool_models.valid_model(tool, model):
                        self._send({"error": "unknown model"}, 400)
                        return
                    try:
                        session = allocate_worker_session(tool, session)
                    except ValueError as exc:
                        self._send({"error": str(exc)}, 400)
                        return
                    task, workspace, env = orchestrator.assign_task(task_id, session, tool, model, _launch_worker,
                                                                    attempt=body.get("attempt"))
                    self._send({"task": task, "workspace": workspace, "env": env, "started": True})
                    return
                if action in ("progress", "ask"):
                    task = orchestrator.get_task(task_id)
                    if not task:
                        raise KeyError("task not found")
                    orchestrator.message(task["team_id"], body.get("message"), kind=action, task_id=task_id,
                                         attempt=body.get("attempt"))
                    self._send({"task": orchestrator.get_task(task_id)})
                    return
                if action == "accept":
                    task = orchestrator.accept_task(task_id, body.get("attempt"))
                elif action == "heartbeat":
                    task = orchestrator.heartbeat_task(
                        task_id, body.get("attempt"), log=body.get("log", ""),
                        tokens_used=body.get("tokens_used"), cost_micros=body.get("cost_micros"),
                    )
                elif action == "update":
                    task = orchestrator.update_task(
                        task_id, body.get("title"), body.get("brief"), body.get("repos"),
                        body.get("write_scopes"), body.get("depends_on"), body.get("role"),
                        body.get("priority"), body.get("base_branch"),
                    )
                elif action == "publish":
                    task = orchestrator.publish_task(task_id)
                elif action == "draft":
                    task = orchestrator.draft_task(task_id)
                elif action == "complete":
                    task = orchestrator.complete_task(
                        task_id, body.get("status", "done"), body.get("summary", ""), body.get("attempt"),
                    )
                elif action == "review":
                    current = orchestrator.get_task(task_id)
                    if not current:
                        raise KeyError("task not found")
                    if not self._review_authorized(current):
                        raise PermissionError("reviewer is not authorized")
                    task = orchestrator.review_task(
                        task_id, body.get("decision", ""), body.get("summary", ""), body.get("attempt"),
                        self.headers.get("Remote-User") or "-",
                    )
                elif action == "reopen":
                    task = orchestrator.reopen_task(
                        task_id, _stop_worker, body.get("attempt"), body.get("reason", ""),
                    )
                elif action == "cancel":
                    task = orchestrator.cancel_task(task_id, _stop_worker, body.get("attempt"))
                else:
                    task = None
                if action == "prune":
                    self._send({"task": orchestrator.prune_task(task_id)})
                    return
                if task:
                    emit("task", {"id": task_id, "team": task["team_id"], "status": task["status"]})
                    self._send({"task": task})
                    return
                if action == "enqueue":
                    orchestrator.enqueue(task_id, body.get("attempt"))
                    self._send({"queued": True, "task": orchestrator.get_task(task_id)})
                    return
        except KeyError as exc:
            self._send({"error": str(exc)}, 404)
            return
        except PermissionError as exc:
            self._send({"error": str(exc)}, 403)
            return
        except ValueError as exc:
            self._send({"error": str(exc)}, 400)
            return
        except RuntimeError as exc:
            self._send({"error": str(exc)}, 502)
            return
        except Exception as exc:  # noqa: BLE001
            self._send({"error": str(exc)}, 500)
            return
        self.send_error(404)

    def _sse(self):
        """Отдаёт поток событий (text/event-stream) до отключения клиента."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        subscriber = queue.Queue(maxsize=200)
        try:
            cursor = int(self.headers.get("Last-Event-ID", "0") or 0)
        except ValueError:
            cursor = 0
        query_cursor = (self._qs().get("since") or [""])[0]
        if query_cursor:
            try:
                cursor = max(cursor, int(query_cursor))
            except ValueError:
                pass
        with EVENT_LOCK:
            history = list(EVENT_HISTORY)
            EVENT_SUBSCRIBERS.append(subscriber)
            if cursor and history:
                first_id = history[0]["event_id"]
                replay = ([_resync_event(EVENT_NEXT_ID)] if cursor < first_id - 1
                          else [event for event in history if event["event_id"] > cursor])
                if len(replay) >= subscriber.maxsize:
                    _queue_resync(subscriber, EVENT_NEXT_ID)
                else:
                    for event in replay:
                        subscriber.put_nowait(event)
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
                data = f"id: {event.get('event_id', '')}\nevent: {event.get('kind', 'message')}\ndata: {json.dumps(event)}\n\n"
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
        if path == "/healthz":
            self._send({"ok": True})
            return
        if path in ("/api/agent", "/api/agent/", "/api/agent/capabilities"):
            self._send(agent_capabilities())
            return
        if path.startswith(("/api/teams", "/api/tasks", "/api/workspaces",
                            "/api/integration", "/api/repos", "/api/models",
                            "/api/workflows", "/api/workflow-runs", "/api/deliveries",
                            "/api/schedules")):
            self._orch_get(path, self._qs())
            return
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
            if not session_ok(name):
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
            if not session_ok(name):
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
        user = self.headers.get("Remote-User", "-")
        if path.startswith("/api/agent"):
            self._agent_post(path)
            return
        if path.startswith(("/api/teams", "/api/tasks", "/api/workspaces",
                            "/api/integration", "/api/repos", "/api/workflows",
                            "/api/workflow-runs", "/api/deliveries", "/api/schedules")):
            self._orch_post(path, self._qs())
            scheduler.wake.set()
            return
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
                restore_sessions(user=user)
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
            kill_session(name, user=user)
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
            start_session(name, project=project or None, user=user)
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
    server = ThreadingHTTPServer((BIND, PORT), Handler)
    orchestrator.resume_integrations()
    orchestrator.start_backup()
    scheduler.start()
    server.serve_forever()
