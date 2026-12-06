"""contracts/http-endpoints.md: paths, Host/Origin checks, limits, /healthz (FR-012/018/022/024/027)."""

import time

import anyio
import pytest
from starlette.applications import Starlette

from entrepataseturnos_mcp.app import build_app
from entrepataseturnos_mcp.auth import K8sTokenReviewVerifier
from entrepataseturnos_mcp.settings import Settings
from tests.conftest import AGENT_TOKEN, FakeTokenReview, http_client

pytestmark = pytest.mark.anyio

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


@pytest.mark.parametrize(
    "path", ["/", "/docs", "/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"]
)
async def test_only_two_paths_exist(app: Starlette, path: str) -> None:
    async with http_client(app) as client:
        assert (await client.get(path, headers=AUTH)).status_code == 404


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


async def test_healthz_other_methods(app: Starlette) -> None:
    async with http_client(app) as client:
        assert (await client.post("/healthz")).status_code == 405
