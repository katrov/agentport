import json
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class TerminalUxTest(unittest.TestCase):
    def test_cli_proxy_serves_self_hosted_terminal_assets(self):
        conf = (ROOT / "cli-proxy" / "nginx.conf").read_text(encoding="utf-8")
        self.assertIn("location /static/", conf)
        self.assertIn("location /static/ghostty/", conf)
        self.assertIn("/static/terminal.css", conf)
        self.assertIn("/static/terminal.js", conf)
        self.assertIn("/static/clipboard.js", conf)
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

    def test_terminal_clipboard_bridge_handles_osc52(self):
        js = (ROOT / "cli-proxy" / "static" / "clipboard.js").read_text(
            encoding="utf-8"
        )
        self.assertIn("registerOscHandler(52", js)
        self.assertIn("navigator.clipboard", js)
        self.assertIn("decodeBase64", js)
        self.assertIn("term.input", js)
        conf = (ROOT / "cli-proxy" / "nginx.conf").read_text(encoding="utf-8")
        self.assertIn('src="/static/clipboard.js"', conf)

    def test_osc52_handler_writes_browser_clipboard_and_replies_to_query(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        script = ROOT / "cli-proxy" / "static" / "clipboard.js"
        harness = r"""
const fs = require("fs");
let handler = null, copied = "", input = "";
globalThis.window = {
  isSecureContext: true,
  setTimeout,
  term: {
    parser: { registerOscHandler(id, cb) { handler = cb; } },
    input(data) { input = data; },
  },
};
Object.defineProperty(globalThis, "navigator", {
  value: { clipboard: {
    writeText(text) { copied = text; return Promise.resolve(); },
    readText() { return Promise.resolve("clip"); },
  } },
  configurable: true,
});
globalThis.document = {
  createElement() { return { style: {}, focus() {}, select() {}, remove() {} }; },
  body: { appendChild() {} },
  execCommand() {},
};
eval(fs.readFileSync(process.argv[1], "utf8"));
handler("c;" + Buffer.from("Привет", "utf8").toString("base64"));
setTimeout(() => {
  const first = copied;
  handler("c;?");
  setTimeout(() => console.log(JSON.stringify({ copied: first, input })), 50);
}, 50);
"""
        result = subprocess.run(
            [node, "-e", harness, str(script)],
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["copied"], "Привет")
        self.assertEqual(data["input"], "\x1b]52;c;Y2xpcA==\x07")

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

    def test_tmux_status_shows_session_name(self):
        conf = (ROOT / "tmux.conf").read_text(encoding="utf-8")
        self.assertIn(
            'status-left "#[fg=#93c84f,bold] agentport · #S #[default]"', conf
        )
        self.assertIn("status-left-length 40", conf)
        self.assertIn("base-index 1", conf)
        self.assertIn("pane-base-index 1", conf)
        self.assertIn("renumber-windows on", conf)

    def test_bashrc_completion_and_cd_defaults(self):
        bashrc = (ROOT / "shell" / "bashrc").read_text(encoding="utf-8")
        for marker in (
            "shopt -s autocd cdspell dirspell globstar",
            "set completion-ignore-case on",
            "set show-all-if-ambiguous on",
            "set show-all-if-unmodified on",
            "set colored-stats on",
            "set page-completions off",
            "set skip-completed-text on",
        ):
            self.assertIn(marker, bashrc)

    def test_shell_tools_zoxide_direnv_bat(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("zoxide direnv bat", dockerfile)
        self.assertIn("ln -sf /usr/bin/batcat /usr/local/bin/bat", dockerfile)
        bashrc = (ROOT / "shell" / "bashrc").read_text(encoding="utf-8")
        self.assertIn('eval "$(zoxide init bash)"', bashrc)
        self.assertIn('eval "$(direnv hook bash)"', bashrc)

    def test_prompt_command_preserves_exit_status_around_hooks(self):
        bashrc = (ROOT / "shell" / "bashrc").read_text(encoding="utf-8")
        start = bashrc.index("_agentport_precmd() {")
        end = bashrc.index("PROMPT_COMMAND='_agentport_precmd'", start)
        block = bashrc[start:end]
        self.assertIn("local st=$?", block)
        self.assertLess(block.index("local st=$?"), block.index("_zoxide_hook"))
        self.assertLess(block.index("local st=$?"), block.index("_direnv_hook"))
        self.assertIn('_agentport_ps1 "$st"', block)
        self.assertNotIn("_agentport_st=$?", bashrc)

    def test_shell_integration_osc133_and_tmux_prompt_jump(self):
        bashrc = (ROOT / "shell" / "bashrc").read_text(encoding="utf-8")
        for marker in (
            "_agentport_osc()",
            "_agentport_prompt_marker",
            "_agentport_preexec",
            "133;C",
            '133;D;$st',
            "133;A",
            "Ptmux;",
            "blehook PREEXEC+=_agentport_preexec",
            'PS1="$mark $cwd$git $_agentport_prompt_marker"',
        ):
            self.assertIn(marker, bashrc)
        conf = (ROOT / "tmux.conf").read_text(encoding="utf-8")
        self.assertIn("allow-passthrough on", conf)
        for marker in (
            "bind-key -T copy-mode-vi C-M-Up send-keys -X previous-prompt",
            "bind-key -T copy-mode-vi C-M-Down send-keys -X next-prompt",
            "bind-key P copy-mode",
            "bind-key N copy-mode",
        ):
            self.assertIn(marker, conf)

    def test_shell_startup_has_no_known_noise(self):
        bashrc = (ROOT / "shell" / "bashrc").read_text(encoding="utf-8")
        self.assertIn('if [ -z "${USER:-}" ]', bashrc)
        self.assertIn("# Docker может не выставить USER", bashrc)
        self.assertNotIn("edit_magic_accept", bashrc)
        entrypoint = (ROOT / "entrypoint.sh").read_text(encoding="utf-8")
        self.assertIn('export USER="${USER:-', entrypoint)
        self.assertIn("if [ ! -e /tmp/uvbin/env ]", entrypoint)
        self.assertIn(": > /tmp/uvbin/env", entrypoint)

    def test_prompt_jump_shortcut_for_ttyd_and_notification_target(self):
        terminal = (ROOT / "cli-proxy" / "static" / "terminal.js").read_text(
            encoding="utf-8"
        )
        self.assertIn("attachCustomKeyEventHandler", terminal)
        self.assertIn('"\\x02P"', terminal)
        client = (
            ROOT / "cli-proxy" / "static" / "ghostty" / "client.js"
        ).read_text(encoding="utf-8")
        self.assertIn("terminalNotificationUrl", client)
        self.assertIn('encodeURIComponent("cli:shell")', client)
        self.assertIn('"&session=" +', client)
        index = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        self.assertIn('url.startsWith("/?")', index)
        self.assertIn('parsed.searchParams.get("app")', index)

    def test_ghostty_web_client_is_served_next_to_shell(self):
        base = ROOT / "cli-proxy" / "static" / "ghostty"
        for name in (
            "index.html",
            "client.js",
            "client.css",
            "ghostty-web.js",
            "ghostty-vt.wasm",
            "LICENSE",
        ):
            path = base / name
            self.assertTrue(path.is_file(), path)
            self.assertGreater(path.stat().st_size, 0, path)

        client = (base / "client.js").read_text(encoding="utf-8")
        for marker in (
            "Ghostty.load",
            "new Terminal(",
            "FitAddon",
            'new WebSocket(wsUrl, ["tty"])',
            "AuthToken",
            "observeOsc52",
            "applyPreferences",
            "hasMouseTracking",
            "readResponse",
            "terminal.paste",
            "isAgentLocalUrl",
            "agentport:terminal-open-url",
            "createOscObserver",
            "handleOsc133",
            "agentport:terminal-notify",
            "__agentportLastCommand",
            "showContextMenu",
            "terminal.selectAll",
        ):
            self.assertIn(marker, client)
        index_html = (base / "index.html").read_text(encoding="utf-8")
        for marker in (
            'id="ghostty-menu"',
            'id="ghostty-menu-copy"',
            'id="ghostty-menu-paste"',
            'id="ghostty-menu-select"',
        ):
            self.assertIn(marker, index_html)
        css = (base / "client.css").read_text(encoding="utf-8")
        self.assertIn(".ghostty-menu", css)

        index = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        self.assertNotIn('wsTools.set("app:ghostty-shell"', index)
        self.assertIn(
            'shellTool.href = cliBase + "static/ghostty/index.html?arg=shell"',
            index,
        )
        self.assertIn('shellTool.name = "Shell"', index)
        self.assertIn('item.tool === "app:ghostty-shell"', index)
        self.assertIn('toolKey === "app:ghostty-shell"', index)
        self.assertIn('app === "app:ghostty-shell"', index)
        self.assertIn('parsed.searchParams.get("project")', index)
        self.assertIn('agentportApi("/api/agent/open"', index)
        self.assertIn('type !== "agentport:terminal-open-url"', index)
        self.assertIn('type !== "agentport:terminal-notify"', index)
        self.assertIn('agentportApi("/api/agent/notify"', index)
        interface = (ROOT / "portal" / "interface.html").read_text(encoding="utf-8")
        self.assertIn('["cli:shell", "Shell"]', interface)
        self.assertNotIn('["app:ghostty-shell"', interface)

        node = shutil.which("node")
        if node:
            subprocess.run(
                [node, "--check", str(base / "client.js")], check=True
            )


if __name__ == "__main__":
    unittest.main()
