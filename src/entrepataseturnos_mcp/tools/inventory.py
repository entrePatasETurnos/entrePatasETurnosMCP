"""The 48 API operations Patu exposes, one tool each (spec 004 FR-001/FR-010/FR-018, contracts/mcp-tools.md).

Adding, removing or renaming a tool means changing this table on purpose; the inventory test compares it
with the registered tools. Markers here are the ones the tools publish (FR-014).
"""

from dataclasses import dataclass
from typing import Literal

Area = Literal["platform", "profile", "services", "pets", "stays", "baths", "events", "memories", "accounts", "roles"]
Who = Literal["anyone", "own", "admin"]
Method = Literal["GET", "POST", "PUT", "PATCH", "DELETE"]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    method: Method
    path: str
    area: Area
    who: Who
    read_only: bool = False
    destructive: bool = False
    idempotent: bool = False
    needs_credential: bool = True


def _ro(name: str, path: str, area: Area, who: Who, method: Method = "GET") -> ToolSpec:
    return ToolSpec(name, method, path, area, who, read_only=True, idempotent=True)


_STAYS = "/v1/accommodation-bookings"
_BATHS = "/v1/bath-appointments"
_MEMORIES = "/v1/memories"

INVENTORY: tuple[ToolSpec, ...] = (
    # platform, profile
    ToolSpec(
        "info_get", "GET", "/v1/info", "platform", "anyone", read_only=True, idempotent=True, needs_credential=False
    ),
    _ro("profile_me", "/v1/users/me", "profile", "own"),
    # services
    ToolSpec(
        "services_list",
        "GET",
        "/v1/services",
        "services",
        "anyone",
        read_only=True,
        idempotent=True,
        needs_credential=False,
    ),
    # pets
    _ro("pets_list", "/v1/pets", "pets", "own"),
    _ro("pets_list_all", "/v1/pets/all", "pets", "own"),
    ToolSpec("pets_register", "POST", "/v1/pets", "pets", "own"),
    _ro("pets_get", "/v1/pets/{pet_id}", "pets", "own"),
    ToolSpec("pets_update", "PUT", "/v1/pets/{pet_id}", "pets", "own", idempotent=True),
    ToolSpec("pets_remove", "DELETE", "/v1/pets/{pet_id}", "pets", "own", destructive=True, idempotent=True),
    ToolSpec("pets_photo_add", "POST", "/v1/pets/{pet_id}/photos", "pets", "own"),
    _ro("pets_photo_get", "/v1/pets/{pet_id}/photos/{photo_id}", "pets", "own"),
    ToolSpec(
        "pets_photo_remove",
        "DELETE",
        "/v1/pets/{pet_id}/photos/{photo_id}",
        "pets",
        "own",
        destructive=True,
        idempotent=True,
    ),
    _ro("pets_search", "/v1/pets/search", "pets", "admin", method="POST"),
    # stays
    ToolSpec("stays_create", "POST", _STAYS, "stays", "own"),
    _ro("stays_get", _STAYS + "/{id}", "stays", "own"),
    ToolSpec("stays_update", "PUT", _STAYS + "/{id}", "stays", "own", idempotent=True),
    ToolSpec("stays_delete", "DELETE", _STAYS + "/{id}", "stays", "own", destructive=True, idempotent=True),
    _ro("stays_list_mine", _STAYS + "/me", "stays", "own"),
    _ro("stays_list_all", _STAYS, "stays", "admin"),
    _ro("stays_availability", _STAYS + "/availability", "stays", "own"),
    _ro("stays_free_dates", _STAYS + "/free-dates", "stays", "own"),
    _ro("stays_check_in_times", _STAYS + "/check-in-times", "stays", "own"),
    _ro("stays_check_out_times", _STAYS + "/check-out-times", "stays", "own"),
    ToolSpec("stays_cancel", "PUT", _STAYS + "/{id}/cancel", "stays", "own", destructive=True),
    ToolSpec("stays_approve", "PUT", _STAYS + "/{id}/approve", "stays", "admin"),
    ToolSpec("stays_deny", "PUT", _STAYS + "/{id}/deny", "stays", "admin", destructive=True),
    ToolSpec("stays_complete", "PUT", _STAYS + "/{id}/complete", "stays", "admin"),
    # baths
    ToolSpec("baths_create", "POST", _BATHS, "baths", "own"),
    _ro("baths_get", _BATHS + "/{id}", "baths", "own"),
    ToolSpec("baths_update", "PUT", _BATHS + "/{id}", "baths", "own", idempotent=True),
    ToolSpec("baths_delete", "DELETE", _BATHS + "/{id}", "baths", "own", destructive=True, idempotent=True),
    _ro("baths_list_mine", _BATHS + "/me", "baths", "own"),
    _ro("baths_list_all", _BATHS, "baths", "admin"),
    _ro("baths_availability", _BATHS + "/availability", "baths", "own"),
    ToolSpec("baths_approve", "PUT", _BATHS + "/{id}/approve", "baths", "admin"),
    ToolSpec("baths_deny", "PUT", _BATHS + "/{id}/deny", "baths", "admin", destructive=True),
    ToolSpec("baths_complete", "PUT", _BATHS + "/{id}/complete", "baths", "admin"),
    # events
    _ro("events_day", "/v1/events", "events", "admin"),
    # memories
    _ro("memories_list_mine", _MEMORIES, "memories", "own"),
    ToolSpec("memory_save", "POST", _MEMORIES, "memories", "own"),
    ToolSpec("memory_update", "PUT", _MEMORIES + "/{id}", "memories", "own", idempotent=True),
    ToolSpec("memory_delete", "DELETE", _MEMORIES + "/{id}", "memories", "own", destructive=True, idempotent=True),
    # accounts, roles
    _ro("accounts_list", "/v1/users", "accounts", "admin"),
    _ro("accounts_get", "/v1/users/{user_id}", "accounts", "admin"),
    ToolSpec("accounts_edit", "PATCH", "/v1/users/{user_id}", "accounts", "admin", destructive=True, idempotent=True),
    _ro("accounts_registration_get", "/v1/users/{user_id}/registration", "accounts", "admin"),
    ToolSpec("roles_change", "PUT", "/v1/users/{user_id}/role", "roles", "admin", destructive=True, idempotent=True),
    _ro("roles_change_get", "/v1/role-changes/{role_change_id}", "roles", "admin"),
)

BY_NAME: dict[str, ToolSpec] = {spec.name: spec for spec in INVENTORY}

# Out of scope (FR-010): sign-in and sessions, self-registration and email verification, push devices.
EXCLUDED_PATH_PREFIXES: tuple[str, ...] = (
    "/v1/auth/",
    "/v1/users/verify-email",
    "/v1/users/resend-verification",
    "/v1/users/me/push-devices",
)
