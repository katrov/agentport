---
name: agentport
description: >
  Use inside AgentPort when a task needs the shared Chromium browser, a screenshot,
  the workspace UI, project page, file upload, a user notification, or control of
  another agent session.
---

# AgentPort

AgentPort — общее рабочее место агентов и человека. Все CLI-агенты, VS Code,
GUI-рабочий стол и общий Chromium работают на одном сервере в одном окружении.

## Что использовать

- `agentport open <url>` — открыть http(s)-ссылку в общем Chromium.
- `agentport browser tabs [--json]` — список вкладок общего браузера.
- `agentport screenshot [path] [--url <substring>]` — PNG-скриншот вкладки.
  По умолчанию файл пишется в `/workspace/agentport-screenshot.png`.
- `agentport notify "<текст>" [--title "<заголовок>"] [--url "/"]` — показать
  уведомление пользователю: тост/Notification в открытом workspace и Web Push
  в установленном PWA. Если сообщение начинается с `-`, передай его через stdin:
  `agentport notify -`.
- `agentport panel open <tool> [--session <name>] [--project <slug>]` — открыть
  инструмент в панели workspace. Примеры: `claude`, `codex`, `shell`,
  `app:projects`, `app:files`, `app:code`, `app:browser`.
- `agentport panel focus <tool> [--session <name>]` — переключиться на уже
  открытую панель, а если её нет — открыть.
- `agentport page /status.html` — открыть внутреннюю страницу AgentPort.
- `agentport project open <slug>` — открыть страницу проекта в портале.
- `agentport upload <file> [--name <name>]` — загрузить файл в `/workspace`.
- `agentport start <name> [--project <slug>]`, `stop`, `capture`, `send`,
  `wait`, `status`, `watch` — управление tmux-сессиями агентов.
- `agentport capabilities` — JSON с доступными командами и состоянием браузера,
  уведомлений и UI.

## Оркестрация (команды и задачи)

- `agentport team list|show|create|lead|start` — команды, смена и запуск лида.
- `agentport team members <team>` — участники и их состояние. Добавь участника через `agentport team member <team> --name <имя> --tool <tool> [--role <роль>] [--model <модель>] [--instructions <текст>] [--enabled true|false]`. Для правки передай `--id <member>` и только изменяемые поля. Удаление: `agentport team remove-member <team> <member>`.
- `agentport team settings <team> [--max-parallel 1..16] [--auto-integrate true|false] [--budget-seconds 0..604800] [--run-budget-seconds 0..604800] [--require-review true|false] [--reviewer-role <роль>] [--max-attempts 1..8]` — лимит одновременных задач, времени одной задачи и всего запуска (0 — без лимита), обязательное ревью перед интеграцией, роль участника-ревьюера (при `--require-review true` ревьюер назначается автоматически), автоматическая интеграция и число авто-повторов потерянного worker (по умолчанию 2).
- `agentport team run <team>` — новый автономный запуск с настроенным лидом или по существующим задачам без него. `agentport team pause <team>` и `agentport team resume <team>` — пауза и продолжение текущего запуска. `team start` запускает только лида.
- `agentport team events <team>` — журнал, новые события сверху. `agentport team message <team> --message "..."` — сообщение лиду.
- `agentport task list|show|create|assign|accept|progress|ask|done|fail|cancel|reopen|enqueue|review|prune|attempts` — задачи.
- `task attempts <id>` — история попыток задачи: статус, причина отказа, время, итог.
- `task prune <id>` — удалить worktree и ветки завершённой задачи (активную не трогает; повторно можно перезапустить через `task reopen`).
- `task review <task> --decision approved|rejected [--summary "..."]` — подтверждение или отклонение результата перед интеграцией, если у команды включён review gate.
- `task create --depends-on id1,id2 --role qa --priority 0` — зависимости от существующих задач той же команды, роль исполнителя (без роли — любой), приоритет от 0 (высший) до 3, по умолчанию 2. Пока `blocked_by` не пуст, задача остаётся в очереди без назначения.
- `task create --repos app/app --scopes 'app/app:src/**,app/app:tests/**'` — области записи. Без них разрешены все выбранные репозитории; при заданных масках остальные пути только для чтения.
- `task create --base-branch feature` — ветка, от которой создаётся worktree задачи (по умолчанию ветка репозитория из манифеста). Возврат родителя в очередь (`task reopen`) каскадно возвращает зависимые задачи.
- `agentport models <tool>` — доступные модели инструмента (для `--model`).
- `agentport workspace <task>` — список worktree задачи.
- `agentport integration queue` — очередь интеграции.
- Конфликт интеграции: если `agentport task show <id>` в статусе `conflict`, конфликтующие файлы перечислены в `conflicts`. Верни задачу в очередь (`task reopen <id>`), переназначь исполнителя — в `TASK.md` будет указано смержить интеграционную ветку `agentport/integration/<проект>/<репо>` в ветку задачи, разрешить конфликты и закоммитить.

