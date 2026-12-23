import json
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, create_engine, event

ROOT = Path(__file__).resolve().parents[2]


def uid():
    return str(uuid4())


def digest(data):
    raw = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(raw.encode()).hexdigest()


@contextmanager
def write(engine):
    with engine.begin() as db:
        db.exec_driver_sql("BEGIN IMMEDIATE")
        yield db.exec_driver_sql


def initialize(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(URL.create("sqlite", database=str(path)))

    @event.listens_for(engine, "connect")
    def configure(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=5000")

    with engine.begin() as db:
        db.exec_driver_sql("PRAGMA journal_mode=WAL")
        config = Config()
        config.set_main_option("script_location", str(ROOT / "migrations"))
        config.attributes["connection"] = db
        command.upgrade(config, "head")
        workspace = db.exec_driver_sql("SELECT id FROM workspace").scalar()
        if not workspace:
            workspace = uid()
            db.exec_driver_sql("INSERT INTO workspace VALUES (?)", (workspace,))
    return engine, workspace


def save_run(sql, run):
    sql("UPDATE runs SET status=?, snapshot=? WHERE id=?",
        (run["status"], json.dumps(run), run["id"]))
    sql("INSERT INTO events(run,seq,kind) VALUES (?,?,?)",
        (run["id"], run["revision"], run["status"]))
