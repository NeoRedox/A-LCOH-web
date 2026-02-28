# Catalyst class.
from ..echem import Exchange_current_func,HFR_growth_func,Loading_loss_func,Shutdown_degradation_func

class Catalyst:
    def __init__(self,name:str,
    loading_mg_per_cm2:float,
    contact_resistance:float,
    active_catalyst_fraction:float,
    I0_anode_standard_t0:float,
    I0_inf_anode_60C_t0:float,
    peak_loss_rate:float,
    potential_step_dissolution,
    shutdown_degradation_factor,HFR_growth_const,operating_temperature_K):

        #-Atributes:
        self.name=name
        self.loading_mg_per_cm2=loading_mg_per_cm2
        self.contact_resistance=contact_resistance
        self.active_catalyst_fraction=active_catalyst_fraction
        self.I0_anode_standard_t0=I0_anode_standard_t0
        self.I0_inf_anode_60C_t0=I0_inf_anode_60C_t0
        self.peak_loss_rate=peak_loss_rate
        self.potential_step_dissolution=potential_step_dissolution
        self.shutdown_degradation_factor=shutdown_degradation_factor
        self.HFR_growth_const=HFR_growth_const
        self.operating_temperature_K=operating_temperature_K
        self.initial_loading=self.loading_mg_per_cm2

    #Methods. 
    def exchange_current_method(self,operating_temperature_K):
        exchange_current=Exchange_current_func(
            self.I0_anode_standard_t0,
            self.I0_inf_anode_60C_t0,
            self.loading_mg_per_cm2,
            operating_temperature_K,
            self.active_catalyst_fraction)
            
        return exchange_current
        
    def loading_loss_method(self,time_interval_h,current_density,previous_current_density,Anode_overpotential):
        loading_loss=Loading_loss_func(
            self.peak_loss_rate,
            self.potential_step_dissolution,
                time_interval_h,
                current_density,previous_current_density,
                Anode_overpotential)

        self.loading_mg_per_cm2-=loading_loss

        return self.loading_mg_per_cm2

    def shutdown_degradation_method(self,current_density,previous_current_density):
        active_catalyst_fraction=Shutdown_degradation_func(self.shutdown_degradation_factor,
        self.active_catalyst_fraction,
        current_density,
        previous_current_density)

        self.active_catalyst_fraction=active_catalyst_fraction
        return active_catalyst_fraction
        
    def contact_resistance_growth_method(self,current_density,time_interval_h):
        self.contact_resistance=HFR_growth_func(
            self.contact_resistance,
            self.HFR_growth_const,
                current_density,time_interval_h)
        return self.contact_resistance
    
    def to_dict(self):
        return {
            "name": self.name,
            "initial_loading_mg_per_cm2":self.initial_loading,
            "loading_mg_per_cm2": self.loading_mg_per_cm2,
            "contact_resistance": self.contact_resistance,
            "active_catalyst_fraction": self.active_catalyst_fraction,
            "I0_anode_standard_t0": self.I0_anode_standard_t0,
            "I0_inf_anode_60C_t0": self.I0_inf_anode_60C_t0,
            "peak_loss_rate": self.peak_loss_rate,
            "potential_step_dissolution": self.potential_step_dissolution,
            "shutdown_degradation_factor": self.shutdown_degradation_factor,
            "HFR_growth_const": self.HFR_growth_const
        }
