import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from time import monotonic, sleep
from unittest.mock import patch

import engine

try:
    from platform_app.api import create_app
except ModuleNotFoundError as e:
    if e.name != "platform_app":
        raise
    create_app = None


@unittest.skipUnless(create_app, "Requires merged platform")
class Platform(unittest.TestCase):
    def test_dispatch(self):
        from fastapi.testclient import TestClient
        from platform_app.examples import fixture

        barrier = Barrier(2, timeout=3)

        def execute(request, ports):
            kind = request["type"]
            if kind == "branch":
                return engine.execute(request, ports)
            if kind in ("review", "test"):
                barrier.wait()
            inputs = request["inputs"]
            if kind == "input":
                out = inputs
            elif kind == "review":
                out = {"summary": "demo"}
            elif kind == "test":
                out = inputs["diff"]
            elif kind == "note":
                out = request["config"]
            else:
                out = inputs
            return dict(output=out, artifacts=[])

        with TemporaryDirectory() as folder, patch("platform_app.ports.Knowledge"):
            app = create_app(
                Path(folder) / "engine.sqlite", planner=engine.plan, executor=execute
            )
            with TestClient(app, base_url="http://127.0.0.1") as client:
                api = (
                    "/api/v1/workspaces/"
                    + client.get("/api/v1/session").json()["workspaceId"]
                )
                d = fixture("demo-pr/definition")
                draft = client.post(
                    api + "/workflows",
                    json=dict(name="demo", definition=d, **engine.format(d)),
                ).json()
                version = client.post(
                    api + "/workflows/" + draft["id"] + "/versions",
                    json=dict(revision=draft["revision"]),
                ).json()
                for selected in (True, False):
                    run = client.post(
                        api + "/runs",
                        json=dict(
                            versionId=version["versionId"],
                            input=dict(passed=selected),
                            tokenLimit=0,
                        ),
                        headers={"Idempotency-Key": str(selected)},
                    ).json()
                    until = monotonic() + 8
                    while True:
                        saved = client.get(api + "/runs/" + run["runId"]).json()
                        if (
                            saved["status"] not in ("queued", "running")
                            or monotonic() > until
                        ):
                            break
                        sleep(0.05)
                    self.assertEqual(saved["status"], "succeeded", saved)
                    report = next(n for n in saved["nodes"] if n["nodeId"] == "report")
                    self.assertEqual(report["attempt"], 1)
                    self.assertEqual(
                        set(report["output"]), {"review", "ok" if selected else "fix"}
                    )
