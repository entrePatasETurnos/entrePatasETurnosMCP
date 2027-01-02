"""Spec 004 FR-001: each tool sends exactly its API operation (contracts/mcp-tools.md).

One case per tool: the arguments the agent gives and the method, path, query and JSON body the API
receives, with the person's token as `Authorization: Bearer`.
"""

import json
from typing import Any

import pytest

from entrepataseturnos_mcp.tools.inventory import BY_NAME, INVENTORY
from tests.conftest import ADMIN_TOKEN, OWNER_TOKEN, FakeApi, call_tool

pytestmark = pytest.mark.anyio

NO_BODY = object()
CI = "2026-12-20T10:00:00-03:00"
CO = "2026-12-22T10:00:00-03:00"
STAYS = "/v1/accommodation-bookings"
BATHS = "/v1/bath-appointments"
MEMORIES = "/v1/memories"
PET = {"name": "Rex", "gender": "MALE", "species": "DOG", "age": 3}
UUID = "6f1c2a52-0d4e-4a5b-9f0e-2f1a3b4c5d6e"

# (tool, arguments, method, path, query, body)
OWNER_CASES: list[tuple[str, dict[str, Any], str, str, dict[str, str], Any]] = [
    ("info_get", {}, "GET", "/v1/info", {}, NO_BODY),
    ("profile_me", {}, "GET", "/v1/users/me", {}, NO_BODY),
    ("services_list", {}, "GET", "/v1/services", {}, NO_BODY),
    ("pets_list", {}, "GET", "/v1/pets", {"page": "0", "size": "20"}, NO_BODY),
    ("pets_list", {"page": 2, "size": 100}, "GET", "/v1/pets", {"page": "2", "size": "100"}, NO_BODY),
    ("pets_list_all", {}, "GET", "/v1/pets/all", {}, NO_BODY),
    ("pets_register", PET, "POST", "/v1/pets", {}, PET),
    ("pets_get", {"pet_id": 5}, "GET", "/v1/pets/5", {}, NO_BODY),
    ("pets_update", {"pet_id": 5, **PET}, "PUT", "/v1/pets/5", {}, PET),
    ("pets_remove", {"pet_id": 5}, "DELETE", "/v1/pets/5", {}, NO_BODY),
    (
        "pets_photo_add",
        {"pet_id": 5, "data": "data:image/png;base64,iVBORw0KGgo="},
        "POST",
        "/v1/pets/5/photos",
        {},
        {"data": "data:image/png;base64,iVBORw0KGgo="},
    ),
    ("pets_photo_remove", {"pet_id": 5, "photo_id": 9}, "DELETE", "/v1/pets/5/photos/9", {}, NO_BODY),
    (
        "stays_create",
        {"pet_ids": [1, 2], "check_in": CI, "check_out": CO},
        "POST",
        STAYS,
        {},
        {"petIds": [1, 2], "checkIn": CI, "checkOut": CO},
    ),
    ("stays_get", {"id": 11}, "GET", f"{STAYS}/11", {}, NO_BODY),
    (
        "stays_update",
        {"id": 11, "pet_ids": [1], "check_in": CI, "check_out": CO},
        "PUT",
        f"{STAYS}/11",
        {},
        {"petIds": [1], "checkIn": CI, "checkOut": CO},
    ),
    ("stays_delete", {"id": 11}, "DELETE", f"{STAYS}/11", {}, NO_BODY),
    ("stays_list_mine", {}, "GET", f"{STAYS}/me", {"page": "0", "size": "20"}, NO_BODY),
    (
        "stays_list_mine",
        {"status": "approved", "start": CI, "end": CO, "page": 1, "size": 5},
        "GET",
        f"{STAYS}/me",
        {"status": "approved", "from": CI, "to": CO, "page": "1", "size": "5"},
        NO_BODY,
    ),
    ("stays_availability", {"start": CI, "end": CO}, "GET", f"{STAYS}/availability", {"from": CI, "to": CO}, NO_BODY),
    ("stays_free_dates", {}, "GET", f"{STAYS}/free-dates", {}, NO_BODY),
    (
        "stays_free_dates",
        {"start": "2026-12-20", "end": "2027-01-10", "pets": 2, "nights": 3},
        "GET",
        f"{STAYS}/free-dates",
        {"from": "2026-12-20", "to": "2027-01-10", "pets": "2", "nights": "3"},
        NO_BODY,
    ),
    ("stays_check_in_times", {"date": "2026-12-20"}, "GET", f"{STAYS}/check-in-times", {"date": "2026-12-20"}, NO_BODY),
    (
        "stays_check_in_times",
        {"date": "2026-12-20", "pets": 2, "check_out": CO, "booking_id": 11},
        "GET",
        f"{STAYS}/check-in-times",
        {"date": "2026-12-20", "pets": "2", "checkOut": CO, "booking": "11"},
        NO_BODY,
    ),
    ("stays_check_out_times", {"check_in": CI}, "GET", f"{STAYS}/check-out-times", {"checkIn": CI}, NO_BODY),
    (
        "stays_check_out_times",
        {"check_in": CI, "pets": 1, "until": "2027-01-10", "booking_id": 11},
        "GET",
        f"{STAYS}/check-out-times",
        {"checkIn": CI, "pets": "1", "to": "2027-01-10", "booking": "11"},
        NO_BODY,
    ),
    ("stays_cancel", {"id": 11}, "PUT", f"{STAYS}/11/cancel", {}, NO_BODY),
    (
        "stays_cancel",
        {"id": 11, "reason": "Viagem adiada"},
        "PUT",
        f"{STAYS}/11/cancel",
        {},
        {"reason": "Viagem adiada"},
    ),
    ("baths_create", {"pet_id": 5, "starts_at": CI}, "POST", BATHS, {}, {"petId": 5, "startsAt": CI}),
    ("baths_get", {"id": 21}, "GET", f"{BATHS}/21", {}, NO_BODY),
    ("baths_update", {"id": 21, "pet_id": 5, "starts_at": CI}, "PUT", f"{BATHS}/21", {}, {"petId": 5, "startsAt": CI}),
    ("baths_delete", {"id": 21}, "DELETE", f"{BATHS}/21", {}, NO_BODY),
    ("baths_list_mine", {}, "GET", f"{BATHS}/me", {"page": "0", "size": "20"}, NO_BODY),
    (
        "baths_list_mine",
        {"status": "completed", "start": CI},
        "GET",
        f"{BATHS}/me",
        {"status": "completed", "from": CI, "page": "0", "size": "20"},
        NO_BODY,
    ),
    ("baths_availability", {"date": "2026-12-20"}, "GET", f"{BATHS}/availability", {"date": "2026-12-20"}, NO_BODY),
    ("memories_list_mine", {}, "GET", MEMORIES, {}, NO_BODY),
    (
        "memory_save",
        {"content": "Tem medo de secador", "category": "care", "pet_id": 5},
        "POST",
        MEMORIES,
        {},
        {"content": "Tem medo de secador", "category": "care", "petId": 5},
    ),
    (
        "memory_save",
        {"content": "Prefere sábado", "category": "preference"},
        "POST",
        MEMORIES,
        {},
        {"content": "Prefere sábado", "category": "preference"},
    ),
    ("memory_update", {"id": 3, "content": "Só domingo"}, "PUT", f"{MEMORIES}/3", {}, {"content": "Só domingo"}),
    ("memory_delete", {"id": 3}, "DELETE", f"{MEMORIES}/3", {}, NO_BODY),
]

