import logging

import pytest
from mcp.server.mcpserver import MCPServer

from entrepataseturnos_mcp.tools import register_tools, tool_call_logging
from entrepataseturnos_mcp.tools.hello import greet


def test_greeting_text() -> None:
    assert greet("Ana") == "Olá, Ana! O servidor MCP está funcionando."


@pytest.mark.anyio
async def test_register_tools_registers_only_hello() -> None:
    mcp = MCPServer(name="t")
    register_tools(mcp)
    assert [t.name for t in await mcp.list_tools()] == ["hello"]


class _Ctx:
    def __init__(self, method: str, params: dict[str, object]) -> None:
        self.method = method
        self.params = params


@pytest.mark.anyio
async def test_tool_call_is_logged_without_arguments(caplog: pytest.LogCaptureFixture) -> None:
    async def call_next(_ctx: object) -> dict[str, object]:
        return {"content": [], "isError": False}

    with caplog.at_level(logging.INFO, logger="entrepataseturnos_mcp.tools"):
        await tool_call_logging(_Ctx("tools/call", {"name": "hello", "arguments": {"name": "SECRET-ARG"}}), call_next)  # type: ignore[arg-type]

    assert "tool=hello outcome=ok" in caplog.text
    assert "client=-" in caplog.text
    assert "SECRET-ARG" not in caplog.text


@pytest.mark.anyio
async def test_tool_error_is_logged_as_error(caplog: pytest.LogCaptureFixture) -> None:
    async def call_next(_ctx: object) -> dict[str, object]:
        return {"content": [], "isError": True}

    with caplog.at_level(logging.INFO, logger="entrepataseturnos_mcp.tools"):
        await tool_call_logging(_Ctx("tools/call", {"name": "hello"}), call_next)  # type: ignore[arg-type]

    assert "tool=hello outcome=error" in caplog.text


@pytest.mark.anyio
async def test_other_methods_are_not_logged(caplog: pytest.LogCaptureFixture) -> None:
    async def call_next(_ctx: object) -> str:
        return "ok"

    with caplog.at_level(logging.INFO, logger="entrepataseturnos_mcp.tools"):
        assert await tool_call_logging(_Ctx("tools/list", {}), call_next) == "ok"  # type: ignore[arg-type]

    assert caplog.text == ""
