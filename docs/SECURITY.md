# Security

- **Docker socket**: доступен только `power` (API `/api/power`, `/api/env`).
  power получает `no-new-privileges` и `cap_drop: ALL`; API закрыт Authelia.
- **caddy**: `cap_drop: ALL` + `NET_BIND_SERVICE`, `no-new-privileges`.
- **shell**: без Docker socket; агенты — в непривилегированных tmux-сессиях;
  `?arg` ограничен белым списком (`agent-launcher`).
- **Секреты**: `.env` в `.gitignore` и с правами `600` (install/migrate/env apply); env-редактор маскирует поля; Authorization
  Key GigaChat — password-поле; `tools.conf` локальный и игнорируется.
- **Глобальные env-переменные**: `.env.global` с правами `600`, в `.gitignore`
  и бэкапах; подключаются через `env_file` к контейнерам приложений и CLI,
  значения видны в `docker inspect`.
- **CA**: локальный Caddy CA ставится в system/NSS/Keychain/Root store; `caddy-root.crt`
  в `.gitignore`.
- **Заголовки**: HSTS, nosniff, Referrer-Policy, Permissions-Policy; для CLI/DSH
  `X-Frame-Options`/CSP снимаются ради iframe.
- **SSH**: ключ хранится в volume `agenthome` и раздаётся всем агентским
  контейнерам и приложениям (`shell`, `dsh`, `hermes`, VS Code, GUI, браузер)
  через общий volume `sshkeys`; `ssh/authorized_keys` не коммитится.
- **API-лимиты**: тела запросов ограничены на Caddy (25MB); env apply пишет `600`.
- **Бэкапы**: `umask 077`, каталоги 700, архивы 600; `.env` внутри config-архива.
- **Обновления**: `pre-commit`, dependabot, CI (ruff/shellcheck/hadolint/compose).

## Сеть и изоляция

- `net_edge` — caddy + shell; `net_front` — caddy + files/code/hermes/dsh/desktop/browser;
  `net_auth` (internal) — caddy + auth-proxy + authelia; `net_power` (internal) —
  caddy + power. Агенты в shell не видят Authelia/files/code напрямую.
- CDP браузера: Chromium слушает `127.0.0.1:9222` только внутри контейнера
  `browser`; nginx-мост `browser-cdp` (тот же network namespace) публикует его
  как `browser:9223` в `net_front` и переписывает Host/WebSocket URL. Для
  `shell` Caddy слушает внутренний `:9223` и проксирует только CDP. Порты не
  публикуются на хост, но собственной аутентификации у CDP нет — управлять
  браузером может любой процесс в агентских контейнерах.
- `power` не монтирует весь репозиторий: только `compose.yaml`, `.env`, `scripts/`,
  `authelia/`, `portal/` (ro) и `portal/hosts.js` (rw); плюс лимиты и healthcheck.
- `code` остаётся root + без токена (нужен доступ к workspace), но изолирован
  сетью и получил `no-new-privileges`/`cap_drop: ALL`; следующий шаг — единая
  UID/GID-политика workspace.
- `authelia`/`files` — `no-new-privileges` (files ещё `cap_drop: ALL`); caddy
  ждёт `service_healthy` для authelia/auth-proxy/shell.

## Проекты

- `projects/api.py` (shell, порт 8095, `/api/projects`) — список/создание/клон/удаление.
- Клон использует git-креды shell (SSH/`gh`/`glab`); URL только `git@`/`https://`/`ssh://`.
- slug — `[a-z0-9.-]`, до 40 символов; путь не выходит за `/workspace/projects`.
- Удаление проекта необратимо (каталог целиком); кнопка с подтверждением.
- Любая папка в `/workspace/projects` считается проектом.

## CSRF, аудит, cookies

- Мутирующие API (`/api/power`, `/api/env`, `/api/git`, `/api/projects`, `/api/sessions`)
  требуют заголовок `X-Agentport: 1`; без него — 403. Кросс-сайтовый form/script
  такой заголовок не поставит.
- Аудит: `power`/`git`/`projects`/`sessions` пишут `user=… action=…` в
  `/var/log/agentport-audit.log` (пользователь — `Remote-User` от Caddy).
- Authelia cookie: `same_site: lax`; сессия 1h, inactivity 5m — в
  `authelia/configuration.yml.tpl`.

## Лимиты

- Rate limit: 60 запросов/мин (`power`, `git`, `projects`), 300/мин (`sessions`),
  ключ — `Remote-User` или IP; превышение — 429.
- HTTP-таймаут обработчика — 15s (медленные клиенты не держат потоки).
- Таймауты операций: Docker 30s, git clone 600s, tmux 15s.
