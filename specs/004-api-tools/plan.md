# Implementation Plan: entrePatasETurnos API as MCP Tools ("Patu")

**Branch**: `004-api-tools` | **Date**: 2026-12-07 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/004-api-tools/spec.md`

## Summary

The server will expose the API's 43 business operations as 43 typed MCP tools, one per operation, grouped by area. It also publishes the agent identity "Patu, entre Patas e Turnos" (name, title, description and instructions) in `initialize`.

Every tool:
- reads the person's API access token from the per-call `_meta` key `br.com.entrepataseturnos/api-token`, which the model never sees;
- forwards the token unchanged as `Authorization: Bearer` through one shared HTTP client, with no retries;
- returns the API's JSON, or a `ToolError` whose category the model can explain.

The HTTP surface stays `/mcp` and `/healthz` (spec 003). An inventory test keeps the tool set equal to the documented catalogue.

## Technical Context

**Language/Version**: Python 3.13

**Primary Dependencies**:
- `mcp==2.3.0` (MCPServer, `ToolAnnotations`, `ToolError`, `Image`, request `_meta`);
- `httpx==0.28.1` (API client, already a dependency);
- `pydantic` / `pydantic-settings` (input schemas, settings).

No new dependencies.

**Storage**: N/A. The server is stateless; all data lives in the API.

**Testing**: pytest with `httpx.MockTransport` as the fake API, the in-memory MCP client for protocol tests, plus ruff and `mypy --strict`. These run in the existing CI "Tests" job (spec 002).

**Target Platform**: Linux container in Kubernetes (spec 001). Local dev on macOS with `MCP_AUTH_DISABLED=true`.

**Project Type**: Single project, an MCP web service (Streamable HTTP).

**Performance Goals**: The server adds less than 50 ms p95 on top of the API's own latency. A failed API call reports within `MCP_API_TIMEOUT_SECONDS` + 1 s (SC-006).

**Constraints**:
- no credential, password, CPF, token or photo data in logs (FR-015);
- no retries of changes (FR-007);
- no new HTTP routes (FR-016);
- photo uploads are bounded by `MCP_MAX_REQUEST_BYTES` (research R5).

**Scale/Scope**: 43 API tools plus `hello`, across 8 areas, about 50 concurrent MCP sessions (`MCP_MAX_SESSIONS`).

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

`.specify/memory/constitution.md` is still the unfilled template, so it sets no principles and has no gates to fail. As in specs 001–003, the plan is checked against the conventions already in use:

| Convention (from 001–003) | This plan | Status |
|---|---|---|
| Every requirement traced to a test | FR→test map in [quickstart.md §1](quickstart.md). The inventory, credential, error-mapping, request-shape, logging and identity tests each own FRs. | ✅ |
| Contracts own interface behaviour | Three new contracts: [mcp-tools](contracts/mcp-tools.md), [api-credential](contracts/api-credential.md), [mcp-server-identity](contracts/mcp-server-identity.md). The 001 tool contract's identity table is replaced. | ✅ |
| Least exposure, fail closed | The token is never in arguments or logs. A missing token means no API call. No generic "call any path" tool. The excluded routes are checked by a test. | ✅ |
| Only `/mcp` and `/healthz` (003) | Tools add no routes. The existing route-inventory test stays as it is. | ✅ |
| Settings are not secrets (001) | No new settings. `MCP_API_BASE_URL` and `MCP_API_TIMEOUT_SECONDS` are already defined. | ✅ |
| CI is the enforcement point (002) | All new tests run in the existing jobs. | ✅ |

**Post-design re-check (after Phase 1)**: still passing. The design added no routes, settings or dependencies. The one visible protocol change is `serverInfo.name`, `entrepataseturnos` → `patu`. It is intended (FR-012), and its test is updated in the same change.

## Project Structure

### Documentation (this feature)

```text
specs/004-api-tools/
├── plan.md                         # This file
├── research.md                     # Phase 0: decisions R1–R9
├── data-model.md                   # Phase 1: ToolSpec, credential, outcome, error payload
├── quickstart.md                   # Phase 1: validation guide
├── contracts/
│   ├── mcp-tools.md                # the 43-tool catalogue + hello
│   ├── api-credential.md           # _meta credential: agent → MCP → API
│   └── mcp-server-identity.md      # Patu's initialize identity + instructions
├── checklists/requirements.md
└── tasks.md                        # Phase 2 (/speckit-tasks, not created here)
```

### Source Code (repository root)

```text
src/entrepataseturnos_mcp/
├── app.py                 # CHANGED: Patu identity; ApiClient opened/closed in lifespan; passed to register_tools
├── agent_profile.py       # NEW: name, title, description, instructions (contract text)
├── api_client.py          # NEW: shared httpx client, credential from _meta, error→category mapping, outcome ContextVar
├── settings.py            # unchanged (api_base_url, api_timeout_seconds already exist)
├── auth.py                # unchanged
└── tools/
    ├── __init__.py        # CHANGED: register_tools(mcp, api); logging reads the outcome ContextVar
    ├── inventory.py       # NEW: the 43 ToolSpec rows
    ├── hello.py           # CHANGED: description says "connectivity check"
    ├── platform.py        # NEW: info_get, profile_me
    ├── pets.py            # NEW: 10 tools
    ├── stays.py           # NEW: 14 tools
    ├── baths.py           # NEW: 10 tools
    ├── events.py          # NEW: events_day
    └── accounts.py        # NEW: 4 account tools + 2 role tools

tests/
├── conftest.py                     # CHANGED: fake API (MockTransport) fixture, token fixtures, meta helper
├── unit/
│   ├── test_tool_inventory.py      # NEW
│   ├── test_api_client.py          # NEW
│   └── test_tool_logging.py        # NEW
└── contract/
    ├── test_tools_requests.py      # NEW: one parametrised case per tool
    ├── test_tools_results.py       # NEW: success shaping, _links removal, 204, photo image content
    └── test_mcp_protocol.py        # CHANGED: Patu identity, 44 tools listed, _meta round trip
```

`README.md` also gains a "Tools" section that points to `contracts/mcp-tools.md` and explains the `_meta` credential for agent developers.

**Structure Decision**: The single-project layout of specs 001–003 is kept. Tools are grouped one module per API area, so each module mirrors one API resource class and stays small. All cross-cutting work (credential, HTTP, error mapping, outcome logging) is in `api_client.py`, so a tool function is only its typed signature, its annotations and one `api.call(...)`.

## Complexity Tracking

No constitution violations to justify.
