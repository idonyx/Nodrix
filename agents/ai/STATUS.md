# 04 · Передача координатору 01

База 0517d13, feature/ai. Первый пакет review готов к интеграции. SHA пакета — git log -1 --format=%H feature/ai -- agents/ai/STATUS.md.

- src/intelligence/__init__.py экспортирует синхронный execute(request, ports). Для demo достаточно ports=None. Обе ветки demo-pr совпадают с V1.
- tests/intelligence/test_review.py. Из корня worktree на Windows, Python 3.14.11, команда python -m unittest discover -s tests/intelligence -v прошла 6/6. Локальный HTTP-сервер тестовый, внешний транспорт подменён. На тестовом порте при остатке 14 два одновременных запроса по 14 дали один вызов и один token_limit. Проверены запрет внешней передачи, tool_denied, timeout, unknown и отказ без границы. Полный набор не запускался.

## Что требуется от 01

1. Подключить review в реестр. Для M0 сохранить demo. Предложение для M3a — config {"type":"object","required":["provider"],"properties":{"provider":{"enum":["demo","local","openai"]}},"additionalProperties":false}. Пример config {"provider":"local"}, inputs {"diff":{"diff":"- return 1\n+ return 2"}} → output {"summary":"Текст ответа модели","sources":[]}, artifacts [], usage по V1. Расширить схему и выбор провайдера после согласования. Формат сохранённых demo не меняется.
2. Передавать ports.models как карту разрешённых подключений provider → Model(endpoint, model, max_tokens, input_bound, api_key, allow_external). Полный URL Chat Completions, локально 127.0.0.1 или ::1, внешне только HTTPS с явным разрешением. Нужна проверенная верхняя граница input_bound(messages) для конкретной модели с учётом шаблона, иначе вернуть None. Ключ только из закрытой конфигурации. Автоматического переключения нет.
3. Миграция 01 по Architecture.md — runs(token_limit, reserved, used), calls(id UUID, execution_id FK, call_index, reserved, usage JSON, status, UNIQUE(execution_id, call_index)). Связь с run и workspace через execution. В одной транзакции reserve(executionId, 0, limit) проверяет принадлежность, уникальность и used + reserved + limit <= token_limit, увеличивает reserved и возвращает новый reservationId. При отказе вернуть None. Повтор не должен запускать второй вызов. Например, reserve(exec, 0, 14) → id при остатке 14.
4. settle(id, usage) идемпотентно переводит резерв в факт. При 8 входных и 2 выходных снять 14, прибавить 10 к used. При unknown оставить резерв до сверки, при превышении сохранить весь факт. Не списывать повторно usage из результата. Жёсткое прерывание по deadline остаётся у worker, таймаут сокета до 60 с на операцию.

## Открыто

Реальные серверы, модель и её счётчик не выбраны, проверка с ними и транзакционной БД требуется при интеграции. Поиск с источниками, таблицы документов и фрагментов, разрешённые вызовы инструментов — следующий пакет M3a. В review инструменты запрещены, источников нет.
