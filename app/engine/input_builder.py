"""Converts web wizard form inputs into the engine's API_input dict format.

The scientific engine expects a specific dict structure with keys like
``stage_0_session``, ``stage_1_power_profile``, etc.  This module bridges
the gap between the flat per-step dicts collected by the web wizard and
that expected structure.

Cyclomatic complexity: build_api_input = 3, cast_step_inputs = 3
Algorithmic complexity: build_api_input = O(N), cast_step_inputs = O(F)
"""
from __future__ import annotations

from typing import Any

# Mapping from wizard step number to the engine's expected dict key.
STEP_TO_STAGE_KEY: dict[int, str] = {
    1: "stage_1_power_profile",
    2: "stage_2_cell_design",
    3: "stage_3_plant_design",
    4: "stage_4_capex",
    5: "stage_5_LCOH_scenario",
}


def build_api_input(
    inputs_by_step: dict[int, dict[str, Any]],
    *,
    up_to_step: int,
    session_id: str = "web_session",
) -> dict[str, Any]:
    """Build the engine ``API_input`` dict from per-step wizard data.

    Parameters
    ----------
    inputs_by_step:
        Mapping of wizard step number (1-5) to form field values.
    up_to_step:
        The highest step number to include in the output.  Stages beyond
        this are omitted entirely.
    session_id:
        Identifier stored in ``stage_0_session``.  Defaults to
        ``"web_session"``.

    Returns
    -------
    dict[str, Any]
        A dict matching the engine's ``API_input`` schema, ready to be
        passed to the calculation engine.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(N) where N is the number of steps
    """
    api_input: dict[str, Any] = {
        "stage_0_session": {"session_id": session_id},
    }

    for step_num in range(1, up_to_step + 1):
        stage_key = STEP_TO_STAGE_KEY[step_num]
        step_data = inputs_by_step.get(step_num, {})
        # Engine convention: an empty dict means "use defaults" and is
        # represented as None (applies to step 4 / CAPEX).
        api_input[stage_key] = step_data if step_data else None

    return api_input


# ---------------------------------------------------------------------------
# Type casting for form string values
# ---------------------------------------------------------------------------

# Per-step schemas: field_name -> cast function.
# Fields not listed pass through as-is (strings, file refs, etc.).
_STEP_TYPE_SCHEMAS: dict[int, dict[str, type]] = {
    1: {
        "plant_design_capacity_kw": float,
        "generated_capacity_factor": float,
        "electricity_price_usd_kwh": float,
    },
    2: {
        "operating_temperature_C": float,
        "initial_loading_mg_per_cm2": float,
        "cathode_pressure_bar": float,
    },
    3: {
        "electrode_area_cm2": float,
        "n_cells_per_stack": int,
        "n_stacks_per_train": int,
        "n_trains": int,
        "plant_pressure_target_bar": float,
    },
    4: {
        "mea_upfront_per_cm2":        float,
        "mea_replacement_per_cm2":    float,
        "installed_capex_per_kw_usd": float,
        "extra_cost_usd":             float,
    },
    5: {
        "electrolyzer_lifetime_years": int,
        "stack_replacement_downtime_h": int,
        "selling_price_hydrogen_USD_per_kg": float,
        "discount_rate": float,
        "efficiency_degradation_percentage_of_EOL": float,
    },
}


def cast_step_inputs(step_number: int, raw: dict[str, Any]) -> dict[str, Any]:
    """Cast string form values to the types expected by the engine.

    Fields not present in the schema for the given step pass through
    unchanged (e.g. string selects, file references).  Empty strings for
    typed fields are omitted so the engine can apply its own defaults
    (e.g. via dict.get(key, default)).

    Cyclomatic complexity: 4
    Algorithmic complexity: O(F) where F is the number of fields in raw
    """
    schema = _STEP_TYPE_SCHEMAS.get(step_number, {})
    casted: dict[str, Any] = {}
    for key, value in raw.items():
        type_fn = schema.get(key)
        if type_fn is not None and isinstance(value, str):
            if value.strip():
                casted[key] = type_fn(value)
            # else: empty string — omit key so engine defaults apply
        else:
            casted[key] = value
    return casted
