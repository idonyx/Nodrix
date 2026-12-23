"""Workspace quotas, usage overview, retention and Prometheus-style metrics."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import HTTPException

from .db import byte_length, row_column, uid, write

DEFAULT_QUOTAS = {
    "runsPerDay": 200,
    "concurrentRuns": 4,
    "maxTokenBudget": 8000,
    "documentsBytes": 10 * 1024 * 1024,
    "retentionDays": 30,
}

QUOTA_KEYS = tuple(DEFAULT_QUOTAS)


def merged_quotas(defaults=None, **overrides):
    result = dict(DEFAULT_QUOTAS)
    for source in (defaults or {}, overrides):
        for key in QUOTA_KEYS:
            if key in source and source[key] is not None:
                result[key] = source[key]
    # retentionDays=None means keep forever; allow explicit null through the DB.
    if defaults is not None and "retentionDays" in defaults:
        result["retentionDays"] = defaults["retentionDays"]
    if "retentionDays" in overrides:
        result["retentionDays"] = overrides["retentionDays"]
    return result


def validate_quota_changes(changes):
    if not isinstance(changes, dict) or not changes or set(changes) - set(QUOTA_KEYS):
        raise HTTPException(422, "Неизвестные параметры квоты")
    result = {}
    for key, value in changes.items():
        if key == "retentionDays" and value is None:
            result[key] = None
            continue
        if type(value) is not int:
            raise HTTPException(422, f"{key}: ожидается целое число")
        limits = {
            "runsPerDay": (1, 1_000_000),
            "concurrentRuns": (1, 64),
            "maxTokenBudget": (0, 1_000_000),
            "documentsBytes": (1, 10_000_000_000),
            "retentionDays": (1, 3650),
        }[key]
        if not limits[0] <= value <= limits[1]:
            raise HTTPException(422, f"{key}: допустимо от {limits[0]} до {limits[1]}")
        result[key] = value
    return result


def get_quota(engine, workspace, defaults=None):
    result = merged_quotas(defaults)
    with engine.connect() as db:
        row = db.exec_driver_sql(
            "SELECT * FROM workspace_quotas WHERE workspace_id=?", (workspace,)).first()
    if row:
        mapping = row._mapping
        result.update(
            runsPerDay=mapping["runs_per_day"], concurrentRuns=mapping["concurrent_runs"],
            maxTokenBudget=mapping["max_token_budget"], documentsBytes=mapping["documents_bytes"],
            retentionDays=mapping["retention_days"],
        )
    return result


def set_quota(engine, workspace, changes, defaults=None):
    clean = validate_quota_changes(changes)
    current = get_quota(engine, workspace, defaults)
    current.update(clean)
    with write(engine) as sql:
        sql("""INSERT INTO workspace_quotas
               (workspace_id,runs_per_day,concurrent_runs,max_token_budget,documents_bytes,retention_days)
               VALUES (?,?,?,?,?,?)
               ON CONFLICT(workspace_id) DO UPDATE SET
                 runs_per_day=excluded.runs_per_day,
                 concurrent_runs=excluded.concurrent_runs,
                 max_token_budget=excluded.max_token_budget,
                 documents_bytes=excluded.documents_bytes,
                 retention_days=excluded.retention_days""",
            (workspace, current["runsPerDay"], current["concurrentRuns"],
             current["maxTokenBudget"], current["documentsBytes"], current["retentionDays"]))
    return current


def day_start():
    # Both schemas store created_at as UTC text "YYYY-MM-DD HH:MM:SS".
    return datetime.now(UTC).strftime("%Y-%m-%d 00:00:00")


def runs_today(sql, workspace):
    return sql("""SELECT count(DISTINCT run) FROM events e JOIN runs r ON r.id=e.run
                  WHERE r.workspace=? AND e.created_at >= ?""",
               (workspace, day_start())).scalar() or 0


def check_run_quota(engine, workspace, token_limit, defaults=None):
    quota = get_quota(engine, workspace, defaults)
    if token_limit > quota["maxTokenBudget"]:
        raise HTTPException(422, f"Лимит токенов запуска не может превышать {quota['maxTokenBudget']}")
    with engine.connect() as db:
        sql = db.exec_driver_sql
        today = sql("""SELECT count(DISTINCT run) FROM events e JOIN runs r ON r.id=e.run
                       WHERE r.workspace=? AND e.created_at >= ?""",
                    (workspace, day_start())).scalar() or 0
    if today >= quota["runsPerDay"]:
        raise HTTPException(429, "Дневная квота запусков исчерпана")
    return quota


def check_document_quota(engine, workspace, name, incoming_bytes, defaults=None):
    quota = get_quota(engine, workspace, defaults)
    length = byte_length(engine, "content")
    with engine.connect() as db:
        row = db.exec_driver_sql(
            f"SELECT coalesce(sum({length}),0) AS total, "
            f"(SELECT {length} FROM documents WHERE workspace=? AND name=?) AS replacing "
            "FROM documents WHERE workspace=?", (workspace, name, workspace)).first()
    used = (row.total or 0) - (row.replacing or 0)
    if used + incoming_bytes > quota["documentsBytes"]:
        raise HTTPException(413, "Квота хранилища документов пространства исчерпана")
    return quota


def overview(engine, workspace, defaults=None):
    quota = get_quota(engine, workspace, defaults)
    length = byte_length(engine, "content")
    order = row_column(engine)
    with engine.connect() as db:
        def one(query, params=()):
            return db.exec_driver_sql(query, params).scalar() or 0

        workflows = one("SELECT count(*) FROM workflows WHERE workspace=?", (workspace,))
        versions = one("""SELECT count(*) FROM versions v JOIN workflows w ON w.id=v.workflow
                          WHERE w.workspace=?""", (workspace,))
        runs = one("SELECT count(*) FROM runs WHERE workspace=?", (workspace,))
        active = one("SELECT count(*) FROM runs WHERE workspace=? AND status IN ('queued','running')",
                     (workspace,))
        today = one("""SELECT count(DISTINCT e.run) FROM events e JOIN runs r ON r.id=e.run
                       WHERE r.workspace=? AND e.created_at >= ?""", (workspace, day_start()))
        failed = one("SELECT count(*) FROM runs WHERE workspace=? AND status='failed'", (workspace,))
        documents = one("SELECT count(*) FROM documents WHERE workspace=?", (workspace,))
        documents_bytes = one(f"SELECT coalesce(sum({length}),0) FROM documents WHERE workspace=?",
                              (workspace,))
        artifacts = one("SELECT count(*) FROM artifacts WHERE workspace=?", (workspace,))
        artifacts_bytes = one(f"SELECT coalesce(sum({length}),0) FROM artifacts WHERE workspace=?",
                              (workspace,))
        tokens = one("""SELECT coalesce(sum(c.used),0) FROM calls c
                        JOIN attempts a ON a.id=c.execution JOIN runs r ON r.id=a.run
                        WHERE r.workspace=?""", (workspace,))
        last = db.exec_driver_sql(
            """SELECT id,status,version FROM runs WHERE workspace=?
               ORDER BY """ + order + " DESC LIMIT 5", (workspace,)).all()
    return {
        "workspaceId": workspace,
        "quota": quota,
        "usage": {
            "workflows": workflows, "versions": versions, "runs": runs,
            "runsToday": today, "activeRuns": active, "failedRuns": failed,
            "documents": documents, "documentsBytes": documents_bytes,
            "artifacts": artifacts, "artifactsBytes": artifacts_bytes,
            "tokensUsed": tokens,
        },
        "recentRuns": [dict(id=r.id, status=r.status, versionId=r.version) for r in last],
    }


def purge_runs_before(engine, workspace, cutoff):
    """Delete terminal runs created before cutoff and their dependent rows.

    Returns counts. Active runs are never removed by retention. The operation is
    transactional; artifacts referenced by deleted patches are removed too.
    """
    if isinstance(cutoff, datetime):
        cutoff = cutoff.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
    with write(engine) as sql:
        candidates = sql("""SELECT r.id FROM runs r
                            WHERE r.workspace=? AND r.status IN ('succeeded','failed','cancelled')
                              AND (SELECT min(e.created_at) FROM events e WHERE e.run=r.id) < ?""",
                         (workspace, cutoff)).scalars().all()
        if not candidates:
            return dict(runs=0, attempts=0, artifacts=0)
        marks = ",".join("?" for _ in candidates)
        exec_ids = [r.id for r in sql(
            f"SELECT id FROM attempts WHERE run IN ({marks})", tuple(candidates)).all()]
        artifact_ids = []
        if exec_ids:
            emarks = ",".join("?" for _ in exec_ids)
            artifact_ids = sql(f"SELECT artifact FROM patches WHERE execution IN ({emarks})",
                               tuple(exec_ids)).scalars().all()
            sql(f"DELETE FROM patches WHERE execution IN ({emarks})", tuple(exec_ids))
            sql(f"DELETE FROM calls WHERE execution IN ({emarks})", tuple(exec_ids))
            sql(f"DELETE FROM outbox WHERE execution IN ({emarks})", tuple(exec_ids))
        sql(f"DELETE FROM pull_requests WHERE run IN ({marks})", tuple(candidates))
        sql(f"DELETE FROM attempts WHERE run IN ({marks})", tuple(candidates))
        sql(f"DELETE FROM events WHERE run IN ({marks})", tuple(candidates))
        sql(f"DELETE FROM runs WHERE id IN ({marks})", tuple(candidates))
        if artifact_ids:
            amarks = ",".join("?" for _ in artifact_ids)
            sql(f"DELETE FROM artifacts WHERE id IN ({amarks})", tuple(artifact_ids))
        return dict(runs=len(candidates), attempts=len(exec_ids), artifacts=len(artifact_ids))


def purge_expired(engine, defaults=None):
    """Apply each workspace's retention policy. Returns a summary by workspace."""
    results = {}
    with engine.connect() as db:
        workspaces = db.exec_driver_sql("SELECT id FROM workspace").scalars().all()
    now = datetime.now(UTC)
    for workspace in workspaces:
        quota = get_quota(engine, workspace, defaults)
        days = quota.get("retentionDays")
        if not days:
            continue
        cutoff = now - timedelta(days=days)
        result = purge_runs_before(engine, workspace, cutoff)
        if result["runs"]:
            results[workspace] = result
    return results


