# Security

[English](SECURITY.md) · **Русский**

## Контейнеры и Docker

- **Docker socket** смонтирован только в `docker-proxy` (`tecnativa/docker-socket-proxy`).
  `power` ходит в Docker по TCP через прокси; raw `docker.sock` в power и в
  агентских контейнерах отсутствует.
- **power**: `no-new-privileges`, `cap_drop: ALL`, API закрыт Authelia и находится
  только в internal-сети `net_power`. Allowlist прокси: `CONTAINERS`, `POST`,
  `IMAGES`, `NETWORKS`, `VOLUMES`, `INFO`, `VERSION`, а также `BUILD`/`SYSTEM`
  для оценки и очистки build cache и `/system/df` на странице Docker; `EXEC`,
  `SWARM`, `EVENTS`, `AUTH`, `SECRETS`, `CONFIG`, `NODES`, `SERVICES`, `TASKS`,
  `PLUGINS` выключены.
- **Остаточный риск power**: env apply и `backup.sh` требуют создавать контейнеры,
  поэтому `POST`, `CONTAINERS`, `BUILD` и `SYSTEM` включены. При RCE в power
  можно использовать разрешённые Docker-операции (включая создание контейнеров
  и очистку образов/build cache/томов). Это осознанный
  компромисс ради сценариев обновления env/бэкапов; полная изоляция требует
  отдельного ограниченного helper'а. Не выставляй API power наружу иначе как
  через Caddy+Authelia.
- **Обновление по кнопке**: `POST /api/power/update` создаёт одноразовый
  helper-контейнер из образа `power` с каталогом репозитория (rw) и
  `/var/run/docker.sock`, чтобы выполнить `backup.sh`, `git pull`, `update.sh`
  и health-check (при ошибке — откат кода/конфигов/образов); без этого power не
  может пересоздать сам себя. Helper живёт вне compose, удаляется автоматически
  и доступен только через API power с CSRF/Origin. Это расширяет
  поверхность атаки power до root-equivalent на хосте; включай только если
  принимаешь риск (см. README → «Обновление по кнопке»).
- **Маунты power**: корень репозитория смонтирован rw (нужен для атомарной записи
  `.env`/`.env.global`), но код, скрипты, конфиги-шаблоны и документация
  перекрыты read-only маунтами (`scripts/`, `sessions/`, `git/`, `projects/`,
  `power/`, `compose.yaml`, `entrypoint.sh`, `backup.sh`, `Caddyfile`,
  `Dockerfile` и т.д.). Запись остаётся для `.env`, `.env.global`,
  `.env-apply.log`, `tools.conf`, `authelia/`, `portal/` и `backups/`.
- **caddy**: `cap_drop: ALL` + `NET_BIND_SERVICE`, `no-new-privileges`.
- **shell**: без Docker socket; агенты — в tmux-сессиях;
  `?arg` ограничен белым списком (`agent-launcher`). `no-new-privileges` включён.
- **Агентский под**: shell, DSH, Hermes и VS Code работают от root в одном
  образе и делят `agenthome`, network namespace, PID namespace и tmux. Это одна
  доверительная зона: агент одного инструмента может видеть и завершать
  процессы другого, читать общие логины и ходить на localhost-порты остальных.
  VS Code больше не non-root и не имеет `cap_drop` — ему нужен общий HOME и
  доступ к workspace; его данные лежат в `codehome`, но терминал работает от root.
- **no-new-privileges** включён также для `auth-proxy`, `desktop`, `browser`,
  `hermes`, `dsh`, `code`, `browser-cdp`, `cli-proxy`, `authelia`, `agent-net`,
  `files`, `power`, `figma-developer-mcp`, `git-auth-helper` и
  `connector-broker`.
- **Секреты**: `.env` в `.gitignore` и с правами `600` (install/migrate/env apply);
  env-редактор маскирует поля; Authorization Key GigaChat — password-поле;
  `tools.conf` локальный и игнорируется.
- **Глобальные env-переменные**: `.env.global` с правами `600`, в `.gitignore`
  и бэкапах; подключаются через `env_file` к контейнерам приложений и CLI,
  значения видны в `docker inspect`.
