#!/usr/bin/env bash
. "$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)/lib/platform.sh"
# Добавляет новые ключи в .env и перегенерирует конфиги, не меняя секреты.
set -euo pipefail
cd "$(dirname "$0")/.."

ENV_FILE=.env
[ -f "$ENV_FILE" ] || { echo "Нет .env — это не обновление" >&2; exit 1; }
[ -f tools.conf ] || cp tools.conf.example tools.conf 2>/dev/null || true

get() { sed -n "s/^$1=//p" "$ENV_FILE" | tail -1; }
set_key() {
  local key="$1" value="$2"
  if grep -q "^${key}=" "$ENV_FILE"; then
    agentport_sed_i "s|^${key}=.*|${key}=${value}|" "$ENV_FILE"
  else
    printf '%s=%s\n' "$key" "$value" >> "$ENV_FILE"
  fi
}

DOMAIN="$(get DOMAIN)"
APP_HOST="$(get APP_HOST)"; APP_HOST="${APP_HOST:-$DOMAIN}"
CLI_HOST="$(get CLI_HOST)"; CLI_HOST="${CLI_HOST:-cli.$DOMAIN}"
GUI_HOST="$(get GUI_HOST)"; GUI_HOST="${GUI_HOST:-gui.$DOMAIN}"
DSH_HOST="$(get DSH_HOST)"; DSH_HOST="${DSH_HOST:-dsh.$DOMAIN}"
FILES_HOST="$(get FILES_HOST)"; FILES_HOST="${FILES_HOST:-files.$DOMAIN}"
HERMES_HOST="$(get HERMES_HOST)"; HERMES_HOST="${HERMES_HOST:-hermes.$DOMAIN}"
CODE_HOST="$(get CODE_HOST)"; CODE_HOST="${CODE_HOST:-code.$DOMAIN}"
AUTH_HOST="$(get AUTH_HOST)"; AUTH_HOST="${AUTH_HOST:-auth.$DOMAIN}"
GUI="$(get GUI)"; GUI="${GUI:-1}"
WITH_IDES="$(get WITH_IDES)"; WITH_IDES="${WITH_IDES:-1}"
SSH_PORT="$(get SSH_PORT)"; SSH_PORT="${SSH_PORT:-2222}"
TWO_FACTOR="$(get TWO_FACTOR)"; TWO_FACTOR="${TWO_FACTOR:-1}"
HERMES="$(get HERMES)"
if [ -z "$HERMES" ] && [ -f tools.conf ]; then
  HERMES="$(sed -n 's/^[[:space:]]*hermes[[:space:]]*=[[:space:]]*\([01]\)[[:space:]]*$/\1/p' tools.conf | tail -1)"
fi
HERMES="${HERMES:-0}"
SHELL_IMAGE="$(get SHELL_IMAGE)"
SHELL_TARGET="$(get SHELL_TARGET)"
case "$SHELL_IMAGE" in
  ""|"ghcr.io/katrov/agentport/shell:latest"|"ghcr.io/katrov/agentport/shell-hermes:latest")
    if [ "$HERMES" = 1 ]; then
      SHELL_IMAGE="ghcr.io/katrov/agentport/shell-hermes:latest"
      SHELL_TARGET=hermes
    else
      SHELL_IMAGE="ghcr.io/katrov/agentport/shell:latest"
      SHELL_TARGET=shell
    fi
    ;;
esac
if [ -z "$SHELL_TARGET" ]; then
  if [ "$HERMES" = 1 ]; then SHELL_TARGET=hermes; else SHELL_TARGET=shell; fi
fi
SHELL_MEM="$(get SHELL_MEM)"; SHELL_MEM="${SHELL_MEM:-6g}"
SHELL_CPUS="$(get SHELL_CPUS)"; SHELL_CPUS="${SHELL_CPUS:-4}"
DESKTOP_MEM="$(get DESKTOP_MEM)"; DESKTOP_MEM="${DESKTOP_MEM:-5g}"
DESKTOP_CPUS="$(get DESKTOP_CPUS)"; DESKTOP_CPUS="${DESKTOP_CPUS:-2}"
TZ="$(get TZ)"
[ -n "$TZ" ] || TZ="$(timedatectl show -p Timezone --value 2>/dev/null || true)"
[ -n "$TZ" ] || TZ="Europe/Moscow"
ACME_EMAIL="$(get ACME_EMAIL)"; ACME_EMAIL="${ACME_EMAIL:-admin@agentport.localhost}"
CADDY_GLOBAL="$(get CADDY_GLOBAL)"
if [ -z "$CADDY_GLOBAL" ]; then
  case "$DOMAIN" in
    *.localhost|*.lan|*.local) CADDY_GLOBAL="local_certs" ;;
  esac
