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


    def test_delivery(self):
        import hmac
        import secrets
        from uuid import uuid4
        from connectors.github import GitHub
        binding = [GitHub(101, 202, "example/demo"), "", secrets.token_bytes(), None]
        self.open(worker=False, github=binding)
        draft = self.c.post(self.base+"/workflows", json=dict(name="pr",definition=examples.hello)).json()
        binding[3] = self.c.post(self.base+"/workflows/"+draft["id"]+"/versions",
                                 json={"revision":1}).json()["versionId"]
        raw = Path("tests/connectors/pr.json").read_bytes()
        headers = {"X-GitHub-Event":"pull_request","X-GitHub-Delivery":str(uuid4()),
                   "X-Hub-Signature-256":"sha256="+hmac.digest(binding[2],raw,"sha256").hex()}
        for code in (202, 200):
            self.assertEqual(self.c.post("/api/v1/hooks/github",content=raw,headers=headers).status_code, code)
        self.assertEqual(self.c.post("/api/v1/hooks/github",content=raw+b" ",headers=headers).status_code,401)
        self.assertEqual(len(self.c.get(self.base+"/runs").json()["items"]),1)

    def test_world(self):
        from connectors.world import replay
        self.open()
        graph = examples.fixture("hello/definition")
        graph["nodes"][1].update(type="world_action",config={"seed":42})
        result = self.wait(self.start(graph,{}))["result"]
        self.assertEqual(replay(result),result)

    def test_budget_and_search(self):
        from intelligence import Model
        from unittest.mock import patch
        self.open(models={"local":Model("http://127.0.0.1/chat","test",10,lambda _:20)})
        doc = self.c.post(self.base+"/documents",json=dict(name="test.md",text="Nodrix")).json()
        graph = examples.fixture("hello/definition")
        graph["nodes"][1].update(type="llm",config=dict(provider="local",query="Nodrix"))
        with patch("intelligence.post",return_value=(200,dict(
                choices=[dict(message=dict(content="yes"))],
                usage=dict(prompt_tokens=5,completion_tokens=2)))):
            run = self.wait(self.start(graph,{}))
        self.assertEqual(run["result"]["sources"][0]["documentId"],doc["id"])
        self.assertEqual(len(run["usage"]),1)
        self.assertEqual(run["usage"][0]["outputTokens"],2)

    def test_patch_without_vm(self):
        import json
        from intelligence import Model
        from runner.controller import Scope, Snapshot
        from unittest.mock import patch
        from uuid import uuid4

        sources = {}
        self.open(models={"local": Model("http://127.0.0.1/chat", "test", 10, lambda _: 20)},
                  snapshots=sources)
        graph = examples.fixture("hello/definition")
        graph["nodes"][1].update(type="propose_patch",config=dict(
            provider="local",baseSha="a"*40, task="change", files=["file.py"]))
        graph["nodes"][2].update(type="apply_patch_test",config=dict(profile="vm"))
        draft = self.c.post(self.base+"/workflows",json=dict(name="patch",definition=graph)).json()
        v = self.c.post(self.base+"/workflows/"+draft["id"]+"/versions",json={"revision":1}).json()
        version = v["versionId"]
        scope = Scope(self.base.split("/")[-1],draft["id"],str(uuid4()),str(uuid4()))
        files = {"file.py":b"return 1\n","check":b"constant"}
        sources[version] = Snapshot(scope,str(uuid4()),"a"*40,files,frozenset(["check"]))
        payload = json.dumps({"files":{"file.py":"return 2\n"}})
        with patch("intelligence.post",return_value=(200,{"choices":[{"message":{"content":payload}}]})):
            run = self.c.post(self.base+"/runs",json=dict(versionId=version,input={},tokenLimit=100),
                              headers={"Idempotency-Key":"patch"}).json()
            saved = self.wait(self.base+"/runs/"+run["runId"],"failed")
        self.assertEqual(saved["error"]["code"], "RUNNER_DENIED", saved)
        artifact = self.c.get(self.base+"/artifacts/"+saved["artifacts"][0]["id"])
        self.assertIn(b"+return 2",artifact.content)
        self.assertEqual(files["file.py"],b"return 1\n")

    def test_pinned_pr(self):
        import json
        from unittest.mock import patch
        from connectors.github import GitHub
        binding = [GitHub(101,202,"example/demo"),"",b"",None]
        self.open(github=binding)
        graph = examples.fixture("hello/definition")
        graph["nodes"][1].update(type="pr_diff",config={})
        draft = self.c.post(self.base+"/workflows",json=dict(name="PR",definition=graph)).json()
        binding[3] = self.c.post(self.base+"/workflows/"+draft["id"]+"/versions",
                                 json={"revision":1}).json()["versionId"]
        base = dict(sha="a"*40,repo=dict(id=202,full_name="example/demo"))
        pull = dict(number=7,base=base,head=dict(sha="b"*40))
        comparison = dict(base_commit=base,files=[dict(filename="main.py",
                          patch="@@ -1 +1 @@\n-old\n+breakpoint()")])
        with patch.object(GitHub,"_get",side_effect=[
                json.dumps(pull),json.dumps(comparison),json.dumps(dict(pull,head=dict(sha="c"*40)))]):
            run = self.c.post(self.base+"/pulls/7",json={}).json()
            url = self.base+"/runs/"+run["runId"]
            self.assertEqual(self.wait(url)["result"]["findings"][0]["file"],"main.py")
            report = self.c.get(url+"/report").json()
            self.assertTrue(report["stale"])
            self.assertEqual(report["headSha"],"b"*40)

    def test_timeout_retry(self):
        def execute(req, ports):
            if req["type"]=="input" and req["attempt"]==1:
                time.sleep(1.3)
            return examples.execute(req,ports)
        self.open(execute)
        graph = examples.fixture("hello/definition")
        graph["nodes"][0].update(timeoutSec=1,retry=dict(maxAttempts=2,baseSec=0))
        url = self.start(graph,{})
        self.assertEqual(self.wait(url)["status"],"succeeded")
        attempts = self.c.get(url+"/attempts").json()["items"]
        self.assertEqual(attempts[0]["error"]["code"],"TIMEOUT")
        self.assertEqual(attempts[1]["attempt"],2)
