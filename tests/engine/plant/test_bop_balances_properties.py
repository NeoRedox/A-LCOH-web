"""EFTDD property + contract coverage for `BOP_balances` and `BOP_power_only`.

These two functions sit between `Plant_operation.hourly_operation_method`
and the per-stage components. `BOP_balances` returns the full PFD record
list + breakdown dict (consumed by stage 3 / `_extract_step3`).
`BOP_power_only` is the fast path used by the binary-search inside
`iterate_plant_setpoint_method`.

The two MUST agree on total power consumption — they evaluate the same
physics but `BOP_balances` also builds the PFD records (decoration).

# Cyclomatic complexity: each test = 1
# Algorithmic complexity: O(S) where S is compression stages
"""
from __future__ import annotations

import pytest

from app.engine.plant.bop_balances import BOP_balances, BOP_power_only


# Inputs sized for a single train at ~5 MW; mirrors `test_bop_argument_mapping.py`.
_BASE_KWARGS: dict[str, float] = dict(
    H2O_reacting_train=900.0,
    H2O_flow_train_inlet=120_000.0,
    H2O_flow_train_outlet=119_100.0,
    Temperature_H2O_outlet=65.0,
    O2_reacting_train=800.0,
    H2_reacting_train=100.0,
    Operating_Temperature_C=60.0,
    Cathode_pressure=30.0,
    Pressure_target_bar=30.0,
)


# ---------------------------------------------------------------------------
# BOP_balances contract
# ---------------------------------------------------------------------------

def test_bop_balances_returns_4_tuple() -> None:
    """Return shape: `(PFD_dicts, breakdown, total_power, compression_dict)`.
    Stage 3 indexes [2] for the scalar power and [1] for the breakdown.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    result = BOP_balances(**_BASE_KWARGS)
    assert isinstance(result, tuple) and len(result) == 4
    pfd_dicts, breakdown, total_power, comp_dict = result
    assert isinstance(pfd_dicts, list)
    assert isinstance(breakdown, dict)
    assert isinstance(total_power, float)
    assert isinstance(comp_dict, dict)


def test_bop_balances_breakdown_has_four_components() -> None:
    """The breakdown dict has exactly the four buckets the step-3
    extractor surfaces as chart series: pump, main cooler, compression,
    compression cooling.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    _, breakdown, _, _ = BOP_balances(**_BASE_KWARGS)
    expected: frozenset[str] = frozenset({
        "Pump power per train (kW)",
        "Main cooler power per train (kW)",
        "Compression power per train (kW)",
        "Compression cooling power (kW)",
    })
    assert set(breakdown.keys()) == expected


def test_bop_balances_total_power_equals_sum_of_breakdown() -> None:
    """Algebra: total = pump + main_cooler + compression + comp_cooling.
    Locks the addition; any rename of a breakdown key would silently
    drop a component from the total. Captures the chain of
    `BOP_energy_consumption = a + b + c + d`.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    _, breakdown, total_power, _ = BOP_balances(**_BASE_KWARGS)
    summed = sum(breakdown.values())
    assert total_power == pytest.approx(summed, rel=1e-12)


def test_bop_balances_eleven_pfd_records() -> None:
    """`PFD_records` is fixed at 11 streams (S-101..S-111). The
    `_extract_step3` BOP serializer keys them by hour index and the PDF
    renders the table by position. Locks the count.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    pfd_dicts, _, _, _ = BOP_balances(**_BASE_KWARGS)
    assert len(pfd_dicts) == 11
    # All stream IDs present
    stream_ids: set[str] = {d["Stream"] for d in pfd_dicts}
    assert stream_ids == {f"S-{n}" for n in range(101, 112)}


def test_bop_balances_pfd_dicts_have_canonical_keys() -> None:
    """Each PFD record has the 9 canonical keys consumed by the BOP
    streams JSON artifact + PDF report.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(N)
    """
    expected: frozenset[str] = frozenset({
        "Stream", "Components", "Phase", "Flow (kg/h)",
        "Pressure (bar)", "Temperature (C)", "Density (kg/m3)",
        "Heat capacity (kJ/kg*K)", "Enthalpy (kJ/kg)",
    })
    pfd_dicts, _, _, _ = BOP_balances(**_BASE_KWARGS)
    for d in pfd_dicts:
        assert set(d.keys()) == expected


# ---------------------------------------------------------------------------
# BOP_power_only ↔ BOP_balances consistency
# ---------------------------------------------------------------------------

def test_bop_power_only_matches_bop_balances_total() -> None:
    """The fast path must agree with the full-balance total to within
    floating-point precision. If they drift, the binary-search inside
    `iterate_plant_setpoint_method` finds a different operating point
    from what the hourly log records — a silent simulation divergence.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(S)
    """
    _, _, total_full, _ = BOP_balances(**_BASE_KWARGS)
    total_fast = BOP_power_only(**_BASE_KWARGS)
    assert total_fast == pytest.approx(total_full, rel=1e-9)


