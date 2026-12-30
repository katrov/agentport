#!/usr/bin/env bash

# agentport требует bash >= 4 (ассоциативные массивы; macOS по умолчанию 3.2)
if ((BASH_VERSINFO[0] < 4)); then
  echo "Нужен bash 4+. На macOS: brew install bash, затем:" >&2
  echo "  /opt/homebrew/bin/bash ./start.sh" >&2
  exit 1
fi
. "$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)/lib/platform.sh"
# Интерактивный мастер конфигурации agentport.
#
# Используется из install.sh:
#   source ./scripts/setup-wizard.sh
#   WIZARD_APPLY=1 run_wizard
#
# Или запускается отдельно как предпросмотр без установки:
#   bash scripts/setup-wizard.sh
#
# Заполняет: DOMAIN, ACME_EMAIL, ADMIN_USER, ADMIN_PASSWORD, TZ,
# CADDY_GLOBAL, GUI, LOCAL, LOCAL_HTTP. При WIZARD_APPLY=1 пишет tools.conf.

# ---------- палитра ----------
if [ -t 1 ]; then
  _R=$'\033[0m'; _D=$'\033[2m'; _B=$'\033[1m'
  _G=$'\033[32m'; _Y=$'\033[33m'; _E=$'\033[31m'
  _A=$'\033[38;5;149m'   # зелёный акцент
  _C=$'\033[38;5;80m'    # бирюзовый (вопросы)
  _P=$'\033[38;5;213m'   # розовый
  _O=$'\033[38;5;221m'   # оранжевый
  _L=$'\033[38;5;117m'   # голубой
  _V=$'\033[38;5;203m'   # коралловый
else
  _R=''; _D=''; _B=''; _G=''; _Y=''; _E=''
  _A=''; _C=''; _P=''; _O=''; _L=''; _V=''
fi
_OPT_COLORS=("$_A" "$_C" "$_P" "$_O" "$_L" "$_V")

_hr()   { printf '%s%s%s\n' "$_D$_A" '────────────────────────────────────────────────────────' "$_R"; }
_say()  { printf '%s\n' "$*"; }
_dim()  { printf '%s%s%s\n' "$_D" "$*" "$_R"; }
_ok()   { printf '%s✓%s %s\n' "$_G" "$_R" "$*"; }
_warn() { printf '%s!%s %s\n' "$_Y" "$_R" "$*" >&2; }
_err()  { printf '%s✗%s %s\n' "$_E" "$_R" "$*" >&2; }

_STEP=0
_STEPS=9
_section() {
  _STEP=$((_STEP + 1))
  printf '\n  %s▸ %d/%d%s  %s%s%s\n' "$_A" "$_STEP" "$_STEPS" "$_R" "$_C$_B" "$1" "$_R"
}

_ask() {
  local label="$1" def="${2:-}" ans
  if [ -n "$def" ]; then
    read -rp "  ${_C}${_B}${label}${_R} ${_D}[${def}]${_R}: " ans || true
    printf '%s' "${ans:-$def}"
  else
    read -rp "  ${_C}${_B}${label}${_R}: " ans || true
    printf '%s' "$ans"
  fi
}

_ask_yn() {
  local label="$1" def="${2:-y}" ans hint
  if [ "$def" = y ]; then hint="[Y/n]"; else hint="[y/N]"; fi
  read -rp "  ${_C}${_B}${label}${_R} ${_O}${hint}${_R}: " ans || true
  ans="${ans:-$def}"
  case "${ans,,}" in y|yes|д|да) return 0 ;; *) return 1 ;; esac
}

_ask_choice() {
  local label="$1" def="$2"; shift 2
  local -a opts=("$@"); local i sel col
  printf '  %s%s%s\n' "$_C$_B" "$label" "$_R" >&2
  for i in "${!opts[@]}"; do
    col="${_OPT_COLORS[$((i % ${#_OPT_COLORS[@]}))]}"
    printf '    %s%d)%s %s\n' "$col" "$((i + 1))" "$_R" "${opts[$i]}" >&2
  done
  while :; do
    read -rp "  ${_A}${_B}Выбор${_R} ${_D}[${def}]${_R}: " sel || true
    sel="${sel:-$def}"
    if [[ "$sel" =~ ^[0-9]+$ ]] && [ "$sel" -ge 1 ] && [ "$sel" -le "${#opts[@]}" ]; then
      printf '%s' "${opts[$((sel - 1))]}"
      return
    fi
    _warn "Введи число от 1 до ${#opts[@]}"
  done
}

