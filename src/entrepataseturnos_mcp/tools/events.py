"""The daily events tool (spec 004, contracts/mcp-tools.md §Events)."""

from typing import Annotated, Any

import mcp_types as types
from mcp.server.mcpserver import Context, MCPServer

from entrepataseturnos_mcp.api_client import ApiClient
from entrepataseturnos_mcp.tools.common import api_tool, date_field
from entrepataseturnos_mcp.tools.inventory import BY_NAME


def register(mcp: MCPServer, api: ApiClient) -> None:
    @api_tool(
        mcp,
        "events_day",
        "Show one business day's approved and completed stays and baths, grouped by pet.",
        title="Events of the day",
    )
    async def events_day(
        ctx: Context[Any, Any], date: Annotated[str, date_field("The business day.")]
    ) -> types.CallToolResult:
        return await api.call(ctx, "GET", BY_NAME["events_day"].path, query={"date": date})
