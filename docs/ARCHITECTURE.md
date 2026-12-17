# Архитектура agentport

Слои (снизу вверх):

1. **Host-адаптер** — `scripts/lib/platform.sh`: Linux/WSL/macOS
   (Docker Desktop), CA, hosts, sudo, open.
2. **Docker/Compose** — `compose.yaml`: caddy, auth-proxy, cli-proxy, authelia,
   shell, power, dsh, files, hermes, desktop, browser, browser-cdp; volume'ы `agenthome`,
   `workspace`, `caddy_data`, `dshhome`, `hermeshome`, `desktop_home`,
   `browserhome`.
3. **Вход** — Caddy (443) → auth-proxy → Authelia (2FA) → forward_auth.
   Сети: `net_edge` (caddy+shell+cli-proxy), `net_front` (caddy+files/code/hermes/dsh/desktop/browser,
   `browser-cdp` делит network namespace с `browser`),
   `net_auth` (internal), `net_power` (internal).
4. **Shell** — cli-proxy → ttyd → agent-launcher → tmux (claude/codex/...); API `/api/sessions`.
   cli-proxy вставляет в страницу ttyd скрипт, который отключает системное
   контекстное меню браузера в терминале.
   ttyd `?arg=<tool>&arg=<session>&arg=<project>`; tmux-сессии `<tool>`/`<tool>-N`;
   sessions API валидирует имена и проекты, умеет start/kill/send по каждой.
   Проект — каталог `/workspace/projects/<slug>`; агент стартует в нём и читает
   `AGENTS.md`/`CLAUDE.md`; `@project` — метаданные tmux-сессии.
5. **Портал** — `/` workspace (sidebar + панели), `/controls.html`, `/env.html`,
   `/status.html`, `/2fa.html`, `/clipboard.html`, `/git.html`; общий `app.css`.
6. **Агенты** — CLI в shell, GUI (desktop/XFCE), отдельный браузер (Selkies + CDP
   через внутренний мост `browser-cdp`), DSH, Hermes, code-server.
7. **Проекты** — `/workspace/projects/<slug>`, API `projects/api.py`
   (порт 8095, `/api/projects`), страница `/projects.html`.
8. **Данные** — workspace (файлы), agenthome (SSH, сессии, tmux-resurrect).

## Кроссплатформенность

- Linux — первый класс.
- WSL2 — Linux-путь, Docker Desktop.
- macOS — Docker Desktop; CA в Keychain, hosts и URL через адаптеры.
  Linux-десктоп остаётся Linux-only; на macOS — нативные VS Code + SSH или
  `code-server`.

## Fail-safe

- `restart: unless-stopped`, healthchecks, `make doctor`.
- Портал: `302`/`200` smoke, ttyd `Connection closed` вместо голого shell.
- Обновление защищает живые tmux-сессии (`FORCE=1` для пересоздания).
