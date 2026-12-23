import json
import logging
import os
import secrets
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event, Thread

from fastapi import APIRouter, FastAPI, Header, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException as HTTPError

import engine as dag
from . import examples
from .accounts import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    WORKSPACE_COOKIE,
    AccountError,
    AccountService,
)
from .db import ROOT, digest, initialize, row_column, save_run, uid, write
from .dispatcher import ACTIVE, loop, publish_loop, terminate
from .mailer import mailer_from_config
from .operations import (
    check_run_quota,
    get_quota,
    metrics_text,
    overview,
    purge_expired,
    purge_runs_before,
    set_quota,
)
from .ports import PortRegistry, routes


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


class Register(Body):
    email: str
    password: str
    name: str
    workspaceName: str | None = None


class Login(Body):
    email: str
    password: str


class Forgot(Body):
    email: str


class Reset(Body):
    token: str
    password: str


class PasswordChange(Body):
    currentPassword: str
    newPassword: str


class WorkspaceCreate(Body):
    name: str


class WorkspaceSelect(Body):
    workspaceId: str


class WorkspaceRename(Body):
    name: str


class MemberAdd(Body):
    email: str
    role: str


class RoleUpdate(Body):
    role: str


class QuotaUpdate(Body):
    runsPerDay: int | None = None
    concurrentRuns: int | None = None
    maxTokenBudget: int | None = None
    documentsBytes: int | None = None
    retentionDays: int | None = None


