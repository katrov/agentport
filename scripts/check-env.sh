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

for key in DOMAIN APP_HOST CLI_HOST GUI_HOST DSH_HOST FILES_HOST HERMES_HOST CODE_HOST AUTH_HOST HERMES_WEB_PASSWORD TWO_FACTOR HERMES SHELL_MEM SHELL_CPUS DESKTOP_MEM DESKTOP_CPUS; do
  [ -n "$(get "$key")" ] || fail "пустое обязательное поле $key"
done

domain="$(get DOMAIN)"
if ! printf '%s' "$domain" | grep -qE '^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$'; then
  fail "некорректный DOMAIN: $domain"
fi

gui="$(get GUI)"; gui="${gui:-0}"
case "$gui" in 0|1) ;; *) fail "GUI должен быть 0 или 1";; esac
with_ides="$(get WITH_IDES)"; with_ides="${with_ides:-1}"
case "$with_ides" in 0|1) ;; *) fail "WITH_IDES должен быть 0 или 1";; esac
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

KNOWN=" DOMAIN ACME_EMAIL TZ CADDY_GLOBAL WITH_IDES GUI APP_HOST CLI_HOST GUI_HOST DSH_HOST FILES_HOST HERMES_HOST CODE_HOST AUTH_HOST HERMES_WEB_PASSWORD TWO_FACTOR HERMES SHELL_IMAGE SHELL_TARGET POWER_IMAGE DESKTOP_IMAGE GIGACHAT_CREDENTIALS GIGACHAT_SCOPE GIGACHAT_MODEL AGENTPORT_REPO_PATH GLM_API_KEY SSH_PORT SHELL_MEM SHELL_CPUS DESKTOP_MEM DESKTOP_CPUS SLEEP_AT SLEEP_SERVICES "
while IFS= read -r line; do
  case "$line" in ''|'#'*) continue;; esac
  key="${line%%=*}"
  case "$KNOWN" in *" $key "*) ;; *) warn "неизвестный ключ $key";; esac
done < "$ENV_FILE"

[ "$ERRORS" -eq 0 ] || { echo "Найдено ошибок: $ERRORS" >&2; exit 1; }
echo "env OK"
