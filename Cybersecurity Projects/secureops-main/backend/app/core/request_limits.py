from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


MAX_REQUEST_BYTES = 10_000_000


class RequestSizeLimitMiddleware:
    """Stop reading a request body once it passes the limit, whatever Content-Length says."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > MAX_REQUEST_BYTES:
                raise ValueError("Request body is too large")
            return message

        async def limited_send(message: Message) -> None:
            # FastAPI turns the error above into a vague 400, so answer 413 in its place.
            if received <= MAX_REQUEST_BYTES:
                await send(message)
            elif message["type"] == "http.response.start":
                await JSONResponse({"detail": "Request body is too large"}, status_code=413)(scope, receive, send)

        await self.app(scope, limited_receive, limited_send)


async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    """FastAPI's usual 422 without the rejected input, which may be huge, secret or impossible to encode."""
    detail = [{key: error[key] for key in ("type", "loc", "msg")} for error in exc.errors()]
    return JSONResponse({"detail": detail}, status_code=422)
