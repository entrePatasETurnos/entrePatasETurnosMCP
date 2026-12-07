# entrePatasETurnos MCP

An [MCP](https://modelcontextprotocol.io) server for the entrePatasETurnos pet services, built with the official
MCP Python SDK (`mcp` 2.x). It speaks the **Streamable HTTP** transport at `/mcp`, runs in a hardened container,
and accepts calls **only from the project's agent**.

Design and decisions: [`specs/001-mcp-http-docker-server/`](specs/001-mcp-http-docker-server/)
(spec, plan, research, contracts).

## Project layout

| Path | Purpose |
|---|---|
| `src/entrepataseturnos_mcp/app.py` | Builds the MCP server and its HTTP app: `/mcp` and `/healthz`, nothing else |
| `src/entrepataseturnos_mcp/auth.py` | Checks the agent's Kubernetes token (TokenReview), with a cache and fail-closed behavior |
| `src/entrepataseturnos_mcp/settings.py` | `MCP_*` settings, checked when the server starts |
| `src/entrepataseturnos_mcp/cli.py` | Entrypoint `entrepataseturnos-mcp`: exit codes, graceful stop |
| `src/entrepataseturnos_mcp/log_config.py` | Logs to stdout; one line per refused request (never tokens) |
| `src/entrepataseturnos_mcp/tools/` | The MCP tools (`hello` for now) and per-call logging |
| `tests/` | Contract, integration and unit tests (no network, no cluster needed) |
| `scripts/container-smoke-test.sh` | Builds the image and checks it running hardened |
| `pyproject.toml`, `uv.lock` | Dependencies, pinned and locked |
| `.env.example` | Template for your local `.env` (never commit `.env`) |

## Requirements

- [uv](https://docs.astral.sh/uv/) (it installs Python 3.13 for you)
- Docker (for the image)
- Node.js (only for the MCP Inspector)

## 1. Set up

```sh
uv sync                    # creates .venv from uv.lock, dev tools included
cp .env.example .env       # local settings: 127.0.0.1, auth disabled for development
```

## 2. Run locally

```sh
uv run entrepataseturnos-mcp
```

The server listens on **http://127.0.0.1:8000/mcp**. With the `.env.example` settings it logs
`WARNING auth disabled: local development only`. This mode is allowed **only** on a loopback address: the
server refuses to start with `MCP_AUTH_DISABLED=true` on any other host.

Check it is alive: `curl http://127.0.0.1:8000/healthz` → `ok`.

### Connect a client

- **MCP Inspector**: `npx @modelcontextprotocol/inspector` → Transport *Streamable HTTP*, URL
  `http://127.0.0.1:8000/mcp` → **Connect** → **Tools → hello**.
- **Claude Code**: `claude mcp add --transport http entrepataseturnos http://127.0.0.1:8000/mcp`, then `/mcp` in
  a new session.

## 3. Test

```sh
uv run pytest                         # all tests
uv run ruff check . && uv run mypy    # lint and strict type check
scripts/container-smoke-test.sh       # build the image and check it hardened (needs Docker)
SKIP_BUILD=1 IMAGE=<tag> scripts/container-smoke-test.sh   # check an already-built image (what CI does)
```

## 4. Container

```sh
docker build -t entrepataseturnos/mcp:dev .
```

The image runs as UID **10001**, works on a **read-only** root filesystem, needs no Linux capabilities and has
**no secrets** inside. It has a `HEALTHCHECK` on `/healthz` and stops cleanly on `SIGTERM` (exit 0, under 8 s).

In the container auth is **on**: the server needs `MCP_ALLOWED_SERVICE_ACCOUNT` plus the service-account token
and CA files that Kubernetes mounts, and exits with code **2** naming any missing or invalid setting.

## Security model

The only consumer is the project's agent, running in the same Kubernetes namespace.

1. The agent's pod gets a **projected service-account token**: short-lived (1 hour or less), rotated by Kubernetes,
   valid only for audience `entrepataseturnos-mcp`. It sends the token as `Authorization: Bearer <token>`.
2. The server checks every token with the Kubernetes **TokenReview** API. It accepts the request only if the token
   is valid, carries this server's audience and belongs to exactly `MCP_ALLOWED_SERVICE_ACCOUNT`. Everything else
   gets the same `401`. If the check cannot run, the request is refused (**fail closed**).
3. A successful check is cached for 30 s (keyed by a hash of the token, never the token itself). Concurrent first
   requests share one check.
4. Also enforced by the server: `Host`/`Origin` allow-lists (DNS-rebinding protection), a 1 MiB request limit,
   at most 50 sessions, and only two paths. `/mcp` is the only application address; `/healthz` is the one
   exception, GET-only and unauthenticated, for health checks. Every other path (`/api/chat`, `/mcp/` and other
   trailing-slash variants included) answers `404`, and CI fails if a new route appears
   ([address contract](specs/003-mcp-only-endpoint/contracts/http-endpoints.md)). Refusals are logged without
   credentials.

There are no shared secrets between the agent and the server.

### What deployEntrePatasETurnos must provide

This repository is only the server. The cluster side lives in deployEntrePatasETurnos. The full contract is in
[`contracts/configuration.md`](specs/001-mcp-http-docker-server/contracts/configuration.md).

| # | Needed |
|---|---|
| D-001 | A `ClusterIP` Service only: no Ingress, NodePort or LoadBalancer |
| D-002 | A default-deny NetworkPolicy, plus ingress from the agent's pods to TCP 8000 |
| D-003 | A projected token on the agent's pod (`audience: entrepataseturnos-mcp`, `expirationSeconds` ≤ 3600), sent on each call |
| D-004 | A ServiceAccount for the server bound to `system:auth-delegator`, and nothing else |
| D-005 | Pod `securityContext`: UID 10001, non-root, no privilege escalation, read-only root filesystem, drop ALL capabilities, `RuntimeDefault` seccomp |
| D-006 | Env: `MCP_ALLOWED_SERVICE_ACCOUNT`, `MCP_TOKEN_AUDIENCE`, `MCP_ALLOWED_HOSTS` (the Service DNS names), `MCP_API_BASE_URL` |

## Settings

All of them are `MCP_*` environment variables. Locally they can also go in `.env`.

| Variable | Default | Meaning |
|---|---|---|
| `MCP_HOST` / `MCP_PORT` | `0.0.0.0` / `8000` | Listening address and port |
| `MCP_LOG_LEVEL` | `INFO` | `DEBUG` … `CRITICAL` |
| `MCP_API_BASE_URL` | `http://eptu-api` | The entrePatasETurnos API (used by future tools) |
| `MCP_API_TIMEOUT_SECONDS` | `10` | Timeout for API calls |
| `MCP_AUTH_DISABLED` | `false` | Local development only, loopback hosts only |
| `MCP_ALLOWED_SERVICE_ACCOUNT` | (required when auth is on) | e.g. `system:serviceaccount:eptu:eptu-agent` |
| `MCP_TOKEN_AUDIENCE` | `entrepataseturnos-mcp` | Audience the agent's token must carry |
| `MCP_ALLOWED_HOSTS` | `["localhost:*","127.0.0.1:*"]` | Allowed `Host` headers (JSON list) |
| `MCP_ALLOWED_ORIGINS` | `[]` | Allowed browser `Origin`s (JSON list) |
| `MCP_MAX_REQUEST_BYTES` / `MCP_MAX_SESSIONS` | `1048576` / `50` | Limits |
| `MCP_K8S_API_URL`, `MCP_K8S_TIMEOUT_SECONDS`, `MCP_K8S_TOKEN_PATH`, `MCP_K8S_CA_PATH` | in-cluster defaults | Where and how to run TokenReview |

## Continuous integration

[![CI](https://github.com/entrePatasETurnos/entrePatasETurnosMCP/actions/workflows/ci.yaml/badge.svg)](https://github.com/entrePatasETurnos/entrePatasETurnosMCP/actions/workflows/ci.yaml)

`.github/workflows/ci.yaml`, modelled on entrePatasETurnosAPI's pipeline. Contract:
[`specs/002-ci-github-actions/`](specs/002-ci-github-actions/).

```text
Publication gate ─┬─ Code checks ─┐
                  └─ Tests ───────┴─ Docker image ─ Container check ─┬─ Docker Hub ─ Deployment handoff
                                                                     └──────────────────────────── Summary
```

| Stage | What it does |
|---|---|
| Publication gate | Decides whether the run publishes (only a push or manual run on `main`); then checks that the 6 settings below exist, without printing them |
| Code checks | `ruff check`, `ruff format --check`, `mypy` (strict) |
| Tests | `pytest`; the summary shows counts read from the JUnit report |
| Docker image | Builds the image **once** (linux/amd64) and hands it on as a checksummed tarball |
| Container check | Runs `scripts/container-smoke-test.sh` against **that** image, hardened as in the cluster |
| Docker Hub | Pushes `sha-<commit>` (immutable, never re-pushed) and `latest`, both naming one digest |
| Deployment handoff | Asks deployEntrePatasETurnos to deploy `sha-<commit>` (same five-input contract as the API) |

**Pull requests** run everything up to Container check and never publish or deploy; they need no settings.
**Pushes to `main`** also publish and hand off the deployment.

### Repository configuration to create

GitHub → this repository → **Settings → Secrets and variables → Actions**. Repository level, as in the API and
web repositories.

| Kind | Name | Value | Minimum permission |
|---|---|---|---|
| Variable | `DOCKERHUB_IMAGE` | `entrepataseturnos/entrepataseturnos-mcp` | — |
| Variable | `DEPLOY_REPOSITORY` | `entrePatasETurnos/deployEntrePatasETurnos` | — |
| Variable | `DEPLOY_WORKFLOW` | `cd.yaml` | — |
| Secret | `DOCKERHUB_USERNAME` | Docker Hub account name | — |
| Secret | `DOCKERHUB_TOKEN` | Docker Hub personal access token | **Read & Write** |
| Secret | `DEPLOY_DISPATCH_TOKEN` | Fine-grained GitHub token, access to **only** deployEntrePatasETurnos | **Actions: Read and write** (Metadata: Read is automatic) |

The Docker Hub and dispatch token values can be the same as the API repository's (GitHub does not share
repository secrets, so copy them). When the dispatch token expires, the Deployment handoff box says so; renew it and
update the secret.

### Dependencies outside this repository

- **D-101**: deployEntrePatasETurnos must add an `mcp` component (profile in `cd.yaml`, manifests, image pin). Until
  then the handoff is accepted here (`Deployment: requested`) but that repository's `cd` run fails with
  "not a deployable component".
- **D-102**: the Docker Hub repository `entrepataseturnos/entrepataseturnos-mcp` must exist, or the account must be
  allowed to create it on first push.

## Notes on the SDK

- In `mcp` 2.x, `FastMCP` was renamed to `MCPServer` (`from mcp.server.mcpserver import MCPServer`). Tutorials for
  1.x that use `from mcp.server.fastmcp import FastMCP` no longer apply.
- The SDK's own MCP client runs on `httpx2` (bundled with `mcp` 2.x), not `httpx`.

## Roadmap

- [x] Minimal server with a `hello` tool, tested with the MCP Inspector and Claude Code
- [x] Packaged as a uv project; container image built and hardened
- [x] Only the agent can call the server (Kubernetes TokenReview)
- [x] CI: checks, tests, image, container check, publish, deployment handoff
- [ ] Tools that call the entrePatasETurnos API (`entrepataseturnos/api`) with `httpx`
- [ ] Cluster manifests in deployEntrePatasETurnos (D-001 to D-006)
