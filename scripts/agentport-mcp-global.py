#!/usr/bin/env python3
"""Глобальные MCP-настройки AgentPort для CLI-агентов.

Добавляет один и тот же удалённый MCP-сервер figma-developer-mcp в
пользовательские (global) конфиги установленных агентов. Запускается из
shell entrypoint после того, как доверенный figma-developer-mcp прочитал
FIGMA_API_KEY и выставил маркер /figma-images/.ready.

DSH настраивается отдельным patch-файлом (--patch), поэтому здесь его нет.
Уже существующая запись с тем же именем не перезаписывается.
"""

from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any

try:
    import tomllib
except ImportError:  # pragma: no cover - Python < 3.11
    try:
        import tomli as tomllib  # type: ignore[no-redef]
    except ImportError:
        tomllib = None  # type: ignore[assignment]

NAME = os.environ.get("AGENTPORT_FIGMA_MCP_NAME", "figma-developer-mcp")
URL = os.environ.get(
    "AGENTPORT_FIGMA_MCP_URL", "http://connector-broker:8096/c/figma-developer-mcp/mcp"
)


def log(message: str) -> None:
    print(f"mcp-global: {message}", flush=True)


def _home() -> pathlib.Path:
    return pathlib.Path(os.environ.get("HOME", "/root"))


def _config_home() -> pathlib.Path:
    value = os.environ.get("XDG_CONFIG_HOME")
    return pathlib.Path(value) if value else _home() / ".config"


def _preserve_mode(path: pathlib.Path, default: int = 0o600) -> int:
    try:
        return path.stat().st_mode & 0o777
    except OSError:
        return default


