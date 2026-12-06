# Research: Containerized MCP Server over Streamable HTTP

**Feature**: [spec.md](./spec.md) | **Plan**: [plan.md](./plan.md) | **Date**: 2026-12-06

All findings about the MCP SDK were checked against the installed `mcp==2.3.0` package source, not against tutorials. Many tutorials still target 1.x (`FastMCP`).

---

## R1. MCP server framework and transport

- **Decision**: Use the official MCP Python SDK `mcp==2.3.0` (`mcp.server.mcpserver.MCPServer`). Build the ASGI app with `MCPServer.streamable_http_app(...)` and serve it with our own `uvicorn.Server`, not `mcp.run()`.
- **Rationale**:
  - `streamable_http_app()` takes every knob the spec needs in one place: `streamable_http_path="/mcp"`, `max_request_body_size` (FR-027), `max_sessions` (FR-027), `transport_security` (FR-022), plus the auth wiring (`token_verifier`, `auth`).
  - Running uvicorn ourselves lets us set what `mcp.run()` hides: `timeout_graceful_shutdown` (FR-014), `server_header=False`, `proxy_headers=False` (no proxy in front), and our own log config (FR-015).
- **Alternatives considered**:
  - `mcp.run(transport="streamable-http")`: simplest, and what `server.py` does today. Rejected because it can't set the graceful-shutdown timeout or the log config.
  - Writing the transport by hand on Starlette: rejected, since it means re-implementing the protocol.
- **Session mode**: stateful (the SDK default), with JSON-RPC answers streamed as SSE. There is one consumer and one replica, and stateful mode is what makes `max_sessions` meaningful. Switching to `stateless_http=True` later is a one-line change if we ever scale out.

## R2. How the agent proves who it is

- **Decision**: Use a **projected Kubernetes service-account token**, audience-bound and short-lived, sent as `Authorization: Bearer <token>`. The server verifies it through the **TokenReview API** (`POST /apis/authentication.k8s.io/v1/tokenreviews`) with `spec.audiences=[MCP_TOKEN_AUDIENCE]`, then requires:
  1. `status.authenticated == true`;
  2. `status.audiences` contains `MCP_TOKEN_AUDIENCE`;
  3. `status.user.username == MCP_ALLOWED_SERVICE_ACCOUNT` (e.g. `system:serviceaccount:eptu:eptu-agent`).
- **Rationale**:
  - **No shared secret** (FR-019, SC-010). The kubelet issues and rotates the token, valid 1 hour or less (FR-019).
  - **Bound to the pod**: TokenReview rejects tokens of deleted pods. Offline JWT checks can't do that.
  - The audience pins the token to this server, so a token stolen from another service is useless here.
  - It plugs into the SDK's `TokenVerifier` protocol (`async def verify_token(token) -> AccessToken | None`), so the SDK's `RequireAuthMiddleware` answers `401` with a `WWW-Authenticate` header before any MCP handling.
- **Alternatives considered**:
  - **Static shared API key in a Secret**: simplest, but it never expires by itself and needs manual rotation. Rejected for the security goal.
  - **Offline JWT verification against the cluster's OIDC JWKS** (PyJWT is already in the dependency tree): no RBAC needed and no API call per request. But it doesn't detect deleted pods, and it adds key-rotation handling. Kept as a possible optimization if TokenReview latency ever matters.
  - **mTLS through a service mesh**: strong, but needs a mesh in the cluster. That belongs to the deploy repo and is out of scope (spec, Assumptions → TLS).
  - **Google OAuth (the old `.env` template)**: meant for human sign-in in a browser. Rejected, and its settings are removed.

## R3. Calling TokenReview from Python

- **Decision**: Call it with **`httpx.AsyncClient`**, which is already a dependency. There is no Kubernetes client library.
  - API URL: `MCP_K8S_API_URL` (default `https://kubernetes.default.svc`).
  - TLS trust: the in-pod CA file `/var/run/secrets/kubernetes.io/serviceaccount/ca.crt`.
  - Caller credential: the server's **own** service-account token, read from `/var/run/secrets/kubernetes.io/serviceaccount/token` **on each call**. Reading it each time picks up the kubelet's rotations, and the file is tiny and page-cached.
  - Timeout: `MCP_K8S_TIMEOUT_SECONDS` (default 3 s).
- **Rationale**: `kubernetes` and `kubernetes_asyncio` pull in dozens of packages to make one POST. Fewer dependencies means a smaller attack surface and a smaller image.
- **Fail closed** (spec edge case): a timeout, connection error or non-2xx answer from the API server makes `verify_token` return `None`. The request gets `401`, and the cause is logged at `ERROR`. The server never lets a request through when it can't verify.
- **Short positive cache**: a successful review is cached for **30 s**, keyed by the SHA-256 of the token. The raw token is never stored as a key or logged. This keeps one API call per 30 s per token instead of one per MCP message. Cost: a deleted pod's token can live up to 30 s longer. Failures are **not** cached.
- **Permission needed** (dependency D-004 in the deploy repo): `ClusterRoleBinding` to `system:auth-delegator` for the MCP server's service account.

## R4. Wiring auth into the SDK without extra endpoints

- **Decision**: Use `MCPServer(token_verifier=K8sTokenReviewVerifier(...), auth=AuthSettings(issuer_url=<MCP_K8S_API_URL>, resource_server_url=None))`.
- **Rationale**:
  - The SDK requires `AuthSettings` whenever a `token_verifier` is given.
  - With `resource_server_url=None`, the SDK does **not** add the `/.well-known/oauth-protected-resource` route. That keeps the server at exactly two paths (FR-018). We check the audience ourselves inside TokenReview (R2), so `validate_token_resource` stays off and no deprecation warning fires.
  - `AccessToken.client_id` is set to the service-account username. The SDK uses it as the principal that owns a session, so a session can't be taken over by a different identity.
