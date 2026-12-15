#!/usr/bin/env bash
. "$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)/lib/platform.sh"
# Диагностика сертификата портала: серверная цепочка, CA в системе/NSS,
# отпечатки и вердикт. Ничего не меняет.
#   ./scripts/check-cert.sh [--domain DOMAIN] [--ca CA.pem] [--ip IP]
# На клиенте (Chromium на другой машине) передай --ca caddy-root.crt.
set -uo pipefail
cd "$(dirname "$0")/.." 2>/dev/null || true

DOMAIN=""; CA_FILE=""; IP=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --domain) DOMAIN="${2:?--domain требует значение}"; shift 2 ;;
    --ca)     CA_FILE="${2:?--ca требует путь}"; shift 2 ;;
    --ip)     IP="${2:?--ip требует значение}"; shift 2 ;;
    -h|--help)
      cat <<'HELP'
./scripts/check-cert.sh [--domain DOMAIN] [--ca CA.pem] [--ip IP]
  --domain  домен портала (по умолчанию из .env)
  --ca      локальный CA (для клиента без docker)
  --ip      IP сервера, если домен не резолвится
HELP
      exit 0 ;;
    *) DOMAIN="$1"; shift ;;
  esac
done

if [ "$(id -u)" -ne 0 ] && [ -f .env ] && [ ! -r .env ] && command -v sudo >/dev/null 2>&1; then
  exec sudo -E bash "$0" "$@"
fi

get() { sed -n "s/^$1=//p" .env 2>/dev/null | tail -1; }
if [ "$(get LOCAL_HTTP)" = 1 ]; then
  echo "Локальный HTTP-режим: сертификат не используется (только 127.0.0.1)."
  exit 0
fi
HOST="${DOMAIN:-$(get APP_HOST)}"
[ -n "$HOST" ] || HOST="$(get DOMAIN)"
[ -n "$HOST" ] || HOST="agentport.localhost"

resolve_user() {
  local c
  for c in "${SUDO_USER:-}" "$(logname 2>/dev/null || true)" \
           "$(agentport_stat_owner . 2>/dev/null || true)" "$(id -un 2>/dev/null || true)"; do
    if [ -n "$c" ] && [ "$c" != "root" ]; then printf '%s' "$c"; return; fi
  done
}
TARGET_USER="$(resolve_user)"
TARGET_HOME=""
[ -n "$TARGET_USER" ] && TARGET_HOME="$(agentport_uid_home "$TARGET_USER")"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
fp() { openssl x509 -in "$1" -noout -fingerprint -sha256 2>/dev/null | sed 's/.*=//'; }

FAIL=0
echo "== хост =="
if [ -z "$IP" ]; then
  IP="$(agentport_host_ip "$HOST")"
  :
fi
if [ -z "$IP" ]; then
  echo "FAIL $HOST не резолвится (укажи --ip)"
  FAIL=1
else
  echo "info $HOST -> $IP"
fi

LEAF=""
if [ -n "$IP" ]; then
  echo "== сертификат сервера =="
  if [[ "$IP" == *:* ]]; then CONNECT="[$IP]:443"; else CONNECT="$IP:443"; fi
  if openssl s_client -connect "$CONNECT" -servername "$HOST" </dev/null 2>/dev/null \
       | openssl x509 -outform PEM > "$TMP/leaf.pem" 2>/dev/null && [ -s "$TMP/leaf.pem" ]; then
    LEAF="$TMP/leaf.pem"
    echo "subject: $(openssl x509 -in "$LEAF" -noout -subject 2>/dev/null | sed 's/^subject=//')"
    echo "issuer:  $(openssl x509 -in "$LEAF" -noout -issuer 2>/dev/null | sed 's/^issuer=//')"
    echo "valid:   $(openssl x509 -in "$LEAF" -noout -dates 2>/dev/null | tr '\n' ' ')"
    san="$(openssl x509 -in "$LEAF" -noout -ext subjectAltName 2>/dev/null | tail -1 | sed 's/^[[:space:]]*//')"
    echo "SAN:     ${san:-—}"
  else
    echo "FAIL не удалось получить сертификат по $HOST ($CONNECT)"
    FAIL=1
  fi
