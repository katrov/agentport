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
        elif self.path == "/api/teams/t":
            self._json({"members": [{"id": "m", "name": "Анна", "tool": "codex", "role": "qa",
                                    "model": "small", "instructions": "Проверить", "enabled": 0,
                                    "state": "disabled"}]})
        elif self.path == "/api/agent/capabilities":
            self._json({"ok": True, "commands": ["agentport open <url>"]})
        elif self.path.startswith("/api/models?"):
            self._json({"tool": "codex", "models": [{"id": "auto", "label": "Auto"}]})
        else:
            self._json({"ok": False}, 404)

    def do_POST(self):  # noqa: N802
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        type(self).requests.append(("POST", self.path, raw, dict(self.headers)))
        if self.path == "/api/tasks/a/progress" and json.loads(raw).get("attempt") != 3:
            self._json({"error": "устаревшая попытка"}, 409)
            return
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

    def run_cli(self, *args, input_text=None, worker=None, expected=0):
        env = os.environ.copy()
        for key in ("AGENTPORT_TASK_ID", "AGENTPORT_TASK_ATTEMPT", "AGENTPORT_TEAM_ROLE"):
            env.pop(key, None)
        if worker:
            env.update(AGENTPORT_TEAM_ROLE="worker", AGENTPORT_TASK_ID=worker[0],
                       AGENTPORT_TASK_ATTEMPT=worker[1])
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
        self.assertEqual(result.returncode, expected, result.stderr)
        return result

    def request(self, method, path):
        for req_method, req_path, body, headers in _Handler.requests:
            if req_method == method and req_path == path:
                return body, headers
        self.fail(f"request {method} {path} not found")

    def test_edit_disabled_member_preserves_other_fields(self):
        self.run_cli("team", "member", "t", "--id", "m", "--instructions", "")
        body, _ = self.request("POST", "/api/teams/t/member")
        self.assertEqual(json.loads(body), {
            "id": "m", "name": "Анна", "tool": "codex", "model": "small", "role": "qa",
            "instructions": "", "enabled": False,
        })

    def test_disable_integration_without_changing_parallelism(self):
        self.run_cli("team", "settings", "t", "--auto-integrate", "false")
        body, _ = self.request("POST", "/api/teams/t/update")
        self.assertEqual(json.loads(body), {"auto_integrate": False})

    def test_task_budget_setting(self):
        self.run_cli("team", "settings", "t", "--budget-seconds", "900")
        body, _ = self.request("POST", "/api/teams/t/update")
        self.assertEqual(json.loads(body), {"budget_seconds": 900})

    def test_review_cli(self):
        self.run_cli("team", "settings", "t", "--require-review", "true")
        body, _ = self.request("POST", "/api/teams/t/update")
        self.assertEqual(json.loads(body), {"require_review": True})
        _Handler.requests = []
        self.run_cli("task", "review", "a", "--decision", "approved", "--summary", "Looks good")
        body, _ = self.request("POST", "/api/tasks/a/review")
        self.assertEqual(json.loads(body), {"decision": "approved", "summary": "Looks good"})

    def test_dependencies_and_highest_priority(self):
        self.run_cli("task", "create", "--team", "t", "--title", "Review", "--role", "qa",
                     "--depends-on", "a, b ", "--priority", "0", "--scopes", "app/app:tests/**")
        body, _ = self.request("POST", "/api/tasks")
        payload = json.loads(body)
        self.assertEqual(payload["depends_on"], ["a", "b"])
        self.assertEqual(payload["priority"], 0)
        self.assertEqual(payload["role"], "qa")
        self.assertEqual(payload["write_scopes"], ["app/app:tests/**"])

    def test_invalid_options_do_not_mutate_board(self):
        create = ("task", "create", "--team", "t", "--title", "Review")
        for args in ((*create, "--depends-on", "a, ,b"), (*create, "--priority", "4"),
                     ("team", "settings", "t", "--max-parallel", "17"),
                     ("team", "settings", "t", "--auto-integrate", "maybe"),
                     ("task", "ask", "a", "--message", "  ")):
            with self.subTest(args=args):
                self.run_cli(*args, expected=2)
        self.assertEqual(_Handler.requests, [])

    def test_stale_progress_is_not_retried_as_current_worker(self):
        result = self.run_cli("task", "progress", "a", "--message", "Проверено",
                              worker=("a", "2"), expected=1)
        self.assertIn("устаревшая попытка", result.stderr)
        self.assertEqual(len(_Handler.requests), 1)
        body, _ = self.request("POST", "/api/tasks/a/progress")
        self.assertEqual(json.loads(body), {"message": "Проверено", "attempt": 2})

    def test_worker_cannot_update_another_task_or_drop_attempt(self):
        self.run_cli("task", "done", "b", worker=("a", "3"), expected=2)
        self.run_cli("task", "ask", "a", "--message", "Путь?", worker=("a", ""), expected=2)
        self.assertEqual(_Handler.requests, [])
        self.run_cli("task", "ask", "a", "--message", "Путь?", worker=("a", "3"))
        body, _ = self.request("POST", "/api/tasks/a/ask")
        self.assertEqual(json.loads(body), {"message": "Путь?", "attempt": 3})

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

    def test_team_delete_cli(self):
        self.run_cli("team", "delete", "tm-1")
        body, _ = self.request("POST", "/api/teams/tm-1/delete")
        self.assertEqual(json.loads(body), {})

    def test_models_refresh_cli(self):
        result = self.run_cli("models", "codex", "--refresh")
        self.assertIn("auto", result.stdout)
        self.request("GET", "/api/models?tool=codex&refresh=1")

    def test_task_reset_failed_cli(self):
        self.run_cli("task", "reset-failed", "tm-1")
        body, _ = self.request("POST", "/api/teams/tm-1/reset-failed")
        self.assertEqual(json.loads(body), {})

    def test_task_create_draft_update_and_publish_cli(self):
        self.run_cli("task", "create", "--team", "tm-1", "--title", "Draft", "--draft")
        body, _ = self.request("POST", "/api/tasks")
        self.assertTrue(json.loads(body)["draft"])
        self.run_cli("task", "update", "tk-1", "--title", "Refined", "--priority", "1")
        body, _ = self.request("POST", "/api/tasks/tk-1/update")
        self.assertEqual(json.loads(body), {"title": "Refined", "priority": 1})
        self.run_cli("task", "publish", "tk-1")
        self.request("POST", "/api/tasks/tk-1/publish")
        self.run_cli("task", "draft", "tk-1")
        self.request("POST", "/api/tasks/tk-1/draft")

    def test_task_create_plan_with_parent_cli(self):
        self.run_cli("task", "create", "--team", "tm-1", "--title", "Epic",
                     "--plan", "--parent", "tk-p")
        body, _ = self.request("POST", "/api/tasks")
        payload = json.loads(body)
        self.assertTrue(payload["plan"])
        self.assertEqual(payload["parent_id"], "tk-p")

    def test_team_webhook_settings_cli(self):
        self.run_cli("team", "settings", "t",
                     "--webhook-url", "https://example.com/hook",
                     "--webhook-secret", "s3cr3t")
        body, _ = self.request("POST", "/api/teams/t/update")
        self.assertEqual(json.loads(body), {
            "webhook_url": "https://example.com/hook",
            "webhook_secret": "s3cr3t",
        })

    def test_team_test_gate_and_human_review_cli(self):
        self.run_cli("team", "settings", "t",
                     "--test-command", "pytest",
                     "--require-tests", "true",
                     "--human-review", "true")
        body, _ = self.request("POST", "/api/teams/t/update")
        self.assertEqual(json.loads(body), {
            "test_command": "pytest",
            "require_tests": True,
            "human_review": True,
        })

    def test_webhook_delivery_and_signature(self):
        import hashlib
        import hmac
        import sys
        from unittest import mock
        sys.path.insert(0, str(ROOT / "sessions"))
        import api as sessions_api

        hook_url = self.base + "/webhook-test"
        team = {"id": "tm-w", "slug": "demo", "webhook_url": hook_url, "webhook_secret": "topsecret"}
        event = {"id": 42, "team_id": "tm-w", "task_id": "tk-1", "kind": "failed",
                 "message": "boom", "created_at": 1700000000}
        with mock.patch.object(sessions_api.orchestrator, "get_team", return_value=team):
            sessions_api._send_webhook(event)
        body, headers = self.request("POST", "/webhook-test")
        payload = json.loads(body)
        self.assertEqual(payload["event"], "failed")
        self.assertEqual(payload["team_id"], "tm-w")
        self.assertEqual(payload["task_id"], "tk-1")
        self.assertEqual(payload["message"], "boom")
        lower_headers = {k.lower(): v for k, v in headers.items()}
        self.assertEqual(lower_headers.get("x-agentport-event"), "failed")
        expected_sig = "sha256=" + hmac.new(b"topsecret", body, hashlib.sha256).hexdigest()
        self.assertEqual(lower_headers.get("x-agentport-signature"), expected_sig)


if __name__ == "__main__":
    unittest.main()