_ask_secret() {
  local p1 p2
  while :; do
    read -rsp "  ${_P}${_B}Пароль${_R}: " p1 || true; printf '\n' >&2
    if [ "${#p1}" -lt 8 ]; then _warn "Минимум 8 символов"; continue; fi
    read -rsp "  ${_P}${_B}Повтори${_R}: " p2 || true; printf '\n' >&2
    [ "$p1" = "$p2" ] || { _warn "Пароли не совпали"; continue; }
    printf '%s' "$p1"
    return
  done
}

_mb_size() {
  local m="$1"
  if [ $((m % 1024)) -eq 0 ]; then printf '%sg' "$((m / 1024))"; else printf '%sm' "$m"; fi
}

_clamp() {
  local v="$1" lo="$2" hi="$3"
  [ "$v" -lt "$lo" ] && v="$lo"
  [ "$v" -gt "$hi" ] && v="$hi"
  printf '%s' "$v"
}

_validate_resources() {
  local k
  for k in SHELL_MEM DESKTOP_MEM; do
    case "${!k}" in
      ''|*[!0-9mg]*) _warn "$k: нужно число с m/g, например 6g"; return 1 ;;
    esac
  done
  for k in SHELL_CPUS DESKTOP_CPUS; do
    case "${!k}" in
      ''|*[!0-9.]*) _warn "$k: нужно число"; return 1 ;;
    esac
  done
  return 0
}

wizard_host_stage() {
  _section "Хост и ресурсы"
  if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
    _ok "Docker уже установлен и запущен"
  else
    _warn "Docker не найден или не запущен"
    if ! _ask_yn "Установить Docker, Compose и подготовить хост (sysctl, swap, firewall)?" y; then
      _err "Без Docker установка невозможна"
      exit 1
    fi
    local swap fw unatt
    swap=$(_ask "Swap (0 — не создавать)" "2G")
    if _ask_yn "Настроить firewall (22/80/443)?" y; then fw=1; else fw=0; fi
    if _ask_yn "Включить автообновления безопасности?" n; then unatt=1; else unatt=0; fi
    SWAP_SIZE="$swap" ENABLE_UFW="$fw" ENABLE_UNATTENDED="$unatt" ./initial.sh
    local i
    for i in $(seq 1 20); do
      docker info >/dev/null 2>&1 && break
      sleep 1
    done
    docker info >/dev/null 2>&1 || { _err "Docker не запустился"; exit 1; }
  fi

  local mem_mb cpus profile shell_mb desk_mb
  mem_mb=$(awk '/MemTotal/ {print int($2 / 1024)}' /proc/meminfo 2>/dev/null || echo 4096)
  cpus=$(agentport_nproc 2>/dev/null || echo 2)
  profile=$(_ask_choice "Ресурсы стека (хост: ${mem_mb} МБ RAM, ${cpus} CPU)" 1 \
    "Сбалансированный" "Экономный" "Максимум" "Вручную")
  case "$profile" in
    *Экономный*)
      shell_mb=$(_clamp $((mem_mb / 6)) 1536 4096)
      desk_mb=$(_clamp $((mem_mb / 5)) 2048 6144)
      SHELL_CPUS=$(_clamp "$cpus" 1 2)
      DESKTOP_CPUS=$(_clamp "$cpus" 1 2)
      ;;
    *Максимум*)
      shell_mb=$(_clamp $((mem_mb / 3)) 4096 16384)
      desk_mb=$(_clamp $((mem_mb / 2)) 6144 16384)
      SHELL_CPUS="$cpus"
      DESKTOP_CPUS="$cpus"
      ;;
    *Вручную*)
      SHELL_MEM=$(_ask "RAM для shell (например 6g)" "${SHELL_MEM:-6g}")
      SHELL_CPUS=$(_ask "CPU для shell" "${SHELL_CPUS:-4}")
      DESKTOP_MEM=$(_ask "RAM для рабочего стола" "${DESKTOP_MEM:-5g}")
      DESKTOP_CPUS=$(_ask "CPU для рабочего стола" "${DESKTOP_CPUS:-2}")
      _validate_resources || exit 1
      _ok "shell: ${SHELL_MEM} / ${SHELL_CPUS} CPU; рабочий стол: ${DESKTOP_MEM} / ${DESKTOP_CPUS} CPU"
      return
      ;;
    *)
      shell_mb=$(_clamp $((mem_mb / 4)) 2048 8192)
      desk_mb=$(_clamp $((mem_mb / 3)) 4096 12288)
      SHELL_CPUS=$(_clamp "$cpus" 1 4)
      DESKTOP_CPUS=$(_clamp "$cpus" 1 6)
      ;;
  esac
  SHELL_MEM="$(_mb_size "$shell_mb")"
  DESKTOP_MEM="$(_mb_size "$desk_mb")"
  _validate_resources || exit 1
  _ok "shell: ${SHELL_MEM} / ${SHELL_CPUS} CPU; рабочий стол: ${DESKTOP_MEM} / ${DESKTOP_CPUS} CPU"
}

