"""Ground-of-truth: app.engine.cell.echem vs refcode v2 echem.

Run with: pytest tests/ground_of_truth/test_echem_v2.py -m ground_of_truth
"""
from __future__ import annotations

import math
import sys

import pytest

pytestmark = pytest.mark.ground_of_truth

_V2_PATH = "/app/refcode_v2"

from app.engine.cell.echem import (
    Exchange_current_func,
    HFR_growth_func,
    Cell_voltage_func,
    Loading_loss_func,
    Membrane_degradation_func,
    H2_crossover_func,
    H2_recombination_func,
    Shutdown_degradation_func,
)


def _v2_echem():
    for k in list(sys.modules):
        if k.startswith("modules"):
            del sys.modules[k]
    if _V2_PATH not in sys.path:
        sys.path.insert(0, _V2_PATH)
    import modules.echem as m
    return m


def _close(a, b, *, rel=1e-9):
    return math.isclose(float(a), float(b), rel_tol=rel, abs_tol=1e-15)


# Mapping from v2 catalyst_name to (grc_thickness_cm3_per_mg, grc_kinetic_constant)
_GRC_PARAMS: dict[str, tuple[float, float]] = {
    "Defended Iridium": (6e-5, 5.0),
    "Iridium": (6e-5, 2.5),
    "Amplifier": (12e-5, 6.0),
}


# ── Exchange_current_func ────────────────────────────────────────────────────

@pytest.mark.parametrize("T_K", [313.0, 333.0, 353.0, 373.0])
def test_exchange_current_various_temperatures(T_K: float) -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    m = _v2_echem()
    kwargs = dict(I0_anode_standard_t0=1.6e-5, I0_inf_anode_60C_t0=9e-4,
                  loading_t=1.0, Operating_Temperature_K=T_K)
    ours = Exchange_current_func(**kwargs)
    ref = m.Exchange_current_func(**kwargs)
    assert _close(ours, ref), f"T={T_K}: ours={ours} v2={ref}"


@pytest.mark.parametrize("loading", [0.5, 1.0, 1.5, 2.0, 3.0])
def test_exchange_current_various_loadings(loading: float) -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    m = _v2_echem()
    kwargs = dict(I0_anode_standard_t0=1.6e-5, I0_inf_anode_60C_t0=9e-4,
                  loading_t=loading, Operating_Temperature_K=333.0)
    ours = Exchange_current_func(**kwargs)
    ref = m.Exchange_current_func(**kwargs)
    assert _close(ours, ref), f"loading={loading}: ours={ours} v2={ref}"


@pytest.mark.parametrize("frac", [0.5, 0.75, 1.0])
def test_exchange_current_various_active_fractions(frac: float) -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    m = _v2_echem()
    kwargs = dict(I0_anode_standard_t0=1.6e-5, I0_inf_anode_60C_t0=9e-4,
                  loading_t=1.0, Operating_Temperature_K=333.0, active_catalyst_fraction=frac)
    ours = Exchange_current_func(**kwargs)
    ref = m.Exchange_current_func(**kwargs)
    assert _close(ours, ref), f"frac={frac}: ours={ours} v2={ref}"


# ── HFR_growth_func ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("cd", [0.0, 0.5, 1.0, 1.5, 2.0])
def test_hfr_growth_various_current_densities(cd: float) -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    m = _v2_echem()
    kwargs = dict(contact_resistance=0.08, HFR_growth_constant=5e-8, currentdensity=cd, time_interval_h=1.0)
    ours = HFR_growth_func(**kwargs)
    ref = m.HFR_growth_func(**kwargs)
    assert _close(ours, ref), f"cd={cd}: ours={ours} v2={ref}"


# ── Cell_voltage_func ────────────────────────────────────────────────────────

@pytest.mark.parametrize("cd", [0.25, 0.5, 1.0, 1.5, 2.0, 3.0])
def test_cell_voltage_various_current_densities(cd: float) -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    m = _v2_echem()
    kwargs = dict(exchangecurrent=5e-4, currentdensity=cd, Cell_HFR=0.1,
                  Temperature_of_Water_K=333.0, Cathode_pressure=30.0)
    ours = Cell_voltage_func(**kwargs)
    ref = m.Cell_voltage_func(**kwargs)
    assert len(ours) == 5
    for i, (o, r) in enumerate(zip(ours, ref)):
        assert _close(o, r), f"cd={cd} element[{i}]: ours={o} v2={r}"


