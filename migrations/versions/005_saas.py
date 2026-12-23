from alembic import op

revision = "005"
down_revision = "004"


def upgrade():
    op.execute("""CREATE TABLE users(
        id TEXT PRIMARY KEY NOT NULL,
        email TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        disabled INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    op.execute("""CREATE TABLE workspace_info(
        workspace_id TEXT PRIMARY KEY NOT NULL REFERENCES workspace,
        name TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    op.execute("""INSERT INTO workspace_info(workspace_id,name)
        SELECT id, 'Личное пространство' FROM workspace
        WHERE id NOT IN (SELECT workspace_id FROM workspace_info)""")
    op.execute("""CREATE TABLE memberships(
        user_id TEXT NOT NULL REFERENCES users,
        workspace_id TEXT NOT NULL REFERENCES workspace,
        role TEXT NOT NULL CHECK(role IN ('owner','editor','viewer')),
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(user_id,workspace_id))""")
    op.execute("CREATE INDEX membership_workspace ON memberships(workspace_id)")
    op.execute("""CREATE TABLE auth_sessions(
        id TEXT PRIMARY KEY NOT NULL,
        user_id TEXT NOT NULL REFERENCES users,
        token_hash TEXT NOT NULL UNIQUE,
        csrf_hash TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        expires_at TEXT NOT NULL,
        revoked_at TEXT,
        user_agent TEXT,
        ip TEXT)""")
    op.execute("CREATE INDEX session_user ON auth_sessions(user_id,revoked_at)")
    op.execute("""CREATE TABLE password_resets(
        id TEXT PRIMARY KEY NOT NULL,
        user_id TEXT NOT NULL REFERENCES users,
        token_hash TEXT NOT NULL UNIQUE,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        expires_at TEXT NOT NULL,
        used_at TEXT)""")
    op.execute("CREATE INDEX reset_user ON password_resets(user_id,used_at)")
    op.execute("""CREATE TABLE security_audit(
        id TEXT PRIMARY KEY NOT NULL,
        user_id TEXT,
        workspace_id TEXT,
        action TEXT NOT NULL,
        detail TEXT NOT NULL DEFAULT '',
        ip TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    op.execute("CREATE INDEX security_audit_user ON security_audit(user_id,created_at)")
    op.execute("""CREATE TABLE workspace_quotas(
        workspace_id TEXT PRIMARY KEY NOT NULL REFERENCES workspace,
        runs_per_day INTEGER NOT NULL,
        concurrent_runs INTEGER NOT NULL,
        max_token_budget INTEGER NOT NULL,
        documents_bytes INTEGER NOT NULL,
        retention_days INTEGER)""")
