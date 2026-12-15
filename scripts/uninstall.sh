#!/usr/bin/env bash
. "$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)/lib/platform.sh"
# Полное удаление agentport: контейнеры, volume'ы, сети, образы agentport,
# /etc/hosts, локальный CA, сгенерированные конфиги. Каталог репозитория —
# только с --purge-repo. По умолчанию спрашивает подтверждение.
set -uo pipefail
if [ "$(id -u)" -ne 0 ] && [ "${AGENTPORT_ELEVATED:-0}" != 1 ] && command -v sudo >/dev/null 2>&1; then
  exec sudo -E env AGENTPORT_ELEVATED=1 bash "$0" "$@"
fi
cd "$(dirname "$0")/.." || exit 1
REPO="$PWD"

YES=0; PURGE_REPO=0; KEEP_BACKUPS=0; KEEP_CA=0; KEEP_IMAGES=0; DRY=0
for a in "$@"; do
  case "$a" in
    --yes|-y) YES=1 ;;
    --purge-repo) PURGE_REPO=1 ;;
    --keep-backups) KEEP_BACKUPS=1 ;;
    --keep-ca) KEEP_CA=1 ;;
    --keep-images) KEEP_IMAGES=1 ;;
    --dry-run) DRY=1 ;;
    -h|--help)
      cat <<'HELP'
./scripts/uninstall.sh [--yes] [--dry-run] [--purge-repo]
  --yes             без подтверждения
  --dry-run         только показать действия
  --purge-repo      удалить и каталог репозитория
  --keep-backups    сохранить backups/
  --keep-images     не удалять образы agentport
  --keep-ca         не трогать локальный CA
HELP
      exit 0 ;;
    *) echo "Неизвестный аргумент: $a"; exit 1 ;;
  esac
done

run() { if [ "$DRY" = 1 ]; then printf '  [dry] %s\n' "$*"; else "$@"; fi; }
say() { printf '%s\n' "$*"; }
get() { sed -n "s/^$1=//p" .env 2>/dev/null | tail -1; }
TARGET_USER="${SUDO_USER:-$(id -un)}"
TARGET_HOME="$(agentport_uid_home "$TARGET_USER" 2>/dev/null || true)"
[ -n "$TARGET_HOME" ] || TARGET_HOME="$HOME"

DOMAIN="$(get DOMAIN)"
LOCAL_HTTP="$(get LOCAL_HTTP)"
APP_HOST="$(get APP_HOST)"; APP_HOST="${APP_HOST:-${DOMAIN:-agentport.localhost}}"
CLI_HOST="$(get CLI_HOST)"; GUI_HOST="$(get GUI_HOST)"
DSH_HOST="$(get DSH_HOST)"; FILES_HOST="$(get FILES_HOST)"
HERMES_HOST="$(get HERMES_HOST)"; CODE_HOST="$(get CODE_HOST)"
AUTH_HOST="$(get AUTH_HOST)"
PROJECT="$(basename "$REPO")"

say "agentport: $REPO (проект $PROJECT)"
say "Будет удалено:"
say "  - контейнеры, сети и named volume'ы проекта"
say "  - образы agentport-* и ghcr.io/katrov/agentport/*"
if [ "$LOCAL_HTTP" = 1 ]; then
  say "  - локальный HTTP-режим: записи agentport в /etc/hosts не затрагиваются"
else
  say "  - записи agentport в /etc/hosts (маркеры и хосты)"
fi
say "  - локальный CA из system trust и NSS (если устанавливался)"
say "  - .env, .env.global, authelia-конфиги/БД, portal/hosts.js, tools.conf, caddy-root.crt"
[ "$KEEP_BACKUPS" = 1 ] || say "  - backups/"
[ "$PURGE_REPO" = 1 ] && say "  - КАТАЛОГ $REPO"
say "НЕ удаляется: общие образы caddy/authelia/nginx, правила firewall,"
say "             TOTP-запись в аутентификаторе (удали её вручную)."

if [ "$YES" != 1 ] && [ "$DRY" != 1 ]; then
  printf 'Продолжить? Напиши yes: '
  read -r answer
  [ "$answer" = yes ] || { echo "Отменено."; exit 1; }
