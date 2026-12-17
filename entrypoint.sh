#!/bin/sh
set -e

# Каталог проектов должен существовать при первом старте (volume пустой).
mkdir -p /workspace/projects

# Общие инструкции для агентов в корне workspace (не перезаписываем свои).
if [ -f /etc/agentport/shell/workspace-AGENTS.md ] && [ ! -e /workspace/AGENTS.md ]; then
  cp /etc/agentport/shell/workspace-AGENTS.md /workspace/AGENTS.md
  chmod 644 /workspace/AGENTS.md
fi
if [ -f /etc/agentport/shell/workspace-CLAUDE.md ] && [ ! -e /workspace/CLAUDE.md ]; then
  cp /etc/agentport/shell/workspace-CLAUDE.md /workspace/CLAUDE.md
  chmod 644 /workspace/CLAUDE.md
fi

# Cursor CLI ставится в /root (volume agenthome), а symlink в образе может
# указывать на новую версию, которой в volume ещё нет. Находим последнюю
# реально установленную версию и чиним только битые/отсутствующие ссылки.
setup_cursor_agent() {
  _versions=/root/.local/share/cursor-agent/versions
  [ -d "$_versions" ] || return 0
  _bin=""
  _list="$(ls -1 "$_versions" 2>/dev/null | grep -v '^\.' | sort -Vr || true)"
  for _v in $_list; do
    _candidate="$_versions/$_v/cursor-agent"
    if [ -x "$_candidate" ]; then
      _bin="$_candidate"
      break
    fi
  done
  [ -n "$_bin" ] || return 0
  for _dir in /root/.local/bin /usr/local/bin; do
    for _name in cursor-agent agent; do
      _path="$_dir/$_name"
      if [ -L "$_path" ] && [ ! -x "$_path" ]; then
        ln -sfn "$_bin" "$_path" 2>/dev/null || true
      fi
    done
  done
  for _name in cursor-agent agent; do
    _path="/usr/local/bin/$_name"
    if [ ! -e "$_path" ] && [ ! -L "$_path" ]; then
      ln -s "$_bin" "$_path" 2>/dev/null || true
    fi
  done
}
setup_cursor_agent

# Улучшенный shell: подключить конфиг к ~/.bashrc в томе, не затирая пользовательский
if [ -f /etc/agentport/shell/bashrc ]; then
  touch /root/.bashrc
  if ! grep -q '/etc/agentport/shell/bashrc' /root/.bashrc 2>/dev/null; then
    printf '\n# agentport shell UX\n[ -f /etc/agentport/shell/bashrc ] && . /etc/agentport/shell/bashrc\n' >> /root/.bashrc
  fi
fi

# статус tmux-сессий для портала
python3 /opt/sessions/api.py >/var/log/sessions-api.log 2>&1 &

# SSH-ключи и авторизация gh/glab для портала
python3 /opt/git/api.py >/var/log/git-api.log 2>&1 &

# API проектов (список/создание/клон)
python3 /opt/projects/api.py >/var/log/projects-api.log 2>&1 &

# Общая директория /workspace: доступна и root-инструментам (shell/files/dsh),
# и uid 1000 (GUI/code/desktop/browser). ACL делают её writable независимо от
# владельца файлов, поэтому /workspace общая между всеми инструментами.
if command -v setfacl >/dev/null 2>&1 && [ -d /workspace ]; then
  setfacl -R -m u:1000:rwx /workspace 2>/dev/null || true
  setfacl -d -m u:1000:rwx /workspace 2>/dev/null || true
  find /workspace -type d -exec setfacl -d -m u:1000:rwx {} + 2>/dev/null || true
fi

# authorized_keys для Remote SSH: read-only ssh/ -> writable ~/.ssh.
# В том же ~/.ssh лежат ключи агента (выпуск через /git.html).
mkdir -p /root/.ssh
chmod 700 /root/.ssh
if [ -f /opt/ssh/authorized_keys ]; then
  cp /opt/ssh/authorized_keys /root/.ssh/authorized_keys
  chmod 600 /root/.ssh/authorized_keys
fi

