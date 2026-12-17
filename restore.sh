#!/usr/bin/env bash
. "$(dirname "$0")/scripts/lib/platform.sh"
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
BACKUP_PASSPHRASE="${BACKUP_PASSPHRASE:-}"
export BACKUP_PASSPHRASE

GUI="$(sed -n 's/^GUI=//p' .env 2>/dev/null | tail -1)"
GUI="${GUI:-0}"
PROFILE_ARGS=()
[ "$GUI" = 1 ] && PROFILE_ARGS=(--profile gui)

CONFIG="$(docker compose --profile gui config --format json)"
NAME="$(printf '%s' "$CONFIG" | jq -r '.name')"

echo "project: $NAME"
echo "source:  $SRC"

if [ -f "$SRC/SHA256SUMS" ]; then
  echo "Проверяю контрольные суммы..."
  (cd "$SRC" && agentport_sha256 -c SHA256SUMS) || {
    echo "Контрольные суммы бэкапа не совпали — восстановление остановлено." >&2
    exit 1
  }
fi

docker compose "${PROFILE_ARGS[@]}" down

for file in "$SRC"/*.tgz "$SRC"/*.tgz.enc; do
  [ -e "$file" ] || continue
  case "$file" in
    *.tgz.enc) vol="$(basename "$file" .tgz.enc)"; ENC=1 ;;
    *.tgz) vol="$(basename "$file" .tgz)"; ENC=0 ;;
  esac
  [ "$vol" = "config" ] && continue
  if [ -n "$ONLY" ] && ! printf ' %s ' "$ONLY" | grep -q " $vol "; then
    continue
  fi
  if [ "$ENC" = 1 ] && [ -z "$BACKUP_PASSPHRASE" ]; then
    echo "Нужен BACKUP_PASSPHRASE для $file" >&2
    exit 1
  fi
  docker volume create "${NAME}_${vol}" >/dev/null
  if [ "$ENC" = 1 ]; then
    openssl enc -d -aes-256-cbc -pbkdf2 -pass env:BACKUP_PASSPHRASE -in "$file" | \
      docker run --rm -i -v "${NAME}_${vol}:/data" alpine sh -c "cd /data && rm -rf ./* && tar xzf -"
  else
    docker run --rm -v "${NAME}_${vol}:/data" -v "$SRC:/backup:ro" alpine \
      sh -c "cd /data && rm -rf ./* && tar xzf /backup/${vol}.tgz"
  fi
  echo "  restored: $vol"
done

if [ "$RESTORE_CONFIG" = "1" ]; then
  if [ -f "$SRC/config.tgz.enc" ]; then
    [ -n "$BACKUP_PASSPHRASE" ] || { echo "Нужен BACKUP_PASSPHRASE" >&2; exit 1; }
    openssl enc -d -aes-256-cbc -pbkdf2 -pass env:BACKUP_PASSPHRASE -in "$SRC/config.tgz.enc" |       docker run --rm -i -v "$PROJECT_DIR:/dst" alpine sh -c "cd /dst && tar xzf -"
    echo "  restored: config"
  elif [ -f "$SRC/config.tgz" ]; then
    docker run --rm -v "$PROJECT_DIR:/dst" -v "$SRC:/backup:ro" alpine \
      sh -c "cd /dst && tar xzf /backup/config.tgz"
    echo "  restored: config"
  fi
fi

# SQLite-бэкап Authelia
if [ -f "$SRC/authelia-db.sqlite" ] && { [ -z "$ONLY" ] || printf ' %s ' "$ONLY" | grep -q " authelia_data "; }; then
  docker volume create "${NAME}_authelia_data" >/dev/null
  docker run --rm -v "${NAME}_authelia_data:/data" -v "$SRC:/backup:ro" alpine \
    sh -c 'mkdir -p /data && cp /backup/authelia-db.sqlite /data/db.sqlite3'
  echo "  restored: authelia_data"
fi
if [ -f "$SRC/authelia-db.sqlite.enc" ]; then
  [ -n "$BACKUP_PASSPHRASE" ] || { echo "Нужен BACKUP_PASSPHRASE" >&2; exit 1; }
  openssl enc -d -aes-256-cbc -pbkdf2 -pass env:BACKUP_PASSPHRASE -in "$SRC/authelia-db.sqlite.enc" | \
    docker run --rm -i -v "${NAME}_authelia_data:/data" alpine sh -c 'mkdir -p /data && cat > /data/db.sqlite3'
  echo "  restored: authelia_data"
fi

docker compose "${PROFILE_ARGS[@]}" up -d
echo "done"
