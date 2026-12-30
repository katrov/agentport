// agentport: экспериментальный терминал на ghostty-web.
//
// Страница работает рядом с основным ttyd-клиентом и использует тот же
// backend: WebSocket ttyd (/ws), токен (/token) и tmux-сессии. ttyd остаётся
// точкой входа для ?arg=shell&arg=<сессия>, поэтому открыть можно любую
// существующую сессию, а не только новый shell.
import { Ghostty, FitAddon, Terminal } from "./ghostty-web.js";

const FONT_FAMILY =
  'JetBrains Mono, "DejaVu Sans Mono", Menlo, Monaco, Consolas, ' +
  '"Noto Color Emoji", "Apple Color Emoji", "Segoe UI Emoji", monospace';
const TERMINAL_THEME = {
  background: "#1d1d22",
  foreground: "#f6f7f9",
  cursor: "#93c84f",
  cursorAccent: "#1d1d22",
  selectionBackground: "#3d3d45",
  selectionForeground: "#f6f7f9",
};
const FONT_FACES = [
  '400 15px "JetBrains Mono"',
  '700 15px "JetBrains Mono"',
  'italic 400 15px "JetBrains Mono"',
  'italic 700 15px "JetBrains Mono"',
];
const FLOW_CONTROL = { limit: 100000, highWater: 10, lowWater: 4 };
const OSC52_PREFIX = [0x1b, 0x5d, 0x35, 0x32, 0x3b];
const OSC133_PREFIX = [0x1b, 0x5d, 0x31, 0x33, 0x33, 0x3b];

const statusEl = document.getElementById("ghostty-status");
const commandEl = document.getElementById("ghostty-command");
const menuEl = document.getElementById("ghostty-menu");
const menuCopyEl = document.getElementById("ghostty-menu-copy");
const menuPasteEl = document.getElementById("ghostty-menu-paste");
const menuSelectEl = document.getElementById("ghostty-menu-select");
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

function concatBytes(first, second) {
  const out = new Uint8Array(first.length + second.length);
  out.set(first, 0);
  out.set(second, first.length);
  return out;
}

function indexOfBytes(haystack, needle, from) {
  outer: for (let i = from; i <= haystack.length - needle.length; i++) {
    for (let j = 0; j < needle.length; j++) {
      if (haystack[i + j] !== needle[j]) continue outer;
    }
    return i;
  }
  return -1;
}

// OSC-последовательность может прийти разорванной между WebSocket-кадрами.
// Наблюдатель только читает байты, не меняя поток, и вызывает handler с телом
// после префикса ESC ] <code> ;.
function createOscObserver(prefix, handler) {
  let tail = new Uint8Array(0);
  return function observe(chunk) {
    const data = tail.length ? concatBytes(tail, chunk) : chunk;
    let pos = 0;
    while (true) {
      const start = indexOfBytes(data, prefix, pos);
      if (start < 0) {
        tail = data.slice(Math.max(0, data.length - 16));
        return;
      }
      let end = -1;
      let termLen = 0;
      for (let i = start + prefix.length; i < data.length; i++) {
        if (data[i] === 0x07) {
          end = i;
          termLen = 1;
          break;
        }
        if (data[i] === 0x1b && data[i + 1] === 0x5c) {
          end = i;
          termLen = 2;
          break;
        }
      }
      if (end < 0) {
        tail = data.slice(start);
        return;
      }
      handler(data.subarray(start + prefix.length, end));
      pos = end + termLen;
    }
  };
}

function decodeBase64(payload) {
  try {
    const raw = atob(String(payload || "").replace(/\s+/g, ""));
    const bytes = Uint8Array.from(raw, (ch) => ch.charCodeAt(0));
    return new TextDecoder("utf-8").decode(bytes);
  } catch (e) {
    return "";
  }
}

function encodeBase64(text) {
  try {
    const bytes = new TextEncoder().encode(String(text || ""));
    let binary = "";
    bytes.forEach((byte) => {
      binary += String.fromCharCode(byte);
    });
    return btoa(binary);
  } catch (e) {
    return "";
  }
}

