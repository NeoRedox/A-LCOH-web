# tests/test_active_optimization_banner.py
"""Structural test for the active optimization banner endpoint.

Verifies the endpoint is importable and that the banner template exists.

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

import os


def test_active_banner_module_importable() -> None:
    """The banner endpoint is importable and accessible."""
    from app.routers.optimization import active_banner_partial
    assert callable(active_banner_partial)


def test_active_banner_template_exists() -> None:
    """The banner template file exists in the expected location."""
    template_path = os.path.join(
        os.path.dirname(__file__),
        "..",
        "app",
        "templates",
        "components",
        "active_optimization_banner.html",
    )
    assert os.path.isfile(os.path.normpath(template_path)), (
        "active_optimization_banner.html template not found"
    )
