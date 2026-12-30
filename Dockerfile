# Базовый слой: ОС, node, python, ttyd, tmux, git, gh/glab, плагины, push.
FROM node:26-bookworm-slim@sha256:4a5807762790d6e489c993634938788d597859e636be4c5219f4f3690119ba2f AS base

# Глобальные npm-пакеты доступны скриптам агентов через NODE_PATH.
# Playwright и его MCP-сервер подключаются к общему браузеру по CDP,
# собственные браузеры не скачиваются.
ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    HOME=/root \
    PATH="/usr/local/bin:/root/.local/bin:${PATH}" \
    OPENVSCODE_SERVER_ROOT=/opt/openvscode-server \
    NODE_PATH=/usr/local/lib/node_modules \
    PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 \
    PLAYWRIGHT_MCP_CDP_ENDPOINT=http://127.0.0.1:9222

RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    apt-get update && apt-get install -y --no-install-recommends \
      git curl ca-certificates ripgrep jq less nano sudo procps \
      openssh-client python3 python3-pip python3-venv unzip xz-utils \
      bash-completion tini locales acl openssh-server libatomic1

# Корневой CA Минцифры — для API GigaChat (Sber)
RUN curl -fsSLk https://gu-st.ru/content/lending/russian_trusted_root_ca_pem.crt \
      -o /usr/local/share/ca-certificates/russian_trusted_root_ca.crt \
  && update-ca-certificates

# ttyd — веб-терминал, бинарник под архитектуру сервера
ARG TARGETARCH
RUN case "$TARGETARCH" in \
      amd64) A=x86_64 ;; \
      arm64) A=aarch64 ;; \
      *)     A=arm ;; \
    esac \
 && curl -fsSL -o /usr/local/bin/ttyd \
      "https://github.com/tsl0922/ttyd/releases/download/1.7.7/ttyd.$A" \
 && case "$TARGETARCH" in \
      amd64) SHA=8a217c968aba172e0dbf3f34447218dc015bc4d5e59bf51db2f2cd12b7be4f55 ;; \
      arm64) SHA=b38acadd89d1d396a0f5649aa52c539edbad07f4bc7348b27b4f4b7219dd4165 ;; \
      *)     SHA="" ;; \
    esac \
 && if [ -n "$SHA" ]; then printf '%s  %s\n' "$SHA" /usr/local/bin/ttyd | sha256sum -c -; fi \
 && chmod +x /usr/local/bin/ttyd

# OpenVSCode Server — VS Code работает в том же образе, что и агенты:
# общий HOME с логинами CLI, общий /workspace и общий network namespace.
ARG OPENVSCODE_VERSION=1.109.5
RUN --mount=type=cache,target=/root/.cache/agentport \
    set -eux; \
    case "${TARGETARCH:-amd64}" in \
      arm64) A=arm64 ;; \
      *)     A=x64 ;; \
    esac; \
    f="/root/.cache/agentport/openvscode-server-v${OPENVSCODE_VERSION}-linux-${A}.tar.gz"; \
    [ -f "$f" ] || curl -fsSL \
      "https://github.com/gitpod-io/openvscode-server/releases/download/openvscode-server-v${OPENVSCODE_VERSION}/openvscode-server-v${OPENVSCODE_VERSION}-linux-${A}.tar.gz" \
      -o "$f"; \
    mkdir -p /opt/openvscode-server /home/openvscode-server; \
    tar xzf "$f" -C /opt/openvscode-server --strip-components=1; \
    test -x /opt/openvscode-server/bin/openvscode-server; \
    ln -sf /opt/openvscode-server/bin/openvscode-server /usr/local/bin/openvscode-server; \
    ln -sf /opt/openvscode-server/bin/remote-cli/openvscode-server /usr/local/bin/code

