"""Opt-in live Redis + Celery + API worker test.

Set ``NODRIX_TEST_REDIS_URL=redis://127.0.0.1:6379/0`` and optionally
``NODRIX_TEST_CELERY_EXE`` if Redis/Celery are available.  The test spawns a
real Celery solo worker subprocess and a real API scheduler.  It is skipped in
the default SQLite-only run.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from platform_app.api import create_app
from platform_app.examples import hello

ROOT = Path(__file__).resolve().parents[2]
REDIS_URL = os.environ.get("NODRIX_TEST_REDIS_URL")


@unittest.skipUnless(REDIS_URL, "NODRIX_TEST_REDIS_URL is not set")
class CeleryLiveTests(unittest.TestCase):
    def test_api_publishes_and_real_celery_worker_runs_attempts(self):
        import celery  # noqa: F401  (ensures optional dependency is installed)

        folder = Path(self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True)))
        state = folder / "state.sqlite3"
        config = folder / "config.json"
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT / "src") + os.pathsep + str(ROOT)
        env["NODRIX_CONFIG"] = str(config)
        env["NODRIX_TEST_BROKER"] = REDIS_URL
        config.write_text(json.dumps({
            "profile": "local",
            "database": {"path": str(state)},
            "worker": True,
            "queue": {"kind": "celery", "brokerUrlEnv": "NODRIX_TEST_BROKER"},
        }), encoding="utf-8")
        command = [sys.executable, "-m", "celery", "-A",
                   "platform_app.celery_tasks:celery_app", "worker",
                   "--loglevel=WARNING", "--pool=solo", "--concurrency=1"]
        worker = subprocess.Popen(command, cwd=ROOT, env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        lines = []
        try:
            from platform_app.queueing import make_celery
            probe = make_celery(REDIS_URL, name="nodrix-test-probe")
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline:
                if worker.poll() is not None:
                    lines.append(worker.stdout.read() if worker.stdout else "")
                    self.fail("Celery worker exited early:\n" + "\n".join(lines))
                replies = probe.control.ping(timeout=0.5)
                if replies:
                    break
            else:
                self.fail("Celery worker did not become ready")

            with TestClient(create_app(state, worker=True,
                                       queue={"kind": "celery", "brokerUrl": REDIS_URL}),
                            base_url="http://127.0.0.1") as c:
                workspace = c.get("/api/v1/session").json()["workspaceId"]
                base = "/api/v1/workspaces/" + workspace
                draft = c.post(base + "/workflows",
                               json={"name": "celery-live", "definition": hello}).json()
                version = c.post(base + "/workflows/" + draft["id"] + "/versions",
                                 json={"revision": 1}).json()
                started = c.post(base + "/runs", headers={"Idempotency-Key": "celery-live-1"},
                                 json={"versionId": version["versionId"], "input": {}, "tokenLimit": 0})
                self.assertEqual(started.status_code, 202, started.text)
                url = base + "/runs/" + started.json()["runId"]
                saved = None
                for _ in range(400):
                    saved = c.get(url).json()
                    if saved["status"] in ("succeeded", "failed", "cancelled"):
                        break
                    time.sleep(.05)
                self.assertEqual(saved["status"], "succeeded", saved)
                self.assertEqual(saved["result"]["text"], "Привет, мир!")
                with c.app.state.engine.connect() as db:
                    self.assertEqual(db.exec_driver_sql("SELECT count(*) FROM outbox").scalar(), 0)
                    self.assertEqual(db.exec_driver_sql(
                        "SELECT count(*) FROM queue_deliveries").scalar(), 0)
        finally:
            if os.name == "nt":
                # Solo pool normally has no children, but the tree kill also
                # handles any transient helper process before temp cleanup.
                subprocess.run(["taskkill", "/PID", str(worker.pid), "/T", "/F"],
                               capture_output=True, timeout=15)
            elif worker.poll() is None:
                worker.terminate()
            try:
                worker.wait(timeout=10)
            except subprocess.TimeoutExpired:
                worker.kill()
            time.sleep(.3)
            if worker.stdout:
                lines.append(worker.stdout.read())
                worker.stdout.close()
            if lines:
                print("\n".join(lines[-20:]))


if __name__ == "__main__":
    unittest.main()
