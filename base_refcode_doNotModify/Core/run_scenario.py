# core/run_scenario.py
import sys
import os

# Ensure the root directory is in the Python path so it can find 'modules'
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.stage_0_session_generation import create_scenario_folders
from modules.stage_1_power_profile import stage_1_power_profile
from modules.stage_2_cell_design import stage_2_cell_design
from modules.stage_3_plant_design import stage_3_plant_design
from modules.stage_4_capex import stage_4_capex
from modules.stage_5_LCOH_scenario import stage_5_LCOH_scenario
from modules.stage_6_results_storage import stage_6_results_storage

from datetime import date
import pandas as pd
import json

API_input={"stage_0_session":{
    "session_id": "Designer"},

"stage_1_power_profile":{
    "used_power_profile":"Customized",
    "power_profile_path": "./sessions/Designer/Santa_Barbara_PV_3500kW_June.csv",
    },
"stage_2_cell_design":{"initial_loading_mg_per_cm2": 2,
    "operating_temperature_C": 80,
    "membrane_name": "Gore 80",
    "catalyst_name": "Iridium",
    "add_recombination_catalyst": "Yes",
    "cathode_pressure_bar": 30
    },
"stage_3_plant_design":{"electrode_area_cm2":1000,
    "n_cells_per_stack":80,
    "n_stacks_per_train":10,
    "n_trains":1,
    "plant_pressure_target_bar":100
    },

"stage_4_capex":None,

"stage_5_LCOH_scenario":{
    "electrolyzer_lifetime_years":25,
    "stack_replacement_downtime_h":48,
    "selling_price_hydrogen_USD_per_kg":15,
    "discount_rate":0.08,
    "efficiency_degradation_percentage_of_EOL":0.1}
}


def run_scenario(API_input:dict):

    # Base LCOH path (detect dynamically)
    A_LCOH_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    
    # 0 Create session + scenario folders
    paths = create_scenario_folders(A_LCOH_path,session_id=API_input["stage_0_session"]["session_id"])
    
    scenario_json = {
        "stage_0_session": {
            "session_id": paths["session_id"],
            "scenario_id": paths["scenario_id"],
            "created_at": date.today().isoformat(),
            "status": "running"
        }}

    # - stage 1 Power Profile 
    stage_1_results=stage_1_power_profile(API_input["stage_1_power_profile"])

    scenario_json["stage_1_power_profile"] = stage_1_results
    csv_path=os.path.join(paths['scenario_folder'], "power_profile.csv")
    Operation_df=pd.DataFrame(stage_1_results["operation_data"])
    

    # - stage 2 cell design
    stage_2_results = stage_2_cell_design(A_LCOH_path,
        API_input["stage_2_cell_design"]["operating_temperature_C"],
        API_input["stage_2_cell_design"]["membrane_name"],
        API_input["stage_2_cell_design"]["catalyst_name"],
        API_input["stage_2_cell_design"]["initial_loading_mg_per_cm2"],
        API_input["stage_2_cell_design"]["cathode_pressure_bar"],
        API_input["stage_2_cell_design"]["add_recombination_catalyst"]
        )

    scenario_json["stage_2_cell_design"] = stage_2_results["output"]
    csv_path=os.path.join(paths['scenario_folder'], "Polarization_curve.csv")
    Polarization_df=pd.DataFrame(stage_2_results["output"]["polarization_curve"])
    
    csv_path=os.path.join(paths['scenario_folder'], "crossover_curve.csv")
    Crossover_df=pd.DataFrame(stage_2_results["output"]["crossover_curve"])
    

    # - stage 3 Plant design
    stage_3_results = stage_3_plant_design(
        API_input["stage_3_plant_design"],
        stage_1_results,
        stage_2_results["objects"]["electrolysis_cell_obj"])

    scenario_json["stage_3_plant_design"] = stage_3_results["accumulated_data"]
    csv_path=os.path.join(paths['scenario_folder'], "Modeling_data.csv")
    Model_df=pd.DataFrame(stage_3_results["Model_data"])
    Model_df.to_csv(csv_path, index=False)

    # - Stage 4 Plant design. 
    stage_4_results = stage_4_capex(
        A_LCOH_path,
        stage_3_results["plant_operation_obj"],
        stage_1_results["max_power_kw"])

    scenario_json["stage_4_capex"] =  stage_4_results

    # - stage 5 LCOH scenario. 
    stage_5_results=stage_5_LCOH_scenario(
        stage_3_results["plant_operation_obj"],
        stage_3_results["BOL_yearly_hydrogen_production"],
        stage_4_results,
        stage_1_results["operation_data"],
        stage_1_results["representative_length_h"],
        API_input["stage_5_LCOH_scenario"]["electrolyzer_lifetime_years"],
        API_input["stage_5_LCOH_scenario"]["stack_replacement_downtime_h"],
        API_input["stage_5_LCOH_scenario"]["selling_price_hydrogen_USD_per_kg"],
        API_input["stage_5_LCOH_scenario"]["discount_rate"],
        API_input["stage_5_LCOH_scenario"]["efficiency_degradation_percentage_of_EOL"])
    
    scenario_json["stage_5_LCOH_scenario"] =  stage_5_results["Model_data"]
    Model_df=pd.DataFrame(stage_5_results["Model_data"])
    LCOH_df=pd.DataFrame(stage_5_results["LCOH_calculation"]["LCOH_data"])
    
    # - stage 6 results. 
    stage_6_results=stage_6_results_storage(
        paths['scenario_folder'],
        API_input,
        scenario_json,
        Operation_df,
        Polarization_df,
        Crossover_df,
        stage_4_results,
        Model_df,
        LCOH_df)

    
    # Save final scenario outputs
    output_path = os.path.join(paths['scenario_folder'], "scenario_results.json")

    with open(output_path, 'w') as f:
        json.dump(scenario_json, f, indent=4)
    
    print(f"Scenario completed! Results saved to {output_path}")

if __name__ == "__main__":
    run_scenario(API_input)
