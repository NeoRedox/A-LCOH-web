"""Stage 3: Plant design — stack/train/plant construction and 24h simulation.

Reference: base_refcode_doNotModify/modules/stage_3_plant_design.py

Cyclomatic complexity: run = 2
Algorithmic complexity: O(H) where H is operation hours (24)
"""
from __future__ import annotations

from typing import Any

from app.engine.stages._engine_imports import setup_engine_path


def run(
    inputs: dict[str, Any],
    stage_1_results: dict[str, Any],
    electrolysis_cell_obj: Any,
) -> dict[str, Any]:
    """Execute stage 3: construct plant and run 24h BOL simulation.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(H) where H is number of operation hours

    Parameters
    ----------
    inputs:
        Form data with keys: electrode_area_cm2, n_cells_per_stack,
        n_stacks_per_train, n_trains, plant_pressure_target_bar.
    stage_1_results:
        Output from stage 1 (operation_data, representative_length_h).
    electrolysis_cell_obj:
        Electrolysis_cell object from stage 2.

    Returns
    -------
    dict with keys: Model_data, accumulated_data,
    BOL_yearly_hydrogen_production, plant_operation_obj.
    """
    setup_engine_path()
    from modules.objects.Train_stacks import Train_stacks
    from modules.objects.Plant_operation import Plant_operation

    # Build plant hierarchy
    stacks_per_train_obj = Train_stacks(
        electrolysis_cell_obj,
        inputs["electrode_area_cm2"],
        inputs["n_cells_per_stack"],
        inputs["n_stacks_per_train"],
    )
    plant_operation_obj = Plant_operation(
        stacks_per_train_obj,
        inputs["n_trains"],
        inputs["plant_pressure_target_bar"],
    )

    # Run 24-hour BOL simulation
    operation_data_list = stage_1_results["operation_data"]
    for operation_time in range(24):
        plant_operation_obj.hourly_operation_method(
            operation_time, operation_data_list[operation_time]
        )

    bol_list_of_dict = plant_operation_obj.operation_simulation_log

    # Accumulate energy, hydrogen, cost
    accumulated_energy = 0.0
    accumulated_hydrogen = 0.0
    accumulated_cost = 0.0

    for record in bol_list_of_dict:
        accumulated_energy += record["Plant energy consumption (kWh)"]
        accumulated_hydrogen += record["Plant H2 generation (kg H2)"]
        accumulated_cost += record["Plant electricity cost ($USD)"]

        record["Accumulated energy consumption (kWh)"] = accumulated_energy
        record["Accumulated hydrogen generation (kg H2)"] = accumulated_hydrogen
        record["Accumulated electricity cost ($USD)"] = accumulated_cost

    # Reference code uses accumulated cost * 365 (appears to be a bug using cost
    # instead of hydrogen, but we replicate it as ground truth)
    bol_yearly_hydrogen_production = (
        bol_list_of_dict[-1]["Accumulated electricity cost ($USD)"] * 365
    )

    return {
        "Model_data": plant_operation_obj.operation_simulation_log,
        "accumulated_data": bol_list_of_dict,
        "BOL_yearly_hydrogen_production": bol_yearly_hydrogen_production,
        "plant_operation_obj": plant_operation_obj,
    }
