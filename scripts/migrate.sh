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
# GUI-IDE удалены; ключ из старых установок больше не используется.
if grep -q '^WITH_IDES=' "$ENV_FILE"; then
  agentport_sed_i '/^WITH_IDES=/d' "$ENV_FILE"
fi
# Пользовательские глобальные переменные: файл читают compose-сервисы
# приложений и CLI через env_file.
if [ ! -f .env.global ]; then
  printf '# Пользовательские глобальные переменные (управляются через /env.html).\n' > .env.global
fi
chmod 600 .env.global
# Секреты и подключения вне агентской зоны (см. docs/PLAN-secrets-connectors.ru.md).
mkdir -p secrets
chmod 700 secrets
# VPN-режим включается только вручную через ./vpn.sh (маркер .agentport-vpn.enabled).
# Унаследованный автоматический override от предыдущих версий убираем.
if [ ! -f .agentport-vpn.enabled ] && [ -f compose.vpn.yaml ]; then
  rm -f compose.vpn.yaml .agentport-vpn.needs-down
fi
if grep -q '^AGENTPORT_VPN_AUTO=' "$ENV_FILE"; then
  agentport_sed_i '/^AGENTPORT_VPN_AUTO=/d' "$ENV_FILE"
fi
# Удалённый сервис не должен оставаться в списке автосна.
_sleep_services="$(get SLEEP_SERVICES)"
if [ -n "$_sleep_services" ]; then
  _sleep_new=""
  IFS=',' read -r -a _sleep_items <<< "$_sleep_services"
  for _sleep_svc in "${_sleep_items[@]}"; do
    if [ "$_sleep_svc" = "antigravity" ]; then
      continue
    fi
    _sleep_new="${_sleep_new:+$_sleep_new,}$_sleep_svc"
  done
  if [ "$_sleep_new" != "$_sleep_services" ]; then
    set_key SLEEP_SERVICES "$_sleep_new"
  fi
fi
# Дополнительные compose-файлы из текущего COMPOSE_FILE (compose.ssh.yaml
# и т.п.) сохраняются при переключении localhost/public.
compose_extras() {
  local old="$1" f extras=""
  local -a files
  IFS=: read -r -a files <<< "$old"
  for f in "${files[@]}"; do
    case "$f" in
      ''|compose.yaml|compose.localhost.yaml|compose.public.yaml) continue ;;
    esac
    case ":$extras:" in
      *":$f:"*) continue ;;
    esac
    extras="${extras:+$extras:}$f"
  done
  printf '%s' "$extras"
}

# Убирает генерируемый VPN-файл из списка COMPOSE_FILE; он добавляется
# заново ниже, только если существует.
strip_vpn_compose() {
  local old="$1" f out=""
  local -a files
  IFS=: read -r -a files <<< "$old"
  for f in "${files[@]}"; do
    case "$f" in
      ''|compose.vpn.yaml) continue ;;
    esac
    case ":$out:" in
      *":$f:"*) continue ;;
    esac
    out="${out:+$out:}$f"
  done
  printf '%s' "$out"
}

DOMAIN="$(get DOMAIN)"
LOCAL_HTTP="$(get LOCAL_HTTP)"; LOCAL_HTTP="${LOCAL_HTTP:-0}"
APP_HOST="$(get APP_HOST)"; APP_HOST="${APP_HOST:-$DOMAIN}"
CLI_HOST="$(get CLI_HOST)"; CLI_HOST="${CLI_HOST:-cli.$DOMAIN}"
GUI_HOST="$(get GUI_HOST)"; GUI_HOST="${GUI_HOST:-gui.$DOMAIN}"
DSH_HOST="$(get DSH_HOST)"; DSH_HOST="${DSH_HOST:-dsh.$DOMAIN}"
FILES_HOST="$(get FILES_HOST)"; FILES_HOST="${FILES_HOST:-files.$DOMAIN}"
HERMES_HOST="$(get HERMES_HOST)"; HERMES_HOST="${HERMES_HOST:-hermes.$DOMAIN}"
CODE_HOST="$(get CODE_HOST)"; CODE_HOST="${CODE_HOST:-code.$DOMAIN}"
AUTH_HOST="$(get AUTH_HOST)"; AUTH_HOST="${AUTH_HOST:-auth.$DOMAIN}"
GUI="$(get GUI)"; GUI="${GUI:-1}"
SSH_PORT="$(get SSH_PORT)"; SSH_PORT="${SSH_PORT:-2222}"
TWO_FACTOR="$(get TWO_FACTOR)"; TWO_FACTOR="${TWO_FACTOR:-1}"
HERMES="$(get HERMES)"
if [ -z "$HERMES" ] && [ -f tools.conf ]; then
  HERMES="$(sed -n 's/^[[:space:]]*hermes[[:space:]]*=[[:space:]]*\([01]\)[[:space:]]*$/\1/p' tools.conf | tail -1)"
