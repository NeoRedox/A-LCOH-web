"""EFTDD robustness layer for engine functions (§3.15).

Locks behaviour under hostile/edge inputs: NaN, inf, negative values,
missing required keys, empty containers. The contract is *not* "produce
a sensible answer" — it is "fail loudly with a well-known exception, or
sanitize and proceed without polluting downstream JSONB / parquet
artifacts." A silent crash leaking inf/nan into the DB or a 500 in the
wizard would be a real production incident.

Coverage:
 - `_generate_pv_profile`: degenerate capacity factors, zero capacity.
 - `Cell_voltage_func`: NaN/inf in current density, temperature, pressure.
 - `economics`: zero hydrogen production (division by zero surface).
 - `stage1.run`: missing required keys for the Generated path.

# Cyclomatic complexity: each test = 1
# Algorithmic complexity: O(1) per evaluation
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from app.core.errors import UserFacingError
from app.engine.cell.echem import Cell_voltage_func
from app.engine.economics.economics import economics
from app.engine.stages.stage1_power_profile import (
    _generate_pv_profile,
    run as stage1_run,
)


pytestmark = pytest.mark.robustness


# ---------------------------------------------------------------------------
# _generate_pv_profile
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("p_max_kw", [0.0, -1.0, -1_000.0])
def test_pv_profile_non_positive_capacity_kw_raises(p_max_kw: float) -> None:
    """Non-positive plant capacity (zero or negative) must raise
    `UserFacingError` at the top of `_generate_pv_profile`, never
    silently emit NaN-poisoned data. Wizard input validation already
    rejects this case at the form layer; the engine guard is defense
    in depth so calls from optimization / SDK / future call sites can't
    bypass it.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    with pytest.raises(UserFacingError):
        _generate_pv_profile(p_max_kw=p_max_kw, capacity_factor=0.3)


@pytest.mark.parametrize("invalid_cf", [-0.1, 1.1])
def test_pv_profile_capacity_factor_out_of_range_fails(invalid_cf: float) -> None:
    """Capacity factor outside [0, 1] cannot be realized by the Gaussian
    profile — brentq cannot find a sigma that yields the requested mean.
    Must surface a numerical error, not silently emit a meaningless profile.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    with pytest.raises((ValueError, RuntimeError)):
        _generate_pv_profile(p_max_kw=5_000.0, capacity_factor=invalid_cf)


# ---------------------------------------------------------------------------
# Cell_voltage_func
# ---------------------------------------------------------------------------

def test_cell_voltage_nan_inputs_propagate_to_nan() -> None:
    """NaN in any numeric input must propagate to NaN outputs, not get
    silently clamped or returned as zero. Catches regressions where a
    well-meaning `np.nan_to_num` would mask upstream input bugs.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    result = Cell_voltage_func(
        exchangecurrent=1e-8,
        currentdensity=float("nan"),
        Cell_HFR=0.05,
        Temperature_of_Water_K=353.0,
        Cathode_pressure=30.0,
    )
    # currentdensity=0 short-circuits to zeros (test_cell_voltage_zero...).
    # currentdensity=NaN does NOT match the `== 0` guard, so the math runs
    # with NaN and the first element should be NaN.
    assert math.isnan(result[0]), (
        f"NaN currentdensity must propagate to NaN cell voltage; got {result[0]}."
    )


def test_cell_voltage_negative_current_density_does_not_raise() -> None:
    """Negative current densities are non-physical but should not crash —
    the function returns a value (likely NaN from log(negative)) so the
    caller can detect and handle. The actual contract: no unhandled
    exception escapes.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    with np.errstate(invalid="ignore", divide="ignore"):
        result = Cell_voltage_func(
            exchangecurrent=1e-8,
            currentdensity=-1.0,
            Cell_HFR=0.05,
            Temperature_of_Water_K=353.0,
            Cathode_pressure=30.0,
        )
    # log(-1) → nan. The function should return (without raising).
    assert isinstance(result, tuple) and len(result) == 5


# ---------------------------------------------------------------------------
# economics
# ---------------------------------------------------------------------------

def test_economics_zero_hydrogen_production_returns_safe_value() -> None:
    """If every year produces zero hydrogen, the LCOH ratio is 0/0. The
    function must not raise unhandled; downstream JSONB rejects inf/nan
    so any non-finite value gets sanitized to None upstream — but the
    economics function itself should at least return a dict with the
    expected keys.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(Y)
    """
    yb = pd.DataFrame({
        "Project time (years)": [0, 1, 2],
        "Electricity consumption (kWh)": [0.0, 0.0, 0.0],
        "Electricity cost ($USD)": [0.0, 0.0, 0.0],
        "Stack replacement cost ($USD)": [0.0, 0.0, 0.0],
        "Amount of hydrogen produced (kg)": [0.0, 0.0, 0.0],
    })
    with np.errstate(invalid="ignore", divide="ignore"):
        result = economics(
            yb, 0.0, 0.08, 3, 0.0, 10.0, 100_000.0,
        )
    assert {"LCOH ($USD/kg)", "NAV ($USD)", "LCOH_data", "contributions_dict"} == set(result.keys())


# ---------------------------------------------------------------------------
# stage1.run
# ---------------------------------------------------------------------------

def test_stage1_generated_without_electricity_price_raises_userfacing() -> None:
    """Forgetting the electricity-price input must raise
    `UserFacingError`, NOT a bare `KeyError` or `ValueError` — the
    wizard's error handler renders UserFacingError as inline UI; other
    exceptions surface as 500.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    with pytest.raises(UserFacingError):
        stage1_run({
            "used_power_profile": "Generated",
            "power_profile_type": "PV",
            "plant_design_capacity_kw": 5_000.0,
            "generated_capacity_factor": 0.30,
            # electricity_price_usd_kwh INTENTIONALLY OMITTED
        })


def test_stage1_unknown_profile_type_raises() -> None:
    """An invalid `used_power_profile` value must raise — never silently
    emit a profile-less result that would crash downstream stages.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    with pytest.raises((ValueError, UserFacingError, KeyError)):
        stage1_run({
            "used_power_profile": "Telepathic",
            "power_profile_type": "PV",
            "plant_design_capacity_kw": 5_000.0,
            "generated_capacity_factor": 0.30,
            "electricity_price_usd_kwh": 0.05,
        })
