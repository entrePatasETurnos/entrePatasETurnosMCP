# Implementation Plan: Containerized MCP Server over Streamable HTTP

**Branch**: `001-mcp-http-docker-server` (work currently on `main`) | **Date**: 2026-12-06 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/001-mcp-http-docker-server/spec.md`

## Summary

Turn the study `server.py` into a production-shaped MCP server. It is still small, but it is packaged, configured, hardened and tested:

- MCP over **Streamable HTTP** at `/mcp`, built with the official SDK (`mcp==2.3.0`, `MCPServer`), served by our own uvicorn for graceful shutdown and log control.
- **Only the agent gets in**: the agent sends its projected Kubernetes service-account token. The server verifies it through the **TokenReview API** (audience + exact service-account identity, fail closed, 30 s positive cache) and plugs it into the SDK's `TokenVerifier`/`AuthSettings`, with no OAuth endpoints published.
- Hardening at the edges: Host/Origin checks, 1 MiB body cap, 50-session cap, `/healthz` without auth, exactly two paths, refusals logged without credentials, and a local-development mode allowed only on loopback.
- **uv project** (`pyproject.toml`, `uv.lock`, `src/entrepataseturnos_mcp/`) that matches the existing multi-stage Dockerfile: non-root 10001, works on a read-only filesystem, no secrets.

Design reasoning: [research.md](./research.md). Interfaces: [contracts/](./contracts/).

## Technical Context

**Language/Version**: Python 3.13

**Primary Dependencies**: `mcp` 2.3.0 (MCP SDK: `MCPServer`, Streamable HTTP, `TokenVerifier`), `uvicorn` 0.54.0, `httpx` 0.28.1 (TokenReview calls; API calls later), `pydantic-settings` 2.16.3. Removed: `python-dotenv` (pydantic-settings reads `.env`). Dev: `pytest`, `anyio` (from the SDK), `ruff`, `mypy`.

**Storage**: N/A. Stateless apart from in-memory MCP sessions and the 30 s verification cache.

**Testing**: `pytest` with in-process ASGI tests (`httpx.ASGITransport`; the SDK client through `httpx2.ASGITransport`), TokenReview faked with `httpx.MockTransport`; a container smoke test script (quickstart §4).

**Target Platform**: Linux container (`python:3.13-slim-bookworm`), Docker locally, Kubernetes in production.

**Project Type**: single web service (MCP server).

**Performance Goals**: `tools/list` and `hello` < 1 s; 20 concurrent sessions with `hello` < 2 s (SC-002, SC-003); `/healthz` < 1 s (SC-005). TokenReview costs at most 1 API call per token per 30 s.

**Constraints**: read-only root filesystem; UID 10001, no capabilities; no secrets in the image; 1 MiB request cap; ≤ 50 sessions; graceful stop ≤ 8 s; fail closed on verification errors; startup failure on bad settings ≤ 5 s.

**Scale/Scope**: one consumer (the agent), one replica, one tool (`hello`) in this feature. API-backed tools come in later features.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

`.specify/memory/constitution.md` is still the **unfilled template**: no principles are ratified. So there are **no gates to evaluate**, and nothing blocks the plan.

The plan follows the practices a constitution would usually encode anyway: tests first per user story, contract tests on external interfaces, the smallest dependency set, and structured logs. Run `/speckit-constitution` to ratify principles. This check gets re-run against them during `/speckit-analyze`.

**Post-design re-check**: still no gates; nothing to justify in Complexity Tracking.

## Project Structure

### Documentation (this feature)

```text
specs/001-mcp-http-docker-server/
├── spec.md
├── plan.md              # this file
├── research.md          # Phase 0
├── data-model.md        # Phase 1
├── quickstart.md        # Phase 1
├── contracts/
│   ├── http-endpoints.md    # /mcp and /healthz, status codes, refusal rules
│   ├── mcp-tools.md         # server identity, hello tool, rules for future tools
│   └── configuration.md     # env vars, startup behavior, image, deploy-repo contract
├── checklists/requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks; not created here)
```

### Source Code (repository root)

```text
pyproject.toml               # NEW  uv project, console script entrepataseturnos-mcp, ruff/mypy/pytest config
uv.lock                      # NEW  locked dependency tree
.env.example                 # NEW  (renamed from tracked .env) placeholders, local-dev defaults
.gitignore                   # NEW  .env, .venv, caches
Dockerfile                   # EDIT drop OAuth/Redis comment, STOPSIGNAL; layout already matches
.dockerignore                # EDIT keep tests/, specs/, .env* out of the image
README.md                    # EDIT uv workflow, auth model, container run, local-dev mode
server.py, requirements.txt  # DELETE  replaced by the package and pyproject/uv.lock

