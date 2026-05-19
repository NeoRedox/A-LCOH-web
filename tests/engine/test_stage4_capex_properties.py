"""EFTDD property + contract coverage for `stage4_capex.run`.

The existing `test_stage4_capex.py` covers `apply_overrides` exhaustively
plus a handful of BOS-specific source checks. The raw `run()` function —
which produces the CAPEX breakdown consumed by `economics()` — is not
exercised directly. These tests cover that gap with property tests for
the algebraic invariants of the breakdown.

# Cyclomatic complexity: each test = 1
# Algorithmic complexity: O(D) for stage 2 + run(); fixture scope='module'
"""
from __future__ import annotations

import os
from typing import Any

import pytest

from app.engine.plant.plant_operation import Plant_operation
from app.engine.plant.train_stacks import Train_stacks
from app.engine.stages.stage2_cell_design import run as stage2_run
from app.engine.stages.stage4_capex import run as stage4_run


_ENGINE_PATH: str = os.environ.get("LCOH_ENGINE_BASE_PATH", "/app/base_refcode")
_PLANT_CAPACITY_KW: float = 5_000.0


@pytest.fixture(scope="module")
def plant_obj_for_capex() -> Plant_operation:
    """Build a Plant_operation backed by real stage-2 cell objects.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(D) where D is stage-2 curve divisions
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
    return Plant_operation(stacks, n_trains=2, plant_pressure_target_bar=30.0)


@pytest.fixture(scope="module")
def s4(plant_obj_for_capex: Plant_operation) -> dict[str, Any]:
    """Stage 4 result for the standard plant fixture.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(R) where R is rows in CAPEX library CSVs
    """
    return stage4_run(_ENGINE_PATH, plant_obj_for_capex, _PLANT_CAPACITY_KW)


# ---------------------------------------------------------------------------
# Contract — top-level dict shape
# ---------------------------------------------------------------------------

_REQUIRED_TOP_LEVEL_KEYS: frozenset[str] = frozenset({
    "MEA_upfront_costs",
    "MEA_replacement_costs",
    "catalyst_breakdown",
    "Stack_cost_reference",
    "BOP_cost_reference",
    "Plant_installed_cost",
    "Operation_and_maintenance_cost",
})


def test_stage4_result_has_all_top_level_sections(s4: dict[str, Any]) -> None:
    """Contract: the seven sections that `economics()` + `_extract_step4`
    + `_extract_step5` read from. Renaming any silently breaks the LCOH
    chart and PDF.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    missing = _REQUIRED_TOP_LEVEL_KEYS - set(s4.keys())
    assert not missing, f"Missing CAPEX sections: {missing}"


def test_stage4_mea_upfront_subkeys(s4: dict[str, Any]) -> None:
    """# Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    required: frozenset[str] = frozenset({
        "MEA_upfront_cost_per_cm2",
        "MEA_upfront_cost_per_kW",
        "MEA_upfront_cost_per_stack",
        "MEA_upfront_cost_in_plant",
        "total_electrode_area",
    })
    assert required <= set(s4["MEA_upfront_costs"].keys())


def test_stage4_plant_installed_cost_has_total_and_per_kw(s4: dict[str, Any]) -> None:
    """The two fields `economics()` directly multiplies/divides.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    installed = s4["Plant_installed_cost"]
    assert "Electrolyzer_total_capex" in installed
    assert "Installed_Electrolyzer_CAPEX_cost_kW" in installed
    assert "Plant_capacity_kW" in installed


# ---------------------------------------------------------------------------
# Algebraic invariants
# ---------------------------------------------------------------------------

