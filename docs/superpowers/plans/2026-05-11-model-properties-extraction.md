# Model Properties Extraction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move three hardcoded physical properties (`grc_thickness_cm3_per_mg`, `grc_kinetic_constant`, `f_mass_fraction`) from engine code into DB columns, so `H2_recombination_func` stops switching on catalyst names and `Membrane` gets `f_mass_fraction` from its constructor.

**Architecture:** Alembic migration adds 4 DB columns (2 nullable on `catalysts`, 2 NOT NULL with defaults on `membranes`). Engine objects gain the new attrs. `H2_recombination_func` replaces its `catalyst_name: str` param with the two GRC floats. Stage2 loaders thread the DB values down to the constructors. Golden snapshot scripts and test fixtures are updated to pass GRC params for Iridium so cross-checks still produce 0 mismatches.

**Tech Stack:** PostgreSQL + Alembic, SQLAlchemy Mapped columns, Python 3.12, pytest, Docker Compose (`devel_a_lcoh` project).

---

## File map

| Action | File |
|---|---|
| **Create** | `alembic/versions/<rev>_add_grc_and_membrane_props.py` |
| **Create** | `tests/engine/cell/test_grc_properties.py` |
| **Modify** | `app/models/catalyst.py` |
| **Modify** | `app/models/membrane.py` |
| **Modify** | `app/engine/cell/catalyst.py` |
| **Modify** | `app/engine/cell/membrane.py` |
| **Modify** | `app/engine/cell/echem.py` |
| **Modify** | `app/engine/cell/electrolysis_cell.py` |
| **Modify** | `app/engine/stages/stage2_cell_design.py` |
| **Modify** | `scripts/generate_cell_golden_snapshots.py` |
| **Modify** | `scripts/generate_plant_golden_snapshots.py` |
| **Modify** | `tests/engine/cell/test_golden_curves.py` |
| **Modify** | `tests/engine/cell/test_serialization_schema.py` |
| **Modify** | `tests/engine/test_stage5_fixes.py` |
| **Modify** | `tests/ground_of_truth/test_echem_v2.py` |
| **Modify** | `tests/ground_of_truth/test_cell_objects_v2.py` |

---

## Task 1: Alembic migration — DB schema + seed data

**Files:**
- Create: `alembic/versions/<rev>_add_grc_and_membrane_props.py`

Context: The current head migration is `fe789eb68a5a`. The migration must be created inside the running web container because Alembic needs the DB connection. We write the file manually (no autogenerate, since we know the exact DDL). The `downgrade()` is provided but per project policy `alembic downgrade` requires explicit human authorization.

- [ ] **Step 1: Generate a blank migration file**

Run inside the container:
```bash
docker exec devel_a_lcoh-lcoh-web-1 alembic revision \
  --message "add_grc_and_membrane_props"
```

Note the generated revision ID (e.g. `a1b2c3d4e5f6`). The file lands at
`alembic/versions/<rev>_add_grc_and_membrane_props.py`.

- [ ] **Step 2: Replace the generated file content**

Open the new file and replace everything after the header comments with the following (substitute the actual `revision` and `down_revision` values the generator printed):

```python
"""add grc and membrane props

Revision ID: <generated-rev>
Revises: fe789eb68a5a
Create Date: 2026-05-11

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "<generated-rev>"
down_revision: Union[str, None] = "fe789eb68a5a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # catalysts: 2 nullable GRC columns
    op.add_column(
        "catalysts",
        sa.Column(
            "grc_thickness_cm3_per_mg",
            sa.Float(),
            nullable=True,
            comment="GRC layer thickness (cm3/mg Pt). NULL = no GRC capability.",
        ),
    )
    op.add_column(
        "catalysts",
        sa.Column(
            "grc_kinetic_constant",
            sa.Float(),
            nullable=True,
            comment="H2 recombination kinetic constant. NULL = no GRC capability.",
        ),
    )

    # membranes: 2 NOT NULL columns with server defaults
    op.add_column(
        "membranes",
        sa.Column(
            "f_mass_fraction",
            sa.Float(),
            nullable=False,
            server_default="0.5",
            comment="Fluorine mass fraction (dimensionless). Nafion/PFSA: 0.5.",
        ),
    )
    op.add_column(
        "membranes",
        sa.Column(
            "water_content_lambda",
            sa.Float(),
            nullable=False,
            server_default="22.0",
            comment="Water content lambda (mol H2O / mol SO3H). Fully hydrated Nafion: 22.",
        ),
    )

    # Seed GRC values for the three catalysts that have recombination capability.
    # UPDATEs that match 0 rows (catalyst not present) are silent — no error.
    op.execute(
        "UPDATE catalysts "
        "SET grc_thickness_cm3_per_mg = 6e-5, grc_kinetic_constant = 5.0 "
        "WHERE name = 'Defended Iridium'"
    )
    op.execute(
        "UPDATE catalysts "
        "SET grc_thickness_cm3_per_mg = 6e-5, grc_kinetic_constant = 2.5 "
        "WHERE name = 'Iridium'"
    )
    op.execute(
        "UPDATE catalysts "
        "SET grc_thickness_cm3_per_mg = 12e-5, grc_kinetic_constant = 6.0 "
        "WHERE name = 'Amplifier'"
    )


def downgrade() -> None:
    op.drop_column("membranes", "water_content_lambda")
    op.drop_column("membranes", "f_mass_fraction")
    op.drop_column("catalysts", "grc_kinetic_constant")
    op.drop_column("catalysts", "grc_thickness_cm3_per_mg")
```

- [ ] **Step 3: Run the migration**

```bash
docker exec devel_a_lcoh-lcoh-web-1 alembic upgrade head
```
Expected: prints `Running upgrade fe789eb68a5a -> <rev>, add grc and membrane props` with no errors.

