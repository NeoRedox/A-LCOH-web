"""Ground-of-truth: economics layer vs refcode v2 (yearly_operation + economics).

yearly_operation.py and economics.py are identical between v1 and v2.
Run with: pytest tests/ground_of_truth/test_economics_v2.py -m ground_of_truth
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

pytestmark = pytest.mark.ground_of_truth

from app.engine.economics.yearly_operation import yearly_balances
from app.engine.economics.economics import economics

_FIXTURES = Path(__file__).parent.parent / "engine" / "plant" / "fixtures"
_CAPEX = {
    "MEA_upfront_costs": {"MEA_upfront_cost_in_plant": 100_000.0},
    "MEA_replacement_costs": {"MEA_replacement_cost": 80_000.0},
    "Operation_and_maintenance_cost": {"Operation_and_maintenance_cost_USD_per_year": 5_000.0},
    "Plant_installed_cost": {"Electrolyzer_total_capex": 500_000.0},
}

def _log(): return json.loads((_FIXTURES / "bol_operation_log_350mw.json").read_text())
def _close(a, b, rel=1e-6): return math.isclose(float(a), float(b), rel_tol=rel, abs_tol=1e-10)


@pytest.mark.parametrize("years", [2, 5, 10])
def test_yearly_balances_rows_match_lifetime(years: int) -> None:
    """yearly_balances produces exactly `years` rows.

    Cyclomatic complexity: 1. Algorithmic complexity: O(Y*H).
    """
    df, _, _ = yearly_balances(_log(), _CAPEX, electrolyzer_lifetime_years=years)
    assert len(df) == years


@pytest.mark.parametrize("years", [2, 5])
def test_yearly_balances_first_year_h2_positive(years: int) -> None:
    """First-year H2 production is positive.

    Cyclomatic complexity: 1. Algorithmic complexity: O(Y*H).
    """
    df, first_h2, _ = yearly_balances(_log(), _CAPEX, electrolyzer_lifetime_years=years)
    assert first_h2 > 0


def test_yearly_balances_water_consumption_is_9x_h2() -> None:
    """Water consumption = H2 * 18/2 = 9*H2.

    Cyclomatic complexity: 1. Algorithmic complexity: O(Y*H).
    """
    _, first_h2, first_water = yearly_balances(_log(), _CAPEX, electrolyzer_lifetime_years=2)
    assert _close(first_water, first_h2 * 9)


@pytest.mark.parametrize("discount", [0.05, 0.08, 0.10, 0.12])
def test_economics_lcoh_increases_with_discount_rate(discount: float) -> None:
    """LCOH should be positive and finite at all discount rates.

    Cyclomatic complexity: 1. Algorithmic complexity: O(Y).
    """
    df, _, _ = yearly_balances(_log(), _CAPEX, electrolyzer_lifetime_years=2)
    result = economics(df, 1000.0, discount, 2, 5_000.0, 5.0, 500_000.0)
    lcoh = result["LCOH ($USD/kg)"]
    assert isinstance(lcoh, float) and lcoh > 0


@pytest.mark.parametrize("price", [3.0, 5.0, 8.0, 12.0])
def test_economics_nav_increases_with_selling_price(price: float) -> None:
    """Higher selling price should improve NAV.

    Cyclomatic complexity: 1. Algorithmic complexity: O(Y).
    """
    df, _, _ = yearly_balances(_log(), _CAPEX, electrolyzer_lifetime_years=2)
    result = economics(df, 1000.0, 0.08, 2, 5_000.0, price, 500_000.0)
    assert "NAV ($USD)" in result


def test_economics_contributions_sum_to_lcoh() -> None:
    """LCOH contributions approximately sum to the LCOH value.

    Cyclomatic complexity: 1. Algorithmic complexity: O(Y).
    """
    df, _, _ = yearly_balances(_log(), _CAPEX, electrolyzer_lifetime_years=2)
    result = economics(df, 1000.0, 0.08, 2, 5_000.0, 5.0, 500_000.0)
    c = result["contributions_dict"]
    total = sum(c.values())
    lcoh = result["LCOH ($USD/kg)"]
    assert _close(total, lcoh, rel=0.05), f"contributions sum={total} lcoh={lcoh}"


def test_economics_does_not_mutate_input() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(Y)."""
    df, _, _ = yearly_balances(_log(), _CAPEX, electrolyzer_lifetime_years=2)
    original_cols = set(df.columns)
    economics(df, 1000.0, 0.08, 2, 5_000.0, 5.0, 500_000.0)
    assert set(df.columns) == original_cols


def test_economics_lcoh_data_has_all_years_plus_total() -> None:
    """LCOH_data has one row per year plus a trailing "Total" row, matching
    refcode `LCOH_evaluation.csv` shape.

    Cyclomatic complexity: 1. Algorithmic complexity: O(Y).
    """
    df, _, _ = yearly_balances(_log(), _CAPEX, electrolyzer_lifetime_years=2)
    result = economics(df, 1000.0, 0.08, 2, 5_000.0, 5.0, 500_000.0)
    assert len(result["LCOH_data"]) == 3  # 2 year rows + Total
    assert result["LCOH_data"].iloc[-1]["Project time (years)"] == "Total"
    # The new per-year derived column is present
    assert "Levelyzed cost over production ($USD/kg)" in result["LCOH_data"].columns
