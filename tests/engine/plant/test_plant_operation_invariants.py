"""EFTDD property + invariant coverage for `Plant_operation.hourly_operation_method`.

This is the heart of the engine — every hour of every scenario passes
through here. The class is also mutable: each call appends to
`operation_simulation_log` and degrades the membrane/catalyst state of
the underlying electrolysis cell. Locking the right invariants prevents
silent drift across all six pipeline stages.

Properties tested:
 - Log mutation contract (one row appended per call, operation_time
   field matches the input parameter).
 - Idle physics (zero power input ⇒ zero CD, zero H2, zero efficiency).
 - Active physics (positive power ⇒ positive H2, positive CD, cell
   voltage > 1.23 V floor).
 - Conservation (plant energy ≥ stack energy per train × n_trains, since
   BOP only adds load).
 - Degradation monotonicity (membrane thickness never increases across
   consecutive hours).

# Cyclomatic complexity: each test = 1
# Algorithmic complexity: O(H) where H is hours simulated
"""
from __future__ import annotations

import os
from typing import Any

import pytest

from app.engine.stages.stage2_cell_design import run as stage2_run
from app.engine.plant.train_stacks import Train_stacks
from app.engine.plant.plant_operation import Plant_operation


_ENGINE_PATH: str = os.environ.get("LCOH_ENGINE_BASE_PATH", "/app/base_refcode")
_OCV_FLOOR: float = 1.23  # V — open-circuit potential floor used in polarization charts


@pytest.fixture(scope="module")
def plant_obj() -> Plant_operation:
    """Build a real Plant_operation backed by stage 2 cell objects.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(D) for stage 2 curve generation (amortized
    #   across the module via scope="module").
    """
    s2 = stage2_run(_ENGINE_PATH, {
        "operating_temperature_C": 60.0,
        "membrane_name": "Nafion 117",
        "catalyst_name": "Iridium",
        "initial_loading_mg_per_cm2": 1.0,
        "cathode_pressure_bar": 30.0,
        "add_recombination_catalyst": "No",
    })
    cell_obj = s2["objects"]["electrolysis_cell_obj"]
    stacks = Train_stacks(
        cell_obj,
        area_of_electrode=600.0,
        n_cells_per_stack=100,
        n_stacks_per_train=4,
    )
    return Plant_operation(
        stacks_per_train_obj=stacks,
        n_trains=2,
        plant_pressure_target_bar=30.0,
    )


def _hour_tuple(hour: int, power_kw: float, price: float = 0.05) -> tuple:
    """Build the 5-tuple that `hourly_operation_method` consumes.

    Layout (per app/engine/stages/stage1_power_profile.py:228-234):
      (Operation time h, Time of the day h, month, Power input kW, Price $/kWh)

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return (float(hour), float(hour % 24), -1, float(power_kw), float(price))


# ---------------------------------------------------------------------------
# Log mutation contract
# ---------------------------------------------------------------------------

def test_hourly_operation_appends_exactly_one_row(plant_obj: Plant_operation) -> None:
    """Each call grows `operation_simulation_log` by exactly one entry.
    Locks the side-effect contract.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    before = len(plant_obj.operation_simulation_log)
    plant_obj.hourly_operation_method(operation_time=0, hourly_operation_tuple=_hour_tuple(0, 1000.0))
    assert len(plant_obj.operation_simulation_log) == before + 1


