"""Golden tests for app.engine.geometry.electrode_area.

Locks Roberto's sqrt formula (commit de72567, 2026-05) to known outputs at
three representative scales. If Roberto changes the formula upstream again,
these tests fail and force an explicit review.

Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import math

import pytest

from app.engine.geometry.electrode_area import compute_baseline_geometry


def test_baseline_geometry_350_megawatts_matches_golden_snapshot() -> None:
    """350 MW (post-scale-up target) reproduces Roberto's reference output.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    result = compute_baseline_geometry(350_000.0)

    assert result["max_power_kW"] == 350_000.0
    assert math.isclose(result["stack_power_kW"], 1360.6983501129116, rel_tol=1e-9)
    assert result["n_trains"] == 6
    assert result["n_stacks_per_train"] == 43.0
    assert result["n_cells_per_stack"] == 197
    assert result["electrode_area_per_cell_cm2"] == 1968


def test_baseline_geometry_3p5_megawatts_matches_golden_snapshot() -> None:
    """3.5 MW (pre-scale-up) reproduces Roberto's reference output.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    result = compute_baseline_geometry(3_500.0)

    assert result["max_power_kW"] == 3_500.0
    assert math.isclose(result["stack_power_kW"], 136.06983501129116, rel_tol=1e-9)
    assert result["n_trains"] == 1
    assert result["n_stacks_per_train"] == 26.0
    assert result["n_cells_per_stack"] == 62
    assert result["electrode_area_per_cell_cm2"] == 620


def test_baseline_geometry_1_megawatt_matches_golden_snapshot() -> None:
    """1 MW (small-plant edge) reproduces Roberto's reference output.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    result = compute_baseline_geometry(1_000.0)

    assert result["n_trains"] == 1
    assert result["n_stacks_per_train"] == 14.0
    assert result["n_cells_per_stack"] == 45
    assert result["electrode_area_per_cell_cm2"] == 451


def test_baseline_geometry_caps_n_cells_at_max_cells_per_stack() -> None:
    """Cap is enforced: n_cells_per_stack never exceeds max_cells_per_stack.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    result = compute_baseline_geometry(
        350_000.0, max_cells_per_stack=100
    )
    assert result["n_cells_per_stack"] <= 100


@pytest.mark.parametrize("p_kw", [500.0, 5_000.0, 50_000.0, 500_000.0])
def test_baseline_geometry_outputs_are_positive_for_realistic_inputs(p_kw: float) -> None:
    """Sanity: every output is strictly positive across the realistic range.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    result = compute_baseline_geometry(p_kw)
    assert result["stack_power_kW"] > 0
    assert result["n_trains"] >= 1
    assert result["n_stacks_per_train"] >= 1
    assert result["n_cells_per_stack"] >= 1
    assert result["electrode_area_per_cell_cm2"] >= 1
