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
import shutil
import sqlite3
import subprocess
import threading
import time
from contextlib import closing, contextmanager

from sessions.dependency_git import prepare_base

PROJECTS_DIR = os.environ.get("AGENTPORT_PROJECTS", "/workspace/projects")
WORK_ROOT = os.environ.get("AGENTPORT_WORK_ROOT", "/workspace/work")
DB_PATH = os.environ.get("AGENTPORT_TEAMS_DB", os.path.expanduser("~/.agentport/teams.db"))
MANIFEST_NAME = "agentport.json"
INTEGRATION_DIR = "__integration__"
PORT_BASE = 42000
PORT_STRIDE = 100
INTEGRATION_MERGE_TIMEOUT = 180
TASK_WORKTREE_RETAIN_SECONDS = 86400
TASK_LEASE_SECONDS = 300
MAX_ATTEMPTS_DEFAULT = 2
MAX_RUN_BUDGET_SECONDS = 604800
RETRY_BACKOFF_BASE = 30
EVENTS_RETENTION_DAYS = 30

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,39}$")
REPO_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
SESSION_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")

TASK_TRANSITIONS = {
    "draft": {"queued", "cancelled"},
    "queued": {"claimed", "cancelled"},
    "claimed": {"working", "failed", "cancelled"},
    "working": {"done", "failed", "cancelled"},
    "done": {"integrating", "queued"},
    "failed": {"integrating", "queued"},
    "conflict": {"integrating", "queued"},
    "cancelled": {"queued"},
}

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
  max_parallel INTEGER DEFAULT 4,
  budget_seconds INTEGER DEFAULT 0,
  run_budget_seconds INTEGER DEFAULT 0,
  require_review INTEGER DEFAULT 0,
  reviewer_role TEXT DEFAULT '',
  max_attempts INTEGER DEFAULT 2,
  webhook_url TEXT DEFAULT '',
  webhook_secret TEXT DEFAULT '',
  test_command TEXT DEFAULT '',
  require_tests INTEGER DEFAULT 0,
  human_review INTEGER DEFAULT 0,
  created_at INTEGER, updated_at INTEGER
);
CREATE TABLE IF NOT EXISTS team_members (
  id TEXT PRIMARY KEY,
  team_id TEXT NOT NULL,
  name TEXT NOT NULL,
  role TEXT DEFAULT '',
  tool TEXT DEFAULT '',
  model TEXT DEFAULT '',
  instructions TEXT DEFAULT '',
  enabled INTEGER DEFAULT 1,
  created_at INTEGER, updated_at INTEGER,
  UNIQUE(team_id, name)
);
CREATE TABLE IF NOT EXISTS team_runs (
  id TEXT PRIMARY KEY,
  team_id TEXT NOT NULL,
  goal TEXT DEFAULT '',
  status TEXT DEFAULT 'running',
  last_event INTEGER DEFAULT 0,
  lead_starts INTEGER DEFAULT 0,
  started_at INTEGER, updated_at INTEGER, finished_at INTEGER
);
CREATE TABLE IF NOT EXISTS orchestration_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  team_id TEXT NOT NULL,
  task_id TEXT DEFAULT '',
  kind TEXT NOT NULL,
  message TEXT NOT NULL,
  created_at INTEGER
);
CREATE TABLE IF NOT EXISTS task_dependencies (
  task_id TEXT NOT NULL,
  depends_on TEXT NOT NULL,
  PRIMARY KEY(task_id, depends_on)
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
  parent_id TEXT DEFAULT '',
  plan INTEGER DEFAULT 0,
  owner_session TEXT DEFAULT '',
  role TEXT DEFAULT '',
  priority INTEGER DEFAULT 2,
  member_id TEXT DEFAULT '',
  progress TEXT DEFAULT '',
  run_id TEXT DEFAULT '',
  retry_at INTEGER DEFAULT 0,
  lease_until INTEGER DEFAULT 0,
  heartbeat_at INTEGER DEFAULT 0,
  execution_log TEXT DEFAULT '',
  tokens_used INTEGER DEFAULT 0,
  cost_micros INTEGER DEFAULT 0,
  attempt INTEGER NOT NULL DEFAULT 0,
  started_at INTEGER DEFAULT 0,
  review_status TEXT DEFAULT 'approved',
  review_result TEXT DEFAULT '',
  reviewed_at INTEGER DEFAULT 0,
  reviewer TEXT DEFAULT '',
  reviewer_id TEXT DEFAULT '',
  reviewer_session TEXT DEFAULT '',
  tool TEXT DEFAULT '',
  model TEXT DEFAULT '',
  base_commits TEXT DEFAULT '{}',
  base_branch TEXT DEFAULT '',
  result_commits TEXT DEFAULT '{}',
  conflicts TEXT DEFAULT '',
  result TEXT DEFAULT '',
  created_at INTEGER, updated_at INTEGER, finished_at INTEGER
);
CREATE TABLE IF NOT EXISTS worktrees (
  task_id TEXT NOT NULL,
  repo_id TEXT NOT NULL,
  path TEXT NOT NULL,
  branch TEXT NOT NULL,
  base_sha TEXT DEFAULT '',
  finished_at INTEGER DEFAULT 0,
  PRIMARY KEY (task_id, repo_id)
);
CREATE TABLE IF NOT EXISTS task_attempts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id TEXT NOT NULL,
  attempt INTEGER NOT NULL,
  status TEXT NOT NULL,
  summary TEXT DEFAULT '',
  stop_reason TEXT DEFAULT '',
  started_at INTEGER DEFAULT 0,
  finished_at INTEGER DEFAULT 0,
  UNIQUE(task_id, attempt)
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

_INDEXES = """
CREATE INDEX IF NOT EXISTS tasks_by_team ON tasks(team_id, status);
CREATE INDEX IF NOT EXISTS events_by_team ON orchestration_events(team_id, id);
CREATE INDEX IF NOT EXISTS dependencies_by_parent ON task_dependencies(depends_on);
CREATE UNIQUE INDEX IF NOT EXISTS active_run ON team_runs(team_id) WHERE finished_at IS NULL;
CREATE TRIGGER IF NOT EXISTS task_created AFTER INSERT ON tasks BEGIN
  INSERT INTO orchestration_events(team_id, task_id, kind, message, created_at)
  VALUES (NEW.team_id, NEW.id, 'created', NEW.title, NEW.created_at);
END;
CREATE TRIGGER IF NOT EXISTS task_status AFTER UPDATE OF status ON tasks WHEN NEW.status != OLD.status BEGIN
  INSERT INTO orchestration_events(team_id, task_id, kind, message, created_at)
  VALUES (NEW.team_id, NEW.id, NEW.status, NEW.title || ' → ' || NEW.status ||
    CASE WHEN NEW.status='claimed' THEN ' · ' || NEW.owner_session
         WHEN NEW.status IN ('done','failed') THEN ' · ' || substr(NEW.result,1,400) ELSE '' END, NEW.updated_at);
END;
"""
_SCHEMA_LOCK = threading.Lock()
_LAUNCHING = set()


_LOCK = threading.Lock()
_STOP = threading.Event()
_WORKER = None
_BACKUP_THREAD = None

# Serializes integration workers with database replacement. A worker may keep
# a task snapshot while doing git operations, so SQLite locks alone are not
# enough to make restore safe.
_ORCHESTRATION_LOCK = threading.RLock()


def _now():
    return int(time.time())


def _new_id(prefix):
    return prefix + secrets.token_hex(4)


def db():
    parent = os.path.dirname(DB_PATH)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=10000")
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version < 1:
        with _SCHEMA_LOCK:
            if conn.execute("PRAGMA user_version").fetchone()[0] < 1:
                conn.executescript(SCHEMA)
                conn.executescript(_INDEXES)
                conn.execute("PRAGMA user_version=6")
                return conn
    if version < 2:
        with _SCHEMA_LOCK:
            if conn.execute("PRAGMA user_version").fetchone()[0] < 2:
                _migrate(conn)
                conn.executescript(_INDEXES)
                conn.execute("PRAGMA user_version=2")
    if version < 3:
        with _SCHEMA_LOCK:
            if conn.execute("PRAGMA user_version").fetchone()[0] < 3:
                _migrate(conn)
                conn.execute("PRAGMA user_version=3")
    if version < 4:
        with _SCHEMA_LOCK:
            if conn.execute("PRAGMA user_version").fetchone()[0] < 4:
                # Новые таблицы (например, task_attempts) появляются в SCHEMA,
                # поэтому перед миграцией добираем отсутствующие таблицы.
                _migrate(conn)
                conn.executescript(SCHEMA)
                conn.executescript(_INDEXES)
                conn.execute("PRAGMA user_version=4")
    if version < 5:
        with _SCHEMA_LOCK:
            if conn.execute("PRAGMA user_version").fetchone()[0] < 5:
                _migrate(conn)
                conn.executescript(SCHEMA)
                conn.executescript(_INDEXES)
                conn.execute("PRAGMA user_version=5")
    if version < 6:
        with _SCHEMA_LOCK:
            if conn.execute("PRAGMA user_version").fetchone()[0] < 6:
                _migrate(conn)
                conn.executescript(SCHEMA)
                conn.executescript(_INDEXES)
                conn.execute("PRAGMA user_version=6")
    return conn


