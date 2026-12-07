"""Platform and profile tools: info_get, profile_me (spec 004, contracts/mcp-tools.md)."""

from typing import Any

import mcp_types as types
from mcp.server.mcpserver import Context, MCPServer

from entrepataseturnos_mcp.api_client import ApiClient
from entrepataseturnos_mcp.tools.common import api_tool
from entrepataseturnos_mcp.tools.inventory import BY_NAME


def register(mcp: MCPServer, api: ApiClient) -> None:
    @api_tool(
        mcp,
        "info_get",
        "Show the booking service's version and build time. Use it to check the service is up.",
        title="Service info",
    )
    async def info_get(ctx: Context[Any, Any]) -> types.CallToolResult:
        return await api.call(ctx, "GET", BY_NAME["info_get"].path, needs_credential=False)

    @api_tool(
        mcp,
        "profile_me",
        "Show the signed-in person's profile: name, featured pet photo and upcoming stays and baths.",
        title="My profile",
    )
    async def profile_me(ctx: Context[Any, Any]) -> types.CallToolResult:
        return await api.call(ctx, "GET", BY_NAME["profile_me"].path)
