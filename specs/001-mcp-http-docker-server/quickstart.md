# Quickstart: Validate the Containerized MCP Server

These are runnable checks that prove the feature works. Expected behavior is defined in [contracts/](./contracts/); this guide only says how to check it.

## Prerequisites

- `uv` (installs Python 3.13 itself)
- Docker
- Node.js, for the MCP Inspector (optional)
- For §5 only: a Kubernetes cluster with the deployEntrePatasETurnos manifests applied (D-001…D-006)

```sh
uv sync                      # create .venv from uv.lock, including dev tools
cp .env.example .env         # local settings (MCP_HOST=127.0.0.1, MCP_AUTH_DISABLED=true)
```

## 1. Automated tests (no Docker, no cluster)

```sh
uv run ruff check . && uv run mypy src
uv run pytest
```

Expected: all green. The suite covers:
- **US1**: initialize → server name/instructions; `tools/list` has `hello`; `hello("Ana")` → greeting; invalid input → `isError`.
- **US3**: no token / expired / wrong audience / wrong identity / Kubernetes API down → `401` with the same body, nothing reaches a tool; valid → served; cache used within 30 s.
- **FR-018**: `/`, `/.well-known/oauth-protected-resource` → `404`.
- **FR-022**: foreign `Origin` → `403`; foreign `Host` → `421`.
- **FR-027**: body > 1 MiB → `413`; the 51st session → `503`.
- **US5**: missing `MCP_ALLOWED_SERVICE_ACCOUNT` → exit 2, message names it; `MCP_AUTH_DISABLED=true` with `MCP_HOST=0.0.0.0` → exit 2.

## 2. Run locally and connect a client (US1, FR-016)

```sh
uv run entrepataseturnos-mcp        # WARNING "auth disabled: local development only"
```

- **MCP Inspector**: `npx @modelcontextprotocol/inspector` → Transport *Streamable HTTP*, URL `http://127.0.0.1:8000/mcp` → Connect → Tools → `hello` → name `Ana` → `Olá, Ana! O servidor MCP está funcionando.`
- **Claude Code**: `claude mcp add --transport http entrepataseturnos http://127.0.0.1:8000/mcp`
- Health: `curl -i http://127.0.0.1:8000/healthz` → `200 ok`

## 3. Build the image (US2)

```sh
docker build -t entrepataseturnos/mcp:dev .
docker run --rm entrepataseturnos/mcp:dev id     # uid=10001(app) gid=10001(app)
```

Secret check (SC-006). Expect no matches:

```sh
docker history --no-trunc entrepataseturnos/mcp:dev | grep -Ei 'secret|password|token=' || echo "clean"
```

## 4. Container smoke test, hardened like the cluster (US2, US4, FR-025)

Auth stays **on**. Fake token files are mounted so that startup passes, and every `/mcp` call must then be refused:

```sh
mkdir -p /tmp/fake-sa && echo dummy > /tmp/fake-sa/token && echo dummy > /tmp/fake-sa/ca.crt
docker run -d --name mcp-smoke -p 8000:8000 \
  --read-only --cap-drop ALL --security-opt no-new-privileges \
  -v /tmp/fake-sa:/var/run/secrets/kubernetes.io/serviceaccount:ro \
  -e MCP_ALLOWED_SERVICE_ACCOUNT=system:serviceaccount:eptu:eptu-agent \
  -e MCP_ALLOWED_HOSTS='["localhost:*","127.0.0.1:*"]' \
  entrepataseturnos/mcp:dev
```

| Check | Command | Expected |
|---|---|---|
| Health | `curl -s localhost:8000/healthz` | `ok` |
| Docker health | `docker inspect -f '{{.State.Health.Status}}' mcp-smoke` (after ~30 s) | `healthy` |
| No token | `curl -s -o /dev/null -w '%{http_code}' -X POST localhost:8000/mcp` | `401` |
| Bogus token (API unreachable → fail closed) | same, with `-H 'Authorization: Bearer x'` | `401` |
| Unknown path | `curl -s -o /dev/null -w '%{http_code}' localhost:8000/` | `404` |
| Logs | `docker logs mcp-smoke` | `refused status=401 …` lines, **no** token values |
| Graceful stop | `time docker stop mcp-smoke` | exits in < 10 s, code 0 |

Bad settings (US5-AS2):

```sh
docker run --rm entrepataseturnos/mcp:dev; echo "exit=$?"
# → "invalid setting MCP_ALLOWED_SERVICE_ACCOUNT: …", exit=2
docker run --rm -e MCP_AUTH_DISABLED=true entrepataseturnos/mcp:dev; echo "exit=$?"
# → refuses: auth can be disabled only on a loopback host, exit=2
```

## 5. In-cluster check (after deployEntrePatasETurnos is applied)

| Check | Expected |
|---|---|
| From the agent pod, its projected token → `initialize` + `tools/call hello` | served |
| From a debug pod, same namespace | connection blocked (D-002) |
| From a debug pod allowed through the network, its own SA token | `401` |
| Agent keeps calling across 3 token rotations (or 3 pod restarts) | zero failures (SC-009) |
| `kubectl get pod <mcp> -o jsonpath='{.status.containerStatuses[0].ready}'` | `true` |
