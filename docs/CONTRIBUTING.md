# Contributing

**English** · [Русский](CONTRIBUTING.ru.md)

```sh
pre-commit install
make test                    # all unittest modules, including orchestration
python3 -m unittest tests.test_portal_js tests.test_orchestrator tests.test_team_runtime -v
```

- Python: ruff (`E,F,W,I,UP,B`), mypy and `tests/` (including team orchestration).
- Shell: shellcheck and `bash -n`; shared helpers live in `scripts/lib/platform.sh`.
- Portal: no inline JS/CSS in `portal/index.css` / `portal/index.js`;
  page scripts live in separate `.js` files.
- CI: `.github/workflows/checks.yml` (ruff, JS, actionlint, hadolint, compose),
  `compat` (macOS), `images` (GHCR).
- Commits: short imperative summary; update `CHANGELOG.md` and both READMEs for
  user-facing changes.
- Docs: `README.md` / `README.ru.md`, `docs/ARCHITECTURE.md`,
  `docs/TROUBLESHOOTING.md`, `docs/SECURITY.md`; the main README is in English.
