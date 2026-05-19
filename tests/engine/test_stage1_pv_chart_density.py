"""Tests for the higher-resolution chart series used by the PV profile chart.

The PV profile chart in step 1 looks angular because it has only 24
hourly samples. The engine still simulates at hourly granularity (24
tuples per representative day), but `_generate_pv_profile` now also
returns a finer-grained `pv_chart_hires` series for the front-end chart
so the curve renders smoothly without changing the simulation contract.

# Cyclomatic complexity: each test = 1
# Algorithmic complexity: O(N) where N is the number of chart points
"""
from __future__ import annotations

from app.engine.output_extractor import extract_step_output
from app.engine.stages.stage1_power_profile import (
    _generate_pv_profile,
    run as stage1_run,
)


def test_generate_pv_profile_returns_hires_chart_series() -> None:
    """`_generate_pv_profile` returns the 24-row operation DataFrame *and*
    a `pv_chart_hires` dict with strictly more samples for chart rendering.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    operation_df, chart_hires = _generate_pv_profile(
        p_max_kw=5_000.0, capacity_factor=0.3,
    )
    assert len(operation_df) == 24, (
        "operation_data must stay at 24 rows so downstream stages are unaffected."
    )
    assert set(chart_hires) >= {"hours", "power_kw"}, (
        f"pv_chart_hires must include 'hours' and 'power_kw'; got {set(chart_hires)}"
    )
    hours = chart_hires["hours"]
    power = chart_hires["power_kw"]
    assert len(hours) == len(power) > 24, (
        f"Chart series must have more than 24 points; got {len(hours)}."
    )
    assert min(hours) >= 0 and max(hours) < 24, (
        f"Chart hours must span [0, 24); got [{min(hours)}, {max(hours)}]."
    )
    assert max(power) <= 5_000.0 + 1e-6, (
        f"Peak chart power must not exceed plant capacity; got {max(power)}."
    )


def test_stage1_run_pv_includes_chart_hires() -> None:
    """`stage1_power_profile.run` surfaces the high-res chart series under
    `pv_chart_hires` when the user picks Generated + PV.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    result = stage1_run({
        "used_power_profile": "Generated",
        "power_profile_type": "PV",
        "plant_design_capacity_kw": 5_000.0,
        "generated_capacity_factor": 0.25,
        "electricity_price_usd_kwh": 0.05,
    })
    assert "pv_chart_hires" in result, (
        "Stage 1 output must include 'pv_chart_hires' for Generated PV profiles."
    )
    hires = result["pv_chart_hires"]
    assert len(hires["hours"]) > 24


def test_stage1_run_non_pv_does_not_include_chart_hires() -> None:
    """Constant generated profile does not produce a `pv_chart_hires` key,
    so unrelated profile types are not affected.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    result = stage1_run({
        "used_power_profile": "Generated",
        "power_profile_type": "Constant",
        "plant_design_capacity_kw": 5_000.0,
        "generated_capacity_factor": 0.5,
        "electricity_price_usd_kwh": 0.05,
    })
    assert "pv_chart_hires" not in result or result.get("pv_chart_hires") is None


def test_extract_step1_prefers_hires_chart_when_available() -> None:
    """`_extract_step1` uses `pv_chart_hires` for the chart series when the
    raw step output includes it, leaving the operation_data parquet
    untouched.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(N) where N is the number of chart points
    """
    s1 = stage1_run({
        "used_power_profile": "Generated",
        "power_profile_type": "PV",
        "plant_design_capacity_kw": 5_000.0,
        "generated_capacity_factor": 0.25,
        "electricity_price_usd_kwh": 0.05,
    })
    summary, artifacts = extract_step_output(1, s1)
    assert len(summary["chart_power_kw"]) > 24, (
        f"Step-1 chart series must inherit hires density; "
        f"got {len(summary['chart_power_kw'])} points."
    )
    assert len(summary["chart_hours"]) == len(summary["chart_power_kw"])
    assert len(summary["chart_price_usd_kwh"]) == len(summary["chart_power_kw"])
    assert summary["n_rows"] == 24, (
        "Underlying operation_data must still have 24 rows."
    )
