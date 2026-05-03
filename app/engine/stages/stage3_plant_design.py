"""Stage 3: Plant design — stack/train/plant construction and 24h simulation.

Reference: base_refcode_doNotModify/modules/stage_3_plant_design.py

Cyclomatic complexity: run = 3
Algorithmic complexity: O(H) where H is operation hours (24 simulated)
"""
from __future__ import annotations

from typing import Any

from app.engine.stages._engine_imports import setup_engine_path


_HOURS_PER_DAY: int = 24
_HOURS_PER_YEAR: int = 24 * 365


def _build_representative_day(
    operation_data_list: list[tuple],
    representative_length_h: int,
) -> list[tuple]:
    """Build the 24-tuple sequence simulated for BOL daily KPIs.

    For daily profiles (24 entries) the input is returned unchanged.
    For yearly profiles (8760 entries) we group entries by hour-of-day and
    take the mean of Power input (kW) and Price of electricity ($USD/kWh)
    across all 365 days. This mirrors reference modules/stage_3_plant_design.py:56-86
    and prevents the BOL day from being unrepresentatively skewed by January 1.

    Tuple layout: (Operation time h, Time of the day h, month, Power kW, Price $/kWh).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(H) where H is len(operation_data_list)
    """
    if representative_length_h != _HOURS_PER_YEAR:
        return list(operation_data_list)

    import numpy as np

    arr = np.array(operation_data_list, dtype=object)
    # Reshape: (365 days, 24 hours, 5 fields)
    by_hour = arr.reshape(365, _HOURS_PER_DAY, -1)

    averaged_day: list[tuple] = []
    for hour in range(_HOURS_PER_DAY):
        # Each day's row at this hour-of-day
        day_rows = by_hour[:, hour, :]
        mean_power = float(np.mean([float(r[3]) for r in day_rows]))
        mean_price = float(np.mean([float(r[4]) for r in day_rows]))
        # Operation time and Time of the day collapse to the hour itself;
        # month is set to -1 to flag this as an averaged day (matches reference).
        averaged_day.append((float(hour), float(hour), -1, mean_power, mean_price))
    return averaged_day


def run(
    inputs: dict[str, Any],
    stage_1_results: dict[str, Any],
    electrolysis_cell_obj: Any,
) -> dict[str, Any]:
    """Execute stage 3: construct plant and run 24h BOL simulation.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(H) where H is operation hours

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

    # Run 24-hour BOL simulation. For yearly profiles, simulate the
    # year-averaged representative day rather than January 1 only.
    representative_day = _build_representative_day(
        stage_1_results["operation_data"],
        int(stage_1_results["representative_length_h"]),
    )
    for operation_time in range(_HOURS_PER_DAY):
        plant_operation_obj.hourly_operation_method(
            operation_time, representative_day[operation_time]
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

    bol_yearly_hydrogen_production = (
        bol_list_of_dict[-1]["Accumulated hydrogen generation (kg H2)"] * 365
    )

    return {
        "Model_data": plant_operation_obj.operation_simulation_log,
        "accumulated_data": bol_list_of_dict,
        "BOL_yearly_hydrogen_production": bol_yearly_hydrogen_production,
        "plant_operation_obj": plant_operation_obj,
    }
