import importlib.util
import json
import pathlib
import re
import tempfile
import threading
import unittest
from unittest import mock
from urllib import error, request

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load_module(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def request_json(base, method, path, body=None, headers=None):
    opener = request.build_opener(request.ProxyHandler({}))
    data = None
    hdrs = dict(headers or {})
    if body is not None:
        data = json.dumps(body).encode()
        hdrs.setdefault("Content-Type", "application/json")
    req = request.Request(base + path, data=data, method=method, headers=hdrs)
    try:
        with opener.open(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode())
    except error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode())


class GitSecretAuthTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.helper = load_module("git_secret_helper", "git/secret_helper.py")
        cls.auth = load_module("shared_git_auth", "shared/git_auth.py")
        cls.compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
        cls.page = (ROOT / "portal" / "git.html").read_text(encoding="utf-8")

    def test_helper_service_is_isolated_from_secrets(self):
        match = re.search(
            r"^  git-auth-helper:\n(.*?)(?=^  \S[^\n]*:\n|^volumes:\n|^networks:\n)",
            self.compose,
            re.S | re.M,
        )
        self.assertIsNotNone(match)
        block = match.group(1)
        self.assertNotIn("./secrets", block)
        self.assertNotIn("AGENTPORT_SECRETS_DIR", block)
        self.assertNotIn("net_secrets", block)
        self.assertIn("agenthome:/root", block)
        self.assertIn("cap_drop:", block)
        self.assertIn("no-new-privileges:true", block)
        self.assertIn("read_only: true", block)
        self.assertIn("- net_power", block)
        self.assertIn("- net_edge", block)
        self.assertIn("git-auth-helper:8098", self.compose)
        self.assertIn("AGENTPORT_GIT_AUTH_URL: http://git-auth-helper:8098", self.compose)
        vpn = (ROOT / "scripts" / "vpn-setup.sh").read_text(encoding="utf-8")
        self.assertIn("git-auth-helper", vpn)

    def test_helper_host_list_uses_defaults_and_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp, "hosts.json")
            path.write_text(json.dumps({
                "gh": ["github.com", "github.enterprise.example"],
                "glab": ["bad host", "gitlab.example.com"],
            }), encoding="utf-8")
            hosts = self.auth.load_git_hosts(str(path), "github.com", "gitlab.com")
            self.assertEqual(hosts["gh"], ["github.com", "github.enterprise.example"])
            self.assertEqual(hosts["glab"], ["gitlab.com", "gitlab.example.com"])
            self.assertEqual(
                self.auth.load_git_hosts(str(path) + ".missing", "github.com", "gitlab.com"),
                {"gh": ["github.com"], "glab": ["gitlab.com"]},
            )

    def test_helper_rejects_unconfigured_host(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = pathlib.Path(tmp, "hosts.yml")
            cfg.write_text("old\n", encoding="utf-8")
            with mock.patch.object(self.helper, "token_login") as login:
                ok, detail = self.helper.login_with_token(
                    "gh", "evil.example", "TOKEN",
                    allowed_hosts={"gh": ["github.com"], "glab": ["gitlab.com"]},
                    config_files={"gh": str(cfg)},
                )
            self.assertFalse(ok)
            self.assertIn("не добавлен", detail)
            login.assert_not_called()
            self.assertEqual(cfg.read_text(encoding="utf-8"), "old\n")

    def test_helper_restores_config_when_token_is_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = pathlib.Path(tmp, "config.yml")
            cfg.write_text("old-token\n", encoding="utf-8")

            def fake_login(provider, host, token):
                cfg.write_text("new-bad-token\n", encoding="utf-8")
                return True, ""

            with mock.patch.object(self.helper, "token_login", side_effect=fake_login), \
                 mock.patch.object(self.helper, "auth_login", return_value=None):
                ok, detail = self.helper.login_with_token(
                    "glab", "gitlab.com", "SECRET-TOKEN",
                    allowed_hosts={"gh": ["github.com"], "glab": ["gitlab.com"]},
                    config_files={"glab": str(cfg)},
                )
            self.assertFalse(ok)
            self.assertIn("не подтвердил", detail)
            self.assertEqual(cfg.read_text(encoding="utf-8"), "old-token\n")

    def test_helper_redacts_token_in_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = pathlib.Path(tmp, "hosts.yml")
            cfg.write_text("old\n", encoding="utf-8")
            with mock.patch.object(
                self.helper, "token_login",
                return_value=(False, "bad token SECRET-TOKEN rejected"),
            ):
                ok, detail = self.helper.login_with_token(
                    "gh", "github.com", "SECRET-TOKEN",
                    allowed_hosts={"gh": ["github.com"], "glab": ["gitlab.com"]},
                    config_files={"gh": str(cfg)},
                )
            self.assertFalse(ok)
            self.assertNotIn("SECRET-TOKEN", detail)
            self.assertIn("***", detail)

    def test_helper_success_returns_login_without_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = pathlib.Path(tmp, "hosts.yml")
            cfg.write_text("old\n", encoding="utf-8")
            with mock.patch.object(
                self.helper, "token_login",
                side_effect=lambda p, h, t: (cfg.write_text("new\n", encoding="utf-8"), (True, ""))[1],
            ), mock.patch.object(self.helper, "auth_login", return_value="octocat"):
                ok, detail = self.helper.login_with_token(
                    "gh", "github.com", "SECRET-TOKEN",
                    allowed_hosts={"gh": ["github.com"], "glab": ["gitlab.com"]},
                    config_files={"gh": str(cfg)},
                )
            self.assertTrue(ok)
            self.assertEqual(detail["login"], "octocat")
            self.assertNotIn("SECRET-TOKEN", json.dumps(detail))
            self.assertEqual(cfg.read_text(encoding="utf-8"), "new\n")

    def test_helper_http_csrf_and_login_contract(self):
        server = self.helper.ThreadingHTTPServer(("127.0.0.1", 0), self.helper.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            status, body = request_json(base, "GET", "/healthz")
            self.assertEqual(status, 200)
            self.assertTrue(body["ok"])
            status, _ = request_json(
                base, "POST", "/login",
                {"provider": "gh", "host": "github.com", "token": "SECRET-TOKEN"},
            )
            self.assertEqual(status, 403)
            with mock.patch.object(
                self.helper, "login_with_token",
                return_value=(True, {"login": "octocat", "provider": "gh",
                                     "host": "github.com"}),
            ) as login:
                status, body = request_json(
                    base, "POST", "/login",
                    {"provider": "gh", "host": "github.com", "token": "SECRET-TOKEN"},
                    headers={"X-Agentport": "1"},
                )
            self.assertEqual(status, 200)
            self.assertTrue(body["ok"])
            self.assertEqual(body["login"], "octocat")
            self.assertNotIn("SECRET-TOKEN", json.dumps(body))
            login.assert_called_once()
        finally:
            server.shutdown()
            server.server_close()

    def test_git_page_has_secret_selector(self):
        for marker in (
            'id="secret-hint"',
            'href="/secrets.html"',
            "secret-select",
            "Войти по секрету",
            "/api/secrets/git-auth",
            "selectedSecrets",
            "secretLogin",
        ):
            self.assertIn(marker, self.page)


if __name__ == "__main__":
    unittest.main()
