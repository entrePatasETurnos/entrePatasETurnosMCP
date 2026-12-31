# Contract: Passing the Person's API Credential (agent → MCP → API)

**Feature**: 004-api-tools | FR-003, FR-004, FR-015 | Design: [research.md R1](../research.md)

## Two identities, two channels

| Who | Proven by | Channel | Checked by |
|---|---|---|---|
| The **client** (the agent) | Kubernetes service-account token | HTTP `Authorization: Bearer` on `/mcp` | this server (TokenReview, spec 001) |
| The **person** the agent serves | the person's entrePatasETurnos API access token (JWT) | `params._meta["br.com.entrepataseturnos/api-token"]` on each `tools/call` | the API, on every forwarded call |

## Agent side (request)

```json
{
  "jsonrpc": "2.0", "id": 7, "method": "tools/call",
  "params": {
    "name": "stays_free_dates",
    "arguments": { "from": "2026-12-20", "to": "2027-01-10", "pets": 1, "nights": 2 },
    "_meta": { "br.com.entrepataseturnos/api-token": "<the person's access token>" }
  }
}
```

With the Python SDK: `await client.call_tool("stays_free_dates", args, meta={"br.com.entrepataseturnos/api-token": token})`.

The agent's responsibilities:
- get the token from the person's signed-in app session;
- refresh it before it expires (this server never refreshes it);
- send each person's own token with that person's calls only;
- never put the token in `arguments` or in model-visible text.

## Server side

1. Read the value from the request `_meta`. If it is absent, not a string, empty, longer than 8192 characters, or holds whitespace or control characters:
   - tools that need a credential fail with `missing_credential`, and the API is not called;
   - `info_get`, `services_list` and `hello` go ahead without it.
2. Forward the value as `Authorization: Bearer <value>` on exactly one API request.
3. Keep it nowhere: not in logs, not in a cache, not in the session, not in error messages. Error results never echo it.

## API side

The API verifies the JWT (signature, issuer `https://entrepataseturnos.com.br`, expiry) and applies its role rules. Its answers map to tool results:

| API answer | Tool result `category` |
|---|---|
| 401 | `not_authenticated`. The agent should get the person to sign in again or refresh the token. |
| 403 | `not_allowed` |
| other | see [mcp-tools.md](mcp-tools.md) and research R4 |

## Error result example

```json
{"category":"conflict","status":409,"error":"capacity_exceeded","message":"Não há vagas para 2 pets entre 20/12 10:00 e 20/12 10:30.","interval":{"from":"…","to":"…"}}
```

Example values only: the `error` code and `message` are the API's own, passed through.
