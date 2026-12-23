# EXT · первый пакет GitHub

Готов к интеграции 01. База 0517d13, ветка feature/connectors. Итоговый SHA — git rev-parse feature/connectors.
Код src/connectors/github.py, синтетическое тело tests/connectors/pr.json, проверки tests/connectors/test_github.py. Зависимостей сверх стандартной библиотеки нет.

## Передача 01

- Для POST /api/v1/hooks/github передать GitHub(101, 202, "example/demo").webhook(body, headers, secret, register). Нужны исходные байты, регистронезависимые заголовки, непустой секрет в байтах и доверенная привязка установки к workspace и разрешённому репозиторию. Лимит тела до чтения обеспечивает API. Не журналировать ключи.
- RegisterDelivery вызывается синхронно. Пример register(101, {"deliveryId":"00000000-0000-4000-8000-000000000001","repoId":202,"number":7,"baseSha":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","headSha":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","action":"opened"}). Внешние ID установки и репозитория числовые. Подтвердить тип repoId при включении схемы.
- 01 реализует в одной транзакции проверку привязки, уникальность deliveries(installation_id, delivery_id) и создание запуска с неизменяемым входом V1. True после commit → 202, False только при повторе → 200 без запуска. Ошибка → rollback и исключение, недоступность БД → 503. Миграция 01 по Architecture.md при отсутствии таблицы и ограничения. Изменений V1 не требуется.
- Подпись неверна → 401, чужая привязка → 404, некорректные поля → 422, неподдерживаемые события и действия → 200 без регистрации. Адаптер возвращает код, HTTP-ответ оформляет 01.
- Worker вызывает GitHub.diff(delivery, token, max_bytes=limit) после commit. Нужны токен чтения содержимого и лимит байтов от платформы. GET compare по двум SHA возвращает текст. Превышение лимита → OverflowError, не показывать как полный diff. Для M3b остаются частичный результат с перечнем пропусков, ручной импорт, проверка свежести head и схема pr_diff.

## Проверка из корня worktree

PowerShell, Python 3.14.11

    $env:PYTHONPATH='src'
    python -m unittest discover -s tests/connectors -v

3/3 OK. Неверная подпись до JSON, фильтры, повтор 202 → 200 с одним запуском, synchronize с новым ID и head → 202, путь compare, превышение лимита и отказ при редиректе. Ответ HTTPS подменён данными contracts/fixtures/demo-pr/input.json, регистрация в памяти. Живой GitHub, транзакция БД и конкурентный повтор не проверены. Мир и остановка по лимиту относятся к M4b.
