"""Runtime settings, read from MCP_* environment variables (and .env when present).

Reference: specs/001-mcp-http-docker-server/data-model.md §1 and contracts/configuration.md.
Nothing here is a secret: the only credentials (the server's own service-account token and the
agent's token) are files and request headers, never settings.
"""

import re
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import AnyHttpUrl, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})

_DNS_LABEL = r"[a-z0-9]([-a-z0-9]*[a-z0-9])?"
SERVICE_ACCOUNT_PATTERN = re.compile(rf"^system:serviceaccount:{_DNS_LABEL}:{_DNS_LABEL}$")
_ORIGIN_PATTERN = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://[^/\s:]+(:(\d+|\*))?$")

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MCP_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Listening
    host: Annotated[str, Field(min_length=1)] = "0.0.0.0"  # noqa: S104 - inside the container by design
    port: Annotated[int, Field(ge=1, le=65535)] = 8000
    log_level: LogLevel = "INFO"

    # entrePatasETurnos API (called by Patu's tools, spec 004)
    api_base_url: AnyHttpUrl = AnyHttpUrl("http://eptu-api")
    api_timeout_seconds: Annotated[float, Field(gt=0, le=60)] = 10
    # Auth off only: the person's API access token, used when a tools/call brings none in `_meta`
    # (local clients such as Claude Code do not send one). A secret: never logged, never printed.
    api_token: SecretStr | None = None

    # Access control
    auth_disabled: bool = False
    # The `local` image target: inside a container the server must listen on 0.0.0.0 to be reachable
    # through a published port, so this lets auth be off on a non-loopback MCP_HOST. Publish the port on
    # the host's loopback only (-p 127.0.0.1:8000:8000). Never set it in the cluster.
    local_container: bool = False
    token_audience: str = "entrepataseturnos-mcp"  # noqa: S105 - an audience name, not a secret
    allowed_service_account: str | None = None
    k8s_api_url: AnyHttpUrl = AnyHttpUrl("https://kubernetes.default.svc")
    k8s_timeout_seconds: Annotated[float, Field(gt=0, le=10)] = 3
    k8s_token_path: Path = Path("/var/run/secrets/kubernetes.io/serviceaccount/token")
    k8s_ca_path: Path = Path("/var/run/secrets/kubernetes.io/serviceaccount/ca.crt")

    # Transport protection and limits
    allowed_hosts: Annotated[list[str], Field(min_length=1)] = ["localhost:*", "127.0.0.1:*"]
    allowed_origins: list[str] = []
    max_request_bytes: Annotated[int, Field(ge=1024, le=4 * 1024 * 1024)] = 1024 * 1024
    max_sessions: Annotated[int, Field(ge=1, le=1000)] = 50

    @field_validator("allowed_origins")
    @classmethod
    def _origins_are_scheme_host_port(cls, value: list[str]) -> list[str]:
        for origin in value:
            if not _ORIGIN_PATTERN.match(origin):
                raise ValueError("each origin must look like scheme://host[:port]")
        return value

    @field_validator("api_token", mode="before")
    @classmethod
    def _empty_token_is_unset(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("k8s_api_url")
    @classmethod
    def _k8s_api_is_https(cls, value: AnyHttpUrl) -> AnyHttpUrl:
        if value.scheme != "https":
            raise ValueError("must use https")
        return value

    # Cross-field errors have no field location, so each message starts with "<field>: "; the CLI uses
    # that prefix to name the setting at fault (FR-011).
    @model_validator(mode="after")
    def _auth_rules(self) -> Self:
        if self.api_token is not None:
            if not self.auth_disabled:
                raise ValueError("api_token: allowed only with MCP_AUTH_DISABLED=true (local development)")
            if not _is_header_safe(self.api_token.get_secret_value()):
                raise ValueError("api_token: must be 1 to 8192 characters, with no spaces or control characters")
        if self.auth_disabled:
            if self.host not in LOOPBACK_HOSTS and not self.local_container:
                raise ValueError(
                    "auth_disabled: allowed only when MCP_HOST is a loopback address (127.0.0.1, localhost or ::1)"
                    " or with MCP_LOCAL_CONTAINER=true"
                )
            return self

        if not self.allowed_service_account:
            raise ValueError("allowed_service_account: required when auth is on")
        if not SERVICE_ACCOUNT_PATTERN.match(self.allowed_service_account):
            raise ValueError("allowed_service_account: must look like system:serviceaccount:<namespace>:<name>")
        if not self.token_audience.strip():
            raise ValueError("token_audience: must not be empty when auth is on")
        if not self.k8s_token_path.is_file():
            raise ValueError("k8s_token_path: file not found (the server's service-account token)")
        if not self.k8s_ca_path.is_file():
            raise ValueError("k8s_ca_path: file not found (the cluster CA certificate)")
        return self

    @property
    def auth_enabled(self) -> bool:
        return not self.auth_disabled


def _is_header_safe(value: str) -> bool:
    """Same rule as a per-call credential: fits in an Authorization header as is."""
    if not value or len(value) > 8192:
        return False
    return not any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value)
