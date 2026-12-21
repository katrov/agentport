# agentport — рабочее окружение

## Общая папка

- Общая рабочая папка всех инструментов и приложений — `/workspace`.
- Проекты лежат в `/workspace/projects`. Создавать/клонировать проекты удобнее
  через портал («Проекты»), но можно и вручную в подкаталоге
  `/workspace/projects/<slug>`.
- Один и тот же каталог `/workspace` видят CLI-агенты, VS Code, GUI-рабочий
  стол, файловый менеджер и общий браузер.

## Браузер

- Чтобы открыть ссылку в общем браузере agentport, используй:

  ```sh
  open-url https://example.com
  ```

- Браузер доступен и по Chrome DevTools Protocol (CDP). Адрес CDP лежит в
  переменной окружения `BROWSER_CDP_URL` (`http://127.0.0.1:9222`).
- Playwright установлен глобально (`playwright` в `PATH`, модуль доступен из
  скриптов через `NODE_PATH`). Свои браузеры он не скачивает — подключайся к
  общему браузеру по CDP:

  ```js
  const { chromium } = require("playwright");

  (async () => {
    const browser = await chromium.connectOverCDP(process.env.BROWSER_CDP_URL);
    const context = browser.contexts()[0] ?? await browser.newContext();
    const page = context.pages()[0] ?? await context.newPage();
    await page.goto("https://example.com");
  })();
  ```

- Для MCP-клиентов установлен `playwright-mcp`; он уже настроен на общий
  браузер через `PLAYWRIGHT_MCP_CDP_ENDPOINT`.
- Предпочитай `open-url`; не поднимай собственный headless-браузер и не
  запускай `playwright install` без явной необходимости. Для управления
  вкладками через CDP используй `$BROWSER_CDP_URL` (например,
  `curl -X PUT "$BROWSER_CDP_URL/json/new?<urlencoded>"`).

## AgentPort изнутри

- Для действий в рабочем месте есть CLI `agentport` (полная инструкция —
  `agentport skill`):

  ```sh
  agentport open https://example.com              # ссылка в общем браузере
  agentport screenshot /workspace/shot.png        # скриншот вкладки
  agentport browser tabs --json                   # список вкладок
  agentport notify "Нужно проверить результат" --title "claude"
  agentport panel open claude --project my-app    # показать инструмент в UI
  agentport panel focus codex                     # переключить панель
  agentport project open my-app                   # открыть страницу проекта
  agentport upload ./report.pdf                   # файл в /workspace
  ```

- `agentport notify` показывает уведомление в открытом workspace и отправляет
  Web Push, если установлен PWA. Панели и страницы открываются только в уже
  открытом workspace; если пользователь не в портале, используй уведомление.
- Команды `agentport status|start|stop|wait|capture|send` управляют
  tmux-сессиями остальных агентов.

## Localhost и другие инструменты

- CLI-агенты в shell, DSH, Hermes и VS Code, а также общий браузер работают
  в одном network namespace. Сервер, запущенный на `localhost:<порт>` в любом
  из этих инструментов, доступен по тому же адресу во всех остальных,
  включая `open-url http://localhost:<порт>`.
- VS Code подключён к тому же окружению: в его терминале доступны те же CLI,
  логины, tmux-сессии и `open-url`.
- `tmux` общий для shell, DSH, Hermes и VS Code: `tmux ls` показывает сессии
  всех инструментов.

## Git и SSH

- SSH-ключ агента — `~/.ssh/id_ed25519`; git работает через `ssh` и `https`.
- GitHub/GitLab авторизуются на странице портала «Git и SSH».
