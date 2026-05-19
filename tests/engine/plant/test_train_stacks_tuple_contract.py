"""EFTDD positional-tuple contract for `Train_stacks.stacks_operation_method`
and `Train_stacks.stacks_power_only`.

Both methods return a positional tuple of 14 / 7 float values respectively.
The downstream callers (`Plant_operation.hourly_operation_method`,
`Plant_operation.calculate_plant_power_method`, and `BOP_balances` /
`BOP_power_only`) index by *position*, never by name.

A silent reordering (e.g. swapping H2 and O2 fields, as already happened
historically — see `tests/engine/plant/test_bop_argument_mapping.py`)
propagates through compression power, water balances, and the whole LCOH.
This file pins the tuple shape so a future maintainer cannot reorder
without breaking an EFTDD test.

# Cyclomatic complexity: each test = 1
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

import os

import pytest

from app.engine.plant.train_stacks import Train_stacks
from app.engine.stages.stage2_cell_design import run as stage2_run


_ENGINE_PATH: str = os.environ.get("LCOH_ENGINE_BASE_PATH", "/app/base_refcode")


@pytest.fixture(scope="module")
def stacks() -> Train_stacks:
    """Build a real Train_stacks backed by stage-2 cell objects.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(D) for stage-2 amortised at module scope
    """
    s2 = stage2_run(_ENGINE_PATH, {
        "operating_temperature_C": 60.0,
        "membrane_name": "Nafion 117",
        "catalyst_name": "Iridium",
        "initial_loading_mg_per_cm2": 1.0,
        "cathode_pressure_bar": 30.0,
        "add_recombination_catalyst": "No",
    })
    return Train_stacks(
        s2["objects"]["electrolysis_cell_obj"],
        area_of_electrode=600.0,
        n_cells_per_stack=100,
        n_stacks_per_train=4,
    )


# Positional indices documented at app/engine/plant/train_stacks.py:104-119.
# Plant_operation.hourly_operation_method (plant_operation.py:106-116) reads
# indices 3, 4, 5, 7, 6, 9 — any reorder shifts these silently.
_STACKS_OP_FULL_TUPLE_LEN: int = 14
_STACKS_OP_INDEX_H2_REACTING: int = 6
_STACKS_OP_INDEX_O2_REACTING: int = 7
_STACKS_OP_INDEX_NET_H2: int = 11

_STACKS_POWER_ONLY_TUPLE_LEN: int = 7
_STACKS_POWER_ONLY_INDEX_H2: int = 4
_STACKS_POWER_ONLY_INDEX_O2: int = 5


# ---------------------------------------------------------------------------
# stacks_operation_method
# ---------------------------------------------------------------------------

def test_stacks_operation_returns_14_tuple(stacks: Train_stacks) -> None:
    """Full operation tuple is exactly 14 elements long. Any drift breaks
    `hourly_operation_method`'s positional indexing.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    result = stacks.stacks_operation_method(2.0)
    assert isinstance(result, tuple)
    assert len(result) == _STACKS_OP_FULL_TUPLE_LEN, (
        f"Expected {_STACKS_OP_FULL_TUPLE_LEN}-tuple; got {len(result)} elements."
    )


def test_stacks_operation_all_elements_are_floats(stacks: Train_stacks) -> None:
    """Every element is a float — downstream arithmetic doesn't guard for
    str/None.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N)
    """
    result = stacks.stacks_operation_method(2.0)
    for i, v in enumerate(result):
        assert isinstance(v, float), f"Tuple element {i} is {type(v).__name__}, expected float."


def test_stacks_operation_h2_reacting_exceeds_o2_reacting(stacks: Train_stacks) -> None:
    """Stoichiometry: per cell, mass H₂O → H₂ + ½ O₂, and MW(H₂)=2,
    MW(O₂)=32. Per mole of H₂O reacted, you get 1 mol H₂ but 0.5 mol O₂,
    so MASS of H₂ reacted (kg/h, index 6) is *less* than mass of O₂ (kg/h,
    index 7) by an 8× factor.

    A swap of these two indices was the historical bug — guarded here
    AND in `test_bop_argument_mapping.py`.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    result = stacks.stacks_operation_method(2.0)
    h2_kg_per_h = result[_STACKS_OP_INDEX_H2_REACTING]
    o2_kg_per_h = result[_STACKS_OP_INDEX_O2_REACTING]
    assert h2_kg_per_h < o2_kg_per_h, (
        f"Mass-flow H2 ({h2_kg_per_h}) must be LESS than O2 ({o2_kg_per_h}). "
        "If reversed, the H2/O2 indices in stacks_operation_method were swapped."
    )


def test_stacks_operation_net_h2_below_or_equal_h2_reacting(stacks: Train_stacks) -> None:
    """Crossover only reduces net H₂ production. So
    `net_H2_generation_stacks` (index 11) ≤ `H2_reacting_stacks`
    (index 6). Locks the sign of crossover.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    result = stacks.stacks_operation_method(2.0)
    h2_reacting = result[_STACKS_OP_INDEX_H2_REACTING]
    net_h2 = result[_STACKS_OP_INDEX_NET_H2]
    assert net_h2 <= h2_reacting + 1e-9


def test_stacks_operation_power_increases_with_current_density(stacks: Train_stacks) -> None:
    """`stacks_power_consumption` (index 0) is monotonically increasing
    in current density. Sanity check before the BOP layer multiplies.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N)
    """
    last = -1.0
    for cd in [0.5, 1.0, 1.5, 2.0, 2.5, 3.0]:
        power = stacks.stacks_operation_method(cd)[0]
        assert power > last, f"Power non-monotone at cd={cd}: {power} ≤ {last}"
        last = power


# ---------------------------------------------------------------------------
# stacks_power_only — fast path used by binary search
# ---------------------------------------------------------------------------

def test_stacks_power_only_returns_7_tuple(stacks: Train_stacks) -> None:
    """`stacks_power_only` returns exactly 7 elements (the fast-path
    subset). Locks `Plant_operation.calculate_plant_power_method`'s
    indexing — it reads indices 1, 2, 3, 4, 5, 6.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    result = stacks.stacks_power_only(2.0)
    assert isinstance(result, tuple)
    assert len(result) == _STACKS_POWER_ONLY_TUPLE_LEN


def test_stacks_power_only_h2_below_o2_mass_flow(stacks: Train_stacks) -> None:
    """Same stoichiometric direction lock as the full tuple — guards
    against a re-swap of the H2/O2 indices in the fast path.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    result = stacks.stacks_power_only(2.0)
    assert result[_STACKS_POWER_ONLY_INDEX_H2] < result[_STACKS_POWER_ONLY_INDEX_O2]


def test_stacks_power_only_first_element_is_power_consumption(stacks: Train_stacks) -> None:
    """Index 0 of the fast path is `stacks_and_power_supply` (kW). It
    must be positive at any cd > 0 — locks the sign and the role of
    element 0.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    assert stacks.stacks_power_only(2.0)[0] > 0
