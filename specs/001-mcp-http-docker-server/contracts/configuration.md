# Contract: Runtime Configuration and Container

This is the interface between this repository and **deployEntrePatasETurnos**: what the image accepts and what it expects from its runtime.

## Environment variables

All variables are prefixed `MCP_`. Locally, a `.env` file is read if present (template: `.env.example`). None of them is a secret.

| Variable | Default | Required | Meaning |
|---|---|---|---|
| `MCP_HOST` | `0.0.0.0` (image) / `127.0.0.1` (`.env.example`) | no | listen address |
| `MCP_PORT` | `8000` | no | listen port |
| `MCP_LOG_LEVEL` | `INFO` | no | `DEBUG`/`INFO`/`WARNING`/`ERROR`/`CRITICAL` |
| `MCP_API_BASE_URL` | `http://eptu-api` | no | entrePatasETurnos API (used by future tools) |
| `MCP_API_TIMEOUT_SECONDS` | `10` | no | per-call timeout to the API |
| `MCP_AUTH_DISABLED` | `false` | no | `true` allowed **only** with a loopback `MCP_HOST`; otherwise startup fails |
| `MCP_ALLOWED_SERVICE_ACCOUNT` | — | **yes**, when auth is on | e.g. `system:serviceaccount:eptu:eptu-agent` |
| `MCP_TOKEN_AUDIENCE` | `entrepataseturnos-mcp` | no | audience the agent's projected token must carry |
| `MCP_K8S_API_URL` | `https://kubernetes.default.svc` | no | Kubernetes API for TokenReview |
| `MCP_K8S_TIMEOUT_SECONDS` | `3` | no | TokenReview timeout |
| `MCP_K8S_TOKEN_PATH` | `/var/run/secrets/kubernetes.io/serviceaccount/token` | no | server's own token |
| `MCP_K8S_CA_PATH` | `/var/run/secrets/kubernetes.io/serviceaccount/ca.crt` | no | cluster CA |
| `MCP_ALLOWED_HOSTS` | `["localhost:*","127.0.0.1:*"]` | no (set it in cluster) | JSON list of allowed `Host` values |
| `MCP_ALLOWED_ORIGINS` | `[]` | no | JSON list of allowed `Origin` values |
| `MCP_MAX_REQUEST_BYTES` | `1048576` | no | request body cap |
| `MCP_MAX_SESSIONS` | `50` | no | concurrent session cap |

**Removed** (no longer read): `MCP_PUBLIC_BASE_URL`, `MCP_GOOGLE_CLIENT_ID`, `MCP_GOOGLE_CLIENT_SECRET`, `MCP_REDIS_URL`, `MCP_TOKEN_ENCRYPTION_KEY`, `MCP_ACCESS_TOKEN_TTL_SECONDS`.

## Startup behavior

| Situation | Behavior |
|---|---|
| All settings valid | log `starting host=… port=… auth=on audience=… allowed=…`, then serve |
| Invalid/missing setting | log `invalid setting MCP_<NAME>: <reason>` per field (no values), exit code **2**, within 5 s (SC-004) |
| `MCP_AUTH_DISABLED=true` + loopback host | log `WARNING auth disabled: local development only`, serve |
| `MCP_AUTH_DISABLED=true` + non-loopback host | exit code **2** |
| Auth on but token or CA file missing | exit code **2** (`MCP_K8S_TOKEN_PATH` / `MCP_K8S_CA_PATH`) |
| Port in use | log the error, exit code **1** |
| SIGTERM | stop accepting, finish in-flight requests, exit **0** within 8 s |

## Container image

| Property | Value |
|---|---|
| Name | `entrepataseturnos/mcp:<tag>` |
| Entrypoint | `entrepataseturnos-mcp` |
| User | `app`, UID/GID **10001**, no shell, no home |
| Exposed port | `8000` |
| Health check | `GET http://127.0.0.1:$MCP_PORT/healthz`, every 30 s, 5 s timeout, 3 retries, 10 s start period |
| Filesystem | runs with a **read-only** root filesystem; writes nothing but stdout/stderr |
| Capabilities | needs none (port ≥ 1024) |
| Secrets in image | none (SC-006) |
| Logs | stdout, one line per event |

## What the deployment must provide (spec Dependencies D-001…D-006)

- **D-001**: `ClusterIP` Service only, port 80 → 8000 or 8000 → 8000.
- **D-002**: default-deny NetworkPolicy, plus ingress from pods labeled as the agent on TCP 8000.
- **D-003**: the agent pod mounts a projected token with `audience: entrepataseturnos-mcp` and `expirationSeconds: 3600` (or less), and sends it as a bearer token, re-reading the file on each call.
- **D-004**: the server's ServiceAccount has a `ClusterRoleBinding` to `system:auth-delegator`, and nothing else. `automountServiceAccountToken: true` on the server pod (it needs its own token).
- **D-005**: pod `securityContext`: `runAsNonRoot: true`, `runAsUser: 10001`, `allowPrivilegeEscalation: false`, `readOnlyRootFilesystem: true`, `capabilities.drop: [ALL]`, `seccompProfile: RuntimeDefault`.
- **D-006**: env `MCP_ALLOWED_SERVICE_ACCOUNT`, `MCP_TOKEN_AUDIENCE`, `MCP_ALLOWED_HOSTS` (the Service's DNS names), `MCP_API_BASE_URL`.
