"""Structural tests for billing UI routes (upgrade, success, cancel).

Verifies that the expected routes exist in the billing router with the correct
HTTP methods. Full behavioral tests would require a live DB and are deferred per
project precedent for UI routes.

# Cyclomatic complexity: 1 (module level)
# Algorithmic complexity: O(1)
"""
from __future__ import annotations


def test_billing_router_has_upgrade_get_route() -> None:
    """Verify GET /billing/upgrade route exists in the billing router.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.routers.billing import router

    routes = {(r.path, method) for r in router.routes for method in getattr(r, "methods", [])}
    assert ("/billing/upgrade", "GET") in routes, (
        "Expected GET /billing/upgrade route in billing router"
    )


def test_billing_router_has_upgrade_post_route() -> None:
    """Verify POST /billing/upgrade route exists in the billing router.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.routers.billing import router

    routes = {(r.path, method) for r in router.routes for method in getattr(r, "methods", [])}
    assert ("/billing/upgrade", "POST") in routes, (
        "Expected POST /billing/upgrade route in billing router"
    )


def test_billing_router_has_success_route() -> None:
    """Verify GET /billing/success route exists in the billing router.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.routers.billing import router

    routes = {(r.path, method) for r in router.routes for method in getattr(r, "methods", [])}
    assert ("/billing/success", "GET") in routes, (
        "Expected GET /billing/success route in billing router"
    )


def test_billing_router_has_cancel_route() -> None:
    """Verify GET /billing/cancel route exists in the billing router.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.routers.billing import router

    routes = {(r.path, method) for r in router.routes for method in getattr(r, "methods", [])}
    assert ("/billing/cancel", "GET") in routes, (
        "Expected GET /billing/cancel route in billing router"
    )
