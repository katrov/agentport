#!/bin/sh
# Устанавливает CLI-агентов по флагам из tools.conf.
set -eu

CONF="${1:-/opt/agentport/tools.conf}"
ARCH="${TARGETARCH:-amd64}"

get() {
  v="$(sed -n "s/^[[:space:]]*$1[[:space:]]*=[[:space:]]*\([01]\)[[:space:]]*$/\1/p" "$CONF" 2>/dev/null | tail -1)"
  if [ -n "$v" ]; then printf '%s' "$v"; else printf '1'; fi
}

NPM=""
add_npm() {
  if [ "$(get "$1")" = "1" ]; then
    NPM="$NPM $2"
  fi
}

add_npm claude "@anthropic-ai/claude-code"
add_npm codex "@openai/codex"
add_npm qwen "@qwen-code/qwen-code"
add_npm dsh "@deepseek-ai/dsh@latest"
add_npm kimi "@moonshot-ai/kimi-code"
add_npm opencode "opencode-ai"

if [ -n "$NPM" ]; then
  # shellcheck disable=SC2086
  npm i -g --no-fund --no-audit $NPM
fi

if [ "$(get cursor-agent)" = "1" ]; then
  if ! curl -fsSL https://cursor.com/install | bash; then
    case "$ARCH" in
      arm64) A=arm64 ;;
      *)     A=x64 ;;
    esac
    V="${CURSOR_VERSION:-2026.04.08-a41fba1}"
    mkdir -p /opt/cursor-agent
    curl -fsSL "https://downloads.cursor.com/lab/${V}/linux/${A}/agent-cli-package.tar.gz" \
      | tar xzf - -C /opt/cursor-agent --strip-components=1
    chmod +x /opt/cursor-agent/cursor-agent
    ln -sf /opt/cursor-agent/cursor-agent /usr/local/bin/cursor-agent
  fi
fi

if [ "$(get devin)" = "1" ]; then
  curl -fsSL https://cli.devin.ai/install.sh | bash || echo "WARN: devin installer failed" >&2
fi

if [ "$(get agy)" = "1" ]; then
  curl -fsSL https://antigravity.google/cli/install.sh | bash || echo "WARN: antigravity installer failed" >&2
fi

mv /root/.local/bin/* /usr/local/bin/ 2>/dev/null || true

if [ "$(get hermes)" = "1" ]; then
  curl -fsSL https://raw.githubusercontent.com/NousResearch/hermes-agent/main/scripts/install.sh \
    | bash -s -- --non-interactive --skip-browser --skip-computer-use
  rm -rf /root/.cache/uv /root/.cache/pip /tmp/* 2>/dev/null || true
fi

if [ "$(get glm)" != "1" ]; then
  rm -f /usr/local/bin/glm
fi

echo "--- selected agents ---"
for c in claude codex qwen dsh cursor-agent kimi devin agy glm opencode hermes; do
  if command -v "$c" >/dev/null 2>&1; then
    printf '%-14s %s\n' "$c" "$(command -v "$c")"
  else
    printf '%-14s %s\n' "$c" "MISSING"
  fi
done
