#!/bin/sh
# Устанавливает CLI-агентов по флагам из tools.conf.
set -eu

CONF="${1:-/opt/agentport/tools.conf}"
ARCH="${TARGETARCH:-amd64}"
OMP_VERSION="${OMP_VERSION:-v19.4.7}"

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


if [ "$(get omp)" = "1" ]; then
  case "$ARCH" in
    arm64) OMP_ARCH=arm64 ;;
    *)     OMP_ARCH=x64 ;;
  esac
  OMP_URL="https://github.com/can1357/oh-my-pi/releases/download/${OMP_VERSION}/omp-linux-${OMP_ARCH}"
  echo "Installing oh-my-pi ${OMP_VERSION} (${OMP_ARCH})"
  if curl -fL --retry 3 --retry-delay 2 "$OMP_URL" -o /usr/local/bin/omp; then
    chmod +x /usr/local/bin/omp
    OMP_SUMS="$(curl -fsSL "https://github.com/can1357/oh-my-pi/releases/download/${OMP_VERSION}/SHA256SUMS.txt" || true)"
    OMP_SUM="$(printf '%s\n' "$OMP_SUMS" | awk -v f="omp-linux-${OMP_ARCH}" '$2==f {print $1}')"
    if [ -n "$OMP_SUM" ]; then
      printf '%s  %s\n' "$OMP_SUM" /usr/local/bin/omp | sha256sum -c - \
        || { echo "WARN: oh-my-pi checksum mismatch" >&2; rm -f /usr/local/bin/omp; }
    fi
  else
    echo "WARN: oh-my-pi download failed" >&2
    rm -f /usr/local/bin/omp
  fi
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
for c in claude codex qwen dsh cursor-agent kimi devin agy glm opencode omp hermes; do
  if command -v "$c" >/dev/null 2>&1; then
    printf '%-14s %s\n' "$c" "$(command -v "$c")"
  else
    printf '%-14s %s\n' "$c" "MISSING"
  fi
done
