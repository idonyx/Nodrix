# RUN · M2 · передача 01

feature/runner от af04ce6. SHA передачи — git log -1 --format=%H feature/runner -- agents/runner/STATUS.md.
Сверено с main b262b27, contracts/ без изменений. Для реестра 01 готов runner.execute(request, ports)
из корневого пакета runner, тип test, testConfig V1, profile=demo. Достаточно ports={}.
Новых зависимостей времени исполнения и миграций нет.

Проверка из корня RUN с чистым worktree 04 c8a89ba (после объединения достаточно src).
~~~powershell
$env:PYTHONPATH='D:\AI-worktrees\ai\src'
python -B -m unittest discover -s tests/runner -v
~~~
5/5 OK. tests/runner/test_demo.py запускает оба demo-обработчика review и test
в двух потоках с барьером при чтении входа. Для обеих фикстур выходы совпали
с succeeded-fix и succeeded-ok, вход сохранён. Без intelligence совместный тест пропускается.
Перекрытие вызовов обеспечил тестовый пул. Код PR не исполняется.

Блокер сквозной приёмки M2 у 01 на b262b27 — demo-pr возвращает 503,
dispatcher.py выбирает только ready[0]. Нужны подключение обоих обработчиков,
пул и проверка ветвления, сбоя worker и отмены при retry через платформу.
Общий этап открыт. M4 не начинался.
## RUN · первый пакет af04ce6 передан на проверку 01

База 0517d13, ветка feature/runner.
Зона — runner/, tests/runner/, agents/runner/STATUS.md. Модель угроз в runner/README.md.

- Для реестра 01 подключить runner.execute(request, ports) только для test с testConfig из V1 (profile=demo). Один вход от diff. Ошибка утверждения даёт passed=false. Оба финала совпали с общими примерами.
- runner.run(request, *, snapshots, patches, artifacts) имитирует внутренний формат V1. Нужны словари конкретной попытки после проверки прав и принадлежности проекта у 01. Хранение, метаданные артефактов и срок жизни остаются у платформы.
- Согласовать у 01 разделение ошибок. Для profile=vm внутренний ответ содержит error.code=SANDBOX_UNAVAILABLE по Architecture, на уровне execute отказ RUNNER_DENIED по runner-denied.json. Оба без повтора. Схема и БД не менялись. apply_patch_test пока не регистрировать.
- Для M4 нужны привязка snapshotId и patchId к базовому SHA от 01/04/05, сигнал отмены от 01, выделенная VM, выбранный гипервизор и образ. Профиль vm.json декларативный и отключён. Реальное исполнение заблокировано до M4c.

Из корня worktree выполнено `python -B -m unittest discover -s tests/runner -v` — 4 из 4 OK.
Проверены ветки demo-pr, отказ без изоляции, недоступные ссылки, неверный ввод, TIMEOUT,
закрытие буфера после успеха обработки и таймаута, отдельный diff, сохранность входа и лимит вывода.
Код задания не запускался. Удаление VM, ограничения гостя, отмена, SHA и применение патча не проверялись.
