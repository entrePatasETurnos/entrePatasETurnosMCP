"""Logging to stdout (FR-015) and the refused-request logger (FR-023).

Rule for every log line in this package: never log header values, tokens or request bodies.
"""

import logging
import sys

from starlette.types import ASGIApp, Message, Receive, Scope, Send

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"

_ROUTED_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access", "mcp", "httpx")

refusal_logger = logging.getLogger("entrepataseturnos_mcp.refusals")


def configure_logging(level: str) -> None:
    """Send all logging to stdout, one line per event, at `level`."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(LOG_FORMAT))

    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)

    for name in _ROUTED_LOGGERS:
        logger = logging.getLogger(name)
        logger.handlers[:] = []
        logger.propagate = True
        logger.setLevel(level)
    # httpx logs every request URL at INFO; keep it quiet unless debugging.
    if logging.getLevelName(level) > logging.DEBUG:
        logging.getLogger("httpx").setLevel(logging.WARNING)


# Status -> reason category. 404 is only interesting on /mcp-like probes, but any unknown path is
# a refusal worth a line too (FR-018), so it is logged for every path.
_REFUSAL_REASONS = {
    401: "auth",
    403: "origin",
    404: "not_found",
    413: "too_large",
    421: "host",
    503: "too_many_sessions",
}


class RefusalLoggingMiddleware:
    """Outermost ASGI wrapper: logs one line for every refused HTTP request.

    Only the method, path, client address, status and a reason category are logged.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                status = int(message["status"])
                reason = _REFUSAL_REASONS.get(status)
                if reason is not None:
                    client = scope.get("client")
                    refusal_logger.warning(
                        "refused status=%d reason=%s client=%s method=%s path=%s",
                        status,
                        reason,
                        client[0] if client else "-",
                        scope.get("method", "-"),
                        scope.get("path", "-"),
                    )
            await send(message)

        await self.app(scope, receive, send_wrapper)
