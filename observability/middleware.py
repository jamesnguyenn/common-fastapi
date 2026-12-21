import logging
import time
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from observability.logging import session_id_var, trace_id_var

logger = logging.getLogger(__name__)

TRACE_HEADER = b"x-trace-id"
SESSION_HEADER = b"x-session-id"


class TraceMiddleware:
    """Pure ASGI middleware: set trace_id/session_id contextvars per request,
    echo X-Trace-Id in the response and log one access line."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope["headers"])
        trace_id = headers.get(TRACE_HEADER, b"").decode()[:64] or uuid.uuid4().hex
        session_id = headers.get(SESSION_HEADER, b"").decode()[:64] or None

        t_token = trace_id_var.set(trace_id)
        s_token = session_id_var.set(session_id)
        start = time.perf_counter()
        status = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message.setdefault("headers", []).append(
                    (TRACE_HEADER, trace_id.encode())
                )
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            logger.exception("unhandled error")
            raise
        finally:
            logger.info(
                "request completed",
                extra={
                    "duration_ms": round((time.perf_counter() - start) * 1000, 2),
                    "details": {
                        "method": scope["method"],
                        "path": scope["path"],
                        "status": status,
                    },
                },
            )
            trace_id_var.reset(t_token)
            session_id_var.reset(s_token)
