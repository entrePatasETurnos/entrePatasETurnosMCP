"""K8sTokenReviewVerifier: TokenReview-based check of the agent's projected service-account token (FR-019)."""

import hashlib
import json
import logging
import ssl
from pathlib import Path
from typing import Any

import httpx
import pytest

from entrepataseturnos_mcp.auth import CACHE_MAX_ENTRIES, CACHE_TTL_SECONDS, K8sTokenReviewVerifier, VerificationCache
from entrepataseturnos_mcp.settings import Settings
from tests.conftest import (
    AGENT_SA,
    AGENT_TOKEN,
    AUDIENCE,
    OTHER_SA,
    SERVER_TOKEN,
    FakeTokenReview,
    review_status,
)

pytestmark = pytest.mark.anyio


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def make(settings: Settings, fake: FakeTokenReview, clock: Clock | None = None) -> K8sTokenReviewVerifier:
    return K8sTokenReviewVerifier(settings, http_client=fake.client(), clock=clock or Clock())


async def test_accepts_the_agent(auth_settings: Settings, fake_token_review: FakeTokenReview) -> None:
    token = await make(auth_settings, fake_token_review).verify_token(AGENT_TOKEN)

    assert token is not None
    assert token.client_id == AGENT_SA
    assert token.subject == AGENT_SA
    assert token.scopes == []
    assert token.resource == AUDIENCE
    assert token.claims == {"pod_name": "eptu-agent-7d9f", "pod_uid": "0b5c-uid"}


async def test_request_shape(auth_settings: Settings, fake_token_review: FakeTokenReview) -> None:
    await make(auth_settings, fake_token_review).verify_token(AGENT_TOKEN)

    request = fake_token_review.requests[0]
    assert request.headers["authorization"] == f"Bearer {SERVER_TOKEN}"
    assert json.loads(request.content) == {
        "apiVersion": "authentication.k8s.io/v1",
        "kind": "TokenReview",
        "spec": {"token": AGENT_TOKEN, "audiences": [AUDIENCE]},
    }


async def test_server_token_is_reread_on_each_review(
    auth_settings: Settings, fake_token_review: FakeTokenReview
) -> None:
    fake_token_review.answers["second"] = review_status()
    verifier = make(auth_settings, fake_token_review)
    await verifier.verify_token(AGENT_TOKEN)
    auth_settings.k8s_token_path.write_text("rotated-server-token")
    await verifier.verify_token("second")

    assert fake_token_review.requests[1].headers["authorization"] == "Bearer rotated-server-token"


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (review_status(authenticated=False), "not_authenticated"),
        (review_status(audiences=["some-other-service"]), "wrong_audience"),
        (review_status(audiences=[]), "wrong_audience"),
        (review_status(username=OTHER_SA), "wrong_identity"),
        ({"authenticated": True}, "wrong_audience"),
    ],
)
async def test_rejections(
    auth_settings: Settings,
    fake_token_review: FakeTokenReview,
    caplog: pytest.LogCaptureFixture,
    answer: dict[str, object],
    reason: str,
) -> None:
    fake_token_review.answers[AGENT_TOKEN] = answer
    with caplog.at_level(logging.INFO, logger="entrepataseturnos_mcp.auth"):
        assert await make(auth_settings, fake_token_review).verify_token(AGENT_TOKEN) is None

    assert f"token rejected reason={reason}" in caplog.text
    assert AGENT_TOKEN not in caplog.text


@pytest.mark.parametrize(
    "answer",
    [401, 403, 500, httpx.ConnectError("refused"), httpx.ReadTimeout("slow")],
    ids=["401", "403", "500", "connect-error", "timeout"],
)
async def test_fails_closed_when_the_api_is_unavailable(
    auth_settings: Settings, fake_token_review: FakeTokenReview, caplog: pytest.LogCaptureFixture, answer: object
) -> None:
    fake_token_review.answers[AGENT_TOKEN] = answer
    with caplog.at_level(logging.INFO, logger="entrepataseturnos_mcp.auth"):
        assert await make(auth_settings, fake_token_review).verify_token(AGENT_TOKEN) is None

    assert "token review unavailable" in caplog.text
    assert any(r.levelno == logging.ERROR for r in caplog.records)
    assert AGENT_TOKEN not in caplog.text
    assert SERVER_TOKEN not in caplog.text


async def test_fails_closed_when_own_token_file_is_missing(
    auth_settings: Settings, fake_token_review: FakeTokenReview
) -> None:
    verifier = make(auth_settings, fake_token_review)
    auth_settings.k8s_token_path.unlink()
    assert await verifier.verify_token(AGENT_TOKEN) is None
    assert fake_token_review.calls == 0


async def test_empty_token_is_rejected_without_a_review(
    auth_settings: Settings, fake_token_review: FakeTokenReview
) -> None:
    assert await make(auth_settings, fake_token_review).verify_token("") is None
    assert fake_token_review.calls == 0


async def test_success_is_cached_for_30_seconds(auth_settings: Settings, fake_token_review: FakeTokenReview) -> None:
    clock = Clock()
    verifier = make(auth_settings, fake_token_review, clock)

    assert await verifier.verify_token(AGENT_TOKEN) is not None
    clock.now += CACHE_TTL_SECONDS - 1
    cached = await verifier.verify_token(AGENT_TOKEN)
    assert cached is not None
    assert cached.token == AGENT_TOKEN
    assert fake_token_review.calls == 1

    clock.now += 2
    assert await verifier.verify_token(AGENT_TOKEN) is not None
    assert fake_token_review.calls == 2


