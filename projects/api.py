#!/usr/bin/env python3
"""agentport projects: список, создание, клонирование, удаление."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from shared.agentport_http import audit as audit_write
from shared.agentport_http import same_origin

PROJECTS_DIR = os.environ.get("AGENTPORT_PROJECTS", "/workspace/projects")
PORT = int(os.environ.get("AGENTPORT_PROJECTS_PORT", "8095"))
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{0,39}$")
MAX_BODY = 1024 * 1024
MAX_UPLOAD = 1024 * 1024 * 1024
CLONE_TIMEOUT = 600
DEFAULT_PROJECT_SLUG = "agentport"
DEFAULT_PROJECT_URL = "https://github.com/katrov/agentport.git"
DEFAULT_PROJECT_BRANCH = "main"

AGENTS_TEMPLATE = """# {name}

Правила проекта для агентов.

## Контекст
{name} — проект в agentport (каталог `projects/{slug}`).

## Правила
- Меняй только файлы этого проекта.
- Перед крупными изменениями — план и согласование.
- Секреты — в `.env.project`, не в git.
"""


class ProjectError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def safe_slug(value):
    value = (value or "").strip().lower()
    if not SLUG_RE.fullmatch(value):
        raise ProjectError("slug: только a-z, 0-9, точка и дефис, до 40 символов", 400)
    return value


def project_meta(slug):
    path = os.path.join(PROJECTS_DIR, slug)
    meta = {"slug": slug, "name": slug, "path": path, "rules": [], "git": False,
            "remote": "", "updated": 0}
    try:
        meta["updated"] = int(os.path.getmtime(path))
    except OSError:
        pass
    for rule in ("AGENTS.md", "CLAUDE.md", "RULES.md"):
        if os.path.isfile(os.path.join(path, rule)):
            meta["rules"].append(rule)
    if os.path.isdir(os.path.join(path, ".git")):
        meta["git"] = True
        try:
            res = subprocess.run(["git", "-C", path, "remote", "get-url", "origin"],
                                 capture_output=True, text=True, timeout=5)
            if res.returncode == 0:
                meta["remote"] = res.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    return meta


def list_projects():
    try:
        os.makedirs(PROJECTS_DIR, exist_ok=True)
        items = os.listdir(PROJECTS_DIR)
    except OSError:
        return []
    return [project_meta(name) for name in sorted(items)
            if SLUG_RE.fullmatch(name) and os.path.isdir(os.path.join(PROJECTS_DIR, name))]


def write_rules(path, slug, name):
    agents = os.path.join(path, "AGENTS.md")
    if not os.path.isfile(agents):
        with open(agents, "w", encoding="utf-8") as fh:
            fh.write(AGENTS_TEMPLATE.format(name=name or slug, slug=slug))
    claude = os.path.join(path, "CLAUDE.md")
    if not os.path.isfile(claude):
        with open(claude, "w", encoding="utf-8") as fh:
            fh.write("@AGENTS.md\n")


def create_project(slug, name="", init_git=False):
    slug = safe_slug(slug)
    path = os.path.join(PROJECTS_DIR, slug)
    if os.path.exists(path):
        raise ProjectError("проект уже существует", 409)
    os.makedirs(path)
    write_rules(path, slug, name)
    if init_git:
        try:
            subprocess.run(["git", "-C", path, "init", "-q"], check=False,
                           capture_output=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            pass
    return project_meta(slug)


def clone_project(url, slug, branch=""):
    url = (url or "").strip()
    if not re.match(r"^(https?://|git@|ssh://)", url):
        raise ProjectError("URL должен быть https://, git@ или ssh://", 400)
    if not slug:
        slug = url.rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1]
        slug = re.sub(r"\.git$", "", slug)
    slug = safe_slug(slug)
    path = os.path.join(PROJECTS_DIR, slug)
    if os.path.exists(path):
        raise ProjectError("проект уже существует", 409)
    cmd = ["git", "clone"]
    if branch:
        if not re.fullmatch(r"[A-Za-z0-9._/-]{1,120}", branch):
            raise ProjectError("некорректная ветка", 400)
        cmd += ["--branch", branch]
    cmd += ["--", url, path]
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    if not env.get("GIT_SSH_COMMAND"):
        env["GIT_SSH_COMMAND"] = (
            "ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=15"
        )
    try:
        res = subprocess.run(cmd, capture_output=True, text=True,
                             timeout=CLONE_TIMEOUT, env=env, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        shutil.rmtree(path, ignore_errors=True)
        raise ProjectError("clone timeout", 504) from None
    if res.returncode != 0:
        shutil.rmtree(path, ignore_errors=True)
        detail = (res.stderr or res.stdout or "git clone failed").strip()[-600:]
        if "Permission denied (publickey)" in detail:
            detail += ("\nSSH-ключ не принят: добавь публичный ключ из раздела "
                       "«Git и SSH» в аккаунт GitHub/GitLab.")
        elif any(text in detail.lower() for text in (
                "connection timed out", "connection refused",
                "could not resolve hostname", "network is unreachable",
                "host key verification failed")):
            detail += ("\nНе удалось подключиться к git-хосту из контейнера. "
                       "Проверь, что хост доступен из shell (VPN на хосте может "
                       "не пробрасываться в Docker Desktop), и SSH-порт из "
                       "GitLab — он не всегда 22.")
        raise ProjectError(detail, 400)
    write_rules(path, slug, slug)
    return project_meta(slug)


def ensure_default_project():
    """Создаёт projects/agentport из main, если проекта ещё нет.

    Существующий проект не трогаем: это может быть рабочая копия
    пользователя. Запускается в фоне при старте projects API.
    """
    path = os.path.join(PROJECTS_DIR, DEFAULT_PROJECT_SLUG)
    if os.path.exists(path):
        return False
    url = (os.environ.get("AGENTPORT_DEFAULT_PROJECT_URL")
           or DEFAULT_PROJECT_URL).strip()
    branch = (os.environ.get("AGENTPORT_DEFAULT_PROJECT_BRANCH")
              or DEFAULT_PROJECT_BRANCH).strip()
    try:
        clone_project(url, DEFAULT_PROJECT_SLUG, branch=branch)
    except ProjectError as exc:
        print(f"default project: {exc.message}", flush=True)
        return False
    except Exception as exc:  # noqa: BLE001
        print(f"default project: {exc}", flush=True)
        return False
    return True


def delete_project(slug):
    slug = safe_slug(slug)
    path = os.path.join(PROJECTS_DIR, slug)
    if not os.path.isdir(path):
        raise ProjectError("проект не найден", 404)
    shutil.rmtree(path)


def upload_project(slug, zip_path):
    """Распаковывает zip-архив в projects/<slug>, защищаясь от path traversal."""
    slug = safe_slug(slug)
    path = os.path.join(PROJECTS_DIR, slug)
    if os.path.exists(path):
        raise ProjectError("проект уже существует", 409)
    try:
        archive = zipfile.ZipFile(zip_path)
    except (zipfile.BadZipFile, OSError):
        raise ProjectError("некорректный zip-архив", 400) from None

    def norm(name):
        name = name.replace("\\", "/")
        while name.startswith("./"):
            name = name[2:]
        return name

    files = []
    single_root = True
    root_name = None
    for info in archive.infolist():
        if info.is_dir() or norm(info.filename).endswith("/"):
            continue
        if (info.external_attr >> 16) & 0o170000 == 0o120000:
            continue  # симлинки не распаковываем
        name = norm(info.filename)
        parts = name.split("/")
        if ".." in parts:
            archive.close()
            raise ProjectError("архив содержит недопустимые пути", 400)
        if len(parts) == 1:
            single_root = False
        elif root_name is None:
            root_name = parts[0]
        elif parts[0] != root_name:
            single_root = False
        files.append(info)
    if not files:
        archive.close()
        raise ProjectError("архив пуст", 400)
    strip = (root_name + "/") if (single_root and root_name) else ""

    dest_root = os.path.realpath(path)
    os.makedirs(path, exist_ok=True)
    try:
        for info in files:
            name = norm(info.filename)
            if strip:
                if not name.startswith(strip):
                    continue
                name = name[len(strip):]
            if not name:
                continue
            target = os.path.realpath(os.path.join(path, name))
            if target != dest_root and not target.startswith(dest_root + os.sep):
                raise ProjectError("архив содержит недопустимые пути", 400)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with archive.open(info) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
    except Exception:
        archive.close()
        shutil.rmtree(path, ignore_errors=True)
        raise
    archive.close()
    write_rules(path, slug, slug)
    return project_meta(slug)


def rel_path(value):
    value = (value or "").replace("\\", "/")
    if not value or value.startswith("/") or "\x00" in value:
        raise ProjectError("некорректный путь", 400)
    parts = [p for p in value.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        raise ProjectError("некорректный путь", 400)
    return "/".join(parts)


def write_project_file(slug, rel, source, length):
    """Записывает один файл папки в projects/<slug>/<rel> (streaming)."""
    slug = safe_slug(slug)
    rel = rel_path(rel)
    path = os.path.join(PROJECTS_DIR, slug)
    if os.path.exists(path) and not os.path.isdir(path):
        raise ProjectError("проект уже существует", 409)
    dest_root = os.path.realpath(path)
    os.makedirs(path, exist_ok=True)
    target = os.path.realpath(os.path.join(path, rel))
    if target != dest_root and not target.startswith(dest_root + os.sep):
        raise ProjectError("некорректный путь", 400)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(target), prefix=".upload-")
    try:
        with os.fdopen(fd, "wb") as dst:
            shutil.copyfileobj(source, dst, length)
        os.replace(tmp, target)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return target


def finish_upload(slug):
    slug = safe_slug(slug)
    path = os.path.join(PROJECTS_DIR, slug)
    if not os.path.isdir(path):
        raise ProjectError("проект не найден", 404)
    write_rules(path, slug, slug)
    return project_meta(slug)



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
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self):
        try:
            length = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError:
            return {}
        if length <= 0 or length > MAX_BODY:
            return {}
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def do_GET(self):  # noqa: N802
        if not self._rate():
            return
        if urlparse(self.path).path == "/healthz":
            self._send({"ok": True})
        elif urlparse(self.path).path in ("/api/projects", "/api/projects/"):
            self._send({"ok": True, "root": PROJECTS_DIR, "projects": list_projects()})
        else:
            self.send_error(404)

    def do_POST(self):  # noqa: N802
        if not self._rate():
            return
        if not self._csrf():
            return
        parsed = urlparse(self.path)
        if parsed.path == "/api/projects/upload-finish":
            slug = (parse_qs(parsed.query).get("slug") or [""])[0]
            try:
                project = finish_upload(slug)
            except ProjectError as exc:
                self._send({"ok": False, "error": exc.message}, exc.status)
                return
            self._audit("project.upload", "slug=" + slug)
            self._send({"ok": True, "project": project})
            return
        if parsed.path not in ("/api/projects", "/api/projects/"):
            self.send_error(404)
            return
        body = self._json()
        mode = body.get("mode") or "empty"
        try:
            if mode == "clone":
                project = clone_project(body.get("url", ""), body.get("slug", ""),
                                        body.get("branch", ""))
            elif mode == "empty":
                project = create_project(body.get("slug", ""), body.get("name", ""),
                                         bool(body.get("init_git")))
            else:
                raise ProjectError("unknown mode", 400)
        except ProjectError as exc:
            self._send({"ok": False, "error": exc.message}, exc.status)
            return
        except Exception as exc:  # noqa: BLE001
            self._send({"ok": False, "error": str(exc)}, 500)
            return
        self._audit("project.create" if mode == "empty" else "project.clone", "slug=" + str(project.get("slug")))
        self._send({"ok": True, "project": project})

    def do_PUT(self):  # noqa: N802
        if not self._csrf():
            return
        parsed = urlparse(self.path)
        q = parse_qs(parsed.query)
        try:
            length = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError:
            length = 0
        if parsed.path == "/api/projects/upload-file":
            slug = (q.get("slug") or [""])[0]
            rel = (q.get("path") or [""])[0]
            if length <= 0:
                self._send({"ok": False, "error": "пустое тело"}, 411)
                return
            if length > MAX_UPLOAD:
                self._send({"ok": False, "error": "файл слишком большой"}, 413)
                return
            try:
                write_project_file(slug, rel, self.rfile, length)
            except ProjectError as exc:
                self._send({"ok": False, "error": exc.message}, exc.status)
                return
            except Exception as exc:  # noqa: BLE001
                self._send({"ok": False, "error": str(exc)}, 500)
                return
            self._send({"ok": True, "slug": slug, "path": rel, "size": length})
            return
        if not self._rate():
            return
        if parsed.path != "/api/projects/upload":
            self.send_error(404)
            return
        slug = (q.get("slug") or [""])[0]
        if length <= 0:
            self._send({"ok": False, "error": "пустое тело"}, 411)
            return
        if length > MAX_UPLOAD:
            self._send({"ok": False, "error": "архив слишком большой"}, 413)
            return
        tmp_path = None
        try:
            fd, tmp_path = tempfile.mkstemp(prefix="agentport-upload-", suffix=".zip")
            with os.fdopen(fd, "wb") as tmp:
                shutil.copyfileobj(self.rfile, tmp, length)
            project = upload_project(slug, tmp_path)
        except ProjectError as exc:
            self._send({"ok": False, "error": exc.message}, exc.status)
            return
        except Exception as exc:  # noqa: BLE001
            self._send({"ok": False, "error": str(exc)}, 500)
            return
        finally:
            if tmp_path:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
        self._audit("project.upload", "slug=" + slug)
        self._send({"ok": True, "project": project})

    def do_DELETE(self):  # noqa: N802
        if not self._rate():
            return
        if not self._csrf():
            return
        q = parse_qs(urlparse(self.path).query)
        try:
            delete_project((q.get("slug") or [""])[0])
        except ProjectError as exc:
            self._send({"ok": False, "error": exc.message}, exc.status)
            return
        self._send({"ok": True})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    threading.Thread(target=ensure_default_project, daemon=True).start()
    print(f"projects api on :{PORT}, root={PROJECTS_DIR}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
