"""Membrane object — state and properties.

Verbatim port of `docs/reference_code/A-LCOH-software/modules/objects/Membrane.py`
(Roberto). Method names and attribute names are preserved exactly so the
refcode `Train_stacks` / `Plant_operation` classes keep consuming this without
changes.
"""
from __future__ import annotations

import numpy as np

from app.engine.cell.echem import Membrane_degradation_func


class Membrane:
    """PEM membrane with thickness state and degradation method.

    Cyclomatic complexity: class-level documented per method
    Algorithmic complexity: documented per method
    """

    def __init__(
        self,
        name: str,
        initial_thickness_cm: float,
        density: float,
        FRR_list: list[float],
        operating_temperature_K: float,
        water_content_lambda: float = 22,
        f_mass_fraction: float = 0.5,
    ) -> None:
        """Construct a Membrane.

        Cyclomatic complexity: 2
        Algorithmic complexity: O(F) where F is len(FRR_list)
        """
        self.name: str = name

        # State variables
        self.thickness_cm: float = initial_thickness_cm

        # Fixed properties
        self.initial_thickness_cm: float = initial_thickness_cm
        self.density: float = density
        self.F_mass_fraction: float = f_mass_fraction
        self.water_content_lambda: float = water_content_lambda
        self.operating_temperature_K: float = operating_temperature_K

        self.FRR_list: np.ndarray | list[float] = np.array(FRR_list)
        if self.FRR_list[0] != 0:
            self.FRR_list = np.insert(self.FRR_list, 0, 0).tolist()

    def conductivity_method(self) -> float:
        """Proton conductivity at operating temperature.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        lam = self.water_content_lambda
        sigma = (0.0475 * np.log(lam) + 0.0571) * np.exp(
            1268 * (1 / 303 - 1 / self.operating_temperature_K)
        )
        return sigma

    def membrane_resistance_method(self) -> float:
        """Ohmic resistance of the membrane at current thickness.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        sigma = self.conductivity_method()
        membrane_resistance = self.thickness_cm / sigma
        return membrane_resistance

    def degrade_method(self, current_density: float, dt_h: float) -> None:
        """Advance thickness state by one degradation step.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        new_thickness = Membrane_degradation_func(
            membrane_thickness=self.thickness_cm,
            FRR_list=self.FRR_list,
            current_density=current_density,
            time_interval_h=dt_h,
            membrane_density=self.density,
            F_mass_fraction=self.F_mass_fraction,
        )
        self.thickness_cm = new_thickness

    def to_dict(self) -> dict:
        """Serializable snapshot of membrane configuration (not state).

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        return {
            "name": self.name,
            "initial_thickness_cm": self.initial_thickness_cm,
            "density": self.density,
            "FRR_list": self.FRR_list,
            "operating_Temperature_K": self.operating_temperature_K,
            "water_content_lambda": self.water_content_lambda,
            "f_mass_fraction": self.F_mass_fraction,
            "conductivity_S_per_cm": self.conductivity_method(),
        }
