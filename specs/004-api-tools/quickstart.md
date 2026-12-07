# Quickstart: Validate Patu's API Tools

**Feature**: 004-api-tools. These are runnable checks that prove the feature works. See [contracts/](contracts/) for the exact behaviour.

## 1. Automated checks (no API, no cluster)

```shell
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run mypy
```

Expected: all pass. In particular:

| Test | Proves |
|---|---|
| `tests/unit/test_tool_inventory.py` | 43 API tools plus `hello`, matching [contracts/mcp-tools.md](contracts/mcp-tools.md). No excluded route. Markers and descriptions are present (FR-010, FR-013, FR-014, FR-018, SC-001, SC-005). |
| `tests/unit/test_api_client.py` | The credential is forwarded as `Bearer`. A missing credential means no API call. Every API status maps to its category, with no retry (FR-003, FR-004, FR-006, FR-007). |
| `tests/contract/test_tools_requests.py` | Each tool sends the right method, path, query and body to a mocked API (FR-001). |
| `tests/contract/test_mcp_protocol.py` | `initialize` returns Patu's name, title, description and instructions (FR-012). |
| `tests/unit/test_tool_logging.py` | `outcome=ok\|refused\|unavailable\|error`, with no token or body in the logs (FR-015, FR-017, SC-007). |
| `tests/unit/test_route_inventory.py` (existing) | HTTP paths are still only `/mcp` and `/healthz` (FR-016). |

## 2. Inspect the server by hand (no API needed)

```shell
cp .env.example .env            # MCP_AUTH_DISABLED=true, MCP_HOST=127.0.0.1
uv run entrepataseturnos-mcp
npx @modelcontextprotocol/inspector   # connect to http://127.0.0.1:8000/mcp (Streamable HTTP)
```

Expected:
- the server shows as "Patu, entre Patas e Turnos", with the pt-BR description and instructions;
- **Tools** lists 44 tools, each with a description and read-only or destructive hints;
- `info_get` without the API running fails with `category: unavailable` within about 10 s (SC-006);
- `pets_list` without `_meta` fails with `category: missing_credential`.

## 3. End to end against a local API (optional, manual)

1. Start the API: in `../entrePatasETurnosAPI`, run `./db.sh` and then `./run.sh` (dev profile on `:8080`).
2. Get an access token for a test owner: sign in on the dev Google token page and exchange it at `POST /v1/auth/sessions/google`, as described in the API's `specs/023-dev-google-token-page/quickstart.md`. Do the same for a test administrator.
3. Set `MCP_API_BASE_URL=http://localhost:8080` in `.env` and start this server.
4. Call the tools through an MCP client that sends `meta={"br.com.entrepataseturnos/api-token": "<token>"}`. The MCP Inspector can set request `_meta` under its tool-call options. In Python:

   ```python
   async with Client("http://127.0.0.1:8000/mcp") as c:
       r = await c.call_tool("pets_list_all", {}, meta={"br.com.entrepataseturnos/api-token": OWNER_TOKEN})
   ```

5. Walk through the P1 scenario: `pets_register`, `pets_photo_add` (a small JPEG), `stays_free_dates`, `stays_check_in_times`, `stays_check_out_times`, `stays_create`, `stays_list_mine`, `baths_availability`, `baths_create`, `stays_cancel`. Then check the same records in the app or through the API directly (SC-003).
6. Walk through the P2 scenario with the administrator token: `events_day`, `stays_list_all`, `stays_approve`, `baths_deny`, `stays_complete`, `roles_change` and `roles_change_get`. Then repeat one admin tool with the owner token: expect `category: not_allowed` (SC-004).
7. Check the server log: one line per call, no tokens, no bodies (SC-007).