def metrics_text(engine):
    now = datetime.now(UTC)
    lines = []

    def metric(name, value, labels=None, help_text=None):
        if help_text:
            lines.append(f"# HELP {name} {help_text}")
            lines.append(f"# TYPE {name} gauge")
        suffix = ""
        if labels:
            suffix = "{" + ",".join(f'{k}="{str(v).replace(chr(34), chr(92)+chr(34))}"'
                                    for k, v in sorted(labels.items())) + "}"
        lines.append(f"{name}{suffix} {value}")

    with engine.connect() as db:
        sql = db.exec_driver_sql
        for status, count in sql("SELECT status,count(*) FROM runs GROUP BY status").all():
            metric("nodrix_runs", count, {"status": status}, "Runs by state")
        for status, count in sql("SELECT state,count(*) FROM attempts GROUP BY state").all():
            metric("nodrix_attempts", count, {"status": status}, "Attempts by state")
        expired = sql("""SELECT count(*) FROM attempts WHERE state='running' AND deadline<?""",
                      (now.isoformat(),)).scalar() or 0
        metric("nodrix_attempts_expired", expired, help_text="Leases past deadline")
        outbox = sql("SELECT created FROM outbox ORDER BY created").scalars().all()
        oldest = 0.0
        if outbox:
            try:
                created = datetime.fromisoformat(outbox[0])
                if created.tzinfo is None:
                    created = created.replace(tzinfo=UTC)
                oldest = max(0.0, (now - created).total_seconds())
            except (ValueError, TypeError):
                oldest = 0.0
        metric("nodrix_queue_oldest_seconds", f"{oldest:.3f}", help_text="Age of oldest outbox item")
        metric("nodrix_outbox", len(outbox), help_text="Pending outbox items")
        workspace_count = sql("SELECT count(*) FROM workspace").scalar() or 0
        user_count = sql("SELECT count(*) FROM users").scalar() or 0
        tokens = sql("SELECT coalesce(sum(used),0) FROM calls").scalar() or 0
        metric("nodrix_workspaces", workspace_count, help_text="Workspace count")
        metric("nodrix_users", user_count, help_text="User count")
        metric("nodrix_tokens_used", tokens, help_text="Measured tokens charged")
    return "\n".join(lines) + "\n"
