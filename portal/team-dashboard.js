(function () {
  "use strict";
  const $ = id => document.getElementById(id);
  const teamId = new URLSearchParams(location.search).get("team");
  const teamPath = teamId ? "/api/teams/" + encodeURIComponent(teamId) : "/api/teams";
  const taskPath = (task, action) => `/api/tasks/${encodeURIComponent(task.id)}/${action}`;
  const toolLabels = {
    claude: "Claude Code", codex: "Codex", qwen: "Qwen Code", "cursor-agent": "Cursor Agent",
    kimi: "Kimi Code", devin: "Devin CLI", agy: "Antigravity CLI", glm: "GLM", gigachat: "GigaChat",
    opencode: "OpenCode", omp: "oh-my-pi", hermes: "Hermes", dsh: "DeepSeek Harness"
  };
  const statusLabels = {
    queued: "В очереди", claimed: "Назначена", working: "В работе", done: "Готово", failed: "Ошибка",
    conflict: "Конфликт", cancelled: "Отменена", integrating: "Интеграция", integrated: "Влито",
    blocked: "Ждёт зависимостей", idle: "Свободен", busy: "Занят", disabled: "Отключён",
    running: "Запущена", paused: "На паузе", completed: "Завершена", attention: "Требует внимания",
    ready: "Без запуска"
  };
  const esc = value => String(value ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;"}[c]));
  const PRESET_ROLES = ["Разработка", "Тестирование", "Ревью", "Инфраструктура", "Документация", "Дизайн"];
  const toolName = tool => toolLabels[tool] || tool;
  const projects = team => team.projects?.length ? team.projects.join(", ") : team.project;
  const csv = id => $(id).value.split(",").map(item => item.trim()).filter(Boolean);
  const value = id => $(id).value.trim();
  const date = new Intl.DateTimeFormat("ru-RU", {day:"numeric", month:"short", hour:"2-digit", minute:"2-digit"});
  const time = stamp => date.format(stamp * 1000);
  const pill = state => `<span class="pill" data-state="${esc(state)}">${esc(statusLabels[state] || state)}</span>`;
  const logCell = text => {
    const full = String(text || "").trim();
    if (!full) return '<span class="muted">—</span>';
    const lines = full.split("\n");
    const first = lines[0].trim() || "(пусто)";
    return `<details class="log"><summary><code>${esc(first)}</code></summary><pre>${esc(full)}</pre></details>`;
  };
  const taskState = task => task.status === "queued" && task.blocked_by.length ? "blocked" : task.status;
  const button = (action, text, danger = false) => `<button class="btn${danger ? " btn--danger" : ""}" data-action="${action}">${text}</button>`;
  const empty = text => `<div class="empty">${text}</div>`;
  let board, tasks, members;
  let available = [], toolRequest;
  let saving = false;

  async function api(path, body) {
    let response;
    try {
      response = await fetch(path, body === undefined ? undefined : {
        method: "POST", headers: {"Content-Type":"application/json", "X-Agentport":"1"}, body: JSON.stringify(body)
      });
    } catch (error) {
      throw new Error("Не удалось связаться с сервером. Проверьте подключение.", {cause: error});
    }
    if (!response.ok) {
      const problem = await response.json().catch(() => null);
      throw new Error(problem?.error || `Ошибка сервера: HTTP ${response.status}`);
    }
    return response.json();
  }

  function workspace(command) {
    api("/api/agent/ui", command).catch(error => agentportSnackbar(error.message, true));
  }
  function openSession(tool, session) {
    workspace({action:"open", tool, session});
  }
  $("goto-tasks").onclick = () => workspace({action:"page", path:"/tasks.html"});

  // Переключение разделов доски: виден один блок, остальные появляются по табам.
  const dashTabs = Array.from(document.querySelectorAll(".dash-tabs [role=tab]"));
  const panes = new Map(dashTabs.map(tab => [tab.getAttribute("aria-controls"), $(tab.getAttribute("aria-controls"))]));
  function activateDashTab(name, focus = false) {
    const tab = $(`tab-${name}`);
    const pane = panes.get(name);
    if (!tab || !pane) return;
    for (const [id, el] of panes) {
      el.hidden = id !== name;
      el.classList.toggle("is-active", id === name);
    }
    for (const t of dashTabs) {
      const active = t === tab;
      t.classList.toggle("is-active", active);
      t.setAttribute("aria-selected", String(active));
      t.tabIndex = active ? 0 : -1;
    }
    if (focus) tab.focus();
  }
  document.querySelector(".dash-tabs").addEventListener("click", event => {
    const tab = event.target.closest("[role=tab]");
    if (!tab) return;
    activateDashTab(tab.getAttribute("aria-controls"));
  });
  document.querySelector(".dash-tabs").addEventListener("keydown", event => {
    const tab = event.target.closest("[role=tab]");
    if (!tab) return;
    const index = dashTabs.indexOf(tab);
    let next = null;
    if (event.key === "ArrowRight" || event.key === "ArrowDown") next = dashTabs[(index + 1) % dashTabs.length];
    else if (event.key === "ArrowLeft" || event.key === "ArrowUp") next = dashTabs[(index - 1 + dashTabs.length) % dashTabs.length];
    else if (event.key === "Home") next = dashTabs[0];
    else if (event.key === "End") next = dashTabs[dashTabs.length - 1];
    if (!next) return;
    event.preventDefault();
    activateDashTab(next.getAttribute("aria-controls"), true);
  });

  // Editors live outside the rendered data so SSE never replaces a draft or resets focus.
  let editor, returnFocus;
  function showEditor(id, title, submit) {
    editor = $(id);
    editor.reset();
    editor.onsubmit = event => {
      event.preventDefault();
      if (!saving) submit();
    };
    returnFocus = document.activeElement;
    $("editor-title").textContent = title;
    $("editor-error").hidden = true;
    $("editor").hidden = editor.hidden = false;
    $("page").inert = true;
    $("editor").scrollTop = 0;
    requestAnimationFrame(() => editor?.querySelector("input, textarea, .agentport-select__button, button")?.focus());
  }
  function closeEditor() {
    editor.hidden = $("editor").hidden = true;
    editor.onsubmit = null;
    editor = null;
    $("page").inert = false;
    returnFocus?.focus({preventScroll:true});
  }
  function editorError(message) {
    $("editor-error").textContent = message;
    $("editor-error").hidden = false;
    $("editor-error").scrollIntoView({block:"nearest"});
  }
  $("editor").onclick = event => {
    if (!saving && event.target.hasAttribute("data-close")) closeEditor();
  };
  document.addEventListener("keydown", event => {
    if (editor && !saving && event.key === "Escape" && !event.defaultPrevented) closeEditor();
  });

  // Even a failed assignment may have created worktrees and moved the task to failed.
  async function change(path, body, success, assignment) {
    if (saving) return;
    saving = true;
    const form = editor;
    const button = form?.querySelector("button:not([type=button])") || document.activeElement;
    if (button instanceof HTMLButtonElement) button.disabled = true;
    if (form) form.inert = true;
    $("editor-error").hidden = true;
    try {
      const result = await api(path, body);
      if (form) closeEditor();
      if (success) success(result);
      scheduleRefresh(0);
    } catch (error) {
      let message = error.message;
      if (assignment) {
        const latest = await api("/api/tasks/" + encodeURIComponent(assignment.id)).catch(() => null);
        if (latest && (!canAssign(latest.task) || latest.task.attempt !== assignment.attempt)) {
          closeEditor();
          message += latest.task.status === "failed" ? " Верните задачу в очередь, чтобы повторить назначение." : " Статус задачи изменился.";
        }
      }
      if (editor) editorError(message);
      else agentportSnackbar(message, true);
      scheduleRefresh(0);
    } finally {
      if (button instanceof HTMLButtonElement) button.disabled = false;
      if (form) form.inert = false;
      saving = false;
    }
  }

  const models = new Map();
  function chooseAgent(prefix, tool = "", model = "", session = "") {
    const tools = $(prefix + "-tool"), modelSelect = $(prefix + "-model"), sessionInput = $(prefix + "-session");
    const optional = prefix === "ct-lead";
    tools.replaceChildren(new Option(optional ? "Без лида" : "Выберите инструмент", ""));
    for (const id of available) tools.add(new Option(toolName(id), id));
    if (tool && !available.includes(tool)) tools.add(new Option(toolName(tool) + " · недоступен", tool));
    tools.value = tool;
    if (sessionInput) sessionInput.value = session;
    async function refreshModels(selected) {
      const current = tools.value;
      const options = [new Option("По умолчанию", "")];
      if (selected) options.push(new Option(selected, selected));
      modelSelect.replaceChildren(...options);
      modelSelect.value = selected;
      modelSelect.disabled = !current;
      if (sessionInput && optional) sessionInput.disabled = !current;
      if (!current || !available.includes(current)) return;
      try {
        if (!models.has(current)) {
          const result = await api("/api/models?tool=" + encodeURIComponent(current));
          models.set(current, result.models);
        }
        if (tools.value !== current || tools.onchange !== onChange) return;
        const choices = models.get(current);
        modelSelect.replaceChildren(new Option("По умолчанию", ""));
        for (const m of choices) if (m.id) modelSelect.add(new Option(m.label || m.id, m.id));
        if (selected && !choices.some(m => m.id === selected)) modelSelect.add(new Option(selected, selected));
        modelSelect.value = selected;
      } catch (error) {
        if (tools.value === current && tools.onchange === onChange) agentportSnackbar("Не удалось загрузить список моделей: " + error.message, true);
      }
    }
    function onChange() {
      if (sessionInput) sessionInput.value = prefix === "assign" ? "" : tools.value;
      refreshModels("");
    }
    tools.onchange = onChange;
    if (toolRequest) {
      toolRequest.then(() => {
        if (tools.onchange === onChange && !tools.closest("form").hidden) chooseAgent(prefix, tool, modelSelect.value, sessionInput?.value);
      });
    }
    refreshModels(model);
  }
  function agent(prefix) {
    const tool = value(prefix + "-tool");
    if (!tool) return editorError(available.length ? "Выберите инструмент." : "Нет доступных инструментов. Проверьте настройки агентов.");
    return {tool, model: value(prefix + "-model")};
  }

  $("new-team-toggle").onclick = () => {
    showEditor("create-team-form", "Новая команда", () => {
      const body = {slug:value("ct-slug"), projects:csv("ct-project"), goal:value("ct-goal")};
      if (!body.slug || !body.projects.length) return editorError("Укажите код команды и хотя бы один проект.");
      const tool = value("ct-lead-tool");
      if (tool) Object.assign(body, {lead_tool:tool, lead_model:value("ct-lead-model"), lead_session:value("ct-lead-session") || tool});
      change("/api/teams", body, ({team}) => location.assign("/team.html?team=" + encodeURIComponent(team.id)));
    });
    chooseAgent("ct-lead");
  };
  $("edit-toggle").onclick = () => {
    const {team} = board;
    showEditor("team-edit", "Настройки команды", () => {
      const body = {
        slug:value("ed-slug"), projects:csv("ed-projects"), goal:value("ed-goal"),
        max_parallel:$("ed-parallel").valueAsNumber, budget_seconds:$("ed-budget").valueAsNumber,
        run_budget_seconds:$("ed-run-budget").valueAsNumber, reviewer_role:value("ed-reviewer-role"),
        require_review:$("ed-review").checked, auto_integrate:$("ed-auto").checked
      };
      if (!body.slug || !body.projects.length) return editorError("Укажите код команды и хотя бы один проект.");
      change(teamPath + "/update", body);
    });
    $("ed-slug").value = team.slug;
    $("ed-projects").value = projects(team);
    $("ed-goal").value = team.goal;
    $("ed-parallel").value = team.max_parallel;
    $("ed-budget").value = team.budget_seconds || 0;
    $("ed-run-budget").value = team.run_budget_seconds || 0;
    $("ed-reviewer-role").value = team.reviewer_role || "";
    $("ed-review").checked = !!team.require_review;
    $("ed-auto").checked = !!team.auto_integrate;
  };
  $("lead-toggle").onclick = () => {
    const {team} = board;
    showEditor("lead-edit", "Назначить лида", () => {
      const lead = agent("lead");
      if (lead) change(teamPath + "/lead", {...lead, session:value("lead-session") || lead.tool});
    });
    chooseAgent("lead", team.lead_tool, team.lead_model, team.lead_session);
  };
  $("start-team").onclick = () => change(teamPath + "/start", {}, result => agentportSnackbar("Сессия лида: " + result.session));
  $("lead-open").onclick = () => openSession(board.team.lead_tool, board.team.lead_session);
  $("message-form").onsubmit = event => {
    event.preventDefault();
    const message = value("message-text");
    if (!message) return agentportSnackbar("Введите сообщение.", true);
    change(teamPath + "/message", {message}, () => {
      if (value("message-text") === message) $("message-text").value = "";
      agentportSnackbar("Сообщение добавлено в ленту");
    });
  };
  $("start-run").onclick = () => change(teamPath + "/run", {});
  $("pause-run").onclick = () => change(teamPath + "/pause", {});
  $("resume-run").onclick = () => change(teamPath + "/resume", {});
  $("delete-team").onclick = async () => {
    const {team} = board;
    const ok = await agentportConfirm(
      `Удалить команду «${team.slug}» и все её задачи (${tasks.size})? Активные сессии будут остановлены, worktree и ветки задач удалены. Уже влитые изменения останутся в интеграционной ветке.`,
      {danger:true, confirmLabel:"Удалить команду"}
    );
    if (!ok) return;
    const btn = $("delete-team");
    btn.disabled = true;
    try {
      await api(teamPath + "/delete", {});
      location.assign("/team.html");
    } catch (error) {
      agentportSnackbar(error.message, true);
      btn.disabled = false;
    }
  };

  function memberForm(member) {
    showEditor("member-form", member ? "Изменить участника" : "Новый участник", () => {
      const worker = agent("member");
      if (!worker) return;
      if (!value("member-name")) return editorError("Введите имя участника.");
      change(teamPath + "/member", {
        ...worker, id:member?.id, name:value("member-name"), role:value("member-role"),
        instructions:value("member-instructions"), enabled:$("member-enabled").checked
      });
    });
    if (member) {
      $("member-name").value = member.name;
      $("member-role").value = member.role;
      $("member-instructions").value = member.instructions;
      $("member-enabled").checked = !!member.enabled;
    }
    chooseAgent("member", member?.tool, member?.model);
  }
  $("member-add").onclick = () => memberForm();
  $("member-list").onclick = async event => {
    const target = event.target.closest("[data-action]");
    if (!target) return;
    const member = members.get(target.closest("[data-member]").dataset.member);
    const {id, name, role, tool, model, session, instructions, enabled} = member;
    switch (target.dataset.action) {
      case "edit": return memberForm(member);
      case "open": return openSession(tool, session);
      case "toggle": return change(teamPath + "/member", {id, name, role, tool, model, instructions, enabled:!enabled});
      case "remove":
        if (await agentportConfirm(`Удалить участника «${name}» из команды?`, {danger:true, confirmLabel:"Удалить"})) {
          change(teamPath + "/remove-member", {id});
        }
    }
  };

  $("task-toggle").onclick = () => {
    showEditor("task-form", "Новая задача", () => {
      const body = {
        team_id:board.team.id, title:value("f-title"), brief:value("f-brief"), role:value("f-role"),
        priority:Number(value("f-priority")), depends_on:Array.from($("f-deps").querySelectorAll(":checked"), el => el.value)
      };
      if (!body.title) return editorError("Введите заголовок задачи.");
      if (value("f-repos")) body.repos = csv("f-repos");
      if (value("f-scopes")) body.write_scopes = csv("f-scopes");
      change("/api/tasks", body);
    });
    $("f-priority").value = "2";
    $("f-deps").innerHTML = board.tasks.map(t => `<label class="check"><input type="checkbox" value="${esc(t.id)}">${esc(t.title)} · ${esc(t.id)}</label>`).join("") || "Пока нет других задач";
  };
  const canAssign = task => task.status === "queued" && !task.blocked_by.length;
  function assign(task) {
    showEditor("assign-modal", "Назначить задачу", () => {
      const worker = agent("assign");
      if (!worker) return;
      const current = tasks.get(task.id);
      if (!canAssign(current) || task.attempt !== current.attempt) return editorError("Статус изменился. Вернитесь на доску и выберите задачу заново.");
      change(taskPath(task, "assign"), {...worker, session:value("assign-session"), attempt:task.attempt}, null, task);
    });
    $("assign-title").textContent = task.title;
    chooseAgent("assign", task.tool, task.model);
  }
  const notes = {
    done: ["Завершить задачу", "Итог работы · если оставить пустым, используем RESULT.md", "Готово"],
    failed: ["Отметить ошибку", "Что пошло не так?", "Завершить с ошибкой"],
    progress: ["Сообщить о ходе работы", "Что уже сделано?", "Обновить"],
    ask: ["Вопрос лиду", "Что нужно уточнить?", "Отправить"]
  };
  function taskNote(task, action) {
    const [title, label, submit] = notes[action];
    const complete = action === "done" || action === "failed";
    showEditor("task-note", title, () => {
      const message = value("note-text");
      if (!message && action !== "done") return editorError("Добавьте сообщение.");
      const body = complete ? {status:action, summary:message} : {message};
      change(taskPath(task, complete ? "complete" : action), {...body, attempt:task.attempt});
    });
    $("note-task").textContent = task.title;
    $("note-label").textContent = label;
    $("note-text").required = action !== "done";
    $("note-submit").textContent = submit;
  }
  $("task-list").onclick = async event => {
    const target = event.target.closest("[data-action]");
    if (!target) return;
    const task = tasks.get(target.closest("[data-task]").dataset.task);
    const action = target.dataset.action;
    if (action === "assign") return assign(task);
    if (action === "open") return openSession(task.tool, task.owner_session);
    if (action === "review-approve" || action === "review-reject") {
      return change(taskPath(task, "review"), {decision: action === "review-approve" ? "approved" : "rejected",
        attempt:task.attempt}, action === "review-approve" ? "Review одобрен" : "Review отклонён", task);
    }
    if (notes[action]) return taskNote(task, action);
    if (action === "cancel" || action === "reopen") {
      const cancel = action === "cancel";
      const question = `${cancel ? "Отменить задачу" : "Вернуть в очередь"} «${task.title}»? Сессия исполнителя будет остановлена, файлы сохранятся.`;
      if (!await agentportConfirm(question, {danger:cancel, confirmLabel:cancel ? "Отменить задачу" : "Вернуть в очередь", cancelLabel:"Назад"})) return;
    }
    change(taskPath(task, action), {attempt:task.attempt});
  };

  function renderTeams(teams) {
    $("teams").hidden = false;
    $("teams").innerHTML = teams.map(t => `
      <a class="card team-item" href="/team.html?team=${encodeURIComponent(t.id)}">
        <div><h2>${esc(t.slug)}</h2>${esc(t.goal || "Цель не задана")}</div>
        <div class="hint">${esc(projects(t))}<br>Лид: ${esc([toolName(t.lead_tool), t.lead_model].filter(Boolean).join(" · ") || "не назначен")}</div>
      </a>`).join("") || empty("Команд пока нет. Нажмите «Новая команда», чтобы создать первую.");
  }
  function renderOverview() {
    const {team, run} = board;
    const state = run?.status || "ready";
    const hasLead = !!(team.lead_tool || team.lead_session);
    $("h1").textContent = team.slug;
    document.title = team.slug + " — Команда — agentport";
    $("sub").textContent = "Проекты: " + projects(team);
    $("goal").textContent = team.goal || "Укажите цель в настройках команды.";
    $("run-state").innerHTML = pill(state);
    $("start-run").hidden = !["ready", "completed"].includes(state);
    $("pause-run").hidden = !["running", "attention"].includes(state);
    $("resume-run").hidden = !["paused", "attention"].includes(state);
        const info = [`Параллельно: до ${team.max_parallel}`, `Лимит задачи: ${team.budget_seconds ? `${team.budget_seconds} с` : "без лимита"}`,
          `Лимит запуска: ${team.run_budget_seconds ? `${team.run_budget_seconds} с` : "без лимита"}`,
          `Review перед интеграцией: ${team.require_review ? "обязателен" : "не нужен"}`,
          `Автоинтеграция: ${team.auto_integrate ? "вкл." : "выкл."}`];
    if (run) {
      info.push(`Старт: ${time(run.started_at)}`);
      if (run.finished_at) info.push(`Финиш: ${time(run.finished_at)}`);
      if (run.goal && run.goal !== team.goal) info.push(`Цель запуска: ${run.goal}`);
    }
    if (state === "paused") info.push("Новые назначения приостановлены. Начатые задачи продолжаются.");
    if (state === "attention") info.push("Проверьте задачи и последние события, затем продолжите запуск.");
    if (!run) info.push(hasLead ? "При запуске команды лид стартует автоматически." : "Для запуска без лида сначала создайте задачу.");
    $("run-info").textContent = info.join(" · ");
    const counts = {"Всего":tasks.size, "В очереди":0, "Ждут":0, "В работе":0, "Готово":0, "Ошибки":0};
    const category = {queued:"В очереди", blocked:"Ждут", claimed:"В работе", working:"В работе", integrating:"В работе", done:"Готово", integrated:"Готово", failed:"Ошибки", conflict:"Ошибки"};
    for (const task of tasks.values()) {
      const label = category[taskState(task)];
      if (label) counts[label]++;
    }
    $("summary").innerHTML = Object.entries(counts).map(([label, count]) => `<div class="summary-stat"><strong>${count}</strong><span>${label}</span></div>`).join("");
    $("lead-info").innerHTML = hasLead ? `<strong>${esc(toolName(team.lead_tool) || team.lead_session)}</strong><p class="hint">${esc([team.lead_model, team.lead_session].filter(Boolean).join(" · "))}</p>` :
      '<p class="hint">Без лида вы планируете задачи вручную. Для автоматической постановки задач назначьте лида.</p>';
    $("lead-toggle").textContent = hasLead ? "Сменить лида" : "Назначить лида";
    $("start-team").hidden = !hasLead;
    $("lead-open").hidden = !(team.lead_tool && team.lead_session);
  }
  function taskLink(id) {
    return `<a class="task-link" href="#task-${esc(id)}">${esc(tasks.get(id)?.title || id)}</a>`;
  }
  function renderMembers() {
    $("member-list").innerHTML = board.members.map(m => `
      <article class="member" data-member="${esc(m.id)}">
        <div class="member__top"><strong>${esc(m.name)}</strong>${pill(m.state)}</div>
        <div class="hint">${esc([m.role || "Без роли", toolName(m.tool), m.model, m.session].filter(Boolean).join(" · "))}</div>
        ${m.task_id ? `Задача: ${taskLink(m.task_id)}` : ""}
        <div class="actions">
          ${m.session ? button("open", "Открыть сессию") : ""}
          ${m.state === "busy" ? "" : button("edit", "Изменить") + button("toggle", m.enabled ? "Выключить" : "Включить") + button("remove", "Удалить", true)}
        </div>
      </article>`).join("") || empty("Добавьте постоянных исполнителей для автоматического назначения задач.");
    const roles = new Set([...PRESET_ROLES, ...board.members.map(m => m.role).filter(Boolean)]);
    $("roles").replaceChildren(...Array.from(roles, role => new Option(role, role)));
  }
  function taskActions(t) {
    const actions = [];
    if (canAssign(t)) actions.push(button("assign", "Назначить"));
    if (t.tool && t.owner_session && !["cancelled", "failed"].includes(t.status)) actions.push(button("open", "Открыть сессию"));
    if (t.status === "working") actions.push(button("progress", "Ход работы"), button("ask", "Спросить лида"), button("done", "Готово"), button("failed", "Ошибка", true));
    if (t.status === "done") {
      if (t.review_status === "pending") actions.push(button("review-approve", "Одобрить review"), button("review-reject", "Отклонить review", true));
      actions.push(button("enqueue", "В интеграцию"));
    }
    if (["done", "failed", "conflict", "cancelled"].includes(t.status)) actions.push(button("reopen", "Вернуть в очередь"));
    if (["queued", "claimed", "working"].includes(t.status)) actions.push(button("cancel", "Отменить", true));
    return actions.join("");
  }
  function taskRow(t, expanded) {
    const agent = [members.get(t.member_id)?.name, t.owner_session, toolName(t.tool), t.model].filter(Boolean).join(" · ");
    const repos = JSON.parse(t.repos).join(", ");
    const scopes = JSON.parse(t.write_scopes).join(", ");
    return `<article class="task" id="task-${esc(t.id)}" data-task="${esc(t.id)}" tabindex="-1">
      <div class="task__main">
        <div class="task__id">${esc(t.id)} · P${t.priority} · ${esc(t.role || "Любая роль")}</div>
        <strong class="task__title">${esc(t.title)}</strong>
        <div class="hint">${esc(agent || "Исполнитель не назначен")}</div>
        ${taskState(t) === "blocked" ? `<div class="blocked">Ждёт: ${t.blocked_by.map(taskLink).join(", ")}</div>` : ""}
        ${t.progress ? `<p class="activity">${esc(t.progress)}</p>` : ""}
        ${t.result ? `<details class="result"><summary>Итог</summary><pre>${esc(t.result)}</pre></details>` : ""}
        ${t.conflicts ? `<p class="activity"><b>Конфликт интеграции:</b> ${esc(t.conflicts.split("\n").join(", "))}</p>` : ""}
        <details${expanded ? " open" : ""}>
          <summary>Условия · попытка ${t.attempt}</summary>
          ${t.brief ? `<p>${esc(t.brief)}</p>` : ""}
          <div>Репозитории: <code>${esc(repos || "все")}</code></div>
          <div>Области записи: <code>${esc(scopes || "не ограничены")}</code></div>
          ${t.depends_on.length ? `<div>Зависимости: ${t.depends_on.map(taskLink).join(", ")}</div>` : ""}
        </details>
      </div>
      ${pill(taskState(t))}
      <div class="actions">${taskActions(t)}</div>
    </article>`;
  }
  function renderTasks() {
    const expanded = new Set(Array.from($("task-list").querySelectorAll("details[open]"), el => el.closest("article").dataset.task));
    $("task-list").innerHTML = board.tasks.map(t => taskRow(t, expanded.has(t.id))).join("") || empty("Создайте задачу или запустите команду с лидом, чтобы он составил план.");
    if (!$("graph").hidden) renderGraph();
  }
  function renderGraph() {
    $("graph").innerHTML = '<p class="hint">От предпосылок к зависимой задаче. Нажмите на название, чтобы перейти к задаче.</p>' +
      board.tasks.map(t => `<div class="graph-node">
        <div>${t.depends_on.map(id => `<span class="${t.blocked_by.includes(id) ? "blocked" : "resolved"}">${taskLink(id)}</span>`).join(" + ") || "Начало"}</div>
        <span aria-hidden="true">→</span><div>${taskLink(t.id)} ${pill(taskState(t))}</div>
      </div>`).join("");
  }
  $("graph-toggle").onclick = () => {
    $("graph").hidden = !$("graph").hidden;
    $("graph-toggle").setAttribute("aria-pressed", String(!$("graph").hidden));
    if (!$("graph").hidden) renderGraph();
  };
  function renderEvents() {
    $("event-list").innerHTML = board.events.map(event => `
      <article class="event" data-kind="${esc(event.kind)}">
        <div class="event__meta">${time(event.created_at)} ${event.task_id ? " · " + taskLink(event.task_id) : ""}</div>
        ${event.kind === "ask" ? "<strong>Вопрос лиду: </strong>" : ""}${esc(event.message)}
      </article>`).join("") || empty("Здесь появятся сообщения, вопросы и изменения статусов.");
  }
  function renderWorktrees(rows) {
    $("worktree-table").innerHTML = rows.length ? `<table>
      <thead><tr><th>Репозиторий</th><th>Задача</th><th>Ветка</th><th>Статус</th><th>Путь</th></tr></thead>
      <tbody>${rows.map(w => `<tr><td>${esc(w.repo_id)}</td><td>${esc(w.task_title)}</td><td><code>${esc(w.branch)}</code></td><td>${pill(w.task_status)}</td><td><code>${esc(w.path)}</code></td></tr>`).join("")}</tbody>
      </table>` : empty("Рабочие области появятся после назначения задачи.");
  }
  function renderQueue(rows) {
    $("integration-table").innerHTML = rows.length ? `<table>
      <thead><tr><th>Задача</th><th>Статус</th><th>Попытка</th><th>Журнал</th></tr></thead>
      <tbody>${rows.map(q => `<tr><td>${esc(q.task_title)}</td><td>${pill(q.status)}</td><td>${q.attempt}</td><td>${logCell(q.log)}</td></tr>`).join("")}</tbody>
      </table>` : empty("Очередь пуста. Готовые задачи можно отправить в интеграцию с доски.");
  }

  // Coalesce bursts and serialize snapshots: an older response must not overwrite newer state.
  let refreshing = false, pending = false, timer;
  function scheduleRefresh(delay = 120) {
    if (refreshing) { pending = true; return; }
    if (timer && delay) return;
    clearTimeout(timer);
    timer = setTimeout(refresh, delay);
  }
  async function refresh() {
    timer = null;
    refreshing = true;
    try {
      const result = await api(teamPath);
      if (!teamId) renderTeams(result.teams);
      else {
        board = result;
        tasks = new Map(board.tasks.map(t => [t.id, t]));
        members = new Map(board.members.map(m => [m.id, m]));
        renderOverview();
        renderMembers();
        renderTasks();
        renderEvents();
        $("dashboard").hidden = false;
        const [trees, queue] = await Promise.all([api(teamPath + "/worktrees"), api(teamPath + "/integration")]);
        renderWorktrees(trees.worktrees);
        renderQueue(queue.queue);
      }
      $("load-error").hidden = true;
    } catch (error) {
      $("load-error").querySelector("span").textContent = "Не удалось обновить данные: " + error.message;
      $("load-error").hidden = false;
    } finally {
      $("loading").hidden = true;
      refreshing = false;
      if (pending) { pending = false; scheduleRefresh(); }
    }
  }
  function loadTools() {
    if (toolRequest) return;
    toolRequest = api("/api/sessions").then(sessions => {
      available = sessions.available.filter(tool => Object.hasOwn(toolLabels, tool));
    }).catch(error => {
      agentportSnackbar("Список инструментов недоступен: " + error.message, true);
    }).finally(() => { toolRequest = null; });
  }
  $("retry").onclick = () => { loadTools(); scheduleRefresh(0); };
  $("back-teams").hidden = !teamId;
  $("new-team-toggle").hidden = !!teamId;
  loadTools();
  // Load immediately even if the event stream is unavailable. Re-sync after reconnects.
  scheduleRefresh(0);
  const stream = new EventSource("/api/sessions/events");
  let reconnecting = false;
  stream.onopen = () => {
    $("live").textContent = "Автообновление";
    $("live").classList.add("online");
    if (reconnecting) scheduleRefresh();
    reconnecting = false;
  };
  stream.onerror = () => {
    reconnecting = true;
    $("live").textContent = "Переподключение…";
    $("live").classList.remove("online");
  };
  stream.addEventListener("orchestration", event => {
    if (!teamId || JSON.parse(event.data).team === teamId) scheduleRefresh();
  });
})();
