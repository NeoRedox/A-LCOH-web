import os
import pandas as pd
from datetime import date
import uuid

def create_scenario_folders(A_LCOH_path, session_id=None):

    # Generate session_id if not provided 
    session_id = session_id or str(uuid.uuid4())

    # Generate session folder
    sessions_folder_path = os.path.join(A_LCOH_path, "sessions")
    session_path = os.path.join(sessions_folder_path, session_id)
    os.makedirs(session_path, exist_ok=True)
    
    # Scenarios compilation CSV
    scenario_compilation_csv_path = os.path.join(session_path, "scenarios_compilation.csv")
    if not os.path.exists(scenario_compilation_csv_path):
        template_path = os.path.join(A_LCOH_path, "Templates", "scenarios_compilation_template.csv")
        df_template = pd.read_csv(template_path)
        df_template.to_csv(scenario_compilation_csv_path, index=False)
        print(f"{scenario_compilation_csv_path} created from template.")
    else:
        print(f"{scenario_compilation_csv_path} already exists.")
    
    
    scenarios_folder = os.path.join(session_path, "scenarios")
    os.makedirs(scenarios_folder, exist_ok=True)

    # Scenario folder for every run
    scenario_id = str(uuid.uuid4())

    # --- Scenario folder ---
    today_str = date.today().isoformat()
    scenario_folder = os.path.join(scenarios_folder, f"Scenario_{scenario_id}_{today_str}")
    os.makedirs(scenario_folder, exist_ok=True)
    
    return {
        "session_path": session_path,
        "scenarios_folder": scenarios_folder,
        "scenario_folder": scenario_folder,
        "session_id": session_id,
        "scenario_id": scenario_id
    }
