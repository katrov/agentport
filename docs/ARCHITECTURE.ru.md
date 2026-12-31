# Архитектура agentport

[English](ARCHITECTURE.md) · **Русский**

Схема и общая картина — в [README](../README.ru.md#архитектура); здесь — слои снизу вверх.

1. **Host-адаптер** — `scripts/lib/platform.sh`: Linux, WSL и macOS (Docker Desktop),
   CA, hosts, sudo, открытие URL.
2. **Docker/Compose** — `compose.yaml`:
   - вход: `caddy`, `auth-proxy`, `authelia`, `cli-proxy`;
   - агентский под: якорь `agent-net`, `shell`, `dsh`, `hermes`, `code`, `browser`,
     `browser-cdp`;
   - приложения: `files`, `desktop`;
   - управление: `power`, `docker-proxy`, `git-auth-helper`;
   - секреты: `connector-broker`, `figma-developer-mcp`.

   Профили: `gui` (desktop, browser, browser-cdp), `hermes`, `connectors`. Тома: `agenthome`,
   `workspace`, `codehome`, `tmuxrun`, `sshkeys`, `desktop_home`, `browserhome`,
   `figma_images`, `caddy_data`, `caddy_config`, `authelia_data`, `auditlog`; старые
   `dshhome`/`hermeshome` остаются для миграции.
3. **Вход и сети** — Caddy (443) → auth-proxy → Authelia (2FA) → `forward_auth`.
   `net_edge` (caddy, cli-proxy, agent-net, git-auth-helper), `net_front` (caddy, files,
   desktop), internal-сети `net_auth` (caddy, auth-proxy, authelia), `net_power` (caddy,
   power, docker-proxy, git-auth-helper), `net_secrets` (agent-net, connector-broker),
   `net_mcp` (connector-broker, figma-developer-mcp) и `net_upstream` для выхода брокера
   к внешним API.
4. **Агентский под** — `shell`, `dsh`, `hermes` и `code` используют один образ
   (`shell`/`shell-hermes`), один `agenthome` и подключены к `agent-net` через
   `network_mode`: общий network namespace и `localhost`, общий PID namespace и сокет
   tmux (`tmuxrun`). Браузер и CDP-мост входят в сеть пода, но имеют отдельные файловые
   системы; CDP доступен агентам на `127.0.0.1:9222`.
5. **Терминал** — ttyd запускает `agent-launcher` (белый список инструментов), который
   подключает клиента к tmux-сессии. `cli-proxy` (nginx) отдаёт клиент Shell на
   ghostty-web (`static/ghostty/`) и подмешивает в ttyd-клиент агентов
   `static/terminal.js|css`; общая логика обоих клиентов — в `static/shared/`
   (`term-core.js`, `clipboard.js`).
6. **Портал** — `/` (workspace: сайдбар и панели) и страницы управления
   (`portal/*.html`, список — в [README](../README.ru.md#страницы)); общие `app.css`,
   `theme.js`, `i18n.js`/`i18n-en.js`, `ui.js`. Живые обновления идут по SSE
   (`/api/power/events`, `/api/sessions/events`).
7. **API** — в `shell`: `sessions/api.py` (8092: сессии, буфер, Web Push, `/api/agent/*`,
   оркестрация), `git/api.py` (8094), `projects/api.py` (8095); в `power`:
   `power/api.py` (8093: сервисы, логи, env, бэкапы, обновление, секреты и подключения);
   `connectors/broker.py` (8096). Проверки Origin/CSRF и запись аудита —
   общие, в `shared/agentport_http.py`; rate limit — в каждом API.
8. **Оркестрация** — `sessions/orchestrator.py` хранит команды, задачи, зависимости,
   изолированные worktree и очередь интеграции в SQLite; `sessions/team_runtime.py`
   назначает worker'ов, повторяет потерянные попытки и публикует события запуска.
9. **Агентский интерфейс** — CLI `agentport` и автоматически устанавливаемый skill:
   открыть общий браузер, уведомить пользователя, управлять панелями и чужими сессиями.
10. **Данные** — `workspace` (файлы и проекты в `/workspace/projects/<slug>`), `agenthome`
    (SSH, логины и конфиги CLI/DSH/Hermes, tmux-resurrect), `codehome` (настройки VS Code).

## Кроссплатформенность

- Linux — основная платформа; WSL2 идёт по Linux-пути с Docker Desktop.
- macOS — Docker Desktop: CA ставится в Keychain, hosts и URL — через адаптеры.
  GUI-образ `desktop` — только x86_64 Linux; на macOS используй VS Code в браузере
  (`code.DOMAIN`) или нативный VS Code через Remote SSH.

## Отказоустойчивость

- `restart: unless-stopped`, healthchecks, `make doctor`.
- Обновление защищает живые tmux-сессии (`FORCE=1` — пересоздать принудительно);
  `scripts/pod-sync.sh` переподключает под к пересозданному якорю.
- `update.sh` делает резервную копию и откатывается при неудачном health-check; helper
  `scripts/update-health.sh` не входит в compose и переживает пересоздание пода.
- Сессии восстанавливаются tmux-resurrect/continuum и resume-командами агентов.
- Панель workspace показывает заглушку, пока сервис перезапускается, и пересоздаёт
  iframe, когда backend готов. При короткой потере API/SSE заглушка лишь перекрывает
  загруженный iframe; ошибка SSE подтверждается пробой API, прежде чем workspace станет
  offline. Последняя папка VS Code читается из его IndexedDB через same-origin мост на
  code-хосте и восстанавливается через `?folder=`.
- Клиент Shell переподключается сам с растущими паузами (до 10 минут), а после
  пробуждения устройства или возврата сети начинает заново.