class Purge(Body):
    before: str | None = None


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
               web_dist=ROOT / "web" / "dist", models=None, github=None, snapshots=None, accounts=None,
               public=False, auth=None, mailer=None, quotas=None, config=None,
               metrics_token=None, maintenance=True, queue=None, database_url=None):
    """Create the local or public Nodrix application.

    ``models``, ``github`` and ``snapshots`` are trusted server-side bindings.
    ``public=True`` enables database accounts, per-request membership checks and
    cookie sessions with CSRF protection.  The historical ``accounts`` mapping
    remains supported for isolated token-level tests; it is not a user database.
    """
    path = Path(path or os.environ.get("NODRIX_DB") or Path(os.environ["LOCALAPPDATA"]) / "AIWorkflow" / "local.sqlite3")
    engine, workspace = initialize(url=database_url) if database_url else initialize(path)
    if public and accounts is not None:
        raise ValueError("Use either public accounts or trusted token accounts, not both")
    if config is not None:
        public = public or config.profile == "public"
        auth = auth or config.auth
        quotas = quotas if quotas is not None else config.quotas
        if metrics_token is None:
            metrics_token = getattr(config, "metrics_token", None)
    auth = auth or {}
    public_base_url = (auth.get("publicBaseUrl") or "").rstrip("/")
    if mailer is None:
        mailer = mailer_from_config(auth)
    service = AccountService(engine, auth, mailer) if public else None
    token = secrets.token_urlsafe()
    ports = PortRegistry(engine, workspace, models or {}, github, snapshots)
    queue = queue or {"kind": "local"}
    producer = None
    if queue.get("kind") == "celery":
        from .queueing import producer_from_config
        producer = producer_from_config(queue)

    def connection_info(space):
        if config is not None:
            from .config import connection_state
            info = connection_state(config, space)
            info["snapshots"] = sum(
                1 for snapshot in ports.snapshots.values()
                if snapshot.scope.workspace == space)
            if config.github:
                try:
                    with engine.connect() as db:
                        bound_workspace = db.exec_driver_sql(
                            """SELECT w.workspace FROM versions v JOIN workflows w ON w.id=v.workflow
                               WHERE v.id=?""", (github[3],)).scalar()
                    if bound_workspace != space:
                        info["github"] = dict(info["github"], available=False,
                                              reason="Версия PR ещё не опубликована в этом пространстве")
                except Exception:
                    info["github"] = dict(info["github"], available=False, reason="Привязка PR недоступна")
            return info
        return dict(items=[dict(provider=p, available=p == "demo" or p in (models or {}), mode=p)
                           for p in ("demo", "local", "openai")])

    @asynccontextmanager
    async def lifespan(app):
        stop = Event()
        maint_stop = Event()
        if producer is not None:
            thread = Thread(target=publish_loop,
                            args=(stop, engine, planner, ports, quotas, producer.publish))
        else:
            thread = Thread(target=loop, args=(stop, engine, planner, executor, ports, quotas))
        maint_thread = None
        app.state.dispatcher_thread = thread if worker else None

        def maintenance_loop():
            while True:
                try:
                    purge_expired(engine, quotas)
                except Exception:
                    logging.exception("Retention maintenance failed")
                if maint_stop.wait(300):
                    return

        if worker:
            thread.start()
            if maintenance:
                maint_thread = Thread(target=maintenance_loop, daemon=True)
                maint_thread.start()
        try:
            yield
        finally:
            stop.set()
            maint_stop.set()
            if worker:
                thread.join()
            if maint_thread is not None:
                maint_thread.join(timeout=2)
            engine.dispose()

    app = FastAPI(lifespan=lifespan, title="Nodrix", version="0.5.0")
    app.state.engine = engine
    app.state.config = config
    app.state.public = public
    app.state.queue = queue.get("kind", "local")

    def _public_page(route):
        return route in ("/", "/app", "/app/", "/welcome", "/welcome/", "/privacy", "/privacy/",
                         "/robots.txt", "/sitemap.xml", "/favicon.svg",
                         "/manifest.webmanifest") or route.startswith(
            ("/assets/", "/app/"))

    anonymous_auth = {
        "/api/v1/auth/register", "/api/v1/auth/login",
        "/api/v1/auth/forgot", "/api/v1/auth/reset",
    }
    open_api = {"/api/v1/health", "/api/v1/ready", "/api/v1/metrics", "/api/v1/hooks/github"}

    def _host_port(host):
        return host.rsplit(":", 1)[0] if host.count(":") == 1 else host

    @app.middleware("http")
    async def guard(request: Request, call_next):
        origin = request.headers.get("origin")
        host = request.headers.get("host", "")
        if public:
            trusted_hosts = auth.get("trustedHosts")
            if trusted_hosts is not None and _host_port(host) not in trusted_hosts:
                return error(401, "Недоверенный Host")
            if origin:
                allowed = auth.get("allowedOrigins")
                if allowed is not None:
                    if origin not in allowed:
                        return error(401, "Недоверенный Origin")
                else:
                    expected = {f"{request.url.scheme}://{host}"}
                    if public_base_url:
                        expected.add(public_base_url)
                    if origin not in expected:
                        return error(401, "Недоверенный Origin")
        else:
            if request.url.hostname not in ("127.0.0.1", "localhost") or (
                    origin and origin != f"http://{request.headers.get('host')}"):
                return error(401, "Только локальный доступ")

        route = request.url.path
        method = request.method
        request.state.role = None
        request.state.workspace_id = None
        request.state.actor = None
        request.state.user = None
        request.state.auth_session = None
        via_cookie = False
        anonymous = method in ("GET", "HEAD", "OPTIONS") and _public_page(route)
        auth_path = route.startswith("/api/v1/auth/")
        public_anonymous = public and route in anonymous_auth
        if route in open_api:
            anonymous = True

        if public:
            raw = request.cookies.get(SESSION_COOKIE)
            via_cookie = bool(raw)
            if not raw:
                authorization = request.headers.get("authorization", "")
                if authorization.startswith("Bearer ") and len(authorization) > 20:
                    raw = authorization[7:]
            ctx = service.resolve_session(raw) if (service and raw) else None
            if ctx:
                user, session = ctx["user"], ctx["session"]
                request.state.user = user
                request.state.auth_session = session
                request.state.actor = user["id"]
                # Membership is always resolved from the path for workspace APIs.
                membership = None
                path_ws = None
                prefix = "/api/v1/workspaces/"
                if route.startswith(prefix):
                    rest = route[len(prefix):]
                    path_ws = rest.split("/", 1)[0]
                if path_ws:
                    membership = service.membership(user["id"], path_ws)
                    if not membership:
                        return error(401, "Нет доступа к пространству")
                    request.state.workspace_id = path_ws
                    request.state.role = membership["role"]
                else:
                    owned = service.memberships(user["id"])
                    wanted = request.cookies.get(WORKSPACE_COOKIE)
                    chosen = next((m for m in owned if m["id"] == wanted), owned[0] if owned else None)
                    if chosen:
                        request.state.workspace_id = chosen["id"]
                        request.state.role = chosen["role"]
            elif not anonymous and not public_anonymous:
                return error(401, "Требуется вход")
            # Double-submit CSRF for cookie-authenticated mutations.
            if ctx and method not in ("GET", "HEAD", "OPTIONS") and via_cookie:
                if not (public_anonymous or route == "/api/v1/auth/register"):
                    csrf_ok = service.check_csrf(
                        request.state.auth_session, request.cookies.get(CSRF_COOKIE),
                        request.headers.get("x-csrf-token"))
                    if not csrf_ok:
                        return error(403, "Подтвердите действие: обновите страницу")
        elif accounts is not None:
            # Legacy trusted token map for isolated tests and private tooling.
            if not anonymous:
                authorization = request.headers.get("authorization", "")
                account = accounts.get(authorization[7:]) if authorization.startswith("Bearer ") and len(authorization) >= 39 else None
                if not account or account[0] != workspace or account[2] not in ("owner", "editor", "viewer"):
                    return error(401, "Нет доступа к пространству")
                path_ws = None
                prefix = "/api/v1/workspaces/"
                if route.startswith(prefix):
                    path_ws = route[len(prefix):].split("/", 1)[0]
                if path_ws and path_ws != account[0]:
                    return error(401, "Нет доступа к пространству")
                _, actor, role = account
                request.state.actor = actor
                request.state.role = role
                request.state.workspace_id = workspace
            else:
                request.state.actor = "local"
                request.state.role = "owner"
                request.state.workspace_id = workspace
        else:
            if not anonymous and route not in open_api and route != "/api/v1/session" and request.cookies.get("session") != token:
                return error(401, "Требуется сессия")
            path_ws = None
            prefix = "/api/v1/workspaces/"
            if route.startswith(prefix):
                path_ws = route[len(prefix):].split("/", 1)[0]
            if path_ws and path_ws != workspace:
                return error(404, "Пространство не найдено")
            request.state.actor = "local"
            request.state.role = "owner"
            request.state.workspace_id = workspace

        mutation = method not in ("GET", "HEAD", "OPTIONS")
        if mutation:
            length = request.headers.get("content-length", "0" if method == "DELETE" else "")
            if not length.isascii() or not length.isdecimal() or len(length) > 10:
                return error(411, "Требуется Content-Length")
            if int(length) > 4 * 1024**2:
                return error(413, "Запрос превышает 4 МиБ")
        role = request.state.role
        if (mutation and role == "viewer" and not route.startswith("/api/v1/auth/")):
            return error(403, "Только чтение")
        response = await call_next(request)
        if mutation and request.state.workspace_id and not auth_path:
            template = getattr(request.scope.get("route"), "path", "unknown")
            try:
                with write(engine) as sql:
                    sql("INSERT INTO audit(workspace,actor,method,route,status) VALUES (?,?,?,?,?)",
                        (request.state.workspace_id, request.state.actor or "local", method,
                         template, response.status_code))
            except Exception:
                logging.exception("Audit write failed")
        return response

    @app.exception_handler(HTTPError)
    async def http_error(request, exc):
        return error(exc.status_code, exc.detail)

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return error(422, "Проверьте параметры запроса")

    @app.exception_handler(NotImplementedError)
    async def unavailable(request, exc):
        return error(503, "Операция недоступна")

    # ---- session and health -------------------------------------------
    @app.get("/api/v1/session")
    def session(request: Request, response: Response):
        if request.state.role is None or not request.state.workspace_id:
            raise HTTPException(401, "Требуется вход")
        response.headers["Cache-Control"] = "no-store"
        if service is not None and request.state.user is not None:
            user = request.state.user
            return dict(
                workspaceId=request.state.workspace_id, role=request.state.role,
                user=user, workspaces=service.memberships(user["id"]), profile="public",
                workspaceName=service.workspace_name(request.state.workspace_id),
                csrfToken=request.cookies.get(CSRF_COOKIE) or None,
            )
        if accounts is None and not public:
            response.set_cookie("session", token, httponly=True, samesite="strict")
            with engine.connect() as db:
                row = db.exec_driver_sql(
                    "SELECT name FROM workspace_info WHERE workspace_id=?", (workspace,)).first()
            return dict(workspaceId=workspace, role=request.state.role,
                        profile="local", workspaceName=row.name if row else "Личное пространство")
        return dict(workspaceId=workspace, role=request.state.role, profile="tokens")

    @app.get("/api/v1/health")
    def health():
        return dict(status="ok")

    @app.get("/api/v1/ready")
    def ready(response: Response):
        try:
            with engine.connect() as db:
                db.exec_driver_sql("SELECT 1")
        except Exception:
            response.status_code = 503
            return dict(status="unready", database="error")
        if worker and getattr(app.state, "dispatcher_thread", None) is not None:
            if not app.state.dispatcher_thread.is_alive():
                response.status_code = 503
                return dict(status="unready", database="ok", dispatcher="stopped")
        return dict(status="ok", database="ok",
                    dispatcher=("celery-publisher" if producer is not None else "enabled") if worker else "disabled",
                    profile="public" if public else "local", queue=queue.get("kind", "local"))

    @app.get("/api/v1/metrics")
    def metrics(request: Request):
        if public:
            supplied = request.headers.get("x-metrics-token", "")
            if not supplied:
                authorization = request.headers.get("authorization", "")
                if authorization.startswith("Bearer "):
                    supplied = authorization[7:]
            expected = metrics_token or os.environ.get("NODRIX_METRICS_TOKEN", "")
            if not expected or not secrets.compare_digest(supplied, expected):
                raise HTTPException(401, "Метрики защищены")
        return PlainTextResponse(metrics_text(engine), media_type="text/plain; version=0.0.4")

    # ---- public authentication ----------------------------------------
    def require_public():
        if service is None:
            raise HTTPException(404, "Публичный профиль не включён")

    def ip_of(request):
        return request.client.host if request.client else ""

    def secure_cookies(request):
        configured = auth.get("cookieSecure")
        if configured is not None:
            return bool(configured)
        # Behind a TLS-terminating proxy Uvicorn must be started with
        # --proxy-headers so that request.url.scheme is https. Operators can
        # also force Secure cookies explicitly with auth.cookieSecure=true.
        return request.url.scheme == "https"

    def set_session(response, request, sess, workspace_id):
        max_age = service.session_days * 86400
        secure = secure_cookies(request)
        response.set_cookie(SESSION_COOKIE, sess["token"], max_age=max_age, httponly=True,
                            samesite="strict", secure=secure, path="/")
        response.set_cookie(CSRF_COOKIE, sess["csrf"], max_age=max_age, httponly=False,
                            samesite="strict", secure=secure, path="/")
        if workspace_id:
            response.set_cookie(WORKSPACE_COOKIE, workspace_id, max_age=max_age,
                                httponly=True, samesite="strict", secure=secure, path="/")

    def clear_cookies(response):
        for cookie in (SESSION_COOKIE, CSRF_COOKIE):
            response.delete_cookie(cookie, path="/")

    def auth_payload(user, workspace_id, role=("owner")):
        roles = service.memberships(user["id"])
        effective = next((m["role"] for m in roles if m["id"] == workspace_id), None)
        return dict(workspaceId=workspace_id, role=effective, user=user,
                    workspaces=roles, profile="public",
                    workspaceName=service.workspace_name(workspace_id))

    @app.post("/api/v1/auth/register", status_code=201)
    def register(body: Register, request: Request, response: Response):
        require_public()
        user, space = service.register(body.email, body.password, body.name, body.workspaceName,
                                       ip=ip_of(request), user_agent=request.headers.get("user-agent", ""))
        sess = service.create_session(user["id"], ip=ip_of(request),
                                      user_agent=request.headers.get("user-agent", ""))
        set_session(response, request, sess, space)
        return auth_payload(user, space)

    @app.post("/api/v1/auth/login")
    def login(body: Login, request: Request, response: Response):
        require_public()
        user = service.authenticate(body.email, body.password, ip=ip_of(request))
        owned = service.memberships(user["id"])
        wanted = request.cookies.get(WORKSPACE_COOKIE)
        space = next((m["id"] for m in owned if m["id"] == wanted), owned[0]["id"] if owned else None)
        if not space:
            raise HTTPException(403, "У пользователя нет доступных пространств")
        sess = service.create_session(user["id"], ip=ip_of(request),
                                      user_agent=request.headers.get("user-agent", ""))
        set_session(response, request, sess, space)
        return auth_payload(user, space)

    @app.post("/api/v1/auth/logout", status_code=204)
    def logout(request: Request, response: Response):
        require_public()
        if request.state.auth_session is None:
            raise HTTPException(401, "Требуется вход")
        service.revoke_session(request.state.auth_session["id"])
        response = Response(status_code=204)
        clear_cookies(response)
        return response

    @app.post("/api/v1/auth/logout-all", status_code=204)
    def logout_all(request: Request, response: Response):
        require_public()
        if request.state.user is None:
            raise HTTPException(401, "Требуется вход")
        service.revoke_all(request.state.user["id"])
        response = Response(status_code=204)
        clear_cookies(response)
        return response

    @app.get("/api/v1/auth/sessions")
    def sessions(request: Request):
        require_public()
        if request.state.user is None:
            raise HTTPException(401, "Требуется вход")
        current = request.state.auth_session["id"] if request.state.auth_session else None
        items = service.list_sessions(request.state.user["id"])
        for item in items:
            item["current"] = item["id"] == current
        return dict(items=items)

    @app.delete("/api/v1/auth/sessions/{key}", status_code=204)
    def revoke_session(key: str, request: Request, response: Response):
        require_public()
        if request.state.user is None:
            raise HTTPException(401, "Требуется вход")
        service.revoke_other_session(request.state.user["id"], key)
        if request.state.auth_session and request.state.auth_session["id"] == key:
            response = Response(status_code=204)
            clear_cookies(response)
            return response
        return Response(status_code=204)

    @app.post("/api/v1/auth/password", status_code=204)
    def change_password(body: PasswordChange, request: Request):
        require_public()
        if request.state.user is None:
            raise HTTPException(401, "Требуется вход")
        keep = request.state.auth_session["id"] if request.state.auth_session else None
        service.change_password(request.state.user["id"], body.currentPassword, body.newPassword,
                                keep_session=keep, ip=ip_of(request))
        return Response(status_code=204)

    @app.post("/api/v1/auth/forgot", status_code=202)
    def forgot(body: Forgot, request: Request):
        require_public()
        base = public_base_url or str(request.base_url).rstrip("/")
        return service.request_reset(body.email, ip=ip_of(request), base_url=base)

    @app.post("/api/v1/auth/reset", status_code=200)
    def reset(body: Reset, request: Request, response: Response):
        require_public()
        service.reset_password(body.token, body.password, ip=ip_of(request))
        response = JSONResponse({"status": "ok"})
        clear_cookies(response)
        return response

    @app.get("/api/v1/auth/workspaces")
    def auth_workspaces(request: Request):
        require_public()
        if request.state.user is None:
            raise HTTPException(401, "Требуется вход")
        return dict(items=service.memberships(request.state.user["id"]))

    @app.post("/api/v1/auth/workspaces", status_code=201)
    def auth_create_workspace(body: WorkspaceCreate, request: Request, response: Response):
        require_public()
        if request.state.user is None:
            raise HTTPException(401, "Требуется вход")
        created = service.create_workspace(request.state.user["id"], body.name)
        max_age = service.session_days * 86400
        response.set_cookie(WORKSPACE_COOKIE, created["id"], max_age=max_age, httponly=True,
                            samesite="strict", secure=secure_cookies(request), path="/")
        return created

    @app.post("/api/v1/auth/workspace", status_code=204)
    def auth_select_workspace(body: WorkspaceSelect, request: Request, response: Response):
        require_public()
        if request.state.user is None:
            raise HTTPException(401, "Требуется вход")
        member = service.membership(request.state.user["id"], body.workspaceId)
        if not member:
            raise HTTPException(404, "Пространство не найдено")
        max_age = service.session_days * 86400
        response = Response(status_code=204)
        response.set_cookie(WORKSPACE_COOKIE, body.workspaceId, max_age=max_age, httponly=True,
                            samesite="strict", secure=secure_cookies(request), path="/")
        return response

    # ---- workspace API -------------------------------------------------
    api = APIRouter(prefix="/api/v1/workspaces/{workspace_id}")

    @api.get("/audit")
    def audit(request: Request, workspace_id: str):
        if request.state.role != "owner":
            raise HTTPException(403, "Только владелец")
        with engine.connect() as db:
            rows = db.exec_driver_sql("SELECT * FROM audit WHERE workspace=? ORDER BY id DESC LIMIT 25",
                                      (workspace_id,))
            return dict(items=[dict(row) for row in rows.mappings()])

    def fetch(sql, table, key, workspace_id):
        if table == "workflows":
            raw = sql("SELECT draft FROM workflows WHERE id=? AND workspace=?", (key, workspace_id)).scalar()
        elif table == "versions":
            raw = sql("""SELECT v.snapshot FROM versions v JOIN workflows w ON w.id=v.workflow
                         WHERE v.id=? AND w.workspace=?""", (key, workspace_id)).scalar()
        elif table == "runs":
            raw = sql("SELECT snapshot FROM runs WHERE id=? AND workspace=?", (key, workspace_id)).scalar()
        else:
            raise ValueError
        if raw is None:
            raise HTTPException(404, "Объект не найден")
        return json.loads(raw)

    def get(table, key, workspace_id):
        with engine.connect() as db:
            return fetch(db.exec_driver_sql, table, key, workspace_id)

    @api.post("/dsl/parse")
    def parse(body: Source, workspace_id: str):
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
    def format_dsl(body: Graph, workspace_id: str):
        check(body.definition)
        try:
            return dag.format(body.definition)
        except (KeyError, StopIteration, TypeError):
            raise HTTPException(422, "Проверьте условные связи")

    @api.post("/workflows", status_code=201)
    def create(body: Draft, workspace_id: str):
        check(body.definition)
        draft = dict(body.model_dump(), id=uid(), revision=1, latestVersionId=None)
        with write(engine) as sql:
            sql("INSERT INTO workflows(id,workspace,draft) VALUES (?,?,?)",
                (draft["id"], workspace_id, json.dumps(draft)))
        return draft

    @api.get("/workflows/{key}")
    def workflow(key: str, workspace_id: str):
        return get("workflows", key, workspace_id)

    @api.put("/workflows/{key}")
    def edit(key: str, body: Edit, workspace_id: str):
        check(body.definition)
        with write(engine) as sql:
            draft = fetch(sql, "workflows", key, workspace_id)
            if draft["revision"] != body.revision:
                raise HTTPException(409, "Черновик изменён")
            draft.update(body.model_dump(), revision=body.revision + 1)
            sql("UPDATE workflows SET draft=? WHERE id=? AND workspace=?",
                (json.dumps(draft), key, workspace_id))
        return draft

    @api.post("/workflows/{key}/validate")
    def validate(key: str, body: Graph, workspace_id: str):
        get("workflows", key, workspace_id)
        check(body.definition)
        return dag.validate(body.definition)

    @api.post("/workflows/{key}/versions", status_code=201)
    def publish(key: str, body: Publish, workspace_id: str):
        with write(engine) as sql:
            draft = fetch(sql, "workflows", key, workspace_id)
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
            sql("INSERT INTO versions(id,workflow,number,snapshot) VALUES (?,?,?,?)",
                (result["versionId"], key, number, json.dumps(data)))
            sql("UPDATE workflows SET draft=? WHERE id=?", (json.dumps(draft), key))
        return result

    @api.get("/versions/{key}")
    def version(key: str, workspace_id: str):
        return get("versions", key, workspace_id)

    @api.post("/runs", status_code=202)
    def start(body: Start, workspace_id: str, idempotency_key: str = Header(min_length=1)):
        if idempotency_key.startswith("github:"):
            raise HTTPException(422, "Reserved key")
        return enqueue(workspace_id, body, idempotency_key)

    def enqueue(workspace_id, body, idempotency_key, pr=None):
        data = body.model_dump()
        fingerprint = digest(data)
        with write(engine) as sql:
            if pr and "deliveryId" in pr:
                if sql("SELECT run FROM pull_requests WHERE installation=? AND delivery=?",
                       (github[0].installation_id, pr["deliveryId"])).first():
                    return None
            old = sql("SELECT id,body_hash FROM runs WHERE workspace=? AND request_key=?",
                      (workspace_id, idempotency_key)).first()
            if old:
                if old.body_hash != fingerprint:
                    raise HTTPException(409, "Ключ уже использован")
                return dict(runId=old.id, status="queued")
            check_run_quota(engine, workspace_id, body.tokenLimit, quotas)
            graph = fetch(sql, "versions", body.versionId, workspace_id)["definition"]
            check(graph)
            if dag.validate(graph)["issues"]:
                raise HTTPException(422, "Недопустимый граф")
            nodes = [dict(nodeId=n["id"], status="pending", attempt=0, startedAt=None,
                          finishedAt=None, retryAt=None) for n in graph["nodes"]]
            run = dict(id=uid(), versionId=body.versionId, status="queued", revision=1,
                       usage=[], artifacts=[], nodes=nodes)
            sql("INSERT INTO runs(id,workspace,version,request_key,body_hash,body,status,snapshot) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (run["id"], workspace_id, body.versionId, idempotency_key, fingerprint,
                 json.dumps(data), "queued", json.dumps(run)))
            if pr:
                sql("INSERT INTO pull_requests(run,installation,delivery,snapshot) VALUES (?,?,?,?)",
                    (run["id"], github[0].installation_id, pr.get("deliveryId"), json.dumps(pr)))
            save_run(sql, run)
        return dict(runId=run["id"], status="queued")

    def configured_github_workspace():
        if not github:
            return None
        with engine.connect() as db:
            return db.exec_driver_sql(
                """SELECT w.workspace FROM versions v JOIN workflows w ON w.id=v.workflow
                   WHERE v.id=?""", (github[3],)).scalar()

    def import_pr(workspace_id, pr):
        limit = github[4] if len(github) > 4 else 0
        body = Start(versionId=github[3], input={}, tokenLimit=limit)
        return enqueue(workspace_id, body, "github:" + uid(), pr)

    @api.post("/pulls/{number}", status_code=202)
    def pull(number: int, workspace_id: str):
        if not github:
            raise HTTPException(503, "GitHub disabled")
        if configured_github_workspace() != workspace_id:
            raise HTTPException(503, "GitHub недоступен для этого пространства")
        try:
            return import_pr(workspace_id, github[0].pull(number, github[1]))
        except (OSError, KeyError, ValueError, PermissionError):
            raise HTTPException(503, "GitHub unavailable")

    @app.post("/api/v1/hooks/github")
    async def hook(request: Request):
        if not github:
            raise HTTPException(503, "GitHub disabled")
        space = configured_github_workspace()
        if not space:
            raise HTTPException(503, "GitHub binding has no workflow")
        client, _, secret = github[0], github[1], github[2]
        raw = await request.body()
        status = client.webhook(raw, request.headers, secret,
                                lambda installation, pr: bool(import_pr(space, pr)))
        if status >= 400:
            raise HTTPException(status, "GitHub event rejected")
        return Response(status_code=status)

    @api.get("/runs/{key}/report")
    def report(key: str, workspace_id: str):
        result = snapshot(key, workspace_id).get("result", {})
        if not github or not isinstance(result, dict) or "headSha" not in result:
            raise HTTPException(404, "Report unavailable")
        with engine.connect() as db:
            raw = db.exec_driver_sql(
                """SELECT p.snapshot FROM pull_requests p JOIN runs r ON r.id=p.run
                   WHERE p.run=? AND r.workspace=?""", (key, workspace_id)).scalar()
        if not raw:
            raise HTTPException(404, "Report unavailable")
        pr = json.loads(raw)
        if any(result.get(k) != pr.get(k) for k in ("headSha", "baseSha", "repoId", "number")):
            raise HTTPException(404, "Report unavailable")
        try:
            return github[0].report(result, github[1])
        except (OSError, KeyError, ValueError, PermissionError):
            return dict(result, stale=None)

    @api.get("/runs/{key}")
    def snapshot(key: str, workspace_id: str):
        return get("runs", key, workspace_id)

    @api.post("/runs/{key}/cancel", status_code=202)
    def cancel(key: str, workspace_id: str, response: Response):
        with write(engine) as sql:
            run = fetch(sql, "runs", key, workspace_id)
            if run["status"] in ACTIVE:
                terminate(sql, run, "cancelled")
            else:
                response.status_code = 200
            return run

    @api.get("/runs/{key}/attempts")
    def attempts(key: str, workspace_id: str):
        snapshot(key, workspace_id)
        order = row_column(engine)
        with engine.connect() as db:
            rows = db.exec_driver_sql(f"""SELECT id,node,number,state,started,finished,error
                                         FROM attempts WHERE run=? ORDER BY {order}""", (key,))
            return dict(items=[dict(executionId=r.id, nodeId=r.node, attempt=r.number,
                                    status=r.state, startedAt=r.started, finishedAt=r.finished,
                                    error=json.loads(r.error) if r.error else None) for r in rows])

    def page(query, args, cursor):
        order = row_column(engine)
        with engine.connect() as db:
            rows = db.exec_driver_sql(query + f" ORDER BY {order} DESC LIMIT 26",
                                      (*args, cursor)).all()
        return dict(items=[json.loads(row[1]) for row in rows[:25]],
                    nextCursor=str(rows[24][0]) if len(rows) > 25 else None)

    @api.get("/workflows")
    def workflows(workspace_id: str, cursor: int = 2**63 - 1):
        order = row_column(engine)
        result = page(f"SELECT {order},draft FROM workflows WHERE workspace=? AND {order}<?",
                      (workspace_id,), cursor)
        result["items"] = [{k: d[k] for k in ("id", "name", "revision", "latestVersionId")}
                           for d in result["items"]]
        return result

    @api.get("/runs")
    def history(workspace_id: str, workflowId: str | None = None, status: str | None = None,
                cursor: int = 2**63 - 1):
        order = row_column(engine)
        conditions = ["workspace=?"]
        parameters = [workspace_id]
        if workflowId is not None:
            conditions.append("version IN (SELECT id FROM versions WHERE workflow=?)")
            parameters.append(workflowId)
        if status is not None:
            conditions.append("status=?")
            parameters.append(status)
        conditions.append(f"{order}<?")
        return page(f"SELECT {order},snapshot FROM runs WHERE " + " AND ".join(conditions),
                    tuple(parameters), cursor)

    # ---- workspace settings, members, quota, retention ----------------
    def require_owner(request):
        if request.state.role != "owner":
            raise HTTPException(403, "Только владелец")

    @api.get("/workspace")
    def workspace_info(request: Request, workspace_id: str):
        with engine.connect() as db:
            row = db.exec_driver_sql(
                "SELECT name,created_at FROM workspace_info WHERE workspace_id=?", (workspace_id,)).first()
        return dict(id=workspace_id, name=row.name if row else "Пространство",
                    createdAt=row.created_at if row else None, role=request.state.role,
                    profile="public" if public else "local")

    @api.patch("/workspace")
    def workspace_rename(body: WorkspaceRename, request: Request, workspace_id: str):
        require_owner(request)
        if service is not None:
            return service.rename_workspace(workspace_id, body.name)
        from .accounts import validate_name
        name = validate_name(body.name, "Название пространства", 1, 120)
        with write(engine) as sql:
            sql("UPDATE workspace_info SET name=? WHERE workspace_id=?", (name, workspace_id))
        return dict(id=workspace_id, name=name)

    @api.get("/workspace/members")
    def members(request: Request, workspace_id: str):
        if service is None:
            return dict(items=[])
        return dict(items=service.members(workspace_id))

    @api.post("/workspace/members", status_code=201)
    def add_member(body: MemberAdd, request: Request, workspace_id: str):
        require_owner(request)
        if service is None:
            raise HTTPException(403, "Доступно в публичном профиле")
        return service.add_member(workspace_id, body.email, body.role)

    @api.patch("/workspace/members/{user_id}")
    def edit_member(user_id: str, body: RoleUpdate, request: Request, workspace_id: str):
        require_owner(request)
        if service is None:
            raise HTTPException(403, "Доступно в публичном профиле")
        return service.set_role(workspace_id, user_id, body.role)

    @api.delete("/workspace/members/{user_id}", status_code=204)
    def remove_member(user_id: str, request: Request, workspace_id: str):
        require_owner(request)
        if service is None:
            raise HTTPException(403, "Доступно в публичном профиле")
        service.remove_member(workspace_id, user_id)
        return Response(status_code=204)

    @api.get("/workspace/overview")
    def workspace_overview(request: Request, workspace_id: str):
        result = overview(engine, workspace_id, quotas)
        with engine.connect() as db:
            row = db.exec_driver_sql(
                "SELECT name FROM workspace_info WHERE workspace_id=?", (workspace_id,)).first()
        result.update(name=row.name if row else "Пространство", role=request.state.role,
                      profile="public" if public else "local")
        return result

    @api.patch("/workspace/quotas")
    def workspace_quotas(body: QuotaUpdate, request: Request, workspace_id: str):
        require_owner(request)
        changes = body.model_dump(exclude_unset=True)
        return set_quota(engine, workspace_id, changes, quotas)

    @api.post("/workspace/retention/purge")
    def purge(body: Purge, request: Request, workspace_id: str):
        require_owner(request)
        if body.before:
            try:
                cutoff = datetime.fromisoformat(body.before)
                if cutoff.tzinfo is None:
                    cutoff = cutoff.replace(tzinfo=UTC)
            except (ValueError, TypeError):
                raise HTTPException(422, "Нужна дата ISO 8601")
        else:
            quota = get_quota(engine, workspace_id, quotas)
            if not quota.get("retentionDays"):
                raise HTTPException(422, "Срок хранения не задан")
            cutoff = datetime.now(UTC) - timedelta(days=quota["retentionDays"])
        return purge_runs_before(engine, workspace_id, cutoff)

    @api.get("/workspace/security-audit")
    def security_audit(request: Request, workspace_id: str):
        require_owner(request)
        if service is None:
            return dict(items=[])
        return dict(items=service.audit(workspace_id=workspace_id, limit=50))

    routes(api, ports, quotas, connection_info)
    app.include_router(api)

    if (web_dist / "index.html").is_file() and (web_dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=web_dist / "assets"))

        def public_origin(request: Request):
            configured = public_base_url or os.environ.get("NODRIX_PUBLIC_URL", "")
            return (configured or str(request.base_url)).rstrip("/")

        @app.get("/robots.txt")
        def robots(request: Request):
            origin = public_origin(request)
            body = (
                "User-agent: *\n"
                "Allow: /welcome\n"
                "Allow: /privacy\n"
                "Allow: /assets/\n"
                "Disallow: /app/\n"
                "Disallow: /api/\n"
                "Disallow: /\n"
                f"Sitemap: {origin}/sitemap.xml\n"
            )
            return PlainTextResponse(body, media_type="text/plain; charset=utf-8")

        @app.get("/sitemap.xml")
        def sitemap(request: Request):
            origin = public_origin(request)
            body = (
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                f"  <url><loc>{origin}/welcome</loc><changefreq>weekly</changefreq></url>\n"
                f"  <url><loc>{origin}/privacy</loc><changefreq>monthly</changefreq></url>\n"
                "</urlset>\n"
            )
            return Response(body, media_type="application/xml")

        @app.get("/")
        def editor():
            return FileResponse(web_dist / "index.html", headers={"Cache-Control": "no-cache"})

        @app.get("/app")
        @app.get("/app/")
        @app.get("/app/{path:path}")
        def editor_app(path: str = ""):
            return FileResponse(web_dist / "index.html", headers={"Cache-Control": "no-cache"})

        @app.get("/welcome")
        @app.get("/welcome/")
        def welcome():
            return FileResponse(web_dist / "index.html", headers={"Cache-Control": "public, max-age=60"})

        @app.get("/privacy")
        @app.get("/privacy/")
        def privacy():
            return FileResponse(web_dist / "index.html", headers={"Cache-Control": "public, max-age=60"})

        @app.get("/favicon.svg")
        def favicon():
            target = web_dist / "favicon.svg"
            if not target.is_file():
                raise HTTPException(404, "Файл не найден")
            return FileResponse(target, media_type="image/svg+xml",
                                headers={"Cache-Control": "public, max-age=3600"})

        @app.get("/manifest.webmanifest")
        def manifest():
            target = web_dist / "manifest.webmanifest"
            if not target.is_file():
                raise HTTPException(404, "Файл не найден")
            return FileResponse(target,
                                media_type="application/manifest+json",
                                headers={"Cache-Control": "public, max-age=3600"})

    return app


