#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

need() { command -v "$1" >/dev/null 2>&1 || { echo "Нужен $1"; exit 1; }; }
need docker
docker compose version >/dev/null 2>&1 || { echo "Нужен docker compose v2"; exit 1; }
need openssl

DOMAIN="${DOMAIN:-}"
ACME_EMAIL="${ACME_EMAIL:-}"
ADMIN_USER="${ADMIN_USER:-admin}"
ADMIN_PASSWORD="${ADMIN_PASSWORD:-}"
TZ="${TZ:-Europe/Moscow}"

[ -n "$DOMAIN" ] || read -rp "Домен (например agentport.example.com): " DOMAIN
[ -n "$ACME_EMAIL" ] || read -rp "Email для Let's Encrypt: " ACME_EMAIL
if [ -z "$ADMIN_PASSWORD" ]; then
  read -rsp "Пароль для $ADMIN_USER: " ADMIN_PASSWORD
  echo
fi
[ -n "$ADMIN_PASSWORD" ] || { echo "Пустой пароль не годится"; exit 1; }

APP_HOST="${APP_HOST:-$DOMAIN}"
CLI_HOST="${CLI_HOST:-cli.$DOMAIN}"
GUI_HOST="${GUI_HOST:-gui.$DOMAIN}"
DSH_HOST="${DSH_HOST:-dsh.$DOMAIN}"
FILES_HOST="${FILES_HOST:-files.$DOMAIN}"
HERMES_HOST="${HERMES_HOST:-hermes.$DOMAIN}"
AUTH_HOST="${AUTH_HOST:-auth.$DOMAIN}"

HERMES_WEB_PASSWORD="$(openssl rand -hex 12)"

cat > .env <<EOF
DOMAIN=$DOMAIN
ACME_EMAIL=$ACME_EMAIL
TZ=$TZ
APP_HOST=$APP_HOST
CLI_HOST=$CLI_HOST
GUI_HOST=$GUI_HOST
DSH_HOST=$DSH_HOST
FILES_HOST=$FILES_HOST
HERMES_HOST=$HERMES_HOST
AUTH_HOST=$AUTH_HOST
HERMES_WEB_PASSWORD=$HERMES_WEB_PASSWORD
EOF
chmod 600 .env

SESSION_SECRET="$(openssl rand -hex 32)"
STORAGE_KEY="$(openssl rand -base64 32)"

sed -e "s|__DOMAIN__|$DOMAIN|g" \
    -e "s|__APP_HOST__|$APP_HOST|g" \
    -e "s|__CLI_HOST__|$CLI_HOST|g" \
    -e "s|__GUI_HOST__|$GUI_HOST|g" \
    -e "s|__DSH_HOST__|$DSH_HOST|g" \
    -e "s|__FILES_HOST__|$FILES_HOST|g" \
    -e "s|__HERMES_HOST__|$HERMES_HOST|g" \
    -e "s|__AUTH_HOST__|$AUTH_HOST|g" \
    -e "s|__SESSION_SECRET__|$SESSION_SECRET|g" \
    -e "s|__STORAGE_KEY__|$STORAGE_KEY|g" \
    authelia/configuration.yml.tpl > authelia/configuration.yml

echo "Генерирую argon2-хеш пароля..."
HASH_OUT="$(docker run --rm authelia/authelia:latest \
  authelia crypto hash generate argon2 --password "$ADMIN_PASSWORD" 2>/dev/null || true)"
[ -n "$HASH_OUT" ] || HASH_OUT="$(docker run --rm authelia/authelia:latest \
  crypto hash generate argon2 --password "$ADMIN_PASSWORD" 2>/dev/null || true)"
HASH="$(printf '%s\n' "$HASH_OUT" | sed -n 's/^Digest: //p')"
[ -n "$HASH" ] || { echo "Не удалось получить хеш пароля"; exit 1; }

cat > authelia/users_database.yml <<EOF
users:
  $ADMIN_USER:
    displayname: "$ADMIN_USER"
    password: "$HASH"
    email: "$ACME_EMAIL"
EOF

chmod 600 authelia/configuration.yml authelia/users_database.yml

cat > portal/hosts.js <<EOF
window.AGENTPORT_HOSTS = {
  app: "$APP_HOST",
  cli: "$CLI_HOST",
  gui: "$GUI_HOST",
  dsh: "$DSH_HOST",
  files: "$FILES_HOST",
  hermes: "$HERMES_HOST",
  auth: "$AUTH_HOST"
};
EOF

docker compose up -d --build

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
       $AUTH_HOST
  2. Открыты порты 80 и 443.
  3. Открой https://$APP_HOST после получения сертификата (10–60 секунд).

  Логин:  $ADMIN_USER
  Пароль: тот, что ты ввёл.

  Hermes Desktop: agentport / $HERMES_WEB_PASSWORD

  При первом входе Authelia предложит привязать TOTP —
  отсканируй QR в Google Authenticator / Aegis / 1Password.

  Логи: docker compose logs -f caddy
EOF
