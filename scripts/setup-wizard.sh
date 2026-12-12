#!/usr/bin/env bash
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
# CADDY_GLOBAL, GUI, LOCAL. При WIZARD_APPLY=1 пишет tools.conf.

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
_STEPS=5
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

# ---------- агенты ----------
AGENT_ORDER=(claude codex qwen dsh kimi opencode cursor-agent devin agy glm hermes omp)
declare -A AGENT_DESC=(
  [claude]="Claude Code (Anthropic)"
  [codex]="Codex (OpenAI)"
  [qwen]="Qwen Code"
  [dsh]="DeepSeek Harness"
  [kimi]="Kimi Code"
  [opencode]="OpenCode"
  [cursor-agent]="Cursor Agent"
  [devin]="Devin CLI"
  [agy]="Antigravity CLI"
  [glm]="GLM (Claude Code + Z.ai)"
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

  # 1. доступность
  _section "Доступ"
  local mode def_domain def_email
  mode=$(_ask_choice "Как будет доступен портал?" "${WIZARD_DEFAULT_MODE:-1}" \
    "Публичный домен (Let's Encrypt)" \
    "Только этот компьютер (agentport.localhost + локальный CA)" \
    "Локальная сеть (свой домен + локальный CA)")
  case "$mode" in
    *компьютер*) LOCAL=1; CADDY_GLOBAL="local_certs"; def_domain="agentport.localhost"; def_email="admin@agentport.localhost" ;;
    *сеть*)      LOCAL=1; CADDY_GLOBAL="local_certs"; def_domain="agentport.lan";       def_email="admin@agentport.localhost" ;;
    *)           LOCAL=0; CADDY_GLOBAL="";             def_domain="agentport.example.com"; def_email="me@example.com" ;;
  esac

  DOMAIN=$(_ask "Домен" "${DOMAIN:-$def_domain}")
  ACME_EMAIL=$(_ask "Email (Let's Encrypt / уведомления)" "${ACME_EMAIL:-$def_email}")

  # 2. время
  _section "Время"
  local tz_def
  tz_def="$(timedatectl show -p Timezone --value 2>/dev/null || cat /etc/timezone 2>/dev/null || echo Europe/Moscow)"
  TZ=$(_ask "Часовой пояс" "${TZ:-$tz_def}")

  # 3. администратор
  _section "Администратор"
  ADMIN_USER=$(_ask "Логин администратора" "${ADMIN_USER:-admin}")
  ADMIN_PASSWORD=$(_ask_secret)

  # 4. GUI
  _section "GUI-рабочий стол"
  if _ask_yn "Установить GUI (Cursor + Antigravity)?" n; then
    GUI=1
  else
    GUI=0
  fi

  # 5. агенты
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

  if [ "${WIZARD_APPLY:-0}" = 1 ]; then
    wizard_write_tools_conf
  fi
}

wizard_summary() {
  local mode_label
  if [ "${LOCAL:-0}" = 1 ]; then
    if [ "$DOMAIN" = "agentport.localhost" ]; then mode_label="локально (localhost)"; else mode_label="локальная сеть"; fi
  else
    mode_label="публичный домен"
  fi

  _say ""
  _hr
  printf '  %s▮ Итог%s\n' "$_A$_B" "$_R"
  _say "    ${_D}Режим${_R}      ${_C}${mode_label}${_R}"
  _say "    ${_D}Домен${_R}      ${_A}${DOMAIN}${_R}"
  _say "    ${_D}Email${_R}      ${_A}${ACME_EMAIL}${_R}"
  _say "    ${_D}TZ${_R}         ${_O}${TZ}${_R}"
  _say "    ${_D}Логин${_R}      ${_B}${ADMIN_USER}${_R}"
  if [ "${GUI:-0}" = 1 ]; then
    _say "    ${_D}GUI${_R}        ${_G}да (Cursor + Antigravity)${_R}"
  else
    _say "    ${_D}GUI${_R}        ${_V}нет${_R}"
  fi
  _say "    ${_D}Агенты${_R}     ${_P}$(_agents_label)${_R}"
  _say "    ${_D}Хосты${_R}      ${_L}cli/gui/dsh/files/hermes/code/auth.*${_R}"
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
  export LOCAL=0 GUI=0 CADDY_GLOBAL="" ADMIN_USER="admin"
  export DOMAIN="" ACME_EMAIL="" TZ="" ADMIN_PASSWORD=""
  run_wizard
  wizard_summary
  _say ""
  _dim "Предпросмотр: установка не запускалась. Для установки — ./install.sh"
fi