- [ ] **Step 4: Verify seed values**

```bash
docker exec devel_a_lcoh-lcoh-web-1 python -c "
import asyncio
from sqlalchemy import text
from app.db import async_engine

async def check():
    async with async_engine.connect() as conn:
        rows = await conn.execute(text(
            'SELECT name, grc_thickness_cm3_per_mg, grc_kinetic_constant '
            'FROM catalysts ORDER BY name'
        ))
        for r in rows:
            print(r)
        rows2 = await conn.execute(text(
            'SELECT name, f_mass_fraction, water_content_lambda FROM membranes LIMIT 3'
        ))
        for r in rows2:
            print(r)

asyncio.run(check())
"
```
Expected: Defended Iridium → `(6e-5, 5.0)`, Iridium → `(6e-5, 2.5)`, Amplifier → `(12e-5, 6.0)`. All membranes show `f_mass_fraction=0.5, water_content_lambda=22.0`.

- [ ] **Step 5: Commit**

```bash
git add alembic/versions/
git commit -m "feat: add GRC and membrane property columns (migration + seed)"
```

---

## Task 2: DB model updates (SQLAlchemy)

**Files:**
- Modify: `app/models/catalyst.py`
- Modify: `app/models/membrane.py`

These are data classes with no logic, no test required for the additions.

- [ ] **Step 1: Add GRC columns to `app/models/catalyst.py`**

After the `shutdown_degradation_factor` column and before `is_system`, add:

```python
    grc_thickness_cm3_per_mg: Mapped[Optional[float]] = mapped_column(
        Float, nullable=True, default=None,
        comment="GRC layer thickness (cm3/mg Pt). NULL = no GRC capability."
    )
    grc_kinetic_constant: Mapped[Optional[float]] = mapped_column(
        Float, nullable=True, default=None,
        comment="H2 recombination kinetic constant. NULL = no GRC capability."
    )
```

The `Optional` import is already present at the top of the file.

- [ ] **Step 2: Add property columns to `app/models/membrane.py`**

After `frr_data` and before `is_system`, add:

```python
    f_mass_fraction: Mapped[float] = mapped_column(
        Float, nullable=False, server_default="0.5",
        comment="Fluorine mass fraction (dimensionless). Nafion/PFSA: 0.5."
    )
    water_content_lambda: Mapped[float] = mapped_column(
        Float, nullable=False, server_default="22.0",
        comment="Water content lambda (mol H2O / mol SO3H). Fully hydrated Nafion: 22."
    )
```

- [ ] **Step 3: Verify the app still boots**

```bash
docker exec devel_a_lcoh-lcoh-web-1 python -c "from app.models.catalyst import Catalyst; from app.models.membrane import Membrane; print('OK')"
```
Expected: `OK`

- [ ] **Step 4: Commit**

```bash
git add app/models/catalyst.py app/models/membrane.py
git commit -m "feat: add GRC/membrane-props columns to SQLAlchemy models"
```

---

## Task 3: Engine Catalyst — GRC fields + unit test

**Files:**
- Create: `tests/engine/cell/test_grc_properties.py` (first test only)
- Modify: `app/engine/cell/catalyst.py`
- Modify: `tests/engine/cell/test_serialization_schema.py`

- [ ] **Step 1: Write the failing test**

Create `tests/engine/cell/test_grc_properties.py`:

```python
"""Unit tests for GRC catalyst fields and membrane property constructor params.

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import math

from app.engine.cell.catalyst import Catalyst
from app.engine.cell.membrane import Membrane

_BASE_CAT = dict(
    name="Generic",
    loading_mg_per_cm2=1.0,
    contact_resistance=0.08,
    active_catalyst_fraction=1.0,
    I0_anode_standard_t0=1.6e-5,
    I0_inf_anode_60C_t0=9e-4,
    peak_loss_rate=4.5,
    potential_step_dissolution=0.5,
    shutdown_degradation_factor=0.999,
    HFR_growth_const=5e-8,
    operating_temperature_K=333.0,
)

_BASE_MEM = dict(
    name="TestMem",
    initial_thickness_cm=0.005,
    density=2.0,
    FRR_list=[0.0, 0.001],
    operating_temperature_K=333.0,
)


def test_catalyst_grc_fields_none_by_default() -> None:
    """Catalyst without GRC params has both GRC attrs as None.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    cat = Catalyst(**_BASE_CAT)
    assert cat.grc_thickness_cm3_per_mg is None
    assert cat.grc_kinetic_constant is None
```

