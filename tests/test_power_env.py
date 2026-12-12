import importlib.util
import os
import pathlib
import tempfile
import unittest


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PowerEnvTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        os.environ["AGENTPORT_REPO"] = cls.tmp.name
        os.environ["AGENTPORT_ENV_APPLY"] = "0"
        cls.env_file = pathlib.Path(cls.tmp.name) / ".env"
        cls.env_file.write_text("# comment\nTZ=Europe/Moscow\nGUI=0\n", encoding="utf-8")
        cls.api = load_module("power_api", "power/api.py")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
        for key in ("AGENTPORT_REPO", "AGENTPORT_ENV_APPLY"):
            os.environ.pop(key, None)

    def setUp(self):
        self.env_file.write_text("# comment\nTZ=Europe/Moscow\nGUI=0\n", encoding="utf-8")

    def test_read_env(self):
        self.assertEqual(self.api.read_env()["TZ"], "Europe/Moscow")

    def test_write_env_update_and_add(self):
        self.api.write_env("TZ", "Europe/Berlin")
        self.api.write_env("SHELL_MEM", "4g")
        env = self.api.read_env()
        self.assertEqual(env["TZ"], "Europe/Berlin")
        self.assertEqual(env["SHELL_MEM"], "4g")
        self.assertIn("# comment", self.env_file.read_text(encoding="utf-8"))

    def test_delete_env(self):
        self.api.delete_env("GUI")
        self.assertNotIn("GUI", self.api.read_env())

    def test_apply_disabled(self):
        self.assertFalse(self.api.apply_env()["applying"])
