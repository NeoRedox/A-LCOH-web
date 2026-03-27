"""Structural tests for admin tier CRUD routes.

Verifies that the expected routes exist in the admin router with the correct
HTTP methods. Full behavioral tests would require a live DB and are deferred
per project precedent for UI routes.

# Cyclomatic complexity: 1 (module level)
# Algorithmic complexity: O(1)
"""
from __future__ import annotations


def test_admin_router_has_tiers_list_route() -> None:
    """Verify GET /admin/tiers route exists in the admin router.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.routers.admin import router

    routes = {(r.path, method) for r in router.routes for method in getattr(r, "methods", [])}
    assert ("/admin/tiers", "GET") in routes, (
        "Expected GET /admin/tiers route in admin router"
    )


def test_admin_router_has_tier_new_get_route() -> None:
    """Verify GET /admin/tiers/new route exists in the admin router.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.routers.admin import router

    routes = {(r.path, method) for r in router.routes for method in getattr(r, "methods", [])}
    assert ("/admin/tiers/new", "GET") in routes, (
        "Expected GET /admin/tiers/new route in admin router"
    )


def test_admin_router_has_tier_new_post_route() -> None:
    """Verify POST /admin/tiers/new route exists in the admin router.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.routers.admin import router

    routes = {(r.path, method) for r in router.routes for method in getattr(r, "methods", [])}
    assert ("/admin/tiers/new", "POST") in routes, (
        "Expected POST /admin/tiers/new route in admin router"
    )


def test_admin_router_has_tier_edit_get_route() -> None:
    """Verify GET /admin/tiers/{tier_id}/edit route exists in the admin router.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.routers.admin import router

    routes = {(r.path, method) for r in router.routes for method in getattr(r, "methods", [])}
    assert ("/admin/tiers/{tier_id}/edit", "GET") in routes, (
        "Expected GET /admin/tiers/{tier_id}/edit route in admin router"
    )


def test_admin_router_has_tier_edit_post_route() -> None:
    """Verify POST /admin/tiers/{tier_id}/edit route exists in the admin router.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.routers.admin import router

    routes = {(r.path, method) for r in router.routes for method in getattr(r, "methods", [])}
    assert ("/admin/tiers/{tier_id}/edit", "POST") in routes, (
        "Expected POST /admin/tiers/{tier_id}/edit route in admin router"
    )
