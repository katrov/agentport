import importlib.util
import pathlib
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]


class ConnectorConfigTest(unittest.TestCase):
    def test_broker_service_is_profile_only_and_isolated(self):
        text = (ROOT / "compose.yaml").read_text(encoding="utf-8")
        start = text.index("  connector-broker:")
        block = text[start:text.index("\nvolumes:", start)]
        self.assertIn('profiles: ["connectors"]', block)
        self.assertIn("cap_drop:", block)
        self.assertIn("no-new-privileges:true", block)
        self.assertIn("read_only: true", block)
        self.assertIn("./connectors:/opt/connectors:ro", block)
        self.assertIn("./secrets:/etc/agentport/secrets:ro", block)
        self.assertIn("AGENTPORT_SECRETS_DIR: /etc/agentport/secrets", block)
        self.assertNotIn("env_file", block)
        self.assertNotIn("ports:", block)
        self.assertNotIn("agenthome", block)
        self.assertNotIn("workspace:", block)
        # Второй read-only монтаж secrets — у доверенного figma-developer-mcp:
        # остальные секреты ему недоступны, процесс MCP работает под nobody.
        self.assertEqual(text.count("./secrets:/etc/agentport/secrets:ro"), 2)

    def test_secrets_network_is_internal_and_attached(self):
        text = (ROOT / "compose.yaml").read_text(encoding="utf-8")
        self.assertIn("  net_secrets:\n    internal: true", text)
        start = text.index("  agent-net:")
        block = text[start:text.index("\n  power:", start)]
        self.assertIn("- net_secrets", block)

    def test_secrets_are_ignored_and_backed_up(self):
        for name in (".gitignore", ".dockerignore"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("secrets/", text)
        self.assertIn("secrets", (ROOT / "backup.sh").read_text(encoding="utf-8"))

    def test_portal_routes_and_page(self):
        for name in ("Caddyfile", "Caddyfile.localhost"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("/api/secrets", text)
            self.assertIn("/api/connectors", text)
        page = (ROOT / "portal" / "secrets.html").read_text(encoding="utf-8")
        self.assertIn('id="secrets-rows"', page)
        self.assertIn('id="connectors-rows"', page)
        self.assertIn("/api/secrets", page)
        self.assertIn("/api/connectors", page)
        controls = (ROOT / "portal" / "controls.html").read_text(encoding="utf-8")
        self.assertIn('/secrets.html', controls)

    def test_agentport_env_is_wired_into_launchers(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("COPY bin/agentport-env /usr/local/bin/agentport-env", dockerfile)
        launcher = (ROOT / "agent-launcher").read_text(encoding="utf-8")
        self.assertIn("agentport-env", launcher)
        sessions = (ROOT / "sessions" / "api.py").read_text(encoding="utf-8")
        self.assertIn("agentport-env", sessions)

    def test_no_vendor_connectors_in_broker(self):
        broker = (ROOT / "connectors" / "broker.py").read_text(encoding="utf-8").lower()
        for vendor in ("figma", "openai", "anthropic"):
            self.assertNotIn(vendor, broker)

    def test_sessions_use_agentport_env_only_when_available(self):
        spec = importlib.util.spec_from_file_location(
            "sessions_connector_env", ROOT / "sessions" / "api.py")
        api = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(api)
        with mock.patch.object(api.shutil, "which", return_value=None):
            self.assertEqual(api._connector_env_prefix("omp"), "")
        with mock.patch.object(api.shutil, "which", return_value="/usr/local/bin/agentport-env"):
            self.assertEqual(
                api._connector_env_prefix("omp"),
                'eval "$(agentport-env omp 2>/dev/null)"; ',
            )


if __name__ == "__main__":
    unittest.main()
