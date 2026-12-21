# Troubleshooting

**English** · [Русский](TROUBLESHOOTING.ru.md)

Start with:

```sh
make doctor
```

- **502 on CLI/API** — `docker compose ps`; `docker compose logs shell power --tail=50`;
  check that shell and power are healthy.
- **CA is not trusted** — `make check-cert`; `./scripts/trust-local-ca.sh DOMAIN`;
  on macOS use Keychain (see `platform.sh`).
- **`git pull`: Permission denied** — `make fix-perms`; do not run git/editor under sudo.
- **`docker compose pull` — no such service** — pull a service (`shell`), not an image.
- **Blank page after update** — `Ctrl+Shift+R`; check `/api/sessions` and
  `docker compose logs power`.
- **GigaChat/agent does not terminate** — `docker compose exec shell tmux ls`;
  `kill-session -t <name>`.
- **Ports are busy** — `make ports`; stop the old stack.
- **Slow `shell-hermes` pull** — the image is ~13 GB; Docker fetches only changed layers.
- **Project clone fails** — check SSH/`gh`/`glab` on the Git page;
  `docker compose logs shell | grep projects`; allowed URLs are `git@`/`https`/`ssh`,
  slug is `[a-z0-9.-]`.
- **Project does not appear** — the directory must be in `/workspace/projects`:
  `docker compose exec shell ls /workspace/projects`; `GET /api/projects`.
- **Project cannot be deleted** — use **Delete** with confirmation;
  `DELETE /api/projects?slug=…`; the directory is removed completely.
- **UI language/theme did not change** — hard-refresh with `Ctrl+Shift+R` (the service
  worker may cache old `i18n.js`/`theme.js`); the choice is stored in `localStorage`.
- **An internal page opens somewhere else after refresh** — the workspace stores the
  panel URL in `localStorage`; check `agentport:ws-panes` and refresh the page.
- **Back after refreshing a panel** — it should return to Management or the previous
  internal page; if not, verify `portal/ui.js` and refresh/redeploy the portal static files.
- **"Connection to the server lost" notification or "Waiting for the server…" placeholder** —
  Caddy/power is probably restarting; the workspace reconnects and reloads tools when
  ready. The notification is behind the bell icon at the bottom of the sidebar. Check `docker compose ps` and `docker compose logs --tail=40 caddy power`.
- **VS Code opens "NO FOLDER OPENED" after switching browser tabs** — pull the
  update and recreate Caddy so the `/__agentport/folder.html` bridge exists on the
  code host (`docker compose up -d --force-recreate --no-deps caddy`). Open the
  project once in VS Code; the portal then restores the latest folder through
  VS Code's browser state.
- **Update notification stays after completion** — reload the portal; the notification
  can also be dismissed with × in the sidebar popup. If the update actually failed, open
  `/update.html` and inspect the log.
