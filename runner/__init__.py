"""RUN v1. Only inert demo data is supported."""
from datetime import UTC, datetime
from io import BytesIO
from uuid import UUID, uuid4


def _error(code, message, retryable=False):
    return {"error": {"code": code, "message": message, "retryable": retryable}}


def _demo(snapshot, deadline):
    try:
        end = datetime.fromisoformat(deadline)
        if end.utcoffset() != UTC.utcoffset(None):
            raise ValueError
    except (ValueError, TypeError):
        return _error("INVALID_INPUT", "Требуется срок UTC")
    if datetime.now(UTC) >= end:
        return _error("TIMEOUT", "Превышено время выполнения", True)
    if not isinstance(snapshot, dict) or type(snapshot.get("passed")) is not bool:
        return _error("INVALID_INPUT", "Для demo требуется логическое passed")
    return {"passed": snapshot["passed"], "mode": "demo"}


def execute(request, ports):
    """Registry entry point for demo-pr. Never accept a command or a real profile."""
    if request.get("type") == "apply_patch_test" and request.get("config") == {"profile": "vm"}:
        from .controller import patch_node
        return patch_node(request, ports)
    if request.get("type") != "test" or request.get("config") != {"profile": "demo"}:
        return _error("RUNNER_DENIED", "Изолированная среда недоступна")
    inputs = request.get("inputs")
    if not isinstance(inputs, dict) or len(inputs) != 1:
        return _error("INVALID_INPUT", "Ожидается один вход demo")
    result = _demo(next(iter(inputs.values())), request.get("deadline"))
    if "error" in result:
        return result
    return {"output": result, "artifacts": []}


def run(request, *, snapshots, patches, artifacts):
    """Internal demo API. Caller supplies attempt-scoped, authorized maps only."""
    if request.get("profile") != "demo":
        return _error("SANDBOX_UNAVAILABLE", "Изолированная среда недоступна")
    fields = {"executionId", "snapshotId", "profile", "deadline"}
    if set(request) - {"patchId"} != fields:
        return _error("INVALID_INPUT", "Неверные поля задания")
    try:
        for key in ("executionId", "snapshotId", "patchId"):
            if key in request and str(UUID(request[key])) != request[key]:
                raise ValueError
    except (ValueError, TypeError, AttributeError):
        return _error("INVALID_INPUT", "Требуется UUID")
    snapshot = snapshots.get(request["snapshotId"])
    patch = patches.get(request["patchId"]) if "patchId" in request else None
    if snapshot is None or ("patchId" in request and not isinstance(patch, bytes)):
        return _error("RUNNER_DENIED", "Снимок или патч недоступен")

    # Only the temporary in-memory log models the lifetime of a workspace.
    with BytesIO() as scratch:
        result = _demo(snapshot, request["deadline"])
        if "error" in result:
            return result
        scratch.write(b"demo: passed\n" if result["passed"] else b"demo: failed\n")
        if scratch.tell() + len(patch or b"") > 1048576:
            return _error("OUTPUT_LIMIT", "Вывод превышает 1 МиБ. Сократите патч")
        log_id = str(uuid4())
        outputs = {log_id: scratch.getvalue()}
        result.update(logId=log_id, exitCode=0 if result["passed"] else 1, durationMs=0)
        if patch is not None:
            result["diffId"] = str(uuid4())
            outputs[result["diffId"]] = patch
        artifacts.update(outputs)
        return result
