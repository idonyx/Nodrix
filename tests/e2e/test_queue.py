import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from platform_app.api import create_app
from platform_app.dispatcher import mark_published, tick, work
from platform_app.examples import execute, hello, plan
from platform_app.ports import PortRegistry


class QueueTests(unittest.TestCase):
    def test_outbox_marker_prevents_republish_and_worker_claim_is_idempotent(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        with TestClient(create_app(folder / "queue.sqlite3", worker=False),
                        base_url="http://127.0.0.1") as c:
            workspace = c.get("/api/v1/session").json()["workspaceId"]
            base = "/api/v1/workspaces/" + workspace
            draft = c.post(base + "/workflows", json={"name": "q", "definition": hello}).json()
            version = c.post(base + "/workflows/" + draft["id"] + "/versions",
                             json={"revision": 1}).json()
            started = c.post(base + "/runs", headers={"Idempotency-Key": "queue"},
                             json={"versionId": version["versionId"], "input": {}, "tokenLimit": 0})
            self.assertEqual(started.status_code, 202, started.text)
            run_url = base + "/runs/" + started.json()["runId"]
            engine = c.app.state.engine

            first = tick(engine, plan, skip_published=True)
            self.assertEqual(len(first), 1)
            execution = first[0]
            # Broker temporarily unavailable: nothing is marked, so the outbox wins.
            self.assertEqual(tick(engine, plan, skip_published=True), [execution])
            mark_published(engine, execution)
            # Marked until claimed; another scheduler process must not publish again.
            self.assertEqual(tick(engine, plan, skip_published=True), [])
            # Duplicate broker delivery for the same execution is harmless.
            ports = PortRegistry(engine, workspace, {}, None, {})
            work(engine, execution, execute, ports)
            work(engine, execution, execute, ports)
            # The worker only executes one attempt. The scheduler keeps deciding
            # readiness after each completion.
            for _ in range(20):
                saved = c.get(run_url).json()
                if saved["status"] == "succeeded":
                    break
                pending = tick(engine, plan, skip_published=True)
                if not pending:
                    time.sleep(.02)
                    continue
                for next_execution in pending:
                    mark_published(engine, next_execution)
                    work(engine, next_execution, execute, ports)
            for _ in range(100):
                saved = c.get(run_url).json()
                if saved["status"] == "succeeded":
                    break
                time.sleep(.02)
            self.assertEqual(saved["status"], "succeeded", saved)

    def test_celery_producer_is_optional_and_requires_redis(self):
        from platform_app.queueing import make_celery

        with self.assertRaises(ValueError):
            make_celery("amqp://guest@localhost//")
        app = make_celery("redis://127.0.0.1:6399/0", name="nodrix-test")
        self.assertEqual(app.conf.task_default_queue, "nodrix")
        self.assertTrue(app.conf.task_acks_late)
        self.assertTrue(app.conf.task_ignore_result)
        self.assertEqual(app.conf.worker_prefetch_multiplier, 1)

    def test_config_queue_requires_secret_env_and_redis_url(self):
        from platform_app.config import ConfigurationError, load_config
        import json
        folder = Path(self.enterContext(TemporaryDirectory()))
        path = folder / "c.json"
        path.write_text(json.dumps({
            "profile": "local", "queue": {"kind": "celery", "brokerUrlEnv": "BROKER"}
        }), encoding="utf-8")
        with self.assertRaises(ConfigurationError):
            load_config(path, {})
        with self.assertRaises(ConfigurationError):
            load_config(path, {"BROKER": "http://127.0.0.1:6379"})
        config = load_config(path, {"BROKER": "redis://127.0.0.1:6379/0"})
        self.assertEqual(config.queue["kind"], "celery")
        self.assertEqual(config.queue["brokerUrl"], "redis://127.0.0.1:6379/0")
        self.assertNotIn("redis://127.0.0.1", repr(config))


if __name__ == "__main__":
    unittest.main()