- [ ] **Step 2: Run to verify it fails**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/engine/cell/test_grc_properties.py::test_catalyst_grc_fields_none_by_default -v
```
Expected: `FAILED` — `AttributeError: 'Catalyst' object has no attribute 'grc_thickness_cm3_per_mg'`

- [ ] **Step 3: Implement — update `Catalyst.__init__` and `to_dict()`**

In `app/engine/cell/catalyst.py`, update `__init__` to accept two new optional params (add after `operating_temperature_K`):

```python
    def __init__(
        self,
        name: str,
        loading_mg_per_cm2: float,
        contact_resistance: float,
        active_catalyst_fraction: float,
        I0_anode_standard_t0: float,
        I0_inf_anode_60C_t0: float,
        peak_loss_rate: float,
        potential_step_dissolution: float,
        shutdown_degradation_factor: float,
        HFR_growth_const: float,
        operating_temperature_K: float,
        grc_thickness_cm3_per_mg: float | None = None,
        grc_kinetic_constant: float | None = None,
    ) -> None:
        """Construct a Catalyst.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        self.name: str = name
        self.loading_mg_per_cm2: float = loading_mg_per_cm2
        self.contact_resistance: float = contact_resistance
        self.active_catalyst_fraction: float = active_catalyst_fraction
        self.I0_anode_standard_t0: float = I0_anode_standard_t0
        self.I0_inf_anode_60C_t0: float = I0_inf_anode_60C_t0
        self.peak_loss_rate: float = peak_loss_rate
        self.potential_step_dissolution: float = potential_step_dissolution
        self.shutdown_degradation_factor: float = shutdown_degradation_factor
        self.HFR_growth_const: float = HFR_growth_const
        self.operating_temperature_K: float = operating_temperature_K
        self.initial_loading: float = self.loading_mg_per_cm2
        self.grc_thickness_cm3_per_mg: float | None = grc_thickness_cm3_per_mg
        self.grc_kinetic_constant: float | None = grc_kinetic_constant
```

Update `to_dict()` to include the two new fields:

```python
    def to_dict(self) -> dict:
        """Serializable snapshot.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        return {
            "name": self.name,
            "initial_loading_mg_per_cm2": self.initial_loading,
            "loading_mg_per_cm2": self.loading_mg_per_cm2,
            "contact_resistance": self.contact_resistance,
            "active_catalyst_fraction": self.active_catalyst_fraction,
            "I0_anode_standard_t0": self.I0_anode_standard_t0,
            "I0_inf_anode_60C_t0": self.I0_inf_anode_60C_t0,
            "peak_loss_rate": self.peak_loss_rate,
            "potential_step_dissolution": self.potential_step_dissolution,
            "shutdown_degradation_factor": self.shutdown_degradation_factor,
            "HFR_growth_const": self.HFR_growth_const,
            "grc_thickness_cm3_per_mg": self.grc_thickness_cm3_per_mg,
            "grc_kinetic_constant": self.grc_kinetic_constant,
        }
```

- [ ] **Step 4: Run the test — expect pass**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/engine/cell/test_grc_properties.py::test_catalyst_grc_fields_none_by_default -v
```
Expected: `PASSED`

- [ ] **Step 5: Update `CATALYST_KEYS` in `test_serialization_schema.py`**

`to_dict()` now returns 2 extra keys, so `test_catalyst_to_dict_returns_expected_schema` will fail. Add the new keys to `CATALYST_KEYS`:

```python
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
}
```

- [ ] **Step 6: Run serialization schema tests**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/engine/cell/test_serialization_schema.py -v
```
Expected: all 3 tests PASSED.

- [ ] **Step 7: Commit**

```bash
git add app/engine/cell/catalyst.py tests/engine/cell/test_grc_properties.py tests/engine/cell/test_serialization_schema.py
git commit -m "feat: add grc_thickness and grc_kinetic_constant to Catalyst engine object"
```

---

## Task 4: Engine Membrane — f_mass_fraction from constructor + unit tests

**Files:**
- Modify: `tests/engine/cell/test_grc_properties.py` (add 2 tests)
- Modify: `app/engine/cell/membrane.py`
- Modify: `tests/engine/cell/test_serialization_schema.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/engine/cell/test_grc_properties.py`:

```python
def test_membrane_f_mass_fraction_not_hardcoded() -> None:
    """f_mass_fraction from constructor is used by degrade_method, not hardcoded 0.5.

    With f=0.3, thickness loss is faster than with f=0.5 (thickness loss ∝ 1/f).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    m_default = Membrane(**_BASE_MEM, f_mass_fraction=0.5)
    m_custom = Membrane(**_BASE_MEM, f_mass_fraction=0.3)
    m_default.degrade_method(current_density=1.0, dt_h=1.0)
    m_custom.degrade_method(current_density=1.0, dt_h=1.0)
    assert m_custom.thickness_cm < m_default.thickness_cm


def test_membrane_water_content_lambda_from_constructor() -> None:
    """water_content_lambda from constructor drives conductivity_method.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    m = Membrane(**_BASE_MEM, water_content_lambda=18)
    sigma = m.conductivity_method()
    lam = 18
    expected = (0.0475 * math.log(lam) + 0.0571) * math.exp(
        1268 * (1 / 303 - 1 / 333.0)
    )
    assert math.isclose(sigma, expected, rel_tol=1e-9)
```

- [ ] **Step 2: Run to verify tests fail**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/engine/cell/test_grc_properties.py::test_membrane_f_mass_fraction_not_hardcoded tests/engine/cell/test_grc_properties.py::test_membrane_water_content_lambda_from_constructor -v
```
Expected: `test_membrane_f_mass_fraction_not_hardcoded` FAILS (because `f_mass_fraction` is still hardcoded to 0.5, so both membranes degrade identically). `test_membrane_water_content_lambda_from_constructor` PASSES (water_content_lambda was already a param, no change needed).

- [ ] **Step 3: Implement — update `Membrane.__init__` and `to_dict()`**

In `app/engine/cell/membrane.py`, add `f_mass_fraction` parameter and replace the hardcoded assignment. The full updated `__init__` signature:

```python
    def __init__(
        self,
        name: str,
        initial_thickness_cm: float,
        density: float,
        FRR_list: list[float],
        operating_temperature_K: float,
        water_content_lambda: float = 22,
        f_mass_fraction: float = 0.5,
    ) -> None:
        """Construct a Membrane.

        Cyclomatic complexity: 2
        Algorithmic complexity: O(F) where F is len(FRR_list)
        """
        self.name: str = name
        self.thickness_cm: float = initial_thickness_cm
        self.initial_thickness_cm: float = initial_thickness_cm
        self.density: float = density
        self.F_mass_fraction: float = f_mass_fraction
        self.water_content_lambda: float = water_content_lambda
        self.operating_temperature_K: float = operating_temperature_K
        self.FRR_list: np.ndarray | list[float] = np.array(FRR_list)
        if self.FRR_list[0] != 0:
            self.FRR_list = np.insert(self.FRR_list, 0, 0).tolist()
```

(The only change to the body is `self.F_mass_fraction: float = f_mass_fraction` instead of `= 0.5`.)

