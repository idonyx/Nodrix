# Конфигурация Nodrix

Файл конфигурации — доверенный серверный артефакт. В нём нет значений паролей,
токенов и API-ключей: поля `*Env` содержат имена переменных окружения, значения
которых сервер читает сам. Веб-клиент получает только факт доступности и
обезличенное описание подключения.

Запуск с проверенным файлом:

```powershell
$env:PYTHONPATH = "$PWD/src;$PWD"
$env:NODRIX_CONFIG = "$PWD/config/nodrix.local.example.json"
.venv\Scripts\python -m uvicorn platform_app.api:create_app_from_config --factory --app-dir src --host 127.0.0.1 --port 8000
```

Проверка без запуска сервера:

```powershell
$env:PYTHONPATH = "$PWD/src;$PWD"
@'
from platform_app.config import load_config
cfg = load_config("config/nodrix.local.example.json")
print(cfg.profile, sorted(cfg.models), cfg.database, bool(cfg.github), len(cfg.snapshots))
'@ | .venv\Scripts\python -
```

Ошибочная конфигурация отклоняется до обслуживания запросов: неизвестные поля,
неверные лимиты, внешняя модель без `allowExternal: true` и HTTPS, неверные
пути снимков, отсутствующие секретные переменные. Значения секретов не
попадают в сообщения об ошибках, состояния подключений и журналы.

## Модели

`models.local` должен указывать на `http://127.0.0.1` или `http://[::1]`.
`models.openai` (любой OpenAI-совместимый endpoint) использует только HTTPS и
требует явного `allowExternal: true`. Автоматической отправки наружу нет:
без доверенной привязки и отдельного согласия пользователя в окне запуска
внешний шаг не выполняется.

`inputBound` — верхняя граница токенов входного сообщения с учётом шаблона
конкретной модели и служебных полей. `toolsBound` — граница при включённых
инструментах. Это ответственность оператора: при недостоверной или нулевой
границе сервер отвечает `unbounded_tokens` и не отправляет запрос. Превышение
измеренного расхода сверх границы завершает вызов с `token_overrun`.

## GitHub и снимки

`github` привязывает один установленный экземпляр GitHub к одному
опубликованному `versionId`. Версия должна содержать узел `pr_diff`. Токен
(`tokenEnv`) нужен только для чтения; webhook-секрет (`webhookSecretEnv`)
обязателен и должен быть не короче 16 байт. Запись в GitHub отсутствует.
Адрес webhook: `POST /api/v1/hooks/github`.

`snapshots` описывают доверенные исходники для `propose_patch` и проверки VM.
Поля: `versionId`, `snapshotId`, `revision` (SHA-1/SHA-256), `workflowId`,
`userId`, `workspaceId` (UUID или `"current"` для локального пространства),
`files` и `tests`. Файлы можно задать строками, `{"base64": "..."}` или
безопасным списком `root` + `files` относительно каталога конфигурации.
Абсолютные пути и выход за `root` отклоняются. Снимок проверяется по размерам,
именам и вхождению тестов до запуска.

## Публичный профиль

`profile: "public"` включает регистрацию, вход, HttpOnly-сессии, CSRF,
восстановление пароля и проверку членства в пространстве на каждом запросе.
Для публичного профиля обязательны либо реальный `auth.smtp`, либо явный
`auth.devResetTokens: true` для разработки (тогда ссылка возвращается в ответе
только на `POST /api/v1/auth/forgot`). В продакшене используйте SMTP и
`devResetTokens: false`.

- `publicBaseUrl` — внешний HTTPS-origin для ссылок восстановления.
- `trustedHosts` и `allowedOrigins` ограничивают Host/Origin; за обратным
  прокси запускайте Uvicorn с `--proxy-headers`.
- `cookieSecure` можно явно включить за TLS-терминатором.
- `metricsTokenEnv` задаёт Bearer/X-Metrics-Token для `/api/v1/metrics`.

Публичный профиль без TLS, резервного копирования и проверенного SMTP не
следует открывать в интернет. Секреты не коммитьте: `.gitignore` исключает
`.env`, `secrets/` и локальные файлы `config/nodrix.*.json`; используйте
приложенные `*.example.json` как шаблон.

## PostgreSQL и очередь Celery/Redis

Для распределённого контура установите optional-зависимости (SQLite-ядро
продолжает работать без них):

```powershell
.venv\Scripts\python -m pip install -r requirements.saas.lock
$env:NODRIX_DATABASE_URL = "postgresql+psycopg://nodrix:password@127.0.0.1:5432/nodrix"
$env:NODRIX_BROKER_URL = "redis://127.0.0.1:6379/0"
$env:NODRIX_CONFIG = "$PWD/config/nodrix.local-postgres-celery.example.json"
```

`database.urlEnv` выбирает PostgreSQL вместо SQLite. Схема создаётся
идемпотентно при старте (`postgres_schema.py`), версии, артефакты и аудит
хранятся в той же транзакционной модели. Для постоянного URL используйте
`postgresql+psycopg://`; пароль не печатается в `repr` конфигурации и
клиентских ответах.

`queue.kind: "celery"` оставляет решения планировщика в Nodrix: API-процесс
читает outbox, публикует id попытки в Redis и помечает подтверждённую
доставку. Отдельный worker захватывает попытку атомарно через БД. Запуск на
Windows:

```powershell
.venv\Scripts\python -m celery -A platform_app.celery_tasks:celery_app ^
  worker --loglevel=INFO --pool=solo --concurrency=1
```

На Linux можно использовать штатный prefork. Брокер без подтверждения
доставки повторяет pub; claim идемпотентен, а `queue_deliveries` не даёт
планировщику публиковать одну попытку бесконечно. Если Redis недоступен,
outbox остаётся источником истины и публикация повторяется на следующем
тике. Отмена/поздний ответ обрабатываются теми же проверками транзакции, что
и в локальном профиле.

### Перенос SQLite в PostgreSQL

Перенос читает исходный SQLite только для чтения, требует пустую целевую БД и
выполняет вставку, сверку и откат одной транзакцией. Проверяются количества
строк, контрольные суммы всех таблиц, digest версий, SHA-256 артефактов,
привязки патчей и пространств.

```powershell
$env:PYTHONPATH = "$PWD/src;$PWD"
$env:NODRIX_DATABASE_URL = "postgresql+psycopg://nodrix:password@127.0.0.1:5432/nodrix"
.venv\Scripts\python -m platform_app.pg_migrate "$env:LOCALAPPDATA\AIWorkflow\local.sqlite3" --report "$PWD\data\pg-migration-report.json"
```

Перед переносом остановите локальный сервер и сохраните проверенную копию
SQLite (`platform_app.backup`). При ошибке транзакция PostgreSQL откатывается,
исходник не меняется. Откат после успешного переноса — вернуть прежний
SQLite-файл/конфигурацию либо восстановить заранее снятый дамп PostgreSQL;
двойной запуск переноса в непустую БД запрещён.

Проверка с реальными сервисами (если они подняты):

```powershell
$env:NODRIX_TEST_PG_URL = "postgresql+psycopg://nodrix@127.0.0.1:5432/nodrix_test"
.venv\Scripts\python -m unittest tests.e2e.test_postgres_live -v
```

Для настоящего Celery-прогона поднимите Redis >= 6 (в потоковой проверке
использован Redis 8 Windows), создайте конфигурацию с `queue.kind=celery`,
запустите API-процесс и worker выше, затем прогоните сценарий запуска. На
старом Redis 5 transport Kombu 5.7 падает на Lua-скрипте очереди — это
ограничение брокера, а не планировщика.
