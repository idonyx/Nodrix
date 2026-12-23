"""Static checks over added lines only. No evaluation or external calls."""

import json
import re


def _findings(path, patch):
    line = None
    for row in patch.split("\n"):
        match = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", row)
        if match:
            line = int(match[1])
        elif line is not None and row.startswith((" ", "+")):
            if row.startswith("+"):
                code = row[1:].rstrip("\r")
                if path.endswith(".py") and code.strip() == "breakpoint()":
                    yield dict(file=path, line=line, message="Вызов breakpoint()",
                               reason="При включённом отладчике выполнение может остановиться.")
                if code.endswith((" ", "\t")):
                    yield dict(file=path, line=line, message="Пробел в конце строки",
                               reason="Лишние пробелы могут вызвать отказ git diff --check.")
            line += 1


def analyze(snapshot, files, budget, omitted_reason=None):
    if not isinstance(files, list):
        raise ValueError("Invalid comparison")
    omitted, chunks, findings = [], [], []
    if omitted_reason or len(files) >= 300:
        omitted.append(dict(file=None, reason=omitted_reason or "possible_file_limit"))
    for entry in files:
        path, patch = entry["filename"], entry.get("patch")
        if not isinstance(path, str) or not path:
            raise ValueError("Invalid filename")
        if not isinstance(patch, str) or not patch:
            omitted.append(dict(file=path, reason="no_patch"))
            continue
        chunk = f"diff --git {json.dumps(path, ensure_ascii=False)}\n{patch}\n"
        size = len(chunk.encode())
        if size > budget:
            omitted.append(dict(file=path, reason="byte_limit"))
            continue
        budget -= size
        chunks.append(chunk)
        for finding in _findings(path, patch):
            if len(findings) == 100:
                omitted.append(dict(file=path, reason="finding_limit"))
                break
            findings.append(finding)
    return dict(repoId=snapshot["repoId"], number=snapshot["number"],
                baseSha=snapshot["baseSha"], headSha=snapshot["headSha"],
                mode="static", diff="".join(chunks), findings=findings,
                partial=bool(omitted), omitted=omitted)
