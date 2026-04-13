#Stacks.
from typing import NamedTuple

from modules.BOP_energy_and_mass_balances import BOP_balances
from modules.BOP_functions import heat_generation_per_stack,hydrodynamic_flow_requirement_per_stack


class StackOperationResult(NamedTuple):
    """Result of stacks_operation_method calculation.

    Cyclomatic complexity: 0 (data class)
    Algorithmic complexity: O(1)
    """
    stacks_power_kw: float
    psu_power_kw: float
    stacks_and_psu_power_kw: float
    h2o_reacting_kg_h: float
    h2o_flow_inlet_kg_h: float
    h2o_flow_outlet_kg_h: float
    h2_reacting_kg_h: float
    o2_reacting_kg_h: float
    train_released_heat_kj_h: float
    temperature_outlet_c: float
    crossover_loss_kg_h: float
    net_h2_kg_h: float
    pct_h2_before_grc: float
    pct_h2_after_grc: float

class Train_stacks:
    def __init__(self,electrolysis_cell_obj, area_of_electrode,n_cells_per_stack,n_stacks_per_train,Power_supply_efficiency=0.95):
        self.electrolysis_cell_obj=electrolysis_cell_obj
        self.area_of_electrode=area_of_electrode
        self.n_cells_per_stack=n_cells_per_stack
        self.n_stacks_per_train=n_stacks_per_train
        self.operating_temperature_C=electrolysis_cell_obj.operating_temperature_C
        self.cathode_pressure=electrolysis_cell_obj.cathode_pressure
        self.Power_supply_efficiency=Power_supply_efficiency
        
    def stacks_operation_method(self,current_density_iteration):
        #print(current_density_iteration)
        H2_molecular_weight=2 #g/mol
        H2O_molecular_weight=18 #gr/mol
        Faraday_constant=96485 #C/mol
        O2_molecular_weight=32 #gr/mol

        #Stacks power
        cell_voltage_result_list = self.electrolysis_cell_obj.Cell_voltage_method(current_density_iteration)
        stacks_power_consumption=cell_voltage_result_list[0]*self.area_of_electrode*self.n_cells_per_stack*self.n_stacks_per_train*current_density_iteration/1000 #kW
        power_supply_power_consumption=stacks_power_consumption*(1-self.Power_supply_efficiency)
        stacks_and_power_supply_consumption=stacks_power_consumption+power_supply_power_consumption

        #Stacks Generation
        H2O_reacting_cell=current_density_iteration*self.area_of_electrode*H2O_molecular_weight/(2*Faraday_constant)*3.6 #kg/h
        H2_reacting_cell=current_density_iteration*self.area_of_electrode*H2_molecular_weight/(2*Faraday_constant)*3.6
        O2_reacting_cell=current_density_iteration*self.area_of_electrode*O2_molecular_weight/(4*Faraday_constant)*3.6 #kg/h

        H2O_reacting_stacks=H2O_reacting_cell*self.n_cells_per_stack*self.n_stacks_per_train
        H2_reacting_stacks=H2_reacting_cell*self.n_cells_per_stack*self.n_stacks_per_train
        O2_reacting_stacks=O2_reacting_cell*self.n_cells_per_stack*self.n_stacks_per_train

        #Stack heat generation.
        Voltage_losses=cell_voltage_result_list[1]
        Heat_generation_result_list=heat_generation_per_stack(current_density_iteration, Voltage_losses,self.n_cells_per_stack,self.area_of_electrode,self.operating_temperature_C)
        H2O_flow_stack_inlet=Heat_generation_result_list[0]
        H2O_flow_stack_outlet=Heat_generation_result_list[1]
        stack_released_heat=Heat_generation_result_list[2]
        flow_vs_consumed_ratio=Heat_generation_result_list[3]
        Temperature_H2O_outlet=Heat_generation_result_list[4]

        train_released_heat=stack_released_heat*self.n_stacks_per_train

        #Check if stack water inlet complies with hydrodinamics.
        Hydrodinamics_generation_result_list=hydrodynamic_flow_requirement_per_stack(current_density_iteration,
        self.n_cells_per_stack,
        self.area_of_electrode,
        H2O_flow_stack_inlet,
        self.operating_temperature_C)

        H2O_flow_stack_inlet=Hydrodinamics_generation_result_list[1]
        H2O_flow_stacks_inlet=H2O_flow_stack_inlet*self.n_stacks_per_train
        H2O_flow_stacks_outlet=H2O_flow_stack_outlet*self.n_stacks_per_train
        H2O_superficial_velocity=Hydrodinamics_generation_result_list[3]
        O2_superficial_velocity=Hydrodinamics_generation_result_list[4]

        #Net hydrogen production.
        crossover_method_result=self.electrolysis_cell_obj.H2_crossover_method(current_density_iteration)
        crossover_flux_stacks_mmol_per_m2s=crossover_method_result[0] #mmol/m2/s
        crossover_loss_stacks_kg_per_h=crossover_flux_stacks_mmol_per_m2s/10000/1000*3600*H2_molecular_weight/1000*self.area_of_electrode*self.n_cells_per_stack*self.n_stacks_per_train

        percentage_H2inO2_before_GRC,percentage_H2inO2_after_GRC=self.electrolysis_cell_obj.Recombination_method(current_density_iteration)
        net_H2_generation_stacks=H2_reacting_stacks-crossover_loss_stacks_kg_per_h

        stack_operation_result_tuple = StackOperationResult(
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
            percentage_H2inO2_after_GRC
        )
        #print(stack_operation_result_tuple)
        return stack_operation_result_tuple