# ---------- агенты ----------
AGENT_ORDER=(claude codex qwen dsh kimi opencode cursor-agent grok devin agy glm gigachat hermes omp)
declare -A AGENT_DESC=(
  [claude]="Claude Code (Anthropic)"
  [codex]="Codex (OpenAI)"
  [qwen]="Qwen Code"
  [dsh]="DeepSeek Harness"
  [kimi]="Kimi Code"
  [opencode]="OpenCode"
  [cursor-agent]="Cursor Agent"
  [grok]="Grok Build (xAI, бывший Cursor CLI)"
  [devin]="Devin CLI"
  [agy]="Antigravity CLI"
  [glm]="GLM (Claude Code + Z.ai)"
  [gigachat]="GigaChat CLI (Сбер, Python 3.13)"
  [hermes]="Hermes (~2.8 ГБ, +15 мин сборки)"
  [omp]="oh-my-pi (~317 МБ)"
)
declare -A AGENTS=()

_set_agents_std()  { for a in "${AGENT_ORDER[@]}"; do AGENTS[$a]=1; done; AGENTS[hermes]=0; }
_set_agents_min()  { for a in "${AGENT_ORDER[@]}"; do AGENTS[$a]=0; done; AGENTS[claude]=1; AGENTS[codex]=1; }
_set_agents_all()  { for a in "${AGENT_ORDER[@]}"; do AGENTS[$a]=1; done; }
_ask_agents() {
  local a def
  for a in "${AGENT_ORDER[@]}"; do
    if [ "${AGENTS[$a]:-0}" = 1 ]; then def=y; else def=n; fi
    if _ask_yn "${AGENT_DESC[$a]}" "$def"; then AGENTS[$a]=1; else AGENTS[$a]=0; fi
  done
}

wizard_write_tools_conf() {
  {
    echo "# Какие инструменты ставить в образ shell."
    echo "# 1 — устанавливать, 0 — пропустить."
    echo "# После правки: docker compose up -d --build"
    echo "#"
    echo "# hermes весит ~2.8 ГБ и добавляет ~15 минут к сборке."
    echo
    for a in "${AGENT_ORDER[@]}"; do echo "$a=${AGENTS[$a]:-0}"; done
    echo "# Глобальные npm-пакеты (доступны агентам и терминалу)."
    echo "npm_packages=${NPM_PACKAGES:-}"
  } > tools.conf
}

