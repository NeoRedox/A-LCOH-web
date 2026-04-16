# tests/test_optimization_caps.py
"""Tests for optimization cap validation in the optimization router.

Cap validation is delegated to run_preflight; this file verifies the router
wires it correctly on both optimization endpoints.

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(1)
"""
from __future__ import annotations


def test_optimization_router_has_preflight_cap_validation():
    """The optimization router uses run_preflight (which validates caps) on both endpoints.

    Cap validation is now delegated to run_preflight rather than a standalone
    _check_cases_cap helper.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    import inspect
    from app.routers import optimization
    source = inspect.getsource(optimization.start_scenario_optimization)
    assert "run_preflight" in source
    source_session = inspect.getsource(optimization.start_session_optimization)
    assert "run_preflight" in source_session
