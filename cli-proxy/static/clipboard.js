// agentport: OSC 52 clipboard bridge for the ttyd terminal.
//
// ttyd 1.7.7 does not register an OSC 52 handler in xterm.js. Without it,
// tmux (`set-clipboard on`) and Grok Build (/copy, Ctrl+O, ...) emit
// OSC 52 clipboard writes that the web terminal silently drops. Handle both
// writes and read requests and forward them to the browser clipboard.
(function () {
  "use strict";

  function decodeBase64(payload) {
    try {
      var raw = atob(String(payload || "").replace(/\s+/g, ""));
      if (window.TextDecoder) {
        var bytes = Uint8Array.from(raw, function (ch) { return ch.charCodeAt(0); });
        return new TextDecoder("utf-8").decode(bytes);
      }
      return decodeURIComponent(escape(raw));
    } catch (e) {
      return "";
    }
  }

  function encodeBase64(text) {
    try {
      var bytes = new TextEncoder().encode(String(text || ""));
      var binary = "";
      bytes.forEach(function (b) { binary += String.fromCharCode(b); });
      return btoa(binary);
    } catch (e) {
      return "";
    }
  }

  function fallbackCopy(text) {
    try {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.focus();
      ta.select();
      document.execCommand("copy");
      ta.remove();
    } catch (e) {
      /* the next clipboard write may still work */
    }
  }

  function writeClipboard(text) {
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).catch(function () { fallbackCopy(text); });
    } else {
      fallbackCopy(text);
    }
  }

  function install(term) {
    if (!term || !term.parser || typeof term.parser.registerOscHandler !== "function") {
      return false;
    }
    term.parser.registerOscHandler(52, function (data) {
      var text = String(data || "");
      var sep = text.indexOf(";");
      var selection = sep >= 0 ? text.slice(0, sep) : "c";
      var payload = sep >= 0 ? text.slice(sep + 1) : text;
      if (!payload) return true;
      if (payload === "?") {
        // Clipboard read query: reply on stdin so the TUI can paste from the
        // browser clipboard. If reading is denied, answer with an empty value.
        var respond = function (value) {
          if (typeof term.input !== "function") return;
          try {
            term.input("\x1b]52;" + selection + ";" + encodeBase64(value) + "\x07", false);
          } catch (e) {
            /* ignore */
          }
        };
        if (navigator.clipboard && window.isSecureContext && navigator.clipboard.readText) {
          navigator.clipboard.readText().then(respond).catch(function () { respond(""); });
        } else {
          respond("");
        }
        return true;
      }
      writeClipboard(decodeBase64(payload));
      return true;
    });
    return true;
  }

  var tries = 0;
  (function waitForTerm() {
    if (window.term && install(window.term)) return;
    if (tries++ < 200) window.setTimeout(waitForTerm, 50);
  })();
})();
