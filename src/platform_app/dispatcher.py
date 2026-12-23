import json
import logging
from datetime import UTC, datetime, timedelta

from .db import save_run, uid, write


def dispatch(engine, planner, executor):
    # shortcut: only replay pure hello nodes until M1b adds leases and outbox.
    with write(engine) as sql:
        row = sql("""SELECT r.snapshot,v.snapshot,r.body FROM runs r
                     JOIN versions v ON v.id=r.version
                     WHERE r.status IN ('queued','running') ORDER BY r.rowid LIMIT 1""").first()
        if not row:
            return False
        run, version, body = map(json.loads, row)
        graph = version["definition"]
        now = datetime.now(UTC)
        decision = planner(dict(run, definition=graph), now.isoformat())
        if not decision:
            return False
        nodes = {n["nodeId"]: n for n in run["nodes"]}
        if decision.get("terminal") == "succeeded":
            run.update(status="succeeded", result=run["nodes"][-1]["output"],
                       revision=run["revision"] + 1)
            save_run(sql, run)
            return True

        key = decision["ready"][0]
        node = nodes[key]
        spec = next(n for n in graph["nodes"] if n["id"] == key)
        inputs = {e["from"]: nodes[e["from"]]["output"]
                  for e in graph["edges"] if e["to"] == key}
        node.update(status="running", attempt=node["attempt"] + 1, startedAt=now.isoformat())
        run.update(status="running", revision=run["revision"] + 1)
        save_run(sql, run)

    request = dict(runId=run["id"], nodeId=key, attempt=node["attempt"], executionId=uid(),
                   type=spec["type"], config=spec["config"],
                   inputs=body["input"] if spec["type"] == "input" else inputs,
                   deadline=(now + timedelta(seconds=spec.get("timeoutSec", 60))).isoformat())
    try:
        response = executor(request, {})
    except Exception:
        response = dict(error=dict(code="EXECUTOR", message="Ошибка узла", retryable=False))
    with write(engine) as sql:
        current = sql("SELECT snapshot FROM runs WHERE id=?", (run["id"],)).scalar_one()
        if json.loads(current)["revision"] != run["revision"]:
            return True
        node["finishedAt"] = datetime.now(UTC).isoformat()
        if "error" in response:
            node.update(status="failed", error=response["error"])
            run.update(status="failed", error=response["error"])
            for other in nodes.values():
                if other["status"] == "pending":
                    other["status"] = "cancelled"
        else:
            node.update(status="succeeded", output=response["output"])
            run["artifacts"].extend(response["artifacts"])
        run["revision"] += 1
        save_run(sql, run)
    return True


def loop(stop, engine, planner, executor):
    while not stop.is_set():
        try:
            if dispatch(engine, planner, executor):
                continue
        except Exception:
            logging.exception("Dispatcher failure")
        stop.wait(0.25)
