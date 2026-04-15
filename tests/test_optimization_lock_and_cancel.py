# tests/test_optimization_lock_and_cancel.py
"""Tests for per-user lock check and cancel endpoint routing.

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(1)
"""
from __future__ import annotations

import pytest
import uuid
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi import HTTPException

from app.routers.optimization import _check_user_lock


async def test_check_user_lock_passes_when_no_active():
    """No exception when user has no active optimization.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    db = AsyncMock()
    user_id = uuid.uuid4()
    with patch(
        "app.routers.optimization.user_active_optimization",
        new_callable=AsyncMock,
        return_value=None,
    ):
        await _check_user_lock(db, user_id, context="scenario:x")


async def test_check_user_lock_raises_when_active():
    """HTTPException(409) raised when user has an active optimization.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    db = AsyncMock()
    user_id = uuid.uuid4()
    active_info = {
        "type": "scenario",
        "id": uuid.uuid4(),
        "parent_id": uuid.uuid4(),
        "label": "My Scenario",
        "progress": "50/308",
    }
    with patch(
        "app.routers.optimization.user_active_optimization",
        new_callable=AsyncMock,
        return_value=active_info,
    ):
        with pytest.raises(HTTPException) as exc_info:
            await _check_user_lock(db, user_id, context="scenario:y")
    assert exc_info.value.status_code == 409
    assert exc_info.value.detail["code"] == "optimization_in_progress"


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
