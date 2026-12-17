import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
WRAPPER = ROOT / "bin" / "cursor-agent-wrapper"


@unittest.skipUnless(sys.platform.startswith("linux"), "Cursor wrapper runs in Linux containers")
class CursorWrapperTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = pathlib.Path(self.tmp.name)
        self.opt = self.base / "opt"
        self.versions = self.base / "versions"
        self.opt.mkdir()
        self.versions.mkdir()

    def fake_binary(self, path, output, cursor_wrapper=False):
        path.parent.mkdir(parents=True, exist_ok=True)
        marker = "export CURSOR_INVOKED_AS=cursor-agent\n" if cursor_wrapper else ""
        path.write_text(f"#!/bin/sh\n{marker}echo {output}\n", encoding="utf-8")
        path.chmod(0o755)

    def set_image(self, version):
        self.fake_binary(self.opt / "cursor-agent", "image")

    def set_volume(self, version):
        self.fake_binary(self.versions / version / "cursor-agent", "volume", cursor_wrapper=True)

    def set_corrupt_volume(self, version):
        self.fake_binary(self.versions / version / "cursor-agent", "corrupt")

    def run_wrapper(self):
        env = os.environ.copy()
        env["CURSOR_OPT_DIR"] = str(self.opt)
        env["CURSOR_VERSIONS_DIR"] = str(self.versions)
        return subprocess.run(
            [str(WRAPPER)],
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )

    def test_image_beats_volume_copy(self):
        self.set_image("2026.12.15-99da7c2")
        self.set_volume("2026.04.08-a41fba1")
        result = self.run_wrapper()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "image")

    def test_newer_volume_copy_does_not_shadow_image(self):
        self.set_image("2026.12.15-99da7c2")
        self.set_volume("2027.01.01-deadbeef")
        result = self.run_wrapper()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "image")

    def test_volume_is_used_when_image_has_no_binary(self):
        self.set_volume("2026.04.08-a41fba1")
        result = self.run_wrapper()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "volume")

    def test_missing_binary_is_reported(self):
        result = self.run_wrapper()
        self.assertEqual(result.returncode, 127)
        self.assertIn("installed binary not found", result.stderr)

    def test_corrupt_volume_wrapper_is_not_executed(self):
        self.set_corrupt_volume("2026.12.15-99da7c2")
        result = self.run_wrapper()
        self.assertEqual(result.returncode, 127)
        self.assertIn("installed binary not found", result.stderr)


class CursorIntegrationConfigTest(unittest.TestCase):
    def test_image_and_default_version_match(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        installer = (ROOT / "scripts" / "install-agents.sh").read_text(encoding="utf-8")
        self.assertIn("ARG CURSOR_VERSION=2026.12.15-99da7c2", dockerfile)
        self.assertIn('CURSOR_VERSION:-2026.12.15-99da7c2', installer)

    def test_wrapper_is_installed_from_repo(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        installer = (ROOT / "scripts" / "install-agents.sh").read_text(encoding="utf-8")
        self.assertIn("COPY bin/cursor-agent-wrapper /opt/agentport/cursor-agent-wrapper", dockerfile)
        self.assertIn("/opt/agentport/cursor-agent-wrapper /usr/local/bin/cursor-agent", installer)

    def test_launcher_uses_file_credentials_and_canonical_binary(self):
        launcher = (ROOT / "agent-launcher").read_text(encoding="utf-8")
        self.assertIn("/usr/local/bin/cursor-agent", launcher)
        self.assertIn("AGENT_CLI_CREDENTIAL_STORE=file", launcher)
        self.assertIn("CURSOR_AUTH_TOKEN", launcher)
        self.assertIn("CURSOR_API_KEY_FILE", launcher)
        self.assertIn(".cursor/auth.json", launcher)


if __name__ == "__main__":
    unittest.main()
