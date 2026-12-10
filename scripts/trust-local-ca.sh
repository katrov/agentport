#!/usr/bin/env bash
# Устанавливает корневой CA Caddy в системное хранилище Linux и NSS
# (Chrome/Chromium и Firefox), добавляет локальные имена в /etc/hosts.
set -euo pipefail
cd "$(dirname "$0")/.."

CA_IN=""
if [ "${1:-}" = "--ca" ]; then
  CA_IN="${2:?--ca требует путь}"
  shift 2
fi
DOMAIN="${1:-agentport.localhost}"
HOSTS="$DOMAIN cli.$DOMAIN gui.$DOMAIN dsh.$DOMAIN files.$DOMAIN hermes.$DOMAIN code.$DOMAIN auth.$DOMAIN"

if [ "$(id -u)" -ne 0 ]; then
  if [ -z "$CA_IN" ]; then
    CA_IN="$(mktemp)"
    docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt "$CA_IN" >/dev/null
  fi
  exec sudo -E bash "$0" --ca "$CA_IN" "$DOMAIN"
fi

TARGET_USER="${SUDO_USER:-}"
if [ -z "$TARGET_USER" ] || [ "$TARGET_USER" = "root" ]; then
  TARGET_USER="$(logname 2>/dev/null || true)"
fi
TARGET_HOME=""
if [ -n "$TARGET_USER" ]; then
  TARGET_HOME="$(getent passwd "$TARGET_USER" | cut -d: -f6)"
fi

if [ -z "$CA_IN" ]; then
  CA_IN="$(mktemp)"
  docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt "$CA_IN" >/dev/null
fi
CA="$CA_IN"
trap 'rm -f "$CA"' EXIT

# /etc/hosts
TMP_HOSTS="$(mktemp)"
sed '/^# agentport local begin$/,/^# agentport local end$/d' /etc/hosts > "$TMP_HOSTS"
{
  cat "$TMP_HOSTS"
  echo "# agentport local begin"
  echo "127.0.0.1 $HOSTS"
  echo "# agentport local end"
} > /etc/hosts
rm -f "$TMP_HOSTS"

# системное хранилище
if [ -f /etc/debian_version ]; then
  install -m 644 "$CA" /usr/local/share/ca-certificates/agentport-local-ca.crt
  update-ca-certificates >/dev/null
elif [ -f /etc/arch-release ]; then
  install -m 644 "$CA" /etc/ca-certificates/trust-source/anchors/agentport-local-ca.crt
  update-ca-trust >/dev/null
elif [ -f /etc/redhat-release ]; then
  install -m 644 "$CA" /etc/pki/ca-trust/source/anchors/agentport-local-ca.crt
  update-ca-trust >/dev/null
else
  echo "Неизвестный дистрибутив: установи $CA в системное хранилище вручную" >&2
fi

# NSS для Chrome/Chromium и Firefox
if [ -n "$TARGET_HOME" ]; then
  if command -v certutil >/dev/null 2>&1; then
    NSSDB="$TARGET_HOME/.pki/nssdb"
    install -d -m 700 "$NSSDB"
    if [ ! -f "$NSSDB/cert9.db" ]; then
      certutil -N --empty-password -d "sql:$NSSDB" >/dev/null 2>&1 || true
    fi
    certutil -A -d "sql:$NSSDB" -n "agentport local CA" -t "C,," -i "$CA" >/dev/null 2>&1 || true
    for db in "$TARGET_HOME"/.mozilla/firefox/*/cert9.db; do
      [ -e "$db" ] || continue
      certutil -A -d "sql:$(dirname "$db")" -n "agentport local CA" -t "C,," -i "$CA" >/dev/null 2>&1 || true
    done
  else
    echo "certutil не найден: Chrome/Firefox могут не доверять CA" >&2
  fi
fi

echo "Локальный CA установлен, /etc/hosts обновлён. Перезапусти браузер."
