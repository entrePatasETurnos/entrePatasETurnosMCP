"""US1 — an MCP client connects over Streamable HTTP, sees the server and its tools, and runs `hello`.

Uses the SDK's own client (which runs on `httpx2`) against the in-process app.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import anyio
import httpx2
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from starlette.applications import Starlette

from tests.conftest import BASE_URL, running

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
    assert init.server_info.name == "entrepataseturnos"
    assert init.instructions == "Tools for the entrePatasETurnos pet services."


async def test_tools_list_describes_hello(dev_app: Starlette) -> None:
    async with running(dev_app), mcp_session(dev_app) as session:
        await session.initialize()
        tools = (await session.list_tools()).tools

    hello = next(t for t in tools if t.name == "hello")
    assert hello.description == "Greet someone. A first tool to check the server works."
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
