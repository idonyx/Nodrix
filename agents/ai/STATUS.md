# Возобновление · 2026-12-23 18:33 · main (ZIP без Git) · рабочая копия
Добавлены опциональные поля `llm` `instruction` (до 4000) и `handoff: true` (выходы родителей в `previousResults`), обновлены схема V1 и UI параметров. Добавлены `test_http_adapter.py` (реальный loopback HTTP OpenAI-совместимый путь, заголовки, usage, overrun, timeout, внешнее согласие) и `tests/e2e/test_real_rag.py` (документ → worker → HTTP-модель → источники → удаление). Проверено: `tests.intelligence` 28/28, новые HTTP/RAG тесты проходят. Живая реальная LLM-модель и платный внешний endpoint не проверялись — ключей/разрешённого endpoint нет; тестовый loopback не выдаётся за LLM. Далее: прогнать полный набор после правок web/platform.

# Возобновление · 2026-12-23 17:08 · feature/ai · код 0b7a8d6

Перед записью STATUS — .
До записи дерево чистое. M1–M5, доступная часть 04 завершена. 49ec819 — инструменты и бюджет, e0d80b2 — PR и патчи, 0b7a8d6 — изоляция. python -m unittest discover -s tests/intelligence -v — 22/22. git diff --check без ошибок.
Проверены имитации двух провайдеров, конкуренция, неизвестный расход, инъекция в diff, отзыв доступа, удаление и источники, реальный формат analyze от 05 и git apply --check без применения. Модели, SQLite через Ports, VM и публичный стенд не проверены. Платных вызовов нет.
Блокер 01 на main 4071729 — src/platform_app/ports.py вызывает Knowledge() без обязательного workspace_id. Далее git show main:src/platform_app/ports.py и повторить профильную команду после подключения.

## Передача 01 · актуальные дополнения к V1
Для всех узлов кроме demo нужны ports.workspace_id, Knowledge(workspace_id), authorize(runId,executionId) с проверкой активной попытки и принадлежности. Реестр models выдавать в границах пространства. Для внешней передачи требуется явное allow_external=True и HTTPS. Нужен проверенный input_bound(messages), а с инструментами tools_bound(messages,tools). Фактический расход списывает только settle. Для пяти последовательных действий разрешить call_index 0..5 вместо 0..4, включая заключительный ответ. Неизвестный расход удерживать до сверки.
Схемы для регистрации — прежние примеры ниже плюс llm {provider:local,query:порт?,tools:[search_knowledge,read_diff]} → {summary,sources}. tools — непустой уникальный поднабор. До пяти вызовов на узел. Без tools работает прямой поиск. Поля сверх примеров запрещены.
review принимает результат connectors.review.analyze после verify_pr(executionId,parent) у 01 с проверкой репозитория, SHA и содержимого. Выход mode=llm, repoId и number при наличии, baseSha, headSha, partial, omitted, summary, sources, findings[{file,line,message,reason}]. Свежесть перед показом сверяет 05.
propose_patch {provider:local,task:исправить,files:[file.py],baseSha:40 hex} → {snapshotId,patchId,baseSha,files,diff} и артефакт patch. Нужны snapshot(executionId,paths) → {workspaceId,snapshotId,baseSha,files:{file.py:текст}} только из разрешённых обычных файлов без ссылок, save_patch(executionId,snapshotId,baseSha,bytes) → UUID либо отказ при смене SHA. Только правки существующих файлов до 1 МиБ. Миграция 01 — связать артефакт с разрешённым снимком, SHA, пространством и попыткой. Перед запуском повторно проверить SHA. Реальное исполнение у 06.


# Возобновление · 2026-12-23 17:07 · feature/ai · код e0d80b2

Перед записью STATUS —  M src/intelligence/__init__.py,  M tests/intelligence/test_flow.py.
M5 — усилены проверка доступа, запрет инструментов review, контроль total_tokens. PR и патчи 3/3. Блокер Ports 01. Далее python -m unittest discover -s tests/intelligence -v.

# Возобновление · 2026-12-23 17:07 · feature/ai · код 49ec819

Перед записью STATUS —  M agents/ai/STATUS.md,  M src/intelligence/__init__.py, ?? src/intelligence/changes.py, ?? tests/intelligence/test_changes.py.
PR и патчи — python -m unittest discover -s tests/intelligence -p test_changes.py -v 3/3, включая git apply --check. Нет реальных моделей, Ports у 01. Далее git show main:src/platform_app/ports.py и проверка M5.

# Возобновление · 2026-12-23 17:06 · feature/ai · код 49ec819

Перед записью STATUS —  M agents/ai/STATUS.md,  M src/intelligence/__init__.py, ?? src/intelligence/changes.py.
Сохранены PR и патчи, добавлен формат 05 (message, omitted, заголовок JSON). 16/16 до правки. 01 адаптирует Ports к обязательному workspace_id. Далее добавить тесты и выполнить python -m unittest discover -s tests/intelligence -p test_changes.py.

# Возобновление · 2026-12-23 · feature/ai · код 49ec819

Рабочие изменения перед записью STATUS.md —  M src/intelligence/__init__.py, ?? src/intelligence/changes.py.
M3a бюджет и инструменты готовы. PR и патчи в работе. python -m unittest discover -s tests/intelligence — 16/16, новых тестов PR пока нет. На main 4313a73 появились Ports.workspace, Knowledge() и формат 05. Блокер — несовместимость нового конструктора. Далее git show main:src/platform_app/ports.py, вернуть совместимость, проверить diff 05 и патчи.

# 04 · Передача координатору 01 · M3a

