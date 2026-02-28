"""Splits raw engine step outputs into DB-friendly summaries and file artifacts.

The scientific engine produces raw dicts with nested data and large DataFrames
per step.  This module provides ``extract_step_output`` which dispatches to
per-step extractors that separate each step's output into:

- **output_summary** (small dict, stored in DB as JSONB)
- **artifacts** (dict of filename to bytes, stored as files in Docker volume)

Cyclomatic complexity: extract_step_output = 2
Cyclomatic complexity: _extract_step1 = 1
Cyclomatic complexity: _extract_step2 = 1
Cyclomatic complexity: _extract_step3 = 1
Cyclomatic complexity: _extract_step4 = 1
Cyclomatic complexity: _extract_step5 = 2
Cyclomatic complexity: _extract_step6 = 1
Cyclomatic complexity: _df_to_parquet_bytes = 1
"""
from __future__ import annotations

import io
import json
from typing import Any, Callable

import pandas as pd


# -- Public API ---------------------------------------------------------------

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
    """
    extractor = _EXTRACTORS.get(step_number)
    if extractor is None:
        raise ValueError(
            f"No extractor for step {step_number}. "
            f"Valid steps: {sorted(_EXTRACTORS)}"
        )
    return extractor(raw_results)


# -- Helpers ------------------------------------------------------------------

def _df_to_parquet_bytes(df: pd.DataFrame) -> bytes:
    """Serialize a DataFrame to Parquet bytes in memory.

    Cyclomatic complexity: 1
    """
    buf = io.BytesIO()
    df.to_parquet(buf, index=False, engine="pyarrow")
    return buf.getvalue()


# -- Per-step extractors (private) --------------------------------------------

_STEP1_COLUMNS: list[str] = [
    "Operation time (h)",
    "Time of the day (h)",
    "month",
    "Power input (kW)",
    "Price of electricity ($USD/kWh)",
]


def _extract_step1(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Extract step 1 (power profile) output.

    Summary: scalar KPIs.  Artifact: operation_data.parquet.
    Cyclomatic complexity: 1
    """
    rows = raw["operation_data"]
    df = pd.DataFrame(rows, columns=_STEP1_COLUMNS)

    power_col = "Power input (kW)"
    summary: dict[str, Any] = {
        "representative_length_h": raw["representative_length_h"],
        "profile_time_interval_h": raw["profile_time_interval_h"],
        "max_power_kw": raw["max_power_kw"],
        "avg_power_kw": float(df[power_col].mean()),
        "n_rows": len(df),
    }
    artifacts: dict[str, bytes] = {
        "operation_data.parquet": _df_to_parquet_bytes(df),
    }
    return summary, artifacts


def _extract_step2(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Extract step 2 (cell design) output.

    Summary: membrane/catalyst/cell metadata.
    Artifacts: polarization_curve.parquet, crossover_curve.parquet.
    Cyclomatic complexity: 1
    """
    output = raw["output"]

    summary: dict[str, Any] = {
        "membrane": output["membrane"],
        "catalyst": output["catalyst"],
        "electrolysis_cell": output["electrolysis_cell"],
    }

    pol_df = pd.DataFrame(output["polarization_curve"])
    cross_df = pd.DataFrame(output["crossover_curve"])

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
    """
    model_rows = raw["Model_data"]
    df = pd.DataFrame(model_rows)

    # Extract BOP column into a separate JSON keyed by row index
    bop_col = "BOP energy and mass balances"
    bop_by_hour: dict[str, Any] = {
        str(idx): row for idx, row in enumerate(df[bop_col])
    }
    df = df.drop(columns=[bop_col])

    summary: dict[str, Any] = {
        "accumulated_data": raw.get("accumulated_data", {}),
        "BOL_yearly_hydrogen_production": raw["BOL_yearly_hydrogen_production"],
        "n_rows": len(df),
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
    Cyclomatic complexity: 1
    """
    summary: dict[str, Any] = dict(raw)
    artifacts: dict[str, bytes] = {}
    return summary, artifacts


def _extract_step5(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Extract step 5 (LCOH calculation) output.

    Summary: LCOH value and contribution breakdown.
    Artifacts: operation_log.parquet, lcoh_yearly.parquet.
    Cyclomatic complexity: 2
    """
    lcoh_calc = raw["LCOH_calculation"]

    summary: dict[str, Any] = {
        "lcoh_usd_per_kg": lcoh_calc["LCOH ($USD/kg)"],
        "contributions": lcoh_calc["contributions_dict"],
    }

    # Operation log from Model_data
    model_rows = raw["Model_data"]
    op_df = pd.DataFrame(model_rows)
    bop_col = "BOP energy and mass balances"
    if bop_col in op_df.columns:
        op_df = op_df.drop(columns=[bop_col])

    # LCOH yearly progression
    lcoh_df = pd.DataFrame(lcoh_calc["LCOH_data"])

    artifacts: dict[str, bytes] = {
        "operation_log.parquet": _df_to_parquet_bytes(op_df),
        "lcoh_yearly.parquet": _df_to_parquet_bytes(lcoh_df),
    }
    return summary, artifacts


def _extract_step6(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Extract step 6 (consolidation) output.

    Summary: status marker.  Artifact: full scenario results as JSON.
    Cyclomatic complexity: 1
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
