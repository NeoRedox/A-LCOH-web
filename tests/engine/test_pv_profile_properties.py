"""EFTDD property + boundary coverage for the PV profile generator.

These tests pin invariants that any correct PV synthesizer must satisfy,
not specific numeric outputs. They protect against regressions where the
profile shape, normalization, or capacity-factor inversion drifts under
refactoring.

# Cyclomatic complexity: each test = 1
# Algorithmic complexity: O(N) where N is the number of hourly bins
"""
from __future__ import annotations

import pytest

from app.engine.stages.stage1_power_profile import _generate_pv_profile


_TOL_ABS_KW = 1e-6
# 0.5% absolute tolerance on capacity factor — `_generate_pv_profile`
# searches sigma against the FINAL post-discretization, post-rescale
# 24-bin profile so the achieved CF matches the requested one to within
# brentq's xtol. Drift beyond this bound is a real regression.
_TOL_ABS_CF = 5e-3


@pytest.mark.parametrize("capacity_factor", [0.10, 0.20, 0.30, 0.40, 0.50])
def test_pv_profile_realizes_requested_capacity_factor(capacity_factor: float) -> None:
    """`mean(power) / p_max_kw ≈ capacity_factor` within the documented
    tolerance. Sigma-search runs on the discretized profile so any drift
    here is a real bug.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    p_max_kw = 5_000.0
    op_df, _ = _generate_pv_profile(p_max_kw=p_max_kw, capacity_factor=capacity_factor)
    achieved = float(op_df["Power input (kW)"].mean()) / p_max_kw
    assert achieved == pytest.approx(capacity_factor, abs=_TOL_ABS_CF), (
        f"Achieved CF={achieved} drifted beyond tolerance from requested {capacity_factor}."
    )


def test_pv_profile_peak_equals_plant_capacity() -> None:
    """Peak power exactly equals the plant capacity — the explicit rescaling
    in `_generate_pv_profile` makes this an invariant, not an approximation.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    p_max_kw = 7_500.0
    op_df, _ = _generate_pv_profile(p_max_kw=p_max_kw, capacity_factor=0.25)
    assert float(op_df["Power input (kW)"].max()) == pytest.approx(
        p_max_kw, abs=_TOL_ABS_KW,
    )


def test_pv_profile_is_zero_in_full_darkness() -> None:
    """Hours 0-4 and 21-23 fall outside the [sunrise=0.25, sunset=0.8]
    daylight window, so power must be exactly zero there. Guards against
    a Gaussian-leak regression where the curve bleeds into night hours.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    op_df, _ = _generate_pv_profile(p_max_kw=5_000.0, capacity_factor=0.3)
    night_hours = list(range(0, 5)) + list(range(21, 24))
    for h in night_hours:
        p = float(op_df.iloc[h]["Power input (kW)"])
        assert p == pytest.approx(0.0, abs=_TOL_ABS_KW), (
            f"Hour {h} (night) must be zero; got {p}."
        )


def test_pv_profile_peak_is_around_solar_noon() -> None:
    """Peak power must fall in [11, 13] — the Gaussian is centered at the
    midpoint of sunrise (0.25) and sunset (0.8), which is 0.525 of the day
    ≈ hour 12.6. Locks the symmetry of the daily curve.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(N) where N is the number of hourly bins
    """
    op_df, _ = _generate_pv_profile(p_max_kw=5_000.0, capacity_factor=0.3)
    peak_hour = int(op_df["Power input (kW)"].idxmax())
    assert 11 <= peak_hour <= 13, (
        f"Peak hour must be near solar noon; got hour {peak_hour}."
    )


def test_pv_hires_chart_preserves_peak_and_capacity_factor() -> None:
    """The hires chart series must keep the same peak power and (roughly)
    the same capacity-factor invariant as the 24-bin operation_data so the
    chart is a faithful smoother view of the same profile, not a distorted
    one.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(N) where N is the number of chart bins
    """
    p_max_kw = 5_000.0
    cf = 0.3
    op_df, hires = _generate_pv_profile(p_max_kw=p_max_kw, capacity_factor=cf)
    assert max(hires["power_kw"]) == pytest.approx(p_max_kw, abs=_TOL_ABS_KW)
    chart_cf = sum(hires["power_kw"]) / len(hires["power_kw"]) / p_max_kw
    assert chart_cf == pytest.approx(cf, abs=_TOL_ABS_CF), (
        f"Hires chart capacity factor {chart_cf} drifted from requested {cf}."
    )
