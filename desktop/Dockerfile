FROM lscr.io/linuxserver/webtop:debian-xfce@sha256:7ee558c8882ad347a1ad35ed7bff0a1e16713fc1d385916933ecf82bb91410a0

ENV DEBIAN_FRONTEND=noninteractive

RUN sed -i 's|URIs: http://|URIs: https://|g' /etc/apt/sources.list.d/*.sources 2>/dev/null || true; \
    sed -i 's|http://deb.debian.org|https://deb.debian.org|g; s|http://security.debian.org|https://security.debian.org|g' /etc/apt/sources.list 2>/dev/null || true; \
    apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl gnupg jq \
      build-essential pkg-config ripgrep nodejs git-lfs \
 && rm -rf /var/lib/apt/lists/*

# лаунчер: портал открывает конкретное приложение, а не просто рабочий стол
COPY app-launcher.py /usr/local/bin/app-launcher.py
COPY xdg-open /usr/local/bin/xdg-open
COPY launcher-init.sh /custom-cont-init.d/10-app-launcher.sh
RUN chmod +x /usr/local/bin/app-launcher.py /usr/local/bin/xdg-open /custom-cont-init.d/10-app-launcher.sh
