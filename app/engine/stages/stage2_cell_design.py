"""Stage 2: Cell design — membrane, catalyst, electrolysis cell construction.

Reads membrane and catalyst data from DB-provided dicts (preferred) or CSV
fallback, constructs objects, generates polarization and crossover curves.

Reference: base_refcode_doNotModify/modules/stage_2_cell_design.py

Cyclomatic complexity: run = 5
Algorithmic complexity: O(D) where D is the number of divisions for curve generation
"""
from __future__ import annotations

import os
from typing import Any

import numpy as np
import pandas as pd

from app.engine.stages._engine_imports import get_engine_data_path


def _load_membrane_from_db(
    db_data: dict[str, Any],
    operating_temperature_k: float,
) -> tuple[str, float, float, list[float], float, float]:
    """Extract membrane properties from DB-provided dict.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(F) where F is frr_data length

    Returns (name, initial_thickness_cm, density, frr_list, f_mass_fraction,
    water_content_lambda).
    """
    name = db_data["name"]
    thickness = db_data["initial_thickness_cm"]
    density = db_data["density_g_per_cm3"]
    frr_data = db_data["frr_data"]

    temps = sorted(set(e["temperature_k"] for e in frr_data))
    closest_t = min(temps, key=lambda t: abs(operating_temperature_k - t))
    at_temp = sorted(
        [e for e in frr_data if e["temperature_k"] == closest_t],
        key=lambda e: e["current_density"],
    )
    frr_list = [e["frr"] for e in at_temp]

    f_mass_fraction = float(db_data.get("f_mass_fraction", 0.5))
    water_content_lambda = float(db_data.get("water_content_lambda", 22.0))

    return name, thickness, density, frr_list, f_mass_fraction, water_content_lambda


