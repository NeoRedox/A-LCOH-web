#Echem functions
import math
import numpy as np
from typing import NamedTuple

class CellVoltageResult(NamedTuple):
    """Return type for Cell_voltage_func."""
    cell_voltage: float
    hfr_free_voltage: float
    ohmic_loss: float
    anode_overpotential: float
    voltage_losses: float

class CrossoverResult(NamedTuple):
    """Return type for H2_crossover_func."""
    h2_flux_mmol_m2s: float
    fraction_h2_in_o2: float
    mols_o2: float
    water_drag_rate: float

class RecombinationResult(NamedTuple):
    """Return type for H2_recombination_func."""
    pct_h2_before_ptl: float
    pct_h2_after_ptl: float

#1) Exchange current.

def Exchange_current_func(I0_anode_standard_t0: float, I0_inf_anode_60C_t0: float, loading_t: float, Operating_Temperature_K: float, active_catalyst_fraction: float = 1) -> float:
    """Calculate exchange current density for the anode catalyst.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """

    #Parameters that dont change.
    EA_anode=76000#J/mol
    Temperature_of_Water_K=Operating_Temperature_K
    I0_anode_T_t0=I0_anode_standard_t0*math.exp(-(EA_anode/8.314)*(1/Temperature_of_Water_K-1/298))

    I0_inf_anode_T_translated=I0_inf_anode_60C_t0*math.exp(-(EA_anode/8.314)*(1/(Temperature_of_Water_K)-1/(273+60)))
    I0_inf_anode_T_t0=(I0_inf_anode_T_translated*I0_anode_T_t0)**0.5
    Beta_i0_loading=1.05
        
    exchange_current=I0_inf_anode_T_t0*(math.exp(-Beta_i0_loading/(loading_t)))*active_catalyst_fraction
    return(exchange_current)

#2) HFR growth with time.

def HFR_growth_func(contact_resistance: float, HFR_growth_constant: float, currentdensity: float, time_interval_h: float) -> float:
    """Calculate HFR growth due to oxidation and current.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """

    Base_oxidation=0.000001 #ohm*cm2/h

    #For Ampplifer Defender 0.000035, and 0.000045
    #For Ir 0.0002

    HFRgrwoth_due_current=HFR_growth_constant*currentdensity*time_interval_h

    if currentdensity==0:
        new_contact_resistance=contact_resistance+Base_oxidation*time_interval_h
             
    else:
        new_contact_resistance=contact_resistance+HFRgrwoth_due_current
   
    return(new_contact_resistance)

#3) Cell voltage and Cell voltage HFR free.


def Cell_voltage_func(exchangecurrent: float, currentdensity: float, Cell_HFR: float, Temperature_of_Water_K: float, Cathode_pressure: float) -> CellVoltageResult:
    """Calculate cell voltage including overpotentials and ohmic losses.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """

    #Parameters.
    I0_cathode_standard=8*10**-2 #A/cm2
    EA_anode=76000#J/mol
    EA_cathode=18000 #J/mol

    #Open circuit voltage:
    standard_OER_potential=1.23 #V
    Eoc_voltage_T_constant=-0.836*10**-3 #V/K
    open_circuit_potential=standard_OER_potential+(Temperature_of_Water_K-298)*Eoc_voltage_T_constant+8.314*Temperature_of_Water_K/2/96485*math.log(Cathode_pressure/1*(1/1)/(1/1))
    
    I0_anode_T_t=exchangecurrent
    Current_density_t=currentdensity
    HFR_t=Cell_HFR
    
    #HFR ohmic loss:
    Ohmic_loss=HFR_t*Current_density_t
    
    if Current_density_t!=0:
      
        #Anode Overpotential:
        alfa_anode=0.5
        zeta=2
        Tafel_constant_a_anode=-8.314*Temperature_of_Water_K*np.log(I0_anode_T_t)/(alfa_anode*96485*zeta)
        Tafel_constant_b_anode=8.314*Temperature_of_Water_K/(alfa_anode*96485*zeta)
        overpotential_in_anode=Tafel_constant_a_anode+Tafel_constant_b_anode*np.log(Current_density_t)
        
        #Cathode Overpotential:
        alfa_cathode=0.5
        I0_cathode_T_t=I0_cathode_standard*math.exp(-EA_cathode/8.314*(1/Temperature_of_Water_K-1/298))
        Tafel_constant_a_cathode=-8.314*Temperature_of_Water_K/(alfa_cathode*96485*zeta)*np.log(I0_cathode_T_t)
        Tafel_constant_b_cathode=8.314*Temperature_of_Water_K/(alfa_cathode*96485*zeta)
        overpotential_in_cathode=Tafel_constant_a_cathode+Tafel_constant_b_cathode*np.log(Current_density_t)
    
        #Cell Voltages:
        Cell_voltage_HFR_less=open_circuit_potential+overpotential_in_anode+overpotential_in_cathode
        Cell_voltage=Cell_voltage_HFR_less+Ohmic_loss
        Voltage_losses=Cell_voltage-open_circuit_potential
        #print(open_circuit_potential, overpotential_in_anode, overpotential_in_cathode, Ohmic_loss)
    
    elif Current_density_t==0:
        Cell_voltage=0
        Cell_voltage_HFR_less=0
        Ohmic_loss=0
        overpotential_in_anode=0
        Voltage_losses=0

    return CellVoltageResult(Cell_voltage, Cell_voltage_HFR_less, Ohmic_loss, overpotential_in_anode, Voltage_losses)

