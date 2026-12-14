#!/usr/bin/env bash
# Диагностика agentport: ОС, Docker, compose, контейнеры, .env, порты, CA/hosts.
set -euo pipefail
cd "$(dirname "$0")/.."
. "$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)/lib/platform.sh"

fail=0
ok() { printf '  ✓ %s\n' "$*"; }
warn() { printf '  ! %s\n' "$*"; }
bad() { printf '  ✗ %s\n' "$*"; fail=1; }

echo "agentport doctor"
ok "OS: $(agentport_os)"
if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
  ok "docker + compose"
  agentport_is_docker_desktop && ok "Docker Desktop"
else
  bad "docker/compose не найдены"
fi
[ -f .env ] && ok ".env" || warn ".env отсутствует (./install.sh)"
if docker compose config >/dev/null 2>&1; then ok "compose config"; else bad "compose config"; fi
if docker compose ps --status running --services 2>/dev/null | grep -qx caddy; then ok "caddy запущен"; else warn "caddy не запущен"; fi
if grep -q "agentport-" "$(agentport_hosts_file)" 2>/dev/null; then ok "hosts: записи agentport"; else warn "hosts: записей agentport нет (make trust-ca)"; fi
[ -f caddy-root.crt ] && ok "caddy-root.crt" || warn "caddy-root.crt нет (make trust-ca)"
if command -v certutil >/dev/null 2>&1; then ok "certutil"; else warn "certutil нет (NSS/Firefox)"; fi
if curl -sk --max-time 3 -o /dev/null https://app.localhost/ 2>/dev/null; then ok "portal HTTPS"; else warn "portal HTTPS не отвечает"; fi
echo
[ "$fail" = 0 ] && echo "OK" || { echo "Есть проблемы — см. выше."; exit 1; }
