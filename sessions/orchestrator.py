#!/usr/bin/env python3
"""
Оркестратор AgentPort: команды, задачи, worktree-изоляция и интеграция.

Живёт в том же контейнере, что и sessions (shell), поэтому имеет доступ
к tmux, git, /workspace и agenthome. HTTP-доступ идёт через Caddy + Authelia.

Состояние хранится в SQLite; worktree — обычные git worktree в /workspace/work.
"""
import fnmatch
import json
import os
import re
import secrets
import sqlite3
import subprocess
import threading
import time

PROJECTS_DIR = os.environ.get("AGENTPORT_PROJECTS", "/workspace/projects")
WORK_ROOT = os.environ.get("AGENTPORT_WORK_ROOT", "/workspace/work")
DB_PATH = os.environ.get("AGENTPORT_TEAMS_DB", "/root/.agentport/teams.db")
MANIFEST_NAME = "agentport.json"
INTEGRATION_DIR = "__integration__"
PORT_BASE = 42000
PORT_STRIDE = 100

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,39}$")
REPO_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
SESSION_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")

TASK_ACTIVE = {"queued", "claimed", "working", "integrating"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS teams (
  id TEXT PRIMARY KEY,
  slug TEXT UNIQUE,
  project TEXT NOT NULL,
  projects TEXT DEFAULT '[]',
  goal TEXT DEFAULT '',
  lead_session TEXT DEFAULT '',
  lead_tool TEXT DEFAULT '',
  lead_model TEXT DEFAULT '',
  auto_integrate INTEGER DEFAULT 0,
  created_at INTEGER, updated_at INTEGER
);
CREATE TABLE IF NOT EXISTS tasks (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  id TEXT UNIQUE,
  team_id TEXT NOT NULL,
  project TEXT NOT NULL,
  title TEXT NOT NULL,
  brief TEXT DEFAULT '',
  repos TEXT DEFAULT '[]',
  write_scopes TEXT DEFAULT '[]',
  status TEXT DEFAULT 'queued',
  owner_session TEXT DEFAULT '',
  tool TEXT DEFAULT '',
  model TEXT DEFAULT '',
  base_commits TEXT DEFAULT '{}',
  result TEXT DEFAULT '',
  created_at INTEGER, updated_at INTEGER, finished_at INTEGER
);
CREATE TABLE IF NOT EXISTS worktrees (
  task_id TEXT NOT NULL,
  repo_id TEXT NOT NULL,
  path TEXT NOT NULL,
  branch TEXT NOT NULL,
  base_sha TEXT DEFAULT '',
  PRIMARY KEY (task_id, repo_id)
);
CREATE TABLE IF NOT EXISTS repos (
  id TEXT PRIMARY KEY,
  project TEXT NOT NULL,
  dir TEXT NOT NULL,
  branch TEXT DEFAULT 'main'
);
CREATE TABLE IF NOT EXISTS integration_queue (
  task_id TEXT PRIMARY KEY,
  status TEXT DEFAULT 'queued',
  attempt INTEGER DEFAULT 0,
  log TEXT DEFAULT '',
  updated_at INTEGER
);
"""

_LOCK = threading.Lock()
_STOP = threading.Event()
_WORKER = None


def _now():
    return int(time.time())


def _new_id(prefix):
    return prefix + secrets.token_hex(4)


def db():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=10000")
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


def _rows(conn, sql, args=()):
    return [dict(r) for r in conn.execute(sql, args).fetchall()]


def _one(conn, sql, args=()):
    row = conn.execute(sql, args).fetchone()
    return dict(row) if row else None


def _git(repo_dir, *args):
    """Запускает git в каталоге репозитория; возвращает CompletedProcess."""
    return subprocess.run(
        ["git", "-C", repo_dir, *args],
        capture_output=True, text=True, timeout=120,
    )


def _slug(value):
    value = (value or "").strip().lower()
    if not SLUG_RE.fullmatch(value):
        raise ValueError("bad slug")
    return value


def _repo_id(value):
    value = (value or "").strip().lower()
    if not REPO_ID_RE.fullmatch(value):
        raise ValueError("bad repo id")
    return value


def _project_list(value):
    """Принимает строку через запятую или список; возвращает уникальные slug."""
    if isinstance(value, str):
        value = [part.strip() for part in value.split(",")]
    if not isinstance(value, (list, tuple)):
        raise ValueError("bad projects")
    out = []
    for item in value:
        item = (item or "").strip()
        if not item:
            continue
        item = _slug(item)
        if item not in out:
            out.append(item)
    if not out:
        raise ValueError("projects required")
    return out


def _migrate(conn):
    """Доводит старую схему до мульти-проектной (idempotent)."""
    cols = {row[1] for row in conn.execute("PRAGMA table_info(teams)")}
    if "projects" not in cols:
        conn.execute("ALTER TABLE teams ADD COLUMN projects TEXT DEFAULT '[]'")
    if "lead_model" not in cols:
        conn.execute("ALTER TABLE teams ADD COLUMN lead_model TEXT DEFAULT ''")
    task_cols = {row[1] for row in conn.execute("PRAGMA table_info(tasks)")}
    if "tool" not in task_cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN tool TEXT DEFAULT ''")
    if "model" not in task_cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN model TEXT DEFAULT ''")
    for row in conn.execute("SELECT id, project, projects FROM teams").fetchall():
        try:
            projects = json.loads(row["projects"] or "[]")
        except ValueError:
            projects = []
        if not projects and row["project"]:
            conn.execute(
                "UPDATE teams SET projects=? WHERE id=?",
                (json.dumps([row["project"]]), row["id"]),
            )
    # Старые локальные id репозиториев/воркстри превращаем в ключи project/repo.
    conn.execute("UPDATE repos SET id = project || '/' || id WHERE id NOT LIKE '%/%'")
    conn.execute(
        "UPDATE worktrees SET repo_id = ("
        "SELECT project || '/' || worktrees.repo_id FROM tasks WHERE tasks.id = worktrees.task_id"
        ") WHERE repo_id NOT LIKE '%/%'"
    )
    conn.commit()


# --- manifest / repos -----------------------------------------------------

def project_manifest(project):
    """Возвращает список репозиториев проекта; без манифеста — сам каталог."""
    project = _slug(project)
    root = os.path.join(PROJECTS_DIR, project)
    manifest = None
    path = os.path.join(root, MANIFEST_NAME)
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as fh:
                manifest = json.load(fh)
        except (OSError, ValueError):
            manifest = None
    repos = []
    if manifest and isinstance(manifest.get("repos"), list):
        for item in manifest["repos"]:
            if not isinstance(item, dict):
                continue
            repo_id = _repo_id(item.get("id") or "")
            directory = (item.get("dir") or "").strip() or "."
            branch = (item.get("branch") or "main").strip()
            repos.append({
                "id": repo_id,
                "dir": directory,
                "branch": branch,
                "path": os.path.join(root, directory),
            })
    elif os.path.isdir(os.path.join(root, ".git")):
        repos.append({
            "id": project,
            "dir": ".",
            "branch": "main",
            "path": root,
        })
    validate = ""
    if manifest and isinstance(manifest, dict):
        validate = (manifest.get("validate") or "").strip()
    return repos, validate


def sync_repos(project):
    repos, _validate = project_manifest(project)
    project = _slug(project)
    conn = db()
    try:
        conn.execute("DELETE FROM repos WHERE project=?", (project,))
        out = []
        for repo in repos:
            key = f"{project}/{repo['id']}"
            conn.execute(
                "INSERT INTO repos (id, project, dir, branch) VALUES (?,?,?,?)",
                (key, project, repo["dir"], repo["branch"]),
            )
            out.append(dict(repo, id=key, project=project, local=repo["id"]))
        conn.commit()
    finally:
        conn.close()
    return out


# --- teams -----------------------------------------------------------------

def _team_view(row):
    if not row:
        return row
    try:
        projects = json.loads(row.get("projects") or "[]")
    except ValueError:
        projects = []
    if not projects and row.get("project"):
        projects = [row["project"]]
    row["projects"] = projects
    if projects:
        row["project"] = projects[0]
    return row


def list_teams():
    conn = db()
    try:
        return [_team_view(r) for r in _rows(conn, "SELECT * FROM teams ORDER BY updated_at DESC")]
    finally:
        conn.close()


def get_team(team_id):
    conn = db()
    try:
        return _team_view(_one(conn, "SELECT * FROM teams WHERE id=?", (team_id,)))
    finally:
        conn.close()


def create_team(slug, projects, goal="", lead_session="", lead_tool="", lead_model=""):
    slug = _slug(slug)
    projects = _project_list(projects)
    for project in projects:
        if not os.path.isdir(os.path.join(PROJECTS_DIR, project)):
            raise ValueError(f"project not found: {project}")
    if lead_session and not SESSION_RE.fullmatch(lead_session):
        raise ValueError("bad session")
    now = _now()
    team_id = _new_id("tm-")
    conn = db()
    try:
        if _one(conn, "SELECT id FROM teams WHERE slug=?", (slug,)):
            raise ValueError("team exists")
        conn.execute(
            "INSERT INTO teams (id,slug,project,projects,goal,lead_session,lead_tool,lead_model,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (team_id, slug, projects[0], json.dumps(projects), goal, lead_session,
             lead_tool, lead_model, now, now),
        )
        conn.commit()
    finally:
        conn.close()
    for project in projects:
        sync_repos(project)
    return get_team(team_id)


def set_lead(team_id, session, tool="", model=""):
    if session and not SESSION_RE.fullmatch(session):
        raise ValueError("bad session")
    conn = db()
    try:
        team = _one(conn, "SELECT * FROM teams WHERE id=?", (team_id,))
        if not team:
            raise KeyError("team not found")
        conn.execute(
            "UPDATE teams SET lead_session=?, lead_tool=?, lead_model=?, updated_at=? WHERE id=?",
            (session, tool, model, _now(), team_id),
        )
        conn.commit()
    finally:
        conn.close()
    return get_team(team_id)


def update_team(team_id, slug=None, projects=None, goal=None):
    team = get_team(team_id)
    if not team:
        raise KeyError("team not found")
    sets, args = [], []
    new_projects = None
    if slug is not None:
        slug = _slug(slug)
        conn = db()
        try:
            other = _one(conn, "SELECT id FROM teams WHERE slug=? AND id!=?", (slug, team_id))
        finally:
            conn.close()
        if other:
            raise ValueError("team exists")
        sets.append("slug=?")
        args.append(slug)
    if projects is not None:
        new_projects = _project_list(projects)
        for project in new_projects:
            if not os.path.isdir(os.path.join(PROJECTS_DIR, project)):
                raise ValueError(f"project not found: {project}")
        sets.extend(["project=?", "projects=?"])
        args.extend([new_projects[0], json.dumps(new_projects)])
    if goal is not None:
        sets.append("goal=?")
        args.append(str(goal))
    if not sets:
        return team
    sets.append("updated_at=?")
    args.append(_now())
    args.append(team_id)
    conn = db()
    try:
        conn.execute("UPDATE teams SET " + ", ".join(sets) + " WHERE id=?", args)
        conn.commit()
    finally:
        conn.close()
    if new_projects is not None:
        for project in new_projects:
            sync_repos(project)
    return get_team(team_id)


# --- tasks -----------------------------------------------------------------

def list_tasks(team_id=None, status=None):
    conn = db()
    try:
        sql = "SELECT * FROM tasks"
        where, args = [], []
        if team_id:
            where.append("team_id=?")
            args.append(team_id)
        if status:
            where.append("status=?")
            args.append(status)
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY seq ASC"
        return _rows(conn, sql, args)
    finally:
        conn.close()


def get_task(task_id):
    conn = db()
    try:
        return _one(conn, "SELECT * FROM tasks WHERE id=?", (task_id,))
    finally:
        conn.close()


def _task_repo_keys(task):
    """Ключи репозиториев задачи; старые локальные id дополняем проектом."""
    repos = json.loads(task.get("repos") or "[]")
    project = task.get("project") or ""
    out = []
    for item in repos:
        item = str(item)
        if "/" not in item and project:
            item = f"{project}/{item}"
        if item not in out:
            out.append(item)
    return out


def _normalize_scope(scope, project=""):
    scope = str(scope)
    repo_part, sep, glob = scope.partition(":")
    if not sep:
        glob = "*"
    if "/" not in repo_part and project:
        repo_part = f"{project}/{repo_part}"
    return f"{repo_part}:{glob}"


def create_task(team_id, title, brief="", repos=None, write_scopes=None):
    team = get_team(team_id)
    if not team:
        raise KeyError("team not found")
    if not title or len(title) > 200:
        raise ValueError("bad title")
    projects = team["projects"]
    all_repos = []
    for project in projects:
        all_repos.extend(sync_repos(project))
    by_id = {r["id"]: r for r in all_repos}

    def resolve(entry):
        entry = str(entry).strip()
        if entry in by_id:
            return entry
        if "/" not in entry:
            matches = [key for key in by_id if key.split("/", 1)[1] == entry]
            if len(matches) == 1:
                return matches[0]
        raise ValueError(f"unknown repo {entry}")

    selected = [resolve(r) for r in repos] if repos else list(by_id.keys())
    raw_scopes = [str(s).strip() for s in (write_scopes or []) if str(s).strip()]
    scopes = []
    for raw in raw_scopes:
        repo_part, sep, glob = raw.partition(":")
        key = resolve(repo_part)
        scopes.append(f"{key}:{glob if sep else '*'}")
    now = _now()
    task_id = _new_id("tk-")
    conn = db()
    try:
        conn.execute(
            "INSERT INTO tasks (id,team_id,project,title,brief,repos,write_scopes,status,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (task_id, team_id, projects[0], title, brief, json.dumps(selected),
             json.dumps(scopes), "queued", now, now),
        )
        conn.commit()
        task = _one(conn, "SELECT * FROM tasks WHERE id=?", (task_id,))
    finally:
        conn.close()
    return task


def _workspace_dir(task):
    return os.path.join(WORK_ROOT, task["project"], task["team_id"], task["id"])


def _task_env(task):
    keys = _task_repo_keys(task)
    projects = sorted({key.split("/", 1)[0] for key in keys})
    return {
        "AGENTPORT_TASK_ID": task["id"],
        "AGENTPORT_TEAM_ID": task["team_id"],
        "AGENTPORT_PROJECT": task["project"],
        "AGENTPORT_TASK_TOOL": task.get("tool") or "",
        "AGENTPORT_TASK_MODEL": task.get("model") or "",
        "AGENTPORT_PROJECTS": json.dumps(projects),
        "AGENTPORT_PORT_BASE": str(PORT_BASE + int(task["seq"]) * PORT_STRIDE),
        "AGENTPORT_TEST_DB": f"agentport_{task['id'].replace('-', '_')}",
        "AGENTPORT_COMPOSE_PROJECT": "ap-" + task["id"],
        "AGENTPORT_TMPDIR": os.path.join(_workspace_dir(task), ".tmp"),
        "AGENTPORT_REPOS": json.dumps(keys),
    }


def _create_worktrees(task):
    keys = _task_repo_keys(task)
    projects = sorted({key.split("/", 1)[0] for key in keys})
    repo_rows = []
    for project in projects:
        repo_rows.extend(sync_repos(project))
    by_id = {r["id"]: r for r in repo_rows}
    base_commits = json.loads(task["base_commits"] or "{}")
    workspace = _workspace_dir(task)
    os.makedirs(workspace, exist_ok=True)
    os.makedirs(os.path.join(workspace, ".tmp"), exist_ok=True)
    conn = db()
    created = []
    try:
        for key in keys:
            repo = by_id.get(key)
            if not repo:
                continue
            project = key.split("/", 1)[0]
            local = key.split("/", 1)[1]
            branch = f"ap/{task['id']}/{project}/{local}"
            target = os.path.join(workspace, project, local)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            base = base_commits.get(key) or repo["branch"]
            res = _git(repo["path"], "worktree", "add", target, "-b", branch, base)
            if res.returncode != 0:
                raise RuntimeError((res.stderr or res.stdout or "worktree add failed").strip()[-400:])
            head = _git(repo["path"], "rev-parse", base)
            sha = head.stdout.strip() if head.returncode == 0 else ""
            conn.execute(
                "INSERT INTO worktrees (task_id, repo_id, path, branch, base_sha) VALUES (?,?,?,?,?)",
                (task["id"], key, target, branch, sha),
            )
            created.append((key, target))
        conn.commit()
    finally:
        conn.close()
    # env.json + TASK.md + RESULT.md
    with open(os.path.join(workspace, "env.json"), "w", encoding="utf-8") as fh:
        json.dump(_task_env(task), fh, indent=2)
    with open(os.path.join(workspace, "TASK.md"), "w", encoding="utf-8") as fh:
        fh.write(f"# {task['title']}\n\n{task['brief']}\n")
    with open(os.path.join(workspace, "RESULT.md"), "w", encoding="utf-8") as fh:
        fh.write("# Результат\n\n")
    return workspace, created


def assign_task(task_id, session="", tool="", model=""):
    if session and not SESSION_RE.fullmatch(session):
        raise ValueError("bad session")
    conn = db()
    try:
        task = _one(conn, "SELECT * FROM tasks WHERE id=?", (task_id,))
        if not task:
            raise KeyError("task not found")
        if task["status"] not in ("queued", "claimed"):
            raise ValueError(f"task is {task['status']}")
        if _scope_conflict(task, exclude=None):
            raise ValueError("scope conflict")
        task["tool"] = tool
        task["model"] = model
        workspace, _created = _create_worktrees(task)
        conn.execute(
            "UPDATE tasks SET status='working', owner_session=?, tool=?, model=?, updated_at=? WHERE id=?",
            (session, tool, model, _now(), task_id),
        )
        conn.commit()
        task = _one(conn, "SELECT * FROM tasks WHERE id=?", (task_id,))
    finally:
        conn.close()
    return task, workspace, _task_env(task)


def complete_task(task_id, status="done", summary=""):
    if status not in ("done", "failed"):
        raise ValueError("bad status")
    conn = db()
    try:
        task = _one(conn, "SELECT * FROM tasks WHERE id=?", (task_id,))
        if not task:
            raise KeyError("task not found")
        workspace = _workspace_dir(task)
        result_path = os.path.join(workspace, "RESULT.md")
        if os.path.isfile(result_path) and not summary:
            with open(result_path, encoding="utf-8") as fh:
                summary = fh.read().strip()
        conn.execute(
            "UPDATE tasks SET status=?, result=?, finished_at=?, updated_at=? WHERE id=?",
            (status, summary, _now(), _now(), task_id),
        )
        conn.commit()
    finally:
        conn.close()
    return get_task(task_id)


def reopen_task(task_id):
    return _set_task_status(task_id, "queued")


def cancel_task(task_id):
    _remove_worktrees(task_id)
    return _set_task_status(task_id, "cancelled")


def _set_task_status(task_id, status):
    conn = db()
    try:
        conn.execute("UPDATE tasks SET status=?, updated_at=? WHERE id=?", (status, _now(), task_id))
        conn.commit()
        return _one(conn, "SELECT * FROM tasks WHERE id=?", (task_id,))
    finally:
        conn.close()


# --- scopes / locks --------------------------------------------------------

def _scope_conflict(task, exclude=None):
    """Возвращает список id активных задач с пересекающимися write_scopes."""
    conn = db()
    try:
        candidates = _rows(
            conn,
            "SELECT id, project, repos, write_scopes FROM tasks WHERE status IN (?,?,?) AND id != ?",
            ("claimed", "working", "integrating", task["id"]),
        )
    finally:
        conn.close()
    my_repos = set(_task_repo_keys(task))
    my_scopes = [_normalize_scope(s, task.get("project", ""))
                 for s in json.loads(task["write_scopes"] or "[]") if s]
    conflicts = []
    for other in candidates:
        other_repos = set(_task_repo_keys(other))
        if my_repos.isdisjoint(other_repos):
            continue
        other_scopes = [_normalize_scope(s, other.get("project", ""))
                        for s in json.loads(other["write_scopes"] or "[]") if s]
        # Пустые scope трактуем как «весь репозиторий».
        if not my_scopes or not other_scopes:
            if my_repos & other_repos:
                conflicts.append(other["id"])
                continue
        for mine in my_scopes:
            for theirs in other_scopes:
                if _scope_overlap(mine, theirs):
                    conflicts.append(other["id"])
                    break
            else:
                continue
            break
    return conflicts


def _scope_overlap(a, b):
    repo_a, _, glob_a = a.partition(":")
    repo_b, _, glob_b = b.partition(":")
    if repo_a != repo_b:
        return False
    ga, gb = (glob_a or "*"), (glob_b or "*")
    return fnmatch.fnmatchcase(ga, gb) or fnmatch.fnmatchcase(gb, ga)


# --- integration ------------------------------------------------------------

def enqueue(task_id):
    conn = db()
    try:
        task = _one(conn, "SELECT * FROM tasks WHERE id=?", (task_id,))
        if not task:
            raise KeyError("task not found")
        if task["status"] != "done":
            raise ValueError("task must be done before integration")
        conn.execute(
            "INSERT INTO integration_queue (task_id, status, updated_at) VALUES (?,?,?) "
            "ON CONFLICT(task_id) DO UPDATE SET status='queued', updated_at=excluded.updated_at",
            (task_id, "queued", _now()),
        )
        conn.execute("UPDATE tasks SET status='integrating', updated_at=? WHERE id=?", (_now(), task_id))
        conn.commit()
    finally:
        conn.close()
    _ensure_worker()


def integration_queue():
    conn = db()
    try:
        return _rows(conn, "SELECT * FROM integration_queue ORDER BY updated_at ASC")
    finally:
        conn.close()


def _integration_worktree(repo):
    project = repo["project"]
    local = repo["id"].split("/", 1)[-1]
    path = os.path.join(WORK_ROOT, project, INTEGRATION_DIR, local)
    branch = f"agentport/integration/{project}/{local}"
    if not os.path.isdir(os.path.join(path, ".git")):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        res = _git(repo["path"], "worktree", "add", path, "-b", branch, repo["branch"])
        if res.returncode != 0:
            # Ветка уже существует — пересоздаём worktree из неё.
            res = _git(repo["path"], "worktree", "add", path, branch)
            if res.returncode != 0:
                raise RuntimeError((res.stderr or res.stdout or "integration worktree failed").strip()[-400:])
    return path, branch


def _run_integration(task_id):
    conn = db()
    task = _one(conn, "SELECT * FROM tasks WHERE id=?", (task_id,))
    conn.close()
    if not task:
        return
    keys = _task_repo_keys(task)
    projects = sorted({key.split("/", 1)[0] for key in keys})
    all_repos, validators = [], {}
    for project in projects:
        all_repos.extend(sync_repos(project))
        validators[project] = project_manifest(project)[1]
    by_id = {r["id"]: r for r in all_repos}
    prev_shas, merged = {}, []
    log_lines = []
    try:
        for key in keys:
            repo = by_id.get(key)
            if not repo:
                continue
            it_path, _branch = _integration_worktree(repo)
            prev = _git(it_path, "rev-parse", "HEAD")
            prev_shas[key] = prev.stdout.strip() if prev.returncode == 0 else ""
            src_branch = f"ap/{task_id}/{repo['project']}/{key.split('/', 1)[1]}"
            res = _git(it_path, "merge", "--no-ff", src_branch, "-m", f"integrate {task_id}")
            if res.returncode != 0:
                _git(it_path, "merge", "--abort")
                log_lines.append(res.stderr or res.stdout or "merge failed")
                _rollback(by_id, merged, prev_shas)
                _finish(task_id, "conflict", "merge conflict:\n" + "\n".join(log_lines))
                return
            merged.append(key)
            log_lines.append(f"merged {key}: {src_branch}")
        for key in keys:
            repo = by_id.get(key)
            if not repo:
                continue
            validate = validators.get(repo["project"]) or ""
            if not validate:
                continue
            it_path, _branch = _integration_worktree(repo)
            res = subprocess.run(
                ["bash", "-lc", validate], cwd=it_path,
                capture_output=True, text=True, timeout=600,
            )
            if res.returncode != 0:
                log_lines.append(res.stdout[-600:] + res.stderr[-600:])
                _rollback(by_id, merged, prev_shas)
                _finish(task_id, "failed", "validation failed:\n" + "\n".join(log_lines))
                return
            log_lines.append(f"validated {key}")
        _finish(task_id, "integrated", "ok\n" + "\n".join(log_lines))
    except Exception as exc:  # noqa: BLE001
        _rollback(by_id, merged, prev_shas)
        _finish(task_id, "failed", f"integration error: {exc}")


def _rollback(by_id, merged, prev_shas):
    for key in reversed(merged):
        repo = by_id.get(key)
        if not repo:
            continue
        it_path, _branch = _integration_worktree(repo)
        if prev_shas.get(key):
            _git(it_path, "reset", "--hard", prev_shas[key])


def _finish(task_id, status, log):
    conn = db()
    try:
        conn.execute(
            "UPDATE integration_queue SET status=?, log=?, updated_at=? WHERE task_id=?",
            (status, log, _now(), task_id),
        )
        conn.execute("UPDATE tasks SET status=?, updated_at=? WHERE id=?", (status, _now(), task_id))
        conn.commit()
    finally:
        conn.close()


def _integration_loop():
    while not _STOP.is_set():
        conn = db()
        try:
            item = _one(conn, "SELECT task_id FROM integration_queue WHERE status='queued' ORDER BY updated_at ASC LIMIT 1")
        finally:
            conn.close()
        if not item:
            _STOP.wait(2)
            continue
        _run_integration(item["task_id"])


def _ensure_worker():
    global _WORKER
    with _LOCK:
        if _WORKER and _WORKER.is_alive():
            return
        _WORKER = threading.Thread(target=_integration_loop, name="integration-worker", daemon=True)
        _WORKER.start()


def _remove_worktrees(task_id):
    conn = db()
    try:
        rows = _rows(conn, "SELECT * FROM worktrees WHERE task_id=?", (task_id,))
        repos = _rows(conn, "SELECT * FROM repos")
    finally:
        conn.close()
    by_id = {r["id"]: r for r in repos}
    for row in rows:
        repo = by_id.get(row["repo_id"])
        if repo:
            repo_path = os.path.join(PROJECTS_DIR, repo["project"], repo["dir"])
            if os.path.isdir(repo_path):
                _git(repo_path, "worktree", "remove", "--force", row["path"])
    conn = db()
    try:
        conn.execute("DELETE FROM worktrees WHERE task_id=?", (task_id,))
        conn.commit()
    finally:
        conn.close()


def workspaces_for_task(task_id):
    conn = db()
    try:
        return _rows(conn, "SELECT * FROM worktrees WHERE task_id=? ORDER BY repo_id", (task_id,))
    finally:
        conn.close()


def worktrees_for_team(team_id):
    conn = db()
    try:
        return _rows(
            conn,
            "SELECT w.*, t.title AS task_title, t.status AS task_status "
            "FROM worktrees w JOIN tasks t ON t.id = w.task_id "
            "WHERE t.team_id = ? ORDER BY w.task_id, w.repo_id",
            (team_id,),
        )
    finally:
        conn.close()


def integration_for_team(team_id):
    conn = db()
    try:
        return _rows(
            conn,
            "SELECT q.*, t.title AS task_title "
            "FROM integration_queue q JOIN tasks t ON t.id = q.task_id "
            "WHERE t.team_id = ? ORDER BY q.updated_at DESC",
            (team_id,),
        )
    finally:
        conn.close()


def repo_worktree(repo_id):
    conn = db()
    try:
        repo = _one(conn, "SELECT * FROM repos WHERE id=?", (repo_id,))
    finally:
        conn.close()
    return repo
