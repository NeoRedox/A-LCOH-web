"""Structural tests for the GET /health/optimization endpoint.

These tests verify that the router module and route registration are correct
without requiring a live database connection.

Cyclomatic complexity: each test=1
Algorithmic complexity: O(1)
"""
from __future__ import annotations


def test_health_router_exists() -> None:
    """The health router module exports a non-None APIRouter instance.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.routers.health import router

    assert router is not None


def test_health_route_registered() -> None:
    """The /health/optimization path is registered in the FastAPI app.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.main import app

    routes = [r.path for r in app.routes]
    assert "/health/optimization" in routes