Пример для существующей команды без автоматического лида (`team` — её ID):

```sh
agentport team member "$team" --name Анна --tool codex --role dev
agentport team member "$team" --name Иван --tool codex --role qa
agentport team settings "$team" --max-parallel 2 --auto-integrate false
first=$(agentport task create --team "$team" --title 'Описать формат отчёта' --role dev | jq -r .id)
agentport task create --team "$team" --title 'Проверить формат' --depends-on "$first" --role qa --priority 1
agentport team run "$team"
agentport team events "$team"
```

Когда исполняешь задачу оркестратора:

- сначала подтверди назначение: `agentport task accept "$AGENTPORT_TASK_ID"`. При отказе остановись. Прочитай `TASK.md` и закоммить проверенные изменения до `done`;
- работай только внутри своего task workspace (его путь виден в
  `agentport workspace <id>`, а переменные окружения — в `env.json`);
- сообщай о ходе работы: `agentport task progress "$AGENTPORT_TASK_ID" --message "..."`; вопрос лиду — `agentport task ask "$AGENTPORT_TASK_ID" --message "..."`. CLI берёт номер попытки из `AGENTPORT_TASK_ATTEMPT`. При отказе из-за устаревшей попытки остановись, не меняй ID и номер попытки;
- по завершении вызови `agentport task done <id> --summary "..."`,
  при ошибке — `agentport task fail <id> --summary "..."`;
- до завершения запиши итог в `RESULT.md` в корне task workspace. Отмена сохраняет worktree; для повторного назначения вызови `task reopen`, затем `task assign`. После интеграции/отмены worktree освобождается через `task prune <id>`.

Если в окружении есть `AGENTPORT_TEAM_ID` и `AGENTPORT_TEAM_ROLE`:

- `lead` — ты лид команды: доска `agentport team show $AGENTPORT_TEAM_ID`,
  создавай задачи (`agentport task create --team ...`), при автономном запуске указывай роли и зависимости и оставляй назначение планировщику. В ручном режиме назначай исполнителей
  (`agentport task assign <task> --tool <tool> --model <model>`; список моделей —
  `agentport models <tool>`), проверяй результаты.
  Сам задачи не выполняй — управляй через доску.
- `worker` — ты исполнитель задачи `AGENTPORT_TASK_ID`: работай в своём
  workspace и заверши её через `agentport task done|fail`.

## Правила

- Панели, страницы и проекты открываются в **уже открытом** workspace. Если
  клиентов нет, команда вернёт предупреждение; используй `agentport notify`,
  чтобы пользователь увидел сообщение, или попроси его открыть портал.
- Скриншот выбранной вкладки лучше делать с `--url <часть адреса>`: вкладок
  может быть несколько. Для полной automation-работы с браузером используй
  Playwright MCP (`playwright-mcp`) и `BROWSER_CDP_URL`; не запускай отдельный
  headless-браузер без необходимости.
- Перед открытием URL дождись готовности сервиса `browser` (профиль GUI). Если
  браузер не запущен, `agentport open` вернёт ошибку.
- Не вставляй секреты в текст уведомлений. Файл, загруженный через
  `agentport upload`, доступен всем инструментам в `/workspace`.
- Эта инструкция установлена как skill `agentport` для Claude Code, Codex,
  OpenCode и DeepSeek Harness. Полную версию всегда можно вывести командой
  `agentport skill`.
