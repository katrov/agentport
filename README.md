# agentport

**English** · [Русский](README.ru.md)

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![checks](https://github.com/katrov/agentport/actions/workflows/checks.yml/badge.svg)](https://github.com/katrov/agentport/actions/workflows/checks.yml)
[![images](https://github.com/katrov/agentport/actions/workflows/images.yml/badge.svg)](https://github.com/katrov/agentport/actions/workflows/images.yml)
[![release](https://img.shields.io/github/v/release/katrov/agentport)](https://github.com/katrov/agentport/releases)
[![landing](https://img.shields.io/badge/landing-katrov.github.io%2Fagentport-93c84f)](https://katrov.github.io/agentport/)

Self-hosted browser-based workstation for AI agents: one domain, login with 2FA (TOTP),
tool portal, terminals with root inside the container, GUI applications and agent web interfaces.

![agentport: workspace, "Manage" page and Claude Code terminal](docs/screenshots/workspace-management.webp)

## Features

- **Improved shell** — ble.sh (syntax highlighting and completion), shared 100k-line history, fzf (Ctrl-R history, Ctrl-T files, Alt-C cd), zoxide (`z`/`zi`), direnv, bat, bash-completion, git-prompt and handy aliases; tmux 3.8 with large scrollback, synchronized output (no TUI flicker) and a dark ttyd theme, shell integration (OSC 133) and prompt jumping (prefix P/N, Ctrl+Shift+↑/↓).
- **Shell on Ghostty** — the main "Shell" tool runs on ghostty-web (WASM Ghostty core) over the same tmux/ttyd backend; it keeps sessions, projects and multiple instances like the other CLI tools. Supports I/O, resize, auto-reconnect with growing delays, font/theme, OSC 52, selection/copy, terminal menu on right click or long press (copy/paste/select all/right click to the program), touch scrolling of history, mouse reporting (X10/1000/1002/1003, SGR 1006), bracketed paste, focus events, DSR/DA responses and opening localhost/internal links in the shared AgentPort Chromium. Shell integration (OSC 133): last-command status/duration, background completion notifications for commands of 10 seconds or longer that jump to the session, terminal bell notifications, and prompt jumping in tmux (prefix P/N, Ctrl+Shift+↑/↓); ZMODEM/sixel are not ported yet. Other CLI agents still use the ttyd client for now.
- **CLI agents in the browser** — Claude Code, Codex, Qwen, Kimi, OpenCode, oh-my-pi, Hermes, GigaChat, Grok Build, Devin, Antigravity CLI, GLM and a plain shell. Each runs in its own tmux session and survives closing the tab.
- **Agent interface** — the `agentport` CLI and an auto-installed skill let agents open URLs, take screenshots from the shared Chromium, notify the user, open/focus workspace panels and project pages, upload files and control other agent sessions.
- **Shared environment** — shell, DSH, Hermes and VS Code run in the same image and share `HOME`, `/workspace`, tmux, the PID namespace and `localhost`: a CLI login started in one tool is visible to the others, and a dev server on `localhost` opens in the browser and is reachable by all agents.
- **GUI applications** — a remote XFCE desktop (Selkies) with Chromium, 1280×800 and Russian locale by default; the separate browser opens as a single-app Selkies session without a desktop. Both Chromium instances use smooth wheel scrolling.
- **Shared browser** — a separate Chromium without a desktop; agents control it over CDP, and `open-url` / `xdg-open` open links in it.
- **Web interfaces** — DeepSeek Harness and Hermes Desktop (Hermes is optional, `HERMES=1`), each behind its own sign-in gateway; DSH and Hermes share the agent environment (Hermes uses `/workspace` by default).
- **VS Code in the browser** — OpenVSCode Server at `code.DOMAIN`, installed in the same image: its terminal sees all CLI agents, tmux sessions, logins and `localhost`, and `/workspace` is shared.
- **Files** — dufs on top of the same `/workspace` the agents see: upload, download and delete files; file names open the built-in viewer, and View/Edit opens inside the current workspace pane instead of a new browser tab; the View/Edit pages have a "Закрыть" button (and Esc) that returns to the file list.
- **Single sign-in** — Authelia with password and TOTP for all subdomains.
- **Portal** — workspace with a sidebar and up to 4 panels, service and agent statuses, icon buttons for power, output and file upload in the panel header (labels in tooltips), drag-and-drop ordering of terminals and applications, and two-stage sidebar collapsing: first to icons, then to a narrow strip with a hover toolbar. Double-clicking the sidebar toggle hides it completely, and double-clicking it again while hidden expands it fully. In the collapsed sidebar, running sessions open in a popover on hover (tap on touch devices). Unused tools can be hidden in **Management → Interface settings** (stored in the browser); management actions live on the **Management** page. The header shows connection state as a compact dot, while the version and commit live on the **Management** page. Update/connection notifications appear as an icon at the bottom of the sidebar only while something is active; clicking it opens a popup with the message and actions, and notification targets open inside the workspace panel so the sidebar stays visible. The icon and its footer line are hidden when there are no active notifications. Changing the 1/2/3/4 layout does not reload open tools; on phones, multi-panel layouts show the active panel plus a tab strip.
- **Git and SSH** — a dedicated screen for issuing an SSH key (with public-key copy) and signing in to the GitHub / GitLab CLI via device code or a hidden token from "Secrets and connectors".
- **Agent statuses** — "working / waiting / ready" in the workspace and a browser notification when an agent waits for input (Claude hooks, Codex notify; for the rest, last activity).
- **Recovery** — tmux-resurrect and tmux-continuum: autosave every 5 minutes, restore panel layouts and resume commands for claude/codex/opencode/kimi/hermes/grok/omp, plus a **Restore** button.
- **PWA and notifications** — install the portal on iPhone/iPad/Android and desktop, an app badge with the number of waiting agents (`setAppBadge`), browser notifications for `waiting` / `done`, and Web Push (VAPID subscribe/send) when the tab is closed.
- **Clipboard** — shared text between devices (`/clipboard.html` + `/api/clipboard`) plus an OSC 52 bridge in the web terminal, so `tmux` copy and Grok Build `/copy` reach the browser clipboard; a program reading the clipboard needs confirmation.
- **Environment variables in the UI** — `/env.html`: view, create, edit and delete `.env`, and manage arbitrary global variables in `.env.global` for applications and the CLI; changed rows are highlighted, one "Save changes" button writes all edits as a batch, and "Reapply everything" regenerates configs and recreates services.
- **Server status** — disk, memory, load, uptime and service health: `/status.html` + `/api/sys` + `/api/power/status`.
- **Container logs** — `/logs.html`: container picker, highlighted search, time filter, follow (auto-refresh), pause and log download (`/api/power/containers`, `/api/power/logs`).
- **Management** — diagnostics (`/diagnostics.html`), backups (`/backups.html`), services and power (`/services.html`), notifications and a Web Push test (`/notifications.html`), network/certificates/VPN (`/network.html`), and Docker/disk maintenance: clean dangling/unused images and build cache, delete selected unused volumes, list project containers and delete stopped/orphaned containers (`/docker.html`), plus quick actions (`/ops.html`: restore sessions, restart Caddy/shell). API under `/api/power/*`; host checks (CA, hosts, ports) remain in `./scripts/doctor.sh`.
- **Global npm packages** — the installer adds `revdeck`, `@alibaba-group/open-code-review`, `playwright`, `@playwright/mcp`, `typescript` and `tsx` (plus any extras) globally to the shell image, available to agents and the terminal (`npm_packages=` in `tools.conf`). Playwright and its MCP server use the shared browser over CDP and do not download their own browsers; the image also includes `yq` for YAML/JSON.
- **Memory saving** — scheduled and manual stopping of `desktop`, `browser`, `dsh` and `hermes`.
- **Live updates** — workspace status, services, backups, updates and the status page receive changes via SSE (`/api/power/events?stream=...`, `/api/sessions/events`) with no client polling; older browsers keep a fallback.
- **Interface language** — Russian/English; the switch is in **Management** and **Interface settings**. On first visit the browser language is used, then an explicit choice is stored and synced across tabs and panels.
- **Appearance and accessibility** — "dark / light / system" themes in **Interface settings** (the sidebar follows the theme), a `Ctrl+K` quick switcher, `Esc` to close modals, focus traps, `focus-visible`, `prefers-reduced-motion` and responsive tables on mobile.
- **Operations** — healthchecks, limits, log rotation, backup/restore and updates that preserve active sessions.

## Platforms and architecture

- **Linux** — primary target (first-class).
- **WSL2** — Linux path inside Windows with Docker Desktop.
- **macOS** — requires **bash 4+** (`brew install bash`; the system 3.2 is not supported): run `/opt/homebrew/bin/bash ./start.sh`. `./start.sh` also checks this.
- **macOS with Docker Desktop** — the same containers; host adapters (`scripts/lib/platform.sh`) install the CA into Keychain, edit hosts and open URLs natively.
- **Apple Silicon** — `shell`, `shell-hermes` and `power` images are built multi-arch (**amd64 + arm64**) and run natively. `desktop` is amd64; the base Selkies image is multi-arch.
- **macOS status: beta.** Statically tested (adapters, CA/hosts, doctor, multi-arch, CI shellcheck); the full install and stack have not yet been run on a real Mac. GNU utilities are replaced by portable wrappers in `platform.sh`.
- **GUI** — the Linux desktop (`desktop`) remains Linux-only; on macOS use native VS Code and SSH, or `code-server` in the browser.
- `install.sh --doctor` / `make doctor` — checks Docker/Compose, `.env`, containers, ports, hosts and the CA.

Layers: **host adapter** (`platform.sh`) → **Docker/Compose** → **Caddy + auth-proxy + Authelia** → **agent pod** (`agent-net`: shell/ttyd/tmux, DSH, Hermes, VS Code, browser) → **portal (workspace)** → **agents**; data lives in volumes (`agenthome`, `workspace`, `codehome`, `caddy_data`).

## Quality and tests

- CI (`checks`): compose config, shell syntax/shellcheck, `py_compile`
  (`sessions`/`power`/`git`/`projects`/`shared`), **ruff**, **mypy**,
  **coverage gate**, **unittest**, **portal/page JS check** and service worker
  checks, actionlint, whitespace and hadolint for every Dockerfile, plus
  hadolint/buildx; `compat` covers macOS; `e2e` runs on PRs and pushes to `main`
  (portal/compose/Caddy/sessions/power/git/projects/scripts): smoke tests and
  integration through Caddy/Authelia (API protection without login, sign-in,
  `/api/sessions`, CSRF 403/200, `/api/projects`); UI smoke covers light theme,
  English UI/custom selects and the mobile workspace viewport.
- `pre-commit`: shellcheck, ruff, YAML/whitespace checks.
- `dependabot`: GitHub Actions, pip (`requirements-ci.txt`), npm (`tests/e2e`),
  Docker and docker-compose.
- Releases: `VERSION`, semver image tags `vX.Y.Z`, SBOM+provenance (buildx);
  GitHub Actions are pinned by SHA (updated by Dependabot).
- Locally: `make test` and `python3 -m unittest discover -s tests -v`.
- Docs: [architecture](docs/ARCHITECTURE.md), [security](docs/SECURITY.md),
  [troubleshooting](docs/TROUBLESHOOTING.md), [contributing](docs/CONTRIBUTING.md);
  e2e tests live in `tests/e2e`, CI in `.github/workflows/e2e.yml`.

## Native feel

- The workspace panel has a **↻ Restart** button that reloads the iframe or agent.
- Shortcuts: `Ctrl+W` closes the active panel, `Ctrl+1..4` switches the layout, `Ctrl+K` opens the quick switcher.
- tmux: `prefix /` and `prefix ?` search the buffer forward/backward (vi mode, `n`/`N`).
- **Multiple CLI instances**: **＋** creates a new session for an agent (`claude`, `claude-2`, …);
  chips under the tool show running instances and status, **×** terminates one;
  the limit is **5 instances per tool** (the **＋** button is disabled); panels and
  layout are preserved. The URL is `?arg=claude&arg=claude-2`.
- ttyd: dark theme, font, WebGL and large scrollback; exiting a CLI shows
  "Connection closed" instead of a bare shell.
- Workspace: resizable panels, saved layout, terminal output search, statuses,
  power controls, file upload and open-in-new-tab. VS Code remembers the last opened
  folder: the portal reads VS Code's browser state through the `/__agentport/` bridge
  on the code host and passes `?folder=` when the iframe is recreated (default: `/workspace`).
  While a service or the shell
  restarts, the panel shows a loading placeholder and recreates the tool iframe when
  the service is ready again. A temporary loss of the portal API/SSE marks the pane
  as waiting but keeps the loaded iframe, so switching browser tabs and reconnecting
  does not reload VS Code or reset the open project.

## Projects

`workspace/projects/<slug>/` is a project directory. The root `/workspace/projects`
is created at shell startup (entrypoint), in the API and in the launcher. Agents
start in the project directory (cwd) and therefore read the project rules:
`AGENTS.md` (commons), `CLAUDE.md` (`@AGENTS.md`), `.cursor/rules`, `.codex/`.
Variables and secrets live in `.env.project` (gitignored). Starting an instance
(clicking an agent or **＋**) opens **project selection for that instance**; there
is no global selector. Different Claude instances can work in different projects
at the same time (for example, #1 in `my-app` and #2 in `blog`). The URL is
`?arg=claude&arg=claude-2&arg=my-app`; the tmux session is tagged with
`@project`, and chips/panels show the project.

On AgentPort startup, if the `agentport` project does not exist yet, it is
automatically cloned from `main` into `/workspace/projects/agentport`. An existing
project is left untouched and is not updated. The URL and branch can be overridden
with `AGENTPORT_DEFAULT_PROJECT_URL` and `AGENTPORT_DEFAULT_PROJECT_BRANCH`.

To create a project, make a directory with rules:

```sh
mkdir -p /workspace/projects/my-app
cd /workspace/projects/my-app
printf '# my-app

Rules: ...
' > AGENTS.md
printf '@AGENTS.md
' > CLAUDE.md
```

At the `/workspace` root, shell startup creates `AGENTS.md` and `CLAUDE.md`
(`@AGENTS.md`) with shared hints: the shared `/workspace` folder, the shared
browser (`open-url`, CDP address in `BROWSER_CDP_URL`), shared `localhost` and
Git/SSH. All agent containers (`shell`, `dsh`, `hermes`), VS Code and the GUI see
these files, so basic rules do not need to be duplicated in every project.

### Projects page

`/projects.html` (sidebar → **Projects**) lists directories and offers **＋ New project**:

- **Clone repository** — URL (`git@`/`https://`/`ssh://`), slug (from the repo name;
  dots and hyphens are allowed), branch; a full clone includes all branches and history;
  credentialed access goes through the Git page (SSH key/gh/glab);
- **Empty project** — name/slug, `AGENTS.md`/`CLAUDE.md` template, optional `git init`;
- **Upload from disk** — choose a folder (webkitdirectory, files uploaded one by one)
  or a `.zip` archive; contents are extracted into `projects/<slug>` (with path-traversal
  protection), and the slug can be derived from the folder/archive name;
- folders already in `/workspace/projects` appear automatically.

## Teams and orchestration

Teams coordinate parallel agent work through isolated task worktrees and a shared integration queue. The team dashboard is available at `/team.html`; the cross-team task board is `/tasks.html`.

```sh
team=$(agentport team create --slug release --projects app --goal 'Prepare the release' | jq -r .id)
agentport team member "$team" --name Dev --tool codex --role dev
agentport task create --team "$team" --title 'Implement API' --role dev --priority 1 --scopes 'app/app:src/**'
agentport team run "$team"
agentport team show "$team"
```

The scheduler respects task dependencies, roles, priorities, write scopes and the team `max_parallel` limit. Each task gets an isolated worktree; workers must accept the assigned attempt, report progress and finish with a `RESULT.md` summary. Lost workers are retried automatically up to the team `max_attempts` limit (default 2) with stale attempts rejected. Set a per-task budget with `team settings --budget-seconds`; enable `--require-review true` to require an approval before integration. Pause/resume runs with `team pause` and `team resume`; inspect pending merges with `agentport integration queue`. Once a task is finished or cancelled, reclaim its worktree and branches with `agentport task prune <id>`; review attempt history with `agentport task attempts <id>`. If merging into the integration branch conflicts, the task moves to `conflict` and the conflicting files are saved in the `conflicts` field: reopen the task (`task reopen`), reassign a worker — `TASK.md` will instruct merging the `agentport/integration/<project>/<repo>` branch into the task branch, resolving conflicts and committing.

## Portal and pages

- **Workspace** is the only mode: a sidebar on the left with all agents and applications,
  and up to **4 panels** on the right. Layout 1/2/3/4 switches in the header; each panel
  occupies its own zone. The panel closes with × (closing an empty panel collapses the
  layout); borders resize by dragging and sizes are remembered. The sidebar collapses
  to icons; management actions (notifications, PWA, clipboard, server status, container
  logs, environment variables, 2FA, Git/SSH, sign-out) are on the **Management** page.
  **Projects** is a separate menu item.
- **Open in a new tab** — the **↗ In a new tab** button in the active panel header;
  the terminal/tmux keeps running after the tab is closed.
- **Management** — a separate workspace menu item; opens `/controls.html` in a panel:
  current user, notifications, PWA install, clipboard, server status, container logs,
  environment variables, 2FA, Git/SSH and sign-out. **Projects** is a separate page
  at `/projects.html`.
- **Git and SSH** (`/git.html`) — issue an SSH key, copy the public key and sign in to
  GitHub/GitLab CLI via device code or a hidden token from "Secrets and connectors".
- **Clipboard** (`/clipboard.html`) — shared text between devices.
- **Server status** (`/status.html`) — disk, memory, load, uptime and service health.
- **Internal pages** keep their URL in the workspace panel: refreshing the page or
  restarting the panel returns to the same page, not to **Management**. Dropdowns on
  pages are custom, with no native menus. Management pages keep a persistent load/error
  state with the last-updated time and a retry action instead of relying only on toasts.
- **Variables** (`/env.html`) — view and edit `.env` and global `.env.global` variables
  from the UI.
- **2FA and Google Authenticator** (`/2fa.html`) — step-by-step enrollment, QR/secret,
  and a Firefox workaround.

The portal opens the workspace immediately. Terminals and applications stay alive in
panels: iframes are hidden, not reloaded.

For embedding, Caddy removes `X-Frame-Options` and CSP (`frame-ancestors`) from `cli`,
`gui`, `dsh`, `files`, `hermes` and `code`. If a service still does not embed, use
**In a new tab**.

## Statuses, sessions and recovery

Agent statuses: `working`, `waiting` (awaiting a response) and `done` (ready).

| Status | Who sets it |
|---|---|
| working | Claude Code — `UserPromptSubmit` |
| waiting | Claude Code — `Notification` (needs an answer or permission) |
| ready | Claude Code — `Stop`; Codex — `notify` at the end of a turn |
| — | other agents have no hooks; last activity is shown |

`agentport-status working|waiting|done` is a small CLI in the image: it detects
the tmux session and sends `POST /api/status`. Claude Code hooks and the Codex
`notify` hook are written to `/root/.claude/settings.json` and
`/root/.codex/config.toml` at container startup (idempotently; existing hooks
are preserved).

The portal shows a badge, a colored dot and the status in the workspace, plus a
browser notification for `waiting`/`done`.

### Session recovery

tmux-resurrect + tmux-continuum save the layout and scrollback every 5 minutes in
`agenthome`. The **Restore** button (and auto-restore 3 seconds after startup)
restores the layout and starts previously running agents with resume commands:

`claude --resume`, `codex resume`, `opencode --continue`, `kimi --continue`,
`hermes --resume`, `grok --continue`, `omp --resume`.

Disable auto-restore with `AGENTPORT_AUTO_RESTORE=0` in the `shell` environment.

## PWA, notifications and Web Push

The portal installs as an app on iPhone/iPad/Android and desktop: `manifest.json`,
a service worker and the 📲 button (Chrome/Android shows a native dialog; iOS uses
**Share → Add to Home Screen**).

- **Badge** — the number of waiting agents on the icon (`setAppBadge`) and in the
  header; iOS shows only the header.
- **Notifications** — for `waiting` and `working → done`; permission is granted via
  the 🔔 button.
- **Web Push** — after notifications are enabled the portal subscribes, and `shell`
  sends a push even when the tab is closed. VAPID keys are generated once in
  `/root/.agentport/vapid.json`.

## Architecture

```
                       ┌──────────── Caddy (TLS, routing) ────────────┐
internet ── 443 ──────►│  authelia  ── forward_auth ──►  app / cli / gui     │
                       │                                 dsh / files / hermes│
                       └───────┬───────────────┬───────────────┬────────────┘
                               │               │               │
                 ┌──── agent pod (net_edge) ────┐        desktop        files
                 │ agent-net — shared netns/PID  │        XFCE +         /workspace
                 │ shell + tmux + CLI            │        Chromium
                 │ DSH / Hermes / VS Code        │
                 │ browser + browser-cdp (netns) │
                 └──────────────┬───────────────┘
                                │
                agenthome / workspace / codehome / tmuxrun
```

Authelia verifies the user before the request reaches the service. Agent
containers connect to the `agent-net` anchor via `network_mode`
(shell/dsh/hermes/code also join its PID namespace), so they share one
`localhost`, one `HOME` and one tmux session set. The browser is also on the pod
network, but with a separate file system. Agent sessions live in tmux; state lives
in volumes. `power` is a small separate container (Docker CLI + API); `hermes` is
the `hermes` profile and the `shell-hermes` image variant.

### Shared agent environment

`shell`, `dsh`, `hermes` and `code` are separate containers of the same
`SHELL_IMAGE`. They are connected to the `agent-net` anchor, therefore:

- **shared `localhost`** — `network_mode: service:agent-net`. A dev server started
  in shell, DSH, Hermes or the VS Code terminal is reachable at
  `http://localhost:<port>` from all tools and the shared browser;
- **shared processes** — `pid: service:agent-net`; `ps` and `tmux ls` in any tool
  see the others;
- **shared `HOME`** — `agenthome` is mounted at `/root` in all four: Claude/Codex/
  `gh`/`glab` logins, history, status hooks and `~/.dsh`/`~/.hermes` settings are shared;
- **shared tmux** — volume `tmuxrun` and `TMUX_TMPDIR=/run/agentport-tmux`;
- **VS Code** — OpenVSCode Server is installed in the same image and runs as root
  with `HOME=/root`; its settings/extensions live in `codehome`, and its terminal
  inherits the shared environment and `open-url`;
- **browser** — a separate container with its own file system but the same network
  namespace (CDP on `127.0.0.1:9222`); `browser-cdp` remains the `:9223` bridge for
  desktop/Caddy.

Old `dshhome`/`hermeshome` volumes are migrated once to `agenthome` on the first
start of new containers; the original volumes are not deleted. If compose recreates
the `agent-net` anchor, `scripts/pod-sync.sh` reconnects the other containers to it
(`install.sh` and `update.sh` do this).

Pod-internal ports: `22` (SSH), `7681` (ttyd), `8091`/`3080` (DSH), `8092–8095`
(portal API), `9120` (Hermes), `3010` (VS Code), `9222`/`9223` (CDP),
`33100`/`33101` (Selkies). Typical dev-server ports such as `3000`, `5173` and
`8000` are free for use in any tool.

DSH and Hermes remain separate applications: their chats and sessions are not
merged inside the interfaces. What is shared is the environment, files, logins,
processes, tmux, ports and localhost.

## Requirements

- Linux x86_64 with Docker and compose v2 (`./start.sh` installs them; prebuilt images come from GHCR);
- a domain (the portal itself is served at `DOMAIN`, services use its subdomains)
  and open ports 80/443 for public and LAN modes; `--local` works without a domain,
  TLS or login at `http://localhost:<port>`;
- 8 GB RAM (with GUI), 2 vCPU, ~50 GB disk (the images are large: agents and Chromium);
- the GUI image `desktop` is x86_64-only.

## Resources

The numbers below are measurements on a real test bench.

### Memory

| Service | Idle | Under load |
|---|---|---|
| caddy, authelia, auth-proxy, files, power | ~50 MB in total | — |
| `shell` (ttyd without agents) | ~10 MB | +150–500 MB per CLI agent |
| `dsh` (DeepSeek Harness) | ~220–320 MB | — |
| `desktop` (XFCE + Selkies) | ~255 MB | — |
| `hermes` (gateway + webapp) | ~280 MB | — |

Benchmarks: empty stack without GUI - ~0.4 GB, with GUI and DSH - ~1.5 GB,
with GUI and a couple of agents - 3–4 GB. Limits in compose (`shell 6g`,
`desktop 5g`, `hermes 3g`, `dsh 2g`) are ceilings, not reserves.

`browser` - separate Selkies container; its consumption depends on open
tabs.

### Disk

| What | Size |
|---|---|
| Image `shell` (all agents + OpenVSCode Server, without Hermes, with GigaChat) | ~10.5 GB |
| Image `shell-hermes` (with Hermes and GigaChat) | ~13.1 GB |
| Image `desktop` (minimal XFCE + Chromium) | ~2–3 GB |
| Image `power` and others | ~0.5 GB |
| Volumes (agenthome, codehome, desktop_home, browserhome; legacy dshhome/hermeshome) | ~13 GB |
| Docker and logs | 1–2 GB |
| One backup (compressed) | ~5.5 GB |

Backups are the main disk eater: at `KEEP=7` this is another ~39 GB.
For small servers put `KEEP=3` or use restic.

### Profiles

| Profile | CPU | RAM | Disk | What fits |
|---|---|---|---|---|
| **CLI-minimum** (`hermes=0`, without desktop) | 2 vCPU | 2–4 GB | 30 GB | 2-3 agents, DSH, files |
| **Recommended** (`hermes=0`, GUI + DSH) | 4 vCPU | 8 GB | 50–60 GB | GUI, multiple agents |
| **Full** (Hermes + GUI) | 4–8 vCPU | 12–16 GB | 70–80 GB | all at once and backups |

By default `install.sh`/`update.sh` **download ready-made images from GHCR** -
deployment takes minutes and does not require a build cache. If you build it yourself (`--build`),
add **+2 GB RAM and +15 GB space** for build time (12–27 minutes; Hermes is the most
heavy, GigaChat adds Python 3.13 via uv).

### Local sandbox

If you are running a copy of the stack locally (for example, on `lvh.me` with local TLS),
plan for ~17 GB of images without Hermes (~20 GB with it) and ~13 GB of volumes. A development machine
comfortably needs 8–16 GB of RAM and 40–50 GB of free disk space; the GUI part still requires x86_64.

### Other

- **GPU** optional: Selkies runs on software rendering, smoother with GPU;
- **network**: the terminal uses almost nothing, desktop - 2–10 Mbit/s per client;
- **swap**: 2–4 GB, especially when working with GUI and agents;
- **architecture**: GUI image `desktop` is built only for x86_64;
  `shell` and `power` - multi-arch.

## Host preparation

On plain Debian/Ubuntu, RHEL/Fedora or Arch:

```sh
sudo ./initial.sh              # Docker, time, swap, sysctl, firewall
sudo ./initial.sh --install    # and immediately install.sh (without GUI)
GUI=1 sudo ./initial.sh --install  # with GUI immediately
./initial.sh --dry-run         # show what will be done
```

Usually `./start.sh` is enough (see "Quick Start"): it will install Docker itself and
will ask for resources. `initial.sh` - if you want to prepare the host separately/with a script.

Script:

- installs Docker Engine and compose from the official repository;
- enables Docker autostart;
- enables time synchronization (critical for TOTP);
- creates a 2 GB swapfile if there is no swap;
- increases inotify limits for VS Code and agents;
- adds `live-restore` and log rotation to `daemon.json`;
- opens SSH port, 80 and 443 in ufw or firewalld.

The script does not change the SSH config. The SSH port is defined via `sshd -T`;
For a non-standard port, check the firewall rules after launch.

## Quick start

```sh
git clone https://github.com/katrov/agentport.git
cd agentport
./start.sh
```

`start.sh` - **one team without flags** (same thing: `make start`). Everything else is interactive:

1. **host** — if necessary, install Docker/Compose, configure sysctl, swap and firewall;
2. **resources** - profile (balanced / economical / maximum) or manual input of RAM and CPU for shell and desktop;
3. **configuration** — access mode, domain, email, SSH port, TZ, administrator, GUI, set of agents;
4. **certificate** - for local mode the wizard will ask whether to install a local CA
   to the browsers of this machine (if the browser is on a different one, answer “no” and use
   `trust-ca-client.sh`);
5. **installation** - secrets, Caddy/Authelia configs, downloading ready-made images
   from GHCR with progress by layer (or `--build`), healthchecks.

`./install.sh` does the same (`start.sh` is a thin wrapper); flags are only needed
for automation. By default the GUI is **not** built and Hermes is disabled
(`HERMES=0`). Enable later:

```sh
./install.sh --with-hermes      # Hermes CLI + Desktop
./install.sh --build            # build images locally
docker compose --profile gui up -d desktop browser   # GUI (prebuilt image)
```

Ready-made looks: `ghcr.io/katrov/agentport/{shell,shell-hermes,power,desktop}:latest`.
The Browser tile uses a pre-made image `lscr.io/linuxserver/chromium:latest`.

### Interactive

The wizard asks everything: host and Docker, resources, access mode (public domain /
localhost / local network), domain, email, SSH port, time zone, administrator
with password, GUI, set of agents. At the end there is a summary and confirmation.

```sh
./start.sh              # full interactive start
./install.sh --dry-run  # wizard and summary only, no installation
./install.sh --upgrade  # safe update of an existing installation
```

Running `./start.sh` on an existing installation will offer to update or reinstall it.
Disable questions: `--no-wizard` (or `AGENTPORT_NONINTERACTIVE=1`).

### Non-interactive

```sh
DOMAIN=agentport.example.com ACME_EMAIL=me@example.com ADMIN_PASSWORD='...' ./install.sh --with-gui
DOMAIN=agentport.example.com ACME_EMAIL=me@example.com ADMIN_PASSWORD='...' ./install.sh --with-hermes --build
```

### Pre-flight checks

- are 80/443 free?
- in local HTTP mode - whether the selected ports on `127.0.0.1` are free;
- will `DOMAIN` resolve;
- is the time synchronized (important for TOTP);
- is there enough RAM and disk;
- architecture - desktop GUI image only x86_64 (checked if `--with-gui` is enabled);
- whether Docker is included in autostart;
- whether ufw is active and whether 80/443 are open.

For automatic OS security updates: `ENABLE_UNATTENDED=1 ./initial.sh`.

If the ports are busy or there is already `.env`, the installation will stop.
To update an existing installation use:

```sh
./scripts/upgrade.sh
```

It will add new variables, regenerate configs and **not touch** the session
Authelia, 2FA and admin password. `FORCE=1 ./install.sh` - full only
reinstallation with new secrets.

### DNS

```
A   agentport.example.com        <IP>
A   *.agentport.example.com      <IP>
```

Wildcard covers `cli`, `gui`, `dsh`, `files`, `hermes`, `code`, `auth`.
You can also use separate entries - `install.sh` prints both options.

### Sign-in

The login, TOTP binding and code entry screens themselves are **Authelia**; we don't replace it
UI, and apply a pixel theme via `auth-proxy` (`authelia/assets/custom.css`).
`/2fa.html` - a separate portal instruction page (QR/Secret/URI, Firefox), it
does not sign in. If you see a bare Authelia page, the theme was not applied (see Diagnostics).

1. open `https://DOMAIN`;
2. Authelia: login and password;
3. at the first login - **One-Time Password → Register device** (if during installation
   not selected `TWO_FACTOR=0`);
4. Authelia will send a confirmation code; emails are not sent (notifier
   `filesystem`) - the code (8 characters) is in `authelia/notifications.txt`:
   `./scripts/2fa-code.sh` (or `make 2fa-code`);
5. enter the code - a QR will appear, scan into Google Authenticator / Aegis / 1Password;
6. portal.

The code step in Authelia 4.39 is mandatory and cannot be skipped, so the address
mail (`admin@agentport.localhost`) with filesystem-notifier - formality:
the letter is not sent, the code is immediately written to a file.

During installation, the wizard asks about 2FA. If you select "no", Authelia will
use one password at a time (`TWO_FACTOR=0`) - it’s easier, but less secure;
you can turn it back on in `/env.html` or `TWO_FACTOR=1` in `.env` + `./install.sh --upgrade`.

### Phone unavailable

TOTP is a common standard: the code can be generated on a computer if saved
Secret/URI (for example, in 1Password, Bitwarden or KeePassXC), without phone:

```sh
sudo apt install oathtool
oathtool --totp -b 'BASE32_SECRET'
```

If there is no secret, restore from the server (AUthelia CLI):

```sh
./scripts/2fa-recover.sh <user>            # remove old TOTP
./scripts/2fa-recover.sh <user> generate   # new otpauth:// for a desktop app
```

After `delete` enter your password - Authelia will offer to bind a new TOTP; add
it into the desktop application. If the CLI doesn't work, temporarily disable 2FA:
`TWO_FACTOR=0` to `.env` → `./scripts/migrate.sh` →
`docker compose up -d --force-recreate --no-deps authelia caddy auth-proxy`;
log in with your password, then return `TWO_FACTOR=1` and link a new TOTP.

`/env.html` is not suitable for this if you have not logged in yet; use server/SSH.

Theme style layouts; the actual Authelia 4.39 screens are identical in meaning and steps.

### Google Authenticator

- scan the QR in Google Authenticator;
- if the QR is not scanned, turn off the **QR Code** switch in the dialog, press
  **Secret** (base32) or take `secret=` from URI and Google Authenticator
  select “Enter setup key” (Time-based);
- in the dialogue, enter the 6-digit code from the application;
- email confirmation code - `make 2fa-code` (file notifier, no email).

If 6 code cells in Firefox do not accept input, complete registration once
in Chrome/Chromium: TOTP is stored on the server, Google Authenticator then works
in any browser. More details - `/2fa.html` (🔑 in the portal header).

## Deploy to a remote server

With one command from the local machine:

```sh
./deploy-remote.sh root@203.0.113.10 agentport.example.com me@example.com
```

The script checks SSH and `sudo -n`, synchronizes the code (without `.env` and
generated secrets), launches `initial.sh --install` and prints
URL and password (one time).

Options: `--dry-run`, `--update`, `--path`, `--skip-initial`, `--force`, `--yes`.

Requirements: SSH access, `sudo -n` for non-root, local `ssh`, `tar`, `openssl`.
The password is transmitted through a temporary file with 600 rights and is deleted after installation.

### Single-PC mode

If agentport is needed only on this computer, without a network:

```sh
sudo ./install.sh --local                 # without GUI
sudo ./install.sh --local --with-gui      # + desktop and browser
```

Self mode:

- selects a free block of ports `localhost` (usually `8080–8086`);
- lifts Caddy over HTTP and publishes ports only on `127.0.0.1`;
- does not start TLS, local CA, `/etc/hosts` and Authelia login;
- raises the remaining stack containers.

After installation, open `http://localhost:8080` (the port may be different -
The installer prints the final addresses). Default ports:

| Service | Port |
|---|---|
| portal | `8080` |
| CLI | `8081` |
| GUI | `8082` |
| DSH | `8083` |
| files | `8084` |
| VS Code | `8085` |
| Hermes | `8086` |

Ports can be changed in `.env` (`APP_PORT`, `CLI_PORT`, `GUI_PORT`, `DSH_PORT`,
`FILES_PORT`, `CODE_PORT`, `HERMES_PORT`), then execute
`./scripts/migrate.sh` and `./update.sh`. For manual start:

```sh
COMPOSE_FILE=compose.yaml:compose.localhost.yaml docker compose up -d
```

**Important:** Local HTTP mode works without login and 2FA. It is only available
from this machine via `127.0.0.1`; do not publish these ports to the network. If you need sign-in
via Authelia, use public domain or LAN mode below.

GUI is not installed by default: without `--with-gui` desktop and
the separate browser is not built, and the portal does not show their tools. Enable:
`sudo ./install.sh --local --with-gui`, or for an existing installation add
`GUI=1` to `.env`, `docker compose --profile gui up -d desktop browser` (ready
image; `--build` - if you build it yourself), then `./scripts/migrate.sh`.

Check local mode: `make check-auth` (for `LOCAL_HTTP=1` checks
HTTP portal) or `make doctor`.

## Remote SSH

Optional SSH access to container `shell` - for example, for VS Code Remote SSH
from a laptop, without a video stream and a browser.

1. Generate a key and add the public part:

   ```sh
   ssh-keygen -t ed25519 -f ~/.ssh/agentport -N ""
   mkdir -p ssh
   cp ~/.ssh/agentport.pub ssh/authorized_keys
   ```

   `ssh/authorized_keys` into `.gitignore` and does not fit into the image. In compose `ssh/`
mounts to `/opt/ssh:ro` and entrypoint copies the key to writable `~/.ssh`;
the generated agent keys live in `agenthome`.

2. Open a shell with an SSH port:

   ```sh
   docker compose -f compose.yaml -f compose.public.yaml -f compose.ssh.yaml up -d shell
   bash scripts/pod-sync.sh
   ```

   The SSH port publishes the anchor `agent-net` (the shell shares the network namespace with it).
   If compose recreated the anchor, `pod-sync.sh` reconnects the other containers.

   In local HTTP mode, replace `compose.public.yaml` with
   `compose.localhost.yaml`.

3. Check the input:

   ```sh
   ssh -p 2222 root@DOMAIN
   ```

4. In VS Code: **Remote SSH** → `root@DOMAIN:2222` → open `/workspace`
   (any other SSH client will do).

SSH works only with keys, the password is disabled, root - only with the key.
It is better not to publish port 2222 to the Internet without a firewall/Tailscale: this
full root access to the container.

`sshd` starts only if `ssh/authorized_keys` is not empty.

To prevent `update.sh` from re-creating the shell without an SSH port, export:

```sh
export COMPOSE_FILE=compose.yaml:compose.public.yaml:compose.ssh.yaml
```

(for local mode - `compose.localhost.yaml` instead of `compose.public.yaml`)
or run update with the same `-f`. Host keys
lie in volume `agenthome` and are undergoing container re-creation.

### From a phone

In the workspace, a key bar appears on the narrow screen: **Esc, Tab, Ctrl+C,
arrow keys, Enter**. The panel occupies one line and is dragged with your finger on the handle;
The position is saved, double tapping on the handle resets it down. The **Output** button opens the captured terminal text with
search and copy, **File** loads the file into `/workspace`.

Direct tab `cli.DOMAIN` panel does not show - use for phone
workspace mode.

## Shared `/workspace` in the GUI

Containers `desktop` and `browser` mount the same `workspace` as
CLI agents: the Selkies file manager in the browser also opens `/workspace`.
Browser - a separate single-app Selkies session along the path `/browser/` on the GUI host.
It is connected to `agent-net`, so it sees `localhost` agent servers and
available to them via CDP.

Files are created as root, so the shell container displays uid 1000 at startup
(`abc`) ACL on `/workspace` and default ACL on directories. If the file system
does not support ACL, the GUI editor will be able to read, but not write - check:

```sh
getfacl /workspace
```

## LAN access

If agentport is on your home computer and you need access only from devices
on the same Wi-Fi network, a public domain and Let's Encrypt are not required.

1. Set the local name and local CA to `.env`:

   ```sh
   DOMAIN=agentport.lan
   CADDY_GLOBAL=local_certs
   ACME_EMAIL=admin@agentport.localhost
   ```

2. Configure DNS so that `DOMAIN` and all its subdomains point to the LAN-IP server.
   In dnsmasq it's one line:

   ```
   address=/agentport.lan/192.168.1.50
   ```

   If the router does not support wildcards, add seven entries:
   `agentport.lan`, `cli.`, `gui.`, `dsh.`, `files.`, `hermes.`, `code.`, `auth.`.

3. Start the installation:

   ```sh
   ./install.sh
   ```

4. Install a local CA on the machine with the browser - details in the section
   "Certificate (local CA)." On the same machine:

   ```sh
   ./scripts/trust-local-ca.sh agentport.lan
   ```

5. Open `https://agentport.lan` from your phone or laptop.

Ports 80/443 must be accessible from the LAN; static server IP is better
secure it in DHCP so that DNS records do not break.

An alternative without installing a CA on devices is a public domain and DNS-01
(the certificate is issued through the DNS provider's API), but it's more complicated.

## Certificate (local CA)

The wizard asks about installing CA in a separate step (for `local_certs`). If
browser on another machine - answer “no” and run `trust-ca-client.sh` there.

Only needed in local Caddy mode: `CADDY_GLOBAL=local_certs` to `.env`
(local network or localhost). With a Let's Encrypt public certificate this
the section is not needed - browsers trust such a certificate themselves.

### On the same machine

If agentport and Chromium are on the same computer:

```sh
docker compose up -d caddy          # CA must already exist
./scripts/trust-local-ca.sh DOMAIN  # or: make trust-ca (domain from .env)
pkill -f chromium                   # fully close the browser
```

The script places the CA in the system storage and in **all** NSS databases: Chrome/Chromium
(deb `~/.pki/nssdb`, snap `~/snap/chromium/...`, flatpak `~/.var/app/...`),
Firefox; creates a snap/flatpak database, even if Chromium has never been launched.
The CA itself is stored in `caddy-root.crt`.

### Chromium on another computer

The CA is needed on the **browser machine**, not just on the server. On the server:

```sh
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt ./caddy-root.crt
scp caddy-root.crt scripts/trust-ca-client.sh user@client:~/
```

On the client:

```sh
sudo apt install -y libnss3-tools
./trust-ca-client.sh caddy-root.crt DOMAIN --ip <SERVER_IP>
pkill -f chromium
```

`--ip` will add `DOMAIN` and subdomains to the client’s `/etc/hosts` (if it does not have its own DNS).
Without `--ip` the script does not touch `/etc/hosts`, it only installs CA.

### Where the CA is installed

| Browser | NSS-base |
|---|---|
| Chromium/Chrome (deb) | `~/.pki/nssdb` |
| Chromium (Ubuntu snap) | `~/snap/chromium/current/.pki/nssdb` |
| Chromium/Chrome (flatpak) | `~/.var/app/org.chromium.Chromium/.pki/nssdb` |
| Firefox | `~/.mozilla/firefox/*/cert9.db` |
| Firefox (snap) | `~/snap/firefox/common/.mozilla/firefox/*/cert9.db` |

System storage (`/usr/local/share/ca-certificates`, `update-ca-certificates`)
is updated too, but Chrome/Chromium on Linux looks first at NSS.

### Verification

```sh
certutil -L -d sql:$HOME/snap/chromium/current/.pki/nssdb | grep -i agentport
# expected: agentport local CA    C,,
./scripts/check-cert.sh --domain DOMAIN   # or: make check-cert
```

`check-cert` shows the server certificate (issuer/SAN), CA in the system/NSS,
prints and verdict. On a client without Docker:

```sh
./check-cert.sh --domain DOMAIN --ca caddy-root.crt
```

### If it doesn't work

- `certutil: command not found` - `sudo apt install libnss3-tools`.
- CA is there, but without `C,,` - forced:
  `certutil -M -d sql:<database> -n "agentport local CA" -t "C,,"`
  (scripts `trust-*` already do this).
- Newer Chromium does not have `chrome://settings/certificates`; `chrome://certificate-manager`
  may not show NSS databases. Check with `certutil` and by opening the portal without a warning.
- `caddy` unavailable / “failed to copy CA” - `docker compose up -d caddy`;
  The script will take the saved `caddy-root.crt` or volume `caddy_data`. After `down -v`
  the CA is recreated; repeat `trust-local-ca.sh`.
- One server, and the browser is on another machine/user - CA is installed
  **on a machine with a browser**; `make check-cert` on the server only checks the server.
- `certutil` under sudo looks at `/root`; run it as your user or set `$HOME` to the
  browser user's home.
- If the server certificate issuer is not Caddy Local Authority, the local CA is not
  being used.

## Domain and hosts

`DOMAIN` is the public name of the portal. Services - subdomains:

| Host | What |
|---|---|
| `DOMAIN` | portal |
| `cli.DOMAIN` | terminal, `?arg=<tool>` |
| `gui.DOMAIN` | desktop |
| `dsh.DOMAIN` | DeepSeek Harness |
| `files.DOMAIN` | dufs |
| `hermes.DOMAIN` | Hermes Desktop |
| `code.DOMAIN` | VS Code (OpenVSCode Server) |
| `auth.DOMAIN` | Authelia |

The domain can be any and of any nesting. Another user simply points out
your `DOMAIN` - you don’t need to change anything in the code.

Non-standard layout - override hosts:

```sh
APP_HOST=app.example.com CLI_HOST=terminal.example.com ./install.sh
```

Variables: `APP_HOST`, `CLI_HOST`, `GUI_HOST`, `DSH_HOST`, `FILES_HOST`,
`HERMES_HOST`, `AUTH_HOST`. `install.sh` writes them to `.env` and to `portal/hosts.js`.

## Configuration

### Which agents to build — `tools.conf`

```
claude=1
codex=1
gigachat=1   # Python 3.13 + GigaChat CLI, ~0.3 GB
hermes=0     # heavy: ~2.8 GB and ~15 minutes to build
```

`1` - bet, `0` - skip. After editing: `./install.sh --build` or
`BUILD=1 ./update.sh`. Hermes in `tools.conf` controls the look option
(`shell`/`shell-hermes`) and profile. The portal itself will hide inaccessible tools,
which are not in the image.

`tools.conf` — local file (in `.gitignore`); template - `tools.conf.example`.
`install.sh`/`migrate.sh` create it from a template if it is missing, so
`git pull` no longer conflicts with the selected agent set.

Global npm packages are listed in the same file, for example
`npm_packages=revdeck@0.22.0 @alibaba-group/open-code-review@1.14.16 playwright@1.66.1 @playwright/mcp@0.0.88 typescript@7.1.2 tsx@4.23.16`.
The default list includes Playwright and its MCP server; an existing
`tools.conf` is not migrated automatically, so add the missing packages to
`npm_packages` and rebuild the shell image to enable them.

### `.env` variables

| Variable | Destination |
|---|---|
| `DOMAIN`, `ACME_EMAIL` | domain and email for Let's Encrypt |
| `APP_HOST`…`AUTH_HOST` | service hosts (including `CODE_HOST`) |
| `TZ` | time zone |
| `HERMES_WEB_PASSWORD` | Hermes Desktop password (login `agentport`) |
| `HERMES` | `1` - Hermes CLI + Desktop (profile `hermes`), `0` - without it |
| `SHELL_IMAGE`, `SHELL_TARGET` | image and target shell (`shell` or `shell-hermes`) |
| `POWER_IMAGE`, `DESKTOP_IMAGE` | power and GUI images (GHCR by default) |
| `GLM_API_KEY` | optional key Z.ai |
| `GIGACHAT_CREDENTIALS` | GigaChat Authorization Key (base64 `client_id:client_secret`) |
| `GIGACHAT_SCOPE`, `GIGACHAT_MODEL` | scope (default `GIGACHAT_API_PERS`) and model |
| `GUI` | `1` - GUI (desktop and browser), `0` - server only |
| `TWO_FACTOR` | `1` - TOTP required, `0` - password only (not recommended) |
| `AGENTPORT_REPO_PATH` | path to the repository on the host (for `/api/env`, calculated) |
| `SSH_PORT` | SSH port (Remote SSH) |
| `SHELL_MEM`, `SHELL_CPUS` | Shell container RAM/CPU (default 6g/4) |
| `CODE_MEM` | VS Code container RAM (default 2g) |
| `DESKTOP_MEM`, `DESKTOP_CPUS` | Desktop RAM/CPU (5g/2) |
| `DESKTOP_WIDTH`, `DESKTOP_HEIGHT` | desktop resolution (1280 / 800) |
| `BROWSER_MEM`, `BROWSER_CPUS` | Selkies+Chromium browser RAM/CPU (4g/2) |
| `DESKTOP_LANG` | desktop language: `ru_RU.UTF-8` or `en_US.UTF-8` |
| `SLEEP_AT`, `SLEEP_SERVICES` | Auto-sleep heavy services |

Global variables for applications and CLI are added to `/env.html` and stored
separately in `.env.global` (created `install.sh`/`scripts/migrate.sh`, not in git
gets in, is included in the backup).
When upgrading an existing installation, first run `./update.sh` or
`./scripts/migrate.sh` - otherwise `docker compose` will not find the file `env_file`.

Example - [.env.example](.env.example).

## Environment variables in the UI

`/env.html` (⚙ in the portal header) shows the configuration from `.env`: domain, email,
TZ, 2FA, `HERMES`, images, GigaChat, resources, SSH port, autosleep and secrets
(Hermes, GLM key, GigaChat password - in fields like password). Computed hosts and `AGENTPORT_REPO_PATH` are shown only
for reading.

On the same page you can add an arbitrary **global variable**:
name and meaning. They are stored in `.env.global` and through `env_file` they reach
containers `shell`, `desktop`, `browser`, `files`, `hermes`, `code` and `dsh`.
The value is stored as one line (spaces, quotes and `$` are supported);
names already occupied by agentport (`.env`, system like `PATH`/`HOME`, internal
compose variables) are not accepted.

This is a global layer: project `.env.project` are still connected for
specific project.

Several fields can be edited at once: changed rows are highlighted, and new
global variables and deletions accumulate until saving. The single **"Save
changes"** button writes all edits to `.env`/`.env.global` and does not restart
services. **"Reapply everything"** applies the already saved files: it checks
the config, regenerates `authelia/`, Caddy and `portal/hosts.js`, pulls images
and recreates services including `shell`, `code`, `dsh` and `git-auth-helper`;
active tmux sessions restart and are restored. It does not change variable
values.

Saving and applying:

1. "Save changes" writes values to `.env` (known fields) and `.env.global`
   (global variables), including additions and deletions;
2. "Reapply everything" runs `scripts/check-env.sh` (invalid changes are not
   applied), `scripts/migrate.sh` (Authelia/Caddy configs, `portal/hosts.js`),
   `docker compose pull`, and recreates services;
3. when `.env.global` changes, agent containers are recreated, so `shell` with
   tmux sessions restarts too;
4. `HERMES` switches `shell`/`shell-hermes` and the `hermes` profile; `GUI`
   enables/disables the `gui` profile. `power` does not recreate itself.

The legacy `PUT/DELETE /api/env` endpoints still save and immediately trigger
apply; `/env.html` uses batch `POST /api/env/batch` and a separate
`POST /api/env/apply`.

## Secrets and connectors

The `/secrets.html` page (⚙ → "Secrets and connectors") is a separate layer for
secrets whose values must not be readable by agents. It does not replace or
change `/env.html`: global variables keep working as before, while secrets are
stored in `secrets/` (mode `700`, files `600`, excluded from git and images).

How it works:

1. **Secret** — an arbitrary name and value. The value is written once and never
   shown again; the API returns metadata only.
2. **Connector** — binds a secret to an upstream: type `http` (reverse proxy with
   header injection) or `mcp` (streamable-http MCP proxy), with model/tool
   allowlists and `env-inject` templates (`{{base_url}}`, `{{capability}}`).
3. **Capability** — an agent receives the connector URL and a time-limited token
   (7 days by default, revocable),
   not the secret value. The broker validates the token and injects the real key
   into the upstream request. Tokens can be revoked or reissued.
4. **Env injection** for tools happens at launch (`agentport-env <tool>`), not
   through `.env.global`. Without configured connectors, sessions behave as before.
5. **Git · SSH** — on `/git.html` you can choose a secret from "Secrets and
   connectors" for `gh`/`glab` and log in with a hidden token: the value is not
   shown, and `power` sends it only to the trusted `git-auth-helper` (see below).

For an MCP client (for example, DSH), copy the connector URL
`http://connector-broker:8096/c/<id>` (plus `/mcp` if the server requires it) and
the `broker token` from the connector card. For OMP, bind `env-inject` to the
`omp` tool, for example:

```
OPENAI_BASE_URL={{base_url}}
OPENAI_API_KEY={{capability}}
```

The broker runs under the `connectors` compose profile and is started with the
"Apply" button (`connector-broker` service); global variables and the `shell`
container are not touched. See
[docs/PLAN-secrets-connectors.ru.md](docs/PLAN-secrets-connectors.ru.md) for the
design rationale and tests.
If `FIGMA_API_KEY` is set, `power` creates the `figma-developer-mcp` connector
and starts the broker when needed (see below).

If the agent environment sets `HTTP(S)_PROXY`, add `connector-broker` to
`NO_PROXY` so requests to the broker stay direct. The broker itself connects to
upstreams directly and does not read proxy variables; the upstream must be
reachable from its network (for a host service, use `host.docker.internal`).

### Global Figma MCP

The `figma-developer-mcp` service runs by default and gives every CLI agent MCP
access to Figma without putting `FIGMA_API_KEY` into agent containers:

- it reads only the `FIGMA_API_KEY` secret from `secrets/` and serves Streamable
  HTTP MCP at `http://figma-developer-mcp:3333/mcp` on the internal `net_mcp`
  network, reachable only by `connector-broker` (no host port is published);
- the MCP process runs as `nobody`, so other secrets are inaccessible; changing
  the secret value restarts the MCP process;
- `power` automatically creates (or maintains) an internal public connector
  `figma-developer-mcp` and starts `connector-broker` when needed; agents use
  the internal route
  `http://connector-broker:8096/c/figma-developer-mcp/mcp` without a separate
  broker token;
- while the secret is absent the service waits and global MCP configs are left
  untouched;
- once the secret and connector are ready, the shell adds an entry named
  `figma-developer-mcp` to the user-level (global) configs of Claude Code,
  Codex, OMP, Qwen, Cursor, Grok Build, Kimi Code, Devin, Antigravity,
  OpenCode and Hermes;
  DSH receives it through `--patch /opt/dsh/figma-mcp.patch.yml` for all AgentPort
  DSH projects and sessions;
- `download_figma_images` writes into the shared `/figma-images` volume, which
  is also mounted in shell, DSH, VS Code and Hermes, so the paths returned by
  the tool are readable by the agent.

Existing entries named `figma-developer-mcp` are not overwritten, and project
configs (for example `.mcp.json`) may take precedence over global ones. If Figma
was already configured per project via stdio/`FIGMA_API_KEY`, remove the
project-level entries to avoid duplicates and keep the token out of the project.

The existing `figma` connector in the broker (`/c/figma`) stays a REST proxy to
`api.figma.com`; it is **not** an MCP endpoint. It remains available for direct
REST calls, while MCP clients are configured to use `figma-developer-mcp`. GLM
uses the global Claude Code config, Hermes uses `~/.hermes/config.yaml`, and
the GigaChat CLI has no native MCP config.

All agents inside the pod can reach `figma-developer-mcp` (there are no
per-project grants yet); the secret remains confined to the service, and the
service itself is reachable only from the broker. The public MCP route does not
leave the pod's internal networks.
If you add `FIGMA_API_KEY` after DSH has already started, restart the DSH
container (`docker compose restart dsh`) so the patch is applied.

## Uninstall

```sh
make uninstall        # stack, volumes, images, CA, hosts, configs; repository remains
make purge            # same + delete repository directory (prompts for confirmation)
```

Or directly:

```sh
./scripts/uninstall.sh                 # prompts for confirmation
./scripts/uninstall.sh --yes           # no questions
./scripts/uninstall.sh --purge-repo --yes   # completely, including the directory
./scripts/uninstall.sh --dry-run       # show what will be deleted
```

Deletes containers, networks and named volumes of the project, images `agentport-*` and
`ghcr.io/katrov/agentport/*`, entries in `/etc/hosts`, local CA from system trust
and NSS, `.env`, `.env.global`, `authelia/configuration.yml|users_database.yml|db.sqlite3`,
`portal/hosts.js`, `caddy-root.crt`, `tools.conf`, `backups/`.
Does not touch shared images (caddy, authelia, nginx), firewall and TOTP in
authenticator - delete them manually. `--keep-backups`, `--keep-ca`,
`--keep-images`, `--dry-run` - options.

## Security

- sign-in via Authelia; by default `two_factor` (with `TWO_FACTOR=0` - password only);
- agents, DSH, Hermes and VS Code have root **inside their containers**, but not
  on the host; this is one trust zone with a shared `HOME`, network and PID;
- global variables from `.env.global` (permissions `600`, not included in git)
  are passed to applications and the CLI; like other envs, they are visible in `docker inspect`;
- `ttyd`, `dufs`, `dsh`, `hermes`, `code` are not published outside - only through Caddy;
- networks: `net_edge` (caddy+cli-proxy+agent-net), `net_front` (caddy+files/desktop),
  `net_auth` (internal: caddy+auth-proxy+authelia), `net_power` (internal: caddy+power+docker-proxy);
  agents do not see Authelia/files/desktop/power directly;
- shared `localhost`: shell, DSH, Hermes, VS Code, browser and CDP bridge connected
  to `agent-net`; browser web pages can therefore access internal
  pod ports (DSH, Hermes, VS Code, dev servers). Don't put services in the pod
  which cannot be shown to the browser;
- `power`: without raw `docker.sock` - through `docker-socket-proxy` (allowlist:
  containers/images/networks/volumes, POST, BUILD/SYSTEM - to clean up the build
  cache and `/system/df` on the Docker page; without exec/swarm/auth/secrets).
  This is needed for env apply and backups, so RCE in power still exposes the
  permitted Docker operations — the residual risk is described in [SECURITY.md](SECURITY.md);
  the code and scripts in the repository are mounted by ro, rw is left for `.env`,
  `.env.global`, `.env-apply.log`, `tools.conf`, `authelia/`, `portal/` and
  `backups/`; the API is protected by Authelia;
- VS Code runs as root in shared `HOME` and with `--without-connection-token`
  (sign-in is enforced by Caddy/Authelia); its settings are in `codehome`, and `/workspace`
  is also available to the GUI/uid 1000 via ACL;
- Caddy strips incoming `Remote-*` before `forward_auth`; mutating APIs
  (`/api/power`, `/api/env`, `/api/git`, `/api/projects`, `/api/sessions`)
  require `X-Agentport: 1` (CSRF) and validate `Origin`/`Sec-Fetch-Site`;
  the Authelia cookie is `SameSite=Lax`;
  rate limit 60/min (power/git/projects) and 300/min (sessions) per user/IP,
  HTTP timeout 15s; exceeding the limit returns 429;
  action audit — `/var/log/agentport/audit.log` in volume `auditlog`
  (`docker compose exec power cat /var/log/agentport/audit.log`);
- secrets (`.env`, `authelia/`) are not committed; `.env` - `600`; backups - `umask 077`, 600;
- Caddy limits the body of requests (1 GB for uploading projects; servers limit JSON bodies separately); projects: `projects/api.py` (port 8095),
  clones use the shell's git credentials, slugs are validated, and deletion is irreversible;
- SSH keys only; the project is designed for a single owner.

If you find a vulnerability - [SECURITY.md](SECURITY.md).

## Operations

```sh
make start     # full start/install via wizard (./start.sh)
make up        # start the configured stack (without GUI)
make gui       # add the GUI desktop
make logs      # logs
make ps        # status
make backup    # backup
make update    # update with session protection
make upgrade   # migration + update without resetting secrets (pull prebuilt images)
make vpn       # enable VPN mode (after connecting VPN on the host)
make vpn-off   # disable VPN mode and restore normal networks
make audit     # secrets and permissions audit
make test      # Python API unit tests
make check-tls # quick TLS check (hosts, CA, NSS)
make trust-ca  # install local CA on this machine (domain from .env)
make 2fa-code  # TOTP code from notifications.txt
make check-env # validate .env
make ports     # who holds 80/443 (processes and containers)
make check-auth # Caddy → auth-proxy → Authelia, theme and 2FA
make check-cert # certificate diagnostics: issuer/SAN, CA in system/NSS
make reset-2fa  # reset TOTP (DB backup), re-enroll
make recover-2fa # sign in without the old phone (USER=...)
make fix-perms  # restore repository file ownership (if something was written as root)
make uninstall  # delete stack and data (repository remains)
make purge      # completely, including the repository directory
```

CI (`checks`) runs unittest, shellcheck, hadolint and `docker buildx --check`.

### Updates and sessions

`tmux`-sessions live inside the `shell` container. Rebuilding or restarting the container terminates them. `update.sh` checks active
sessions and refuses to recreate `shell` without `FORCE=1`. `tools.conf` is stored
locally, so `git pull` does not fail because of it.

`update.sh` by default **downloads ready-made images** (progress by layers is visible in
output `docker compose pull`); `BUILD=1 ./update.sh` — rebuild locally
(for example, after editing `tools.conf`).

The agent dialogues themselves are saved in volume `agenthome`. After re-creation
container sessions are stopped and started from the workspace (with the button
“Enable” in the panel header or by launching an instance in the sidebar; otherwise
auto-restore at startup): layout from tmux-resurrect + resume command
(See “Session recovery”).

To update with migration `.env` and configs:

```sh
./scripts/upgrade.sh
```

### Update via button

In "Management" there is a page **"System update"** (`/update.html`). Button
runs a separate helper container on the host: it does `./backup.sh`,
`git pull --ff-only`, then `./update.sh` (pull images and recreate
containers) and `scripts/update-health.sh`. The helper is not part of compose, so it survives
the recreation of `power`, and the result and log are written to
`.agentport-update.rc` / `.agentport-update.log`. If the update fails, the health-check helper rolls back the repository to the previous
commit, restores configs from backup and returns the previous image IDs.

The page shows the installed version/commit, active tmux sessions and a step list
(backup, update, health check). It also displays the backup path and a rollback
notice, and works with an update banner in the workspace that offers a reload after
success.

- by default `update.sh` does not touch `shell` with active tmux sessions; a
  force-refresh checkbox is available on the update page;
- helper takes the image and repository path from the container labels `power`, so
  the update also works in a non-standard installation directory;
- if `git pull` could not reach the remote (for example, there are no SSH keys),
  the images will still be updated, but the error will appear in the log;
- after the update, the helper uses the new `power` image, and subsequent
  `git pull` runs are performed by the new `update.sh` — that is how agentport updates itself;
- the helper receives the Docker socket and host repository directory; this is a
  deliberate privilege elevation for `power` self-update (see `docs/SECURITY.md`);
- volume data is not rolled back automatically — only code, configs and images;
  the path to the backup is written to the log.

### Backup and restore

```sh
./backup.sh                          # all volumes + configs into backups/
KEEP=14 BACKUP_DIR=/mnt/bak ./backup.sh
CONFIRM=1 ./restore.sh backups/20261206-120000
```

Encrypted backup (AES-256, password is not stored in the repository):

```sh
BACKUP_PASSPHRASE='long-passphrase' ./backup.sh
BACKUP_PASSPHRASE='long-passphrase' CONFIRM=1 ./restore.sh backups/20261206-120000
```

The files receive the extension `.tgz.enc`. Store the password separately from the backup.
Without the password, `restore.sh` refuses to restore encrypted files.

Each backup contains `SHA256SUMS`; `restore.sh` verifies checksums
before containers are stopped and restored. For a copy not on the same disk, set
`BACKUP_DIR=/mnt/...` - the destination directory is also supported in `backup.sh`.

Authelia (2FA) base lives in named volume `authelia_data` (`/data/db.sqlite3`)
and is backed up **consistently** via `sqlite3 .backup` to `authelia-db.sqlite`
(including WAL); restore puts it back into volume.

### Auto-sleep

By default, `desktop`, `browser`, `dsh`, `hermes` stop at 03:00;
`SLEEP_AT=""` turns it off, `SLEEP_SERVICES` sets the list.
Manual start: `POST /api/power/sleep`.

## Agents and authorization

Authorization is almost always designed for a remote browser:

| Agent | How to sign in |
|---|---|
| Claude Code | `claude setup-token` - open URL and paste code |
| Codex | `codex login --device-auth` |
| Kimi | `kimi login` — device-code |
| Grok Build | `grok login` — open the link (or ask for a device code) and sign in; or `GROK_BUILD_API_KEY` |
| OpenCode | `opencode auth login` |
| oh-my-pi | `omp login` - select provider, OAuth or `--api-key` |
| Qwen | `qwen --openai-api-key ...` |
| Hermes CLI | `hermes portal login --no-browser` (at `HERMES=1`) |
| Devin | `devin auth login` |
| GLM | `glm` - Z.ai key on first launch |
| GigaChat | `GIGACHAT_CREDENTIALS` (Authorization Key) to `.env` / `/env.html`; model `GigaChat-2`; the certificate of the Ministry of Digital Development is already in the form |

Tokens are stored in `/root` (volume `agenthome`).

**Grok Build** is xAI's terminal coding agent (`grok`), the successor to the
Cursor CLI. AgentPort installs it from the official unified installer at a
pinned version into `/opt/grok`; `PATH` finds `/usr/local/bin/grok`, while auth
and sessions stay in `~/.grok`. The legacy Cursor Agent is not shipped.

### SSH and Git CLI

Separate screen `/git.html`:

- releases the ed25519 key to `~/.ssh` (agenthome) and shows the public one for copying;
- the same key is available in `~/.ssh` of all agent containers and applications
  (`shell`, `dsh`, `hermes`, VS Code share `agenthome`; GUI and browser receive the
  uid 1000 copy via volume `sshkeys`), and for `github.com`/`gitlab.com`
  `StrictHostKeyChecking=accept-new` is enabled in advance;
- GitHub: device-code (`gh auth login --web`) or Personal Access Token;
- GitLab: Personal Access Token (glab 1.53 does not support device-code), scopes `api`, `write_repository`.
- Hidden token: choose a secret from "Secrets and connectors" in the host row and
  click "Log in with secret". The value is never shown or written to the project;
  `power` reads it and sends only that token to the trusted `git-auth-helper`,
  which performs the `gh`/`glab` login. As with a regular login, the token is
  then stored in the CLI config in the shared agent home, so re-run the login
  after rotating the secret.

GitHub and GitLab can be multiple hosts: at `/git.html` for each
provider, hosts are added, and the token is entered separately for each host
(`--hostname`). The host from `.env` (`GH_HOST`/`GLAB_HOST`) remains the host for
default; the rest are stored in `~/.agentport/git-hosts.json`.

### GitLab over VPN

If the error looks like `ssh: connect to host gitlab.example.com port 22:
Connection timed out`, it is not a key or permission problem: the container cannot
establish a TCP connection to the host. On macOS Docker Desktop runs in a separate VM,
and host VPN routes (including Cisco AnyConnect) are not always visible to it.
GitHub is accessible because it is on the public Internet.

Check separately on the host and in the container:

```sh
# on the host — should work
ssh -T git@gitlab.example.com

# in the container — this is often where the problem shows up
docker compose exec shell sh -lc '
  getent hosts gitlab.example.com
  timeout 5 bash -c "</dev/tcp/gitlab.example.com/22" && echo "tcp ok" || echo "tcp fail"
'
```

If it works on the host but not in the container:

- check that GitLab SSH is listening on port 22 - take the Clone URL from
  GitLab pages (often there `ssh://git@host:2222/...`);
- setting up a proxy in Docker Desktop (Settings → Resources → Proxies) or
  set `HTTP_PROXY`/`HTTPS_PROXY` in `.env` and clone via HTTPS;
- to access via SSH proxy, set `GIT_SSH_COMMAND` in `.env`
  (for example, with `ProxyCommand`);
- if `GIT_SSH_COMMAND` is not specified, it is used in all agent containers
  `ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new` (an empty value
  is used to break `git clone`/`ls-remote` over SSH);
- for self-hosted GitLab, specify `GLAB_HOST=gitlab.example.com` in `.env`
  (for GitHub - `GH_HOST`), otherwise `glab`/`gh` will go to public domains.

Proxy variables from `.env` (`HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`,
`NO_PROXY`) and `GIT_SSH_COMMAND` are passed to all agent containers: `shell`,
`code`, `desktop`, `browser`, `dsh`, `hermes`. This covers git/curl/HTTP clients, but
does not provide a route for arbitrary TCP protocols. On macOS + Docker Desktop
routes and DNS VPN are configured by a separate command `./vpn.sh` (below). If
VPN routes in Docker Desktop are unavailable, proxies remain on the host or
VPN client inside a Linux VM running Docker; on Linux with regular Docker
Host VPN routes are usually visible to containers via NAT (check `ip_forward`,
firewall and split-tunnel VPN client policy).

Agent containers resolve `host.docker.internal` via
`extra_hosts: host-gateway` so the proxy running on the host is available
from the inside (he should listen not only to the loopback). This is a backup route for
HTTP(S), when you don’t want to forward VPN-DNS to Docker. DSH reads
`HTTP(S)_PROXY` at start; It does not support SOCKS.

After changing `.env` execute `./scripts/migrate.sh` and recreate `shell`
(and also `code`/`desktop`/`browser`/`dsh`/`hermes` when changing proxy):
`./update.sh`, with active tmux sessions - `FORCE=1 ./update.sh`.

Agent dialogues are stored in `agenthome`; after the container is recreated, they are returned by resume commands (see “Restoring sessions”).

### Corporate resources behind VPN

Installation and regular updates are independent of VPN: `./install.sh` and
`./update.sh` do not launch VPN setup and do not enable `compose.vpn.yaml`.
Therefore, images and packages can be downloaded with VPN turned off, and VPN mode
apply as a separate command after installation.

When the VPN on the host is connected, run:

```sh
./vpn.sh
```

The command finds VPN DNS servers (on macOS via `scutil`/`route`, on Linux
via `resolvectl`/`/etc/resolv.conf` and `ip route get`) and generates locally
`compose.vpn.yaml` - it is in `.gitignore` and does not go into the repository. Then
settings are applied via `./update.sh`. In `compose.vpn.yaml`:

- the `agent-net` anchor receives the VPN DNS servers and a public fallback; all
  containers under it (`shell`, `browser`, `hermes`, `code`, `dsh`) inherit its
  `/etc/resolv.conf`, while `desktop` is configured separately (it has its own namespace);
- networks `net_edge`, `net_front`, `net_auth`, `net_power` are moved to reserved
  ranges (`198.18.0.0/15`, with `198.19` or `100.64.252.0/22` as fallbacks) so the
  Docker bridge does not intercept traffic to internal addresses.

If the DNS VPN or the composition of services has changed, just repeat `./vpn.sh`.
The `compose.vpn.yaml` composition change recreates the entire stack - portal, DSH and
other services will restart temporarily. If tmux sessions are active in `shell`,
the update will refuse to complete them: save your work and run `FORCE=1 ./vpn.sh`.

When VPN is no longer needed:

```sh
./vpn.sh --off
```

The command removes the generated override and returns normal Docker networks.
Without `./vpn.sh` containers work as usual, but only public ones are visible
resources and DNS of the host - VPN-DNS and VPN routes are not mixed with them.

Checking from the container:

```sh
docker compose exec dsh sh -lc 'getent hosts internal.example.com'
```

After that `web_fetch` DSH, `curl`, `git`/`gh`/`glab` in agent containers
go to internal names.

On Linux with a regular Docker Engine, VPN routes are usually already visible to containers, and
this mode additionally corrects split-DNS and subnet crossing. If
Docker Desktop on Linux runs in a separate VM, VPN on the host does not connect to it
gets there - you need a VPN inside the VM or a proxy on the host.

Without VPN mode, Docker gives agentport addresses from `172.16.0.0/12` to networks, and if
VPN-DNS or internal networks are also in this range, the container goes to the local
docker bridge instead of VPN. Diagnostics:

```sh
dscacheutil -q host -a name internal.example.com   # macOS
getent hosts internal.example.com                  # Linux
docker compose exec dsh sh -lc 'getent hosts internal.example.com'
```

If the host resolves the name, but the container does not, run `./vpn.sh` and check it
conclusion. If there are no routes in Docker Desktop at all (TCP to internal IP is not
rises), a proxy on the host with VPN will help (see above about `HTTP(S)_PROXY`) or
VPN client inside a Linux VM running Docker.

### Links from the CLI

From the agent terminal, you can open the link in a shared browser:

```sh
open-url https://github.com/katrov/agentport
```

From shell, DSH, Hermes and VS Code terminal, `localhost` also works:

```sh
open-url http://localhost:5173
```

They all share a network namespace with the browser, so the server listening
`127.0.0.1` or `localhost` in any tool, available at the same address
to the rest.

If the shared browser is not available, the command will open Chromium on the GUI desktop
(this requires running `desktop`).

### Shared browser and CDP

The Browser tile opens a separate Chromium without XFCE. Other agents may
manage it via Chrome DevTools Protocol:

- in shell, DSH, Hermes and VS Code - `BROWSER_CDP_URL=http://127.0.0.1:9222`;
- from the GUI desktop - through the internal proxy Caddy `http://caddy:9223`
  (this port is not published to the host).

Chromium listens to CDP only on loopback `127.0.0.1:9222` in the shared network
namespace pod, so agents go there directly. Nginx bridge `browser-cdp`
in the same namespace publishes `:9223` for desktop/Caddy, rewrites `Host`
for Chrome and replaces the returned WebSocket-URL with the address it came from
client.

Checking and opening a tab:

```sh
curl -s http://127.0.0.1:9222/json/version
curl -s -X PUT 'http://127.0.0.1:9222/json/new?https%3A%2F%2Fexample.com'
```

Playwright is installed globally in the shell image (`playwright` in `PATH`,
`NODE_PATH=/usr/local/lib/node_modules`) and does not download its own browsers
(`PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1`). Attach it to the shared browser over CDP:

```js
const { chromium } = require("playwright");

(async () => {
  const browser = await chromium.connectOverCDP(process.env.BROWSER_CDP_URL);
  const context = browser.contexts()[0] ?? await browser.newContext();
  const page = context.pages()[0] ?? await context.newPage();
  await page.goto("https://example.com");
})();
```

The shared browser is available while the `browser` service is running (GUI
profile). For Puppeteer, use `puppeteer.connect({ browserURL: process.env.BROWSER_CDP_URL })`.

`@playwright/mcp` is installed globally as `playwright-mcp`; in the shell image
`PLAYWRIGHT_MCP_CDP_ENDPOINT` already points to the shared browser. Register the
server in your agent's MCP configuration to use it.

CDP does not have separate authentication: `9222` - loopback in the pod, `9223` - only
internal port, so don't publish them to the host. Links from GUI applications to
desktop also first try to open in a shared browser via
`xdg-open`, and if it is unavailable, they open in the Chromium desktop.

## Structure

```
Caddyfile              routes and TLS
Caddyfile.localhost    HTTP routes for local mode (without Authelia)
compose.yaml           services
compose.public.yaml    publish 80/443
compose.localhost.yaml publish localhost ports on 127.0.0.1
Dockerfile             multi-stage: base (+ OpenVSCode Server) / shell / shell-hermes
tools.conf             which agents to build
initial.sh             clean host preparation
deploy-remote.sh       one-command deploy to a remote server
start.sh               thin wrapper: runs install.sh
install.sh             host + resources + configuration + install
update.sh              update with session protection
vpn.sh                 enable/disable VPN mode (after connecting VPN)
backup.sh / restore.sh backup and restore
portal/                portal (PWA), workspace, projects.html, team.html, tasks.html, env/2fa/status
authelia/              login config and assets
auth-proxy/            nginx injecting the pixel theme into Authelia
browser-cdp/           CDP nginx bridge (:9223 → loopback Chrome 9222 in the pod)
cli-proxy/             nginx in front of ttyd: disables the browser context menu
desktop/               webtop + Chromium + xdg-open/launcher
sessions/              tmux/session API, team scheduler, task worktrees and integration
projects/              projects API: list/create/clone/delete
git/                   SSH keys and gh/glab auth API + git-auth-helper
power/                 container management/auto-sleep/env (+ its own Dockerfile)
shell/                 bashrc/profile: ble.sh, fzf, history, git-prompt
bin/                   agentport, agentport-status, open-url
scripts/               wizard, helpers, install-hermes.sh, push-sender.js, agentport-browser.js
shell/skills/          agentport skill for Claude Code/Codex/OpenCode/DSH
tests/                 unittest: sessions/git/power/projects/portal JS
docs/                  architecture, security, troubleshooting, contributing (EN/RU)
dsh/, hermes-web/      web interface gateways
```

## API

The internal APIs only listen to the compose network; outside - Caddy + Authelia.

**power** (`power:8093`, route `/api/power*`): `GET /api/power/events?stream=status|services|update|backups` - SSE snapshots for live control pages.

**sessions** (`shell:8092`, route `/api/sessions*`):

| Method | Path | What |
|---|---|---|
| GET | `/` | sessions, available, statuses, activity, projects, session_projects |
| POST | `/status?name=&state=` | agent status (`working`/`waiting`/`done`/`unknown`) |
| POST | `/start?name=` / `/kill?name=` | start/stop tmux session |
| POST | `/send?name=&key=` | key in tmux (`ctrl-c`, `esc`, ...) |
| GET | `/capture?name=&lines=` | last output |
| GET | `/wait?name=&timeout=&for=done\|exit` | wait for process progress/exit to complete |
| GET | `/events` | SSE event stream (`status`/`start`/`kill`/`restore`/`type`) |
| POST | `/type?name=&enter=1` | enter text into the panel (body - text) |
| POST | `/restore` | restore sessions and agents |
| GET/PUT | `/api/clipboard` | server clipboard |
| GET | `/api/sys` | disk/memory/load/uptime |
| GET | `/api/push/key` | VAPID public key |
| POST | `/api/push/subscribe` / `/unsubscribe` | Web Push Subscriptions |
| PUT | `/upload?name=` | file to `/workspace` |

**agent** (`shell:8092`, route `/api/agent*`):

| Method | Path | What |
|---|---|---|
| GET | `/api/agent/capabilities` | available commands, browser/CDP, notifications and UI clients |
| POST | `/api/agent/open` | `{"url":"https://..."}` — open in the shared browser |
| POST | `/api/agent/notify` | `{"title","body","url","tag"}` — SSE/Notification and Web Push |
| POST | `/api/agent/ui` | `{"action":"open\|focus\|page\|project", ...}` — open/switch workspace panel or project page |

**git** (`shell:8094`, route `/api/git*`): `GET /`, `POST /ssh`, `POST /auth/gh`, `POST /auth/token?provider=gh|glab`, `POST /auth/cancel`.

**secrets** (`power:8093`, route `/api/secrets*`): `GET /api/secrets` —
secret metadata; `POST /api/secrets` — save; `DELETE /api/secrets?id=`;
`POST /api/secrets/git-auth` — `{"id","provider","host"}`: sign in to `gh`/`glab`
with the selected secret (the value is never returned).

**projects** (`shell:8095`, route `/api/projects*`):
`GET /api/projects` - list; `POST /api/projects` - `{mode:"empty"|"clone", …}`;
`DELETE /api/projects?slug=` — delete (irreversible).

**power** (`power:8093`, routes `/api/power*`, `/api/env*`):
`GET /api/power/status` — service status (`desktop`, `browser`,
`dsh`, `hermes`, `files`, `code`) and `health` (`starting`/`healthy`/`unhealthy`)
via Docker API; `POST /?service=&action=start|stop`
(start/stop: `desktop`, `browser`, `dsh`, `hermes`), `POST /sleep`, `GET /api/env`,
`POST /api/env/batch` — batch write `.env`/`.env.global` without applying,
`POST /api/env/apply` — apply saved files (recreates shell/code/dsh and Caddy);
`PUT/DELETE /api/env?key=&value=` (for global variables add `&scope=global`) — legacy
API that writes and immediately applies.

## CLI

The image contains `agentport` - both the agent-access CLI and a wrapper over the sessions API:

```sh
agentport status
agentport start codex
agentport wait codex --for done --timeout 600   # wait for the turn to finish
agentport wait codex --for exit                 # wait for the process to exit
agentport capture codex --lines 80
agentport send codex --text "fix the tests"
agentport send codex --key ctrl-c
agentport watch                                 # SSE status stream

agentport open https://example.com              # shared Chromium
agentport browser tabs --json
agentport screenshot /workspace/shot.png        # default: /workspace/agentport-screenshot.png
agentport notify "Need review" --title codex
agentport panel open claude --project my-app    # show in the open workspace
agentport panel focus codex
agentport project open my-app
agentport upload ./report.pdf
agentport capabilities                          # JSON capability map
agentport skill                                 # agent skill instructions
```

`agentport` is also installed as a skill named `agentport` for Claude Code, Codex, OpenCode and DeepSeek Harness (symlinks from `/etc/agentport/skills/agentport` into the agent home directories at shell startup). The skill's full text is always available with `agentport skill`. Workspace panels and project pages are delivered to the already-open workspace via SSE; use `agentport notify` when the user may not have the portal open.

From inside the API container - `http://127.0.0.1:8092/api/sessions`; outside:
`AGENTPORT_API=https://DOMAIN/api/sessions agentport status`.

## Diagnostics

- **Certificate/CA in Browser** - See “Certificate (Local CA)”. Fast: `make check-cert` on a machine with a browser; `certutil -L -d sql:$HOME/snap/chromium/current/.pki/nssdb | grep -i agentport` (expected `C,,`). The new Chromiums don't have `chrome://settings/certificates`.
- **ports 80/443 are occupied during installation** - they are held by the old agentport or another service. Look at `make ports` (processes and containers) or `docker ps` / `ss -ltnp`. In an interactive installation, when ports are busy, the installer will show the owners and offer to stop containers (y/N). Old agentport stop: `docker compose -p <project> down` (or `docker stop <name>`); `FORCE=1 ./install.sh` (or `--force`) will stop old agentport containers, but will not touch other people’s services.
- **wrong login page / bare Authelia** - Caddy/auth-proxy did not reload `Caddyfile`/`nginx.conf` (bind mount). Recreate: `docker compose up -d --force-recreate --no-deps caddy auth-proxy authelia`; check `make check-auth`. If `Caddyfile` has no `reverse_proxy auth-proxy`, the installation is old; run `./install.sh --upgrade`.
- **2FA stopped working after `--force`** - the old TOTP was encrypted with the old `STORAGE_KEY`; After reinstallation, the key was changed and the database is not readable. Reset: `make reset-2fa` (will make a backup `db.sqlite3`) and re-link 2FA. Starting with this version, `--force` **saves** the key if `authelia/db.sqlite3` is in place.
- **`/env.html` does not apply changes** - click "Reapply everything" ("Save changes" only writes the files). If applying failed, `check-env` could have stopped it (empty required key) or the image did not download: see `docker compose logs power` and `.env-apply.log`; for a local build use `--build`.
- **Hermes does not open** - disabled by default: `HERMES=1` to `/env.html` or `./install.sh --with-hermes`; check `docker compose --profile hermes ps`.
 - **images do not download / local build required** - GHCR is unavailable: `./install.sh --build` or `BUILD=1 ./update.sh`; check `docker compose pull`.
- **`gui.DOMAIN refused to connect` (in local HTTP mode - `localhost:GUI_PORT`)** - desktop or browser is not installed/stopped. Check `docker compose --profile gui ps`; enable: `docker compose --profile gui up -d desktop browser` (ready-made image; `--build` - if you build it yourself) or reinstall from `--with-gui`. With `GUI=0` the portal does not show GUI tools.
- **GUI is not built into the workspace** - the iframe does not allow the certificate warning to be accepted. First "Certificate (Local CA)", `make check-cert`; if TLS is ok, recreate Caddy (`docker compose up -d caddy`) - it removes `X-Frame-Options` and CSP from built-in services. Or open the service with the “↗ In a new tab” button.
- **`git pull`: `Permission denied` / files owned by root** - installation, `reset-2fa` or editor worked under sudo. Run `make fix-perms` (restores ownership), then `git pull`. Do not run `git`, an editor or file edits under sudo; `./install.sh`/`./update.sh` elevate privileges only where needed and restore ownership at the end.
- **`docker compose`: “variable is not set”** - no `.env` or you are not launching from the project directory. Run `./install.sh` (will create `.env`) or `./scripts/migrate.sh` (will add to the existing one), check `./scripts/check-env.sh`. `make` is installed separately on bare Ubuntu (`sudo apt install make`); commands can also be run directly.
- **no QR when registering TOTP** - the code step is not skipped in Authelia 4.39. The code is not sent to your email address, but to `authelia/notifications.txt` (`./scripts/2fa-code.sh`). After entering the code, a QR will appear. If there is no file - `docker compose logs authelia --tail=30` and `docker compose exec authelia sh -c 'id; ls -la /config'`.
- **status “—”** — the agent has no hooks. See the latest activity in the workspace; for Codex, check `notify` to `~/.codex/config.toml` (`["agentport-status", "done"]`).
- **push does not arrive** - allow notifications (🔔), `shell` must be combined with `web-push`; check `/root/.agentport/vapid.json` and `docker compose logs shell | grep -i push`.
- **restore did not return agent** - `docker compose logs shell | grep audit` (lines `action=restore`), volume `agenthome` should not be recreated.
- **PWA does not offer installation** - requires HTTPS (Caddy) and Chrome/Edge/Android; on iOS - manually via “Share → To Home Screen”.
- **portal does not respond** - `docker compose ps`, `docker compose logs --tail=40 caddy`.
- **project clone does not work** - check SSH/`gh`/`glab` on the Git page; `docker compose logs shell | grep projects`; URL `git@`/`https`/`ssh`, slug `[a-z0-9.-]`.
- **project did not appear** - the directory should be in `/workspace/projects`: `docker compose exec shell ls /workspace/projects`; `curl -s .../api/projects`.

## Limitations

- one owner, without multi-tenancy;
- 5 instances per CLI tool (total for projects);
- a project is a directory + rules, not a sandbox: agents in one shell container;
- GUI only x86_64;
- Hermes - a separate image option (+~2.8 GB), disabled by default;
- a full-fledged GUI is a desktop flow: typing is convenient, video is not.

## License

Change history (Russian) — [CHANGELOG.md](CHANGELOG.md).


[MIT](LICENSE) © Aleksandr Katrov
