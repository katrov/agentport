import importlib.util
import os
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load_module(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class GitApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        os.environ["SSH_DIR"] = os.path.join(cls.tmp.name, "ssh")
        os.environ["SSH_SHARED_DIR"] = os.path.join(cls.tmp.name, "shared-ssh")
        os.environ["SSH_KEY_COMMENT"] = "test"
        cls.api = load_module("git_api", "git/api.py")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
        for key in ("SSH_DIR", "SSH_SHARED_DIR", "SSH_KEY_COMMENT"):
            os.environ.pop(key, None)

    def test_parse_gh(self):
        code, url = self.api.parse_flow([
            "! First copy your one-time code: DEDD-8283",
            "Open this URL: https://github.com/login/device",
        ])
        self.assertEqual(code, "DEDD-8283")
        self.assertEqual(url, "https://github.com/login/device")

    def test_parse_glab(self):
        code, url = self.api.parse_flow([
            "First copy your one-time code: 8Q2J-KP4M",
            "Open https://gitlab.com/oauth/device",
        ])
        self.assertEqual(code, "8Q2J-KP4M")
        self.assertIn("gitlab.com", url)

    def test_parse_none(self):
        self.assertEqual(self.api.parse_flow(["no code here"]), (None, None))

    def test_ssh_generate_idempotent(self):
        os.makedirs(self.api.SHARED_SSH_DIR, exist_ok=True)
        state = self.api.generate_ssh()
        self.assertTrue(state["exists"])
        self.assertTrue(state["public_key"].startswith("ssh-ed25519 "))
        self.assertTrue(state["fingerprint"])
        with open(os.path.join(self.api.SSH_DIR, "id_ed25519"), encoding="utf-8") as fh:
            private_key = fh.read()
        with open(os.path.join(self.api.SHARED_SSH_DIR, "id_ed25519"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), private_key)
        with open(os.path.join(self.api.SHARED_SSH_DIR, "id_ed25519.pub"), encoding="utf-8") as fh:
            self.assertEqual(fh.read().strip(), state["public_key"])
        again = self.api.generate_ssh()
        self.assertEqual(state["fingerprint"], again["fingerprint"])


if __name__ == "__main__":
    unittest.main()
