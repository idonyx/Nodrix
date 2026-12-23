import json
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Event, Thread

from fastapi import APIRouter, FastAPI, Header, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException as HTTPError

import engine as dag
from . import examples
from .db import ROOT, digest, initialize, save_run, uid, write
from .dispatcher import ACTIVE, loop, terminate
from .ports import Ports, routes


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Graph(Body):
    definition: dict


class Source(Body):
    source: str


class Draft(Graph):
    name: str = Field(min_length=1)
    source: str = ""
    sourceDirty: bool = False
    layout: dict = {}


class Edit(Draft):
    revision: int
    source: str
    sourceDirty: bool
    layout: dict


class Publish(Body):
    revision: int


class Start(Body):
    versionId: str
    input: dict
    tokenLimit: int = Field(ge=0, le=8000)


def error(status, message, issues=None):
    return JSONResponse(dict(code=f"HTTP_{status}", message=message, issues=issues or [],
                             requestId=uid()), status_code=status)


def check(graph):
    if isinstance(graph.get("nodes"), list) and len(graph["nodes"]) > 100:
        raise HTTPException(422, "Не более 100 узлов")
    if isinstance(graph.get("edges"), list) and len(graph["edges"]) > 300:
        raise HTTPException(422, "Не более 300 связей")
    issue = next(examples.schema.iter_errors(graph), None)
    if issue:
        raise HTTPException(422, f"Неверное определение {issue.json_path}")