ADMIN_CASES: list[tuple[str, dict[str, Any], str, str, dict[str, str], Any]] = [
    (
        "pets_search",
        {"owner_email": "ana@example.com"},
        "POST",
        "/v1/pets/search",
        {},
        {"ownerEmail": "ana@example.com"},
    ),
    (
        "stays_list_all",
        {"status": "registered", "end": CO},
        "GET",
        STAYS,
        {"status": "registered", "to": CO, "page": "0", "size": "20"},
        NO_BODY,
    ),
    ("stays_approve", {"id": 11}, "PUT", f"{STAYS}/11/approve", {}, NO_BODY),
    ("stays_deny", {"id": 11, "reason": "Lotado"}, "PUT", f"{STAYS}/11/deny", {}, {"reason": "Lotado"}),
    ("stays_complete", {"id": 11}, "PUT", f"{STAYS}/11/complete", {}, NO_BODY),
    ("baths_list_all", {}, "GET", BATHS, {"page": "0", "size": "20"}, NO_BODY),
    ("baths_approve", {"id": 21}, "PUT", f"{BATHS}/21/approve", {}, NO_BODY),
    ("baths_deny", {"id": 21, "reason": "Sem horário"}, "PUT", f"{BATHS}/21/deny", {}, {"reason": "Sem horário"}),
    ("baths_complete", {"id": 21}, "PUT", f"{BATHS}/21/complete", {}, NO_BODY),
    ("events_day", {"date": "2026-12-20"}, "GET", "/v1/events", {"date": "2026-12-20"}, NO_BODY),
    ("accounts_list", {}, "GET", "/v1/users", {"page": "0", "size": "20"}, NO_BODY),
    (
        "accounts_list",
        {"role": "CLIENT", "status": "ACTIVE", "page": 3, "size": 50},
        "GET",
        "/v1/users",
        {"role": "CLIENT", "status": "ACTIVE", "page": "3", "size": "50"},
        NO_BODY,
    ),
    ("accounts_get", {"user_id": 7}, "GET", "/v1/users/7", {}, NO_BODY),
    ("accounts_edit", {"user_id": 7, "name": "Ana Lima"}, "PATCH", "/v1/users/7", {}, {"name": "Ana Lima"}),
    ("accounts_edit", {"user_id": 7, "role": "ADMINISTRATOR"}, "PATCH", "/v1/users/7", {}, {"role": "ADMINISTRATOR"}),
    (
        "accounts_edit",
        {"user_id": 7, "name": "Ana", "role": "CLIENT"},
        "PATCH",
        "/v1/users/7",
        {},
        {"name": "Ana", "role": "CLIENT"},
    ),
    ("accounts_registration_get", {"user_id": 7}, "GET", "/v1/users/7/registration", {}, NO_BODY),
    ("roles_change", {"user_id": 7, "role": "ADMINISTRATOR"}, "PUT", "/v1/users/7/role", {}, {"role": "ADMINISTRATOR"}),
    ("roles_change_get", {"role_change_id": UUID}, "GET", f"/v1/role-changes/{UUID}", {}, NO_BODY),
]


