"""Stage 1: Power profile generation or parsing from CSV upload.

Reference: base_refcode_doNotModify/modules/stage_1_power_profile.py

Cyclomatic complexity: run = 6, _generate_pv_profile = 2
Algorithmic complexity: run = O(N) where N is profile data points
"""
from __future__ import annotations

import io
from statistics import mean
from typing import Any

import numpy as np
import pandas as pd
from scipy.optimize import brentq


def _generate_pv_profile(
    p_max_kw: float,
    capacity_factor: float,
) -> pd.DataFrame:
    """Generate a synthetic PV daily power profile using a Gaussian curve confined to daylight hours.

    Uses a Gaussian centered at solar noon, confined between sunrise (t=0.25, ~6am)
    and sunset (t=0.8, ~7:20pm). Finds sigma such that the mean of the daily profile
    equals the requested capacity factor. Generates at high resolution (2400 points/day)
    and downsamples to 24 hourly values with energy-consistent rescaling.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(N) where N is the high-resolution point count
    """
    hires_points = 2400
    t_sunrise = 0.25
    t_sunset = 0.8

    t = np.linspace(0, 1, hires_points, endpoint=False)
    daylight = (t >= t_sunrise) & (t <= t_sunset)

    def profile(sigma: float) -> np.ndarray:
        y = np.zeros_like(t)
        x = (t[daylight] - t_sunrise) / (t_sunset - t_sunrise)
        y[daylight] = np.exp(-0.5 * ((x - 0.5) / sigma) ** 2)
        return y

    def cf_error(sigma: float) -> float:
        return float(profile(sigma).mean()) - capacity_factor

    sigma_opt = brentq(cf_error, 0.01, 1.0)

    power_highres = profile(sigma_opt)
    power_highres = power_highres / power_highres.max() * p_max_kw

    power = power_highres.reshape(24, -1).mean(axis=1)
    power *= p_max_kw / power.max()

    return pd.DataFrame({
        "Time of the day (h)": np.arange(24),
        "Operation time (h)": np.arange(24),
        "Power input (kW)": power,
    })


