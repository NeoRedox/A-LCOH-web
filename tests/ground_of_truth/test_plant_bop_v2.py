"""Ground-of-truth: plant BOP functions vs refcode v2.

Since BOP_functions.py is identical between v1 and v2, these tests
also serve as structural regression guards.
Run with: pytest tests/ground_of_truth/test_plant_bop_v2.py -m ground_of_truth
"""
from __future__ import annotations

import math
import sys

import pytest

pytestmark = pytest.mark.ground_of_truth

_V1_PATH = "/app/base_refcode"  # BOP functions identical in v1 and v2

from app.engine.plant.bop_functions import (
    heat_generation_per_stack, hydrodynamic_flow_requirement_per_stack,
    compression_stage, multistage_comp, multistage_comp_power_only,
)
from app.engine.plant.bop_balances import BOP_balances, BOP_power_only


def _v1():
    for k in list(sys.modules):
        if k.startswith("modules"):
            del sys.modules[k]
    if _V1_PATH not in sys.path:
        sys.path.insert(0, _V1_PATH)
    import modules.BOP_functions as bf
    import modules.BOP_energy_and_mass_balances as bb
    return bf, bb


def _close(a, b): return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-15)


@pytest.mark.parametrize("cd", [0.0, 0.5, 1.0, 2.0])
def test_heat_generation_per_stack_matches_v2(cd: float) -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    bf, _ = _v1()
    kwargs = dict(current_density=cd, V_losses=0.3, number_of_cells_by_stack=80,
                  Area_of_electrode=1000.0, Temperature_inlet=60.0)
    ours = heat_generation_per_stack(**kwargs)
    ref = bf.heat_generation_per_stack(**kwargs)
    for i in range(5):
        assert _close(ours[i], ref[i]), f"cd={cd} element[{i}]: ours={ours[i]} ref={ref[i]}"


@pytest.mark.parametrize("cd", [0.5, 1.0, 1.5])
def test_hydrodynamic_flow_matches_v2(cd: float) -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    bf, _ = _v1()
    kwargs = dict(current_density=cd, number_of_cells_by_stack=80, Area_of_electrode=1000.0,
                  H2O_flow_stack_inlet=50.0, Operating_Temperature_C=60.0)
    ours = hydrodynamic_flow_requirement_per_stack(**kwargs)
    ref = bf.hydrodynamic_flow_requirement_per_stack(**kwargs)
    for i in range(5):
        assert _close(ours[i], ref[i]), f"cd={cd} element[{i}]"


@pytest.mark.parametrize("p_target", [30.0, 60.0, 80.0])
def test_multistage_comp_power_only_matches_v2(p_target: float) -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    bf, _ = _v1()
    kwargs = dict(Cathode_pressure_bar=30.0, Pressure_target_bar=p_target,
                  Operating_Temperature_C=60.0, Hydrogen_flow=0.5)
    ours = multistage_comp_power_only(**kwargs)
    ref = bf.multistage_comp_power_only(**kwargs)
    assert _close(ours[0], ref[0]) and _close(ours[1], ref[1])


@pytest.mark.parametrize("p_target", [30.0, 60.0, 80.0])
def test_bop_power_only_matches_v2(p_target: float) -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    _, bb = _v1()
    kwargs = dict(H2O_reacting_train=50.0, H2O_flow_train_inlet=500.0,
                  H2O_flow_train_outlet=450.0, Temperature_H2O_outlet=70.0,
                  O2_reacting_train=200.0, H2_reacting_train=10.0,
                  Operating_Temperature_C=60.0, Cathode_pressure=30.0,
                  Pressure_target_bar=p_target)
    ours = BOP_power_only(**kwargs)
    ref = bb.BOP_power_only(**kwargs)
    assert _close(ours, ref), f"p={p_target}: ours={ours} ref={ref}"


@pytest.mark.parametrize("p_target", [30.0, 60.0, 80.0])
def test_bop_balances_total_energy_matches_v2(p_target: float) -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    _, bb = _v1()
    kwargs = dict(H2O_reacting_train=50.0, H2O_flow_train_inlet=500.0,
                  H2O_flow_train_outlet=450.0, Temperature_H2O_outlet=70.0,
                  O2_reacting_train=200.0, H2_reacting_train=10.0,
                  Operating_Temperature_C=60.0, Cathode_pressure=30.0,
                  Pressure_target_bar=p_target)
    ours = BOP_balances(**kwargs)
    ref = bb.BOP_balances(**kwargs)
    # Compare total BOP energy (index 2)
    assert _close(ours[2], ref[2]), f"p={p_target}: ours_total={ours[2]} ref_total={ref[2]}"
    # Compare breakdown dict
    for key in ref[1]:
        assert _close(ours[1][key], ref[1][key]), f"p={p_target} key={key}"