feature/ai, первый пакет bfb2b52, база 01 b262b27 включена без переписывания истории. Дополнительно сверен V1 на f147435, изменения затрагивают редактор. SHA передачи — git log -1 --format=%H feature/ai -- agents/ai/STATUS.md.

Доступная часть M3a готова. Сквозная приёмка заблокирована. В src/intelligence/knowledge.py индекс в памяти одного пространства. Knowledge.index(document_id, name, raw) возвращает канонический ID, повторный хеш не дублирует текст. Обновление тем же ID заменяет версию, конфликт с существующим другим документом отклоняется. delete(id) исключает документ из последующих поисков. MD/TXT до 2 МиБ, UTF-8, NFC, SHA-256, абзацы до 1200 символов. Поиск по числу совпавших уникальных слов, до пяти фрагментов, без морфологии.

## Для согласования с 01 до регистрации узлов

В src/intelligence/__init__.py добавлены локальные варианты execute. Все поля config в примерах обязательны, лишние запрещены. query — непустой текст до 4096 символов. sources содержит найденный контекст, не гарантирует подтверждение каждого утверждения модели.

- retrieve {"query":"порт"} → {"sources":[{"documentId":"<UUID>","digest":"<SHA-256>","ordinal":2,"text":"Порт сервиса 8090."}]}. Нумерация с 1.
- tool {"name":"search_knowledge","arguments":{"query":"порт"}} → тот же результат. tool {"name":"read_diff","arguments":{}} при inputs {"selected":{"diff":"+ x"}} → {"diff":"+ x"}. Один вызов на узел, без доступа к путям, произвольным документам или workspaceId. Прямые tool_calls из ответа модели отклоняются. Автономный цикл вызовов модели не реализован.
- llm {"provider":"local","query":"Какой порт сервиса?"} → {"summary":"8090","sources":[…]} в тесте с подменой ответа. provider local или openai. Поиск перед запросом, расчёт границы с контекстом, при пустой выдаче {"summary":"Источники не найдены.","sources":[]} без модели.

## Блокеры и действия 01

- На f147435 нет регистрации этих типов и схем V1. Добавить после согласования. Нужен ports.knowledge, привязанный worker к проверенному workspace. Временный Knowledge не переживает рестарт. Для миграции нужны documents(id, workspace_id, digest, name, status), уникальность (workspace_id,digest), chunks(workspace_id, document_id, digest, ordinal, text, search_vector) с FK к версии и уникальным номером внутри версии. При смене версии атомарно заменить фрагменты. Реализовать API загрузки, списка, удаления и исключение удалённых версий при чтении.
- Не подключены ports.models, reserve и settle, нет транзакционного учёта calls. Требования ниже. Требуются разрешённые подключения двух моделей и проверенные границы токенов. Публикация данных наружу по умолчанию отключена.

## Проверка

Из D:\AI-worktrees\ai на Windows, python -m unittest discover -s tests/intelligence -v — 11/11. tests/intelligence/test_knowledge.py проверяет ответ с фрагментом, удаление, разделение экземпляров, обновление, дедупликацию, top-5, отказ неверным аргументам и отсутствующим портам. Бюджет на тестовом порте, ответы моделей имитированы. БД, реальная авторизация, реальные модели и полный набор не проверялись. M3b не начинался.

## Предыдущая передача · первый пакет
- src/intelligence/__init__.py экспортирует синхронный execute(request, ports). Для demo достаточно ports=None. Обе ветки demo-pr совпадают с V1.
- tests/intelligence/test_review.py. Из корня worktree на Windows, Python 3.14.11, команда python -m unittest discover -s tests/intelligence -v прошла 6/6. Локальный HTTP-сервер тестовый, внешний транспорт подменён. На тестовом порте при остатке 14 два одновременных запроса по 14 дали один вызов и один token_limit. Проверены запрет внешней передачи, tool_denied, timeout, unknown и отказ без границы. Полный набор не запускался.

## Что требуется от 01

1. Подключить review в реестр. Для M0 сохранить demo. Предложение для M3a — config {"type":"object","required":["provider"],"properties":{"provider":{"enum":["demo","local","openai"]}},"additionalProperties":false}. Пример config {"provider":"local"}, inputs {"diff":{"diff":"- return 1\n+ return 2"}} → output {"summary":"Текст ответа модели","sources":[]}, artifacts [], usage по V1. Расширить схему и выбор провайдера после согласования. Формат сохранённых demo не меняется.
2. Передавать ports.models как карту разрешённых подключений provider → Model(endpoint, model, max_tokens, input_bound, api_key, allow_external). Полный URL Chat Completions, локально 127.0.0.1 или ::1, внешне только HTTPS с явным разрешением. Нужна проверенная верхняя граница input_bound(messages) для конкретной модели с учётом шаблона, иначе вернуть None. Ключ только из закрытой конфигурации. Автоматического переключения нет.
3. Миграция 01 по Architecture.md — runs(token_limit, reserved, used), calls(id UUID, execution_id FK, call_index, reserved, usage JSON, status, UNIQUE(execution_id, call_index)). Связь с run и workspace через execution. В одной транзакции reserve(executionId, 0, limit) проверяет принадлежность, уникальность и used + reserved + limit <= token_limit, увеличивает reserved и возвращает новый reservationId. При отказе вернуть None. Повтор не должен запускать второй вызов. Например, reserve(exec, 0, 14) → id при остатке 14.
4. settle(id, usage) идемпотентно переводит резерв в факт. При 8 входных и 2 выходных снять 14, прибавить 10 к used. При unknown оставить резерв до сверки, при превышении сохранить весь факт. Не списывать повторно usage из результата. Жёсткое прерывание по deadline остаётся у worker, таймаут сокета до 60 с на операцию.
