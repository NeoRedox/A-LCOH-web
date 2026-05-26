"""Catalyst object carries cost attributes so stage 4 can price it from the DB.

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

from app.engine.cell.catalyst import Catalyst


def _make(**overrides: object) -> Catalyst:
    kwargs: dict[str, object] = dict(
        name="Foo", loading_mg_per_cm2=2.0, contact_resistance=0.04,
        active_catalyst_fraction=1.0, I0_anode_standard_t0=6.7e-7,
        I0_inf_anode_60C_t0=1.8e-4, peak_loss_rate=7.8e-3,
        potential_step_dissolution=7.8e-3, shutdown_degradation_factor=0.993,
        HFR_growth_const=1.2e-6, operating_temperature_K=353.0,
    )
    kwargs.update(overrides)
    return Catalyst(**kwargs)  # type: ignore[arg-type]


def test_catalyst_carries_cost_attributes() -> None:
    cat = _make(cost_usd_per_g=204.0, recycling_fraction=0.85)
    assert cat.cost_usd_per_g == 204.0
    assert cat.recycling_fraction == 0.85


def test_catalyst_cost_defaults_none() -> None:
    cat = _make()
    assert cat.cost_usd_per_g is None
    assert cat.recycling_fraction is None


def test_catalyst_to_dict_includes_cost() -> None:
    cat = _make(cost_usd_per_g=90.0, recycling_fraction=0.95)
    d = cat.to_dict()
    assert d["cost_usd_per_g"] == 90.0
    assert d["recycling_fraction"] == 0.95
