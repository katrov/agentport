#!/usr/bin/env bash
# Одна команда для старта agentport (без флагов):
#   ./start.sh
# Дальше всё интерактивно: подготовка хоста и ресурсы → конфигурация → установка.
set -euo pipefail
cd "$(dirname "$0")" || exit 1
exec ./install.sh
