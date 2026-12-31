"""Spec 004 foundation: the person's credential, one request per call, and API answers → tool results.

Covers FR-003/FR-004 (credential), FR-005/FR-006/FR-007 (results and errors), research R1/R3/R4.
"""

import json
import time
from types import SimpleNamespace
from typing import Any

import anyio
import httpx
import pytest

from entrepataseturnos_mcp import __version__
from entrepataseturnos_mcp.api_client import CREDENTIAL_META_KEY, ApiClient, outcome_holder, strip_links
from tests.conftest import API_BASE, OWNER_TOKEN, FakeApi

pytestmark = pytest.mark.anyio


def ctx(token: Any = OWNER_TOKEN, request_id: str = "42") -> Any:
    meta = {} if token is None else {CREDENTIAL_META_KEY: token}
    return SimpleNamespace(request_context=SimpleNamespace(meta=meta), request_id=request_id)


def payload(result: Any) -> dict[str, Any]:
    assert result.is_error is True
    data = json.loads(result.content[0].text)
    assert data == result.structured_content
    return data


async def test_credential_is_forwarded_as_bearer_with_standard_headers(
    api_client: ApiClient, fake_api: FakeApi
) -> None:
    fake_api.answer((200, {"name": "Ana"}))
    result = await api_client.call(ctx(request_id="req-7"), "GET", "/v1/users/me")

    assert result.is_error is False
    request = fake_api.last
    assert request.headers["Authorization"] == f"Bearer {OWNER_TOKEN}"
    assert request.headers["Accept"] == "application/json"
    assert request.headers["User-Agent"] == f"entrepataseturnos-mcp/{__version__}"
    assert request.headers["X-Correlation-Id"] == "req-7"
    assert str(request.url) == f"{API_BASE}/v1/users/me"


@pytest.mark.parametrize(
    "token",
    [None, 123, "", "x" * 8193, "has space", "tab\there", "new\nline", "bell\x07", "del\x7f"],
    ids=["absent", "not-a-string", "empty", "too-long", "space", "tab", "newline", "control", "delete"],
)
async def test_missing_or_malformed_credential_never_reaches_the_api(
    api_client: ApiClient, fake_api: FakeApi, token: Any
) -> None:
    result = await api_client.call(ctx(token), "GET", "/v1/pets")

    data = payload(result)
    assert data["category"] == "missing_credential"
    assert data["status"] is None
    assert fake_api.requests == []


async def test_longest_allowed_credential_is_accepted(api_client: ApiClient, fake_api: FakeApi) -> None:
    await api_client.call(ctx("t" * 8192), "GET", "/v1/pets")
    assert fake_api.last.headers["Authorization"] == "Bearer " + "t" * 8192


async def test_tool_open_to_anyone_works_without_a_credential(api_client: ApiClient, fake_api: FakeApi) -> None:
    fake_api.answer((200, {"version": "1.0"}), (200, {"version": "1.0"}))

    without = await api_client.call(ctx(None), "GET", "/v1/info", needs_credential=False)
    assert without.is_error is False
    assert "Authorization" not in fake_api.last.headers

    await api_client.call(ctx(), "GET", "/v1/info", needs_credential=False)
    assert fake_api.last.headers["Authorization"] == f"Bearer {OWNER_TOKEN}"


async def test_query_skips_none_and_body_is_json(api_client: ApiClient, fake_api: FakeApi) -> None:
    await api_client.call(ctx(), "POST", "/v1/x", query={"a": 1, "b": None, "c": "z"}, body={"k": [1, 2]})
    request = fake_api.last
    assert dict(request.url.params) == {"a": "1", "c": "z"}
    assert json.loads(request.content) == {"k": [1, 2]}
    assert request.headers["Content-Type"] == "application/json"


async def test_no_body_is_sent_when_none(api_client: ApiClient, fake_api: FakeApi) -> None:
    await api_client.call(ctx(), "PUT", "/v1/x/1/cancel")
    assert fake_api.last.content == b""


