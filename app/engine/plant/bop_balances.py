"""BOP energy and mass balance functions.

Port of docs/reference_code/A-LCOH-software/modules/BOP_energy_and_mass_balances.py
(Roberto). Imports from app.engine.plant.bop_functions (replaces modules.BOP_functions).
"""
from __future__ import annotations

from typing import Any

from app.engine.plant.bop_functions import multistage_comp, multistage_comp_power_only

_WATER_CP: float = 4.184
_WATER_DENSITY: float = 1000.0
_COP_FACTOR: float = 5.0
_DELTA_P_STACK: float = 0.2
_DELTA_P_OSEP: float = 0.3
_PUMP_EFF: float = 0.7
_RATIO_VAPOR: float = 1.03
_H2_MW: float = 2.0
_O2_MW: float = 32.0
_DELTA_H_ELECTROLYSIS: float = 285.0
_PFD_KEYS: tuple[str, ...] = (
    "Stream", "Components", "Phase", "Flow (kg/h)",
    "Pressure (bar)", "Temperature (C)", "Density (kg/m3)",
    "Heat capacity (kJ/kg*K)", "Enthalpy (kJ/kg)",
)


def BOP_power_only(
    H2O_reacting_train: float,
    H2O_flow_train_inlet: float,
    H2O_flow_train_outlet: float,
    Temperature_H2O_outlet: float,
    O2_reacting_train: float,
    H2_reacting_train: float,
    Operating_Temperature_C: float,
    Cathode_pressure: float,
    Pressure_target_bar: float,
) -> float:
    """Fast path for binary search: total BOP power consumption (kW).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(S) where S is compression stages
    """
    water_stream_flow = H2O_flow_train_inlet

    if H2_reacting_train == 0:
        main_refrigeration_energy_cost = 0.0
    else:
        outletwater_stream_flow = H2O_flow_train_outlet
        S_102_T = (
            Temperature_H2O_outlet * outletwater_stream_flow + 20.0 * H2O_reacting_train
        ) / (outletwater_stream_flow + H2O_reacting_train)
        S_103_T = S_102_T
        S_103_F = water_stream_flow
        delta_T_cooling = Operating_Temperature_C - S_103_T
        cooler_heat_removal = abs(S_103_F * _WATER_CP * delta_T_cooling / 3600.0)
        main_refrigeration_energy_cost = cooler_heat_removal / _COP_FACTOR

    compression_energy_cost, compression_cooling_cost = multistage_comp_power_only(
        Cathode_pressure, Pressure_target_bar, Operating_Temperature_C, H2_reacting_train
    )

    water_density = 1000.0 - 0.3 * (Operating_Temperature_C - 4.0)
    Pump_energy_consumption = (
        water_stream_flow / 3600.0 * (_DELTA_P_STACK + _DELTA_P_OSEP) * 1e5
    ) / (_PUMP_EFF * water_density) / 1000.0

    return (
        Pump_energy_consumption
        + main_refrigeration_energy_cost
        + compression_energy_cost
        + compression_cooling_cost
    )


