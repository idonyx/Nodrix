import json
from hashlib import sha256
from threading import Lock

from fastapi import HTTPException, Response
from intelligence.knowledge import Knowledge

from runner.controller import Patch, Scope, Snapshot
from .db import save_run, uid, write


class Ports:
    def __init__(self, engine, workspace, models, github=None, snapshots=None):
        self.github = github
        self.snapshots = {} if snapshots is None else snapshots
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
            if sql("""INSERT INTO calls(id,execution,call_index,reserved)
                      VALUES (?,?,?,?)
                      ON CONFLICT(execution,call_index) DO NOTHING""",
                   (key, execution, index, limit)).rowcount:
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

    def resolve_pr(self, run, execution):
        if not self.github or not self.authorize(run, execution):
            raise PermissionError
        with self.engine.connect() as db:
            client, token, *_ = self.github
            data = db.exec_driver_sql("SELECT snapshot FROM pull_requests WHERE run=? AND installation=?",
                                      (run, client.installation_id)).scalar()
            if not data or json.loads(data)["repoId"] != client.repo_id:
                raise PermissionError
            return client, json.loads(data), token

    def verify_pr(self, execution, parent):
        with self.engine.connect() as db:
            row = db.exec_driver_sql("""SELECT r.snapshot,v.snapshot FROM attempts a
                JOIN runs r ON r.id=a.run JOIN versions v ON v.id=r.version
                WHERE a.id=? AND r.workspace=? AND a.state='running'""",
                (execution, self.workspace)).first()
            if not row:
                return False
            ids = {n["id"] for n in json.loads(row[1])["definition"]["nodes"] if n["type"]=="pr_diff"}
            return any(n["nodeId"] in ids and n.get("output") == parent
                       for n in json.loads(row[0])["nodes"])

    def binding(self, sql, execution):
        row = sql("""SELECT r.id,r.version,v.workflow,v.snapshot,a.node FROM runs r
                     JOIN attempts a ON r.id=a.run JOIN versions v ON v.id=r.version
                     WHERE a.id=? AND a.state='running' AND r.workspace=?""",
                  (execution, self.workspace)).first()
        if (not row or row.version not in self.snapshots or
                self.snapshots[row.version].scope.workspace != self.workspace or
                self.snapshots[row.version].scope.project != row.workflow):
            raise PermissionError
        graph = json.loads(row.snapshot)["definition"]
        return row, graph, self.snapshots[row.version]

    def snapshot(self, execution, paths):
        with self.engine.connect() as db:
            row, graph, source = self.binding(db.exec_driver_sql, execution)
            if set(paths) & source.tests or not set(paths) <= source.files.keys():
                return None
            return dict(workspaceId=self.workspace, snapshotId=source.id, baseSha=source.revision,
                        files={p:source.files[p].decode("utf8") for p in paths})

    def save_patch(self, execution, snapshot_id, revision, content):
        with write(self.engine) as sql:
            row, graph, source = self.binding(sql, execution)
            if (source.id, source.revision) != (snapshot_id, revision):
                return None
            paths = next(n["config"]["files"] for n in graph["nodes"] if n["id"] == row.node)
            key = uid()
            sql("INSERT INTO artifacts(id,workspace,kind,content,digest) VALUES (?,?,?,?,?)",
                (key, self.workspace, "patch", content, sha256(content).hexdigest()))
            sql("INSERT INTO patches(artifact,execution,snapshot,revision,selected) VALUES (?,?,?,?,?)",
                (key, execution, snapshot_id, revision, json.dumps(paths)))
            return key

    def resolve_patch(self, run, execution):
        with self.engine.connect() as db:
            row, graph, source = self.binding(db.exec_driver_sql, execution)
            parents = [e["from"] for e in graph["edges"] if e["to"] == row.node]
            if run != row.id or len(parents) != 1:
                raise PermissionError
            data = db.exec_driver_sql("""SELECT p.*,f.content,f.digest FROM patches p
                JOIN attempts a ON p.execution=a.id JOIN artifacts f ON f.id=p.artifact
                WHERE a.run=? AND a.node=? AND a.state='succeeded' AND f.workspace=?
                AND p.snapshot=? AND p.revision=?""",
                (run, parents[0], self.workspace, source.id, source.revision)).one_or_none()
            if not data:
                raise PermissionError
            scope = Scope(self.workspace, row.workflow, source.scope.user, execution)
            snapshot = Snapshot(scope, source.id, source.revision, source.files, source.tests)
            patch = Patch(scope, data.artifact, source.id, source.revision,
                          frozenset(json.loads(data.selected)), data.content, data.digest)
            return scope, snapshot, patch


