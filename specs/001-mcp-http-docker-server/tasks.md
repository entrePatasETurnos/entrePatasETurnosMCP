---

description: "Task list for the containerized MCP server over Streamable HTTP"
---

# Tasks: Containerized MCP Server over Streamable HTTP

**Input**: Design documents from `specs/001-mcp-http-docker-server/`

**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md)

**Tests**: Included. The plan's structure defines contract, integration and unit suites, and every user story has an independent test in the spec. Within each story, write the tests first and see them fail before implementing.

**Organization**: Tasks are grouped by user story (spec priorities: US1, US2, US3 = P1; US4, US5 = P2), so each story can be implemented and verified on its own.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on unfinished tasks)
- **[Story]**: the user story the task belongs to (US1–US5)
- Paths are relative to the repository root (single project: `src/`, `tests/`)

## Reference facts (from research.md; verified against the installed `mcp==2.3.0`)

- Server class: `from mcp.server.mcpserver import MCPServer`. ASGI app: `mcp.streamable_http_app(streamable_http_path="/mcp", max_request_body_size=..., max_sessions=..., transport_security=..., host=...)` returns a Starlette app with a lifespan that runs the session manager.
- Auth: `MCPServer(token_verifier=<obj with async verify_token(token) -> AccessToken | None>, auth=AuthSettings(issuer_url=<url>, resource_server_url=None))`. Imports: `mcp.server.auth.provider.{TokenVerifier, AccessToken}` and `mcp.server.auth.settings.AuthSettings`. Leave `resource_server_url=None` so that no `/.well-known/oauth-protected-resource` route is added.
- Transport security: `mcp.server.transport_security.TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=[...], allowed_origins=[...])`. The SDK answers `421` for a bad Host, `403` for a bad Origin, and `503` "Too many open sessions" when the session cap is reached.
- Health route: `@mcp.custom_route("/healthz", methods=["GET"])`. Custom routes are not wrapped by the auth requirement.
- The SDK client is `mcp.client.streamable_http.streamable_http_client(url, http_client=httpx2.AsyncClient(...))` together with `mcp.ClientSession`. It uses **`httpx2`**, not `httpx`, so in-process tests use `httpx2.ASGITransport(app=...)`.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Turn the repository into a uv project with the layout the Dockerfile expects.

- [X] T001 Create `pyproject.toml` at the repo root: `[project] name="entrepataseturnos-mcp"`, `version="0.1.0"`, `requires-python=">=3.13"`, dependencies `mcp==2.3.0`, `uvicorn==0.54.0`, `httpx==0.28.1`, `pydantic-settings==2.16.3`; `[project.scripts] entrepataseturnos-mcp = "entrepataseturnos_mcp.cli:main"`; build backend `hatchling` with `packages = ["src/entrepataseturnos_mcp"]`; `[dependency-groups] dev = ["pytest", "ruff", "mypy"]`; `[tool.pytest.ini_options] testpaths=["tests"]`; `[tool.ruff] line-length=120, target-version="py313"`, lint select `["E","F","I","B","UP","S","ASYNC"]` (allow `S101` in `tests/`); `[tool.mypy] strict=true, files=["src"]`
- [X] T002 Create the package skeleton: `src/entrepataseturnos_mcp/__init__.py` (`__version__ = importlib.metadata.version("entrepataseturnos-mcp")`), `src/entrepataseturnos_mcp/__main__.py` (calls `cli.main()`), `src/entrepataseturnos_mcp/tools/__init__.py`, and empty `tests/__init__.py`, `tests/contract/__init__.py`, `tests/integration/__init__.py`, `tests/unit/__init__.py`
- [X] T003 Run `uv lock` and `uv sync` with Python 3.13 (`uv python install 3.13` if missing) to produce `uv.lock`; check that `uv run python -c "import mcp.server.mcpserver"` works
- [X] T004 [P] Run `git mv .env .env.example` and rewrite `.env.example` with placeholders only (no real values), following contracts/configuration.md: `MCP_HOST=127.0.0.1`, `MCP_PORT=8000`, `MCP_LOG_LEVEL=INFO`, `MCP_API_BASE_URL=http://localhost:8080`, `MCP_AUTH_DISABLED=true`, a commented `# MCP_ALLOWED_SERVICE_ACCOUNT=system:serviceaccount:eptu:eptu-agent`. Remove every `MCP_GOOGLE_*`, `MCP_REDIS_URL`, `MCP_TOKEN_ENCRYPTION_KEY`, `MCP_PUBLIC_BASE_URL`, `MCP_ACCESS_TOKEN_TTL_SECONDS` line
- [X] T005 [P] Create `.gitignore` with `.env`, `.venv/`, `__pycache__/`, `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/`, `dist/`
- [X] T006 [P] Update `.dockerignore` so it also excludes `tests/`, `specs/`, `scripts/`, `.specify/`, `.claude/`, `.env`, `.env.*`, `.git/`, `.venv/` and the caches (keep `README.md`, `pyproject.toml`, `uv.lock`, `src/`)
- [X] T007 Delete `server.py` and `requirements.txt`; their contents move into the package (T010, T011) and into `pyproject.toml` (T001)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Settings, logging, the app factory, the `hello` tool and the entrypoint. Every story builds on these. The server runs here **without auth**; US3 adds it.

