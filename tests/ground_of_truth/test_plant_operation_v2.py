"""Ground-of-truth: 24h BOL plant operation vs refcode v1 (functionally identical to v2).

Plant_operation.py v2 has an import bug on Linux (lowercase search algo name
missing from v2); v1 and v2 are functionally identical for the plant layer.
Run with: pytest tests/ground_of_truth/test_plant_operation_v2.py -m ground_of_truth

NOTE (2026-05-18): The in-app engine intentionally diverges from refcode for
scenarios where downstream H2 compression actually runs (plant_pressure_target
> cathode_pressure). The refcode (`docs/reference_code/.../Plant_operation.py:
58-64`) passes the H2/O2 stack output indices swapped into BOP_balances, which
inflates compression power by MW(O2)/MW(H2) = 8x. The in-app code corrects this
(see tests/engine/plant/test_bop_argument_mapping.py for the captured bug).
As a result, parametrized cases with target > cathode (`pressure ∈ {60, 80}`,
all power tests at default pressure=80) are expected to diverge and are
xfail'd here. Parametrized cases where target == cathode (`pressure=30`) still
match refcode and remain enforced.
"""
from __future__ import annotations

import math
import sys
from typing import Any

import pytest

pytestmark = pytest.mark.ground_of_truth

_V1_PATH = "/app/base_refcode"

from app.engine.cell.catalyst import Catalyst
from app.engine.cell.electrolysis_cell import Electrolysis_cell
from app.engine.cell.membrane import Membrane
from app.engine.plant.plant_operation import Plant_operation
from app.engine.plant.train_stacks import Train_stacks

FRR = [0.0, 0.000244, 0.000488, 0.000732, 0.000976]
_SKIP_KEYS = {"BOP energy and mass balances"}

def _close(a, b): return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-15)


def _build_our(n_trains=4, pressure=80.0, power_kw=2000.0, n_stacks=10, n_cells=80):
    m = Membrane("Nafion 212", 0.005, 2.0, FRR, 333.0)
    c = Catalyst("Iridium", 1.0, 0.08, 1.0, 1.6e-5, 9e-4, 4.5, 0.5, 0.999, 5e-8, 333.0,
                 grc_thickness_cm3_per_mg=6e-5, grc_kinetic_constant=2.5)
    cell = Electrolysis_cell(m, c, 30.0, "No")
    train = Train_stacks(cell, 1000.0, n_cells, n_stacks)
    return Plant_operation(train, n_trains, pressure)


def _build_v1(n_trains=4, pressure=80.0, n_stacks=10, n_cells=80):
    for k in list(sys.modules):
        if k.startswith("modules"):
            del sys.modules[k]
    if _V1_PATH not in sys.path:
        sys.path.insert(0, _V1_PATH)
    from modules.objects.Membrane import Membrane as M
    from modules.objects.Catalyst import Catalyst as C
    from modules.objects.Electrolysis_cell import Electrolysis_cell as E
    from modules.objects.Train_stacks import Train_stacks as TS
    from modules.objects.Plant_operation import Plant_operation as PO
    m = M("Nafion 212", 0.005, 2.0, FRR, 333.0)
    c = C("Iridium", 1.0, 0.08, 1.0, 1.6e-5, 9e-4, 4.5, 0.5, 0.999, 5e-8, 333.0)
    cell = E(m, c, 30.0, "No")
    train = TS(cell, 1000.0, n_cells, n_stacks)
    return PO(train, n_trains, pressure)


def _run_24h(plant: Any, power_kw: float = 2000.0) -> list[dict]:
    op_data = [(float(h), float(h % 24), 1, power_kw, 0.05) for h in range(24)]
    for h in range(24):
        plant.hourly_operation_method(h, op_data[h])
    return plant.operation_simulation_log


def _compare_logs(ours: list[dict], ref: list[dict]) -> list[str]:
    diffs = []
    for h in range(len(ours)):
        for key in ours[h]:
            if key in _SKIP_KEYS:
                continue
            try:
                ov, rv = float(ours[h][key]), float(ref[h][key])
            except (TypeError, ValueError, KeyError):
                continue
            if not _close(ov, rv):
                diffs.append(f"h={h} key={key!r}: ours={ov} ref={rv}")
    return diffs