@pytest.mark.parametrize("pressure", [1.0, 15.0, 30.0, 60.0, 90.0])
def test_cell_voltage_various_pressures(pressure: float) -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    m = _v2_echem()
    kwargs = dict(exchangecurrent=5e-4, currentdensity=1.0, Cell_HFR=0.1,
                  Temperature_of_Water_K=333.0, Cathode_pressure=pressure)
    ours = Cell_voltage_func(**kwargs)
    ref = m.Cell_voltage_func(**kwargs)
    for i, (o, r) in enumerate(zip(ours, ref)):
        assert _close(o, r), f"pressure={pressure} element[{i}]: ours={o} v2={r}"


def test_cell_voltage_at_zero_current_returns_zeros() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    m = _v2_echem()
    ours = Cell_voltage_func(1e-4, 0.0, 0.1, 333.0, 30.0)
    ref = m.Cell_voltage_func(1e-4, 0.0, 0.1, 333.0, 30.0)
    assert ours == ref == (0.0, 0.0, 0.0, 0.0, 0.0)


# ── Loading_loss_func ────────────────────────────────────────────────────────

@pytest.mark.parametrize("anode_ov", [0.1, 0.33, 0.5, 0.8, 1.2])
def test_loading_loss_various_overpotentials(anode_ov: float) -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    m = _v2_echem()
    kwargs = dict(peak_loss_rate=4.5, potential_step_dissolution=0.5,
                  Anode_overpotential=anode_ov, time_interval_h=1.0,
                  current_density=1.5, previous_current_density=1.4)
    ours = Loading_loss_func(**kwargs)
    ref = m.Loading_loss_func(**kwargs)
    assert _close(ours, ref), f"ov={anode_ov}: ours={ours} v2={ref}"


def test_loading_loss_same_cd_triggers_step_dissolution() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    m = _v2_echem()
    kwargs = dict(peak_loss_rate=4.5, potential_step_dissolution=0.5,
                  Anode_overpotential=0.33, time_interval_h=1.0,
                  current_density=1.5, previous_current_density=1.5)
    ours = Loading_loss_func(**kwargs)
    ref = m.Loading_loss_func(**kwargs)
    assert _close(ours, ref)


# ── Membrane_degradation_func ────────────────────────────────────────────────

@pytest.mark.parametrize("cd_int", [0, 1, 2, 3, 4])
def test_membrane_degradation_various_current_densities(cd_int: int) -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    m = _v2_echem()
    FRR = [0.0, 0.000244, 0.000488, 0.000732, 0.000976]
    kwargs = dict(membrane_thickness=0.005, FRR_list=FRR, current_density=float(cd_int),
                  time_interval_h=1.0, membrane_density=2.0, F_mass_fraction=0.5)
    ours = Membrane_degradation_func(**kwargs)
    ref = m.Membrane_degradation_func(**kwargs)
    assert _close(ours, ref), f"cd={cd_int}: ours={ours} v2={ref}"


# ── H2_crossover_func ────────────────────────────────────────────────────────

@pytest.mark.parametrize("cd", [0.25, 0.5, 1.0, 1.5, 2.0])
def test_h2_crossover_various_current_densities(cd: float) -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    m = _v2_echem()
    kwargs = dict(membrane_thickness=0.005, current_density=cd,
                  Cathode_pressure=30.0, Temperature_of_Water_K=333.0)
    ours = H2_crossover_func(**kwargs)
    ref = m.H2_crossover_func(**kwargs)
    assert len(ours) == 4
    for i, (o, r) in enumerate(zip(ours, ref)):
        assert _close(o, r), f"cd={cd} element[{i}]: ours={o} v2={r}"


@pytest.mark.parametrize("pressure", [15.0, 30.0, 60.0, 90.0])
def test_h2_crossover_various_pressures(pressure: float) -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    m = _v2_echem()
    kwargs = dict(membrane_thickness=0.005, current_density=1.0,
                  Cathode_pressure=pressure, Temperature_of_Water_K=333.0)
    ours = H2_crossover_func(**kwargs)
    ref = m.H2_crossover_func(**kwargs)
    for i, (o, r) in enumerate(zip(ours, ref)):
        assert _close(o, r), f"pressure={pressure} element[{i}]: ours={o} v2={r}"


def test_h2_crossover_at_zero_returns_zeros() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    m = _v2_echem()
    ours = H2_crossover_func(0.005, 0.0, 30.0, 333.0)
    ref = m.H2_crossover_func(0.005, 0.0, 30.0, 333.0)
    assert ours == ref == (0.0, 0.0, 0.0, 0.0)


# ── H2_recombination_func ────────────────────────────────────────────────────

