# EXT · M2 · локальный источник demo-pr

Часть 05 готова к передаче. Ветка feature/connectors, первый пакет acb6c2d ещё не слит в main b262b27. База контрактов 0517d13. Сравнение git diff HEAD main -- contracts не выявило изменений. Общая приёмка M2 остаётся у 01.

- 01 подключить connectors.demo.demo_pr_input(passed=False) для fix и demo_pr_input(passed=True) для ok как источник input запуска demo-pr. Каждый вызов читает отдельный объект из contracts/fixtures/demo-pr/{input,input-true}.json в локальной копии проекта. Нужен каталог фикстур. Только для явно выбранной имитации, без сети, токена и выполнения тестов проекта.
- Результат {"diff":"- return 1\n+ return 2","passed":false} или тот же diff с true. Узел diff имеет тип input (01). Передать результат без обёртки. 03 обозначить имитацию в интерфейсе. Изменения V1, миграции и регистрация pr_diff не требуются.
- Блокер сквозной проверки на main b262b27 — src/platform_app/examples.py планирует только hello, запуск demo-pr возвращает 503 по STATUS платформы. 01 нужны планировщик 02 и подключение исполнителей review/test 04/06. Реальное перекрытие, падение worker и отмену при повторе здесь не проверяли.
- Новые файлы src/connectors/demo.py и tests/connectors/test_demo.py. PowerShell из корня worktree, Python 3.14.11

    $env:PYTHONPATH='src'
    python -m unittest discover -s tests/connectors -v

5/5 OK, включая сравнение входов с выходом diff обоих финальных снимков V1, независимость повторных чтений и отказ при неверном типе passed. Это сверка фикстур, DAG не исполнялся. Следующий пакет EXT — M3b после согласования с 01.

# EXT · первый пакет GitHub

Готов к интеграции 01. База 0517d13, ветка feature/connectors. Коммит acb6c2d.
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
