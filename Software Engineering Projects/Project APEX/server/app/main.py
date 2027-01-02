import asyncio
import hmac
import json
import os
import sqlite3
import time
from collections import OrderedDict
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from .schema import Batch, CHANNELS, MAX_BATCH, PRODUCERS, SCHEMA_VERSION, SessionCreate
from .storage import Store, StoreError

MAX_BODY = 65_536
ROOT = Path(__file__).resolve().parents[2]


def create_app(db_path: Path | None = None, token: str | None = None, lan: bool = False):
    pairing_token = token if token is not None else os.environ.get("APEX_PAIRING_TOKEN", "")
    if lan and not pairing_token:
        raise ValueError("LAN mode requires a pairing token")
    store = Store(db_path or Path(os.environ.get("APEX_DB_PATH", str(ROOT / "data" / "apex.sqlite3"))))
    app = FastAPI(title="ApexTelemetry", version="0.3.0")
    app.state.store = store
    health = {"rejected_batches": 0, "storage_failures": 0, "active_streams": 0}
    rate_buckets: OrderedDict[str, tuple[float, int]] = OrderedDict()

    def authorized(header: str | None):
        return not pairing_token or hmac.compare_digest(header or "", "Bearer " + pairing_token)

    def rate_ok(key: str):
        now = time.monotonic()
        start, count = rate_buckets.get(key, (now, 0))
        if now - start >= 1:
            start, count = now, 0
        rate_buckets[key] = (start, count + 1)
        rate_buckets.move_to_end(key)
        if len(rate_buckets) > 1024:
            rate_buckets.popitem(last=False)
        return count < 100

    def origin_ok(origin: str | None, host: str):
        if not origin:
            return True  # Native Godot clients do not send a browser Origin.
        parsed = urlparse(origin)
        return parsed.scheme in ("http", "https") and parsed.netloc == host

    @app.middleware("http")
    async def boundaries(request: Request, call_next):
        if request.method in ("POST", "PUT", "DELETE", "PATCH"):
            if not authorized(request.headers.get("authorization")):
                return JSONResponse({"detail": "pairing_required"}, status_code=401)
            if not origin_ok(request.headers.get("origin"), request.headers.get("host", "")):
                return JSONResponse({"detail": "origin_denied"}, status_code=403)
            if not rate_ok(request.client.host if request.client else "local"):
                return JSONResponse({"detail": "rate_limit"}, status_code=429)
            try:
                declared = int(request.headers.get("content-length", "0"))
            except ValueError:
                return JSONResponse({"detail": "invalid_content_length"}, status_code=400)
            if declared > MAX_BODY:
                return JSONResponse({"detail": "payload_too_large"}, status_code=413)
            parts, total = [], 0
            async for part in request.stream():
                total += len(part)
                if total > MAX_BODY:
                    return JSONResponse({"detail": "payload_too_large"}, status_code=413)
                parts.append(part)
            request._body = b"".join(parts)
        return await call_next(request)

    @app.exception_handler(StoreError)
    async def store_error(_request, error):
        return JSONResponse({"detail": error.code}, status_code=error.status)

    @app.exception_handler(sqlite3.Error)
    async def storage_error(_request, _error):
        health["storage_failures"] += 1
        return JSONResponse({"detail": "storage_unavailable_no_ack"}, status_code=503)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, error):
        if request.url.path.endswith("/batches"):
            health["rejected_batches"] += 1
            session_id = request.path_params.get("session_id")
            if session_id:
                store.reject(session_id)
        # Do not echo untrusted inputs or credentials in validation responses.
        return JSONResponse({"detail": [{"loc": list(item["loc"]), "type": item["type"]} for item in error.errors()]}, status_code=422)

    @app.get("/health")
    def readiness():
        store.health()
        return {"status": "ready", "version": "0.3.0", "storage": "sqlite-phase1", **health}

    @app.get("/api/v1/config")
    def configuration():
        return {"schema_version": SCHEMA_VERSION, "supported_schema_versions": list(PRODUCERS), "max_batch_samples": MAX_BATCH, "max_payload_bytes": MAX_BODY, "pairing_required": bool(pairing_token), "lan_enabled": lan, "ai_enabled": False, "channels": CHANNELS}

    @app.post("/api/v1/sessions", status_code=201)
    def register(request: SessionCreate):
        return store.create(request)

    @app.post("/api/v1/connection-test")
    def connection_test():
        store.health()
        return {"status": "ready", "pairing_required": bool(pairing_token)}

    @app.get("/api/v1/sessions")
    def sessions(limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0)):
        return store.sessions(limit, offset)

    @app.get("/api/v1/sessions/{session_id}")
    def session(session_id: str):
        return store.session(session_id)

    @app.post("/api/v1/sessions/{session_id}/complete")
    def complete(session_id: str):
        return store.complete(session_id)

    @app.post("/api/v1/sessions/{session_id}/batches")
    def ingest(session_id: str, batch: Batch):
        if session_id != str(batch.session_id):
            health["rejected_batches"] += 1
            store.reject(session_id)
            raise HTTPException(409, "session_identity_mismatch")
        try:
            return store.ingest(batch)
        except StoreError:
            health["rejected_batches"] += 1
            store.reject(session_id)
            raise

    @app.get("/api/v1/sessions/{session_id}/telemetry")
    def telemetry(session_id: str, start_us: int = Query(0, ge=0), end_us: int = Query(86_400_000_000, ge=0, le=86_400_000_000), limit: int = Query(600, ge=1, le=600)):
        if end_us < start_us:
            raise HTTPException(422, "time_range_inverted")
        return store.telemetry(session_id, start_us, end_us, limit)

    @app.websocket("/api/v1/stream")
    async def stream(websocket: WebSocket):
        if not authorized(websocket.headers.get("authorization")) or not origin_ok(websocket.headers.get("origin"), websocket.headers.get("host", "")):
            await websocket.close(code=1008)
            return
        if health["active_streams"] >= 8:
            await websocket.close(code=1013)
            return
        await websocket.accept()
        health["active_streams"] += 1
        try:
            while True:
                raw = await asyncio.wait_for(websocket.receive_text(), timeout=45)
                if len(raw.encode("utf-8")) > MAX_BODY:
                    await websocket.close(code=1009)
                    return
                if not rate_ok(websocket.client.host if websocket.client else "local"):
                    await websocket.send_json({"type": "error", "code": "rate_limit"})
                    continue
                batch = None
                try:
                    data = json.loads(raw)
                    if data == {"type": "ping"}:
                        await websocket.send_json({"type": "pong"})
                        continue
                    batch = Batch.model_validate(data)
                    # Commit synchronous work off the event loop; only one batch per stream is in flight.
                    ack = await asyncio.to_thread(store.ingest, batch)
                    await websocket.send_json(ack)
                except (ValidationError, ValueError, StoreError) as error:
                    health["rejected_batches"] += 1
                    if batch is not None:
                        await asyncio.to_thread(store.reject, str(batch.session_id))
                    await websocket.send_json({"type": "error", "code": error.code if isinstance(error, StoreError) else "invalid_batch"})
                except sqlite3.Error:
                    health["storage_failures"] += 1
                    await websocket.send_json({"type": "error", "code": "storage_unavailable_no_ack"})
        except (WebSocketDisconnect, asyncio.TimeoutError):
            pass
        finally:
            health["active_streams"] -= 1

    dashboard = ROOT / "dashboard" / "dist"
    if dashboard.is_dir():
        app.mount("/", StaticFiles(directory=dashboard, html=True), name="dashboard")
    else:
        @app.get("/")
        def not_built():
            return {"detail": "Build dashboard with npm run build in dashboard/"}
    return app
