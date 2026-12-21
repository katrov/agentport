#!/usr/bin/env bash
# Обновление стека с защитой активных терминальных сессий.
#   ./update.sh            # обновить всё
#   FORCE=1 ./update.sh    # пересоздать shell даже с живыми сессиями
set -euo pipefail
cd "$(dirname "$0")"

[ -f .env ] || { echo "Нет .env — сначала ./install.sh" >&2; exit 1; }
bash scripts/migrate.sh
bash scripts/check-env.sh

FORCE="${FORCE:-0}"
GUI="$(sed -n 's/^GUI=//p' .env 2>/dev/null | tail -1)"
GUI="${GUI:-0}"
HERMES="$(sed -n 's/^HERMES=//p' .env 2>/dev/null | tail -1)"
SHELL_IMAGE="$(sed -n 's/^SHELL_IMAGE=//p' .env 2>/dev/null | tail -1)"
HERMES="${HERMES:-0}"
PROFILE_ARGS=()
[ "$GUI" = 1 ] && PROFILE_ARGS+=(--profile gui)
[ "$HERMES" = 1 ] && PROFILE_ARGS+=(--profile hermes)
BUILD="${BUILD:-0}"

recreate_networks_if_needed() {
  [ -f .agentport-vpn.needs-down ] || return 0
  echo "VPN-режим: пересоздаю сети Docker (портал и контейнеры перезапустятся)..."
  # Удаляем и profile-сервисы, иначе они могут держать старые сети.
  docker compose --profile gui --profile hermes down
  rm -f .agentport-vpn.needs-down
}

if docker compose ps --status running --services 2>/dev/null | grep -qx shell; then
  SESSIONS="$(docker compose exec -T shell tmux ls 2>/dev/null || true)"
  if [ -n "$SESSIONS" ] && [ "$FORCE" != "1" ]; then
    echo "В shell есть активные tmux-сессии:"
    echo "$SESSIONS"
    echo
    if [ -f .agentport-vpn.needs-down ]; then
      echo "Для VPN-режима также нужно пересоздать сети Docker и контейнеры."
      echo
    fi
    echo "Пересоздание контейнера их завершит. Сохрани работу и запусти с FORCE=1."
    exit 1
  fi
fi

# marker для helper: до этой точки контейнеры ещё не менялись.
if [ -n "${AGENTPORT_UPDATE_STARTED_MARKER:-}" ]; then
  : > "$AGENTPORT_UPDATE_STARTED_MARKER"
fi

if [ "$BUILD" = 1 ]; then
  recreate_networks_if_needed
  # Сначала поднимаем якорь agent-net и переподключаем к нему уже
  # существующие контейнеры пода. Иначе после обновления образа alpine
  # shell остаётся в старом network namespace, cli-proxy не проходит
  # healthcheck, и общий compose up падает на зависимости caddy.
  docker compose "${PROFILE_ARGS[@]}" up -d --no-deps agent-net
  bash scripts/pod-sync.sh
  docker compose "${PROFILE_ARGS[@]}" up -d --build --remove-orphans
else
  echo "Скачиваю ${SHELL_IMAGE:-shell} — прогресс по слоям ниже..."
  # Сначала именно shell-образ (shell-hermes при HERMES=1), затем остальные.
  # compose pull принимает имя сервиса, не образа; SHELL_IMAGE подставит сам compose.
  docker compose "${PROFILE_ARGS[@]}" pull --ignore-pull-failures shell || true
  docker compose "${PROFILE_ARGS[@]}" pull --ignore-pull-failures || true
  recreate_networks_if_needed
  docker compose "${PROFILE_ARGS[@]}" up -d --no-deps agent-net
  bash scripts/pod-sync.sh
  docker compose "${PROFILE_ARGS[@]}" up -d --remove-orphans
fi

# bind-mount конфиги и ro-маунты кода не подхватываются без пересоздания.
# files читает index.html dufs при старте, поэтому его assets тоже требуют
# пересоздания контейнера; helper перечитывает свой Python-код только при старте.
FORCE_RECREATE=(power caddy auth-proxy cli-proxy authelia files git-auth-helper)
if [ "$GUI" = 1 ]; then
  FORCE_RECREATE+=(browser-cdp)
fi
if [ "$GUI" = 1 ]; then
  echo "Перезапускаю power, Caddy, auth-proxy, cli-proxy, Authelia, files, git-auth-helper и CDP-мост браузера..."
else
  echo "Перезапускаю power, Caddy, auth-proxy, cli-proxy, Authelia, files и git-auth-helper..."
fi
docker compose "${PROFILE_ARGS[@]}" up -d --force-recreate --no-deps "${FORCE_RECREATE[@]}"

# Если compose пересоздал якорь agent-net, переподключаем к нему остальной под:
# иначе контейнеры останутся в старом network namespace без общего localhost.
bash scripts/pod-sync.sh

echo "Готово. Статус:"
docker compose ps

bash "$(dirname "$0")/scripts/fix-perms.sh" >/dev/null 2>&1 || true
