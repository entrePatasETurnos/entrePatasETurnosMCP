"""entrePatasETurnos MCP server: tools for the entrePatasETurnos pet services over Streamable HTTP."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("entrepataseturnos-mcp")
except PackageNotFoundError:  # pragma: no cover - running from a source tree without install
    __version__ = "0.0.0"
