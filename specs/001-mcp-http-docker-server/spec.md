# Feature Specification: Containerized MCP Server over Streamable HTTP

**Feature Branch**: `001-mcp-http-docker-server`

**Created**: 2026-12-06

**Status**: Draft

**Input**: User description: "This a MCP Python project. This project will be provided by HTTP Streameble. This project runs on docker container."

> **Note on scope**: The user named three constraints that define this feature's external contract rather than implementation choices: the server speaks the Model Context Protocol (MCP), it is reached over MCP's *Streamable HTTP* transport, and it is delivered as a container image. This spec treats them as requirements; everything else (libraries, build tooling, code layout) is left to planning.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Connect an AI client to the running server (Priority: P1)

An AI client user (for example, someone using an MCP-capable assistant or the MCP Inspector) points their client at the server's URL, connects, sees the list of available entrePatasETurnos tools, and successfully runs one of them.

**Why this priority**: This is the server's whole purpose. Without a working MCP connection over Streamable HTTP, no other capability matters.

**Independent Test**: Start the server, connect any MCP client using the Streamable HTTP transport to the server's MCP address, list tools, and run the greeting tool; the client receives the expected greeting.

**Acceptance Scenarios**:

1. **Given** the server is running, **When** an MCP client connects to the MCP address using Streamable HTTP, **Then** the connection succeeds and the client receives the server's name and its description of purpose.
2. **Given** a connected client, **When** it requests the tool list, **Then** it receives every available tool with a human-readable description and its input fields.
3. **Given** a connected client, **When** it runs the greeting tool with the name "Ana", **Then** it receives a greeting addressed to "Ana" confirming the server works.
4. **Given** a connected client, **When** it runs a tool with missing or invalid input, **Then** it receives a clear error result and the server keeps serving other requests.

---

### User Story 2 - Run the server as a container (Priority: P1)

An operator builds the project's container image and starts it, locally or in the cluster, supplying settings at start time. The server comes up and is reachable from outside the container without any manual steps inside it.

**Why this priority**: The user stated the project runs in a container; it is the only supported way to deploy it. Shares P1 with Story 1 because both are needed for a usable deployment, but each can be verified alone.

**Independent Test**: Build the image from a clean checkout, start a container with a settings file, and confirm from the host that the MCP address accepts connections (Story 1 tests can then run against it).

**Acceptance Scenarios**:

1. **Given** a clean checkout of the repository, **When** the operator builds the container image with the standard build command, **Then** the build succeeds without network access to private resources and without any secrets.
2. **Given** a built image, **When** the operator starts it with the required settings supplied at runtime, **Then** the server starts listening on the configured port and accepts MCP connections from outside the container.
3. **Given** a built image, **When** the operator inspects it, **Then** it contains no secret values (credentials, keys, connection strings with passwords).
4. **Given** a running container, **When** the operator stops it, **Then** it shuts down cleanly within 10 seconds, finishing or cleanly ending in-flight requests.

---

### User Story 3 - Monitor server health (Priority: P2)

The container platform (Docker or Kubernetes) and the operator check whether the server is alive, and restart or stop routing to it when it is not.

**Why this priority**: Needed for reliable unattended operation in the cluster, but the server delivers value to clients even before health checks are wired up.

**Independent Test**: With the container running, call the health address and receive a success answer; the container platform reports the container as healthy.

**Acceptance Scenarios**:

1. **Given** the server is running, **When** the health address is called, **Then** it answers success within 1 second without requiring authentication.
2. **Given** the server has stopped responding, **When** the platform's periodic health check runs, **Then** the container is reported unhealthy.

---

### User Story 4 - Configure the server per environment (Priority: P2)

An operator runs the same image in different environments (a developer laptop, the cluster) by changing only runtime settings: listening address and port, the entrePatasETurnos API address, request timeout and log level.

**Why this priority**: Makes one image usable everywhere; without it each environment needs its own build.

**Independent Test**: Start the same image twice with different port and log-level settings and confirm each container listens on its configured port and logs at its configured level.

**Acceptance Scenarios**:

1. **Given** no optional settings are supplied, **When** the server starts, **Then** it uses documented defaults (listen on all interfaces inside the container, port 8000, the in-cluster API address).
2. **Given** a required setting is missing or invalid, **When** the server starts, **Then** it exits immediately with a message naming the setting at fault, without printing any secret value.
3. **Given** the operator sets a different port, **When** the server starts, **Then** it listens on that port.

---

### Edge Cases

