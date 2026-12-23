"""Validate PR findings and render changes from a trusted snapshot without filesystem access."""
import difflib
import hashlib
import json
from io import StringIO
import re
from ntpath import isreserved
from uuid import UUID

from .calling import unique


def sha(value):
    return isinstance(value, str) and bool(re.fullmatch("[0-9a-f]{40}", value))


def changed_lines(diff):
    files = {}
    path = old_path = line = None
    old = new = 0
    for row in diff.split("\n"):
        if old or new:
            if row.startswith("\\"):
                continue
            if row.startswith((" ", "-")):
                old -= 1
            if row.startswith((" ", "+")):
                if row.startswith("+"):
                    files[path].add(line)
                new -= 1
                line += 1
            if min(old, new) < 0 or not row.startswith((" ", "-", "+")):
                raise ValueError
        elif row.startswith("--- a/"):
            old_path = row[6:]
        elif row.startswith("+++ "):
            path = old_path if row == "+++ /dev/null" else row.removeprefix("+++ b/")
            if not path or path == row:
                raise ValueError
            files.setdefault(path, set())
        elif row.startswith("@@ "):
            match = re.match(r"@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", row)
            if not match or path is None:
                raise ValueError
            old, line, new = map(int, match.groups("1"))
        elif row.startswith("diff --git "):
            old_path = path = None
            label = row[11:]
            if label.startswith('"'):
                path = json.loads(label)
                if not isinstance(path, str) or not path:
                    raise ValueError
                files.setdefault(path, set())
    if old or new:
        raise ValueError
    return files


def report(parent, text):
    data = json.loads(text, object_pairs_hook=unique)
    if not isinstance(data, dict) or set(data) != {"summary", "findings"}:
        raise ValueError
    findings = data["findings"]
    if not isinstance(findings, list) or not isinstance(data["summary"], str) or not data["summary"].strip():
        raise ValueError
    files = changed_lines(parent["diff"])
    for item in findings:
        if not isinstance(item, dict) or set(item) != {"file", "line", "message", "reason"}:
            raise ValueError
        if not all(isinstance(item[k], str) and item[k].strip() for k in ("message", "reason")):
            raise ValueError
        line = item["line"]
        if item["file"] not in files or (line is not None and
                (type(line) is not int or line not in files[item["file"]])):
            raise ValueError
    return dict(data, **{k: parent[k] for k in ("repoId", "number") if k in parent}, mode="llm", sources=[], baseSha=parent["baseSha"], headSha=parent["headSha"],
                partial=parent.get("partial", False), omitted=parent.get("omitted", []))


def selected(config):
    if set(config) != {"provider", "task", "files", "baseSha"} or not sha(config["baseSha"]):
        raise ValueError
    task, paths = config["task"], config["files"]
    if not isinstance(task, str) or not task.strip() or len(task) > 4096:
        raise ValueError
    if not isinstance(paths, list) or not paths or len(paths) != len({x.casefold() for x in paths if isinstance(x, str)}):
        raise ValueError
    for path in paths:
        if not isinstance(path, str) or not re.fullmatch(r"[\w./-]+", path):
            raise ValueError
        for part in path.split("/"):
            if (not part or part.endswith(".") or part.casefold() == ".git"
                    or isreserved(part)):
                raise ValueError
    return paths


def validate_files(files, paths):
    if not isinstance(files, dict) or set(files) != set(paths):
        raise ValueError
    if any(not isinstance(text, str) or "\0" in text or "\r" in text.replace("\r\n", "")
           for text in files.values()):
        raise ValueError
    if sum(len(text.encode()) for text in files.values()) > 1048576:
        raise ValueError


def render(original, response):
    data = json.loads(response, object_pairs_hook=unique)
    if not isinstance(data, dict) or set(data) != {"files"}:
        raise ValueError
    updated = data["files"]
    validate_files(updated, original)
    lines, changed = [], []
    for path, before in original.items():
        after = updated[path]
        if before == after:
            continue
        changed.append(path)
        for line in difflib.unified_diff(StringIO(before).readlines(), StringIO(after).readlines(),
                                         "a/" + path, "b/" + path):
            lines.append(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n")
    raw = "".join(lines).encode()
    if not raw or len(raw) > 1048576:
        raise ValueError
    return raw, changed


def artifact(patch_id, raw):
    return dict(id=str(UUID(patch_id)), kind="patch", sizeBytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
