"""Shared fixtures for engine regression tests.

Runs both original and optimized engines with identical inputs,
providing results to individual test modules for comparison.

Cyclomatic complexity: fixture functions = 1-2
Algorithmic complexity: O(1) per fixture (engine runs once per session)
"""
from __future__ import annotations

import os
import sys
from typing import Any

import pytest

# ---------------------------------------------------------------------------
# Reference inputs — matches the default API_input in Core/run_scenario.py
# ---------------------------------------------------------------------------

_REPO_ROOT: str = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", ".."),
)

REFERENCE_INPUTS: dict[str, Any] = {
    "stage_1_power_profile": {
        "used_power_profile": "Customized",
        "power_profile_path": os.path.join(
            _REPO_ROOT, "base_refcode_doNotModify", "sessions", "Designer",
            "Santa_Barbara_PV_3500kW_June.csv",
        ),
    },
    "stage_2_cell_design": {
        "initial_loading_mg_per_cm2": 2,
        "operating_temperature_C": 80,
        "membrane_name": "Gore 80",
        "catalyst_name": "Iridium",
        "add_recombination_catalyst": "Yes",
        "cathode_pressure_bar": 30,
    },
    "stage_3_plant_design": {
        "electrode_area_cm2": 1000,
        "n_cells_per_stack": 80,
        "n_stacks_per_train": 10,
        "n_trains": 1,
        "plant_pressure_target_bar": 100,
    },
    "stage_5_LCOH_scenario": {
        "electrolyzer_lifetime_years": 25,
        "stack_replacement_downtime_h": 48,
        "selling_price_hydrogen_USD_per_kg": 15,
        "discount_rate": 0.08,
        "efficiency_degradation_percentage_of_EOL": 0.1,
    },
}


def _get_engine_base_path(variant: str) -> str:
    """Return absolute path to engine variant root.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    return os.path.join(_REPO_ROOT, variant)


def _run_engine(variant: str) -> dict[str, Any]:
    """Run full pipeline for an engine variant and return stage results.

    Injects the variant directory into ``sys.path`` so the engine's
    ``modules`` package resolves correctly, runs stages 1-5 sequentially
    with the reference inputs, and returns a dict keyed ``s1``-``s5``.

    ``A_LCOH_path`` (used by stages 2 and 4 to locate the
    *Model Database Input* folder) always points to the repository root
    because that folder lives at ``<repo>/Model Database Input/``, not
    inside each engine variant.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(n) where n is total engine runtime
    """
    base_path = _get_engine_base_path(variant)
    # "Model Database Input" lives at repo root, not inside the variant
    data_path = _REPO_ROOT

    # Inject engine into sys.path temporarily
    original_path = sys.path.copy()
    sys.path.insert(0, base_path)

    try:
        # Force fresh imports — remove any cached modules.* entries so
        # Python re-imports from the newly-prepended base_path.
        mods_to_remove = [k for k in sys.modules if k.startswith("modules")]
        for m in mods_to_remove:
            del sys.modules[m]

        from modules.stage_1_power_profile import stage_1_power_profile
        from modules.stage_2_cell_design import stage_2_cell_design
        from modules.stage_3_plant_design import stage_3_plant_design
        from modules.stage_4_capex import stage_4_capex
        from modules.stage_5_LCOH_scenario import stage_5_LCOH_scenario

        inputs = REFERENCE_INPUTS

        s1 = stage_1_power_profile(inputs["stage_1_power_profile"])

        s2 = stage_2_cell_design(
            data_path,
            inputs["stage_2_cell_design"]["operating_temperature_C"],
            inputs["stage_2_cell_design"]["membrane_name"],
            inputs["stage_2_cell_design"]["catalyst_name"],
            inputs["stage_2_cell_design"]["initial_loading_mg_per_cm2"],
            inputs["stage_2_cell_design"]["cathode_pressure_bar"],
            inputs["stage_2_cell_design"]["add_recombination_catalyst"],
        )

        s3 = stage_3_plant_design(
            inputs["stage_3_plant_design"],
            s1,
            s2["objects"]["electrolysis_cell_obj"],
        )

        s4 = stage_4_capex(data_path, s3["plant_operation_obj"], s1["max_power_kw"])

        s5_inputs = inputs["stage_5_LCOH_scenario"]
        s5 = stage_5_LCOH_scenario(
            s3["plant_operation_obj"],
            s3["BOL_yearly_hydrogen_production"],
            s4,
            s1["operation_data"],
            s1["representative_length_h"],
            s5_inputs["electrolyzer_lifetime_years"],
            s5_inputs["stack_replacement_downtime_h"],
            s5_inputs["selling_price_hydrogen_USD_per_kg"],
            s5_inputs["discount_rate"],
            s5_inputs["efficiency_degradation_percentage_of_EOL"],
        )

        return {"s1": s1, "s2": s2, "s3": s3, "s4": s4, "s5": s5}

    finally:
        sys.path = original_path


@pytest.fixture(scope="session")
def original_results() -> dict[str, Any]:
    """Run the original engine once per test session.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(n)
    """
    return _run_engine("base_refcode_doNotModify")


@pytest.fixture(scope="session")
def optimized_results() -> dict[str, Any]:
    """Run the optimized engine once per test session.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(n)
    """
    return _run_engine("base_refcode")
