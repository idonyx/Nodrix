import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from .db import save_run, uid, write

ACTIVE = ("queued", "running")


def now():
    return datetime.now(UTC)


def persist(sql, run):
    run["revision"] += 1
    save_run(sql, run)


def terminate(sql, run, status):
    run["status"] = status
    for node in run["nodes"]:
        if node["status"] in ("pending", "queued", "running", "retry_wait"):
            node.update(status="cancelled", retryAt=None, finishedAt=now().isoformat())
    sql("DELETE FROM outbox WHERE execution IN (SELECT id FROM attempts WHERE run=?)",
        (run["id"],))
    sql("DELETE FROM queue_deliveries WHERE execution IN (SELECT id FROM attempts WHERE run=?)",
        (run["id"],))
    sql("""UPDATE attempts SET state='cancelled',token=NULL,finished=?
           WHERE run=? AND state IN ('queued','running')""", (now().isoformat(), run["id"]))
    persist(sql, run)


def load(sql, key):
    row = sql("""SELECT r.snapshot,v.snapshot,r.body FROM runs r
                 JOIN versions v ON v.id=r.version WHERE r.id=?""", (key,)).one()
    run, version, body = map(json.loads, row)
    return run, version["definition"], body["input"]


def schedule(sql, key, planner, restart=False):
    run, graph, _ = load(sql, key)
    if run["status"] not in ACTIVE:
        return
    nodes = {n["nodeId"]: n for n in run["nodes"]}
    specs = {n["id"]: n for n in graph["nodes"]}
    clock = now()
    changed = False
    for name, node in nodes.items():
        if node["status"] == "running":
            attempt = sql("SELECT id,deadline FROM attempts WHERE run=? AND node=? AND state='running'",
                          (key, name)).first()
            if restart and (not attempt or datetime.fromisoformat(attempt.deadline) > clock):
                if specs[name]["type"] in ("llm", "propose_patch") or (
                    specs[name]["type"] == "review" and specs[name]["config"]["provider"] != "demo"
                ):
                    error = dict(code="UNKNOWN_OUTCOME", message="Исход вызова неизвестен", retryable=False)
                    node.update(status="failed", error=error)
                    run["error"] = error
                    terminate(sql, run, "failed")
                    return
                if attempt:
                    sql("UPDATE attempts SET state='interrupted',token=NULL,finished=? WHERE id=?",
                        (clock.isoformat(), attempt.id))
                node.update(status="pending", startedAt=None)
                changed = True
            elif attempt and datetime.fromisoformat(attempt.deadline) <= clock:
                finish(sql, attempt.id, None, {})
                return
    decision = planner(dict(run, definition=graph, cancelRequested=False), clock.isoformat())
    for name in decision["skipped"]:
        if nodes[name]["status"] == "pending":
            nodes[name]["status"] = "skipped"
            changed = True
    if terminal := decision.get("terminal"):
        if terminal == "succeeded":
            reports = [n for k, n in nodes.items() if specs[k]["type"] == "report" and "output" in n]
            run["result"] = (reports or list(nodes.values()))[-1].get("output", {})
        terminate(sql, run, terminal)
        return
    for name in decision["ready"]:
        node = nodes[name]
        if node["status"] not in ("pending", "retry_wait"):
            continue
        if node["retryAt"] and datetime.fromisoformat(node["retryAt"]) > clock:
            continue
        execution = uid()
        node.update(status="queued", attempt=node["attempt"] + 1, startedAt=None,
                    finishedAt=None, retryAt=None)
        node.pop("error", None)
        sql("INSERT INTO attempts(id,run,node,number,state) VALUES (?,?,?,?,'queued')",
            (execution, key, name, node["attempt"]))
        sql("INSERT INTO outbox(execution,created) VALUES (?,?)", (execution, clock.isoformat()))
        changed = True
    if changed:
        persist(sql, run)


def claim(sql, execution, token):
    row = sql("SELECT run,node FROM attempts WHERE id=? AND state='queued'", (execution,)).first()
    if not row:
        return
    run, graph, data = load(sql, row.run)
    nodes = {n["nodeId"]: n for n in run["nodes"]}
    node = nodes[row.node]
    spec = next(n for n in graph["nodes"] if n["id"] == row.node)
    clock = now()
    deadline = (clock + timedelta(seconds=spec.get("timeoutSec", 60))).isoformat()
    sql("DELETE FROM outbox WHERE execution=?", (execution,))
    sql("DELETE FROM queue_deliveries WHERE execution=?", (execution,))
    sql("UPDATE attempts SET state='running',token=?,started=?,deadline=? WHERE id=?",
        (token, clock.isoformat(), deadline, execution))
    node.update(status="running", startedAt=clock.isoformat())
    run["status"] = "running"
    persist(sql, run)
    inputs = {}
    for edge in graph["edges"]:
        parent = nodes[edge["from"]]
        if edge["to"] != row.node or parent["status"] != "succeeded":
            continue
        if "when" not in edge or parent["output"]["selected"] == edge["when"]:
            inputs[edge["from"]] = parent["output"]
    return dict(runId=row.run, nodeId=row.node, attempt=node["attempt"], executionId=execution,
                type=spec["type"], config=spec["config"], deadline=deadline,
                inputs=data if spec["type"] == "input" else inputs)


