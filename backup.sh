#!/usr/bin/env bash
# Бэкап volume'ов и конфигов проекта.
# Использование:
#   ./backup.sh                 # проект рядом со скриптом
#   ./backup.sh /opt/agentport   # другой каталог проекта
#   KEEP=14 BACKUP_DIR=/mnt/bak ./backup.sh
set -euo pipefail

PROJECT_DIR="${1:-$(cd "$(dirname "$0")" && pwd)}"
cd "$PROJECT_DIR"

KEEP="${KEEP:-7}"
ONLY="${ONLY:-}"
DEST_ROOT="${BACKUP_DIR:-$PROJECT_DIR/backups}"
STAMP="$(date +%Y%m%d-%H%M%S)"
OUT="$DEST_ROOT/$STAMP"
mkdir -p "$OUT"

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
  docker run --rm -v "$full:/data:ro" -v "$OUT:/backup" alpine \
    sh -c "cd /data && tar czf /backup/${vol}.tgz ."
  echo "  volume: $vol"
done

FILES=()
for f in compose.yaml Caddyfile portal authelia tools.conf tmux.conf \
         Dockerfile desktop dsh sessions hermes-web auth-proxy scripts .env; do
  [ -e "$f" ] && FILES+=("$f")
done

if [ "${#FILES[@]}" -gt 0 ] && [ -z "$ONLY" ]; then
  # от root: часть файлов Authelia принадлежит nobody и недоступна хосту
  docker run --rm -v "$PROJECT_DIR:/src:ro" -v "$OUT:/backup" alpine \
    sh -c 'cd /src && tar czf /backup/config.tgz --exclude=backups --exclude=.docker "$@"' \
    sh "${FILES[@]}"
  echo "  config: ${#FILES[@]} entries"
fi

# ротация: оставляем KEEP последних бэкапов
ls -1dt "$DEST_ROOT"/*/ 2>/dev/null | tail -n +$((KEEP + 1)) | xargs -r rm -rf

echo "done: $(du -sh "$OUT" | cut -f1)"
