"""Contract test for scenario_compilation.csv export shape.

The CSV is a single-row consolidated KPI table built from per-step
output_summary rows. Snapshots the column set so future changes to
the extractor that silently drop columns fail this test.

Cyclomatic complexity: each test = 1
Algorithmic complexity: O(N) where N = number of columns
"""
from __future__ import annotations

import io

import pandas as pd
import pytest

from app.services.scenario_compilation_service import build_compilation_row


_EXPECTED_COLUMNS: set[str] = {
    # Identity
    "scenario_id", "scenario_name", "session_id",
    # Cell design
    "catalyst_name", "membrane_name", "membrane_thickness_um",
    "catalyst_loading_mg_per_cm2", "operating_temperature_C",
    "cathode_pressure_bar", "plant_pressure_target_bar",
    "add_recombination_catalyst",
    # Plant geometry
    "electrode_area_cm2", "n_cells_per_stack", "n_stacks_per_train",
    "n_trains", "n_total_stacks", "catalyst_total_g",
    # Power profile
    "max_power_kw", "capacity_factor", "representative_length_h",
    # BOL operating point
    "BOL_yearly_hydrogen_production_kg",
    # Stack lifetime & degradation
    "eol_hours", "eol_lifetime_years", "eol_efficiency_kwh_per_kg",
    "eol_final_hfr", "eol_membrane_thickness_um", "eol_remaining_loading",
    "voltage_drift_uvh", "first_year_h2_production_kg",
    "h2_production_yearly_drop_kg", "first_year_water_consumption_ton",
    "n_shutdowns",
    # CAPEX breakdown
    "BOP_cost_USD", "electrolyzer_total_capex_USD",
    "installed_capex_per_kW_USD", "MEA_upfront_per_cm2_USD",
    "MEA_upfront_in_plant_USD", "MEA_replacement_per_cm2_USD",
    "MEA_replacement_total_USD", "om_per_kW_USD_per_year",
    "om_total_USD_per_year",
    # LCOH
    "electricity_LCOH_contribution", "capex_LCOH_contribution",
    "replacement_LCOH_contribution", "om_LCOH_contribution",
    "lcoh_usd_per_kg", "nav_musd",
    "selling_price_hydrogen_USD_per_kg",
    # Project parameters
    "electrolyzer_lifetime_years", "discount_rate",
    "efficiency_degradation_percentage_of_EOL",
    "stack_replacement_downtime_h",
}


class _FakeScenario:
    """Minimal scenario stub for unit testing without the DB fixture."""

    def __init__(self, sid: str = "11111111-1111-1111-1111-111111111111"):
        self.id = sid
        self.name = "Test Scenario"
        self.session_id = None


class _FakeDB:
    """Async session stub that returns empty step rows.

    The compilation service tolerates missing summaries — every key falls
    back to None — so this verifies the column set is stable even with
    no data.
    """

    async def execute(self, _stmt):
        class _Result:
            def scalars(self):
                class _Scalars:
                    def all(self):
                        return []
                return _Scalars()
        return _Result()


@pytest.mark.asyncio
async def test_compilation_row_has_full_column_set():
    """Even with no step data, the row exposes every refcode-equivalent column."""
    db = _FakeDB()
    row = await build_compilation_row(db, _FakeScenario())
    actual = set(row.keys())
    missing = _EXPECTED_COLUMNS - actual
    extra = actual - _EXPECTED_COLUMNS
    assert not missing, f"Missing columns: {sorted(missing)}"
    assert not extra, f"Unexpected extra columns: {sorted(extra)}"


@pytest.mark.asyncio
async def test_compilation_row_serializable_to_csv():
    """The compilation row must be a flat dict that pandas can serialize."""
    db = _FakeDB()
    row = await build_compilation_row(db, _FakeScenario())
    df = pd.DataFrame([row])
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    out = buf.getvalue()
    assert "scenario_id" in out
    assert "lcoh_usd_per_kg" in out
    # One header row + one data row
    assert out.count("\n") == 2
