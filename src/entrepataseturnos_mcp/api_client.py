"""Calls to the entrePatasETurnos API on behalf of the person the agent serves (spec 004, research R1/R3/R4).

The person's API access token arrives in the `tools/call` request's `_meta` under CREDENTIAL_META_KEY, out
of the model's sight, and is forwarded unchanged as `Authorization: Bearer`. Nothing here keeps it: not in
logs, not in a cache, not in a result. One request per tool call; nothing is retried.
"""

import json
import logging
from collections.abc import Mapping
from contextvars import ContextVar
from typing import Any, Literal

import anyio
import httpx
import mcp_types as types
from mcp.server.mcpserver import Context

from entrepataseturnos_mcp import __version__
from entrepataseturnos_mcp.settings import Settings

logger = logging.getLogger("entrepataseturnos_mcp.api")

CREDENTIAL_META_KEY = "br.com.entrepataseturnos/api-token"  # noqa: S105 - a key name, not a secret
MAX_CREDENTIAL_LENGTH = 8192

Outcome = Literal["ok", "refused", "unavailable", "error"]
Category = Literal[
    "missing_credential",
    "invalid_input",
    "not_authenticated",
    "not_allowed",
    "not_found",
    "conflict",
    "unavailable",
    "upstream_error",
]

# The logging middleware puts a fresh dict here for each tools/call; the tool writes {"outcome": ...} into
# it. A shared holder (not a value set by the tool) survives any context copy between the two.
outcome_holder: ContextVar[dict[str, Outcome] | None] = ContextVar("entrepataseturnos_tool_outcome", default=None)

_UNAVAILABLE_STATUSES = frozenset({502, 503, 504})
_MESSAGES = {
    "missing_credential": "Não foi possível identificar a pessoa atendida. Peça para ela entrar no app novamente.",
    "unavailable": "O serviço do entre Patas e Turnos não respondeu. Tente novamente em instantes.",
    "upstream_error": "O serviço do entre Patas e Turnos encontrou um erro inesperado.",
}


def set_outcome(outcome: Outcome) -> None:
    holder = outcome_holder.get()
    if holder is not None:
        holder["outcome"] = outcome


def strip_links(value: Any) -> Any:
    """Drop HAL `_links` at every depth: API navigation, useless to the model (research R4)."""
    if isinstance(value, dict):
        return {key: strip_links(item) for key, item in value.items() if key != "_links"}
    if isinstance(value, list):
        return [strip_links(item) for item in value]
    return value


def _json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def success(data: dict[str, Any]) -> types.CallToolResult:
    set_outcome("ok")
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=_json_text(data))], structured_content=data
    )


def failure(
    category: Category,
    *,
    status: int | None = None,
    error: str | None = None,
    message: str | None = None,
    extra: Mapping[str, Any] | None = None,
) -> types.CallToolResult:
    payload: dict[str, Any] = {
        "category": category,
        "status": status,
        "error": error,
        "message": message or _MESSAGES.get(category, ""),
    }
    for key, value in (extra or {}).items():
        if key not in payload and key != "_links":
            payload[key] = value
    if category == "unavailable":
        set_outcome("unavailable")
    elif category == "upstream_error":
        set_outcome("error")
    else:
        set_outcome("refused")
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=_json_text(payload))],
        structured_content=payload,
        is_error=True,
    )


def credential_from(ctx: Context[Any, Any]) -> str | None:
    """The person's token from the request `_meta`, or None when absent or not safe to put in a header."""
    meta = ctx.request_context.meta or {}
    value = meta.get(CREDENTIAL_META_KEY)
    if not isinstance(value, str) or not value or len(value) > MAX_CREDENTIAL_LENGTH:
        return None
    if any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
        return None
    return value


def _category_for(status: int) -> Category:
    if status in (400, 422):
        return "invalid_input"
    if status == 401:
        return "not_authenticated"
    if status == 403:
        return "not_allowed"
    if status == 404:
        return "not_found"
    if status == 409:
        return "conflict"
    if status in _UNAVAILABLE_STATUSES:
        return "unavailable"
    if 400 <= status < 500:
        return "invalid_input"
    return "upstream_error"


class ApiClient:
    """One pooled HTTP client per process; every call is independent (no cookies, cache or retries)."""

    def __init__(self, settings: Settings, http_client: httpx.AsyncClient | None = None) -> None:
        self._base_url = str(settings.api_base_url).rstrip("/")
        self._timeout = settings.api_timeout_seconds
        self._client = http_client
        # Local development only (settings allow it only with auth off): used when a call brings no token.
        self._default_token = settings.api_token.get_secret_value() if settings.api_token is not None else None

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(base_url=self._base_url, timeout=self._timeout, follow_redirects=False)
        return self._client

    async def call(
        self,
        ctx: Context[Any, Any],
        method: str,
        path: str,
        *,
        query: Mapping[str, Any] | None = None,
        body: Any = None,
        needs_credential: bool = True,
    ) -> types.CallToolResult:
        """Make one API request and turn the answer into a tool result (JSON body minus `_links`)."""
        answer = await self.request(ctx, method, path, query=query, body=body, needs_credential=needs_credential)
        if isinstance(answer, types.CallToolResult):
            return answer
        return success(strip_links(answer))

    async def request(
        self,
        ctx: Context[Any, Any],
        method: str,
        path: str,
        *,
        query: Mapping[str, Any] | None = None,
        body: Any = None,
        needs_credential: bool = True,
    ) -> dict[str, Any] | types.CallToolResult:
        """The API's JSON object on success (`{"ok": true}` for an empty answer), else an error result."""
        token = credential_from(ctx) or self._default_token
        if token is None and needs_credential:
            return failure("missing_credential")

        headers = {
            "Accept": "application/json",
            "User-Agent": f"entrepataseturnos-mcp/{__version__}",
            "X-Correlation-Id": str(ctx.request_id),
        }
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        params = {key: _query_value(value) for key, value in (query or {}).items() if value is not None}

        client = self._http()
        try:
            # httpx limits each phase (connect, write, read); this bounds the whole call (SC-006).
            with anyio.fail_after(self._timeout):
                response = await client.request(
                    method, path, params=params or None, json=body, headers=headers, timeout=self._timeout
                )
        except (httpx.TimeoutException, TimeoutError):
            logger.warning("api timeout method=%s", method)
            return failure("unavailable")
        except httpx.TransportError as exc:
            logger.warning("api unreachable method=%s error=%s", method, type(exc).__name__)
            return failure("unavailable")
        finally:
            client.cookies.clear()  # never carry one person's cookies into the next call

        return _interpret(response)

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()


def _query_value(value: Any) -> Any:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _interpret(response: httpx.Response) -> dict[str, Any] | types.CallToolResult:
    status = response.status_code
    if 200 <= status < 300:
        if status == 204 or not response.content:
            return {"ok": True}
        try:
            data = response.json()
        except ValueError:
            return failure("upstream_error", status=status)
        return data if isinstance(data, dict) else {"items": data}

    body: dict[str, Any] = {}
    try:
        parsed = response.json()
        if isinstance(parsed, dict):
            body = parsed
    except ValueError:
        pass

    category = _category_for(status)
    if category == "upstream_error" or (category == "unavailable" and not body):
        logger.warning("api error status=%d", status)
    error = body.get("error") if isinstance(body.get("error"), str) else None
    message = body.get("message") if isinstance(body.get("message"), str) else None
    extra = {key: value for key, value in body.items() if key not in ("error", "message")}
    return failure(category, status=status, error=error, message=message, extra=strip_links(extra))