**⚠️ CRITICAL**: no user-story work starts before this phase is complete.

- [X] T008 Create `src/entrepataseturnos_mcp/settings.py`: `class Settings(BaseSettings)` with `model_config = SettingsConfigDict(env_prefix="MCP_", env_file=".env", env_file_encoding="utf-8", extra="ignore")` and these fields, using the defaults and constraints from data-model.md §1 verbatim:
  - `host: str = "0.0.0.0"` (not empty)
  - `port: int = 8000` ("1–65535")
  - `log_level: Literal["DEBUG","INFO","WARNING","ERROR","CRITICAL"] = "INFO"`
  - `api_base_url: AnyHttpUrl = "http://eptu-api"`
  - `api_timeout_seconds: float = 10` ("> 0, ≤ 60")
  - `auth_disabled: bool = False`
  - `token_audience: str = "entrepataseturnos-mcp"` ("not empty when auth is on")
  - `allowed_service_account: str | None = None` ("required when auth is on"; "matches `system:serviceaccount:<ns>:<name>` (DNS-1123 labels)")
  - `k8s_api_url: AnyHttpUrl = "https://kubernetes.default.svc"` ("https only")
  - `k8s_timeout_seconds: float = 3` ("> 0, ≤ 10")
  - `k8s_token_path: Path = Path("/var/run/secrets/kubernetes.io/serviceaccount/token")`
  - `k8s_ca_path: Path = Path("/var/run/secrets/kubernetes.io/serviceaccount/ca.crt")`
  - `allowed_hosts: list[str] = ["localhost:*", "127.0.0.1:*"]` ("not empty")
  - `allowed_origins: list[str] = []` ("each a scheme://host[:port]")
  - `max_request_bytes: int = 1048576` ("1 KiB – 4 MiB")
  - `max_sessions: int = 50` ("1–1000")

  Leave the auth cross-field rules (required service account, token/CA files exist, loopback-only `auth_disabled`) to T030 in US3.
