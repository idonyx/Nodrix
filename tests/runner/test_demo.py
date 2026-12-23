import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from importlib.util import find_spec
from io import BytesIO
from threading import Barrier
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import runner


def fixture(name):
    path = Path(__file__).resolve().parents[2] / "contracts/fixtures" / name
    return json.loads(path.read_text(encoding="utf-8"))


class Demo(unittest.TestCase):
    def setUp(self):
        self.snapshot = fixture("demo-pr/input.json")
        self.request = dict(executionId=str(uuid4()), snapshotId=str(uuid4()),
                            profile="demo", deadline="2099-01-01T00:00:00Z")
        self.outputs = {}
        self.data = dict(snapshots={self.request["snapshotId"]: self.snapshot},
                         patches={}, artifacts=self.outputs)

    def test_registry(self):
        node = next(n for n in fixture("demo-pr/definition.json")["nodes"] if n["type"] == "test")
        for source, branch in [("input", "fix"), ("input-true", "ok")]:
            final = fixture(f"demo-pr/succeeded-{branch}.json")
            expected = next(n["output"] for n in final["nodes"] if n["nodeId"] == node["id"])
            req = dict(node, deadline=self.request["deadline"],
                       inputs={"diff": fixture(f"demo-pr/{source}.json")})
            self.assertEqual(runner.execute(req, {}), {"output": expected, "artifacts": []})
        req["inputs"]["diff"]["passed"] = "false"
        self.assertIn("error", runner.execute(req, {}))
        for config in [{"profile": "vm"}, {"profile": "demo", "command": "ignored"}]:
            self.assertEqual(runner.execute(dict(req, config=config), {}), fixture("runner-denied.json"))

    @unittest.skipUnless(find_spec("intelligence"), "M2 requires src from role 04")
    def test_parallel_review_and_test(self):
        import intelligence

        # Both executors must reach input processing before either can finish.
        barrier = Barrier(2, timeout=5)

        class Inputs(dict):
            def values(self):
                if not getattr(self, 'entered', False):
                    self.entered = True
                    barrier.wait()
                return super().values()

        nodes = fixture("demo-pr/definition.json")["nodes"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            for source, branch in [("input", "fix"), ("input-true", "ok")]:
                final = fixture(f"demo-pr/succeeded-{branch}.json")
                expected = {n["nodeId"]: n.get("output") for n in final["nodes"]}
                parent = fixture(f"demo-pr/{source}.json")
                pending = {}
                for kind, handler in [("test", runner.execute), ("review", intelligence.execute)]:
                    spec = next(n for n in nodes if n["type"] == kind)
                    req = dict(runId=final["id"], nodeId=spec["id"], attempt=1,
                               executionId=str(uuid4()), type=kind, config=spec["config"],
                               inputs=Inputs(diff=parent), deadline="2099-01-01T00:00:00+00:00")
                    pending[spec["id"]] = pool.submit(handler, req, {})
                for key, future in pending.items():
                    self.assertEqual(future.result(), {"output": expected[key], "artifacts": []})
                self.assertEqual(parent, expected["diff"])

    def test_denial(self):
        for changes, code in [({"profile": "vm"}, "SANDBOX_UNAVAILABLE"),
                              ({"patchId": str(uuid4())}, "RUNNER_DENIED"),
                              ({"snapshotId": str(uuid4())}, "RUNNER_DENIED"),
                              ({"deadline": "invalid"}, "INVALID_INPUT")]:
            self.assertEqual(runner.run(self.request | changes, **self.data)["error"]["code"], code)
        self.assertFalse(self.outputs)

    def test_timeout_and_cleanup(self):
        with patch("runner.BytesIO", return_value=BytesIO()) as scratch:
            self.request["deadline"] = "2000-01-01T00:00:00Z"
            result = runner.run(self.request, **self.data)
            self.assertTrue(scratch.return_value.closed)
        self.assertEqual(result["error"]["code"], "TIMEOUT")
        self.assertFalse(self.outputs)

    def test_diff(self):
        key = self.request["patchId"] = str(uuid4())
        diff = self.data["patches"][key] = b"--- a/x\n+++ b/x\n@@ -1 +1 @@\n-a\n+b\n"
        with patch("runner.BytesIO", return_value=BytesIO()) as scratch:
            result = runner.run(self.request, **self.data)
            self.assertTrue(scratch.return_value.closed)
        self.assertEqual(self.outputs.pop(result.pop("diffId")), diff)
        self.assertEqual(self.outputs.pop(result.pop("logId")), b"demo: failed\n")
        self.assertEqual(result, dict(passed=False, exitCode=1, mode="demo", durationMs=0))
        self.assertEqual(self.snapshot, fixture("demo-pr/input.json"))
        self.data["patches"][key] = b"x" * 1048576
        self.assertEqual(runner.run(self.request, **self.data)["error"]["code"], "OUTPUT_LIMIT")
        self.assertFalse(self.outputs)
