"""Regression tests for the H2/O2 argument mapping into BOP_balances.

Bug: plant_operation.py was passing tuple[6] (H2_reacting_stacks) as the
O2_reacting_train parameter to BOP_balances, and tuple[7] (O2_reacting_stacks)
as H2_reacting_train. Inherited verbatim from the reference code. Causes
inflated compression power (by O2/H2 mass ratio ≈ 8x) when compression
runs, and wrong streams in the PFD record.

The fix swaps indices [6] and [7] at the BOP_balances call site, and [4]
and [5] at the BOP_power_only call site (which mirrors the bug on the
binary-search fast path).
"""
from __future__ import annotations

from typing import Any

from app.engine.cell.catalyst import Catalyst
from app.engine.cell.electrolysis_cell import Electrolysis_cell
from app.engine.cell.membrane import Membrane
from app.engine.plant.plant_operation import Plant_operation
from app.engine.plant.train_stacks import Train_stacks


def _build_plant() -> Plant_operation:
    """Plant configured so compression is non-trivial (target > cathode).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    membrane = Membrane(
        name="N", initial_thickness_cm=0.005, density=2.0,
        FRR_list=[0.0, 0.000244], operating_temperature_K=333.0,
    )
    catalyst = Catalyst(
        name="Iridium", loading_mg_per_cm2=1.0, contact_resistance=0.08,
        active_catalyst_fraction=1.0, I0_anode_standard_t0=1.6e-5,
        I0_inf_anode_60C_t0=0.0009, peak_loss_rate=4.5,
        potential_step_dissolution=0.5, shutdown_degradation_factor=0.999,
        HFR_growth_const=5e-8, operating_temperature_K=333.0,
    )
    cell = Electrolysis_cell(
        membrane_obj=membrane, catalyst_obj=catalyst,
        cathode_pressure=30.0, add_recombination_catalyst="No",
    )
    train = Train_stacks(
        electrolysis_cell_obj=cell, area_of_electrode=1000,
        n_cells_per_stack=80, n_stacks_per_train=10,
    )
    return Plant_operation(
        stacks_per_train_obj=train, n_trains=4,
        plant_pressure_target_bar=80.0,
    )


def test_hourly_operation_passes_real_h2_mass_to_bop_balances(monkeypatch) -> None:
    """H2_reacting_train arg into BOP_balances must equal H2_reacting_stacks.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    captured: dict[str, Any] = {}

    real_bop = __import__(
        "app.engine.plant.bop_balances", fromlist=["BOP_balances"]
    ).BOP_balances

    def spy_bop_balances(
        H2O_reacting_train, H2O_flow_train_inlet, H2O_flow_train_outlet,
        Temperature_H2O_outlet, O2_reacting_train, H2_reacting_train,
        Operating_Temperature_C, Cathode_pressure, Pressure_target_bar,
    ):
        captured["H2_reacting_train"] = H2_reacting_train
        captured["O2_reacting_train"] = O2_reacting_train
        return real_bop(
            H2O_reacting_train, H2O_flow_train_inlet, H2O_flow_train_outlet,
            Temperature_H2O_outlet, O2_reacting_train, H2_reacting_train,
            Operating_Temperature_C, Cathode_pressure, Pressure_target_bar,
        )

    monkeypatch.setattr(
        "app.engine.plant.plant_operation.BOP_balances", spy_bop_balances
    )

    plant = _build_plant()
    plant_power_input = 2000.0
    plant.hourly_operation_method(0, (0.0, 0.0, 1, plant_power_input, 0.05))

    stacks_results = plant.stacks_per_train_obj.stacks_operation_method(
        plant.operating_current_density
    )
    expected_h2 = stacks_results[6]   # H2_reacting_stacks (per train_stacks.py:111)
    expected_o2 = stacks_results[7]   # O2_reacting_stacks (per train_stacks.py:112)

    # O2 mass ≈ 8× H2 mass — the two values must NOT be confused.
    assert expected_h2 > 0
    assert expected_o2 > 0
    assert expected_o2 > 5 * expected_h2, (
        "test premise: O2 mass per unit H2 should be ~8x — adjust if engine "
        "constants changed"
    )

    assert captured["H2_reacting_train"] == expected_h2, (
        f"BUG: BOP_balances received O2 mass ({captured['H2_reacting_train']}) "
        f"in the H2_reacting_train slot instead of H2 ({expected_h2})"
    )
    assert captured["O2_reacting_train"] == expected_o2


def test_setpoint_iteration_passes_real_h2_mass_to_bop_power_only(monkeypatch) -> None:
    """H2_reacting_train arg into BOP_power_only must equal H2_reacting_stacks.

    Mirror of the previous test for the binary-search fast path
    (calculate_plant_power_method -> BOP_power_only).
    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    captured: dict[str, Any] = {}

    real_bop = __import__(
        "app.engine.plant.bop_balances", fromlist=["BOP_power_only"]
    ).BOP_power_only

    def spy_bop_power_only(
        H2O_reacting_train, H2O_flow_train_inlet, H2O_flow_train_outlet,
        Temperature_H2O_outlet, O2_reacting_train, H2_reacting_train,
        Operating_Temperature_C, Cathode_pressure, Pressure_target_bar,
    ):
        captured["H2_reacting_train"] = H2_reacting_train
        captured["O2_reacting_train"] = O2_reacting_train
        return real_bop(
            H2O_reacting_train, H2O_flow_train_inlet, H2O_flow_train_outlet,
            Temperature_H2O_outlet, O2_reacting_train, H2_reacting_train,
            Operating_Temperature_C, Cathode_pressure, Pressure_target_bar,
        )

    monkeypatch.setattr(
        "app.engine.plant.plant_operation.BOP_power_only", spy_bop_power_only
    )

    plant = _build_plant()
    test_cd = 0.5
    plant.calculate_plant_power_method(test_cd)

    fast = plant.stacks_per_train_obj.stacks_power_only(test_cd)
    expected_h2 = fast[4]   # H2_reacting_stacks (per train_stacks.py:157)
    expected_o2 = fast[5]   # O2_reacting_stacks (per train_stacks.py:158)

    assert expected_h2 > 0
    assert expected_o2 > 5 * expected_h2

    assert captured["H2_reacting_train"] == expected_h2, (
        f"BUG: BOP_power_only received O2 mass ({captured['H2_reacting_train']}) "
        f"in the H2_reacting_train slot instead of H2 ({expected_h2})"
    )
    assert captured["O2_reacting_train"] == expected_o2
