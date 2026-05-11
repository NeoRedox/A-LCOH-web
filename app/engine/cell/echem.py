"""Pure electrochemistry functions used by the cell layer.

Verbatim port of `docs/reference_code/A-LCOH-software/modules/echem.py`
(Roberto). Argument and return-tuple positions are preserved exactly; only
type hints and complexity docstrings are added. Module-level constants are
unchanged.
"""
from __future__ import annotations

import numpy as np

# Pre-computed constants
_EA_ANODE: float = 76000.0        # J/mol
_R_INV: float = 1.0 / 8.314       # 1/(J/mol/K)
_BETA_I0_LOADING: float = 1.05
_FARADAY: float = 96485.0         # C/mol


def Exchange_current_func(
    I0_anode_standard_t0: float,
    I0_inf_anode_60C_t0: float,
    loading_t: float,
    Operating_Temperature_K: float,
    active_catalyst_fraction: float = 1.0,
) -> float:
    """Exchange current density at operating temperature and loading.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    inv_T = 1.0 / Operating_Temperature_K
    ea_r = _EA_ANODE * _R_INV

    I0_anode_T_t0 = I0_anode_standard_t0 * np.exp(-ea_r * (inv_T - 1.0 / 298.0))
    I0_inf_anode_T_translated = I0_inf_anode_60C_t0 * np.exp(-ea_r * (inv_T - 1.0 / 333.0))
    I0_inf_anode_T_t0 = np.sqrt(I0_inf_anode_T_translated * I0_anode_T_t0)

    exchange_current = (
        I0_inf_anode_T_t0 * np.exp(-_BETA_I0_LOADING / loading_t) * active_catalyst_fraction
    )
    return exchange_current


_BASE_OXIDATION: float = 1e-6  # ohm*cm2/h


def HFR_growth_func(
    contact_resistance: float,
    HFR_growth_constant: float,
    currentdensity: float,
    time_interval_h: float,
) -> float:
    """HFR growth over a time interval, given current density.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    if currentdensity == 0:
        return contact_resistance + _BASE_OXIDATION * time_interval_h
    else:
        return contact_resistance + HFR_growth_constant * currentdensity * time_interval_h


# Pre-computed constants for Cell_voltage_func
_I0_CATHODE_STD: float = 0.08          # A/cm2
_EA_CATHODE: float = 18000.0           # J/mol
_STD_OER: float = 1.23                 # V
_EOC_T_CONST: float = -0.836e-3        # V/K
_ALFA: float = 0.5
_ZETA: float = 2.0
_ALFA_ZETA_F: float = _ALFA * _FARADAY * _ZETA


def Cell_voltage_func(
    exchangecurrent: float,
    currentdensity: float,
    Cell_HFR: float,
    Temperature_of_Water_K: float,
    Cathode_pressure: float,
) -> tuple[float, float, float, float, float]:
    """Full cell voltage decomposition.

    Returns `(Cell_voltage, Cell_voltage_HFR_less, Ohmic_loss,
    overpotential_in_anode, Voltage_losses)`.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    if currentdensity == 0:
        return 0.0, 0.0, 0.0, 0.0, 0.0

    RT = 8.314 * Temperature_of_Water_K
    open_circuit_potential = (
        _STD_OER
        + (Temperature_of_Water_K - 298.0) * _EOC_T_CONST
        + RT / (2.0 * _FARADAY) * np.log(Cathode_pressure)
    )

    Ohmic_loss = Cell_HFR * currentdensity

    tafel_b = RT / _ALFA_ZETA_F

    overpotential_in_anode = tafel_b * (np.log(currentdensity) - np.log(exchangecurrent))

    I0_cathode_T = _I0_CATHODE_STD * np.exp(
        -_EA_CATHODE * _R_INV * (1.0 / Temperature_of_Water_K - 1.0 / 298.0)
    )
    overpotential_in_cathode = tafel_b * (np.log(currentdensity) - np.log(I0_cathode_T))

    Cell_voltage_HFR_less = (
        open_circuit_potential + overpotential_in_anode + overpotential_in_cathode
    )
    Cell_voltage = Cell_voltage_HFR_less + Ohmic_loss
    Voltage_losses = Cell_voltage - open_circuit_potential

    return Cell_voltage, Cell_voltage_HFR_less, Ohmic_loss, overpotential_in_anode, Voltage_losses


_GAUSS_INV_2SIGMA2: float = 1.0 / (2.0 * 0.16**2)


def Loading_loss_func(
    peak_loss_rate: float,
    potential_step_dissolution: float,
    Anode_overpotential: float,
    time_interval_h: float,
    current_density: float,
    previous_current_density: float | None,
) -> float:
    """Catalyst loading loss over an hour given anodic overpotential.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    steadystatedissolution = peak_loss_rate * np.exp(
        -((Anode_overpotential - 0.33) ** 2) * _GAUSS_INV_2SIGMA2
    )
    loading_loss = steadystatedissolution * 0.001 * time_interval_h

    if current_density == previous_current_density:
        loading_loss += potential_step_dissolution * 0.001

    return loading_loss


