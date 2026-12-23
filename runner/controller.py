"""Controller protocol rehearsal. No production transport or host execution path."""
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from threading import Event, Lock
from time import monotonic, sleep
from uuid import UUID, uuid4

from . import _error
from .snapshot import MIB, apply_patch, validate_files


@dataclass(frozen=True)
class Scope:
    workspace: str
    project: str
    user: str
    execution: str


@dataclass(frozen=True)
class Snapshot:
    scope: Scope
    id: str
    revision: str
    files: dict
    tests: frozenset[str]


@dataclass(frozen=True)
class Patch:
    scope: Scope
    id: str
    snapshot_id: str
    base_sha: str
    selected: frozenset[str]
    diff: bytes
    digest: str


def prepare(request, scope, snapshot, patch=None):
    """The platform issues attempt-scoped records after ACL and revision checks."""
    expected = dict(executionId=scope.execution, snapshotId=snapshot.id)
    if patch is not None:
        expected["patchId"] = patch.id
    if (snapshot.scope != scope or (patch is not None and
            (patch.scope != scope or patch.snapshot_id != snapshot.id))
            or set(request) != expected.keys() | {"profile", "deadline"}
            or any(request[k] != v for k, v in expected.items())):
        raise PermissionError
    for value in (*expected.values(), scope.workspace, scope.project, scope.user):
        if type(value) is not str or str(UUID(value)) != value:
            raise PermissionError
    validate_files(snapshot.files)
    files = snapshot.files.copy()
    if not snapshot.tests or not snapshot.tests <= files.keys():
        raise ValueError("Нужен фиксированный набор тестов")
    versions = {"before": files}
    if patch is not None:
        if not patch.selected <= files.keys() or patch.selected & snapshot.tests:
            raise PermissionError
        versions["after"] = apply_patch(files, patch.diff, selected=patch.selected,
                                        revision=snapshot.revision, base_sha=patch.base_sha,
                                        digest=patch.digest)
    return versions


class Failure(Exception):
    pass


class DemoController:
    """One local rehearsal slot. Fake backend methods must be bounded and nonblocking."""
    def __init__(self, backend):
        self.backend = backend
        self.slot = Lock()
        self.quarantined = None

    def compare(self, request, *, scope, snapshot, cancelled: Event, artifacts, patch=None):
        if request.get("profile") != "demo" or self.backend is None:
            return _error("SANDBOX_UNAVAILABLE", "Изолированная среда недоступна")
        if not self.slot.acquire(blocking=False):
            return _error("RUNNER_BUSY", "Повторите после освобождения слота", True)
        try:
            if self.quarantined:
                raise Failure("CLEANUP_FAILED", "Слот заблокирован до проверки удаления среды")
            try:
                end = datetime.fromisoformat(request["deadline"])
                if end.utcoffset() != UTC.utcoffset(None):
                    raise ValueError
                deadline = monotonic() + min(60, (end - datetime.now(UTC)).total_seconds())
            except (KeyError, ValueError, TypeError):
                return _error("INVALID_INPUT", "Требуется срок UTC")

            def check():
                if cancelled.is_set():
                    raise Failure("CANCELLED", "Попытка отменена")
                if monotonic() >= deadline:
                    raise Failure("TIMEOUT", "Истёк срок попытки. Сократите тесты", True)

            check()
            try:
                versions = prepare(request, scope, snapshot, patch)
            except PermissionError:
                return _error("RUNNER_DENIED", "Недоступное задание")
            except (TypeError, ValueError, AttributeError):
                return _error("INVALID_INPUT", "Проверьте SHA, пути, контекст и лимиты снимка")
            pending = {}
            metadata = []

            def save(kind, data):
                key = str(uuid4())
                pending[key] = data
                metadata.append(dict(id=key, kind=kind, sizeBytes=len(data),
                                     sha256=sha256(data).hexdigest()))
                return key

            output = {}
            budget = MIB
            for phase, files in versions.items():
                check()
                start = monotonic()
                code, log = self._trial(files, snapshot.tests, deadline, check, budget)
                budget -= len(log)
                output[phase] = dict(passed=code == 0, exitCode=code, logId=save("log", log),
                                     durationMs=int((monotonic()-start)*1000), mode="demo")
            if patch:
                output["after"]["diffId"] = save("diff", patch.diff)
            check()
            artifacts.update(pending)
            return dict(output=output, artifacts=metadata)
        except Failure as exc:
            return _error(*exc.args)
        except Exception:
            return _error("RUNNER_FAILED", "Сбой контроллера")
        finally:
            self.slot.release()

    def _trial(self, files, tests, deadline, check, budget):
        job = str(uuid4())
        log = bytearray()
        try:
            self.backend.start(job, files, tests, deadline, dict(vCPU=1, memoryMiB=1024, pids=128, outputBytes=budget))
            while True:
                check()
                chunk, code = self.backend.poll(job)
                if type(chunk) is not bytes or len(chunk) > budget - len(log):
                    raise Failure("OUTPUT_LIMIT", "Сократите суммарный вывод до 1 МиБ")
                log.extend(chunk)
                if code is None:
                    if not chunk:
                        sleep(0.01)
                    continue
                if type(code) is not int or code not in (0, 1):
                    raise Failure("RUNNER_FAILED", "Нештатное завершение тестов")
                return code, bytes(log)
        finally:
            self.quarantined = job
            try:
                if self.backend.destroy(job) is True:
                    self.quarantined = None
            except Exception:
                raise Failure("CLEANUP_FAILED", "Ошибка удаления среды") from None
            if self.quarantined:
                raise Failure("CLEANUP_FAILED", "Не подтверждено удаление среды")