@contextmanager
def _transaction():
    with closing(db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        yield conn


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
    if "max_parallel" not in cols:
        conn.execute("ALTER TABLE teams ADD COLUMN max_parallel INTEGER DEFAULT 4")
    if "projects" not in cols:
        conn.execute("ALTER TABLE teams ADD COLUMN projects TEXT DEFAULT '[]'")
    if "budget_seconds" not in cols:
        conn.execute("ALTER TABLE teams ADD COLUMN budget_seconds INTEGER DEFAULT 0")
    if "run_budget_seconds" not in cols:
        conn.execute("ALTER TABLE teams ADD COLUMN run_budget_seconds INTEGER DEFAULT 0")
    if "reviewer_role" not in cols:
        conn.execute("ALTER TABLE teams ADD COLUMN reviewer_role TEXT DEFAULT ''")
    if "require_review" not in cols:
        conn.execute("ALTER TABLE teams ADD COLUMN require_review INTEGER DEFAULT 0")
    if "max_attempts" not in cols:
        conn.execute("ALTER TABLE teams ADD COLUMN max_attempts INTEGER DEFAULT 2")
    if "lead_model" not in cols:
        conn.execute("ALTER TABLE teams ADD COLUMN lead_model TEXT DEFAULT ''")
    if "webhook_url" not in cols:
        conn.execute("ALTER TABLE teams ADD COLUMN webhook_url TEXT DEFAULT ''")
    if "webhook_secret" not in cols:
        conn.execute("ALTER TABLE teams ADD COLUMN webhook_secret TEXT DEFAULT ''")
    if "test_command" not in cols:
        conn.execute("ALTER TABLE teams ADD COLUMN test_command TEXT DEFAULT ''")
    if "require_tests" not in cols:
        conn.execute("ALTER TABLE teams ADD COLUMN require_tests INTEGER DEFAULT 0")
    if "human_review" not in cols:
        conn.execute("ALTER TABLE teams ADD COLUMN human_review INTEGER DEFAULT 0")
    wt_cols = {row[1] for row in conn.execute("PRAGMA table_info(worktrees)")}
    if "finished_at" not in wt_cols:
        conn.execute("ALTER TABLE worktrees ADD COLUMN finished_at INTEGER DEFAULT 0")
    run_cols = {row[1] for row in conn.execute("PRAGMA table_info(team_runs)")}
    if "last_event" not in run_cols:
        conn.execute("ALTER TABLE team_runs ADD COLUMN last_event INTEGER DEFAULT 0")
    if "lead_starts" not in run_cols:
        conn.execute("ALTER TABLE team_runs ADD COLUMN lead_starts INTEGER DEFAULT 0")
    task_cols = {row[1] for row in conn.execute("PRAGMA table_info(tasks)")}
    for name, spec in (("role", "TEXT DEFAULT ''"), ("priority", "INTEGER DEFAULT 2"),
                       ("member_id", "TEXT DEFAULT ''"), ("progress", "TEXT DEFAULT ''"),
                       ("run_id", "TEXT DEFAULT ''"), ("retry_at", "INTEGER DEFAULT 0"),
                       ("lease_until", "INTEGER DEFAULT 0"), ("heartbeat_at", "INTEGER DEFAULT 0"),
                       ("execution_log", "TEXT DEFAULT ''"), ("tokens_used", "INTEGER DEFAULT 0"),
                       ("cost_micros", "INTEGER DEFAULT 0")):
        if name not in task_cols:
            conn.execute(f"ALTER TABLE tasks ADD COLUMN {name} {spec}")
    if "parent_id" not in task_cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN parent_id TEXT DEFAULT ''")
    if "plan" not in task_cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN plan INTEGER DEFAULT 0")
    if "result_commits" not in task_cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN result_commits TEXT DEFAULT '{}'")
    if "attempt" not in task_cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN attempt INTEGER NOT NULL DEFAULT 0")
    if "tool" not in task_cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN tool TEXT DEFAULT ''")
    if "model" not in task_cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN model TEXT DEFAULT ''")
    if "started_at" not in task_cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN started_at INTEGER DEFAULT 0")
    if "conflicts" not in task_cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN conflicts TEXT DEFAULT ''")
    if "base_branch" not in task_cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN base_branch TEXT DEFAULT ''")
    if "reviewer_id" not in task_cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN reviewer_id TEXT DEFAULT ''")
    if "reviewer_session" not in task_cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN reviewer_session TEXT DEFAULT ''")
    for name, spec in (("review_status", "TEXT DEFAULT 'approved'"),
                       ("review_result", "TEXT DEFAULT ''"),
                       ("reviewed_at", "INTEGER DEFAULT 0"),
                       ("reviewer", "TEXT DEFAULT ''")):
        if name not in task_cols:
            conn.execute(f"ALTER TABLE tasks ADD COLUMN {name} {spec}")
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
        branch = _git(root, "symbolic-ref", "--short", "HEAD")
        default_branch = branch.stdout.strip() if branch.returncode == 0 else ""
        if not default_branch:
            remote_head = _git(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
            default_branch = remote_head.stdout.strip().rsplit("/", 1)[-1] if remote_head.returncode == 0 else ""
        if not default_branch:
            branches = _git(root, "branch", "--format=%(refname:short)")
            default_branch = next((line.strip() for line in branches.stdout.splitlines() if line.strip()), "main")
        repos.append({
            "id": project,
            "dir": ".",
            "branch": default_branch,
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
        _event(conn, team_id, "lead", "Лид: " + (session or tool or "пользователь"))
        conn.commit()
    finally:
        conn.close()
    return get_team(team_id)


def update_team(team_id, slug=None, projects=None, goal=None, max_parallel=None, auto_integrate=None, budget_seconds=None, require_review=None, max_attempts=None, run_budget_seconds=None, reviewer_role=None, webhook_url=None, webhook_secret=None, test_command=None, require_tests=None, human_review=None):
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
    if max_parallel is not None:
        if type(max_parallel) is not int or not 1 <= max_parallel <= 16:
            raise ValueError("max_parallel: 1..16")
        sets.append("max_parallel=?")
        args.append(max_parallel)
    if auto_integrate is not None:
        if not isinstance(auto_integrate, bool):
            raise ValueError("auto_integrate must be boolean")
        sets.append("auto_integrate=?")
        args.append(int(auto_integrate))
    if budget_seconds is not None:
        if type(budget_seconds) is not int or not 0 <= budget_seconds <= 604800:
            raise ValueError("budget_seconds: 0..604800")
        sets.append("budget_seconds=?")
        args.append(budget_seconds)
    if require_review is not None:
        if not isinstance(require_review, bool):
            raise ValueError("require_review must be boolean")
        sets.append("require_review=?")
        args.append(int(require_review))
    if max_attempts is not None:
        if type(max_attempts) is not int or not 1 <= max_attempts <= 8:
            raise ValueError("max_attempts: 1..8")
        sets.append("max_attempts=?")
        args.append(max_attempts)
    if run_budget_seconds is not None:
        if type(run_budget_seconds) is not int or not 0 <= run_budget_seconds <= MAX_RUN_BUDGET_SECONDS:
            raise ValueError("run_budget_seconds: 0..604800")
        sets.append("run_budget_seconds=?")
        args.append(run_budget_seconds)
    if reviewer_role is not None:
        reviewer_role = _text(reviewer_role, "reviewer_role", 80, False)
        sets.append("reviewer_role=?")
        args.append(reviewer_role)
    if webhook_url is not None:
        webhook_url = _text(webhook_url, "webhook_url", 2000, False)
        if webhook_url and not webhook_url.startswith(("http://", "https://")):
            raise ValueError("webhook_url must start with http:// or https://")
        sets.append("webhook_url=?")
        args.append(webhook_url)
    if webhook_secret is not None:
        webhook_secret = _text(webhook_secret, "webhook_secret", 500, False)
        sets.append("webhook_secret=?")
        args.append(webhook_secret)
    if test_command is not None:
        test_command = _text(test_command, "test_command", 2000, False)
        sets.append("test_command=?")
        args.append(test_command)
    if require_tests is not None:
        if not isinstance(require_tests, bool):
            raise ValueError("require_tests must be boolean")
        sets.append("require_tests=?")
        args.append(int(require_tests))
    if human_review is not None:
        if not isinstance(human_review, bool):
            raise ValueError("human_review must be boolean")
        sets.append("human_review=?")
        args.append(int(human_review))
    if not sets:
        return team
    sets.append("updated_at=?")
    args.append(_now())
    args.append(team_id)
    conn = db()
    try:
        conn.execute("UPDATE teams SET " + ", ".join(sets) + " WHERE id=?", args)
        if require_review is True:
            now = _now()
            conn.execute(
                "UPDATE tasks SET review_status='pending',review_result='',reviewed_at=0,reviewer='',updated_at=? "
                "WHERE team_id=? AND status='done'",
                (now, team_id),
            )
        _event(conn, team_id, "settings", "Настройки команды изменены")
        conn.commit()
    finally:
        conn.close()
    if new_projects is not None:
        for project in new_projects:
            sync_repos(project)
    return get_team(team_id)


def delete_team(team_id, stop_sessions=None):
    """Удаляет команду, её задачи, участников, запуски и task-worktree.

    Уже влитые в общую integration-ветку коммиты не откатываются. Пока идёт
    слияние задачи, удаление запрещено, чтобы не испортить worktree интеграции.
    """
    team = get_team(team_id)
    if not team:
        raise KeyError("team not found")
    conn = db()
    try:
        if conn.execute(
            "SELECT 1 FROM integration_queue q JOIN tasks t ON t.id=q.task_id "
            "WHERE t.team_id=? AND q.status IN ('queued','running') LIMIT 1",
            (team_id,),
        ).fetchone():
            raise ValueError("интеграция ещё выполняется; повторите позже")
        tasks = _rows(conn, "SELECT id, project FROM tasks WHERE team_id=?", (team_id,))
        task_ids = [task["id"] for task in tasks]
        projects = {task["project"] for task in tasks} | set(team.get("projects") or [])
        if stop_sessions:
            stop_sessions(team_id)
        now = _now()
        for task_id in task_ids:
            _remove_worktrees(conn, task_id, now)
        conn.commit()
        conn.execute("BEGIN IMMEDIATE")
        if task_ids:
            marks = ",".join("?" * len(task_ids))
            conn.execute(
                f"DELETE FROM task_dependencies WHERE task_id IN ({marks}) "
                f"OR depends_on IN ({marks})",
                task_ids + task_ids,
            )
            conn.execute(f"DELETE FROM task_attempts WHERE task_id IN ({marks})", task_ids)
            conn.execute(f"DELETE FROM integration_queue WHERE task_id IN ({marks})", task_ids)
            conn.execute(f"DELETE FROM worktrees WHERE task_id IN ({marks})", task_ids)
        conn.execute("DELETE FROM tasks WHERE team_id=?", (team_id,))
        conn.execute("DELETE FROM team_runs WHERE team_id=?", (team_id,))
        conn.execute("DELETE FROM team_members WHERE team_id=?", (team_id,))
        conn.execute("DELETE FROM orchestration_events WHERE team_id=?", (team_id,))
        conn.execute("DELETE FROM teams WHERE id=?", (team_id,))
        conn.commit()
    finally:
        conn.close()
    for project in projects:
        team_dir = os.path.join(WORK_ROOT, project, team_id)
        shutil.rmtree(team_dir, ignore_errors=True)
    return {"deleted": team_id, "tasks": len(task_ids)}


def _event(conn, team_id, kind, message, task_id=""):
    cur = conn.execute(
        "INSERT INTO orchestration_events(team_id,task_id,kind,message,created_at) VALUES (?,?,?,?,?)",
        (team_id, task_id, kind, message, _now()),
    )
    return cur.lastrowid


def events(team_id, task_id=None, after=None):
    sql = "SELECT * FROM orchestration_events WHERE team_id=?"
    args = [team_id]
    if task_id:
        sql += " AND task_id=?"
        args.append(task_id)
    if after is not None:
        sql += " AND id>?"
        args.append(after)
    with closing(db()) as conn:
        return _rows(conn, sql + " ORDER BY id DESC LIMIT 100", args)


def _text(value, label, maximum=2000, required=True):
    if not isinstance(value, str) or len(value) > maximum or (required and not value.strip()):
        raise ValueError(f"bad {label}")
    return value.strip()


def message(team_id, text, *, kind="message", task_id="", attempt=None):
    text = _text(text, "message")
    with _transaction() as conn:
        if not _one(conn, "SELECT id FROM teams WHERE id=?", (team_id,)):
            raise KeyError("team not found")
        if task_id and kind in ("ask", "progress"):
            task = _one(conn, "SELECT status,attempt FROM tasks WHERE id=? AND team_id=?", (task_id, team_id))
            if not task or task["status"] != "working" or (attempt is not None and task["attempt"] != attempt):
                raise ValueError("task is not working or attempt is stale")
            now = _now()
            conn.execute("UPDATE tasks SET progress=?,heartbeat_at=?,lease_until=?,updated_at=? WHERE id=?",
                         (text, now, now + TASK_LEASE_SECONDS, now, task_id))
        eid = _event(conn, team_id, kind, text, task_id)
        return _one(conn, "SELECT * FROM orchestration_events WHERE id=?", (eid,))


def members(team_id):
    with closing(db()) as conn:
        return _rows(conn, """
            SELECT m.*, t.id AS task_id, t.owner_session AS session,
                CASE WHEN t.id IS NOT NULL OR r.id IS NOT NULL THEN 'busy'
                     WHEN m.enabled THEN 'idle' ELSE 'disabled' END AS state
            FROM team_members m
            LEFT JOIN tasks t ON t.member_id=m.id AND t.status IN ('claimed','working')
            LEFT JOIN tasks r ON r.reviewer_id=m.id AND r.review_status='pending'
            WHERE m.team_id=? ORDER BY m.rowid
        """, (team_id,))


def change_member(team_id, data, *, remove=False):
    mid = data.get("id")
    with _transaction() as conn:
        if not _one(conn, "SELECT id FROM teams WHERE id=?", (team_id,)):
            raise KeyError("team not found")
        old = _one(conn, "SELECT * FROM team_members WHERE team_id=? AND id=?", (team_id, mid))
        if (mid or remove) and not old:
            raise KeyError("member not found")
        if old and _one(conn, "SELECT id FROM tasks WHERE member_id=? AND status IN ('claimed','working')", (mid,)):
            raise ValueError("Сначала завершите или отмените задачу участника")
        if remove:
            conn.execute("DELETE FROM team_members WHERE id=?", (mid,))
            _event(conn, team_id, "member", "Участник удалён: " + old["name"])
            return None
        member = {**(old or {}), **data}
        name = _text(member.get("name"), "name", 80)
        role = _text(member.get("role", ""), "role", 80, False)
        instructions = _text(member.get("instructions", ""), "instructions", 8000, False)
        enabled = member.get("enabled", True)
        if enabled not in (0, 1):
            raise ValueError("bad enabled")
        mid = mid or _new_id("mb-")
        if _one(conn, "SELECT id FROM team_members WHERE team_id=? AND name=? AND id!=?", (team_id, name, mid)):
            raise ValueError("member name exists")
        conn.execute("""
            INSERT INTO team_members(id,team_id,name,role,tool,model,instructions,enabled,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
            name=excluded.name,role=excluded.role,tool=excluded.tool,model=excluded.model,
            instructions=excluded.instructions,enabled=excluded.enabled,updated_at=excluded.updated_at
        """, (mid, team_id, name, role, _text(member.get("tool"), "tool", 64), member.get("model", ""),
              instructions, int(enabled), _now(), _now()))
        _event(conn, team_id, "member", ("Изменён: " if old else "Добавлен: ") + name)
        return _one(conn, "SELECT * FROM team_members WHERE id=?", (mid,))


def _run(conn, team_id):
    return _one(conn, "SELECT * FROM team_runs WHERE team_id=? ORDER BY rowid DESC LIMIT 1", (team_id,))


def latest_run(team_id):
    with closing(db()) as conn:
        return _run(conn, team_id)


def control_run(team_id, action):
    with _transaction() as conn:
        team = _one(conn, "SELECT * FROM teams WHERE id=?", (team_id,))
        if not team:
            raise KeyError("team not found")
        run = _run(conn, team_id)
        if action == "run":
            if run and run["finished_at"] is None:
                raise ValueError("Запуск уже существует. Используйте возобновление.")
            if not (team["lead_tool"] or team["lead_session"]) and not _one(
                conn, "SELECT id FROM tasks WHERE team_id=? AND status IN ('queued','claimed','working','integrating')", (team_id,),
            ):
                raise ValueError("Добавьте задачу или назначьте лида")
            rid = _new_id("run-")
            last = conn.execute("SELECT COALESCE(MAX(id),0) FROM orchestration_events WHERE team_id=?", (team_id,)).fetchone()[0]
            conn.execute("INSERT INTO team_runs(id,team_id,goal,started_at,updated_at,last_event) VALUES(?,?,?,?,?,?)",
                         (rid, team_id, team["goal"], _now(), _now(), last))
            conn.execute("UPDATE tasks SET run_id=? WHERE team_id=? AND status IN ('queued','claimed','working','integrating')",
                         (rid, team_id))
            status = "running"
        else:
            allowed = {"pause": ("running", "attention"), "resume": ("paused", "attention")}
            if not run or run["status"] not in allowed.get(action, ()):
                raise ValueError("invalid run transition")
            status = "paused" if action == "pause" else "running"
            conn.execute("UPDATE team_runs SET status=?,lead_starts=0,updated_at=? WHERE id=?", (status, _now(), run["id"]))
        _event(conn, team_id, "run", {"run": "Команда запущена", "resume": "Назначения возобновлены",
                                      "pause": "Новые назначения приостановлены"}[action])
        return _run(conn, team_id)


def _task_views(conn, rows):
    if not rows:
        return rows
    for task in rows:
        task.update(depends_on=[], blocked_by=[])
    by_id = {task["id"]: task for task in rows}
    for dep in conn.execute("""
        SELECT d.task_id,d.depends_on,p.status FROM task_dependencies d JOIN tasks p ON p.id=d.depends_on
        WHERE d.task_id IN (SELECT value FROM json_each(?)) ORDER BY d.rowid
    """, (json.dumps(list(by_id)),)):
        task = by_id[dep["task_id"]]
        task["depends_on"].append(dep["depends_on"])
        if dep["status"] not in ("done", "integrated"):
            task["blocked_by"].append(dep["depends_on"])
    return rows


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
        return _task_views(conn, _rows(conn, sql, args))
    finally:
        conn.close()


def get_task(task_id):
    conn = db()
    try:
        rows = _task_views(conn, _rows(conn, "SELECT * FROM tasks WHERE id=?", (task_id,)))
        return rows[0] if rows else None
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


def _validate_dependency_cycles(conn, task_id, dependencies):
    """Проверяет зависимости на прямые и транзитивные циклы."""
    if not dependencies:
        return
    cache = {}

    def parents_of(tid):
        if tid not in cache:
            cache[tid] = [
                row["depends_on"]
                for row in _rows(conn, "SELECT depends_on FROM task_dependencies WHERE task_id=?", (tid,))
            ]
        return cache[tid]

    visited = set()
    stack = [task_id]
    on_stack = {task_id}

    def dfs(node):
        if node in on_stack:
            cycle = stack[stack.index(node):] + [node]
            raise ValueError(f"Циклическая зависимость задач: {' -> '.join(cycle)}")
        if node in visited:
            return
        on_stack.add(node)
        stack.append(node)
        for parent in parents_of(node):
            dfs(parent)
        stack.pop()
        on_stack.remove(node)
        visited.add(node)

    for dep in dependencies:
        dfs(dep)


def _resolve_task_repos(team, repos, write_scopes):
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

    selected = list(dict.fromkeys(resolve(r) for r in repos)) if repos else list(by_id)
    if write_scopes is not None and not isinstance(write_scopes, list):
        raise ValueError("write_scopes must be a list")
    raw_scopes = [str(s).strip() for s in (write_scopes or []) if str(s).strip()]
    scopes = []
    for raw in raw_scopes:
        repo_part, sep, glob = raw.partition(":")
        key = resolve(repo_part)
        if key not in selected or (sep and not glob.strip()):
            raise ValueError(f"invalid write scope: {raw}")
        scopes.append(f"{key}:{glob.strip() if sep else '*'}")
    return selected, scopes


def create_task(team_id, title, brief="", repos=None, write_scopes=None, *, depends_on=None, role="", priority=2, base_branch="", draft=False, parent_id="", plan=False):
    role = _text(role, "role", 80, False)
    if type(priority) is not int or not 0 <= priority <= 3:
        raise ValueError("priority: 0..3")
    if depends_on is not None and (not isinstance(depends_on, list) or not all(isinstance(d, str) for d in depends_on)):
        raise ValueError("depends_on must be a list of task IDs")
    if not isinstance(base_branch, str):
        raise ValueError("bad base_branch")
    base_branch = base_branch.strip()
    if len(base_branch) > 128:
        raise ValueError("base_branch too long")
    dependencies = list(dict.fromkeys(depends_on or ()))
    team = get_team(team_id)
    if not team:
        raise KeyError("team not found")
    title = _text(title, "title", 200)
    if not isinstance(brief, str) or (repos is not None and not isinstance(repos, list)):
        raise ValueError("invalid task description or repositories")
    if not isinstance(draft, bool):
        raise ValueError("draft must be boolean")
    if not isinstance(plan, bool):
        raise ValueError("plan must be boolean")
    if parent_id is not None and not isinstance(parent_id, str):
        raise ValueError("parent_id must be a task id")
    parent_id = (parent_id or "").strip()
    if plan and not role:
        role = "Планировщик"
    selected, scopes = _resolve_task_repos(team, repos, write_scopes)
    try:
        from policies import check_task
    except ModuleNotFoundError:
        from sessions.policies import check_task
    check_task(team_id, role, priority, scopes)
    projects = team["projects"]
    now = _now()
    task_id = _new_id("tk-")
    with _transaction() as conn:
        # Только существующие задачи этой команды: ребро всегда ведёт к меньшему seq.
        for dep in dependencies:
            if not _one(conn, "SELECT id FROM tasks WHERE team_id=? AND id=?", (team_id, dep)):
                raise ValueError(f"unknown dependency: {dep}")
        if parent_id and not _one(conn, "SELECT id FROM tasks WHERE team_id=? AND id=?", (team_id, parent_id)):
            raise ValueError(f"unknown parent: {parent_id}")
        if parent_id:
            dependencies = list(dict.fromkeys([parent_id, *dependencies]))
        _validate_dependency_cycles(conn, task_id, dependencies)
        run = _run(conn, team_id)
        rid = "" if draft else (run["id"] if run and run["finished_at"] is None else "")
        conn.execute(
            "INSERT INTO tasks (id,team_id,project,title,brief,repos,write_scopes,role,priority,base_branch,status,parent_id,plan,run_id,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (task_id, team_id, projects[0], title, brief, json.dumps(selected), json.dumps(scopes), role, priority, base_branch,
             "draft" if draft else "queued", parent_id, int(plan), rid, now, now),
        )
        conn.executemany("INSERT INTO task_dependencies(task_id,depends_on) VALUES(?,?)", ((task_id, dep) for dep in dependencies))
    return get_task(task_id)


def update_task(task_id, title=None, brief=None, repos=None, write_scopes=None,
                depends_on=None, role=None, priority=None, base_branch=None):
    """Редактирует черновик задачи до публикации в очередь."""
    if depends_on is not None and (
        not isinstance(depends_on, list) or not all(isinstance(d, str) for d in depends_on)
    ):
        raise ValueError("depends_on must be a list of task IDs")
    current = get_task(task_id)
    if not current:
        raise KeyError("task not found")
    if current["status"] != "draft":
        raise ValueError("Редактировать можно только черновик")
    team = get_team(current["team_id"])
    if not team:
        raise KeyError("team not found")
    new_title = current["title"] if title is None else _text(title, "title", 200)
    new_brief = current["brief"] if brief is None else brief
    if not isinstance(new_brief, str):
        raise ValueError("invalid task description")
    new_role = current["role"] if role is None else _text(role, "role", 80, False)
    new_priority = current["priority"] if priority is None else priority
    if type(new_priority) is not int or not 0 <= new_priority <= 3:
        raise ValueError("priority: 0..3")
    new_base = current["base_branch"] if base_branch is None else base_branch
    if not isinstance(new_base, str) or len(new_base.strip()) > 128:
        raise ValueError("bad base_branch")
    repo_arg = json.loads(current["repos"] or "[]") if repos is None else repos
    scope_arg = json.loads(current["write_scopes"] or "[]") if write_scopes is None else write_scopes
    selected, scopes = _resolve_task_repos(team, repo_arg, scope_arg)
    with _transaction() as conn:
        fresh = _one(conn, "SELECT * FROM tasks WHERE id=?", (task_id,))
        if not fresh:
            raise KeyError("task not found")
        if fresh["status"] != "draft":
            raise ValueError("Редактировать можно только черновик")
        deps = None
        if depends_on is not None:
            deps = list(dict.fromkeys(depends_on))
            # parent_id is an implicit dependency created by create_task and
            # must remain present when a draft's explicit dependencies change.
            if fresh["parent_id"]:
                deps = list(dict.fromkeys([fresh["parent_id"], *deps]))
            for dep in deps:
                if not _one(conn, "SELECT id FROM tasks WHERE team_id=? AND id=?", (fresh["team_id"], dep)):
                    raise ValueError(f"unknown dependency: {dep}")
        if deps is not None:
            conn.execute("DELETE FROM task_dependencies WHERE task_id=?", (task_id,))
            _validate_dependency_cycles(conn, task_id, deps)
            conn.executemany(
                "INSERT INTO task_dependencies(task_id,depends_on) VALUES(?,?)",
                ((task_id, dep) for dep in deps),
            )
        conn.execute(
            "UPDATE tasks SET title=?,brief=?,repos=?,write_scopes=?,role=?,priority=?,base_branch=?,updated_at=? "
            "WHERE id=?",
            (new_title, new_brief, json.dumps(selected), json.dumps(scopes), new_role,
             new_priority, new_base.strip(), _now(), task_id),
        )
        _event(conn, fresh["team_id"], "updated", "Задача обновлена", task_id)
    return get_task(task_id)


def publish_task(task_id):
    task = get_task(task_id)
    if not task:
        raise KeyError("task not found")
    if task["status"] != "draft":
        raise ValueError("Задача не является черновиком")
    return _transition(task_id, "queued", summary="Задача готова к выполнению")


def draft_task(task_id):
    """Возвращает ещё не назначенную задачу из очереди в черновик."""
    with _exclusive_launch(task_id):
        with _transaction() as conn:
            task = _one(conn, "SELECT * FROM tasks WHERE id=?", (task_id,))
            if not task:
                raise KeyError("task not found")
            if task["status"] != "queued":
                raise ValueError("В черновик можно вернуть только задачу в очереди")
            if task["owner_session"] or task["attempt"]:
                raise ValueError("Задачу уже брали в работу")
            if _one(conn, "SELECT 1 FROM worktrees WHERE task_id=?", (task_id,)):
                raise ValueError("У задачи уже есть worktree")
            conn.execute(
                "UPDATE tasks SET status='draft', run_id='', updated_at=? WHERE id=?",
                (_now(), task_id),
            )
            _event(conn, task["team_id"], "draft", "Задача возвращена в черновик", task_id)
    return get_task(task_id)


def _workspace_dir(task):
    return os.path.join(WORK_ROOT, task["project"], task["team_id"], task["id"])


def _task_env(task):
    keys = _task_repo_keys(task)
    projects = sorted({key.split("/", 1)[0] for key in keys})
    return {
        "AGENTPORT_TASK_ID": task["id"],
        "AGENTPORT_TEAM_ID": task["team_id"],
        "AGENTPORT_TEAM_ROLE": "worker",
        "AGENTPORT_MEMBER_ID": task["member_id"],
        "AGENTPORT_TASK_ROLE": task["role"],
        "AGENTPORT_RUN_ID": task["run_id"],
        "AGENTPORT_TASK_ATTEMPT": str(task["attempt"]),
        "AGENTPORT_WORKSPACE": _workspace_dir(task),
        "AGENTPORT_WRITE_SCOPES": task["write_scopes"],
        "AGENTPORT_PROJECT": task["project"],
        "AGENTPORT_TASK_TOOL": task.get("tool") or "",
        "AGENTPORT_TASK_MODEL": task.get("model") or "",
        "AGENTPORT_PROJECTS": json.dumps(projects),
        "AGENTPORT_SANDBOX": "worktree",
        "AGENTPORT_PORT_BASE": str(PORT_BASE + int(task["seq"]) * PORT_STRIDE),
        "AGENTPORT_TEST_DB": f"agentport_{task['id'].replace('-', '_')}",
        "AGENTPORT_COMPOSE_PROJECT": "ap-" + task["id"],
        "AGENTPORT_TMPDIR": os.path.join(_workspace_dir(task), ".tmp"),
        "AGENTPORT_REPOS": json.dumps(keys),
    }


def _git_output(path, *args):
    res = _git(path, *args)
    if res.returncode:
        raise RuntimeError((res.stderr or res.stdout or "git failed").strip()[-400:])
    return res.stdout


def _prerequisites(conn, task_id):
    return _rows(conn, """
        WITH RECURSIVE parents(id) AS (
          SELECT depends_on FROM task_dependencies WHERE task_id=?
          UNION SELECT d.depends_on FROM task_dependencies d JOIN parents p ON d.task_id=p.id
        )
        SELECT t.id,t.title,t.result,t.status,t.result_commits,t.repos FROM tasks t JOIN parents p ON p.id=t.id
        ORDER BY t.seq
    """, (task_id,))


def _integration_branch_name(repo):
    project = repo["project"]
    local = repo["id"].split("/", 1)[-1]
    return f"agentport/integration/{project}/{local}"


def _integration_branch(repo):
    """Существующая интеграционная ветка репозитория, иначе пустая строка."""
    branch = _integration_branch_name(repo)
    if _git(repo["path"], "show-ref", "--verify", "--quiet", "refs/heads/" + branch).returncode == 0:
        return branch
    return ""


def _sync_integration_branch(repo):
    """Синхронизирует integration-ветку с основной веткой репо (ff/merge без перезаписи локальных правок)."""
    branch = _integration_branch(repo)
    if not branch:
        return ""
    repo_branch = repo.get("branch") or ""
    if not repo_branch:
        return branch
    if _git(repo["path"], "merge-base", "--is-ancestor", repo_branch, branch).returncode == 0:
        return branch
    it_path, branch = _integration_worktree(repo)
    if _git_output(it_path, "status", "--porcelain"):
        return branch
    res = _git(it_path, "merge", "--ff-only", repo_branch)
    if res.returncode != 0:
        res = _git(
            it_path,
            "-c", "user.name=AgentPort",
            "-c", "user.email=agent@agentport.local",
            "merge", "--no-edit", repo_branch,
        )
        if res.returncode != 0:
            _git(it_path, "merge", "--abort")
    return branch


SCOPE_HOOK = """#!/usr/bin/env python3
import fnmatch
import json
import os
import subprocess
import sys

hook_dir = os.path.dirname(os.path.abspath(__file__))
allowed_file = os.path.join(hook_dir, "allowed.json")
if not os.path.isfile(allowed_file):
    sys.exit(0)
allowed = json.load(open(allowed_file, encoding="utf-8"))
res = subprocess.run(
    ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
    capture_output=True, text=True,
)
files = [f for f in (res.stdout or "").splitlines() if f]
bad = [f for f in files if not any(fnmatch.fnmatchcase(f, pattern) for pattern in allowed)]
if bad:
    print("AgentPort: изменения вне write scopes:", "; ".join(bad), file=sys.stderr)
    sys.exit(1)
"""


def _ensure_worktree_config(repo_path):
    _git(repo_path, "config", "extensions.worktreeConfig", "true")


def _install_scope_hook(workspace, key, target, scopes):
    """Ставит pre-commit guard для конкретного worktree по write scopes."""
    hook_dir = os.path.join(workspace, ".git-hooks", key.replace("/", "__"))
    os.makedirs(hook_dir, exist_ok=True)
    allowed = []
    for scope in scopes:
        repo_part, sep, glob = scope.partition(":")
        if repo_part == key and sep:
            allowed.append(glob.strip() or "*")
    if not allowed:
        allowed = ["**"]
    with open(os.path.join(hook_dir, "allowed.json"), "w", encoding="utf-8") as fh:
        json.dump(allowed, fh)
    hook_path = os.path.join(hook_dir, "pre-commit")
    with open(hook_path, "w", encoding="utf-8") as fh:
        fh.write(SCOPE_HOOK)
    os.chmod(hook_path, 0o755)
    _git(target, "config", "--worktree", "core.hooksPath", hook_dir)


def _write_context(workspace, task, member):
    """Пишет CONTEXT.md: цель команды, задача, окружение и свежие события."""
    team = get_team(task["team_id"])
    keys = _task_repo_keys(task)
    scopes = json.loads(task["write_scopes"] or "[]")
    lines = [
        f"# Контекст задачи {task['id']}",
        f"Команда: {team['slug']} · цель: {team.get('goal') or '—'}",
        f"Задача: {task['title']}",
        f"Роль: {task.get('role') or 'любая'} · приоритет P{task.get('priority', 2)}",
        f"Репозитории: {', '.join(keys) or '—'}",
        f"Области записи: {', '.join(scopes) if scopes else 'все выбранные репозитории'}",
        "Изоляция: worktree + write scopes; коммиты вне scopes блокируются pre-commit-хуком.",
    ]
    if member:
        lines.append(f"Исполнитель: {member.get('name') or '—'} · {member.get('role') or '—'}")
        lines.append(f"Инструмент/модель: {member.get('tool') or '—'} / {member.get('model') or 'default'}")
        if member.get("instructions"):
            lines.append(f"Инструкции: {member['instructions']}")
    if team.get("test_command"):
        lines.append(f"Команда тестов (gate перед интеграцией): {team['test_command']}")
    lines.append("Окружение задачи описано в env.json (порты, тестовая БД, compose-проект, TMPDIR, AGENTPORT_*).")
    recent = events(team["id"], task_id=task["id"])[-8:]
    if recent:
        lines.append("Свежие события задачи:")
        for event in recent:
            lines.append(f"- {event['kind']}: {str(event['message'])[:240]}")
    lines.append(f"Итог запиши в RESULT.md и заверши задачу: agentport task done {task['id']} (или task fail).")
    with open(os.path.join(workspace, "CONTEXT.md"), "w", encoding="utf-8") as fh:
        fh.write("\n\n".join(lines) + "\n")


def _create_worktrees(task, parents, member):
    keys = _task_repo_keys(task)
    repos = {r["id"]: r for project in sorted({key.split("/", 1)[0] for key in keys})
             for r in sync_repos(project)}
    workspace = _workspace_dir(task)
    os.makedirs(os.path.join(workspace, ".tmp"), exist_ok=True)
    bases = json.loads(task["base_commits"] or "{}")
    inherited = {}
    for parent in parents:
        commits = json.loads(parent["result_commits"])
        for key in set(keys).intersection(json.loads(parent["repos"])):
            if key not in commits:
                raise ValueError(f"Нет зафиксированного результата {parent['id']} для {key}")
            inherited.setdefault(key, []).append(commits[key])
    for key in keys:
        if key not in repos:
            raise ValueError(f"missing repo: {key}")
        repo = repos[key]
        _ensure_worktree_config(repo["path"])
        branch = f"ap/{task['id']}/{key}"
        target = os.path.join(workspace, key)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        # Сохраняем даже частично созданные worktree: при повторном назначении
        # нельзя терять локальные изменения или пересоздавать существующую ветку.
        if not os.path.exists(os.path.join(target, ".git")):
            if _git(repo["path"], "show-ref", "--verify", "--quiet", "refs/heads/" + branch).returncode == 0:
                _git_output(repo["path"], "worktree", "add", target, branch)
            else:
                base = bases.get(key) or task.get("base_branch") or _sync_integration_branch(repo) or repo["branch"]
                if key in inherited:
                    base = prepare_base(repo["path"], base, inherited[key])
                _git_output(repo["path"], "worktree", "add", target, "-b", branch, base)
        if _git_output(target, "branch", "--show-current").strip() != branch:
            raise ValueError(f"unexpected branch in {key}")
        _install_scope_hook(
            workspace, key, target, json.loads(task["write_scopes"] or "[]"),
        )
        conn = db()
        try:
            saved = _one(conn, "SELECT base_sha FROM worktrees WHERE task_id=? AND repo_id=?", (task["id"], key))
            if saved:
                bases[key] = saved["base_sha"]
            else:
                bases[key] = bases.get(key) or _git_output(target, "rev-parse", "HEAD").strip()
                conn.execute(
                    "INSERT INTO worktrees (task_id, repo_id, path, branch, base_sha) VALUES (?,?,?,?,?)",
                    (task["id"], key, target, branch, bases[key]),
                )
                conn.execute("UPDATE tasks SET base_commits=? WHERE id=?", (json.dumps(bases), task["id"]))
                conn.commit()
        finally:
            conn.close()
    with open(os.path.join(workspace, "env.json"), "w", encoding="utf-8") as fh:
        json.dump(_task_env(task), fh, indent=2)
    with open(os.path.join(workspace, "TASK.md"), "w", encoding="utf-8") as fh:
        scopes = json.loads(task["write_scopes"])
        repos_text = ", ".join(keys) or "не указаны"
        scope_text = ", ".join(scopes) + " (остальное только для чтения)" if scopes else "все выбранные репозитории"
        fh.write(
            f"# {task['title']}\n\n{task['brief']}\n\n"
            f"Репозитории: {repos_text}\nОбласти записи: {scope_text}\n\n"
            "Проверь и закоммить изменения, запиши итог в RESULT.md и выполни "
            f"`agentport task done {task['id']}`. При ошибке: `agentport task fail {task['id']} --summary 'причина'`.\n"
        )
        if member:
            fh.write(f"\n## Исполнитель: {member['name']} · {member['role']}\n{member['instructions']}\n")
        conflicts = (task.get("conflicts") or "").strip()
        if conflicts:
            fh.write(
                "\n## Конфликт интеграции\n"
                "Предыдущее слияние с интеграционной веткой дало конфликт в:\n"
                + "".join(f"- {line}\n" for line in conflicts.splitlines()) +
                "\nВ каждом конфликтующем worktree смержи интеграционную ветку\n"
                "`agentport/integration/<проект>/<репо>` в ветку задачи, разреши\n"
                "конфликты, закоммить результат. Остальные правки оставь.\n"
            )
        for parent in parents:
            fh.write(f"\n## Результат {parent['id']}: {parent['title']}\n{parent['result']}\n")
    _write_context(workspace, task, member)
    result = os.path.join(workspace, "RESULT.md")
    if not os.path.exists(result):
        with open(result, "w", encoding="utf-8") as fh:
            fh.write("# Результат\n\n")
    return workspace


def _require_transition(task, status, attempt=None):
    if not task:
        raise KeyError("task not found")
    if attempt is not None and task["attempt"] != attempt:
        raise ValueError("stale task attempt")
    if status not in TASK_TRANSITIONS.get(task["status"], ()):
        raise ValueError(f"cannot move task from {task['status']} to {status}")


@contextmanager
def _exclusive_launch(task_id):
    # Не держим транзакцию SQLite в течение git worktree add и запуска CLI.
    with _LOCK:
        if task_id in _LAUNCHING:
            raise ValueError("Запуск уже выполняется")
        _LAUNCHING.add(task_id)
    try:
        yield
    finally:
        with _LOCK:
            _LAUNCHING.remove(task_id)


def assign_task(task_id, session="", tool="", model="", launch=None, *, member_id="", run_id="", attempt=None):
    with _exclusive_launch(task_id):
        return _assign(task_id, session, tool, model, launch, member_id, run_id, attempt)


def _assign(task_id, session, tool, model, launch, member_id, run_id, attempt):
    if session and not SESSION_RE.fullmatch(session):
        raise ValueError("bad session")
    conn = db()
    try:
        # Бронируем сессию и области одной короткой транзакцией, до любых Git-операций.
        conn.execute("BEGIN IMMEDIATE")
        task = _one(conn, "SELECT * FROM tasks WHERE id=?", (task_id,))
        _require_transition(task, "claimed", attempt)
        parents = _prerequisites(conn, task_id)
        blocked = [p["id"] for p in parents if p["status"] not in ("done", "integrated")]
        if blocked:
            raise ValueError("blocked by: " + ", ".join(blocked))
        team_id = task["team_id"]
        try:
            from policies import check_assignment
        except ModuleNotFoundError:
            from sessions.policies import check_assignment
        check_assignment(team_id, tool, task.get("role") or "")
        run = _run(conn, team_id)
        if run_id and (not run or run["id"] != run_id or run["status"] != "running" or task["run_id"] != run_id):
            raise ValueError("run not active")
        limit = conn.execute("SELECT max_parallel FROM teams WHERE id=?", (team_id,)).fetchone()[0]
        active = conn.execute("SELECT count(*) FROM tasks WHERE team_id=? AND status IN ('claimed','working')", (team_id,)).fetchone()[0]
        if active >= limit:
            raise ValueError("team parallel limit")
        member = None
        if member_id:
            member = _one(conn, "SELECT * FROM team_members WHERE id=? AND team_id=? AND enabled=1", (member_id, team_id))
            if not member or (member["tool"], member["model"]) != (tool, model):
                raise ValueError("member unavailable")
            if task["role"] and task["role"].casefold() != member["role"].casefold():
                raise ValueError("member role mismatch")
            if _one(conn, "SELECT id FROM tasks WHERE member_id=? AND status IN ('claimed','working')", (member_id,)):
                raise ValueError("member busy")
        if session and _one(conn, "SELECT id FROM tasks WHERE owner_session=? AND status IN ('claimed','working')", (session,)):
            raise ValueError("session busy")
        conflicts = _scope_conflict(task, conn)
        if conflicts:
            raise ValueError("scope conflict: " + ", ".join(conflicts))
        conn.execute(
            "UPDATE tasks SET status='claimed', owner_session=?, tool=?, model=?, member_id=?, progress='', "
            "attempt=attempt+1, started_at=0, retry_at=0, heartbeat_at=?, lease_until=?, updated_at=? WHERE id=?",
            (session, tool, model, member_id, _now(), _now() + TASK_LEASE_SECONDS, _now(), task_id),
        )
        task = _one(conn, "SELECT * FROM tasks WHERE id=?", (task_id,))
        conn.commit()
    finally:
        conn.close()
    try:
        workspace = _create_worktrees(task, parents, member)
        env = _task_env(task)
        if launch:
            launch(task, workspace, env)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError, sqlite3.Error) as exc:
        _transition(task_id, "failed", attempt=task["attempt"], summary=str(exc))
        raise
    return get_task(task_id), workspace, env


def _validate_worktrees(task, *, integration=False):
    keys = _task_repo_keys(task)
    rows = workspaces_for_task(task["id"])
    if {w["repo_id"] for w in rows} != set(keys) or (integration and not rows):
        raise ValueError("missing task worktree")
    scopes = [_normalize_scope(s, task["project"]).split(":", 1) for s in json.loads(task["write_scopes"])]
    heads = {}
    for wt in rows:
        key, path = wt["repo_id"], wt["path"]
        if _git_output(path, "branch", "--show-current").strip() != wt["branch"]:
            raise ValueError(f"unexpected branch in {key}")
        heads[key] = _git_output(path, "rev-parse", "HEAD").strip()
        if scopes:
            allowed = [glob for repo, glob in scopes if repo == key]
            files = _git_output(path, "diff", "--no-renames", "--name-only", "-z", wt["base_sha"], heads[key], "--")
            for name in files.split("\0"):
                if name and not any(fnmatch.fnmatchcase(name, glob) for glob in allowed):
                    raise ValueError(f"changes outside write scopes: {key}:{name}")
        if _git_output(path, "status", "--porcelain", "--untracked-files=normal"):
            raise ValueError(f"uncommitted changes: {key}")
    return heads


def _record_attempt(conn, task, status, summary, started_at, now, stop_reason=""):
    attempt = task["attempt"]
    if not attempt:
        return
    if status == "working":
        conn.execute(
            "INSERT OR IGNORE INTO task_attempts(task_id,attempt,status,summary,stop_reason,started_at,finished_at) "
            "VALUES(?,?,?,?,?,?,0)",
            (task["id"], attempt, "working", "", stop_reason, started_at),
        )
    elif status in ("done", "failed", "cancelled"):
        conn.execute(
            "INSERT INTO task_attempts(task_id,attempt,status,summary,stop_reason,started_at,finished_at) "
            "VALUES(?,?,?,?,?,?,?) ON CONFLICT(task_id,attempt) DO UPDATE SET "
            "status=excluded.status,summary=excluded.summary,stop_reason=excluded.stop_reason,finished_at=excluded.finished_at",
            (task["id"], attempt, status, summary, stop_reason, started_at, now),
        )


def _transition(task_id, status, *, attempt=None, summary="", stop=None, retry_at=0, stop_reason="", expected_status=None):
    task = get_task(task_id)
    _require_transition(task, status, attempt)
    heads = _validate_worktrees(task) if status == "done" else {}
    if status in ("done", "failed") and not summary:
        result = os.path.join(_workspace_dir(task), "RESULT.md")
        if os.path.isfile(result):
            with open(result, encoding="utf-8") as fh:
                summary = fh.read().strip()
    conn = db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        current = _one(conn, "SELECT * FROM tasks WHERE id=?", (task_id,))
        _require_transition(current, status, task["attempt"])
        if expected_status and current["status"] != expected_status:
            raise ValueError("task status changed")
        rid = current["run_id"]
        if status == "queued":
            run = _run(conn, current["team_id"])
            rid = run["id"] if run and run["finished_at"] is None else ""
        if stop:
            stop(current)
        now = _now()
        started_at = now if status == "working" else (0 if status == "queued" else current["started_at"])
        review_status = current["review_status"]
        review_result = current["review_result"]
        reviewed_at = current["reviewed_at"]
        reviewer = current["reviewer"]
        reviewer_id = current["reviewer_id"]
        reviewer_session = current["reviewer_session"]
        if status == "done":
            team = _one(conn, "SELECT require_review FROM teams WHERE id=?", (current["team_id"],))
            review_status = ("approved" if current.get("plan")
                             else ("pending" if team and team["require_review"] else "approved"))
            review_result, reviewed_at, reviewer = "", 0, ""
            reviewer_id, reviewer_session = "", ""
        elif status == "queued":
            review_status, review_result, reviewed_at, reviewer = "approved", "", 0, ""
            reviewer_id, reviewer_session = "", ""
            if current["status"] == "conflict" and not summary:
                conflict_files = ", ".join(filter(None, (current["conflicts"] or "").splitlines()))
                summary = (f"Возвращена в очередь после конфликта интеграции ({conflict_files})"
                           if conflict_files else "Возвращена в очередь после конфликта интеграции")
        conn.execute(
            "UPDATE tasks SET status=?, owner_session=?, result=?, result_commits=?, finished_at=?, updated_at=?, "
            "member_id=?,progress=?,run_id=?,retry_at=?,started_at=?,review_status=?,review_result=?,reviewed_at=?,reviewer=?,"
            "reviewer_id=?,reviewer_session=?,conflicts=? WHERE id=?",
            (status, "" if status == "queued" else current["owner_session"], summary, json.dumps(heads),
             now if status in ("done", "failed", "cancelled") else None, now,
             "" if status == "queued" else current["member_id"], "" if status == "queued" else current["progress"],
             rid, retry_at, started_at, review_status, review_result, reviewed_at, reviewer,
             reviewer_id, reviewer_session,
             "" if status == "done" else current["conflicts"], task_id),
        )
        _record_attempt(conn, current, status, summary, started_at, now, stop_reason)
        if status == "queued":
            if summary:
                kind = "queued" if current["status"] == "draft" else "reopen"
                _event(conn, current["team_id"], kind, summary[:1200], task_id)
            _reset_dependents(conn, task_id, current["team_id"], now, stop=stop)
        conn.commit()
        return get_task(task_id)
    finally:
        conn.close()


def reset_failed_tasks(team_id):
    team = get_team(team_id)
    if not team:
        raise KeyError("team not found")
    failed = list_tasks(team_id=team_id, status="failed")
    reset_ids = []
    for task in failed:
        reopen_task(task["id"], reason="Сброс упавшей задачи")
        reset_ids.append(task["id"])
    return {"team_id": team_id, "reset": len(reset_ids), "tasks": reset_ids}


def _reset_dependents(conn, task_id, team_id, now, *, stop=None):
    """Возврат родителя в очередь делает его потомков устаревшими (снова queued)."""
    rows = conn.execute("""
        WITH RECURSIVE children(id) AS (
          SELECT d.task_id FROM task_dependencies d WHERE d.depends_on=?
          UNION SELECT d.task_id FROM task_dependencies d JOIN children c ON d.depends_on=c.id
        )
        SELECT t.* FROM tasks t JOIN children c ON c.id=t.id
    """, (task_id,)).fetchall()
    for row in rows:
        child_id, status = row["id"], row["status"]
        if status in ("cancelled", "failed"):
            continue
        active = status in ("claimed", "working", "integrating")
        if active and stop:
            stop(dict(row))
        if active:
            _record_attempt(conn, row, "cancelled", "", row["started_at"], now,
                            "parent reopened")
        # Invalidate every stale worker snapshot, even if the task is assigned
        # again immediately after being returned to the queue.
        attempt_sql = ", attempt=attempt+1" if active else ""
        conn.execute(
            "UPDATE tasks SET status='queued', owner_session='', progress='', retry_at=0, "
            "review_status='approved', review_result='', reviewed_at=0, reviewer='', "
            "reviewer_id='', reviewer_session='', updated_at=?" + attempt_sql + " WHERE id=?",
            (now, child_id),
        )
        if active and status == "integrating":
            conn.execute(
                "UPDATE integration_queue SET status='cancelled', updated_at=? WHERE task_id=?",
                (now, child_id),
            )
        _event(conn, team_id, "dependent-reset", "Родитель изменился; задача возвращена в очередь", child_id)


def accept_task(task_id, attempt):
    if attempt is None:
        raise ValueError("task attempt required")
    _transition(task_id, "working", attempt=attempt)
    with _transaction() as conn:
        now = _now()
        conn.execute("UPDATE tasks SET heartbeat_at=?,lease_until=?,updated_at=? WHERE id=? AND attempt=?",
                     (now, now + TASK_LEASE_SECONDS, now, task_id, attempt))
    return get_task(task_id)


def heartbeat_task(task_id, attempt, *, log="", tokens_used=None, cost_micros=None):
    if attempt is None:
        raise ValueError("task attempt required")
    if not isinstance(log, str) or len(log) > 4000:
        raise ValueError("bad execution log")
    with _transaction() as conn:
        task = _one(conn, "SELECT * FROM tasks WHERE id=?", (task_id,))
        if not task or task["status"] != "working" or task["attempt"] != attempt:
            raise ValueError("task is not working or attempt is stale")
        now = _now()
        fields = ["heartbeat_at=?", "lease_until=?", "updated_at=?"]
        args = [now, now + TASK_LEASE_SECONDS, now]
        if log:
            fields.append("execution_log=?")
            args.append(log)
        if tokens_used is not None:
            if type(tokens_used) is not int or tokens_used < 0:
                raise ValueError("bad tokens_used")
            fields.append("tokens_used=?")
            args.append(tokens_used)
        if cost_micros is not None:
            if type(cost_micros) is not int or cost_micros < 0:
                raise ValueError("bad cost_micros")
            fields.append("cost_micros=?")
            args.append(cost_micros)
        args.append(task_id)
        conn.execute("UPDATE tasks SET " + ",".join(fields) + " WHERE id=?", args)
    return get_task(task_id)


def complete_task(task_id, status="done", summary="", attempt=None):
    if status not in ("done", "failed") or not isinstance(summary, str):
        raise ValueError("bad status or summary")
    return _transition(task_id, status, attempt=attempt, summary=summary)


def assign_reviewer(task_id, member_id, session):
    """Резервирует участника-ревьюера за завершённой задачей, ждущей review."""
    with _transaction() as conn:
        task = _one(conn, "SELECT * FROM tasks WHERE id=?", (task_id,))
        if not task:
            raise KeyError("task not found")
        if task["status"] != "done" or task["review_status"] != "pending":
            raise ValueError("review requires a completed task awaiting review")
        if task["reviewer_id"]:
            raise ValueError("reviewer already assigned")
        if _one(conn, "SELECT id FROM tasks WHERE reviewer_id=? AND review_status='pending'", (member_id,)):
            raise ValueError("reviewer busy")
        conn.execute(
            "UPDATE tasks SET reviewer_id=?, reviewer_session=?, updated_at=? WHERE id=?",
            (member_id, session, _now(), task_id),
        )
        _event(conn, task["team_id"], "review", f"Ревьюер назначен: {session}", task_id)
    return get_task(task_id)


def review_task(task_id, decision, summary="", attempt=None, reviewer=""):
    if decision not in ("approved", "rejected"):
        raise ValueError("review decision must be approved or rejected")
    if not isinstance(summary, str) or len(summary) > 4000:
        raise ValueError("bad review summary")
    with _transaction() as conn:
        task = _one(conn, "SELECT * FROM tasks WHERE id=?", (task_id,))
        _require_transition(task, "integrating", attempt)
        if task["status"] != "done":
            raise ValueError("review requires a completed task")
        now = _now()
        conn.execute(
            "UPDATE tasks SET review_status=?,review_result=?,reviewed_at=?,reviewer=?,reviewer_id='',reviewer_session='',updated_at=? WHERE id=?",
            (decision, summary.strip(), now, str(reviewer or "")[:120], now, task_id),
        )
        _event(conn, task["team_id"], "review", f"Review: {decision}" + (f" · {summary.strip()}" if summary.strip() else ""), task_id)
    return get_task(task_id)


def reopen_task(task_id, stop=None, attempt=None, reason=""):
    with _exclusive_launch(task_id):
        # Do not reset descendants while an integration worker is mutating an
        # integration worktree; wait for that worker to finish first.
        with _ORCHESTRATION_LOCK:
            return _transition(task_id, "queued", stop=stop, attempt=attempt, summary=reason or "")


def cancel_task(task_id, stop=None, attempt=None):
    with _exclusive_launch(task_id):
        return _transition(task_id, "cancelled", stop=stop, attempt=attempt)


# --- scopes / locks --------------------------------------------------------

def _scope_conflict(task, conn):
    candidates = _rows(
        conn,
        "SELECT id, project, repos, write_scopes FROM tasks WHERE status IN ('claimed','working','integrating')",
    )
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
        mine = my_scopes or [key + ":*" for key in my_repos]
        theirs = other_scopes or [key + ":*" for key in other_repos]
        if any(_scope_overlap(a, b) for a in mine for b in theirs):
            conflicts.append(other["id"])
    return conflicts


def _scope_overlap(a, b):
    repo_a, _, glob_a = a.partition(":")
    repo_b, _, glob_b = b.partition(":")
    if repo_a != repo_b:
        return False
    ga, gb = (glob_a or "*"), (glob_b or "*")
    # Для двух масок пересечение по фиксированному префиксу оцениваем консервативно.
    pa, pb = re.split(r"[*?\[]", ga, maxsplit=1)[0], re.split(r"[*?\[]", gb, maxsplit=1)[0]
    if pa == ga or pb == gb:
        return fnmatch.fnmatchcase(ga, gb) or fnmatch.fnmatchcase(gb, ga)
    return pa.startswith(pb) or pb.startswith(pa)


# --- integration ------------------------------------------------------------

def _integration_heads(task):
    heads = _validate_worktrees(task, integration=True)
    expected = json.loads(task["result_commits"] or "{}")
    if expected and heads != expected:
        raise ValueError("commits changed after completion; reopen task")
    return heads



def enqueue(task_id, attempt=None, *, run_id=""):
    task = get_task(task_id)
    if task.get("plan"):
        raise ValueError("Задачи-планы не отправляются в интеграцию")
    _require_transition(task, "integrating", attempt)
    team = get_team(task["team_id"])
    if team and team["require_review"] and not (
        task["review_status"] == "approved" and task["reviewed_at"] and task["reviewer"]
    ):
        raise ValueError("review approval required before integration")
    heads = _integration_heads(task)
    conn = db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        current = _one(conn, "SELECT * FROM tasks WHERE id=?", (task_id,))
        _require_transition(current, "integrating", task["attempt"])
        if run_id and not _one(conn, "SELECT id FROM team_runs WHERE id=? AND status='running'", (run_id,)):
            raise ValueError("run paused")
        if current["status"] in ("failed", "conflict"):
            if not _one(conn, "SELECT task_id FROM integration_queue WHERE task_id=?", (task_id,)):
                raise ValueError("task has no integration attempt to retry")
        conn.execute(
            "INSERT INTO integration_queue (task_id, status, updated_at) VALUES (?,?,?) "
            "ON CONFLICT(task_id) DO UPDATE SET status='queued', updated_at=excluded.updated_at",
            (task_id, "queued", _now()),
        )
        conn.execute("UPDATE tasks SET status='integrating', result_commits=?, conflicts='', updated_at=? WHERE id=?",
                     (json.dumps(heads), _now(), task_id))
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
    branch = _integration_branch_name(repo)
    if not os.path.exists(os.path.join(path, ".git")):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        res = _git(repo["path"], "worktree", "add", path, "-b", branch, repo["branch"])
        if res.returncode != 0:
            # Ветка уже существует — пересоздаём worktree из неё.
            res = _git(repo["path"], "worktree", "add", path, branch)
            if res.returncode != 0:
                raise RuntimeError((res.stderr or res.stdout or "integration worktree failed").strip()[-400:])
    if _git_output(path, "branch", "--show-current").strip() != branch:
        raise RuntimeError(f"unexpected integration branch: {path}")
    return path, branch


def _run_task_tests(task, team):
    """Запускает test_command команды в task-workspace; возвращает текст ошибки или ''."""
    command = ((team or {}).get("test_command") or "").strip()
    if not command:
        return ""
    env = dict(os.environ)
    env.update(_task_env(task))
    try:
        res = subprocess.run(
            ["bash", "-lc", command],
            cwd=_workspace_dir(task), env=env,
            capture_output=True, text=True, timeout=600,
        )
    except subprocess.TimeoutExpired:
        return "тесты превысили лимит времени (600 с)"
    if res.returncode != 0:
        return (res.stdout or "") + (res.stderr or "") or f"тесты завершились с кодом {res.returncode}"
    return ""


def _run_integration_impl(task_id):
    conn = db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        task = _one(conn, "SELECT * FROM tasks WHERE id=? AND status='integrating'", (task_id,))
        if not task or not conn.execute(
            "UPDATE integration_queue SET status='running', attempt=attempt+1, updated_at=? "
            "WHERE task_id=? AND status='queued'", (_now(), task_id),
        ).rowcount:
            return
        conn.commit()
    finally:
        conn.close()
    by_id, validators, prev_shas = {}, {}, {}
    merged, log_lines = [], []
    try:
        heads = _integration_heads(task)
        keys = list(heads)
        team = get_team(task["team_id"])
        for project in sorted({key.split('/', 1)[0] for key in keys}):
            by_id.update({r['id']: r for r in sync_repos(project)})
            validators[project] = project_manifest(project)[1]
        if (team.get("test_command") or "").strip():
            failure = _run_task_tests(task, team)
            if failure:
                _finish(task_id, "failed", "tests failed:\n" + failure[-2000:], expected_attempt=task["attempt"])
                return
        elif team.get("require_tests") and not any(validators.values()):
            _finish(task_id, "failed", "require_tests: задайте test_command в настройках команды", expected_attempt=task["attempt"])
            return
        scopes = {key: [_normalize_scope(s, task["project"]).split(":", 1)[1]
                       for s in json.loads(task["write_scopes"] or "[]")
                       if _normalize_scope(s, task["project"]).split(":", 1)[0] == key]
                  for key in keys}
        for key in keys:
            it_path, _branch = _integration_worktree(by_id[key])
            if _git_output(it_path, "status", "--porcelain"):
                raise RuntimeError(f"dirty integration worktree: {key}")
            prev_shas[key] = _git_output(it_path, "rev-parse", "HEAD").strip()
            src_branch = heads[key]
            try:
                res = subprocess.run(
                    ["git", "-C", it_path, "merge", "--no-ff", src_branch, "-m", f"integrate {task_id}"],
                    capture_output=True, text=True, timeout=INTEGRATION_MERGE_TIMEOUT,
                )
            except subprocess.TimeoutExpired:
                _git(it_path, "merge", "--abort")
                log_lines.append("merge timed out")
                _rollback(by_id, merged, prev_shas)
                _finish(task_id, "failed", "merge timeout:\n" + "\n".join(log_lines), expected_attempt=task["attempt"])
                return
            if res.returncode != 0:
                conflicted = _git_output(it_path, "diff", "--name-only", "--diff-filter=U").splitlines()
                _git(it_path, "merge", "--abort")
                log_lines.append(res.stderr or res.stdout or "merge failed")
                if conflicted:
                    log_lines.append("конфликты в: " + ", ".join(conflicted))
                _rollback(by_id, merged, prev_shas)
                _finish(task_id, "conflict", "merge conflict:\n" + "\n".join(log_lines), conflicted, expected_attempt=task["attempt"])
                return
            merged.append(key)
            log_lines.append(f"merged {key}: {src_branch}")
            allowed = scopes.get(key)
            if allowed:
                files = _git_output(it_path, "diff", "--no-renames", "--name-only", "-z", prev_shas[key], "HEAD", "--").split("\0")
                for name in files:
                    if name and not any(fnmatch.fnmatchcase(name, glob) for glob in allowed):
                        _rollback(by_id, merged, prev_shas)
                        _finish(task_id, "failed", f"merge touched files outside write scopes: {key}:{name}", expected_attempt=task["attempt"])
                        return
        for key in keys:
            repo = by_id[key]
            validate = validators[repo["project"]]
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
                _finish(task_id, "failed", "validation failed:\n" + "\n".join(log_lines), expected_attempt=task["attempt"])
                return
            log_lines.append(f"validated {key}")
        _finish(task_id, "integrated", "ok\n" + "\n".join(log_lines), expected_attempt=task["attempt"])
    except Exception as exc:  # noqa: BLE001
        _rollback(by_id, merged, prev_shas)
        _finish(task_id, "failed", f"integration error: {exc}", expected_attempt=task["attempt"])


def _run_integration(task_id):
    with _ORCHESTRATION_LOCK:
        return _run_integration_impl(task_id)


def _rollback(by_id, merged, prev_shas):
    for key in reversed(merged):
        repo = by_id.get(key)
        if not repo:
            continue
        it_path, _branch = _integration_worktree(repo)
        if prev_shas.get(key):
            _git(it_path, "reset", "--hard", prev_shas[key])


def _finish(task_id, status, log, conflicts=(), *, expected_attempt=None):
    conn = db()
    try:
        task = _one(conn, "SELECT team_id,attempt,status FROM tasks WHERE id=?", (task_id,))
        if (not task or task["status"] != "integrating"
                or (expected_attempt is not None and task["attempt"] != expected_attempt)):
            return
        conn.execute(
            "UPDATE integration_queue SET status=?, log=?, updated_at=? WHERE task_id=?",
            (status, log, _now(), task_id),
        )
        conn.execute(
            "UPDATE tasks SET status=?, conflicts=?, updated_at=? WHERE id=?",
            (status, "\n".join(conflicts), _now(), task_id),
        )
        _event(conn, task["team_id"], "integration", log[:1200], task_id)
        conn.commit()
    finally:
        conn.close()


def resume_integrations():
    """Вызывается один раз при старте единственного сервиса sessions."""
    conn = db()
    try:
        # Прерванное слияние могло затронуть часть репозиториев. Не повторяем
        # его вслепую: сохраняем worktree и указываем, что требуется проверка.
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("UPDATE tasks SET status='failed', updated_at=? WHERE status='integrating' "
                     "AND id IN (SELECT task_id FROM integration_queue WHERE status='running')", (_now(),))
        conn.execute("UPDATE integration_queue SET status='failed', log=?, updated_at=? WHERE status='running'",
                     ("Интеграция прервана. Проверьте ветки интеграции перед повтором.", _now()))
        pending = _one(conn, "SELECT 1 FROM integration_queue WHERE status='queued'")
        conn.commit()
    finally:
        conn.close()
    if pending:
        _ensure_worker()


def _integration_loop():
    while not _STOP.is_set():
        conn = db()
        try:
            item = _one(conn, "SELECT q.task_id FROM integration_queue q JOIN tasks t ON t.id=q.task_id "
                        "WHERE q.status='queued' AND t.status='integrating' ORDER BY q.updated_at, q.rowid LIMIT 1")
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


def workspaces_for_task(task_id):
    conn = db()
    try:
        return _rows(conn, "SELECT * FROM worktrees WHERE task_id=? ORDER BY repo_id", (task_id,))
    finally:
        conn.close()


def task_attempts(task_id):
    """История попыток задачи: причина отказа, результат, длительность."""
    conn = db()
    try:
        return _rows(conn, "SELECT * FROM task_attempts WHERE task_id=? ORDER BY attempt", (task_id,))
    finally:
        conn.close()


def _drop_worktree(path, repo_path, branch, task_id):
    """Удаляет один git-worktree задачи; не трогает работу, если ветки больше нет."""
    # Ветка должна быть именно веткой этой задачи, иначе worktree удалять нельзя.
    if os.path.isdir(os.path.join(path, ".git")):
        try:
            current = _git_output(path, "branch", "--show-current").strip()
        except RuntimeError:
            current = ""
        if current and current != branch:
            return
    _git(repo_path, "worktree", "remove", "--force", path)
    _git(repo_path, "branch", "-D", branch)
    shutil.rmtree(path, ignore_errors=True)


def _remove_worktrees(conn, task_id, now):
    rows = _rows(conn, "SELECT * FROM worktrees WHERE task_id=?", (task_id,))
    conn.execute("UPDATE worktrees SET finished_at=? WHERE task_id=?", (now, task_id))
    for wt in rows:
        repo_key = wt["repo_id"]
        repo = _one(conn, "SELECT * FROM repos WHERE id=?", (repo_key,))
        if repo:
            repo_path = os.path.join(PROJECTS_DIR, repo["project"], repo["dir"])
            _drop_worktree(wt["path"], repo_path, wt["branch"], task_id)
        else:
            shutil.rmtree(wt["path"], ignore_errors=True)
    # Каталог задачи убираем только когда внутри не осталось репозиториев.
    if rows:
        base = os.path.dirname(rows[0]["path"])
        while base and base.startswith(WORK_ROOT) and base != WORK_ROOT:
            try:
                if os.listdir(base):
                    break
                os.rmdir(base)
            except OSError:
                break
            base = os.path.dirname(base)


def prune_task(task_id):
    """Удаляет worktree и ветки завершённой задачи; безопасно для активных."""
    task = get_task(task_id)
    if not task:
        raise KeyError("task not found")
    if task["status"] in ("claimed", "working", "integrating"):
        raise ValueError("cannot prune active task")
    if not task["attempt"]:
        raise ValueError("task was never started; nothing to prune")
    with _transaction() as conn:
        _remove_worktrees(conn, task_id, _now())
        conn.execute("DELETE FROM worktrees WHERE task_id=?", (task_id,))
        conn.execute("UPDATE tasks SET base_commits='{}' WHERE id=?", (task_id,))
        _event(conn, task["team_id"], "pruned", "Worktree задачи удалены", task_id)
    return get_task(task_id)


def prune_events(team_id=None, *, keep_days=EVENTS_RETENTION_DAYS):
    """Удаляет события старше keep_days; без team_id — по всем командам."""
    cutoff = _now() - keep_days * 86400
    with _transaction() as conn:
        if team_id:
            conn.execute("DELETE FROM orchestration_events WHERE team_id=? AND created_at<?", (team_id, cutoff))
        else:
            conn.execute("DELETE FROM orchestration_events WHERE created_at<?", (cutoff,))
        return conn.execute("SELECT changes()").fetchone()[0]


def backup_info():
    """Метаданные основной базы teams.db и её бэкапа .bak."""
    def _stat(path):
        if not os.path.isfile(path):
            return {"exists": False, "size": 0, "mtime": 0}
        st = os.stat(path)
        return {"exists": True, "size": st.st_size, "mtime": int(st.st_mtime)}

    return {
        "db_path": DB_PATH,
        "backup_path": DB_PATH + ".bak",
        "db": _stat(DB_PATH),
        "backup": _stat(DB_PATH + ".bak"),
    }


def _create_backup_impl():
    """Создаёт консистентный снэпшот teams.db в teams.db.bak через VACUUM INTO."""
    target = DB_PATH + ".bak"
    tmp = target + ".tmp"
    os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
    if os.path.exists(tmp):
        os.unlink(tmp)
    conn = db()
    try:
        conn.execute("VACUUM INTO ?", (tmp,))
    finally:
        conn.close()
    os.replace(tmp, target)
    return backup_info()


def create_backup():
    with _ORCHESTRATION_LOCK:
        return _create_backup_impl()


def _restore_backup_impl(raw_bytes):
    """Валидирует загруженный SQLite-файл и атомарно заменяет teams.db."""
    if not raw_bytes or len(raw_bytes) < 16 or not raw_bytes.startswith(b"SQLite format 3\x00"):
        raise ValueError("Файл не является базой данных SQLite")
    db_dir = os.path.dirname(DB_PATH) or "."
    os.makedirs(db_dir, exist_ok=True)
    tmp = DB_PATH + ".restore.tmp"
    try:
        with open(tmp, "wb") as fh:
            fh.write(raw_bytes)
        check = sqlite3.connect(tmp)
        try:
            integrity = check.execute("PRAGMA quick_check").fetchone()
            if not integrity or integrity[0] != "ok":
                raise ValueError("Повреждённый файл SQLite")
            tables = {
                row[0]
                for row in check.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            if not {"teams", "tasks"}.issubset(tables):
                raise ValueError("В базе отсутствуют таблицы teams/tasks")
        finally:
            check.close()
        if os.path.isfile(DB_PATH):
            try:
                create_backup()
            except (OSError, sqlite3.Error):
                pass
        with _LOCK:
            os.replace(tmp, DB_PATH)
            for suffix in ("-wal", "-shm"):
                sidecar = DB_PATH + suffix
                if os.path.exists(sidecar):
                    try:
                        os.unlink(sidecar)
                    except OSError:
                        pass
        # Применяем актуальные миграции на восстановленной базе.
        conn = db()
        conn.close()
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass
    return backup_info()


def restore_backup(raw_bytes):
    """Restore while no integration worker can mutate the database."""
    with _ORCHESTRATION_LOCK:
        return _restore_backup_impl(raw_bytes)


def _backup_loop(interval=3600):
    """Периодический консистентный снэпшот teams.db через VACUUM INTO."""
    while not _STOP.is_set():
        _STOP.wait(interval)
        try:
            create_backup()
        except (OSError, sqlite3.Error):
            pass


def start_backup(interval=3600):
    """Запускает фоновый снэпшот SQLite (идемпотентно)."""
    global _BACKUP_THREAD
    with _LOCK:
        if _BACKUP_THREAD and _BACKUP_THREAD.is_alive():
            return
        _BACKUP_THREAD = threading.Thread(target=_backup_loop, args=(interval,), name="teams-backup", daemon=True)
        _BACKUP_THREAD.start()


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


def team_stats(team_id):
    """Сводные метрики команды: статусы, роли, инструменты, модели, попытки, длительность."""
    conn = db()
    try:
        statuses = dict(conn.execute(
            "SELECT status, COUNT(*) FROM tasks WHERE team_id=? GROUP BY status", (team_id,),
        ).fetchall())
        roles = dict(conn.execute(
            "SELECT role, COUNT(*) FROM tasks WHERE team_id=? AND role!='' GROUP BY role", (team_id,),
        ).fetchall())
        tools = dict(conn.execute(
            "SELECT tool, COUNT(*) FROM tasks WHERE team_id=? AND tool!='' GROUP BY tool", (team_id,),
        ).fetchall())
        models = dict(conn.execute(
            "SELECT model, COUNT(*) FROM tasks WHERE team_id=? AND model!='' GROUP BY model", (team_id,),
        ).fetchall())
        attempt_statuses = dict(conn.execute(
            "SELECT a.status, COUNT(*) FROM task_attempts a "
            "JOIN tasks t ON t.id=a.task_id WHERE t.team_id=? GROUP BY a.status",
            (team_id,),
        ).fetchall())
        total_attempts = sum(attempt_statuses.values())
        attempts = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(a.finished_at-a.started_at),0) FROM task_attempts a "
            "JOIN tasks t ON t.id=a.task_id WHERE t.team_id=? AND a.started_at>0 AND a.finished_at>0",
            (team_id,),
        ).fetchone()
        total_duration = int(attempts[1] or 0)
        avg = round(total_duration / attempts[0]) if attempts[0] else 0
        return {
            "total_tasks": sum(statuses.values()),
            "statuses": statuses,
            "roles": roles,
            "tools": tools,
            "models": models,
            "total_attempts": total_attempts,
            "attempt_statuses": attempt_statuses,
            "finished_attempts": attempts[0],
            "total_duration_seconds": total_duration,
            "avg_attempt_seconds": avg,
        }
    finally:
        conn.close()
