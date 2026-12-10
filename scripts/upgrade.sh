#!/usr/bin/env bash
# Безопасное обновление существующей установки: миграция .env и конфигов,
# затем update.sh с защитой tmux-сессий.
set -euo pipefail
cd "$(dirname "$0")/.."

[ -f .env ] || { echo "Нет .env — сначала ./install.sh" >&2; exit 1; }

./scripts/migrate.sh
./update.sh
