#!/usr/bin/env bash
. "$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)/lib/platform.sh"
# Проверяет локальный TLS: hosts, системный CA, NSS (Chrome/Firefox) и HTTPS без -k.
# Использование: ./scripts/check-tls.sh [domain]
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
if [ "$(id -u)" -ne 0 ] && [ -f .env ] && [ ! -r .env ] && command -v sudo >/dev/null 2>&1; then
  exec sudo -E bash "$0" "$@"
fi

if [ -f .env ] && grep -q '^LOCAL_HTTP=1' .env; then
  APP_PORT="$(sed -n 's/^APP_PORT=//p' .env | tail -1)"; APP_PORT="${APP_PORT:-8080}"
  echo "Локальный HTTP-режим: TLS, /etc/hosts и CA не используются."
  code="$(curl -s --resolve "localhost:$APP_PORT:127.0.0.1" -o /dev/null -w '%{http_code}' \
        --max-time 6 "http://localhost:$APP_PORT/" 2>/dev/null)"
  if [ -n "$code" ] && [ "$code" != "000" ]; then
    echo "ok   http://localhost:$APP_PORT: HTTP $code"
    exit 0
  fi
  echo "FAIL http://localhost:$APP_PORT не отвечает"
  exit 1
fi

DOMAIN="${1:-agentport.localhost}"
if [ "$#" -eq 0 ] && [ -f .env ]; then
  _d="$(sed -n 's/^DOMAIN=//p' .env | tail -1)"
  [ -n "$_d" ] && DOMAIN="$_d"
fi
FAIL=0

resolve_user() {
  local candidate
  for candidate in "${SUDO_USER:-}" "$(logname 2>/dev/null || true)" \
                   "$(agentport_stat_owner . 2>/dev/null || true)" \
                   "$(agentport_uid_home 1000 >/dev/null 2>&1; id -un 2>/dev/null || true)"; do
    if [ -n "$candidate" ] && [ "$candidate" != "root" ]; then
      printf '%s' "$candidate"
      return
    fi
  done
}

TARGET_USER="$(resolve_user)"
TARGET_HOME=""
if [ -n "$TARGET_USER" ]; then
  TARGET_HOME="$(agentport_uid_home "$TARGET_USER")"
fi

echo "== /etc/hosts =="
for h in "$DOMAIN" "auth.$DOMAIN" "gui.$DOMAIN" "cli.$DOMAIN"; do
  ip="$(agentport_host_ip "$h")"
  if [ -n "$ip" ]; then
    echo "ok   $h -> $ip"
  else
    echo "FAIL $h не резолвится"
    FAIL=1
  fi
done

echo "== CA в системе =="
if [ -f /usr/local/share/ca-certificates/agentport-local-ca.crt ] \
   || [ -f /etc/ca-certificates/trust-source/anchors/agentport-local-ca.crt ] \
   || [ -f /etc/pki/ca-trust/source/anchors/agentport-local-ca.crt ]; then
  echo "ok   файл CA установлен"
else
  echo "FAIL файл CA не найден"
  FAIL=1
fi

echo "== HTTPS без -k (системное хранилище) =="
for h in "$DOMAIN" "auth.$DOMAIN" "gui.$DOMAIN"; do
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 6 \
        --resolve "$h:443:127.0.0.1" "https://$h/" 2>/dev/null)"
  [ -n "$code" ] || code=000
  case "$code" in
    000) echo "FAIL $h: TLS не доверен или сервис не отвечает"; FAIL=1 ;;
    *)   echo "ok   $h: HTTP $code" ;;
  esac
done

echo "== NSS (Chrome/Chromium) =="
if [ -z "$TARGET_USER" ] || [ -z "$TARGET_HOME" ]; then
  echo "FAIL не удалось определить пользователя (запусти без sudo или из каталога проекта)"
  FAIL=1
elif ! command -v certutil >/dev/null 2>&1; then
  echo "FAIL certutil не установлен (libnss3-tools / nss)"
  FAIL=1
