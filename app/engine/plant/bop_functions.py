"""BOP (Balance of Plant) pure physics functions.

Port of docs/reference_code/A-LCOH-software/modules/BOP_functions.py (Roberto).
No external dependencies beyond numpy. All function/arg names preserved verbatim
for compatibility with bop_balances.py and train_stacks.py callers.
"""
from __future__ import annotations

import numpy as np

_WATER_CP: float = 4.2
_H2O_MW: float = 18.0
_FARADAY: float = 96485.0
_DELTA_T_OUTPUT: float = 10.0
_H2_GAMMA: float = 1.41
_H2_CP: float = 14.3
_COMPRESSOR_EFF: float = 0.72
_MAX_T_COMP_C: float = 200.0
_R_STAGE_MAX: float = 3.5
_COOLING_EFF: float = 0.75
_COP_REFRIG: float = 5.0
_GAMMA_RATIO: float = (_H2_GAMMA - 1.0) / _H2_GAMMA
_FF_AREA: float = 1e-4
_O2_MW: float = 32.0


def heat_generation_per_stack(
    current_density: float,
    V_losses: float,
    number_of_cells_by_stack: int,
    Area_of_electrode: float,
    Temperature_inlet: float,
) -> tuple[float, float, float, float, float]:
    """Stack heat generation and water flow requirements.

    Returns (H2O_flow_stack_inlet, H2O_flow_stack_outlet,
    Stack_released_heat, flow_vs_consumed_ratio, Temperature_outlet).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    if current_density == 0:
        water_reacting_rate = (
            2.0 * Area_of_electrode * _H2O_MW / (2.0 * _FARADAY) * 3.6 * number_of_cells_by_stack
        )
        water_flow_stack_inlet = 10.0 * water_reacting_rate
        return (water_flow_stack_inlet, water_flow_stack_inlet, 0.0, 1.0, Temperature_inlet)

    Stack_released_heat = (
        V_losses * current_density * number_of_cells_by_stack * Area_of_electrode * 3.6
    )
    water_flow_stack_inlet = Stack_released_heat / (_WATER_CP * _DELTA_T_OUTPUT)
    water_reacting_rate = (
        current_density * Area_of_electrode * _H2O_MW / (2.0 * _FARADAY) * 3.6 * number_of_cells_by_stack
    )
    water_flow_stack_outlet = water_flow_stack_inlet - water_reacting_rate
    flow_vs_consumed_ratio = water_flow_stack_inlet / water_reacting_rate
    Temperature_outlet = Temperature_inlet + _DELTA_T_OUTPUT
    return (
        water_flow_stack_inlet,
        water_flow_stack_outlet,
        Stack_released_heat,
        flow_vs_consumed_ratio,
        Temperature_outlet,
    )


def hydrodynamic_flow_requirement_per_stack(
    current_density: float,
    number_of_cells_by_stack: int,
    Area_of_electrode: float,
    H2O_flow_stack_inlet: float,
    Operating_Temperature_C: float,
    anode_pressure_bar: float = 2,
) -> tuple[float, float, float, float, float]:
    """Hydrodynamic flow check for the anode flow field.

    Returns (O2_reacting_stack, H2O_flow_stack_inlet,
    H2O_flow_FF_outlet, H2O_superficial_velocity, O2_superficial_velocity).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    water_density = 1000.0 - 0.3 * (Operating_Temperature_C - 4.0)
    Operating_Temperature_K = Operating_Temperature_C + 273.0
    FF_stream = H2O_flow_stack_inlet / number_of_cells_by_stack

    water_reacting_rate = current_density * Area_of_electrode * _H2O_MW / (2.0 * _FARADAY) * 3.6
    O2_density = anode_pressure_bar * 1e5 * _O2_MW / (8.31416 * Operating_Temperature_K)
    O2_reacting_rate = current_density * Area_of_electrode * _O2_MW / (4.0 * _FARADAY) * 3.6
    O2_reacting_stack = O2_reacting_rate * number_of_cells_by_stack

    H2O_flow_FF_outlet = FF_stream - water_reacting_rate
    H2O_superficial_velocity = H2O_flow_FF_outlet / (water_density * _FF_AREA)
    O2_superficial_velocity = O2_reacting_rate / (O2_density * _FF_AREA)

    if H2O_superficial_velocity < O2_superficial_velocity / 23.0:
        FF_stream = water_reacting_rate * (
            1.0 / 46.0 * (_O2_MW / _H2O_MW) * (water_density / O2_density) + 1.0
        )
        H2O_flow_stack_inlet = FF_stream * Area_of_electrode * number_of_cells_by_stack
        H2O_flow_FF_outlet = FF_stream - water_reacting_rate
        H2O_superficial_velocity = H2O_flow_FF_outlet / (water_density * _FF_AREA)
        O2_superficial_velocity = O2_reacting_rate / (O2_density * _FF_AREA)

    return (
        O2_reacting_stack,
        H2O_flow_stack_inlet,
        H2O_flow_FF_outlet,
        H2O_superficial_velocity,
        O2_superficial_velocity,
    )


