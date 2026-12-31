# agentport architecture

**English** · [Русский](ARCHITECTURE.ru.md)

The diagram and the overall picture are in the [README](../README.md#architecture); this
document lists the layers from the bottom up.

1. **Host adapter** — `scripts/lib/platform.sh`: Linux, WSL and macOS (Docker Desktop),
   CA, hosts, sudo, opening URLs.
2. **Docker/Compose** — `compose.yaml`:
   - entry: `caddy`, `auth-proxy`, `authelia`, `cli-proxy`;
   - agent pod: the `agent-net` anchor, `shell`, `dsh`, `hermes`, `code`, `browser`,
     `browser-cdp`;
   - applications: `files`, `desktop`;
   - management: `power`, `docker-proxy`, `git-auth-helper`;
   - secrets: `connector-broker`, `figma-developer-mcp`.

   Profiles: `gui` (desktop, browser, browser-cdp), `hermes`, `connectors`. Volumes: `agenthome`,
   `workspace`, `codehome`, `tmuxrun`, `sshkeys`, `desktop_home`, `browserhome`,
   `figma_images`, `caddy_data`, `caddy_config`, `authelia_data`, `auditlog`; the legacy
   `dshhome`/`hermeshome` remain for migration.
3. **Entry and networks** — Caddy (443) → auth-proxy → Authelia (2FA) → `forward_auth`.
   `net_edge` (caddy, cli-proxy, agent-net, git-auth-helper), `net_front` (caddy, files,
   desktop), the internal networks `net_auth` (caddy, auth-proxy, authelia), `net_power`
   (caddy, power, docker-proxy, git-auth-helper), `net_secrets` (agent-net,
   connector-broker), `net_mcp` (connector-broker, figma-developer-mcp), and
   `net_upstream` for the broker's way out to external APIs.
4. **Agent pod** — `shell`, `dsh`, `hermes` and `code` use one image
   (`shell`/`shell-hermes`), one `agenthome`, and join `agent-net` via `network_mode`:
   a shared network namespace and `localhost`, a shared PID namespace and tmux socket
   (`tmuxrun`). The browser and the CDP bridge are on the pod network but have separate
   file systems; agents reach CDP at `127.0.0.1:9222`.
5. **Terminal** — ttyd runs `agent-launcher` (a tool allowlist), which attaches the
   client to a tmux session. `cli-proxy` (nginx) serves the Shell client on ghostty-web
   (`static/ghostty/`) and injects `static/terminal.js|css` into the agents' ttyd client;
   logic shared by both clients lives in `static/shared/` (`term-core.js`, `clipboard.js`).
6. **Portal** — `/` (workspace: sidebar and panels) and management pages
   (`portal/*.html`, listed in the [README](../README.md#pages)); shared `app.css`,
   `theme.js`, `i18n.js`/`i18n-en.js`, `ui.js`. Live updates use SSE
   (`/api/power/events`, `/api/sessions/events`).
7. **APIs** — in `shell`: `sessions/api.py` (8092: sessions, clipboard, Web Push,
   `/api/agent/*`, orchestration), `git/api.py` (8094), `projects/api.py` (8095); in
   `power`: `power/api.py` (8093: services, logs, env, backups, update, secrets and
   connectors); `connectors/broker.py` (8096). Origin/CSRF checks and audit writing
   are shared in `shared/agentport_http.py`; rate limiting lives in each API.
8. **Orchestration** — `sessions/orchestrator.py` stores teams, tasks, dependencies,
   isolated worktrees and the integration queue in SQLite; `sessions/team_runtime.py`
   schedules workers, retries lost attempts and publishes run events.
9. **Agent interface** — the `agentport` CLI and the auto-installed skill: open the
   shared browser, notify the user, drive panels and other agents' sessions.
10. **Data** — `workspace` (files and projects in `/workspace/projects/<slug>`),
    `agenthome` (SSH, CLI/DSH/Hermes logins and configs, tmux-resurrect), `codehome`
    (VS Code settings).

## Cross-platform

- Linux is the primary platform; WSL2 follows the Linux path with Docker Desktop.
- macOS uses Docker Desktop: the CA goes to Keychain, hosts and URLs go through adapters.
  The `desktop` GUI image is x86_64 Linux only; on macOS use VS Code in the browser
  (`code.DOMAIN`) or native VS Code over Remote SSH.

## Fail-safe

- `restart: unless-stopped`, healthchecks, `make doctor`.
- Updates protect live tmux sessions (`FORCE=1` forces recreation); `scripts/pod-sync.sh`
  reconnects the pod to a recreated anchor.
- `update.sh` makes a backup and rolls back if the health check fails; the
  `scripts/update-health.sh` helper is not part of compose and survives pod recreation.
- Sessions are restored by tmux-resurrect/continuum and the agents' resume commands.
- A workspace panel shows a placeholder while a service restarts and recreates the
  iframe when the backend is ready. On a short API/SSE outage the placeholder only
  overlays the loaded iframe; an SSE error is confirmed by an API probe before the
  workspace goes offline. VS Code's last folder is read from its IndexedDB through a
  same-origin bridge on the code host and restored via `?folder=`.
- The Shell client reconnects on its own with growing pauses (up to 10 minutes) and
  starts over after the device wakes up or the network returns.
