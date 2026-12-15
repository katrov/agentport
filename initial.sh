#!/usr/bin/env bash
. "$(dirname "$0")/scripts/lib/platform.sh"
# Подготовка чистого Linux-хоста под agentport.
#
#   sudo ./initial.sh              подготовить хост
#   sudo ./initial.sh --install    подготовить и сразу запустить install.sh
#   ./initial.sh --dry-run         показать действия без изменений
#
# Переменные:
#   SWAP_SIZE=2G        размер swapfile (0 — не создавать)
#   ENABLE_UFW=1        настроить ufw/firewalld
#   ENABLE_UNATTENDED=0 включить unattended-upgrades (Debian/Ubuntu)
set -euo pipefail
cd "$(dirname "$0")"

DRY=0
DO_INSTALL=0
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY=1 ;;
    --install) DO_INSTALL=1 ;;
    -h|--help) sed -n '2,14p' "$0"; exit 0 ;;
    *) echo "Неизвестный аргумент: $arg"; exit 1 ;;
  esac
done

SWAP_SIZE="${SWAP_SIZE:-2G}"
ENABLE_UFW="${ENABLE_UFW:-1}"
ENABLE_UNATTENDED="${ENABLE_UNATTENDED:-0}"

log() { printf '\n==> %s\n' "$*"; }
run() {
  if [ "$DRY" = 1 ]; then
    printf '  + %s\n' "$*"
  else
    "$@"
  fi
}

if [ "$DRY" = 0 ] && [ "$(id -u)" -ne 0 ]; then
  if command -v sudo >/dev/null 2>&1; then
    exec sudo -E bash "$(agentport_realpath "$0")" "$@"
  fi
  echo "Нужен root (или установи sudo)"
  exit 1
fi

if [ ! -r /etc/os-release ]; then
  echo "Не удалось определить дистрибутив (/etc/os-release)"
  exit 1
fi
# shellcheck disable=SC1091
. /etc/os-release
ID="${ID:-unknown}"
ID_LIKE="${ID_LIKE:-}"
FAMILY=unknown
case " $ID $ID_LIKE " in
  *debian*|*ubuntu*) FAMILY=debian ;;
  *rhel*|*fedora*|*centos*|*rocky*|*almalinux*) FAMILY=rhel ;;
  *arch*) FAMILY=arch ;;
esac
if [ "$FAMILY" = unknown ]; then
  echo "Дистрибутив $ID не поддерживается. Нужен Debian/Ubuntu, RHEL/Fedora или Arch."
  exit 1
fi
log "Дистрибутив: $PRETTY_NAME ($FAMILY)"

# --- пакеты и Docker ---
install_base() {
  case "$FAMILY" in
    debian)
      run apt-get update -qq
      run apt-get install -y -qq ca-certificates curl gnupg jq openssl git ufw rsync libnss3-tools
      ;;
    rhel)
      run dnf -y install ca-certificates curl gnupg2 jq openssl git firewalld rsync chrony nss-tools
      ;;
    arch)
      run pacman -Sy --needed --noconfirm docker docker-compose jq curl openssl git ufw rsync nss
      ;;
  esac
}

install_docker() {
  if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
    log "Docker и compose уже установлены"
    return
  fi

  log "Устанавливаю Docker Engine"
  case "$FAMILY" in
    debian)
      local distro codename arch
      case "$ID" in
        ubuntu) distro=ubuntu ;;
        debian) distro=debian ;;
        *) case " $ID_LIKE " in *ubuntu*) distro=ubuntu ;; *) distro=debian ;; esac ;;
      esac
      codename="${VERSION_CODENAME:-${UBUNTU_CODENAME:-}}"
      if [ -z "$codename" ]; then
        echo "Не удалось определить кодовое имя релиза"
        exit 1
      fi
      run install -m 0755 -d /etc/apt/keyrings
      run curl -fsSL "https://download.docker.com/linux/$distro/gpg" -o /etc/apt/keyrings/docker.asc
      run chmod a+r /etc/apt/keyrings/docker.asc
      arch="$(dpkg --print-architecture)"
      if [ "$DRY" = 1 ]; then
        echo "  + записать /etc/apt/sources.list.d/docker.list"
      else
        echo "deb [arch=$arch signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/$distro $codename stable" \
          > /etc/apt/sources.list.d/docker.list
      fi
      run apt-get update -qq
      run apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
      ;;
    rhel)
      local distro
      case "$ID" in
        fedora) distro=fedora ;;
        *) distro=centos ;;
      esac
      run dnf -y install dnf-plugins-core
      if ! run dnf config-manager --add-repo "https://download.docker.com/linux/$distro/docker-ce.repo"; then
        run dnf config-manager addrepo --from-repofile="https://download.docker.com/linux/$distro/docker-ce.repo"
      fi
      run dnf -y install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
      ;;
    arch)
      run pacman -Sy --needed --noconfirm docker docker-compose
      ;;
  esac
}

log "Пакеты и Docker"
install_base
install_docker
run systemctl enable --now docker
if [ "$DRY" = 0 ] && [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != "root" ] \
   && getent group docker >/dev/null 2>&1; then
  usermod -aG docker "$SUDO_USER" 2>/dev/null || true
  echo "  ! $SUDO_USER добавлен в группу docker — для docker без sudo нужен перелогин"