fi
[ "$DRY" = 1 ] && say "(dry-run: ничего не меняется)"

# 1. стек
if [ -f .env ] && command -v docker >/dev/null 2>&1; then
  run docker compose --profile gui --profile hermes down --volumes --remove-orphans --rmi local || true
fi

# 2. остатки по метке проекта
if command -v docker >/dev/null 2>&1; then
  ids="$(docker ps -aq --filter "label=com.docker.compose.project=$PROJECT" 2>/dev/null || true)"
  [ -n "$ids" ] && run docker rm -f $ids
  vols="$(docker volume ls -q --filter "label=com.docker.compose.project=$PROJECT" 2>/dev/null || true)"
  [ -n "$vols" ] && run docker volume rm $vols
  nets="$(docker network ls -q --filter "label=com.docker.compose.project=$PROJECT" 2>/dev/null || true)"
  [ -n "$nets" ] && run docker network rm $nets
  if [ "$KEEP_IMAGES" != 1 ]; then
    imgs="$(docker images --format '{{.Repository}}:{{.Tag}}' 2>/dev/null | grep -E '^(agentport-|ghcr.io/katrov/agentport/)' || true)"
    for img in $imgs; do run docker rmi -f "$img"; done
  fi
fi

# 3. /etc/hosts
if [ -f /etc/hosts ] && grep -q '# agentport local begin' /etc/hosts 2>/dev/null; then
  run agentport_sed_i '/^# agentport local begin$/,/^# agentport local end$/d' /etc/hosts
fi
if [ "$LOCAL_HTTP" != 1 ]; then
  for h in "$APP_HOST" "$CLI_HOST" "$GUI_HOST" "$DSH_HOST" "$FILES_HOST" "$HERMES_HOST" "$CODE_HOST" "$AUTH_HOST"; do
    [ -n "$h" ] || continue
    [ "$h" = "localhost" ] && continue
    if grep -qE "[[:space:]]$h\$" /etc/hosts 2>/dev/null; then
      run agentport_sed_i "\|[[:space:]]$h\$|d" /etc/hosts
    fi
  done
fi

# 4. локальный CA
if [ "$KEEP_CA" != 1 ]; then
  for f in /usr/local/share/ca-certificates/agentport-local-ca.crt \
           /etc/ca-certificates/trust-source/anchors/agentport-local-ca.crt \
           /etc/pki/ca-trust/source/anchors/agentport-local-ca.crt; do
    [ -e "$f" ] && run rm -f "$f"
  done
  command -v update-ca-certificates >/dev/null 2>&1 && run update-ca-certificates
  command -v update-ca-trust >/dev/null 2>&1 && run update-ca-trust
  if command -v certutil >/dev/null 2>&1; then
    while IFS= read -r db; do
      [ -n "$db" ] && certutil -D -d "sql:$db" -n "agentport local CA" >/dev/null 2>&1 || true
    done < <(find "$TARGET_HOME" -maxdepth 6 \( -name cert9.db -o -name cert8.db \) -printf '%h\n' 2>/dev/null | sort -u)
  fi
  run rm -f "$REPO/caddy-root.crt"
fi

# 5. сгенерированные файлы
for f in .env .env.global .env-apply.log tools.conf \
         authelia/configuration.yml authelia/users_database.yml authelia/db.sqlite3 \
         authelia/notifications.txt authelia/*.bak.* portal/hosts.js ssh/authorized_keys; do
  [ -e "$f" ] && run rm -f "$f"
done
if [ "$KEEP_BACKUPS" != 1 ] && [ -d backups ]; then
  run rm -rf backups
fi

# 6. каталог репозитория
if [ "$PURGE_REPO" = 1 ]; then
  say "Удаляю каталог $REPO"
  if [ "$DRY" != 1 ]; then
    cd /tmp && rm -rf "$REPO"
  fi
fi

say "agentport удалён. Осталось вручную: TOTP-запись в аутентификаторе и,"
say "при необходимости, firewall-правила 80/443, которые ставил initial.sh."
