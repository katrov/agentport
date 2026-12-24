# Архитектура agentport

[English](ARCHITECTURE.md) · **Русский**

Слои (снизу вверх):

1. **Host-адаптер** — `scripts/lib/platform.sh`: Linux/WSL/macOS
   (Docker Desktop), CA, hosts, sudo, open.
2. **Docker/Compose** — `compose.yaml`: caddy, auth-proxy, cli-proxy, authelia,
   docker-proxy, shell, power, dsh, files, hermes, desktop, browser, browser-cdp и якорь
   сети `agent-net`; volume'ы `agenthome`, `workspace`, `caddy_data`,
   `desktop_home`, `browserhome`, `codehome` (старые `dshhome`/`hermeshome`
   остаются для миграции), `tmuxrun`, `auditlog` (общий журнал действий
   power/git/projects/sessions).
3. **Вход** — Caddy (443) → auth-proxy → Authelia (2FA) → forward_auth.
   Сети: `net_edge` (caddy+cli-proxy+agent-net), `net_front` (caddy+files/desktop),
   `net_auth` (internal), `net_power` (internal). Агентские контейнеры
   подключаются к `agent-net` через `network_mode`, поэтому у них один
   network namespace и один `localhost`.
4. **Агентский под** — shell/ttyd/tmux, DSH, Hermes и VS Code используют один
   образ `shell`/`shell-hermes` и один `agenthome`; shell/dsh/hermes/code
   дополнительно делят PID namespace и сокет tmux (`tmuxrun`). Сервер,
   запущенный на `localhost:<порт>` в любом инструменте, доступен остальным и
   браузеру. Браузер и CDP-мост входят в сеть пода, но имеют отдельные
   файловые системы; CDP агентам доступен на `127.0.0.1:9222`.
5. **Портал** — `/` workspace (sidebar + панели), `/controls.html`, `/projects.html`,
   `/team.html`, `/tasks.html`, `/env.html`, `/status.html`, `/2fa.html`,
   `/clipboard.html`, `/git.html`, `/sessions.html`, `/logs.html`,
   `/diagnostics.html`, `/backups.html`, `/services.html`, `/notifications.html`,
   `/network.html`, `/docker.html`, `/update.html`, `/interface.html`, `/ops.html`;
   общий `app.css`, `theme.js`, `i18n.js`/`i18n-en.js`, `ui.js` (включая
   кастомные select'ы). Живые обновления — SSE (`/api/power/events`,
   `/api/sessions/events`), обслуживание идёт через `power` API
   (`/api/power/*`), сессии и Web Push — через `shell` API
   (`/api/sessions/*`, `/api/push/*`). Общие проверки Origin/CSRF и запись
   аудита вынесены в `shared/agentport_http.py`.
   `shell` API также отдаёт `/api/agent/*` (`open`, `notify`, `ui`,
   `capabilities`); агенты пользуются CLI `agentport` и автоматически
   установленным skill `agentport`, чтобы открыть общий браузер, уведомить
   пользователя и управлять панелями/страницами проектов. Страницы команды и
   задач используют API orchestration (`/api/teams`, `/api/tasks`,
   `/api/integration/queue`).
6. **Оркестрация** — `sessions/orchestrator.py` хранит команды, задачи,
   зависимости, изолированные worktree и очередь интеграции в SQLite;
   `sessions/team_runtime.py` назначает worker'ов, повторяет потерянные попытки
   и публикует события запуска.
7. **Агенты** — CLI в shell, GUI (desktop/XFCE), отдельный браузер (Selkies +
   CDP), DSH, Hermes, VS Code.
8. **Проекты** — `/workspace/projects/<slug>`, API `projects/api.py`
   (порт 8095, `/api/projects`), страница `/projects.html`.
9. **Данные** — workspace (файлы), agenthome (SSH, сессии, tmux-resurrect,
   конфиги CLI/DSH/Hermes), codehome (настройки VS Code).

## Кроссплатформенность

- Linux — первый класс.
- WSL2 — Linux-путь, Docker Desktop.
- macOS — Docker Desktop; CA в Keychain, hosts и URL через адаптеры.
  Linux-десктоп остаётся Linux-only; на macOS — нативные VS Code + SSH или
  `code-server`.

## Fail-safe

- `restart: unless-stopped`, healthchecks, `make doctor`.
- Портал: `302`/`200` smoke, ttyd `Connection closed` вместо голого shell.
- Обновление защищает живые tmux-сессии (`FORCE=1` для пересоздания);
  `scripts/pod-sync.sh` переподключает под к пересозданному якорю.
- `update.sh` делает резервную копию и при неудачном health-check откатывается;
  helper `scripts/update-health.sh` не входит в compose и переживает пересоздание подов.
- Панели workspace показывают заглушку загрузки, пока shell/сервис перезапускается,
  и пересоздают iframe, когда backend готов. При кратковременной потере API/SSE
  заглушка лишь перекрывает сохранённый iframe (состояние VS Code переживает
  переключение вкладки браузера); ошибка SSE подтверждается пробой API, прежде чем
  workspace станет offline. Последняя открытая папка VS Code читается из его
  browser IndexedDB через same-origin bridge на code-хосте, поэтому при
  пересоздании iframe восстанавливается `?folder=`. В шапке workspace — точка
  состояния связи; уведомления об обновлении/оффлайне
  находятся за иконкой внизу сайдбара (открывают попап). Версия/commit — в
  «Управлении»; страницы управления сохраняют постоянные состояния загрузки/ошибки.
