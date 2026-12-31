# agentport

[English](README.md) · **Русский**

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![checks](https://github.com/katrov/agentport/actions/workflows/checks.yml/badge.svg)](https://github.com/katrov/agentport/actions/workflows/checks.yml)
[![images](https://github.com/katrov/agentport/actions/workflows/images.yml/badge.svg)](https://github.com/katrov/agentport/actions/workflows/images.yml)
[![release](https://img.shields.io/github/v/release/katrov/agentport)](https://github.com/katrov/agentport/releases)
[![landing](https://img.shields.io/badge/landing-katrov.github.io%2Fagentport-93c84f)](https://katrov.github.io/agentport/)

Self-hosted браузерное рабочее место для AI-агентов: один домен, вход с 2FA (TOTP),
портал инструментов, терминалы с root внутри контейнера, GUI-приложения и веб-интерфейсы агентов.

![Портал agentport: workspace, страница «Управление» и терминал Claude Code](docs/screenshots/workspace-management.webp)

**Содержание:** [Возможности](#возможности) · [Требования](#требования) ·
[Быстрый старт](#быстрый-старт) · [Режимы доступа](#режимы-доступа) ·
[Вход и 2FA](#вход-и-2fa) · [Конфигурация](#конфигурация) ·
[Портал](#портал) · [Агенты](#агенты) · [Сеть, VPN и Remote SSH](#сеть-vpn-и-remote-ssh) ·
[Эксплуатация](#эксплуатация) · [Архитектура](#архитектура) ·
[Безопасность](#безопасность) · [API и CLI](#api-и-cli) · [Диагностика](#диагностика)

## Возможности

- **CLI-агенты в браузере** — Claude Code, Codex, Qwen, Kimi, OpenCode, oh-my-pi, Hermes, GigaChat, Grok Build, Devin, Antigravity CLI, GLM и обычный shell. Каждый живёт в своей tmux-сессии и переживает закрытие вкладки; до 5 экземпляров на инструмент, у каждого свой проект.
- **Общее окружение** — shell, DSH, Hermes и VS Code работают в одном образе и делят `HOME`, `/workspace`, tmux, процессы и `localhost`: логин CLI виден всем инструментам, а dev-сервер на `localhost` открывается в общем браузере.
- **Портал** — workspace с сайдбаром и до 4 панелей, статусы агентов и сервисов, страницы управления, светлая/тёмная тема, русский и английский язык, установка как PWA.
- **Shell** — ghostty-web (WASM-ядро Ghostty) поверх tmux/ttyd: ble.sh, fzf, zoxide, direnv, bat, общая история; статус и длительность команд (OSC 133), уведомления о долгих командах, прокрутка пальцем, автопереподключение.
- **VS Code и редакторы** — OpenVSCode Server на `code.DOMAIN` в том же окружении; Neovim, Helix и Micro в терминале.
- **GUI и общий браузер** — XFCE-рабочий стол (Selkies) и отдельный Chromium, которым агенты управляют по CDP; `open-url` и `xdg-open` открывают ссылки в нём.
- **Веб-интерфейсы** — DeepSeek Harness и Hermes Desktop (Hermes опционален, `HERMES=1`).
- **Файлы** — dufs поверх `/workspace`: загрузка, скачивание, просмотр и правка прямо в панели.
- **Проекты и команды** — каталоги в `/workspace/projects` с правилами для агентов; оркестрация команд агентов с изолированными worktree и очередью интеграции.
- **Агентский интерфейс** — CLI `agentport` и skill: агент может открыть URL, снять скриншот, показать уведомление, открыть панель и управлять сессиями других агентов.
- **Git и SSH** — выпуск SSH-ключа и вход в GitHub/GitLab CLI из портала.
- **Секреты и подключения** — секреты, значения которых агентам недоступны: брокер сам подставляет ключ в запрос к API или MCP; глобальный Figma MCP.
- **Уведомления** — статусы «работает / ждёт / готово», уведомления браузера, Web Push при закрытой вкладке, бейдж PWA.
- **Буфер обмена** — общий текст между устройствами и OSC 52 в терминале (чтение буфера программой — только с подтверждением).
- **Эксплуатация** — обновление с защитой сессий и откатом, бэкап и восстановление, автосон тяжёлых сервисов, логи, диагностика и обслуживание Docker — из интерфейса и из CLI.
- **Один вход** — Authelia с паролем и TOTP на все поддомены.

## Требования

- **Linux x86_64** с Docker и compose v2 — основная платформа; `./start.sh` поставит Docker сам.
- **WSL2** — тот же Linux-путь с Docker Desktop.
- **macOS (beta)** — Docker Desktop и bash 4+ (`brew install bash`, запуск `/opt/homebrew/bin/bash ./start.sh`). Проверено статически, полная установка на реальном Mac не прогонялась. Образы `shell`, `shell-hermes` и `power` собраны под amd64 и arm64.
- **GUI-образ `desktop`** — только x86_64.
- **Домен** и открытые 80/443 — для публичного режима и локальной сети; режим `--local` работает без домена, TLS и входа.
- **Swap** 2–4 ГБ желателен; GPU не нужен.

| Профиль | CPU | RAM | Диск | Что влезает |
|---|---|---|---|---|
| CLI-минимум (без GUI и Hermes) | 2 vCPU | 2–4 ГБ | 30 ГБ | 2–3 агента, DSH, файлы |
| Рекомендуемый (GUI + DSH) | 4 vCPU | 8 ГБ | 50–60 ГБ | GUI, несколько агентов |
| Полный (Hermes + GUI) | 4–8 vCPU | 12–16 ГБ | 70–80 ГБ | всё сразу и бэкапы |

Ориентиры по замерам: пустой стек без GUI занимает ~0,4 ГБ RAM, с GUI и DSH — ~1,5 ГБ,
каждый CLI-агент добавляет 150–500 МБ. Образ `shell` — ~10,5 ГБ (`shell-hermes` — ~13 ГБ),
`desktop` — 2–3 ГБ, тома — ~13 ГБ, один сжатый бэкап — ~5,5 ГБ (при `KEEP=7` это ~39 ГБ;
на небольшом сервере ставь `KEEP=3`). Лимиты в compose (`shell 6g`, `desktop 5g`,
`browser 4g`, `hermes 3g`, `dsh 2g`, `code 2g`) — потолки, а не резерв.
Локальная сборка (`--build`) требует ещё +2 ГБ RAM и +15 ГБ диска и идёт 12–27 минут.

## Быстрый старт

```sh
git clone https://github.com/katrov/agentport.git
cd agentport
./start.sh          # то же самое: make start
```

`start.sh` — обёртка над `install.sh` без флагов; дальше мастер спрашивает всё сам:

1. **хост** — при необходимости ставит Docker/Compose, настраивает sysctl, swap и firewall;
2. **ресурсы** — профиль (сбалансированный / экономный / максимум) или свои RAM и CPU;
3. **конфигурация** — режим доступа, домен, email, SSH-порт, часовой пояс, администратор, 2FA, GUI, набор агентов;
4. **сертификат** — в режиме локальной сети предлагает поставить локальный CA в браузеры этой машины;
5. **установка** — секреты, конфиги Caddy/Authelia, готовые образы из GHCR, healthchecks.

По умолчанию GUI не ставится, а Hermes выключен. Флаги `install.sh`:

| Флаг | Что делает |
|---|---|
| `--with-gui` / `--without-gui` | рабочий стол и общий браузер |
| `--with-hermes` | Hermes CLI + Desktop (образ `shell-hermes`) |
| `--build` | собрать образы локально вместо скачивания |
| `--local` | режим «только этот компьютер» (см. ниже) |
| `--upgrade` | безопасное обновление установленного стенда |
| `--dry-run` | только мастер и сводка, без установки |
| `--no-wizard` | без вопросов (или `AGENTPORT_NONINTERACTIVE=1`) |
| `--force` | полная переустановка: сессии сбросятся, TOTP сохранится |
| `--doctor` | проверка Docker, `.env`, контейнеров, портов, hosts и CA (`make doctor`) |

Неинтерактивно:

```sh
DOMAIN=agentport.example.com ACME_EMAIL=me@example.com ADMIN_PASSWORD='...' ./install.sh --with-gui
```

До старта установщик проверяет: свободны ли 80/443 (или localhost-порты), резолвится ли
`DOMAIN`, синхронизировано ли время (важно для TOTP), хватает ли RAM и диска, подходит ли
архитектура для GUI, включён ли автозапуск Docker и открыты ли порты в ufw. Если порты
заняты или `.env` уже есть, установка остановится: для существующей установки используй
`./install.sh --upgrade`.

Включить GUI позже: `GUI=1` в `.env`, затем
`docker compose --profile gui up -d desktop browser` и `./scripts/migrate.sh`.

Готовые образы: `ghcr.io/katrov/agentport/{shell,shell-hermes,power,desktop}:latest`;
общий браузер — `lscr.io/linuxserver/chromium`.

### DNS

```
A   agentport.example.com        <IP>
A   *.agentport.example.com      <IP>
```

Wildcard покрывает `cli`, `gui`, `dsh`, `files`, `hermes`, `code`, `auth`; можно завести
и отдельные записи — `install.sh` печатает оба варианта.

### Подготовка хоста и удалённый сервер

`initial.sh` готовит чистую Debian/Ubuntu, RHEL/Fedora или Arch отдельно от установки:
Docker и compose, автозапуск, синхронизация времени, swapfile 2 ГБ, inotify-лимиты,
`live-restore` и ротация логов, порты SSH/80/443 в ufw или firewalld. SSH-конфиг не меняет.

```sh
sudo ./initial.sh              # только подготовка
sudo ./initial.sh --install    # и сразу install.sh (GUI=1 — с GUI)
./initial.sh --dry-run         # показать, что будет сделано
```

Деплой с локальной машины одной командой:

```sh
./deploy-remote.sh root@203.0.113.10 agentport.example.com me@example.com
```

Скрипт проверяет SSH и `sudo -n`, синхронизирует код без `.env` и секретов, запускает
`initial.sh --install` и один раз печатает URL и пароль. Опции: `--dry-run`, `--update`,
`--path`, `--skip-initial`, `--force`, `--yes`.

## Режимы доступа

| Режим | Когда | TLS и вход |
|---|---|---|
| Публичный домен | сервер в интернете | Let's Encrypt, Authelia |
| Локальная сеть | домашний сервер, доступ с устройств в той же сети | локальный CA Caddy, Authelia |
| Только этот ПК (`--local`) | работа на одной машине | HTTP на `127.0.0.1`, без входа |

### Домен и хосты

| Хост | Что |
|---|---|
| `DOMAIN` | портал |
| `cli.DOMAIN` | терминал, `?arg=<инструмент>` |
| `gui.DOMAIN` | рабочий стол и общий браузер (`/browser/`) |
| `dsh.DOMAIN` | DeepSeek Harness |
| `files.DOMAIN` | dufs |
| `hermes.DOMAIN` | Hermes Desktop |
| `code.DOMAIN` | VS Code (OpenVSCode Server) |
| `auth.DOMAIN` | Authelia |

Домен может быть любой вложенности. Нестандартные имена задаются переменными
`APP_HOST`, `CLI_HOST`, `GUI_HOST`, `DSH_HOST`, `FILES_HOST`, `HERMES_HOST`, `CODE_HOST`,
`AUTH_HOST`; `install.sh` пишет их в `.env` и `portal/hosts.js`.

### Только этот ПК

```sh
sudo ./install.sh --local                 # без GUI
sudo ./install.sh --local --with-gui      # + рабочий стол и браузер
```

Установщик выбирает свободные порты `localhost` (по умолчанию портал `8080`, CLI `8081`,
GUI `8082`, DSH `8083`, файлы `8084`, VS Code `8085`, Hermes `8086`) и публикует их только
на `127.0.0.1`; TLS, локальный CA, `/etc/hosts` и Authelia не используются. Порты меняются
в `.env` (`APP_PORT`, `CLI_PORT`, …), после правки — `./scripts/migrate.sh` и `./update.sh`.

**Важно:** этот режим работает без логина и 2FA. Не публикуй его порты в сеть.

### Локальная сеть

1. В `.env`: `DOMAIN=agentport.lan`, `CADDY_GLOBAL=local_certs`, `ACME_EMAIL=admin@agentport.localhost`.
2. DNS: `DOMAIN` и все поддомены должны указывать на LAN-IP сервера. В dnsmasq это
   `address=/agentport.lan/192.168.1.50`; без wildcard заведи записи для каждого хоста
   из таблицы выше.
3. `./install.sh`, затем поставь локальный CA на каждое устройство с браузером.

Порты 80/443 должны быть доступны из сети; IP сервера лучше закрепить в DHCP.

### Сертификат (локальный CA)

Нужен только при `CADDY_GLOBAL=local_certs`. Сертификаты Let's Encrypt браузеры доверяют сами.
CA ставится **на машине с браузером**, а не только на сервере.

На той же машине, где стоит agentport:

```sh
docker compose up -d caddy          # CA должен существовать
./scripts/trust-local-ca.sh DOMAIN  # или: make trust-ca (домен из .env)
pkill -f chromium                   # полностью закрыть браузер
```

На другом компьютере:

```sh
# на сервере
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt ./caddy-root.crt
scp caddy-root.crt scripts/trust-ca-client.sh user@client:~/
# на клиенте
sudo apt install -y libnss3-tools
./trust-ca-client.sh caddy-root.crt DOMAIN --ip <IP-сервера>   # --ip добавит хосты в /etc/hosts
```

Скрипты ставят CA в системное хранилище и во все NSS-базы Chrome/Chromium (deb, snap,
flatpak) и Firefox; на macOS — в Keychain. Проверка: `make check-cert`
(`./scripts/check-cert.sh --domain DOMAIN`) показывает сертификат сервера, CA в системе
и NSS и вердикт. Ожидаемая запись в NSS: `agentport local CA    C,,`.

Если не работает:

- `certutil: command not found` — `sudo apt install libnss3-tools`;
- `certutil` под sudo смотрит в `/root` — запускай от пользователя браузера;
- после `docker compose down -v` CA создаётся заново — повтори `trust-local-ca.sh`;
- в новых Chromium нет `chrome://settings/certificates`; ориентир — `certutil` и портал без предупреждения.

## Вход и 2FA

Экраны входа и привязки TOTP — это Authelia с темой agentport (`auth-proxy`).

1. Открой `https://DOMAIN`, введи логин и пароль.
2. При первом входе выбери **One-Time Password → Register device**.
3. Authelia попросит код подтверждения. Письма не отправляются: код (8 символов)
   лежит в `authelia/notifications.txt` — `make 2fa-code` (`./scripts/2fa-code.sh`).
4. После кода появится QR — отсканируй его в Google Authenticator, Aegis или 1Password.

Если QR не сканируется, выключи в диалоге переключатель **QR Code**, возьми **Secret**
и введи его в приложении как ключ настройки (Time-based). Если в Firefox ячейки кода не
принимают ввод, заверши привязку один раз в Chrome — TOTP хранится на сервере.
Пошаговая инструкция есть в портале: `/2fa.html`.

2FA можно отключить при установке или позже (`TWO_FACTOR=0` в `.env` или `/env.html`,
затем `./install.sh --upgrade`) — тогда вход по одному паролю, это менее безопасно.

**Телефон недоступен.** Если сохранён Secret, код даёт `oathtool --totp -b 'BASE32_SECRET'`.
Если секрета нет:

```sh
./scripts/2fa-recover.sh <user>            # удалить старый TOTP (make recover-2fa USER=...)
./scripts/2fa-recover.sh <user> generate   # новый otpauth:// для desktop-приложения
make reset-2fa                             # сбросить TOTP с бэкапом базы
```

Запасной путь: `TWO_FACTOR=0` в `.env` → `./scripts/migrate.sh` →
`docker compose up -d --force-recreate --no-deps authelia caddy auth-proxy`; войди
паролем, верни `TWO_FACTOR=1` и привяжи TOTP заново.

## Конфигурация

### Набор агентов — `tools.conf`

```
claude=1
codex=1
gigachat=1   # Python 3.13 + GigaChat CLI, ~0.3 ГБ
hermes=0     # тяжёлый: ~2.8 ГБ и ~15 минут сборки
```

`1` — ставить, `0` — пропустить; полный список — в `tools.conf.example`. Файл локальный
(в `.gitignore`) и создаётся из шаблона. После правки пересобери образ:
`./install.sh --build` или `BUILD=1 ./update.sh`. Портал скрывает инструменты, которых
нет в образе. Строка `npm_packages=` задаёт глобальные npm-пакеты для агентов и терминала
(по умолчанию revdeck, open-code-review, Playwright и его MCP-сервер, TypeScript, tsx).
Существующий `tools.conf` не мигрирует: новые пакеты из шаблона добавляй сам.

### Переменные `.env`

| Переменная | Назначение |
|---|---|
| `DOMAIN`, `ACME_EMAIL` | домен и email для Let's Encrypt |
| `APP_HOST`…`AUTH_HOST` | хосты сервисов |
| `TZ` | часовой пояс |
| `GUI` | `1` — рабочий стол и браузер |
| `TWO_FACTOR` | `1` — TOTP обязателен, `0` — только пароль |
| `HERMES`, `HERMES_WEB_PASSWORD` | Hermes CLI + Desktop и пароль Desktop (логин `agentport`) |
| `EDITORS`, `DEFAULT_EDITOR` | включённые редакторы (`code,nvim,helix,micro`) и редактор по умолчанию |
| `SHELL_IMAGE`, `SHELL_TARGET`, `POWER_IMAGE`, `DESKTOP_IMAGE` | образы (по умолчанию GHCR) |
| `SHELL_MEM`, `SHELL_CPUS`, `CODE_MEM` | ресурсы shell (6g / 4) и VS Code (2g) |
| `DESKTOP_MEM`, `DESKTOP_CPUS`, `BROWSER_MEM`, `BROWSER_CPUS` | ресурсы рабочего стола (5g / 2) и браузера (4g / 2) |
| `DESKTOP_WIDTH`, `DESKTOP_HEIGHT`, `DESKTOP_LANG` | разрешение (1280×800) и язык рабочего стола |
| `SLEEP_AT`, `SLEEP_SERVICES` | автосон тяжёлых сервисов |
| `SSH_PORT` | порт Remote SSH |
| `GLM_API_KEY`, `GIGACHAT_CREDENTIALS`, `GIGACHAT_SCOPE`, `GIGACHAT_MODEL` | ключи Z.ai и GigaChat |
| `GH_HOST`, `GLAB_HOST`, `GIT_SSH_COMMAND` | self-hosted GitHub/GitLab и параметры SSH для git |
| `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, `NO_PROXY` | прокси для агентских контейнеров |
| `LOCAL_HTTP`, `APP_PORT`…`HERMES_PORT` | режим «только этот ПК» и его порты |

Полный пример — [.env.example](.env.example). После ручной правки `.env`:
`./scripts/migrate.sh` и `./update.sh`.

### Переменные в интерфейсе

`/env.html` показывает `.env` (секреты — в полях-паролях, вычисляемые значения — только
для чтения) и позволяет завести **глобальные переменные**. Они хранятся в `.env.global`
(права `600`, не в git, входят в бэкап) и попадают в контейнеры `shell`, `desktop`,
`browser`, `files`, `hermes`, `code` и `dsh`. Проектные `.env.project` по-прежнему
подключаются только для своего проекта.

- **«Сохранить изменения»** пишет все правки пакетом и ничего не перезапускает.
- **«Применить всё заново»** проверяет конфиг (`scripts/check-env.sh`), перегенерирует
  конфиги Authelia/Caddy и `portal/hosts.js`, подтягивает образы и пересоздаёт сервисы.
  Активные tmux-сессии при этом перезапустятся и восстановятся.

### Секреты и подключения

`/secrets.html` — отдельный слой для секретов, значения которых не должны попадать к
агентам. Он не заменяет `/env.html`. Секреты лежат в каталоге `secrets/` (права `700`,
файлы `600`, не в git и не в образе).

- **Секрет** — имя и значение; значение сохраняется один раз и больше не показывается.
- **Подключение** привязывает секрет к upstream: `http` (обратный прокси с подстановкой
  заголовка) или `mcp` (streamable-http MCP-прокси), с allowlist моделей и инструментов.
- **Capability** — агент получает URL подключения и токен со сроком жизни (по умолчанию
  7 дней), а не сам секрет. Брокер проверяет токен и подставляет настоящий ключ. Токен
  можно отозвать или перевыпустить.
- **Env-инъекция** — переменные для инструмента подставляются при запуске сессии, например
  `OPENAI_BASE_URL={{base_url}}` и `OPENAI_API_KEY={{capability}}`.

Брокер (`connector-broker`, профиль compose `connectors`) запускается кнопкой «Применить (запустить брокер)».
MCP-клиенту нужен URL вида `http://connector-broker:8096/c/<id>` и broker-токен из
карточки подключения. Если у агентов задан `HTTP(S)_PROXY`, добавь `connector-broker`
в `NO_PROXY`. Подробности — [docs/PLAN-secrets-connectors.ru.md](docs/PLAN-secrets-connectors.ru.md).

**Глобальный Figma MCP.** Сохрани секрет `FIGMA_API_KEY` — и сервис `figma-developer-mcp`
даст всем CLI-агентам MCP-доступ к Figma без передачи ключа в их контейнеры:

- сервис читает только свой секрет, MCP-процесс работает под `nobody`, порт наружу не публикуется;
- `power` сам создаёт подключение, а shell один раз добавляет запись `figma-developer-mcp`
  в глобальные MCP-конфиги агентов (Claude Code, Codex, OMP, Qwen, Grok Build, Kimi, Devin,
  Antigravity, OpenCode, Hermes; DSH — через patch). Существующие записи не перезаписываются;
- `download_figma_images` складывает файлы в общий том `/figma-images`;
- если ключ добавлен после старта DSH — `docker compose restart dsh`.

## Портал

### Workspace

Слева сайдбар с агентами и приложениями, справа до 4 панелей. Раскладка 1/2/3/4
переключается в шапке и не перезагружает открытые инструменты; границы панелей
перетаскиваются, размеры и раскладка запоминаются. Терминалы и приложения остаются живыми —
iframe скрывается, а не перезагружается.

- **Экземпляры** — «＋» у агента создаёт новую сессию (`claude`, `claude-2`, …) и спрашивает
  проект; чипы показывают запущенные экземпляры и статус, «×» завершает сессию.
- **Шапка панели** — включить/выключить, «Вывод» (текст терминала с поиском и копированием),
  загрузка файла в `/workspace`, перезапуск панели, «В новой вкладке».
- **Шорткаты** — `Ctrl+K` быстрый переход, `Ctrl+W` закрыть панель, `Ctrl+1..4` раскладка,
  `Esc` закрывает окна.
- **Сайдбар** сворачивается до иконок и до узкой полоски; порядок инструментов меняется
  перетаскиванием; ненужные скрываются в «Настройках интерфейса».
- **Телефон** — показывается активная панель и полоса вкладок; для терминала есть панель
  клавиш (Esc, Tab, Ctrl+C, стрелки, Enter), которую можно перетащить.
- **Связь** — пока сервис перезапускается, панель показывает заглушку и сама пересоздаёт
  инструмент; при коротком обрыве загруженный iframe сохраняется. VS Code помнит
  последнюю открытую папку.

Если сервис не встраивается в панель, открой его кнопкой «В новой вкладке».

### Страницы

| Страница | Назначение |
|---|---|
| `/controls.html` | «Управление»: вход во все разделы ниже, версия и commit, язык, выход |
| `/projects.html` | проекты: клонировать, создать, загрузить, удалить |
| `/team.html`, `/tasks.html` | доска команды и общая доска задач |
| `/sessions.html` | все запущенные tmux-сессии |
| `/env.html`, `/secrets.html` | переменные окружения, секреты и подключения |
| `/git.html` | SSH-ключ, вход в GitHub/GitLab |
| `/clipboard.html` | общий буфер обмена между устройствами |
| `/status.html`, `/services.html`, `/logs.html` | состояние сервера, сервисы и питание, логи контейнеров |
| `/diagnostics.html`, `/network.html` | диагностика; домены, сертификаты, сети Docker, VPN |
| `/backups.html`, `/update.html` | бэкапы и обновление системы |
| `/docker.html`, `/ops.html` | очистка образов, томов и build cache; быстрые операции |
| `/notifications.html`, `/interface.html`, `/2fa.html` | уведомления и Web Push, настройки интерфейса, инструкция по 2FA |

Страницы обновляются по SSE без опроса и сохраняют свой URL в панели workspace.

### Shell и терминал

Инструмент «Shell» работает на ghostty-web поверх того же tmux/ttyd; остальные CLI-агенты
пока используют ttyd-клиент.

- **Командная строка** — ble.sh (подсветка и автодополнение), fzf (`Ctrl-R` история,
  `Ctrl-T` файлы, `Alt-C` cd), zoxide (`z`/`zi`), direnv, bat, общая история на 100k строк.
- **Статус команд** — код возврата и длительность последней команды; если вкладка в фоне,
  о завершении команды дольше 10 секунд приходит уведомление с переходом в сессию.
- **Переходы** — `Ctrl+Shift+↑/↓` или `prefix P/N` между prompt'ами; `prefix /` и
  `prefix ?` — поиск по буферу (`n`/`N`).
- **Мышь и тач** — колесо, тачпад и палец листают историю; правый клик или удержание
  открывает меню (копировать, вставить, выделить всё, правый клик в программу);
  `Shift` + мышь выделяет текст локально.
- **Буфер обмена** — копирование из tmux и агентов попадает в буфер браузера (OSC 52);
  чтение буфера программой требует подтверждения.
- **Связь** — при обрыве клиент переподключается сам (паузы 1–15 с, до 10 минут), затем
  ждёт Enter или нажатия на сообщение.

ZMODEM и sixel не поддерживаются.

### Проекты

Проект — каталог `/workspace/projects/<slug>` с правилами для агентов: `AGENTS.md`,
`CLAUDE.md` (`@AGENTS.md`), `.cursor/rules`, `.codex/`; переменные и секреты проекта — в
`.env.project` (в `.gitignore`). Агент стартует в каталоге проекта. Проект выбирается для
каждого экземпляра, поэтому два Claude могут одновременно работать в разных проектах.

На `/projects.html` проект можно клонировать (`git@`/`https://`/`ssh://`, доступ — через
страницу Git), создать пустым (шаблон `AGENTS.md`/`CLAUDE.md`, опционально `git init`)
или загрузить папкой либо `.zip`. Каталоги, уже лежащие в `/workspace/projects`,
появляются автоматически. Удаление проекта необратимо.

В корне `/workspace` при старте создаются общие `AGENTS.md` и `CLAUDE.md` с подсказками
про общую папку, браузер, `localhost` и Git. Проект `agentport` при первом старте
клонируется из `main`; источник меняется через `AGENTPORT_DEFAULT_PROJECT_URL` и
`AGENTPORT_DEFAULT_PROJECT_BRANCH`.

### Команды и оркестрация

Команды координируют параллельную работу агентов: каждая задача получает изолированный
worktree, результаты сливаются через общую очередь интеграции.

```sh
team=$(agentport team create --slug release --projects app --goal 'Подготовить релиз' | jq -r .id)
agentport team member "$team" --name Dev --tool codex --role dev
agentport task create --team "$team" --title 'Реализовать API' --role dev --priority 1 --scopes 'app/app:src/**'
agentport team run "$team"
agentport team show "$team"
```

- Планировщик учитывает зависимости, роли, приоритеты, области записи и лимит `max_parallel`.
- Worker принимает попытку, сообщает прогресс и завершает задачу с итогом в `RESULT.md`.
  Потерянный worker повторяется до `max_attempts` (по умолчанию 2).
- `team settings` задаёт лимит времени (`--budget-seconds`) и обязательное ревью
  (`--require-review true`); `team pause` / `team resume` останавливают и продолжают запуск.
- При конфликте слияния задача получает статус `conflict` со списком файлов: верни её в
  очередь (`task reopen`) и переназначь — в `TASK.md` будет указано, какую ветку смержить.
- `task prune <id>` освобождает worktree и ветки, `task attempts <id>` показывает историю,
  `integration queue` — ожидающие слияния.

### Статусы, восстановление и уведомления

| Статус | Кто ставит |
|---|---|
| работает | Claude Code — хук `UserPromptSubmit` |
| ждёт | Claude Code — `Notification` (нужен ответ или разрешение) |
| готово | Claude Code — `Stop`; Codex — `notify` по завершении хода |
| — | остальные агенты: видна последняя активность |

Хуки прописываются в `~/.claude/settings.json` и `~/.codex/config.toml` при старте
контейнера и вызывают `agentport-status working|waiting|done`.

**Восстановление.** tmux-resurrect и tmux-continuum каждые 5 минут сохраняют раскладку и
скроллбек в `agenthome`. Кнопка «Восстановить» и авто-restore через 3 с после старта
поднимают сессии с resume-командами: `claude --resume`, `codex resume`,
`opencode --continue`, `kimi --continue`, `hermes --resume`, `grok --continue`,
`omp --resume`. Отключить авто-restore: `AGENTPORT_AUTO_RESTORE=0` в окружении `shell`.

**PWA и уведомления.** Портал ставится как приложение на iPhone/iPad/Android и десктоп.
Уведомления приходят на `waiting` и `done`; на иконке — число ждущих агентов. После
включения уведомлений работает Web Push: сообщения приходят и при закрытой вкладке
(VAPID-ключи — в `/root/.agentport/vapid.json`).

## Агенты

### Авторизация

| Агент | Команда |
|---|---|
| Claude Code | `claude setup-token` — открыть URL и вставить код |
| Codex | `codex login --device-auth` |
| Kimi | `kimi login` |
| Grok Build | `grok login` или `GROK_BUILD_API_KEY` |
| OpenCode | `opencode auth login` |
| oh-my-pi | `omp login` |
| Qwen | `qwen --openai-api-key ...` |
| Hermes CLI | `hermes portal login --no-browser` (при `HERMES=1`) |
| Devin | `devin auth login` |
| GLM | `glm` — ключ Z.ai при первом запуске |
| GigaChat | `GIGACHAT_CREDENTIALS` в `.env` или `/env.html`; сертификат Минцифры уже в образе |

Токены сохраняются в `/root` (том `agenthome`) и общие для всех инструментов.

### Git и SSH

Страница `/git.html`:

- выпускает ed25519-ключ и показывает публичную часть; ключ доступен во всех агентских
  контейнерах, VS Code, GUI и браузере;
- **GitHub** — device-code или Personal Access Token;
- **GitLab** — Personal Access Token со scopes `api`, `write_repository`;
- **вход по секрету** — выбери секрет из «Секретов и подключений»: значение не
  показывается, но после входа токен хранится в конфиге `gh`/`glab` в общем home,
  поэтому при ротации секрета вход надо повторить;
- **несколько хостов** — у каждого хоста свой токен; хост по умолчанию задаётся
  `GH_HOST`/`GLAB_HOST`.

### Общий браузер и CDP

Плитка «Браузер» открывает отдельный Chromium без рабочего стола (нужен профиль GUI).
Агенты управляют им по Chrome DevTools Protocol:

- в shell, DSH, Hermes и VS Code — `BROWSER_CDP_URL=http://127.0.0.1:9222`;
- с GUI-рабочего стола — `http://caddy:9223`.

```sh
open-url http://localhost:5173                  # открыть ссылку в общем браузере
curl -s http://127.0.0.1:9222/json/version      # проверить CDP
```

Playwright стоит глобально и не скачивает свои браузеры — подключайся к общему:
`chromium.connectOverCDP(process.env.BROWSER_CDP_URL)`; для Puppeteer —
`puppeteer.connect({ browserURL: process.env.BROWSER_CDP_URL })`. MCP-сервер
`playwright-mcp` тоже установлен и уже настроен на общий браузер.

У CDP нет своей аутентификации — не публикуй порты `9222`/`9223` на хост. Если общий
браузер недоступен, `open-url` откроет Chromium на рабочем столе.

GUI-контейнеры монтируют тот же `/workspace`. Файлы создаются от root, поэтому shell при
старте выдаёт uid 1000 ACL на `/workspace`; если файловая система не поддерживает ACL,
GUI-редактор сможет читать, но не писать (`getfacl /workspace`).

## Сеть, VPN и Remote SSH

### Прокси и self-hosted Git

Переменные `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, `NO_PROXY` и `GIT_SSH_COMMAND` из
`.env` получают все агентские контейнеры. Прокси на хосте доступен как
`host.docker.internal` (слушать он должен не только loopback); DSH не поддерживает SOCKS.
Для self-hosted GitLab/GitHub задай `GLAB_HOST`/`GH_HOST`. После правки `.env`:
`./scripts/migrate.sh` и `./update.sh` (при активных сессиях — `FORCE=1 ./update.sh`).

### Корпоративные ресурсы за VPN

Установка и обновления от VPN не зависят. Когда VPN на хосте подключён:

```sh
./vpn.sh          # make vpn
./vpn.sh --off    # make vpn-off — вернуть обычные сети
```

Команда находит DNS-серверы VPN, локально генерирует `compose.vpn.yaml` (не в git) и
применяет его через `update.sh`: под получает DNS VPN, а сети Docker переносятся в
`198.18.0.0/15` (при пересечении — `198.19` или `100.64.252.0/22`), чтобы мост Docker не
перехватывал трафик к внутренним адресам. Стек при этом пересоздаётся; при активных
tmux-сессиях нужен `FORCE=1 ./vpn.sh`. При смене DNS VPN повтори `./vpn.sh`.

Если `ssh`/`git` из контейнера даёт `Connection timed out`, это не ключ: контейнер не
может установить TCP-соединение. Проверь:

```sh
docker compose exec shell sh -lc '
  getent hosts gitlab.example.com
  timeout 5 bash -c "</dev/tcp/gitlab.example.com/22" && echo "tcp ok" || echo "tcp fail"
'
```

- имя не резолвится — запусти `./vpn.sh`;
- TCP не поднимается (часто на macOS: Docker Desktop живёт в отдельной ВМ и не видит
  маршруты VPN) — используй прокси на хосте или VPN-клиент внутри ВМ с Docker;
- проверь порт SSH в Clone URL — часто это `ssh://git@host:2222/...`.

### Remote SSH

SSH-доступ к контейнеру `shell`, например для VS Code Remote SSH:

```sh
ssh-keygen -t ed25519 -f ~/.ssh/agentport -N ""
mkdir -p ssh && cp ~/.ssh/agentport.pub ssh/authorized_keys
docker compose -f compose.yaml -f compose.public.yaml -f compose.ssh.yaml up -d shell
bash scripts/pod-sync.sh
ssh -p 2222 root@DOMAIN
```

- В локальном режиме вместо `compose.public.yaml` укажи `compose.localhost.yaml`.
- Чтобы `update.sh` не пересоздал shell без SSH-порта:
  `export COMPOSE_FILE=compose.yaml:compose.public.yaml:compose.ssh.yaml`.
- Вход только по ключам; `sshd` стартует, только если `ssh/authorized_keys` не пуст.
- Это полноценный root-доступ к контейнеру — не публикуй порт 2222 в интернет без
  firewall или Tailscale.

## Эксплуатация

```sh
make start / up / down / gui     # мастер установки; поднять стек; остановить; добавить GUI
make ps / logs                   # статус и логи
make update / upgrade            # обновление; обновление с миграцией .env и конфигов
make backup                      # бэкап
make doctor                      # общая проверка установки
make check-env / check-auth / check-cert / check-tls / ports
make trust-ca / 2fa-code / reset-2fa / recover-2fa
make vpn / vpn-off               # VPN-режим
make audit                       # аудит секретов и прав
make fix-perms                   # вернуть владельца файлов репозитория
make test                        # юнит-тесты
make uninstall / purge           # удалить стек; удалить вместе с каталогом репозитория
```

### Обновление

```sh
./update.sh                 # скачать готовые образы и пересоздать сервисы
./scripts/upgrade.sh        # то же с миграцией .env и конфигов (make upgrade)
BUILD=1 ./update.sh         # пересобрать локально, например после правки tools.conf
FORCE=1 ./update.sh         # пересоздать shell даже с активными сессиями
```

tmux-сессии живут в контейнере `shell`, и его пересоздание их завершает. Поэтому
`update.sh` отказывается трогать `shell` с активными сессиями без `FORCE=1`. Диалоги
агентов хранятся в `agenthome`, и после пересоздания сессии восстанавливаются
resume-командами. Обновление не меняет сессии Authelia, 2FA и пароль администратора.

### Обновление по кнопке

Страница `/update.html` запускает на хосте отдельный helper-контейнер: `./backup.sh` →
`git pull --ff-only` → `./update.sh` → `scripts/update-health.sh`. При ошибке обновления
или health-check helper откатывает код, конфиги и образы; данные томов не откатываются —
путь к бэкапу пишется в лог (`.agentport-update.log`).

- По умолчанию `shell` с активными сессиями не трогается; на странице есть чекбокс
  принудительного обновления.
- Если `git pull` недоступен (нет ключей), образы всё равно обновятся, ошибка попадёт в лог.
- Helper получает Docker socket и каталог репозитория — это осознанное расширение прав
  `power` (см. [docs/SECURITY.ru.md](docs/SECURITY.ru.md)).

### Бэкап и восстановление

```sh
./backup.sh                                    # все тома и конфиги в backups/
KEEP=14 BACKUP_DIR=/mnt/bak ./backup.sh        # хранить 14 копий на другом диске
CONFIRM=1 ./restore.sh backups/20261206-120000
BACKUP_PASSPHRASE='длинный пароль' ./backup.sh # шифрование AES-256, файлы .tgz.enc
```

Каждый бэкап содержит `SHA256SUMS`; `restore.sh` проверяет суммы до остановки
контейнеров. База Authelia (2FA) копируется консистентно через `sqlite3 .backup`.
Бэкапы из интерфейса не шифруются; каталог `backups/` содержит секреты. Пароль
шифрования храни отдельно — без него зашифрованный бэкап не восстановить.

### Автосон

`desktop`, `browser`, `dsh` и `hermes` останавливаются в 03:00. `SLEEP_AT=""` выключает
автосон, `SLEEP_SERVICES` задаёт список; вручную — `POST /api/power/sleep`.

### Удаление

```sh
make uninstall                              # стек, тома, образы, CA, hosts, конфиги
make purge                                  # то же и каталог репозитория
./scripts/uninstall.sh --dry-run            # показать, что будет удалено
```

Опции `uninstall.sh`: `--yes`, `--purge-repo`, `--keep-backups`, `--keep-ca`,
`--keep-images`. Общие образы (caddy, authelia, nginx), правила firewall и запись в
приложении-аутентификаторе скрипт не трогает.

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

Authelia проверяет пользователя до того, как запрос попадёт в сервис. `shell`, `dsh`,
`hermes` и `code` — контейнеры одного образа, подключённые к якорю `agent-net`:

- **общий `localhost`** — dev-сервер из любого инструмента доступен по
  `http://localhost:<порт>` всем остальным и общему браузеру;
- **общие процессы и tmux** — `ps` и `tmux ls` видят всё из любого инструмента;
- **общий `HOME`** — том `agenthome` в `/root`: логины CLI, история, настройки;
- **браузер** — в том же network namespace, но с отдельной файловой системой.

DSH и Hermes остаются отдельными приложениями: их чаты и сессии не объединяются.
`power` — отдельный контейнер управления (Docker API через `docker-socket-proxy`).

Занятые порты пода: `22`, `7681`, `8091`/`3080` (DSH), `8092–8095` (API), `9120`
(Hermes), `3010` (VS Code), `9222`/`9223` (CDP), `33100`/`33101` (Selkies). Порты
dev-серверов вроде `3000`, `5173`, `8000` свободны.

Структура репозитория:

```
compose*.yaml, Caddyfile*   сервисы, маршруты и TLS (public / localhost / ssh)
Dockerfile, tools.conf      образы shell / shell-hermes и набор агентов
start.sh, install.sh        мастер и установка; initial.sh, deploy-remote.sh
update.sh, backup.sh, restore.sh, vpn.sh
portal/                     портал (PWA), workspace и страницы управления
sessions/                   API сессий, оркестрация команд, worktree задач
projects/, git/, power/     API проектов; SSH и gh/glab; контейнеры, env, бэкапы
connectors/, secrets/       брокер подключений и хранилище секретов
cli-proxy/                  nginx перед ttyd, клиент Shell и общие скрипты терминалов
auth-proxy/, authelia/      тема и конфиг входа
desktop/, browser-cdp/      рабочий стол и CDP-мост
shell/, bin/                bashrc, skill; agentport, agentport-status, open-url
scripts/                    мастер, миграции, диагностика, CA, 2FA
tests/, docs/               тесты; архитектура, security, troubleshooting
```

Подробнее — [docs/ARCHITECTURE.ru.md](docs/ARCHITECTURE.ru.md).

## Безопасность

agentport рассчитан на одного владельца на личном сервере.

- **Вход** — Authelia с паролем и TOTP; наружу опубликованы только 80/443, остальные
  сервисы доступны только через Caddy.
- **Агентский под** — агенты, DSH, Hermes и VS Code имеют root внутри своих контейнеров,
  но не на хосте. Это одна доверительная зона с общим `HOME`, сетью и процессами.
- **Общий `localhost`** — страницы в общем браузере могут обращаться к внутренним портам
  пода. Не размещай там сервисы, которые нельзя показывать браузеру.
- **`power`** работает с Docker через `docker-socket-proxy` с allowlist, без raw
  `docker.sock`; RCE в `power` всё равно даёт разрешённые Docker-операции.
- **API** — мутирующие запросы требуют заголовок `X-Agentport: 1` и проверку `Origin`;
  действует rate limit (60/мин, для сессий — 300/мин) и аудит в томе `auditlog`.
- **Секреты** — `.env`, `.env.global`, `authelia/` и `secrets/` не коммитятся и имеют
  права `600`; глобальные переменные видны в `docker inspect`.
- **SSH** — только по ключам.

Полная модель — [docs/SECURITY.ru.md](docs/SECURITY.ru.md). Сообщить об уязвимости —
[SECURITY.ru.md](SECURITY.ru.md).

## API и CLI

Внутренние API слушают только сеть compose; снаружи к ним ведёт Caddy + Authelia.

**sessions** (`/api/sessions*`, порт 8092):

| Метод | Путь | Что |
|---|---|---|
| GET | `/` | сессии, доступные инструменты, статусы, активность, проекты |
| POST | `/start?name=`, `/kill?name=` | запуск и остановка tmux-сессии |
| POST | `/status?name=&state=` | статус агента (`working`/`waiting`/`done`/`unknown`) |
| POST | `/send?name=&key=`, `/type?name=&enter=1` | клавиша или текст в сессию |
| GET | `/capture?name=&lines=` | последний вывод |
| GET | `/wait?name=&timeout=&for=done\|exit` | ждать конца хода или выхода процесса |
| GET | `/events` | SSE-поток событий |
| POST | `/restore` | восстановить сессии и агентов |

Тот же сервис отдаёт `/api/clipboard`, `/api/sys`, `/api/push/*`, `PUT /upload?name=`
и API оркестрации (`/api/teams`, `/api/tasks`, `/api/integration/queue`).

**agent** (`/api/agent*`): `GET /capabilities`, `POST /open` (`{"url"}`),
`POST /notify` (`{"title","body","url","tag"}`), `POST /ui` (`open`/`focus`/`page`/`project`).

**git** (`/api/git*`, порт 8094): `GET /`, `POST /ssh`, `POST /hosts`, `POST /hosts/delete`,
`POST /auth/gh`, `POST /auth/token?provider=gh|glab`, `POST /auth/cancel`.

**projects** (`/api/projects*`, порт 8095): `GET` — список, `POST` — создать или
клонировать, `DELETE ?slug=` — удалить.

**power** (порт 8093): `/api/power/status`, `/services`, `/containers`, `/logs`,
`/diagnostics`, `/network`, `/docker`, `/backups`, `/update`, `/sleep`,
`/events?stream=status|services|update|backups` (SSE); `/api/env`, `/api/env/batch`,
`/api/env/apply`; `/api/secrets`, `/api/secrets/git-auth`; `/api/connectors`.

### CLI `agentport`

```sh
agentport status                                # сессии и статусы
agentport start codex                           # запустить; stop — остановить
agentport wait codex --for done --timeout 600   # ждать конца хода (--for exit — выхода)
agentport capture codex --lines 80
agentport send codex --text "fix the tests"     # или --key ctrl-c
agentport watch                                 # SSE-поток статусов

agentport open https://example.com              # общий Chromium
agentport browser tabs --json
agentport screenshot /workspace/shot.png
agentport notify "Нужно проверить результат" --title codex
agentport panel open claude --project my-app    # panel focus — переключить
agentport page /status.html
agentport project open my-app
agentport upload ./report.pdf
agentport capabilities                          # JSON с возможностями
agentport skill                                 # инструкция для агента
```

Команды `team`, `task`, `workspace`, `integration` и `models` описаны в
[разделе про оркестрацию](#команды-и-оркестрация) и в `agentport --help`. Тот же набор
установлен как skill `agentport` для Claude Code, Codex, OpenCode и DeepSeek Harness.
Панели и страницы открываются в уже открытом workspace; если пользователя может не быть
в портале, используй `agentport notify`. Снаружи контейнера:
`AGENTPORT_API=https://DOMAIN/api/sessions agentport status`.

## Диагностика

Начни с `make doctor`. Частые случаи:

- **Порты 80/443 заняты при установке** — `make ports`; останови старый стек
  (`docker compose -p <project> down`). `FORCE=1 ./install.sh` остановит старые
  контейнеры agentport, чужие сервисы не трогает.
- **Предупреждение о сертификате** — см. [«Сертификат»](#сертификат-локальный-ca), `make check-cert`.
- **Нет QR при привязке TOTP** — сначала нужен код из `authelia/notifications.txt` (`make 2fa-code`).
- **Вход без темы agentport** — `docker compose up -d --force-recreate --no-deps caddy auth-proxy authelia`, затем `make check-auth`.
- **`/env.html` не применяет изменения** — нажми «Применить всё заново»; лог — `.env-apply.log` и `docker compose logs power`.
- **`git pull`: Permission denied** — `make fix-perms`; не запускай git и редактор под sudo.
- **`docker compose`: «variable is not set»** — нет `.env` или команда запущена не из каталога проекта: `./install.sh` или `./scripts/migrate.sh`.
- **GUI не открывается** — `docker compose --profile gui ps`; включить: `docker compose --profile gui up -d desktop browser`.
- **Hermes не открывается** — он выключен по умолчанию: `HERMES=1` в `/env.html` или `./install.sh --with-hermes`.
- **Портал не отвечает** — `docker compose ps`, `docker compose logs --tail=40 caddy`.

Остальное — в [docs/TROUBLESHOOTING.ru.md](docs/TROUBLESHOOTING.ru.md).

## Ограничения

- один владелец, без мультитенантности;
- 5 экземпляров на CLI-инструмент;
- проект — это каталог с правилами, а не sandbox: агенты работают в одном контейнере;
- GUI только на x86_64, и это поток рабочего стола: печатать удобно, смотреть видео — нет;
- Hermes — отдельный вариант образа (+~2,8 ГБ), по умолчанию выключен.

## Разработка

Тесты: `make test` (`python3 -m unittest discover -s tests -v`); e2e — в `tests/e2e`.
CI проверяет compose-конфиг, shellcheck, ruff, mypy, покрытие, unittest, JS портала,
actionlint, hadolint и gitleaks; отдельно идут e2e через Caddy/Authelia, сборка образов
и Trivy. Правила для участников — [CONTRIBUTING.ru.md](CONTRIBUTING.ru.md), история
изменений — [CHANGELOG.md](CHANGELOG.md).

## Лицензия

[MIT](LICENSE) © Aleksandr Katrov
