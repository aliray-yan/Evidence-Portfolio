"""
Module: api.server
Purpose: FastAPI REST API server for IHADRS.
         Also serves the web dashboard (HTML/CSS/JS) at /
Owner: api
"""

from __future__ import annotations

import asyncio
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlsplit

from loguru import logger

from ihadrs.api.token import TOKEN_FILE_NAME, resolve_token
from ihadrs.constants import API_PREFIX, API_TOKEN_HEADER, APP_NAME, APP_VERSION
from ihadrs.core.config import IHADRSConfig
from ihadrs.exceptions import (
    APIError,
    ActionNotFoundError,
    InvalidTargetError,
    ProtectedTargetError,
    RateLimitError,
)


# =============================================================================
# PATHS
# =============================================================================

_WEB_DIR      = Path(__file__).parent.parent / "web"
_STATIC_DIR   = _WEB_DIR / "static"
_TEMPLATE_DIR = _WEB_DIR / "templates"

# How long the one-time code that opens the dashboard is valid
_LAUNCH_CODE_SECONDS = 60


# =============================================================================
# PYDANTIC SCHEMAS
# =============================================================================

try:
    from pydantic import BaseModel, Field

    class FalsePositiveRequest(BaseModel):
        reason: str = Field(default="", max_length=500)
        marked_by: str = Field(default="api_user", max_length=100)

    class ResponseExecuteRequest(BaseModel):
        action_type: str = Field(max_length=64)
        target: str = Field(max_length=1024)
        threat_id: Optional[str] = Field(default=None, max_length=64)
        params: dict = Field(default_factory=dict)

    class DashboardSessionRequest(BaseModel):
        code: str = Field(max_length=128)

    class SecureOpsSettingsRequest(BaseModel):
        enabled: Optional[bool] = None
        api_base_url: Optional[str] = Field(default=None, max_length=500)
        ingest_key: Optional[str] = Field(default=None, max_length=4096)
        allow_http_lab: Optional[bool] = None

    class SecureOpsTestRequest(BaseModel):
        api_base_url: Optional[str] = Field(default=None, max_length=500)
        ingest_key: Optional[str] = Field(default=None, max_length=4096)
        allow_http_lab: Optional[bool] = None

    _SCHEMAS_AVAILABLE = True
except ImportError:
    _SCHEMAS_AVAILABLE = False


# =============================================================================
# RATE LIMITER
# =============================================================================

class _RateLimiter:
    def __init__(self, requests_per_window: int, window_seconds: int) -> None:
        self._limit = requests_per_window
        self._window = window_seconds
        self._buckets: dict[str, list[float]] = {}

    def check(self, client_id: str) -> None:
        now = time.time()
        cutoff = now - self._window
        times = [t for t in self._buckets.get(client_id, []) if t > cutoff]
        if len(times) >= self._limit:
            retry_after = int(self._window - (now - times[0]))
            raise RateLimitError(
                limit=self._limit,
                window_seconds=self._window,
                retry_after_seconds=max(1, retry_after),
            )
        times.append(now)
        self._buckets[client_id] = times


# =============================================================================
# API SERVER
# =============================================================================

