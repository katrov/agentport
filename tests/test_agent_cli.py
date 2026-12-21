import http.server
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import threading
import unittest
from urllib.parse import parse_qs, urlparse

ROOT = pathlib.Path(__file__).resolve().parents[1]


class _Handler(http.server.BaseHTTPRequestHandler):
    requests = []

    def _json(self, payload, status=200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        type(self).requests.append(("GET", self.path, b"", {}))
        if self.path == "/api/sessions/":
            self._json({"sessions": [], "statuses": {}, "activity": {}})
        elif self.path == "/api/agent/capabilities":
            self._json({"ok": True, "commands": ["agentport open <url>"]})
        else:
            self._json({"ok": False}, 404)

    def do_POST(self):  # noqa: N802
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        type(self).requests.append(("POST", self.path, raw, dict(self.headers)))
        self._json({"ok": True, "sse_clients": 1, "push": {"vapid": False},
                    "url": "https://example.com", "via": "open-url"})

    def do_PUT(self):  # noqa: N802
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        type(self).requests.append(("PUT", self.path, raw, dict(self.headers)))
        name = (parse_qs(urlparse(self.path).query).get("name") or ["file"])[0]
        self._json({"status": "ok", "path": "/workspace/" + name, "size": len(raw)})

    def log_message(self, fmt, *args):
        pass


@unittest.skipIf(os.name == "nt", "POSIX shell CLI")
class AgentCliTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        _Handler.requests = []
        if not shutil.which("jq") or not shutil.which("curl"):
            self.skipTest("jq/curl not installed")

    def run_cli(self, *args, input_text=None):
        env = os.environ.copy()
        env["AGENTPORT_API"] = self.base + "/api/sessions"
        env["AGENTPORT_SESSION"] = "test-agent"
        env.pop("AGENTPORT_AGENT_API", None)
        env["NO_PROXY"] = "*"
        env["no_proxy"] = "*"
        for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY",
                    "http_proxy", "https_proxy", "all_proxy"):
            env.pop(key, None)
        result = subprocess.run(
            [str(ROOT / "bin" / "agentport"), *args],
            env=env, input=input_text, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def request(self, method, path):
        for req_method, req_path, body, headers in _Handler.requests:
            if req_method == method and req_path == path:
                return body, headers
        self.fail(f"request {method} {path} not found")

    def test_open(self):
        result = self.run_cli("open", "https://example.com")
        self.assertIn("opened", result.stdout)
        body, _ = self.request("POST", "/api/agent/open")
        self.assertEqual(json.loads(body), {"url": "https://example.com"})

    def test_notify(self):
        result = self.run_cli("notify", "Need review", "--title", "codex")
        self.assertIn("notification sent", result.stdout)
        body, _ = self.request("POST", "/api/agent/notify")
        payload = json.loads(body)
        self.assertEqual(payload["title"], "codex")
        self.assertEqual(payload["body"], "Need review")
        self.assertEqual(payload["source"], "test-agent")

    def test_notify_from_stdin(self):
        self.run_cli("notify", "-", input_text="from stdin")
        body, _ = self.request("POST", "/api/agent/notify")
        self.assertEqual(json.loads(body)["body"], "from stdin")

    def test_panel_open_and_focus(self):
        self.run_cli("panel", "open", "claude", "--project", "demo",
                     "--session", "claude-2")
        body, _ = self.request("POST", "/api/agent/ui")
        self.assertEqual(json.loads(body), {
            "action": "open", "tool": "claude", "session": "claude-2",
            "project": "demo", "source": "test-agent",
        })
        _Handler.requests = []
        self.run_cli("panel", "focus", "codex", "--session", "codex-2")
        body, _ = self.request("POST", "/api/agent/ui")
        self.assertEqual(json.loads(body), {
            "action": "focus", "tool": "codex", "session": "codex-2",
            "source": "test-agent",
        })

    def test_page_and_project(self):
        self.run_cli("page", "/status.html")
        body, _ = self.request("POST", "/api/agent/ui")
        self.assertEqual(json.loads(body)["action"], "page")
        self.assertEqual(json.loads(body)["path"], "/status.html")
        _Handler.requests = []
        self.run_cli("project", "open", "demo")
        body, _ = self.request("POST", "/api/agent/ui")
        self.assertEqual(json.loads(body)["action"], "project")
        self.assertEqual(json.loads(body)["project"], "demo")

    def test_upload(self):
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as fh:
            fh.write("hello upload")
            path = fh.name
        try:
            result = self.run_cli("upload", path, "--name", "report.txt")
        finally:
            pathlib.Path(path).unlink(missing_ok=True)
        self.assertIn("uploaded", result.stdout)
        body, _ = self.request("PUT", "/api/sessions/upload?name=report.txt")
        self.assertEqual(body, b"hello upload")

    def test_capabilities_and_skill(self):
        result = self.run_cli("capabilities")
        self.assertIn("agentport open <url>", result.stdout)
        result = self.run_cli("skill")
        self.assertIn("name: agentport", result.stdout)
        self.assertIn("agentport notify", result.stdout)


if __name__ == "__main__":
    unittest.main()