def BOP_balances(
    H2O_reacting_train: float,
    H2O_flow_train_inlet: float,
    H2O_flow_train_outlet: float,
    Temperature_H2O_outlet: float,
    O2_reacting_train: float,
    H2_reacting_train: float,
    Operating_Temperature_C: float,
    Cathode_pressure: float,
    Pressure_target_bar: float,
) -> tuple[list[dict[str, Any]], dict[str, float], float, dict[str, list[float]]]:
    """Full BOP mass and energy balance.

    Returns (PFD_dicts, BOP_energy_consumption_dict,
    BOP_energy_consumption, compression_result_dict).

    Cyclomatic complexity: 3
    Algorithmic complexity: O(S) where S is compression stages
    """
    water_reacting_stream = H2O_reacting_train
    water_stream_flow = H2O_flow_train_inlet
    PFD_records: list[Any] = [None] * 11

    S_101_T = 20.0
    S_101_H = _WATER_CP * S_101_T
    PFD_records[0] = ("S-101", "H2O", "L", water_reacting_stream, 1.0, S_101_T, _WATER_DENSITY, _WATER_CP, S_101_H)

    S_104_P = 2.0
    S_104_T = Operating_Temperature_C
    S_104_H = _WATER_CP * S_104_T
    PFD_records[3] = ("S-104", "H2O", "L", water_stream_flow, S_104_P, S_104_T, _WATER_DENSITY, _WATER_CP, S_104_H)

    water_Temperature_outlet = Temperature_H2O_outlet
    outlet_mix_Stream_flow = H2O_flow_train_outlet + O2_reacting_train
    S_105_P = S_104_P - _DELTA_P_STACK
    S_105_T = water_Temperature_outlet
    S_105_H = _WATER_CP * S_105_T
    PFD_records[4] = ("S-105", "H2O,O2", "L+G", outlet_mix_Stream_flow, S_105_P, S_105_T, _WATER_DENSITY, _WATER_CP, S_105_H)

    outletwater_stream_flow = H2O_flow_train_outlet
    S_106_P = S_105_P - _DELTA_P_OSEP
    S_106_H = _WATER_CP * water_Temperature_outlet
    PFD_records[5] = ("S-106", "H2O", "L", outletwater_stream_flow, S_106_P, water_Temperature_outlet, _WATER_DENSITY, _WATER_CP, S_106_H)

    H2_reacting_stream = H2_reacting_train
    H2_and_H2O_stream = H2_reacting_stream * _RATIO_VAPOR
    S_107_H = _WATER_CP * water_Temperature_outlet
    PFD_records[6] = ("S-107", "H2O,H2", "G", H2_and_H2O_stream, Cathode_pressure, water_Temperature_outlet, _WATER_DENSITY, _WATER_CP, S_107_H)

    if H2_reacting_train == 0:
        S_102_T = S_104_T
        S_103_T = S_104_T
    else:
        S_102_T = (
            water_Temperature_outlet * outletwater_stream_flow + 20.0 * water_reacting_stream
        ) / (outletwater_stream_flow + water_reacting_stream)
        S_103_T = S_102_T

    S_102_H = _WATER_CP * S_102_T
    PFD_records[1] = ("S-102", "H2O", "L", water_stream_flow, S_106_P, S_102_T, _WATER_DENSITY, _WATER_CP, S_102_H)

    S_103_F = water_stream_flow
    S_103_H = _WATER_CP * S_103_T
    PFD_records[2] = ("S-103", "H2O", "L", water_stream_flow, S_104_P, S_103_T, _WATER_DENSITY, _WATER_CP, S_103_H)

    if H2_reacting_train == 0:
        main_refrigeration_energy_cost = 0.0
    else:
        delta_T_cooling = S_104_T - S_103_T
        cooler_heat_removal = S_103_F * _WATER_CP * delta_T_cooling / 3600.0
        main_refrigeration_energy_cost = abs(cooler_heat_removal) / _COP_FACTOR

    H2O_separated_stream = H2_reacting_stream * (_RATIO_VAPOR - 1.0)
    S_108_H = _WATER_CP * water_Temperature_outlet
    PFD_records[7] = ("S-108", "H2O", "L", H2O_separated_stream, Cathode_pressure, water_Temperature_outlet, _WATER_DENSITY, _WATER_CP, S_108_H)

    S_109_D = Cathode_pressure * 1e5 * 0.002 / (8.314 * (Operating_Temperature_C + 273.0))
    S_109_Cp = 7.2
    S_109_H = (
        9.0 * _WATER_CP * 20.0
        + _DELTA_H_ELECTROLYSIS / _H2_MW * 1000.0
        + S_109_Cp * (Operating_Temperature_C - 20.0)
    )
    PFD_records[8] = ("S-109", "H2", "G", H2_reacting_stream, Cathode_pressure, Operating_Temperature_C, S_109_D, S_109_Cp, S_109_H)

    compression_result_dict = multistage_comp(
        Cathode_pressure, Pressure_target_bar, Operating_Temperature_C, H2_reacting_train
    )
    compression_energy_cost = sum(compression_result_dict["compressor_work_kW"])
    compression_cooling_energy_cost = sum(compression_result_dict["cooling_electricity_kW"])

    S_110_D = S_109_D
    S_110_Cp = 14.2
    S_110_H = S_109_H
    PFD_records[9] = ("S-110", "H2", "G", H2_reacting_stream, Cathode_pressure, Operating_Temperature_C, S_110_D, S_110_Cp, S_110_H)

    S_111_D = S_106_P * 1e5 * _O2_MW / 1000.0 / (8.314 * (Operating_Temperature_C + 273.0))
    S_111_Cp = 0.92
    S_111_H = (
        9.0 * _WATER_CP * 20.0
        + _DELTA_H_ELECTROLYSIS / 2.0 / _O2_MW * 1000.0
        + S_111_Cp * (Operating_Temperature_C - 20.0)
    )
    PFD_records[10] = ("S-111", "O2", "G", O2_reacting_train, S_106_P, Operating_Temperature_C, S_111_D, S_111_Cp, S_111_H)

    water_density = 1000.0 - 0.3 * (Operating_Temperature_C - 4.0)
    Pump_energy_consumption = (
        water_stream_flow / 3600.0 * (_DELTA_P_STACK + _DELTA_P_OSEP) * 1e5
    ) / (_PUMP_EFF * water_density) / 1000.0

    BOP_energy_consumption_dict = {
        "Pump power per train (kW)": Pump_energy_consumption,
        "Main cooler power per train (kW)": main_refrigeration_energy_cost,
        "Compression power per train (kW)": compression_energy_cost,
        "Compression cooling power (kW)": compression_cooling_energy_cost,
    }
    BOP_energy_consumption = (
        Pump_energy_consumption
        + main_refrigeration_energy_cost
        + compression_energy_cost
        + compression_cooling_energy_cost
    )
    PFD_dicts = [dict(zip(_PFD_KEYS, t)) for t in PFD_records]
    return (PFD_dicts, BOP_energy_consumption_dict, BOP_energy_consumption, compression_result_dict)
