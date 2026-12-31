# Security

**English** · [Русский](SECURITY.ru.md)

## Containers and Docker

- The **Docker socket** is mounted only in `docker-proxy` (`tecnativa/docker-socket-proxy`).
  `power` reaches Docker over TCP through the proxy; raw `docker.sock` is absent from
  both `power` and agent containers.
- **power**: `no-new-privileges`, `cap_drop: ALL`, API protected by Authelia and
  reachable only on the internal `net_power` network. Proxy allowlist: `CONTAINERS`,
  `POST`, `IMAGES`, `NETWORKS`, `VOLUMES`, `INFO`, `VERSION`, plus `BUILD`/`SYSTEM`
  for build-cache assessment/cleanup and `/system/df` on the Docker page; `EXEC`,
  `SWARM`, `EVENTS`, `AUTH`, `SECRETS`, `CONFIG`, `NODES`, `SERVICES`, `TASKS` and
  `PLUGINS` are disabled.
- **Residual risk in power**: env apply and `backup.sh` need to create containers,
  so `POST`, `CONTAINERS`, `BUILD` and `SYSTEM` are enabled. With RCE in `power`, an
  attacker can use the permitted Docker operations (including creating containers and
  cleaning images/build cache/volumes). This is a deliberate compromise for env/backup
  update workflows; complete isolation would require a separate restricted helper.
  Never expose the power API except through Caddy + Authelia.
- **Update via button**: `POST /api/power/update` creates a one-off helper container
  from the `power` image with the repository directory mounted read-write and
  `/var/run/docker.sock`, so it can run `backup.sh`, `git pull`, `update.sh` and the
  health check (rolling back code/configs/images on failure). Without it, `power`
  cannot recreate itself. The helper lives outside compose, is removed automatically
  and is reachable only through the power API with CSRF/Origin checks. This expands
  power's attack surface to root-equivalent on the host; enable it only if you accept
  the risk (see README → "Update via button").
- **power mounts**: the repository root is mounted read-write (needed for atomic
  writes of `.env`/`.env.global`), but code, scripts, config templates and documentation
  are overmounted read-only (`scripts/`, `sessions/`, `git/`, `projects/`, `power/`,
  `compose.yaml`, `entrypoint.sh`, `backup.sh`, `Caddyfile`, `Dockerfile`, etc.).
  Writes remain possible for `.env`, `.env.global`, `.env-apply.log`, `tools.conf`,
  `authelia/`, `portal/` and `backups/`.
- **caddy**: `cap_drop: ALL` plus `NET_BIND_SERVICE`, `no-new-privileges`.
- **shell**: no Docker socket; agents run in tmux sessions; `?arg` is restricted to
  the whitelist (`agent-launcher`). `no-new-privileges` is enabled.
- **Agent pod**: shell, DSH, Hermes and VS Code run as root from one image and share
  `agenthome`, the network namespace, the PID namespace and tmux. This is one trust
  zone: an agent in one tool can see and terminate processes of another, read shared
  logins and reach the other tools' localhost ports. VS Code is no longer non-root and
  has no `cap_drop` because it needs the shared HOME and workspace access; its data
  lives in `codehome`, while its terminal runs as root.
- **`no-new-privileges`** is also enabled for `auth-proxy`, `desktop`, `browser`,
  `hermes`, `dsh`, `code`, `browser-cdp`, `cli-proxy`, `authelia`, `agent-net`,
  `files`, `power`, `figma-developer-mcp`, `git-auth-helper` and
  `connector-broker`.
- **Secrets**: `.env` is gitignored and mode `600` (install/migrate/env apply); the
  env editor masks fields; the GigaChat Authorization Key is a password field;
  `tools.conf` is local and gitignored.
- **Global env variables**: `.env.global` is mode `600`, gitignored and included in
  backups; it is loaded via `env_file` into application containers and the CLI, and
  values are visible in `docker inspect`.
