import importlib.util
import os
import pathlib
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load_module(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RequestSecurityTest(unittest.TestCase):
    def test_caddy_strips_spoofed_remote_headers_before_auth(self):
        caddy = (ROOT / "Caddyfile").read_text(encoding="utf-8")
        self.assertIn("order request_header before forward_auth", caddy)
        for name in ("Caddyfile", "Caddyfile.localhost"):
            text = (ROOT / name).read_text(encoding="utf-8")
            for header in ("Remote-User", "Remote-Groups", "Remote-Name", "Remote-Email"):
                self.assertIn("request_header -" + header, text, name)

    def test_shared_audit_writes_to_configured_file(self):
        from shared import agentport_http
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "audit.log")
            with mock.patch.object(agentport_http, "AUDIT_LOG", path):
                line = agentport_http.audit("test.action", "key=value", user="alice")
            self.assertIn("user=alice action=test.action key=value", line)
            self.assertIn("user=alice action=test.action key=value",
                          pathlib.Path(path).read_text(encoding="utf-8"))

    def test_origin_checks_in_all_apis(self):
        for rel in ("power/api.py", "sessions/api.py", "git/api.py",
                    "git/secret_helper.py", "projects/api.py"):
            api = load_module("origin_" + rel.replace("/", "_"), rel)
            same = api.same_origin
            self.assertTrue(same({}))
            self.assertTrue(same({"Host": "app.example.com",
                                  "Origin": "https://app.example.com",
                                  "Sec-Fetch-Site": "same-origin"}))
            self.assertTrue(same({"Host": "localhost:8080",
                                  "Origin": "http://localhost:8080"}))
            self.assertFalse(same({"Host": "app.example.com",
                                   "Origin": "https://evil.example"}))
            self.assertFalse(same({"Host": "app.example.com",
                                   "Origin": "https://app.example.com",
                                   "Sec-Fetch-Site": "cross-site"}))
            self.assertFalse(same({"Host": "app.example.com",
                                   "Origin": "null"}))


if __name__ == "__main__":
    unittest.main()
