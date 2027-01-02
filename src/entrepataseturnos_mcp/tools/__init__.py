"""MCP tools, and the per-call logging every tool gets (spec 001 contracts/mcp-tools.md, spec 004 FR-017)."""

import logging
import time
from typing import Any

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.context import ServerRequestContext
from mcp.server.mcpserver import MCPServer

from entrepataseturnos_mcp.api_client import ApiClient, Outcome, outcome_holder
from entrepataseturnos_mcp.tools import accounts, baths, events, hello, memories, pets, platform, services, stays

tool_logger = logging.getLogger("entrepataseturnos_mcp.tools")

AREA_MODULES = (platform, services, pets, stays, baths, events, memories, accounts)


def register_tools(mcp: MCPServer, api: ApiClient | None = None) -> None:
    """`hello` always; the API tools (spec 004) when an API client is given."""
    hello.register(mcp)
    if api is None:
        return
    for module in AREA_MODULES:
        module.register(mcp, api)


def _is_error(result: Any) -> bool:
    if isinstance(result, dict):
        return bool(result.get("isError") or result.get("is_error"))
    return bool(getattr(result, "is_error", False) or getattr(result, "isError", False))


async def tool_call_logging(ctx: ServerRequestContext[Any, Any], call_next: Any) -> Any:
    """Server middleware: one log line per `tools/call` (name, outcome, duration, caller). No arguments.

    Outcome is what the API tool reported (ok, refused, unavailable, error); a tool that reports nothing,
    such as `hello` or an input that failed the schema, falls back to ok/error from the result.
    """
    if ctx.method != "tools/call":
        return await call_next(ctx)

    params = ctx.params if isinstance(ctx.params, dict) else {}
    name = params.get("name", "-")
    token = get_access_token()
    client = token.client_id if token else "-"
    holder: dict[str, Outcome] = {}
    reset = outcome_holder.set(holder)
    started = time.perf_counter()
    outcome: str = "error"
    try:
        result = await call_next(ctx)
        reported = holder.get("outcome")
        if reported is not None and not (reported == "ok" and _is_error(result)):
            outcome = reported
        else:
            outcome = "error" if _is_error(result) else "ok"
        return result
    finally:
        outcome_holder.reset(reset)
        tool_logger.info(
            "tool=%s outcome=%s duration_ms=%d client=%s",
            name,
            outcome,
            (time.perf_counter() - started) * 1000,
            client,
        )
