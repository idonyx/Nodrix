"""Idempotent PostgreSQL schema corresponding to SQLite migrations 001–006.

PostgreSQL uses numeric ``seq`` columns for stable insertion-order pagination
(``rowid`` is SQLite-only).  All other table and column names match the SQLite
reference schema so the same repository code serves both profiles.
"""

TS = "to_char((CURRENT_TIMESTAMP AT TIME ZONE 'UTC'), 'YYYY-MM-DD HH24:MI:SS')"

DDL = [
    "CREATE TABLE IF NOT EXISTS workspace(id TEXT PRIMARY KEY NOT NULL)",
    f"""CREATE TABLE IF NOT EXISTS workflows(
        id TEXT PRIMARY KEY NOT NULL,
        workspace TEXT NOT NULL REFERENCES workspace(id),
        draft TEXT NOT NULL,
        seq BIGSERIAL NOT NULL)""",
    f"""CREATE TABLE IF NOT EXISTS versions(
        id TEXT PRIMARY KEY NOT NULL,
        workflow TEXT NOT NULL REFERENCES workflows(id),
        number INTEGER NOT NULL,
        snapshot TEXT NOT NULL,
        UNIQUE(workflow,number))""",
    f"""CREATE TABLE IF NOT EXISTS runs(
        id TEXT PRIMARY KEY NOT NULL,
        workspace TEXT NOT NULL REFERENCES workspace(id),
        version TEXT NOT NULL REFERENCES versions(id),
        request_key TEXT NOT NULL,
        body_hash TEXT NOT NULL,
        body TEXT NOT NULL,
        status TEXT NOT NULL,
        snapshot TEXT NOT NULL,
        UNIQUE(workspace,request_key),
        seq BIGSERIAL NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS queue ON runs(status)",
    f"""CREATE TABLE IF NOT EXISTS events(
        run TEXT NOT NULL REFERENCES runs(id),
        seq INTEGER NOT NULL,
        kind TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT {TS},
        PRIMARY KEY(run,seq))""",
    f"""CREATE TABLE IF NOT EXISTS attempts(
        id TEXT PRIMARY KEY NOT NULL,
        run TEXT NOT NULL REFERENCES runs(id),
        node TEXT NOT NULL,
        number INTEGER NOT NULL,
        state TEXT NOT NULL,
        token TEXT,
        started TEXT,
        deadline TEXT,
        finished TEXT,
        error TEXT,
        UNIQUE(run,node,number),
        seq BIGSERIAL NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS leases ON attempts(state,deadline)",
    """CREATE TABLE IF NOT EXISTS outbox(
        execution TEXT PRIMARY KEY NOT NULL REFERENCES attempts(id),
        created TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS calls(
        id TEXT PRIMARY KEY NOT NULL,
        execution TEXT NOT NULL REFERENCES attempts(id),
        call_index INTEGER NOT NULL,
        reserved INTEGER NOT NULL,
        used INTEGER NOT NULL DEFAULT 0,
        usage TEXT,
        UNIQUE(execution,call_index))""",
    """CREATE TABLE IF NOT EXISTS documents(
        id TEXT PRIMARY KEY NOT NULL,
        workspace TEXT NOT NULL REFERENCES workspace(id),
        name TEXT NOT NULL,
        content BYTEA NOT NULL,
        UNIQUE(workspace,name))""",
    """CREATE TABLE IF NOT EXISTS artifacts(
        id TEXT PRIMARY KEY NOT NULL,
        workspace TEXT NOT NULL REFERENCES workspace(id),
        kind TEXT NOT NULL,
        content BYTEA NOT NULL,
        digest TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS pull_requests(
        run TEXT PRIMARY KEY NOT NULL REFERENCES runs(id),
        installation BIGINT NOT NULL,
        delivery TEXT,
        snapshot TEXT NOT NULL,
        UNIQUE(installation,delivery))""",
    """CREATE TABLE IF NOT EXISTS patches(
        artifact TEXT PRIMARY KEY NOT NULL REFERENCES artifacts(id),
        execution TEXT NOT NULL REFERENCES attempts(id),
        snapshot TEXT NOT NULL,
        revision TEXT NOT NULL,
        selected TEXT NOT NULL)""",
    f"""CREATE TABLE IF NOT EXISTS audit(
        id BIGSERIAL PRIMARY KEY,
        workspace TEXT NOT NULL REFERENCES workspace(id),
        actor TEXT NOT NULL,
        method TEXT NOT NULL,
        route TEXT NOT NULL,
        status INTEGER NOT NULL,
        created TEXT NOT NULL DEFAULT {TS})""",
    f"""CREATE TABLE IF NOT EXISTS users(
        id TEXT PRIMARY KEY NOT NULL,
        email TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        disabled INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT {TS})""",
    f"""CREATE TABLE IF NOT EXISTS workspace_info(
        workspace_id TEXT PRIMARY KEY NOT NULL REFERENCES workspace(id),
        name TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT {TS})""",
    f"""CREATE TABLE IF NOT EXISTS memberships(
        user_id TEXT NOT NULL REFERENCES users(id),
        workspace_id TEXT NOT NULL REFERENCES workspace(id),
        role TEXT NOT NULL CHECK(role IN ('owner','editor','viewer')),
        created_at TEXT NOT NULL DEFAULT {TS},
        PRIMARY KEY(user_id,workspace_id))""",
    "CREATE INDEX IF NOT EXISTS membership_workspace ON memberships(workspace_id)",
    f"""CREATE TABLE IF NOT EXISTS auth_sessions(
        id TEXT PRIMARY KEY NOT NULL,
        user_id TEXT NOT NULL REFERENCES users(id),
        token_hash TEXT NOT NULL UNIQUE,
        csrf_hash TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT {TS},
        expires_at TEXT NOT NULL,
        revoked_at TEXT,
        user_agent TEXT,
        ip TEXT)""",
    "CREATE INDEX IF NOT EXISTS auth_session_user ON auth_sessions(user_id,revoked_at)",
    f"""CREATE TABLE IF NOT EXISTS password_resets(
        id TEXT PRIMARY KEY NOT NULL,
        user_id TEXT NOT NULL REFERENCES users(id),
        token_hash TEXT NOT NULL UNIQUE,
        created_at TEXT NOT NULL DEFAULT {TS},
        expires_at TEXT NOT NULL,
        used_at TEXT)""",
    "CREATE INDEX IF NOT EXISTS reset_user ON password_resets(user_id,used_at)",
    f"""CREATE TABLE IF NOT EXISTS security_audit(
        id TEXT PRIMARY KEY NOT NULL,
        user_id TEXT,
        workspace_id TEXT,
        action TEXT NOT NULL,
        detail TEXT NOT NULL DEFAULT '',
        ip TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL DEFAULT {TS})""",
    "CREATE INDEX IF NOT EXISTS security_audit_user ON security_audit(user_id,created_at)",
    """CREATE TABLE IF NOT EXISTS workspace_quotas(
        workspace_id TEXT PRIMARY KEY NOT NULL REFERENCES workspace(id),
        runs_per_day INTEGER NOT NULL,
        concurrent_runs INTEGER NOT NULL,
        max_token_budget INTEGER NOT NULL,
        documents_bytes INTEGER NOT NULL,
        retention_days INTEGER)""",
    f"""CREATE TABLE IF NOT EXISTS queue_deliveries(
        execution TEXT PRIMARY KEY NOT NULL REFERENCES attempts(id),
        published TEXT NOT NULL DEFAULT {TS})""",
    """CREATE TABLE IF NOT EXISTS alembic_version(
        version_num VARCHAR(32) PRIMARY KEY NOT NULL)""",
    """CREATE OR REPLACE FUNCTION nodrix_immutable_version() RETURNS trigger AS $$
       BEGIN RAISE EXCEPTION 'immutable version'; END;
       $$ LANGUAGE plpgsql""",
    "DROP TRIGGER IF EXISTS immutable_update ON versions",
    """CREATE TRIGGER immutable_update BEFORE UPDATE ON versions
       FOR EACH ROW EXECUTE FUNCTION nodrix_immutable_version()""",
    "DROP TRIGGER IF EXISTS immutable_delete ON versions",
    """CREATE TRIGGER immutable_delete BEFORE DELETE ON versions
       FOR EACH ROW EXECUTE FUNCTION nodrix_immutable_version()""",
]


def ensure_schema(engine):
    with engine.begin() as db:
        for statement in DDL:
            db.exec_driver_sql(statement)
        current = db.exec_driver_sql("SELECT version_num FROM alembic_version LIMIT 1").first()
        if not current:
            db.exec_driver_sql("INSERT INTO alembic_version(version_num) VALUES ('006')")
