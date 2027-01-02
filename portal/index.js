const HOSTS = window.AGENTPORT_HOSTS || (() => {
    const h = location.hostname;
    const base = h.startsWith("app.") ? h.slice(4) : h;
    const scheme = location.protocol;
    const port = location.port ? ":" + location.port : "";
    const origin = (name) => scheme + "//" + name + "." + base + port;
    return {
      app: scheme + "//" + h + port,
      cli: origin("cli"),
      gui: origin("gui"),
      dsh: origin("dsh"),
      files: origin("files"),
      hermes: origin("hermes"),
      code: origin("code"),
      editors: ["code", "nvim", "helix", "micro"],
      defaultEditor: "code",
      auth: origin("auth")
    };
  })();

  const guiEnabled = HOSTS.guiEnabled !== 0;
  const hermesEnabled = HOSTS.hermesEnabled !== 0;

  // Редакторы: включённые (EDITORS) и редактор по умолчанию (DEFAULT_EDITOR).
  const editorKeys = ["code", "nvim", "helix", "micro"];
  const enabledEditors = new Set(
    (Array.isArray(HOSTS.editors) ? HOSTS.editors : ["code", "nvim", "helix", "micro"])
      .map((s) => String(s).toLowerCase())
      .filter((s) => editorKeys.includes(s))
  );
  const defaultEditor = enabledEditors.has(String(HOSTS.defaultEditor || "").toLowerCase())
    ? String(HOSTS.defaultEditor).toLowerCase()
    : "code";

  const url = (name) => {
    const base = HOSTS[name];
    return base ? String(base).replace(/\/$/, "") + "/" : "";
  };
  const cliBase = url("cli");
  const guiBase = url("gui");
  const authBase = url("auth");
  const dshBase = url("dsh");
  const filesBase = url("files");
  const hermesBase = url("hermes");
  const codeBase = url("code");


  const ICONS = {
    "claude": [
      "...##...",
      "...##...",
      ".#.##.#.",
      "..####..",
      "..####..",
      ".#.##.#.",
      "...##...",
      "...##..."
    ],
    "codex": [
      "#.....#.",
      ".#...#..",
      "..#.#...",
      "...#....",
      "..#.#...",
      ".#...#..",
      "#.....#.",
      "........"
    ],
    "qwen": [
      "..###...",
      ".#...#..",
      ".#...#..",
      ".#...#..",
      ".#.#.#..",
      ".#..#...",
      "..##..#.",
      "........"
    ],
    "grok": [
      "..####..",
      ".#....#.",
      ".#......",
      ".#..###.",
      ".#....#.",
      ".#....#.",
      "..####..",
      "........"
    ],
    "kimi": [
      ".#...#..",
      ".#..#...",
      ".#.#....",
      ".##.....",
      ".#.#....",
      ".#..#...",
      ".#...#..",
      "........"
    ],
    "devin": [
      "####....",
      ".#..#...",
      ".#...#..",
      ".#...#..",
      ".#...#..",
      ".#..#...",
      "####....",
      "........"
    ],
    "agy": [
      "..###...",
      ".#...#..",
      ".#...#..",
      ".#####..",
      ".#...#..",
      ".#...#..",
      ".#...#..",
      "........"
    ],
    "gigachat": [
      "..####..",
      ".#....#.",
      ".#......",
      ".#..##..",
      ".#....#.",
      ".#....#.",
      "..####..",
      "........"
    ],
    "controls": [
      "..####..",
      ".#....#.",
      ".#.##.#.",
      ".#.##.#.",
      ".#....#.",
      ".#....#.",
      "..####..",
      "........"
    ],
    "glm": [
      "..###...",
      ".#...#..",
      ".#......",
      ".#.####.",
      ".#...#..",
      ".#...#..",
      "..###...",
      "........"
    ],
    "opencode": [
      "..###...",
      ".#...#..",
      ".#...#..",
      ".#...#..",
      ".#...#..",
      ".#...#..",
      "..###...",
      "........"
    ],
    "hermes": [
      ".#...#..",
      ".#...#..",
      ".#...#..",
      ".#####..",
      ".#...#..",
      ".#...#..",
      ".#...#..",
      "........"
    ],
    "omp": [
      "...##...",
      "..####..",
      ".######.",
      "########",
      ".######.",
      "..####..",
      "...##...",
      "........"
    ],
    "code": [
      "##....##",
      "##....##",
      ".######.",
      "..#..#..",
      "..#..#..",
      ".######.",
      "##....##",
      "##....##"
    ],
    "browser": [
      "..####..",
      ".#....#.",
      "#..##..#",
      "#.####.#",
      "#.####.#",
      "#..##..#",
      ".#....#.",
      "..####.."
    ],
    "files": [
      ".###....",
      "#...#...",
      "#...####",
      "#......#",
      "#......#",
      "#......#",
      "########",
      "........"
    ],
    "shell": [
      "##......",
      ".##.....",
      "..##....",
      "...##...",
      "..##....",
      ".##.....",
      ".....###",
      "........"
    ],
    "dsh": [
      "..#..#..",
      ".######.",
      "##....##",
      "#......#",
      "#......#",
      "##....##",
      ".######.",
      "..#..#.."
    ],
    "desktop": [
      "########",
      "#......#",
      "#......#",
      "#......#",
      "########",
      "...##...",
      "..####..",
      "........"
    ],
    "git": [
      "..####..",
      ".#....#.",
      ".#....#.",
      "..####..",
      ".....#..",
      ".....#..",
      "...##...",
      "........"
    ],
    "projects": [
      "........",
      ".##..##.",
      ".##..##.",
      "........",
      ".##..##.",
      ".##..##.",
      "........",
      "........"
    ],
    "tasks": [
      "########",
      "#......#",
      "#.##.#.#",
      "#......#",
      "#.##.#.#",
      "#......#",
      "########",
      "........"
    ],
    "team": [
      "..#...#.",
      ".###.###",
      "..#...#.",
      "........",
      ".######.",
      "##.##.##",
      "##.##.##",
      "........"
    ],
    "nvim": [
      "##....##",
      "###...##",
      "####..##",
      "##.##.##",
      "##..####",
      "##...###",
      "##....##",
      "........"
    ],
    "helix": [
      "##....##",
      "##....##",
      "##....##",
      "########",
      "##....##",
      "##....##",
      "##....##",
      "........"
    ],
    "micro": [
      "##....##",
      "###..###",
      "########",
      "##.##.##",
      "##....##",
      "##....##",
      "##....##",
      "........"
    ]
  };

  const ICON_COLORS = {
    "claude": ["#d97757", "#f3b39c"],
    "codex": ["#9aa4b2", "#f6f7f9"],
    "qwen": ["#6ea8fe", "#b9d2ff"],
    "grok": ["#c3c7d1", "#e2f2c4"],
    "kimi": ["#a78bfa", "#d8ccff"],
    "devin": ["#7fb238", "#c8e6a0"],
    "agy": ["#93c84f", "#e2f2c4"],
    "glm": ["#5eead4", "#bcfff2"],
    "controls": ["#8f93a0", "#c3c7d1"],
    "gigachat": ["#7fb238", "#c8e6a0"],
    "opencode": [
      "..###...",
      ".#...#..",
      ".#...#..",
      ".#...#..",
      ".#...#..",
      ".#...#..",
      "..###...",
      "........"
    ],
    "hermes": [
      ".#...#..",
      ".#...#..",
      ".#...#..",
      ".#####..",
      ".#...#..",
      ".#...#..",
      ".#...#..",
      "........"
    ],
    "files": [
      ".###....",
      "#...#...",
      "#...####",
      "#......#",
      "#......#",
      "#......#",
      "########",
      "........"
    ],
    "opencode": ["#e6e9ef", "#93c84f"],
    "omp": ["#f59e42", "#ffd8a8"],
    "hermes": ["#c084fc", "#e9d5ff"],
    "code": ["#23a8f2", "#9ad8ff"],
    "browser": ["#4fc3f7", "#b3e5fc"],
    "files": ["#d9a441", "#f0c464"],
    "shell": ["#c3c7d1", "#f6f7f9"],
    "dsh": ["#4f8cff", "#a9c7ff"],
    "desktop": ["#8b93a7", "#d4d9e3"],
    "git": ["#6ea8fe", "#b9d2ff"],
    "projects": ["#7fb238", "#a9d16b"],
    "tasks": ["#93c84f", "#e2f2c4"],
    "team": ["#93c84f", "#e2f2c4"],
    "nvim": ["#57a143", "#a3e635"],
    "helix": ["#a78bfa", "#e9d8fd"],
    "micro": ["#38bdf8", "#bae6fd"]
  };

  function iconSvg(id) {
    const map = ICONS[id] || (id === "ghostty-shell" ? ICONS.shell : null);
    const colors = ICON_COLORS[id] ||
      (id === "ghostty-shell" ? ICON_COLORS.shell : null) ||
      ["#c3c7d1", "#f6f7f9"];
    if (!map) return "";
    let rects = "";
    map.forEach((row, y) => {
      [...row].forEach((ch, x) => {
        if (ch === ".") return;
        const fill = ch === "+" ? colors[1] : colors[0];
        rects += '<rect x="' + x + '" y="' + y + '" width="1" height="1" fill="' + fill + '"/>';
      });
    });
    return '<svg class="icon" viewBox="0 0 8 8" shape-rendering="crispEdges" aria-hidden="true">' + rects + "</svg>";
  }

  const STATUS_LABEL = { working: "работает", waiting: "ждёт", done: "готово" };
  let lastStatuses = null;
  let lastServiceHealth = {};

  let faviconLink = null;
  let lastBadge = -1;
  function updateAppBadge(count) {
    if (navigator.setAppBadge && navigator.clearAppBadge) {
      try {
        if (count > 0) navigator.setAppBadge(count);
        else navigator.clearAppBadge();
      } catch (e) { /* ignore */ }
    }
    document.title = count > 0 ? "(" + count + ") agentport" : "agentport";
    if (count === lastBadge) return;
    lastBadge = count;
    if (!faviconLink) {
      faviconLink = document.createElement("link");
      faviconLink.rel = "icon";
      document.head.appendChild(faviconLink);
    }
    if (count <= 0) { faviconLink.href = "/icon-192.png"; return; }
    const img = new Image();
    img.onload = () => {
      const c = document.createElement("canvas");
      c.width = c.height = 64;
      const ctx = c.getContext("2d");
      ctx.drawImage(img, 0, 0, 64, 64);
      ctx.beginPath();
      ctx.arc(50, 14, 13, 0, Math.PI * 2);
      ctx.fillStyle = "#e5484d";
      ctx.fill();
      ctx.fillStyle = "#fff";
      ctx.font = "bold 16px sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(count > 9 ? "9+" : String(count), 50, 15);
      faviconLink.href = c.toDataURL("image/png");
    };
    img.src = "/icon-192.png";
  }

  function handleStatusNotifications(statuses) {
    if (!statuses) return;
    if (lastStatuses === null) { lastStatuses = Object.assign({}, statuses); return; }
    Object.keys(statuses).forEach((name) => {
      const state = statuses[name].state;
      const prev = lastStatuses[name] ? lastStatuses[name].state : null;
      let msg = "";
      if (state === "waiting" && prev !== "waiting") msg = name + " ждёт ответа";
      else if (state === "done" && prev === "working") msg = name + " закончил";
      if (!msg) return;
      if (typeof wsToast === "function") wsToast(msg);
      if ("Notification" in window && Notification.permission === "granted") {
        try {
          const note = new Notification("agentport", { body: msg, tag: "agentport-" + name, icon: "/icon-192.png" });
          note.onclick = () => { window.focus(); note.close(); };
        } catch (e) { /* ignore */ }
      }
    });
    lastStatuses = Object.assign({}, statuses);
  }

  const SERVICE_LABEL = { shell: "Shell", desktop: "Рабочий стол", browser: "Браузер", dsh: "DeepSeek Harness", hermes: "Hermes", code: "VS Code", files: "Файлы" };
  function handleServiceNotifications(health) {
    if (!health) return;
    Object.keys(health).forEach((name) => {
      const prev = lastServiceHealth[name];
      const cur = health[name];
      if (prev === cur) return;
      if (cur === "starting") wsToast((SERVICE_LABEL[name] || name) + " запускается…");
      else if (cur === "unhealthy") wsToast((SERVICE_LABEL[name] || name) + " недоступен — перезапускается");
      else if (cur === "healthy" && (prev === "starting" || prev === "unhealthy")) {
        wsToast((SERVICE_LABEL[name] || name) + " готов");
      }
    });
    lastServiceHealth = Object.assign({}, health);
  }

  let sessionsRefreshTimer = null;
  function wsScheduleSessionsRefresh() {
    if (sessionsRefreshTimer) clearTimeout(sessionsRefreshTimer);
    sessionsRefreshTimer = setTimeout(function () {
      sessionsRefreshTimer = null;
      refreshSessions();
    }, 80);
  }

  function wsConnectLiveEvents() {
    if (!window.EventSource) {
      // Старые браузеры: оставляем прежний polling как fallback.
      setInterval(refreshSessions, 3000);
      setInterval(wsLoadUpdateStatus, 5000);
      return;
    }
    function liveError(which) {
      wsLiveDown[which] = true;
      // Ошибка SSE не доказывает потерю связи: при сворачивании вкладки
      // браузер может приостановить потоки, хотя API ещё доступны. Не
      // пересоздаём iframe'ы сразу, а сначала проверяем API пробой.
      if (!wsLinkDown) wsSetConn("connecting");
      wsScheduleLinkProbe(1200);
    }
    function liveOpen(which) {
      wsLiveDown[which] = false;
      if (!wsLinkDown && !wsLiveDown.power && !wsLiveDown.session) wsSetConn("live");
      wsScheduleSessionsRefresh();
    }
    const powerEvents = new EventSource("/api/power/events?stream=status");
    powerEvents.onmessage = wsScheduleSessionsRefresh;
    powerEvents.onopen = function () { liveOpen("power"); };
    powerEvents.onerror = function () { liveError("power"); };
    const sessionEvents = new EventSource("/api/sessions/events");
    ["hello", "status", "kill", "start", "restore", "type"].forEach(function (kind) {
      sessionEvents.addEventListener(kind, wsScheduleSessionsRefresh);
    });
    sessionEvents.addEventListener("ui", function (event) {
      try { wsHandleAgentUI(JSON.parse(event.data)); } catch (e) { /* ignore */ }
    });
    sessionEvents.addEventListener("notify", function (event) {
      try { wsHandleAgentNotification(JSON.parse(event.data)); } catch (e) { /* ignore */ }
    });
    sessionEvents.onopen = function () { liveOpen("session"); };
    sessionEvents.onerror = function () { liveError("session"); };
    const updateEvents = new EventSource("/api/power/events?stream=update");
    updateEvents.onmessage = function (event) {
      try { wsRenderUpdate(JSON.parse(event.data)); } catch (e) { /* ignore */ }
    };
    updateEvents.onerror = function () {
      if (wsUpdateRetryTimer) return;
      wsUpdateRetryTimer = setTimeout(function () {
        wsUpdateRetryTimer = null;
        wsLoadUpdateStatus();
      }, 2000);
    };
  }

  async function refreshSessions() {
    if (!wsCodeFolderSettled && wsCodeFolderReady &&
        wsPanes.some(function (p) { return p && p.toolKey === "app:code"; })) {
      await wsCodeFolderReady;
    }
    try {
      const [res, powerRes, projectsRes] = await Promise.all([
        agentportApi("/api/sessions", {cache: "no-store"}, {silent: true}).catch(() => null),
        agentportApi("/api/power/status", {cache: "no-store"}, {silent: true}).catch(() => null),
        agentportApi("/api/projects", {cache: "no-store"}, {silent: true}).catch(() => null),
      ]);
      if (!res || !res.ok) {
        let power = null;
        if (powerRes && powerRes.ok) {
          try { power = await powerRes.json(); } catch (e) { power = null; }
        }
        if (power) {
          if (power.services) wsStatus.services = power.services;
          if (power.health) wsStatus.serviceHealth = power.health;
          handleServiceNotifications(power.health);
          wsReconcilePowerPending();
          wsMarkLinkUp();
          wsSyncPanes();
          updateActiveChrome();
          return;
        }
        wsMarkLinkDown();
        return;
      }
      const data = await res.json();
      if (powerRes && powerRes.ok) {
        try {
          const power = await powerRes.json();
          if (power && power.services) data.services = power.services;
          if (power && power.health) data.serviceHealth = power.health;
        } catch (e) {
          /* статус сервисов недоступен — оставляем как есть */
        }
      } else {
        if (!data.services) data.services = wsStatus.services || {};
        if (!data.serviceHealth) data.serviceHealth = wsStatus.serviceHealth || {};
      }
      // Модалка выбора проекта должна видеть все проекты, включая slug с
      // точкой (например, katrov.dev), которые старый /api/sessions мог
      // отфильтровать.
      if (projectsRes && projectsRes.ok) {
        try {
          const projectsData = await projectsRes.json();
          if (Array.isArray(projectsData.projects)) {
            data.projects = projectsData.projects
              .map((project) => typeof project === "string" ? project : project && project.slug)
              .filter(Boolean);
          }
        } catch (e) {
          /* проектный API вернул неожиданный ответ — оставляем список сессий */
        }
      }
      const live = new Set(data.sessions || []);
      if (Array.isArray(data.available)) {
        try {
          localStorage.setItem(WS_AVAILABLE_KEY, JSON.stringify(data.available));
        } catch (e) { /* ignore */ }
      }
      const avail = Array.isArray(data.available) ? new Set(data.available) : null;
      const statuses = data.statuses || {};

      let active = 0;
      document.querySelectorAll(".card[data-session]").forEach((el) => {
        const ok = !avail || avail.has(el.dataset.session);
        el.dataset.missing = ok ? "" : "1";
        if (!ok) { el.hidden = true; return; }

        const on = live.has(el.dataset.session);
        el.classList.toggle("is-live", on);
        const btn = el.querySelector(".power");
        if (btn) {
          btn.setAttribute("aria-pressed", on ? "true" : "false");
          btn.title = on ? "Выключить и освободить память" : "Включить";
        }
        const st = el.querySelector(".card__status");
        if (st) {
          const info = statuses[el.dataset.session];
          const state = info ? info.state : "";
          const label = STATUS_LABEL[state] || "";
          st.hidden = !label;
          st.dataset.state = state;
          st.textContent = label;
        }
        if (on) active += 1;
      });

      const services = data.services || {};
      document.querySelectorAll(".card[data-service]").forEach((el) => {
        el.classList.toggle("is-live", !!services[el.dataset.service]);
      });
      updateWorkspaceStatus(data);
      handleStatusNotifications(statuses);
      updateAppBadge(Object.values(statuses).filter((s) => s && s.state === "waiting").length);
      wsMarkLinkUp();

    } catch (e) {
      wsMarkLinkDown();
    }
  }


  const cliTools = [
    ["claude", "Claude Code", "агент Anthropic"],
    ["codex", "Codex", "агент OpenAI"],
    ["qwen", "Qwen Code", "агент Qwen"],
    ["grok", "Grok Build", "CLI от xAI (бывший Cursor)"],
    ["kimi", "Kimi Code", "агент Moonshot"],
    ["devin", "Devin CLI", "агент Cognition"],
    ["agy", "Antigravity CLI", "CLI от Google"],
    ["glm", "GLM", "Claude Code + Z.ai"],
    ["gigachat", "GigaChat", "агент Сбера"],
    ["opencode", "OpenCode", "агент sst"],
    ["omp", "oh-my-pi", "агент oh-my-pi"],
    ["hermes", "Hermes", "агент Nous Research"],
    ["shell", "Shell", "без агента"],
    ["nvim", "Neovim", "модальный редактор (git + LSP)"],
    ["helix", "Helix", "быстрый редактор (LSP из коробки)"],
    ["micro", "Micro", "простой редактор (Ctrl+S)"]
  ].filter((t) => !["nvim", "helix", "micro"].includes(t[0]) || enabledEditors.has(t[0]));

  const guiAppsAll = [
    ["dsh", "DeepSeek Harness", "веб-интерфейс агента", dshBase + "go", "dsh"],
    ["hermes", "Hermes Desktop", "рабочий стол агента", hermesBase, "hermes"],
    ["code", "VS Code", "редактор в браузере", codeBase, "code"],
    ["browser", "Браузер", "Chromium без рабочего стола", guiBase + "browser/", "browser"],
    ["files", "Файлы", "менеджер файлов", filesBase, "files"],
    ["desktop", "Рабочий стол", "XFCE, файлы, браузер", guiBase, "desktop"]
  ];
  const guiApps = guiAppsAll.filter((a) =>
    (a[0] === "code" ? enabledEditors.has("code") : true) &&
    (guiEnabled || !["desktop", "browser"].includes(a[4])) &&
    (hermesEnabled || a[0] !== "hermes"));

  // ---------- workspace ----------
  const WS_COLLAPSE_KEY = "agentport:ws-collapse";
  const WS_LAST_KEY = "agentport:ws-last";
  const WS_LAYOUT_KEY = "agentport:ws-layout";
  const WS_COL_KEY = "agentport:ws-col";
  const WS_ROW_KEY = "agentport:ws-row";
  const WS_PANES_KEY = "agentport:ws-panes";
  const WS_ACTIVE_KEY = "agentport:ws-active";
  const WS_MAX_INSTANCES = 5;

  const wsTools = new Map();
  for (const [id, name, hint] of cliTools) {
    wsTools.set("cli:" + id, {
      key: "cli:" + id, id, name, hint, kind: "cli",
      href: cliBase + "?arg=" + encodeURIComponent(id), session: id
    });
  }
  for (const [id, name, hint, href, service] of guiApps) {
    wsTools.set("app:" + id, {
      key: "app:" + id, id, name, hint, kind: "gui", href, service
    });
  }
  // Основной shell теперь открывается через ghostty-web, но остаётся
  // обычным CLI-инструментом: у него те же сессии, проекты и экземпляры.
  const shellTool = wsTools.get("cli:shell");
  if (shellTool) {
    shellTool.name = "Shell";
    shellTool.hint = "shell на ghostty-web";
    shellTool.href = cliBase + "static/ghostty/index.html?arg=shell";
  }
  wsTools.set("app:git", {
    key: "app:git", id: "git", name: "Git и SSH",
    hint: "ключи и вход в GitHub / GitLab", kind: "gui", href: "/git.html", service: null
  });
  wsTools.set("app:projects", {
    key: "app:projects", id: "projects", name: "Проекты",
    hint: "каталоги, git, правила", kind: "gui", href: "/projects.html", service: null
  });
  wsTools.set("app:controls", {
    key: "app:controls", id: "controls", name: "Управление",
    hint: "уведомления, PWA, буфер, статус, env, 2FA, сессии, выход",
    kind: "gui", href: "/controls.html", service: null
  });
  wsTools.set("app:tasks", {
    key: "app:tasks", id: "tasks", name: "Задачи",
    hint: "все задачи команд", kind: "gui", href: "/tasks.html", service: null
  });
  wsTools.set("app:team", {
    key: "app:team", id: "team", name: "Команда",
    hint: "доска команды и worktree", kind: "gui", href: "/team.html", service: null
  });

  let wsBuilt = false;
  let wsPanesBuilt = false;
  let wsStatus = { sessions: [], available: null, services: {}, serviceHealth: {}, statuses: {}, projects: [], sessionProjects: {}, requirements: {}, mouse: {} };
  let wsLayout = Number(localStorage.getItem(WS_LAYOUT_KEY) || 1);
  if (![1, 2, 3, 4].includes(wsLayout)) wsLayout = 1;
  let wsColPct = Number(localStorage.getItem(WS_COL_KEY) || 50);
  let wsRowPct = Number(localStorage.getItem(WS_ROW_KEY) || 50);
  if (!Number.isFinite(wsColPct) || wsColPct < 20 || wsColPct > 80) wsColPct = 50;
  if (!Number.isFinite(wsRowPct) || wsRowPct < 20 || wsRowPct > 80) wsRowPct = 50;
  let wsPanes = [];
  let wsPaneEls = [];
  let wsActivePane = 0;
  let wsActive = null;
  let wsActiveSession = null;
  let wsActiveProject = null;
  let wsPowerPending = {};
  let wsLinkDown = false;
  let wsLinkRetryTimer = null;
  let wsCodeFolder = "";
  let wsCodeFolderSettled = false;
  let wsCodeFolderReady = null;
  let wsCodeFolderResolve = null;
  let wsCodeFolderBridge = null;
  let wsCodeFolderOrigin = "";
  let wsLiveDown = { power: false, session: false };
  let wsConnState = "connecting";
  let wsUpdate = null;
  let wsUpdateDismissed = "";
  let wsUpdateRetryTimer = null;
  let wsNotifyOpen = false;
  try {
    wsUpdateDismissed = localStorage.getItem("agentport:update-banner-dismissed") || "";
  } catch (e) { /* localStorage недоступен */ }
  let wsSideCollapseDir = "closing";
  let wsSidebarClickTimer = null;
  let wsSidebarClickState = null;
  let wsSidebarClickMobile = null;
  let wsSessionPop = null;
  let wsSessionPopTool = null;
  let wsSessionPopHideTimer = null;
  let wsPendingSessions = new Set();
  // Кэш живых iframe по slot.key: при переключении инструмента мы не удаляем
  // iframe, а «паркуем» его, чтобы вернуть без перезагрузки. Хранит не больше
  // WS_FRAME_CACHE_MAX кадров (в сетке максимум 4 видимых + запас на переключения).
  const WS_FRAME_CACHE_MAX = 8;
  let wsFrameCache = new Map();
  let wsFramePark = null;

  function wsIsOn(tool) {
    if (!tool) return false;
    if (tool.kind === "cli") return wsToolSessions(tool).length > 0;
    return !!wsStatus.services[tool.service];
  }

  function wsServiceHealth(tool) {
    if (!tool || !tool.service) return "";
    return (wsStatus.serviceHealth && wsStatus.serviceHealth[tool.service]) || "";
  }

  function wsIsShellReady() {
    const services = wsStatus.services || {};
    // Старый power не отдаёт shell в снимке статуса; не считаем его
    // выключенным из-за отсутствующего ключа. При явном shell=false
    // показываем штатную заглушку «включи в Сервисах».
    if (!Object.prototype.hasOwnProperty.call(services, "shell")) return true;
    if (!services.shell) return false;
    const health = wsStatus.serviceHealth && wsStatus.serviceHealth.shell;
    return health !== "starting" && health !== "unhealthy";
  }

  function wsIsReady(tool) {
    if (!tool) return false;
    if (tool.kind === "cli") return !wsLinkDown && wsIsShellReady();
    if (!tool.service) return true;
    if (wsLinkDown) return false;
    if (!wsIsOn(tool)) return false;
    const health = wsServiceHealth(tool);
    return health !== "starting" && health !== "unhealthy";
  }

  function wsToolWaitLabel(tool) {
    if (wsUpdate && wsUpdate.running) return "Обновление agentport…";
    if (wsLinkDown) return "Ожидание связи с сервером…";
    if (tool.kind === "cli") {
      const services = wsStatus.services || {};
      const health = (wsStatus.serviceHealth && wsStatus.serviceHealth.shell) || "";
      const pending = wsPowerPending.shell;
      if (pending) return (pending.action === "stop" ? "Выключение shell…" : "Запуск shell…");
      const hasShell = Object.prototype.hasOwnProperty.call(services, "shell");
      if (hasShell && !services.shell) {
        return "Shell не запущен — включи его в «Сервисах»";
      }
      return health === "unhealthy" ? "Перезапуск shell…" : "Запуск shell…";
    }
    const health = wsServiceHealth(tool);
    return health === "unhealthy" ? "Перезапуск " + tool.name + "…" : "Запуск " + tool.name + "…";
  }

  function wsToolWaitRetry(tool) {
    if (wsLinkDown) return true;
    if (tool.kind === "cli") {
      return !!(wsStatus.serviceHealth && wsStatus.serviceHealth.shell === "unhealthy");
    }
    return wsServiceHealth(tool) === "unhealthy";
  }

  function wsScheduleLinkProbe(delay) {
    if (wsLinkRetryTimer) return;
    wsLinkRetryTimer = setTimeout(function () {
      wsLinkRetryTimer = null;
      // Пока вкладка скрыта, не считаем кратковременные сбои потерей связи:
      // при возврате visibilitychange сам запросит актуальный статус.
      if (document.hidden) return;
      refreshSessions();
    }, typeof delay === "number" ? delay : 1500);
  }

  function wsMarkLinkDown() {
    if (document.hidden) {
      wsScheduleLinkProbe(1500);
      return;
    }
    if (!wsLinkDown) {
      wsLinkDown = true;
      wsSetConn("offline");
      wsSyncPanes();
      updateActiveChrome();
      wsRenderBanner();
    }
    wsScheduleLinkProbe(1500);
  }

  function wsMarkLinkUp() {
    if (wsLinkRetryTimer) {
      clearTimeout(wsLinkRetryTimer);
      wsLinkRetryTimer = null;
    }
    if (wsLinkDown) {
      wsLinkDown = false;
      wsSyncPanes();
      updateActiveChrome();
    }
    wsSetConn("live");
    wsRenderBanner();
  }

  function wsSetConn(state) {
    wsConnState = state;
    const el = document.getElementById("ws-conn");
    if (!el) return;
    el.dataset.state = state;
    el.setAttribute("aria-label", state === "live" ? "Соединение с сервером активно"
      : state === "offline" ? "Связь с сервером потеряна — переподключение"
        : "Подключение к серверу…");
  }

  function wsUpdateKey(data) {
    if (!data) return "";
    return [data.state || "", data.commit || "", data.rc == null ? "" : data.rc].join(":");
  }

  function wsRenderBanner() {
    const pop = document.getElementById("ws-banner");
    const foot = document.getElementById("ws-side-foot");
    const icon = document.getElementById("ws-notify");
    const badge = document.getElementById("ws-notify-badge");
    const textEl = document.getElementById("ws-banner-text");
    const actionsEl = document.getElementById("ws-banner-actions");
    const linkEl = document.getElementById("ws-banner-link");
    const actionEl = document.getElementById("ws-banner-reload");
    const closeEl = document.getElementById("ws-banner-close");
    const u = wsUpdate || {};
    let mode = "";
    let message = "";
    let action = "";
    let showLink = false;
    let showClose = false;
    if (u.running) {
      mode = "running";
      message = "Обновление agentport идёт…";
      showLink = true;
    } else if (wsLinkDown) {
      mode = "offline";
      message = "Связь с сервером потеряна — переподключение…";
      action = "retry";
    } else if (u.state === "done" || u.state === "failed" || u.state === "stopped") {
      const key = wsUpdateKey(u);
      if (wsUpdateDismissed !== key) {
        if (u.state === "done") {
          mode = "done";
          message = "Обновление завершено. Перезагрузите страницу, чтобы открыть новую версию.";
          action = "reload";
          showLink = true;
          showClose = true;
        } else {
          mode = "failed";
          message = "Обновление завершилось ошибкой — подробности в логе.";
          showLink = true;
          showClose = true;
        }
      }
    }
    const has = !!mode;
    if (foot) foot.hidden = !has;
    if (icon) {
      icon.dataset.state = has ? mode : "idle";
      icon.setAttribute("aria-expanded", wsNotifyOpen ? "true" : "false");
      icon.classList.toggle("is-open", wsNotifyOpen);
    }
    if (badge) badge.hidden = !has;
    if (!pop) return;
    if (!has) {
      if (wsNotifyOpen) {
        wsNotifyOpen = false;
        if (icon) {
          icon.setAttribute("aria-expanded", "false");
          icon.classList.remove("is-open");
        }
        if (document.activeElement === pop) pop.blur();
      }
      pop.hidden = true;
      return;
    }
    if (!wsNotifyOpen) {
      pop.hidden = true;
      return;
    }
    pop.hidden = false;
    pop.dataset.state = mode;
    pop.dataset.close = showClose ? "1" : "0";
    if (actionsEl) actionsEl.hidden = !showLink && !action;
    if (textEl) textEl.textContent = message;
    if (linkEl) {
      linkEl.hidden = !has || !showLink;
      linkEl.textContent = u.running ? "Ход обновления" : "Подробнее";
    }
    if (actionEl) {
      actionEl.hidden = !has || !action;
      actionEl.dataset.action = action;
      actionEl.textContent = action === "reload" ? "Перезагрузить" : "Повторить";
    }
    if (closeEl) closeEl.hidden = !showClose;
    wsPositionNotifyPop();
  }

  function wsPositionNotifyPop() {
    const pop = document.getElementById("ws-banner");
    const icon = document.getElementById("ws-notify");
    if (!pop || pop.hidden || !icon) return;
    const rect = icon.getBoundingClientRect();
    const side = document.getElementById("ws-side");
    const sideRect = side ? side.getBoundingClientRect() : null;
    const width = Math.min(360, window.innerWidth - 24);
    pop.style.width = width + "px";
    const height = pop.offsetHeight;
    let left = Math.max(sideRect && sideRect.right > 0 ? sideRect.right : rect.right, rect.right) + 12;
    if (left + width > window.innerWidth - 12) {
      left = Math.max(12, window.innerWidth - width - 12);
    }
    let top = rect.bottom - height;
    if (top < 12) top = 12;
    if (top + height > window.innerHeight - 12) {
      top = Math.max(12, window.innerHeight - height - 12);
    }
    pop.style.left = left + "px";
    pop.style.top = top + "px";
  }

  function wsSetNotifyOpen(open) {
    wsNotifyOpen = !!open;
    const icon = document.getElementById("ws-notify");
    const pop = document.getElementById("ws-banner");
    if (icon) {
      icon.setAttribute("aria-expanded", wsNotifyOpen ? "true" : "false");
      icon.classList.toggle("is-open", wsNotifyOpen);
    }
    wsRenderBanner();
    if (wsNotifyOpen) {
      if (pop) pop.focus({preventScroll: true});
    } else if (pop && document.activeElement === pop && icon) {
      icon.focus({preventScroll: true});
    }
  }

  function wsRenderUpdate(data) {
    wsUpdate = data || {};
    wsRenderBanner();
    wsSyncPanes();
  }

  async function wsLoadUpdateStatus() {
    try {
      const res = await agentportApi("/api/power/update", {cache: "no-store"}, {silent: true});
      if (res.ok) wsRenderUpdate(await res.json());
    } catch (e) { /* API недоступен — покажем баннер связи */ }
  }

  function wsPendingKey(tool, session) {
    if (!tool) return "";
    if (tool.kind === "cli") return "cli:" + (session || tool.id);
    return tool.service || "";
  }

  function wsPendingFor(tool, session) {
    const key = wsPendingKey(tool, session);
    return key ? wsPowerPending[key] || null : null;
  }

  function wsReconcilePowerPending() {
    const now = Date.now();
    Object.keys(wsPowerPending).forEach((key) => {
      const pending = wsPowerPending[key];
      if (!pending || (pending.expires && now > pending.expires)) {
        delete wsPowerPending[key];
        return;
      }
      const isCli = key.startsWith("cli:");
      const on = isCli ? wsIsSessionOn(key.slice(4)) : !!wsStatus.services[key];
      const starting = !isCli && on && wsStatus.serviceHealth &&
        wsStatus.serviceHealth[key] === "starting";
      if ((pending.action === "start" && on && !starting) || (pending.action === "stop" && !on)) {
        delete wsPowerPending[key];
      }
    });
  }

  function wsIsSessionOn(session) {
    return !!(session && ((wsStatus.sessions || []).includes(session) || wsPendingSessions.has(session)));
  }

  function wsToolSessions(tool) {
    if (!tool || tool.kind !== "cli") return [];
    const all = new Set(wsStatus.sessions || []);
    wsPendingSessions.forEach((name) => all.add(name));
    return Array.from(all)
      .filter((s) => s === tool.id || s.startsWith(tool.id + "-"))
      .sort((a, b) => {
        if (a === tool.id) return -1;
        if (b === tool.id) return 1;
        return a.localeCompare(b, undefined, {numeric: true});
      });
  }

  function wsConfirmPendingSession(session, attempt) {
    if (!wsPendingSessions.has(session)) return;
    const delay = attempt === 0 ? 300 : 700;
    setTimeout(function () {
      if (!wsPendingSessions.has(session)) return;
      refreshSessions().then(function () {
        if (!wsPendingSessions.has(session)) return;
        if (attempt >= 10) {
          wsPendingSessions.delete(session);
          renderInstances();
          wsSyncPanes();
          updateActiveChrome();
          return;
        }
        wsConfirmPendingSession(session, attempt + 1);
      });
    }, delay);
  }

  function wsSessionLabel(tool, session) {
    if (!tool || !session || session === tool.id) return "";
    return session.slice(tool.id.length + 1);
  }

  function wsSafeCodeFolder(folder) {
    if (typeof folder !== "string") return "";
    if (folder !== "/workspace" && folder.indexOf("/workspace/") !== 0) return "";
    if (folder.indexOf("\n") >= 0 || folder.indexOf("\r") >= 0) return "";
    return folder;
  }

  function wsSettleCodeFolder() {
    if (wsCodeFolderSettled) return;
    wsCodeFolderSettled = true;
    if (wsCodeFolderResolve) {
      var resolve = wsCodeFolderResolve;
      wsCodeFolderResolve = null;
      resolve();
    }
  }

  function wsStartCodeFolderBridge() {
    if (wsCodeFolderReady) return wsCodeFolderReady;
    wsCodeFolderReady = new Promise(function (resolve) {
      wsCodeFolderResolve = resolve;
    });
    try { wsCodeFolderOrigin = new URL(codeBase).origin; } catch (e) { wsCodeFolderOrigin = ""; }
    if (!wsCodeFolderOrigin) {
      wsSettleCodeFolder();
      return wsCodeFolderReady;
    }
    var frame = document.createElement("iframe");
    frame.id = "ws-code-folder-bridge";
    frame.src = new URL("/__agentport/folder.html", codeBase).toString();
    frame.hidden = true;
    frame.tabIndex = -1;
    frame.setAttribute("aria-hidden", "true");
    window.addEventListener("message", function (event) {
      if (event.origin !== wsCodeFolderOrigin) return;
      if (frame.contentWindow && event.source !== frame.contentWindow) return;
      var data = event.data;
      if (!data || data.type !== "agentport:vscode-folder") return;
      wsCodeFolder = wsSafeCodeFolder(data.folder);
      wsSettleCodeFolder();
    });
    document.body.appendChild(frame);
    wsCodeFolderBridge = frame;
    // Пока вкладка активна, периодически просим bridge перечитать IndexedDB:
    // так поздно открытая в VS Code папка попадёт в URL до следующей перезагрузки.
    setInterval(wsRequestCodeFolder, 2000);
    setTimeout(function () {
      // Если bridge не ответил (старый Caddy/сервер), не блокируем workspace.
      wsSettleCodeFolder();
    }, 900);
    return wsCodeFolderReady;
  }

  function wsRequestCodeFolder() {
    if (!wsCodeFolderBridge || !wsCodeFolderBridge.contentWindow || !wsCodeFolderOrigin) return;
    try {
      wsCodeFolderBridge.contentWindow.postMessage({ type: "agentport:vscode-folder:read" }, wsCodeFolderOrigin);
    } catch (e) { /* ignore */ }
  }

  function wsToolHref(tool, session, project, page) {
    if (!tool) return "";
    if (tool.id === "code") {
      var folder = wsCodeFolder || "/workspace";
      try {
        var withFolder = new URL(tool.href);
        withFolder.searchParams.set("folder", folder);
        return withFolder.toString();
      } catch (e) {
        return tool.href + (tool.href.indexOf("?") >= 0 ? "&" : "?") +
          "folder=" + encodeURIComponent(folder);
      }
    }
    if (tool.kind !== "cli") {
      if (tool.kind === "gui" && !tool.service && page &&
          typeof page === "string" && page.startsWith("/") && !page.startsWith("//")) {
        return page;
      }
      return tool.href;
    }
    const s = session || tool.session || tool.id;
    let url = tool.href;
    if (project) {
      url += "&arg=" + encodeURIComponent(s) + "&arg=" + encodeURIComponent(project);
    } else if (s !== tool.id) {
      url += "&arg=" + encodeURIComponent(s);
    }
    return url;
  }

  function parsePaneKey(value) {
    if (!value) return null;
    const i = value.indexOf("#");
    if (i < 0) return { toolKey: value, session: null };
    return { toolKey: value.slice(0, i), session: value.slice(i + 1) };
  }

  function wsLayoutButtons() {
    document.querySelectorAll("#ws-layout [data-layout]").forEach((b) => {
      b.classList.toggle("is-on", Number(b.dataset.layout) === wsLayout);
    });
  }

  function wsSetPaneLoading(el, on, label, retry) {
    if (!el || !el.loading) return;
    el.loading.hidden = !on;
    if (on && el.loadingText) el.loadingText.textContent = label || "Загрузка…";
    if (el.loadingRetry) el.loadingRetry.hidden = !retry;
    if (el.body) el.body.setAttribute("aria-busy", on ? "true" : "false");
  }

  // Скрытый контейнер для «припаркованных» iframe. Перемещение iframe внутри
  // документа не перезагружает его: документ и WebSocket остаются живыми.
  function wsFrameParkEl() {
    if (!wsFramePark) {
      wsFramePark = document.createElement("div");
      wsFramePark.id = "ws-frame-park";
      wsFramePark.hidden = true;
      document.body.appendChild(wsFramePark);
    }
    return wsFramePark;
  }

  function wsParkFrame(el) {
    const frame = el && el.iframe;
    if (!frame) {
      if (el) el.iframe = null;
      return;
    }
    const key = frame.dataset.key;
    if (key) {
      const prev = wsFrameCache.get(key);
      if (prev && prev !== frame) prev.remove();
      wsFrameCache.set(key, frame);
      wsFrameParkEl().appendChild(frame);
    } else {
      frame.remove();
    }
    el.iframe = null;
    while (wsFrameCache.size > WS_FRAME_CACHE_MAX) {
      const oldest = wsFrameCache.keys().next().value;
      const victim = wsFrameCache.get(oldest);
      wsFrameCache.delete(oldest);
      if (victim) victim.remove();
    }
  }

  function wsTakeFrame(el, key) {
    const frame = wsFrameCache.get(key);
    if (!frame) return false;
    wsFrameCache.delete(key);
    frame.dataset.key = key;
    el.body.appendChild(frame);
    el.iframe = frame;
    return true;
  }

  function wsCreatePane(i) {
    const box = document.getElementById("ws-panes");
    const pane = document.createElement("div");
    pane.className = "ws-pane";
    pane.dataset.pane = String(i);
    const head = document.createElement("div");
    head.className = "ws-pane__head";
    const name = document.createElement("span");
    name.className = "ws-pane__name";
    const close = document.createElement("button");
    close.type = "button";
    close.className = "ws-pane__close";
    close.textContent = "×";
    close.setAttribute("aria-label", "Закрыть панель");
    close.addEventListener("click", (event) => {
      event.stopPropagation();
      wsClosePaneAction(Number(pane.dataset.pane));
    });
    const reload = document.createElement("button");
    reload.type = "button";
    reload.className = "ws-pane__close";
    reload.textContent = "↻";
    reload.setAttribute("aria-label", "Перезапустить панель");
    reload.addEventListener("click", (event) => {
      event.stopPropagation();
      const idx = Number(pane.dataset.pane);
      const slot = wsPanes[idx];
      const paneEl = wsPaneEls[idx];
      if (!slot || !paneEl) return;
      if (paneEl.iframe) {
        paneEl.iframe.remove();
        paneEl.iframe = null;
      }
      wsOpenTool(slot.toolKey, slot.session, slot.project);
    });
    head.append(name, reload, close);
    const body = document.createElement("div");
    body.className = "ws-pane__body";
    const empty = document.createElement("div");
    empty.className = "ws-pane__empty";
    empty.textContent = "＋ инструмент в панель";
    body.appendChild(empty);
    const loading = document.createElement("div");
    loading.className = "ws-pane__loading";
    loading.hidden = true;
    loading.setAttribute("role", "status");
    const spinner = document.createElement("span");
    spinner.className = "ws-pane__spinner";
    spinner.setAttribute("aria-hidden", "true");
    const loadingText = document.createElement("span");
    loadingText.textContent = "Загрузка…";
    const loadingRetry = document.createElement("button");
    loadingRetry.type = "button";
    loadingRetry.className = "ws-pane__retry";
    loadingRetry.textContent = "↻ Перезагрузить";
    loadingRetry.hidden = true;
    loadingRetry.addEventListener("click", () => {
      const idx = Number(pane.dataset.pane);
      const slot = wsPanes[idx];
      const paneEl = wsPaneEls[idx];
      if (!slot || !paneEl) return;
      if (paneEl.iframe && !wsLinkDown) { paneEl.iframe.remove(); paneEl.iframe = null; }
      wsSyncPanes();
      refreshSessions();
    });
    loading.append(spinner, loadingText, loadingRetry);
    body.appendChild(loading);
    pane.append(head, body);
    pane.addEventListener("mousedown", () => wsActivatePane(Number(pane.dataset.pane)));
    box.appendChild(pane);
    wsPaneEls[i] = { pane, head, name, close, body, empty, loading, loadingText, loadingRetry, iframe: null };
  }

  function wsCreateSplitters() {
    const box = document.getElementById("ws-panes");
    box.querySelectorAll(".ws-split").forEach((el) => el.remove());
    const add = (axis) => {
      const el = document.createElement("div");
      el.className = "ws-split ws-split--" + axis;
      el.dataset.axis = axis;
      el.title = axis === "col" ? "Потяни, чтобы изменить ширину" : "Потяни, чтобы изменить высоту";
      el.addEventListener("pointerdown", wsStartResize);
      box.appendChild(el);
    };
    if (wsLayout === 2 || wsLayout === 4) add("col");
    if (wsLayout === 3) add("col");
    if (wsLayout === 3 || wsLayout === 4) add("row");
  }

  function wsStartResize(event) {
    event.preventDefault();
    const axis = event.currentTarget.dataset.axis;
    const box = document.getElementById("ws-panes");
    const rect = box.getBoundingClientRect();
    try { event.currentTarget.setPointerCapture(event.pointerId); } catch (e) { /* ok */ }
    document.body.classList.add("ws-resizing", "ws-resizing-" + axis);
    const move = (e) => {
      let pct;
      if (axis === "col") pct = ((e.clientX - rect.left) / rect.width) * 100;
      else pct = ((e.clientY - rect.top) / rect.height) * 100;
      pct = Math.max(20, Math.min(80, pct));
      if (axis === "col") {
        wsColPct = pct;
        box.style.setProperty("--ws-col", pct.toFixed(2) + "%");
      } else {
        wsRowPct = pct;
        box.style.setProperty("--ws-row", pct.toFixed(2) + "%");
      }
    };
    const up = () => {
      document.removeEventListener("pointermove", move);
      document.removeEventListener("pointerup", up);
      document.removeEventListener("pointercancel", up);
      document.body.classList.remove("ws-resizing", "ws-resizing-col", "ws-resizing-row");
      const value = axis === "col" ? wsColPct : wsRowPct;
      localStorage.setItem(axis === "col" ? WS_COL_KEY : WS_ROW_KEY, String(Math.round(value * 10) / 10));
    };
    document.addEventListener("pointermove", move);
    document.addEventListener("pointerup", up);
    document.addEventListener("pointercancel", up);
  }

  function wsBuildPanes() {
    const box = document.getElementById("ws-panes");
    box.dataset.layout = String(wsLayout);
    box.innerHTML = "";
    wsPaneEls = [];
    wsPanes = [];
    for (let i = 0; i < wsLayout; i++) {
      wsPanes.push(null);
      wsCreatePane(i);
    }
    wsPanesBuilt = true;
    box.style.setProperty("--ws-col", wsColPct + "%");
    box.style.setProperty("--ws-row", wsRowPct + "%");
    wsCreateSplitters();
    wsSyncPanes();
  }

  function wsSetLayout(n) {
    if (n === wsLayout) return;
    const oldLayout = wsLayout;
    const activeSlot = wsPanes[wsActivePane] || null;
    if (n > oldLayout) {
      // Добавляем новые пустые панели, не трогая уже открытые iframe.
      for (let i = oldLayout; i < n; i++) {
        wsPanes[i] = null;
        wsCreatePane(i);
      }
      wsLayout = n;
    } else {
      // Уменьшаем сетку: сохраняем первые n занятых панелей и переносим их
      // местами только логически — DOM-элементы с iframe не перемещаются,
      // поэтому открытые инструменты не перезагружаются.
      const keepSlots = wsPanes.filter(Boolean).slice(0, n);
      const keepSet = new Set(keepSlots);
      const keptEls = [];
      const keptSlots = [];
      for (let i = 0; i < wsPanes.length; i++) {
        const slot = wsPanes[i];
        if (slot && keepSet.has(slot)) {
          keptEls.push(wsPaneEls[i]);
          keptSlots.push(slot);
        } else if (wsPaneEls[i] && wsPaneEls[i].pane) {
          wsPaneEls[i].pane.remove();
        }
      }
      wsPanes = keptSlots;
      wsPaneEls = keptEls;
      wsLayout = n;
      for (let i = keptSlots.length; i < n; i++) {
        wsPanes[i] = null;
        wsCreatePane(i);
      }
      let nextActive = activeSlot ? wsPanes.indexOf(activeSlot) : -1;
      if (nextActive < 0) nextActive = wsPanes.findIndex(Boolean);
      if (nextActive < 0) nextActive = 0;
      wsActivePane = nextActive;
    }
    for (let i = 0; i < wsPaneEls.length; i++) {
      if (wsPaneEls[i] && wsPaneEls[i].pane) wsPaneEls[i].pane.dataset.pane = String(i);
    }
    localStorage.setItem(WS_LAYOUT_KEY, n);
    wsLayoutButtons();
    wsCreateSplitters();
    const slot = wsPanes[wsActivePane];
    wsActive = slot ? slot.tool : null;
    wsActiveSession = slot ? slot.session : null;
    wsActiveProject = slot ? slot.project : null;
    wsSyncActiveItem();
    renderInstances();
    wsSyncPanes();
    updateActiveChrome();
    wsSavePanes();
  }

  function wsSyncPanes() {
    const box = document.getElementById("ws-panes");
    const any = wsPanes.slice(0, wsLayout).some(Boolean);
    document.getElementById("ws-empty").hidden = any;
    box.hidden = !any;
    box.dataset.layout = String(wsLayout);
    for (let i = 0; i < wsLayout; i++) {
      const el = wsPaneEls[i];
      if (!el) continue;
      const slot = wsPanes[i];
      el.pane.classList.toggle("is-active", i === wsActivePane);
      if (!slot) {
        if (el.iframe) { el.iframe.remove(); el.iframe = null; }
        wsSetPaneLoading(el, false);
        el.name.textContent = "пусто";
        el.empty.textContent = "＋ инструмент в панель";
        el.empty.hidden = false;
        continue;
      }
      const tool = slot.tool;
      const inst = wsSessionLabel(tool, slot.session);
      el.name.textContent = tool.name + (inst ? " · " + inst : "") + (slot.project ? " · " + slot.project : "");
      if ((tool.kind === "cli" || tool.service) && wsLinkDown) {
        // Кратковременная потеря связи не должна пересоздавать iframe:
        // иначе VS Code и терминалы теряли бы открытый проект/состояние.
        // Во время обновления стек пересоздаётся — там старый iframe убираем.
        if (el.iframe && wsUpdate && wsUpdate.running) {
          el.iframe.remove();
          el.iframe = null;
        }
        el.empty.hidden = true;
        wsSetPaneLoading(el, true, wsToolWaitLabel(tool), true);
        continue;
      }
      if (tool.kind === "cli" && !wsIsReady(tool)) {
        if (el.iframe) { el.iframe.remove(); el.iframe = null; }
        el.empty.hidden = true;
        wsSetPaneLoading(el, true, wsToolWaitLabel(tool), wsToolWaitRetry(tool));
        continue;
      }
      const pending = tool.service ? wsPowerPending[tool.service] : null;
      if (tool.service && pending) {
        if (pending.action === "start" && el.iframe) {
          el.iframe.remove();
          el.iframe = null;
        }
        el.empty.hidden = true;
        wsSetPaneLoading(el, true,
          (pending.action === "stop" ? "Выключение " : "Запуск ") + tool.name + "…");
        continue;
      }
      if (tool.service && !wsIsOn(tool)) {
        if (el.iframe) { el.iframe.remove(); el.iframe = null; }
        wsSetPaneLoading(el, false);
        el.empty.textContent = "Сервис не запущен — нажми «Включить»";
        el.empty.hidden = false;
        continue;
      }
      if (tool.service && !wsIsReady(tool)) {
        if (el.iframe) { el.iframe.remove(); el.iframe = null; }
        el.empty.hidden = true;
        wsSetPaneLoading(el, true, wsToolWaitLabel(tool), wsToolWaitRetry(tool));
        continue;
      }
      el.empty.hidden = true;
      const href = wsToolHref(tool, slot.session, slot.project, slot.page);
      if (el.iframe && el.iframe.dataset.key !== slot.key) {
        // Смена инструмента/сессии: паркуем старый iframe, а не удаляем —
        // при возврате он встанет на место без перезагрузки.
        wsParkFrame(el);
      }
      if (!el.iframe && !wsTakeFrame(el, slot.key)) {
        const iframe = document.createElement("iframe");
        iframe.className = "ws-pane__frame";
        iframe.dataset.key = slot.key;
        iframe.allow = "clipboard-read; clipboard-write; fullscreen";
        iframe.referrerPolicy = "same-origin";
        iframe.addEventListener("load", () => {
          if (el.iframe !== iframe) return;
          if (!wsIsReady(tool)) {
            // При временной потере связи оставляем загруженный iframe под
            // заглушкой: после восстановления он продолжит работать без
            // перезагрузки состояния.
            if (wsLinkDown) return;
            iframe.remove();
            el.iframe = null;
            el.empty.hidden = true;
            wsSetPaneLoading(el, true, wsToolWaitLabel(tool), wsToolWaitRetry(tool));
            return;
          }
          wsSetPaneLoading(el, false);
          if (tool.kind === "gui" && !tool.service) {
            try {
              const loc = iframe.contentWindow.location;
              if (loc.origin === window.location.origin) {
                const page = loc.pathname + loc.search + loc.hash;
                if (page && slot.page !== page) {
                  slot.page = page;
                  wsSavePanes();
                }
              }
            } catch (e) {
              /* cross-origin или iframe ещё не готов — оставляем последнюю страницу */
            }
          }
        });
        el.body.appendChild(iframe);
        el.iframe = iframe;
        wsSetPaneLoading(el, true, "Загрузка " + tool.name + "…");
        iframe.src = href;
      } else {
        wsSetPaneLoading(el, false);
      }
    }
    wsRenderPaneTabs();
  }

  function wsRenderPaneTabs() {
    const box = document.getElementById("ws-pane-tabs");
    if (!box) return;
    const occupied = [];
    wsPanes.slice(0, wsLayout).forEach(function (slot, idx) {
      if (slot) occupied.push({slot: slot, idx: idx});
    });
    const show = occupied.length > 1 && window.innerWidth <= 760;
    box.hidden = !show;
    if (!show) {
      box.replaceChildren();
      return;
    }
    box.replaceChildren();
    occupied.forEach(function (item) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = item.idx === wsActivePane ? "is-on" : "";
      button.setAttribute("aria-pressed", item.idx === wsActivePane ? "true" : "false");
      const inst = wsSessionLabel(item.slot.tool, item.slot.session);
      button.textContent = item.slot.tool.name + (inst ? " · " + inst : "") +
        (item.slot.project ? " · " + item.slot.project : "");
      button.title = "Показать панель";
      button.addEventListener("click", function () { wsActivatePane(item.idx); });
      box.appendChild(button);
    });
  }

  // Подсветка активного инструмента в сайдбаре: сбрасывается вместе с
  // активной панелью (закрытие, смена раскладки, переключение панели).
  function wsSyncActiveItem() {
    document.querySelectorAll(".ws-item").forEach((el) => {
      el.classList.toggle("is-active", !!wsActive && el.dataset.key === wsActive.key);
    });
  }

  function wsActivatePane(i) {
    if (i < 0 || i >= wsLayout) return;
    wsActivePane = i;
    const slot = wsPanes[i];
    wsActive = slot ? slot.tool : null;
    wsActiveSession = slot ? slot.session : null;
    wsActiveProject = slot ? slot.project : null;
    wsSyncActiveItem();
    renderInstances();
    wsSyncPanes();
    updateActiveChrome();
    wsSavePanes();
  }

  // Клик внутрь iframe не всплывает в родительский документ, поэтому фокус по
  // самому окну (а не только по шапке) ловим через document.activeElement:
  // при фокусе внутри iframe он становится активным элементом страницы.
  let wsFocusEl = null;
  function wsSyncFocusPane() {
    const ae = document.activeElement;
    if (ae === wsFocusEl) return;
    wsFocusEl = ae;
    if (!ae || ae.tagName !== "IFRAME") return;
    const pane = ae.closest(".ws-pane");
    if (!pane) return;
    const idx = Number(pane.dataset.pane);
    if (Number.isInteger(idx) && idx >= 0 && idx < wsLayout && idx !== wsActivePane) {
      wsActivatePane(idx);
    }
  }
  window.addEventListener("blur", () => setTimeout(wsSyncFocusPane, 0));
  window.addEventListener("focus", wsSyncFocusPane);
  document.addEventListener("focusin", wsSyncFocusPane);
  setInterval(wsSyncFocusPane, 150);

  function wsSavePanes() {
    try {
      const data = wsPanes.slice(0, wsLayout).map((p) => p ? { tool: p.toolKey, session: p.session, project: p.project, page: p.page || null } : null);
      localStorage.setItem(WS_PANES_KEY, JSON.stringify(data));
      localStorage.setItem(WS_ACTIVE_KEY, String(wsActivePane));
    } catch (e) { /* localStorage может быть недоступен */ }
  }

  function wsRestorePanes() {
    let saved = null;
    try { saved = JSON.parse(localStorage.getItem(WS_PANES_KEY) || "null"); } catch (e) { return 0; }
    if (!Array.isArray(saved)) return 0;
    let n = 0;
    saved.slice(0, wsLayout).forEach((item, i) => {
      if (item && item.tool === "app:ghostty-shell") {
        item = { tool: "cli:shell", session: "shell", project: null, page: null };
      }
      if (!item || !item.tool) return;
      const tool = wsTools.get(item.tool);
      if (!tool) return;
      const session = tool.kind === "cli" ? (item.session || tool.session || tool.id) : null;
      const project = tool.kind === "cli" ? (item.project !== undefined ? item.project : null) : null;
      const key = tool.kind === "cli" ? item.tool + "#" + session : item.tool;
      const page = tool.kind === "gui" && !tool.service && typeof item.page === "string" &&
        item.page.startsWith("/") && !item.page.startsWith("//") ? item.page : null;
      wsPanes[i] = { key, toolKey: item.tool, tool, session, project, page };
      n++;
    });
    if (n) {
      const active = Number(localStorage.getItem(WS_ACTIVE_KEY) || 0);
      wsActivePane = Number.isInteger(active) && active >= 0 && active < wsLayout ? active : 0;
      if (!wsPanes[wsActivePane]) wsActivePane = wsPanes.findIndex(Boolean);
      if (wsActivePane < 0) wsActivePane = 0;
    }
    return n;
  }

  function wsOpenTool(toolKey, session, project, page) {
    if (toolKey === "app:ghostty-shell") {
      toolKey = "cli:shell";
      session = session || "shell";
    }
    const tool = wsTools.get(toolKey);
    if (!tool) return;
    if (tool.id === "code") wsRequestCodeFolder();
    if (!wsPanesBuilt) wsBuildPanes();
    const sess = tool.kind === "cli" ? (session || tool.session || tool.id) : null;
    const proj = tool.kind === "cli" ? (project !== undefined ? project : null) : null;
    const safePage = tool.kind === "gui" && !tool.service && typeof page === "string" &&
      page.startsWith("/") && !page.startsWith("//") ? page : null;
    const key = tool.kind === "cli" ? toolKey + "#" + sess : toolKey;
    if (tool.kind === "cli" && sess &&
        !(wsStatus.sessions || []).includes(sess) && !wsPendingSessions.has(sess)) {
      // ttyd/agent-launcher создаёт tmux-сессию уже после загрузки iframe.
      // Показываем чип сразу и подтверждаем его короткими опросами.
      wsPendingSessions.add(sess);
      wsConfirmPendingSession(sess, 0);
    }
    let idx = wsPanes.findIndex((p) => p && p.key === key);
    if (idx < 0) {
      idx = wsPanes.findIndex((p) => !p);
      if (idx < 0) idx = wsActivePane;
      wsPanes[idx] = { key, toolKey, tool, session: sess, project: proj, page: safePage };
    } else {
      wsPanes[idx].project = proj;
      if (safePage) {
        const pageChanged = wsPanes[idx].page !== safePage;
        wsPanes[idx].page = safePage;
        const frame = wsPaneEls[idx] && wsPaneEls[idx].iframe;
        if (pageChanged && frame) frame.src = safePage;
      }
    }
    wsActivePane = idx;
    wsActive = tool;
    wsActiveSession = sess;
    wsActiveProject = proj;
    localStorage.setItem(WS_LAST_KEY, key);
    wsSyncActiveItem();
    renderInstances();
    wsSyncPanes();
    updateActiveChrome();
    wsSavePanes();
    document.body.classList.remove("ws-mobile-open");
    // Свежий статус сервиса: если инструмент как раз перезапускается после смены
    // env, панель сразу покажет «запуск/перезапуск», а не белый экран ошибки.
    refreshSessions();
  }

  function wsResolveAgentTool(value) {
    if (!value || typeof value !== "string") return null;
    if (value === "app:ghostty-shell" || value === "ghostty-shell") return "cli:shell";
    if (wsTools.has(value)) return value;
    if (wsTools.has("cli:" + value)) return "cli:" + value;
    if (wsTools.has("app:" + value)) return "app:" + value;
    return null;
  }

  function wsOpenPage(path) {
    if (!path || typeof path !== "string" || path.charAt(0) !== "/" || path.startsWith("//")) return;
    const pathname = path.split("?")[0];
    let toolKey = "app:controls";
    if (pathname === "/projects.html") toolKey = "app:projects";
    else if (pathname === "/git.html") toolKey = "app:git";
    else if (pathname === "/controls.html") toolKey = "app:controls";
    else if (pathname === "/tasks.html") toolKey = "app:tasks";
    else if (pathname === "/team.html") toolKey = "app:team";
    wsOpenTool(toolKey, null, null, path);
  }

  function wsOpenNotificationTarget(url) {
    if (typeof url !== "string" || url === "/" || url.charAt(0) !== "/" || url.startsWith("//")) return;
    if (url.startsWith("/?")) {
      let parsed;
      try {
        parsed = new URL(url, location.origin);
      } catch (e) {
        return;
      }
      const app = parsed.searchParams.get("app");
      if (app === "app:ghostty-shell") {
        wsOpenTool(
          "cli:shell",
          parsed.searchParams.get("session") || "shell",
          parsed.searchParams.get("project") || null,
        );
        return;
      }
      if (!app || !wsTools.has(app)) return;
      wsOpenTool(
        app,
        parsed.searchParams.get("session") || null,
        parsed.searchParams.get("project") || null,
      );
      return;
    }
    wsOpenPage(url);
  }

  function wsHandleAgentUI(data) {
    if (!data || typeof data !== "object" || typeof data.action !== "string") return;
    if (data.action === "open") {
      const toolKey = wsResolveAgentTool(data.tool);
      if (!toolKey) return;
      wsOpenTool(toolKey, data.session || null,
        data.project !== undefined ? data.project : null, data.page || null);
      return;
    }
    if (data.action === "focus") {
      const toolKey = wsResolveAgentTool(data.tool);
      if (!toolKey) return;
      const session = data.session || null;
      const idx = wsPanes.findIndex((p) => p && p.toolKey === toolKey &&
        (!session || p.session === session));
      if (idx >= 0) wsActivatePane(idx);
      else wsOpenTool(toolKey, session, null);
      return;
    }
    if (data.action === "page") {
      wsOpenPage(data.path);
      return;
    }
    if (data.action === "project" && typeof data.project === "string") {
      wsOpenPage("/projects.html?project=" + encodeURIComponent(data.project));
    }
  }

  function wsHandleAgentNotification(data) {
    if (!data || typeof data !== "object" || typeof data.body !== "string" || !data.body) return;
    const title = typeof data.title === "string" && data.title ? data.title : "AgentPort";
    if (typeof wsToast === "function") wsToast(title + ": " + data.body);
    if ("Notification" in window && Notification.permission === "granted") {
      try {
        const note = new Notification(title, {
          body: data.body,
          tag: data.tag || "agentport-agent",
          icon: "/icon-192.png",
        });
        note.onclick = () => {
          window.focus();
          note.close();
          wsOpenNotificationTarget(data.url);
        };
      } catch (e) { /* ignore */ }
    }
  }

  function wsNewSession(tool, project) {
    const live = wsToolSessions(tool);
    if (live.length >= WS_MAX_INSTANCES) {
      wsToast("Лимит: не больше " + WS_MAX_INSTANCES + " экземпляров " + tool.name);
      return;
    }
    let session = tool.id;
    if (live.includes(session)) {
      let n = 2;
      while (live.includes(tool.id + "-" + n)) n++;
      session = tool.id + "-" + n;
    }
    wsOpenTool(tool.key, session, project || null);
    wsToast("Новый экземпляр: " + tool.name + " · " + session + (project ? " · " + project : ""));
  }

  function wsPickProject(tool, onPick) {
    const modal = document.getElementById("ws-project-modal");
    const title = document.getElementById("ws-project-title");
    const icon = document.getElementById("ws-project-icon");
    const list = document.getElementById("ws-project-list");
    if (!modal || !title || !list) return;
    title.textContent = "Проект для " + tool.name;
    if (icon) icon.innerHTML = iconSvg(tool.id);
    list.replaceChildren();
    const counts = {};
    Object.values(wsStatus.sessionProjects || {}).forEach((project) => {
      const key = project || "";
      counts[key] = (counts[key] || 0) + 1;
    });
    const items = [{ value: "", label: "Без проекта", hint: "корень /workspace", icon: "⌂", root: true }]
      .concat((wsStatus.projects || []).map((name) => ({
        value: name, label: name, hint: "projects/" + name, icon: "📁", count: counts[name] || 0
      })));
    items.forEach((item) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "ws-project-option" + (item.root ? " ws-project-option--root" : "");
      const iconEl = document.createElement("span");
      iconEl.className = "ws-project-option__icon";
      iconEl.textContent = item.icon;
      const body = document.createElement("span");
      body.className = "ws-project-option__body";
      const nameEl = document.createElement("span");
      nameEl.className = "ws-project-option__name";
      nameEl.textContent = item.label;
      const pathEl = document.createElement("span");
      pathEl.className = "ws-project-option__path";
      pathEl.textContent = item.hint;
      body.append(nameEl, pathEl);
      button.append(iconEl, body);
      if (item.count) {
        const countEl = document.createElement("span");
        countEl.className = "ws-project-option__count";
        countEl.textContent = String(item.count);
        button.appendChild(countEl);
      }
      const arrow = document.createElement("span");
      arrow.className = "ws-project-option__arrow";
      arrow.textContent = "→";
      button.appendChild(arrow);
      button.addEventListener("click", () => {
        modal.hidden = true;
        onPick(item.value);
      });
      list.appendChild(button);
    });
    modal.hidden = false;
  }

  async function wsKillSession(session) {
    if (!(await agentportConfirm("Завершить " + session + "?", {danger: true}))) return;
    let killed = false;
    try {
      const res = await agentportApi("/api/sessions/kill?name=" + encodeURIComponent(session), {method: "POST", headers: {"X-Agentport": "1"}});
      killed = !!res.ok;
      if (killed) wsToast("Сессия " + session + " завершена");
    } catch (e) {
      /* снекбар уже показан */
    }
    if (killed) {
      // Если эта сессия открыта в основной области, закрываем её панель
      // так же, как крестиком в заголовке панели.
      wsCloseSessionPanes(session);
    }
    refreshSessions();
  }

  function wsClosePane(i) {
    if (i < 0 || i >= wsLayout) return;
    if (wsLayout === 1) {
      wsPanes[0] = null;
      wsActivePane = 0;
      wsActive = null;
      wsActiveSession = null;
      wsActiveProject = null;
      wsSyncActiveItem();
      renderInstances();
      wsSyncPanes();
      updateActiveChrome();
      wsSavePanes();
      return;
    }
    const closingActive = wsActivePane === i;
    // Убираем только закрытую панель, не пересоздавая остальные iframe'ы:
    // иначе открытые инструменты перезагружались, как будто их открыли заново.
    if (wsPaneEls[i] && wsPaneEls[i].pane) wsPaneEls[i].pane.remove();
    wsPaneEls.splice(i, 1);
    wsPanes.splice(i, 1);
    if (wsActivePane > i) wsActivePane -= 1;
    wsLayout -= 1;
    localStorage.setItem(WS_LAYOUT_KEY, wsLayout);
    wsLayoutButtons();
    for (let k = 0; k < wsPaneEls.length; k++) {
      if (wsPaneEls[k] && wsPaneEls[k].pane) wsPaneEls[k].pane.dataset.pane = String(k);
    }
    wsCreateSplitters();
    if (closingActive) {
      const next = wsPanes.findIndex(Boolean);
      wsActivePane = next >= 0 ? next : 0;
    }
    if (wsActivePane >= wsLayout) wsActivePane = 0;
    const slot = wsPanes[wsActivePane];
    wsActive = slot ? slot.tool : null;
    wsActiveSession = slot ? slot.session : null;
    wsActiveProject = slot ? slot.project : null;
    wsSyncActiveItem();
    renderInstances();
    wsSyncPanes();
    updateActiveChrome();
    wsSavePanes();
    wsToast("Панель закрыта");
  }

  // Закрытие панели крестиком: для CLI-инструмента это то же, что «×» у
  // экземпляра в сайдбаре — завершить tmux-сессию (с подтверждением),
  // чтобы её индикатор активности пропал. GUI/сервисные панели просто
  // закрываются: их сервис останавливается отдельно.
  function wsClosePaneAction(i) {
    if (i < 0 || i >= wsLayout) return;
    const slot = wsPanes[i];
    if (slot && slot.tool && slot.tool.kind === "cli" && slot.session) {
      wsKillSession(slot.session);
      return;
    }
    wsClosePane(i);
  }

  function wsCloseSessionPanes(session) {
    for (let i = wsLayout - 1; i >= 0; i--) {
      const slot = wsPanes[i];
      if (slot && slot.session === session) wsClosePane(i);
    }
  }

  function renderInstances() {
    document.querySelectorAll(".ws-tool").forEach((row) => {
      const tool = wsTools.get(row.dataset.tool);
      const box = row.querySelector(".ws-instances");
      if (!tool || !box) return;
      const sessions = wsToolSessions(tool);
      box.hidden = !sessions.length;
      box.textContent = "";
      const add = row.querySelector(".ws-new");
      if (add) {
        const atLimit = sessions.length >= WS_MAX_INSTANCES;
        add.disabled = atLimit;
        add.title = atLimit ? "Лимит: " + WS_MAX_INSTANCES + " экземпляров" : "Новый экземпляр " + tool.name;
      }
      sessions.forEach((session) => {
        const chip = document.createElement("span");
        chip.className = "ws-chip";
        chip.dataset.session = session;
        if (wsActive && wsActive.key === tool.key && wsActiveSession === session) {
          chip.classList.add("is-active");
        }
        const open = document.createElement("button");
        open.type = "button";
        open.className = "ws-chip__open";
        const dot = document.createElement("span");
        dot.className = "ws-chip__dot";
        const info = wsStatus.statuses ? wsStatus.statuses[session] : null;
        const state = info ? info.state : "";
        dot.classList.toggle("is-on", wsIsSessionOn(session));
        dot.dataset.state = state;
        const label = document.createElement("span");
        label.className = "ws-chip__label";
        label.textContent = session === tool.id ? "1" : session.slice(tool.id.length + 1);
        const project = wsStatus.sessionProjects ? wsStatus.sessionProjects[session] : "";
        label.title = session + (project ? " · " + project : "") + (state ? " · " + (STATUS_LABEL[state] || state) : "");
        open.append(dot, label);
        open.addEventListener("click", () => wsOpenTool(tool.key, session));
        const kill = document.createElement("button");
        kill.type = "button";
        kill.className = "ws-chip__kill";
        kill.textContent = "×";
        kill.title = "Завершить экземпляр " + session;
        kill.addEventListener("click", (event) => {
          event.stopPropagation();
          wsKillSession(session);
        });
        chip.append(open, kill);
        box.appendChild(chip);
      });
    });
  }

  function wsIsIconSidebar() {
    return window.matchMedia("(min-width: 761px)").matches &&
      (document.body.classList.contains("ws-collapsed") ||
       document.body.classList.contains("ws-hidden"));
  }

  function wsEnsureSessionPopover() {
    if (wsSessionPop) return wsSessionPop;
    const pop = document.createElement("div");
    pop.id = "ws-session-pop";
    pop.className = "ws-session-pop";
    pop.hidden = true;
    pop.addEventListener("mouseenter", () => clearTimeout(wsSessionPopHideTimer));
    pop.addEventListener("mouseleave", wsScheduleHideSessionPopover);
    pop.addEventListener("click", (event) => {
      const tool = wsSessionPopTool;
      if (!tool) return;
      if (event.target.closest(".ws-session-pop__new")) {
        event.stopPropagation();
        wsHideSessionPopover();
        wsPickProject(tool, (project) => wsNewSession(tool, project));
        return;
      }
      const chip = event.target.closest(".ws-chip");
      if (!chip || !chip.dataset.session) return;
      const session = chip.dataset.session;
      if (event.target.closest(".ws-chip__kill")) {
        event.stopPropagation();
        wsHideSessionPopover();
        wsKillSession(session);
        return;
      }
      if (event.target.closest(".ws-chip__open")) {
        wsOpenTool(tool.key, session);
        wsHideSessionPopover();
      }
    });
    document.body.appendChild(pop);
    wsSessionPop = pop;
    return pop;
  }

  function wsShowSessionPopover(row, tool) {
    const box = row.querySelector(".ws-instances");
    if (!box || box.hidden) return;
    const pop = wsEnsureSessionPopover();
    clearTimeout(wsSessionPopHideTimer);
    wsSessionPopHideTimer = null;
    wsSessionPopTool = tool;
    pop.replaceChildren();
    const head = document.createElement("div");
    head.className = "ws-session-pop__head";
    const title = document.createElement("span");
    title.textContent = tool.name;
    head.appendChild(title);
    if (tool.kind === "cli" && tool.id !== "shell") {
      const add = document.createElement("button");
      add.type = "button";
      add.className = "ws-session-pop__new";
      add.textContent = "＋";
      add.title = "Новый экземпляр";
      add.setAttribute("aria-label", "Новый экземпляр");
      head.appendChild(add);
    }
    const list = box.cloneNode(true);
    list.hidden = false;
    list.classList.add("ws-instances--pop");
    pop.append(head, list);
    pop.hidden = false;
    const rowRect = row.getBoundingClientRect();
    const popRect = pop.getBoundingClientRect();
    const top = Math.max(8, Math.min(rowRect.top,
      window.innerHeight - popRect.height - 8));
    pop.style.left = Math.round(rowRect.right + 6) + "px";
    pop.style.top = Math.round(top) + "px";
  }

  function wsHideSessionPopover() {
    clearTimeout(wsSessionPopHideTimer);
    wsSessionPopHideTimer = null;
    if (wsSessionPop) wsSessionPop.hidden = true;
    wsSessionPopTool = null;
  }

  function wsScheduleHideSessionPopover() {
    clearTimeout(wsSessionPopHideTimer);
    wsSessionPopHideTimer = setTimeout(wsHideSessionPopover, 260);
  }

  function updateActiveChrome() {
    const t = wsActive;
    const session = t && t.kind === "cli" ? wsActiveSession : null;
    const project = t && t.kind === "cli" ? wsActiveProject : null;
    const badge = document.getElementById("ws-badge");
    const power = document.getElementById("ws-power");
    const open = document.getElementById("ws-open");
    const close = document.getElementById("ws-close");
    const select = document.getElementById("ws-select");
    if (!t) {
      badge.hidden = true;
      power.hidden = true;
      open.hidden = true;
      close.hidden = true;
      document.getElementById("ws-output").hidden = true;
      document.getElementById("ws-upload-label").hidden = true;
      select.hidden = true;
      document.getElementById("ws-keys").classList.remove("is-on");
      return;
    }
    // Служебные страницы портала (Проекты, Управление, Git) не являются
    // сервисами: у них нет статуса остановлено и не нужны кнопки
    // «открыть в новой вкладке» / «закрыть панель».
    const isInternal = t.kind === "gui" && !t.service;
    close.hidden = isInternal;
    const on = t.kind === "cli" ? wsIsSessionOn(session) : wsIsOn(t);
    const pending = wsPendingFor(t, session);
    badge.hidden = isInternal;
    badge.classList.toggle("is-off", !on);
    const stInfo = t.kind === "cli" && wsStatus.statuses ? wsStatus.statuses[session] : null;
    const stLabel = stInfo ? (STATUS_LABEL[stInfo.state] || "") : "";
    const badgeText = pending
      ? (pending.action === "stop" ? "выключение…" : "включение…")
      : (on ? (stLabel ? "запущено · " + stLabel : "запущено") : "остановлено");
    document.getElementById("ws-badge-text").textContent = badgeText;
    badge.setAttribute("aria-label", "Статус панели: " + badgeText);

    const powerable = t.kind === "cli" || ["desktop", "browser", "dsh", "hermes"].includes(t.service);
    power.hidden = !powerable;
    power.disabled = !!pending;
    const powerLabel = pending
      ? (pending.action === "stop" ? "Выключение…" : "Включение…")
      : (on ? "Выключить" : "Включить");
    power.setAttribute("aria-label", powerLabel);
    open.hidden = isInternal;
    open.href = wsToolHref(t, session, project);

    const isCli = t.kind === "cli";
    document.getElementById("ws-output").hidden = !isCli;
    document.getElementById("ws-upload-label").hidden = !isCli;
    select.hidden = !isCli;
    const selectionOn = isCli && session && wsStatus.mouse && wsStatus.mouse[session] === "off";
    select.classList.toggle("is-on", !!selectionOn);
    const selectionLabel = selectionOn
      ? "Режим выделения включён: мышь tmux отключена — выделяй текст мышью и копируй (Ctrl+Shift+C / Cmd+C)"
      : "Режим выделения: отключить мышь tmux, чтобы выделять текст мышью без Shift";
    select.setAttribute("aria-label", selectionLabel);
    document.getElementById("ws-keys").classList.toggle("is-on", isCli);
    document.getElementById("ws-app-title").textContent = t.name;
    const inst = session ? wsSessionLabel(t, session) : "";
    document.getElementById("ws-app-sub").textContent = t.kind === "cli"
      ? "tmux-сессия" + (project ? " · проект " + project : "") +
        (inst ? " · экземпляр " + inst : "") + " · " + t.hint
      : t.hint;
  }

  function updateWorkspaceStatus(data) {
    if (!data) return;
    wsStatus = {
      sessions: data.sessions || [],
      available: Array.isArray(data.available) ? new Set(data.available) : null,
      services: data.services || {},
      serviceHealth: data.serviceHealth || {},
      statuses: data.statuses || {},
      projects: Array.isArray(data.projects) ? data.projects : [],
      sessionProjects: data.session_projects || {},
      requirements: data.requirements || {},
      mouse: data.mouse || {}
    };
    handleServiceNotifications(data.serviceHealth);
    wsReconcilePowerPending();
    if (wsPendingSessions.size) {
      (wsStatus.sessions || []).forEach((name) => wsPendingSessions.delete(name));
    }
    document.querySelectorAll(".ws-item").forEach((el) => {
      const tool = wsTools.get(el.dataset.key);
      if (!tool) return;
      const missing = tool.kind === "cli" && wsStatus.available && !wsStatus.available.has(tool.id);
      el.dataset.missing = missing ? "1" : "";
      const dot = el.querySelector(".ws-dot");
      if (dot) {
        dot.classList.toggle("is-on", wsIsOn(tool));
        const info = tool.kind === "cli" ? wsStatus.statuses[tool.id] : null;
        const state = info ? info.state : "";
        dot.dataset.state = state;
        const req = tool.kind === "cli" ? wsMissingReqs(tool) : null;
        dot.classList.toggle("is-creds", !!req);
        dot.title = req
          ? (req.hard ? "Нужны креды: " : "Рекомендуется: ") + req.missing.map((m) => m.label).join(", ")
          : (STATUS_LABEL[state] || "");
      }
    });
    renderInstances();
    filterWorkspace();
    wsSyncPanes();
    updateActiveChrome();
  }

  function filterWorkspace() {
    document.querySelectorAll(".ws-tool").forEach((row) => {
      const item = row.querySelector(".ws-item");
      const missing = item && item.dataset.missing === "1";
      const hidden = wsHiddenTools.has(row.dataset.tool);
      row.hidden = !!missing || !!hidden;
    });
    document.querySelectorAll(".ws-group").forEach((group) => {
      const rows = group.querySelectorAll(".ws-tool");
      if (!rows.length) return;
      group.hidden = !Array.from(rows).some((row) => !row.hidden);
    });
  }

  const WS_ORDER_KEY = "agentport:ws-order";
  const WS_HIDDEN_KEY = "agentport:ws-hidden-tools";
  const WS_AVAILABLE_KEY = "agentport:ws-available";
  let cliOrder = cliTools.map((t) => t[0]);
  let appOrder = guiAppsAll.map((a) => a[0]);
  let wsHiddenTools = new Set();

  function loadAvailableCache() {
    try {
      const saved = JSON.parse(localStorage.getItem(WS_AVAILABLE_KEY) || "null");
      if (Array.isArray(saved)) wsStatus.available = new Set(saved);
    } catch (e) { /* ignore */ }
  }

  function loadHiddenTools() {
    try {
      const saved = JSON.parse(localStorage.getItem(WS_HIDDEN_KEY) || "[]");
      if (Array.isArray(saved)) {
        wsHiddenTools = new Set(saved.filter((key) => typeof key === "string" && wsTools.has(key)));
      }
    } catch (e) {
      wsHiddenTools = new Set();
    }
  }
  function loadOrder() {
    try {
      const saved = JSON.parse(localStorage.getItem(WS_ORDER_KEY) || "null");
      if (saved && Array.isArray(saved.cli)) {
        cliOrder = saved.cli.filter((id) => cliTools.some((t) => t[0] === id));
      }
      if (saved && Array.isArray(saved.app)) {
        appOrder = saved.app.filter((id) => guiAppsAll.some((a) => a[0] === id));
      }
    } catch (e) { /* ignore */ }
    cliTools.forEach((t) => { if (!cliOrder.includes(t[0])) cliOrder.push(t[0]); });
    guiAppsAll.forEach((a) => { if (!appOrder.includes(a[0])) appOrder.push(a[0]); });
  }
  function saveOrder() {
    try { localStorage.setItem(WS_ORDER_KEY, JSON.stringify({cli: cliOrder, app: appOrder})); } catch (e) { /* ignore */ }
  }
  loadOrder();
  loadHiddenTools();
  loadAvailableCache();
  window.addEventListener("storage", (event) => {
    if (event.key === WS_HIDDEN_KEY) {
      loadHiddenTools();
      filterWorkspace();
    }
  });

  function wsMissingReqs(tool) {
    if (!tool || tool.kind !== "cli") return null;
    const req = wsStatus.requirements && wsStatus.requirements[tool.id];
    if (!req || !req.missing || !req.missing.length) return null;
    return req;
  }

  function wsMissingHardReqs(tool) {
    const req = wsMissingReqs(tool);
    return req && req.hard ? req.missing : null;
  }

  function wsShowRequirements(tool, missing) {
    let modal = document.getElementById("ws-req-modal");
    if (!modal) {
      modal = document.createElement("div");
      modal.id = "ws-req-modal";
      modal.className = "ws-modal";
      modal.hidden = true;
      modal.innerHTML =
        '<div class="ws-modal__box ws-project-box">' +
        '<button class="ws-project-close" type="button" title="Закрыть">×</button>' +
        '<div class="ws-project-head"><div class="ws-project-icon"></div>' +
        '<div class="ws-project-heading"><h3></h3><p class="ws-project-hint"></p></div></div>' +
        '<ul class="ws-req-list"></ul>' +
        '<div class="ws-project-foot"><span class="ws-project-note">Добавь переменные в «Управление → Переменные окружения».</span>' +
        '<button class="ws-btn" type="button">Закрыть</button></div>' +
        '</div>';
      modal.querySelector(".ws-project-close").addEventListener("click", () => { modal.hidden = true; });
      modal.querySelectorAll(".ws-project-foot .ws-btn").forEach((btn) => {
        btn.addEventListener("click", () => { modal.hidden = true; });
      });
      modal.addEventListener("click", (event) => { if (event.target === modal) modal.hidden = true; });
      document.body.appendChild(modal);
    }
    modal.querySelector(".ws-project-icon").innerHTML = iconSvg(tool.id);
    modal.querySelector(".ws-project-heading h3").textContent = "Не хватает для запуска " + tool.name;
    modal.querySelector(".ws-project-hint").textContent = "Без этих кредов инструмент сразу завершится:";
    const list = modal.querySelector(".ws-req-list");
    list.replaceChildren();
    missing.forEach((m) => {
      const li = document.createElement("li");
      li.textContent = m.label + (m.var ? " (" + m.var + ")" : "");
      list.appendChild(li);
    });
    modal.hidden = false;
  }

  function enableGroupReordering(groupEl, kind) {
    groupEl.querySelectorAll(".ws-tool").forEach((row) => {
      const grip = document.createElement("span");
      grip.className = "ws-drag";
      grip.textContent = "⠿";
      grip.title = "Перетащи, чтобы отсортировать";
      row.insertBefore(grip, row.firstChild);

      grip.addEventListener("pointerdown", (event) => {
        event.preventDefault();
        event.stopPropagation();
        const startX = event.clientX;
        const startY = event.clientY;
        let dragging = false;
        let placeholder = null;

        const onMove = (e) => {
          if (!dragging) {
            if (Math.abs(e.clientX - startX) < 6 && Math.abs(e.clientY - startY) < 6) return;
            dragging = true;
            row.classList.add("is-dragging");
            placeholder = document.createElement("div");
            placeholder.className = "ws-drag-placeholder";
            placeholder.style.height = row.offsetHeight + "px";
            row.style.display = "none";
            groupEl.insertBefore(placeholder, row.nextSibling);
            try { grip.setPointerCapture(e.pointerId); } catch (err) { /* ok */ }
          }
          for (const item of groupEl.querySelectorAll(".ws-tool")) {
            if (item === row) continue;
            const rect = item.getBoundingClientRect();
            if (e.clientY >= rect.top && e.clientY <= rect.bottom) {
              const before = e.clientY < (rect.top + rect.height / 2);
              if (before) groupEl.insertBefore(placeholder, item);
              else groupEl.insertBefore(placeholder, item.nextSibling);
              break;
            }
          }
        };

        const onUp = () => {
          document.removeEventListener("pointermove", onMove);
          document.removeEventListener("pointerup", onUp);
          document.removeEventListener("pointercancel", onUp);
          if (dragging && placeholder) {
            placeholder.replaceWith(row);
            row.style.display = "";
            row.classList.remove("is-dragging");
            const ids = Array.from(groupEl.querySelectorAll(".ws-tool")).map((r) =>
              r.dataset.tool.replace(/^cli:/, "").replace(/^app:/, ""));
            if (kind === "cli") cliOrder = ids; else appOrder = ids;
            saveOrder();
          }
        };

        document.addEventListener("pointermove", onMove);
        document.addEventListener("pointerup", onUp);
        document.addEventListener("pointercancel", onUp);
      });
    });
  }

  function buildWorkspace() {
    if (wsBuilt) return;
    wsBuilt = true;
    const nav = document.getElementById("ws-nav");
    const cliKeys = cliOrder.filter((id) => cliTools.some((t) => t[0] === id)).map((id) => "cli:" + id);
    const appKeys = appOrder.filter((id) => guiApps.some((t) => t[0] === id)).map((id) => "app:" + id);
    const groups = [
      ["ТЕРМИНАЛ", cliKeys],
      ["ОРКЕСТРАЦИЯ", ["app:tasks", "app:team"]],
      ["ПРИЛОЖЕНИЯ", appKeys],
      ["УПРАВЛЕНИЕ", ["app:controls", "app:projects"]]
    ];
    groups.forEach(([title, keys]) => {
      const wrap = document.createElement("div");
      wrap.className = "ws-group";
      const h = document.createElement("div");
      h.className = "ws-group__title";
      h.textContent = title;
      wrap.appendChild(h);
      keys.forEach((key) => {
        const tool = wsTools.get(key);
        if (!tool) return;
        const row = document.createElement("div");
        row.className = "ws-tool";
        row.dataset.tool = key;
        const b = document.createElement("button");
        b.type = "button";
        b.className = "ws-item";
        b.dataset.key = key;
        b.dataset.missing = tool.kind === "cli" && wsStatus.available &&
          !wsStatus.available.has(tool.id) ? "1" : "";
        b.title = tool.name;
        b.innerHTML = iconSvg(tool.id) +
          '<span class="ws-item__label">' + tool.name + '</span>' +
          '<span class="ws-dot"></span>';
        b.addEventListener("click", () => {
          if (tool.kind === "cli" && wsIsIconSidebar() && wsToolSessions(tool).length) {
            wsShowSessionPopover(row, tool);
            return;
          }
          if (tool.kind === "cli") {
            const missing = wsMissingHardReqs(tool);
            if (missing) { wsShowRequirements(tool, missing); return; }
            wsPickProject(tool, (project) => wsNewSession(tool, project));
          } else {
            wsOpenTool(key);
          }
        });
        if (tool.kind === "cli") {
          row.addEventListener("mouseenter", () => {
            if (wsIsIconSidebar() && wsToolSessions(tool).length) {
              wsShowSessionPopover(row, tool);
            }
          });
          row.addEventListener("mouseleave", () => {
            if (wsIsIconSidebar()) wsScheduleHideSessionPopover();
          });
        }
        row.appendChild(b);
        if (tool.kind === "cli" && tool.id !== "shell") {
          const add = document.createElement("button");
          add.type = "button";
          add.className = "ws-new";
          add.textContent = "＋";
          add.title = "Новый экземпляр " + tool.name;
          add.addEventListener("click", (event) => {
            event.stopPropagation();
            const missing = wsMissingHardReqs(tool);
            if (missing) { wsShowRequirements(tool, missing); return; }
            wsPickProject(tool, (project) => wsNewSession(tool, project));
          });
          row.appendChild(add);
        }
        const inst = document.createElement("div");
        inst.className = "ws-instances";
        inst.hidden = true;
        row.appendChild(inst);
        wrap.appendChild(row);
      });
      nav.appendChild(wrap);
      if (title === "ТЕРМИНАЛ") enableGroupReordering(wrap, "cli");
      else if (title === "ПРИЛОЖЕНИЯ") enableGroupReordering(wrap, "app");
    });
    filterWorkspace();
  }

  function setView() {
    document.body.dataset.view = "workspace";
    buildWorkspace();
    if (!wsPanesBuilt) wsBuildPanes();
    const restored = wsRestorePanes();
    if (!restored) {
      const last = parsePaneKey(localStorage.getItem(WS_LAST_KEY));
      const lastToolKey = last ? wsResolveAgentTool(last.toolKey) : null;
      if (last && lastToolKey) {
        wsOpenTool(lastToolKey, last.session);
      } else {
        document.getElementById("ws-empty").hidden = false;
        document.getElementById("ws-panes").hidden = true;
      }
    } else {
      const slot = wsPanes[wsActivePane];
      wsActive = slot ? slot.tool : null;
      wsActiveSession = slot ? slot.session : null;
      wsActiveProject = slot ? slot.project : null;
      wsSyncActiveItem();
      document.getElementById("ws-empty").hidden = true;
      document.getElementById("ws-panes").hidden = false;
      renderInstances();
      wsSyncPanes();
      updateActiveChrome();
    }
    document.body.classList.remove("ws-mobile-open");
  }

  function wsSidebarState() {
    if (document.body.classList.contains("ws-hidden")) return 2;
    if (document.body.classList.contains("ws-collapsed")) return 1;
    return 0;
  }

  function updateSidebarToggle() {
    const menu = document.getElementById("ws-menu");
    if (!menu) return;
    const state = wsSidebarState();
    const opening = wsSideCollapseDir === "opening";
    menu.classList.toggle("is-flipped", opening);
    const label = state === 0
      ? "Свернуть до иконок"
      : state === 2
        ? "Показать панель инструментов"
        : (opening ? "Развернуть сайдбар" : "Скрыть сайдбар полностью");
    menu.setAttribute("aria-label", label);
    menu.setAttribute("aria-expanded", state === 0 ? "true" : "false");
  }

  function setSidebarState(state) {
    const prev = wsSidebarState();
    state = Math.max(0, Math.min(2, Number(state) || 0));
    if (state === 0) wsSideCollapseDir = "closing";
    else if (state === 2) wsSideCollapseDir = "opening";
    else if (prev !== 1) wsSideCollapseDir = prev === 2 ? "opening" : "closing";
    document.body.classList.toggle("ws-collapsed", state === 1);
    document.body.classList.toggle("ws-hidden", state === 2);
    localStorage.setItem(WS_COLLAPSE_KEY, String(state));
    updateSidebarToggle();
    wsHideSessionPopover();
  }

  function toggleSidebar() {
    const state = wsSidebarState();
    if (state === 2) setSidebarState(1);
    else if (state === 1) setSidebarState(wsSideCollapseDir === "opening" ? 0 : 2);
    else setSidebarState(1);
  }

  function initWorkspaceTooltips() {
    const tip = document.getElementById("ws-tooltip");
    if (!tip) return;
    const ROOTS = ".ws-top, .ws-pane__head, .ws-modal, .ws-notify-pop";
    const TARGETS = "button, a, label, [role='button'], .ws-badge, .ws-conn";
    let current = null;

    function labelFor(el) {
      return (el.getAttribute("data-tooltip") || el.getAttribute("aria-label") || "").trim();
    }

    function targetOf(node) {
      if (!node || !node.closest) return null;
      const el = node.closest(TARGETS);
      if (!el || !el.closest(ROOTS) || !labelFor(el)) return null;
      return el;
    }

    function hide() {
      current = null;
      tip.hidden = true;
    }

    function show(el) {
      const text = labelFor(el);
      if (!text) return;
      current = el;
      tip.textContent = text;
      tip.hidden = false;
      const targetRect = el.getBoundingClientRect();
      const tipRect = tip.getBoundingClientRect();
      let left = targetRect.left + (targetRect.width - tipRect.width) / 2;
      left = Math.max(8, Math.min(window.innerWidth - tipRect.width - 8, left));
      let top = targetRect.bottom + 8;
      if (top + tipRect.height > window.innerHeight - 8) {
        top = targetRect.top - tipRect.height - 8;
      }
      tip.style.left = Math.round(left) + "px";
      tip.style.top = Math.round(Math.max(8, top)) + "px";
    }

    document.addEventListener("pointerover", (event) => {
      const el = targetOf(event.target);
      if (!el || el === current) return;
      show(el);
    });
    document.addEventListener("pointerout", (event) => {
      if (!current) return;
      const to = event.relatedTarget;
      if (to && current.contains(to)) return;
      if (targetOf(to) === current) return;
      hide();
    });
    document.addEventListener("focusin", (event) => {
      const el = targetOf(event.target);
      if (!el) return;
      show(el);
    });
    document.addEventListener("focusout", () => { hide(); });
    document.addEventListener("click", () => { hide(); }, true);
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") hide();
    });
    window.addEventListener("scroll", hide, true);
    window.addEventListener("resize", hide);
    window.addEventListener("blur", hide);
    window.addEventListener("agentport:languagechange", hide);
  }


  function wsToast(message) {
    const el = document.getElementById("ws-toast");
    el.textContent = message;
    el.hidden = false;
    clearTimeout(wsToast._t);
    wsToast._t = setTimeout(() => { el.hidden = true; }, 2600);
  }

  async function wsSendKey(key) {
    if (!wsActive || wsActive.kind !== "cli" || !wsActiveSession) return;
    try {
      await agentportApi("/api/sessions/send?name=" + encodeURIComponent(wsActiveSession) +
        "&key=" + encodeURIComponent(key), {method: "POST", headers: {"X-Agentport": "1"}});
    } catch (e) {
      /* снекбар уже показан */
    }
  }

  document.querySelectorAll("#ws-keys [data-key]").forEach((btn) => {
    btn.addEventListener("click", () => wsSendKey(btn.dataset.key));
  });

  let wsOutputRaw = "";

  function renderOutput() {
    const q = document.getElementById("ws-output-search").value.trim().toLowerCase();
    const lines = wsOutputRaw.split("\n");
    const filtered = q ? lines.filter((line) => line.toLowerCase().includes(q)) : lines;
    document.getElementById("ws-output-text").textContent = filtered.join("\n");
  }


  const wsKeys = document.getElementById("ws-keys");
  const wsKeysHandle = document.getElementById("ws-keys-handle");
  let wsKeysPos = { kx: 0, ky: 0 };
  let wsKeysDrag = null;

  function wsKeysClamp(pos) {
    const body = wsKeys.parentElement;
    if (!body || !wsKeys.offsetWidth) return pos;
    const maxX = Math.max(0, (body.clientWidth - wsKeys.offsetWidth) / 2 - 8);
    const maxY = Math.max(0, body.clientHeight - wsKeys.offsetHeight - 16);
    return {
      kx: Math.min(maxX, Math.max(-maxX, pos.kx)),
      ky: Math.min(0, Math.max(-maxY, pos.ky))
    };
  }

  function wsKeysApply(pos) {
    wsKeysPos = wsKeysClamp(pos);
    wsKeys.style.setProperty("--kx", wsKeysPos.kx + "px");
    wsKeys.style.setProperty("--ky", wsKeysPos.ky + "px");
  }

  function wsKeysSave() {
    try { localStorage.setItem("agentport.keys.pos", JSON.stringify(wsKeysPos)); } catch (e) {}
  }

  try {
    const saved = JSON.parse(localStorage.getItem("agentport.keys.pos") || "null");
    if (saved && Number.isFinite(saved.kx) && Number.isFinite(saved.ky)) wsKeysPos = saved;
  } catch (e) {}

  wsKeys.addEventListener("pointerdown", (event) => {
    if (event.target.closest("button")) return;
    event.preventDefault();
    wsKeys.setPointerCapture(event.pointerId);
    wsKeysDrag = { x: event.clientX, y: event.clientY, base: { ...wsKeysPos } };
    wsKeysHandle.style.cursor = "grabbing";
  });

  wsKeys.addEventListener("pointermove", (event) => {
    if (!wsKeysDrag) return;
    event.preventDefault();
    wsKeysApply({
      kx: wsKeysDrag.base.kx + event.clientX - wsKeysDrag.x,
      ky: wsKeysDrag.base.ky + event.clientY - wsKeysDrag.y
    });
  });

  function wsKeysEnd() {
    if (!wsKeysDrag) return;
    wsKeysDrag = null;
    wsKeysHandle.style.cursor = "";
    wsKeysSave();
  }
  wsKeys.addEventListener("pointerup", wsKeysEnd);
  wsKeys.addEventListener("pointercancel", wsKeysEnd);

  wsKeys.addEventListener("dblclick", (event) => {
    if (event.target.closest("button")) return;
    wsKeysApply({ kx: 0, ky: 0 });
    wsKeysSave();
  });

  window.addEventListener("resize", () => wsKeysApply(wsKeysPos));

  // восстановить позицию после появления панели
  const wsKeysObserver = new MutationObserver(() => {
    if (wsKeys.classList.contains("is-on")) wsKeysApply(wsKeysPos);
  });
  wsKeysObserver.observe(wsKeys, { attributes: true, attributeFilter: ["class"] });
  wsKeysApply(wsKeysPos);
  document.getElementById("ws-output").addEventListener("click", async () => {
    if (!wsActive || wsActive.kind !== "cli" || !wsActiveSession) return;
    try {
      const res = await agentportApi("/api/sessions/capture?name=" +
        encodeURIComponent(wsActiveSession) + "&lines=3000", {cache: "no-store"});
      if (!res.ok) return;
      const data = await res.json();
      wsOutputRaw = data.output || "";
      document.getElementById("ws-output-search").value = "";
      renderOutput();
      document.getElementById("ws-modal").hidden = false;
    } catch (e) {
      /* снекбар уже показан */
    }
  });
  document.getElementById("ws-output-close").addEventListener("click", () => {
    document.getElementById("ws-modal").hidden = true;
  });
  document.getElementById("ws-select").addEventListener("click", async () => {
    if (!wsActive || wsActive.kind !== "cli" || !wsActiveSession) return;
    const session = wsActiveSession;
    const current = wsStatus.mouse && wsStatus.mouse[session] === "off";
    const next = current ? "on" : "off";
    try {
      const res = await agentportApi("/api/sessions/mouse?name=" + encodeURIComponent(session) +
        "&state=" + next, {method: "POST", headers: {"X-Agentport": "1"}});
      if (res.ok) {
        wsStatus.mouse = wsStatus.mouse || {};
        wsStatus.mouse[session] = next;
        updateActiveChrome();
        wsToast(next === "off"
          ? "Режим выделения включён — выделяй текст мышью, затем Ctrl+Shift+C (Cmd+C)"
          : "Режим выделения выключен — мышь снова управляет tmux");
      }
    } catch (e) {
      /* снекбар уже показан */
    }
  });
  document.getElementById("ws-modal").addEventListener("click", (event) => {
    if (event.target.id === "ws-modal") document.getElementById("ws-modal").hidden = true;
  });
  document.getElementById("ws-output-search").addEventListener("input", renderOutput);
  document.getElementById("ws-output-copy").addEventListener("click", async () => {
    const text = document.getElementById("ws-output-text").textContent;
    try {
      await navigator.clipboard.writeText(text);
      wsToast("Скопировано");
    } catch (e) {
      wsToast("Браузер не дал доступ к буферу");
    }
  });

  document.getElementById("ws-upload").addEventListener("change", async (event) => {
    const file = event.target.files && event.target.files[0];
    event.target.value = "";
    if (!file) return;
    try {
      const res = await agentportApi("/api/sessions/upload?name=" + encodeURIComponent(file.name), {
        method: "PUT",
        headers: {"X-Agentport": "1"},
        body: file
      });
      if (!res.ok) return;
      const data = await res.json();
      if (data.status === "ok") wsToast("Загружено: " + data.path);
      else agentportSnackbar("Ошибка загрузки: " + (data.message || res.status), true);
    } catch (e) {
      /* снекбар уже показан */
    }
  });

  document.querySelectorAll("#ws-layout [data-layout]").forEach((btn) => {
    btn.addEventListener("click", () => wsSetLayout(Number(btn.dataset.layout)));
  });
  document.getElementById("ws-close").addEventListener("click", () => wsClosePaneAction(wsActivePane));
  document.addEventListener("keydown", (event) => {
    if (!event.ctrlKey || event.altKey || event.metaKey) return;
    const target = event.target;
    if (target && target.closest && target.closest("input, textarea, select, [contenteditable='true']")) return;
    const key = event.key.toLowerCase();
    if (key === "w") { event.preventDefault(); wsClosePaneAction(wsActivePane); return; }
    if (key >= "1" && key <= "4") { event.preventDefault(); wsSetLayout(Number(key)); }
  });

  const sidebarToggle = document.getElementById("ws-menu");
  sidebarToggle.addEventListener("click", (event) => {
    // Одиночный клик ждём 200 мс, чтобы отличить его от двойного: двойной
    // клик не должен проходить через промежуточные состояния сайдбара.
    if (event.detail === 0) {
      if (window.innerWidth <= 760) document.body.classList.toggle("ws-mobile-open");
      else toggleSidebar();
      return;
    }
    if (event.detail > 1) return;
    wsSidebarClickState = wsSidebarState();
    wsSidebarClickMobile = window.innerWidth <= 760
      && document.body.classList.contains("ws-mobile-open");
    clearTimeout(wsSidebarClickTimer);
    wsSidebarClickTimer = setTimeout(() => {
      wsSidebarClickTimer = null;
      if (window.innerWidth <= 760) document.body.classList.toggle("ws-mobile-open");
      else toggleSidebar();
    }, 200);
  });
  sidebarToggle.addEventListener("dblclick", (event) => {
    event.preventDefault();
    clearTimeout(wsSidebarClickTimer);
    wsSidebarClickTimer = null;
    if (window.innerWidth <= 760) {
      document.body.classList.toggle("ws-mobile-open", !wsSidebarClickMobile);
      wsSidebarClickMobile = null;
      return;
    }
    // Из полностью скрытого состояния — развернуть на всю ширину; из любого
    // другого (развёрнут или иконки) — скрыть до максимума.
    const start = wsSidebarClickState === null ? wsSidebarState() : wsSidebarClickState;
    setSidebarState(start === 2 ? 0 : 2);
    wsSidebarClickState = null;
  });
  document.getElementById("ws-power").addEventListener("click", async () => {
    const t = wsActive;
    if (!t) return;
    const isCli = t.kind === "cli";
    const session = isCli ? (wsActiveSession || t.id) : null;
    const key = wsPendingKey(t, session);
    if (!key || wsPowerPending[key]) return;
    const on = isCli ? wsIsSessionOn(session) : wsIsOn(t);
    const action = on ? "stop" : "start";
    wsPowerPending[key] = { action, expires: Date.now() + (isCli ? 30000 : 120000) };
    updateActiveChrome();
    wsSyncPanes();
    try {
      let res;
      if (isCli) {
        res = await agentportApi("/api/sessions/" + (on ? "kill" : "start") +
          "?name=" + encodeURIComponent(session), {method: "POST", headers: {"X-Agentport": "1"}});
      } else {
        res = await agentportApi("/api/power?service=" + encodeURIComponent(t.service) +
          "&action=" + action, {method: "POST", headers: {"X-Agentport": "1"}});
      }
      if (!res.ok) throw new Error("power request failed");
      if (!isCli) {
        const body = await res.clone().json().catch(() => null);
        if (body && body.ok === false) {
          agentportSnackbar(body.error || "Не удалось изменить состояние сервиса", true);
          throw new Error(body.error || "power failed");
        }
      }
    } catch (e) {
      /* снекбар уже показан */
      delete wsPowerPending[key];
      updateActiveChrome();
      wsSyncPanes();
    } finally {
      refreshSessions();
    }
  });
  const projectCancel = document.getElementById("ws-project-cancel");
  if (projectCancel) {
    projectCancel.addEventListener("click", () => {
      document.getElementById("ws-project-modal").hidden = true;
    });
  }
  const projectClose = document.getElementById("ws-project-close");
  if (projectClose) {
    projectClose.addEventListener("click", () => {
      document.getElementById("ws-project-modal").hidden = true;
    });
  }
  const projectModal = document.getElementById("ws-project-modal");
  if (projectModal) {
    projectModal.addEventListener("click", (event) => {
      if (event.target === projectModal) projectModal.hidden = true;
    });
  }
  buildWorkspace();
  wsLayoutButtons();
  wsStartCodeFolderBridge();
  const savedCollapse = localStorage.getItem(WS_COLLAPSE_KEY);
  setSidebarState(savedCollapse === "2" ? 2 : savedCollapse === "1" ? 1 : 0);
  const bootParams = new URLSearchParams(location.search);
  if (bootParams.get("collapsed") === "2") setSidebarState(2);
  else if (bootParams.get("collapsed") === "1") setSidebarState(1);
  setView();
  if (bootParams.get("app") && wsTools.has(bootParams.get("app"))) {
    wsOpenTool(bootParams.get("app"));
  }
  const bootOpen = bootParams.get("open");
  if (bootOpen && bootOpen.charAt(0) === "/" && !bootOpen.startsWith("//")) {
    wsOpenNotificationTarget(bootOpen);
    try {
      const clean = new URL(location.href);
      clean.searchParams.delete("open");
      history.replaceState(null, "", clean.pathname + clean.search + clean.hash);
    } catch (e) { /* ignore */ }
  }

  wsSetConn("connecting");
  wsLoadUpdateStatus();
  refreshSessions();
  wsConnectLiveEvents();
  document.addEventListener("pointerdown", (event) => {
    if (wsSessionPop && !wsSessionPop.hidden &&
        !event.target.closest(".ws-session-pop") &&
        !event.target.closest(".ws-tool")) {
      wsHideSessionPopover();
    }
  }, true);
  document.getElementById("ws-nav").addEventListener("scroll", wsHideSessionPopover, {passive: true});
  window.addEventListener("resize", wsHideSessionPopover);
  window.addEventListener("resize", wsRenderPaneTabs);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) {
      wsRequestCodeFolder();
      refreshSessions();
    }
  });
  const notifyIcon = document.getElementById("ws-notify");
  if (notifyIcon) {
    notifyIcon.addEventListener("click", (event) => {
      event.stopPropagation();
      wsSetNotifyOpen(!wsNotifyOpen);
    });
  }
  const bannerAction = document.getElementById("ws-banner-reload");
  if (bannerAction) {
    bannerAction.addEventListener("click", () => {
      const action = bannerAction.dataset.action || "";
      if (action === "retry") {
        wsSetNotifyOpen(false);
        refreshSessions();
        return;
      }
      if (action === "reload") {
        wsSetNotifyOpen(false);
        if (window.top && window.top !== window) window.top.location.reload();
        else window.location.reload();
      }
    });
  }
  const bannerLink = document.getElementById("ws-banner-link");
  if (bannerLink) {
    bannerLink.addEventListener("click", (event) => {
      event.preventDefault();
      wsSetNotifyOpen(false);
      wsOpenPage("/update.html");
    });
  }
  const bannerClose = document.getElementById("ws-banner-close");
  if (bannerClose) {
    bannerClose.addEventListener("click", () => {
      const u = wsUpdate || {};
      if (u.state === "done" || u.state === "failed" || u.state === "stopped") {
        wsUpdateDismissed = wsUpdateKey(u);
        try { localStorage.setItem("agentport:update-banner-dismissed", wsUpdateDismissed); } catch (e) { /* ignore */ }
      }
      wsSetNotifyOpen(false);
    });
  }
  document.addEventListener("pointerdown", (event) => {
    if (!wsNotifyOpen) return;
    if (event.target.closest && (event.target.closest("#ws-banner") || event.target.closest("#ws-notify"))) return;
    wsSetNotifyOpen(false);
  }, true);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && wsNotifyOpen) wsSetNotifyOpen(false);
  });
  window.addEventListener("resize", () => { if (wsNotifyOpen) wsPositionNotifyPop(); });
  // PWA install: beforeinstallprompt работает только в top-level документе.
  // Страница «Управление» открыта в iframe панели и просит установку через postMessage.
  let pwaInstallEvent = null;
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    pwaInstallEvent = event;
  });
  window.addEventListener("appinstalled", () => {
    pwaInstallEvent = null;
  });
  window.addEventListener("message", (event) => {
    if (!event.data) return;
    const type = event.data.type;
    if (
      type !== "agentport:terminal-open-url" &&
      type !== "agentport:terminal-notify"
    ) {
      return;
    }
    let cliOrigin = "";
    try {
      cliOrigin = new URL(cliBase).origin;
    } catch (e) {
      return;
    }
    if (event.origin !== cliOrigin) return;
    if (type === "agentport:terminal-open-url") {
      const url = String(event.data.url || "");
      if (!/^https?:\/\//i.test(url)) return;
      agentportApi("/api/agent/open", {
        method: "POST",
        headers: {"Content-Type": "application/json", "X-Agentport": "1"},
        body: JSON.stringify({url}),
      }, {silent: true}).catch(() => {});
      return;
    }
    const title = String(event.data.title || "Терминал")
      .replace(/[\r\n]+/g, " ")
      .trim()
      .slice(0, 120);
    const body = String(event.data.body || "").trim().slice(0, 2000);
    if (!title || !body) return;
    const rawUrl = typeof event.data.url === "string" ? event.data.url : "";
    const url =
      rawUrl.length <= 512 && rawUrl.startsWith("/") && !rawUrl.startsWith("//")
        ? rawUrl
        : "/";
    agentportApi("/api/agent/notify", {
      method: "POST",
      headers: {"Content-Type": "application/json", "X-Agentport": "1"},
      body: JSON.stringify({
        title,
        body,
        url,
        tag: "agentport-terminal",
      }),
    }, {silent: true}).catch(() => {});
  });
  window.addEventListener("message", (event) => {
    if (event.origin !== location.origin) return;
    if (!event.data || event.data.type !== "agentport:install") return;
    if (!pwaInstallEvent) return;
    const promptEvent = pwaInstallEvent;
    pwaInstallEvent = null;
    promptEvent.prompt();
    if (promptEvent.userChoice) {
      promptEvent.userChoice.finally(() => {});
    }
  });

  initWorkspaceTooltips();

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
    navigator.serviceWorker.addEventListener("message", (event) => {
      const data = event.data;
      if (!data || data.type !== "agentport:open-url" || typeof data.url !== "string") return;
      wsOpenNotificationTarget(data.url);
    });
  }
