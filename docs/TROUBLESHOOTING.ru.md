# Troubleshooting

[English](TROUBLESHOOTING.md) · **Русский**

Сначала:

```sh
make doctor
```

- **502 на CLI/API** — `docker compose ps`; `docker compose logs shell power
  --tail=50`; проверь, что shell/power здоровы.
- **CA не доверен** — `make check-cert`; `./scripts/trust-local-ca.sh DOMAIN`;
  на macOS — Keychain (см. `platform.sh`).
- **`git pull`: Permission denied** — `make fix-perms`; не запускай git/редактор
  под sudo.
- **`docker compose pull` — no such service** — тяни сервис (`shell`), а не образ.
- **Белый экран после update** — `Ctrl+Shift+R`; проверь `/api/sessions` и
  `docker compose logs power`.
- **GigaChat/агент не завершается** — `docker compose exec shell tmux ls`;
  `kill-session -t <name>`.
- **Порты заняты** — `make ports`; останови старый стек.
- **Долгий pull shell-hermes** — образ ~13 ГБ; дальше Docker тянет только
  изменённые слои.

- **клон проекта не работает** — проверь SSH/`gh`/`glab` на странице Git;
  `docker compose logs shell | grep projects`; URL `git@`/`https`/`ssh`, slug `[a-z0-9.-]`.
- **проект не появился** — каталог должен быть в `/workspace/projects`:
  `docker compose exec shell ls /workspace/projects`; `GET /api/projects`.
- **не удаляется проект** — «Удалить» с подтверждением; `DELETE /api/projects?slug=…`;
  каталог удаляется полностью.
- **интерфейс не перевёлся или не применилась тема** — `Ctrl+Shift+R`
  (service worker мог закешировать старые `i18n.js`/`theme.js`); выбор хранится
  в `localStorage`.
- **внутренняя страница открылась не там после обновления** — workspace хранит
  URL панели в `localStorage`; проверь `agentport:ws-panes`, обнови страницу.
- **кнопка «Назад» после обновления панели** — должна возвращать в «Управление»
  или на предыдущую внутреннюю страницу; если нет, проверь `portal/ui.js` и
  пересобери/обнови статику портала.
- **уведомление «Связь с сервером потеряна» или заглушка «Ожидание связи…»** — обычно
  перезапускается Caddy/power; workspace переподключится и пересоздаст инструменты.
  Уведомление доступно по иконке колокольчика внизу сайдбара.
  Проверь `docker compose ps` и `docker compose logs --tail=40 caddy power`.
- **VS Code после переключения вкладки браузера открывает «NO FOLDER OPENED»** —
  обнови проект и пересоздай Caddy, чтобы на code-хосте появился мост
  `/__agentport/folder.html` (`docker compose up -d --force-recreate --no-deps caddy`).
  Один раз открой проект в VS Code; дальше портал восстанавливает последнюю папку
  из browser-состояния VS Code.
- **уведомление об обновлении не исчезает после завершения** — перезагрузи портал;
  уведомление также можно скрыть крестиком в попапе у иконки в сайдбаре. Если
  обновление действительно упало, открой `/update.html` и проверь лог.
