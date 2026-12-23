import json
import unittest
from pathlib import Path

import engine


def fixture(name):
    return json.loads(
        (
            Path(__file__).resolve().parents[2]
            / "contracts/fixtures"
            / (name + ".json")
        ).read_text("utf8")
    )


class Editor(unittest.TestCase):
    def test_api(self):
        for req, res in [
            ("hello/source", "hello/parsed"),
            ("dsl/reference-request", "dsl/reference-response"),
            ("dsl/duplicate-request", "dsl/duplicate-response"),
        ]:
            self.assertEqual(engine.parse(**fixture(req)), fixture(res))
        for name in ("hello", "demo-pr"):
            d = fixture(name + "/definition")
            self.assertEqual(engine.validate(d)["issues"], [])
            self.assertEqual(engine.parse(**engine.format(d))["definition"], d)
        s = fixture("hello/source")["source"].replace("мир", "Nodrix")
        self.assertEqual(engine.format(engine.parse(s)["definition"])["source"], s)
        self.assertEqual(
            engine.validate(fixture("invalid-cycle"))["issues"][0]["code"], "CYCLE"
        )


NOW = "2026-01-01T00:00:00Z"


class Runtime(unittest.TestCase):
    def setUp(self):
        graph = fixture("demo-pr/definition")
        self.nodes = {
            s["id"]: dict(nodeId=s["id"], status="pending", attempt=0)
            for s in graph["nodes"]
        }
        self.run = dict(
            id="r",
            workspaceId="a",
            revision=1,
            status="running",
            definition=graph,
            nodes=list(self.nodes.values()),
        )
        self.nodes["diff"].update(status="succeeded", output={})
        self.spec = graph["nodes"][1]
        self.event = dict(
            runId="r",
            workspaceId="a",
            nodeId="review",
            attempt=1,
            executionId="x",
            workerToken="t",
            output={},
        )

    def start(self):
        self.nodes["review"].update(
            status="running", attempt=1, executionId="x", workerToken="t", startedAt=NOW
        )

    def test_fork_join(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        ready = engine.plan(self.run, NOW)["ready"]
        self.assertEqual(ready, ["review", "tests"])
        self.assertEqual(
            engine.plan(dict(self.run, freeSlots=1), NOW)["ready"], ["review"]
        )
        barrier = Barrier(2, timeout=3)

        def work(k):
            barrier.wait()
            self.nodes[k].update(status="succeeded", output={"passed": False})

        with ThreadPoolExecutor(2) as pool:
            list(pool.map(work, ready))
        self.assertEqual(engine.plan(self.run, NOW)["ready"], ["gate"])
        for flag, yes, no in [(False, "fix", "ok"), (True, "ok", "fix")]:
            for k in ("ok", "fix", "report"):
                self.nodes[k]["status"] = "pending"
            self.nodes["tests"]["output"]["passed"] = flag
            out = engine.execute(
                dict(
                    type="branch",
                    nodeId="gate",
                    config=self.run["definition"]["nodes"][3]["config"],
                    inputs=engine.active_inputs(self.run, "gate"),
                ),
                {},
            )
            self.nodes["gate"].update(status="succeeded", output=out["output"])
            self.assertEqual(
                engine.plan(self.run, NOW),
                dict(ready=[yes], skipped=[no], retryAt=None),
            )
            self.nodes[yes].update(status="succeeded", output={})
            self.assertEqual(engine.plan(self.run, NOW)["ready"], ["report"])
            self.assertEqual(
                set(engine.active_inputs(self.run, "report")), {"review", yes}
            )
            self.nodes["report"]["status"] = "queued"
            self.assertEqual(engine.plan(self.run, NOW)["ready"], [])

    def test_recovery(self):
        self.start()
        self.spec.update(timeoutSec=1, retry=dict(maxAttempts=2))
        t = "2026-01-01T00:00:01Z"
        self.assertEqual(
            engine.plan(self.run, t)["retryAt"], "2026-01-01T00:00:03+00:00"
        )
        run = engine.transition(json.loads(json.dumps(self.run)), t, self.event)
        self.assertEqual(run["nodes"][1]["status"], "retry_wait")
        self.assertEqual(engine.plan(run, t)["retryAt"], "2026-01-01T00:00:03+00:00")
        self.assertIn("review", engine.plan(run, "2026-01-01T00:00:03Z")["ready"])
        self.assertIs(engine.transition(run, t, self.event), run)
        cancelled = engine.transition(dict(run, cancelRequested=True), t)
        self.assertEqual(engine.plan(cancelled, t)["terminal"], "cancelled")
        self.assertEqual(cancelled["nodes"][1]["status"], "cancelled")
        self.assertEqual(self.nodes["review"]["status"], "running")

    def test_isolation(self):
        self.start()
        for key in ("runId", "workspaceId", "executionId", "workerToken", "attempt"):
            self.assertIs(
                engine.transition(self.run, NOW, dict(self.event, **{key: "other"})),
                self.run,
            )
        done = engine.transition(self.run, NOW, self.event)
        self.assertIs(engine.transition(done, NOW, self.event), done)
        self.assertEqual(done["nodes"][1]["status"], "succeeded")

    def test_failure(self):
        self.start()
        self.spec["retry"] = dict(maxAttempts=3)
        self.event["error"] = dict(code="INVALID_INPUT", retryable=True, message="bad")
        failed = engine.transition(self.run, NOW, self.event)
        self.assertEqual(engine.plan(failed, NOW)["terminal"], "failed")
        self.assertEqual(failed["nodes"][2]["status"], "cancelled")


class Language(unittest.TestCase):
    def test_example(self):
        text = (
            (Path(__file__).resolve().parents[2] / "DSL.md")
            .read_text("utf8")
            .split("```text")[2]
            .split("```")[0]
        )
        d = engine.parse(text.replace("\n", "\r\n"))["definition"]
        self.assertEqual(engine.parse(**engine.format(d))["definition"], d)

        def check(inputs):
            return engine.execute(
                dict(
                    type="branch",
                    nodeId="gate",
                    inputs=dict(data=inputs),
                    config=d["nodes"][1]["config"],
                ),
                {},
            )

        self.assertTrue(check(dict(score=80, ready=True))["output"]["selected"])
        self.assertFalse(check(dict(score=79))["output"]["selected"])
        self.assertIn("gate", check({})["error"]["message"])
        self.assertEqual(check(dict(score=True))["error"]["code"], "INVALID_INPUT")

    def test_bad_text(self):
        for s in [
            "node if input {}",
            'node x note {"text":"a","text":"b"}',
            'node x input {} with {"retry":{"maxAttempts":0}}',
            "a" * 131073,
        ]:
            self.assertTrue(engine.parse(s)["issues"])
        for expr in [
            "1 < 2 < 3",
            "(" * 33 + "true" + ")" * 33,
            " or ".join(["true"] * 258),
            "call()",
        ]:
            self.assertTrue(
                engine.parse("node g branch {}\nif g (" + expr + ") -> g else g")[
                    "issues"
                ]
            )

    def test_limits_and_options(self):
        for size in (32, 33):
            source = "node g branch {}\nif g (" + "not " * size + "true) -> g else g"
            result = engine.parse(source)
            if size == 32:
                self.assertEqual(
                    engine.parse(**engine.format(result["definition"])), result
                )
            else:
                self.assertEqual(result["issues"][0]["code"], "DSL_LIMIT")
        source = 'node start input {} with {"timeoutSec":4,"retry":{"maxAttempts":2}}'
        self.assertEqual(
            engine.format(engine.parse(source)["definition"])["source"].strip(), source
        )

    def test_graph_errors(self):
        for change, code in [
            (lambda d: d["edges"].append(d["edges"][0]), "DUPLICATE_EDGE"),
            (lambda d: d["edges"].pop(), "UNREACHABLE"),
            (lambda d: d["nodes"][1].update(type="unknown"), "SCHEMA"),
        ]:
            d = fixture("hello/definition")
            change(d)
            self.assertEqual(engine.validate(d)["issues"][0]["code"], code)
