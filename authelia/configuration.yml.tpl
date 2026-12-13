---
theme: dark

server:
  address: 'tcp://:9091'
  # логотип и favicon из ./authelia/assets
  asset_path: /config/assets/

log:
  level: info

totp:
  issuer: agentport
  period: 30
  skew: 1

# почтового сервера нет — сброс пароля отключён,
# иначе Authelia требует отдельный jwt_secret
authentication_backend:
  password_reset:
    disable: true
  file:
    path: /config/users_database.yml
    password:
      algorithm: argon2id
      iterations: 3
      memory: 65536
      parallelism: 4
      key_length: 32
      salt_length: 16

access_control:
  default_policy: deny
  rules:
    # сам портал входа
    - domain: '__AUTH_HOST__'
      policy: bypass
    # портал и оба типа инструментов: пароль + второй фактор
    - domain: '__APP_HOST__'
      policy: __POLICY__
    - domain: '__CLI_HOST__'
      policy: __POLICY__
    - domain: '__GUI_HOST__'
      policy: __POLICY__
    - domain: '__DSH_HOST__'
      policy: __POLICY__
    - domain: '__FILES_HOST__'
      policy: __POLICY__
    - domain: '__HERMES_HOST__'
      policy: __POLICY__
    - domain: '__CODE_HOST__'
      policy: __POLICY__

session:
  name: authelia_session
  secret: '__SESSION_SECRET__'
  expiration: 1h
  inactivity: 5m
  cookies:
    - domain: '__DOMAIN__'
      authelia_url: 'https://__AUTH_HOST__'
      same_site: 'lax'
      default_redirection_url: 'https://__APP_HOST__'

regulation:
  max_retries: 5
  find_time: 2m
  ban_time: 10m

storage:
  encryption_key: '__STORAGE_KEY__'
  local:
    path: /config/db.sqlite3

notifier:
  filesystem:
    filename: /config/notifications.txt