fi
HERMES="${HERMES:-0}"
EDITORS="$(get EDITORS)"; EDITORS="${EDITORS:-code,nvim,helix,micro}"
DEFAULT_EDITOR="$(get DEFAULT_EDITOR)"; DEFAULT_EDITOR="${DEFAULT_EDITOR:-code}"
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
DESKTOP_WIDTH="$(get DESKTOP_WIDTH)"; DESKTOP_WIDTH="${DESKTOP_WIDTH:-1280}"
DESKTOP_HEIGHT="$(get DESKTOP_HEIGHT)"; DESKTOP_HEIGHT="${DESKTOP_HEIGHT:-800}"
DESKTOP_LANG="$(get DESKTOP_LANG)"; DESKTOP_LANG="${DESKTOP_LANG:-ru_RU.UTF-8}"
TZ="$(get TZ)"
[ -n "$TZ" ] || TZ="$(timedatectl show -p Timezone --value 2>/dev/null || true)"
[ -n "$TZ" ] || TZ="Europe/Moscow"
ACME_EMAIL="$(get ACME_EMAIL)"; ACME_EMAIL="${ACME_EMAIL:-admin@agentport.localhost}"
CADDY_GLOBAL="$(get CADDY_GLOBAL)"
if [ "$LOCAL_HTTP" = 1 ]; then
  CADDY_GLOBAL=""
elif [ -z "$CADDY_GLOBAL" ]; then
  case "$DOMAIN" in
    *.localhost|*.lan|*.local) CADDY_GLOBAL="local_certs" ;;
  esac
fi
HERMES_WEB_PASSWORD="$(get HERMES_WEB_PASSWORD)"
if [ -z "$HERMES_WEB_PASSWORD" ]; then
  HERMES_WEB_PASSWORD="$(openssl rand -hex 12)"
fi

APP_PORT="$(get APP_PORT)"; APP_PORT="${APP_PORT:-8080}"
CLI_PORT="$(get CLI_PORT)"; CLI_PORT="${CLI_PORT:-8081}"
GUI_PORT="$(get GUI_PORT)"; GUI_PORT="${GUI_PORT:-8082}"
DSH_PORT="$(get DSH_PORT)"; DSH_PORT="${DSH_PORT:-8083}"
FILES_PORT="$(get FILES_PORT)"; FILES_PORT="${FILES_PORT:-8084}"
CODE_PORT="$(get CODE_PORT)"; CODE_PORT="${CODE_PORT:-8085}"
HERMES_PORT="$(get HERMES_PORT)"; HERMES_PORT="${HERMES_PORT:-8086}"

OLD_COMPOSE_FILE="$(strip_vpn_compose "$(get COMPOSE_FILE)")"
COMPOSE_EXTRA="$(compose_extras "$OLD_COMPOSE_FILE")"

if [ "$LOCAL_HTTP" = 1 ]; then
  APP_HOST=localhost
  CLI_HOST=localhost
  GUI_HOST=localhost
  DSH_HOST=localhost
  FILES_HOST=localhost
  HERMES_HOST=localhost
  CODE_HOST=localhost
  AUTH_HOST=localhost
  APP_URL="http://localhost:$APP_PORT"
  CLI_URL="http://localhost:$CLI_PORT"
  GUI_URL="http://localhost:$GUI_PORT"
  DSH_URL="http://localhost:$DSH_PORT"
  FILES_URL="http://localhost:$FILES_PORT"
  CODE_URL="http://localhost:$CODE_PORT"
  HERMES_URL="http://localhost:$HERMES_PORT"
  AUTH_URL=""
  DSH_TRUSTED_HOST=localhost
  COMPOSE_FILE=compose.yaml:compose.localhost.yaml
  if [ -n "$COMPOSE_EXTRA" ]; then
    COMPOSE_FILE="$COMPOSE_FILE:$COMPOSE_EXTRA"
  fi
  CADDYFILE=Caddyfile.localhost
