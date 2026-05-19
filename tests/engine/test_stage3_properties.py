"""EFTDD property + boundary coverage for `stage3_plant_design.run`
and `_build_representative_day`.

Locks the BOL 24-h simulation invariants (length, monotonic accumulators)
and the yearly→24h averaging contract.

# Cyclomatic complexity: each test = 1
# Algorithmic complexity: O(H) where H is hours simulated
"""
from __future__ import annotations

import os
from typing import Any

import pytest

from app.engine.stages.stage1_power_profile import run as stage1_run
from app.engine.stages.stage2_cell_design import run as stage2_run
from app.engine.stages.stage3_plant_design import (
    _build_representative_day,
    run as stage3_run,
)


_ENGINE_PATH: str = os.environ.get("LCOH_ENGINE_BASE_PATH", "/app/base_refcode")
_HOURS_PER_DAY: int = 24
_HOURS_PER_YEAR: int = 24 * 365


@pytest.fixture(scope="module")
def stage3_pipeline_inputs() -> tuple[dict[str, Any], dict[str, Any], Any]:
    """Build a stage 1 + stage 2 pipeline result once per module.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(D) per stage 2 — amortized across module
    """
    s1 = stage1_run({
        "used_power_profile": "Generated",
        "power_profile_type": "PV",
        "plant_design_capacity_kw": 5_000.0,
        "generated_capacity_factor": 0.30,
        "electricity_price_usd_kwh": 0.05,
    })
    s2 = stage2_run(_ENGINE_PATH, {
        "operating_temperature_C": 60.0,
        "membrane_name": "Nafion 117",
        "catalyst_name": "Iridium",
        "initial_loading_mg_per_cm2": 1.0,
        "cathode_pressure_bar": 30.0,
        "add_recombination_catalyst": "No",
    })
    inputs = {
        "electrode_area_cm2": 600.0,
        "n_cells_per_stack": 100,
        "n_stacks_per_train": 4,
        "n_trains": 2,
        "plant_pressure_target_bar": 30.0,
    }
    return inputs, s1, s2["objects"]["electrolysis_cell_obj"]


def test_stage3_returns_24h_simulation_log(stage3_pipeline_inputs) -> None:
    """For a daily profile, `Model_data` contains exactly 24 hourly rows.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    inputs, s1, cell_obj = stage3_pipeline_inputs
    result = stage3_run(inputs, s1, cell_obj)
    assert len(result["Model_data"]) == _HOURS_PER_DAY


def test_stage3_result_has_required_keys(stage3_pipeline_inputs) -> None:
    """Contract: top-level keys downstream stages (4, 5) and executor read.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    inputs, s1, cell_obj = stage3_pipeline_inputs
    result = stage3_run(inputs, s1, cell_obj)
    required: frozenset[str] = frozenset({
        "Model_data",
        "accumulated_data",
        "BOL_yearly_hydrogen_production",
        "plant_operation_obj",
    })
    missing = required - set(result.keys())
    assert not missing, f"Missing stage 3 keys: {missing}"


def test_stage3_accumulators_are_monotonically_non_decreasing(stage3_pipeline_inputs) -> None:
    """Energy + H2 + cost accumulators sum positive per-hour values, so
    they cannot decrease across the 24-hour log. Breaks if accumulation
    order or per-hour signs flip.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(H)
    """
    inputs, s1, cell_obj = stage3_pipeline_inputs
    result = stage3_run(inputs, s1, cell_obj)
    last_e, last_h, last_c = -float("inf"), -float("inf"), -float("inf")
    for rec in result["accumulated_data"]:
        e = float(rec["Accumulated energy consumption (kWh)"])
        h = float(rec["Accumulated hydrogen generation (kg H2)"])
        c = float(rec["Accumulated electricity cost ($USD)"])
        assert e >= last_e
        assert h >= last_h
        assert c >= last_c
        last_e, last_h, last_c = e, h, c


def test_stage3_bol_yearly_hydrogen_equals_day_times_365(stage3_pipeline_inputs) -> None:
    """`BOL_yearly_hydrogen_production` is documented as
    `last accumulated H2 * 365`. Locks the algebra.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    inputs, s1, cell_obj = stage3_pipeline_inputs
    result = stage3_run(inputs, s1, cell_obj)
    last_h2 = result["accumulated_data"][-1]["Accumulated hydrogen generation (kg H2)"]
    assert result["BOL_yearly_hydrogen_production"] == pytest.approx(last_h2 * 365)


def test_build_representative_day_passthrough_for_daily_profile() -> None:
    """For a 24-hour profile, `_build_representative_day` returns the
    input unchanged (modulo list conversion).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    daily = [(float(h), float(h), -1, 1000.0, 0.05) for h in range(24)]
    out = _build_representative_day(daily, _HOURS_PER_DAY)
    assert out == daily


def test_build_representative_day_averages_yearly_profile() -> None:
    """For an 8760-hour profile, the helper groups by hour-of-day and
    averages power + price. Construct a year where day-2 hour-12 power
    differs from day-1 hour-12 — the resulting representative hour-12
    must be the mean of all 365 day-12 entries.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(H)
    """
    yearly: list[tuple] = []
    for d in range(365):
        for h in range(24):
            ot = d * 24 + h
            power = 1000.0 if h == 12 and d % 2 == 0 else 2000.0
            yearly.append((float(ot), float(h), 0, power, 0.05))
    rep = _build_representative_day(yearly, _HOURS_PER_YEAR)
    assert len(rep) == _HOURS_PER_DAY
    # Hour 12: 183 even days at 1000 kW, 182 odd days at 2000 kW
    expected_h12 = (183 * 1000.0 + 182 * 2000.0) / 365.0
    assert rep[12][3] == pytest.approx(expected_h12, rel=1e-9)
    # Hour 0: all at 2000 kW (every day)
    assert rep[0][3] == pytest.approx(2000.0, rel=1e-9)


def test_build_representative_day_unknown_length_treats_as_daily() -> None:
    """`representative_length_h` not equal to 8760 is treated as the
    daily path. Locks the current branching — anyone adding a 4380-hour
    semi-annual profile must explicitly extend this function.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    weird = [(float(h), float(h), -1, 1000.0, 0.05) for h in range(48)]
    out = _build_representative_day(weird, 48)
    assert out == weird
