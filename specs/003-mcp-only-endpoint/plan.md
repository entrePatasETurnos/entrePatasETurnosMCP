# Implementation Plan: MCP-Only Endpoint Surface

**Branch**: `003-mcp-only-endpoint` | **Date**: 2026-12-07 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/003-mcp-only-endpoint/spec.md`

## Summary

`/api/chat` does not exist and never has (research R1). The server already routes only `/mcp` and `/healthz` (R2). This feature makes that set exact and enforced:

1. Close two gaps found by probing:
   - `/mcp/` and `/healthz/` answer `307` redirects to the real path, which reveals the valid addresses (R3). Turn off trailing-slash redirects so they answer `404`.
   - `HEAD /healthz` answers `200` because Starlette adds `HEAD` to `GET` routes, but FR-004 says only `GET` (R4). Make it `405`.
2. Define the set once (`ALLOWED_PATHS`) and add three guards that run in the existing CI: a route-inventory test, a 25+ path probe test, and extra container smoke-test checks (R7).
3. Align the docs: README, 001's HTTP contract and spec 001 FR-018 point to this spec.

The behavior of `/mcp` itself does not change.

## Technical Context

**Language/Version**: Python 3.13

**Primary Dependencies**: `mcp` 2.3 (MCPServer, Streamable HTTP), Starlette (router), uvicorn (launcher, `server_header=False`)

**Storage**: N/A

**Testing**: pytest + anyio, httpx `ASGITransport` (in-process); `scripts/container-smoke-test.sh` (real image)

**Target Platform**: Linux container on Kubernetes (hardened, read-only), as in spec 001

**Project Type**: Single-project web service (MCP server)

**Performance Goals**: unchanged. `/healthz` stays under 1 s (spec 001 SC-005), and `404` answers involve no I/O

**Constraints**: no change to `/mcp` behavior (FR-002); no new CI job; no new setting; refusal logs never include headers, tokens or bodies

**Scale/Scope**: about 3 source lines changed in `app.py`, plus 1 new test module, extra probe tests, 3 smoke-test checks and 4 doc edits

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

`.specify/memory/constitution.md` is still the unfilled template, so it sets no principles and there are no gates to fail. The plan follows the conventions already in use in specs 001 and 002 instead:

| Convention (from 001/002) | This plan |
|---|---|
| Every requirement traced to a test | FR-001/003 → probe tests; FR-004 → healthz method tests; FR-005 → inventory test; FR-006 → log assertion; FR-002 → existing `/mcp` suites unchanged |
| Contracts own interface behavior | New `contracts/http-endpoints.md` owns the address set; 001's contract points to it |
| Least exposure, fail closed | Removes redirect and `HEAD` exposure; adds no settings |
| CI is the enforcement point (002) | Guards run in the existing "Tests" and "Container check" jobs |

**Post-design re-check**: same result. The design adds no dependency, setting, job or address.

## Project Structure

### Documentation (this feature)

```text
specs/003-mcp-only-endpoint/
├── spec.md
├── plan.md              # this file
├── research.md          # R1–R7: what exists, the two gaps, how to enforce
├── data-model.md        # ALLOWED_PATHS
├── quickstart.md        # how to validate
├── contracts/
│   └── http-endpoints.md   # the address set and the answers for everything else
├── checklists/requirements.md
└── tasks.md             # /speckit-tasks (not created here)
```

### Source Code (repository root)

```text
src/entrepataseturnos_mcp/
└── app.py                     # + ALLOWED_PATHS; redirect_slashes=False; /healthz GET-only

tests/
├── unit/
│   └── test_route_inventory.py   # NEW: routes == ALLOWED_PATHS in both auth modes, plain Routes only
└── contract/
    └── test_http_endpoints.py    # extend: 25+ probe paths × methods → 404; trailing slash → 404;
                                  #         HEAD /healthz → 405; no Server-identifying text; 404 logged

scripts/
└── container-smoke-test.sh    # + /api/chat → 404, /mcp/ → 404, no Server header

README.md                                              # address section names the set and links this spec
specs/001-mcp-http-docker-server/spec.md               # FR-018: "superseded by 003"
specs/001-mcp-http-docker-server/contracts/http-endpoints.md  # path rules → point to 003 contract
```

**Structure Decision**: The existing single-project layout. All runtime changes stay in `app.py`, the only place routes are registered. No new modules beyond one test file.

## Design Notes

- **`ALLOWED_PATHS`** lives in `app.py` next to `MCP_PATH`, and a new `HEALTHZ_PATH = "/healthz"` (which replaces the literal in `custom_route`), as `(MCP_PATH, HEALTHZ_PATH)`, so tests and code share one definition.
- **Trailing slashes**: set `app.router.redirect_slashes = False` on the Starlette app that `streamable_http_app()` returns, inside `build_app`. This is set after the SDK builds the app, so it survives SDK upgrades as long as the router is a Starlette `Router`. The inventory test asserts the flag too.
- **GET-only `/healthz`**: Starlette's `Route.__init__` adds `HEAD` whenever `GET` is present. After registering, remove `HEAD` from that route's `methods` set, or register a `Route` whose endpoint rejects `HEAD`. Either way, a test pins `HEAD /healthz → 405` with `Allow: GET`.
- **Inventory walk**: recurse through `Mount.routes` and `Host` so a hidden sub-app cannot get past, but fail on any non-`Route` type in the first place.
- **Logging**: `RefusalLoggingMiddleware` already logs `404`. The new `404`s on trailing slashes are logged the same way, and before this change the `307`s were not logged at all.

## Risks

| Risk | Mitigation |
|---|---|
| A client configured with `/mcp/` (trailing slash) stops working | MCP clients use the exact URL. The agent's config and the README use `/mcp`. Mention it in the PR description |
| An SDK upgrade adds a route (e.g. OAuth metadata) | The inventory test fails in CI and names it |
| An SDK upgrade replaces the router or its redirect flag | The trailing-slash probe test fails |

## Complexity Tracking

No violations. Nothing to justify.
