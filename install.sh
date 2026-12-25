#!/usr/bin/env bash
set -euo pipefail

# macOS: Docker Desktop не имеет доступа к ~/Desktop, ~/Documents, ~/Downloads (TCC)
case "$PWD" in
  "$HOME/Desktop"/*|"$HOME/Documents"/*|"$HOME/Downloads"/*)
    echo "Внимание: репозиторий в защищённой папке macOS ($PWD)." >&2
    echo "Docker Desktop может не иметь доступа к bind-mount. Перенеси, например:" >&2
    echo "  mv \"$PWD\" ~/agentport && cd ~/agentport" >&2
    echo "" >&2
    ;;
esac

# agentport требует bash >= 4 (ассоциативные массивы; macOS по умолчанию 3.2)
if ((BASH_VERSINFO[0] < 4)); then
  echo "Нужен bash 4+. На macOS: brew install bash, затем:" >&2
  echo "  /opt/homebrew/bin/bash ./start.sh" >&2
  exit 1
fi

cd "$(dirname "$0")"

[ -f tools.conf ] || cp tools.conf.example tools.conf 2>/dev/null || true

LOCAL="${LOCAL:-0}"
LOCAL_HTTP="${LOCAL_HTTP:-0}"
UPGRADE=0
GUI="${GUI:-0}"
NO_WIZARD=0
DRY_RUN=0
ASSUME_YES=0
BUILD=0
HERMES="${HERMES:-0}"
# Редакторы: включённые (code — веб-VS Code; nvim/helix/micro — терминал).
EDITORS="${EDITORS:-code,nvim,helix,micro}"
DEFAULT_EDITOR="${DEFAULT_EDITOR:-code}"
if [ -n "${APP_PORT:-}" ] || [ -n "${CLI_PORT:-}" ] || [ -n "${GUI_PORT:-}" ] \
   || [ -n "${DSH_PORT:-}" ] || [ -n "${FILES_PORT:-}" ] || [ -n "${CODE_PORT:-}" ] \
   || [ -n "${HERMES_PORT:-}" ]; then
  LOCAL_PORTS_CUSTOM=1
else
  LOCAL_PORTS_CUSTOM=0
fi
for arg in "$@"; do
  case "$arg" in
    --local) LOCAL=1; LOCAL_HTTP=1 ;;
    --with-gui) GUI=1 ;;
    --without-gui) GUI=0 ;;
    --with-hermes) HERMES=1 ;;
    --force) FORCE=1 ;;
    --build) BUILD=1 ;;
    --upgrade) UPGRADE=1 ;;
    --no-wizard) NO_WIZARD=1 ;;
    --dry-run) DRY_RUN=1 ;;
    --yes|-y) ASSUME_YES=1 ;;
    *) echo "Неизвестный аргумент: $arg (--local, --with-gui, --with-hermes, --build, --upgrade, --no-wizard, --dry-run, --yes)"; exit 1 ;;
  esac
done

if [ "${1:-}" = "--doctor" ]; then
  exec ./scripts/doctor.sh
fi

if [ "${AGENTPORT_ELEVATED:-0}" != 1 ] && [ "$(id -u)" -ne 0 ] && [ "$DRY_RUN" != 1 ]; then
  if command -v sudo >/dev/null 2>&1; then
    exec sudo -E env AGENTPORT_ELEVATED=1 FORCE="${FORCE:-0}" BUILD="${BUILD:-0}" HERMES="${HERMES:-0}" bash "$0" "$@"
  fi
  echo "Для установки нужен root (sudo): Docker, /etc/hosts и локальный CA." >&2
  exit 1
fi

if [ "$UPGRADE" = 1 ]; then
  exec ./scripts/upgrade.sh
fi

need() { command -v "$1" >/dev/null 2>&1 || { echo "Нужен $1"; exit 1; }; }
umask 077

# ---------- интерактивный мастер ----------
# В терминале (и если конфигурация не задана через переменные окружения)
# запускается мастер из scripts/setup-wizard.sh. Отключить: --no-wizard.
source ./scripts/setup-wizard.sh

DOMAIN="${DOMAIN:-}"
ACME_EMAIL="${ACME_EMAIL:-}"
ADMIN_USER="${ADMIN_USER:-admin}"
ADMIN_PASSWORD="${ADMIN_PASSWORD:-}"
TZ="${TZ:-}"
CADDY_GLOBAL="${CADDY_GLOBAL:-}"
SSH_PORT="${SSH_PORT:-2222}"
TWO_FACTOR="${TWO_FACTOR:-1}"
TRUST_CA="${TRUST_CA:-1}"
SHELL_MEM="${SHELL_MEM:-6g}"
SHELL_CPUS="${SHELL_CPUS:-4}"
DESKTOP_MEM="${DESKTOP_MEM:-5g}"
DESKTOP_CPUS="${DESKTOP_CPUS:-2}"
BROWSER_MEM="${BROWSER_MEM:-4g}"
BROWSER_CPUS="${BROWSER_CPUS:-2}"
APP_PORT="${APP_PORT:-8080}"
CLI_PORT="${CLI_PORT:-8081}"
GUI_PORT="${GUI_PORT:-8082}"
DSH_PORT="${DSH_PORT:-8083}"
FILES_PORT="${FILES_PORT:-8084}"
CODE_PORT="${CODE_PORT:-8085}"
HERMES_PORT="${HERMES_PORT:-8086}"

INTERACTIVE=0
if [ "$NO_WIZARD" != 1 ] && [ "${AGENTPORT_NONINTERACTIVE:-0}" != 1 ] && [ -t 0 ] && [ -t 1 ]; then
  if [ -z "$DOMAIN" ] || [ -z "$ACME_EMAIL" ] || [ -z "$ADMIN_PASSWORD" ]; then
    INTERACTIVE=1
  fi
fi

if [ -f .env ] && [ "${FORCE:-0}" != "1" ]; then
  if [ "$INTERACTIVE" = 1 ]; then
    _say ""
    _warn "В каталоге уже есть .env — agentport уже установлен."
    _choice=$(_ask_choice "Что сделать?" 3 \
      "Обновить безопасно (./scripts/upgrade.sh)" \
      "Переустановить (FORCE=1; сессии сбросятся, 2FA сохранится)" \
      "Выйти")
    case "$_choice" in
      *Обновить*) exec ./scripts/upgrade.sh ;;
      *Переустановить*) FORCE=1 ;;
      *) exit 0 ;;
    esac
  else
    echo "В каталоге уже есть .env — похоже, agentport уже установлен."
    echo "Повторная установка перезапишет секреты и сбросит сессии Authelia."
    echo "Безопасное обновление: ./scripts/upgrade.sh"
    echo "Полная переустановка (сессии сбросятся, TOTP сохранится): FORCE=1 ./install.sh"
    exit 1
  fi
fi

if [ "$INTERACTIVE" = 1 ]; then
  export WIZARD_DEFAULT_MODE=1
  [ "$LOCAL" = 1 ] && export WIZARD_DEFAULT_MODE=2
  export WIZARD_APPLY=1
  run_wizard
  export WIZARD_APPLY=0
else
  if [ "$LOCAL_HTTP" = 1 ]; then
    DOMAIN="${DOMAIN:-localhost}"
    ACME_EMAIL="${ACME_EMAIL:-admin@agentport.localhost}"
    CADDY_GLOBAL=""
  elif [ "$LOCAL" = 1 ]; then
    DOMAIN="${DOMAIN:-agentport.localhost}"
    ACME_EMAIL="${ACME_EMAIL:-admin@agentport.localhost}"
    CADDY_GLOBAL="local_certs"
  fi
  if [ "$LOCAL_HTTP" != 1 ] && { [ -z "$DOMAIN" ] || [ -z "$ACME_EMAIL" ] || [ -z "$ADMIN_PASSWORD" ]; }; then
    echo "Неинтерактивный режим: задай DOMAIN, ACME_EMAIL и ADMIN_PASSWORD (или запусти ./install.sh в терминале)."
    exit 1
  fi
fi
if [ "$DRY_RUN" != 1 ]; then
  command -v docker >/dev/null 2>&1 || { echo "Docker не установлен — запусти ./start.sh в терминале"; exit 1; }
  docker compose version >/dev/null 2>&1 || { echo "Нужен docker compose v2"; exit 1; }
  docker info >/dev/null 2>&1 || { echo "Docker daemon не запущен"; exit 1; }
  need openssl
  need curl
  command -v jq >/dev/null 2>&1 || echo "Предупреждение: jq не найден — backup/restore не будут работать."
fi

if [ "$LOCAL_HTTP" = 1 ]; then
  [ -n "$ADMIN_PASSWORD" ] || ADMIN_PASSWORD="$(openssl rand -hex 16 2>/dev/null || printf 'local-%s' "$RANDOM$RANDOM")"
else
  [ -n "$ADMIN_PASSWORD" ] || { echo "Пустой пароль не годится"; exit 1; }
fi

if [ "$LOCAL_HTTP" = 1 ]; then
  DOMAIN=localhost
  [ -n "$ACME_EMAIL" ] || ACME_EMAIL="admin@agentport.localhost"
  CADDY_GLOBAL=""
else
  DOMAIN="${DOMAIN#http://}"; DOMAIN="${DOMAIN#https://}"; DOMAIN="${DOMAIN%%/*}"; DOMAIN="${DOMAIN%.}"
  DOMAIN="${DOMAIN,,}"
  if ! [[ "$DOMAIN" =~ ^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$ ]]; then
    echo "Некорректный домен: $DOMAIN"
    exit 1
  fi
  if [ "$LOCAL" != 1 ]; then
    case "$ACME_EMAIL" in *@*.*) ;; *) echo "Некорректный email: $ACME_EMAIL"; exit 1 ;; esac
  fi
fi

if [ "$LOCAL_HTTP" = 1 ]; then
  APP_HOST=localhost
  CLI_HOST=localhost
  GUI_HOST=localhost
  DSH_HOST=localhost
  FILES_HOST=localhost
  HERMES_HOST=localhost
  CODE_HOST=localhost
  AUTH_HOST=localhost
else
  APP_HOST="${APP_HOST:-$DOMAIN}"
  CLI_HOST="${CLI_HOST:-cli.$DOMAIN}"
  GUI_HOST="${GUI_HOST:-gui.$DOMAIN}"
  DSH_HOST="${DSH_HOST:-dsh.$DOMAIN}"
  FILES_HOST="${FILES_HOST:-files.$DOMAIN}"
  HERMES_HOST="${HERMES_HOST:-hermes.$DOMAIN}"
  CODE_HOST="${CODE_HOST:-code.$DOMAIN}"
  AUTH_HOST="${AUTH_HOST:-auth.$DOMAIN}"
fi

if [ "$LOCAL_HTTP" = 1 ]; then
  for _port in "$APP_PORT" "$CLI_PORT" "$GUI_PORT" "$DSH_PORT" "$FILES_PORT" "$CODE_PORT" "$HERMES_PORT"; do
    case "$_port" in
      ''|*[!0-9]*) echo "Некорректный локальный порт: $_port"; exit 1 ;;
    esac
    if [ "$_port" -lt 1 ] || [ "$_port" -gt 65535 ]; then
      echo "Некорректный локальный порт: $_port"; exit 1
    fi
  done
  if [ "$(printf '%s\n' "$APP_PORT" "$CLI_PORT" "$GUI_PORT" "$DSH_PORT" "$FILES_PORT" "$CODE_PORT" "$HERMES_PORT" | sort -u | wc -l)" -ne 7 ]; then
    echo "Локальные порты должны быть разными."
    exit 1
  fi

  if [ "$LOCAL_PORTS_CUSTOM" = 0 ] && agentport_can_check_ports; then
    _base=8080
    while [ "$_base" -le 65000 ]; do
      _busy=0
      for _offset in 0 1 2 3 4 5 6; do
        if agentport_port_in_use "$((_base + _offset))"; then _busy=1; break; fi
      done
      [ "$_busy" = 0 ] && break
      _base=$((_base + 10))
    done
    APP_PORT=$_base
    CLI_PORT=$((_base + 1))
    GUI_PORT=$((_base + 2))
    DSH_PORT=$((_base + 3))
    FILES_PORT=$((_base + 4))
    CODE_PORT=$((_base + 5))
    HERMES_PORT=$((_base + 6))
  fi
fi

if [ "$LOCAL_HTTP" = 1 ]; then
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
  COMPOSE_FILE="${COMPOSE_FILE:-compose.yaml:compose.public.yaml}"
  CADDYFILE="${CADDYFILE:-Caddyfile}"
fi

# Конфигурация Authelia нужна контейнеру, чтобы он был healthy, даже в локальном
# HTTP-режиме, где вход не используется. Для него берём валидные https-хосты.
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

preflight() {
  local arch mem_mb disk_gb ports ntp docker_enabled

  arch="$(uname -m)"
  if [ "$arch" != "x86_64" ] && [ "$GUI" = 1 ]; then
    echo "Предупреждение: $arch — GUI-образ desktop собирается только под x86_64."
  fi

  mem_mb=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo 2>/dev/null || echo 0)
  if [ "$mem_mb" -gt 0 ] && [ "$mem_mb" -lt 3500 ]; then
    echo "Предупреждение: ${mem_mb} МБ RAM. Для GUI рекомендуется 8 ГБ."
  fi

  disk_gb=$(df -k . | awk 'NR==2 {print int($4/1024/1024)}')
  if [ "$disk_gb" -lt 25 ]; then
    echo "Предупреждение: свободно ${disk_gb} ГБ. Для сборки образов нужно ~25 ГБ."
  fi

  if [ "$LOCAL_HTTP" = 1 ]; then
    if agentport_can_check_ports; then
      for _port in "$APP_PORT" "$CLI_PORT" "$GUI_PORT" "$DSH_PORT" "$FILES_PORT" "$CODE_PORT" "$HERMES_PORT"; do
        if agentport_port_in_use "$_port"; then
          echo "Порт $_port на 127.0.0.1 уже занят. Задай свободные APP_PORT, CLI_PORT, GUI_PORT,"
          echo "DSH_PORT, FILES_PORT, CODE_PORT, HERMES_PORT (например, через окружение) и повтори."
          exit 1
        fi
      done
    fi
  elif agentport_can_check_ports; then
    ports_busy=0
    for _port in 80 443; do
      agentport_port_in_use "$_port" && ports_busy=1
    done
    if [ "$ports_busy" = 1 ]; then
      if [ "${FORCE:-0}" = 1 ]; then
        bash scripts/ports.sh --stop-agentport || exit 1
      elif [ "${INTERACTIVE:-0}" = 1 ] && [ -t 0 ]; then
        bash scripts/ports.sh || true
        printf 'Остановить контейнеры, которые держат 80/443? [y/N] '
        answer=""
        read -r answer || true
        case "$answer" in
          y|Y|yes|YES|да|Да)
            bash scripts/ports.sh --stop-containers || exit 1
            ;;
          *)
            echo "Порты не освобождены. Останови вручную (make ports подскажет) и повтори."
            exit 1
            ;;
        esac
      else
        bash scripts/ports.sh || true
        exit 1
      fi
    fi
  fi

  if [ "$LOCAL" != 1 ] && [ "$LOCAL_HTTP" != 1 ]; then
    if [ -z "$(agentport_host_ip "$DOMAIN")" ]; then
      echo "Предупреждение: $DOMAIN пока не резолвится — Caddy не выпустит сертификат до появления DNS."
    fi
  fi

  if command -v timedatectl >/dev/null 2>&1; then
    ntp=$(timedatectl show -p NTPSynchronized --value 2>/dev/null || echo unknown)
    if [ "$ntp" != "yes" ]; then
      echo "Предупреждение: время не синхронизировано (NTPSynchronized=$ntp). TOTP может не работать."
    fi
  fi

  if command -v systemctl >/dev/null 2>&1; then
    docker_enabled=$(systemctl is-enabled docker 2>/dev/null || echo unknown)
    if [ "$docker_enabled" != "enabled" ]; then
      echo "Предупреждение: docker не включён в автозапуск (systemctl enable docker)."
    fi
  fi

  if [ "$LOCAL_HTTP" != 1 ] && command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active"; then
    echo "Предупреждение: ufw активен. Проверь, что 80/tcp и 443/tcp разрешены:"
    echo "  ufw allow 80/tcp && ufw allow 443/tcp"
  fi
}

preflight

if [ -z "$TZ" ]; then
  TZ="$(timedatectl show -p Timezone --value 2>/dev/null || cat /etc/timezone 2>/dev/null || echo Europe/Moscow)"
fi

if [ "$INTERACTIVE" = 1 ]; then
  wizard_summary
  if [ "$DRY_RUN" = 1 ]; then
    _say ""
    _dim "Предпросмотр: установка не запускалась."
    exit 0
  fi
  if [ "$ASSUME_YES" != 1 ]; then
    wizard_confirm
  fi
fi

if [ "$DRY_RUN" = 1 ]; then
  echo "Dry run — установка не запускалась."
  exit 0
fi

if [ "$INTERACTIVE" = 1 ] && [ -f tools.conf ]; then
  _hermes="$(sed -n 's/^[[:space:]]*hermes[[:space:]]*=[[:space:]]*\([01]\)[[:space:]]*$/\1/p' tools.conf | tail -1)"
  [ -n "$_hermes" ] && HERMES="$_hermes"
fi
if [ "$HERMES" = 1 ]; then
  SHELL_TARGET="${SHELL_TARGET:-hermes}"
  SHELL_IMAGE="${SHELL_IMAGE:-ghcr.io/katrov/agentport/shell-hermes:latest}"
else
  SHELL_TARGET="${SHELL_TARGET:-shell}"
  SHELL_IMAGE="${SHELL_IMAGE:-ghcr.io/katrov/agentport/shell:latest}"
fi

HERMES_WEB_PASSWORD="$(openssl rand -hex 12)"

cat > .env <<EOF
DOMAIN=$DOMAIN
ACME_EMAIL=$ACME_EMAIL
LOCAL_HTTP=$LOCAL_HTTP
COMPOSE_FILE=$COMPOSE_FILE
CADDYFILE=$CADDYFILE
TZ=$TZ
CADDY_GLOBAL=$CADDY_GLOBAL
GUI=$GUI
SSH_PORT=$SSH_PORT
TWO_FACTOR=$TWO_FACTOR
HERMES=$HERMES
EDITORS=$EDITORS
DEFAULT_EDITOR=$DEFAULT_EDITOR
SHELL_IMAGE=$SHELL_IMAGE
SHELL_TARGET=$SHELL_TARGET
AGENTPORT_REPO_PATH=$PWD
SHELL_MEM=$SHELL_MEM
SHELL_CPUS=$SHELL_CPUS
DESKTOP_MEM=$DESKTOP_MEM
DESKTOP_CPUS=$DESKTOP_CPUS
BROWSER_MEM=$BROWSER_MEM
BROWSER_CPUS=$BROWSER_CPUS
APP_HOST=$APP_HOST
CLI_HOST=$CLI_HOST
GUI_HOST=$GUI_HOST
DSH_HOST=$DSH_HOST
FILES_HOST=$FILES_HOST
HERMES_HOST=$HERMES_HOST
CODE_HOST=$CODE_HOST
AUTH_HOST=$AUTH_HOST
APP_PORT=$APP_PORT
CLI_PORT=$CLI_PORT
GUI_PORT=$GUI_PORT
DSH_PORT=$DSH_PORT
FILES_PORT=$FILES_PORT
CODE_PORT=$CODE_PORT
HERMES_PORT=$HERMES_PORT
DSH_PUBLIC_URL=$DSH_URL
DSH_TRUSTED_HOST=$DSH_TRUSTED_HOST
HERMES_PUBLIC_URL=$HERMES_URL
HERMES_WEB_PASSWORD=$HERMES_WEB_PASSWORD
GIGACHAT_CREDENTIALS=${GIGACHAT_CREDENTIALS:-}
GIGACHAT_SCOPE=${GIGACHAT_SCOPE:-GIGACHAT_API_PERS}
GIGACHAT_MODEL=${GIGACHAT_MODEL:-GigaChat-2}
EOF
# Пользовательские глобальные переменные (заполняются через /env.html).
if [ ! -f .env.global ]; then
  printf '# Пользовательские глобальные переменные (управляются через /env.html).\n' > .env.global
fi
chmod 600 .env.global
mkdir -p secrets
chmod 700 secrets

# VPN-режим применяется отдельно, после установки: ./vpn.sh.
# Установка не должна зависеть от VPN и не подхватывает старый override.
rm -f compose.vpn.yaml .agentport-vpn.needs-down .agentport-vpn.enabled

chmod 600 .env
# Если install.sh запущен через sudo, сгенерированные файлы должны принадлежать пользователю.
if [ -n "${SUDO_UID:-}" ] && [ -n "${SUDO_GID:-}" ]; then
  chown "$SUDO_UID:$SUDO_GID" .env 2>/dev/null || true
fi
bash scripts/check-env.sh

if [ "$TWO_FACTOR" = 1 ]; then POLICY=two_factor; else POLICY=one_factor; fi

SESSION_SECRET="$(openssl rand -hex 32)"
STORAGE_KEY=""
if [ -f authelia/db.sqlite3 ] && [ -f authelia/configuration.yml ]; then
  STORAGE_KEY="$(sed -n "s/^  encryption_key: '\(.*\)'/\1/p" authelia/configuration.yml | head -1)"
fi
if [ -n "$STORAGE_KEY" ]; then
  echo "Сохраняю ключ хранилища Authelia — привязанный TOTP продолжит работать."
else
  STORAGE_KEY="$(openssl rand -base64 32)"
  echo "Новый ключ хранилища Authelia — 2FA нужно привязать при первом входе."
fi

sed -e "s|__DOMAIN__|$AUTHELIA_DOMAIN|g" \
    -e "s|__APP_HOST__|$AUTHELIA_APP_HOST|g" \
    -e "s|__CLI_HOST__|$AUTHELIA_CLI_HOST|g" \
    -e "s|__GUI_HOST__|$AUTHELIA_GUI_HOST|g" \
    -e "s|__DSH_HOST__|$AUTHELIA_DSH_HOST|g" \
    -e "s|__FILES_HOST__|$AUTHELIA_FILES_HOST|g" \
    -e "s|__HERMES_HOST__|$AUTHELIA_HERMES_HOST|g" \
    -e "s|__CODE_HOST__|$AUTHELIA_CODE_HOST|g" \
    -e "s|__AUTH_HOST__|$AUTHELIA_AUTH_HOST|g" \
    -e "s|__POLICY__|$POLICY|g" \
    -e "s|__SESSION_SECRET__|$SESSION_SECRET|g" \
    -e "s|__STORAGE_KEY__|$STORAGE_KEY|g" \
    authelia/configuration.yml.tpl > authelia/configuration.yml

echo "Генерирую argon2-хеш пароля..."
HASH="$(docker run --rm authelia/authelia:4.39.28 \
  authelia crypto hash generate argon2 --password "$ADMIN_PASSWORD" 2>/dev/null \
  | sed -n 's/^Digest: //p' || true)"
case "$HASH" in
  \$argon2id\$*) ;;
  *) echo "Не удалось получить argon2-хеш (проверь доступ к образу authelia)"; exit 1 ;;
esac

cat > authelia/users_database.yml <<EOF
users:
  $ADMIN_USER:
    displayname: "$ADMIN_USER"
    password: "$HASH"
    email: "$ACME_EMAIL"
EOF

chmod 600 authelia/configuration.yml authelia/users_database.yml
# Если install.sh запущен через sudo, файлы Authelia должны читаться контейнером.
if [ -n "${SUDO_UID:-}" ] && [ -n "${SUDO_GID:-}" ]; then
  chown -R "$SUDO_UID:$SUDO_GID" authelia 2>/dev/null || true
fi

# Редакторы: JSON-список включённых для портала + редактор по умолчанию.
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

cat > portal/hosts.js <<EOF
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
EOF
chmod 644 portal/hosts.js

PROFILE_ARGS=()
if [ "$GUI" = 1 ]; then
  PROFILE_ARGS+=(--profile gui)
fi
if [ "$HERMES" = 1 ]; then
  PROFILE_ARGS+=(--profile hermes)
fi

echo "Проверяю конфигурацию..."
docker compose "${PROFILE_ARGS[@]}" config >/dev/null

if ! docker run --rm -v "$PWD/authelia:/config" authelia/authelia:4.39.28 \
     authelia validate-config >/tmp/agentport-authelia.log 2>&1; then
  echo "Ошибка конфигурации Authelia:"; tail -20 /tmp/agentport-authelia.log; exit 1
fi

if ! docker run --rm \
     -e DOMAIN="$DOMAIN" -e APP_HOST="$APP_HOST" -e CLI_HOST="$CLI_HOST" \
     -e GUI_HOST="$GUI_HOST" -e DSH_HOST="$DSH_HOST" -e FILES_HOST="$FILES_HOST" \
     -e HERMES_HOST="$HERMES_HOST" -e CODE_HOST="$CODE_HOST" -e AUTH_HOST="$AUTH_HOST" -e ACME_EMAIL="$ACME_EMAIL" \
     -e APP_PORT="$APP_PORT" -e CLI_PORT="$CLI_PORT" -e GUI_PORT="$GUI_PORT" -e DSH_PORT="$DSH_PORT" \
     -e FILES_PORT="$FILES_PORT" -e CODE_PORT="$CODE_PORT" -e HERMES_PORT="$HERMES_PORT" \
     -v "$PWD/$CADDYFILE:/etc/caddy/Caddyfile:ro" caddy:2.11.9 \
     caddy validate --config /etc/caddy/Caddyfile >/tmp/agentport-caddy.log 2>&1; then
  echo "Ошибка конфигурации Caddy:"; tail -20 /tmp/agentport-caddy.log; exit 1
fi

if [ "$BUILD" = 1 ]; then
  echo "Собираю образы (это может занять 15–25 минут)..."
  if docker compose up --help 2>&1 | grep -q -- "--wait"; then
    docker compose "${PROFILE_ARGS[@]}" up -d --build --wait --wait-timeout 900 --remove-orphans
  else
    docker compose "${PROFILE_ARGS[@]}" up -d --build --remove-orphans
    sleep 20
  fi
else
  echo "Скачиваю готовые образы — прогресс по слоям ниже."
  echo "  (если у тебя свой локальный тег, «pull access denied» для него — нормально: образ соберётся)"
  for attempt in 1 2 3; do
    docker compose "${PROFILE_ARGS[@]}" pull --ignore-pull-failures && break
    echo "Повтор загрузки образов ($attempt/3)..."
    sleep 5
  done
  if docker compose up --help 2>&1 | grep -q -- "--wait"; then
    docker compose "${PROFILE_ARGS[@]}" up -d --wait --wait-timeout 900 --remove-orphans
  else
    docker compose "${PROFILE_ARGS[@]}" up -d --remove-orphans
    sleep 20
  fi
fi

# Caddyfile/authelia/cli-proxy/browser-cdp-конфиги — bind-mount: compose up их не
# перечитывает.
FORCE_RECREATE=(caddy auth-proxy cli-proxy authelia)
if [ "$GUI" = 1 ]; then
  FORCE_RECREATE+=(browser-cdp)
fi
if [ "$GUI" = 1 ]; then
  echo "Перезапускаю Caddy, auth-proxy, cli-proxy, Authelia и CDP-мост браузера..."
else
  echo "Перезапускаю Caddy, auth-proxy, cli-proxy и Authelia..."
fi
docker compose "${PROFILE_ARGS[@]}" up -d --force-recreate --no-deps "${FORCE_RECREATE[@]}"

# Если compose пересоздал якорь agent-net, переподключаем к нему остальной под.
bash scripts/pod-sync.sh

smoke() {
  local code auth_code
  if [ "$LOCAL_HTTP" = 1 ]; then
    for _ in $(seq 1 45); do
      code=$(curl -s --resolve "localhost:$APP_PORT:127.0.0.1" -o /dev/null -w '%{http_code}' "http://localhost:$APP_PORT/" 2>/dev/null || echo 000)
      [ "$code" = "200" ] && return 0
      sleep 2
    done
    echo "Портал не отвечает по HTTP (код $code). Проверь логи:"; docker compose logs --tail=40 caddy; return 1
  fi
  for _ in $(seq 1 45); do
    code=$(curl -sk --resolve "$APP_HOST:443:127.0.0.1" -o /dev/null -w '%{http_code}' "https://$APP_HOST/" 2>/dev/null || echo 000)
    case "$code" in 302|303) break ;; esac
    sleep 2
  done
  case "$code" in
    302|303) ;;
    *) echo "Портал не отвечает по HTTPS (код $code). Проверь DNS и логи:"; docker compose logs --tail=40 caddy; return 1 ;;
  esac

  auth_code=$(curl -sk --resolve "$AUTH_HOST:443:127.0.0.1" -o /dev/null -w '%{http_code}' "https://$AUTH_HOST/" 2>/dev/null || echo 000)
  if [ "$auth_code" != "200" ]; then
    echo "Authelia не отвечает (код $auth_code)."; docker compose logs --tail=30 auth-proxy; return 1
  fi
  return 0
}

smoke || exit 1

TRUST_OK=0
TRUST_SKIPPED=0
if [ "$LOCAL" = 1 ]; then
  if [ "$LOCAL_HTTP" = 1 ]; then
    TRUST_SKIPPED=0
  elif [ "${TRUST_CA:-1}" = 1 ]; then
    echo "Устанавливаю локальный CA в систему и браузеры..."
    if bash scripts/trust-local-ca.sh "$DOMAIN"; then
      TRUST_OK=1
    else
      echo "WARN: не удалось установить CA автоматически — см. вывод выше и README" >&2
    fi
  else
    TRUST_SKIPPED=1
  fi
fi

if [ "$HERMES" = 1 ]; then
  HERMES_NOTE="Hermes Desktop: agentport / $HERMES_WEB_PASSWORD"
else
  HERMES_NOTE="Hermes не установлен (включить: --with-hermes или «Всё» в мастере)."
fi

if [ "$LOCAL_HTTP" = 1 ]; then
  TOTP_NOTE="Локальный режим без входа: Authelia и 2FA не используются."
elif [ "$TWO_FACTOR" = 1 ]; then
  TOTP_NOTE="При первом входе Authelia попросит привязать TOTP:
  1) выбери One-Time Password -> Register device;
  2) код подтверждения не на почту, а в authelia/notifications.txt
     (файловый notifier): ./scripts/2fa-code.sh;
  3) введи код — появится QR для Google Authenticator / Aegis / 1Password."
else
  TOTP_NOTE="2FA выключен: вход только по паролю. Включить позже: TWO_FACTOR=1
  в .env, затем ./install.sh --upgrade."
fi

if [ "$LOCAL_HTTP" = 1 ]; then
  TRUST_NOTE=""
elif [ "$TRUST_OK" = 1 ]; then
  TRUST_NOTE="Локальный CA установлен в систему и NSS. Перезапусти браузер."
  if [ -n "${SSH_CONNECTION:-}" ]; then
    TRUST_NOTE="$TRUST_NOTE
  Если Chromium на другом компьютере: скопируй caddy-root.crt и scripts/trust-ca-client.sh
  на него и запусти: ./trust-ca-client.sh caddy-root.crt $DOMAIN --ip <IP-сервера>"
  fi
elif [ "$TRUST_SKIPPED" = 1 ]; then
  TRUST_NOTE="CA не устанавливался (выбрано в мастере). На машине с браузером:
  ./scripts/trust-local-ca.sh $DOMAIN (или ./scripts/trust-ca-client.sh caddy-root.crt $DOMAIN --ip <IP>)."
else
  TRUST_NOTE="CA НЕ установлен: закрой браузер и повтори: ./scripts/trust-local-ca.sh $DOMAIN"
fi


if [ "$LOCAL_HTTP" = 1 ]; then
  cat <<EOF

Готово.

  Открой $APP_URL
  Доступ только с этого компьютера (127.0.0.1), без входа и сертификатов.

  Порты:
    портал  $APP_PORT
    CLI     $CLI_PORT
    GUI     $GUI_PORT
    DSH     $DSH_PORT
    файлы   $FILES_PORT
    код     $CODE_PORT
    Hermes  $HERMES_PORT

  $HERMES_NOTE

  $TOTP_NOTE

  Сменить порты можно в .env (APP_PORT, CLI_PORT, ...), затем ./scripts/migrate.sh
  и ./update.sh. Обновление: ./update.sh
  Логи: docker compose logs -f caddy
EOF
elif [ "$LOCAL" = 1 ]; then
  cat <<EOF

Готово.

  Открой https://$APP_HOST
  $TRUST_NOTE

  Логин:  $ADMIN_USER
  Пароль: тот, что ты ввёл.

  $HERMES_NOTE

  $TOTP_NOTE

  Обновление: ./update.sh
  Логи: docker compose logs -f caddy
EOF
else
  cat <<EOF

Готово.

  1. DNS:
       A   $APP_HOST
       A   *.$APP_HOST      (wildcard для cli/gui/dsh/files/hermes/auth)
     или отдельные записи:
       $CLI_HOST
       $GUI_HOST
       $DSH_HOST
       $FILES_HOST
       $HERMES_HOST
       $CODE_HOST
       $AUTH_HOST
  2. Открыты порты 80 и 443.
  3. Открой https://$APP_HOST после получения сертификата (10–60 секунд).

  Логин:  $ADMIN_USER
  Пароль: тот, что ты ввёл.

  $HERMES_NOTE

  $TOTP_NOTE

  Обновление: ./update.sh
  Логи: docker compose logs -f caddy
EOF
fi

if [ "$GUI" != 1 ]; then
  echo
  echo "GUI не установлен (по умолчанию). Включить:"
  echo "  docker compose --profile gui up -d --build"
fi

# Файлы репозитория — пользователю, иначе следующий git pull упадёт на root-файлах.
bash "$(dirname "$0")/scripts/fix-perms.sh" >/dev/null 2>&1 || true
