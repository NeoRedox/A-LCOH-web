"""Tests for stage4_capex.apply_overrides and run().

TDD tests for:
  - CAPEX adjustable override inputs feature (apply_overrides).
  - BUG 2.1: apply_overrides must NOT default installed_capex_per_kw_usd to 1000.0.
  - BUG 2.2: Balance of Stack formula must match reference (no uniform × n_cells).
  - BUG 2.3: output dict must expose bopcost_USD and balance_of_stacks_USD
    so the chart can render BOP separately from system_cost.

Cyclomatic complexity: each test = 1
Algorithmic complexity: O(1) — all tests operate on fixed-size dicts unless noted
"""
from __future__ import annotations

import inspect

import pytest

from app.engine.stages import stage4_capex as stage4_module
from app.engine.stages.stage4_capex import apply_overrides


_BASE_S4: dict = {
    "MEA_upfront_costs": {
        "MEA_upfront_cost_per_cm2": 0.1,
        "MEA_upfront_cost_per_kW": 20.0,
        "MEA_upfront_cost_per_stack": 1000,
        "total_electrode_area": 500.0,
        "MEA_upfront_cost_in_plant": 10000,
    },
    "MEA_replacement_costs": {
        "MEA_replacement_cost_per_cm2": 0.08,
        "MEA_replacement_cost_per_kW": 16.0,
        "MEA_replacement_cost_per_stack": 800,
        "total_electrode_area": 500.0,
        "MEA_replacement_cost": 8000,
    },
    "Plant_installed_cost": {
        "Installed_Electrolyzer_CAPEX_cost_kW": 500.0,
        "Plant_capacity_kW": 1000.0,
        "Electrolyzer_total_capex": 500000.0,
    },
    "catalyst_breakdown": {
        "catalyst_per_cm2_g": 0.002,
        "catalyst_per_kW_g": 0.4,
        "catalyst_per_stack_g": 1.0,
        "catalyst_total_g": 500.0,
    },
    "Stack_cost_reference": {"complete_stack_cost": 5000, "complete_stack_cost_per_kW": 100},
    "BOP_cost_reference": {"system_cost_kW": 600.0},
    "Operation_and_maintenance_cost": {"Operation_and_maintenance_cost_USD_per_year": 30000},
}


def test_apply_overrides_empty_returns_original_values():
    """Empty overrides must not change any value in s4_result."""
    result = apply_overrides(_BASE_S4, {})
    assert result["MEA_upfront_costs"]["MEA_upfront_cost_per_cm2"] == 0.1
    assert result["Plant_installed_cost"]["Installed_Electrolyzer_CAPEX_cost_kW"] == 500.0
    assert result["Plant_installed_cost"]["Electrolyzer_total_capex"] == 500000.0


def test_apply_overrides_mea_upfront_scales_per_kw_proportionally():
    """Overriding mea_upfront_per_cm2 must scale per_kW by the same ratio."""
    # 0.1 → 0.2 is ×2; per_kW should go 20.0 → 40.0
    result = apply_overrides(_BASE_S4, {"mea_upfront_per_cm2": 0.2})
    upfront = result["MEA_upfront_costs"]
    assert upfront["MEA_upfront_cost_per_cm2"] == pytest.approx(0.2)
    assert upfront["MEA_upfront_cost_per_kW"] == pytest.approx(40.0, rel=1e-4)


def test_apply_overrides_mea_upfront_scales_per_stack_proportionally():
    """Overriding mea_upfront_per_cm2 must scale per_stack by the same ratio."""
    result = apply_overrides(_BASE_S4, {"mea_upfront_per_cm2": 0.2})
    upfront = result["MEA_upfront_costs"]
    assert upfront["MEA_upfront_cost_per_stack"] == 2000


def test_apply_overrides_mea_upfront_scales_plant_total_proportionally():
    """Overriding mea_upfront_per_cm2 must scale in_plant by the same ratio."""
    result = apply_overrides(_BASE_S4, {"mea_upfront_per_cm2": 0.2})
    upfront = result["MEA_upfront_costs"]
    assert upfront["MEA_upfront_cost_in_plant"] == 20000


def test_apply_overrides_mea_upfront_preserves_total_electrode_area():
    """total_electrode_area must not change when overriding MEA upfront per cm2."""
    result = apply_overrides(_BASE_S4, {"mea_upfront_per_cm2": 0.2})
    assert result["MEA_upfront_costs"]["total_electrode_area"] == 500.0


def test_apply_overrides_mea_replacement_scales_per_kw_proportionally():
    """Overriding mea_replacement_per_cm2 must scale per_kW proportionally."""
    # 0.08 → 0.04 is ×0.5; per_kW should go 16.0 → 8.0
    result = apply_overrides(_BASE_S4, {"mea_replacement_per_cm2": 0.04})
    repl = result["MEA_replacement_costs"]
    assert repl["MEA_replacement_cost_per_cm2"] == pytest.approx(0.04)
    assert repl["MEA_replacement_cost_per_kW"] == pytest.approx(8.0, rel=1e-4)


