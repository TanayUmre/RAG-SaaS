import logging
from time import perf_counter
from uuid import uuid4

from fastapi import HTTPException
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)


class ApiMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = uuid4().hex
        started = perf_counter()
        status = 500
        received = 0
        limit = 32 * 1024
        if scope["path"] == "/upload":
            limit = scope["app"].state.upload_limits.file_bytes + 64 * 1024

        async def tracked_send(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                if scope["path"].startswith(("/auth", "/upload", "/documents", "/ask")):
                    headers["Cache-Control"] = "no-store"
            await send(message)

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                raise HTTPException(413, "Request body exceeds the size limit.")
            return message

        try:
            length = Headers(scope=scope).get("content-length")
            if length is not None and (not length.isascii() or not length.isdecimal()):
                await JSONResponse({"detail": "Invalid Content-Length."}, status_code=400)(scope, receive, tracked_send)
            elif length is not None and (len(length) > 18 or int(length) > limit):
                await JSONResponse({"detail": "Request body exceeds the size limit."}, status_code=413)(
                    scope, receive, tracked_send,
                )
            else:
                await self.app(scope, limited_receive, tracked_send)
        finally:
            route = scope.get("route")
            logger.info(
                "request_id=%s method=%s route=%s status=%s elapsed_ms=%.1f",
                request_id, scope["method"], getattr(route, "path", "unmatched"), status,
                (perf_counter() - started) * 1000,
            )
