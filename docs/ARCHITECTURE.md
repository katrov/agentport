# agentport architecture

**English** · [Русский](ARCHITECTURE.ru.md)

Layers (bottom to top):

1. **Host adapter** — `scripts/lib/platform.sh`: Linux/WSL/macOS (Docker Desktop),
   CA, hosts, sudo and open.
2. **Docker/Compose** — `compose.yaml`: caddy, auth-proxy, cli-proxy, authelia,
   docker-proxy, shell, power, dsh, files, hermes, desktop, browser, browser-cdp and
   the `agent-net` network anchor; volumes `agenthome`, `workspace`, `caddy_data`,
   `desktop_home`, `browserhome`, `codehome` (legacy `dshhome`/`hermeshome` remain
   for migration), `tmuxrun`, `auditlog` (shared action log for
   power/git/projects/sessions).
3. **Entry** — Caddy (443) → auth-proxy → Authelia (2FA) → forward_auth.
   Networks: `net_edge` (caddy + cli-proxy + agent-net), `net_front` (caddy +
   files/desktop), `net_auth` (internal), `net_power` (internal). Agent containers
   join `agent-net` via `network_mode`, so they share one network namespace and one
   `localhost`.
4. **Agent pod** — shell/ttyd/tmux, DSH, Hermes and VS Code use one image
   (`shell`/`shell-hermes`) and one `agenthome`; shell/dsh/hermes/code additionally
   share the PID namespace and tmux socket (`tmuxrun`). A server started on
   `localhost:<port>` in any tool is reachable by the others and by the browser.
   The browser and CDP bridge are on the pod network but have separate file systems;
   agents reach CDP at `127.0.0.1:9222`.
5. **Portal** — `/` workspace (sidebar and panels), `/controls.html`,
   `/projects.html`, `/team.html`, `/tasks.html`, `/env.html`, `/status.html`, `/2fa.html`, `/clipboard.html`,
   `/git.html`, `/sessions.html`, `/logs.html`, `/diagnostics.html`,
   `/backups.html`, `/services.html`, `/notifications.html`, `/network.html`,
   `/docker.html`, `/update.html`, `/interface.html`, `/ops.html`; shared `app.css`,
   `theme.js`, `i18n.js`/`i18n-en.js`, and `ui.js` (including custom selects). Live
   updates use SSE (`/api/power/events`, `/api/sessions/events`); maintenance goes
   through the `power` API (`/api/power/*`), sessions and Web Push through the `shell`
   API (`/api/sessions/*`, `/api/push/*`). Shared Origin/CSRF checks and audit writing
   live in `shared/agentport_http.py`.
   The `shell` API also exposes `/api/agent/*` (`open`, `notify`, `ui`,
   `capabilities`); agents use the `agentport` CLI and the auto-installed `agentport` skill to open the shared browser, notify the user and drive workspace panels/project pages. Team/task pages (`/team.html`, `/tasks.html`) consume the orchestration API (`/api/teams`, `/api/tasks`, `/api/integration/queue`).
6. **Orchestration** — `sessions/orchestrator.py` stores teams, tasks, dependencies, isolated worktrees and the integration queue in SQLite; `sessions/team_runtime.py` schedules workers, retries lost attempts and publishes run events.
7. **Agents** — CLI in shell, GUI (desktop/XFCE), a separate browser (Selkies + CDP), DSH, Hermes and VS Code.
8. **Projects** — `/workspace/projects/<slug>`, API `projects/api.py`
   (port 8095, `/api/projects`), page `/projects.html`.
9. **Data** — workspace (files), agenthome (SSH, sessions, tmux-resurrect,
   CLI/DSH/Hermes configs) and codehome (VS Code settings).

## Cross-platform

- Linux is first-class.
- WSL2 uses the Linux path with Docker Desktop.
- macOS uses Docker Desktop: the CA goes to Keychain, and hosts/URL edits go through
  adapters. The Linux desktop remains Linux-only; on macOS use native VS Code plus SSH,
  or `code-server` in the browser.

## Fail-safe

- `restart: unless-stopped`, healthchecks and `make doctor`.
- Portal: `302`/`200` smoke checks; ttyd shows `Connection closed` instead of a bare shell.
- Updates preserve live tmux sessions (`FORCE=1` forces recreation); `scripts/pod-sync.sh`
  reconnects the pod to a recreated anchor.
- `update.sh` makes a backup and rolls back if the health check fails; the
  `scripts/update-health.sh` helper is not part of compose and survives pod recreation.
- Workspace panels replace unavailable tools with a loading placeholder while a shell
  or service restarts and recreate the iframe when the backend is ready. A temporary
  portal API/SSE outage only overlays the loading placeholder, keeping the loaded iframe
  (VS Code state survives a browser tab switch); SSE errors are confirmed by an API
  probe before the workspace is marked offline. VS Code's last opened folder is read
  from its browser IndexedDB through a same-origin bridge served on the code host, so
  `?folder=` is restored when the iframe is recreated. The workspace header exposes
  connection state as a dot;
  update/connection notifications live behind an icon at the bottom of the sidebar
  (opening a popup). Version/commit live on the Management page, while management
  pages keep persistent load/error states.