async def test_failures_are_never_cached(auth_settings: Settings, fake_token_review: FakeTokenReview) -> None:
    fake_token_review.answers[AGENT_TOKEN] = 500
    verifier = make(auth_settings, fake_token_review)
    assert await verifier.verify_token(AGENT_TOKEN) is None

    fake_token_review.answers[AGENT_TOKEN] = review_status()
    assert await verifier.verify_token(AGENT_TOKEN) is not None
    assert fake_token_review.calls == 2


def test_cache_keys_are_hashes_and_size_is_bounded() -> None:
    clock = Clock()
    cache = VerificationCache(clock=clock)
    for i in range(CACHE_MAX_ENTRIES + 5):
        cache.put(f"tok-{i}", AGENT_SA, AUDIENCE, {})
        clock.now += 0.001

    assert len(cache) == CACHE_MAX_ENTRIES
    assert all("tok-" not in key for key in cache.keys())
    assert hashlib.sha256(b"tok-0").hexdigest() not in cache.keys()  # oldest evicted
    assert cache.get(f"tok-{CACHE_MAX_ENTRIES + 4}") is not None


async def test_aclose_closes_its_client(auth_settings: Settings, fake_token_review: FakeTokenReview) -> None:
    client = fake_token_review.client()
    verifier = K8sTokenReviewVerifier(auth_settings, http_client=client)
    await verifier.aclose()
    assert client.is_closed


def test_requires_an_allowed_service_account(settings_factory: Any) -> None:
    with pytest.raises(ValueError, match="allowed_service_account"):
        K8sTokenReviewVerifier(settings_factory())  # local-dev settings: no allowed account


async def test_default_client_trusts_the_cluster_ca(auth_settings: Settings) -> None:
    import certifi

    settings = auth_settings.model_copy(update={"k8s_ca_path": Path(certifi.where())})
    verifier = K8sTokenReviewVerifier(settings)
    client = verifier._http()  # noqa: SLF001
    assert str(client.base_url) == "https://kubernetes.default.svc"
    assert client.timeout.connect == settings.k8s_timeout_seconds
    assert verifier._http() is client  # noqa: SLF001 - built once
    await verifier.aclose()
    assert client.is_closed


def test_cluster_ca_without_key_usage_is_accepted() -> None:
    """The microk8s CA has no keyUsage; Python 3.13's strict default rejected it."""
    import certifi

    from entrepataseturnos_mcp.auth import cluster_ssl_context

    context = cluster_ssl_context(Path(certifi.where()))
    assert not context.verify_flags & ssl.VERIFY_X509_STRICT
    # Everything else about verification stays on.
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname


async def test_bad_ca_file_fails_closed(auth_settings: Settings, caplog: pytest.LogCaptureFixture) -> None:
    verifier = K8sTokenReviewVerifier(auth_settings)  # the fixture's CA file is not a certificate
    with caplog.at_level(logging.ERROR, logger="entrepataseturnos_mcp.auth"):
        assert await verifier.verify_token(AGENT_TOKEN) is None
    assert "token review unavailable: SSLError" in caplog.text
    await verifier.aclose()


async def test_answer_without_status_fails_closed(auth_settings: Settings, fake_token_review: FakeTokenReview) -> None:
    def no_status(request: httpx.Request) -> httpx.Response:
        return httpx.Response(201, json={"kind": "TokenReview"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(no_status), base_url="https://k")
    verifier = K8sTokenReviewVerifier(auth_settings, http_client=client)
    assert await verifier.verify_token(AGENT_TOKEN) is None


async def test_pod_claims_are_optional(auth_settings: Settings, fake_token_review: FakeTokenReview) -> None:
    status = review_status()
    status["user"]["extra"] = {}
    fake_token_review.answers[AGENT_TOKEN] = status
    token = await make(auth_settings, fake_token_review).verify_token(AGENT_TOKEN)
    assert token is not None
    assert token.claims == {}


async def test_concurrent_first_requests_share_one_review(
    auth_settings: Settings, fake_token_review: FakeTokenReview
) -> None:
    import anyio

    verifier = make(auth_settings, fake_token_review)
    results: list[object] = []

    async def check() -> None:
        results.append(await verifier.verify_token(AGENT_TOKEN))

    async with anyio.create_task_group() as tg:
        for _ in range(10):
            tg.start_soon(check)

    assert all(r is not None for r in results) and len(results) == 10
    assert fake_token_review.calls == 1
    assert verifier._inflight == {}  # noqa: SLF001


async def test_concurrent_failures_are_each_rechecked(
    auth_settings: Settings, fake_token_review: FakeTokenReview
) -> None:
    import anyio

    fake_token_review.answers[AGENT_TOKEN] = 500
    verifier = make(auth_settings, fake_token_review)
    results: list[object] = []

    async def check() -> None:
        results.append(await verifier.verify_token(AGENT_TOKEN))

    async with anyio.create_task_group() as tg:
        for _ in range(3):
            tg.start_soon(check)

    assert results == [None, None, None]
    assert fake_token_review.calls == 3  # no negative caching, even for waiters
