from modules.objects.Train_stacks import Train_stacks
from modules.objects.Plant_operation import Plant_operation

def stage_3_plant_design(inputs,stage_1_results,electrolysis_cell_obj):


    area_of_electrode=inputs["electrode_area_cm2"]
    n_cells_per_stack=inputs["n_cells_per_stack"]
    n_stacks_per_train=inputs["n_stacks_per_train"]
    n_trains=inputs["n_trains"]
    plant_pressure_target_bar=inputs["plant_pressure_target_bar"]

    #instance stack obj and plant
    stacks_per_train_obj=Train_stacks(electrolysis_cell_obj, area_of_electrode,n_cells_per_stack,n_stacks_per_train)
    catalyst_obj=electrolysis_cell_obj.catalyst_obj
    membrane_obj=electrolysis_cell_obj.membrane_obj
    plant_operation_obj=Plant_operation(stacks_per_train_obj,n_trains,plant_pressure_target_bar)

    #stacks_obj has the method of stacks_operation(current_density_iteration) --> stacks_power_consumption

    #Operate 24 hour function to determine daily performance
    representative_length_h=stage_1_results["representative_length_h"]
    operation_data_list=stage_1_results["operation_data"]

    for operation_time in range(0,24):

        #Logic of Operation_df_dict

        plant_operation_obj.hourly_operation_method(operation_time,operation_data_list[operation_time])

    BOL_list_of_dict=plant_operation_obj.operation_simulation_log

    accumulated_energy = 0
    accumulated_hydrogen = 0
    accumulated_cost = 0

    for record in BOL_list_of_dict:
        accumulated_energy += record["Plant energy consumption (kWh)"]
        accumulated_hydrogen += record["Plant H2 generation (kg H2)"]
        accumulated_cost += record["Plant electricity cost ($USD)"]

        record["Accumulated energy consumption (kWh)"] = accumulated_energy
        record["Accumulated hydrogen generation (kg H2)"] = accumulated_hydrogen
        record["Accumulated electricity cost ($USD)"] = accumulated_cost

    BOL_yearly_hydrogen_production=BOL_list_of_dict[-1]["Accumulated electricity cost ($USD)"]*365
  
    return {
        "Model_data":plant_operation_obj.operation_simulation_log,
        "accumulated_data":BOL_list_of_dict,
        "BOL_yearly_hydrogen_production":BOL_yearly_hydrogen_production,
        "plant_operation_obj":plant_operation_obj}
