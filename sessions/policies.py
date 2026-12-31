"""Team-level policy-as-code checks for orchestration admission."""
import fnmatch
import json
from contextlib import closing

import orchestrator as store

_SCHEMA = """
CREATE TABLE IF NOT EXISTS team_policies (
  team_id TEXT PRIMARY KEY,
  policy TEXT NOT NULL DEFAULT '{}',
  updated_at INTEGER NOT NULL
);
"""

_DEFAULT = {
    "allowed_tools": [],
    "allowed_roles": [],
    "max_priority": 3,
    "required_scopes": [],
}


def _now():
    return store._now()


def _ensure_schema():
    conn = store.db()
    try:
        conn.executescript(_SCHEMA)
        conn.commit()
    finally:
        conn.close()


def _normalise(policy):
    if not isinstance(policy, dict):
        raise ValueError("policy must be an object")
    out = dict(_DEFAULT)
    out.update(policy)
    for key in ("allowed_tools", "allowed_roles", "required_scopes"):
        if not isinstance(out[key], list) or not all(isinstance(value, str) and value.strip() for value in out[key]):
            raise ValueError(f"{key} must be a list of non-empty strings")
        out[key] = list(dict.fromkeys(value.strip() for value in out[key]))
    if type(out["max_priority"]) is not int or not 0 <= out["max_priority"] <= 3:
        raise ValueError("max_priority must be 0..3")
    return out


def get(team_id):
    _ensure_schema()
    with closing(store.db()) as conn:
        row = conn.execute("SELECT policy FROM team_policies WHERE team_id=?", (team_id,)).fetchone()
    if not row:
        return dict(_DEFAULT)
    return _normalise(json.loads(row[0]))


def set_policy(team_id, policy):
    if not store.get_team(team_id):
        raise KeyError("team not found")
    _ensure_schema()
    policy = _normalise(policy)
    with store._transaction() as conn:
        conn.execute(
            "INSERT INTO team_policies(team_id,policy,updated_at) VALUES(?,?,?) "
            "ON CONFLICT(team_id) DO UPDATE SET policy=excluded.policy,updated_at=excluded.updated_at",
            (team_id, json.dumps(policy, ensure_ascii=False), _now()),
        )
        store._event(conn, team_id, "policy", "Политика команды изменена")
    return policy


def check_task(team_id, role, priority, write_scopes):
    policy = get(team_id)
    if priority > policy["max_priority"]:
        raise ValueError("task priority is blocked by team policy")
    if policy["allowed_roles"] and role and role.casefold() not in {value.casefold() for value in policy["allowed_roles"]}:
        raise ValueError("task role is blocked by team policy")
    if policy["required_scopes"]:
        scopes = write_scopes or []
        if not scopes or not all(any(fnmatch.fnmatchcase(scope, pattern) for pattern in policy["required_scopes"]) for scope in scopes):
            raise ValueError("write scopes are blocked by team policy")


def check_assignment(team_id, tool, role):
    policy = get(team_id)
    if policy["allowed_tools"] and tool not in policy["allowed_tools"]:
        raise ValueError("tool is blocked by team policy")
    if policy["allowed_roles"] and role and role.casefold() not in {value.casefold() for value in policy["allowed_roles"]}:
        raise ValueError("member role is blocked by team policy")
