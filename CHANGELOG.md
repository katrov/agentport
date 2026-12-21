# Changelog

## Unreleased

- Workspace: удалён блок «Быстрый старт» (onboarding-чек-лист) с пустого
  рабочего места; ссылки на установку PWA, уведомления и бэкапы остаются в
  «Управлении».
- VS Code: после переключения вкладки браузера портал восстанавливает последнюю
  открытую папку через `?folder=` (читает `recently.opened` из browser IndexedDB
  через мост `/__agentport/folder.html` на code-хосте); если папок ещё нет,
  открывается `/workspace`, а не пустое окно.
- Workspace: кратковременная ошибка SSE/потеря связи больше не пересоздаёт
  iframe инструментов; панель показывает заглушку поверх загруженного iframe, а
  потеря связи подтверждается API-пробой. Переключение вкладки браузера не
  сбрасывает открытый проект в VS Code.
- Образы: arm64-сборка перенесена на нативный GitHub runner
  (`ubuntu-24.04-arm`), QEMU-эмуляция Node/npm убрана из CI; в матрице образов
  сохранены `fail-fast: false` и отмена устаревших запусков (`concurrency`).
  Установка пакетов desktop повторяется до трёх раз с `apt` retries.
- Версии: Claude Code 2.1.353, Codex 0.179.0, Qwen 0.30.9, DeepSeek Harness
  0.3.0-rc.4, oh-my-pi v19.8.6, Playwright 1.66.1, open-code-review 1.14.16,
  OpenVSCode Server 1.109.5, GitHub CLI 2.108.0, GitLab CLI 1.140.0,
  Docker CLI 29.10.2, Docker Compose 5.8.1.
- Workspace: строка уведомления заменена на компактную иконку внизу сайдбара;
  по клику открывается попап с текстом уведомления и действиями, состояние
  показывается точкой-бейджем на иконке.
- Агентский интерфейс: добавлен `/api/agent/*` (`open`, `notify`, `ui`,
  `capabilities`), CLI `agentport` с командами `open`, `browser tabs`,
  `screenshot`, `notify`, `panel open|focus`, `page`, `project open`, `upload`,
  `capabilities` и `skill`; общий skill для Claude Code, Codex, OpenCode
  и DeepSeek Harness устанавливается как `agentport` из
  `/etc/agentport/skills/agentport`. Уведомления приходят по SSE и Web Push;
  открытие URL и скриншоты работают с общим Chromium без Playwright. Открытие
  панелей, страниц и проектов доставляется в уже открытый workspace, фокус
  проекта подсвечивается на странице «Проекты».
- Workspace: переключение раскладки 1/2/3/4 больше не пересоздаёт панели и не
  перезагружает iframe открытых инструментов; при уменьшении сетки занятые
  панели переносятся логически, сохраняя загруженный инструмент.
- UI: статус связи в шапке workspace теперь компактная точка без подписи;
  версия и commit перенесены на страницу «Управление» (карточка версии).
- UI/UX: в шапке workspace появились индикатор связи и версия, баннеры
  обновления/оффлайна с действиями; на странице обновления — версия/коммит,
  активные tmux-сессии, этапы бэкапа/обновления/health-check, путь к бэкапу,
  блок отката и кнопка перезагрузки. Добавлены onboarding-чек-лист первого
  запуска, автоопределение языка браузера при первом входе, мобильные вкладки
  панелей, typeahead в кастомных селектах, постоянные error/last-updated
  состояния на страницах управления и e2e UI-smoke с артефактами-скриншотами.
- Workspace: во время обновления/перезапуска shell и сервисов панель больше не
  показывает белый iframe: для CLI учитывается готовность shell, для сервисов —
  health, при потере API-соединения и ошибках SSE показывается заглушка
  «Ожидание связи с сервером…»; после восстановления iframe пересоздаётся.
- Браузер: Playwright ставится глобально по умолчанию (`npm_packages` в
  `tools.conf` и мастер установки), версия закреплена (`playwright@1.66.1`).
  Собственные браузеры Playwright не скачиваются
  (`PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1`); он подключается к общему Chromium по
  CDP через `connectOverCDP(BROWSER_CDP_URL)`. Глобальные npm-модули доступны
  скриптам через `NODE_PATH`, инструкция для агентов добавлена в
  `/workspace/AGENTS.md`.
- Инструменты: в глобальный npm-набор добавлены `@playwright/mcp@0.0.88`
  (`playwright-mcp` уже настроен на общий браузер через
  `PLAYWRIGHT_MCP_CDP_ENDPOINT`), `typescript@7.1.2` и `tsx@4.23.16`; в образ
  добавлен `yq` v4.55.1 с проверкой SHA256 для amd64/arm64. Список обновлён в
  `tools.conf.example` и мастере установки.
