"""Golden tests for the economics layer.

Locks yearly_balances + economics outputs to the snapshot in fixtures/.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from app.engine.economics.economics import economics
from app.engine.economics.yearly_operation import yearly_balances

FIXTURES = Path(__file__).parent / "fixtures"
CAPEX_DICT = {
    "MEA_upfront_costs": {"MEA_upfront_cost_in_plant": 100_000.0},
    "MEA_replacement_costs": {"MEA_replacement_cost": 80_000.0},
    "Operation_and_maintenance_cost": {
        "Operation_and_maintenance_cost_USD_per_year": 5_000.0
    },
    "Plant_installed_cost": {"Electrolyzer_total_capex": 500_000.0},
}


def _load_bol_log() -> list[dict[str, Any]]:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    return json.loads(
        (Path(__file__).parent.parent / "plant" / "fixtures" / "bol_operation_log_350mw.json").read_text()
    )


def test_lcoh_result_matches_golden() -> None:
    """LCOH and NAV match the locked fixture.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(Y * H) where Y=2 years, H=stack EOL hours
    """
    log = _load_bol_log()
    golden = json.loads((FIXTURES / "lcoh_result.json").read_text())

    yb_df, _, _ = yearly_balances(log, CAPEX_DICT, stack_replacement_downtime_h=336, electrolyzer_lifetime_years=2)
    result = economics(
        yb_df, 1000.0, 0.08, 2, 5_000.0, 5.0, 500_000.0
    )

    assert math.isclose(result["LCOH ($USD/kg)"], golden["LCOH"], rel_tol=1e-6), (
        f"LCOH: {result['LCOH ($USD/kg)']} vs golden {golden['LCOH']}"
    )
    assert math.isclose(result["NAV ($USD)"], golden["NAV"], rel_tol=1e-6)


def test_economics_does_not_mutate_input_dataframe() -> None:
    """economics() must not mutate its input DataFrame.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(Y)
    """
    log = _load_bol_log()
    yb_df, _, _ = yearly_balances(log, CAPEX_DICT, stack_replacement_downtime_h=336, electrolyzer_lifetime_years=2)
    original_cols = set(yb_df.columns)
    economics(yb_df, 1000.0, 0.08, 2, 5_000.0, 5.0, 500_000.0)
    assert set(yb_df.columns) == original_cols, "economics() mutated the input DataFrame columns"
