import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class TerminalUxTest(unittest.TestCase):
    def test_cli_proxy_serves_self_hosted_terminal_assets(self):
        conf = (ROOT / "cli-proxy" / "nginx.conf").read_text(encoding="utf-8")
        self.assertIn("location /static/", conf)
        self.assertIn("/static/terminal.css", conf)
        self.assertIn("/static/terminal.js", conf)
        self.assertIn("JetBrainsMono-Regular.woff2", conf)

        compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
        self.assertIn(
            "./cli-proxy/static:/usr/share/nginx/html/static:ro", compose
        )

    def test_terminal_fonts_are_bundled(self):
        fonts = ROOT / "cli-proxy" / "static" / "fonts"
        for name in (
            "JetBrainsMono-Regular.woff2",
            "JetBrainsMono-Bold.woff2",
            "JetBrainsMono-Italic.woff2",
            "JetBrainsMono-BoldItalic.woff2",
        ):
            path = fonts / name
            self.assertTrue(path.is_file(), path)
            self.assertGreater(path.stat().st_size, 1000, path)
        self.assertTrue((fonts / "OFL.txt").is_file())

        css = (ROOT / "cli-proxy" / "static" / "terminal.css").read_text(
            encoding="utf-8"
        )
        self.assertIn('font-family: "JetBrains Mono"', css)
        self.assertIn("JetBrainsMono-BoldItalic.woff2", css)

    def test_terminal_font_script_remasures_after_font_load(self):
        js = (ROOT / "cli-proxy" / "static" / "terminal.js").read_text(
            encoding="utf-8"
        )
        self.assertIn("document.fonts.load", js)
        self.assertIn("window.term", js)
        self.assertIn("options.fontFamily", js)

    def test_ttyd_uses_bundled_font_and_native_cursor(self):
        entrypoint = (ROOT / "entrypoint.sh").read_text(encoding="utf-8")
        self.assertIn("JetBrains Mono", entrypoint)
        self.assertIn("-t lineHeight=1.1", entrypoint)
        self.assertIn("-t cursorBlink=true", entrypoint)
        self.assertIn("-t rendererType=webgl", entrypoint)

    def test_bashrc_binds_native_readline_keys(self):
        bashrc = (ROOT / "shell" / "bashrc").read_text(encoding="utf-8")
        self.assertIn(r'''bind '"\C-h": backward-kill-word' ''', bashrc)
        self.assertIn(r'''bind '"\e[1;5C": forward-word' ''', bashrc)
        self.assertIn(r'''bind '"\e[3;5~": kill-word' ''', bashrc)
        self.assertIn("enable-bracketed-paste on", bashrc)


if __name__ == "__main__":
    unittest.main()
