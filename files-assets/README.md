# Files UI assets

These files are the built-in dufs frontend assets from
[sigoden/dufs](https://github.com/sigoden/dufs) v0.47.0, copied and patched for
agentport:

- file names open the built-in View page, and View/Edit actions open in the
  current pane instead of a new browser tab, so the agentport sidebar stays
  visible;
- the View/Edit pages have a "Закрыть" button (and Esc) that returns to the
  parent folder; closing an unsaved editor asks for confirmation;
- header controls have Russian titles/aria-labels, and icon controls in the
  header are keyboard-focusable (Enter/Space);
- asset URLs carry a cache-busting query after this patch.

Upstream license: MIT OR Apache-2.0 (see `LICENSE-MIT` and `LICENSE-APACHE`).
