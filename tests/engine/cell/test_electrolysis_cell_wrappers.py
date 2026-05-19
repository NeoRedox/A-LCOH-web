"""EFTDD coverage for `Electrolysis_cell` orchestration wrappers.

`cell_voltage_method`, `h2_crossover_method`, `recombination_method`
chain `Cell_voltage_func` / `H2_crossover_func` / `H2_recombination_func`
to plant-level inputs. Their state lives in the underlying membrane +
catalyst objects.

Tested invariants:
 - 5/4/2-tuple return contracts (downstream callers index by position).
 - `cell_voltage_method` reflects live membrane state via `cell_hfr_method`.
 - `h2_crossover_method` flux DECREASES with thicker membranes (Sieverts-
   like inverse-thickness physics).
 - `recombination_method` with no GRC returns `(before, before)` —
   recombination has no effect.
 - `recombination_method` with GRC enabled returns `before ≥ after`.

# Cyclomatic complexity: each test = 1
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

import os

import pytest

from app.engine.stages.stage2_cell_design import run as stage2_run


_ENGINE_PATH: str = os.environ.get("LCOH_ENGINE_BASE_PATH", "/app/base_refcode")


def _make_cell(*, recombination: str = "No"):
    """Build a real Electrolysis_cell via stage 2.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(D) for stage 2
    """
    s2 = stage2_run(_ENGINE_PATH, {
        "operating_temperature_C": 60.0,
        "membrane_name": "Nafion 117",
        "catalyst_name": "Iridium",
        "initial_loading_mg_per_cm2": 1.0,
        "cathode_pressure_bar": 30.0,
        "add_recombination_catalyst": recombination,
    })
    return s2["objects"]["electrolysis_cell_obj"]


# ---------------------------------------------------------------------------
# Tuple contracts
# ---------------------------------------------------------------------------

def test_cell_voltage_method_returns_5_floats() -> None:
    """Train_stacks.stacks_operation_method indexes [0] and [1]; the
    polarization curve loop indexes [0], [1] also. The full 5-tuple
    shape is the public contract.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    cell = _make_cell()
    result = cell.cell_voltage_method(2.0)
    assert isinstance(result, tuple) and len(result) == 5
    for v in result:
        assert isinstance(v, float)


def test_h2_crossover_method_returns_4_floats() -> None:
    """`Train_stacks.stacks_operation_method` reads index [0] (flux)
    for crossover loss calc. Lock the 4-tuple shape and float type.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    cell = _make_cell()
    result = cell.h2_crossover_method(2.0)
    assert isinstance(result, tuple) and len(result) == 4
    for v in result:
        assert isinstance(v, float)


def test_recombination_method_returns_2_floats() -> None:
    """Stage 2's crossover curve table consumes both before- and after-
    GRC fractions. Lock the 2-tuple shape.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    cell = _make_cell()
    before, after = cell.recombination_method(2.0)
    assert isinstance(before, float) and isinstance(after, float)


# ---------------------------------------------------------------------------
# Physics invariants
# ---------------------------------------------------------------------------

def test_cell_voltage_reflects_membrane_thickness_change() -> None:
    """Reducing membrane thickness reduces HFR → reduces total cell
    voltage at fixed current density. Locks the live-state dependency
    of cell_voltage_method on the underlying membrane.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    cell = _make_cell()
    cell.membrane_obj.thickness_cm = 0.008
    v_thick = cell.cell_voltage_method(2.0)[0]
    cell.membrane_obj.thickness_cm = 0.004
    v_thin = cell.cell_voltage_method(2.0)[0]
    assert v_thin < v_thick, (
        f"Thinner membrane should produce lower V_cell; got thin={v_thin}, thick={v_thick}."
    )


def test_h2_crossover_flux_increases_when_membrane_thins() -> None:
    """Sieverts-like diffusion: thinner membrane ⇒ HIGHER H₂ crossover
    flux. Sign locked.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    cell = _make_cell()
    cell.membrane_obj.thickness_cm = 0.008
    flux_thick = cell.h2_crossover_method(2.0)[0]
    cell.membrane_obj.thickness_cm = 0.002
    flux_thin = cell.h2_crossover_method(2.0)[0]
    assert flux_thin > flux_thick


def test_recombination_no_grc_returns_identical_before_and_after() -> None:
    """With `add_recombination_catalyst="No"`, the GRC step is inert:
    H₂-in-O₂ fraction is unchanged. Locks the no-op semantics.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    cell = _make_cell(recombination="No")
    before, after = cell.recombination_method(2.0)
    assert before == pytest.approx(after, rel=1e-9), (
        f"Without GRC, before ({before}) and after ({after}) must be equal."
    )


def test_recombination_with_grc_reduces_h2_fraction() -> None:
    """With `add_recombination_catalyst="Yes"`, the GRC reduces (or at
    worst preserves) the H₂-in-O₂ percentage. Locks the physical
    direction.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    cell = _make_cell(recombination="Yes")
    before, after = cell.recombination_method(2.0)
    assert after <= before + 1e-9, (
        f"GRC must not increase H2 fraction; got before={before}, after={after}."
    )
