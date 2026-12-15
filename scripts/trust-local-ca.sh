#!/usr/bin/env bash
# Локальный CA Caddy: NSS (Chrome/Firefox) ставится от пользователя,
# системное хранилище и /etc/hosts — через sudo (только они требуют root).
set -euo pipefail
cd "$(dirname "$0")/.." || exit 1
. "$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)/lib/platform.sh"
if [ "$(id -u)" -ne 0 ] && [ -f .env ] && [ ! -r .env ] && command -v sudo >/dev/null 2>&1; then
  exec sudo -E bash "$0" "$@"
fi
if [ -f .env ] && grep -q '^LOCAL_HTTP=1' .env; then
  echo "Локальный HTTP-режим: сертификат и CA не используются (только 127.0.0.1)."
  exit 0
fi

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

copy_ca_from_volume() {
  local dest="$1" vol
  vol="$(docker volume ls -q \
        --filter "label=com.docker.compose.project=$(basename "$PWD")" \
        --filter label=com.docker.compose.volume=caddy_data 2>/dev/null | head -1)"
  [ -n "$vol" ] || vol="$(docker volume ls -q \
        --filter label=com.docker.compose.volume=caddy_data 2>/dev/null | head -1)"
  [ -n "$vol" ] || return 1
  docker run --rm -v "$vol":/data caddy:2.11.9 \
    cat /data/caddy/pki/authorities/local/root.crt > "$dest" 2>/dev/null || return 1
  [ -s "$dest" ]
}

# macOS/Windows: системное хранилище, NSS и hosts через адаптеры.
if [ "$(agentport_os)" != linux ] && [ "$(agentport_os)" != wsl ]; then
  if [ -z "$CA_IN" ]; then
    CA_IN="$(mktemp)"
    copy_ca "$CA_IN"
  fi
  CA="$CA_IN"
  trap 'rm -f "$CA"' EXIT
  agentport_trust_ca "$CA" || { echo "Не удалось добавить CA в системное хранилище." >&2; exit 1; }
  agentport_nss_trust "$CA" || true
  agentport_hosts_add "$DOMAIN" || echo "WARN: hosts не обновлён." >&2
  echo "CA установлен ($(agentport_os)). Перезапусти браузер."
  if [ "$(agentport_os)" != windows ]; then
  bash "$(dirname "$0")/fix-perms.sh" >/dev/null 2>&1 || true
fi
  exit 0
fi

copy_ca() {
  local dest="$1"
  if docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt "$dest" >/dev/null 2>&1 \
     && [ -s "$dest" ]; then
    cp "$dest" caddy-root.crt 2>/dev/null || true
    return 0
  fi
  if [ -f caddy-root.crt ] && [ -s caddy-root.crt ]; then
    echo "Контейнер caddy недоступен — использую сохранённый caddy-root.crt" >&2
    cp caddy-root.crt "$dest"
    return 0
  fi
  if copy_ca_from_volume "$dest"; then
    echo "Контейнер caddy недоступен — CA прочитан из тома caddy_data" >&2
    cp "$dest" caddy-root.crt 2>/dev/null || true
    return 0
  fi
  echo "Не удалось скопировать CA из контейнера caddy." >&2
  echo "Проверь:" >&2
  echo "  docker compose ps caddy" >&2
  echo "  docker volume ls | grep caddy_data" >&2
  echo "  grep CADDY_GLOBAL .env   # нужно local_certs" >&2
  echo "Если стек остановлен: docker compose up -d caddy" >&2
  echo "Ожидаемый файл: /data/caddy/pki/authorities/local/root.crt" >&2
  return 1
}

resolve_user() {
  local candidate
  for candidate in "${SUDO_USER:-}" "$(logname 2>/dev/null || true)" \
                   "$(agentport_stat_owner . 2>/dev/null || true)" \
                   "$(id -un 2>/dev/null || true)"; do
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
  elif command -v sudo >/dev/null 2>&1; then
    if [ -f /etc/debian_version ]; then
      sudo apt-get update -qq >/dev/null 2>&1 || true
      sudo apt-get install -y -qq libnss3-tools >/dev/null 2>&1 || true
    elif [ -f /etc/arch-release ]; then
      sudo pacman -S --noconfirm --needed nss >/dev/null 2>&1 || true
    elif [ -f /etc/redhat-release ]; then
      sudo dnf install -y -q nss-tools >/dev/null 2>&1 || true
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
  certutil -M -d "sql:$db" -n "agentport local CA" -t "C,," >/dev/null 2>&1 || true
  certutil -L -d "sql:$db" -n "agentport local CA" >/dev/null 2>&1
}

