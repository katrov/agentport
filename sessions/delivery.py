"""Git provider delivery for completed orchestration tasks."""
import json
import shutil
import subprocess
import time
from contextlib import closing

import orchestrator as store

_SCHEMA = """
CREATE TABLE IF NOT EXISTS task_deliveries (
  id TEXT PRIMARY KEY,
  task_id TEXT NOT NULL,
  repo_id TEXT NOT NULL,
  provider TEXT NOT NULL,
  branch TEXT NOT NULL,
  base_branch TEXT NOT NULL,
  url TEXT DEFAULT '',
  state TEXT NOT NULL DEFAULT 'published',
  checks TEXT DEFAULT '{}',
  log TEXT DEFAULT '',
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL,
  UNIQUE(task_id, repo_id)
);
CREATE INDEX IF NOT EXISTS deliveries_by_task ON task_deliveries(task_id, updated_at);
"""


def _now():
    return int(time.time())


def _ensure_schema():
    conn = store.db()
    try:
        conn.executescript(_SCHEMA)
        conn.commit()
    finally:
        conn.close()


def _id():
    return "dl-" + __import__("secrets").token_hex(4)


def _one(conn, sql, args=()):
    row = conn.execute(sql, args).fetchone()
    return dict(row) if row else None


def list_deliveries(task_id=None):
    _ensure_schema()
    with closing(store.db()) as conn:
        if task_id:
            rows = [dict(row) for row in conn.execute(
                "SELECT * FROM task_deliveries WHERE task_id=? ORDER BY updated_at DESC", (task_id,)
            )]
        else:
            rows = [dict(row) for row in conn.execute(
                "SELECT * FROM task_deliveries ORDER BY updated_at DESC"
            )]
    for row in rows:
        row["checks"] = json.loads(row["checks"] or "{}")
    return rows


def _run(command, cwd, timeout=120):
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=timeout)


def publish(task_id, repo_id, provider, base_branch="", title="", body="", draft=False):
    _ensure_schema()
    task = store.get_task(task_id)
    if not task:
        raise KeyError("task not found")
    if task["status"] not in ("done", "integrated"):
        raise ValueError("only completed tasks can be delivered")
    if provider not in ("github", "gitlab"):
        raise ValueError("provider must be github or gitlab")
    worktrees = {row["repo_id"]: row for row in store.workspaces_for_task(task_id)}
    wt = worktrees.get(repo_id)
    if not wt:
        raise ValueError("unknown task repository")
    binary = "gh" if provider == "github" else "glab"
    if not shutil.which(binary):
        raise RuntimeError(f"{binary} is not installed")
    branch = wt["branch"]
    base_branch = (base_branch or task.get("base_branch") or "main").strip()
    title = (title or task["title"]).strip()[:200]
    body = (body or task.get("result") or task.get("brief") or "").strip()[:12000]
    push = _run(["git", "push", "--set-upstream", "origin", branch], wt["path"], timeout=180)
    if push.returncode:
        raise RuntimeError((push.stderr or push.stdout or "git push failed").strip()[-2000:])
    if provider == "github":
        command = [binary, "pr", "create", "--head", branch, "--base", base_branch,
                   "--title", title, "--body", body]
        if draft:
            command.append("--draft")
    else:
        command = [binary, "mr", "create", "--source-branch", branch, "--target-branch", base_branch,
                   "--title", title, "--description", body, "--yes"]
        if draft:
            command.extend(["--draft"])
    result = _run(command, wt["path"], timeout=180)
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout or f"{binary} create failed").strip()[-4000:])
    url = (result.stdout or "").strip().splitlines()[-1] if (result.stdout or "").strip() else ""
    now = _now()
    delivery_id = _id()
    with store._transaction() as conn:
        conn.execute(
            "INSERT INTO task_deliveries(id,task_id,repo_id,provider,branch,base_branch,url,state,log,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(task_id,repo_id) DO UPDATE SET provider=excluded.provider,"
            "branch=excluded.branch,base_branch=excluded.base_branch,url=excluded.url,state='published',log=excluded.log,updated_at=excluded.updated_at",
            (delivery_id, task_id, repo_id, provider, branch, base_branch, url, "published",
             (push.stdout or "")[-2000:] + (result.stdout or "")[-4000:], now, now),
        )
        store._event(conn, task["team_id"], "delivery", f"{provider} delivery published: {url or branch}", task_id)
    return next(row for row in list_deliveries(task_id) if row["repo_id"] == repo_id)


def refresh(delivery_id):
    _ensure_schema()
    with closing(store.db()) as conn:
        delivery = _one(conn, "SELECT * FROM task_deliveries WHERE id=?", (delivery_id,))
    if not delivery:
        raise KeyError("delivery not found")
    binary = "gh" if delivery["provider"] == "github" else "glab"
    if not shutil.which(binary):
        raise RuntimeError(f"{binary} is not installed")
    task = store.get_task(delivery["task_id"])
    worktrees = {row["repo_id"]: row for row in store.workspaces_for_task(delivery["task_id"])}
    wt = worktrees.get(delivery["repo_id"])
    if not task or not wt:
        raise ValueError("delivery worktree is unavailable")
    if delivery["provider"] == "github":
        result = _run([binary, "pr", "view", delivery["url"], "--json", "state,url,statusCheckRollup,reviewDecision"], wt["path"])
    else:
        result = _run([binary, "mr", "view", delivery["url"], "--output", "json"], wt["path"])
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout or "provider query failed").strip()[-2000:])
    try:
        checks = json.loads(result.stdout or "{}")
    except ValueError:
        checks = {"raw": (result.stdout or "")[-4000:]}
    state = str(checks.get("state") or checks.get("status") or delivery["state"]).lower()
    with store._transaction() as conn:
        conn.execute("UPDATE task_deliveries SET state=?,checks=?,updated_at=? WHERE id=?",
                     (state, json.dumps(checks, ensure_ascii=False), _now(), delivery_id))
    return next(row for row in list_deliveries(task["id"]) if row["id"] == delivery_id)
