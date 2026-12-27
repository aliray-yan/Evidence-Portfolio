"""Request guard: size limit before the body is read, and a safe 500."""

from __future__ import annotations

import logging

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import settings

logger = logging.getLogger("skinvision")

# Room for the multipart boundaries and headers around the file itself.
_MULTIPART_OVERHEAD = 64 * 1024


class RequestGuard:
    """Sits inside CORSMiddleware, so these error responses carry CORS
    headers. Without them the browser hides the response and the frontend
    can only report "can't reach the server"."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        if scope["method"] == "POST":
            length = dict(scope["headers"]).get(b"content-length", b"").decode("latin-1")
            if not length.isdigit():
                await _error(411, "length_required", "The upload must state its size.")(scope, receive, send)
                return
            if int(length) > settings.max_upload_size_bytes + _MULTIPART_OVERHEAD:
                limit = settings.max_upload_size_bytes // (1024 * 1024)
                await _error(413, "file_too_large", f"File exceeds the {limit} MB limit.")(scope, receive, send)
                return

        started = False

        async def tracked_send(message: Message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, receive, tracked_send)
        except Exception:
            # PRD rule 14: never expose backend stack traces to users.
            logger.exception("Unhandled error while processing %s", scope["path"])
            if started:
                raise
            await _error(
                500,
                "internal_error",
                "Something went wrong while analyzing your image. Please try again.",
            )(scope, receive, send)


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error_code": code, "message": message})
