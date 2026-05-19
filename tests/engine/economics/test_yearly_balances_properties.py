"""EFTDD property + contract coverage for `yearly_balances`.

Constructs synthetic `operation_simulation_log` and `capex_dict_result`
inputs so the lifetime arithmetic runs without engine spin-up. Pins the
invariants `economics()` relies on (column names, row count, water
formula, replacement-cycle ordering).

# Cyclomatic complexity: each test = 1
# Algorithmic complexity: O(Y * H) where Y is lifetime years, H is stack_EOL_time
"""
from __future__ import annotations

from typing import Any

import pandas as pd
import pytest

from app.engine.economics.yearly_operation import yearly_balances


def _synthetic_log(stack_eol_hours: int, h2_per_hour: float = 1.0) -> list[dict[str, Any]]:
    """Build a `record_log` with `stack_eol_hours + 1` rows of constant
    per-hour operation (uniform power → uniform H2). Mirrors the shape
    `Plant_operation.hourly_operation_method` emits.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N) where N = stack_eol_hours
    """
    return [
        {
            "Operation time (h)": float(h),
            "Time of the day (h)": float(h % 24),
            "Plant H2 generation (kg H2)": h2_per_hour,
            "Plant energy consumption (kWh)": 50.0,
            "Plant electricity cost ($USD)": 2.5,
        }
        for h in range(stack_eol_hours + 1)
    ]


_CAPEX_FIXTURE: dict[str, Any] = {
    "MEA_upfront_costs": {"MEA_upfront_cost_in_plant": 100_000.0},
    "MEA_replacement_costs": {"MEA_replacement_cost": 80_000.0},
}


# ---------------------------------------------------------------------------
# Contract
# ---------------------------------------------------------------------------

def test_yearly_balances_returns_dataframe_and_two_floats() -> None:
    """Return tuple shape: (DataFrame, first_year_H2_kg, first_year_water_kg).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    df, h2, water = yearly_balances(
        record_log=_synthetic_log(stack_eol_hours=8000),
        capex_dict_result=_CAPEX_FIXTURE,
        stack_replacement_downtime_h=48,
        electrolyzer_lifetime_years=5,
    )
    assert isinstance(df, pd.DataFrame)
    assert isinstance(h2, float)
    assert isinstance(water, float)


_EXPECTED_COLUMNS: frozenset[str] = frozenset({
    "Project time (years)",
    "Electricity consumption (kWh)",
    "Electricity cost ($USD)",
    "Stack replacement cost ($USD)",
    "Amount of hydrogen produced (kg)",
})


def test_yearly_balances_dataframe_columns_are_locked() -> None:
    """Column names match what `economics()` reads — any rename here
    breaks the LCOH computation silently because pandas raises KeyError
    rather than a useful message.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    df, _, _ = yearly_balances(
        record_log=_synthetic_log(8000),
        capex_dict_result=_CAPEX_FIXTURE,
        electrolyzer_lifetime_years=3,
    )
    missing = _EXPECTED_COLUMNS - set(df.columns)
    assert not missing, f"Missing columns: {missing}"


def test_yearly_balances_row_count_equals_lifetime_years() -> None:
    """One row per project year (no Total row — that's added in
    `economics()`).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    df, _, _ = yearly_balances(
        record_log=_synthetic_log(8000),
        capex_dict_result=_CAPEX_FIXTURE,
        electrolyzer_lifetime_years=7,
    )
    assert len(df) == 7


# ---------------------------------------------------------------------------
# Algebraic invariants
# ---------------------------------------------------------------------------

def test_yearly_balances_first_year_reposition_includes_mea_upfront() -> None:
    """Year 1 always charges `MEA_upfront_cost_in_plant` at hour 0 (the
    initial investment in stacks). Lower bound: the upfront cost itself.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    df, _, _ = yearly_balances(
        record_log=_synthetic_log(stack_eol_hours=200_000),  # never replaced
        capex_dict_result=_CAPEX_FIXTURE,
        electrolyzer_lifetime_years=3,
    )
    first_year_reposition = float(df["Stack replacement cost ($USD)"].iloc[0])
    assert first_year_reposition >= _CAPEX_FIXTURE["MEA_upfront_costs"]["MEA_upfront_cost_in_plant"]