def _load_catalyst_from_db(db_data: dict[str, Any]) -> dict[str, Any]:
    """Extract catalyst properties from DB-provided dict.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    return {
        "contact_resistance": db_data["contact_resistance"],
        "I0_anode_standard_t0": db_data["exchange_current_298k"],
        "I0_inf_anode_60C_t0": db_data["exchange_current_inf_60c"],
        "peak_loss_rate": db_data["peak_dissolution"],
        "potential_step_dissolution": db_data["potential_step_dissolution"],
        "shutdown_degradation_factor": db_data["shutdown_degradation_factor"],
        "HFR_growth_const": db_data["hfr_growth_constant"],
        "grc_thickness_cm3_per_mg": db_data.get("grc_thickness_cm3_per_mg"),
        "grc_kinetic_constant": db_data.get("grc_kinetic_constant"),
        "cost_usd_per_g": db_data.get("cost_usd_per_g"),
        "recycling_fraction": db_data.get("recycling_fraction"),
    }


def run(engine_base_path: str, inputs: dict[str, Any]) -> dict[str, Any]:
    """Execute stage 2: build cell design from user parameters and database.

    Cyclomatic complexity: 5
    Algorithmic complexity: O(D) where D is curve divisions (~1500)

    Parameters
    ----------
    engine_base_path:
        Filesystem path to the project root containing ``Model Database Input/``.
    inputs:
        Form data with keys: operating_temperature_C, membrane_name,
        catalyst_name, initial_loading_mg_per_cm2, cathode_pressure_bar,
        add_recombination_catalyst.
        Optional DB-provided keys: _membrane_db_data, _catalyst_db_data (dicts
        loaded from DB by the wizard router — avoids CSV reads).

    Returns
    -------
    dict with keys: ``objects`` (live Python objects) and ``output``
    (serializable membrane/catalyst/cell dicts + curve dicts).
    """
    data_path = get_engine_data_path()
    from app.engine.cell.membrane import Membrane
    from app.engine.cell.catalyst import Catalyst
    from app.engine.cell.electrolysis_cell import Electrolysis_cell

    operating_temperature_c = inputs["operating_temperature_C"]
    operating_temperature_k = operating_temperature_c + 273

    # --- Membrane ---
    membrane_db_data = inputs.get("_membrane_db_data")
    if membrane_db_data:
        membrane_name, initial_thickness_cm, membrane_density, frr_list, f_mass_fraction, water_content_lambda = (
            _load_membrane_from_db(membrane_db_data, operating_temperature_k)
        )
        membrane_obj = Membrane(
            name=membrane_name,
            initial_thickness_cm=initial_thickness_cm,
            density=membrane_density,
            FRR_list=frr_list,
            operating_temperature_K=operating_temperature_k,
            water_content_lambda=water_content_lambda,
            f_mass_fraction=f_mass_fraction,
        )
    else:
        # CSV fallback
        membrane_db_path = os.path.join(
            data_path, "Model Database Input", "Membrane Library", "Membranes data.csv"
        )
        membrane_db_df = pd.read_csv(membrane_db_path)
        membrane_name = inputs["membrane_name"]
        mask_df = membrane_db_df.loc[membrane_db_df["Membrane name"] == membrane_name, :]
        temp_list = mask_df["Temperature (K)"].values.tolist()
        closest_t = min(temp_list, key=lambda x: abs(operating_temperature_k - x))
        membrane_df = mask_df.loc[mask_df["Temperature (K)"] == closest_t, :]
        membrane_df = membrane_df.sort_values("Current density (A/cm2)")
        frr_list = membrane_df["FRR (g/h/cm2)"].values.tolist()
        initial_thickness_cm = float(membrane_df["Initial thickness (cm)"].iloc[0])
        membrane_density = float(membrane_df["Membrane density (g/cm3)"].iloc[0])
        membrane_obj = Membrane(
            name=membrane_name,
            initial_thickness_cm=initial_thickness_cm,
            density=membrane_density,
            FRR_list=frr_list,
            operating_temperature_K=operating_temperature_k,
            water_content_lambda=22,
            f_mass_fraction=0.5,
        )

    # --- Catalyst ---
    catalyst_db_data = inputs.get("_catalyst_db_data")
    catalyst_name = inputs["catalyst_name"]
    initial_loading = inputs["initial_loading_mg_per_cm2"]

    if catalyst_db_data:
        cat_props = _load_catalyst_from_db(catalyst_db_data)
    else:
        # CSV fallback
        catalyst_path = os.path.join(
            data_path, "Model Database Input", "Catalyst Library", "Catalysts_Properties.csv"
        )
        catalyst_df = pd.read_csv(catalyst_path)
        catalyst_df = catalyst_df.loc[catalyst_df["Catalyst name"] == catalyst_name]
        catalyst_df = catalyst_df.reset_index(drop=True)
        cat_props = {
            "contact_resistance": float(catalyst_df.loc[0, "Contact resistance (ohm*cm2)"]),
            "I0_anode_standard_t0": float(catalyst_df.loc[0, "Exchange current at 298 K (A/cm2)"]),
            "I0_inf_anode_60C_t0": float(catalyst_df.loc[0, "Exchange current at inf loading 60C (A/cm2)"]),
            "peak_loss_rate": float(catalyst_df.loc[0, "Peak dissolution (ug/h/cm2)"]),
            "potential_step_dissolution": float(catalyst_df.loc[0, "Potential step dissolution (ug/cm2)"]),
            "shutdown_degradation_factor": float(catalyst_df.loc[0, "Shutdown degradation factor (ohm*cm2/shutdown)"]),
            "HFR_growth_const": float(catalyst_df.loc[0, "HFR growth constant (ohm*cm4/Ah)"]),
        }

    catalyst_obj = Catalyst(
        name=catalyst_name,
        loading_mg_per_cm2=initial_loading,
        contact_resistance=cat_props["contact_resistance"],
        active_catalyst_fraction=1,
        I0_anode_standard_t0=cat_props["I0_anode_standard_t0"],
        I0_inf_anode_60C_t0=cat_props["I0_inf_anode_60C_t0"],
        peak_loss_rate=cat_props["peak_loss_rate"],
        potential_step_dissolution=cat_props["potential_step_dissolution"],
        shutdown_degradation_factor=cat_props["shutdown_degradation_factor"],
        HFR_growth_const=cat_props["HFR_growth_const"],
        operating_temperature_K=operating_temperature_k,
        grc_thickness_cm3_per_mg=cat_props.get("grc_thickness_cm3_per_mg"),
        grc_kinetic_constant=cat_props.get("grc_kinetic_constant"),
        cost_usd_per_g=cat_props.get("cost_usd_per_g"),
        recycling_fraction=cat_props.get("recycling_fraction"),
    )

    # --- Electrolysis Cell ---
    electrolysis_cell_obj = Electrolysis_cell(
        membrane_obj=membrane_obj,
        catalyst_obj=catalyst_obj,
        cathode_pressure=inputs["cathode_pressure_bar"],
        add_recombination_catalyst=inputs["add_recombination_catalyst"],
    )

    # --- Polarization Curve ---
    polarization_curve_df = pd.DataFrame(
        columns=["Current density", "Open circuit voltage (V)",
                 "HFR free Voltage (V)", "Cell Voltage (V)"]
    )

    current_range = 4
    divisions = 1500

    for i in range(1, divisions):
        curr_d = i * current_range / divisions
        cell_v, hfr_free_v, _, _, _ = electrolysis_cell_obj.cell_voltage_method(curr_d)
        polarization_curve_df.loc[i - 1] = [curr_d, 1.23, hfr_free_v, cell_v]

    polarization_dict = polarization_curve_df.to_dict(orient="list")

    # --- Crossover Curve ---
    crossover_curve_df = pd.DataFrame(
        columns=["Current density (A/cm2)", "H2 crossover flux (mmol/m2s)",
                 "Percentage of H2 in O2 without GRC", "Percentage of H2 in O2 with GRC"]
    )

    divisions_co = int(current_range / 0.25)
    for k in range(1, divisions_co):
        i_val = k * 0.25
        h2_flux, fraction, mols_o2, _ = electrolysis_cell_obj.h2_crossover_method(i_val)
        pct_before, pct_after = electrolysis_cell_obj.recombination_method(i_val)
        crossover_curve_df.loc[len(crossover_curve_df)] = [
            i_val, h2_flux, pct_before, pct_after
        ]

    crossover_dict = crossover_curve_df.to_dict(orient="list")

    return {
        "objects": {
            "membrane_obj": membrane_obj,
            "catalyst_obj": catalyst_obj,
            "electrolysis_cell_obj": electrolysis_cell_obj,
        },
        "output": {
            "membrane": membrane_obj.to_dict(),
            "catalyst": catalyst_obj.to_dict(),
            "electrolysis_cell": electrolysis_cell_obj.to_dict(),
            "polarization_curve": polarization_dict,
            "crossover_curve": crossover_dict,
        },
    }
