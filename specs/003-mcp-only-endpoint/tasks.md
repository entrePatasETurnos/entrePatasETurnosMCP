---

description: "Task list for MCP-Only Endpoint Surface"
---

# Tasks: MCP-Only Endpoint Surface

**Input**: Design documents from `specs/003-mcp-only-endpoint/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/http-endpoints.md, quickstart.md

**Tests**: Requested. FR-005 and User Story 2 are themselves about automated checks, and SC-001/SC-003 are measured by tests. Test tasks come first in each story and must fail before the matching implementation task.

**Organization**: Tasks are grouped by user story so each story can be implemented and tested on its own.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: The user story the task belongs to (US1, US2, US3)

## Path Conventions

Single project: `src/entrepataseturnos_mcp/`, `tests/`, `scripts/` at the repository root.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Confirm the starting point. No new dependencies or tooling.

- [X] T001 Run `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .` and `uv run mypy` from the repo root and confirm all are green on branch `003-mcp-only-endpoint` before any change. Record any failure in the PR description, because none should come from this feature.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The single definition of the allowed set ([data-model.md](data-model.md)) that the stories, tests and docs all share.

- [X] T002 In `src/entrepataseturnos_mcp/app.py`:
  - Add `HEALTHZ_PATH = "/healthz"` next to `MCP_PATH = "/mcp"`.
  - Add `ALLOWED_PATHS: tuple[str, ...] = (MCP_PATH, HEALTHZ_PATH)` with a one-line comment: "The complete set of HTTP paths this server answers on (spec 003). Not configurable."
  - Replace the literal `"/healthz"` in `mcp.custom_route("/healthz", methods=["GET"])` with `HEALTHZ_PATH`.
  - Update the module docstring to reference spec 003 FR-001/FR-004 next to the existing FR-018.

  No behavior change. `uv run pytest` must stay green.

**Checkpoint**: `ALLOWED_PATHS` can be imported from `entrepataseturnos_mcp.app`.

---

## Phase 3: User Story 1 - Nothing but MCP is reachable (Priority: P1) 🎯 MVP

**Goal**: `/mcp` is the only application address. Every other path, including `/api/chat` and the trailing-slash variants `/mcp/` and `/healthz/`, answers `404` for every method. `/healthz` answers only `GET`. Every `404` is logged. `/mcp` behavior is unchanged.

**Independent Test**: `uv run pytest tests/contract/test_http_endpoints.py` passes, then the manual probe in [quickstart.md](quickstart.md) step 2 shows `404` on every line and `405` for `HEAD /healthz`.

### Tests for User Story 1 ⚠️ (write first, confirm they fail)

- [X] T003 [US1] In `tests/contract/test_http_endpoints.py`, replace `test_only_two_paths_exist` with a probe test that does all of the following:
  - **Probe list**: define a module-level `PROBE_PATHS` list of at least 25 paths. It must include `/api/chat`, `/api/chat/`, `/api`, `/chat`, `/v1/chat/completions`, `/`, `/docs`, `/redoc`, `/openapi.json`, `/admin`, `/metrics`, `/health`, `/status`, `/.well-known/oauth-protected-resource`, `/.well-known/oauth-protected-resource/mcp`, `/.well-known/oauth-authorization-server`, `/mcp/`, `/healthz/`, `/MCP`, `/Healthz`, `/mcp/extra`, `/healthz/extra`, `/sse`, `/messages`, `/messages/` and `/static/x`.
  - **Methods**: parametrize over `PROBE_PATHS` × `["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"]` using the existing `app` fixture (auth on) and the `AUTH` header, since a valid credential must grant nothing (spec edge case).
  - **Assertions**: `status_code == 404` with `follow_redirects=False`. For non-HEAD requests, `response.text == "Not Found"`. No `allow`, `location` or `server` header in the response.

  Before T006, the `/mcp/` and `/healthz/` cases must fail with `307`.
- [X] T004 [US1] In `tests/contract/test_http_endpoints.py`, add `test_healthz_rejects_head`: `HEAD /healthz` → `405`, and the `allow` header equals `"GET"`. Extend `test_healthz_other_methods` to cover `PUT`, `DELETE`, `PATCH` and `OPTIONS` → `405`, keeping `POST`. The HEAD test must fail before T007, because today it answers `200`.
- [X] T005 [US1] In `tests/contract/test_http_endpoints.py`, add `test_unknown_path_is_logged` using pytest's `caplog` on logger `entrepataseturnos_mcp.refusals`:
  - `GET /api/chat` produces exactly one record containing `refused status=404 reason=not_found` and `path=/api/chat`.
  - `GET /mcp/` produces a record with `path=/mcp/` (it fails before T006, because a 307 is not logged).
  - No record contains the value of `AGENT_TOKEN` (FR-006).

### Implementation for User Story 1

- [X] T006 [US1] In `build_app` in `src/entrepataseturnos_mcp/app.py`, right after `app = mcp.streamable_http_app(...)`, set `app.router.redirect_slashes = False` with the comment `# /mcp/ and /healthz/ answer 404, not a 307 that reveals the real path (spec 003 research R3).` T003 and T005 must now pass for the trailing-slash cases.
- [X] T007 [US1] In `build_mcp` in `src/entrepataseturnos_mcp/app.py`, make `/healthz` GET-only (research R4). After `mcp.custom_route(HEALTHZ_PATH, methods=["GET"])(healthz)`, Starlette's `Route` has added `HEAD` automatically, so remove it from the registered route's `methods` set:
  - Find the route by `path == HEALTHZ_PATH` in the list the SDK keeps for custom routes. Check how `MCPServer.custom_route` stores routes in the installed `mcp` package (`.venv/lib/python3.13/site-packages/mcp/server/mcpserver/`). If the set is not reachable before `streamable_http_app()` builds the router, do it in `build_app` on `app.router.routes` instead.
  - Then `route.methods.discard("HEAD")`, with the comment `# FR-004: GET only; Starlette adds HEAD to every GET route.`

  T004 must now pass, and `test_healthz` and `test_healthz_does_not_touch_the_api` must still pass.