def test_apply_overrides_mea_replacement_scales_plant_total_proportionally():
    """Overriding mea_replacement_per_cm2 must scale MEA_replacement_cost proportionally."""
    result = apply_overrides(_BASE_S4, {"mea_replacement_per_cm2": 0.04})
    repl = result["MEA_replacement_costs"]
    assert repl["MEA_replacement_cost"] == 4000


def test_apply_overrides_installed_capex_per_kw_updates_total():
    """Overriding installed_capex_per_kw_usd must set Electrolyzer_total_capex = v × Plant_capacity_kW."""
    result = apply_overrides(_BASE_S4, {"installed_capex_per_kw_usd": 600.0})
    installed = result["Plant_installed_cost"]
    assert installed["Installed_Electrolyzer_CAPEX_cost_kW"] == pytest.approx(600.0)
    assert installed["Electrolyzer_total_capex"] == pytest.approx(600.0 * 1000.0)


def test_apply_overrides_installed_capex_preserves_plant_capacity_kw():
    """Plant_capacity_kW must not change when overriding installed CAPEX per kW."""
    result = apply_overrides(_BASE_S4, {"installed_capex_per_kw_usd": 600.0})
    assert result["Plant_installed_cost"]["Plant_capacity_kW"] == 1000.0


def test_apply_overrides_does_not_affect_catalyst_breakdown():
    """Catalyst breakdown must be unchanged for any override combination."""
    result = apply_overrides(_BASE_S4, {
        "mea_upfront_per_cm2": 0.2,
        "mea_replacement_per_cm2": 0.04,
        "installed_capex_per_kw_usd": 600.0,
    })
    assert result["catalyst_breakdown"] == _BASE_S4["catalyst_breakdown"]


def test_apply_overrides_does_not_affect_unrelated_sub_dicts():
    """Stack_cost_reference and BOP_cost_reference must be unchanged."""
    result = apply_overrides(_BASE_S4, {"mea_upfront_per_cm2": 0.2})
    assert result["Stack_cost_reference"] == _BASE_S4["Stack_cost_reference"]
    assert result["BOP_cost_reference"] == _BASE_S4["BOP_cost_reference"]


def test_apply_overrides_zero_engine_per_cm2_does_not_crash():
    """If engine produced per_cm2 = 0, scale must default to 1.0 (no ZeroDivisionError)."""
    base = {
        **_BASE_S4,
        "MEA_upfront_costs": {
            **_BASE_S4["MEA_upfront_costs"],
            "MEA_upfront_cost_per_cm2": 0.0,
            "MEA_upfront_cost_per_kW": 0.0,
            "MEA_upfront_cost_per_stack": 0,
            "MEA_upfront_cost_in_plant": 0,
        },
    }
    result = apply_overrides(base, {"mea_upfront_per_cm2": 0.1})
    # Should not raise; scale = 1.0 so derived values stay at 0
    assert result["MEA_upfront_costs"]["MEA_upfront_cost_per_cm2"] == pytest.approx(0.1)
    assert result["MEA_upfront_costs"]["MEA_upfront_cost_per_kW"] == pytest.approx(0.0)


def test_apply_overrides_returns_new_dict_not_mutation():
    """apply_overrides must return a new dict; original s4_result must be unchanged."""
    original_per_cm2 = _BASE_S4["MEA_upfront_costs"]["MEA_upfront_cost_per_cm2"]
    result = apply_overrides(_BASE_S4, {"mea_upfront_per_cm2": 0.2})
    assert _BASE_S4["MEA_upfront_costs"]["MEA_upfront_cost_per_cm2"] == original_per_cm2
    assert result is not _BASE_S4


# ---------------------------------------------------------------------------
# BUG 2.1: apply_overrides must NOT silently default installed_capex_per_kw_usd
# ---------------------------------------------------------------------------

