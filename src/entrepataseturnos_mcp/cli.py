"""Entrypoint: `entrepataseturnos-mcp` (container CMD) and `python -m entrepataseturnos_mcp`.

Exit codes (contracts/configuration.md): 0 clean stop (SIGTERM/SIGINT), 1 cannot listen, 2 bad settings.
"""

import logging
import signal
import sys
from types import FrameType
from typing import NoReturn

import uvicorn
from pydantic import ValidationError

from entrepataseturnos_mcp.app import build_app
from entrepataseturnos_mcp.log_config import configure_logging
from entrepataseturnos_mcp.settings import Settings

logger = logging.getLogger("entrepataseturnos_mcp")

GRACEFUL_SHUTDOWN_SECONDS = 8
EXIT_CANNOT_LISTEN = 1
EXIT_BAD_SETTINGS = 2
_UVICORN_STARTUP_FAILURE = 3

_FIELDS = tuple(Settings.model_fields)


def _setting_name(error: dict[str, object]) -> str:
    """MCP_<FIELD> for an error; cross-field errors carry the field as a "<field>: " message prefix."""
    loc = error.get("loc") or ()
    if isinstance(loc, tuple) and loc:
        return f"MCP_{str(loc[0]).upper()}"
    message = str(error.get("msg", ""))
    for field in _FIELDS:
        if f"{field}:" in message:
            return f"MCP_{field.upper()}"
    return "MCP_*"


def _reason(error: dict[str, object]) -> str:
    message = str(error.get("msg", "invalid value"))
    return message.removeprefix("Value error, ")


def load_settings() -> Settings:
    """Settings, or exit 2 with one line per bad setting. Input values are never printed (FR-011)."""
    try:
        return Settings()
    except ValidationError as exc:
        for error in exc.errors(include_input=False, include_context=False, include_url=False):
            print(f"invalid setting {_setting_name(dict(error))}: {_reason(dict(error))}", file=sys.stderr)
        sys.exit(EXIT_BAD_SETTINGS)


def _exit_cleanly(_sig: int, _frame: FrameType | None) -> NoReturn:
    sys.exit(0)


def main() -> None:
    settings = load_settings()
    configure_logging(settings.log_level)

    if settings.auth_enabled:
        logger.info(
            "starting host=%s port=%d auth=on audience=%s allowed=%s",
            settings.host,
            settings.port,
            settings.token_audience,
            settings.allowed_service_account,
        )
    else:
        logger.info(
            "starting host=%s port=%d auth=off local_container=%s api_token=%s",
            settings.host,
            settings.port,
            settings.local_container,
            "set" if settings.api_token is not None else "unset",
        )
        logger.warning("auth disabled: local development only")

    app = build_app(settings)
    config = uvicorn.Config(
        app,
        host=settings.host,
        port=settings.port,
        log_config=None,
        log_level=settings.log_level.lower(),
        server_header=False,
        proxy_headers=False,
        timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_SECONDS,
    )

    # uvicorn shuts down gracefully, restores these handlers and re-raises the signal: exit 0 then.
    signal.signal(signal.SIGTERM, _exit_cleanly)
    signal.signal(signal.SIGINT, _exit_cleanly)

    try:
        uvicorn.Server(config).run()
    except SystemExit as exc:
        if exc.code == _UVICORN_STARTUP_FAILURE:
            logger.error("cannot listen on %s:%d (port already in use?)", settings.host, settings.port)
            sys.exit(EXIT_CANNOT_LISTEN)
        raise
