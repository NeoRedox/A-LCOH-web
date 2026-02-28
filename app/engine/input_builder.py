"""Converts web wizard form inputs into the engine's API_input dict format.

The scientific engine expects a specific dict structure with keys like
``stage_0_session``, ``stage_1_power_profile``, etc.  This module bridges
the gap between the flat per-step dicts collected by the web wizard and
that expected structure.

Cyclomatic complexity: build_api_input = 3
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
