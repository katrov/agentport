// agentport: шрифт терминала ttyd.
//
// xterm.js измеряет ячейку сразу при создании терминала и не дожидается
// @font-face. Если JetBrains Mono ещё грузится, остаётся сетка от fallback-
// шрифта. Дожидаемся нужных начертаний и заставляем терминал пересчитать
// размеры ячейки уже с загруженным шрифтом.
(function () {
  "use strict";

  if (!document.fonts) return;

  var stack = 'JetBrains Mono, "DejaVu Sans Mono", Menlo, Monaco, Consolas, ' +
    '"Noto Color Emoji", "Apple Color Emoji", "Segoe UI Emoji", monospace';
  var faces = [
    '400 15px "JetBrains Mono"',
    '700 15px "JetBrains Mono"',
    'italic 400 15px "JetBrains Mono"',
    'italic 700 15px "JetBrains Mono"',
  ];

  Promise.all(faces.map(function (font) {
    return document.fonts.load(font);
  })).catch(function () {
    // Шрифт не загрузился — остаёмся на fallback, терминал уже работает.
  }).then(function () {
    var tries = 0;

    (function apply() {
      var term = window.term;
      if (!term || !term.options || !term.element) {
        if (tries++ < 200) window.setTimeout(apply, 50);
        return;
      }

      var current = term.options.fontFamily || stack;
      // OptionsService не замечает присваивание того же значения, поэтому
      // меняем строку на эквивалентную и возвращаем исходную: это заставляет
      // xterm.js перемерить ячейку с уже загруженным шрифтом.
      term.options.fontFamily = current + ", monospace";
      term.options.fontFamily = current;

      if (typeof term.refresh === "function") term.refresh(0, term.rows - 1);
      if (typeof term.fit === "function") term.fit();

      // Переход к предыдущему/следующему prompt (shell integration OSC 133)
      // через нативные команды tmux. Prefix tmux по умолчанию C-b.
      if (
        !term.__agentportPromptJump &&
        typeof term.attachCustomKeyEventHandler === "function" &&
        typeof term.input === "function"
      ) {
        term.__agentportPromptJump = true;
        term.attachCustomKeyEventHandler(function (event) {
          if (event.type !== "keydown") return true;
          if (!event.shiftKey || (!event.ctrlKey && !event.metaKey) || event.altKey) return true;
          if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return true;
          term.input(event.key === "ArrowUp" ? "\x02P" : "\x02N", true);
          return false;
        });
      }
    })();
  });
})();
