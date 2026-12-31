# Troubleshooting

[English](TROUBLESHOOTING.md) · **Русский**

Сначала — `make doctor`: он проверяет Docker, `.env`, контейнеры, порты, hosts и CA.
Самые частые случаи собраны в [README](../README.ru.md#диагностика); здесь — остальные.

## Установка, вход и сертификаты

- **CA не доверен** — `make check-cert`; `./scripts/trust-local-ca.sh DOMAIN`; на macOS —
  Keychain. Подробно — [README → «Сертификат»](../README.ru.md#сертификат-локальный-ca).
- **Порты заняты** — `make ports`; останови старый стек.
- **Вход без темы agentport** — если в `Caddyfile` нет `reverse_proxy auth-proxy`,
  установка старая: `./install.sh --upgrade`.
- **Нет QR при привязке TOTP и нет `authelia/notifications.txt`** —
  `docker compose logs authelia --tail=30` и
  `docker compose exec authelia sh -c 'id; ls -la /config'`.
- **2FA перестала работать после переустановки** — TOTP зашифрован прежним ключом
  хранилища. `make reset-2fa` (сделает бэкап базы) и привяжи 2FA заново. `--force`
  сохраняет ключ, пока `authelia/db.sqlite3` на месте.
- **Образы не скачиваются** — GHCR недоступен: `./install.sh --build` или
  `BUILD=1 ./update.sh`.
- **`docker compose pull` — no such service** — тяни сервис (`shell`), а не образ.
- **Долгий pull `shell-hermes`** — образ ~13 ГБ; дальше Docker тянет только изменённые слои.
- **`make: command not found`** — `sudo apt install make`; все команды можно запускать и
  напрямую (`./scripts/doctor.sh`, `./update.sh`).

## Портал и workspace

- **502 на CLI/API** — `docker compose ps`; `docker compose logs shell power --tail=50`;
  проверь, что `shell` и `power` здоровы.
- **Белый экран после обновления, не сменился язык или тема** — `Ctrl+Shift+R`: service
  worker мог закешировать старую статику. Выбор языка и темы хранится в `localStorage`.
- **«Связь с сервером потеряна» или заглушка «Ожидание связи…»** — обычно перезапускается
  Caddy или `power`; workspace переподключится и пересоздаст инструменты сам. Уведомление
  доступно по иконке колокольчика внизу сайдбара. Проверь `docker compose ps` и
  `docker compose logs --tail=40 caddy power`.
- **GUI не встраивается в панель** — iframe не даёт принять предупреждение о сертификате:
  сначала поставь CA. Если TLS в порядке, пересоздай Caddy (`docker compose up -d caddy`)
  или открой сервис кнопкой «В новой вкладке».
- **Внутренняя страница открылась не там после обновления** — workspace хранит URL панели
  в `localStorage` (`agentport:ws-panes`); обнови страницу.
- **VS Code открывает «NO FOLDER OPENED» после переключения вкладки браузера** — пересоздай
  Caddy, чтобы на code-хосте появился мост `/__agentport/folder.html`
  (`docker compose up -d --force-recreate --no-deps caddy`), и один раз открой проект в
  VS Code — дальше портал восстанавливает последнюю папку.
- **Уведомление об обновлении не исчезает** — перезагрузи портал или закрой его крестиком
  в попапе. Если обновление действительно упало — лог на `/update.html`.
- **PWA не предлагает установку** — нужен HTTPS и Chrome/Edge/Android; на iOS — вручную:
  «Поделиться → На экран „Домой“».
- **Push не приходит** — разреши уведомления на `/notifications.html`; проверь
  `/root/.agentport/vapid.json` и `docker compose logs shell | grep -i push`.

## Терминал и агенты

- **Shell показывает «Не удалось подключиться…»** — клиент пытался 10 минут. Нажми Enter
  или само сообщение; при возврате сети или вкладки он пробует снова сам.
- **Агент не завершается** — `docker compose exec shell tmux ls`, затем
  `tmux kill-session -t <имя>`.
- **Статус «—»** — у агента нет хуков: видна только последняя активность. Для Codex проверь
  `notify` в `~/.codex/config.toml` (`["agentport-status", "done"]`).
- **Восстановление не вернуло агента** — `docker compose logs shell | grep audit` (строки
  `action=restore`); том `agenthome` не должен быть пересоздан.

## Проекты и Git

- **Клон проекта не работает** — проверь SSH/`gh`/`glab` на странице Git;
  `docker compose logs shell | grep projects`. Допустимы URL `git@`/`https`/`ssh`,
  slug — `[a-z0-9.-]`.
- **Проект не появился** — каталог должен лежать в `/workspace/projects`:
  `docker compose exec shell ls /workspace/projects`; `GET /api/projects`.
- **`ssh`/`git`: Connection timed out** — см.
  [README → «Корпоративные ресурсы за VPN»](../README.ru.md#корпоративные-ресурсы-за-vpn).
