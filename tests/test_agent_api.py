import importlib.util
import json
import os
import pathlib
import tempfile
import threading
import unittest
from unittest import mock
from urllib.request import Request, urlopen

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load_module(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class AgentApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.projects = os.path.join(cls.tmp.name, "projects")
        os.makedirs(os.path.join(cls.projects, "demo"))
        os.environ["AGENTPORT_STATE"] = os.path.join(cls.tmp.name, "sessions.json")
        os.environ["AGENTPORT_CLIPBOARD"] = os.path.join(cls.tmp.name, "clipboard.txt")
        os.environ["AGENTPORT_VAPID"] = os.path.join(cls.tmp.name, "vapid.json")
        os.environ["AGENTPORT_PUSH_SUBS"] = os.path.join(cls.tmp.name, "push-subs.json")
        os.environ["AGENTPORT_AUDIT_LOG"] = os.path.join(cls.tmp.name, "audit.log")
        os.environ["AGENTPORT_PROJECTS"] = cls.projects
        cls.api = load_module("sessions_agent_api", "sessions/api.py")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
        for key in ("AGENTPORT_STATE", "AGENTPORT_CLIPBOARD", "AGENTPORT_VAPID",
                    "AGENTPORT_PUSH_SUBS", "AGENTPORT_AUDIT_LOG", "AGENTPORT_PROJECTS"):
            os.environ.pop(key, None)

    def test_notification_is_normalized(self):
        payload = self.api.agent_notification({
            "title": "Codex",
            "body": "Нужно проверить diff",
            "url": "/",
            "source": "codex",
        })
        self.assertEqual(payload["title"], "Codex")
        self.assertEqual(payload["body"], "Нужно проверить diff")
        self.assertEqual(payload["source"], "codex")
        self.assertEqual(payload["tag"], "agentport-agent")

    def test_notification_rejects_bad_input(self):
        for data in (
            {"body": ""},
            {"body": "x", "url": "https://evil.example"},
            {"body": "x", "url": "//evil.example"},
            {"body": "x", "source": "../bad"},
            {"body": "x", "tag": "bad tag"},
        ):
            with self.assertRaises(ValueError, msg=data):
                self.api.agent_notification(data)

    def test_ui_open_and_focus_commands(self):
        command = self.api.agent_ui_command({
            "action": "open",
            "tool": "claude",
            "session": "claude-2",
            "project": "demo",
            "source": "codex",
        })
        self.assertEqual(command, {
            "action": "open",
            "tool": "claude",
            "session": "claude-2",
            "project": "demo",
            "source": "codex",
        })
        focus = self.api.agent_ui_command({"action": "focus", "tool": "cli:codex"})
        self.assertEqual(focus, {"action": "focus", "tool": "cli:codex"})

    def test_ui_page_and_project_commands(self):
        page = self.api.agent_ui_command({"action": "page", "path": "/projects.html?project=demo"})
        self.assertEqual(page["path"], "/projects.html?project=demo")
        project = self.api.agent_ui_command({"action": "project", "project": "demo"})
        self.assertEqual(project["project"], "demo")

    def test_ui_rejects_bad_or_unknown_project(self):
        with self.assertRaises(ValueError):
            self.api.agent_ui_command({"action": "project", "project": "missing"})
        with self.assertRaises(ValueError):
            self.api.agent_ui_command({"action": "page", "path": "/../secret"})
        with self.assertRaises(ValueError):
            self.api.agent_ui_command({"action": "open", "tool": "claude", "project": "missing"})
        with self.assertRaises(ValueError):
            self.api.agent_ui_command({"action": "nope", "tool": "claude"})

    def test_open_shared_url_uses_open_url(self):
        with mock.patch.dict(os.environ, {"AGENTPORT_OPEN_URL_BIN": "/usr/local/bin/open-url"}), \
             mock.patch.object(self.api.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0, stderr="")
            self.assertEqual(self.api.open_shared_url("https://example.com"), "open-url")
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0], ["/usr/local/bin/open-url", "https://example.com"])

    def test_open_shared_url_rejects_bad_scheme(self):
        with self.assertRaises(ValueError):
            self.api.open_shared_url("file:///etc/passwd")

    def test_capabilities_include_agent_commands(self):
        with mock.patch.object(self.api, "AGENT_SKILL_PATH", os.path.join(self.tmp.name, "missing")):
            caps = self.api.agent_capabilities()
        self.assertTrue(caps["ok"])
        self.assertIn("focus", caps["ui"]["actions"])
        self.assertIn("agentport open <url>", caps["commands"])
        self.assertIsNone(caps["skill"])

    def test_custom_push_prunes_dead_subscriptions(self):
        with open(self.api.VAPID_FILE, "w", encoding="utf-8") as fh:
            json.dump({"publicKey": "pub", "privateKey": "priv"}, fh)
        self.api._save_subs([{"endpoint": "https://live"}, {"endpoint": "https://dead"}])
        with mock.patch.object(self.api, "_send_push", side_effect=[0, 2]), \
             mock.patch.object(self.api.os.path, "isfile", return_value=True):
            result = self.api.push_custom({"title": "x", "body": "y"})
        self.assertEqual(result["sent"], 1)
        self.assertEqual([s["endpoint"] for s in self.api._load_subs()], ["https://live"])

    def test_http_agent_endpoints(self):
        server = self.api.ThreadingHTTPServer(("127.0.0.1", 0), self.api.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_address[1]}"

        def call(method, path, payload=None):
            data = json.dumps(payload).encode("utf-8") if payload is not None else None
            headers = {"X-Agentport": "1"}
            if data:
                headers["Content-Type"] = "application/json"
            req = Request(base + path, data=data, method=method, headers=headers)
            with urlopen(req, timeout=5) as response:
                return response.status, json.loads(response.read())

        try:
            status, body = call("GET", "/api/agent/capabilities")
            self.assertEqual(status, 200)
            self.assertTrue(body["ok"])
            status, body = call("POST", "/api/agent/ui", {
                "action": "open", "tool": "claude", "project": "demo",
            })
            self.assertEqual(status, 200)
            self.assertEqual(body["action"], "open")
            status, body = call("POST", "/api/agent/notify", {
                "title": "codex", "body": "Need review",
            })
            self.assertEqual(status, 200)
            self.assertTrue(body["ok"])
            with tempfile.NamedTemporaryFile("w", delete=False) as fh:
                fh.write("#!/bin/sh\nexit 0\n")
                opener = fh.name
            os.chmod(opener, 0o755)
            try:
                with mock.patch.dict(os.environ, {"AGENTPORT_OPEN_URL_BIN": opener}):
                    status, body = call("POST", "/api/agent/open", {
                        "url": "https://example.com",
                    })
                self.assertEqual(status, 200)
                self.assertEqual(body["via"], "open-url")
            finally:
                os.unlink(opener)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
