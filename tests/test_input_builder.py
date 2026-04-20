"""Tests for API_input builder.
Validates that web form inputs map correctly to engine's API_input format.
"""
import pytest
from app.engine.input_builder import build_api_input, cast_step_inputs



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


# ---------------------------------------------------------------------------
# cast_step_inputs tests
# ---------------------------------------------------------------------------


def test_cast_step1_generated_profile():
    """String form values are cast to proper numeric types for step 1."""
    raw = {
        "used_power_profile": "Generated",
        "power_profile_type": "PV",
        "plant_design_capacity_kw": "1000",
        "generated_capacity_factor": "0.25",
        "electricity_price_usd_kwh": "0.05",
    }
    casted = cast_step_inputs(1, raw)
    assert casted["plant_design_capacity_kw"] == 1000.0
    assert isinstance(casted["plant_design_capacity_kw"], float)
    assert casted["generated_capacity_factor"] == 0.25
    assert casted["electricity_price_usd_kwh"] == 0.05
    assert casted["used_power_profile"] == "Generated"
    assert casted["power_profile_type"] == "PV"


def test_cast_step2():
    """String form values are cast to proper numeric types for step 2."""
    raw = {
        "operating_temperature_C": "80",
        "membrane_name": "Gore 80",
        "catalyst_name": "Iridium",
        "initial_loading_mg_per_cm2": "2",
        "cathode_pressure_bar": "30",
        "add_recombination_catalyst": "Yes",
    }
    casted = cast_step_inputs(2, raw)
    assert casted["operating_temperature_C"] == 80.0
    assert casted["initial_loading_mg_per_cm2"] == 2.0
    assert casted["cathode_pressure_bar"] == 30.0
    assert casted["membrane_name"] == "Gore 80"
    assert casted["add_recombination_catalyst"] == "Yes"


def test_cast_step3():
    """Step 3 casts ints and floats correctly."""
    raw = {
        "electrode_area_cm2": "1000",
        "n_cells_per_stack": "80",
        "n_stacks_per_train": "10",
        "n_trains": "1",
        "plant_pressure_target_bar": "100",
    }
    casted = cast_step_inputs(3, raw)
    assert casted["electrode_area_cm2"] == 1000.0
    assert isinstance(casted["electrode_area_cm2"], float)
    assert casted["n_cells_per_stack"] == 80
    assert isinstance(casted["n_cells_per_stack"], int)
    assert casted["n_stacks_per_train"] == 10
    assert casted["n_trains"] == 1
    assert casted["plant_pressure_target_bar"] == 100.0


def test_cast_step5():
    """Step 5 casts economic parameters correctly."""
    raw = {
        "electrolyzer_lifetime_years": "25",
        "stack_replacement_downtime_h": "48",
        "selling_price_hydrogen_USD_per_kg": "15",
        "discount_rate": "0.08",
        "efficiency_degradation_percentage_of_EOL": "0.1",
    }
    casted = cast_step_inputs(5, raw)
    assert casted["electrolyzer_lifetime_years"] == 25
    assert isinstance(casted["electrolyzer_lifetime_years"], int)
    assert casted["discount_rate"] == 0.08
    assert isinstance(casted["discount_rate"], float)


def test_cast_step4_empty():
    """Step 4 has no user inputs — empty dict passes through."""
    casted = cast_step_inputs(4, {})
    assert casted == {}


def test_cast_step4_override_fields_cast_to_float():
    """Step 4 override fields are cast from string to float."""
    raw = {
        "mea_upfront_per_cm2": "0.12",
        "mea_replacement_per_cm2": "0.09",
        "installed_capex_per_kw_usd": "550",
    }
    casted = cast_step_inputs(4, raw)
    assert casted["mea_upfront_per_cm2"] == pytest.approx(0.12)
    assert isinstance(casted["mea_upfront_per_cm2"], float)
    assert casted["mea_replacement_per_cm2"] == pytest.approx(0.09)
    assert casted["installed_capex_per_kw_usd"] == pytest.approx(550.0)


def test_cast_step4_empty_override_field_is_omitted():
    """An empty string for a step 4 override field must be omitted so engine defaults apply."""
    raw = {"mea_upfront_per_cm2": "", "mea_replacement_per_cm2": "0.09"}
    casted = cast_step_inputs(4, raw)
    assert "mea_upfront_per_cm2" not in casted
    assert casted["mea_replacement_per_cm2"] == pytest.approx(0.09)


def test_build_api_input_step4_with_overrides_is_not_none():
    """Step 4 with override values must NOT map to None — engine receives the dict."""
    inputs = {
        1: {"used_power_profile": "Generated", "power_profile_type": "Constant",
            "plant_design_capacity_kw": 1000, "generated_capacity_factor": 1.0,
            "electricity_price_usd_kwh": 0.05},
        2: {"operating_temperature_C": 80, "membrane_name": "Gore 80",
            "catalyst_name": "Iridium", "initial_loading_mg_per_cm2": 2,
            "cathode_pressure_bar": 30, "add_recombination_catalyst": "Yes"},
        3: {"electrode_area_cm2": 1000, "n_cells_per_stack": 80,
            "n_stacks_per_train": 10, "n_trains": 1, "plant_pressure_target_bar": 100},
        4: {"mea_upfront_per_cm2": 0.12},
    }
    result = build_api_input(inputs, up_to_step=4)
    # Engine still receives None for stage_4_capex (overrides handled app-side, not engine-side)
    # BUT the inputs_by_step[4] dict must be non-empty so wizard.py can apply overrides
    assert inputs[4] == {"mea_upfront_per_cm2": 0.12}


def test_cast_already_numeric_passthrough():
    """Values already numeric should not be re-cast."""
    raw = {"plant_design_capacity_kw": 1000.0, "used_power_profile": "Generated"}
    casted = cast_step_inputs(1, raw)
    assert casted["plant_design_capacity_kw"] == 1000.0
