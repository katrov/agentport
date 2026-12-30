#!/usr/bin/env python3
"""Каталог моделей по инструментам AgentPort.

Для инструментов с собственным списком моделей (Cursor, Codex, OpenCode)
список запрашивается у CLI и кешируется. Для остальных возвращается
только «по умолчанию». Значение модели — это то, что принимает `--model`
соответствующего инструмента.
"""
import json
import os
import re
import subprocess
import tempfile
import threading
import time

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
DEFAULT_MODEL = {"id": "", "label": "По умолчанию"}
CACHE_TTL = 300
ERROR_TTL = 30

# Инструменты, которым можно передать --model при запуске сессии.
MODEL_TOOLS = {
    "claude", "glm", "codex", "cursor-agent", "grok", "qwen",
    "kimi", "gigachat", "opencode", "omp",
}

# Статические алиасы, которые документирует сам CLI.
STATIC_MODELS = {
    "claude": [
        ("fable", "Claude Fable"),
        ("opus", "Claude Opus"),
        ("sonnet", "Claude Sonnet"),
    ],
}

_cache = {}
_lock = threading.Lock()


def _run(args, timeout=25, env=None):
    res = subprocess.run(
        args, capture_output=True, text=True, timeout=timeout, env=env,
    )
    if res.returncode != 0:
        detail = (res.stderr or res.stdout or "command failed").strip()
        raise RuntimeError(detail[-300:])
    return res.stdout


def _clean(value):
    value = ANSI_RE.sub("", str(value or ""))
    return value.replace("\u200b", "").strip()


def _cursor_models():
    out = _run(["cursor-agent", "--list-models"])
    models = []
    for raw in out.splitlines():
        line = _clean(raw)
        if not line or line.lower().startswith("available models"):
            continue
        if " - " in line:
            model_id, label = line.split(" - ", 1)
        else:
            model_id, label = line, line
        model_id, label = model_id.strip(), label.strip()
        if model_id:
            models.append({"id": model_id, "label": label or model_id})
    return models


def _grok_models():
    out = _run(["grok", "models"])
    models = []
    for raw in out.splitlines():
        line = _clean(raw)
        match = re.match(r"^[*-]\s+(\S+)(?:\s+\(default\))?$", line)
        if match:
            mid = match.group(1)
            models.append({"id": mid, "label": mid})
    return models


def _codex_models():
    out = _run(["codex", "debug", "models"], timeout=40)
    start = out.find("{")
    if start < 0:
        raise RuntimeError("codex: no model catalog JSON")
    data = json.loads(out[start:])
    models = []
    for item in data.get("models", []):
        if not isinstance(item, dict):
            continue
        visibility = item.get("visibility")
        if visibility is not None and visibility != "list":
            continue
        slug = item.get("slug") or item.get("id")
        if not slug:
            continue
        models.append({
            "id": str(slug),
            "label": str(item.get("display_name") or slug),
        })
    return models


def _opencode_models():
    env = os.environ.copy()
    try:
        out = _run(["opencode", "models"], timeout=40, env=env)
    except RuntimeError:
        # В некоторых окружениях opencode не может писать свой лог в
        # ~/.local/share/opencode. Для списка моделей достаточно временного
        # XDG-каталога; конфигурация провайдеров при этом может быть не видна.
        tmp = tempfile.mkdtemp(prefix="agentport-opencode-")
        env["XDG_DATA_HOME"] = tmp
        out = _run(["opencode", "models"], timeout=40, env=env)
    models = []
    for raw in out.splitlines():
        line = _clean(raw)
        if not line or " " in line or "/" not in line:
            continue
        models.append({"id": line, "label": line})
    return models


def _discover(tool):
    if tool == "cursor-agent":
        return _cursor_models(), "discovered"
    if tool == "grok":
        return _grok_models(), "discovered"
    if tool == "codex":
        return _codex_models(), "discovered"
    if tool == "opencode":
        return _opencode_models(), "discovered"
    if tool in STATIC_MODELS:
        return [{"id": mid, "label": label} for mid, label in STATIC_MODELS[tool]], "static"
    return [], "default"


def models_for(tool):
    """Возвращает {"tool","models","source","error"}; всегда с default-опцией."""
    tool = (tool or "").strip().lower()
    if tool not in MODEL_TOOLS:
        return {
            "tool": tool,
            "models": [dict(DEFAULT_MODEL)],
            "source": "default",
            "error": None,
        }
    now = time.time()
    with _lock:
        cached = _cache.get(tool)
    if cached and now - cached[0] < cached[2]:
        return cached[1]
    models, source, error = [], "default", None
    try:
        models, source = _discover(tool)
    except Exception as exc:  # noqa: BLE001
        error = str(exc)
    seen, unique = set(), []
    for item in models:
        mid = str(item.get("id") or "").strip()
        if not mid or mid in seen:
            continue
        seen.add(mid)
        unique.append({"id": mid, "label": str(item.get("label") or mid)})
    result = {
        "tool": tool,
        "models": [dict(DEFAULT_MODEL)] + unique,
        "source": source if unique else "default",
        "error": error,
    }
    with _lock:
        _cache[tool] = (now, result, CACHE_TTL if unique else ERROR_TTL)
    return result


def valid_model(tool, model):
    """Пустая модель = default. Непустая должна быть в списке инструмента."""
    model = (model or "").strip()
    if not model:
        return True
    tool = (tool or "").strip().lower()
    if tool not in MODEL_TOOLS:
        return False
    data = models_for(tool)
    return any(item["id"] == model for item in data["models"])


def model_arguments(tool, model):
    """Аргументы командной строки для --model (или [])."""
    model = (model or "").strip()
    tool = (tool or "").strip().lower()
    if not model or tool not in MODEL_TOOLS:
        return []
    return ["--model", model]