else
  APP_URL="https://$APP_HOST"
  CLI_URL="https://$CLI_HOST"
  GUI_URL="https://$GUI_HOST"
  DSH_URL="https://$DSH_HOST"
  FILES_URL="https://$FILES_HOST"
  CODE_URL="https://$CODE_HOST"
  HERMES_URL="https://$HERMES_HOST"
  AUTH_URL="https://$AUTH_HOST"
  DSH_TRUSTED_HOST="$DSH_HOST"
  case "$OLD_COMPOSE_FILE" in
    ''|*compose.localhost.yaml*)
      COMPOSE_FILE=compose.yaml:compose.public.yaml
      if [ -n "$COMPOSE_EXTRA" ]; then
        COMPOSE_FILE="$COMPOSE_FILE:$COMPOSE_EXTRA"
      fi
      ;;
    *compose.public.yaml*) COMPOSE_FILE="$OLD_COMPOSE_FILE" ;;
    *) COMPOSE_FILE="$OLD_COMPOSE_FILE:compose.public.yaml" ;;
  esac
  CADDYFILE="$(get CADDYFILE)"; CADDYFILE="${CADDYFILE:-Caddyfile}"
  if [ "$CADDYFILE" = "Caddyfile.localhost" ]; then CADDYFILE=Caddyfile; fi
fi

if [ -f compose.vpn.yaml ]; then
  COMPOSE_FILE="$COMPOSE_FILE:compose.vpn.yaml"
fi

# Authelia остаётся в стеке, но локальный HTTP-режим в него не ходит.
# Конфигу нужны валидные https-хосты, иначе контейнер не станет healthy.
if [ "$LOCAL_HTTP" = 1 ]; then
  AUTHELIA_DOMAIN=agentport.localhost
  AUTHELIA_APP_HOST=agentport.localhost
  AUTHELIA_CLI_HOST=cli.agentport.localhost
  AUTHELIA_GUI_HOST=gui.agentport.localhost
  AUTHELIA_DSH_HOST=dsh.agentport.localhost
  AUTHELIA_FILES_HOST=files.agentport.localhost
  AUTHELIA_HERMES_HOST=hermes.agentport.localhost
  AUTHELIA_CODE_HOST=code.agentport.localhost
  AUTHELIA_AUTH_HOST=auth.agentport.localhost
else
  AUTHELIA_DOMAIN="$DOMAIN"
  AUTHELIA_APP_HOST="$APP_HOST"
  AUTHELIA_CLI_HOST="$CLI_HOST"
  AUTHELIA_GUI_HOST="$GUI_HOST"
  AUTHELIA_DSH_HOST="$DSH_HOST"
  AUTHELIA_FILES_HOST="$FILES_HOST"
  AUTHELIA_HERMES_HOST="$HERMES_HOST"
  AUTHELIA_CODE_HOST="$CODE_HOST"
  AUTHELIA_AUTH_HOST="$AUTH_HOST"
fi

