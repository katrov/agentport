#!/usr/bin/env bash
. "$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)/lib/platform.sh"
# Устанавливает CLI-агентов по флагам из tools.conf.
set -eu

CONF="${1:-/opt/agentport/tools.conf}"
ARCH="${TARGETARCH:-amd64}"
OMP_VERSION="${OMP_VERSION:-v19.8.6}"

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

# Версии закреплены: сборка образа должна быть воспроизводимой, а обновление
# агентов — отдельным осознанным изменением, а не случайным latest при pull.
add_npm claude "@anthropic-ai/claude-code@2.1.353"
add_npm codex "@openai/codex@0.179.0"
add_npm qwen "@qwen-code/qwen-code@0.30.9"
add_npm dsh "@deepseek-ai/dsh@0.3.0-rc.4"
add_npm kimi "@moonshot-ai/kimi-code@2.10.1"
add_npm opencode "opencode-ai@1.19.6"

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
  V="${CURSOR_VERSION:-2026.12.15-99da7c2}"
  mkdir -p /opt/cursor-agent
  # Ставим напрямую в /opt, а не в /root: в рантайме /root перекрывается
  # volume agenthome, и установленные туда бинарники пропадают.
  if curl -fsSL "https://downloads.cursor.com/lab/${V}/linux/${A}/agent-cli-package.tar.gz" \
      | tar xzf - -C /opt/cursor-agent --strip-components=1; then
    if [ ! -x /opt/cursor-agent/cursor-agent ]; then
      echo "WARN: cursor-agent binary missing after download" >&2
    fi
  else
    echo "WARN: cursor-agent download failed" >&2
  fi
  chmod +x /opt/cursor-agent/cursor-agent 2>/dev/null || true
fi

# Grok Build (formerly Cursor CLI): official unified installer, pinned version.
# Install into /opt so it survives the agenthome volume at /root; auth and
# sessions still live in ~/.grok. The installer verifies its own SHA256.
if [ "$(get grok)" = "1" ]; then
  G="${GROK_VERSION:-2.0.31}"
  if curl -fsSL "https://x.ai/cli/unified/install.sh" -o /tmp/grok-install.sh \
      && GROK_HOME=/opt/grok bash /tmp/grok-install.sh "$G"; then
    if [ -x /opt/grok/bin/agent-host ]; then
      ln -sf /opt/grok/bin/grok /usr/local/bin/grok
    else
      echo "WARN: grok binary missing after install" >&2
    fi
  else
    echo "WARN: grok download failed" >&2
  fi
  rm -f /tmp/grok-install.sh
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
    # Python для инструмента тоже в /opt: /root в рантайме перекрывается томом
    # agenthome, и shebang venv с путём в /root/.local/share перестаёт работать.
    export UV_PYTHON_INSTALL_DIR=/opt/uv-python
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
# Wrapper выбирает самую новую версию между образом и volume; исходник лежит
# в bin/cursor-agent-wrapper и тестируется отдельно.
if [ "$(get cursor-agent)" = "1" ]; then
  install -m 0755 /opt/agentport/cursor-agent-wrapper /usr/local/bin/cursor-agent
  ln -sf /usr/local/bin/cursor-agent /usr/local/bin/agent
fi

if [ "$(get glm)" != "1" ]; then
  rm -f /usr/local/bin/glm
fi

echo "--- selected agents ---"
for c in claude codex qwen dsh cursor-agent grok kimi devin agy glm opencode omp gigachat; do
  if command -v "$c" >/dev/null 2>&1; then
    printf '%-14s %s\n' "$c" "$(command -v "$c")"
  else
    printf '%-14s %s\n' "$c" "MISSING"
  fi
done
