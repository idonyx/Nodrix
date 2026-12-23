"""Trusted server configuration for Nodrix.

Configuration files never contain live secrets.  Secret values are referenced by
environment variable name (``*Env`` fields) and resolved only inside the server
process.  The client only ever receives availability flags from ``/connections``.
"""

from __future__ import annotations

import base64
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from intelligence import Model
from runner.controller import Scope, Snapshot

from .db import ROOT

DEFAULT_MODEL_LIMIT = 512
MAX_MODEL_LIMIT = 32768


class ConfigurationError(ValueError):
    """A trusted configuration file is missing, malformed or unsafe."""


def _mapping(value, name):
    if not isinstance(value, dict):
        raise ConfigurationError(f"{name}: ожидается объект")
    return value


def _known(value, name, allowed):
    extra = set(value) - set(allowed)
    if extra:
        raise ConfigurationError(f"{name}: неизвестные поля {', '.join(sorted(extra))}")


def _required(value, name, kind):
    if kind is str:
        if not isinstance(value, str) or not value.strip():
            raise ConfigurationError(f"{name}: нужна непустая строка")
    elif type(value) is not kind:
        raise ConfigurationError(f"{name}: неверный тип")
    return value


def _integer(value, name, minimum=0, maximum=2**63 - 1):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ConfigurationError(f"{name}: целое от {minimum} до {maximum}")
    return value


def _path(value, base, name):
    _required(value, name, str)
    path = Path(value)
    if not path.is_absolute():
        path = base / path
    return path.resolve()


def _env(env, name, *, required=False, secret=True):
    if not name:
        if required:
            raise ConfigurationError("Не указано имя переменной окружения")
        return ""
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise ConfigurationError("Имя переменной окружения должно быть ASCII-идентификатором")
    value = env.get(name, "")
    if value == "" and required:
        raise ConfigurationError(f"Переменная окружения {name} не задана")
    return value


def _endpoint(value, name):
    _required(value, name, str)
    try:
        url = urlsplit(value)
        port = url.port
    except ValueError as exc:
        raise ConfigurationError(f"{name}: неверный адрес") from exc
    if (url.scheme not in ("http", "https") or not url.hostname or url.username is not None
            or url.password is not None or url.query or url.fragment or port == 0):
        raise ConfigurationError(f"{name}: нужен чистый HTTP(S) URL без учётных данных, query и fragment")
    return url


def _model(name, raw, env):
    raw = _mapping(raw, f"models.{name}")
    _known(raw, f"models.{name}", {
        "endpoint", "model", "maxTokens", "inputBound", "toolsBound",
        "allowExternal", "apiKeyEnv",
    })
    url = _endpoint(raw.get("endpoint"), f"models.{name}.endpoint")
    if name == "local":
        if url.hostname not in ("127.0.0.1", "::1"):
            raise ConfigurationError("models.local.endpoint должен указывать на 127.0.0.1 или ::1")
        if raw.get("allowExternal") is True:
            raise ConfigurationError("Локальная модель не может иметь allowExternal=true")
    elif name == "openai":
        if raw.get("allowExternal") is not True:
            raise ConfigurationError("models.openai требует явного allowExternal=true")
        if url.scheme != "https":
            raise ConfigurationError("Внешняя модель требует HTTPS")
    else:
        raise ConfigurationError("Поддерживаются модели local и openai")
    model = _required(raw.get("model"), f"models.{name}.model", str)
    max_tokens = _integer(raw.get("maxTokens", DEFAULT_MODEL_LIMIT),
                          f"models.{name}.maxTokens", 1, MAX_MODEL_LIMIT)
    input_bound = _integer(raw.get("inputBound"), f"models.{name}.inputBound", 1, 10_000_000)
    tools_bound = _integer(raw.get("toolsBound", input_bound),
                           f"models.{name}.toolsBound", 1, 10_000_000)
    if tools_bound < input_bound:
        raise ConfigurationError("models.%s.toolsBound не может быть меньше inputBound" % name)
    key_env = raw.get("apiKeyEnv", "")
    if key_env != "":
        _required(key_env, f"models.{name}.apiKeyEnv", str)
    key = _env(env, key_env, required=name == "openai" and bool(key_env))
    return Model(
        endpoint=url.geturl(), model=model, max_tokens=max_tokens,
        input_bound=lambda _messages, b=input_bound: b,
        tools_bound=lambda _messages, _tools, b=tools_bound: b,
        api_key=key, allow_external=(name == "openai"),
    )


