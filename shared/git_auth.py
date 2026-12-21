"""Общие функции для gh/glab: список хостов, статус и вход по токену.

Используется `git/api.py` (shell) и доверенным `git/secret_helper.py`, который
получает токен от power и выполняет вход, не имея доступа к каталогу secrets.
"""

from __future__ import annotations

import json
import re
import subprocess

HOST_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")
PROVIDERS = ("gh", "glab")
DEFAULT_STATUS_TIMEOUT = 8
MAX_TOKEN_LEN = 8192


def run(cmd, timeout=15, env=None, input=None):
    try:
        return subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, env=env, input=input
        )
    except Exception:
        return None


def valid_host(host):
    return bool(host) and bool(HOST_RE.fullmatch(host))


def redact_token(text, token):
    """Убрать значение токена из текста ошибки перед показом/логированием."""
    value = str(text or "")
    token = (token or "").strip()
    if token:
        value = value.replace(token, "***")
    return value


def load_git_hosts(path, gh_host, glab_host):
    """Вернуть {"gh": [...], "glab": [...]}, не теряя хосты по умолчанию."""
    defaults = {"gh": [gh_host], "glab": [glab_host]}
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return defaults
    if not isinstance(data, dict):
        return defaults
    out = {}
    for provider in PROVIDERS:
        raw = data.get(provider)
        hosts = (
            [h for h in raw if isinstance(h, str) and HOST_RE.fullmatch(h)]
            if isinstance(raw, list)
            else []
        )
        default = defaults[provider][0]
        if default not in hosts:
            hosts.insert(0, default)
        out[provider] = hosts
    return out


def auth_login(provider, host, timeout=DEFAULT_STATUS_TIMEOUT):
    """Вернуть логин, если CLI авторизован для хоста; иначе None."""
    if provider == "gh":
        r = run(["gh", "api", "user", "--hostname", host, "--jq", ".login"], timeout=timeout)
    elif provider == "glab":
        r = run(["glab", "api", "user", "--hostname", host, "--jq", ".username"], timeout=timeout)
    else:
        return None
    if r and r.returncode == 0:
        name = r.stdout.strip()
        return name or None
    return None


def auth_status(provider, host, timeout=DEFAULT_STATUS_TIMEOUT):
    """True, если CLI авторизован для хоста. False, если нет или CLI недоступен."""
    return auth_login(provider, host, timeout=timeout) is not None


def token_login(provider, host, token, timeout=30):
    """Логин по готовому токену для конкретного хоста."""
    token = (token or "").strip()
    if not token or len(token) > MAX_TOKEN_LEN:
        return False, "пустой или слишком длинный токен"
    if provider not in PROVIDERS or not valid_host(host):
        return False, "bad provider/host"
    if provider == "gh":
        r = run(
            ["gh", "auth", "login", "--with-token", "--hostname", host,
             "--git-protocol", "ssh"],
            timeout=timeout, input=token + "\n",
        )
    else:
        r = run(
            ["glab", "auth", "login", "--hostname", host, "--stdin"],
            timeout=timeout, input=token + "\n",
        )
    if r and r.returncode == 0:
        return True, ""
    text = ""
    if r:
        text = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
    return False, (redact_token(text, token)[-600:] or "CLI не смог войти по токену")
