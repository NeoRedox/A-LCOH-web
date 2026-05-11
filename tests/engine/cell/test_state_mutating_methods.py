"""Sanity tests for the state-mutating methods on Membrane and Catalyst.

Each test fixes the result of a single method call to a golden literal computed
from the migrated module. The literals lock the behavior across future refactors.

Note on loading_loss_method inputs: Anode_overpotential=0.33 is used instead of
2.0 because at 2.0 the Gaussian loss term falls below float64 machine epsilon
(~5e-30), making 1.0 - loss == 1.0 in float64.  At 0.33 (the Gaussian peak) the
loss is ~0.0045 mg/cm², producing an observable and testable change.
"""
from __future__ import annotations

import math

from app.engine.cell.catalyst import Catalyst
from app.engine.cell.membrane import Membrane


def _fresh_membrane() -> Membrane:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    return Membrane(
        name="test",
        initial_thickness_cm=0.005,
        density=2.0,
        FRR_list=[0.0, 0.000244, 0.000488, 0.000732, 0.000976],
        operating_temperature_K=333.0,
    )


def _fresh_catalyst() -> Catalyst:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    return Catalyst(
        name="Iridium",
        loading_mg_per_cm2=1.0,
        contact_resistance=0.08,
        active_catalyst_fraction=1.0,
        I0_anode_standard_t0=1.6e-5,
        I0_inf_anode_60C_t0=0.0009,
        peak_loss_rate=4.5,
        potential_step_dissolution=0.5,
        shutdown_degradation_factor=0.999,
        HFR_growth_const=5e-8,
        operating_temperature_K=333.0,
    )


def test_membrane_degrade_method_reduces_thickness_to_golden() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    m = _fresh_membrane()
    m.degrade_method(1.0, 8760)
    assert math.isclose(m.thickness_cm, -2.13244, rel_tol=1e-12)
    assert m.thickness_cm < 0.005


def test_catalyst_loading_loss_method_reduces_loading_to_golden() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    c = _fresh_catalyst()
    new_loading = c.loading_loss_method(1.0, 1.5, 1.4, 0.33)
    assert math.isclose(new_loading, 0.9955, rel_tol=1e-12)
    assert c.loading_mg_per_cm2 == new_loading
    assert new_loading < 1.0


def test_catalyst_shutdown_degradation_method_reduces_active_fraction() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    c = _fresh_catalyst()
    new_active = c.shutdown_degradation_method(0.0, 0.5)
    assert math.isclose(new_active, 0.999, rel_tol=1e-12)
    assert c.active_catalyst_fraction == new_active
    assert new_active < 1.0


def test_catalyst_contact_resistance_growth_method_increases_resistance() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    c = _fresh_catalyst()
    new_cr = c.contact_resistance_growth_method(1.5, 8760)
    assert math.isclose(new_cr, 0.080657, rel_tol=1e-12)
    assert c.contact_resistance == new_cr
    assert new_cr > 0.08
