"""Builds the MCP server and its ASGI app: /mcp (Streamable HTTP) and /healthz, nothing else.

The address set is owned by spec 003 (FR-001 to FR-005; it supersedes spec 001 FR-018).
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from mcp.server.auth.provider import TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.routing import Route

from entrepataseturnos_mcp import __version__, agent_profile
from entrepataseturnos_mcp.api_client import ApiClient
from entrepataseturnos_mcp.auth import K8sTokenReviewVerifier
from entrepataseturnos_mcp.log_config import RefusalLoggingMiddleware
from entrepataseturnos_mcp.settings import Settings
from entrepataseturnos_mcp.tools import register_tools, tool_call_logging

MCP_PATH = "/mcp"
HEALTHZ_PATH = "/healthz"
# The complete set of HTTP paths this server answers on (spec 003). Not configurable.
ALLOWED_PATHS: tuple[str, ...] = (MCP_PATH, HEALTHZ_PATH)


async def healthz(_request: Request) -> Response:
    """Liveness: answers while the process can serve. No auth, no external calls (FR-012, FR-024)."""
    return PlainTextResponse("ok")


def build_mcp(settings: Settings, verifier: TokenVerifier | None = None, api: ApiClient | None = None) -> MCPServer:
    auth: AuthSettings | None = None
    if settings.auth_enabled:
        # Resource-server mode with our own verifier. resource_server_url=None: no OAuth metadata
        # route is published, and the audience is checked by the verifier itself (research R4).
        auth = AuthSettings(issuer_url=settings.k8s_api_url, resource_server_url=None)
        verifier = verifier or K8sTokenReviewVerifier(settings)
    else:
        verifier = None

    mcp = MCPServer(
        name=agent_profile.NAME,
        title=agent_profile.TITLE,
        description=agent_profile.DESCRIPTION,
        instructions=agent_profile.INSTRUCTIONS,
        version=__version__,
        log_level=settings.log_level,
        middleware=[tool_call_logging],
        token_verifier=verifier,
        auth=auth,
    )
    register_tools(mcp, api if api is not None else ApiClient(settings))
    mcp.custom_route(HEALTHZ_PATH, methods=["GET"])(healthz)
    return mcp


def build_app(settings: Settings, verifier: TokenVerifier | None = None, api: ApiClient | None = None) -> Starlette:
    api = api if api is not None else ApiClient(settings)
    mcp = build_mcp(settings, verifier, api)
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
    # /mcp/ and /healthz/ answer 404, not a 307 that reveals the real path (spec 003 research R3).
    app.router.redirect_slashes = False
    for route in app.router.routes:
        if isinstance(route, Route) and route.path == HEALTHZ_PATH and route.methods is not None:
            # FR-004: GET only; Starlette adds HEAD to every GET route.
            route.methods.discard("HEAD")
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
                await api.aclose()

    app.router.lifespan_context = lifespan
    return app