- [X] T009 [P] Create `src/entrepataseturnos_mcp/log_config.py`: `configure_logging(level: str) -> None` sends stdlib logging to **stdout**, one line per event, format `%(asctime)s %(levelname)s %(name)s %(message)s`, and routes the `uvicorn`, `uvicorn.error`, `uvicorn.access` and `mcp` loggers through it at the same level (FR-015). Never log headers or request bodies.
- [X] T010 [P] Create `src/entrepataseturnos_mcp/tools/hello.py`: `def register(mcp: MCPServer) -> None` registers tool `hello(name: Annotated[str, Field(min_length=1, max_length=100, description="Who to greet.")]) -> str` with docstring `Greet someone. A first tool to check the server works.`, returning `f"Olá, {name}! O servidor MCP está funcionando."` (contracts/mcp-tools.md). Wire it up in `src/entrepataseturnos_mcp/tools/__init__.py` as `register_tools(mcp)`.
- [X] T011 Create `src/entrepataseturnos_mcp/app.py`: `build_mcp(settings) -> MCPServer` with `name="entrepataseturnos"`, `instructions="Tools for the entrePatasETurnos pet services."`, `version=__version__`, `log_level=settings.log_level`, calling `register_tools`, and registering `GET /healthz` → `PlainTextResponse("ok")` with no external calls (FR-012, FR-024). Also `build_app(settings) -> Starlette` that returns `mcp.streamable_http_app(streamable_http_path="/mcp", max_request_body_size=settings.max_request_bytes, max_sessions=settings.max_sessions, host=settings.host)`. Transport security and auth come in US3.
- [X] T012 Create `src/entrepataseturnos_mcp/cli.py`: `main() -> None` loads `Settings()`, calls `configure_logging`, logs `starting host=… port=… auth=off|on`, builds the app, and runs `uvicorn.Server(uvicorn.Config(app, host, port, log_config=None, server_header=False, proxy_headers=False, timeout_graceful_shutdown=8))` (research R1, R11). For now a settings error may raise; US5 turns it into exit code 2.
- [X] T013 Create `tests/conftest.py` with fixtures: `settings_factory(**overrides)` that builds `Settings` with `_env_file=None` (tests never read the real `.env`), and `app_client`, an `httpx.AsyncClient(transport=httpx.ASGITransport(app=...), base_url="http://localhost")` that runs the app lifespan (wrap with `app.router.lifespan_context(app)`). Use `anyio` with the `asyncio` backend via `pytest.mark.anyio` and an `anyio_backend` fixture returning `"asyncio"`.
- [X] T014 Run `uv run entrepataseturnos-mcp` with `MCP_HOST=127.0.0.1`, then check by hand that `curl -i localhost:8000/healthz` gives `200 ok`. Remove any leftover reference to `server.py` in the code.

**Checkpoint**: the server starts locally and serves `/mcp` (no auth yet) and `/healthz`.

---

## Phase 3: User Story 1 — Connect an AI client to the running server (Priority: P1) 🎯 MVP

**Goal**: an MCP client connects over Streamable HTTP, sees the server's identity and tools, and runs `hello`.

**Independent Test**: start the server, connect the SDK client (or the MCP Inspector) to `/mcp`, list tools, call `hello("Ana")` and get the greeting.

### Tests for User Story 1 ⚠️ write first, see them fail

- [X] T015 [P] [US1] Create `tests/contract/test_mcp_protocol.py` using `streamable_http_client("http://localhost/mcp", http_client=httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://localhost"))` + `ClientSession`, with the app lifespan running. Cases:
  - (a) `initialize` → `serverInfo.name == "entrepataseturnos"` and instructions equal `"Tools for the entrePatasETurnos pet services."`;
  - (b) `list_tools` includes `hello` with its description and an input schema whose `name` is required, `minLength` 1, `maxLength` 100;
  - (c) `call_tool("hello", {"name": "Ana"})` → `isError` false, text `Olá, Ana! O servidor MCP está funcionando.`;
  - (d) `{}`, `{"name": ""}` and a 101-character name → `isError` true, and a following `hello` call on the same session still succeeds (FR-005);
  - (e) two concurrent sessions each call `hello` successfully (FR-006).

  Use `settings_factory(host="127.0.0.1")` and no auth.
- [X] T016 [P] [US1] Create `tests/unit/test_hello.py`: check the greeting text, and that `register_tools` registers exactly one tool named `hello`

### Implementation for User Story 1