Update `to_dict()` to include `f_mass_fraction`:

```python
    def to_dict(self) -> dict:
        """Serializable snapshot of membrane configuration (not state).

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        return {
            "name": self.name,
            "initial_thickness_cm": self.initial_thickness_cm,
            "density": self.density,
            "FRR_list": self.FRR_list,
            "operating_Temperature_K": self.operating_temperature_K,
            "water_content_lambda": self.water_content_lambda,
            "f_mass_fraction": self.F_mass_fraction,
        }
```

- [ ] **Step 4: Run the tests — expect pass**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/engine/cell/test_grc_properties.py -v
```
Expected: all 3 tests PASSED (the 2 new ones + the original catalyst test).

- [ ] **Step 5: Update `MEMBRANE_KEYS` in `test_serialization_schema.py`**

Add `"f_mass_fraction"` to `MEMBRANE_KEYS`:

```python
MEMBRANE_KEYS = {
    "name",
    "initial_thickness_cm",
    "density",
    "FRR_list",
    "operating_Temperature_K",
    "water_content_lambda",
    "f_mass_fraction",
}
```

- [ ] **Step 6: Run serialization schema tests**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/engine/cell/test_serialization_schema.py -v
```
Expected: all 3 tests PASSED.

- [ ] **Step 7: Commit**

```bash
git add app/engine/cell/membrane.py tests/engine/cell/test_grc_properties.py tests/engine/cell/test_serialization_schema.py
git commit -m "feat: f_mass_fraction from Membrane constructor instead of hardcoded 0.5"
```

---

## Task 5: H2_recombination_func new signature + unit tests

**Files:**
- Modify: `tests/engine/cell/test_grc_properties.py` (add 2 tests)
- Modify: `tests/engine/test_stage5_fixes.py` (update test_bug02)
- Modify: `app/engine/cell/echem.py`

- [ ] **Step 1: Write the failing tests for the new no-GRC behavior**

Append to `tests/engine/cell/test_grc_properties.py`:

```python
def test_recombination_without_grc_returns_same_pct_before_and_after() -> None:
    """When GRC params are None and add_recombination_catalyst='No', before == after.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.engine.cell.echem import H2_recombination_func

    before, after = H2_recombination_func(
        grc_thickness_cm3_per_mg=None,
        grc_kinetic_constant=None,
        flux_H2_inlet=0.5,
        flux_O2_gen=0.25,
        Operating_Temperature_K=333.0,
        add_recombination_catalyst="No",
    )
    expected_before = 0.5 / (0.5 + 0.25 * 1000)
    assert math.isclose(before, expected_before, rel_tol=1e-9)
    assert before == after


def test_recombination_without_grc_with_grc_yes_returns_zero_after() -> None:
    """When GRC params are None and add_recombination_catalyst='Yes', after == 0.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.engine.cell.echem import H2_recombination_func

    before, after = H2_recombination_func(
        grc_thickness_cm3_per_mg=None,
        grc_kinetic_constant=None,
        flux_H2_inlet=0.5,
        flux_O2_gen=0.25,
        Operating_Temperature_K=333.0,
        add_recombination_catalyst="Yes",
    )
    expected_before = 0.5 / (0.5 + 0.25 * 1000)
    assert math.isclose(before, expected_before, rel_tol=1e-9)
    assert after == 0.0
```

- [ ] **Step 2: Run to verify the two new tests fail**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/engine/cell/test_grc_properties.py::test_recombination_without_grc_returns_same_pct_before_and_after tests/engine/cell/test_grc_properties.py::test_recombination_without_grc_with_grc_yes_returns_zero_after -v
```
Expected: both FAIL with `TypeError: H2_recombination_func() got an unexpected keyword argument 'grc_thickness_cm3_per_mg'`.

- [ ] **Step 3: Update `test_bug02` in `tests/engine/test_stage5_fixes.py`**

`test_bug02_h2_recombination_func_amplifier_no_name_error` currently calls `H2_recombination_func` with `catalyst_name=`. After the signature change, that kwarg no longer exists. Update the call to use the new Amplifier GRC params:

Find the test (lines ~146–168 in `tests/engine/test_stage5_fixes.py`) and replace:

```python
    result = H2_recombination_func(
        catalyst_name="Amplifier",
        flux_H2_inlet=0.5,
        flux_O2_gen=0.25,
        Operating_Temperature_K=353.0,
        add_recombination_catalyst="No",
    )
```

with:

```python
    result = H2_recombination_func(
        grc_thickness_cm3_per_mg=12e-5,
        grc_kinetic_constant=6.0,
        flux_H2_inlet=0.5,
        flux_O2_gen=0.25,
        Operating_Temperature_K=353.0,
        add_recombination_catalyst="No",
    )
```

The test docstring can also be updated: replace "does not raise NameError" with "does not raise errors — uses GRC params instead of name switch".

- [ ] **Step 4: Implement the new `H2_recombination_func` in `app/engine/cell/echem.py`**

Remove the `_PLAT_SPEC_VOL` and `_ANODE_PRESSURE` module-level constants (lines 217–218) and replace the entire `H2_recombination_func` with:

```python
_ANODE_PRESSURE_PA: float = 5e5  # 5 bar in Pa