def test_stage4_replacement_per_cm2_is_below_upfront(s4: dict[str, Any]) -> None:
    """Recycling fraction is positive, so replacement cost < upfront cost
    per cm². If this flips, the recycling discount was applied in the
    wrong direction.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    upfront = s4["MEA_upfront_costs"]["MEA_upfront_cost_per_cm2"]
    replacement = s4["MEA_replacement_costs"]["MEA_replacement_cost_per_cm2"]
    assert replacement < upfront, (
        f"Replacement {replacement} should be cheaper than upfront {upfront} "
        "(recycling fraction reduces the replacement cost)."
    )


def test_stage4_catalyst_total_g_equals_per_cm2_times_total_area(s4: dict[str, Any]) -> None:
    """`catalyst_total_g = catalyst_per_cm2_g × total_electrode_area`. The
    PDF report and CAPEX table rely on this identity holding within
    rounding error.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    cb = s4["catalyst_breakdown"]
    mea = s4["MEA_upfront_costs"]
    expected = cb["catalyst_per_cm2_g"] * mea["total_electrode_area"]
    # `catalyst_total_g` is rounded to 2 decimals at write-time
    assert cb["catalyst_total_g"] == pytest.approx(expected, abs=0.05)


def test_stage4_installed_per_kw_equals_total_divided_by_capacity(s4: dict[str, Any]) -> None:
    """`Installed_Electrolyzer_CAPEX_cost_kW = Electrolyzer_total_capex /
    Plant_capacity_kW` within rounding (per-kW rounded to 1 decimal at
    write-time). Locks the per-kW derivation downstream readers depend on.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    installed = s4["Plant_installed_cost"]
    expected = installed["Electrolyzer_total_capex"] / installed["Plant_capacity_kW"]
    assert installed["Installed_Electrolyzer_CAPEX_cost_kW"] == pytest.approx(
        expected, abs=0.1,
    )


def test_stage4_total_capex_positive_with_positive_capacity(s4: dict[str, Any]) -> None:
    """A real plant has positive CAPEX. Catches sign flips in the cost
    aggregation chain.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    assert s4["Plant_installed_cost"]["Electrolyzer_total_capex"] > 0


def test_stage4_om_cost_per_year_equals_om_per_kw_times_capacity(s4: dict[str, Any]) -> None:
    """`Operation_and_maintenance_cost_USD_per_year = O&M_per_kW × Plant_capacity`.
    A simple algebraic check that economy of scale (O&M_per_kW formula) is
    applied correctly.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    om = s4["Operation_and_maintenance_cost"]
    expected = om["operation_and_maintenance_per_kW"] * om["Plant_capacity_kW"]
    assert om["Operation_and_maintenance_cost_USD_per_year"] == pytest.approx(
        expected, rel=1e-9,
    )


def test_stage4_om_per_kw_scales_with_economy_of_scale(plant_obj_for_capex: Plant_operation) -> None:
    """Doubling plant capacity must *decrease* O&M per kW (concave-up
    economy of scale): `om_per_kw = 30 × (plant_kw / 10) ** (-0.05)`.
    The exponent is negative, so larger plants pay less per kW.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    small = stage4_run(_ENGINE_PATH, plant_obj_for_capex, plant_max_capacity_input_kw=1_000.0)
    big = stage4_run(_ENGINE_PATH, plant_obj_for_capex, plant_max_capacity_input_kw=100_000.0)
    om_small = small["Operation_and_maintenance_cost"]["operation_and_maintenance_per_kW"]
    om_big = big["Operation_and_maintenance_cost"]["operation_and_maintenance_per_kW"]
    assert om_big < om_small, (
        f"O&M per kW should decrease with scale; got {om_big} ≥ {om_small}."
    )


# ---------------------------------------------------------------------------
# Boundary
# ---------------------------------------------------------------------------

def test_stage4_unknown_catalyst_raises_io_error(plant_obj_for_capex: Plant_operation) -> None:
    """Catalyst name not in the CAPEX library raises (cannot read the
    cost CSV). Better fail loud than silently use a wrong cost row.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    plant_obj_for_capex.stacks_per_train_obj.electrolysis_cell_obj.catalyst_obj.name = (
        "Imaginary Catalyst"
    )
    try:
        with pytest.raises((FileNotFoundError, OSError)):
            stage4_run(_ENGINE_PATH, plant_obj_for_capex, _PLANT_CAPACITY_KW)
    finally:
        # Restore so the fixture stays usable for other tests in module scope.
        plant_obj_for_capex.stacks_per_train_obj.electrolysis_cell_obj.catalyst_obj.name = (
            "Iridium"
        )
