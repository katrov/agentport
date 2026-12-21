import importlib.util
import json
import os
import pathlib
import secrets as pysecrets
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib import error, request


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class UpstreamHandler(BaseHTTPRequestHandler):
    seen = []
    protocol_version = "HTTP/1.1"

    def _record(self):
        length = int(self.headers.get("Content-Length", "0") or 0)
        body = self.rfile.read(length) if length else b""
        self.seen.append({
            "method": self.command,
            "path": self.path,
            "headers": {k.lower(): v for k, v in self.headers.items()},
            "body": body,
        })
        return body

    def do_GET(self):  # noqa: N802
        self._record()
        if self.path.startswith("/redirect"):
            self.send_response(302)
            self.send_header("Location", "https://evil.example/steal")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._json(200, {"ok": True})

    def do_POST(self):  # noqa: N802
        self._record()
        if self.path.startswith("/redirect"):
            self.send_response(302)
            self.send_header("Location", "https://evil.example/steal")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._json(200, {"id": "chatcmpl-test", "object": "chat.completion"})

    def _json(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


def _request(base, method, path, body=None, headers=None):
    opener = request.build_opener(request.ProxyHandler({}))
    data = None
    hdrs = dict(headers or {})
    if body is not None:
        if isinstance(body, (dict, list)):
            data = json.dumps(body).encode()
            hdrs.setdefault("Content-Type", "application/json")
        elif isinstance(body, str):
            data = body.encode()
        else:
            data = body
    req = request.Request(base + path, data=data, method=method, headers=hdrs)
    try:
        with opener.open(req, timeout=5) as resp:
            return resp.status, dict(resp.headers.items()), resp.read()
    except error.HTTPError as exc:
        return exc.code, dict(exc.headers.items()), exc.read()


class ConnectorBrokerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_module("connector_broker", "connectors/broker.py")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.secrets_dir = pathlib.Path(self.tmp.name, "secrets")
        self.secrets_dir.mkdir(mode=0o700)
        self.signing_key = pysecrets.token_hex(32)
        (self.secrets_dir / ".signing-key").write_text(self.signing_key, encoding="utf-8")
        (self.secrets_dir / "key.value").write_text("REAL-UPSTREAM-SECRET", encoding="utf-8")
        UpstreamHandler.seen = []
        self.upstream = ThreadingHTTPServer(("127.0.0.1", 0), UpstreamHandler)
        self.upstream_thread = threading.Thread(target=self.upstream.serve_forever, daemon=True)
        self.upstream_thread.start()
        self.upstream_url = f"http://127.0.0.1:{self.upstream.server_address[1]}/v1"
        self.write_connector()
        self.store = self.module.Store(str(self.secrets_dir))
        self.broker = self.module.BrokerHTTPServer(
            ("127.0.0.1", 0), self.store, "http://placeholder")
        self.broker.public_url = f"http://127.0.0.1:{self.broker.server_address[1]}"
        self.broker_thread = threading.Thread(target=self.broker.serve_forever, daemon=True)
        self.broker_thread.start()
        self.base = self.broker.public_url

    def tearDown(self):
        self.broker.shutdown()
        self.broker.server_close()
        self.upstream.shutdown()
        self.upstream.server_close()
        self.tmp.cleanup()

    def write_connector(self, **override):
        conf = {
            "id": "llm",
            "type": "http",
            "upstream": self.upstream_url,
            "auth": {
                "kind": "header",
                "secret": "key",
                "header": "Authorization",
                "scheme": "Bearer",
            },
            "allow": {},
            "env_inject": {},
            "enabled": True,
            "broker_token": "broker-token-value",
            "revocation_epoch": 0,
        }
        conf.update(override)
        path = self.secrets_dir / (conf["id"] + ".connector.json")
        path.write_text(json.dumps(conf), encoding="utf-8")
        os.chmod(path, 0o600)
        return conf

    def test_no_auth(self):
        status, _, _ = _request(self.base, "POST", "/c/llm/chat/completions", {"x": 1})
        self.assertEqual(status, 401)

    def test_public_connector_does_not_require_token(self):
        self.write_connector(id="public", public=True, auth={})
        self.store.refresh(force=True)
        status, _, body = _request(
            self.base, "POST", "/c/public/chat/completions", {"x": 1},
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["id"], "chatcmpl-test")
        seen = UpstreamHandler.seen[-1]
        self.assertEqual(seen["path"], "/v1/chat/completions")
        self.assertNotIn("authorization", seen["headers"])

    def test_broker_token_injects_secret_and_strips_client_headers(self):
        status, _, body = _request(
            self.base, "POST", "/c/llm/chat/completions", {"x": 1},
            headers={
                "X-Agentport-Token": "broker-token-value",
                "Authorization": "Bearer CLIENT-FAKE",
                "x-api-key": "CLIENT-LEAK",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["id"], "chatcmpl-test")
        seen = UpstreamHandler.seen[-1]
        self.assertEqual(seen["path"], "/v1/chat/completions")
        self.assertEqual(seen["headers"].get("authorization"), "Bearer REAL-UPSTREAM-SECRET")
        self.assertNotIn("x-api-key", seen["headers"])
        self.assertEqual(json.loads(seen["body"]), {"x": 1})

    def test_capability_mint_and_verify(self):
        status, _, _ = _request(
            self.base, "POST", "/c/llm/capability", {},
        )
        self.assertEqual(status, 403)
        status, _, body = _request(
            self.base, "POST", "/c/llm/capability", {},
            headers={"X-Agentport": "1"},
        )
        self.assertEqual(status, 200)
        token = json.loads(body)["token"]
        status, _, _ = _request(
            self.base, "POST", "/c/llm/chat/completions", {"x": 1},
            headers={"Authorization": "Bearer " + token},
        )
        self.assertEqual(status, 200)

    def test_capability_requires_json_body(self):
        status, _, _ = _request(
            self.base, "POST", "/c/llm/capability", "{}",
            headers={"X-Agentport": "1", "Content-Type": "text/plain"},
        )
        self.assertEqual(status, 415)

    def test_revocation_invalidates_capability(self):
        status, _, body = _request(
            self.base, "POST", "/c/llm/capability", {},
            headers={"X-Agentport": "1"},
        )
        token = json.loads(body)["token"]
        self.assertEqual(_request(
            self.base, "POST", "/c/llm/chat/completions", {"x": 1},
            headers={"Authorization": "Bearer " + token},
        )[0], 200)
        self.write_connector(revocation_epoch=1)
        self.store.refresh(force=True)
        self.assertEqual(_request(
            self.base, "POST", "/c/llm/chat/completions", {"x": 1},
            headers={"Authorization": "Bearer " + token},
        )[0], 401)

    def test_redirect_is_rejected(self):
        self.write_connector(upstream=self.upstream_url.replace("/v1", "/redirect"))
        self.store.refresh(force=True)
        status, headers, _ = _request(
            self.base, "POST", "/c/llm/chat/completions", {"x": 1},
            headers={"Authorization": "Bearer broker-token-value"},
        )
        self.assertEqual(status, 502)
        self.assertNotIn("Location", headers)

    def test_model_allowlist(self):
        self.write_connector(allow={"models": ["allowed-model"]})
        self.store.refresh(force=True)
        status, _, _ = _request(
            self.base, "POST", "/c/llm/chat/completions", {"model": "denied"},
            headers={"Authorization": "Bearer broker-token-value"},
        )
        self.assertEqual(status, 403)
        before = len(UpstreamHandler.seen)
        status, _, _ = _request(
            self.base, "POST", "/c/llm/chat/completions", {"model": "allowed-model"},
            headers={"Authorization": "Bearer broker-token-value"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(UpstreamHandler.seen), before + 1)

    def test_registry_exposes_no_secrets(self):
        self.write_connector(
            env_inject={
                "tools": ["omp"],
                "env": {"OPENAI_BASE_URL": "{{base_url}}",
                        "OPENAI_API_KEY": "{{capability}}"},
            },
        )
        self.store.refresh(force=True)
        status, _, body = _request(self.base, "GET", "/registry")
        self.assertEqual(status, 200)
        data = json.loads(body)
        raw = json.dumps(data)
        self.assertNotIn("REAL-UPSTREAM-SECRET", raw)
        self.assertNotIn("broker-token-value", raw)
        self.assertNotIn("upstream", raw)
        connector = data["connectors"][0]
        self.assertEqual(connector["base_url"], self.base + "/c/llm")
        self.assertEqual(connector["env_inject"]["tools"], ["omp"])

    def test_healthz(self):
        status, _, body = _request(self.base, "GET", "/healthz")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["ok"])

    def test_agentport_env_script_resolves_inject(self):
        self.write_connector(
            env_inject={
                "tools": ["omp"],
                "env": {"OPENAI_BASE_URL": "{{base_url}}",
                        "OPENAI_API_KEY": "{{capability}}"},
            },
        )
        self.store.refresh(force=True)
        env = os.environ.copy()
        env["AGENTPORT_BROKER_URL"] = self.base
        proc = subprocess.run(
            ["sh", "bin/agentport-env", "omp"],
            capture_output=True, text=True, timeout=10, env=env,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertIn("export OPENAI_BASE_URL=", proc.stdout)
        self.assertIn(self.base + "/c/llm", proc.stdout)
        self.assertIn("export OPENAI_API_KEY=", proc.stdout)
        self.assertNotIn("REAL-UPSTREAM-SECRET", proc.stdout)
        proc = subprocess.run(
            ["sh", "bin/agentport-env", "unknown-tool"],
            capture_output=True, text=True, timeout=10, env=env,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout, "")

    def test_mcp_type_works_with_broker_token(self):
        self.write_connector(type="mcp")
        self.store.refresh(force=True)
        status, _, _ = _request(
            self.base, "POST", "/c/llm/mcp", {"jsonrpc": "2.0", "method": "initialize"},
            headers={"Authorization": "Bearer broker-token-value"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(UpstreamHandler.seen[-1]["headers"].get("authorization"),
                         "Bearer REAL-UPSTREAM-SECRET")

    def test_uppercase_connector_id_path(self):
        self.write_connector(id="FIGMA_MCP")
        self.store.refresh(force=True)
        status, _, _ = _request(
            self.base, "POST", "/c/FIGMA_MCP/chat/completions", {"x": 1},
            headers={"Authorization": "Bearer broker-token-value"},
        )
        self.assertEqual(status, 200)

    def test_missing_secret_is_config_error(self):
        (self.secrets_dir / "key.value").unlink()
        self.store.refresh(force=True)
        status, _, _ = _request(
            self.base, "POST", "/c/llm/chat/completions", {"x": 1},
            headers={"Authorization": "Bearer broker-token-value"},
        )
        self.assertEqual(status, 502)


if __name__ == "__main__":
    unittest.main()
