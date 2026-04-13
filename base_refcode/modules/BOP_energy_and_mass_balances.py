#BOP modeling functions.
import math
from typing import Tuple, List, Dict, Any
from modules.BOP_functions import compression_stage,multistage_comp
#| include: false


def BOP_balances(
    H2O_reacting_train: float,
    H2O_flow_train_inlet: float,
    H2O_flow_train_outlet: float,
    Temperature_H2O_outlet: float,
    O2_reacting_train: float,
    H2_reacting_train: float,
    Operating_Temperature_C: float,
    Cathode_pressure: float,
    Pressure_target_bar: float) -> Tuple[List[Dict[str, Any]], Dict[str, float], float, Dict[str, Any]]:
    """Calculate BOP energy and mass balances for a single train.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(n) where n is number of compression stages
    """
    
    #Beggining Mass and energy balances. 

    # Define keys once
    PFD_keys = ("Stream", "Components", "Phase", "Flow (kg/h)", 
                "Pressure (bar)", "Temperature (C)", "Density (kg/m3)", 
                "Heat capacity (kJ/kg*K)", "Enthalpy (kJ/kg)")

    # Preallocate list for tuples
    PFD_records = []

    # S-101.

    water_molecular_weight=18 #g/mol
    Faraday_constant=96485 #C/mol
    water_reacting_stream=H2O_reacting_train

    S_101_P=1 #bar
    S_101_T=20 #C
    S_101_D=int(1000) #kg/m3
    S_101_Cp=4.184 #kJ/kg*K
    S_101_H=S_101_Cp*(S_101_T-0)

    PFD_records.append(("S-101", "H2O","L",water_reacting_stream, S_101_P,S_101_T,S_101_D,S_101_Cp,S_101_H))

    # S-104.

    water_stream_flow=H2O_flow_train_inlet

    S_104_P=2 #bar
    S_104_T=Operating_Temperature_C #C
    S_104_D=int(1000) #kg/m3
    S_104_Cp=4.184 #kJ/kg*K
    S_104_H=S_104_Cp*(S_104_T-0)

    PFD_records.append(("S-104", "H2O","L",water_stream_flow, S_104_P,S_104_T,S_104_D,S_104_Cp,S_104_H))

    # S-105.

    #Mass balance.
    water_Temperature_outlet=Temperature_H2O_outlet
    outlet_mix_Stream_flow=H2O_flow_train_outlet+O2_reacting_train

    Delta_P_stack=0.2 #bar
    S_105_P=S_104_P-Delta_P_stack #bar
    S_105_T=water_Temperature_outlet
    S_105_D=int(1000) #kg/m3
    S_105_Cp=4.184 #kJ/kg*K
    S_105_H=S_104_Cp*(S_105_T-0)

    PFD_records.append(("S-105", "H2O,O2","L+G",outlet_mix_Stream_flow, S_105_P,S_105_T,S_105_D,S_105_Cp,S_105_H))

    # S-106.

    outletwater_stream_flow=H2O_flow_train_outlet
    Delta_P_Osep=0.3

    S_106_P=S_105_P-Delta_P_Osep #bar
    S_106_T=water_Temperature_outlet #C
    S_106_D=int(1000) #kg/m3
    S_106_Cp=4.184 #kJ/kg*K
    S_106_H=S_106_Cp*(S_106_T-0)

    PFD_records.append(("S-106", "H2O","L",outletwater_stream_flow, S_106_P,S_106_T,S_106_D,S_106_Cp,S_106_H))

    # S-107.

    H2_molecular_weight=2 #g/mol
    Faraday_constant=96485 #C/mol
    H2_reacting_stream=H2_reacting_train
    ratio_vapor_water=1.03
    H2_and_H2O_stream=H2_reacting_stream*ratio_vapor_water

    S_107_P=Cathode_pressure #bar
    S_107_T=water_Temperature_outlet
    S_107_D=int(1000) #kg/m3
    S_107_Cp=4.184 #kJ/kg*K
    S_107_H=S_107_Cp*(S_107_T-0)

    PFD_records.append(("S-107", "H2O,H2","G",H2_and_H2O_stream, S_107_P,S_107_T,S_107_D,S_107_Cp,S_107_H))

    #S-102
    S_102_P=S_106_P

    if H2_reacting_train == 0:
    # No electrolysis → no heat generation → no cooling
        S_102_T = S_104_T
        S_103_T = S_104_T
        delta_T_cooling = 0  # main cooler sees zero ΔT
    else:
        # Existing logic
        S_102_T = (water_Temperature_outlet*outletwater_stream_flow + 20*water_reacting_stream)/(outletwater_stream_flow + water_reacting_stream)
        S_103_T = S_102_T
        delta_T_cooling = -(S_104_T - S_103_T)
    S_102_D=int(1000) #kg/m3
    S_102_Cp=4.184 #kJ/kg*K
    S_102_H=S_102_Cp*(S_102_T-0)

    PFD_records.append(("S-102", "H2O","L",water_stream_flow, S_102_P,S_102_T,S_102_D,S_102_Cp,S_102_H))

    #S-103
    S_103_F=water_stream_flow #kg/h
    S_103_P=S_104_P #bar
    S_103_T=S_102_T #C
    S_103_D=int(1000) #kg/m3
    S_103_Cp=4.184 #kJ/kg*K
    S_103_H=S_103_Cp*(S_103_T-0)

    PFD_records.append(("S-103", "H2O","L",water_stream_flow, S_103_P,S_103_T,S_103_D,S_103_Cp,S_103_H))

    #Cooler energy requirement
    COP_factor=4.5

    if H2_reacting_train == 0:
        main_refrigeration_energy_cost = 0
    else:
        delta_T_cooling = S_104_T - S_103_T
        cooler_heat_removal = S_103_F * S_103_Cp * delta_T_cooling / 3600
        cooler_heat_removal = max(0, cooler_heat_removal)
        main_refrigeration_energy_cost = cooler_heat_removal / COP_factor
    #print(cooler_heat_removal,main_refrigeration_energy_cost)

    #S-108
    H2O_separated_stream=H2_reacting_stream*(ratio_vapor_water-1)

    S_108_P=Cathode_pressure #bar
    S_108_T=water_Temperature_outlet
    S_108_D=int(1000) #kg/m3
    S_108_Cp=4.184 #kJ/kg*K
    S_108_H=S_108_Cp*(S_108_T-0)

    PFD_records.append(("S-108", "H2O","L",H2O_separated_stream, S_108_P,S_108_T,S_108_D,S_108_Cp,S_108_H))

    # S-109.

    Delta_H_electrolysis_per_mol=285 #kJ/mol
    S_109_F=H2_reacting_stream
    S_109_P=Cathode_pressure #bar
    S_109_T=Operating_Temperature_C #C
    S_109_D=Cathode_pressure*100000*0.002/(8.314*(Operating_Temperature_C+273))
    S_109_Cp=7.2 #kJ/kg*K
    S_109_H=9*S_101_Cp*(20-0)+Delta_H_electrolysis_per_mol/H2_molecular_weight*1000+S_109_Cp*(S_109_T-20)

    PFD_records.append(("S-109", "H2","G",H2_reacting_stream, S_109_P,S_109_T,S_109_D,S_109_Cp,S_109_H))

    # S-110.

    #Compression 
    compression_result_dict=multistage_comp(Cathode_pressure,Pressure_target_bar,Operating_Temperature_C,H2_reacting_train)
    compression_energy_cost=sum(compression_result_dict["compressor_work_kW"])
    compression_cooling_energy_cost=sum(compression_result_dict["cooling_electricity_kW"])

    Delta_H_electrolysis_per_mol=285 #kJ/mol
    S_110_P=Cathode_pressure #bar
    S_110_T=Operating_Temperature_C #C
    S_110_D=Cathode_pressure*100000*0.002/(8.314*(Operating_Temperature_C+273))
    S_110_Cp=14.2 #kJ/kg*K
    S_110_H=9*S_101_Cp*(20-0)+Delta_H_electrolysis_per_mol/H2_molecular_weight*1000+S_109_Cp*(S_110_T-20)

    PFD_records.append(("S-110", "H2","G",H2_reacting_stream, S_110_P,S_110_T,S_110_D,S_110_Cp,S_110_H))
    
    # S-111.
    O2_molecular_weight=32 #g/mol
    Delta_H_electrolysis_per_mol=285 #kJ/mol
    O2_reacting_stream=O2_reacting_train

    S_111_P=S_106_P #bar
    S_111_T=Operating_Temperature_C #C
    S_111_D=S_106_P*100000*O2_molecular_weight/1000/(8.314*(Operating_Temperature_C+273))
    S_111_Cp=0.92 #kJ/kg*K
    S_111_H=9*S_101_Cp*(20-0)+Delta_H_electrolysis_per_mol/2/O2_molecular_weight*1000+S_111_Cp*(S_111_T-20)

    PFD_records.append(("S-111", "O2","G",O2_reacting_stream, S_111_P,S_111_T,S_111_D,S_111_Cp,S_111_H))

    #Stack pressure drop.
    Pump_efficiency=0.7
    water_density=1000-0.3*(Operating_Temperature_C-4) #kg/m3
    Pump_energy_consumption=(water_stream_flow/3600*(Delta_P_stack+Delta_P_Osep)*100000)/(Pump_efficiency*water_density)/1000 #kW

    #BOP electricity costs.
    BOP_energy_consumption_dict={"Pump power per train (kW)":Pump_energy_consumption,
    "Main cooler power per train (kW)":main_refrigeration_energy_cost,
    "Compression power per train (kW)":compression_energy_cost,
    "Compression cooling power (kW)":compression_cooling_energy_cost}

    BOP_energy_consumption=Pump_energy_consumption+main_refrigeration_energy_cost+compression_energy_cost+compression_cooling_energy_cost

    # Sort PFD_records by stream number
    PFD_records_sorted = sorted(
    PFD_records, 
    key=lambda t: int(t[0].split('-')[1])  # t[0] is the "Stream" string
)
    # Convert to dict later if absolutely needed
    PFD_dicts = [dict(zip(PFD_keys, t)) for t in PFD_records_sorted]
 
    return (PFD_dicts, BOP_energy_consumption_dict,BOP_energy_consumption,compression_result_dict)

        


    