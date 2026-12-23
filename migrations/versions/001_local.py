from alembic import op

revision = "001"
down_revision = None


def upgrade():
    op.execute("CREATE TABLE workspace(id TEXT PRIMARY KEY NOT NULL)")
    op.execute("""CREATE TABLE workflows(
        id TEXT PRIMARY KEY NOT NULL, workspace TEXT NOT NULL REFERENCES workspace,
        draft TEXT NOT NULL)""")
    op.execute("""CREATE TABLE versions(
        id TEXT PRIMARY KEY NOT NULL, workflow TEXT NOT NULL REFERENCES workflows,
        number INTEGER NOT NULL, snapshot TEXT NOT NULL, UNIQUE(workflow,number))""")
    for action in ("UPDATE", "DELETE"):
        op.execute(f"""CREATE TRIGGER immutable_{action} BEFORE {action} ON versions
            BEGIN SELECT RAISE(ABORT,'immutable version'); END""")
    op.execute("""CREATE TABLE runs(
        id TEXT PRIMARY KEY NOT NULL, workspace TEXT NOT NULL REFERENCES workspace,
        version TEXT NOT NULL REFERENCES versions, request_key TEXT NOT NULL,
        body_hash TEXT NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL,
        snapshot TEXT NOT NULL, UNIQUE(workspace,request_key))""")
    op.execute("CREATE INDEX queue ON runs(status)")
    op.execute("""CREATE TABLE events(
        run TEXT NOT NULL REFERENCES runs, seq INTEGER NOT NULL,
        kind TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(run,seq))""")
