from alembic import op

revision = "003"
down_revision = "002"


def upgrade():
    op.execute("""CREATE TABLE pull_requests(
        run TEXT PRIMARY KEY NOT NULL REFERENCES runs, installation INTEGER NOT NULL,
        delivery TEXT, snapshot TEXT NOT NULL, UNIQUE(installation,delivery))""")
    op.execute("""CREATE TABLE patches(
        artifact TEXT PRIMARY KEY NOT NULL REFERENCES artifacts,
        execution TEXT NOT NULL REFERENCES attempts, snapshot TEXT NOT NULL,
        revision TEXT NOT NULL, selected TEXT NOT NULL)""")