def finish(sql, execution, token, response):
    row = sql("SELECT * FROM attempts WHERE id=? AND state='running'", (execution,)).first()
    if not row or (token is not None and row.token != token):
        return
    clock = now()
    if clock >= datetime.fromisoformat(row.deadline):
        response = dict(error=dict(code="TIMEOUT", message="Истёк срок выполнения", retryable=True))
    elif token is None:
        return
    run, graph, _ = load(sql, row.run)
    node = next(n for n in run["nodes"] if n["nodeId"] == row.node)
    spec = next(n for n in graph["nodes"] if n["id"] == row.node)
    error = response.get("error")
    node["finishedAt"] = clock.isoformat()
    sql("UPDATE attempts SET state=?,token=NULL,finished=?,error=? WHERE id=?",
        ("failed" if error else "succeeded", node["finishedAt"],
         json.dumps(error) if error else None, execution))
    if error:
        retry = spec.get("retry", {})
        node.update(status="failed", error=error)
        if error["retryable"] and row.number < retry.get("maxAttempts", 1):
            delay = min(60, retry.get("baseSec", 2) * 2 ** (row.number - 1))
            node.update(status="retry_wait", retryAt=(clock + timedelta(seconds=delay)).isoformat())
        else:
            run["error"] = error
            terminate(sql, run, "failed")
            return
    else:
        node.update(status="succeeded", output=response["output"])
        run["artifacts"].extend(response["artifacts"])
    persist(sql, run)


def work(engine, execution, executor, ports):
    token = uid()
    with write(engine) as sql:
        request = claim(sql, execution, token)
    if not request:
        return
    # A worker may process attempts of any workspace. Resolve the tenant from the
    # claimed attempt row, never from request data.
    if hasattr(ports, "for_workspace"):
        with engine.connect() as db:
            workspace = db.exec_driver_sql(
                "SELECT r.workspace FROM attempts a JOIN runs r ON r.id=a.run WHERE a.id=?",
                (execution,)).scalar()
        if not workspace:
            return
        ports = ports.for_workspace(workspace)
    try:
        response = executor(request, ports)
        json.dumps(response, allow_nan=False)
    except Exception:
        response = dict(error=dict(code="EXECUTOR", message="Ошибка узла", retryable=False))
    with write(engine) as sql:
        finish(sql, execution, token, response)


def tick(engine, planner, restart=False, quotas=None, skip_published=False):
    with engine.connect() as db:
        keys = db.exec_driver_sql("SELECT id FROM runs WHERE status IN ('queued','running')").scalars().all()
    for key in keys:
        with write(engine) as sql:
            schedule(sql, key, planner, restart)
    from .operations import get_quota

    selected = []
    with engine.connect() as db:
        published_filter = (
            " AND NOT EXISTS (SELECT 1 FROM queue_deliveries d WHERE d.execution=o.execution)"
            if skip_published else "")
        rows = db.exec_driver_sql(f"""
            SELECT o.execution, r.workspace FROM outbox o
            JOIN attempts a ON a.id=o.execution JOIN runs r ON r.id=a.run
            WHERE 1=1 {published_filter}
            ORDER BY (SELECT count(*) FROM attempts a2 JOIN runs r2 ON r2.id=a2.run
                      WHERE r2.workspace=r.workspace AND a2.state='running'),
                     o.created, o.execution
            LIMIT 64""").all()
        running = dict(db.exec_driver_sql("""
            SELECT r.workspace, count(*) FROM attempts a JOIN runs r ON r.id=a.run
            WHERE a.state='running' GROUP BY r.workspace""").all())
        delivered = dict(db.exec_driver_sql("""
            SELECT r.workspace, count(*) FROM queue_deliveries d
            JOIN attempts a ON a.id=d.execution JOIN runs r ON r.id=a.run
            WHERE a.state='queued' GROUP BY r.workspace""").all())
    limits = {}
    chosen = {}
    for execution, workspace in rows:
        if workspace not in limits:
            limits[workspace] = get_quota(engine, workspace, quotas)["concurrentRuns"]
        used = running.get(workspace, 0) + delivered.get(workspace, 0) + chosen.get(workspace, 0)
        if used >= limits[workspace]:
            continue
        selected.append(execution)
        chosen[workspace] = chosen.get(workspace, 0) + 1
        if len(selected) == 8:
            break
    return selected


def loop(stop, engine, planner, executor, ports, quotas=None):
    pending = {}
    restart = True
    with ThreadPoolExecutor(max_workers=4) as pool:
        while not stop.is_set():
            try:
                for key in list(pending):
                    if pending[key].done():
                        pending.pop(key).result()
                for key in tick(engine, planner, restart, quotas):
                    if len(pending) < 4 and key not in pending:
                        pending[key] = pool.submit(work, engine, key, executor, ports)
                restart = False
            except Exception:
                logging.exception("Dispatcher failure")
            stop.wait(0.1)


def mark_published(engine, execution):
    with write(engine) as sql:
        sql("""INSERT INTO queue_deliveries(execution)
               SELECT id FROM attempts WHERE id=?
               ON CONFLICT(execution) DO NOTHING""", (execution,))


def publish_loop(stop, engine, planner, ports, quotas, publish):
    """Scheduler/publisher for an external broker.

    The outbox remains the source of truth.  A broker acknowledgement inserts a
    delivery marker; if the process dies between publish and mark the same
    execution can be delivered again, but worker claim is idempotent.  Worker
    claims delete the delivery marker.
    """
    restart = True
    while not stop.is_set():
        try:
            candidates = tick(engine, planner, restart, quotas, skip_published=True)
            restart = False
            for execution in candidates:
                try:
                    publish(execution)
                except Exception:
                    logging.exception("Queue publish failed for %s", execution)
                    break
                mark_published(engine, execution)
        except Exception:
            logging.exception("Scheduler/publisher failure")
        stop.wait(0.2)