def _github(raw, env):
    raw = _mapping(raw, "github")
    _known(raw, "github", {
        "installationId", "repoId", "fullName", "versionId",
        "tokenEnv", "webhookSecretEnv", "tokenLimit",
    })
    from connectors.github import GitHub

    try:
        client = GitHub(
            _integer(raw.get("installationId"), "github.installationId", 1),
            _integer(raw.get("repoId"), "github.repoId", 1),
            _required(raw.get("fullName"), "github.fullName", str),
        )
        version = _required(raw.get("versionId"), "github.versionId", str)
        if str(UUID(version)) != version:
            raise ConfigurationError("github.versionId должен быть UUID")
    except ValueError as exc:
        if isinstance(exc, ConfigurationError):
            raise
        raise ConfigurationError("github: проверьте installationId, repoId, fullName и versionId") from exc
    token = _env(env, raw.get("tokenEnv", ""), required=False)
    secret = _env(env, raw.get("webhookSecretEnv", ""), required=True).encode("utf-8")
    if len(secret) < 16:
        raise ConfigurationError("webhookSecretEnv: секрет должен быть не короче 16 байт")
    token_limit = _integer(raw.get("tokenLimit", 0), "github.tokenLimit", 0, 8000)
    # The optional fifth element is the explicit server-side analysis budget
    # for webhook/manual PR runs (0 keeps static-only analysis).
    return [client, token, secret, version, token_limit]


def _snapshot_file(item, name, base):
    """Return bytes for a text inline object, base64 object or listed directory file."""
    if isinstance(item, str):
        return item.encode("utf-8")
    item = _mapping(item, name)
    if set(item) == {"base64"}:
        try:
            value = base64.b64decode(_required(item["base64"], name + ".base64", str), validate=True)
        except (ValueError, TypeError) as exc:
            raise ConfigurationError(f"{name}.base64: неверный base64") from exc
        return value
    raise ConfigurationError(f"{name}: ожидается строка либо {{base64}}")