- [X] T017 [US1] Make T015/T016 pass, adjusting `src/entrepataseturnos_mcp/tools/hello.py` and `src/entrepataseturnos_mcp/app.py` as needed. If the SDK raises validation errors as protocol errors instead of `isError` results, catch and convert them inside the tool layer so the contract in contracts/mcp-tools.md holds.
- [X] T018 [US1] Add per-call logging in `src/entrepataseturnos_mcp/tools/__init__.py`: a small wrapper or decorator applied to every tool logs `tool=<name> outcome=ok|error duration_ms=<n> client=<client_id or "-">` and never logs arguments (contracts/mcp-tools.md). Add an assertion with `caplog` in `tests/unit/test_hello.py`.

**Checkpoint**: US1 is done. `uv run pytest tests/contract/test_mcp_protocol.py tests/unit/test_hello.py` is green, and the MCP Inspector works against `uv run entrepataseturnos-mcp` (quickstart §2).

---

## Phase 4: User Story 2 — Run the server as a container (Priority: P1)

**Goal**: build the image from a clean checkout, without secrets, run it as non-root on a read-only filesystem, and stop it cleanly.

**Independent Test**: `docker build`, `docker run` with runtime settings, MCP reachable from the host, `docker stop` in under 10 s.

### Tests for User Story 2 ⚠️

- [X] T019 [P] [US2] Create `scripts/container-smoke-test.sh` (bash, `set -euo pipefail`, executable). It builds `entrepataseturnos/mcp:smoke` and runs it `--read-only --cap-drop ALL --security-opt no-new-privileges -p 18000:8000`, then checks:
  - `docker run --rm <img> id -u` prints `10001`;
  - `/healthz` → `ok`;
  - `POST /mcp` returns the status expected for the current phase (an `EXPECT_MCP_STATUS` variable, default `401`; before US3 run it with `MCP_AUTH_DISABLED` unset and `EXPECT_MCP_STATUS=406`, since the request lacks the `Accept` header);
  - `GET /` → `404`;
  - `docker history --no-trunc` has no `secret|password|token=`;
  - `time docker stop` takes < 10 s and the exit code is 0.

  It always removes the container on exit (`trap`). Follow quickstart §3–§4.

### Implementation for User Story 2

- [X] T020 [US2] Edit `Dockerfile`:
  - remove the `MCP_GOOGLE_CLIENT_SECRET, MCP_REDIS_URL, MCP_TOKEN_ENCRYPTION_KEY` comment and replace it with "No secrets are baked in. The only credential the server uses is its own service-account token, mounted by Kubernetes at runtime";
  - add `STOPSIGNAL SIGTERM`;
  - keep `PYTHONDONTWRITEBYTECODE=1`, `UV_COMPILE_BYTECODE=1`, `USER app` (10001), `EXPOSE 8000`, `HEALTHCHECK` and `CMD ["entrepataseturnos-mcp"]`;
  - check that `COPY README.md* ./` still fits `.dockerignore` (T006).
- [X] T021 [US2] Make the server work on a read-only root filesystem: check that nothing writes to disk at runtime (no bytecode, no temp files, no `.env` lookup failure). pydantic-settings must tolerate a missing `.env`. Fix whatever `scripts/container-smoke-test.sh` reveals in `src/entrepataseturnos_mcp/`.
- [X] T022 [US2] Run `EXPECT_MCP_STATUS=406 scripts/container-smoke-test.sh` until it passes. Record the image size and the build time in the PR description (SC-001 input).

**Checkpoint**: US2 is done. The image builds and runs hardened. MCP clients on the host can reach it.

---

## Phase 5: User Story 3 — Only the agent can use the server (Priority: P1)

**Goal**: every `/mcp` request needs the agent's projected service-account token, checked through TokenReview. Anything else gets `401`, nothing reaches a tool, and the server fails closed.

**Independent Test**: with `MCP_ALLOWED_SERVICE_ACCOUNT` set and TokenReview faked, a valid agent token is served, and no token, expired, wrong audience, wrong identity or API down all give `401` with the same body.

### Tests for User Story 3 ⚠️ write first, see them fail

