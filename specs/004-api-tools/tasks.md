---

description: "Task list for feature 004-api-tools: entrePatasETurnos API as MCP tools (Patu)"
---

# Tasks: entrePatasETurnos API as MCP Tools ("Patu")

**Input**: Design documents from `/specs/004-api-tools/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/ (mcp-tools.md, api-credential.md, mcp-server-identity.md), quickstart.md

**Tests**: Included. The spec requires automated checks: FR-018, SC-001, SC-004, SC-005 and SC-007. Specs 001–003 also follow a test-first convention. In each story, write the tests first and confirm they fail.

**Organization**: Tasks are grouped by user story, so each story can be built and tested on its own.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: The user story the task belongs to (US1, US2 or US3)

## Path Conventions

Single project: `src/entrepataseturnos_mcp/` and `tests/` at the repository root (plan.md → Project Structure).

**Shared conventions, applied by every tool task below** (from contracts/mcp-tools.md and research R2/R4/R7/R8):

- **Shape**: a tool is an `async def` registered with `@mcp.tool(name=..., title=..., description=..., annotations=ToolAnnotations(read_only_hint=..., destructive_hint=..., idempotent_hint=..., open_world_hint=False))`. It takes `ctx: Context` and calls `api.call(ctx, method, path, query=..., body=...)`.
- **Inputs**: every input uses `Annotated[..., Field(description=..., limits)]`.
  - Python input names are snake_case. API query and body names are camelCase: `checkIn`, `checkOut`, `petIds`, `petId`, `startsAt`, `ownerEmail`, `booking`.
  - Shared types:
    - `id`, `pet_id`, `photo_id`, `user_id`: `int`, `ge=1`
    - `page`: `int`, `ge=0`, default `0`
    - `size`: `int`, `ge=1, le=100`, default `20`
    - `date`: `str`, pattern `^\d{4}-\d{2}-\d{2}$`
    - `datetime`: `str`, ISO-8601 with offset, e.g. `2026-12-12T10:00:00-03:00`
  - Optional query inputs are left out of the request when `None`.
- **Descriptions**: one or two plain sentences that start with what the tool does and end with who may use it, "(owner or administrator)" or "(administrator only)" (FR-013).
- **Tool modules**: each one exposes `register(mcp: MCPServer, api: ApiClient) -> None`.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Confirm the baseline and create empty modules, so later tasks can run in parallel without file clashes.

- [X] T001 Run `uv run pytest && uv run ruff check . && uv run mypy` on branch `004-api-tools` and confirm everything passes before any change. This is the spec 003 baseline.
- [X] T002 Create empty modules, each with a one-line docstring naming the spec 004 area:
  - `src/entrepataseturnos_mcp/api_client.py`
  - `src/entrepataseturnos_mcp/agent_profile.py`
  - `src/entrepataseturnos_mcp/tools/inventory.py`, `platform.py`, `pets.py`, `stays.py`, `baths.py`, `events.py` and `accounts.py`
  - empty test files `tests/unit/test_api_client.py`, `tests/unit/test_tool_inventory.py`, `tests/unit/test_tool_logging.py`, `tests/contract/test_tools_requests.py` and `tests/contract/test_tools_results.py`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The credential, the HTTP client, the error mapping, outcome logging, the inventory and the test fixtures. Every tool depends on these.

**⚠️ CRITICAL**: No user-story work can start until this phase is complete.

### Tests for the foundation (write first, confirm they fail)

- [X] T003 [P] Write `tests/unit/test_api_client.py`, using `httpx.MockTransport` as the fake API. It asserts that:
  - (a) `_meta["br.com.entrepataseturnos/api-token"]` is sent as `Authorization: Bearer <token>`, together with `Accept: application/json`, `User-Agent: entrepataseturnos-mcp/<version>` and `X-Correlation-Id` set to the MCP request id;
  - (b) a token that is absent, not a string, empty, longer than 8192 characters, or holds whitespace or control characters gives a `ToolError` with `category: missing_credential`, and the fake API receives **zero** requests;
  - (c) with `needs_credential=False`, a call goes ahead without a token, and still forwards one when it is present;
  - (d) status mapping: 400/422 → `invalid_input` (the API `fields` are kept), 401 → `not_authenticated`, 403 → `not_allowed`, 404 → `not_found`, 409 → `conflict` (extra fields such as `petIds`, `petId` and `interval` are kept), 502/503/504, `httpx.ConnectError` and `httpx.TimeoutException` → `unavailable` with `status: null` when the API was not reached, other 5xx or a body that is not JSON → `upstream_error`;
  - (e) each error payload is JSON with keys `category`, `status`, `error`, `message` and, optionally, `fields`, and never contains the token;
  - (f) a 2xx JSON body is returned with every `_links` key removed at every depth, and a 204 returns `{"ok": true}`;
  - (g) a POST that times out is sent exactly once (no retry, FR-007);
  - (h) no redirect is followed, and no cookie set by the API is sent on the next call.
- [X] T004 [P] Write `tests/unit/test_tool_logging.py`. It asserts the log line `tool=<name> outcome=<v> duration_ms=<n> client=<id>`, where `<v>` is:
  - `ok` for API 2xx;
  - `refused` for API 4xx and `missing_credential`;
  - `unavailable` for a connection error, timeout or 502–504;
  - `error` otherwise.

  Also assert that `hello` still logs `ok` and `error` as before (the outcome ContextVar is unset). Register a throwaway test tool on a test-built server that calls `api.call` against the fake API.

### Implementation for the foundation

- [X] T005 Implement `src/entrepataseturnos_mcp/api_client.py` (research R1, R3 and R4; data-model §2–§5):
  - **Constants**: `CREDENTIAL_META_KEY = "br.com.entrepataseturnos/api-token"`, `MAX_CREDENTIAL_LENGTH = 8192`.
  - **Outcome**: `outcome_var: ContextVar[Literal["ok","refused","unavailable","error"] | None]`.
  - **`class ApiClient`**:
    - `__init__(settings, http_client: httpx.AsyncClient | None = None)`: creates the client lazily with `base_url=str(settings.api_base_url)`, `timeout=settings.api_timeout_seconds`, `follow_redirects=False`, and a fresh empty cookie jar per request (or `cookies` cleared after every request).
    - `async call(ctx, method, path, *, query=None, body=None, needs_credential=True) -> dict[str, Any]`: reads the token from `ctx.request_context.meta`, sends exactly one request, maps the result as described in T003, sets `outcome_var` and raises `mcp.server.mcpserver.exceptions.ToolError(json.dumps(payload, ensure_ascii=False))` on failure.
    - `async call_raw(...)`: the same, but returns the parsed JSON without `_links` stripping, for the photo tool.
    - `async aclose()`.
  - **Never log** the token, the arguments or the bodies (FR-015).
- [X] T006 Update `tool_call_logging` in `src/entrepataseturnos_mcp/tools/__init__.py`: reset `outcome_var` to `None` before `call_next`, then use its value when set, and fall back to the current `isError` rule otherwise. Change `register_tools(mcp)` to `register_tools(mcp, api: ApiClient)`, which calls `hello.register(mcp)` and then each area module's `register(mcp, api)` (the modules are filled in later; leave the calls in place). Depends on T005.
- [X] T007 Update `src/entrepataseturnos_mcp/app.py`:
  - `build_mcp(settings, verifier=None, api: ApiClient | None = None)` creates `ApiClient(settings)` when none is given and passes it to `register_tools`;
  - `build_app` accepts and forwards `api` too;
  - the existing lifespan wrapper calls `await api.aclose()` next to the verifier's `aclose`.

  No new routes (FR-016). Depends on T005 and T006.
- [X] T008 [P] Implement `src/entrepataseturnos_mcp/tools/inventory.py`:
  - a frozen dataclass `ToolSpec(name, method, path, area, who, needs_credential, read_only, destructive, idempotent)`;
  - `INVENTORY: tuple[ToolSpec, ...]` with all **43** rows, copied exactly from `specs/004-api-tools/contracts/mcp-tools.md`: names, HTTP methods, paths with `{pet_id}`/`{photo_id}`/`{id}`/`{user_id}`/`{role_change_id}` placeholders, Who (`anyone`/`own`/`admin`) and the RO/D/I markers;
  - `needs_credential=False` only for `info_get`;
  - `EXCLUDED_PATH_PREFIXES = ("/v1/auth/", "/v1/users/verify-email", "/v1/users/resend-verification", "/v1/users/me/push-devices")`.
- [X] T009 Extend `tests/conftest.py` with:
  - a `fake_api` fixture: an `httpx.MockTransport` router that records every request (method, path, query, JSON body, headers) and answers with queued or default responses;
  - an `api_client` fixture that builds `ApiClient(settings, http_client=httpx.AsyncClient(transport=fake_api.transport, base_url="http://api.test"))`;
  - `OWNER_TOKEN` / `ADMIN_TOKEN` constants (fake JWT-shaped strings);
  - an async helper `call_tool(app_or_mcp, name, args, token=None)` that uses the in-memory MCP client with `meta={CREDENTIAL_META_KEY: token}` when a token is given.

  Depends on T005 and T007.
- [X] T010 Run T003 and T004. They now pass, and the existing suites (`test_hello.py`, `test_mcp_protocol.py`, `test_route_inventory.py`, etc.) still pass.

**Checkpoint**: The foundation is ready. US1, US2 and US3 can now start; their area modules are separate files.

---

## Phase 3: User Story 1 - A pet owner books care through the agent (Priority: P1) 🎯 MVP

**Goal**: An owner can manage their pets and photos, find free slots, and create, read, update, cancel and delete stays and baths. Every call uses their own token.

**Independent Test**: Call each owner tool through the MCP client against the fake API, using `OWNER_TOKEN`. Each one sends the request in contracts/mcp-tools.md and returns the API body, minus `_links`. A photo read returns image content. Refusals arrive as categorized errors. (quickstart §1 and §3 step 5)

### Tests for User Story 1 (write first, confirm they fail)

- [X] T011 [P] [US1] In `tests/contract/test_tools_requests.py`, add one parametrized case per owner tool. Each case gives the tool name, the arguments, and the expected method, path, query and JSON body. The tools are:
  - `info_get`, `profile_me`
  - `pets_list`, `pets_list_all`, `pets_register`, `pets_get`, `pets_update`, `pets_remove`, `pets_photo_add`, `pets_photo_get`, `pets_photo_remove`
  - `stays_create`, `stays_get`, `stays_update`, `stays_delete`, `stays_list_mine`, `stays_availability`, `stays_free_dates`, `stays_check_in_times`, `stays_check_out_times`, `stays_cancel`
  - `baths_create`, `baths_get`, `baths_update`, `baths_delete`, `baths_list_mine`, `baths_availability`

  Assert:
  - `Authorization: Bearer OWNER_TOKEN`;
  - optional query inputs are left out when not given;
  - `stays_cancel` without `reason` sends **no body**, and with `reason` sends `{"reason": ...}`;
  - `info_get` with no token still calls `GET /v1/info`.
- [X] T012 [P] [US1] In `tests/contract/test_tools_results.py`, assert that:
  - `pets_list` returns `structuredContent` with `items` and `page` (`number`, `size`, `totalItems`, `totalPages`) and no `_links` (FR-005, FR-008);
  - `pets_remove` on a 204 returns `{"ok": true}`;
  - `pets_photo_get` returns an `ImageContent` with the decoded bytes and mimeType `image/jpeg` (also test `png` and `webp`), plus the summary `{id, contentType, sizeBytes, createdAt}` without `data` (FR-009);
  - `stays_create` on an API 409 capacity answer returns `isError: true` with `category: conflict` and the API's `interval`;
  - `pets_register` with `age: 41` or `gender: "X"` is rejected by the input schema, and the fake API receives zero requests (FR-002 edge case);
  - any owner tool without a token returns `missing_credential` (FR-004).

### Implementation for User Story 1

- [X] T013 [P] [US1] Implement `src/entrepataseturnos_mcp/tools/platform.py`:
  - `info_get`: GET `/v1/info`, `needs_credential=False`, RO I.
  - `profile_me`: GET `/v1/users/me`, RO I.

  Descriptions are verbatim from contracts/mcp-tools.md §Platform and profile.
- [X] T014 [P] [US1] Implement the owner pet tools in `src/entrepataseturnos_mcp/tools/pets.py`:
  - `pets_list` (GET `/v1/pets`, `page`, `size`; RO I)
  - `pets_list_all` (GET `/v1/pets/all`; RO I)
  - `pets_register` (POST `/v1/pets`; no markers). Body `{name, gender, species, age}`, with:
    - `name`: `str`, `min_length=1, max_length=100`
    - `gender`: `Literal["MALE","FEMALE"]`
    - `species`: `Literal["DOG","CAT"]`
    - `age`: `int`, `ge=0, le=40`, "whole years"
  - `pets_get` (GET `/v1/pets/{pet_id}`; RO I)
  - `pets_update` (PUT `/v1/pets/{pet_id}`, same four fields, full replacement; I)
  - `pets_remove` (DELETE `/v1/pets/{pet_id}`; D I)
  - `pets_photo_add` (POST `/v1/pets/{pet_id}/photos`, body `{"data": data}`)
    - `data` is a `str` matching either `^data:image/(jpeg|png|webp);base64,` or plain base64, forwarded unchanged.
    - The description states "at most 10 photos per pet; image up to about 750 KB with the default server request limit (MCP_MAX_REQUEST_BYTES)" (research R5).
  - `pets_photo_get` (GET `/v1/pets/{pet_id}/photos/{photo_id}`; RO I) uses `api.call_raw` and returns `[Image(data=base64.b64decode(data), format=<jpeg|png|webp from contentType>), summary_dict]`.
  - `pets_photo_remove` (DELETE `/v1/pets/{pet_id}/photos/{photo_id}`; D I)

  Leave a marked place for `pets_search` (US2).
- [X] T015 [P] [US1] Implement the owner stay tools in `src/entrepataseturnos_mcp/tools/stays.py`:
  - `stays_create` (POST `/v1/accommodation-bookings`). Body `{petIds, checkIn, checkOut}`, with `pet_ids`: `list[int]`, `min_length=1, max_length=50`, items `ge=1`.
  - `stays_get` (GET `.../{id}`; RO I)
  - `stays_update` (PUT `.../{id}`, same body; I)
  - `stays_delete` (DELETE `.../{id}`; D I)
  - `stays_list_mine` (GET `.../me`; RO I). Query: `status`, `from`, `to`, `page`, `size`.
    - `status`: `Literal["registered","approved","denied","completed","cancelled"] | None`
    - `from` and `to` are dates; in Python, use `from_`/`to` with a `Field(alias=...)` or similar, so the schema shows `from`.
  - `stays_availability` (GET `.../availability`, `from`/`to` datetimes; RO I)
  - `stays_free_dates` (GET `.../free-dates`, `from`/`to` dates, `pets` `int` `ge=1, le=50`, `nights` `int` `ge=1, le=90`; RO I)
  - `stays_check_in_times` (GET `.../check-in-times`; RO I). Query: `date`, `pets`? (`ge=1, le=50`), `checkOut`? (datetime), `booking`? (`int` `ge=1`, input name `booking_id`).
  - `stays_check_out_times` (GET `.../check-out-times`; RO I). Query: `checkIn` (datetime), `pets`?, `to`? (date), `booking`?.
  - `stays_cancel` (PUT `.../{id}/cancel`; D). The input `reason` is optional, non-empty when given. No body is sent when it is absent.
    - The description says "an administrator cancelling someone else's booking must give a reason; only registered or approved stays before check-in can be cancelled".

  Leave a marked place for the admin tools (US2).
- [X] T016 [P] [US1] Implement the owner bath tools in `src/entrepataseturnos_mcp/tools/baths.py`:
  - `baths_create` (POST `/v1/bath-appointments`). Body `{petId, startsAt}`, with `pet_id` `int` `ge=1` and `starts_at` a datetime. The description says "use a start time returned by baths_availability".
  - `baths_get` (GET `.../{id}`; RO I)
  - `baths_update` (PUT `.../{id}`, same body; I)
  - `baths_delete` (DELETE `.../{id}`; D I). The description says "baths have no cancel; deleting is how an owner withdraws".
  - `baths_list_mine` (GET `.../me`; RO I). `status` is `Literal["registered","approved","denied","completed"] | None`; plus `from`/`to` dates, `page` and `size`.
  - `baths_availability` (GET `.../availability`, `date`; RO I)

  Leave a marked place for the admin tools (US2).
- [X] T017 [US1] Wire `platform`, `pets`, `stays` and `baths` into `register_tools` in `src/entrepataseturnos_mcp/tools/__init__.py`. Then run T011 and T012 until they pass. Depends on T013–T016.

**Checkpoint**: US1 is fully usable as an MVP. The agent can serve pet owners end to end.

---

## Phase 4: User Story 2 - Staff run the day through the agent (Priority: P2)

**Goal**: The administrator-only tools: pet search, the full stay and bath lists, approve/deny/complete, the day's events, accounts and role changes. A client token is always refused by the API and reported as `not_allowed`.

**Independent Test**: Call each admin tool with `ADMIN_TOKEN` against the fake API and check the request shapes. Then make the fake API answer 403 for `OWNER_TOKEN` and check that every admin tool returns `category: not_allowed`, with no fallback (SC-004; quickstart §3 step 6).

### Tests for User Story 2 (write first, confirm they fail)

- [X] T018 [P] [US2] In `tests/contract/test_tools_requests.py`, add parametrized cases for:
  - `pets_search` (POST `/v1/pets/search`, body `{"ownerEmail": ...}`)
  - `stays_list_all`, `stays_approve`, `stays_deny` (body `{"reason": ...}`), `stays_complete`
  - `baths_list_all`, `baths_approve`, `baths_deny`, `baths_complete`
  - `events_day` (GET `/v1/events?date=YYYY-MM-DD`, exactly one `date`)
  - `accounts_list` (query `role`, `status`, `page`, `size`), `accounts_get`, `accounts_registration_get` (GET `/v1/users/{user_id}/registration`)
  - `accounts_edit` (PATCH `/v1/users/{user_id}`; only the fields given are sent; the schema rejects a call with neither `name` nor `role`)
  - `roles_change` (PUT `/v1/users/{user_id}/role`, body `{"role": ...}`), `roles_change_get` (GET `/v1/role-changes/{uuid}`)
- [X] T019 [P] [US2] In `tests/contract/test_tools_results.py`, add a test parametrized over every admin tool (`INVENTORY` rows with `who == "admin"`): when the fake API answers `403 {"error":"forbidden","message":"..."}`, the tool returns `isError: true`, `category: not_allowed`, `status: 403`. The fake API receives exactly one request, carrying the **same** token that was given (no escalation, FR-003, SC-004).
- [X] T020 [P] [US2] In `tests/contract/test_tools_results.py`, add a test that `events_day` returns `{date, pets: [{id, name, photoUrl, stays, baths}]}` with no `_links` at any depth (acceptance scenario US2-1).

### Implementation for User Story 2

- [X] T021 [P] [US2] Add `pets_search` to `src/entrepataseturnos_mcp/tools/pets.py`: POST `/v1/pets/search`, input `owner_email` (`str`, email pattern, `max_length=254`) sent as `{"ownerEmail"}`, RO I. The description ends with "(administrator only)".
- [X] T022 [P] [US2] Add the admin stay tools to `src/entrepataseturnos_mcp/tools/stays.py`:
  - `stays_list_all` (GET `/v1/accommodation-bookings`, same filters as `stays_list_mine`; RO I)
  - `stays_approve` (PUT `.../{id}/approve`; no markers; description "only a registered stay can be approved")
  - `stays_deny` (PUT `.../{id}/deny`; D). `reason` is a `str` with `min_length=1`; set the maximum from the API after T030.
  - `stays_complete` (PUT `.../{id}/complete`; "only an approved stay")
- [X] T023 [P] [US2] Add the admin bath tools to `src/entrepataseturnos_mcp/tools/baths.py`:
  - `baths_list_all` (GET `/v1/bath-appointments`; RO I)
  - `baths_approve` (PUT `.../{id}/approve`)
  - `baths_deny` (PUT `.../{id}/deny`; D; `reason` with `min_length=1`)
  - `baths_complete` (PUT `.../{id}/complete`)
- [X] T024 [P] [US2] Implement `src/entrepataseturnos_mcp/tools/events.py`: `events_day`, GET `/v1/events`, query `{"date": date}` (a single `str` date), RO I. The description says "one business day's approved and completed stays and baths, grouped by pet (administrator only)".
- [X] T025 [P] [US2] Implement `src/entrepataseturnos_mcp/tools/accounts.py`:
  - `accounts_list` (GET `/v1/users`; RO I). Query `role`? (`Literal["ADMINISTRATOR","CLIENT"]`), `status`? (`Literal["ACTIVE","PENDING_EMAIL_VERIFICATION","DISABLED"]`), `page`, `size`.
  - `accounts_get` (GET `/v1/users/{user_id}`; RO I)
  - `accounts_edit` (PATCH `/v1/users/{user_id}`; D I). `name`? is a non-blank `str` and `role`? is the role `Literal`. At least one is required (a pydantic model validator or a runtime check that raises a `ToolError` with `invalid_input` before any request). Only the fields given are sent.
  - `accounts_registration_get` (GET `/v1/users/{user_id}/registration`; RO I)
  - `roles_change` (PUT `/v1/users/{user_id}/role`, body `{"role": role}`; D I). The description says "changes take effect immediately; read the result with roles_change_get".
  - `roles_change_get` (GET `/v1/role-changes/{role_change_id}`; `role_change_id` is a `uuid.UUID` rendered as a string; RO I)
- [X] T026 [US2] Wire `events` and `accounts` into `register_tools` in `src/entrepataseturnos_mcp/tools/__init__.py`. Then run T018–T020 until they pass. Depends on T021–T025.

**Checkpoint**: US1 and US2 together cover all 43 API operations.

---

## Phase 5: User Story 3 - The agent knows who it is and what it can do (Priority: P3)

**Goal**: `initialize` presents Patu. Every tool has a description, described inputs and correct read-only/destructive/idempotent markers.

**Independent Test**: Connect with the in-memory MCP client (or the MCP Inspector, quickstart §2). Check `serverInfo` and `instructions` against contracts/mcp-server-identity.md. List the tools and check them against `INVENTORY`.

### Tests for User Story 3 (write first, confirm they fail)

- [X] T027 [P] [US3] Update `tests/contract/test_mcp_protocol.py` to assert:
  - `init.server_info.name == "patu"`, replacing `"entrepataseturnos"`;
  - `server_info.title == "Patu, entre Patas e Turnos"`;
  - `server_info.description` and `init.instructions` equal the texts in `agent_profile`, and those match contracts/mcp-server-identity.md verbatim;
  - `tools/list` returns 44 tools.
- [X] T028 [P] [US3] Write `tests/unit/test_tool_inventory.py` (FR-010, FR-013, FR-014, FR-018, SC-001, SC-005). Assert that:
  - `INVENTORY` has exactly 43 rows, with per-area counts `platform=1, profile=1, pets=10, stays=14, baths=10, events=1, accounts=4, roles=2`;
  - names are unique and match `^[a-z]+(_[a-z]+)+$`;
  - no two rows share `(method, path)`;
  - no path starts with any `EXCLUDED_PATH_PREFIXES`, and no row is `POST /v1/users`;
  - the registered tool names equal `{spec.name for spec in INVENTORY} | {"hello"}`, and the failure message names any extra or missing tool;
  - each registered tool's annotations match its row (`read_only_hint`, `destructive_hint`, `idempotent_hint`, `open_world_hint is False`), and `read_only` and `destructive` are never both true;
  - every tool has a non-empty description ending in "(owner or administrator)", "(administrator only)" or "(anyone)" (`hello` is exempt), and every property in every `inputSchema` has a non-empty `description`;
  - no tool's input schema has a property named `token`, `password`, `refresh_token`, `id_token` or `authorization`.

### Implementation for User Story 3

- [X] T029 [US3] Implement the identity in `src/entrepataseturnos_mcp/agent_profile.py`:
  - `NAME = "patu"`, `TITLE = "Patu, entre Patas e Turnos"`;
  - `DESCRIPTION` = the pt-BR text, and `INSTRUCTIONS` = the instructions block, both verbatim from `specs/004-api-tools/contracts/mcp-server-identity.md`.

  In `src/entrepataseturnos_mcp/app.py`:
  - replace `SERVER_NAME` and `SERVER_INSTRUCTIONS` with these constants;
  - pass `name=NAME, title=TITLE, description=DESCRIPTION, instructions=INSTRUCTIONS` to `MCPServer`.

  In `src/entrepataseturnos_mcp/tools/hello.py`, change the description to "Greet someone. Connectivity check only: proves the server answers." Then fix any markers or descriptions that T028 flags in the area modules, and run T027 and T028 until they pass.

**Checkpoint**: All three stories work. The tool set and the identity match the contracts.

---

## Phase 6: Polish & Cross-Cutting Concerns

- [X] T030 Resolve research R8's open items by reading the `../entrePatasETurnosAPI` source at `458035b`:
  1. Do the `status` query filters of `BookingResource.mine/all` and `AppointmentResource.mine/all` accept lowercase, uppercase or both? Adjust the `Literal`s in `stays.py` and `baths.py` to what the API accepts.
  2. What is the maximum length of the deny and cancel `reason` in `BookingValidation` and the bath validation? Set `max_length` on `stays_deny`, `stays_cancel` and `baths_deny`.

  Record the answers in `specs/004-api-tools/research.md` R8 and update the T011/T018 cases.
- [X] T031 [P] Add a secrets test to `tests/unit/test_tool_logging.py` (FR-015, SC-007). Run `pets_photo_add`, `stays_create` and an `accounts_edit`, each with a distinctive token, photo data and a CPF-like string in the fake API's answer, at log level DEBUG. Assert that none of these strings appears in `caplog.text`.
- [X] T032 [P] Add an availability test to `tests/unit/test_api_client.py` (SC-006). With `api_timeout_seconds=0.2` and a fake transport that sleeps for 1 s, a tool returns `unavailable` in under 1.2 s.
- [X] T033 [P] Update `README.md`:
  - add a "Tools (Patu)" section that lists the 8 areas and points to `specs/004-api-tools/contracts/mcp-tools.md`;
  - explain the per-call credential `_meta["br.com.entrepataseturnos/api-token"]` with the `Client.call_tool(..., meta=...)` example from `contracts/api-credential.md`;
  - note the photo size limit related to `MCP_MAX_REQUEST_BYTES` (research R5);
  - state that only `/mcp` and `/healthz` exist, unchanged.
- [X] T034 [P] Update `specs/001-mcp-http-docker-server/contracts/mcp-tools.md`: under "Server identity", add a note that it is superseded by `specs/004-api-tools/contracts/mcp-server-identity.md`. Under the per-call logging rule, add that outcome values are now `ok|refused|unavailable|error` (spec 004 FR-017).
- [X] T035 [P] Update the comments in `src/entrepataseturnos_mcp/settings.py` and `.env.example`, changing "entrePatasETurnos API (used by future tools)" to "entrePatasETurnos API (called by Patu's tools, spec 004)". Make no setting change.
- [X] T036 Run the full quality gate: `uv run pytest && uv run ruff check . && uv run ruff format --check . && uv run mypy`. Fix any failures. Then run quickstart §2 (MCP Inspector, no API) and confirm 44 tools, Patu's identity, `info_get` → `unavailable`, and `pets_list` without `_meta` → `missing_credential`.

---

## Dependencies & Execution Order

### Phase dependencies

- **Setup (T001–T002)**: no dependencies.
- **Foundational (T003–T010)**: depends on Setup and blocks every story.
  - T003, T004 and T008 run in parallel.
  - T005 is followed by T006, then T007, then T009, then T010.
- **US1 (T011–T017)**: depends on the Foundational phase. It is the MVP.
- **US2 (T018–T026)**: depends on the Foundational phase.
  - It edits `pets.py`, `stays.py` and `baths.py` after US1 (marked places), so run it after T014–T016, or coordinate.
  - `events.py` and `accounts.py` are independent of US1.
- **US3 (T027–T029)**: T027 and T029's identity part depend only on the Foundational phase. T028's "registered == INVENTORY" check passes only when US1 and US2 are done.
- **Polish (T030–T036)**: after US1–US3. T030 may run any time after T015, T016, T022 and T023.

### Within each story

The tests (T011/T012, T018–T020, T027/T028) are written first and must fail. Then the tool modules are written, and the wiring task closes the story.

### Parallel opportunities

- Foundational: T003, T004 and T008.
- US1: T011, T012, T013, T014, T015 and T016 (six separate files).
- US2: T018, T019 and T020 (test files), then T021–T025 (five separate modules).
- US3: T027 and T028.
- Polish: T031–T035.

---

## Parallel Example: User Story 1 (after T010)

```text
Task: "T011 [US1] request-shape cases for 27 owner tools in tests/contract/test_tools_requests.py"
Task: "T012 [US1] result/error cases in tests/contract/test_tools_results.py"
Task: "T013 [US1] platform tools in src/entrepataseturnos_mcp/tools/platform.py"
Task: "T014 [US1] owner pet tools in src/entrepataseturnos_mcp/tools/pets.py"
Task: "T015 [US1] owner stay tools in src/entrepataseturnos_mcp/tools/stays.py"
Task: "T016 [US1] owner bath tools in src/entrepataseturnos_mcp/tools/baths.py"
```

## Parallel Example: User Story 2 (after T017)

```text
Task: "T021 [US2] pets_search in tools/pets.py"
Task: "T022 [US2] admin stay tools in tools/stays.py"
Task: "T023 [US2] admin bath tools in tools/baths.py"
Task: "T024 [US2] events_day in tools/events.py"
Task: "T025 [US2] account and role tools in tools/accounts.py"
```

---

## Implementation Strategy

### MVP first (US1 only)

1. Phase 1, then Phase 2: credential forwarding, the client and error mapping are proven by tests.
2. Phase 3 (US1): 27 owner tools, so owners can book stays and baths through the agent.
3. **Stop and validate**: quickstart §3 step 5 against a local API with an owner token.

### Incremental delivery

1. Foundation, then **US1** (owner MVP, 27 tools).
2. **US2**: 16 admin tools, for 43 in total. Validate with quickstart §3 step 6.
3. **US3**: Patu's identity, plus the inventory and marker guard in CI.
4. Polish: R8 open items, the secrets and timeout tests, the docs.

US1 and US2 together hold all 43 API tools: 27 owner tools (info, profile, 9 pets, 10 stays, 6 baths) + 16 admin tools (`pets_search`, 4 stays, 4 baths, `events_day`, 4 accounts, 2 roles). With `hello`, that makes 44 registered tools.
