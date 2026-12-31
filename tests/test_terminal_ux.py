import json
import os
import pathlib
import re
import select
import shutil
import subprocess
import tempfile
import time
import unittest

try:
    import pty
except ImportError:  # Windows
    pty = None

ROOT = pathlib.Path(__file__).resolve().parents[1]
STATIC = ROOT / "cli-proxy" / "static"


def _bash_supports_shell_integration():
    bash = shutil.which("bash")
    if not bash or pty is None:
        return False
    result = subprocess.run(
        [bash, "-c", 'echo "${BASH_VERSINFO[0]}"'],
        capture_output=True, text=True, timeout=10,
    )
    return result.returncode == 0 and result.stdout.strip().isdigit() and int(
        result.stdout.strip()
    ) >= 5


def _run_interactive_bash(rcfile, steps, timeout=20.0):
    """Запускает интерактивный bash в pty и возвращает весь его вывод.

    steps — пары (ввод, regex): после ввода ждём, пока regex найдётся в
    выводе, появившемся после этого ввода (None — короткая пауза).
    """
    with tempfile.TemporaryDirectory() as home:
        env = {
            key: value for key, value in os.environ.items()
            if key not in ("TMUX", "TMUX_PANE", "PROMPT_COMMAND", "PS0", "PS1")
        }
        env.update(
            HOME=home, HISTFILE="/dev/null", TERM="xterm-256color",
            _ZO_DATA_DIR=home,
        )
        pid, fd = pty.fork()
        if pid == 0:
            os.chdir(home)
            os.execvpe(
                "bash", ["bash", "--noprofile", "--rcfile", str(rcfile), "-i"], env
            )
        output = b""

        def read_until(pattern, limit, start):
            nonlocal output
            end = time.time() + limit
            while time.time() < end:
                ready, _, _ = select.select([fd], [], [], 0.05)
                if ready:
                    try:
                        chunk = os.read(fd, 65536)
                    except OSError:
                        return False
                    if not chunk:
                        return False
                    output += chunk
                if pattern is not None and re.search(pattern, output[start:]):
                    return True
            return pattern is None

        try:
            ready = read_until(rb"\x1b\]133;B\x07", timeout, 0)
            read_until(None, 1.0, 0)  # ble.sh дорисовывает prompt
            for text, pattern in steps:
                start = len(output)
                os.write(fd, text.encode() + b"\r")
                if not read_until(pattern, timeout if pattern else 0.8, start):
                    break
        finally:
            captured = output  # без маркеров от завершающего exit
            try:
                os.write(fd, b"exit\r")
                read_until(None, 0.3, 0)
            except OSError:
                pass
            os.close(fd)
            try:
                os.waitpid(pid, 0)
            except ChildProcessError:
                pass
        return ready, captured


def _tmux_supports_project_conf():
    """tmux.conf рассчитан на версию tmux из образа; на более старой не проверяем."""
    if pty is None or not shutil.which("tmux"):
        return False
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    pinned = re.search(r"ARG TMUX_VERSION=(\d+)\.(\d+)", dockerfile)
    version = subprocess.run(
        ["tmux", "-V"], capture_output=True, text=True, timeout=10
    ).stdout
    installed = re.search(r"(\d+)\.(\d+)", version)
    return bool(pinned and installed) and tuple(map(int, installed.groups())) >= tuple(
        map(int, pinned.groups())
    )


