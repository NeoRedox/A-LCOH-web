"""Tests for stage 1 electricity price validation (Bug 1B).

The app silently defaulted `electricity_price_usd_kwh` to 0.0 when:
  - The form input was empty / missing AND
  - The CSV (Customized profile) didn't have a 'Price of electricity ($USD/kWh)' column.

Result: a numerically valid but economically meaningless dataset that propagated
through stages 3-6 producing $0 electricity costs and corrupt LCOH values, with
no error visible to the user. This violated the "Nunca silenciar errores"
principle from CLAUDE.md.

Fix:
  - stage1_power_profile.run() must raise UserFacingError when price cannot
    be determined (no CSV column, no manual input). The wizard renders
    UserFacingError as inline UI per the CLAUDE.md browser-facing rule.
  - executor.StepExecutor._validate_required_fields must reject empty-string
    electricity_price_usd_kwh for Generated profile (HTML5 'required' is not
    enough — empty strings pass the required check but get stripped during cast).

Cyclomatic complexity: each test = 1
Algorithmic complexity: as noted per test
"""
from __future__ import annotations

import inspect

import pytest

import app.engine.stages.stage1_power_profile as stage1_module
from app.core.errors import UserFacingError


def test_bug_1b_stage1_raises_when_no_price_anywhere_generated() -> None:
    """Bug 1B: Generated profile with NO electricity_price_usd_kwh in inputs
    must raise UserFacingError, not silently default to 0.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    inputs = {
        "used_power_profile": "Generated",
        "power_profile_type": "Constant",
        "plant_design_capacity_kw": 1000.0,
        "generated_capacity_factor": 0.5,
        # electricity_price_usd_kwh missing (cast strips empty strings)
    }
    with pytest.raises(UserFacingError, match="(?i)electricity price"):
        stage1_module.run(inputs)


def test_bug_1b_stage1_raises_when_csv_no_price_and_no_manual_input() -> None:
    """Bug 1B: Customized profile with CSV that lacks a price column AND no
    manual electricity_price_usd_kwh must raise UserFacingError.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    csv_no_price = "hours,Power input (kW)\n"
    for i in range(24):
        csv_no_price += f"{i + 0.5},{1000 if 6 <= i <= 18 else 0}\n"

    inputs = {"used_power_profile": "Customized"}
    with pytest.raises(UserFacingError, match="(?i)price"):
        stage1_module.run(inputs, csv_bytes=csv_no_price.encode())


def test_bug_1b_stage1_accepts_csv_with_price_column_no_manual() -> None:
    """Bug 1B: Customized profile with price column in CSV must NOT require
    manual input. The CSV's price is the source of truth.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    csv_with_price = "hours,Power input (kW),Price of electricity ($USD/kWh)\n"
    for i in range(24):
        csv_with_price += f"{i + 0.5},{1000 if 6 <= i <= 18 else 0},0.05\n"

    inputs = {"used_power_profile": "Customized"}
    result = stage1_module.run(inputs, csv_bytes=csv_with_price.encode())

    # Should produce 24 tuples, with hour-12 having price=0.05
    assert len(result["operation_data"]) == 24
    hour12_tuple = result["operation_data"][12]
    # tuple = (Operation time, Time of the day, month, Power, Price)
    assert hour12_tuple[4] == pytest.approx(0.05), (
        f"BUG 1B: CSV price column was not used. tuple[4]={hour12_tuple[4]}, expected 0.05."
    )


def test_bug_1b_stage1_accepts_manual_price_when_csv_lacks_column() -> None:
    """Bug 1B: Customized profile WITHOUT price column must accept manual
    electricity_price_usd_kwh as the fallback.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    csv_no_price = "hours,Power input (kW)\n"
    for i in range(24):
        csv_no_price += f"{i + 0.5},{1000 if 6 <= i <= 18 else 0}\n"

    inputs = {
        "used_power_profile": "Customized",
        "electricity_price_usd_kwh": 0.07,
    }
    result = stage1_module.run(inputs, csv_bytes=csv_no_price.encode())

    hour12_tuple = result["operation_data"][12]
    assert hour12_tuple[4] == pytest.approx(0.07), (
        f"BUG 1B: manual price was not used as fallback. tuple[4]={hour12_tuple[4]}, expected 0.07."
    )


