#!/usr/bin/env bash
. "$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)/lib/platform.sh"
# Устанавливает CLI-агентов по флагам из tools.conf.
set -eu

CONF="${1:-/opt/agentport/tools.conf}"
ARCH="${TARGETARCH:-amd64}"
OMP_VERSION="${OMP_VERSION:-v19.4.7}"

get() {
  v="$(sed -n "s/^[[:space:]]*$1[[:space:]]*=[[:space:]]*\([01]\)[[:space:]]*$/\1/p" "$CONF" 2>/dev/null | tail -1)"
  if [ -n "$v" ]; then printf '%s' "$v"; else printf '1'; fi
}

# Глобальные npm-пакеты (доступны агентам и терминалу) — список через пробел.
get_npm_packages() {
  sed -n 's/^[[:space:]]*npm_packages[[:space:]]*=[[:space:]]*//p' "$CONF" 2>/dev/null | tail -1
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

# Дополнительные глобальные npm-пакеты из tools.conf (revdeck, open-code-review,
# пользовательские). Ставятся в образ shell → доступны агентам и терминалу.
EXTRA_NPM="$(get_npm_packages)"
if [ -n "$EXTRA_NPM" ]; then
  # shellcheck disable=SC2086
  npm i -g --no-fund --no-audit $EXTRA_NPM || echo "WARN: npm packages install failed" >&2
fi

if [ "$(get cursor-agent)" = "1" ]; then
  case "$ARCH" in
    arm64) A=arm64 ;;
    *)     A=x64 ;;
  esac
  V="${CURSOR_VERSION:-2026.04.08-a41fba1}"
  mkdir -p /opt/cursor-agent
  # Ставим напрямую в /opt, а не в /root: в рантайме /root перекрывается
  # volume agenthome, и установленные туда бинарники пропадают.
  if ! curl -fsSL "https://downloads.cursor.com/lab/${V}/linux/${A}/agent-cli-package.tar.gz" \
      | tar xzf - -C /opt/cursor-agent --strip-components=1; then
    echo "WARN: cursor-agent download failed" >&2
  fi
  chmod +x /opt/cursor-agent/cursor-agent 2>/dev/null || true
fi

if [ "$(get devin)" = "1" ]; then
  curl -fsSL https://cli.devin.ai/install.sh | bash || echo "WARN: devin installer failed" >&2
fi

if [ "$(get agy)" = "1" ]; then
  curl -fsSL https://antigravity.google/cli/install.sh | bash || echo "WARN: antigravity installer failed" >&2
fi


if [ "$(get gigachat)" = "1" ]; then
  echo "Installing GigaChat CLI (Python 3.13 via uv)"
  if ! command -v uv >/dev/null 2>&1 && [ ! -x /root/.local/bin/uv ]; then
    curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1 || true
  fi
  UV_BIN="$(command -v uv 2>/dev/null || echo /root/.local/bin/uv)"
  if [ -x "$UV_BIN" ]; then
    # Инструменты uv кладём в /opt (не в /root): volume agenthome перекрывает
    # /root в рантайме, и shim с путём в /root/.local/share перестаёт работать.
    export UV_TOOL_DIR=/opt/uv-tools
    export UV_TOOL_BIN_DIR=/opt/uv-tools/bin
    mkdir -p "$UV_TOOL_BIN_DIR"
    "$UV_BIN" python install 3.13 || echo "WARN: uv python 3.13 install failed" >&2
    "$UV_BIN" tool install --force --python 3.13 gigachat-cli \
      || echo "WARN: gigachat-cli install failed" >&2
    if [ -x "$UV_TOOL_BIN_DIR/gigachat" ]; then
      ln -sf "$UV_TOOL_BIN_DIR/gigachat" /usr/local/bin/gigachat
    fi
  else
    echo "WARN: uv not found — GigaChat CLI skipped" >&2
  fi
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
      printf '%s  %s\n' "$OMP_SUM" /usr/local/bin/omp | agentport_sha256 -c - \
        || { echo "WARN: oh-my-pi checksum mismatch" >&2; rm -f /usr/local/bin/omp; }
    fi
  else
    echo "WARN: oh-my-pi download failed" >&2
    rm -f /usr/local/bin/omp
  fi
fi

mv /root/.local/bin/* /usr/local/bin/ 2>/dev/null || true

# Cursor CLI кладёт версии в /root, который в рантайме перекрывается volume.
# Ставим обёртку, выбирающую последнюю реально установленную версию, чтобы
# команда не ломалась после обновления образа со старым volume agenthome.
if [ "$(get cursor-agent)" = "1" ]; then
  cat > /usr/local/bin/cursor-agent <<'CURSOR_CMD'
#!/bin/sh
versions=/root/.local/share/cursor-agent/versions
if [ -d "$versions" ]; then
  for v in $(ls -1 "$versions" 2>/dev/null | grep -v '^\.' | sort -Vr); do
    bin="$versions/$v/cursor-agent"
    if [ -x "$bin" ]; then
      exec "$bin" "$@"
    fi
  done
fi
if [ -x /opt/cursor-agent/cursor-agent ]; then
  exec /opt/cursor-agent/cursor-agent "$@"
fi
echo "cursor-agent: installed binary not found" >&2
exit 127
CURSOR_CMD
  chmod +x /usr/local/bin/cursor-agent
  ln -sf /usr/local/bin/cursor-agent /usr/local/bin/agent
fi

if [ "$(get glm)" != "1" ]; then
  rm -f /usr/local/bin/glm
fi

echo "--- selected agents ---"
for c in claude codex qwen dsh cursor-agent kimi devin agy glm opencode omp gigachat; do
  if command -v "$c" >/dev/null 2>&1; then
    printf '%-14s %s\n' "$c" "$(command -v "$c")"
  else
    printf '%-14s %s\n' "$c" "MISSING"
  fi
done
