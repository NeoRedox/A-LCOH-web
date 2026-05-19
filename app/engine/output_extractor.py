"""Splits raw engine step outputs into DB-friendly summaries and file artifacts.

The scientific engine produces raw dicts with nested data and large DataFrames
per step.  This module provides ``extract_step_output`` which dispatches to
per-step extractors that separate each step's output into:

- **output_summary** (small dict, stored in DB as JSONB)
- **artifacts** (dict of filename to bytes, stored as files in Docker volume)

Cyclomatic complexity: extract_step_output = 2
Algorithmic complexity: extract_step_output = O(1)
Cyclomatic complexity: _extract_step1 = 1
Algorithmic complexity: _extract_step1 = O(N) where N is number of rows
Cyclomatic complexity: _extract_step2 = 1
Algorithmic complexity: _extract_step2 = O(N) where N is number of points
Cyclomatic complexity: _extract_step3 = 2
Algorithmic complexity: _extract_step3 = O(N) where N is number of rows
Cyclomatic complexity: _extract_step4 = 1
Algorithmic complexity: _extract_step4 = O(S) where S is size of data
Cyclomatic complexity: _extract_step5 = 4
Algorithmic complexity: _extract_step5 = O(N) where N is number of rows
Cyclomatic complexity: _extract_step6 = 1
Algorithmic complexity: _extract_step6 = O(S) where S is size of data
Cyclomatic complexity: _df_to_parquet_bytes = 1
Algorithmic complexity: _df_to_parquet_bytes = O(N) where N is number of rows
Algorithmic complexity: Included below each function.
"""
from __future__ import annotations

import io
import json
from typing import Any, Callable

import numpy as np
import pandas as pd


# -- Public API ---------------------------------------------------------------

