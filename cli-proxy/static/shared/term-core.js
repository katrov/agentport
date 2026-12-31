// agentport: общая логика терминальных клиентов — ghostty-web (Shell) и
// ttyd/xterm (агенты). Здесь только чистые функции без DOM, поэтому модуль
// проверяется под node: tests/js/term_core.test.mjs.

// ---------- значения по умолчанию ----------
// Совпадают с флагами ttyd в entrypoint.sh (за этим следит тест). ttyd
// присылает свои настройки после подключения; эти значения нужны, чтобы
// терминал выглядел так же до первого ответа сервера.
export const FONT_FAMILY =
  'JetBrains Mono, "DejaVu Sans Mono", Menlo, Monaco, Consolas, ' +
  '"Noto Color Emoji", "Apple Color Emoji", "Segoe UI Emoji", monospace';
export const FONT_SIZE = 15;
export const SCROLLBACK = 10000;
export const FONT_FACES = [
  '400 15px "JetBrains Mono"',
  '700 15px "JetBrains Mono"',
  'italic 400 15px "JetBrains Mono"',
  'italic 700 15px "JetBrains Mono"',
];
export const TERMINAL_THEME = {
  background: "#1d1d22",
  foreground: "#f6f7f9",
  cursor: "#93c84f",
  cursorAccent: "#1d1d22",
  selectionBackground: "#3d3d45",
  selectionForeground: "#f6f7f9",
};

// ---------- переход между prompt'ами ----------
// Prefix tmux по умолчанию C-b; привязки P/N заданы в tmux.conf.
export const TMUX_PREFIX = "\x02";

// Ctrl/Cmd+Shift+↑/↓ → последовательность для tmux, иначе пустая строка.
export function promptJumpSequence(event) {
  if (!event || !event.shiftKey || event.altKey) return "";
  if (!event.ctrlKey && !event.metaKey) return "";
  if (event.key === "ArrowUp") return TMUX_PREFIX + "P";
  if (event.key === "ArrowDown") return TMUX_PREFIX + "N";
  return "";
}

// ---------- base64 ↔ UTF-8 ----------
export function decodeBase64(payload) {
  try {
    const raw = atob(String(payload || "").replace(/\s+/g, ""));
    const bytes = Uint8Array.from(raw, (ch) => ch.charCodeAt(0));
    return new TextDecoder("utf-8").decode(bytes);
  } catch (e) {
    return "";
  }
}

export function encodeBase64(text) {
  try {
    const bytes = new TextEncoder().encode(String(text || ""));
    let binary = "";
    for (let i = 0; i < bytes.length; i++) {
      binary += String.fromCharCode(bytes[i]);
    }
    return btoa(binary);
  } catch (e) {
    return "";
  }
}

// ---------- наблюдатель OSC ----------
export const OSC52_PREFIX = [0x1b, 0x5d, 0x35, 0x32, 0x3b]; // ESC ] 52 ;
export const OSC133_PREFIX = [0x1b, 0x5d, 0x31, 0x33, 0x33, 0x3b]; // ESC ] 133 ;
// Буфер обмена может быть большим, маркеры команд — короткие.
export const OSC52_MAX_LENGTH = 1024 * 1024;
export const OSC133_MAX_LENGTH = 256;

function concatBytes(first, second) {
  const out = new Uint8Array(first.length + second.length);
  out.set(first, 0);
  out.set(second, first.length);
  return out;
}

function indexOfBytes(haystack, needle, from) {
  const last = haystack.length - needle.length;
  let i = haystack.indexOf(needle[0], from);
  outer: while (i >= 0 && i <= last) {
    for (let j = 1; j < needle.length; j++) {
      if (haystack[i + j] !== needle[j]) {
        i = haystack.indexOf(needle[0], i + 1);
        continue outer;
      }
    }
    return i;
  }
  return -1;
}

// Сколько байт в конце data (не раньше from) могут быть началом prefix.
function partialPrefixLength(data, prefix, from) {
  const max = Math.min(prefix.length - 1, data.length - from);
  for (let len = max; len > 0; len--) {
    let match = true;
    for (let j = 0; j < len; j++) {
      if (data[data.length - len + j] !== prefix[j]) {
        match = false;
        break;
      }
    }
    if (match) return len;
  }
  return 0;
}

