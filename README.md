# Nodrix

[![CI](https://github.com/idonyx/Nodrix/actions/workflows/ci.yml/badge.svg)](https://github.com/idonyx/Nodrix/actions/workflows/ci.yml)

**Публичная витрина проекта:** <https://idonyx.github.io/Nodrix/> ·
**исходники:** <https://github.com/idonyx/Nodrix>

**Презентация проекта:** [PDF](docs/Nodrix-presentation.pdf) · [PowerPoint](docs/Nodrix-presentation.pptx)

**Публичная русскоязычная платформа для визуальной сборки и исполнения
AI-процессов.** Пользователь собирает DAG на холсте или в DSL, запускает
неизменяемую версию и разбирает результат по ветвям, попыткам и расходам
токенов. Ядро оркестрации — собственный планировщик и DSL, а не обёртка над
внешним workflow-движком.

![Редактор Nodrix](web/screens/1440-editor.png)

## Что реализовано

- **Редактор и DSL**: пустой холст, шаги, связи, параметры, отмена/повтор,
  двустороннее преобразование графа и текста, диагностика с позицией,
  неизменяемые версии, защита от конфликта окон.
- **DAG-движок**: fork/join, условия, пропуск ветвей, повторы, таймауты,
  отмена, отсечение поздних ответов, восстановление после перезапуска.
- **AI и знания**: локальный и OpenAI-совместимый endpoint, проверка верхней
  границы контекста, общий бюджет запуска с резервированием, измеренный и
  неизвестный расход, tool calling, MD/TXT-индекс с источниками, инструкция
  шага и передача результата родителя следующему агенту (`handoff`).
- **GitHub и патчи**: чтение PR только на чтение, подписанные webhook,
  идемпотентная доставка, статический и LLM-анализ diff, проверка SHA,
  закреплённые снимки и unified diff с проверкой путей.
- **Публичный SaaS-контур**: регистрация, вход, HttpOnly-сессии, CSRF,
  восстановление пароля по SMTP (или явный dev-режим), отзыв сессий,
  пространства, роли owner/editor/viewer, изоляция по workspace, аудит.
- **Эксплуатация**: квоты, справедливая очередь по пространствам, срок
  хранения и очистка, health/ready, метрики Prometheus, PostgreSQL,
  перенос SQLite → PostgreSQL со сверкой, Redis + Celery для доставки
  попыток, примеры алертов и TLS-прокси.
- **Веб-разделы**: знания, подключения, мир, патчи, пространство/аккаунт,
  публичная страница `/welcome`, `robots.txt` и `sitemap.xml`.

Текущие ограничения и внешние зависимости перечислены в конце.

## Установка на Windows

Проверено на Python 3.14.11, Node.js 26.15.1, Windows PowerShell. Символ `&`
в пути мешает `npm run`; локальные бинарники TypeScript/Vite запускайте через
`node`.

```powershell
Set-Location 'D:\AI Workflow & Coding Platform'
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.lock
.venv\Scripts\python -m pip check

Push-Location web
npm.cmd ci --no-audit --no-fund --ignore-scripts
node node_modules/typescript/bin/tsc
node node_modules/vite/bin/vite.js build
Pop-Location
```

Для PostgreSQL/Redis/Celery (необязательно для локального SQLite-профиля):

```powershell
.venv\Scripts\python -m pip install -r requirements.saas.lock
```

## Запуск локального профиля

```powershell
.venv\Scripts\python -m uvicorn platform_app.api:create_app --factory --app-dir src --host 127.0.0.1 --port 8000 --no-access-log
```

Откройте <http://127.0.0.1:8000/>. По умолчанию один локальный владелец и
SQLite `%LOCALAPPDATA%\AIWorkflow\local.sqlite3`; другие компьютеры к порту
не подключайте. Один процесс на одну БД, без `--reload` и лишних workers.
Миграции 001–006 применяются при старте. Пример: «Открыть пример» → «Запустить»
→ «Начать». Для demo-pr используйте граф и вход из `contracts/fixtures/demo-pr`.

### Доверенная конфигурация

Скопируйте `config/nodrix.local.example.json` в локальный файл, передайте его
через `NODRIX_CONFIG` и запустите фабрику:

```powershell
$env:PYTHONPATH = "$PWD/src;$PWD"
$env:NODRIX_CONFIG = "$PWD\config\nodrix.local.json"
.venv\Scripts\python -m uvicorn platform_app.api:create_app_from_config --factory --app-dir src --host 127.0.0.1 --port 8000
```

Конфигурация задаёт модели, GitHub, доверенные снимки, публичный профиль,
SMTP, квоты, PostgreSQL URL и очередь Celery без хранения секретов в JSON.
Подробности, поля и проверка — в [config/README.md](config/README.md).

Публичный профиль:

```powershell
# Задайте секреты в окружении, затем:
$env:NODRIX_CONFIG = "$PWD\config\nodrix.public.json"
.venv\Scripts\python -m uvicorn platform_app.api:create_app_from_config --factory --app-dir src --host 127.0.0.1 --port 8000 --proxy-headers --no-access-log
```

Не открывайте публичный профиль в интернет без TLS, SMTP, резервного
копирования и согласованного хостинга — см. [deploy/README.md](deploy/README.md).

### Распределённый контур

```powershell
# В отдельных процессах/окружениях:
$env:NODRIX_DATABASE_URL = "postgresql+psycopg://nodrix:password@127.0.0.1:5432/nodrix"
$env:NODRIX_BROKER_URL = "redis://127.0.0.1:6379/0"
$env:NODRIX_CONFIG = "$PWD\config\nodrix.local-postgres-celery.example.json"
.venv\Scripts\python -m platform_app.api:create_app_from_config --factory ...
.venv\Scripts\python -m celery -A platform_app.celery_tasks:celery_app worker --loglevel=INFO --pool=solo --concurrency=1
```

Перенос SQLite в пустую PostgreSQL-БД с проверкой и откатом:

```powershell
$env:NODRIX_DATABASE_URL = "postgresql+psycopg://nodrix:password@127.0.0.1:5432/nodrix"
.venv\Scripts\python -m platform_app.pg_migrate "$env:LOCALAPPDATA\AIWorkflow\local.sqlite3"
```

Подробно — [config/README.md](config/README.md), [deploy/README.md](deploy/README.md).

## Проверки

Из корня после сборки. Для браузерных тестов нужен Edge. Тестовые серверы
создают временные БД и используют порты 5197 (локальный профиль) и 5198
(публичный).

```powershell
$env:PYTHONPATH = "$PWD/src;$PWD"
$env:PATH = "$PWD\.venv\Scripts;$PWD\web\node_modules\.bin;$env:PATH"
foreach ($suite in 'engine','intelligence','connectors','runner','e2e') {
    .venv\Scripts\python -m unittest discover -s "tests/$suite"
    if ($LASTEXITCODE) { throw $suite }
}
node web/node_modules/@playwright/test/cli.js test -c playwright.local.mjs --fully-parallel --timeout=30000
node web/node_modules/@playwright/test/cli.js test -c playwright.public.mjs --fully-parallel --timeout=45000
```

Опциональные живые проверки (явно включаются окружением; без него пропускаются):

```powershell
# Реальный публичный GitHub только на чтение:
$env:NODRIX_TEST_LIVE_GITHUB = "1"
.venv\Scripts\python -m unittest tests.connectors.test_github_live -v

# PostgreSQL должен быть поднят; тест создаёт и удаляет отдельные схемы:
$env:NODRIX_TEST_PG_URL = "postgresql+psycopg://nodrix@127.0.0.1:5432/nodrix_test"
.venv\Scripts\python -m unittest tests.e2e.test_postgres_live -v

# Redis >= 6 и установленный requirements.saas.lock:
$env:NODRIX_TEST_REDIS_URL = "redis://127.0.0.1:6379/0"
.venv\Scripts\python -m unittest tests.e2e.test_celery_live -v
```

В этой рабочей копии отдельно проверены: публичный GitHub PR через живой
read-only HTTP (без токена), PostgreSQL 17.4 API и миграция, Redis 8.12 +
Celery 5.7 worker end-to-end. Ключей реальных LLM-провайдеров и проверенной
одноразовой VM в окружении нет; соответствующие внешние приёмки не выдаются
за выполненные.

## Резервное копирование

Остановите сервер перед копированием SQLite. Назначение — новый файл вне Git.
Утилита проверяет целостность, внешние ключи, количества строк, digest версий
и полный дамп.

```powershell
$env:PYTHONPATH = 'src;.'
$db = Join-Path $env:LOCALAPPDATA 'AIWorkflow/local.sqlite3'
.venv\Scripts\python -m platform_app.backup $db "$db.backup"
.venv\Scripts\python -m platform_app.backup "$db.backup" "$db.restored"
```

Для PostgreSQL используйте `pg_dump` в отдельное хранилище и периодически
восстанавливайте в чистую БД; команды и порядок отката — в
[deploy/README.md](deploy/README.md). Автоматическое ежедневное расписание не
включено до выбора внешнего стенда владельцем.

## Архитектура и документация

- [HANDOFF.md](HANDOFF.md) — передача, полный чек-лист и внешние блокеры.
- [Roadmap.md](Roadmap.md) — принятые этапы и фактические проверки.
- [RESUME.md](RESUME.md) — последняя точка продолжения.
- [TZ.md](TZ.md), [Architecture.md](Architecture.md), [contracts/V1.md](contracts/V1.md) — требования, архитектура и HTTP-контракт.
- [DSL.md](DSL.md), [Design.md](Design.md), [Questions.md](Questions.md) — язык, интерфейс и решения владельца.
- [agents/platform/STATUS.md](agents/platform/STATUS.md) и статусы ролей — журнал хода работ.
- [config/README.md](config/README.md) — доверенная конфигурация, PostgreSQL/Celery.
- [deploy/README.md](deploy/README.md) — эксплуатация, TLS, резервные копии и алерты.
- [docs/DEMO.md](docs/DEMO.md) — сквозной показ для портфолио, инженерные решения и измеренные результаты.
