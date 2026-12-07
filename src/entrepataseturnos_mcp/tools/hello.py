"""The `hello` tool: proves a deployment works end to end (FR-003)."""

from typing import Annotated

from mcp.server.mcpserver import MCPServer
from pydantic import Field


def greet(name: str) -> str:
    return f"Olá, {name}! O servidor MCP está funcionando."


def register(mcp: MCPServer) -> None:
    @mcp.tool()
    def hello(name: Annotated[str, Field(min_length=1, max_length=100, description="Who to greet.")]) -> str:
        """Greet someone. Connectivity check only: proves the server answers."""
        return greet(name)