fi

echo "== локальный CA =="
CADDY_CA=""; CA_SRC=""
if [ -n "$CA_FILE" ]; then
  CADDY_CA="$CA_FILE"; CA_SRC="--ca"
elif [ -f caddy-root.crt ]; then
  CADDY_CA="caddy-root.crt"; CA_SRC="caddy-root.crt"
elif docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt "$TMP/ca.pem" >/dev/null 2>&1 \
     && [ -s "$TMP/ca.pem" ]; then
  CADDY_CA="$TMP/ca.pem"; CA_SRC="caddy (container)"
else
  vol="$(docker volume ls -q --filter "label=com.docker.compose.project=$(basename "$PWD")" \
        --filter label=com.docker.compose.volume=caddy_data 2>/dev/null | head -1)"
  [ -n "$vol" ] || vol="$(docker volume ls -q --filter label=com.docker.compose.volume=caddy_data 2>/dev/null | head -1)"
  if [ -n "$vol" ] && docker run --rm -v "$vol":/data caddy:2.11.9 \
       cat /data/caddy/pki/authorities/local/root.crt > "$TMP/ca.pem" 2>/dev/null && [ -s "$TMP/ca.pem" ]; then
    CADDY_CA="$TMP/ca.pem"; CA_SRC="caddy_data volume"
  fi
fi
if [ -n "$CADDY_CA" ]; then
  echo "info CA: $CA_SRC"
  echo "CA SHA256: $(fp "$CADDY_CA")"
else
  echo "WARN CA Caddy не найден (нет --ca, caddy-root.crt, контейнера и тома)"
  FAIL=1
fi

echo "== CA в системе =="
SYS_CA=""
for f in /usr/local/share/ca-certificates/agentport-local-ca.crt \
         /etc/ca-certificates/trust-source/anchors/agentport-local-ca.crt \
         /etc/pki/ca-trust/source/anchors/agentport-local-ca.crt; do
  [ -f "$f" ] && { SYS_CA="$f"; break; }
done
if [ -n "$SYS_CA" ]; then
  echo "ok   файл: $SYS_CA"
  echo "     SHA256: $(fp "$SYS_CA")"
else
  echo "WARN системного CA нет"
fi

