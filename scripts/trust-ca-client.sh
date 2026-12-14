#!/usr/bin/env bash
. "$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)/lib/platform.sh"
# Ставит локальный CA agentport на ЭТОЙ машине (Chromium/Firefox), без Docker.
# Использование:
#   ./trust-ca-client.sh caddy-root.crt [domain] [--ip SERVER_IP]
# Без --ip /etc/hosts не трогается (нужен DNS).
set -uo pipefail

CA=""; DOMAIN=""; IP=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --ip) IP="${2:?--ip требует значение}"; shift 2 ;;
    --domain) DOMAIN="${2:?--domain требует значение}"; shift 2 ;;
    -h|--help)
      cat <<'HELP'
./trust-ca-client.sh CA.pem [domain] [--ip SERVER_IP]
  CA.pem    локальный CA, скопированный с сервера (caddy-root.crt)
  domain    домен портала (по умолчанию agentport.localhost)
  --ip      IP сервера: добавить domain и поддомены в /etc/hosts
HELP
      exit 0 ;;
    *) if [ -z "$CA" ]; then CA="$1"; elif [ -z "$DOMAIN" ]; then DOMAIN="$1"; else
         echo "Лишний аргумент: $1" >&2; exit 1; fi; shift ;;
  esac
done

[ -n "$CA" ] && [ -f "$CA" ] || {
  echo "Укажи CA: ./trust-ca-client.sh caddy-root.crt [domain] [--ip SERVER_IP]" >&2
  exit 1
}
[ -n "$DOMAIN" ] || DOMAIN="agentport.localhost"
CA="$(agentport_realpath "$CA")"

SUDO=""
[ "$(id -u)" -ne 0 ] && SUDO="sudo"
if [ "$(id -u)" -eq 0 ]; then
  TARGET_USER="${SUDO_USER:-}"
else
  TARGET_USER="$(id -un)"
fi
TARGET_HOME=""
[ -n "$TARGET_USER" ] && TARGET_HOME="$(agentport_uid_home "$TARGET_USER")"
[ -n "$TARGET_HOME" ] || TARGET_HOME="$HOME"

echo "CA: $CA"
echo "домен: $DOMAIN"
echo "пользователь браузера: ${TARGET_USER:-root} ($TARGET_HOME)"

if ! command -v certutil >/dev/null 2>&1; then
  echo "Устанавливаю libnss3-tools..."
  if command -v apt-get >/dev/null 2>&1; then
    $SUDO apt-get update -qq >/dev/null 2>&1 || true
    $SUDO apt-get install -y -qq libnss3-tools >/dev/null 2>&1 || true
  fi
fi
if ! command -v certutil >/dev/null 2>&1; then
  echo "Нет certutil. Установи: sudo apt install libnss3-tools" >&2
  exit 1
fi

add_nss() {
  local db="$1"
  install -d -m 700 "$db" 2>/dev/null || true
  [ -f "$db/cert9.db" ] || certutil -N --empty-password -d "sql:$db" >/dev/null 2>&1 || true
  certutil -D -d "sql:$db" -n "agentport local CA" >/dev/null 2>&1 || true
  certutil -A -d "sql:$db" -n "agentport local CA" -t "C,," -i "$CA" >/dev/null 2>&1 || true
  certutil -M -d "sql:$db" -n "agentport local CA" -t "C,," >/dev/null 2>&1 || true
  certutil -L -d "sql:$db" -n "agentport local CA" >/dev/null 2>&1
}

for db in "$TARGET_HOME/.pki/nssdb" \
          "$TARGET_HOME"/snap/chromium/*/.pki/nssdb \
          "$TARGET_HOME"/snap/chromium/common/.pki/nssdb \
          "$TARGET_HOME"/snap/google-chrome/*/.pki/nssdb \
          "$TARGET_HOME"/.var/app/org.chromium.Chromium/.pki/nssdb \
          "$TARGET_HOME"/.var/app/com.google.Chrome/.pki/nssdb; do
  case "$db" in *"*"*) continue ;; esac
  if [ "$db" != "$TARGET_HOME/.pki/nssdb" ]; then
    case "$db" in
      "$TARGET_HOME"/snap/chromium/*|"$TARGET_HOME"/snap/chromium/common/*|"$TARGET_HOME"/snap/google-chrome/*)
        if [ ! -d "$TARGET_HOME/snap/chromium" ] && [ ! -d "$TARGET_HOME/snap/google-chrome" ]; then
          continue
        fi ;;
      "$TARGET_HOME"/.var/app/*)
        if [ ! -d "$TARGET_HOME/.var/app/org.chromium.Chromium" ] && [ ! -d "$TARGET_HOME/.var/app/com.google.Chrome" ]; then
          continue
        fi ;;
      *)
        [ -d "$(dirname "$db")" ] || continue ;;
    esac
  fi
  if add_nss "$db"; then echo "ok   NSS: $db"; else echo "WARN не удалось: $db"; fi
done
for db in "$TARGET_HOME"/.mozilla/firefox/*/cert9.db \
          "$TARGET_HOME"/snap/firefox/common/.mozilla/firefox/*/cert9.db \
          "$TARGET_HOME"/.var/app/org.mozilla.firefox/.mozilla/firefox/*/cert9.db; do
  [ -f "$db" ] || continue
  dir="$(dirname "$db")"
  certutil -D -d "sql:$dir" -n "agentport local CA" >/dev/null 2>&1 || true
  certutil -A -d "sql:$dir" -n "agentport local CA" -t "C,," -i "$CA" >/dev/null 2>&1 || true
  echo "ok   Firefox: $dir"
done

echo "Системное хранилище..."
$SUDO install -m 644 "$CA" /usr/local/share/ca-certificates/agentport-local-ca.crt 2>/dev/null || true
if command -v update-ca-certificates >/dev/null 2>&1; then
  $SUDO update-ca-certificates >/dev/null 2>&1 || true
elif command -v update-ca-trust >/dev/null 2>&1; then
  $SUDO update-ca-trust >/dev/null 2>&1 || true
fi

if [ -n "$IP" ]; then
  HOSTS="$DOMAIN cli.$DOMAIN gui.$DOMAIN dsh.$DOMAIN files.$DOMAIN hermes.$DOMAIN code.$DOMAIN auth.$DOMAIN"
  echo "Добавляю $HOSTS -> $IP в /etc/hosts"
  tmp="$(mktemp)"
  sed '/^# agentport client begin$/,/^# agentport client end$/d' /etc/hosts > "$tmp"
  {
    cat "$tmp"
    echo "# agentport client begin"
    echo "$IP $HOSTS"
    echo "# agentport client end"
  } > "$tmp.new"
  $SUDO cp "$tmp.new" /etc/hosts
  $SUDO chmod 644 /etc/hosts
  rm -f "$tmp" "$tmp.new"
else
  echo "info /etc/hosts не меняю (--ip не задан); DNS должен указывать на сервер."
fi

echo
echo "Готово. Полностью закрой Chromium (pkill -f chromium) и открой https://$DOMAIN"
echo "Проверка: certutil -L -d sql:\$HOME/snap/chromium/current/.pki/nssdb | grep -i agentport"