def _snapshots(raw, base, env, workspace_id):
    if raw is None:
        return {}
    if not isinstance(raw, list):
        raise ConfigurationError("snapshots: ожидается массив")
    result = {}
    for index, entry in enumerate(raw):
        name = f"snapshots[{index}]"
        entry = _mapping(entry, name)
        _known(entry, name, {
            "versionId", "snapshotId", "revision", "workflowId", "userId",
            "workspaceId", "files", "root", "tests",
        })
        version = _required(entry.get("versionId"), name + ".versionId", str)
        snapshot_id = _required(entry.get("snapshotId"), name + ".snapshotId", str)
        revision = _required(entry.get("revision"), name + ".revision", str)
        workflow = _required(entry.get("workflowId"), name + ".workflowId", str)
        user = _required(entry.get("userId"), name + ".userId", str)
        try:
            for value, label in ((version, "versionId"), (snapshot_id, "snapshotId"),
                                 (workflow, "workflowId"), (user, "userId")):
                if str(UUID(value)) != value:
                    raise ConfigurationError(f"{name}.{label}: нужен UUID")
        except ValueError as exc:
            if isinstance(exc, ConfigurationError):
                raise
            raise ConfigurationError(f"{name}: идентификаторы должны быть UUID") from exc
        if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", revision):
            raise ConfigurationError(f"{name}.revision: нужен SHA-1 или SHA-256 в нижнем регистре")
        workspace_value = entry.get("workspaceId", "current")
        if workspace_value == "current":
            # "current" is resolved after the database has been initialised.
            # The interim placeholder is never used to authorize a snapshot.
            workspace = workspace_id or "__current__"
        else:
            _required(workspace_value, name + ".workspaceId", str)
            try:
                if str(UUID(workspace_value)) != workspace_value:
                    raise ValueError
            except ValueError:
                raise ConfigurationError(f"{name}.workspaceId: нужен UUID или current") from None
            workspace = workspace_value

        files = entry.get("files")
        root = entry.get("root")
        if root is not None:
            root_path = _path(root, base, name + ".root")
            if not isinstance(files, list) or not files:
                raise ConfigurationError(f"{name}.files: при указании root нужен список путей")
            loaded = {}
            for file_name in files:
                _required(file_name, name + ".files", str)
                path = (root_path / file_name).resolve()
                if root_path != path and root_path not in path.parents:
                    raise ConfigurationError(f"{name}: путь выходит за root")
                if not path.is_file() or path.stat().st_size > (1 << 20):
                    raise ConfigurationError(f"{name}: файл не найден или превышает 1 МиБ")
                loaded[file_name] = path.read_bytes()
            files = loaded
        else:
            if not isinstance(files, dict):
                raise ConfigurationError(f"{name}.files: ожидается объект или root+files")
            files = {key: _snapshot_file(value, name + ".files." + key, base)
                     for key, value in files.items()}
        tests = entry.get("tests")
        if not isinstance(tests, list) or not tests or not all(isinstance(x, str) for x in tests):
            raise ConfigurationError(f"{name}.tests: нужен непустой список путей тестов")
        if version in result:
            raise ConfigurationError(f"{name}.versionId уже привязан к другому снимку")
        try:
            snapshot = Snapshot(
                Scope(workspace, workflow, user, "00000000-0000-4000-8000-000000000000"),
                snapshot_id, revision, files, frozenset(tests),
            )
            # Validate names, sizes, encodings and test membership eagerly.
            from runner.snapshot import validate_files
            validate_files(snapshot.files)
            if not snapshot.tests <= snapshot.files.keys():
                raise ValueError
        except (TypeError, ValueError) as exc:
            raise ConfigurationError(f"{name}: неверный снимок ({exc})") from exc
        result[version] = snapshot
    return result


def _auth(raw, env):
    if raw is None:
        raw = {}
    raw = _mapping(raw, "auth")
    _known(raw, "auth", {
        "publicBaseUrl", "trustedHosts", "allowedOrigins", "sessionDays",
        "resetMinutes", "allowRegistration", "devResetTokens", "cookieSecure",
        "maxLoginFailures", "loginWindowMinutes", "smtp",
    })
    result = {
        "publicBaseUrl": raw.get("publicBaseUrl", ""),
        "sessionDays": _integer(raw.get("sessionDays", 30), "auth.sessionDays", 1, 365),
        "resetMinutes": _integer(raw.get("resetMinutes", 60), "auth.resetMinutes", 5, 1440),
        "allowRegistration": raw.get("allowRegistration", True),
        "devResetTokens": raw.get("devResetTokens", False),
        "cookieSecure": raw.get("cookieSecure"),
        "maxLoginFailures": _integer(raw.get("maxLoginFailures", 5), "auth.maxLoginFailures", 1, 100),
        "loginWindowMinutes": _integer(raw.get("loginWindowMinutes", 15), "auth.loginWindowMinutes", 1, 1440),
    }
    if type(result["allowRegistration"]) is not bool or type(result["devResetTokens"]) is not bool:
        raise ConfigurationError("auth.allowRegistration и auth.devResetTokens должны быть boolean")
    if result["cookieSecure"] not in (None, True, False):
        raise ConfigurationError("auth.cookieSecure должен быть boolean")
    if result["publicBaseUrl"]:
        url = _endpoint(result["publicBaseUrl"], "auth.publicBaseUrl")
        if url.path not in ("", "/"):
            raise ConfigurationError("auth.publicBaseUrl не должен содержать путь")
        result["publicBaseUrl"] = url.geturl().rstrip("/")
    for key in ("trustedHosts", "allowedOrigins"):
        values = raw.get(key)
        if values is not None:
            if (not isinstance(values, list) or not values
                    or not all(isinstance(v, str) and v.strip() for v in values)):
                raise ConfigurationError(f"auth.{key}: нужен непустой список строк")
            result[key] = values
        else:
            result[key] = None
    smtp = raw.get("smtp")
    if smtp is not None:
        smtp = _mapping(smtp, "auth.smtp")
        _known(smtp, "auth.smtp", {
            "host", "port", "starttls", "from", "usernameEnv", "passwordEnv", "timeoutSec",
        })
        host = _required(smtp.get("host"), "auth.smtp.host", str)
        port = _integer(smtp.get("port", 587), "auth.smtp.port", 1, 65535)
        sender = _required(smtp.get("from"), "auth.smtp.from", str)
        starttls = smtp.get("starttls", True)
        if type(starttls) is not bool:
            raise ConfigurationError("auth.smtp.starttls должен быть boolean")
        username = _env(env, smtp.get("usernameEnv", ""))
        password = _env(env, smtp.get("passwordEnv", ""), required=bool(username))
        result["smtp"] = {
            "host": host, "port": port, "from": sender, "starttls": starttls,
            "username": username, "password": password,
            "timeoutSec": _integer(smtp.get("timeoutSec", 15), "auth.smtp.timeoutSec", 1, 120),
        }
    else:
        result["smtp"] = None
    return result