- [X] T023 [P] [US3] Add a `fake_token_review` fixture in `tests/conftest.py`: an `httpx.MockTransport` handler for `POST /apis/authentication.k8s.io/v1/tokenreviews` with a programmable table `token → response`. It returns TokenReview JSON (`status.authenticated`, `status.audiences`, `status.user.username`, `status.user.extra`) or raises `httpx.ConnectError` / returns `500` to simulate an outage, and it counts calls. Also add `tmp_sa_files`, writing a fake `token` and `ca.crt` under `tmp_path`.
- [X] T024 [P] [US3] Create `tests/unit/test_token_verifier.py` for `K8sTokenReviewVerifier.verify_token`:
  - accepts only when `authenticated == true` ∧ `token_audience ∈ status.audiences` ∧ `username == allowed_service_account` (data-model.md §2);
  - returns `None` for each failing condition, for a 401/403/500 answer, for a timeout and for a connection error (fail closed);
  - the request body is `{"apiVersion":"authentication.k8s.io/v1","kind":"TokenReview","spec":{"token":…,"audiences":[token_audience]}}`, with `Authorization: Bearer <contents of k8s_token_path>` re-read on each call;
  - the cache: a second call within 30 s makes no request, after 30 s (fake monotonic clock) it calls again, failures are never cached, the key is `sha256(token)`, there are at most 128 entries with the oldest evicted;
  - the resulting `AccessToken` has `client_id == subject == username`, `scopes == []`, `resource == token_audience`, and `claims` holds `pod_name`/`pod_uid` from `status.user.extra`.
- [X] T025 [P] [US3] Create `tests/integration/test_auth.py` against `build_app(settings, verifier=…)` with the fake TokenReview:
  - valid agent token → `initialize` + `hello` are served;
  - no `Authorization`, a malformed header, an unauthenticated token, a wrong audience, a different service account, and a Kubernetes API outage → each gets `401` with the **identical** JSON body and a `WWW-Authenticate: Bearer` header (FR-023);
  - no tool runs in any of those cases (patch `hello` to record calls);
  - `caplog` contains `refused status=401` with a reason category and the client address, and **never** the token string (FR-023);
  - `/healthz` → `200` without a token (FR-024).
- [X] T026 [P] [US3] Create `tests/contract/test_http_endpoints.py` (auth on, valid token):
  - `GET /` and `GET /.well-known/oauth-protected-resource` → `404` (FR-018);
  - `Host: evil.example` → `421`;
  - `Origin: http://evil.example` → `403` (FR-022);
  - no `Origin` → accepted;
  - a body of `1048577` bytes → `413` (FR-027);
  - with `max_sessions=2`, a third `initialize` → `503` (FR-027);
  - `POST /healthz` → `405`.
- [X] T027 [P] [US3] Create `tests/unit/test_settings_auth.py`:
  - auth on without `allowed_service_account` → `ValidationError` naming `allowed_service_account`;
  - `allowed_service_account="eptu-agent"` (wrong format) → error;
  - `auth_disabled=True` with `host="0.0.0.0"` → error; with `127.0.0.1`, `localhost` or `::1` → ok;
  - `k8s_api_url="http://…"` → error (https only);
  - auth on with a missing token or CA file → error naming `k8s_token_path` / `k8s_ca_path`.

### Implementation for User Story 3

- [X] T028 [US3] Create `src/entrepataseturnos_mcp/auth.py`:
  - `VerificationCache`: TTL 30 s, monotonic clock injectable, max 128 entries, keys `hashlib.sha256(token.encode()).hexdigest()`, stores the identity **without** the raw token.
  - `K8sTokenReviewVerifier(settings, http_client: httpx.AsyncClient | None = None, clock=time.monotonic)`, implementing `async def verify_token(self, token: str) -> AccessToken | None` per research R2/R3 and data-model.md §2–§4:
    - the default client is `httpx.AsyncClient(base_url=settings.k8s_api_url, verify=ssl.create_default_context(cafile=settings.k8s_ca_path), timeout=settings.k8s_timeout_seconds)`;
    - it reads its own token file on each review;
    - any exception or non-2xx answer → log at `ERROR` `token review unavailable: <exception class>` and return `None`;
    - a rejection → log at `INFO` `token rejected reason=not_authenticated|wrong_audience|wrong_identity`;
    - the token never appears in a log line.
  - It has an `aclose()` for shutdown.
