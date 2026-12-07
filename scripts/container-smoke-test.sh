#!/usr/bin/env bash
# Container smoke test (US2, US4, FR-025): build the image, run it hardened like the cluster
# (read-only root filesystem, no capabilities, no privilege escalation, UID 10001) and check it.
#
# Usage: scripts/container-smoke-test.sh
#   IMAGE              image tag to build            (default entrepataseturnos/mcp:smoke)
#   HOST_PORT          host port to publish          (default 18000)
#   EXPECT_MCP_STATUS  expected status of POST /mcp  (default 401: auth on, no token)
#   SKIP_BUILD=1       use the existing local IMAGE instead of building it (CI: checks the exact
#                      image the pipeline built and will publish)
set -euo pipefail

IMAGE="${IMAGE:-entrepataseturnos/mcp:smoke}"
HOST_PORT="${HOST_PORT:-18000}"
EXPECT_MCP_STATUS="${EXPECT_MCP_STATUS:-401}"
SKIP_BUILD="${SKIP_BUILD:-0}"
PASSED=0
NAME="mcp-smoke-$$"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# Fake service-account files live in a named volume, not a bind mount: works whatever folders
# Docker Desktop shares with containers.
SA_VOLUME="mcp-smoke-sa-$$"

cleanup() {
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  docker volume rm -f "$SA_VOLUME" >/dev/null 2>&1 || true
}
trap cleanup EXIT

pass() { printf '  ok   %s\n' "$1"; PASSED=$((PASSED + 1)); }
fail() { printf '  FAIL %s\n' "$1"; docker logs "$NAME" 2>&1 | tail -30 || true; exit 1; }

image_size() { docker image inspect -f '{{.Size}}' "$IMAGE" | awk '{printf "%.0f MB", $1/1000000}'; }
if [ "$SKIP_BUILD" = "1" ]; then
  docker image inspect "$IMAGE" >/dev/null 2>&1 \
    || { echo "  FAIL image $IMAGE not found locally (SKIP_BUILD=1)"; exit 1; }
  echo "== using existing image $IMAGE (size $(image_size))"
else
  echo "== build $IMAGE"
  start=$(date +%s)
  docker build -q -t "$IMAGE" "$ROOT" >/dev/null
  echo "   built in $(( $(date +%s) - start ))s, size $(image_size)"
fi

echo "== image checks"
[ "$(docker run --rm --entrypoint id "$IMAGE" -u)" = "10001" ] && pass "runs as UID 10001" || fail "runs as UID 10001"
if docker history --no-trunc "$IMAGE" | grep -Eiq 'secret|password|token='; then fail "no secrets in image layers"; else pass "no secrets in image layers"; fi

echo "== bad settings fail fast (exit 2)"
set +e
docker run --rm "$IMAGE" >/dev/null 2>&1; code=$?
set -e
[ "$code" = "2" ] && pass "missing MCP_ALLOWED_SERVICE_ACCOUNT -> exit 2" || fail "missing setting -> exit 2 (got $code)"
set +e
docker run --rm -e MCP_AUTH_DISABLED=true "$IMAGE" >/dev/null 2>&1; code=$?
set -e
[ "$code" = "2" ] && pass "MCP_AUTH_DISABLED on 0.0.0.0 -> exit 2" || fail "auth disabled on 0.0.0.0 -> exit 2 (got $code)"

echo "== run hardened"
# Fake service-account files: startup passes, every token review then fails (no cluster) -> fail closed.
docker volume create "$SA_VOLUME" >/dev/null
docker run --rm --user 0 --entrypoint sh -v "$SA_VOLUME:/sa" "$IMAGE" -c \
  'printf dummy-server-token > /sa/token && printf dummy-ca > /sa/ca.crt && chmod 0755 /sa && chmod 0644 /sa/*'
docker run -d --name "$NAME" -p "$HOST_PORT:8000" \
  --read-only --cap-drop ALL --security-opt no-new-privileges \
  -v "$SA_VOLUME:/var/run/secrets/kubernetes.io/serviceaccount:ro" \
  -e MCP_ALLOWED_SERVICE_ACCOUNT=system:serviceaccount:eptu:eptu-agent \
  -e MCP_ALLOWED_HOSTS='["localhost:*","127.0.0.1:*"]' \
  "$IMAGE" >/dev/null

base="http://127.0.0.1:$HOST_PORT"
for _ in $(seq 1 50); do curl -fs "$base/healthz" >/dev/null 2>&1 && break; sleep 0.2; done

[ "$(curl -s "$base/healthz")" = "ok" ] && pass "/healthz -> ok" || fail "/healthz -> ok"
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST "$base/mcp")
[ "$code" = "$EXPECT_MCP_STATUS" ] && pass "POST /mcp without token -> $code" || fail "POST /mcp -> $EXPECT_MCP_STATUS (got $code)"
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'Authorization: Bearer not-a-real-token' "$base/mcp")
[ "$code" = "$EXPECT_MCP_STATUS" ] && pass "POST /mcp with bogus token -> $code (fail closed)" || fail "bogus token -> $EXPECT_MCP_STATUS (got $code)"
code=$(curl -s -o /dev/null -w '%{http_code}' "$base/")
[ "$code" = "404" ] && pass "GET / -> 404" || fail "GET / -> 404 (got $code)"

echo "== only /mcp and /healthz exist (spec 003)"
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST "$base/api/chat")
[ "$code" = "404" ] && pass "POST /api/chat -> 404" || fail "POST /api/chat -> 404 (got $code)"
code=$(curl -s -o /dev/null -w '%{http_code}' "$base/mcp/")
[ "$code" = "404" ] && pass "GET /mcp/ -> 404 (no redirect)" || fail "GET /mcp/ -> 404, no redirect (got $code)"
if curl -s -D - -o /dev/null "$base/healthz" | grep -iq '^server:'; then
  fail "no Server header"
else
  pass "no Server header"
fi

echo "== health check (US4)"
for _ in $(seq 1 40); do
  status=$(docker inspect -f '{{.State.Health.Status}}' "$NAME")
  [ "$status" = "healthy" ] && break
  sleep 1
done
[ "$status" = "healthy" ] && pass "docker reports healthy" || fail "docker reports healthy (got $status)"
if docker exec "$NAME" python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:1/healthz', timeout=3)" >/dev/null 2>&1; then
  fail "health probe fails against a dead listener"
else
  pass "health probe fails against a dead listener"
fi

echo "== logs"
logs=$(docker logs "$NAME" 2>&1)
grep -q "refused status=401" <<<"$logs" && pass "refusals are logged" || fail "refusals are logged"
grep -q "not-a-real-token" <<<"$logs" && fail "token never logged" || pass "token never logged"
grep -q "dummy-server-token" <<<"$logs" && fail "server token never logged" || pass "server token never logged"

echo "== graceful stop"
start=$(date +%s)
docker stop -t 10 "$NAME" >/dev/null
took=$(( $(date +%s) - start ))
code=$(docker inspect -f '{{.State.ExitCode}}' "$NAME")
[ "$took" -lt 10 ] && pass "stopped in ${took}s" || fail "stopped in < 10s (took ${took}s)"
[ "$code" = "0" ] && pass "exit code 0" || fail "exit code 0 (got $code)"

echo "ALL CHECKS PASSED ($PASSED checks)"
if [ -n "${GITHUB_OUTPUT:-}" ]; then
  echo "checks=$PASSED checks passed" >> "$GITHUB_OUTPUT"
fi
