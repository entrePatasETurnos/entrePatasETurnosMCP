"""Spec 004 FR-010/FR-013/FR-014/FR-018, SC-001/SC-005: the tool set is exactly the documented catalogue.

A tool added, removed or renamed without updating `tools/inventory.py` (and the contract) fails here by name.
"""

import re
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from entrepataseturnos_mcp.tools.inventory import EXCLUDED_PATH_PREFIXES, INVENTORY

pytestmark = pytest.mark.anyio

CONTRACT = Path(__file__).resolve().parents[2] / "specs" / "004-api-tools" / "contracts" / "mcp-tools.md"
EXPECTED_PER_AREA = {
    "platform": 1,
    "profile": 1,
    "services": 1,
    "pets": 10,
    "stays": 14,
    "baths": 10,
    "events": 1,
    "memories": 4,
    "accounts": 4,
    "roles": 2,
}
WHO_SUFFIXES = ("(owner or administrator)", "(administrator only)", "(anyone)")
FORBIDDEN_INPUTS = {"token", "password", "refresh_token", "id_token", "authorization", "api_token", "credential"}


def test_inventory_has_48_operations_per_area() -> None:
    assert len(INVENTORY) == 48
    assert Counter(spec.area for spec in INVENTORY) == EXPECTED_PER_AREA


def test_names_are_unique_snake_case() -> None:
    names = [spec.name for spec in INVENTORY]
    assert len(set(names)) == len(names)
    for name in names:
        assert re.fullmatch(r"[a-z]+(_[a-z]+)+", name), name


def test_each_api_operation_has_one_tool() -> None:
    operations = Counter((spec.method, spec.path) for spec in INVENTORY)
    assert [op for op, count in operations.items() if count > 1] == []


def test_out_of_scope_operations_have_no_tool() -> None:
    for spec in INVENTORY:
        assert spec.path.startswith("/v1/"), spec.name
        assert not spec.path.startswith(EXCLUDED_PATH_PREFIXES), spec.name
        assert (spec.method, spec.path) != ("POST", "/v1/users"), spec.name


def test_markers_are_consistent() -> None:
    for spec in INVENTORY:
        assert not (spec.read_only and spec.destructive), spec.name
        if spec.read_only:
            assert spec.idempotent, spec.name
    assert [spec.name for spec in INVENTORY if not spec.needs_credential] == ["info_get", "services_list"]


def test_inventory_matches_the_contract_table() -> None:
    """Every inventory row appears in contracts/mcp-tools.md with the same method, path and who."""
    contract = CONTRACT.read_text(encoding="utf-8")
    who = {"anyone": "Anyone", "own": "Own", "admin": "Admin"}
    for spec in INVENTORY:
        row = next((line for line in contract.splitlines() if line.startswith(f"| `{spec.name}` |")), None)
        assert row is not None, f"{spec.name} missing from {CONTRACT.name}"
        cells = [cell.strip() for cell in row.strip("|").split("|")]
        api_path = spec.path if spec.name != "events_day" else "/v1/events?date="
        assert cells[1] == f"{spec.method} `{api_path}`", spec.name
        assert cells[2] == who[spec.who], spec.name
        markers = cells[3].split()
        assert ("RO" in markers) == spec.read_only, spec.name
        assert ("D" in markers) == spec.destructive, spec.name
        assert ("I" in markers) == spec.idempotent, spec.name


async def test_registered_tools_are_exactly_the_inventory_and_hello(patu: Any) -> None:
    registered = {tool.name for tool in await patu.list_tools()}
    expected = {spec.name for spec in INVENTORY} | {"hello"}
    assert registered == expected, (
        f"unexpected tools {sorted(registered - expected)}; missing {sorted(expected - registered)} "
        "(update tools/inventory.py and specs/004-api-tools/contracts/mcp-tools.md together)"
    )


async def test_published_markers_match_the_inventory(patu: Any) -> None:
    tools = {tool.name: tool for tool in await patu.list_tools()}
    for spec in INVENTORY:
        annotations = tools[spec.name].annotations
        assert annotations is not None, spec.name
        assert annotations.read_only_hint is spec.read_only, spec.name
        assert annotations.destructive_hint is spec.destructive, spec.name
        assert annotations.idempotent_hint is spec.idempotent, spec.name
        assert annotations.open_world_hint is False, spec.name
        assert annotations.title, spec.name


async def test_every_tool_is_described(patu: Any) -> None:
    for tool in await patu.list_tools():
        assert tool.description and tool.description.strip(), tool.name
        if tool.name != "hello":
            assert tool.description.endswith(WHO_SUFFIXES), tool.name
        for prop, schema in tool.input_schema.get("properties", {}).items():
            assert schema.get("description"), f"{tool.name}.{prop} has no description"
            assert prop.lower() not in FORBIDDEN_INPUTS, f"{tool.name} takes a credential-like input {prop}"
