# Security

**English** · [Русский](SECURITY.ru.md)

agentport gives browser access to a root terminal **inside the container**.
It is a tool for a personal server, not a multi-user platform.

## Reporting a vulnerability

Use GitHub Security Advisories: **Security → Report a vulnerability** in the
repository. Please do not open a public issue before the fix is available.

Include reproduction steps, the version (commit), and what exactly is affected.

## Threat model

- Internet → Caddy → Authelia (`two_factor`) → service. Nothing except 80/443 should be public.
- Agents have root inside the `shell` container. Compromising an agent means
  compromising the shared agent pod (shell/DSH/Hermes/VS Code/browser), but not the
  host unless the container runs with `privileged` or has `docker.sock` mounted.
- `power` is a trusted administration service on a separate internal network,
  `net_power`; agent containers are not connected to it. `power` does not mount
  `docker.sock`: it talks to Docker through `docker-proxy` with an allowlist.
- `power` does more than `start`/`stop`: env apply, backups, diagnostics, logs,
  restarting Caddy/shell, cleaning unused images/build cache and deleting selected
  volumes all need the Docker API. The proxy allowlist therefore includes creating,
  starting and stopping containers, images, volumes, networks, and `BUILD`/`SYSTEM`
  for build-cache cleanup and `/system/df`. This is a deliberate residual risk of
  the chosen design: after an RCE in `power`, the permitted Docker operations remain
  available. Full isolation would require a separate minimal helper and moving
  maintenance out of the HTTP service.
- `power` gets the repository read-write because env apply atomically writes
  `.env`/`.env.global` and updates `authelia/` and `portal/hosts.js`; code, scripts
  and documentation are covered by read-only mounts.
- Caddy strips client-supplied `Remote-*` headers before `forward_auth`; mutating
  APIs require `X-Agentport: 1` and validate `Origin`/`Sec-Fetch-Site`.
- Secrets (`.env`, `authelia/`, `.env.global`, `secrets/`) are not committed and should be
  `chmod 600`. `tools.conf` is local and gitignored.
- Backups are local and **unencrypted** by default; encryption is available only
  for CLI runs of `backup.sh` with `BACKUP_PASSPHRASE`. The `backups/` directory
  contains secrets and must be protected by filesystem permissions and the host.
  `backup.sh` writes `SHA256SUMS`; `restore.sh` verifies them before restoring.
- The audit log lives in the named volume `auditlog` (`/var/log/agentport/audit.log`).

## What counts as a vulnerability

- bypassing Authelia or 2FA;
- RCE outside the `shell` container;
- leaking secrets from the repository or images;
- forging `Remote-User`/`Remote-Groups` through Caddy/Authelia;
- CSRF, path traversal or SSRF in an API;
- supply-chain compromise (spoofed images, packages or downloaded binaries).

## What does not count

- root inside `shell` is intended behavior;
- actions available to an authenticated administrator through the `power` API
  (env apply, backups, service restarts) are standard functionality;
- Docker API access from `power` through `docker-proxy` is required for maintenance;
  the residual risk is described above;
- unencrypted local backups when `BACKUP_PASSPHRASE` is empty are a deliberate mode
  for protected backup directories.
