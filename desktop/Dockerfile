# syntax=docker/dockerfile:1.7
# Верхний слой LinuxServer webtop нужен только как источник XFCE-конфигов
# и обёрток exo-open/thunar/wrapped-chromium; в финальный образ он не входит.
FROM lscr.io/linuxserver/webtop:debian-xfce@sha256:7ee558c8882ad347a1ad35ed7bff0a1e16713fc1d385916933ecf82bb91410a0 AS webtop

# Финальный образ — голый Selkies + минимальный XFCE, без полного набора
# приложений webtop (atril, mousepad, ristretto, xarchiver, pavucontrol и т.д.).
FROM ghcr.io/linuxserver/baseimage-selkies:debiantrixie@sha256:eb20152fcf002a3dcbe1af86277b42af9c03d6fad31d03666dac63ec793b4103

ENV DEBIAN_FRONTEND=noninteractive \
    TITLE="Agentport Desktop" \
    LANG=ru_RU.UTF-8 \
    LC_ALL=ru_RU.UTF-8 \
    SELKIES_MANUAL_WIDTH=1280 \
    SELKIES_MANUAL_HEIGHT=800 \
    SELKIES_MANUAL_RESOLUTION=true \
    SELKIES_ENABLE_RESIZE=false

RUN localedef -i ru_RU -c -f UTF-8 ru_RU.UTF-8 \
 && sed -i 's|URIs: http://|URIs: https://|g' /etc/apt/sources.list.d/*.sources 2>/dev/null || true; \
    sed -i 's|http://deb.debian.org|https://deb.debian.org|g; s|http://security.debian.org|https://security.debian.org|g' /etc/apt/sources.list 2>/dev/null || true; \
    for attempt in 1 2 3; do \
      apt-get -o Acquire::Retries=5 update \
      && apt-get -o Acquire::Retries=5 install -y --no-install-recommends \
        chromium \
        chromium-l10n \
        elementary-xfce-icon-theme \
        greybird-gtk-theme \
        gvfs \
        libxfce4ui-utils \
        thunar \
        tumbler \
        xdg-user-dirs \
        xfce4-appfinder \
        xfce4-notifyd \
        xfce4-panel \
        xfce4-session \
        xfce4-settings \
        xfconf \
        xfdesktop4 \
        xfwm4 \
        xwayland \
      && break; \
      echo "apt attempt $attempt failed, retrying" >&2; \
      [ "$attempt" = 3 ] && exit 1; \
      sleep 10; \
    done \
 && mv /usr/bin/exo-open /usr/bin/exo-open-real \
 && mv /usr/bin/thunar /usr/bin/thunar-real \
 && rm -f /etc/xdg/autostart/xscreensaver.desktop \
      /usr/share/dbus-1/services/org.knopwob.dunst.service \
 && apt-get purge -y --auto-remove xterm xfce4-terminal foot x11-apps \
 && apt-get autoclean \
 && rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/*

# Конфиги XFCE и обёртки Chromium/exo-open из webtop (только эти файлы,
# остальные приложения webtop в финальный образ не попадают).
COPY --from=webtop /defaults /defaults
COPY --from=webtop /usr/bin/exo-open /usr/bin/exo-open
COPY --from=webtop /usr/bin/thunar /usr/bin/thunar
COPY --from=webtop /usr/local/bin/wrapped-chromium /usr/local/bin/wrapped-chromium
RUN chmod +x /usr/bin/exo-open /usr/bin/thunar /usr/local/bin/wrapped-chromium \
 && sed -i 's#^Exec=[^ ]*#Exec=/usr/local/bin/wrapped-chromium#g' \
      /usr/share/applications/chromium.desktop

# лаунчер: портал открывает конкретное приложение, а не просто рабочий стол
COPY app-launcher.py /usr/local/bin/app-launcher.py
COPY xdg-open /usr/local/bin/xdg-open
COPY launcher-init.sh /custom-cont-init.d/10-app-launcher.sh
RUN chmod +x /usr/local/bin/app-launcher.py /usr/local/bin/xdg-open /custom-cont-init.d/10-app-launcher.sh
