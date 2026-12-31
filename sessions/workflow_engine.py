"""Durable declarative workflows built on top of the orchestration task DAG.

A workflow owns a sequence of stages. Each stage can fan out over an explicit
item list; the next stage is created only after all predecessor tasks finish,
so predecessor summaries become a structured handoff rather than prompt-only
state. SQLite remains the source of truth and the scheduler calls tick().
"""
import json
import re
import time
import uuid
from contextlib import closing

import orchestrator as store

_WORKFLOW_SCHEMA = """
CREATE TABLE IF NOT EXISTS workflows (
  id TEXT PRIMARY KEY,
  team_id TEXT NOT NULL,
  name TEXT NOT NULL,
  definition TEXT NOT NULL,
  enabled INTEGER DEFAULT 1,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL,
  UNIQUE(team_id, name)
);
CREATE TABLE IF NOT EXISTS workflow_runs (
  id TEXT PRIMARY KEY,
  workflow_id TEXT NOT NULL,
  team_id TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'running',
  input TEXT DEFAULT '{}',
  output TEXT DEFAULT '{}',
  error TEXT DEFAULT '',
  started_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL,
  finished_at INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS workflow_stages (
  id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  stage_id TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending',
  task_ids TEXT DEFAULT '[]',
  output TEXT DEFAULT '{}',
  error TEXT DEFAULT '',
  started_at INTEGER DEFAULT 0,
  finished_at INTEGER DEFAULT 0,
  UNIQUE(run_id, stage_id)
);
CREATE INDEX IF NOT EXISTS workflow_runs_by_team ON workflow_runs(team_id, updated_at);
CREATE INDEX IF NOT EXISTS workflow_stages_by_run ON workflow_stages(run_id, stage_id);
"""

_ID_RE = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")
_TERMINAL = {"done", "integrated"}
_FAILURE = {"failed", "cancelled", "conflict"}


def _now():
    return int(time.time())


def _ensure_schema():
    conn = store.db()
    try:
        conn.executescript(_WORKFLOW_SCHEMA)
        conn.commit()
    finally:
        conn.close()


def _row(conn, sql, args=()):
    value = conn.execute(sql, args).fetchone()
    return dict(value) if value else None


def _rows(conn, sql, args=()):
    return [dict(row) for row in conn.execute(sql, args).fetchall()]


def _id(prefix):
    return prefix + uuid.uuid4().hex[:8]


def _text(value, label, maximum=200):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError(f"bad {label}")
    return value.strip()


def _normalise_definition(definition):
    if isinstance(definition, str):
        try:
            definition = json.loads(definition)
        except ValueError as exc:
            raise ValueError("definition must be valid JSON") from exc
    if not isinstance(definition, dict) or not isinstance(definition.get("stages"), list):
        raise ValueError("definition.stages must be a list")
    stages = []
    ids = set()
    for raw in definition["stages"]:
        if not isinstance(raw, dict):
            raise ValueError("each workflow stage must be an object")
        stage_id = _text(raw.get("id", ""), "stage id", 64).lower()
        if not _ID_RE.fullmatch(stage_id) or stage_id in ids:
            raise ValueError(f"bad or duplicate stage id: {stage_id}")
        ids.add(stage_id)
        deps = raw.get("depends_on", [])
        if isinstance(deps, str):
            deps = [deps]
        if not isinstance(deps, list) or not all(isinstance(dep, str) for dep in deps):
            raise ValueError(f"bad dependencies for stage {stage_id}")
        items = raw.get("items", [None])
        if not isinstance(items, list) or not items or len(items) > 256:
            raise ValueError(f"items for stage {stage_id} must contain 1..256 entries")
        if not all(item is None or isinstance(item, (str, int, float, bool, dict)) for item in items):
            raise ValueError(f"bad item in stage {stage_id}")
        role = raw.get("role", "")
        if not isinstance(role, str) or len(role) > 80:
            raise ValueError(f"bad role for stage {stage_id}")
        priority = raw.get("priority", 2)
        if type(priority) is not int or not 0 <= priority <= 3:
            raise ValueError(f"bad priority for stage {stage_id}")
        stages.append({
            "id": stage_id,
            "title": _text(raw.get("title") or stage_id, "stage title", 200),
            "brief": str(raw.get("brief") or "")[:4000],
            "role": role.strip(),
            "priority": priority,
            "items": items,
            "repos": raw.get("repos"),
            "write_scopes": raw.get("write_scopes"),
            "depends_on": list(dict.fromkeys(deps)),
        })
    for stage in stages:
        if any(dep not in ids or dep == stage["id"] for dep in stage["depends_on"]):
            raise ValueError(f"unknown or self dependency in stage {stage['id']}")
    # A stage graph must be acyclic. This also protects tick() from a dead run.
    visiting, visited = set(), set()
    by_id = {stage["id"]: stage for stage in stages}

    def visit(stage_id):
        if stage_id in visiting:
            raise ValueError("cyclic workflow stages")
        if stage_id in visited:
            return
        visiting.add(stage_id)
        for dep in by_id[stage_id]["depends_on"]:
            visit(dep)
        visiting.remove(stage_id)
        visited.add(stage_id)

    for stage in stages:
        visit(stage["id"])
    return {"version": 1, "stages": stages}


