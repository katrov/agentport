# Security

- **Docker socket**: доступен только `power` (API `/api/power`, `/api/env`).
  power получает `no-new-privileges` и `cap_drop: ALL`; API закрыт Authelia.
- **caddy**: `cap_drop: ALL` + `NET_BIND_SERVICE`, `no-new-privileges`.
- **shell**: без Docker socket; агенты — в непривилегированных tmux-сессиях;
  `?arg` ограничен белым списком (`agent-launcher`).
- **Секреты**: `.env` в `.gitignore` и с правами `600` (install/migrate/env apply); env-редактор маскирует поля; Authorization
  Key GigaChat — password-поле; `tools.conf` локальный и игнорируется.
- **CA**: локальный Caddy CA ставится в system/NSS/Keychain/Root store; `caddy-root.crt`
  в `.gitignore`.
- **Заголовки**: HSTS, nosniff, Referrer-Policy, Permissions-Policy; для CLI/DSH
  `X-Frame-Options`/CSP снимаются ради iframe.
- **SSH**: ключ в volume `agenthome`; `ssh/authorized_keys` не коммитится.
- **Обновления**: `pre-commit`, dependabot, CI (ruff/shellcheck/hadolint/compose).
