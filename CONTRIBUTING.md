# Contributing

**English** · [Русский](CONTRIBUTING.ru.md)

Thanks for wanting to help. The project is small, so the rules are simple.

## Before you start

- For bugs and ideas, open an issue (templates are already available).
- For vulnerabilities, do **not** open an issue: see [SECURITY.md](SECURITY.md).
- Discuss larger changes in an issue first.

## Running locally

Docker and a domain are required (or `lvh.me` subdomains, which resolve to `127.0.0.1`).

```sh
git clone https://github.com/katrov/agentport.git
cd agentport
./install.sh
```

For a quick local setup without your own domain, use the `demo/` directory:

```sh
cd demo
./install-demo.sh
```

The first image build takes a while (the image contains all the agents).

## Style

- shell — `#!/usr/bin/env bash` and `set -euo pipefail`, with no interactive surprises;
- Python — standard library only, no new dependencies;
- configuration — variables instead of hard-coded domains and passwords;
- secrets — only in `.env`; never commit them.

## Pull request

1. Branch from `main`.
2. One logical change per PR.
3. Update `README.md` and `README.ru.md` when behavior or configuration changes.
4. Verify that `docker compose config` passes and `bash -n` is clean.

Commit messages use the imperative mood: `add dufs file manager`,
`fix caddy healthcheck`.