function fallbackCopy(text) {
  try {
    const area = document.createElement("textarea");
    area.value = text;
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.focus();
    area.select();
    document.execCommand("copy");
    area.remove();
  } catch (e) {
    /* следующая попытка clipboard API может сработать */
  }
}

function writeClipboard(text) {
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(text).catch(() => fallbackCopy(text));
  } else {
    fallbackCopy(text);
  }
}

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
    fontSize: 15,
    fontFamily: FONT_FAMILY,
    cursorBlink: true,
    cursorStyle: "block",
    scrollback: 10000,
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

  function cellPosition(event) {
    const renderer = terminal.renderer;
    const canvas = terminalEl.querySelector("canvas");
    if (!renderer || !canvas) return null;
    const metrics =
      typeof renderer.getMetrics === "function"
        ? renderer.getMetrics()
        : { width: renderer.charWidth, height: renderer.charHeight };
    const width = (metrics && metrics.width) || renderer.charWidth;
    const height = (metrics && metrics.height) || renderer.charHeight;
    if (!width || !height) return null;
    const rect = canvas.getBoundingClientRect();
    const column = Math.max(
      1,
      Math.min(
        terminal.cols,
        Math.floor((event.clientX - rect.left) / width) + 1,
      ),
    );
    const row = Math.max(
      1,
      Math.min(
        terminal.rows,
        Math.floor((event.clientY - rect.top) / height) + 1,
      ),
    );
    return { column, row };
  }

  function mouseModifiers(event) {
    return (event.altKey ? 8 : 0) | (event.ctrlKey ? 16 : 0);
  }

  function sendMouse(button, column, row, release, motion, event) {
    const modifiers = mouseModifiers(event);
    if (wasmMode(1006)) {
      const code = button + modifiers + (motion ? 32 : 0);
      sendInput(
        "\x1b[<" +
          code +
          ";" +
          column +
          ";" +
          row +
          (release ? "m" : "M"),
      );
      return;
    }
    // X10/legacy-кодирование: три байта после ESC [ M.
    let code = button + modifiers + (motion ? 32 : 0);
    if (release) code = 3 + modifiers;
    if (column > 223 || row > 223) return;
    sendInput(
      "\x1b[M" +
        String.fromCharCode(32 + code) +
        String.fromCharCode(32 + column) +
        String.fromCharCode(32 + row),
    );
  }

  function mouseTrackingRuns(event) {
    // Shift в обычных терминалах оставляет локальное выделение текста.
    if (event.shiftKey) return false;
    return !!(terminal.wasmTerm && terminal.wasmTerm.hasMouseTracking());
  }

  function mouseInside(event) {
    return !!(event.target && terminalEl.contains(event.target));
  }

  let mouseButton = -1;

  function hideContextMenu() {
    if (menuEl) menuEl.hidden = true;
  }

  function showContextMenu(clientX, clientY) {
    if (!menuEl) return;
    if (menuCopyEl) menuCopyEl.disabled = !terminal.getSelection();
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
      hideContextMenu();
      terminal.focus();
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

  window.addEventListener(
    "wheel",
    (event) => {
      if (!mouseInside(event) || !mouseTrackingRuns(event)) return;
      const pos = cellPosition(event);
      if (!pos) return;
      let button = 0;
      if (event.deltaY < 0) button = 64;
      else if (event.deltaY > 0) button = 65;
      else if (event.deltaX < 0) button = 66;
      else if (event.deltaX > 0) button = 67;
      else return;
      sendMouse(button, pos.column, pos.row, false, false, event);
      event.preventDefault();
      event.stopImmediatePropagation();
    },
    { capture: true, passive: false },
  );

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
      if (!event.shiftKey || (!event.ctrlKey && !event.metaKey) || event.altKey) return;
      if (!terminalEl.contains(event.target)) return;
      if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
      event.preventDefault();
      event.stopImmediatePropagation();
      sendInput(event.key === "ArrowUp" ? "\x02P" : "\x02N");
    },
    true,
  );

  const encoder = new TextEncoder();
  const decoder = new TextDecoder();
  let socket = null;
  let token = tokenOverride !== null ? tokenOverride : "";
  let opened = false;
  let disposed = false;
  let doReconnect = true;
  let reconnectTimer = null;
  let reconnectKeySub = null;
  let written = 0;
  let pending = 0;
  let bellTimer = null;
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

  function handleOsc52(bodyBytes) {
    const text = decoder.decode(bodyBytes);
    const sep = text.indexOf(";");
    const selection = sep >= 0 ? text.slice(0, sep) : "c";
    const payload = sep >= 0 ? text.slice(sep + 1) : text;
    if (!payload) return;
    if (payload === "?") {
      const respond = (value) => {
        try {
          terminal.input(
            "\x1b]52;" + selection + ";" + encodeBase64(value) + "\x07",
            true,
          );
        } catch (e) {
          /* ignore */
        }
      };
      if (
        navigator.clipboard &&
        window.isSecureContext &&
        navigator.clipboard.readText
      ) {
        navigator.clipboard.readText().then(respond).catch(() => respond(""));
      } else {
        respond("");
      }
      return;
    }
    writeClipboard(decodeBase64(payload));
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
    const kind = text.charAt(0);
    if (kind === "A" || kind === "B") return;
    if (kind === "C") {
      commandStartAt = now;
      hideCommandStatus();
      return;
    }
    if (kind !== "D") return;
    const parts = text.split(";");
    const parsed = Number.parseInt(parts[1] || "0", 10);
    const code = Number.isFinite(parsed) ? parsed : 0;
    const duration = commandStartAt ? Math.max(0, now - commandStartAt) : 0;
    commandStartAt = 0;
    lastCommandEndAt = now;
    window.__agentportLastCommand = { status: code, duration };
    showCommandStatus(code, duration);
    if (document.hidden || !document.hasFocus()) {
      notifyParent({
        title: "Терминал · " + terminalLabel,
        body:
          "Команда завершилась (код " +
          code +
          ")" +
          (duration >= 200 ? " за " + (duration / 1000).toFixed(1) + " с" : ""),
        url: terminalNotificationUrl,
      });
    }
  }

  const observeOsc52 = createOscObserver(OSC52_PREFIX, handleOsc52);
  const observeOsc133 = createOscObserver(OSC133_PREFIX, handleOsc133);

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

  function onOpen() {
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
    doReconnect = true;
    terminal.focus();
  }

  function scheduleReconnect() {
    if (reconnectTimer) return;
    reconnectTimer = setTimeout(() => {
      reconnectTimer = null;
      refreshToken().then(connect);
    }, 1000);
  }

  function onClose(event) {
    if (disposed) return;
    if (event.code !== 1000 && doReconnect) {
      showStatus("Соединение потеряно — переподключаюсь…");
      scheduleReconnect();
      return;
    }
    showStatus("Соединение закрыто. Нажмите Enter для переподключения.");
    clearReconnectKey();
    reconnectKeySub = terminal.onKey((keyEvent) => {
      if (!keyEvent.domEvent || keyEvent.domEvent.key !== "Enter") return;
      clearReconnectKey();
      showStatus("Подключение…");
      refreshToken().then(connect);
    });
  }

  function onError() {
    doReconnect = false;
  }

  function connect() {
    if (disposed) return;
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    if (socket && socket.readyState <= 1) {
      try {
        socket.close();
      } catch (e) {
        /* ignore */
      }
    }
    try {
      socket = new WebSocket(wsUrl, ["tty"]);
    } catch (e) {
      showStatus("Не удалось открыть WebSocket: " + e.message);
      return;
    }
    socket.binaryType = "arraybuffer";
    socket.addEventListener("open", onOpen);
    socket.addEventListener("message", onMessage);
    socket.addEventListener("close", onClose);
    socket.addEventListener("error", onError);
    showStatus("Подключение…");
  }

  terminal.onData((data) => sendInput(data));
  terminal.onResize(({ cols, rows }) => sendResize(cols, rows));
  terminal.onTitleChange((title) => {
    if (title) document.title = title;
  });
  terminal.onBell(() => {
    document.body.classList.add("bell");
    if (bellTimer) clearTimeout(bellTimer);
    bellTimer = setTimeout(() => {
      document.body.classList.remove("bell");
      bellTimer = null;
    }, 120);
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
