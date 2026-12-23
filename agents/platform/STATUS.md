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
