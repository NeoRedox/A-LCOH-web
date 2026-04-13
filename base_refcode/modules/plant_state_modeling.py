#Plant state modeling.
from typing import Optional, Any, Dict, Tuple, List

def plant_state_modeling_func(
            prev_state: Optional[Dict[str, Any]],
            operation_time: int,
            plant_power_consumption: float,
            operating_current_density: float,
            plant_hydrogen_production: float,
            hourly_operation_tuple: Tuple[Any, ...],
            stacks_per_train_obj: Any,
            Train_stacks_results_tuple: Tuple[Any, ...],
            bop_modeling_list: List[Any],
            stack_efficiency: float,
            plant_efficiency: float,
            Plant_electricity_cost: float,
            plant_time_interval_h: float = 1) -> Dict[str, Any]:
    """Build a record dict capturing plant state for one hour of operation.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    
    #Run plant on state.
    electrolysis_cell_obj=stacks_per_train_obj.electrolysis_cell_obj
    

    catalyst_obj=stacks_per_train_obj.electrolysis_cell_obj.catalyst_obj
    membrane_obj=stacks_per_train_obj.electrolysis_cell_obj.membrane_obj
    
    # - catalyst
    loading_mg_per_cm2=catalyst_obj.loading_mg_per_cm2
    exchange_current=catalyst_obj.exchange_current_method(catalyst_obj.operating_temperature_K)

    # - membrane
    membrane_thickness=membrane_obj.thickness_cm
    membrane_resistance=membrane_obj.membrane_resistance_method()

    # - Cell
    cell_HFR=electrolysis_cell_obj.Cell_HFR_method()
    Cell_voltage_result_list=electrolysis_cell_obj.Cell_voltage_method(operating_current_density)
    cell_voltage=Cell_voltage_result_list[0]
    Cell_voltage_HFR_free=Cell_voltage_result_list[1]
    Ohmic_loss=Cell_voltage_result_list[2]
    overpotential_in_anode=Cell_voltage_result_list[3]
    Voltage_losses=Cell_voltage_result_list[4]

    percentage_H2inO2_before_GRC,percentage_H2inO2_after_GRC=electrolysis_cell_obj.Recombination_method(operating_current_density)

    # - Train stacks
    stacks_energy_consumption=Train_stacks_results_tuple[0]*plant_time_interval_h
    stacks_and_power_supply_consumption=Train_stacks_results_tuple[2]*plant_time_interval_h
    power_supply_consumption=stacks_and_power_supply_consumption-stacks_energy_consumption
    train_bop_energy_consumption=bop_modeling_list[2]*plant_time_interval_h

    H2_reacting_stacks=Train_stacks_results_tuple[6]*plant_time_interval_h
    crossover_loss_stacks_kg=Train_stacks_results_tuple[10]*plant_time_interval_h
    net_H2_generation_stacks=Train_stacks_results_tuple[11]*plant_time_interval_h

    # - Plant level
    plant_hydrogen_production_kg=plant_hydrogen_production*plant_time_interval_h
    plant_energy_consumption_kWh=plant_power_consumption*plant_time_interval_h

    #Generate new state. 

    if prev_state is not None:
        previous_current_density = prev_state["Current density (A/cm2)"]
        previous_anode_overpotential = prev_state["Anode overpotential (V)"]
    else:
        previous_current_density = operating_current_density
        previous_anode_overpotential = overpotential_in_anode

    # - catalyst 
    catalyst_obj.loading_loss_method(plant_time_interval_h,operating_current_density,previous_current_density,previous_anode_overpotential)
    catalyst_obj.shutdown_degradation_method(operating_current_density,previous_current_density)
    catalyst_obj.contact_resistance_growth_method(operating_current_density,plant_time_interval_h)

    # - membrane
    membrane_obj.degrade_method(operating_current_density,plant_time_interval_h)

    #Full Plant operation log.
    record_dict={
        "Operation time (h)":operation_time,
        "Time of the day (h)":operation_time%24,
        "Month": hourly_operation_tuple[2],
        "Plant power input (kW)": hourly_operation_tuple[3],
        "Price of electricity ($USD/kWh)":hourly_operation_tuple[4],
        "Loading (mg/cm2)":loading_mg_per_cm2,
        "Exchange current (A/cm2)":exchange_current,
        "Membrane Thickness (cm)":membrane_thickness,
        "HFR of cell (ohm*cm2)":cell_HFR,
        "Current density (A/cm2)":operating_current_density,
        "Cell voltage (V)":cell_voltage,
        "HFR free cell voltage (V)": Cell_voltage_HFR_free,
        "Ohmic loss (V)":Ohmic_loss,
        "Anode overpotential (V)": overpotential_in_anode,
        "Voltage losses (V)": Voltage_losses,
        "Percentage of H2 in O2 before GRC": percentage_H2inO2_before_GRC,
        "Percentage of H2 in O2 after GRC": percentage_H2inO2_after_GRC,
        "Stacks energy consumption per train (kWh)":stacks_energy_consumption,
        "Power supply consumption per train (kWh)":power_supply_consumption,
        "Pump power per train (kW)": bop_modeling_list[1]["Pump power per train (kW)"],
        "Main cooler power per train (kW)":bop_modeling_list[1]["Main cooler power per train (kW)"],
        "Compression power per train (kW)":bop_modeling_list[1]["Compression power per train (kW)"],
        "Compression cooling power (kW)":bop_modeling_list[1]["Compression cooling power (kW)"],
        "BOP energy and mass balances":bop_modeling_list[0],
        "BOP power consumption per train (kWh)":train_bop_energy_consumption,
        "H2 generated per train (kg)":H2_reacting_stacks,
        "Crossover loss per train (kg)":crossover_loss_stacks_kg,
        "Net hydrogen production per train (kg)" :net_H2_generation_stacks,
        "Stack efficiency (kWh/kg H2)": stack_efficiency,
        "Plant H2 generation (kg H2)":plant_hydrogen_production_kg,
        "Plant energy consumption (kWh)":plant_energy_consumption_kWh,
        "Plant efficiency (kWh/kg H2)":plant_efficiency,
        "Plant electricity cost ($USD)":Plant_electricity_cost
    }

    return record_dict