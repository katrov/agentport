# План: «Секреты и подключения» (универсальный capability-брокер)

Статус: **ядро v1 реализовано** (ревизия 3 — без встроенных коннекторов).
Остались e2e/CI-сценарии, автоматическая регистрация MCP-клиентов и
опциональные фазы 4 (см. §15).

## 1. Цель

Дать пользователю универсальный механизм:

- завести **защищённое место хранения** любого секрета (токен API/MCP,
  логин/пароль, ключ) — сколько угодно, с произвольными именами;
- привязать к секрету **подключение** («connector») любого типа — HTTP-API,
  MCP-сервер, исходящий HTTP-прокси, команда;
- дать агентам/приложениям возможность **обратиться за секретом** через
  подключение (URL + capability), при этом **не отдавая само значение**;
- отзывать доступ и контролировать использование из интерфейса портала.

Никаких встроенных `llm`/`figma`: Figma MCP и OMP LLM-прокси — это просто
примеры, которые пользователь настраивает через один и тот же интерфейс.

## 2. Что НЕ трогаем (жёсткая граница)

Функциональность глобальных переменных остаётся без изменений:

- `portal/env.html` — diff пустой;
- `power/api.py`: `GET/PUT/DELETE /api/env`, `read_global_env`, `write_global_env`,
  `delete_global_env`, `validate_global_env`, `global_env_secret`,
  env-ветка `apply_env` — без изменений поведения;
- `.env`, `.env.global`, `scripts/check-env.sh` — без изменений;
- `tests/test_power_env.py`, `tests/test_request_security.py` — не меняются и
  обязаны проходить;
- существующие глобальные переменные (включая нынешние видимые секреты)
  продолжают работать как раньше; новый код их не читает и не перезаписывает.

Контроль границы: в PR-ревью обязательный пункт — `git diff --name-only` по этим
файлам пуст, а существующие тесты прошли без правок.

Важное следствие: **ссылка на секрет работает только из конфигурации
подключения** (её разрешает брокер). Ссылки вида `…=${secret:...}` в
`.env.project`/`.env.global` сознательно не поддерживаются: подстановка значения
в env агента сделала бы его читаемым — ровно то, от чего защищаемся.

## 3. Модель данных

- **Secret** — произвольный `id` (`[A-Za-z0-9][A-Za-z0-9_-]{0,63}`,
  например `FIGMA_API_KEY`), `kind`
  (api-key | oauth | basic), примечание. Значение — файл
  `secrets/<id>.value` (0600), метаданные — `secrets/<id>.meta.json` (0600).
  Значение пишется один раз (write-only), при ротации перезаписывается,
  API никогда его не возвращает.
- **Connector** — произвольный `id`, `type` (см. §6), `upstream`, спецификация
  инъекции `auth` (какой secret, в какой header/scheme, или Proxy-Authorization,
  или env для command), `allowlist` (модели/инструменты/хосты), `grants`
  (v1: `all_projects`), `revocation_epoch`, `env-inject` (см. §6.4),
  автогенерируемый `broker_token` (capability, не секрет). Конфиг —
  `secrets/<id>.connector.json` (0600).
- **Capability** — HMAC-токен `{conn, exp, nbf, scope}` (stdlib `hmac`, без
  внешних зависимостей); живёт только в памяти брокера; `revocation_epoch` и
  ротация signing-key делают старые токены невалидными.

Один connector может ссылаться на несколько секретов (например, `auth.secret`
плюс подпись); один секрет может использоваться несколькими connector'ами.

## 4. Архитектура (один брокер, без compose-изменений на каждый коннектор)

```
портал /secrets.html ──► power ──► secrets/ (значения + конфиги, 0600)
                                        │ (только чтение)
агенты (shell/dsh/omp) ──► http://connector-broker:PORT/c/<id>/...
                                        │
                                        ▼
                              upstream (MCP/API/прокси)
```

- **Один сервис `connector-broker`** (контейнер) читает `secrets/` и поднимает
  адаптеры для всех настроенных connector'ов. Новый connector появляется без
  правки compose и без пересоздания стека: обновил конфиг → брокер reload
  (SIGHUP или `/admin/reload`).
- Все адаптеры живут за одним портом; пути вида `/c/<id>/**` маршрутизируются
  по connector id.
