# E2E smoke

Требует запущенный agentport (Docker) и доверенный CA либо `ignoreHTTPSErrors`.

```sh
cd tests/e2e
npm install
npx playwright install chromium
AGENTPORT_URL=https://app.localhost npm test
```

Переменные: `AGENTPORT_URL`, логин/пароль задай в сценарии при необходимости.
В CI запускать после `compose up` и с `TWO_FACTOR=0` либо с TOTP-секретом.
