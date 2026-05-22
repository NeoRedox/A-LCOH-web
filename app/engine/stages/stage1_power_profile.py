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

from app.core.errors import UserFacingError


# Density factor applied to the 24-hour PV profile *for chart rendering only*.
# Engine simulation still consumes 24 hourly tuples from operation_data; this
# factor only affects the smoothness of the front-end chart.
#
# Must be a divisor of hires_points/24 = 100 — si no, el reshape de
# power_highres (2400 pts) en chart_bins=24*factor revienta (ej. factor=8 →
# 192 bins, 2400/192=12.5 ⇒ ValueError). Válidos: 1, 2, 4, 5, 10, 20, 25, 50, 100.
_PV_CHART_DENSITY_FACTOR: int = 10


def _generate_pv_profile(
    p_max_kw: float,
    capacity_factor: float,
) -> tuple[pd.DataFrame, dict[str, list[float]]]:
    """Generate a synthetic PV daily power profile using a Gaussian curve confined to daylight hours.

    Uses a Gaussian centered at solar noon, confined between sunrise (t=0.25, ~6am)
    and sunset (t=0.8, ~7:20pm). Finds sigma such that the mean of the daily profile
    equals the requested capacity factor. Generates at high resolution (2400 points/day),
    downsamples to 24 hourly values for the engine, and produces a separate
    higher-resolution series for the chart so it renders smoothly.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(N) where N is the high-resolution point count
    """
    if p_max_kw <= 0:
        raise UserFacingError(
            "Plant capacity must be greater than zero. "
            "Enter a positive Plant Design Capacity (kW) before running."
        )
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

    def discretize_and_rescale(sigma: float) -> np.ndarray:
        """Run the full hires → 24-bin → peak-rescale pipeline. The sigma
        search MUST operate on this output (not the hires Gaussian alone),
        otherwise the second rescale inflates the realised capacity factor
        for narrow profiles — see audit finding "PV CF inflation".
        """
        y = profile(sigma)
        peak = y.max()
        if peak <= 0:
            return y[:24]
        y = y / peak * p_max_kw
        p24 = y.reshape(24, -1).mean(axis=1)
        p24_peak = p24.max()
        if p24_peak > 0:
            p24 = p24 * (p_max_kw / p24_peak)
        return p24

    def cf_error(sigma: float) -> float:
        return float(discretize_and_rescale(sigma).mean()) / p_max_kw - capacity_factor

    sigma_opt = brentq(cf_error, 0.01, 1.0)
    power = discretize_and_rescale(sigma_opt)

    # Retain a hires version of the same sigma for the chart-only series.
    power_highres = profile(sigma_opt)
    power_highres = power_highres / power_highres.max() * p_max_kw

    operation_df = pd.DataFrame({
        "Time of the day (h)": np.arange(24),
        "Operation time (h)": np.arange(24),
        "Power input (kW)": power,
    })

    # Chart-only series: downsample the 2400-point profile to 24 * factor bins
    # so the front-end can render a smoother curve. Rescaled to preserve the
    # plant peak power consistent with the 24-hour series.
    chart_bins = 24 * _PV_CHART_DENSITY_FACTOR
    chart_power = power_highres.reshape(chart_bins, -1).mean(axis=1)
    chart_peak = float(chart_power.max())
    if chart_peak > 0:
        chart_power = chart_power * (p_max_kw / chart_peak)
    chart_hours = np.linspace(0, 24, chart_bins, endpoint=False)
    chart_hires: dict[str, list[float]] = {
        "hours": [float(h) for h in chart_hours],
        "power_kw": [float(v) for v in chart_power],
    }

    return operation_df, chart_hires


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
    pv_chart_hires: dict[str, list[float]] | None = None

    if inputs["used_power_profile"] == "Generated":
        if "electricity_price_usd_kwh" not in inputs:
            raise UserFacingError(
                "Electricity Price is required for a generated power profile. "
                "Please enter a value greater than zero before running."
            )

        operation_df = pd.DataFrame(
            columns=["Time of the day (h)", "Operation time (h)", "Power input (kW)"]
        )
        representative_length_h = 24
        capacity_factor = float(inputs["generated_capacity_factor"])

        if inputs["power_profile_type"] == "PV":
            pv_df, pv_chart_hires = _generate_pv_profile(
                inputs["plant_design_capacity_kw"],
                capacity_factor,
            )
            operation_df = pv_df.copy()
        elif inputs["power_profile_type"] == "Constant":
            operation_df["Time of the day (h)"] = np.arange(24)
            operation_df["Operation time (h)"] = np.arange(24)
            operation_df["Power input (kW)"] = inputs["plant_design_capacity_kw"]

        time_interval_h = 1
        operation_df["Price of electricity ($USD/kWh)"] = float(inputs["electricity_price_usd_kwh"])
        operation_df["month"] = -1

    elif inputs["used_power_profile"] == "Customized":
        if not csv_bytes:
            raise UserFacingError("Customized power profile requires a CSV file upload.")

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
                raise UserFacingError(
                    "The uploaded CSV does not include an electricity price column, "
                    "and no Electricity Price value was provided as a fallback. "
                    "Please include the price column in the CSV or enter a manual price."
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

    result: dict[str, Any] = {
        "representative_length_h": representative_length_h,
        "profile_time_interval_h": time_interval_h,
        "max_power_kw": plant_max_capacity_kw,
        "operation_data": operation_data,
        "capacity_factor": capacity_factor,
        "order_of_magnitud_prod_tonperyear": order_of_magnitud_prod_tonperyear,
    }
    if pv_chart_hires is not None:
        result["pv_chart_hires"] = pv_chart_hires
    return result
