"""Shared fixtures. Tests never read the developer's .env and never touch the network or a cluster."""

from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest
from starlette.applications import Starlette

from entrepataseturnos_mcp.app import build_app
from entrepataseturnos_mcp.settings import Settings

BASE_URL = "http://localhost:8000"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Drop any MCP_* variable from the outer shell so each test controls its own settings."""
    import os

    for key in list(os.environ):
        if key.startswith("MCP_"):
            monkeypatch.delenv(key)
    yield


@pytest.fixture
def settings_factory() -> Callable[..., Settings]:
    def make(**overrides: Any) -> Settings:
        values: dict[str, Any] = {"host": "127.0.0.1", "auth_disabled": True}
        values.update(overrides)
        return Settings(_env_file=None, **values)  # type: ignore[call-arg]

    return make


@asynccontextmanager
async def running(app: Starlette) -> AsyncIterator[Starlette]:
    """Run the app's lifespan (it starts the MCP session manager)."""
    async with app.router.lifespan_context(app):
        yield app


@asynccontextmanager
async def http_client(app: Starlette, **kwargs: Any) -> AsyncIterator[httpx.AsyncClient]:
    async with running(app):
        transport = httpx.ASGITransport(app=app, client=("10.0.0.7", 51234))
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL, **kwargs) as client:
            yield client


@pytest.fixture
def dev_app(settings_factory: Callable[..., Settings]) -> Starlette:
    """App in local-development mode (auth off, loopback host)."""
    return build_app(settings_factory())


# --- US3: fake Kubernetes TokenReview -------------------------------------------------------------

AGENT_SA = "system:serviceaccount:eptu:eptu-agent"
OTHER_SA = "system:serviceaccount:eptu:someone-else"
AUDIENCE = "entrepataseturnos-mcp"
AGENT_TOKEN = "agent-token-abc123"  # stand-in for a projected service-account JWT
SERVER_TOKEN = "server-own-token-xyz"


def review_status(
    username: str = AGENT_SA, audiences: list[str] | None = None, authenticated: bool = True
) -> dict[str, Any]:
    status: dict[str, Any] = {"authenticated": authenticated}
    if authenticated:
        status["user"] = {
            "username": username,
            "extra": {
                "authentication.kubernetes.io/pod-name": ["eptu-agent-7d9f"],
                "authentication.kubernetes.io/pod-uid": ["0b5c-uid"],
            },
        }
        status["audiences"] = [AUDIENCE] if audiences is None else audiences
    else:
        status["error"] = "token has expired"
    return status


class FakeTokenReview:
    """A programmable stand-in for POST /apis/authentication.k8s.io/v1/tokenreviews.

    `answers[token]` is a TokenReview status dict, an int HTTP status, or an exception to raise.
    Unknown tokens are reviewed as not authenticated.
    """

    def __init__(self) -> None:
        self.answers: dict[str, Any] = {AGENT_TOKEN: review_status()}
        self.requests: list[httpx.Request] = []

    @property
    def calls(self) -> int:
        return len(self.requests)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        assert request.method == "POST"
        assert request.url.path == "/apis/authentication.k8s.io/v1/tokenreviews"
        import json

        body = json.loads(request.content)
        answer = self.answers.get(body["spec"]["token"], review_status(authenticated=False))
        if isinstance(answer, BaseException):
            raise answer
        if isinstance(answer, int):
            return httpx.Response(answer, json={"kind": "Status", "code": answer})
        return httpx.Response(201, json={**body, "status": answer})

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handler), base_url="https://kubernetes.default.svc")


@pytest.fixture
def fake_token_review() -> FakeTokenReview:
    return FakeTokenReview()


@pytest.fixture
def sa_files(tmp_path: Any) -> dict[str, Any]:
    """Fake service-account token and CA files, like the ones Kubernetes mounts in the pod."""
    token = tmp_path / "token"
    token.write_text(SERVER_TOKEN)
    ca = tmp_path / "ca.crt"
    ca.write_text("dummy-ca")
    return {"k8s_token_path": token, "k8s_ca_path": ca}


@pytest.fixture
def auth_settings(settings_factory: Callable[..., Settings], sa_files: dict[str, Any]) -> Settings:
    """Settings with auth on, as in the cluster (but with fake SA files)."""
    return settings_factory(
        auth_disabled=False,
        allowed_service_account=AGENT_SA,
        allowed_hosts=["localhost:*", "127.0.0.1:*"],
        **sa_files,
    )


# --- spec 004: fake entrePatasETurnos API and tool-calling helpers --------------------------------

OWNER_TOKEN = "eyJowner.payload.signature"  # stand-ins for the person's API access token (a JWT)
ADMIN_TOKEN = "eyJadmin.payload.signature"
API_BASE = "http://api.test"


class FakeApi:
    """A programmable stand-in for the entrePatasETurnos API.

    Answers come from `queue` (first in, first out) when it has any, else `default`. An answer is an
    `httpx.Response`, a `(status, json)` tuple, or an exception to raise. Every request is recorded.
    """

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.queue: list[Any] = []
        self.default: Any = (200, {"ok": "default"})

    def answer(self, *answers: Any) -> None:
        self.queue.extend(answers)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        answer = self.queue.pop(0) if self.queue else self.default
        if isinstance(answer, BaseException):
            raise answer
        if isinstance(answer, httpx.Response):
            return answer
        status, body = answer
        if body is None:
            return httpx.Response(status)
        return httpx.Response(status, json=body)

    @property
    def last(self) -> httpx.Request:
        assert self.requests, "the fake API received no request"
        return self.requests[-1]

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handler), base_url=API_BASE)


@pytest.fixture
def fake_api() -> FakeApi:
    return FakeApi()


@pytest.fixture
def api_client(settings_factory: Callable[..., Settings], fake_api: FakeApi) -> Any:
    from entrepataseturnos_mcp.api_client import ApiClient

    return ApiClient(settings_factory(), http_client=fake_api.client())


@pytest.fixture
def patu(settings_factory: Callable[..., Settings], api_client: Any) -> Any:
    """The MCP server with every tool, wired to the fake API."""
    from entrepataseturnos_mcp.app import build_mcp

    return build_mcp(settings_factory(), api=api_client)


async def call_tool(server: Any, name: str, arguments: dict[str, Any] | None = None, token: str | None = None) -> Any:
    """Call one tool through the in-memory MCP client, with the person's token in `_meta` when given."""
    from mcp.client.client import Client

    from entrepataseturnos_mcp.api_client import CREDENTIAL_META_KEY

    meta = {CREDENTIAL_META_KEY: token} if token is not None else None
    async with Client(server) as client:
        return await client.call_tool(name, arguments or {}, meta=meta)  # type: ignore[arg-type]


def result_json(result: Any) -> Any:
    """The JSON object in a tool result's last text block."""
    import json

    texts = [block.text for block in result.content if getattr(block, "type", None) == "text"]
    assert texts, f"no text content in {result!r}"
    return json.loads(texts[-1])
