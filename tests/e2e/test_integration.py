import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Event

from fastapi.testclient import TestClient
from platform_app import examples
from platform_app.api import create_app


class Integration(unittest.TestCase):
    def open(self, executor=examples.execute, **options):
        folder = self.enterContext(TemporaryDirectory())
        app = create_app(Path(folder)/"db", executor=executor, **options)
        self.c = self.enterContext(TestClient(app, base_url="http://127.0.0.1"))
        self.base = "/api/v1/workspaces/" + self.c.get("/api/v1/session").json()["workspaceId"]

    def start(self, graph, data):
        post = self.c.post
        draft = post(self.base+"/workflows", json=dict(name="test", definition=graph)).json()
        v = post(self.base+"/workflows/"+draft["id"]+"/versions", json={"revision":1}).json()
        r = post(self.base+"/runs", headers={"Idempotency-Key":draft["id"]},
                 json=dict(versionId=v["versionId"], input=data, tokenLimit=100))
        self.assertEqual(r.status_code, 202, r.text)
        return self.base+"/runs/"+r.json()["runId"]

    def wait(self, url, status="succeeded"):
        for _ in range(100):
            run = self.c.get(url).json()
            if run["status"] == status or status == "retry_wait" and any(n["status"] == status for n in run["nodes"]):
                return run
            time.sleep(.05)
        self.fail(str(run))

    def test_parallel(self):
        barrier = Barrier(2, timeout=3)
        def execute(req, ports):
            if req["type"] in ("review", "test"):
                barrier.wait()
            return examples.execute(req, ports)
        self.open(execute)
        for flag, branch in [(True, "ok"), (False, "fix")]:
            url = self.start(examples.fixture("demo-pr/definition"), dict(
                examples.fixture("demo-pr/input"), passed=flag))
            result = self.wait(url)
            self.assertEqual(result["status"], "succeeded", result)
            self.assertEqual(result["result"], examples.fixture("demo-pr/succeeded-"+branch)["result"])
            self.assertEqual(result["nodes"][-1]["attempt"], 1)

    def test_cancel_retry(self):
        self.open(lambda *_: dict(error=dict(code="TEMP", message="retry", retryable=True)))
        graph = examples.fixture("hello/definition")
        graph["nodes"][0]["retry"] = dict(maxAttempts=2, baseSec=2)
        url = self.start(graph, {})
        self.wait(url, "retry_wait")
        self.assertEqual(self.c.post(url+"/cancel").status_code, 202)
        self.assertEqual(self.c.post(url+"/cancel").status_code, 200)
        self.assertEqual(self.c.get(url).json()["status"], "cancelled")

    def test_late(self):
        gate = Event()
        def execute(req, ports):
            gate.wait(3)
            return examples.execute(req, ports)
        self.open(execute)
        url = self.start(examples.hello, {})
        self.wait(url,"running")
        cancelled = self.c.post(url+"/cancel").json()
        gate.set()
        time.sleep(.3)
        self.assertEqual(self.c.get(url).json(), cancelled)

