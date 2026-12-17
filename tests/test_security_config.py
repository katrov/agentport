import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class SecurityConfigTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")

    def service(self, name):
        match = re.search(
            rf"^  {re.escape(name)}:\n(.*?)(?=^  \S[^\n]*:\n|^volumes:\n|^networks:\n)",
            self.compose,
            re.S | re.M,
        )
        self.assertIsNotNone(match, name)
        return match.group(1)

    def test_power_code_is_read_only(self):
        block = self.service("power")
        self.assertIn("./:${AGENTPORT_REPO_PATH:-/opt/agentport}:rw", block)
        for path in ("scripts", "sessions", "git", "projects", "power"):
            self.assertIn(f"./{path}:${{AGENTPORT_REPO_PATH:-/opt/agentport}}/{path}:ro", block)
        for path in ("compose.yaml", "entrypoint.sh", "backup.sh", "Caddyfile", "Dockerfile"):
            self.assertIn(f"./{path}:${{AGENTPORT_REPO_PATH:-/opt/agentport}}/{path}:ro", block)
        # Writable dirs нужны env apply/backup и не перекрываются ro.
        self.assertNotIn("./authelia:${AGENTPORT_REPO_PATH:-/opt/agentport}/authelia:ro", block)
        self.assertNotIn("./portal:${AGENTPORT_REPO_PATH:-/opt/agentport}/portal:ro", block)

    def test_agent_services_have_no_new_privileges(self):
        for name in ("auth-proxy", "shell", "desktop", "browser", "hermes", "dsh"):
            self.assertIn("no-new-privileges:true", self.service(name), name)

    def test_upstream_images_are_pinned(self):
        for line in self.compose.splitlines():
            if "image:" not in line:
                continue
            if "ghcr.io/katrov/agentport/" in line:
                continue
            self.assertIn("@sha256:", line, line)

    def test_supply_chain_pins(self):
        agents = (ROOT / "scripts" / "install-agents.sh").read_text(encoding="utf-8")
        for spec in (
            "@anthropic-ai/claude-code@2.1.352",
            "@openai/codex@0.178.0",
            "@qwen-code/qwen-code@0.30.6",
            "@deepseek-ai/dsh@0.3.0-rc.3",
            "@moonshot-ai/kimi-code@2.10.1",
            "opencode-ai@1.19.6",
        ):
            self.assertIn(spec, agents)
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("web-push@4.0.0", dockerfile)
        self.assertIn("sha256sum -c -", dockerfile)
        self.assertIn("--branch v4.0.0", dockerfile)
        self.assertIn("--branch v3.1.0", dockerfile)
        self.assertTrue((ROOT / "tests" / "e2e" / "package-lock.json").is_file())
        e2e = (ROOT / ".github" / "workflows" / "e2e.yml").read_text(encoding="utf-8")
        self.assertIn("npm ci", e2e)
        checks = (ROOT / ".github" / "workflows" / "checks.yml").read_text(encoding="utf-8")
        self.assertIn("-r requirements-ci.txt", checks)
        self.assertIn("download-actionlint.bash | bash -s -- 1.7.12", checks)
        self.assertIn("gitleaks", checks)
        dependabot = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
        for ecosystem in ("npm", "docker", "docker-compose"):
            self.assertIn(f"package-ecosystem: {ecosystem}", dependabot)
        update = (ROOT / "update.sh").read_text(encoding="utf-8")
        self.assertIn("FORCE_RECREATE=(power ", update)


if __name__ == "__main__":
    unittest.main()