set_key LOCAL_HTTP "$LOCAL_HTTP"
set_key COMPOSE_FILE "$COMPOSE_FILE"
set_key CADDYFILE "$CADDYFILE"
set_key APP_HOST "$APP_HOST"
set_key CLI_HOST "$CLI_HOST"
set_key GUI_HOST "$GUI_HOST"
set_key DSH_HOST "$DSH_HOST"
set_key FILES_HOST "$FILES_HOST"
set_key HERMES_HOST "$HERMES_HOST"
set_key CODE_HOST "$CODE_HOST"
set_key AUTH_HOST "$AUTH_HOST"
set_key APP_PORT "$APP_PORT"
set_key CLI_PORT "$CLI_PORT"
set_key GUI_PORT "$GUI_PORT"
set_key DSH_PORT "$DSH_PORT"
set_key FILES_PORT "$FILES_PORT"
set_key CODE_PORT "$CODE_PORT"
set_key HERMES_PORT "$HERMES_PORT"
set_key DSH_PUBLIC_URL "$DSH_URL"
set_key DSH_TRUSTED_HOST "$DSH_TRUSTED_HOST"
set_key HERMES_PUBLIC_URL "$HERMES_URL"
set_key ACME_EMAIL "$ACME_EMAIL"
set_key TZ "$TZ"
set_key CADDY_GLOBAL "$CADDY_GLOBAL"
set_key HERMES_WEB_PASSWORD "$HERMES_WEB_PASSWORD"
set_key GUI "$GUI"
set_key SSH_PORT "$SSH_PORT"
set_key TWO_FACTOR "$TWO_FACTOR"
set_key HERMES "$HERMES"
set_key EDITORS "$EDITORS"
set_key DEFAULT_EDITOR "$DEFAULT_EDITOR"
set_key SHELL_IMAGE "$SHELL_IMAGE"
set_key SHELL_TARGET "$SHELL_TARGET"
set_key AGENTPORT_REPO_PATH "$PWD"
set_key SHELL_MEM "$SHELL_MEM"
set_key SHELL_CPUS "$SHELL_CPUS"
set_key DESKTOP_MEM "$DESKTOP_MEM"
set_key DESKTOP_CPUS "$DESKTOP_CPUS"
set_key DESKTOP_WIDTH "$DESKTOP_WIDTH"
set_key DESKTOP_HEIGHT "$DESKTOP_HEIGHT"
set_key DESKTOP_LANG "$DESKTOP_LANG"
chmod 600 "$ENV_FILE"

[ -f authelia/configuration.yml ] || { echo "Нет authelia/configuration.yml" >&2; exit 1; }
SESSION="$(sed -n "s/^  secret: '\(.*\)'/\1/p" authelia/configuration.yml | head -1)"
STORAGE="$(sed -n "s/^  encryption_key: '\(.*\)'/\1/p" authelia/configuration.yml | head -1)"
[ -n "$SESSION" ] || { echo "Не удалось извлечь session secret" >&2; exit 1; }
[ -n "$STORAGE" ] || { echo "Не удалось извлечь storage key" >&2; exit 1; }

sed -e "s|__DOMAIN__|$AUTHELIA_DOMAIN|g" \
    -e "s|__APP_HOST__|$AUTHELIA_APP_HOST|g" \
    -e "s|__CLI_HOST__|$AUTHELIA_CLI_HOST|g" \
    -e "s|__GUI_HOST__|$AUTHELIA_GUI_HOST|g" \
    -e "s|__DSH_HOST__|$AUTHELIA_DSH_HOST|g" \
    -e "s|__FILES_HOST__|$AUTHELIA_FILES_HOST|g" \
    -e "s|__HERMES_HOST__|$AUTHELIA_HERMES_HOST|g" \
    -e "s|__CODE_HOST__|$AUTHELIA_CODE_HOST|g" \
    -e "s|__AUTH_HOST__|$AUTHELIA_AUTH_HOST|g" \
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

EDITORS_JSON=""
IFS=',' read -ra _editor_list <<< "$EDITORS"
for _e in "${_editor_list[@]}"; do
  _e="${_e//[[:space:]]/}"
  case "$_e" in
    code|nvim|helix|micro)
      [ -n "$EDITORS_JSON" ] && EDITORS_JSON="$EDITORS_JSON, "
      EDITORS_JSON="$EDITORS_JSON\"$_e\""
      ;;
  esac
done
[ -n "$EDITORS_JSON" ] || EDITORS_JSON='"code"'

DEFAULT_EDITOR_CLEAN="$DEFAULT_EDITOR"
case ",${EDITORS}," in
  *",${DEFAULT_EDITOR},"*) ;;
  *) DEFAULT_EDITOR_CLEAN="code" ;;
esac

cat > portal/hosts.js <<HOSTS
window.AGENTPORT_HOSTS = {
  app: "$APP_URL",
  cli: "$CLI_URL",
  gui: "$GUI_URL",
  guiEnabled: $GUI,
  hermesEnabled: $HERMES,
  dsh: "$DSH_URL",
  files: "$FILES_URL",
  hermes: "$HERMES_URL",
  code: "$CODE_URL",
  editors: [$EDITORS_JSON],
  defaultEditor: "$DEFAULT_EDITOR_CLEAN",
  auth: "$AUTH_URL"
};
HOSTS
chmod 644 portal/hosts.js

bash scripts/check-env.sh
echo "Конфигурация обновлена без смены секретов."
