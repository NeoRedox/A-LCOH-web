"""Yearly balance calculation over the electrolyzer lifetime.

Port of docs/reference_code/A-LCOH-software/modules/yearly_operation.py (Roberto).
Works with operation_simulation_log (list[dict]) and capex_dict_result.
No dependency on plant or cell objects — pure data processing.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def yearly_balances(
    record_log: list[dict[str, Any]],
    capex_dict_result: dict[str, Any],
    stack_replacement_downtime_h: float = 2 * 7 * 24,
    electrolyzer_lifetime_years: int = 25,
) -> tuple[pd.DataFrame, float, float]:
    """Simulate lifetime operation using the BOL hourly log and CAPEX inputs.

    Returns (yearly_balances_df, first_year_H2_production_kg,
    first_year_water_consumption_kg).

    Cyclomatic complexity: 5
    Algorithmic complexity: O(Y * H) where Y=lifetime_years, H=stack_EOL_hours
    """
    electrolyzer_lifetime_hours = electrolyzer_lifetime_years * 365 * 24
    MEA_upfront_cost_in_plant = capex_dict_result["MEA_upfront_costs"]["MEA_upfront_cost_in_plant"]
    MEA_replacement_cost = capex_dict_result["MEA_replacement_costs"]["MEA_replacement_cost"]

    Downtime_cost_kg: float = 5.0
    Average_kg_H2_produced_yearly_list = [h["Plant H2 generation (kg H2)"] for h in record_log]
    Average_kg_H2_produced_hourly = sum(Average_kg_H2_produced_yearly_list) / (
        record_log[-1]["Operation time (h)"]
    )
    Downtime_indirect_cost = Average_kg_H2_produced_hourly * stack_replacement_downtime_h * Downtime_cost_kg

    Electricity_consumption_yearly_value_list: list[float] = []
    H2prod_yearly_value_list: list[float] = []
    Electricitycost_yearly_value_list: list[float] = []
    repositioncost_yearly_value_list: list[float] = []

    stack_EOL_time = int(record_log[-1]["Operation time (h)"])
    stack_replacement_downtime_h_int = int(stack_replacement_downtime_h)

    electricity_consumption_hourly_value_accumulated = 0.0
    electricitycost_hourly_value_accumulated = 0.0
    H2prod_hourly_value_accumulated = 0.0
    reposition_cost_accumulated = 0.0

    for hours in range(0, electrolyzer_lifetime_hours + 2):
        cycle_time = hours % (stack_EOL_time + stack_replacement_downtime_h_int)

        if cycle_time == 0:
            if hours == 0:
                reposition_cost_accumulated += MEA_upfront_cost_in_plant
            else:
                reposition_cost_accumulated += MEA_replacement_cost + Downtime_indirect_cost
        elif cycle_time <= stack_EOL_time - 1:
            electricity_consumption_hourly_value_accumulated += record_log[cycle_time][
                "Plant energy consumption (kWh)"
            ]
            electricitycost_hourly_value_accumulated += record_log[cycle_time][
                "Plant electricity cost ($USD)"
            ]
            H2prod_hourly_value_accumulated += record_log[cycle_time]["Plant H2 generation (kg H2)"]
        elif cycle_time >= stack_EOL_time:
            electricity_consumption_hourly_value_accumulated += 0.0
            electricitycost_hourly_value_accumulated += 0.0
            H2prod_hourly_value_accumulated += 0.0

        if hours % (24 * 365) == 0 and hours != 0:
            Electricitycost_yearly_value_list.append(electricitycost_hourly_value_accumulated)
            Electricity_consumption_yearly_value_list.append(
                electricity_consumption_hourly_value_accumulated
            )
            H2prod_yearly_value_list.append(H2prod_hourly_value_accumulated)
            repositioncost_yearly_value_list.append(reposition_cost_accumulated)
            electricity_consumption_hourly_value_accumulated = 0.0
            electricitycost_hourly_value_accumulated = 0.0
            H2prod_hourly_value_accumulated = 0.0
            reposition_cost_accumulated = 0.0

    project_year_list = np.arange(0, electrolyzer_lifetime_years, 1)
    first_year_H2_production = H2prod_yearly_value_list[0]
    first_year_water_consumption = first_year_H2_production * 18 / 2
    LCOH_dict = {
        "Project time (years)": project_year_list,
        "Electricity consumption (kWh)": Electricity_consumption_yearly_value_list,
        "Electricity cost ($USD)": Electricitycost_yearly_value_list,
        "Stack replacement cost ($USD)": repositioncost_yearly_value_list,
        "Amount of hydrogen produced (kg)": H2prod_yearly_value_list,
    }
    yearly_balances_df = pd.DataFrame(LCOH_dict)
    return yearly_balances_df, first_year_H2_production, first_year_water_consumption
