"""Stay (accommodation booking) tools (spec 004, contracts/mcp-tools.md §Stays; limits from BookingValidation)."""

from typing import Annotated, Any, Literal

import mcp_types as types
from mcp.server.mcpserver import Context, MCPServer
from pydantic import Field

from entrepataseturnos_mcp.api_client import ApiClient
from entrepataseturnos_mcp.tools.common import (
    REASON_MAX,
    BookingId,
    Page,
    Size,
    api_tool,
    date_field,
    datetime_field,
    path,
)
from entrepataseturnos_mcp.tools.inventory import BY_NAME

PetIds = Annotated[
    list[Annotated[int, Field(ge=1)]],
    Field(min_length=1, max_length=50, description="Ids of the pets staying, 1 to 50, each the person's own."),
]
CheckIn = Annotated[str, datetime_field("Check-in date and time, on the half-hour grid.")]
CheckOut = Annotated[str, datetime_field("Check-out date and time, on the half-hour grid.")]
Status = Annotated[
    Literal["registered", "approved", "denied", "completed", "cancelled"] | None,
    Field(description="Only stays in this status."),
]
Start = Annotated[str | None, datetime_field("Only stays from this moment on.")]
End = Annotated[str | None, datetime_field("Only stays up to this moment.")]
Pets = Annotated[int | None, Field(ge=1, le=50, description="How many pets will stay, 1 to 50 (default 1).")]
Reason = Annotated[str, Field(min_length=1, max_length=REASON_MAX, description="Why, in words the owner will read.")]
OptionalReason = Annotated[
    str | None,
    Field(
        min_length=1,
        max_length=REASON_MAX,
        description="Why it is cancelled. Required when an administrator cancels someone else's stay.",
    ),
]
ExcludeBooking = Annotated[
    int | None,
    Field(ge=1, description="When moving an existing stay, its id, so its own places count as free."),
]


def _list_query(status: str | None, start: str | None, end: str | None, page: int, size: int) -> dict[str, Any]:
    return {"status": status, "from": start, "to": end, "page": page, "size": size}


