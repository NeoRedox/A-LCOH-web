"""Golden tests for the cell-layer polarization and crossover curves.

Locks the migrated package to the snapshots produced by
`scripts/generate_cell_golden_snapshots.py`. If a port change introduces drift,
these tests fail and force an explicit review.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from app.engine.cell.catalyst import Catalyst
from app.engine.cell.electrolysis_cell import Electrolysis_cell
from app.engine.cell.membrane import Membrane

# Same INPUTS as scripts/generate_cell_golden_snapshots.py — must stay in sync.
INPUTS = {
    "membrane_name": "Nafion 212",
    "initial_thickness_cm": 0.005,
    "membrane_density": 2.0,
    "FRR_list": [0.0, 0.000244, 0.000488, 0.000732, 0.000976],
    "operating_temperature_K": 333.0,
    "water_content_lambda": 22,
    "catalyst_name": "Iridium",
    "loading_mg_per_cm2": 1.0,
    "contact_resistance": 0.08,
    "active_catalyst_fraction": 1.0,
    "I0_anode_standard_t0": 1.6e-5,
    "I0_inf_anode_60C_t0": 0.0009,
    "peak_loss_rate": 4.5,
    "potential_step_dissolution": 0.5,
    "shutdown_degradation_factor": 0.999,
    "HFR_growth_const": 5e-8,
    "cathode_pressure_bar": 30.0,
    "add_recombination_catalyst": "No",
    "grc_thickness_cm3_per_mg": 6e-5,
    "grc_kinetic_constant": 2.5,
}
CURRENT_RANGE = 4
DIVISIONS_POLARIZATION = 1500
CROSSOVER_STEP = 0.25
FIXTURES = Path(__file__).parent / "fixtures"


def _build_cell() -> Electrolysis_cell:
    """Construct the deterministic cell fixture.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    membrane = Membrane(
        name=INPUTS["membrane_name"],
        initial_thickness_cm=INPUTS["initial_thickness_cm"],
        density=INPUTS["membrane_density"],
        FRR_list=INPUTS["FRR_list"],
        operating_temperature_K=INPUTS["operating_temperature_K"],
        water_content_lambda=INPUTS["water_content_lambda"],
    )
    catalyst = Catalyst(
        name=INPUTS["catalyst_name"],
        loading_mg_per_cm2=INPUTS["loading_mg_per_cm2"],
        contact_resistance=INPUTS["contact_resistance"],
        active_catalyst_fraction=INPUTS["active_catalyst_fraction"],
        I0_anode_standard_t0=INPUTS["I0_anode_standard_t0"],
        I0_inf_anode_60C_t0=INPUTS["I0_inf_anode_60C_t0"],
        peak_loss_rate=INPUTS["peak_loss_rate"],
        potential_step_dissolution=INPUTS["potential_step_dissolution"],
        shutdown_degradation_factor=INPUTS["shutdown_degradation_factor"],
        HFR_growth_const=INPUTS["HFR_growth_const"],
        operating_temperature_K=INPUTS["operating_temperature_K"],
        grc_thickness_cm3_per_mg=INPUTS["grc_thickness_cm3_per_mg"],
        grc_kinetic_constant=INPUTS["grc_kinetic_constant"],
    )
    return Electrolysis_cell(
        membrane_obj=membrane,
        catalyst_obj=catalyst,
        cathode_pressure=INPUTS["cathode_pressure_bar"],
        add_recombination_catalyst=INPUTS["add_recombination_catalyst"],
    )


def test_polarization_curve_matches_golden_nafion212_pt_60c() -> None:
    """1500-point polarization curve matches the locked snapshot.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(D) where D=DIVISIONS_POLARIZATION
    """
    cell = _build_cell()
    golden = json.loads((FIXTURES / "polarization_nafion212_pt_60c.json").read_text())
    assert len(golden) == DIVISIONS_POLARIZATION - 1

    for i in range(1, DIVISIONS_POLARIZATION):
        cd = i * CURRENT_RANGE / DIVISIONS_POLARIZATION
        cv, hfr_free, _, _, _ = cell.cell_voltage_method(cd)
        row = golden[i - 1]
        assert math.isclose(row[0], cd, rel_tol=1e-12)
        assert row[1] == 1.23
        assert math.isclose(row[2], float(hfr_free), rel_tol=1e-12, abs_tol=1e-15), (
            f"row {i}: hfr_free mig={hfr_free} golden={row[2]}"
        )
        assert math.isclose(row[3], float(cv), rel_tol=1e-12, abs_tol=1e-15), (
            f"row {i}: cell_voltage mig={cv} golden={row[3]}"
        )


def test_crossover_curve_matches_golden_nafion212_pt_60c() -> None:
    """Crossover curve matches the locked snapshot.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(N) where N is crossover divisions
    """
    cell = _build_cell()
    golden = json.loads((FIXTURES / "crossover_nafion212_pt_60c.json").read_text())
    divisions_co = int(CURRENT_RANGE / CROSSOVER_STEP)
    assert len(golden) == divisions_co - 1

    for k in range(1, divisions_co):
        cd = k * CROSSOVER_STEP
        h2_flux, _frac, _mols, _ = cell.h2_crossover_method(cd)
        pct_before, pct_after = cell.recombination_method(cd)
        row = golden[k - 1]
        assert math.isclose(row[0], cd, rel_tol=1e-12)
        assert math.isclose(row[1], float(h2_flux), rel_tol=1e-12, abs_tol=1e-15), (
            f"row {k}: h2_flux mig={h2_flux} golden={row[1]}"
        )
        assert math.isclose(row[2], float(pct_before), rel_tol=1e-12, abs_tol=1e-15)
        assert math.isclose(row[3], float(pct_after), rel_tol=1e-12, abs_tol=1e-15)
