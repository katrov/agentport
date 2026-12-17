"""Общие HTTP-помощники для API agentport."""
import os
import time
from urllib.parse import urlparse

AUDIT_LOG = os.environ.get("AGENTPORT_AUDIT_LOG", "/var/log/agentport-audit.log")


def same_origin(headers):
    """Проверяет Origin/Sec-Fetch-Site для браузерных мутаций."""
    origin = headers.get("Origin")
    if not origin:
        return True
    site = (headers.get("Sec-Fetch-Site") or "").lower()
    if site and site not in ("same-origin", "none"):
        return False
    try:
        parsed = urlparse(origin)
    except ValueError:
        return False
    host = headers.get("Host") or ""
    return parsed.scheme in ("http", "https") and bool(host) and parsed.netloc.lower() == host.lower()


def audit(action, detail="", user="-"):
    """Дописывает строку аудита в общий persistent-лог (ошибки не ломают API)."""
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
    line = f"{stamp} user={user} action={action} {detail}".rstrip()
    try:
        with open(AUDIT_LOG, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass
    return line
