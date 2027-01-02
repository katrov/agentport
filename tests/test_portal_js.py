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

    def test_tasks_poll_when_event_stream_disconnects(self):
        text = (ROOT / "portal" / "tasks.js").read_text(encoding="utf-8")
        self.assertIn("schedulePoll", text)
        self.assertIn("pollDelay = 1000", text)
        self.assertIn("Math.min(pollDelay * 2, 30000)", text)
        self.assertIn('stream.addEventListener("resync"', text)

    def test_project_modal_exists_before_workspace_script(self):
        html = (ROOT / "portal" / "index.html").read_text(encoding="utf-8")
        self.assertLess(
            html.index('id="ws-project-modal"'),
            html.index('<script src="/index.js"></script>'),
            "index.js must run after the project modal markup exists",
        )
        css = (ROOT / "portal" / "index.css").read_text(encoding="utf-8")
        self.assertIn(".ws-modal[hidden]", css)

    def test_live_events_replace_polling(self):
        for name in ("update.html", "backups.html", "services.html", "status.html"):
            text = (ROOT / "portal" / name).read_text(encoding="utf-8")
            self.assertIn("EventSource", text, name)
            self.assertIn("/api/power/events?stream=", text, name)
        index = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        self.assertIn("wsConnectLiveEvents", index)
        self.assertIn("/api/power/events?stream=status", index)
        self.assertIn("/api/sessions/events", index)

    def test_log_viewer_controls(self):
        html = (ROOT / "portal" / "logs.html").read_text(encoding="utf-8")
        for marker in ('id="search"', 'id="follow"', 'id="pause"', 'id="since"',
                       'id="log-meta"', '&since=', 'aria-pressed="false"'):
            self.assertIn(marker, html)

    def test_language_switch_and_theme_fixes(self):
        for page in sorted((ROOT / "portal").glob("*.html")):
            text = page.read_text(encoding="utf-8")
            self.assertIn('<script src="/i18n-en.js"></script>', text, page.name)
            self.assertIn('<script src="/i18n.js"></script>', text, page.name)
        controls = (ROOT / "portal" / "controls.html").read_text(encoding="utf-8")
        interface = (ROOT / "portal" / "interface.html").read_text(encoding="utf-8")
        self.assertIn("data-lang-select", controls)
        self.assertIn("data-lang-select", interface)
        dictionary = (ROOT / "portal" / "i18n-en.js").read_text(encoding="utf-8")
        self.assertIn('"Сервисы и питание": "Services & power"', dictionary)
        self.assertIn('"Система обновления": "Update system"', dictionary)
        self.assertIn('"Инструменты в сайдбаре": "Sidebar tools"', dictionary)
        self.assertIn('"Ожидание связи с сервером…": "Waiting for the server…"', dictionary)
        theme = (ROOT / "portal" / "theme.js").read_text(encoding="utf-8")
        self.assertIn('addEventListener("storage"', theme)
        i18n = (ROOT / "portal" / "i18n.js").read_text(encoding="utf-8")
        self.assertIn('addEventListener("storage"', i18n)
        components = (ROOT / "portal" / "components.css").read_text(encoding="utf-8")
        for selector in ('html[data-theme="light"] .check', 'html[data-theme="light"] .service',
                         'html[data-theme="light"] .text', 'html[data-theme="light"] .btn--accent'):
            self.assertIn(selector, components, selector)
        projects = (ROOT / "portal" / "projects.html").read_text(encoding="utf-8")
        self.assertIn('html[data-theme="light"] .badge', projects)

    def test_custom_selects_and_internal_page_persistence(self):
        ui = (ROOT / "portal" / "ui.js").read_text(encoding="utf-8")
        components = (ROOT / "portal" / "components.css").read_text(encoding="utf-8")
        self.assertIn("agentport-select__button", ui)
        self.assertIn("agentport-select__menu", ui)
        self.assertIn(".agentport-select__button", components)
        index = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        self.assertIn("wsToolHref(tool, slot.session, slot.project, slot.page)", index)
        self.assertIn("page: p.page || null", index)
        self.assertIn("item.page", index)
        self.assertIn("wsIsShellReady", index)
        self.assertIn("wsLinkDown", index)
        self.assertIn("Ожидание связи с сервером", index)
        self.assertIn("Shell не запущен", index)
        self.assertIn("if (!wsIsReady(tool))", index)

    def test_workspace_status_update(self):
        index_html = (ROOT / "portal" / "index.html").read_text(encoding="utf-8")
        for marker in ("ws-conn", "ws-banner", "ws-pane-tabs", "ws-notify"):
            self.assertIn('id="' + marker + '"', index_html, marker)
        self.assertNotIn("ws-onboarding", index_html)
        self.assertIn("ws-notify-pop", index_html)
        self.assertIn("ws-notify-badge", index_html)
        self.assertNotIn('<div class="ws-banner"', index_html)
        self.assertNotIn('id="ws-version"', index_html)
        self.assertNotIn('id="ws-conn-text"', index_html)
        controls = (ROOT / "portal" / "controls.html").read_text(encoding="utf-8")
        self.assertIn('id="agentport-version"', controls)
        self.assertIn("/api/power/update", controls)
        index = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        for marker in ("wsRenderUpdate", "wsLoadUpdateStatus", "wsRenderBanner",
                       "wsSetConn", "wsRenderPaneTabs", "/api/power/events?stream=update"):
            self.assertIn(marker, index, marker)
        self.assertNotIn("wsRenderOnboarding", index)
        css = (ROOT / "portal" / "index.css").read_text(encoding="utf-8")
        self.assertIn(".ws-pane-tabs", css)
        self.assertIn('.ws-pane:not(.is-active)', css)
        i18n = (ROOT / "portal" / "i18n.js").read_text(encoding="utf-8")
        self.assertIn("navigator.languages", i18n)
        update = (ROOT / "portal" / "update.html").read_text(encoding="utf-8")
        for marker in ("id=\"update-version\"", "id=\"update-commit\"",
                       "id=\"update-sessions\"", "id=\"update-steps\"",
                       "id=\"update-rollback\"", "id=\"update-reload\""):
            self.assertIn(marker, update, marker)
        for name in ("services.html", "backups.html", "docker.html", "diagnostics.html"):
            html = (ROOT / "portal" / name).read_text(encoding="utf-8")
            self.assertIn("dataset.state", html, name)
            self.assertIn("aria-live", html, name)
        power = (ROOT / "power" / "api.py").read_text(encoding="utf-8")
        self.assertIn("def version_info", power)
        self.assertIn('**version_info()', power)
        e2e = (ROOT / "tests" / "e2e" / "ui.spec.js").read_text(encoding="utf-8")
        self.assertIn("interface-light-en", e2e)
        self.assertIn("workspace-mobile", e2e)

    def test_vscode_folder_restored_from_browser_state(self):
        index = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        self.assertIn("wsStartCodeFolderBridge", index)
        self.assertIn("/__agentport/folder.html", index)
        self.assertIn("var folder = wsCodeFolder || \"/workspace\"", index)
        self.assertIn("searchParams.set(\"folder\", folder)", index)
        helper = (ROOT / "portal" / "__agentport" / "folder.html").read_text(encoding="utf-8")
        self.assertIn("vscode-web-state-db-global", helper)
        self.assertIn("recently.opened", helper)
        for name in ("Caddyfile", "Caddyfile.localhost"):
            caddy = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("handle /__agentport/*", caddy, name)
            self.assertIn("root * /srv/portal", caddy, name)

    def test_new_cli_session_gets_immediate_sidebar_chip(self):
        index = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        self.assertIn("wsPendingSessions", index)
        self.assertIn("wsConfirmPendingSession", index)
        self.assertIn("wsPendingSessions.forEach", index)
        self.assertIn("!(wsStatus.sessions || []).includes(sess)", index)

    def test_notification_targets_stay_in_workspace(self):
        index_html = (ROOT / "portal" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="ws-banner-actions"', index_html)
        self.assertIn('id="ws-side-foot" hidden', index_html)
        self.assertNotIn('id="ws-banner-link" href="/update.html" target="_blank"', index_html)
        index = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        self.assertIn('wsOpenPage("/update.html")', index)
        self.assertIn("wsOpenNotificationTarget", index)
        self.assertIn('foot.hidden = !has', index)
        self.assertIn("agentport:open-url", index)
        self.assertIn('bootParams.get("open")', index)
        sw = (ROOT / "portal" / "sw.js").read_text(encoding="utf-8")
        self.assertIn("agentport:open-url", sw)
        self.assertNotIn("client.navigate(url)", sw)
        self.assertIn('/?open=', sw)
        css = (ROOT / "portal" / "index.css").read_text(encoding="utf-8")
        self.assertIn("body:not(.ws-collapsed):not(.ws-hidden) .ws-side__foot", css)

    def test_missing_shell_service_is_not_treated_as_stopped(self):
        index = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        start = index.index("function wsIsShellReady(")
        end = index.index("function wsIsReady(", start)
        block = index[start:end]
        self.assertIn("if (!Object.prototype.hasOwnProperty.call(services, \"shell\")) return true;", block)
        self.assertNotIn("wsServicesKnown", index)
        power = (ROOT / "power" / "api.py").read_text(encoding="utf-8")
        self.assertIn('STATUS_SERVICES = ("shell", "desktop", "browser", "dsh", "hermes", "files", "code")', power)

    def test_transient_connection_loss_keeps_iframes(self):
        index = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        start = index.index("function liveError(")
        end = index.index("function liveOpen(", start)
        block = index[start:end]
        self.assertNotIn("wsMarkLinkDown", block)
        self.assertIn("wsScheduleLinkProbe", block)
        start = index.index('if ((tool.kind === "cli" || tool.service) && wsLinkDown)')
        block = index[start:start + 700]
        self.assertIn("wsSetPaneLoading", block)
        self.assertIn("if (el.iframe && wsUpdate && wsUpdate.running)", block)

    def test_layout_switch_keeps_existing_panes(self):
        index = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        start = index.index("function wsSetLayout(")
        end = index.index("function wsSyncPanes(", start)
        block = index[start:end]
        self.assertIn("wsCreatePane", block)
        self.assertNotIn("wsBuildPanes", block)
        self.assertIn("keepSlots", block)

    def test_tool_switch_reuses_parked_iframes(self):
        index = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        self.assertIn("WS_FRAME_CACHE_MAX", index)
        self.assertIn("function wsParkFrame(", index)
        self.assertIn("function wsTakeFrame(", index)
        # Смена ключа паркует iframe, а не удаляет; обратный переход берёт его из кэша.
        self.assertIn("wsParkFrame(el);", index)
        self.assertIn("if (!el.iframe && !wsTakeFrame(el, slot.key))", index)
        # Явный закрытие/reload по-прежнему удаляет iframe, а не паркует.
        start = index.index("function wsClosePane(")
        block = index[start:start + 1600]
        self.assertIn("pane.remove()", block)

    def test_command_palette_and_theme(self):
        ui = (ROOT / "portal" / "ui.js").read_text(encoding="utf-8")
        self.assertIn("agentportCommandPalette", ui)
        self.assertIn('key === "k"', ui)
        self.assertIn("aria-modal", ui)
        theme = (ROOT / "portal" / "theme.js").read_text(encoding="utf-8")
        self.assertIn("agentport:theme", theme)
        self.assertIn("prefers-color-scheme: light", theme)
        tokens = (ROOT / "portal" / "tokens.css").read_text(encoding="utf-8")
        self.assertIn('html[data-theme="light"]', tokens)
        components = (ROOT / "portal" / "components.css").read_text(encoding="utf-8")
        self.assertIn('html[data-theme="light"] .log-box', components)
        for page in sorted((ROOT / "portal").glob("*.html")):
            text = page.read_text(encoding="utf-8")
            self.assertIn('<script src="/theme.js"></script>', text, page.name)

    def test_internal_back_uses_history_with_controls_fallback(self):
        ui = (ROOT / "portal" / "ui.js").read_text(encoding="utf-8")
        self.assertIn("agentportBack", ui)
        self.assertIn("document.referrer", ui)
        self.assertIn("window.parent !== window", ui)
        self.assertNotIn("window.history.back()", ui)
        for name in ("2fa.html", "backups.html", "clipboard.html", "diagnostics.html",
                     "docker.html", "env.html", "git.html", "interface.html",
                     "logs.html", "network.html", "notifications.html", "ops.html",
                     "services.html", "sessions.html", "status.html", "update.html"):
            html = (ROOT / "portal" / name).read_text(encoding="utf-8")
            self.assertIn("agentportBack('/controls.html')", html, name)
            self.assertIn('href="/controls.html"', html, name)
            self.assertIn('<script src="/ui.js"></script>', html, name)

    def test_internal_pages_use_single_column_main(self):
        for name in ("2fa.html", "clipboard.html", "env.html", "git.html"):
            html = (ROOT / "portal" / name).read_text(encoding="utf-8")
            self.assertIn('<main class="wrap">', html, name)
            self.assertNotIn('<main class="wrap grid">', html, name)

    def test_projects_page_has_no_portal_button(self):
        html = (ROOT / "portal" / "projects.html").read_text(encoding="utf-8")
        self.assertNotIn("← Портал", html)

    def test_projects_page_has_no_nested_portal_open_button(self):
        html = (ROOT / "portal" / "projects.html").read_text(encoding="utf-8")
        self.assertNotIn("/?app=cli:claude", html)

    def test_pane_reload_recreates_iframe(self):
        js = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        self.assertNotIn('frame.src = "about:blank"', js)

    def test_browser_app_uses_dedicated_service(self):
        js = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        self.assertIn('guiBase + "browser/"', js)
        self.assertNotIn("launch?app=browser", js)

    def test_cursor_ide_app_removed(self):
        js = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        self.assertNotIn('["cursor", "Cursor"', js)

    def test_antigravity_gui_removed(self):
        js = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        self.assertNotIn('guiBase + "antigravity/"', js)
        self.assertNotIn("launch?app=antigravity", js)

    def test_pane_loading_indicator(self):
        js = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        css = (ROOT / "portal" / "index.css").read_text(encoding="utf-8")
        self.assertIn("wsSetPaneLoading", js)
        self.assertIn(".ws-pane__loading", css)
        self.assertIn(".ws-pane__spinner", css)

    def test_pane_waits_for_service_health(self):
        js = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        self.assertIn("wsIsReady", js)
        self.assertIn("data.serviceHealth", js)

    def test_power_action_has_pending_indicator(self):
        js = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        self.assertIn("wsPowerPending", js)
        self.assertIn("Выключение…", js)
        self.assertIn("Включение…", js)

    def test_env_page_has_global_variables(self):
        html = (ROOT / "portal" / "env.html").read_text(encoding="utf-8")
        for marker in (
            'id="global-rows"',
            'id="global-key"',
            'id="global-add"',
            'id="save"',
            'id="apply-hint"',
            "Сохранить изменения",
            "Применить всё заново",
            "/api/env/batch",
            "is-dirty",
            "function collectChanges()",
            "delete_env",
            "delete_global",
            "needsApply",
            "Сохранено, но не применено",
            "Сохранено. Нажми «Применить всё заново»",
            "Сначала сохраните изменения",
            "Несохранённых изменений:",
        ):
            self.assertIn(marker, html)
        self.assertNotIn('params.set("scope", scope)', html)
        self.assertNotIn('save.textContent = "Сохранить"', html)

    def test_sidebar_collapse_has_two_stages(self):
        js = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        css = (ROOT / "portal" / "index.css").read_text(encoding="utf-8")
        self.assertIn("wsSidebarState", js)
        self.assertIn("toggleSidebar", js)
        self.assertIn('localStorage.setItem(WS_COLLAPSE_KEY, String(state))', js)
        self.assertIn("body.ws-hidden #workspace-view { padding-left: 14px; }", css)
        self.assertIn("body.ws-hidden .ws-side:hover", css)

    def test_sidebar_hidden_tools_settings(self):
        html = (ROOT / "portal" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('id="ws-side-settings"', html)
        js = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        self.assertIn("WS_HIDDEN_KEY", js)
        self.assertIn("ws-hidden-tools", js)
        self.assertNotIn("wsShowSidebarSettings", js)
        page = (ROOT / "portal" / "interface.html").read_text(encoding="utf-8")
        self.assertIn('id="interface-list"', page)
        self.assertIn("agentport:ws-hidden-tools", page)
        self.assertIn('href="/controls.html"', page)

    def test_interface_missing_markers_and_prepaint_filter(self):
        page = (ROOT / "portal" / "interface.html").read_text(encoding="utf-8")
        self.assertIn("не установлен", page)
        self.assertIn("/api/sessions", page)
        js = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        self.assertIn("agentport:ws-available", js)
        self.assertIn("loadAvailableCache", js)

    def test_internal_pages_hide_service_controls(self):
        js = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        self.assertIn('const isInternal = t.kind === "gui" && !t.service;', js)
        self.assertIn("close.hidden = isInternal;", js)
        self.assertIn("badge.hidden = isInternal;", js)
        self.assertIn("open.hidden = isInternal;", js)

    def test_git_ssh_not_in_sidebar(self):
        js = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        self.assertIn('["УПРАВЛЕНИЕ", ["app:controls", "app:projects"]]', js)
        self.assertNotIn('["НАСТРОЙКИ"', js)
        self.assertNotIn('"app:git"]', js)
        self.assertIn('wsTools.set("app:git"', js)

    def test_sessions_page_lists_and_closes_sessions(self):
        html = (ROOT / "portal" / "sessions.html").read_text(encoding="utf-8")
        self.assertIn('id="session-list"', html)
        self.assertIn("/api/sessions/kill", html)
        self.assertIn('id="close-all"', html)
        controls = (ROOT / "portal" / "controls.html").read_text(encoding="utf-8")
        self.assertIn('href="/sessions.html"', controls)

    def test_management_pages_use_same_content_width(self):
        for name in ("2fa.html", "clipboard.html", "env.html", "git.html", "logs.html", "sessions.html", "status.html"):
            text = (ROOT / "portal" / name).read_text(encoding="utf-8")
            self.assertIn(".wrap{max-width:980px;", text, name)
        components = (ROOT / "portal" / "components.css").read_text(encoding="utf-8")
        self.assertIn(".wrap{max-width:980px;", components)

    def test_workspace_header_controls_have_descriptions(self):
        html = (ROOT / "portal" / "index.html").read_text(encoding="utf-8")
        for marker in (
            'id="ws-menu" type="button" aria-label="Свернуть до иконок"',
            'data-layout="1" class="is-on" aria-label="1 инструмент"',
            'aria-label="Закрыть активную панель"',
            'aria-label="Вывод"',
            'aria-label="Режим выделения"',
            'aria-label="Загрузить файл"',
            'aria-label="Питание"',
            'aria-label="Открыть в новой вкладке"',
            'id="ws-output-search" type="search" placeholder="Поиск…" aria-label="Поиск по выводу"',
            'id="ws-output-copy" type="button" aria-label="Копировать вывод"',
            'id="ws-output-close" type="button" aria-label="Закрыть вывод"',
            'id="ws-project-close" aria-label="Закрыть"',
            'id="ws-banner-close" type="button" hidden aria-label="Скрыть уведомление"',
            'id="ws-tooltip" role="tooltip" hidden',
        ):
            self.assertIn(marker, html)
        js = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        for marker in (
            'const ROOTS = ".ws-top, .ws-pane__head, .ws-modal, .ws-notify-pop";',
            "function initWorkspaceTooltips()",
            "initWorkspaceTooltips();",
            'document.addEventListener("pointerover"',
            'document.addEventListener("focusin"',
            'badge.setAttribute("aria-label", "Статус панели: " + badgeText);',
            'power.setAttribute("aria-label", powerLabel);',
            'select.setAttribute("aria-label", selectionLabel);',
            'menu.setAttribute("aria-label", label);',
        ):
            self.assertIn(marker, js)
        self.assertNotIn('close.title = "Закрыть панель";', js)
        self.assertIn('close.setAttribute("aria-label", "Закрыть панель");', js)
        self.assertIn('reload.setAttribute("aria-label", "Перезапустить панель");', js)
        dictionary = (ROOT / "portal" / "i18n-en.js").read_text(encoding="utf-8")
        for source, target in (
            ("Закрыть панель", "Close panel"),
            ("Копировать вывод", "Copy output"),
            ("Закрыть вывод", "Close output"),
            ("Поиск по выводу", "Search output"),
            ("Статус панели", "Panel status"),
        ):
            self.assertIn(f'"{source}": "{target}"', dictionary)
        i18n = (ROOT / "portal" / "i18n.js").read_text(encoding="utf-8")
        self.assertIn('[/^Статус панели: (.+)$/, "Panel status: $1"]', i18n)

    def test_sidebar_double_click_toggles_max_states(self):
        js = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        for marker in (
            'const sidebarToggle = document.getElementById("ws-menu");',
            'sidebarToggle.addEventListener("click", (event) => {',
            'sidebarToggle.addEventListener("dblclick", (event) => {',
            "wsSidebarClickTimer",
            "wsSidebarClickState",
            "wsSidebarClickMobile",
            "setSidebarState(start === 2 ? 0 : 2);",
            'document.body.classList.toggle("ws-mobile-open", !wsSidebarClickMobile);',
            "}, 200);",
        ):
            self.assertIn(marker, js)
        # Одиночный клик по-прежнему проходит двухступенчатое сворачивание.
        self.assertIn("else toggleSidebar();", js)

    def test_team_dashboard_workflow_filter_uses_board_team(self):
        js = (ROOT / "portal" / "team-dashboard.js").read_text(encoding="utf-8")
        self.assertIn(
            "api(`/api/workflows?team=${encodeURIComponent(board.team.id)}`)",
            js,
        )
        self.assertNotIn(
            "api(`/api/workflows?team=${encodeURIComponent(team.id)}`)",
            js,
        )

    def test_project_picker_uses_full_project_list(self):
        js = (ROOT / "portal" / "index.js").read_text(encoding="utf-8")
        self.assertIn('agentportApi("/api/projects", {cache: "no-store"}', js)
        self.assertIn("data.projects = projectsData.projects", js)


if __name__ == "__main__":
    unittest.main()
