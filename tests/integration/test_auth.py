"""US3 — only the agent can use the server. Every other caller gets the same 401, and nothing reaches a tool."""

import logging
from typing import Any

import httpx
import pytest
from starlette.applications import Starlette

from entrepataseturnos_mcp.app import build_app
from entrepataseturnos_mcp.auth import K8sTokenReviewVerifier
from entrepataseturnos_mcp.settings import Settings
from entrepataseturnos_mcp.tools import hello as hello_module
from tests.conftest import AGENT_TOKEN, OTHER_SA, FakeTokenReview, http_client, review_status

pytestmark = pytest.mark.anyio

MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}},
}


@pytest.fixture
def greeted(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Records every time the hello tool really runs."""
    calls: list[str] = []
    original = hello_module.greet

    def spy(name: str) -> str:
        calls.append(name)
        return original(name)

    monkeypatch.setattr(hello_module, "greet", spy)
    return calls


@pytest.fixture
def app(auth_settings: Settings, fake_token_review: FakeTokenReview) -> Starlette:
    verifier = K8sTokenReviewVerifier(auth_settings, http_client=fake_token_review.client())
    return build_app(auth_settings, verifier=verifier)


def _sse_json(response: httpx.Response) -> Any:
    import json

    if response.headers.get("content-type", "").startswith("application/json"):
        return response.json()
    data = [line[5:].strip() for line in response.text.splitlines() if line.startswith("data:")]
    return json.loads(data[-1])


async def _call_hello(client: httpx.AsyncClient, headers: dict[str, str]) -> httpx.Response:
    init = await client.post("/mcp", json=INITIALIZE, headers={**MCP_HEADERS, **headers})
    if init.status_code != 200:
        return init
    session = {"Mcp-Session-Id": init.headers["mcp-session-id"]}
    await client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        headers={**MCP_HEADERS, **headers, **session},
    )
    return await client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "hello", "arguments": {"name": "Ana"}},
        },
        headers={**MCP_HEADERS, **headers, **session},
    )


async def test_the_agent_is_served(app: Starlette, greeted: list[str]) -> None:
    async with http_client(app) as client:
        response = await _call_hello(client, {"Authorization": f"Bearer {AGENT_TOKEN}"})

    assert response.status_code == 200
    body = _sse_json(response)
    assert body["result"]["content"][0]["text"] == "Olá, Ana! O servidor MCP está funcionando."
    assert greeted == ["Ana"]


REFUSALS: list[tuple[str, dict[str, str], Any]] = [
    ("no-header", {}, None),
    ("not-bearer", {"Authorization": f"Basic {AGENT_TOKEN}"}, None),
    ("empty-bearer", {"Authorization": "Bearer "}, None),
    ("expired", {"Authorization": "Bearer expired"}, review_status(authenticated=False)),
    ("wrong-audience", {"Authorization": "Bearer other-aud"}, review_status(audiences=["another-service"])),
    ("wrong-identity", {"Authorization": "Bearer other-sa"}, review_status(username=OTHER_SA)),
    ("api-down", {"Authorization": "Bearer api-down"}, httpx.ConnectError("refused")),
    ("api-500", {"Authorization": "Bearer api-500"}, 500),
]


@pytest.mark.parametrize(("case", "headers", "answer"), REFUSALS, ids=[r[0] for r in REFUSALS])
async def test_everyone_else_gets_the_same_401(
    app: Starlette,
    fake_token_review: FakeTokenReview,
    greeted: list[str],
    caplog: pytest.LogCaptureFixture,
    case: str,
    headers: dict[str, str],
    answer: Any,
) -> None:
    if answer is not None:
        token = headers["Authorization"].removeprefix("Bearer ")
        fake_token_review.answers[token] = answer

    with caplog.at_level(logging.INFO):
        async with http_client(app) as client:
            response = await _call_hello(client, headers)

    assert response.status_code == 401
    assert response.json() == {"error": "invalid_token", "error_description": "Authentication required"}
    assert response.headers["www-authenticate"].startswith("Bearer")
    assert greeted == []
    assert "refused status=401 reason=auth client=10.0.0.7" in caplog.text
    for value in headers.values():
        secret = value.split(" ", 1)[-1]
        if secret:
            assert secret not in caplog.text


async def test_healthz_needs_no_token(app: Starlette, fake_token_review: FakeTokenReview) -> None:
    async with http_client(app) as client:
        response = await client.get("/healthz")

    assert response.status_code == 200
    assert response.text == "ok"
    assert fake_token_review.calls == 0


async def test_default_verifier_is_built_from_settings(auth_settings: Settings) -> None:
    app = build_app(auth_settings)
    async with http_client(app) as client:
        response = await client.post("/mcp", json=INITIALIZE, headers=MCP_HEADERS)
    assert response.status_code == 401


async def test_auth_disabled_serves_without_token(settings_factory: Any, greeted: list[str]) -> None:
    app = build_app(settings_factory(auth_disabled=True, host="127.0.0.1"))
    async with http_client(app) as client:
        response = await _call_hello(client, {})
    assert response.status_code == 200
    assert greeted == ["Ana"]
