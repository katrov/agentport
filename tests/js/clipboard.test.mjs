// OSC 52: общий обработчик (cli-proxy/static/shared/clipboard.js) и его
// подключение к xterm.js в cli-proxy/static/clipboard.js.
// Запуск: node --test tests/js (или через tests/test_terminal_ux.py).
import assert from "node:assert/strict";
import fs from "node:fs";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const staticDir = new URL("../../cli-proxy/static/", import.meta.url);
const tick = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const base64 = (text) => Buffer.from(text, "utf8").toString("base64");

// Минимальный DOM: хватает, чтобы показать запрос и нажать его кнопки.
function fakeElement(tag) {
  return {
    tag,
    style: {},
    dataset: {},
    children: [],
    listeners: {},
    attributes: {},
    textContent: "",
    removed: false,
    setAttribute(name, value) { this.attributes[name] = value; },
    addEventListener(type, cb) { (this.listeners[type] ||= []).push(cb); },
    appendChild(child) { this.children.push(child); return child; },
    remove() { this.removed = true; },
    focus() {},
    select() {},
    click() { for (const cb of this.listeners.click || []) cb({ preventDefault() {} }); },
  };
}

const state = { copied: [], clipboardText: "clip", reads: 0, body: [] };

globalThis.window = globalThis;
globalThis.isSecureContext = true;
globalThis.document = {
  createElement: fakeElement,
  body: { appendChild(el) { state.body.push(el); return el; } },
  execCommand() {},
  currentScript: { src: new URL("clipboard.js", staticDir).href },
};
Object.defineProperty(globalThis, "navigator", {
  value: {
    clipboard: {
      writeText(text) { state.copied.push(text); return Promise.resolve(); },
      readText() { state.reads += 1; return Promise.resolve(state.clipboardText); },
    },
  },
  configurable: true,
});

const shared = await import(new URL("shared/clipboard.js", staticDir).href);

function openPrompt() {
  return state.body.filter(
    (el) => el.dataset.agentport === "clipboard-read" && !el.removed,
  );
}

function pressPrompt(action) {
  const prompts = openPrompt();
  assert.equal(prompts.length, 1, "exactly one clipboard prompt is open");
  const button = prompts[0].children.find((el) => el.dataset.action === action);
  assert.ok(button, "button " + action);
  button.click();
}

test("write request goes to the browser clipboard without a prompt", async () => {
  const replies = [];
  const handle = shared.createOsc52Handler({ reply: (seq) => replies.push(seq) });
  handle("c;" + base64("Привет"));
  await tick(10);
  assert.deepEqual(state.copied, ["Привет"]);
  assert.equal(openPrompt().length, 0);
  assert.deepEqual(replies, []);
});

test("read request waits for the user and is answered empty on deny", async () => {
  const replies = [];
  const handle = shared.createOsc52Handler({ reply: (seq) => replies.push(seq) });
  state.reads = 0;
  handle("c;?");
  await tick(10);
  assert.deepEqual(replies, [], "nothing is sent before the user answers");
  assert.equal(state.reads, 0, "clipboard is not read before the user answers");
  pressPrompt("deny");
  await tick(10);
  assert.deepEqual(replies, ["\x1b]52;c;\x07"]);
  assert.equal(state.reads, 0);
  assert.equal(openPrompt().length, 0);
});

test("several read requests share one prompt", async () => {
  const replies = [];
  const handle = shared.createOsc52Handler({ reply: (seq) => replies.push(seq) });
  handle("c;?");
  handle("p;?");
  await tick(10);
  pressPrompt("allow");
  await tick(10);
  assert.deepEqual(replies.sort(), ["\x1b]52;c;Y2xpcA==\x07", "\x1b]52;p;Y2xpcA==\x07"]);
});

test("allow is for one request; the next one asks again", async () => {
  const replies = [];
  const handle = shared.createOsc52Handler({ reply: (seq) => replies.push(seq) });
  handle("c;?");
  await tick(10);
  pressPrompt("allow");
  await tick(10);
  assert.deepEqual(replies, ["\x1b]52;c;Y2xpcA==\x07"]);
  handle("c;?");
  await tick(10);
  assert.equal(openPrompt().length, 1, "asked again");
  assert.equal(replies.length, 1);
  pressPrompt("deny");
  await tick(10);
  assert.deepEqual(replies, ["\x1b]52;c;Y2xpcA==\x07", "\x1b]52;c;\x07"]);
});

test("injected confirmRead decides without DOM", async () => {
  const replies = [];
  const handle = shared.createOsc52Handler({
    reply: (seq) => replies.push(seq),
    confirmRead: () => false,
  });
  handle("c;?");
  await tick(10);
  assert.deepEqual(replies, ["\x1b]52;c;\x07"]);
  assert.equal(openPrompt().length, 0);
});

test("xterm bridge (static/clipboard.js) registers OSC 52 on window.term", async () => {
  let handler = null;
  const input = [];
  globalThis.term = {
    parser: { registerOscHandler(id, cb) { assert.equal(id, 52); handler = cb; } },
    input(data, wasUserInput) { input.push([data, wasUserInput]); },
  };
  const source = fs.readFileSync(fileURLToPath(new URL("clipboard.js", staticDir)), "utf8");
  // Классический скрипт: выполняем как есть, import() внутри него
  // разрешается относительно document.currentScript.src.
  const run = new Function("importModule", source.replace(/\bimport\(/g, "importModule("));
  run((url) => import(url));
  for (let i = 0; i < 50 && !handler; i++) await tick(20);
  assert.ok(handler, "OSC 52 handler registered");

  state.copied.length = 0;
  assert.equal(handler("c;" + base64("из tmux")), true);
  await tick(10);
  assert.deepEqual(state.copied, ["из tmux"]);

  assert.equal(handler("c;?"), true);
  await tick(10);
  assert.deepEqual(input, [], "no reply before the user answers");
  pressPrompt("allow");
  await tick(10);
  assert.deepEqual(input, [["\x1b]52;c;Y2xpcA==\x07", false]]);
});

test("«always in this tab» stops asking", async () => {
  // Последним: разрешение действует до перезагрузки страницы (модуля).
  const replies = [];
  const handle = shared.createOsc52Handler({ reply: (seq) => replies.push(seq) });
  handle("c;?");
  await tick(10);
  pressPrompt("always");
  await tick(10);
  handle("c;?");
  await tick(10);
  assert.equal(openPrompt().length, 0);
  assert.deepEqual(replies, ["\x1b]52;c;Y2xpcA==\x07", "\x1b]52;c;Y2xpcA==\x07"]);
});
