"""Optional Celery/Redis transport.

The DAG planner stays in the platform.  Celery only delivers one attempt id at a
time; the worker claims it atomically from the database and uses the same
planner-facing executor as the local thread pool.
"""

from __future__ import annotations

import logging


def make_celery(broker_url, backend_url=None, name="nodrix"):
    try:
        from celery import Celery
    except ImportError as exc:  # pragma: no cover - exercised only without extras
        raise RuntimeError(
            "Установите optional-зависимости: pip install -r requirements.saas.lock"
        ) from exc
    if not isinstance(broker_url, str) or not broker_url.startswith(("redis://", "rediss://")):
        raise ValueError("Celery broker URL must use redis:// or rediss://")
    app = Celery(name, broker=broker_url, backend=backend_url or None)
    app.conf.update(
        task_default_queue="nodrix",
        task_ignore_result=True,
        task_serializer="json",
        accept_content=["json"],
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        broker_connection_retry_on_startup=True,
        timezone="UTC",
        enable_utc=True,
    )
    return app


class CeleryProducer:
    def __init__(self, broker_url, backend_url=None):
        self.app = make_celery(broker_url, backend_url, "nodrix-producer")

    def publish(self, execution):
        # Fail fast: the DB outbox retries on the next scheduler tick if Redis is
        # temporarily unavailable. Broker duplicates are safe because claim is
        # an atomic queued -> running transition.
        self.app.send_task("nodrix.execute_attempt", args=[execution],
                           queue="nodrix", retry=False)


def producer_from_config(queue):
    if not queue or queue.get("kind") != "celery":
        return None
    return CeleryProducer(queue["brokerUrl"], queue.get("resultBackendUrl") or None)


def log_delivery_failure(execution, exc):
    logging.warning("Could not publish attempt %s: %s", execution, type(exc).__name__)
