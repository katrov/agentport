// agentport: OSC 52 clipboard bridge for the ttyd terminal.
//
// ttyd 1.7.7 does not register an OSC 52 handler in xterm.js. Without it,
// tmux (`set-clipboard on`) and Grok Build (/copy, Ctrl+O, ...) emit
// OSC 52 clipboard writes that the web terminal silently drops. The handling
// itself (write, and read only after the user confirms) lives in
// shared/clipboard.js and is the same for the ghostty-web Shell client; this
// file only connects it to xterm.js.
(function () {
  "use strict";

  // Скрипт подключается обычным <script defer>, поэтому общий модуль берём
  // динамическим import() относительно собственного адреса.
  var scriptUrl =
    (document.currentScript && document.currentScript.src) ||
    window.location.origin + "/static/clipboard.js";
  var moduleUrl = new URL("shared/clipboard.js", scriptUrl).href;

  function install(term, shared) {
    if (!term || !term.parser || typeof term.parser.registerOscHandler !== "function") {
      return false;
    }
    var handle = shared.createOsc52Handler({
      // Reply on stdin so the TUI can paste from the browser clipboard.
      reply: function (sequence) {
        if (typeof term.input === "function") term.input(sequence, false);
      },
    });
    term.parser.registerOscHandler(52, function (data) {
      handle(String(data || ""));
      return true;
    });
    return true;
  }

  import(moduleUrl).then(function (shared) {
    var tries = 0;
    (function waitForTerm() {
      if (window.term && install(window.term, shared)) return;
      if (tries++ < 200) window.setTimeout(waitForTerm, 50);
    })();
  }).catch(function (error) {
    console.error("[agentport] clipboard bridge failed to load", error);
  });
})();