nss_for_user() {
  local user="$1" home="$2"
  if [ -z "$home" ]; then
    echo "Не найден home для $user" >&2
    return 1
  fi
  if pgrep -x chromium >/dev/null 2>&1 || pgrep -x chrome >/dev/null 2>&1 \
     || pgrep -f 'google-chrome' >/dev/null 2>&1; then
    echo "WARN: Chrome/Chromium запущен — закрой его полностью, иначе NSS-база может не обновиться." >&2
  fi

  local failed=0 db dir
  for db in \
    "$home/.pki/nssdb" \
    "$home"/snap/chromium/*/.pki/nssdb \
    "$home"/snap/chromium/common/.pki/nssdb \
    "$home"/snap/google-chrome/*/.pki/nssdb \
    "$home"/.var/app/org.chromium.Chromium/.pki/nssdb \
    "$home"/.var/app/com.google.Chrome/.pki/nssdb; do
    case "$db" in *"*"*) continue ;; esac
    if [ "$db" != "$home/.pki/nssdb" ]; then
      case "$db" in
        "$home"/snap/chromium/*|"$home"/snap/chromium/common/*|"$home"/snap/google-chrome/*)
          if [ ! -d "$home/snap/chromium" ] && [ ! -d "$home/snap/google-chrome" ]; then
            continue
          fi ;;
        "$home"/.var/app/*)
          if [ ! -d "$home/.var/app/org.chromium.Chromium" ] && [ ! -d "$home/.var/app/com.google.Chrome" ]; then
            continue
          fi ;;
        *)
          [ -d "$(dirname "$db")" ] || continue ;;
      esac
    fi
    if [ -e "$db" ] && [ ! -w "$db" ]; then
      echo "NSS-база $db недоступна на запись (владелец root?)." >&2
      echo "Исправь один раз: sudo chown -R $user: $db" >&2
      failed=1
      continue
    fi
    install -d -m 700 "$home/.pki" "$(dirname "$db")" "$db" 2>/dev/null || true
    if add_to_nssdb "$db"; then
      echo "ok   CA в $db"
    else
      echo "FAIL CA не записался в $db (закрой браузер и повтори)." >&2
      failed=1
    fi
  done

  for db in \
    "$home"/.mozilla/firefox/*/cert9.db \
    "$home"/snap/firefox/common/.mozilla/firefox/*/cert9.db \
    "$home"/.var/app/org.mozilla.firefox/.mozilla/firefox/*/cert9.db; do
    [ -e "$db" ] || continue
    dir="$(dirname "$db")"
    certutil -D -d "sql:$dir" -n "agentport local CA" >/dev/null 2>&1 || true
    if certutil -A -d "sql:$dir" -n "agentport local CA" -t "C,," -i "$CA" >/dev/null 2>&1 \
       && certutil -L -d "sql:$dir" -n "agentport local CA" >/dev/null 2>&1; then
      echo "ok   CA в Firefox $dir"
    else
      echo "FAIL CA не записался в Firefox $dir (закрой Firefox и повтори)." >&2
      failed=1
    fi
  done

  return "$failed"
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
  if [ "$(host_os)" = macos ]; then
    if security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain "$CA" >/dev/null 2>&1; then
      SYSTEM_OK=1
    else
      echo "Не удалось добавить CA в Keychain (нужен sudo)." >&2
    fi
  elif [ -f /etc/debian_version ]; then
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
    TARGET_HOME="$(agentport_uid_home "$TARGET_USER")"
  fi
  if [ -n "$TARGET_HOME" ] && install_certutil; then
    echo "Пользователь для NSS: $TARGET_USER ($TARGET_HOME)"
    if nss_for_user "$TARGET_USER" "$TARGET_HOME"; then
      NSS_OK=1
      # root мог создать базы — возвращаем их пользователю
      chown -R "$TARGET_USER": \
        "$TARGET_HOME/.pki" \
        "$TARGET_HOME/snap/chromium" "$TARGET_HOME/snap/google-chrome" \
        "$TARGET_HOME/snap/firefox" \
        "$TARGET_HOME/.var/app/org.chromium.Chromium" \
        "$TARGET_HOME/.var/app/com.google.Chrome" \
        "$TARGET_HOME/.var/app/org.mozilla.firefox" 2>/dev/null || true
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

if [ "$(agentport_os)" != windows ]; then
  bash "$(dirname "$0")/fix-perms.sh" >/dev/null 2>&1 || true
fi