@pytest.mark.parametrize("cat", ["Defended Iridium", "Iridium"])
def test_h2_recombination_iridium_catalysts_match_v2(cat: str) -> None:
    """Defended Iridium and Iridium recombination match v2 exactly.

    Cyclomatic complexity: 1. Algorithmic complexity: O(1).
    """
    m = _v2_echem()
    grc_t, grc_k = _GRC_PARAMS[cat]
    ours = H2_recombination_func(
        grc_thickness_cm3_per_mg=grc_t,
        grc_kinetic_constant=grc_k,
        flux_H2_inlet=0.5,
        flux_O2_gen=0.25,
        Operating_Temperature_K=333.0,
        add_recombination_catalyst="No",
    )
    ref = m.H2_recombination_func(
        catalyst_name=cat,
        flux_H2_inlet=0.5,
        flux_O2_gen=0.25,
        Operating_Temperature_K=333.0,
        add_recombination_catalyst="No",
    )
    for i, (o, r) in enumerate(zip(ours, ref)):
        assert _close(o, r), f"cat={cat} element[{i}]: ours={o} v2={r}"


def test_h2_recombination_amplifier_matches_v2() -> None:
    """Amplifier recombination matches v2 (uses grc_thickness=12e-5 = _PLAT_SPEC_VOL*2).

    Cyclomatic complexity: 1. Algorithmic complexity: O(1).
    """
    m = _v2_echem()
    grc_t, grc_k = _GRC_PARAMS["Amplifier"]
    ours = H2_recombination_func(
        grc_thickness_cm3_per_mg=grc_t,
        grc_kinetic_constant=grc_k,
        flux_H2_inlet=0.5,
        flux_O2_gen=0.25,
        Operating_Temperature_K=333.0,
        add_recombination_catalyst="No",
    )
    ref = m.H2_recombination_func(
        catalyst_name="Amplifier",
        flux_H2_inlet=0.5,
        flux_O2_gen=0.25,
        Operating_Temperature_K=333.0,
        add_recombination_catalyst="No",
    )
    for i, (o, r) in enumerate(zip(ours, ref)):
        assert _close(o, r), f"Amplifier element[{i}]: ours={o} v2={r}"


@pytest.mark.parametrize("cat", ["Defended Iridium", "Iridium"])
def test_h2_recombination_with_grc_yes(cat: str) -> None:
    """With add_recombination_catalyst='Yes', after_GRC fraction is 0.

    Cyclomatic complexity: 1. Algorithmic complexity: O(1).
    """
    m = _v2_echem()
    grc_t, grc_k = _GRC_PARAMS[cat]
    ours = H2_recombination_func(
        grc_thickness_cm3_per_mg=grc_t,
        grc_kinetic_constant=grc_k,
        flux_H2_inlet=0.5,
        flux_O2_gen=0.25,
        Operating_Temperature_K=333.0,
        add_recombination_catalyst="Yes",
    )
    ref = m.H2_recombination_func(
        catalyst_name=cat,
        flux_H2_inlet=0.5,
        flux_O2_gen=0.25,
        Operating_Temperature_K=333.0,
        add_recombination_catalyst="Yes",
    )
    assert ours[1] == ref[1] == 0.0


def test_h2_recombination_zero_flux_returns_zeros() -> None:
    """Zero H2 inlet flux returns (0.0, 0.0) regardless of GRC params.

    Cyclomatic complexity: 1. Algorithmic complexity: O(1).
    """
    m = _v2_echem()
    ours = H2_recombination_func(
        grc_thickness_cm3_per_mg=None,
        grc_kinetic_constant=None,
        flux_H2_inlet=0.0,
        flux_O2_gen=0.25,
        Operating_Temperature_K=333.0,
        add_recombination_catalyst="No",
    )
    ref = m.H2_recombination_func("Iridium", 0.0, 0.25, 333.0, "No")
    assert ours == ref == (0.0, 0.0)


# ── Shutdown_degradation_func ────────────────────────────────────────────────

def test_shutdown_degradation_none_previous_returns_unchanged() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    m = _v2_echem()
    ours = Shutdown_degradation_func(0.999, 1.0, 0.5, None)
    ref = m.Shutdown_degradation_func(0.999, 1.0, 0.5, None)
    assert ours == ref == 1.0


def test_shutdown_degradation_high_to_zero_applies_factor() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    m = _v2_echem()
    ours = Shutdown_degradation_func(0.999, 1.0, 0.0, 0.5)
    ref = m.Shutdown_degradation_func(0.999, 1.0, 0.0, 0.5)
    assert _close(ours, ref)
    assert ours < 1.0


def test_shutdown_degradation_no_shutdown_no_change() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    m = _v2_echem()
    ours = Shutdown_degradation_func(0.999, 1.0, 1.0, 1.0)
    ref = m.Shutdown_degradation_func(0.999, 1.0, 1.0, 1.0)
    assert ours == ref == 1.0
