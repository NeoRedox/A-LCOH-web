"""Structural/import tests for deletion router.

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1)
"""
from __future__ import annotations
import pytest


def test_deletion_router_importable():
    """app.routers.deletion is importable."""
    from app.routers import deletion
    assert hasattr(deletion, "router")


def test_deletion_router_has_expected_routes():
    """Router registers expected path patterns."""
    from app.routers.deletion import router
    routes = [r.path for r in router.routes]
    assert any("delete-confirm" in p for p in routes)
    assert any("delete" in p for p in routes)
