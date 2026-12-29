"""Sign-in for the web app: the allowlist check on every API call, and the auth and admin routes.

Login is required when the app is hosted (`PUBLIC_HOSTS` set) unless `LOGIN_REQUIRED=0`, and can be forced on a
laptop with `LOGIN_REQUIRED=1`. Server-side renders in the Next process call this API with `X-Internal-Token`
(the `INTERNAL_API_TOKEN` setting, generated per container start); that token allows reads only, never the auth
or admin routes. The Next proxy drops any copy of that header a browser sends.
"""
from __future__ import annotations

import hmac
import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from delivery_analysis.store import app_users
from delivery_analysis.store.db import connect

def _load_allowlist(name: str) -> Dict[str, List[str]]:
    return json.loads((Path(__file__).resolve().parent / name).read_text(encoding="utf-8"))


# What a viewer_qa and a viewer_delivery person may reach. web/lib/qa-allowlist.ts and
# web/lib/delivery-allowlist.ts mirror them and tests keep each pair equal.
QA_ALLOWLIST = _load_allowlist("qa_allowlist.json")
DELIVERY_ALLOWLIST = _load_allowlist("delivery_allowlist.json")

COOKIE = "da_session"
INTERNAL_HEADER = "x-internal-token"
# Paths anyone may call: signing in, the sign-in state, and the data version (start.sh polls it to know the API is up).
OPEN_PATHS = {"/api/auth/login", "/api/auth/logout", "/api/auth/me", "/api/version"}
# Paths a signed-in person who still has to change their password may call.
PASSWORD_CHANGE_PATHS = OPEN_PATHS | {"/api/auth/password"}
# Routes that change sign-in state, not data: they never move the data version.
NOT_DATA_PREFIXES = ("/api/auth/", "/api/admin/")
MAX_FAILURES = 5
# Failed sign-ins across every email within LOCK_SECONDS before all sign-ins pause.
MAX_FAILURES_ALL = 200
LOCK_SECONDS = 15 * 60
LOCKED = "Too many failed sign-ins. Try again in 15 minutes."
NOT_VIEWABLE = "You are not authorised to view this."
NOT_AUTHORISED = "Wrong email or password, or this email is not authorised. Ask the administrator for access."


def login_required_from(environ: Mapping[str, str], public_hosts: Sequence[str]) -> bool:
    value = (environ.get("LOGIN_REQUIRED") or "").strip().lower()
    if value in ("1", "true", "yes", "on"):
        return True
    if value in ("0", "false", "no", "off"):
        return False
    return bool(public_hosts)


