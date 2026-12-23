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


class _Connection:
    """Small DB-API compatibility layer for PostgreSQL and SQLite.

    Application SQL uses ``?`` placeholders in the SQLite reference profile.
    SQLAlchemy's PostgreSQL driver uses ``%s``; translating here keeps every
    repository statement portable and avoids a second SQL dialect to maintain.
    """

    def __init__(self, database, context):
        self._database = database
        self._context = context
        self._connection = None

    def __enter__(self):
        self._connection = self._context.__enter__()
        return self

    def __exit__(self, *args):
        return self._context.__exit__(*args)

    def exec_driver_sql(self, statement, parameters=()):
        if self._database.name == "postgresql":
            statement = statement.replace("?", "%s")
        return self._connection.exec_driver_sql(statement, parameters)

    def __getattr__(self, name):
        return getattr(self._connection, name)


class Database:
    """Engine facade with the subset of SQLAlchemy's API used by Nodrix."""

    def __init__(self, raw):
        self.raw = raw
        self.name = raw.dialect.name
        self.dialect = raw.dialect

    def connect(self):
        return _Connection(self, self.raw.connect())

    def begin(self):
        return _Connection(self, self.raw.begin())

    def dispose(self):
        return self.raw.dispose()


def dialect_name(engine):
    return getattr(engine, "name", None) or engine.dialect.name


def row_column(engine):
    """Numeric insertion-order column for cursor pagination."""
    return "seq" if dialect_name(engine) == "postgresql" else "rowid"


def byte_length(engine, column="content"):
    return ("octet_length(" if dialect_name(engine) == "postgresql" else "length(") + column + ")"


@contextmanager
def write(engine):
    with engine.begin() as db:
        if dialect_name(engine) == "postgresql":
            # Serialize scheduler/worker state transitions across processes.
            # This matches SQLite BEGIN IMMEDIATE semantics; planner decisions
            # still happen outside this lock and are validated against revision.
            db.exec_driver_sql("SELECT pg_advisory_xact_lock(748392014)")
        else:
            db.exec_driver_sql("BEGIN IMMEDIATE")
        yield db.exec_driver_sql


def initialize(path=None, *, url=None):
    if url:
        if not str(url).startswith(("postgresql://", "postgres://", "postgresql+psycopg://")):
            raise ValueError("Неподдерживаемый URL базы данных")
        raw = create_engine(url, pool_pre_ping=True)
        from .postgres_schema import ensure_schema
        ensure_schema(raw)
    else:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = create_engine(URL.create("sqlite", database=str(path)))

        @event.listens_for(raw, "connect")
        def configure(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA busy_timeout=5000")

        with raw.begin() as db:
            db.exec_driver_sql("PRAGMA journal_mode=WAL")
            config = Config()
            config.set_main_option("script_location", str(ROOT / "migrations"))
            config.attributes["connection"] = db
            command.upgrade(config, "head")
    engine = Database(raw)
    with write(engine) as sql:
        workspace = sql("SELECT id FROM workspace").scalar()
        if not workspace:
            workspace = uid()
            sql("INSERT INTO workspace(id) VALUES (?)", (workspace,))
        exists = sql("SELECT 1 FROM workspace_info WHERE workspace_id=?", (workspace,)).first()
        if not exists:
            sql("INSERT INTO workspace_info(workspace_id,name) VALUES (?,?)",
                (workspace, "Личное пространство"))
    return engine, workspace


def save_run(sql, run):
    sql("UPDATE runs SET status=?, snapshot=? WHERE id=?",
        (run["status"], json.dumps(run), run["id"]))
    sql("INSERT INTO events(run,seq,kind) VALUES (?,?,?)",
        (run["id"], run["revision"], run["status"]))
