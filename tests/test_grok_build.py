import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class GrokBuildConfigTest(unittest.TestCase):
    def test_docker_installs_grok_build(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        installer = (ROOT / "scripts" / "install-agents.sh").read_text(encoding="utf-8")
        self.assertIn("ARG GROK_VERSION=2.0.31", dockerfile)
        self.assertIn('GROK_VERSION="$GROK_VERSION"', dockerfile)
        self.assertIn("https://x.ai/cli/unified/install.sh", installer)
        self.assertIn("GROK_HOME=/opt/grok", installer)
        self.assertIn("/opt/grok/bin/grok /usr/local/bin/grok", installer)
        self.assertIn(
            "for c in claude codex qwen dsh grok kimi",
            installer,
        )

    def test_tools_config_and_wizard_know_grok(self):
        template = (ROOT / "tools.conf.example").read_text(encoding="utf-8")
        wizard = (ROOT / "scripts" / "setup-wizard.sh").read_text(encoding="utf-8")
        self.assertIn("grok=1", template)
        self.assertIn("kimi opencode grok", wizard)
        self.assertIn("[grok]=", wizard)

    def test_launcher_knows_grok(self):
        launcher = (ROOT / "agent-launcher").read_text(encoding="utf-8")
        self.assertIn("dsh|grok", launcher)
        self.assertIn("grok login --device-auth", launcher)

    def test_legacy_cursor_agent_is_removed(self):
        for name in (
            "sessions/api.py",
            "sessions/tool_models.py",
            "portal/index.js",
            "portal/interface.html",
            "portal/tasks.js",
            "portal/sessions.html",
            "portal/team-dashboard.js",
            "agent-launcher",
            "Dockerfile",
            "scripts/setup-wizard.sh",
            "scripts/agentport-mcp-global.py",
            "tools.conf.example",
        ):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertNotIn("cursor-agent", text, name)
            self.assertNotIn("CURSOR_VERSION", text, name)
        installer = (ROOT / "scripts" / "install-agents.sh").read_text(encoding="utf-8")
        for needle in ("downloads.cursor.com", "/opt/cursor-agent", "cursor-agent-wrapper", "CURSOR_VERSION"):
            self.assertNotIn(needle, installer)
        entrypoint = (ROOT / "entrypoint.sh").read_text(encoding="utf-8")
        self.assertNotIn("setup_cursor_agent", entrypoint)
        self.assertFalse((ROOT / "bin" / "cursor-agent-wrapper").exists())
        self.assertFalse((ROOT / "tests" / "test_cursor_agent.py").exists())

    def test_ui_lists_grok(self):
        files = (
            "portal/index.js",
            "portal/interface.html",
            "portal/team-dashboard.js",
            "portal/tasks.js",
            "portal/sessions.html",
        )
        for name in files:
            self.assertIn("grok", (ROOT / name).read_text(encoding="utf-8"), name)


if __name__ == "__main__":
    unittest.main()
