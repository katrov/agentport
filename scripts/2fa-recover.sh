#!/usr/bin/env bash
# Вход без старого телефона: удаляет TOTP пользователя или выпускает новый.
#   ./scripts/2fa-recover.sh [user]            # удалить TOTP
#   ./scripts/2fa-recover.sh [user] generate   # новый otpauth:// для desktop-приложения
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
[ -f .env ] || { echo "Нет .env — запусти из каталога установки." >&2; exit 1; }
get() { sed -n "s/^$1=//p" .env | tail -1; }

USER="${1:-$(get ADMIN_USER)}"
USER="${USER:-admin}"
MODE="${2:-delete}"
case "$MODE" in delete|generate) ;; *) echo "Режим: delete или generate" >&2; exit 1 ;; esac

if ! docker compose ps --status running --services 2>/dev/null | grep -qx authelia; then
  echo "Authelia не запущен. Подними: docker compose up -d authelia" >&2
  exit 1
fi

printf 'Пользователь %s, режим %s. Продолжить? [y/N] ' "$USER" "$MODE"
read -r answer || true
case "$answer" in y|Y|yes|YES|да|Да) ;; *) echo "Отменено."; exit 0 ;; esac

echo "== Authelia CLI =="
if [ "$MODE" = delete ]; then
  if ! docker compose exec -T authelia authelia storage user totp delete "$USER" \
       --config /config/configuration.yml; then
    echo "CLI Authelia не сработал — см. вывод выше." >&2
    exit 1
  fi
else
  if ! docker compose exec -T authelia authelia storage user totp generate "$USER" --force \
       --config /config/configuration.yml; then
    echo "CLI Authelia не сработал — см. вывод выше." >&2
    exit 1
  fi
fi
docker compose restart authelia >/dev/null

echo
echo "Готово."
if [ "$MODE" = delete ]; then
  echo "Войди паролем — Authelia предложит привязать новый TOTP."
  echo "Добавь его в desktop-приложение (1Password/Bitwarden/KeePassXC), а не только в телефон."
else
  echo "Добавь otpauth:// из вывода выше в desktop TOTP-приложение и входи по коду."
fi
echo
echo "Если CLI не сработал, временно:"
echo "  TWO_FACTOR=0 в .env -> ./scripts/migrate.sh"
echo "  docker compose up -d --force-recreate --no-deps authelia caddy auth-proxy"
echo "  войди паролем, затем верни TWO_FACTOR=1 и привяжи новый TOTP."

bash "$(dirname "$0")/fix-perms.sh" >/dev/null 2>&1 || true
