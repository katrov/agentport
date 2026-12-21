#!/usr/bin/env bash
. "$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)/lib/platform.sh"
# Быстрый аудит секретов и прав доступа.
set -euo pipefail
cd "$(dirname "$0")/.."

ERRORS=0
fail() { echo "FAIL: $*" >&2; ERRORS=$((ERRORS + 1)); }
warn() { echo "WARN: $*" >&2; }
ok() { echo "ok: $*"; }

perm() { agentport_stat_perm "$1" 2>/dev/null || echo "?"; }

if [ -f .env ]; then
  [ "$(perm .env)" = "600" ] && ok ".env 600" || fail ".env права $(perm .env), нужно 600"
else
  warn ".env отсутствует"
fi
if [ -f .env.global ]; then
  [ "$(perm .env.global)" = "600" ] && ok ".env.global 600" || fail ".env.global права $(perm .env.global), нужно 600"
else
  warn ".env.global отсутствует"
fi
if [ -d secrets ]; then
  [ "$(perm secrets)" = "700" ] && ok "secrets 700" || fail "secrets права $(perm secrets), нужно 700"
  while IFS= read -r -d '' f; do
    [ "$(perm "$f")" = "600" ] && ok "$f 600" || fail "$f права $(perm "$f"), нужно 600"
  done < <(find secrets -maxdepth 1 -type f -print0)
else
  warn "secrets/ отсутствует"
fi

for f in authelia/configuration.yml authelia/users_database.yml; do
  if [ -f "$f" ]; then
    [ "$(perm "$f")" = "600" ] && ok "$f 600" || fail "$f права $(perm "$f"), нужно 600"
  fi
done

if [ -f ssh/authorized_keys ]; then
  [ "$(perm ssh/authorized_keys)" = "600" ] && ok "ssh/authorized_keys 600" || warn "ssh/authorized_keys права $(perm ssh/authorized_keys)"
fi

if git rev-parse --git-dir >/dev/null 2>&1; then
  for f in .env .env.global authelia/configuration.yml authelia/users_database.yml authelia/db.sqlite3 portal/hosts.js ssh/authorized_keys; do
    if git ls-files --error-unmatch "$f" >/dev/null 2>&1; then
      fail "$f отслеживается git"
    fi
  done
  if [ -d secrets ] && git ls-files --error-unmatch secrets >/dev/null 2>&1; then
    fail "secrets/ отслеживается git"
  fi
  secrets="$(git grep -I -nE '(ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|BEGIN (RSA|OPENSSH|EC) PRIVATE KEY)' -- . ':!*.md' ':!*.example' 2>/dev/null || true)"
  if [ -n "$secrets" ]; then
    fail "похоже на секреты в отслеживаемых файлах:"
    printf '%s\n' "$secrets" >&2
  else
    ok "в tracked-файлах нет явных ключей"
  fi
else
  warn "не git-репозиторий, проверка tracked-файлов пропущена"
fi

for ignore in .env .env.global secrets/ portal/hosts.js ssh/authorized_keys; do
  if [ -f .gitignore ] && ! grep -qxF "$ignore" .gitignore; then
    fail ".gitignore не содержит $ignore"
  fi
done

echo
warn "переменные окружения (GLM_API_KEY, HERMES_WEB_PASSWORD, .env.global) видны в docker inspect;"
warn "ключи агентов храни в файлах внутри volume, а не в .env, если это возможно."

if [ "$ERRORS" -gt 0 ]; then
  echo "Найдено проблем: $ERRORS" >&2
  exit 1
fi
echo "Аудит пройден."