echo "== CA в NSS (Chrome/Chromium/Firefox) =="
NSS_MATCH=0
if command -v certutil >/dev/null 2>&1 && [ -n "$TARGET_HOME" ]; then
  echo "пользователь: $TARGET_USER ($TARGET_HOME)"
  for db in "$TARGET_HOME/.pki/nssdb" \
            "$TARGET_HOME"/snap/chromium/*/.pki/nssdb \
            "$TARGET_HOME"/snap/chromium/common/.pki/nssdb \
            "$TARGET_HOME"/snap/google-chrome/*/.pki/nssdb \
            "$TARGET_HOME"/.var/app/org.chromium.Chromium/.pki/nssdb \
            "$TARGET_HOME"/.var/app/com.google.Chrome/.pki/nssdb; do
    [ -f "$db/cert9.db" ] || continue
    if certutil -L -d "sql:$db" -n "agentport local CA" -a > "$TMP/nss.pem" 2>/dev/null && [ -s "$TMP/nss.pem" ]; then
      nfp="$(fp "$TMP/nss.pem")"
      flags="$(certutil -L -d "sql:$db" 2>/dev/null | awk 'index($0,"agentport local CA")==1 {print $NF; exit}')"
      echo "ok   $db"
      echo "     SHA256: $nfp  trust: ${flags:-?}"
      case "$flags" in
        *C*) ;;
        *) echo "WARN CA есть, но без флага C (не доверен для SSL)"; FAIL=1 ;;
      esac
      [ -n "$CADDY_CA" ] && [ "$nfp" = "$(fp "$CADDY_CA")" ] && NSS_MATCH=1
    else
      echo "FAIL CA нет в $db"
    fi
  done
  for db in "$TARGET_HOME"/.mozilla/firefox/*/cert9.db \
            "$TARGET_HOME"/snap/firefox/common/.mozilla/firefox/*/cert9.db \
            "$TARGET_HOME"/.var/app/org.mozilla.firefox/.mozilla/firefox/*/cert9.db; do
    [ -f "$db" ] || continue
    dir="$(dirname "$db")"
    if certutil -L -d "sql:$dir" -n "agentport local CA" -a > "$TMP/nss.pem" 2>/dev/null && [ -s "$TMP/nss.pem" ]; then
      echo "ok   Firefox $dir (SHA256 $(fp "$TMP/nss.pem"))"
    else
      echo "FAIL CA нет в Firefox $dir"
    fi
  done
else
  echo "WARN certutil нет или пользователь не определён"
fi

echo "== Chromium =="
CHROME_BIN="$(command -v chromium 2>/dev/null || command -v chromium-browser 2>/dev/null || command -v google-chrome 2>/dev/null || command -v google-chrome-stable 2>/dev/null || true)"
if [ -n "$CHROME_BIN" ]; then
  echo "info binary: $CHROME_BIN"
  case "$CHROME_BIN" in
    /snap/*) echo "info snap — ожидаемая NSS: $TARGET_HOME/snap/chromium/current/.pki/nssdb" ;;
    *)       echo "info deb/local — ожидаемая NSS: $TARGET_HOME/.pki/nssdb" ;;
  esac
  pgrep -a chromium 2>/dev/null | head -3 || true
else
  echo "WARN chromium не найден в PATH"
fi
if command -v flatpak >/dev/null 2>&1 && flatpak list --app --columns=application 2>/dev/null | grep -qi chromium; then
  echo "info flatpak Chromium — NSS: $TARGET_HOME/.var/app/org.chromium.Chromium/.pki/nssdb"
fi
if [ -d "$TARGET_HOME/snap/chromium" ] && [ ! -f "$TARGET_HOME/snap/chromium/current/.pki/nssdb/cert9.db" ]; then
  echo "WARN Chromium snap установлен, но NSS-базы ещё нет — запусти ./scripts/trust-ca-client.sh (создаст её)."
  FAIL=1
fi

echo "== проверка цепочки =="
if [ -n "$LEAF" ] && [ -n "$CADDY_CA" ]; then
  RESOLVE="$HOST:443:$IP"
  [[ "$IP" == *:* ]] && RESOLVE="$HOST:443:[$IP]"
  code="$(curl -sS --resolve "$RESOLVE" --cacert "$CADDY_CA" -o /dev/null \
          -w '%{http_code}' "https://$HOST/" 2>"$TMP/curlerr" || true)"
  case "$code" in
    2*|3*) echo "ok   HTTPS с этим CA: HTTP $code" ;;
    *)     echo "FAIL HTTPS с этим CA: ${code:-нет кода}"; sed 's/^/     /' "$TMP/curlerr"; FAIL=1 ;;
  esac
fi

echo "== вердикт =="
if [ -z "$CADDY_CA" ]; then
  echo "Локальный CA не найден на этой машине."
  echo "Если Chromium здесь — скопируй caddy-root.crt и запусти с --ca;"
  echo "если Chromium на другой машине — установи CA там (см. README)."
elif [ "$NSS_MATCH" = 1 ]; then
  echo "ok   В NSS этой машины CA совпадает с Caddy."
  echo "     Если Chromium всё ещё ругается — полностью закрой его;"
  echo "     проверь, что смотришь с этой машины (а не с другой)."
else
  echo "CA на этой машине не найден в NSS или отличается от Caddy."
  FAIL=1
  echo "Установи его здесь:"
  echo "  certutil -A -d sql:\$HOME/.pki/nssdb -n 'agentport local CA' -t 'C,,' -i ${CADDY_CA}"
  echo "  # Ubuntu Chromium — snap:"
  echo "  install -d -m 700 \$HOME/snap/chromium/current/.pki/nssdb"
  echo "  certutil -A -d sql:\$HOME/snap/chromium/current/.pki/nssdb -n 'agentport local CA' -t 'C,,' -i ${CADDY_CA}"
  echo "  sudo cp ${CADDY_CA} /usr/local/share/ca-certificates/agentport-local-ca.crt && sudo update-ca-certificates"
fi
exit "$FAIL"
