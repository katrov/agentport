import importlib.util
import json
import os
import pathlib
import queue
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load_module(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class SessionsApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        os.environ["AGENTPORT_STATE"] = os.path.join(cls.tmp.name, "sessions.json")
        os.environ["AGENTPORT_CLIPBOARD"] = os.path.join(cls.tmp.name, "clipboard.txt")
        os.environ["AGENTPORT_VAPID"] = os.path.join(cls.tmp.name, "vapid.json")
        os.environ["AGENTPORT_PUSH_SUBS"] = os.path.join(cls.tmp.name, "push-subs.json")
        os.environ["AGENTPORT_AUDIT_LOG"] = os.path.join(cls.tmp.name, "audit.log")
        cls.api = load_module("sessions_api", "sessions/api.py")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
        for key in ("AGENTPORT_STATE", "AGENTPORT_CLIPBOARD",
                    "AGENTPORT_VAPID", "AGENTPORT_PUSH_SUBS", "AGENTPORT_AUDIT_LOG"):
            os.environ.pop(key, None)

    def setUp(self):
        with self.api.STATUS_LOCK:
            self.api.STATUSES.clear()
        with self.api.EVENT_LOCK:
            self.api.EVENT_SUBSCRIBERS.clear()
            self.api.EVENT_HISTORY.clear()
            self.api.EVENT_NEXT_ID = 0
        for path in (self.api.STATE_FILE, self.api.VAPID_FILE, self.api.SUBS_FILE):
            try:
                os.remove(path)
            except OSError:
                pass

    def session_command(self, tool):
        """Команда с учётом capability-env, если agentport-env есть в PATH."""
        return "bash -lc " + self.api.shlex.quote(self.api._connector_env_prefix(tool) + tool)

    def test_status_lifecycle(self):
        self.api.set_status("claude", "working")
        snap = self.api.statuses_snapshot()
        self.assertEqual(snap["claude"]["state"], "working")
        self.assertIn("updated", snap["claude"])
        self.api.clear_status("claude")
        self.assertNotIn("claude", self.api.statuses_snapshot())

    def test_snapshot_keeps_worker_in_inactive_tmux_window(self):
        result = mock.Mock(returncode=0, stderr="", stdout="\n".join([
            "codex\t0\t\t\t\t20\t0\tbash\t1\t1\t1",
            "codex\t0\ttm-1\ttk-1\tworker\t10\t2\tcodex\t1\t0\t0",
        ]))
        with mock.patch.object(self.api, "tmux", return_value=result):
            snapshot = self.api.TeamRuntime.snapshot()
        self.assertEqual(snapshot["codex"]["task"], "tk-1")
        self.assertEqual(snapshot["codex"]["attempt"], 2)

    def test_saved_state_roundtrip(self):
        self.api._write_saved(["claude", "nope", "codex"])
        self.assertEqual(self.api._read_saved(), ["claude", "codex"])
        self.api._forget_saved("claude")
        self.assertEqual(self.api._read_saved(), ["codex"])

    def test_restore_starts_missing_with_resume(self):
        calls = []
        with mock.patch.object(self.api, "_read_saved", return_value=["claude", "grok"]), \
             mock.patch.object(self.api, "restore_layout", return_value=False), \
             mock.patch.object(self.api, "running_sessions", return_value=[]), \
             mock.patch.object(self.api, "start_session",
                               side_effect=lambda name, resume=False, **kwargs: calls.append((name, resume))), \
             mock.patch.object(self.api, "_persist_running", return_value=None):
            self.api.restore_sessions()
        self.assertEqual(calls, [("claude", True), ("grok", True)])

    def test_resume_map(self):
        self.assertEqual(self.api.RESUME["claude"], "claude --resume")
        self.assertEqual(self.api.RESUME["grok"], "grok --continue")
        self.assertEqual(self.api.RESUME["omp"], "omp --resume")

    def test_allocate_lead_session_avoids_foreign_session(self):
        with mock.patch.object(self.api, "running_sessions", return_value=["claude"]), \
             mock.patch.object(self.api, "session_meta", return_value={}):
            self.assertEqual(
                self.api.allocate_lead_session("claude", "claude", "tm-1"), "claude-2",
            )
        with mock.patch.object(self.api, "running_sessions", return_value=["claude"]), \
             mock.patch.object(
                 self.api, "session_meta",
                 return_value={"claude": {"team": "tm-1", "role": "lead"}},
             ):
            self.assertEqual(
                self.api.allocate_lead_session("claude", "claude", "tm-1"), "claude",
            )

    def test_clipboard_roundtrip(self):
        with open(self.api.CLIPBOARD_FILE, "w", encoding="utf-8") as fh:
            fh.write("hello")
        self.assertEqual(self.api._read_clipboard(), "hello")

    def test_emit_event(self):
        events = queue.Queue()
        with self.api.EVENT_LOCK:
            self.api.EVENT_SUBSCRIBERS.append(events)
        try:
            self.api.set_status("codex", "waiting")
            event = events.get_nowait()
            self.assertEqual(event["kind"], "status")
            self.assertEqual(event["name"], "codex")
            self.assertEqual(event["state"], "waiting")
        finally:
            with self.api.EVENT_LOCK:
                if events in self.api.EVENT_SUBSCRIBERS:
                    self.api.EVENT_SUBSCRIBERS.remove(events)

    def test_team_view_redacts_webhook_secret(self):
        view = self.api._public_team({"id": "tm-1", "webhook_secret": "hidden", "slug": "demo"})
        self.assertNotIn("webhook_secret", view)
        self.assertTrue(view["webhook_secret_configured"])
        empty = self.api._public_team({"id": "tm-2", "webhook_secret": ""})
        self.assertFalse(empty["webhook_secret_configured"])

    def test_review_requires_human_or_assigned_member(self):
        handler = object.__new__(self.api.Handler)
        handler.headers = {"Remote-User": "qa"}
        task = {"team_id": "tm-1", "reviewer_id": "mb-1", "reviewer_session": "reviewer"}
        with mock.patch.object(self.api.orchestrator, "get_team", return_value={"human_review": False}), \
             mock.patch.object(self.api.orchestrator, "members", return_value=[{"id": "mb-1", "name": "qa"}]):
            self.assertTrue(handler._review_authorized(task))
            handler.headers["Remote-User"] = "intruder"
            self.assertFalse(handler._review_authorized(task))
        handler.headers = {"Remote-User": "human"}
        with mock.patch.object(self.api.orchestrator, "get_team", return_value={"human_review": True}), \
             mock.patch.object(self.api.orchestrator, "members", return_value=[]):
            self.assertTrue(handler._review_authorized(task))

    def test_emit_assigns_ids_and_overflow_requests_resync(self):
        events = queue.Queue(maxsize=1)
        with self.api.EVENT_LOCK:
            self.api.EVENT_SUBSCRIBERS.append(events)
        try:
            self.api.emit("orchestration", {"task": "a"})
            self.api.emit("orchestration", {"task": "b"})
            event = events.get_nowait()
            self.assertTrue(event["resync"])
            self.assertGreater(event["event_id"], 0)
        finally:
            with self.api.EVENT_LOCK:
                if events in self.api.EVENT_SUBSCRIBERS:
                    self.api.EVENT_SUBSCRIBERS.remove(events)

    def test_system_info(self):
        info = self.api.system_info()
        self.assertIsInstance(info, dict)
        if hasattr(os, "getloadavg"):
            self.assertIn("load", info)

    def test_push_key(self):
        with open(self.api.VAPID_FILE, "w", encoding="utf-8") as fh:
            json.dump({"publicKey": "pub", "privateKey": "priv"}, fh)
        self.assertEqual(self.api._load_vapid(), {"publicKey": "pub", "privateKey": "priv"})

    def test_push_subs_roundtrip(self):
        self.api._save_subs([{"endpoint": "https://x"}, {"endpoint": "https://y"}])
        self.assertEqual(
            [s["endpoint"] for s in self.api._load_subs()], ["https://x", "https://y"]
        )

    def test_missing_credentials(self):
        with mock.patch.dict(self.api.os.environ,
                             {"GIGACHAT_CREDENTIALS": "", "GLM_API_KEY": "",
                              "ANTHROPIC_API_KEY": ""}):
            result = self.api.missing_credentials()
        self.assertIn("gigachat", result)
        self.assertTrue(result["gigachat"]["hard"])
        self.assertEqual(result["gigachat"]["missing"][0]["var"], "GIGACHAT_CREDENTIALS")
        self.assertIn("claude", result)
        self.assertFalse(result["claude"]["hard"])
        self.assertNotIn("cursor-agent", result)

    def test_credentials_present(self):
        with mock.patch.dict(self.api.os.environ,
                             {"GIGACHAT_CREDENTIALS": "x", "GLM_API_KEY": "y"}):
            self.assertNotIn("gigachat", self.api.missing_credentials())
            self.assertNotIn("glm", self.api.missing_credentials())

    def test_running_sessions_skips_dead_panes(self):
        def fake_tmux(*args):
            return mock.Mock(returncode=0,
                             stdout="claude\t0\ngrok-2\t1\ncodex\t0\ncodex\t1\n")

        with mock.patch.object(self.api, "tmux", side_effect=fake_tmux):
            self.assertEqual(self.api.running_sessions(), ["claude", "codex"])

    def test_start_session_recreates_dead_session(self):
        calls = []

        def fake_tmux(*args):
            calls.append(args)
            return mock.Mock(returncode=0, stdout="")

        with mock.patch.object(self.api, "tmux", side_effect=fake_tmux), \
                mock.patch.object(self.api, "running_sessions", return_value=[]):
            self.api.start_session("claude-2")
        self.assertIn(("kill-session", "-t", "claude-2"), calls)
        self.assertIn(
            ("new-session", "-d", "-s", "claude-2", self.session_command("claude")), calls)

    def test_push_status_and_test(self):
        vapid = {"publicKey": "pub", "privateKey": "priv"}
        subs = [{"endpoint": "a"}, {"endpoint": "b"}]

        def fake_send(sub, payload, v):
            return 0 if sub["endpoint"] == "a" else 2

        with mock.patch.object(self.api, "_load_vapid", return_value=vapid), \
                mock.patch.object(self.api, "_load_subs", return_value=subs), \
                mock.patch.object(self.api.os.path, "isfile", return_value=True), \
                mock.patch.object(self.api, "_send_push", side_effect=fake_send), \
                mock.patch.object(self.api, "_save_subs") as save:
            status = self.api.push_status()
            result = self.api.push_test()
        self.assertTrue(status["vapid"])
        self.assertEqual(status["subscriptions"], 2)
        self.assertTrue(status["sender"])
        self.assertTrue(result["ok"])
        self.assertEqual(result["sent"], 1)
        self.assertEqual(result["dead_removed"], 1)
        save.assert_called_once()

    def test_push_test_requires_vapid(self):
        with mock.patch.object(self.api, "_load_vapid", return_value=None), \
                mock.patch.object(self.api, "_load_subs", return_value=[]), \
                mock.patch.object(self.api.os.path, "isfile", return_value=True):
            result = self.api.push_test()
        self.assertFalse(result["ok"])
        self.assertIn("VAPID", result["error"])

    def test_session_mouse_state(self):
        with mock.patch.object(self.api, "tmux",
                               return_value=mock.Mock(returncode=0, stdout="mouse off\n")):
            self.assertEqual(self.api.session_mouse("claude"), "off")
        with mock.patch.object(self.api, "tmux",
                               return_value=mock.Mock(returncode=0, stdout="")):
            self.assertEqual(self.api.session_mouse("claude"), "on")

    def test_session_ok_multiple_instances(self):
        self.assertTrue(self.api.session_ok("claude"))
        self.assertTrue(self.api.session_ok("claude-2"))
        self.assertTrue(self.api.session_ok("grok-3"))
        self.assertFalse(self.api.session_ok("cursor-agent-3"))
        self.assertFalse(self.api.session_ok("claude-2-3"))
        self.assertFalse(self.api.session_ok("rm -rf"))

    def test_start_instance_uses_base_tool(self):
        calls = []
        with mock.patch.object(self.api, "tmux", side_effect=lambda *a: calls.append(a)), \
             mock.patch.object(self.api, "running_sessions", return_value=[]):
            self.api.start_session("claude-2")
        self.assertIn(
            ("new-session", "-d", "-s", "claude-2", self.session_command("claude")), calls)

    def test_start_session_with_model(self):
        calls = []
        with mock.patch.object(self.api, "tmux", side_effect=lambda *a: calls.append(a)), \
             mock.patch.object(self.api, "running_sessions", return_value=[]):
            self.api.start_session("claude-2", model="opus")
        command = "bash -lc " + self.api.shlex.quote(self.api._connector_env_prefix("claude") + "claude --model opus")
        self.assertIn(
            ("new-session", "-d", "-s", "claude-2", "-e", "AGENTPORT_MODEL=opus", command), calls)
        self.assertIn(("set-option", "-t", "=claude-2:", "@model", "opus"), calls)

    def test_dsh_headless_session_gets_prompt_on_command_line(self):
        calls = []
        def fake_tmux(*args):
            calls.append(args)
            return mock.Mock(returncode=0)

        with mock.patch.object(self.api, "tmux", side_effect=fake_tmux), \
             mock.patch.object(self.api, "running_sessions", return_value=[]), \
             mock.patch.object(self.api.os.path, "isfile", return_value=True):
            self.api.start_session("dsh", role="worker", prompt="Сделай план")
        command = next(call[-1] for call in calls
                       if call[:3] == ("new-session", "-d", "-s") and call[3] == "dsh")
        self.assertIn("dsh --profile headless", command)
        self.assertIn(self.api.DSH_HEADLESS_PATCH, command)
        self.assertIn("Сделай план", command)

    def test_launch_worker_for_dsh_skips_send_assignment(self):
        task = {"id": "tk-1", "owner_session": "dsh", "project": "agentport",
                "team_id": "tm-1", "model": ""}
        with mock.patch.object(self.api, "start_session") as start_session, \
             mock.patch.object(self.api, "_send_assignment") as send_assignment:
            self.api._launch_worker(task, "/tmp/ws", {})
        self.assertIn("agentport task accept tk-1", start_session.call_args.kwargs["prompt"])
        send_assignment.assert_not_called()

    def test_dsh_headless_patch_enables_credentials(self):
        text = (ROOT / "sessions" / "dsh-headless.patch.yml").read_text(encoding="utf-8")
        for name in ("credentials", "authorization", "deepseek-account"):
            self.assertIn(f"- id: {name}", text)

    def test_start_session_with_task_without_attempt_env(self):
        calls = []
        with mock.patch.object(self.api, "tmux", side_effect=lambda *a: calls.append(a)), \
             mock.patch.object(self.api, "running_sessions", return_value=[]):
            self.api.start_session("reviewer-1", task="tk-1", env={})
        self.assertIn(("set-option", "-t", "=reviewer-1:", "@task", "tk-1"), calls)
        self.assertFalse(any(
            call[:2] == ("set-option", "-t") and len(call) > 3 and call[3] == "@attempt"
            for call in calls
        ))

    def test_launch_reviewer_includes_attempt_env(self):
        task = {"id": "tk-1", "attempt": 3, "reviewer_session": "rev-1"}
        team = {"id": "tm-1", "project": "agentport", "slug": "demo"}
        with mock.patch.object(self.api.orchestrator, "get_task", return_value=task), \
             mock.patch.object(self.api, "start_session") as start_session, \
             mock.patch.object(self.api, "_send_assignment"):
            self.api._launch_reviewer("tk-1", "rev-1", "codex", "", team)
        self.assertEqual(
            start_session.call_args.kwargs["env"]["AGENTPORT_TASK_ATTEMPT"], "3",
        )
        self.assertEqual(start_session.call_args.kwargs["role"], "reviewer")

    def test_grok_managed_session_auto_approves(self):
        calls = []

        def fake_tmux(*args):
            calls.append(args)
            return mock.Mock(returncode=0)

        with mock.patch.object(self.api, "tmux", side_effect=fake_tmux), \
             mock.patch.object(self.api, "running_sessions", return_value=[]):
            self.api.start_session("grok", role="worker", model="grok-4.7")
        command = "bash -lc " + self.api.shlex.quote(
            self.api._connector_env_prefix("grok")
            + "grok --model grok-4.7 --trust --always-approve"
        )
        self.assertIn(
            ("new-session", "-d", "-s", "grok", "-e",
             "AGENTPORT_MODEL=grok-4.7", command), calls)

    def test_team_runtime_available_grok_file_auth(self):
        with tempfile.TemporaryDirectory() as home:
            base_env = {
                "HOME": home,
                "GROK_HOME": "",
                "GROK_BUILD_API_KEY": "",
                "GROK_API_KEY": "",
            }
            with mock.patch.dict(self.api.os.environ, base_env), \
                 mock.patch.object(self.api, "available_tools", return_value=["grok"]):
                runtime = self.api.TeamRuntime
                self.assertFalse(runtime.available({"tool": "grok"}))
                grok_dir = os.path.join(home, ".grok")
                os.makedirs(grok_dir, exist_ok=True)
                with open(os.path.join(grok_dir, "auth.json"), "w", encoding="utf-8") as fh:
                    fh.write('{"token": "ok"}')
                self.assertTrue(runtime.available({"tool": "grok"}))

    def test_team_runtime_allows_soft_missing_credentials(self):
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(
                self.api.os.environ,
                {"HOME": home, "XDG_CONFIG_HOME": os.path.join(home, ".config"),
                 "GIGACHAT_CREDENTIALS": "", "ANTHROPIC_API_KEY": "",
                 "CLAUDE_CODE_OAUTH_TOKEN": ""},
        ), mock.patch.object(
            self.api, "available_tools",
            return_value=["claude", "gigachat", "shell", "omp"],
        ):
            runtime = self.api.TeamRuntime
            self.assertFalse(runtime.available({"tool": "claude"}))
            self.assertTrue(runtime.available({"tool": "omp"}))
            self.assertFalse(runtime.available({"tool": "gigachat"}))
            self.assertFalse(runtime.available({"tool": "shell"}))

    def test_team_runtime_available_with_env_or_auth_files(self):
        with tempfile.TemporaryDirectory() as home:
            base_env = {
                "HOME": home,
                "XDG_CONFIG_HOME": os.path.join(home, ".config"),
                "GIGACHAT_CREDENTIALS": "",
                "ANTHROPIC_API_KEY": "",
                "CLAUDE_CODE_OAUTH_TOKEN": "",
            }
            with mock.patch.dict(self.api.os.environ, base_env), mock.patch.object(
                self.api, "available_tools",
                return_value=["claude", "gigachat"],
            ):
                runtime = self.api.TeamRuntime
                # Файловый логин Claude (~/.claude/.credentials.json).
                claude_dir = os.path.join(home, ".claude")
                os.makedirs(claude_dir, exist_ok=True)
                with open(os.path.join(claude_dir, ".credentials.json"), "w", encoding="utf-8") as fh:
                    fh.write('{"claudeAiOauth": {"accessToken": "tok"}}')
                self.assertTrue(runtime.available({"tool": "claude"}))

                # Жёсткие креды GigaChat по-прежнему обязательны.
                self.assertFalse(runtime.available({"tool": "gigachat"}))

            with mock.patch.dict(
                self.api.os.environ,
                {**base_env, "ANTHROPIC_API_KEY": "sk-ant", "GIGACHAT_CREDENTIALS": "giga-key"},
            ), mock.patch.object(
                self.api, "available_tools",
                return_value=["claude", "gigachat"],
            ):
                self.assertTrue(self.api.TeamRuntime.available({"tool": "claude"}))
                self.assertTrue(self.api.TeamRuntime.available({"tool": "gigachat"}))

    def test_stop_team_sessions_kills_only_team_sessions(self):
        snapshot = {
            "claude": {"team": "tm-1"},
            "codex": {"team": "tm-2"},
        }
        with mock.patch.object(self.api.TeamRuntime, "snapshot", return_value=snapshot), \
             mock.patch.object(self.api, "kill_session") as kill_session:
            self.api._stop_team_sessions("tm-1")
        kill_session.assert_called_once_with("claude")

    def test_send_assignment_waits_before_enter(self):
        calls = []

        def fake_tmux(*args):
            calls.append(("tmux", args))
            return mock.Mock(returncode=0)

        def fake_sleep(seconds):
            calls.append(("sleep", seconds))

        with mock.patch.object(self.api, "tmux", side_effect=fake_tmux), \
             mock.patch.object(self.api, "running_sessions", return_value=["claude"]), \
             mock.patch.object(self.api.time, "sleep", side_effect=fake_sleep):
            self.api._send_assignment("claude", "hello")
        self.assertEqual(calls, [
            ("sleep", 1.2),
            ("tmux", ("send-keys", "-l", "-t", "=claude:", "hello")),
            ("sleep", 1.0),
            ("tmux", ("send-keys", "-t", "=claude:", "Enter")),
        ])

    def test_instance_count_and_limit(self):
        with mock.patch.object(
                self.api, "running_sessions",
                return_value=["claude", "claude-2", "claude-3", "claude-4", "claude-5", "codex"]):
            self.assertEqual(self.api.instance_count("claude"), 5)
            self.assertEqual(self.api.instance_count("codex"), 1)
            self.assertEqual(self.api.MAX_INSTANCES, 5)

    def test_project_list_and_session_projects(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "my-app"))
            os.makedirs(os.path.join(d, "katrov.dev"))
            os.makedirs(os.path.join(d, "bad name"))
            with mock.patch.object(self.api, "PROJECTS_DIR", d):
                self.assertEqual(self.api.project_list(), ["katrov.dev", "my-app"])

    def test_launcher_accepts_dotted_project_slugs(self):
        launcher = (ROOT / "agent-launcher").read_text(encoding="utf-8")
        self.assertIn('""|*[!a-z0-9.-]*) project="" ;;', launcher)

    def test_start_session_with_project(self):
        calls = []
        with mock.patch.object(self.api, "tmux", side_effect=lambda *a: calls.append(a)), \
             mock.patch.object(self.api, "running_sessions", return_value=[]):
            self.api.start_session("claude-2", project="my-app")
        expected = ("new-session", "-d", "-s", "claude-2", "-c",
                    os.path.join(self.api.PROJECTS_DIR, "my-app"),
                    self.session_command("claude"))
        self.assertIn(expected, calls)
        self.assertIn(("set-option", "-t", "=claude-2:", "@project", "my-app"), calls)

    def test_project_list_creates_root(self):
        with tempfile.TemporaryDirectory() as d:
            target = os.path.join(d, "projects")
            with mock.patch.object(self.api, "PROJECTS_DIR", target):
                self.assertEqual(self.api.project_list(), [])
                self.assertTrue(os.path.isdir(target))


if __name__ == "__main__":
    unittest.main()
