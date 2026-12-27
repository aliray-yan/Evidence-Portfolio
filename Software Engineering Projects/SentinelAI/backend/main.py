"""Application assembly: startup recovery, background expiry, security headers and routers."""

import asyncio
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import sqlite3
from urllib.parse import urlparse
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware
from . import (
    administration,
    alerts,
    auth,
    cases,
    evidence_search,
    live,
    notifications,
    reading_assistant,
    stream_transport,
    test_videos,
    uploads,
)
from .ai_models import model_identity
from .config import Config, ROOT
from .db import Database, encode, now
from .intelligence import capabilities
from .pipeline import Processor
from .security import scope, user
from .seed import seed
from .storage import Storage
from .stream_transport import Streaming
from .uploads import sweep_expired

log = logging.getLogger("sentinel.main")
ROUTERS = (
    auth,
    live,
    stream_transport,
    uploads,
    notifications,
    reading_assistant,
    evidence_search,
    test_videos,
    cases,
    alerts,
    administration,
)
MODEL_COMPONENTS = (
    "gesture_model",
    "pose_model",
    "face_model",
    "object_model",
    "exchange_model",
    "person_model",
    "learned_exchange_model",
    "retrieval_model",
)
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
MULTIPART_ALLOWANCE = 1024 * 1024
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(self), microphone=(), geolocation=(self)",
    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; "
    "media-src 'self' blob:; connect-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
}


def model_selection(config):
    """Versions and hashes of the configured models, recorded whenever they change."""
    selection = {"configured": bool(config.violence_model), "components": {}}
    for component in MODEL_COMPONENTS:
        path = getattr(config, component)
        if path:
            try:
                selection["components"][component] = model_identity(path)
            except (OSError, ValueError):
                selection["components"][component] = {"invalid": True}
    if config.violence_model:
        try:
            manifest = json.loads((Path(config.violence_model) / "manifest.json").read_text(encoding="utf-8"))
            selection.update(version=manifest.get("version"), sha256=manifest.get("sha256"))
        except (OSError, ValueError):
            selection["invalid"] = True
    return selection


def recover_interrupted(con, db):
    """Work that was in progress when the server last stopped must not look active."""
    for index in con.execute("SELECT case_id FROM search_indexes WHERE status='running'").fetchall():
        db.audit(con, None, "evidence_index.interrupted", index["case_id"])
    con.execute("UPDATE search_indexes SET status='queued',processed=0,updated_at=? WHERE status='running'", (now(),))
    for guide in con.execute("SELECT id,case_id FROM reading_guides WHERE status='running'").fetchall():
        db.audit(con, None, "reading_guide.interrupted", guide["case_id"], {"guide_id": guide["id"]})
    con.execute("UPDATE reading_guides SET status='failed',error_code='interrupted',updated_at=? WHERE status='running'", (now(),))
    for entry in con.execute("SELECT alert_id FROM outbound_notifications WHERE status='sending'").fetchall():
        con.execute(
            "UPDATE notifications SET status='delivery_unknown',detail='Server restarted during delivery. Provider receipt is unknown; "
            "any manual retry reuses the original idempotency key.' WHERE alert_id=? AND channel='external'",
            (entry["alert_id"],),
        )
    con.execute("UPDATE outbound_notifications SET status='delivery_unknown',error_type='interrupted' WHERE status='sending'")


def record_models(con, db, selection):
    previous = con.execute("SELECT value FROM settings WHERE key='model_activation'").fetchone()
    if previous is None or previous["value"] != encode(selection):
        con.execute(
            "INSERT INTO settings(key,value) VALUES ('model_activation',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value,version=version+1",
            (encode(selection),),
        )
        db.audit(con, None, "model.activation", "vision_model", selection)


def expire(state):
    """Drop stale previews, viewer leases and clear live buffers. Runs every second."""
    db, previews = state.db, state.previews
    previews.current("")
    with db.transaction() as con:
        live.sweep(con, db, previews)
        with previews.lock:
            live.live_peers(con, previews)
        cutoff = (datetime.now(timezone.utc) - cases.LIVE_BUFFER).isoformat()
        for item in con.execute("SELECT * FROM evidence WHERE kind='live_review' AND created_at<?", (cutoff,)).fetchall():
            state.storage.delete(item)
            con.execute("DELETE FROM evidence WHERE id=?", (item["id"],))
            db.audit(con, None, "live.clear_buffer_expired", item["case_id"])
    state.streaming.sweep()


async def expire_repeatedly(state):
    while True:
        await asyncio.sleep(1)
        await run_in_threadpool(expire, state)