- **Local development mode** (FR-026): when `MCP_AUTH_DISABLED=true`, the server is built **without** `token_verifier`/`auth`. Settings validation refuses this unless `MCP_HOST` is `127.0.0.1`, `localhost` or `::1`, and startup logs a `WARNING`.

## R5. Host / Origin protection (DNS rebinding)

- **Decision**: Pass an explicit `TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=MCP_ALLOWED_HOSTS, allowed_origins=MCP_ALLOWED_ORIGINS)`.
  - `MCP_ALLOWED_HOSTS` defaults to `["localhost:*", "127.0.0.1:*"]`. The deployment sets the Service names, e.g. `eptu-mcp`, `eptu-mcp:*`, `eptu-mcp.<ns>.svc:*` (D-006).
  - `MCP_ALLOWED_ORIGINS` defaults to empty. The agent isn't a browser and sends no `Origin`, which the SDK allows. Any browser `Origin` is refused.
- **Rationale**: Without explicit settings, the SDK turns this protection **off** on `0.0.0.0` (it only auto-enables for loopback hosts). So we must pass the settings ourselves.
- **Note**: the check applies only to `/mcp`, since it lives in the session manager. `/healthz` is unaffected, which kubelet probes rely on (they use the pod IP as `Host`).

## R6. Health endpoint

- **Decision**: `@mcp.custom_route("/healthz", methods=["GET"])` returns `200 text/plain "ok"`. Custom routes are not wrapped in `RequireAuthMiddleware`, so no token is needed (FR-024). The endpoint doesn't call the entrePatasETurnos API or the Kubernetes API (FR-012).
- **Alternatives considered**: a separate port for health (a "management" port). Rejected because it adds a second listener for no gain with a single consumer.

## R7. Refused-request logging

- **Decision**: Use a small pure-ASGI middleware, the outermost one, that logs every response with status `401`, `403`, `404` on `/mcp`, `413`, `421` or `503`. It records the method, path, client address, status and reason category, and **never** the headers.
  - `K8sTokenReviewVerifier` adds the specific reason at `INFO`: not authenticated, wrong audience, wrong identity, or API unavailable at `ERROR`.
  - Clients only ever see the SDK's generic `invalid_token` answer (FR-023).
- **Rationale**: The SDK answers a missing `Authorization` header before calling the verifier, so only an outer middleware sees every refusal.

## R8. Settings

- **Decision**: Use **pydantic-settings** (`BaseSettings`, `env_prefix="MCP_"`). `.env` is read only when the file exists, which covers local runs (FR-016). Validation errors are turned into one log line naming the field, followed by `exit(2)` (FR-011). Pydantic's error text includes the input value, so we print only `loc` and `msg`, never `input`.
- `python-dotenv` is dropped, because pydantic-settings reads `.env` itself.

## R9. Packaging and container

- **Decision**: Make it a **uv project**: `pyproject.toml` + `uv.lock` + `src/entrepataseturnos_mcp/`, with console script `entrepataseturnos-mcp`. That's exactly the layout the existing multi-stage `Dockerfile` already expects, so the Dockerfile needs only small edits:
  - Remove the Google/Redis/encryption-key comment.
  - Add `STOPSIGNAL SIGTERM` (the default, made explicit).
  - Keep `USER 10001`, the HEALTHCHECK on `/healthz`, and `PYTHONDONTWRITEBYTECODE=1` (needed for a read-only root filesystem). Bytecode is compiled at build time (`UV_COMPILE_BYTECODE=1`).
- **Rationale**: The lockfile pins hashes for every transitive dependency, giving reproducible and auditable images (FR-007, FR-008). Fixing the project layout to match the Dockerfile is less work than rewriting a good Dockerfile.
- **Alternatives considered**: keep `requirements.txt` and change the Dockerfile to `pip install -r` (the README's old plan). That works too, but transitive dependencies aren't locked and `pip` ends up in the runtime image. Rejected. `requirements.txt` is deleted, and the README switches to `uv sync` / `uv run`.
- **Python**: 3.13 (Dockerfile `ARG`). uv installs it locally (the machine has 3.12).
- **Repository hygiene**: `.env` is tracked in git today. It's renamed to `.env.example` (placeholders only), and `.env` is added to `.gitignore`.

## R10. Testing

- **Decision**: `pytest` + `anyio` (already in the tree via the SDK) + `httpx` in-process tests with `httpx.ASGITransport` against the Starlette app. There are no network or cluster calls.
  - TokenReview is faked with `httpx.MockTransport` injected into the verifier. No `respx` needed.
  - Contract tests drive `/mcp` with the SDK's own `streamable_http_client` + `ClientSession` against the in-process app: initialize, list tools, call `hello`.
    The SDK client takes an `httpx2.AsyncClient` (a fork shipped with `mcp` 2.x, not `httpx`), so these tests use `httpx2.ASGITransport` and set the `Authorization` header on that client.
  - Container smoke test: a shell script (quickstart §4) that builds the image, runs it read-only as user 10001 with `MCP_AUTH_DISABLED` off, and checks `/healthz` plus a `401` on `/mcp`.
- **Lint/format**: `ruff`. Type check: `mypy --strict` on `src/`. These are dev-only dependencies (`[dependency-groups] dev`).

## R11. Graceful shutdown

- **Decision**: `uvicorn.Config(timeout_graceful_shutdown=8)`. With Kubernetes' default 30 s grace period and Docker's default 10 s `stop` timeout, 8 s leaves room for the process to exit before SIGKILL (FR-014, US2-AS4). The session manager's lifespan closes open sessions on shutdown.
