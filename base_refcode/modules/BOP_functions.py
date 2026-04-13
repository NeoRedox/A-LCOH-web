#BOP modeling functions.
import math
from typing import NamedTuple


class HeatResult(NamedTuple):
    """Result of heat_generation_per_stack calculation.

    Cyclomatic complexity: 0 (data class)
    Algorithmic complexity: O(1)
    """
    h2o_flow_inlet: float
    h2o_flow_outlet: float
    released_heat_kj_h: float
    flow_vs_consumed_ratio: float
    temperature_outlet_c: float


class HydroResult(NamedTuple):
    """Result of hydrodynamic_flow_requirement_per_stack calculation.

    Cyclomatic complexity: 0 (data class)
    Algorithmic complexity: O(1)
    """
    o2_reacting_stack: float
    h2o_flow_stack_inlet: float
    h2o_flow_ff_outlet: float
    h2o_superficial_velocity: float
    o2_superficial_velocity: float


class CompressionStageResult(NamedTuple):
    """Result of compression_stage calculation.

    Cyclomatic complexity: 0 (data class)
    Algorithmic complexity: O(1)
    """
    compressor_work_kw: float
    cooling_h2_output_t: float
    cooling_removed_heat_kw: float
    refrigeration_electricity_kw: float
    output_pressure_bar: float

#| include: false
def heat_generation_per_stack(current_density, V_losses,number_of_cells_by_stack,Area_of_electrode,Temperature_inlet):
    
        #Parameters.
        Delta_T_output=10
    
        water_heat_capacity=4.2 #kJ/kg/K
        water_molecular_weight=18 #gr/mol
        Faraday_constant=96485 #C/mol

        #Heat generation equation.
        Stack_released_heat=(V_losses)*current_density*number_of_cells_by_stack*Area_of_electrode*3.6 #kJ/h

        #Required flow for delta T.
        water_flow_stack_inlet=Stack_released_heat/(water_heat_capacity*Delta_T_output) #kg/h
        water_reacting_rate=current_density*Area_of_electrode*water_molecular_weight/(2*Faraday_constant)*3.6*number_of_cells_by_stack #kg/h
        water_flow_stack_outlet=water_flow_stack_inlet-water_reacting_rate

        if current_density==0:
            flow_vs_consumed_ratio=1
            water_reacting_rate=2*Area_of_electrode*water_molecular_weight/(2*Faraday_constant)*3.6*number_of_cells_by_stack #kg/h
            water_flow_stack_inlet=10*water_reacting_rate
            water_flow_stack_outlet=water_flow_stack_inlet
            Temperature_outlet=Temperature_inlet
        
        else:
            
            Temperature_outlet=Temperature_inlet+Delta_T_output
            flow_vs_consumed_ratio=water_flow_stack_inlet/water_reacting_rate
        

        return HeatResult(water_flow_stack_inlet,water_flow_stack_outlet,Stack_released_heat, flow_vs_consumed_ratio,Temperature_outlet)


    
def hydrodynamic_flow_requirement_per_stack(current_density, number_of_cells_by_stack,Area_of_electrode,H2O_flow_stack_inlet,Operating_Temperature_C,anode_pressure_bar=2):
        FF_transversal_area=0.01*0.01 #m2
        water_molecular_weight=18 #gr/mol
        O2_molecular_weight=32 #gr/mol
        Faraday_constant=96485 #C/mol
        water_density=1000-0.3*(Operating_Temperature_C-4) #kg/m3
        Operating_Temperature_K=Operating_Temperature_C+273
        FF_stream=H2O_flow_stack_inlet/number_of_cells_by_stack #kg/h
        
        #reaction rates.
        water_reacting_rate=current_density*Area_of_electrode*water_molecular_weight/(2*Faraday_constant)*3.6 #kg/h
        O2_density=anode_pressure_bar*100000*O2_molecular_weight/(8.31416*Operating_Temperature_K)
        O2_reacting_rate=current_density*Area_of_electrode*O2_molecular_weight/(4*Faraday_constant)*3.6 #kg/h
        O2_reacting_stack=O2_reacting_rate*number_of_cells_by_stack

        #Superficial velocity at the flowfield outlet.
        H2O_flow_FF_outlet=FF_stream-water_reacting_rate
        H2O_superficial_velocity=H2O_flow_FF_outlet/(water_density*FF_transversal_area)
        O2_superficial_velocity=O2_reacting_rate/(O2_density*FF_transversal_area)

        
        if  H2O_superficial_velocity < O2_superficial_velocity/23:

            FF_stream=water_reacting_rate*(1/46*(O2_molecular_weight/water_molecular_weight)*(water_density/O2_density)+1)
            H2O_flow_stack_inlet=FF_stream*Area_of_electrode*number_of_cells_by_stack

            #Superficial velocity at the flowfield outlet.
            H2O_flow_FF_outlet=FF_stream-water_reacting_rate
            H2O_superficial_velocity=H2O_flow_FF_outlet/(water_density*FF_transversal_area)
            O2_superficial_velocity=O2_reacting_rate/(O2_density*FF_transversal_area)


        return HydroResult(O2_reacting_stack,H2O_flow_stack_inlet,H2O_flow_FF_outlet,H2O_superficial_velocity,O2_superficial_velocity)

