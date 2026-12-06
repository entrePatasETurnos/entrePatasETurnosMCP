"""Defaults and range rules from data-model.md §1 (US5, FR-010)."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from entrepataseturnos_mcp.settings import Settings


def test_defaults(sa_files: dict[str, Any]) -> None:
    s = Settings(_env_file=None, allowed_service_account="system:serviceaccount:eptu:eptu-agent", **sa_files)  # type: ignore[call-arg]
    assert s.host == "0.0.0.0"
    assert s.port == 8000
    assert s.log_level == "INFO"
    assert str(s.api_base_url) == "http://eptu-api/"
    assert s.api_timeout_seconds == 10
    assert s.auth_disabled is False
    assert s.token_audience == "entrepataseturnos-mcp"
    assert str(s.k8s_api_url) == "https://kubernetes.default.svc/"
    assert s.k8s_timeout_seconds == 3
    assert s.allowed_hosts == ["localhost:*", "127.0.0.1:*"]
    assert s.allowed_origins == []
    assert s.max_request_bytes == 1048576
    assert s.max_sessions == 50


def test_default_service_account_paths() -> None:
    fields = Settings.model_fields
    assert fields["k8s_token_path"].default == Path("/var/run/secrets/kubernetes.io/serviceaccount/token")
    assert fields["k8s_ca_path"].default == Path("/var/run/secrets/kubernetes.io/serviceaccount/ca.crt")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("port", 0),
        ("port", 65536),
        ("api_timeout_seconds", 0),
        ("api_timeout_seconds", 61),
        ("k8s_timeout_seconds", 0),
        ("k8s_timeout_seconds", 11),
        ("max_request_bytes", 1023),
        ("max_request_bytes", 4 * 1024 * 1024 + 1),
        ("max_sessions", 0),
        ("max_sessions", 1001),
        ("allowed_hosts", []),
        ("allowed_origins", ["evil.example"]),
        ("allowed_origins", ["http://evil.example/path"]),
        ("log_level", "TRACE"),
        ("host", ""),
    ],
)
def test_out_of_range_values_are_refused(settings_factory: Callable[..., Settings], field: str, value: Any) -> None:
    with pytest.raises(ValidationError) as info:
        settings_factory(**{field: value})
    assert field in str(info.value)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("port", 1),
        ("port", 65535),
        ("max_request_bytes", 1024),
        ("max_request_bytes", 4 * 1024 * 1024),
        ("max_sessions", 1000),
        ("allowed_origins", ["http://localhost:6274", "https://agent.example", "http://localhost:*"]),
    ],
)
def test_boundary_values_are_accepted(settings_factory: Callable[..., Settings], field: str, value: Any) -> None:
    assert getattr(settings_factory(**{field: value}), field) == value


def test_list_settings_parse_from_json_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MCP_AUTH_DISABLED", "true")
    monkeypatch.setenv("MCP_HOST", "127.0.0.1")
    monkeypatch.setenv("MCP_ALLOWED_HOSTS", '["eptu-mcp","eptu-mcp:*"]')
    monkeypatch.setenv("MCP_ALLOWED_ORIGINS", '["http://localhost:6274"]')
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.allowed_hosts == ["eptu-mcp", "eptu-mcp:*"]
    assert s.allowed_origins == ["http://localhost:6274"]
