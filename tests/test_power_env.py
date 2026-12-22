import importlib.util
import json
import os
import pathlib
import shutil
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock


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
        cls.global_file = pathlib.Path(cls.tmp.name) / ".env.global"
        cls.env_file.write_text("# comment\nTZ=Europe/Moscow\nGUI=0\n", encoding="utf-8")
        cls.api = load_module("power_api", "power/api.py")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
        for key in ("AGENTPORT_REPO", "AGENTPORT_ENV_APPLY"):
            os.environ.pop(key, None)

    def setUp(self):
        self.env_file.write_text("# comment\nTZ=Europe/Moscow\nGUI=0\n", encoding="utf-8")
        self.global_file.unlink(missing_ok=True)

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

    def test_version_info(self):
        version_file = pathlib.Path(self.tmp.name) / "VERSION"
        version_file.write_text("9.9.9\n", encoding="utf-8")
        try:
            self.api.version_info.cache_clear()
            self.assertEqual(self.api.version_info()["version"], "9.9.9")
        finally:
            version_file.unlink(missing_ok=True)
            self.api.version_info.cache_clear()

    def test_update_helper_body(self):
        item = {
            "Image": "sha256:deadbeef",
            "Labels": {"com.docker.compose.project.working_dir": "/srv/agentport"},
        }
        spec = self.api.update_helper_body(item, force=True)
        self.assertEqual(spec["Image"], "sha256:deadbeef")
        self.assertIn("FORCE=1", spec["Env"])
        self.assertIn("/srv/agentport:/srv/agentport:rw", spec["HostConfig"]["Binds"])
        self.assertIn("/var/run/docker.sock:/var/run/docker.sock",
                      spec["HostConfig"]["Binds"])
        script = spec["Entrypoint"][2]
        self.assertIn("git -c safe.directory='*' pull --ff-only", script)
        self.assertIn("./backup.sh", script)
        self.assertIn("scripts/update-health.sh", script)
        self.assertIn("AGENTPORT_UPDATE_STARTED_MARKER", script)
        self.assertIn("rollback", script)
        with self.assertRaises(ValueError):
            self.api.update_helper_body({"Image": "sha256:x", "Labels": {}})

    def test_update_status_from_files(self):
        pathlib.Path(self.api.UPDATE_RC).write_text("0", encoding="utf-8")
        pathlib.Path(self.api.UPDATE_LOG).write_text("all good", encoding="utf-8")
        with mock.patch.object(self.api, "docker_request", return_value=(404, b"")):
            data = self.api.update_status()
        self.assertEqual(data["state"], "done")
        self.assertEqual(data["rc"], 0)
        self.assertIn("all good", data["log"])
        pathlib.Path(self.api.UPDATE_RC).unlink()
        pathlib.Path(self.api.UPDATE_LOG).unlink()

    def test_project_from_own_container_label(self):
        items = [{"Id": "abcdef1234567890",
                  "Labels": {"com.docker.compose.project": "custom-project"}}]
        with mock.patch.object(self.api.socket, "gethostname", return_value="abcdef123456"):
            self.assertEqual(self.api._project_from_items(items), "custom-project")
        with mock.patch.object(self.api.socket, "gethostname", return_value="unrelated"):
            self.assertEqual(self.api._project_from_items(items), self.api.PROJECT)

    def test_services_status(self):
        containers = [
            {"Labels": {"com.docker.compose.project": self.api.PROJECT,
                        "com.docker.compose.service": "shell"}, "State": "running"},
            {"Labels": {"com.docker.compose.project": self.api.PROJECT,
                        "com.docker.compose.service": "dsh"}, "State": "running"},
            {"Labels": {"com.docker.compose.project": self.api.PROJECT,
                        "com.docker.compose.service": "files"}, "State": "exited"},
            {"Labels": {"com.docker.compose.project": "other",
                        "com.docker.compose.service": "code"}, "State": "running"},
        ]
        with mock.patch.object(self.api, "docker_json", return_value=containers):
            status = self.api.services_status()
        self.assertEqual(status, {
            "shell": True, "desktop": False, "browser": False, "dsh": True,
            "hermes": False, "files": False, "code": False,
        })

    def test_services_health(self):
        containers = [
            {"Id": "hermes-1", "State": "running",
             "Labels": {"com.docker.compose.project": self.api.PROJECT,
                        "com.docker.compose.service": "hermes"}},
            {"Id": "dsh-1", "State": "running",
             "Labels": {"com.docker.compose.project": self.api.PROJECT,
                        "com.docker.compose.service": "dsh"}},
        ]

        def docker_json(path):
            if path == "/containers/json?all=1":
                return containers
            if path == "/containers/hermes-1/json":
                return {"State": {"Running": True, "Health": {"Status": "starting"}}}
            if path == "/containers/dsh-1/json":
                return {"State": {"Running": True, "Health": {"Status": "healthy"}}}
            return None

        with mock.patch.object(self.api, "docker_json", side_effect=docker_json):
            status, health = self.api.services_state()
        self.assertTrue(status["hermes"])
        self.assertTrue(status["dsh"])
        self.assertEqual(health, {"hermes": "starting", "dsh": "healthy"})

    def test_global_env_roundtrip(self):
        values = {
            "OPENAI_API_KEY": 'sk-test "quoted" $HOME \\ slash # hash = eq',
            "FOO": "hello world",
            "EMPTY": "",
        }
        for key, value in values.items():
            self.api.write_global_env(key, value)
        self.assertEqual(self.api.read_global_env(), values)
        self.api.delete_global_env("OPENAI_API_KEY")
        self.assertNotIn("OPENAI_API_KEY", self.api.read_global_env())
        if os.name == "posix":
            self.assertEqual(oct(self.global_file.stat().st_mode & 0o777), "0o600")

    def test_global_env_validation(self):
        self.assertEqual(self.api.validate_global_env("FOO", "bar"), "")
        self.assertNotEqual(self.api.validate_global_env("PATH", "x"), "")
        self.assertNotEqual(self.api.validate_global_env("GUI", "1"), "")
        self.assertNotEqual(self.api.validate_global_env("FOO", "a\nb"), "")
        with self.assertRaises(ValueError):
            self.api.write_global_env("FOO", "a\nb")

    def test_env_payload_includes_global(self):
        self.api.write_global_env("OPENAI_API_KEY", "sk-x")
        payload = self.api.env_payload()
        self.assertEqual([item["key"] for item in payload["global"]], ["OPENAI_API_KEY"])
        self.assertTrue(payload["global"][0]["secret"])

    def test_env_batch_writes_all_without_apply(self):
        with mock.patch.object(self.api, "apply_env") as apply:
            ok, result = self.api.env_batch({
                "env": {"TZ": "Europe/Berlin", "SHELL_MEM": "8g"},
                "global": {"FOO": "bar"},
                "delete_env": ["GUI"],
            })
        self.assertTrue(ok)
        self.assertTrue(result["saved"])
        self.assertFalse(result["applying"])
        apply.assert_not_called()
        env = self.api.read_env()
        self.assertEqual(env["TZ"], "Europe/Berlin")
        self.assertEqual(env["SHELL_MEM"], "8g")
        self.assertNotIn("GUI", env)
        self.assertEqual(self.api.read_global_env(), {"FOO": "bar"})
        actions = [item[0] for item in result["audit"]]
        self.assertIn("env.set", actions)
        self.assertIn("env.del", actions)
        self.assertIn("env.global.set", actions)

    def test_env_batch_empty_is_noop(self):
        with mock.patch.object(self.api, "apply_env") as apply:
            ok, result = self.api.env_batch({})
            self.assertTrue(ok)
            self.assertFalse(result["saved"])
            self.assertFalse(result["applying"])
            apply.assert_not_called()

    def test_env_batch_validation_is_atomic(self):
        before_env = self.env_file.read_text(encoding="utf-8")
        before_global = self.global_file.read_text(encoding="utf-8") if self.global_file.exists() else None
        invalid = [
            {"env": {"TZ": "Europe/Berlin", "GUI": "2"}},
            {"env": {"UNKNOWN": "x"}},
            {"env": {"TZ": "Europe/Berlin", "GUI": "1"}, "delete_env": ["GUI"]},
            {"global": {"PATH": "x"}},
            {"global": {"FOO": "bar\nbaz"}},
            {"delete_global": ["MISSING"]},
            {"env": {"TZ": "Europe/Berlin"}, "global": "bad"},
        ]
        with mock.patch.object(self.api, "apply_env") as apply:
            for payload in invalid:
                ok, _ = self.api.env_batch(payload)
                self.assertFalse(ok, payload)
            apply.assert_not_called()
        self.assertEqual(self.env_file.read_text(encoding="utf-8"), before_env)
        after_global = self.global_file.read_text(encoding="utf-8") if self.global_file.exists() else None
        self.assertEqual(after_global, before_global)

    def test_env_batch_delete_global(self):
        self.api.write_global_env("FOO", "bar")
        with mock.patch.object(self.api, "apply_env") as apply:
            ok, _ = self.api.env_batch({"delete_global": ["FOO"]})
        self.assertTrue(ok)
        self.assertEqual(self.api.read_global_env(), {})
        apply.assert_not_called()

    def test_http_env_batch_and_apply(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), self.api.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = "http://127.0.0.1:" + str(server.server_address[1])
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        headers = {"Content-Type": "application/json", "X-Agentport": "1"}
        try:
            body = json.dumps({
                "env": {"TZ": "Europe/Berlin"},
                "global": {"FOO": "bar"},
                "delete_env": ["GUI"],
            }).encode()
            req = urllib.request.Request(base + "/api/env/batch", data=body,
                                         headers=headers, method="POST")
            with opener.open(req, timeout=5) as resp:
                data = json.loads(resp.read().decode())
            self.assertTrue(data["ok"])
            self.assertTrue(data["saved"])
            self.assertEqual(self.api.read_env()["TZ"], "Europe/Berlin")
            self.assertNotIn("GUI", self.api.read_env())
            self.assertEqual(self.api.read_global_env(), {"FOO": "bar"})
            req = urllib.request.Request(base + "/api/env/apply", data=b"",
                                         headers=headers, method="POST")
            with opener.open(req, timeout=5) as resp:
                data = json.loads(resp.read().decode())
            self.assertTrue(data["ok"])
            self.assertFalse(data["applying"])
        finally:
            server.shutdown()
            server.server_close()

    def test_browser_start_also_starts_cdp_bridge(self):
        running = {"browser": False, "browser-cdp": False}
        calls = []

        def docker_post(path):
            calls.append(path)
            name = path.split("/containers/")[1].split("/")[0]
            running[name] = True
            return True

        with mock.patch.object(self.api, "container_id", side_effect=lambda name: name), \
                mock.patch.object(self.api, "is_running", side_effect=running.get), \
                mock.patch.object(self.api, "docker_post", side_effect=docker_post):
            self.assertTrue(self.api.start_service("browser"))

        self.assertEqual(calls, [
            "/containers/browser/start",
            "/containers/browser-cdp/start",
        ])
        self.assertTrue(all(running.values()))

    def test_browser_stop_also_stops_cdp_bridge(self):
        running = {"browser": True, "browser-cdp": True}
        calls = []

        def docker_post(path):
            calls.append(path)
            name = path.split("/containers/")[1].split("/")[0]
            running[name] = False
            return True

        with mock.patch.object(self.api, "container_id", side_effect=lambda name: name), \
                mock.patch.object(self.api, "is_running", side_effect=running.get), \
                mock.patch.object(self.api, "docker_post", side_effect=docker_post):
            self.assertTrue(self.api.stop_service("browser"))

        self.assertEqual(calls, [
            "/containers/browser-cdp/stop?t=8",
            "/containers/browser/stop?t=8",
        ])
        self.assertFalse(any(running.values()))

    def test_apply_env_gui_starts_browser_cdp(self):
        self.env_file.write_text("GUI=1\nHERMES=0\n", encoding="utf-8")
        compose = pathlib.Path(self.tmp.name) / "compose.yaml"
        compose.write_text("name: agentport\nservices: {}\n", encoding="utf-8")
        popen_calls = []

        def fake_run(*args, **kwargs):
            return mock.Mock(returncode=0, stdout="", stderr="")

        def fake_popen(cmd, **kwargs):
            popen_calls.append(cmd)
            return mock.Mock()

        try:
            with mock.patch.object(self.api, "ENV_APPLY", True), \
                    mock.patch.object(self.api, "_project_name", return_value="agentport"), \
                    mock.patch.object(self.api.subprocess, "run", side_effect=fake_run), \
                    mock.patch.object(self.api.subprocess, "Popen", side_effect=fake_popen):
                result = self.api.apply_env()
        finally:
            compose.unlink(missing_ok=True)

        self.assertTrue(result["applying"])
        command = popen_calls[0][-1]
        self.assertIn("desktop browser browser-cdp", command)
        self.assertIn(
            "--force-recreate --no-deps caddy auth-proxy authelia browser-cdp",
            command,
        )

    def test_apply_env_global_recreates_shell(self):
        self.env_file.write_text("GUI=0\nHERMES=0\n", encoding="utf-8")
        compose = pathlib.Path(self.tmp.name) / "compose.yaml"
        compose.write_text("name: agentport\nservices: {}\n", encoding="utf-8")
        popen_calls = []

        def fake_run(*args, **kwargs):
            return mock.Mock(returncode=0, stdout="", stderr="")

        def fake_popen(cmd, **kwargs):
            popen_calls.append(cmd)
            return mock.Mock()

        try:
            with mock.patch.object(self.api, "ENV_APPLY", True), \
                    mock.patch.object(self.api, "_project_name", return_value="agentport"), \
                    mock.patch.object(self.api.subprocess, "run", side_effect=fake_run), \
                    mock.patch.object(self.api.subprocess, "Popen", side_effect=fake_popen):
                result = self.api.apply_env(recreate_agents=True)
        finally:
            compose.unlink(missing_ok=True)

        self.assertTrue(result["applying"])
        command = popen_calls[0][-1]
        self.assertIn("shell", command)
        self.assertIn("--force-recreate", command)
        self.assertNotIn("--force-recreate --no-deps", command)
        # Глобальные переменные не должны пересоздавать инфраструктуру портала,
        # иначе Caddy падает и пользователь видит «API недоступен».
        for svc in ("caddy", "auth-proxy", "authelia"):
            self.assertNotIn(" " + svc + " ", command)

    def test_apply_env_all_recreates_agents_and_caddy(self):
        self.env_file.write_text("GUI=0\nHERMES=0\n", encoding="utf-8")
        compose = pathlib.Path(self.tmp.name) / "compose.yaml"
        compose.write_text("name: agentport\nservices: {}\n", encoding="utf-8")
        popen_calls = []

        def fake_run(*args, **kwargs):
            return mock.Mock(returncode=0, stdout="", stderr="")

        def fake_popen(cmd, **kwargs):
            popen_calls.append(cmd)
            return mock.Mock()

        try:
            with mock.patch.object(self.api, "ENV_APPLY", True), \
                    mock.patch.object(self.api, "_project_name", return_value="agentport"), \
                    mock.patch.object(self.api.subprocess, "run", side_effect=fake_run), \
                    mock.patch.object(self.api.subprocess, "Popen", side_effect=fake_popen):
                result = self.api.apply_env(recreate_agents=True, force_caddy=True)
        finally:
            compose.unlink(missing_ok=True)

        self.assertTrue(result["applying"])
        command = popen_calls[0][-1]
        for svc in ("shell", "files", "code", "dsh", "git-auth-helper",
                    "caddy", "auth-proxy", "authelia"):
            self.assertIn(" " + svc, command)
        self.assertIn("--force-recreate", command)

    def test_apply_env_passes_tcp_docker_host_to_compose(self):
        self.env_file.write_text("GUI=0\nHERMES=0\n", encoding="utf-8")
        compose = pathlib.Path(self.tmp.name) / "compose.yaml"
        compose.write_text("name: agentport\nservices: {}\n", encoding="utf-8")
        popen_kwargs = []

        def fake_run(*args, **kwargs):
            return mock.Mock(returncode=0, stdout="", stderr="")

        def fake_popen(cmd, **kwargs):
            popen_kwargs.append(kwargs)
            return mock.Mock()

        try:
            with mock.patch.dict(os.environ,
                                 {"DOCKER_HOST": "http://docker-proxy:2375"}), \
                    mock.patch.object(self.api, "ENV_APPLY", True), \
                    mock.patch.object(self.api, "_project_name", return_value="agentport"), \
                    mock.patch.object(self.api.subprocess, "run", side_effect=fake_run), \
                    mock.patch.object(self.api.subprocess, "Popen", side_effect=fake_popen):
                result = self.api.apply_env(recreate_agents=True)
        finally:
            compose.unlink(missing_ok=True)

        self.assertTrue(result["applying"])
        self.assertEqual(popen_kwargs[0]["env"]["DOCKER_HOST"],
                         "tcp://docker-proxy:2375")

    def test_diagnostics_payload(self):
        services = ["power", "docker-proxy", "caddy", "auth-proxy", "authelia",
                    "shell", "files", "code", "dsh"]
        with mock.patch.object(self.api, "docker_json", return_value={"Version": "27"}), \
                mock.patch.object(self.api, "_run_cmd",
                                  side_effect=[(True, ""), (True, "env OK")]), \
                mock.patch.object(self.api, "read_env", return_value={"GUI": "0", "HERMES": "0"}), \
                mock.patch.object(self.api, "container_list",
                                  return_value=[{"service": s, "state": "running"} for s in services]), \
                mock.patch.object(self.api, "services_state", return_value=({}, {})), \
                mock.patch.object(self.api, "vpn_status",
                                  return_value={"enabled": False, "needs_down": False,
                                                "config": False, "services": [], "dns": []}), \
                mock.patch.object(self.api, "_disk_usage",
                                  return_value={"total": 100, "used": 50, "free": 50, "percent": 50}):
            result = self.api.diagnostics_payload()
        self.assertTrue(result["ok"])
        ids = [c["id"] for c in result["checks"]]
        self.assertIn("docker", ids)
        self.assertIn("env", ids)
        self.assertIn("vpn", ids)

    def test_vpn_status_parses_compose(self):
        tmp = pathlib.Path(self.tmp.name)
        (tmp / ".agentport-vpn.enabled").write_text("", encoding="utf-8")
        (tmp / "compose.vpn.yaml").write_text(
            "services:\n"
            "  agent-net:\n"
            "    dns:\n"
            "      - 10.0.0.1\n"
            "      - 10.0.0.2\n"
            "  desktop:\n"
            "    dns:\n"
            "      - 10.0.0.1\n"
            "networks:\n"
            "  net_edge:\n",
            encoding="utf-8")
        try:
            with mock.patch.object(self.api, "REPO", str(tmp)):
                vpn = self.api.vpn_status()
        finally:
            (tmp / "compose.vpn.yaml").unlink()
            (tmp / ".agentport-vpn.enabled").unlink()
        self.assertTrue(vpn["enabled"])
        self.assertEqual(vpn["services"], ["agent-net", "desktop"])
        self.assertEqual(vpn["dns"], ["10.0.0.1", "10.0.0.2"])

    def test_list_backups_and_paths(self):
        root = pathlib.Path(self.tmp.name) / "backups" / "20260101-010101"
        root.mkdir(parents=True)
        (root / "config.tgz").write_bytes(b"abc")
        try:
            with mock.patch.object(self.api, "REPO", self.tmp.name):
                backups = self.api.list_backups()
                self.assertEqual(backups[0]["name"], "20260101-010101")
                self.assertEqual(backups[0]["total"], 3)
                self.assertTrue(self.api.backup_file_path(
                    "20260101-010101", "config.tgz").endswith("config.tgz"))
                self.assertIsNone(self.api.backup_file_path("../x", "config.tgz"))
                self.assertIsNone(self.api.backup_file_path(
                    "20260101-010101", "../config.tgz"))
        finally:
            shutil.rmtree(pathlib.Path(self.tmp.name) / "backups", ignore_errors=True)

    def test_services_payload(self):
        items = [{
            "Id": "dsh-1",
            "Names": ["/agentport-dsh-1"],
            "State": "running",
            "Status": "Up",
            "Image": "img",
            "Labels": {
                "com.docker.compose.project": self.api.PROJECT,
                "com.docker.compose.service": "dsh",
            },
        }]

        def docker_json(path):
            if path == "/containers/json?all=1":
                return items
            if path == "/containers/dsh-1/json":
                return {"State": {"Running": True, "Health": {"Status": "healthy"}},
                        "RestartCount": 2}
            return None

        with mock.patch.object(self.api, "docker_json", side_effect=docker_json):
            payload = self.api.services_payload()
        self.assertEqual(len(payload["services"]), 1)
        svc = payload["services"][0]
        self.assertEqual(svc["service"], "dsh")
        self.assertEqual(svc["health"], "healthy")
        self.assertEqual(svc["restarts"], 2)
        self.assertTrue(svc["managed"])

    def test_network_payload(self):
        sites = [{"id": "app", "label": "Портал", "host": "app.example.com",
                  "port": "", "url": "https://app.example.com"}]
        with mock.patch.object(self.api, "read_env",
                               return_value={"LOCAL_HTTP": "0", "DOMAIN": "example.com"}), \
                mock.patch.object(self.api, "_site_list", return_value=(False, sites)), \
                mock.patch.object(self.api, "_tls_certificate",
                                  return_value={"host": "app.example.com", "days_left": 30}), \
                mock.patch.object(self.api, "_ca_info", return_value={"exists": False}), \
                mock.patch.object(self.api, "_docker_networks", return_value=[]), \
                mock.patch.object(self.api, "vpn_status",
                                  return_value={"enabled": False, "needs_down": False,
                                                "config": False, "services": [], "dns": []}):
            payload = self.api.network_payload()
        self.assertFalse(payload["local_http"])
        self.assertEqual(payload["certificates"][0]["host"], "app.example.com")
        self.assertEqual(payload["sites"][0]["url"], "https://app.example.com")

    def test_parse_openssl_date(self):
        days, expires = self.api._parse_openssl_date("Dec 17 12:00:00 2027 GMT")
        self.assertIsNotNone(days)
        self.assertGreater(days, 0)
        self.assertIn("2027-12-17", expires)

    def test_docker_usage_payload(self):
        containers = [{
            "State": "running",
            "ImageID": "sha256:img1",
            "Labels": {"com.docker.compose.project": self.api.PROJECT,
                       "com.docker.compose.service": "shell"},
        }]
        images = [{"Id": "sha256:img1", "Size": 100, "RepoTags": ["agentport/shell:latest"],
                   "Containers": 1},
                  {"Id": "sha256:img2", "Size": 50, "RepoTags": [], "Containers": 0},
                  {"Id": "sha256:img3", "Size": 25, "RepoTags": ["old:1"], "Containers": 0}]
        volumes = {"Volumes": [
            {"Name": "agentport_workspace", "Labels": {
                "com.docker.compose.project": self.api.PROJECT},
             "UsageData": {"Size": 1000}},
            {"Name": "other", "Labels": {}},
        ]}
        system = {
            "ImageUsage": {"Reclaimable": 75},
            "BuildCacheUsage": {"TotalSize": 300, "Reclaimable": 200,
                                "TotalCount": 2, "ActiveCount": 1},
            "VolumeUsage": {
                "Reclaimable": 1000,
                "Items": [
                    {"Name": "agentport_workspace", "Labels": {
                        "com.docker.compose.project": self.api.PROJECT},
                     "UsageData": {"Size": 1000, "RefCount": 1}},
                    {"Name": "unused_volume", "Labels": {},
                     "UsageData": {"Size": 40, "RefCount": 0}},
                ],
            },
        }

        def docker_json(path):
            if path == "/containers/json?all=1&size=1":
                return containers
            if path == "/images/json":
                return images
            if path == "/volumes":
                return volumes
            if path == "/system/df":
                return system
            return None

        with mock.patch.object(self.api, "docker_json", side_effect=docker_json), \
                mock.patch.object(self.api, "compose_services", return_value={"shell"}), \
                mock.patch.object(self.api, "_docker_networks", return_value=[]), \
                mock.patch.object(self.api, "_disk_usage",
                                  return_value={"total": 100, "used": 50, "free": 50, "percent": 50}), \
                mock.patch.object(self.api, "_dir_size", return_value=123):
            payload = self.api.docker_usage_payload()
        self.assertEqual(payload["images"]["total"], 3)
        self.assertEqual(payload["images"]["dangling"], 1)
        self.assertEqual(payload["images"]["unused"], 2)
        self.assertEqual(payload["images"]["unused_tagged"], 1)
        self.assertEqual(payload["images"]["reclaimable"], 75)
        self.assertEqual(payload["build_cache"]["reclaimable"], 200)
        self.assertEqual(payload["volumes"]["size"], 1000)
        self.assertEqual(payload["volumes"]["unused"], 1)
        self.assertEqual(payload["volumes"]["project"][0]["name"], "agentport_workspace")
        self.assertEqual(payload["unused_volumes"]["items"][0]["name"], "unused_volume")
        self.assertTrue(payload["unused_volumes"]["available"])
        self.assertEqual(payload["unused_volumes"]["reclaimable"], 1000)
        self.assertEqual(payload["cleanup"]["compose_services"], ["shell"])
        self.assertEqual(payload["cleanup"]["containers"][0]["service"], "shell")

    def test_remove_old_containers_orphans(self):
        containers = [
            {"Id": "a" * 64, "Names": ["/agentport-shell-1"], "State": "exited",
             "Labels": {"com.docker.compose.project": self.api.PROJECT,
                        "com.docker.compose.service": "shell"}},
            {"Id": "b" * 64, "Names": ["/agentport-old-1"], "State": "exited",
             "Labels": {"com.docker.compose.project": self.api.PROJECT,
                        "com.docker.compose.service": "old-service"}},
            {"Id": "c" * 64, "Names": ["/agentport-old-2"], "State": "running",
             "Labels": {"com.docker.compose.project": self.api.PROJECT,
                        "com.docker.compose.service": "old-service"}},
            {"Id": "d" * 64, "Names": ["/other-old-1"], "State": "exited",
             "Labels": {"com.docker.compose.project": "other",
                        "com.docker.compose.service": "old-service"}},
        ]
        calls = []

        def docker_request(method, path, data=None):
            calls.append((method, path))
            return 204, b""

        with mock.patch.object(self.api, "docker_json", return_value=containers), \
                mock.patch.object(self.api, "compose_services", return_value={"shell"}), \
                mock.patch.object(self.api, "docker_request", side_effect=docker_request):
            result = self.api.remove_old_containers(orphans=True)
        self.assertEqual(result["deleted"], ["agentport-old-1"])
        self.assertEqual(result["skipped"][0]["reason"], "running")
        self.assertEqual(calls, [("DELETE", "/containers/" + "b" * 64 + "?v=0")])

    def test_remove_old_containers_requires_selection(self):
        result = self.api.remove_old_containers([])
        self.assertFalse(result["ok"])

    def test_prune_dangling_images(self):
        body = json.dumps({"SpaceReclaimed": 1024,
                           "ImagesDeleted": [{"Deleted": "x"}]}).encode()
        with mock.patch.object(self.api, "docker_request", return_value=(200, body)):
            result = self.api.prune_dangling_images()
        self.assertTrue(result["ok"])
        self.assertEqual(result["space_reclaimed"], 1024)
        self.assertEqual(result["deleted"], 1)

    def test_prune_unused_images(self):
        calls = []
        body = json.dumps({"SpaceReclaimed": 2048,
                           "ImagesDeleted": [{"Deleted": "x"}, {"Deleted": "y"}]}).encode()

        def docker_request(method, path, data=None):
            calls.append((method, path))
            return 200, body

        with mock.patch.object(self.api, "docker_request", side_effect=docker_request):
            result = self.api.prune_unused_images()
        self.assertTrue(result["ok"])
        self.assertEqual(result["space_reclaimed"], 2048)
        self.assertEqual(result["deleted"], 2)
        self.assertEqual(calls[0][0], "POST")
        self.assertTrue(calls[0][1].startswith("/images/prune?filters="))

    def test_prune_build_cache(self):
        body = json.dumps({"SpaceReclaimed": 4096,
                           "CachesDeleted": ["cache1", "cache2"]}).encode()
        calls = []

        def docker_request(method, path, data=None):
            calls.append((method, path))
            return 200, body

        with mock.patch.object(self.api, "docker_request", side_effect=docker_request):
            result = self.api.prune_build_cache()
        self.assertTrue(result["ok"])
        self.assertEqual(result["space_reclaimed"], 4096)
        self.assertEqual(result["deleted"], 2)
        self.assertEqual(calls, [("POST", "/build/prune")])

    def test_remove_unused_volumes_only_refcount_zero(self):
        system = {"VolumeUsage": {"Items": [
            {"Name": "unused", "UsageData": {"Size": 10, "RefCount": 0}},
            {"Name": "used", "UsageData": {"Size": 20, "RefCount": 1}},
        ]}}
        calls = []

        def docker_request(method, path, data=None):
            calls.append((method, path))
            return 204, b""

        with mock.patch.object(self.api, "docker_json", return_value=system), \
                mock.patch.object(self.api, "docker_request", side_effect=docker_request):
            result = self.api.remove_unused_volumes(["unused", "used"])
        self.assertTrue(result["ok"])
        self.assertEqual(result["deleted"], ["unused"])
        self.assertEqual(calls, [("DELETE", "/volumes/unused")])

    def test_restart_later_uses_docker_restart(self):
        calls = []
        with mock.patch.object(self.api.time, "sleep"), \
                mock.patch.object(self.api, "docker_post",
                                  side_effect=lambda path: calls.append(path) or True):
            self.api._restart_later("cid123")
        self.assertEqual(calls, ["/containers/cid123/restart?t=10"])

    def test_health_payload(self):
        with mock.patch.object(self.api, "docker_proxy_reachable", return_value=True), \
                mock.patch.object(self.api, "_disk_usage",
                                  return_value={"total": 100, "used": 50, "free": 50, "percent": 50}):
            payload = self.api.health_payload()
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["docker"])
        self.assertEqual(payload["disk"]["percent"], 50)

    def test_demux_logs(self):
        def frame(stream, data):
            return bytes([stream]) + b"\x00\x00\x00" + len(data).to_bytes(4, "big") + data

        body = frame(1, b"hello\n") + frame(2, b"err\n") + frame(1, b"world")
        self.assertEqual(self.api._demux_logs(body), "hello\nerr\nworld")

    def test_container_list_filters_by_project(self):
        containers = [
            {"Id": "a", "Names": ["/agentport-shell-1"], "State": "running",
             "Status": "Up", "Labels": {
                 "com.docker.compose.project": self.api.PROJECT,
                 "com.docker.compose.service": "shell"}},
            {"Id": "b", "Names": ["/other-caddy-1"], "State": "running",
             "Status": "Up", "Labels": {
                 "com.docker.compose.project": "other",
                 "com.docker.compose.service": "caddy"}},
        ]
        with mock.patch.object(self.api, "docker_json", return_value=containers):
            result = self.api.container_list()
        self.assertEqual([c["service"] for c in result], ["shell"])
        self.assertEqual(result[0]["name"], "agentport-shell-1")

    def test_container_logs_not_found(self):
        with mock.patch.object(self.api, "container_id", return_value=None):
            self.assertIsNone(self.api.container_logs("missing"))

    def test_container_logs_since_filter(self):
        calls = []

        def docker_request(method, path, data=None):
            calls.append((method, path))
            return 200, b""

        with mock.patch.object(self.api, "container_id", return_value="cid"), \
                mock.patch.object(self.api, "docker_request", side_effect=docker_request):
            self.api.container_logs("shell", 100, 1700000000)
        self.assertIn("tail=100", calls[0][1])
        self.assertIn("since=1700000000", calls[0][1])

    def test_power_event_snapshot(self):
        with mock.patch.object(self.api, "update_status", return_value={"state": "idle"}):
            self.assertEqual(self.api.power_event_snapshot("update")["state"], "idle")
        with mock.patch.object(self.api, "list_backups", return_value=[]), \
                mock.patch.object(self.api, "backup_job", return_value={"running": False}):
            snap = self.api.power_event_snapshot("backups")
        self.assertEqual(snap["backups"], [])
        self.assertEqual(snap["job"], {"running": False})
        with mock.patch.object(self.api, "services_state", return_value=({"shell": True}, {})):
            snap = self.api.power_event_snapshot("status")
        self.assertEqual(snap["services"], {"shell": True})
