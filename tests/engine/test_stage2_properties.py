"""EFTDD property + contract coverage for `stage2_cell_design.run`.

Pins the curve-generation contract (lengths, shapes, monotonicity) and
the result dict structure consumed by `_extract_step2` + the executor.

# Cyclomatic complexity: each test = 1
# Algorithmic complexity: O(D) where D is the number of curve divisions
"""
from __future__ import annotations

import os
from typing import Any

import pytest

from app.engine.stages.stage2_cell_design import run as stage2_run


_ENGINE_PATH: str = os.environ.get("LCOH_ENGINE_BASE_PATH", "/app/base_refcode")
# Polarization curve constants (locked against the refcode at stage_2_cell_design.py:101-114).
_CURRENT_RANGE: float = 4.0
_POL_DIVISIONS: int = 1500
_POL_EXPECTED_ROWS: int = _POL_DIVISIONS - 1
_CROSSOVER_STEP_A_PER_CM2: float = 0.25
_CROSSOVER_EXPECTED_ROWS: int = int(_CURRENT_RANGE / _CROSSOVER_STEP_A_PER_CM2) - 1


_VALID_INPUTS: dict[str, Any] = {
    "operating_temperature_C": 60.0,
    "membrane_name": "Nafion 117",
    "catalyst_name": "Iridium",
    "initial_loading_mg_per_cm2": 1.0,
    "cathode_pressure_bar": 30.0,
    "add_recombination_catalyst": "No",
}


def _run_stage2() -> dict[str, Any]:
    """Stage 2 with the standard fixture inputs.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(D)
    """
    return stage2_run(_ENGINE_PATH, _VALID_INPUTS)


def test_stage2_returns_objects_and_output() -> None:
    """Contract: top-level dict has `objects` + `output`, no leakage.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    result = _run_stage2()
    assert set(result.keys()) == {"objects", "output"}
    assert set(result["objects"].keys()) == {
        "membrane_obj", "catalyst_obj", "electrolysis_cell_obj",
    }
    assert {"membrane", "catalyst", "electrolysis_cell",
            "polarization_curve", "crossover_curve"} <= set(result["output"].keys())


def test_stage2_polarization_curve_has_expected_row_count() -> None:
    """Polarization curve loop runs `range(1, 1500)` → exactly 1499 rows.
    Any drift in division count means charts re-render at different
    resolutions silently.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    pol = _run_stage2()["output"]["polarization_curve"]
    assert len(pol["Current density"]) == _POL_EXPECTED_ROWS


def test_stage2_polarization_curve_current_density_is_strictly_increasing() -> None:
    """The X axis of the chart must be monotonic — guards against any
    refactor that flips loop direction or duplicates a row.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N) where N is the row count
    """
    cd = _run_stage2()["output"]["polarization_curve"]["Current density"]
    for i in range(1, len(cd)):
        assert cd[i] > cd[i - 1], f"CD not strictly increasing at index {i}."


def test_stage2_polarization_curve_cell_voltage_dominates_hfr_free() -> None:
    """At any current density, full cell voltage = HFR-free + ohmic loss
    where ohmic ≥ 0. So `Cell Voltage (V) ≥ HFR free Voltage (V)` at every
    sample point.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N)
    """
    pol = _run_stage2()["output"]["polarization_curve"]
    for v_cell, v_hfr_free in zip(pol["Cell Voltage (V)"], pol["HFR free Voltage (V)"]):
        assert v_cell >= v_hfr_free, (
            f"Cell voltage {v_cell} below HFR-free voltage {v_hfr_free} "
            "— sign convention violated."
        )


def test_stage2_polarization_ocv_locked_at_legacy_constant() -> None:
    """Open circuit voltage column is hardcoded to 1.23 V (refcode legacy
    constant — standard OER potential). Locks the constant so refactors
    that introduce a temperature-corrected OCV trigger an intentional
    review rather than silently changing the chart.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N)
    """
    pol = _run_stage2()["output"]["polarization_curve"]
    for ocv in pol["Open circuit voltage (V)"]:
        assert ocv == pytest.approx(1.23, abs=1e-9), (
            f"OCV drifted from 1.23 V legacy constant; got {ocv}."
        )


def test_stage2_crossover_curve_has_expected_row_count() -> None:
    """Crossover curve loop runs `range(1, 16)` → exactly 15 rows.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    cross = _run_stage2()["output"]["crossover_curve"]
    assert len(cross["Current density (A/cm2)"]) == _CROSSOVER_EXPECTED_ROWS


def test_stage2_crossover_grc_does_not_exceed_no_grc() -> None:
    """Gas-recombination catalyst should not INCREASE H2-in-O2 percentage
    relative to the no-GRC baseline. Locks the physical direction.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N)
    """
    cross = _run_stage2()["output"]["crossover_curve"]
    no_grc = cross["Percentage of H2 in O2 without GRC"]
    with_grc = cross["Percentage of H2 in O2 with GRC"]
    for a, b in zip(no_grc, with_grc):
        assert b <= a + 1e-9, (
            f"GRC fraction {b} exceeds no-GRC baseline {a} — GRC must reduce H2 in O2."
        )
