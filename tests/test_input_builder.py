"""Tests for API_input builder.
Validates that web form inputs map correctly to engine's API_input format.
"""
import pytest
from app.engine.input_builder import build_api_input


def test_build_api_input_always_has_stage_0():
    """Every API_input must have stage_0_session."""
    result = build_api_input({1: {"used_power_profile": "Generated"}}, up_to_step=1)
    assert "stage_0_session" in result
    assert "session_id" in result["stage_0_session"]


def test_build_api_input_step1_generated():
    """Step 1 with Generated profile maps correctly."""
    inputs = {1: {
        "used_power_profile": "Generated",
        "power_profile_type": "PV",
        "plant_design_capacity_kw": 3500,
        "generated_capacity_factor": 0.25,
        "electricity_price_usd_kwh": 0.03,
    }}
    result = build_api_input(inputs, up_to_step=1)
    assert result["stage_1_power_profile"]["used_power_profile"] == "Generated"
    assert result["stage_1_power_profile"]["plant_design_capacity_kw"] == 3500


def test_build_api_input_step4_none_when_empty():
    """Step 4 with empty dict should map to None (engine expects None for default CAPEX)."""
    inputs = {
        1: {"used_power_profile": "Generated", "power_profile_type": "Constant",
            "plant_design_capacity_kw": 1000, "generated_capacity_factor": 1.0,
            "electricity_price_usd_kwh": 0.05},
        2: {"operating_temperature_C": 80, "membrane_name": "Gore 80",
            "catalyst_name": "Iridium", "initial_loading_mg_per_cm2": 2,
            "cathode_pressure_bar": 30, "add_recombination_catalyst": "Yes"},
        3: {"electrode_area_cm2": 1000, "n_cells_per_stack": 80,
            "n_stacks_per_train": 10, "n_trains": 1, "plant_pressure_target_bar": 100},
        4: {},
    }
    result = build_api_input(inputs, up_to_step=4)
    assert result["stage_4_capex"] is None


def test_build_api_input_step5_full():
    """Full scenario with all 5 steps."""
    inputs = {
        1: {"used_power_profile": "Generated", "power_profile_type": "Constant",
            "plant_design_capacity_kw": 1000, "generated_capacity_factor": 1.0,
            "electricity_price_usd_kwh": 0.05},
        2: {"operating_temperature_C": 80, "membrane_name": "Gore 80",
            "catalyst_name": "Iridium", "initial_loading_mg_per_cm2": 2,
            "cathode_pressure_bar": 30, "add_recombination_catalyst": "Yes"},
        3: {"electrode_area_cm2": 1000, "n_cells_per_stack": 80,
            "n_stacks_per_train": 10, "n_trains": 1, "plant_pressure_target_bar": 100},
        4: {},
        5: {"electrolyzer_lifetime_years": 25, "stack_replacement_downtime_h": 48,
            "selling_price_hydrogen_USD_per_kg": 15, "discount_rate": 0.08,
            "efficiency_degradation_percentage_of_EOL": 0.1},
    }
    result = build_api_input(inputs, up_to_step=5)
    assert result["stage_5_LCOH_scenario"]["discount_rate"] == 0.08
    assert result["stage_4_capex"] is None
    assert result["stage_1_power_profile"]["used_power_profile"] == "Generated"


def test_build_api_input_custom_session_id():
    """session_id parameter should be used in stage_0."""
    result = build_api_input(
        {1: {"used_power_profile": "Generated"}},
        up_to_step=1,
        session_id="my_session",
    )
    assert result["stage_0_session"]["session_id"] == "my_session"


def test_build_api_input_only_includes_up_to_step():
    """Should not include stages beyond up_to_step."""
    inputs = {
        1: {"used_power_profile": "Generated"},
        2: {"operating_temperature_C": 80},
        3: {"electrode_area_cm2": 1000},
    }
    result = build_api_input(inputs, up_to_step=2)
    assert "stage_1_power_profile" in result
    assert "stage_2_cell_design" in result
    assert "stage_3_plant_design" not in result
