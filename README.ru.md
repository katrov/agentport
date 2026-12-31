# agentport

**English** · [Русский](README.ru.md)

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![checks](https://github.com/katrov/agentport/actions/workflows/checks.yml/badge.svg)](https://github.com/katrov/agentport/actions/workflows/checks.yml)
[![images](https://github.com/katrov/agentport/actions/workflows/images.yml/badge.svg)](https://github.com/katrov/agentport/actions/workflows/images.yml)
[![release](https://img.shields.io/github/v/release/katrov/agentport)](https://github.com/katrov/agentport/releases)
[![landing](https://img.shields.io/badge/landing-katrov.github.io%2Fagentport-93c84f)](https://katrov.github.io/agentport/)

Self-hosted браузерное рабочее место для AI-агентов: один домен, вход с 2FA (TOTP),
портал инструментов, терминалы с root внутри контейнера, GUI-приложения и веб-интерфейсы агентов.

![Портал agentport: workspace, страница «Управление» и терминал Claude Code](docs/screenshots/workspace-management.webp)

## Что умеет

- **Улучшенный shell** — ble.sh (подсветка/автодополнение), общая история на 100k, fzf (Ctrl-R история, Ctrl-T файлы, Alt-C cd), zoxide (`z`/`zi`), direnv, bat, bash-completion, git-prompt, удобные алиасы; tmux 3.8 с большим scrollback, синхронизированным выводом (без мерцания TUI) и тёмной темой ttyd, shell integration (OSC 133) и переходы между prompt'ами (prefix P/N, Ctrl+Shift+↑/↓).
- **Shell на Ghostty** — основной инструмент «Shell» работает на ghostty-web (WASM-ядро Ghostty) поверх того же tmux/ttyd; у него есть сессии, проекты и несколько экземпляров, как у остальных CLI-инструментов. Поддерживает ввод/вывод, resize, автопереподключение с нарастающей паузой, шрифт/тему, OSC 52, выделение/копирование, контекстное меню по правой кнопке или удержанию пальца (копировать/вставить/выделить всё/правый клик в программу), прокрутку истории пальцем, mouse reporting (X10/1000/1002/1003, SGR 1006), bracketed paste, focus events, ответы на DSR/DA и открытие localhost/внутренних ссылок в общем Chromium AgentPort. Shell integration (OSC 133): статус/длительность последней команды, уведомления о завершении в фоне команд от 10 секунд с переходом в нужную сессию, звонок терминала и переходы между prompt'ами в tmux (prefix P/N, Ctrl+Shift+↑/↓); ZMODEM/sixel пока не перенесены. Остальные CLI-агенты пока используют ttyd-клиент.
- **CLI-агенты в браузере** — Claude Code, Codex, Qwen, Kimi, OpenCode, oh-my-pi, Hermes, GigaChat, Grok Build, Devin, Antigravity CLI, GLM, чистый shell. Каждый живёт в своей tmux-сессии и переживает закрытие вкладки.
- **Агентский интерфейс** — CLI `agentport` и автоматически установленный skill: агент может открыть URL, снять скриншот общего Chromium, показать уведомление, открыть/переключить панель и страницу проекта, загрузить файл и управлять сессиями других агентов.
- **Общее окружение** — shell, DSH, Hermes и VS Code работают в одном образе и делят `HOME`, `/workspace`, tmux, PID namespace и `localhost`: логин в CLI, запущенный в одном инструменте, виден остальным, а dev-сервер на `localhost` открывается в браузере и доступен всем агентам.
- **GUI-приложения** — удалённый XFCE-рабочий стол (Selkies) с Chromium, по умолчанию 1280×800 и русской локалью; отдельный браузер открывается single-app сеансом Selkies без рабочего стола. Chromium в обоих режимах использует плавную прокрутку колесом.
- **Общий браузер** — отдельный Chromium без рабочего стола; агенты управляют им по CDP, а `open-url` и `xdg-open` открывают в нём ссылки.
- **Веб-интерфейсы** — DeepSeek Harness и Hermes Desktop (Hermes — опционально, `HERMES=1`), каждый за своим шлюзом входа; DSH и Hermes работают в общем окружении агентов (Hermes по умолчанию использует `/workspace`).
- **VS Code в браузере** — OpenVSCode Server на `code.DOMAIN`, установлен в тот же образ: его терминал видит все CLI-агенты, tmux-сессии, логины и `localhost`, а `/workspace` общий.
- **Редакторы на выбор** — помимо VS Code в браузере в общий терминал установлены лёгкие Neovim, Helix и Micro с базовой настройкой (git, LSP, форматирование/линтинг). Включить/отключить — `EDITORS` (список через запятую), редактор по умолчанию — `DEFAULT_EDITOR`; портал показывает только включённые, терминальные редакторы доступны и как команды `nvim`/`hx`/`micro`.
- **Файлы** — dufs поверх того же `/workspace`, что видят агенты: загрузка, скачивание, удаление; имена файлов открывают встроенный просмотр, а View/Edit — внутри панели workspace, не в новой вкладке браузера; в просмотре/редактировании есть кнопка «Закрыть» (и Esc), возвращающая к списку файлов.
- **Один вход** — Authelia с паролем и TOTP на все поддомены.
- **Портал** — workspace с сайдбаром и до 4 панелей, статусы сервисов и агентов,
  кнопки-иконки «Выключить/Включить», «Вывод» и загрузка файла в шапке панели
  (подписи — в tooltip), сортировка терминалов и приложений перетаскиванием,
  двухступенчатое сворачивание сайдбара кнопкой в шапке: до иконок, затем до
  узкой полоски с панелью инструментов при наведении; двойной клик по этой
  кнопке скрывает сайдбар сразу до максимума, а повторный двойной клик из
  скрытого состояния разворачивает его полностью; в свёрнутом сайдбаре
  запущенные сессии открываются всплывающим списком по наведению (на тач —
  по тапу); скрыть неиспользуемые инструменты можно в «Управление →
  Настройки интерфейса» (хранится в браузере); служебные действия — на
  странице «Управление». В шапке — компактная точка состояния связи, версия и commit — в «Управлении»;
  уведомления об обновлении/потере связи показываются иконкой внизу сайдбара
  только при активном уведомлении; по клику открывается попап с текстом и
  действиями, цели открываются в панели workspace, поэтому сайдбар остаётся на
  месте. Без уведомлений иконка и полоса под ней скрыты. Переключение раскладки
  1/2/3/4 не перезагружает открытые инструменты; на
  телефоне многопанельные раскладки показывают активную панель и полосу вкладок.
- **Git и SSH** — отдельный экран: выпуск SSH-ключа с копированием публичного, вход в GitHub / GitLab CLI по device-code или по скрытому токену из «Секретов и подключений».
- **Статусы агентов** — «работает / ждёт / готово» в workspace, браузерное уведомление, когда агент ждёт ответа (Claude — хуки, Codex — notify; для остальных — последняя активность).
- **Восстановление** — tmux-resurrect и tmux-continuum: автосейв каждые 5 минут, восстановление раскладки и resume-команды для claude/codex/opencode/kimi/hermes/grok/omp, кнопка «Восстановить».
- **PWA и уведомления** — установка портала на iPhone/iPad/Android и десктоп, бейдж с числом ждущих агентов (`setAppBadge`), browser-уведомления на `waiting`/`done`; Web Push (VAPID, подписка и отправка) — уведомления при закрытой вкладке.
- **Буфер обмена** — общий текст между устройствами (`/clipboard.html` + `/api/clipboard`) и OSC 52-мост в веб-терминале: копирование из `tmux` и Grok Build `/copy` попадает в буфер браузера, а чтение буфера программой требует подтверждения.
- **Переменные в UI** — `/env.html`: просмотр, создание, редактирование и удаление `.env`,
  а также произвольные глобальные переменные в `.env.global` для приложений и CLI;
  изменённые поля подсвечиваются, одна кнопка «Сохранить изменения» пишет все
  правки пакетом, а «Применить всё заново» перегенерирует конфиги и пересоздаёт сервисы.
- **Статус сервера** — диск, память, load, uptime и состояние сервисов: `/status.html` + `/api/sys` + `/api/power/status`.
- **Логи контейнеров** — `/logs.html`: выбор контейнера, поиск с подсветкой, фильтр по времени, слежение (auto-refresh), пауза и скачивание логов (`/api/power/containers`, `/api/power/logs`).
- **Обслуживание в «Управлении»** — диагностика (`/diagnostics.html`), бэкапы
  (`/backups.html`), сервисы и питание (`/services.html`), уведомления и тест
  Web Push (`/notifications.html`), сеть/сертификаты/VPN (`/network.html`),
  Docker и диск: очистка dangling/неиспользуемых образов и build cache,
  удаление выбранных неиспользуемых томов, список контейнеров проекта и удаление
  остановленных/осиротевших контейнеров (`/docker.html`), быстрые операции
  (`/ops.html`: восстановление сессий, перезапуск Caddy/shell). API — под
  `/api/power/*`; хост-проверки (CA/hosts/порты) остаются в `./scripts/doctor.sh`.
- **Глобальные npm-пакеты** — мастер установки ставит `revdeck`,
  `@alibaba-group/open-code-review`, `playwright`, `@playwright/mcp`,
  `typescript` и `tsx` (плюс любые дополнительные) глобально в образ shell —
  доступны агентам и терминалу (`npm_packages=` в `tools.conf`). Playwright и
  его MCP-сервер работают с общим браузером по CDP и не скачивают собственные
  браузеры; в образе также есть `yq` для YAML/JSON.
- **Экономия памяти** — остановка `desktop`/`browser`/`dsh`/`hermes` по расписанию и вручную.
- **Живые обновления** — статусы workspace, сервисы, бэкапы, обновление и страница статуса получают изменения по SSE (`/api/power/events?stream=...`, `/api/sessions/events`), без клиентского polling; для старых браузеров остаётся fallback.
- **Язык интерфейса** — русский/английский; переключатель в «Управлении» и «Настройках интерфейса». При первом входе используется язык браузера, затем явный выбор сохраняется и синхронизируется между вкладками и панелями.
- **Оформление и доступность** — тема «тёмная / светлая / как в системе» в «Настройках интерфейса» (распространяется и на сайдбар), быстрый переход `Ctrl+K`, закрытие модалок `Esc`, focus-trap, `focus-visible`, `prefers-reduced-motion` и адаптивные таблицы на мобильных.
- **Эксплуатация** — healthchecks, лимиты, ротация логов, бэкап/восстановление, обновление с защитой сессий.

## Платформы и архитектура

- **Linux** — основной таргет (первый класс).
- **WSL2** — Linux-путь внутри Windows, Docker Desktop.
- **macOS**: нужен **bash 4+** (`brew install bash`; системный 3.2 не подходит) —
  запускай `/opt/homebrew/bin/bash ./start.sh`. `./start.sh` сам подскажет.
- **macOS** — через Docker Desktop: контейнеры те же, host-адаптеры
  (`scripts/lib/platform.sh`) ставят CA в Keychain, правят hosts и открывают URL нативно.
- **Apple Silicon**: образы `shell`, `shell-hermes`, `power` собираются
  multi-arch (**amd64 + arm64**) и работают нативно. `desktop` — amd64,
  базовый Selkies-образ multi-arch.
- **Статус macOS: beta.** Проверено статически (адаптеры, CA/hosts, doctor,
  multi-arch, CI shellcheck); полный install/стек на реальном Mac ещё не
  прогонялся. GNU-утилиты заменены портативными обёртками в `platform.sh`.
- **GUI**: Linux-десктоп (`desktop`) остаётся Linux-only; на macOS
  используйте нативные VS Code и SSH, либо `code-server` в браузере.
- `install.sh --doctor` / `make doctor` — проверка Docker/Compose, `.env`,
  контейнеров, портов, hosts, CA.

Слои: **host-адаптер** (platform.sh) → **Docker/Compose** → **Caddy + auth-proxy +
Authelia** → **агентский под** (`agent-net`: shell/ttyd/tmux, DSH, Hermes,
VS Code, браузер) → **портал (workspace)** → **агенты**; данные — в
volume'ах (`agenthome`, `workspace`, `codehome`, `caddy_data`).

## Качество и тесты

- CI (`checks`): compose config, shell syntax/shellcheck, `py_compile`
  (`sessions`/`power`/`git`/`projects`/`shared`), **ruff**, **mypy**,
  **coverage-гейт**, **unittest**, **проверка JS** портала/страниц и service
  worker, actionlint, whitespace, hadolint для всех Dockerfile, hadolint/
  buildx; `compat` — macOS; `e2e` — на PR и push в `main` (portal/compose/
  Caddy/sessions/power/git/projects/scripts): smoke + интеграция через Caddy/Authelia
  (защита API без входа, логин, `/api/sessions`, CSRF 403/200, `/api/projects`);
  UI-smoke проверяет светлую тему, английский интерфейс/кастомные селекты и
  мобильную вёрстку workspace.
- `pre-commit`: shellcheck, ruff, проверка YAML/пробелов.
- `dependabot`: GitHub Actions, pip (`requirements-ci.txt`), npm (`tests/e2e`),
  docker и docker-compose.
- Release: `VERSION`, семвер-теги `vX.Y.Z` у образов, SBOM+provenance (buildx),
  GitHub Actions запинены по SHA (Dependabot обновляет).
- Локально: `make test` и `python3 -m unittest discover -s tests -v`.
- Доки: [архитектура](docs/ARCHITECTURE.ru.md), [security](docs/SECURITY.ru.md),
  [troubleshooting](docs/TROUBLESHOOTING.ru.md), [contributing](docs/CONTRIBUTING.ru.md);
  e2e — `tests/e2e`, CI `.github/workflows/e2e.yml`.

## Нативное ощущение

- Панель workspace имеет кнопку **↻ Перезапустить** — перезагружает iframe/агента.
- Шорткаты: `Ctrl+W` закрыть активную панель, `Ctrl+1..4` раскладка, `Ctrl+K` быстрый переход.
- tmux: `prefix /` и `prefix ?` — поиск по буферу вперёд/назад (vi-режим, `n`/`N`).
- **Несколько экземпляров CLI**: «＋» у агента создаёт новую сессию (`claude`, `claude-2`, …);
  чипы под инструментом показывают запущенные экземпляры и статус, «×» завершает;
  лимит — **5 экземпляров на инструмент** (кнопка «＋» гаснет);
  панели и раскладка сохраняются. В URL — `?arg=claude&arg=claude-2`.

- ttyd: тёмная тема, шрифт, WebGL, большая история; при выходе CLI вкладка
  показывает «Connection closed», а не голый shell.
- workspace: ресайз панелей, сохранение раскладки, поиск по выводу терминала,
  статусы, питание, загрузка файла и открытие в новой вкладке. VS Code помнит
  последнюю открытую папку: портал читает состояние браузера VS Code через bridge
  `/__agentport/` на code-хосте и передаёт `?folder=` при пересоздании iframe
  (по умолчанию — `/workspace`). Пока сервис или
  shell перезапускается, панель показывает заглушку загрузки и пересоздаёт iframe
  инструмента, когда сервис снова готов. При кратковременной потере API/SSE
  панель переходит в ожидание, но загруженный iframe сохраняется — переключение
  вкладки браузера и переподключение не перезагружают VS Code и открытый проект.

## Проекты

`workspace/projects/<slug>/` — каталог проекта. Корень `/workspace/projects`
создаётся при старте shell (entrypoint), в API и лаунчере. Агент стартует в нём (cwd),
поэтому читает правила проекта: `AGENTS.md` (универсальные), `CLAUDE.md`
(`@AGENTS.md`), `.cursor/rules`, `.codex/`. Переменные/секреты —
`.env.project` (в gitignore). При запуске экземпляра (клик по агенту или «＋»)
открывается **выбор проекта для этого экземпляра**; глобального селектора нет.
Разные Claude могут работать в разных проектах одновременно (например, #1 — my-app,
#2 — blog). URL `?arg=claude&arg=claude-2&arg=my-app`; tmux-сессия помечается
`@project`, чипы/панель показывают проект.

При старте AgentPort, если проекта `agentport` ещё нет, он автоматически
клонируется из `main` в `/workspace/projects/agentport`. Существующий проект
не изменяется и не обновляется. URL и ветку можно переопределить через
`AGENTPORT_DEFAULT_PROJECT_URL` и `AGENTPORT_DEFAULT_PROJECT_BRANCH`.

Создать проект — обычный каталог + правила:

```sh
mkdir -p /workspace/projects/my-app
cd /workspace/projects/my-app
printf '# my-app\n\nПравила: ...\n' > AGENTS.md
printf '@AGENTS.md\n' > CLAUDE.md
```

В корне `/workspace` при старте shell автоматически создаются `AGENTS.md` и
`CLAUDE.md` (`@AGENTS.md`) с общими подсказками: общая папка `/workspace`,
общий браузер (`open-url`, адрес CDP в `BROWSER_CDP_URL`), общий `localhost` и
Git/SSH. Эти файлы видят все агентские контейнеры (`shell`, `dsh`, `hermes`),
VS Code и GUI, поэтому базовые правила не нужно дублировать в каждом проекте.

### Страница «Проекты»

`/projects.html` (сайдбар → «Проекты») — список каталогов и «＋ Новый проект»:

- **Клонировать репозиторий** — URL (`git@`/`https://`/`ssh://`), slug (из имени репо;
  допускаются точка и дефис), ветка; клон полный — все ветки и история;
  credentialed-доступ — через страницу Git (SSH-ключ/gh/glab);
- **Пустой проект** — имя/slug, шаблон `AGENTS.md`/`CLAUDE.md`, опционально `git init`;
- **Загрузить с диска** — можно выбрать папку (webkitdirectory, файлы заливаются
  по одному) или `.zip` архива; содержимое распакуется в `projects/<slug>`
  (с защитой от path traversal), slug можно взять из имени папки/архива;
- папки, уже лежащие в `/workspace/projects`, появляются автоматически.

## Команды и оркестрация

Команды координируют параллельную работу агентов через изолированные worktree задач и общую очередь интеграции. Доска команды доступна на `/team.html`, общая доска задач — на `/tasks.html`.

```sh
team=$(agentport team create --slug release --projects app --goal 'Подготовить релиз' | jq -r .id)
agentport team member "$team" --name Dev --tool codex --role dev
agentport task create --team "$team" --title 'Реализовать API' --role dev --priority 1 --scopes 'app/app:src/**'
agentport team run "$team"
agentport team show "$team"
```

Планировщик учитывает зависимости, роли, приоритеты, области записи и лимит `max_parallel` команды. Каждая задача получает изолированный worktree; worker должен принять назначенную попытку, сообщать прогресс и завершить работу с итогом в `RESULT.md`. Потерянный worker повторяется автоматически до лимита `max_attempts` команды (по умолчанию 2), устаревшие попытки отклоняются. Лимит времени задаётся через `team settings --budget-seconds`; `--require-review true` требует подтверждения перед интеграцией. Запуск можно поставить на паузу и продолжить командами `team pause` и `team resume`; ожидающие слияния показываются через `agentport integration queue`. По завершении или отмене задачи освободите её worktree и ветки командой `agentport task prune <id>`; историю попыток показывает `agentport task attempts <id>`. Если слияние с интеграционной веткой даёт конфликт, задача переходит в статус `conflict`, а список конфликтующих файлов сохраняется в поле `conflicts`: верните задачу в очередь (`task reopen`), переназначьте исполнителя — в `TASK.md` будет указано смержить ветку `agentport/integration/<проект>/<репо>` в ветку задачи, разрешить конфликты и закоммитить.

## Портал и страницы

- **Workspace** — единственный режим: слева сайдбар со всеми агентами и приложениями,
  справа до **4 панелей**. Раскладка 1/2/3/4 переключается в шапке, каждая панель
  занимает свою зону; панель закрывается × (пустая тоже — раскладка схлопывается):
  для CLI-инструмента это завершает его tmux-сессию с подтверждением — так же,
  как «×» у экземпляра в сайдбаре; GUI/сервисные панели просто закрываются,
  границы ресайзятся перетаскиванием, размеры запоминаются. Сайдбар сворачивается
  до иконок; служебные действия (уведомления, PWA, буфер, статус сервера, логи
  контейнеров, переменные окружения, 2FA, Git/SSH, выход) — на странице
  «Управление». **Проекты** — отдельный пункт меню.
- **Открыть в новой вкладке** — кнопка «↗ В новой вкладке» в шапке активной панели;
  терминал/tmux продолжает работать при закрытии вкладки.
- **Управление** — отдельный пункт меню в workspace; открывает в панели `/controls.html`
  общую страницу контролов: текущий пользователь, уведомления, установка PWA,
  буфер, статус сервера, логи контейнеров, переменные окружения, 2FA, Git/SSH и
  выход. **Проекты** — отдельная страница `/projects.html`.
- **Git и SSH** (`/git.html`) — выпуск SSH-ключа с копированием публичного и вход в GitHub/GitLab CLI по device-code или по скрытому токену из «Секретов и подключений».
- **Буфер обмена** (`/clipboard.html`) — общий текст между устройствами.
- **Статус сервера** (`/status.html`) — диск, память, load, uptime и состояние сервисов.
- **Внутренние страницы** сохраняют свой URL в панели workspace: обновление страницы
  или кнопка перезапуска панели возвращает на ту же страницу, а не на «Управление».
  Выпадающие списки на страницах — кастомные, без нативных меню. Страницы управления
  сохраняют постоянное состояние загрузки/ошибки с временем последнего обновления и
  кнопкой повтора, а не только всплывающие уведомления.
- **Переменные** (`/env.html`) — просмотр и правка `.env` и глобальных переменных `.env.global` из интерфейса.
- **2FA и Google Authenticator** (`/2fa.html`) — пошаговая привязка, QR/Secret и воркэраунд для Firefox.

Портал сразу открывает workspace. Терминалы и приложения остаются живыми
в панелях — iframe скрывается, а не перезагружается.

Для встраивания Caddy снимает `X-Frame-Options` и CSP (`frame-ancestors`) с `cli`,
`gui`, `dsh`, `files`, `hermes` и `code`. Если сервис всё равно не встраивается,
используйте кнопку «В новой вкладке».

## Статусы, сессии и восстановление

Статусы агентов: `working` (работает), `waiting` (ждёт ответа) и `done` (готово).

| Статус | Кто ставит |
|---|---|
| работает | Claude Code — `UserPromptSubmit` |
| ждёт | Claude Code — `Notification` (нужен ответ/разрешение) |
| готово | Claude Code — `Stop`; Codex — `notify` по завершении хода |
| — | остальные агенты: хуков нет, видна последняя активность |

`agentport-status working|waiting|done` — маленький CLI в образе: определяет tmux-сессию и шлёт `POST /api/status`. Хуки Claude Code и `notify` Codex прописываются в `/root/.claude/settings.json` и `/root/.codex/config.toml` при старте контейнера (идемпотентно, чужие хуки сохраняются).

Портал показывает бейдж, цветную точку и статус в workspace, а также браузерное уведомление на `waiting`/`done`.

### Восстановление сессий

tmux-resurrect + tmux-continuum сохраняют раскладку и скроллбек каждые 5 минут в `agenthome`. Кнопка «Восстановить» (и авто-restore через 3 с после старта) поднимает раскладку и запускает ранее работавших агентов с resume-командами:

`claude --resume`, `codex resume`, `opencode --continue`, `kimi --continue`,
`hermes --resume`, `grok --continue`, `omp --resume`.

Отключить авто-restore: `AGENTPORT_AUTO_RESTORE=0` в окружении `shell`.

## PWA, уведомления и Web Push

Портал ставится как приложение на iPhone/iPad/Android и десктоп: `manifest.json` + service worker + кнопка 📲 (Chrome/Android — нативный диалог, iOS — «Поделиться → На экран «Домой»»).

- **Бейдж** — число ждущих агентов на иконке (`setAppBadge`) и в заголовке; на iOS — только заголовок.
- **Уведомления** — на `waiting` и `working → done`; разрешение по кнопке 🔔.
- **Web Push** — после включения уведомлений портал подписывается, а `shell` присылает push даже с закрытой вкладкой. VAPID-ключи генерируются один раз в `/root/.agentport/vapid.json`.

## Архитектура

```
                       ┌──────────── Caddy (TLS, маршрутизация) ────────────┐
интернет ── 443 ──────►│  authelia  ── forward_auth ──►  app / cli / gui     │
                       │                                 dsh / files / hermes│
                       └───────┬───────────────┬───────────────┬────────────┘
                               │               │               │
                 ┌──── agent pod (net_edge) ────┐        desktop        files
                 │ agent-net — общий netns/PID  │        XFCE +         /workspace
                 │ shell + tmux + CLI            │        Chromium
                 │ DSH / Hermes / VS Code        │
                 │ browser + browser-cdp (netns) │
                 └──────────────┬───────────────┘
                                │
                agenthome / workspace / codehome / tmuxrun
```

Authelia проверяет пользователя до того, как запрос попадёт в сервис.
Агентские контейнеры подключены к якорю `agent-net` через `network_mode`
(shell/dsh/hermes/code — ещё и к его PID namespace), поэтому у них один
`localhost`, один `HOME` и общий tmux. Браузер тоже в сети пода, но с отдельной
файловой системой. Сессии агентов живут в tmux; состояние — в volume'ах.
`power` — отдельный маленький контейнер (Docker CLI + API); `hermes` — профиль
`hermes` и вариант образа `shell-hermes`.

### Общее окружение агентов

`shell`, `dsh`, `hermes` и `code` — отдельные контейнеры одного образа
`SHELL_IMAGE`. Они подключены к якорю `agent-net` и поэтому:

- **общий `localhost`** — `network_mode: service:agent-net`. Dev-сервер,
  запущенный в shell, DSH, Hermes или терминале VS Code, доступен по
  `http://localhost:<порт>` во всех инструментах и в общем браузере;
- **общие процессы** — `pid: service:agent-net`; `ps` и `tmux ls` из любого
  инструмента видят остальные;
- **общий `HOME`** — `agenthome` смонтирован в `/root` у всех четырёх:
  логины Claude/Codex/`gh`/`glab`, история, хуки статусов и настройки
  `~/.dsh`/`~/.hermes` общие;
- **общий tmux** — volume `tmuxrun` и `TMUX_TMPDIR=/run/agentport-tmux`;
- **VS Code** — OpenVSCode Server установлен в тот же образ и работает от root
  с `HOME=/root`; его настройки/extensions лежат в `codehome`, а терминал
  наследует общее окружение и `open-url`;
- **браузер** — отдельный контейнер с отдельной файловой системой, но в том же
  network namespace (CDP на `127.0.0.1:9222`); `browser-cdp` остаётся мостом
  `:9223` для desktop/Caddy.

Старые `dshhome`/`hermeshome` один раз переносятся в `agenthome` при первом
старте новых контейнеров; исходные тома не удаляются. Если compose пересоздал
якорь `agent-net`, `scripts/pod-sync.sh` переподключает к нему остальные
контейнеры (это делают `install.sh` и `update.sh`).

Внутренние порты пода: `22` (SSH), `7681` (ttyd), `8091`/`3080` (DSH),
`8092–8095` (API портала), `9120` (Hermes), `3010` (VS Code), `9222`/`9223`
(CDP), `33100`/`33101` (Selkies). Типичные порты dev-серверов вроде `3000`,
`5173`, `8000` свободны — их можно занимать в любом инструменте.

DSH и Hermes остаются отдельными приложениями: их собственные чаты и сессии
внутри интерфейсов не объединяются. Общими становятся окружение, файлы,
логины, процессы, tmux, порты и localhost.

## Требования

- Linux x86_64 с Docker и compose v2 (`./start.sh` поставит их сам; готовые образы — из GHCR);
- домен (портал — сам `DOMAIN`, сервисы — его поддомены) и открытые 80/443 —
  для публичного режима и режима локальной сети; локальный режим `--local`
  работает без домена, TLS и входа на `http://localhost:<порт>`;
- 8 ГБ RAM (GUI), 2 vCPU, ~50 ГБ диска (образы крупные: агенты и Chromium);
- для GUI-образа `desktop` — только x86_64.


## Ресурсы

Цифры ниже — замеры на реальном стенде.

### Память

| Сервис | В простое | Под нагрузкой |
|---|---|---|
| caddy, authelia, auth-proxy, files, power | ~50 МБ суммарно | — |
| `shell` (ttyd без агентов) | ~10 МБ | +150–500 МБ на каждого CLI-агента |
| `dsh` (DeepSeek Harness) | ~220–320 МБ | — |
| `desktop` (XFCE + Selkies) | ~255 МБ | — |
| `hermes` (gateway + webapp) | ~280 МБ | — |

Ориентиры: пустой стек без GUI — ~0.4 ГБ, с GUI и DSH — ~1.5 ГБ,
с GUI и парой агентов — 3–4 ГБ. Лимиты в compose (`shell 6g`,
`desktop 5g`, `hermes 3g`, `dsh 2g`) — потолки, а не резерв.

`browser` — отдельный Selkies-контейнер; его потребление зависит от открытых
вкладок.

### Диск

| Что | Размер |
|---|---|
| Образ `shell` (все агенты + OpenVSCode Server, без Hermes, с GigaChat) | ~10.5 ГБ |
| Образ `shell-hermes` (с Hermes и GigaChat) | ~13.1 ГБ |
| Образ `desktop` (минимальный XFCE + Chromium) | ~2–3 ГБ |
| Образ `power` и остальные | ~0.5 ГБ |
| Volume'ы (agenthome, codehome, desktop_home, browserhome; legacy dshhome/hermeshome) | ~13 ГБ |
| Docker и логи | 1–2 ГБ |
| Один бэкап (сжатый) | ~5.5 ГБ |

Бэкапы — главный пожиратель диска: при `KEEP=7` это ещё ~39 ГБ.
Для небольших серверов ставь `KEEP=3` или используй restic.

### Профили

| Профиль | CPU | RAM | Диск | Что влезает |
|---|---|---|---|---|
| **CLI-минимум** (`hermes=0`, без desktop) | 2 vCPU | 2–4 ГБ | 30 ГБ | 2–3 агента, DSH, файлы |
| **Рекомендуемый** (`hermes=0`, GUI + DSH) | 4 vCPU | 8 ГБ | 50–60 ГБ | GUI, несколько агентов |
| **Полный** (Hermes + GUI) | 4–8 vCPU | 12–16 ГБ | 70–80 ГБ | всё сразу и бэкапы |

По умолчанию `install.sh`/`update.sh` **скачивают готовые образы из GHCR** —
деплой занимает минуты и не требует build-кэша. Если собирать самому (`--build`),
добавь **+2 ГБ RAM и +15 ГБ места** на время сборки (12–27 минут; Hermes — самый
тяжёлый, GigaChat добавляет Python 3.13 через uv).

### Локальный сандбокс

Если поднимаешь копию стека локально (например, на `lvh.me` с локальным TLS),
закладывай ~17 ГБ образов без Hermes (~20 ГБ с ним) и ~13 ГБ томов. Для машины разработчика
комфортно 8–16 ГБ RAM и 40–50 ГБ свободного диска; GUI-часть всё ещё требует x86_64.

### Прочее

- **GPU** не обязателен: Selkies работает на программном рендеринге, с GPU плавнее;
- **сеть**: терминал почти ничего не ест, рабочий стол — 2–10 Мбит/с на клиента;
- **swap**: 2–4 ГБ, особенно при работе с GUI и агентами;
- **архитектура**: GUI-образ `desktop` собирается только под x86_64;
  `shell` и `power` — multi-arch.

## Подготовка хоста

На чистой Debian/Ubuntu, RHEL/Fedora или Arch:

```sh
sudo ./initial.sh              # Docker, время, swap, sysctl, firewall
sudo ./initial.sh --install    # и сразу install.sh (без GUI)
GUI=1 sudo ./initial.sh --install  # сразу с GUI
./initial.sh --dry-run         # показать, что будет сделано
```

Обычно достаточно `./start.sh` (см. «Быстрый старт»): он сам поставит Docker и
спросит ресурсы. `initial.sh` — если хочешь подготовить хост отдельно/скриптом.

Скрипт:

- ставит Docker Engine и compose из официального репозитория;
- включает автозапуск Docker;
- включает синхронизацию времени (критично для TOTP);
- создаёт swapfile 2 ГБ, если swap нет;
- поднимает inotify-лимиты для VS Code и агентов;
- добавляет `live-restore` и ротацию логов в `daemon.json`;
- открывает SSH-порт, 80 и 443 в ufw или firewalld.

SSH-конфиг скрипт не меняет. Порт SSH определяется через `sshd -T`;
при нестандартной схеме проверь правила firewall после запуска.

## Быстрый старт

```sh
git clone https://github.com/katrov/agentport.git
cd agentport
./start.sh
```

`start.sh` — **одна команда без флагов** (то же самое: `make start`). Дальше всё интерактивно:

1. **хост** — при необходимости поставит Docker/Compose, настроит sysctl, swap и firewall;
2. **ресурсы** — профиль (сбалансированный / экономный / максимум) или ручной ввод RAM и CPU для shell и рабочего стола;
3. **конфигурация** — режим доступа, домен, email, SSH-порт, TZ, администратор, GUI, набор агентов;
4. **сертификат** — для локального режима мастер спросит, установить ли локальный CA
   в браузеры этой машины (если браузер на другой — ответь «нет» и используй
   `trust-ca-client.sh`);
5. **установка** — секреты, конфиги Caddy/Authelia, скачивание готовых образов
   из GHCR с прогрессом по слоям (или `--build`), healthchecks.

`./install.sh` делает то же самое (`start.sh` — тонкая обёртка); флаги нужны только
для автоматизации. По умолчанию GUI **не** собирается, а Hermes выключен
(`HERMES=0`). Включить позже:

```sh
./install.sh --with-hermes      # Hermes CLI + Desktop
./install.sh --build            # собрать образы локально
docker compose --profile gui up -d desktop browser   # GUI (готовый образ)
```

Готовые образы: `ghcr.io/katrov/agentport/{shell,shell-hermes,power,desktop}:latest`.
Плитка «Браузер» использует готовый образ `lscr.io/linuxserver/chromium:latest`.

### Интерактивно

Мастер спрашивает всё: хост и Docker, ресурсы, режим доступа (публичный домен /
localhost / локальная сеть), домен, email, SSH-порт, часовой пояс, администратора
с паролем, GUI, набор агентов. В конце — сводка и подтверждение.

```sh
./start.sh              # полный интерактивный старт
./install.sh --dry-run  # только мастер и сводка, без установки
./install.sh --upgrade  # безопасное обновление установленного стенда
```

Повторный запуск на установленном стенде предложит обновиться или переустановить.
Отключить вопросы: `--no-wizard` (или `AGENTPORT_NONINTERACTIVE=1`).

### Неинтерактивно

```sh
DOMAIN=agentport.example.com ACME_EMAIL=me@example.com ADMIN_PASSWORD='...' ./install.sh --with-gui
DOMAIN=agentport.example.com ACME_EMAIL=me@example.com ADMIN_PASSWORD='...' ./install.sh --with-hermes --build
```

### Что проверяется до старта

- свободны ли 80/443;
- в локальном HTTP-режиме — свободны ли выбранные порты на `127.0.0.1`;
- резолвится ли `DOMAIN`;
- синхронизировано ли время (важно для TOTP);
- хватает ли RAM и диска;
- архитектура — GUI-образ desktop только x86_64 (проверяется, если включён `--with-gui`);
- включён ли Docker в автозапуск;
- активен ли ufw и открыты ли 80/443.

Для автоматических security-обновлений ОС: `ENABLE_UNATTENDED=1 ./initial.sh`.

Если порты заняты или уже есть `.env`, установка остановится.
Для обновления существующей установки используй:

```sh
./scripts/upgrade.sh
```

Он добавит новые переменные, перегенерирует конфиги и **не тронет** сессии
Authelia, 2FA и пароль администратора. `FORCE=1 ./install.sh` — только полная
переустановка с новыми секретами.

### DNS

```
A   agentport.example.com        <IP>
A   *.agentport.example.com      <IP>
```

Wildcard покрывает `cli`, `gui`, `dsh`, `files`, `hermes`, `code`, `auth`.
Можно и отдельными записями — `install.sh` печатает оба варианта.

### Вход

Сами экраны входа, привязки TOTP и ввода кода — это **Authelia**; мы не заменяем её
UI, а накладываем пиксельную тему через `auth-proxy` (`authelia/assets/custom.css`).
`/2fa.html` — отдельная страница-инструкция портала (QR/Secret/URI, Firefox), она
не выполняет вход. Если видишь «голый» Authelia — тема не применилась (см. диагностику).

1. открыть `https://DOMAIN`;
2. Authelia: логин и пароль;
3. при первом входе — **One-Time Password → Register device** (если при установке
   не выбрано `TWO_FACTOR=0`);
4. Authelia пришлёт код подтверждения; письма не отправляются (notifier
   `filesystem`) — код (8 символов) лежит в `authelia/notifications.txt`:
   `./scripts/2fa-code.sh` (или `make 2fa-code`);
5. введи код — появится QR, отсканируй в Google Authenticator / Aegis / 1Password;
6. портал.

Шаг с кодом в Authelia 4.39 обязателен — пропустить его нельзя, поэтому адрес
почты (`admin@agentport.localhost`) при filesystem-notifier — формальность:
письмо не отправляется, код сразу пишется в файл.

При установке мастер спрашивает про 2FA. Если выбрать «нет», Authelia будет
пускать по одному паролю (`TWO_FACTOR=0`) — это проще, но менее безопасно;
включить обратно можно в `/env.html` или `TWO_FACTOR=1` в `.env` + `./install.sh --upgrade`.

### Телефон недоступен

TOTP — обычный стандарт: код можно сгенерировать на компьютере, если сохранён
Secret/URI (например, в 1Password, Bitwarden или KeePassXC), без телефона:

```sh
sudo apt install oathtool
oathtool --totp -b 'BASE32_SECRET'
```

Если секрета нет, восстановись с сервера (CLI Authelia):

```sh
./scripts/2fa-recover.sh <user>            # удалить старый TOTP
./scripts/2fa-recover.sh <user> generate   # новый otpauth:// для desktop-приложения
```

После `delete` войди паролем — Authelia предложит привязать новый TOTP; добавь
его в desktop-приложение. Если CLI не сработал, временно выключи 2FA:
`TWO_FACTOR=0` в `.env` → `./scripts/migrate.sh` →
`docker compose up -d --force-recreate --no-deps authelia caddy auth-proxy`;
войди паролем, затем верни `TWO_FACTOR=1` и привяжи новый TOTP.

`/env.html` для этого не подойдёт, если ты ещё не вошёл; используй сервер/SSH.

Макеты в стиле темы; реальные экраны Authelia 4.39 совпадают по смыслу и шагам.

### Google Authenticator

- отсканируй QR в Google Authenticator;
- если QR не сканируется — выключи в диалоге переключатель **QR Code**, нажми
  **Secret** (base32) или возьми `secret=` из URI и в Google Authenticator
  выбери «Ввести ключ настройки» (Time-based);
- в диалоге введи 6-значный код из приложения;
- код подтверждения email — `make 2fa-code` (файловый notifier, письма нет).

Если в Firefox 6 ячеек кода не принимают ввод — заверши регистрацию один раз
в Chrome/Chromium: TOTP хранится на сервере, Google Authenticator потом работает
в любом браузере. Подробнее — `/2fa.html` (🔑 в шапке портала).

## Деплой на удалённый сервер

Одной командой с локальной машины:

```sh
./deploy-remote.sh root@203.0.113.10 agentport.example.com me@example.com
```

Скрипт проверяет SSH и `sudo -n`, синхронизирует код (без `.env` и
сгенерированных секретов), запускает `initial.sh --install` и печатает
URL и пароль (один раз).

Опции: `--dry-run`, `--update`, `--path`, `--skip-initial`, `--force`, `--yes`.

Требования: SSH-доступ, `sudo -n` для не-root, локальные `ssh`, `tar`, `openssl`.
Пароль передаётся через временный файл с правами 600 и удаляется после установки.

### Только на одном ПК

Если agentport нужен только на этом компьютере, без сети:

```sh
sudo ./install.sh --local                 # без GUI
sudo ./install.sh --local --with-gui      # + рабочий стол и браузер
```

Режим сам:

- выбирает свободный блок портов `localhost` (обычно `8080–8086`);
- поднимает Caddy по HTTP и публикует порты только на `127.0.0.1`;
- не запускает TLS, локальный CA, `/etc/hosts` и вход Authelia;
- поднимает остальные контейнеры стека.

После установки открой `http://localhost:8080` (порт может быть другим —
установщик печатает итоговые адреса). Порты по умолчанию:

| Сервис | Порт |
|---|---|
| портал | `8080` |
| CLI | `8081` |
| GUI | `8082` |
| DSH | `8083` |
| файлы | `8084` |
| VS Code | `8085` |
| Hermes | `8086` |

Порты можно поменять в `.env` (`APP_PORT`, `CLI_PORT`, `GUI_PORT`, `DSH_PORT`,
`FILES_PORT`, `CODE_PORT`, `HERMES_PORT`), затем выполни
`./scripts/migrate.sh` и `./update.sh`. Для ручного запуска:

```sh
COMPOSE_FILE=compose.yaml:compose.localhost.yaml docker compose up -d
```

**Важно:** локальный HTTP-режим работает без логина и 2FA. Он доступен только
с этой машины через `127.0.0.1`; не публикуй эти порты в сеть. Если нужен вход
через Authelia, используй публичный домен или режим локальной сети ниже.

GUI по умолчанию не устанавливается: без `--with-gui` рабочий стол и
отдельный браузер не собираются, и портал не показывает их инструменты. Включить:
`sudo ./install.sh --local --with-gui` или для уже установленного —
`GUI=1` в `.env`, `docker compose --profile gui up -d desktop browser` (готовый
образ; `--build` — если собираешь сам), затем `./scripts/migrate.sh`.

Проверить локальный режим: `make check-auth` (для `LOCAL_HTTP=1` проверяет
HTTP-портал) или `make doctor`.

## Remote SSH

Опциональный SSH-доступ к контейнеру `shell` — например, для VS Code Remote SSH
с ноутбука, без видеопотока и браузера.

1. Сгенерируй ключ и положи публичную часть:

   ```sh
   ssh-keygen -t ed25519 -f ~/.ssh/agentport -N ""
   mkdir -p ssh
   cp ~/.ssh/agentport.pub ssh/authorized_keys
   ```

   `ssh/authorized_keys` в `.gitignore` и в образ не попадает. В compose `ssh/`
монтируется в `/opt/ssh:ro`, а entrypoint копирует ключ в writable `~/.ssh`;
сгенерированные ключи агента живут в `agenthome`.

2. Подними shell с SSH-портом:

   ```sh
   docker compose -f compose.yaml -f compose.public.yaml -f compose.ssh.yaml up -d shell
   bash scripts/pod-sync.sh
   ```

   SSH-порт публикует якорь `agent-net` (shell делит с ним network namespace).
   Если compose пересоздал якорь, `pod-sync.sh` переподключит остальной под.

   В локальном HTTP-режиме вместо `compose.public.yaml` укажи
   `compose.localhost.yaml`.

3. Проверь вход:

   ```sh
   ssh -p 2222 root@DOMAIN
   ```

4. В VS Code: **Remote SSH** → `root@DOMAIN:2222` → открой `/workspace`
   (подойдёт и любой другой SSH-клиент).

SSH работает только по ключам, пароль отключён, root — только с ключом.
Порт 2222 лучше не публиковать в интернет без firewall/Tailscale: это
полноценный root-доступ к контейнеру.

`sshd` стартует только если `ssh/authorized_keys` не пуст.

Чтобы `update.sh` не пересоздал shell без SSH-порта, экспортируй:

```sh
export COMPOSE_FILE=compose.yaml:compose.public.yaml:compose.ssh.yaml
```

(для локального режима — `compose.localhost.yaml` вместо `compose.public.yaml`)
или запускай update с тем же `-f`. Host-ключи
лежат в volume `agenthome` и переживают пересоздание контейнера.

### С телефона

В workspace на узком экране появляется панель клавиш: **Esc, Tab, Ctrl+C,
стрелки, Enter**. Панель занимает одну строку и перетаскивается пальцем за ручку;
позиция сохраняется, двойной тап по ручке сбрасывает её вниз. Кнопка **Вывод** открывает захваченный текст терминала с
поиском и копированием, **Файл** загружает файл в `/workspace`.

Прямая вкладка `cli.DOMAIN` панель не показывает — для телефона используй
workspace-режим.

## Общий `/workspace` в GUI

Контейнеры `desktop` и `browser` монтируют тот же `workspace`, что и
CLI-агенты: файловый менеджер Selkies у браузера тоже открывает `/workspace`.
Браузер — отдельная single-app сессия Selkies по пути `/browser/` на GUI-хосте.
Он подключён к `agent-net`, поэтому видит `localhost`-серверы агентов и
доступен им через CDP.

Файлы создаются от root, поэтому shell-контейнер при старте выдаёт uid 1000
(`abc`) ACL на `/workspace` и default ACL на каталоги. Если файловая система
не поддерживает ACL, GUI-редактор сможет читать, но не писать — проверь:

```sh
getfacl /workspace
```

## Доступ из локальной сети

Если agentport стоит на домашнем компьютере и нужен доступ только с устройств
в той же Wi-Fi сети, публичный домен и Let's Encrypt не обязательны.

1. Задай локальное имя и локальный CA в `.env`:

   ```sh
   DOMAIN=agentport.lan
   CADDY_GLOBAL=local_certs
   ACME_EMAIL=admin@agentport.localhost
   ```

2. Настрой DNS, чтобы `DOMAIN` и все его поддомены указывали на LAN-IP сервера.
   В dnsmasq это одна строка:

   ```
   address=/agentport.lan/192.168.1.50
   ```

   Если роутер не умеет wildcard — добавь семь записей:
   `agentport.lan`, `cli.`, `gui.`, `dsh.`, `files.`, `hermes.`, `code.`, `auth.`.

3. Запусти установку:

   ```sh
   ./install.sh
   ```

4. Поставь локальный CA на машину с браузером — подробности в разделе
   «Сертификат (локальный CA)». На этой же машине:

   ```sh
   ./scripts/trust-local-ca.sh agentport.lan
   ```

5. Открой `https://agentport.lan` с телефона или ноутбука.

Порты 80/443 должны быть доступны из LAN; статический IP сервера лучше
закрепить в DHCP, чтобы DNS-записи не сломались.

Альтернатива без установки CA на устройства — публичный домен и DNS-01
(сертификат выпускается через API DNS-провайдера), но это сложнее.

## Сертификат (локальный CA)

Мастер спрашивает про установку CA отдельным шагом (для `local_certs`). Если
браузер на другой машине — ответь «нет» и запусти `trust-ca-client.sh` там.

Нужен только при локальном режиме Caddy: `CADDY_GLOBAL=local_certs` в `.env`
(локальная сеть или localhost). С публичным сертификатом Let's Encrypt этот
раздел не нужен — такой сертификат браузеры доверяют сами.

### На этой же машине

Если agentport и Chromium на одном компьютере:

```sh
docker compose up -d caddy          # CA должен существовать
./scripts/trust-local-ca.sh DOMAIN  # или: make trust-ca (домен из .env)
pkill -f chromium                   # полностью закрыть браузер
```

Скрипт ставит CA в системное хранилище и во **все** NSS-базы: Chrome/Chromium
(deb `~/.pki/nssdb`, snap `~/snap/chromium/...`, flatpak `~/.var/app/...`),
Firefox; создаёт snap/flatpak-базу, даже если Chromium ещё ни разу не запускался.
Сам CA сохраняется в `caddy-root.crt`.

### Chromium на другом компьютере

CA нужен на **машине с браузером**, а не только на сервере. На сервере:

```sh
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt ./caddy-root.crt
scp caddy-root.crt scripts/trust-ca-client.sh user@client:~/
```

На клиенте:

```sh
sudo apt install -y libnss3-tools
./trust-ca-client.sh caddy-root.crt DOMAIN --ip <IP-сервера>
pkill -f chromium
```

`--ip` добавит `DOMAIN` и поддомены в `/etc/hosts` клиента (если нет своего DNS).
Без `--ip` скрипт не трогает `/etc/hosts`, только ставит CA.

### Куда ставится CA

| Браузер | NSS-база |
|---|---|
| Chromium/Chrome (deb) | `~/.pki/nssdb` |
| Chromium (Ubuntu snap) | `~/snap/chromium/current/.pki/nssdb` |
| Chromium/Chrome (flatpak) | `~/.var/app/org.chromium.Chromium/.pki/nssdb` |
| Firefox | `~/.mozilla/firefox/*/cert9.db` |
| Firefox (snap) | `~/snap/firefox/common/.mozilla/firefox/*/cert9.db` |

Системное хранилище (`/usr/local/share/ca-certificates`, `update-ca-certificates`)
обновляется тоже, но Chrome/Chromium на Linux в первую очередь смотрит в NSS.

### Проверка

```sh
certutil -L -d sql:$HOME/snap/chromium/current/.pki/nssdb | grep -i agentport
# ожидаемо: agentport local CA    C,,
./scripts/check-cert.sh --domain DOMAIN   # или: make check-cert
```

`check-cert` показывает серверный сертификат (issuer/SAN), CA в системе/NSS,
отпечатки и вердикт. На клиенте без Docker:

```sh
./check-cert.sh --domain DOMAIN --ca caddy-root.crt
```

### Если не работает

- `certutil: command not found` — `sudo apt install libnss3-tools`.
- CA есть, но без `C,,` — принудительно:
  `certutil -M -d sql:<база> -n "agentport local CA" -t "C,,"`
  (скрипты `trust-*` уже делают это).
- В новых Chromium нет `chrome://settings/certificates`; `chrome://certificate-manager`
  может не показывать NSS-базы. Ориентир — `certutil` и портал без предупреждения.
- `caddy` недоступен / «не удалось скопировать CA» — `docker compose up -d caddy`;
  скрипт возьмёт сохранённый `caddy-root.crt` или том `caddy_data`. После `down -v`
  CA пересоздаётся — повтори `trust-local-ca.sh`.
- Один сервер, а браузер на другой машине/у другого пользователя — CA ставится
  **на машине с браузером**; `make check-cert` на сервере проверяет только сервер.
- `certutil` под sudo смотрит в `/root`; запускай от себя или указывай `$HOME`
  пользователя браузера.
- Если у серверного сертификата issuer не Caddy Local Authority, локальный CA
  не используется.

## Домен и хосты

`DOMAIN` — публичное имя портала. Сервисы — поддомены:

| Хост | Что |
|---|---|
| `DOMAIN` | портал |
| `cli.DOMAIN` | терминал, `?arg=<инструмент>` |
| `gui.DOMAIN` | рабочий стол |
| `dsh.DOMAIN` | DeepSeek Harness |
| `files.DOMAIN` | dufs |
| `hermes.DOMAIN` | Hermes Desktop |
| `code.DOMAIN` | VS Code (OpenVSCode Server) |
| `auth.DOMAIN` | Authelia |

Домен может быть любым и любой вложенности. Другой пользователь просто указывает
свой `DOMAIN` — в коде ничего менять не нужно.

Нестандартная раскладка — переопредели хосты:

```sh
APP_HOST=app.example.com CLI_HOST=terminal.example.com ./install.sh
```

Переменные: `APP_HOST`, `CLI_HOST`, `GUI_HOST`, `DSH_HOST`, `FILES_HOST`,
`HERMES_HOST`, `AUTH_HOST`. `install.sh` пишет их в `.env` и в `portal/hosts.js`.

## Конфигурация

### Какие агенты собирать — `tools.conf`

```
claude=1
codex=1
gigachat=1   # Python 3.13 + GigaChat CLI, ~0.3 ГБ
hermes=0     # тяжёлый: ~2.8 ГБ и ~15 минут сборки
```

`1` — ставить, `0` — пропустить. После правки: `./install.sh --build` или
`BUILD=1 ./update.sh`. Hermes в `tools.conf` управляет вариантом образа
(`shell`/`shell-hermes`) и профилем. Портал сам скроет недоступные инструменты,
которых нет в образе.

`tools.conf` — локальный файл (в `.gitignore`); шаблон — `tools.conf.example`.
`install.sh`/`migrate.sh` создают его из шаблона, если он отсутствует, поэтому
`git pull` больше не конфликтует с выбранным набором агентов.

Глобальные npm-пакеты перечисляются в том же файле, например
`npm_packages=revdeck@0.22.0 @alibaba-group/open-code-review@1.14.16 playwright@1.66.1 @playwright/mcp@0.0.88 typescript@7.1.2 tsx@4.23.16`.
В списке по умолчанию есть Playwright и его MCP-сервер; существующий
`tools.conf` автоматически не мигрирует, поэтому добавь недостающие пакеты в
`npm_packages` и пересобери образ shell, чтобы включить их.

### Переменные `.env`

| Переменная | Назначение |
|---|---|
| `DOMAIN`, `ACME_EMAIL` | домен и email для Let's Encrypt |
| `APP_HOST`…`AUTH_HOST` | хосты сервисов (включая `CODE_HOST`) |
| `TZ` | часовой пояс |
| `HERMES_WEB_PASSWORD` | пароль Hermes Desktop (логин `agentport`) |
| `HERMES` | `1` — Hermes CLI + Desktop (profile `hermes`), `0` — без него |
| `SHELL_IMAGE`, `SHELL_TARGET` | образ и таргет shell (`shell` или `shell-hermes`) |
| `POWER_IMAGE`, `DESKTOP_IMAGE` | образы power и GUI (по умолчанию GHCR) |
| `GLM_API_KEY` | необязательный ключ Z.ai |
| `GIGACHAT_CREDENTIALS` | GigaChat Authorization Key (base64 `client_id:client_secret`) |
| `GIGACHAT_SCOPE`, `GIGACHAT_MODEL` | scope (по умолчанию `GIGACHAT_API_PERS`) и модель |
| `GUI` | `1` — GUI (рабочий стол и браузер), `0` — только сервер |
| `TWO_FACTOR` | `1` — TOTP обязательна, `0` — только пароль (не рекомендуется) |
| `AGENTPORT_REPO_PATH` | путь к репозиторию на хосте (для `/api/env`, вычисляется) |
| `SSH_PORT` | порт SSH (Remote SSH) |
| `SHELL_MEM`, `SHELL_CPUS` | RAM/CPU контейнера shell (по умолчанию 6g / 4) |
| `CODE_MEM` | RAM контейнера VS Code (по умолчанию 2g) |
| `EDITORS` | включённые редакторы через запятую: `code,nvim,helix,micro` |
| `DEFAULT_EDITOR` | редактор по умолчанию (по умолчанию `code`) |
| `DESKTOP_MEM`, `DESKTOP_CPUS` | RAM/CPU рабочего стола (5g / 2) |
| `DESKTOP_WIDTH`, `DESKTOP_HEIGHT` | разрешение рабочего стола (1280 / 800) |
| `BROWSER_MEM`, `BROWSER_CPUS` | RAM/CPU браузера Selkies+Chromium (4g / 2) |
| `DESKTOP_LANG` | язык рабочего стола: `ru_RU.UTF-8` или `en_US.UTF-8` |
| `SLEEP_AT`, `SLEEP_SERVICES` | автосон тяжёлых сервисов |

Глобальные переменные для приложений и CLI добавляются в `/env.html` и хранятся
отдельно в `.env.global` (создаётся `install.sh`/`scripts/migrate.sh`, в git не
попадает, включается в бэкап).
При обновлении существующей установки сначала запусти `./update.sh` или
`./scripts/migrate.sh` — иначе `docker compose` не найдёт файл `env_file`.

Пример — [.env.example](.env.example).

## Переменные окружения в UI

`/env.html` (⚙ в шапке портала) показывает конфигурацию из `.env`: домен, email,
TZ, 2FA, `HERMES`, образы, GigaChat, ресурсы, SSH-порт, автосон и секреты
(пароль Hermes, GLM key, GigaChat — в полях типа password). Вычисляемые хосты и `AGENTPORT_REPO_PATH` показаны только
для чтения.

На той же странице можно добавить произвольную **глобальную переменную**:
имя и значение. Они хранятся в `.env.global` и через `env_file` попадают в
контейнеры `shell`, `desktop`, `browser`, `files`, `hermes`, `code` и `dsh`.
Значение сохраняется одной строкой (поддерживаются пробелы, кавычки и `$`);
имена, уже занятые agentport (`.env`, системные вроде `PATH`/`HOME`, внутренние
переменные compose), не принимаются.

Это глобальный слой: проектные `.env.project` по-прежнему подключаются для
конкретного проекта.

В таблицах можно менять несколько полей сразу: изменённые строки подсвечиваются,
новые глобальные переменные и удаления накапливаются до сохранения. Единственная
кнопка **«Сохранить изменения»** записывает все правки в `.env`/`.env.global`
и не перезапускает сервисы. Кнопка **«Применить всё заново»** применяет уже
сохранённые файлы: проверяет конфиг, перегенерирует `authelia/`, Caddy и
`portal/hosts.js`, подтягивает образы и пересоздаёт сервисы, включая `shell`,
`code`, `dsh` и `git-auth-helper`; активные tmux-сессии перезапустятся и
восстановятся. Значения переменных эта кнопка не меняет.

Сохранение и применение:

1. «Сохранить изменения» пишет значения в `.env` (известные поля) и
   `.env.global` (глобальные переменные), включая добавления и удаления;
2. «Применить всё заново» прогоняет `scripts/check-env.sh` (невалидное не
   применяется), `scripts/migrate.sh` (конфиги Authelia/Caddy,
   `portal/hosts.js`), `docker compose pull` и пересоздаёт сервисы;
3. при изменении `.env.global` пересоздаются агентские контейнеры, поэтому
   `shell` с tmux-сессиями тоже перезапускается;
4. `HERMES` переключает `shell`/`shell-hermes` и профиль `hermes`; `GUI`
   включает/выключает профиль `gui`. `power` себя не пересоздаёт.

Старые API `PUT/DELETE /api/env` по-прежнему пишут и сразу запускают применение;
страница `/env.html` использует пакетный `POST /api/env/batch` и отдельный
`POST /api/env/apply`.

## Секреты и подключения

Страница `/secrets.html` (⚙ → «Секреты и подключения») — отдельный слой для
секретов, значения которых не должны быть доступны агентам. Она не заменяет и
не меняет `/env.html`: глобальные переменные работают как раньше, а секреты
хранятся в каталоге `secrets/` (права `700`, файлы `600`, в git и образ не
попадают).

Как устроено:

1. **Секрет** — произвольное имя и значение. Значение сохраняется один раз и
   больше не показывается; API возвращает только метаданные.
2. **Подключение** — привязывает секрет к upstream: тип `http` (обратный прокси
   с инъекцией заголовка) или `mcp` (streamable-http MCP-прокси). Здесь же
   задаются allowlist моделей/инструментов и `env-inject` — какие переменные
   подставить инструменту при запуске сессии (`{{base_url}}`, `{{capability}}`).
3. **Capability** — агент получает URL подключения и ограниченный по времени токен
   (по умолчанию 7 дней, отзывается вручную), а не
   значение секрета. Брокер проверяет токен и сам подставляет настоящий ключ в
   запрос к upstream. Токен можно отозвать (`revocation_epoch`) или перевыпустить.
4. **Env-инъекция** для инструментов делается при запуске (`agentport-env <tool>`),
   а не через `.env.global`. Без настроенных подключений поведение сессий
   прежнее.
5. **Git · SSH** — на `/git.html` для `gh`/`glab` можно выбрать секрет из
   «Секретов и подключений» и войти скрытым токеном: значение не показывается,
   `power` передаёт его только доверенному `git-auth-helper` (см. ниже).

Для MCP-клиента (например, DSH) нужно скопировать URL вида
`http://connector-broker:8096/c/<id>` (плюс `/mcp` по требованию сервера) и
`broker-токен` из карточки подключения. Для OMP достаточно связи `env-inject` с
инструментом `omp`; пример:

```
OPENAI_BASE_URL={{base_url}}
OPENAI_API_KEY={{capability}}
```

Брокер запускается профилем compose `connectors` кнопкой «Применить» (сервис
`connector-broker`); глобальные переменные и контейнер `shell` при этом не
трогаются. Подробное обоснование и тесты — в
[docs/PLAN-secrets-connectors.ru.md](docs/PLAN-secrets-connectors.ru.md).
Если задан `FIGMA_API_KEY`, `power` сам создаёт коннектор
`figma-developer-mcp` и при необходимости запускает брокер (см. ниже).

Если в окружении агентов задан `HTTP(S)_PROXY`, добавь `connector-broker` в
`NO_PROXY`, чтобы запросы к брокеру шли напрямую. Сам брокер ходит к upstream
напрямую и proxy-переменные не читает; upstream должен быть доступен из его
сети (для сервиса на хосте — через `host.docker.internal`).

### Глобальный Figma MCP

Сервис `figma-developer-mcp` поднимается по умолчанию и даёт всем CLI-агентам
MCP-доступ к Figma без передачи `FIGMA_API_KEY` в агентские контейнеры:

- сервис читает только секрет `FIGMA_API_KEY` из `secrets/` и отдаёт
  Streamable HTTP MCP по внутреннему адресу `http://figma-developer-mcp:3333/mcp`
  в сети `net_mcp`, доступной только `connector-broker` (порт наружу не
  публикуется);
- сам MCP-процесс работает под `nobody`, поэтому остальные секреты ему
  недоступны; при смене значения секрета сервис перезапускает MCP-процесс;
- `power` автоматически создаёт (или поддерживает) внутренний публичный
  коннектор `figma-developer-mcp` и при необходимости поднимает
  `connector-broker`; агенты ходят на внутренний маршрут
  `http://connector-broker:8096/c/figma-developer-mcp/mcp` без отдельного
  broker-токена;
- пока секрет не задан, сервис ждёт и глобальные MCP-конфиги не меняются;
- после появления секрета и регистрации коннектора shell один раз добавляет запись
  `figma-developer-mcp` в пользовательские (global) конфиги Claude Code, Codex,
  OMP, Qwen, Cursor, Grok Build, Kimi Code, Devin, Antigravity, OpenCode и Hermes; DSH
  получает её через `--patch /opt/dsh/figma-mcp.patch.yml` во всех проектах и сессиях
  AgentPort DSH;
- `download_figma_images` складывает файлы в общий том `/figma-images`; он же
  смонтирован в shell, DSH, VS Code и Hermes, поэтому пути из инструмента
  доступны агенту.

Уже существующие записи с именем `figma-developer-mcp` не перезаписываются, а
project-конфиги агентов (например, `.mcp.json`) могут иметь приоритет над
global. Если Figma уже была настроена в проекте через stdio/`FIGMA_API_KEY`,
убери проектные записи, чтобы не было дублей и токен не попадал в проект.

Существующее подключение `figma` в брокере (`/c/figma`) остаётся REST-прокси
к `api.figma.com`; это **не** MCP-эндпоинт. Оно продолжает работать для
прямых REST-запросов, а MCP-клиенты настроены на `figma-developer-mcp`.
GLM работает через глобальный конфиг Claude Code, Hermes — через
`~/.hermes/config.yaml`; GigaChat CLI собственного MCP-конфига не имеет.

Доступ к `figma-developer-mcp` есть у всех агентов внутри пода (отдельных
per-project grants нет); секрет при этом остаётся только у сервиса, а сам
сервис доступен только брокеру. Публичный MCP-маршрут брокера не выходит
наружу: он слушает внутренние сети пода.
Если `FIGMA_API_KEY` добавили уже после старта DSH, перезапусти контейнер DSH
(`docker compose restart dsh`), чтобы patch применился.

## Удаление

```sh
make uninstall        # стек, volume'ы, образы, CA, hosts, конфиги; репозиторий остаётся
make purge            # то же + удалить каталог репозитория (спросит подтверждение)
```

Или напрямую:

```sh
./scripts/uninstall.sh                 # спросит подтверждение
./scripts/uninstall.sh --yes           # без вопросов
./scripts/uninstall.sh --purge-repo --yes   # полностью, включая каталог
./scripts/uninstall.sh --dry-run       # только показать, что будет удалено
```

Удаляет контейнеры, сети и named volume'ы проекта, образы `agentport-*` и
`ghcr.io/katrov/agentport/*`, записи в `/etc/hosts`, локальный CA из system trust
и NSS, `.env`, `.env.global`, `authelia/configuration.yml|users_database.yml|db.sqlite3`,
`portal/hosts.js`, `caddy-root.crt`, `tools.conf`, `backups/`.
Не трогает общие образы (caddy, authelia, nginx), firewall и TOTP в
аутентификаторе — их удали вручную. `--keep-backups`, `--keep-ca`,
`--keep-images`, `--dry-run` — опции.

## Безопасность

- вход через Authelia; по умолчанию `two_factor` (при `TWO_FACTOR=0` — только пароль);
- агенты, DSH, Hermes и VS Code имеют root **внутри своих контейнеров**, но не
  на хосте; это одна доверительная зона с общим `HOME`, сетью и PID;
- глобальные переменные из `.env.global` (права `600`, в git не входят)
  подключаются к приложениям и CLI; как и другие env, видны в `docker inspect`;
- `ttyd`, `dufs`, `dsh`, `hermes`, `code` наружу не публикуются — только через Caddy;
- сети: `net_edge` (caddy+cli-proxy+agent-net), `net_front` (caddy+files/desktop),
  `net_auth` (internal: caddy+auth-proxy+authelia), `net_power` (internal: caddy+power+docker-proxy);
  агенты не видят Authelia/files/desktop/power напрямую;
- общий `localhost`: shell, DSH, Hermes, VS Code, браузер и CDP-мост подключены
  к `agent-net`; веб-страницы браузера поэтому могут обращаться к внутренним
  портам пода (DSH, Hermes, VS Code, dev-серверы). Не размещай в поде сервисы,
  которые нельзя показывать браузеру;
- `power`: без raw `docker.sock` — через `docker-socket-proxy` (allowlist:
  containers/images/networks/volumes, POST, BUILD/SYSTEM — для очистки build
  cache и `/system/df` на странице Docker; без exec/swarm/auth/secrets).
  Это нужно для env apply и backup, поэтому RCE в power всё ещё даёт
  разрешённые Docker-операции — остаточный риск описан в [SECURITY.ru.md](SECURITY.ru.md);
  код и скрипты в репозитории смонтированы ro, rw оставлен для `.env`,
  `.env.global`, `.env-apply.log`, `tools.conf`, `authelia/`, `portal/` и
  `backups/`; API закрыт Authelia;
- VS Code работает от root в общем `HOME` и с `--without-connection-token`
  (вход даёт Caddy/Authelia); его настройки лежат в `codehome`, а `/workspace`
  доступен и GUI/uid 1000 через ACL;
- Caddy удаляет входящие `Remote-*` до `forward_auth`; мутирующие API
  (`/api/power`, `/api/env`, `/api/git`, `/api/projects`, `/api/sessions`)
  требуют `X-Agentport: 1` (CSRF) и проверяют `Origin`/`Sec-Fetch-Site`;
  cookie Authelia — `SameSite=Lax`;
  rate limit 60/мин (power/git/projects) и 300/мин (sessions) на пользователя/IP,
  HTTP-таймаут 15s, превышение — 429;
  аудит действий — `/var/log/agentport/audit.log` в volume `auditlog`
  (`docker compose exec power cat /var/log/agentport/audit.log`);
- секреты (`.env`, `authelia/`) не коммитятся; `.env` — `600`; бэкапы — `umask 077`, 600;
- Caddy ограничивает тело запросов (1 ГБ для загрузки проектов; JSON-тела серверы ограничивают отдельно); проекты: `projects/api.py` (порт 8095),
  клон использует git-креды shell, slug валидируется, удаление необратимо;
- SSH — только по ключам; проект рассчитан на одного владельца.

Если нашёл уязвимость — [SECURITY.ru.md](SECURITY.ru.md).

## Эксплуатация

```sh
make start     # полный старт/установка через мастер (./start.sh)
make up        # поднять уже настроенный стек (без GUI)
make gui       # добавить GUI-десктоп
make logs      # логи
make ps        # статус
make backup    # бэкап
make update    # обновление с защитой сессий
make upgrade   # миграция + обновление без сброса секретов (pull готовых образов)
make vpn       # применить VPN-режим (после подключения VPN на хосте)
make vpn-off   # убрать VPN-режим и вернуть обычные сети
make audit     # аудит секретов и прав
make test      # юнит-тесты Python-API
make check-tls # быстрая проверка TLS (hosts, CA, NSS)
make trust-ca  # поставить локальный CA на этой машине (домен из .env)
make 2fa-code  # код подтверждения TOTP из notifications.txt
make check-env # проверить .env
make ports     # кто держит 80/443 (процессы и контейнеры)
make check-auth # Caddy → auth-proxy → Authelia, тема и 2FA
make check-cert # диагностика сертификата: issuer/SAN, CA в системе/NSS
make reset-2fa  # сбросить TOTP (бэкап БД), привязать заново
make recover-2fa # вход без старого телефона (USER=...)
make fix-perms  # вернуть владельца файлов репозитория (если что-то писалось от root)
make uninstall  # удалить стек и данные (репозиторий остаётся)
make purge      # полностью, включая каталог репозитория
```

CI (`checks`) гоняет unittest, shellcheck, hadolint и `docker buildx --check`.

### Обновление и сессии

`tmux`-сессии живут внутри контейнера `shell`. Пересоздание или перезапуск
контейнера их завершает. `update.sh` проверяет активные сессии и отказывается
пересоздавать `shell` без `FORCE=1`. `tools.conf` хранится локально — `git pull`
не падает из-за него.

`update.sh` по умолчанию **скачивает готовые образы** (прогресс по слоям виден в
выводе `docker compose pull`); `BUILD=1 ./update.sh` — пересобрать локально
(например, после правки `tools.conf`).

Сами диалоги агентов сохраняются в volume `agenthome`. После пересоздания
контейнера сессии останавливаются и запускаются из workspace (кнопкой
«Включить» в шапке панели или запуском экземпляра в сайдбаре; иначе
авто-restore при старте): раскладка из tmux-resurrect + resume-команды
(см. «Восстановление сессий»).

Для обновления с миграцией `.env` и конфигов:

```sh
./scripts/upgrade.sh
```

### Обновление по кнопке

В «Управлении» есть страница **«Обновление системы»** (`/update.html`). Кнопка
запускает на хосте отдельный helper-контейнер: он делает `./backup.sh`,
`git pull --ff-only`, затем `./update.sh` (pull образов и пересоздание
контейнеров) и `scripts/update-health.sh`. Helper не входит в compose, поэтому
переживает пересоздание `power`, а результат и лог пишет в
`.agentport-update.rc` / `.agentport-update.log`. При ошибке обновления или
health-check helper откатывает репозиторий к предыдущему коммиту,
восстанавливает конфиги из бэкапа и возвращает предыдущие image ID.

Страница показывает установленную версию/коммит, активные tmux-сессии и список
этапов (бэкап, обновление, health-check), путь к бэкапу и сообщение об откате.
В workspace при обновлении появляется баннер с ходом выполнения и кнопкой
перезагрузки после успеха.

- по умолчанию `update.sh` не трогает `shell` с активными tmux-сессиями; для
  принудительного обновления на странице есть чекбокс;
- helper берёт образ и путь репозитория из меток контейнера `power`, поэтому
  обновление работает и при нестандартном каталоге установки;
- если `git pull` не смог достучаться до remote (например, нет SSH-ключей),
  образы всё равно обновятся, а ошибка попадёт в лог;
- на следующем запуске helper использует уже новый образ `power`, а после
  `git pull` выполняет уже новый `update.sh` — так обновляется и сама система
  обновления;
- helper получает Docker socket и каталог репозитория на хосте; это осознанное
  расширение прав `power` для самообновления (см. `docs/SECURITY.ru.md`);
- данные volume'ов автоматически не откатываются — только код, конфиги и
  образы; путь к бэкапу пишется в лог.

### Бэкап и восстановление

```sh
./backup.sh                          # все volume'ы + конфиги в backups/
KEEP=14 BACKUP_DIR=/mnt/bak ./backup.sh
CONFIRM=1 ./restore.sh backups/20261206-120000
```

Шифрованный бэкап (AES-256, пароль не хранится в репозитории):

```sh
BACKUP_PASSPHRASE='длинный пароль' ./backup.sh
BACKUP_PASSPHRASE='длинный пароль' CONFIRM=1 ./restore.sh backups/20261206-120000
```

Файлы получают расширение `.tgz.enc`. Пароль храни отдельно от бэкапа.
Без пароля restore зашифрованных файлов откажется работать.

Каждый бэкап содержит `SHA256SUMS`; `restore.sh` проверяет контрольные суммы
до остановки контейнеров и восстановления. Для копии не на тот же диск задай
`BACKUP_DIR=/mnt/...` — каталог назначения поддерживается и в `backup.sh`.

База Authelia (2FA) живёт в named volume `authelia_data` (`/data/db.sqlite3`)
и бэкапится **консистентно** через `sqlite3 .backup` в `authelia-db.sqlite`
(в т.ч. WAL); restore кладёт её обратно в volume.

### Автосон

По умолчанию `desktop`, `browser`, `dsh`, `hermes` останавливаются в 03:00;
`SLEEP_AT=""` выключает, `SLEEP_SERVICES` задаёт список.
Ручной запуск: `POST /api/power/sleep`.

## Агенты и авторизация

Авторизация почти везде рассчитана на удалённый браузер:

| Агент | Команда |
|---|---|
| Claude Code | `claude setup-token` — открыть URL и вставить код |
| Codex | `codex login --device-auth` |
| Kimi | `kimi login` — device-code |
| Grok Build | `grok login` — открыть ссылку (или запросить device-code) и войти; или `GROK_BUILD_API_KEY` |
| OpenCode | `opencode auth login` |
| oh-my-pi | `omp login` — выбор провайдера, OAuth или `--api-key` |
| Qwen | `qwen --openai-api-key ...` |
| Hermes CLI | `hermes portal login --no-browser` (при `HERMES=1`) |
| Devin | `devin auth login` |
| GLM | `glm` — ключ Z.ai при первом запуске |
| GigaChat | `GIGACHAT_CREDENTIALS` (Authorization Key) в `.env` / `/env.html`; модель `GigaChat-2`; сертификат Минцифры уже в образе |

Токены сохраняются в `/root` (volume `agenthome`).

**Grok Build** — терминальный агент xAI (`grok`), преемник Cursor CLI.
AgentPort ставит его официальным unified-installer'ом закреплённой версии в
`/opt/grok`; в `PATH` находится `/usr/local/bin/grok`, авторизация и сессии
остаются в `~/.grok`. Старый Cursor Agent больше не поставляется.

### SSH и Git CLI

Отдельный экран `/git.html`:

- выпускает ed25519-ключ в `~/.ssh` (agenthome) и показывает публичный для копирования;
- тот же ключ доступен в `~/.ssh` всех агентских контейнеров и приложений
  (`shell`, `dsh`, `hermes`, VS Code делят `agenthome`; GUI и браузер получают
  копию от uid 1000 через том `sshkeys`), а для `github.com`/`gitlab.com`
  заранее включён `StrictHostKeyChecking=accept-new`;
- GitHub: device-code (`gh auth login --web`) или Personal Access Token;
- GitLab: Personal Access Token (glab 1.53 не поддерживает device-code), scopes `api`, `write_repository`.
- Скрытый токен: выбери секрет из «Секретов и подключений» в строке хоста и нажми
  «Войти по секрету». Значение не показывается и не попадает в проект; `power`
  читает его и передаёт только этот токен доверенному `git-auth-helper`,
  который выполняет вход `gh`/`glab`. Как и при обычном входе, токен после
  этого хранится в конфиге CLI в общем home агентов, поэтому при ротации
  секрета повтори вход.

GitHub и GitLab могут быть несколькими хостами: на `/git.html` для каждого
провайдера добавляются хосты, и токен вводится отдельно для каждого хоста
(`--hostname`). Хост из `.env` (`GH_HOST`/`GLAB_HOST`) остаётся хостом по
умолчанию; остальные хранятся в `~/.agentport/git-hosts.json`.

### GitLab за VPN

Если ошибка выглядит как `ssh: connect to host gitlab.example.com port 22:
Connection timed out` — это не ключ и не права: контейнер не устанавливает
TCP-соединение с хостом. На macOS Docker Desktop работает в отдельной VM,
и VPN-маршруты хоста (в том числе Cisco AnyConnect) не всегда ей видны.
GitHub при этом доступен, потому что он в публичном интернете.

Проверь раздельно на хосте и в контейнере:

```sh
# на хосте — должно работать
ssh -T git@gitlab.example.com

# в контейнере — здесь часто и обнаруживается проблема
docker compose exec shell sh -lc '
  getent hosts gitlab.example.com
  timeout 5 bash -c "</dev/tcp/gitlab.example.com/22" && echo "tcp ok" || echo "tcp fail"
'
```

Если на хосте работает, а в контейнере нет:

- проверь, что GitLab SSH слушает именно порт 22 — возьми Clone URL со
  страницы GitLab (часто там `ssh://git@host:2222/...`);
- настрой прокси в Docker Desktop (Settings → Resources → Proxies) или
  задай `HTTP_PROXY`/`HTTPS_PROXY` в `.env` и клонируй по HTTPS;
- для доступа через SSH-прокси задай `GIT_SSH_COMMAND` в `.env`
  (например, с `ProxyCommand`);
- если `GIT_SSH_COMMAND` не задан, во всех агентских контейнерах используется
  `ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new` (пустое значение
  раньше ломало `git clone`/`ls-remote` по SSH);
- для self-hosted GitLab укажи `GLAB_HOST=gitlab.example.com` в `.env`
  (для GitHub — `GH_HOST`), иначе `glab`/`gh` пойдут на публичные домены.

Прокси-переменные из `.env` (`HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`,
`NO_PROXY`) и `GIT_SSH_COMMAND` получают все агентские контейнеры: `shell`,
`code`, `desktop`, `browser`, `dsh`, `hermes`. Это покрывает git/curl/HTTP-клиенты, но
не даёт маршрут для произвольных TCP-протоколов. На macOS + Docker Desktop
маршруты и DNS VPN настраивает отдельная команда `./vpn.sh` (ниже). Если
VPN-маршруты в Docker Desktop недоступны, остаются прокси на хосте или
VPN-клиент внутри Linux-ВМ, где работает Docker; на Linux с обычным Docker
VPN-маршруты хоста обычно видны контейнерам через NAT (проверь `ip_forward`,
firewall и split-tunnel политику VPN-клиента).

Агентские контейнеры резолвят `host.docker.internal` через
`extra_hosts: host-gateway`, поэтому прокси, запущенный на хосте, доступен
изнутри (слушать он должен не только loopback). Это запасной путь для
HTTP(S), когда не хочется прокидывать VPN-DNS в Docker. DSH читает
`HTTP(S)_PROXY` при старте; SOCKS он не поддерживает.

После изменения `.env` выполни `./scripts/migrate.sh` и пересоздай `shell`
(а также `code`/`desktop`/`browser`/`dsh`/`hermes` при изменении прокси):
`./update.sh`, при активных tmux-сессиях — `FORCE=1 ./update.sh`.

Диалоги агентов хранятся в `agenthome`; после пересоздания контейнера их возвращают resume-команды (см. «Восстановление сессий»).

### Корпоративные ресурсы за VPN

Установка и обычные обновления не зависят от VPN: `./install.sh` и
`./update.sh` не запускают VPN-настройку и не включают `compose.vpn.yaml`.
Поэтому образы и пакеты можно скачать с выключенным VPN, а VPN-режим
применить отдельной командой после установки.

Когда VPN на хосте подключён, выполни:

```sh
./vpn.sh
```

Команда находит DNS-серверы VPN (на macOS через `scutil`/`route`, на Linux
через `resolvectl`/`/etc/resolv.conf` и `ip route get`) и локально генерирует
`compose.vpn.yaml` — он в `.gitignore` и в репозиторий не попадает. Затем
настройки применяются через `./update.sh`. В `compose.vpn.yaml`:

- якорь `agent-net` получает DNS VPN и публичный fallback; весь под
  (`shell`, `browser`, `hermes`, `code`, `dsh`) наследует его
  `/etc/resolv.conf`, а `desktop` задаётся отдельно (у него свой namespace);
- сети `net_edge`, `net_front`, `net_auth`, `net_power` переносятся в
  зарезервированный диапазон (`198.18.0.0/15`, при пересечении — `198.19` или
  `100.64.252.0/22`), чтобы Docker-мост не перехватывал трафик к внутренним
  адресам.

Если изменился DNS VPN или состав сервисов, просто повтори `./vpn.sh`.
Изменение состава `compose.vpn.yaml` пересоздаёт стек целиком — портал, DSH и
остальные сервисы на время перезапустятся. Если в `shell` активны tmux-сессии,
обновление откажется их завершать: сохрани работу и запусти `FORCE=1 ./vpn.sh`.

Когда VPN больше не нужен:

```sh
./vpn.sh --off
```

Команда удаляет сгенерированный override и возвращает обычные сети Docker.
Без `./vpn.sh` контейнеры работают как обычно, но видят только публичные
ресурсы и DNS хоста — VPN-DNS и VPN-маршруты им не подмешиваются.

Проверка из контейнера:

```sh
docker compose exec dsh sh -lc 'getent hosts internal.example.com'
```

После этого `web_fetch` DSH, `curl`, `git`/`gh`/`glab` в агентских контейнерах
ходят на внутренние имена.

На Linux с обычным Docker Engine VPN-маршруты обычно уже видны контейнерам, а
этот режим дополнительно исправляет split-DNS и пересечение подсетей. Если
Docker Desktop на Linux работает в отдельной ВМ, VPN на хосте в неё не
попадёт — там нужен VPN внутри ВМ или прокси на хосте.

Без VPN-режима Docker выдаёт сетям agentport адреса из `172.16.0.0/12`, и если
VPN-DNS или внутренние сети тоже в этом диапазоне, контейнер уходит в локальный
docker-мост вместо VPN. Диагностика:

```sh
dscacheutil -q host -a name internal.example.com   # macOS
getent hosts internal.example.com                  # Linux
docker compose exec dsh sh -lc 'getent hosts internal.example.com'
```

Если хост резолвит имя, а контейнер нет — запусти `./vpn.sh` и проверь его
вывод. Если маршрутов в Docker Desktop нет совсем (TCP до внутреннего IP не
поднимается), поможет прокси на хосте с VPN (см. выше про `HTTP(S)_PROXY`) или
VPN-клиент внутри Linux-ВМ, где работает Docker.

### Ссылки из CLI

Из терминала агента можно открыть ссылку в общем браузере:

```sh
open-url https://github.com/katrov/agentport
```

Из shell, DSH, Hermes и терминала VS Code работает и `localhost`:

```sh
open-url http://localhost:5173
```

Все они делят network namespace с браузером, поэтому сервер, слушающий
`127.0.0.1` или `localhost` в любом инструменте, доступен по тому же адресу
остальным.

Если общий браузер недоступен, команда откроет Chromium на GUI-рабочем столе
(для этого нужен запущенный `desktop`).

### Общий браузер и CDP

Плитка «Браузер» открывает отдельный Chromium без XFCE. Другие агенты могут
управлять им через Chrome DevTools Protocol:

- в shell, DSH, Hermes и VS Code — `BROWSER_CDP_URL=http://127.0.0.1:9222`;
- с GUI-рабочего стола — через внутренний прокси Caddy `http://caddy:9223`
  (этот порт не публикуется на хост).

Chromium слушает CDP только на loopback `127.0.0.1:9222` в общем network
namespace пода, поэтому агенты ходят туда напрямую. Nginx-мост `browser-cdp`
в том же namespace публикует `:9223` для desktop/Caddy, переписывает `Host`
для Chrome и подменяет возвращаемые WebSocket-URL на адрес, по которому пришёл
клиент.

Проверка и открытие вкладки:

```sh
curl -s http://127.0.0.1:9222/json/version
curl -s -X PUT 'http://127.0.0.1:9222/json/new?https%3A%2F%2Fexample.com'
```

Playwright установлен глобально в образе shell (`playwright` в `PATH`,
`NODE_PATH=/usr/local/lib/node_modules`) и не скачивает собственные браузеры
(`PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1`). Подключай его к общему браузеру по CDP:

```js
const { chromium } = require("playwright");

(async () => {
  const browser = await chromium.connectOverCDP(process.env.BROWSER_CDP_URL);
  const context = browser.contexts()[0] ?? await browser.newContext();
  const page = context.pages()[0] ?? await context.newPage();
  await page.goto("https://example.com");
})();
```

Общий браузер доступен, пока запущен сервис `browser` (профиль GUI). Для
Puppeteer используй `puppeteer.connect({ browserURL: process.env.BROWSER_CDP_URL })`.

`@playwright/mcp` установлен глобально как `playwright-mcp`; в образе shell
`PLAYWRIGHT_MCP_CDP_ENDPOINT` уже указывает на общий браузер. Подключи сервер в
MCP-конфигурации агента, чтобы им пользоваться.

У CDP нет отдельной аутентификации: `9222` — loopback в поде, `9223` — только
внутренний порт, поэтому не публикуй их на хост. Ссылки из GUI-приложений на
рабочем столе тоже сначала пробуют открыться в общем браузере через
`xdg-open`, а при его недоступности открываются в Chromium рабочего стола.

## Структура

```
Caddyfile              маршруты и TLS
Caddyfile.localhost    HTTP-маршруты локального режима (без Authelia)
compose.yaml           сервисы
compose.public.yaml    публикация 80/443
compose.localhost.yaml публикация localhost-портов на 127.0.0.1
Dockerfile             multi-stage: base (+ OpenVSCode Server) / shell / shell-hermes
tools.conf             какие агенты собирать
initial.sh             подготовка чистого хоста
deploy-remote.sh       деплой на удалённый сервер одной командой
start.sh               тонкая обёртка: запускает install.sh
install.sh             хост + ресурсы + конфигурация + установка
update.sh              обновление с защитой сессий
vpn.sh                 применить/снять VPN-режим (после подключения VPN)
backup.sh / restore.sh бэкап и восстановление
portal/                портал (PWA), workspace, projects.html, team.html, tasks.html, env/2fa/status
authelia/              конфиг и ассеты входа
auth-proxy/            nginx, вставляющий пиксельную тему в Authelia
browser-cdp/           nginx-мост CDP (:9223 → loopback Chrome 9222 в поде)
cli-proxy/             nginx перед ttyd: отключает системное контекстное меню браузера
desktop/               webtop + Chromium + xdg-open/launcher
sessions/              API tmux/сессий, планировщик команд, worktree задач и интеграция
projects/              API проектов: список/создание/клон/удаление
git/                   API SSH-ключей и авторизации gh/glab + git-auth-helper
power/                 управление контейнерами/автосон/env (+ свой Dockerfile)
shell/                 bashrc/profile: ble.sh, fzf, история, git-prompt
bin/                   agentport, agentport-status, open-url
scripts/               мастер, хелперы, install-hermes.sh, push-sender.js, agentport-browser.js
shell/skills/          skill agentport для Claude Code/Codex/OpenCode/DSH
tests/                 unittest: sessions/git/power/projects/portal JS
docs/                  архитектура, security, troubleshooting, contributing (EN/RU)
dsh/, hermes-web/      шлюзы веб-интерфейсов
```

## API

Внутренние API слушают только сеть compose; снаружи — Caddy + Authelia.

**power** (`power:8093`, маршрут `/api/power*`): `GET /api/power/events?stream=status|services|update|backups` — SSE-снимки для живых страниц управления.

**sessions** (`shell:8092`, маршрут `/api/sessions*`):

| Метод | Путь | Что |
|---|---|---|
| GET | `/` | сессии, available, statuses, activity, projects, session_projects |
| POST | `/status?name=&state=` | статус агента (`working`/`waiting`/`done`/`unknown`) |
| POST | `/start?name=` / `/kill?name=` | запуск/остановка tmux-сессии |
| POST | `/send?name=&key=` | клавиша в tmux (`ctrl-c`, `esc`, …) |
| GET | `/capture?name=&lines=` | последний вывод |
| GET | `/wait?name=&timeout=&for=done\|exit` | ждать завершения хода/выхода процесса |
| GET | `/events` | SSE-поток событий (`status`/`start`/`kill`/`restore`/`type`) |
| POST | `/type?name=&enter=1` | ввести текст в панель (тело — текст) |
| POST | `/restore` | восстановить сессии и агентов |
| GET/PUT | `/api/clipboard` | серверный буфер обмена |
| GET | `/api/sys` | диск/память/load/uptime |
| GET | `/api/push/key` | VAPID public key |
| POST | `/api/push/subscribe` / `/unsubscribe` | подписки Web Push |
| PUT | `/upload?name=` | файл в `/workspace` |

**agent** (`shell:8092`, маршрут `/api/agent*`):

| Метод | Путь | Что |
|---|---|---|
| GET | `/api/agent/capabilities` | доступные команды, браузер/CDP, уведомления и UI-клиенты |
| POST | `/api/agent/open` | `{"url":"https://..."}` — открыть в общем браузере |
| POST | `/api/agent/notify` | `{"title","body","url","tag"}` — SSE/Notification и Web Push |
| POST | `/api/agent/ui` | `{"action":"open\|focus\|page\|project", ...}` — открыть/переключить панель или страницу проекта |

**git** (`shell:8094`, маршрут `/api/git*`): `GET /`, `POST /ssh`, `POST /auth/gh`, `POST /auth/token?provider=gh|glab`, `POST /auth/cancel`.

**secrets** (`power:8093`, маршрут `/api/secrets*`): `GET /api/secrets` —
метаданные секретов; `POST /api/secrets` — сохранить; `DELETE /api/secrets?id=`;
`POST /api/secrets/git-auth` — `{"id","provider","host"}`: войти `gh`/`glab`
по выбранному секрету (значение не возвращается).

**projects** (`shell:8095`, маршрут `/api/projects*`):
`GET /api/projects` — список; `POST /api/projects` — `{mode:"empty"|"clone", …}`;
`DELETE /api/projects?slug=` — удалить (необратимо).

**power** (`power:8093`, маршруты `/api/power*`, `/api/env*`):
`GET /api/power/status` — состояние сервисов (`desktop`, `browser`,
`dsh`, `hermes`, `files`, `code`) и `health` (`starting`/`healthy`/`unhealthy`)
по Docker API; `POST /?service=&action=start|stop`
(start/stop: `desktop`, `browser`, `dsh`, `hermes`), `POST /sleep`, `GET /api/env`,
`POST /api/env/batch` — пакетная запись `.env`/`.env.global` без применения,
`POST /api/env/apply` — применить сохранённое (включая пересоздание shell/code/dsh
и Caddy); `PUT/DELETE /api/env?key=&value=` (для глобальных переменных добавь
`&scope=global`) — старый API, пишет и сразу применяет.

## CLI

В образе есть `agentport` — CLI агентского доступа и обёртка над sessions API:

```sh
agentport status
agentport start codex
agentport wait codex --for done --timeout 600   # ждать завершения хода
agentport wait codex --for exit                 # ждать выхода процесса
agentport capture codex --lines 80
agentport send codex --text "fix the tests"
agentport send codex --key ctrl-c
agentport watch                                 # SSE-поток статусов

agentport open https://example.com              # общий Chromium
agentport browser tabs --json
agentport screenshot /workspace/shot.png        # по умолчанию /workspace/agentport-screenshot.png
agentport notify "Нужно проверить результат" --title codex
agentport panel open claude --project my-app    # показать в открытом workspace
agentport panel focus codex
agentport project open my-app
agentport upload ./report.pdf
agentport capabilities                          # JSON с возможностями
agentport skill                                 # инструкция для агента
```

`agentport` также устанавливается как skill с именем `agentport` для Claude Code, Codex, OpenCode и DeepSeek Harness (симлинки из `/etc/agentport/skills/agentport` в домашние каталоги агентов создаются при старте shell). Полный текст всегда доступен командой `agentport skill`. Панели и страницы проектов доставляются в уже открытый workspace по SSE; если пользователь может быть не в портале, используй `agentport notify`.

Изнутри контейнера API — `http://127.0.0.1:8092/api/sessions`; снаружи:
`AGENTPORT_API=https://DOMAIN/api/sessions agentport status`.

## Диагностика

- **Сертификат/CA в браузере** — см. «Сертификат (локальный CA)». Быстро: `make check-cert` на машине с браузером; `certutil -L -d sql:$HOME/snap/chromium/current/.pki/nssdb | grep -i agentport` (ожидаемо `C,,`). В новых Chromium нет `chrome://settings/certificates`.
- **порты 80/443 заняты при установке** — их держит старый agentport или другой сервис. Посмотри `make ports` (процессы и контейнеры) или `docker ps` / `ss -ltnp`. В интерактивной установке при занятых портах установщик покажет владельцев и предложит остановить контейнеры (y/N). Старый agentport останови: `docker compose -p <project> down` (или `docker stop <имя>`); `FORCE=1 ./install.sh` (или `--force`) остановит старые agentport-контейнеры, но чужие сервисы не трогает.
- **вход не в теме / голый Authelia** — Caddy/auth-proxy не перечитали `Caddyfile`/`nginx.conf` (bind-mount). Пересоздай: `docker compose up -d --force-recreate --no-deps caddy auth-proxy authelia`; проверь `make check-auth`. Если в `Caddyfile` нет `reverse_proxy auth-proxy` — установка старая, нужен `./install.sh --upgrade`.
- **2FA перестала работать после `--force`** — старый TOTP был зашифрован прежним `STORAGE_KEY`; после переустановки ключ сменился, и база не читается. Сбрось: `make reset-2fa` (сделает бэкап `db.sqlite3`) и привяжи 2FA заново. Начиная с этой версии `--force` **сохраняет** ключ, если `authelia/db.sqlite3` на месте.
- **`/env.html` не применяет изменения** — нажми «Применить всё заново» (кнопка «Сохранить изменения» только пишет файлы). Если применение не прошло, `check-env` мог остановить (пустой обязательный ключ) или образ не скачался: смотри `docker compose logs power` и `.env-apply.log`; для сборки — `--build`.
- **Hermes не открывается** — по умолчанию выключен: `HERMES=1` в `/env.html` или `./install.sh --with-hermes`; проверь `docker compose --profile hermes ps`.
- **образы не скачиваются / нужна сборка** — GHCR недоступен: `./install.sh --build` или `BUILD=1 ./update.sh`; проверь `docker compose pull`.
- **`gui.DOMAIN refused to connect` (в локальном HTTP-режиме — `localhost:GUI_PORT`)** — рабочий стол или браузер не установлены/остановлены. Проверь `docker compose --profile gui ps`; включить: `docker compose --profile gui up -d desktop browser` (готовый образ; `--build` — если собираешь сам) или переустановить с `--with-gui`. При `GUI=0` портал инструменты GUI не показывает.
- **GUI не встраивается в workspace** — iframe не даёт принять предупреждение о сертификате. Сначала «Сертификат (локальный CA)», `make check-cert`; если TLS в порядке, пересоздай Caddy (`docker compose up -d caddy`) — он снимает `X-Frame-Options` и CSP с встроенных сервисов. Либо открой сервис кнопкой «↗ В новой вкладке».
- **`git pull`: `Permission denied` / файлы принадлежат root** — установка, `reset-2fa` или редактор работали под sudo. Выполни `make fix-perms` (вернёт владельца), затем `git pull`. Не запускай `git`, редактор и правку файлов под sudo; `./install.sh`/`./update.sh` сами повышают права только там, где нужно, и в конце возвращают владельца.
- **`docker compose`: «variable is not set»** — нет `.env` или запускаешь не из каталога проекта. Запусти `./install.sh` (создаст `.env`) или `./scripts/migrate.sh` (дополнит существующий), проверь `./scripts/check-env.sh`. `make` на голой Ubuntu ставится отдельно (`sudo apt install make`); команды можно запускать и напрямую.
- **нет QR при регистрации TOTP** — шаг с кодом в Authelia 4.39 не пропускается. Код не на почту, а в `authelia/notifications.txt` (`./scripts/2fa-code.sh`). После ввода кода появится QR. Если файла нет — `docker compose logs authelia --tail=30` и `docker compose exec authelia sh -c 'id; ls -la /config'`.
- **статус «—»** — у агента нет хуков. Смотрите последнюю активность в workspace; для Codex проверьте `notify` в `~/.codex/config.toml` (`["agentport-status", "done"]`).
- **push не приходит** — разрешите уведомления (🔔), `shell` должен быть собран с `web-push`; проверьте `/root/.agentport/vapid.json` и `docker compose logs shell | grep -i push`.
- **restore не вернул агента** — `docker compose logs shell | grep audit` (строки `action=restore`), том `agenthome` не должен быть пересоздан.
- **PWA не предлагает установку** — нужен HTTPS (Caddy) и Chrome/Edge/Android; на iOS — вручную через «Поделиться → На экран «Домой»».
- **портал не отвечает** — `docker compose ps`, `docker compose logs --tail=40 caddy`.
- **клон проекта не работает** — проверь SSH/`gh`/`glab` на странице Git; `docker compose logs shell | grep projects`; URL `git@`/`https`/`ssh`, slug `[a-z0-9.-]`.
- **проект не появился** — каталог должен быть в `/workspace/projects`: `docker compose exec shell ls /workspace/projects`; `curl -s .../api/projects`.

## Ограничения

- один владелец, без мультитенантности;
- 5 экземпляров на CLI-инструмент (суммарно по проектам);
- проект — это каталог + правила, не sandbox: агенты в одном shell-контейнере;
- GUI только x86_64;
- Hermes — отдельный вариант образа (+~2.8 ГБ), по умолчанию выключен;
- полноценный GUI — это поток рабочего стола: печатать удобно, видео — нет.

## Лицензия

История изменений — [CHANGELOG.md](CHANGELOG.md).


[MIT](LICENSE) © Aleksandr Katrov
