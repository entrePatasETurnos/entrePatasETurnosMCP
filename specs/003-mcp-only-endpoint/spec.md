# Feature Specification: MCP-Only Endpoint Surface

**Feature Branch**: `003-mcp-only-endpoint`

**Created**: 2026-12-07

**Status**: Draft

**Input**: User description: "Remove all the endpont /api/chat this project cannot expose any endpoint besides /mcp"

## Context

When this spec was written (2026-12-07), no `/api/chat` address existed in the project. It was not in the source, the tests, the docs, the container files, any branch, or the git history. The server answers on the MCP address (`/mcp`) and a health address (`/healthz`), and refuses everything else with "not found" (spec 001, FR-018).

So this feature does two things. It confirms that `/api/chat`, or any other chat-style address, is gone and cannot come back without anyone noticing. It also turns "only `/mcp`" into a rule that is enforced and tested, not a convention. The health address `/healthz` stays as the one operations-only exception (see Clarifications).

## Clarifications

### Session 2026-12-07

- Q: Does "no endpoint besides /mcp" also remove `/healthz`? → A: No. Keep `/healthz` as the only exception. It needs no credential, is used only for health checks and answers just "ok". The allowed set is exactly `/mcp` and `/healthz`.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Nothing but MCP is reachable (Priority: P1)

An operator or security reviewer probes the running server. The MCP address is the only one that does anything. `/api/chat`, `/api`, `/chat`, `/`, documentation pages and discovery or metadata pages all answer "not found", whatever the method or credential.

**Why this priority**: This is the whole point of the request. Every extra address is attack surface and a way around the MCP authentication and tool-call logging.

**Independent Test**: Start the server and send requests to `/api/chat` and a list of other paths with each common method. Every one answers "not found". `/mcp` still works for an authorized client.

**Acceptance Scenarios**:

1. **Given** the server is running, **When** a client sends any method to `/api/chat`, **Then** it answers "not found" and no tool or business logic runs.
2. **Given** the server is running, **When** a client sends a request to any path other than the allowed ones, with or without a valid credential, **Then** it answers "not found".
3. **Given** the server is running, **When** an authorized MCP client connects to `/mcp`, lists tools and calls one, **Then** it behaves exactly as it did before this change.
4. **Given** an unknown path was requested, **When** the operator reads the logs, **Then** a refusal line shows the status and path, with no credentials or bodies.

---

### User Story 2 - A new endpoint cannot slip in unnoticed (Priority: P2)

A developer adds an HTTP address next to `/mcp`, for example a chat or REST route. The project's automated checks fail before the change can merge, and the failure names the unexpected address.

**Why this priority**: Removing an endpoint once is not enough. The rule has to stay true as the project grows.

**Independent Test**: On a scratch branch, add a dummy route and run the test suite or CI. It fails and names the route. Remove it and the suite passes.

**Acceptance Scenarios**:

1. **Given** the published address list is exactly the allowed set, **When** the automated checks run, **Then** they pass.
2. **Given** a change adds any address outside the allowed set, **When** the automated checks run, **Then** they fail and name the unexpected address.

---

### User Story 3 - Docs and contracts say the same thing (Priority: P3)

A reader of the README, the HTTP contract or the container description learns that `/mcp` is the only service address. They also learn why `/healthz` is the one exception. Nothing mentions a chat or REST API.

**Why this priority**: Wrong docs lead people to build clients against addresses that do not exist, or to add one "because the docs say so".

**Independent Test**: Search the repository docs and contracts for addresses. Only `/mcp` and `/healthz` appear, plus `/api/chat` in this spec's history notes.

**Acceptance Scenarios**:

1. **Given** the updated docs, **When** a reader looks up the addresses the server exposes, **Then** they find exactly the allowed set, the same in every document.

---

### Edge Cases

- Path variants such as `/mcp/`, `/MCP`, `/mcp/extra`, `/api/chat/`, URL-encoded forms and `..` segments must not reach any handler other than the real MCP address. They answer "not found", or whatever the MCP transport already answers for its own address.
- `OPTIONS` and `HEAD` on any non-allowed path answer "not found", not a preflight or method listing.
- A request to an unknown path with a valid credential still answers "not found". The credential grants nothing outside `/mcp`.
- Answers to unknown paths must not reveal the framework, the version or the list of valid addresses.
- Container and orchestrator health checks keep working through `/healthz` (see FR-004).

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The server MUST NOT expose `/api/chat`, or any chat, REST or other application address. A request to one MUST answer "not found" and run no tool or business logic.
- **FR-002**: The MCP address `/mcp` MUST be the only address that serves application traffic. Its behavior (protocol, authentication, Host/Origin checks, size and session limits, tool-call logging) MUST NOT change.
- **FR-003**: Every path outside the allowed set MUST answer "not found", whatever the method, headers or credential. The answer MUST NOT list the valid addresses or identify the server software.
- **FR-004**: The health address `/healthz` MUST remain as the single, operations-only exception to "only `/mcp`". It MUST accept only `GET`, MUST need no credential, MUST answer only "alive" (`ok`), MUST run no tool or business logic, and MUST NOT depend on any external service (spec 001, FR-012/FR-024). Its only purpose is container and orchestrator health checks.
- **FR-005**: The project MUST include an automated check that lists every address the server exposes and fails, naming the extra address, if the list differs from the allowed set. This check MUST run in the existing CI pipeline (spec 002).
- **FR-006**: Requests refused as "not found" MUST keep being logged as refusals (status, reason category, path, client address) without credentials, headers or bodies (spec 001, FR-023).
- **FR-007**: The README, the HTTP endpoint contract, the container description and the earlier specs' requirements that define the address set MUST name the same allowed set. Spec 001's FR-018 MUST point to this spec, which now owns the address set.

### Key Entities

- **Allowed address set**: the complete list of paths the server answers on. `/mcp` and `/healthz`, nothing else. It is defined once and shared by the server, the automated check and the docs.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of requests to `/api/chat` and to a probe list of at least 25 other common paths (API, chat, docs, admin, metadata, discovery, path variants), with every common method, answer "not found".
- **SC-002**: An authorized MCP client can connect, list tools and call one with the same result as before the change. No existing MCP-related test regresses.
- **SC-003**: Adding any extra address makes the automated checks fail in 100% of attempts, and the failure message names the address.
- **SC-004**: A search of the docs and contracts finds zero mentions of an address outside the allowed set, apart from this spec's history notes.
- **SC-005**: After deployment, platform health monitoring still reports the service healthy within its usual detection time. Removing addresses causes no restarts or false "unhealthy" states.

## Assumptions

- `/api/chat` is not in the code today. The request is read as "make sure it is, and stays, absent, and lock the server down to `/mcp`", not as removing existing chat code.
- "Endpoint" means an HTTP path served by this project's process. Ports or addresses owned by the platform (the orchestrator, sidecars) are out of scope.
- The MCP protocol's own use of `/mcp` (POST, GET for streaming, DELETE to end a session) counts as one endpoint.
- No OAuth or discovery metadata addresses are published today, and none will be (spec 001, research R4).
- The CI pipeline from spec 002 is where the automated check from FR-005 runs.
- This branch starts from `002-ci-github-actions`, so it builds on the CI pipeline.
