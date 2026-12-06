"""SC-003: 20 simultaneous sessions, every `hello` call under 2 s (auth on, fake TokenReview)."""

import time

import anyio
import httpx2
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from entrepataseturnos_mcp.app import build_app
from entrepataseturnos_mcp.auth import K8sTokenReviewVerifier
from entrepataseturnos_mcp.settings import Settings
from tests.conftest import AGENT_TOKEN, BASE_URL, FakeTokenReview, running

pytestmark = pytest.mark.anyio

SESSIONS = 20


async def test_twenty_concurrent_sessions(auth_settings: Settings, fake_token_review: FakeTokenReview) -> None:
    app = build_app(
        auth_settings, verifier=K8sTokenReviewVerifier(auth_settings, http_client=fake_token_review.client())
    )
    durations: list[float] = []
    texts: list[str] = []

    async def one(i: int) -> None:
        http = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            base_url=BASE_URL,
            headers={"Authorization": f"Bearer {AGENT_TOKEN}"},
        )
        async with http, streamable_http_client(f"{BASE_URL}/mcp", http_client=http) as streams:
            async with ClientSession(streams[0], streams[1]) as session:
                await session.initialize()
                started = time.perf_counter()
                result = await session.call_tool("hello", {"name": f"pet-{i}"})
                durations.append(time.perf_counter() - started)
                texts.append(result.content[0].text)  # type: ignore[union-attr]

    async with running(app), anyio.create_task_group() as tg:
        for i in range(SESSIONS):
            tg.start_soon(one, i)

    assert len(durations) == SESSIONS
    assert max(durations) < 2
    assert sorted(texts) == sorted(f"Olá, pet-{i}! O servidor MCP está funcionando." for i in range(SESSIONS))
    # Concurrent first requests share one TokenReview (single flight); the 30 s cache serves the rest.
    assert fake_token_review.calls == 1
