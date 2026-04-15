# tests/test_optimization_caps.py
"""Tests for optimization cap validation helpers.

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(1)
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.routers.optimization import _check_cases_cap


def test_check_cases_cap_passes_under_cap():
    """No exception when total_cases <= hard_cap.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    _check_cases_cap(total_cases=999, hard_cap=1000, redirect_path="/test")
    _check_cases_cap(total_cases=1000, hard_cap=1000, redirect_path="/test")


def test_check_cases_cap_raises_over_cap():
    """HTTPException raised when total_cases > hard_cap.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    with pytest.raises(HTTPException) as exc_info:
        _check_cases_cap(total_cases=1001, hard_cap=1000, redirect_path="/test")
    assert exc_info.value.status_code == 422
    assert "too_many_cases" in str(exc_info.value.detail)


def test_check_cases_cap_includes_total_and_max():
    """HTTPException detail includes total and max values.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    with pytest.raises(HTTPException) as exc_info:
        _check_cases_cap(total_cases=1500, hard_cap=1000, redirect_path="/scenarios/x")
    detail = exc_info.value.detail
    assert detail["total"] == 1500
    assert detail["max"] == 1000


def test_optimization_router_has_cap_validation_imported():
    """The optimization router imports get_settings for cap validation.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    import inspect
    from app.routers import optimization
    source = inspect.getsource(optimization)
    assert "max_cases_per_scenario" in source
    assert "max_cases_per_session" in source
