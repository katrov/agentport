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

# -a: ttyd передаёт ?arg=<tool> в agent-launcher
exec ttyd -W -p 7681 -a -t scrollback=10000 /usr/local/bin/agent-launcher
