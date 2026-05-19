"""EFTDD contract + property coverage for `economics()`.

Locks invariants of the LCOH computation that golden tests don't catch:
return-shape contract, sign of LCOH, additive decomposition into
contributions, behaviour at degenerate inputs.

# Cyclomatic complexity: each test = 1
# Algorithmic complexity: O(Y) where Y is lifetime_years
"""
from __future__ import annotations

import pandas as pd
import pytest

from app.engine.economics.economics import economics


def _yearly_balances_fixture(lifetime_years: int = 5) -> pd.DataFrame:
    """Build a minimal yearly_balances_df with simple, non-zero inputs.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(Y) where Y is lifetime_years
    """
    return pd.DataFrame({
        "Project time (years)": list(range(lifetime_years)),
        "Electricity consumption (kWh)": [1_000_000.0] * lifetime_years,
        "Electricity cost ($USD)": [50_000.0] * lifetime_years,
        "Stack replacement cost ($USD)": [0.0] * lifetime_years,
        "Amount of hydrogen produced (kg)": [20_000.0] * lifetime_years,
    })


_EXPECTED_KEYS: frozenset[str] = frozenset({
    "LCOH ($USD/kg)",
    "NAV ($USD)",
    "LCOH_data",
    "contributions_dict",
})


def test_economics_returns_expected_keys() -> None:
    """Contract: top-level dict keys are stable. Anything renaming these
    fan-out into the executor, PDF service, and chart layer.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    result = economics(
        yearly_balances_df=_yearly_balances_fixture(),
        BOL_yearly_hydrogen_production=20_000.0,
        discount_rate=0.08,
        electrolyzer_lifetime_years=5,
        operation_and_maintenance_cost_USD_per_year=5_000.0,
        selling_price_hydrogen_USD_per_kg=10.0,
        total_project_capex=500_000.0,
    )
    assert set(result.keys()) == _EXPECTED_KEYS, (
        f"economics() return keys drifted; got {set(result.keys())}."
    )
    assert isinstance(result["LCOH_data"], pd.DataFrame)
    assert isinstance(result["contributions_dict"], dict)


def test_economics_contributions_dict_has_four_components() -> None:
    """Contract: `contributions_dict` always has exactly the four buckets
    (electricity / capex / stack-replacement / O&M). The PDF report and
    the LCOH pie chart depend on this.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    result = economics(
        _yearly_balances_fixture(), 20_000.0, 0.08, 5, 5_000.0, 10.0, 500_000.0,
    )
    expected: frozenset[str] = frozenset({
        "electricity_LCOH_contribution",
        "CAPEX_LCOH_contribution",
        "stackreposition_LCOH_contribution",
        "OandM_LCOH_contribution",
    })
    assert set(result["contributions_dict"].keys()) == expected


def test_economics_lcoh_positive_with_positive_inputs() -> None:
    """LCOH must be positive when all yearly costs are positive — guards
    against sign flips in the levelization arithmetic.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(Y)
    """
    result = economics(
        _yearly_balances_fixture(), 20_000.0, 0.08, 5, 5_000.0, 10.0, 500_000.0,
    )
    assert result["LCOH ($USD/kg)"] > 0


def test_economics_lcoh_data_includes_total_row() -> None:
    """The LCOH_data DataFrame must end with a Total row where
    `Project time (years)` literally equals the string 'Total'. The
    `_extract_step5` filter relies on this sentinel to drop the row.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    result = economics(
        _yearly_balances_fixture(lifetime_years=3),
        20_000.0, 0.08, 3, 5_000.0, 10.0, 500_000.0,
    )
    df = result["LCOH_data"]
    assert len(df) == 4, "Expected 3 year rows + 1 Total row"
    assert df.iloc[-1]["Project time (years)"] == "Total"


def test_economics_zero_discount_rate_keeps_levelized_equal_nominal() -> None:
    """With discount_rate=0, the levelization factor `(1+r)**y = 1` for
    every year, so `Levelyzed electricity cost ($USD) == Electricity cost
    ($USD)` per row. Locks the math at the degenerate boundary.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(Y)
    """
    yb = _yearly_balances_fixture(lifetime_years=4)
    result = economics(
        yb, 20_000.0, 0.0, 4, 5_000.0, 10.0, 500_000.0,
    )
    df = result["LCOH_data"]
    year_rows = df.iloc[:-1]  # drop Total row
    for i in range(len(year_rows)):
        lev = float(year_rows.iloc[i]["Levelyzed electricity cost ($USD)"])
        nominal = float(year_rows.iloc[i]["Electricity cost ($USD)"])
        assert lev == pytest.approx(nominal, rel=1e-9), (
            f"Year {i}: lev={lev} should equal nominal={nominal} when r=0."
        )


def test_economics_contributions_sum_to_lcoh_within_rounding() -> None:
    """The four LCOH contributions sum to the total LCOH within rounding
    error (each contribution is rounded to 2 decimals at write-time, so
    summing four can drift by up to 0.04 $USD/kg).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(Y)
    """
    result = economics(
        _yearly_balances_fixture(), 20_000.0, 0.08, 5, 5_000.0, 10.0, 500_000.0,
    )
    lcoh = result["LCOH ($USD/kg)"]
    contributions = result["contributions_dict"]
    summed = sum(contributions.values())
    assert summed == pytest.approx(lcoh, abs=0.05), (
        f"Sum of contributions ({summed}) does not match LCOH ({lcoh})."
    )
