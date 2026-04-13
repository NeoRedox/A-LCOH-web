"""Stage 5 — LCOH scenario: degradation loop + economics.

Simulates hourly plant degradation until efficiency drops below EOL threshold,
then calculates the Levelized Cost of Hydrogen (LCOH).

Cyclomatic complexity: stage_5_LCOH_scenario = 4
Algorithmic complexity: O(H) where H = hours until EOL (max 10_000)
"""
from __future__ import annotations

from typing import Any

from modules.yearly_operation import yearly_balances
from modules.economics import economics


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
_MAX_OPERATION_HOURS: int = 10_000
_MEMBRANE_EOL_DEGRADATION_FRACTION: float = 0.3
_DEGRADATION_PROBE_HOUR: int = 12
_HOURS_PER_DAY: int = 24


def stage_5_LCOH_scenario(
    plant_obj: Any,
    BOL_yearly_hydrogen_production: float,
    capex_dict_result: dict[str, Any],
    Operation_data_tuples_list: list[Any],
    operation_data_length_h: int,
    electrolyzer_lifetime_years: int = 25,
    stack_replacement_downtime_h: int = 48,
    selling_price_hydrogen_USD_per_kg: float = 10.0,
    discount_rate: float = 0.08,
    efficiency_degradation_percentage_of_EOL: float = 0.1,
) -> dict[str, Any]:
    """Run hourly degradation simulation then compute LCOH economics.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(H) where H = hours until EOL or _MAX_OPERATION_HOURS

    The degradation loop calls ``plant_obj.hourly_operation_method`` every hour
    because it mutates internal plant state (catalyst, membrane). The EOL
    efficiency check is performed once every 24 simulated hours, matching the
    original semantics (the probe-hour index only changes at day boundaries).

    Parameters
    ----------
    plant_obj : Any
        Plant object with ``operation_simulation_log`` and
        ``hourly_operation_method``.
    BOL_yearly_hydrogen_production : float
        Beginning-of-life annual H2 production (kg).
    capex_dict_result : dict
        Capital expenditure breakdown dictionary.
    Operation_data_tuples_list : list
        Hourly operation data tuples (cycled modulo *operation_data_length_h*).
    operation_data_length_h : int
        Length of the operation data cycle.
    electrolyzer_lifetime_years : int
        Plant economic lifetime in years.
    stack_replacement_downtime_h : int
        Stack replacement downtime in hours.
    selling_price_hydrogen_USD_per_kg : float
        H2 selling price (USD/kg).
    discount_rate : float
        Economic discount rate.
    efficiency_degradation_percentage_of_EOL : float
        Fraction of BOL efficiency that defines the EOL threshold.

    Returns
    -------
    dict
        ``{"Model_data": ..., "LCOH_calculation": ...}``
    """
    # --- BOL reference efficiency -------------------------------------------
    bol_efficiency: float = float(
        plant_obj.operation_simulation_log[_DEGRADATION_PROBE_HOUR][
            "Stack efficiency (kWh/kg H2)"
        ]
    )
    eol_efficiency_threshold: float = (
        (1.0 - efficiency_degradation_percentage_of_EOL) * bol_efficiency
    )

    # --- Degradation loop ---------------------------------------------------
    operation_hour: int = _HOURS_PER_DAY
    eol_reached: bool = False

    while operation_hour <= _MAX_OPERATION_HOURS and not eol_reached:
        # Check efficiency at daily boundaries (probe hour within each day)
        if operation_hour % _HOURS_PER_DAY == 0 and operation_hour > _HOURS_PER_DAY:
            probe_log_hour: int = (
                (operation_hour // _HOURS_PER_DAY - 1) * _HOURS_PER_DAY
                + _DEGRADATION_PROBE_HOUR
            )
            if probe_log_hour < len(plant_obj.operation_simulation_log):
                current_efficiency: float = float(
                    plant_obj.operation_simulation_log[probe_log_hour][
                        "Stack efficiency (kWh/kg H2)"
                    ]
                )
                if current_efficiency <= eol_efficiency_threshold:
                    eol_reached = True
                    break

        # Simulate one hour
        data_index: int = operation_hour % operation_data_length_h
        plant_obj.hourly_operation_method(
            operation_hour, Operation_data_tuples_list[data_index]
        )
        operation_hour += 1

    # --- Economics ----------------------------------------------------------
    yearly_balances_df = yearly_balances(
        plant_obj.operation_simulation_log,
        capex_dict_result,
        stack_replacement_downtime_h,
        electrolyzer_lifetime_years,
    )

    om_cost_usd_per_year: float = capex_dict_result[
        "Operation_and_maintenance_cost"
    ]["Operation_and_maintenance_cost_USD_per_year"]

    lcoh_calculation: dict[str, Any] = economics(
        yearly_balances_df,
        BOL_yearly_hydrogen_production,
        discount_rate,
        electrolyzer_lifetime_years,
        om_cost_usd_per_year,
        selling_price_hydrogen_USD_per_kg,
        capex_dict_result["Plant_installed_cost"]["Electrolyzer_total_capex"],
    )

    return {
        "Model_data": plant_obj.operation_simulation_log,
        "LCOH_calculation": lcoh_calculation,
    }
