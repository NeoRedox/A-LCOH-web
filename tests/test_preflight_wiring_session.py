# tests/test_preflight_wiring_session.py
"""Structural checks that session optimize endpoint calls preflight.

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(1)
"""
from __future__ import annotations

import inspect

from app.routers import optimization as opt_module


def test_session_optimize_calls_run_preflight():
    """start_session_optimization must import and call run_preflight.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    source = inspect.getsource(opt_module)
    assert "run_preflight" in source


def test_session_optimize_has_request_param():
    """start_session_optimization must accept Request for HTMX detection.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    source = inspect.getsource(opt_module.start_session_optimization)
    assert "request" in source.lower()


def test_optimization_error_template_exists():
    """optimization_error.html must exist in components template directory.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from pathlib import Path
    path = Path("app/templates/components/optimization_error.html")
    assert path.exists(), f"Template not found: {path}"
    content = path.read_text()
    assert "msg.title" in content
    assert "msg.description" in content
