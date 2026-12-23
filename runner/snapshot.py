"""In-memory regular files only. No filesystem, archive extraction or git commands."""
import ntpath
import re
from hashlib import sha256
from pathlib import PureWindowsPath

MIB = 1 << 20
HUNK = re.compile(rb"@@ -([0-9]{1,7})(?:,([0-9]{1,7}))? \+([0-9]{1,7})(?:,([0-9]{1,7}))? @@[^\n]*\n")


def validate_files(files):
    if type(files) is not dict or not 1 <= len(files) <= 512:
        raise ValueError("Ожидается от 1 до 512 обычных файлов")
    total = 0
    names = set()
    for path, data in files.items():
        if type(path) is not str or len(path) > 240 or type(data) is not bytes:
            raise ValueError("Неверный файл снимка")
        for part in path.split("/"):
            if (not re.fullmatch(r"[\w.-]+", part) or part.endswith(".")
                    or part.lower() == ".git" or ntpath.isreserved(part)):
                raise ValueError("Недопустимый путь снимка")
        key = path.casefold()
        if key in names:
            raise ValueError("Дублирующий путь снимка")
        names.add(key)
        total += len(data)
        if len(data) > MIB or total > 8 * MIB:
            raise ValueError("Сократите снимок до 8 МиБ и каждый файл до 1 МиБ")
    for path in names:
        if any(parent.as_posix() in names for parent in PureWindowsPath(path).parents):
            raise ValueError("Файл пересекается с каталогом")


def _lines(data):
    if not data:
        return []
    if b"\0" in data or b"\r" in data.replace(b"\r\n", b"") or data.count(b"\n") > 50000:
        raise ValueError("Нужен текст LF или CRLF до 50000 строк")
    data.decode("utf8")
    return data.splitlines(keepends=True)


def apply_patch(files, diff, *, selected, revision, base_sha, digest):
    """The revision and patch metadata come from authenticated immutable storage."""
    validate_files(files)
    if type(revision) is not str or not re.fullmatch(r"(?:[a-f0-9]{40}|[a-f0-9]{64})", revision) or revision != base_sha:
        raise ValueError("Базовый SHA изменился")
    if type(diff) is not bytes or not 0 < len(diff) <= MIB or sha256(diff).hexdigest() != digest:
        raise ValueError("Проверьте SHA-256 патча и размер до 1 МиБ")
    if not diff.endswith(b"\n"):
        raise ValueError("Оборванный diff")
    lines = _lines(diff)
    result = files.copy()
    seen = set()
    i = 0
    while i < len(lines):
        old = lines[i]
        path = old[6:-1].decode("utf8")
        if (not old.startswith(b"--- a/") or path not in files or path not in selected
                or path in seen or lines[i+1:i+2] != [b"+++ b/" + old[6:]]):
            raise ValueError("Нужен один diff на выбранный существующий файл без переименования")
        seen.add(path)
        source = _lines(files[path])
        out = []
        cursor = 0
        changed = False
        i += 2
        while i < len(lines) and lines[i].startswith(b"@@"):
            header = HUNK.fullmatch(lines[i])
            if not header:
                raise ValueError("Неверный заголовок блока")
            start, count, new_start, new_count = (int(x or b"1") for x in header.groups())
            pos = start - int(count != 0)
            if not cursor <= pos <= len(source):
                raise ValueError("Блок вне файла или пересекается с предыдущим")
            out.extend(source[cursor:pos])
            cursor = pos
            if len(out) != new_start - int(new_count != 0):
                raise ValueError("Смещение нового блока неверно")
            i += 1
            while count or new_count:
                if i == len(lines) or lines[i][:1] not in (b" ", b"+", b"-"):
                    raise ValueError("Неверный размер блока")
                op, text = lines[i][:1], lines[i][1:]
                if lines[i+1:i+2] == [b"\\ No newline at end of file\n"]:
                    text = text[:-1]
                    i += 1
                if op != b"+":
                    if not count or cursor == len(source) or source[cursor] != text:
                        raise ValueError("Контекст патча не совпал")
                    cursor += 1
                    count -= 1
                if op != b"-":
                    if not new_count:
                        raise ValueError("Лишняя строка блока")
                    out.append(text)
                    new_count -= 1
                changed |= op != b" "
                i += 1
        if not changed:
            raise ValueError("Нет изменений файла")
        result[path] = b"".join(out + source[cursor:])
    validate_files(result)
    return result
