"""Ground-of-truth: cell layer objects vs refcode v2.

Compares Membrane, Catalyst, Electrolysis_cell behavior.
Run with: pytest tests/ground_of_truth/test_cell_objects_v2.py -m ground_of_truth
"""
from __future__ import annotations

import math
import sys

import pytest

pytestmark = pytest.mark.ground_of_truth

_V2_PATH = "/app/refcode_v2"

from app.engine.cell.membrane import Membrane
from app.engine.cell.catalyst import Catalyst
from app.engine.cell.electrolysis_cell import Electrolysis_cell

FRR = [0.0, 0.000244, 0.000488, 0.000732, 0.000976]
_CELL_KW = dict(
    membrane_name="Nafion 212", initial_thickness_cm=0.005, membrane_density=2.0,
    FRR_list=FRR, operating_temperature_K=333.0, water_content_lambda=22,
    catalyst_name="Iridium", loading_mg_per_cm2=1.0, contact_resistance=0.08,
    active_catalyst_fraction=1.0, I0_anode_standard_t0=1.6e-5, I0_inf_anode_60C_t0=9e-4,
    peak_loss_rate=4.5, potential_step_dissolution=0.5, shutdown_degradation_factor=0.999,
    HFR_growth_const=5e-8, cathode_pressure_bar=30.0, add_recombination_catalyst="No",
    grc_thickness_cm3_per_mg=6e-5,
    grc_kinetic_constant=2.5,
)


def _v2_cell():
    for k in list(sys.modules):
        if k.startswith("modules"):
            del sys.modules[k]
    if _V2_PATH not in sys.path:
        sys.path.insert(0, _V2_PATH)
    from modules.objects.Membrane import Membrane as M
    from modules.objects.Catalyst import Catalyst as C
    from modules.objects.Electrolysis_cell import Electrolysis_cell as E
    return M, C, E


def _build_our():
    m = Membrane(name=_CELL_KW["membrane_name"], initial_thickness_cm=_CELL_KW["initial_thickness_cm"],
                 density=_CELL_KW["membrane_density"], FRR_list=_CELL_KW["FRR_list"],
                 operating_temperature_K=_CELL_KW["operating_temperature_K"],
                 water_content_lambda=_CELL_KW["water_content_lambda"])
    c = Catalyst(name=_CELL_KW["catalyst_name"], loading_mg_per_cm2=_CELL_KW["loading_mg_per_cm2"],
                 contact_resistance=_CELL_KW["contact_resistance"],
                 active_catalyst_fraction=_CELL_KW["active_catalyst_fraction"],
                 I0_anode_standard_t0=_CELL_KW["I0_anode_standard_t0"],
                 I0_inf_anode_60C_t0=_CELL_KW["I0_inf_anode_60C_t0"],
                 peak_loss_rate=_CELL_KW["peak_loss_rate"],
                 potential_step_dissolution=_CELL_KW["potential_step_dissolution"],
                 shutdown_degradation_factor=_CELL_KW["shutdown_degradation_factor"],
                 HFR_growth_const=_CELL_KW["HFR_growth_const"],
                 operating_temperature_K=_CELL_KW["operating_temperature_K"],
                 grc_thickness_cm3_per_mg=_CELL_KW["grc_thickness_cm3_per_mg"],
                 grc_kinetic_constant=_CELL_KW["grc_kinetic_constant"])
    cell = Electrolysis_cell(membrane_obj=m, catalyst_obj=c,
                             cathode_pressure=_CELL_KW["cathode_pressure_bar"],
                             add_recombination_catalyst=_CELL_KW["add_recombination_catalyst"])
    return m, c, cell


def _build_v2():
    M, C, E = _v2_cell()
    m = M(name=_CELL_KW["membrane_name"], initial_thickness_cm=_CELL_KW["initial_thickness_cm"],
          density=_CELL_KW["membrane_density"], FRR_list=_CELL_KW["FRR_list"],
          operating_temperature_K=_CELL_KW["operating_temperature_K"],
          water_content_lambda=_CELL_KW["water_content_lambda"])
    c = C(name=_CELL_KW["catalyst_name"], loading_mg_per_cm2=_CELL_KW["loading_mg_per_cm2"],
          contact_resistance=_CELL_KW["contact_resistance"],
          active_catalyst_fraction=_CELL_KW["active_catalyst_fraction"],
          I0_anode_standard_t0=_CELL_KW["I0_anode_standard_t0"],
          I0_inf_anode_60C_t0=_CELL_KW["I0_inf_anode_60C_t0"],
          peak_loss_rate=_CELL_KW["peak_loss_rate"],
          potential_step_dissolution=_CELL_KW["potential_step_dissolution"],
          shutdown_degradation_factor=_CELL_KW["shutdown_degradation_factor"],
          HFR_growth_const=_CELL_KW["HFR_growth_const"],
          operating_temperature_K=_CELL_KW["operating_temperature_K"])
    cell = E(membrane_obj=m, catalyst_obj=c,
             cathode_pressure=_CELL_KW["cathode_pressure_bar"],
             add_recombination_catalyst=_CELL_KW["add_recombination_catalyst"])
    return m, c, cell