def _quotas(raw):
    if raw is None:
        raw = {}
    raw = _mapping(raw, "quotas")
    allowed = ("runsPerDay", "concurrentRuns", "maxTokenBudget", "documentsBytes", "retentionDays")
    _known(raw, "quotas", allowed)
    defaults = {"runsPerDay": 200, "concurrentRuns": 4, "maxTokenBudget": 8000,
                "documentsBytes": 10 * 1024 * 1024, "retentionDays": 30}
    result = {}
    for key in allowed:
        value = raw.get(key, defaults[key])
        if key == "retentionDays" and value in (None, 0):
            result[key] = None
            continue
        result[key] = _integer(value, f"quotas.{key}", 1, 1_000_000_000)
    return result


def _queue(raw, env):
    if raw is None:
        return {"kind": "local"}
    raw = _mapping(raw, "queue")
    _known(raw, "queue", {"kind", "brokerUrlEnv", "resultBackendUrlEnv"})
    kind = raw.get("kind", "local")
    if kind == "local":
        if set(raw) - {"kind"}:
            raise ConfigurationError("queue: для kind=local дополнительные поля не нужны")
        return {"kind": "local"}
    if kind != "celery":
        raise ConfigurationError("queue.kind: ожидается local или celery")
    broker_env = _required(raw.get("brokerUrlEnv"), "queue.brokerUrlEnv", str)
    broker = _env(env, broker_env, required=True)
    if not broker.startswith(("redis://", "rediss://")):
        raise ConfigurationError("queue.brokerUrlEnv должен содержать redis:// или rediss:// URL")
    backend = ""
    if raw.get("resultBackendUrlEnv"):
        backend = _env(env, raw["resultBackendUrlEnv"], required=True)
        if not backend.startswith(("redis://", "rediss://")):
            raise ConfigurationError("queue.resultBackendUrlEnv должен содержать redis:// или rediss:// URL")
    return {"kind": "celery", "brokerUrl": broker, "resultBackendUrl": backend}


@dataclass
class Config:
    path: Path
    base: Path
    profile: str = "local"
    database: Path | None = None
    database_url: str | None = field(default=None, repr=False)
    web_dist: Path | None = None
    worker: bool = True
    models: dict = field(default_factory=dict)
    github: list | None = field(default=None, repr=False)
    snapshots: dict = field(default_factory=dict, repr=False)
    auth: dict = field(default_factory=dict, repr=False)
    quotas: dict = field(default_factory=dict)
    queue: dict = field(default_factory=dict, repr=False)
    metrics_token: str = field(default="", repr=False)
    environment: dict = field(default_factory=dict, repr=False)