def test_yearly_balances_water_equals_h2_times_nine() -> None:
    """Stoichiometry: 1 mol H₂ requires 1 mol H₂O. MW(H₂O)=18, MW(H₂)=2,
    so `water_kg = H2_kg × 9`. Locked at 1e-9 — pure arithmetic.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    _, first_year_h2, first_year_water = yearly_balances(
        record_log=_synthetic_log(stack_eol_hours=4000),
        capex_dict_result=_CAPEX_FIXTURE,
        electrolyzer_lifetime_years=2,
    )
    assert first_year_water == pytest.approx(first_year_h2 * 9, rel=1e-9)


def test_yearly_balances_long_stack_life_only_year1_has_replacement() -> None:
    """When `stack_EOL_time` exceeds project lifetime, the only
    replacement event is the upfront purchase at h=0. Years 2+ have
    `Stack replacement cost ($USD) == 0`.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(Y)
    """
    very_long_life_hours = 25 * 8760 + 1
    df, _, _ = yearly_balances(
        record_log=_synthetic_log(stack_eol_hours=very_long_life_hours),
        capex_dict_result=_CAPEX_FIXTURE,
        stack_replacement_downtime_h=48,
        electrolyzer_lifetime_years=10,
    )
    for year_idx in range(1, len(df)):
        cost = float(df["Stack replacement cost ($USD)"].iloc[year_idx])
        assert cost == 0.0, (
            f"Year {year_idx + 1} has unexpected replacement cost {cost} "
            "even though stack_EOL exceeds project lifetime."
        )


def test_yearly_balances_short_stack_life_triggers_multiple_replacements() -> None:
    """If `stack_EOL_time` is half a year, year 1 has at least one
    replacement on top of the upfront. Verifies the replacement schedule
    actually fires within the year.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(Y)
    """
    half_year_hours = 8760 // 2
    df, _, _ = yearly_balances(
        record_log=_synthetic_log(stack_eol_hours=half_year_hours),
        capex_dict_result=_CAPEX_FIXTURE,
        stack_replacement_downtime_h=48,
        electrolyzer_lifetime_years=2,
    )
    upfront = _CAPEX_FIXTURE["MEA_upfront_costs"]["MEA_upfront_cost_in_plant"]
    first_year_total = float(df["Stack replacement cost ($USD)"].iloc[0])
    assert first_year_total > upfront, (
        f"Expected year 1 to include both upfront ({upfront}) and at least one "
        f"replacement, but got total={first_year_total}."
    )


def test_yearly_balances_h2_production_strictly_positive_each_year() -> None:
    """For a record_log with positive H2/hour, every project year must
    produce > 0 kg of H2 (downtime never consumes a full year for
    stack_EOL ≥ 1 year and downtime ≤ a few weeks).

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(Y)
    """
    df, _, _ = yearly_balances(
        record_log=_synthetic_log(stack_eol_hours=8000),
        capex_dict_result=_CAPEX_FIXTURE,
        electrolyzer_lifetime_years=5,
    )
    for i in range(len(df)):
        h2 = float(df["Amount of hydrogen produced (kg)"].iloc[i])
        assert h2 > 0, f"Year {i + 1} produced zero H2."


def test_yearly_balances_first_year_h2_matches_dataframe() -> None:
    """`first_year_H2_production` (tuple element 2) must equal
    `LCOH_df['Amount of hydrogen produced (kg)'].iloc[0]`. Locks the
    consistency between the two return surfaces.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    df, first_year_h2, _ = yearly_balances(
        record_log=_synthetic_log(stack_eol_hours=8000),
        capex_dict_result=_CAPEX_FIXTURE,
        electrolyzer_lifetime_years=3,
    )
    assert first_year_h2 == pytest.approx(
        float(df["Amount of hydrogen produced (kg)"].iloc[0]), rel=1e-9,
    )