- [X] T008 [US1] Run the full existing `/mcp` suites unchanged: `uv run pytest tests/contract/test_mcp_protocol.py tests/integration/` (FR-002, SC-002). If anything fails, fix the implementation, not the test.

**Checkpoint**: US1 is done. `/api/chat` and every probe path answer `404` and are logged, `HEAD /healthz` answers `405`, and the MCP suites are green.

---

## Phase 4: User Story 2 - A new endpoint cannot slip in unnoticed (Priority: P2)

**Goal**: Any route added outside `ALLOWED_PATHS` fails CI with a message naming it (FR-005, SC-003), both in-process and against the real container.

**Independent Test**: On a scratch change, add `mcp.custom_route("/api/chat", methods=["POST"])(healthz)` in `build_mcp`, run `uv run pytest tests/unit/test_route_inventory.py`, and see it fail naming `/api/chat`. Revert it and the test passes ([quickstart.md](quickstart.md) step 3).

### Tests for User Story 2 ⚠️

- [X] T009 [P] [US2] Create `tests/unit/test_route_inventory.py` with:
  - **Helper** `route_paths(app: Starlette) -> list[str]`: walks `app.router.routes`. For a `starlette.routing.Route`, it collects `route.path`. For any other type (`Mount`, `Host`, `WebSocketRoute`, or anything else), it raises `AssertionError(f"forbidden route type {type(route).__name__} at {getattr(route, 'path', '?')}: only plain routes are allowed (spec 003 FR-005)")`.
  - **`test_routes_match_allowed_set_dev`**: uses the `dev_app` fixture from `tests/conftest.py` and asserts `sorted(route_paths(app)) == sorted(ALLOWED_PATHS)`. On failure the message lists `extra = set(found) - set(ALLOWED_PATHS)` and `missing = set(ALLOWED_PATHS) - set(found)`, e.g. `f"unexpected HTTP paths {sorted(extra)}; missing {sorted(missing)}; only {ALLOWED_PATHS} are allowed (spec 003)"`.
  - **`test_routes_match_allowed_set_auth`**: the same check, building the app with the `auth_settings` and `fake_token_review` fixtures (as in `tests/contract/test_http_endpoints.py::make_app`).
  - **`test_no_duplicate_paths`**: the route list has no repeated path.
  - **`test_trailing_slash_redirect_is_off`**: asserts `app.router.redirect_slashes is False` in both modes.
  - **`test_healthz_is_get_only`**: finds the route whose path is `HEALTHZ_PATH` and asserts `route.methods == {"GET"}`.
  - **`test_allowed_paths_is_exactly_mcp_and_healthz`**: asserts `ALLOWED_PATHS == ("/mcp", "/healthz")`, so changing the set is a deliberate, visible diff.

  Import `ALLOWED_PATHS` and `HEALTHZ_PATH` from `entrepataseturnos_mcp.app`.
