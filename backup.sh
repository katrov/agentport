#!/usr/bin/env bash
. "$(dirname "$0")/scripts/lib/platform.sh"
# Бэкап volume'ов и конфигов проекта.
# Использование:
#   ./backup.sh                 # проект рядом со скриптом
#   ./backup.sh /opt/agentport   # другой каталог проекта
#   KEEP=14 BACKUP_DIR=/mnt/bak ./backup.sh
set -euo pipefail
umask 077

PROJECT_DIR="${1:-$(cd "$(dirname "$0")" && pwd)}"
cd "$PROJECT_DIR"

KEEP="${KEEP:-7}"
ONLY="${ONLY:-}"
BACKUP_PASSPHRASE="${BACKUP_PASSPHRASE:-}"
export BACKUP_PASSPHRASE
DEST_ROOT="${BACKUP_DIR:-$PROJECT_DIR/backups}"
STAMP="$(date +%Y%m%d-%H%M%S)"
OUT="$DEST_ROOT/$STAMP"
mkdir -p "$OUT"
chmod 700 "$OUT"

CONFIG="$(docker compose --profile gui config --format json)"
NAME="$(printf '%s' "$CONFIG" | jq -r '.name')"

echo "project: $NAME"
echo "target:  $OUT"

for vol in $(printf '%s' "$CONFIG" | jq -r '.volumes | keys[]'); do
  if [ -n "$ONLY" ] && ! printf ' %s ' "$ONLY" | grep -q " $vol "; then
    continue
  fi
  full="${NAME}_${vol}"
  if ! docker volume inspect "$full" >/dev/null 2>&1; then
    continue
  fi
  if [ "$vol" = "authelia_data" ]; then
    if [ -n "$BACKUP_PASSPHRASE" ]; then
      docker run --rm -v "$full:/data:ro" alpine \
        sh -c 'apk add --no-cache sqlite >/dev/null 2>&1; sqlite3 /data/db.sqlite3 ".backup /tmp/db.sqlite"; cat /tmp/db.sqlite' | \
        openssl enc -aes-256-cbc -salt -pbkdf2 -pass env:BACKUP_PASSPHRASE > "$OUT/authelia-db.sqlite.enc"
      chmod 600 "$OUT/authelia-db.sqlite.enc"
    else
      docker run --rm -v "$full:/data:ro" -v "$OUT:/backup" alpine \
        sh -c 'apk add --no-cache sqlite >/dev/null 2>&1; sqlite3 /data/db.sqlite3 ".backup /backup/authelia-db.sqlite"'
      chmod 600 "$OUT/authelia-db.sqlite"
    fi
    echo "  volume: authelia_data (sqlite backup)"
    continue
  fi
  if [ -n "$BACKUP_PASSPHRASE" ]; then
    docker run --rm -v "$full:/data:ro" alpine tar czf - -C /data . | \
      openssl enc -aes-256-cbc -salt -pbkdf2 -pass env:BACKUP_PASSPHRASE > "$OUT/${vol}.tgz.enc"
    chmod 600 "$OUT/${vol}.tgz.enc"
  else
    docker run --rm -v "$full:/data:ro" -v "$OUT:/backup" alpine \
      sh -c "cd /data && tar czf /backup/${vol}.tgz ."
    chmod 600 "$OUT/${vol}.tgz"
  fi
  echo "  volume: $vol"
done

FILES=()
for f in compose.yaml compose.ssh.yaml compose.public.yaml compose.localhost.yaml \
         Caddyfile Caddyfile.localhost portal authelia tools.conf tmux.conf \
         shared connectors secrets \
         Dockerfile desktop dsh sessions hermes-web auth-proxy scripts ssh/sshd_config \
         .env .env.global; do
  [ -e "$f" ] && FILES+=("$f")
done

if [ "${#FILES[@]}" -gt 0 ] && [ -z "$ONLY" ]; then
  # от root: часть файлов Authelia принадлежит nobody и недоступна хосту
  if [ -n "$BACKUP_PASSPHRASE" ]; then
    docker run --rm -v "$PROJECT_DIR:/src:ro" alpine \
      sh -c 'cd /src && tar czf - --exclude=backups --exclude=.docker "$@"' \
      sh "${FILES[@]}" | \
      openssl enc -aes-256-cbc -salt -pbkdf2 -pass env:BACKUP_PASSPHRASE > "$OUT/config.tgz.enc"
    chmod 600 "$OUT/config.tgz.enc"
  else
    docker run --rm -v "$PROJECT_DIR:/src:ro" -v "$OUT:/backup" alpine \
      sh -c 'cd /src && tar czf /backup/config.tgz --exclude=backups --exclude=.docker "$@"' \
      sh "${FILES[@]}"
    chmod 600 "$OUT/config.tgz"
  fi
  echo "  config: ${#FILES[@]} entries"
fi

# Контрольные суммы всех файлов бэкапа: restore проверяет их до восстановления.
(
  cd "$OUT"
  files=()
  for f in *; do
    [ -f "$f" ] && [ "$f" != "SHA256SUMS" ] && files+=("$f")
  done
  if [ "${#files[@]}" -gt 0 ]; then
    agentport_sha256 "${files[@]}" > SHA256SUMS
    chmod 600 SHA256SUMS
  fi
)

# ротация: оставляем KEEP последних бэкапов
ls -1dt "$DEST_ROOT"/*/ 2>/dev/null | tail -n +$((KEEP + 1)) | agentport_xargs_r rm -rf

echo "done: $(du -sh "$OUT" | cut -f1)"
