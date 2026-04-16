# tests/test_optimization_lock_and_cancel.py
"""Tests for cancel endpoint routing and active-banner route.

User-lock preflight validation is now handled by run_preflight (not a standalone
_check_user_lock helper). These tests verify the cancel and active-banner routes
are wired correctly in the router.

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(1)
"""
from __future__ import annotations


def test_optimization_router_has_cancel_active_route():
    """POST /optimization/cancel-active route exists in optimization router.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.routers.optimization import router

    routes = {
        (r.path, method)
        for r in router.routes
        for method in getattr(r, "methods", [])
    }
    assert ("/optimization/cancel-active", "POST") in routes


def test_optimization_router_has_active_banner_route():
    """GET /optimization/active-banner route exists in optimization router.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.routers.optimization import router

    routes = {
        (r.path, method)
        for r in router.routes
        for method in getattr(r, "methods", [])
    }
    assert ("/optimization/active-banner", "GET") in routes
