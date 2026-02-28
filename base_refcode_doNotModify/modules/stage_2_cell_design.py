# modules/stage_2_cell_design.py
import pandas as pd
import numpy as np
import os

from modules.objects.Membrane import Membrane
from modules.objects.Catalyst import Catalyst
from modules.objects.Electrolysis_cell import Electrolysis_cell

def stage_2_cell_design(
    A_LCOH_path:str,
    operating_temperature_C=60,
    membrane_name="Nafion 115",
    catalyst_name="Defended Iridium",
    initial_loading_mg_per_cm2=2,
    cathode_pressure_bar=30,
    add_recombination_catalyst="Yes"):


    #Membrane class  
    # Convert temperature
    operating_temperature_K = operating_temperature_C + 273

    # Load Membrane Database 
    Membrane_database_path = os.path.join(A_LCOH_path,"Model Database Input", "Membrane Library", "Membranes data.csv")
    Membrane_database_df = pd.read_csv(Membrane_database_path)

    # Filter for selected membrane

    Membrane_Mask_df = Membrane_database_df.loc[Membrane_database_df["Membrane name"] == membrane_name, :]
    
    # Find closest temperature
    Temperature_list = Membrane_Mask_df["Temperature (K)"].values.tolist()
    closest_T = min(Temperature_list, key=lambda x: abs(operating_temperature_K - x))
    Membrane_df = Membrane_Mask_df.loc[Membrane_Mask_df["Temperature (K)"] == closest_T, :]
    Membrane_df = Membrane_df.sort_values("Current density (A/cm2)")

    # Build FRR table from sorted dataframe
    FRR_list = Membrane_df["FRR (g/h/cm2)"].values.tolist()

    # Extract membrane properties
    initial_thickness_cm = float(Membrane_df["Initial thickness (cm)"].iloc[0])
    membrane_density = float(Membrane_df["Membrane density (g/cm3)"].iloc[0])

    membrane_obj=Membrane(
        name=membrane_name,
        initial_thickness_cm=initial_thickness_cm,
        density=membrane_density,
        FRR_list=FRR_list,
        operating_temperature_K=operating_temperature_K,
        water_content_lambda=22
        
   )
    #Catalyst object instance 

    # Load Catalyst Database
    Catalyst_path = os.path.join(A_LCOH_path, "Model Database Input", "Catalyst Library",  "Catalysts_Properties.csv")
    Catalyst_df = pd.read_csv(Catalyst_path)

    Catalyst_df = Catalyst_df.loc[(Catalyst_df["Catalyst name"]==catalyst_name)]
    Catalyst_df = Catalyst_df.reset_index(drop=True)

    # Getting values
    contact_resistance = Catalyst_df.loc[0, "Contact resistance (ohm*cm2)"]
    active_catalyst_fraction=1

    I0_anode_standard_t0 = Catalyst_df.loc[0, "Exchange current at 298 K (A/cm2)"]  
    I0_inf_anode_60C_t0 = Catalyst_df.loc[0, "Exchange current at inf loading 60C (A/cm2)"]   
    peak_loss_rate = Catalyst_df.loc[0, "Peak dissolution (ug/h/cm2)"]             
    potential_step_dissolution = Catalyst_df.loc[0, "Potential step dissolution (ug/cm2)"] 
    shutdown_degradation_factor = Catalyst_df.loc[0, "Shutdown degradation factor (ohm*cm2/shutdown)"]

    catalyst_obj = Catalyst(
    name=catalyst_name,
    loading_mg_per_cm2=initial_loading_mg_per_cm2,
    contact_resistance=contact_resistance,
    active_catalyst_fraction=active_catalyst_fraction,
    I0_anode_standard_t0=I0_anode_standard_t0,
    I0_inf_anode_60C_t0=I0_inf_anode_60C_t0,
    peak_loss_rate=peak_loss_rate,
    potential_step_dissolution=potential_step_dissolution,
    shutdown_degradation_factor=shutdown_degradation_factor,
    HFR_growth_const=Catalyst_df.loc[0, "HFR growth constant (ohm*cm4/Ah)"],
    operating_temperature_K=operating_temperature_K)
        
    #Cell design Instance
    electrolysis_cell_obj=Electrolysis_cell(membrane_obj=membrane_obj,
    catalyst_obj=catalyst_obj,
    cathode_pressure=cathode_pressure_bar,
    add_recombination_catalyst=add_recombination_catalyst)


    #Generate Technology characterization curves. 

    #Polarization curve. 

    loading_t=catalyst_obj.loading_mg_per_cm2
    exchange_current=catalyst_obj.exchange_current_method(operating_temperature_K)

    polarization_curve_df=pd.DataFrame(columns=["Current density","Open circuit voltage (V)","HFR free Voltage (V)","Cell Voltage (V)"])

    current_range=4
    divisions=1500

    for i in range (1,divisions):

        new_row_list=[]
        Curr_d=i*current_range/(divisions)
        new_row_list.append(Curr_d)
        new_row_list.append(1.23)
        a,b,_,_,_=electrolysis_cell_obj.Cell_voltage_method(Curr_d)
        new_row_list.append(b)
        new_row_list.append(a)
        
        polarization_curve_df.loc[i-1] = new_row_list

    polarization_dict=polarization_curve_df.to_dict(orient="list")

    #Crossover curve
    crossover_curve_df=pd.DataFrame(columns=["Current density (A/cm2)","H2 crossover flux (mmol/m2s)","Percentage of H2 in O2 without GRC","Percentage of H2 in O2 with GRC"])
    
    divisions=int(current_range/0.25)
    for k in range(1,divisions):
        new_row_list=[]
        i=k*0.25
        new_row_list.append(i)
        H2_CO_Flux_2,fraction_H2_in_O2,mols_O2,water_drag_rate=electrolysis_cell_obj.H2_crossover_method(i)
        new_row_list.append(H2_CO_Flux_2)
        percentage_H2inO2_before_PTL,percentage_H2inO2_after_PTL=electrolysis_cell_obj.Recombination_method(i)
        new_row_list.append(percentage_H2inO2_before_PTL)
        new_row_list.append(percentage_H2inO2_after_PTL)
        crossover_curve_df.loc[len(crossover_curve_df)]=new_row_list

    crossover_curve_dict=crossover_curve_df.to_dict(orient="list")

    # stage_2_cell_design.py

    results = {
   
    "objects": {
        "membrane_obj": membrane_obj,
        "catalyst_obj": catalyst_obj,
        "electrolysis_cell_obj": electrolysis_cell_obj,
    },


    "output": {
        "membrane": membrane_obj.to_dict(),
        "catalyst": catalyst_obj.to_dict(),
        "electrolysis_cell": electrolysis_cell_obj.to_dict(),
        "polarization_curve": polarization_dict,
        "crossover_curve": crossover_curve_dict
    }
}


    return results



