# Nodrix · возобновление работы

На момент передачи все пять feature-веток объединены в main. Базовая ревизия 2f70cf5, последний код f5e1c0b. В архиве достаточно одной копии. Старые указания в STATUS о слиянии, ошибке Knowledge() и недоступности DSL относятся к предыдущим ревизиям. Позднейшие коммиты и рабочие изменения имеют приоритет.

1. Прочти [HANDOFF.md](HANDOFF.md) и текущую запись ниже. Для запуска используй [README.md](README.md) из фактической папки проекта.
2. Если есть Git, сверь git status -sb, git log -3 --oneline, git diff, git diff --cached и новые файлы. При нескольких worktree проверь git worktree list и состояние нужной ветки. В распакованном ZIP истории Git нет.
3. При работе одной сессией возьми следующий доступный пункт HANDOFF. Для параллельной работы используй [роли](AGENTS.md) и соответствующий agents/<роль>/STATUS.md. Старая история чатов не требуется.

## Текущая запись

- **2026-12-23 18:38 · рабочая копия (ZIP без Git).** Реализованы доверенная JSON-конфигурация и примеры, публичные аккаунты/сессии/CSRF/SMTP-reset, пространства и роли, квоты/fair queue/retention/audit/metrics/health, публичная страница и кабинет, PostgreSQL-схема и проверенный перенос SQLite→PG, Redis+Celery worker, CI workflow, deploy/docs. Миграции 001–006; ключевые новые файлы: `src/platform_app/{config,accounts,mailer,operations,queueing,celery_tasks,postgres_schema,pg_migrate}.py`, `web/{auth,landing,public_server}.tsx|py`, `tests/e2e/test_{saas,config,queue,postgres_live,celery_live,real_rag}.py`, `requirements.saas.lock`, `config/`, `deploy/`, `docs/DEMO.md`.
- **Финальный прогон:** default Python — engine 10, intelligence 28, connectors 18 (1 live skip), runner 20, e2e 39 (4 live skip) = **115**, OK, 5 skipped; сборка `tsc`+Vite OK; Playwright Edge local **15/15**, public **5/5**; живые: PostgreSQL 17.4 **3/3**, Redis 8.12+Celery 5.7 **1/1**, публичный GitHub read-only **1/1**. PostgreSQL/Redis-бинарники были взяты во временную `data/tools` только для локальной проверки; после проверки сервисы остановлены, каталог инструментов удалён и не входит в проект.
- **Незакоммичено:** всё перечисленное (Git в PATH отсутствует; ZIP без истории). **Внешние блокеры:** реальная LLM/разрешённый платный endpoint, токен и стенд GitHub webhook, выбранный гипервизор/образ/watchdog для VM, согласованный TLS-хостинг/домен/бюджет и запуск CI на внешнем раннере. Подробности и результаты — в [HANDOFF.md](HANDOFF.md), [Roadmap.md](Roadmap.md), [README.md](README.md), [docs/DEMO.md](docs/DEMO.md) и [agents/platform/STATUS.md](agents/platform/STATUS.md). Следующий доступный шаг: подключить реальный LLM-endpoint и закрыть живые сценарии M3a/M3b/M4a; без VM M4c остаётся закрытым отказом.
- Прямые статусы ролей — [01](agents/platform/STATUS.md), [02](agents/engine/STATUS.md), [03](agents/web/STATUS.md), [04](agents/ai/STATUS.md), [05](agents/connectors/STATUS.md), [06](agents/runner/STATUS.md).

## Как сохранять дальше

Перед долгой операцией и после значимого изменения исполнитель обновляет верх STATUS.md своей роли. Координатор либо единственный бот обновляет «Текущую запись» здесь после интеграции и до остановки. Укажи дату, ревизию, изменённые пути и незакоммиченное, сделанное, команды и результаты, внешние зависимости и ближайшее действие. При внезапном обрыве сверяй состояние файлов с записью. Локальные данные пользователя и ключи в записи не включать.