- Брокер не разделяет с агентами `HOME`, volume'ы и PID; сеть `net_secrets`
  (internal) + подписка якоря `agent-net`; порт наружу не публикуется.

## 5. Файлы и компоненты

| Файл | Что делаем | Назначение |
|---|---|---|
| `secrets/` | новый, runtime, 0700 | значения и конфиги; в git не входит |
| `.gitignore`, `.dockerignore` | добавить `secrets/` | не в git, не в build-контекст |
| `connectors/broker.py` | новый | универсальный брокер (Python stdlib) |
| `compose.yaml` | сервис `connector-broker` под профилем `connectors` | один сервис, сеть `net_secrets`, подписка `agent-net` |
| `power/api.py` | добавить `api/secrets` + `api/connectors` | CRUD метаданных; apply — только перезапуск брокера |
| `portal/secrets.html` | новый | UI «Секреты и подключения» |
| `portal/controls.html`, `portal/i18n.js`, `portal/i18n-en.js` | добавить ссылку и строки | навигация, локализация |
| `Caddyfile`, `Caddyfile.localhost` | добавить `handle /api/secrets*`, `handle /api/connectors*` | прокси в power |
| `sessions/api.py`, `agent-launcher`, `bin/agentport-env` | универсальная env-инъекция по `env-inject` connector'а | capability-env только для сессии инструмента |
| `bin/agentport-env` | новый | универсальная env-инъекция для инструментов |
| `scripts/audit-secrets.sh`, `scripts/fix-perms.sh`, `backup.sh`, `restore.sh`, `install.sh`, `scripts/migrate.sh` | точечные добавления | права 600, gitignore, бэкап/восстановление, создание каталога |
| `tests/test_power_secrets.py`, `tests/test_connector_broker.py`, `tests/test_connector_config.py` | новые | см. §11 |
| `.github/workflows/checks.yml`, `e2e.yml` | расширить | статические и интеграционные проверки |
| `README*.md`, `SECURITY*.md`, `CHANGELOG.md` | документировать | описание, угрозы, изменения |

Пока ни одного connector'а не создано — оверлей можно не включать, стек и
глобальные переменные ведут себя **полностью как раньше**.

## 6. Адаптеры (типы подключений)

Все типы универсальные, без привязки к вендору.

### 6.1 `http` — reverse proxy с инъекцией

- `/c/<id>/**` → фиксированный `upstream`; подставляет `auth.secret` в заданный
  header (`Authorization: Bearer`, `x-api-key`, произвольный) или в
  Basic-credentials;
- **заменяет** клиентские auth-заголовки (header injection закрыт);
- deny cross-origin редиректов или снятие auth перед redirect;
- allowlist хостов/путей/методов; rate limit на capability; revocation epoch.

Покрывает «приложение, которому нужен URL + ключ к API»: OMP к LLM-прокси —
пример этого типа.

### 6.2 `mcp` — streamable-http MCP proxy

- то же, что `http`, плюс JSON-RPC-гарды: только известные методы
  (`initialize`, `tools/list`, `tools/call`, `resources/*`…), allowlist
  инструментов, запрет доступа к секретам в ответах;
- входящие запросы требуют `Authorization: Bearer <broker_token>` — браузер
  делит network namespace с агентами, открытый endpoint могли бы дёргать
  веб-страницы;
- DSH/OMP подключают `http://connector-broker:PORT/c/<id>/mcp` с broker_token —
  универсально для любого MCP (Figma, GitHub, БД и т.д.).

### 6.3 `egress-proxy` — исходящий HTTP-прокси с учётными данными

- агент получает `HTTP_PROXY=http://connector-broker:PORT/c/<id>` без логина
  и пароля; брокер добавляет `Proxy-Authorization` при соединении с
  корпоративным/платным прокси;
- не является open proxy: допустимы только CONNECT/запросы к объявленному
  upstream-прокси; чужой `Proxy-Authorization` клиента отбрасывается.

### 6.4 `command` — запуск изолированной команды (v1.5/Фаза 4)

- брокер исполняет **фиксированную** команду из allowlist (например,
  `curl <url>`, конкретный CLI) в изолированном подпроцессе с env из секрета и
  возвращает только stdout;
- риск: команда может напечатать секрет — поэтому разрешаются только команды из
  allowlist и с шаблоном аргументов; для произвольного кода не годится.

