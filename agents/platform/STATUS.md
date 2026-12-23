### Возобновление · 2026-12-23 19:46 · main · 641c1b6 (origin/main)
Добавлена презентация `docs/Nodrix-presentation.pptx` + PDF (13 слайдов; рендер проверен LibreOffice, исправлены переносы и схема). Ссылки в README/Pages. По решению владельца модели только через API-ключи/endpoint; скачанные llama.cpp/GGUF и экспериментальные файлы удалены, в Git не попали. CI 0efe692 зелёный; CI для 641c1b6 запущен. Рабочих изменений нет.

### Возобновление · 2026-12-23 19:33 · main · 0efe692 (origin/main)
GitHub repo получил описание/темы/homepage; **GitHub Pages** опубликован из `/docs` → <https://idonyx.github.io/Nodrix/> (проверены index, CSS, favicon, media, privacy; мобильная ширина 360 без overflow). Добавлены `/privacy`, favicon, manifest и SEO-hook в приложение. Коммиты 7affae3, 8be7ab9, 0efe692 запушены. CI для 7affae3 success, для 0efe692 выполняется. Рабочие изменения кода отсутствуют; далее только фиксация документации и отслеживание CI.

### Возобновление · 2026-12-23 19:30 · main · 7affae3 (origin/main)
Портативный MinGit 2.56.1 в `data/tools/git`; ветка main запушена в `https://github.com/idonyx/Nodrix.git` (7affae3). GitHub Actions CI на windows-latest **success**: run 51381104130, Python suites и Playwright local/public на чистом раннере. Рабочих изменений кода нет; обновление документации о Git/CI — следующий коммит. Внешние блокеры прежние (LLM, VM, webhook/TLS-стенд, домен/хостинг).

### Возобновление · 2026-12-23 18:38 · main (ZIP без Git) · финальный прогон
Финальная регрессия после последних правок: default Python **115** (engine 10, intelligence 28, connectors 18 — 1 skip, runner 20, e2e 39 — 4 skip), 5 live-тестов пропущены без env. `tsc` и Vite build OK. Edge local **15/15**, public **5/5**. Живые opt-in: PostgreSQL 17.4 **3/3**, Redis 8.12.2+Celery 5.7 **1/1**, GitHub read-only **1/1**. Временные PostgreSQL/Redis в `data/tools` остановлены и удалены; повторные команды — в README/`docs/DEMO.md`. Открыты только внешние ресурсы: реальный LLM-ключ/endpoint, учебный GitHub PR/стенд webhook, одноразовая VM, TLS-хостинг/домен/бюджет и внешний CI/нагрузочный стенд. Git в PATH отсутствует, всё незакоммичено (ZIP).

### Возобновление · 2026-12-23 18:33 · main (ZIP без Git) · рабочая копия
Реализованы: доверенный JSON-конфиг (`config.py`, примеры, проверки), публичные аккаунты/сессии/CSRF/SMTP-восстановление, пространства и роли, квоты/fair queue/retention/аудит/metrics/health, публичная страница и кабинет аккаунта. Добавлены миграции 005–006, `postgres_schema.py`, `pg_migrate.py`, PostgreSQL-совместимый `Database`, `queueing.py` + `celery_tasks.py`. Живые проверки: PostgreSQL 17.4 (`test_postgres_live` 3/3), Redis 8.12 + Celery 5.7 (`test_celery_live` 1/1), публичный GitHub read-only (`test_github_live` 1/1). Браузерные наборы: local 15/15, public 5/5; сборка Vite проходит. `requirements.saas.lock` добавлен. Внешние блокеры: реальная LLM, токен/стенд GitHub webhook, одноразовая VM, TLS-хостинг/домен/CI-раннер. Далее: финальный полный прогон после последних правок и актуализация HANDOFF/Roadmap/RESUME. Git в PATH отсутствует, все изменения не закоммичены (ZIP).

