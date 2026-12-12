#!/usr/bin/env bash
# Устанавливает корневой CA Caddy в системное хранилище Linux и NSS
# (Chrome/Chromium и Firefox), добавляет локальные имена в /etc/hosts.
# Возвращает 0 только если CA реально попал и в систему, и в NSS.
set -euo pipefail
cd "$(dirname "$0")/.."

CA_IN=""
if [ "${1:-}" = "--ca" ]; then
  CA_IN="${2:?--ca требует путь}"
  shift 2
fi
DOMAIN="${1:-agentport.localhost}"
HOSTS="$DOMAIN cli.$DOMAIN gui.$DOMAIN dsh.$DOMAIN files.$DOMAIN hermes.$DOMAIN code.$DOMAIN auth.$DOMAIN"

if [ -f .env ] && ! grep -q '^CADDY_GLOBAL=local_certs' .env; then
  echo "В .env нет CADDY_GLOBAL=local_certs — локальный CA Caddy может быть не включён." >&2
fi

copy_ca() {
  local dest="$1"
  if ! docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt "$dest" >/dev/null 2>&1; then
    echo "Не удалось скопировать CA из контейнера caddy." >&2
    echo "Проверь: docker compose ps caddy; grep CADDY_GLOBAL .env (нужно local_certs)" >&2
    echo "Ожидаемый файл: /data/caddy/pki/authorities/local/root.crt" >&2
    return 1
  fi
}

if [ "$(id -u)" -ne 0 ]; then
  command -v sudo >/dev/null 2>&1 || { echo "Нужен sudo" >&2; exit 1; }
  if [ -z "$CA_IN" ]; then
    CA_IN="$(mktemp)"
    copy_ca "$CA_IN"
  fi
  exec sudo -E bash "$0" --ca "$CA_IN" "$DOMAIN"
fi

resolve_user() {
  local candidate
  for candidate in "${SUDO_USER:-}" "$(logname 2>/dev/null || true)" \
                   "$(stat -c %U . 2>/dev/null || true)" \
                   "$(getent passwd 1000 | cut -d: -f1)"; do
    if [ -n "$candidate" ] && [ "$candidate" != "root" ]; then
      printf '%s' "$candidate"
      return
    fi
  done
}
TARGET_USER="$(resolve_user)"
TARGET_HOME=""
if [ -n "$TARGET_USER" ]; then
  TARGET_HOME="$(getent passwd "$TARGET_USER" | cut -d: -f6)"
fi
if [ -n "$TARGET_USER" ] && [ -n "$TARGET_HOME" ]; then
  echo "Пользователь для NSS: $TARGET_USER ($TARGET_HOME)"
fi

if [ -z "$CA_IN" ]; then
  CA_IN="$(mktemp)"
  copy_ca "$CA_IN"
fi
CA="$CA_IN"
trap 'rm -f "$CA"' EXIT

if ! openssl x509 -in "$CA" -noout -subject >/dev/null 2>&1; then
  echo "CA-файл не похож на сертификат: $CA" >&2
  exit 1
fi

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
SYSTEM_OK=0
if [ -f /etc/debian_version ]; then
  install -m 644 "$CA" /usr/local/share/ca-certificates/agentport-local-ca.crt
  update-ca-certificates >/dev/null && SYSTEM_OK=1
elif [ -f /etc/arch-release ]; then
  install -m 644 "$CA" /etc/ca-certificates/trust-source/anchors/agentport-local-ca.crt
  update-ca-trust >/dev/null && SYSTEM_OK=1
elif [ -f /etc/redhat-release ]; then
  install -m 644 "$CA" /etc/pki/ca-trust/source/anchors/agentport-local-ca.crt
  update-ca-trust >/dev/null && SYSTEM_OK=1
else
  echo "Неизвестный дистрибутив: установи $CA в системное хранилище вручную" >&2
fi

# certutil нужен для Chrome/Chromium (NSS); при отсутствии пробуем поставить
install_certutil() {
  command -v certutil >/dev/null 2>&1 && return 0
  if [ -f /etc/arch-release ]; then
    pacman -S --noconfirm --needed nss >/dev/null 2>&1 || true
  elif [ -f /etc/debian_version ]; then
    apt-get update -qq >/dev/null 2>&1 || true
    apt-get install -y -qq libnss3-tools >/dev/null 2>&1 || true
  elif [ -f /etc/redhat-release ]; then
    dnf install -y -q nss-tools >/dev/null 2>&1 || true
  fi
  command -v certutil >/dev/null 2>&1
}

add_to_nssdb() {
  local db="$1"
  install -d -m 700 "$db"
  if [ ! -f "$db/cert9.db" ]; then
    certutil -N --empty-password -d "sql:$db" >/dev/null 2>&1 || true
  fi
  certutil -D -d "sql:$db" -n "agentport local CA" >/dev/null 2>&1 || true
  certutil -A -d "sql:$db" -n "agentport local CA" -t "C,," -i "$CA" >/dev/null 2>&1 || true
  certutil -L -d "sql:$db" -n "agentport local CA" >/dev/null 2>&1
}

NSS_OK=0
if [ -n "$TARGET_HOME" ]; then
  if install_certutil; then
    if add_to_nssdb "$TARGET_HOME/.pki/nssdb"; then
      NSS_OK=1
    else
      echo "Не удалось добавить CA в ~/.pki/nssdb (Chrome). Закрой браузер и повтори." >&2
    fi
    for db in "$TARGET_HOME"/snap/chromium/*/.pki/nssdb \
              "$TARGET_HOME"/snap/chromium/common/.pki/nssdb; do
      [ -d "$(dirname "$db")" ] || continue
      add_to_nssdb "$db" || true
    done
    for db in "$TARGET_HOME"/.mozilla/firefox/*/cert9.db \
              "$TARGET_HOME"/snap/firefox/common/.mozilla/firefox/*/cert9.db; do
      [ -e "$db" ] || continue
      dir="$(dirname "$db")"
      certutil -D -d "sql:$dir" -n "agentport local CA" >/dev/null 2>&1 || true
      certutil -A -d "sql:$dir" -n "agentport local CA" -t "C,," -i "$CA" >/dev/null 2>&1 || true
    done
    if ! compgen -G "$TARGET_HOME/.mozilla/firefox/*/cert9.db" >/dev/null 2>&1 \
       && ! compgen -G "$TARGET_HOME/snap/firefox/common/.mozilla/firefox/*/cert9.db" >/dev/null 2>&1; then
      echo "Firefox: профилей пока нет — если используешь Firefox, запусти его один раз, закрой и повтори этот скрипт." >&2
    fi
  else
    echo "certutil не найден (пакет nss / libnss3-tools). Chrome не будет доверять CA." >&2
  fi
else
  echo "Не удалось определить пользователя для NSS; Chrome не будет доверять CA." >&2
fi

if [ "$SYSTEM_OK" = 1 ] && [ "$NSS_OK" = 1 ]; then
  echo "Локальный CA установлен (system + NSS), /etc/hosts обновлён. Перезапусти браузер."
  exit 0
fi

echo "CA установлен частично: system=$SYSTEM_OK nss=$NSS_OK" >&2
echo "Закрой Chrome/Firefox и повтори: sudo bash scripts/trust-local-ca.sh $DOMAIN" >&2
exit 1
