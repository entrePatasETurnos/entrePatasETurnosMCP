"""Spec 003 FR-005: the server's routes are exactly ALLOWED_PATHS, so a new endpoint fails CI by name."""

from collections import Counter

import pytest
from starlette.applications import Starlette
from starlette.routing import Route

from entrepataseturnos_mcp.app import ALLOWED_PATHS, HEALTHZ_PATH, build_app
from entrepataseturnos_mcp.auth import K8sTokenReviewVerifier
from entrepataseturnos_mcp.settings import Settings
from tests.conftest import FakeTokenReview


def route_paths(app: Starlette) -> list[str]:
    """Every path the app routes. Mounts, hosts and other route types could hide a whole sub-app: refused."""
    paths: list[str] = []
    for route in app.router.routes:
        if type(route) is not Route:
            raise AssertionError(
                f"forbidden route type {type(route).__name__} at {getattr(route, 'path', '?')}: "
                "only plain routes are allowed (spec 003 FR-005)"
            )
        paths.append(route.path)
    return paths


def assert_only_allowed(app: Starlette) -> None:
    found = route_paths(app)
    extra = set(found) - set(ALLOWED_PATHS)
    missing = set(ALLOWED_PATHS) - set(found)
    assert not extra and not missing, (
        f"unexpected HTTP paths {sorted(extra)}; missing {sorted(missing)}; only {ALLOWED_PATHS} are allowed (spec 003)"
    )


@pytest.fixture
def auth_app(auth_settings: Settings, fake_token_review: FakeTokenReview) -> Starlette:
    verifier = K8sTokenReviewVerifier(auth_settings, http_client=fake_token_review.client())
    return build_app(auth_settings, verifier=verifier)


@pytest.fixture(params=["dev", "auth"])
def any_app(request: pytest.FixtureRequest) -> Starlette:
    """The app in both modes: local development (auth off) and cluster (auth on)."""
    name = "dev_app" if request.param == "dev" else "auth_app"
    app: Starlette = request.getfixturevalue(name)
    return app


def test_allowed_paths_is_exactly_mcp_and_healthz() -> None:
    # Changing the set is a spec change first (spec 003), and a visible diff here second.
    assert ALLOWED_PATHS == ("/mcp", "/healthz")


def test_routes_match_allowed_set(any_app: Starlette) -> None:
    assert_only_allowed(any_app)


def test_no_duplicate_paths(any_app: Starlette) -> None:
    duplicates = [path for path, count in Counter(route_paths(any_app)).items() if count > 1]
    assert not duplicates, f"paths routed more than once: {duplicates}"


def test_trailing_slash_redirect_is_off(any_app: Starlette) -> None:
    assert any_app.router.redirect_slashes is False


def test_healthz_is_get_only(any_app: Starlette) -> None:
    (healthz,) = [r for r in any_app.router.routes if isinstance(r, Route) and r.path == HEALTHZ_PATH]
    assert healthz.methods == {"GET"}