def compression_stage(
    s_input_pressure: float,
    s_input_T: float,
    Hydrogen_flow: float,
    Pressure_target_bar: float,
) -> tuple[float, float, float, float, float]:
    """Single compressor stage: work, cooling, and outlet conditions.

    Returns (compressor_work_kW, cooling_outlet_T, cooling_removed_heat_kW,
    refrigeration_electricity_kW, output_pressure_bar).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    P_stage_limit = s_input_pressure * _R_STAGE_MAX
    s_output_pressure = min(P_stage_limit, Pressure_target_bar)
    T_out_iso = (s_input_T + 273.0) * (s_output_pressure / s_input_pressure) ** _GAMMA_RATIO - 273.0
    s_output_temperature = min(T_out_iso, _MAX_T_COMP_C)
    s_compressor_work = Hydrogen_flow * _H2_CP * (s_output_temperature - s_input_T) / 3600.0
    s_cooling_H2_input_T = s_output_temperature
    s_cooling_H2_output_T = s_cooling_H2_input_T - _COOLING_EFF * (s_cooling_H2_input_T - 20.0)
    s_cooling_removed_heat = (
        -Hydrogen_flow * _H2_CP * (s_cooling_H2_output_T - s_cooling_H2_input_T) / 3600.0
    )
    s_refrigeration_electricity_consumption = s_cooling_removed_heat / _COP_REFRIG
    return (
        s_compressor_work,
        s_cooling_H2_output_T,
        s_cooling_removed_heat,
        s_refrigeration_electricity_consumption,
        s_output_pressure,
    )


def multistage_comp(
    Cathode_pressure_bar: float,
    Pressure_target_bar: float,
    Operating_Temperature_C: float,
    Hydrogen_flow: float,
) -> dict[str, list[float]]:
    """Full multi-stage H2 compression; returns per-stage dict.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(S) where S is the number of compression stages
    """
    n_comp_stages = 0
    s_comp_input_pressure = Cathode_pressure_bar
    s_comp_input_T = Operating_Temperature_C
    comp_dict: dict[str, list[float]] = {
        "stage": [],
        "input_pressure_bar": [],
        "output_pressure_bar": [],
        "input_T_C": [],
        "compressor_work_kW": [],
        "cooling_removed_heat_kW": [],
        "cooling_electricity_kW": [],
    }
    while s_comp_input_pressure < Pressure_target_bar:
        results = compression_stage(
            s_comp_input_pressure, s_comp_input_T, Hydrogen_flow, Pressure_target_bar
        )
        n_comp_stages += 1
        comp_dict["stage"].append(n_comp_stages)
        comp_dict["input_pressure_bar"].append(s_comp_input_pressure)
        comp_dict["output_pressure_bar"].append(results[4])
        comp_dict["input_T_C"].append(s_comp_input_T)
        comp_dict["compressor_work_kW"].append(results[0])
        comp_dict["cooling_removed_heat_kW"].append(results[2])
        comp_dict["cooling_electricity_kW"].append(results[3])
        s_comp_input_pressure = results[4]
        s_comp_input_T = results[1]
    return comp_dict


def multistage_comp_power_only(
    Cathode_pressure_bar: float,
    Pressure_target_bar: float,
    Operating_Temperature_C: float,
    Hydrogen_flow: float,
) -> tuple[float, float]:
    """Fast path: total compression + cooling power only (kW).

    Cyclomatic complexity: 3
    Algorithmic complexity: O(S) where S is the number of compression stages
    """
    if Cathode_pressure_bar >= Pressure_target_bar:
        return 0.0, 0.0
    total_comp = 0.0
    total_cool = 0.0
    s_pressure = Cathode_pressure_bar
    s_temp = Operating_Temperature_C
    while s_pressure < Pressure_target_bar:
        P_stage_limit = s_pressure * _R_STAGE_MAX
        s_out_p = min(P_stage_limit, Pressure_target_bar)
        T_out_iso = (s_temp + 273.0) * (s_out_p / s_pressure) ** _GAMMA_RATIO - 273.0
        s_out_t = min(T_out_iso, _MAX_T_COMP_C)
        total_comp += Hydrogen_flow * _H2_CP * (s_out_t - s_temp) / 3600.0
        s_cool_out = s_out_t - _COOLING_EFF * (s_out_t - 20.0)
        s_cool_heat = -Hydrogen_flow * _H2_CP * (s_cool_out - s_out_t) / 3600.0
        total_cool += s_cool_heat / _COP_REFRIG
        s_pressure = s_out_p
        s_temp = s_cool_out
    return total_comp, total_cool