def H2_recombination_func(
    grc_thickness_cm3_per_mg: float | None,
    grc_kinetic_constant: float | None,
    flux_H2_inlet: float,
    flux_O2_gen: float,
    Operating_Temperature_K: float,
    add_recombination_catalyst: str,
) -> tuple[float, float]:
    """H2-in-O2 fractions before/after the recombination catalyst.

    When grc_thickness_cm3_per_mg or grc_kinetic_constant is None the
    catalyst has no GRC capability: before==after for 'No', after==0 for 'Yes'.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(1)
    """
    if flux_H2_inlet == 0:
        return 0.0, 0.0

    flux_O2_mmol = flux_O2_gen * 1000.0
    percentage_H2inO2_before_PTL = flux_H2_inlet / (flux_H2_inlet + flux_O2_mmol)

    if grc_thickness_cm3_per_mg is None or grc_kinetic_constant is None:
        if add_recombination_catalyst == "Yes":
            return percentage_H2inO2_before_PTL, 0.0
        return percentage_H2inO2_before_PTL, percentage_H2inO2_before_PTL

    exp_arg = (
        -grc_kinetic_constant
        * 1e4
        * _ANODE_PRESSURE_PA
        * grc_thickness_cm3_per_mg
        / (100.0 * 8.314 * Operating_Temperature_K)
    )
    flux_H2_outlet = flux_H2_inlet * np.exp(exp_arg)
    percentage_H2inO2_after_PTL = flux_H2_outlet / (flux_H2_outlet + flux_O2_mmol)

    if add_recombination_catalyst == "Yes":
        percentage_H2inO2_after_PTL = 0.0

    return percentage_H2inO2_before_PTL, percentage_H2inO2_after_PTL
```

Note: `_ANODE_PRESSURE_PA = 5e5` replaces the old `_ANODE_PRESSURE * 1e5` multiplication. The formula is otherwise identical.

- [ ] **Step 5: Run the new unit tests — expect pass**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/engine/cell/test_grc_properties.py -v
```
Expected: all 5 tests PASSED.

