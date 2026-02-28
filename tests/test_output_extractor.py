"""Tests for output extractor.
Validates that raw engine outputs are split into summary (DB) + artifacts (files).
"""
import json

import pytest
import pandas as pd

from app.engine.output_extractor import extract_step_output


def test_extract_step1_produces_summary_and_parquet():
    """Step 1 raw output produces summary with KPIs and operation_data parquet."""
    raw = {
        "representative_length_h": 24,
        "profile_time_interval_h": 1,
        "max_power_kw": 3500.0,
        "operation_data": [
            (0, 0, -1, 0.0, 0.03),
            (1, 1, -1, 100.0, 0.03),
            (2, 2, -1, 500.0, 0.03),
        ],
    }
    summary, artifacts = extract_step_output(step_number=1, raw_results=raw)
    assert summary["max_power_kw"] == 3500.0
    assert summary["representative_length_h"] == 24
    assert summary["n_rows"] == 3
    assert "avg_power_kw" in summary
    assert "operation_data.parquet" in artifacts
    # Verify parquet is valid by reading it back
    import io

    df = pd.read_parquet(io.BytesIO(artifacts["operation_data.parquet"]))
    assert len(df) == 3
    assert "Power input (kW)" in df.columns


def test_extract_step2_produces_curves():
    """Step 2 produces polarization and crossover curve parquets."""
    raw = {
        "output": {
            "membrane": {"name": "Gore 80", "thickness_cm": 0.008},
            "catalyst": {"name": "Iridium", "loading": 2.0},
            "electrolysis_cell": {"cathode_pressure": 30},
            "polarization_curve": {
                "Current density": [0.1, 0.2, 0.3],
                "Cell Voltage (V)": [1.5, 1.6, 1.7],
            },
            "crossover_curve": {
                "Current density (A/cm2)": [0.25, 0.5],
                "H2 crossover flux (mmol/m2s)": [0.1, 0.2],
            },
        }
    }
    summary, artifacts = extract_step_output(step_number=2, raw_results=raw)
    assert summary["membrane"]["name"] == "Gore 80"
    assert "polarization_curve.parquet" in artifacts
    assert "crossover_curve.parquet" in artifacts


def test_extract_step3_separates_bop():
    """Step 3 must separate BOP column from modeling data into its own file."""
    bop_streams = [
        {"Stream": "S-101", "Flow (kg/h)": 100.0},
        {"Stream": "S-102", "Flow (kg/h)": 200.0},
    ]
    raw = {
        "Model_data": [
            {
                "Operation time (h)": 0,
                "Plant power input (kW)": 1000.0,
                "BOP energy and mass balances": bop_streams,
            },
            {
                "Operation time (h)": 1,
                "Plant power input (kW)": 1500.0,
                "BOP energy and mass balances": bop_streams,
            },
        ],
        "accumulated_data": {"total_h2_kg": 50.0},
        "BOL_yearly_hydrogen_production": 18250.0,
    }
    summary, artifacts = extract_step_output(step_number=3, raw_results=raw)
    assert summary["BOL_yearly_hydrogen_production"] == 18250.0
    assert "modeling_data.parquet" in artifacts
    assert "bop_streams.json" in artifacts
    # Verify BOP column is NOT in the parquet
    import io

    df = pd.read_parquet(io.BytesIO(artifacts["modeling_data.parquet"]))
    assert "BOP energy and mass balances" not in df.columns
    assert "Plant power input (kW)" in df.columns
    # Verify BOP JSON is valid
    bop = json.loads(artifacts["bop_streams.json"])
    assert "0" in bop  # keyed by hour index


def test_extract_step4_no_artifacts():
    """Step 4 CAPEX is small enough to live entirely in summary."""
    raw = {
        "MEA_upfront_costs": {"cost_per_cm2": 0.5, "total_cost": 1000},
        "Plant_installed_cost": {"capex_per_kw": 500, "total": 50000},
        "Operation_and_maintenance_cost": {"yearly": 5000},
    }
    summary, artifacts = extract_step_output(step_number=4, raw_results=raw)
    assert summary["MEA_upfront_costs"]["total_cost"] == 1000
    assert len(artifacts) == 0


def test_extract_step5_produces_lcoh_parquets():
    """Step 5 produces operation_log and lcoh_yearly parquets."""
    raw = {
        "Model_data": [
            {"Operation time (h)": 0, "Plant power input (kW)": 1000.0},
            {"Operation time (h)": 1, "Plant power input (kW)": 1500.0},
        ],
        "LCOH_calculation": {
            "LCOH ($USD/kg)": 5.2,
            "contributions_dict": {
                "electricity_LCOH_contribution": 2.1,
                "CAPEX_LCOH_contribution": 1.5,
            },
            "LCOH_data": [
                {"Project time (years)": 0, "LCOH": 8.0},
                {"Project time (years)": 1, "LCOH": 5.2},
            ],
        },
    }
    summary, artifacts = extract_step_output(step_number=5, raw_results=raw)
    assert summary["lcoh_usd_per_kg"] == 5.2
    assert summary["contributions"]["electricity_LCOH_contribution"] == 2.1
    assert "operation_log.parquet" in artifacts
    assert "lcoh_yearly.parquet" in artifacts


def test_extract_step6_produces_scenario_json():
    """Step 6 consolidation produces scenario_results.json."""
    raw = {"meta": {"status": "succeeded"}, "kpis": {"lcoh": 5.2}}
    summary, artifacts = extract_step_output(step_number=6, raw_results=raw)
    assert summary["status"] == "consolidated"
    assert "scenario_results.json" in artifacts
    parsed = json.loads(artifacts["scenario_results.json"])
    assert parsed["meta"]["status"] == "succeeded"


def test_extract_invalid_step_raises():
    """Invalid step number should raise ValueError."""
    with pytest.raises(ValueError, match="No extractor for step"):
        extract_step_output(step_number=99, raw_results={})