#4) Total Catalyst Dissolution

def Loading_loss_func(peak_loss_rate: float, potential_step_dissolution: float, Anode_overpotential: float, time_interval_h: float, current_density: float, previous_current_density: float) -> float:
    """Calculate catalyst loading loss from dissolution.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """

    steadystatedissolution=peak_loss_rate*math.exp(-(Anode_overpotential-0.33)**2/(2*(0.16)**2)) #(ug/h/cm2)
    loading_loss=steadystatedissolution/1000*time_interval_h

    if current_density==previous_current_density:
        loading_loss=steadystatedissolution/1000*time_interval_h +potential_step_dissolution/1000 #mg/cm2
            #print("step+diss",loading_loss)
    else:
        loading_loss=steadystatedissolution/1000*time_interval_h
            #print("pure diss",loading_loss)
    return(loading_loss)

#5) Adding membrane degradation to the model dataframe

def Membrane_degradation_func(membrane_thickness: float, FRR_list: 'np.ndarray', current_density: float, time_interval_h: float, membrane_density: float, F_mass_fraction: float) -> float:
    """Calculate membrane thickness after degradation.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """

    rounded_CD_t=(round(current_density))
    FER_value=FRR_list[rounded_CD_t]
    thickness_loss=FER_value*time_interval_h/F_mass_fraction/membrane_density
    new_membrane_thickness=float(membrane_thickness-thickness_loss)
      
    return(new_membrane_thickness)

#6) Hydrogen crossover.

