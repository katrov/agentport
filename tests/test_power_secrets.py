import importlib.util
import json
import os
import pathlib
import stat
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PowerSecretsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        os.environ["AGENTPORT_REPO"] = cls.tmp.name
        os.environ["AGENTPORT_ENV_APPLY"] = "0"
        os.environ["AGENTPORT_CONNECTORS_APPLY"] = "0"
        os.environ["AGENTPORT_BROKER_PUBLIC_URL"] = "http://broker.test:8096"
        os.environ["AGENTPORT_AUDIT_LOG"] = os.path.join(cls.tmp.name, "audit.log")
        pathlib.Path(cls.tmp.name, ".env").write_text(
            "TZ=Europe/Moscow\nCOMPOSE_FILE=compose.yaml\n", encoding="utf-8")
        pathlib.Path(cls.tmp.name, ".env.global").write_text("", encoding="utf-8")
        pathlib.Path(cls.tmp.name, "compose.yaml").write_text(
            "services: {}\n", encoding="utf-8")
        cls.api = load_module("power_secrets_api", "power/api.py")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
        for key in (
            "AGENTPORT_REPO", "AGENTPORT_ENV_APPLY", "AGENTPORT_CONNECTORS_APPLY",
            "AGENTPORT_BROKER_PUBLIC_URL", "AGENTPORT_AUDIT_LOG",
        ):
            os.environ.pop(key, None)

    def setUp(self):
        secrets_dir = pathlib.Path(self.tmp.name, "secrets")
        if secrets_dir.exists():
            for path in secrets_dir.iterdir():
                if path.is_file():
                    path.unlink()
        else:
            secrets_dir.mkdir()
        self.secrets_dir = secrets_dir

    def connector(self, **extra):
        data = {
            "id": "my-connector",
            "type": "http",
            "upstream": "https://api.example.com/v1",
            "auth": {
                "kind": "header",
                "secret": "my-secret",
                "header": "Authorization",
                "scheme": "Bearer",
            },
        }
        data.update(extra)
        return data

    def test_secret_is_write_only_and_private(self):
        self.api.write_secret("my-secret", "api-key", "VERY-SECRET-VALUE")
        self.api.write_connector(self.connector())
        value_file = pathlib.Path(self.tmp.name, "secrets", "my-secret.value")
        self.assertEqual(stat.S_IMODE(value_file.stat().st_mode), 0o600)
        payload = self.api.secrets_payload()
        raw = json.dumps(payload)
        self.assertNotIn("VERY-SECRET-VALUE", raw)
        self.assertNotIn('"value"', raw)
        item = payload["items"][0]
        self.assertTrue(item["configured"])
        self.assertEqual(item["used_by"], ["my-connector"])
        connectors_raw = json.dumps(self.api.connectors_payload())
        self.assertNotIn("VERY-SECRET-VALUE", connectors_raw)

    def test_secret_validation(self):
        for bad_id in ("", "-bad", "a b", "../x", "a/b"):
            with self.assertRaises(ValueError):
                self.api.write_secret(bad_id, "api-key", "x")
        for bad_value in ("", "line\nbreak", "x" * 9000):
            with self.assertRaises(ValueError):
                self.api.write_secret("my-secret", "api-key", bad_value)
        with self.assertRaises(ValueError):
            self.api.write_secret("my-secret", "bad kind!", "x")

    def test_uppercase_and_underscore_secret_id_allowed(self):
        self.api.write_secret("FIGMA_API_KEY", "api-key", "value")
        items = self.api.secrets_payload()["items"]
        self.assertIn("FIGMA_API_KEY", [item["id"] for item in items])
        self.api.write_connector(self.connector(
            id="FIGMA_MCP",
            auth={"kind": "header", "secret": "FIGMA_API_KEY",
                  "header": "Authorization", "scheme": "Bearer"},
        ))
        self.assertEqual(self.api.secret_used_by("FIGMA_API_KEY"), ["FIGMA_MCP"])

    def test_delete_secret_in_use_is_denied_by_api(self):
        self.api.write_secret("my-secret", "api-key", "value")
        self.api.write_connector(self.connector())
        self.assertEqual(self.api.secret_used_by("my-secret"), ["my-connector"])
        with self.assertRaises(ValueError):
            self.api.delete_secret("../bad")

    def test_connector_crud_preserves_token_and_epoch(self):
        self.api.write_secret("my-secret", "api-key", "value")
        first = self.api.write_connector(self.connector())
        token = first["broker_token"]
        self.assertTrue(token)
        second = self.api.write_connector(self.connector(
            upstream="https://api.example.com/v2",
            auth={"kind": "header", "secret": "my-secret",
                  "header": "X-API-Key", "scheme": ""},
        ))
        self.assertEqual(second["broker_token"], token)
        self.assertEqual(second["revocation_epoch"], 0)
        revoked = self.api.revoke_connector("my-connector")
        self.assertEqual(revoked["revocation_epoch"], 1)
        rotated = self.api.rotate_connector_token("my-connector")
        self.assertNotEqual(rotated["broker_token"], token)
        self.assertEqual(self.api.read_connector("my-connector")["revocation_epoch"], 1)
        self.api.delete_connector("my-connector")
        self.assertIsNone(self.api.read_connector("my-connector"))

    def test_connector_validation(self):
        cases = [
            self.connector(type="unsupported"),
            self.connector(upstream="ftp://example.com"),
            self.connector(upstream="https://user:pass@example.com/v1"),
            self.connector(upstream="https://example.com/v1?x=1"),
            self.connector(auth={"kind": "query", "secret": "my-secret"}),
            self.connector(env_inject={"tools": ["omp"], "env": {"bad name": "x"}}),
            self.connector(env_inject={"tools": ["omp"], "env": {"OK": "line\nbreak"}}),
            self.connector(public="yes"),
        ]
        for case in cases:
            with self.assertRaises(ValueError):
                self.api.write_connector(case)

    def test_connector_env_inject_and_allow(self):
        self.api.write_secret("my-secret", "api-key", "value")
        conf = self.api.write_connector(self.connector(
            allow={"models": ["m1"], "tools": ["t1"], "paths": ["/v1"]},
            env_inject={
                "tools": ["omp"],
                "env": {"OPENAI_BASE_URL": "{{base_url}}",
                        "OPENAI_API_KEY": "{{capability}}"},
            },
        ))
        self.assertEqual(conf["allow"]["models"], ["m1"])
        self.assertEqual(conf["env_inject"]["tools"], ["omp"])
        record = self.api.connector_record(conf)
        self.assertEqual(record["base_url"], "http://broker.test:8096/c/my-connector")

    def test_apply_disabled(self):
        self.assertEqual(self.api.apply_connectors()["applying"], False)

    def test_http_api_csrf_and_write_only(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), self.api.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            body = json.dumps({"id": "api-secret", "kind": "api-key",
                               "value": "API-SECRET-VALUE"}).encode()
            req = urllib.request.Request(
                base + "/api/secrets", data=body, method="POST",
                headers={"Content-Type": "application/json"},
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                opener.open(req, timeout=5)
            self.assertEqual(ctx.exception.code, 403)
            req = urllib.request.Request(
                base + "/api/secrets", data=body, method="POST",
                headers={"Content-Type": "application/json", "X-Agentport": "1"},
            )
            with opener.open(req, timeout=5) as response:
                payload = json.loads(response.read())
            self.assertTrue(payload["ok"])
            self.assertNotIn("API-SECRET-VALUE", json.dumps(payload))
            with opener.open(base + "/api/secrets", timeout=5) as response:
                get_payload = json.loads(response.read())
            self.assertNotIn("API-SECRET-VALUE", json.dumps(get_payload))
            self.assertNotIn("value", get_payload["items"][0])
            with opener.open(base + "/api/connectors", timeout=5) as response:
                connectors = json.loads(response.read())
            self.assertTrue(connectors["ok"])
            connector_body = json.dumps({
                "id": "api-connector",
                "type": "http",
                "upstream": "https://api.example.com/v1",
                "auth": {"secret": "api-secret"},
            }).encode()
            req = urllib.request.Request(
                base + "/api/connectors", data=connector_body, method="POST",
                headers={"Content-Type": "application/json", "X-Agentport": "1"},
            )
            with opener.open(req, timeout=5) as response:
                created = json.loads(response.read())
            self.assertTrue(created["ok"])
            self.assertNotIn("API-SECRET-VALUE", json.dumps(created))
            req = urllib.request.Request(
                base + "/api/secrets?id=api-secret", method="DELETE",
                headers={"X-Agentport": "1"},
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                opener.open(req, timeout=5)
            self.assertEqual(ctx.exception.code, 400)
        finally:
            server.shutdown()
            server.server_close()

    def test_global_env_functions_unchanged(self):
        self.api.write_global_env("TEST_GLOBAL", "hello world")
        self.assertEqual(self.api.read_global_env().get("TEST_GLOBAL"), "hello world")
        self.assertTrue(self.api.global_env_secret("OPENAI_API_KEY"))
        self.api.delete_global_env("TEST_GLOBAL")
        self.assertNotIn("TEST_GLOBAL", self.api.read_global_env())

    def test_apply_connectors_calls_only_broker(self):
        with mock.patch.object(self.api, "CONNECTORS_APPLY", True), \
             mock.patch.object(self.api.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
            result = self.api.apply_connectors()
        self.assertTrue(result["applying"])
        cmd = run.call_args[0][0]
        self.assertIn("connector-broker", cmd)
        self.assertIn("figma-developer-mcp", cmd)
        self.assertIn("connectors", cmd)
        self.assertNotIn("shell", cmd)
        self.assertNotIn("dsh", cmd)

    def test_default_figma_mcp_connector_is_public_and_idempotent(self):
        self.assertIsNone(self.api.ensure_figma_mcp_connector())
        self.api.write_secret("FIGMA_API_KEY", "api-key", "value")
        conf = self.api.ensure_figma_mcp_connector()
        self.assertIsNotNone(conf)
        self.assertEqual(conf["id"], "figma-developer-mcp")
        self.assertEqual(conf["type"], "mcp")
        self.assertEqual(conf["upstream"], "http://figma-developer-mcp:3333")
        self.assertTrue(conf["public"])
        again = self.api.ensure_figma_mcp_connector()
        self.assertEqual(again["broker_token"], conf["broker_token"])
        # Обновление из UI без поля public не должно ломать глобальный маршрут.
        updated = self.api.write_connector({
            "id": "figma-developer-mcp",
            "type": "mcp",
            "upstream": "http://figma-developer-mcp:3333",
            "allow": {"tools": ["get_figma_data"]},
        })
        self.assertTrue(updated["public"])
        self.assertEqual(updated["allow"]["tools"], ["get_figma_data"])

    def test_default_figma_mcp_starts_broker_when_needed(self):
        self.api.write_secret("FIGMA_API_KEY", "api-key", "value")
        with mock.patch.object(self.api, "CONNECTORS_APPLY", True), \
             mock.patch.object(self.api, "apply_connectors",
                               return_value={"applying": True}) as apply:
            self.api._ensure_default_connectors()
        apply.assert_called_once()

    def test_git_secret_login_reads_secret_and_forwards_token(self):
        self.api.write_secret("GH_TOKEN", "api-key", "TEST-TOKEN")
        with mock.patch.object(
            self.api, "_git_auth_helper_login",
            return_value=(True, {"login": "octocat", "provider": "gh",
                                 "host": "github.com"}),
        ) as helper:
            ok, detail = self.api.git_secret_login("GH_TOKEN", "gh", "github.com")
        self.assertTrue(ok)
        helper.assert_called_once_with("gh", "github.com", "TEST-TOKEN")
        self.assertEqual(detail["login"], "octocat")
        self.assertNotIn("TEST-TOKEN", json.dumps(detail))
        self.assertFalse(self.api.git_secret_login("missing", "gh", "github.com")[0])
        self.assertFalse(self.api.git_secret_login("GH_TOKEN", "bad", "github.com")[0])

    def test_http_git_secret_endpoint_does_not_return_token(self):
        self.api.write_secret("GH_TOKEN", "api-key", "TEST-TOKEN")
        server = ThreadingHTTPServer(("127.0.0.1", 0), self.api.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            body = json.dumps({
                "id": "GH_TOKEN",
                "provider": "gh",
                "host": "github.com",
            }).encode()
            req = urllib.request.Request(
                base + "/api/secrets/git-auth", data=body, method="POST",
                headers={"Content-Type": "application/json", "X-Agentport": "1"},
            )
            with mock.patch.object(
                self.api, "git_secret_login",
                return_value=(True, {"login": "octocat", "provider": "gh",
                                     "host": "github.com"}),
            ) as login:
                with urllib.request.build_opener(
                    urllib.request.ProxyHandler({})
                ).open(req, timeout=5) as resp:
                    raw = resp.read().decode()
                    data = json.loads(raw)
            self.assertTrue(data["ok"])
            self.assertEqual(data["login"], "octocat")
            self.assertNotIn("TEST-TOKEN", raw)
            login.assert_called_once_with("GH_TOKEN", "gh", "github.com")
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
