"""Tests for lowered mesh defaults.

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1)
"""
from __future__ import annotations
import pytest


def test_mesh_defaults_reduced():
    """Mesh defaults are set to safe lower values."""
    from app.config import get_settings
    s = get_settings()
    assert s.mesh_pressure_points_default == 5
    assert s.mesh_geometry_points_default == 7
    assert s.mesh_membrane_candidates_default == 4
