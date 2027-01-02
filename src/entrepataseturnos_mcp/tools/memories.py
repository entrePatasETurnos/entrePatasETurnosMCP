"""Memory tools: what the assistant remembers about a person between conversations (contracts/mcp-tools.md §Memories).

There is no account input: the API takes the person from the forwarded token. The limits are the API's.
"""

from typing import Annotated, Any, Literal

import mcp_types as types
from mcp.server.mcpserver import Context, MCPServer
from pydantic import Field

from entrepataseturnos_mcp.api_client import ApiClient
from entrepataseturnos_mcp.tools.common import api_tool, path
from entrepataseturnos_mcp.tools.inventory import BY_NAME

MemoryId = Annotated[int, Field(ge=1, description="The memory's id, from memories_list_mine.")]
Content = Annotated[
    str,
    Field(
        min_length=1,
        max_length=300,
        pattern=r"^[^\r\n]+$",
        description="One fact, in one short sentence in Portuguese, 1 to 300 characters, e.g. 'Tem medo de secador'.",
    ),
]
Category = Annotated[
    Literal["preference", "care", "behavior", "other"],
    Field(
        description="preference: what the person likes, such as times. care: how to look after the pet. "
        "behavior: how the pet acts. other: anything else."
    ),
]
AboutPet = Annotated[
    int | None, Field(ge=1, description="The id of the pet the fact is about. Leave out when it is about the person.")
]


def register(mcp: MCPServer, api: ApiClient) -> None:
    @api_tool(
        mcp,
        "memories_list_mine",
        "List what is remembered about the signed-in person and their pets, oldest first.",
        title="My memories",
    )
    async def memories_list_mine(ctx: Context[Any, Any]) -> types.CallToolResult:
        return await api.call(ctx, "GET", BY_NAME["memories_list_mine"].path)

    @api_tool(
        mcp,
        "memory_save",
        "Remember one lasting fact the person stated about themselves or one of their pets, for future conversations. "
        "Save only what they said, never a guess. Do not save what other tools already know (prices, stays, baths, "
        "pet details), what matters only today, or passwords, documents and payment data. If a similar memory "
        "exists, use memory_update instead.",
        title="Remember a fact",
    )
    async def memory_save(
        ctx: Context[Any, Any], content: Content, category: Category, pet_id: AboutPet = None
    ) -> types.CallToolResult:
        body: dict[str, Any] = {"content": content, "category": category}
        if pet_id is not None:
            body["petId"] = pet_id
        return await api.call(ctx, "POST", BY_NAME["memory_save"].path, body=body)

    @api_tool(
        mcp,
        "memory_update",
        "Replace the text of a memory when the fact changed. It stays about the same pet or person.",
        title="Change a memory",
    )
    async def memory_update(ctx: Context[Any, Any], id: MemoryId, content: Content) -> types.CallToolResult:
        return await api.call(ctx, "PUT", path(BY_NAME["memory_update"], id=id), body={"content": content})

    @api_tool(
        mcp,
        "memory_delete",
        "Forget a memory, when the fact is no longer true or the person asks to forget it.",
        title="Forget a memory",
    )
    async def memory_delete(ctx: Context[Any, Any], id: MemoryId) -> types.CallToolResult:
        return await api.call(ctx, "DELETE", path(BY_NAME["memory_delete"], id=id))
