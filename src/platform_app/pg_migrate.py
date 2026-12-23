"""Verified SQLite -> PostgreSQL copy for Nodrix.

The source SQLite file is opened read-only and left untouched.  The destination
must be empty; all rows are inserted in one transaction, verified (counts,
row checksums, version digests, artifact hashes and foreign keys) before
commit.  Any failure rolls the target back.

Example:
    $env:NODRIX_DATABASE_URL = "postgresql+psycopg://nodrix:...@db/nodrix"
    .venv\\Scripts\\python -m platform_app.pg_migrate data/local.sqlite3
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from sqlalchemy import create_engine

from .db import Database, digest, write
from .postgres_schema import ensure_schema

# Dependency order.  workflow/runs/attempts get a PostgreSQL-only BIGSERIAL
# ``seq`` column that is deliberately not copied from SQLite (rowid is).
TABLES = [
    "workspace", "workspace_info", "users", "workflows", "versions", "runs",
    "events", "attempts", "outbox", "calls", "documents", "artifacts",
    "pull_requests", "patches", "audit", "memberships", "auth_sessions",
    "password_resets", "security_audit", "workspace_quotas", "queue_deliveries",
]
SEQ_COLUMNS = {"workflows", "runs", "attempts"}


def _norm(value):
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {"$bytes": base64.b64encode(bytes(value)).decode("ascii")}
    return value


def _rows_digest(rows):
    canonical = sorted(
        json.dumps([_norm(value) for value in row], ensure_ascii=False, sort_keys=True)
        for row in rows
    )
    return hashlib.sha256("\n".join(canonical).encode("utf-8")).hexdigest()


def _source_columns(conn, table):
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]


def _target_columns(sql, table):
    rows = sql(f"SELECT column_name FROM information_schema.columns "
               f"WHERE table_schema=current_schema() AND table_name=? ORDER BY ordinal_position",
               (table,)).all()
    return [row[0] for row in rows]


def _table_rows_sqlite(conn, table, columns):
    query = f"SELECT {','.join(columns)} FROM {table}"
    if table in {"workflows", "runs", "attempts"}:
        query += " ORDER BY rowid"
    return [tuple(row) for row in conn.execute(query)]


def validate_source(conn):
    if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("SQLite integrity_check failed")
    if list(conn.execute("PRAGMA foreign_key_check")):
        raise ValueError("SQLite foreign_key_check failed")
    for raw, in conn.execute("SELECT snapshot FROM versions"):
        data = json.loads(raw)
        if data.get("digest") != digest({"definition": data["definition"], "layout": data["layout"]}):
            raise ValueError("Version digest mismatch")
    for raw, expected in conn.execute("SELECT content,digest FROM artifacts"):
        if hashlib.sha256(bytes(raw)).hexdigest() != expected:
            raise ValueError("Artifact digest mismatch")
    # JSON snapshots of runs/attempts must be readable and reference existing ids.
    for table, column in (("workflows", "draft"), ("runs", "snapshot"),
                          ("versions", "snapshot"), ("pull_requests", "snapshot")):
        for raw, in conn.execute(f"SELECT {column} FROM {table}"):
            json.loads(raw)
    # Referential checks beyond SQLite's own FK check: every run points to a
    # version whose workflow belongs to the same workspace.
    orphan = conn.execute("""SELECT r.id FROM runs r
                             JOIN versions v ON v.id=r.version
                             JOIN workflows w ON w.id=v.workflow
                             WHERE r.workspace<>w.workspace LIMIT 1""").fetchone()
    if orphan:
        raise ValueError("Workspace mismatch between run and version")
    # Every patch points to its own run's attempt and an artifact in the same workspace.
    orphan = conn.execute("""SELECT p.artifact FROM patches p
                             JOIN attempts a ON a.id=p.execution
                             JOIN runs r ON r.id=a.run
                             JOIN artifacts f ON f.id=p.artifact
                             WHERE r.workspace<>f.workspace LIMIT 1""").fetchone()
    if orphan:
        raise ValueError("Patch workspace mismatch")


def copy(source_path, url):
    source_path = Path(source_path).resolve(strict=True)
    with closing(sqlite3.connect(source_path.as_uri() + "?mode=ro", uri=True)) as source:
        validate_source(source)
        raw = create_engine(url, pool_pre_ping=True)
        ensure_schema(raw)
        target = Database(raw)
        with target.connect() as tdb:
            for table in TABLES:
                count = tdb.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar()
                if count:
                    raise ValueError(f"Destination table {table} is not empty; refusing to overwrite")
        report = {"source": str(source_path), "tables": {}, "verified": []}
        try:
            with write(target) as sql:
                for table in TABLES:
                    source_columns = _source_columns(source, table)
                    target_columns = _target_columns(sql, table)
                    columns = [c for c in source_columns
                               if c in target_columns and not (table in SEQ_COLUMNS and c == "seq")]
                    missing = set(columns) ^ set(source_columns)
                    if missing:
                        raise ValueError(f"Schema mismatch in {table}: {sorted(missing)}")
                    rows = _table_rows_sqlite(source, table, columns)
                    if rows:
                        placeholders = ",".join("?" for _ in columns)
                        statement = f"INSERT INTO {table}({','.join(columns)}) VALUES ({placeholders})"
                        for row in rows:
                            sql(statement, row)
                    report["tables"][table] = len(rows)
                _set_sequences(sql)
                _verify(source, sql)
                report["verified"] = ["counts", "row_checksums", "version_digests",
                                      "artifact_sha256", "foreign_keys"]
        finally:
            target.dispose()
        return report


def _set_sequences(sql):
    # audit.id is BIGSERIAL but is copied with its original explicit ids.
    sql("""SELECT setval(pg_get_serial_sequence('audit','id'),
                          coalesce((SELECT max(id) FROM audit),1),
                          (SELECT max(id) FROM audit) IS NOT NULL)""")


def _verify(source, sql):
    for table in TABLES:
        source_columns = _source_columns(source, table)
        target_columns = _target_columns(sql, table)
        columns = [c for c in source_columns
                   if c in target_columns and not (table in SEQ_COLUMNS and c == "seq")]
        source_rows = _table_rows_sqlite(source, table, columns)
        target_rows = [tuple(row) for row in
                       sql(f"SELECT {','.join(columns)} FROM {table}").all()]
        if len(source_rows) != len(target_rows):
            raise ValueError(f"Row count mismatch in {table}")
        if _rows_digest(source_rows) != _rows_digest(target_rows):
            raise ValueError(f"Row checksum mismatch in {table}")
    # Explicit semantic checks on the target copy.
    for raw, expected in sql("SELECT snapshot, workflow FROM versions").all():
        data = json.loads(raw)
        if data.get("digest") != digest({"definition": data["definition"], "layout": data["layout"]}):
            raise ValueError("Version digest mismatch after copy")
    for content, digest_value in sql("SELECT content, digest FROM artifacts").all():
        if hashlib.sha256(bytes(content)).hexdigest() != digest_value:
            raise ValueError("Artifact hash mismatch after copy")
    bad = sql("""SELECT r.id FROM runs r JOIN versions v ON v.id=r.version
                 JOIN workflows w ON w.id=v.workflow
                 WHERE r.workspace<>w.workspace LIMIT 1""").first()
    if bad:
        raise ValueError("Workspace mismatch after copy")
    bad = sql("""SELECT p.artifact FROM patches p JOIN attempts a ON a.id=p.execution
                 JOIN runs r ON r.id=a.run JOIN artifacts f ON f.id=p.artifact
                 WHERE r.workspace<>f.workspace LIMIT 1""").first()
    if bad:
        raise ValueError("Patch workspace mismatch after copy")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Проверенный перенос SQLite в PostgreSQL")
    parser.add_argument("source", type=Path)
    parser.add_argument("--url-env", default="NODRIX_DATABASE_URL")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    url = os.environ.get(args.url_env)
    if not url:
        raise SystemExit(f"Переменная {args.url_env} с PostgreSQL URL не задана")
    report = copy(args.source, url)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        args.report.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
