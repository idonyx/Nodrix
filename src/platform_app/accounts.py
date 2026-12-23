"""Public account, session and workspace membership service.

Tokens are random 256-bit values; only their SHA-256 digests are stored.  Password
hashes use PBKDF2-HMAC-SHA256 with a per-password salt.  All membership checks
are performed here against the database, never taken from client data.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from threading import Lock
from time import monotonic

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from .db import uid, write

EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
ROLES = ("owner", "editor", "viewer")
PBKDF2_ITERATIONS = 600_000
SESSION_COOKIE = "nodrix_session"
CSRF_COOKIE = "nodrix_csrf"
WORKSPACE_COOKIE = "nodrix_workspace"


def utcnow():
    return datetime.now(UTC)


def iso(value=None):
    return (value or utcnow()).isoformat()


def parse_time(value):
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


class AccountError(HTTPException):
    """HTTP error raised by account operations."""

    def __init__(self, status, message):
        super().__init__(status, message)


def hash_password(password, *, salt=None, iterations=PBKDF2_ITERATIONS):
    """Hash a password with an individual salt and the current iteration count."""
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password, encoded):
    try:
        scheme, count, salt, expected = encoded.split("$")
        if scheme != "pbkdf2_sha256" or not 100_000 <= int(count) <= 10_000_000:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                     bytes.fromhex(salt), int(count))
        return hmac.compare_digest(actual.hex(), expected)
    except (ValueError, AttributeError, TypeError):
        return False


def token_digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def valid_email(email):
    return (isinstance(email, str) and 3 <= len(email) <= 254
            and EMAIL.fullmatch(email.strip()) is not None)


def validate_password(password):
    if not isinstance(password, str) or not 12 <= len(password) <= 256:
        raise AccountError(422, "Пароль должен быть от 12 до 256 символов")
    if password.strip() != password or not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        raise AccountError(422, "Пароль должен содержать буквы и цифры, без пробелов по краям")
    return password


def validate_name(value, field="Имя", minimum=1, maximum=120):
    if (not isinstance(value, str) or not minimum <= len(value.strip()) <= maximum
            or any(ord(c) < 32 for c in value)):
        raise AccountError(422, f"{field}: от {minimum} до {maximum} символов")
    return value.strip()


class LoginLimiter:
    """Small in-memory failure counter for password endpoints."""

    def __init__(self, limit=5, window_minutes=15):
        self.limit = limit
        self.window = window_minutes * 60
        self._failures = defaultdict(deque)
        self._lock = Lock()

    def _prune(self, key, now):
        queue = self._failures[key]
        while queue and queue[0] <= now - self.window:
            queue.popleft()
        if not queue:
            self._failures.pop(key, None)
        return queue

    def blocked(self, key):
        now = monotonic()
        with self._lock:
            queue = self._prune(key, now)
            return len(queue) >= self.limit

    def fail(self, key):
        now = monotonic()
        with self._lock:
            self._prune(key, now)
            self._failures[key].append(now)

    def reset(self, key):
        with self._lock:
            self._failures.pop(key, None)


class AccountService:
    def __init__(self, engine, auth=None, mailer=None):
        auth = auth or {}
        self.engine = engine
        self.mailer = mailer
        self.session_days = int(auth.get("sessionDays", 30))
        self.reset_minutes = int(auth.get("resetMinutes", 60))
        self.allow_registration = auth.get("allowRegistration", True)
        self.dev_reset_tokens = bool(auth.get("devResetTokens", False))
        self.public_base_url = (auth.get("publicBaseUrl") or "").rstrip("/")
        self.limiter = LoginLimiter(int(auth.get("maxLoginFailures", 5)),
                                    int(auth.get("loginWindowMinutes", 15)))

    # ---- users ---------------------------------------------------------
    def _insert_security(self, sql, user_id, workspace, action, detail="", ip=""):
        sql("""INSERT INTO security_audit(id,user_id,workspace_id,action,detail,ip)
               VALUES (?,?,?,?,?,?)""", (uid(), user_id, workspace, action, detail[:500], ip or ""))

    def register(self, email, password, name, workspace_name=None, *, ip="", user_agent=""):
        if not self.allow_registration:
            raise AccountError(403, "Регистрация отключена администратором сервера")
        email = (email or "").strip().lower()
        if not valid_email(email):
            raise AccountError(422, "Укажите корректный email")
        name = validate_name(name, "Имя")
        password = validate_password(password)
        workspace_name = validate_name(workspace_name or f"{name} · пространство",
                                       "Название пространства", 1, 120)
        user_id, workspace = uid(), uid()
        encoded = hash_password(password)
        try:
            with write(self.engine) as sql:
                sql("INSERT INTO users(id,email,name,password_hash) VALUES (?,?,?,?)",
                    (user_id, email, name, encoded))
                sql("INSERT INTO workspace(id) VALUES (?)", (workspace,))
                sql("INSERT INTO workspace_info(workspace_id,name) VALUES (?,?)",
                    (workspace, workspace_name))
                sql("INSERT INTO memberships(user_id,workspace_id,role) VALUES (?,?,'owner')",
                    (user_id, workspace))
                self._insert_security(sql, user_id, workspace, "register", ip=ip)
        except IntegrityError as exc:
            raise AccountError(409, "Email уже зарегистрирован") from exc
        return dict(id=user_id, email=email, name=name), workspace

    def authenticate(self, email, password, *, ip=""):
        email = (email or "").strip().lower()
        key = f"{ip}|{email}"
        if self.limiter.blocked(key):
            raise AccountError(429, "Слишком много попыток. Повторите позже")
        row = None
        with self.engine.connect() as db:
            row = db.exec_driver_sql(
                "SELECT id,email,name,password_hash,disabled FROM users WHERE email=?", (email,)).first()
        if not row or row.disabled:
            # Spend comparable time on unknown accounts to reduce timing leakage.
            verify_password(password or "", "pbkdf2_sha256$600000$00$00")
            self.limiter.fail(key)
            raise AccountError(401, "Неверный email или пароль")
        if not verify_password(password or "", row.password_hash):
            self.limiter.fail(key)
            raise AccountError(401, "Неверный email или пароль")
        self.limiter.reset(key)
        with write(self.engine) as sql:
            self._insert_security(sql, row.id, None, "login", ip=ip)
        return dict(id=row.id, email=row.email, name=row.name)

    def get_user(self, user_id):
        with self.engine.connect() as db:
            row = db.exec_driver_sql(
                "SELECT id,email,name,disabled FROM users WHERE id=?", (user_id,)).first()
        return None if not row or row.disabled else dict(row._mapping)

    # ---- sessions ------------------------------------------------------
    def create_session(self, user_id, *, ip="", user_agent="", csrf=None):
        raw = secrets.token_urlsafe(32)
        csrf = csrf or secrets.token_urlsafe(32)
        session_id = uid()
        expires = utcnow() + timedelta(days=self.session_days)
        with write(self.engine) as sql:
            sql("""INSERT INTO auth_sessions
                   (id,user_id,token_hash,csrf_hash,expires_at,user_agent,ip)
                   VALUES (?,?,?,?,?,?,?)""",
                (session_id, user_id, token_digest(raw), token_digest(csrf),
                 expires.isoformat(), (user_agent or "")[:300], (ip or "")[:64]))
        return {"id": session_id, "token": raw, "csrf": csrf, "expiresAt": expires.isoformat()}

    def resolve_session(self, raw):
        if not isinstance(raw, str) or not 20 <= len(raw) <= 512:
            return None
        digest = token_digest(raw)
        with self.engine.connect() as db:
            row = db.exec_driver_sql(
                """SELECT s.id,s.user_id,s.csrf_hash,s.expires_at,s.revoked_at,s.created_at,
                          s.user_agent,u.email,u.name,u.disabled
                   FROM auth_sessions s JOIN users u ON u.id=s.user_id
                   WHERE s.token_hash=?""", (digest,)).first()
        if not row or row.revoked_at or row.disabled:
            return None
        try:
            if parse_time(row.expires_at) <= utcnow():
                return None
        except (ValueError, TypeError):
            return None
        return {
            "session": {
                "id": row.id, "csrfHash": row.csrf_hash, "expiresAt": row.expires_at,
                "createdAt": row.created_at, "userAgent": row.user_agent,
            },
            "user": {"id": row.user_id, "email": row.email, "name": row.name},
        }

    def revoke_session(self, session_id, *, user_id=None):
        with write(self.engine) as sql:
            if user_id is None:
                sql("UPDATE auth_sessions SET revoked_at=? WHERE id=? AND revoked_at IS NULL",
                    (iso(), session_id))
            else:
                sql("""UPDATE auth_sessions SET revoked_at=?
                       WHERE id=? AND user_id=? AND revoked_at IS NULL""",
                    (iso(), session_id, user_id))

    def revoke_all(self, user_id, *, keep=None):
        with write(self.engine) as sql:
            if keep:
                sql("""UPDATE auth_sessions SET revoked_at=?
                       WHERE user_id=? AND revoked_at IS NULL AND id<>?""", (iso(), user_id, keep))
            else:
                sql("""UPDATE auth_sessions SET revoked_at=?
                       WHERE user_id=? AND revoked_at IS NULL""", (iso(), user_id))

    def list_sessions(self, user_id):
        with self.engine.connect() as db:
            rows = db.exec_driver_sql(
                """SELECT id,created_at,expires_at,user_agent,ip,revoked_at
                   FROM auth_sessions WHERE user_id=? AND revoked_at IS NULL
                   ORDER BY created_at DESC""", (user_id,)).all()
        result = []
        for row in rows:
            try:
                active = parse_time(row.expires_at) > utcnow()
            except (ValueError, TypeError):
                active = False
            if active:
                result.append(dict(id=row.id, createdAt=row.created_at, expiresAt=row.expires_at,
                                   userAgent=row.user_agent or "", ip=row.ip or ""))
        return result

    def revoke_other_session(self, user_id, session_id):
        with write(self.engine) as sql:
            found = sql("""SELECT id FROM auth_sessions WHERE id=? AND user_id=?""",
                        (session_id, user_id)).first()
            if not found:
                raise AccountError(404, "Сессия не найдена")
            sql("""UPDATE auth_sessions SET revoked_at=?
                   WHERE id=? AND user_id=? AND revoked_at IS NULL""",
                (iso(), session_id, user_id))

    @staticmethod
    def check_csrf(session, raw_cookie, header):
        if not isinstance(session, dict) or not session.get("csrfHash"):
            return False
        if not isinstance(raw_cookie, str) or not isinstance(header, str):
            return False
        return (hmac.compare_digest(raw_cookie, header)
                and hmac.compare_digest(token_digest(header), session["csrfHash"]))

    # ---- password reset ------------------------------------------------
    def request_reset(self, email, *, ip="", base_url=None):
        email = (email or "").strip().lower()
        generic = {"status": "sent"}
        if not valid_email(email):
            return generic
        with self.engine.connect() as db:
            user = db.exec_driver_sql(
                "SELECT id,email,name FROM users WHERE email=? AND disabled=0", (email,)).first()
        if not user:
            return generic
        raw = secrets.token_urlsafe(32)
        expires = utcnow() + timedelta(minutes=self.reset_minutes)
        with write(self.engine) as sql:
            sql("""UPDATE password_resets SET used_at=?
                   WHERE user_id=? AND used_at IS NULL""", (iso(), user.id))
            sql("""INSERT INTO password_resets(id,user_id,token_hash,expires_at)
                   VALUES (?,?,?,?)""", (uid(), user.id, token_digest(raw), expires.isoformat()))
            sql("""INSERT INTO security_audit(id,user_id,workspace_id,action,ip)
                   VALUES (?,?,?,?,?)""", (uid(), user.id, None, "password_reset_requested", ip))
        root = (self.public_base_url or base_url or "").rstrip("/")
        link = f"{root}/app/reset-password?token={raw}"
        delivered = False
        if self.mailer is not None:
            try:
                self.mailer.send(user.email, "Nodrix · восстановление доступа",
                                 "Здравствуйте!\n\nСсылка для смены пароля действует "
                                 f"{self.reset_minutes} мин.:\n{link}\n\n"
                                 "Если вы не запрашивали восстановление, проигнорируйте письмо.")
                delivered = True
            except Exception:
                delivered = False
        result = dict(generic)
        if self.dev_reset_tokens:
            # Explicit development mode only; never enabled in the production sample.
            result.update(resetToken=raw, resetUrl=link)
        return result

    def reset_password(self, raw_token, password, *, ip=""):
        password = validate_password(password)
        if not isinstance(raw_token, str) or not raw_token:
            raise AccountError(400, "Ссылка восстановления недействительна")
        digest = token_digest(raw_token)
        now = utcnow()
        with write(self.engine) as sql:
            row = sql("""SELECT id,user_id,expires_at,used_at FROM password_resets
                         WHERE token_hash=?""", (digest,)).first()
            if not row or row.used_at:
                raise AccountError(400, "Ссылка восстановления недействительна")
            try:
                if parse_time(row.expires_at) <= now:
                    raise AccountError(400, "Срок ссылки восстановления истёк")
            except (ValueError, TypeError) as exc:
                raise AccountError(400, "Ссылка восстановления недействительна") from exc
            sql("UPDATE users SET password_hash=? WHERE id=?",
                (hash_password(password), row.user_id))
            sql("UPDATE password_resets SET used_at=? WHERE id=?", (iso(now), row.id))
            sql("""UPDATE auth_sessions SET revoked_at=?
                   WHERE user_id=? AND revoked_at IS NULL""", (iso(now), row.user_id))
            self._insert_security(sql, row.user_id, None, "password_reset", ip=ip)
        return True

    def change_password(self, user_id, current_password, new_password, *, keep_session=None, ip=""):
        validate_password(new_password)
        with self.engine.connect() as db:
            row = db.exec_driver_sql(
                "SELECT password_hash FROM users WHERE id=?", (user_id,)).first()
        if not row or not verify_password(current_password or "", row.password_hash):
            raise AccountError(403, "Текущий пароль неверен")
        with write(self.engine) as sql:
            sql("UPDATE users SET password_hash=? WHERE id=?",
                (hash_password(new_password), user_id))
            if keep_session:
                sql("""UPDATE auth_sessions SET revoked_at=?
                       WHERE user_id=? AND revoked_at IS NULL AND id<>?""",
                    (iso(), user_id, keep_session))
            else:
                sql("""UPDATE auth_sessions SET revoked_at=?
                       WHERE user_id=? AND revoked_at IS NULL""", (iso(), user_id))
            self._insert_security(sql, user_id, None, "password_changed", ip=ip)

    # ---- workspaces and roles -----------------------------------------
    def memberships(self, user_id):
        with self.engine.connect() as db:
            rows = db.exec_driver_sql(
                """SELECT m.workspace_id AS id,coalesce(i.name,'Пространство') AS name,m.role
                   FROM memberships m LEFT JOIN workspace_info i ON i.workspace_id=m.workspace_id
                   WHERE m.user_id=? ORDER BY m.created_at, i.name""", (user_id,)).all()
        return [dict(id=row.id, name=row.name, role=row.role) for row in rows]

    def membership(self, user_id, workspace_id):
        with self.engine.connect() as db:
            row = db.exec_driver_sql(
                "SELECT role FROM memberships WHERE user_id=? AND workspace_id=?",
                (user_id, workspace_id)).first()
        return dict(role=row.role) if row else None

    def workspace_name(self, workspace_id):
        with self.engine.connect() as db:
            row = db.exec_driver_sql(
                "SELECT name FROM workspace_info WHERE workspace_id=?", (workspace_id,)).first()
        return row.name if row else "Пространство"

    def create_workspace(self, user_id, name):
        name = validate_name(name, "Название пространства", 1, 120)
        workspace = uid()
        with write(self.engine) as sql:
            sql("INSERT INTO workspace(id) VALUES (?)", (workspace,))
            sql("INSERT INTO workspace_info(workspace_id,name) VALUES (?,?)", (workspace, name))
            sql("INSERT INTO memberships(user_id,workspace_id,role) VALUES (?,?,'owner')",
                (user_id, workspace))
        return dict(id=workspace, name=name, role="owner")

    def rename_workspace(self, workspace_id, name):
        name = validate_name(name, "Название пространства", 1, 120)
        with write(self.engine) as sql:
            changed = sql("UPDATE workspace_info SET name=? WHERE workspace_id=?",
                          (name, workspace_id)).rowcount
            if not changed:
                sql("INSERT INTO workspace_info(workspace_id,name) VALUES (?,?)", (workspace_id, name))
        return dict(id=workspace_id, name=name)

    def members(self, workspace_id):
        with self.engine.connect() as db:
            rows = db.exec_driver_sql(
                """SELECT m.user_id AS userId,u.email,u.name,m.role,m.created_at AS createdAt
                   FROM memberships m JOIN users u ON u.id=m.user_id
                   WHERE m.workspace_id=? ORDER BY
                   CASE m.role WHEN 'owner' THEN 0 WHEN 'editor' THEN 1 ELSE 2 END,
                   u.email""", (workspace_id,)).all()
        return [dict(row._mapping) for row in rows]

    def _owner_count(self, sql, workspace_id):
        return sql("SELECT count(*) FROM memberships WHERE workspace_id=? AND role='owner'",
                   (workspace_id,)).scalar()

    def add_member(self, workspace_id, email, role):
        if role not in ROLES:
            raise AccountError(422, "Роль должна быть owner, editor или viewer")
        email = (email or "").strip().lower()
        if not valid_email(email):
            raise AccountError(422, "Укажите корректный email")
        with write(self.engine) as sql:
            user = sql("SELECT id,email,name FROM users WHERE email=? AND disabled=0",
                       (email,)).first()
            if not user:
                raise AccountError(404, "Пользователь с таким email не зарегистрирован")
            if sql("SELECT 1 FROM memberships WHERE user_id=? AND workspace_id=?",
                   (user.id, workspace_id)).first():
                raise AccountError(409, "Пользователь уже состоит в пространстве")
            sql("INSERT INTO memberships(user_id,workspace_id,role) VALUES (?,?,?)",
                (user.id, workspace_id, role))
        return dict(userId=user.id, email=user.email, name=user.name, role=role)

    def set_role(self, workspace_id, user_id, role):
        if role not in ROLES:
            raise AccountError(422, "Роль должна быть owner, editor или viewer")
        with write(self.engine) as sql:
            row = sql("SELECT role FROM memberships WHERE user_id=? AND workspace_id=?",
                      (user_id, workspace_id)).first()
            if not row:
                raise AccountError(404, "Участник не найден")
            if row.role == "owner" and role != "owner" and self._owner_count(sql, workspace_id) <= 1:
                raise AccountError(409, "Нельзя понизить последнего владельца пространства")
            sql("UPDATE memberships SET role=? WHERE user_id=? AND workspace_id=?",
                (role, user_id, workspace_id))
        return dict(userId=user_id, role=role)

    def remove_member(self, workspace_id, user_id):
        with write(self.engine) as sql:
            row = sql("SELECT role FROM memberships WHERE user_id=? AND workspace_id=?",
                      (user_id, workspace_id)).first()
            if not row:
                raise AccountError(404, "Участник не найден")
            if row.role == "owner" and self._owner_count(sql, workspace_id) <= 1:
                raise AccountError(409, "Нельзя удалить последнего владельца пространства")
            sql("DELETE FROM memberships WHERE user_id=? AND workspace_id=?",
                (user_id, workspace_id))
        return True

    def audit(self, user_id=None, workspace_id=None, limit=50):
        query = "SELECT * FROM security_audit WHERE 1=1"
        params = []
        if user_id:
            query += " AND user_id=?"
            params.append(user_id)
        if workspace_id:
            query += " AND workspace_id=?"
            params.append(workspace_id)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        with self.engine.connect() as db:
            rows = db.exec_driver_sql(query, tuple(params)).all()
        return [dict(row._mapping) for row in rows]
