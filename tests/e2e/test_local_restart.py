import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from fastapi.testclient import TestClient

from platform_app.api import create_app
from platform_app.examples import fixture, hello


def connect(client):
    workspace = client.get("/api/v1/session").json()["workspaceId"]
    return f"/api/v1/workspaces/{workspace}"


class RecoveryTests(unittest.TestCase):
    def test_worker_exit_during_input(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "restart.sqlite"
            with TestClient(create_app(path, worker=False), base_url="http://127.0.0.1") as client:
                api = connect(client)
                draft = client.post(api + "/workflows", json={
                    "name": "hello", "definition": hello, **fixture("hello/source")
                }).json()
                version = client.post(
                    api + "/workflows/" + draft["id"] + "/versions",
                    json={"revision": draft["revision"]},
                ).json()
                body = dict(versionId=version["versionId"], input={}, tokenLimit=0)
                headers = {"Idempotency-Key": "restart"}
                run = client.post(api + "/runs", json=body, headers=headers)
                self.assertEqual(run.status_code, 202)
                url = api + "/runs/" + run.json()["runId"]

            # Terminate only the child between the two dispatcher transactions.
            worker = subprocess.run([sys.executable, "-c", """
import os, sys
from pathlib import Path
from platform_app.db import initialize
from platform_app.dispatcher import tick, work
from platform_app.examples import plan
engine, _ = initialize(Path(sys.argv[1]))
work(engine, tick(engine, plan)[0], lambda request, ports: os._exit(17), None)
""", str(path)], timeout=15)
            self.assertEqual(worker.returncode, 17)

            with TestClient(create_app(path), base_url="http://127.0.0.1") as client:
                self.assertEqual(connect(client), api)
                replay = client.post(api + "/runs", json=body, headers=headers)
                self.assertEqual(replay.json()["runId"], run.json()["runId"])
                deadline = monotonic() + 5
                while True:
                    saved = client.get(url).json()
                    if saved["status"] == "succeeded" or monotonic() >= deadline:
                        break
                    sleep(0.05)
                self.assertEqual(saved["status"], "succeeded")
                self.assertEqual(saved["result"], fixture("hello/succeeded")["result"])
                self.assertEqual(saved["nodes"][0]["attempt"], 2)
                self.assertEqual(len(client.get(api + "/runs").json()["items"]), 1)