- [X] T010 [P] [US2] In `scripts/container-smoke-test.sh`, after the existing `GET / -> 404` check, add three checks that use the same `pass`/`fail` helpers and `$base`:
  - `curl -s -o /dev/null -w '%{http_code}' -X POST "$base/api/chat"` must be `404` → `pass "POST /api/chat -> 404"`.
  - `curl -s -o /dev/null -w '%{http_code}' "$base/mcp/"` must be `404` → `pass "GET /mcp/ -> 404 (no redirect)"`.
  - `curl -sI "$base/healthz"` output must contain no line matching `^[Ss]erver:` → `pass "no Server header"`.

  Keep the script's `set -euo pipefail` behavior, and make sure a non-matching `grep` does not abort it (use `if ... then ... else ... fi`).

### Implementation for User Story 2

- [X] T011 [US2] Run `uv run pytest tests/unit/test_route_inventory.py`. It should pass, since T006 and T007 are done. Then check the guard by hand: temporarily add `mcp.custom_route("/api/chat", methods=["POST"])(healthz)` in `build_mcp` in `src/entrepataseturnos_mcp/app.py`, rerun, and confirm the failure message names `/api/chat`. Revert the temporary line, then confirm with `git diff src/` that only the T002/T006/T007 changes remain.
- [X] T012 [US2] Confirm the guards run in CI without workflow changes. `.github/workflows/ci.yaml` job "Tests" runs `uv run pytest` (which includes `tests/unit/`), and job "Container check" runs `scripts/container-smoke-test.sh`. Make no edit to `.github/workflows/ci.yaml`. If Docker is available locally, run `scripts/container-smoke-test.sh` and confirm the three new checks pass and the container reports `healthy`.

**Checkpoint**: US2 is done. Adding any route fails CI and names it.

---

## Phase 5: User Story 3 - Docs and contracts say the same thing (Priority: P3)

**Goal**: Every document names exactly `/mcp` and `/healthz`, explains the `/healthz` exception, and points to spec 003 for the address set (FR-007, SC-004).

**Independent Test**: Run the `git grep` in [quickstart.md](quickstart.md) step 5. The only service paths named are `/mcp` and `/healthz`, plus paths quoted as examples of `404`.

### Implementation for User Story 3

- [X] T013 [P] [US3] In `README.md`:
  - Line 14 (the `app.py` row): keep "`/mcp` and `/healthz`, nothing else".
  - Line 90 (the hardening list, "only two paths (`/mcp`, `/healthz`)"): add that `/mcp` is the only application address, that `/healthz` is a GET-only, unauthenticated liveness exception for health checks, that every other path (`/api/chat`, trailing-slash variants included) answers `404`, and that CI enforces this. Link `specs/003-mcp-only-endpoint/contracts/http-endpoints.md`.

  Do not mention any chat or REST API as existing.
- [X] T014 [P] [US3] In `specs/001-mcp-http-docker-server/contracts/http-endpoints.md`:
  - **Header line** ("Exactly two paths (FR-018). Any other path answers `404`."): append "The address set and the answers for every other path are owned by [spec 003](../../003-mcp-only-endpoint/contracts/http-endpoints.md)."
  - **`GET /healthz` section**: change "Any other method → `405`" to "Any method other than `GET` (including `HEAD`) → `405` (spec 003 FR-004)".
  - **"Anything else" section**: add "Trailing-slash variants (`/mcp/`, `/healthz/`) also answer `404`, with no redirect. See spec 003."
