#!/usr/bin/env node
// Общий браузер AgentPort для агентов: список вкладок и скриншот по CDP.
// Не требует Playwright и не запускает отдельный браузер.
"use strict";

const fs = require("fs");
const path = require("path");

const CDP = (process.env.BROWSER_CDP_URL || "http://127.0.0.1:9222").replace(/\/+$/, "");

function usage() {
  console.error(
    "usage: agentport-browser tabs [--json]\n" +
    "       agentport-browser screenshot [--out PATH] [--url SUBSTRING] [--title SUBSTRING] [--tab ID]\n" +
    "\n" +
    "BROWSER_CDP_URL=" + CDP
  );
}

function option(args, name) {
  const i = args.indexOf(name);
  if (i < 0) return "";
  return args[i + 1] || "";
}

function text(value) {
  return String(value == null ? "" : value).replace(/\s+/g, " ").trim();
}

async function targets() {
  let response;
  try {
    response = await fetch(CDP + "/json/list", {signal: AbortSignal.timeout(8000)});
  } catch (error) {
    throw new Error("общий браузер недоступен (" + CDP + "): " + error.message);
  }
  if (!response.ok) {
    throw new Error("CDP " + response.status + " при получении /json/list");
  }
  const list = await response.json();
  return (Array.isArray(list) ? list : [])
    .filter((tab) => tab && tab.type === "page" && tab.webSocketDebuggerUrl)
    .map((tab) => ({
      id: text(tab.id),
      title: text(tab.title),
      url: text(tab.url),
      ws: tab.webSocketDebuggerUrl,
    }));
}

function choose(tabs, args) {
  const id = option(args, "--tab");
  const url = option(args, "--url");
  const title = option(args, "--title");
  let found = tabs;
  if (id) found = found.filter((tab) => tab.id === id || tab.id.startsWith(id));
  if (url) found = found.filter((tab) => tab.url.includes(url));
  if (title) found = found.filter((tab) => tab.title.includes(title));
  if (!found.length) {
    throw new Error("вкладка не найдена; проверь `agentport-browser tabs`");
  }
  return found[0];
}

async function screenshot(tab) {
  return await new Promise((resolve, reject) => {
    const ws = new WebSocket(tab.ws);
    let timer;
    const finish = (error, data) => {
      clearTimeout(timer);
      try { ws.close(); } catch (e) { /* ignore */ }
      if (error) reject(error);
      else resolve(data);
    };
    timer = setTimeout(() => finish(new Error("таймаут CDP")), 15000);
    ws.onopen = () => {
      ws.send(JSON.stringify({id: 1, method: "Page.captureScreenshot",
                              params: {format: "png"}}));
    };
    ws.onmessage = (event) => {
      let message;
      try { message = JSON.parse(String(event.data)); } catch (e) { return; }
      if (message.id !== 1) return;
      if (message.error) finish(new Error(message.error.message || "ошибка CDP"));
      else finish(null, message.result && message.result.data);
    };
    ws.onerror = () => finish(new Error("ошибка WebSocket CDP"));
  });
}

async function main() {
  const [command, ...args] = process.argv.slice(2);
  if (!command || command === "help" || command === "--help" || command === "-h") {
    usage();
    return;
  }
  if (args.includes("--help") || args.includes("-h")) {
    usage();
    return;
  }
  if (command === "tabs") {
    const list = await targets();
    if (args.includes("--json")) {
      console.log(JSON.stringify(list.map(({id, title, url}) => ({id, title, url})), null, 2));
      return;
    }
    console.log(["ID", "TITLE", "URL"].join("\t"));
    for (const tab of list) console.log([tab.id, tab.title, tab.url].join("\t"));
    return;
  }
  if (command === "screenshot") {
    const selected = choose(await targets(), args);
    const out = path.resolve(option(args, "--out") || "/workspace/agentport-screenshot.png");
    const data = await screenshot(selected);
    if (!data) throw new Error("CDP не вернул изображение");
    fs.mkdirSync(path.dirname(out), {recursive: true});
    fs.writeFileSync(out, Buffer.from(data, "base64"));
    console.log(out);
    return;
  }
  throw new Error("неизвестная команда: " + command);
}

main().catch((error) => {
  console.error("agentport-browser: " + error.message);
  process.exitCode = 1;
});
