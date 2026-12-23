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
- `agentport task list|show|create|assign|done|fail|enqueue` — задачи.
- `agentport models <tool>` — доступные модели инструмента (для `--model`).
- `agentport workspace <task>` — список worktree задачи.
- `agentport integration queue` — очередь интеграции.

Когда исполняешь задачу оркестратора:

- работай только внутри своего task workspace (его путь виден в
  `agentport workspace <id>`, а переменные окружения — в `env.json`);
- по завершении вызови `agentport task done <id> --summary "..."`,
  при ошибке — `agentport task fail <id> --summary "..."`;
- итог также запиши в `RESULT.md` в корне task workspace.

Если в окружении есть `AGENTPORT_TEAM_ID` и `AGENTPORT_TEAM_ROLE`:

- `lead` — ты лид команды: доска `agentport team show $AGENTPORT_TEAM_ID`,
  создавай задачи (`agentport task create --team ...`), назначай исполнителей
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
