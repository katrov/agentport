import importlib.util
import pathlib
import re
import subprocess
import sys
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]


class AgentPodTest(unittest.TestCase):
    """Статические инварианты пода: общий образ, сеть, PID и HOME."""

    @classmethod
    def setUpClass(cls):
        cls.compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
        cls.caddy = [
            (ROOT / name).read_text(encoding="utf-8")
            for name in ("Caddyfile", "Caddyfile.localhost")
        ]

    def service(self, name):
        match = re.search(
            rf"^  {re.escape(name)}:\n(.*?)(?=^  \S[^\n]*:\n|^volumes:\n)",
            self.compose,
            re.S | re.M,
        )
        self.assertIsNotNone(match, name)
        return match.group(1)

    def test_anchor_and_network_namespace(self):
        anchor = self.service("agent-net")
        self.assertIn("init: true", anchor)
        self.assertIn("host.docker.internal:host-gateway", anchor)
        self.assertIn("browser:127.0.0.1", anchor)
        for name in ("shell", "dsh", "hermes", "code", "browser", "browser-cdp"):
            block = self.service(name)
            self.assertIn('network_mode: "service:agent-net"', block, name)

    def test_shared_pid_and_home(self):
        for name in ("shell", "dsh", "hermes", "code"):
            block = self.service(name)
            self.assertIn('pid: "service:agent-net"', block, name)
            self.assertIn("agenthome:/root", block, name)
            self.assertIn("tmuxrun:/run/agentport-tmux", block, name)
        browser = self.service("browser")
        self.assertNotIn("pid:", browser)
        self.assertNotIn("agenthome:/root", browser)

    def test_single_agent_image(self):
        for name in ("shell", "dsh", "hermes", "code"):
            block = self.service(name)
            self.assertIn("SHELL_IMAGE", block, name)
        self.assertNotIn("gitpod/openvscode-server", self.compose)
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("OPENVSCODE_VERSION", dockerfile)
        self.assertIn("openvscode-server", dockerfile)
        self.assertIn("libatomic1", dockerfile)

    def test_caddy_targets_pod(self):
        for text in self.caddy:
            for upstream in (
                "agent-net:8092",
                "agent-net:8095",
                "agent-net:8091",
                "agent-net:3080",
                "agent-net:33100",
                "agent-net:3010",
                "agent-net:9120",
                "agent-net:9223",
            ):
                self.assertIn(f"reverse_proxy {upstream}", text)
            for old in ("shell:", "dsh:", "hermes:", "code:", "browser:"):
                self.assertNotIn(f"reverse_proxy {old}", text)

    def test_dsh_binds_default_route_address(self):
        entry = (ROOT / "dsh" / "entrypoint.sh").read_text(encoding="utf-8")
        helper = (ROOT / "dsh" / "bind-ip.py").read_text(encoding="utf-8")
        self.assertIn('IP="$(python3 /opt/dsh/bind-ip.py)"', entry)
        self.assertNotIn("hostname -I | cut", entry)
        self.assertIn("python3 /opt/dsh/bind-ip.py", self.service("dsh"))
        self.assertNotIn("hostname -I", self.service("dsh"))
        self.assertIn("/proc/net/route", helper)
        self.assertIn("SIOCGIFADDR", helper)
        # bind-ip.py читает /proc/net/route и делает Linux ioctl SIOCGIFADDR:
        # он исполняется внутри Linux-контейнера dsh, а не на macOS-раннере
        # compat-джобы. На Linux дополнительно проверяем реальный вывод.
        if sys.platform.startswith("linux"):
            ip = subprocess.check_output(
                [sys.executable, str(ROOT / "dsh" / "bind-ip.py")],
                text=True,
            ).strip()
            self.assertRegex(ip, r"^(?:\d{1,3}\.){3}\d{1,3}$")

    def test_dsh_bind_ip_prefers_default_route(self):
        spec = importlib.util.spec_from_file_location(
            "dsh_bind_ip", ROOT / "dsh" / "bind-ip.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with mock.patch.object(module, "default_route_iface", return_value="eth0"), \
             mock.patch.object(module, "iface_ipv4", return_value="198.18.0.2"):
            self.assertEqual(module.bind_ip(), "198.18.0.2")
        with mock.patch.object(module, "default_route_iface", return_value=""), \
             mock.patch.object(module, "hostname_ipv4", return_value="172.20.0.2"):
            self.assertEqual(module.bind_ip(), "172.20.0.2")
        with mock.patch.object(module, "default_route_iface", return_value="eth0"), \
             mock.patch.object(module, "iface_ipv4", side_effect=OSError("no iface")), \
             mock.patch.object(module, "hostname_ipv4", return_value="172.20.0.3"):
            self.assertEqual(module.bind_ip(), "172.20.0.3")

    def test_legacy_homes_are_migrated_readonly(self):
        self.assertIn("dshhome:/legacy-dsh:ro", self.service("dsh"))
        self.assertIn("hermeshome:/legacy-hermes:ro", self.service("hermes"))
        dsh_entry = (ROOT / "dsh" / "entrypoint.sh").read_text(encoding="utf-8")
        hermes_entry = (ROOT / "hermes-web" / "entrypoint.sh").read_text(encoding="utf-8")
        self.assertIn("/legacy-dsh/.dsh", dsh_entry)
        self.assertIn("/legacy-hermes/.hermes", hermes_entry)

    def test_ssh_port_published_by_anchor(self):
        ssh = (ROOT / "compose.ssh.yaml").read_text(encoding="utf-8")
        self.assertIn("  agent-net:", ssh)
        self.assertNotIn("  shell:", ssh)

    def test_open_url_falls_back_to_pod_loopback(self):
        script = (ROOT / "bin" / "open-url").read_text(encoding="utf-8")
        self.assertIn("http://127.0.0.1:9222", script)
        self.assertNotIn("http://browser:9223", script)


if __name__ == "__main__":
    unittest.main()
