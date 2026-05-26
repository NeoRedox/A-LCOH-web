"""Catalyst object — state, exchange current, degradation methods.

Verbatim port of `docs/reference_code/A-LCOH-software/modules/objects/Catalyst.py`
(Roberto). Names preserved verbatim.
"""
from __future__ import annotations

from app.engine.cell.echem import (
    Exchange_current_func,
    HFR_growth_func,
    Loading_loss_func,
    Shutdown_degradation_func,
)


class Catalyst:
    """Anode catalyst with mutable loading, contact resistance, and active fraction.

    Cyclomatic complexity: class-level documented per method
    Algorithmic complexity: documented per method
    """

    def __init__(
        self,
        name: str,
        loading_mg_per_cm2: float,
        contact_resistance: float,
        active_catalyst_fraction: float,
        I0_anode_standard_t0: float,
        I0_inf_anode_60C_t0: float,
        peak_loss_rate: float,
        potential_step_dissolution: float,
        shutdown_degradation_factor: float,
        HFR_growth_const: float,
        operating_temperature_K: float,
        grc_thickness_cm3_per_mg: float | None = None,
        grc_kinetic_constant: float | None = None,
        cost_usd_per_g: float | None = None,
        recycling_fraction: float | None = None,
    ) -> None:
        """Construct a Catalyst.

        ``cost_usd_per_g`` (all-in price per gram) and ``recycling_fraction``
        (recovery at replacement) travel with the object so stage 4 can price
        the catalyst from the DB instead of a per-name CSV cost library. They
        default to None for the legacy CSV-cost path (system catalysts without
        DB-provided pricing).

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        self.name: str = name
        self.loading_mg_per_cm2: float = loading_mg_per_cm2
        self.contact_resistance: float = contact_resistance
        self.active_catalyst_fraction: float = active_catalyst_fraction
        self.I0_anode_standard_t0: float = I0_anode_standard_t0
        self.I0_inf_anode_60C_t0: float = I0_inf_anode_60C_t0
        self.peak_loss_rate: float = peak_loss_rate
        self.potential_step_dissolution: float = potential_step_dissolution
        self.shutdown_degradation_factor: float = shutdown_degradation_factor
        self.HFR_growth_const: float = HFR_growth_const
        self.operating_temperature_K: float = operating_temperature_K
        self.initial_loading: float = self.loading_mg_per_cm2
        self.grc_thickness_cm3_per_mg: float | None = grc_thickness_cm3_per_mg
        self.grc_kinetic_constant: float | None = grc_kinetic_constant
        self.cost_usd_per_g: float | None = cost_usd_per_g
        self.recycling_fraction: float | None = recycling_fraction

    def exchange_current_method(self, operating_temperature_K: float) -> float:
        """Exchange current at given operating temperature.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        exchange_current = Exchange_current_func(
            self.I0_anode_standard_t0,
            self.I0_inf_anode_60C_t0,
            self.loading_mg_per_cm2,
            operating_temperature_K,
            self.active_catalyst_fraction,
        )
        return exchange_current

    def loading_loss_method(
        self,
        time_interval_h: float,
        current_density: float,
        previous_current_density: float,
        Anode_overpotential: float,
    ) -> float:
        """Apply one hour of loading loss; returns the new loading.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        loading_loss = Loading_loss_func(
            self.peak_loss_rate,
            self.potential_step_dissolution,
            Anode_overpotential,
            time_interval_h,
            current_density,
            previous_current_density,
        )
        self.loading_mg_per_cm2 -= loading_loss
        return self.loading_mg_per_cm2

    def shutdown_degradation_method(
        self, current_density: float, previous_current_density: float | None
    ) -> float:
        """Apply shutdown-event degradation; returns new active fraction.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        active_catalyst_fraction = Shutdown_degradation_func(
            self.shutdown_degradation_factor,
            self.active_catalyst_fraction,
            current_density,
            previous_current_density,
        )
        self.active_catalyst_fraction = active_catalyst_fraction
        return active_catalyst_fraction

    def contact_resistance_growth_method(
        self, current_density: float, time_interval_h: float
    ) -> float:
        """Grow contact resistance over a time interval; returns new resistance.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        self.contact_resistance = HFR_growth_func(
            self.contact_resistance,
            self.HFR_growth_const,
            current_density,
            time_interval_h,
        )
        return self.contact_resistance

    def to_dict(self) -> dict:
        """Serializable snapshot.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        return {
            "name": self.name,
            "initial_loading_mg_per_cm2": self.initial_loading,
            "loading_mg_per_cm2": self.loading_mg_per_cm2,
            "contact_resistance": self.contact_resistance,
            "active_catalyst_fraction": self.active_catalyst_fraction,
            "I0_anode_standard_t0": self.I0_anode_standard_t0,
            "I0_inf_anode_60C_t0": self.I0_inf_anode_60C_t0,
            "peak_loss_rate": self.peak_loss_rate,
            "potential_step_dissolution": self.potential_step_dissolution,
            "shutdown_degradation_factor": self.shutdown_degradation_factor,
            "HFR_growth_const": self.HFR_growth_const,
            "grc_thickness_cm3_per_mg": self.grc_thickness_cm3_per_mg,
            "grc_kinetic_constant": self.grc_kinetic_constant,
            "cost_usd_per_g": self.cost_usd_per_g,
            "recycling_fraction": self.recycling_fraction,
        }