else
  echo "пользователь: $TARGET_USER ($TARGET_HOME)"
  CHECKED=0
  for db in "$TARGET_HOME/.pki/nssdb" \
            "$TARGET_HOME"/snap/chromium/*/.pki/nssdb \
            "$TARGET_HOME"/snap/chromium/common/.pki/nssdb \
            "$TARGET_HOME"/snap/google-chrome/*/.pki/nssdb \
            "$TARGET_HOME"/.var/app/org.chromium.Chromium/.pki/nssdb \
            "$TARGET_HOME"/.var/app/com.google.Chrome/.pki/nssdb; do
    [ -f "$db/cert9.db" ] || continue
    CHECKED=1
    if certutil -L -d "sql:$db" -n "agentport local CA" >/dev/null 2>&1; then
      echo "ok   CA есть в $db"
    else
      echo "FAIL CA нет в $db"
      FAIL=1
    fi
  done
  if [ "$CHECKED" -eq 0 ]; then
    echo "FAIL NSS-база Chrome не найдена — запусти Chrome один раз и повтори"
    FAIL=1
  fi
  for db in "$TARGET_HOME"/.mozilla/firefox/*/cert9.db \
            "$TARGET_HOME"/snap/firefox/common/.mozilla/firefox/*/cert9.db \
            "$TARGET_HOME"/.var/app/org.mozilla.firefox/.mozilla/firefox/*/cert9.db; do
    [ -f "$db" ] || continue
    dir="$(dirname "$db")"
    if certutil -L -d "sql:$dir" -n "agentport local CA" >/dev/null 2>&1; then
      echo "ok   CA есть в Firefox $dir"
    else
      echo "FAIL CA нет в Firefox $dir"
      FAIL=1
    fi
  done
fi

echo "== CA совпадает с Caddy =="
SKIP=0
CADDY_CA="$(mktemp)"
CA_SRC=""
if docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt "$CADDY_CA" >/dev/null 2>&1; then
  CA_SRC="$CADDY_CA"
elif [ -f caddy-root.crt ]; then
  CA_SRC="caddy-root.crt"
  echo "info контейнер caddy недоступен — использую сохранённый caddy-root.crt"
else
  echo "WARN контейнер caddy недоступен и caddy-root.crt нет — отпечаток CA не сверен"
  SKIP=1
fi
if [ -n "$CA_SRC" ]; then
  want="$(openssl x509 -in "$CA_SRC" -noout -fingerprint -sha256 2>/dev/null | sed 's/.*=//')"
  have=""
  if command -v certutil >/dev/null 2>&1 && [ -n "$TARGET_HOME" ]; then
    for db in "$TARGET_HOME/.pki/nssdb" "$TARGET_HOME"/snap/chromium/*/.pki/nssdb \
              "$TARGET_HOME"/snap/chromium/common/.pki/nssdb \
              "$TARGET_HOME"/.var/app/org.chromium.Chromium/.pki/nssdb \
              "$TARGET_HOME"/.var/app/com.google.Chrome/.pki/nssdb; do
      if certutil -L -d "sql:$db" -n "agentport local CA" >/dev/null 2>&1; then
        have="$(certutil -L -d "sql:$db" -n "agentport local CA" -a 2>/dev/null \
          | openssl x509 -noout -fingerprint -sha256 2>/dev/null | sed 's/.*=//')"
        [ -n "$have" ] && break
      fi
    done
  fi
  if [ -n "$want" ] && [ "$want" = "$have" ]; then
    echo "ok   CA в NSS совпадает с Caddy"
  elif [ -n "$want" ] && [ -n "$have" ]; then
    echo "FAIL CA в NSS не совпадает с Caddy — перезапусти: ./scripts/trust-local-ca.sh $DOMAIN"
    FAIL=1
  elif [ -n "$want" ]; then
    echo "WARN CA Caddy есть, но в NSS его не нашли — запусти: ./scripts/trust-local-ca.sh $DOMAIN"
    SKIP=1
  fi
  [ "$CA_SRC" = "caddy-root.crt" ] || rm -f "$CADDY_CA"
fi

if [ "$FAIL" -eq 0 ]; then
  if [ "$SKIP" = 1 ]; then
    echo "ИТОГ: OK, но отпечаток Caddy не сверен (caddy недоступен)."
  else
    echo "ИТОГ: OK (перезапусти браузер, если он был открыт)"
  fi
  exit 0
fi
echo "ИТОГ: есть проблемы — см. FAIL выше"
exit 1
