"""Stage 5: LCOH scenario — degradation loop + economics.

Runs the plant until end-of-life, then calculates yearly balances
and levelized cost of hydrogen.

Reference: base_refcode_doNotModify/modules/stage_5_LCOH_scenario.py

Cyclomatic complexity: run = 4
Algorithmic complexity: O(T) where T is total operation hours until EOL
"""
from __future__ import annotations

from typing import Any

from app.engine.stages._engine_imports import setup_engine_path


def run(
    plant_obj: Any,
    bol_yearly_hydrogen_production: float,
    capex_dict_result: dict[str, Any],
    operation_data_tuples_list: list[tuple],
    operation_data_length_h: int,
    inputs: dict[str, Any],
) -> dict[str, Any]:
    """Execute stage 5: degradation simulation + LCOH economics.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(T) where T is total operation hours until EOL

    Parameters
    ----------
    plant_obj:
        Plant_operation object from stage 3 (mutated in-place during simulation).
    bol_yearly_hydrogen_production:
        BOL yearly hydrogen production from stage 3.
    capex_dict_result:
        CAPEX breakdown from stage 4.
    operation_data_tuples_list:
        Operation data tuples from stage 1.
    operation_data_length_h:
        Length of operation data in hours (24 for daily, 8760 for yearly).
    inputs:
        Form data with keys: electrolyzer_lifetime_years,
        stack_replacement_downtime_h, selling_price_hydrogen_USD_per_kg,
        discount_rate, efficiency_degradation_percentage_of_EOL.

    Returns
    -------
    dict with keys: Model_data (operation log), LCOH_calculation.
    """
    setup_engine_path()
    from modules.yearly_operation import yearly_balances
    from modules.economics import economics

    electrolyzer_lifetime_years = inputs["electrolyzer_lifetime_years"]
    stack_replacement_downtime_h = inputs["stack_replacement_downtime_h"]
    selling_price = inputs["selling_price_hydrogen_USD_per_kg"]
    discount_rate = inputs["discount_rate"]
    efficiency_degradation_pct = inputs["efficiency_degradation_percentage_of_EOL"]

    # Degradation loop — run until efficiency drops below threshold
    membrane_eol_pct = 0.3
    degradation_chosen_hour = 12

    bol_efficiency = float(
        plant_obj.operation_simulation_log[degradation_chosen_hour]["Stack efficiency (kWh/kg H2)"]
    )
    operation_time = 24
    max_simulation_hours = int(electrolyzer_lifetime_years * 8760)

    efficiency_on_chosen_hour = bol_efficiency
    # Stack efficiency (kWh/kg H2) increases with degradation (higher = worse),
    # so EOL is when it exceeds (1 + pct) * bol_efficiency.
    while efficiency_on_chosen_hour < (1 + efficiency_degradation_pct) * bol_efficiency:
        plant_obj.hourly_operation_method(
            operation_time,
            operation_data_tuples_list[operation_time % operation_data_length_h],
        )
        operation_time += 1

        if operation_time > max_simulation_hours:
            break

        latest_time_at_chosen_hour = (int(operation_time / 24) - 1) * 24 + degradation_chosen_hour
        efficiency_on_chosen_hour = float(
            plant_obj.operation_simulation_log[latest_time_at_chosen_hour][
                "Stack efficiency (kWh/kg H2)"
            ]
        )

    # Yearly balances — returns (df, first_year_h2, first_year_water)
    yearly_balances_df, _first_year_h2, _first_year_water = yearly_balances(
        plant_obj.operation_simulation_log,
        capex_dict_result,
        stack_replacement_downtime_h,
        electrolyzer_lifetime_years,
    )

    # Economics
    om_cost_per_year = capex_dict_result["Operation_and_maintenance_cost"][
        "Operation_and_maintenance_cost_USD_per_year"
    ]
    total_capex = capex_dict_result["Plant_installed_cost"]["Electrolyzer_total_capex"]

    lcoh_calculation = economics(
        yearly_balances_df,
        bol_yearly_hydrogen_production,
        discount_rate,
        electrolyzer_lifetime_years,
        om_cost_per_year,
        selling_price,
        total_capex,
    )

    return {
        "Model_data": plant_obj.operation_simulation_log,
        "LCOH_calculation": lcoh_calculation,
    }