- [X] T029 [US3] Add the refusal-logging ASGI middleware to `src/entrepataseturnos_mcp/log_config.py`: a pure ASGI wrapper (outermost) that watches `http.response.start` and logs `refused status=<code> reason=<auth|host|origin|too_large|too_many_sessions|not_found> client=<ip> path=<path>` for statuses 401, 403, 404 (on `/mcp`), 413, 421 and 503. No headers or bodies (research R7).
- [X] T030 [US3] Add the cross-field validation to `src/entrepataseturnos_mcp/settings.py` with a `@model_validator(mode="after")`:
  - when `auth_disabled` is false: `allowed_service_account` is required and must match `^system:serviceaccount:[a-z0-9]([-a-z0-9]*[a-z0-9])?:[a-z0-9]([-a-z0-9]*[a-z0-9])?$`, `token_audience` must not be empty, and `k8s_token_path` and `k8s_ca_path` must exist;
  - `auth_disabled` true is allowed only if `host in {"127.0.0.1","localhost","::1"}`;
  - `k8s_api_url` scheme must be `https`.
- [X] T031 [US3] Wire everything into `src/entrepataseturnos_mcp/app.py`: `build_app(settings, verifier: TokenVerifier | None = None)`.
  - Unless `settings.auth_disabled`, pass `token_verifier=verifier or K8sTokenReviewVerifier(settings)` and `auth=AuthSettings(issuer_url=str(settings.k8s_api_url), resource_server_url=None)` to `MCPServer` (research R4).
  - Always pass `transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=settings.allowed_hosts, allowed_origins=settings.allowed_origins)` (research R5).
  - Wrap the returned Starlette app with the refusal-logging middleware.
  - Close the verifier's HTTP client on shutdown (wrap the app lifespan).
- [X] T032 [US3] Update `src/entrepataseturnos_mcp/cli.py`: when `auth_disabled`, log `WARNING auth disabled: local development only`. The startup line reads `auth=on audience=<aud> allowed=<service account>`.
- [X] T033 [US3] Update `tests/conftest.py` so the existing US1 tests either run with `auth_disabled=True, host="127.0.0.1"` or send a valid fake token. Then run the whole suite: `uv run pytest`.
- [X] T034 [US3] Re-run `scripts/container-smoke-test.sh` with the default `EXPECT_MCP_STATUS=401`. The script must mount fake SA files and set `MCP_ALLOWED_SERVICE_ACCOUNT` as in quickstart §4. Check that the logs show `token review unavailable` / `refused status=401` and no token.

**Checkpoint**: US1–US3 are done. That's the P1 MVP: secure, containerized and connectable by the agent.

---

## Phase 6: User Story 4 — Monitor server health (Priority: P2)

**Goal**: the platform can tell when the server is alive or dead.

**Independent Test**: a running container reports `healthy` within 30 s; `/healthz` answers in < 1 s without a token.

### Tests for User Story 4 ⚠️

- [X] T035 [P] [US4] Add to `tests/contract/test_http_endpoints.py`: `GET /healthz` → `200`, `text/plain`, body `ok`, no token needed, response time < 1 s; it doesn't call TokenReview (the fake's call count stays 0) and doesn't touch `api_base_url` (FR-012, SC-005)

### Implementation for User Story 4