def run(
    inputs: dict[str, Any],
    csv_bytes: bytes | None = None,
) -> dict[str, Any]:
    """Execute stage 1: build the operation data from a power profile.

    Cyclomatic complexity: 6
    Algorithmic complexity: O(N) where N is the number of profile data points

    Parameters
    ----------
    inputs:
        Form data with keys: used_power_profile, power_profile_type,
        plant_design_capacity_kw, generated_capacity_factor,
        electricity_price_usd_kwh.
    csv_bytes:
        Raw bytes of an uploaded CSV file (for Customized profiles).

    Returns
    -------
    dict with keys: representative_length_h, profile_time_interval_h,
    max_power_kw, operation_data (list of tuples), capacity_factor,
    order_of_magnitud_prod_tonperyear.
    """
    representative_length_h: int | None = None

    if inputs["used_power_profile"] == "Generated":
        if "electricity_price_usd_kwh" not in inputs:
            raise ValueError(
                "Generated profile requires 'electricity_price_usd_kwh' in inputs. "
                "Empty/missing values are rejected to avoid silent zero-cost results."
            )

        operation_df = pd.DataFrame(
            columns=["Time of the day (h)", "Operation time (h)", "Power input (kW)"]
        )
        representative_length_h = 24
        capacity_factor = float(inputs["generated_capacity_factor"])

        if inputs["power_profile_type"] == "PV":
            operation_df = _generate_pv_profile(
                inputs["plant_design_capacity_kw"],
                capacity_factor,
            ).copy()
        elif inputs["power_profile_type"] == "Constant":
            operation_df["Time of the day (h)"] = np.arange(24)
            operation_df["Operation time (h)"] = np.arange(24)
            operation_df["Power input (kW)"] = inputs["plant_design_capacity_kw"]

        time_interval_h = 1
        operation_df["Price of electricity ($USD/kWh)"] = float(inputs["electricity_price_usd_kwh"])
        operation_df["month"] = -1

    elif inputs["used_power_profile"] == "Customized":
        if not csv_bytes:
            raise ValueError("Customized profile requires a CSV file upload")

        power_profile_df = pd.read_csv(io.BytesIO(csv_bytes))
        power_profile_df["Power input (kW)"] = power_profile_df["Power input (kW)"].clip(lower=0)

        # Infer time resolution
        hours_diff = power_profile_df["hours"].apply(lambda x: round(x * 60)).diff()
        hours_list = hours_diff.values.tolist()[1:]
        time_interval_min = mean(hours_list)
        time_interval_h = round(time_interval_min / 60, 4)
        number_intervals_by_hour = round(60 / time_interval_min)

        n_rows = len(power_profile_df)
        n_hours_on_data = time_interval_h * n_rows
        representative_length_h = 24

        if (n_hours_on_data - 24) ** 2 <= 1:
            # Daily profile
            representative_length_h = 24
            time_array = np.arange(0, 24, time_interval_h)[:24]
            power_profile_df["hours"] = time_array
            power_profile_byh_df = pd.DataFrame(columns=power_profile_df.columns)

            for i in range(24):
                idx = i * number_intervals_by_hour
                power_profile_byh_df.loc[len(power_profile_byh_df)] = power_profile_df.iloc[idx]

            power_profile_byh_df = power_profile_byh_df.drop("hours", axis=1)
            power_profile_byh_df.insert(0, "Time of the day (h)", np.arange(0, 24))
            power_profile_byh_df.insert(0, "Operation time (h)", np.arange(0, 24))
            power_profile_byh_df["month"] = -1

        elif (n_hours_on_data - 365 * 24) ** 2 <= 24 ** 2 + 1:
            # Yearly profile
            representative_length_h = 365 * 24
            time_array = np.arange(0, 24 * 365, time_interval_h)
            time_of_day_array = time_array % 24
            power_profile_df["hours"] = time_array
            power_profile_byh_df = pd.DataFrame(columns=power_profile_df.columns)

            for i in range(24 * 365):
                idx = i * number_intervals_by_hour
                power_profile_byh_df.loc[len(power_profile_byh_df)] = power_profile_df.iloc[idx]

            power_profile_byh_df = power_profile_byh_df.drop("hours", axis=1)
            power_profile_byh_df.insert(0, "Time of the day (h)", time_of_day_array)
            power_profile_byh_df.insert(0, "Operation time (h)", time_array)

            # Soften power input: average day per month
            power_profile_byh_df["day_index"] = (time_array // 24).astype(int)
            power_profile_byh_df["hour"] = power_profile_byh_df["Time of the day (h)"]

            days_in_month = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
            month_edges = np.cumsum([0] + days_in_month)

            def day_to_month(day: int) -> int:
                for m in range(12):
                    if month_edges[m] <= day < month_edges[m + 1]:
                        return m
                return 11  # fallback for day 365

            power_profile_byh_df["month"] = power_profile_byh_df["day_index"].apply(day_to_month)

            # Soften both Power and Price by (month, hour-of-day) average so they
            # live at the same temporal scale — otherwise stage 5 simulates a
            # smoothed power against a raw price, producing inconsistent costs.
            # If the CSV does not include the price column, it gets added later
            # (lines below) as a constant scalar from the manual input.
            agg_cols: list[str] = ["Power input (kW)"]
            _price_col_csv = "Price of electricity ($USD/kWh)"
            if _price_col_csv in power_profile_byh_df.columns:
                agg_cols.append(_price_col_csv)

            monthly_avg = power_profile_byh_df.groupby(
                ["month", "hour"], as_index=False
            )[agg_cols].mean()

            power_profile_byh_df = power_profile_byh_df.merge(
                monthly_avg, on=["month", "hour"], suffixes=("", "_avg")
            )
            cols_to_drop: list[str] = ["Power input (kW)_avg", "day_index", "hour"]
            power_profile_byh_df["Power input (kW)"] = power_profile_byh_df["Power input (kW)_avg"]
            if _price_col_csv in agg_cols:
                power_profile_byh_df[_price_col_csv] = (
                    power_profile_byh_df[_price_col_csv + "_avg"]
                )
                cols_to_drop.append(_price_col_csv + "_avg")
            power_profile_byh_df = power_profile_byh_df.drop(columns=cols_to_drop)

        operation_df = power_profile_byh_df.copy()
        _price_col = "Price of electricity ($USD/kWh)"
        if _price_col not in operation_df.columns:
            if "electricity_price_usd_kwh" not in inputs:
                raise ValueError(
                    f"Customized CSV does not contain a '{_price_col}' column AND "
                    f"no 'electricity_price_usd_kwh' was provided as fallback. "
                    f"Either include the price column in the CSV or set the manual price input."
                )
            operation_df[_price_col] = float(inputs["electricity_price_usd_kwh"])

        total_energy_kwh = float(operation_df["Power input (kW)"].sum())
        max_possible_energy_kwh = float(operation_df["Power input (kW)"].max()) * representative_length_h
        capacity_factor = total_energy_kwh / max_possible_energy_kwh
    else:
        raise ValueError(f"Unknown power profile type: {inputs['used_power_profile']}")

    # Build operation_data as list of tuples (matching reference column order)
    column_order = [
        "Operation time (h)",
        "Time of the day (h)",
        "month",
        "Power input (kW)",
        "Price of electricity ($USD/kWh)",
    ]
    tuple_columns = [c for c in column_order if c in operation_df.columns]
    operation_data = [
        tuple(row)
        for row in operation_df[tuple_columns].itertuples(index=False, name=None)
    ]

    plant_max_capacity_kw = float(operation_df["Power input (kW)"].max())

    # Order-of-magnitude yearly H2 production estimate (ton/year).
    # Uses 55 kWh/kg H2 as standard plant efficiency.
    order_of_magnitud_prod_tonperyear = (
        plant_max_capacity_kw * capacity_factor * 24 * 365 / 55
    )

    return {
        "representative_length_h": representative_length_h,
        "profile_time_interval_h": time_interval_h,
        "max_power_kw": plant_max_capacity_kw,
        "operation_data": operation_data,
        "capacity_factor": capacity_factor,
        "order_of_magnitud_prod_tonperyear": order_of_magnitud_prod_tonperyear,
    }