_agents_label() {
  local -a on=(); local a
  for a in "${AGENT_ORDER[@]}"; do [ "${AGENTS[$a]:-0}" = 1 ] && on+=("$a"); done
  local n=${#on[@]}
  if [ "$n" -eq 0 ]; then echo "нет"; return; fi
  if [ "$n" -eq 2 ] && [ "${AGENTS[claude]:-0}" = 1 ] && [ "${AGENTS[codex]:-0}" = 1 ]; then
    echo "минимум (claude, codex)"; return
  fi
  if [ "$n" -eq "${#AGENT_ORDER[@]}" ]; then echo "всё, включая hermes"; return; fi
  if [ "$n" -eq $(( ${#AGENT_ORDER[@]} - 1 )) ] && [ "${AGENTS[hermes]:-0}" = 0 ]; then
    echo "стандартный набор"; return
  fi
  local IFS=,; echo "${on[*]}"
}

# ---------- сам мастер ----------
run_wizard() {
  _say ""
  printf '  %s▄▀▄%s  %sagentport%s %s— установка%s\n' "$_A" "$_R" "$_B$_A" "$_R" "$_D" "$_R"
  _hr
  _dim "Ответь на вопросы. Enter — значение по умолчанию."

  # 1. хост и ресурсы
  if [ "${WIZARD_APPLY:-0}" = 1 ]; then
    wizard_host_stage
  else
    _section "Хост и ресурсы"
    _dim "Предпросмотр: подготовка хоста и ресурсы не запрашиваются"
  fi

  # 2. доступность
  _section "Доступ"
  local mode def_domain def_email
  mode=$(_ask_choice "Как будет доступен портал?" "${WIZARD_DEFAULT_MODE:-1}" \
    "Публичный домен (Let's Encrypt)" \
    "Только этот компьютер (http://localhost, без сертификатов)" \
    "Локальная сеть (свой домен + локальный CA)")
  case "$mode" in
    *компьютер*) LOCAL=1; LOCAL_HTTP=1; CADDY_GLOBAL="";             def_domain="localhost";             def_email="admin@agentport.localhost" ;;
    *сеть*)      LOCAL=1; LOCAL_HTTP=0; CADDY_GLOBAL="local_certs"; def_domain="agentport.lan";       def_email="admin@agentport.localhost" ;;
    *)           LOCAL=0; LOCAL_HTTP=0; CADDY_GLOBAL="";             def_domain="agentport.example.com"; def_email="me@example.com" ;;
  esac

  if [ "$LOCAL_HTTP" = 1 ]; then
    DOMAIN=localhost
    ACME_EMAIL="${ACME_EMAIL:-admin@agentport.localhost}"
    _dim "Локальный HTTP-режим: портал на http://localhost:${APP_PORT:-8080}, без сертификатов и входа."
  else
    DOMAIN=$(_ask "Домен" "${DOMAIN:-$def_domain}")
    ACME_EMAIL=$(_ask "Email (Let's Encrypt / уведомления)" "${ACME_EMAIL:-$def_email}")
  fi
  SSH_PORT=$(_ask "Порт SSH (Remote SSH)" "${SSH_PORT:-2222}")

  # 3. сертификат
  _section "Сертификат"
  if [ "$LOCAL_HTTP" = 1 ]; then
    TRUST_CA=0
    _ok "Локальный режим: HTTP на localhost — сертификат не нужен."
  elif [ "$CADDY_GLOBAL" = "local_certs" ]; then
    if _ask_yn "Установить локальный CA в браузеры этой машины?" y; then
      TRUST_CA=1
    else
      TRUST_CA=0
    fi
    _dim "Если браузер на другом компьютере — ответь «нет», затем на клиенте запусти scripts/trust-ca-client.sh."
  else
    TRUST_CA=0
    _ok "Публичный домен: Let's Encrypt — локальный CA не нужен."
  fi

  # 4. время
  _section "Время"
  local tz_def
  tz_def="$(timedatectl show -p Timezone --value 2>/dev/null || cat /etc/timezone 2>/dev/null || echo Europe/Moscow)"
  TZ=$(_ask "Часовой пояс" "${TZ:-$tz_def}")

  # 5. администратор
  _section "Администратор"
  if [ "$LOCAL_HTTP" = 1 ]; then
    ADMIN_USER="${ADMIN_USER:-admin}"
    [ -n "${ADMIN_PASSWORD:-}" ] || ADMIN_PASSWORD="$(openssl rand -hex 16 2>/dev/null || printf 'local-%s' "$RANDOM$RANDOM")"
    TWO_FACTOR=0
    _dim "Вход и 2FA в этом режиме не используются: доступ только с этого компьютера."
  else
    ADMIN_USER=$(_ask "Логин администратора" "${ADMIN_USER:-admin}")
    ADMIN_PASSWORD=$(_ask_secret)
    if _ask_yn "Включить 2FA (TOTP)?" y; then TWO_FACTOR=1; else TWO_FACTOR=0; fi
  fi

  # 6. GUI
  _section "GUI-рабочий стол"
  if _ask_yn "Установить GUI (рабочий стол и браузер)?" n; then
    GUI=1
  else
    GUI=0
  fi

  # 7. агенты
  _section "Агенты в образе shell"
  local preset
  preset=$(_ask_choice "Что ставить?" 1 \
    "Стандартный набор — всё, кроме hermes" \
    "Минимум — claude и codex" \
    "Всё — включая hermes (+~2.8 ГБ, +15 мин сборки)" \
    "Выбрать вручную")
  case "$preset" in
    *Минимум*)  _set_agents_min ;;
    *Всё*)      _set_agents_all ;;
    *Выбрать*)  _set_agents_std; _ask_agents ;;
    *)          _set_agents_std ;;
  esac

  # 8. редакторы
  _section "Редакторы"
  local editors_preset
  editors_preset=$(_ask_choice "Какие редакторы включить в портале?" 1 \
    "Все: code (веб) + nvim, helix, micro (терминал)" \
    "Только code (веб-VS Code)" \
    "Только терминальные (nvim, helix, micro)" \
    "Выбрать вручную")
  case "$editors_preset" in
    *Все*)          EDITORS="code,nvim,helix,micro" ;;
    *Только\ code*) EDITORS="code" ;;
    *терминальные*) EDITORS="nvim,helix,micro" ;;
    *Выбрать*)
      EDITORS=""
      _ask_yn "code — веб-VS Code (openvscode-server)?" y && EDITORS="code"
      _ask_yn "nvim — Neovim (git + LSP)?" y && EDITORS="${EDITORS:+$EDITORS,}nvim"
      _ask_yn "helix — Helix (LSP из коробки)?" y && EDITORS="${EDITORS:+$EDITORS,}helix"
      _ask_yn "micro — Micro (Ctrl+S/Q/F)?" y && EDITORS="${EDITORS:+$EDITORS,}micro"
      ;;
    *)              EDITORS="code,nvim,helix,micro" ;;
  esac
  [ -n "$EDITORS" ] || EDITORS="code"
  DEFAULT_EDITOR=$(_ask "Редактор по умолчанию" "${DEFAULT_EDITOR:-code}")

  # 9. глобальные npm-пакеты (доступны приложениям и терминалу)
  _section "Глобальные npm-пакеты"
  NPM_PACKAGES="${NPM_PACKAGES:-revdeck @alibaba-group/open-code-review playwright@1.66.1 @playwright/mcp@0.0.88 typescript@7.1.2 tsx@4.23.16}"
  if _ask_yn "Установить npm-пакеты (revdeck, open-code-review, playwright/MCP, typescript, tsx) глобально?" y; then
    local npm_extra
    npm_extra=$(_ask "Дополнительные npm-пакеты (через пробел, необязательно)" "")
    if [ -n "$npm_extra" ]; then NPM_PACKAGES="$NPM_PACKAGES $npm_extra"; fi
  else
    NPM_PACKAGES=""
  fi

  if [ "${WIZARD_APPLY:-0}" = 1 ]; then
    wizard_write_tools_conf
  fi
}

