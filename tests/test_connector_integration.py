import importlib.util
import json
import os
import pathlib
import subprocess
import tempfile
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class UpstreamHandler(BaseHTTPRequestHandler):
    seen = []

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0") or 0)
        body = self.rfile.read(length) if length else b""
        self.seen.append({
            "path": self.path,
            "authorization": self.headers.get("Authorization"),
            "body": body,
        })
        data = json.dumps({"id": "chatcmpl-test"}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):
        pass


class ConnectorIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = pathlib.Path(self.tmp.name)
        (self.repo / "secrets").mkdir(mode=0o700)
        (self.repo / ".env").write_text(
            "TZ=Europe/Moscow\nCOMPOSE_FILE=compose.yaml\n", encoding="utf-8")
        UpstreamHandler.seen = []
        self.upstream = ThreadingHTTPServer(("127.0.0.1", 0), UpstreamHandler)
        threading.Thread(target=self.upstream.serve_forever, daemon=True).start()
        self.broker_module = load_module("integration_broker", ROOT / "connectors" / "broker.py")
        self.store = self.broker_module.Store(str(self.repo / "secrets"))
        self.broker = self.broker_module.BrokerHTTPServer(
            ("127.0.0.1", 0), self.store, "http://placeholder")
        self.broker.public_url = f"http://127.0.0.1:{self.broker.server_address[1]}"
        threading.Thread(target=self.broker.serve_forever, daemon=True).start()
        self.env = mock.patch.dict(os.environ, {
            "AGENTPORT_REPO": str(self.repo),
            "AGENTPORT_ENV_APPLY": "0",
            "AGENTPORT_CONNECTORS_APPLY": "0",
            "AGENTPORT_BROKER_PUBLIC_URL": self.broker.public_url,
        }, clear=False)
        self.env.start()
        self.power = load_module("integration_power", ROOT / "power" / "api.py")

    def tearDown(self):
        self.env.stop()
        self.broker.shutdown()
        self.broker.server_close()
        self.upstream.shutdown()
        self.upstream.server_close()
        self.tmp.cleanup()

    def test_power_config_drives_broker_and_agent_env(self):
        self.power.write_secret("my-key", "api-key", "REAL-KEY")
        self.power.write_connector({
            "id": "my-llm",
            "type": "http",
            "upstream": f"http://127.0.0.1:{self.upstream.server_address[1]}/v1",
            "auth": {"secret": "my-key", "kind": "header",
                     "header": "Authorization", "scheme": "Bearer"},
            "env_inject": {
                "tools": ["omp"],
                "env": {"OPENAI_BASE_URL": "{{base_url}}",
                        "OPENAI_API_KEY": "{{capability}}"},
            },
        })
        env = os.environ.copy()
        env["AGENTPORT_BROKER_URL"] = self.broker.public_url
        out = subprocess.check_output(
            ["sh", "bin/agentport-env", "omp"], env=env, text=True)
        values = {}
        for line in out.splitlines():
            if not line.startswith("export "):
                continue
            key, value = line[7:].split("=", 1)
            values[key] = value.strip("'")
        self.assertIn("OPENAI_BASE_URL", values)
        self.assertIn("OPENAI_API_KEY", values)
        self.assertNotIn("REAL-KEY", out)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(
            values["OPENAI_BASE_URL"] + "/chat/completions",
            data=b"{}", method="POST",
            headers={"Authorization": "Bearer " + values["OPENAI_API_KEY"],
                     "Content-Type": "application/json"},
        )
        with opener.open(req, timeout=5) as response:
            self.assertEqual(response.status, 200)
        seen = UpstreamHandler.seen[-1]
        self.assertEqual(seen["path"], "/v1/chat/completions")
        self.assertEqual(seen["authorization"], "Bearer REAL-KEY")


if __name__ == "__main__":
    unittest.main()
