# Data Model: Containerized MCP Server over Streamable HTTP

**Feature**: [spec.md](./spec.md) | **Date**: 2026-12-06

The server stores nothing on disk and uses no database. The "data" here is its runtime settings, the identity it derives from each request, and short-lived values held in memory.

---

## 1. Settings (runtime settings)

Read once at startup from environment variables with the prefix `MCP_` (plus `.env` when the file exists). The full contract, with defaults, is in [contracts/configuration.md](./contracts/configuration.md).

| Field | Type | Default | Validation |
|---|---|---|---|
| `host` | str | `0.0.0.0` | not empty |
| `port` | int | `8000` | 1–65535 |
| `log_level` | enum | `INFO` | DEBUG, INFO, WARNING, ERROR, CRITICAL |
| `api_base_url` | http(s) URL | `http://eptu-api` | valid URL; not used by this feature's tools, validated for the next feature |
| `api_timeout_seconds` | float | `10` | > 0, ≤ 60 |
| `auth_disabled` | bool | `false` | if `true`, `host` MUST be `127.0.0.1`, `localhost` or `::1` (FR-026) |
| `token_audience` | str | `entrepataseturnos-mcp` | not empty when auth is on |
| `allowed_service_account` | str | — (**required** when auth is on) | matches `system:serviceaccount:<ns>:<name>` (DNS-1123 labels) |
| `k8s_api_url` | https URL | `https://kubernetes.default.svc` | https only |
| `k8s_timeout_seconds` | float | `3` | > 0, ≤ 10 |
| `k8s_token_path` | path | `/var/run/secrets/kubernetes.io/serviceaccount/token` | must exist at startup when auth is on |
| `k8s_ca_path` | path | `/var/run/secrets/kubernetes.io/serviceaccount/ca.crt` | must exist at startup when auth is on |
| `allowed_hosts` | list[str] | `["localhost:*", "127.0.0.1:*"]` | not empty |
| `allowed_origins` | list[str] | `[]` | each a scheme://host[:port] |
| `max_request_bytes` | int | `1048576` (1 MiB) | 1 KiB – 4 MiB |
| `max_sessions` | int | `50` | 1–1000 |

**Rules**:
- An invalid or missing value stops startup with exit code 2 and one log line per field: `invalid setting MCP_<FIELD>: <reason>`. The input value is never printed (FR-011).
- Nothing in Settings is a secret. The only credentials, the server's own token and the agent's token, are never settings.

## 2. Agent Identity (`AccessToken`, per request)

Built by the token verifier from a successful TokenReview. It's the SDK's `mcp.server.auth.provider.AccessToken`:

| Field | Value |
|---|---|
| `token` | the bearer token (kept in the request scope only; never logged, never cached raw) |
| `client_id` | `status.user.username`, e.g. `system:serviceaccount:eptu:eptu-agent` |
| `subject` | same as `client_id` |
| `scopes` | `[]` (scopes aren't used; identity is all-or-nothing) |
| `expires_at` | `None` (lifetime is enforced by TokenReview) |
| `resource` | `token_audience` |
| `claims` | `{"pod_name": …, "pod_uid": …}` from `status.user.extra` when present (logging and audit only) |

**Rule (FR-019)**: an identity is accepted only when **all** of these hold:
`authenticated == true` ∧ `token_audience ∈ status.audiences` ∧ `username == allowed_service_account`.

## 3. TokenReview exchange (outbound, per uncached token)

Request: `POST {k8s_api_url}/apis/authentication.k8s.io/v1/tokenreviews`, authorized with the server's own token (read fresh from `k8s_token_path`).

```json
{ "apiVersion": "authentication.k8s.io/v1", "kind": "TokenReview",
  "spec": { "token": "<agent token>", "audiences": ["<token_audience>"] } }
```

Fields used from the response: `status.authenticated`, `status.audiences[]`, `status.user.username`, `status.user.extra["authentication.kubernetes.io/pod-name"|"…/pod-uid"]`, `status.error`.

## 4. Verification cache entry (in memory)

| Field | Type | Notes |
|---|---|---|
| key | `sha256(token)` hex | the raw token is never a key |
| identity | Agent Identity minus `token` | |
| expires_at | monotonic time | `now + 30 s` |

- Only **successful** reviews are cached. Failures are always re-checked (fail closed, no negative caching).
- Size is bounded (at most 128 entries, oldest evicted first). The cache is lost on restart, and that's fine.

### State transitions of a request to `/mcp`

```text
received
  ├─ Host / Origin not allowed ─────────────► 421 / 403   (refused, logged)
  ├─ body > max_request_bytes ──────────────► 413         (refused, logged)
  ├─ no "Authorization: Bearer" ────────────► 401         (refused, logged)
  ├─ cache hit (valid) ─────────────────────► authorized
  └─ TokenReview
        ├─ API error / timeout ─────────────► 401         (fail closed, ERROR log)
        ├─ not authenticated / wrong audience / wrong identity ► 401 (INFO log with reason)
        └─ ok ──► cache 30 s ───────────────► authorized
authorized
  ├─ new session and sessions ≥ max_sessions ► 503 "Too many open sessions" (logged)
  └─ MCP handling (initialize, tools/list, tools/call …)
```

## 5. MCP Server, Tool and Client Session

- **MCP Server**: `name="entrepataseturnos"`, `instructions="Tools for the entrePatasETurnos pet services."`, `version` = package version.
- **Tool `hello`**: input `{name: string, required, 1–100 chars}` → output `string`. The full schema is in [contracts/mcp-tools.md](./contracts/mcp-tools.md).
- **Client Session**: managed by the SDK (stateful Streamable HTTP, `Mcp-Session-Id` header). It's owned by the `client_id` that created it, and closed after 30 min idle (SDK default) or on `DELETE /mcp`. At most `max_sessions` at once.
