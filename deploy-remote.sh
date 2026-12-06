#!/usr/bin/env bash
# Развёртывание agentport на удалённом сервере одной командой.
#
#   ./deploy-remote.sh root@203.0.113.10 agentport.example.com me@example.com
#   ./deploy-remote.sh user@server --update
#   ./deploy-remote.sh root@server example.com me@example.com --dry-run
#
# Опции:
#   --dry-run       показать план, ничего не меняя
#   --update        обновить код на сервере (update.sh), без install
#   --force         перезаписать .env / обновить с FORCE=1
#   --yes, -y       не спрашивать подтверждение
#   --path PATH     каталог на сервере (по умолчанию /opt/agentport)
#   --skip-initial  не запускать initial.sh (хост уже подготовлен)
#
# Переменные: ADMIN_PASSWORD, TZ, DEPLOY_SSH_PORT, APP_HOST…AUTH_HOST.
set -euo pipefail
cd "$(dirname "$0")"

usage() {
  sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
}

DRY=0
UPDATE=0
FORCE=0
YES=0
SKIP_INITIAL=0
REMOTE_PATH=/opt/agentport
ARGS=()

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1 ;;
    --update) UPDATE=1 ;;
    --force) FORCE=1 ;;
    --yes|-y) YES=1 ;;
    --skip-initial) SKIP_INITIAL=1 ;;
    --path) REMOTE_PATH="${2:?--path требует значение}"; shift ;;
    --path=*) REMOTE_PATH="${1#*=}" ;;
    -h|--help) usage; exit 0 ;;
    --*) echo "Неизвестная опция: $1"; exit 1 ;;
    *) ARGS+=("$1") ;;
  esac
  shift
done

SSH_TARGET="${ARGS[0]:-}"
DOMAIN="${ARGS[1]:-${DOMAIN:-}}"
ACME_EMAIL="${ARGS[2]:-${ACME_EMAIL:-}}"

if [ -z "$SSH_TARGET" ]; then
  usage
  exit 1
fi
case "$SSH_TARGET" in
  *@*) ;;
  *) SSH_TARGET="root@$SSH_TARGET" ;;
esac

need() { command -v "$1" >/dev/null 2>&1 || { echo "Локально нужен $1"; exit 1; }; }
need ssh
need tar
need openssl

SSH_OPTS=(-o ConnectTimeout=15)
if [ -n "${DEPLOY_SSH_PORT:-}" ]; then
  SSH_OPTS+=(-p "$DEPLOY_SSH_PORT")
fi

q() { printf '%q' "$1"; }
rssh() { ssh "${SSH_OPTS[@]}" "$SSH_TARGET" "$@"; }

if [ "$DRY" = 0 ]; then
  echo "==> Проверяю SSH: $SSH_TARGET"
  rssh true || { echo "Нет SSH-доступа к $SSH_TARGET"; exit 1; }

  REMOTE_UID="$(rssh 'id -u')"
  if [ "$REMOTE_UID" = "0" ]; then
    SUDO=""
  else
    rssh 'sudo -n true' || { echo "Нужен sudo без пароля для $SSH_TARGET"; exit 1; }
    SUDO="sudo -n "
  fi
else
  SUDO="sudo -n "
  echo "==> dry-run: SSH-проверки пропущены"
fi

if [ "$UPDATE" = 0 ] && [ -z "$DOMAIN" ]; then
  read -rp "Домен (например agentport.example.com): " DOMAIN
fi
if [ "$UPDATE" = 0 ] && [ -z "$ACME_EMAIL" ]; then
  read -rp "Email для Let's Encrypt: " ACME_EMAIL
fi

if [ "$UPDATE" = 0 ]; then
  DOMAIN="${DOMAIN#http://}"; DOMAIN="${DOMAIN#https://}"; DOMAIN="${DOMAIN%%/*}"; DOMAIN="${DOMAIN%.}"
  DOMAIN="${DOMAIN,,}"
  if ! [[ "$DOMAIN" =~ ^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$ ]]; then
    echo "Некорректный домен: $DOMAIN"
    exit 1
  fi
  case "$ACME_EMAIL" in *@*.*) ;; *) echo "Некорректный email: $ACME_EMAIL"; exit 1 ;; esac
fi