### Возобновление · 2026-12-23 17:49 · main (ZIP без Git) · рабочая копия
В работе публичный SaaS-контур и доверенная конфигурация. Добавлены `config.py`, `mailer.py`, `accounts.py`, `operations.py`, миграция `005_saas.py`; `api.py` и `ports.py` переведены на несколько пространств через `PortRegistry`, добавлены CSRF/cookie-сессии, роли, квоты, retention, health/ready/metrics. Старые Python-наборы проходят (e2e 20/20, engine 10/10, connectors 17/17, runner 20/20; intelligence 21/22 — единственный тест требует отсутствующий в PATH `git`). Новые `test_saas.py` 6/6 и `test_config.py` 3/3 проходят. Незакоммичено всё перечисленное. Нет `git` в PATH, живых моделей/PostgreSQL/Redis/VM. Далее: веб-вход и кабинет, затем ops-контур и полный прогон. Команда профиля: `.venv\Scripts\python -m unittest tests.e2e.test_saas tests.e2e.test_config`.

### Возобновление · 2026-12-23 17:19 · main · ae40c81
Код f5e1c0b, документы ae40c81. Все feature/* объединены, git diff --check чисто. Приняты M1a/M1b/M2/M4b. Проверено 89/89 Python, 15/15 Edge, сборка и рестарт Windows. Блокеры и незавершённый SaaS перечислены в Roadmap. Далее git status -sb и запуск из README командой .venv/Scripts/python -m uvicorn platform_app.api:create_app --factory --app-dir src --host 127.0.0.1 --port 8000 --no-access-log. Без внешних вызовов. Рабочие изменения перед записью [].

### Возобновление · 2026-12-23 17:19 · main · f5e1c0b
Итог f5e1c0b. Приняты все 5 веток, Edge 15/15, Python 89/89 (10+22+17+20+20), pip check и рестарт Windows OK. README, Roadmap, V1 готовы к фиксации. Далее git diff --check и git branch --no-merged. Ограничения — нет реальных моделей, GitHub, VM и SaaS. Миграции 001–004. Пример POST /documents с name и text → 202 id, status ready. Рабочие изменения перед записью [ M Roadmap.md,  M contracts/V1.md, ?? README.md].

### Возобновление · 2026-12-23 17:18 · main · 217d16d
Сборка 10358a6 прошла Edge 15/15 и перезапуск Uvicorn на 5199 с сохранением результата. Python 89/89 до изменения DELETE. Далее .venv/Scripts/python -m unittest discover -s tests/e2e, обновить Roadmap и запуск. Блокеры реальные модели, VM, серверная среда. Рабочие изменения перед записью [ M agents/platform/STATUS.md,  M playwright.local.mjs,  M src/platform_app/api.py,  M tests/e2e/test_integration.py, ?? tests/e2e/browser_server.py].

### Возобновление · 2026-12-23 17:17 · main · 217d16d
DELETE исправлен. Повторный запуск на старой тестовой базе запросил подтверждение замены документа. Сделана изоляция тестовых БД. Далее node web/node_modules/@playwright/test/cli.js test -c playwright.local.mjs. Python 89/89. Повторить рестарт без launcher venv. Рабочие изменения перед записью [ M agents/platform/STATUS.md,  M playwright.local.mjs,  M src/platform_app/api.py,  M tests/e2e/test_integration.py, ?? tests/e2e/browser_server.py].

### Возобновление · 2026-12-23 17:16 · main · 217d16d
Python 89/89. Edge 14/15, DELETE без тела был отклонён 411. Исправлен лимит для DELETE. Далее повтор node web/node_modules/@playwright/test/cli.js test -c playwright.local.mjs, итоговый запуск Windows. Общие ветки приняты, внешних подключений нет. Рабочие изменения перед записью [ M agents/platform/STATUS.md,  M src/platform_app/api.py,  M tests/e2e/test_integration.py].

### Возобновление · 2026-12-23 17:15 · main · 217d16d
Слита 03 10358a6. Изоляция и восстановление 1/1. Тесты ручного PR, устаревшего SHA и retry добавлены. Далее сборка, node web/node_modules/@playwright/test/cli.js test -c playwright.local.mjs, Python по 5 наборам. Нет публичного стенда и VM. Рабочие изменения перед записью [ M tests/e2e/test_integration.py].

### Возобновление · 2026-12-23 17:15 · main · eb2bf95
Слита web b68650e. 004, проверки ролей и восстановление SQLite готовы к .venv/Scripts/python -m unittest discover -s tests/e2e. Ранее Edge 13/13, patch 1/1. Публичный SaaS не проверен. Рабочие изменения перед записью [ M src/platform_app/api.py, ?? migrations/versions/004_audit.py, ?? src/platform_app/backup.py, ?? tests/e2e/test_access.py].

### Возобновление · 2026-12-23 17:14 · main · b660cd0
Edge 13/13, включая серверный мир. Патч 1/1 на подменённой модели, скачивание после отказа VM. Далее тесты прав и резервного копирования через .venv/Scripts/python -m unittest discover -s tests/e2e. Внешнего стенда нет. Рабочие изменения перед записью [ M agents/platform/STATUS.md,  M src/platform_app/ports.py,  M tests/e2e/test_integration.py].

### Возобновление · 2026-12-23 17:13 · main · b660cd0
Принята web fe7358d, до слияния Edge 12/12 и Python 85/85. Далее повтор сборки и node web/node_modules/@playwright/test/cli.js test -c playwright.local.mjs. VM и сервер PostgreSQL не найдены. Рабочие изменения перед записью [].

### Возобновление · 2026-12-23 17:12 · main · 60aa677
Сборка Edge 12/12 с fbef790. Внесены тесты бюджета, доставки и мира. Далее .venv/Scripts/python -m unittest discover -s tests/e2e. Модели подменены, VM и SaaS отсутствуют. Рабочие изменения перед записью [ M agents/platform/STATUS.md,  M playwright.local.mjs,  M src/platform_app/api.py,  M src/platform_app/ports.py,  M tests/e2e/test_integration.py, ?? migrations/versions/003_bindings.py].

### Возобновление · 2026-12-23 17:11 · main · 60aa677
Приняты 0789599 и fbef790. Маршруты разделов и 003 в работе. Ранее Edge 6/6. Далее сборка node node_modules/vite/bin/vite.js build, Edge на 5197, e2e. Внешние службы не подключены. Рабочие изменения перед записью [ M agents/platform/STATUS.md,  M playwright.local.mjs,  M src/platform_app/api.py,  M src/platform_app/ports.py, ?? migrations/versions/003_bindings.py].

### Возобновление · 2026-12-23 17:11 · main · 7c27e86
003 связывает PR и patch с попытками. Настроены порты и подписанный webhook. Предыдущие проверки 13/13, Edge 6/6. Далее проверить 003 и адаптеры через .venv/Scripts/python -m unittest discover -s tests/e2e. Использовать только локальные имитации. Рабочие изменения перед записью [ M src/platform_app/api.py,  M src/platform_app/ports.py, ?? migrations/versions/003_bindings.py].

### Возобновление · 2026-12-23 17:10 · main · 33bd8e7
Edge 6/6 на 5197, e2e 13/13. Миграция 003 в работе. Далее подключить PR и патчи, проверить .venv/Scripts/python -m unittest discover -s tests/e2e. Внешние модели и VM отсутствуют. Рабочие изменения перед записью [ M agents/platform/STATUS.md,  M contracts/v1.schema.json,  M src/platform_app/api.py,  M src/platform_app/examples.py, ?? migrations/versions/003_bindings.py, ?? playwright.local.mjs].

### Возобновление · 2026-12-23 17:09 · main · 33bd8e7
Сборка прошла. Порт 5188 занят отдельным сервером. Проверка с изолированной копией dist на 5197 через node web/node_modules/@playwright/test/cli.js test -c playwright.local.mjs. Дальше привязки PR и патчей. Рабочие изменения перед записью [ M agents/platform/STATUS.md,  M contracts/v1.schema.json,  M src/platform_app/api.py,  M src/platform_app/examples.py, ?? playwright.local.mjs].

### Возобновление · 2026-12-23 17:09 · main · 6e2d516
13/13 e2e включая барьер demo-pr, отмену и рестарт. Edge 5/6. Добавлена диагностика цикла и схемы M3–M4. Следом node node_modules/@playwright/test/cli.js test из web и проверка Ports для снимков. VM не подключена. Рабочие изменения перед записью [ M contracts/v1.schema.json,  M src/platform_app/api.py,  M src/platform_app/examples.py].

### Возобновление · 2026-12-23 17:08 · main · 4071729
Сборка прошла, Edge 5/6 ожидает старый текст цикла. Добавлены тесты параллельности, отмены и позднего ответа. Далее .venv/Scripts/python -m unittest discover -s tests/e2e. Рабочие изменения перед записью [ M agents/platform/STATUS.md,  M contracts/v1.schema.json,  M src/platform_app/api.py,  M src/platform_app/examples.py,  M src/platform_app/ports.py, ?? tests/e2e/test_integration.py].

### Возобновление · 2026-12-23 17:06 · main · 4071729
DSL и Ports 10/10 e2e до подключения planner. Присоединены c79015e, 884ce89, 6a2f759. Реестр и ветвление требуют проверки. Далее .venv/Scripts/python -m unittest discover -s tests/e2e и Edge. Рабочие изменения перед записью [ M agents/platform/STATUS.md,  M contracts/v1.schema.json,  M src/platform_app/api.py,  M src/platform_app/examples.py,  M src/platform_app/ports.py].

### Возобновление · 2026-12-23 17:06 · main · 4313a73
Ports привязан к workspace, DSL подключён. До адаптации 10/10. Ждёт интеграции planner c79015e, далее .venv/Scripts/python -m unittest discover -s tests/e2e. Рабочие изменения перед записью [ M agents/platform/STATUS.md,  M contracts/v1.schema.json,  M src/platform_app/api.py,  M src/platform_app/examples.py,  M src/platform_app/ports.py].

### Возобновление · 2026-12-23 · main · 4313a73

Слиты 02 3985399, 04 49ec819, 05 6b033fe, 06 7c22a4e, 03 c62cc60. Миграция 002, очередь, отмена и документы в main. До второй волны слияний tests/e2e 10/10. После неё изменился Knowledge(workspace_id), запуск до адаптации заблокирован. Следом подключить engine.parse/format/validate и исправить Ports, затем ='src;.' и .venv/Scripts/python -m unittest discover -s tests/e2e. Для сборки web запускать node node_modules/vite/bin/vite.js build из web из-за & в пути.
Незакоммиченные пути перед обновлением статуса — нет. При возврате выполните git status -sb и git diff.

# 01 · Платформа и сборка

M0 · main. Базовая ревизия — корневой коммит (git rev-list --max-parents=0 HEAD). Ветки и папки перечислены в Prompts.md. Реестр типов и владельцев — contracts/V1.md, индекс примеров — contracts/fixtures/index.json.

- git init -b main, git --version, python -V, node -v — Git 2.56.0.windows.4, Python 3.14.11, Node v26.15.1.
- Проверка перед передачей (PowerShell, требуется jsonschema во временном окружении).

```powershell
@'
import json, pathlib, jsonschema
def read(name): return json.loads(pathlib.Path('contracts',name).read_text(encoding='utf8'))
schema = read('v1.schema.json')
V = jsonschema.Draft202012Validator
V.check_schema(schema)
index = read('fixtures/index.json')
for path, name in index.items():
    V(dict(schema, **{'$ref':'#/$defs/'+name}), format_checker=jsonschema.FormatChecker()).validate(read('fixtures/'+path))
print(len(index))
'@ | python -
```

23 примера прошли проверку. Неизвестный параметр input отклонён. Граф hello составлен по DSL.md, demo-pr взят из V1.md. Парсер, API, worker и интеграции не реализованы. До расширения реестра нужны схемы от владельцев. Открытые решения по окружению см. Questions.md.

### 2026-12-23 · M1a · независимая проверка 01

База v1 0517d13, автоматическая проверка 054e4f8. В корне main после установки requirements.lock:

~~~powershell
.venv\Scripts\python -m unittest discover -s tests/e2e -p test_v1_examples.py
~~~

3 теста прошли. Проверены 23 файла по индексу с FormatChecker, согласованность текста, графа и снимков hello, отказ при неизвестной опции input. Отдельная проба миграции 001 во временной БД показала WAL, foreign_keys=1, busy_timeout=5000, запрет UPDATE и DELETE версии, сохранение workspaceId после повторного открытия.

### 2026-12-23 · Проверка восстановления 01

main, API 77fef4e, аварийное завершение 61f5a5b, HTTP b0c8a05.

~~~powershell
$env:PYTHONPATH="src"
.venv\Scripts\python -m unittest discover -s tests/e2e -v
~~~

5/5. В test_local_restart.py отдельный процесс завершён кодом 17 после фиксации running. После открытия той же SQLite и повтора POST один runId, input attempt=2, результат «Привет, мир!». Только чистые узлы hello. Uvicorn на временном порту 127.0.0.1 дал 200 для session и списка, 401 для чужого Origin. Сервер проверки остановлен. TestClient предупреждает о будущем отказе от httpx.

Проверка 04 bfb2b52 в D:\AI-worktrees\ai через python -m unittest discover -s tests/intelligence прошла 6/6. База 0517d13, пути в зоне 04. Слияние после 02 по Roadmap. Реальные модели не проверялись.

### 2026-12-23 · 01 · первый пакет main

Контракт и 23 примера остаются на 0517d13f5b539caf29be6f7819ac39c036ed9f70. Реализация 77fef4e, проверки 61f5a5b и b0c8a05. Windows, Python 3.14.11, из корня:

~~~powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.lock
.venv\Scripts\python -m pip check
$env:PYTHONPATH='src'
.venv\Scripts\python -m unittest discover -s tests/e2e -v
.venv\Scripts\python -m uvicorn platform_app.api:create_app --factory --app-dir src --host 127.0.0.1 --port 8000
~~~

Один процесс. БД %LOCALAPPDATA%\AIWorkflow\local.sqlite3, миграция 001 при старте. GET http://127.0.0.1:8000/api/v1/session проверен через Invoke-RestMethod. Web сохраняет HttpOnly cookie и использует workspaceId в префиксе V1. PUT передаёт revision, name, layout, definition, source, sourceDirty. digest версии — SHA-256 компактного json.dumps({definition,layout}, sort_keys=True, ensure_ascii=True) в UTF-8.


Пока один поток и снимки узлов в runs. create_app принимает planner и executor. Повтор безопасен только для чистых узлов hello. DSL распознаёт точные примеры M0, форматирует hello. Остальные графы вне примеров и запуск demo-pr возвращают 503. В M1a нужны 02 и 03, в M1b — outbox, lease, пул, retry и отмена. Ветка 04 bfb2b52 проверена в D:\AI-worktrees\ai командой python -m unittest discover -s tests/intelligence (6/6). Слияние после 02, реальные модели не подключены.

### 2026-12-23 · M1a · раздача редактора, main 3a6ec74

Уточнения V1 для 03 в 006b5ca, изменений схемы БД нет. После сборки web/dist перезапустить API командой из первого пакета. FastAPI отдаёт /, /app, /app/workflows/{uuid} и /assets. Без сборки работает API. Временная проверка через TestClient с web_dist=Path("D:/AI-worktrees/web/web/dist") на готовой сборке из копии 03 caa906c дала 200 и совпадение байтов index.html, JS и CSS. Браузер и сетевое сохранение из UI не проверялись.

~~~powershell
$env:PYTHONPATH='src'
.venv\Scripts\python -m unittest discover -s tests/e2e -v
~~~

8/8. Проверены прямой вход, защита API, повторное открытие SQLite с неприменённым текстом, сохранение layout и предыдущего графа, отказ версии 422. Блокер 02 — feature/engine на 0517d13, нет реализации parse, format и validate для изменённого hello. После 02 принять 03 и проверить обе правки через API. Текущий UI 03 использует localStorage. M1b не начинался.

### 2026-12-23 · передача M1a · main

03 получает уточнение contracts/V1.md в 006b5ca51ed7b237366dbb42cfda058b7fd23804. Поля POST и PUT, cookie и координаты layout соответствуют существующему API. JSON Schema и БД без изменений. В 3a6ec74 параллельно добавлена раздача web/dist.

~~~powershell
$env:PYTHONPATH='src'
.venv\Scripts\python -m unittest discover -s tests/e2e -v -p 'test_*http.py'
.venv\Scripts\python -m unittest discover -s tests/e2e -v -p test_editor.py
~~~

2/2 и 2/2. Круг hello, диагностика duplicate/reference и цикл проверены на фикстурах. После открытия SQLite сохранились неприменённый DSL, граф и координаты. Отдельно TestClient с web_dist из D:/AI-worktrees/web/web/dist отдал HTML прямой ссылки hello и оба ресурса JS/CSS с 200. Браузерную интеграцию не проверяли.

Блокер 02 — feature/engine на 0517d13. В hello/source.json заменить «Привет, мир!» на «Привет, Марк!» и отправить объект в POST /dsl/parse с сессией в текущем пространстве. Получено 503. Требуются parse, format и validate из 02. Затем подключить 03 (caa906c пока использует localStorage), проверить сохранение и повторное открытие после правок в DSL и на холсте. M1a открыт, перехода к M1b нет.

### M1a · передача 01 после 8cb0f21 (main)

Контракт 006b5ca без изменений. Из корня main:

~~~powershell
$env:PYTHONPATH='src'
.venv\Scripts\python -m unittest discover -s tests/e2e -p test_editor.py
~~~

3/3. TestClient с временной SQLite. Координаты message пережили повторное открытие, устаревшие PUT и POST versions получили 409. После записи согласованной пары source и definition с «Привет, Марк!» GET вернул правки, исходная версия осталась прежней. Обе формы переданы тестом вручную. Полного прогона и браузерной приёмки не было.

Блокер 02 — feature/engine 0517d13. Отдельно воспроизведено с локальной сессией в текущем workspace. Заменить ! на !! в hello/source и вызвать POST /dsl/parse. В hello/definition заменить message.config.text на Edited, вызвать POST /dsl/format, создать с этим графом черновик и вызвать POST /workflows/{id}/validate и /versions с текущей revision для публикации. Все четыре операции кроме создания черновика дают 503. Нужен коммит 02 с parse, format и validate для подключения вместо examples в API. Затем принять сетевой редактор 03 (feature/web caa906c, локальные файлы вне коммита не интегрировались) и пройти оба направления правок в браузере. M1a открыт.

### 2026-12-23 · M1a · список процессов · main ac554b2

V1 006b5ca без изменений. В 03 появился сетевой редактор 63dcb91, база 0517d13. Для 03 доступна прямая ссылка /app/workflows при наличии сборки. Данные API требуют сессии.

~~~powershell
$env:PYTHONPATH='src'
.venv\Scripts\python -m unittest discover -s tests/e2e -p test_editor.py -v
~~~

4/4. Дополнительно Uvicorn на временном порту 127.0.0.1, worker=False, временная SQLite, web_dist=Path("D:/AI-worktrees/web/web/dist"). В Edge через Playwright с чистой сессией открыл /app/workflows после создания 26 hello через API (draft-0 … draft-25), нажал «Ещё», выбрал draft-0, проверил название до и после перезагрузки. Успех. Использована существующая сборка 03, без слияния и пересборки. Временный сервер остановлен.

02 остаётся на 0517d13. POST /dsl/parse с hello/source и заменой ! на !! дал 503. Для приёмки нужны parse, format и validate от 02, затем подключение 03 к ним вместо локального разбора и проверка правок двумя способами. Маршруты истории и отмена относятся к M1b.
