#!/usr/bin/env bash
# Проверяет локальный TLS: hosts, системный CA, NSS (Chrome) и HTTPS без -k.
# Использование: ./scripts/check-tls.sh [domain]
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1

DOMAIN="${1:-agentport.localhost}"
FAIL=0

echo "== /etc/hosts =="
for h in "$DOMAIN" "auth.$DOMAIN" "gui.$DOMAIN" "cli.$DOMAIN"; do
  ip="$(getent hosts "$h" 2>/dev/null | awk '{print $1}' | head -1)"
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
        --resolve "$h:443:127.0.0.1" "https://$h/" 2>/dev/null || echo 000)"
  case "$code" in
    000) echo "FAIL $h: TLS не доверен или сервис не отвечает"; FAIL=1 ;;
    *)   echo "ok   $h: HTTP $code" ;;
  esac
done

echo "== NSS (Chrome/Chromium) =="
if command -v certutil >/dev/null 2>&1; then
  if certutil -L -d "sql:$HOME/.pki/nssdb" -n "agentport local CA" >/dev/null 2>&1; then
    echo "ok   CA есть в ~/.pki/nssdb"
  else
    echo "FAIL CA нет в ~/.pki/nssdb — Chrome не поверит"
    FAIL=1
  fi
else
  echo "FAIL certutil не установлен (libnss3-tools / nss)"
  FAIL=1
fi

if [ "$FAIL" -eq 0 ]; then
  echo "ИТОГ: OK (перезапусти браузер, если он был открыт)"
  exit 0
fi
echo "ИТОГ: есть проблемы — см. FAIL выше"
exit 1
