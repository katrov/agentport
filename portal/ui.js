// agentport: общий клиент API и снекбар ошибок для всех страниц портала.
(function () {
  "use strict";

  function snackbar(message, isError) {
    let el = document.getElementById("agentport-snackbar");
    if (!el) {
      el = document.createElement("div");
      el.id = "agentport-snackbar";
      el.setAttribute("role", "alert");
      el.setAttribute("aria-live", "assertive");
      el.style.cssText = [
        "position:fixed", "left:50%", "bottom:26px", "transform:translateX(-50%)",
        "max-width:min(640px, calc(100vw - 32px))", "padding:10px 14px",
        "border:3px solid #17171b", "border-radius:4px", "background:#2b2b31",
        "color:#f6f7f9", "z-index:1000", "box-shadow:4px 4px 0 rgba(0,0,0,.35)",
        "font:14px/1.45 ui-sans-serif,system-ui,-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif",
        "overflow-wrap:anywhere", "pointer-events:none"
      ].join(";");
      document.body.appendChild(el);
    }
    el.textContent = message || "Ошибка";
    el.style.borderColor = isError ? "#8a3a3a" : "#17171b";
    el.style.color = isError ? "#ffb3b3" : "#f6f7f9";
    el.hidden = false;
    clearTimeout(snackbar._t);
    snackbar._t = setTimeout(function () { el.hidden = true; }, 5000);
  }
  window.agentportSnackbar = snackbar;

  // Модальное подтверждение вместо нативного window.confirm.
  // resolve(true) при подтверждении, resolve(false) при отмене/Esc/клике по фону.
  window.agentportConfirm = function (message, opts) {
    opts = opts || {};
    return new Promise(function (resolve) {
      const existing = document.getElementById("agentport-confirm");
      if (existing) existing.remove();
      const previousFocus = document.activeElement;
      const overlay = document.createElement("div");
      overlay.id = "agentport-confirm";
      overlay.className = "agentport-confirm";
      overlay.setAttribute("role", "alertdialog");
      overlay.setAttribute("aria-modal", "true");
      overlay.setAttribute("aria-label", "Подтверждение действия");
      const box = document.createElement("div");
      box.className = "agentport-confirm__box";
      const text = document.createElement("p");
      text.id = "agentport-confirm-text";
      text.className = "agentport-confirm__text";
      text.textContent = message;
      overlay.setAttribute("aria-describedby", text.id);
      const row = document.createElement("div");
      row.className = "agentport-confirm__actions";
      const cancel = document.createElement("button");
      cancel.type = "button";
      cancel.className = "agentport-confirm__btn";
      cancel.textContent = opts.cancelLabel || "Отмена";
      const ok = document.createElement("button");
      ok.type = "button";
      ok.className = "agentport-confirm__btn agentport-confirm__btn--" +
        (opts.danger ? "danger" : "accent");
      ok.textContent = opts.confirmLabel || "Подтвердить";
      row.append(cancel, ok);
      box.append(text, row);
      overlay.appendChild(box);
      document.body.appendChild(overlay);
      function done(value) {
        document.removeEventListener("keydown", onKey);
        overlay.remove();
        if (previousFocus && typeof previousFocus.focus === "function" &&
            document.contains(previousFocus)) {
          previousFocus.focus();
        }
        resolve(value);
      }
      function onKey(event) {
        if (event.key === "Escape") { event.preventDefault(); done(false); }
        else if (event.key === "Enter") { event.preventDefault(); done(true); }
        else if (event.key === "Tab") {
          const first = cancel;
          const last = ok;
          if (event.shiftKey && document.activeElement === first) {
            event.preventDefault();
            last.focus();
          } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first.focus();
          }
        }
      }
      cancel.addEventListener("click", () => done(false));
      ok.addEventListener("click", () => done(true));
      overlay.addEventListener("click", (event) => {
        if (event.target === overlay) done(false);
      });
      document.addEventListener("keydown", onKey);
      ok.focus();
    });
  };

  // fetch-обёртка: показывает снекбар при сетевой ошибке или ответе 4xx/5xx.
  // silent: true отключает снекбар для фонового polling.
  window.agentportApi = async function (input, init, opts) {
    opts = opts || {};
    let res;
    try {
      res = await fetch(input, init);
    } catch (err) {
      if (!opts.silent) {
        const aborted = err && err.name === "AbortError";
        snackbar(aborted ? "Превышено время ожидания" : "API недоступен — проверь соединение с сервером", true);
      }
      throw err;
    }
    if (!res.ok) {
      let message = "";
      try {
        const data = await res.clone().json();
        message = data.error || data.reason || data.message || (data.status === "error" ? "Ошибка API" : "");
      } catch (e) { /* ответ не JSON */ }
      if (!message) message = "Ошибка API: HTTP " + res.status;
      if (!opts.silent) snackbar(message, true);
    }
    return res;
  };

  // Быстрый переход по разделам портала (Ctrl+K / Cmd+K).
  window.agentportCommandPalette = (function () {
    const PAGES = [
      ["Портал", "/"], ["Проекты", "/projects.html"], ["Управление", "/controls.html"],
      ["Сервисы", "/services.html"], ["Статус", "/status.html"],
      ["Диагностика", "/diagnostics.html"], ["Docker и диск", "/docker.html"],
      ["Бэкапы", "/backups.html"], ["Обновление", "/update.html"],
      ["Логи", "/logs.html"], ["Сессии", "/sessions.html"],
      ["Быстрые операции", "/ops.html"], ["Сеть и сертификаты", "/network.html"],
      ["Уведомления", "/notifications.html"], ["Переменные", "/env.html"],
      ["Настройки интерфейса", "/interface.html"], ["2FA", "/2fa.html"],
      ["Git · SSH", "/git.html"], ["Буфер обмена", "/clipboard.html"],
      ["Рабочий стол", "/?app=desktop"], ["Браузер", "/?app=browser"],
      ["VS Code", "/?app=code"], ["Файлы", "/?app=files"],
      ["DeepSeek Harness", "/?app=dsh"]
    ];
    let overlay = null;
    let input = null;
    let list = null;
    let empty = null;
    let previousFocus = null;
    let activeIndex = 0;
    let visible = [];

    function close() {
      if (!overlay || overlay.hidden) return;
      overlay.hidden = true;
      document.removeEventListener("keydown", onKey);
      if (previousFocus && typeof previousFocus.focus === "function" &&
          document.contains(previousFocus)) {
        previousFocus.focus();
      }
    }

    function choose(item) {
      if (!item) return;
      close();
      window.location.href = item[1];
    }

    function renderItems() {
      if (!list || !input) return;
      const query = input.value.trim().toLowerCase();
      visible = PAGES.filter(function (item) {
        return !query || (item[0] + " " + item[1]).toLowerCase().includes(query);
      });
      if (activeIndex >= visible.length) activeIndex = Math.max(0, visible.length - 1);
      list.replaceChildren();
      visible.forEach(function (item, index) {
        const link = document.createElement("a");
        link.className = "agentport-palette__item" + (index === activeIndex ? " is-active" : "");
        link.href = item[1];
        link.setAttribute("role", "option");
        link.setAttribute("aria-selected", index === activeIndex ? "true" : "false");
        const label = document.createElement("span");
        label.textContent = item[0];
        const href = document.createElement("span");
        href.className = "agentport-palette__hint";
        href.textContent = item[1];
        link.append(label, href);
        link.addEventListener("click", function () { close(); });
        list.appendChild(link);
      });
      empty.hidden = visible.length > 0;
      if (list.children[activeIndex]) {
        list.children[activeIndex].scrollIntoView({block: "nearest"});
      }
    }

    function onKey(event) {
      if (event.key === "Escape") {
        event.preventDefault();
        close();
      } else if (event.key === "ArrowDown") {
        event.preventDefault();
        activeIndex = Math.min(visible.length - 1, activeIndex + 1);
        renderItems();
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        activeIndex = Math.max(0, activeIndex - 1);
        renderItems();
      } else if (event.key === "Enter") {
        event.preventDefault();
        choose(visible[activeIndex]);
      } else if (event.key === "Tab") {
        event.preventDefault();
      }
    }

    function open() {
      if (document.getElementById("agentport-confirm")) return;
      if (!overlay) {
        overlay = document.createElement("div");
        overlay.id = "agentport-palette";
        overlay.className = "agentport-palette";
        overlay.hidden = true;
        overlay.setAttribute("role", "dialog");
        overlay.setAttribute("aria-modal", "true");
        overlay.setAttribute("aria-label", "Быстрый переход");
        const box = document.createElement("div");
        box.className = "agentport-palette__box";
        input = document.createElement("input");
        input.id = "agentport-palette-input";
        input.type = "search";
        input.className = "agentport-palette__input";
        input.placeholder = "Перейти к разделу…";
        input.autocomplete = "off";
        input.setAttribute("aria-label", "Поиск раздела");
        input.setAttribute("aria-controls", "agentport-palette-list");
        input.setAttribute("role", "combobox");
        input.setAttribute("aria-expanded", "true");
        list = document.createElement("div");
        list.id = "agentport-palette-list";
        list.className = "agentport-palette__list";
        list.setAttribute("role", "listbox");
        empty = document.createElement("div");
        empty.className = "agentport-palette__empty";
        empty.textContent = "Ничего не найдено";
        empty.hidden = true;
        box.append(input, list, empty);
        overlay.appendChild(box);
        overlay.addEventListener("click", function (event) {
          if (event.target === overlay) close();
        });
        input.addEventListener("input", function () {
          activeIndex = 0;
          renderItems();
        });
        document.body.appendChild(overlay);
      }
      previousFocus = document.activeElement;
      overlay.hidden = false;
      activeIndex = 0;
      input.value = "";
      renderItems();
      document.addEventListener("keydown", onKey);
      input.focus();
    }

    function toggle() {
      if (overlay && !overlay.hidden) close();
      else open();
    }

    return {open: open, close: close, toggle: toggle};
  })();

  document.addEventListener("keydown", function (event) {
    const key = (event.key || "").toLowerCase();
    if ((event.ctrlKey || event.metaKey) && !event.altKey && key === "k") {
      event.preventDefault();
      window.agentportCommandPalette.toggle();
    }
  });

  document.addEventListener("keydown", function (event) {
    if (event.key !== "Escape") return;
    const palette = document.getElementById("agentport-palette");
    if (document.getElementById("agentport-confirm") || (palette && !palette.hidden)) return;
    const modal = Array.from(document.querySelectorAll(".ws-modal")).find(function (el) {
      return !el.hidden;
    });
    if (modal) modal.hidden = true;
  });

  // Назад: возвращает на предыдущую страницу, если она того же портала;
  // при прямом открытии/новой вкладке — на fallback (по умолчанию «Управление»).
  window.agentportBack = function (fallback) {
    fallback = fallback || "/controls.html";
    let sameOrigin = false;
    if (document.referrer) {
      try {
        sameOrigin = new URL(document.referrer).origin === window.location.origin;
      } catch (e) {
        sameOrigin = false;
      }
    }
    if (sameOrigin && window.history.length > 1) {
      window.history.back();
      return false;
    }
    window.location.href = fallback;
    return false;
  };
})();
