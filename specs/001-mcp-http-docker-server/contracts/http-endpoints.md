# Contract: HTTP Endpoints

One port (`MCP_PORT`, default `8000`), plain HTTP (TLS is out of scope, see spec Assumptions). Exactly two paths (FR-018). Any other path answers `404`. The address set and the answers for every other path are owned by [spec 003](../../003-mcp-only-endpoint/contracts/http-endpoints.md).

---

## `POST | GET | DELETE /mcp` — MCP Streamable HTTP endpoint

Implements the MCP Streamable HTTP transport (stateful sessions, JSON-RPC 2.0, server→client messages streamed as `text/event-stream`). Protocol behavior is the MCP specification's. This contract covers only what this server adds or pins down.

### Request requirements

| Header | Required | Rule |
|---|---|---|
| `Authorization` | yes (unless `MCP_AUTH_DISABLED=true` on loopback) | `Bearer <projected service-account token>` with audience `MCP_TOKEN_AUDIENCE`, belonging to `MCP_ALLOWED_SERVICE_ACCOUNT` |
| `Host` | yes | must match `MCP_ALLOWED_HOSTS` (`name`, or `name:*` for any port) |
| `Origin` | no | if present, must be in `MCP_ALLOWED_ORIGINS` (empty by default, so any browser origin is refused) |
| `Content-Type` | POST | `application/json` |
| `Accept` | POST | `application/json, text/event-stream` |
| `Mcp-Session-Id` | after `initialize` | as returned by the server |

Body: at most `MCP_MAX_REQUEST_BYTES` (default 1 MiB).

### Responses this server guarantees

Checks run in this order, and the first failure answers:

| Order | Condition | Status | Body / headers |
|---|---|---|---|
| 1 | `Host` not allowed | `421` | `Invalid Host header` |
| 2 | `Origin` present and not allowed | `403` | `Invalid Origin header` |
| 3 | missing / malformed bearer, or token rejected for **any** reason (not authenticated, wrong audience, wrong identity, Kubernetes API unavailable) | `401` | `{"error":"invalid_token","error_description":"Authentication required"}` + `WWW-Authenticate: Bearer error="invalid_token", …` — same answer for every reason (FR-023) |
| 4 | body larger than the limit | `413` | error text |
| 5 | new session while `max_sessions` are open | `503` | JSON-RPC error "Too many open sessions" |
| — | authorized | per MCP spec | `200` (JSON or SSE), `202` for notifications |

*Order note*: steps 1–2 run inside the SDK's session manager and step 3 runs in the auth middleware that wraps it. So in practice a bad token is refused (`401`) before Host/Origin are looked at. Either way, nothing reaches a tool.

**Server-side logging** (FR-023): every row except "authorized" emits one log line: `refused status=<code> reason=<category> client=<ip> path=/mcp`. No header values, tokens or bodies.

### Session ownership

A session belongs to the identity that created it. A request carrying `Mcp-Session-Id` from a different identity is refused by the SDK.

---

## `GET /healthz` — liveness

| | |
|---|---|
| Auth | none (FR-024) |
| Host / Origin checks | none (kubelet probes use the pod IP) |
| Response | `200`, `Content-Type: text/plain`, body `ok` |
| Depends on | nothing external: not the entrePatasETurnos API, not the Kubernetes API (FR-012) |
| Latency | < 1 s (SC-005) |

Any method other than `GET` (including `HEAD`) → `405` (spec 003 FR-004).

---

## Anything else

`404`. That includes `/`, `/docs`, `/.well-known/*`: no OAuth metadata is published (research R4).

Trailing-slash variants (`/mcp/`, `/healthz/`) also answer `404`, with no redirect. See spec 003.