class PortRegistry:
    """Lazily binds a workspace to its knowledge index and authorization scope.

    A single app process may serve several workspaces.  Workers resolve the
    workspace from the attempt row and never share a Knowledge instance between
    tenants.
    """

    def __init__(self, engine, default_workspace, models, github=None, snapshots=None):
        self.engine = engine
        self.default_workspace = default_workspace
        self.models = models or {}
        self.github = github
        self.snapshots = {} if snapshots is None else snapshots
        self._bindings = {}
        self._lock = Lock()

    def for_workspace(self, workspace):
        with self._lock:
            bound = self._bindings.get(workspace)
            if bound is None:
                bound = Ports(self.engine, workspace, self.models, self.github, self.snapshots)
                self._bindings[workspace] = bound
            return bound


def routes(api, ports, quota_defaults=None, connection_info=None):
    """Register workspace-scoped endpoints.

    ``ports`` is a PortRegistry (or, for backwards compatibility, a single Ports
    instance in which case every request must address its workspace).
    """
    from .operations import check_document_quota

    def bind(workspace_id):
        if isinstance(ports, PortRegistry):
            return ports.for_workspace(workspace_id)
        if getattr(ports, "workspace", None) != workspace_id:
            raise HTTPException(404, "Пространство не найдено")
        return ports

    @api.get("/connections")
    def connections(workspace_id: str):
        bound = bind(workspace_id)
        if connection_info is not None:
            info = connection_info(bound.workspace)
            # Runtime availability may differ from the static trusted config when
            # callers pass Ports directly. Keep the live model registry authoritative.
            for item in info.get("items", []):
                if item["provider"] in ("local", "openai"):
                    model = bound.models.get(item["provider"])
                    item["available"] = bool(model)
                    if model:
                        item.update(model=model.model, endpoint=model.endpoint,
                                    allowExternal=bool(model.allow_external),
                                    apiKeyConfigured=bool(model.api_key))
            return info
        return dict(items=[dict(provider=p, available=p == "demo" or p in bound.models, mode=p)
                           for p in ("demo", "local", "openai")])

    @api.get("/documents")
    def documents(workspace_id: str):
        bound = bind(workspace_id)
        with bound.engine.connect() as db:
            rows = db.exec_driver_sql("SELECT id,name FROM documents WHERE workspace=?", (workspace_id,))
            return dict(items=[dict(id=r.id, name=r.name, status="ready") for r in rows])

    @api.post("/documents", status_code=202)
    def upload(body: dict, workspace_id: str):
        bound = bind(workspace_id)
        name, text = body.get("name"), body.get("text")
        if not isinstance(name, str) or not isinstance(text, str) or set(body) != {"name", "text"}:
            raise HTTPException(422, "Ожидаются name и text")
        raw = text.encode()
        if len(raw) > 2 * 1024**2:
            raise HTTPException(413, "Документ превышает 2 МиБ")
        check_document_quota(bound.engine, workspace_id, name, len(raw), quota_defaults)
        with write(bound.engine) as sql:
            key = sql("SELECT id FROM documents WHERE workspace=? AND name=?",
                      (workspace_id, name)).scalar() or uid()
            try:
                actual = bound.knowledge.index(key, name, raw)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            if actual == key:
                sql("""INSERT INTO documents(id,workspace,name,content) VALUES (?,?,?,?)
                       ON CONFLICT(id) DO UPDATE SET content=excluded.content""",
                    (key, workspace_id, name, raw))
        return dict(id=actual, status="ready")

    @api.get("/documents/search")
    def search(query: str, workspace_id: str):
        bound = bind(workspace_id)
        return dict(items=bound.knowledge.search(query))

    @api.delete("/documents/{key}", status_code=204)
    def delete(key: str, workspace_id: str):
        bound = bind(workspace_id)
        with write(bound.engine) as sql:
            if not sql("DELETE FROM documents WHERE workspace=? AND id=?", (workspace_id, key)).rowcount:
                raise HTTPException(404, "Документ не найден")
            bound.knowledge.delete(key)
        return Response(status_code=204)

    @api.get("/artifacts/{key}")
    def download(key: str, workspace_id: str):
        bound = bind(workspace_id)
        with bound.engine.connect() as db:
            row = db.exec_driver_sql("SELECT content FROM artifacts WHERE workspace=? AND id=?",
                                     (workspace_id, key)).first()
            if not row:
                raise HTTPException(404, "Файл не найден")
            return Response(row.content, media_type="application/octet-stream",
                            headers={"Content-Disposition": "attachment", "X-Content-Type-Options": "nosniff"})
