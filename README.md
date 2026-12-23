# Nodrix на Windows

Проверено на Python 3.14.11 и Node.js 26.15.1. PowerShell, корень основной копии. Для первой установки нужны реестры пакетов. Символ & в имени каталога мешает npm run build, поэтому вызываем локальные пакеты через node.

~~~powershell
Set-Location 'D:\AI Workflow & Coding Platform'
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.lock
.venv\Scripts\python -m pip check
Push-Location web
npm.cmd ci --no-audit --no-fund --ignore-scripts
node node_modules/typescript/bin/tsc
node node_modules/vite/bin/vite.js build
Pop-Location
~~~

## Запуск

~~~powershell
.venv\Scripts\python -m uvicorn platform_app.api:create_app --factory --app-dir src --host 127.0.0.1 --port 8000 --no-access-log
~~~

Откройте [редактор](http://127.0.0.1:8000/). Остановить процесс можно через Ctrl+C. Повторный запуск требует только последней команды. Один процесс на одну БД, без --reload и дополнительных workers. При запуске сервер применяет миграции SQLite 001–004 к %LOCALAPPDATA%\AIWorkflow\local.sqlite3. Для запуска hello откройте пример и нажмите «Запустить», затем «Начать». Для demo-pr используйте [граф](contracts/fixtures/demo-pr/definition.json) и [вход](contracts/fixtures/demo-pr/input.json).

По умолчанию локальная сессия даёт права владельца любому локальному клиенту. Не открывайте порт другим компьютерам. Данные, документы, входы, результаты и патчи записываются без шифрования в SQLite. Не загружайте секреты. Модели и GitHub отключены без серверных привязок [V1](contracts/V1.md). Исполнение кода в VM отключено. При отмене или таймауте сервер блокирует запись позднего результата. Уже начатый сетевой вызов может продолжаться до возврата из адаптера.

## Проверки

В корне после сборки. Для браузерных тестов нужен установленный Edge. Для каждого прогона создаётся своя временная БД. Сервер тестов использует порт 5197.

~~~powershell
$env:PYTHONPATH="$PWD/src;$PWD"
$env:PATH="$PWD/.venv/Scripts;$env:PATH"
foreach ($suite in 'engine','intelligence','connectors','runner','e2e') {
    .venv\Scripts\python -m unittest discover -s "tests/$suite"
    if ($LASTEXITCODE) { throw $suite }
}
node web/node_modules/@playwright/test/cli.js test -c playwright.local.mjs --fully-parallel --timeout=30000
~~~

## Копия и восстановление

Остановите сервер перед копированием. Назначение должно быть новым файлом. Утилита проверяет целостность SQLite, внешние ключи, содержимое таблиц и хеши версий. При ошибке не используйте полученный файл. Для пробного восстановления повторите копирование из резервного файла в новый файл. Проверьте копию до замены рабочей БД. Храните резерв отдельно в закрытой папке.

~~~powershell
$env:PYTHONPATH='src;.'
$db = Join-Path $env:LOCALAPPDATA 'AIWorkflow/local.sqlite3'
.venv\Scripts\python -m platform_app.backup $db "$db.backup"
.venv\Scripts\python -m platform_app.backup "$db.backup" "$db.restored"
~~~