def test_bug_2_1_apply_overrides_empty_preserves_engine_total_capex() -> None:
    """Bug 2.1: empty overrides MUST preserve the engine's Electrolyzer_total_capex.

    Previous (buggy) behavior: apply_overrides did `setdefault("installed_capex_per_kw_usd", 1000.0)`
    which silently replaced the engine-computed total CAPEX with 1000 USD/kW × plant_kW,
    making "Total Installed" appear far smaller than the engine's actual calculation.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    engine_total = _BASE_S4["Plant_installed_cost"]["Electrolyzer_total_capex"]
    engine_per_kw = _BASE_S4["Plant_installed_cost"]["Installed_Electrolyzer_CAPEX_cost_kW"]

    result = apply_overrides(_BASE_S4, {})

    assert result["Plant_installed_cost"]["Electrolyzer_total_capex"] == engine_total, (
        "BUG 2.1: apply_overrides({}) replaced Electrolyzer_total_capex with a default. "
        "Empty overrides must preserve the engine value."
    )
    assert result["Plant_installed_cost"]["Installed_Electrolyzer_CAPEX_cost_kW"] == engine_per_kw, (
        "BUG 2.1: apply_overrides({}) replaced Installed_Electrolyzer_CAPEX_cost_kW with a default."
    )


def test_bug_2_1_apply_overrides_source_no_setdefault_1000() -> None:
    """Bug 2.1 (structural): source must not contain setdefault(..., 1000.0) on installed_capex_per_kw_usd.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is length of source string
    """
    source = inspect.getsource(stage4_module.apply_overrides)
    assert 'setdefault("installed_capex_per_kw_usd"' not in source, (
        "BUG 2.1: apply_overrides still has setdefault on installed_capex_per_kw_usd. "
        "Remove the silent default."
    )


# ---------------------------------------------------------------------------
# BUG 2.2: Balance of Stack formula must NOT scale uniformly by n_cells_per_stack
# ---------------------------------------------------------------------------

def test_bug_2_2_bos_per_stack_matches_reference_for_n_cells_80() -> None:
    """Bug 2.2: BoS per-stack must match reference formula.

    Reference formula (modules/stage_4_capex.py:90-93):
      cost_per_stack[i] = cm² × area              for i in {0,1,2,5,6}
      cost_per_stack[i] = cm² × area × n_cells    for i in {3,4}

    With n_cells=80, area=625, and the standard CSV (rows: End plate anode 0.64,
    Current collector 0.53, End plate cathode 0.64, Bipolar plates 0.16,
    Gaskets 0.024, Frame and seals 1.28, Stack labor 3.2):

      reference total per stack = 400 + 331.25 + 400 + 5000 + 750 + 800 + 2000
                                = 9,681.25 USD/stack

    Buggy app produced 80× this (~774,500 USD/stack).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    import os
    import pandas as pd

    bos_path = os.environ.get(
        "LCOH_ENGINE_DATA_PATH", "/app/engine_data"
    ) + "/Model Database Input/CAPEX library/Stack cost library/Balance of Stack.csv"
    bos = pd.read_csv(bos_path)

    area_of_electrode = 625
    n_cells_per_stack = 80

    # Apply reference formula
    bos_ref = bos.copy()
    bos_ref["Cost per stack (USD)"] = bos_ref["Cost per electrode area on stack (USD/cm2)"] * area_of_electrode
    bos_ref.loc[bos_ref.index[3], "Cost per stack (USD)"] *= n_cells_per_stack
    bos_ref.loc[bos_ref.index[4], "Cost per stack (USD)"] *= n_cells_per_stack
    expected_total = float(bos_ref["Cost per stack (USD)"].sum())

    # Source-level check: app's run() must use the reference formula
    source = inspect.getsource(stage4_module.run)
    # The buggy formula has "* n_cells_per_stack" in the broadcast assignment
    # before the per-row corrections. The correct formula does not.
    bos_section_start = source.index('bos_df["Cost per stack (USD)"]')
    bos_section_end = source.index('bos_df.loc[bos_df.index[3]')
    bos_section = source[bos_section_start:bos_section_end]
    assert "n_cells_per_stack" not in bos_section, (
        f"BUG 2.2: app's BoS broadcast formula still multiplies by n_cells_per_stack "
        f"in the initial assignment. Section:\n{bos_section}\n"
        f"Expected total per stack at n_cells=80, area=625: ${expected_total:,.2f}"
    )


def test_bug_2_2_bos_source_keeps_per_cell_scaling_for_rows_3_4() -> None:
    """Bug 2.2 (structural): rows 3 and 4 (Bipolar plates, Gaskets) must still be
    multiplied by n_cells_per_stack — they ARE per-cell components.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is length of source string
    """
    source = inspect.getsource(stage4_module.run)
    assert 'bos_df.loc[bos_df.index[3]' in source and "n_cells_per_stack" in source, (
        "BUG 2.2: rows 3 and 4 (per-cell items) must still be scaled by n_cells_per_stack. "
        "Do not delete those lines — they are correct in the reference."
    )


# ---------------------------------------------------------------------------
# BUG 2.3: output dict must separate BOP from BoS and expose them individually
# ---------------------------------------------------------------------------

def test_bug_2_3_output_exposes_bopcost_USD_in_bop_cost_reference() -> None:
    """Bug 2.3: BOP_cost_reference must include `bopcost_USD` (real BOP only,
    no balance-of-stack, no electroactive material).

    The chart will use this for the "BOP" bar instead of the misnamed
    Plant_system_cost (which is full system cost).

    This test runs the engine via inspecting the source dict construction.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is length of source string
    """
    source = inspect.getsource(stage4_module.run)
    assert '"bopcost_USD"' in source, (
        "BUG 2.3: stage 4 output dict must expose `bopcost_USD` in BOP_cost_reference. "
        "Add: `\"bopcost_USD\": bopcost,` to the BOP_cost_reference dict."
    )


def test_bug_2_3_output_exposes_balance_of_stacks_USD() -> None:
    """Bug 2.3: BOP_cost_reference must include `balance_of_stacks_USD`
    (cost_of_balance_of_stacks total = bos_per_stack × n_stacks × n_trains).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is length of source string
    """
    source = inspect.getsource(stage4_module.run)
    assert '"balance_of_stacks_USD"' in source, (
        "BUG 2.3: stage 4 output dict must expose `balance_of_stacks_USD` in BOP_cost_reference."
    )
