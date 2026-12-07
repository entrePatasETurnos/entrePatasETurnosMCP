# Research: entrePatasETurnos API as MCP Tools ("Patu")

**Feature**: 004-api-tools | **Date**: 2026-12-07

The spec left no open clarifications (both were answered on 2026-12-07). This file records the design choices the plan rests on. It checks them against the installed MCP SDK (`mcp==2.3.0`) and the API source (`entrePatasETurnosAPI` at `458035b`).

---

## R1: How the person's API credential travels with each call (FR-003, FR-004)

**Decision**: The agent puts the person's API access token in the `_meta` object of each `tools/call` request, under the key `br.com.entrepataseturnos/api-token`. The tool reads it from `ctx.request_context.meta` and forwards it to the API as `Authorization: Bearer <token>`. The server forwards it unchanged and keeps it for that one call only.

**Rationale**:
- **Per call, not per session.** The agent serves many people. One MCP session can carry calls for different people, so a per-session header would force one session per person, or risk mixing people up.
- **Invisible to the model.** `_meta` is not part of the tool's input schema, so the model never sees the token and cannot invent or swap one. The agent's code adds it next to the model's arguments. The SDK client supports this directly: `Client.call_tool(..., meta=...)`.
- **The `Authorization` header is taken.** On `/mcp` it already carries the agent's Kubernetes token (spec 001). Reusing it would mix "which client" with "which person".
- **Trust is still bounded.** Only the verified agent can reach `/mcp`, and the API verifies the JWT's signature, issuer and expiry on every call. A wrong or forged token gets the API's own 401.
- A reverse-DNS key follows MCP's `_meta` naming rule (vendor prefix with a slash) and cannot clash with the reserved `io.modelcontextprotocol/*` keys.

**Alternatives considered**:
- *A custom HTTP header such as `X-EPT-User-Token`*. Rejected: MCP clients set headers per connection, not per call, and the SDK documents headers as "client-supplied input, never an identity assertion".
- *A `token` argument on every tool*. Rejected: the model would read and write the credential. That is a leak path and a forgery path, and it breaks FR-015.
- *A server-side API account*. Ruled out by the clarification (Q1 = A).

**Shape checks**: The server only checks that the value is a non-empty string of at most 8 KiB, without whitespace or control characters, so it can go into a header safely. It does not decode the JWT; the API is the authority (FR-002). A missing or malformed value gives `missing_credential` without any API call (FR-004).

---

## R2: How tools are written (FR-001, FR-013, FR-014, FR-018)

**Decision**: There is one small, explicitly typed async function per tool, grouped by area in `tools/<area>.py`. Each function:
- declares its inputs with `Annotated[..., Field(description=..., limits)]`, so the input schema is exact and passes `mypy --strict`;
- calls the single shared `ApiClient.call(method, path, query, body, ctx)` helper;
- is registered with `@mcp.tool(name=..., title=..., description=..., annotations=ToolAnnotations(...))`.

A table, `tools/inventory.py`, lists every tool name with its HTTP method and path template. The inventory test compares the registered tools with this table, and the table with the spec's Capability Inventory counts.

**Rationale**: Hand-written functions give the model precise schemas (enums, ranges, formats) and readable descriptions, which a generic generator cannot. The functions are tiny because all the HTTP, credential and error work sits in one helper. The table makes "exactly one tool per operation" checkable (FR-018).

**Alternatives considered**:
- *Generating tools at runtime from the API's OpenAPI document*. Rejected: the API does not publish OpenAPI for these resources. Descriptions and annotations would be generic, and the tool set would change silently when the API changes, which breaks FR-018's "deliberate change".
- *One generic `api_call(method, path, body)` tool*. Rejected: the model could reach any route, including out-of-scope ones (FR-010), and there are no per-operation markers.

---

## R3: The HTTP client to the API (FR-007, FR-015)

