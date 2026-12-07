# Quickstart: validate the MCP-only address set

**Feature**: [spec.md](spec.md) | Contract: [contracts/http-endpoints.md](contracts/http-endpoints.md)

## Prerequisites

- `uv` and Python 3.13 (as in the README)
- Docker, only for step 4

## 1. Automated checks (SC-001, SC-002, SC-003)

```sh
uv run pytest
```

Expected: all green. The route-inventory test and the probe tests are part of the suite, and every existing `/mcp` test still passes.

## 2. Manual probe against a local server

```sh
MCP_AUTH_DISABLED=true MCP_HOST=127.0.0.1 uv run entrepataseturnos-mcp &
base=http://127.0.0.1:8000
for p in /api/chat /api /chat / /docs /mcp/ /healthz/ /MCP /mcp/extra /.well-known/oauth-protected-resource; do
  for m in GET POST OPTIONS HEAD; do
    printf '%-8s %-40s %s\n' "$m" "$p" "$(curl -s -o /dev/null -w '%{http_code}' -X "$m" "$base$p")"
  done
done
curl -s -o /dev/null -w 'HEAD /healthz %{http_code}\n' -I "$base/healthz"   # expect 405
curl -s "$base/healthz"; echo                                               # expect ok
curl -sI "$base/api/chat" | grep -i '^server:' || echo "no Server header"   # expect no Server header
kill %1
```

Expected: every line of the loop shows `404`. `HEAD /healthz` shows `405`. `/healthz` returns `ok`. The server log has one `refused status=404 reason=not_found` line per probe.

## 3. Show that the guard catches a new address (SC-003)

On a scratch change, register an extra route in `build_app` (for example `/api/chat`), then run:

```sh
uv run pytest tests/unit/test_route_inventory.py
```

Expected: it fails, and the message names `/api/chat`. Revert the change and it passes again.

## 4. Real container (SC-005)

```sh
scripts/container-smoke-test.sh
```

Expected: every check passes, including the new `/api/chat → 404`, `/mcp/ → 404` and "no Server header" checks, and Docker reports the container `healthy`.

## 5. Docs (SC-004)

```sh
git grep -nE '"/[a-z.][a-z/_.-]*"|`/[a-z.][a-z/_.-]*`' -- README.md Dockerfile specs/001-mcp-http-docker-server/contracts/http-endpoints.md
```

Expected: the only service paths named are `/mcp` and `/healthz`, plus paths quoted as examples of what answers `404`.
