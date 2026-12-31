// Логика терминальных клиентов из cli-proxy/static/shared/term-core.js.
// Запуск: node --test tests/js (или через tests/test_terminal_ux.py).
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  NOTIFY_MIN_COMMAND_MS,
  OSC133_PREFIX,
  OSC52_PREFIX,
  RECONNECT_DELAYS_MS,
  WHEEL_STEP_PX,
  cellFromPoint,
  createOscObserver,
  createWheelAccumulator,
  decodeBase64,
  encodeBase64,
  encodeMouse,
  parseOsc133,
  parseOsc52,
  promptJumpSequence,
  reconnectDelay,
  shouldNotifyCommand,
  wheelDeltaPx,
} from "../../cli-proxy/static/shared/term-core.js";

const bytes = (text) => new TextEncoder().encode(text);

function observe133(options) {
  const seen = [];
  const observer = createOscObserver(
    OSC133_PREFIX,
    (body) => seen.push(new TextDecoder().decode(body)),
    options,
  );
  return { seen, feed: (text) => observer(bytes(text)) };
}

test("OSC observer: sequences in one frame, BEL and ST terminators", () => {
  const { seen, feed } = observe133();
  feed("out\x1b]133;D;0\x07\x1b]133;A\x1b\\prompt\x1b]133;B\x07");
  assert.deepEqual(seen, ["D;0", "A", "B"]);
});

test("OSC observer: a marker at the end of a frame is delivered once", () => {
  // Регрессия: после `sleep 5` кадр заканчивается маркером C. Раньше он
  // попадал в остаток и приходил второй раз со следующим кадром — отсчёт
  // длительности команды сбрасывался на момент её завершения.
  const { seen, feed } = observe133();
  feed("sleep 5\r\n\x1b]133;C\x07");
  feed("\x1b]133;D;0\x07\x1b]133;A\x07 prompt text long enough here");
  assert.deepEqual(seen, ["C", "D;0", "A"]);
});

test("OSC observer: sequence split at every possible byte", () => {
  const stream = "a\x1b]133;D;7;ms=1234\x07b\x1b]133;A\x1b\\c";
  for (let cut = 1; cut < stream.length; cut++) {
    const { seen, feed } = observe133();
    feed(stream.slice(0, cut));
    feed(stream.slice(cut));
    assert.deepEqual(seen, ["D;7;ms=1234", "A"], "cut at " + cut);
  }
});

test("OSC observer: byte-by-byte stream", () => {
  const { seen, feed } = observe133();
  for (const ch of "x\x1b]133;C\x07y\x1b]133;D;1\x1b\\z") feed(ch);
  assert.deepEqual(seen, ["C", "D;1"]);
});

test("OSC observer: another escape sequence aborts an unterminated OSC", () => {
  const { seen, feed } = observe133();
  feed("\x1b]133;C\x1b[0m text \x07 \x1b]133;D;0\x07");
  assert.deepEqual(seen, ["D;0"]);
});

test("OSC observer: body longer than the limit is dropped, stream goes on", () => {
  const { seen, feed } = observe133({ maxLength: 16 });
  feed("\x1b]133;" + "x".repeat(10));
  feed("x".repeat(100)); // завершения всё нет: остаток не должен расти
  feed("\x07tail\x1b]133;A\x07");
  assert.deepEqual(seen, ["A"]);
});

test("OSC observer: body exactly at the limit still arrives", () => {
  const { seen, feed } = observe133({ maxLength: 8 });
  feed("\x1b]133;12345678\x07");
  assert.deepEqual(seen, ["12345678"]);
});

test("OSC observer: OSC 52 payload split across frames", () => {
  const seen = [];
  const observer = createOscObserver(OSC52_PREFIX, (body) =>
    seen.push(new TextDecoder().decode(body)),
  );
  const payload = encodeBase64("Привет, буфер");
  observer(bytes("\x1b]52;c;" + payload.slice(0, 5)));
  observer(bytes(payload.slice(5) + "\x07"));
  assert.equal(seen.length, 1);
  assert.deepEqual(parseOsc52(seen[0]), {
    type: "write",
    selection: "c",
    text: "Привет, буфер",
  });
});

test("base64 round trip keeps UTF-8", () => {
  assert.equal(decodeBase64(encodeBase64("Привет 👋")), "Привет 👋");
  assert.equal(decodeBase64("not base64 !!!"), "");
});

test("parseOsc52: write, read query, empty", () => {
  assert.equal(parseOsc52("c;?").type, "read");
  assert.equal(parseOsc52("p;?").selection, "p");
  assert.equal(parseOsc52("c;").type, "none");
  assert.deepEqual(parseOsc52("Y2xpcA=="), {
    type: "write",
    selection: "c",
    text: "clip",
  });
});

test("parseOsc133: kinds, exit status and bash-reported duration", () => {
  assert.deepEqual(parseOsc133("C"), { kind: "C", status: 0, durationMs: null });
  assert.deepEqual(parseOsc133("D;130"), {
    kind: "D",
    status: 130,
    durationMs: null,
  });
  assert.deepEqual(parseOsc133("D;1;ms=15000"), {
    kind: "D",
    status: 1,
    durationMs: 15000,
  });
  assert.deepEqual(parseOsc133("D"), { kind: "D", status: 0, durationMs: null });
  assert.equal(parseOsc133("D;0;ms=abc").durationMs, null);
});

