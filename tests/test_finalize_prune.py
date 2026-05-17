"""Tests for _prune_case_result_summary helper."""
from __future__ import annotations

from app.tasks.finalize_optimization import _prune_case_result_summary


def test_prune_keeps_scalars_and_contributions():
    fat = {
        "eol_hours": 22991,
        "eol_final_hfr": 0.065083,
        "contributions": {
            "electricity_LCOH_contribution": 1.91,
            "CAPEX_LCOH_contribution": 2.81,
            "stackreposition_LCOH_contribution": 1.97,
            "OandM_LCOH_contribution": 0.52,
        },
        "chart_deg_hours": [0.0, 76.0, 153.0, 229.0],
        "chart_v_drift_hours": [1.0, 2.0, 3.0],
        "other_array_field": list(range(100)),
        "another_scalar_we_dont_want": 42,
    }
    pruned = _prune_case_result_summary(fat)
    assert set(pruned.keys()) == {"eol_hours", "eol_final_hfr", "contributions"}
    assert pruned["eol_hours"] == 22991
    assert pruned["eol_final_hfr"] == 0.065083
    assert pruned["contributions"]["electricity_LCOH_contribution"] == 1.91


def test_prune_missing_keys_default_to_none():
    sparse = {"eol_hours": 100}
    pruned = _prune_case_result_summary(sparse)
    assert pruned["eol_hours"] == 100
    assert pruned["eol_final_hfr"] is None
    assert pruned["contributions"] is None


def test_prune_none_input_returns_empty_shape():
    pruned = _prune_case_result_summary(None)
    assert pruned == {"eol_hours": None, "eol_final_hfr": None, "contributions": None}


def test_prune_idempotent_on_already_pruned_dict():
    already = {
        "eol_hours": 1,
        "eol_final_hfr": 0.1,
        "contributions": {"electricity_LCOH_contribution": 1.0},
    }
    pruned = _prune_case_result_summary(already)
    # Idempotency: same scalars + contributions preserved; contributions
    # dict's keys are restricted to the canonical 4 (others normalized to None)
    assert pruned["eol_hours"] == 1
    assert pruned["eol_final_hfr"] == 0.1
    assert pruned["contributions"]["electricity_LCOH_contribution"] == 1.0
    assert pruned["contributions"]["CAPEX_LCOH_contribution"] is None
