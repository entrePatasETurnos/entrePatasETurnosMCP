"""Pet and pet-photo tools (spec 004, contracts/mcp-tools.md §Pets; limits from the API's PetValidation)."""

import base64
import binascii
from typing import Annotated, Any, Literal

import mcp_types as types
from mcp.server.mcpserver import Context, MCPServer
from pydantic import Field

from entrepataseturnos_mcp.api_client import ApiClient, failure, success
from entrepataseturnos_mcp.tools.common import Page, PetId, Size, api_tool, path
from entrepataseturnos_mcp.tools.inventory import BY_NAME

PetName = Annotated[str, Field(min_length=1, max_length=100, description="The pet's name, 1 to 100 characters.")]
Gender = Annotated[Literal["MALE", "FEMALE"], Field(description="The pet's sex: MALE or FEMALE.")]
Species = Annotated[Literal["DOG", "CAT"], Field(description="The pet's species: DOG or CAT.")]
Age = Annotated[int, Field(ge=0, le=40, description="The pet's age in whole years, 0 to 40.")]
PhotoId = Annotated[int, Field(ge=1, description="The photo's id.")]
PhotoData = Annotated[
    str,
    Field(
        min_length=1,
        pattern=r"^(data:image/(jpeg|png|webp);base64,)?[A-Za-z0-9+/=\s]+$",
        description="The image as a data URL (data:image/jpeg|png|webp;base64,...) or plain base64.",
    ),
]
OwnerEmail = Annotated[
    str,
    Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+$", description="The pet owner's email address."),
]

_IMAGE_FORMATS = {"image/jpeg": "jpeg", "image/png": "png", "image/webp": "webp"}


def register(mcp: MCPServer, api: ApiClient) -> None:
    @api_tool(mcp, "pets_list", "List the signed-in person's pets, a page at a time.", title="My pets (paged)")
    async def pets_list(ctx: Context[Any, Any], page: Page = 0, size: Size = 20) -> types.CallToolResult:
        return await api.call(ctx, "GET", BY_NAME["pets_list"].path, query={"page": page, "size": size})

    @api_tool(mcp, "pets_list_all", "List all of the signed-in person's pets at once.", title="All my pets")
    async def pets_list_all(ctx: Context[Any, Any]) -> types.CallToolResult:
        return await api.call(ctx, "GET", BY_NAME["pets_list_all"].path)

    @api_tool(mcp, "pets_register", "Register a new pet for the signed-in person.", title="Register a pet")
    async def pets_register(
        ctx: Context[Any, Any], name: PetName, gender: Gender, species: Species, age: Age
    ) -> types.CallToolResult:
        body = {"name": name, "gender": gender, "species": species, "age": age}
        return await api.call(ctx, "POST", BY_NAME["pets_register"].path, body=body)

    @api_tool(mcp, "pets_get", "Show one pet, with its photo list.", title="Pet details")
    async def pets_get(ctx: Context[Any, Any], pet_id: PetId) -> types.CallToolResult:
        return await api.call(ctx, "GET", path(BY_NAME["pets_get"], pet_id=pet_id))

    @api_tool(
        mcp,
        "pets_update",
        "Replace a pet's name, sex, species and age. All four are required.",
        title="Update a pet",
    )
    async def pets_update(
        ctx: Context[Any, Any], pet_id: PetId, name: PetName, gender: Gender, species: Species, age: Age
    ) -> types.CallToolResult:
        body = {"name": name, "gender": gender, "species": species, "age": age}
        return await api.call(ctx, "PUT", path(BY_NAME["pets_update"], pet_id=pet_id), body=body)

    @api_tool(
        mcp,
        "pets_remove",
        "Remove a pet. Refused while it has a registered or approved stay or bath.",
        title="Remove a pet",
    )
    async def pets_remove(ctx: Context[Any, Any], pet_id: PetId) -> types.CallToolResult:
        return await api.call(ctx, "DELETE", path(BY_NAME["pets_remove"], pet_id=pet_id))

    @api_tool(
        mcp,
        "pets_photo_add",
        "Add a photo to a pet. At most 10 photos per pet; JPEG, PNG or WebP; image up to about 750 KB with the "
        "default server request limit (MCP_MAX_REQUEST_BYTES).",
        title="Add a pet photo",
    )
    async def pets_photo_add(ctx: Context[Any, Any], pet_id: PetId, data: PhotoData) -> types.CallToolResult:
        return await api.call(ctx, "POST", path(BY_NAME["pets_photo_add"], pet_id=pet_id), body={"data": data})

    @api_tool(mcp, "pets_photo_get", "Show one of a pet's photos as an image.", title="Pet photo")
    async def pets_photo_get(ctx: Context[Any, Any], pet_id: PetId, photo_id: PhotoId) -> types.CallToolResult:
        answer = await api.request(ctx, "GET", path(BY_NAME["pets_photo_get"], pet_id=pet_id, photo_id=photo_id))
        if isinstance(answer, types.CallToolResult):
            return answer
        return _photo_result(answer)

    @api_tool(mcp, "pets_photo_remove", "Remove one of a pet's photos.", title="Remove a pet photo")
    async def pets_photo_remove(ctx: Context[Any, Any], pet_id: PetId, photo_id: PhotoId) -> types.CallToolResult:
        return await api.call(ctx, "DELETE", path(BY_NAME["pets_photo_remove"], pet_id=pet_id, photo_id=photo_id))

    @api_tool(mcp, "pets_search", "Find the pets of the owner with this email address.", title="Find pets by owner")
    async def pets_search(ctx: Context[Any, Any], owner_email: OwnerEmail) -> types.CallToolResult:
        return await api.call(ctx, "POST", BY_NAME["pets_search"].path, body={"ownerEmail": owner_email})


def _photo_result(answer: dict[str, Any]) -> types.CallToolResult:
    """The photo as image content plus a summary without the bytes (FR-009)."""
    content_type = answer.get("contentType")
    data = answer.get("data")
    if not isinstance(content_type, str) or content_type not in _IMAGE_FORMATS or not isinstance(data, str):
        return failure("upstream_error", status=200, message="A foto recebida do serviço não é uma imagem válida.")
    encoded = data.split(",", 1)[1] if data.startswith("data:") else data
    try:
        base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        return failure("upstream_error", status=200, message="A foto recebida do serviço não é uma imagem válida.")

    summary = {key: answer.get(key) for key in ("id", "contentType", "sizeBytes", "createdAt")}
    result = success(summary)
    result.content.insert(0, types.ImageContent(type="image", data=encoded, mime_type=content_type))
    return result
