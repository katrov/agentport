// agentport: буфер обмена терминала (OSC 52) для обоих клиентов — ghostty-web
// и ttyd/xterm.
//
// Запись в буфер выполняется сразу: так работает копирование из tmux и
// CLI-агентов. Чтение — только с согласия пользователя: запрос «ESC ] 52 ; c ; ?»
// может прислать любой вывод в терминале (cat файла, удалённый сервер по
// ssh), а ответ уходит программе как ввод.
import { encodeBase64, parseOsc52 } from "./term-core.js";

const READ_PROMPT_TIMEOUT_MS = 20000;

let readAlwaysAllowed = false;
let pendingPrompt = null;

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

export function writeClipboard(text) {
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(text).catch(() => fallbackCopy(text));
  } else {
    fallbackCopy(text);
  }
}

function canReadClipboard() {
  return !!(
    navigator.clipboard &&
    window.isSecureContext &&
    typeof navigator.clipboard.readText === "function"
  );
}

function promptButton(label, action) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = label;
  button.dataset.action = action;
  button.style.cssText =
    "padding:5px 10px;border:1px solid #3a3a42;border-radius:4px;" +
    "background:#1d1d22;color:#f6f7f9;font:inherit;cursor:pointer;";
  return button;
}

// Спрашивает, можно ли отдать программе содержимое буфера обмена. Фокус у
// терминала не забираем и на клавиши не реагируем: случайный Enter при наборе
// не должен выдать разрешение. Без ответа запрос отклоняется сам.
export function confirmClipboardRead() {
  if (readAlwaysAllowed) return Promise.resolve(true);
  if (pendingPrompt) return pendingPrompt;
  pendingPrompt = new Promise((resolve) => {
    const box = document.createElement("div");
    box.setAttribute("role", "alertdialog");
    box.setAttribute("aria-label", "Запрос буфера обмена");
    box.dataset.agentport = "clipboard-read";
    box.style.cssText =
      "position:fixed;left:50%;bottom:16px;transform:translateX(-50%);" +
      "z-index:2147483000;display:flex;flex-wrap:wrap;gap:8px;" +
      "align-items:center;justify-content:center;max-width:calc(100% - 24px);" +
      "box-sizing:border-box;padding:10px 12px;border:1px solid #3a3a42;" +
      "border-radius:6px;background:#26262b;color:#f6f7f9;" +
      "box-shadow:0 8px 24px rgba(0,0,0,.35);" +
      'font:13px/1.4 "JetBrains Mono","DejaVu Sans Mono",Menlo,monospace;';
    const label = document.createElement("span");
    label.textContent = "Программа в терминале запрашивает буфер обмена.";
    label.style.cssText = "flex:1 1 100%;text-align:center;";
    box.appendChild(label);

    let timer = null;
    const finish = (allowed) => {
      if (timer) clearTimeout(timer);
      box.remove();
      pendingPrompt = null;
      resolve(allowed);
    };
    const actions = [
      ["Разрешить", "allow"],
      ["Всегда в этой вкладке", "always"],
      ["Отклонить", "deny"],
    ];
    for (const [text, action] of actions) {
      const button = promptButton(text, action);
      button.addEventListener("click", () => {
        if (action === "always") readAlwaysAllowed = true;
        finish(action !== "deny");
      });
      box.appendChild(button);
    }
    // Клик по кнопке не должен уводить фокус из терминала.
    box.addEventListener("mousedown", (event) => event.preventDefault());
    timer = setTimeout(() => finish(false), READ_PROMPT_TIMEOUT_MS);
    document.body.appendChild(box);
  });
  return pendingPrompt;
}

// Обработчик тела OSC 52. reply(sequence) отправляет ответ программе как ввод.
export function createOsc52Handler(options) {
  const reply = options.reply;
  const confirmRead = options.confirmRead || confirmClipboardRead;
  return function handleOsc52(body) {
    const request = parseOsc52(body);
    if (request.type === "write") {
      writeClipboard(request.text);
      return;
    }
    if (request.type !== "read") return;
    const respond = (value) => {
      try {
        reply("\x1b]52;" + request.selection + ";" + encodeBase64(value) + "\x07");
      } catch (e) {
        /* ignore */
      }
    };
    if (!canReadClipboard()) {
      respond("");
      return;
    }
    Promise.resolve()
      .then(confirmRead)
      .then((allowed) => (allowed ? navigator.clipboard.readText() : ""))
      .then(respond, () => respond(""));
  };
}
