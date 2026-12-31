// agentport: терминал инструмента «Shell» на ghostty-web.
//
// Страница работает рядом с ttyd-клиентом агентов и использует тот же
// backend: WebSocket ttyd (/ws), токен (/token) и tmux-сессии. ttyd остаётся
// точкой входа для ?arg=shell&arg=<сессия>, поэтому открыть можно любую
// существующую сессию, а не только новый shell. Логика без DOM (разбор OSC,
// мышь, колесо, паузы переподключения) и буфер обмена — в ../shared/, общие
// с ttyd-клиентом.
import { Ghostty, FitAddon, Terminal } from "./ghostty-web.js";
import {
  FONT_FACES,
  FONT_FAMILY,
  FONT_SIZE,
  OSC133_MAX_LENGTH,
  OSC133_PREFIX,
  OSC52_MAX_LENGTH,
  OSC52_PREFIX,
  RECONNECT_GIVE_UP_MS,
  RECONNECT_STABLE_MS,
  SCROLLBACK,
  TERMINAL_THEME,
  WHEEL_STEP_PX,
  cellFromPoint,
  createOscObserver,
  createWheelAccumulator,
  encodeMouse,
  parseOsc133,
  promptJumpSequence,
  reconnectDelay,
  shouldNotifyCommand,
  wheelDeltaPx,
} from "../shared/term-core.js";
import { createOsc52Handler, writeClipboard } from "../shared/clipboard.js";

const FLOW_CONTROL = { limit: 100000, highWater: 10, lowWater: 4 };
// Касания: порог, после которого жест считается прокруткой, и время удержания
// для меню. tmux листает 5 строк на одно событие колеса — столько же строк
// под пальцем считаем одним событием, чтобы текст шёл за пальцем.
const TOUCH_SLOP_PX = 8;
const TOUCH_LONG_PRESS_MS = 550;
const TOUCH_ROWS_PER_TICK = 5;
// ghostty-web в alternate screen превращает 33 px прокрутки в одну стрелку.
const ALT_SCREEN_STEP_PX = 33;

const statusEl = document.getElementById("ghostty-status");
const commandEl = document.getElementById("ghostty-command");
const menuEl = document.getElementById("ghostty-menu");
const menuCopyEl = document.getElementById("ghostty-menu-copy");
const menuPasteEl = document.getElementById("ghostty-menu-paste");
const menuSelectEl = document.getElementById("ghostty-menu-select");
const menuForwardEl = document.getElementById("ghostty-menu-forward");
const menuHintEl = document.getElementById("ghostty-menu-hint");
let statusTimer = null;
let commandTimer = null;

function terminalParentOrigin() {
  try {
    if (window.location.ancestorOrigins && window.location.ancestorOrigins.length) {
      return window.location.ancestorOrigins[0];
    }
  } catch (e) {
    /* ignore */
  }
  try {
    if (document.referrer) return new URL(document.referrer).origin;
  } catch (e) {
    /* ignore */
  }
  return "*";
}

function isAgentLocalUrl(value) {
  try {
    const url = new URL(value, window.location.href);
    if (url.protocol !== "http:" && url.protocol !== "https:") return false;
    const host = url.hostname.toLowerCase();
    return (
      host === "localhost" ||
      host.endsWith(".localhost") ||
      host === "127.0.0.1" ||
      host === "0.0.0.0" ||
      host === "::1" ||
      host === "[::1]" ||
      host.indexOf(".") === -1
    );
  } catch (e) {
    return false;
  }
}

// Ссылки на localhost/внутренние имена из терминала должны открываться в общем
// браузере AgentPort (в браузере пользователя они не резолвятся). Внешние
// ссылки оставляем локальной вкладке.
const terminalParent = terminalParentOrigin();
const nativeWindowOpen = window.open.bind(window);
window.open = function (url, target, features) {
  let href = "";
  try {
    href =
      typeof url === "string"
        ? url
        : url && url.href
          ? url.href
          : String(url || "");
  } catch (e) {
    /* ignore */
  }
  if (href && isAgentLocalUrl(href) && window.parent && window.parent !== window) {
    try {
      window.parent.postMessage(
        { type: "agentport:terminal-open-url", url: href },
        terminalParent,
      );
    } catch (e) {
      /* ignore */
    }
    return null;
  }
  return nativeWindowOpen(url, target, features);
};

function notifyParent(payload) {
  if (!window.parent || window.parent === window) return;
  try {
    window.parent.postMessage(
      { type: "agentport:terminal-notify", ...payload },
      terminalParent,
    );
  } catch (e) {
    /* ignore */
  }
}

function showStatus(text, autoHideMs) {
  if (!statusEl) return;
  statusEl.textContent = text;
  statusEl.hidden = false;
  if (statusTimer) clearTimeout(statusTimer);
  statusTimer = null;
  if (autoHideMs) {
    statusTimer = setTimeout(() => {
      statusEl.hidden = true;
      statusTimer = null;
    }, autoHideMs);
  }
}