### 6.5 Универсальная env-инъекция для сессий (не глобальные переменные)

Connector может объявить `env-inject`:

```json
{
  "env-inject": {
    "tools": ["omp", "claude"],
    "env": {
      "OPENAI_BASE_URL": "http://connector-broker:PORT/c/<id>",
      "OPENAI_API_KEY": "{{capability}}"
    }
  }
}
```

`bin/agentport-env <tool>` (вызывается из `sessions/api.py` и `agent-launcher`
перед стартом агента):

1. `GET http://connector-broker:PORT/registry` — коннекторы, доступные данному
   инструменту, и их `env-inject` (без секретов);
2. для каждого — `POST /c/<id>/capability` (TTL, по умолчанию 7 дней);
3. собирает inline-env и запускает инструмент. Ничего не пишется в файлы и в
   `.env.global`; без настроенных коннекторов поведение идентично сегодняшнему.

`{{capability}}` — это право доступа, не секрет; агент его видит, но реальное
значение из `secrets/` в env не попадает.

## 7. Power API

Эндпоинты в стиле существующих (`X-Agentport: 1` + `same_origin`, rate limit,
audit без значений, `AGENTPORT_CONNECTORS_APPLY=0` для тестов):

| Метод/путь | Действие | Ответ |
|---|---|---|
| `GET /api/secrets` | список секретов | метаданные: id, kind, configured, used_by, updated_at; **без значений** |
| `POST /api/secrets` | создать/обновить значение | `{ok, secret}` — значение не возвращается |
| `DELETE /api/secrets` | удалить | метаданные |
| `GET /api/connectors` | список подключений | конфиг + статус брокера + grants + epoch |
| `POST /api/connectors` | создать/обновить подключение | как GET |
| `POST /api/connectors/{id}/revoke` | bump revocation_epoch | `{ok, epoch}` |
| `POST /api/connectors/{id}/rotate-token` | новый broker_token | `{ok}` (токен — capability, показывается в UI) |
| `POST /api/connectors/apply` | reload брокера | `{ok}` |

Правила:

- apply перезапускает только `connector-broker` — **никогда** `shell` и tmux;
- валидации: id, размер значения, без `\r\n\x00`; upstream только `http(s)`;
  allowlist-паттерны без wildcard-дыр;
- audit: `secrets.set/del`, `connectors.set/revoke/rotate` — без значений.

## 8. Портал `/secrets.html`

Две вкладки.

**Секреты**: таблица (id, тип, «настроен», используется N подключениями,
обновлён) + форма (id, kind, значение — поле password, write-only). После
сохранения значение не показывается и не возвращается API; кнопки «глазок» нет.

**Подключения**: таблица (id, тип, upstream-хост, секрет(ы), allowlist,
инструменты env-inject, grants, статус брокера) + форма:

- id, тип (v1: http/mcp; egress-proxy/command — Фаза 4);
- upstream;
- выбор секрета и способ инъекции (header/scheme/Proxy-Authorization/env);
- allowlist (модели/инструменты/хосты);
- env-inject: список инструментов + шаблон переменных с `{{capability}}`;
- кнопки: «Показать URL и broker_token для MCP» (capability, не секрет),
  «Отозвать», «Перевыпустить токен».

## 9. Безопасность: угрозы и меры

| Угроза | Мера |
|---|---|
| агент читает env/файлы | значения секретов не попадают в агентские контейнеры; capability — видимый, отзываемый |
| `docker inspect` | секреты только в монтировании/памяти `connector-broker` |
| веб-страница в общем браузере дёргает брокер | broker_token обязателен на `mcp`/`egress`; CORS не считается защитой |
| header injection / open relay | замена auth-заголовков, fixed upstream, deny cross-origin redirect, allowlist хостов |
| утечка в логи/бэкапы | `[redacted]`; `secrets/` в бэкапе как файл хоста (аналог `.env`) |
| build-контекст | `secrets/` в `.dockerignore` |
| подбор токена | HMAC 32+ байт, TTL, rate limit |
| отзыв | revocation epoch; ротация broker_token/signing-key |

## 10. Фазы реализации (каждая с гейтом согласования)

**Фаза 1 — хранение + API + UI:** секция secrets/connectors в power, валидация,
audit, страница портала, маршруты Caddy, i18n, юнит-тесты.
Гейт: `make test` + `make audit` зелёные, ручная проверка страницы.

