#!/usr/bin/env bash
# Проверка после update.sh: критические сервисы должны быть running/healthy.
# Запускается отдельным helper-контейнером (с raw docker.sock).
set -euo pipefail
cd "$(dirname "$0")/.."

get() { sed -n "s/^$1=//p" .env 2>/dev/null | tail -1; }
GUI="$(get GUI)"; GUI="${GUI:-0}"
HERMES="$(get HERMES)"; HERMES="${HERMES:-0}"
PROFILE_ARGS=()
[ "$GUI" = 1 ] && PROFILE_ARGS+=(--profile gui)
[ "$HERMES" = 1 ] && PROFILE_ARGS+=(--profile hermes)

COMPOSE=(docker compose)
CRITICAL=(agent-net docker-proxy power caddy auth-proxy cli-proxy authelia shell)
OPTIONAL=(files code dsh)
[ "$GUI" = 1 ] && OPTIONAL+=(desktop browser browser-cdp)
[ "$HERMES" = 1 ] && OPTIONAL+=(hermes)

DEADLINE=$(( $(date +%s) + ${UPDATE_HEALTH_TIMEOUT:-180} ))
while [ "$(date +%s)" -lt "$DEADLINE" ]; do
  ok=1
  for svc in "${CRITICAL[@]}"; do
    cid="$("${COMPOSE[@]}" "${PROFILE_ARGS[@]}" ps -q "$svc" 2>/dev/null | head -1 || true)"
    if [ -z "$cid" ]; then
      echo "WARN: $svc container missing" >&2
      ok=0
      break
    fi
    state="$(docker inspect -f '{{.State.Status}}' "$cid" 2>/dev/null || true)"
    health="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$cid" 2>/dev/null || true)"
    case "$state $health" in
      "running healthy"|"running none") ;;
      *)
        echo "WARN: $svc not ready ($state/$health)" >&2
        ok=0
        break
        ;;
    esac
  done
  if [ "$ok" = 1 ]; then
    for svc in "${OPTIONAL[@]}"; do
      cid="$("${COMPOSE[@]}" "${PROFILE_ARGS[@]}" ps -q "$svc" 2>/dev/null | head -1 || true)"
      [ -n "$cid" ] || continue
      state="$(docker inspect -f '{{.State.Status}}' "$cid" 2>/dev/null || true)"
      [ "$state" = "running" ] || continue
      health="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$cid" 2>/dev/null || true)"
      case "$state $health" in
        "running healthy"|"running none") ;;
        *)
          echo "WARN: $svc not ready ($state/$health)" >&2
          ok=0
          break
          ;;
      esac
    done
  fi
  [ "$ok" = 1 ] && exit 0
  sleep 2
done
echo "WARN: update health check timed out" >&2
exit 1
