# agentbox

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![checks](https://github.com/katrov/agentbox/actions/workflows/checks.yml/badge.svg)](https://github.com/katrov/agentbox/actions/workflows/checks.yml)
[![images](https://github.com/katrov/agentbox/actions/workflows/images.yml/badge.svg)](https://github.com/katrov/agentbox/actions/workflows/images.yml)

Self-hosted браузерное рабочее место для AI-агентов: один домен, вход с TOTP,
портал инструментов, терминалы с root внутри контейнера, GUI-приложения и веб-интерфейсы агентов.

![Портал agentbox](docs/screenshots/portal.png)

## Что умеет

- **CLI-агенты в браузере** — Claude Code, Codex, Qwen, Kimi, OpenCode, Hermes, Cursor Agent, Devin, Antigravity CLI, GLM, чистый shell. Каждый живёт в своей tmux-сессии и переживает закрытие вкладки.
- **GUI-приложения** — удалённый XFCE-рабочий стол (Selkies) с Cursor и Antigravity, запуск конкретного приложения из портала.
- **Веб-интерфейсы** — DeepSeek Harness и Hermes Desktop, каждый за своим шлюзом входа.
- **Файлы** — dufs поверх того же `/workspace`, что видят агенты: загрузка, скачивание, удаление.
- **Один вход** — Authelia с паролем и TOTP на все поддомены.
- **Портал** — поиск, недавние, статусы сервисов, кнопки питания, тумблеры агентов.
- **Экономия памяти** — остановка `desktop`/`dsh`/`hermes` по расписанию и вручную.
- **Эксплуатация** — healthchecks, лимиты, ротация логов, бэкап/восстановление, обновление с защитой сессий.

## Архитектура

```
                       ┌──────────── Caddy (TLS, маршрутизация) ────────────┐
интернет ── 443 ──────►│  authelia  ── forward_auth ──►  app / cli / gui     │
                       │                                 dsh / files / hermes│
                       └───────┬───────────────┬───────────────┬────────────┘
                               │               │               │
                          shell (ttyd)     desktop         dsh / hermes
                          tmux + агенты    XFCE + IDE      веб-интерфейсы
                               │               │               │
                          workspace         desktop_home    dshhome / hermeshome
```

Authelia проверяет пользователя до того, как запрос попадёт в сервис.
Сессии агентов живут в tmux внутри `shell`; состояние — в volume'ах.

## Требования

- Linux x86_64 с Docker и compose v2;
- домен (портал — сам `DOMAIN`, сервисы — его поддомены);
- открытые 80/443;
- 8 ГБ RAM (GUI + IDE), 2 vCPU, ~50 ГБ диска (образы крупные: агенты и Electron-IDE);
- для GUI-части — только x86_64: .deb Cursor и Antigravity под ARM нет.

## Быстрый старт

```sh
git clone https://github.com/katrov/agentbox.git
cd agentbox
./install.sh
```

Скрипт спросит домен, email и пароль, сгенерирует секреты, соберёт образы и поднимет стек.

Неинтерактивно:

```sh
DOMAIN=agentbox.example.com ACME_EMAIL=me@example.com ADMIN_PASSWORD='...' ./install.sh
```

### DNS

```
A   agentbox.example.com        <IP>
A   *.agentbox.example.com      <IP>
```

Wildcard покрывает `cli`, `gui`, `dsh`, `files`, `hermes`, `auth`.
Можно и отдельными записями — `install.sh` печатает оба варианта.

### Вход

1. открыть `https://DOMAIN`;
2. Authelia: логин и пароль;
3. при первом входе — регистрация TOTP;
4. портал.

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
hermes=0   # тяжёлый: ~2.8 ГБ и ~15 минут сборки
```

`1` — ставить, `0` — пропустить. После правки: `docker compose up -d --build`.
Портал сам скроет карточки инструментов, которых нет в образе.

### Переменные `.env`

| Переменная | Назначение |
|---|---|
| `DOMAIN`, `ACME_EMAIL` | домен и email для Let's Encrypt |
| `APP_HOST`…`AUTH_HOST` | хосты сервисов |
| `TZ` | часовой пояс |
| `HERMES_WEB_PASSWORD` | пароль Hermes Desktop (логин `agentbox`) |
| `GLM_API_KEY` | необязательный ключ Z.ai |
| `SLEEP_AT`, `SLEEP_SERVICES` | автосон тяжёлых сервисов |

Пример — [.env.example](.env.example).

## Безопасность

- вход только через Authelia, политика `two_factor` для всех сервисов;
- агенты имеют root **внутри контейнера**, но не на хосте;
- `ttyd`, `dufs`, `dsh`, `hermes` не публикуются наружу — только через Caddy;
- `docker-socket-proxy` даёт `power`-сервису только операции с контейнерами,
  `docker.sock` смонтирован read-only, но сам прокси — чувствительная точка.
  Не публикуй его порт и не давай доступ недоверенным пользователям;
- секреты (`.env`, `authelia/`) не коммитятся и должны иметь `chmod 600`;
- проект рассчитан на одного владельца. Многопользовательской изоляции нет.

Если нашёл уязвимость — [SECURITY.md](SECURITY.md).

## Эксплуатация

```sh
make up        # собрать и запустить
make logs      # логи
make ps        # статус
make backup    # бэкап
make update    # обновление с защитой сессий
```

### Обновление и сессии

`tmux`-сессии живут внутри контейнера `shell`. Пересоздание или перезапуск
контейнера их завершает. `update.sh` проверяет активные сессии и отказывается
пересоздавать `shell` без `FORCE=1`.

Сами диалоги агентов сохраняются в volume `agenthome` и восстанавливаются
командами `claude --resume`, `codex resume`, `opencode --continue`,
`kimi --continue`, `hermes --resume`.

### Бэкап и восстановление

```sh
./backup.sh                          # все volume'ы + конфиги в backups/
KEEP=14 BACKUP_DIR=/mnt/bak ./backup.sh
CONFIRM=1 ./restore.sh backups/20261206-120000
```

### Автосон

По умолчанию `desktop`, `dsh`, `hermes` останавливаются в 03:00;
`SLEEP_AT=""` выключает, `SLEEP_SERVICES` задаёт список.
Ручной запуск: `POST /api/power/sleep`.

## Агенты и авторизация

Авторизация почти везде рассчитана на удалённый браузер:

| Агент | Команда |
|---|---|
| Claude Code | `claude setup-token` — открыть URL и вставить код |
| Codex | `codex login --device-auth` |
| Kimi | `kimi login` — device-code |
| Cursor | `cursor-agent login` — открыть ссылку, CLI ждёт |
| OpenCode | `opencode auth login` |
| Qwen | `qwen --openai-api-key ...` |
| Hermes CLI | `hermes portal login --no-browser` |
| Devin | `devin auth login` |
| GLM | `glm` — ключ Z.ai при первом запуске |

Токены сохраняются в `/root` (volume `agenthome`).

## Структура

```
Caddyfile              маршруты и TLS
compose.yaml           сервисы
Dockerfile             shell-образ: ttyd, tmux, агенты
tools.conf             какие агенты собирать
install.sh             установка с нуля
update.sh              обновление с защитой сессий
backup.sh / restore.sh бэкап и восстановление
portal/                статический портал (PWA)
authelia/              конфиг и ассеты входа
auth-proxy/            nginx, вставляющий пиксельную тему в Authelia
desktop/               webtop + Cursor/Antigravity
sessions/              API статуса и управления tmux
power/                 управление контейнерами и автосон
dsh/, hermes-web/      шлюзы веб-интерфейсов
```

## Ограничения

- один владелец, без мультитенантности;
- GUI только x86_64;
- Hermes добавляет ~2.8 ГБ к образу;
- полноценный GUI — это поток рабочего стола: печатать удобно, видео — нет.

## Лицензия

[MIT](LICENSE) © Aleksandr Katrov
