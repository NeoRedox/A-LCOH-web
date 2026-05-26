"""Stage 4: CAPEX calculation — cost breakdown for plant components.

Reference: base_refcode_doNotModify/modules/stage_4_capex.py

Cyclomatic complexity: run = 4, apply_overrides = 4
Algorithmic complexity: O(R) where R is number of rows in cost CSVs; apply_overrides = O(1)
"""
from __future__ import annotations

import os
from typing import Any

import numpy as np
import pandas as pd

from app.engine.stages._engine_imports import get_engine_data_path


def run(
    engine_base_path: str,
    plant_obj: Any,
    plant_max_capacity_input_kw: float,
) -> dict[str, Any]:
    """Execute stage 4: calculate CAPEX breakdown.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(R) where R is number of rows in cost library CSVs

    Parameters
    ----------
    engine_base_path:
        Path to project root containing ``Model Database Input/``.
    plant_obj:
        Plant_operation object from stage 3.
    plant_max_capacity_input_kw:
        Max power input in kW (from stage 1).

    Returns
    -------
    dict matching reference ``capex_dict_result`` structure.
    """
    data_path = get_engine_data_path()

    catalyst_obj = plant_obj.stacks_per_train_obj.electrolysis_cell_obj.catalyst_obj
    catalyst_name = catalyst_obj.name
    n_trains = plant_obj.n_trains
    n_stacks_per_train = plant_obj.stacks_per_train_obj.n_stacks_per_train
    n_cells_per_stack = plant_obj.stacks_per_train_obj.n_cells_per_stack
    area_of_electrode = plant_obj.stacks_per_train_obj.area_of_electrode
    total_electrode_area = plant_obj.total_electrode_area
    initial_loading = catalyst_obj.initial_loading

    # --- 1) Catalyst costs ---
    catalyst_markup = 1.3
    if catalyst_obj.cost_usd_per_g is not None and catalyst_obj.recycling_fraction is not None:
        # DB-first: price (USD/g) and recycling fraction travel with the catalyst
        # object, so user-created catalysts (no CSV cost library) are priced too.
        # Mirrors refcode "Cost by gram of catalyst ($USD/g)" / "Recycling (-)".
        cost_by_gram = float(catalyst_obj.cost_usd_per_g)
        recycling_fraction = float(catalyst_obj.recycling_fraction)
    else:
        # Legacy fallback: per-name CSV cost library (system catalysts run without
        # DB-provided pricing). Kept for parity with pre-DB behavior.
        catalyst_cost_path = os.path.join(
            data_path, "Model Database Input", "CAPEX library",
            "Catalyst cost library", f"{catalyst_name} Cost Library.csv"
        )
        catcost_df = pd.read_csv(catalyst_cost_path).round(3)
        cost_by_gram = float(
            catcost_df.loc[catcost_df["Cost name"] == "Total", "Cost by gram of catalyst ($USD/g)"].iloc[0]
        )
        recycling_fraction = float(catcost_df["Recycling (-)"].iloc[0])

    cost_by_cm2 = round(cost_by_gram / 1000 * initial_loading, 4)
    catalyst_price_cm2 = round(cost_by_cm2 * catalyst_markup, 3)
    recycling_cost_difference_cm2 = round(catalyst_price_cm2 * recycling_fraction, 3)

    # --- 2) Stack replacement cost ---
    stack_costs_path = os.path.join(
        data_path, "Model Database Input", "CAPEX library",
        "Stack cost library", "Stack Active Materials Costs.csv"
    )
    stackcost_df = pd.read_csv(stack_costs_path)
    stackcost_df.loc[stackcost_df["Element"] == "Anode Catalyst", "Cost by Unit (USD/unit)"] = catalyst_price_cm2
    stackcost_df.loc[stackcost_df["Element"] == "Anode Catalyst", "Cost by Electrode area (USD/cm2)"] = catalyst_price_cm2

    cost_of_diffuser_cm2 = float(
        stackcost_df.loc[stackcost_df["Element"] == "Diffuser", "Cost by Electrode area (USD/cm2)"].iloc[0]
    )

    # Defended Iridium special case
    if catalyst_name in ["Defended Iridium", "Defended iridium", "Defender Iridium"]:
        defender_loading = 0.1
        defender_markup = 1.3
        amplifier_cost_path = os.path.join(
            data_path, "Model Database Input", "CAPEX library",
            "Catalyst cost library", "Amplifier Cost Library.csv"
        )
        searlescatcost_df = pd.read_csv(amplifier_cost_path)
        cost_by_gram_searles = float(
            searlescatcost_df.loc[searlescatcost_df["Cost name"] == "Total", "Cost by gram of catalyst ($USD/g)"].iloc[0]
        )
        cost_by_cm2_searles = round(cost_by_gram_searles / 1000 * defender_loading, 4)
        cost_defender = defender_markup * (cost_of_diffuser_cm2 + cost_by_cm2_searles)
        stackcost_df.loc[stackcost_df["Element"] == "Diffuser", "Cost by Electrode area (USD/cm2)"] = cost_defender

    stackcost_df["Cost per stack (USD)"] = (
        stackcost_df["Cost by Electrode area (USD/cm2)"] * area_of_electrode * n_cells_per_stack
    ).round(0)

    stackcost_df.loc["Total"] = stackcost_df.sum(numeric_only=True)
    stackcost_df.loc["Total", "Element"] = "Total"
    for col in ["Evaluating case value", "Evaluating case unit", "Evaluating Price (USD)",
                "Cost by Unit (USD/unit)", "Manufacture efficiency (-)",
                "Ratio from Unit to electrode area (Unit/cm2)"]:
        if col in stackcost_df.columns:
            stackcost_df.loc["Total", col] = np.nan

    stackcost_df = stackcost_df.round(3)

    # --- 3) Balance of stack ---
    bos_path = os.path.join(
        data_path, "Model Database Input", "CAPEX library",
        "Stack cost library", "Balance of Stack.csv"
    )
    bos_df = pd.read_csv(bos_path)
    # The CSV column "Cost per electrode area on stack (USD/cm2)" yields per-cell cost
    # when multiplied by area_of_electrode. Rows 0,1,2,5,6 (End plates, Current collector,
    # Frame and seals, Stack labor) are per-stack inherently — one per stack regardless of
    # n_cells. Rows 3 (Bipolar plates) and 4 (Gaskets) are per-cell — they scale linearly
    # with n_cells_per_stack. This matches reference modules/stage_4_capex.py:90-93.
    bos_df["Cost per stack (USD)"] = (
        bos_df["Cost per electrode area on stack (USD/cm2)"] * area_of_electrode
    )
    bos_df.loc[bos_df.index[3], "Cost per stack (USD)"] *= n_cells_per_stack
    bos_df.loc[bos_df.index[4], "Cost per stack (USD)"] *= n_cells_per_stack
    bos_df = bos_df.round(2)
    bos_df.loc["Total"] = bos_df.sum(numeric_only=True)
    balance_of_stack_cost_stack = bos_df.loc["Total", "Cost per stack (USD)"]
    cost_of_balance_of_stacks = balance_of_stack_cost_stack * n_stacks_per_train * n_trains

    # --- Calculations ---
    upfront_per_stack = int(stackcost_df.loc["Total", "Cost per stack (USD)"])
    upfront_per_cm2 = float(
        stackcost_df.loc[stackcost_df["Element"] == "Total", "Cost by Electrode area (USD/cm2)"].iloc[0]
    )
    upfront_in_plant = int(upfront_per_stack * n_stacks_per_train * n_trains)

    replacement_per_cm2 = float(round(upfront_per_cm2 - recycling_cost_difference_cm2, 4))
    replacement_per_stack = int(replacement_per_cm2 * area_of_electrode * n_cells_per_stack)
    replacement_in_plant = replacement_per_stack * n_stacks_per_train * n_trains

    complete_stack_cost = int(balance_of_stack_cost_stack + upfront_per_stack)
    power_supply_eff = plant_obj.stacks_per_train_obj.Power_supply_efficiency
    complete_stack_cost_per_kw = int(
        complete_stack_cost / (plant_max_capacity_input_kw * power_supply_eff / n_stacks_per_train / n_trains)
    )

    # --- BOP costs ---
    bop_path = os.path.join(
        data_path, "Model Database Input", "CAPEX library",
        "BOP library", "Balance of Plant details kW.csv"
    )
    # Handle case-insensitive filename
    if not os.path.exists(bop_path):
        bop_path = os.path.join(
            data_path, "Model Database Input", "CAPEX library",
            "BOP library", "Balance of Plant details kW.csv"
        )
    bop_df = pd.read_csv(bop_path)
    bop_df["Total Cost"] = bop_df["Cost per power (USD/kW)"] * plant_max_capacity_input_kw

    bopcost = int(bop_df.loc[bop_df["BOP Division"] == "Total", "Total Cost"].iloc[0])
    system_cost = bopcost + complete_stack_cost * n_stacks_per_train * n_trains
    system_cost_kw = round(system_cost / plant_max_capacity_input_kw, 3)

    # --- Plant installation costs ---
    bop_labor_factor = 0
    bopcost_and_labor = (bopcost + cost_of_balance_of_stacks) * (1 + bop_labor_factor)
    installation_cost = bopcost_and_labor * 0.12
    site_prep_cost = (bopcost_and_labor + installation_cost) * 0.02
    permitting_cost = (bopcost_and_labor + installation_cost) * 0.15
    contingency_cost = (bopcost_and_labor + installation_cost) * 0.15
    engineering_cost = (bopcost_and_labor + installation_cost) * 0.1

    electrolyzer_total_capex = round(
        bopcost_and_labor + installation_cost + site_prep_cost
        + permitting_cost + contingency_cost + engineering_cost, 0
    )

    installed_capex_per_kw = round(electrolyzer_total_capex / plant_max_capacity_input_kw, 1)

    # O&M costs
    om_per_kw = float(30 * (plant_max_capacity_input_kw / 10) ** (-0.05))
    om_cost_per_year = om_per_kw * plant_max_capacity_input_kw

    # Catalyst mass breakdown (initial_loading in mg/cm², convert to g)
    catalyst_per_cm2_g = round(initial_loading / 1000, 4)
    catalyst_per_stack_g = round(catalyst_per_cm2_g * area_of_electrode * n_cells_per_stack, 2)
    catalyst_total_g = round(catalyst_per_cm2_g * total_electrode_area, 2)
    catalyst_per_kW_g = round(catalyst_total_g / plant_max_capacity_input_kw, 4)

    # MEA per-kW costs
    upfront_per_kw = round(upfront_in_plant / plant_max_capacity_input_kw, 2)
    replacement_per_kw = round(replacement_in_plant / plant_max_capacity_input_kw, 2)

    return {
        "MEA_upfront_costs": {
            "MEA_upfront_cost_per_cm2": upfront_per_cm2,
            "MEA_upfront_cost_per_kW": upfront_per_kw,
            "MEA_upfront_cost_per_stack": upfront_per_stack,
            "total_electrode_area": total_electrode_area,
            "MEA_upfront_cost_in_plant": upfront_in_plant,
        },
        "MEA_replacement_costs": {
            "MEA_replacement_cost_per_cm2": replacement_per_cm2,
            "MEA_replacement_cost_per_kW": replacement_per_kw,
            "MEA_replacement_cost_per_stack": replacement_per_stack,
            "total_electrode_area": total_electrode_area,
            "MEA_replacement_cost": replacement_in_plant,
        },
        "catalyst_breakdown": {
            "catalyst_per_cm2_g": catalyst_per_cm2_g,
            "catalyst_per_kW_g": catalyst_per_kW_g,
            "catalyst_per_stack_g": catalyst_per_stack_g,
            "catalyst_total_g": catalyst_total_g,
        },
        "Stack_cost_reference": {
            "complete_stack_cost_per_kW": complete_stack_cost_per_kw,
            "nominal_stack_consumption_kW": plant_max_capacity_input_kw / n_trains / n_stacks_per_train,
            "complete_stack_cost": complete_stack_cost,
        },
        "BOP_cost_reference": {
            "bopcost_USD": float(bopcost),
            "balance_of_stacks_USD": float(cost_of_balance_of_stacks),
            "system_cost_kW": system_cost_kw,
            "Plant_capacity_kW": plant_max_capacity_input_kw,
            "Plant_system_cost": system_cost_kw * plant_max_capacity_input_kw,
        },
        "Plant_installed_cost": {
            "Installed_Electrolyzer_CAPEX_cost_kW": installed_capex_per_kw,
            "Plant_capacity_kW": plant_max_capacity_input_kw,
            "Electrolyzer_total_capex": electrolyzer_total_capex,
        },
        "Operation_and_maintenance_cost": {
            "operation_and_maintenance_per_kW": om_per_kw,
            "Plant_capacity_kW": plant_max_capacity_input_kw,
            "Operation_and_maintenance_cost_USD_per_year": om_cost_per_year,
        },
    }


