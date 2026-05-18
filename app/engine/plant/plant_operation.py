"""Plant_operation: full plant simulation orchestrator.

Port of docs/reference_code/A-LCOH-software/modules/objects/Plant_operation.py
(Roberto). Imports from app.engine.plant.* (replaces modules.* imports).
"""
from __future__ import annotations

from typing import Any

from app.engine.plant.bop_balances import BOP_balances, BOP_power_only
from app.engine.plant.search import search_cd
from app.engine.plant.state_modeling import plant_state_modeling_func


class Plant_operation:
    """Full plant operation controller: hourly simulation loop and binary search.

    Cyclomatic complexity: class-level documented per method
    Algorithmic complexity: documented per method
    """

    def __init__(
        self,
        stacks_per_train_obj: Any,
        n_trains: int,
        plant_pressure_target_bar: float,
    ) -> None:
        """Construct Plant_operation.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        self.operation_simulation_log: list[dict[str, Any]] = []
        self.stacks_per_train_obj = stacks_per_train_obj
        self.operating_temperature_C: float = stacks_per_train_obj.operating_temperature_C
        self.cathode_pressure: float = stacks_per_train_obj.cathode_pressure
        self.n_trains: int = n_trains
        self.plant_pressure_target_bar: float = plant_pressure_target_bar
        self.total_electrode_area: float = (
            stacks_per_train_obj.area_of_electrode
            * stacks_per_train_obj.n_cells_per_stack
            * stacks_per_train_obj.n_stacks_per_train
            * n_trains
        )

    def calculate_plant_power_method(self, current_density: float) -> float:
        """Fast path for binary search using stacks_power_only + BOP_power_only.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(S) where S is compression stages
        """
        fast = self.stacks_per_train_obj.stacks_power_only(current_density)
        # stacks_power_only tuple order: [4]=H2_reacting, [5]=O2_reacting.
        # BOP_power_only signature: (..., O2_reacting_train, H2_reacting_train, ...).
        # Reference code (Plant_operation.py:53-63) had these swapped, inflating
        # compression power by MW(O2)/MW(H2)=8x. Fixed here; refcode kept as-is.
        bop_power = BOP_power_only(
            fast[1],
            fast[2],
            fast[3],
            fast[6],
            fast[5],
            fast[4],
            self.operating_temperature_C,
            self.cathode_pressure,
            self.plant_pressure_target_bar,
        )
        return fast[0] + bop_power

    def iterate_plant_setpoint_method(self, train_power_input: float) -> float:
        """Find the current density matching train_power_input via binary search.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1) for fixed binary-search tolerance
        """
        self.operating_current_density: float = search_cd(
            self.calculate_plant_power_method, train_power_input
        )[0]
        return self.operating_current_density

    def hourly_operation_method(
        self, operation_time: int, hourly_operation_tuple: tuple
    ) -> dict[str, Any]:
        """Run one hour of plant operation: find CD, full balances, record state.

        Mutates operation_simulation_log in-place (appends one record).

        Cyclomatic complexity: 3
        Algorithmic complexity: O(S) where S is compression stages
        """
        plant_power_input: float = hourly_operation_tuple[3]
        train_power_input = plant_power_input / self.n_trains
        self.operating_current_density = self.iterate_plant_setpoint_method(train_power_input)

        Train_stacks_results_tuple = self.stacks_per_train_obj.stacks_operation_method(
            self.operating_current_density
        )

        stacks_energy_consumption = Train_stacks_results_tuple[0]
        stacks_and_power_supply_consumption = Train_stacks_results_tuple[2]

        # stacks_operation_method tuple order: [6]=H2_reacting, [7]=O2_reacting.
        # BOP_balances signature: (..., O2_reacting_train, H2_reacting_train, ...).
        # Reference code (Plant_operation.py:58-64) had these swapped — see
        # tests/engine/plant/test_bop_argument_mapping.py for the captured bug.
        bop_power_consumption_list = BOP_balances(
            Train_stacks_results_tuple[3],
            Train_stacks_results_tuple[4],
            Train_stacks_results_tuple[5],
            Train_stacks_results_tuple[9],
            Train_stacks_results_tuple[7],
            Train_stacks_results_tuple[6],
            self.operating_temperature_C,
            self.cathode_pressure,
            self.plant_pressure_target_bar,
        )
        BOP_power_consumption = bop_power_consumption_list[2]

        train_energy_consumption = stacks_and_power_supply_consumption + BOP_power_consumption
        train_hydrogen_production = Train_stacks_results_tuple[11]

        if stacks_energy_consumption > 0:
            stack_efficiency = stacks_energy_consumption / train_hydrogen_production
        else:
            stack_efficiency = 0.0

        plant_energy_consumption = train_energy_consumption * self.n_trains
        plant_hydrogen_production = train_hydrogen_production * self.n_trains

        if stacks_energy_consumption > 0:
            plant_efficiency = plant_energy_consumption / plant_hydrogen_production
        else:
            plant_efficiency = 0.0

        electricity_price_input: float = hourly_operation_tuple[4]
        Plant_electricity_cost = plant_energy_consumption * electricity_price_input

        prev_state = self.operation_simulation_log[-1] if self.operation_simulation_log else None

        new_state = plant_state_modeling_func(
            prev_state,
            operation_time,
            plant_energy_consumption,
            self.operating_current_density,
            plant_hydrogen_production,
            hourly_operation_tuple,
            self.stacks_per_train_obj,
            Train_stacks_results_tuple,
            bop_power_consumption_list,
            stack_efficiency,
            plant_efficiency,
            Plant_electricity_cost,
        )
        self.operation_simulation_log.append(new_state)
        return new_state
