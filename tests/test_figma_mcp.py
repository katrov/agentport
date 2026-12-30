import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

try:
    import tomllib
except ImportError:  # pragma: no cover - Python < 3.11
    tomllib = None

ROOT = pathlib.Path(__file__).resolve().parents[1]
URL = "http://connector-broker:8096/c/figma-developer-mcp/mcp"
NAME = "figma-developer-mcp"


class FigmaMcpConfigTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
        cls.entrypoint = (ROOT / "entrypoint.sh").read_text(encoding="utf-8")
        cls.dsh_entrypoint = (ROOT / "dsh" / "entrypoint.sh").read_text(encoding="utf-8")
        cls.patch = (ROOT / "dsh" / "figma-mcp.patch.yml").read_text(encoding="utf-8")
        cls.service_script = (ROOT / "scripts" / "figma-mcp-entrypoint.sh").read_text(
            encoding="utf-8"
        )
        cls.global_script = ROOT / "scripts" / "agentport-mcp-global.py"
        cls.dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")

    def service(self, name):
        match = re.search(
            rf"^  {re.escape(name)}:\n(.*?)(?=^  \S[^\n]*:\n|^volumes:\n|^networks:\n)",
            self.compose,
            re.S | re.M,
        )
        self.assertIsNotNone(match, name)
        return match.group(1)

    def test_service_is_global_and_isolated(self):
        block = self.service("figma-developer-mcp")
        self.assertNotIn("profiles:", block)
        self.assertNotIn("env_file", block)
        self.assertNotIn("ports:", block)
        self.assertNotIn("agenthome", block)
        self.assertNotIn("workspace:", block)
        self.assertIn("init: true", block)
        self.assertIn("cap_drop:", block)
        self.assertIn("- SETUID", block)
        self.assertIn("- SETGID", block)
        # Без CAP_KILL root-супервизор не может kill -0/TERM процесс под nobody.
        self.assertIn("- KILL", block)
        self.assertIn("read_only: true", block)
        self.assertIn("no-new-privileges:true", block)
        self.assertIn("./scripts/figma-mcp-entrypoint.sh:/usr/local/bin/figma-mcp-entrypoint.sh:ro", block)
        self.assertIn("./secrets:/etc/agentport/secrets:ro", block)
        self.assertIn("AGENTPORT_SECRETS_DIR: /etc/agentport/secrets", block)
        self.assertIn("FIGMA_SECRET_ID: FIGMA_API_KEY", block)
        self.assertIn("figma_images:/figma-images", block)
        self.assertIn("- net_mcp", block)
        self.assertIn("- net_upstream", block)
        self.assertNotIn("- net_secrets", block)
        broker = self.service("connector-broker")
        self.assertIn("- net_mcp", broker)
        self.assertIn("  net_mcp:\n    internal: true", self.compose)

    def test_global_mcp_entrypoint_has_privilege_drop_and_marker(self):
        script = self.service_script
        self.assertIn("setsid setpriv", script)
        self.assertIn("setpriv --reuid=65534 --regid=65534 --clear-groups", script)
        # dash не понимает `kill -- -PID`; для process group нужен `kill -TERM -PID`.
        self.assertIn('kill -TERM "-$CHILD"', script)
        self.assertIn("FRAMELINK_HOST=0.0.0.0", script)
        self.assertIn("FRAMELINK_TELEMETRY=off", script)
        self.assertIn("DO_NOT_TRACK=1", script)
        self.assertIn("FIGMA_SECRET_ID", script)
        self.assertIn(".ready", script)
        self.assertIn("cd /tmp", script)
        # Секрет читается только в root-супервизоре; MCP-процесс — под nobody.
        self.assertIn('FIGMA_API_KEY="$TOKEN"', script)

    def test_figma_images_volume_is_shared_with_agents(self):
        self.assertIn("\n  figma_images:\n", self.compose)
        for name in ("shell", "dsh", "code", "hermes", "figma-developer-mcp"):
            self.assertIn("figma_images:/figma-images", self.service(name), name)

    def test_shell_entrypoint_configures_global_agents_when_ready(self):
        self.assertIn("agentport-mcp-global.py:/usr/local/bin/agentport-mcp-global:ro", self.service("shell"))
        self.assertIn("setup_global_mcp", self.entrypoint)
        self.assertIn("/figma-images/.ready", self.entrypoint)
        self.assertIn("http://connector-broker:8096/registry", self.entrypoint)
        self.assertIn("/c/figma-developer-mcp/mcp", self.entrypoint)
        self.assertIn('"figma-developer-mcp"', self.entrypoint)
        self.assertIn("/usr/local/bin/agentport-mcp-global", self.entrypoint)

    def test_dsh_uses_a_global_patch_only_when_service_is_ready(self):
        self.assertIn("insert:", self.patch)
        self.assertIn("@deepseek-ai/dsh-mcp-client", self.patch)
        self.assertIn("serverName: figma-developer-mcp", self.patch)
        self.assertIn("transport: streamable-http", self.patch)
        self.assertIn(f"url: {URL}", self.patch)
        self.assertIn("failOnStartupError: false", self.patch)
        self.assertIn("MCP_PATCH=/opt/dsh/figma-mcp.patch.yml", self.dsh_entrypoint)
        self.assertIn('set -- --patch "$MCP_PATCH" "$@"', self.dsh_entrypoint)
        self.assertIn("/figma-images/.ready", self.dsh_entrypoint)
        self.assertIn("http://connector-broker:8096/registry", self.dsh_entrypoint)
        self.assertIn("/c/figma-developer-mcp/mcp", self.dsh_entrypoint)

    def test_dockerfile_installs_pinned_figma_mcp(self):
        self.assertIn("ARG FIGMA_MCP_VERSION=0.13.2", self.dockerfile)
        self.assertIn("figma-developer-mcp@${FIGMA_MCP_VERSION}", self.dockerfile)

    def test_global_agent_configs_are_merged(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = pathlib.Path(tmp)
            (home / ".codex").mkdir()
            (home / ".omp" / "agent").mkdir(parents=True)
            (home / ".config" / "devin").mkdir(parents=True)
            (home / ".gemini" / "config").mkdir(parents=True)
            (home / ".qwen").mkdir()
            (home / ".cursor").mkdir()
            (home / ".kimi-code").mkdir()
            (home / ".config" / "opencode").mkdir(parents=True)
            # agy создаёт пустой mcp_config.json; это не должно считаться битым JSON.
            (home / ".gemini" / "config" / "mcp_config.json").write_text("", encoding="utf-8")

            (home / ".claude.json").write_text(
                json.dumps(
                    {
                        "userID": "u1",
                        "mcpServers": {"other": {"type": "http", "url": "http://other/mcp"}},
                    }
                ),
                encoding="utf-8",
            )
            (home / ".codex" / "config.toml").write_text(
                'model = "gpt-5"\n[mcp_servers.other]\nurl = "http://other/mcp"\n',
                encoding="utf-8",
            )
            (home / ".grok").mkdir()
            (home / ".grok" / "config.toml").write_text(
                'model = "grok-4.7"\n[mcp_servers.other]\nurl = "http://other/mcp"\n',
                encoding="utf-8",
            )
            (home / ".qwen" / "settings.json").write_text(
                json.dumps({"theme": "dark", "mcpServers": {"other": {"url": "http://other/mcp"}}}),
                encoding="utf-8",
            )
            (home / ".omp" / "agent" / "mcp.json").write_text(
                json.dumps({"mcpServers": {"other": {"type": "http", "url": "http://other/mcp"}}}),
                encoding="utf-8",
            )
            (home / ".config" / "opencode" / "opencode.jsonc").write_text(
                '// comment\n{"mcp": {"other": {"type": "remote", "url": "http://other/mcp"}}}\n',
                encoding="utf-8",
            )

            env = os.environ.copy()
            env.update(
                {
                    "HOME": str(home),
                    "XDG_CONFIG_HOME": str(home / ".config"),
                    "CODEX_HOME": str(home / ".codex"),
                    "KIMI_CODE_HOME": str(home / ".kimi-code"),
                    "GROK_HOME": "",
                    "AGENTPORT_MCP_NO_CLI": "1",
                    "PI_CONFIG_DIR": "",
                    "PI_CODING_AGENT_DIR": "",
                }
            )
            result = subprocess.run(
                [sys.executable, str(self.global_script)],
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr)

            def read_json(rel):
                return json.loads((home / rel).read_text(encoding="utf-8"))

            claude = read_json(".claude.json")
            self.assertEqual(claude["userID"], "u1")
            self.assertIn("other", claude["mcpServers"])
            self.assertEqual(claude["mcpServers"][NAME], {"type": "http", "url": URL})

            qwen = read_json(".qwen/settings.json")
            self.assertEqual(qwen["theme"], "dark")
            self.assertIn("other", qwen["mcpServers"])
            self.assertEqual(qwen["mcpServers"][NAME], {"httpUrl": URL})

            omp = read_json(".omp/agent/mcp.json")
            self.assertIn("other", omp["mcpServers"])
            self.assertEqual(omp["mcpServers"][NAME], {"type": "http", "url": URL})

            cursor = read_json(".cursor/mcp.json")
            self.assertEqual(cursor["mcpServers"][NAME], {"url": URL})

            kimi = read_json(".kimi-code/mcp.json")
            self.assertEqual(kimi["mcpServers"][NAME], {"url": URL})

            devin = read_json(".config/devin/mcp_config.json")
            self.assertEqual(devin["mcpServers"][NAME], {"url": URL, "transport": "http"})

            agy = read_json(".gemini/config/mcp_config.json")
            self.assertEqual(
                agy["mcpServers"][NAME], {"disabled": False, "serverUrl": URL}
            )

            opencode = read_json(".config/opencode/opencode.jsonc")
            self.assertIn("other", opencode["mcp"])
            self.assertEqual(
                opencode["mcp"][NAME], {"type": "remote", "url": URL}
            )

            hermes = (home / ".hermes" / "config.yaml").read_text(encoding="utf-8")
            self.assertIn("mcp_servers:", hermes)
            self.assertIn(NAME, hermes)
            self.assertIn(URL, hermes)

            if tomllib is not None:
                codex = tomllib.loads((home / ".codex" / "config.toml").read_text(encoding="utf-8"))
                self.assertEqual(codex["model"], "gpt-5")
                self.assertIn("other", codex["mcp_servers"])
                self.assertEqual(
                    codex["mcp_servers"][NAME], {"url": URL}
                )
                grok = tomllib.loads((home / ".grok" / "config.toml").read_text(encoding="utf-8"))
                self.assertEqual(grok["model"], "grok-4.7")
                self.assertIn("other", grok["mcp_servers"])
                self.assertEqual(grok["mcp_servers"][NAME], {"url": URL})
            else:  # pragma: no cover
                self.assertIn("[mcp_servers.figma-developer-mcp]", (home / ".codex" / "config.toml").read_text(encoding="utf-8"))
                self.assertIn("[mcp_servers.figma-developer-mcp]", (home / ".grok" / "config.toml").read_text(encoding="utf-8"))

            # Повторный запуск не должен перезаписывать существующую запись.
            (home / ".claude.json").write_text(
                json.dumps(
                    {
                        "mcpServers": {
                            NAME: {"type": "http", "url": "http://custom/mcp"}
                        }
                    }
                ),
                encoding="utf-8",
            )
            result = subprocess.run(
                [sys.executable, str(self.global_script)],
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            claude = read_json(".claude.json")
            self.assertEqual(
                claude["mcpServers"][NAME], {"type": "http", "url": "http://custom/mcp"}
            )

    def test_global_agent_script_skips_broken_configs(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = pathlib.Path(tmp)
            bad = home / ".claude.json"
            bad.write_text("{not json", encoding="utf-8")
            env = os.environ.copy()
            env.update(
                {
                    "HOME": str(home),
                    "XDG_CONFIG_HOME": str(home / ".config"),
                    "AGENTPORT_MCP_NO_CLI": "1",
                    "PI_CONFIG_DIR": "",
                    "PI_CODING_AGENT_DIR": "",
                }
            )
            result = subprocess.run(
                [sys.executable, str(self.global_script)],
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(bad.read_text(encoding="utf-8"), "{not json")
            self.assertEqual(
                json.loads((home / ".cursor" / "mcp.json").read_text(encoding="utf-8"))[
                    "mcpServers"
                ][NAME],
                {"url": URL},
            )

    @unittest.skipUnless(shutil.which("yq"), "yq is required for Hermes YAML merge")
    def test_hermes_existing_yaml_is_merged(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = pathlib.Path(tmp)
            (home / ".hermes").mkdir()
            cfg = home / ".hermes" / "config.yaml"
            cfg.write_text(
                "model: test\nmcp_servers:\n  other:\n    url: http://other/mcp\n",
                encoding="utf-8",
            )
            env = os.environ.copy()
            env.update(
                {
                    "HOME": str(home),
                    "XDG_CONFIG_HOME": str(home / ".config"),
                    "AGENTPORT_MCP_NO_CLI": "1",
                    "PI_CONFIG_DIR": "",
                    "PI_CODING_AGENT_DIR": "",
                }
            )
            result = subprocess.run(
                [sys.executable, str(self.global_script)],
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            text = cfg.read_text(encoding="utf-8")
            self.assertIn("model: test", text)
            self.assertIn("other:", text)
            self.assertIn(NAME, text)
            self.assertIn(URL, text)

    def test_shell_entrypoint_writes_global_configs_synchronously_when_ready(self):
        # При готовности сервиса и брокера скрипт должен успеть до старта сессий.
        ready_branch = self.entrypoint.index("if _mcp_ready; then")
        sync_call = self.entrypoint.index('python3 "$_script"', ready_branch)
        background = self.entrypoint.index(") &", sync_call)
        self.assertLess(sync_call, background)


if __name__ == "__main__":
    unittest.main()