def H2_crossover_func(membrane_thickness: float, current_density: float, Cathode_pressure: float, Temperature_of_Water_K: float) -> CrossoverResult:
    """Calculate hydrogen crossover flux and fraction in O2.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    #Basic Constants.
    cathode_pressure_Pa=Cathode_pressure*100000 #(Pa)
    nafion_tortuosity_factor= 1.5 #(-)
    membrane_vol_watercontent=0.42
    conv_mass_transffer_coeff=0.011 #(m/s)
        
    Henry_const_A=-48.161
    Henry_const_B=5528.45 #(K)
    Henry_const_C=16.89
    water_conc=55560 # (mol/m3)
        
    #Calculated coefficients.
    diff_H2_in_water= 5*10**-6*math.exp(-1980/Temperature_of_Water_K) # (m2/s)
    effdiff_H2_in_Nafion=diff_H2_in_water*membrane_vol_watercontent/nafion_tortuosity_factor # (m2/s)
    Henry_const_H2_water=0.55*math.exp(Henry_const_A+Henry_const_B/Temperature_of_Water_K+Henry_const_C*math.log(Temperature_of_Water_K/100)) #mol/m3/Pa
    drag_coeff=0.0182*Temperature_of_Water_K-3
    diffusionpath_width=membrane_thickness*10**-2 + 18*10**-6 #(m)

    if current_density==0:
        H2_CO_Flux_2=0
        fraction_H2_in_O2=0
        mols_O2=0
        water_drag_rate=0
    else:    
        
        #Crossover
        water_drag_rate=current_density*drag_coeff*10000/96485/water_conc #mol/m2/s
        sat_pressure_water=10**(8.07-1730/(233.42+353))/133.3 #(Pa)
        Partial_pressure_H2_cat=cathode_pressure_Pa-sat_pressure_water
        H2_saturation_conc=Henry_const_H2_water*Partial_pressure_H2_cat
        H2_CL_conc=H2_saturation_conc+current_density*10000/2/96485/conv_mass_transffer_coeff
        mols_O2=current_density*10000/96485/4 #mol/m2/s
        H2_CO_Flux_1=water_drag_rate*H2_CL_conc/(math.exp((water_drag_rate/effdiff_H2_in_Nafion)*diffusionpath_width)-1) #mol/m2/s
        H2_CO_Flux_2=H2_CO_Flux_1*1000 #mmol/m2/s
        H2_CO_Flux_3=float(H2_CO_Flux_2*2*96485/10000) #mA/cm2)
        fraction_H2_in_O2=float(H2_CO_Flux_1/(mols_O2+H2_CO_Flux_1))
        #print(mols_O2)

    
    return CrossoverResult(H2_CO_Flux_2, fraction_H2_in_O2, mols_O2, water_drag_rate)

#7) Recombination catalysis.

    
def H2_recombination_func(catalyst_name: str, flux_H2_inlet: float, flux_O2_gen: float, Operating_Temperature_K: float, add_recombination_catalyst: str, initial_loading: float = 1.0) -> RecombinationResult:
    """Calculate H2 recombination before and after PTL.

    Cyclomatic complexity: 5
    Algorithmic complexity: O(1)
    """

    Defender_loading=1 #mg/cm2
    Anode_pressure=5 #bar
    kinetic_constant=2 #cm2/mol
    plat_powder_especific_volume=0.06/1000 #cm3/mg

    if catalyst_name=="Defended Iridium":
        recombination_catalyst_thickness=plat_powder_especific_volume*Defender_loading
        kinetic_constant=5 #cm2/mol
    elif catalyst_name=="Iridium":
        recombination_catalyst_thickness=plat_powder_especific_volume*1 #mg/cm2
        kinetic_constant=2.5 #cm2/mol
    elif catalyst_name=="Amplifier":
        kinetic_constant=6 #cm2/mol
        recombination_catalyst_thickness=plat_powder_especific_volume*initial_loading
        percentage_H2inO2_after_PTL=0

    #Calculations
    if flux_H2_inlet==0:
        percentage_H2inO2_after_PTL=0
        percentage_H2inO2_before_PTL=0
        flux_H2_outlet=0
    else:
        flux_H2_outlet=flux_H2_inlet*math.exp(-kinetic_constant*10000*Anode_pressure*100000*recombination_catalyst_thickness/100/8.314/Operating_Temperature_K)#mmol/m2/s
        #print(flux_H2_inlet,flux_H2_outlet)
        
        percentage_H2inO2_before_PTL=flux_H2_inlet/(flux_H2_inlet+flux_O2_gen*1000)
        percentage_H2inO2_after_PTL=flux_H2_outlet/(flux_H2_outlet+flux_O2_gen*1000)
        if add_recombination_catalyst=="Yes":
            percentage_H2inO2_after_PTL=0
        #print("b",flux_O2_gen*1000 )
    
    return RecombinationResult(percentage_H2inO2_before_PTL, percentage_H2inO2_after_PTL)

#8) Shutdown degradation

def Shutdown_degradation_func(shutdown_degradation_factor: float, active_catalyst_fraction: float, current_density: float, previous_current_density: float) -> float:
    """Apply shutdown degradation to catalyst fraction.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1)
    """

    if previous_current_density==None:
        return active_catalyst_fraction

    last_hour_cd=previous_current_density

    if last_hour_cd>0.1 and current_density==0:
                #print("got in loop")
        active_catalyst_fraction=active_catalyst_fraction*shutdown_degradation_factor
    
    return(active_catalyst_fraction)

