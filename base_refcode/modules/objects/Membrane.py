#Membrane class
from ..echem import Membrane_degradation_func
import numpy as np
from typing import List, Union, Dict, Any

class Membrane:
        def __init__(self, name: str, initial_thickness_cm: float, density: float, FRR_list: Union[List[float], 'np.ndarray'], operating_temperature_K: float, water_content_lambda: float = 22) -> None:
            """Initialize membrane with physical properties.

            Cyclomatic complexity: 2
            Algorithmic complexity: O(n) where n is length of FRR_list
            """
            
            # - Attributes
            self.name=name

            #State variables
            self.thickness_cm=initial_thickness_cm

            #fixed properties.
            self.initial_thickness_cm=initial_thickness_cm
            self.density=density
            self.F_mass_fraction=0.5
            self.water_content_lambda=water_content_lambda
            self.operating_temperature_K=operating_temperature_K

            self.FRR_list=np.array(FRR_list, dtype=np.float64)
            if self.FRR_list[0]!=0:
                self.FRR_list=np.insert(self.FRR_list,0,0)

        # - Methods
        def conductivity_method(self) -> float:
            """Calculate proton conductivity of the membrane.

            Cyclomatic complexity: 1
            Algorithmic complexity: O(1)
            """
            λ = self.water_content_lambda
            sigma = (0.0475 * np.log(λ) + 0.0571) * np.exp(1268 * (1/303 - 1/self.operating_temperature_K))
            return sigma

        def membrane_resistance_method(self) -> float:
            """Calculate membrane resistance from thickness and conductivity.

            Cyclomatic complexity: 1
            Algorithmic complexity: O(1)
            """
            sigma=self.conductivity_method()
            membrane_resistance=self.thickness_cm/sigma
            return membrane_resistance
        
        def degrade_method(self, current_density: float, dt_h: float) -> None:
            """Apply membrane degradation for a time step.

            Cyclomatic complexity: 1
            Algorithmic complexity: O(1)
            """
            new_thickness= Membrane_degradation_func(
                membrane_thickness=self.thickness_cm,
                FRR_list=self.FRR_list,
                current_density=current_density,
                time_interval_h=dt_h,
                membrane_density=self.density,
                F_mass_fraction=self.F_mass_fraction)
        
            self.thickness_cm=new_thickness
        
     
        def to_dict(self) -> Dict[str, Any]:
            """Serialize membrane state to dictionary.

            Cyclomatic complexity: 1
            Algorithmic complexity: O(1)
            """
            return {
                "name": self.name,
                "initial_thickness_cm": self.initial_thickness_cm,
                "density": self.density,
                "FRR_list": self.FRR_list.tolist() if hasattr(self.FRR_list, 'tolist') else list(self.FRR_list),
                "operating_Temperature_K": self.operating_temperature_K,
                "water_content_lambda": self.water_content_lambda
            }