src/entrepataseturnos_mcp/
├── __init__.py              # __version__
├── __main__.py              # python -m entrepataseturnos_mcp → cli.main()
├── cli.py                   # main(): load settings (exit 2 on error), configure logging, run uvicorn
├── settings.py              # Settings (pydantic-settings, MCP_ prefix) + cross-field rules
├── app.py                   # build_app(settings, verifier=None) → Starlette: MCPServer, auth, transport security, limits, /healthz, refusal logger
├── auth.py                  # K8sTokenReviewVerifier (TokenVerifier) + VerificationCache
├── log_config.py            # stdout logging config, refusal-logging ASGI middleware
└── tools/
    ├── __init__.py          # register_tools(mcp)
    └── hello.py             # hello tool

tests/
├── conftest.py              # settings factory, fake TokenReview (httpx.MockTransport), app + clients
├── contract/
│   ├── test_mcp_protocol.py     # US1: initialize, tools/list, hello, invalid input (SDK client)
│   └── test_http_endpoints.py   # FR-018/022/024/027: paths, Host/Origin, healthz, 413, 503
├── integration/
│   ├── test_auth.py             # US3: every refusal reason → 401, valid → served, fail closed, cache, no token in logs
│   └── test_startup.py          # US5/FR-011/FR-026: bad settings → exit 2, auth-disabled guard
└── unit/
    ├── test_settings.py
    └── test_token_verifier.py

scripts/
└── container-smoke-test.sh  # quickstart §4 as a script (US2, US4, FR-025)
```

**Structure Decision**: a single Python package under `src/` (the layout the existing Dockerfile already builds), tests split into contract / integration / unit. `app.build_app()` takes an optional injected verifier, so every security path can be tested in-process without a cluster.

## Implementation phases (input for `/speckit-tasks`)

1. **Setup**: pyproject + uv.lock, package skeleton, `.env.example` / `.gitignore` (untrack `.env`), ruff/mypy/pytest config, delete `server.py`/`requirements.txt`.
2. **Foundation**: `settings.py`, `log_config.py`, `cli.py`, `app.py` without auth; `hello` tool; `/healthz`.
3. **US1 (P1)**: MCP contract tests → green with the foundation.
4. **US2 (P1)**: Dockerfile edits, `.dockerignore`, smoke-test script.
5. **US3 (P1)**: `auth.py` verifier + cache, wiring in `app.py`, transport security, limits, refusal logger; integration tests for every refusal path.
6. **US4 (P2)**: health check in the image, verified by the smoke test.
7. **US5 (P2)**: startup validation, auth-disabled guard, exit codes; startup tests.
8. **Polish**: README rewrite, quickstart run-through, `mypy --strict`, coverage of `auth.py` at 100% of branches.

## Risks

| Risk | Mitigation |
|---|---|
| MCP SDK 2.x internals change (e.g. `AuthSettings.validate_token_resource` becomes default True in 3.0) | Version pinned in `uv.lock`; we don't set `resource_server_url`, so the 3.0 default doesn't affect us; contract tests catch regressions |
| TokenReview latency or outage | 3 s timeout, 30 s positive cache, fail closed; `/healthz` doesn't depend on it, so pods aren't restarted for a control-plane blip |
| Host allow-list misconfigured in the cluster → `421` for the agent | `MCP_ALLOWED_HOSTS` is documented in the deploy contract (D-006); the refusal log names `reason=host` |
| A dev leaves `MCP_AUTH_DISABLED=true` in a manifest | Startup refuses on non-loopback hosts |

## Complexity Tracking

No constitution violations to justify.
