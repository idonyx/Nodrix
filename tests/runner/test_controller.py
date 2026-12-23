from dataclasses import replace
from hashlib import sha256
from threading import Event
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from runner.controller import DemoController, Patch, Scope, Snapshot, MIB


def uid():
    return str(uuid4())


class FakeVM:
    def __init__(self):
        self.started = {}
        self.removed = []
        self.confirm = True

    def start(self, job, files, tests, deadline, limits):
        self.started[job] = files, tests, deadline, limits

    def poll(self, job):
        return b"demo", int(self.started[job][0]["x"] == b"old\n")

    def destroy(self, job):
        self.removed.append(job)
        return self.confirm


class ControllerTests(TestCase):
    def setUp(self):
        scope = Scope(uid(), uid(), uid(), uid())
        snapshot = Snapshot(scope, uid(), "a"*40, {"x": b"old\n", "check": b"constant\n"},
                            frozenset({"check"}))
        diff = b"--- a/x\n+++ b/x\n@@ -1 +1 @@\n-old\n+new\n"
        change = Patch(scope, uid(), snapshot.id, snapshot.revision, frozenset({"x"}),
                       diff, sha256(diff).hexdigest())
        self.req = dict(executionId=scope.execution, snapshotId=snapshot.id, patchId=change.id,
                        profile="demo", deadline="2099-01-01T00:00:00Z")
        self.kw = dict(scope=scope, snapshot=snapshot, patch=change, cancelled=Event(), artifacts={})
        self.vm = FakeVM()
        self.runner = DemoController(self.vm)

    def compare(self, **kw):
        return self.runner.compare(self.req, **(self.kw | kw))

    def error(self, code, **kw):
        self.assertEqual(self.compare(**kw)["error"]["code"], code)
        self.assertFalse(self.kw["artifacts"])
        self.assertEqual(list(self.vm.started), self.vm.removed)

    def test_compare(self):
        response = self.compare()
        before, after = response["output"].values()
        self.assertFalse(before["passed"])
        self.assertTrue(after["passed"])
        self.assertEqual(after["mode"], "demo")
        self.assertEqual(len(self.vm.started), 2)
        self.assertEqual(list(self.vm.started), self.vm.removed)
        first, second = self.vm.started.values()
        self.assertEqual(first[1:3], second[1:3])
        self.assertEqual(first[0]["check"], second[0]["check"])
        self.assertEqual(first[3], dict(vCPU=1, pids=128, memoryMiB=1024, outputBytes=MIB))
        self.assertEqual(second[3]["outputBytes"], MIB-4)
        self.assertEqual(self.kw["snapshot"].files["x"], b"old\n")
        self.assertEqual(self.kw["artifacts"][after["diffId"]], self.kw["patch"].diff)
        for meta in response["artifacts"]:
            self.assertEqual(meta["sha256"], sha256(self.kw["artifacts"][meta["id"]]).hexdigest())

    def test_pr_without_patch(self):
        del self.req["patchId"]
        self.assertEqual(list(self.compare(patch=None)["output"]), ["before"])
        self.assertEqual(list(self.vm.started), self.vm.removed)

    def test_foreign_references(self):
        for key in ["user", "workspace", "project", "execution"]:
            other = replace(self.kw["scope"], **{key: uid()})
            for record in ["snapshot", "patch"]:
                self.error("RUNNER_DENIED", **{record: replace(self.kw[record], scope=other)})
        change = self.kw["patch"]
        self.error("RUNNER_DENIED", patch=replace(change, snapshot_id=uid()))
        self.error("RUNNER_DENIED", patch=replace(change, selected={"check"}))
        self.error("INVALID_INPUT", patch=replace(change, base_sha="b"*40))
        self.req["command"] = "ignored"
        self.error("RUNNER_DENIED")
        self.assertFalse(self.vm.started)

    def test_vm_disabled(self):
        self.req["profile"] = "vm"
        self.error("SANDBOX_UNAVAILABLE")
        self.assertFalse(self.vm.started)
        self.assertTrue(self.kw["patch"].diff)

    def test_cancel_during_second(self):
        def poll(job):
            if len(self.vm.started) == 2:
                self.kw["cancelled"].set()
            return b"", 0
        self.vm.poll = poll
        self.error("CANCELLED")
        self.assertEqual(len(self.vm.removed), 2)

    def test_deadline(self):
        with patch("runner.controller.monotonic", return_value=0) as clock:
            def poll(job):
                clock.return_value = 61
                return b"", None
            self.vm.poll = poll
            self.error("TIMEOUT")
        self.assertEqual(len(self.vm.removed), 1)

    def test_output_budget(self):
        self.vm.poll = lambda job: (b"x"*(MIB//2+1), 0)
        self.error("OUTPUT_LIMIT")
        self.assertEqual(len(self.vm.removed), 2)

    def test_start_failure(self):
        with patch.object(self.vm, "start", side_effect=RuntimeError("private")):
            reply = self.compare()
        self.assertEqual(reply["error"]["code"], "RUNNER_FAILED")
        self.assertNotIn("private", str(reply))
        self.assertEqual(len(self.vm.removed), 1)

    def test_quarantine(self):
        self.vm.confirm = False
        self.error("CLEANUP_FAILED")
        self.assertEqual(self.runner.quarantined, self.vm.removed[0])
        self.error("CLEANUP_FAILED")
        self.assertEqual(len(self.vm.removed), 1)

    def test_busy(self):
        with self.runner.slot:
            self.error("RUNNER_BUSY")

    def test_patch_node_preflight(self):
        import runner
        from types import SimpleNamespace
        from unittest.mock import Mock

        patch_record = self.kw["patch"]
        resolver = Mock(return_value=(self.kw["scope"], self.kw["snapshot"], patch_record))
        ports = SimpleNamespace(resolve_patch=resolver)
        refs = {k: self.req[k] for k in ("snapshotId", "patchId")}
        req = dict(type="apply_patch_test", config={"profile": "vm"}, runId=uid(),
                   executionId=self.req["executionId"], deadline=self.req["deadline"],
                   inputs={"patch": refs})
        result = runner.execute(req, ports)
        resolver.assert_called_once_with(req["runId"], req["executionId"])
        self.assertEqual(result["error"]["code"], "RUNNER_DENIED")
        self.assertEqual(sha256(patch_record.diff).hexdigest(), patch_record.digest)
        full = dict(refs, files=["x"], baseSha=patch_record.base_sha, diff=patch_record.diff.decode())
        rich = dict(req, inputs={"patch": full})
        self.assertEqual(runner.execute(rich, ports)["error"]["code"], "RUNNER_DENIED")
        full["diff"] = "tampered"
        self.assertEqual(runner.execute(rich, ports)["error"]["code"], "INVALID_INPUT")
        resolver.return_value = (*resolver.return_value[:2], replace(patch_record, base_sha="b"*40))
        self.assertEqual(runner.execute(req, ports)["error"]["code"], "INVALID_INPUT")
        refs["patchId"] = uid()
        self.assertEqual(runner.execute(req, ports)["error"]["code"], "RUNNER_DENIED")
        refs["workspaceId"] = uid()
        self.assertEqual(runner.execute(req, ports)["error"]["code"], "INVALID_INPUT")
        self.assertEqual(resolver.call_count, 5)
        del refs["workspaceId"]
        for exc, code in [(KeyError, "RUNNER_DENIED"), (PermissionError, "RUNNER_DENIED"),
                          (RuntimeError, "RUNNER_FAILED")]:
            resolver.side_effect = exc("private")
            reply = runner.execute(req, ports)
            self.assertEqual(reply["error"]["code"], code)
            self.assertNotIn("private", str(reply))
        self.assertEqual(runner.execute(req, None)["error"]["code"], "RUNNER_DENIED")