# ---- общий SSH-клиентский ключ: shell, VS Code, GUI ----
# Ключ выпускается в /root/.ssh контейнера shell. Ту же пару монтируем
# в ~/.ssh code/desktop, чтобы git/ssh работал и там (uid/gid 1000).
setup_shared_ssh() {
  _uid="${SSH_SHARED_UID:-1000}"
  _gid="${SSH_SHARED_GID:-1000}"
  _dir="${SSH_SHARED_DIR:-/opt/agentport-ssh}"
  [ -d "$_dir" ] || return 0

  install -d -m 700 "$_dir" 2>/dev/null || true
  chown "$_uid:$_gid" "$_dir" 2>/dev/null || true

  # Не зависать на подтверждении ключа хоста в headless-сценариях.
  for _cfg in /root/.ssh/config "$_dir/config"; do
    if [ ! -f "$_cfg" ] || ! grep -q '# agentport ssh' "$_cfg" 2>/dev/null; then
      {
        printf '\n# agentport ssh\n'
        printf 'Host *\n'
        printf '    StrictHostKeyChecking accept-new\n'
      } >> "$_cfg"
    fi
    chmod 600 "$_cfg" 2>/dev/null || true
    case "$_cfg" in
      /root/.ssh/config) chown 0:0 "$_cfg" 2>/dev/null || true ;;
      *) chown "$_uid:$_gid" "$_cfg" 2>/dev/null || true ;;
    esac
  done

  : >> "$_dir/known_hosts" 2>/dev/null || true
  chmod 644 "$_dir/known_hosts" 2>/dev/null || true
  chown "$_uid:$_gid" "$_dir/known_hosts" 2>/dev/null || true

  for _name in id_ed25519 id_ed25519.pub known_hosts; do
    [ -f "/root/.ssh/$_name" ] || continue
    if [ "$_name" = "id_ed25519" ]; then _mode=600; else _mode=644; fi
    cp "/root/.ssh/$_name" "$_dir/$_name" 2>/dev/null || continue
    chmod "$_mode" "$_dir/$_name" 2>/dev/null || true
    chown "$_uid:$_gid" "$_dir/$_name" 2>/dev/null || true
  done
}
setup_shared_ssh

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

# ---- статусы Codex: notify в ~/.codex/config.toml ----
# Codex вызывает команду по завершении хода и передаёт JSON последним аргументом;
# agentport-status читает только $1, поэтому лишний аргумент не мешает.
setup_codex_notify() {
  _cfg=/root/.codex/config.toml
  mkdir -p /root/.codex 2>/dev/null || return 0
  if [ -f "$_cfg" ] && grep -q '^[[:space:]]*notify[[:space:]]*=' "$_cfg"; then
    return 0
  fi
  _tmp="$(mktemp)"
  printf 'notify = ["agentport-status", "done"]\n' > "$_tmp"
  if [ -f "$_cfg" ]; then
    cat "$_cfg" >> "$_tmp" 2>/dev/null || { rm -f "$_tmp"; return 0; }
  fi
  mv "$_tmp" "$_cfg"
}
setup_codex_notify

# ---- Web Push: VAPID-ключи (один раз, в agenthome) ----
setup_push_keys() {
  if [ -s /root/.agentport/vapid.json ]; then
    return 0
  fi
  if [ ! -d /opt/push/node_modules/web-push ]; then
    return 0
  fi
  mkdir -p /root/.agentport || return 0
  if node -e "const w=require('/opt/push/node_modules/web-push'); process.stdout.write(JSON.stringify(w.generateVAPIDKeys()))" > /root/.agentport/vapid.json 2>/dev/null; then
    chmod 600 /root/.agentport/vapid.json 2>/dev/null || true
  else
    rm -f /root/.agentport/vapid.json
  fi
}
setup_push_keys

# Общий tmux-сервер должен жить в shell: здесь у panes полный набор монтирований
# (sessions/git/projects, launcher), а DSH/Hermes/VS Code подключаются к сокету.
tmux start-server >/dev/null 2>&1 || true

# ---- авто-восстановление сессий после рестарта ----
# Поднимает сохранённый набор сессий и запускает агентов с resume-командами.
# Отключить: AGENTPORT_AUTO_RESTORE=0.
if [ "${AGENTPORT_AUTO_RESTORE:-1}" != "0" ]; then
  ( sleep 3; curl -fsS -m 20 -X POST http://127.0.0.1:8092/api/sessions/restore >/dev/null 2>&1 || true ) &
fi

# -a: ttyd передаёт ?arg=<tool> в agent-launcher
exec ttyd -W -p 7681 -a \
  -t scrollback=10000 \
  -t fontSize=15 \
  -t fontFamily='JetBrains Mono,Menlo,Monaco,DejaVu Sans Mono,monospace' \
  -t 'theme={"background":"#1d1d22","foreground":"#f6f7f9","cursor":"#93c84f","cursorAccent":"#1d1d22","selectionBackground":"#3d3d45"}' \
  -t rendererType=webgl \
  /usr/local/bin/agent-launcher