def load_config(path, env=None, *, workspace_id=None):
    """Read and validate a JSON config file.

    ``workspace_id`` is needed only for snapshots using ``workspaceId: "current"``.
    Environment overrides: ``NODRIX_CONFIG`` is handled by the factory; values
    of secret variables are never read into logs or returned to clients.
    """
    env = dict(os.environ if env is None else env)
    config_path = Path(path).resolve()
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise ConfigurationError(f"Не удалось прочитать конфигурацию: {config_path}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigurationError(f"Конфигурация не является JSON: {exc}") from exc
    raw = _mapping(raw, "config")
    _known(raw, "config", {
        "profile", "database", "webDist", "worker", "models", "github",
        "snapshots", "auth", "quotas", "metricsTokenEnv", "queue",
    })
    base = config_path.parent
    profile = raw.get("profile", "local")
    if profile not in ("local", "public"):
        raise ConfigurationError("profile: ожидается local или public")
    database = None
    database_url = None
    if raw.get("database") is not None:
        db = _mapping(raw["database"], "database")
        _known(db, "database", {"path", "urlEnv"})
        if bool(db.get("path")) == bool(db.get("urlEnv")):
            raise ConfigurationError("database: укажите либо path, либо urlEnv")
        if db.get("urlEnv"):
            url_env = _required(db["urlEnv"], "database.urlEnv", str)
            database_url = _env(env, url_env, required=True)
            if not database_url.startswith(("postgresql://", "postgres://", "postgresql+psycopg://")):
                raise ConfigurationError("database.urlEnv должен содержать postgresql:// URL")
        else:
            database = _path(db.get("path"), base, "database.path")
    web_dist = None
    if raw.get("webDist") is not None:
        web_dist = _path(raw["webDist"], base, "webDist")
    worker = raw.get("worker", True)
    if type(worker) is not bool:
        raise ConfigurationError("worker: ожидается boolean")
    models_raw = raw.get("models", {})
    models_raw = _mapping(models_raw, "models")
    if set(models_raw) - {"local", "openai"}:
        raise ConfigurationError("models: допустимы только local и openai")
    models = {name: _model(name, value, env) for name, value in models_raw.items()}
    github = _github(raw["github"], env) if raw.get("github") is not None else None
    snapshots = _snapshots(raw.get("snapshots"), base, env, workspace_id)
    auth = _auth(raw.get("auth"), env)
    quotas = _quotas(raw.get("quotas"))
    metrics_token = _env(env, raw.get("metricsTokenEnv", ""), required=False)
    queue = _queue(raw.get("queue"), env)
    if profile == "public":
        if not auth["publicBaseUrl"] and auth["smtp"] is not None:
            raise ConfigurationError("auth.publicBaseUrl обязателен при настроенной почте")
        if not auth["devResetTokens"] and auth["smtp"] is None:
            raise ConfigurationError(
                "Публичный профиль требует auth.smtp либо явного auth.devResetTokens=true")
        if auth["publicBaseUrl"]:
            url = urlsplit(auth["publicBaseUrl"])
            if url.scheme != "https" and url.hostname not in ("localhost", "127.0.0.1", "::1"):
                raise ConfigurationError("auth.publicBaseUrl должен использовать HTTPS")
    return Config(path=config_path, base=base, profile=profile, database=database,
                  database_url=database_url,
                  web_dist=web_dist or (ROOT / "web" / "dist"), worker=worker,
                  models=models, github=github, snapshots=snapshots, auth=auth,
                  quotas=quotas, queue=queue, metrics_token=metrics_token, environment=env)


def connection_state(config, workspace_id=None):
    """Safe, secret-free connection summary for the UI."""
    items = [dict(provider="demo", available=True, mode="demo",
                  reason="Встроенный детерминированный адаптер")]
    for name in ("local", "openai"):
        model = config.models.get(name)
        if model:
            items.append(dict(
                provider=name, available=True, mode="local" if name == "local" else "external",
                model=model.model, endpoint=model.endpoint,
                allowExternal=bool(model.allow_external),
                apiKeyConfigured=bool(model.api_key),
            ))
        else:
            items.append(dict(provider=name, available=False, mode=name,
                              reason="Не настроено доверенной конфигурацией"))
    return {
        "items": items,
        "github": {
            "available": config.github is not None,
            "repository": config.github[0].full_name if config.github else None,
            "versionId": config.github[3] if config.github else None,
            "mode": "read-only",
        },
        "snapshots": len(config.snapshots),
        "profile": config.profile,
    }
