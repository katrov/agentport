#!/bin/sh
# Устанавливает Hermes CLI/web (только для hermes-варианта shell-образа).
set -eu
curl -fsSL https://raw.githubusercontent.com/NousResearch/hermes-agent/main/scripts/install.sh \
  | bash -s -- --non-interactive --skip-browser --skip-computer-use
rm -rf /root/.cache/uv /root/.cache/pip /tmp/* 2>/dev/null || true