def create_workflow(team_id, name, definition, enabled=True):
    _ensure_schema()
    if not store.get_team(team_id):
        raise KeyError("team not found")
    name = _text(name, "workflow name", 120)
    definition = _normalise_definition(definition)
    if not isinstance(enabled, bool):
        raise ValueError("enabled must be boolean")
    now = _now()
    workflow_id = _id("wf-")
    with store._transaction() as conn:
        if _row(conn, "SELECT id FROM workflows WHERE team_id=? AND name=?", (team_id, name)):
            raise ValueError("workflow exists")
        conn.execute(
            "INSERT INTO workflows(id,team_id,name,definition,enabled,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
            (workflow_id, team_id, name, json.dumps(definition, ensure_ascii=False), int(enabled), now, now),
        )
    return get_workflow(workflow_id)


def get_workflow(workflow_id):
    _ensure_schema()
    with closing(store.db()) as conn:
        row = _row(conn, "SELECT * FROM workflows WHERE id=?", (workflow_id,))
    if row:
        row["definition"] = json.loads(row["definition"])
    return row


def list_workflows(team_id=None):
    _ensure_schema()
    with closing(store.db()) as conn:
        sql, args = "SELECT * FROM workflows", []
        if team_id:
            sql += " WHERE team_id=?"
            args.append(team_id)
        sql += " ORDER BY updated_at DESC"
        rows = _rows(conn, sql, args)
    for row in rows:
        row["definition"] = json.loads(row["definition"])
    return rows


def _run_view(conn, row):
    if not row:
        return None
    stages = _rows(conn, "SELECT * FROM workflow_stages WHERE run_id=? ORDER BY rowid", (row["id"],))
    for stage in stages:
        stage["task_ids"] = json.loads(stage["task_ids"] or "[]")
        stage["output"] = json.loads(stage["output"] or "{}")
    row["input"] = json.loads(row["input"] or "{}")
    row["output"] = json.loads(row["output"] or "{}")
    row["stages"] = stages
    return row


def get_run(run_id):
    _ensure_schema()
    with closing(store.db()) as conn:
        return _run_view(conn, _row(conn, "SELECT * FROM workflow_runs WHERE id=?", (run_id,)))


def list_runs(workflow_id=None, team_id=None):
    _ensure_schema()
    with closing(store.db()) as conn:
        clauses, args = [], []
        if workflow_id:
            clauses.append("workflow_id=?")
            args.append(workflow_id)
        if team_id:
            clauses.append("team_id=?")
            args.append(team_id)
        sql = "SELECT * FROM workflow_runs" + (" WHERE " + " AND ".join(clauses) if clauses else "")
        sql += " ORDER BY started_at DESC"
        rows = _rows(conn, sql, args)
        return [_run_view(conn, row) for row in rows]


def _ready_stages(definition, completed):
    return [stage for stage in definition["stages"]
            if stage["id"] not in completed and all(dep in completed for dep in stage["depends_on"])]


def _create_stage_tasks(workflow, stage, previous_outputs):
    prior = "\n\nStructured outputs from predecessor stages:\n" + json.dumps(previous_outputs, ensure_ascii=False, indent=2)
    task_ids = []
    for index, item in enumerate(stage["items"], 1):
        item_text = "" if item is None else json.dumps(item, ensure_ascii=False) if isinstance(item, (dict, list)) else str(item)
        title = stage["title"].replace("{item}", item_text or str(index))
        brief = stage["brief"].replace("{item}", item_text or str(index)) + prior
        task = store.create_task(
            workflow["team_id"], title, brief=brief, repos=stage.get("repos"),
            write_scopes=stage.get("write_scopes"), role=stage["role"], priority=stage["priority"],
        )
        task_ids.append(task["id"])
    now = _now()
    with store._transaction() as conn:
        conn.execute(
            "UPDATE workflow_stages SET status='running',task_ids=?,started_at=? WHERE id=?",
            (json.dumps(task_ids), now, stage["_row_id"]),
        )
    return task_ids


