#!/usr/bin/env python3
"""Универсальный брокер секретов AgentPort.

Читает `secrets/<id>.connector.json` и `secrets/<id>.value`,
выдаёт capability-токены и проксирует запросы к upstream, подставляя
настоящий секрет только на стороне брокера.

Запускается отдельным контейнером (профиль compose `connectors`).
Секреты не покидают контейнер брокера и каталог `secrets/` на хосте.
"""
import base64
import hashlib
import hmac
import http.client
import json
import os
import re
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
ALLOWED_TYPES = ("http", "mcp")
HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailers", "transfer-encoding", "upgrade",
}
AUTH_HEADERS = {
    "authorization", "proxy-authorization", "x-agentport-token", "x-api-key",
}
BODY_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
MAX_BODY = 32 * 1024 * 1024
MAX_RESPONSE = 64 * 1024 * 1024


def _b64e(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64d(text):
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode((text + pad).encode("ascii"))


class Store:
    """Чтение конфигурации подключений и секретов с перечитыванием по mtime."""

    def __init__(self, directory):
        self.directory = directory
        self._lock = threading.RLock()
        self._stamp = None
        self._loaded = False
        self._connectors = {}
        self._signing_key = b""
        self._values = {}

    def _dir_stamp(self):
        try:
            return os.stat(self.directory).st_mtime_ns
        except OSError:
            return None

    def refresh(self, force=False):
        with self._lock:
            stamp = self._dir_stamp()
            if not force and self._loaded and stamp == self._stamp:
                return
            self._load()
            self._stamp = stamp
            self._loaded = True

    def _load(self):
        connectors = {}
        values = {}
        signing_key = b""
        try:
            names = sorted(os.listdir(self.directory))
        except OSError:
            names = []
        for name in names:
            path = os.path.join(self.directory, name)
            if name == ".signing-key":
                try:
                    with open(path, encoding="utf-8") as fh:
                        raw = fh.read().strip()
                    if raw:
                        signing_key = bytes.fromhex(raw)
                except (OSError, ValueError):
                    signing_key = b""
                continue
            if name.endswith(".connector.json"):
                try:
                    with open(path, encoding="utf-8") as fh:
                        data = json.load(fh)
                except (OSError, ValueError):
                    continue
                if not isinstance(data, dict):
                    continue
                cid = data.get("id") or name[: -len(".connector.json")]
                if not isinstance(cid, str) or not ID_RE.fullmatch(cid):
                    continue
                if data.get("type") not in ALLOWED_TYPES:
                    continue
                data["id"] = cid
                connectors[cid] = data
                continue
            if name.endswith(".value"):
                sid = name[: -len(".value")]
                if not ID_RE.fullmatch(sid):
                    continue
                try:
                    with open(path, encoding="utf-8") as fh:
                        values[sid] = fh.read().strip()
                except OSError:
                    continue
        self._connectors = connectors
        self._values = values
        self._signing_key = signing_key

    def connectors(self):
        self.refresh()
        return self._connectors

    def connector(self, cid):
        if not isinstance(cid, str) or not ID_RE.fullmatch(cid):
            return None
        return self.connectors().get(cid)

    def signing_key(self):
        self.refresh()
        return self._signing_key

    def secret(self, sid):
        if not isinstance(sid, str) or not ID_RE.fullmatch(sid):
            return None
        self.refresh()
        value = self._values.get(sid)
        if value is None:
            return None
        return value


def _payload(connector, ttl, now=None):
    current = int(now if now is not None else time.time())
    return {
        "c": connector["id"],
        "e": int(connector.get("revocation_epoch") or 0),
        "nbf": current - 5,
        "exp": current + int(ttl),
    }


def mint_capability(connector, signing_key, ttl=21600, now=None):
    if not signing_key:
        raise ValueError("signing key is not configured")
    payload = _payload(connector, ttl, now=now)
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    body = _b64e(raw)
    sig = hmac.new(signing_key, body.encode("ascii"), hashlib.sha256).hexdigest()
    return body + "." + sig, payload["exp"]


def verify_capability(connector, signing_key, token, now=None):
    if not signing_key or not isinstance(token, str) or "." not in token:
        return False
    body, sig = token.rsplit(".", 1)
    expected = hmac.new(signing_key, body.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return False
    try:
        payload = json.loads(_b64d(body).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return False
    if not isinstance(payload, dict):
        return False
    current = int(now if now is not None else time.time())
    try:
        exp = int(payload.get("exp"))
        nbf = int(payload.get("nbf", 0))
        epoch = int(payload.get("e", -1))
    except (TypeError, ValueError):
        return False
    if payload.get("c") != connector.get("id"):
        return False
    if exp <= current or nbf > current:
        return False
    if epoch != int(connector.get("revocation_epoch") or 0):
        return False
    return True


class RateLimiter:
    def __init__(self, limit=600, window=60.0):
        self.limit = limit
        self.window = window
        self._lock = threading.Lock()
        self._buckets = {}

    def allow(self, key, now=None):
        current = float(now if now is not None else time.time())
        with self._lock:
            bucket = self._buckets.setdefault(key, [])
            bucket[:] = [stamp for stamp in bucket if current - stamp < self.window]
            if len(bucket) >= self.limit:
                return False
            bucket.append(current)
            return True


class BrokerHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, store, public_url, limiter=None):
        self.store = store
        self.public_url = public_url.rstrip("/")
        self.limiter = limiter or RateLimiter()
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60

    @property
    def store(self):
        return self.server.store

    @property
    def public_url(self):
        return self.server.public_url

    # ---------- low-level helpers ----------

    def _json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _error(self, status, message):
        self._json(status, {"ok": False, "error": message})

    def _read_body(self):
        encoding = (self.headers.get("Transfer-Encoding") or "").lower()
        if "chunked" in encoding:
            chunks = []
            total = 0
            while True:
                line = self.rfile.readline(1024)
                if not line:
                    raise ValueError("bad chunk")
                try:
                    size = int(line.split(b";", 1)[0].strip(), 16)
                except ValueError:
                    raise ValueError("bad chunk size") from None
                if size == 0:
                    while True:
                        trailer = self.rfile.readline(1024)
                        if trailer in (b"\r\n", b"\n", b""):
                            break
                    break
                if size < 0 or total + size > MAX_BODY:
                    raise ValueError("body too large")
                data = self.rfile.read(size)
                if len(data) != size:
                    raise ValueError("short chunk")
                chunks.append(data)
                total += size
                self.rfile.read(2)
            return b"".join(chunks)
        try:
            length = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError:
            raise ValueError("bad content-length") from None
        if length < 0 or length > MAX_BODY:
            raise ValueError("body too large")
        if length == 0:
            return b""
        data = self.rfile.read(length)
        if len(data) != length:
            raise ValueError("short body")
        return data

    def _body_json(self, body):
        try:
            data = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def _require_agentport_header(self):
        if (self.headers.get("X-Agentport") or "") != "1":
            self._error(403, "forbidden")
            return False
        return True

    def _incoming_token(self):
        header = (self.headers.get("X-Agentport-Token") or "").strip()
        if header:
            return header
        auth = self.headers.get("Authorization") or ""
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        return ""

    def _authorized(self, connector):
        # Явно публичный внутренний коннектор (глобальный MCP-сервис) не
        # требует capability: доступ к нему всё равно ограничен внутренними
        # сетями пода. Остальные — только по токену.
        if connector.get("public") is True:
            return True
        token = self._incoming_token()
        if not token:
            return False
        expected = str(connector.get("broker_token") or "")
        if expected and hmac.compare_digest(token, expected):
            return True
        return verify_capability(connector, self.store.signing_key(), token)

    # ---------- routing ----------

    def do_GET(self):  # noqa: N802
        self._dispatch("GET")

    def do_POST(self):  # noqa: N802
        self._dispatch("POST")

    def do_PUT(self):  # noqa: N802
        self._dispatch("PUT")

    def do_PATCH(self):  # noqa: N802
        self._dispatch("PATCH")

    def do_DELETE(self):  # noqa: N802
        self._dispatch("DELETE")

    def do_HEAD(self):  # noqa: N802
        self._dispatch("HEAD")

    def do_OPTIONS(self):  # noqa: N802
        self._error(405, "method not allowed")

    def _dispatch(self, method):
        path = urlsplit(self.path)
        clean = path.path
        if clean == "/healthz":
            if method != "GET":
                self._error(405, "method not allowed")
                return
            connectors = self.store.connectors()
            self._json(200, {
                "ok": True,
                "connectors": len(connectors),
                "configured": sum(1 for c in connectors.values() if c.get("enabled", True)),
            })
            return
        if clean == "/registry":
            if method != "GET":
                self._error(405, "method not allowed")
                return
            self._json(200, self._registry())
            return
        if clean == "/admin/reload":
            if method != "POST" or not self._require_agentport_header():
                if method != "POST":
                    self._error(405, "method not allowed")
                return
            self.store.refresh(force=True)
            self._json(200, {"ok": True, "connectors": len(self.store.connectors())})
            return
        match = re.fullmatch(r"/c/([A-Za-z0-9][A-Za-z0-9_-]{0,63})(/.*)?", clean)
        if not match:
            self._error(404, "not found")
            return
        cid = match.group(1)
        rest = match.group(2) or ""
        connector = self.store.connector(cid)
        if connector is None:
            self._error(404, "connector not found")
            return
        if not connector.get("enabled", True):
            self._error(403, "connector disabled")
            return
        if rest == "/capability":
            if method != "POST":
                self._error(405, "method not allowed")
                return
            self._capability(connector)
            return
        self._proxy(connector, method, rest, path.query)

    def _registry(self):
        items = []
        for cid, connector in self.store.connectors().items():
            if not connector.get("enabled", True):
                continue
            items.append({
                "id": cid,
                "type": connector.get("type"),
                "base_url": self.public_url + "/c/" + cid,
                "env_inject": connector.get("env_inject") or {},
            })
        return {"ok": True, "broker_url": self.public_url, "connectors": items}

    def _capability(self, connector):
        if not self._require_agentport_header():
            return
        if not self.server.limiter.allow("cap:" + self.client_address[0]):
            self._error(429, "rate limit")
            return
        content_type = (self.headers.get("Content-Type") or "").lower()
        try:
            body = self._read_body()
        except ValueError as exc:
            self._error(400, str(exc))
            return
        if body and not content_type.startswith("application/json"):
            self._error(415, "json body required")
            return
        # Сессия агента может длиться дольше 6 часов; по умолчанию capability
        # живёт 7 дней, а отзыв обеспечивает revocation_epoch.
        ttl = int(os.environ.get("AGENTPORT_CAPABILITY_TTL", "604800"))
        try:
            token, expires_at = mint_capability(connector, self.store.signing_key(), ttl=ttl)
        except ValueError:
            self._error(503, "signing key is not configured")
            return
        self._json(200, {
            "ok": True,
            "token": token,
            "expires_at": expires_at,
            "base_url": self.public_url + "/c/" + connector["id"],
        })

    def _proxy(self, connector, method, rest, query):
        if rest and ".." in rest.split("/"):
            self._error(400, "bad path")
            return
        if not self._authorized(connector):
            self.send_response(401)
            self.send_header("WWW-Authenticate", "Bearer")
            self.send_header("Content-Type", "application/json; charset=utf-8")
            body = json.dumps({"ok": False, "error": "unauthorized"}).encode("utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        token_key = self._incoming_token() or self.client_address[0]
        if not self.server.limiter.allow("req:" + token_key):
            self._error(429, "rate limit")
            return
        try:
            body = self._read_body()
        except ValueError as exc:
            self._error(400, str(exc))
            return
        if self._denied(connector, rest, body):
            self._error(403, "not allowed")
            return

        upstream = connector.get("upstream") or ""
        parts = urlsplit(upstream)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            self._error(502, "bad upstream")
            return
        base_path = parts.path.rstrip("/")
        target_path = base_path + rest if rest else (base_path or "/")

        headers = self._upstream_headers(connector, parts.netloc, body)
        if headers is None:
            self._error(502, "connector secret is not configured")
            return

        connection = None
        started = False
        try:
            if parts.scheme == "https":
                connection = http.client.HTTPSConnection(
                    parts.hostname, parts.port or 443, timeout=60,
                    context=ssl.create_default_context(),
                )
            else:
                connection = http.client.HTTPConnection(
                    parts.hostname, parts.port or 80, timeout=60,
                )
            connection.request(method, target_path + (("?" + query) if query else ""),
                               body=body if body else None, headers=headers)
            response = connection.getresponse()
            status = response.status
            if 300 <= status < 400:
                # Не отдаём редирект клиенту: иначе он может увести capability
                # на чужой origin. Reject.
                try:
                    response.read(1024)
                finally:
                    response.close()
                self._error(502, "upstream redirect is not allowed")
                return
            response_headers = response.getheaders()
            content_type = ""
            content_length = None
            for name, value in response_headers:
                lname = name.lower()
                if lname == "content-type":
                    content_type = value.lower()
                elif lname == "content-length":
                    try:
                        content_length = int(value)
                    except ValueError:
                        content_length = None
            stream = content_type.startswith("text/event-stream") or (
                content_length is None and method != "HEAD" and status not in (204, 304)
            )
            if stream:
                started = True
                self.send_response(status)
                self.send_header("Connection", "close")
                for name, value in response_headers:
                    lname = name.lower()
                    if lname in HOP_BY_HOP or lname in ("content-length", "connection"):
                        continue
                    self.send_header(name, value)
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.close_connection = True
                while True:
                    chunk = response.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    self.wfile.flush()
                return
            data = response.read() if method != "HEAD" else b""
            if len(data) > MAX_RESPONSE:
                data = data[:MAX_RESPONSE]
            started = True
            self.send_response(status)
            for name, value in response_headers:
                lname = name.lower()
                if lname in HOP_BY_HOP or lname in ("content-length", "connection"):
                    continue
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if method != "HEAD":
                self.wfile.write(data)
        except (OSError, http.client.HTTPException):
            if started:
                self.close_connection = True
                return
            self._error(502, "upstream error")
        finally:
            if connection is not None:
                try:
                    connection.close()
                except OSError:
                    pass

    def _denied(self, connector, rest, body):
        allow = connector.get("allow") or {}
        paths = allow.get("paths") or []
        if paths and not any(rest.startswith(p) for p in paths if isinstance(p, str)):
            return True
        models = allow.get("models") or []
        tools = allow.get("tools") or []
        if not models and not tools:
            return False
        data = self._body_json(body) if body else None
        if not isinstance(data, dict):
            return bool(models or tools)
        if models:
            model = data.get("model")
            if not isinstance(model, str) or model not in models:
                return True
        if tools:
            method = data.get("method")
            params = data.get("params") if isinstance(data.get("params"), dict) else {}
            name = params.get("name")
            if method == "tools/call" and (not isinstance(name, str) or name not in tools):
                return True
        return False

    def _upstream_headers(self, connector, netloc, body):
        auth = connector.get("auth") or {}
        secret_id = auth.get("secret")
        secret = None
        if secret_id:
            secret = self.store.secret(secret_id)
            if not secret:
                return None
        auth_header = (auth.get("header") or "Authorization").strip()
        scheme = (auth.get("scheme") or "").strip()
        drop = AUTH_HEADERS | {auth_header.lower()}
        headers = {}
        for name, value in self.headers.items():
            lname = name.lower()
            if lname in HOP_BY_HOP or lname in ("host", "content-length") or lname in drop:
                continue
            headers[name] = value
        headers["Host"] = netloc
        headers["Connection"] = "close"
        if body:
            headers["Content-Length"] = str(len(body))
        elif self.command in BODY_METHODS:
            headers["Content-Length"] = "0"
        if secret:
            value = secret
            if scheme and not value.lower().startswith(scheme.lower() + " "):
                value = scheme + " " + value
            headers[auth_header] = value
        return headers

    def log_message(self, fmt, *args):
        text = fmt % args
        text = re.sub(r"\?[^\s\"]*", "", text)
        print(text, flush=True)


def main():
    directory = os.environ.get("AGENTPORT_SECRETS_DIR", "/etc/agentport/secrets")
    bind = os.environ.get("AGENTPORT_BROKER_BIND", "0.0.0.0")
    port = int(os.environ.get("AGENTPORT_BROKER_PORT", "8096"))
    public_url = os.environ.get(
        "AGENTPORT_BROKER_PUBLIC_URL", "http://connector-broker:" + str(port)
    ).rstrip("/")
    store = Store(directory)
    store.refresh(force=True)
    server = BrokerHTTPServer((bind, port), store, public_url)
    print(f"connector broker on {bind}:{port}, secrets={directory}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