def create_app(path=None, *, planner=examples.plan, executor=examples.execute, worker=True,
               web_dist=ROOT / "web" / "dist", models=None, github=None, snapshots=None, accounts=None):
    path = path or Path(os.environ["LOCALAPPDATA"]) / "AIWorkflow" / "local.sqlite3"
    engine, workspace = initialize(path)
    token = secrets.token_urlsafe()
    ports = Ports(engine, workspace, models or {}, github, snapshots)

    @asynccontextmanager
    async def lifespan(app):
        stop = Event()
        thread = Thread(target=loop, args=(stop, engine, planner, executor, ports))
        if worker:
            thread.start()
        try:
            yield
        finally:
            stop.set()
            if worker:
                thread.join()
            engine.dispose()

    app = FastAPI(lifespan=lifespan)

    @app.middleware("http")
    async def local(request: Request, call_next):
        origin = request.headers.get("origin")
        if request.url.hostname not in ("127.0.0.1", "localhost") or (
            origin and origin != f"http://{request.headers['host']}"
        ):
            return error(401, "Только локальный доступ")
        route = request.url.path
        public = route in ("/api/v1/session", "/", "/app", "/app/", "/app/workflows", "/app/runs") or route.startswith(
            ("/assets/", "/app/")
        )
        if route == "/api/v1/hooks/github":
            public = True
        actor, role = "local", "owner"
        if accounts is not None and (not public or route == "/api/v1/session"):
            auth = request.headers.get("authorization", "")
            account = accounts.get(auth[7:]) if auth.startswith("Bearer ") and len(auth) >= 39 else None
            if not account or account[0] != workspace or account[2] not in ("owner","editor","viewer"):
                return error(401, "Нет доступа к пространству")
            _, actor, role = account
        elif not public and request.cookies.get("session") != token:
            return error(401, "Требуется сессия")
        request.state.role = role
        mutation = request.method not in ("GET", "HEAD", "OPTIONS")
        if mutation and role == "viewer":
            return error(403, "Только чтение")
        if mutation:
            length = request.headers.get("content-length", "0" if request.method == "DELETE" else "")
            if not length.isascii() or not length.isdecimal() or len(length) > 10:
                return error(411, "Требуется Content-Length")
            if int(length) > 4 * 1024**2:
                return error(413, "Запрос превышает 4 МиБ")
        response = await call_next(request)
        if mutation:
            template = getattr(request.scope.get("route"), "path", "unknown")
            with write(engine) as sql:
                sql("INSERT INTO audit(workspace,actor,method,route,status) VALUES (?,?,?,?,?)",
                    (workspace, actor, request.method, template, response.status_code))
        return response

    @app.exception_handler(HTTPError)
    async def http_error(request, exc):
        return error(exc.status_code, exc.detail)

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return error(422, "Проверьте параметры запроса")

    @app.exception_handler(NotImplementedError)
    async def unavailable(request, exc):
        return error(503, "Доступны только примеры M0")

    @app.get("/api/v1/session")
    def session(request: Request, response: Response):
        if accounts is None:
            response.set_cookie("session", token, httponly=True, samesite="strict")
        response.headers["Cache-Control"] = "no-store"
        return dict(workspaceId=workspace, role=request.state.role)

    api = APIRouter(prefix=f"/api/v1/workspaces/{workspace}")
    routes(api, ports)

    @api.get("/audit")
    def audit(request: Request):
        if request.state.role != "owner":
            raise HTTPException(403, "Только владелец")
        with engine.connect() as db:
            rows = db.exec_driver_sql("SELECT * FROM audit WHERE workspace=? ORDER BY id DESC LIMIT 25",
                                      (workspace,))
            return dict(items=[dict(row) for row in rows.mappings()])

    def fetch(sql, table, key):
        column = "draft" if table == "workflows" else "snapshot"
        raw = sql(f"SELECT {column} FROM {table} WHERE id=?", (key,)).scalar()
        if raw is None:
            raise HTTPException(404, "Объект не найден")
        return json.loads(raw)

    def get(table, key):
        with engine.connect() as db:
            return fetch(db.exec_driver_sql, table, key)

    @api.post("/dsl/parse")
    def parse(body: Source):
        result = dag.parse(body.source)
        if result["definition"]:
            for issue in dag.validate(result["definition"])["issues"]:
                if issue["code"] == "CYCLE":
                    lines = body.source.splitlines()
                    line = next((i for i in range(len(lines), 0, -1)
                                 if "->" in lines[i-1] and issue["nodeId"] in lines[i-1]), 1)
                    return dict(definition=None, issues=[dict(
                        code="DSL_CYCLE", message="Цикл в связях: " + issue["message"],
                        path="source", line=line, column=1, endLine=line, endColumn=len(lines[line-1])+1)])
        return result

    @api.post("/dsl/format")
    def format_dsl(body: Graph):
        check(body.definition)
        try:
            return dag.format(body.definition)
        except (KeyError, StopIteration, TypeError):
            raise HTTPException(422, "Проверьте условные связи")

    @api.post("/workflows", status_code=201)
    def create(body: Draft):
        check(body.definition)
        draft = dict(body.model_dump(), id=uid(), revision=1, latestVersionId=None)
        with write(engine) as sql:
            sql("INSERT INTO workflows VALUES (?,?,?)", (draft["id"], workspace, json.dumps(draft)))
        return draft

    @api.get("/workflows/{key}")
    def workflow(key: str):
        return get("workflows", key)

    @api.put("/workflows/{key}")
    def edit(key: str, body: Edit):
        check(body.definition)
        with write(engine) as sql:
            draft = fetch(sql, "workflows", key)
            if draft["revision"] != body.revision:
                raise HTTPException(409, "Черновик изменён")
            draft.update(body.model_dump(), revision=body.revision + 1)
            sql("UPDATE workflows SET draft=? WHERE id=?", (json.dumps(draft), key))
        return draft

    @api.post("/workflows/{key}/validate")
    def validate(key: str, body: Graph):
        workflow(key)
        check(body.definition)
        return dag.validate(body.definition)

    @api.post("/workflows/{key}/versions", status_code=201)
    def publish(key: str, body: Publish):
        with write(engine) as sql:
            draft = fetch(sql, "workflows", key)
            if draft["revision"] != body.revision:
                raise HTTPException(409, "Черновик изменён")
            if draft["sourceDirty"]:
                raise HTTPException(422, "Примените изменения DSL")
            graph = draft["definition"]
            check(graph)
            issues = dag.validate(graph)["issues"]
            if issues:
                return error(422, "Недопустимый граф", issues)
            number = sql("SELECT count(*)+1 FROM versions WHERE workflow=?", (key,)).scalar()
            data = dict(definition=graph, layout=draft["layout"])
            result = dict(versionId=uid(), number=number, digest=digest(data))
            data.update(number=number, digest=result["digest"])
            draft["latestVersionId"] = result["versionId"]
            sql("INSERT INTO versions VALUES (?,?,?,?)",
                (result["versionId"], key, number, json.dumps(data)))
            sql("UPDATE workflows SET draft=? WHERE id=?", (json.dumps(draft), key))
        return result

    @api.get("/versions/{key}")
    def version(key: str):
        return get("versions", key)

    @api.post("/runs", status_code=202)
    def start(body: Start, idempotency_key: str = Header(min_length=1)):
        if idempotency_key.startswith("github:"):
            raise HTTPException(422, "Reserved key")
        return enqueue(body, idempotency_key)

    def enqueue(body, idempotency_key, pr=None):
        data = body.model_dump()
        fingerprint = digest(data)
        with write(engine) as sql:
            if pr and "deliveryId" in pr:
                if sql("SELECT run FROM pull_requests WHERE installation=? AND delivery=?",
                       (github[0].installation_id, pr["deliveryId"])).first():
                    return None
            old = sql("SELECT id,body_hash FROM runs WHERE workspace=? AND request_key=?",
                      (workspace, idempotency_key)).first()
            if old:
                if old.body_hash != fingerprint:
                    raise HTTPException(409, "Ключ уже использован")
                return dict(runId=old.id, status="queued")
            graph = fetch(sql, "versions", body.versionId)["definition"]
            check(graph)
            if dag.validate(graph)["issues"]:
                raise HTTPException(422, "Недопустимый граф")
            nodes = [dict(nodeId=n["id"], status="pending", attempt=0, startedAt=None,
                          finishedAt=None, retryAt=None) for n in graph["nodes"]]
            run = dict(id=uid(), versionId=body.versionId, status="queued", revision=1,
                       usage=[], artifacts=[], nodes=nodes)
            sql("INSERT INTO runs VALUES (?,?,?,?,?,?,?,?)",
                (run["id"], workspace, body.versionId, idempotency_key, fingerprint,
                 json.dumps(data), "queued", json.dumps(run)))
            if pr:
                sql("INSERT INTO pull_requests VALUES (?,?,?,?)", (run["id"], github[0].installation_id,
                    pr.get("deliveryId"), json.dumps(pr)))
            save_run(sql, run)
        return dict(runId=run["id"], status="queued")

    def import_pr(pr):
        body = Start(versionId=github[3], input={}, tokenLimit=0)
        return enqueue(body, "github:" + uid(), pr)

    @app.post("/api/v1/hooks/github")
    async def hook(request: Request):
        if not github:
            raise HTTPException(503, "GitHub disabled")
        client, _, secret, _ = github
        raw = await request.body()
        status = client.webhook(raw, request.headers, secret,
                                lambda installation, pr: bool(import_pr(pr)))
        if status >= 400:
            raise HTTPException(status, "GitHub event rejected")
        return Response(status_code=status)

    @api.post("/pulls/{number}", status_code=202)
    def pull(number: int):
        if not github:
            raise HTTPException(503, "GitHub disabled")
        try:
            return import_pr(github[0].pull(number, github[1]))
        except (OSError, KeyError, ValueError):
            raise HTTPException(503, "GitHub unavailable")

    @api.get("/runs/{key}/report")
    def report(key: str):
        result = snapshot(key).get("result", {})
        if not github or not isinstance(result, dict) or "headSha" not in result:
            raise HTTPException(404, "Report unavailable")
        with engine.connect() as db:
            pr = db.exec_driver_sql("SELECT snapshot FROM pull_requests WHERE run=?", (key,)).scalar()
        if not pr or any(result.get(k) != json.loads(pr)[k] for k in ("headSha","baseSha","repoId","number")):
            raise HTTPException(404, "Report unavailable")
        try:
            return github[0].report(result, github[1])
        except (OSError, KeyError, ValueError):
            return dict(result, stale=None)

    @api.get("/runs/{key}")
    def snapshot(key: str):
        return get("runs", key)

    @api.post("/runs/{key}/cancel", status_code=202)
    def cancel(key: str, response: Response):
        with write(engine) as sql:
            run = fetch(sql, "runs", key)
            if run["status"] in ACTIVE:
                terminate(sql, run, "cancelled")
            else:
                response.status_code = 200
            return run

    @api.get("/runs/{key}/attempts")
    def attempts(key: str):
        snapshot(key)
        with engine.connect() as db:
            rows = db.exec_driver_sql("""SELECT id,node,number,state,started,finished,error
                                         FROM attempts WHERE run=? ORDER BY rowid""", (key,))
            return dict(items=[dict(executionId=r.id, nodeId=r.node, attempt=r.number,
                                    status=r.state, startedAt=r.started, finishedAt=r.finished,
                                    error=json.loads(r.error) if r.error else None) for r in rows])

    def page(query, args, cursor):
        with engine.connect() as db:
            rows = db.exec_driver_sql(query + " ORDER BY rowid DESC LIMIT 26",
                                      (*args, cursor)).all()
        return dict(items=[json.loads(row[1]) for row in rows[:25]],
                    nextCursor=str(rows[24][0]) if len(rows) > 25 else None)

    @api.get("/workflows")
    def workflows(cursor: int = 2**63 - 1):
        result = page("SELECT rowid,draft FROM workflows WHERE rowid<?", (), cursor)
        result["items"] = [{k: d[k] for k in ("id", "name", "revision", "latestVersionId")}
                           for d in result["items"]]
        return result

    @api.get("/runs")
    def history(workflowId: str | None = None, status: str | None = None,
                cursor: int = 2**63 - 1):
        return page("""SELECT rowid,snapshot FROM runs WHERE (? IS NULL OR version IN
                       (SELECT id FROM versions WHERE workflow=?))
                       AND (? IS NULL OR status=?) AND rowid<?""",
                    (workflowId, workflowId, status, status), cursor)

    app.include_router(api)
    if (web_dist / "index.html").is_file() and (web_dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=web_dist / "assets"))

        @app.get("/")
        @app.get("/app")
        @app.get("/app/")
        @app.get("/app/knowledge")
        @app.get("/app/connections")
        @app.get("/app/patches")
        @app.get("/app/settings")
        @app.get("/app/world")
        @app.get("/app/about")
        @app.get("/app/new")
        @app.get("/app/workflows")
        @app.get("/app/runs")
        @app.get("/app/runs/{run_id:uuid}")
        @app.get("/app/workflows/{workflow_id:uuid}")
        def editor():
            return FileResponse(web_dist / "index.html", headers={"Cache-Control": "no-cache"})

    return app
