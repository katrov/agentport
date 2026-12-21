# syntax=docker/dockerfile:1.7
# Маленький образ для power: Python + Docker CLI/compose (без агентов).
FROM alpine:3.24@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf

ENV PYTHONUNBUFFERED=1

RUN apk add --no-cache python3 ca-certificates curl bash openssl jq git

ARG DOCKER_VERSION=29.10.2
ARG COMPOSE_VERSION=5.8.1
ARG TARGETARCH
RUN --mount=type=cache,target=/root/.cache/agentport \
    set -eux; \
    case "$TARGETARCH" in \
      arm64) A=aarch64 ;; \
      *)     A=x86_64 ;; \
    esac; \
    f="/root/.cache/agentport/docker-${DOCKER_VERSION}-${A}.tgz"; \
    [ -f "$f" ] || curl -fsSL "https://download.docker.com/linux/static/stable/${A}/docker-${DOCKER_VERSION}.tgz" -o "$f"; \
    tar -xzf "$f" --strip-components=1 -C /usr/local/bin docker/docker; \
    mkdir -p /usr/local/lib/docker/cli-plugins; \
    f="/root/.cache/agentport/docker-compose-${COMPOSE_VERSION}-${A}"; \
    [ -f "$f" ] || curl -fsSL -o "$f" "https://github.com/docker/compose/releases/download/v${COMPOSE_VERSION}/docker-compose-linux-${A}"; \
    install -m 0755 "$f" /usr/local/lib/docker/cli-plugins/docker-compose; \
    docker --version; docker compose version

ENTRYPOINT ["python3", "/opt/power/api.py"]
