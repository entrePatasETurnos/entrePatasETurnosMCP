"""contracts/http-endpoints.md (001 and 003): paths, Host/Origin checks, limits, /healthz.

Spec 001 FR-012/018/022/024/027; spec 003 FR-001/003/004/006 (the address set).
"""

import logging
import time

import anyio
import pytest
from starlette.applications import Starlette

from entrepataseturnos_mcp.app import build_app
from entrepataseturnos_mcp.auth import K8sTokenReviewVerifier
from entrepataseturnos_mcp.settings import Settings
from tests.conftest import AGENT_TOKEN, FakeTokenReview, http_client

pytestmark = pytest.mark.anyio

REFUSAL_LOGGER = "entrepataseturnos_mcp.refusals"

AUTH = {"Authorization": f"Bearer {AGENT_TOKEN}"}
MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json", **AUTH}
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}},
}


def make_app(settings: Settings, fake: FakeTokenReview) -> Starlette:
    return build_app(settings, verifier=K8sTokenReviewVerifier(settings, http_client=fake.client()))


@pytest.fixture
def app(auth_settings: Settings, fake_token_review: FakeTokenReview) -> Starlette:
    return make_app(auth_settings, fake_token_review)


# Spec 003 SC-001: none of these is an address of this server. Only /mcp and /healthz exist.
PROBE_PATHS = [
    "/api/chat",
    "/api/chat/",
    "/api",
    "/chat",
    "/v1/chat/completions",
    "/",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/admin",
    "/metrics",
    "/health",
    "/status",
    "/.well-known/oauth-protected-resource",
    "/.well-known/oauth-protected-resource/mcp",
    "/.well-known/oauth-authorization-server",
    "/mcp/",
    "/healthz/",
    "/MCP",
    "/Healthz",
    "/mcp/extra",
    "/healthz/extra",
    "/sse",
    "/messages",
    "/messages/",
    "/static/x",
]
PROBE_METHODS = ["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"]


@pytest.mark.parametrize("path", PROBE_PATHS)
async def test_only_mcp_and_healthz_exist(app: Starlette, path: str) -> None:
    """Every other path answers 404 for every method, even with a valid credential (spec 003 FR-001/FR-003)."""
    wrong: list[str] = []
    async with http_client(app) as client:
        for method in PROBE_METHODS:
            response = await client.request(method, path, headers=AUTH, follow_redirects=False)
            leaked = {"allow", "location", "server"} & set(response.headers)
            body_ok = method == "HEAD" or response.text == "Not Found"
            if response.status_code != 404 or leaked or not body_ok:
                wrong.append(f"{method} {path} -> {response.status_code} headers={sorted(leaked)}")
    assert not wrong, wrong


async def test_foreign_host_is_refused(app: Starlette) -> None:
    async with http_client(app) as client:
        response = await client.post("/mcp", json=INITIALIZE, headers={**MCP_HEADERS, "Host": "evil.example"})
    assert response.status_code == 421


async def test_foreign_origin_is_refused(app: Starlette) -> None:
    async with http_client(app) as client:
        response = await client.post("/mcp", json=INITIALIZE, headers={**MCP_HEADERS, "Origin": "http://evil.example"})
    assert response.status_code == 403


async def test_no_origin_is_accepted(app: Starlette) -> None:
    async with http_client(app) as client:
        response = await client.post("/mcp", json=INITIALIZE, headers=MCP_HEADERS)
    assert response.status_code == 200


async def test_body_over_1_mib_is_refused(app: Starlette) -> None:
    async with http_client(app) as client:
        response = await client.post("/mcp", content=b"{" + b" " * 1048577 + b"}", headers=MCP_HEADERS)
    assert response.status_code == 413


async def test_session_cap(
    settings_factory: object, auth_settings: Settings, fake_token_review: FakeTokenReview
) -> None:
    capped = auth_settings.model_copy(update={"max_sessions": 2})
    app = make_app(capped, fake_token_review)
    async with http_client(app) as client:
        statuses = [(await client.post("/mcp", json=INITIALIZE, headers=MCP_HEADERS)).status_code for _ in range(3)]
    assert statuses == [200, 200, 503]


async def test_healthz(app: Starlette, fake_token_review: FakeTokenReview) -> None:
    async with http_client(app) as client:
        started = time.perf_counter()
        response = await client.get("/healthz")
        elapsed = time.perf_counter() - started

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert response.text == "ok"
    assert elapsed < 1
    assert fake_token_review.calls == 0


async def test_healthz_does_not_touch_the_api(app: Starlette, fake_token_review: FakeTokenReview) -> None:
    # The API address points nowhere reachable; /healthz must not care.
    with anyio.fail_after(1):
        async with http_client(app) as client:
            assert (await client.get("/healthz")).status_code == 200


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH", "OPTIONS"])
async def test_healthz_other_methods(app: Starlette, method: str) -> None:
    async with http_client(app) as client:
        assert (await client.request(method, "/healthz")).status_code == 405


async def test_healthz_rejects_head(app: Starlette) -> None:
    """GET only (spec 003 FR-004): Starlette would otherwise answer HEAD on any GET route."""
    async with http_client(app) as client:
        response = await client.head("/healthz")
    assert response.status_code == 405
    assert response.headers["allow"] == "GET"


async def test_unknown_path_is_logged(app: Starlette, caplog: pytest.LogCaptureFixture) -> None:
    """Every 404 is a logged refusal without credentials (spec 003 FR-006), trailing slashes included."""
    caplog.set_level(logging.WARNING, logger=REFUSAL_LOGGER)
    async with http_client(app) as client:
        await client.get("/api/chat", headers=AUTH)
        await client.get("/mcp/", headers=AUTH, follow_redirects=False)

    lines = [r.getMessage() for r in caplog.records if r.name == REFUSAL_LOGGER]
    chat = [line for line in lines if "path=/api/chat" in line]
    assert len(chat) == 1
    assert "refused status=404 reason=not_found" in chat[0]
    assert any("status=404" in line and "path=/mcp/" in line for line in lines)
    assert not any(AGENT_TOKEN in line for line in lines)
