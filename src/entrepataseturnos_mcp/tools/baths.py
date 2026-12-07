"""Bath appointment tools (spec 004, contracts/mcp-tools.md §Baths)."""

from typing import Annotated, Any, Literal

import mcp_types as types
from mcp.server.mcpserver import Context, MCPServer
from pydantic import Field

from entrepataseturnos_mcp.api_client import ApiClient
from entrepataseturnos_mcp.tools.common import (
    REASON_MAX,
    AppointmentId,
    Page,
    PetId,
    Size,
    api_tool,
    date_field,
    datetime_field,
    path,
)
from entrepataseturnos_mcp.tools.inventory import BY_NAME

StartsAt = Annotated[str, datetime_field("Start of the bath: one of the slots returned by baths_availability.")]
Status = Annotated[
    Literal["registered", "approved", "denied", "completed"] | None,
    Field(description="Only appointments in this status."),
]
Start = Annotated[str | None, datetime_field("Only appointments from this moment on.")]
End = Annotated[str | None, datetime_field("Only appointments up to this moment.")]
Reason = Annotated[str, Field(min_length=1, max_length=REASON_MAX, description="Why, in words the owner will read.")]


def _list_query(status: str | None, start: str | None, end: str | None, page: int, size: int) -> dict[str, Any]:
    return {"status": status, "from": start, "to": end, "page": page, "size": size}


def register(mcp: MCPServer, api: ApiClient) -> None:
    @api_tool(
        mcp,
        "baths_create",
        "Book a bath for one of the person's pets at a free slot from baths_availability.",
        title="Book a bath",
    )
    async def baths_create(ctx: Context[Any, Any], pet_id: PetId, starts_at: StartsAt) -> types.CallToolResult:
        body = {"petId": pet_id, "startsAt": starts_at}
        return await api.call(ctx, "POST", BY_NAME["baths_create"].path, body=body)

    @api_tool(mcp, "baths_get", "Show one bath appointment with its status.", title="Bath details")
    async def baths_get(ctx: Context[Any, Any], id: AppointmentId) -> types.CallToolResult:
        return await api.call(ctx, "GET", path(BY_NAME["baths_get"], id=id))

    @api_tool(
        mcp,
        "baths_update",
        "Change a bath's pet or start time. Both are required.",
        title="Change a bath",
    )
    async def baths_update(
        ctx: Context[Any, Any], id: AppointmentId, pet_id: PetId, starts_at: StartsAt
    ) -> types.CallToolResult:
        body = {"petId": pet_id, "startsAt": starts_at}
        return await api.call(ctx, "PUT", path(BY_NAME["baths_update"], id=id), body=body)

    @api_tool(
        mcp,
        "baths_delete",
        "Delete a bath appointment. Baths have no cancel: deleting is how an owner withdraws one.",
        title="Delete a bath",
    )
    async def baths_delete(ctx: Context[Any, Any], id: AppointmentId) -> types.CallToolResult:
        return await api.call(ctx, "DELETE", path(BY_NAME["baths_delete"], id=id))

    @api_tool(
        mcp,
        "baths_list_mine",
        "List the signed-in person's bath appointments, optionally by status and period.",
        title="My baths",
    )
    async def baths_list_mine(
        ctx: Context[Any, Any],
        status: Status = None,
        start: Start = None,
        end: End = None,
        page: Page = 0,
        size: Size = 20,
    ) -> types.CallToolResult:
        query = _list_query(status, start, end, page, size)
        return await api.call(ctx, "GET", BY_NAME["baths_list_mine"].path, query=query)

    @api_tool(
        mcp,
        "baths_list_all",
        "List every customer's bath appointments, optionally by status and period.",
        title="All baths",
    )
    async def baths_list_all(
        ctx: Context[Any, Any],
        status: Status = None,
        start: Start = None,
        end: End = None,
        page: Page = 0,
        size: Size = 20,
    ) -> types.CallToolResult:
        query = _list_query(status, start, end, page, size)
        return await api.call(ctx, "GET", BY_NAME["baths_list_all"].path, query=query)

    @api_tool(
        mcp,
        "baths_availability",
        "List the bath slots and free places on a date.",
        title="Bath availability",
    )
    async def baths_availability(
        ctx: Context[Any, Any], date: Annotated[str, date_field("The day to check.")]
    ) -> types.CallToolResult:
        return await api.call(ctx, "GET", BY_NAME["baths_availability"].path, query={"date": date})

    @api_tool(mcp, "baths_approve", "Approve a registered bath appointment.", title="Approve a bath")
    async def baths_approve(ctx: Context[Any, Any], id: AppointmentId) -> types.CallToolResult:
        return await api.call(ctx, "PUT", path(BY_NAME["baths_approve"], id=id))

    @api_tool(
        mcp, "baths_deny", "Deny a registered bath appointment, with a reason the owner will see.", title="Deny a bath"
    )
    async def baths_deny(ctx: Context[Any, Any], id: AppointmentId, reason: Reason) -> types.CallToolResult:
        return await api.call(ctx, "PUT", path(BY_NAME["baths_deny"], id=id), body={"reason": reason})

    @api_tool(mcp, "baths_complete", "Mark an approved bath appointment as completed.", title="Complete a bath")
    async def baths_complete(ctx: Context[Any, Any], id: AppointmentId) -> types.CallToolResult:
        return await api.call(ctx, "PUT", path(BY_NAME["baths_complete"], id=id))
