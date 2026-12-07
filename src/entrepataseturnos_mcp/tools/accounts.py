"""Account and role tools (spec 004, contracts/mcp-tools.md §Events, accounts and roles)."""

from typing import Annotated, Any, Literal
from uuid import UUID

import mcp_types as types
from mcp.server.mcpserver import Context, MCPServer
from pydantic import Field

from entrepataseturnos_mcp.api_client import ApiClient, failure
from entrepataseturnos_mcp.tools.common import Page, Role, Size, UserId, api_tool, path
from entrepataseturnos_mcp.tools.inventory import BY_NAME

AccountStatus = Literal["ACTIVE", "PENDING_EMAIL_VERIFICATION", "DISABLED"]


def register(mcp: MCPServer, api: ApiClient) -> None:
    @api_tool(
        mcp,
        "accounts_list",
        "List user accounts in alphabetical order, optionally by role and status.",
        title="User accounts",
    )
    async def accounts_list(
        ctx: Context[Any, Any],
        role: Annotated[Role | None, Field(description="Only accounts with this role.")] = None,
        status: Annotated[AccountStatus | None, Field(description="Only accounts in this status.")] = None,
        page: Page = 0,
        size: Size = 20,
    ) -> types.CallToolResult:
        query = {"role": role, "status": status, "page": page, "size": size}
        return await api.call(ctx, "GET", BY_NAME["accounts_list"].path, query=query)

    @api_tool(mcp, "accounts_get", "Show one user account.", title="Account details")
    async def accounts_get(ctx: Context[Any, Any], user_id: UserId) -> types.CallToolResult:
        return await api.call(ctx, "GET", path(BY_NAME["accounts_get"], user_id=user_id))

    @api_tool(
        mcp,
        "accounts_edit",
        "Change a user account's name, role, or both. Give at least one; only the fields given change.",
        title="Edit an account",
    )
    async def accounts_edit(
        ctx: Context[Any, Any],
        user_id: UserId,
        name: Annotated[
            str | None,
            Field(min_length=1, max_length=255, pattern=r"\S", description="The new name, up to 255 characters."),
        ] = None,
        role: Annotated[Role | None, Field(description="The new role.")] = None,
    ) -> types.CallToolResult:
        body: dict[str, Any] = {}
        if name is not None:
            body["name"] = name
        if role is not None:
            body["role"] = role
        if not body:
            return failure("invalid_input", message="Informe o nome ou o perfil.")
        return await api.call(ctx, "PATCH", path(BY_NAME["accounts_edit"], user_id=user_id), body=body)

    @api_tool(
        mcp,
        "accounts_registration_get",
        "Show a user account's registration record: email, status, role, and when it was created "
        "and its email verified.",
        title="Account registration",
    )
    async def accounts_registration_get(ctx: Context[Any, Any], user_id: UserId) -> types.CallToolResult:
        return await api.call(ctx, "GET", path(BY_NAME["accounts_registration_get"], user_id=user_id))

    @api_tool(
        mcp,
        "roles_change",
        "Change a user's role. It takes effect immediately; read the result with roles_change_get.",
        title="Change a role",
    )
    async def roles_change(
        ctx: Context[Any, Any], user_id: UserId, role: Annotated[Role, Field(description="The new role.")]
    ) -> types.CallToolResult:
        return await api.call(ctx, "PUT", path(BY_NAME["roles_change"], user_id=user_id), body={"role": role})

    @api_tool(mcp, "roles_change_get", "Show the result of a role change.", title="Role change result")
    async def roles_change_get(
        ctx: Context[Any, Any],
        role_change_id: Annotated[UUID, Field(description="The role change's id, a UUID.")],
    ) -> types.CallToolResult:
        return await api.call(ctx, "GET", path(BY_NAME["roles_change_get"], role_change_id=role_change_id))
