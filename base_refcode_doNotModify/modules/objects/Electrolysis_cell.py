from ..echem import Cell_voltage_func,H2_crossover_func, H2_recombination_func

class Electrolysis_cell:
        def __init__ (self,membrane_obj,catalyst_obj,cathode_pressure,add_recombination_catalyst):
            self.membrane_obj=membrane_obj
            self.catalyst_obj=catalyst_obj
            self.cathode_pressure=cathode_pressure
            self.add_recombination_catalyst=add_recombination_catalyst

            self.operating_temperature_K=membrane_obj.operating_temperature_K
            self.operating_temperature_C=self.operating_temperature_K-273
            
        #-- Methods.
        #HFR.
        def Cell_HFR_method(self):
            Cell_HFR = self.membrane_obj.membrane_resistance_method() + self.catalyst_obj.contact_resistance
            return Cell_HFR

        #Cell Voltage.
        def Cell_voltage_method(self,current_density):
            exchange_current = self.catalyst_obj.exchange_current_method(self.operating_temperature_K)
            Cell_HFR = self.Cell_HFR_method()
            cell_voltage,Cell_voltage_HFR_free,Ohmic_loss,overpotential_in_anode,Voltage_losses=Cell_voltage_func(exchange_current,current_density,Cell_HFR,self.operating_temperature_K,self.cathode_pressure)
            return(cell_voltage,Cell_voltage_HFR_free,Ohmic_loss,overpotential_in_anode,Voltage_losses)
        
        #H2 Crossover. 
        def H2_crossover_method(self,current_density):
            membrane_thickness=self.membrane_obj.thickness_cm 
            H2_CO_Flux_2,fraction_H2_in_O2,mols_O2,water_drag_rate=H2_crossover_func(membrane_thickness,current_density,self.cathode_pressure, self.operating_temperature_K)
            # H2_CO_Flux_2 in mmol/m2/s
            return(H2_CO_Flux_2,fraction_H2_in_O2,mols_O2,water_drag_rate)

        #Recombination catalyst
        def Recombination_method(self,current_density):
            flux_H2_inlet, _, flux_O2_gen, _ = self.H2_crossover_method(current_density)
            percentage_H2inO2_before_GRC,percentage_H2inO2_after_GRC=H2_recombination_func(self.catalyst_obj.name,flux_H2_inlet,flux_O2_gen,self.operating_temperature_K,self.add_recombination_catalyst)
            return(percentage_H2inO2_before_GRC,percentage_H2inO2_after_GRC)
        
        def to_dict(self):
            return {
                "operating_Temperature_K": self.operating_temperature_K,
                "cathode_pressure": self.cathode_pressure,
                # Convert sub-objects to dict too
                "membrane_obj": self.membrane_obj.to_dict(),
                "catalyst_obj": self.catalyst_obj.to_dict()  
            }
