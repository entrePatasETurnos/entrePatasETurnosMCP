"""US5 — startup: bad settings fail fast (exit 2, setting named, value not printed), clean stop (exit 0)."""

import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

TIMEOUT = 15


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def run_env(**values: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("MCP_")}
    env.update(values)
    return env


def run_once(tmp_path: Path, **values: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "entrepataseturnos_mcp"],
        cwd=tmp_path,  # no .env here
        env=run_env(**values),
        capture_output=True,
        text=True,
        timeout=TIMEOUT,
    )


def test_missing_service_account_exits_2_and_names_it(tmp_path: Path) -> None:
    started = time.monotonic()
    result = run_once(tmp_path)
    assert result.returncode == 2
    assert "invalid setting MCP_ALLOWED_SERVICE_ACCOUNT" in result.stderr
    assert time.monotonic() - started < 5


def test_bad_value_is_named_but_not_printed(tmp_path: Path) -> None:
    result = run_once(tmp_path, MCP_PORT="abc-secretish", MCP_AUTH_DISABLED="true", MCP_HOST="127.0.0.1")
    assert result.returncode == 2
    assert "invalid setting MCP_PORT" in result.stderr
    assert "abc-secretish" not in result.stderr + result.stdout


def test_auth_disabled_off_loopback_exits_2(tmp_path: Path) -> None:
    result = run_once(tmp_path, MCP_AUTH_DISABLED="true", MCP_HOST="0.0.0.0")
    assert result.returncode == 2
    assert "invalid setting MCP_AUTH_DISABLED" in result.stderr


def _start(tmp_path: Path, port: int) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [sys.executable, "-m", "entrepataseturnos_mcp"],
        cwd=tmp_path,
        env=run_env(MCP_AUTH_DISABLED="true", MCP_HOST="127.0.0.1", MCP_PORT=str(port)),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def _wait_healthy(port: int) -> None:
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1) as r:  # noqa: S310
                if r.read() == b"ok":
                    return
        except OSError:
            time.sleep(0.1)
    raise AssertionError("server did not become healthy")


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGINT], ids=["SIGTERM", "SIGINT"])
def test_local_dev_run_and_clean_stop(tmp_path: Path, sig: signal.Signals) -> None:
    port = free_port()
    proc = _start(tmp_path, port)
    try:
        _wait_healthy(port)
        started = time.monotonic()
        proc.send_signal(sig)
        output, _ = proc.communicate(timeout=TIMEOUT)
    finally:
        if proc.poll() is None:
            proc.kill()

    assert proc.returncode == 0
    assert time.monotonic() - started < 8
    assert "auth disabled: local development only" in output
    assert "starting host=127.0.0.1" in output


def test_port_in_use_exits_1(tmp_path: Path) -> None:
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        port = busy.getsockname()[1]
        result = run_once(tmp_path, MCP_AUTH_DISABLED="true", MCP_HOST="127.0.0.1", MCP_PORT=str(port))

    assert result.returncode == 1
    assert "cannot listen" in result.stdout + result.stderr
