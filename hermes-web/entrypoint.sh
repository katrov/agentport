#!/bin/sh
# Hermes Webapp: gateway с браузерным рабочим столом агента.
set -eu

: "${HERMES_PUBLIC_URL:?}"
: "${HERMES_WEB_PASSWORD:?}"

hermes config set webapp.enabled true
hermes config set webapp.host 0.0.0.0
hermes config set webapp.port 9120
hermes config set webapp.public_url "$HERMES_PUBLIC_URL"

# Общий /workspace — рабочая папка агента по умолчанию (как у CLI-агентов и DSH).
hermes config set terminal.cwd /workspace

# логин Hermes (поверх Authelia): ставим один раз, дальше хеш в config.yaml
if [ -z "$(hermes config get dashboard.basic_auth.password_hash 2>/dev/null || true)" ]; then
  printf '%s\n' "$HERMES_WEB_PASSWORD" \
    | hermes dashboard password --username "${HERMES_WEB_USER:-agentport}" --password-stdin
fi

# бандл webapp собирается один раз (~2 минуты) и живёт в volume /root
if [ ! -d /root/.hermes/hermes-agent/apps/desktop/dist-webapp ]; then
  hermes webapp --build-only
fi

exec hermes gateway run
