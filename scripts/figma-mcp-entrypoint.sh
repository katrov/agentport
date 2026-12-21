#!/bin/sh
# Доверенный HTTP MCP-сервер figma-developer-mcp для AgentPort.
#
# Контейнер видит каталог secrets только ради FIGMA_API_KEY. Сам MCP-сервер
# запускается под nobody, поэтому остальные секреты ему недоступны. Сервис
# слушает внутреннюю сеть net_mcp и доступен только connector-broker.
set -u

SECRETS_DIR="${AGENTPORT_SECRETS_DIR:-/etc/agentport/secrets}"
SECRET_ID="${FIGMA_SECRET_ID:-FIGMA_API_KEY}"
SECRET_FILE="$SECRETS_DIR/$SECRET_ID.value"
IMAGE_DIR="${IMAGE_DIR:-/figma-images}"
READY_FILE="${FIGMA_MCP_READY_FILE:-$IMAGE_DIR/.ready}"
PORT="${FRAMELINK_PORT:-${FIGMA_MCP_PORT:-3333}}"
PACKAGE="${FIGMA_MCP_PACKAGE:-figma-developer-mcp@0.13.2}"

mkdir -p "$IMAGE_DIR" 2>/dev/null || true
chmod 0777 "$IMAGE_DIR" 2>/dev/null || true
rm -f "$READY_FILE" 2>/dev/null || true

# Переменные для figma-developer-mcp. ENV_FILE и cwd не должны подхватывать
# случайный .env из workspace; сервис работает из /tmp.
export FRAMELINK_HOST=0.0.0.0
export FRAMELINK_PORT="$PORT"
export FRAMELINK_TELEMETRY=off
export DO_NOT_TRACK=1
export IMAGE_DIR
export ENV_FILE=/dev/null
export HOME=/tmp
export NPM_CONFIG_CACHE=/tmp/npm-cache
export PATH="/usr/local/bin:/usr/bin:/bin:${PATH:-}"
# figma-developer-mcp по умолчанию читает .env из cwd; в /tmp его нет.
cd /tmp

CHILD=""
LAST_TOKEN=""
WAITING=0
STOPPING=0

cleanup() {
  STOPPING=1
  stop_child
}
trap 'cleanup; exit 0' TERM INT

start_server() {
  # setsid даёт отдельную process group: при рестарте/остановке убиваем всё
  # дерево (npx fallback тоже), а не только родителя.
  if command -v figma-developer-mcp >/dev/null 2>&1; then
    setsid setpriv --reuid=65534 --regid=65534 --clear-groups \
      figma-developer-mcp &
  else
    # Fallback для образа, собранного до добавления пакета в Dockerfile.
    setsid setpriv --reuid=65534 --regid=65534 --clear-groups \
      npx -y "$PACKAGE" &
  fi
  CHILD=$!
  # Не выставляем .ready, пока HTTP-порт не начал отвечать: shell/DSH ждут
  # маркер, чтобы не прописать агентам ещё не поднявшийся сервер.
  _i=0
  while [ "$_i" -lt 60 ]; do
    kill -0 "$CHILD" 2>/dev/null || return 0
    _code="$(curl -sS --max-time 1 --noproxy '*' -o /dev/null \
      -w '%{http_code}' "http://127.0.0.1:$PORT/mcp" 2>/dev/null || true)"
    [ -n "$_code" ] && [ "$_code" != "000" ] && break
    sleep 1
    _i=$((_i + 1))
  done
  if [ "$_i" -ge 60 ]; then
    echo "figma-mcp: HTTP port $PORT did not become ready in 60s" >&2
  fi
  if touch "$READY_FILE" 2>/dev/null; then
    chmod 0644 "$READY_FILE" 2>/dev/null || true
    echo "figma-mcp: ready (${READY_FILE})" >&2
  else
    echo "figma-mcp: cannot write ready marker ${READY_FILE}" >&2
  fi
}

stop_child() {
  if [ -n "$CHILD" ]; then
    kill -TERM "-$CHILD" 2>/dev/null || kill -TERM "$CHILD" 2>/dev/null || true
    _i=0
    while kill -0 "-$CHILD" 2>/dev/null && [ "$_i" -lt 10 ]; do
      sleep 0.5
      _i=$((_i + 1))
    done
    kill -KILL "-$CHILD" 2>/dev/null || kill -KILL "$CHILD" 2>/dev/null || true
    wait "$CHILD" 2>/dev/null || true
    CHILD=""
  fi
  rm -f "$READY_FILE" 2>/dev/null || true
}

while [ "$STOPPING" -eq 0 ]; do
  if [ -s "$SECRET_FILE" ]; then
    TOKEN="$(cat "$SECRET_FILE" 2>/dev/null || true)"
  else
    TOKEN=""
  fi

  if [ -n "$TOKEN" ]; then
    WAITING=0
    if [ -n "$CHILD" ] && [ "$TOKEN" != "$LAST_TOKEN" ]; then
      echo "figma-mcp: $SECRET_ID changed, restarting server" >&2
      stop_child
    fi
    if [ -z "$CHILD" ] && [ "$STOPPING" -eq 0 ]; then
      export FIGMA_API_KEY="$TOKEN"
      LAST_TOKEN="$TOKEN"
      echo "figma-mcp: starting HTTP MCP server on 0.0.0.0:$PORT" >&2
      start_server
    fi
  else
    LAST_TOKEN=""
    if [ -n "$CHILD" ]; then
      echo "figma-mcp: $SECRET_ID removed, stopping server" >&2
      stop_child
    fi
    if [ "$WAITING" -eq 0 ]; then
      echo "figma-mcp: waiting for secret $SECRET_ID" >&2
      WAITING=1
    fi
  fi

  # Упавший сервер перезапускаем, как только секрет всё ещё на месте.
  if [ -n "$CHILD" ] && ! kill -0 "$CHILD" 2>/dev/null; then
    # Лидер (setsid/npx/CLI) завершился: добиваем остатки process group.
    stop_child
    LAST_TOKEN=""
  fi

  sleep 2
done