# инструменты для работы агентов
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    sed -i 's|URIs: http://|URIs: https://|g' /etc/apt/sources.list.d/*.sources 2>/dev/null || true; \
    sed -i 's|http://deb.debian.org|https://deb.debian.org|g; s|http://security.debian.org|https://security.debian.org|g' /etc/apt/sources.list 2>/dev/null || true; \
    apt-get update && apt-get install -y --no-install-recommends \
      build-essential pkg-config cmake ninja-build libevent-dev libncurses-dev bison \
      vim wget tree htop zip fzf sqlite3 git-lfs

# tmux 3.8a: synchronized output (DECSET 2026) избавляет TUI от мерцания
# и «прыгающего» курсора в Cursor/Claude-агентах; Debian bookworm даёт 3.3a.
ARG TMUX_VERSION=3.8a
ARG TMUX_SHA256=fabf29af2d69e2760f3d07aed912f281907290a25ec4459e31e4b8cff154d0c9
RUN --mount=type=cache,target=/root/.cache/agentport \
    set -eux; \
    f="/root/.cache/agentport/tmux-${TMUX_VERSION}.tar.gz"; \
    [ -f "$f" ] || curl -fsSL "https://github.com/tmux/tmux/releases/download/${TMUX_VERSION}/tmux-${TMUX_VERSION}.tar.gz" -o "$f"; \
    printf '%s  %s\n' "$TMUX_SHA256" "$f" | sha256sum -c -; \
    rm -rf /tmp/tmux-build; mkdir -p /tmp/tmux-build; \
    tar xzf "$f" -C /tmp/tmux-build --strip-components=1; \
    cd /tmp/tmux-build; \
    ./configure --prefix=/usr/local; \
    make -j"$(nproc)"; \
    make install; \
    rm -rf /tmp/tmux-build; \
    /usr/local/bin/tmux -V | grep -q "tmux ${TMUX_VERSION}"

# ble.sh — подсветка/автодополнение/история для bash
ARG BLE_VERSION=0.4.0-devel3
RUN --mount=type=cache,target=/root/.cache/agentport \
    set -eux; \
    f="/root/.cache/agentport/ble-${BLE_VERSION}.tar.xz"; \
    [ -f "$f" ] || curl -fsSL "https://github.com/akinomyoga/ble.sh/releases/download/v${BLE_VERSION}/ble-${BLE_VERSION}.tar.xz" -o "$f"; \
    mkdir -p /usr/share/blesh; \
    tar xJf "$f" -C /usr/share/blesh --strip-components=1; \
    test -f /usr/share/blesh/ble.sh

# GitHub CLI — версия закреплена, скачивание кешируется
ARG GH_VERSION=2.108.0
RUN --mount=type=cache,target=/root/.cache/agentport \
    set -eux; \
    case "${TARGETARCH:-amd64}" in arm64) A=arm64 ;; *) A=amd64 ;; esac; \
    f="/root/.cache/agentport/gh-${GH_VERSION}-${A}.tgz"; \
    [ -f "$f" ] || curl -fsSL "https://github.com/cli/cli/releases/download/v${GH_VERSION}/gh_${GH_VERSION}_linux_${A}.tar.gz" -o "$f"; \
    sum="$(curl -fsSL "https://github.com/cli/cli/releases/download/v${GH_VERSION}/gh_${GH_VERSION}_checksums.txt" | awk -v f="gh_${GH_VERSION}_linux_${A}.tar.gz" '$2 == f {print $1}')"; \
    [ -n "$sum" ] || { echo "WARN: gh checksum not found" >&2; exit 1; }; \
    printf '%s  %s\n' "$sum" "$f" | sha256sum -c -; \
    tar xzf "$f" -C /tmp; \
    install -m 0755 "/tmp/gh_${GH_VERSION}_linux_${A}/bin/gh" /usr/local/bin/gh; \
    rm -rf "/tmp/gh_${GH_VERSION}_linux_${A}"

# GitLab CLI — версия закреплена, скачивание кешируется
ARG GLAB_VERSION=1.140.0
RUN --mount=type=cache,target=/root/.cache/agentport \
    set -eux; \
    case "${TARGETARCH:-amd64}" in arm64) A=arm64 ;; *) A=amd64 ;; esac; \
    f="/root/.cache/agentport/glab-${GLAB_VERSION}-${A}.tgz"; \
    [ -f "$f" ] || curl -fsSL "https://gitlab.com/api/v4/projects/gitlab-org%2Fcli/packages/generic/glab/${GLAB_VERSION}/glab_${GLAB_VERSION}_linux_${A}.tar.gz" -o "$f"; \
    tar xzf "$f" -C /tmp; \
    install -m 0755 /tmp/bin/glab /usr/local/bin/glab; \
    rm -rf /tmp/bin

# yq — YAML/JSON-процессор, версия закреплена, скачивание кешируется
ARG YQ_VERSION=v4.55.1
ARG YQ_SHA256_AMD64=6e92be74575f4a03255b0aff9f7fcba37071a26c955387d4f62ca21ed4e190e9
ARG YQ_SHA256_ARM64=69d0349df0e6b6bcedc7261d4672c09169505fbbbce277e4a20dcec8ee7580e9
RUN --mount=type=cache,target=/root/.cache/agentport \
    set -eux; \
    case "${TARGETARCH:-amd64}" in \
      arm64) A=arm64; SHA="$YQ_SHA256_ARM64" ;; \
      *)     A=amd64; SHA="$YQ_SHA256_AMD64" ;; \
    esac; \
    f="/root/.cache/agentport/yq-${YQ_VERSION}-${A}"; \
    [ -f "$f" ] || curl -fsSL \
      "https://github.com/mikefarah/yq/releases/download/${YQ_VERSION}/yq_linux_${A}" \
      -o "$f"; \
    printf '%s  %s\n' "$SHA" "$f" | sha256sum -c -; \
    install -m 0755 "$f" /usr/local/bin/yq

# Редакторы для терминала: neovim, helix, micro — лёгкая альтернатива
# VS Code прямо в общем терминале. Версии закреплены, скачивание кешируется.
ARG NVIM_VERSION=v0.13.0
ARG NVIM_SHA256_AMD64=c5729f72f4e1928b5a986237f6b9e0751471724734389c3d6110dab857a805a0
ARG NVIM_SHA256_ARM64=2b7008f7f7dbf794b5d9e9a21422d629b4e46df98954b67eca1e0700c21f98b8
RUN --mount=type=cache,target=/root/.cache/agentport \
    set -eux; \
    case "${TARGETARCH:-amd64}" in \
      arm64) A=arm64; SHA="$NVIM_SHA256_ARM64" ;; \
      *)     A=x86_64; SHA="$NVIM_SHA256_AMD64" ;; \
    esac; \
    f="/root/.cache/agentport/nvim-${NVIM_VERSION}-linux-${A}.tar.gz"; \
    [ -f "$f" ] || curl -fsSL \
      "https://github.com/neovim/neovim/releases/download/${NVIM_VERSION}/nvim-linux-${A}.tar.gz" \
      -o "$f"; \
    printf '%s  %s\n' "$SHA" "$f" | sha256sum -c -; \
    mkdir -p /opt/nvim; \
    tar xzf "$f" -C /opt/nvim --strip-components=1; \
    test -x /opt/nvim/bin/nvim; \
    ln -sf /opt/nvim/bin/nvim /usr/local/bin/nvim

# Helix: LSP/DAP встроены, конфиг в TOML. Runtime нужен для грамматик/тем.
ARG HELIX_VERSION=25.07.1
ARG HELIX_SHA256_AMD64=3f08e63ecd388fff657ad39722f88bb03dcf326f1f2da2700d99e1dc40ab2e8b
ARG HELIX_SHA256_ARM64=ce23fa8d395e633e3e54c052012f11965d91d8d5c2bfa659685f50430b4f8175
RUN --mount=type=cache,target=/root/.cache/agentport \
    set -eux; \
    case "${TARGETARCH:-amd64}" in \
      arm64) A=aarch64; SHA="$HELIX_SHA256_ARM64" ;; \
      *)     A=x86_64; SHA="$HELIX_SHA256_AMD64" ;; \
    esac; \
    f="/root/.cache/agentport/helix-${HELIX_VERSION}-${A}-linux.tar.xz"; \
    [ -f "$f" ] || curl -fsSL \
      "https://github.com/helix-editor/helix/releases/download/${HELIX_VERSION}/helix-${HELIX_VERSION}-${A}-linux.tar.xz" \
      -o "$f"; \
    printf '%s  %s\n' "$SHA" "$f" | sha256sum -c -; \
    mkdir -p /opt/helix; \
    tar xJf "$f" -C /opt/helix --strip-components=1; \
    test -x /opt/helix/hx; \
    test -d /opt/helix/runtime; \
    ln -sf /opt/helix/hx /usr/local/bin/hx
ENV HELIX_RUNTIME=/opt/helix/runtime

# Micro: простой редактор с привычными Ctrl-хоткеями, один Go-бинарник.
ARG MICRO_VERSION=2.0.15
ARG MICRO_SHA256_AMD64=267d238eac1e26ed053d13d4d48bd421b87f9eb538b604f0b2f74a85598b6cc2
ARG MICRO_SHA256_ARM64=5ca127857bf5500be3879f1a70b27556e737a49da04a1be5334de9e8e8781ad9
RUN --mount=type=cache,target=/root/.cache/agentport \
    set -eux; \
    case "${TARGETARCH:-amd64}" in \
      arm64) fname="linux-arm64"; SHA="$MICRO_SHA256_ARM64" ;; \
      *)     fname="linux64-static"; SHA="$MICRO_SHA256_AMD64" ;; \
    esac; \
    f="/root/.cache/agentport/micro-${MICRO_VERSION}-${fname}.tar.gz"; \
    [ -f "$f" ] || curl -fsSL \
      "https://github.com/micro-editor/micro/releases/download/v${MICRO_VERSION}/micro-${MICRO_VERSION}-${fname}.tar.gz" \
      -o "$f"; \
    printf '%s  %s\n' "$SHA" "$f" | sha256sum -c -; \
    mkdir -p /tmp/micro-extract; \
    tar xzf "$f" -C /tmp/micro-extract --strip-components=1; \
    install -m 0755 /tmp/micro-extract/micro /usr/local/bin/micro; \
    rm -rf /tmp/micro-extract

# LSP-серверы и форматеры/линтеры для nvim/helix/micro (код и стили).
# Серверы ищутся в PATH; версии обновляются вместе с пересборкой образа.
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    apt-get update && apt-get install -y --no-install-recommends shellcheck
RUN --mount=type=cache,target=/root/.npm \
    npm install -g --no-fund --no-audit \
      pyright typescript-language-server bash-language-server yaml-language-server \
      vscode-langservers-extracted dockerfile-language-server-nodejs prettier
RUN --mount=type=cache,target=/root/.cache/pip \
    pip3 install --no-cache-dir --break-system-packages ruff yamllint

# tmux-resurrect + tmux-continuum — автосейв и восстановление сессий/скроллбека
RUN set -eux; \
    mkdir -p /opt/tmux-plugins; \
    git clone --depth 1 --branch v4.0.0 https://github.com/tmux-plugins/tmux-resurrect /opt/tmux-plugins/tmux-resurrect; \
    git clone --depth 1 --branch v3.1.0 https://github.com/tmux-plugins/tmux-continuum /opt/tmux-plugins/tmux-continuum

# Web Push: пакет web-push + отправитель уведомлений
RUN --mount=type=cache,target=/root/.npm \
    set -eux; \
    mkdir -p /opt/push; \
    cd /opt/push; \
    npm init -y >/dev/null 2>&1; \
    npm i --no-fund --no-audit web-push@4.0.0 >/dev/null 2>&1
COPY scripts/push-sender.js /opt/push/send.js
COPY bin/agentport /usr/local/bin/agentport
RUN chmod +x /usr/local/bin/agentport
COPY bin/agentport-env /usr/local/bin/agentport-env
RUN chmod +x /usr/local/bin/agentport-env

# Figma MCP для глобального доверенного сервиса figma-developer-mcp.
# Версия закреплена; бинарник доступен сервису и агентам, но FIGMA_API_KEY
# в агентские контейнеры не попадает: его читает только отдельный сервис.
ARG FIGMA_MCP_VERSION=0.13.2
RUN --mount=type=cache,target=/root/.npm \
    set -eux; \
    npm install -g --no-fund --no-audit "figma-developer-mcp@${FIGMA_MCP_VERSION}"; \
    figma-developer-mcp --version

# Что ставить — в tools.conf (1 — да, 0 — пропустить)
COPY tools.conf* /opt/agentport/
RUN [ -f /opt/agentport/tools.conf ] || cp /opt/agentport/tools.conf.example /opt/agentport/tools.conf
COPY scripts/install-agents.sh /opt/agentport/install-agents.sh
COPY bin/cursor-agent-wrapper /opt/agentport/cursor-agent-wrapper
COPY scripts/lib /opt/agentport/lib
COPY glm /usr/local/bin/glm
RUN chmod +x /opt/agentport/install-agents.sh

COPY shell/profile.sh /etc/profile.d/agentport.sh
COPY shell /etc/agentport/shell
COPY bin/open-url /usr/local/bin/open-url
COPY bin/agentport-status /usr/local/bin/agentport-status
COPY scripts/agentport-browser.js /usr/local/bin/agentport-browser
COPY shell/skills /etc/agentport/skills
COPY ssh/sshd_config /etc/ssh/sshd_config.d/agentport.conf
COPY agent-launcher /usr/local/bin/agent-launcher
COPY entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/open-url /usr/local/bin/agentport-status /usr/local/bin/agentport-browser \
      /usr/local/bin/agent-launcher /usr/local/bin/entrypoint.sh \
 && ln -sf /usr/local/bin/open-url /usr/local/bin/xdg-open

WORKDIR /workspace
EXPOSE 7681

# shell: все выбранные агенты, БЕЗ hermes
FROM base AS shell
ARG TARGETARCH
ARG CURSOR_VERSION=2026.12.15-99da7c2
ARG GROK_VERSION=2.0.31
RUN --mount=type=cache,target=/root/.npm \
    --mount=type=cache,target=/root/.cache/pip \
    --mount=type=cache,target=/root/.cache/uv \
    CURSOR_VERSION="$CURSOR_VERSION" TARGETARCH="$TARGETARCH" GROK_VERSION="$GROK_VERSION" \
    bash /opt/agentport/install-agents.sh /opt/agentport/tools.conf
ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/bin/entrypoint.sh"]

# hermes-вариант: shell + hermes CLI/web (только если включён)
FROM shell AS hermes
COPY scripts/install-hermes.sh /opt/agentport/install-hermes.sh
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=cache,target=/root/.cache/pip \
    sh /opt/agentport/install-hermes.sh

# цель по умолчанию — обычный shell (без hermes)
FROM shell AS final