// OSC-последовательность может прийти разорванной между WebSocket-кадрами.
// Наблюдатель только читает байты, не меняя поток, и вызывает handler с телом
// после префикса ESC ] <code> ;. Между кадрами хранится только необработанный
// остаток: уже разобранная последовательность второй раз не придёт, а тело
// длиннее maxLength отбрасывается, чтобы остаток не рос без конца.
export function createOscObserver(prefix, handler, options) {
  const maxLength =
    options && options.maxLength > 0 ? options.maxLength : OSC52_MAX_LENGTH;
  let tail = new Uint8Array(0);
  return function observe(chunk) {
    const data = tail.length ? concatBytes(tail, chunk) : chunk;
    let pos = 0;
    while (true) {
      const start = indexOfBytes(data, prefix, pos);
      if (start < 0) {
        const keep = partialPrefixLength(data, prefix, pos);
        tail = keep ? data.slice(data.length - keep) : new Uint8Array(0);
        return;
      }
      const bodyStart = start + prefix.length;
      const scanEnd = Math.min(data.length, bodyStart + maxLength + 1);
      let end = -1;
      let termLen = 0;
      let aborted = -1;
      let incomplete = false;
      for (let i = bodyStart; i < scanEnd; i++) {
        if (data[i] === 0x07) {
          end = i;
          termLen = 1;
          break;
        }
        if (data[i] !== 0x1b) continue;
        if (i + 1 >= data.length) {
          incomplete = true; // ESC в самом конце: ждём следующий байт
          break;
        }
        if (data[i + 1] === 0x5c) {
          end = i;
          termLen = 2;
        } else {
          aborted = i; // новая ESC-последовательность обрывает OSC
        }
        break;
      }
      if (end >= 0) {
        handler(data.subarray(bodyStart, end));
        pos = end + termLen;
        continue;
      }
      if (aborted >= 0) {
        pos = aborted;
        continue;
      }
      if (!incomplete && data.length - bodyStart > maxLength) {
        pos = bodyStart; // слишком длинное тело без завершения
        continue;
      }
      tail = data.slice(start);
      return;
    }
  };
}

// ---------- OSC 52 / OSC 133 ----------
// Тело OSC 52: "<selection>;<base64>" или "<selection>;?" (запрос чтения).
export function parseOsc52(body) {
  const text = String(body || "");
  const sep = text.indexOf(";");
  const selection = sep >= 0 ? text.slice(0, sep) : "c";
  const payload = sep >= 0 ? text.slice(sep + 1) : text;
  if (!payload) return { type: "none", selection, text: "" };
  if (payload === "?") return { type: "read", selection, text: "" };
  return { type: "write", selection, text: decodeBase64(payload) };
}

// Тело OSC 133: "A", "B", "C" или "D;<код>[;ms=<длительность>]".
export function parseOsc133(body) {
  const parts = String(body || "").split(";");
  const kind = parts[0].charAt(0);
  const result = { kind, status: 0, durationMs: null };
  if (kind !== "D") return result;
  const status = Number.parseInt(parts[1] || "0", 10);
  result.status = Number.isFinite(status) ? status : 0;
  for (let i = 2; i < parts.length; i++) {
    const match = /^ms=(\d+)$/.exec(parts[i]);
    if (match) result.durationMs = Number.parseInt(match[1], 10);
  }
  return result;
}

// ---------- уведомления ----------
// О быстрых командах не уведомляем: пользователь и так ждёт их результат.
export const NOTIFY_MIN_COMMAND_MS = 10000;

export function shouldNotifyCommand(state) {
  const min =
    typeof state.minDurationMs === "number"
      ? state.minDurationMs
      : NOTIFY_MIN_COMMAND_MS;
  if (!state.hidden && state.focused) return false;
  return state.durationMs >= min;
}

