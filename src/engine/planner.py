from datetime import datetime, timedelta

from .graph import validate

FINAL = {"succeeded", "failed", "cancelled"}
DONE = FINAL | {"skipped"}


def active(edge, parent):
    return parent["status"] == "succeeded" and (
        "when" not in edge or parent["output"]["selected"] is edge["when"]
    )


def active_inputs(snapshot, node_id):
    nodes = {n["nodeId"]: n for n in snapshot["nodes"]}
    return {
        e["from"]: nodes[e["from"]]["output"]
        for e in snapshot["definition"]["edges"]
        if e["to"] == node_id and active(e, nodes[e["from"]])
    }


def terminal(snapshot):
    if snapshot["status"] in FINAL:
        return snapshot["status"]
    states = {n["status"] for n in snapshot["nodes"]}
    if snapshot.get("cancelRequested"):
        return "cancelled"
    if "failed" in states:
        return "failed"
    if "cancelled" in states:
        return "cancelled"


def plan(snapshot, now):
    result = dict(ready=[], skipped=[], retryAt=None)
    end = terminal(snapshot)
    if end:
        return dict(result, terminal=end)
    graph = snapshot["definition"]
    checked = validate(graph)
    nodes = {n["nodeId"]: n for n in snapshot["nodes"]}
    if (
        checked["issues"]
        or set(checked["order"]) != nodes.keys()
        or len(nodes) != len(snapshot["nodes"])
    ):
        return dict(result, terminal="failed")
    if any(n["status"] == "running" for n in nodes.values()):
        recovered = transition(snapshot, now)
        if recovered is not snapshot:
            return plan(recovered, now)
    incoming = {k: [] for k in nodes}
    for e in graph["edges"]:
        incoming[e["to"]].append(e)
    slots = snapshot.get("freeSlots", len(nodes))
    for k in checked["order"]:
        n = nodes[k]
        if n["status"] == "retry_wait":
            when = n["retryAt"]
            if datetime.fromisoformat(when) > datetime.fromisoformat(now):
                if not result["retryAt"] or datetime.fromisoformat(
                    when
                ) < datetime.fromisoformat(result["retryAt"]):
                    result["retryAt"] = when
                continue
        elif n["status"] == "pending":
            edges = incoming[k]
            if any(nodes[e["from"]]["status"] not in DONE for e in edges):
                continue
            if edges and not any(active(e, nodes[e["from"]]) for e in edges):
                result["skipped"].append(k)
                nodes[k] = dict(n, status="skipped")
                continue
        else:
            continue
        if len(result["ready"]) < slots:
            result["ready"].append(k)
    if all(n["status"] in DONE for n in nodes.values()):
        result["terminal"] = "succeeded"
    return result


def expired(node, spec, now):
    start = datetime.fromisoformat(node["startedAt"])
    t = datetime.fromisoformat(now)
    return (t - start).total_seconds() >= spec.get("timeoutSec", 60) or any(
        node.get(key) and datetime.fromisoformat(node[key]) <= t
        for key in ("deadline", "leaseUntil")
    )


def failure(node, spec, error, now):
    policy = spec.get("retry", {})
    attempt = node["attempt"]
    retry = error["retryable"] and error["code"] not in {
        "INVALID_INPUT",
        "ACCESS_DENIED",
        "FORBIDDEN",
        "BUDGET_EXCEEDED",
        "UNKNOWN_OUTCOME",
        "CANCELLED",
    }
    patch = dict(status="failed", finishedAt=now, error=error, retryAt=None)
    if retry and attempt < policy.get("maxAttempts", 1):
        delay = min(60, policy.get("baseSec", 2) * 2 ** min(6, attempt - 1))
        patch.update(
            status="retry_wait",
            retryAt=(
                datetime.fromisoformat(now) + timedelta(seconds=delay)
            ).isoformat(),
        )
    return patch


def transition(snapshot, now, event=None):
    """Return a new run snapshot for recovery or one completion. Persist by revision CAS."""
    if snapshot["status"] in FINAL:
        return snapshot
    nodes = {n["nodeId"]: dict(n) for n in snapshot["nodes"]}
    specs = {n["id"]: n for n in snapshot["definition"]["nodes"]}
    end = terminal(snapshot)
    if event is not None:
        n = nodes.get(event["nodeId"])
        if (
            end
            or event["runId"] != snapshot["id"]
            or not n
            or n["status"] != "running"
            or any(
                n.get(key) != event.get(key) or not event.get(key)
                for key in ("attempt", "executionId", "workerToken")
            )
            or any(
                event.get(key) != snapshot.get(key)
                for key in ("workspaceId", "versionId")
                if key in event or key == "workspaceId"
            )
        ):
            return snapshot
    changed = False
    for key, node in nodes.items():
        if end or node["status"] != "running":
            continue
        spec = specs[key]
        safe = node.get(
            "idempotent",
            spec["type"] in {"input", "note", "report", "branch", "review", "test"},
        )
        if expired(node, spec, now):
            error = dict(
                code="TIMEOUT" if safe else "UNKNOWN_OUTCOME",
                message="Истёк срок попытки",
                retryable=safe,
            )
        elif event and key == event["nodeId"]:
            error = event.get("error")
            if not error:
                node.update(status="succeeded", output=event["output"], finishedAt=now)
        else:
            continue
        changed = True
        if error:
            if not safe and error["retryable"]:
                error = dict(
                    code="UNKNOWN_OUTCOME",
                    message="Требуется ручная сверка",
                    retryable=False,
                )
            node.update(failure(node, spec, error, now))
            if node["status"] == "failed":
                end = "failed"
    run = dict(snapshot, nodes=list(nodes.values()))
    if end:
        for node in nodes.values():
            if node["status"] not in DONE:
                node.update(status="cancelled", finishedAt=now, retryAt=None)
            elif node["status"] == "failed":
                run["error"] = node["error"]
        run["status"] = end
    elif not changed:
        return snapshot
    elif all(n["status"] in DONE for n in nodes.values()):
        run["status"] = "succeeded"
    run["revision"] += 1
    return run