def write_text(path: pathlib.Path, text: str, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if mode is None:
        mode = _preserve_mode(path)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    tmp = pathlib.Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def read_json_object(path: pathlib.Path) -> dict[str, Any] | None:
    """Вернуть JSON-объект или None, если файл битый/не объект."""
    if not path.exists():
        return {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        log(f"{path}: пропускаю, не читается ({exc})")
        return None
    if not text.strip():
        # Некоторые агенты (например, agy) создают пустой mcp_config.json.
        return {}
    try:
        data = json.loads(text)
    except (OSError, json.JSONDecodeError) as exc:
        log(f"{path}: пропускаю, не читается как JSON ({exc})")
        return None
    if not isinstance(data, dict):
        log(f"{path}: пропускаю, верхний уровень не объект")
        return None
    return data


def add_json_mcp_server(
    path: pathlib.Path,
    entry: dict[str, Any],
    *,
    section: str = "mcpServers",
) -> bool:
    """Добавить NAME в mcpServers, не трогая остальные настройки."""
    data = read_json_object(path)
    if data is None:
        return False
    servers = data.get(section)
    if servers is None:
        servers = {}
        data[section] = servers
    if not isinstance(servers, dict):
        log(f"{path}: {section} не объект, пропускаю")
        return False
    if NAME in servers:
        log(f"{path}: {NAME} уже настроен, оставляю как есть")
        return False
    servers[NAME] = entry
    try:
        write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    except OSError as exc:
        log(f"{path}: не удалось записать ({exc})")
        return False
    log(f"{path}: добавлен {NAME}")
    return True


def add_toml_mcp_server(path: pathlib.Path, url: str) -> bool:
    """Добавить [mcp_servers.NAME] в глобальный config.toml Codex."""
    text = ""
    if path.exists():
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            log(f"{path}: не читается ({exc})")
            return False
    if tomllib is None:
        log("tomllib недоступен: не могу безопасно править config.toml")
        return False
    if text.strip():
        try:
            parsed = tomllib.loads(text)
        except Exception as exc:
            log(f"{path}: TOML не парсится, пропускаю ({exc})")
            return False
        servers = parsed.get("mcp_servers", {})
        if isinstance(servers, dict) and NAME in servers:
            log(f"{path}: {NAME} уже настроен, оставляю как есть")
            return False
        if "mcp_servers" in parsed and not isinstance(servers, dict):
            log(f"{path}: mcp_servers не таблица, пропускаю")
            return False

    key = NAME if re.fullmatch(r"[A-Za-z0-9_-]+", NAME) else json.dumps(NAME)
    block = f"[mcp_servers.{key}]\nurl = {json.dumps(url)}\n"
    prefix = text
    if prefix and not prefix.endswith("\n"):
        prefix += "\n"
    if prefix.strip():
        prefix += "\n"
    candidate = prefix + block
    try:
        tomllib.loads(candidate)
    except Exception as exc:
        log(f"{path}: не удалось собрать валидный TOML ({exc})")
        return False
    try:
        write_text(path, candidate)
    except OSError as exc:
        log(f"{path}: не удалось записать ({exc})")
        return False
    log(f"{path}: добавлен {NAME}")
    return True


def _strip_jsonc(text: str) -> str:
    """Убрать // и /* */ комментарии и висячие запятые (для fallback OpenCode)."""
    out: list[str] = []
    i = 0
    in_string = False
    escaped = False
    line_comment = False
    block_comment = False
    length = len(text)
    while i < length:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < length else ""
        if line_comment:
            if ch == "\n":
                line_comment = False
                out.append(ch)
            i += 1
            continue
        if block_comment:
            if ch == "*" and nxt == "/":
                block_comment = False
                i += 2
            else:
                i += 1
            continue
        if in_string:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and nxt == "/":
            line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            block_comment = True
            i += 2
            continue
        out.append(ch)
        i += 1
    stripped = "".join(out)
    return re.sub(r",\s*([}\]])", r"\1", stripped)


def _opencode_files() -> list[pathlib.Path]:
    directory = _config_home() / "opencode"
    return [directory / "opencode.jsonc", directory / "opencode.json"]


def configure_opencode() -> bool:
    """OpenCode: используем его CLI; если его нет — аккуратно правим JSONC."""
    existing = [path for path in _opencode_files() if path.exists()]
    for path in existing:
        try:
            if f'"{NAME}"' in path.read_text(encoding="utf-8"):
                log(f"{path}: {NAME} уже настроен, оставляю как есть")
                return False
        except OSError:
            pass

    exe = None
    if os.environ.get("AGENTPORT_MCP_NO_CLI") != "1":
        exe = shutil.which("opencode")
    if exe:
        try:
            result = subprocess.run(
                [exe, "mcp", "add", NAME, "--url", URL],
                capture_output=True,
                text=True,
                timeout=30,
                env=os.environ.copy(),
            )
        except (OSError, subprocess.SubprocessError) as exc:
            log(f"opencode CLI: ошибка ({exc}), пробую записать конфиг напрямую")
        else:
            if result.returncode == 0:
                log(f"{exe} mcp add: добавлен {NAME}")
                return True
            log(
                "opencode CLI вернул "
                f"{result.returncode}: {(result.stderr or result.stdout).strip()[:200]}"
            )

    if existing:
        path = existing[0]
        try:
            data = json.loads(_strip_jsonc(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError) as exc:
            log(f"{path}: не удалось разобрать JSONC, пропускаю ({exc})")
            return False
        if not isinstance(data, dict):
            log(f"{path}: верхний уровень не объект, пропускаю")
            return False
        servers = data.setdefault("mcp", {})
        if not isinstance(servers, dict):
            log(f"{path}: mcp не объект, пропускаю")
            return False
        if NAME in servers:
            log(f"{path}: {NAME} уже настроен, оставляю как есть")
            return False
        servers[NAME] = {"type": "remote", "url": URL}
        try:
            write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        except OSError as exc:
            log(f"{path}: не удалось записать ({exc})")
            return False
        log(f"{path}: добавлен {NAME} (без CLI; комментарии JSONC не сохранены)")
        return True

    path = _config_home() / "opencode" / "opencode.jsonc"
    data = {
        "$schema": "https://opencode.ai/config.json",
        "mcp": {NAME: {"type": "remote", "url": URL}},
    }
    try:
        write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    except OSError as exc:
        log(f"{path}: не удалось записать ({exc})")
        return False
    log(f"{path}: добавлен {NAME} (без CLI)")
    return True


def configure_codex() -> bool:
    codex_home = os.environ.get("CODEX_HOME")
    base = pathlib.Path(codex_home) if codex_home else _home() / ".codex"
    return add_toml_mcp_server(base / "config.toml", URL)


def configure_grok() -> bool:
    grok_home = os.environ.get("GROK_HOME")
    base = pathlib.Path(grok_home) if grok_home else _home() / ".grok"
    return add_toml_mcp_server(base / "config.toml", URL)


def configure_kimi() -> bool:
    value = os.environ.get("KIMI_CODE_HOME")
    base = pathlib.Path(value) if value else _home() / ".kimi-code"
    return add_json_mcp_server(base / "mcp.json", {"url": URL})


def configure_omp() -> bool:
    agent_dir = os.environ.get("PI_CODING_AGENT_DIR")
    if agent_dir:
        path = pathlib.Path(agent_dir) / "mcp.json"
    else:
        config_dir = os.environ.get("PI_CONFIG_DIR")
        base = pathlib.Path(config_dir) if config_dir else _home() / ".omp"
        path = base / "agent" / "mcp.json"
    return add_json_mcp_server(path, {"type": "http", "url": URL})


def configure_hermes() -> bool:
    """Hermes Agent: ~/.hermes/config.yaml, ключ mcp_servers."""
    path = _home() / ".hermes" / "config.yaml"
    try:
        existing = path.read_text(encoding="utf-8") if path.exists() else ""
    except OSError as exc:
        log(f"{path}: не читается ({exc})")
        return False
    if not existing.strip():
        text = (
            "mcp_servers:\n"
            f"  {NAME}:\n"
            f"    url: {json.dumps(URL)}\n"
        )
        try:
            write_text(path, text)
        except OSError as exc:
            log(f"{path}: не удалось записать ({exc})")
            return False
        log(f"{path}: добавлен {NAME}")
        return True

    yq = shutil.which("yq")
    if not yq:
        # В образе AgentPort yq есть; без него не перезаписываем чужой YAML.
        log(f"{path}: yq не найден, существующий YAML не трогаю")
        return False
    try:
        check = subprocess.run(
            [
                yq,
                f"(.mcp_servers // {{}}) | has({json.dumps(NAME)})",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if check.returncode != 0:
            log(f"{path}: yq не разобрал YAML, пропускаю")
            return False
        if check.stdout.strip() == "true":
            log(f"{path}: {NAME} уже настроен, оставляю как есть")
            return False
        expr = f".mcp_servers[{json.dumps(NAME)}].url = {json.dumps(URL)}"
        result = subprocess.run(
            [yq, "-i", expr, str(path)],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        log(f"{path}: ошибка yq ({exc})")
        return False
    if result.returncode != 0:
        log(f"{path}: yq не смог обновить файл: {(result.stderr or '').strip()[:200]}")
        return False
    log(f"{path}: добавлен {NAME}")
    return True


def main() -> int:
    home = _home()
    config_home = _config_home()
    log(f"URL={URL} name={NAME} HOME={home}")

    # Claude Code: user-scope MCP хранится в ~/.claude.json.
    add_json_mcp_server(
        home / ".claude.json", {"type": "http", "url": URL}
    )

    # Codex: ~/.codex/config.toml (или CODEX_HOME).
    configure_codex()

    # Grok Build: ~/.grok/config.toml (или GROK_HOME).
    configure_grok()

    # OMP: ~/.omp/agent/mcp.json.
    configure_omp()

    # Qwen Code: ~/.qwen/settings.json.
    add_json_mcp_server(
        home / ".qwen" / "settings.json", {"httpUrl": URL}
    )

    # Cursor Agent: ~/.cursor/mcp.json (см. agent mcp --help).
    add_json_mcp_server(home / ".cursor" / "mcp.json", {"url": URL})

    # Kimi Code: ~/.kimi-code/mcp.json.
    configure_kimi()

    # Devin: user-scope ~/.config/devin/mcp_config.json.
    add_json_mcp_server(
        config_home / "devin" / "mcp_config.json",
        {"url": URL, "transport": "http"},
    )

    # Antigravity (agy): ~/.gemini/config/mcp_config.json.
    add_json_mcp_server(
        home / ".gemini" / "config" / "mcp_config.json",
        {"disabled": False, "serverUrl": URL},
    )

    # OpenCode: ~/.config/opencode/opencode.jsonc.
    configure_opencode()

    # Hermes Agent: ~/.hermes/config.yaml, mcp_servers.
    configure_hermes()

    # GLM работает через Claude Code (его конфиг уже настроен выше).
    # GigaChat CLI собственного MCP-конфига не имеет.
    log("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