_DIVERGENCE_REASON = (
    "In-app engine fixes the H2/O2 index swap in plant_operation.py "
    "(see tests/engine/plant/test_bop_argument_mapping.py). Refcode still "
    "carries the bug, so any scenario with compression diverges."
)


@pytest.mark.parametrize(
    "power_kw",
    [
        1000.0,
        pytest.param(2000.0, marks=pytest.mark.xfail(reason=_DIVERGENCE_REASON, strict=True)),
        pytest.param(5000.0, marks=pytest.mark.xfail(reason=_DIVERGENCE_REASON, strict=True)),
    ],
)
def test_24h_bol_operation_log_matches_v1_various_powers(power_kw: float) -> None:
    """24h BOL operation log matches refcode v1 at various power inputs.

    Default pressure=80, cathode=30 → compression runs → divergence at higher
    powers where the BOP energy delta materially shifts the operating point.
    Cyclomatic complexity: 3. Algorithmic complexity: O(24 * K).
    """
    our = _build_our()
    ref = _build_v1()
    our_log = _run_24h(our, power_kw)
    ref_log = _run_24h(ref, power_kw)
    diffs = _compare_logs(our_log, ref_log)
    assert not diffs, f"power={power_kw}: {diffs[:5]}"


@pytest.mark.parametrize(
    "pressure",
    [
        30.0,   # target == cathode → no compression → parity preserved
        pytest.param(60.0, marks=pytest.mark.xfail(reason=_DIVERGENCE_REASON, strict=True)),
        pytest.param(80.0, marks=pytest.mark.xfail(reason=_DIVERGENCE_REASON, strict=True)),
    ],
)
def test_24h_bol_operation_log_matches_v1_various_pressures(pressure: float) -> None:
    """24h BOL log matches refcode v1 at various plant pressures.

    Cyclomatic complexity: 3. Algorithmic complexity: O(24 * K).
    """
    our = _build_our(pressure=pressure)
    ref = _build_v1(pressure=pressure)
    our_log = _run_24h(our)
    ref_log = _run_24h(ref)
    diffs = _compare_logs(our_log, ref_log)
    assert not diffs, f"pressure={pressure}: {diffs[:5]}"


@pytest.mark.parametrize("n_trains", [1, 2, 4, 6])
@pytest.mark.xfail(reason=_DIVERGENCE_REASON, strict=True)
def test_24h_bol_n_trains_matches_v1(n_trains: int) -> None:
    """24h BOL with various n_trains matches refcode v1.

    All cases here use default pressure=80, cathode=30 → compression runs →
    diverges from refcode by design (H2/O2 swap fix).
    Cyclomatic complexity: 3. Algorithmic complexity: O(24 * K).
    """
    our = _build_our(n_trains=n_trains)
    ref = _build_v1(n_trains=n_trains)
    our_log = _run_24h(our)
    ref_log = _run_24h(ref)
    diffs = _compare_logs(our_log, ref_log)
    assert not diffs, f"n_trains={n_trains}: {diffs[:5]}"


def test_plant_total_electrode_area_matches_v1() -> None:
    """Plant.total_electrode_area matches refcode v1.

    Cyclomatic complexity: 1. Algorithmic complexity: O(1).
    """
    our = _build_our()
    ref = _build_v1()
    assert _close(our.total_electrode_area, ref.total_electrode_area)


def test_hourly_hydrogen_production_is_positive_and_plausible() -> None:
    """After 1 hour at 2000 kW, H2 production is positive and < 1000 kg/h.

    Cyclomatic complexity: 1. Algorithmic complexity: O(1).
    """
    plant = _build_our()
    op = (0.0, 0.0, 1, 2000.0, 0.05)
    plant.hourly_operation_method(0, op)
    h2 = plant.operation_simulation_log[0]["Plant H2 generation (kg H2)"]
    assert float(h2) > 0
    assert float(h2) < 1000.0