def compression_stage(s_input_pressure,s_input_T,Hydrogen_flow,Pressure_target_bar,s_cooling_water_input_T_C=20, max_T_comp_C=200 ):

        #Compression of stage
        H2_gamma=1.41
        s_Cp=14.3 #kJ/kg*K
        compressor_efficiency=0.72

        s_output_temperature=max_T_comp_C
        s_output_pressure=s_input_pressure*((max_T_comp_C+273)/(s_input_T+273))**((H2_gamma)/(H2_gamma-1)) #Isentropic relation C
        s_compressor_work=Hydrogen_flow*s_Cp*(max_T_comp_C-s_input_T)/3600 #kW
     
        if s_output_pressure> Pressure_target_bar:

            s_output_pressure=Pressure_target_bar
            isoentropic_temperature_output=s_input_T*(Pressure_target_bar/s_output_pressure)**((H2_gamma-1)/(H2_gamma))

            s_output_temperature=s_input_T+(isoentropic_temperature_output-s_input_T)/compressor_efficiency
            s_compressor_work=Hydrogen_flow*s_Cp*(s_output_temperature-s_input_T)/3600 #kW

        #Cooling of stage
        cooling_efectiveness=0.75
        s_cooling_water_input_T=20 #C
        COP_refrigeration_factor=2

        s_cooling_H2_input_T=s_output_temperature
        s_cooling_H2_output_T=s_cooling_H2_input_T-cooling_efectiveness*(s_cooling_H2_input_T-s_cooling_water_input_T)
        s_cooling_removed_heat=-Hydrogen_flow*s_Cp*(s_cooling_H2_output_T-s_cooling_H2_input_T)/3600 #kW
        s_refrigeration_electricity_consumption=s_cooling_removed_heat/COP_refrigeration_factor #kW
       
        return CompressionStageResult(s_compressor_work,s_cooling_H2_output_T,s_cooling_removed_heat,s_refrigeration_electricity_consumption,s_output_pressure )

def multistage_comp(
        Cathode_pressure_bar,
        Pressure_target_bar,
        Operating_Temperature_C,
        Hydrogen_flow
    ):

        n_comp_stages = 0
        s_comp_input_pressure = Cathode_pressure_bar
        s_comp_output_pressure = Cathode_pressure_bar
        s_comp_input_T = Operating_Temperature_C

        comp_dict = {
            "stage": [],
            "input_pressure_bar": [],
            "output_pressure_bar": [],
            "input_T_C": [],
            "compressor_work_kW": [],
            "cooling_removed_heat_kW": [],
            "cooling_electricity_kW": []
        }
     
        while s_comp_output_pressure < Pressure_target_bar:
    
            results = compression_stage(
                s_comp_input_pressure,
                s_comp_input_T,
                Hydrogen_flow,Pressure_target_bar
            )

            n_comp_stages += 1

            s_compressor_work = results[0]
            s_cooling_H2_output_T = results[1]
            s_cooling_removed_heat = results[2]
            s_refrigeration_electricity = results[3]
            s_comp_output_pressure = results[4]

            comp_dict["stage"].append(n_comp_stages)
            comp_dict["input_pressure_bar"].append(s_comp_input_pressure)
            comp_dict["output_pressure_bar"].append(s_comp_output_pressure)
            comp_dict["input_T_C"].append(s_comp_input_T)
            comp_dict["compressor_work_kW"].append(s_compressor_work)
            comp_dict["cooling_removed_heat_kW"].append(s_cooling_removed_heat)
            comp_dict["cooling_electricity_kW"].append(s_refrigeration_electricity)

            # Prepare next stage
            s_comp_input_pressure = s_comp_output_pressure
            s_comp_input_T = s_cooling_H2_output_T
       
        return comp_dict
    