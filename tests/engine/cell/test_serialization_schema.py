"""Lock the `to_dict()` schemas for Membrane, Catalyst, Electrolysis_cell.

Schema drift here would break `output_extractor` and the JSONB persistence
in scenario_steps.output_summary.
"""
from __future__ import annotations

from app.engine.cell.catalyst import Catalyst
from app.engine.cell.electrolysis_cell import Electrolysis_cell
from app.engine.cell.membrane import Membrane

MEMBRANE_KEYS = {
    "name",
    "initial_thickness_cm",
    "density",
    "FRR_list",
    "operating_Temperature_K",  # note the capital T (preserved from refcode)
    "water_content_lambda",
    "f_mass_fraction",
    "conductivity_S_per_cm",   # computed at operating temperature; consumed by PDF report
}
CATALYST_KEYS = {
    "name",
    "initial_loading_mg_per_cm2",
    "loading_mg_per_cm2",
    "contact_resistance",
    "active_catalyst_fraction",
    "I0_anode_standard_t0",
    "I0_inf_anode_60C_t0",
    "peak_loss_rate",
    "potential_step_dissolution",
    "shutdown_degradation_factor",
    "HFR_growth_const",
    "grc_thickness_cm3_per_mg",
    "grc_kinetic_constant",
    "cost_usd_per_g",
    "recycling_fraction",
}
CELL_KEYS = {
    "operating_Temperature_K",
    "cathode_pressure",
    "membrane_obj",
    "catalyst_obj",
}


def test_membrane_to_dict_returns_expected_schema() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    m = Membrane(
        name="N",
        initial_thickness_cm=0.005,
        density=2.0,
        FRR_list=[0.0, 0.000244],
        operating_temperature_K=333.0,
    )
    d = m.to_dict()
    assert set(d.keys()) == MEMBRANE_KEYS


def test_membrane_to_dict_includes_conductivity_at_operating_temperature() -> None:
    """The conductivity field must be the Springer-equation result at T_op.

    Regression test for the bug where the PDF report rendered the membrane
    resistance as "N/A" because the membrane.to_dict() snapshot did not
    expose the computed conductivity (only operating_Temperature_K and
    water_content_lambda — the inputs, not the result).
    Cyclomatic complexity: 1. Algorithmic complexity: O(1).
    """
    m = Membrane(
        name="N",
        initial_thickness_cm=0.005,
        density=2.0,
        FRR_list=[0.0, 0.000244],
        operating_temperature_K=333.0,
    )
    d = m.to_dict()
    assert "conductivity_S_per_cm" in d
    assert d["conductivity_S_per_cm"] == m.conductivity_method()
    assert d["conductivity_S_per_cm"] > 0


def test_catalyst_to_dict_returns_expected_schema() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    c = Catalyst(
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
    d = c.to_dict()
    assert set(d.keys()) == CATALYST_KEYS


def test_electrolysis_cell_to_dict_returns_expected_schema() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    m = Membrane(
        name="N",
        initial_thickness_cm=0.005,
        density=2.0,
        FRR_list=[0.0, 0.000244],
        operating_temperature_K=333.0,
    )
    c = Catalyst(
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
    cell = Electrolysis_cell(
        membrane_obj=m, catalyst_obj=c, cathode_pressure=30.0, add_recombination_catalyst="No",
    )
    d = cell.to_dict()
    assert set(d.keys()) == CELL_KEYS
    assert set(d["membrane_obj"].keys()) == MEMBRANE_KEYS
    assert set(d["catalyst_obj"].keys()) == CATALYST_KEYS
