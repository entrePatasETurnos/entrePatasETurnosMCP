# Research: MCP-Only Endpoint Surface

**Feature**: [spec.md](spec.md) | **Date**: 2026-12-07

Every finding below was observed against the code on branch `003-mcp-only-endpoint` (built from `002-ci-github-actions`), with the app's own route table and an in-process HTTP client. There were no `NEEDS CLARIFICATION` items left in the Technical Context. The questions are about how the current server behaves.

---

## R1. Does `/api/chat` exist anywhere?

**Decision**: There is nothing to delete. The feature locks the address set down and adds a guard (FR-001, FR-005).

**Evidence**:
- `git grep -i chat` on the working tree, `origin/main`, `origin/blank-branch` and `origin/002-ci-github-actions` finds nothing, apart from `uv.lock` hashes.
- `git log --all -S "api/chat"` finds no commit.
- `GET`, `POST`, `OPTIONS` and `HEAD` on `/api/chat` all answer `404`, with body `Not Found`, and each is logged as `refused status=404 reason=not_found`.

**Alternatives considered**: none. There is no code to remove.

---

## R2. What does the server expose today?

**Decision**: The route table is already the target set: `/mcp` and `/healthz`, nothing else. Keep it.

**Evidence** (`app.router.routes` from `build_app`):

| Mode | Routes | Middleware |
|---|---|---|
| auth off (local dev) | `Route /mcp` (all methods, handled by the MCP transport), `Route /healthz` {GET, HEAD} | RefusalLogging |
| auth on (cluster) | same two | RefusalLogging, Authentication, AuthContext |

The SDK adds no OAuth or `.well-known` routes, because `resource_server_url=None` (spec 001, research R4).

---

## R3. Trailing-slash redirects reveal the valid addresses

**Decision**: Turn off the router's trailing-slash redirects (`redirect_slashes = False`) so `/mcp/` and `/healthz/` answer `404`.

**Rationale**: Starlette's router has `redirect_slashes=True` by default. Today:

| Request | Answer |
|---|---|
| `GET /mcp/`, `POST /mcp/` | `307`, `Location: …/mcp` |
| `GET /healthz/` | `307`, `Location: …/healthz` |

A redirect is not "not found". It tells a scanner which address is real, which breaks FR-003 and the spec's edge case on path variants. A real MCP client is configured with the exact URL `/mcp`. The SDK client and Claude Code send that exact path, so nothing legitimate depends on the redirect. The 307 also escapes the refusal log, because 3xx is not in `_REFUSAL_REASONS`.

**Alternatives considered**:
- *Keep the redirect*: rejected for the reasons above.
- *Add `/mcp/` as a second route to the transport*: rejected. That is one more address, which is exactly what the feature forbids.

---

## R4. `HEAD /healthz` is accepted

**Decision**: Make `/healthz` answer only `GET`. `HEAD` answers `405`, like every other method.

**Rationale**: Starlette's `Route` adds `HEAD` automatically whenever `GET` is listed. So `custom_route("/healthz", methods=["GET"])` really serves `{GET, HEAD}`, but spec FR-004 says only `GET`. None of the callers uses `HEAD`: the Docker `HEALTHCHECK` uses `urllib.request.urlopen` (a GET), Kubernetes `httpGet` probes send GET, and the smoke test uses `curl` (a GET).

**Alternatives considered**:
- *Allow `HEAD` as part of GET semantics* (HTTP says GET-capable resources should support HEAD): rejected so the code matches the spec exactly. `HEAD` gains nothing here.

---

## R5. Paths that reach `/mcp` after decoding or normalization

**Decision**: No change. Document it in the contract.

**Evidence**: `GET /%6dcp` and `GET /foo/../mcp` reach the MCP transport. The client normalizes `..`, and the server sees the decoded path `/mcp`. These are the MCP address itself, so the spec allows them ("or whatever the MCP transport already answers for its own address"). The answer is the transport's own `400`/`405`/`401`, never another handler. `/MCP` and `/mcp/extra` answer `404`, because routing is exact and case-sensitive.

---

## R6. Does a "not found" answer identify the software?

**Decision**: No change needed. Add a test so it stays true.

**Evidence**: The `404` body is the plain text `Not Found`, with `Content-Type: text/plain`. The production launcher sets `server_header=False` in `cli.py`, so uvicorn sends no `Server` header. The `405` answers on `/mcp` and `/healthz` carry an `Allow` header, but only for addresses that are already public, so they reveal nothing new.

---

## R7. How to make the rule enforced, not a convention (FR-005)

**Decision**: Two layers, both run by the existing CI pipeline (spec 002):
1. **Route-inventory test** (unit, `pytest`): build the app in both auth modes, walk the whole route tree, including any `Mount` or `Host`, and compare it to one module-level constant, `ALLOWED_PATHS = ("/mcp", "/healthz")`. Any difference fails and names the extra or missing path. Any route type other than a plain `Route` fails too, because a mount could hide a whole sub-application.
2. **Probe tests** (contract, `pytest`): a list of at least 25 paths, sent with each common method to the in-process app, must all answer `404` (SC-001). It covers `/api/chat`, `/api`, `/chat`, `/v1/chat/completions`, `/docs`, `/openapi.json`, `/admin`, `/metrics`, `/.well-known/*`, `/mcp/`, `/healthz/`, `/MCP`, `/mcp/extra` and others.
3. **Container smoke test** (`scripts/container-smoke-test.sh`, run by the CI `container-check` job): adds checks that `/api/chat` → `404` and `/mcp/` → `404` against the real image and the real uvicorn, and that no `Server` header is sent.

**Rationale**: The inventory test catches a new route the moment it is added, whatever its path. The probe tests show the outside behavior that SC-001 measures. The smoke test proves both against the shipped artifact. All three already run on every pull request, so no new CI job is needed.

**Alternatives considered**:
- *A startup assertion in `build_app` that refuses to start with extra routes*: rejected for now. CI already blocks the merge, and a crash-on-start in production is a worse failure than a red pull request. Easy to add later.
- *A separate CI job just for the inventory*: rejected. It would duplicate the "Tests" job.