function hideStatus() {
  if (!statusEl) return;
  if (statusTimer) clearTimeout(statusTimer);
  statusTimer = null;
  statusEl.hidden = true;
}

const params = new URLSearchParams(window.location.search);
const argValues = params.getAll("arg");
const terminalSession = argValues.length > 1 ? argValues[1] : "shell";
const terminalProject = argValues.length > 2 ? argValues[2] : "";
const terminalLabel = terminalSession;
const terminalNotificationUrl =
  "/?app=" +
  encodeURIComponent("cli:shell") +
  "&session=" +
  encodeURIComponent(terminalSession) +
  (terminalProject
    ? "&project=" + encodeURIComponent(terminalProject)
    : "");
const wsOverride = params.get("ws");
const hasTokenOverride = params.has("token");
const tokenOverride = hasTokenOverride ? params.get("token") || "" : null;
const forwarded = new URLSearchParams();
for (const [key, value] of params) {
  if (key === "ws" || key === "token") continue;
  forwarded.append(key, value);
}
const forwardedQuery = forwarded.toString();
let wsBase;
if (wsOverride) {
  wsBase = wsOverride;
} else {
  wsBase =
    (window.location.protocol === "https:" ? "wss:" : "ws:") +
    "//" +
    window.location.host +
    "/ws";
}
const wsUrl = forwardedQuery
  ? wsBase + (wsBase.includes("?") ? "&" : "?") + forwardedQuery
  : wsBase;
const tokenUrl =
  window.location.protocol + "//" + window.location.host + "/token";

async function waitForFonts() {
  if (!document.fonts || typeof document.fonts.load !== "function") return;
  try {
    await Promise.all(FONT_FACES.map((font) => document.fonts.load(font)));
  } catch (e) {
    /* работаем на fallback-шрифте */
  }
}

