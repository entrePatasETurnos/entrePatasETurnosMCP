# Feature Specification: entrePatasETurnos API as MCP Tools ("Patu" agent toolset)

**Feature Branch**: `004-api-tools`

**Created**: 2026-12-07

**Status**: Draft

**Input**: User description: "Read all endpoints build on entrePatasETurnosAPI and make this MCP server invoke them, generate all this on MCP Server way. Create a good name and description for my agent"

## Context

Today this MCP server offers one demo tool (`hello`) and answers only on `/mcp` and `/healthz` (spec 003). Its only allowed caller is the conversational agent, proven by the agent's cluster identity (spec 001).

The entrePatasETurnos API (sibling project `entrePatasETurnosAPI`, as of commit `458035b`) offers 54 operations across 11 areas: platform info, sign-in sessions, registration and email verification, the caller's profile, pets and pet photos, accommodation bookings (stays), bath appointments, the daily events view, user accounts, role changes, and push-notification devices.

This feature turns those operations into MCP tools, so the agent can do for a person, in conversation, what the mobile app and the website do today. It also gives the agent a name, a description and instructions that it reads from this server.

The API does not change. This server stays a thin, faithful bridge: it adds no business rules of its own. The API stays the single authority on permissions, validation and capacity.

## Agent Identity

This is the name, description and instructions the server publishes to the agent. Spec 003 still holds: the server's addresses do not change.

- **Name**: **Patu** (short for "Pata" and "Turno": a paw and a shift). It is short, easy to say in Portuguese, and does not borrow an existing character.
- **Server display name**: "Patu, entre Patas e Turnos".
- **Description (pt-BR, shown to people)**: "Patu é o assistente do entre Patas e Turnos. Ajuda tutores a cadastrar seus pets, agendar banhos e reservar hospedagens, ver horários livres e acompanhar ou cancelar pedidos. Para a equipe, aprova ou recusa pedidos, conclui atendimentos e mostra a agenda do dia."
- **Description (en, for operators)**: "Patu, the entre Patas e Turnos assistant. Helps pet owners register pets, book baths and stays, find free slots, and follow or cancel requests. Helps staff approve, deny and complete requests and see the day's schedule."
- **Instructions to the agent**: These tell the agent to:
  - speak Brazilian Portuguese by default;
  - check free dates or times before proposing a booking;
  - ask the person to confirm, in their own words, before any change that cannot be undone (deletions, cancellations, denials, role changes);
  - never invent ids, dates or prices;
  - relay the API's refusal reasons in plain language.

## Clarifications

### Session 2026-12-07

- Q: How does the MCP server learn whose identity to use when it calls the API? → A: The agent sends the person's own API session credential with each tool call, and this server forwards it to the API unchanged. The server holds no API account of its own, so every call runs with exactly the person's permissions.
- Q: Which API areas become tools? → A: Business operations only: platform info, profile, pets and photos, stays, baths, events, accounts, registration details (admin read) and role changes. That makes 43 tools. Sign-in and sessions, self-registration and email verification, and push-notification devices are out of scope. People sign in and register through the app, so login tokens and device ids never pass through the AI model.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A pet owner books care through the agent (Priority: P1)

A pet owner talks to Patu. They list their pets, add a new pet, ask which dates are free for a two-night stay and book it. They also ask which bath times are open on Saturday, book one, and later see or cancel what they booked. Everything happens with the owner's own permissions, as if they had used the app.

**Why this priority**: Booking care is the core business of the product and the main reason to have an agent at all.

**Independent Test**: Connect as the agent on behalf of a test owner. Through the tools only:
- list pets, register one and add a photo;
- query free dates and check-in/check-out times;
- create, read, update and cancel a stay;
- query bath availability and create, read, update and delete an appointment;
- list "my" stays and baths.

The API must hold exactly the records it would hold had the app done the same.

**Acceptance Scenarios**:

1. **Given** an owner with two pets, **When** the agent asks for "my pets", **Then** it gets both pets with the same data the app shows.
2. **Given** an owner, **When** the agent asks for free dates for one pet and two nights in a date range, **Then** it gets the same free dates the API returns to the app.
3. **Given** a free slot, **When** the agent creates a stay for the owner's pet, **Then** the booking exists in the API under that owner, in its first status.
4. **Given** the API refuses a request (for example, no capacity, a date in the past, or someone else's pet), **When** the agent calls the tool, **Then** the tool result is marked as an error and carries the API's reason in a form the agent can explain. Nothing is retried or worked around.
5. **Given** an approved stay before check-in, **When** the owner asks to cancel it with a reason, **Then** the stay is recorded as cancelled with that reason.

---

### User Story 2 - Staff run the day through the agent (Priority: P2)

An administrator asks Patu for today's schedule. They see the requests waiting for review and approve one stay. They deny one bath with a reason and mark a finished stay as complete. They can also look up a pet by its owner's email and see or edit user accounts.

**Why this priority**: The second audience. It reuses the tools from P1 and adds the administrator-only operations.

**Independent Test**: Act on behalf of a test administrator and do the steps above through the tools only. Then act on behalf of a client and confirm that every administrator-only tool is refused, with the API's own "forbidden" answer.

**Acceptance Scenarios**:

1. **Given** an administrator, **When** the agent asks for the events of a date, **Then** it gets that day's approved and completed stays and baths, grouped by pet.
2. **Given** a stay in its first status, **When** an administrator approves it, **Then** it becomes approved. **When** they deny another with a reason, **Then** that one becomes denied and keeps the reason.
3. **Given** a client, **When** the agent calls any administrator-only tool on their behalf, **Then** the API refuses it and the tool reports "not allowed". The server never escalates privilege.
4. **Given** an administrator, **When** they change a user's role, **Then** the change is applied, and the agent can read back its result.

---

### User Story 3 - The agent knows who it is and what it can do (Priority: P3)

When the agent connects, it reads the server's name (Patu), its description and its instructions. When it lists the tools, each one has a clear name, a one-sentence purpose, described inputs with their limits, and markers that say whether it only reads, changes data, or cannot be undone.

**Why this priority**: Good descriptions decide whether the agent picks the right tool and asks for confirmation at the right moment. This matters, but it depends on the tools existing first.

**Independent Test**: Connect with an MCP inspector. Check the server name, description and instructions. List the tools and check that each one has a description, a described input for every parameter, and the right read-only or destructive marker.

**Acceptance Scenarios**:

1. **Given** a fresh connection, **When** the client starts the session, **Then** it receives the name "Patu, entre Patas e Turnos", the description and the instructions above.
2. **Given** the tool list, **When** a reviewer inspects it, **Then** every tool that only reads is marked read-only. Every tool that deletes, cancels, denies or changes a role is marked destructive. No tool lacks a description.

---

### Edge Cases

- **API unreachable or slow**: the tool fails within the configured API time limit with a clear "service unavailable" error. It never hangs, and it never returns partial or made-up data.
- **No user identity on the call**: when a tool needs one and the call carries none, the tool refuses without calling the API. It never falls back to another identity.
- **Credential for a tool open to Anyone** (service info): the tool works without a person's credential. When one is present, it is still forwarded unchanged.
- **Expired or revoked user credential**: the API's "not authenticated" answer is passed back as an error the agent can act on, for example by asking the person to sign in again.
- **Invalid inputs** (a wrong date format, an unknown status, a negative page, an empty reason): the tool rejects them before calling the API when its declared input limits are broken. Otherwise it passes back the API's validation message.
- **Large lists**: paged tools expose page and size. The tool result includes the paging information, so the agent can ask for more instead of receiving everything.
- **Photos**: adding a pet photo takes the image as encoded data within the API's size limit. Reading a photo returns it as an image the client can show, not as raw text.
- **Repeated or ambiguous query values** (for example, a repeated date on the events view): the tool accepts exactly one value, as the API does.
- **Secrets**: credentials, refresh tokens, passwords and photo data never appear in logs. The per-call log line keeps its current shape: tool name, outcome, duration and caller.

## Requirements *(mandatory)*

### Functional Requirements

**Coverage and fidelity**

- **FR-001**: The server MUST offer one tool for each API operation in scope (see Capability Inventory). Each tool MUST call exactly that operation, with the inputs it received, and return the API's answer.
- **FR-002**: Tools MUST NOT add business rules, permissions or validation beyond the API's own. The only exception is the declared input shapes and limits (types, formats, lengths, ranges) that mirror the API's documented ones. The API stays the authority. When the two disagree, the API's answer wins.
- **FR-003**: Each API call MUST be made on behalf of the person the agent is serving, with that person's own permissions. The agent MUST send the person's own API session credential with each tool call, and this server MUST forward it to the API unchanged. The server MUST NOT hold an API account or credential of its own, MUST NOT change or refresh the person's credential, and MUST NOT reuse one person's credential on another person's call.
- **FR-004**: When a tool needs a user identity and none is present, the server MUST refuse the call without contacting the API. It MUST NOT fall back to any other identity.

**Results and errors**

- **FR-005**: A successful tool result MUST carry the API's data in a structured form the agent can read field by field. When there is one, it MUST also carry a short human-readable summary.
- **FR-006**: When the API refuses a call (for example: not authenticated, forbidden, not found, conflict or no capacity, invalid input), the tool result MUST be marked as an error. It MUST state the category and the API's own error code and message, so the agent can explain it to the person.
- **FR-007**: When the API cannot be reached, or does not answer within the configured time limit (`MCP_API_TIMEOUT_SECONDS`, today 10 s), the tool MUST fail with a "service unavailable" error. It MUST NOT retry changes, and it MUST NOT invent a result.
- **FR-008**: Paged operations MUST expose page and size inputs, and MUST return the paging information the API provides.
- **FR-009**: A pet photo read MUST return the image as image content. A photo upload MUST accept image data within the API's limits.

**Scope**

- **FR-010**: The set of API operations in scope MUST be fixed and documented: exactly the 44 business operations marked "in scope" in the Capability Inventory. The 11 operations for sign-in and sessions, self-registration and email verification, and push-notification devices MUST NOT become tools, and no tool may accept or return a refresh token, a password, a Google sign-in assertion or a push-device id.
- **FR-011**: The demo tool `hello` MAY stay as a connectivity check. It MUST be described as one.

**Agent identity and tool descriptions**

- **FR-012**: The server MUST publish the agent name, display name, description and instructions given in "Agent Identity" when a client starts a session.
- **FR-013**: Every tool MUST have the following:
  - a unique snake_case name, grouped by area (for example `pets_list`, `stays_create`, `baths_approve`);
  - a description of one or two sentences in plain language that says who may use it (owner, administrator or both);
  - a description and limits for every input.
- **FR-014**: Every tool MUST carry behaviour markers:
  - read-only for tools that only read;
  - destructive for tools that delete, cancel, deny, revoke or change a role;
  - idempotent where the API operation is idempotent.

**Security and operations**

- **FR-015**: User credentials and personal data passed to or from the API (passwords, tokens, CPF and photo data) MUST NOT be written to logs or stored by this server beyond the single call.
- **FR-016**: The server's HTTP addresses MUST stay exactly the set from spec 003 (`/mcp` and `/healthz`). The new capabilities exist only as MCP tools.
- **FR-017**: The existing per-call log line (tool, outcome, duration, caller) MUST cover every new tool. Outcome MUST tell an API refusal apart from an unavailable API.
- **FR-018**: The automated test suite MUST check that every operation in the Capability Inventory has exactly one tool, and that no tool exists outside the inventory (plus `hello`). Adding an API operation then becomes a deliberate change.

### Capability Inventory

These are all the API operations found, grouped by area. **Who** means the API's own permission: Owner (a client acting on their own data), Admin (an administrator) or Anyone (no sign-in). Rows marked "out" are not tools (FR-010).

| Area | Capability | Who | Effect | Tools |
|------|------------|-----|--------|-------|
| Platform | Service info and version | Anyone | read | 1 |
| Profile | My profile and upcoming schedule | Owner/Admin | read | 1 |
| Services | Services on offer with prices (added 2026-12-31) | Anyone | read | 1 |
| Pets | List my pets (paged) / all my pets | Owner/Admin | read | 2 |
| Pets | Register, read, update, remove a pet | Owner/Admin | write / destructive (remove) | 4 |
| Pets | Add, read, remove a pet photo | Owner/Admin | write / read / destructive | 3 |
| Pets | Find pets by owner email | Admin | read | 1 |
| Stays | Create, read, update, delete a stay | Owner/Admin | write / destructive (delete) | 4 |
| Stays | List my stays (status, date range, paged) | Owner/Admin | read | 1 |
| Stays | List all stays (status, date range, paged) | Admin | read | 1 |
| Stays | Free dates (range, pets, nights) | Owner/Admin | read | 1 |
| Stays | Availability (range) | Owner/Admin | read | 1 |
| Stays | Check-in times / check-out times | Owner/Admin | read | 2 |
| Stays | Cancel with reason | Owner/Admin | destructive | 1 |
| Stays | Approve / deny with reason / complete | Admin | write / destructive (deny) | 3 |
| Baths | Create, read, update, delete an appointment | Owner/Admin | write / destructive (delete) | 4 |
| Baths | List my appointments / list all (filters, paged) | Owner / Admin | read | 2 |
| Baths | Availability for a date | Owner/Admin | read | 1 |
| Baths | Approve / deny with reason / complete | Admin | write / destructive (deny) | 3 |
| Events | One day's stays and baths, grouped by pet | Admin | read | 1 |
| Accounts | List users (role, status, paged), read, edit | Admin | read / write | 3 |
| Accounts | Read a user's registration details | Admin | read | 1 |
| Roles | Change a user's role / read a role change's result | Admin | destructive / read | 2 |
| Registration | Register with password, verify email, resend verification | Anyone | write | out |
| Sessions | Sign in with Google, read, refresh, end one session / end all | Anyone / Owner | write / destructive | out |
| Push devices | Register, read, remove this device for notifications | Owner/Admin | write / destructive | out |
| **Total** | 44 in scope + `hello`; 11 out of scope | | | **44** |

### Key Entities

- **Tool**: one agent-callable capability. It maps to exactly one API operation and has a name, a description, described inputs and behaviour markers.
- **Acting person**: the owner or administrator on whose behalf a tool runs, identified only by the API session credential the agent sends with the call. Their permissions decide what the API allows.
- **Tool result**: the API's data in structured form (or an image), or an error with a category, the API's code and a message.
- **Agent profile**: Patu's name, display name, description and instructions, published at session start.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of the API operations in scope have exactly one tool. The automated inventory check proves this on every change.
- **SC-002**: A pet owner can go from "I want a two-night stay for my dog" to a created booking in a single conversation, with no app or website, in under 3 minutes.
- **SC-003**: For a scripted set of at least 20 representative calls (the P1 and P2 scenarios), records created or changed through the tools are identical to those the app creates for the same inputs.
- **SC-004**: 100% of administrator-only tools are refused when the acting person is a client, and no tool call ever succeeds with more permissions than the acting person has.
- **SC-005**: 100% of tools have a description, described inputs and correct read-only or destructive markers, as checked by an automated test.
- **SC-006**: When the API is down, every tool call ends with a clear error within the configured time limit plus 1 second.
- **SC-007**: Zero credentials, passwords, tokens, CPF numbers or photo data appear in server logs during the full test suite.

## Assumptions

- The API in the sibling project `entrePatasETurnosAPI` (commit `458035b`, after feature 043) is the source of truth for the operations, inputs and permissions listed above. API operations added later are out of scope until this inventory is deliberately updated (FR-018).
- The API is reachable from this server at the configured `MCP_API_BASE_URL`, as already provided for in spec 001.
- People sign in and register through the existing app or website. The agent gets the signed-in person's API session credential from there and keeps it fresh. This server never signs anyone in.
- The conversational agent (sibling project `entrePatasETurnosAgent`, still empty) is the only MCP client. It is responsible for asking people to confirm, guided by the destructive markers and the instructions.
- The agent's language with people is Brazilian Portuguese. Tool names stay in English snake_case for consistency with the API's English resource names. Tool descriptions are in English, which models read reliably, and the published description has a pt-BR version for people.
- No caching of API answers: every tool call reflects the API's current state.
- The MCP caller check from spec 001 (only the agent's service account) stays as is. It proves *which client* is calling, not *which person*. FR-003 covers the person.
