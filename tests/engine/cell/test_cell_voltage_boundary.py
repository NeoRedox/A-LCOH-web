"""EFTDD boundary + property coverage for `Cell_voltage_func`.

Locks the contract any electro-chemistry refactor must preserve: shape
of the return tuple, behaviour at the i=0 singularity, and monotonicity
under increasing current density. Mirrors the refcode's invariants
without re-deriving the Tafel parameters.

# Cyclomatic complexity: each test = 1
# Algorithmic complexity: O(1) per evaluation
"""
from __future__ import annotations

import pytest

from app.engine.cell.echem import Cell_voltage_func


_T_K_DEFAULT = 353.0
_HFR_DEFAULT = 0.05
_I0_DEFAULT = 1e-8
_PCAT_DEFAULT = 30.0


def test_cell_voltage_returns_five_floats() -> None:
    """Contract: result is a 5-tuple of (Vcell, Vhfr_free, ohmic, eta_anode, V_losses).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    result = Cell_voltage_func(
        _I0_DEFAULT, 1.0, _HFR_DEFAULT, _T_K_DEFAULT, _PCAT_DEFAULT,
    )
    assert isinstance(result, tuple) and len(result) == 5
    for v in result:
        assert isinstance(v, float)


def test_cell_voltage_zero_current_density_returns_zeros() -> None:
    """At i=0 the function short-circuits to all zeros. Critical because
    `log(i)` would otherwise diverge — guard is in place at the top of
    the function and we lock it.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    result = Cell_voltage_func(
        _I0_DEFAULT, 0.0, _HFR_DEFAULT, _T_K_DEFAULT, _PCAT_DEFAULT,
    )
    assert result == (0.0, 0.0, 0.0, 0.0, 0.0)


def test_cell_voltage_decomposition_is_consistent() -> None:
    """`Cell_voltage = Cell_voltage_HFR_less + Ohmic_loss` must hold to
    floating-point precision. Pure algebraic invariant.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    vcell, vhfr_less, ohmic, _eta_anode, _v_losses = Cell_voltage_func(
        _I0_DEFAULT, 2.0, _HFR_DEFAULT, _T_K_DEFAULT, _PCAT_DEFAULT,
    )
    assert vcell == pytest.approx(vhfr_less + ohmic, rel=1e-12)


def test_cell_voltage_monotonic_in_current_density() -> None:
    """Cell voltage strictly increases with current density (Tafel + ohmic
    contributions both monotonic). Breaks if either anode/cathode
    overpotential calculation flips sign.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N) where N is the number of sample points
    """
    last_v = -float("inf")
    for cd in [0.5, 1.0, 1.5, 2.0, 2.5, 3.0]:
        vcell = Cell_voltage_func(
            _I0_DEFAULT, cd, _HFR_DEFAULT, _T_K_DEFAULT, _PCAT_DEFAULT,
        )[0]
        assert vcell > last_v, (
            f"Cell voltage not increasing at cd={cd}: {vcell} <= {last_v}."
        )
        last_v = vcell


def test_cell_voltage_ohmic_loss_scales_linearly_with_hfr() -> None:
    """Ohmic loss = HFR * i. Doubling HFR at fixed i must double the ohmic
    contribution. Catches refactors that accidentally introduce non-linear
    HFR scaling.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    cd = 1.5
    _, _, ohmic_low, _, _ = Cell_voltage_func(
        _I0_DEFAULT, cd, _HFR_DEFAULT, _T_K_DEFAULT, _PCAT_DEFAULT,
    )
    _, _, ohmic_high, _, _ = Cell_voltage_func(
        _I0_DEFAULT, cd, _HFR_DEFAULT * 2, _T_K_DEFAULT, _PCAT_DEFAULT,
    )
    assert ohmic_high == pytest.approx(2 * ohmic_low, rel=1e-12)
