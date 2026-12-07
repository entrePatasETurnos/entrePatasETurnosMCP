# Contract: MCP Server Identity and Tools

## Server identity (`initialize` result)

> Superseded by spec 004: see `specs/004-api-tools/contracts/mcp-server-identity.md` (the server is now Patu).

| Field | Value |
|---|---|
| `serverInfo.name` | `entrepataseturnos` |
| `serverInfo.version` | package version from `pyproject.toml` (e.g. `0.1.0`) |
| `instructions` | `Tools for the entrePatasETurnos pet services.` |
| `capabilities.tools` | present |

## Tool: `hello`

Verifies a deployment end to end (FR-003).

**Description** (what the AI reads): `Greet someone. Connectivity check only: proves the server answers.`

**Input schema**:

```json
{
  "type": "object",
  "properties": {
    "name": { "type": "string", "minLength": 1, "maxLength": 100, "description": "Who to greet." }
  },
  "required": ["name"]
}
```

**Output**: text content.

| Input | Result |
|---|---|
| `{"name": "Ana"}` | `isError: false`, text `Olá, Ana! O servidor MCP está funcionando.` |
| `{}` or `{"name": ""}` or a name longer than 100 characters | `isError: true`, a readable validation message; the session stays usable (FR-005) |

## Rules for every future tool (FR-004, FR-005)

- It has a description and a typed input schema with per-field descriptions.
- Upstream failures (entrePatasETurnos API errors, timeouts after `MCP_API_TIMEOUT_SECONDS`) come back as `isError: true` with a readable message. They are never raised as transport errors and never crash the session.
- Every call is logged once: `tool=<name> outcome=ok|error duration_ms=<n> client=<client_id>`. Arguments are not logged. Spec 004 FR-017: API tools log `outcome=ok|refused|unavailable|error`.
