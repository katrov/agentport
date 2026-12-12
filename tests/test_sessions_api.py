import importlib.util
import os
import pathlib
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
        cls.api = load_module("sessions_api", "sessions/api.py")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
        for key in ("AGENTPORT_STATE", "AGENTPORT_CLIPBOARD"):
            os.environ.pop(key, None)

    def setUp(self):
        with self.api.STATUS_LOCK:
            self.api.STATUSES.clear()
        try:
            os.remove(self.api.STATE_FILE)
        except OSError:
            pass

    def test_status_lifecycle(self):
        self.api.set_status("claude", "working")
        snap = self.api.statuses_snapshot()
        self.assertEqual(snap["claude"]["state"], "working")
        self.assertIn("updated", snap["claude"])
        self.api.clear_status("claude")
        self.assertNotIn("claude", self.api.statuses_snapshot())

    def test_saved_state_roundtrip(self):
        self.api._write_saved(["claude", "nope", "codex"])
        self.assertEqual(self.api._read_saved(), ["claude", "codex"])
        self.api._forget_saved("claude")
        self.assertEqual(self.api._read_saved(), ["codex"])

    def test_restore_starts_missing_with_resume(self):
        calls = []
        with mock.patch.object(self.api, "_read_saved", return_value=["claude", "cursor-agent"]), \
             mock.patch.object(self.api, "restore_layout", return_value=False), \
             mock.patch.object(self.api, "running_sessions", return_value=[]), \
             mock.patch.object(self.api, "start_session",
                               side_effect=lambda name, resume=False: calls.append((name, resume))), \
             mock.patch.object(self.api, "_persist_running", return_value=None):
            self.api.restore_sessions()
        self.assertEqual(calls, [("claude", True), ("cursor-agent", True)])

    def test_resume_map(self):
        self.assertEqual(self.api.RESUME["claude"], "claude --resume")
        self.assertEqual(self.api.RESUME["cursor-agent"], "cursor-agent --continue")
        self.assertEqual(self.api.RESUME["omp"], "omp --resume")

    def test_clipboard_roundtrip(self):
        with open(self.api.CLIPBOARD_FILE, "w", encoding="utf-8") as fh:
            fh.write("hello")
        self.assertEqual(self.api._read_clipboard(), "hello")

    def test_system_info(self):
        info = self.api.system_info()
        self.assertIsInstance(info, dict)
        self.assertIn("load", info)


if __name__ == "__main__":
    unittest.main()