def test_bug_1b_executor_rejects_empty_price_string_for_generated() -> None:
    """Bug 1B (input_builder/executor): empty string for electricity_price_usd_kwh
    in a Generated profile must be rejected at validation time, not silently
    stripped by cast_step_inputs.

    The form sends '' when the input is left blank. cast_step_inputs strips it.
    The executor's required-field check uses inputs_by_step BEFORE casting, so
    the key is present (with empty value). The validator must additionally check
    for empty/whitespace-only string values for required fields.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.engine.executor import StepExecutor

    executor = StepExecutor("/app/base_refcode")

    inputs_by_step = {
        1: {
            "used_power_profile": "Generated",
            "power_profile_type": "Constant",
            "plant_design_capacity_kw": "1000",
            "generated_capacity_factor": "0.5",
            "electricity_price_usd_kwh": "",  # empty string from form
        },
    }

    with pytest.raises(UserFacingError, match="(?i)electricity[_ ]price|required"):
        executor._validate_required_fields(target_step=1, inputs_by_step=inputs_by_step)


def test_bug_1b_executor_accepts_valid_price_string_for_generated() -> None:
    """Bug 1B: a valid price string ('0.05') must NOT be rejected.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.engine.executor import StepExecutor

    executor = StepExecutor("/app/base_refcode")

    inputs_by_step = {
        1: {
            "used_power_profile": "Generated",
            "power_profile_type": "Constant",
            "plant_design_capacity_kw": "1000",
            "generated_capacity_factor": "0.5",
            "electricity_price_usd_kwh": "0.05",
        },
    }

    # Should NOT raise
    executor._validate_required_fields(target_step=1, inputs_by_step=inputs_by_step)


def test_bug_1b_stage1_source_no_silent_get_default_zero() -> None:
    """Bug 1B (structural): stage1_power_profile.run must not contain
    `inputs.get("electricity_price_usd_kwh", 0.0)` — that's the silent default.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is length of source string
    """
    source = inspect.getsource(stage1_module.run)
    bad_pattern = 'electricity_price_usd_kwh", 0.0'
    assert bad_pattern not in source, (
        f"BUG 1B: stage1.run still contains silent default {bad_pattern!r}. "
        f"Replace with explicit error or required-input check."
    )


# ---------------------------------------------------------------------------
# BUG 1C: yearly Customized profile must average price by (month, hour),
# matching the existing power averaging — otherwise power and price live
# at different time scales and stage 5 simulates inconsistent data.
# ---------------------------------------------------------------------------

def test_bug_1c_yearly_price_is_monthly_averaged() -> None:
    """Bug 1C: in a yearly Customized profile with a price column, the price
    for each (month, hour-of-day) must be the mean of all matching days.

    Construct a synthetic yearly CSV where:
      - Power is uniform (1000 kW for daylight, 0 otherwise)
      - Price for January is variable: hour 12 alternates 0.10 / 0.20 across days

    Expected after stage 1: every (month=Jan, hour=12) entry in operation_data
    has price = 0.15 (mean of 0.10 and 0.20).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(H) where H = 8760
    """
    import io as _io
    import pandas as pd
    import pytest as _pt

    # Build CSV: 8760 rows, hourly, Jan-1 to Dec-31.
    # Use unique price pattern in January only: hour 12 alternates 0.10 / 0.20
    # across days. January has 31 days → 16 even + 15 odd → mean = 4.6/31.
    expected_jan_h12_mean = (16 * 0.10 + 15 * 0.20) / 31

    rows: list[str] = ["hours,Power input (kW),Price of electricity ($USD/kWh)"]
    for hour_idx in range(8760):
        day_idx = hour_idx // 24
        hod = hour_idx % 24
        power = 1000.0 if 6 <= hod <= 18 else 0.0
        if day_idx < 31 and hod == 12:
            price = 0.10 if (day_idx % 2 == 0) else 0.20
        else:
            price = 0.05
        rows.append(f"{hour_idx + 0.5},{power},{price}")
    csv_bytes = ("\n".join(rows) + "\n").encode()

    inputs = {"used_power_profile": "Customized"}
    result = stage1_module.run(inputs, csv_bytes=csv_bytes)

    op_data = result["operation_data"]
    jan_hour12_prices = [t[4] for t in op_data if t[2] == 0 and t[1] == 12.0]
    assert len(jan_hour12_prices) > 0, "No Jan/hour-12 entries found"

    for p in jan_hour12_prices:
        assert p == _pt.approx(expected_jan_h12_mean, abs=1e-6), (
            f"BUG 1C: Jan/hour-12 price={p}, expected {expected_jan_h12_mean:.6f} "
            f"(weighted mean of 16 days @ 0.10 + 15 days @ 0.20). "
            f"The price column is not being monthly-averaged in the yearly Customized branch."
        )
