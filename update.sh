#!/usr/bin/env bash
# Обновление стека с защитой активных терминальных сессий.
#   ./update.sh            # обновить всё
#   FORCE=1 ./update.sh    # пересоздать shell даже с живыми сессиями
set -euo pipefail
cd "$(dirname "$0")"

[ -f .env ] || { echo "Нет .env — сначала ./install.sh" >&2; exit 1; }
bash scripts/check-env.sh

FORCE="${FORCE:-0}"
GUI="$(sed -n 's/^GUI=//p' .env 2>/dev/null | tail -1)"
GUI="${GUI:-0}"
PROFILE_ARGS=()
[ "$GUI" = 1 ] && PROFILE_ARGS=(--profile gui)

if docker compose ps --status running --services 2>/dev/null | grep -qx shell; then
  SESSIONS="$(docker compose exec -T shell tmux ls 2>/dev/null || true)"
  if [ -n "$SESSIONS" ] && [ "$FORCE" != "1" ]; then
    echo "В shell есть активные tmux-сессии:"
    echo "$SESSIONS"
    echo
    echo "Пересоздание контейнера их завершит. Сохрани работу и запусти с FORCE=1."
    exit 1
  fi
fi

docker compose "${PROFILE_ARGS[@]}" pull --ignore-buildable 2>/dev/null || true
docker compose "${PROFILE_ARGS[@]}" up -d --build

echo "Готово. Статус:"
docker compose ps
