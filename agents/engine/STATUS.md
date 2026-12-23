## Возобновление · 2026-12-23T17:09:42 · feature/engine · 9df9e3b01e924f27167e0fd39480b69a4199ef82
Готовы DSL, проверка DAG, branch, plan, transition и тесты. Вне Git только tests/engine/.deps (зависимости и копия main для теста, удаление отклонено средой).
10/10 Windows на main 39a5999 с кодом движка из ветки. Ruff check --isolated --select E4,E7,E9,F,I src/engine tests/engine/test*.py прошёл.
Команда в этой копии с Python из .venv платформы — $env:PYTHONPATH='src;tests/engine/.deps/main/src;tests/engine/.deps/main'; python -X utf8 -m unittest discover -s tests/engine -v
Без platform_app тест dispatcher пропускается. С ним проверены HTTP DSL, SQLite, ThreadPool, Barrier, зарегистрированные demo исполнители без подмены Knowledge.
Блокер Knowledge исправлен 01. Далее 01 — git merge feature/engine и повтор команды с PYTHONPATH=src;. в объединённой копии.
demo-pr после diff выдаёт review + tests, после tests — gate. false даёт skipped ok, ready fix. После review и fix один report. true меняет ok и fix местами.
Сохранять skipped и ready как skipped и queued атомарно по revision. Передавать freeSlots при ограничении и cancelRequested при отмене. Входы — active_inputs(snapshot,node_id).
Для отдельного восстановления transition(snapshot,now,event=None) возвращает снимок. Событие содержит runId, nodeId, attempt, executionId, workerToken, workspaceId при наличии, output либо error. Внутренние поля попытки присоединять из БД, не отдавать клиенту. Миграция V1 не нужна. Диспетчер 01 уже ведёт попытки сам.
Реальные провайдеры, изоляция HTTP между аккаунтами и стенд M5 не проверены. Отрицательная проверка workspaceId выполнена на уровне событий.

## Возобновление · 2026-12-23T17:09:26 · feature/engine · d0d4c56
10/10 с demo исполнителями main 39a5999, HTTP DSL, barrier. Локально STATUS, dsl.py, test_dispatch.py и .deps. Далее git diff --check. Блокеров кода нет.
## Возобновление · 2026-12-23T17:09:15 · feature/engine · d0d4c56
10/10 без подмены Knowledge. Локально STATUS, test_dispatch.py, .deps. Далее python -m unittest discover -s tests/engine с исполнителями main 39a5999.
## Возобновление · 2026-12-23T17:08:48 · feature/engine · d0d4c56
main 39a5999 исправил Knowledge. 10/10 с подменой. STATUS и .deps вне коммита. Далее git archive 39a5999 и повтор без подмены.
## Возобновление · 2026-12-23T17:08:37 · feature/engine · d0d4c56
Код d0d4c56 готов. 10/10 с mock Knowledge. Локально STATUS и временная .deps. Блокер 01 — Knowledge без workspace_id. Далее git status -sb.
## Возобновление · 2026-12-23T17:08:11 · feature/engine · c79015e
10/10 с mock Knowledge. Локально STATUS, dsl.py, graph.py, planner.py, test_api.py, test_dispatch.py, .deps. Далее git diff --check и коммит. Блокер 01 — Knowledge без workspace_id.
## Возобновление · 2026-12-23T17:07:59 · feature/engine · c79015e
8/8 включая реальный dispatcher с mock Knowledge, main 4071729 требует workspace_id. Локально STATUS, dsl.py, graph.py, test_dispatch.py, .deps. Далее python -m unittest discover -s tests/engine после тестов границ.
## Возобновление · 2026-12-23T17:07:29 · feature/engine · c79015e
Локально STATUS, dsl.py, graph.py, test_dispatch.py, .deps. 7/8, main 4071729 вызывает Knowledge без workspace_id. Далее python -m unittest discover -s tests/engine с mock Knowledge.
## Возобновление · 2026-12-23T17:07:02 · feature/engine · c79015e
Добавлен tests/engine/test_dispatch.py, STATUS, dsl.py, graph.py, .deps вне коммита. 7 тестов прошли, импорт API требует intelligence. Далее git archive main src.
## Возобновление · 2026-12-23T17:06:38 · feature/engine · c79015e
UTF-8 и тесты 7/7. Локально STATUS, dsl.py, graph.py, .deps. Подключение 01. Далее git archive main для проверки API в tests/engine/.deps.
## Возобновление · 2026-12-23T17:06:24 · feature/engine · c79015e
UTF-8 восстановлен, 7/7. Локально STATUS, dsl.py, graph.py, .deps. API у 01. Далее git diff и тест таймаута plan.
## Возобновление · 2026-12-23T17:06:16 · feature/engine · c79015e
Локально STATUS, dsl.py, graph.py и временные .deps. Пределы DSL, сортировка. Сбой импорта из-за кодировки. Далее восстановить UTF-8 и python -m unittest discover -s tests/engine. API подключает 01.
## Возобновление · 2026-12-23 · feature/engine · c79015e
Планировщик и branch закоммичены, 7/7 и Ruff прошли. Вне Git только tests/engine/.deps. Подключение у 01. Далее git diff и проверка пределов DSL.
## Возобновление · 2026-12-23 · feature/engine · 3985399
API parse/format/validate закоммичен. Локально src/engine/*.py и tests/engine/test_api.py — branch, planner, transition, тесты. tests/engine/.deps временные зависимости. unittest 7/7. Подключение dispatcher у 01. Далее git status -sb, git diff и повтор Ruff после форматирования.
# DAG · Движок DAG

Состояние — запланировано. Реализация не начата.

- База и ветка — ожидают M0.
- Следующий шаг — Прочти DSL.md. Реализуй лексер, Pratt parser, интерпретатор и обратную печать в M1. Реализуй чистый валидатор и сортировку Кана. Верни стабильный порядок и диагностику цикла. Создай planner над снимком состояния с fork, branch, skip и join.
- Изменённые пути и решения — пока нет.
- Проверки и результат — не запускались.
- Изменения контракта и зависимости — пока нет.
- Что передать — На двух ветках покажи одновременно готовые узлы, пропуск, сбой и отсутствие двойного join.
