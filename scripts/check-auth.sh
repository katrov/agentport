#!/usr/bin/env bash
# Диагностика страницы входа: Caddy → auth-proxy → Authelia, тема и политика 2FA.
set -uo pipefail
if [ "$(id -u)" -ne 0 ] && [ ! -r .env ] && command -v sudo >/dev/null 2>&1; then
  exec sudo -E bash "$0" "$@"
fi
cd "$(dirname "$0")/.." || exit 1
[ -f .env ] || { echo "Нет .env — запусти из каталога установки." >&2; exit 1; }
get() { sed -n "s/^$1=//p" .env | tail -1; }
DOMAIN="$(get DOMAIN)"
AUTH="$(get AUTH_HOST)"; AUTH="${AUTH:-auth.$DOMAIN}"
LOCAL_HTTP="$(get LOCAL_HTTP)"
if [ "$LOCAL_HTTP" = 1 ]; then
  APP_PORT="$(get APP_PORT)"; APP_PORT="${APP_PORT:-8080}"
  echo "LOCAL_HTTP=1: Authelia и вход не используются (только 127.0.0.1)."
  if curl -s --resolve "localhost:$APP_PORT:127.0.0.1" -o /dev/null -w 'portal HTTP %{http_code}\n' "http://localhost:$APP_PORT/" 2>/dev/null; then
    exit 0
  fi
  echo "FAIL: http://localhost:$APP_PORT не отвечает" >&2
  exit 1
fi
echo "AUTH_HOST=$AUTH  TWO_FACTOR=$(get TWO_FACTOR)"
echo "--- контейнеры ---"
docker compose ps caddy auth-proxy authelia 2>/dev/null || true
echo "--- маршрут Caddy ---"
if grep -q 'reverse_proxy auth-proxy' Caddyfile 2>/dev/null; then
  echo "OK: auth.* → auth-proxy"
else
  echo "FAIL: в Caddyfile нет reverse_proxy auth-proxy — страница будет голой"
fi
echo "--- политика Authelia ---"
grep -n -A2 'policy:' authelia/configuration.yml 2>/dev/null | head -12 || true
echo "--- HTML входа ---"
if curl -sk --resolve "$AUTH:443:127.0.0.1" -o /tmp/agentport-auth.html -w 'HTTP %{http_code}\n' "https://$AUTH/" 2>/dev/null; then
  if grep -q 'brand/custom.css' /tmp/agentport-auth.html; then
    echo "OK: тема вставлена"
  else
    echo "FAIL: в HTML нет brand/custom.css (auth-proxy не применяет тему)"
  fi
  curl -sk --resolve "$AUTH:443:127.0.0.1" -o /dev/null -w 'brand/custom.css HTTP %{http_code}\n' "https://$AUTH/brand/custom.css" 2>/dev/null || true
else
  echo "FAIL: https://$AUTH не отвечает"
fi
echo "--- auth-proxy (последние строки) ---"
docker compose logs --tail=20 auth-proxy 2>/dev/null || true