**Фаза 2 — брокер:** `connector-broker` с адаптерами `http` и `mcp`,
capability-механика, сервис в base compose под профилем `connectors`,
reload, healthcheck. Гейт: локальный `docker compose up` с мок-апстримами,
curl-сценарии зелёные.

**Фаза 3 — интеграция агентов и CI:** `bin/agentport-env` + `sessions/api.py` +
`agent-launcher` (универсальная env-инъекция), документация по MCP-URL,
e2e в CI. Гейт: e2e зелёный + ручной smoke (Figma MCP и OMP как примеры).

**Фаза 4 (опц.):** адаптер `command`, `egress-proxy`, per-project grants,
session tickets для mint, ротация UX, аудит-журнал в UI, шифрование at rest,
mTLS.

## 11. Тесты и проверки

### 11.1 Юнит (по образцу `test_power_env.py`)

`tests/test_power_secrets.py`:

- create/rotate/delete секрета: файл 0600; значение отсутствует во всех GET
  (рекурсивно: ключ `value` не встречается);
- валидации id/размера/`\r\n\x00`; неизвестный connector; удаление секрета,
  на который ссылается connector, — явная ошибка с пояснением;
- connectors CRUD и валидации (тип, upstream, auth, allowlist, env-inject);
- `revoke` инкрементирует epoch; `rotate-token` меняет broker_token;
- `AGENTPORT_CONNECTORS_APPLY=0` → docker-вызовы не происходят (mock);
- CSRF: POST без `X-Agentport: 1` → 403; rate limit не сломан;
- audit-строки без значений;
- регрессия: глобальные переменные — тестами `test_power_env.py` без изменений.

`tests/test_connector_broker.py` (временный `secrets/` + mock upstream на
`http.server`, отдельные классы на каждый адаптер):

- **capability**: mint/verify, TTL, неверный/истёкший/отозванный → 401; ответ не
  содержит значений секретов и upstream-ключей;
- **`http`**: валидная capability → upstream получил реальный ключ; клиентские
  `Authorization`/`x-api-key` заменены; редирект на другой origin не уносит auth;
  allowlist хостов/методов; rate limit;
- **`mcp`**: без broker_token → 401; с токеном — проксирование и замена
  `Authorization`; неизвестный метод/не-JSON → отказ без инъекции; allowlist
  инструментов;
- **registry**: возвращает коннекторы и `env-inject` без значений секретов;
  reload (SIGHUP) подхватывает новый коннектор без перезапуска процесса;
- **env-inject helper** (`bin/agentport-env`): для инструмента с mapping
  собирает правильные переменные; без mapping — пусто; недоступный брокер —
  пусто и exit 0 (fail-open на старт инструмента);
- логи содержат `[redacted]`, не ключ.

`tests/test_connector_config.py` (статика):

- сервис `connector-broker` объявлен под профилем `connectors` в base compose;
- у `connector-broker`: нет `ports` (кроме внутренних), сети только
  `net_secrets`, нет `env_file`, `cap_drop: [ALL]`, `no-new-privileges`,
  монтируется только `./secrets` (ro), нет `agenthome`/`workspace`;
- `agent-net` получает только `net_secrets`, не `net_front`;
- в env агентских сервисов нет имён секретов;
- добавление connector'а не требует изменений compose (assert: конфиг-файлы
  только в `secrets/`).

`tests/test_portal_js.py` — существующий `node --check` покроет `secrets.html`
автоматически; добавить маркеры: `id="secrets-rows"`, `id="connectors-rows"`,
отсутствие элемента «показать значение».

### 11.2 Статические проверки (CI `checks.yml`)

- compose config (base + профиль `connectors`);
- ruff/mypy/py_compile включают `connectors/`;
- shellcheck новых скриптов; actionlint; `git diff --check`;
- gitleaks без изменений; негативный тест: в tracked-файлах нет
  placeholder-токенов.

### 11.3 Leak-проверки (CI `e2e.yml`)

- `docker compose exec shell env | grep -Ei 'figma|proxy|secret|signing'` → пусто;
- `docker inspect <shell>` не содержит реального ключа;
- в shell нет `/run/secrets` и `/secrets`;
- `GET /api/secrets` не содержит `"value"` ни в одном объекте;
- audit-лог power и логи брокера не содержат значений;
- логи брокера содержат `[redacted]` вместо ключа.

