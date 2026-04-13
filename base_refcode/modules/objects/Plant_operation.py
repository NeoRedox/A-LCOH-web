#Plant_operation.py
from typing import Any, Dict, Tuple, List
from modules.BOP_energy_and_mass_balances import BOP_balances
from modules.current_density_search_agorithm import search_cd
from modules.plant_state_modeling import plant_state_modeling_func

class Plant_operation:
    #Initiate the plant.
    def __init__(self, stacks_per_train_obj: Any, n_trains: int, plant_pressure_target_bar: float) -> None:
        """Initialize plant operation with train config and pressure target.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        self.operation_simulation_log=[]
        self.stacks_per_train_obj=stacks_per_train_obj
        self.operating_temperature_C=stacks_per_train_obj.operating_temperature_C
        self.cathode_pressure=stacks_per_train_obj.cathode_pressure
        self.n_trains=n_trains
        self.plant_pressure_target_bar=plant_pressure_target_bar

        self.total_electrode_area=self.stacks_per_train_obj.area_of_electrode*self.stacks_per_train_obj.n_cells_per_stack*self.stacks_per_train_obj.n_stacks_per_train*self.n_trains
    
    #methods.
    def calculate_plant_power_method(self, current_density: float) -> float:
        """Calculate total train power consumption at given current density.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        #    return {"stacks_power_consumption":stacks_power_consumption,
        Train_stacks_results_tuple=self.stacks_per_train_obj.stacks_operation_method(current_density)
        stacks_and_power_supply_consumption=Train_stacks_results_tuple[2]

        #BOP_balances(H2O_reacting_stacks,H2O_flow_stacks_inlet,H2O_flow_stacks_outlet,Temperature_H2O_outlet,O2_reacting_stacks,H2_reacting_stacks,Operating_Temperature_C,Cathode_pressure,Pressure_target_bar):
        bop_power_consumption_list=BOP_balances(
            Train_stacks_results_tuple[3],
            Train_stacks_results_tuple[4],
            Train_stacks_results_tuple[5],
            Train_stacks_results_tuple[9],
            Train_stacks_results_tuple[6],
            Train_stacks_results_tuple[7],
            self.operating_temperature_C,
            self.cathode_pressure,
            self.plant_pressure_target_bar)

        BOP_power_consumption=bop_power_consumption_list[2]
        train_power_consumption=stacks_and_power_supply_consumption+BOP_power_consumption
     
        return (train_power_consumption)

    def iterate_plant_setpoint_method(self, train_power_input: float) -> float:
        """Search for operating current density matching the train power input.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(log n) via binary search
        """
        self.operating_current_density=search_cd(
            self.calculate_plant_power_method,
            train_power_input)[0]

        return self.operating_current_density
    
    def hourly_operation_method(self, operation_time: int, hourly_operation_tuple: Tuple[Any, ...]) -> Dict[str, Any]:
        """Execute one hour of plant operation and log the state.

        Cyclomatic complexity: 3
        Algorithmic complexity: O(log n) dominated by CD search
        """
       
        # - Obtain data from operation data,
        plant_power_input=hourly_operation_tuple[3]
        
        train_power_input=plant_power_input/self.n_trains
        self.operating_current_density=self.iterate_plant_setpoint_method(train_power_input)
       
        # - Operate at the searched current density and save the results.
         
        # -- Electricity costs.  
        Train_stacks_results_tuple=self.stacks_per_train_obj.stacks_operation_method(self.operating_current_density)
        #print(Train_stacks_results_tuple)
        stacks_energy_consumption=Train_stacks_results_tuple[1]
        stacks_and_power_supply_consumption=Train_stacks_results_tuple[2]

        bop_power_consumption_list=BOP_balances(Train_stacks_results_tuple[3],
            Train_stacks_results_tuple[4],
            Train_stacks_results_tuple[5],
            Train_stacks_results_tuple[9],
            Train_stacks_results_tuple[6],
            Train_stacks_results_tuple[7],
            self.operating_temperature_C,
            self.cathode_pressure,
            self.plant_pressure_target_bar)

        BOP_power_consumption=bop_power_consumption_list[2]
        
        #train analysis
        train_energy_consumption=stacks_and_power_supply_consumption+BOP_power_consumption
        train_hydrogen_production=Train_stacks_results_tuple[11]
       
        if stacks_energy_consumption > 0:
            stack_efficiency = stacks_energy_consumption/train_hydrogen_production
        else:
            stack_efficiency = 0

        # Plant analysis
        plant_energy_consumption=train_energy_consumption*self.n_trains
        plant_hydrogen_production=train_hydrogen_production*self.n_trains

        if stacks_energy_consumption > 0:
            plant_efficiency = plant_energy_consumption/plant_hydrogen_production
        else:
            plant_efficiency = 0

        # Plant electricity cost.
        electricity_price_input=hourly_operation_tuple[4]
        Plant_electricity_cost=plant_energy_consumption*electricity_price_input

        # - Generating new state of the plant. 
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
            Plant_electricity_cost)
        
        self.operation_simulation_log.append(new_state)


        return new_state

