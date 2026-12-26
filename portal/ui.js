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

  // Кастомные выпадающие списки: сохраняем нативный <select> для логики/форм,
  // но рисуем свой trigger и меню.
  (function () {
    const INSTANCES = new WeakMap();
    let openInstance = null;
    let seq = 0;

    function closeOpen(except) {
      if (!openInstance || openInstance === except) return;
      openInstance.close();
    }

    function enhance(select) {
      if (!select || INSTANCES.has(select)) return;
      const wrapper = document.createElement("span");
      wrapper.className = "agentport-select";
      const cs = window.getComputedStyle(select);
      if (cs.flex && cs.flex !== "0 1 auto") wrapper.style.flex = cs.flex;
      if (cs.minWidth && cs.minWidth !== "auto" && cs.minWidth !== "0px") wrapper.style.minWidth = cs.minWidth;
      if (cs.maxWidth && cs.maxWidth !== "none") wrapper.style.maxWidth = cs.maxWidth;

      select.parentNode.insertBefore(wrapper, select);
      wrapper.appendChild(select);
      select.classList.add("agentport-select__native");
      select.tabIndex = -1;
      select.setAttribute("aria-hidden", "true");

      const button = document.createElement("button");
      button.type = "button";
      button.className = "agentport-select__button";
      button.dataset.noI18n = "";
      button.setAttribute("aria-haspopup", "listbox");
      button.setAttribute("aria-expanded", "false");
      const label = document.createElement("span");
      label.className = "agentport-select__label";
      const arrow = document.createElement("span");
      arrow.className = "agentport-select__arrow";
      arrow.textContent = "▾";
      button.append(label, arrow);
      wrapper.appendChild(button);

      const menu = document.createElement("div");
      menu.className = "agentport-select__menu";
      menu.dataset.noI18n = "";
      menu.setAttribute("role", "listbox");
      menu.hidden = true;
      menu.id = "agentport-select-menu-" + (++seq);
      button.setAttribute("aria-controls", menu.id);
      document.body.appendChild(menu);

      let activeIndex = -1;
      let filterQuery = "";
      let searchInput = null;
      let clearButton = null;
      let listEl = null;
      const SEARCH_THRESHOLD = 8;
      let originalValueDesc = null;
      try {
        originalValueDesc = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value");
      } catch (e) { /* ignore */ }

      function options() {
        return Array.from(select.options || []);
      }

      function selectedOption() {
        const opts = options();
        return opts[select.selectedIndex] || null;
      }

      function syncLabel() {
        const opt = selectedOption();
        const text = opt ? (opt.textContent || "").trim() : "";
        label.textContent = text || "—";
        button.disabled = !!select.disabled;
        const aria = select.getAttribute("aria-label");
        button.setAttribute("aria-label", aria || text || "—");
        if (select.getAttribute("title")) button.title = select.getAttribute("title");
      }

      function findSelectedVisibleIndex() {
        const container = listEl || menu;
        const items = container.querySelectorAll(".agentport-select__option");
        for (let i = 0; i < items.length; i++) {
          if (Number(items[i].dataset.index) === select.selectedIndex) return i;
        }
        return items.length ? 0 : -1;
      }

      function renderList() {
        const container = listEl || menu;
        container.replaceChildren();
        const opts = options();
        if (!opts.length) {
          const empty = document.createElement("div");
          empty.className = "agentport-select__empty";
          empty.textContent = "—";
          container.appendChild(empty);
          activeIndex = -1;
          return;
        }
        const q = filterQuery.trim().toLocaleLowerCase();
        let matched = 0;
        opts.forEach(function (opt, index) {
          const text = (opt.textContent || "").trim() || "—";
          if (q && !text.toLocaleLowerCase().includes(q)) return;
          matched++;
          const item = document.createElement("button");
          item.type = "button";
          item.className = "agentport-select__option";
          item.setAttribute("role", "option");
          item.dataset.value = opt.value;
          item.dataset.index = String(index);
          item.disabled = !!opt.disabled;
          item.textContent = text;
          item.setAttribute("aria-selected", index === select.selectedIndex ? "true" : "false");
          item.addEventListener("click", function (event) {
            event.preventDefault();
            event.stopPropagation();
            choose(index);
          });
          container.appendChild(item);
        });
        if (!matched) {
          const empty = document.createElement("div");
          empty.className = "agentport-select__empty";
          empty.textContent = "Ничего не найдено";
          container.appendChild(empty);
          activeIndex = -1;
        }
      }

      function renderOptions() {
        menu.replaceChildren();
        searchInput = null;
        clearButton = null;
        const opts = options();
        if (opts.length > SEARCH_THRESHOLD) {
          const searchWrap = document.createElement("div");
          searchWrap.className = "agentport-select__search";
          const input = document.createElement("input");
          input.type = "text";
          input.className = "agentport-select__input";
          input.placeholder = "Поиск…";
          input.setAttribute("aria-label", "Поиск");
          input.autocomplete = "off";
          input.value = filterQuery;
          const clear = document.createElement("button");
          clear.type = "button";
          clear.className = "agentport-select__clear";
          clear.setAttribute("aria-label", "Очистить поиск");
          clear.textContent = "×";
          clear.hidden = !filterQuery;
          input.addEventListener("input", function () {
            filterQuery = input.value;
            clear.hidden = !filterQuery;
            renderList();
            setActive(findSelectedVisibleIndex());
          });
          input.addEventListener("keydown", function (event) {
            if (event.key === "ArrowDown" || event.key === "ArrowUp") {
              event.preventDefault();
              setActive((activeIndex < 0 ? 0 : activeIndex) + (event.key === "ArrowDown" ? 1 : -1));
            } else if (event.key === "Enter") {
              event.preventDefault();
              const items = (listEl || menu).querySelectorAll(".agentport-select__option");
              if (activeIndex >= 0 && items[activeIndex]) {
                choose(Number(items[activeIndex].dataset.index));
              }
            } else if (event.key === "Escape") {
              event.preventDefault();
              close();
              button.focus({preventScroll: true});
            } else if (event.key === "Tab") {
              close();
            }
          });
          clear.addEventListener("click", function (event) {
            event.preventDefault();
            event.stopPropagation();
            filterQuery = "";
            input.value = "";
            clear.hidden = true;
            renderList();
            setActive(findSelectedVisibleIndex());
            input.focus({preventScroll: true});
          });
          searchWrap.append(input, clear);
          menu.appendChild(searchWrap);
          searchInput = input;
          clearButton = clear;
        }
        listEl = document.createElement("div");
        listEl.className = "agentport-select__list";
        menu.appendChild(listEl);
        renderList();
      }

      function setActive(index) {
        const container = listEl || menu;
        const items = container.querySelectorAll(".agentport-select__option");
        if (!items.length) {
          activeIndex = -1;
          return;
        }
        activeIndex = Math.max(0, Math.min(items.length - 1, index));
        items.forEach(function (item, i) {
          item.classList.toggle("is-active", i === activeIndex);
        });
        const active = items[activeIndex];
        const ar = active.getBoundingClientRect();
        const mr = container.getBoundingClientRect();
        if (ar.top < mr.top) container.scrollTop -= (mr.top - ar.top);
        else if (ar.bottom > mr.bottom) container.scrollTop += (ar.bottom - mr.bottom);
      }

      function positionMenu() {
        const rect = button.getBoundingClientRect();
        const width = Math.max(rect.width, 180);
        menu.style.width = Math.min(width, window.innerWidth - 16) + "px";
        menu.style.left = Math.max(8, Math.min(rect.left, window.innerWidth - Math.min(width, window.innerWidth - 16) - 8)) + "px";
        const below = window.innerHeight - rect.bottom;
        menu.style.bottom = "";
        if (below >= 200 || below >= rect.top) {
          menu.style.top = (rect.bottom + 4) + "px";
        } else {
          menu.style.top = "";
          menu.style.bottom = (window.innerHeight - rect.top + 4) + "px";
        }
        const container = listEl || menu;
        const selected = container.querySelector('.agentport-select__option[aria-selected="true"]');
        if (selected) {
          const sr = selected.getBoundingClientRect();
          const mr = container.getBoundingClientRect();
          if (sr.top < mr.top) container.scrollTop -= (mr.top - sr.top);
          else if (sr.bottom > mr.bottom) container.scrollTop += (sr.bottom - mr.bottom);
        }
      }

      function outside(event) {
        if (wrapper.contains(event.target) || menu.contains(event.target)) return;
        close();
      }
      function reposition() { openInstance === inst && positionMenu(); }

      function open() {
        if (button.disabled || select.disabled) return;
        closeOpen(inst);
        filterQuery = "";
        renderOptions();
        menu.hidden = false;
        button.setAttribute("aria-expanded", "true");
        openInstance = inst;
        setActive(findSelectedVisibleIndex());
        positionMenu();
        if (searchInput) searchInput.focus({preventScroll: true});
        document.addEventListener("pointerdown", outside, true);
        window.addEventListener("resize", reposition);
      }

      function close() {
        if (menu.hidden) return;
        menu.hidden = true;
        filterQuery = "";
        button.setAttribute("aria-expanded", "false");
        document.removeEventListener("pointerdown", outside, true);
        window.removeEventListener("resize", reposition);
        if (openInstance === inst) openInstance = null;
      }

      function choose(index) {
        const opt = options()[index];
        if (!opt || opt.disabled) return;
        const changed = select.selectedIndex !== index;
        if (originalValueDesc && originalValueDesc.set) originalValueDesc.set.call(select, opt.value);
        else select.value = opt.value;
        syncLabel();
        close();
        if (changed) select.dispatchEvent(new Event("change", {bubbles: true}));
        button.focus({preventScroll: true});
      }

      const inst = {close: close};
      INSTANCES.set(select, inst);

      button.addEventListener("click", function (event) {
        event.preventDefault();
        event.stopPropagation();
        if (menu.hidden) open();
        else close();
      });
      button.addEventListener("keydown", function (event) {
        if (event.key === "ArrowDown" || event.key === "ArrowUp") {
          event.preventDefault();
          if (menu.hidden) {
            open();
            if (select.selectedIndex < 0) setActive(0);
          } else {
            setActive((activeIndex < 0 ? 0 : activeIndex) + (event.key === "ArrowDown" ? 1 : -1));
          }
        } else if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          if (menu.hidden) open();
          else if (activeIndex >= 0) {
            const items = (listEl || menu).querySelectorAll(".agentport-select__option");
            if (items[activeIndex]) choose(Number(items[activeIndex].dataset.index));
          }
        } else if (event.key === "Escape") {
          if (!menu.hidden) { event.preventDefault(); close(); }
        } else if (event.key === "Home" || event.key === "End") {
          if (!menu.hidden) {
            event.preventDefault();
            const items = (listEl || menu).querySelectorAll(".agentport-select__option");
            setActive(event.key === "Home" ? 0 : items.length - 1);
          }
        } else if (event.key === "Tab") {
          close();
        } else if (event.key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey) {
          if (menu.hidden) open();
          if (searchInput) {
            event.preventDefault();
            searchInput.value = event.key;
            filterQuery = event.key;
            if (clearButton) clearButton.hidden = false;
            renderList();
            setActive(findSelectedVisibleIndex());
            searchInput.focus({preventScroll: true});
            return;
          }
          const items = (listEl || menu).querySelectorAll(".agentport-select__option");
          const wanted = event.key.toLocaleLowerCase();
          const start = activeIndex < 0 ? 0 : activeIndex + 1;
          let found = -1;
          for (let i = 0; i < items.length; i++) {
            const idx = (start + i) % items.length;
            if ((items[idx].textContent || "").trim().toLocaleLowerCase().startsWith(wanted)) {
              found = idx;
              break;
            }
          }
          if (found >= 0) {
            event.preventDefault();
            setActive(found);
          }
        }
      });

      if (originalValueDesc && originalValueDesc.set) {
        try {
          Object.defineProperty(select, "value", {
            configurable: true,
            enumerable: true,
            get: function () { return originalValueDesc.get.call(this); },
            set: function (value) {
              originalValueDesc.set.call(this, value);
              syncLabel();
            },
          });
        } catch (e) { /* ignore */ }
      }

      const observer = new MutationObserver(function () {
        setTimeout(syncLabel, 0);
      });
      observer.observe(select, {
        childList: true,
        subtree: true,
        characterData: true,
        attributes: true,
        attributeFilter: ["disabled", "aria-label", "title"],
      });
      window.addEventListener("agentport:languagechange", function () {
        syncLabel();
        if (!menu.hidden) {
          renderOptions();
          positionMenu();
        }
      });
      syncLabel();
    }

    function observeNewSelects() {
      if (!window.MutationObserver) return;
      const observer = new MutationObserver(function (mutations) {
        for (const mutation of mutations) {
          for (const node of mutation.addedNodes) {
            if (!node || node.nodeType !== 1) continue;
            if (node.tagName === "SELECT") enhance(node);
            else if (node.querySelectorAll) node.querySelectorAll("select").forEach(enhance);
          }
        }
      });
      observer.observe(document.documentElement, {childList: true, subtree: true});
    }

    function init() {
      document.querySelectorAll("select").forEach(enhance);
      observeNewSelects();
    }
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", init);
    } else {
      init();
    }
  })();

  // Назад: переходим по referrer, а не history.back(). В iframe после
  // перезагрузки history.back() может увести родительскую страницу; если
  // referrer — сама workspace-оболочка, возвращаемся в «Управление».
  window.agentportBack = function (fallback) {
    fallback = fallback || "/controls.html";
    // В workspace iframe история iframe зацикливается (например, ops → 2fa →
    // ops), поэтому внутренняя кнопка «Назад» всегда возвращает в родительский
    // раздел управления, а не в предыдущий iframe.
    if (window.parent !== window) {
      window.location.href = fallback;
      return false;
    }
    let ref = null;
    if (document.referrer) {
      try {
        ref = new URL(document.referrer);
        if (ref.origin !== window.location.origin) ref = null;
      } catch (e) {
        ref = null;
      }
    }
    if (ref) {
      const isSamePage = ref.pathname === location.pathname &&
        ref.search === location.search && ref.hash === location.hash;
      if (!isSamePage) {
        window.location.href = ref.href;
        return false;
      }
    }
    window.location.href = fallback;
    return false;
  };
})();
