# Возобновление · 2026-12-23 18:33 · main (ZIP без Git) · рабочая копия
Добавлен опциональный live-тест `tests/connectors/test_github_live.py` (включается `NODRIX_TEST_LIVE_GITHUB=1`): без токена прочитан публичный PR `octocat/Hello-World` через `GitHub.pull/review/report`, SHA и свежесть сверены; 1/1 OK. В `config.py` добавлена поддержка `github.tokenLimit` (0–8000) для явного бюджета webhook/LLM-анализа; `api.import_pr` использует его, если привязка содержит пятый элемент. Мир/подпись/повторные доставки не менялись. Далее: реальный webhook-стенд с токеном/секретом остаётся внешним блокером.

# Возобновление · 2026-12-23 17:08 · feature/connectors
Код 0f45f91487129b4a1dbd5153ae78c8a26a084d5e. До записи статуса изменения —  M agents/connectors/STATUS.md.
M1–M5, доступная часть EXT готова. 6b033fe GitHub, 884ce89 мир, 0f45f91 execute и проверки. В main 4071729 нет подключения узлов в платформе.
PowerShell из корня: $env:PYTHONPATH='src' затем python -m unittest discover -s tests/connectors — 17/17 OK. git diff --cached --check чисто.
01 подключить connectors.CONFIG_SCHEMAS (JSON Schema config) и connectors.execute(request, ports). ports.workspace_id, authorize(runId, executionId) обязательны. workspaceId из запроса отклоняется.
pr_diff {}. При ручном импорте GitHub.pull(7, token) сохранить repoId, number, baseSha, headSha. Для события использовать Delivery. resolve_pr(runId, executionId) возвращает (GitHub, snapshot, token) из разрешённой привязки запуска. Не брать из inputs.
Выход содержит снимок, mode=static, diff, findings[{file,line,message,reason}], partial, omitted[{file,reason}]. Проверяются добавленные breakpoint() и конечные пробелы. Перед показом GitHub.report(output, token) добавляет stale и currentHeadSha. При сбое свежесть неизвестна.
Бюджет 256 КиБ, до 100 замечаний. При 300 файлах возможны пропуски без имён, при ответе свыше 16 МиБ анализ пропущен. Для этих случаев file=null. 03 отображать содержимое как текст.
world_action {"seed":42,"limit":100} → seed, rules, initial, actions, result (goal, 15 ходов, 3 ресурса). ports.decide(observation, monotonic_deadline) опционален, обязан сам соблюдать срок. По умолчанию локальный сценарий. connectors.world.replay(output) проверяет журнал без LLM.
01 сохранить выход в снимке узла, миграция для узлов не нужна. Для webhook нужна транзакция deliveries + run по описанию ниже. 12 одновременных запросов дали 1×202 и 11×200 с блокировкой в тестовом порте. Реальная БД и сквозной UI не проверены.
DNS восстановился, повтор HTTPS octocat/Hello-World завершился TimeoutError. Следующий шаг 01 — git show feature/connectors:agents/connectors/STATUS.md и подключение портов.
Блокеры — публичный HTTPS-стенд отсутствует, таймаут GitHub API, подключение реестра и БД у 01.

# Возобновление · 2026-12-23 17:07 · feature/connectors
Код 0f45f91487129b4a1dbd5153ae78c8a26a084d5e. До записи статуса изменения —  M agents/connectors/STATUS.md.
DNS восстановился, 17/17 OK. Далее — python с GitHub.pull, review и report на публичном примере octocat/Hello-World.
Блокеры — публичный HTTPS-стенд отсутствует,  подключение реестра и БД у 01.

# Возобновление · 2026-12-23 17:07 · feature/connectors
Код 0f45f91487129b4a1dbd5153ae78c8a26a084d5e. До записи статуса изменения —  M agents/connectors/STATUS.md.
17/17 OK включая 12 одновременных доставок через тестовый порт. Далее — python -c 'import socket' и проверка разрешения api.github.com, финальная передача.
Блокеры — публичный HTTPS-стенд отсутствует, DNS GitHub, подключение реестра и БД у 01.

# Возобновление · 2026-12-23 17:07 · feature/connectors
Код 884ce89219ad027d9048cc8f2d4cdd7a6ec6610e. До записи статуса изменения —  M agents/connectors/STATUS.md,  M src/connectors/github.py,  M tests/connectors/test_github.py, ?? src/connectors/__init__.py, ?? tests/connectors/test_execute.py.
16/16 OK до добавления конкурентного повтора. Далее — python -m unittest discover -s tests/connectors, проверка DNS и передача.
Блокеры — публичный HTTPS-стенд отсутствует, DNS GitHub, подключение реестра и БД у 01.

# Возобновление · 2026-12-23 17:06 · feature/connectors
Код 884ce89219ad027d9048cc8f2d4cdd7a6ec6610e. До записи статуса изменения —  M agents/connectors/STATUS.md,  M src/connectors/github.py, ?? src/connectors/__init__.py, ?? tests/connectors/test_execute.py.
Добавлены проверки доступа, срока и привязки PR. Далее — python -m unittest discover -s tests/connectors и повтор DNS.
Блокеры — публичный HTTPS-стенд отсутствует, DNS GitHub, подключение реестра и БД у 01.

# Возобновление · 2026-12-23 17:06 · feature/connectors
Код 884ce89219ad027d9048cc8f2d4cdd7a6ec6610e. До записи статуса изменения —  M agents/connectors/STATUS.md,  M src/connectors/github.py, ?? src/connectors/__init__.py.
Схемы и execute добавлены, предыдущие 12 проверок прошли до правок. Далее — добавить тесты и python -m unittest discover -s tests/connectors.
Блокеры — публичный HTTPS-стенд отсутствует, DNS GitHub, подключение реестра и БД у 01.

# Возобновление · 2026-12-23 11:52 · feature/connectors
Последний SHA кода 884ce89219ad027d9048cc8f2d4cdd7a6ec6610e. Незакоммиченные файлы кода и тестов — нет. Обновлён agents/connectors/STATUS.md.
M3b 8/8 OK, M4b 4/4 OK. Мир зафиксирован.
Блокеры — DNS api.github.com (11001), нет согласованного публичного HTTPS-стенда. Реестр, БД и HTTP у 01.
Далее — git status -sb, добавить схемы конфигурации и execute V1 для обоих узлов.

# Возобновление · 2026-12-23 11:52 · feature/connectors
Последний SHA кода 6b033fe439f061f0ca32ea220e041fc081442769. Незакоммиченные файлы кода и тестов — ?? src/connectors/world.py, ?? tests/connectors/test_world.py. Обновлён agents/connectors/STATUS.md.
M3b импорт по номеру, сравнение SHA, частичный отчёт и свежесть. 8/8 OK. M4b мир, журнал, повтор, конфликт и цель за 15 ходов. test_world.py 4/4 OK.
Блокеры — DNS api.github.com (11001), нет согласованного публичного HTTPS-стенда. Реестр, БД и HTTP у 01.
Далее — git diff и git status, зафиксировать мир, затем execute и схемы V1, проверки изоляции и повторов.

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
