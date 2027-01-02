"""Spec 004 FR-004/FR-005/FR-006/FR-008/FR-009, SC-004: what tools return to the agent."""

import base64
import json
from typing import Any

import pytest

from entrepataseturnos_mcp.tools.inventory import INVENTORY
from tests.conftest import ADMIN_TOKEN, OWNER_TOKEN, FakeApi, call_tool, result_json

pytestmark = pytest.mark.anyio

PNG = b"\x89PNG\r\n\x1a\n-fake-image-bytes"


async def test_paged_list_has_items_and_page_without_links(patu: Any, fake_api: FakeApi) -> None:
    page = {"number": 1, "size": 2, "totalItems": 5, "totalPages": 3}
    fake_api.answer(
        (
            200,
            {
                "items": [{"id": 1, "name": "Rex", "_links": {"self": {"href": "/v1/pets/1"}}}],
                "page": page,
                "_links": {"next": {"href": "/v1/pets?page=2"}},
            },
        )
    )
    result = await call_tool(patu, "pets_list", {"page": 1, "size": 2}, token=OWNER_TOKEN)

    assert result.is_error is False
    assert result.structured_content == {"items": [{"id": 1, "name": "Rex"}], "page": page}
    assert result_json(result) == result.structured_content


async def test_no_content_answer_is_ok(patu: Any, fake_api: FakeApi) -> None:
    fake_api.answer((204, None))
    result = await call_tool(patu, "pets_remove", {"pet_id": 3}, token=OWNER_TOKEN)
    assert result.is_error is False
    assert result.structured_content == {"ok": True}


@pytest.mark.parametrize("content_type", ["image/jpeg", "image/png", "image/webp"])
@pytest.mark.parametrize("as_data_url", [False, True])
async def test_photo_is_image_content_with_a_summary(
    patu: Any, fake_api: FakeApi, content_type: str, as_data_url: bool
) -> None:
    encoded = base64.b64encode(PNG).decode()
    data = f"data:{content_type};base64,{encoded}" if as_data_url else encoded
    fake_api.answer(
        (
            200,
            {
                "id": 9,
                "contentType": content_type,
                "sizeBytes": len(PNG),
                "createdAt": "2026-12-01T12:00:00Z",
                "data": data,
                "_links": {"self": {"href": "/x"}},
            },
        )
    )
    result = await call_tool(patu, "pets_photo_get", {"pet_id": 5, "photo_id": 9}, token=OWNER_TOKEN)

    assert result.is_error is False
    assert fake_api.last.url.path == "/v1/pets/5/photos/9"
    image = result.content[0]
    assert image.type == "image"
    assert image.mime_type == content_type
    assert base64.b64decode(image.data) == PNG
    summary = {"id": 9, "contentType": content_type, "sizeBytes": len(PNG), "createdAt": "2026-12-01T12:00:00Z"}
    assert result.structured_content == summary
    assert result_json(result) == summary


@pytest.mark.parametrize(
    "answer",
    [
        {"id": 9, "contentType": "image/gif", "data": base64.b64encode(PNG).decode()},
        {"id": 9, "contentType": "image/png", "data": "***not base64***"},
        {"id": 9, "contentType": "image/png"},
    ],
    ids=["unsupported-type", "bad-base64", "no-data"],
)
async def test_photo_that_is_not_a_valid_image_is_upstream_error(
    patu: Any, fake_api: FakeApi, answer: dict[str, Any]
) -> None:
    fake_api.answer((200, answer))
    result = await call_tool(patu, "pets_photo_get", {"pet_id": 5, "photo_id": 9}, token=OWNER_TOKEN)
    assert result.is_error is True
    assert result_json(result)["category"] == "upstream_error"


