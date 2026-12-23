"""Offline verified SQLite copy. Never replace an existing destination."""
import argparse
import json
import sqlite3
from itertools import zip_longest
from contextlib import closing
from pathlib import Path

from .db import digest


def copy(source, destination):
    with closing(sqlite3.connect(source.resolve(strict=True).as_uri()+"?mode=ro", uri=True)) as src:
        destination.touch(exist_ok=False)
        with closing(sqlite3.connect(destination)) as dst:
            src.execute("BEGIN")
            src.backup(dst)
            if dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or list(dst.execute("PRAGMA foreign_key_check")):
                raise ValueError("Invalid SQLite copy")
            for table in ("workflows", "versions", "runs", "attempts", "documents", "artifacts"):
                query = f"SELECT count(*) FROM {table}"
                if src.execute(query).fetchone() != dst.execute(query).fetchone():
                    raise ValueError(table)
            for raw, in dst.execute("SELECT snapshot FROM versions"):
                data = json.loads(raw)
                if data["digest"] != digest(dict(definition=data["definition"], layout=data["layout"])):
                    raise ValueError("Version digest mismatch")
            if any(a != b for a,b in zip_longest(src.iterdump(), dst.iterdump())):
                raise ValueError("Data mismatch")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("source", type=Path)
    cli.add_argument("destination", type=Path)
    args = cli.parse_args()
    copy(args.source, args.destination)
