#!/bin/sh
set -e
# статус tmux-сессий для портала
python3 /opt/sessions/api.py >/var/log/sessions-api.log 2>&1 &

# SSH-ключи и авторизация gh/glab для портала
python3 /opt/git/api.py >/var/log/git-api.log 2>&1 &

# -a: ttyd передаёт ?arg=<tool> в agent-launcher
exec ttyd -W -p 7681 -a -t scrollback=10000 /usr/local/bin/agent-launcher