- **Secrets and connectors**: a separate `/secrets.html` layer and
  `connector-broker` service (compose profile `connectors`). Values live in
  `secrets/` (directory `700`, files `600`, excluded from git/images; included
  in backups like `.env`), mounted into the broker and the trusted
  `figma-developer-mcp` service. The Figma service reads only its own
  `FIGMA_API_KEY` as root and runs the MCP process as `nobody`, so other
  secrets stay inaccessible to it. Agents receive a URL and a capability token,
  and the broker injects the real secret into upstream
  requests. Requests to `/c/<id>/...` require a token, client
  `Authorization`/`x-api-key` headers are replaced, and upstream redirects are
  rejected. The managed internal `figma-developer-mcp` connector is explicitly
  public (only the broker can reach the service; the route stays on internal
  networks) so global MCP configs need no broker token. Global variables are
  unaffected.
- **Git secret login**: on `/git.html` a hidden token can be selected from
  `secrets/` for `gh`/`glab`. `power` reads the selected secret and sends only
  that token to `git-auth-helper` over the internal `net_power` network. The
  helper does not mount `secrets/` and exposes no secret-reading endpoints; it
  joins `net_edge` only to get the same egress/VPN DNS as agents so private
  GitLab hosts work. It runs `gh`/`glab` login against the shared agent home
  and, on validation failure, restores the previous CLI config. The token value
  is not returned to the browser or written to logs; as with a normal CLI login,
  it is stored in the `gh`/`glab` config inside the shared agent home (readable
  by agents).
- **CA**: the local Caddy CA is installed into the system/NSS/Keychain/Root store;
  `caddy-root.crt` is gitignored.
- **Headers**: HSTS, nosniff, Referrer-Policy, Permissions-Policy; for CLI/DSH,
  `X-Frame-Options`/CSP are removed to allow iframes. In Caddy, `Remote-User`,
  `Remote-Groups`, `Remote-Name` and `Remote-Email` are stripped from incoming
  requests before `forward_auth`, then copied back from Authelia's response.
- **Terminal clipboard**: OSC 52 writes (copying from tmux and agents) are allowed;
  a program reading the clipboard (`ESC ] 52 ; c ; ?`) needs the user's confirmation —
  both in Shell and in the agents' ttyd client. Otherwise any terminal output (`cat` of
  a file, a remote server over ssh) could silently obtain the clipboard.
- **SSH**: the key lives in volume `agenthome` and is shared with root-run containers
  (`shell`, `dsh`, `hermes`, VS Code). GUI and browser run as uid 1000 and read a copy
  from the shared `sshkeys` volume; `ssh/authorized_keys` is not committed.
- **API limits**: request bodies are limited at Caddy (1 GB); agent JSON is capped
  at 64 KB; env apply writes `600`.
- **Backups**: `umask 077`, directories `700`, archives `600`; `.env` is inside the
  config archive. Encryption is available from the CLI when `BACKUP_PASSPHRASE` is
  set; UI backups run `backup.sh` without encryption (deliberately). The `backups/`
  directory contains secrets. `backup.sh` writes `SHA256SUMS`, and `restore.sh`
  verifies checksums before restoring.

## Supply chain and CI

- CLI agent versions (`@anthropic-ai/claude-code`, `@openai/codex`,
  `@qwen-code/qwen-code`, `@deepseek-ai/dsh`, `@moonshot-ai/kimi-code`,
  `opencode-ai`) and `web-push` are pinned; `ttyd` is verified by SHA256;
  Grok Build is installed from the official unified installer at a pinned
  version (the installer verifies its own SHA256); tmux plugins are pinned by
  tag. Updates are separate PRs, not random `latest` pulls.
- Base and upstream images are pinned by digest; Dependabot manages
  `github-actions`, `pip` (`requirements-ci.txt`), `npm` (`tests/e2e`), `docker`
  (Dockerfiles) and `docker-compose` (`compose.yaml`).
- `tests/e2e` uses `package-lock.json` and `npm ci`; CI tools (`ruff`, `mypy`,
  `coverage`, `actionlint`, `hadolint`, `gitleaks`) are pinned by version.
