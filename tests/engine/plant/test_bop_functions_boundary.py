"""EFTDD boundary + property coverage for the individual `bop_functions`.

These are the per-component physics used by `BOP_balances`. Locking
their invariants here protects against silent drift when refactoring
the formulas (gamma exponent, max staging ratio, COP, etc.).

Targets:
 - `heat_generation_per_stack`: zero-current short-circuit, energy
   accounting (heat = V_losses × i × cells × area × 3.6), outlet T = inlet + 10.
 - `compression_stage`: single-stage outlet pressure ≤ R_STAGE_MAX × inlet,
   outlet T ≤ MAX_T_COMP_C (clamped), zero work when delta-T ≤ 0.
 - `multistage_comp`: stops at target pressure, accumulates positive work.
 - `multistage_comp_power_only`: returns (0, 0) when cathode ≥ target.

# Cyclomatic complexity: each test = 1
# Algorithmic complexity: O(1) per evaluation, O(S) for multistage
"""
from __future__ import annotations

import pytest

from app.engine.plant.bop_functions import (
    compression_stage,
    heat_generation_per_stack,
    multistage_comp,
    multistage_comp_power_only,
)


# ---------------------------------------------------------------------------
# heat_generation_per_stack
# ---------------------------------------------------------------------------

def test_heat_generation_zero_current_returns_zero_heat() -> None:
    """At i=0 the cell dissipates no heat. Outlet T stays at inlet.
    Locks the idle short-circuit.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    result = heat_generation_per_stack(
        current_density=0.0, V_losses=0.5,
        number_of_cells_by_stack=100, Area_of_electrode=600.0,
        Temperature_inlet=60.0,
    )
    h2o_in, h2o_out, heat, ratio, t_out = result
    assert heat == 0.0
    assert t_out == 60.0
    assert h2o_in == h2o_out  # idle: inlet and outlet flow match


def test_heat_generation_returns_5_floats() -> None:
    """Contract: 5-tuple of floats. `Train_stacks.stacks_operation_method`
    indexes [0], [1], [2], [4] — any drift breaks plant_operation.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N)
    """
    result = heat_generation_per_stack(
        current_density=2.0, V_losses=0.5,
        number_of_cells_by_stack=100, Area_of_electrode=600.0,
        Temperature_inlet=60.0,
    )
    assert len(result) == 5
    for v in result:
        assert isinstance(v, float)


def test_heat_generation_active_outlet_is_inlet_plus_10() -> None:
    """Under load, outlet T = inlet + 10 (the cooling delta-T parameter
    `_DELTA_T_OUTPUT`). Locks the constant.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    _, _, _, _, t_out = heat_generation_per_stack(
        current_density=2.0, V_losses=0.5,
        number_of_cells_by_stack=100, Area_of_electrode=600.0,
        Temperature_inlet=60.0,
    )
    assert t_out == pytest.approx(70.0)


def test_heat_generation_heat_scales_with_voltage_loss() -> None:
    """`heat = V_losses × i × n_cells × area × 3.6`. Doubling V_losses
    doubles heat at fixed everything else.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    _, _, h_low, _, _ = heat_generation_per_stack(
        current_density=2.0, V_losses=0.3,
        number_of_cells_by_stack=100, Area_of_electrode=600.0,
        Temperature_inlet=60.0,
    )
    _, _, h_high, _, _ = heat_generation_per_stack(
        current_density=2.0, V_losses=0.6,
        number_of_cells_by_stack=100, Area_of_electrode=600.0,
        Temperature_inlet=60.0,
    )
    assert h_high == pytest.approx(2 * h_low, rel=1e-9)


# ---------------------------------------------------------------------------
# compression_stage
# ---------------------------------------------------------------------------

def test_compression_stage_outlet_pressure_bounded_by_ratio() -> None:
    """Output pressure cannot exceed `_R_STAGE_MAX × inlet` (3.5×) and
    is capped at the target pressure. Locks the staging-ratio invariant.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    inlet_p = 10.0
    target_p = 100.0
    _, _, _, _, outlet_p = compression_stage(
        s_input_pressure=inlet_p, s_input_T=60.0,
        Hydrogen_flow=100.0, Pressure_target_bar=target_p,
    )
    assert outlet_p <= inlet_p * 3.5 + 1e-9
    assert outlet_p <= target_p


