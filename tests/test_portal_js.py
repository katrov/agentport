import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class PortalJsTest(unittest.TestCase):
    def test_inline_scripts(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        for html in sorted((ROOT / "portal").glob("*.html")):
            text = html.read_text(encoding="utf-8")
            scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", text, re.S)
            for i, js in enumerate(scripts):
                with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as fh:
                    fh.write(js)
                    path = fh.name
                try:
                    subprocess.run([node, "--check", path], check=True, capture_output=True, encoding="utf-8")
                except subprocess.CalledProcessError as exc:
                    self.fail(f"{html.name} script #{i}: {exc.stderr}".encode("ascii", "backslashreplace").decode("ascii"))
                finally:
                    pathlib.Path(path).unlink(missing_ok=True)

    def test_external_js(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        for js in sorted((ROOT / "portal").glob("*.js")):
            subprocess.run([node, "--check", str(js)], check=True)

    def test_project_modal_exists_before_workspace_script(self):
        html = (ROOT / "portal" / "index.html").read_text(encoding="utf-8")
        self.assertLess(
            html.index('id="ws-project-modal"'),
            html.index('<script src="/index.js"></script>'),
            "index.js must run after the project modal markup exists",
        )
        css = (ROOT / "portal" / "index.css").read_text(encoding="utf-8")
        self.assertIn(".ws-modal[hidden]", css)


if __name__ == "__main__":
    unittest.main()
