"""Stage 5: LCOH scenario — degradation loop + economics.

Runs the plant until end-of-life, then calculates yearly balances
and levelized cost of hydrogen.

Reference: ``docs/reference_code/A-LCOH-software/modules/stage_5_LCOH_scenario.py``.

EOL detection mirrors the refcode: the loop exits when either the actual
cell voltage exceeds the BOL reference voltage *at the same current
density* by `efficiency_degradation_percentage_of_EOL`, or the membrane
thickness drops below `0.3 * initial_thickness_cm`. The refcode loops on
``while True`` with no upper bound; this port keeps a lifetime-based
``max_simulation_hours`` guardrail so a scenario that never crosses either
threshold cannot spin forever.

Cyclomatic complexity: run = 4
Algorithmic complexity: O(T) where T is total operation hours until EOL
"""
from __future__ import annotations

from typing import Any


_MEMBRANE_EOL_FRACTION: float = 0.3
_DEGRADATION_REFERENCE_HOUR: int = 12
_KELVIN_OFFSET: float = 273.0
_HOURS_PER_YEAR: int = 8760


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
    dict with keys: Model_data (operation log), LCOH_calculation,
    Stack_EOL_reason, Stack_lifetime_years, EOL_efficiency.
    """
    from app.engine.cell.echem import Cell_voltage_func
    from app.engine.economics.yearly_operation import yearly_balances
    from app.engine.economics.economics import economics

    electrolyzer_lifetime_years = inputs["electrolyzer_lifetime_years"]
    stack_replacement_downtime_h = inputs["stack_replacement_downtime_h"]
    selling_price = inputs["selling_price_hydrogen_USD_per_kg"]
    discount_rate = inputs["discount_rate"]
    efficiency_degradation_pct = inputs["efficiency_degradation_percentage_of_EOL"]

    # Membrane EOL threshold (30% of initial thickness)
    initial_thickness_cm = (
        plant_obj.stacks_per_train_obj.electrolysis_cell_obj.membrane_obj.initial_thickness_cm
    )
    eol_membrane_thickness = _MEMBRANE_EOL_FRACTION * initial_thickness_cm

    # BOL operating parameters captured at the reference hour for the voltage
    # comparison: i0 and HFR at that hour, plant temperature + cathode pressure.
    bol_log = plant_obj.operation_simulation_log[_DEGRADATION_REFERENCE_HOUR]
    i0_bol = bol_log["Exchange current (A/cm2)"]
    hfr_bol = bol_log["HFR of cell (ohm*cm2)"]
    t_bol_k = plant_obj.operating_temperature_C + _KELVIN_OFFSET
    cathode_pressure = plant_obj.cathode_pressure

    # Guardrail (refcode has no bound — a stable scenario would loop forever)
    operation_time = 24
    max_simulation_hours = int(electrolyzer_lifetime_years * _HOURS_PER_YEAR)
    eol_reason = "EOL guardrail reached (max_simulation_hours)"
    eol_efficiency: float = float(bol_log["Stack efficiency (kWh/kg H2)"])

    log_hour: dict[str, Any] = bol_log
    while operation_time <= max_simulation_hours:
        plant_obj.hourly_operation_method(
            operation_time,
            operation_data_tuples_list[operation_time % operation_data_length_h],
        )
        log_hour = plant_obj.operation_simulation_log[operation_time]
        current_density = log_hour["Current density (A/cm2)"]
        cell_voltage = log_hour["Cell voltage (V)"]
        membrane_thickness = log_hour["Membrane Thickness (cm)"]

        # BOL reference voltage at the *current* operating point — isolates
        # true degradation from operating-point variation (essential when the
        # source profile is yearly rather than daily).
        bol_voltage_at_current_density = Cell_voltage_func(
            i0_bol,
            current_density,
            hfr_bol,
            t_bol_k,
            cathode_pressure,
        )[0]

        if cell_voltage > bol_voltage_at_current_density * (1.0 + efficiency_degradation_pct):
            eol_reason = "EOL is due to efficiency degradation"
            eol_efficiency = float(log_hour["Stack efficiency (kWh/kg H2)"])
            break

        if membrane_thickness < eol_membrane_thickness:
            eol_reason = "EOL due to unsafe operation"
            eol_efficiency = float(log_hour["Stack efficiency (kWh/kg H2)"])
            break

        operation_time += 1
    else:
        # Loop exited via the while-condition rather than a break — record
        # the final log's efficiency as the guardrail EOL efficiency.
        if log_hour is not bol_log:
            eol_efficiency = float(log_hour["Stack efficiency (kWh/kg H2)"])

    stack_lifetime_years = round(operation_time / _HOURS_PER_YEAR, 2)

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
        "Stack_EOL_reason": eol_reason,
        "Stack_lifetime_years": stack_lifetime_years,
        "EOL_efficiency": eol_efficiency,
    }
