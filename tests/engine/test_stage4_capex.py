"""Tests for stage4_capex.apply_overrides.

TDD tests for CAPEX adjustable override inputs feature.
Verifies that apply_overrides applies ratio-based scaling for MEA costs
and direct multiplication for installed CAPEX per kW.

Cyclomatic complexity: each test = 1
Algorithmic complexity: O(1) — all tests operate on fixed-size dicts
"""
from __future__ import annotations

import pytest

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