- **Секреты и подключения**: отдельный слой `/secrets.html` и брокер
  `connector-broker` (профиль `connectors`). Значения лежат в `secrets/`
  (каталог `700`, файлы `600`, в git и образ не входят; в бэкапе — как файлы,
  аналогично `.env`), монтируются в брокер и доверенный сервис
  `figma-developer-mcp`. Этот сервис читает только свой `FIGMA_API_KEY` под
  root, а MCP-процесс запускает под `nobody`, поэтому остальные секреты ему
  недоступны. Агенты получают URL и capability-токен, а брокер подставляет
  секрет в запрос к upstream. Входящие запросы к `/c/<id>/...` требуют токен,
  клиентские `Authorization`/`x-api-key` заменяются, редиректы upstream
  отклоняются. Управляемый внутренний коннектор `figma-developer-mcp` явно
  публичный (сам сервис доступен только брокеру, маршрут не выходит за
  внутренние сети пода), чтобы глобальным MCP-конфигам не требовался
  broker-токен. Глобальные переменные при этом не меняются.
- **Вход в Git по секрету**: на `/git.html` для `gh`/`glab` можно выбрать
  скрытый токен из `secrets/`. `power` читает выбранный секрет и передаёт
  только этот токен доверенному `git-auth-helper` по внутренней сети
  `net_power`; helper не монтирует `secrets/` и не имеет endpoint'ов чтения
  секретов. В `net_edge` он подключён только ради того же выхода в сеть/VPN
  DNS, что и агенты, чтобы работали приватные GitLab-хосты. Он выполняет вход
  `gh`/`glab` в общем home агентов и при ошибке проверки восстанавливает
  прежний конфиг CLI. Значение токена не возвращается в браузер и не пишется
  в логи; как и при обычном входе, оно сохраняется в конфиге `gh`/`glab` в
  общем home (доступном агентам).
- **CA**: локальный Caddy CA ставится в system/NSS/Keychain/Root store; `caddy-root.crt`
  в `.gitignore`.
- **Заголовки**: HSTS, nosniff, Referrer-Policy, Permissions-Policy; для CLI/DSH
  `X-Frame-Options`/CSP снимаются ради iframe. В Caddy `Remote-User`,
  `Remote-Groups`, `Remote-Name`, `Remote-Email` удаляются из входящего запроса
  до `forward_auth`, затем Caddy копирует их из ответа Authelia.
- **Буфер обмена в терминале**: запись по OSC 52 (копирование из tmux и агентов)
  разрешена; чтение буфера программой (`ESC ] 52 ; c ; ?`) требует подтверждения
  пользователя — и в Shell, и в ttyd-клиенте агентов. Иначе любой вывод в
  терминале (`cat` файла, удалённый сервер по ssh) мог бы молча получить буфер.
- **SSH**: ключ хранится в volume `agenthome` и раздаётся root-контейнерам
  (`shell`, `dsh`, `hermes`, VS Code). GUI и браузер работают от uid 1000 и
  читают копию из общего volume `sshkeys`; `ssh/authorized_keys` не коммитится.
- **API-лимиты**: тела запросов ограничены на Caddy (1GB); JSON агентского API —
  64 КБ; env apply пишет `600`.
- **Бэкапы**: `umask 077`, каталоги 700, архивы 600; `.env` внутри config-архива.
  Шифрование доступно в CLI при заданном `BACKUP_PASSPHRASE`; UI-бэкап запускает
  `backup.sh` без шифрования (осознанно). Каталог `backups/` содержит секреты.
  `backup.sh` пишет `SHA256SUMS`, `restore.sh` проверяет суммы до восстановления.

## Supply chain и CI

- Версии CLI-агентов (`@anthropic-ai/claude-code`, `@openai/codex`,
  `@qwen-code/qwen-code`, `@deepseek-ai/dsh`, `@moonshot-ai/kimi-code`,
  `opencode-ai`) и `web-push` закреплены; `ttyd` проверяется по SHA256;
  Grok Build ставится официальным unified-installer'ом закреплённой версии
  (установщик сам проверяет SHA256); tmux-плагины — по тегам. Обновление —
  отдельным PR, а не случайным `latest`.
