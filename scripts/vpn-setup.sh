#!/usr/bin/env bash
# Настройка доступа контейнеров к ресурсам VPN на macOS и Linux.
#
# Запускается вручную через ./vpn.sh после подключения VPN. При включённом VPN (Cisco Secure Client, WireGuard, OpenVPN и т.п.) скрипт
# находит DNS-серверы, маршрут к которым идёт через VPN-интерфейс (utun/ppp/…),
# и генерирует compose.vpn.yaml:
#   - агентские контейнеры получают DNS VPN (первым) и публичный fallback;
#   - сети agentport переносятся из 172.16.0.0/12 в зарезервированный диапазон,
#     чтобы Docker-мост не перехватывал трафик к внутренним адресам.
#
# Файл compose.vpn.yaml генерируется локально, в git не попадает.
set -eo pipefail

cd "$(dirname "$0")/.."

REQUIRE_VPN=0
case "${1:-}" in
  --require-vpn) REQUIRE_VPN=1 ;;
  --help|-h)
    sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'
    exit 0 ;;
  "") ;;
  *) echo "Неизвестный аргумент: $1" >&2; exit 1 ;;
esac

AUTO_FILE=compose.vpn.yaml
MARKER=.agentport-vpn.needs-down
MANAGED_NETS="net_edge net_front net_auth net_power"
# DNS задаётся только контейнерам, владеющим network namespace. Остальные
# сервисы пода наследуют /etc/resolv.conf якоря agent-net при создании;
# desktop живёт в своём namespace и получает DNS отдельно.
VPN_SERVICES="agent-net desktop git-auth-helper"
# Четыре подсети для четырёх сетей agentport. Диапазоны 198.18/15 и 100.64/10
# не являются RFC1918 и обычно не пересекаются с корпоративными сетями.
SUBNET_GROUPS=(
  "198.18.0.0/24 198.18.1.0/24 198.18.2.0/24 198.18.3.0/24"
  "198.19.0.0/24 198.19.1.0/24 198.19.2.0/24 198.19.3.0/24"
  "100.64.252.0/24 100.64.253.0/24 100.64.254.0/24 100.64.255.0/24"
)

get_env() { sed -n "s/^$1=//p" .env 2>/dev/null | tail -1; }

# Убирает из ранее сгенерированного файла сервисы, которых больше нет в стеке
# (например, antigravity), даже если VPN сейчас не подключён.
sanitize_vpn_services() {
  [ -f "$AUTO_FILE" ] || return 0
  local tmp="${AUTO_FILE}.sanitize.$$"
  awk -v known="$VPN_SERVICES" '
    function is_known(name, parts, i, count) {
      count = split(known, parts, " ")
      for (i = 1; i <= count; i++) {
        if (name == parts[i]) return 1
      }
      return 0
    }
    /^services:[[:space:]]*$/ { in_services = 1; skip = 0; print; next }
    /^[^[:space:]]/ { in_services = 0; skip = 0; print; next }
    in_services && /^  [A-Za-z0-9_-]+:[[:space:]]*$/ {
      name = $1
      sub(/:$/, "", name)
      skip = !is_known(name)
      if (!skip) print
      next
    }
    in_services && skip { next }
    { print }
  ' "$AUTO_FILE" > "$tmp"
  mv "$tmp" "$AUTO_FILE"
}

sanitize_vpn_services

OS="$(uname -s 2>/dev/null || true)"

is_vpn_iface() {
  case "$1" in
    utun*|tun*|tap*|ppp*|wg*|ipsec*|cscotun*|tailscale*|vpn*|gpd*|vti*|xfrm*|nordlynx*) return 0 ;;
    *) return 1 ;;
  esac
}

project="${COMPOSE_PROJECT_NAME:-}"
if [ -z "$project" ]; then
  project="$(awk '/^name:[[:space:]]*/ { sub(/^name:[[:space:]]*/, ""); print; exit }' compose.yaml 2>/dev/null || true)"
fi
project="${project:-agentport}"
RESOLV_CONF="${AGENTPORT_RESOLV_CONF:-/etc/resolv.conf}"

current_subnet() {
  docker network inspect "$1" --format '{{range .IPAM.Config}}{{.Subnet}} {{end}}' 2>/dev/null |
    tr ' ' '\n' |
    grep -E '^([0-9]{1,3}\.){3}[0-9]{1,3}/[0-9]{1,2}$' |
    head -n 1 || true
}

nameservers=""
search_domains=""
host_routes=""
dns_iface() { :; }