def apply_overrides(
    s4_result: dict[str, Any],
    overrides: dict[str, Any],
) -> dict[str, Any]:
    """Apply user-provided CAPEX overrides to the raw engine output using ratio-based scaling.

    For MEA costs, all derived rows (per_kW, per_stack, plant_total) are scaled
    proportionally from the override/engine ratio, avoiding the need to know internal
    plant geometry parameters (area_of_electrode, n_cells, etc.).

    For installed CAPEX per kW, the total is recalculated as override × Plant_capacity_kW,
    which is already present in the engine output.

    Returns a new dict; does not mutate s4_result.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(1)
    """
    result: dict[str, Any] = dict(s4_result)

    mea_upfront_override: float | None = overrides.get("mea_upfront_per_cm2")
    if mea_upfront_override is not None:
        orig = s4_result["MEA_upfront_costs"]
        orig_cm2: float = orig["MEA_upfront_cost_per_cm2"]
        scale: float = mea_upfront_override / orig_cm2 if orig_cm2 != 0.0 else 1.0
        result["MEA_upfront_costs"] = {
            "MEA_upfront_cost_per_cm2": mea_upfront_override,
            "MEA_upfront_cost_per_kW": round(orig["MEA_upfront_cost_per_kW"] * scale, 2),
            "MEA_upfront_cost_per_stack": int(orig["MEA_upfront_cost_per_stack"] * scale),
            "total_electrode_area": orig["total_electrode_area"],
            "MEA_upfront_cost_in_plant": int(orig["MEA_upfront_cost_in_plant"] * scale),
        }

    mea_replacement_override: float | None = overrides.get("mea_replacement_per_cm2")
    if mea_replacement_override is not None:
        orig = s4_result["MEA_replacement_costs"]
        orig_cm2 = orig["MEA_replacement_cost_per_cm2"]
        scale = mea_replacement_override / orig_cm2 if orig_cm2 != 0.0 else 1.0
        result["MEA_replacement_costs"] = {
            "MEA_replacement_cost_per_cm2": mea_replacement_override,
            "MEA_replacement_cost_per_kW": round(orig["MEA_replacement_cost_per_kW"] * scale, 2),
            "MEA_replacement_cost_per_stack": int(orig["MEA_replacement_cost_per_stack"] * scale),
            "total_electrode_area": orig["total_electrode_area"],
            "MEA_replacement_cost": int(orig["MEA_replacement_cost"] * scale),
        }

    installed_capex_override: float | None = overrides.get("installed_capex_per_kw_usd")
    if installed_capex_override is not None:
        orig = s4_result["Plant_installed_cost"]
        plant_kw: float = orig["Plant_capacity_kW"]
        result["Plant_installed_cost"] = {
            "Installed_Electrolyzer_CAPEX_cost_kW": installed_capex_override,
            "Plant_capacity_kW": plant_kw,
            "Electrolyzer_total_capex": round(installed_capex_override * plant_kw, 0),
        }

    # Extra upfront project costs (land, civil works, permits beyond the
    # built-in factor, etc.). Mirrors reference modules/stage_4_capex.py:173-174
    # and lines 180-181 — adds the user input directly to Electrolyzer_total_capex
    # so it propagates to stage 5 LCOH (capex_dict_result["Plant_installed_cost"]
    # ["Electrolyzer_total_capex"] is the consumer at stage5_lcoh_scenario.py:148).
    # Per-kW CAPEX of the electrolyzer itself is left untouched on purpose: the
    # reference computes Installed_Electrolyzer_CAPEX_cost_kW *before* adding
    # extras (line 155 vs 174), so the per-kW figure stays as the electrolyzer
    # cost density and the extras show up as a separate breakdown row.
    extra_cost_override: float | None = overrides.get("extra_cost_usd")
    if extra_cost_override is not None and extra_cost_override > 0:
        installed = result.get("Plant_installed_cost", s4_result["Plant_installed_cost"])
        plant_kw = installed.get("Plant_capacity_kW", 1.0)
        base_capex = float(installed.get("Electrolyzer_total_capex", 0.0))
        result["Plant_installed_cost"] = {
            **installed,
            "Electrolyzer_total_capex": round(base_capex + extra_cost_override, 0),
            "Extra_cost_USD": extra_cost_override,
            "Extra_cost_per_kW": round(extra_cost_override / plant_kw, 1) if plant_kw else 0.0,
        }

    return result
