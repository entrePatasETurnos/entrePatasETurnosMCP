"""Auth-related settings rules (FR-019, FR-021, FR-026)."""

from collections.abc import Callable
from typing import Any

import pytest
from pydantic import ValidationError

from entrepataseturnos_mcp.settings import Settings
from tests.conftest import AGENT_SA


@pytest.fixture
def auth_on(settings_factory: Callable[..., Settings], sa_files: dict[str, Any]) -> Callable[..., Settings]:
    def make(**overrides: Any) -> Settings:
        values: dict[str, Any] = {"auth_disabled": False, "allowed_service_account": AGENT_SA, **sa_files}
        values.update(overrides)
        return settings_factory(**values)

    return make


def test_valid_auth_settings(auth_on: Callable[..., Settings]) -> None:
    assert auth_on().auth_enabled


def test_service_account_required(auth_on: Callable[..., Settings]) -> None:
    with pytest.raises(ValidationError, match="allowed_service_account: required"):
        auth_on(allowed_service_account=None)


@pytest.mark.parametrize(
    "value",
    [
        "eptu-agent",
        "system:serviceaccount:eptu",
        "system:serviceaccount:EPTU:agent",
        "system:serviceaccount:eptu:agent-",
    ],
)
def test_service_account_format(auth_on: Callable[..., Settings], value: str) -> None:
    with pytest.raises(ValidationError, match="allowed_service_account: must look like"):
        auth_on(allowed_service_account=value)


def test_audience_not_empty(auth_on: Callable[..., Settings]) -> None:
    with pytest.raises(ValidationError, match="token_audience"):
        auth_on(token_audience="  ")


@pytest.mark.parametrize("host", ["0.0.0.0", "10.0.0.5", "eptu-mcp"])
def test_auth_disabled_refused_off_loopback(settings_factory: Callable[..., Settings], host: str) -> None:
    with pytest.raises(ValidationError, match="auth_disabled: allowed only"):
        settings_factory(auth_disabled=True, host=host)


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1"])
def test_auth_disabled_allowed_on_loopback(settings_factory: Callable[..., Settings], host: str) -> None:
    assert settings_factory(auth_disabled=True, host=host).auth_disabled


def test_k8s_api_must_be_https(auth_on: Callable[..., Settings]) -> None:
    with pytest.raises(ValidationError, match="must use https"):
        auth_on(k8s_api_url="http://kubernetes.default.svc")


@pytest.mark.parametrize("field", ["k8s_token_path", "k8s_ca_path"])
def test_service_account_files_must_exist(auth_on: Callable[..., Settings], tmp_path: Any, field: str) -> None:
    with pytest.raises(ValidationError, match=f"{field}: file not found"):
        auth_on(**{field: tmp_path / "missing"})
