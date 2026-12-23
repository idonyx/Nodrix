# RUN · первый пакет передан на проверку 01

База 0517d13, ветка feature/runner. SHA пакета — git rev-parse feature/runner.
Зона — runner/, tests/runner/, agents/runner/STATUS.md. Модель угроз в runner/README.md.

- Для реестра 01 подключить runner.execute(request, ports) только для test с testConfig из V1 (profile=demo). Один вход от diff. Ошибка утверждения даёт passed=false. Оба финала совпали с общими примерами.
- runner.run(request, *, snapshots, patches, artifacts) имитирует внутренний формат V1. Нужны словари конкретной попытки после проверки прав и принадлежности проекта у 01. Хранение, метаданные артефактов и срок жизни остаются у платформы.
- Согласовать у 01 разделение ошибок. Для profile=vm внутренний ответ содержит error.code=SANDBOX_UNAVAILABLE по Architecture, на уровне execute отказ RUNNER_DENIED по runner-denied.json. Оба без повтора. Схема и БД не менялись. apply_patch_test пока не регистрировать.
- Для M4 нужны привязка snapshotId и patchId к базовому SHA от 01/04/05, сигнал отмены от 01, выделенная VM, выбранный гипервизор и образ. Профиль vm.json декларативный и отключён. Реальное исполнение заблокировано до M4c.

Из корня worktree выполнено `python -B -m unittest discover -s tests/runner -v` — 4 из 4 OK.
Проверены ветки demo-pr, отказ без изоляции, недоступные ссылки, неверный ввод, TIMEOUT,
закрытие буфера после успеха обработки и таймаута, отдельный diff, сохранность входа и лимит вывода.
Код задания не запускался. Удаление VM, ограничения гостя, отмена, SHA и применение патча не проверялись.
