import json
from hashlib import sha256

from fastapi import HTTPException, Response
from intelligence.knowledge import Knowledge

from .db import save_run, uid, write


class Ports:
    def __init__(self, engine, workspace, models):
        self.engine = engine
        self.workspace_id = self.workspace = workspace
        self.models = models
        self.knowledge = Knowledge(workspace)
        with engine.connect() as db:
            for row in db.exec_driver_sql("SELECT * FROM documents WHERE workspace=?", (workspace,)):
                self.knowledge.index(row.id, row.name, row.content)

    def authorize(self, run, execution):
        with self.engine.connect() as db:
            return bool(db.exec_driver_sql(
                """SELECT 1 FROM runs r JOIN attempts a ON a.run=r.id
                   WHERE r.id=? AND a.id=? AND a.state='running' AND r.workspace=?""",
                (run, execution, self.workspace)).scalar())

    def reserve(self, execution, index, limit):
        if type(limit) is not int or limit <= 0 or index not in range(6):
            return None
        with write(self.engine) as sql:
            row = sql("""SELECT r.id,r.body FROM runs r JOIN attempts a ON a.run=r.id
                         WHERE a.id=? AND a.state='running' AND r.workspace=?""",
                      (execution, self.workspace)).first()
            if not row:
                return None
            spent = sql("""SELECT coalesce(sum(reserved+used),0) FROM calls
                           JOIN attempts ON attempts.id=calls.execution WHERE run=?""", (row.id,)).scalar()
            if spent + limit > json.loads(row.body)["tokenLimit"]:
                return None
            key = uid()
            if sql("""INSERT OR IGNORE INTO calls(id,execution,call_index,reserved)
                      VALUES (?,?,?,?)""", (key, execution, index, limit)).rowcount:
                return key

    def settle(self, key, usage):
        with write(self.engine) as sql:
            row = sql("""SELECT r.snapshot FROM calls c JOIN attempts a ON c.execution=a.id
                         JOIN runs r ON r.id=a.run WHERE c.id=? AND r.workspace=? AND c.usage IS NULL""",
                      (key, self.workspace)).first()
            if not row:
                return
            measured = usage["status"] == "measured"
            used = usage["inputTokens"] + usage["outputTokens"] if measured else 0
            sql("""UPDATE calls SET used=?,reserved=CASE WHEN ? THEN 0 ELSE reserved END,
                   usage=? WHERE id=?""", (used, measured, json.dumps(usage), key))
            run = json.loads(row.snapshot)
            run["usage"].append(usage)
            run["revision"] += 1
            save_run(sql, run)

    def artifact(self, kind, content):
        key = uid()
        digest = sha256(content).hexdigest()
        with write(self.engine) as sql:
            sql("INSERT INTO artifacts VALUES (?,?,?,?,?)",
                (key, self.workspace, kind, content, digest))
        return dict(id=key, kind=kind, sizeBytes=len(content), sha256=digest)


def routes(api, ports):
    workspace = ports.workspace

    @api.get("/connections")
    def connections():
        return dict(items=[dict(provider=p, available=p == "demo" or p in ports.models,
                                mode=p) for p in ("demo", "local", "openai")])

    @api.get("/documents")
    def documents():
        with ports.engine.connect() as db:
            rows = db.exec_driver_sql("SELECT id,name FROM documents WHERE workspace=?", (workspace,))
            return dict(items=[dict(id=r.id, name=r.name, status="ready") for r in rows])

    @api.post("/documents", status_code=202)
    def upload(body: dict):
        name, text = body.get("name"), body.get("text")
        if not isinstance(name, str) or not isinstance(text, str) or set(body) != {"name", "text"}:
            raise HTTPException(422, "Ожидаются name и text")
        raw = text.encode()
        if len(raw) > 2 * 1024**2:
            raise HTTPException(413, "Документ превышает 2 МиБ")
        with write(ports.engine) as sql:
            key = sql("SELECT id FROM documents WHERE workspace=? AND name=?",
                      (workspace, name)).scalar() or uid()
            try:
                actual = ports.knowledge.index(key, name, raw)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            if actual == key:
                sql("""INSERT INTO documents VALUES (?,?,?,?)
                       ON CONFLICT(id) DO UPDATE SET content=excluded.content""",
                    (key, workspace, name, raw))
        return dict(id=actual, status="ready")

    @api.get("/documents/search")
    def search(query: str):
        return dict(items=ports.knowledge.search(query))

    @api.delete("/documents/{key}", status_code=204)
    def delete(key: str):
        with write(ports.engine) as sql:
            if not sql("DELETE FROM documents WHERE workspace=? AND id=?", (workspace, key)).rowcount:
                raise HTTPException(404, "Документ не найден")
            ports.knowledge.delete(key)
        return Response(status_code=204)

    @api.get("/artifacts/{key}")
    def download(key: str):
        with ports.engine.connect() as db:
            row = db.exec_driver_sql("SELECT content FROM artifacts WHERE workspace=? AND id=?",
                                     (workspace, key)).first()
            if not row:
                raise HTTPException(404, "Файл не найден")
            return Response(row.content, media_type="application/octet-stream",
                            headers={"Content-Disposition": "attachment", "X-Content-Type-Options": "nosniff"})
