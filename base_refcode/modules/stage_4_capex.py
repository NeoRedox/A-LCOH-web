#Capex preset values.
import os
import pandas as pd
import numpy as np
from typing import Optional, Dict, Any

def stage_4_capex(
        A_LCOH_path: str,
        Plant_obj: Any,
        plant_max_capacity_input_kW: float,
        MEA_upfront_cost_per_cm2: Optional[float] = None,
        MEA_replacement_cost_per_cm2: Optional[float] = None,
        Installed_Electrolyzer_CAPEX_cost_kW: Optional[float] = None,
        operation_and_maintenance_per_kW: Optional[float] = None
) -> Dict[str, Dict[str, Any]]:
    """Calculate CAPEX breakdown for the electrolyzer plant.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(n) where n is rows in cost CSV files
    """

    #Default values. 
  
    #1) Catalyst costs.
 
    catalyst_name=Plant_obj.stacks_per_train_obj.electrolysis_cell_obj.catalyst_obj.name
    catalyst_cost_library_path=os.path.join(A_LCOH_path,"Model Database Input","CAPEX library","Catalyst cost library",f"{catalyst_name} Cost Library.csv")

    catcost_df=pd.read_csv(catalyst_cost_library_path)
    catcost_df=catcost_df.round(3)

    cost_by_gram_of_cat=float(catcost_df.loc[(catcost_df["Cost name"]=="Total"),"Cost by gram of catalyst ($USD/g)"].iloc[0])
    catalyst_markup=1.3
    initial_loading=Plant_obj.stacks_per_train_obj.electrolysis_cell_obj.catalyst_obj.initial_loading

    cost_by_cm2_of_cat=round(cost_by_gram_of_cat/1000*initial_loading,4)

    recycling_fraction=float(catcost_df["Recycling (-)"].iloc[0])
    catalyst_price_cm2=round(cost_by_cm2_of_cat*catalyst_markup,3)
    catalyst_price_recycled_cm2=round(cost_by_cm2_of_cat*catalyst_markup*(1-recycling_fraction),3)
    recycling_cost_difference_cm2=round(catalyst_price_cm2*(recycling_fraction),3)

    n_trains=Plant_obj.n_trains
    n_stacks_per_train=Plant_obj.stacks_per_train_obj.n_stacks_per_train
    n_cells_per_stack=Plant_obj.stacks_per_train_obj.n_cells_per_stack
    area_of_electrode=Plant_obj.stacks_per_train_obj.area_of_electrode
    total_electrode_area=Plant_obj.total_electrode_area
    
    #Total Mass.
    OER_used_catalyst_material=round(initial_loading*total_electrode_area/1000,2)
    catalyst_makeup=round(OER_used_catalyst_material*(1-recycling_fraction),2)
    catalyst_amount_per_kW=round(OER_used_catalyst_material/plant_max_capacity_input_kW,2)
    catalyst_amount_per_stack=round(OER_used_catalyst_material/n_stacks_per_train/n_trains,2)

    #2) Stack replacement cost with the inputted catalyst.
    stack_costs_path=os.path.join(A_LCOH_path,"Model Database Input","CAPEX library","Stack cost library","Stack Active Materials Costs.csv")
    stackcost_df=pd.read_csv(stack_costs_path)
    stackcost_df.loc[(stackcost_df["Element"]=="Anode Catalyst"),"Cost by Unit (USD/unit)"]=catalyst_price_cm2
    stackcost_df.loc[(stackcost_df["Element"]=="Anode Catalyst"),"Cost by Electrode area (USD/cm2)"]=catalyst_price_cm2

    cost_of_diffuser_cm2=float(stackcost_df.loc[(stackcost_df["Element"]=="Diffuser"),"Cost by Electrode area (USD/cm2)"].iloc[0])
    defender_loading=0.1

    if catalyst_name in ["Defended Iridium","Defended iridium","Defender Iridium"]:
        searles_loading=defender_loading
        defender_markup=1.3
        amplifier_cost_path=os.path.join(A_LCOH_path,"Model Database Input","CAPEX library","Catalyst cost library","Amplifier Cost Library.csv")
        searlescatcost_df=pd.read_csv(amplifier_cost_path)
        cost_by_gram_of_searles=float(searlescatcost_df.loc[(searlescatcost_df["Cost name"]=="Total"),"Cost by gram of catalyst (USD/g)"].iloc[0])
        cost_by_cm2_of_cat=round(cost_by_gram_of_searles/1000*searles_loading,4)
        cost_diffuser_and_Searles=cost_of_diffuser_cm2+cost_by_cm2_of_cat
        cost_defender=defender_markup*cost_diffuser_and_Searles
        stackcost_df.loc[(stackcost_df["Element"]=="Diffuser"),"Cost by Electrode area (USD/cm2)"]=cost_defender

    stackcost_df['Cost per stack (USD)']=stackcost_df["Cost by Electrode area (USD/cm2)"]*area_of_electrode* n_cells_per_stack
    stackcost_df['Cost per stack (USD)']=stackcost_df['Cost per stack (USD)'].round(0)

    stackcost_df.loc['Total']=stackcost_df.sum(numeric_only=True)
    stackcost_df.loc['Total', "Element"]="Total"
    stackcost_df.loc['Total', "Evaluating case value"]=np.nan
    stackcost_df.loc['Total', "Evaluating case unit"]=np.nan
    stackcost_df.loc['Total', "Evaluating Price (USD)"]=np.nan
    stackcost_df.loc['Total', "Cost by Unit (USD/unit)"]=np.nan
    stackcost_df.loc['Total', "Manufacture efficiency (-)"]=np.nan
    stackcost_df.loc['Total', "Ratio from Unit to electrode area (Unit/cm2)"]=np.nan

    stackcost_df=stackcost_df.round(3)

    cost_of_diffuser_cm2=round(float(stackcost_df.loc[(stackcost_df["Element"]=="Diffuser"),"Cost by Electrode area (USD/cm2)"].iloc[0]),3)

    #3) Balance of stack.

    balance_of_stack_path=os.path.join(A_LCOH_path,"Model Database Input","CAPEX library","Stack cost library","Balance of Stack.csv")
    balance_of_stack_df=pd.read_csv(balance_of_stack_path)
    balance_of_stack_df["Cost per stack (USD)"]=balance_of_stack_df["Cost per electrode area on stack (USD/cm2)"]*area_of_electrode*n_cells_per_stack
    balance_of_stack_df.loc[balance_of_stack_df.index[3], "Cost per stack (USD)"]=balance_of_stack_df.loc[balance_of_stack_df.index[3], "Cost per stack (USD)"]*n_cells_per_stack
    balance_of_stack_df.loc[balance_of_stack_df.index[4], "Cost per stack (USD)"]=balance_of_stack_df.loc[balance_of_stack_df.index[4], "Cost per stack (USD)"]*n_cells_per_stack
    balance_of_stack_df=balance_of_stack_df.round(2)
    balance_of_stack_df.loc["Total"]=balance_of_stack_df.sum(numeric_only=True)
    balance_of_stack_cost_stack=balance_of_stack_df.loc["Total","Cost per stack (USD)"]
    balance_of_stack_cost_kW=round(balance_of_stack_cost_stack/(plant_max_capacity_input_kW/(n_trains*n_stacks_per_train)),3)
    cost_of_balance_of_stacks=balance_of_stack_cost_stack*n_stacks_per_train*n_trains

    #Calculations

    upfront_electroactive_material_cost_per_stack=int(stackcost_df.loc['Total','Cost per stack (USD)'])
    upfront_electroactive_material_cost_per_cm2=float(stackcost_df.loc[(stackcost_df["Element"]=="Total"),"Cost by Electrode area (USD/cm2)"].iloc[0])
    upfront_electroactive_material_cost_in_plant=int(upfront_electroactive_material_cost_per_stack*n_stacks_per_train*n_trains)

    electroactive_material_replacement_cost_per_cm2=float(round(upfront_electroactive_material_cost_per_cm2-recycling_cost_difference_cm2,4))
    electroactive_material_replacement_cost_per_stack=int(electroactive_material_replacement_cost_per_cm2*area_of_electrode*n_cells_per_stack)
    electroactive_material_replacement_cost_per_kW=round(electroactive_material_replacement_cost_per_stack/(plant_max_capacity_input_kW*Plant_obj.stacks_per_train_obj.Power_supply_efficiency/n_stacks_per_train/n_trains),3)
    electroactive_material_replacement_cost_in_plant=electroactive_material_replacement_cost_per_stack*n_stacks_per_train*n_trains

    complete_stack_cost=int(balance_of_stack_cost_stack+upfront_electroactive_material_cost_per_stack)
    complete_stack_cost_per_kw=int((complete_stack_cost)/(plant_max_capacity_input_kW*Plant_obj.stacks_per_train_obj.Power_supply_efficiency/n_stacks_per_train/n_trains))
    
    #3) BOP costs. 
    bopcost_path=os.path.join(A_LCOH_path,"Model Database Input","CAPEX library","BOP library","Balance of Plant details kW.csv")
    bopcost_df=pd.read_csv(bopcost_path)
    bopcost_df["Total Cost"]=bopcost_df["Cost per power (USD/kW)"]*plant_max_capacity_input_kW

    bopcost=int(bopcost_df.loc[(bopcost_df["BOP Division"]=="Total"),"Total Cost"].iloc[0])
    bopcost_per_kW=round(bopcost/(plant_max_capacity_input_kW),3)
    system_cost=bopcost+complete_stack_cost*n_stacks_per_train*n_trains
    system_cost_kW=round(system_cost/(plant_max_capacity_input_kW),3)

    #4) Plant installation costs.

    Capex_df=pd.DataFrame()
    BOP_labor_factor=0
    bopcost_and_labor=(bopcost+cost_of_balance_of_stacks)*(1+BOP_labor_factor)
    Capex_df.loc[0,"BOP cost and labor"]=bopcost_and_labor
    Installation_factor=0.12
    Installation_cost=bopcost_and_labor*Installation_factor
    Site_preparation_factor=0.02
    Site_preparation_cost=(bopcost_and_labor+Installation_cost)*Site_preparation_factor
    permitting_factor=0.15
    permitting_cost=permitting_factor*(bopcost_and_labor+Installation_cost)
    contingency_factor=0.15
    contingency_cost=contingency_factor*(bopcost_and_labor+Installation_cost)
    Engineering_factor=0.1
    Engineering_cost=Engineering_factor*(bopcost_and_labor+Installation_cost)

    Electrolyzer_total_capex=round(bopcost_and_labor+Installation_cost+Site_preparation_cost+permitting_cost+contingency_cost+Engineering_cost,0)

    #Adding the costs to the table.
    Capex_df.loc[0,"Installing cost"]=Installation_cost
    Capex_df.loc[0,"Site preparation"]=Site_preparation_cost
    Capex_df.loc[0,"Permitting"]=permitting_cost
    Capex_df.loc[0,"Contingency"]=contingency_cost
    Capex_df.loc[0,"Engineering"]=Engineering_cost
    Capex_df.loc[0,"Total Capex"]=Electrolyzer_total_capex


    Installed_Electrolyzer_CAPEX_cost_kW_calc=round(Electrolyzer_total_capex/plant_max_capacity_input_kW,1)
    Electrolyzer_total_upfront_costs=Electrolyzer_total_capex+upfront_electroactive_material_cost_in_plant
    Electrolyzer_upfront_costs_per_kW=round(Electrolyzer_total_upfront_costs/plant_max_capacity_input_kW,3)

    #Operation and maintenance
    operation_and_maintenance_per_kW_calc=float(30*(plant_max_capacity_input_kW/10)**(-0.05))
    if operation_and_maintenance_per_kW is not None:
        operation_and_maintenance_per_kW_calc = operation_and_maintenance_per_kW

    operation_and_maintenance_cost_USD_per_year=operation_and_maintenance_per_kW_calc*plant_max_capacity_input_kW

    capex_dict_result={
        "MEA_upfront_costs":{
            "MEA_upfront_cost_per_cm2":upfront_electroactive_material_cost_per_cm2,
            "total_electrode_area":total_electrode_area,
            "MEA_upfront_cost_in_plant":upfront_electroactive_material_cost_in_plant},
        
        "MEA_replacement_costs":{
            "MEA_replacement_cost_per_cm2":electroactive_material_replacement_cost_per_cm2,
            "total_electrode_area":total_electrode_area,
            "MEA_replacement_cost":electroactive_material_replacement_cost_in_plant},

        "Stack_cost_reference":{
            "complete_stack_cost_per_kW":complete_stack_cost_per_kw,
            "nominal_stack_consumption_kW":plant_max_capacity_input_kW/n_trains/n_stacks_per_train,
            "complete_stack_cost":complete_stack_cost},
        
        "BOP_cost_reference":{
            "system_cost_kW":system_cost_kW,
            "Plant_capacity_kW":plant_max_capacity_input_kW,
            "Plant_system_cost":system_cost_kW*plant_max_capacity_input_kW},
        
        "Plant_installed_cost":{
            "Installed_Electrolyzer_CAPEX_cost_kW":Installed_Electrolyzer_CAPEX_cost_kW_calc,
            "Plant_capacity_kW":plant_max_capacity_input_kW,
            "Electrolyzer_total_capex":Electrolyzer_total_capex},
        
        "Operation_and_maintenance_cost":{
            "operation_and_maintenance_per_kW":operation_and_maintenance_per_kW_calc,
            "Plant_capacity_kW":plant_max_capacity_input_kW,
            "Operation_and_maintenance_cost_USD_per_year":operation_and_maintenance_cost_USD_per_year}   
            }

    if MEA_upfront_cost_per_cm2 is not None:
        capex_dict_result["MEA_upfront_costs"]["MEA_upfront_cost_per_cm2"] = MEA_upfront_cost_per_cm2
        capex_dict_result["MEA_upfront_costs"]["MEA_upfront_cost_in_plant"] = MEA_upfront_cost_per_cm2 * total_electrode_area

    if MEA_replacement_cost_per_cm2 is not None:
        capex_dict_result["MEA_replacement_costs"]["MEA_replacement_cost_per_cm2"] = MEA_replacement_cost_per_cm2
        capex_dict_result["MEA_replacement_costs"]["MEA_replacement_cost"] = MEA_replacement_cost_per_cm2 * total_electrode_area

    if Installed_Electrolyzer_CAPEX_cost_kW is not None:
        capex_dict_result["Plant_installed_cost"]["Installed_Electrolyzer_CAPEX_cost_kW"] = Installed_Electrolyzer_CAPEX_cost_kW
        capex_dict_result["Plant_installed_cost"]["Electrolyzer_total_capex"] = Installed_Electrolyzer_CAPEX_cost_kW * plant_max_capacity_input_kW

    return capex_dict_result
