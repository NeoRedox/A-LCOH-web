"""Generate golden snapshots for the cell layer.

Flow:
1. Build a deterministic (Membrane, Catalyst, Electrolysis_cell) triple using
   the **migrated** package (`app.engine.cell.*`).
2. Compute the polarization curve (1500 points) and the crossover curve.
3. Build the same triple using the **refcode** (`modules.objects.*`) and
   compute the same curves.
4. Compare point-by-point at `rel_tol=1e-12`. Exit non-zero on any drift.
5. On success, write the snapshots to `tests/engine/cell/fixtures/`.

The script is committed to the repo so the snapshots can be regenerated
deterministically when Roberto updates the refcode upstream.

Cyclomatic complexity: documented per function
Algorithmic complexity: documented per function
"""
from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path
from typing import Any

# Fixed inputs that lock the snapshot to a single (membrane, catalyst, temperature, pressure)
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


def _build_migrated_curves() -> dict[str, Any]:
    """Build curves using the migrated `app.engine.cell` package.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(D) where D=DIVISIONS_POLARIZATION
    """
    from app.engine.cell.catalyst import Catalyst
    from app.engine.cell.electrolysis_cell import Electrolysis_cell
    from app.engine.cell.membrane import Membrane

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
    cell = Electrolysis_cell(
        membrane_obj=membrane,
        catalyst_obj=catalyst,
        cathode_pressure=INPUTS["cathode_pressure_bar"],
        add_recombination_catalyst=INPUTS["add_recombination_catalyst"],
    )

    polarization: list[list[float]] = []
    for i in range(1, DIVISIONS_POLARIZATION):
        cd = i * CURRENT_RANGE / DIVISIONS_POLARIZATION
        cv, hfr_free, _, _, _ = cell.cell_voltage_method(cd)
        polarization.append([cd, 1.23, float(hfr_free), float(cv)])

    crossover: list[list[float]] = []
    divisions_co = int(CURRENT_RANGE / CROSSOVER_STEP)
    for k in range(1, divisions_co):
        cd = k * CROSSOVER_STEP
        h2_flux, _frac, _mols, _ = cell.h2_crossover_method(cd)
        pct_before, pct_after = cell.recombination_method(cd)
        crossover.append([cd, float(h2_flux), float(pct_before), float(pct_after)])

    return {"polarization": polarization, "crossover": crossover}


def _build_refcode_curves() -> dict[str, Any]:
    """Build curves using the refcode `modules.objects.*`.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(D) where D=DIVISIONS_POLARIZATION
    """
    refcode_path = "/app/base_refcode"
    if refcode_path not in sys.path:
        sys.path.insert(0, refcode_path)
    from modules.objects.Catalyst import Catalyst as RefCatalyst
    from modules.objects.Electrolysis_cell import Electrolysis_cell as RefCell
    from modules.objects.Membrane import Membrane as RefMembrane

    membrane = RefMembrane(
        name=INPUTS["membrane_name"],
        initial_thickness_cm=INPUTS["initial_thickness_cm"],
        density=INPUTS["membrane_density"],
        FRR_list=INPUTS["FRR_list"],
        operating_temperature_K=INPUTS["operating_temperature_K"],
        water_content_lambda=INPUTS["water_content_lambda"],
    )
    catalyst = RefCatalyst(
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
    )
    cell = RefCell(
        membrane_obj=membrane,
        catalyst_obj=catalyst,
        cathode_pressure=INPUTS["cathode_pressure_bar"],
        add_recombination_catalyst=INPUTS["add_recombination_catalyst"],
    )

    polarization: list[list[float]] = []
    for i in range(1, DIVISIONS_POLARIZATION):
        cd = i * CURRENT_RANGE / DIVISIONS_POLARIZATION
        cv, hfr_free, _, _, _ = cell.Cell_voltage_method(cd)
        polarization.append([cd, 1.23, float(hfr_free), float(cv)])

    crossover: list[list[float]] = []
    divisions_co = int(CURRENT_RANGE / CROSSOVER_STEP)
    for k in range(1, divisions_co):
        cd = k * CROSSOVER_STEP
        h2_flux, _frac, _mols, _ = cell.H2_crossover_method(cd)
        pct_before, pct_after = cell.Recombination_method(cd)
        crossover.append([cd, float(h2_flux), float(pct_before), float(pct_after)])

    return {"polarization": polarization, "crossover": crossover}


def _compare(name: str, mig: list[list[float]], ref: list[list[float]], rel_tol: float) -> int:
    """Compare two curves point-by-point. Returns number of mismatches.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(N) where N is len(mig)
    """
    if len(mig) != len(ref):
        print(f"[FAIL] {name}: length mismatch mig={len(mig)} ref={len(ref)}")
        return 1
    mismatches = 0
    for idx, (m_row, r_row) in enumerate(zip(mig, ref)):
        for col, (m, r) in enumerate(zip(m_row, r_row)):
            if not math.isclose(m, r, rel_tol=rel_tol, abs_tol=1e-15):
                if mismatches < 10:
                    print(f"[FAIL] {name}[{idx}][{col}]: mig={m} ref={r}")
                mismatches += 1
    return mismatches


def main() -> int:
    """Generate, validate, and write snapshots.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(D)
    """
    out_dir = Path(__file__).resolve().parent.parent / "tests" / "engine" / "cell" / "fixtures"
    out_dir.mkdir(parents=True, exist_ok=True)

    mig = _build_migrated_curves()
    ref = _build_refcode_curves()

    total_mismatches = _compare("polarization", mig["polarization"], ref["polarization"], rel_tol=1e-12)
    total_mismatches += _compare("crossover", mig["crossover"], ref["crossover"], rel_tol=1e-12)

    if total_mismatches > 0:
        print(f"ABORT: {total_mismatches} mismatches between migrated and refcode. Snapshots NOT written.")
        return 1

    (out_dir / "polarization_nafion212_pt_60c.json").write_text(
        json.dumps(mig["polarization"], indent=2)
    )
    (out_dir / "crossover_nafion212_pt_60c.json").write_text(
        json.dumps(mig["crossover"], indent=2)
    )
    print(f"OK: snapshots written to {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
