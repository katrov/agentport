#!/usr/bin/env bash
# Показывает код подтверждения регистрации TOTP из authelia/notifications.txt.
# Notifier в проекте файловый: письма не отправляются, код пишется в этот файл.
set -euo pipefail
cd "$(dirname "$0")/.."

F=authelia/notifications.txt

# Если bind-mount не виден с хоста, пробуем прочитать файл из контейнера.
if [ ! -s "$F" ] && command -v docker >/dev/null 2>&1; then
  if docker compose exec -T authelia test -s /config/notifications.txt 2>/dev/null; then
    docker compose exec -T authelia cat /config/notifications.txt > "$F" 2>/dev/null || true
  fi
fi

if [ ! -s "$F" ]; then
  cat >&2 <<'EOF'
Уведомлений нет: authelia/notifications.txt пуст или отсутствует.
Нажми «One-Time Password → Register device» в Authelia и повтори.
Если файл так и не появился:
  docker compose exec authelia sh -c 'id; ls -la /config'
EOF
  exit 1
fi

# Код — отдельная строка из 6–12 символов в верхнем регистре/цифрах.
code="$(grep -E '^[A-Z0-9]{6,12}$' "$F" | tail -1 || true)"
link="$(grep -Eo 'https?://[^ <"]+' "$F" | tail -1 || true)"

echo "Последнее уведомление:"
echo "----------------------------------------"
tail -40 "$F"
echo "----------------------------------------"
if [ -n "$code" ]; then
  echo "КОД: $code"
elif [ -n "$link" ]; then
  echo "ССЫЛКА: $link"
else
  echo "Код не найден автоматически — скопируй его из текста выше."
fi