fi
HERMES_WEB_PASSWORD="$(get HERMES_WEB_PASSWORD)"
if [ -z "$HERMES_WEB_PASSWORD" ]; then
  HERMES_WEB_PASSWORD="$(openssl rand -hex 12)"
fi

set_key APP_HOST "$APP_HOST"
set_key CLI_HOST "$CLI_HOST"
set_key GUI_HOST "$GUI_HOST"
set_key DSH_HOST "$DSH_HOST"
set_key FILES_HOST "$FILES_HOST"
set_key HERMES_HOST "$HERMES_HOST"
set_key CODE_HOST "$CODE_HOST"
set_key AUTH_HOST "$AUTH_HOST"
set_key ACME_EMAIL "$ACME_EMAIL"
set_key TZ "$TZ"
set_key CADDY_GLOBAL "$CADDY_GLOBAL"
set_key HERMES_WEB_PASSWORD "$HERMES_WEB_PASSWORD"
set_key GUI "$GUI"
set_key WITH_IDES "$WITH_IDES"
set_key SSH_PORT "$SSH_PORT"
set_key TWO_FACTOR "$TWO_FACTOR"
set_key HERMES "$HERMES"
set_key SHELL_IMAGE "$SHELL_IMAGE"
set_key SHELL_TARGET "$SHELL_TARGET"
set_key AGENTPORT_REPO_PATH "$PWD"
set_key SHELL_MEM "$SHELL_MEM"
set_key SHELL_CPUS "$SHELL_CPUS"
set_key DESKTOP_MEM "$DESKTOP_MEM"
set_key DESKTOP_CPUS "$DESKTOP_CPUS"
chmod 600 "$ENV_FILE"

[ -f authelia/configuration.yml ] || { echo "Нет authelia/configuration.yml" >&2; exit 1; }
SESSION="$(sed -n "s/^  secret: '\(.*\)'/\1/p" authelia/configuration.yml | head -1)"
STORAGE="$(sed -n "s/^  encryption_key: '\(.*\)'/\1/p" authelia/configuration.yml | head -1)"
[ -n "$SESSION" ] || { echo "Не удалось извлечь session secret" >&2; exit 1; }
[ -n "$STORAGE" ] || { echo "Не удалось извлечь storage key" >&2; exit 1; }

sed -e "s|__DOMAIN__|$DOMAIN|g" \
    -e "s|__APP_HOST__|$APP_HOST|g" \
    -e "s|__CLI_HOST__|$CLI_HOST|g" \
    -e "s|__GUI_HOST__|$GUI_HOST|g" \
    -e "s|__DSH_HOST__|$DSH_HOST|g" \
    -e "s|__FILES_HOST__|$FILES_HOST|g" \
    -e "s|__HERMES_HOST__|$HERMES_HOST|g" \
    -e "s|__CODE_HOST__|$CODE_HOST|g" \
    -e "s|__AUTH_HOST__|$AUTH_HOST|g" \
    -e "s|__POLICY__|$([ "$TWO_FACTOR" = 1 ] && echo two_factor || echo one_factor)|g" \
    -e "s|__SESSION_SECRET__|$SESSION|g" \
    -e "s|__STORAGE_KEY__|$STORAGE|g" \
    authelia/configuration.yml.tpl > authelia/configuration.yml
chmod 600 authelia/configuration.yml

# База Authelia переехала в named volume authelia_data (/data/db.sqlite3).
if [ -f authelia/db.sqlite3 ]; then
  if docker compose run --rm --no-deps --entrypoint sh authelia \
      -c 'mkdir -p /data && cp /config/db.sqlite3 /data/db.sqlite3' >/dev/null 2>&1; then
    mv authelia/db.sqlite3 "authelia/db.sqlite3.migrated.$(date +%s)" 2>/dev/null || true
    echo "База Authelia перенесена в volume authelia_data."
  fi
fi

cat > portal/hosts.js <<EOF
window.AGENTPORT_HOSTS = {
  app: "$APP_HOST",
  cli: "$CLI_HOST",
  gui: "$GUI_HOST",
  guiEnabled: $GUI,
  hermesEnabled: $HERMES,
  dsh: "$DSH_HOST",
  files: "$FILES_HOST",
  hermes: "$HERMES_HOST",
  code: "$CODE_HOST",
  auth: "$AUTH_HOST"
};
EOF
chmod 644 portal/hosts.js

bash scripts/check-env.sh
echo "Конфигурация обновлена без смены секретов."
