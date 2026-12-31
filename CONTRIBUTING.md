# Contributing

**English** · [Русский](CONTRIBUTING.ru.md)

Thanks for wanting to help. The project is small, so the rules are simple.

## Before you start

- For bugs and ideas, open an issue (templates are already available).
- For vulnerabilities, do **not** open an issue: see [SECURITY.md](SECURITY.md).
- Discuss larger changes in an issue first.

## Running locally

```sh
git clone https://github.com/katrov/agentport.git
cd agentport
./start.sh                      # wizard: a domain or LAN mode
sudo ./install.sh --local       # no domain, TLS or sign-in — this machine only
```

Prebuilt images are pulled from GHCR; a local build (`--build`) takes 12–27 minutes.

## Checks

```sh
pre-commit install
make test                                   # python3 -m unittest discover -s tests -v
python3 -m ruff check power sessions git projects connectors tests
node --test tests/js                        # terminal clients (also part of make test)
docker compose config -q && bash -n install.sh
```

CI (`.github/workflows/checks.yml`) checks the compose config, `bash -n`, shellcheck, ruff,
mypy, gitleaks, unittest with coverage, portal JS, actionlint and hadolint, and runs the
tests on macOS (`compat`). Separate workflows: `e2e` (Playwright through Caddy/Authelia,
see `tests/e2e/README.md`), `images` (GHCR), `security` (Trivy), `pages`, `release`.

## Style

- shell — `#!/usr/bin/env bash` and `set -euo pipefail`, with no interactive surprises;
  shared helpers live in `scripts/lib/platform.sh`;
- Python — standard library only, no new dependencies; ruff (`E,F,W,I,UP,B`) and mypy;
- portal — the workspace (`portal/index.html`) has no inline JS/CSS: code lives in `portal/index.js` and `portal/index.css`;
- configuration — variables instead of hard-coded domains and passwords;
- secrets — only in `.env`; never commit them.

## Pull request

1. Branch from `main`, one logical change per PR.
2. Commit messages use a short imperative summary: `add dufs file manager`,
   `fix caddy healthcheck`.
3. When behavior or configuration changes, update `README.md`, `README.ru.md` and
   `CHANGELOG.md`; where relevant also `docs/ARCHITECTURE`, `docs/SECURITY` and
   `docs/TROUBLESHOOTING` (each document exists in English and Russian).
