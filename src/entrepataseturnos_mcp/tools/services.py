"""The price list tool: services_list (spec 004, contracts/mcp-tools.md §Services)."""

from typing import Any

import mcp_types as types
from mcp.server.mcpserver import Context, MCPServer

from entrepataseturnos_mcp.api_client import ApiClient
from entrepataseturnos_mcp.tools.common import api_tool
from entrepataseturnos_mcp.tools.inventory import BY_NAME


def register(mcp: MCPServer, api: ApiClient) -> None:
    @api_tool(
        mcp,
        "services_list",
        "List the services on offer (daycare, grooming, hotel) with their prices, by dog size and coat where it "
        "matters. A null size or coat means any. Amounts are in centavos: 5500 is R$ 55,00.",
        title="Services and prices",
    )
    async def services_list(ctx: Context[Any, Any]) -> types.CallToolResult:
        return await api.call(ctx, "GET", BY_NAME["services_list"].path, needs_credential=False)
