import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VPN_SETUP = ROOT / "scripts" / "vpn-setup.sh"


@unittest.skipIf(sys.platform == "win32", "POSIX-only: fake bash/unix toolchain")
class VpnSetupTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        (self.tmp / "scripts").mkdir()
        shutil.copy2(VPN_SETUP, self.tmp / "scripts" / "vpn-setup.sh")
        (self.tmp / "compose.yaml").write_text("name: agentport\nservices: {}\n")
        (self.tmp / ".env").write_text("# vpn\n")

        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.scutil = self.tmp / "scutil.out"
        self.routes = self.tmp / "routes.out"
        self.networks = self.tmp / "networks.out"
        self.netmap = self.tmp / "netmap.out"

        self._write("uname", "#!/bin/sh\necho Darwin\n")
        self._write("route", "#!/bin/sh\ncase \"$3\" in\n  192.0.2.53|192.0.2.54) echo 'interface: utun4' ;;\n  *) echo 'interface: en0' ;;\nesac\n")
        self._write("scutil", f"#!/bin/sh\ncat {self.scutil}\n")
        self._write("netstat", f"#!/bin/sh\ncat {self.routes}\n")
        self._write(
            "docker",
            f"""#!/bin/sh
if [ "$1" = network ] && [ "$2" = ls ]; then
  cat {self.networks}
  exit 0
fi
if [ "$1" = network ] && [ "$2" = inspect ]; then
  awk -v n="$3" '$1 == n {{ print $2 }}' {self.netmap}
  exit 0
fi
exit 0
""",
        )
        self.set_scutil(
            """DNS configuration
resolver #1
  search domain[0] : corp.example
  search domain[1] : home.example
  nameserver[0] : 192.0.2.53
  nameserver[1] : 192.0.2.54
  nameserver[2] : 198.51.100.1
"""
        )
        self.set_routes(
            """Routing tables
Internet:
Destination        Gateway            Flags        Netif Expire
default            198.51.100.1       UGSc           en0
192.0.2.0/24       192.0.2.1          UGSc           utun4
"""
        )
        self.set_networks(
            {
                "bridge": "172.17.0.0/16",
                "agentport_net_edge": "192.0.3.0/24",
                "agentport_net_front": "192.0.2.0/24",
                "agentport_net_auth": "192.0.4.0/24",
                "agentport_net_power": "192.0.5.0/24",
            }
        )

    def tearDown(self):
        self._tmp.cleanup()

    def _write(self, name, content, mode=0o755):
        path = self.bin / name
        path.write_text(content)
        path.chmod(mode)

    def set_scutil(self, content):
        self.scutil.write_text(content)

    def set_routes(self, content):
        self.routes.write_text(content)

    def set_networks(self, mapping):
        self.networks.write_text("\n".join(mapping) + "\n")
        self.netmap.write_text("".join(f"{name} {subnet}\n" for name, subnet in mapping.items()))

    def run_script(self, extra_env=None, args=None, check=True):
        env = os.environ.copy()
        env["PATH"] = str(self.bin) + os.pathsep + env["PATH"]
        env.pop("COMPOSE_PROJECT_NAME", None)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            ["bash", str(self.tmp / "scripts" / "vpn-setup.sh"), *(args or [])],
            cwd=self.tmp,
            env=env,
            text=True,
            capture_output=True,
            check=check,
        )

    def generated(self):
        return (self.tmp / "compose.vpn.yaml").read_text()

    def test_generates_dns_networks_and_marker(self):
        self.run_script()
        text = self.generated()
        self.assertIn("      - 192.0.2.53", text)
        self.assertIn("      - 192.0.2.54", text)
        self.assertIn("      - 198.51.100.1", text)
        self.assertIn("      - corp.example", text)
        self.assertIn("        - subnet: 198.18.0.0/24", text)
        self.assertIn("        - subnet: 198.18.3.0/24", text)
        self.assertTrue((self.tmp / ".agentport-vpn.needs-down").exists())
        self.assertEqual(stat.S_IMODE((self.tmp / "compose.vpn.yaml").stat().st_mode), 0o600)

    def test_marker_removed_when_networks_already_match(self):
        self.run_script()
        self.set_networks(
            {
                "bridge": "172.17.0.0/16",
                "agentport_net_edge": "198.18.0.0/24",
                "agentport_net_front": "198.18.1.0/24",
                "agentport_net_auth": "198.18.2.0/24",
                "agentport_net_power": "198.18.3.0/24",
            }
        )
        self.run_script()
        self.assertFalse((self.tmp / ".agentport-vpn.needs-down").exists())

    def test_falls_back_when_198_18_is_routed(self):
        self.set_routes(
            """Routing tables
Internet:
Destination        Gateway            Flags        Netif Expire
default            198.51.100.1       UGSc           en0
192.0.2.0/24       192.0.2.1          UGSc           utun4
198.18.0.0/16      192.0.2.1          UGSc           utun4
"""
        )
        self.run_script()
        text = self.generated()
        self.assertIn("        - subnet: 198.19.0.0/24", text)
        self.assertIn("        - subnet: 198.19.3.0/24", text)
        self.assertNotIn("198.18.0.0/24", text)

    def test_vpn_absent_keeps_existing_file(self):
        (self.tmp / "compose.vpn.yaml").write_text("sentinel\n")
        self.set_scutil("DNS configuration\nresolver #1\n  nameserver[0] : 198.51.100.1\n")
        self.run_script()
        self.assertEqual(self.generated(), "sentinel\n")

    def test_vpn_absent_removes_obsolete_services(self):
        (self.tmp / "compose.vpn.yaml").write_text(
            "services:\n"
            "  shell:\n"
            "    dns:\n"
            "      - 198.51.100.1\n"
            "  antigravity:\n"
            "    dns:\n"
            "      - 198.51.100.1\n"
            "networks:\n"
            "  net_front:\n"
            "    ipam:\n"
            "      config:\n"
            "        - subnet: 198.18.1.0/24\n"
        )
        self.set_scutil("DNS configuration\nresolver #1\n  nameserver[0] : 198.51.100.1\n")
        self.run_script()
        text = self.generated()
        self.assertNotIn("antigravity", text)
        self.assertIn("  shell:", text)
        self.assertIn("        - subnet: 198.18.1.0/24", text)

    def test_require_vpn_errors_when_absent(self):
        self.set_scutil("DNS configuration\nresolver #1\n  nameserver[0] : 198.51.100.1\n")
        result = self.run_script(args=["--require-vpn"], check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("VPN DNS не обнаружен", result.stderr)

    def test_linux_detection(self):
        self._write("uname", "#!/bin/sh\necho Linux\n")
        resolv = self.tmp / "resolv.conf"
        resolv.write_text("nameserver 127.0.0.53\nsearch home.example\n")
        self.set_routes("default via 192.168.77.1 dev eth0\n10.20.0.0/16 dev wg0 scope link\n")
        self._write(
            "resolvectl",
            """#!/bin/sh
case "$1" in
  dns)
    cat <<'DATA'
Global: 198.51.100.1
Link 2 (eth0): 198.51.100.1
Link 7 (wg0): 10.20.0.53 10.20.0.54
DATA
    ;;
  domain)
    cat <<'DATA'
Global:
Link 2 (eth0): ~.
Link 7 (wg0): ~corp.example
DATA
    ;;
esac
""",
        )
        self._write(
            "ip",
            f"""#!/bin/sh
if [ "$1" = "-4" ] && [ "$2" = "route" ] && [ "$3" = "show" ]; then
  cat {self.routes}
elif [ "$1" = "route" ] && [ "$2" = "get" ]; then
  case "$3" in
    10.20.0.53|10.20.0.54) echo "$3 dev wg0 src 10.20.0.2" ;;
    *) echo "$3 dev eth0 src 192.168.77.2" ;;
  esac
fi
""",
        )
        self.run_script(extra_env={"AGENTPORT_RESOLV_CONF": str(resolv)})
        text = self.generated()
        self.assertIn("      - 10.20.0.53", text)
        self.assertIn("      - 10.20.0.54", text)
        self.assertIn("      - corp.example", text)
        self.assertIn("      - 198.51.100.1", text)
        self.assertIn("        - subnet: 198.18.0.0/24", text)

        # Второй запуск: сети уже в 198.18.x, а на Linux их маршруты видны в
        # основной таблице. Скрипт не должен считать их занятыми и уходить в 198.19.
        self.set_routes(
            """default via 192.168.77.1 dev eth0
10.20.0.0/16 dev wg0 scope link
198.18.0.0/24 dev br-1 scope link
198.18.1.0/24 dev br-2 scope link
198.18.2.0/24 dev br-3 scope link
198.18.3.0/24 dev br-4 scope link
"""
        )
        self.set_networks(
            {
                "bridge": "172.17.0.0/16",
                "agentport_net_edge": "198.18.0.0/24",
                "agentport_net_front": "198.18.1.0/24",
                "agentport_net_auth": "198.18.2.0/24",
                "agentport_net_power": "198.18.3.0/24",
            }
        )
        self.run_script(extra_env={"AGENTPORT_RESOLV_CONF": str(resolv)})
        text = self.generated()
        self.assertFalse((self.tmp / ".agentport-vpn.needs-down").exists())
        self.assertIn("        - subnet: 198.18.0.0/24", text)
        self.assertIn("        - subnet: 198.18.3.0/24", text)
        self.assertNotIn("198.19.0.0/24", text)


if __name__ == "__main__":
    unittest.main()