- Базовые образы и upstream-образы закреплены digest'ами; Dependabot ведёт
  `github-actions`, `pip` (`requirements-ci.txt`), `npm` (`tests/e2e`),
  `docker` (Dockerfile'ы) и `docker-compose` (`compose.yaml`).
- `tests/e2e` использует `package-lock.json` и `npm ci`; CI-инструменты
  (`ruff`, `mypy`, `coverage`, `actionlint`, `hadolint`, `gitleaks`) закреплены
  по версиям.
- CI: ruff, mypy, coverage-гейт, тесты, shellcheck, actionlint, hadolint, compose
  config, Dockerfile check, secret-scan gitleaks; security workflow запускает Trivy для репозитория,
  upstream-образов и собранных образов с отправкой SARIF в GitHub Security.
- Остаточное: openvscode-server, ble.sh и glab скачиваются по закреплённой
  версии, но без checksum; Devin и Antigravity ставятся upstream-установщиками
  latest. Эти артефакты стоит проверять при обновлении образа и по возможности
  перевести на checksum/фиксированные версии.

## Сеть и изоляция

- `net_edge` — caddy + cli-proxy + якорь `agent-net` + git-auth-helper;
  `net_front` — caddy + files/desktop; `net_auth` (internal) — caddy + auth-proxy +
  authelia; `net_power` (internal) — caddy + power + docker-proxy + git-auth-helper.
  Агенты не видят Authelia/files/desktop/power напрямую.
- Секреты: `net_secrets` (internal) — якорь `agent-net` + connector-broker;
  `net_mcp` (internal) — connector-broker + figma-developer-mcp; `net_upstream` —
  выход брокера и Figma MCP к внешним API. Агенты достают только брокер.
- **Общий localhost**: shell, DSH, Hermes, VS Code, браузер и CDP-мост
  подключаются к `agent-net` через `network_mode`. Это даёт им один localhost
  (dev-серверы видны браузеру и всем агентам), но и означает, что процессы
  пода видят порты друг друга, а веб-страницы в браузере могут обращаться к
  внутренним портам DSH/Hermes/VS Code и dev-серверов без Authelia. Не
  размещай в поде сервисы, которые нельзя показывать браузеру.
- CDP браузера: Chromium слушает `127.0.0.1:9222` в общем network namespace;
  агенты и VS Code ходят туда напрямую. nginx-мост `browser-cdp` публикует
  `:9223` в том же namespace для desktop/Caddy и переписывает Host/WebSocket.
  Порты не публикуются на хост, но собственной аутентификации у CDP нет.
- VS Code работает root + без токена входа (доступ даёт Authelia/Caddy) и в
  общем namespace пода; `no-new-privileges` сохранён, `cap_drop` снят, чтобы
  root мог писать в `codehome` и общий HOME.
- `authelia`/`files` — `no-new-privileges` (files ещё `cap_drop: ALL`); caddy
  ждёт `service_healthy` для authelia/auth-proxy/shell.

## Проекты

- `projects/api.py` (shell, порт 8095, `/api/projects`) — список/создание/клон/удаление.
- Клон использует git-креды shell (SSH/`gh`/`glab`); URL только `git@`/`https://`/`ssh://`.
- slug — `[a-z0-9.-]`, до 40 символов; путь не выходит за `/workspace/projects`.
- Удаление проекта необратимо (каталог целиком); кнопка с подтверждением.
- Любая папка в `/workspace/projects` считается проектом.

## CSRF, аудит, cookies

- Мутирующие API (`/api/power`, `/api/env`, `/api/agent`, `/api/git`, `/api/projects`, `/api/sessions`)
  требуют `X-Agentport: 1`; без него — 403. Кросс-сайтовый form/script такой
  заголовок не поставит. При наличии `Origin` API проверяет same-origin и
  `Sec-Fetch-Site`.
- Уведомления, UI-команды, URL и страницы агентского API проверяются по длине
  и формату; `agentport open` принимает только http(s), `agentport upload`
  пишет в `/workspace`. UI-команды работают только при уже открытом workspace.
- Аудит: `power`/`git`/`projects`/`sessions` пишут `user=… action=…` в
  `/var/log/agentport/audit.log` (пользователь — `Remote-User` от Caddy);
  общий писатель — `shared/agentport_http.py`. Файл лежит в named volume
  `auditlog` (смонтирован в power и shell) и переживает пересоздание
  контейнеров; для долговременного хранения его стоит забирать наружу.
- Authelia cookie: `same_site: lax`; сессия 1h, inactivity 5m — в
  `authelia/configuration.yml.tpl`.

## Лимиты

- Rate limit: 60 запросов/мин (`power`, `git`, `projects`), 300/мин (`sessions`),
  ключ — `Remote-User` или IP; превышение — 429.
- HTTP-таймаут обработчика — 15s (медленные клиенты не держат потоки).
- Таймауты операций: Docker 30s, git clone 600s, tmux 15s.