def _sanitize_floats(obj: Any) -> Any:
    """Recursively replace non-finite floats with None for JSONB compatibility.

    Python's float('inf'), float('-inf'), and float('nan') serialize as the
    tokens Infinity, -Infinity, and NaN — not valid JSON. PostgreSQL JSONB
    rejects them. This function replaces them with None (SQL NULL) so the
    summary can be stored safely.

    Cyclomatic complexity: 5
    Algorithmic complexity: O(N) where N is the total number of values in obj
    """
    if isinstance(obj, float):
        return None if not np.isfinite(obj) else obj
    if isinstance(obj, dict):
        return {k: _sanitize_floats(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_floats(v) for v in obj]
    return obj


def extract_step_output(
    step_number: int,
    raw_results: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Split raw engine output into a JSON-safe summary and binary artifacts.

    Parameters
    ----------
    step_number:
        The pipeline step (1-6).
    raw_results:
        The raw dict returned by the scientific engine for this step.

    Returns
    -------
    tuple[dict, dict[str, bytes]]
        (output_summary, artifacts) where artifacts maps filenames to bytes.

    Raises
    ------
    ValueError
        If *step_number* has no registered extractor.
    Cyclomatic complexity: 2
    Algorithmic complexity: O(N) where N is the total number of values in the summary
    """
    extractor = _EXTRACTORS.get(step_number)
    if extractor is None:
        raise ValueError(
            f"No extractor for step {step_number}. "
            f"Valid steps: {sorted(_EXTRACTORS)}"
        )
    summary, artifacts = extractor(raw_results)
    return _sanitize_floats(summary), artifacts


# -- Helpers ------------------------------------------------------------------

def _df_to_parquet_bytes(df: pd.DataFrame) -> bytes:
    """Serialize a DataFrame to Parquet bytes in memory.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is the number of rows in the DataFrame
    """
    buf = io.BytesIO()
    df.to_parquet(buf, index=False, engine="pyarrow")
    return buf.getvalue()


# Maximum data points to embed in output_summary for Chart.js rendering.
# Keeps JSONB size manageable while providing enough resolution for charts.
_MAX_CHART_POINTS = 200


# -- Per-step extractors (private) --------------------------------------------

_STEP1_COLUMNS: list[str] = [
    "Operation time (h)",
    "Time of the day (h)",
    "month",
    "Power input (kW)",
    "Price of electricity ($USD/kWh)",
]


def _downsample(values: list[float], max_points: int) -> list[float]:
    """Downsample a list of floats to at most max_points via uniform stride.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(max_points)
    """
    n = len(values)
    if n <= max_points:
        return values
    stride = n / max_points
    return [values[int(i * stride)] for i in range(max_points)]


def _extract_step1(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Extract step 1 (power profile) output.

    Summary: scalar KPIs + chart series (downsampled to ≤200 points).
    Artifact: operation_data.parquet.

    For the Generated PV profile, the engine also surfaces a higher-density
    chart series (`pv_chart_hires`); when present it is used for the chart
    arrays so the front-end renders a smoother curve. The operation_data
    parquet remains the 24-tuple hourly series consumed by downstream stages.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(N) where N is the number of operation data rows
    """
    rows = raw["operation_data"]
    df = pd.DataFrame(rows, columns=_STEP1_COLUMNS)

    power_col = "Power input (kW)"
    hour_col = "Operation time (h)"
    price_col = "Price of electricity ($USD/kWh)"

    pv_chart_hires = raw.get("pv_chart_hires")
    if pv_chart_hires:
        hour_values = [float(v) for v in pv_chart_hires["hours"]]
        power_values = [float(v) for v in pv_chart_hires["power_kw"]]
        flat_price = float(df[price_col].iloc[0]) if len(df) else 0.0
        price_values = [flat_price] * len(hour_values)
    else:
        power_values = [float(v) for v in df[power_col]]
        hour_values = [float(v) for v in df[hour_col]]
        price_values = [float(v) for v in df[price_col]]

    # First 24 rows for the PDF power-profile data table (representative day)
    _TABLE_MAX_ROWS = 24
    table_rows = min(_TABLE_MAX_ROWS, len(df))
    table_operation_data: list[dict[str, float]] = []
    tod_col = "Time of the day (h)"
    for i in range(table_rows):
        table_operation_data.append({
            "hour": float(df.iloc[i][hour_col]),
            "time_of_day": float(df.iloc[i][tod_col]),
            "power_kw": round(float(df.iloc[i][power_col]), 2),
            "price": round(float(df.iloc[i][price_col]), 4),
        })

    summary: dict[str, Any] = {
        "representative_length_h": raw["representative_length_h"],
        "profile_time_interval_h": raw["profile_time_interval_h"],
        "max_power_kw": raw["max_power_kw"],
        "avg_power_kw": float(df[power_col].mean()),
        "n_rows": len(df),
        # First 24h for PDF data table
        "table_operation_data": table_operation_data,
        # Chart series (downsampled for frontend rendering)
        "chart_hours": _downsample(hour_values, _MAX_CHART_POINTS),
        "chart_power_kw": _downsample(power_values, _MAX_CHART_POINTS),
        "chart_price_usd_kwh": _downsample(price_values, _MAX_CHART_POINTS),
    }
    artifacts: dict[str, bytes] = {
        "operation_data.parquet": _df_to_parquet_bytes(df),
    }
    return summary, artifacts


def _extract_step2(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Extract step 2 (cell design) output.

    Summary: membrane/catalyst/cell metadata + chart series.
    Artifacts: polarization_curve.parquet, crossover_curve.parquet.
    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is the number of points in the curves
    """
    output = raw["output"]

    membrane = output["membrane"]
    catalyst = output["catalyst"]
    cell = output["electrolysis_cell"]

    pol_df = pd.DataFrame(output["polarization_curve"])
    cross_df = pd.DataFrame(output["crossover_curve"])

    # Downsample polarization curve for Chart.js
    cd_vals = [float(v) for v in pol_df["Current density"]]
    ocv_vals = [float(v) for v in pol_df["Open circuit voltage (V)"]]
    hfr_vals = [float(v) for v in pol_df["HFR free Voltage (V)"]]
    cell_v_vals = [float(v) for v in pol_df["Cell Voltage (V)"]]
    # Ohmic loss = Cell Voltage - HFR-free Voltage (matches reference chart label)
    ohmic_loss_vals = [cv - hf for cv, hf in zip(cell_v_vals, hfr_vals)]

    # Crossover curve (typically small, ≤20 points — no downsampling needed)
    cross_cd = [float(v) for v in cross_df["Current density (A/cm2)"]]
    cross_h2_flux = [float(v) for v in cross_df["H2 crossover flux (mmol/m2s)"]]
    cross_h2_pct = [float(v) for v in cross_df["Percentage of H2 in O2 without GRC"]]
    cross_h2_grc = [float(v) for v in cross_df["Percentage of H2 in O2 with GRC"]]

    summary: dict[str, Any] = {
        "membrane_name": membrane.get("name", "N/A"),
        "membrane_thickness_cm": membrane.get("initial_thickness_cm"),
        "membrane_temperature_K": membrane.get("operating_Temperature_K"),
        "catalyst_name": catalyst.get("name", "N/A"),
        "catalyst_loading_mg_per_cm2": catalyst.get("loading_mg_per_cm2"),
        "catalyst_contact_resistance": catalyst.get("contact_resistance"),
        "cathode_pressure_bar": cell.get("cathode_pressure"),
        "operating_temperature_K": cell.get("operating_Temperature_K"),
        # Keep nested for PDF report
        "membrane": membrane,
        "catalyst": catalyst,
        "electrolysis_cell": cell,
        # Polarization chart series (downsampled)
        "chart_pol_current_density": _downsample(cd_vals, _MAX_CHART_POINTS),
        "chart_pol_ocv": _downsample(ocv_vals, _MAX_CHART_POINTS),
        "chart_pol_hfr_free": _downsample(hfr_vals, _MAX_CHART_POINTS),
        "chart_pol_cell_voltage": _downsample(cell_v_vals, _MAX_CHART_POINTS),
        "chart_pol_ohmic_loss": _downsample(ohmic_loss_vals, _MAX_CHART_POINTS),
        # Crossover chart series (dual-axis: percentage + flux)
        "chart_cross_current_density": cross_cd,
        "chart_cross_h2_flux": cross_h2_flux,
        "chart_cross_h2_pct": cross_h2_pct,
        "chart_cross_h2_grc": cross_h2_grc,
    }

    artifacts: dict[str, bytes] = {
        "polarization_curve.parquet": _df_to_parquet_bytes(pol_df),
        "crossover_curve.parquet": _df_to_parquet_bytes(cross_df),
    }
    return summary, artifacts


def _extract_step3(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Extract step 3 (plant modeling) output.

    Separates the embedded "BOP energy and mass balances" column from the
    modeling data into its own JSON artifact, keyed by hour index.

    Summary: accumulated_data + BOL_yearly_hydrogen_production.
    Artifacts: modeling_data.parquet (without BOP), bop_streams.json.
    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is the number of modeling data rows
    """
    model_rows = raw["Model_data"]
    df = pd.DataFrame(model_rows)

    # Extract BOP column into a separate JSON keyed by row index
    bop_col = "BOP energy and mass balances"
    bop_by_hour: dict[str, Any] = {
        str(idx): row for idx, row in enumerate(df[bop_col])
    }
    df = df.drop(columns=[bop_col])

    # Daily operation chart data (Chart 3 in notebook): Current density line
    # + Electricity price line on first representative day (≤24 rows).
    _DAILY_MAX_HOURS = 24
    daily_mask = df["Operation time (h)"] < _DAILY_MAX_HOURS
    daily_df = df[daily_mask]
    chart_daily_tod = [float(v) for v in daily_df["Time of the day (h)"]]
    chart_daily_current_density = [
        float(v) for v in daily_df["Current density (A/cm2)"]
    ]
    chart_daily_price = [
        float(v) for v in daily_df["Price of electricity ($USD/kWh)"]
    ]

    # Full hourly data for the year/month/day selector (yearly profiles only).
    # Stored un-downsampled so the JS can group by hour-of-day or day index.
    n_hours = len(df)
    _is_yearly = n_hours > _DAILY_MAX_HOURS
    chart_all_hours: list[float] = []
    chart_all_tod: list[float] = []
    chart_all_current_density: list[float] = []
    chart_all_price: list[float] = []
    chart_all_month: list[int] = []
    if _is_yearly:
        chart_all_hours = [float(v) for v in df["Operation time (h)"]]
        chart_all_tod = [float(v) for v in df["Time of the day (h)"]]
        chart_all_current_density = [float(v) for v in df["Current density (A/cm2)"]]
        chart_all_price = [float(v) for v in df["Price of electricity ($USD/kWh)"]]
        chart_all_month = [int(v) for v in df["Month"]]

    # Extract power breakdown series for the stacked power profile chart.
    # Use Operation time (h) as x-axis to cover full range (24h or 8760h).
    # Downsample to keep chart data reasonable for the frontend.
    _PP_MAX_POINTS = 300
    chart_hours_s3 = [float(v) for v in df["Operation time (h)"]]
    chart_stack_energy = [float(v) for v in df["Stacks energy consumption per train (kWh)"]]
    chart_pump_power = [float(v) for v in df["Pump power per train (kW)"]]
    chart_cooler_power = [float(v) for v in df["Main cooler power per train (kW)"]]
    chart_compression_power = [float(v) for v in df["Compression power per train (kW)"]]
    chart_compression_cooling_power = [
        float(v) for v in df["Compression cooling power (kW)"]
    ]
    chart_h2_production = [float(v) for v in df["Plant H2 generation (kg H2)"]]
    # Compute cumulative H2 on full data BEFORE downsampling for accuracy
    chart_h2_cumulative = [float(v) for v in np.cumsum(chart_h2_production)]

    # Plant-level power and stacking metadata for the Calicat reference chart.
    # The chart draws overlapping bars: one per stack + a gray bar for total
    # plant power (including PSU/BOP overhead above the stacks).
    chart_plant_energy = [float(v) for v in df["Plant energy consumption (kWh)"]]
    chart_power_input = [float(v) for v in df["Plant power input (kW)"]]

    # Full-resolution arrays for the power profile stacked chart month/day selector.
    # Stored un-downsampled so the JS can compute daily averages at any granularity.
    # Only populated for yearly profiles; daily profiles use chart_pp_* directly.
    chart_all_pp_stack_energy: list[float] = []
    chart_all_pp_plant_energy: list[float] = []
    chart_all_pp_power_input: list[float] = []
    chart_all_pp_h2_production: list[float] = []
    if _is_yearly:
        chart_all_pp_stack_energy = chart_stack_energy          # same source, no copy needed
        chart_all_pp_plant_energy = chart_plant_energy
        chart_all_pp_power_input = chart_power_input
        chart_all_pp_h2_production = chart_h2_production        # per-hour (not cumulative)

    # Extract n_stacks and n_trains from the plant_operation_obj
    plant_op = raw.get("plant_operation_obj")
    n_stacks: int = 1
    n_trains: int = 1
    if plant_op is not None:
        n_stacks = int(getattr(
            plant_op.stacks_per_train_obj, "n_stacks_per_train", 1
        ))
        n_trains = int(getattr(plant_op, "n_trains", 1))

    # Daily KPIs from BOL 24h simulation (accumulated_data)
    accum_list = raw.get("accumulated_data", [])
    daily_h2_kg = 0.0
    daily_energy_kwh = 0.0
    daily_electricity_cost_usd = 0.0
    if accum_list and isinstance(accum_list, list) and len(accum_list) > 0:
        last_record = accum_list[-1]
        daily_h2_kg = float(last_record.get(
            "Accumulated hydrogen generation (kg H2)", 0
        ))
        daily_energy_kwh = float(last_record.get(
            "Accumulated energy consumption (kWh)", 0
        ))
        daily_electricity_cost_usd = float(last_record.get(
            "Accumulated electricity cost ($USD)", 0
        ))

    # Average energy per kg H2
    avg_energy_per_kg_h2 = (
        round(daily_energy_kwh / daily_h2_kg, 2)
        if daily_h2_kg > 0
        else 0.0
    )

    # Additional daily arrays for the hourly tables around the power chart.
    # chart_daily_power_input: plant power (kW) per hour for the top table.
    # chart_daily_stack_energy_per_kg: stack kWh / kg H2 for the bottom table;
    #   zero for hours where no H2 is produced (division guard).
    chart_daily_power_input = [float(v) for v in daily_df["Plant power input (kW)"]]
    _daily_se = [float(v) for v in daily_df["Stacks energy consumption per train (kWh)"]]
    _daily_h2h = [float(v) for v in daily_df["Plant H2 generation (kg H2)"]]
    chart_daily_stack_energy_per_kg = [
        round(se / (h2 * n_trains), 2) if h2 > 0 else 0.0
        for se, h2 in zip(_daily_se, _daily_h2h)
    ]

    # BOL yearly approximations (daily × 365) for the accumulated-metrics table.
    bol_yearly_energy_kwh = round(daily_energy_kwh * 365, 0)
    bol_yearly_cost_usd = round(daily_electricity_cost_usd * 365, 2)

    summary: dict[str, Any] = {
        "accumulated_data": raw.get("accumulated_data", {}),
        "BOL_yearly_hydrogen_production": raw["BOL_yearly_hydrogen_production"],
        "n_rows": n_hours,
        # Daily KPIs for PDF report text blocks
        "daily_h2_production_kg": round(daily_h2_kg, 2),
        "daily_energy_consumption_kwh": round(daily_energy_kwh, 2),
        "daily_electricity_cost_usd": round(daily_electricity_cost_usd, 2),
        "avg_energy_per_kg_h2_kwh": avg_energy_per_kg_h2,
        # Hourly tables (top/bottom) around the power profile chart
        "chart_daily_power_input": chart_daily_power_input,
        "chart_daily_stack_energy_per_kg": chart_daily_stack_energy_per_kg,
        "bol_yearly_energy_kwh": bol_yearly_energy_kwh,
        "bol_yearly_cost_usd": bol_yearly_cost_usd,
        # Daily operation chart (Chart 3): first-day data (always present)
        "chart_daily_tod": chart_daily_tod,
        "chart_daily_current_density": chart_daily_current_density,
        "chart_daily_price": chart_daily_price,
        # Full hourly data for year/month/day selector (yearly profiles only)
        "chart_all_hours": chart_all_hours,
        "chart_all_tod": chart_all_tod,
        "chart_all_current_density": chart_all_current_density,
        "chart_all_price": chart_all_price,
        "chart_all_month": chart_all_month,
        # Power breakdown chart series (downsampled for frontend rendering)
        "chart_pp_hours": _downsample(chart_hours_s3, _PP_MAX_POINTS),
        "chart_pp_stack_energy": _downsample(chart_stack_energy, _PP_MAX_POINTS),
        "chart_pp_pump_power": _downsample(chart_pump_power, _PP_MAX_POINTS),
        "chart_pp_cooler_power": _downsample(chart_cooler_power, _PP_MAX_POINTS),
        "chart_pp_compression_power": _downsample(chart_compression_power, _PP_MAX_POINTS),
        "chart_pp_compression_cooling_power": _downsample(chart_compression_cooling_power, _PP_MAX_POINTS),
        "chart_pp_h2_production": _downsample(chart_h2_production, _PP_MAX_POINTS),
        "chart_pp_h2_cumulative": _downsample(chart_h2_cumulative, _PP_MAX_POINTS),
        # Stacking chart: total plant power, power input curve, stack count
        "chart_pp_plant_energy": _downsample(chart_plant_energy, _PP_MAX_POINTS),
        "chart_pp_power_input": _downsample(chart_power_input, _PP_MAX_POINTS),
        "chart_pp_n_stacks": n_stacks,
        "chart_pp_n_trains": n_trains,
        # Full-resolution arrays for month/day selector (yearly only; empty list = daily profile)
        "chart_all_pp_stack_energy": chart_all_pp_stack_energy,
        "chart_all_pp_plant_energy": chart_all_pp_plant_energy,
        "chart_all_pp_power_input": chart_all_pp_power_input,
        "chart_all_pp_h2_production": chart_all_pp_h2_production,
    }

    bop_bytes = json.dumps(bop_by_hour, ensure_ascii=False).encode("utf-8")
    artifacts: dict[str, bytes] = {
        "modeling_data.parquet": _df_to_parquet_bytes(df),
        "bop_streams.json": bop_bytes,
    }
    return summary, artifacts


def _extract_step4(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Extract step 4 (CAPEX) output.

    All data is small enough to live entirely in the summary.
    Flattens scalar KPIs so the template can render the two-table layout
    matching the reference notebook output.
    Cyclomatic complexity: 1
    Algorithmic complexity: O(S) where S is the size of the raw dictionary
    """
    summary: dict[str, Any] = dict(raw)

    installed = raw.get("Plant_installed_cost", {})
    mea_up = raw.get("MEA_upfront_costs", {})
    mea_repl = raw.get("MEA_replacement_costs", {})
    stack_ref = raw.get("Stack_cost_reference", {})
    om = raw.get("Operation_and_maintenance_cost", {})
    cat = raw.get("catalyst_breakdown", {})

    # Table 1: Plant installed cost
    summary["Electrolyzer_total_CAPEX_USD"] = float(installed.get("Electrolyzer_total_capex", 0))
    summary["Installed_CAPEX_per_kW_USD"] = float(installed.get("Installed_Electrolyzer_CAPEX_cost_kW", 0))
    summary["Plant_capacity_kW"] = float(installed.get("Plant_capacity_kW", 0))
    summary["Extra_cost_USD"] = float(installed.get("Extra_cost_USD", 0))
    summary["Extra_cost_per_kW_USD"] = float(installed.get("Extra_cost_per_kW", 0))

    # Table 2: MEA upfront (per cm², kW, stack, plant)
    summary["MEA_upfront_per_cm2"] = float(mea_up.get("MEA_upfront_cost_per_cm2", 0))
    summary["MEA_upfront_per_kW"] = float(mea_up.get("MEA_upfront_cost_per_kW", 0))
    summary["MEA_upfront_per_stack"] = float(mea_up.get("MEA_upfront_cost_per_stack", 0))
    summary["MEA_upfront_plant"] = float(mea_up.get("MEA_upfront_cost_in_plant", 0))

    # Table 2: MEA replacement (per cm², kW, stack, plant)
    summary["MEA_replacement_per_cm2"] = float(mea_repl.get("MEA_replacement_cost_per_cm2", 0))
    summary["MEA_replacement_per_kW"] = float(mea_repl.get("MEA_replacement_cost_per_kW", 0))
    summary["MEA_replacement_per_stack"] = float(mea_repl.get("MEA_replacement_cost_per_stack", 0))
    summary["MEA_replacement_plant"] = float(mea_repl.get("MEA_replacement_cost", 0))

    # Table 2: Catalyst amounts (g)
    summary["catalyst_per_cm2_g"] = float(cat.get("catalyst_per_cm2_g", 0))
    summary["catalyst_per_kW_g"] = float(cat.get("catalyst_per_kW_g", 0))
    summary["catalyst_per_stack_g"] = float(cat.get("catalyst_per_stack_g", 0))
    summary["catalyst_total_g"] = float(cat.get("catalyst_total_g", 0))

    # Legacy keys kept for chart compatibility
    summary["MEA_upfront_cost_per_cm2_USD"] = summary["MEA_upfront_per_cm2"]
    summary["MEA_replacement_cost_per_cm2_USD"] = summary["MEA_replacement_per_cm2"]
    summary["Complete_stack_cost_USD"] = float(stack_ref.get("complete_stack_cost", 0))
    summary["Complete_stack_cost_per_kW_USD"] = float(stack_ref.get("complete_stack_cost_per_kW", 0))
    summary["O_and_M_cost_per_year_USD"] = float(
        om.get("Operation_and_maintenance_cost_USD_per_year", 0)
    )

    artifacts: dict[str, bytes] = {}
    return summary, artifacts


def _extract_step5(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Extract step 5 (LCOH calculation) output.

    Summary: LCOH value, contribution breakdown, degradation time series
    (downsampled), LCOH yearly data, and EOL scalar KPIs.
    Artifacts: modeling_data.parquet (full EOL degradation log, matches
    refcode stage_6_results_storage naming), lcoh_yearly.parquet.
    Cyclomatic complexity: 3
    Algorithmic complexity: O(N) where N is the number of modeling data rows
    """
    lcoh_calc = raw["LCOH_calculation"]

    # Convert numpy floats to native Python floats for JSON serialization
    contributions_clean: dict[str, float] = {
        k: float(v) for k, v in lcoh_calc["contributions_dict"].items()
    }

    # Operation log from Model_data
    model_rows = raw["Model_data"]
    op_df = pd.DataFrame(model_rows)
    bop_col = "BOP energy and mass balances"
    if bop_col in op_df.columns:
        op_df = op_df.drop(columns=[bop_col])

    # LCOH yearly progression
    lcoh_df = pd.DataFrame(lcoh_calc["LCOH_data"])

    # --- Degradation time series (downsampled for Chart.js) ---
    _DEG_MAX_POINTS = 300
    deg_hours = [float(v) for v in op_df["Operation time (h)"]]
    deg_cell_voltage = [float(v) for v in op_df["Cell voltage (V)"]]
    deg_hfr_free = [float(v) for v in op_df["HFR free cell voltage (V)"]]
    deg_current_density = [float(v) for v in op_df["Current density (A/cm2)"]]
    deg_loading = [float(v) for v in op_df["Loading (mg/cm2)"]]
    # Convert cm to μm for display
    deg_membrane_um = [float(v) * 10_000 for v in op_df["Membrane Thickness (cm)"]]
    deg_h2_crossover = [float(v) for v in op_df["Percentage of H2 in O2 after GRC"]]
    deg_h2_production = [float(v) for v in op_df["Plant H2 generation (kg H2)"]]
    # Convert kg → mol for the production rate chart (H2 molar mass = 2.016 g/mol)
    _H2_MOLAR_MASS_KG = 0.002016
    deg_h2_production_mol = [kg / _H2_MOLAR_MASS_KG for kg in deg_h2_production]
    # Compute cumulative H2 on full data BEFORE downsampling for accuracy
    deg_h2_cumulative = [float(v) for v in np.cumsum(deg_h2_production)]

    # --- Lifetime-degradation series at peak operation hour ---
    # The hourly deg_* series above oscillate with the diurnal power profile
    # (idle at night → peak at noon). Downsampled uniformly they produce a
    # saw-tooth that hides the underlying degradation trend. To show pure
    # degradation, filter to a single hour-of-day (noon) so each sample is
    # taken at peak operation. Mirrors the approach already used for the
    # voltage-drift chart below.
    _LIFETIME_HOUR = 12
    _lt_at_hour_col = "Time of the day (h)"
    lt_hours: list[float] = []
    lt_cell_voltage: list[float] = []
    lt_hfr_free_voltage: list[float] = []
    lt_current_density: list[float] = []
    lt_h2_production: list[float] = []
    lt_h2_production_mol: list[float] = []
    if _lt_at_hour_col in op_df.columns:
        peak_df = op_df[op_df[_lt_at_hour_col] == _LIFETIME_HOUR]
        if not peak_df.empty:
            lt_hours = [float(v) for v in peak_df["Operation time (h)"]]
            lt_cell_voltage = [float(v) for v in peak_df["Cell voltage (V)"]]
            lt_hfr_free_voltage = [float(v) for v in peak_df["HFR free cell voltage (V)"]]
            lt_current_density = [float(v) for v in peak_df["Current density (A/cm2)"]]
            lt_h2_production = [float(v) for v in peak_df["Plant H2 generation (kg H2)"]]
            lt_h2_production_mol = [kg / _H2_MOLAR_MASS_KG for kg in lt_h2_production]

    # --- Chart 9: Voltage drift and energy consumption per kg (notebook cell 70) ---
    # Filter to one specific hour per day (hour 12) to get daily snapshots,
    # then compute drift = (energy_t - energy_t-1) * 3600 / 96485 / 24 * 1e6 µV/h
    # with 3-point moving-average smoothing.
    _DRIFT_HOUR = 12
    _FARADAY_CONST = 96485
    _HOURS_PER_DAY = 24
    at_hour_col = "Time of the day (h)"
    energy_col = "Stack efficiency (kWh/kg H2)"
    drift_hours_kh: list[float] = []
    drift_smoothed: list[float] = []
    drift_energy_per_kg: list[float] = []
    if at_hour_col in op_df.columns and energy_col in op_df.columns:
        at_hour_df = op_df[op_df[at_hour_col] == _DRIFT_HOUR]
        if len(at_hour_df) > 2:
            epkg = [float(v) for v in at_hour_df[energy_col]]
            t_h = [float(v) for v in at_hour_df["Operation time (h)"]]

            # Raw drift (N-1 points)
            raw_drift: list[float] = []
            for i in range(1, len(epkg)):
                day_d = (epkg[i] - epkg[i - 1]) * 3600 / _FARADAY_CONST
                raw_drift.append(day_d / _HOURS_PER_DAY * 1e6)

            # 3-point moving average (notebook algorithm, edge-padded)
            if len(raw_drift) >= 3:
                prev = [raw_drift[0]] + raw_drift[:-1]
                nxt = raw_drift[1:] + [raw_drift[-1]]
                drift_smoothed = [
                    (a + b + c) / 3
                    for a, b, c in zip(prev, raw_drift, nxt)
                ]
            else:
                drift_smoothed = list(raw_drift)

            # Align axes: N-1 points, using first N-1 time values
            drift_hours_kh = [v * 1e-3 for v in t_h[:-1]]
            drift_energy_per_kg = epkg[:-1]

    # --- LCOH yearly data (typically ≤25 rows, no downsampling needed) ---
    # Filter out the "Total" row: its "Project time" is the sum of all years
    # (e.g. 300 for 25 years), so exclude any row with year > 100.
    _MAX_REASONABLE_YEAR = 100
    lcoh_yearly_filtered = lcoh_df[
        lcoh_df["Project time (years)"].apply(
            lambda x: isinstance(x, (int, float)) and x <= _MAX_REASONABLE_YEAR
        )
    ]
    lcoh_years = [int(v) for v in lcoh_yearly_filtered["Project time (years)"]]
    lcoh_lev_electricity = [
        float(v) for v in lcoh_yearly_filtered["Levelyzed electricity cost ($USD)"]
    ]
    lcoh_lev_capex = [
        float(v) for v in lcoh_yearly_filtered["Levelyzed Capital expenses ($USD)"]
    ]
    lcoh_lev_replacement = [
        float(v) for v in lcoh_yearly_filtered["Levelyzed replacement cost ($USD)"]
    ]
    lcoh_lev_om = [
        float(v) for v in lcoh_yearly_filtered["Levelyzed O&M costs ($USD)"]
    ]
    lcoh_accum_margin = [
        float(v) for v in lcoh_yearly_filtered["Accumulated levelized margin (M$USD)"]
    ]
    lcoh_h2_produced = [
        float(v) for v in lcoh_yearly_filtered["Amount of hydrogen produced (kg)"]
    ]
    lcoh_lev_h2_produced = [
        float(v) for v in lcoh_yearly_filtered["Levelyzed amount of H2 produced (kg)"]
    ]

    # --- Shutdown counter: transitions where Current density crosses
    # downward through zero (>0 → ≤0). Reported in the PDF degradation
    # section as the lifetime shutdown count.
    cd_array = op_df["Current density (A/cm2)"].to_numpy()
    n_shutdowns = int(((cd_array[:-1] > 0) & (cd_array[1:] <= 0)).sum()) if len(cd_array) > 1 else 0

    # --- EOL scalar KPIs (from last log entry) ---
    last_entry = model_rows[-1] if model_rows else {}
    eol_hours = int(last_entry.get("Operation time (h)", 0))
    eol_membrane_um = float(last_entry.get("Membrane Thickness (cm)", 0)) * 10_000
    eol_loading = float(last_entry.get("Loading (mg/cm2)", 0))
    eol_hfr = float(last_entry.get("HFR of cell (ohm*cm2)", 0))

    # --- Additional text-block KPIs for PDF report ---
    _HOURS_PER_YEAR = 8760
    eol_lifetime_years = round(eol_hours / _HOURS_PER_YEAR, 2) if eol_hours else 0.0

    first_year_h2_kg = round(lcoh_h2_produced[0], 0) if lcoh_h2_produced else 0.0
    h2_yearly_drop_kg = (
        round(lcoh_h2_produced[0] - lcoh_h2_produced[1], 0)
        if len(lcoh_h2_produced) > 1
        else 0.0
    )
    net_actual_value_musd = (
        round(lcoh_accum_margin[-1], 2) if lcoh_accum_margin else 0.0
    )

    summary: dict[str, Any] = {
        "lcoh_usd_per_kg": float(lcoh_calc["LCOH ($USD/kg)"]),
        "contributions": contributions_clean,
        # EOL KPIs
        "eol_hours": eol_hours,
        "eol_lifetime_years": eol_lifetime_years,
        "eol_membrane_thickness_um": round(eol_membrane_um, 1),
        "eol_remaining_loading": round(eol_loading, 4),
        "eol_final_hfr": round(eol_hfr, 6),
        "n_shutdowns": n_shutdowns,
        # LCOH text-block KPIs for PDF report
        "first_year_h2_production_kg": first_year_h2_kg,
        "h2_production_yearly_drop_kg": h2_yearly_drop_kg,
        "net_actual_value_musd": net_actual_value_musd,
        # Degradation chart series (downsampled)
        "chart_deg_hours": _downsample(deg_hours, _DEG_MAX_POINTS),
        "chart_deg_cell_voltage": _downsample(deg_cell_voltage, _DEG_MAX_POINTS),
        "chart_deg_hfr_free_voltage": _downsample(deg_hfr_free, _DEG_MAX_POINTS),
        "chart_deg_current_density": _downsample(deg_current_density, _DEG_MAX_POINTS),
        "chart_deg_loading": _downsample(deg_loading, _DEG_MAX_POINTS),
        "chart_deg_membrane_thickness_um": _downsample(deg_membrane_um, _DEG_MAX_POINTS),
        "chart_deg_h2_crossover_pct": _downsample(deg_h2_crossover, _DEG_MAX_POINTS),
        "chart_deg_h2_production": _downsample(deg_h2_production, _DEG_MAX_POINTS),
        "chart_deg_h2_production_mol": _downsample(deg_h2_production_mol, _DEG_MAX_POINTS),
        "chart_deg_h2_cumulative": _downsample(deg_h2_cumulative, _DEG_MAX_POINTS),
        # Lifetime degradation series at peak operating hour (1 sample/day):
        # used by Charts 5/6/7 to show pure degradation without diurnal noise.
        "chart_lt_hours": _downsample(lt_hours, _DEG_MAX_POINTS),
        "chart_lt_cell_voltage": _downsample(lt_cell_voltage, _DEG_MAX_POINTS),
        "chart_lt_hfr_free_voltage": _downsample(lt_hfr_free_voltage, _DEG_MAX_POINTS),
        "chart_lt_current_density": _downsample(lt_current_density, _DEG_MAX_POINTS),
        "chart_lt_h2_production": _downsample(lt_h2_production, _DEG_MAX_POINTS),
        "chart_lt_h2_production_mol": _downsample(lt_h2_production_mol, _DEG_MAX_POINTS),
        # Chart 9: Voltage drift and energy consumption per kg
        "chart_drift_hours_kh": _downsample(drift_hours_kh, _DEG_MAX_POINTS),
        "chart_drift_uvh": _downsample(drift_smoothed, _DEG_MAX_POINTS),
        "chart_drift_energy_per_kg": _downsample(drift_energy_per_kg, _DEG_MAX_POINTS),
        # LCOH yearly chart series
        "chart_lcoh_years": lcoh_years,
        "chart_lcoh_lev_electricity": lcoh_lev_electricity,
        "chart_lcoh_lev_capex": lcoh_lev_capex,
        "chart_lcoh_lev_replacement": lcoh_lev_replacement,
        "chart_lcoh_lev_om": lcoh_lev_om,
        "chart_lcoh_accum_margin": lcoh_accum_margin,
        "chart_lcoh_h2_produced": lcoh_h2_produced,
        "chart_lcoh_lev_h2_produced": lcoh_lev_h2_produced,
    }

    # Upstream pipeline KPIs (stage 1, 2, 3, 4 inputs + outputs) attached
    # by StepExecutor when target_step == 5. Lets optimization mesh export
    # surface the full refcode scenario_compilation column set per case.
    pipeline_kpis = raw.get("pipeline_kpis")
    if isinstance(pipeline_kpis, dict):
        for key, value in pipeline_kpis.items():
            summary.setdefault(key, value)

    # Voltage drift over stack lifetime (uV/h) — average of the smoothed
    # drift series computed above for chart 9. The refcode reports a single
    # scalar in scenarios_compilation.csv; we use the mean of the smoothed
    # values when available, else None.
    voltage_drift_uvh: float | None = None
    if drift_smoothed:
        voltage_drift_uvh = float(sum(drift_smoothed) / len(drift_smoothed))
    summary["voltage_drift_uvh"] = voltage_drift_uvh

    # EOL stack efficiency (kWh/kg H2) at peak operation hour (last point
    # of the lifetime peak series, falling back to last log entry).
    eol_efficiency_kwh_per_kg: float | None = None
    if "Stack efficiency (kWh/kg H2)" in op_df.columns and len(op_df) > 0:
        eol_efficiency_kwh_per_kg = float(
            op_df["Stack efficiency (kWh/kg H2)"].iloc[-1]
        )
    summary["eol_efficiency_kwh_per_kg"] = eol_efficiency_kwh_per_kg

    # First year water consumption (Ton/year) — sum of water column across
    # the first 8760 hours scaled to yearly, or whatever's available.
    first_year_water_ton: float | None = None
    if "Plant water consumption (kg H2O)" in op_df.columns and len(op_df) > 0:
        _HOURS_PER_YEAR = 8760
        first_year_df = op_df[op_df["Operation time (h)"] < _HOURS_PER_YEAR]
        if len(first_year_df) > 0:
            first_year_water_kg = float(
                first_year_df["Plant water consumption (kg H2O)"].sum()
            )
            first_year_water_ton = first_year_water_kg / 1000.0
    summary["first_year_water_consumption_ton"] = first_year_water_ton

    # "Project time (years)" mixes int years with the string "Total" (sum row
    # appended in economics.py). Coerce to string at serialization time so
    # pyarrow doesn't fail trying to infer int64. In-memory consumers above
    # still filter the Total row with isinstance(x, (int, float)).
    lcoh_df_out = lcoh_df.copy()
    lcoh_df_out["Project time (years)"] = lcoh_df_out["Project time (years)"].astype(str)
    artifacts: dict[str, bytes] = {
        "modeling_data.parquet": _df_to_parquet_bytes(op_df),
        "lcoh_yearly.parquet": _df_to_parquet_bytes(lcoh_df_out),
    }
    return summary, artifacts


def _extract_step6(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Extract step 6 (consolidation) output.

    Summary: status marker.  Artifact: full scenario results as JSON.
    Cyclomatic complexity: 1
    Algorithmic complexity: O(S) where S is the size of the raw dictionary
    """
    summary: dict[str, Any] = {"status": "consolidated"}
    scenario_bytes = json.dumps(raw, ensure_ascii=False, default=str).encode("utf-8")
    artifacts: dict[str, bytes] = {
        "scenario_results.json": scenario_bytes,
    }
    return summary, artifacts


# -- Dispatcher ---------------------------------------------------------------

_EXTRACTORS: dict[int, Callable[..., tuple[dict[str, Any], dict[str, bytes]]]] = {
    1: _extract_step1,
    2: _extract_step2,
    3: _extract_step3,
    4: _extract_step4,
    5: _extract_step5,
    6: _extract_step6,
}