case "$OS" in
  Darwin)
    command -v scutil >/dev/null 2>&1 || exit 0
    command -v route >/dev/null 2>&1 || exit 0
    nameservers="$(
      scutil --dns 2>/dev/null |
        awk '/nameserver\[[0-9]+\]/ { sub(/^.*:[[:space:]]*/, ""); print }' |
        grep -E '^([0-9]{1,3}\.){3}[0-9]{1,3}$' |
        awk '!seen[$0]++' || true
    )"
    search_domains="$(
      scutil --dns 2>/dev/null |
        awk '/search domain\[[0-9]+\]/ { sub(/^.*:[[:space:]]*/, ""); print }' |
        grep -E '^[A-Za-z0-9._-]+$' |
        awk '!seen[$0]++' || true
    )"
    host_routes="$(
      netstat -rn -f inet 2>/dev/null |
        awk '$1 ~ /^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+/ {
          d=$1
          if (d !~ /\//) d=d"/32"
          if (d != "0.0.0.0/0") print d
        }' || true
    )"
    dns_iface() {
      route -n get "$1" 2>/dev/null | awk '/interface:/ { print $2; exit }' || true
    }
    ;;
  Linux)
    command -v ip >/dev/null 2>&1 || exit 0
    resolve_dns=""
    if command -v resolvectl >/dev/null 2>&1; then
      resolve_dns="$(LC_ALL=C resolvectl dns 2>/dev/null | grep -Eo '([0-9]{1,3}\.){3}[0-9]{1,3}' || true)"
    fi
    resolv_dns=""
    if [ -r "$RESOLV_CONF" ]; then
      resolv_dns="$(awk '/^[[:space:]]*nameserver[[:space:]]/ { print $2 }' "$RESOLV_CONF" 2>/dev/null | grep -E '^([0-9]{1,3}\.){3}[0-9]{1,3}$' || true)"
    fi
    nameservers="$(
      printf '%s\n%s\n' "$resolve_dns" "$resolv_dns" |
        grep -E '^([0-9]{1,3}\.){3}[0-9]{1,3}$' |
        awk '!seen[$0]++' || true
    )"
    resolv_search=""
    if [ -r "$RESOLV_CONF" ]; then
      resolv_search="$(
        awk '/^[[:space:]]*(search|domain)[[:space:]]/ {
          sub(/^[[:space:]]*(search|domain)[[:space:]]+/, "")
          print
        }' "$RESOLV_CONF" 2>/dev/null |
          tr ' ' '\n' |
          grep -E '^[A-Za-z0-9][A-Za-z0-9._-]*$' |
          grep -vx '\.' || true
      )"
    fi
    resolve_search=""
    if command -v resolvectl >/dev/null 2>&1; then
      resolve_search="$(
        LC_ALL=C resolvectl domain 2>/dev/null |
          sed -n 's/^[^:]*:[[:space:]]*//p' |
          tr ' ' '\n' |
          sed 's/^~//' |
          grep -E '^[A-Za-z0-9][A-Za-z0-9._-]*$' |
          grep -vx '\.' || true
      )"
    fi
    search_domains="$(
      printf '%s\n%s\n' "$resolve_search" "$resolv_search" |
        grep -E '^[A-Za-z0-9][A-Za-z0-9._-]*$' |
        awk '!seen[$0]++' || true
    )"
    host_routes="$(
      ip -4 route show 2>/dev/null |
        awk '$1 ~ /^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+/ {
          d=$1
          if (d !~ /\//) d=d"/32"
          if (d != "0.0.0.0/0") print d
        }' || true
    )"
    dns_iface() {
      ip route get "$1" 2>/dev/null | awk '{ for (i = 1; i <= NF; i++) if ($i == "dev") { print $(i + 1); exit } }' || true
    }
    ;;
  *)
    if [ "$REQUIRE_VPN" = 1 ]; then
      echo "VPN-режим поддерживается только на macOS и Linux." >&2
      exit 1
    fi
    exit 0
    ;;
esac

vpn_ns=()
fallback_ns=()
while IFS= read -r ip; do
  [ -n "$ip" ] || continue
  iface="$(dns_iface "$ip")"
  if is_vpn_iface "$iface"; then
    vpn_ns+=("$ip")
  else
    case "$ip" in
      127.*|0.0.0.0) ;;
      *) fallback_ns+=("$ip") ;;
    esac
  fi
done <<EOF
$nameservers
EOF

if [ "${#vpn_ns[@]}" -eq 0 ]; then
  if [ "$REQUIRE_VPN" = 1 ]; then
    echo "VPN DNS не обнаружен — подключи VPN и повтори ./vpn.sh." >&2
    exit 1
  fi
  # VPN не подключён. Ранее сгенерированную конфигурацию не трогаем: в ней
  # остаётся публичный fallback, а при следующем включённом VPN она обновится.
  exit 0
fi

vpn_ns=("${vpn_ns[@]:0:2}")

fallback=""
for ip in "${fallback_ns[@]}"; do
  fallback="$ip"
  break
done
[ -n "$fallback" ] || fallback="1.1.1.1"

search_arr=()
while IFS= read -r d; do
  if [ -n "$d" ]; then
    search_arr+=("$d")
  fi
done <<EOF
$search_domains
EOF

