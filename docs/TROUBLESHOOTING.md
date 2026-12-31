# Troubleshooting

**English** · [Русский](TROUBLESHOOTING.ru.md)

Start with `make doctor`: it checks Docker, `.env`, containers, ports, hosts and the CA.
The most common cases are in the [README](../README.md#diagnostics); the rest are here.

## Installation, sign-in and certificates

- **CA is not trusted** — `make check-cert`; `./scripts/trust-local-ca.sh DOMAIN`; on
  macOS use Keychain. Details — [README → "Certificate"](../README.md#certificate-local-ca).
- **Ports are busy** — `make ports`; stop the old stack.
- **Sign-in without the agentport theme** — if `Caddyfile` has no
  `reverse_proxy auth-proxy`, the installation is old: `./install.sh --upgrade`.
- **No QR during TOTP enrollment and no `authelia/notifications.txt`** —
  `docker compose logs authelia --tail=30` and
  `docker compose exec authelia sh -c 'id; ls -la /config'`.
- **2FA stopped working after a reinstall** — TOTP is encrypted with the previous storage
  key. Run `make reset-2fa` (it backs up the database) and enroll 2FA again. `--force`
  keeps the key as long as `authelia/db.sqlite3` is in place.
- **Images cannot be pulled** — GHCR is unreachable: `./install.sh --build` or
  `BUILD=1 ./update.sh`.
- **`docker compose pull` — no such service** — pull a service (`shell`), not an image.
- **Slow `shell-hermes` pull** — the image is ~13 GB; later Docker fetches only changed layers.
- **`make: command not found`** — `sudo apt install make`; every command can also be run
  directly (`./scripts/doctor.sh`, `./update.sh`).

## Portal and workspace

- **502 on CLI/API** — `docker compose ps`; `docker compose logs shell power --tail=50`;
  check that `shell` and `power` are healthy.
- **Blank page after an update, language or theme did not change** — `Ctrl+Shift+R`: the
  service worker may have cached old static files. The language and theme choice is
  stored in `localStorage`.
- **"Connection to the server lost" or the "Waiting for the server…" placeholder** —
  Caddy or `power` is usually restarting; the workspace reconnects and recreates tools on
  its own. The notification is behind the bell icon at the bottom of the sidebar. Check
  `docker compose ps` and `docker compose logs --tail=40 caddy power`.
- **GUI does not embed in a panel** — an iframe cannot accept a certificate warning:
  install the CA first. If TLS is fine, recreate Caddy (`docker compose up -d caddy`) or
  open the service with "Open in new tab".
- **An internal page opens somewhere else after a refresh** — the workspace stores the
  panel URL in `localStorage` (`agentport:ws-panes`); reload the page.
- **VS Code opens "NO FOLDER OPENED" after switching browser tabs** — recreate Caddy so
  that the `/__agentport/folder.html` bridge exists on the code host
  (`docker compose up -d --force-recreate --no-deps caddy`) and open the project once in
  VS Code — the portal then restores the latest folder.
- **Update notification stays after completion** — reload the portal or dismiss it with ×
  in the popup. If the update really failed, the log is on `/update.html`.
- **PWA does not offer installation** — HTTPS and Chrome/Edge/Android are required; on iOS
  do it manually: "Share → Add to Home Screen".
- **Push does not arrive** — allow notifications on `/notifications.html`; check
  `/root/.agentport/vapid.json` and `docker compose logs shell | grep -i push`.

## Terminal and agents

- **Shell shows "Не удалось подключиться…" (could not connect)** — the client kept trying
  for 10 minutes. Press Enter or the message itself; when the network or the tab comes
  back it retries on its own.
- **An agent does not terminate** — `docker compose exec shell tmux ls`, then
  `tmux kill-session -t <name>`.
- **Status "—"** — the agent has no hooks: only the last activity is shown. For Codex
  check `notify` in `~/.codex/config.toml` (`["agentport-status", "done"]`).
- **Restore did not bring an agent back** — `docker compose logs shell | grep audit`
  (lines with `action=restore`); the `agenthome` volume must not have been recreated.

## Projects and Git

- **Project clone fails** — check SSH/`gh`/`glab` on the Git page;
  `docker compose logs shell | grep projects`. Allowed URLs are `git@`/`https`/`ssh`, the
  slug is `[a-z0-9.-]`.
- **Project does not appear** — the directory must be in `/workspace/projects`:
  `docker compose exec shell ls /workspace/projects`; `GET /api/projects`.
- **`ssh`/`git`: Connection timed out** — see
  [README → "Corporate resources behind VPN"](../README.md#corporate-resources-behind-vpn).
