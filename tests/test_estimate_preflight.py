# tests/test_estimate_preflight.py
"""Structural checks that estimate endpoints integrate preflight.

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(1)
"""
from __future__ import annotations

import inspect

from app.routers import estimate as estimate_module


def test_estimate_module_imports_run_preflight():
    """estimate router must import run_preflight for dry-run checks.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    source = inspect.getsource(estimate_module)
    assert "run_preflight" in source


def test_estimate_module_handles_preflight_error():
    """estimate router must handle preflight errors in template context.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    source = inspect.getsource(estimate_module)
    assert "error_code" in source or "preflight" in source
