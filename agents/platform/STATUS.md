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
