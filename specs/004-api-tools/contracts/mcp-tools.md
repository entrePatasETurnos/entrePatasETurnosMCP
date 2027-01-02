# Contract: Patu's MCP Tools

**Feature**: 004-api-tools. This contract extends `specs/001-mcp-http-docker-server/contracts/mcp-tools.md`; its "Rules for every future tool" still apply.

## Common rules

- **Credential**: every tool except `info_get`, `services_list` and `hello` needs `_meta["br.com.entrepataseturnos/api-token"]`. See [api-credential.md](api-credential.md).
- **Success result**: the API's JSON body, with `_links` removed, as `structuredContent` and as JSON text. An API `204` becomes `{"ok": true}`.
- **Error result**: `isError: true`. The same JSON object `{"category","status","error","message","fields"?}` is both the text and `structuredContent`. The categories are in [research.md R4](../research.md).
- **Paths**: shown relative to `MCP_API_BASE_URL`.
- **Markers**: `RO` = `readOnlyHint`, `D` = `destructiveHint`, `I` = `idempotentHint`. `openWorldHint` is false for every tool.
- **Who**: the API's permission, enforced by the API, not here. `Own` means Client or Admin acting on their own data. `Admin` means administrator only.
- **Shared input types**:
  - `id`, `pet_id`, `photo_id` and `user_id` are positive integers.
  - `page` is ≥ 0, default 0. `size` is 1–100, default 20.
  - `date` is `YYYY-MM-DD`. `datetime` is ISO-8601 with an offset or `Z`.
  - `from` is a Python keyword, so range inputs are named `start`/`end` (and `until` for check-out-times) and sent to the API as `from`/`to`.
  - `reason` is at most 1000 characters (the API's `BookingValidation.REASON_MAX`, shared by stays and baths).
- **Descriptions**: every tool's description begins with what it does and ends with who may use it, for example "(owner or administrator)". The text below is the description sent to the model.

## Platform and profile

| Tool | API | Who | Markers | Inputs |
|---|---|---|---|---|
| `info_get` | GET `/v1/info` | Anyone | RO I | none. Works without a credential, and forwards one if present. |
| `profile_me` | GET `/v1/users/me` | Own | RO I | none |

- `info_get`: "Show the booking service's version and build time. Use it to check the service is up."
- `profile_me`: "Show the signed-in person's profile: name, featured pet photo and upcoming stays and baths."

## Services

| Tool | API | Who | Markers | Inputs |
|---|---|---|---|---|
| `services_list` | GET `/v1/services` | Anyone | RO I | none. Works without a credential, and forwards one if present. |

- `services_list`: "List the services on offer (daycare, grooming, hotel) with their prices, by dog size and coat where it matters. A null size or coat means any. Amounts are in centavos: 5500 is R$ 55,00."

## Pets

| Tool | API | Who | Markers | Inputs |
|---|---|---|---|---|
| `pets_list` | GET `/v1/pets` | Own | RO I | `page`, `size` |
| `pets_list_all` | GET `/v1/pets/all` | Own | RO I | none |
| `pets_register` | POST `/v1/pets` | Own | – | `name` (1–100), `gender` (`MALE`\|`FEMALE`), `species` (`DOG`\|`CAT`), `age` (0–40 whole years) |
| `pets_get` | GET `/v1/pets/{pet_id}` | Own | RO I | `pet_id` |
| `pets_update` | PUT `/v1/pets/{pet_id}` | Own | I | `pet_id`, plus all four fields of `pets_register` (full replacement) |
| `pets_remove` | DELETE `/v1/pets/{pet_id}` | Own | D I | `pet_id` |
| `pets_photo_add` | POST `/v1/pets/{pet_id}/photos` | Own | – | `pet_id`, `data`: a `data:image/(jpeg\|png\|webp);base64,…` URL or plain base64. Limits are in the description: at most 10 photos per pet, and the MCP request size limit (about 750 KB by default). |
| `pets_photo_get` | GET `/v1/pets/{pet_id}/photos/{photo_id}` | Own | RO I | `pet_id`, `photo_id`. Returns **image content** plus a summary `{id, contentType, sizeBytes, createdAt}`. |
| `pets_photo_remove` | DELETE `/v1/pets/{pet_id}/photos/{photo_id}` | Own | D I | `pet_id`, `photo_id` |
| `pets_search` | POST `/v1/pets/search` | Admin | RO I | `owner_email` (email, at most 254 characters), sent as `{"ownerEmail"}` |

## Stays (accommodation bookings)

| Tool | API | Who | Markers | Inputs |
|---|---|---|---|---|
| `stays_create` | POST `/v1/accommodation-bookings` | Own | – | `pet_ids` (1–50), `check_in` (datetime), `check_out` (datetime) |
| `stays_get` | GET `/v1/accommodation-bookings/{id}` | Own | RO I | `id` |
| `stays_update` | PUT `/v1/accommodation-bookings/{id}` | Own | I | `id`, plus the same fields as `stays_create` |
| `stays_delete` | DELETE `/v1/accommodation-bookings/{id}` | Own | D I | `id` |
| `stays_list_mine` | GET `/v1/accommodation-bookings/me` | Own | RO I | `status`?, `start`? (datetime → `from`), `end`? (datetime → `to`), `page`, `size` |
| `stays_list_all` | GET `/v1/accommodation-bookings` | Admin | RO I | the same inputs as `stays_list_mine` |
| `stays_availability` | GET `/v1/accommodation-bookings/availability` | Own | RO I | `start` (datetime → `from`), `end` (datetime → `to`) |
| `stays_free_dates` | GET `/v1/accommodation-bookings/free-dates` | Own | RO I | all optional; the API's defaults are today + 29 days, 1 pet, 1 night: `start`? (date → `from`), `end`? (date → `to`), `pets`? (1–50), `nights`? (1–90) |
| `stays_check_in_times` | GET `/v1/accommodation-bookings/check-in-times` | Own | RO I | `date`, `pets`? (default 1), `check_out`? (datetime), `booking_id`? (excludes that booking when it is being changed) |
| `stays_check_out_times` | GET `/v1/accommodation-bookings/check-out-times` | Own | RO I | `check_in` (datetime), `pets`?, `until`? (date → `to`), `booking_id`? |
| `stays_cancel` | PUT `/v1/accommodation-bookings/{id}/cancel` | Own | D | `id`, `reason`? (required by the API when an administrator cancels someone else's booking). No body is sent when `reason` is absent. |
| `stays_approve` | PUT `/v1/accommodation-bookings/{id}/approve` | Admin | – | `id` |
| `stays_deny` | PUT `/v1/accommodation-bookings/{id}/deny` | Admin | D | `id`, `reason` (non-empty) |
| `stays_complete` | PUT `/v1/accommodation-bookings/{id}/complete` | Admin | – | `id` |

`status` is one of `registered`, `approved`, `denied`, `completed`, `cancelled`. The API accepts lowercase only. Query parameter names sent to the API are camelCase: `checkOut`, `checkIn`, `booking`.

## Baths (appointments)

| Tool | API | Who | Markers | Inputs |
|---|---|---|---|---|
| `baths_create` | POST `/v1/bath-appointments` | Own | – | `pet_id`, `starts_at` (datetime, one of the offered slots) |
| `baths_get` | GET `/v1/bath-appointments/{id}` | Own | RO I | `id` |
| `baths_update` | PUT `/v1/bath-appointments/{id}` | Own | I | `id`, `pet_id`, `starts_at` |
| `baths_delete` | DELETE `/v1/bath-appointments/{id}` | Own | D I | `id` |
| `baths_list_mine` | GET `/v1/bath-appointments/me` | Own | RO I | `status`?, `start`? (datetime → `from`), `end`? (datetime → `to`), `page`, `size` |
| `baths_list_all` | GET `/v1/bath-appointments` | Admin | RO I | the same inputs as `baths_list_mine` |
| `baths_availability` | GET `/v1/bath-appointments/availability` | Own | RO I | `date` |
| `baths_approve` | PUT `/v1/bath-appointments/{id}/approve` | Admin | – | `id` |
| `baths_deny` | PUT `/v1/bath-appointments/{id}/deny` | Admin | D | `id`, `reason` (non-empty) |
| `baths_complete` | PUT `/v1/bath-appointments/{id}/complete` | Admin | – | `id` |

`status` is one of `registered`, `approved`, `denied`, `completed`. Baths have no cancel; the owner deletes the appointment instead.

## Memories

What the assistant remembers about a person between conversations. The API's contract is its `specs/049-user-memories/contracts/rest-api.md`.

| Tool | API | Who | Markers | Inputs |
|---|---|---|---|---|
| `memories_list_mine` | GET `/v1/memories` | Own | RO I | none |
| `memory_save` | POST `/v1/memories` | Own | – | `content` (1–300, one line), `category`, `pet_id`? (absent: about the person) |
| `memory_update` | PUT `/v1/memories/{id}` | Own | I | `id`, `content` |
| `memory_delete` | DELETE `/v1/memories/{id}` | Own | D I | `id` |

`category` is one of `preference`, `care`, `behavior`, `other`. No tool takes an account: the API uses the token's. Here `Own` is strict: an administrator reaches only their own memories. Conflicts are `memory_already_exists` and `memory_limit_reached` (20 per account).

## Events, accounts and roles

| Tool | API | Who | Markers | Inputs |
|---|---|---|---|---|
| `events_day` | GET `/v1/events?date=` | Admin | RO I | `date` (exactly one) |
| `accounts_list` | GET `/v1/users` | Admin | RO I | `role`? (`ADMINISTRATOR`\|`CLIENT`), `status`? (`ACTIVE`\|`PENDING_EMAIL_VERIFICATION`\|`DISABLED`), `page`, `size` |
| `accounts_get` | GET `/v1/users/{user_id}` | Admin | RO I | `user_id` |
| `accounts_edit` | PATCH `/v1/users/{user_id}` | Admin | D I | `user_id`, `name`? (1–255), `role`? (at least one; only the fields given are sent) |
| `accounts_registration_get` | GET `/v1/users/{user_id}/registration` | Admin | RO I | `user_id` |
| `roles_change` | PUT `/v1/users/{user_id}/role` | Admin | D I | `user_id`, `role` |
| `roles_change_get` | GET `/v1/role-changes/{role_change_id}` | Admin | RO I | `role_change_id` (UUID) |

## Kept

| Tool | Notes |
|---|---|
| `hello` | Unchanged (spec 001). Its description gains "Connectivity check only." Needs no credential. |

## Not tools (FR-010)

These API operations have no tool, and no tool takes or returns their secrets:
- `/v1/auth/sessions/**`
- `POST /v1/users`
- `/v1/users/verify-email`
- `/v1/users/resend-verification`
- `/v1/users/me/push-devices/**`

**Count**: 48 API tools + `hello` = 49 registered tools.
