#!/usr/bin/env bash
. "$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)/lib/platform.sh"
# Проверяет .env до запуска контейнеров.
set -euo pipefail
cd "$(dirname "$0")/.."

ENV_FILE=.env
ERRORS=0
fail() { echo "FAIL: $*" >&2; ERRORS=$((ERRORS + 1)); }
warn() { echo "WARN: $*" >&2; }

[ -f "$ENV_FILE" ] || { echo "Нет .env" >&2; exit 1; }
get() { sed -n "s/^$1=//p" "$ENV_FILE" | tail -1; }

perm="$(agentport_stat_perm "$ENV_FILE" 2>/dev/null || echo unknown)"
[ "$perm" = "600" ] || warn ".env имеет права $perm, лучше 600"

dups="$(grep -E '^[A-Z0-9_]+=' "$ENV_FILE" | cut -d= -f1 | sort | uniq -d | tr '\n' ' ')"
[ -z "$dups" ] || fail "дубли ключей: $dups"

for key in DOMAIN APP_HOST CLI_HOST GUI_HOST DSH_HOST FILES_HOST HERMES_HOST CODE_HOST AUTH_HOST HERMES_WEB_PASSWORD TWO_FACTOR HERMES SHELL_MEM SHELL_CPUS DESKTOP_MEM DESKTOP_CPUS COMPOSE_FILE; do
  [ -n "$(get "$key")" ] || fail "пустое обязательное поле $key"
done

domain="$(get DOMAIN)"
local_http="$(get LOCAL_HTTP)"; local_http="${local_http:-0}"
case "$local_http" in 0|1) ;; *) fail "LOCAL_HTTP должен быть 0 или 1";; esac
if [ "$local_http" != 1 ] && ! printf '%s' "$domain" | grep -qE '^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$'; then
  fail "некорректный DOMAIN: $domain"
fi
if [ "$local_http" = 1 ] && [ "$domain" != "localhost" ]; then
  fail "LOCAL_HTTP=1 требует DOMAIN=localhost"
fi

gui="$(get GUI)"; gui="${gui:-0}"
case "$gui" in 0|1) ;; *) fail "GUI должен быть 0 или 1";; esac
ssh_port="$(get SSH_PORT)"; ssh_port="${ssh_port:-2222}"
case "$ssh_port" in ''|*[!0-9]*) fail "SSH_PORT должен быть числом";; esac
two_factor="$(get TWO_FACTOR)"; two_factor="${two_factor:-1}"
case "$two_factor" in 0|1) ;; *) fail "TWO_FACTOR должен быть 0 или 1";; esac
hermes="$(get HERMES)"; hermes="${hermes:-0}"
case "$hermes" in 0|1) ;; *) fail "HERMES должен быть 0 или 1";; esac
for key in SHELL_MEM DESKTOP_MEM; do
  value="$(get "$key")"
  case "$value" in ''|*[!0-9mg]*) fail "$key: нужно число с m/g, например 6g";; esac
done
for key in SHELL_CPUS DESKTOP_CPUS; do
  value="$(get "$key")"
  case "$value" in ''|*[!0-9.]*) fail "$key: нужно число";; esac
done
for key in DESKTOP_WIDTH DESKTOP_HEIGHT; do
  value="$(get "$key")"
  [ -n "$value" ] || continue
  case "$value" in *[!0-9]*) fail "$key: нужна ширина/высота числом"; continue;; esac
  if [ "$value" -lt 300 ] || [ "$value" -gt 16384 ]; then
    fail "$key: допустимо 300..16384"
  fi
done
desktop_lang="$(get DESKTOP_LANG)"
case "$desktop_lang" in
  ''|ru_RU.UTF-8|en_US.UTF-8) ;;
  *) fail "DESKTOP_LANG: поддерживаются ru_RU.UTF-8 и en_US.UTF-8" ;;
esac

if [ "$local_http" = 1 ]; then
  seen=" "
  for key in APP_PORT CLI_PORT GUI_PORT DSH_PORT FILES_PORT CODE_PORT HERMES_PORT; do
    value="$(get "$key")"
    case "$value" in
      ''|*[!0-9]*) fail "$key: нужен номер порта"; continue ;;
    esac
    if [ "$value" -lt 1 ] || [ "$value" -gt 65535 ]; then fail "$key: порт вне диапазона"; fi
    case "$seen" in
      *" $value "*) fail "$key: порт $value уже используется" ;;
    esac
    seen="$seen$value "
  done
fi

compose_file="$(get COMPOSE_FILE)"
IFS=: read -r -a _compose_files <<< "$compose_file"
for _cf in "${_compose_files[@]}"; do
  [ -f "$_cf" ] || fail "COMPOSE_FILE: нет файла $_cf"
done
unset IFS

caddyfile="$(get CADDYFILE)"; caddyfile="${caddyfile:-Caddyfile}"
[ -f "$caddyfile" ] || fail "CADDYFILE: нет файла $caddyfile"

KNOWN=" DOMAIN ACME_EMAIL TZ CADDY_GLOBAL GUI APP_HOST CLI_HOST GUI_HOST DSH_HOST FILES_HOST HERMES_HOST CODE_HOST AUTH_HOST HERMES_WEB_PASSWORD TWO_FACTOR HERMES SHELL_IMAGE SHELL_TARGET POWER_IMAGE DESKTOP_IMAGE GIGACHAT_CREDENTIALS GIGACHAT_SCOPE GIGACHAT_MODEL AGENTPORT_REPO_PATH GLM_API_KEY SSH_PORT SHELL_MEM SHELL_CPUS DESKTOP_MEM DESKTOP_CPUS CODE_MEM BROWSER_MEM BROWSER_CPUS DESKTOP_WIDTH DESKTOP_HEIGHT DESKTOP_LANG EDITORS DEFAULT_EDITOR SLEEP_AT SLEEP_SERVICES LOCAL_HTTP COMPOSE_FILE CADDYFILE APP_PORT CLI_PORT GUI_PORT DSH_PORT FILES_PORT CODE_PORT HERMES_PORT DSH_PUBLIC_URL DSH_TRUSTED_HOST HERMES_PUBLIC_URL GH_HOST GLAB_HOST GIT_SSH_COMMAND HTTP_PROXY HTTPS_PROXY ALL_PROXY NO_PROXY "
while IFS= read -r line; do
  case "$line" in ''|'#'*) continue;; esac
  key="${line%%=*}"
  case "$KNOWN" in *" $key "*) ;; *) warn "неизвестный ключ $key";; esac
done < "$ENV_FILE"

[ "$ERRORS" -eq 0 ] || { echo "Найдено ошибок: $ERRORS" >&2; exit 1; }
echo "env OK"
