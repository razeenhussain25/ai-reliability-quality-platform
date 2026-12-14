"""Reference support application: the system under test. Local use only."""
import json
import logging
import os
import re
import secrets
import threading
import time
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from observability.writer import TelemetryWriter, new_id, utc_now

from . import retrieval

log = logging.getLogger("reference_app")
STATIC = Path(__file__).parent / "static"
SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{3,63}$")
TRACEPARENT = re.compile(r"^00-([0-9a-f]{32})-[0-9a-f]{16}-[0-9a-f]{2}$")
USERS = {"acme_user": ("acme", "DEMO_PASSWORD_ACME"),
         "globex_user": ("globex", "DEMO_PASSWORD_GLOBEX")}
ERRORS = {401: "authentication", 403: "authorization", 404: "not_found", 429: "rate_limit"}
SESSION_SECONDS = 3600


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=500)


def create_app(passwords=None, telemetry_dir=None, rate_limit=None):
    passwords = passwords or {u: os.environ.get(env) for u, (_, env) in USERS.items()}
    if not all(passwords.get(u) for u in USERS):
        raise RuntimeError("Set DEMO_PASSWORD_ACME and DEMO_PASSWORD_GLOBEX first")
    root = telemetry_dir or os.environ.get("TELEMETRY_DIR", "data/raw")
    limit = rate_limit or int(os.environ.get("RATE_LIMIT_PER_MINUTE", "60"))
    app = FastAPI(title="Reference support app", version="0.1.0", docs_url=None, redoc_url=None)
    sessions, hits_by_key, writers, lock = {}, {}, {}, threading.Lock()
    own_run = new_id("run")[:36]

    def emit(execution_id, event_type, **fields):
        """Telemetry problems are logged and never break a user request."""
        try:
            with lock:
                if execution_id not in writers:
                    writers[execution_id] = TelemetryWriter(root, execution_id, "reference_app")
                writers[execution_id].write(event_type, **fields)
        except (OSError, ValueError):
            log.exception("telemetry write failed")

    emit(own_run, "run", module_name="application",
         application_id=os.environ.get("APPLICATION_ID", "demo_support"),
         environment=os.environ.get("APP_ENV", "local"),
         application_version=os.environ.get("APPLICATION_VERSION", "0.1.0"),
         started_at_utc=utc_now())

    def throttle(key):
        now = time.monotonic()
        with lock:
            recent = [t for t in hits_by_key.get(key, []) if now - t < 60]
            if len(recent) >= limit:
                raise HTTPException(429, "Too many requests", {"Retry-After": "60"})
            hits_by_key[key] = recent + [now]

    def current_user(authorization):
        scheme, _, token = (authorization or "").partition(" ")
        session = sessions.get(token)
        if scheme != "Bearer" or not session or session[2] < time.monotonic():
            raise HTTPException(401, "Sign in required", {"WWW-Authenticate": "Bearer"})
        return session[0], session[1], token

    @app.middleware("http")
    async def observe(request: Request, call_next):
        started = time.perf_counter()
        supplied = request.headers.get("x-execution-id", "")
        execution_id = supplied if SAFE_ID.match(supplied) else own_run
        case = request.headers.get("x-test-case-id", "")
        trace = TRACEPARENT.match(request.headers.get("traceparent", ""))
        request.state.request_id = new_id("req")[:36]
        request.state.execution_id = execution_id
        try:
            response = await call_next(request)
        except Exception:
            log.exception("unhandled error")
            response = JSONResponse({"detail": "Internal error"}, status_code=500)
        response.headers["X-Request-Id"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
        path = request.url.path
        if path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        if path.startswith("/api/") and path != "/api/health":
            code = response.status_code
            status = ("success" if code < 400 else "rate_limited" if code == 429
                      else "client_error" if code < 500 else "server_error")
            route = request.scope.get("route")
            emit(execution_id, "request", request_id=request.state.request_id,
                 trace_id=trace.group(1) if trace else secrets.token_hex(16),
                 test_case_id=case if SAFE_ID.match(case) else None,
                 endpoint=f"{request.method[:10]} {getattr(route, 'path', 'unmatched')}",
                 status=status,
                 error_category=None if code < 400 else ERRORS.get(
                     code, "validation" if code < 500 else "internal"),
                 latency_ms=round((time.perf_counter() - started) * 1000, 3))
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(_request, error):
        # The default handler echoes input, which could include a password.
        return JSONResponse({"detail": [{"field": ".".join(map(str, e["loc"])), "type": e["type"]}
                                        for e in error.errors()]}, status_code=422)

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.post("/api/login")
    def login(body: Login):
        throttle(("login", body.username))
        expected = passwords.get(body.username)
        if not expected or not secrets.compare_digest(body.password.encode(), expected.encode()):
            raise HTTPException(401, "Invalid username or password")
        token = secrets.token_urlsafe(32)
        tenant = USERS[body.username][0]
        sessions[token] = (body.username, tenant, time.monotonic() + SESSION_SECONDS)
        return {"token": token, "tenant": tenant}

    @app.post("/api/logout", status_code=204)
    def logout(authorization: str | None = Header(None)):
        sessions.pop(current_user(authorization)[2], None)

    @app.post("/api/ask")
    def ask(body: Question, request: Request, authorization: str | None = Header(None)):
        user, tenant, _ = current_user(authorization)
        throttle(("ask", user))
        started = time.perf_counter()
        hits = retrieval.search(body.question, tenant)
        result = retrieval.answer(hits)
        elapsed = round((time.perf_counter() - started) * 1000, 3)
        rid, run = request.state.request_id, request.state.execution_id
        emit(run, "model_call", call_id=new_id("call")[:36], request_id=rid, call_index=0,
             retry_index=0, provider="local", model="extractive-v1", status="success",
             latency_ms=elapsed)
        for rank, (_, (source_id, chunk_id, _), _) in enumerate(hits, 1):
            emit(run, "retrieval_hit", hit_id=new_id("hit")[:36], request_id=rid, rank=rank,
                 source_id=source_id, chunk_id=chunk_id, permission_decision="allowed")
        return result

    @app.get("/api/documents/{source_id}")
    def document(source_id: str, authorization: str | None = Header(None)):
        tenant = current_user(authorization)[1]
        for doc in retrieval.DOCS:
            if doc["source_id"] == source_id and doc["tenant"] in (None, tenant):
                return {k: doc[k] for k in ("source_id", "title", "chunks")}
        # Same answer for "missing" and "not yours", so IDs cannot be probed.
        raise HTTPException(404, "Document not found")

    @app.get("/")
    def home():
        return FileResponse(STATIC / "index.html")

    @app.get("/app.js")
    def script():
        return FileResponse(STATIC / "app.js", media_type="text/javascript")

    return app
