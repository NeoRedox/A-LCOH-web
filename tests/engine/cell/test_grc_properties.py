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