async def _check(
    patu: Any,
    fake_api: FakeApi,
    token: str,
    tool: str,
    arguments: dict[str, Any],
    method: str,
    path: str,
    query: dict[str, str],
    body: Any,
) -> None:
    result = await call_tool(patu, tool, arguments, token=token)

    assert result.is_error is False, result.content
    assert len(fake_api.requests) == 1
    request = fake_api.last
    assert request.method == method
    assert request.url.path == path
    assert dict(request.url.params) == query
    assert request.headers["Authorization"] == f"Bearer {token}"
    assert BY_NAME[tool].method == method
    if body is NO_BODY:
        assert request.content == b""
    else:
        assert json.loads(request.content) == body


@pytest.mark.parametrize(("tool", "arguments", "method", "path", "query", "body"), OWNER_CASES)
async def test_owner_tool_request(
    patu: Any,
    fake_api: FakeApi,
    tool: str,
    arguments: dict[str, Any],
    method: str,
    path: str,
    query: dict[str, str],
    body: Any,
) -> None:
    await _check(patu, fake_api, OWNER_TOKEN, tool, arguments, method, path, query, body)


@pytest.mark.parametrize(("tool", "arguments", "method", "path", "query", "body"), ADMIN_CASES)
async def test_admin_tool_request(
    patu: Any,
    fake_api: FakeApi,
    tool: str,
    arguments: dict[str, Any],
    method: str,
    path: str,
    query: dict[str, str],
    body: Any,
) -> None:
    await _check(patu, fake_api, ADMIN_TOKEN, tool, arguments, method, path, query, body)


def test_every_api_tool_has_a_request_case() -> None:
    covered = {case[0] for case in OWNER_CASES + ADMIN_CASES} | {"pets_photo_get"}  # photo: test_tools_results
    assert covered == {spec.name for spec in INVENTORY}


@pytest.mark.parametrize(("tool", "path"), [("info_get", "/v1/info"), ("services_list", "/v1/services")])
async def test_public_tools_work_without_a_credential(patu: Any, fake_api: FakeApi, tool: str, path: str) -> None:
    result = await call_tool(patu, tool, {})
    assert result.is_error is False
    assert fake_api.last.url.path == path
    assert "Authorization" not in fake_api.last.headers


async def test_accounts_edit_needs_a_field(patu: Any, fake_api: FakeApi) -> None:
    result = await call_tool(patu, "accounts_edit", {"user_id": 7}, token=ADMIN_TOKEN)
    assert result.is_error is True
    assert json.loads(result.content[0].text)["category"] == "invalid_input"
    assert fake_api.requests == []
