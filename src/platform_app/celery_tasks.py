"""Celery entrypoint for one Nodrix attempt.

Start a worker in a separate process (never inside the API process on SQLite):

    $env:PYTHONPATH = "$PWD/src;$PWD"
    $env:NODRIX_CONFIG = "$PWD/config/nodrix.celery.example.json"
    .venv\\Scripts\\celery -A platform_app.celery_tasks:celery_app worker ^
        --loglevel=INFO --pool=solo --concurrency=1

The task is deliberately idempotent: only a queued attempt can be claimed, and
a duplicate broker delivery exits immediately when the attempt is no longer
queued.  Graph retries and scheduling stay in ``platform_app.dispatcher``.
"""

from __future__ import annotations

import os
from pathlib import Path

from .config import load_config
from .queueing import make_celery


def _config_path():
    selected = os.environ.get("NODRIX_CONFIG")
    if not selected:
        raise RuntimeError("Для Celery worker задайте NODRIX_CONFIG")
    return selected


_initial = load_config(_config_path(), os.environ)
if _initial.queue.get("kind") != "celery":
    raise RuntimeError("Конфигурация worker должна содержать queue.kind=celery")

celery_app = make_celery(_initial.queue["brokerUrl"],
                         _initial.queue.get("resultBackendUrl") or None,
                         "nodrix-worker")
_runtime = None


def _get_runtime():
    global _runtime
    if _runtime is not None:
        return _runtime
    selected = _config_path()
    environment = os.environ
    initial = load_config(selected, environment)
    from .db import initialize
    from .ports import PortRegistry

    database = initial.database or Path(environment["LOCALAPPDATA"]) / "AIWorkflow" / "local.sqlite3"
    engine, workspace = initialize(database)
    # Resolve snapshots pinned with workspaceId=current now that the database
    # has been migrated and its initial workspace id is known.
    settings = load_config(selected, environment, workspace_id=workspace)
    registry = PortRegistry(engine, workspace, settings.models, settings.github, settings.snapshots)
    _runtime = (engine, registry, settings)
    return _runtime


@celery_app.task(name="nodrix.execute_attempt", bind=True, acks_late=True)
def execute_attempt(self, execution):
    from . import examples
    from .dispatcher import work

    engine, ports, _ = _get_runtime()
    work(engine, execution, examples.execute, ports)
    return None
