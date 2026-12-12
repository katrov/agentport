// Отправляет одно Web Push-уведомление.
// Вход: JSON на stdin { subscription, payload, publicKey, privateKey, subject }.
// Код выхода: 0 — отправлено, 2 — подписка мертва (404/410), 1 — прочая ошибка.
const webpush = require("web-push");

let raw = "";
process.stdin.on("data", (chunk) => { raw += chunk; });
process.stdin.on("end", async () => {
  let msg;
  try {
    msg = JSON.parse(raw);
  } catch (e) {
    process.exit(1);
  }
  try {
    webpush.setVapidDetails(
      msg.subject || "mailto:agentport@localhost",
      msg.publicKey,
      msg.privateKey
    );
    await webpush.sendNotification(msg.subscription, JSON.stringify(msg.payload));
    process.exit(0);
  } catch (error) {
    const code = error && error.statusCode;
    process.exit(code === 404 || code === 410 ? 2 : 1);
  }
});
