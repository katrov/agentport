#!/usr/bin/env bash
# Сбрасывает TOTP/сессии Authelia: удаляет db.sqlite3 (с бэкапом),
# при первом входе 2FA привязывается заново. Пароль администратора сохраняется.
set -uo pipefail
if [ "$(id -u)" -ne 0 ] && [ "${AGENTPORT_ELEVATED:-0}" != 1 ] && command -v sudo >/dev/null 2>&1; then
  exec sudo -E env AGENTPORT_ELEVATED=1 bash "$0" "$@"
fi
cd "$(dirname "$0")/.." || exit 1
[ -f .env ] || { echo "Нет .env — запусти из каталога установки." >&2; exit 1; }
[ -f authelia/db.sqlite3 ] || { echo "authelia/db.sqlite3 уже отсутствует — TOTP сброшен."; exit 0; }

backup="authelia/db.sqlite3.bak.$(date +%Y%m%d-%H%M%S)"
cp -p authelia/db.sqlite3 "$backup"
echo "Бэкап базы: $backup"
echo "Останавливаю Authelia и удаляю базу..."
docker compose stop authelia >/dev/null 2>&1 || true
rm -f authelia/db.sqlite3
docker compose up -d --force-recreate --no-deps caddy auth-proxy authelia
echo
echo "Готово. При первом входе Authelia предложит привязать 2FA заново."
echo "Старую TOTP-запись в аутентификаторе можно удалить."
echo "Вернуть старую базу: cp '$backup' authelia/db.sqlite3 && docker compose restart authelia"

bash "$(dirname "$0")/fix-perms.sh" >/dev/null 2>&1 || true
