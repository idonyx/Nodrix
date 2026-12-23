from alembic import op

revision = "002"
down_revision = "001"


def upgrade():
    op.execute("""CREATE TABLE attempts(
        id TEXT PRIMARY KEY NOT NULL, run TEXT NOT NULL REFERENCES runs,
        node TEXT NOT NULL, number INTEGER NOT NULL, state TEXT NOT NULL,
        token TEXT, started TEXT, deadline TEXT, finished TEXT, error TEXT,
        UNIQUE(run,node,number))""")
    op.execute("CREATE INDEX leases ON attempts(state,deadline)")
    op.execute("""CREATE TABLE outbox(
        execution TEXT PRIMARY KEY NOT NULL REFERENCES attempts, created TEXT NOT NULL)""")
    op.execute("""CREATE TABLE calls(
        id TEXT PRIMARY KEY NOT NULL, execution TEXT NOT NULL REFERENCES attempts,
        call_index INTEGER NOT NULL, reserved INTEGER NOT NULL, used INTEGER NOT NULL DEFAULT 0,
        usage TEXT, UNIQUE(execution,call_index))""")
    op.execute("""CREATE TABLE documents(
        id TEXT PRIMARY KEY NOT NULL, workspace TEXT NOT NULL REFERENCES workspace,
        name TEXT NOT NULL, content BLOB NOT NULL, UNIQUE(workspace,name))""")
    op.execute("""CREATE TABLE artifacts(
        id TEXT PRIMARY KEY NOT NULL, workspace TEXT NOT NULL REFERENCES workspace,
        kind TEXT NOT NULL, content BLOB NOT NULL, digest TEXT NOT NULL)""")
