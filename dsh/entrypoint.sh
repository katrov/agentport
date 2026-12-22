#!/bin/sh
# Запускает DSH web и шлюз входа.
#
# DSH не умеет слушать wildcard-адрес (защита от RCE), поэтому биндимся
# на конкретный IP контейнера. Берём адрес net_edge (маршрут по умолчанию):
# Caddy ходит на agent-net именно туда, а hostname -I может сначала отдать
# адрес internal-сети net_secrets. Токен первого входа печатается в лог —
# вытаскиваем его и отдаём шлюзу, чтобы портал открывал сессию одним кликом.
set -eu

# DSH теперь живёт в общем agenthome. Один раз переносим данные старого
# отдельного тома dshhome, не затирая то, что уже есть в общем HOME.
if [ ! -f /root/.agentport/migrated-dshhome ]; then
  mkdir -p /root/.agentport
  if [ -d /legacy-dsh/.dsh ]; then
    if cp -an /legacy-dsh/.dsh /root/ 2>/dev/null; then
      touch /root/.agentport/migrated-dshhome
    fi
  else
    touch /root/.agentport/migrated-dshhome
  fi
fi

: "${DSH_PUBLIC_URL:?DSH_PUBLIC_URL is required}"
: "${DSH_TRUSTED_HOST:?DSH_TRUSTED_HOST is required}"

IP="$(python3 /opt/dsh/bind-ip.py)"
LOG=/tmp/dsh-web.log

# Глобальный Figma MCP подключаем только когда доверенный сервис уже
# прочитал FIGMA_API_KEY и брокер зарегистрировал figma-developer-mcp.
# Patch добавляет mcp-client, не меняя профиль.
MCP_PATCH=""
if [ -f /figma-images/.ready ] && [ -f /opt/dsh/figma-mcp.patch.yml ]; then
  _figma_ready() {
    curl -fsS --max-time 2 --noproxy '*' http://connector-broker:8096/registry 2>/dev/null \
      | grep -Eq '"id"[[:space:]]*:[[:space:]]*"figma-developer-mcp"' || return 1
    _code="$(curl -sS --max-time 2 --noproxy '*' -o /dev/null -w '%{http_code}' \
      http://connector-broker:8096/c/figma-developer-mcp/mcp 2>/dev/null || true)"
    case "$_code" in
      401|403|404|502|000|"") return 1 ;;
    esac
    return 0
  }
  _deadline="$(( $(date +%s) + 30 ))"
  while [ "$(date +%s)" -lt "$_deadline" ]; do
    if _figma_ready; then
      MCP_PATCH=/opt/dsh/figma-mcp.patch.yml
      break
    fi
    sleep 1
  done
fi

set -- \
  --host "$IP" \
  --port 3080 \
  --no-open \
  --public-url "$DSH_PUBLIC_URL" \
  --trusted-host "$DSH_TRUSTED_HOST"
if [ -n "$MCP_PATCH" ]; then
  set -- --patch "$MCP_PATCH" "$@"
fi

dsh web "$@" >"$LOG" 2>&1 &
DSH_PID=$!

i=0
TOKEN=""
while [ "$i" -lt 120 ]; do
  TOKEN="$(sed -n 's/.*?token=\([A-Za-z0-9_-]*\).*/\1/p' "$LOG" | head -1)"
  [ -n "$TOKEN" ] && break
  kill -0 "$DSH_PID" 2>/dev/null || break
  sleep 1
  i=$((i + 1))
done

printf '%s' "$TOKEN" > /run/dsh-token
echo "dsh-token: ${TOKEN:+ok}" >&2

python3 /opt/dsh/gate.py &
GATE_PID=$!

trap 'kill "$GATE_PID" 2>/dev/null || true' EXIT
wait "$DSH_PID"