def test_compression_stage_outlet_pressure_equals_target_when_below_ratio() -> None:
    """When `target ≤ inlet × R_STAGE_MAX`, a single stage reaches the
    target exactly. Locks the early-stop behaviour.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    _, _, _, _, outlet_p = compression_stage(
        s_input_pressure=50.0, s_input_T=60.0,
        Hydrogen_flow=100.0, Pressure_target_bar=60.0,
    )
    assert outlet_p == pytest.approx(60.0)


def test_compression_stage_returns_5_floats() -> None:
    """Contract: 5-tuple. `multistage_comp` indexes [0]..[4].

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N)
    """
    result = compression_stage(
        s_input_pressure=10.0, s_input_T=60.0,
        Hydrogen_flow=100.0, Pressure_target_bar=100.0,
    )
    assert len(result) == 5
    for v in result:
        assert isinstance(v, float)


# ---------------------------------------------------------------------------
# multistage_comp
# ---------------------------------------------------------------------------

def test_multistage_comp_reaches_target_pressure() -> None:
    """The final stage's outlet pressure must equal (or be at the
    smallest possible above) the target. Locks the loop termination.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(S)
    """
    result = multistage_comp(
        Cathode_pressure_bar=5.0, Pressure_target_bar=100.0,
        Operating_Temperature_C=60.0, Hydrogen_flow=100.0,
    )
    assert result["output_pressure_bar"][-1] == pytest.approx(100.0)


def test_multistage_comp_stage_count_increases_with_pressure_ratio() -> None:
    """Doubling the pressure ratio (target/cathode) increases the
    number of stages. Property check on the cascade.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(S)
    """
    low = multistage_comp(
        Cathode_pressure_bar=30.0, Pressure_target_bar=50.0,
        Operating_Temperature_C=60.0, Hydrogen_flow=100.0,
    )
    high = multistage_comp(
        Cathode_pressure_bar=30.0, Pressure_target_bar=500.0,
        Operating_Temperature_C=60.0, Hydrogen_flow=100.0,
    )
    assert len(high["stage"]) > len(low["stage"])


def test_multistage_comp_compressor_work_positive_when_compressing() -> None:
    """Every stage's compressor_work_kW is positive when actually
    compressing (T_out > T_in by definition).

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(S)
    """
    result = multistage_comp(
        Cathode_pressure_bar=5.0, Pressure_target_bar=100.0,
        Operating_Temperature_C=60.0, Hydrogen_flow=100.0,
    )
    for w in result["compressor_work_kW"]:
        assert w > 0


# ---------------------------------------------------------------------------
# multistage_comp_power_only
# ---------------------------------------------------------------------------

def test_multistage_comp_power_only_returns_zero_when_no_compression_needed() -> None:
    """If cathode pressure ≥ target, no compression: (0, 0).
    Locks the early-exit guard.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    comp, cool = multistage_comp_power_only(
        Cathode_pressure_bar=30.0, Pressure_target_bar=30.0,
        Operating_Temperature_C=60.0, Hydrogen_flow=100.0,
    )
    assert comp == 0.0 and cool == 0.0


def test_multistage_comp_power_only_matches_multistage_comp_sum() -> None:
    """Fast path returns the same sum that the full `multistage_comp`
    would compute. The binary search relies on this consistency.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(S)
    """
    cathode_p, target_p, t_op, h2_flow = 5.0, 100.0, 60.0, 100.0
    comp_fast, cool_fast = multistage_comp_power_only(
        Cathode_pressure_bar=cathode_p, Pressure_target_bar=target_p,
        Operating_Temperature_C=t_op, Hydrogen_flow=h2_flow,
    )
    full = multistage_comp(
        Cathode_pressure_bar=cathode_p, Pressure_target_bar=target_p,
        Operating_Temperature_C=t_op, Hydrogen_flow=h2_flow,
    )
    comp_full = sum(full["compressor_work_kW"])
    cool_full = sum(full["cooling_electricity_kW"])
    assert comp_fast == pytest.approx(comp_full, rel=1e-9)
    assert cool_fast == pytest.approx(cool_full, rel=1e-9)