@pytest.mark.parametrize(
    ("status", "category"),
    [
        (400, "invalid_input"),
        (422, "invalid_input"),
        (401, "not_authenticated"),
        (403, "not_allowed"),
        (404, "not_found"),
        (409, "conflict"),
        (410, "invalid_input"),
        (502, "unavailable"),
        (503, "unavailable"),
        (504, "unavailable"),
        (500, "upstream_error"),
        (501, "upstream_error"),
    ],
)
async def test_api_status_maps_to_category(
    api_client: ApiClient, fake_api: FakeApi, status: int, category: str
) -> None:
    fake_api.answer((status, {"error": "some_code", "message": "Mensagem da API."}))
    data = payload(await api_client.call(ctx(), "GET", "/v1/pets"))

    assert data["category"] == category
    assert data["status"] == status
    assert data["error"] == "some_code"
    assert data["message"] == "Mensagem da API."
    assert OWNER_TOKEN not in json.dumps(data)


async def test_field_errors_and_conflict_details_are_kept(api_client: ApiClient, fake_api: FakeApi) -> None:
    fake_api.answer(
        (400, {"error": "invalid_request", "message": "Dados inválidos.", "fields": {"age": "de 0 a 40"}}),
        (
            409,
            {
                "error": "capacity_exceeded",
                "message": "Sem vagas.",
                "interval": {"from": "a", "to": "b"},
                "petIds": [3],
                "_links": {"self": {"href": "/x"}},
            },
        ),
    )
    invalid = payload(await api_client.call(ctx(), "POST", "/v1/pets", body={}))
    assert invalid["fields"] == {"age": "de 0 a 40"}

    conflict = payload(await api_client.call(ctx(), "POST", "/v1/accommodation-bookings", body={}))
    assert conflict["interval"] == {"from": "a", "to": "b"}
    assert conflict["petIds"] == [3]
    assert "_links" not in conflict


async def test_error_without_json_body_still_maps(api_client: ApiClient, fake_api: FakeApi) -> None:
    fake_api.answer(httpx.Response(403, text="Forbidden"))
    data = payload(await api_client.call(ctx(), "GET", "/v1/events"))
    assert data["category"] == "not_allowed"
    assert data["error"] is None


@pytest.mark.parametrize(
    "exc",
    [
        httpx.ConnectError("refused"),
        httpx.ReadTimeout("slow"),
        httpx.ConnectTimeout("slow"),
        httpx.RemoteProtocolError("x"),
    ],
)
async def test_unreachable_api_is_unavailable(api_client: ApiClient, fake_api: FakeApi, exc: Exception) -> None:
    fake_api.answer(exc)
    data = payload(await api_client.call(ctx(), "GET", "/v1/pets"))
    assert data["category"] == "unavailable"
    assert data["status"] is None
    assert data["message"]


async def test_success_body_without_links_at_any_depth(api_client: ApiClient, fake_api: FakeApi) -> None:
    fake_api.answer(
        (
            200,
            {
                "items": [{"id": 1, "_links": {"self": {"href": "/1"}}}],
                "page": {"number": 0, "size": 20, "totalItems": 1, "totalPages": 1},
                "_links": {"next": {"href": "/p1"}},
            },
        )
    )
    result = await api_client.call(ctx(), "GET", "/v1/pets")
    assert result.is_error is False
    expected = {"items": [{"id": 1}], "page": {"number": 0, "size": 20, "totalItems": 1, "totalPages": 1}}
    assert result.structured_content == expected
    assert json.loads(result.content[0].text) == expected


async def test_no_content_becomes_ok(api_client: ApiClient, fake_api: FakeApi) -> None:
    fake_api.answer((204, None))
    result = await api_client.call(ctx(), "DELETE", "/v1/pets/1")
    assert result.is_error is False
    assert result.structured_content == {"ok": True}


async def test_success_that_is_not_json_is_upstream_error(api_client: ApiClient, fake_api: FakeApi) -> None:
    fake_api.answer(httpx.Response(200, text="<html>"))
    assert payload(await api_client.call(ctx(), "GET", "/v1/pets"))["category"] == "upstream_error"