- [X] T036 [US4] Extend `scripts/container-smoke-test.sh`: poll `docker inspect -f '{{.State.Health.Status}}'` until it reads `healthy` (fail after 40 s). Then prove the check can fail: `docker exec <c> python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:1/healthz', timeout=3)"` must exit non-zero, which shows a dead listener turns the container unhealthy
- [X] T037 [US4] Check the `HEALTHCHECK` in `Dockerfile` against contracts/configuration.md (interval 30 s, timeout 5 s, retries 3, start period 10 s, uses `MCP_PORT`), and fix it if it differs

**Checkpoint**: US4 is done. Docker shows `healthy`, and Kubernetes probes can use `/healthz`.

---

## Phase 7: User Story 5 — Configure the server per environment (Priority: P2)

**Goal**: the same image runs everywhere. Defaults are documented, and bad settings fail fast with a clear message and no values printed.

**Independent Test**: run the image twice with different `MCP_PORT`/`MCP_LOG_LEVEL` and both follow them; a missing required setting gives exit 2 with the setting's name.

### Tests for User Story 5 ⚠️

- [X] T038 [P] [US5] Create `tests/integration/test_startup.py`. It runs `cli.main()` in a subprocess (`uv run python -m entrepataseturnos_mcp`) with a controlled env and `cwd=tmp_path` so no `.env` is picked up:
  - missing `MCP_ALLOWED_SERVICE_ACCOUNT` → exit code 2 within 5 s, stderr/stdout contains `invalid setting MCP_ALLOWED_SERVICE_ACCOUNT` (SC-004);
  - `MCP_PORT=abc` → exit 2 naming `MCP_PORT`, and the output does **not** contain `abc`;
  - `MCP_AUTH_DISABLED=true MCP_HOST=0.0.0.0` → exit 2;
  - `MCP_AUTH_DISABLED=true MCP_HOST=127.0.0.1 MCP_PORT=<free port>` → `/healthz` answers, and the log has `auth disabled: local development only`; then SIGTERM → exit 0 within 8 s (FR-014);
  - port already taken → exit 1 with a clear message.
- [X] T039 [P] [US5] Create `tests/unit/test_settings.py`:
  - the defaults match data-model.md §1 exactly (`host "0.0.0.0"`, `port 8000`, `log_level "INFO"`, `api_base_url "http://eptu-api"`, `api_timeout_seconds 10`, `token_audience "entrepataseturnos-mcp"`, `k8s_api_url "https://kubernetes.default.svc"`, `k8s_timeout_seconds 3`, `allowed_hosts ["localhost:*","127.0.0.1:*"]`, `allowed_origins []`, `max_request_bytes 1048576`, `max_sessions 50`);
  - the range checks hold: `port` "1–65535", `api_timeout_seconds` "> 0, ≤ 60", `k8s_timeout_seconds` "> 0, ≤ 10", `max_request_bytes` "1 KiB – 4 MiB", `max_sessions` "1–1000", `allowed_hosts` "not empty", and `allowed_origins` "each a scheme://host[:port]";
  - list settings parse from JSON env values.

### Implementation for User Story 5

- [X] T040 [US5] Add the range and format validators missing from T008 to `src/entrepataseturnos_mcp/settings.py`, so that T039 passes
- [X] T041 [US5] In `src/entrepataseturnos_mcp/cli.py`, wrap `Settings()` in `try/except ValidationError`. For each error, print `invalid setting MCP_<LOC upper>: <msg>` to stderr (never `input`, never `ctx` values) and exit `2`. Catch `OSError` with `errno.EADDRINUSE` from uvicorn startup → log `port <n> already in use` and exit `1`. Make sure SIGTERM leads to exit `0`.

**Checkpoint**: all five stories are done.

---

## Phase 8: Polish & Cross-Cutting Concerns

- [X] T042 [P] Rewrite `README.md`:
  - uv workflow (`uv sync`, `uv run entrepataseturnos-mcp`, `uv run pytest`);
  - `.env.example` → `.env`;
  - local-dev mode (`MCP_AUTH_DISABLED=true`, loopback only);
  - the security model in short (agent token → TokenReview; what deployEntrePatasETurnos must provide, D-001…D-006, with a link to `specs/001-mcp-http-docker-server/contracts/configuration.md`);
  - Docker build/run;
  - an updated roadmap.

  Remove the `requirements.txt` / `server.py` / "docker build fails" notes.
