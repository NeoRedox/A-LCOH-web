# economics.py — Vectorized LCOH calculation
"""Levelized Cost of Hydrogen (LCOH) economics module.

Replaces row-by-row .loc loops with numpy vectorized operations
and pandas .cumsum() for accumulated values.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def economics(
    yearly_balances_df: pd.DataFrame,
    BOL_yearly_hydrogen_production: float,
    discount_rate: float,
    electrolyzer_lifetime_years: int,
    operation_and_maintenance_cost_USD_per_year: float,
    selling_price_hydrogen_USD_per_kg: float,
    total_project_capex: float,
) -> dict[str, object]:
    """Compute LCOH and yearly economic balances (vectorized).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(n) where n = number of years

    Parameters
    ----------
    yearly_balances_df : pd.DataFrame
        Output from yearly_operation with per-year costs and production.
    BOL_yearly_hydrogen_production : float
        Beginning-of-life yearly H2 production (kg).
    discount_rate : float
        Discount rate for NPV calculation (e.g. 0.08 for 8%).
    electrolyzer_lifetime_years : int
        Project lifetime in years.
    operation_and_maintenance_cost_USD_per_year : float
        Fixed yearly O&M cost in USD.
    selling_price_hydrogen_USD_per_kg : float
        Selling price of hydrogen in USD/kg.
    total_project_capex : float
        Total capital expenditure in USD.

    Returns
    -------
    dict with keys:
        "LCOH ($USD/kg)" : float
        "LCOH_data" : pd.DataFrame
        "contributions_dict" : dict[str, float]
    """
    LCOH_df: pd.DataFrame = yearly_balances_df.copy()
    n_years: int = len(LCOH_df)

    # --- Capital expenses: all zero except year 0 ---
    capex_arr: np.ndarray = np.zeros(n_years, dtype=np.float64)
    capex_arr[0] = total_project_capex
    LCOH_df["Capital expenses ($USD)"] = capex_arr

    # --- Constant columns ---
    LCOH_df["O&M costs ($USD)"] = operation_and_maintenance_cost_USD_per_year

    # --- Vectorized yearly calculations ---
    elec_cost: np.ndarray = LCOH_df["Electricity cost ($USD)"].values
    stack_cost: np.ndarray = LCOH_df["Stack replacement cost ($USD)"].values
    h2_produced: np.ndarray = LCOH_df["Amount of hydrogen produced (kg)"].values
    om_cost: np.ndarray = LCOH_df["O&M costs ($USD)"].values

    LCOH_df["Yearly revenue ($USD)"] = h2_produced * selling_price_hydrogen_USD_per_kg
    LCOH_df["Yearly costs ($USD)"] = elec_cost + stack_cost + capex_arr + om_cost
    LCOH_df["Yearly Opex ($USD)"] = elec_cost + stack_cost + om_cost

    # --- Discount factors: (1 + r)^year for year = 0..n-1 ---
    discount_factors: np.ndarray = (1.0 + discount_rate) ** np.arange(
        n_years, dtype=np.float64
    )

    # --- Levelized values (vectorized division) ---
    LCOH_df["Levelyzed electricity cost ($USD)"] = elec_cost / discount_factors
    LCOH_df["Levelyzed replacement cost ($USD)"] = stack_cost / discount_factors
    LCOH_df["Levelyzed O&M costs ($USD)"] = om_cost / discount_factors
    LCOH_df["Levelyzed amount of H2 produced (kg)"] = h2_produced / discount_factors
    LCOH_df["Levelyzed Capital expenses ($USD)"] = capex_arr / discount_factors

    LCOH_df["Levelyzed total cost ($USD)"] = (
        LCOH_df["Levelyzed electricity cost ($USD)"].values
        + LCOH_df["Levelyzed replacement cost ($USD)"].values
        + LCOH_df["Levelyzed Capital expenses ($USD)"].values
        + LCOH_df["Levelyzed O&M costs ($USD)"].values
    )

    revenue_arr: np.ndarray = LCOH_df["Yearly revenue ($USD)"].values
    LCOH_df["Levelyzed revenue ($USD)"] = revenue_arr / discount_factors

    # --- Accumulated values via cumsum (replaces manual accumulation loop) ---
    LCOH_df["Accumulated levelized revenue ($USD)"] = (
        LCOH_df["Levelyzed revenue ($USD)"].cumsum()
    )
    LCOH_df["Accumulated levelized costs ($USD)"] = (
        LCOH_df["Levelyzed total cost ($USD)"].cumsum()
    )
    LCOH_df["Accumulated levelized margin (M$USD)"] = (
        (
            LCOH_df["Levelyzed revenue ($USD)"].values
            - LCOH_df["Levelyzed total cost ($USD)"].values
        )
        / 1e6
    ).cumsum()
    LCOH_df["Accumulated hydrogen production (kg)"] = (
        LCOH_df["Amount of hydrogen produced (kg)"].cumsum()
    )
    LCOH_df["Accumulated costs ($USD)"] = (
        LCOH_df["Yearly costs ($USD)"].cumsum()
    )
    LCOH_df["Accumulated levelized hydrogen production (kg)"] = (
        LCOH_df["Levelyzed amount of H2 produced (kg)"].cumsum()
    )
    LCOH_df["Yearly accumulated levelized cost of hydrogen ($USD/kg)"] = (
        LCOH_df["Accumulated levelized costs ($USD)"].values
        / LCOH_df["Accumulated levelized hydrogen production (kg)"].values
    )

    # --- Total row ---
    LCOH_df.loc["Total"] = LCOH_df.sum()

    # --- Levelized cost over production (computed after Total row exists) ---
    LCOH_df["Levelyzed cost over production ($USD/kg)"] = (
        LCOH_df["Levelyzed total cost ($USD)"]
        / LCOH_df["Levelyzed amount of H2 produced (kg)"]
    )

    # --- Extract totals before rounding ---
    LCOH_final_value: float = round(
        float(LCOH_df.loc["Total", "Levelyzed cost over production ($USD/kg)"]), 2
    )
    levelized_electricity_cost: float = float(
        LCOH_df.loc["Total", "Levelyzed electricity cost ($USD)"]
    )
    levelyzed_OandM_cost: float = float(
        LCOH_df.loc["Total", "Levelyzed O&M costs ($USD)"]
    )
    levelyzed_production_h2: float = float(
        LCOH_df.loc["Total", "Levelyzed amount of H2 produced (kg)"]
    )
    levelyzed_stack_reposition_cost: float = float(
        LCOH_df.loc["Total", "Levelyzed replacement cost ($USD)"]
    )

    # --- Round entire DataFrame ---
    LCOH_df = LCOH_df.round(3)

    # --- LCOH contribution breakdown ---
    electricity_LCOH_contribution: float = round(
        levelized_electricity_cost / levelyzed_production_h2, 2
    )
    CAPEX_LCOH_contribution: float = round(
        total_project_capex / levelyzed_production_h2, 2
    )
    stackreposition_LCOH_contribution: float = round(
        levelyzed_stack_reposition_cost / levelyzed_production_h2, 2
    )
    OandM_LCOH_contribution: float = round(
        levelyzed_OandM_cost / levelyzed_production_h2, 2
    )

    LCOH_contribution_dict: dict[str, float] = {
        "electricity_LCOH_contribution": electricity_LCOH_contribution,
        "CAPEX_LCOH_contribution": CAPEX_LCOH_contribution,
        "stackreposition_LCOH_contribution": stackreposition_LCOH_contribution,
        "OandM_LCOH_contribution": OandM_LCOH_contribution,
    }

    return {
        "LCOH ($USD/kg)": LCOH_final_value,
        "LCOH_data": LCOH_df,
        "contributions_dict": LCOH_contribution_dict,
    }
