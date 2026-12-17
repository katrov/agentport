#!/usr/bin/env bash
# Переподключает контейнеры пода к актуальному якорю agent-net.
#
# network_mode/pid: service:agent-net фиксируются Docker'ом как container:<id>
# при создании контейнера. Если якорь пересоздан (обновился compose-конфиг),
# остальные контейнеры остаются в старом network namespace и теряют общий
# localhost и общий PID. Пересоздаём только такие контейнеры, сохраняя
# состояние «остановлен» у спящих сервисов.
set -euo pipefail
cd "$(dirname "$0")/.."

[ -f .env ] || exit 0

get() { sed -n "s/^$1=//p" .env 2>/dev/null | tail -1; }

GUI="${POD_SYNC_GUI:-$(get GUI)}"; GUI="${GUI:-0}"
HERMES="${POD_SYNC_HERMES:-$(get HERMES)}"; HERMES="${HERMES:-0}"
PROFILE_ARGS=()
[ "$GUI" = 1 ] && PROFILE_ARGS+=(--profile gui)
[ "$HERMES" = 1 ] && PROFILE_ARGS+=(--profile hermes)

COMPOSE=(docker compose)

anchor_id="$("${COMPOSE[@]}" "${PROFILE_ARGS[@]}" ps -q agent-net 2>/dev/null | head -1 || true)"
[ -n "$anchor_id" ] || exit 0

stale_running=()
stale_stopped=()

check_service() {
  local svc="$1" expect_pid="$2" cid netmode pidmode running
  while IFS= read -r cid; do
    [ -n "$cid" ] || continue
    netmode="$(docker inspect -f '{{.HostConfig.NetworkMode}}' "$cid" 2>/dev/null || true)"
    pidmode="$(docker inspect -f '{{.HostConfig.PidMode}}' "$cid" 2>/dev/null || true)"
    if [ "$netmode" = "container:$anchor_id" ] \
        && { [ "$expect_pid" != 1 ] || [ "$pidmode" = "container:$anchor_id" ]; }; then
      continue
    fi
    running="$(docker inspect -f '{{.State.Running}}' "$cid" 2>/dev/null || true)"
    if [ "$running" = "true" ]; then
      stale_running+=("$svc")
    else
      stale_stopped+=("$svc")
    fi
  done < <("${COMPOSE[@]}" "${PROFILE_ARGS[@]}" ps -a -q "$svc" 2>/dev/null || true)
}

check_service shell 1
check_service dsh 1
check_service code 1
if [ "$HERMES" = 1 ]; then check_service hermes 1; fi
if [ "$GUI" = 1 ]; then
  check_service browser 0
  check_service browser-cdp 0
fi

if [ "${#stale_running[@]}" -gt 0 ]; then
  mapfile -t stale_running < <(printf '%s\n' "${stale_running[@]}" | sort -u)
  echo "Переподключаю к общему namespace: ${stale_running[*]}"
  "${COMPOSE[@]}" "${PROFILE_ARGS[@]}" up -d --force-recreate --no-deps "${stale_running[@]}"
fi
if [ "${#stale_stopped[@]}" -gt 0 ]; then
  mapfile -t stale_stopped < <(printf '%s\n' "${stale_stopped[@]}" | sort -u)
  echo "Пересоздаю остановленные контейнеры пода: ${stale_stopped[*]}"
  "${COMPOSE[@]}" "${PROFILE_ARGS[@]}" up --no-start --force-recreate --no-deps "${stale_stopped[@]}"
fi