if [ "$YES" = 0 ] && [ "$DRY" = 0 ]; then
  read -rp "Развернуть на $SSH_TARGET:$REMOTE_PATH? [y/N] " ANSWER
  case "$ANSWER" in y|Y|yes|YES) ;; *) echo "Отменено"; exit 1 ;; esac
fi

RP="$(q "$REMOTE_PATH")"

# --- существующая установка ---
if [ "$DRY" = 0 ]; then
  HAS_ENV="$(rssh "[ -f $RP/.env ] && echo yes || echo no")"
else
  HAS_ENV=unknown
fi

if [ "$UPDATE" = 0 ] && [ "$HAS_ENV" = "yes" ] && [ "$FORCE" != 1 ]; then
  echo "На сервере уже есть $REMOTE_PATH/.env."
  echo "Перезапись секретов сломает сессии Authelia. Для обновления кода:"
  echo "  ./deploy-remote.sh $SSH_TARGET --update"
  exit 1
fi

# --- синхронизация кода ---
EXCLUDES=(
  --exclude=.git
  --exclude=node_modules
  --exclude=backups
  --exclude=.docker
  --exclude=.env
  --exclude=authelia/configuration.yml
  --exclude=authelia/users_database.yml
  --exclude=authelia/db.sqlite3
  --exclude=authelia/notifications.txt
  --exclude=portal/hosts.js
  --exclude='*.bundle'
  --exclude='*.tar.gz'
)

echo "==> Синхронизирую код в $SSH_TARGET:$REMOTE_PATH"
if [ "$DRY" = 1 ]; then
  echo "  + ssh $SSH_TARGET '$SUDO mkdir -p $RP'"
  echo "  + tar czf - ${EXCLUDES[*]} . | ssh $SSH_TARGET '$SUDO tar xzf - -C $RP'"
else
  rssh "$SUDO mkdir -p $RP"
  tar czf - "${EXCLUDES[@]}" . | rssh "$SUDO tar xzf - -C $RP"
fi

# --- обновление ---
if [ "$UPDATE" = 1 ]; then
  echo "==> Обновляю стек на сервере"
  if [ "$DRY" = 1 ]; then
    echo "  + cd $REMOTE_PATH && FORCE=$FORCE ./update.sh"
    exit 0
  fi
  ssh -tt "${SSH_OPTS[@]}" "$SSH_TARGET" "$SUDO bash -s" <<EOF
set -euo pipefail
cd $RP
FORCE=$FORCE ./update.sh
EOF
  echo "Готово."
  exit 0
fi

# --- установка ---
if [ -n "${ADMIN_PASSWORD:-}" ]; then
  GENERATED=0
else
  ADMIN_PASSWORD="$(openssl rand -hex 16)"
  GENERATED=1
fi

ENV_FILE="/tmp/agentport-deploy-$$.env"
QENV="$(q "$ENV_FILE")"

cleanup() {
  if [ "$DRY" = 0 ]; then
    rssh "rm -f $QENV" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

if [ "$DRY" = 1 ]; then
  echo "  + записать $ENV_FILE (600) с DOMAIN, ACME_EMAIL, ADMIN_PASSWORD, TZ"
  echo "  + cd $REMOTE_PATH && ./initial.sh --install"
  exit 0
fi

echo "==> Передаю параметры установки"
umask 077
rssh "umask 077; cat > $QENV" <<EOF
DOMAIN=$(q "$DOMAIN")
ACME_EMAIL=$(q "$ACME_EMAIL")
ADMIN_PASSWORD=$(q "$ADMIN_PASSWORD")
TZ=$(q "${TZ:-Europe/Moscow}")
EOF

echo "==> Подготовка хоста и установка (это может занять 15–25 минут)"
SSH_CMD="$SUDO bash -s"
ssh -tt "${SSH_OPTS[@]}" "$SSH_TARGET" "$SSH_CMD" <<EOF
set -euo pipefail
cd $RP
set -a
. $QENV
set +a
rm -f $QENV
export FORCE=$FORCE
if [ "$SKIP_INITIAL" = 1 ]; then
  ./install.sh
else
  ./initial.sh --install
fi
EOF

rssh "rm -f $QENV" >/dev/null 2>&1 || true
trap - EXIT

echo
echo "Готово:"
echo "  https://$DOMAIN"
echo "  логин: admin"
if [ "$GENERATED" = 1 ]; then
  echo "  пароль: $ADMIN_PASSWORD"
  echo "  (сохрани его — больше не покажу)"
fi