def create_app_from_config(config_path=None, env=None):
    """Uvicorn factory: load ``NODRIX_CONFIG`` and construct the app.

    The database is initialised once to resolve snapshots pinned to the current
    workspace, then the validated configuration is applied.
    """
    from .config import load_config

    selected = config_path or os.environ.get("NODRIX_CONFIG")
    if not selected:
        raise RuntimeError("Укажите NODRIX_CONFIG или передайте путь к конфигурации")
    environment = dict(os.environ if env is None else env)
    initial = load_config(selected, environment)
    from .db import initialize

    path = initial.database or Path(environment["LOCALAPPDATA"]) / "AIWorkflow" / "local.sqlite3"
    if initial.database_url:
        temp_engine, workspace = initialize(url=initial.database_url)
    else:
        temp_engine, workspace = initialize(path)
    temp_engine.dispose()
    # Re-read with the real workspace id; this only repeats validation and reads
    # secret references again from the provided environment, never prints them.
    settings = load_config(selected, environment, workspace_id=workspace)
    return create_app(path, planner=examples.plan, executor=examples.execute, database_url=settings.database_url,
                      worker=settings.worker, web_dist=settings.web_dist,
                      models=settings.models, github=settings.github,
                      snapshots=settings.snapshots, public=settings.profile == "public",
                      auth=settings.auth, quotas=settings.quotas, config=settings,
                      queue=settings.queue)
