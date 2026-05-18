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
                "Open circuit voltage (V)": [1.23, 1.23, 1.23],
                "HFR free Voltage (V)": [1.4, 1.5, 1.55],
                "Cell Voltage (V)": [1.5, 1.6, 1.7],
            },
            "crossover_curve": {
                "Current density (A/cm2)": [0.25, 0.5],
                "H2 crossover flux (mmol/m2s)": [0.1, 0.2],
                "Percentage of H2 in O2 without GRC": [2.0, 1.0],
                "Percentage of H2 in O2 with GRC": [1.5, 0.8],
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
    def _make_step3_row(hour: int, power: float) -> dict:
        return {
            "Operation time (h)": hour,
            "Time of the day (h)": hour,
            "Plant power input (kW)": power,
            "Current density (A/cm2)": 1.5,
            "Price of electricity ($USD/kWh)": 0.05,
            "Stacks energy consumption per train (kWh)": power * 0.9,
            "Pump power per train (kW)": 5.0,
            "Main cooler power per train (kW)": 3.0,
            "Compression power per train (kW)": 10.0,
            "Compression cooling power (kW)": 1.0,
            "Plant H2 generation (kg H2)": 2.0,
            "Plant energy consumption (kWh)": power,
            "BOP energy and mass balances": bop_streams,
        }

    raw = {
        "Model_data": [_make_step3_row(0, 1000.0), _make_step3_row(1, 1500.0)],
        "accumulated_data": [
            {
                "Accumulated hydrogen generation (kg H2)": 4.0,
                "Accumulated energy consumption (kWh)": 2500.0,
                "Accumulated electricity cost ($USD)": 125.0,
            }
        ],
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


def test_extract_step5_counts_shutdowns():
    """n_shutdowns = count of transitions where CD goes from >0 to <=0.

    A "shutdown" is any time the plant stops operating (current density
    crosses zero from positive to zero/negative).
    """
    # CD pattern: idle → on → idle → on → idle  → 2 shutdowns
    cd_series = [0.0, 0.5, 0.7, 0.0, 0.0, 0.6, 0.0]

    def _row(hour: int, cd: float) -> dict:
        return {
            "Operation time (h)": hour,
            "Time of the day (h)": hour % 24,
            "Plant power input (kW)": 1000.0,
            "Cell voltage (V)": 1.5,
            "HFR free cell voltage (V)": 1.4,
            "Current density (A/cm2)": cd,
            "Loading (mg/cm2)": 1.0,
            "Membrane Thickness (cm)": 0.005,
            "Percentage of H2 in O2 after GRC": 0.001,
            "Plant H2 generation (kg H2)": cd * 10,
            "HFR of cell (ohm*cm2)": 0.1,
            "Stack efficiency (kWh/kg H2)": 50.0,
        }

    raw = {
        "Model_data": [_row(i, cd) for i, cd in enumerate(cd_series)],
        "LCOH_calculation": {
            "LCOH ($USD/kg)": 5.0,
            "contributions_dict": {"CAPEX_LCOH_contribution": 2.0},
            "LCOH_data": [
                {
                    "Project time (years)": 1,
                    "Levelyzed electricity cost ($USD)": 100.0,
                    "Levelyzed Capital expenses ($USD)": 50.0,
                    "Levelyzed replacement cost ($USD)": 10.0,
                    "Levelyzed O&M costs ($USD)": 5.0,
                    "Accumulated levelized margin (M$USD)": -0.5,
                    "Amount of hydrogen produced (kg)": 1000.0,
                    "Levelyzed amount of H2 produced (kg)": 900.0,
                },
            ],
        },
    }
    summary, _ = extract_step_output(step_number=5, raw_results=raw)
    assert summary["n_shutdowns"] == 2


def test_extract_step3_exposes_compression_cooling_power_series():
    """Step 3 must expose the compression-cooling-power BOP series.

    Regression test for the bug where the PDF report's BOP hourly table
    rendered the "Comp. cooling" column as a literal 0.0 because the
    extractor never read the engine's "Compression cooling power (kW)"
    column from the modeling dataframe (state_modeling.py:109 emits it).
    """
    def _make_row(hour: int, comp_cooling: float) -> dict:
        return {
            "Operation time (h)": hour,
            "Time of the day (h)": hour,
            "Plant power input (kW)": 1000.0,
            "Current density (A/cm2)": 1.5,
            "Price of electricity ($USD/kWh)": 0.05,
            "Stacks energy consumption per train (kWh)": 900.0,
            "Pump power per train (kW)": 5.0,
            "Main cooler power per train (kW)": 3.0,
            "Compression power per train (kW)": 10.0,
            "Compression cooling power (kW)": comp_cooling,
            "Plant H2 generation (kg H2)": 2.0,
            "Plant energy consumption (kWh)": 1000.0,
            "BOP energy and mass balances": [],
        }

    raw = {
        "Model_data": [_make_row(0, 1.5), _make_row(1, 2.5), _make_row(2, 3.5)],
        "accumulated_data": [
            {
                "Accumulated hydrogen generation (kg H2)": 6.0,
                "Accumulated energy consumption (kWh)": 3000.0,
                "Accumulated electricity cost ($USD)": 150.0,
            }
        ],
        "BOL_yearly_hydrogen_production": 18250.0,
    }
    summary, _artifacts = extract_step_output(step_number=3, raw_results=raw)

    assert "chart_pp_compression_cooling_power" in summary, (
        "extractor must expose 'Compression cooling power (kW)' series"
    )
    series = summary["chart_pp_compression_cooling_power"]
    assert series == [1.5, 2.5, 3.5]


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

    def _make_step5_row(hour: int, power: float) -> dict:
        return {
            "Operation time (h)": hour,
            "Time of the day (h)": hour % 24,
            "Plant power input (kW)": power,
            "Cell voltage (V)": 1.8,
            "HFR free cell voltage (V)": 1.6,
            "Current density (A/cm2)": 1.5,
            "Loading (mg/cm2)": 2.0,
            "Membrane Thickness (cm)": 0.018,
            "Percentage of H2 in O2 after GRC": 1.0,
            "Plant H2 generation (kg H2)": 2.0,
            "HFR of cell (ohm*cm2)": 0.1,
            "Stack efficiency (kWh/kg H2)": 55.0,
        }

    raw = {
        "Model_data": [_make_step5_row(0, 1000.0), _make_step5_row(1, 1500.0)],
        "LCOH_calculation": {
            "LCOH ($USD/kg)": 5.2,
            "contributions_dict": {
                "electricity_LCOH_contribution": 2.1,
                "CAPEX_LCOH_contribution": 1.5,
            },
            "LCOH_data": [
                {
                    "Project time (years)": 1,
                    "Levelyzed electricity cost ($USD)": 100.0,
                    "Levelyzed Capital expenses ($USD)": 50.0,
                    "Levelyzed replacement cost ($USD)": 10.0,
                    "Levelyzed O&M costs ($USD)": 5.0,
                    "Accumulated levelized margin (M$USD)": -0.5,
                    "Amount of hydrogen produced (kg)": 1000.0,
                    "Levelyzed amount of H2 produced (kg)": 900.0,
                },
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