async def test_photo_errors_pass_through(patu: Any, fake_api: FakeApi) -> None:
    fake_api.answer((404, {"error": "not_found", "message": "Foto não encontrada."}))
    result = await call_tool(patu, "pets_photo_get", {"pet_id": 5, "photo_id": 9}, token=OWNER_TOKEN)
    assert result_json(result) == {
        "category": "not_found",
        "status": 404,
        "error": "not_found",
        "message": "Foto não encontrada.",
    }


async def test_capacity_conflict_is_explained(patu: Any, fake_api: FakeApi) -> None:
    interval = {"from": "2026-12-20T13:00:00Z", "to": "2026-12-20T13:30:00Z"}
    fake_api.answer((409, {"error": "capacity_exceeded", "message": "Não há vagas.", "interval": interval}))
    result = await call_tool(
        patu,
        "stays_create",
        {"pet_ids": [1], "check_in": "2026-12-20T10:00:00-03:00", "check_out": "2026-12-21T10:00:00-03:00"},
        token=OWNER_TOKEN,
    )
    assert result.is_error is True
    data = result_json(result)
    assert data["category"] == "conflict"
    assert data["status"] == 409
    assert data["error"] == "capacity_exceeded"
    assert data["message"] == "Não há vagas."
    assert data["interval"] == interval
    assert result.structured_content == data


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("pets_register", {"name": "Rex", "gender": "MALE", "species": "DOG", "age": 41}),
        ("pets_register", {"name": "Rex", "gender": "X", "species": "DOG", "age": 3}),
        ("pets_register", {"name": "", "gender": "MALE", "species": "DOG", "age": 3}),
        ("pets_register", {"name": "R" * 101, "gender": "MALE", "species": "CAT", "age": 3}),
        ("pets_list", {"page": -1}),
        ("pets_list", {"size": 101}),
        ("pets_get", {"pet_id": 0}),
        (
            "stays_create",
            {"pet_ids": [], "check_in": "2026-12-20T10:00:00-03:00", "check_out": "2026-12-21T10:00:00-03:00"},
        ),
        ("stays_create", {"pet_ids": [1], "check_in": "2026-12-20 10:00", "check_out": "2026-12-21T10:00:00-03:00"}),
        ("stays_free_dates", {"nights": 91}),
        ("stays_free_dates", {"start": "20/12/2026"}),
        ("stays_list_mine", {"status": "APPROVED"}),
        ("stays_cancel", {"id": 1, "reason": "x" * 1001}),
        ("stays_deny", {"id": 1, "reason": ""}),
        ("baths_list_mine", {"status": "cancelled"}),
        ("events_day", {}),
        ("accounts_list", {"role": "OWNER"}),
        ("roles_change_get", {"role_change_id": "not-a-uuid"}),
        ("pets_photo_add", {"pet_id": 1, "data": "data:image/gif;base64,R0lGOD"}),
        ("memory_save", {"content": "", "category": "care"}),
        ("memory_save", {"content": "x" * 301, "category": "care"}),
        ("memory_save", {"content": "duas\nlinhas", "category": "care"}),
        ("memory_save", {"content": "Prefere sábado", "category": "allergy"}),
        ("memory_save", {"content": "Prefere sábado", "category": "care", "pet_id": 0}),
        ("memory_update", {"id": 0, "content": "Prefere sábado"}),
    ],
)
async def test_inputs_outside_the_api_limits_never_reach_the_api(
    patu: Any, fake_api: FakeApi, tool: str, arguments: dict[str, Any]
) -> None:
    result = await call_tool(patu, tool, arguments, token=ADMIN_TOKEN)
    assert result.is_error is True
    assert fake_api.requests == []


@pytest.mark.parametrize("tool", [spec.name for spec in INVENTORY if spec.needs_credential])
async def test_every_tool_needing_a_person_refuses_without_one(patu: Any, fake_api: FakeApi, tool: str) -> None:
    result = await call_tool(patu, tool, _minimal_arguments(tool))
    assert result.is_error is True
    assert result_json(result)["category"] == "missing_credential"
    assert fake_api.requests == []


