# Image for the entrePatasETurnos MCP server.
#
# The server is a client of the API (image `entrepataseturnos/api`, Deployment/Service `eptu-api`
# in deployEntrePatasETurnos). Inside the cluster the API is reached through its ClusterIP Service:
#   http://eptu-api           (Service port 80 -> container port 8080)
# That is the default below; override MCP_API_BASE_URL for local runs, e.g.
#   docker run --env-file .env -e MCP_API_BASE_URL=http://host.docker.internal:8080 ...
#
# Expects a uv project at the build context root: pyproject.toml, uv.lock, src/<package>/.
# Two targets:
#   runtime (default, last stage): the cluster image. Auth on; CI builds, checks and publishes this one.
#     docker build -t entrepataseturnos/mcp:dev .
#   local: the same image with auth off, for a client on this machine (Claude Code) at localhost.
#     docker build --target local -t entrepataseturnos/mcp:local .
#     docker run --rm -p 127.0.0.1:8000:8000 -e MCP_API_TOKEN=... entrepataseturnos/mcp:local
#   or simply: docker compose up --build

ARG PYTHON_VERSION=3.13

# ---------------------------------------------------------------------------
# Build stage: resolve dependencies from the lockfile and install the project into /app/.venv.
# ---------------------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim-bookworm AS build

COPY --from=ghcr.io/astral-sh/uv:0.11.3 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv

WORKDIR /app

# Dependencies first, in their own layer, so source-only changes reuse the cache.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

COPY README.md* ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable

# ---------------------------------------------------------------------------
# Runtime stage: only the virtualenv, no uv, no build tools.
# ---------------------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim-bookworm AS base

# Same UID/GID the cluster's pod securityContexts use (runAsUser: 10001).
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

# Owned by root and only readable by `app`: the server cannot modify its own code.
COPY --from=build /app/.venv /app/.venv

ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    MCP_HOST=0.0.0.0 \
    MCP_PORT=8000 \
    MCP_API_BASE_URL=http://eptu-api

# No secrets are baked in. The only credential the server uses is its own service-account token,
# mounted by Kubernetes at runtime; the agent's identity is set with MCP_ALLOWED_SERVICE_ACCOUNT.
# The image runs on a read-only root filesystem: bytecode is compiled at build time and nothing is
# written at runtime except stdout/stderr.

USER app
WORKDIR /app
EXPOSE 8000

# The slim image has no curl; use Python's stdlib against the liveness endpoint.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import os,urllib.request,sys; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"MCP_PORT\",\"8000\")}/healthz', timeout=3); sys.exit(0)"]

STOPSIGNAL SIGTERM

CMD ["entrepataseturnos-mcp"]

# ---------------------------------------------------------------------------
# Local target: auth off, for a client on the developer's machine. Inside a container the server must
# listen on 0.0.0.0 to be reached through a published port; MCP_LOCAL_CONTAINER allows that with auth
# off. Publish on the host's loopback only (-p 127.0.0.1:8000:8000). Never deploy this target.
# Host/Origin checks stay on: only Host localhost:* and 127.0.0.1:* are answered.
# ---------------------------------------------------------------------------
FROM base AS local

ENV MCP_AUTH_DISABLED=true \
    MCP_LOCAL_CONTAINER=true \
    MCP_API_BASE_URL=http://host.docker.internal:8080

# ---------------------------------------------------------------------------
# Cluster target (the default: keep it last). Auth on; needs MCP_ALLOWED_SERVICE_ACCOUNT and the
# service-account files Kubernetes mounts.
# ---------------------------------------------------------------------------
FROM base AS runtime