### 11.4 E2E (запланировано, ещё не реализовано)

`tests/e2e/connectors.spec.js` + шаги workflow:

Fixture: mock upstream (OpenAI-совместимый `/v1/chat/completions`) и mock
streamable-http MCP в `tests/e2e/fixtures/compose.mock.yaml`; в CI поднимаются
вместе с `caddy auth-proxy authelia shell power connector-broker`.

- login → `/secrets.html`: создать секрет → «настроен», поле пустое, API без
  значений; создать connector `http` с mock upstream → статус «работает»;
- curl: capability → через `/c/<id>/...` → 200, upstream увидел реальный ключ;
  revoke → прежний токен 401;
- создать connector `mcp` → без broker_token 401, с токеном mock MCP отвечает;
- создать connector с `env-inject` для `omp` → `docker compose exec shell` со
  стартом сессии: env панели содержит только capability, не реальный ключ;
  smoke `omp -p '…' --model <fixture> --no-session` доходит до mock upstream;
- regression: `GET /api/env` и `/env.html` работают как раньше.

### 11.5 Регрессии и контроль границы

- `python3 -m unittest discover -s tests -v` полностью зелёный (включая
  неизменённые `test_power_env.py`, `test_request_security.py`);
- `make audit` зелёный (с новыми проверками `secrets/`);
- PR-чек-лист: `git diff --name-only` не содержит `portal/env.html` и
  env-веток `power/api.py`.

### 11.6 Ручной чек-лист на реальном стенде

1. пример «Figma MCP»: секрет → connector `mcp` → DSH/OMP получают
   `mcp__<id>__*` инструменты; токен Figma нигде не виден; revoke останавливает
   доступ;
2. пример «OMP через LLM-прокси»: connector `http` + `env-inject` → OMP работает,
   `omp token <provider>` показывает capability, а не реальный ключ;
3. ротация значения секрета → следующий запрос с новым ключом; revoke → старые
   токены мертвы;
4. глобальные переменные и `/env.html` — как до внедрения;
5. бэкап содержит `secrets/`, restore восстанавливает с правами 0600;
6. откат: выключить оверлей → стек работает как раньше.

## 12. Принятые компромиссы v1

- capability виден агенту (это право доступа, не секрет); TTL + epoch + rate limit;
- mint-эндпоинт брокера на внутренней сети: целевой сценарий «все проекты»,
  любой процесс pod'а и так может ходить в брокер; строгая per-project
  идентичность — Фаза 4 (session tickets);
- `secrets/` на хосте открытым текстом (как `.env`): шифрование at rest —
  опционально;
- env-инъекция возможна только для инструментов, чьи запросы проходят через
  брокер; CLI, которому нужен «сырой» секрет в env для прямых вызовов, скрыть
  от агента нельзя — для них либо `command`-адаптер, либо осознанная видимость.

## 13. Критерии готовности (Definition of Done)

- все тесты §11 зелёные локально и в CI;
- глобальные переменные: diff по `portal/env.html` и env-коду пустой,
  существующие тесты без правок;
- реальные значения секретов не встречаются: в env агентов, `docker inspect`,
  логах, audit, UI-ответах;
- любой секрет создаётся и подключается через UI без правки compose;
- OMP и Figma MCP работают как **примеры** через generic-механизм;
- документация (README.ru/en, SECURITY.ru/en, CHANGELOG) обновлена;
- план отката проверен.

## 14. Откат

```sh
docker compose down connector-broker
# профиль connectors не стартует по умолчанию; при желании убрать secrets/
# secrets/ оставить или удалить — бэкап остаётся
```

После отката агенты работают ровно как до внедрения; глобальные переменные не
затронуты.

## 15. Что осталось после ядра v1

- e2e-сценарии Playwright и шаги CI (мок-апстримы, leak-проверки) — пока
  покрыты юнит/статические тесты, но не полный docker-e2e;
- автоматическая регистрация MCP-подключений в DSH/OMP (сейчас URL и
  broker-токен копируются из карточки подключения в конфиг MCP-клиента);
- адаптеры `egress-proxy` и `command`, per-project grants, session tickets,
  аудит-журнал в UI, шифрование at rest, mTLS — Фаза 4.