def run_workflow(workflow_id, input_data=None):
    workflow = get_workflow(workflow_id)
    if not workflow:
        raise KeyError("workflow not found")
    if not workflow["enabled"]:
        raise ValueError("workflow disabled")
    if input_data is None:
        input_data = {}
    if not isinstance(input_data, dict):
        raise ValueError("input must be an object")
    now = _now()
    run_id = _id("wfr-")
    definition = workflow["definition"]
    with store._transaction() as conn:
        conn.execute(
            "INSERT INTO workflow_runs(id,workflow_id,team_id,input,started_at,updated_at) VALUES(?,?,?,?,?,?)",
            (run_id, workflow_id, workflow["team_id"], json.dumps(input_data), now, now),
        )
        for stage in definition["stages"]:
            conn.execute(
                "INSERT INTO workflow_stages(id,run_id,stage_id) VALUES(?,?,?)",
                (_id("wfs-"), run_id, stage["id"]),
            )
        rows = _rows(conn, "SELECT * FROM workflow_stages WHERE run_id=?", (run_id,))
    by_stage = {row["stage_id"]: row for row in rows}
    for stage in definition["stages"]:
        stage["_row_id"] = by_stage[stage["id"]]["id"]
    first = _ready_stages(definition, set())
    if not first:
        raise ValueError("workflow has no initial stage")
    for stage in first:
        _create_stage_tasks(workflow, stage, {"input": input_data})
    if not store.latest_run(workflow["team_id"]):
        store.control_run(workflow["team_id"], "run")
    else:
        latest = store.latest_run(workflow["team_id"])
        if latest["finished_at"] is not None:
            store.control_run(workflow["team_id"], "run")
    return get_run(run_id)


def _stage_tasks(stage):
    task_ids = stage["task_ids"] if isinstance(stage["task_ids"], list) else json.loads(stage["task_ids"] or "[]")
    return [store.get_task(task_id) for task_id in task_ids]


def _stage_output(tasks):
    values = []
    for task in tasks:
        if not task:
            continue
        raw = task.get("result") or ""
        try:
            values.append(json.loads(raw))
        except (TypeError, ValueError):
            values.append({"task_id": task["id"], "summary": raw})
    return {"tasks": values}


def tick():
    """Advance durable workflow stages; safe to call from every scheduler tick."""
    _ensure_schema()
    with closing(store.db()) as conn:
        runs = _rows(conn, "SELECT * FROM workflow_runs WHERE status='running'")
    for run in runs:
        workflow = get_workflow(run["workflow_id"])
        if not workflow:
            _finish(run["id"], "failed", "workflow definition was deleted")
            continue
        current = get_run(run["id"])
        if not current:
            _finish(run["id"], "failed", "workflow run disappeared")
            continue
        completed = set()
        failed = None
        for stage in current["stages"]:
            if stage["status"] == "completed":
                completed.add(stage["stage_id"])
                continue
            if stage["status"] != "running":
                continue
            tasks = _stage_tasks(stage)
            if any(task and task["status"] in _FAILURE for task in tasks):
                failed = f"stage {stage['stage_id']} failed"
                break
            if tasks and all(task and task["status"] in _TERMINAL for task in tasks):
                output = _stage_output(tasks)
                with store._transaction() as conn:
                    now = _now()
                    conn.execute("UPDATE workflow_stages SET status='completed',output=?,finished_at=? WHERE id=?",
                                 (json.dumps(output, ensure_ascii=False), now, stage["id"]))
                    conn.execute("UPDATE workflow_runs SET updated_at=? WHERE id=?", (now, run["id"]))
                completed.add(stage["stage_id"])
        if failed:
            _finish(run["id"], "failed", failed)
            continue
        current = get_run(run["id"])
        if not current:
            continue
        outputs = {stage["stage_id"]: stage["output"] for stage in current["stages"] if stage["status"] == "completed"}
        definition = workflow["definition"]
        stage_rows = {stage["stage_id"]: stage for stage in current["stages"]}
        for stage in _ready_stages(definition, set(outputs)):
            row = stage_rows[stage["id"]]
            if row["status"] == "pending":
                stage["_row_id"] = row["id"]
                _create_stage_tasks(workflow, stage, outputs)
        current = get_run(run["id"])
        if current and current["stages"] and all(stage["status"] == "completed" for stage in current["stages"]):
            _finish(run["id"], "completed", "")


def _finish(run_id, status, error):
    with store._transaction() as conn:
        now = _now()
        conn.execute("UPDATE workflow_runs SET status=?,error=?,updated_at=?,finished_at=? WHERE id=? AND status='running'",
                     (status, error, now, now, run_id))


def cancel_run(run_id):
    run = get_run(run_id)
    if not run:
        raise KeyError("workflow run not found")
    for stage in run["stages"]:
        for task in _stage_tasks(stage):
            if task and task["status"] in ("queued", "claimed", "working"):
                store.cancel_task(task["id"])
    _finish(run_id, "cancelled", "cancelled by user")
    return get_run(run_id)
