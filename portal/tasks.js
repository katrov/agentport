(function () {
  "use strict";
  const $ = id => document.getElementById(id);
  const params = new URLSearchParams(location.search);
  const statuses = {
    queued: "В очереди", claimed: "Назначена", working: "В работе", done: "Готова",
    integrating: "Интеграция", integrated: "Интегрирована", conflict: "Конфликт",
    failed: "Ошибка", cancelled: "Отменена",
  };
  const lanes = [
    ["Очередь", ["queued"]], ["В работе", ["claimed", "working"]],
    ["Готово и интеграция", ["done", "integrating", "integrated"]],
    ["Ошибки и отмены", ["failed", "conflict", "cancelled"]],
  ];
  const toolNames = {
    claude: "Claude Code", codex: "Codex", qwen: "Qwen Code", dsh: "DeepSeek Harness",
    "cursor-agent": "Cursor Agent", kimi: "Kimi Code", devin: "Devin CLI", agy: "Antigravity CLI",
    glm: "GLM", gigachat: "GigaChat", opencode: "OpenCode", omp: "oh-my-pi", hermes: "Hermes",
  };
  const dates = new Intl.DateTimeFormat("ru-RU", { dateStyle: "medium", timeStyle: "short" });
  const when = ts => ts ? dates.format(ts * 1000) : "—";
  const esc = value => String(value ?? "").replace(/[&<>"]/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;",
  })[c]);
  const taskUrl = id => "/api/tasks/" + encodeURIComponent(id);
  const csv = id => $(id).value.split(",").map(item => item.trim()).filter(Boolean);
  const blocked = task => task.status === "queued" && task.blocked_by.length > 0;
  const teamName = id => teams.get(id)?.slug || id;
  const toolName = tool => toolNames[tool] || tool;
  let tasks = new Map(), teams = new Map();
  let selected = null, statusFilter = "", board = false;
  let detailRequest = 0, returnPosition = 0;
  let loaded = false, refreshing = false, pendingRefresh = false, draftStarted = false;

  async function api(path, body) {
    const response = await agentportApi(path, body ? {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Agentport": "1" },
      body: JSON.stringify(body),
    } : { cache: "no-store" }, { silent: true });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new Error(data.error || data.message || `Ошибка API: HTTP ${response.status}`);
    }
    return response.json();
  }
  function showError(error) {
    agentportSnackbar(error.message, true);
  }
  function navigate(command) {
    api("/api/agent/ui", command).catch(showError);
  }
  $("teams").onclick = () => navigate({ action: "page", path: "/team.html" });
  $("open-team").onclick = () => navigate({ action: "page", path: "/team.html?team=" + encodeURIComponent(selected.team_id) });
  $("open-session").onclick = () => navigate({ action: "open", tool: selected.tool, session: selected.owner_session });

  function badge(task) {
    const state = blocked(task) ? "blocked" : task.status;
    return `<span class="pill" data-state="${esc(state)}">${blocked(task) ? "Заблокирована" : esc(statuses[state])}</span>`;
  }
  function meta(task) {
    return `<span class="task-card__meta"><code>${esc(task.id)}</code>
      <span class="priority" data-priority="${task.priority}">P${task.priority}</span>
      <span>${esc(teamName(task.team_id))}</span></span>`;
  }
  function card(task) {
    const note = task.result || task.progress || task.brief;
    const deps = blocked(task) ? `Ожидает: ${task.blocked_by.length}` : `Зависимости: ${task.depends_on.length}`;
    return `<button type="button" class="task-card" data-task="${esc(task.id)}">
      <span class="task-card__main">${meta(task)}
        <strong class="task-card__title">${esc(task.title)}</strong>
        ${note ? `<span class="task-card__summary">${esc(note.slice(0, 180))}</span>` : ""}
      </span>
      <span class="task-card__owner">
        <span>${esc(task.owner_session || "Не назначена")}${task.role ? " · " + esc(task.role) : ""}</span>
        <span class="small">Попытка: ${task.attempt}${task.depends_on.length ? " · " + deps : ""}</span>
      </span>
      <span class="task-card__status">${badge(task)}<time>${when(task.updated_at)}</time></span>
    </button>`;
  }
  function renderResults() {
    if (!loaded || selected) return;
    const team = $("team-filter").value;
    const query = $("search").value.trim().toLowerCase();
    const matches = [];
    for (const task of tasks.values()) {
      if (team && team !== task.team_id) continue;
      if (statusFilter === "blocked" ? !blocked(task) : statusFilter && task.status !== statusFilter) continue;
      if (query && ![task.id, task.title, task.brief, task.role, task.owner_session, task.member_id,
        task.tool, task.model, task.repos, teamName(task.team_id)].some(v => v && v.toLowerCase().includes(query))) continue;
      matches.push(task);
    }
    $("summary-count").textContent = `Показано: ${matches.length} из ${tasks.size}`;
    $("empty").hidden = matches.length > 0;
    if (!matches.length) {
      $("empty").textContent = !teams.size ? "Сначала создайте команду в разделе «Команды»." :
        tasks.size ? "Ничего не найдено. Измените запрос или фильтры." : "Задач пока нет. Создайте первую задачу.";
    }
    const results = $("results");
    const focus = document.activeElement.dataset.task;
    results.classList.toggle("board", board);
    results.innerHTML = board && matches.length ? lanes.map(([title, states]) => {
      const rows = matches.filter(task => states.includes(task.status));
      return `<section class="lane"><h2 class="section-head">${title}<span>${rows.length}</span></h2>
        ${rows.length ? rows.map(card).join("") : '<div class="empty">Нет задач</div>'}</section>`;
    }).join("") : matches.map(card).join("");
    if (focus) results.querySelector(`[data-task="${CSS.escape(focus)}"]`)?.focus({ preventScroll: true });
  }
  for (const [value, label] of Object.entries({ "": "Все", ...statuses, blocked: "Заблокированы" })) {
    const button = document.createElement("button");
    button.className = "filter";
    button.dataset.status = value;
    button.textContent = label;
    button.setAttribute("aria-pressed", value === statusFilter);
    button.onclick = () => {
      statusFilter = value;
      for (const filter of $("filters").children) filter.setAttribute("aria-pressed", button === filter);
      renderResults();
    };
    $("filters").append(button);
  }
  $("search").oninput = renderResults;
  $("team-filter").onchange = renderResults;
  for (const id of ["view-list", "view-board"]) {
    $(id).onclick = () => {
      board = id === "view-board";
      $("view-list").setAttribute("aria-pressed", !board);
      $("view-board").setAttribute("aria-pressed", board);
      renderResults();
    };
  }

  // Keep the original controls alive while live updates arrive, including checked dependencies.
  function syncTeams(rows) {
    const changed = !loaded || rows.length !== teams.size || rows.some(t => teams.get(t.id)?.slug !== t.slug);
    if (!changed) return;
    teams = new Map(rows.map(t => [t.id, t]));
    for (const id of ["team-filter", "f-team"]) {
      const select = $(id);
      const value = loaded ? select.value : params.get("team");
      select.replaceChildren();
      if (id === "team-filter") select.add(new Option("Все команды", ""));
      for (const team of rows) select.add(new Option(team.slug, team.id));
      if (teams.has(value)) select.value = value;
    }
    $("new-toggle").disabled = !teams.size;
  }
  function syncDependencies() {
    if ($("new-form").hidden) return;
    const box = $("f-deps");
    const existing = new Map(Array.from(box.querySelectorAll("input"), input => [input.value, input.parentElement]));
    let count = 0;
    for (const task of tasks.values()) {
      if (task.team_id !== $("f-team").value) continue;
      const caption = `${task.id} · ${task.title} · ${statuses[task.status]}`;
      let label = existing.get(task.id);
      if (!label) {
        if (!count && !existing.size) box.replaceChildren();
        label = document.createElement("label");
        const check = document.createElement("input");
        check.type = "checkbox";
        check.value = task.id;
        label.append(check, document.createElement("span"));
        box.append(label);
      }
      if (label.lastChild.textContent !== caption) label.lastChild.textContent = caption;
      existing.delete(task.id);
      count++;
    }
    for (const label of existing.values()) label.remove();
    if (!count) box.textContent = "В этой команде пока нет задач.";
  }
  function showCreate(open) {
    $("new-form").hidden = !open;
    $("new-toggle").setAttribute("aria-expanded", open);
    if (open) {
      if (!draftStarted) {
        const team = selected?.team_id || $("team-filter").value;
        if (team) $("f-team").value = team;
        draftStarted = true;
      }
      syncDependencies();
      $("f-title").focus();
    }
  }
  $("new-toggle").onclick = () => showCreate($("new-form").hidden);
  $("new-cancel").onclick = () => showCreate(false);
  $("f-team").onchange = syncDependencies;
  $("new-form").onsubmit = async event => {
    event.preventDefault();
    const button = $("create-submit");
    if (button.disabled) return;
    button.disabled = true;
    try {
      const { task } = await api("/api/tasks", {
        team_id: $("f-team").value, title: $("f-title").value.trim(), brief: $("f-brief").value.trim(),
        repos: csv("f-repos"), write_scopes: csv("f-scopes"), role: $("f-role").value.trim(),
        priority: Number($("f-priority").value),
        depends_on: Array.from($("f-deps").querySelectorAll(":checked"), input => input.value),
      });
      showCreate(false);
      draftStarted = false;
      $("new-form").reset();
      $("f-priority").value = "2";
      $("f-team").value = task.team_id;
      openDetail(task);
      refresh(false);
      agentportSnackbar("Задача создана");
    } catch (error) { showError(error); }
    finally { button.disabled = !teams.size; }
  };

  function section(title, content) {
    return `<section><h3>${title}</h3>${content}</section>`;
  }
  function facts(rows) {
    return "<dl>" + rows.map(([label, value]) => `<dt>${esc(label)}</dt><dd>${esc(value || "—")}</dd>`).join("") + "</dl>";
  }
  function renderDetail({ task, events, worktrees }) {
    const previous = selected;
    selected = task;
    const dependencies = task.depends_on.map(id => {
      const dep = tasks.get(id);
      const waiting = task.blocked_by.includes(id);
      return `<button type="button" class="dependency" data-task="${esc(id)}">
        <span class="${waiting ? "warning" : ""}">${waiting ? "Ожидает" : "Выполнена"}</span> · ${esc(id)}
        ${dep ? " · " + esc(dep.title) + " · " + esc(statuses[dep.status]) : ""}</button>`;
    }).join("");
    const commits = Object.entries(JSON.parse(task.result_commits || "{}"));
    const workspace = worktrees.map(w => `<div class="entry"><strong>${esc(w.repo_id)}</strong>
      <code>${esc(w.branch)}</code><code>${esc(w.path)}</code>${w.base_sha ? `<code>База: ${esc(w.base_sha)}</code>` : ""}</div>`).join("");
    const timeline = events.map(e => `<div class="entry"><time>${when(e.created_at)}</time>
      <code>${esc(e.kind)}</code><p>${esc(e.message)}</p></div>`).join("");
    $("detail").innerHTML = `
      <div class="description">
        <div class="section-head">${meta(task)}${badge(task)}</div>
        <h2>${esc(task.title)}</h2><p>${esc(task.brief || "Описание не задано.")}</p>
        ${blocked(task) ? `<p class="warning">Назначение недоступно. Осталось зависимостей: ${task.blocked_by.length}.</p>` : ""}
        ${facts([["Исполнитель", task.owner_session || "Не назначен"], ["Участник", task.member_id],
          ["Роль", task.role || "Любая"], ["Инструмент", toolName(task.tool)],
          ["Модель", task.model || (task.tool && "По умолчанию")], ["Попытка", String(task.attempt)],
          ["Review", task.review_status === "pending" ? "Ожидает одобрения" : task.review_status === "rejected" ? "Отклонён" : "Одобрен"]])}
      </div>
      ${section("Ход работы", `<p>${esc(task.progress || "Сообщений пока нет.")}</p>`)}
      ${section("Результат", `<p>${esc(task.result || "Итог не указан.")}</p>` + (commits.length ? facts(commits) : ""))}
      ${section("Зависимости", dependencies || "Нет зависимостей.")}
      ${section("Области работы", facts([["Репозитории", JSON.parse(task.repos).join("\n") || "Все"],
        ["Запись", JSON.parse(task.write_scopes).join("\n") || "Все файлы выбранных репозиториев"]]))}
      ${section("Рабочие деревья (worktree)", workspace || "Рабочих деревьев пока нет.")}
      ${section("Даты", facts([["Создана", when(task.created_at)], ["Изменена", when(task.updated_at)], ["Завершена", when(task.finished_at)]]))}
      ${section("События", timeline || "Событий пока нет.")}`;
    $("open-session").hidden = !task.owner_session || !task.tool;
    $("open-team").hidden = false;
    $("detail-side").hidden = false;
    const assignable = task.status === "queued" && !blocked(task);
    if (assignable && ($("assign-form").hidden || previous.attempt !== task.attempt)) loadTools(task);
    $("assign-form").hidden = !assignable;
    $("working-form").hidden = task.status !== "working";
    if (previous.attempt !== task.attempt) $("worker-message").value = "";
    const allowed = {
      cancel: ["queued", "claimed", "working"], reopen: ["done", "failed", "conflict", "cancelled"], enqueue: ["done"],
      "review-approve": ["done"], "review-reject": ["done"],
    };
    const reviewPending = task.review_status === "pending";
    for (const button of $("task-actions").children) {
      const action = button.dataset.action;
      const reviewRequired = teams.get(task.team_id)?.require_review;
      button.hidden = !allowed[action].includes(task.status) ||
        (action === "enqueue" && reviewRequired && task.review_status !== "approved") ||
        ((action === "review-approve" || action === "review-reject") && !reviewPending);
    }
    $("action-hint").textContent = blocked(task) ? "Сначала завершите зависимости." : ({
      claimed: "Исполнитель запускается.", integrating: "Задача в очереди интеграции.", integrated: "Изменения интегрированы.",
      queued: "Назначьте исполнителя вручную или дождитесь назначения командой.",
    })[task.status] || "";
    $("action-hint").hidden = !$("action-hint").textContent;
  }
  async function loadDetail(id) {
    const request = ++detailRequest;
    try {
      const data = await api(taskUrl(id));
      if (request === detailRequest) renderDetail(data);
    } catch (error) {
      if (request !== detailRequest) return;
      showError(error);
      if ($("detail-side").hidden) $("detail").textContent = "Не удалось загрузить задачу. Вернитесь к списку и обновите данные.";
    }
  }
  function openDetail(task) {
    if (!selected) returnPosition = window.scrollY;
    selected = task;
    $("overview").hidden = true;
    $("detail-shell").hidden = false;
    $("detail-side").hidden = $("assign-form").hidden = true;
    $("open-team").hidden = $("open-session").hidden = true;
    $("worker-message").value = $("assign-session").value = "";
    $("detail").textContent = "Загрузка задачи…";
    $("back").focus({ preventScroll: true });
    $("detail-shell").scrollIntoView({ block: "start" });
    loadDetail(task.id);
  }
  $("back").onclick = () => {
    const id = selected.id;
    selected = null;
    detailRequest++;
    $("detail-shell").hidden = true;
    $("overview").hidden = false;
    renderResults();
    $("results").querySelector(`[data-task="${CSS.escape(id)}"]`)?.focus({ preventScroll: true });
    window.scrollTo(0, returnPosition);
  };
  for (const container of [$("results"), $("detail")]) {
    container.onclick = event => {
      const button = event.target.closest("[data-task]");
      if (button) openDetail(tasks.get(button.dataset.task) || { id: button.dataset.task });
    };
  }

  async function loadTools(task) {
    modelRequest++;
    const select = $("assign-tool");
    select.disabled = true;
    select.replaceChildren(new Option("Загрузка…", ""));
    $("assign-submit").disabled = true;
    $("assign-model").replaceChildren(new Option("По умолчанию", ""));
    $("model-hint").textContent = "";
    try {
      const { available } = await api("/api/sessions");
      if (selected?.id !== task.id || selected.attempt !== task.attempt) return;
      const tools = available.filter(name => name !== "shell");
      select.replaceChildren(new Option(tools.length ? "Выберите инструмент" : "Нет доступных инструментов", ""));
      for (const tool of tools) select.add(new Option(toolName(tool), tool));
      select.disabled = !tools.length;
      if (tools.includes(task.tool)) {
        select.value = task.tool;
        loadModels(task.model);
      }
    } catch (error) {
      showError(error);
      select.replaceChildren(new Option("Не удалось загрузить инструменты", ""));
    }
  }
  let modelRequest = 0;
  async function loadModels(chosen) {
    const request = ++modelRequest;
    const tool = $("assign-tool").value;
    const select = $("assign-model");
    select.replaceChildren(new Option("По умолчанию", ""));
    select.disabled = true;
    $("assign-submit").disabled = !tool || !!chosen;
    $("model-hint").textContent = tool ? "Загрузка моделей…" : "";
    if (!tool) return;
    try {
      const { models, error } = await api("/api/models?tool=" + encodeURIComponent(tool));
      if (request !== modelRequest) return;
      select.replaceChildren(...models.map(m => new Option(m.label, m.id)));
      if (chosen && models.some(m => m.id === chosen)) select.value = chosen;
      select.disabled = false;
      $("model-hint").textContent = error ? "Каталог недоступен. Можно использовать модель по умолчанию." : "";
    } catch (error) {
      if (request === modelRequest) $("model-hint").textContent = "Не удалось загрузить модели. Будет использована модель по умолчанию.";
    } finally {
      if (request === modelRequest) $("assign-submit").disabled = false;
    }
  }
  $("assign-tool").onchange = () => loadModels("");
  let changing = false;
  async function change(action, body, message) {
    if (changing) return;
    const task = selected;
    const confirmations = {
      cancel: ["Отменить задачу? Исполнитель будет остановлен. Файлы сохранятся.", "Отменить задачу"],
      reopen: ["Вернуть задачу в очередь? Предыдущий исполнитель будет остановлен. Файлы сохранятся.", "Переоткрыть"],
      complete: [body.status === "done" ? "Завершить задачу?" : "Завершить задачу с ошибкой?", "Подтвердить"],
    };
    const confirm = confirmations[action];
    if (confirm && !await agentportConfirm(confirm[0], { confirmLabel: confirm[1], danger: action === "cancel" || body.status === "failed" })) return;
    if (selected?.id !== task.id || selected.attempt !== task.attempt || selected.status !== task.status) {
      agentportSnackbar("Состояние задачи изменилось. Проверьте карточку.", true);
      return;
    }
    changing = true;
    $("detail-side").inert = true;
    try {
      await api(`${taskUrl(task.id)}/${action}`, { ...body, attempt: task.attempt });
      if (selected?.id === task.id && selected.attempt === task.attempt) $("worker-message").value = "";
      agentportSnackbar(message);
    } catch (error) { showError(error); }
    finally {
      if (selected?.id === task.id) await loadDetail(task.id);
      changing = false;
      $("detail-side").inert = false;
      refresh(false);
    }
  }
  $("assign-form").onsubmit = event => {
    event.preventDefault();
    change("assign", { tool: $("assign-tool").value, model: $("assign-model").value,
      session: $("assign-session").value.trim() }, "Исполнитель назначен");
  };
  $("working-form").onsubmit = event => {
    event.preventDefault();
    const action = event.submitter.value;
    const message = $("worker-message").value.trim();
    if (action === "done" || action === "failed") {
      change("complete", { status: action, summary: message }, "Задача завершена");
    } else if (message) {
      change(action, { message }, action === "ask" ? "Вопрос отправлен лиду" : "Ход работы обновлён");
    } else {
      $("worker-message").focus();
      agentportSnackbar("Введите сообщение.", true);
    }
  };
  for (const button of $("task-actions").children) {
    button.onclick = () => {
      const action = button.dataset.action;
      if (action === "review-approve" || action === "review-reject") {
        return change("review", {decision: action === "review-approve" ? "approved" : "rejected"},
          action === "review-approve" ? "Review одобрен" : "Review отклонён");
      }
      change(action, {}, "Задача обновлена");
    };
  }

  async function refresh(includeDetail = true) {
    if (refreshing) { pendingRefresh = true; return; }
    refreshing = true;
    try {
      const [teamData, taskData] = await Promise.all([api("/api/teams"), api("/api/tasks")]);
      const initial = !loaded;
      syncTeams(teamData.teams);
      tasks = new Map(taskData.tasks.map(task => [task.id, task]));
      loaded = true;
      syncDependencies();
      renderResults();
      if (initial && tasks.has(params.get("task"))) openDetail(tasks.get(params.get("task")));
      else if (selected && includeDetail && !changing) await loadDetail(selected.id);
    } catch (error) {
      if (!loaded) $("summary-count").textContent = "Не удалось загрузить задачи. Нажмите «Обновить».";
      showError(error);
    } finally {
      refreshing = false;
      if (pendingRefresh) { pendingRefresh = false; refresh(); }
    }
  }
  $("refresh").onclick = () => refresh();
  if (window.EventSource) {
    const stream = new EventSource("/api/sessions/events");
    let timer;
    stream.addEventListener("orchestration", () => {
      if (!timer) timer = setTimeout(() => { timer = null; refresh(); }, 180);
    });
    stream.onopen = () => {
      $("live-state").textContent = "Обновляется автоматически";
      $("live-state").classList.add("connected");
      if (loaded) refresh();
    };
    stream.onerror = () => {
      $("live-state").textContent = "Восстанавливаем связь…";
      $("live-state").classList.remove("connected");
    };
  } else {
    $("live-state").textContent = "Обновление каждые 10 с";
    setInterval(refresh, 10000);
  }
  refresh();
})();
