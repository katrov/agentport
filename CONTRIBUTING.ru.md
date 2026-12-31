# Contributing

[English](CONTRIBUTING.md) · **Русский**

Спасибо, что хочешь помочь. Проект небольшой, поэтому правила простые.

## Перед началом

- для багов и идей — issue (шаблоны уже есть);
- для уязвимостей — **не issue**, а [SECURITY.ru.md](SECURITY.ru.md);
- крупные изменения лучше сначала обсудить в issue.

## Локальный запуск

```sh
git clone https://github.com/katrov/agentport.git
cd agentport
./start.sh                      # мастер: домен или режим локальной сети
sudo ./install.sh --local       # без домена, TLS и входа — только на этой машине
```

Готовые образы скачиваются из GHCR; локальная сборка (`--build`) занимает 12–27 минут.

## Проверки

```sh
pre-commit install
make test                                   # python3 -m unittest discover -s tests -v
python3 -m ruff check power sessions git projects connectors tests
node --test tests/js                        # клиенты терминала (входят и в make test)
docker compose config -q && bash -n install.sh
```

CI (`.github/workflows/checks.yml`) проверяет compose-конфиг, `bash -n`, shellcheck, ruff,
mypy, gitleaks, unittest с покрытием, JS портала, actionlint, hadolint и запускает тесты
на macOS (`compat`). Отдельные workflow: `e2e` (Playwright через Caddy/Authelia, см.
`tests/e2e/README.md`), `images` (GHCR), `security` (Trivy), `pages`, `release`.

## Стиль

- shell — `#!/usr/bin/env bash`, `set -euo pipefail`, без интерактивных сюрпризов; общие
  хелперы — `scripts/lib/platform.sh`;
- python — только стандартная библиотека, без новых зависимостей; ruff (`E,F,W,I,UP,B`) и mypy;
- портал — workspace (`portal/index.html`) без inline JS/CSS: код в `portal/index.js` и `portal/index.css`;
- конфиги — переменные вместо хардкода доменов и паролей;
- секреты — только через `.env`, в репозиторий не попадают.

## Pull request

1. Ветка от `main`, один логический change на PR.
2. Сообщение коммита — короткий императив: `add dufs file manager`, `fix caddy healthcheck`.
3. Если меняется поведение или конфигурация — обнови `README.md`, `README.ru.md` и
   `CHANGELOG.md`; при необходимости — `docs/ARCHITECTURE`, `docs/SECURITY`,
   `docs/TROUBLESHOOTING` (каждый документ есть на английском и русском).