def _tmux_after_events(conf_text, command, events, state_format, ready):
    """Шлёт ввод в клиент tmux (pty) и возвращает состояние после каждого шага.

    Сервер отдельный (-L, свой TMUX_TMPDIR) и без плагинов resurrect/continuum,
    чтобы тест не трогал сессии пользователя. command — программа в панели,
    state_format — формат tmux для состояния, ready(tmux) — готовность стенда.
    Последним элементом возвращается текст панели.
    """
    import fcntl
    import struct
    import termios

    with tempfile.TemporaryDirectory() as tmp:
        conf = pathlib.Path(tmp) / "tmux.conf"
        conf.write_text(
            "\n".join(
                line for line in conf_text.splitlines() if "tmux-plugins" not in line
            ) + "\n",
            encoding="utf-8",
        )
        env = {
            key: value for key, value in os.environ.items()
            if key not in ("TMUX", "TMUX_PANE")
        }
        env.update(TMUX_TMPDIR=tmp, TERM="xterm-256color", HOME=tmp)
        base = ["tmux", "-L", f"agentport-test-{os.getpid()}", "-f", str(conf)]

        def tmux(*args):
            return subprocess.run(
                base + list(args), env=env, capture_output=True, text=True, timeout=10
            ).stdout.strip()

        started = subprocess.run(
            base + ["new-session", "-d", "-s", "t", "-x", "100", "-y", "30", command],
            env=env, capture_output=True, text=True, timeout=10,
        )
        if started.returncode != 0:
            raise AssertionError(started.stderr)
        pid, fd = pty.fork()
        if pid == 0:
            os.execvpe("tmux", base + ["attach", "-t", "t"], env)
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 100, 0, 0))

        def drain(seconds):
            end = time.time() + seconds
            while time.time() < end:
                readable, _, _ = select.select([fd], [], [], 0.05)
                if readable:
                    try:
                        if not os.read(fd, 65536):
                            return
                    except OSError:
                        return

        def state():
            return tmux("display-message", "-p", "-t", "t", state_format)

        states = []
        try:
            end = time.time() + 10
            while time.time() < end:
                drain(0.2)
                if tmux("list-clients", "-t", "t") and ready(tmux):
                    break
            else:
                raise AssertionError("tmux test stand is not ready")
            for event in events:
                before = state()
                os.write(fd, event)
                end = time.time() + 1.5
                while time.time() < end:
                    drain(0.1)
                    if state() != before:
                        break
                states.append(state())
            states.append(tmux("capture-pane", "-p", "-t", "t"))
        finally:
            tmux("kill-server")
            try:
                os.close(fd)
            except OSError:
                pass
            try:
                os.waitpid(pid, 0)
            except ChildProcessError:
                pass
        return states