other_subnets=""
if command -v docker >/dev/null 2>&1; then
  while IFS= read -r n; do
    [ -n "$n" ] || continue
    case "$n" in
      "${project}_net_edge"|"${project}_net_front"|"${project}_net_auth"|"${project}_net_power") continue ;;
    esac
    subnets="$(docker network inspect "$n" --format '{{range .IPAM.Config}}{{.Subnet}} {{end}}' 2>/dev/null || true)"
    for s in $subnets; do
      case "$s" in
        *:*) continue ;;
        */*) other_subnets="$other_subnets"$'\n'"$s" ;;
      esac
    done
  done <<EOF
$(docker network ls --format '{{.Name}}' 2>/dev/null || true)
EOF
fi

managed_current=""
for n in $MANAGED_NETS; do
  s="$(current_subnet "${project}_${n}")"
  if [ -n "$s" ]; then
    managed_current="$managed_current"$'\n'"$s"
  fi
done

exclusions="$host_routes"
for s in $other_subnets; do
  exclusions="$exclusions"$'\n'"$s"
done
for ip in "${vpn_ns[@]}" "$fallback"; do
  exclusions="$exclusions"$'\n'"${ip}/32"
done
if [ -n "$managed_current" ]; then
  filtered=""
  while IFS= read -r route; do
    [ -n "$route" ] || continue
    keep=1
    for s in $managed_current; do
      if [ "$route" = "$s" ]; then
        keep=0
        break
      fi
    done
    if [ "$keep" = "1" ]; then
      filtered="$filtered"$'\n'"$route"
    fi
  done <<EOF
$exclusions
EOF
  exclusions="$filtered"
fi

cidr_overlaps() {
  local cand="$1" exclusions="$2"
  printf '%s\n' "$exclusions" | awk -v c="$cand" '
    function ip2int(ip, a) {
      split(ip, a, ".")
      return a[1] * 16777216 + a[2] * 65536 + a[3] * 256 + a[4]
    }
    function setrange(cidr, p, n, bits, block, start) {
      n = split(cidr, p, "/")
      bits = (n > 1) ? p[2] + 0 : 32
      block = 2 ^ (32 - bits)
      start = int(ip2int(p[1]) / block) * block
      R1 = start
      R2 = start + block - 1
    }
    BEGIN { found = 0 }
    {
      if ($0 ~ /^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+\/[0-9]+$/) {
        if ($0 == "0.0.0.0/0") next
        setrange(c); cs = R1; ce = R2
        setrange($0)
        if (!(ce < R1 || R2 < cs)) found = 1
      }
    }
    END { exit(found ? 0 : 1) }
  '
}

selected=""
for group in "${SUBNET_GROUPS[@]}"; do
  ok=1
  for subnet in $group; do
    if cidr_overlaps "$subnet" "$exclusions"; then
      ok=0
      break
    fi
  done
  if [ "$ok" = "1" ]; then
    selected="$group"
    break
  fi
done

if [ -z "$selected" ]; then
  echo "VPN: не удалось выбрать подсети для сетей agentport — проверь маршруты VPN/ЛВС." >&2
  exit 1
fi

targets=($selected)

marker=0
idx=0
for n in $MANAGED_NETS; do
  target="${targets[$idx]}"
  current="$(current_subnet "${project}_${n}")"
  if [ -n "$current" ] && [ "$current" != "$target" ]; then
    marker=1
  fi
  idx=$((idx + 1))
done

tmp="${AUTO_FILE}.tmp.$$"
trap 'rm -f "$tmp"' EXIT

{
  echo "# Сгенерировано scripts/vpn-setup.sh. Не редактируй и не коммить."
  echo "services:"
  for svc in $VPN_SERVICES; do
    echo "  $svc:"
    echo "    dns:"
    for ip in "${vpn_ns[@]}"; do
      echo "      - $ip"
    done
    echo "      - $fallback"
    if [ "${#search_arr[@]}" -gt 0 ]; then
      echo "    dns_search:"
      for d in "${search_arr[@]}"; do
        echo "      - $d"
      done
    fi
  done
  echo "networks:"
  idx=0
  for n in $MANAGED_NETS; do
    echo "  $n:"
    echo "    ipam:"
    echo "      config:"
    echo "        - subnet: ${targets[$idx]}"
    idx=$((idx + 1))
  done
} > "$tmp"

changed=0
if [ -f "$AUTO_FILE" ] && cmp -s "$tmp" "$AUTO_FILE"; then
  rm -f "$tmp"
else
  chmod 600 "$tmp"
  mv "$tmp" "$AUTO_FILE"
  changed=1
fi

# DNS-настройки применяются к якорю agent-net, а остальные контейнеры пода
# наследуют их при создании. Поэтому при любом изменении compose.vpn.yaml
# пересоздаём стек целиком, а не только сети.
if [ "$marker" = "1" ] || [ "$changed" = "1" ]; then
  : > "$MARKER"
else
  rm -f "$MARKER"
fi
trap - EXIT

if [ "$changed" = "1" ]; then
  echo "VPN: обновлена локальная конфигурация DNS и сетей agentport."
fi
if [ "$marker" = "1" ] || [ "$changed" = "1" ]; then
  echo "VPN: стек нужно пересоздать."
fi
