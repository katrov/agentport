#!/usr/bin/env bash
# Применение или отключение VPN-режима agentport.
#   ./vpn.sh         — найти VPN DNS, собрать compose.vpn.yaml и применить стек
#   ./vpn.sh --off   — убрать VPN-настройки и вернуть обычные сети Docker
set -euo pipefail
cd "$(dirname "$0")"

case "${1:-apply}" in
  -h|--help)
    sed -n '2,4p' "$0" | sed 's/^# \{0,1\}//'
    exit 0
    ;;
esac

[ -f .env ] || { echo "Нет .env — сначала ./install.sh" >&2; exit 1; }

case "${1:-apply}" in
  apply|--apply)
    bash scripts/vpn-setup.sh --require-vpn
    : > .agentport-vpn.enabled
    ./update.sh
    ;;
  off|--off)
    had=0
    [ -f compose.vpn.yaml ] && had=1
    [ -f .agentport-vpn.needs-down ] && had=1
    rm -f compose.vpn.yaml .agentport-vpn.enabled
    if [ "$had" = 1 ]; then
      # update.sh увидит маркер и пересоздаст сети в обычном режиме.
      : > .agentport-vpn.needs-down
    fi
    ./update.sh
    ;;
  *)
    echo "Использование: ./vpn.sh [--apply|--off]" >&2
    exit 1
    ;;
esac