// ---------- переподключение ----------
export const RECONNECT_DELAYS_MS = [1000, 2000, 4000, 8000, 15000];
// Дольше не пытаемся сами: дальше подключение по Enter.
export const RECONNECT_GIVE_UP_MS = 10 * 60 * 1000;
// Соединение считается устойчивым, если прожило столько: счётчик попыток
// сбрасывается только тогда, иначе цикл «открылось — закрылось» шёл бы без пауз.
export const RECONNECT_STABLE_MS = 5000;

export function reconnectDelay(attempt) {
  const index = Math.max(0, Math.min(attempt | 0, RECONNECT_DELAYS_MS.length - 1));
  return RECONNECT_DELAYS_MS[index];
}

// ---------- мышь ----------
// Координаты ячейки (с 1) по смещению внутри canvas.
export function cellFromPoint(x, y, cellWidth, cellHeight, cols, rows) {
  if (!(cellWidth > 0) || !(cellHeight > 0)) return null;
  return {
    column: Math.max(1, Math.min(cols, Math.floor(x / cellWidth) + 1)),
    row: Math.max(1, Math.min(rows, Math.floor(y / cellHeight) + 1)),
  };
}

// Отчёт о событии мыши: SGR (режим 1006) или X10/legacy. Пустая строка, если
// событие нельзя закодировать (legacy не умеет координаты больше 223).
export function encodeMouse(report) {
  const modifiers = report.modifiers || 0;
  const motion = report.motion ? 32 : 0;
  if (report.sgr) {
    return (
      "\x1b[<" +
      (report.button + modifiers + motion) +
      ";" +
      report.column +
      ";" +
      report.row +
      (report.release ? "m" : "M")
    );
  }
  if (report.column > 223 || report.row > 223) return "";
  const code = report.release ? 3 + modifiers : report.button + modifiers + motion;
  return (
    "\x1b[M" +
    String.fromCharCode(32 + code) +
    String.fromCharCode(32 + report.column) +
    String.fromCharCode(32 + report.row)
  );
}

// Один «щелчок» колеса мыши в Chrome — 100 px; столько же прокрутки
// тачпадом считаем одним событием колеса для программы.
export const WHEEL_STEP_PX = 100;

// Приводит deltaY/deltaX события wheel к пикселям.
export function wheelDeltaPx(delta, deltaMode, pagePx) {
  if (!delta) return 0;
  if (deltaMode === 1) return (delta * WHEEL_STEP_PX) / 3; // строки: 3 за щелчок
  if (deltaMode === 2) return delta * (pagePx > 0 ? pagePx : WHEEL_STEP_PX * 5);
  return delta;
}

// Копит прокрутку в пикселях и отдаёт целое число событий колеса со знаком.
// eager: первое событие жеста (после паузы idleMs) сразу даёт один щелчок —
// так колесо мыши срабатывает без задержки, а тачпад, который шлёт десятки
// мелких событий, не улетает на сотни строк.
export function createWheelAccumulator(options) {
  const opts = options || {};
  const defaultStep = opts.stepPx > 0 ? opts.stepPx : WHEEL_STEP_PX;
  const idleMs = typeof opts.idleMs === "number" ? opts.idleMs : 200;
  const maxTicks = opts.maxTicks > 0 ? opts.maxTicks : 8;
  const eager = opts.eager !== false;
  let acc = 0;
  let lastAt = -Infinity;
  return {
    push(deltaPx, now, stepPx) {
      const step = stepPx > 0 ? stepPx : defaultStep;
      if (!deltaPx) return 0;
      const fresh = now - lastAt > idleMs;
      lastAt = now;
      if (fresh || (acc !== 0 && Math.sign(acc) !== Math.sign(deltaPx))) acc = 0;
      if (fresh && eager) return Math.sign(deltaPx);
      acc += deltaPx;
      let ticks = Math.trunc(acc / step) || 0; // без «-0»
      acc -= ticks * step;
      if (ticks > maxTicks) ticks = maxTicks;
      if (ticks < -maxTicks) ticks = -maxTicks;
      return ticks;
    },
    reset() {
      acc = 0;
      lastAt = -Infinity;
    },
  };
}
