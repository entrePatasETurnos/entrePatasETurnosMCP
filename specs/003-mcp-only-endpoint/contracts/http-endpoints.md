# Contract: HTTP Address Set (supersedes 001's path rules)

**Feature**: [spec.md](../spec.md) | **Date**: 2026-12-07

This contract owns **which paths exist and what every other path answers**. The behavior of `/mcp` itself (headers, auth, Host/Origin checks, limits, sessions) is unchanged and stays in [001 contracts/http-endpoints.md](../../001-mcp-http-docker-server/contracts/http-endpoints.md). That file's "Exactly two paths" line and its "Anything else" section point here.

---

## Allowed set

| Path | Methods | Auth | Purpose |
|---|---|---|---|
| `/mcp` | `GET`, `POST`, `DELETE` | bearer (spec 001) | MCP Streamable HTTP, the only application address |
| `/healthz` | `GET` | none | liveness only, body `ok` (spec 001 FR-012/FR-024; this spec FR-004) |

Nothing else, in either auth mode. Defined once as `ALLOWED_PATHS` ([data-model.md](../data-model.md)).

---

## Answers this server guarantees

| Request | Status | Body | Notes |
|---|---|---|---|
| any method on a path not in the set, with or without credential | `404` | `Not Found` (text/plain) | Includes `/api/chat`, `/api`, `/chat`, `/`, `/docs`, `/openapi.json`, `/.well-known/*`, `/MCP`, `/mcp/extra` |
| `/mcp/` or `/healthz/` (trailing slash) | `404` | `Not Found` | **Changed**: was `307` → canonical path (research R3) |
| `OPTIONS` or `HEAD` on a path not in the set | `404` | `Not Found` (empty for HEAD) | No preflight, no `Allow` header |
| `HEAD /healthz` | `405` | `Method Not Allowed` | **Changed**: was `200` (research R4) |
| any method other than `GET` on `/healthz` | `405` | `Method Not Allowed` | `Allow: GET` |
| a method other than `GET`/`POST`/`DELETE` on `/mcp` | `405` | JSON-RPC error | Transport behavior, unchanged |
| a path that decodes or normalizes to `/mcp` (e.g. `/%6dcp`) | per `/mcp` | per `/mcp` | It *is* the MCP address (research R5) |

On top of that, for every answer:
- No `Server` header (the launcher sets `server_header=False`).
- No body, header or redirect that names a valid path, except an `Allow` header on a path that already exists.
- Every `404` is logged once as `refused status=404 reason=not_found client=<ip> method=<m> path=<p>`, with no header values, tokens or bodies (spec 001 FR-023, this spec FR-006).

---

## Enforcement (FR-005)

| Check | Where | Fails when |
|---|---|---|
| Route inventory | `tests/unit/test_route_inventory.py` | the built app's paths ≠ `ALLOWED_PATHS` (either auth mode), or any route is a mount, host or sub-app. The message names the extra or missing path |
| Probe list | `tests/contract/test_http_endpoints.py` | any probe path or method answers anything but `404` |
| Container probes | `scripts/container-smoke-test.sh` | `/api/chat` or `/mcp/` is not `404` on the real image, or a `Server` header is present |

All three run on every pull request through the existing CI jobs "Tests" and "Container check" (spec 002).
