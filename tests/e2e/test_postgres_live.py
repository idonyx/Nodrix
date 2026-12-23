"""Live PostgreSQL integration tests (explicit opt-in).

Set ``NODRIX_TEST_PG_URL`` to a disposable PostgreSQL database URL, for example
``postgresql+psycopg://nodrix@127.0.0.1:5433/nodrix_test``.  Each test creates
an isolated schema and drops it afterwards.  Nothing here runs in the default
SQLite-only test suite.
"""
import hashlib
import json
import os
import sqlite3
import time
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from platform_app.api import create_app
from platform_app.examples import fixture, hello
from platform_app.pg_migrate import copy

PG_URL = os.environ.get("NODRIX_TEST_PG_URL")


@unittest.skipUnless(PG_URL, "NODRIX_TEST_PG_URL is not set")
class PostgresLiveTests(unittest.TestCase):
    def setUp(self):
        self.schema = "nodrix_test_" + uuid4().hex[:12]
        self.admin = create_engine(PG_URL)
        with self.admin.begin() as db:
            db.exec_driver_sql(f'CREATE SCHEMA "{self.schema}"')
        separator = "&" if "?" in PG_URL else "?"
        self.url = PG_URL + separator + "options=" + quote(f"-csearch_path={self.schema}")

    def tearDown(self):
        with self.admin.begin() as db:
            db.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{self.schema}" CASCADE')
        self.admin.dispose()

    def csrf(self, client):
        return {"X-CSRF-Token": client.cookies.get("nodrix_csrf")}

    def wait(self, client, url, terminal=("succeeded", "failed", "cancelled")):
        for _ in range(200):
            run = client.get(url).json()
            if run["status"] in terminal:
                return run
            time.sleep(.03)
        self.fail(run)

    def test_local_hello_run_filters_pagination_and_metrics(self):
        with TestClient(create_app(None, database_url=self.url, worker=True),
                        base_url="http://127.0.0.1") as c:
            workspace = c.get("/api/v1/session").json()["workspaceId"]
            base = "/api/v1/workspaces/" + workspace
            for index in range(3):
                draft = c.post(base + "/workflows", json={
                    "name": "pg-" + str(index), "definition": hello}).json()
                version = c.post(base + "/workflows/" + draft["id"] + "/versions",
                                 json={"revision": 1}).json()
                started = c.post(base + "/runs", headers={"Idempotency-Key": "pg-local-" + str(index)},
                                 json={"versionId": version["versionId"], "input": {}, "tokenLimit": 0})
                self.assertEqual(started.status_code, 202, started.text)
                run_url = base + "/runs/" + started.json()["runId"]
                saved = self.wait(c, run_url)
                self.assertEqual(saved["status"], "succeeded", saved)
                self.assertEqual(saved["result"]["text"], "Привет, мир!")
            history = c.get(base + "/runs?status=succeeded").json()
            self.assertEqual(len(history["items"]), 3)
            self.assertEqual(c.get(base + "/runs?status=failed").json()["items"], [])
            workflow = c.get(base + "/workflows").json()["items"][0]
            self.assertEqual(len(c.get(base + "/runs?workflowId=" + workflow["id"]).json()["items"]), 1)
            self.assertEqual(len(c.get(base + "/workflows").json()["items"]), 3)
            overview = c.get(base + "/workspace/overview").json()
            self.assertEqual(overview["usage"]["runs"], 3)
            self.assertEqual(overview["usage"]["runsToday"], 3)
            self.assertIn("nodrix_runs", c.get("/api/v1/metrics").text)

    def test_public_accounts_documents_quota_and_retention(self):
        with TestClient(create_app(None, database_url=self.url, worker=True, public=True,
                                   auth={"devResetTokens": True, "allowRegistration": True}),
                        base_url="http://localhost") as c:
            reg = c.post("/api/v1/auth/register", json={
                "email": "pg-user@example.test", "password": "CorrectHorse123",
                "name": "PG User", "workspaceName": "PG Space"})
            self.assertEqual(reg.status_code, 201, reg.text)
            base = "/api/v1/workspaces/" + reg.json()["workspaceId"]
            doc = c.post(base + "/documents", headers=self.csrf(c),
                         json={"name": "guide.md", "text": "PostgreSQL документ Nodrix"})
            self.assertEqual(doc.status_code, 202, doc.text)
            self.assertEqual(c.get(base + "/documents/search?query=PostgreSQL").json()["items"][0]["text"],
                             "PostgreSQL документ Nodrix")
            draft = c.post(base + "/workflows", headers=self.csrf(c),
                           json={"name": "pg-public", "definition": hello}).json()
            version = c.post(base + "/workflows/" + draft["id"] + "/versions",
                             headers=self.csrf(c), json={"revision": 1}).json()
            self.assertEqual(c.patch(base + "/workspace/quotas", headers=self.csrf(c),
                                     json={"runsPerDay": 1}).status_code, 200)
            body = {"versionId": version["versionId"], "input": {}, "tokenLimit": 0}
            first = c.post(base + "/runs", headers={"Idempotency-Key": "pg-public-1", **self.csrf(c)},
                           json=body)
            self.assertEqual(first.status_code, 202, first.text)
            saved = self.wait(c, base + "/runs/" + first.json()["runId"])
            self.assertEqual(saved["status"], "succeeded", saved)
            # Same idempotency key still replays; a new run hits today's quota.
            self.assertEqual(c.post(base + "/runs", headers={
                "Idempotency-Key": "pg-public-1", **self.csrf(c)}, json=body).status_code, 202)
            self.assertEqual(c.post(base + "/runs", headers={
                "Idempotency-Key": "pg-public-2", **self.csrf(c)}, json=body).status_code, 429)
            overview = c.get(base + "/workspace/overview").json()
            self.assertEqual(overview["usage"]["runsToday"], 1)
            self.assertEqual(overview["usage"]["documentsBytes"], len("PostgreSQL документ Nodrix".encode()))
            purged = c.post(base + "/workspace/retention/purge", headers=self.csrf(c),
                            json={"before": "2999-01-01T00:00:00Z"})
            self.assertEqual(purged.status_code, 200, purged.text)
            self.assertEqual(purged.json()["runs"], 1)
            self.assertEqual(c.get(base + "/runs").json()["items"], [])
            self.assertEqual(c.get(base + "/workspace/security-audit").json()["items"][0]["action"], "register")
            self.assertEqual(c.get("/api/v1/ready").status_code, 200)

    def test_sqlite_to_postgres_migration_verifies_and_unlocks_app(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        source = folder / "source.sqlite3"
        with TestClient(create_app(source, public=True, worker=True,
                                   auth={"devResetTokens": True}), base_url="http://localhost") as c:
            reg = c.post("/api/v1/auth/register", json={
                "email": "migration@example.test", "password": "CorrectHorse123",
                "name": "Migration", "workspaceName": "Migrated"}).json()
            csrf = self.csrf(c)
            base = "/api/v1/workspaces/" + reg["workspaceId"]
            self.assertEqual(c.post(base + "/documents", headers=csrf,
                                    json={"name": "source.md",
                                          "text": "Перенос\r\n\r\nПроверка PostgreSQL"}).status_code, 202)
            draft = c.post(base + "/workflows", headers=csrf,
                           json={"name": "migration-hello", "definition": hello}).json()
            version = c.post(base + "/workflows/" + draft["id"] + "/versions", headers=csrf,
                             json={"revision": 1}).json()
            started = c.post(base + "/runs", headers={"Idempotency-Key": "migration-run", **csrf},
                             json={"versionId": version["versionId"], "input": {}, "tokenLimit": 0}).json()
            self.assertEqual(self.wait(c, base + "/runs/" + started["runId"])["status"], "succeeded")
        # Seed a valid patch artifact so hash/reference verification is exercised
        # in addition to versions, runs and documents.
        content = b"--- a/file.py\n+++ b/file.py\n@@ -1 +1 @@\n-old\n+new\n"
        digest = hashlib.sha256(content).hexdigest()
        artifact = str(uuid4())
        with closing(sqlite3.connect(source)) as db:
            workspace = db.execute("SELECT workspace FROM runs WHERE id=?", (started["runId"],)).fetchone()[0]
            execution = db.execute("SELECT id FROM attempts WHERE run=? ORDER BY rowid LIMIT 1",
                                   (started["runId"],)).fetchone()[0]
            db.execute("INSERT INTO artifacts(id,workspace,kind,content,digest) VALUES (?,?,?,?,?)",
                       (artifact, workspace, "patch", content, digest))
            db.execute("INSERT INTO patches(artifact,execution,snapshot,revision,selected) VALUES (?,?,?,?,?)",
                       (artifact, execution, str(uuid4()), "a" * 40, json.dumps(["file.py"])))
            db.commit()

        report = copy(source, self.url)
        self.assertTrue(report["verified"])
        self.assertEqual(report["tables"]["workspace"], 2)
        self.assertEqual(report["tables"]["patches"], 1)
        self.assertEqual(report["tables"]["runs"], 1)
        # A non-empty destination is never overwritten.
        with self.assertRaises(ValueError):
            copy(source, self.url)

        with TestClient(create_app(None, database_url=self.url, public=True, worker=False,
                                   auth={"devResetTokens": True}), base_url="http://localhost") as c:
            login = c.post("/api/v1/auth/login", json={
                "email": "migration@example.test", "password": "CorrectHorse123"})
            self.assertEqual(login.status_code, 200, login.text)
            session = c.get("/api/v1/session").json()
            base = "/api/v1/workspaces/" + session["workspaceId"]
            self.assertEqual(session["workspaceName"], "Migrated")
            self.assertEqual(len(c.get(base + "/runs").json()["items"]), 1)
            self.assertEqual(c.get(base + "/documents/search?query=PostgreSQL").json()["items"][0]["text"],
                             "Проверка PostgreSQL")
            self.assertEqual(len(c.get(base + "/workflows").json()["items"]), 1)
            download = c.get(base + "/artifacts/" + artifact)
            self.assertEqual(download.status_code, 200, download.text)
            self.assertEqual(download.content, content)
            self.assertEqual(c.get(base + "/runs/" + started["runId"]).json()["status"], "succeeded")
            self.assertEqual(len(c.get(base + "/audit").json()["items"]), 4)


if __name__ == "__main__":
    unittest.main()