@dataclass
class AuthConfig:
    db_path: Path
    login_required: bool
    secure_cookie: bool
    internal_token: str = ""
    _failures: Dict[str, List[float]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def try_attempt(self, email: str, now: Optional[float] = None) -> bool:
        """Record a sign-in attempt for `email` and say whether it may go ahead; one lock for check and record.

        Allowed attempts count as failures until `succeeded` clears them, so parallel guesses cannot slip past
        the limit. Also caps failures across all emails, so a flood of random emails cannot tie up the server.
        """
        now = time.monotonic() if now is None else now
        with self._lock:
            self._prune(now)
            recent = self._failures.get(email, [])
            if len(recent) >= MAX_FAILURES or sum(len(v) for v in self._failures.values()) >= MAX_FAILURES_ALL:
                return False
            self._failures[email] = recent + [now]
            return True

    def succeeded(self, email: str) -> None:
        with self._lock:
            self._failures.pop(email, None)

    def _prune(self, now: float) -> None:
        for key in list(self._failures):
            kept = [t for t in self._failures[key] if now - t < LOCK_SECONDS]
            if kept:
                self._failures[key] = kept
            else:
                del self._failures[key]


def _deny(status: int, detail: str, code: str) -> JSONResponse:
    return JSONResponse({"detail": detail, "code": code}, status_code=status)


def _prefix_match(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix + "/")


def _api_allowed(allowlist: Mapping[str, Sequence[str]], method: str, path: str) -> bool:
    if ".." in path.split("/") or "//" in path or "\\" in path:
        return False
    if any(_prefix_match(path, p) for p in allowlist["api_prefixes"]):
        return True
    if path in allowlist["api_exact"]:
        return True
    return method.upper() in ("GET", "HEAD") and path in allowlist["api_get_only"]


def qa_api_allowed(method: str, path: str) -> bool:
    """Whether a viewer_qa person may call this API path, by the allowlist file."""
    return _api_allowed(QA_ALLOWLIST, method, path)


def delivery_api_allowed(method: str, path: str) -> bool:
    """Whether a viewer_delivery person may call this API path, by the allowlist file."""
    return _api_allowed(DELIVERY_ALLOWLIST, method, path)


# Roles limited to an allowlist; any role not listed here may call every non-admin path.
LIMITED_ROLES = {"viewer_qa": qa_api_allowed, "viewer_delivery": delivery_api_allowed}


def _internal_ok(cfg: AuthConfig, request: Request) -> bool:
    sent = request.headers.get(INTERNAL_HEADER, "")
    return bool(cfg.internal_token and sent) and hmac.compare_digest(
        sent.encode("utf-8", "surrogateescape"), cfg.internal_token.encode("utf-8"),
    )


def check_request(cfg: AuthConfig, request: Request) -> Optional[JSONResponse]:
    """Return a refusal for this request, or None to let it through. Sets request.state.user."""
    request.state.user = None
    path = request.url.path
    token = request.cookies.get(COOKIE, "")
    if token:
        conn = connect(cfg.db_path)
        try:
            request.state.user = app_users.session_user(conn, token)
        finally:
            conn.close()
    if not cfg.login_required or path in OPEN_PATHS:
        return None
    user = request.state.user
    if user is None:
        is_read = request.method in ("GET", "HEAD")
        if is_read and _internal_ok(cfg, request) and not path.startswith(NOT_DATA_PREFIXES):
            return None
        return _deny(401, "Sign in to use this app.", "sign_in_required")
    if user["must_change_password"] and path not in PASSWORD_CHANGE_PATHS:
        return _deny(403, "Change your password first.", "password_change_required")
    if path.startswith("/api/admin/") and user.get("role") != "admin":
        return _deny(403, "You are not authorised to manage users.", "not_authorised")
    allowed = LIMITED_ROLES.get(user.get("role"))
    if allowed and not allowed(request.method, path):
        return _deny(403, NOT_VIEWABLE, "not_authorised")
    return None


def moves_data_version(path: str) -> bool:
    return path != "/api/refresh" and not path.startswith(NOT_DATA_PREFIXES)


class LoginBody(BaseModel):
    email: str
    password: str


class PasswordBody(BaseModel):
    current_password: str
    new_password: str


class NewUserBody(BaseModel):
    email: str
    role: Optional[str] = None


class RoleBody(BaseModel):
    role: str


def build_auth_router(cfg: AuthConfig) -> APIRouter:
    router = APIRouter(prefix="/api")

    def _db():
        return connect(cfg.db_path)

    def _set_cookie(response: JSONResponse, token: str) -> None:
        response.set_cookie(
            COOKIE, token, max_age=app_users.SESSION_DAYS * 86400, httponly=True,
            secure=cfg.secure_cookie, samesite="lax", path="/",
        )

    def _me(request: Request) -> Dict[str, Any]:
        user = getattr(request.state, "user", None)
        if user is None:
            # With login off (a laptop) whoever can reach the app runs it, so they may manage users too.
            return {"login_required": cfg.login_required, "signed_in": False, "email": None,
                    "is_admin": not cfg.login_required, "must_change_password": False,
                    "role": "admin" if not cfg.login_required else None}
        return {"login_required": cfg.login_required, "signed_in": True, **user}

    def _require_user(request: Request) -> Dict[str, Any]:
        user = getattr(request.state, "user", None)
        if user is None:
            raise HTTPException(401, "Sign in to use this app.")
        return user

    @router.get("/auth/me")
    def me(request: Request) -> Dict[str, Any]:
        return _me(request)

    @router.post("/auth/login")
    def login(body: LoginBody) -> JSONResponse:
        email = (body.email or "").strip().lower()
        if not cfg.try_attempt(email):
            return _deny(429, LOCKED, "locked")
        conn = _db()
        try:
            user = app_users.authenticate(conn, email, body.password)
            token = user and app_users.create_session(conn, user["email"], password_hash=user["password_hash"])
            if not token:
                return _deny(401, NOT_AUTHORISED, "not_authorised")
            cfg.succeeded(email)
        finally:
            conn.close()
        response = JSONResponse({"signed_in": True, "email": user["email"], "is_admin": bool(user["is_admin"]),
                                 "must_change_password": bool(user["must_change_password"]),
                                 "role": user["role"]})
        _set_cookie(response, token)
        return response

    @router.post("/auth/logout")
    def logout(request: Request) -> JSONResponse:
        conn = _db()
        try:
            app_users.end_session(conn, request.cookies.get(COOKIE, ""))
        finally:
            conn.close()
        response = JSONResponse({"signed_in": False})
        response.delete_cookie(COOKIE, path="/", secure=cfg.secure_cookie, httponly=True, samesite="lax")
        return response

    @router.post("/auth/password")
    def password(body: PasswordBody, request: Request) -> Dict[str, Any]:
        user = _require_user(request)
        if not cfg.try_attempt(user["email"]):  # a stolen cookie must not allow unlimited password guesses
            raise HTTPException(429, LOCKED)
        conn = _db()
        try:
            app_users.change_password(conn, user["email"], body.current_password, body.new_password,
                                      keep_token=request.cookies.get(COOKIE, ""))
        except PermissionError as exc:
            raise HTTPException(400, str(exc))
        except ValueError as exc:
            cfg.succeeded(user["email"])  # the current password was right; only the new one was refused
            raise HTTPException(400, str(exc))
        finally:
            conn.close()
        cfg.succeeded(user["email"])
        return {"changed": True}

    @router.get("/admin/users")
    def users() -> Dict[str, Any]:
        conn = _db()
        try:
            return {"users": app_users.list_users(conn)}
        finally:
            conn.close()

    @router.post("/admin/users")
    def add(body: NewUserBody) -> Dict[str, Any]:
        conn = _db()
        try:
            email = app_users.normalise_email(body.email)
            password = app_users.add_user(conn, email, role=body.role)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        finally:
            conn.close()
        return {"email": email, "password": password}

    def _target(conn: Any, email: str, request: Request) -> Dict[str, Any]:
        target = app_users.get_user(conn, email)
        if not target:
            raise HTTPException(404, "No such user.")
        me_ = getattr(request.state, "user", None)
        if target["is_admin"] or (me_ and me_["email"] == target["email"]):
            raise HTTPException(400, "The administrator account is managed from the command line.")
        return target

    @router.post("/admin/users/{email:path}/reset")  # :path, as an address may contain "/"
    def reset(email: str, request: Request) -> Dict[str, Any]:
        conn = _db()
        try:
            target = _target(conn, email, request)
            password = app_users.reset_password(conn, target["email"])
        finally:
            conn.close()
        cfg.succeeded(target["email"])  # a reset also lifts a sign-in lock
        return {"email": target["email"], "password": password}

    @router.delete("/admin/users/{email:path}")
    def remove(email: str, request: Request) -> Dict[str, Any]:
        conn = _db()
        try:
            target = _target(conn, email, request)
            app_users.remove_user(conn, target["email"])
        finally:
            conn.close()
        return {"removed": target["email"]}

    @router.put("/admin/users/{email:path}/role")  # :path, as an address may contain "/"
    def set_role(email: str, body: RoleBody, request: Request) -> Dict[str, Any]:
        conn = _db()
        try:
            target = app_users.get_user(conn, email)
            if not target:
                raise HTTPException(404, "No such user.")
            me_ = getattr(request.state, "user", None)
            if me_ and me_["email"] == target["email"]:
                raise HTTPException(400, "You cannot change your own role.")
            try:
                app_users.set_role(conn, target["email"], body.role)
            except LookupError:  # removed by another admin since the lookup above
                raise HTTPException(404, "No such user.")
            except ValueError as exc:
                raise HTTPException(400, str(exc))
        finally:
            conn.close()
        return {"email": target["email"], "role": body.role}

    return router
