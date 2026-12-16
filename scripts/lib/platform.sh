# shellcheck shell=bash
# Кроссплатформенные адаптеры agentport: Linux, WSL, macOS, Windows (Git Bash/MSYS).
# Подключается из install/update/trust-ca/doctor: . scripts/lib/platform.sh
set -euo pipefail

agentport_os() {
  case "$(uname -s 2>/dev/null || echo unknown)" in
    Linux) if grep -qi microsoft /proc/version 2>/dev/null; then echo wsl; else echo linux; fi ;;
    Darwin) echo macos ;;
    MINGW*|MSYS*|CYGWIN*) echo windows ;;
    *) echo unknown ;;
  esac
}

agentport_is_docker_desktop() {
  docker info --format '{{.OperatingSystem}}' 2>/dev/null | grep -qi "Docker Desktop"
}

agentport_sudo() {
  if [ "$(agentport_os)" = windows ]; then return 1; fi
  if [ "$(id -u)" -eq 0 ]; then "$@"; return; fi
  command -v sudo >/dev/null 2>&1 && sudo "$@"
}

agentport_hosts_file() {
  case "$(agentport_os)" in
    windows) printf '%s\n' "${SystemRoot:-/c/Windows}/System32/drivers/etc/hosts" ;;
    *) printf '%s\n' /etc/hosts ;;
  esac
}

agentport_hosts_add() {
  local domain="${1:?domain}" hosts line
  hosts="$(agentport_hosts_file)"
  line="127.0.0.1 ${domain} *.${domain} # agentport-${domain}"
  grep -q "agentport-${domain}" "$hosts" 2>/dev/null && return 0
  case "$(agentport_os)" in
    windows)
      powershell.exe -NoProfile -Command "Add-Content -Path '$(cygpath -w "$hosts" 2>/dev/null || echo "$hosts")' -Value '${line}'" >/dev/null 2>&1 || return 1
      ;;
    *)
      agentport_sudo sh -c "printf '\n%s\n' '$line' >> '$hosts'" || return 1
      ;;
  esac
}

agentport_hosts_remove() {
  local domain="${1:?domain}" hosts
  hosts="$(agentport_hosts_file)"
  case "$(agentport_os)" in
    windows)
      powershell.exe -NoProfile -Command "\$p='$(cygpath -w "$hosts" 2>/dev/null || echo "$hosts")'; (Get-Content \$p) | Where-Object { \$_ -notmatch 'agentport-${domain}' } | Set-Content \$p" >/dev/null 2>&1 || true
      ;;
    *)
      agentport_sudo sh -c "grep -v 'agentport-${domain}' '$hosts' > '$hosts.agentport.tmp' && mv '$hosts.agentport.tmp' '$hosts'" 2>/dev/null || true
      ;;
  esac
}

agentport_trust_ca() {
  local ca="${1:?ca}"
  case "$(agentport_os)" in
    linux|wsl)
      if command -v update-ca-certificates >/dev/null 2>&1; then
        agentport_sudo cp "$ca" /usr/local/share/ca-certificates/agentport.crt
        agentport_sudo update-ca-certificates >/dev/null
      elif command -v trust >/dev/null 2>&1; then
        agentport_sudo trust anchor "$ca"
      else
        return 1
      fi
      ;;
    macos)
      agentport_sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain "$ca"
      ;;
    windows)
      certutil.exe -addstore -f Root "$(cygpath -w "$ca" 2>/dev/null || echo "$ca")" >/dev/null 2>&1 || return 1
      ;;
    *) return 1 ;;
  esac
}

