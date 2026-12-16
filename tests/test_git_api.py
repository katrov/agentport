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
        os.environ["AGENTPORT_GIT_HOSTS"] = os.path.join(cls.tmp.name, "git-hosts.json")
        cls.api = load_module("git_api", "git/api.py")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
        for key in ("SSH_DIR", "SSH_SHARED_DIR", "SSH_KEY_COMMENT", "AGENTPORT_GIT_HOSTS"):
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

    def test_hosts_default_and_add_remove(self):
        hosts = self.api.load_hosts()
        self.assertEqual(hosts["gh"], [self.api.GH_HOST])
        self.assertEqual(hosts["glab"], [self.api.GLAB_HOST])

        ok, _ = self.api.add_host("gh", "github.enterprise.example.com")
        self.assertTrue(ok)
        hosts = self.api.load_hosts()
        self.assertIn("github.enterprise.example.com", hosts["gh"])
        self.assertEqual(hosts["glab"], [self.api.GLAB_HOST])

        ok, _ = self.api.remove_host("gh", "github.enterprise.example.com")
        self.assertTrue(ok)
        self.assertNotIn("github.enterprise.example.com", self.api.load_hosts()["gh"])

    def test_remove_default_host_rejected(self):
        ok, detail = self.api.remove_host("gh", self.api.GH_HOST)
        self.assertFalse(ok)
        self.assertIn("по умолчанию", detail)

    def test_valid_host(self):
        self.assertTrue(self.api.valid_host("gitlab.corp.example.com"))
        self.assertFalse(self.api.valid_host("https://gitlab.corp.example.com"))
        self.assertFalse(self.api.valid_host(""))


if __name__ == "__main__":
    unittest.main()
