import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from platform_app.api import create_app
from platform_app.examples import fixture, hello


class PlatformHTTP(unittest.TestCase):
    def test_roundtrip(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "local.db"
            with TestClient(create_app(path, worker=False), base_url="http://127.0.0.1") as c:
                workspace = c.get("/api/v1/session").json()["workspaceId"]
                base = "/api/v1/workspaces/" + workspace
                self.assertEqual(c.get(base + "x/workflows").status_code, 404)
                source = fixture("hello/source")
                parsed = c.post(base + "/dsl/parse", json=source).json()
                self.assertEqual(parsed["definition"], hello)
                workflows = base + "/workflows"
                created = c.post(workflows, json=dict(name="hello", definition=fixture("empty")["definition"]))
                self.assertEqual(created.status_code, 201, created.text)
                url = workflows + "/" + created.json()["id"]
                edit = dict(name="hello", definition=hello, revision=1, layout={}, **source, sourceDirty=True)
                self.assertEqual(c.put(url, json=edit).status_code, 200)
                self.assertEqual(c.post(url + "/versions", json=dict(revision=2)).status_code, 422)
                self.assertEqual(c.put(url, json=edit).status_code, 409)
                edit.update(revision=2, sourceDirty=False)
                self.assertEqual(c.put(url, json=edit).status_code, 200)
                published = c.post(url + "/versions", json=dict(revision=3))
                self.assertEqual(published.status_code, 201, published.text)
                version = published.json()["versionId"]
                edit.update(revision=3, layout={"start": {"x": 1}})
                self.assertEqual(c.put(url, json=edit).status_code, 200)
                self.assertEqual(c.get(base + "/versions/" + version).json()["layout"], {})
                body = dict(versionId=version, input={}, tokenLimit=0)
                headers = {"Idempotency-Key": "repeat"}
                runs = base + "/runs"
                first = c.post(runs, json=body, headers=headers)
                self.assertEqual(first.status_code, 202, first.text)
                self.assertEqual(c.post(runs, json=body, headers=headers).json(), first.json())
                body["tokenLimit"] = 1
                self.assertEqual(c.post(runs, json=body, headers=headers).status_code, 409)

            with TestClient(create_app(path), base_url="http://127.0.0.1") as c:
                self.assertEqual(c.get(url).status_code, 401)
                self.assertEqual(c.get("/api/v1/session").json()["workspaceId"], workspace)
                self.assertEqual(c.get(url).json()["source"], source["source"])
                self.assertEqual(len(c.get(runs).json()["items"]), 1)
                for _ in range(100):
                    run = c.get(runs + "/" + first.json()["runId"]).json()
                    if run["status"] == "succeeded":
                        break
                    time.sleep(.02)
                self.assertEqual(run.get("result"), fixture("hello/succeeded")["result"], run)
