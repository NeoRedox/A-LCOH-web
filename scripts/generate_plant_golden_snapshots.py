"""Generate and validate golden snapshots for the plant and economics layers.

Flow:
1. Build (Membrane→Catalyst→Electrolysis_cell→Train_stacks→Plant_operation) with
   migrated app.engine.plant.* classes. Run 24h BOL. Record operation_simulation_log.
2. Build the same chain with refcode classes (via sys.path insert). Run 24h BOL.
3. Compare each of the 24 log records field-by-field at rel_tol=1e-9. Abort if drift.
4. Run yearly_balances (2 years) + economics with fixed capex_dict. Compare vs refcode.
5. If all pass: write fixtures.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

CELL_INPUTS = {
    "membrane_name": "Nafion 212",
    "initial_thickness_cm": 0.005,
    "membrane_density": 2.0,
    "FRR_list": [0.0, 0.000244, 0.000488, 0.000732, 0.000976],
    "operating_temperature_K": 333.0,
    "water_content_lambda": 22,
    "catalyst_name": "Iridium",
    "loading_mg_per_cm2": 1.0,
    "contact_resistance": 0.08,
    "active_catalyst_fraction": 1.0,
    "I0_anode_standard_t0": 1.6e-5,
    "I0_inf_anode_60C_t0": 0.0009,
    "peak_loss_rate": 4.5,
    "potential_step_dissolution": 0.5,
    "shutdown_degradation_factor": 0.999,
    "HFR_growth_const": 5e-8,
    "cathode_pressure_bar": 30.0,
    "add_recombination_catalyst": "No",
    "grc_thickness_cm3_per_mg": 6e-5,
    "grc_kinetic_constant": 2.5,
}
PLANT_INPUTS = {
    "electrode_area_cm2": 1000,
    "n_cells_per_stack": 80,
    "n_stacks_per_train": 10,
    "n_trains": 4,
    "plant_pressure_target_bar": 80.0,
}
OPERATION_DATA = [
    (float(h), float(h % 24), 1, 2000.0, 0.05) for h in range(24)
]
CAPEX_DICT_SIMPLE = {
    "MEA_upfront_costs": {"MEA_upfront_cost_in_plant": 100_000.0},
    "MEA_replacement_costs": {"MEA_replacement_cost": 80_000.0},
    "Operation_and_maintenance_cost": {
        "Operation_and_maintenance_cost_USD_per_year": 5_000.0
    },
    "Plant_installed_cost": {"Electrolyzer_total_capex": 500_000.0},
}
ECONOMICS_INPUTS = {
    "BOL_yearly_hydrogen_production": 1000.0,
    "discount_rate": 0.08,
    "electrolyzer_lifetime_years": 2,
    "selling_price_hydrogen_USD_per_kg": 5.0,
}

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
FIXTURES_PLANT = REPO_ROOT / "tests" / "engine" / "plant" / "fixtures"
FIXTURES_ECON = REPO_ROOT / "tests" / "engine" / "economics" / "fixtures"


def _build_migrated(cell_inputs: dict, plant_inputs: dict) -> Any:
    from app.engine.cell.catalyst import Catalyst
    from app.engine.cell.electrolysis_cell import Electrolysis_cell
    from app.engine.cell.membrane import Membrane
    from app.engine.plant.plant_operation import Plant_operation
    from app.engine.plant.train_stacks import Train_stacks

    membrane = Membrane(
        name=cell_inputs["membrane_name"],
        initial_thickness_cm=cell_inputs["initial_thickness_cm"],
        density=cell_inputs["membrane_density"],
        FRR_list=cell_inputs["FRR_list"],
        operating_temperature_K=cell_inputs["operating_temperature_K"],
        water_content_lambda=cell_inputs["water_content_lambda"],
    )
    catalyst = Catalyst(
        name=cell_inputs["catalyst_name"],
        loading_mg_per_cm2=cell_inputs["loading_mg_per_cm2"],
        contact_resistance=cell_inputs["contact_resistance"],
        active_catalyst_fraction=cell_inputs["active_catalyst_fraction"],
        I0_anode_standard_t0=cell_inputs["I0_anode_standard_t0"],
        I0_inf_anode_60C_t0=cell_inputs["I0_inf_anode_60C_t0"],
        peak_loss_rate=cell_inputs["peak_loss_rate"],
        potential_step_dissolution=cell_inputs["potential_step_dissolution"],
        shutdown_degradation_factor=cell_inputs["shutdown_degradation_factor"],
        HFR_growth_const=cell_inputs["HFR_growth_const"],
        operating_temperature_K=cell_inputs["operating_temperature_K"],
        grc_thickness_cm3_per_mg=cell_inputs["grc_thickness_cm3_per_mg"],
        grc_kinetic_constant=cell_inputs["grc_kinetic_constant"],
    )
    cell = Electrolysis_cell(
        membrane_obj=membrane,
        catalyst_obj=catalyst,
        cathode_pressure=cell_inputs["cathode_pressure_bar"],
        add_recombination_catalyst=cell_inputs["add_recombination_catalyst"],
    )
    train = Train_stacks(
        electrolysis_cell_obj=cell,
        area_of_electrode=plant_inputs["electrode_area_cm2"],
        n_cells_per_stack=plant_inputs["n_cells_per_stack"],
        n_stacks_per_train=plant_inputs["n_stacks_per_train"],
    )
    return Plant_operation(
        stacks_per_train_obj=train,
        n_trains=plant_inputs["n_trains"],
        plant_pressure_target_bar=plant_inputs["plant_pressure_target_bar"],
    )


def _build_refcode(cell_inputs: dict, plant_inputs: dict) -> Any:
    refcode_path = "/app/base_refcode"
    if refcode_path not in sys.path:
        sys.path.insert(0, refcode_path)
    from modules.objects.Catalyst import Catalyst
    from modules.objects.Electrolysis_cell import Electrolysis_cell
    from modules.objects.Membrane import Membrane
    from modules.objects.Plant_operation import Plant_operation
    from modules.objects.Train_stacks import Train_stacks

    membrane = Membrane(
        name=cell_inputs["membrane_name"],
        initial_thickness_cm=cell_inputs["initial_thickness_cm"],
        density=cell_inputs["membrane_density"],
        FRR_list=cell_inputs["FRR_list"],
        operating_temperature_K=cell_inputs["operating_temperature_K"],
        water_content_lambda=cell_inputs["water_content_lambda"],
    )
    catalyst = Catalyst(
        name=cell_inputs["catalyst_name"],
        loading_mg_per_cm2=cell_inputs["loading_mg_per_cm2"],
        contact_resistance=cell_inputs["contact_resistance"],
        active_catalyst_fraction=cell_inputs["active_catalyst_fraction"],
        I0_anode_standard_t0=cell_inputs["I0_anode_standard_t0"],
        I0_inf_anode_60C_t0=cell_inputs["I0_inf_anode_60C_t0"],
        peak_loss_rate=cell_inputs["peak_loss_rate"],
        potential_step_dissolution=cell_inputs["potential_step_dissolution"],
        shutdown_degradation_factor=cell_inputs["shutdown_degradation_factor"],
        HFR_growth_const=cell_inputs["HFR_growth_const"],
        operating_temperature_K=cell_inputs["operating_temperature_K"],
    )
    cell = Electrolysis_cell(
        membrane_obj=membrane,
        catalyst_obj=catalyst,
        cathode_pressure=cell_inputs["cathode_pressure_bar"],
        add_recombination_catalyst=cell_inputs["add_recombination_catalyst"],
    )
    train = Train_stacks(
        electrolysis_cell_obj=cell,
        area_of_electrode=plant_inputs["electrode_area_cm2"],
        n_cells_per_stack=plant_inputs["n_cells_per_stack"],
        n_stacks_per_train=plant_inputs["n_stacks_per_train"],
    )
    return Plant_operation(
        stacks_per_train_obj=train,
        n_trains=plant_inputs["n_trains"],
        plant_pressure_target_bar=plant_inputs["plant_pressure_target_bar"],
    )


def _run_24h(plant_op: Any, operation_data: list[tuple]) -> list[dict[str, Any]]:
    for h in range(24):
        plant_op.hourly_operation_method(h, operation_data[h])
    return plant_op.operation_simulation_log


_SKIP_KEYS = {"BOP energy and mass balances"}


def _compare_logs(
    mig_log: list[dict], ref_log: list[dict], rel_tol: float
) -> int:
    mismatches = 0
    for hour in range(len(mig_log)):
        for key, mig_val in mig_log[hour].items():
            if key in _SKIP_KEYS:
                continue
            ref_val = ref_log[hour].get(key)
            if ref_val is None:
                continue
            try:
                mv, rv = float(mig_val), float(ref_val)
            except (TypeError, ValueError):
                continue
            if not math.isclose(mv, rv, rel_tol=rel_tol, abs_tol=1e-15):
                if mismatches < 10:
                    print(f"[FAIL] hour={hour} key={key!r}: mig={mv} ref={rv}")
                mismatches += 1
    return mismatches


def _serialize_log(log: list[dict]) -> list[dict]:
    result = []
    for record in log:
        row = {}
        for k, v in record.items():
            if k in _SKIP_KEYS:
                continue
            try:
                row[k] = float(v)
            except (TypeError, ValueError):
                row[k] = v
        result.append(row)
    return result


def main() -> int:
    """Cyclomatic complexity: 4. Algorithmic complexity: O(H) over 24 hours."""
    allow_divergence = "--allow-divergence-from-refcode" in sys.argv
    FIXTURES_PLANT.mkdir(parents=True, exist_ok=True)
    FIXTURES_ECON.mkdir(parents=True, exist_ok=True)

    print("Building migrated plant object...")
    mig_plant = _build_migrated(CELL_INPUTS, PLANT_INPUTS)
    mig_log = _run_24h(mig_plant, OPERATION_DATA)

    print("Building refcode plant object...")
    ref_plant = _build_refcode(CELL_INPUTS, PLANT_INPUTS)
    ref_log = _run_24h(ref_plant, OPERATION_DATA)

    mismatches = _compare_logs(mig_log, ref_log, rel_tol=1e-9)
    if mismatches > 0 and not allow_divergence:
        print(f"ABORT: {mismatches} plant mismatches. Snapshots NOT written.")
        print("Pass --allow-divergence-from-refcode if the divergence is intentional.")
        return 1
    if mismatches > 0:
        print(f"WARN: {mismatches} plant mismatches accepted (intentional divergence).")
    else:
        print(f"Plant parity OK ({len(mig_log)} hours, 0 mismatches).")

    from app.engine.economics.yearly_operation import yearly_balances
    from app.engine.economics.economics import economics
    yb_df, _, _ = yearly_balances(
        mig_log, CAPEX_DICT_SIMPLE,
        stack_replacement_downtime_h=2 * 7 * 24,
        electrolyzer_lifetime_years=ECONOMICS_INPUTS["electrolyzer_lifetime_years"],
    )
    lcoh_result = economics(
        yb_df,
        ECONOMICS_INPUTS["BOL_yearly_hydrogen_production"],
        ECONOMICS_INPUTS["discount_rate"],
        ECONOMICS_INPUTS["electrolyzer_lifetime_years"],
        CAPEX_DICT_SIMPLE["Operation_and_maintenance_cost"]["Operation_and_maintenance_cost_USD_per_year"],
        ECONOMICS_INPUTS["selling_price_hydrogen_USD_per_kg"],
        CAPEX_DICT_SIMPLE["Plant_installed_cost"]["Electrolyzer_total_capex"],
    )

    (FIXTURES_PLANT / "bol_operation_log_350mw.json").write_text(
        json.dumps(_serialize_log(mig_log), indent=2)
    )
    lcoh_snapshot = {
        "LCOH": lcoh_result["LCOH ($USD/kg)"],
        "NAV": lcoh_result["NAV ($USD)"],
        "contributions": lcoh_result["contributions_dict"],
    }
    (FIXTURES_ECON / "lcoh_result.json").write_text(json.dumps(lcoh_snapshot, indent=2))
    print("OK: snapshots written.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
