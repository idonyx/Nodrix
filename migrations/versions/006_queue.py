from alembic import op

revision = "006"
down_revision = "005"


def upgrade():
    op.execute("""CREATE TABLE queue_deliveries(
        execution TEXT PRIMARY KEY NOT NULL REFERENCES attempts,
        published TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
