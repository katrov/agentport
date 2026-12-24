# Contributing

[English](CONTRIBUTING.md) · **Русский**

```sh
pre-commit install
make test                    # все модули unittest, включая оркестрацию
python3 -m unittest tests.test_portal_js tests.test_orchestrator tests.test_team_runtime -v
```

- Python: ruff (`E,F,W,I,UP,B`), mypy и `tests/` (включая оркестрацию команд).
- Shell: shellcheck, `bash -n`; общие хелперы — `scripts/lib/platform.sh`.
- Портал: `portal/index.css`, `portal/index.js` — без inline JS/CSS.
- CI: `.github/workflows/checks.yml` (ruff, JS, actionlint, hadolint, compose),
  `compat` (macOS), `images` (GHCR).
- Коммиты: короткий императив, обновляй `CHANGELOG.md` и README при
  пользовательских изменениях.
- Доки: README.md/README.ru.md, `docs/ARCHITECTURE.ru.md`, `docs/TROUBLESHOOTING.ru.md`, `docs/SECURITY.ru.md`; основной README на английском.
