FROM lscr.io/linuxserver/webtop:debian-xfce

# 0 — не ставить Cursor/Antigravity (например, на ARM Linux)
ARG WITH_IDES=1
ARG TARGETARCH

ENV DEBIAN_FRONTEND=noninteractive

RUN sed -i 's|URIs: http://|URIs: https://|g' /etc/apt/sources.list.d/*.sources 2>/dev/null || true; \
    sed -i 's|http://deb.debian.org|https://deb.debian.org|g; s|http://security.debian.org|https://security.debian.org|g' /etc/apt/sources.list 2>/dev/null || true; \
    apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl gnupg jq \
      build-essential pkg-config ripgrep nodejs git-lfs \
 && rm -rf /var/lib/apt/lists/*

# Cursor — официальный .deb через их API (URL меняется с версией)
RUN set -eux; \
    if [ "$WITH_IDES" = "1" ] && [ "$TARGETARCH" = "amd64" ]; then \
      URL="$(curl -fsSL 'https://www.cursor.com/api/download?platform=linux-x64&releaseTrack=stable' | jq -r .debUrl)"; \
      echo "Cursor: $URL"; \
      curl -fsSL "$URL" -o /tmp/cursor.deb; \
      apt-get update; \
      apt-get install -y --no-install-recommends /tmp/cursor.deb; \
      rm -f /tmp/cursor.deb; \
      rm -rf /var/lib/apt/lists/*; \
    fi

# Antigravity IDE — официальный APT-репозиторий
RUN set -eux; \
    if [ "$WITH_IDES" = "1" ] && [ "$TARGETARCH" = "amd64" ]; then \
      mkdir -p /etc/apt/keyrings; \
      curl -fsSL https://us-central1-apt.pkg.dev/doc/repo-signing-key.gpg \
        | gpg --dearmor --yes -o /etc/apt/keyrings/antigravity-repo-key.gpg; \
      echo "deb [signed-by=/etc/apt/keyrings/antigravity-repo-key.gpg] https://us-central1-apt.pkg.dev/projects/antigravity-auto-updater-dev/ antigravity-debian main" \
        > /etc/apt/sources.list.d/antigravity.list; \
      apt-get update; \
      apt-get install -y --no-install-recommends antigravity; \
      rm -rf /var/lib/apt/lists/*; \
    fi

# лаунчер: портал открывает конкретное приложение, а не просто рабочий стол
COPY app-launcher.py /usr/local/bin/app-launcher.py
COPY xdg-open /usr/local/bin/xdg-open
COPY launcher-init.sh /custom-cont-init.d/10-app-launcher.sh
RUN chmod +x /usr/local/bin/app-launcher.py /usr/local/bin/xdg-open /custom-cont-init.d/10-app-launcher.sh
