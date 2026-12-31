"""Local container mode: auth off on 0.0.0.0 only when asked for; the person's token from MCP_API_TOKEN."""

from collections.abc import Callable
from typing import Any

import pytest
from pydantic import ValidationError

from entrepataseturnos_mcp.settings import Settings
from tests.conftest import AGENT_SA


def test_auth_off_on_all_interfaces_needs_local_container(settings_factory: Callable[..., Settings]) -> None:
    with pytest.raises(ValidationError, match="auth_disabled: allowed only"):
        settings_factory(host="0.0.0.0")
    s = settings_factory(host="0.0.0.0", local_container=True)
    assert not s.auth_enabled


def test_local_container_does_not_turn_auth_off(sa_files: dict[str, Any]) -> None:
    s = Settings(_env_file=None, local_container=True, allowed_service_account=AGENT_SA, **sa_files)  # type: ignore[call-arg]
    assert s.auth_enabled


def test_local_image_settings_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MCP_AUTH_DISABLED", "true")
    monkeypatch.setenv("MCP_LOCAL_CONTAINER", "true")
    monkeypatch.setenv("MCP_HOST", "0.0.0.0")
    monkeypatch.setenv("MCP_API_TOKEN", "tok-123")
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.api_token is not None and s.api_token.get_secret_value() == "tok-123"
    assert "tok-123" not in repr(s)


def test_api_token_needs_auth_off(sa_files: dict[str, Any]) -> None:
    with pytest.raises(ValidationError, match="api_token: allowed only"):
        Settings(_env_file=None, api_token="tok", allowed_service_account=AGENT_SA, **sa_files)  # type: ignore[call-arg]


def test_empty_api_token_is_unset(settings_factory: Callable[..., Settings]) -> None:
    assert settings_factory(api_token="").api_token is None


@pytest.mark.parametrize("token", ["has space", "new\nline", "x" * 8193], ids=["space", "newline", "too-long"])
def test_unsafe_api_token_is_refused(settings_factory: Callable[..., Settings], token: str) -> None:
    with pytest.raises(ValidationError, match="api_token: must be"):
        settings_factory(api_token=token)