fi

# --- время ---
log "Синхронизация времени (важно для TOTP)"
if command -v timedatectl >/dev/null 2>&1; then
  run timedatectl set-ntp true || true
fi
if command -v systemctl >/dev/null 2>&1; then
  run systemctl enable --now systemd-timesyncd 2>/dev/null || \
    run systemctl enable --now chronyd 2>/dev/null || true
fi

# --- swap ---
swap_kb="$(awk '/SwapTotal/ {print $2}' /proc/meminfo 2>/dev/null || echo 0)"
if [ "${swap_kb:-0}" -eq 0 ] && [ "$SWAP_SIZE" != "0" ]; then
  log "Создаю swapfile $SWAP_SIZE"
  if [ ! -f /swapfile ]; then
    if [ "$DRY" = 1 ]; then
      echo "  + fallocate -l $SWAP_SIZE /swapfile"
    else
      touch /swapfile
      chattr +C /swapfile 2>/dev/null || true
      fallocate -l "$SWAP_SIZE" /swapfile 2>/dev/null || \
        dd if=/dev/zero of=/swapfile bs=1M count=2048 status=none
      chmod 600 /swapfile
      mkswap /swapfile >/dev/null
    fi
  fi
  run swapon /swapfile || true
  if ! grep -q '^/swapfile' /etc/fstab 2>/dev/null; then
    run sh -c "echo '/swapfile none swap sw 0 0' >> /etc/fstab"
  fi
fi

# --- sysctl для VS Code и агентов ---
log "Настраиваю sysctl (inotify, swappiness)"
SYSCTL_FILE=/etc/sysctl.d/99-agentport.conf
if [ "$DRY" = 1 ]; then
  echo "  + записать $SYSCTL_FILE"
else
  cat > "$SYSCTL_FILE" <<'EOF'
fs.inotify.max_user_watches = 524288
fs.inotify.max_user_instances = 1024
vm.swappiness = 10
EOF
fi
run sysctl --system >/dev/null

# --- Docker daemon ---
log "Настраиваю /etc/docker/daemon.json (логи и live-restore)"
DOCKER_JSON=/etc/docker/daemon.json
restart_docker=0
if [ "$DRY" = 1 ]; then
  echo "  + смёржить $DOCKER_JSON с log-driver/live-restore"
else
  mkdir -p /etc/docker
  if [ -f "$DOCKER_JSON" ]; then
    tmp="$(mktemp)"
    jq '. + {"log-driver":"json-file","log-opts":{"max-size":"10m","max-file":"3"},"live-restore":true}' \
      "$DOCKER_JSON" > "$tmp"
    if cmp -s "$DOCKER_JSON" "$tmp"; then
      rm -f "$tmp"
    else
      mv "$tmp" "$DOCKER_JSON"
      restart_docker=1
    fi
  else
    cat > "$DOCKER_JSON" <<'EOF'
{
  "log-driver": "json-file",
  "log-opts": { "max-size": "10m", "max-file": "3" },
  "live-restore": true
}
EOF
    restart_docker=1
  fi
fi
if [ "$restart_docker" = 1 ]; then
  run systemctl restart docker
fi

# --- firewall ---
if [ "$ENABLE_UFW" = 1 ]; then
  log "Настраиваю firewall (22/80/443)"
  if command -v ufw >/dev/null 2>&1; then
    SSH_PORT="$(sshd -T 2>/dev/null | awk '/^port /{print $2; exit}' || true)"
    SSH_PORT="${SSH_PORT:-22}"
    run ufw allow "$SSH_PORT/tcp"
    run ufw allow 80/tcp
    run ufw allow 443/tcp
    run ufw --force enable
    echo "  ! Docker публикует порты в обход ufw — не добавляй лишние ports в compose"
  elif command -v firewall-cmd >/dev/null 2>&1; then
    run firewall-cmd --permanent --add-service=ssh
    run firewall-cmd --permanent --add-service=http
    run firewall-cmd --permanent --add-service=https
    run firewall-cmd --reload
  else
    echo "  ufw/firewalld не найден — настрой firewall вручную"
  fi
fi

# --- необязательные обновления ---
if [ "$ENABLE_UNATTENDED" = 1 ] && [ "$FAMILY" = debian ]; then
  log "Включаю unattended-upgrades"
  run apt-get install -y -qq unattended-upgrades
  run dpkg-reconfigure -f noninteractive unattended-upgrades || true
fi

# --- проверки ---
if [ "$DRY" = 0 ]; then
  log "Проверка"
  docker --version || true
  docker compose version || true
  if command -v timedatectl >/dev/null 2>&1; then
    timedatectl show -p NTPSynchronized --value 2>/dev/null || true
  fi
  if command -v sshd >/dev/null 2>&1 && sshd -T 2>/dev/null | grep -qi '^passwordauthentication yes'; then
    echo "  ! SSH с паролем включён — лучше перейти на ключи (файл не меняю)"
  fi
fi

log "Готово"
if [ "$DO_INSTALL" = 1 ]; then
  if [ "$DRY" = 1 ]; then
    echo "dry-run: install.sh не запускаю"
  else
    exec ./install.sh
  fi
else
  echo "Дальше: ./install.sh"
fi