agentport_nss_trust() {
  local ca="${1:?ca}" db nick="agentport-local-ca"
  command -v certutil >/dev/null 2>&1 || return 0
  case "$(agentport_os)" in
    linux|wsl) db="${HOME}/.pki/nssdb" ;;
    macos) db="$(find "$HOME/Library/Application Support/Firefox/Profiles" -name cert9.db -print -quit 2>/dev/null)"; [ -n "$db" ] && db="$(dirname "$db")"; db="${db:-$HOME/.pki/nssdb}" ;;
    windows) db="$(find "${APPDATA:-$HOME/AppData/Roaming}/Mozilla/Firefox/Profiles" -name cert9.db -print -quit 2>/dev/null)"; [ -n "$db" ] && db="$(dirname "$db")"; db="${db:-$HOME/.pki/nssdb}" ;;
    *) return 0 ;;
  esac
  [ -d "$db" ] || return 0
  certutil -d "sql:$db" -A -t "C,," -n "$nick" -i "$ca" 2>/dev/null || true
  certutil -d "sql:$db" -M -t "C,," -n "$nick" 2>/dev/null || true
}

agentport_ca_bundle() {
  case "$(agentport_os)" in
    macos) printf '%s\n' /etc/ssl/cert.pem ;;
    windows) printf '%s\n' "${ProgramData:-/c/ProgramData}/Git/mingw64/ssl/certs/ca-bundle.crt" ;;
    *) printf '%s\n' /etc/ssl/certs/ca-certificates.crt ;;
  esac
}

agentport_open() {
  case "$(agentport_os)" in
    macos) open "$@" ;;
    windows) cmd.exe /c start "" "$@" ;;
    *) command -v xdg-open >/dev/null 2>&1 && xdg-open "$@" ;;
  esac
}

# ---- портативные обёртки (GNU/BSD) ----
agentport_sed_i() {
  if sed --version >/dev/null 2>&1; then
    sed -i "$1" "$2"
  else
    sed -i '' "$1" "$2"
  fi
}

agentport_stat_perm() {
  if stat -c %a "$1" >/dev/null 2>&1; then stat -c %a "$1"; else stat -f %Lp "$1"; fi
}

agentport_stat_owner() {
  if stat -c %U "$1" >/dev/null 2>&1; then stat -c %U "$1"; else stat -f %Su "$1"; fi
}

agentport_uid_home() {
  if command -v getent >/dev/null 2>&1; then
    getent passwd "$1" | cut -d: -f6
  else
    local home name
    home="$(dscl . -read "/Users/$1" NFSHomeDirectory 2>/dev/null | awk '{print $2}')"
    if [ -z "$home" ]; then
      name="$(dscl . -list /Users UniqueID 2>/dev/null | awk -v uid="$1" '$2 == uid {print $1; exit}')"
      [ -n "$name" ] && home="$(dscl . -read "/Users/$name" NFSHomeDirectory 2>/dev/null | awk '{print $2}')"
    fi
    printf '%s\n' "$home"
  fi
}

agentport_can_check_ports() {
  command -v ss >/dev/null 2>&1 || command -v lsof >/dev/null 2>&1
}

agentport_port_in_use() {
  local port="${1:?port}"
  if command -v ss >/dev/null 2>&1; then
    ss -ltnH 2>/dev/null | awk '{print $4}' | grep -Eq "[:.]${port}\$"
  elif command -v lsof >/dev/null 2>&1; then
    lsof -nP -iTCP:"${port}" -sTCP:LISTEN >/dev/null 2>&1
  else
    return 1
  fi
}

agentport_host_ip() {
  if command -v getent >/dev/null 2>&1; then
    getent hosts "$1" 2>/dev/null | awk '{print $1}' | head -1
  else
    dscacheutil -q host -a name "$1" 2>/dev/null | awk '/ip_address:/ {print $2; exit}'
  fi
}

agentport_nproc() {
  if command -v nproc >/dev/null 2>&1; then nproc; else sysctl -n hw.ncpu 2>/dev/null || echo 2; fi
}

agentport_realpath() {
  if command -v realpath >/dev/null 2>&1; then realpath "$1"; else python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$1"; fi
}

agentport_sha256() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$@"; else shasum -a 256 "$@"; fi
}

agentport_xargs_r() {
  if xargs -r true </dev/null >/dev/null 2>&1; then xargs -r "$@"; else xargs "$@"; fi
}
