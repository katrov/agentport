#!/bin/sh
# Запускается LinuxServer init при старте контейнера.
# Держит лаунчер приложений на внутреннем порту 8090.
[ -f /usr/local/bin/app-launcher.py ] || exit 0
pgrep -f app-launcher.py >/dev/null 2>&1 && exit 0
setsid /lsiopy/bin/python3 /usr/local/bin/app-launcher.py >/var/log/app-launcher.log 2>&1 &
