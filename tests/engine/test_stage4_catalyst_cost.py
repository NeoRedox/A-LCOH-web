"""Stage 4 prices the catalyst from the Catalyst object (DB-first) instead of the
per-name CSV cost library.

- Parity: a system catalyst priced from the DB with the same values as its CSV
  cost library yields identical MEA cost (no regression).
- User catalyst: a catalyst whose name has no CSV cost library no longer crashes
  and its price drives the MEA cost.
- Different price -> different cost.

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(N) pipeline per test
"""
from __future__ import annotations

import copy

from app.engine.executor import StepExecutor
from app.engine.stages._engine_imports import get_engine_data_path

# Physical params for Iridium (from Catalysts_Properties.csv / DB).
_IRIDIUM_PHYS = {
    "exchange_current_298k": 6.7e-07, "hfr_growth_constant": 1.2e-06,
    "initial_loading": 3, "peak_dissolution": 7.8e-03, "contact_resistance": 0.04,
    "exchange_current_inf_60c": 0.00018, "potential_step_dissolution": 0.0078,
    "shutdown_degradation_factor": 0.993,
    "grc_thickness_cm3_per_mg": None, "grc_kinetic_constant": None,
}


def _base_inputs() -> dict[int, dict]:
    return {
        1: {"used_power_profile": "Generated", "power_profile_type": "Constant",
            "plant_design_capacity_kw": "3500", "generated_capacity_factor": "0.5",
            "electricity_price_usd_kwh": "0.05"},
        2: {"operating_temperature_C": "80", "membrane_name": "Nafion 115",
            "catalyst_name": "Iridium", "initial_loading_mg_per_cm2": "2",
            "cathode_pressure_bar": "30", "add_recombination_catalyst": "Yes"},
        3: {"electrode_area_cm2": "1000", "n_cells_per_stack": "80",
            "n_stacks_per_train": "10", "n_trains": "1", "plant_pressure_target_bar": "100"},
    }


def _cat_db(name: str, *, cost: float, recycling: float) -> dict:
    return {"name": name, **_IRIDIUM_PHYS, "cost_usd_per_g": cost, "recycling_fraction": recycling}


def _run_step4_mea(catalyst_name: str, cat_db: dict | None) -> float:
    inputs = copy.deepcopy(_base_inputs())
    inputs[2]["catalyst_name"] = catalyst_name
    if cat_db is not None:
        inputs[2]["_catalyst_db_data"] = cat_db
    summary = StepExecutor(get_engine_data_path()).run_step(4, inputs).output_summary
    return float(summary["MEA_upfront_plant"])


def test_db_cost_matches_csv_cost_for_system_catalyst() -> None:
    # CSV path (no _catalyst_db_data) reads "Iridium Cost Library.csv" (204 USD/g, 0.85).
    mea_csv = _run_step4_mea("Iridium", None)
    # DB path with the same price must produce the identical MEA cost (parity).
    mea_db = _run_step4_mea("Iridium", _cat_db("Iridium", cost=204.0, recycling=0.85))
    assert mea_db == mea_csv


def test_user_catalyst_without_csv_is_priced_from_db() -> None:
    # A name with no CSV cost library must NOT raise FileNotFoundError and must
    # produce a positive MEA cost driven by the DB price.
    mea = _run_step4_mea("Establized Ru", _cat_db("Establized Ru", cost=204.0, recycling=0.85))
    assert mea > 0


def test_higher_price_yields_higher_mea_cost() -> None:
    cheap = _run_step4_mea("UserCat", _cat_db("UserCat", cost=100.0, recycling=0.85))
    pricey = _run_step4_mea("UserCat", _cat_db("UserCat", cost=400.0, recycling=0.85))
    assert pricey > cheap