- Документация: основной README теперь на английском (`README.md`), русская
  версия — `README.ru.md`; переключатель языков в README, SECURITY,
  CONTRIBUTING, CODE_OF_CONDUCT и docs/*, включая `docs/index.html`. По ревью
  актуализированы Docker-allowlist (`BUILD`/`SYSTEM`), лимит Caddy 1 ГБ,
  архитектура, contributing, troubleshooting и описание текущих UI-возможностей.
- Навигация: кнопка «Назад» на внутренних страницах использует referrer и
  не вызывает history.back() внутри iframe; после перезагрузки панели она
  возвращает в «Управление», не уводя родительский workspace.
- UI: кастомные выпадающие списки вместо нативных `<select>`; внутренние
  страницы запоминают последний URL в панели (refresh и перезапуск панели
  остаются на «Диагностике»/другой странице); настройки интерфейса растянуты
  на ширину контейнера, список инструментов сделан компактнее (4 колонки).
- Интерфейс: добавлен русский/английский язык (переключатель в «Управлении»
  и «Настройках интерфейса», выбор синхронизируется через localStorage между
  вкладками/панелями). Тема теперь распространяется на сайдбар; исправлены
  светлые темы для карточек обновления/настроек, строк сервисов/диагностики,
  кнопки «Перепроверить» и поля буфера обмена.
- Логи: поиск по строкам с подсветкой, фильтр периода (5/15/60 минут, 24 часа),
  слежение с паузой и счётчик строк; API `/api/power/logs` принимает `since`.
- Живые обновления: SSE-потоки `/api/power/events` (status/services/update/backups)
  и существующий `/api/sessions/events` подключены в workspace, статус, сервисы,
  бэкапы и обновление; polling оставлен только как fallback для старых браузеров.
- Интерфейс: тема «тёмная/светлая/как в системе» (настройки интерфейса),
  быстрый переход `Ctrl+K`, закрытие модалок `Esc`, focus-trap и ARIA в
  подтверждениях, `focus-visible`, `prefers-reduced-motion`, мобильные таблицы
  и переносы строк.
- Desktop: разрешение и язык вынесены в `.env` (`DESKTOP_WIDTH`,
  `DESKTOP_HEIGHT`, `DESKTOP_LANG`) и показываются в редакторе переменных;
  по умолчанию 1280×800 и `ru_RU.UTF-8`.
- Docker: страница `/docker.html` показывает неиспользуемые образы, build cache
  и неиспользуемые тома с оценкой освобождаемого места; добавлены очистка
  неиспользуемых образов/build cache и удаление только явно выбранных томов
  (RefCount=0). Для этого docker-proxy разрешает `BUILD`/`SYSTEM`.
- Обновление: helper теперь делает бэкап перед обновлением, после `update.sh`
  проверяет здоровье критических сервисов (`scripts/update-health.sh`), а при
  ошибке откатывает репозиторий, конфиги из бэкапа и предыдущие image ID и
  пересоздаёт сервисы. Данные volume'ов автоматически не восстанавливаются.
- Desktop: язык интерфейса по умолчанию — русский (`LANG/LC_ALL=ru_RU.UTF-8`,
  `LANGUAGE=ru:en`, `chromium-l10n`); разрешение по умолчанию уменьшено до
  1280×800 и зафиксировано (`SELKIES_MANUAL_RESOLUTION=true`,
  `SELKIES_ENABLE_RESIZE=false`).
- Desktop: образ переведён с полного `linuxserver/webtop:debian-xfce` на
  `baseimage-selkies` + минимальный XFCE (панель, сессия, настройки, Thunar,
  Chromium). Убраны atril, mousepad, ristretto, xarchiver, pavucontrol,
  xfce4-taskmanager, screenshooter, xterm/xfce4-terminal/foot/x11-apps и
  build-essential/pkg-config/git-lfs; образ должен стать заметно легче.
- 2FA: убрана кнопка «Enter Authelia» из инструкции; команды в карточке
  «Если телефона нет рядом» переносятся по строкам и больше не создают
  горизонтальный скролл на странице.
- Интерфейс: в «Настройках интерфейса» вернулась пометка «не установлен» для
  отсутствующих CLI (по `/api/sessions`, с кешем в браузере). Сайдбар теперь
  применяет скрытые и отсутствующие инструменты до первой отрисовки — иконки
  больше не появляются все сразу и не пропадают после загрузки.
- Docker: на странице `/docker.html` появился список контейнеров проекта
  (сервис, состояние, образ, размер, дата). Осиротевшие контейнеры (сервис
  отсутствует в текущем compose) помечаются; можно удалить выбранные
  остановленные контейнеры или все осиротевшие. Запущенные контейнеры
  удалить нельзя; если API power старый или остановленных контейнеров нет,
  страница прямо об этом сообщает, а не показывает вечную загрузку.
- Workspace: для служебных страниц без сервиса (Проекты, Управление, Git)
  скрыта плашка «остановлено» и кнопки «открыть в новой вкладке» / «закрыть
  панель» — они не являются запускаемыми сервисами.
- Workspace: шапка собрана в три зоны — слева заголовок и кнопка скрытия
  сайдбара, по центру переключатель раскладки (1/2/3/4), справа кнопки-иконки
  и плашка «запущено · работает»; убрана полоска после заголовка (`h2::after`).
- Интерфейс: настройки сайдбара перенесены из модалки в раздел
  «Управление → Настройки интерфейса» (`/interface.html`); кнопка ⚙ из
  сайдбара удалена. Скрытые инструменты синхронизируются между открытыми
  вкладками через `storage`-событие.
- Обновление по кнопке: на странице «Обновление системы» (`/update.html`)
  можно запустить `git pull` + `update.sh` из портала. Обновление выполняет
  отдельный helper-контейнер, переживающий пересоздание `power`, пишет лог/код
  возврата и защищает активные tmux-сессии; чекбокс включает принудительный
  перезапуск. Helper обновляет и сам код обновления (`git pull` + новый
  `update.sh`).
- Обновление: `update.sh` теперь сначала поднимает якорь `agent-net` и
  переподключает к нему существующий под (`pod-sync`), и только затем
  поднимает остальные сервисы. После обновления образа `agent-net` больше не
  возникает каскад «shell в старом namespace → cli-proxy unhealthy → caddy
  dependency failed».
- Shell: tmux обновлён с 3.3a (Debian bookworm) до 3.8a с поддержкой
  синхронизированного вывода (DECSET 2026). Это убирает мерцание TUI и
  «прыгающий» курсор в Cursor/Claude-агентах при потоковом выводе.
- Workspace: в свёрнутом сайдбаре запущенные сессии теперь доступны через
  всплывающий список при наведении на инструмент; на тач-устройствах список
  открывается тапом по иконке, внутри можно выбрать сессию, завершить её или
  создать новый экземпляр.
- Проекты: на странице «Проекты» добавлена загрузка проекта с диска хоста —
  можно выбрать папку (заливается файлами через `PUT /api/projects/upload-file`)
  или `.zip` (через `PUT /api/projects/upload`); финализация и правила —
  `POST /api/projects/upload-finish`. Всё с проверкой slug и защитой от path
  traversal; лимит тела для загрузки поднят до 1 ГБ в Caddy.

- Надёжность/качество: аудит теперь пишется в persistent volume `auditlog`
  (`/var/log/agentport/audit.log`) и переживает пересоздание контейнеров;
  добавлены `/healthz` у API и глубокий healthcheck `power` (Docker-proxy,
  диск), healthcheck API в shell и healthcheck `docker-proxy`; бэкапы получают
  `SHA256SUMS`, `restore.sh` проверяет суммы до восстановления; e2e запускается
  и на push в `main`; CI получил coverage-гейт (44%), mypy для API и общий
  `shared/agentport_http.py` с проверками Origin/аудитом.

- Безопасность: Caddy удаляет клиентские `Remote-*` до `forward_auth`, а API
  проверяют `Origin`/`Sec-Fetch-Site`; код в `power` перекрыт read-only
  маунтами; upstream-образы закреплены digest'ами; версии CLI-агентов,
  `web-push`, tmux-плагинов и `ttyd` (SHA256) зафиксированы; e2e использует
  `package-lock.json`/`npm ci`; CI-инструменты закреплены, добавлены gitleaks,
  SARIF-выгрузка Trivy и сканирование собственных образов; Dependabot ведёт
  npm/docker/docker-compose. Модель угроз в `SECURITY.md` и `docs/SECURITY.md`
  приведена в соответствие с текущим стеком; остаточный риск Docker API у
  `power` и локальные бэкапы без шифрования описаны явно.

- Терминал: добавлена кнопка **«Выделять»** в шапке CLI-панели. Она отключает
  режим мыши tmux для текущей сессии, чтобы можно было выделять и копировать
  текст мышью в браузере (обычно после этого Ctrl+Shift+C / Cmd+C). Без
  переключения работает Shift+перетаскивание. Состояние режима отдаётся в
  `/api/sessions` и меняется через `POST /api/sessions/mouse`.

- Сайдбар workspace: добавлена маленькая кнопка ⚙ настроек сайдбара. В модалке
  можно скрыть неиспользуемые CLI-инструменты и GUI-приложения; пустые группы
  сворачиваются. Выбор хранится в localStorage браузера
  (`agentport:ws-hidden-tools`), а «Управление» и «Проекты» остаются видимыми.

- Управление/обслуживание: добавлены страницы и API для обслуживания портала:
  - **Диагностика** (`/diagnostics.html`, `/api/power/diagnostics`) — проверки
    Docker API, compose-конфига, `.env`, ожидаемых контейнеров и healthcheck,
    VPN-режима, диска; вывод можно скопировать. Хост-проверки (CA/hosts/порты)
    по-прежнему запускаются через `./scripts/doctor.sh` на хосте.
  - **Бэкапы** (`/backups.html`) — запуск `backup.sh` в фоне, список бэкапов с
    размерами файлов, скачивание отдельных файлов и удаление старого бэкапа.
    В образ power добавлен `jq`; восстановление остаётся ручным через
    `CONFIRM=1 ./restore.sh backups/<имя>`.
  - **Сервисы и питание** (`/services.html`, `/api/power/services`) — все
    контейнеры проекта с состоянием/healthcheck/числом рестартов, действия
    start/stop/restart для `desktop`, `browser`, `dsh`, `hermes`, расписание
    автосна и кнопка «Усыпить сейчас».
  - **Уведомления** (`/notifications.html`) — диагностика браузера и сервера
    (`/api/push/status`: VAPID, подписки, sender), включение/отписка, локальный
    тест и тест Web Push (`/api/push/test`) с очисткой мёртвых подписок.
  - **Сеть и сертификаты** (`/network.html`, `/api/power/network`) — домены и
    URL, сертификаты по хостам (subject/issuer/срок), локальный CA, сети Docker
    и состояние VPN-режима с сервисами/DNS из `compose.vpn.yaml`.
  - **Docker и диск** (`/docker.html`, `/api/power/docker`) — занятое место,
    счётчики контейнеров/образов/томов/сетей, размеры томов и безопасная очистка
    dangling-образов (`/api/power/cleanup?action=images`).
  - **Быстрые операции** (`/ops.html`) — восстановление сессий, перезапуск
    Caddy и shell через Docker API, быстрые ссылки; в логах контейнера появилась
    кнопка скачивания.

- Cursor Agent: Cursor CLI обновлён до `2026.12.15-99da7c2`. Старые копии из
  `~/.local/bin` и volume больше не перекрывают образ: PATH и wrapper выбирают
  каноническую команду `/usr/local/bin/cursor-agent`, а wrapper всегда
  запускает CLI из `/opt/cursor-agent`. В контейнере
  логин хранит токены в файле (`AGENT_CLI_CREDENTIAL_STORE=file`); launcher
  также учитывает `CURSOR_API_KEY`/`CURSOR_AUTH_TOKEN` и legacy auth-файл.

- Документация: README и лендинг показывают актуальный workspace и страницу
  «Управление»; убраны устаревшие описания карточек/плиток, уточнён состав
  «Управления», а «Проекты» указаны отдельным пунктом сайдбара.

- Агентский под: shell, DSH, Hermes и VS Code теперь используют один образ,
  общий `agenthome`, общий network namespace и общий PID namespace (якорь
  `agent-net`). `localhost`-серверы, запущенные в любом из них, доступны
  остальным и общему браузеру; `tmux ls`/`ps` видят все инструменты, CLI-логины
  и хуки общие. VS Code перенесён в образ shell и работает от root с
  `HOME=/root`; его данные остаются в `codehome`. Браузер подключён к сети пода,
  CDP для агентов — `http://127.0.0.1:9222`, мост `browser-cdp` остался для
  desktop/Caddy. Данные старых томов `dshhome`/`hermeshome` переносятся в
  `agenthome` при старте. Selkies браузера переведён на высокие порты
  `33100/33101`, чтобы не занимать типичные порты dev-серверов; SSH-публикация
  и DNS VPN переехали на `agent-net`; кодовые порты Caddy/cli-proxy обновлены.

- Shell: перед ttyd добавлен nginx-прокси `cli-proxy`, который отключает
  системное контекстное меню браузера при правом клике в терминале; событие
  доходит до tmux/CLI-агента.

- Проекты: клон репозитория теперь полный (все ветки и история) вместо
  `--depth 1`; slug из имени репозитория может содержать точку (`katrov.dev`).

- UI управления: все страницы раздела приведены к одной ширине контента
  (980px, как у «Логов контейнеров»): 2FA, буфер обмена, Git/SSH, статус,
  переменные окружения, проекты и логи.

- UI workspace: пункт «Git и SSH» убран из сайдбара; доступ к разделу остался
  через отдельную плашку на странице «Управление».

- UI workspace: сайдбар сворачивается в два шага — сначала до иконок, затем
  полностью, оставляя узкую полоску; при наведении на полоску поверх контента
  показывается урезанная панель инструментов. Разворот также двухступенчатый,
  состояние хранится в localStorage.

- UI workspace: из сайдбара убраны поиск, логотип и надпись «agentport», а
  также пользователь «admin» (текущий пользователь показывается на экране
  «Управление» через `/api/whoami`). Кнопка сворачивания сайдбара перенесена в
  шапку и переворачивается (chevron), когда сайдбар скрыт. Терминалы и
  приложения сортируются перетаскиванием (мышь/палец), порядок хранится в
  localStorage.

- UI/модалки: нативные `confirm()`/`alert()` заменены на модальные диалоги
  (`window.agentportConfirm`); подтверждения удаления сессии/переменной/проекта
  и перевыпуска SSH-ключа больше не используют браузерные диалоги.

- UI/статусы: панель приложения показывает живой статус сервиса («запуск»,
  «перезапуск», «недоступен») с кнопкой «Перезагрузить» вместо белого экрана;
  смена статусов сервисов сопровождается toast-уведомлениями.

- Файловый менеджер: исправлена ошибка «Cannot create folder … Invalid status 500» —
  сервису `files` (dufs) возвращены capabilities `DAC_OVERRIDE`/`CHOWN`/`FOWNER`,
  чтобы он мог писать в общую `/workspace` независимо от владельца (root/uid 1000).

- Workspace: общая `/workspace` больше не переприсваивается `code-init` только
  uid 1000; доступ и для root-инструментов, и для GUI/uid 1000 обеспечивается ACL.

- Платформы: полностью удалена поддержка Windows из кода и CI (`platform.sh`,
  `trust-ca`, `install`, compat-матрица GitHub Actions); поддерживаются
  Linux/WSL/macOS.

- Сеть: из compose убрано автоматическое пробрасывание прокси хоста
  (`HTTP_PROXY` и т.п.) в контейнеры; доступ к VPN/прокси настраивается вручную
  через `/env.html` (`.env.global`) или `./vpn.sh`.

- Управление: добавлена страница «Логи контейнеров» (`/logs.html`) с выбором
  контейнера, кнопками «Подгрузить»/«Обновить» и ссылкой назад к управлению;
  API `/api/power/containers` и `/api/power/logs` через docker-socket-proxy.

- Установщик: мастер умеет ставить глобальные npm-пакеты (по умолчанию `revdeck`
  и `@alibaba-group/open-code-review`) и разрешает добавить дополнительные;
  список хранится в `tools.conf` (`npm_packages=`).

- Агенты: исправлен запуск `cursor-agent` и `gigachat` — инструменты ставятся в
  `/opt`, а не в `/root` (volume `agenthome` перекрывал `/root` в рантайме).
  Для инструментов с обязательными кредами (`gigachat`) портал показывает, чего
  не хватает для старта, вместо «exited»-терминала.

- Git/SSH: общий SSH-ключ теперь доступен не только в CLI, VS Code и GUI,
  но и в контейнерах `dsh`, `hermes` и `browser` — общий volume `sshkeys`
  смонтирован в их домашние каталоги.

- Env: применение переменных из `/env.html` снова работает — для docker
  CLI/Compose `DOCKER_HOST` из `http://docker-proxy:2375` переводится в
  `tcp://docker-proxy:2375` (раньше `docker compose` падал с
  `invalid bind address format`).

- Env: глобальная переменная, добавленная в «Переменные окружения»,
  теперь применяется во все контейнеры, включая `shell` (агенты), — сервисы
  пересоздаются с `--force-recreate`, tmux-сессии восстанавливаются автоматически.
  Раньше содержимое `.env.global` не подхватывалось запущенными контейнерами.

- Git/SSH: GitHub и GitLab теперь могут быть несколькими хостами, у каждого —
  свой токен. На странице «Git · SSH» для каждого провайдера добавляются/удаляются
  хосты (`/api/git/hosts`), токен вводится отдельно для хоста
  (`gh/glab auth login --hostname`), GitHub-хосты поддерживают device-code.
  Список хостов хранится в `~/.agentport/git-hosts.json`, значение из `.env`
  (`GH_HOST`/`GLAB_HOST`) всегда остаётся хостом по умолчанию.

- Workspace и браузер: `workspace` смонтирован единообразно как `/workspace`
  во всех пользовательских сервисах (`shell`, `desktop`, `browser`, `files`,
  `hermes`, `code`, `dsh`); VS Code (`code`) открывает `/workspace` по умолчанию,
  файловый менеджер dufs тоже отдаёт `/workspace`. В корне `/workspace` при
  старте shell создаются `AGENTS.md` и `CLAUDE.md` (`@AGENTS.md`) с подсказками
  об общей папке и общем браузере (`open-url`, `BROWSER_CDP_URL`).

- macOS/портируемость: проверка занятости портов в `install.sh` и
  `scripts/ports.sh` больше не зависит от `ss` — добавлен fallback через
  `lsof`. Исправлены `agentport_uid_home` (принимает и имя, и uid на macOS)
  и `agentport_nss_trust` (убран GNU `xargs -r`), проверка DNS через
  `agentport_host_ip`, а `df -Pk` заменён на портируемый `df -k`.

- power: Compose-проект определяется по метке собственного контейнера
  (`com.docker.compose.project`), а не только по `COMPOSE_PROJECT` — кнопки
  питания снова находят контейнеры, даже если стек запущен с другим
  project name. Ошибки разделены: «Docker API недоступен» (docker-proxy) и
  «container <service> not found (project ...)».

- VPN: автоматическое определение и применение VPN-режима убрано из
  `install.sh`, `scripts/migrate.sh` и `update.sh`. Установка и обычные
  обновления больше не зависят от VPN и не подхватывают унаследованный
  `compose.vpn.yaml` (старый `AGENTPORT_VPN_AUTO` удаляется из `.env`).
  После подключения VPN настройки применяет отдельная команда `./vpn.sh`
  (DNS VPN, `compose.vpn.yaml`, перенос сетей и пересоздание контейнеров),
  отключение — `./vpn.sh --off`.

- auth-proxy: nginx резолвит `authelia` на каждом запросе через Docker DNS
  (не падает, если после пересоздания сетей сервис ещё не появился), healthcheck
  проверяет локальный `/brand/custom.css`, а сам `auth-proxy` стартует только
  после `authelia: service_healthy`. Это устраняет сбой запуска стека
  `dependency failed to start: container ... auth-proxy is unhealthy`.

- Переменные в UI: в `/env.html` можно добавить произвольную глобальную
  переменную; она хранится в `.env.global` и через `env_file` попадает в
  контейнеры `shell`, `desktop`, `browser`, `files`, `hermes`, `code`, `dsh`.
  Файл создаётся install/migrate, имеет права 600, исключён из git и входит
  в бэкап. Для CLI переменная применится после пересоздания `shell`.

- Полностью удалён GUI Antigravity: плитка и сервис `antigravity`, маршрут
  `/antigravity/`, том `antigravityhome`, single-app-скрипты, установка IDE
  в `desktop`-образ, переменная `WITH_IDES` и связанные настройки/документация.
  Antigravity CLI (`agy`) остаётся. При обновлении старый контейнер удаляется
  как orphan (`--remove-orphans`).

- Портал: при выключении и включении приложения показывается индикация
  действия — кнопка питания переходит в «Выключение…»/«Включение…» и
  блокируется, бейдж показывает процесс, а панели сервиса — тёмный оверлей
  «Выключение …»/«Запуск …». Состояние снимается по фактическому статусу
  контейнера или tmux-сессии.

- Портал: после включения сервиса панель ждёт окончания его healthcheck
  (`health: starting` в `/api/power/status`) и показывает «Запуск…» вместо
  `iframe`; это убирает белый экран после выключения/включения и при заходе
  в ещё стартующее приложение. `/api/power/status` теперь отдаёт карту `health`.

- Портал: при открытии или перезагрузке панели показывается тёмный оверлей
  с индикатором загрузки вместо белого экрана `iframe`; оверлей скрывается
  после загрузки страницы.

- Убран GUI Cursor: из раздела «Приложения» пропала плитка Cursor, из
  desktop-образа удалена установка Cursor IDE и её запуск через
  `app-launcher`, из портала — иконка Cursor. Cursor остаётся только как CLI
  (`cursor-agent`). Remote SSH описан как общая функция (VS Code и другие
  SSH-клиенты), упоминания GUI Cursor убраны из документации и мастера
  установки.

- Браузер: плитка «Браузер» теперь открывает отдельный контейнер Chromium
  (`lscr.io/linuxserver/chromium`, Selkies single-app) по пути `/browser/` на
  GUI-хосте, без XFCE-рабочего стола. Добавлены сервис `browser` в профиле
  `gui`, том `browserhome` и общий `/workspace`; статус виден в
  `/api/power/status`, работает питание и автосон. Включён CDP
  (`--remote-debugging-port=9222`): Chrome слушает только loopback; внутренний
  nginx-мост `browser-cdp` публикует `browser:9223` в `net_front`, подменяет
  `Host` и возвращаемые WebSocket-URL. Для `shell` Caddy слушает внутренний
  `:9223`; `BROWSER_CDP_URL` задан агентским контейнерам. `open-url` и обёртка
  `xdg-open` на рабочем столе открывают ссылки в общем браузере, с fallback на
  Chromium рабочего стола.

- Портал: кнопка «Перезапустить панель» снова перезагружает инструмент.
  Раньше она выставляла `iframe.src = about:blank`, а `wsOpenTool` не менял
  `src` уже существующего iframe — панель оставалась белой. Теперь iframe
  пересоздаётся с тем же инструментом, сессией и проектом.

- Проекты: у карточки проекта убрана кнопка «Открыть», которая вела на
  `/?app=cli:claude` и открывала портал с сайдбаром внутри панели (вложенный
  сайдбар). Остались «Файлы» и «Удалить».

- Docker: агентские контейнеры (`shell`, `desktop`, `browser`, `hermes`, `code`, `dsh`)
  теперь резолвят `host.docker.internal` через `host-gateway` — это нужно для
  HTTP(S)-прокси на хосте.

- VPN на macOS/Docker Desktop и Linux: `scripts/vpn-setup.sh` при `./update.sh`
  и `./install.sh` находит DNS-серверы VPN (на macOS через `scutil`/`route`, на
  Linux через `resolvectl`/`/etc/resolv.conf` и `ip route get`) и локально
  генерирует `compose.vpn.yaml` (файл в `.gitignore`). Агентские контейнеры
  получают DNS VPN и публичный fallback, а сети agentport переносятся в
  `198.18.0.0/15` (при пересечении — `198.19` или `100.64.252.0/22`), чтобы
  Docker-мост не перехватывал внутренние адреса. `update.sh` пересоздаёт сети
  при смене подсетей; отключается через `AGENTPORT_VPN_AUTO=0`.
  `scripts/migrate.sh` теперь сохраняет дополнительные compose-файлы
  (`compose.ssh.yaml` и т.п.) при переключении localhost/public и сам
  подключает сгенерированный `compose.vpn.yaml`.

- Cursor CLI: команда `cursor-agent` снова доступна после обновления образа.
  Установленная версия живёт в volume `agenthome`, а symlink из образа после
  апдейта указывал на новую версию, которой в volume нет; из-за этого Cursor
  Agent пропадал из секции «Терминал» после перезагрузки страницы. Добавлена
  обёртка, выбирающая последнюю реально установленную версию, и починка битых
  ссылок при старте shell.

- Портал: кнопки в шапке workspace (меню, 1–4, «Вывод», «Файл»,
  «Выключить», «В новой вкладке») приведены к одной высоте 26 px, как у
  кнопок 1–4; раньше они были разной высоты и «прыгали».

- Портал: состояние приложений (`desktop`, `browser`, `dsh`, `hermes`, `files`, `code`) теперь
  берётся из `GET /api/power/status` (Docker API в контейнере `power`), а не из
  `sessions/api.py`. Раньше `shell` не мог достучаться до сервисов в сети
  `net_front`, поэтому все приложения считались выключенными и открывались
  только в новой вкладке. Убраны нерабочие поля `services` из `/api/sessions`
  и `/api/sys`; добавлен `services_status()` в `power/api.py`.

- Общий workspace: контейнеры `dsh` и `hermes` теперь монтируют том `workspace`
  в `/workspace`, поэтому DeepSeek Harness и Hermes видят те же проекты
  (`/workspace/projects`), что и CLI-агенты, VS Code, GUI и файловый менеджер.
  Hermes по умолчанию работает в этом каталоге (`terminal.cwd`). Раньше
  `/workspace` в этих контейнерах был пустым каталогом образа.

- Git по SSH в агентских контейнерах: пустой `GIT_SSH_COMMAND` больше не
  передаётся в окружение — из-за него git падал с
  `cannot run : No such file or directory`. Если переменная не задана в `.env`,
  используется `ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new`.

- Git под VPN: `shell` теперь получает `GH_HOST`, `GLAB_HOST`,
  `GIT_SSH_COMMAND` и `HTTP(S)_PROXY`/`NO_PROXY` из `.env`; SSH-конфиг
  использует `StrictHostKeyChecking accept-new` для любого хоста. В ошибку
  клонирования добавлена подсказка про VPN/Docker и нестандартный SSH-порт.
  Прокси-переменные (включая `ALL_PROXY` и lowercase-варианты) теперь
  пробрасываются во все агентские контейнеры: `shell`, `code`, `desktop`,
  `browser`, `dsh`, `hermes`.

- SSH-ключ из раздела «Git и SSH» теперь общий для `shell`, `code` (VS Code)
  и `desktop` (GUI): ключ синхронизируется в общий том и
  монтируется в их `~/.ssh` с правами uid/gid 1000. Для `github.com`/`gitlab.com` добавлен
  `StrictHostKeyChecking accept-new`, а клонирование проектов запускает git
  в batch-режиме без интерактивных SSH-запросов.

- Проекты: ошибка клонирования/создания больше не оставляет модалку
  «зависшей» — показывается текст ошибки прямо в модалке, кнопка снова
  доступна, у клиентского запроса есть таймаут. Общий `ui.js` показывает
  снекбар при сетевых ошибках и ответах 4xx/5xx для всех API-действий;
  заодно добавлены пропущенные `X-Agentport`-заголовки у сохранения env,
  push-подписки, входа по токену и управления сессиями из workspace.

- UI обновляется после `git pull`/обновления стека: service worker переведён
  с cache-first на network-first (кеш `agentport-v3`, старые кеши удаляются
  при активации), а статика портала отдаётся Caddy с `Cache-Control: no-cache`.
  Раньше закэшированные `index.js`/CSS перекрывали новые файлы.

- Caddy: `/api/sys`, `/api/clipboard`, `/api/push/*` и `/api/status` теперь
  проксируются в `shell:8092` (раньше уходили в static file_server и давали
  404) — страница «Статус сервера», буфер обмена и Web Push заработали.
  В «Управлении» исправлен путь VAPID-ключа (`/api/push/key`) и чтение
  `key`/`publicKey` в ответе.

- Портал: со страницы «Проекты» убрана кнопка «← Портал»; внутренние
  страницы «Управления» (2FA, буфер обмена, переменные, Git/SSH) переведены
  с общей card-grid вёрстки `<main class="wrap grid">` на обычную
  одноколоночную — таблицы и карточки снова занимают всю ширину.

- Портал: исправлена «зависающая» модалка выбора проекта. Она была вынесена
  за пределы `#workspace-view` (CSS `[hidden]` не срабатывал) и оказывалась
  на экране сразу при загрузке; `index.js` при этом выполнялся раньше её
  разметки и не успевал навесить закрытие по ×/Отмена/клику вне окна.
  Модалка перенесена внутрь workspace-view, скрипты — после разметки,
  добавлено `.ws-modal[hidden] { display: none }` и регрессионный тест.

- Локальный режим (`./install.sh --local` и вариант мастера «Только этот
  компьютер») теперь работает как HTTP на портах `localhost` (по умолчанию
  `8080–8086`), без TLS, `/etc/hosts`, локального CA и входа Authelia. Порты
  публикуются только на `127.0.0.1`; `COMPOSE_FILE` выбирает
  `compose.public.yaml` или `compose.localhost.yaml`. Authelia и 2FA остаются
  в публичном и сетевом HTTPS-режимах. `portal/hosts.js` теперь содержит
  полные URL сервисов.

- macOS: `trust-local-ca.sh --system` добавляет CA в **Keychain**
  (`security add-trusted-cert`); раньше не было macOS-ветки и сертификат не применялся.

- Authelia healthcheck: GET вместо HEAD (`--spider` давал 405), `start_period: 90s`
  (миграция SQLite), `retries: 5`.

- `install.sh` под `sudo`: `.env` и `authelia/` возвращаются пользователю (иначе
  Authelia не читает конфиг/пишет БД и unhealthy).

- macOS: `power` монтирует каталог репозитория (а не отдельный `.env`) — file-bind-mount
  на Docker Desktop падал (`mkdir .env: permission denied`).
- `desktop` закреплён на `linux/amd64` (образ без arm64-манифеста).

- macOS: предупреждение, если репозиторий в `~/Desktop`/`~/Documents`/`~/Downloads`
  (Docker Desktop TCC → bind-mount `.env` падает с permission denied).

- `install.sh`: загрузка образов с 3 ретраями (сетевые сбои Docker Hub/EOF).

- argon2-хеш пароля генерируется образом `authelia` (`crypto hash generate`),
  а не `alpine`+`apk` (в Alpine пакет в community → падало).

- macOS: скрипты грузят `lib/platform.sh` через `BASH_SOURCE` (раньше `source`
  из `install.sh` ломал `$0` → `lib/platform.sh: No such file`).

- Release: `VERSION` 0.1.0, семвер-теги образов (`vX.Y.Z`) через metadata-action,
  `provenance: true` + SBOM (buildx attestations); GitHub Actions запинены по SHA.

- E2E на PR + интеграционные тесты через Caddy/Authelia (защита API, логин,
  sessions, CSRF, projects).
- `code` переведён на non-root (1000:1000) с one-shot `code-init` (chown
  workspace/codehome); workspace доступен UID 1000 через ACL.

- macOS-hardening: портативные обёртки (`sed -i`, `stat`, `getent`, `nproc`,
  `readlink`, `xargs -r`, `sha256sum`) в `scripts/lib/platform.sh`; заменены
  GNU-измы в скриптах; shellcheck на macOS в CI; README фиксирует beta-статус.

- macOS/Apple Silicon: multi-arch образы `shell`, `shell-hermes`, `power`
  (linux/amd64 + linux/arm64); `desktop` — amd64 (IDEs x64), webtop — multi-arch.

- API: rate limit (60/мин power/git/projects, 300/мин sessions) и HTTP-таймаут 15s;
  превышение — 429.

- `power` больше не монтирует raw `docker.sock`: добавлен `docker-socket-proxy`
  с allowlist (containers/start/stop/images/networks/volumes, без exec/build/swarm).
  `power` ходит к Docker по HTTP, compose для env apply — через тот же proxy.

- Authelia DB перенесена в named volume `authelia_data` (`/data/db.sqlite3`);
  `migrate.sh` переносит старую базу; backup — `sqlite3 .backup` (консистентно),
  restore возвращает её в volume; добавлен restore-тест.

- Безопасность: CSRF-заголовок `X-Agentport: 1` для мутирующих API, аудит
  действий (`/var/log/agentport-audit.log`), `SameSite=Lax` у сессии Authelia.

- Документация актуализирована (проекты, сети, power, тесты 28); в README
  оставлен только главный скриншот workspace.

- Раздел «Проекты»: страница `/projects.html`, API `/api/projects`
  (список/создание/клонирование/удаление), клон из git, пустой проект,
  авто-обнаружение существующих папок.

- Проекты: каталог `/workspace/projects` создаётся при старте shell, в
  `project_list` и `agent-launcher` (на пустом volume его не было).

- UI: модалка выбора проекта — карточки с иконкой/путём/числом сессий,
  «Без проекта», закрытие ×, анимация, мобильная раскладка.

- Проекты: выбор проекта **для каждого экземпляра** (модалка при запуске),
  а не глобально; `workspace/projects/<slug>`, правила `AGENTS.md`/`CLAUDE.md`,
  `.env.project`, cwd агента, tmux `@project`; проект в панели/чипах/URL.

- Лимит **5 экземпляров на CLI-инструмент**: UI (кнопка «＋» гаснет), API (409),
  agent-launcher (отказывает 6-му). 

- Несколько экземпляров CLI-агентов: второй `?arg` (claude-2), «＋» и чипы сессий
  в сайдбаре, kill, сохранение панелей; sessions API принимает имена экземпляров.

- Безопасность: сегментация сетей (edge/front/auth/power), shell изолирован от
  Authelia/files/code; power без монтирования всего репозитория + лимиты/healthcheck;
  code/files caps; caddy ждёт healthy-зависимости.

- Платформы: `scripts/lib/platform.sh` (Linux/WSL/macOS/Windows), `doctor`,
  CA в Keychain/certutil, hosts через PowerShell, `compat` CI.
- Качество: ruff/JS/actionlint/pre-commit/dependabot; `tests/test_portal_js.py`.
- Портал: `index.css`/`index.js` вынесены из HTML; общий `components.css`
  (app.css/index.css импортируют его), `tokens.css`.
- Security: power/caddy `no-new-privileges`+`cap_drop`; Caddy body 25MB;
  `.env` 600; бэкапы `umask 077`/600; `docs/SECURITY.md`.
- E2E: `tests/e2e` + фикстуры Authelia/hosts и workflow `e2e.yml`.
- Терминал: `prefix /` и `prefix ?` (поиск вперёд/назад), `↻` панели,
  `Ctrl+W`, `Ctrl+1..4`.
- Коммит: CLI-агенты больше не падают в shell после выхода/Ctrl+C.

- `make start` — алиас на `./start.sh` (мастер установки).
- `.gitattributes`/`.editorconfig`: LF и явные бинарники — клоны больше не
  показывают 100+ «изменённых» файлов из-за CRLF.
- `make purge`: полное удаление agentport вместе с каталогом репозитория
  (`make uninstall` оставляет репозиторий); удаление `authelia/*.bak.*`.
- GigaChat CLI (`gigachat-cli`, Python 3.13 через uv) как агент: карточка в портале,
  мастер, `tools.conf`, `GIGACHAT_CREDENTIALS/SCOPE/MODEL`; сертификат Минцифры
  добавлен в образ; env-редактор.
- страница входа: отступ от верхней пиксельной полосы, язык и меню больше не
  перекрываются; убрана лишняя прокрутка (stage подстраивается под viewport).
- установка: сертификат — отдельный шаг мастера (локальный CA: поставить сейчас
  или на клиенте); `.gitignore` дополнен `caddy-root.crt`, WAL/SHM Authelia,
  бэкапами `db.sqlite3.bak.*`, ssh-ключами и временными каталогами.
- git/SSH: GitHub device-flow (убран неверный `--clipboard`), GitLab по токену
  (glab 1.53 не умеет `--device`), вход по токену для GitHub/GitLab; ssh-ключ
  пишется в writable `~/.ssh` (compose: `ssh/` → `/opt/ssh`, entrypoint копирует
  `authorized_keys`).
- workspace: × закрывает панель, включая пустую (раскладка схлопывается);
  draggable-разделители между панелями, размеры сохраняются.
- тема Authelia: карточка, логотип и wordmark, аккуратные поля/кнопка, OTP,
  адаптив; auth-proxy отдаёт SVG с правильным MIME и `no-cache`.
- `2fa-recover.sh` / `make recover-2fa`: вход без старого телефона — удалить
  TOTP через Authelia CLI или выпустить новый otpauth:// для desktop-приложения;
  инструкции в README и `/2fa.html`.
- docs: единый раздел «Сертификат (локальный CA)» — где ставить (клиент/сервер),
  snap/flatpak, trust-флаги, проверка и типовые ошибки; `make trust-ca` (домен из `.env`).
- check-cert: флаги доверия читаются из списка `certutil -L` (был ложный
  «без флага C»); trust-скрипты принудительно ставят `C,,` через `certutil -M`.
- trust-ca: создаёт NSS-базу snap/flatpak Chromium, даже если она ещё не появилась
  (частый случай на Ubuntu: Chromium-snap до первого запуска).
- `scripts/trust-ca-client.sh`: установка CA на клиентской машине (Ubuntu Chromium)
  без Docker, с опциональным `/etc/hosts`; подсказка при установке по SSH.
- `check-cert` / `scripts/check-cert.sh`: диагностика сертификата (серверная
  цепочка, CA в системе/NSS, отпечатки, вердикт); работает и на клиенте с `--ca`.
- trust-local-ca: резервные источники CA — `caddy-root.crt` и том `caddy_data`,
  sudo при root-owned `.env`; понятная диагностика.
- check-tls: использует сохранённый `caddy-root.crt`, если caddy остановлен;
  честный «OK, отпечаток не сверен»; sudo при root-owned `.env`.
- trust-local-ca: сохраняет `caddy-root.crt` для офлайн-проверки.
- docs: удалены макеты «вход по шагам», которые были подписаны как реальные
  скриншоты; экраны входа/2FA — Authelia с темой.
- trust-local-ca: покрыты Chrome/Chromium из snap и flatpak, Firefox flatpak;
  ошибка Chrome больше не пропускает Firefox; предупреждение о запущенном браузере.
- `--force` переустановка сохраняет `STORAGE_KEY` Authelia (TOTP не теряется,
  если `authelia/db.sqlite3` на месте); установка/обновление пересоздают
  Caddy/auth-proxy/Authelia, чтобы подхватить bind-mount конфиги.
- `make check-auth`, `make reset-2fa`, `make uninstall` + `scripts/uninstall.sh`.
- установка/обновление показывают прогресс скачивания готовых образов
  (больше не глушат вывод `docker compose pull`).
- `make ports` / `scripts/ports.sh`: кто держит 80/443 (процессы + контейнеры);
  установщик при ошибке подсвечивает владельцев, в интерактивном режиме предлагает
  остановить контейнеры (y/N), `FORCE` останавливает старый agentport.
- `tools.conf` стал локальным (`.gitignore`, шаблон `tools.conf.example`); установка
  больше не мешает `git pull`; install/migrate создают файл из шаблона.
- образы: `shell` (без Hermes), `shell-hermes`, `power`, `desktop`; power вынесен
  в отдельный маленький образ, Docker CLI убран из shell.
- сборка: BuildKit cache mounts, пины gh/glab, CI-кеш, готовые образы из GHCR
  по умолчанию (`--build` для локальной сборки).
- Hermes выключен по умолчанию: `HERMES=0`, профиль `hermes`, отдельный
  `shell-hermes`; включается `--with-hermes` или «Всё» в мастере.
- `/2fa.html`: гайд по Google Authenticator (QR/Secret/URI, Firefox-воркэраунд).
- тема входа: читаемые OTP-ячейки, QR без `image-rendering: pixelated`.
- установщик спрашивает про 2FA (`TWO_FACTOR=0` — только пароль, по умолчанию включена).
- страница `/env.html`: просмотр/создание/редактирование/удаление `.env`
  (включая `HERMES`, `SHELL_IMAGE`, `SHELL_TARGET`); сохранение перегенерирует
  конфиги, подтягивает образы и пересоздаёт сервисы (кроме `shell`).
- сетка: инструмент открывается на весь экран (overlay), Ctrl/средний клик — новая вкладка.
- workspace: до 4 панелей, раскладки 1/2/3/4, каждая панель на всю свою зону.
- `./start.sh`: одна команда без флагов — интерактивная подготовка хоста/Docker,
  ресурсы (RAM/CPU) для shell и рабочего стола, вся конфигурация и установка.
- `SHELL_MEM`/`SHELL_CPUS`/`DESKTOP_MEM`/`DESKTOP_CPUS` в `.env` и compose.
- trust-local-ca: NSS ставится от пользователя без sudo (sudo — только system/hosts);
  root-owned база исправляется chown.
- trust-local-ca/check-tls: определение пользователя (не root) и проверка всех
  NSS-баз (Chrome, snap, Firefox); починен разбор HTTPS-кода в check-tls.
- `make check-tls` и снятие `X-Frame-Options`/CSP с встроенных сервисов, чтобы
  рабочий стол открывался в iframe workspace (не только в новой вкладке).
- портал: при `GUI=0` плитки рабочего стола скрыты; если сервис остановлен,
  workspace показывает подсказку вместо белого iframe.
- trust-local-ca: понятная ошибка, если CA не копируется, и проверка
  `CADDY_GLOBAL=local_certs`.
- `2fa-code` извлекает код подтверждения из `authelia/notifications.txt` (и умеет
  читать файл из контейнера); локальный email по умолчанию — `admin@agentport.localhost`.
- CLI `agentport` (`status/start/stop/wait/capture/send/watch`) и API `wait`,
  `events` (SSE) и `type` — управление сессиями из скриптов и агентов.
- `.env` guard: `make` и `update.sh` падают с понятным сообщением, если `.env`
  нет или он неполный; `migrate.sh` дозаполняет хосты, `ACME_EMAIL`, `TZ`,
  `CADDY_GLOBAL` и `HERMES_WEB_PASSWORD`.
- исправлена регистрация TOTP при первом входе: Authelia 4.39 требует подтвердить
  email, а notifier файловый — код лежит в `authelia/notifications.txt`
  (`make 2fa-code`), затем показывается QR.
- установка локального CA: проверка сертификата, авто-установка `certutil`,
  проверка импорта в NSS и честный отчёт (раньше мог тихо «успешно» не сработать).
- Web Push: VAPID-ключи в agenthome, пакет `web-push`, `/api/push/key|subscribe|unsubscribe`
  и отправка на `waiting`/`done`; статус Codex через `notify`.
- портал: кнопка «в workspace» на карточках, превью последнего вывода в списке
  сессий, favicon-бейдж, общий буфер обмена (`/clipboard.html`) и страница
  статуса сервера (`/status.html`); resume для `cursor-agent` и `omp`.
- PWA: кнопка установки (Chrome/Android `beforeinstallprompt`, iOS-подсказка),
  iOS-мета, бейдж с числом ждущих агентов, уведомления на `waiting`/`done`
  и Web Push (VAPID + отправка).
- CI: unittest для sessions/git/power env, shellcheck, hadolint и `docker buildx --check`.
- CI `images`: матрица shell/shell-hermes/power/desktop и кеш GHA.
- статусы агентов `working / waiting / done`: `agentport-status`, хуки Claude Code,
  `POST /api/status` и бейджи в карточках/workspace с браузерным уведомлением.
- страница «Все сессии»: статусы, последняя активность, открыть в workspace,
  стоп/запуск, фильтр «только ждущие».
- восстановление сессий: tmux-resurrect + tmux-continuum (автосейв 5 мин),
  resume-команды и `POST /api/sessions/restore` + кнопка «Восстановить».
- интерактивный мастер установки (`scripts/setup-wizard.sh`): режим доступа,
  домен, email, TZ, администратор, GUI и набор агентов; флаги `--dry-run`,
  `--no-wizard`, `--yes`.
- отдельный экран «Git · SSH»: выпуск SSH-ключа с копированием публичного и
  вход в GitHub / GitLab CLI по device-code.
- preflight больше не зависает на медленном DNS (`getent` с таймаутом).
- добавлен **oh-my-pi** (`omp`): бинарник из GitHub Releases с проверкой SHA-256,
  карточка в портале, `omp login` для авторизации.
- карточка «Браузер» (Chromium из webtop) и команда `open-url` для ссылок из CLI.
- режим локальной сети: `CADDY_GLOBAL=local_certs` и инструкция по DNS/CA.
- режим одного ПК: `install.sh --local`, локальный CA и автоматическое доверие в системе и браузерах.
- второй режим портала: workspace с сайдбаром, сворачиванием и iframe.
- VS Code в браузере: OpenVSCode Server на `code.DOMAIN` с общим `/workspace`.
- macOS-поддержка удалена: проект ориентирован на Linux.
- GUI вынесен в профиль `gui`; по умолчанию ставится лёгкий стек без десктопа.
- GUI-контейнер видит общий `/workspace` (ACL для uid 1000); Cursor/Antigravity открывают его.
- Опциональный SSH (`compose.ssh.yaml`) для Cursor Remote SSH.
- Шифрованные бэкапы (`BACKUP_PASSPHRASE`, AES-256).
- Безопасное обновление `--upgrade`/`scripts/upgrade.sh` без сброса секретов.
- Проверка `.env` (`scripts/check-env.sh`) и аудит секретов (`make audit`).
- Trivy и Dependabot в CI.
- Мобильные клавиши, поиск/копирование вывода и загрузка файлов в workspace.

## v1.0.0 — 2026-12-06

Первый публичный релиз.

### Возможности

- портал с поиском, недавними, статусами сервисов и кнопками питания;
- CLI-агенты в tmux: Claude Code, Codex, Qwen, Kimi, OpenCode, Hermes,
  Cursor Agent, Devin, Antigravity CLI, GLM и чистый shell;
- GUI-рабочий стол (XFCE + Selkies) с Cursor и Antigravity;
- веб-интерфейсы DeepSeek Harness и Hermes Desktop;
- файловый менеджер dufs поверх общего `/workspace`;
- один вход через Authelia с TOTP на все поддомены;
- автосон `desktop`/`dsh`/`hermes` по расписанию и вручную.

### Безопасность

- `power` работает с Docker-сокетом напрямую и умеет только `start`/`stop`
  для белого списка; вынесен в отдельную `internal`-сеть;
- HSTS, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`;
- секреты генерируются установщиком, пароль администратора хешируется
  через stdin (argon2), в аргументах процессов его нет;
- healthchecks, лимиты памяти, ротация логов.

### Эксплуатация

- `initial.sh` — подготовка чистого хоста: Docker, время, swap, sysctl, firewall;
- `install.sh` — preflight, валидация Caddy/Authelia, `--wait`, smoke-тест;
- `deploy-remote.sh` — развёртывание одной командой с локальной машины;
- `backup.sh` / `restore.sh` — бэкап и восстановление томов;
- `update.sh` — обновление с защитой активных tmux-сессий.