- [X] T015 [P] [US3] In `specs/001-mcp-http-docker-server/spec.md`, line 134 (FR-018): append "*(Superseded by spec 003 [FR-001–FR-005](../003-mcp-only-endpoint/spec.md), which owns the address set: `/mcp` plus `/healthz` as the only exception.)*" Do not change any other 001 requirement.
- [X] T016 [US3] Run the SC-004 doc check from [quickstart.md](quickstart.md) step 5 (`git grep` over `README.md`, `Dockerfile`, `specs/001-mcp-http-docker-server/contracts/http-endpoints.md`) and fix any document that names a service path other than `/mcp` or `/healthz` outside a "this answers 404" example.

**Checkpoint**: All three stories are done.

---

## Phase 6: Polish & Cross-Cutting Concerns

- [X] T017 Run `uv run ruff check .`, `uv run ruff format --check .` and `uv run mypy` and fix any finding in the changed files (`src/entrepataseturnos_mcp/app.py`, `tests/unit/test_route_inventory.py`, `tests/contract/test_http_endpoints.py`). mypy is strict, so type the new helper and constants.
- [X] T018 Run the whole of [quickstart.md](quickstart.md) (steps 1–5) and confirm every expected outcome. In particular, step 2's loop prints only `404`, and the server log has one `refused status=404 reason=not_found` line per probe with no token values.
- [X] T019 Tick every task in this file and leave the branch uncommitted. The user commits and pushes; do not commit or push. Summarize for the PR description the one behavior change: a client configured with `/mcp/` (trailing slash) now gets `404` instead of a redirect.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: none.
- **Foundational (Phase 2)**: needs T001. Blocks every story, because all of them use `ALLOWED_PATHS`/`HEALTHZ_PATH`.
- **US1 (Phase 3)**: needs T002.
- **US2 (Phase 4)**: needs T002. Writing T009 and T010 can start right after T002, in parallel with US1. T011 passes only once T006 and T007 (US1) are done, because the inventory test also asserts the redirect flag and the GET-only health route.
- **US3 (Phase 5)**: needs nothing in code. It can run any time after T002, but its content describes the US1 behavior, so merge it together with US1.
- **Polish (Phase 6)**: needs all stories.

### Within each story

- Tests (T003–T005, T009–T010) are written first and fail for the right reason before implementation (T006–T007).
- T003, T004 and T005 all edit `tests/contract/test_http_endpoints.py`, so they run one after another.
- T006 and T007 both edit `src/entrepataseturnos_mcp/app.py`, so they run one after another.

### Parallel opportunities

- T009 (`tests/unit/test_route_inventory.py`) and T010 (`scripts/container-smoke-test.sh`) run in parallel with each other and with the US1 tests.
- T013, T014 and T015 each edit a different document, so all three can run in parallel.

---

## Parallel Example: after T002

```text
Stream A (US1): T003 → T004 → T005 → T006 → T007 → T008
Stream B (US2): T009 ‖ T010        → (wait for T006, T007) → T011 → T012
Stream C (US3): T013 ‖ T014 ‖ T015 → T016
Then:           T017 → T018 → T019
```

---

## Implementation Strategy

### MVP first (US1 only)

1. T001 → T002 → T003–T008.
2. **Stop and validate**: `/api/chat` and every probe path answer `404`, trailing slashes no longer redirect, `HEAD /healthz` answers `405`, and the MCP suites are green. The server now meets the request "no endpoint besides `/mcp`" (with the agreed `/healthz` exception).

### Incremental delivery

1. US1: the lockdown (MVP).
2. US2: the guard, so the lockdown cannot regress.
3. US3: the docs agree.
4. Polish: lint, types, the full quickstart.

All three are small, so one PR is expected. The phases exist to keep each step checkable.
