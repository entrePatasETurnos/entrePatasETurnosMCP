"""Spec 004 FR-015/FR-017, SC-007: one log line per call with ok|refused|unavailable|error, and no secrets."""

import logging
from typing import Any

import httpx
import pytest

from tests.conftest import OWNER_TOKEN, FakeApi, call_tool

pytestmark = pytest.mark.anyio

LOGGER = "entrepataseturnos_mcp.tools"


@pytest.mark.parametrize(
    ("answer", "token", "outcome"),
    [
        ((200, {"items": []}), OWNER_TOKEN, "ok"),
        ((400, {"error": "invalid_request"}), OWNER_TOKEN, "refused"),
        ((403, {"error": "forbidden"}), OWNER_TOKEN, "refused"),
        ((409, {"error": "conflict"}), OWNER_TOKEN, "refused"),
        ((200, {}), None, "refused"),
        ((503, {}), OWNER_TOKEN, "unavailable"),
        (httpx.ConnectError("down"), OWNER_TOKEN, "unavailable"),
        ((500, {}), OWNER_TOKEN, "error"),
    ],
    ids=["ok", "invalid", "forbidden", "conflict", "no-credential", "503", "connect-error", "500"],
)
async def test_outcome_values(
    patu: Any, fake_api: FakeApi, caplog: pytest.LogCaptureFixture, answer: Any, token: str | None, outcome: str
) -> None:
    fake_api.answer(answer)
    with caplog.at_level(logging.INFO, logger=LOGGER):
        await call_tool(patu, "pets_list", {}, token=token)

    lines = [r.getMessage() for r in caplog.records if r.name == LOGGER]
    assert len(lines) == 1
    assert lines[0].startswith(f"tool=pets_list outcome={outcome} duration_ms=")
    assert lines[0].endswith("client=-")


async def test_schema_rejection_logs_error(patu: Any, fake_api: FakeApi, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger=LOGGER):
        result = await call_tool(patu, "pets_list", {"size": 0}, token=OWNER_TOKEN)
    assert result.is_error is True
    assert fake_api.requests == []
    assert "tool=pets_list outcome=error" in caplog.text


async def test_hello_keeps_its_outcomes(patu: Any, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger=LOGGER):
        await call_tool(patu, "hello", {"name": "Ana"})
        await call_tool(patu, "hello", {"name": ""})
    assert "tool=hello outcome=ok" in caplog.text
    assert "tool=hello outcome=error" in caplog.text


async def test_no_secret_reaches_the_logs(patu: Any, fake_api: FakeApi, caplog: pytest.LogCaptureFixture) -> None:
    """Tokens, photo data, CPF numbers and names in requests or answers never appear in any log record."""
    token = "eyJSECRET-TOKEN.payload.sig"
    photo = "data:image/png;base64,U0VDUkVULVBIT1RPLURBVEE="
    cpf = "123.456.789-09"
    fake_api.answer(
        (201, {"id": 1, "data": photo}),
        (409, {"error": "capacity", "message": f"cpf {cpf}", "petIds": [1]}),
        (200, {"id": 7, "name": "Nome Secreto", "cpf": cpf}),
        httpx.ConnectError(f"cannot reach with {token}"),
    )
    with caplog.at_level(logging.DEBUG):
        await call_tool(patu, "pets_photo_add", {"pet_id": 1, "data": photo}, token=token)
        await call_tool(
            patu,
            "stays_create",
            {"pet_ids": [1], "check_in": "2026-12-20T10:00:00-03:00", "check_out": "2026-12-22T10:00:00-03:00"},
            token=token,
        )
        await call_tool(patu, "accounts_edit", {"user_id": 7, "name": "Nome Secreto"}, token=token)
        await call_tool(patu, "profile_me", {}, token=token)

    logged = "\n".join(record.getMessage() for record in caplog.records)
    for secret in (token, "SECRET-TOKEN", "U0VDUkVULVBIT1RPLURBVEE", cpf, "Nome Secreto"):
        assert secret not in logged