def test_hourly_operation_records_operation_time(plant_obj: Plant_operation) -> None:
    """The `Operation time (h)` field in the appended row equals the
    `operation_time` argument — the call site uses this for downstream
    indexing (stage 5 reads log[12] for BOL params).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    plant_obj.hourly_operation_method(operation_time=1, hourly_operation_tuple=_hour_tuple(1, 2000.0))
    last = plant_obj.operation_simulation_log[-1]
    assert int(last["Operation time (h)"]) == 1


# ---------------------------------------------------------------------------
# Idle physics
# ---------------------------------------------------------------------------

def test_zero_power_input_produces_zero_h2_and_zero_cd() -> None:
    """A plant-off hour (power_input=0) must emit zero current density,
    zero H2, and zero stack efficiency (no division-by-zero pollution).

    Fresh `plant_obj` so prior tests' state can't bleed in.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    s2 = stage2_run(_ENGINE_PATH, {
        "operating_temperature_C": 60.0,
        "membrane_name": "Nafion 117",
        "catalyst_name": "Iridium",
        "initial_loading_mg_per_cm2": 1.0,
        "cathode_pressure_bar": 30.0,
        "add_recombination_catalyst": "No",
    })
    cell_obj = s2["objects"]["electrolysis_cell_obj"]
    stacks = Train_stacks(cell_obj, 600.0, 100, 4)
    fresh = Plant_operation(stacks, 2, 30.0)
    fresh.hourly_operation_method(0, _hour_tuple(0, power_kw=0.0))
    row = fresh.operation_simulation_log[-1]
    assert row["Current density (A/cm2)"] == 0.0
    assert row["Plant H2 generation (kg H2)"] == 0.0
    assert row["Stack efficiency (kWh/kg H2)"] == 0.0


# ---------------------------------------------------------------------------
# Active physics
# ---------------------------------------------------------------------------

def test_positive_power_input_yields_positive_h2_and_voltage_above_ocv(plant_obj: Plant_operation) -> None:
    """A loaded hour emits positive H2 generation; the cell voltage must
    exceed the OCV floor (1.23 V) — otherwise the cell would be running
    in fuel-cell mode, which is non-physical for an electrolyzer.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    plant_obj.hourly_operation_method(2, _hour_tuple(2, 3_000.0))
    row = plant_obj.operation_simulation_log[-1]
    assert row["Plant H2 generation (kg H2)"] > 0
    assert row["Cell voltage (V)"] >= _OCV_FLOOR


# ---------------------------------------------------------------------------
# Energy conservation
# ---------------------------------------------------------------------------

def test_plant_energy_at_least_stacks_energy_per_train_times_n_trains(plant_obj: Plant_operation) -> None:
    """`Plant energy consumption` aggregates stacks + BOP across trains.
    Lower bound: stacks-only × n_trains. BOP can only add load, never
    subtract.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    plant_obj.hourly_operation_method(3, _hour_tuple(3, 4_000.0))
    row = plant_obj.operation_simulation_log[-1]
    stacks_only = float(row["Stacks energy consumption per train (kWh)"]) * plant_obj.n_trains
    plant_total = float(row["Plant energy consumption (kWh)"])
    assert plant_total >= stacks_only - 1e-9, (
        f"Plant energy {plant_total} below stacks-only floor {stacks_only}."
    )


# ---------------------------------------------------------------------------
# Degradation monotonicity
# ---------------------------------------------------------------------------

def test_membrane_thickness_never_increases_across_hours(plant_obj: Plant_operation) -> None:
    """Across the log, `Membrane Thickness (cm)` is non-increasing —
    degradation cannot reverse. Critical for downstream EOL detection.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N) where N is current log length
    """
    # Run a few more hours so the log has enough samples.
    for h in range(4, 12):
        plant_obj.hourly_operation_method(h, _hour_tuple(h, 3_500.0))

    last_thickness = float("inf")
    for row in plant_obj.operation_simulation_log:
        cur = float(row["Membrane Thickness (cm)"])
        assert cur <= last_thickness + 1e-12, (
            f"Membrane thickness increased: {last_thickness} → {cur}."
        )
        last_thickness = cur


# ---------------------------------------------------------------------------
# Return value contract
# ---------------------------------------------------------------------------

def test_hourly_operation_returns_the_appended_state(plant_obj: Plant_operation) -> None:
    """Return value `is` the just-appended log row, not a copy. Caller
    code in stage 5 takes that for granted (e.g. inspecting H2 immediately
    after the call).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    out = plant_obj.hourly_operation_method(12, _hour_tuple(12, 2_500.0))
    assert out is plant_obj.operation_simulation_log[-1]
