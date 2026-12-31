# Data Model: entrePatasETurnos API as MCP Tools ("Patu")

**Feature**: 004-api-tools | **Date**: 2026-12-07

This server stores nothing. The "entities" below exist in memory, either while the process runs or during a single call. Business data (pets, stays, baths, accounts) belongs to the API and only passes through.

## 1. ToolSpec (inventory row), fixed at build time

| Field | Type | Rule |
|---|---|---|
| `name` | str | Unique, snake_case, `<area>_<action>` (FR-013) |
| `method` | `GET`\|`POST`\|`PUT`\|`PATCH`\|`DELETE` | The API operation's HTTP method |
| `path` | str | API path template, e.g. `/v1/pets/{pet_id}`. Starts with `/v1/`. |
| `area` | `platform`\|`profile`\|`services`\|`pets`\|`stays`\|`baths`\|`events`\|`accounts`\|`roles` | Matches the spec's Capability Inventory |
| `who` | `anyone`\|`own`\|`admin` | Documentation only. The API enforces it (FR-002). |
| `needs_credential` | bool | False only for `info_get` and `services_list` (and `hello`, which is not in the inventory) |
| `read_only` / `destructive` / `idempotent` | bool | Per [contracts/mcp-tools.md](contracts/mcp-tools.md) (FR-014) |

**Invariants**, checked by the inventory test (FR-018, SC-001, SC-005):
- There are exactly 44 rows, the per-area counts match the spec, and no `(method, path)` pair repeats.
- The registered tools equal the inventory names plus `hello`, with nothing missing and nothing extra.
- No `path` starts with an excluded prefix (`/v1/auth/`, `/v1/users/verify-email`, `/v1/users/resend-verification`, `/v1/users/me/push-devices`), and no `POST /v1/users` row exists (FR-010).
- `read_only` and `destructive` are never both true.
- Every tool has a non-empty description, and every input property has a description.

## 2. ActingCredential, per call

| Field | Type | Rule |
|---|---|---|
| `token` | str | From `_meta["br.com.entrepataseturnos/api-token"]`: 1–8192 characters, no whitespace or control characters |

Lifecycle: it is read once at the start of the tool call, put on one outgoing request, and dropped when the call ends. It is never logged, cached or copied into a result (FR-015). When it is absent or malformed, the result is a `missing_credential` ToolError for tools with `needs_credential`.

## 3. ApiClient, per process

| Field | Source |
|---|---|
| `base_url` | `MCP_API_BASE_URL` (existing setting) |
| `timeout` | `MCP_API_TIMEOUT_SECONDS` (existing setting, 0–60 s, default 10) |
| `http` | one `httpx.AsyncClient`, opened by the app lifespan and closed on shutdown |

The client has no state between calls: no cookies, no cache, no retries.

## 4. ToolOutcome, per call (logging only)

| Value | Set when |
|---|---|
| `ok` | API 2xx |
| `refused` | API 4xx, or `missing_credential` |
| `unavailable` | connection error, timeout, or API 502/503/504 |
| `error` | anything else (an API 5xx other than those, a body that is not JSON, an unexpected exception) |

It is carried in a `ContextVar` from the tool to the `tool_call_logging` middleware. Log line: `tool=<name> outcome=<value> duration_ms=<n> client=<client_id>`. When the variable is unset, the existing `isError` rule applies, which keeps `hello` working.

## 5. ToolErrorPayload (the text and `structuredContent` of an `isError` result)

| Field | Type | Present |
|---|---|---|
| `category` | `missing_credential`\|`invalid_input`\|`not_authenticated`\|`not_allowed`\|`not_found`\|`conflict`\|`unavailable`\|`upstream_error` | always |
| `status` | int \| null | the API's HTTP status; null when the API was not reached |
| `error` | str \| null | the API body's `error` code |
| `message` | str | the API body's `message`, or a fixed Portuguese text for `missing_credential`, `unavailable` and `upstream_error` |
| `fields` | map str→str | the API's per-field messages (400) |
| other API fields | any | e.g. `petIds` (overlap conflict), `petId`, `interval` (capacity conflict) |

`_links` is removed. Nothing from the request (credential, arguments) is echoed.

## 6. Pass-through API shapes, for reference only

These are the shapes tools return as they are, minus `_links`, from API commit `458035b`:

- **Pages** (`PetPage`, `BookingPage`, `AppointmentPage`, `AccountPage`): `{items: [...], page: {number, size, totalItems, totalPages}}`
- **Pet**: `{id, name, gender, species, age, photos: [{id, contentType, sizeBytes, createdAt}]}`
- **Booking (stay)**: `{id, ownerId, ownerName, status, checkIn, checkOut, pets: [{id, name}], review?, completion?, cancellation?}`
  - status transitions: `registered → approved | denied | cancelled`, and `approved → completed | cancelled`
- **Appointment (bath)**: `{id, ownerId, status, startsAt, ...}`
  - status transitions: `registered → approved | denied`, and `approved → completed`
- **DayEvents**: `{date, pets: [{id, name, photoUrl, stays: [...], baths: [...]}]}`
- **Account**: `{id, name, email, role, status, roleChangeId?}`

The API's own specs (`entrePatasETurnosAPI/specs/0xx-*/contracts/`) are the authority on these shapes. This server neither validates nor reshapes them.
