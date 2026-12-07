# Data Model: MCP-Only Endpoint Surface

**Feature**: [spec.md](spec.md) | **Date**: 2026-12-07

This feature stores no data. Its one entity is a piece of configuration fixed in code.

## Allowed address set

The complete list of HTTP paths the server answers on.

| Field | Value | Notes |
|---|---|---|
| `ALLOWED_PATHS` | `("/mcp", "/healthz")` | Ordered tuple, defined once in `src/entrepataseturnos_mcp/app.py`, next to `MCP_PATH` |
| `/mcp` methods | `GET`, `POST`, `DELETE` | Owned by the MCP Streamable HTTP transport. Any other method → `405` from the transport |
| `/healthz` methods | `GET` only | `HEAD` and the rest → `405` (research R4) |

### Validation rules

- The paths in the server's route table MUST equal `ALLOWED_PATHS` exactly, in both auth modes (FR-005).
- Every route MUST be a plain path route. Mounts, host routes and sub-applications are forbidden (research R7).
- Matching is exact: case-sensitive, no trailing-slash redirect (research R3), no prefix match.
- It is not configurable. No setting or environment variable can add a path.

### Who uses it

| Consumer | How |
|---|---|
| `build_app` | registers exactly these routes |
| route-inventory test | compares the built app's routes to it |
| probe tests | treat every path not in it as one that must answer `404` |
| docs and contracts | name exactly these paths ([contracts/http-endpoints.md](contracts/http-endpoints.md)) |

### State transitions

None. Changing the set means changing the spec, then this constant, then the docs, in that order.
