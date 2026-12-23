from alembic import op

revision = "004"
down_revision = "003"


def upgrade():
    op.execute("""CREATE TABLE audit(
        id INTEGER PRIMARY KEY, workspace TEXT NOT NULL REFERENCES workspace,
        actor TEXT NOT NULL, method TEXT NOT NULL, route TEXT NOT NULL,
        status INTEGER NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP)""")
