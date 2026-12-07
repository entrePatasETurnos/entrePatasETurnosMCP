"""Shared pieces for the API tools: registration from the inventory, path building, input types."""

from collections.abc import Callable
from typing import Annotated, Any, Literal, TypeVar
from urllib.parse import quote

import mcp_types as types
from mcp.server.mcpserver import MCPServer
from pydantic import Field

from entrepataseturnos_mcp.tools.inventory import BY_NAME, ToolSpec

F = TypeVar("F", bound=Callable[..., Any])

WHO_SUFFIX = {
    "anyone": "(anyone)",
    "own": "(owner or administrator)",
    "admin": "(administrator only)",
}


def api_tool(mcp: MCPServer, name: str, description: str, title: str) -> Callable[[F], F]:
    """Register a tool with the markers of its inventory row and a description that says who may use it."""
    spec = BY_NAME[name]
    annotations = types.ToolAnnotations(
        title=title,
        read_only_hint=spec.read_only,
        destructive_hint=spec.destructive,
        idempotent_hint=spec.idempotent,
        open_world_hint=False,
    )
    full_description = f"{description} {WHO_SUFFIX[spec.who]}"

    def decorate(fn: F) -> F:
        mcp.tool(name=name, title=title, description=full_description, annotations=annotations)(fn)
        return fn

    return decorate


def path(spec: ToolSpec, **values: Any) -> str:
    """The inventory path with its placeholders filled in (each value URL-encoded)."""
    return spec.path.format(**{key: quote(str(value), safe="") for key, value in values.items()})


# --- input types (research R8) -------------------------------------------------------------------

DATE_PATTERN = r"^\d{4}-\d{2}-\d{2}$"
DATETIME_PATTERN = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,9})?)?(Z|[+-]\d{2}:\d{2})$"
REASON_MAX = 1000  # BookingValidation.REASON_MAX, shared by stays and baths

Page = Annotated[int, Field(ge=0, description="Page number, starting at 0.")]
Size = Annotated[int, Field(ge=1, le=100, description="Items per page, 1 to 100.")]
PetId = Annotated[int, Field(ge=1, description="The pet's id.")]
BookingId = Annotated[int, Field(ge=1, description="The stay's id.")]
AppointmentId = Annotated[int, Field(ge=1, description="The bath appointment's id.")]
UserId = Annotated[int, Field(ge=1, description="The user account's id.")]


def date_field(description: str) -> Any:
    return Field(pattern=DATE_PATTERN, description=f"{description} Format YYYY-MM-DD.")


def datetime_field(description: str) -> Any:
    return Field(
        pattern=DATETIME_PATTERN,
        description=f"{description} ISO-8601 with offset, e.g. 2026-12-12T10:00:00-03:00.",
    )


Role = Literal["ADMINISTRATOR", "CLIENT"]
