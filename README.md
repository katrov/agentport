# agentport

**English** · [Русский](README.ru.md)

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![checks](https://github.com/katrov/agentport/actions/workflows/checks.yml/badge.svg)](https://github.com/katrov/agentport/actions/workflows/checks.yml)
[![images](https://github.com/katrov/agentport/actions/workflows/images.yml/badge.svg)](https://github.com/katrov/agentport/actions/workflows/images.yml)
[![release](https://img.shields.io/github/v/release/katrov/agentport)](https://github.com/katrov/agentport/releases)
[![landing](https://img.shields.io/badge/landing-katrov.github.io%2Fagentport-93c84f)](https://katrov.github.io/agentport/)

Self-hosted browser workstation for AI agents: one domain, sign-in with 2FA (TOTP),
a tool portal, terminals with root inside the container, GUI applications and agent web interfaces.

![agentport portal: workspace, "Management" page and Claude Code terminal](docs/screenshots/workspace-management.webp)

**Contents:** [Features](#features) · [Requirements](#requirements) ·
[Quick start](#quick-start) · [Access modes](#access-modes) ·
[Sign-in and 2FA](#sign-in-and-2fa) · [Configuration](#configuration) ·
[Portal](#portal) · [Agents](#agents) · [Network, VPN and Remote SSH](#network-vpn-and-remote-ssh) ·
[Operations](#operations) · [Architecture](#architecture) ·
[Security](#security) · [API and CLI](#api-and-cli) · [Diagnostics](#diagnostics)

## Features

- **CLI agents in the browser** — Claude Code, Codex, Qwen, Kimi, OpenCode, oh-my-pi, Hermes, GigaChat, Grok Build, Devin, Antigravity CLI, GLM and a plain shell. Each one lives in its own tmux session and survives closing the tab; up to 5 instances per tool, each with its own project.
- **Shared environment** — shell, DSH, Hermes and VS Code run in one image and share `HOME`, `/workspace`, tmux, processes and `localhost`: a CLI login is visible to every tool, and a dev server on `localhost` opens in the shared browser.
- **Portal** — a workspace with a sidebar and up to 4 panels, agent and service statuses, management pages, light/dark theme, Russian and English, installable as a PWA.
- **Shell** — ghostty-web (the Ghostty WASM core) over tmux/ttyd: ble.sh, fzf, zoxide, direnv, bat, shared history; command status and duration (OSC 133), notifications for long commands, touch scrolling, auto-reconnect.
- **VS Code and editors** — OpenVSCode Server at `code.DOMAIN` in the same environment; Neovim, Helix and Micro in the terminal.
- **GUI and shared browser** — an XFCE desktop (Selkies) and a separate Chromium that agents control over CDP; `open-url` and `xdg-open` open links in it.
- **Web interfaces** — DeepSeek Harness and Hermes Desktop (Hermes is optional, `HERMES=1`).
- **Files** — dufs on top of `/workspace`: upload, download, view and edit right in a panel.
- **Projects and teams** — directories in `/workspace/projects` with rules for agents; orchestration of agent teams with isolated worktrees and an integration queue.
- **Agent interface** — the `agentport` CLI and skill: an agent can open a URL, take a screenshot, show a notification, open a panel and control other agents' sessions.
- **Git and SSH** — issue an SSH key and sign in to the GitHub/GitLab CLI from the portal.
- **Secrets and connectors** — secrets whose values agents cannot read: the broker injects the key into the API or MCP request itself; a global Figma MCP.
- **Notifications** — "working / waiting / done" statuses, browser notifications, Web Push with the tab closed, a PWA badge.
- **Clipboard** — shared text between devices and OSC 52 in the terminal (a program can read the clipboard only after confirmation).
- **Operations** — updates that protect sessions and roll back, backup and restore, auto-sleep for heavy services, logs, diagnostics and Docker maintenance — from the UI and from the CLI.
- **Single sign-in** — Authelia with password and TOTP for all subdomains.

## Requirements

- **Linux x86_64** with Docker and compose v2 — the primary platform; `./start.sh` installs Docker itself.
- **WSL2** — the same Linux path with Docker Desktop.
- **macOS (beta)** — Docker Desktop and bash 4+ (`brew install bash`, run `/opt/homebrew/bin/bash ./start.sh`). Checked statically; a full installation on a real Mac has not been run. The `shell`, `shell-hermes` and `power` images are built for amd64 and arm64.
- **GUI image `desktop`** — x86_64 only.
- **A domain** and open ports 80/443 — for the public and LAN modes; `--local` mode works without a domain, TLS or sign-in.
- **Swap** of 2–4 GB is recommended; no GPU is needed.

| Profile | CPU | RAM | Disk | What fits |
|---|---|---|---|---|
| CLI minimum (no GUI, no Hermes) | 2 vCPU | 2–4 GB | 30 GB | 2–3 agents, DSH, files |
| Recommended (GUI + DSH) | 4 vCPU | 8 GB | 50–60 GB | GUI, several agents |
| Full (Hermes + GUI) | 4–8 vCPU | 12–16 GB | 70–80 GB | everything at once plus backups |

Measured reference points: an idle stack without GUI uses ~0.4 GB RAM, with GUI and DSH —
~1.5 GB, and each CLI agent adds 150–500 MB. The `shell` image is ~10.5 GB (`shell-hermes` —
~13 GB), `desktop` — 2–3 GB, volumes — ~13 GB, one compressed backup — ~5.5 GB (with `KEEP=7`
that is ~39 GB; on a small server set `KEEP=3`). The compose limits (`shell 6g`, `desktop 5g`,
`browser 4g`, `hermes 3g`, `dsh 2g`, `code 2g`) are ceilings, not reservations.
A local build (`--build`) needs another +2 GB RAM and +15 GB disk and takes 12–27 minutes.

## Quick start

```sh
git clone https://github.com/katrov/agentport.git
cd agentport
./start.sh          # same as: make start
```

`start.sh` is a wrapper around `install.sh` without flags; the wizard then asks everything itself:

1. **host** — installs Docker/Compose if needed, configures sysctl, swap and the firewall;
2. **resources** — a profile (balanced / economy / maximum) or custom RAM and CPU;
3. **configuration** — access mode, domain, email, SSH port, time zone, administrator, 2FA, GUI, agent set;
4. **certificate** — in LAN mode it offers to install the local CA into this machine's browsers;
5. **installation** — secrets, Caddy/Authelia configs, prebuilt images from GHCR, healthchecks.

By default the GUI is not installed and Hermes is off. `install.sh` flags:

| Flag | What it does |
|---|---|
| `--with-gui` / `--without-gui` | desktop and shared browser |
| `--with-hermes` | Hermes CLI + Desktop (the `shell-hermes` image) |
| `--build` | build images locally instead of pulling them |
| `--local` | "this computer only" mode (see below) |
| `--upgrade` | safe update of an existing installation |
| `--dry-run` | wizard and summary only, no installation |
| `--no-wizard` | no questions (or `AGENTPORT_NONINTERACTIVE=1`) |
| `--force` | full reinstall: sessions are reset, TOTP is kept |
| `--doctor` | check Docker, `.env`, containers, ports, hosts and the CA (`make doctor`) |

Non-interactive:

```sh
DOMAIN=agentport.example.com ACME_EMAIL=me@example.com ADMIN_PASSWORD='...' ./install.sh --with-gui
```

Before starting, the installer checks whether 80/443 (or the localhost ports) are free,
whether `DOMAIN` resolves, whether the clock is synchronized (important for TOTP), whether
there is enough RAM and disk, whether the architecture supports the GUI, whether Docker
starts on boot and whether the ports are open in ufw. If the ports are busy or `.env`
already exists, the installation stops: for an existing installation use
`./install.sh --upgrade`.

To enable the GUI later: `GUI=1` in `.env`, then
`docker compose --profile gui up -d desktop browser` and `./scripts/migrate.sh`.

Prebuilt images: `ghcr.io/katrov/agentport/{shell,shell-hermes,power,desktop}:latest`;
the shared browser is `lscr.io/linuxserver/chromium`.

### DNS

```
A   agentport.example.com        <IP>
A   *.agentport.example.com      <IP>
```

The wildcard covers `cli`, `gui`, `dsh`, `files`, `hermes`, `code`, `auth`; separate
records work too — `install.sh` prints both variants.

### Host preparation and remote server

`initial.sh` prepares a clean Debian/Ubuntu, RHEL/Fedora or Arch host separately from the
installation: Docker and compose, start on boot, time synchronization, a 2 GB swapfile,
inotify limits, `live-restore` and log rotation, SSH/80/443 ports in ufw or firewalld.
It does not change the SSH config.

```sh
sudo ./initial.sh              # preparation only
sudo ./initial.sh --install    # and run install.sh right away (GUI=1 — with GUI)
./initial.sh --dry-run         # show what would be done
```

Deploy from a local machine with one command:

```sh
./deploy-remote.sh root@203.0.113.10 agentport.example.com me@example.com
```

The script checks SSH and `sudo -n`, syncs the code without `.env` and secrets, runs
`initial.sh --install` and prints the URL and password once. Options: `--dry-run`,
`--update`, `--path`, `--skip-initial`, `--force`, `--yes`.

## Access modes

| Mode | When | TLS and sign-in |
|---|---|---|
| Public domain | a server on the internet | Let's Encrypt, Authelia |
| LAN | a home server reached from devices on the same network | Caddy local CA, Authelia |
| This PC only (`--local`) | work on a single machine | HTTP on `127.0.0.1`, no sign-in |

### Domain and hosts

| Host | What |
|---|---|
| `DOMAIN` | portal |
| `cli.DOMAIN` | terminal, `?arg=<tool>` |
| `gui.DOMAIN` | desktop and shared browser (`/browser/`) |
| `dsh.DOMAIN` | DeepSeek Harness |
| `files.DOMAIN` | dufs |
| `hermes.DOMAIN` | Hermes Desktop |
| `code.DOMAIN` | VS Code (OpenVSCode Server) |
| `auth.DOMAIN` | Authelia |

The domain can be nested at any depth. Non-standard names are set with the variables
`APP_HOST`, `CLI_HOST`, `GUI_HOST`, `DSH_HOST`, `FILES_HOST`, `HERMES_HOST`, `CODE_HOST`,
`AUTH_HOST`; `install.sh` writes them to `.env` and `portal/hosts.js`.

### This PC only

```sh
sudo ./install.sh --local                 # without GUI
sudo ./install.sh --local --with-gui      # + desktop and browser
```

The installer picks free `localhost` ports (by default portal `8080`, CLI `8081`,
GUI `8082`, DSH `8083`, files `8084`, VS Code `8085`, Hermes `8086`) and publishes them on
`127.0.0.1` only; TLS, the local CA, `/etc/hosts` and Authelia are not used. Ports are
changed in `.env` (`APP_PORT`, `CLI_PORT`, …); afterwards run `./scripts/migrate.sh` and
`./update.sh`.

**Important:** this mode has no login and no 2FA. Do not expose its ports to the network.

### LAN

1. In `.env`: `DOMAIN=agentport.lan`, `CADDY_GLOBAL=local_certs`, `ACME_EMAIL=admin@agentport.localhost`.
2. DNS: `DOMAIN` and all subdomains must point to the server's LAN IP. In dnsmasq that is
   `address=/agentport.lan/192.168.1.50`; without a wildcard, create a record for every
   host from the table above.
3. Run `./install.sh`, then install the local CA on every device with a browser.

Ports 80/443 must be reachable from the network; pin the server's IP in DHCP.

### Certificate (local CA)

Needed only with `CADDY_GLOBAL=local_certs`. Browsers trust Let's Encrypt certificates on
their own. The CA is installed **on the machine with the browser**, not only on the server.

On the machine that runs agentport:

```sh
docker compose up -d caddy          # the CA must exist
./scripts/trust-local-ca.sh DOMAIN  # or: make trust-ca (domain from .env)
pkill -f chromium                   # close the browser completely
```

On another computer:

```sh
# on the server
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt ./caddy-root.crt
scp caddy-root.crt scripts/trust-ca-client.sh user@client:~/
# on the client
sudo apt install -y libnss3-tools
./trust-ca-client.sh caddy-root.crt DOMAIN --ip <server-IP>   # --ip adds the hosts to /etc/hosts
```

The scripts install the CA into the system store and into every NSS database of
Chrome/Chromium (deb, snap, flatpak) and Firefox; on macOS — into Keychain. To verify:
`make check-cert` (`./scripts/check-cert.sh --domain DOMAIN`) shows the server certificate,
the CA in the system store and NSS, and a verdict. The expected NSS entry is
`agentport local CA    C,,`.

If it doesn't work:

- `certutil: command not found` — `sudo apt install libnss3-tools`;
- `certutil` under sudo looks in `/root` — run it as the browser's user;
- after `docker compose down -v` the CA is created anew — run `trust-local-ca.sh` again;
- recent Chromium has no `chrome://settings/certificates`; rely on `certutil` and a portal without a warning.

## Sign-in and 2FA

The sign-in and TOTP enrollment screens are Authelia with the agentport theme (`auth-proxy`).

1. Open `https://DOMAIN` and enter the login and password.
2. On the first sign-in choose **One-Time Password → Register device**.
3. Authelia asks for a confirmation code. No email is sent: the code (8 characters)
   is in `authelia/notifications.txt` — `make 2fa-code` (`./scripts/2fa-code.sh`).
4. After the code a QR appears — scan it in Google Authenticator, Aegis or 1Password.

If the QR does not scan, turn off the **QR Code** switch in the dialog, take the **Secret**
and enter it in the app as a setup key (Time-based). If the code cells do not accept input
in Firefox, finish the enrollment once in Chrome — TOTP is stored on the server.
A step-by-step guide is in the portal: `/2fa.html`.

2FA can be disabled during installation or later (`TWO_FACTOR=0` in `.env` or `/env.html`,
then `./install.sh --upgrade`) — sign-in then uses the password only, which is less secure.

**Phone unavailable.** If the Secret was saved, `oathtool --totp -b 'BASE32_SECRET'` gives
the code. If there is no secret:

```sh
./scripts/2fa-recover.sh <user>            # delete the old TOTP (make recover-2fa USER=...)
./scripts/2fa-recover.sh <user> generate   # a new otpauth:// for a desktop app
make reset-2fa                             # reset TOTP with a database backup
```

Fallback: `TWO_FACTOR=0` in `.env` → `./scripts/migrate.sh` →
`docker compose up -d --force-recreate --no-deps authelia caddy auth-proxy`; sign in with
the password, set `TWO_FACTOR=1` back and enroll TOTP again.

## Configuration

### Agent set — `tools.conf`

```
claude=1
codex=1
gigachat=1   # Python 3.13 + GigaChat CLI, ~0.3 GB
hermes=0     # heavy: ~2.8 GB and ~15 minutes of build time
```

`1` — install, `0` — skip; the full list is in `tools.conf.example`. The file is local
(in `.gitignore`) and is created from the template. After editing, rebuild the image:
`./install.sh --build` or `BUILD=1 ./update.sh`. The portal hides tools that are not in
the image. The `npm_packages=` line sets global npm packages for agents and the terminal
(by default revdeck, open-code-review, Playwright and its MCP server, TypeScript, tsx).
An existing `tools.conf` is not migrated: add new packages from the template yourself.

### `.env` variables

| Variable | Purpose |
|---|---|
| `DOMAIN`, `ACME_EMAIL` | domain and email for Let's Encrypt |
| `APP_HOST`…`AUTH_HOST` | service hosts |
| `TZ` | time zone |
| `GUI` | `1` — desktop and browser |
| `TWO_FACTOR` | `1` — TOTP required, `0` — password only |
| `HERMES`, `HERMES_WEB_PASSWORD` | Hermes CLI + Desktop and the Desktop password (login `agentport`) |
| `EDITORS`, `DEFAULT_EDITOR` | enabled editors (`code,nvim,helix,micro`) and the default editor |
| `SHELL_IMAGE`, `SHELL_TARGET`, `POWER_IMAGE`, `DESKTOP_IMAGE` | images (GHCR by default) |
| `SHELL_MEM`, `SHELL_CPUS`, `CODE_MEM` | resources of shell (6g / 4) and VS Code (2g) |
| `DESKTOP_MEM`, `DESKTOP_CPUS`, `BROWSER_MEM`, `BROWSER_CPUS` | resources of the desktop (5g / 2) and browser (4g / 2) |
| `DESKTOP_WIDTH`, `DESKTOP_HEIGHT`, `DESKTOP_LANG` | desktop resolution (1280×800) and language |
| `SLEEP_AT`, `SLEEP_SERVICES` | auto-sleep of heavy services |
| `SSH_PORT` | Remote SSH port |
| `GLM_API_KEY`, `GIGACHAT_CREDENTIALS`, `GIGACHAT_SCOPE`, `GIGACHAT_MODEL` | Z.ai and GigaChat keys |
| `GH_HOST`, `GLAB_HOST`, `GIT_SSH_COMMAND` | self-hosted GitHub/GitLab and SSH options for git |
| `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, `NO_PROXY` | proxy for agent containers |
| `LOCAL_HTTP`, `APP_PORT`…`HERMES_PORT` | "this PC only" mode and its ports |

A full example is in [.env.example](.env.example). After editing `.env` by hand:
`./scripts/migrate.sh` and `./update.sh`.

### Variables in the UI

`/env.html` shows `.env` (secrets in password fields, computed values read-only) and lets
you define **global variables**. They are stored in `.env.global` (mode `600`, not in git,
included in backups) and reach the `shell`, `desktop`, `browser`, `files`, `hermes`,
`code` and `dsh` containers. Project `.env.project` files are still loaded only for their
own project.

- **"Save changes"** writes all edits as a batch and restarts nothing.
- **"Reapply everything"** validates the config (`scripts/check-env.sh`), regenerates the
  Authelia/Caddy configs and `portal/hosts.js`, pulls images and recreates services.
  Active tmux sessions are restarted and restored in the process.

### Secrets and connectors

`/secrets.html` is a separate layer for secrets whose values must not reach agents. It
does not replace `/env.html`. Secrets live in the `secrets/` directory (mode `700`, files
`600`, not in git and not in the image).

- **Secret** — a name and a value; the value is saved once and never shown again.
- **Connector** binds a secret to an upstream: `http` (a reverse proxy that injects a
  header) or `mcp` (a streamable-http MCP proxy), with an allowlist of models and tools.
- **Capability** — the agent gets the connector URL and a token with a lifetime (7 days
  by default), not the secret itself. The broker validates the token and injects the real
  key. The token can be revoked or reissued.
- **Env injection** — variables for a tool are substituted when a session starts, for
  example `OPENAI_BASE_URL={{base_url}}` and `OPENAI_API_KEY={{capability}}`.

The broker (`connector-broker`, compose profile `connectors`) is started by the
"Apply (start broker)" button. An MCP client needs a URL like `http://connector-broker:8096/c/<id>` and the
broker token from the connector card. If agents have `HTTP(S)_PROXY` set, add
`connector-broker` to `NO_PROXY`. Details (in Russian) —
[docs/PLAN-secrets-connectors.ru.md](docs/PLAN-secrets-connectors.ru.md).

**Global Figma MCP.** Save a secret named `FIGMA_API_KEY` — and the `figma-developer-mcp`
service gives every CLI agent MCP access to Figma without passing the key into their
containers:

- the service reads only its own secret, the MCP process runs as `nobody`, and the port is not published;
- `power` creates the connector itself, and shell adds the `figma-developer-mcp` entry
  once to the agents' global MCP configs (Claude Code, Codex, OMP, Qwen, Grok Build, Kimi,
  Devin, Antigravity, OpenCode, Hermes; DSH — via a patch). Existing entries are not overwritten;
- `download_figma_images` stores files in the shared `/figma-images` volume;
- if the key was added after DSH started — `docker compose restart dsh`.

## Portal

### Workspace

A sidebar with agents and applications on the left, up to 4 panels on the right. The
1/2/3/4 layout is switched in the header and does not reload open tools; panel borders
can be dragged, and sizes and the layout are remembered. Terminals and applications stay
alive — the iframe is hidden, not reloaded.

- **Instances** — "＋" next to an agent creates a new session (`claude`, `claude-2`, …) and
  asks for a project; chips show running instances and their status, "×" ends a session.
- **Panel header** — power on/off, "Output" (terminal text with search and copy), file
  upload to `/workspace`, panel restart, "Open in new tab".
- **Shortcuts** — `Ctrl+K` quick navigation, `Ctrl+W` close panel, `Ctrl+1..4` layout,
  `Esc` closes dialogs.
- **Sidebar** collapses to icons and then to a narrow strip; tools are reordered by
  dragging; unneeded ones are hidden in "Interface settings".
- **Phone** — the active panel and a tab strip are shown; the terminal gets a key bar
  (Esc, Tab, Ctrl+C, arrows, Enter) that can be dragged.
- **Connection** — while a service restarts, the panel shows a placeholder and recreates
  the tool itself; on a short outage the loaded iframe is kept. VS Code remembers the
  last opened folder.

If a service does not embed in a panel, open it with "Open in new tab".

### Pages

| Page | Purpose |
|---|---|
| `/controls.html` | "Management": entry to all sections below, version and commit, language, sign-out |
| `/projects.html` | projects: clone, create, upload, delete |
| `/team.html`, `/tasks.html` | team board and shared task board |
| `/sessions.html` | all running tmux sessions |
| `/env.html`, `/secrets.html` | environment variables, secrets and connectors |
| `/git.html` | SSH key, GitHub/GitLab sign-in |
| `/clipboard.html` | shared clipboard between devices |
| `/status.html`, `/services.html`, `/logs.html` | server state, services and power, container logs |
| `/diagnostics.html`, `/network.html` | diagnostics; domains, certificates, Docker networks, VPN |
| `/backups.html`, `/update.html` | backups and system update |
| `/docker.html`, `/ops.html` | cleanup of images, volumes and build cache; quick actions |
| `/notifications.html`, `/interface.html`, `/2fa.html` | notifications and Web Push, interface settings, 2FA guide |

Pages update over SSE without polling and keep their URL in the workspace panel.

### Shell and terminal

The "Shell" tool runs on ghostty-web over the same tmux/ttyd; the other CLI agents still
use the ttyd client.

- **Command line** — ble.sh (highlighting and completion), fzf (`Ctrl-R` history,
  `Ctrl-T` files, `Alt-C` cd), zoxide (`z`/`zi`), direnv, bat, shared 100k-line history.
- **Command status** — exit code and duration of the last command; when the tab is in the
  background, a command that ran longer than 10 seconds sends a notification that jumps
  to the session.
- **Navigation** — `Ctrl+Shift+↑/↓` or `prefix P/N` between prompts; `prefix /` and
  `prefix ?` search the buffer (`n`/`N`).
- **Mouse and touch** — wheel, touchpad and finger scroll the history; right click or
  long press opens a menu (copy, paste, select all, right click to the program);
  `Shift` + mouse selects text locally.
- **Clipboard** — copying from tmux and agents reaches the browser clipboard (OSC 52);
  a program reading the clipboard requires confirmation.
- **Connection** — after a drop the client reconnects on its own (1–15 s pauses, up to
  10 minutes), then waits for Enter or a tap on the message.

ZMODEM and sixel are not supported.

### Projects

A project is a directory `/workspace/projects/<slug>` with rules for agents: `AGENTS.md`,
`CLAUDE.md` (`@AGENTS.md`), `.cursor/rules`, `.codex/`; project variables and secrets go
in `.env.project` (in `.gitignore`). The agent starts in the project directory. A project
is chosen per instance, so two Claude instances can work in different projects at once.

On `/projects.html` a project can be cloned (`git@`/`https://`/`ssh://`, access via the
Git page), created empty (`AGENTS.md`/`CLAUDE.md` template, optional `git init`) or
uploaded as a folder or `.zip`. Directories already present in `/workspace/projects`
appear automatically. Deleting a project is irreversible.

Shared `AGENTS.md` and `CLAUDE.md` files are created in the `/workspace` root at startup,
with hints about the shared folder, the browser, `localhost` and Git. The `agentport`
project is cloned from `main` on first start; the source is changed with
`AGENTPORT_DEFAULT_PROJECT_URL` and `AGENTPORT_DEFAULT_PROJECT_BRANCH`.

### Teams and orchestration

Teams coordinate parallel work of agents: each task gets an isolated worktree, and results
are merged through a shared integration queue.

```sh
team=$(agentport team create --slug release --projects app --goal 'Prepare the release' | jq -r .id)
agentport team member "$team" --name Dev --tool codex --role dev
agentport task create --team "$team" --title 'Implement the API' --role dev --priority 1 --scopes 'app/app:src/**'
agentport team run "$team"
agentport team show "$team"
```

- The scheduler respects dependencies, roles, priorities, write scopes and the `max_parallel` limit.
- A worker accepts an attempt, reports progress and finishes the task with a summary in
  `RESULT.md`. A lost worker is retried up to `max_attempts` (2 by default).
- `team settings` sets a time limit (`--budget-seconds`) and mandatory review
  (`--require-review true`); `team pause` / `team resume` stop and continue a run.
- On a merge conflict the task gets the `conflict` status with a list of files: return it
  to the queue (`task reopen`) and reassign it — `TASK.md` will say which branch to merge.
- `task prune <id>` frees the worktree and branches, `task attempts <id>` shows the
  history, `integration queue` — pending merges.

### Statuses, recovery and notifications

| Status | Who sets it |
|---|---|
| working | Claude Code — the `UserPromptSubmit` hook |
| waiting | Claude Code — `Notification` (an answer or permission is needed) |
| done | Claude Code — `Stop`; Codex — `notify` at the end of a turn |
| — | other agents: the last activity is shown |

The hooks are written to `~/.claude/settings.json` and `~/.codex/config.toml` at container
start and call `agentport-status working|waiting|done`.

**Recovery.** tmux-resurrect and tmux-continuum save the layout and scrollback to
`agenthome` every 5 minutes. The "Restore" button and the auto-restore 3 s after startup
bring sessions back with resume commands: `claude --resume`, `codex resume`,
`opencode --continue`, `kimi --continue`, `hermes --resume`, `grok --continue`,
`omp --resume`. To disable auto-restore: `AGENTPORT_AUTO_RESTORE=0` in the `shell`
environment.

**PWA and notifications.** The portal installs as an app on iPhone/iPad/Android and
desktop. Notifications arrive on `waiting` and `done`; the icon shows the number of
waiting agents. Once notifications are enabled, Web Push works: messages arrive even with
the tab closed (VAPID keys are in `/root/.agentport/vapid.json`).

## Agents

### Authorization

| Agent | Command |
|---|---|
| Claude Code | `claude setup-token` — open the URL and paste the code |
| Codex | `codex login --device-auth` |
| Kimi | `kimi login` |
| Grok Build | `grok login` or `GROK_BUILD_API_KEY` |
| OpenCode | `opencode auth login` |
| oh-my-pi | `omp login` |
| Qwen | `qwen --openai-api-key ...` |
| Hermes CLI | `hermes portal login --no-browser` (with `HERMES=1`) |
| Devin | `devin auth login` |
| GLM | `glm` — Z.ai key on first run |
| GigaChat | `GIGACHAT_CREDENTIALS` in `.env` or `/env.html`; the Russian Ministry of Digital Development root certificate is already in the image |

Tokens are stored in `/root` (the `agenthome` volume) and shared by all tools.

### Git and SSH

The `/git.html` page:

- issues an ed25519 key and shows the public part; the key is available in all agent
  containers, VS Code, the GUI and the browser;
- **GitHub** — device code or a Personal Access Token;
- **GitLab** — a Personal Access Token with the `api`, `write_repository` scopes;
- **log in with secret** — pick a secret from "Secrets and connectors": the value is not
  shown, but after sign-in the token is stored in the `gh`/`glab` config in the shared
  home, so after rotating the secret you have to sign in again;
- **multiple hosts** — each host has its own token; the default host is set with
  `GH_HOST`/`GLAB_HOST`.

### Shared browser and CDP

The "Browser" tile opens a separate Chromium without a desktop (requires the GUI profile).
Agents control it over the Chrome DevTools Protocol:

- in shell, DSH, Hermes and VS Code — `BROWSER_CDP_URL=http://127.0.0.1:9222`;
- from the GUI desktop — `http://caddy:9223`.

```sh
open-url http://localhost:5173                  # open a link in the shared browser
curl -s http://127.0.0.1:9222/json/version      # check CDP
```

Playwright is installed globally and does not download its own browsers — connect to the
shared one: `chromium.connectOverCDP(process.env.BROWSER_CDP_URL)`; for Puppeteer —
`puppeteer.connect({ browserURL: process.env.BROWSER_CDP_URL })`. The `playwright-mcp`
MCP server is installed too and already configured for the shared browser.

CDP has no authentication of its own — do not publish ports `9222`/`9223` on the host.
If the shared browser is unavailable, `open-url` opens Chromium on the desktop.

GUI containers mount the same `/workspace`. Files are created by root, so at startup shell
grants uid 1000 an ACL on `/workspace`; if the file system does not support ACLs, a GUI
editor can read but not write (`getfacl /workspace`).

## Network, VPN and Remote SSH

### Proxy and self-hosted Git

The `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, `NO_PROXY` and `GIT_SSH_COMMAND` variables
from `.env` reach all agent containers. A proxy on the host is reachable as
`host.docker.internal` (it must listen on more than loopback); DSH does not support SOCKS.
For self-hosted GitLab/GitHub set `GLAB_HOST`/`GH_HOST`. After editing `.env`:
`./scripts/migrate.sh` and `./update.sh` (with active sessions — `FORCE=1 ./update.sh`).

### Corporate resources behind VPN

Installation and updates do not depend on a VPN. Once the VPN on the host is connected:

```sh
./vpn.sh          # make vpn
./vpn.sh --off    # make vpn-off — back to the regular networks
```

The command finds the VPN's DNS servers, generates `compose.vpn.yaml` locally (not in git)
and applies it through `update.sh`: the pod gets the VPN DNS, and the Docker networks move
to `198.18.0.0/15` (on overlap — `198.19` or `100.64.252.0/22`) so that the Docker bridge
does not intercept traffic to internal addresses. The stack is recreated in the process;
with active tmux sessions you need `FORCE=1 ./vpn.sh`. When the VPN DNS changes, run
`./vpn.sh` again.

If `ssh`/`git` from a container fails with `Connection timed out`, it is not the key: the
container cannot establish a TCP connection. Check:

```sh
docker compose exec shell sh -lc '
  getent hosts gitlab.example.com
  timeout 5 bash -c "</dev/tcp/gitlab.example.com/22" && echo "tcp ok" || echo "tcp fail"
'
```

- the name does not resolve — run `./vpn.sh`;
- TCP does not connect (common on macOS: Docker Desktop lives in a separate VM and does
  not see VPN routes) — use a proxy on the host or a VPN client inside the Docker VM;
- check the SSH port in the Clone URL — it is often `ssh://git@host:2222/...`.

### Remote SSH

SSH access to the `shell` container, for example for VS Code Remote SSH:

```sh
ssh-keygen -t ed25519 -f ~/.ssh/agentport -N ""
mkdir -p ssh && cp ~/.ssh/agentport.pub ssh/authorized_keys
docker compose -f compose.yaml -f compose.public.yaml -f compose.ssh.yaml up -d shell
bash scripts/pod-sync.sh
ssh -p 2222 root@DOMAIN
```

- In local mode use `compose.localhost.yaml` instead of `compose.public.yaml`.
- To keep `update.sh` from recreating shell without the SSH port:
  `export COMPOSE_FILE=compose.yaml:compose.public.yaml:compose.ssh.yaml`.
- Key-based login only; `sshd` starts only if `ssh/authorized_keys` is not empty.
- This is full root access to the container — do not expose port 2222 to the internet
  without a firewall or Tailscale.

## Operations

```sh
make start / up / down / gui     # install wizard; bring the stack up; stop it; add the GUI
make ps / logs                   # status and logs
make update / upgrade            # update; update with migration of .env and configs
make backup                      # backup
make doctor                      # overall installation check
make check-env / check-auth / check-cert / check-tls / ports
make trust-ca / 2fa-code / reset-2fa / recover-2fa
make vpn / vpn-off               # VPN mode
make audit                       # audit of secrets and permissions
make fix-perms                   # restore ownership of the repository files
make test                        # unit tests
make uninstall / purge           # remove the stack; remove it together with the repository directory
```

### Updates

```sh
./update.sh                 # pull prebuilt images and recreate services
./scripts/upgrade.sh        # the same with migration of .env and configs (make upgrade)
BUILD=1 ./update.sh         # rebuild locally, e.g. after editing tools.conf
FORCE=1 ./update.sh         # recreate shell even with active sessions
```

tmux sessions live in the `shell` container, and recreating it ends them. That is why
`update.sh` refuses to touch `shell` with active sessions unless `FORCE=1` is set. Agent
conversations are stored in `agenthome`, and after recreation sessions are restored with
resume commands. An update does not change Authelia sessions, 2FA or the administrator
password.

### Update via button

The `/update.html` page starts a separate helper container on the host: `./backup.sh` →
`git pull --ff-only` → `./update.sh` → `scripts/update-health.sh`. If the update or the
health check fails, the helper rolls back the code, configs and images; volume data is not
rolled back — the path to the backup is written to the log (`.agentport-update.log`).

- By default `shell` with active sessions is left alone; the page has a checkbox for a
  forced update.
- If `git pull` is unavailable (no keys), the images are still updated and the error goes
  to the log.
- The helper gets the Docker socket and the repository directory — a deliberate extension
  of `power`'s privileges (see [docs/SECURITY.md](docs/SECURITY.md)).

### Backup and restore

```sh
./backup.sh                                    # all volumes and configs into backups/
KEEP=14 BACKUP_DIR=/mnt/bak ./backup.sh        # keep 14 copies on another disk
CONFIRM=1 ./restore.sh backups/20261206-120000
BACKUP_PASSPHRASE='a long passphrase' ./backup.sh # AES-256 encryption, .tgz.enc files
```

Every backup contains `SHA256SUMS`; `restore.sh` verifies the sums before stopping
containers. The Authelia database (2FA) is copied consistently with `sqlite3 .backup`.
Backups made from the UI are not encrypted; the `backups/` directory contains secrets.
Keep the encryption passphrase separately — an encrypted backup cannot be restored
without it.

### Auto-sleep

`desktop`, `browser`, `dsh` and `hermes` are stopped at 03:00. `SLEEP_AT=""` disables
auto-sleep, `SLEEP_SERVICES` sets the list; manually — `POST /api/power/sleep`.

### Uninstall

```sh
make uninstall                              # stack, volumes, images, CA, hosts, configs
make purge                                  # the same plus the repository directory
./scripts/uninstall.sh --dry-run            # show what would be removed
```

`uninstall.sh` options: `--yes`, `--purge-repo`, `--keep-backups`, `--keep-ca`,
`--keep-images`. The script does not touch shared images (caddy, authelia, nginx),
firewall rules or the entry in your authenticator app.

## Architecture

```
                       ┌──────────── Caddy (TLS, routing) ──────────────────┐
internet ── 443 ──────►│  authelia  ── forward_auth ──►  app / cli / gui     │
                       │                                 dsh / files / hermes│
                       └───────┬───────────────┬───────────────┬────────────┘
                               │               │               │
                 ┌──── agent pod (net_edge) ────┐        desktop        files
                 │ agent-net — shared netns/PID │        XFCE +         /workspace
                 │ shell + tmux + CLI            │        Chromium
                 │ DSH / Hermes / VS Code        │
                 │ browser + browser-cdp (netns) │
                 └──────────────┬───────────────┘
                                │
                agenthome / workspace / codehome / tmuxrun
```

Authelia checks the user before a request reaches a service. `shell`, `dsh`, `hermes`
and `code` are containers of one image attached to the `agent-net` anchor:

- **shared `localhost`** — a dev server from any tool is reachable at
  `http://localhost:<port>` by all the others and by the shared browser;
- **shared processes and tmux** — `ps` and `tmux ls` see everything from any tool;
- **shared `HOME`** — the `agenthome` volume at `/root`: CLI logins, history, settings;
- **browser** — in the same network namespace but with a separate file system.

DSH and Hermes remain separate applications: their chats and sessions are not merged.
`power` is a separate management container (Docker API through `docker-socket-proxy`).

Ports taken inside the pod: `22`, `7681`, `8091`/`3080` (DSH), `8092–8095` (APIs), `9120`
(Hermes), `3010` (VS Code), `9222`/`9223` (CDP), `33100`/`33101` (Selkies). Dev-server
ports such as `3000`, `5173`, `8000` are free.

Repository layout:

```
compose*.yaml, Caddyfile*   services, routes and TLS (public / localhost / ssh)
Dockerfile, tools.conf      shell / shell-hermes images and the agent set
start.sh, install.sh        wizard and installation; initial.sh, deploy-remote.sh
update.sh, backup.sh, restore.sh, vpn.sh
portal/                     portal (PWA), workspace and management pages
sessions/                   sessions API, team orchestration, task worktrees
projects/, git/, power/     projects API; SSH and gh/glab; containers, env, backups
connectors/, secrets/       connector broker and secret storage
cli-proxy/                  nginx in front of ttyd, the Shell client and shared terminal scripts
auth-proxy/, authelia/      sign-in theme and config
desktop/, browser-cdp/      desktop and CDP bridge
shell/, bin/                bashrc, skill; agentport, agentport-status, open-url
scripts/                    wizard, migrations, diagnostics, CA, 2FA
tests/, docs/               tests; architecture, security, troubleshooting
```

More — [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Security

agentport is designed for a single owner on a personal server.

- **Sign-in** — Authelia with password and TOTP; only 80/443 are published, all other
  services are reachable only through Caddy.
- **Agent pod** — agents, DSH, Hermes and VS Code have root inside their containers but
  not on the host. It is one trust zone with a shared `HOME`, network and processes.
- **Shared `localhost`** — pages in the shared browser can reach internal ports of the
  pod. Do not run services there that must not be exposed to the browser.
- **`power`** works with Docker through `docker-socket-proxy` with an allowlist, without
  the raw `docker.sock`; an RCE in `power` still grants the allowed Docker operations.
- **API** — mutating requests require the `X-Agentport: 1` header and an `Origin` check;
  there is a rate limit (60/min, 300/min for sessions) and an audit log in the `auditlog`
  volume.
- **Secrets** — `.env`, `.env.global`, `authelia/` and `secrets/` are not committed and
  have mode `600`; global variables are visible in `docker inspect`.
- **SSH** — keys only.

The full model — [docs/SECURITY.md](docs/SECURITY.md). To report a vulnerability —
[SECURITY.md](SECURITY.md).

## API and CLI

Internal APIs listen on the compose network only; from outside they are reached through
Caddy + Authelia.

**sessions** (`/api/sessions*`, port 8092):

| Method | Path | What |
|---|---|---|
| GET | `/` | sessions, available tools, statuses, activity, projects |
| POST | `/start?name=`, `/kill?name=` | start and stop a tmux session |
| POST | `/status?name=&state=` | agent status (`working`/`waiting`/`done`/`unknown`) |
| POST | `/send?name=&key=`, `/type?name=&enter=1` | a key or text into a session |
| GET | `/capture?name=&lines=` | latest output |
| GET | `/wait?name=&timeout=&for=done\|exit` | wait for the end of a turn or for the process to exit |
| GET | `/events` | SSE event stream |
| POST | `/restore` | restore sessions and agents |

The same service exposes `/api/clipboard`, `/api/sys`, `/api/push/*`, `PUT /upload?name=`
and the orchestration API (`/api/teams`, `/api/tasks`, `/api/integration/queue`).

**agent** (`/api/agent*`): `GET /capabilities`, `POST /open` (`{"url"}`),
`POST /notify` (`{"title","body","url","tag"}`), `POST /ui` (`open`/`focus`/`page`/`project`).

**git** (`/api/git*`, port 8094): `GET /`, `POST /ssh`, `POST /hosts`, `POST /hosts/delete`,
`POST /auth/gh`, `POST /auth/token?provider=gh|glab`, `POST /auth/cancel`.

**projects** (`/api/projects*`, port 8095): `GET` — list, `POST` — create or clone,
`DELETE ?slug=` — delete.

**power** (port 8093): `/api/power/status`, `/services`, `/containers`, `/logs`,
`/diagnostics`, `/network`, `/docker`, `/backups`, `/update`, `/sleep`,
`/events?stream=status|services|update|backups` (SSE); `/api/env`, `/api/env/batch`,
`/api/env/apply`; `/api/secrets`, `/api/secrets/git-auth`; `/api/connectors`.

### The `agentport` CLI

```sh
agentport status                                # sessions and statuses
agentport start codex                           # start; stop — stop
agentport wait codex --for done --timeout 600   # wait for the end of a turn (--for exit — for exit)
agentport capture codex --lines 80
agentport send codex --text "fix the tests"     # or --key ctrl-c
agentport watch                                 # SSE status stream

agentport open https://example.com              # shared Chromium
agentport browser tabs --json
agentport screenshot /workspace/shot.png
agentport notify "Please check the result" --title codex
agentport panel open claude --project my-app    # panel focus — switch to it
agentport page /status.html
agentport project open my-app
agentport upload ./report.pdf
agentport capabilities                          # JSON with capabilities
agentport skill                                 # instructions for an agent
```

The `team`, `task`, `workspace`, `integration` and `models` commands are described in the
[orchestration section](#teams-and-orchestration) and in `agentport --help`. The same set
is installed as the `agentport` skill for Claude Code, Codex, OpenCode and DeepSeek
Harness. Panels and pages open in an already open workspace; if the user may not be in
the portal, use `agentport notify`. From outside the container:
`AGENTPORT_API=https://DOMAIN/api/sessions agentport status`.

## Diagnostics

Start with `make doctor`. Common cases:

- **Ports 80/443 are busy during installation** — `make ports`; stop the old stack
  (`docker compose -p <project> down`). `FORCE=1 ./install.sh` stops old agentport
  containers and leaves other services alone.
- **Certificate warning** — see ["Certificate"](#certificate-local-ca), `make check-cert`.
- **No QR during TOTP enrollment** — the code from `authelia/notifications.txt` is needed first (`make 2fa-code`).
- **Sign-in without the agentport theme** — `docker compose up -d --force-recreate --no-deps caddy auth-proxy authelia`, then `make check-auth`.
- **`/env.html` does not apply changes** — press "Reapply everything"; the log is `.env-apply.log` and `docker compose logs power`.
- **`git pull`: Permission denied** — `make fix-perms`; do not run git or an editor under sudo.
- **`docker compose`: "variable is not set"** — there is no `.env` or the command was not run from the project directory: `./install.sh` or `./scripts/migrate.sh`.
- **GUI does not open** — `docker compose --profile gui ps`; to enable: `docker compose --profile gui up -d desktop browser`.
- **Hermes does not open** — it is off by default: `HERMES=1` in `/env.html` or `./install.sh --with-hermes`.
- **Portal does not respond** — `docker compose ps`, `docker compose logs --tail=40 caddy`.

The rest is in [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).

## Limitations

- a single owner, no multi-tenancy;
- 5 instances per CLI tool;
- a project is a directory with rules, not a sandbox: agents work in one container;
- the GUI is x86_64 only, and it is a desktop stream: fine for typing, not for watching video;
- Hermes is a separate image variant (+~2.8 GB), off by default.

## Development

Tests: `make test` (`python3 -m unittest discover -s tests -v`); e2e tests are in `tests/e2e`.
CI checks the compose config, shellcheck, ruff, mypy, coverage, unittest, portal JS,
actionlint, hadolint and gitleaks; e2e through Caddy/Authelia, image builds and Trivy run
separately. Contributor rules — [CONTRIBUTING.md](CONTRIBUTING.md), change history —
[CHANGELOG.md](CHANGELOG.md).

## License

[MIT](LICENSE) © Aleksandr Katrov
