import os
def stage_6_results_storage(
    session_path,
    API_input,
    scenario_json,
    Operation_df,
    Polarization_df,
    Crossover_df,
    stage_4_results,
    Model_df,
    LCOH_df,
    save_to_csv=True):

    scenario_json["Input_JSON"]=API_input
    
    if save_to_csv:
        Model_csv_path=os.path.join(session_path,"modeling_data.csv")
        Model_df.to_csv(Model_csv_path)
        LCOH_csv_path=os.path.join(session_path,"LCOH_evaluation.csv")
        LCOH_df.to_csv(LCOH_csv_path)