"""Ground-of-truth: compute_baseline_geometry vs refcode v2 total_electrode_area_distribution_func.

These tests verify our ported electrode area formula is faithful to Roberto's v2.
Run with: pytest tests/ground_of_truth/test_electrode_area_v2.py -m ground_of_truth
"""
from __future__ import annotations

import math
import sys

import pytest

pytestmark = pytest.mark.ground_of_truth

_V2_PATH = "/app/refcode_v2"


def _v2_func():
    if _V2_PATH not in sys.path:
        sys.path.insert(0, _V2_PATH)
    from modules.total_electrode_area_distribution import total_electrode_area_distribution_func
    return total_electrode_area_distribution_func


from app.engine.geometry.electrode_area import compute_baseline_geometry

_POWER_LEVELS_KW = [
    100.0, 500.0, 1_000.0, 3_500.0, 5_000.0, 10_000.0,
    25_000.0, 50_000.0, 100_000.0, 200_000.0, 350_000.0, 500_000.0,
]
_KEY_MAP = {
    "max_power_kW": "max_power_kW",
    "stack_power_kW": "stack_power_kW",
    "n_trains": "n_trains",
    "n_stacks_per_train": "n_stacks_per_train",
    "n_cells_per_stack": "n_cells_per_stack",
    "electrode_area_per_cell_cm2": "electrode_area_per_cell_cm2",
}


def _compare(our: dict, v2: dict, p_kw: float) -> None:
    for key in _KEY_MAP:
        ov, rv = our[key], v2[key]
        if isinstance(ov, float) and isinstance(rv, float):
            assert math.isclose(float(ov), float(rv), rel_tol=1e-9, abs_tol=1e-15), (
                f"power={p_kw} key={key}: ours={ov} v2={rv}"
            )
        else:
            assert ov == rv, f"power={p_kw} key={key}: ours={ov} v2={rv}"


@pytest.mark.parametrize("p_kw", _POWER_LEVELS_KW)
def test_electrode_area_matches_v2_default_params(p_kw: float) -> None:
    """Our compute_baseline_geometry matches v2 at default params (modular_stack_unit=50).

    Cyclomatic complexity: 1. Algorithmic complexity: O(1).
    """
    f = _v2_func()
    our = compute_baseline_geometry(p_kw)
    ref = f(p_kw)
    _compare(our, ref, p_kw)


@pytest.mark.parametrize("p_kw", [3_500.0, 50_000.0, 350_000.0])
def test_electrode_area_matches_v2_custom_max_cells(p_kw: float) -> None:
    """Our compute_baseline_geometry matches v2 with max_cells_per_stack=200.

    Cyclomatic complexity: 1. Algorithmic complexity: O(1).
    """
    f = _v2_func()
    our = compute_baseline_geometry(p_kw, max_cells_per_stack=200)
    ref = f(p_kw, max_cells_per_stack=200)
    _compare(our, ref, p_kw)


@pytest.mark.parametrize("p_kw", [3_500.0, 50_000.0, 350_000.0])
def test_electrode_area_matches_v2_custom_modular_unit(p_kw: float) -> None:
    """Our compute_baseline_geometry matches v2 with modular_stack_unit=25.

    Cyclomatic complexity: 1. Algorithmic complexity: O(1).
    """
    f = _v2_func()
    our = compute_baseline_geometry(p_kw, modular_stack_unit=25)
    ref = f(p_kw, modular_stack_unit=25)
    _compare(our, ref, p_kw)


@pytest.mark.parametrize("p_kw", [10_000.0, 100_000.0])
def test_electrode_area_matches_v2_high_power_density(p_kw: float) -> None:
    """Our formula matches v2 at higher nominal power density (5 W/cm2).

    Cyclomatic complexity: 1. Algorithmic complexity: O(1).
    """
    f = _v2_func()
    our = compute_baseline_geometry(p_kw, nominal_power_density_w_per_cm2=5.0)
    ref = f(p_kw, nominal_power_density_W_per_cm2=5.0)
    _compare(our, ref, p_kw)
