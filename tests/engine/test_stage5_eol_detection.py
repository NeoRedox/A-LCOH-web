"""Behavioral tests for stage 5 EOL detection logic.

Aligns with `docs/reference_code/A-LCOH-software/modules/stage_5_LCOH_scenario.py`:
the degradation loop must exit when EITHER

  - the actual cell voltage exceeds the BOL reference voltage *at the same
    current density* scaled by `(1 + efficiency_degradation_percentage_of_EOL)`,
    yielding ``Stack_EOL_reason = "EOL is due to efficiency degradation"``, or
  - the membrane thickness drops below ``0.3 * initial_thickness_cm``, yielding
    ``Stack_EOL_reason = "EOL due to unsafe operation"``.

The lifetime-based max-simulation guardrail (`max_simulation_hours`) is a
local safety net added in this codebase — the refcode has no such bound.
We keep the guardrail because an infinite loop is a refcode bug.

# Cyclomatic complexity: see per-function annotations
# Algorithmic complexity: see per-function annotations
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.engine.stages import stage5_lcoh_scenario


_DEGRADATION_REFERENCE_HOUR: int = 12
_BOL_THICKNESS_CM: float = 0.008
_BOL_I0: float = 1e-8
_BOL_HFR: float = 0.05
_BOL_CD: float = 2.0
_BOL_CV: float = 1.65
_BOL_TEMP_C: float = 80.0
_BOL_PCAT: float = 30.0
_BOL_EFF_KWH_PER_KG: float = 50.0
_INPUTS_DAILY_PROFILE = [
    (float(h), float(h), -1.0, 5_000.0, 0.05) for h in range(24)
]


def _seed_bol_log() -> list[dict[str, Any]]:
    """Build 24 BOL hourly log rows that stage 5 reads as the starting state.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1) — fixed 24 entries
    """
    log: list[dict[str, Any]] = []
    for h in range(24):
        log.append({
            "Operation time (h)": h,
            "Time of the day (h)": h,
            "Current density (A/cm2)": _BOL_CD,
            "Cell voltage (V)": _BOL_CV,
            "HFR free cell voltage (V)": _BOL_CV - 0.1,
            "Membrane Thickness (cm)": _BOL_THICKNESS_CM,
            "Exchange current (A/cm2)": _BOL_I0,
            "HFR of cell (ohm*cm2)": _BOL_HFR,
            "Stack efficiency (kWh/kg H2)": _BOL_EFF_KWH_PER_KG,
            "Plant H2 generation (kg H2)": 1.0,
            "Loading (mg/cm2)": 1.5,
            "Percentage of H2 in O2 after GRC": 0.5,
            "Plant water consumption (kg H2O)": 9.0,
        })
    return log


class _FakePlant:
    """Minimal plant_obj surrogate driving stage 5's loop deterministically.

    `degradation_mode` selects which boundary the test exercises:
      - "membrane": thickness drops linearly so it crosses the 30% threshold
        well before the voltage threshold.
      - "voltage":  cell voltage rises linearly past the BOL+10% threshold
        while thickness stays at initial.
      - "stable":   neither boundary is ever crossed — exercises the guardrail.

    # Cyclomatic complexity: __init__ = 1, hourly_operation_method = 4
    # Algorithmic complexity: O(1) per appended hour
    """

    def __init__(self, degradation_mode: str) -> None:
        self.operation_simulation_log: list[dict[str, Any]] = _seed_bol_log()
        self.operating_temperature_C: float = _BOL_TEMP_C
        self.cathode_pressure: float = _BOL_PCAT
        self.stacks_per_train_obj = SimpleNamespace(
            electrolysis_cell_obj=SimpleNamespace(
                membrane_obj=SimpleNamespace(
                    initial_thickness_cm=_BOL_THICKNESS_CM,
                ),
            ),
        )
        self._mode: str = degradation_mode

    def hourly_operation_method(self, op_time: int, _hourly_tuple: tuple) -> dict[str, Any]:
        """Append one hour's row whose degradation follows `degradation_mode`.

        # Cyclomatic complexity: 4
        # Algorithmic complexity: O(1)
        """
        if self._mode == "membrane":
            thickness = max(_BOL_THICKNESS_CM - op_time * 1e-5, 0.0)
            cell_voltage = _BOL_CV
        elif self._mode == "voltage":
            thickness = _BOL_THICKNESS_CM
            cell_voltage = _BOL_CV + op_time * 1e-3
        else:
            thickness = _BOL_THICKNESS_CM
            cell_voltage = _BOL_CV
        row: dict[str, Any] = {
            "Operation time (h)": op_time,
            "Time of the day (h)": op_time % 24,
            "Current density (A/cm2)": _BOL_CD,
            "Cell voltage (V)": cell_voltage,
            "HFR free cell voltage (V)": cell_voltage - 0.1,
            "Membrane Thickness (cm)": thickness,
            "Exchange current (A/cm2)": _BOL_I0,
            "HFR of cell (ohm*cm2)": _BOL_HFR,
            "Stack efficiency (kWh/kg H2)": _BOL_EFF_KWH_PER_KG,
            "Plant H2 generation (kg H2)": 1.0,
            "Loading (mg/cm2)": 1.5,
            "Percentage of H2 in O2 after GRC": 0.5,
            "Plant water consumption (kg H2O)": 9.0,
        }
        self.operation_simulation_log.append(row)
        return row


_FAKE_CAPEX_DICT: dict[str, Any] = {
    "Operation_and_maintenance_cost": {
        "Operation_and_maintenance_cost_USD_per_year": 0.0,
    },
    "Plant_installed_cost": {"Electrolyzer_total_capex": 1_000_000.0},
}


@pytest.fixture
def stub_post_loop(monkeypatch) -> None:
    """Stub yearly_balances + economics — we only test the loop semantics.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    import pandas as pd

    def _fake_yearly_balances(*_args: Any, **_kwargs: Any) -> tuple:
        return pd.DataFrame(), 0.0, 0.0

    def _fake_economics(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {
            "LCOH ($USD/kg)": 0.0,
            "NAV ($USD)": 0.0,
            "contributions_dict": {},
            "LCOH_data": [],
        }

    monkeypatch.setattr(
        "app.engine.economics.yearly_operation.yearly_balances",
        _fake_yearly_balances,
    )
    monkeypatch.setattr(
        "app.engine.economics.economics.economics",
        _fake_economics,
    )


def test_stage5_exits_on_membrane_eol(stub_post_loop) -> None:
    """Loop exits with the membrane reason when thickness drops below 30%.

    With a 1e-5 cm/hour thinning rate, 30%·initial = 0.0024 cm is crossed
    after ~5600 hours — well before the voltage threshold and within the
    25-year max-simulation guardrail.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(N) where N is the loop iterations
    """
    plant = _FakePlant(degradation_mode="membrane")
    result = stage5_lcoh_scenario.run(
        plant_obj=plant,
        bol_yearly_hydrogen_production=1.0,
        capex_dict_result=_FAKE_CAPEX_DICT,
        operation_data_tuples_list=_INPUTS_DAILY_PROFILE,
        operation_data_length_h=24,
        inputs={
            "electrolyzer_lifetime_years": 25,
            "stack_replacement_downtime_h": 48,
            "selling_price_hydrogen_USD_per_kg": 10.0,
            "discount_rate": 0.08,
            "efficiency_degradation_percentage_of_EOL": 0.1,
        },
    )
    assert result["Stack_EOL_reason"] == "EOL due to unsafe operation", (
        f"Expected membrane EOL; got {result.get('Stack_EOL_reason')!r}"
    )
    final_thickness = plant.operation_simulation_log[-1]["Membrane Thickness (cm)"]
    assert final_thickness < 0.3 * _BOL_THICKNESS_CM, (
        f"Loop exited but thickness {final_thickness} is not below the 30% threshold."
    )


def test_stage5_exits_on_voltage_eol(stub_post_loop) -> None:
    """Loop exits with the efficiency reason when cell voltage exceeds the
    BOL reference at the same current density × (1 + pct).

    With 1e-3 V/hour voltage rise and 10% EOL threshold, the loop exits
    when the actual voltage exceeds the BOL voltage at the current cd by
    10% — should fire well before any membrane issue (thickness stays at
    initial) and well within the guardrail.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(N) where N is the loop iterations
    """
    plant = _FakePlant(degradation_mode="voltage")
    result = stage5_lcoh_scenario.run(
        plant_obj=plant,
        bol_yearly_hydrogen_production=1.0,
        capex_dict_result=_FAKE_CAPEX_DICT,
        operation_data_tuples_list=_INPUTS_DAILY_PROFILE,
        operation_data_length_h=24,
        inputs={
            "electrolyzer_lifetime_years": 25,
            "stack_replacement_downtime_h": 48,
            "selling_price_hydrogen_USD_per_kg": 10.0,
            "discount_rate": 0.08,
            "efficiency_degradation_percentage_of_EOL": 0.1,
        },
    )
    assert result["Stack_EOL_reason"] == "EOL is due to efficiency degradation", (
        f"Expected voltage EOL; got {result.get('Stack_EOL_reason')!r}"
    )
    assert result["Stack_lifetime_years"] > 0, (
        "Stack_lifetime_years must be a positive number of years."
    )
    assert "EOL_efficiency" in result, (
        "Result must include EOL_efficiency (kWh/kg H2) at the exit point."
    )


def test_stage5_guardrail_bounds_infinite_run(stub_post_loop) -> None:
    """When neither boundary is crossed, the loop stops at the lifetime
    guardrail rather than running forever (refcode bug we patch over).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(N) where N is the loop iterations
    """
    plant = _FakePlant(degradation_mode="stable")
    lifetime_years = 1
    result = stage5_lcoh_scenario.run(
        plant_obj=plant,
        bol_yearly_hydrogen_production=1.0,
        capex_dict_result=_FAKE_CAPEX_DICT,
        operation_data_tuples_list=_INPUTS_DAILY_PROFILE,
        operation_data_length_h=24,
        inputs={
            "electrolyzer_lifetime_years": lifetime_years,
            "stack_replacement_downtime_h": 48,
            "selling_price_hydrogen_USD_per_kg": 10.0,
            "discount_rate": 0.08,
            "efficiency_degradation_percentage_of_EOL": 0.1,
        },
    )
    # We don't pin the exact exit reason for the guardrail — only that the
    # loop didn't blow past the year * 8760 limit.
    final_hour = plant.operation_simulation_log[-1]["Operation time (h)"]
    assert final_hour <= lifetime_years * 8760 + 1, (
        f"Loop overran guardrail: final_hour={final_hour} > "
        f"{lifetime_years * 8760}"
    )
    assert result is not None


def test_stage5_eol_efficiency_reflects_final_state_on_guardrail(stub_post_loop) -> None:
    """When the loop exits via guardrail (no EOL boundary crossed),
    `EOL_efficiency` must reflect the *final* simulated efficiency, not BOL.

    Guards against the regression where `eol_efficiency` was initialized to
    the BOL value and never updated unless a break was hit, producing
    misleadingly-low EOL_efficiency reports for stable scenarios that
    actually ran for the full lifetime.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(N) where N is the loop iterations
    """
    plant = _FakePlant(degradation_mode="stable")
    bol_efficiency = plant.operation_simulation_log[_DEGRADATION_REFERENCE_HOUR]["Stack efficiency (kWh/kg H2)"]
    # Force the fake to slowly drift efficiency upward so the final value
    # is distinguishable from BOL.
    original_method = plant.hourly_operation_method

    def drift_method(op_time: int, _tuple: tuple) -> dict[str, Any]:
        row = original_method(op_time, _tuple)
        row["Stack efficiency (kWh/kg H2)"] = bol_efficiency + op_time * 1e-4
        return row

    plant.hourly_operation_method = drift_method

    result = stage5_lcoh_scenario.run(
        plant_obj=plant,
        bol_yearly_hydrogen_production=1.0,
        capex_dict_result=_FAKE_CAPEX_DICT,
        operation_data_tuples_list=_INPUTS_DAILY_PROFILE,
        operation_data_length_h=24,
        inputs={
            "electrolyzer_lifetime_years": 1,
            "stack_replacement_downtime_h": 48,
            "selling_price_hydrogen_USD_per_kg": 10.0,
            "discount_rate": 0.08,
            "efficiency_degradation_percentage_of_EOL": 0.1,
        },
    )
    final_efficiency = plant.operation_simulation_log[-1]["Stack efficiency (kWh/kg H2)"]
    assert result["EOL_efficiency"] == pytest.approx(final_efficiency), (
        f"On guardrail exit, EOL_efficiency must equal the last log entry's "
        f"efficiency ({final_efficiency}), not BOL ({bol_efficiency}); "
        f"got {result['EOL_efficiency']}."
    )