def register(mcp: MCPServer, api: ApiClient) -> None:
    @api_tool(
        mcp,
        "stays_create",
        "Book a stay for one or more of the person's pets. Check free dates and times first.",
        title="Book a stay",
    )
    async def stays_create(
        ctx: Context[Any, Any], pet_ids: PetIds, check_in: CheckIn, check_out: CheckOut
    ) -> types.CallToolResult:
        body = {"petIds": pet_ids, "checkIn": check_in, "checkOut": check_out}
        return await api.call(ctx, "POST", BY_NAME["stays_create"].path, body=body)

    @api_tool(mcp, "stays_get", "Show one stay with its status and history.", title="Stay details")
    async def stays_get(ctx: Context[Any, Any], id: BookingId) -> types.CallToolResult:
        return await api.call(ctx, "GET", path(BY_NAME["stays_get"], id=id))

    @api_tool(
        mcp,
        "stays_update",
        "Change a stay's pets, check-in or check-out. All three are required.",
        title="Change a stay",
    )
    async def stays_update(
        ctx: Context[Any, Any], id: BookingId, pet_ids: PetIds, check_in: CheckIn, check_out: CheckOut
    ) -> types.CallToolResult:
        body = {"petIds": pet_ids, "checkIn": check_in, "checkOut": check_out}
        return await api.call(ctx, "PUT", path(BY_NAME["stays_update"], id=id), body=body)

    @api_tool(mcp, "stays_delete", "Delete a stay.", title="Delete a stay")
    async def stays_delete(ctx: Context[Any, Any], id: BookingId) -> types.CallToolResult:
        return await api.call(ctx, "DELETE", path(BY_NAME["stays_delete"], id=id))

    @api_tool(
        mcp,
        "stays_list_mine",
        "List the signed-in person's stays, optionally by status and period.",
        title="My stays",
    )
    async def stays_list_mine(
        ctx: Context[Any, Any],
        status: Status = None,
        start: Start = None,
        end: End = None,
        page: Page = 0,
        size: Size = 20,
    ) -> types.CallToolResult:
        query = _list_query(status, start, end, page, size)
        return await api.call(ctx, "GET", BY_NAME["stays_list_mine"].path, query=query)

    @api_tool(
        mcp,
        "stays_list_all",
        "List every customer's stays by check-in, optionally by status and period.",
        title="All stays",
    )
    async def stays_list_all(
        ctx: Context[Any, Any],
        status: Status = None,
        start: Start = None,
        end: End = None,
        page: Page = 0,
        size: Size = 20,
    ) -> types.CallToolResult:
        query = _list_query(status, start, end, page, size)
        return await api.call(ctx, "GET", BY_NAME["stays_list_all"].path, query=query)

    @api_tool(
        mcp,
        "stays_availability",
        "Show free places per half hour in a period. Use stays_free_dates to choose dates.",
        title="Stay availability",
    )
    async def stays_availability(
        ctx: Context[Any, Any],
        start: Annotated[str, datetime_field("Start of the period.")],
        end: Annotated[str, datetime_field("End of the period.")],
    ) -> types.CallToolResult:
        query = {"from": start, "to": end}
        return await api.call(ctx, "GET", BY_NAME["stays_availability"].path, query=query)

    @api_tool(
        mcp,
        "stays_free_dates",
        "List the check-in dates with room for the pets for the given number of nights. Defaults: from today, 30 "
        "days, 1 pet, 1 night.",
        title="Free stay dates",
    )
    async def stays_free_dates(
        ctx: Context[Any, Any],
        start: Annotated[str | None, date_field("First check-in date to consider.")] = None,
        end: Annotated[str | None, date_field("Last check-in date to consider.")] = None,
        pets: Pets = None,
        nights: Annotated[int | None, Field(ge=1, le=90, description="Nights to stay, 1 to 90 (default 1).")] = None,
    ) -> types.CallToolResult:
        query = {"from": start, "to": end, "pets": pets, "nights": nights}
        return await api.call(ctx, "GET", BY_NAME["stays_free_dates"].path, query=query)

    @api_tool(
        mcp,
        "stays_check_in_times",
        "List the check-in times with room on a date.",
        title="Check-in times",
    )
    async def stays_check_in_times(
        ctx: Context[Any, Any],
        date: Annotated[str, date_field("The check-in date, today or later.")],
        pets: Pets = None,
        check_out: Annotated[str | None, datetime_field("The planned check-out, if already chosen.")] = None,
        booking_id: ExcludeBooking = None,
    ) -> types.CallToolResult:
        query = {"date": date, "pets": pets, "checkOut": check_out, "booking": booking_id}
        return await api.call(ctx, "GET", BY_NAME["stays_check_in_times"].path, query=query)

    @api_tool(
        mcp,
        "stays_check_out_times",
        "List the check-out dates and times with room after a chosen check-in.",
        title="Check-out times",
    )
    async def stays_check_out_times(
        ctx: Context[Any, Any],
        check_in: CheckIn,
        pets: Pets = None,
        until: Annotated[str | None, date_field("Last check-out date to consider.")] = None,
        booking_id: ExcludeBooking = None,
    ) -> types.CallToolResult:
        query = {"checkIn": check_in, "pets": pets, "to": until, "booking": booking_id}
        return await api.call(ctx, "GET", BY_NAME["stays_check_out_times"].path, query=query)

    @api_tool(
        mcp,
        "stays_cancel",
        "Cancel a registered or approved stay before check-in. It stays on record as cancelled. An administrator "
        "cancelling someone else's stay must give a reason.",
        title="Cancel a stay",
    )
    async def stays_cancel(
        ctx: Context[Any, Any], id: BookingId, reason: OptionalReason = None
    ) -> types.CallToolResult:
        body = None if reason is None else {"reason": reason}
        return await api.call(ctx, "PUT", path(BY_NAME["stays_cancel"], id=id), body=body)

    @api_tool(mcp, "stays_approve", "Approve a registered stay.", title="Approve a stay")
    async def stays_approve(ctx: Context[Any, Any], id: BookingId) -> types.CallToolResult:
        return await api.call(ctx, "PUT", path(BY_NAME["stays_approve"], id=id))

    @api_tool(mcp, "stays_deny", "Deny a registered stay, with a reason the owner will see.", title="Deny a stay")
    async def stays_deny(ctx: Context[Any, Any], id: BookingId, reason: Reason) -> types.CallToolResult:
        return await api.call(ctx, "PUT", path(BY_NAME["stays_deny"], id=id), body={"reason": reason})

    @api_tool(mcp, "stays_complete", "Mark an approved stay as completed.", title="Complete a stay")
    async def stays_complete(ctx: Context[Any, Any], id: BookingId) -> types.CallToolResult:
        return await api.call(ctx, "PUT", path(BY_NAME["stays_complete"], id=id))
