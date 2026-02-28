#yearly balances
import numpy as np
import pandas as pd

def yearly_balances(
    record_log,
    capex_dict_result,
    stack_replacement_downtime_h=2*7*24,
    electrolyzer_lifetime_years=25,
    ):

    #Reposition cost
    electrolyzer_lifetime_hours=electrolyzer_lifetime_years*365*24 #hours.
    MEA_upfront_cost_in_plant=capex_dict_result["MEA_upfront_costs"]["MEA_upfront_cost_in_plant"]
    MEA_replacement_cost=capex_dict_result["MEA_replacement_costs"]["MEA_replacement_cost"]

    #Downtime cost
    Downtime_cost_kg=5 #$USD/kg
    Average_kg_H2_produced_yearly_list=[]

    for H2_prod in record_log:
        Average_kg_H2_produced_yearly_list.append(H2_prod["Plant H2 generation (kg H2)"])

    Average_kg_H2_produced_hourly=sum(Average_kg_H2_produced_yearly_list)/(record_log[-1]["Operation time (h)"])
    Downtime_indirect_cost=Average_kg_H2_produced_hourly*stack_replacement_downtime_h*Downtime_cost_kg

    #Creating the lists that will store the yearly values.
    Electricity_consumption_yearly_value_list=[]
    H2prod_yearly_value_list=[]
    Electricitycost_yearly_value_list=[]
    repositioncost_yearly_value_list=[]

    #Making the lifetime loop.

    stack_EOL_time=record_log[-1]["Operation time (h)"]

    #Inputting the accumulated value numbers.
    electricity_consumption_hourly_value_accumulated=0
    electricitycost_hourly_value_accumulated=0
    H2prod_hourly_value_accumulated=0
    reposition_cost_accumulated=0

    for hours in range(0,electrolyzer_lifetime_hours+2):
        
        cycle_time=hours%(stack_EOL_time+stack_replacement_downtime_h)

        #Stack cost.
        
        if cycle_time==0:
            if hours==0:
                reposition_cost_accumulated=reposition_cost_accumulated+MEA_upfront_cost_in_plant
            else:
                reposition_cost_accumulated=reposition_cost_accumulated+MEA_replacement_cost+Downtime_indirect_cost
            
        elif (cycle_time<=stack_EOL_time-1):
            
            #Electricity.
            electricity_consumption_hourly_value=record_log[cycle_time]["Plant energy consumption (kWh)"]
            electricity_consumption_hourly_value_accumulated=electricity_consumption_hourly_value_accumulated+electricity_consumption_hourly_value
            
            electricitycost_hourly_value=record_log[cycle_time]["Plant electricity cost ($USD)"]
            electricitycost_hourly_value_accumulated=electricitycost_hourly_value_accumulated+electricitycost_hourly_value
        
            #H2 production.
            H2prod_hourly_value=record_log[cycle_time]["Plant H2 generation (kg H2)"]
            H2prod_hourly_value_accumulated=H2prod_hourly_value_accumulated+H2prod_hourly_value
            
        elif cycle_time>=stack_EOL_time:
            
            #Electricity.
            electricitycost_hourly_value=0
            electricitycost_hourly_value_accumulated=electricitycost_hourly_value_accumulated+electricitycost_hourly_value
            
            electricity_consumption_hourly_value=0
            electricity_consumption_hourly_value_accumulated=electricity_consumption_hourly_value_accumulated+electricity_consumption_hourly_value
            
            #H2 production.
            H2prod_hourly_value=0
            H2prod_hourly_value_accumulated=H2prod_hourly_value_accumulated+H2prod_hourly_value
            
        if hours%(24*365)==0 and hours!=0:
        
            #Saving the accumulated values.
            Electricitycost_yearly_value_list.append(electricitycost_hourly_value_accumulated)
            Electricity_consumption_yearly_value_list.append(electricity_consumption_hourly_value_accumulated)
            H2prod_yearly_value_list.append(H2prod_hourly_value_accumulated)
            repositioncost_yearly_value_list.append(reposition_cost_accumulated)
            
            #Resetting the accumulated values.
            electricitycost_hourly_value_accumulated=0
            electricity_consumption_hourly_value_accumulated=0
            H2prod_hourly_value_accumulated=0
            reposition_cost_accumulated=0
        
        else:
            continue

    #changing H2prod from Nmols to kg.
    H2prod_yearly_value_list_kg=H2prod_yearly_value_list
    project_year_list=np.arange(0,electrolyzer_lifetime_years,1)

    LCOH_dict={
        "Project time (years)":project_year_list,
        "Electricity consumption (kWh)":Electricity_consumption_yearly_value_list,
        "Electricity cost ($USD)":Electricitycost_yearly_value_list, 
        "Stack replacement cost ($USD)":repositioncost_yearly_value_list, 
        "Amount of hydrogen produced (kg)":H2prod_yearly_value_list_kg }

    yearly_balances_df=pd.DataFrame(LCOH_dict)
    #print(yearly_balances_df)

    return yearly_balances_df
