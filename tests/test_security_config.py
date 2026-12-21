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
        for path in ("scripts", "sessions", "git", "projects", "power", "shared"):
            self.assertIn(f"./{path}:${{AGENTPORT_REPO_PATH:-/opt/agentport}}/{path}:ro", block)
        for path in ("compose.yaml", "entrypoint.sh", "backup.sh", "Caddyfile", "Dockerfile"):
            self.assertIn(f"./{path}:${{AGENTPORT_REPO_PATH:-/opt/agentport}}/{path}:ro", block)
        # Writable dirs нужны env apply/backup и не перекрываются ro.
        self.assertNotIn("./authelia:${AGENTPORT_REPO_PATH:-/opt/agentport}/authelia:ro", block)
        self.assertNotIn("./portal:${AGENTPORT_REPO_PATH:-/opt/agentport}/portal:ro", block)

    def test_audit_volume_and_healthchecks(self):
        self.assertIn("auditlog:/var/log/agentport", self.compose)
        self.assertIn("AGENTPORT_AUDIT_LOG: /var/log/agentport/audit.log", self.compose)
        self.assertIn("/healthz", self.compose)
        self.assertIn("http://127.0.0.1:8092/healthz", self.service("shell"))
        self.assertIn("http://127.0.0.1:8094/healthz", self.service("shell"))
        self.assertIn("http://127.0.0.1:8095/healthz", self.service("shell"))
        self.assertIn("wget -q -O /dev/null http://127.0.0.1:2375/version",
                      self.service("docker-proxy"))
        self.assertIn("PYTHONPATH: /opt", self.service("power"))
        self.assertIn("PYTHONPATH: /opt", self.service("shell"))
        self.assertIn("./shared:/opt/shared:ro", self.service("power"))
        self.assertIn("./shared:/opt/shared:ro", self.service("shell"))

    def test_backup_checksums_and_e2e_main(self):
        backup = (ROOT / "backup.sh").read_text(encoding="utf-8")
        restore = (ROOT / "restore.sh").read_text(encoding="utf-8")
        self.assertIn("SHA256SUMS", backup)
        self.assertIn("SHA256SUMS", restore)
        self.assertIn("agentport_sha256 -c SHA256SUMS", restore)
        e2e = (ROOT / ".github" / "workflows" / "e2e.yml").read_text(encoding="utf-8")
        self.assertIn("branches: [main]", e2e)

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
        self.assertIn("YQ_VERSION=v4.55.1", dockerfile)
        self.assertIn("YQ_SHA256_AMD64=6e92be74575f4a03255b0aff9f7fcba37071a26c955387d4f62ca21ed4e190e9", dockerfile)
        self.assertIn("YQ_SHA256_ARM64=69d0349df0e6b6bcedc7261d4672c09169505fbbbce277e4a20dcec8ee7580e9", dockerfile)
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

    def test_playwright_is_global_and_uses_shared_browser(self):
        template = (ROOT / "tools.conf.example").read_text(encoding="utf-8")
        self.assertIn("playwright@1.66.0", template)
        self.assertIn("@playwright/mcp@0.0.88", template)
        self.assertIn("typescript@7.1.2", template)
        self.assertIn("tsx@4.23.16", template)
        wizard = (ROOT / "scripts" / "setup-wizard.sh").read_text(encoding="utf-8")
        self.assertIn("playwright@1.66.0", wizard)
        self.assertIn("@playwright/mcp@0.0.88", wizard)
        self.assertIn("typescript@7.1.2", wizard)
        self.assertIn("tsx@4.23.16", wizard)
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("NODE_PATH=/usr/local/lib/node_modules", dockerfile)
        self.assertIn("PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1", dockerfile)
        self.assertIn("PLAYWRIGHT_MCP_CDP_ENDPOINT=http://127.0.0.1:9222", dockerfile)
        instructions = (ROOT / "shell" / "workspace-AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("connectOverCDP", instructions)
        self.assertIn("BROWSER_CDP_URL", instructions)

    def test_agent_interface_is_wired(self):
        for name in ("Caddyfile", "Caddyfile.localhost"):
            caddy = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("handle /api/agent*", caddy, name)
            self.assertIn("reverse_proxy agent-net:8092", caddy, name)
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("COPY scripts/agentport-browser.js /usr/local/bin/agentport-browser", dockerfile)
        self.assertIn("COPY shell/skills /etc/agentport/skills", dockerfile)
        dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")
        self.assertIn("!shell/skills/**/*.md", dockerignore)
        entrypoint = (ROOT / "entrypoint.sh").read_text(encoding="utf-8")
        self.assertIn("setup_agent_skill", entrypoint)
        for path in ("/root/.agents/skills", "/root/.claude/skills",
                     "/root/.codex/skills", "/root/.config/opencode/skills"):
            self.assertIn(path, entrypoint)
        skill = (ROOT / "shell" / "skills" / "agentport" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("name: agentport", skill)
        self.assertIn("agentport notify", skill)
        self.assertIn("agentport panel", skill)
        portal = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        self.assertIn("wsHandleAgentUI", portal)
        self.assertIn("wsHandleAgentNotification", portal)
        sessions = (ROOT / "sessions" / "api.py").read_text(encoding="utf-8")
        self.assertIn('"/api/agent/notify"', sessions)
        self.assertIn('"/api/agent/ui"', sessions)
        for service in ("shell", "hermes", "code", "dsh"):
            block = self.service(service)
            for mount in (
                "./bin/agentport:/usr/local/bin/agentport:ro",
                "./scripts/agentport-browser.js:/usr/local/bin/agentport-browser:ro",
                "./shell/skills:/etc/agentport/skills:ro",
            ):
                self.assertIn(mount, block, service)


if __name__ == "__main__":
    unittest.main()
