"""MCP tools, and the per-call logging every tool gets (contracts/mcp-tools.md)."""

import logging
import time
from typing import Any

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.context import ServerRequestContext
from mcp.server.mcpserver import MCPServer

from entrepataseturnos_mcp.tools import hello

tool_logger = logging.getLogger("entrepataseturnos_mcp.tools")


def register_tools(mcp: MCPServer) -> None:
    hello.register(mcp)


def _is_error(result: Any) -> bool:
    if isinstance(result, dict):
        return bool(result.get("isError") or result.get("is_error"))
    return bool(getattr(result, "is_error", False) or getattr(result, "isError", False))


async def tool_call_logging(ctx: ServerRequestContext[Any, Any], call_next: Any) -> Any:
    """Server middleware: one log line per `tools/call` (name, outcome, duration, caller). No arguments."""
    if ctx.method != "tools/call":
        return await call_next(ctx)

    params = ctx.params if isinstance(ctx.params, dict) else {}
    name = params.get("name", "-")
    token = get_access_token()
    client = token.client_id if token else "-"
    started = time.perf_counter()
    outcome = "error"
    try:
        result = await call_next(ctx)
        outcome = "error" if _is_error(result) else "ok"
        return result
    finally:
        tool_logger.info(
            "tool=%s outcome=%s duration_ms=%d client=%s",
            name,
            outcome,
            (time.perf_counter() - started) * 1000,
            client,
        )