- CI: ruff, mypy, coverage gate, tests, shellcheck, actionlint, hadolint, compose
  config, Dockerfile check and gitleaks secret scanning; the security workflow runs
  Trivy for the repository, upstream images and built images, uploading SARIF to
  GitHub Security.
- Residual risk: openvscode-server, ble.sh and glab are downloaded at a pinned version
  but without checksums; Devin and Antigravity use upstream `latest` installers. Review
  these artifacts on image updates and move them to checksums/fixed versions where
  possible.

## Network and isolation

- `net_edge` — caddy + cli-proxy + the `agent-net` anchor + git-auth-helper;
  `net_front` — caddy + files/desktop; `net_auth` (internal) — caddy + auth-proxy +
  authelia; `net_power` (internal) — caddy + power + docker-proxy + git-auth-helper.
  Agents cannot reach Authelia/files/desktop/power directly.
- Secrets: `net_secrets` (internal) — the `agent-net` anchor + connector-broker;
  `net_mcp` (internal) — connector-broker + figma-developer-mcp; `net_upstream` —
  the broker's and Figma MCP's way out to external APIs. Agents reach only the broker.
- **Shared localhost**: shell, DSH, Hermes, VS Code, the browser and the CDP bridge join
  `agent-net` via `network_mode`. This gives them one localhost (dev servers are visible
  to the browser and all agents), but it also means pod processes can see each other's
  ports, and web pages in the browser can reach internal DSH/Hermes/VS Code and dev-server
  ports without Authelia. Do not run services in the pod that must not be visible to the
  browser.
- Browser CDP: Chromium listens on `127.0.0.1:9222` in the shared network namespace;
  agents and VS Code connect directly. The `browser-cdp` nginx bridge exposes `:9223` in
  the same namespace for desktop/Caddy and rewrites Host/WebSocket. Ports are not
  published on the host, but CDP has no authentication of its own.
- VS Code runs as root without a login token (access is enforced by Authelia/Caddy) and
  in the shared pod namespace; `no-new-privileges` stays enabled, `cap_drop` is removed
  so root can write to `codehome` and the shared HOME.
- `authelia`/`files` use `no-new-privileges` (files also `cap_drop: ALL`); caddy waits
  for `service_healthy` on authelia/auth-proxy/shell.

## Projects

- `projects/api.py` (shell, port 8095, `/api/projects`) — list/create/clone/delete.
- Cloning uses the shell's git credentials (SSH/`gh`/`glab`); URLs are limited to
  `git@`/`https://`/`ssh://`.
- The slug is `[a-z0-9.-]`, up to 40 characters; paths never leave `/workspace/projects`.
- Deleting a project is irreversible (the whole directory is removed); the button asks
  for confirmation.
- Any folder under `/workspace/projects` is treated as a project.

## CSRF, audit and cookies

- Mutating APIs (`/api/power`, `/api/env`, `/api/agent`, `/api/git`, `/api/projects`, `/api/sessions`)
  require `X-Agentport: 1`; without it they return 403. A cross-site form/script cannot
  set that header. When present, the API also validates same-origin and `Sec-Fetch-Site`.
- Agent notifications, UI commands, URLs and page paths are length/format validated;
  `agentport open` accepts only http(s), and `agentport upload` writes to
  `/workspace`. UI commands require an already-open portal workspace.
- Audit: `power`/`git`/`projects`/`sessions` write `user=… action=…` to
  `/var/log/agentport/audit.log` (`user` is the `Remote-User` from Caddy); the shared
  writer is `shared/agentport_http.py`. The file is stored in the named volume `auditlog`
  (mounted in power and shell) and survives container recreation; for long-term
  retention, ship it off the host.
- Authelia cookie: `same_site: lax`; session 1h, inactivity 5m — in
  `authelia/configuration.yml.tpl`.

## Limits

- Rate limits: 60 requests/min (`power`, `git`, `projects`), 300/min (`sessions`), keyed
  by `Remote-User` or IP; exceeding the limit returns 429.
- Handler HTTP timeout: 15s (slow clients do not hold threads).
- Operation timeouts: Docker 30s, git clone 600s, tmux 15s.
