// agentport: переключение языка интерфейса (ru/en) без перезагрузки страницы.
// Переводятся текстовые узлы и атрибуты placeholder/title/aria-label/alt;
// исходный текст запоминается, поэтому переключение ru ↔ en обратимо.
(function () {
  "use strict";
  const LANG_KEY = "agentport:lang";
  const EN = window.AGENTPORT_I18N_EN || {};
  const ATTRS = ["placeholder", "title", "aria-label", "alt"];
  const SKIP_TAGS = new Set(["SCRIPT", "STYLE", "PRE", "CODE", "TEXTAREA", "NOSCRIPT"]);
  const SKIP_SELECTOR = "[data-no-i18n], .log-box, .transcript, .code, .ws-pane__frame";
  const TEXT_ORIG = new WeakMap();
  const TEXT_LAST = new WeakMap();
  const ATTR_STATE = new WeakMap();
  const CACHE = new Map();
  let lang = "ru";
  let observer = null;
  let scheduled = false;

  // Точные правила для строк, собранных из JS-фрагментов и переменных.
  const PATTERNS = [
    [/^Запуск (.+)…$/, "Starting $1…"],
    [/^Обновление завершено · v(.+)\. Перезагрузите страницу, чтобы открыть новую версию\.$/, "Update complete (v$1). Reload the page to open the new version."],
    [/^Обновление завершено\. Перезагрузите страницу, чтобы открыть новую версию\.$/, "Update complete. Reload the page to open the new version."],
    [/^Активные tmux-сессии: (.+)$/, "Active tmux sessions: $1"],
    [/^Бэкап: (.+)$/, "Backup: $1"],
    [/^Запущено: (\d+) из (\d+) · обновлено (.+)$/, "Running: $1 of $2 · updated $3"],
    [/^Бэкапов: (\d+) · обновлено (.+)$/, "Backups: $1 · updated $2"],
    [/^API недоступен · обновлено (.+)$/, "API unavailable · updated $1"],
    [/^(.+) из 4$/, "$1 of 4"],
    [/^Перезапуск (.+)…$/, "Restarting $1…"],
    [/^Выключение (.+)…$/, "Stopping $1…"],
    [/^Запущено: (\d+) из (\d+)$/, "Running: $1 of $2"],
    [/^Запущено: (\d+)$/, "Running: $1"],
    [/^Автосон: (.*) · сервисы: (.*)$/, "Auto-sleep: $1 · services: $2"],
    [/^(\d+(?:\.\d+)? \S+) из (\d+(?:\.\d+)? \S+) · свободно (.+)$/, "$1 of $2 · free $3"],
    [/^(\d+(?:\.\d+)? \S+) из (\d+(?:\.\d+)? \S+)$/, "$1 of $2"],
    [/^Загрузка (\d+)\/(\d+)$/, "Loading $1/$2"],
    [/^Загрузка (\d+)\/$/, "Loading $1/"],
    [/^обновлено (.+)$/, "updated $1"],
    [/^проверено (.+)$/, "checked $1"],
    [/^активность (.+)$/, "activity $1"],
    [/^Проект для (.+)$/, "Project for $1"],
    [/^Не хватает для запуска (.+)$/, "Missing to run $1"],
    [/^Новый экземпляр (.+)$/, "New instance $1"],
    [/^Завершить экземпляр (.+)$/, "Stop instance $1"],
    [/^Лимит: (\d+) экземпляров$/, "Limit: $1 instances"],
    [/^Вход выполнен через секрет (.+?) \((.+)\)$/, "Logged in with secret $1 ($2)"],
    [/^Вход выполнен через секрет (.+)$/, "Logged in with secret $1"],
    [/^Не удалось войти по секрету (.+)$/, "Could not log in with secret $1"],
    [/^Статус панели: (.+)$/, "Panel status: $1"],
    [/^Несохранённых изменений: (\d+)$/, "Unsaved changes: $1"],
    [/^Бэкап создан(: .+)?$/, "Backup created$1"],
    [/^Ошибка: (.+)$/, "Error: $1"],
    [/^Отпечаток: (.+)$/, "Fingerprint: $1"],
    [/^Загружено: (.+)$/, "Loaded: $1"],
    [/^(\d+)% занято, свободно (.+) ГБ$/, "$1% used, $2 GB free"],
    [/^(\d+) хост\(ов\)$/, "$1 host(s)"],
    [/^Ничего не найдено по запросу «(.+)»$/, "Nothing found for “$1”"],
    [/^Не удалось получить диагностику: (.+)$/, "Failed to get diagnostics: $1"],
    [/^Не удалось получить данные: (.+)$/, "Failed to get data: $1"],
    [/^Удалено образов: (\d+), освобождено (.+)$/, "Images removed: $1, freed $2"],
    [/^Удалено записей cache: (\d+), освобождено (.+)$/, "Cache entries removed: $1, freed $2"],
    [/^Бэкапов: (\d+)$/, "Backups: $1"],
    [/^Сессий: (\d+)$/, "Sessions: $1"],
    [/^Скрыто: (\d+)$/, "Hidden: $1"],
    [/^строк: (\d+) · показано: (\d+)$/, "lines: $1 · shown: $2"],
    [/^(\d+) инструмент(?:а|ов)?$/, "$1 tool(s)"],
    [/^(.+) · отправлено: (\d+) из (\d+)(.*)$/, "$1 · sent: $2 of $3$4"],
  ];

  // Безопасные отдельные слова и единицы для составных сообщений.
  const TOKENS = {
    "Б": "B", "КБ": "KB", "МБ": "MB", "ГБ": "GB", "ТБ": "TB",
    "ч": "h", "мин": "min", "дн.": "days",
    "запущен": "running", "запущено": "running", "остановлен": "stopped",
    "остановлено": "stopped", "создан": "created", "перезапуск": "restarting",
    "пауза": "paused", "удаляется": "removing", "нездоров": "unhealthy",
    "стартует": "starting", "работает": "running", "ждёт": "waiting",
    "готово": "ready", "готов": "ready", "ожидание": "idle",
    "выполняется": "running", "выключен": "disabled", "включён": "enabled",
    "активна": "active", "активен": "active", "завершена": "finished",
    "авторизован": "logged in", "не авторизован": "not logged in",
    "ошибка": "error", "ошибок": "errors", "из": "of", "до": "to",
    "хост(ов)": "host(s)",
  };

  const WORD_CHARS = "А-Яа-яЁёA-Za-z0-9_";
  function escapeRe(value) {
    return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }
  const TOKEN_RULES = Object.keys(TOKENS)
    .sort(function (a, b) { return b.length - a.length; })
    .map(function (key) {
      const re = new RegExp("(?<![" + WORD_CHARS + "])" + escapeRe(key) +
        "(?![" + WORD_CHARS + "])", "gu");
      return [re, TOKENS[key]];
    });

  // Многословные фрагменты, которые часто склеиваются с числами/именами.
  const FRAGMENTS = Object.keys(EN).filter(function (key) {
    return key.length >= 5 && /[\s:·…()/]/.test(key);
  }).sort(function (a, b) { return b.length - a.length; }).map(function (key) {
    return [key, EN[key]];
  });

  function getLang() {
    try {
      const saved = localStorage.getItem(LANG_KEY);
      if (saved === "en" || saved === "ru") return saved;
    } catch (e) { /* localStorage недоступен */ }
    try {
      const languages = navigator.languages && navigator.languages.length
        ? navigator.languages : [navigator.language || ""];
      return /^en(?:-|$)/i.test(String(languages[0] || "")) ? "en" : "ru";
    } catch (e) {
      return "ru";
    }
  }

  function translateCore(core) {
    if (CACHE.has(core)) return CACHE.get(core);
    let out = EN[core];
    if (out == null) {
      for (const rule of PATTERNS) {
        if (rule[0].test(core)) {
          out = core.replace(rule[0], rule[1]);
          break;
        }
      }
    }
    if (out == null) {
      out = core;
      for (const pair of FRAGMENTS) {
        if (out.includes(pair[0])) out = out.split(pair[0]).join(pair[1]);
      }
    }
    for (const rule of TOKEN_RULES) {
      out = out.replace(rule[0], rule[1]);
    }
    CACHE.set(core, out);
    return out;
  }

  function translateValue(value) {
    if (!value || lang !== "en") return value;
    const match = value.match(/^(\s*)([\s\S]*?)(\s*)$/);
    if (!match) return value;
    const core = match[2].replace(/\s+/g, " ").trim();
    if (!core) return value;
    return match[1] + translateCore(core) + match[3];
  }

  function skipped(el) {
    if (!el) return true;
    if (SKIP_TAGS.has(el.tagName)) return true;
    return !!(el.closest && el.closest(SKIP_SELECTOR));
  }

  function processText(node) {
    if (!node.parentElement || skipped(node.parentElement)) return;
    const current = node.nodeValue;
    if (!current || !current.trim()) return;
    let orig = TEXT_ORIG.get(node);
    if (orig === undefined || current !== TEXT_LAST.get(node)) {
      orig = current;
      TEXT_ORIG.set(node, orig);
    }
    const next = lang === "en" ? translateValue(orig) : orig;
    if (current !== next) node.nodeValue = next;
    TEXT_LAST.set(node, next);
  }

  function processAttrs(el) {
    if (!el || !el.getAttribute) return;
    if (el.closest && el.closest("[data-no-i18n]")) return;
    let state = ATTR_STATE.get(el);
    if (!state) {
      state = {};
      ATTR_STATE.set(el, state);
    }
    for (const attr of ATTRS) {
      const current = el.getAttribute(attr);
      if (!current) continue;
      const old = state[attr];
      let orig = old && old.orig;
      if (orig === undefined || current !== old.last) orig = current;
      const next = lang === "en" ? translateValue(orig) : orig;
      if (current !== next) el.setAttribute(attr, next);
      state[attr] = {orig: orig, last: next};
    }
  }

  function apply(root) {
    root = root || document.documentElement || document.body;
    if (!root) return;
    if (root.nodeType === 3) {
      processText(root);
      return;
    }
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    for (const node of nodes) processText(node);
    if (root.querySelectorAll) {
      root.querySelectorAll(ATTRS.map(function (a) { return "[" + a + "]"; }).join(","))
        .forEach(processAttrs);
    }
  }

  function scheduleApply() {
    if (scheduled) return;
    scheduled = true;
    const run = function () {
      scheduled = false;
      apply(document.documentElement || document.body);
    };
    if (window.requestAnimationFrame) window.requestAnimationFrame(run);
    else setTimeout(run, 0);
  }

  function syncSelects() {
    document.querySelectorAll("[data-lang-select]").forEach(function (el) {
      el.value = lang;
    });
  }

  function bindSelects() {
    document.querySelectorAll("[data-lang-select]").forEach(function (el) {
      el.value = lang;
      if (el.dataset.agentportLangBound) return;
      el.dataset.agentportLangBound = "1";
      el.addEventListener("change", function () { setLang(el.value); });
    });
  }

  function setLang(value) {
    const next = value === "en" ? "en" : "ru";
    if (next === lang) {
      syncSelects();
      return;
    }
    lang = next;
    try { localStorage.setItem(LANG_KEY, lang); } catch (e) { /* ignore */ }
    document.documentElement.lang = lang;
    apply(document.documentElement || document.body);
    syncSelects();
    window.dispatchEvent(new CustomEvent("agentport:languagechange", {detail: {lang: lang}}));
  }

  function init() {
    lang = getLang();
    document.documentElement.lang = lang;
    bindSelects();
    apply(document.documentElement || document.body);
    window.addEventListener("storage", function (event) {
      if (event.key !== LANG_KEY && event.key !== null) return;
      const next = getLang();
      if (next === lang) return;
      lang = next;
      document.documentElement.lang = lang;
      apply(document.documentElement || document.body);
      syncSelects();
      window.dispatchEvent(new CustomEvent("agentport:languagechange", {detail: {lang: lang}}));
    });
    observer = new MutationObserver(function (mutations) {
      for (const mutation of mutations) {
        const target = mutation.target;
        const el = target.nodeType === 1 ? target : target.parentElement;
        if (!el || el.closest(SKIP_SELECTOR)) continue;
        scheduleApply();
        return;
      }
    });
    observer.observe(document.documentElement, {
      childList: true,
      subtree: true,
      characterData: true,
      attributes: true,
      attributeFilter: ATTRS,
    });
  }

  window.agentportLang = {
    get: getLang,
    set: setLang,
  };
  window.agentportT = function (value) {
    return lang === "en" ? translateValue(String(value)) : String(value);
  };
  window.agentportApplyLanguage = function () {
    apply(document.documentElement || document.body);
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
