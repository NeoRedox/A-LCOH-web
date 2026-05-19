"""Tests for _prune_case_result_summary helper.

The prune helper drops bulky time-series arrays (chart_deg_*, chart_lt_*,
chart_drift_*, table_*, etc.) while preserving every scalar KPI so the
optimization mesh export can match refcode `scenarios_compilation.csv`.
"""
from __future__ import annotations

from app.tasks.finalize_optimization import _prune_case_result_summary


def test_prune_drops_lists_and_keeps_scalars():
    fat = {
        "eol_hours": 22991,
        "eol_final_hfr": 0.065083,
        "eol_lifetime_years": 2.6,
        "voltage_drift_uvh": 12.4,
        "first_year_h2_production_kg": 91234.0,
        "net_actual_value_musd": 42.7,
        "contributions": {
            "electricity_LCOH_contribution": 1.91,
            "CAPEX_LCOH_contribution": 2.81,
            "stackreposition_LCOH_contribution": 1.97,
            "OandM_LCOH_contribution": 0.52,
        },
        "chart_deg_hours": [0.0, 76.0, 153.0, 229.0],
        "chart_v_drift_hours": [1.0, 2.0, 3.0],
        "chart_lt_cell_voltage": list(range(100)),
        "table_operation_data": [{"hour": 0, "power_kw": 100}],
    }
    pruned = _prune_case_result_summary(fat)

    # All scalars survive
    assert pruned["eol_hours"] == 22991
    assert pruned["eol_final_hfr"] == 0.065083
    assert pruned["eol_lifetime_years"] == 2.6
    assert pruned["voltage_drift_uvh"] == 12.4
    assert pruned["first_year_h2_production_kg"] == 91234.0
    assert pruned["net_actual_value_musd"] == 42.7

    # Nested dict (contributions) survives intact
    assert pruned["contributions"]["electricity_LCOH_contribution"] == 1.91
    assert pruned["contributions"]["CAPEX_LCOH_contribution"] == 2.81

    # Every list is dropped
    for k, v in fat.items():
        if isinstance(v, list):
            assert k not in pruned, f"Expected list-valued key {k!r} to be dropped"


def test_prune_passthrough_for_sparse_input():
    """Only scalars present? Output equals input."""
    sparse = {"eol_hours": 100, "eol_final_hfr": 0.5}
    assert _prune_case_result_summary(sparse) == sparse


def test_prune_none_input_returns_empty_dict():
    assert _prune_case_result_summary(None) == {}


def test_prune_idempotent():
    """f(f(x)) == f(x)."""
    sample = {
        "eol_hours": 1,
        "voltage_drift_uvh": 8.0,
        "contributions": {"electricity_LCOH_contribution": 1.0},
        "chart_deg_hours": [0, 1, 2],
    }
    once = _prune_case_result_summary(sample)
    twice = _prune_case_result_summary(once)
    assert once == twice
    assert "chart_deg_hours" not in once
    assert once["voltage_drift_uvh"] == 8.0