@asynccontextmanager
async def lifespan(app):
    state = app.state
    seed(state.db, state.storage, state.config)
    sweep_expired(state.db)
    selection = model_selection(state.config)
    with state.db.transaction() as con:
        live.sweep(con, state.db, state.previews, restart=True)
        recover_interrupted(con, state.db)
        record_models(con, state.db, selection)
    state.streaming.start()
    if state.config.workers:
        state.processor.start()
    cleanup = asyncio.create_task(expire_repeatedly(state))
    try:
        yield
    finally:
        cleanup.cancel()
        with suppress(asyncio.CancelledError):
            await cleanup
        with state.previews.lock:
            state.previews.frames.clear()
            state.previews.peers.clear()
        state.streaming.stop()
        state.processor.stop()


def rejected_early(request, config):
    """Cross-origin writes and oversized bodies are refused before any handler runs."""
    origin = request.headers.get("origin")
    if request.method not in SAFE_METHODS and origin and urlparse(origin).netloc != request.headers.get("host"):
        return JSONResponse({"detail": "Cross-origin requests are not allowed."}, status_code=403)
    try:
        size = int(request.headers.get("content-length", "0"))
    except ValueError:
        return JSONResponse({"detail": "Invalid content length."}, status_code=400)
    if size > config.max_upload + MULTIPART_ALLOWANCE:
        return JSONResponse({"detail": "Upload exceeds the 100 MB limit."}, status_code=413)
    return None


async def security_headers(request: Request, call_next):
    state, path = request.app.state, request.url.path
    refusal = rejected_early(request, state.config)
    if refusal:
        return refusal
    response = await call_next(request)
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
        if response.status_code in (401, 403, 404) and path != "/api/auth/me":
            with state.db.transaction() as con:
                state.db.audit(con, None, "access.denied", path[:240], {"status": response.status_code})
    response.headers.update(SECURITY_HEADERS)
    if state.config.secure_cookie:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


async def invalid_request(request, exc):
    """Name the field and the problem, without repeating what was typed (it may be a password or unprintable)."""
    detail = [{"loc": [str(part) for part in e["loc"]], "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
    return Response(json.dumps({"detail": detail}), status_code=422, media_type="application/json")


async def integrity_error(request, exc):
    return JSONResponse({"detail": "This record conflicts with an existing record. Refresh and try again."}, status_code=409)


def health(request: Request, actor=Depends(user)):
    state = request.app.state
    config, worker = state.config, state.processor.thread
    where, params = scope(actor)
    with state.db.connect() as con:
        jobs = [
            dict(r)
            for r in con.execute(
                f"SELECT j.id,j.case_id,j.status,j.attempts,j.updated_at,c.processing_error,c.title FROM jobs j JOIN cases c ON c.id=j.case_id "
                f"WHERE {where} ORDER BY j.updated_at DESC LIMIT 30",
                params,
            )
        ]
        search_jobs = [
            dict(r)
            for r in con.execute(
                f"SELECT s.case_id,s.status,s.processed,s.total,s.error_code,s.updated_at,c.title FROM search_indexes s JOIN cases c ON c.id=s.case_id "
                f"WHERE {where} ORDER BY s.updated_at DESC LIMIT 30",
                params,
            )
        ]
    return {
        "database": "available",
        "worker": "running" if worker and worker.is_alive() else "stopped",
        "demo": config.demo,
        "capabilities": capabilities(config),
        "jobs": jobs,
        "search_jobs": search_jobs,
        "media_encryption": "Fernet authenticated encryption",
        "database_encryption": "Requires encrypted host volume; SQLite is not encrypted by the application.",
        "transport": "Secure cookie enabled; terminate HTTPS at reverse proxy."
        if config.secure_cookie
        else "Local HTTP demonstration. Use HTTPS before any remote or real-data deployment.",
    }


def serve_interface(app, dist):
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def interface(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "API route not found.")
        return FileResponse(dist / "index.html")


def create_app(config=None):
    config = config or Config.from_env()
    storage = Storage(config)
    db = Database(config.data_dir / "sentinel.db", storage.audit_key, demo_review=config.demo)
    processor = Processor(db, storage, config)
    app = FastAPI(title="SentinelAI", version="1.0.0", lifespan=lifespan, docs_url="/api/docs" if config.demo else None, redoc_url=None)
    app.state.config, app.state.storage, app.state.db = config, storage, db
    app.state.processor, app.state.search = processor, processor.search
    app.state.previews, app.state.streaming = live.Previews(), Streaming(config, db, storage, processor)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(config.allowed_hosts))
    app.middleware("http")(security_headers)
    app.add_exception_handler(sqlite3.IntegrityError, integrity_error)
    app.add_exception_handler(RequestValidationError, invalid_request)
    for module in ROUTERS:
        app.include_router(module.router)
    app.add_api_route("/api/health", health, methods=["GET"])
    dist = ROOT / "dist"
    if (dist / "index.html").is_file() and (dist / "assets").is_dir():
        serve_interface(app, dist)
    else:
        log.warning("The web interface is not built, so only the API is served. Run: npm run build")
    return app


app = create_app()