- [ ] **Step 6: Run `test_stage5_fixes.py`**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/engine/test_stage5_fixes.py -v
```
Expected: all tests PASSED (including the updated `test_bug02`).

- [ ] **Step 7: Commit**

```bash
git add app/engine/cell/echem.py tests/engine/cell/test_grc_properties.py tests/engine/test_stage5_fixes.py
git commit -m "feat: H2_recombination_func takes GRC params instead of catalyst_name"
```

---

## Task 6: Electrolysis_cell + all files that build Catalyst directly

**Files:**
- Modify: `app/engine/cell/electrolysis_cell.py`
- Modify: `tests/engine/cell/test_golden_curves.py`
- Modify: `scripts/generate_cell_golden_snapshots.py`
- Modify: `scripts/generate_plant_golden_snapshots.py`
- Modify: `tests/ground_of_truth/test_cell_objects_v2.py`

Context: `recombination_method` currently passes `self.catalyst_obj.name` to `H2_recombination_func`. That kwarg is gone. We must pass the GRC attrs instead. Every other file that builds a `Catalyst` with Iridium and calls `recombination_method` (directly or via the cell) must also pass the GRC params — otherwise they silently fall into the no-GRC branch and mismatch the golden fixtures.

- [ ] **Step 1: Update `recombination_method` in `app/engine/cell/electrolysis_cell.py`**

Replace the existing `recombination_method`:

```python
    def recombination_method(self, current_density: float) -> tuple[float, float]:
        """H2-in-O2 fractions before and after the recombination catalyst.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        flux_H2_inlet, _, flux_O2_gen, _ = self.h2_crossover_method(current_density)
        percentage_H2inO2_before_GRC, percentage_H2inO2_after_GRC = H2_recombination_func(
            grc_thickness_cm3_per_mg=self.catalyst_obj.grc_thickness_cm3_per_mg,
            grc_kinetic_constant=self.catalyst_obj.grc_kinetic_constant,
            flux_H2_inlet=flux_H2_inlet,
            flux_O2_gen=flux_O2_gen,
            Operating_Temperature_K=self.operating_temperature_K,
            add_recombination_catalyst=self.add_recombination_catalyst,
        )
        return percentage_H2inO2_before_GRC, percentage_H2inO2_after_GRC
```

- [ ] **Step 2: Update `INPUTS` and `_build_cell()` in `tests/engine/cell/test_golden_curves.py`**

In `INPUTS` (the dict at the top of the file), add the Iridium GRC values:

```python
INPUTS = {
    ...  # keep all existing keys
    "grc_thickness_cm3_per_mg": 6e-5,
    "grc_kinetic_constant": 2.5,
}
```

In `_build_cell()`, pass the new params to `Catalyst`:

```python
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
```

- [ ] **Step 3: Run golden curves tests to confirm they still pass**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/engine/cell/test_golden_curves.py -v
```
Expected: all tests PASSED (crossover values unchanged — Iridium GRC params produce the same numbers as the old `catalyst_name="Iridium"` path).

- [ ] **Step 4: Update `INPUTS` and `_build_migrated_curves()` in `scripts/generate_cell_golden_snapshots.py`**

In `INPUTS` dict (top of the script), add:

```python
    "grc_thickness_cm3_per_mg": 6e-5,
    "grc_kinetic_constant": 2.5,
```

In `_build_migrated_curves()`, add GRC params to the `Catalyst` constructor:

```python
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
```

- [ ] **Step 5: Update `CELL_INPUTS` and `_build_migrated()` in `scripts/generate_plant_golden_snapshots.py`**

In `CELL_INPUTS` dict (top of the script), add:

```python
    "grc_thickness_cm3_per_mg": 6e-5,
    "grc_kinetic_constant": 2.5,
```

In `_build_migrated()`, add to the `Catalyst` constructor call:

```python
    catalyst = Catalyst(
        name=cell_inputs["catalyst_name"],
        loading_mg_per_cm2=cell_inputs["loading_mg_per_cm2"],
        contact_resistance=cell_inputs["contact_resistance"],
        active_catalyst_fraction=cell_inputs["active_catalyst_fraction"],
        I0_anode_standard_t0=cell_inputs["I0_anode_standard_t0"],
        I0_inf_anode_60C_t0=cell_inputs["I0_inf_anode_60C_t0"],
        peak_loss_rate=cell_inputs["peak_loss_rate"],
        potential_step_dissolution=cell_inputs["potential_step_dissolution"],
        shutdown_degradation_factor=cell_inputs["shutdown_degradation_factor"],
        HFR_growth_const=cell_inputs["HFR_growth_const"],
        operating_temperature_K=cell_inputs["operating_temperature_K"],
        grc_thickness_cm3_per_mg=cell_inputs["grc_thickness_cm3_per_mg"],
        grc_kinetic_constant=cell_inputs["grc_kinetic_constant"],
    )
```

- [ ] **Step 6: Update `_CELL_KW` and `_build_our()` in `tests/ground_of_truth/test_cell_objects_v2.py`**

In `_CELL_KW` (the dict near the top of the file), add:

```python
_CELL_KW = dict(
    ...  # keep existing keys
    grc_thickness_cm3_per_mg=6e-5,
    grc_kinetic_constant=2.5,
)
```

In `_build_our()`, add the GRC params to the `Catalyst` constructor:

```python
    c = Catalyst(
        name=_CELL_KW["catalyst_name"],
        loading_mg_per_cm2=_CELL_KW["loading_mg_per_cm2"],
        contact_resistance=_CELL_KW["contact_resistance"],
        active_catalyst_fraction=_CELL_KW["active_catalyst_fraction"],
        I0_anode_standard_t0=_CELL_KW["I0_anode_standard_t0"],
        I0_inf_anode_60C_t0=_CELL_KW["I0_inf_anode_60C_t0"],
        peak_loss_rate=_CELL_KW["peak_loss_rate"],
        potential_step_dissolution=_CELL_KW["potential_step_dissolution"],
        shutdown_degradation_factor=_CELL_KW["shutdown_degradation_factor"],
        HFR_growth_const=_CELL_KW["HFR_growth_const"],
        operating_temperature_K=_CELL_KW["operating_temperature_K"],
        grc_thickness_cm3_per_mg=_CELL_KW["grc_thickness_cm3_per_mg"],
        grc_kinetic_constant=_CELL_KW["grc_kinetic_constant"],
    )
```

- [ ] **Step 7: Run the cell objects ground-of-truth tests**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/ground_of_truth/test_cell_objects_v2.py -m ground_of_truth -v
```
Expected: all 32 tests PASSED (including `test_recombination_method_matches_v2`).

- [ ] **Step 8: Commit**

```bash
git add \
  app/engine/cell/electrolysis_cell.py \
  tests/engine/cell/test_golden_curves.py \
  scripts/generate_cell_golden_snapshots.py \
  scripts/generate_plant_golden_snapshots.py \
  tests/ground_of_truth/test_cell_objects_v2.py
git commit -m "feat: recombination_method passes GRC attrs; update all Catalyst callers for Iridium"
```

---

## Task 7: stage2_cell_design.py — loaders + run()

**Files:**
- Modify: `app/engine/stages/stage2_cell_design.py`

Context: `_load_membrane_from_db` currently returns a 4-tuple. We expand it to 6-tuple (adding `f_mass_fraction`, `water_content_lambda`). `_load_catalyst_from_db` gains 2 GRC keys. `run()` destructures the 6-tuple and passes all values to the constructors. The CSV fallback uses the physical defaults (0.5 and 22).

- [ ] **Step 1: Update `_load_membrane_from_db`**

Replace the function body return and type annotation:

```python
def _load_membrane_from_db(
    db_data: dict[str, Any],
    operating_temperature_k: float,
) -> tuple[str, float, float, list[float], float, float]:
    """Extract membrane properties from DB-provided dict.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(F) where F is frr_data length

    Returns (name, initial_thickness_cm, density, frr_list, f_mass_fraction,
    water_content_lambda).
    """
    name = db_data["name"]
    thickness = db_data["initial_thickness_cm"]
    density = db_data["density_g_per_cm3"]
    frr_data = db_data["frr_data"]

    temps = sorted(set(e["temperature_k"] for e in frr_data))
    closest_t = min(temps, key=lambda t: abs(operating_temperature_k - t))
    at_temp = sorted(
        [e for e in frr_data if e["temperature_k"] == closest_t],
        key=lambda e: e["current_density"],
    )
    frr_list = [e["frr"] for e in at_temp]

    f_mass_fraction = float(db_data.get("f_mass_fraction", 0.5))
    water_content_lambda = float(db_data.get("water_content_lambda", 22.0))

    return name, thickness, density, frr_list, f_mass_fraction, water_content_lambda
```

- [ ] **Step 2: Update `_load_catalyst_from_db`**

Add the two GRC fields to the returned dict:

```python
def _load_catalyst_from_db(db_data: dict[str, Any]) -> dict[str, Any]:
    """Extract catalyst properties from DB-provided dict.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    return {
        "contact_resistance": db_data["contact_resistance"],
        "I0_anode_standard_t0": db_data["exchange_current_298k"],
        "I0_inf_anode_60C_t0": db_data["exchange_current_inf_60c"],
        "peak_loss_rate": db_data["peak_dissolution"],
        "potential_step_dissolution": db_data["potential_step_dissolution"],
        "shutdown_degradation_factor": db_data["shutdown_degradation_factor"],
        "HFR_growth_const": db_data["hfr_growth_constant"],
        "grc_thickness_cm3_per_mg": db_data.get("grc_thickness_cm3_per_mg"),
        "grc_kinetic_constant": db_data.get("grc_kinetic_constant"),
    }
```

- [ ] **Step 3: Update `run()` — DB path**

In `run()`, replace the single-line destructuring of `_load_membrane_from_db`:

```python
# Old (remove this):
membrane_name, initial_thickness_cm, membrane_density, frr_list = (
    _load_membrane_from_db(membrane_db_data, operating_temperature_k)
)

