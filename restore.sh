#!/usr/bin/env bash
# Восстановление volume'ов и конфигов из бэкапа.
#   CONFIRM=1 ./restore.sh backups/20261206-120000
#   CONFIRM=1 ONLY="workspace" ./restore.sh <dir> /opt/agentport
#   CONFIRM=1 RESTORE_CONFIG=1 ./restore.sh <dir>
set -euo pipefail

if [ "${CONFIRM:-0}" != "1" ]; then
  echo "Это перезапишет данные проекта. Запусти с CONFIRM=1."
  exit 1
fi

SRC="${1:?usage: restore.sh <backup-dir> [project-dir]}"
PROJECT_DIR="${2:-$(cd "$(dirname "$0")" && pwd)}"
cd "$PROJECT_DIR"

ONLY="${ONLY:-}"
RESTORE_CONFIG="${RESTORE_CONFIG:-0}"

GUI="$(sed -n 's/^GUI=//p' .env 2>/dev/null | tail -1)"
GUI="${GUI:-0}"
PROFILE_ARGS=()
[ "$GUI" = 1 ] && PROFILE_ARGS=(--profile gui)

CONFIG="$(docker compose --profile gui config --format json)"
NAME="$(printf '%s' "$CONFIG" | jq -r '.name')"

echo "project: $NAME"
echo "source:  $SRC"

docker compose "${PROFILE_ARGS[@]}" down

for file in "$SRC"/*.tgz; do
  [ -e "$file" ] || continue
  vol="$(basename "$file" .tgz)"
  [ "$vol" = "config" ] && continue
  if [ -n "$ONLY" ] && ! printf ' %s ' "$ONLY" | grep -q " $vol "; then
    continue
  fi
  docker volume create "${NAME}_${vol}" >/dev/null
  docker run --rm -v "${NAME}_${vol}:/data" -v "$SRC:/backup:ro" alpine \
    sh -c "cd /data && rm -rf ./* && tar xzf /backup/${vol}.tgz"
  echo "  restored: $vol"
done

if [ "$RESTORE_CONFIG" = "1" ] && [ -f "$SRC/config.tgz" ]; then
  docker run --rm -v "$PROJECT_DIR:/dst" -v "$SRC:/backup:ro" alpine \
    sh -c "cd /dst && tar xzf /backup/config.tgz"
  echo "  restored: config"
fi

docker compose "${PROFILE_ARGS[@]}" up -d
echo "done"
