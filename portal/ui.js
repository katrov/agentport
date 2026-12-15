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
})();
