# Nodrix · эксплуатация публичного профиля

Публичный профиль реализован и проверяется локально на изолированной БД и
реальном браузерном сценарии. Публикация в интернет, TLS-терминация, домен и
внешний хостинг требуют отдельного решения владельца; без этого выставлять
порт в интернет нельзя (см. `HANDOFF.md`).

## Минимальный защищённый запуск

1. Установите optional-зависимости для PostgreSQL/Redis/Celery:
   `.venv\Scripts\python -m pip install -r requirements.saas.lock`.
2. Сделайте копию `config/nodrix.public.example.json` → локальный файл вне
   Git, задайте `publicBaseUrl`, `trustedHosts`, `allowedOrigins`, `smtp` и
   имена переменных окружения. Значения секретов не пишите в JSON.
3. Задайте секреты в окружении процесса (не в командной строке, чтобы они не
   попали в историю):
   `OPENAI_API_KEY`, `NODRIX_SMTP_USER`, `NODRIX_SMTP_PASSWORD`,
   `NODRIX_METRICS_TOKEN`, `NODRIX_DATABASE_URL`, `NODRIX_BROKER_URL`.
4. Соберите web (`cd web; node node_modules/typescript/bin/tsc;
   node node_modules/vite/bin/vite.js build`).
5. Запустите API за HTTPS-прокси только на внутреннем интерфейсе:
   ```powershell
   $env:PYTHONPATH = "$PWD/src;$PWD"
   $env:NODRIX_CONFIG = "$PWD\config\nodrix.public.json"
   .venv\Scripts\python -m uvicorn platform_app.api:create_app_from_config --factory `
     --app-dir src --host 127.0.0.1 --port 8000 --proxy-headers --no-access-log
   ```
6. Для распределённой очереди запустите Celery worker из `config/README.md`
   отдельным процессом. На Windows используйте `--pool=solo` или
   `--pool=threads` с проверенным лимитом SQLite; для PostgreSQL concurrency
   можно поднимать по числу ядер.

`deploy/Caddyfile.example` показывает TLS-прокси с заголовками клиента и
переадресацией на локальный Uvicorn. Не публикуйте `<DATABASE_URL>` и
`<BROKER_URL>` в репозитории.

## Проверка живости и наблюдаемость

- `GET /api/v1/health` — процесс жив, без обращения к БД.
- `GET /api/v1/ready` — доступность БД и состояние фонового планировщика;
  при недоступности БД/остановленном потоке отвечает 503.
- `GET /api/v1/metrics` — Prometheus-текст: `nodrix_runs`,
  `nodrix_attempts`, `nodrix_attempts_expired`, `nodrix_queue_oldest_seconds`,
  `nodrix_outbox`, `nodrix_workspaces`, `nodrix_users`, `nodrix_tokens_used`.
  В публичном профиле требуется `X-Metrics-Token` или Bearer-токен из
  `metricsTokenEnv`. Не открывайте метрики без токена.
- `deploy/prometheus-alerts.yml` содержит базовые правила по недоступности,
  росту очереди, просроченным lease и ошибкам. Алерты — часть внешнего
  мониторинга; встроенная отправка уведомлений намеренно не подменяет
  Alertmanager.

## Резервное копирование и откат

SQLite (локальный профиль):

```powershell
$env:PYTHONPATH = "$PWD/src;$PWD"
$db = Join-Path $env:LOCALAPPDATA 'AIWorkflow\local.sqlite3'
.venv\Scripts\python -m platform_app.backup $db "$db.backup-$(Get-Date -Format yyyyMMddHHmm)"
```

Утилита проверяет `integrity_check`, внешние ключи, количества строк, digest
версий и полный дамп перед созданием резерва. Перед копированием остановите
сервер; назначение должно быть новым файлом. Для пробного восстановления
скопируйте резерв в новый файл через `platform_app.backup`, проверьте digest
и только затем заменяйте рабочий файл при остановленном процессе.

PostgreSQL: делайте `pg_dump --format=custom` в отдельное закрытое хранилище
(вне того же диска), а артефакты/документы — в SQLite-БД или в согласованное
объектное хранилище. Для переноса SQLite → PostgreSQL используйте
`platform_app.pg_migrate` (см. `config/README.md`): он копирует в пустую БД и
проверяет хеши/версии/ссылки до commit; при ошибке транзакция откатывается.
Откат релиза: остановите API и worker, восстановите резерв БД в чистый
экземпляр, проверьте `/ready`, выполните smoke-запуск `hello`, только потом
возвращайте трафик. Скрипт автоматического ежедневного задания зависит от
выбранного хостинга и должен быть создан после согласования стенда; локально
расписание не включается.

## Ограничения перед публичным запуском

- Нет согласованного домена, TLS-стенда, внешнего мониторинга и ежедневного
  расписания резервного копирования — это внешние зависимости M5b.
- Реальный LLM-провайдер должен быть настроен доверенной конфигурацией и
  проверен с фактическим ключом; в репозитории ключей нет.
- Проверка кода в одноразовой VM не включена: без подтверждённого
  гипервизора/образа/watchdog `apply_patch_test` обязан вернуть отказ.
- В публичном профиле без SMTP остаётся только явный dev-режим токена
  восстановления; не открывайте его в интернет.
