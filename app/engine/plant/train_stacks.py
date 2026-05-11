"""Train_stacks: stack-of-cells abstraction for power and mass-flow calculations.

Port of docs/reference_code/A-LCOH-software/modules/objects/Train_stacks.py
(Roberto). Calls app.engine.cell.Electrolysis_cell using the snake_case method
names: cell_voltage_method, h2_crossover_method, recombination_method.
"""
from __future__ import annotations

from typing import Any

from app.engine.plant.bop_functions import (
    heat_generation_per_stack,
    hydrodynamic_flow_requirement_per_stack,
)

_H2_MW: float = 2.0
_H2O_MW: float = 18.0
_O2_MW: float = 32.0
_FARADAY: float = 96485.0
_INV_2F: float = 1.0 / (2.0 * _FARADAY)
_INV_4F: float = 1.0 / (4.0 * _FARADAY)


class Train_stacks:
    """Stack-of-cells assembly: power consumption, mass flows, heat.

    Cyclomatic complexity: class-level documented per method
    Algorithmic complexity: documented per method
    """

    def __init__(
        self,
        electrolysis_cell_obj: Any,
        area_of_electrode: float,
        n_cells_per_stack: int,
        n_stacks_per_train: int,
        Power_supply_efficiency: float = 0.95,
    ) -> None:
        """Construct a Train_stacks and pre-compute scale factors.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        self.electrolysis_cell_obj = electrolysis_cell_obj
        self.area_of_electrode: float = area_of_electrode
        self.n_cells_per_stack: int = n_cells_per_stack
        self.n_stacks_per_train: int = n_stacks_per_train
        self.operating_temperature_C: float = electrolysis_cell_obj.operating_temperature_C
        self.cathode_pressure: float = electrolysis_cell_obj.cathode_pressure
        self.Power_supply_efficiency: float = Power_supply_efficiency

        self._total_cells: int = n_cells_per_stack * n_stacks_per_train
        self._voltage_to_power: float = area_of_electrode * self._total_cells / 1000.0
        self._h2o_per_cell: float = area_of_electrode * _H2O_MW * _INV_2F * 3.6
        self._h2_per_cell: float = area_of_electrode * _H2_MW * _INV_2F * 3.6
        self._o2_per_cell: float = area_of_electrode * _O2_MW * _INV_4F * 3.6
        self._crossover_scale: float = (
            area_of_electrode * self._total_cells * _H2_MW / 1e7 * 3600.0 / 1000.0
        )

    def stacks_operation_method(
        self, current_density_iteration: float
    ) -> tuple[float, float, float, float, float, float, float, float, float, float, float, float, float, float]:
        """Full stack operation: power, flows, heat, crossover (14-tuple).

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        cd = current_density_iteration
        cell_voltage_result_list = self.electrolysis_cell_obj.cell_voltage_method(cd)
        stacks_power_consumption = cell_voltage_result_list[0] * self._voltage_to_power * cd
        power_supply_power_consumption = stacks_power_consumption * (1.0 - self.Power_supply_efficiency)
        stacks_and_power_supply_consumption = stacks_power_consumption + power_supply_power_consumption

        H2O_reacting_stacks = self._h2o_per_cell * cd * self._total_cells
        H2_reacting_stacks = self._h2_per_cell * cd * self._total_cells
        O2_reacting_stacks = self._o2_per_cell * cd * self._total_cells

        Voltage_losses = cell_voltage_result_list[1]
        Heat_result = heat_generation_per_stack(
            cd, Voltage_losses, self.n_cells_per_stack, self.area_of_electrode, self.operating_temperature_C
        )
        H2O_flow_stack_inlet = Heat_result[0]
        H2O_flow_stack_outlet = Heat_result[1]
        train_released_heat = Heat_result[2] * self.n_stacks_per_train
        Temperature_H2O_outlet = Heat_result[4]

        Hydro_result = hydrodynamic_flow_requirement_per_stack(
            cd, self.n_cells_per_stack, self.area_of_electrode,
            H2O_flow_stack_inlet, self.operating_temperature_C,
        )
        H2O_flow_stacks_inlet = Hydro_result[1] * self.n_stacks_per_train
        H2O_flow_stacks_outlet = H2O_flow_stack_outlet * self.n_stacks_per_train

        crossover_result = self.electrolysis_cell_obj.h2_crossover_method(cd)
        crossover_flux = crossover_result[0]
        crossover_loss_stacks_kg_per_h = crossover_flux * self._crossover_scale

        percentage_H2inO2_before_GRC, percentage_H2inO2_after_GRC = (
            self.electrolysis_cell_obj.recombination_method(cd)
        )
        net_H2_generation_stacks = H2_reacting_stacks - crossover_loss_stacks_kg_per_h

        return (
            stacks_power_consumption,
            power_supply_power_consumption,
            stacks_and_power_supply_consumption,
            H2O_reacting_stacks,
            H2O_flow_stacks_inlet,
            H2O_flow_stacks_outlet,
            H2_reacting_stacks,
            O2_reacting_stacks,
            train_released_heat,
            Temperature_H2O_outlet,
            crossover_loss_stacks_kg_per_h,
            net_H2_generation_stacks,
            percentage_H2inO2_before_GRC,
            percentage_H2inO2_after_GRC,
        )

    def stacks_power_only(
        self, current_density_iteration: float
    ) -> tuple[float, float, float, float, float, float, float]:
        """Fast path: (stacks_and_ps, H2O_reacting, H2O_inlet, H2O_outlet, H2, O2, T_H2O_outlet).

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        cd = current_density_iteration
        cell_voltage_result = self.electrolysis_cell_obj.cell_voltage_method(cd)
        stacks_power = cell_voltage_result[0] * self._voltage_to_power * cd
        stacks_and_ps = stacks_power * (1.0 + (1.0 - self.Power_supply_efficiency))

        Voltage_losses = cell_voltage_result[1]
        Heat_result = heat_generation_per_stack(
            cd, Voltage_losses, self.n_cells_per_stack, self.area_of_electrode, self.operating_temperature_C
        )
        H2O_flow_stack_inlet = Heat_result[0]
        H2O_flow_stack_outlet = Heat_result[1]
        Temperature_H2O_outlet = Heat_result[4]

        Hydro_result = hydrodynamic_flow_requirement_per_stack(
            cd, self.n_cells_per_stack, self.area_of_electrode,
            H2O_flow_stack_inlet, self.operating_temperature_C,
        )
        H2O_reacting_stacks = self._h2o_per_cell * cd * self._total_cells
        H2_reacting_stacks = self._h2_per_cell * cd * self._total_cells
        O2_reacting_stacks = self._o2_per_cell * cd * self._total_cells
        H2O_flow_stacks_inlet = Hydro_result[1] * self.n_stacks_per_train
        H2O_flow_stacks_outlet = H2O_flow_stack_outlet * self.n_stacks_per_train

        return (
            stacks_and_ps,
            H2O_reacting_stacks,
            H2O_flow_stacks_inlet,
            H2O_flow_stacks_outlet,
            H2_reacting_stacks,
            O2_reacting_stacks,
            Temperature_H2O_outlet,
        )
