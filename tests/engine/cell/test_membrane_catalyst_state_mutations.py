"""EFTDD property coverage for the in-place state mutations of `Membrane`
and `Catalyst`.

These two classes carry the *only* mutable physical state in the engine:
membrane thickness and catalyst loading. Every hour of stage 5
re-degrades them through `degrade_method` / `loading_loss_method` /
`contact_resistance_growth_method`. A sign flip in any of those
formulas would silently invert degradation (regeneration), letting
scenarios run forever.

These tests pin:
 - Monotonicity (thickness ≥ 0 monotone non-increasing, loading
   monotone non-increasing).
 - Initial-state fidelity (`initial_*` attributes are preserved across
   degradation events).
 - Idle physics (cd=0 → no degradation step).

# Cyclomatic complexity: each test = 1
# Algorithmic complexity: O(N) where N is the iteration count
"""
from __future__ import annotations

from typing import Any

import pytest

from app.engine.cell.catalyst import Catalyst
from app.engine.cell.membrane import Membrane


_T_K_DEFAULT = 353.0
_OP_TEMP_C = 60.0


def _new_membrane() -> Membrane:
    """Construct a fresh membrane with a realistic FRR list.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return Membrane(
        name="Test Nafion",
        initial_thickness_cm=0.008,
        density=2.0,
        FRR_list=[1e-9, 2e-9, 4e-9, 8e-9, 1.5e-8, 3e-8, 6e-8, 1e-7],
        operating_temperature_K=_T_K_DEFAULT,
        water_content_lambda=22.0,
        f_mass_fraction=0.5,
    )


def _new_catalyst() -> Catalyst:
    """Construct a fresh catalyst with realistic dissolution constants.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return Catalyst(
        name="Test Iridium",
        loading_mg_per_cm2=1.0,
        contact_resistance=0.05,
        active_catalyst_fraction=1.0,
        I0_anode_standard_t0=1e-8,
        I0_inf_anode_60C_t0=1e-7,
        peak_loss_rate=0.01,
        potential_step_dissolution=0.001,
        shutdown_degradation_factor=0.001,
        HFR_growth_const=1e-9,
        operating_temperature_K=_T_K_DEFAULT,
        grc_thickness_cm3_per_mg=None,
        grc_kinetic_constant=None,
    )


# ---------------------------------------------------------------------------
# Membrane.degrade_method
# ---------------------------------------------------------------------------

def test_membrane_initial_thickness_preserved_after_degradation() -> None:
    """The `initial_thickness_cm` attribute is the BOL reference value
    and must NEVER mutate. Only `thickness_cm` tracks the live state.
    Stage 5 reads `initial_thickness_cm` to compute EOL threshold.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    m = _new_membrane()
    initial_snapshot = m.initial_thickness_cm
    for _ in range(50):
        m.degrade_method(current_density=2.0, dt_h=1.0)
    assert m.initial_thickness_cm == initial_snapshot


def test_membrane_thickness_strictly_decreases_under_load() -> None:
    """A loaded hour (cd>0) strictly decreases live thickness — guards
    against a sign flip that would regenerate membrane material.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N)
    """
    m = _new_membrane()
    last = m.thickness_cm
    for _ in range(20):
        m.degrade_method(current_density=2.0, dt_h=1.0)
        assert m.thickness_cm < last, (
            f"Thickness did not decrease: {last} → {m.thickness_cm}"
        )
        last = m.thickness_cm


def test_membrane_thickness_unchanged_when_idle() -> None:
    """Plant-off hour (cd=0) must not change membrane thickness. FRR
    formula multiplies by current_density, so cd=0 → degradation step = 0.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    m = _new_membrane()
    before = m.thickness_cm
    for _ in range(100):
        m.degrade_method(current_density=0.0, dt_h=1.0)
    assert m.thickness_cm == pytest.approx(before, rel=1e-12)


def test_membrane_thickness_stays_non_negative_under_extreme_load() -> None:
    """Even with high cd and many iterations, thickness must never drop
    below zero (would represent a hole through the membrane — a non-
    physical state stage 5's EOL check is supposed to catch first).

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N)
    """
    m = _new_membrane()
    for _ in range(100_000):
        m.degrade_method(current_density=3.0, dt_h=1.0)
        if m.thickness_cm <= 0:
            break
    assert m.thickness_cm >= 0, f"Thickness went negative: {m.thickness_cm}"


# ---------------------------------------------------------------------------
# Catalyst.loading_loss_method
# ---------------------------------------------------------------------------

def test_catalyst_initial_loading_preserved_after_dissolution() -> None:
    """`initial_loading` is the BOL reference and must never mutate;
    only `loading_mg_per_cm2` tracks live state. Stage 5 + step-5 KPIs
    depend on this distinction.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    c = _new_catalyst()
    initial = c.initial_loading
    for _ in range(50):
        c.loading_loss_method(
            time_interval_h=1.0, current_density=2.0,
            previous_current_density=2.0, Anode_overpotential=0.3,
        )
    assert c.initial_loading == initial


def test_catalyst_loading_monotone_non_increasing_under_load() -> None:
    """Dissolution can only remove catalyst, never add it. Under positive
    cd and Anode_overpotential, `loading_mg_per_cm2` is monotone
    non-increasing.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N)
    """
    c = _new_catalyst()
    last = c.loading_mg_per_cm2
    for _ in range(50):
        new = c.loading_loss_method(
            time_interval_h=1.0, current_density=2.0,
            previous_current_density=2.0, Anode_overpotential=0.3,
        )
        assert new <= last + 1e-12
        last = new


# ---------------------------------------------------------------------------
# Catalyst.contact_resistance_growth_method
# ---------------------------------------------------------------------------

def test_catalyst_contact_resistance_monotone_non_decreasing(
) -> None:
    """HFR growth never decreases the contact resistance — physical
    devolution only. Locks the sign of the growth constant pathway.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N)
    """
    c = _new_catalyst()
    last = c.contact_resistance
    for _ in range(50):
        new = c.contact_resistance_growth_method(current_density=2.0, time_interval_h=1.0)
        assert new >= last - 1e-12, (
            f"Contact resistance decreased: {last} → {new}."
        )
        last = new


# ---------------------------------------------------------------------------
# Catalyst.to_dict
# ---------------------------------------------------------------------------

def test_catalyst_to_dict_exposes_initial_loading_under_canonical_key() -> None:
    """`_extract_step2` and the PDF report read `initial_loading_mg_per_cm2`
    from `catalyst_obj.to_dict()`. Locks the key.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    c = _new_catalyst()
    d = c.to_dict()
    assert "initial_loading_mg_per_cm2" in d
    assert d["initial_loading_mg_per_cm2"] == c.initial_loading


# ---------------------------------------------------------------------------
# Membrane.to_dict
# ---------------------------------------------------------------------------

def test_membrane_to_dict_exposes_initial_thickness() -> None:
    """`stage5_lcoh_scenario.run` reads
    `plant_obj.stacks_per_train_obj.electrolysis_cell_obj.membrane_obj
    .initial_thickness_cm` directly — but `_extract_step2` exposes it
    via `to_dict()['initial_thickness_cm']`. Locks the surfaced key.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    m = _new_membrane()
    d = m.to_dict()
    assert "initial_thickness_cm" in d
    assert d["initial_thickness_cm"] == 0.008
