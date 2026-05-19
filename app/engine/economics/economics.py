"""LCOH economics calculation from yearly balances.

Port of docs/reference_code/A-LCOH-software/modules/economics.py (Roberto).
Pure function — works only with DataFrames and scalars, no plant/cell object access.
"""
from __future__ import annotations

from typing import Any

import pandas as pd


def economics(
    yearly_balances_df: pd.DataFrame,
    BOL_yearly_hydrogen_production: float,
    discount_rate: float,
    electrolyzer_lifetime_years: int,
    operation_and_maintenance_cost_USD_per_year: float,
    selling_price_hydrogen_USD_per_kg: float,
    total_project_capex: float,
) -> dict[str, Any]:
    """Compute levelized cost of hydrogen (LCOH) and net asset value (NAV).

    Does NOT mutate yearly_balances_df (works on a copy).

    Returns dict with keys: 'LCOH ($USD/kg)', 'NAV ($USD)', 'LCOH_data' (DataFrame),
    'contributions_dict'.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(Y) where Y is electrolyzer_lifetime_years
    """
    LCOH_df = yearly_balances_df.copy()

    LCOH_df["Capital expenses ($USD)"] = 0
    LCOH_df.loc[0, "Capital expenses ($USD)"] = total_project_capex
    LCOH_df["O&M costs ($USD)"] = operation_and_maintenance_cost_USD_per_year
    LCOH_df["Yearly revenue ($USD)"] = (
        LCOH_df["Amount of hydrogen produced (kg)"] * selling_price_hydrogen_USD_per_kg
    )
    LCOH_df["Yearly costs ($USD)"] = (
        LCOH_df["Electricity cost ($USD)"]
        + LCOH_df["Stack replacement cost ($USD)"]
        + LCOH_df["Capital expenses ($USD)"]
        + LCOH_df["O&M costs ($USD)"]
    )
    LCOH_df["Yearly Opex ($USD)"] = (
        LCOH_df["Electricity cost ($USD)"]
        + LCOH_df["Stack replacement cost ($USD)"]
        + LCOH_df["O&M costs ($USD)"]
    )

    for years in range(0, len(LCOH_df)):
        d = (1 + discount_rate) ** years
        LCOH_df.loc[years, "Levelyzed electricity cost ($USD)"] = LCOH_df["Electricity cost ($USD)"].loc[years] / d
        LCOH_df.loc[years, "Levelyzed replacement cost ($USD)"] = LCOH_df["Stack replacement cost ($USD)"].loc[years] / d
        LCOH_df.loc[years, "Levelyzed O&M costs ($USD)"] = LCOH_df["O&M costs ($USD)"].loc[years] / d
        LCOH_df.loc[years, "Levelyzed amount of H2 produced (kg)"] = LCOH_df["Amount of hydrogen produced (kg)"].loc[years] / d
        LCOH_df.loc[years, "Levelyzed Capital expenses ($USD)"] = LCOH_df["Capital expenses ($USD)"].loc[years] / d
        LCOH_df.loc[years, "Levelyzed total cost ($USD)"] = (
            LCOH_df.loc[years, "Levelyzed electricity cost ($USD)"]
            + LCOH_df.loc[years, "Levelyzed replacement cost ($USD)"]
            + LCOH_df.loc[years, "Levelyzed Capital expenses ($USD)"]
            + LCOH_df.loc[years, "Levelyzed O&M costs ($USD)"]
        )
        LCOH_df.loc[years, "Levelyzed revenue ($USD)"] = LCOH_df["Yearly revenue ($USD)"].loc[years] / d

    acc_lev_costs = 0.0
    acc_lev_rev = 0.0
    acc_lev_margin = 0.0
    acc_lev_h2 = 0.0
    acc_h2 = 0.0
    acc_costs = 0.0
    Accumulated_levelized_costs_list: list[float] = []
    Accumulated_levelized_revenue_list: list[float] = []
    Accumulated_levelized_margin_list: list[float] = []
    Accumulated_levelized_hydrogen_production_list: list[float] = []
    Accumulated_hydrogen_production_list: list[float] = []
    Accumulated_costs_list: list[float] = []

    for years in range(0, len(LCOH_df)):
        acc_lev_costs += LCOH_df.loc[years, "Levelyzed total cost ($USD)"]
        Accumulated_levelized_costs_list.append(acc_lev_costs)
        acc_lev_rev += LCOH_df.loc[years, "Levelyzed revenue ($USD)"]
        Accumulated_levelized_revenue_list.append(acc_lev_rev)
        acc_lev_margin += (
            LCOH_df.loc[years, "Levelyzed revenue ($USD)"]
            - LCOH_df.loc[years, "Levelyzed total cost ($USD)"]
        ) / 10**6
        Accumulated_levelized_margin_list.append(acc_lev_margin)
        acc_h2 += LCOH_df.loc[years, "Amount of hydrogen produced (kg)"]
        Accumulated_hydrogen_production_list.append(acc_h2)
        acc_costs += LCOH_df.loc[years, "Yearly costs ($USD)"]
        Accumulated_costs_list.append(acc_costs)
        acc_lev_h2 += LCOH_df.loc[years, "Levelyzed amount of H2 produced (kg)"]
        Accumulated_levelized_hydrogen_production_list.append(acc_lev_h2)

    project_net_actual_value = round(Accumulated_levelized_margin_list[-1], 2)
    LCOH_df["Accumulated levelized revenue ($USD)"] = Accumulated_levelized_revenue_list
    LCOH_df["Accumulated levelized costs ($USD)"] = Accumulated_levelized_costs_list
    LCOH_df["Accumulated levelized margin (M$USD)"] = Accumulated_levelized_margin_list
    LCOH_df["Accumulated hydrogen production (kg)"] = Accumulated_hydrogen_production_list
    LCOH_df["Accumulated costs ($USD)"] = Accumulated_costs_list
    LCOH_df["Accumulated levelized hydrogen production (kg)"] = Accumulated_levelized_hydrogen_production_list
    LCOH_df["Yearly accumulated levelized cost of hydrogen ($USD/kg)"] = (
        LCOH_df["Accumulated levelized costs ($USD)"]
        / LCOH_df["Accumulated levelized hydrogen production (kg)"]
    )

    # Per-year levelized cost over production (matches refcode column).
    # Denominator can be zero in pathological inputs; emit NaN safely so
    # downstream chart filters and parquet IO stay well-defined.
    LCOH_df["Levelyzed cost over production ($USD/kg)"] = (
        LCOH_df["Levelyzed total cost ($USD)"]
        / LCOH_df["Levelyzed amount of H2 produced (kg)"]
    )

    LCOH_final_value = round(
        LCOH_df.loc[len(LCOH_df) - 1, "Yearly accumulated levelized cost of hydrogen ($USD/kg)"], 2
    )
    levelized_electricity_cost = LCOH_df["Levelyzed electricity cost ($USD)"].sum()
    levelyzed_OandM_cost = LCOH_df["Levelyzed O&M costs ($USD)"].sum()
    levelyzed_production_h2 = LCOH_df["Levelyzed amount of H2 produced (kg)"].sum()
    levelyzed_stack_reposition_cost = LCOH_df["Levelyzed replacement cost ($USD)"].sum()
    LCOH_df = LCOH_df.round(3)

    electricity_LCOH_contribution = round(levelized_electricity_cost / levelyzed_production_h2, 2)
    CAPEX_LCOH_contribution = round(total_project_capex / levelyzed_production_h2, 2)
    stackreposition_LCOH_contribution = round(levelyzed_stack_reposition_cost / levelyzed_production_h2, 2)
    OandM_LCOH_contribution = round(levelyzed_OandM_cost / levelyzed_production_h2, 2)

    LCOH_contribution_dict = {
        "electricity_LCOH_contribution": electricity_LCOH_contribution,
        "CAPEX_LCOH_contribution": CAPEX_LCOH_contribution,
        "stackreposition_LCOH_contribution": stackreposition_LCOH_contribution,
        "OandM_LCOH_contribution": OandM_LCOH_contribution,
    }

    first_year_H2_production = round(float(LCOH_df["Amount of hydrogen produced (kg)"].loc[0]))
    first_year_Electricity_consumption = round(float(LCOH_df["Electricity consumption (kWh)"].loc[0]))
    second_year_Electricity_consumption = round(float(LCOH_df["Electricity consumption (kWh)"].loc[1]))

    # Append the "Total" row to match refcode `LCOH_evaluation.csv`. Most
    # columns get column-wise sums; the two cost-of-hydrogen ratios are
    # recomputed from the sums so they represent project-level levelized
    # cost, not the average of per-year ratios.
    numeric_totals = LCOH_df.select_dtypes(include="number").sum()
    total_row: dict[str, Any] = {
        col: numeric_totals[col] for col in numeric_totals.index
    }
    total_row["Project time (years)"] = "Total"
    levelized_total_cost_sum = float(
        LCOH_df["Levelyzed total cost ($USD)"].sum()
    )
    levelized_h2_sum = float(
        LCOH_df["Levelyzed amount of H2 produced (kg)"].sum()
    )
    accumulated_levelized_costs_sum = float(
        LCOH_df["Accumulated levelized costs ($USD)"].sum()
    )
    accumulated_levelized_h2_sum = float(
        LCOH_df["Accumulated levelized hydrogen production (kg)"].sum()
    )
    total_row["Levelyzed cost over production ($USD/kg)"] = (
        round(levelized_total_cost_sum / levelized_h2_sum, 3)
        if levelized_h2_sum > 0 else None
    )
    total_row["Yearly accumulated levelized cost of hydrogen ($USD/kg)"] = (
        round(accumulated_levelized_costs_sum / accumulated_levelized_h2_sum, 3)
        if accumulated_levelized_h2_sum > 0 else None
    )
    LCOH_df = pd.concat(
        [LCOH_df, pd.DataFrame([total_row])], ignore_index=True
    )

    return {
        "LCOH ($USD/kg)": LCOH_final_value,
        "NAV ($USD)": project_net_actual_value,
        "LCOH_data": LCOH_df,
        "contributions_dict": LCOH_contribution_dict,
    }