test("notifications: only long commands finished in the background", () => {
  const long = NOTIFY_MIN_COMMAND_MS;
  assert.equal(shouldNotifyCommand({ durationMs: long, hidden: true, focused: false }), true);
  assert.equal(shouldNotifyCommand({ durationMs: long, hidden: false, focused: false }), true);
  assert.equal(shouldNotifyCommand({ durationMs: long, hidden: false, focused: true }), false);
  assert.equal(shouldNotifyCommand({ durationMs: long - 1, hidden: true, focused: false }), false);
  assert.equal(shouldNotifyCommand({ durationMs: 0, hidden: true, focused: false }), false);
});

test("reconnect: growing delay with a cap", () => {
  const delays = [0, 1, 2, 3, 4, 5, 50].map(reconnectDelay);
  assert.deepEqual(delays, [1000, 2000, 4000, 8000, 15000, 15000, 15000]);
  assert.equal(reconnectDelay(-3), RECONNECT_DELAYS_MS[0]);
});

test("prompt jump: Ctrl/Cmd+Shift+arrows only", () => {
  const key = (extra) => ({ key: "ArrowUp", shiftKey: true, ctrlKey: true, ...extra });
  assert.equal(promptJumpSequence(key()), "\x02P");
  assert.equal(promptJumpSequence(key({ key: "ArrowDown" })), "\x02N");
  assert.equal(promptJumpSequence(key({ ctrlKey: false, metaKey: true })), "\x02P");
  assert.equal(promptJumpSequence(key({ shiftKey: false })), "");
  assert.equal(promptJumpSequence(key({ altKey: true })), "");
  assert.equal(promptJumpSequence(key({ ctrlKey: false })), "");
  assert.equal(promptJumpSequence(key({ key: "ArrowLeft" })), "");
});

test("mouse: cell from a point is 1-based and clamped", () => {
  assert.deepEqual(cellFromPoint(0, 0, 9, 18, 80, 24), { column: 1, row: 1 });
  assert.deepEqual(cellFromPoint(9, 18, 9, 18, 80, 24), { column: 2, row: 2 });
  assert.deepEqual(cellFromPoint(-5, 9999, 9, 18, 80, 24), { column: 1, row: 24 });
  assert.equal(cellFromPoint(1, 1, 0, 18, 80, 24), null);
});

test("mouse: SGR and legacy reports", () => {
  const at = { column: 10, row: 5 };
  assert.equal(encodeMouse({ ...at, button: 0, sgr: true }), "\x1b[<0;10;5M");
  assert.equal(encodeMouse({ ...at, button: 0, release: true, sgr: true }), "\x1b[<0;10;5m");
  assert.equal(encodeMouse({ ...at, button: 2, sgr: true }), "\x1b[<2;10;5M");
  assert.equal(encodeMouse({ ...at, button: 0, motion: true, modifiers: 16, sgr: true }), "\x1b[<48;10;5M");
  assert.equal(encodeMouse({ ...at, button: 64, sgr: true }), "\x1b[<64;10;5M");
  assert.equal(encodeMouse({ ...at, button: 0 }), "\x1b[M *%");
  assert.equal(encodeMouse({ ...at, button: 0, release: true }), "\x1b[M#*%");
  assert.equal(encodeMouse({ column: 300, row: 5, button: 0 }), "");
  assert.equal(encodeMouse({ column: 300, row: 5, button: 0, sgr: true }), "\x1b[<0;300;5M");
});

test("wheel: delta units are converted to pixels", () => {
  assert.equal(wheelDeltaPx(120, 0, 400), 120);
  assert.equal(wheelDeltaPx(3, 1, 400), WHEEL_STEP_PX); // 3 строки = один щелчок
  assert.equal(wheelDeltaPx(-1, 2, 400), -400);
  assert.equal(wheelDeltaPx(0, 0, 400), 0);
});

test("wheel: every mouse notch is one event, slow or fast", () => {
  const wheel = createWheelAccumulator({ stepPx: WHEEL_STEP_PX });
  // Медленно: паузы длиннее idleMs.
  assert.equal(wheel.push(100, 0), 1);
  assert.equal(wheel.push(100, 1000), 1);
  assert.equal(wheel.push(-100, 2000), -1);
  // Быстро: 10 щелчков подряд через 30 мс.
  let total = 0;
  for (let i = 0; i < 10; i++) total += wheel.push(100, 5000 + i * 30);
  assert.equal(total, 10);
});

test("wheel: a trackpad gesture of many small events is not a flood", () => {
  const wheel = createWheelAccumulator({ stepPx: WHEEL_STEP_PX });
  // 60 событий по 10 px за секунду = 600 px. Раньше это было 60 событий
  // колеса (300 строк в tmux), теперь — первое сразу и по одному на 100 px.
  let total = 0;
  for (let i = 0; i < 60; i++) total += wheel.push(10, i * 16);
  assert.equal(total, 6);
});

test("wheel: direction change and limits", () => {
  const wheel = createWheelAccumulator({ stepPx: 100, maxTicks: 3 });
  wheel.push(10, 0); // первое событие жеста
  assert.equal(wheel.push(90, 10), 0);
  assert.equal(wheel.push(-90, 20), 0); // накопленное «вниз» сброшено
  assert.equal(wheel.push(-20, 30), -1);
  assert.equal(wheel.push(5000, 40), 3); // не больше maxTicks за событие
});

test("wheel: touch mode has no eager tick and takes the step per call", () => {
  const touch = createWheelAccumulator({ eager: false, idleMs: Infinity });
  assert.equal(touch.push(40, 0, 90), 0);
  assert.equal(touch.push(40, 500, 90), 0);
  assert.equal(touch.push(40, 9000, 90), 1); // 120 px при шаге 90
  touch.reset();
  assert.equal(touch.push(-89, 9001, 90), 0);
  assert.equal(touch.push(-1, 9002, 90), -1);
});
