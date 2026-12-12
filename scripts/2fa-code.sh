#!/usr/bin/env bash
# Показывает последнее уведомление Authelia (код подтверждения регистрации TOTP).
# Notifier в проекте файловый: письма не отправляются, а пишутся в этот файл.
set -euo pipefail
cd "$(dirname "$0")/.."

F=authelia/notifications.txt
if [ ! -s "$F" ]; then
  echo "Нет $F — сначала нажми «Register device» в Authelia." >&2
  exit 1
fi

echo "Последнее уведомление ($F):"
echo "----------------------------------------"
tail -60 "$F"