- A client connects to the MCP address with a transport other than Streamable HTTP (or with a plain browser request): the server returns a clear protocol error and stays up.
- A client drops its connection mid-request: the server releases the request and keeps serving others.
- The entrePatasETurnos API is unreachable or slow when a tool needs it: the tool returns a clear error to the client within the configured timeout instead of hanging; the health check of the MCP server itself still reports alive.
- The configured port is already in use: the server exits with a clear message instead of running silently broken.
- Several clients connect at once: each session is independent; one client's errors or slow tools do not block the others.
- The container is started without any settings file: the server starts on defaults if all required settings have defaults, otherwise fails fast per Story 4.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The server MUST implement the Model Context Protocol and be reachable through the MCP Streamable HTTP transport at a single, documented MCP address (path `/mcp`).
- **FR-002**: The server MUST identify itself to clients with the name "entrepataseturnos" and a short description stating it offers tools for the entrePatasETurnos pet services.
- **FR-003**: The server MUST expose at least one tool, a greeting tool that takes a name and returns a greeting confirming the server works, so a deployment can be verified end to end.
- **FR-004**: Every tool MUST publish a human-readable description and a description of its inputs so AI clients can decide when and how to call it.
- **FR-005**: The server MUST return tool failures (invalid input, upstream API errors, timeouts) to the client as error results with a readable message, and MUST keep serving other requests after any single failure.
- **FR-006**: The server MUST support multiple concurrent client sessions independently.
- **FR-007**: The project MUST be packaged as a container image buildable from a clean checkout with a single standard build command.
- **FR-008**: The container image MUST NOT contain secret values; all secrets MUST be supplied at runtime.
- **FR-009**: The container MUST run the server as a non-privileged user (the same user ID the cluster's security policy expects, 10001).
- **FR-010**: The server MUST read all settings from runtime environment settings, with documented defaults for every optional setting: listening host, listening port, entrePatasETurnos API address, API request timeout, and log level.
- **FR-011**: The server MUST validate settings at startup and exit with a non-zero status and a message naming any missing or invalid setting, never echoing secret values.
- **FR-012**: The server MUST expose a health address (`/healthz`) that answers success while the server is able to serve requests, does not require authentication, and does not depend on the entrePatasETurnos API being up.
- **FR-013**: The container image MUST declare a health check that uses the health address.
- **FR-014**: The server MUST shut down cleanly when the container is asked to stop.
- **FR-015**: The server MUST write logs to standard output at the configured level, including startup (address and port, never secrets), each tool call outcome, and errors.
- **FR-016**: The same server MUST also be runnable directly on a developer's machine, outside the container, for study and debugging, using the same settings.
- **FR-017**: Access to the MCP address MUST be [NEEDS CLARIFICATION: Is client authentication part of this feature? The settings template already lists Google sign-in client ID/secret, a token-encryption key and a session store, which suggests authenticated access is planned, but the current server is open.]

### Key Entities *(include if feature involves data)*

- **MCP Server**: The service clients connect to; has a name, a purpose description, an MCP address and a set of tools.
- **Tool**: A named capability the server offers; has a description, a set of inputs, and returns either a result or an error.
- **Client Session**: One connected AI client's conversation with the server over Streamable HTTP; independent of other sessions.
- **Runtime Settings**: The values an operator supplies when starting the container (host, port, API address, timeout, log level, and any secrets); validated at startup.
- **Container Image**: The deployable artifact built from the repository; holds the server and its dependencies but no secrets.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: An operator can go from a clean checkout to a running container that an MCP client can connect to in under 5 minutes, following only the README.
- **SC-002**: A connected client receives the tool list, and a greeting tool result, in under 1 second each under normal conditions.
- **SC-003**: The server serves at least 20 simultaneous client sessions with every greeting-tool call completing in under 2 seconds.
- **SC-004**: 100% of startups with a missing or invalid required setting fail within 5 seconds with a message naming the setting.
- **SC-005**: The health address answers in under 1 second in 99% of checks while the server is running, and the container platform marks the container healthy within 30 seconds of start.
- **SC-006**: A scan of the built image finds zero secret values.
- **SC-007**: The same image runs unchanged on a developer laptop and in the cluster, differing only in runtime settings.

## Assumptions

- **Scope**: This feature delivers the server foundation: protocol, transport, container packaging, configuration, health and logging, plus the greeting tool. Tools that call the entrePatasETurnos API (README roadmap step 4) are separate features built on top of this one.
- **Clients**: Users are AI assistants and developer tools that support MCP's Streamable HTTP transport (e.g., MCP Inspector, Claude Code). Older MCP transports are not supported.
- **Deployment target**: The image runs under Docker locally and in the project's Kubernetes cluster (deployEntrePatasETurnos), where the API is reached at its in-cluster service address by default.
- **TLS**: Encryption in transit is terminated by the cluster's ingress, not by the server itself.
- **Language/runtime**: The user stated the project is written in Python; the specific version and libraries are decided during planning.
- **Build inputs**: The current Dockerfile expects a different project layout than the repository has today (README notes the build fails); aligning them is part of this feature.
- **Single instance**: One replica is enough for this feature; horizontal scaling and shared session state are out of scope unless authentication (FR-017) requires them.
