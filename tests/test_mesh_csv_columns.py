"""Contract test for the optimization mesh CSV column set.

Snapshots the columns of `mesh_points.csv` (the per-case rows exported
when a scenario was promoted from an optimization run). Regression
guard against `_prune_case_result_summary` (or its successors) silently
dropping KPI fields again.

Cyclomatic complexity: each test = 1
Algorithmic complexity: O(N) where N = number of columns
"""
from __future__ import annotations

import inspect

from app.services.optimization_report_service import load_mesh_dataframe


_EXPECTED_MESH_COLUMNS: set[str] = {
    "case_id", "status",
    "catalyst_name", "membrane_name", "membrane_thickness_um",
    "catalyst_loading_mg_per_cm2", "operating_temperature_C",
    "cathode_pressure_bar", "plant_pressure_target_bar",
    "add_recombination_catalyst",
    "electrode_area_cm2", "n_cells_per_stack", "n_stacks_per_train",
    "n_trains", "n_total_stacks", "catalyst_total_g",
    "max_power_kw", "capacity_factor",
    "BOL_yearly_hydrogen_production_kg",
    "eol_hours", "eol_lifetime_years", "eol_efficiency_kwh_per_kg",
    "eol_final_hfr", "eol_membrane_thickness_um", "eol_remaining_loading",
    "voltage_drift_uvh", "first_year_h2_production_kg",
    "h2_production_yearly_drop_kg", "first_year_water_consumption_ton",
    "n_shutdowns",
    "BOP_cost_USD", "electrolyzer_total_capex_USD",
    "installed_capex_per_kW_USD", "MEA_upfront_per_cm2_USD",
    "MEA_upfront_in_plant_USD", "MEA_replacement_per_cm2_USD",
    "MEA_replacement_total_USD", "om_per_kW_USD_per_year",
    "om_total_USD_per_year",
    "electricity_LCOH_contribution", "capex_LCOH_contribution",
    "replacement_LCOH_contribution", "om_LCOH_contribution",
    "lcoh_usd_per_kg", "nav_musd",
    "selling_price_hydrogen_USD_per_kg",
    "electrolyzer_lifetime_years", "discount_rate",
}


def test_mesh_dataframe_emits_full_column_set():
    """load_mesh_dataframe source mentions every expected key.

    Static check on the source: no DB fixture required. This is a
    regression guard — if someone deletes a key from the records dict
    in `load_mesh_dataframe`, the corresponding column drops out of the
    mesh CSV and the test fails immediately.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(K) — K is the number of expected columns
    """
    src = inspect.getsource(load_mesh_dataframe)
    missing: set[str] = {col for col in _EXPECTED_MESH_COLUMNS if f'"{col}"' not in src}
    assert not missing, (
        f"Mesh CSV is missing these columns in load_mesh_dataframe: "
        f"{sorted(missing)}. Adding/removing columns is OK but must be "
        f"reflected in this snapshot."
    )