# New:
membrane_name, initial_thickness_cm, membrane_density, frr_list, f_mass_fraction, water_content_lambda = (
    _load_membrane_from_db(membrane_db_data, operating_temperature_k)
)
```

Then update the `Membrane` constructor call to pass the new params (and remove the hardcoded `water_content_lambda=22`):

```python
    membrane_obj = Membrane(
        name=membrane_name,
        initial_thickness_cm=initial_thickness_cm,
        density=membrane_density,
        FRR_list=frr_list,
        operating_temperature_K=operating_temperature_k,
        water_content_lambda=water_content_lambda,
        f_mass_fraction=f_mass_fraction,
    )
```

Update the `Catalyst` constructor call (DB path) to pass GRC params:

```python
    catalyst_obj = Catalyst(
        name=catalyst_name,
        loading_mg_per_cm2=initial_loading,
        contact_resistance=cat_props["contact_resistance"],
        active_catalyst_fraction=1,
        I0_anode_standard_t0=cat_props["I0_anode_standard_t0"],
        I0_inf_anode_60C_t0=cat_props["I0_inf_anode_60C_t0"],
        peak_loss_rate=cat_props["peak_loss_rate"],
        potential_step_dissolution=cat_props["potential_step_dissolution"],
        shutdown_degradation_factor=cat_props["shutdown_degradation_factor"],
        HFR_growth_const=cat_props["HFR_growth_const"],
        operating_temperature_K=operating_temperature_k,
        grc_thickness_cm3_per_mg=cat_props.get("grc_thickness_cm3_per_mg"),
        grc_kinetic_constant=cat_props.get("grc_kinetic_constant"),
    )
```

- [ ] **Step 4: Update `run()` — CSV fallback path**

In the CSV fallback `else` branch for the membrane (where `membrane_obj` is constructed directly from CSV values), add explicit defaults:

```python
    membrane_obj = Membrane(
        name=membrane_name,
        initial_thickness_cm=initial_thickness_cm,
        density=membrane_density,
        FRR_list=frr_list,
        operating_temperature_K=operating_temperature_k,
        water_content_lambda=22,
        f_mass_fraction=0.5,
    )
```

In the CSV fallback `else` branch for the catalyst, `cat_props` dict is built from CSV without GRC fields. The `.get()` calls in the Catalyst constructor already handle `None` defaults — no change needed there since `cat_props.get("grc_thickness_cm3_per_mg")` will return `None`.

- [ ] **Step 5: Verify stage2 still runs inside the container**

```bash
docker exec devel_a_lcoh-lcoh-web-1 python -c "
from app.engine.stages.stage2_cell_design import _load_membrane_from_db, _load_catalyst_from_db
print('stage2 imports OK')
"
```
Expected: `stage2 imports OK`

- [ ] **Step 6: Commit**

```bash
git add app/engine/stages/stage2_cell_design.py
git commit -m "feat: stage2 loaders thread f_mass_fraction, water_content_lambda, GRC params from DB"
```

---

## Task 8: Ground-of-truth echem test updates

**Files:**
- Modify: `tests/ground_of_truth/test_echem_v2.py`

Context: `H2_recombination_func` no longer accepts `catalyst_name`. The ground-of-truth tests call both our function (with new params) and v2's function (which still takes `catalyst_name`). We add a translation dict and update all 4 affected tests. `test_h2_recombination_amplifier_matches_v2` should NOW PASS (Amplifier uses `12e-5` in our new code, matching v2).

- [ ] **Step 1: Run the H2 recombination tests to see current failures**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/ground_of_truth/test_echem_v2.py -m ground_of_truth -k "recombination" -v
```
Expected: all recombination tests FAIL with `TypeError: H2_recombination_func() got an unexpected keyword argument 'catalyst_name'`.

- [ ] **Step 2: Update the H2_recombination section of `test_echem_v2.py`**

Add a `_GRC_PARAMS` dict near the top of the file (after the imports), and rewrite all 4 H2_recombination tests:

```python
# Mapping from v2 catalyst_name to (grc_thickness_cm3_per_mg, grc_kinetic_constant)
_GRC_PARAMS: dict[str, tuple[float, float]] = {
    "Defended Iridium": (6e-5, 5.0),
    "Iridium": (6e-5, 2.5),
    "Amplifier": (12e-5, 6.0),
}


@pytest.mark.parametrize("cat", ["Defended Iridium", "Iridium"])
def test_h2_recombination_iridium_catalysts_match_v2(cat: str) -> None:
    """Defended Iridium and Iridium recombination match v2 exactly.

    Cyclomatic complexity: 1. Algorithmic complexity: O(1).
    """
    m = _v2_echem()
    grc_t, grc_k = _GRC_PARAMS[cat]
    ours = H2_recombination_func(
        grc_thickness_cm3_per_mg=grc_t,
        grc_kinetic_constant=grc_k,
        flux_H2_inlet=0.5,
        flux_O2_gen=0.25,
        Operating_Temperature_K=333.0,
        add_recombination_catalyst="No",
    )
    ref = m.H2_recombination_func(
        catalyst_name=cat,
        flux_H2_inlet=0.5,
        flux_O2_gen=0.25,
        Operating_Temperature_K=333.0,
        add_recombination_catalyst="No",
    )
    for i, (o, r) in enumerate(zip(ours, ref)):
        assert _close(o, r), f"cat={cat} element[{i}]: ours={o} v2={r}"


def test_h2_recombination_amplifier_matches_v2() -> None:
    """Amplifier recombination matches v2 (uses grc_thickness=12e-5 = _PLAT_SPEC_VOL*2).

    Cyclomatic complexity: 1. Algorithmic complexity: O(1).
    """
    m = _v2_echem()
    grc_t, grc_k = _GRC_PARAMS["Amplifier"]
    ours = H2_recombination_func(
        grc_thickness_cm3_per_mg=grc_t,
        grc_kinetic_constant=grc_k,
        flux_H2_inlet=0.5,
        flux_O2_gen=0.25,
        Operating_Temperature_K=333.0,
        add_recombination_catalyst="No",
    )
    ref = m.H2_recombination_func(
        catalyst_name="Amplifier",
        flux_H2_inlet=0.5,
        flux_O2_gen=0.25,
        Operating_Temperature_K=333.0,
        add_recombination_catalyst="No",
    )
    for i, (o, r) in enumerate(zip(ours, ref)):
        assert _close(o, r), f"Amplifier element[{i}]: ours={o} v2={r}"


@pytest.mark.parametrize("cat", ["Defended Iridium", "Iridium"])
def test_h2_recombination_with_grc_yes(cat: str) -> None:
    """With add_recombination_catalyst='Yes', after_GRC fraction is 0.

    Cyclomatic complexity: 1. Algorithmic complexity: O(1).
    """
    m = _v2_echem()
    grc_t, grc_k = _GRC_PARAMS[cat]
    ours = H2_recombination_func(
        grc_thickness_cm3_per_mg=grc_t,
        grc_kinetic_constant=grc_k,
        flux_H2_inlet=0.5,
        flux_O2_gen=0.25,
        Operating_Temperature_K=333.0,
        add_recombination_catalyst="Yes",
    )
    ref = m.H2_recombination_func(
        catalyst_name=cat,
        flux_H2_inlet=0.5,
        flux_O2_gen=0.25,
        Operating_Temperature_K=333.0,
        add_recombination_catalyst="Yes",
    )
    assert ours[1] == ref[1] == 0.0


def test_h2_recombination_zero_flux_returns_zeros() -> None:
    """Zero H2 inlet flux returns (0.0, 0.0) regardless of GRC params.

    Cyclomatic complexity: 1. Algorithmic complexity: O(1).
    """
    m = _v2_echem()
    ours = H2_recombination_func(
        grc_thickness_cm3_per_mg=None,
        grc_kinetic_constant=None,
        flux_H2_inlet=0.0,
        flux_O2_gen=0.25,
        Operating_Temperature_K=333.0,
        add_recombination_catalyst="No",
    )
    ref = m.H2_recombination_func("Iridium", 0.0, 0.25, 333.0, "No")
    assert ours == ref == (0.0, 0.0)
```

- [ ] **Step 3: Run all echem ground-of-truth tests**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/ground_of_truth/test_echem_v2.py -m ground_of_truth -v
```
Expected: **all 37 tests PASSED**, including `test_h2_recombination_amplifier_matches_v2` (which was the known failing test).

- [ ] **Step 4: Commit**

```bash
git add tests/ground_of_truth/test_echem_v2.py
git commit -m "test: update ground-of-truth echem tests to new H2_recombination_func signature"
```

---

## Task 9: Golden snapshot scripts + full test suite verification

**Files:** (scripts already updated in Task 6; this task runs them and verifies)

Context: Run both golden snapshot generators. They compare migrated code vs refcode v1 (`/app/base_refcode`). For Iridium, the numerical output is unchanged (same params), so both scripts should report 0 mismatches and not rewrite any fixtures. Then run the full test suite.

- [ ] **Step 1: Run the cell golden snapshot generator**

```bash
docker exec devel_a_lcoh-lcoh-web-1 python scripts/generate_cell_golden_snapshots.py
```
Expected output: `OK: snapshots written to .../tests/engine/cell/fixtures`
If it prints `ABORT: N mismatches`, stop and investigate before proceeding.

- [ ] **Step 2: Run the plant golden snapshot generator**

```bash
docker exec devel_a_lcoh-lcoh-web-1 python scripts/generate_plant_golden_snapshots.py
```
Expected output: `OK: snapshots written ...` (0 mismatches for plant operation log and economics).

- [ ] **Step 3: Run the no-E2E test suite**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest -m "not volume and not ground_of_truth" -v 2>&1 | tail -20
```
Expected: all tests PASSED, 0 failures.

- [ ] **Step 4: Run all ground-of-truth tests**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest -m ground_of_truth -v 2>&1 | tail -30
```
Expected: **150 passed, 0 failed**. The previously-failing `test_h2_recombination_amplifier_matches_v2` now passes.

- [ ] **Step 5: Commit updated fixtures if re-generated**

If `generate_cell_golden_snapshots.py` or `generate_plant_golden_snapshots.py` wrote new fixture files (they may be unchanged), stage them:

```bash
git add tests/engine/cell/fixtures/ tests/engine/plant/fixtures/ tests/engine/economics/fixtures/
git status  # confirm only fixture JSON files are staged (no unexpected changes)
git commit -m "test: re-run golden snapshots after model properties extraction — 0 mismatches"
```

If `git status` shows no changes to fixtures, skip this commit — the existing fixtures are still valid.

---

## Acceptance checklist

- [ ] Alembic migration runs clean in dev (`alembic upgrade head`)
- [ ] DB seed: Defended Iridium `(6e-5, 5.0)`, Iridium `(6e-5, 2.5)`, Amplifier `(12e-5, 6.0)`; all membranes `f_mass_fraction=0.5, water_content_lambda=22.0`
- [ ] `H2_recombination_func` no longer has `catalyst_name` parameter
- [ ] `Catalyst` engine object has `grc_thickness_cm3_per_mg` and `grc_kinetic_constant` (default `None`)
- [ ] `Membrane` engine object uses `f_mass_fraction` from constructor (not hardcoded `0.5`)
- [ ] Golden snapshot scripts: 0 mismatches vs refcode v1
- [ ] `test_h2_recombination_amplifier_matches_v2` PASSES (was failing before)
- [ ] 5 new unit tests in `test_grc_properties.py` pass
- [ ] Full no-E2E suite: 0 failures
- [ ] All 150 ground-of-truth tests pass