async def test_a_timed_out_change_is_sent_once(api_client: ApiClient, fake_api: FakeApi) -> None:
    fake_api.answer(httpx.ReadTimeout("slow"))
    await api_client.call(ctx(), "POST", "/v1/accommodation-bookings", body={"petIds": [1]})
    assert len(fake_api.requests) == 1


async def test_a_redirect_is_not_followed(api_client: ApiClient, fake_api: FakeApi) -> None:
    fake_api.answer(httpx.Response(302, headers={"Location": "http://elsewhere.test/"}))
    data = payload(await api_client.call(ctx(), "GET", "/v1/pets"))
    assert data["category"] == "upstream_error"
    assert data["status"] == 302
    assert len(fake_api.requests) == 1


async def test_default_client_does_not_follow_redirects(settings_factory: Any) -> None:
    client = ApiClient(settings_factory(api_base_url="http://api.test", api_timeout_seconds=3))
    http = client._http()  # noqa: SLF001
    assert http.follow_redirects is False
    assert str(http.base_url).rstrip("/") == "http://api.test"
    assert http.timeout.read == 3
    await client.aclose()


async def test_cookies_never_carry_over(api_client: ApiClient, fake_api: FakeApi) -> None:
    fake_api.answer(httpx.Response(200, json={}, headers={"Set-Cookie": "session=abc; Path=/"}), (200, {}))
    await api_client.call(ctx(), "GET", "/v1/users/me")
    await api_client.call(ctx("someone-else"), "GET", "/v1/users/me")
    assert "cookie" not in fake_api.last.headers


async def test_outcome_is_reported_to_the_holder(api_client: ApiClient, fake_api: FakeApi) -> None:
    for answer, expected in [
        ((200, {}), "ok"),
        ((404, {}), "refused"),
        ((503, {}), "unavailable"),
        ((500, {}), "error"),
        (httpx.ConnectError("x"), "unavailable"),
    ]:
        fake_api.answer(answer)
        holder: dict[str, Any] = {}
        reset = outcome_holder.set(holder)
        try:
            await api_client.call(ctx(), "GET", "/v1/pets")
        finally:
            outcome_holder.reset(reset)
        assert holder["outcome"] == expected

    holder = {}
    reset = outcome_holder.set(holder)
    try:
        await api_client.call(ctx(None), "GET", "/v1/pets")
    finally:
        outcome_holder.reset(reset)
    assert holder["outcome"] == "refused"


async def test_slow_api_fails_within_the_time_limit(settings_factory: Any) -> None:
    """SC-006: a tool ends with `unavailable` within the configured limit plus one second."""

    async def slow(_request: httpx.Request) -> httpx.Response:
        await anyio.sleep(1)
        return httpx.Response(200, json={})

    settings = settings_factory(api_timeout_seconds=0.2)
    client = ApiClient(
        settings,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(slow), base_url=API_BASE, timeout=0.2),
    )
    started = time.perf_counter()
    with anyio.fail_after(2):
        result = await client.call(ctx(), "GET", "/v1/pets")
    elapsed = time.perf_counter() - started
    await client.aclose()

    assert payload(result)["category"] == "unavailable"
    assert elapsed < 1.2


def test_strip_links_leaves_other_values() -> None:
    assert strip_links({"a": [{"_links": 1, "b": 2}], "_links": {}}) == {"a": [{"b": 2}]}
    assert strip_links([1, "x", None]) == [1, "x", None]


async def test_configured_token_is_used_when_the_call_brings_none(settings_factory: Any, fake_api: FakeApi) -> None:
    client = ApiClient(settings_factory(api_token="local-tok"), http_client=fake_api.client())
    await client.call(ctx(None), "GET", "/v1/pets")
    assert fake_api.last.headers["Authorization"] == "Bearer local-tok"


async def test_token_from_the_call_wins_over_the_configured_one(settings_factory: Any, fake_api: FakeApi) -> None:
    client = ApiClient(settings_factory(api_token="local-tok"), http_client=fake_api.client())
    await client.call(ctx(), "GET", "/v1/pets")
    assert fake_api.last.headers["Authorization"] == f"Bearer {OWNER_TOKEN}"
