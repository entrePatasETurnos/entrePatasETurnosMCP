"""Who may call /mcp: only the agent, proven by its projected Kubernetes service-account token.

The token is checked with the Kubernetes TokenReview API (research R2/R3, data-model §2-§4):
  authenticated  AND  our audience in status.audiences  AND  username == MCP_ALLOWED_SERVICE_ACCOUNT

Fail closed: any error while verifying means "not allowed". Successful reviews are cached for
30 seconds under the SHA-256 of the token; the raw token is never stored as a key and never logged.
"""

import hashlib
import logging
import ssl
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import anyio
import httpx
from mcp.server.auth.provider import AccessToken

from entrepataseturnos_mcp.settings import Settings

logger = logging.getLogger("entrepataseturnos_mcp.auth")

TOKEN_REVIEW_PATH = "/apis/authentication.k8s.io/v1/tokenreviews"  # noqa: S105 - an API path, not a secret
CACHE_TTL_SECONDS = 30.0
CACHE_MAX_ENTRIES = 128

_POD_NAME = "authentication.kubernetes.io/pod-name"
_POD_UID = "authentication.kubernetes.io/pod-uid"

Clock = Callable[[], float]


@dataclass(frozen=True)
class _Identity:
    username: str
    audience: str
    claims: dict[str, Any]
    expires_at: float


def _key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class VerificationCache:
    """Successful reviews only, 30 s each, at most 128 entries (oldest evicted first)."""

    def __init__(
        self, clock: Clock = time.monotonic, ttl: float = CACHE_TTL_SECONDS, max_entries: int = CACHE_MAX_ENTRIES
    ):
        self._clock = clock
        self._ttl = ttl
        self._max = max_entries
        self._entries: OrderedDict[str, _Identity] = OrderedDict()

    def get(self, token: str) -> _Identity | None:
        key = _key(token)
        identity = self._entries.get(key)
        if identity is None:
            return None
        if identity.expires_at <= self._clock():
            del self._entries[key]
            return None
        return identity

    def put(self, token: str, username: str, audience: str, claims: dict[str, Any]) -> None:
        key = _key(token)
        self._entries.pop(key, None)
        self._entries[key] = _Identity(username, audience, claims, self._clock() + self._ttl)
        while len(self._entries) > self._max:
            self._entries.popitem(last=False)

    def keys(self) -> list[str]:
        return list(self._entries)

    def __len__(self) -> int:
        return len(self._entries)


class _Rejected(Exception):
    def __init__(self, reason: str) -> None:
        self.reason = reason


def cluster_ssl_context(ca_path: Path) -> ssl.SSLContext:
    """TLS context for the Kubernetes API server, trusting only the cluster CA.

    Python 3.13 turned on VERIFY_X509_STRICT in create_default_context(). The microk8s
    cluster CA has no keyUsage extension, so strict mode rejects it ("CA cert does not
    include key usage extension") and every TokenReview failed closed: the server
    refused every caller. Only that strictness flag is cleared; the chain is still
    verified against the cluster CA alone, and the hostname is still checked.
    """
    context = ssl.create_default_context(cafile=str(ca_path))
    context.verify_flags &= ~ssl.VERIFY_X509_STRICT
    return context


class K8sTokenReviewVerifier:
    """`mcp.server.auth.provider.TokenVerifier` backed by the Kubernetes TokenReview API."""

    def __init__(self, settings: Settings, http_client: httpx.AsyncClient | None = None, clock: Clock = time.monotonic):
        if not settings.allowed_service_account:
            raise ValueError("allowed_service_account is required to verify tokens")
        self._allowed = settings.allowed_service_account
        self._audience = settings.token_audience
        self._api_url = str(settings.k8s_api_url).rstrip("/")
        self._timeout = settings.k8s_timeout_seconds
        self._token_path = settings.k8s_token_path
        self._ca_path = settings.k8s_ca_path
        self._client = http_client
        self._cache = VerificationCache(clock=clock)
        # One review at a time per token: concurrent first requests share it instead of each
        # calling the API (single flight). Entries are dropped when no caller waits anymore.
        self._inflight: dict[str, tuple[anyio.Lock, int]] = {}

    def _http(self) -> httpx.AsyncClient:
        # Built on first use: a bad CA file then fails one review (closed), not the whole process.
        if self._client is None:
            context = cluster_ssl_context(self._ca_path)
            self._client = httpx.AsyncClient(base_url=self._api_url, verify=context, timeout=self._timeout)
        return self._client

    async def verify_token(self, token: str) -> AccessToken | None:
        if not token:
            return None

        cached = self._cache.get(token)
        if cached is not None:
            return self._access_token(token, cached.username, cached.claims)

        key = _key(token)
        lock, waiters = self._inflight.get(key, (anyio.Lock(), 0))
        self._inflight[key] = (lock, waiters + 1)
        try:
            async with lock:
                return await self._verify_uncached(token)
        finally:
            lock, waiters = self._inflight[key]
            if waiters <= 1:
                del self._inflight[key]
            else:
                self._inflight[key] = (lock, waiters - 1)

    async def _verify_uncached(self, token: str) -> AccessToken | None:
        cached = self._cache.get(token)  # filled while we waited for the lock?
        if cached is not None:
            return self._access_token(token, cached.username, cached.claims)

        try:
            status = await self._review(token)
        except Exception as exc:  # noqa: BLE001 - fail closed on anything
            logger.error("token review unavailable: %s", type(exc).__name__)
            return None

        try:
            username, claims = self._check(status)
        except _Rejected as rejected:
            logger.info("token rejected reason=%s", rejected.reason)
            return None

        self._cache.put(token, username, self._audience, claims)
        return self._access_token(token, username, claims)

    async def _review(self, token: str) -> dict[str, Any]:
        own_token = (await anyio.Path(self._token_path).read_text()).strip()
        response = await self._http().post(
            TOKEN_REVIEW_PATH,
            json={
                "apiVersion": "authentication.k8s.io/v1",
                "kind": "TokenReview",
                "spec": {"token": token, "audiences": [self._audience]},
            },
            headers={"Authorization": f"Bearer {own_token}"},
        )
        response.raise_for_status()
        status = response.json().get("status")
        if not isinstance(status, dict):
            raise ValueError("TokenReview answer has no status")
        return status

    def _check(self, status: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        if status.get("authenticated") is not True:
            raise _Rejected("not_authenticated")
        if self._audience not in (status.get("audiences") or []):
            raise _Rejected("wrong_audience")
        user = status.get("user") or {}
        if user.get("username") != self._allowed:
            raise _Rejected("wrong_identity")

        extra = user.get("extra") or {}
        claims: dict[str, Any] = {}
        for claim, field in (("pod_name", _POD_NAME), ("pod_uid", _POD_UID)):
            values = extra.get(field)
            if values:
                claims[claim] = values[0]
        return self._allowed, claims

    def _access_token(self, token: str, username: str, claims: dict[str, Any]) -> AccessToken:
        return AccessToken(
            token=token,
            client_id=username,
            subject=username,
            scopes=[],
            expires_at=None,
            resource=self._audience,
            claims=claims,
        )

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
