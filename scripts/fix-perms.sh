#!/usr/bin/env bash
# Возвращает файлы репозитория пользователю, который запускал sudo.
# Нужно после install/update/reset-2fa и если power-контейнер писал .env/hosts.js.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET="${SUDO_USER:-${AGENTPORT_USER:-$(id -un)}}"

if [ "$(id -u)" -ne 0 ]; then
  exec sudo -E env AGENTPORT_USER="$TARGET" bash "$0" "$@"
fi
if ! id "$TARGET" >/dev/null 2>&1; then
  echo "fix-perms: пользователь $TARGET не найден" >&2
  exit 1
fi

chown -R "$TARGET:" "$REPO"
echo "fix-perms: $REPO → $TARGET"
