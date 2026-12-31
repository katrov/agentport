"""Interval schedules for durable workflows."""
import time
import uuid
from contextlib import closing

import orchestrator as store
import workflow_engine

_SCHEMA = """
CREATE TABLE IF NOT EXISTS workflow_schedules (
  id TEXT PRIMARY KEY,
  workflow_id TEXT NOT NULL,
  interval_seconds INTEGER NOT NULL,
  next_run_at INTEGER NOT NULL,
  enabled INTEGER DEFAULT 1,
  last_run_id TEXT DEFAULT '',
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS schedules_due ON workflow_schedules(enabled, next_run_at);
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


def _rows(conn, sql, args=()):
    return [dict(row) for row in conn.execute(sql, args).fetchall()]


def _one(conn, sql, args=()):
    row = conn.execute(sql, args).fetchone()
    return dict(row) if row else None


def create(workflow_id, interval_seconds, first_run_at=None):
    _ensure_schema()
    workflow = workflow_engine.get_workflow(workflow_id)
    if not workflow:
        raise KeyError("workflow not found")
    if type(interval_seconds) is not int or not 60 <= interval_seconds <= 31_536_000:
        raise ValueError("interval_seconds must be 60..31536000")
    now = _now()
    next_run = now + interval_seconds if first_run_at is None else int(first_run_at)
    if next_run < now:
        raise ValueError("first_run_at must be in the future")
    schedule_id = "sch-" + uuid.uuid4().hex[:8]
    with store._transaction() as conn:
        conn.execute(
            "INSERT INTO workflow_schedules(id,workflow_id,interval_seconds,next_run_at,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?)",
            (schedule_id, workflow_id, interval_seconds, next_run, now, now),
        )
    return get(schedule_id)


def get(schedule_id):
    _ensure_schema()
    with closing(store.db()) as conn:
        return _one(conn, "SELECT * FROM workflow_schedules WHERE id=?", (schedule_id,))


def list_schedules(workflow_id=None):
    _ensure_schema()
    with closing(store.db()) as conn:
        if workflow_id:
            return _rows(conn, "SELECT * FROM workflow_schedules WHERE workflow_id=? ORDER BY next_run_at", (workflow_id,))
        return _rows(conn, "SELECT * FROM workflow_schedules ORDER BY next_run_at")


def set_enabled(schedule_id, enabled):
    if not isinstance(enabled, bool):
        raise ValueError("enabled must be boolean")
    with store._transaction() as conn:
        if not _one(conn, "SELECT id FROM workflow_schedules WHERE id=?", (schedule_id,)):
            raise KeyError("schedule not found")
        conn.execute("UPDATE workflow_schedules SET enabled=?,updated_at=? WHERE id=?",
                     (int(enabled), _now(), schedule_id))
    return get(schedule_id)


def tick():
    _ensure_schema()
    now = _now()
    with closing(store.db()) as conn:
        due = _rows(conn, "SELECT * FROM workflow_schedules WHERE enabled=1 AND next_run_at<=? ORDER BY next_run_at", (now,))
    for schedule in due:
        try:
            run = workflow_engine.run_workflow(schedule["workflow_id"], {})
            if not run:
                raise RuntimeError("workflow run was not created")
            with store._transaction() as conn:
                current = _one(conn, "SELECT * FROM workflow_schedules WHERE id=?", (schedule["id"],))
                if current:
                    next_run = max(now + 1, current["next_run_at"] + current["interval_seconds"])
                    conn.execute("UPDATE workflow_schedules SET next_run_at=?,last_run_id=?,updated_at=? WHERE id=?",
                                 (next_run, run["id"], _now(), schedule["id"]))
        except (KeyError, ValueError, RuntimeError) as exc:
            # Keep the schedule durable and retry on the next interval. The
            # error is visible to operators through the scheduler log.
            with store._transaction() as conn:
                conn.execute("UPDATE workflow_schedules SET next_run_at=?,updated_at=? WHERE id=?",
                             (now + schedule["interval_seconds"], _now(), schedule["id"]))
            print(f"workflow schedule {schedule['id']} failed: {exc}", flush=True)
