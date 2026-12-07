"""US1 — an MCP client connects over Streamable HTTP, sees the server and its tools, and runs `hello`.

Uses the SDK's own client (which runs on `httpx2`) against the in-process app.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import anyio
import httpx2
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from starlette.applications import Starlette

from entrepataseturnos_mcp import agent_profile
from entrepataseturnos_mcp.api_client import CREDENTIAL_META_KEY, ApiClient
from entrepataseturnos_mcp.app import build_app
from entrepataseturnos_mcp.tools.inventory import INVENTORY
from tests.conftest import BASE_URL, OWNER_TOKEN, FakeApi, running

pytestmark = pytest.mark.anyio


@asynccontextmanager
async def mcp_session(app: Starlette, headers: dict[str, str] | None = None) -> AsyncIterator[ClientSession]:
    http = httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url=BASE_URL, headers=headers or {})
    async with http:
        async with streamable_http_client(f"{BASE_URL}/mcp", http_client=http) as streams:
            read, write = streams[0], streams[1]
            async with ClientSession(read, write) as session:
                yield session


def _text(result: Any) -> str:
    return "".join(getattr(block, "text", "") for block in result.content)


async def test_initialize_returns_server_identity(dev_app: Starlette) -> None:
    async with running(dev_app):
        http = httpx2.AsyncClient(transport=httpx2.ASGITransport(app=dev_app), base_url=BASE_URL)
        async with http, streamable_http_client(f"{BASE_URL}/mcp", http_client=http) as streams:
            async with ClientSession(streams[0], streams[1]) as session:
                init = await session.initialize()
    assert init.server_info.name == "patu"
    assert init.server_info.title == "Patu, entre Patas e Turnos"
    assert init.server_info.description == agent_profile.DESCRIPTION
    assert init.instructions == agent_profile.INSTRUCTIONS


def test_identity_texts_match_the_contract() -> None:
    """Spec 004 FR-012: the published texts are the contract's, verbatim."""
    contract = (
        Path(__file__).resolve().parents[2] / "specs" / "004-api-tools" / "contracts" / "mcp-server-identity.md"
    ).read_text(encoding="utf-8")
    assert f"| `serverInfo.name` | `{agent_profile.NAME}` |" in contract
    assert f"| `serverInfo.title` | `{agent_profile.TITLE}` |" in contract
    assert f"| `serverInfo.description` | `{agent_profile.DESCRIPTION}` |" in contract
    assert f"```text\n{agent_profile.INSTRUCTIONS}\n```" in contract


async def test_tools_list_has_hello_and_the_43_api_tools(dev_app: Starlette) -> None:
    async with running(dev_app), mcp_session(dev_app) as session:
        await session.initialize()
        names = {t.name for t in (await session.list_tools()).tools}
    assert names == {spec.name for spec in INVENTORY} | {"hello"}
    assert len(names) == 44


async def test_person_token_travels_in_meta_over_http(settings_factory: Any, fake_api: FakeApi) -> None:
    """Spec 004 R1: `_meta` survives the Streamable HTTP transport and reaches the API as Bearer."""
    settings = settings_factory()
    app = build_app(settings, api=ApiClient(settings, http_client=fake_api.client()))
    fake_api.answer((200, {"items": []}))
    async with running(app), mcp_session(app) as session:
        await session.initialize()
        result = await session.call_tool("pets_list_all", {}, meta={CREDENTIAL_META_KEY: OWNER_TOKEN})
    assert result.is_error is False
    assert fake_api.last.headers["Authorization"] == f"Bearer {OWNER_TOKEN}"


async def test_tools_list_describes_hello(dev_app: Starlette) -> None:
    async with running(dev_app), mcp_session(dev_app) as session:
        await session.initialize()
        tools = (await session.list_tools()).tools

    hello = next(t for t in tools if t.name == "hello")
    assert hello.description == "Greet someone. Connectivity check only: proves the server answers."
    schema = hello.input_schema
    assert schema["required"] == ["name"]
    name = schema["properties"]["name"]
    assert name["type"] == "string"
    assert name["minLength"] == 1
    assert name["maxLength"] == 100
    assert name["description"] == "Who to greet."


async def test_hello_greets(dev_app: Starlette, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="entrepataseturnos_mcp.tools"):
        async with running(dev_app), mcp_session(dev_app) as session:
            await session.initialize()
            result = await session.call_tool("hello", {"name": "Ana"})

    assert result.is_error is False
    assert _text(result) == "Olá, Ana! O servidor MCP está funcionando."
    assert "tool=hello outcome=ok" in caplog.text


@pytest.mark.parametrize("arguments", [{}, {"name": ""}, {"name": "x" * 101}])
async def test_invalid_input_is_a_tool_error_and_session_survives(
    dev_app: Starlette, arguments: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="entrepataseturnos_mcp.tools"):
        async with running(dev_app), mcp_session(dev_app) as session:
            await session.initialize()
            bad = await session.call_tool("hello", arguments)
            good = await session.call_tool("hello", {"name": "Bia"})

    assert bad.is_error is True
    assert _text(bad)
    assert "tool=hello outcome=error" in caplog.text
    assert good.is_error is False
    assert _text(good) == "Olá, Bia! O servidor MCP está funcionando."


async def test_concurrent_sessions_are_independent(dev_app: Starlette) -> None:
    results: dict[str, str] = {}

    async def one(name: str) -> None:
        async with mcp_session(dev_app) as session:
            await session.initialize()
            results[name] = _text(await session.call_tool("hello", {"name": name}))

    async with running(dev_app), anyio.create_task_group() as tg:
        tg.start_soon(one, "Ana")
        tg.start_soon(one, "Bia")

    assert results == {
        "Ana": "Olá, Ana! O servidor MCP está funcionando.",
        "Bia": "Olá, Bia! O servidor MCP está funcionando.",
    }
