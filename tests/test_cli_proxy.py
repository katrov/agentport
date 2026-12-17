import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class CliProxyTest(unittest.TestCase):
    def test_cli_host_routes_through_proxy(self):
        for name in ("Caddyfile", "Caddyfile.localhost"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("reverse_proxy cli-proxy:80", text, name)
            self.assertNotIn("reverse_proxy shell:7681", text, name)

    def test_proxy_suppresses_browser_context_menu(self):
        conf = (ROOT / "cli-proxy" / "nginx.conf").read_text(encoding="utf-8")
        self.assertIn("http://agent-net:7681", conf)
        self.assertIn("sub_filter", conf)
        self.assertIn("contextmenu", conf)
        self.assertIn("preventDefault", conf)

    def test_compose_defines_cli_proxy(self):
        compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
        self.assertIn("  cli-proxy:", compose)
        self.assertIn("./cli-proxy/nginx.conf", compose)


if __name__ == "__main__":
    unittest.main()
