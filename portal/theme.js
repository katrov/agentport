// agentport: тема интерфейса — тёмная, светлая или как в системе.
(function () {
  "use strict";
  function systemTheme() {
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches
      ? "light" : "dark";
  }
  function savedTheme() {
    try {
      return localStorage.getItem("agentport:theme") || "dark";
    } catch (e) {
      return "dark";
    }
  }
  function apply(theme) {
    const mode = theme === "light" || theme === "dark" ? theme : systemTheme();
    document.documentElement.dataset.theme = mode;
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", mode === "light" ? "#eee9dc" : "#26262b");
    const scheme = document.querySelector('meta[name="color-scheme"]');
    if (scheme) scheme.setAttribute("content", mode);
  }
  apply(savedTheme());
  window.addEventListener("storage", function (event) {
    if (event.key === "agentport:theme" || event.key === null) apply(savedTheme());
  });
  if (window.matchMedia) {
    const mq = window.matchMedia("(prefers-color-scheme: light)");
    const onChange = function () {
      const theme = savedTheme();
      if (theme !== "light" && theme !== "dark") apply(theme);
    };
    if (mq.addEventListener) mq.addEventListener("change", onChange);
    else if (mq.addListener) mq.addListener(onChange);
  }
  window.agentportTheme = {
    get: function () {
      try {
        const value = localStorage.getItem("agentport:theme") || "dark";
        return value === "light" || value === "dark" || value === "auto" ? value : "dark";
      } catch (e) { return "dark"; }
    },
    set: function (theme) {
      if (theme !== "light" && theme !== "dark" && theme !== "auto") theme = "dark";
      try { localStorage.setItem("agentport:theme", theme); } catch (e) { /* ignore */ }
      apply(theme);
    }
  };
})();
