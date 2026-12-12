FROM node:24-bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    HOME=/root

RUN apt-get update && apt-get install -y --no-install-recommends \
      tmux git curl ca-certificates ripgrep jq less nano sudo procps \
      openssh-client python3 python3-pip python3-venv unzip xz-utils \
      bash-completion tini locales acl openssh-server \
 && rm -rf /var/lib/apt/lists/*

# ttyd — веб-терминал, бинарник под архитектуру сервера
ARG TARGETARCH
RUN case "$TARGETARCH" in \
      amd64) A=x86_64 ;; \
      arm64) A=aarch64 ;; \
      *)     A=arm ;; \
    esac \
 && curl -fsSL -o /usr/local/bin/ttyd \
      "https://github.com/tsl0922/ttyd/releases/download/1.7.7/ttyd.$A" \
 && chmod +x /usr/local/bin/ttyd

# Docker CLI + compose — нужны power-сервису для env-редактора
ARG DOCKER_VERSION=27.5.1
ARG COMPOSE_VERSION=2.32.4
RUN set -eux; \
    case "$TARGETARCH" in \
      amd64) A=x86_64 ;; \
      arm64) A=aarch64 ;; \
      *)     A=x86_64 ;; \
    esac; \
    curl -fsSL "https://download.docker.com/linux/static/stable/${A}/docker-${DOCKER_VERSION}.tgz" \
      | tar -xz --strip-components=1 -C /usr/local/bin docker/docker; \
    mkdir -p /usr/local/lib/docker/cli-plugins; \
    curl -fsSL -o /usr/local/lib/docker/cli-plugins/docker-compose \
      "https://github.com/docker/compose/releases/download/v${COMPOSE_VERSION}/docker-compose-linux-${A}"; \
    chmod +x /usr/local/lib/docker/cli-plugins/docker-compose; \
    docker --version; docker compose version

# инструменты для работы агентов
RUN sed -i 's|URIs: http://|URIs: https://|g' /etc/apt/sources.list.d/*.sources 2>/dev/null || true; \
    sed -i 's|http://deb.debian.org|https://deb.debian.org|g; s|http://security.debian.org|https://security.debian.org|g' /etc/apt/sources.list 2>/dev/null || true; \
    apt-get update && apt-get install -y --no-install-recommends \
      build-essential pkg-config vim wget tree htop zip fzf sqlite3 git-lfs \
 && rm -rf /var/lib/apt/lists/*

# GitHub CLI — PR, issues, релизы
RUN set -eux; \
    case "${TARGETARCH:-amd64}" in \
      arm64) A=arm64 ;; \
      *)     A=amd64 ;; \
    esac; \
    V="$(curl -fsSL https://api.github.com/repos/cli/cli/releases/latest | jq -r .tag_name | sed 's/^v//')"; \
    curl -fsSL "https://github.com/cli/cli/releases/download/v${V}/gh_${V}_linux_${A}.tar.gz" -o /tmp/gh.tgz; \
    tar xzf /tmp/gh.tgz -C /tmp; \
    install -m 0755 "/tmp/gh_${V}_linux_${A}/bin/gh" /usr/local/bin/gh; \
    rm -rf /tmp/gh.tgz "/tmp/gh_${V}_linux_${A}"

# GitLab CLI — MR, issues, pipelines
RUN set -eux; \
    case "${TARGETARCH:-amd64}" in \
      arm64) A=arm64 ;; \
      *)     A=amd64 ;; \
    esac; \
    V="$(curl -fsSL 'https://gitlab.com/api/v4/projects/34675721/releases?per_page=1' | jq -r '.[0].tag_name' | sed 's/^v//')"; \
    curl -fsSL "https://gitlab.com/api/v4/projects/gitlab-org%2Fcli/packages/generic/glab/${V}/glab_${V}_linux_${A}.tar.gz" -o /tmp/glab.tgz; \
    tar xzf /tmp/glab.tgz -C /tmp; \
    install -m 0755 /tmp/bin/glab /usr/local/bin/glab; \
    rm -rf /tmp/glab.tgz /tmp/bin

# tmux-resurrect + tmux-continuum — автосейв и восстановление сессий/скроллбека
RUN set -eux; \
    mkdir -p /opt/tmux-plugins; \
    git clone --depth 1 https://github.com/tmux-plugins/tmux-resurrect /opt/tmux-plugins/tmux-resurrect; \
    git clone --depth 1 https://github.com/tmux-plugins/tmux-continuum /opt/tmux-plugins/tmux-continuum

# Web Push: пакет web-push + отправитель уведомлений
RUN set -eux; \
    mkdir -p /opt/push; \
    cd /opt/push; \
    npm init -y >/dev/null 2>&1; \
    npm i --no-fund --no-audit web-push >/dev/null 2>&1
COPY scripts/push-sender.js /opt/push/send.js
COPY bin/agentport /usr/local/bin/agentport
RUN chmod +x /usr/local/bin/agentport

# Что ставить — в tools.conf (1 — да, 0 — пропустить)
COPY tools.conf /opt/agentport/tools.conf
COPY scripts/install-agents.sh /opt/agentport/install-agents.sh
COPY glm /usr/local/bin/glm
RUN chmod +x /opt/agentport/install-agents.sh
ARG CURSOR_VERSION=2026.04.08-a41fba1
RUN CURSOR_VERSION="$CURSOR_VERSION" TARGETARCH="$TARGETARCH" \
    /opt/agentport/install-agents.sh /opt/agentport/tools.conf

ENV PATH="/root/.local/bin:${PATH}"

COPY bin/open-url /usr/local/bin/open-url
COPY bin/agentport-status /usr/local/bin/agentport-status
COPY ssh/sshd_config /etc/ssh/sshd_config.d/agentport.conf
COPY agent-launcher /usr/local/bin/agent-launcher
COPY entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/open-url /usr/local/bin/agentport-status /usr/local/bin/agent-launcher /usr/local/bin/entrypoint.sh

WORKDIR /workspace
EXPOSE 7681
ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/bin/entrypoint.sh"]
