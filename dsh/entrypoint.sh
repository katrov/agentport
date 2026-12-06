#!/bin/sh
# Запускает DSH web и шлюз входа.
#
# DSH не умеет слушать wildcard-адрес (защита от RCE), поэтому биндимся
# на конкретный IP контейнера. Токен первого входа печатается в лог —
# вытаскиваем его и отдаём шлюзу, чтобы портал открывал сессию одним кликом.
set -eu

: "${DSH_PUBLIC_URL:?DSH_PUBLIC_URL is required}"
: "${DSH_TRUSTED_HOST:?DSH_TRUSTED_HOST is required}"

IP="$(hostname -I | cut -d' ' -f1)"
LOG=/tmp/dsh-web.log

dsh web \
  --host "$IP" \
  --port 3080 \
  --no-open \
  --public-url "$DSH_PUBLIC_URL" \
  --trusted-host "$DSH_TRUSTED_HOST" \
  >"$LOG" 2>&1 &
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
