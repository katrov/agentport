#!/usr/bin/env bash
# Локальный CA Caddy: NSS (Chrome/Firefox) ставится от пользователя,
# системное хранилище и /etc/hosts — через sudo (только они требуют root).
set -euo pipefail
cd "$(dirname "$0")/.." || exit 1

CA_IN=""
SYSTEM_ONLY=0
while [ "$#" -gt 0 ]; do
  case "$1" in
    --ca) CA_IN="${2:?--ca требует путь}"; shift 2 ;;
    --system) SYSTEM_ONLY=1; shift ;;
    *) break ;;
  esac
done
DOMAIN="${1:-agentport.localhost}"
HOSTS="$DOMAIN cli.$DOMAIN gui.$DOMAIN dsh.$DOMAIN files.$DOMAIN hermes.$DOMAIN code.$DOMAIN auth.$DOMAIN"

copy_ca() {
  local dest="$1"
  if ! docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt "$dest" >/dev/null 2>&1; then
    echo "Не удалось скопировать CA из контейнера caddy." >&2
    echo "Проверь: docker compose ps caddy; grep CADDY_GLOBAL .env (нужно local_certs)" >&2
    echo "Ожидаемый файл: /data/caddy/pki/authorities/local/root.crt" >&2
    return 1
  fi
}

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

install_certutil() {
  command -v certutil >/dev/null 2>&1 && return 0
  if [ "$(id -u)" -eq 0 ]; then
    if [ -f /etc/arch-release ]; then
      pacman -S --noconfirm --needed nss >/dev/null 2>&1 || true
    elif [ -f /etc/debian_version ]; then
      apt-get update -qq >/dev/null 2>&1 || true
      apt-get install -y -qq libnss3-tools >/dev/null 2>&1 || true
    elif [ -f /etc/redhat-release ]; then
      dnf install -y -q nss-tools >/dev/null 2>&1 || true
    fi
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

nss_for_user() {
  local user="$1" home="$2"
  if [ -z "$home" ]; then
    echo "Не найден home для $user" >&2
    return 1
  fi
  local nssdb="$home/.pki/nssdb"
  if [ -e "$nssdb" ] && [ ! -w "$nssdb" ]; then
    echo "NSS-база $nssdb недоступна на запись (владелец root?)." >&2
    echo "Исправь один раз: sudo chown -R $user: $nssdb" >&2
    return 1
  fi
  install -d -m 700 "$home/.pki" "$nssdb" 2>/dev/null || true
  if ! add_to_nssdb "$nssdb"; then
    echo "Не удалось записать CA в $nssdb (закрой браузер и повтори)." >&2
    return 1
  fi
  for db in "$home"/snap/chromium/*/.pki/nssdb "$home"/snap/chromium/common/.pki/nssdb; do
    [ -d "$(dirname "$db")" ] || continue
    add_to_nssdb "$db" || true
  done
  for db in "$home"/.mozilla/firefox/*/cert9.db "$home"/snap/firefox/common/.mozilla/firefox/*/cert9.db; do
    [ -e "$db" ] || continue
    local dir
    dir="$(dirname "$db")"
    certutil -D -d "sql:$dir" -n "agentport local CA" >/dev/null 2>&1 || true
    certutil -A -d "sql:$dir" -n "agentport local CA" -t "C,," -i "$CA" >/dev/null 2>&1 || true
  done
  return 0
}

system_install() {
  local tmp_hosts
  tmp_hosts="$(mktemp)"
  sed '/^# agentport local begin$/,/^# agentport local end$/d' /etc/hosts > "$tmp_hosts"
  {
    cat "$tmp_hosts"
    echo "# agentport local begin"
    echo "127.0.0.1 $HOSTS"
    echo "# agentport local end"
  } > /etc/hosts
  rm -f "$tmp_hosts"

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
}

SYSTEM_OK=0
NSS_OK=0

# --- не root: сначала NSS от пользователя (без sudo), потом система через sudo ---
if [ "$(id -u)" -ne 0 ]; then
  if [ "$SYSTEM_ONLY" = 1 ]; then
    echo "--system требует root" >&2
    exit 1
  fi
  if [ -z "$CA_IN" ]; then
    CA_IN="$(mktemp)"
    copy_ca "$CA_IN"
  fi
  CA="$CA_IN"
  trap 'rm -f "$CA"' EXIT

  if ! install_certutil; then
    echo "certutil не найден. Установи: sudo apt install libnss3-tools (Ubuntu/Debian) или sudo pacman -S nss (Arch)" >&2
    exit 1
  fi
  echo "Пользователь для NSS: $(id -un) ($HOME)"
  if ! nss_for_user "$(id -un)" "$HOME"; then
    exit 1
  fi
  echo "CA добавлен в NSS/Chrome и Firefox."

  if [ "${AGENTPORT_NO_SUDO:-0}" = 1 ]; then
    echo "AGENTPORT_NO_SUDO=1: системный CA и /etc/hosts пропущены (браузеру достаточно NSS)."
  elif command -v sudo >/dev/null 2>&1; then
    echo "Системный CA и /etc/hosts — через sudo (для Chrome не обязательно)..."
    if ! sudo -E bash "$0" --ca "$CA" --system "$DOMAIN"; then
      echo "WARN: системная часть не установлена; браузеру достаточно NSS." >&2
    fi
  else
    echo "sudo нет: системный CA и /etc/hosts не установлены (браузеру достаточно NSS)."
  fi
  exit 0
fi

# --- root ---
if [ -z "$CA_IN" ]; then
  CA_IN="$(mktemp)"
  copy_ca "$CA_IN"
fi
CA="$CA_IN"
trap 'rm -f "$CA"' EXIT

if [ -f .env ] && ! grep -q '^CADDY_GLOBAL=local_certs' .env; then
  echo "В .env нет CADDY_GLOBAL=local_certs — локальный CA Caddy может быть не включён." >&2
fi

system_install

if [ "$SYSTEM_ONLY" = 0 ]; then
  TARGET_USER="$(resolve_user)"
  TARGET_HOME=""
  if [ -n "$TARGET_USER" ]; then
    TARGET_HOME="$(getent passwd "$TARGET_USER" | cut -d: -f6)"
  fi
  if [ -n "$TARGET_HOME" ] && install_certutil; then
    echo "Пользователь для NSS: $TARGET_USER ($TARGET_HOME)"
    if nss_for_user "$TARGET_USER" "$TARGET_HOME"; then
      NSS_OK=1
      # root мог создать базу — возвращаем её пользователю
      chown -R "$TARGET_USER": "$TARGET_HOME/.pki" 2>/dev/null || true
    fi
  fi
fi

if [ "$SYSTEM_ONLY" = 1 ]; then
  [ "$SYSTEM_OK" = 1 ] && exit 0
  echo "Системный CA не установлен." >&2
  exit 1
fi

if [ "$SYSTEM_OK" = 1 ] && [ "$NSS_OK" = 1 ]; then
  echo "Локальный CA установлен (system + NSS), /etc/hosts обновлён. Перезапусти браузер."
  exit 0
fi
echo "CA установлен частично: system=$SYSTEM_OK nss=$NSS_OK" >&2
echo "Закрой Chrome/Firefox и повтори: ./scripts/trust-local-ca.sh $DOMAIN" >&2
exit 1
