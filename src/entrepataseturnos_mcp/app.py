"""Builds the MCP server and its ASGI app: /mcp (Streamable HTTP) and /healthz, nothing else (FR-018)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from mcp.server.auth.provider import TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response

from entrepataseturnos_mcp import __version__
from entrepataseturnos_mcp.auth import K8sTokenReviewVerifier
from entrepataseturnos_mcp.log_config import RefusalLoggingMiddleware
from entrepataseturnos_mcp.settings import Settings
from entrepataseturnos_mcp.tools import register_tools, tool_call_logging

SERVER_NAME = "entrepataseturnos"
SERVER_INSTRUCTIONS = "Tools for the entrePatasETurnos pet services."
MCP_PATH = "/mcp"


async def healthz(_request: Request) -> Response:
    """Liveness: answers while the process can serve. No auth, no external calls (FR-012, FR-024)."""
    return PlainTextResponse("ok")


def build_mcp(settings: Settings, verifier: TokenVerifier | None = None) -> MCPServer:
    auth: AuthSettings | None = None
    if settings.auth_enabled:
        # Resource-server mode with our own verifier. resource_server_url=None: no OAuth metadata
        # route is published, and the audience is checked by the verifier itself (research R4).
        auth = AuthSettings(issuer_url=settings.k8s_api_url, resource_server_url=None)
        verifier = verifier or K8sTokenReviewVerifier(settings)
    else:
        verifier = None

    mcp = MCPServer(
        name=SERVER_NAME,
        instructions=SERVER_INSTRUCTIONS,
        version=__version__,
        log_level=settings.log_level,
        middleware=[tool_call_logging],
        token_verifier=verifier,
        auth=auth,
    )
    register_tools(mcp)
    mcp.custom_route("/healthz", methods=["GET"])(healthz)
    return mcp


def build_app(settings: Settings, verifier: TokenVerifier | None = None) -> Starlette:
    mcp = build_mcp(settings, verifier)
    app = mcp.streamable_http_app(
        streamable_http_path=MCP_PATH,
        max_request_body_size=settings.max_request_bytes,
        max_sessions=settings.max_sessions,
        host=settings.host,
        # Always explicit: the SDK turns Host/Origin checks off on 0.0.0.0 otherwise (research R5).
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=settings.allowed_hosts,
            allowed_origins=settings.allowed_origins,
        ),
    )
    app.add_middleware(RefusalLoggingMiddleware)

    used_verifier = mcp._token_verifier  # noqa: SLF001 - the verifier the SDK actually wired in
    session_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(starlette_app: Starlette) -> AsyncIterator[None]:
        async with session_lifespan(starlette_app):
            try:
                yield
            finally:
                aclose = getattr(used_verifier, "aclose", None)
                if aclose is not None:
                    await aclose()

    app.router.lifespan_context = lifespan
    return app
