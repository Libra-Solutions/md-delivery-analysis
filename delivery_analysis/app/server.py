from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional, Sequence, Union
from urllib.parse import urlparse

import anyio.to_thread
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from delivery_analysis.app.api import build_router
from delivery_analysis.app.api_uplift import build_uplift_router
from delivery_analysis.app.auth import AuthConfig, build_auth_router, check_request, login_required_from, moves_data_version
from delivery_analysis.app.context import AppContext, _utc_now
from delivery_analysis.app.version import data_version
from delivery_analysis.app.refresh import RefreshWorker, isolated_sync_runner, sync_runner
from delivery_analysis.settings import Settings, redact, secret_values
from delivery_analysis.store import app_users
from delivery_analysis.store.db import connect, current_version, migrate
from delivery_analysis.store.sync_state import list_sync_states
from delivery_analysis.store.upsert import unmapped_identities

LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _host_name(value: str) -> str:
    value = value.strip()
    if value.startswith("["):
        return value[1:].split("]", 1)[0]
    return value.rsplit(":", 1)[0] if value.count(":") == 1 else value


FIRST_ADMIN_EMAIL = "admin@localhost"


def _first_admin(conn: Any, login_required: bool) -> None:
    """With login on and no administrator yet, create admin@localhost and print its one-time password to the log.

    The host's console log (Log Analytics in Azure) is readable only by those who run the app, so this needs no
    console access or setting; the password must be changed at first sign-in.
    """
    if not login_required:
        return
    password = app_users.ensure_first_admin(conn, FIRST_ADMIN_EMAIL)
    if password:
        print(
            f"Created the administrator {FIRST_ADMIN_EMAIL} with one-time password {password} "
            "(choose a new one at first sign-in).",
            flush=True,
        )


def create_app(
    db_path: Union[str, Path],
    *,
    settings: Optional[Settings] = None,
    environ: Optional[Mapping[str, str]] = None,
    transport: Optional[httpx.BaseTransport] = None,
    worker: Optional[RefreshWorker] = None,
    clock: Optional[Callable[[], datetime]] = None,
    allowed_hosts: Sequence[str] = LOCAL_HOSTS,
    port: Optional[int] = None,
    origin_port: Optional[int] = None,
    public_hosts: Sequence[str] = (),
    isolate_sync: bool = False,
    request_threads: Optional[int] = None,
    login_required: Optional[bool] = None,
) -> FastAPI:
    path = Path(db_path)
    settings = settings or Settings(db_path=path)
    env = dict(environ or {})
    runner = isolated_sync_runner(path, settings, env) if isolate_sync else sync_runner(path, settings, env, transport)
    worker = worker or RefreshWorker(runner, redact=lambda text: redact(text, secret_values(env)))
    ctx = AppContext(path, settings, env, worker, transport, clock or _utc_now)
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> Any:
        if request_threads:
            # Requests read large result sets row by row, and each row hands Python's lock back and forth;
            # with many requests at once that thrashes (9 dashboard reads: 3.7 s one at a time, 144 s together).
            anyio.to_thread.current_default_thread_limiter().total_tokens = request_threads
        yield

    app = FastAPI(title="Delivery analytics", lifespan=lifespan)
    public = {h.lower() for h in public_hosts}
    auth = AuthConfig(
        path,
        login_required=login_required_from(env, public_hosts) if login_required is None else login_required,
        secure_cookie=bool(public),  # public names are reached over https; a laptop uses plain http
        internal_token=(env.get("INTERNAL_API_TOKEN") or "").strip(),
    )
    allowed = set(allowed_hosts) | public

    def _origin_ok(origin: str) -> bool:
        parsed = urlparse(origin)
        if (parsed.hostname or "") in public:
            # Public names are reached through a TLS proxy: the browser origin is https on the default port.
            try:
                return parsed.scheme == "https" and parsed.port in (None, 443)
            except ValueError:
                return False
        if (parsed.hostname or "") not in allowed:
            return False
        expected = origin_port or port
        if expected is None:
            return True
        if parsed.scheme != "http":  # the app only serves plain http
            return False
        try:
            parsed_port = parsed.port or (443 if parsed.scheme == "https" else 80)
        except ValueError:
            return False
        return parsed_port == expected

    setup = connect(path)
    try:
        migrate(setup)
        # BOOTSTRAP_ADMIN_* (when set) names the first admin; otherwise admin@localhost gets a printed one-time password.
        app_users.ensure_bootstrap_admin(setup, env)
        _first_admin(setup, auth.login_required)
    finally:
        setup.close()

    @app.middleware("http")
    async def local_only(request: Request, call_next: Any) -> Any:
        if _host_name(request.headers.get("host", "")).lower() not in allowed:
            return JSONResponse({"detail": "This app only answers on localhost."}, status_code=403)
        if request.method in WRITE_METHODS:
            origin = request.headers.get("origin")
            site = request.headers.get("sec-fetch-site", "").lower()
            if site in ("cross-site", "same-site") or (origin and not _origin_ok(origin)):
                return JSONResponse({"detail": "Cross-site requests are not allowed."}, status_code=403)
        refused = await anyio.to_thread.run_sync(check_request, auth, request)
        if refused is not None:
            return refused
        response = await call_next(request)
        path_ = request.url.path
        if request.method in WRITE_METHODS and response.status_code < 400 and moves_data_version(path_):
            ctx.write_count += 1
        return response

    @app.get("/api/health")
    def health() -> Dict[str, Any]:
        conn = connect(path)
        try:
            return {
                "schema_version": current_version(conn),
                "sources": list_sync_states(conn),
                "unmapped_identities": len(unmapped_identities(conn)),
            }
        finally:
            conn.close()

    app.include_router(build_auth_router(auth))
    app.include_router(build_router(ctx))
    app.include_router(build_uplift_router(ctx))

    @app.get("/api/version")
    def version() -> Dict[str, str]:
        return {"version": data_version(ctx)}

    app.state.context = ctx
    app.state.auth = auth
    return app