async function boot() {
  showStatus("Загрузка ghostty-web…");
  const wasmUrl = new URL("./ghostty-vt.wasm", import.meta.url).href;
  const [ghostty] = await Promise.all([Ghostty.load(wasmUrl), waitForFonts()]);

  const terminal = new Terminal({
    ghostty,
    fontSize: FONT_SIZE,
    fontFamily: FONT_FAMILY,
    cursorBlink: true,
    cursorStyle: "block",
    scrollback: SCROLLBACK,
    allowTransparency: false,
    smoothScrollDuration: 100,
    theme: TERMINAL_THEME,
  });
  window.term = terminal;

  const fitAddon = new FitAddon();
  terminal.loadAddon(fitAddon);
  terminal.open(document.getElementById("terminal"));
  fitAddon.observeResize();
  fitAddon.fit();

  const remeasure = () => {
    if (terminal.renderer && typeof terminal.renderer.remeasureFont === "function") {
      terminal.renderer.remeasureFont();
    }
    fitAddon.fit();
  };
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(remeasure).catch(() => {});
  }
  window.addEventListener("resize", () => fitAddon.fit());

  const terminalEl = document.getElementById("terminal");

  function wasmMode(mode) {
    try {
      return !!(terminal.wasmTerm && terminal.wasmTerm.getMode(mode, false));
    } catch (e) {
      return false;
    }
  }

  // Ghostty WASM отвечает на DSR/DA-запросы (курсор, device attributes)
  // самостоятельно; эти ответы надо вернуть в PTY, иначе часть TUI-программ
  // не сможет определить размер/позицию курсора.
  function flushResponses() {
    const wasm = terminal.wasmTerm;
    if (!wasm || typeof wasm.hasResponse !== "function") return;
    try {
      for (let i = 0; i < 64 && wasm.hasResponse(); i++) {
        const response = wasm.readResponse();
        if (!response) break;
        sendInput(response);
      }
    } catch (e) {
      /* ignore */
    }
  }

  function cellMetrics() {
    const renderer = terminal.renderer;
    if (!renderer) return null;
    const metrics =
      typeof renderer.getMetrics === "function"
        ? renderer.getMetrics()
        : { width: renderer.charWidth, height: renderer.charHeight };
    const width = (metrics && metrics.width) || renderer.charWidth;
    const height = (metrics && metrics.height) || renderer.charHeight;
    if (!width || !height) return null;
    return { width, height };
  }

  // point — всё, у чего есть clientX/clientY: событие мыши или касание.
  function cellPosition(point) {
    const canvas = terminalEl.querySelector("canvas");
    const metrics = cellMetrics();
    if (!canvas || !metrics) return null;
    const rect = canvas.getBoundingClientRect();
    return cellFromPoint(
      point.clientX - rect.left,
      point.clientY - rect.top,
      metrics.width,
      metrics.height,
      terminal.cols,
      terminal.rows,
    );
  }

  function mouseModifiers(event) {
    if (!event) return 0;
    return (event.altKey ? 8 : 0) | (event.ctrlKey ? 16 : 0);
  }

  function sendMouse(button, column, row, release, motion, event) {
    const report = encodeMouse({
      button,
      column,
      row,
      release,
      motion,
      modifiers: mouseModifiers(event),
      sgr: wasmMode(1006),
    });
    if (report) sendInput(report);
  }

  function programTracksMouse() {
    return !!(terminal.wasmTerm && terminal.wasmTerm.hasMouseTracking());
  }

  function mouseTrackingRuns(event) {
    // Shift в обычных терминалах оставляет локальное выделение текста.
    if (event.shiftKey) return false;
    return programTracksMouse();
  }

  function mouseInside(event) {
    return !!(event.target && terminalEl.contains(event.target));
  }

  let mouseButton = -1;

  let menuPoint = null;

  function hideContextMenu() {
    if (menuEl) menuEl.hidden = true;
  }

  function clearEmptySelection() {
    if (terminal.hasSelection() && !terminal.getSelection().trim()) {
      terminal.clearSelection();
    }
  }

  function showContextMenu(clientX, clientY) {
    if (!menuEl) return;
    clearEmptySelection();
    menuPoint = { clientX, clientY };
    const hasSelection = !!terminal.getSelection();
    if (menuCopyEl) menuCopyEl.disabled = !hasSelection;
    // Внутри tmux обычное выделение мышью уходит в tmux (и сразу копируется),
    // поэтому «Копировать» активно только после выделения с Shift.
    if (menuHintEl) menuHintEl.hidden = hasSelection || !programTracksMouse();
    // Правый клик занят этим меню; программе (tmux, mc…) его передаёт пункт.
    if (menuForwardEl) menuForwardEl.hidden = !programTracksMouse();
    if (menuPasteEl) {
      menuPasteEl.disabled = !(
        navigator.clipboard && typeof navigator.clipboard.readText === "function"
      );
    }
    menuEl.hidden = false;
    menuEl.style.left = "0px";
    menuEl.style.top = "0px";
    const rect = menuEl.getBoundingClientRect();
    menuEl.style.left =
      Math.max(4, Math.min(window.innerWidth - rect.width - 4, clientX)) + "px";
    menuEl.style.top =
      Math.max(4, Math.min(window.innerHeight - rect.height - 4, clientY)) + "px";
  }

  if (menuCopyEl) {
    menuCopyEl.addEventListener("click", () => {
      const selection = terminal.getSelection();
      if (selection) writeClipboard(selection);
      hideContextMenu();
      terminal.focus();
    });
  }
  if (menuPasteEl) {
    menuPasteEl.addEventListener("click", () => {
      hideContextMenu();
      terminal.focus();
      if (
        !navigator.clipboard ||
        typeof navigator.clipboard.readText !== "function"
      ) {
        showStatus("Буфер обмена недоступен", 2500);
        return;
      }
      navigator.clipboard
        .readText()
        .then((text) => {
          if (text) terminal.paste(text);
        })
        .catch(() => showStatus("Браузер не дал доступ к буферу", 2500));
    });
  }
  if (menuSelectEl) {
    menuSelectEl.addEventListener("click", () => {
      terminal.selectAll();
      clearEmptySelection();
      hideContextMenu();
      terminal.focus();
    });
  }
  if (menuForwardEl) {
    menuForwardEl.addEventListener("click", () => {
      hideContextMenu();
      terminal.focus();
      const pos = menuPoint && cellPosition(menuPoint);
      if (!pos || !programTracksMouse()) return;
      sendMouse(2, pos.column, pos.row, false, false, null);
      sendMouse(2, pos.column, pos.row, true, false, null);
    });
  }
  // Клик по меню не должен считаться кликом вне терминала и сбрасывать
  // выделение (ghostty-web слушает document click).
  if (menuEl) {
    menuEl.addEventListener("click", (event) => event.stopPropagation());
  }

  document.addEventListener(
    "pointerdown",
    (event) => {
      if (!menuEl || menuEl.hidden) return;
      if (event.target && menuEl.contains(event.target)) return;
      hideContextMenu();
    },
    true,
  );
  window.addEventListener(
    "keydown",
    (event) => {
      if (event.key !== "Escape" || !menuEl || menuEl.hidden) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      hideContextMenu();
      terminal.focus();
    },
    true,
  );
  window.addEventListener("blur", hideContextMenu);
  window.addEventListener("resize", hideContextMenu);
  window.addEventListener("mouseup", () => {
    // Пустое выделение (только пробелы/переводы строк) оставляло серый
    // прямоугольник без текста и с неактивной кнопкой «Копировать».
    setTimeout(clearEmptySelection, 0);
  });

  window.addEventListener(
    "mousedown",
    (event) => {
      if (!mouseInside(event) || !mouseTrackingRuns(event)) return;
      const pos = cellPosition(event);
      if (!pos || event.button > 1) return;
      mouseButton = event.button;
      sendMouse(event.button, pos.column, pos.row, false, false, event);
      event.preventDefault();
      event.stopImmediatePropagation();
      terminal.focus();
    },
    true,
  );

  window.addEventListener(
    "mouseup",
    (event) => {
      const active = mouseButton >= 0;
      if (!active && (!mouseInside(event) || !mouseTrackingRuns(event))) return;
      if (!active && event.button > 1) return;
      const pos = cellPosition(event);
      if (!pos) return;
      const button = active ? mouseButton : event.button;
      if (button < 0 || button > 2) return;
      sendMouse(button, pos.column, pos.row, true, false, event);
      mouseButton = -1;
      event.preventDefault();
      event.stopImmediatePropagation();
    },
    true,
  );

  window.addEventListener(
    "mousemove",
    (event) => {
      if (!mouseInside(event) && mouseButton < 0) return;
      if (!mouseTrackingRuns(event)) return;
      if (!wasmMode(1003) && !(wasmMode(1002) && mouseButton >= 0)) return;
      const pos = cellPosition(event);
      if (!pos) return;
      sendMouse(
        mouseButton >= 0 ? mouseButton : 3,
        pos.column,
        pos.row,
        false,
        true,
        event,
      );
      event.preventDefault();
      event.stopImmediatePropagation();
    },
    true,
  );

  const wheelVertical = createWheelAccumulator({ stepPx: WHEEL_STEP_PX });
  const wheelHorizontal = createWheelAccumulator({ stepPx: WHEEL_STEP_PX });

  // ticks со знаком: минус — вверх/влево, плюс — вниз/вправо.
  function sendWheel(ticks, horizontal, pos, event) {
    if (!ticks) return;
    const button = horizontal ? (ticks < 0 ? 66 : 67) : ticks < 0 ? 64 : 65;
    for (let i = Math.abs(ticks); i > 0; i--) {
      sendMouse(button, pos.column, pos.row, false, false, event);
    }
  }

  window.addEventListener(
    "wheel",
    (event) => {
      if (!mouseInside(event) || !mouseTrackingRuns(event)) return;
      const pos = cellPosition(event);
      if (!pos) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      // Тачпад шлёт десятки мелких событий на один жест: копим сдвиг и
      // отдаём программе по одному событию колеса на WHEEL_STEP_PX.
      const metrics = cellMetrics();
      const pagePx = metrics ? metrics.height * terminal.rows : 0;
      const deltaY = wheelDeltaPx(event.deltaY, event.deltaMode, pagePx);
      const deltaX = wheelDeltaPx(event.deltaX, event.deltaMode, pagePx);
      const now = performance.now();
      if (Math.abs(deltaY) >= Math.abs(deltaX)) {
        sendWheel(wheelVertical.push(deltaY, now), false, pos, event);
      } else {
        sendWheel(wheelHorizontal.push(deltaX, now), true, pos, event);
      }
    },
    { capture: true, passive: false },
  );

  // ---------- касания ----------
  // ghostty-web касания не обрабатывает. Вертикальное движение пальца листает
  // историю (через tmux/программу, если она следит за мышью, иначе локальный
  // буфер), удержание открывает меню терминала, короткое касание оставляем
  // ghostty-web — оно ставит фокус и открывает клавиатуру.
  const touchWheel = createWheelAccumulator({ eager: false, idleMs: Infinity });
  let touchState = null;
  let inertiaFrame = 0;

  function stopInertia() {
    if (inertiaFrame) cancelAnimationFrame(inertiaFrame);
    inertiaFrame = 0;
  }

  // deltaPx > 0 — к более новым строкам (как deltaY у колеса).
  function scrollByPixels(deltaPx, point) {
    if (!deltaPx) return;
    const now = performance.now();
    if (programTracksMouse()) {
      const pos = cellPosition(point);
      const metrics = cellMetrics();
      if (!pos || !metrics) return;
      const step = metrics.height * TOUCH_ROWS_PER_TICK;
      sendWheel(touchWheel.push(deltaPx, now, step), false, pos, null);
      return;
    }
    const wasm = terminal.wasmTerm;
    const alternate =
      wasm && typeof wasm.isAlternateScreen === "function" && wasm.isAlternateScreen();
    if (!alternate) {
      // Локальная история: двигаем её прямо за пальцем. Через событие wheel
      // нельзя — плавная прокрутка ghostty-web теряет часть мелких сдвигов.
      const metrics = cellMetrics();
      if (metrics) terminal.scrollLines(deltaPx / metrics.height);
      return;
    }
    // Alternate screen без мыши (less, man): ghostty-web сам превращает
    // колесо в стрелки, ему нужны шаги не меньше ALT_SCREEN_STEP_PX.
    const canvas = terminalEl.querySelector("canvas");
    const delta = touchWheel.push(deltaPx, now, ALT_SCREEN_STEP_PX) * ALT_SCREEN_STEP_PX;
    if (!canvas || !delta) return;
    canvas.dispatchEvent(
      new WheelEvent("wheel", {
        deltaY: delta,
        deltaMode: 0,
        clientX: point.clientX,
        clientY: point.clientY,
        bubbles: true,
        cancelable: true,
      }),
    );
  }

  function startInertia(velocity, point) {
    let speed = velocity; // px/мс
    let last = performance.now();
    const step = (now) => {
      const dt = Math.min(50, now - last);
      last = now;
      speed *= Math.pow(0.997, dt);
      if (Math.abs(speed) < 0.05) {
        inertiaFrame = 0;
        return;
      }
      scrollByPixels(speed * dt, point);
      inertiaFrame = requestAnimationFrame(step);
    };
    inertiaFrame = requestAnimationFrame(step);
  }

  function findTouch(list, id) {
    for (let i = 0; i < list.length; i++) {
      if (list[i].identifier === id) return list[i];
    }
    return null;
  }

  function dropTouch() {
    if (touchState && touchState.timer) clearTimeout(touchState.timer);
    touchState = null;
  }

  window.addEventListener(
    "touchstart",
    (event) => {
      stopInertia();
      dropTouch();
      if (event.touches.length !== 1 || !mouseInside(event)) return;
      const touch = event.touches[0];
      touchWheel.reset();
      const state = {
        id: touch.identifier,
        startX: touch.clientX,
        startY: touch.clientY,
        lastY: touch.clientY,
        lastAt: performance.now(),
        velocity: 0,
        moved: false,
        menu: false,
        timer: null,
      };
      state.timer = setTimeout(() => {
        state.timer = null;
        if (touchState !== state || state.moved) return;
        state.menu = true;
        showContextMenu(state.startX, state.startY);
      }, TOUCH_LONG_PRESS_MS);
      touchState = state;
    },
    { capture: true, passive: true },
  );

  window.addEventListener(
    "touchmove",
    (event) => {
      const state = touchState;
      if (!state) return;
      const touch = findTouch(event.touches, state.id);
      if (!touch) return;
      const now = performance.now();
      if (!state.moved) {
        const distance = Math.hypot(
          touch.clientX - state.startX,
          touch.clientY - state.startY,
        );
        if (distance < TOUCH_SLOP_PX) return;
        state.moved = true;
        if (state.timer) clearTimeout(state.timer);
        state.timer = null;
        // Прокрутку начинаем от этой точки, без рывка на величину порога.
        state.lastY = touch.clientY;
        state.lastAt = now;
      }
      if (state.menu) return;
      if (event.cancelable) event.preventDefault();
      const deltaY = state.lastY - touch.clientY;
      const dt = Math.max(1, now - state.lastAt);
      state.velocity = 0.8 * (deltaY / dt) + 0.2 * state.velocity;
      state.lastY = touch.clientY;
      state.lastAt = now;
      scrollByPixels(deltaY, touch);
    },
    { capture: true, passive: false },
  );

  for (const type of ["touchend", "touchcancel"]) {
    window.addEventListener(
      type,
      (event) => {
        const state = touchState;
        if (!state || findTouch(event.touches, state.id)) return;
        dropTouch();
        if (!state.moved && !state.menu) return;
        // После прокрутки или меню не даём ghostty-web поставить фокус:
        // экранная клавиатура не должна всплывать после каждого жеста.
        if (event.cancelable) event.preventDefault();
        event.stopImmediatePropagation();
        const touch = findTouch(event.changedTouches, state.id);
        if (
          type === "touchend" &&
          touch &&
          state.moved &&
          !state.menu &&
          performance.now() - state.lastAt < 80 &&
          Math.abs(state.velocity) > 0.3
        ) {
          startInertia(state.velocity, {
            clientX: touch.clientX,
            clientY: touch.clientY,
          });
        }
      },
      { capture: true, passive: false },
    );
  }

  for (const type of ["click", "dblclick"]) {
    window.addEventListener(
      type,
      (event) => {
        if (!mouseInside(event) || !mouseTrackingRuns(event)) return;
        event.preventDefault();
        event.stopImmediatePropagation();
      },
      true,
    );
  }

  window.addEventListener(
    "contextmenu",
    (event) => {
      if (!mouseInside(event)) {
        if (menuEl && event.target && menuEl.contains(event.target)) {
          event.preventDefault();
          hideContextMenu();
        }
        return;
      }
      event.preventDefault();
      event.stopImmediatePropagation();
      // Android сам шлёт contextmenu при удержании пальца.
      if (touchState) {
        if (touchState.timer) clearTimeout(touchState.timer);
        touchState.timer = null;
        touchState.menu = true;
      }
      showContextMenu(event.clientX, event.clientY);
    },
    true,
  );

  window.addEventListener("blur", () => {
    mouseButton = -1;
  });

  window.addEventListener(
    "paste",
    (event) => {
      if (!mouseInside(event)) return;
      const text =
        event.clipboardData && event.clipboardData.getData("text/plain");
      if (!text) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      terminal.paste(text);
    },
    true,
  );

  let terminalHasFocus = false;
  terminalEl.addEventListener("focusin", () => {
    if (terminalHasFocus) return;
    terminalHasFocus = true;
    if (wasmMode(1004)) sendInput("\x1b[I");
  });
  terminalEl.addEventListener("focusout", (event) => {
    if (event.relatedTarget && terminalEl.contains(event.relatedTarget)) return;
    if (!terminalHasFocus) return;
    terminalHasFocus = false;
    if (wasmMode(1004)) sendInput("\x1b[O");
  });

  // Переход к предыдущему/следующему prompt в tmux (shell integration,
  // copy-mode next-prompt/previous-prompt). Prefix tmux по умолчанию C-b.
  window.addEventListener(
    "keydown",
    (event) => {
      if (!terminalEl.contains(event.target)) return;
      const sequence = promptJumpSequence(event);
      if (!sequence) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      sendInput(sequence);
    },
    true,
  );

  const encoder = new TextEncoder();
  const decoder = new TextDecoder();
  let socket = null;
  let token = tokenOverride !== null ? tokenOverride : "";
  let opened = false;
  let disposed = false;
  let reconnectTimer = null;
  let reconnectKeySub = null;
  let reconnectAttempts = 0;
  let reconnectSince = 0;
  let gaveUp = false;
  let stableTimer = null;
  let written = 0;
  let pending = 0;
  let commandStartAt = 0;
  let lastCommandEndAt = 0;
  let lastMarker = "";
  let lastMarkerAt = 0;
  let lastBellNotifyAt = 0;

  async function refreshToken() {
    if (tokenOverride !== null) {
      token = tokenOverride;
      return;
    }
    try {
      const response = await fetch(tokenUrl, { cache: "no-store" });
      if (!response.ok) return;
      const data = await response.json();
      if (data && typeof data.token === "string") token = data.token;
    } catch (e) {
      // При авторизации на уровне Caddy/Authelia ttyd обычно отдаёт пустой
      // токен; если /token недоступен, пробуем без него.
    }
  }

  function clearReconnectKey() {
    if (reconnectKeySub) {
      reconnectKeySub.dispose();
      reconnectKeySub = null;
    }
  }

  function sendBytes(bytes) {
    if (socket && socket.readyState === WebSocket.OPEN) socket.send(bytes);
  }

  function sendControl(command) {
    sendBytes(encoder.encode(command));
  }

  function sendInput(data) {
    if (!socket || socket.readyState !== WebSocket.OPEN) return;
    const bytes = typeof data === "string" ? encoder.encode(data) : data;
    const payload = new Uint8Array(bytes.length + 1);
    payload[0] = 0x30; // Command.INPUT
    payload.set(bytes, 1);
    socket.send(payload);
  }

  function sendResize(columns, rows) {
    if (!socket || socket.readyState !== WebSocket.OPEN) return;
    sendBytes(encoder.encode("1" + JSON.stringify({ columns, rows })));
  }

  function writeOutput(data) {
    written += data.length;
    if (written > FLOW_CONTROL.limit) {
      terminal.write(data, () => {
        pending = Math.max(pending - 1, 0);
        if (pending < FLOW_CONTROL.lowWater) sendControl("3"); // RESUME
      });
      pending += 1;
      written = 0;
      if (pending > FLOW_CONTROL.highWater) sendControl("2"); // PAUSE
    } else {
      terminal.write(data);
    }
    flushResponses();
  }

  // Запись в буфер — сразу, чтение — только после подтверждения (см.
  // shared/clipboard.js). Ответ уходит программе как ввод.
  const handleOsc52Body = createOsc52Handler({
    reply: (sequence) => terminal.input(sequence, true),
  });

  function handleOsc52(bodyBytes) {
    handleOsc52Body(decoder.decode(bodyBytes));
  }

  function hideCommandStatus() {
    if (!commandEl) return;
    if (commandTimer) clearTimeout(commandTimer);
    commandTimer = null;
    commandEl.hidden = true;
  }

  function showCommandStatus(status, duration) {
    if (!commandEl) return;
    commandEl.textContent =
      (status === 0 ? "✓" : "✗ " + status) +
      (duration >= 200 ? " · " + (duration / 1000).toFixed(1) + "s" : "");
    commandEl.classList.toggle("is-error", status !== 0);
    commandEl.hidden = false;
    if (commandTimer) clearTimeout(commandTimer);
    commandTimer = setTimeout(() => {
      commandEl.hidden = true;
      commandTimer = null;
    }, 3000);
  }

  // Shell integration: A/B/C/D-маркеры из bash. Внутри tmux они приходят
  // через DCS-passthrough, снаружи — обычным OSC 133.
  function handleOsc133(bodyBytes) {
    const text = decoder.decode(bodyBytes);
    const now = performance.now();
    // Если tmux всё же продублирует raw- и passthrough-маркеры, не считаем
    // одну и ту же команду дважды.
    if (text === lastMarker && now - lastMarkerAt < 25) return;
    lastMarker = text;
    lastMarkerAt = now;
    const marker = parseOsc133(text);
    if (marker.kind === "C") {
      commandStartAt = now;
      hideCommandStatus();
      return;
    }
    if (marker.kind !== "D") return;
    const code = marker.status;
    // Длительность считает сам bash (ms=…) — она верна и после
    // переподключения посреди команды. Без неё меряем по приходу маркеров.
    let duration = 0;
    if (marker.durationMs !== null) duration = marker.durationMs;
    else if (commandStartAt) duration = Math.max(0, now - commandStartAt);
    commandStartAt = 0;
    lastCommandEndAt = now;
    window.__agentportLastCommand = { status: code, duration };
    showCommandStatus(code, duration);
    if (
      shouldNotifyCommand({
        durationMs: duration,
        hidden: document.hidden,
        focused: document.hasFocus(),
      })
    ) {
      notifyParent({
        title: "Терминал · " + terminalLabel,
        body:
          "Команда завершилась (код " +
          code +
          ") за " +
          (duration / 1000).toFixed(1) +
          " с",
        url: terminalNotificationUrl,
      });
    }
  }

  const observeOsc52 = createOscObserver(OSC52_PREFIX, handleOsc52, {
    maxLength: OSC52_MAX_LENGTH,
  });
  const observeOsc133 = createOscObserver(OSC133_PREFIX, handleOsc133, {
    maxLength: OSC133_MAX_LENGTH,
  });

  function applyPreferences(raw) {
    try {
      const prefs = JSON.parse(raw);
      if (typeof prefs.fontSize === "number") {
        terminal.options.fontSize = prefs.fontSize;
      }
      if (typeof prefs.fontFamily === "string" && prefs.fontFamily) {
        terminal.options.fontFamily = prefs.fontFamily;
      }
      if (typeof prefs.cursorBlink === "boolean") {
        terminal.options.cursorBlink = prefs.cursorBlink;
      }
      if (typeof prefs.cursorStyle === "string") {
        terminal.options.cursorStyle = prefs.cursorStyle;
      }
      if (typeof prefs.scrollback === "number") {
        terminal.options.scrollback = prefs.scrollback;
      }
      fitAddon.fit();
    } catch (e) {
      /* неизвестный формат настроек не должен ломать терминал */
    }
  }

  function onMessage(event) {
    if (event.target !== socket) return;
    const raw = new Uint8Array(event.data);
    if (!raw.length) return;
    const command = String.fromCharCode(raw[0]);
    const payload = raw.subarray(1);
    if (command === "0") {
      observeOsc52(payload);
      observeOsc133(payload);
      writeOutput(payload);
    } else if (command === "1") {
      const title = decoder.decode(payload);
      if (title) document.title = title;
    } else if (command === "2") {
      applyPreferences(decoder.decode(payload));
    }
  }

  function clearStableTimer() {
    if (stableTimer) clearTimeout(stableTimer);
    stableTimer = null;
  }

  function onOpen(event) {
    if (event.target !== socket) return;
    clearReconnectKey();
    sendBytes(
      encoder.encode(
        JSON.stringify({
          AuthToken: token,
          columns: terminal.cols,
          rows: terminal.rows,
        }),
      ),
    );
    if (opened) {
      terminal.reset();
      terminal.options.disableStdin = false;
      showStatus("Переподключено", 800);
    } else {
      opened = true;
      hideStatus();
    }
    // Счётчик попыток сбрасываем, только когда соединение продержалось:
    // иначе цикл «открылось — сразу закрылось» шёл бы без нарастающих пауз.
    clearStableTimer();
    stableTimer = setTimeout(() => {
      stableTimer = null;
      reconnectAttempts = 0;
    }, RECONNECT_STABLE_MS);
    terminal.focus();
  }

  // Ручное переподключение: Enter или нажатие/касание по сообщению — на
  // телефоне экранной клавиатуры в этот момент может не быть.
  function manualReconnect() {
    clearReconnectKey();
    reconnectAttempts = 0;
    showStatus("Подключение…");
    refreshToken().then(connect);
  }

  function waitForEnter(text, afterGiveUp) {
    showStatus(text);
    clearReconnectKey();
    const keySub = terminal.onKey((keyEvent) => {
      if (!keyEvent.domEvent || keyEvent.domEvent.key !== "Enter") return;
      manualReconnect();
    });
    if (statusEl) {
      statusEl.classList.add("is-action");
      statusEl.addEventListener("click", manualReconnect);
    }
    gaveUp = !!afterGiveUp;
    reconnectKeySub = {
      dispose() {
        keySub.dispose();
        gaveUp = false;
        if (!statusEl) return;
        statusEl.classList.remove("is-action");
        statusEl.removeEventListener("click", manualReconnect);
      },
    };
  }

  // Пока сервер недоступен (рестарт контейнера, обрыв сети), повторяем
  // попытки с нарастающей паузой и только через RECONNECT_GIVE_UP_MS
  // переходим на ручное подключение по Enter.
  function scheduleReconnect() {
    if (reconnectTimer) return;
    const now = Date.now();
    if (reconnectAttempts === 0) reconnectSince = now;
    if (now - reconnectSince > RECONNECT_GIVE_UP_MS) {
      reconnectAttempts = 0;
      waitForEnter(
        "Не удалось подключиться. Нажмите Enter или это сообщение для переподключения.",
        true,
      );
      return;
    }
    const delay = reconnectDelay(reconnectAttempts);
    reconnectAttempts += 1;
    showStatus(
      "Соединение потеряно — переподключаюсь…" +
        (reconnectAttempts > 1 ? " (попытка " + reconnectAttempts + ")" : ""),
    );
    reconnectTimer = setTimeout(() => {
      reconnectTimer = null;
      refreshToken().then(connect);
    }, delay);
  }

  // Сеть вернулась или вкладку снова открыли — не ждём остаток паузы и
  // начинаем отсчёт заново. Иначе после долгого сна устройства (таймеры
  // стояли, а RECONNECT_GIVE_UP_MS по часам уже прошло) первая же неудачная
  // попытка сразу требовала бы ручного переподключения.
  function reconnectNow() {
    if (disposed) return;
    if (gaveUp) {
      manualReconnect();
      return;
    }
    if (!reconnectTimer) return;
    clearTimeout(reconnectTimer);
    reconnectTimer = null;
    reconnectAttempts = 0;
    refreshToken().then(connect);
  }

  function onClose(event) {
    if (disposed || event.target !== socket) return;
    clearStableTimer();
    commandStartAt = 0;
    if (event.code === 1000) {
      waitForEnter(
        "Соединение закрыто. Нажмите Enter или это сообщение для переподключения.",
      );
      return;
    }
    scheduleReconnect();
  }

  function connect() {
    if (disposed) return;
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    const previous = socket;
    socket = null;
    if (previous && previous.readyState <= 1) {
      try {
        previous.close();
      } catch (e) {
        /* ignore */
      }
    }
    let next;
    try {
      next = new WebSocket(wsUrl, ["tty"]);
    } catch (e) {
      showStatus("Не удалось открыть WebSocket: " + e.message);
      return;
    }
    socket = next;
    socket.binaryType = "arraybuffer";
    socket.addEventListener("open", onOpen);
    socket.addEventListener("message", onMessage);
    socket.addEventListener("close", onClose);
    // Во время автоповторов оставляем статус с номером попытки.
    if (reconnectAttempts === 0) showStatus("Подключение…");
  }

  window.addEventListener("online", reconnectNow);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) reconnectNow();
  });

  terminal.onData((data) => sendInput(data));
  terminal.onResize(({ cols, rows }) => sendResize(cols, rows));
  terminal.onTitleChange((title) => {
    if (title) document.title = title;
  });
  terminal.onBell(() => {
    // Команда, которая сейчас выполняется, уже пришлёт уведомление о
    // завершении (D-маркер); не дублируем его звонком.
    if (
      !commandStartAt &&
      performance.now() - lastCommandEndAt > 800 &&
      (document.hidden || !document.hasFocus())
    ) {
      const now = performance.now();
      if (now - lastBellNotifyAt > 1500) {
        lastBellNotifyAt = now;
        notifyParent({
          title: "Терминал · " + terminalLabel,
          body: "Звонок терминала",
          url: terminalNotificationUrl,
        });
      }
    }
  });

  window.addEventListener("beforeunload", () => {
    disposed = true;
    clearReconnectKey();
    clearStableTimer();
    if (reconnectTimer) clearTimeout(reconnectTimer);
    if (socket) {
      try {
        socket.close(1000);
      } catch (e) {
        /* ignore */
      }
    }
  });

  await refreshToken();
  connect();
}

boot().catch((error) => {
  console.error("[ghostty-web]", error);
  showStatus("Не удалось загрузить ghostty-web: " + (error && error.message ? error.message : error));
});