class TerminalUxTest(unittest.TestCase):
    def test_tmux_first_wheel_event_scrolls_history(self):
        """Первый щелчок колеса листает историю, а не только входит в copy-mode."""
        conf = (ROOT / "tmux.conf").read_text(encoding="utf-8")
        self.assertIn("bind-key -T root WheelUpPane", conf)
        if not _tmux_supports_project_conf():
            self.skipTest("needs a pty and tmux not older than in the image")
        wheel_up = b"\x1b[<64;10;10M"
        wheel_down = b"\x1b[<65;10;10M"
        states = _tmux_after_events(
            conf,
            "sh -c 'seq 1 300; exec cat'",
            [wheel_up, wheel_up, wheel_down, wheel_down],
            "#{pane_in_mode} #{scroll_position}",
            lambda tmux: tmux(
                "display-message", "-p", "-t", "t", "#{?#{>=:#{history_size},200},1,}"
            ) == "1",
        )
        # Пять строк на событие; вернувшись в конец, панель выходит из copy-mode.
        self.assertEqual(states[:-1], ["1 5", "1 10", "1 5", "0"], states)

    def test_tmux_right_click_menu_stays_open(self):
        """Меню tmux не закрывается от обычного правого клика (нажал и отпустил).

        Так его открывает и пункт «Правый клик в программу» в Shell. Пункт меню
        «Mark» (клавиша m) срабатывает, только пока меню открыто; иначе m уходит
        в программу как обычный ввод.
        """
        conf = (ROOT / "tmux.conf").read_text(encoding="utf-8")
        self.assertIn("display-menu -O -T", conf)
        if not _tmux_supports_project_conf() or not shutil.which("sed"):
            self.skipTest("needs a pty, sed and tmux not older than in the image")
        click = b"\x1b[<2;10;10M\x1b[<2;10;10m"
        click_elsewhere = b"\x1b[<0;80;25M\x1b[<0;80;25m"

        def menu_rebound(tmux):
            binding = tmux("list-keys", "-T", "root", "MouseDown3Pane")
            return "display-menu -O" in binding and "display-menu -T" not in binding

        states = _tmux_after_events(
            conf, "cat", [click, b"m"], "#{pane_marked}", menu_rebound
        )
        self.assertEqual(states[:-1], ["0", "1"], states)
        self.assertNotIn("m", states[-1])

        # Клик мимо меню закрывает его: m уходит в программу.
        states = _tmux_after_events(
            conf, "cat", [click, click_elsewhere, b"m"], "#{pane_marked}", menu_rebound
        )
        self.assertEqual(states[:-1], ["0", "0", "0"], states)
        self.assertIn("m", states[-1])

        # Программа, которая сама следит за мышью, получает клик вместо меню.
        states = _tmux_after_events(
            conf,
            "sh -c \"printf '\\033[?1000h\\033[?1006h'; exec cat -v\"",
            [click],
            "#{mouse_any_flag}",
            menu_rebound,
        )
        self.assertEqual(states[0], "1", states)
        self.assertIn("^[[<2;10;10M^[[<2;10;10m", states[-1])

    def test_cli_proxy_serves_self_hosted_terminal_assets(self):
        conf = (ROOT / "cli-proxy" / "nginx.conf").read_text(encoding="utf-8")
        self.assertIn("location /static/", conf)
        self.assertIn("location /static/ghostty/", conf)
        self.assertIn("location /static/shared/", conf)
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
        js = (STATIC / "clipboard.js").read_text(encoding="utf-8")
        self.assertIn("registerOscHandler(52", js)
        self.assertIn("term.input", js)
        self.assertIn("shared/clipboard.js", js)
        self.assertIn("createOsc52Handler", js)
        shared = (STATIC / "shared" / "clipboard.js").read_text(encoding="utf-8")
        self.assertIn("navigator.clipboard", shared)
        # Чтение буфера — только после подтверждения пользователя.
        self.assertIn("confirmClipboardRead", shared)
        core = (STATIC / "shared" / "term-core.js").read_text(encoding="utf-8")
        self.assertIn("export function decodeBase64", core)
        self.assertIn("export function parseOsc52", core)
        conf = (ROOT / "cli-proxy" / "nginx.conf").read_text(encoding="utf-8")
        self.assertIn('src="/static/clipboard.js"', conf)

    def test_terminal_js_logic(self):
        """Поведение клиентов: tests/js/*.test.mjs под node.

        Разбор OSC (в том числе разорванных между кадрами), кодирование мыши,
        накопление колеса, паузы переподключения, порог уведомлений и OSC 52
        с подтверждением чтения для обоих клиентов.
        """
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        tests = sorted(str(path) for path in (ROOT / "tests" / "js").glob("*.test.mjs"))
        self.assertTrue(tests)
        result = subprocess.run(
            [node, "--test", *tests],
            capture_output=True, text=True, timeout=120, cwd=str(ROOT),
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_terminal_defaults_match_ttyd_flags(self):
        """Значения по умолчанию в term-core.js не расходятся с entrypoint.sh."""
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        core = STATIC / "shared" / "term-core.js"
        script = (
            "import(process.argv[1]).then((m) => console.log(JSON.stringify({"
            "family: m.FONT_FAMILY, size: m.FONT_SIZE, scrollback: m.SCROLLBACK,"
            "faces: m.FONT_FACES, theme: m.TERMINAL_THEME})))"
        )
        result = subprocess.run(
            [node, "-e", script, core.as_uri()],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        defaults = json.loads(result.stdout)

        entrypoint = (ROOT / "entrypoint.sh").read_text(encoding="utf-8")
        self.assertIn(f"-t fontSize={defaults['size']} ", entrypoint)
        self.assertIn(f"-t scrollback={defaults['scrollback']} ", entrypoint)
        self.assertIn(f"-t fontFamily='{defaults['family']}'", entrypoint)
        theme = json.loads(re.search(r"-t 'theme=(\{.*?\})'", entrypoint).group(1))
        for key, value in theme.items():
            self.assertEqual(defaults["theme"].get(key), value, key)

        terminal = (STATIC / "terminal.js").read_text(encoding="utf-8")
        for face in defaults["faces"]:
            self.assertIn(face, terminal)
        for family in defaults["family"].split(", "):
            self.assertIn(family, terminal)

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
            # длительность команды в D-маркере и запасной путь без ble.sh
            "${ms:+;ms=$ms}",
            'PS0="${_agentport_ps0}${PS0:-}"',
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

    def _assert_command_markers(self, rcfile):
        ready, output = _run_interactive_bash(
            rcfile,
            [
                ("sleep 0.3", rb"\x1b\]133;D;0[^\x07]*\x07"),
                ("false", rb"\x1b\]133;D;1[^\x07]*\x07"),
                ("", None),  # пустой Enter — не команда
                ("true", rb"\x1b\]133;D;0[^\x07]*\x07"),
            ],
        )
        self.assertTrue(ready, output[-400:])
        markers = [
            m.decode() for m in re.findall(rb"\x1b\]133;([CD][^\x07\x1b]*)\x07", output)
        ]
        kinds = [m.split(";")[0] + (";" + m.split(";")[1] if m[0] == "D" else "") for m in markers]
        self.assertEqual(kinds, ["C", "D;0", "C", "D;1", "C", "D;0"], markers)
        durations = [int(m.split("ms=")[1]) for m in markers if "ms=" in m]
        self.assertEqual(len(durations), 3, markers)
        self.assertGreaterEqual(durations[0], 250, markers)
        self.assertLess(durations[0], 5000, markers)

    def test_bash_reports_command_start_status_and_duration(self):
        """bash из shell/bashrc шлёт C и D;<код>;ms=<длительность>."""
        if not _bash_supports_shell_integration():
            self.skipTest("needs bash 5+ and a pty")
        self._assert_command_markers(ROOT / "shell" / "bashrc")

    def test_bash_reports_commands_without_blesh(self):
        """Без ble.sh маркеры не пропадают: их ставит PS0."""
        if not _bash_supports_shell_integration():
            self.skipTest("needs bash 5+ and a pty")
        bashrc = (ROOT / "shell" / "bashrc").read_text(encoding="utf-8")
        self.assertIn("/usr/share/blesh/ble.sh", bashrc)
        with tempfile.TemporaryDirectory() as tmp:
            rcfile = pathlib.Path(tmp) / "bashrc"
            rcfile.write_text(
                bashrc.replace("/usr/share/blesh/ble.sh", "/nonexistent/ble.sh"),
                encoding="utf-8",
            )
            self._assert_command_markers(rcfile)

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
        # Сочетание и последовательность для tmux — общие для обоих клиентов.
        self.assertIn("shared/term-core.js", terminal)
        self.assertIn("core.promptJumpSequence(event)", terminal)
        core = (STATIC / "shared" / "term-core.js").read_text(encoding="utf-8")
        self.assertIn('export const TMUX_PREFIX = "\\x02";', core)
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
            "clearEmptySelection",
            '"../shared/term-core.js"',
            '"../shared/clipboard.js"',
            "scheduleReconnect",
            "reconnectDelay(reconnectAttempts)",
            "shouldNotifyCommand",
            '"touchmove"',
            "scrollByPixels",
        ):
            self.assertIn(marker, client)
        # Автоповтор не должен отключаться после первой неудачной попытки.
        self.assertNotIn("doReconnect", client)
        # Ручное переподключение — по Enter или нажатию на сообщение.
        self.assertIn('statusEl.addEventListener("click", manualReconnect)', client)
        index_html = (base / "index.html").read_text(encoding="utf-8")
        for marker in (
            'id="ghostty-menu"',
            'id="ghostty-menu-copy"',
            'id="ghostty-menu-paste"',
            'id="ghostty-menu-select"',
            'id="ghostty-menu-forward"',
            'id="ghostty-menu-hint"',
        ):
            self.assertIn(marker, index_html)
        css = (base / "client.css").read_text(encoding="utf-8")
        self.assertIn(".ghostty-menu", css)
        self.assertNotIn("body.bell", css)
        self.assertIn("touch-action: none", css)
        self.assertIn("#ghostty-status.is-action", css)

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
            for script in (
                base / "client.js",
                STATIC / "shared" / "term-core.js",
                STATIC / "shared" / "clipboard.js",
                STATIC / "clipboard.js",
                STATIC / "terminal.js",
            ):
                subprocess.run([node, "--check", str(script)], check=True)


if __name__ == "__main__":
    unittest.main()
