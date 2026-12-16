#!/usr/bin/env bash
# Кто держит 80/443: процессы (ss -ltnp) и Docker-контейнеры.
#   ./scripts/ports.sh                   # показать владельцев (exit 1, если заняты)
#   ./scripts/ports.sh --stop-agentport  # остановить старый agentport (для install FORCE=1)
#   ./scripts/ports.sh --stop-containers # остановить ВСЕ контейнеры на 80/443 (интерактивно)
. "$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)/lib/platform.sh"
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1

STOP_AGENTPORT=0
STOP_ALL=0
case "${1:-}" in
  --stop-agentport)  STOP_AGENTPORT=1 ;;
  --stop-containers) STOP_ALL=1 ;;
esac

# Для имён процессов в ss -p нужен root; если есть passwordless sudo — перезапускаемся.
if [ "$STOP_AGENTPORT" = 0 ] && [ "$STOP_ALL" = 0 ] && [ "$(id -u)" -ne 0 ] \
   && command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null; then
  exec sudo -E bash "$0" "$@"
fi

if [ -t 1 ]; then
  R=$'\033[0m'; D=$'\033[2m'; G=$'\033[32m'; Y=$'\033[33m'; E=$'\033[31m'; B=$'\033[1m'
else
  R=''; D=''; G=''; Y=''; E=''; B=''
fi

if command -v ss >/dev/null 2>&1; then
  listeners="$(ss -ltnp 2>/dev/null | grep -E ':(80|443)[[:space:]]' || true)"
elif command -v lsof >/dev/null 2>&1; then
  listeners="$(lsof -nP -iTCP:80 -sTCP:LISTEN 2>/dev/null; lsof -nP -iTCP:443 -sTCP:LISTEN 2>/dev/null)"
else
  listeners=""
fi
containers="$(docker ps --format $'{{.Names}}\t{{.Ports}}\t{{.Label "com.docker.compose.project"}}\t{{.Label "com.docker.compose.project.working_dir"}}' 2>/dev/null | grep -E ':(80|443)->' || true)"

if [ -z "$listeners" ] && [ -z "$containers" ]; then
  printf '%s\n' "${G}Порты 80/443 свободны.${R}"
  exit 0
fi

printf '%s\n' "${E}${B}Порты 80/443 заняты:${R}"
if [ -n "$listeners" ]; then
  printf '%s\n' "${D}Процессы:${R}"
  printf '%s\n' "$listeners" | awk -v y="$Y" -v r="$R" '{print "  " y $0 r}'
fi
if [ -n "$containers" ]; then
  printf '%s\n' "${D}Docker-контейнеры:${R}"
  while IFS=$'\t' read -r name ports project dir; do
    [ -n "$name" ] || continue
    case "$name $project" in
      *agentport*)
        printf '  %s%s%s %s(%s, %s)%s\n' "$E" "$name" "$R" "$D" "${project:-?}" "${dir:-?}" "$R"
        printf '    %s%s%s\n' "$Y" "$ports" "$R"
        ;;
      *)
        printf '  %s%s%s %s(%s, %s)%s\n' "$Y" "$name" "$R" "$D" "${project:-?}" "${dir:-?}" "$R"
        printf '    %s\n' "$ports"
        ;;
    esac
  done <<< "$containers"
fi

holders="$(printf '%s\n' "$containers" | awk -F'\t' '($1 ~ /agentport/ || $3 ~ /agentport/) {print $1}')"

if [ "$STOP_AGENTPORT" = 1 ] || [ "$STOP_ALL" = 1 ]; then
  if [ "$STOP_ALL" = 1 ]; then
    names="$(printf '%s\n' "$containers" | awk -F'\t' 'NF {print $1}')"
    if [ -z "$names" ]; then
      printf '%s\n' "${E}Контейнеров на 80/443 нет — порт держит процесс; останови его вручную.${R}"
      exit 1
    fi
  else
    names="$holders"
    if [ -z "$names" ]; then
      printf '%s\n' "${E}Порты держит не agentport — останови сервис вручную; FORCE=1 не поможет.${R}"
      exit 1
    fi
  fi
  while IFS= read -r name; do
    [ -n "$name" ] || continue
    printf '%s\n' "${Y}Останавливаю: ${name}${R}"
    docker stop "$name" >/dev/null 2>&1 || true
  done <<< "$names"
  sleep 1
  if agentport_port_in_use 80 || agentport_port_in_use 443; then
    printf '%s\n' "${E}Порты всё ещё заняты — остался чужой сервис.${R}"
    exit 1
  fi
  printf '%s\n' "${G}Порты освобождены.${R}"
  exit 0
fi

if [ -n "$holders" ]; then
  printf '\n%s\n' "${Y}Это старый agentport. Останови:${R}"
  printf '  docker stop %s\n' "$(printf '%s' "$holders" | tr '\n' ' ')"
  printf '  %s# или docker compose -p <project> down%s\n' "$D" "$R"
  printf '  %sзатем: ./install.sh --force (или --upgrade)%s\n' "$D" "$R"
else
  printf '\n%s\n' "${Y}Порт держит не agentport (см. процессы). FORCE=1 его не остановит — освободи вручную.${R}"
fi
exit 1
