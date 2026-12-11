#!/bin/sh
set -e
# статус tmux-сессий для портала
python3 /opt/sessions/api.py >/var/log/sessions-api.log 2>&1 &

# SSH-ключи и авторизация gh/glab для портала
python3 /opt/git/api.py >/var/log/git-api.log 2>&1 &

# ACL: GUI работает под uid 1000 (abc), а файлы создаёт root
if command -v setfacl >/dev/null 2>&1 && [ -d /workspace ]; then
  setfacl -R -m u:1000:rwx /workspace 2>/dev/null || true
  find /workspace -type d -exec setfacl -d -m u:1000:rwx {} + 2>/dev/null || true
fi

# SSH для Cursor Remote SSH — только если смонтирован authorized_keys
if [ -s /root/.ssh/authorized_keys ]; then
  mkdir -p /root/.ssh-host /run/sshd
  if [ ! -f /root/.ssh-host/ssh_host_ed25519_key ]; then
    ssh-keygen -t ed25519 -N "" -f /root/.ssh-host/ssh_host_ed25519_key >/dev/null 2>&1 || true
  fi
  /usr/sbin/sshd -D -e >/var/log/sshd.log 2>&1 &
fi

# ---- статусы агентов: хуки Claude Code ----
# Идемпотентно добавляем в ~/.claude/settings.json команды agentport-status.
# Чужие хуки сохраняем; свои предыдущие записи заменяем.
setup_agent_hooks() {
  command -v jq >/dev/null 2>&1 || return 0
  mkdir -p /root/.claude || return 0
  _f=/root/.claude/settings.json
  _tmp="$(mktemp)"
  if [ -s "$_f" ] && jq -e . "$_f" >/dev/null 2>&1; then
    if jq '
      def addhook($ev; $cmd):
        .hooks[$ev] = (
          ((.hooks[$ev] // []) | map(select((.hooks // []) | any((.command // "") | test("agentport-status")) | not)))
          + [{"matcher": "", "hooks": [{"type": "command", "command": $cmd}]}]
        );
      .hooks = (.hooks // {}) |
      addhook("UserPromptSubmit"; "agentport-status working >/dev/null 2>&1 || true") |
      addhook("Notification"; "agentport-status waiting >/dev/null 2>&1 || true") |
      addhook("Stop"; "agentport-status done >/dev/null 2>&1 || true")
    ' "$_f" > "$_tmp" 2>/dev/null; then
      mv "$_tmp" "$_f"
    fi
  else
    cat > "$_tmp" <<'JSON'
{
  "hooks": {
    "UserPromptSubmit": [{"matcher": "", "hooks": [{"type": "command", "command": "agentport-status working >/dev/null 2>&1 || true"}]}],
    "Notification": [{"matcher": "", "hooks": [{"type": "command", "command": "agentport-status waiting >/dev/null 2>&1 || true"}]}],
    "Stop": [{"matcher": "", "hooks": [{"type": "command", "command": "agentport-status done >/dev/null 2>&1 || true"}]}]
  }
}
JSON
    mv "$_tmp" "$_f"
  fi
  rm -f "$_tmp"
  chmod 600 "$_f" 2>/dev/null || true
}
setup_agent_hooks

# ---- авто-восстановление сессий после рестарта ----
# Поднимает сохранённый набор сессий и запускает агентов с resume-командами.
# Отключить: AGENTPORT_AUTO_RESTORE=0.
if [ "${AGENTPORT_AUTO_RESTORE:-1}" != "0" ]; then
  ( sleep 3; curl -fsS -m 20 -X POST http://127.0.0.1:8092/api/sessions/restore >/dev/null 2>&1 || true ) &
fi

# -a: ttyd передаёт ?arg=<tool> в agent-launcher
exec ttyd -W -p 7681 -a -t scrollback=10000 /usr/local/bin/agent-launcher