@pytest.mark.parametrize("tool", [spec.name for spec in INVENTORY if spec.who == "admin"])
async def test_admin_tools_report_a_client_refusal_and_never_escalate(patu: Any, fake_api: FakeApi, tool: str) -> None:
    fake_api.answer((403, {"error": "forbidden", "message": "Acesso negado."}))
    result = await call_tool(patu, tool, _minimal_arguments(tool), token=OWNER_TOKEN)

    assert result.is_error is True
    data = result_json(result)
    assert data["category"] == "not_allowed"
    assert data["status"] == 403
    assert len(fake_api.requests) == 1
    assert fake_api.last.headers["Authorization"] == f"Bearer {OWNER_TOKEN}"


async def test_memory_limit_is_explained(patu: Any, fake_api: FakeApi) -> None:
    fake_api.answer((409, {"error": "memory_limit_reached", "message": "limite de 20 memórias atingido"}))
    result = await call_tool(
        patu, "memory_save", {"content": "Prefere sábado", "category": "preference"}, token=OWNER_TOKEN
    )
    assert result.is_error is True
    assert result_json(result) == {
        "category": "conflict",
        "status": 409,
        "error": "memory_limit_reached",
        "message": "limite de 20 memórias atingido",
    }


async def test_events_day_groups_by_pet_without_links(patu: Any, fake_api: FakeApi) -> None:
    fake_api.answer(
        (
            200,
            {
                "date": "2026-12-20",
                "pets": [
                    {
                        "id": 1,
                        "name": "Rex",
                        "photoUrl": None,
                        "stays": [{"id": 11, "checkIn": "a", "checkOut": "b", "_links": {"self": {}}}],
                        "baths": [{"id": 21, "scheduledAt": "c", "_links": {"self": {}}}],
                        "_links": {"pet": {}},
                    }
                ],
                "_links": {"self": {}},
            },
        )
    )
    result = await call_tool(patu, "events_day", {"date": "2026-12-20"}, token=ADMIN_TOKEN)

    assert result.structured_content == {
        "date": "2026-12-20",
        "pets": [
            {
                "id": 1,
                "name": "Rex",
                "photoUrl": None,
                "stays": [{"id": 11, "checkIn": "a", "checkOut": "b"}],
                "baths": [{"id": 21, "scheduledAt": "c"}],
            }
        ],
    }
    assert "_links" not in json.dumps(result_json(result))


def _minimal_arguments(tool: str) -> dict[str, Any]:
    """The smallest valid arguments for a tool, from its required inputs."""
    values: dict[str, Any] = {
        "pet_id": 1,
        "photo_id": 1,
        "id": 1,
        "user_id": 1,
        "name": "Rex",
        "gender": "MALE",
        "species": "DOG",
        "age": 1,
        "data": "iVBORw0KGgo=",
        "owner_email": "ana@example.com",
        "pet_ids": [1],
        "check_in": "2026-12-20T10:00:00-03:00",
        "check_out": "2026-12-21T10:00:00-03:00",
        "start": "2026-12-20T10:00:00-03:00",
        "end": "2026-12-21T10:00:00-03:00",
        "date": "2026-12-20",
        "starts_at": "2026-12-20T10:00:00-03:00",
        "reason": "Motivo",
        "content": "Tem medo de secador",
        "category": "care",
        "role": "CLIENT",
        "role_change_id": "6f1c2a52-0d4e-4a5b-9f0e-2f1a3b4c5d6e",
    }
    required = REQUIRED[tool]
    arguments = {key: values[key] for key in required}
    if tool == "accounts_edit":
        arguments["name"] = "Ana"
    return arguments


REQUIRED: dict[str, list[str]] = {}


@pytest.fixture(autouse=True)
async def _required_inputs(patu: Any) -> None:
    if not REQUIRED:
        for tool in await patu.list_tools():
            REQUIRED[tool.name] = list(tool.input_schema.get("required", []))
