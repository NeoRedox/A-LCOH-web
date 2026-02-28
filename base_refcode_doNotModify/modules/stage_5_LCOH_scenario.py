from modules.yearly_operation import yearly_balances
from modules.economics import economics

def stage_5_LCOH_scenario(
    plant_obj,
    BOL_yearly_hydrogen_production,
    capex_dict_result,
    Operation_data_tuples_list,
    operation_data_length_h,
    electrolyzer_lifetime_years=25,
    stack_replacement_downtime_h=48,    
    selling_price_hydrogen_USD_per_kg=10,
    discount_rate=0.08,
    efficiency_degradation_percentage_of_EOL=0.1):

    Membrane_EOL_percentage_degradation=0.3
    degradation_chosed_hour=12

    BOL_efficiency_at_h=float(plant_obj.operation_simulation_log[degradation_chosed_hour]["Stack efficiency (kWh/kg H2)"])
    EOL_membrane_thickness=Membrane_EOL_percentage_degradation*plant_obj.stacks_per_train_obj.electrolysis_cell_obj.membrane_obj.initial_thickness_cm
    operation_time=24

    efficiency_on_chosen_hour=BOL_efficiency_at_h
    while efficiency_on_chosen_hour> (1-efficiency_degradation_percentage_of_EOL)*BOL_efficiency_at_h:

        print(operation_time)
        latest_operation_time_at_chosen_hour=(int((operation_time)/24)-1)*24+degradation_chosed_hour
        efficiency_on_chosen_hour=plant_obj.operation_simulation_log[latest_operation_time_at_chosen_hour]["Stack efficiency (kWh/kg H2)"] 
        plant_obj.hourly_operation_method(operation_time,Operation_data_tuples_list[operation_time%operation_data_length_h])
        operation_time=operation_time+1
    
        if operation_time> 10000:
            break
    
    yearly_balances_df=yearly_balances(
        plant_obj.operation_simulation_log,
        capex_dict_result,
        stack_replacement_downtime_h,
        electrolyzer_lifetime_years)
    
    operation_and_maintenance_cost_USD_per_year=capex_dict_result["Operation_and_maintenance_cost"]["Operation_and_maintenance_cost_USD_per_year"]
    
    LCOH_calculation=economics(
        yearly_balances_df,
        BOL_yearly_hydrogen_production,
        discount_rate,
        electrolyzer_lifetime_years,
        operation_and_maintenance_cost_USD_per_year,
        selling_price_hydrogen_USD_per_kg,
        capex_dict_result["Plant_installed_cost"]["Electrolyzer_total_capex"])



    #print("EOL at",plant_obj.operation_simulation_log[operation_time]["Operation time (h)"])    
    return {
        "Model_data":plant_obj.operation_simulation_log,
        "LCOH_calculation":LCOH_calculation}