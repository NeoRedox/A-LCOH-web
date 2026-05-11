"""Electrolysis cell — composes a Membrane and a Catalyst.

Verbatim port of `docs/reference_code/A-LCOH-software/modules/objects/Electrolysis_cell.py`
(Roberto). Names preserved verbatim.
"""
from __future__ import annotations

from app.engine.cell.catalyst import Catalyst
from app.engine.cell.echem import (
    Cell_voltage_func,
    H2_crossover_func,
    H2_recombination_func,
)
from app.engine.cell.membrane import Membrane


class Electrolysis_cell:
    """PEM electrolysis cell — membrane + catalyst + cathode pressure.

    Cyclomatic complexity: class-level documented per method
    Algorithmic complexity: documented per method
    """

    def __init__(
        self,
        membrane_obj: Membrane,
        catalyst_obj: Catalyst,
        cathode_pressure: float,
        add_recombination_catalyst: str,
    ) -> None:
        """Construct the cell from its components.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        self.membrane_obj: Membrane = membrane_obj
        self.catalyst_obj: Catalyst = catalyst_obj
        self.cathode_pressure: float = cathode_pressure
        self.add_recombination_catalyst: str = add_recombination_catalyst

        self.operating_temperature_K: float = membrane_obj.operating_temperature_K
        self.operating_temperature_C: float = self.operating_temperature_K - 273

    def cell_hfr_method(self) -> float:
        """Total cell HFR = membrane resistance + contact resistance.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        Cell_HFR = (
            self.membrane_obj.membrane_resistance_method() + self.catalyst_obj.contact_resistance
        )
        return Cell_HFR

    def cell_voltage_method(
        self, current_density: float
    ) -> tuple[float, float, float, float, float]:
        """Cell voltage decomposition at a given current density.

        Returns (cell_voltage, Cell_voltage_HFR_free, Ohmic_loss,
        overpotential_in_anode, Voltage_losses).

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        exchange_current = self.catalyst_obj.exchange_current_method(self.operating_temperature_K)
        Cell_HFR = self.cell_hfr_method()
        (
            cell_voltage,
            Cell_voltage_HFR_free,
            Ohmic_loss,
            overpotential_in_anode,
            Voltage_losses,
        ) = Cell_voltage_func(
            exchange_current,
            current_density,
            Cell_HFR,
            self.operating_temperature_K,
            self.cathode_pressure,
        )
        return cell_voltage, Cell_voltage_HFR_free, Ohmic_loss, overpotential_in_anode, Voltage_losses

    def h2_crossover_method(
        self, current_density: float
    ) -> tuple[float, float, float, float]:
        """H2 crossover flux and derived quantities at given current density.

        Returns (H2_CO_Flux_2 [mmol/m²/s], fraction_H2_in_O2, mols_O2,
        water_drag_rate).

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        membrane_thickness = self.membrane_obj.thickness_cm
        H2_CO_Flux_2, fraction_H2_in_O2, mols_O2, water_drag_rate = H2_crossover_func(
            membrane_thickness,
            current_density,
            self.cathode_pressure,
            self.operating_temperature_K,
        )
        return H2_CO_Flux_2, fraction_H2_in_O2, mols_O2, water_drag_rate

    def recombination_method(self, current_density: float) -> tuple[float, float]:
        """H2-in-O2 fractions before and after the recombination catalyst.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        flux_H2_inlet, _, flux_O2_gen, _ = self.h2_crossover_method(current_density)
        percentage_H2inO2_before_GRC, percentage_H2inO2_after_GRC = H2_recombination_func(
            grc_thickness_cm3_per_mg=self.catalyst_obj.grc_thickness_cm3_per_mg,
            grc_kinetic_constant=self.catalyst_obj.grc_kinetic_constant,
            flux_H2_inlet=flux_H2_inlet,
            flux_O2_gen=flux_O2_gen,
            Operating_Temperature_K=self.operating_temperature_K,
            add_recombination_catalyst=self.add_recombination_catalyst,
        )
        return percentage_H2inO2_before_GRC, percentage_H2inO2_after_GRC

    def to_dict(self) -> dict:
        """Serializable snapshot.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        return {
            "operating_Temperature_K": self.operating_temperature_K,
            "cathode_pressure": self.cathode_pressure,
            "membrane_obj": self.membrane_obj.to_dict(),
            "catalyst_obj": self.catalyst_obj.to_dict(),
        }
