"""Golden tests for the plant layer 24h BOL operation log.

Locks the migrated Plant_operation to the snapshot written by
scripts/generate_plant_golden_snapshots.py. Compares numeric fields of all
24 hourly records at rel_tol=1e-9.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from app.engine.cell.catalyst import Catalyst
from app.engine.cell.electrolysis_cell import Electrolysis_cell
from app.engine.cell.membrane import Membrane
from app.engine.plant.plant_operation import Plant_operation
from app.engine.plant.train_stacks import Train_stacks

FIXTURES = Path(__file__).parent / "fixtures"
CELL_INPUTS = {
    "membrane_name": "Nafion 212", "initial_thickness_cm": 0.005,
    "membrane_density": 2.0,
    "FRR_list": [0.0, 0.000244, 0.000488, 0.000732, 0.000976],
    "operating_temperature_K": 333.0, "water_content_lambda": 22,
    "catalyst_name": "Iridium", "loading_mg_per_cm2": 1.0,
    "contact_resistance": 0.08, "active_catalyst_fraction": 1.0,
    "I0_anode_standard_t0": 1.6e-5, "I0_inf_anode_60C_t0": 0.0009,
    "peak_loss_rate": 4.5, "potential_step_dissolution": 0.5,
    "shutdown_degradation_factor": 0.999, "HFR_growth_const": 5e-8,
    "cathode_pressure_bar": 30.0, "add_recombination_catalyst": "No",
}
PLANT_INPUTS = {
    "electrode_area_cm2": 1000, "n_cells_per_stack": 80,
    "n_stacks_per_train": 10, "n_trains": 4,
    "plant_pressure_target_bar": 80.0,
}
OPERATION_DATA = [(float(h), float(h % 24), 1, 2000.0, 0.05) for h in range(24)]
_SKIP = {"BOP energy and mass balances"}


def _build_plant() -> Plant_operation:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    membrane = Membrane(
        name=CELL_INPUTS["membrane_name"],
        initial_thickness_cm=CELL_INPUTS["initial_thickness_cm"],
        density=CELL_INPUTS["membrane_density"],
        FRR_list=CELL_INPUTS["FRR_list"],
        operating_temperature_K=CELL_INPUTS["operating_temperature_K"],
        water_content_lambda=CELL_INPUTS["water_content_lambda"],
    )
    catalyst = Catalyst(
        name=CELL_INPUTS["catalyst_name"],
        loading_mg_per_cm2=CELL_INPUTS["loading_mg_per_cm2"],
        contact_resistance=CELL_INPUTS["contact_resistance"],
        active_catalyst_fraction=CELL_INPUTS["active_catalyst_fraction"],
        I0_anode_standard_t0=CELL_INPUTS["I0_anode_standard_t0"],
        I0_inf_anode_60C_t0=CELL_INPUTS["I0_inf_anode_60C_t0"],
        peak_loss_rate=CELL_INPUTS["peak_loss_rate"],
        potential_step_dissolution=CELL_INPUTS["potential_step_dissolution"],
        shutdown_degradation_factor=CELL_INPUTS["shutdown_degradation_factor"],
        HFR_growth_const=CELL_INPUTS["HFR_growth_const"],
        operating_temperature_K=CELL_INPUTS["operating_temperature_K"],
        grc_thickness_cm3_per_mg=6e-5,
        grc_kinetic_constant=2.5,
    )
    cell = Electrolysis_cell(
        membrane_obj=membrane, catalyst_obj=catalyst,
        cathode_pressure=CELL_INPUTS["cathode_pressure_bar"],
        add_recombination_catalyst=CELL_INPUTS["add_recombination_catalyst"],
    )
    train = Train_stacks(
        electrolysis_cell_obj=cell,
        area_of_electrode=PLANT_INPUTS["electrode_area_cm2"],
        n_cells_per_stack=PLANT_INPUTS["n_cells_per_stack"],
        n_stacks_per_train=PLANT_INPUTS["n_stacks_per_train"],
    )
    return Plant_operation(
        stacks_per_train_obj=train, n_trains=PLANT_INPUTS["n_trains"],
        plant_pressure_target_bar=PLANT_INPUTS["plant_pressure_target_bar"],
    )


def test_bol_operation_log_matches_golden_24h() -> None:
    """24h BOL log matches the locked snapshot at rel_tol=1e-9.

    Cyclomatic complexity: 5
    Algorithmic complexity: O(H * K) where H=24 hours, K=fields per record
    """
    plant = _build_plant()
    for h in range(24):
        plant.hourly_operation_method(h, OPERATION_DATA[h])
    log = plant.operation_simulation_log

    golden = json.loads((FIXTURES / "bol_operation_log_350mw.json").read_text())
    assert len(log) == len(golden) == 24

    for hour in range(24):
        for key, gold_val in golden[hour].items():
            if key in _SKIP:
                continue
            actual = log[hour].get(key)
            assert actual is not None, f"hour={hour} key={key!r} missing from log"
            try:
                av, gv = float(actual), float(gold_val)
            except (TypeError, ValueError):
                assert actual == gold_val, f"hour={hour} key={key!r}: {actual!r} != {gold_val!r}"
                continue
            assert math.isclose(av, gv, rel_tol=1e-9, abs_tol=1e-15), (
                f"hour={hour} key={key!r}: actual={av} golden={gv}"
            )


def test_operation_log_has_expected_schema() -> None:
    """Locks the set of keys in the log record dict.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    plant = _build_plant()
    plant.hourly_operation_method(0, OPERATION_DATA[0])
    record_keys = set(plant.operation_simulation_log[0].keys())
    golden = json.loads((FIXTURES / "bol_operation_log_350mw.json").read_text())
    golden_keys = set(golden[0].keys())
    assert record_keys >= golden_keys, (
        f"Missing keys from log: {golden_keys - record_keys}"
    )
