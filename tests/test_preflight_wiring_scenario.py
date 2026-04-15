# tests/test_preflight_wiring_scenario.py
"""Structural checks that scenario optimize endpoint calls preflight.

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(1)
"""
from __future__ import annotations

import inspect

from app.routers import optimization as opt_module


def test_scenario_optimize_calls_run_preflight():
    """start_scenario_optimization must call run_preflight.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    source = inspect.getsource(opt_module.start_scenario_optimization)
    assert "run_preflight" in source


def test_scenario_optimize_returns_error_fragment_on_htmx():
    """start_scenario_optimization must return error fragment for HTMX requests.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    source = inspect.getsource(opt_module.start_scenario_optimization)
    assert "optimization_error.html" in source