wizard_summary() {
  local mode_label
  if [ "${LOCAL_HTTP:-0}" = 1 ]; then
    mode_label="локально (HTTP, без входа)"
  elif [ "${LOCAL:-0}" = 1 ]; then
    mode_label="локальная сеть"
  else
    mode_label="публичный домен"
  fi

  _say ""
  _hr
  printf '  %s▮ Итог%s\n' "$_A$_B" "$_R"
  _say "    ${_D}Режим${_R}      ${_C}${mode_label}${_R}"
  if [ "${LOCAL_HTTP:-0}" = 1 ]; then
    _say "    ${_D}Порталы${_R}    ${_L}http://localhost:${APP_PORT:-8080} / :${CLI_PORT:-8081} / :${GUI_PORT:-8082} / :${DSH_PORT:-8083}${_R}"
    _say "    ${_D}Доступ${_R}     ${_L}только 127.0.0.1, без входа и 2FA${_R}"
    _say "    ${_D}Сертификат${_R} ${_L}не нужен (HTTP)${_R}"
  else
    _say "    ${_D}Домен${_R}      ${_A}${DOMAIN}${_R}"
    _say "    ${_D}Email${_R}      ${_A}${ACME_EMAIL}${_R}"
    _say "    ${_D}Логин${_R}      ${_B}${ADMIN_USER}${_R}"
    _say "    ${_D}2FA${_R}        ${_G}$([ "${TWO_FACTOR:-1}" = 1 ] && echo "TOTP включён" || echo "выключен (только пароль)")${_R}"
    if [ "${CADDY_GLOBAL:-}" = "local_certs" ] && [ "${TRUST_CA:-1}" = 1 ]; then
      _say "    ${_D}Сертификат${_R} ${_L}локальный CA: установить сейчас${_R}"
    elif [ "${CADDY_GLOBAL:-}" = "local_certs" ]; then
      _say "    ${_D}Сертификат${_R} ${_L}локальный CA: не устанавливать (клиент)${_R}"
    else
      _say "    ${_D}Сертификат${_R} ${_L}Let's Encrypt (CA не нужен)${_R}"
    fi
  fi
  _say "    ${_D}TZ${_R}         ${_O}${TZ}${_R}"
  if [ "${GUI:-0}" = 1 ]; then
    _say "    ${_D}GUI${_R}        ${_G}да (рабочий стол и браузер)${_R}"
  else
    _say "    ${_D}GUI${_R}        ${_V}нет${_R}"
  fi
  _say "    ${_D}Агенты${_R}     ${_P}$(_agents_label)${_R}"
  _say "    ${_D}Редакторы${_R}  ${_P}${EDITORS:-code,nvim,helix,micro}${_R} (по умолчанию ${DEFAULT_EDITOR:-code})${_R}"
  _say "    ${_D}npm${_R}        ${_P}${NPM_PACKAGES:-нет}${_R}"
  _say "    ${_D}Ресурсы${_R}    ${_O}shell ${SHELL_MEM:-—}/${SHELL_CPUS:-—} CPU, стол ${DESKTOP_MEM:-—}/${DESKTOP_CPUS:-—} CPU${_R}"
  _say "    ${_D}SSH${_R}        ${_L}${SSH_PORT:-2222}${_R}"
  if [ "${LOCAL_HTTP:-0}" = 1 ]; then
    _say "    ${_D}Хосты${_R}      ${_L}localhost:${APP_PORT:-8080}/${CLI_PORT:-8081}/${GUI_PORT:-8082}/${DSH_PORT:-8083}/${FILES_PORT:-8084}/${CODE_PORT:-8085}/${HERMES_PORT:-8086}${_R}"
  else
    _say "    ${_D}Хосты${_R}      ${_L}cli/gui/dsh/files/hermes/code/auth.*${_R}"
  fi
  _hr
}

wizard_confirm() {
  if _ask_yn "Начать установку?" y; then
    return 0
  fi
  _say "Отменено."
  exit 0
}

# ---------- запуск напрямую = предпросмотр ----------
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  export LOCAL=0 LOCAL_HTTP=0 GUI=0 CADDY_GLOBAL="" ADMIN_USER="admin"
  export DOMAIN="" ACME_EMAIL="" TZ="" ADMIN_PASSWORD="" SSH_PORT="2222"
  export SHELL_MEM="6g" SHELL_CPUS="4" DESKTOP_MEM="5g" DESKTOP_CPUS="2" TWO_FACTOR="1"
  export NPM_PACKAGES="revdeck @alibaba-group/open-code-review playwright@1.66.1 @playwright/mcp@0.0.88 typescript@7.1.2 tsx@4.23.16"
  export EDITORS="code,nvim,helix,micro" DEFAULT_EDITOR="code"
  run_wizard
  wizard_summary
  _say ""
  _dim "Предпросмотр: установка не запускалась. Для установки — ./install.sh"
fi
