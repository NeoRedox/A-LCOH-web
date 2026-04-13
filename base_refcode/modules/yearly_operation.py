# yearly_operation.py
"""Yearly balances calculation — vectorized.

Cyclomatic complexity: yearly_balances = 3
Algorithmic complexity: O(n) vectorized where n = electrolyzer_lifetime_hours
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def yearly_balances(
    record_log: list[dict[str, Any]],
    capex_dict_result: dict[str, Any],
    stack_replacement_downtime_h: int = 2 * 7 * 24,
    electrolyzer_lifetime_years: int = 25,
) -> pd.DataFrame:
    """Calculate yearly energy, H2, and cost balances over plant lifetime.

    Replaces the original 219K+ scalar loop with numpy vectorized operations.
    Each hour is classified as cycle_start (stack replacement), operating,
    or downtime. Operating hours map into record_log by cycle_time index.
    Yearly aggregation uses cumulative sums with resets at year boundaries
    to exactly match the original loop's accumulation semantics.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(n) where n = lifetime_hours (vectorized numpy)
    """
    electrolyzer_lifetime_hours: int = electrolyzer_lifetime_years * 365 * 24
    hours_per_year: int = 24 * 365

    MEA_upfront_cost: float = capex_dict_result["MEA_upfront_costs"][
        "MEA_upfront_cost_in_plant"
    ]
    MEA_replacement_cost: float = capex_dict_result["MEA_replacement_costs"][
        "MEA_replacement_cost"
    ]

    # Downtime indirect cost calculation
    downtime_cost_kg: float = 5.0  # $USD/kg
    h2_values: np.ndarray = np.array(
        [r["Plant H2 generation (kg H2)"] for r in record_log]
    )
    stack_EOL_time: int = int(record_log[-1]["Operation time (h)"])
    avg_h2_hourly: float = float(h2_values.sum() / stack_EOL_time)
    downtime_indirect_cost: float = (
        avg_h2_hourly * stack_replacement_downtime_h * downtime_cost_kg
    )

    cycle_period: int = stack_EOL_time + stack_replacement_downtime_h

    # --- Build hourly arrays for the full lifetime ---
    # Original loop: range(0, electrolyzer_lifetime_hours + 2)
    # Yearly saves happen at hours divisible by hours_per_year (excl. hour 0).
    # The original accumulates hour H into the current year BEFORE the year
    # boundary check, so year 1 = hours 0..8760 (8761 hours), year k =
    # hours (k-1)*8760+1 .. k*8760 (8760 hours each for k >= 2).
    n_hours: int = electrolyzer_lifetime_hours + 2
    hours: np.ndarray = np.arange(n_hours, dtype=np.int64)
    cycle_time: np.ndarray = hours % cycle_period

    # Extract record_log values into numpy arrays for fast fancy indexing
    n_log: int = len(record_log)
    log_energy: np.ndarray = np.array(
        [r["Plant energy consumption (kWh)"] for r in record_log]
    )
    log_elec_cost: np.ndarray = np.array(
        [r["Plant electricity cost ($USD)"] for r in record_log]
    )
    log_h2: np.ndarray = np.array(
        [r["Plant H2 generation (kg H2)"] for r in record_log]
    )

    # Classify each hour
    is_cycle_start: np.ndarray = cycle_time == 0
    is_first_hour: np.ndarray = hours == 0
    is_operating: np.ndarray = (cycle_time >= 1) & (
        cycle_time <= stack_EOL_time - 1
    )
    # Downtime hours (cycle_time >= stack_EOL_time) contribute zeros — handled
    # implicitly by np.where defaulting to 0.0.

    # Map operating hours to record_log indices (clipped for safety)
    log_indices: np.ndarray = np.clip(
        cycle_time.astype(np.int64), 0, n_log - 1
    )

    # Hourly values: operating hours get record_log values, others get 0
    hourly_energy: np.ndarray = np.where(
        is_operating, log_energy[log_indices], 0.0
    )
    hourly_elec_cost: np.ndarray = np.where(
        is_operating, log_elec_cost[log_indices], 0.0
    )
    hourly_h2: np.ndarray = np.where(
        is_operating, log_h2[log_indices], 0.0
    )

    # Reposition costs at cycle starts only
    hourly_repo: np.ndarray = np.zeros(n_hours, dtype=np.float64)
    hourly_repo[is_first_hour] = MEA_upfront_cost
    hourly_repo[is_cycle_start & ~is_first_hour] = (
        MEA_replacement_cost + downtime_indirect_cost
    )

    # --- Aggregate by year matching original accumulation semantics ---
    # Original saves at hours: 8760, 17520, ..., 219000 (= 25 * 8760).
    # Year k (0-indexed) accumulates hours from (k * 8760 + 1) to
    # ((k + 1) * 8760), EXCEPT year 0 which includes hour 0 as well
    # (hours 0 through 8760 inclusive).
    n_years: int = electrolyzer_lifetime_years

    yearly_energy_list: list[float] = []
    yearly_elec_cost_list: list[float] = []
    yearly_h2_list: list[float] = []
    yearly_repo_list: list[float] = []

    for yr in range(n_years):
        if yr == 0:
            # Year 0: hours 0 through hours_per_year (inclusive)
            start = 0
            end = hours_per_year + 1  # exclusive upper bound for slice
        else:
            # Year k: hours (k * hours_per_year + 1) through ((k+1) * hours_per_year)
            start = yr * hours_per_year + 1
            end = (yr + 1) * hours_per_year + 1

        yearly_energy_list.append(float(hourly_energy[start:end].sum()))
        yearly_elec_cost_list.append(float(hourly_elec_cost[start:end].sum()))
        yearly_h2_list.append(float(hourly_h2[start:end].sum()))
        yearly_repo_list.append(float(hourly_repo[start:end].sum()))

    lcoh_dict: dict[str, Any] = {
        "Project time (years)": np.arange(n_years),
        "Electricity consumption (kWh)": yearly_energy_list,
        "Electricity cost ($USD)": yearly_elec_cost_list,
        "Stack replacement cost ($USD)": yearly_repo_list,
        "Amount of hydrogen produced (kg)": yearly_h2_list,
    }

    return pd.DataFrame(lcoh_dict)
