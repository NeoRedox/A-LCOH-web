"""Unit tests for GRC catalyst fields and membrane property constructor params.

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import math

from app.engine.cell.catalyst import Catalyst
from app.engine.cell.membrane import Membrane

_BASE_CAT = dict(
    name="Generic",
    loading_mg_per_cm2=1.0,
    contact_resistance=0.08,
    active_catalyst_fraction=1.0,
    I0_anode_standard_t0=1.6e-5,
    I0_inf_anode_60C_t0=9e-4,
    peak_loss_rate=4.5,
    potential_step_dissolution=0.5,
    shutdown_degradation_factor=0.999,
    HFR_growth_const=5e-8,
    operating_temperature_K=333.0,
)

_BASE_MEM = dict(
    name="TestMem",
    initial_thickness_cm=0.005,
    density=2.0,
    FRR_list=[0.0, 0.001],
    operating_temperature_K=333.0,
)


def test_catalyst_grc_fields_none_by_default() -> None:
    """Catalyst without GRC params has both GRC attrs as None.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    cat = Catalyst(**_BASE_CAT)
    assert cat.grc_thickness_cm3_per_mg is None
    assert cat.grc_kinetic_constant is None


def test_membrane_f_mass_fraction_not_hardcoded() -> None:
    """f_mass_fraction from constructor is used by degrade_method, not hardcoded 0.5.

    With f=0.3, thickness loss is faster than with f=0.5 (thickness loss ∝ 1/f).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    m_default = Membrane(**_BASE_MEM, f_mass_fraction=0.5)
    m_custom = Membrane(**_BASE_MEM, f_mass_fraction=0.3)
    m_default.degrade_method(current_density=1.0, dt_h=1.0)
    m_custom.degrade_method(current_density=1.0, dt_h=1.0)
    assert m_custom.thickness_cm < m_default.thickness_cm


def test_membrane_water_content_lambda_from_constructor() -> None:
    """water_content_lambda from constructor drives conductivity_method.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    m = Membrane(**_BASE_MEM, water_content_lambda=18)
    sigma = m.conductivity_method()
    lam = 18
    expected = (0.0475 * math.log(lam) + 0.0571) * math.exp(
        1268 * (1 / 303 - 1 / 333.0)
    )
    assert math.isclose(sigma, expected, rel_tol=1e-9)


def test_recombination_without_grc_returns_same_pct_before_and_after() -> None:
    """When GRC params are None and add_recombination_catalyst='No', before == after.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.engine.cell.echem import H2_recombination_func

    before, after = H2_recombination_func(
        grc_thickness_cm3_per_mg=None,
        grc_kinetic_constant=None,
        flux_H2_inlet=0.5,
        flux_O2_gen=0.25,
        Operating_Temperature_K=333.0,
        add_recombination_catalyst="No",
    )
    expected_before = 0.5 / (0.5 + 0.25 * 1000)
    assert math.isclose(before, expected_before, rel_tol=1e-9)
    assert before == after


def test_recombination_without_grc_with_grc_yes_returns_zero_after() -> None:
    """When GRC params are None and add_recombination_catalyst='Yes', after == 0.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.engine.cell.echem import H2_recombination_func

    before, after = H2_recombination_func(
        grc_thickness_cm3_per_mg=None,
        grc_kinetic_constant=None,
        flux_H2_inlet=0.5,
        flux_O2_gen=0.25,
        Operating_Temperature_K=333.0,
        add_recombination_catalyst="Yes",
    )
    expected_before = 0.5 / (0.5 + 0.25 * 1000)
    assert math.isclose(before, expected_before, rel_tol=1e-9)
    assert after == 0.0