def Membrane_degradation_func(
    membrane_thickness: float,
    FRR_list: list[float],
    current_density: float,
    time_interval_h: float,
    membrane_density: float,
    F_mass_fraction: float,
) -> float:
    """Membrane thickness after one degradation step.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    rounded_CD_t = int(round(current_density))
    FER_value = FRR_list[rounded_CD_t]
    thickness_loss = FER_value * time_interval_h / (F_mass_fraction * membrane_density)
    return membrane_thickness - thickness_loss


_NAFION_TORT: float = 1.5
_MEMBRANE_VOL_WC: float = 0.42
_CONV_MT_COEFF: float = 0.011         # m/s
_HENRY_A: float = -48.161
_HENRY_B: float = 5528.45             # K
_HENRY_C: float = 16.89
_WATER_CONC: float = 55560.0          # mol/m3
_SAT_PRESSURE_WATER: float = 10.0 ** (8.07 - 1730.0 / (233.42 + 353.0)) / 133.3  # constant at 353K


def H2_crossover_func(
    membrane_thickness: float,
    current_density: float,
    Cathode_pressure: float,
    Temperature_of_Water_K: float,
) -> tuple[float, float, float, float]:
    """Hydrogen crossover flux and derived quantities.

    Returns `(H2_CO_Flux_2 [mmol/m²/s], fraction_H2_in_O2, mols_O2, water_drag_rate)`.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    if current_density == 0:
        return 0.0, 0.0, 0.0, 0.0

    cathode_pressure_Pa = Cathode_pressure * 1e5
    inv_T = 1.0 / Temperature_of_Water_K

    diff_H2_in_water = 5e-6 * np.exp(-1980.0 * inv_T)
    effdiff_H2_in_Nafion = diff_H2_in_water * _MEMBRANE_VOL_WC / _NAFION_TORT
    Henry_const_H2_water = 0.55 * np.exp(
        _HENRY_A + _HENRY_B * inv_T + _HENRY_C * np.log(Temperature_of_Water_K * 0.01)
    )
    drag_coeff = 0.0182 * Temperature_of_Water_K - 3.0
    diffusionpath_width = membrane_thickness * 0.01 + 18e-6

    cd_10k = current_density * 10000.0
    water_drag_rate = cd_10k * drag_coeff / (_FARADAY * _WATER_CONC)
    Partial_pressure_H2_cat = cathode_pressure_Pa - _SAT_PRESSURE_WATER
    H2_saturation_conc = Henry_const_H2_water * Partial_pressure_H2_cat
    H2_CL_conc = H2_saturation_conc + cd_10k / (2.0 * _FARADAY * _CONV_MT_COEFF)
    mols_O2 = cd_10k / (_FARADAY * 4.0)

    exp_arg = (water_drag_rate / effdiff_H2_in_Nafion) * diffusionpath_width
    H2_CO_Flux_1 = water_drag_rate * H2_CL_conc / (np.exp(exp_arg) - 1.0)
    H2_CO_Flux_2 = H2_CO_Flux_1 * 1000.0
    fraction_H2_in_O2 = H2_CO_Flux_1 / (mols_O2 + H2_CO_Flux_1)

    return H2_CO_Flux_2, fraction_H2_in_O2, mols_O2, water_drag_rate


_ANODE_PRESSURE_PA: float = 5e5  # 5 bar in Pa


def H2_recombination_func(
    grc_thickness_cm3_per_mg: float | None,
    grc_kinetic_constant: float | None,
    flux_H2_inlet: float,
    flux_O2_gen: float,
    Operating_Temperature_K: float,
    add_recombination_catalyst: str,
) -> tuple[float, float]:
    """H2-in-O2 fractions before/after the recombination catalyst.

    When grc_thickness_cm3_per_mg or grc_kinetic_constant is None the
    catalyst has no GRC capability: before==after for 'No', after==0 for 'Yes'.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(1)
    """
    if flux_H2_inlet == 0:
        return 0.0, 0.0

    flux_O2_mmol = flux_O2_gen * 1000.0
    percentage_H2inO2_before_PTL = flux_H2_inlet / (flux_H2_inlet + flux_O2_mmol)

    if grc_thickness_cm3_per_mg is None or grc_kinetic_constant is None:
        if add_recombination_catalyst == "Yes":
            return percentage_H2inO2_before_PTL, 0.0
        return percentage_H2inO2_before_PTL, percentage_H2inO2_before_PTL

    exp_arg = (
        -grc_kinetic_constant
        * 1e4
        * _ANODE_PRESSURE_PA
        * grc_thickness_cm3_per_mg
        / (100.0 * 8.314 * Operating_Temperature_K)
    )
    flux_H2_outlet = flux_H2_inlet * np.exp(exp_arg)
    percentage_H2inO2_after_PTL = flux_H2_outlet / (flux_H2_outlet + flux_O2_mmol)

    if add_recombination_catalyst == "Yes":
        percentage_H2inO2_after_PTL = 0.0

    return percentage_H2inO2_before_PTL, percentage_H2inO2_after_PTL


def Shutdown_degradation_func(
    shutdown_degradation_factor: float,
    active_catalyst_fraction: float,
    current_density: float,
    previous_current_density: float | None,
) -> float:
    """Active-catalyst fraction after a shutdown event.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1)
    """
    if previous_current_density is None:
        return active_catalyst_fraction

    last_hour_cd = previous_current_density

    if last_hour_cd > 0.1 and current_density == 0:
        active_catalyst_fraction = active_catalyst_fraction * shutdown_degradation_factor

    return active_catalyst_fraction