class APIServer:
    def __init__(self, config: IHADRSConfig) -> None:
        self._config = config
        self._app: Optional[Any] = None
        self._server: Optional[Any] = None
        self._thread: Optional[threading.Thread] = None
        self._rate_limiter = _RateLimiter(
            requests_per_window=config.api.rate_limit_requests,
            window_seconds=config.api.rate_limit_window_seconds,
        )
        self._token = resolve_token(config)
        self._started_at = time.monotonic()
        self._launch_codes: dict[str, float] = {}  # code -> expiry time
        self._log = logger.bind(component="APIServer")

        # Injected by the orchestrator
        self.event_store: Optional[Any] = None
        self.detection_engine: Optional[Any] = None
        self.responder: Optional[Any] = None
        self.monitors: list[Any] = []
        self.failed_monitors: dict[str, str] = {}  # name -> why it did not start
        self.secureops_exporter: Optional[Any] = None

    async def _monitor_health(self) -> list[dict]:
        """Every monitor that should be running, including those that failed."""
        problems = dict(self.failed_monitors)
        health = []
        for mon in self.monitors:
            try:
                health.append(await mon.health_check())
            except Exception as exc:
                self._log.error("Health check of {n} failed: {exc}", n=mon.name, exc=exc)
                problems[mon.name] = "Health check failed"
        return health + [
            {"name": name, "status": "failed", "running": False, "issues": [reason]}
            for name, reason in problems.items()
        ]

    @staticmethod
    def _protection(monitors: list[dict], active_rules: int) -> dict:
        """What the dashboards may claim about protection."""
        working = sum(1 for m in monitors if m["running"] and m["status"] == "healthy")
        if not any(m["running"] for m in monitors):
            return {"state": "unprotected", "summary": "Not protected: no monitors working"}
        if not active_rules:
            return {"state": "unprotected", "summary": "Not protected: no detection rules active"}
        if working < len(monitors):
            return {
                "state": "partial",
                "summary": f"Partly protected: {working} of {len(monitors)} monitors working",
            }
        return {"state": "protected", "summary": "Protected"}

    async def start(self) -> None:
        self._app = self._build_app()

        import uvicorn
        uvicorn_config = uvicorn.Config(
            app=self._app,
            host=self._config.api.host,
            port=self._config.api.port,
            log_level="warning",
            access_log=False,
        )
        self._server = uvicorn.Server(uvicorn_config)
        self._thread = threading.Thread(
            target=self._run_server,
            name="ihadrs-api-server",
            daemon=True,
        )
        self._thread.start()
        await asyncio.sleep(0.8)
        self._log.info(
            "IHADRS running at http://{host}:{port}  (dashboard: http://{host}:{port}/)",
            host=self._config.api.host,
            port=self._config.api.port,
        )
        print(f"\n🛡️  IHADRS Dashboard → http://{self._config.api.host}:{self._config.api.port}/")
        if not self._config.api.token:
            print(f"   API token file: {Path(self._config.app.data_dir) / TOKEN_FILE_NAME}\n")

    def _run_server(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(self._server.serve())

    async def stop(self) -> None:
        if self._server:
            self._server.should_exit = True
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=5.0)
        self._log.info("API server stopped.")

    # =========================================================================
    # App Builder
    # =========================================================================

    def _allowed_origins_and_hosts(self) -> tuple[set[str], set[str]]:
        """
        The dashboard's own addresses, plus origins named in cors_origins.

        The host check stops DNS rebinding, where a website points its own
        name at 127.0.0.1 to look like the local dashboard.
        """
        hosts = {"127.0.0.1", "localhost", "::1"}
        if self._config.api.host not in ("0.0.0.0", "::"):
            hosts.add(self._config.api.host.lower())
        port = self._config.api.port
        origins = {
            f"http://[{h}]:{port}" if ":" in h else f"http://{h}:{port}" for h in hosts
        }
        for origin in self._config.api.cors_origins:
            if origin == "*":
                self._log.warning("cors_origins: '*' is ignored. Name each origin instead.")
                continue
            origins.add(origin.rstrip("/").lower())
            hosts.add(urlsplit(origin).hostname or "")
        hosts.discard("")
        return origins, hosts

    def _build_app(self) -> Any:
        from fastapi import FastAPI, HTTPException, Query, Request
        from fastapi.middleware.cors import CORSMiddleware
        from fastapi.responses import FileResponse, JSONResponse
        from fastapi.staticfiles import StaticFiles
        from starlette.middleware.base import BaseHTTPMiddleware

        app = FastAPI(
            title=f"{APP_NAME} API",
            description="Intelligent Host-Based Attack Detection and Response System",
            version=APP_VERSION,
            docs_url="/api/docs",
            redoc_url="/api/redoc",
            openapi_url="/api/openapi.json",
        )

        allowed_origins, allowed_hosts = self._allowed_origins_and_hosts()

        # ── Auth + Rate Limit Middleware ───────────────────────────────────
        _token_ref = self._token
        _rate_ref  = self._rate_limiter

        class _AuthRateMiddleware(BaseHTTPMiddleware):
            async def dispatch(self, request: Request, call_next):
                path = request.url.path

                # Only this computer's own dashboard may talk to us
                try:
                    hostname = urlsplit("//" + request.headers.get("host", "")).hostname
                except ValueError:
                    hostname = None
                if hostname not in allowed_hosts:
                    return JSONResponse(
                        status_code=400, content={"detail": "Invalid Host header"}
                    )
                origin = request.headers.get("origin")
                if origin is not None and origin not in allowed_origins:
                    return JSONResponse(
                        status_code=403, content={"detail": "Origin not allowed"}
                    )

                # Public paths — no auth needed
                public = {
                    "/", "/healthz", "/api/docs", "/api/redoc",
                    "/api/openapi.json", "/docs/oauth2-redirect",
                    "/dashboard/session",  # Needs a one-time code instead
                }
                if path in public:
                    return await call_next(request)

                # Static files — no auth needed
                if path.startswith("/static"):
                    return await call_next(request)

                # API routes — require token
                if path.startswith("/api/v1"):
                    token = (
                        request.headers.get(API_TOKEN_HEADER)
                        or request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
                    )
                    if not secrets.compare_digest(token.encode(), _token_ref.encode()):
                        return JSONResponse(
                            status_code=401,
                            content={"detail": "Invalid or missing API token"},
                        )

                # Rate limit
                if path.startswith("/api/v1"):
                    client_ip = request.client.host if request.client else "unknown"
                    try:
                        _rate_ref.check(client_ip)
                    except RateLimitError as exc:
                        return JSONResponse(
                            status_code=429,
                            content={"detail": str(exc)},
                            headers={"Retry-After": str(exc.retry_after_seconds)},
                        )

                return await call_next(request)

        app.add_middleware(_AuthRateMiddleware)

        # ── CORS ──────────────────────────────────────────────────────────
        # Added last, so it runs first and can answer preflight requests,
        # which never carry a token.
        app.add_middleware(
            CORSMiddleware,
            allow_origins=sorted(allowed_origins),
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type", "Authorization", API_TOKEN_HEADER],
        )

        # ── Web Dashboard ──────────────────────────────────────────────────
        # Serve CSS / JS
        if _STATIC_DIR.exists():
            app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")
        else:
            self._log.warning("Static dir not found: {p}", p=_STATIC_DIR)

        @app.get("/", include_in_schema=False)
        async def serve_dashboard():
            dash = _TEMPLATE_DIR / "dashboard.html"
            if dash.exists():
                return FileResponse(str(dash))
            # Fallback inline page if template missing
            html = """<!DOCTYPE html><html><body style="background:#0d0d1a;color:#e0e0e0;
            font-family:sans-serif;display:flex;align-items:center;justify-content:center;
            height:100vh;flex-direction:column">
            <h1>&#128737;&#65039; IHADRS is running</h1>
            <p>Dashboard template not found at: {path}</p>
            <p>API docs: <a href="/api/docs" style="color:#e94560">/api/docs</a></p>
            </body></html>""".format(path=dash)
            from fastapi.responses import HTMLResponse
            return HTMLResponse(html)

        # ── Opening the dashboard without typing the token ─────────────────
        # The launcher reads the token file, gets a code and opens /#code=...
        # A used code is worthless, so it may appear in process lists and logs.
        @app.post(f"{API_PREFIX}/dashboard/code", tags=["system"])
        async def create_launch_code() -> dict:
            now = time.monotonic()
            self._launch_codes = {c: t for c, t in self._launch_codes.items() if t > now}
            code = secrets.token_urlsafe(32)
            self._launch_codes[code] = now + _LAUNCH_CODE_SECONDS
            return {"code": code}

        @app.post("/dashboard/session", include_in_schema=False)
        async def redeem_launch_code(body: DashboardSessionRequest) -> dict:
            if self._launch_codes.pop(body.code, 0.0) <= time.monotonic():
                raise HTTPException(status_code=401, detail="Code is invalid or expired")
            return {"token": self._token}

        # ── Health probe ───────────────────────────────────────────────────
        @app.get("/healthz", tags=["health"])
        async def healthz() -> dict:
            return {"status": "ok", "version": APP_VERSION, "name": APP_NAME}

        # An empty list means "nothing found", so a failure must never look like one
        def require(component: Any, name: str) -> Any:
            if component is None:
                raise HTTPException(status_code=503, detail=f"{name} not available")
            return component

        def failed(action: str, exc: Exception) -> HTTPException:
            self._log.error("Could not {action}: {exc}", action=action, exc=exc)
            return HTTPException(status_code=500, detail=f"Could not {action}")

        # ── GET /api/v1/status ─────────────────────────────────────────────
        @app.get(f"{API_PREFIX}/status", tags=["system"])
        async def get_status() -> dict:
            monitor_statuses = await self._monitor_health()
            detection_stats = {}
            if self.detection_engine:
                try:
                    detection_stats = self.detection_engine.get_metrics()
                    detection_stats["rule_count"] = self.detection_engine.rule_count
                    detection_stats["rule_total"] = len(self.detection_engine._rule_evaluator._all_rules)
                except Exception as exc:
                    self._log.error("Could not read detection status: {exc}", exc=exc)
            return {
                "version": APP_VERSION,
                "status": "running",
                "uptime_seconds": round(time.monotonic() - self._started_at, 1),
                "protection": self._protection(monitor_statuses, detection_stats.get("rule_count", 0)),
                "monitors": monitor_statuses,
                "detection": detection_stats,
            }

        # ── GET /api/v1/events ─────────────────────────────────────────────
        @app.get(f"{API_PREFIX}/events", tags=["events"])
        async def get_events(
            limit: int = Query(default=50, ge=1, le=500),
            offset: int = Query(default=0, ge=0),
            event_type: Optional[str] = Query(default=None),
            severity: Optional[str] = Query(default=None),
        ) -> dict:
            store = require(self.event_store, "Event store")
            try:
                events = await store.get_events(
                    limit=limit, offset=offset,
                    event_type=event_type, severity=severity,
                )
            except Exception as exc:
                raise failed("read events", exc)
            return {"events": events, "offset": offset, "limit": limit}

        # ── GET /api/v1/threats ────────────────────────────────────────────
        @app.get(f"{API_PREFIX}/threats", tags=["threats"])
        async def get_threats(
            limit: int = Query(default=50, ge=1, le=500),
            offset: int = Query(default=0, ge=0),
            severity: Optional[str] = Query(default=None),
            attack_category: Optional[str] = Query(default=None),
            include_fp: bool = Query(default=False),
        ) -> dict:
            store = require(self.event_store, "Event store")
            try:
                threats = await store.get_threats(
                    limit=limit, offset=offset,
                    severity=severity, attack_category=attack_category,
                    include_false_positives=include_fp,
                )
            except Exception as exc:
                raise failed("read threats", exc)
            return {"threats": threats, "offset": offset, "limit": limit}

        # ── GET /api/v1/threats/{threat_id} ───────────────────────────────
        @app.get(f"{API_PREFIX}/threats/{{threat_id}}", tags=["threats"])
        async def get_threat(threat_id: str) -> dict:
            if self.event_store is None:
                raise HTTPException(status_code=503, detail="Event store not available")
            try:
                threat = await self.event_store.get_threat_by_id(threat_id)
            except Exception as exc:
                raise failed("read the threat", exc)
            if not threat:
                raise HTTPException(status_code=404, detail=f"Threat '{threat_id}' not found")
            return threat

        # ── POST /api/v1/threats/{threat_id}/fp ───────────────────────────
        @app.post(f"{API_PREFIX}/threats/{{threat_id}}/fp", tags=["threats"])
        async def mark_false_positive(threat_id: str, body: FalsePositiveRequest) -> dict:
            if self.event_store is None:
                raise HTTPException(status_code=503, detail="Event store not available")
            try:
                await self.event_store.mark_false_positive(
                    threat_id=threat_id, marked_by=body.marked_by, reason=body.reason,
                )
            except Exception as exc:
                raise HTTPException(status_code=500, detail=str(exc))
            return {"success": True, "threat_id": threat_id}

        # ── GET /api/v1/stats ──────────────────────────────────────────────
        @app.get(f"{API_PREFIX}/stats", tags=["system"])
        async def get_stats(hours: int = Query(default=24, ge=1, le=168)) -> dict:
            store = require(self.event_store, "Event store")
            try:
                return await store.get_threat_stats(since_hours=hours)
            except Exception as exc:
                raise failed("read threat statistics", exc)

        # ── GET /api/v1/rules ──────────────────────────────────────────────
        @app.get(f"{API_PREFIX}/rules", tags=["detection"])
        async def get_rules() -> dict:
            evaluator = require(getattr(self.detection_engine, "_rule_evaluator", None), "Detection engine")
            active = {rule.rule_id for rule in evaluator._active_rules}
            rules = [
                {
                    "rule_id": rule.rule_id,
                    "name": rule.name,
                    "severity": rule.severity.value,
                    # Rules can be turned off in rules.yaml or in settings.yaml
                    "enabled": rule.rule_id in active,
                    "mitre_techniques": rule.mitre.techniques,
                    "attack_category": rule.attack_category.value,
                }
                for rule in evaluator._all_rules
            ]
            return {"rules": rules, "total": len(rules), "active": len(active)}

        # SecureOps SOC export status/settings/test routes
        @app.get(f"{API_PREFIX}/secureops/status", tags=["secureops"])
        async def get_secureops_status() -> dict:
            if self.secureops_exporter is None:
                return {
                    "enabled": False,
                    "configured": False,
                    "queue_depth": 0,
                    "critical_high_queued": 0,
                    "permanent_errors": 0,
                    "bad_ingest_key": False,
                    "last_successful_upload": None,
                    "last_error": "SecureOps exporter is not initialized.",
                }
            return self.secureops_exporter.get_status()

        @app.get(f"{API_PREFIX}/secureops/settings", tags=["secureops"])
        async def get_secureops_settings() -> dict:
            if self.secureops_exporter is None:
                raise HTTPException(status_code=503, detail="SecureOps exporter not available")
            return self.secureops_exporter.get_settings()

        @app.post(f"{API_PREFIX}/secureops/settings", tags=["secureops"])
        async def update_secureops_settings(body: SecureOpsSettingsRequest) -> dict:
            if self.secureops_exporter is None:
                raise HTTPException(status_code=503, detail="SecureOps exporter not available")
            try:
                return self.secureops_exporter.update_settings(
                    enabled=body.enabled,
                    api_base_url=body.api_base_url,
                    ingest_key=body.ingest_key if body.ingest_key else None,
                    allow_http_lab=body.allow_http_lab,
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))
            except RuntimeError as exc:
                raise HTTPException(status_code=500, detail=str(exc))

        @app.post(f"{API_PREFIX}/secureops/test", tags=["secureops"])
        async def test_secureops_connection(body: SecureOpsTestRequest) -> dict:
            if self.secureops_exporter is None:
                raise HTTPException(status_code=503, detail="SecureOps exporter not available")
            try:
                result = self.secureops_exporter.test_connection(
                    api_base_url=body.api_base_url,
                    ingest_key=body.ingest_key if body.ingest_key else None,
                    allow_http_lab=body.allow_http_lab,
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))
            except RuntimeError as exc:
                raise HTTPException(status_code=500, detail=str(exc))

            if not result.get("success"):
                status_code = int(result.get("status_code") or 502)
                if status_code == 401:
                    raise HTTPException(status_code=401, detail=result.get("error", "Bad ingest key"))
            return result

        def _get_responder() -> Any:
            if self.responder is None:
                raise HTTPException(status_code=503, detail="Response engine not available")
            return self.responder

        def _result_dict(result: Any) -> dict:
            return {
                "success": result.success,
                "action_type": result.action_type,
                "target": result.target,
                "message": result.result_message,
                "detail": result.error_message,
                "audited": result.audited,
            }

        # ── POST /api/v1/response/execute ──────────────────────────────────
        @app.post(f"{API_PREFIX}/response/execute", tags=["response"])
        def execute_response(body: ResponseExecuteRequest) -> Any:
            responder = _get_responder()
            try:
                result = asyncio.run(responder.execute_action(
                    action_type=body.action_type,
                    target=body.target,
                    params=body.params,
                    threat_id=body.threat_id or "",
                ))
            except ProtectedTargetError as exc:
                raise HTTPException(status_code=403, detail=str(exc))
            except (ActionNotFoundError, InvalidTargetError) as exc:
                raise HTTPException(status_code=400, detail=str(exc))
            return JSONResponse(
                status_code=200 if result.success else 500,
                content=_result_dict(result),
            )

        # ── Approval of waiting responses (semi_auto mode) ─────────────────
        @app.get(f"{API_PREFIX}/response/pending", tags=["response"])
        def get_pending_responses() -> dict:
            if self.responder is None:
                raise HTTPException(status_code=503, detail="Response engine not available")
            return {"pending": self.responder.list_pending()}

        @app.post(f"{API_PREFIX}/response/{{threat_id}}/approve", tags=["response"])
        def approve_response(threat_id: str) -> Any:
            results = asyncio.run(_get_responder().approve(threat_id))
            if results is None:
                raise HTTPException(status_code=404, detail="No response is waiting for this threat")
            success = all(r.success for r in results)
            return JSONResponse(
                status_code=200 if success else 500,
                content={
                    "success": success,
                    "threat_id": threat_id,
                    "results": [_result_dict(r) for r in results],
                },
            )

        @app.post(f"{API_PREFIX}/response/{{threat_id}}/reject", tags=["response"])
        def reject_response(threat_id: str) -> dict:
            if not _get_responder().reject(threat_id):
                raise HTTPException(status_code=404, detail="No response is waiting for this threat")
            return {"success": True, "threat_id": threat_id}

        return app