def _close(a, b): return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-15)


# ── Membrane ─────────────────────────────────────────────────────────────────

def test_membrane_conductivity_matches_v2() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    our_m, _, _ = _build_our()
    ref_m, _, _ = _build_v2()
    assert _close(our_m.conductivity_method(), ref_m.conductivity_method())


def test_membrane_resistance_matches_v2() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    our_m, _, _ = _build_our()
    ref_m, _, _ = _build_v2()
    assert _close(our_m.membrane_resistance_method(), ref_m.membrane_resistance_method())


@pytest.mark.parametrize("cd_int,hours", [(1, 1.0), (2, 8760.0), (0, 100.0)])
def test_membrane_degrade_matches_v2(cd_int: int, hours: float) -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    our_m, _, _ = _build_our()
    ref_m, _, _ = _build_v2()
    our_m.degrade_method(float(cd_int), hours)
    ref_m.degrade_method(float(cd_int), hours)
    assert _close(our_m.thickness_cm, ref_m.thickness_cm), (
        f"cd={cd_int} h={hours}: ours={our_m.thickness_cm} v2={ref_m.thickness_cm}"
    )


# ── Catalyst ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("T_K", [313.0, 333.0, 353.0])
def test_catalyst_exchange_current_matches_v2(T_K: float) -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    _, our_c, _ = _build_our()
    _, ref_c, _ = _build_v2()
    assert _close(our_c.exchange_current_method(T_K), ref_c.exchange_current_method(T_K))


@pytest.mark.parametrize("cd,prev", [(1.5, 1.4), (1.5, 1.5), (0.5, 1.0)])
def test_catalyst_loading_loss_matches_v2(cd: float, prev: float) -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    _, our_c, _ = _build_our()
    _, ref_c, _ = _build_v2()
    ours = our_c.loading_loss_method(1.0, cd, prev, 0.33)
    ref = ref_c.loading_loss_method(1.0, cd, prev, 0.33)
    assert _close(ours, ref)


@pytest.mark.parametrize("cd,prev", [(0.0, 0.5), (1.0, 1.0)])
def test_catalyst_shutdown_matches_v2(cd: float, prev: float) -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    _, our_c, _ = _build_our()
    _, ref_c, _ = _build_v2()
    ours = our_c.shutdown_degradation_method(cd, prev)
    ref = ref_c.shutdown_degradation_method(cd, prev)
    assert _close(ours, ref)


@pytest.mark.parametrize("cd,hours", [(1.5, 1.0), (0.0, 100.0)])
def test_catalyst_contact_resistance_growth_matches_v2(cd: float, hours: float) -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    _, our_c, _ = _build_our()
    _, ref_c, _ = _build_v2()
    ours = our_c.contact_resistance_growth_method(cd, hours)
    ref = ref_c.contact_resistance_growth_method(cd, hours)
    assert _close(ours, ref)


# ── Electrolysis_cell ────────────────────────────────────────────────────────

def test_cell_hfr_matches_v2() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    _, _, our = _build_our()
    _, _, ref = _build_v2()
    assert _close(our.cell_hfr_method(), ref.Cell_HFR_method())


@pytest.mark.parametrize("cd", [0.5, 1.0, 1.5, 2.0])
def test_cell_voltage_method_matches_v2(cd: float) -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    _, _, our = _build_our()
    _, _, ref = _build_v2()
    ov = our.cell_voltage_method(cd)
    rv = ref.Cell_voltage_method(cd)
    for i in range(5):
        assert _close(ov[i], rv[i]), f"cd={cd} element[{i}]: ours={ov[i]} v2={rv[i]}"


@pytest.mark.parametrize("cd", [0.5, 1.0, 1.5])
def test_h2_crossover_method_matches_v2(cd: float) -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    _, _, our = _build_our()
    _, _, ref = _build_v2()
    ov = our.h2_crossover_method(cd)
    rv = ref.H2_crossover_method(cd)
    for i in range(4):
        assert _close(ov[i], rv[i]), f"cd={cd} element[{i}]: ours={ov[i]} v2={rv[i]}"


@pytest.mark.parametrize("cd", [0.5, 1.0, 1.5])
def test_recombination_method_matches_v2(cd: float) -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    _, _, our = _build_our()
    _, _, ref = _build_v2()
    ov = our.recombination_method(cd)
    rv = ref.Recombination_method(cd)
    assert _close(ov[0], rv[0]) and _close(ov[1], rv[1])