- [X] T043 [P] Run `uv run ruff check . && uv run ruff format --check . && uv run mypy` and fix everything in `src/` and `tests/`
- [X] T044 Measure branch coverage of `src/entrepataseturnos_mcp/auth.py` with `uv run --with pytest-cov pytest --cov=entrepataseturnos_mcp.auth --cov-branch`. Target: 100%. Add the missing cases to `tests/unit/test_token_verifier.py`.
- [X] T045 Load check for SC-003: add `tests/integration/test_concurrency.py`, which opens 20 sessions concurrently in-process (auth on, fake TokenReview) and checks that every `hello` finishes in < 2 s
- [X] T046 Run quickstart.md §1–§4 end to end on a clean clone (`git clone` to a temp dir) and time "clean checkout → container accepting MCP" (SC-001, target < 5 min). Fix any step that doesn't match.
- [X] T047 Check that `git ls-files` no longer lists `.env`, and grep the repo for `GOOGLE|REDIS|ENCRYPTION_KEY` (only the spec/research history may mention them)

---

## Dependencies & Execution Order

### Phase dependencies

```text
Phase 1 Setup ──► Phase 2 Foundational ──┬─► US1 (P1) ──┐
                                         ├─► US2 (P1) ──┼─► US3 (P1) ─┬─► US4 (P2) ─┐
                                         │              │             └─► US5 (P2) ─┼─► Phase 8 Polish
                                         └──────────────┘                           │
```

- **US1** and **US2** depend only on Foundational, so they can run in parallel.
- **US3** depends on Foundational. Its T033 updates the US1 tests, and T034 reuses the US2 smoke script, so do US3 after US1 and US2.
- **US4** depends on US2 (the smoke script and Dockerfile) and adds tests to the file US3 creates (T026).
- **US5** depends on US3 (the auth settings rules exist), and can run in parallel with US4.
- **Polish** comes after every story you plan to ship.

### Within each story

Tests first (they must fail) → implementation → the story's checkpoint run.

### Parallel opportunities

- Setup: T004, T005, T006 together after T001–T003.
- Foundational: T009 and T010 together after T008.
- US1: T015 ∥ T016.
- US3: T023, T024, T025, T026, T027 all in parallel (five different files), then T028 → T029 → T030 → T031 in order (T031 needs all of them).
- US4 ∥ US5 once US3 is done; T038 ∥ T039.
- Polish: T042 ∥ T043.

### Parallel example: User Story 3

```text
Task: "T024 [US3] unit tests for K8sTokenReviewVerifier in tests/unit/test_token_verifier.py"
Task: "T025 [US3] auth integration tests in tests/integration/test_auth.py"
Task: "T026 [US3] HTTP endpoint contract tests in tests/contract/test_http_endpoints.py"
Task: "T027 [US3] auth settings tests in tests/unit/test_settings_auth.py"
```

---

## Implementation Strategy

### MVP

1. Phase 1 + Phase 2.
2. **US1**: a working MCP server you can study with the Inspector (local, no auth). This is the first demo point.
3. **US2 + US3**: the deployable MVP. Don't deploy to the cluster before US3: before it, the server is open to anyone who can reach it.

### Incremental delivery

US1 (local demo) → US2 (container) → US3 (secured, **first cluster deploy**) → US4 (health in the image) → US5 (fail-fast configuration) → Polish.

### Notes

- Commit after each task or logical group, with checkpoints at the end of each phase.
- Never log, print or cache a raw token (FR-023). Every refusal test checks this.
- Cluster manifests (Service, NetworkPolicy, RBAC, projected token, securityContext) are **not** tasks here. They belong to deployEntrePatasETurnos (spec Dependencies D-001…D-006, contracts/configuration.md).
