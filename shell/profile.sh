# shellcheck shell=bash
# agentport: login-окружение (агенты запускаются через bash -lc).
export EDITOR="${EDITOR:-vim}" VISUAL="${VISUAL:-vim}" PAGER="${PAGER:-less}"
export LESS='-R -F -X'
export FZF_DEFAULT_OPTS="--height 40% --layout=reverse --border --info=inline"
alias ll='ls -alF'
alias la='ls -A'
alias l='ls -CF'
alias ..='cd ..'
alias ...='cd ../..'
alias g='git'
alias gs='git status -sb'