# ---------------------------------------------------------------------------
# Idle physics
# ---------------------------------------------------------------------------

def test_bop_balances_zero_h2_zero_compression_power() -> None:
    """When `H2_reacting_train == 0`, the compression chain produces
    zero kW (no gas to compress) and the main refrigeration is also
    zero (no heat to remove from a non-flowing system). Pump still
    operates because water keeps circulating.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    kwargs = dict(_BASE_KWARGS)
    kwargs["H2_reacting_train"] = 0.0
    kwargs["O2_reacting_train"] = 0.0
    kwargs["H2O_reacting_train"] = 0.0
    _, breakdown, _, _ = BOP_balances(**kwargs)
    assert breakdown["Compression power per train (kW)"] == 0.0
    assert breakdown["Main cooler power per train (kW)"] == 0.0


def test_bop_power_only_zero_h2_returns_pump_only() -> None:
    """Fast path mirrors `BOP_balances` zero-H2 semantics.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    kwargs = dict(_BASE_KWARGS)
    kwargs["H2_reacting_train"] = 0.0
    kwargs["H2O_reacting_train"] = 0.0
    total = BOP_power_only(**kwargs)
    assert total > 0  # pump still spins
    # Compare against BOP_balances which exposes the breakdown
    _, breakdown, total_balances, _ = BOP_balances(**kwargs)
    assert total == pytest.approx(total_balances, rel=1e-9)
    assert breakdown["Pump power per train (kW)"] == pytest.approx(total)


# ---------------------------------------------------------------------------
# No-compression special case (cathode P == target P)
# ---------------------------------------------------------------------------

def test_bop_no_compression_when_cathode_equals_target() -> None:
    """If `Cathode_pressure == Pressure_target_bar`, no compression
    needed → zero compression power AND zero comp-cooling power.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    kwargs = dict(_BASE_KWARGS)
    kwargs["Cathode_pressure"] = 30.0
    kwargs["Pressure_target_bar"] = 30.0
    _, breakdown, _, _ = BOP_balances(**kwargs)
    assert breakdown["Compression power per train (kW)"] == 0.0
    assert breakdown["Compression cooling power (kW)"] == 0.0


def test_bop_compression_power_positive_when_target_above_cathode() -> None:
    """If `Pressure_target_bar > Cathode_pressure`, compression power
    must be positive. Locks the direction.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    kwargs = dict(_BASE_KWARGS)
    kwargs["Cathode_pressure"] = 5.0
    kwargs["Pressure_target_bar"] = 100.0
    _, breakdown, _, _ = BOP_balances(**kwargs)
    assert breakdown["Compression power per train (kW)"] > 0


# ---------------------------------------------------------------------------
# Argument-order regression — historical bug guard
# ---------------------------------------------------------------------------

def test_bop_swapping_h2_and_o2_changes_compression_power_drastically() -> None:
    """Compression power depends on H2 mass flow (index 5 in
    BOP_power_only signature) NOT O2. The historical bug
    (`test_bop_argument_mapping.py`) swapped these, inflating
    compression power by MW(O2)/MW(H2) = 16x.

    Sanity check: swapping H2 and O2 mass flows in the call yields a
    materially different (larger) compression power — proving the
    function reads the H2 flow (not O2) for compression sizing.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(S)
    """
    kwargs_normal = dict(_BASE_KWARGS)
    kwargs_normal["Cathode_pressure"] = 5.0
    kwargs_normal["Pressure_target_bar"] = 100.0
    _, breakdown_normal, _, _ = BOP_balances(**kwargs_normal)
    comp_normal = breakdown_normal["Compression power per train (kW)"]

    kwargs_swapped = dict(kwargs_normal)
    kwargs_swapped["H2_reacting_train"], kwargs_swapped["O2_reacting_train"] = (
        kwargs_normal["O2_reacting_train"], kwargs_normal["H2_reacting_train"],
    )
    _, breakdown_swapped, _, _ = BOP_balances(**kwargs_swapped)
    comp_swapped = breakdown_swapped["Compression power per train (kW)"]

    # If the function correctly used H2 (not O2), passing O2's mass as H2
    # (which is 8x larger here) inflates compression power roughly
    # proportionally — the two must differ by far more than rounding.
    ratio = comp_swapped / comp_normal if comp_normal > 0 else 0.0
    assert ratio > 2.0, (
        f"Swapping H2/O2 mass flows produced near-identical compression "
        f"power (ratio={ratio:.2f}); compression should depend on H2 mass."
    )