**Decision**: The server keeps one shared `httpx.AsyncClient`, created when the app starts and closed when it stops (in `app.py`'s existing lifespan wrapper). It is configured as follows:
- `base_url = MCP_API_BASE_URL` and `timeout = MCP_API_TIMEOUT_SECONDS`, both existing settings;
- `follow_redirects=False`;
- default headers `Accept: application/json` and `User-Agent: entrepataseturnos-mcp/<version>`;
- `X-Correlation-Id` set to the MCP request id, so logs on both sides can be matched;
- no retries, no cache, and no cookies kept between calls.

**Rationale**: One pooled client per process is httpx's recommended use. With no retries, a change is never sent twice (FR-007). Without cookies, no state can leak from one person's call to the next (FR-003). The two settings already exist (spec 001, "used by future tools").

**Alternatives considered**: A client per call (no connection reuse, slower). Retrying idempotent GETs (left out: the spec says never retry changes, and a single rule is simpler; the agent can call again).

---

## R4: Result and error shape (FR-005, FR-006, FR-007, FR-017)

**Decision**:
- **Success**: the tool returns the API's JSON body as a `dict[str, Any]`. The SDK sends it both as `structuredContent` and as JSON text.
  - HAL `_links` are removed from the answer. They are API navigation, useless to the model, and they waste tokens.
  - `204 No Content` answers become `{"ok": true}`.
- **Failure**: the tool returns a `CallToolResult` with `is_error=True`, whose text and `structuredContent` are both one JSON object: `{"category", "status", "error", "message", "fields"?}`.
  - *Changed during implementation*: the plan said to raise `ToolError`, but the SDK prefixes that message with "Error executing tool <name>: ", so the model would get a string, not JSON. Returning the result directly keeps the JSON clean, adds structured content, and still leaves the session usable.

| Category | When |
|---|---|
| `missing_credential` | No or malformed `_meta` token, on a tool that needs one. The API is not called. |
| `invalid_input` | API 400 / 422 (the API's `fields` map is passed on) |
| `not_authenticated` | API 401 |
| `not_allowed` | API 403 |
| `not_found` | API 404 |
| `conflict` | API 409 (capacity, overlap or state transition; the API's extra fields such as `petIds` and `interval` are passed on) |
| `unavailable` | Connection error, timeout, or API 502/503/504 |
| `upstream_error` | Any other API status ≥ 500, or a body that is not JSON |

- **Logging**: the per-call log line keeps its fields. Its outcome now has four values: `ok`, `refused` (an API 4xx or `missing_credential`), `unavailable`, or `error` (anything else).
  - The tool sets the outcome in a `contextvars.ContextVar` that the existing `tool_call_logging` middleware reads. When nothing is set, the middleware keeps its current `ok`/`error` rule, so `hello` is unchanged.
  - Arguments, tokens and bodies are never logged (FR-015).
  - The API's 4xx `message` comes from the API, in Portuguese, and is passed through as-is: the model explains it to the person.

**Rationale**: An error result the model can read field by field, with the API's own code and message. The session stays usable (spec 001 FR-005).

**Outcome reporting**: the middleware puts a fresh dict in a `ContextVar` before each `tools/call`, and the tool writes its outcome into that dict. A shared holder survives any context copy between middleware and tool, whereas a value set by the tool itself would not.

**Deadline**: httpx limits each phase (connect, write, read) separately, so the client also wraps each call in `anyio.fail_after(MCP_API_TIMEOUT_SECONDS)`. This bounds the whole call (SC-006).

**Alternatives considered**: Returning a `CallToolResult` built by hand. Rejected: more code, and it bypasses the SDK's error accounting.

---

## R5: Pet photos (FR-009)

**Decision**:
- **`pets_photo_get`**: the tool decodes the API's base64 `data` and returns it as image content (`Image(data=..., format=jpeg|png|webp)`), plus a small structured summary (id, content type, size, creation time).
- **`pets_photo_add`**: the tool accepts `data` either as a `data:image/(jpeg|png|webp);base64,…` URL or as plain base64, matching the API's `PhotoDecoder`, and forwards it unchanged.

**Size limit**: The API accepts up to 5 MiB decoded, at most 10 photos per pet. The MCP request body limit (`MCP_MAX_REQUEST_BYTES`, default 1 MiB, maximum 4 MiB) is lower, so the effective upload limit is about 750 KB at the default and about 3 MB at 4 MiB. The tool description states the limit. A larger body is refused by the transport with 413 before any tool code runs. The plan does not raise the setting's maximum: that would loosen spec 001's limit, which is out of scope here. Operators who need larger photos can set `MCP_MAX_REQUEST_BYTES` up to 4 MiB.

**Rationale**: Image content lets a client show the photo, and it costs the model far fewer tokens than base64 text.

---

## R6: Agent identity in `initialize` (FR-012)

**Decision**: `MCPServer(name="patu", title="Patu, entre Patas e Turnos", description=<pt-BR description>, instructions=<instructions>, version=__version__)`.
- `serverInfo.name` changes from `entrepataseturnos` to `patu`. It is a machine name, so it stays short and lowercase.
- The `test_mcp_protocol.py` assertion changes to match.
- The instructions text lives in `src/entrepataseturnos_mcp/agent_profile.py`, so it is reviewed as one piece. The full text is in [contracts/mcp-server-identity.md](contracts/mcp-server-identity.md).

**Rationale**: MCP 2.3.0's `Implementation` has `title` and `description`, so the display name and description reach the client in the protocol's own fields, not only inside the instructions.

---

## R7: Behaviour markers (FR-014)

**Decision**: Each tool gets `ToolAnnotations(read_only_hint, destructive_hint, idempotent_hint, open_world_hint=False)`, following these rules:
- **read-only**: tools whose API operation changes nothing, including `pets_search`, which uses POST only to keep the email out of the URL;
- **destructive**: delete, remove, cancel, deny, role change, and an account edit that may change a role;
- **idempotent**: PUT and DELETE operations and all reads. Approve, deny, complete and cancel are not idempotent, because the second call is refused as an invalid transition;
- **open-world** is false for every tool: tools touch only entrePatasETurnos data.

The full table is in [contracts/mcp-tools.md](contracts/mcp-tools.md). A unit test checks the markers against the table.

---

## R8: Input limits that mirror the API (FR-002)

The schemas copy only the limits the API documents. The API remains the authority, and anything subtler (business days, capacity, Brasília dates not in the past) is left for the API to refuse.

| Input | Schema limit | API source |
|---|---|---|
| `page` | integer ≥ 0 | every paged resource |
| `size` | integer 1–100 (default 20) | `MAX_PAGE_SIZE = 100` |
| pet `name` | 1–100 chars | `PetValidation.NAME_MAX` |
| pet `gender` | `MALE` \| `FEMALE` | `Gender` |
| pet `species` | `DOG` \| `CAT` | `PetValidation` |
| pet `age` | integer 0–40 | `PetValidation.AGE_MAX` |
| stay `petIds` | 1–50 positive integers | `BookingValidation.MAX_PETS` |
| `pets` (count) | 1–50 | `MAX_PETS` |
| `nights` | 1–90 | `MAX_NIGHTS` |
| dates | `YYYY-MM-DD` | `LocalDate` |
| date-times | ISO-8601 with offset, e.g. `2026-12-12T10:00:00-03:00` | `Instant` / `OffsetDateTime` |
| booking/bath `status` filter | `registered`, `approved`, `denied`, `completed`, `cancelled` (baths: no `cancelled`) | `BookingStatus`, `AppointmentStatus` (serialized lowercase) |
| account `role` | `ADMINISTRATOR` \| `CLIENT` | `Role` |
| account `status` filter | `ACTIVE` \| `PENDING_EMAIL_VERIFICATION` \| `DISABLED` | `AccountResource.STATUSES` |
| deny `reason` (cancel: optional) | 1–1000 chars | `BookingValidation.REASON_MAX` |
| `role_change_id` | UUID | `RoleChangeReadResource` |

**Resolved during implementation (T030)**, by reading the API at `458035b`:
- **Status filters accept lowercase only.** `BookingStatus.fromApi` and `AppointmentStatus.fromApi` compare against `apiName()`, which is `name().toLowerCase()`.
- **Deny and cancel reasons allow at most 1000 characters.** That is `BookingValidation.REASON_MAX`; bath denial reuses `BookingValidation.reason`. A deny reason must be non-blank. A cancel reason is optional.
- **List `from`/`to` filters are date-times with an offset, not dates.** `BookingValidation.range` parses moments for stay and bath lists and for stay availability. Only `stays_free_dates` (`from`/`to`) and `stays_check_out_times` (`to`) take plain dates.
- **All `stays_free_dates` inputs are optional.** The API defaults to today plus 29 days, 1 pet, 1 night.
- **An account name allows at most 255 characters** (`AccountResource.NAME_MAX`).
- **Range inputs are named `start`/`end`/`until`**, because `from` is a Python keyword. The SDK shows a pydantic alias in the schema but fails when the aliased argument is sent. The tools map them to the API's `from`/`to`.

---

## R9: Testing without a live API

**Decision**: Tool tests use `httpx.MockTransport`, injected into the `ApiClient`, which plays the API.
- **Each tool**: a request test checks the method, path, query, body and `Authorization: Bearer` header the tool sends.
- **Each error category**: a test maps a canned API answer to the right category.
- **Protocol level**: tests call the tools over the in-memory MCP client with `meta`, reusing the `tests/conftest.py` pattern.
- **Inventory and markers**: one test each (FR-018, SC-005).
- **Secrets in logs**: one test checks that no token or body appears in `caplog` (SC-007).

An optional end-to-end check against a running API (`./run.sh` in the API repo) is described in [quickstart.md](quickstart.md). It is not part of CI.
