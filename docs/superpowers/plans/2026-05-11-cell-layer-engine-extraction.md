# Cell-Layer Engine Extraction — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Port the cell layer (`Membrane`, `Catalyst`, `Electrolysis_cell`, `echem`) from the refcode `docs/reference_code/A-LCOH-software/modules/` into `app/engine/cell/`, with full type hints and complexity docstrings, so `stage2_cell_design.py` no longer needs `setup_engine_path()`.

**Architecture:** 1:1 verbatim port of 4 files (~370 LOC), preserving every PascalCase method name and attribute name unchanged (`Train_stacks`/`Plant_operation` from refcode still consume these objects). The port is validated by a golden-snapshot generation script that compares refcode-vs-migrated polarization and crossover curves at `rel_tol=1e-12` before fixing the snapshots used by the test suite.

**Tech Stack:** Python 3.12, `numpy`, `pandas`, `pytest 8.3`, Docker Compose dev profile (`docker compose --profile test run --rm test-runner pytest …`).

**Spec:** `docs/superpowers/specs/2026-05-11-cell-layer-engine-extraction-design.md`.

---

## Conventions

- **Test runner:** `docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest <args>`.
- **Working directory:** `/srv/docker/devel/a_lcoh/`. All paths in this plan are relative to that root.
- **Naming policy (spec §4.2):** method and attribute names match the refcode verbatim. Do not rename to snake_case in this plan — that migration is deferred to the plant spike.
- **Three CLAUDE.md rules applied to every ported file:**
  1. Type hints on every function/method signature and on class attributes where they aid readability.
  2. Docstring containing `Cyclomatic complexity: N` and `Algorithmic complexity: O(...)` lines.
  3. No `print()` calls. The refcode cell files already have none — verify by reading.
- **Imports inside ported package:** the refcode uses `from ..echem import …`. The port uses `from app.engine.cell.echem import …` (or `from .echem import …` within the same package).
- **Commit cadence:** one commit per task. Format: `feat(engine/cell): <short summary>` for new code, `test(engine/cell): <summary>` for test-only tasks, `refactor(engine/stages): wire stage2 to app.engine.cell` for the integration task.

---

## File Structure

**Created:**
- `app/engine/cell/__init__.py` — package marker with module-level docstring.
- `app/engine/cell/echem.py` — 8 pure physics functions, ported from `docs/reference_code/A-LCOH-software/modules/echem.py`.
- `app/engine/cell/membrane.py` — `Membrane` class, ported from `…/modules/objects/Membrane.py`.
- `app/engine/cell/catalyst.py` — `Catalyst` class, ported from `…/modules/objects/Catalyst.py`.
- `app/engine/cell/electrolysis_cell.py` — `Electrolysis_cell` class, ported from `…/modules/objects/Electrolysis_cell.py`.
- `scripts/generate_cell_golden_snapshots.py` — refcode-vs-migrated parity validator + snapshot writer.
- `tests/engine/cell/__init__.py` — empty.
- `tests/engine/cell/test_golden_curves.py` — polarization + crossover snapshot tests.
- `tests/engine/cell/test_state_mutating_methods.py` — degrade/loading_loss/shutdown/HFR-growth tests.
- `tests/engine/cell/test_serialization_schema.py` — `to_dict()` schema tests.
- `tests/engine/cell/fixtures/polarization_nafion212_pt_60c.json` — golden snapshot.
- `tests/engine/cell/fixtures/crossover_nafion212_pt_60c.json` — golden snapshot.
- `tests/test_stage2_uses_app_engine_cell.py` — architectural no-regression test.

**Modified:**
- `app/engine/stages/stage2_cell_design.py:19,91-95` — drop `setup_engine_path()` call, switch imports.

---

## Task 1: Scaffold `app/engine/cell/` package

**Files:**
- Create: `app/engine/cell/__init__.py`

- [ ] **Step 1: Verify destination does not exist**

Run: `ls app/engine/cell/ 2>&1`
Expected: `ls: cannot access 'app/engine/cell/': No such file or directory`

- [ ] **Step 2: Create directory**

Run: `mkdir -p app/engine/cell`

- [ ] **Step 3: Write `__init__.py`**

```python
"""Cell layer for the LCOH plant engine.

This package owns the electrochemistry primitives that were originally part of
the reference codebase (`docs/reference_code/A-LCOH-software/modules/`):
the `Membrane`, `Catalyst`, and `Electrolysis_cell` classes plus the pure
physics functions in `echem`. Stage 2 of the engine imports directly from this
package, eliminating the runtime dependency on the refcode bind-mount for the
cell layer. Names (methods, attributes, dict keys) are preserved verbatim from
the refcode so the still-unmigrated `Train_stacks` / `Plant_operation` objects
keep working unchanged.
"""
```

- [ ] **Step 4: Commit**

```bash
git add app/engine/cell/__init__.py
git commit -m "feat(engine/cell): scaffold cell package"
```

---

## Task 2: Port `echem.py`

**Files:**
- Create: `app/engine/cell/echem.py`
- Reference (read-only): `docs/reference_code/A-LCOH-software/modules/echem.py` (181 LOC).

- [ ] **Step 1: Read the refcode source to anchor the port**

Run: `cat docs/reference_code/A-LCOH-software/modules/echem.py`

The 8 functions are: `Exchange_current_func`, `HFR_growth_func`, `Cell_voltage_func`, `Loading_loss_func`, `Membrane_degradation_func`, `H2_crossover_func`, `H2_recombination_func`, `Shutdown_degradation_func`.

- [ ] **Step 2: Write the ported file**

```python
"""Pure electrochemistry functions used by the cell layer.

Verbatim port of `docs/reference_code/A-LCOH-software/modules/echem.py`
(Roberto). Argument and return-tuple positions are preserved exactly; only
type hints and complexity docstrings are added. Module-level constants are
unchanged.
"""
from __future__ import annotations

import numpy as np

# Pre-computed constants
_EA_ANODE: float = 76000.0        # J/mol
_R_INV: float = 1.0 / 8.314       # 1/(J/mol/K)
_BETA_I0_LOADING: float = 1.05
_FARADAY: float = 96485.0         # C/mol


def Exchange_current_func(
    I0_anode_standard_t0: float,
    I0_inf_anode_60C_t0: float,
    loading_t: float,
    Operating_Temperature_K: float,
    active_catalyst_fraction: float = 1.0,
) -> float:
    """Exchange current density at operating temperature and loading.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    inv_T = 1.0 / Operating_Temperature_K
    ea_r = _EA_ANODE * _R_INV

    I0_anode_T_t0 = I0_anode_standard_t0 * np.exp(-ea_r * (inv_T - 1.0 / 298.0))
    I0_inf_anode_T_translated = I0_inf_anode_60C_t0 * np.exp(-ea_r * (inv_T - 1.0 / 333.0))
    I0_inf_anode_T_t0 = np.sqrt(I0_inf_anode_T_translated * I0_anode_T_t0)

    exchange_current = (
        I0_inf_anode_T_t0 * np.exp(-_BETA_I0_LOADING / loading_t) * active_catalyst_fraction
    )
    return exchange_current


_BASE_OXIDATION: float = 1e-6  # ohm*cm2/h


def HFR_growth_func(
    contact_resistance: float,
    HFR_growth_constant: float,
    currentdensity: float,
    time_interval_h: float,
) -> float:
    """HFR growth over a time interval, given current density.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    if currentdensity == 0:
        return contact_resistance + _BASE_OXIDATION * time_interval_h
    else:
        return contact_resistance + HFR_growth_constant * currentdensity * time_interval_h


# Pre-computed constants for Cell_voltage_func
_I0_CATHODE_STD: float = 0.08          # A/cm2
_EA_CATHODE: float = 18000.0           # J/mol
_STD_OER: float = 1.23                 # V
_EOC_T_CONST: float = -0.836e-3        # V/K
_ALFA: float = 0.5
_ZETA: float = 2
_ALFA_ZETA_F: float = _ALFA * _FARADAY * _ZETA


def Cell_voltage_func(
    exchangecurrent: float,
    currentdensity: float,
    Cell_HFR: float,
    Temperature_of_Water_K: float,
    Cathode_pressure: float,
) -> tuple[float, float, float, float, float]:
    """Full cell voltage decomposition.

    Returns `(Cell_voltage, Cell_voltage_HFR_less, Ohmic_loss,
    overpotential_in_anode, Voltage_losses)`.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    if currentdensity == 0:
        return 0.0, 0.0, 0.0, 0.0, 0.0

    RT = 8.314 * Temperature_of_Water_K
    open_circuit_potential = (
        _STD_OER
        + (Temperature_of_Water_K - 298.0) * _EOC_T_CONST
        + RT / (2.0 * _FARADAY) * np.log(Cathode_pressure)
    )

    Ohmic_loss = Cell_HFR * currentdensity

    tafel_b = RT / _ALFA_ZETA_F

    overpotential_in_anode = tafel_b * (np.log(currentdensity) - np.log(exchangecurrent))

    I0_cathode_T = _I0_CATHODE_STD * np.exp(
        -_EA_CATHODE * _R_INV * (1.0 / Temperature_of_Water_K - 1.0 / 298.0)
    )
    overpotential_in_cathode = tafel_b * (np.log(currentdensity) - np.log(I0_cathode_T))

    Cell_voltage_HFR_less = (
        open_circuit_potential + overpotential_in_anode + overpotential_in_cathode
    )
    Cell_voltage = Cell_voltage_HFR_less + Ohmic_loss
    Voltage_losses = Cell_voltage - open_circuit_potential

    return Cell_voltage, Cell_voltage_HFR_less, Ohmic_loss, overpotential_in_anode, Voltage_losses


_GAUSS_INV_2SIGMA2: float = 1.0 / (2.0 * 0.16**2)


def Loading_loss_func(
    peak_loss_rate: float,
    potential_step_dissolution: float,
    Anode_overpotential: float,
    time_interval_h: float,
    current_density: float,
    previous_current_density: float,
) -> float:
    """Catalyst loading loss over an hour given anodic overpotential.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    steadystatedissolution = peak_loss_rate * np.exp(
        -((Anode_overpotential - 0.33) ** 2) * _GAUSS_INV_2SIGMA2
    )
    loading_loss = steadystatedissolution * 0.001 * time_interval_h

    if current_density == previous_current_density:
        loading_loss += potential_step_dissolution * 0.001

    return loading_loss


def Membrane_degradation_func(
    membrane_thickness: float,
    FRR_list: list[float],
    current_density: float,
    time_interval_h: float,
    membrane_density: float,
    F_mass_fraction: float,
) -> float:
    """Membrane thickness after one degradation step.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    rounded_CD_t = int(round(current_density))
    FER_value = FRR_list[rounded_CD_t]
    thickness_loss = FER_value * time_interval_h / (F_mass_fraction * membrane_density)
    return membrane_thickness - thickness_loss


_NAFION_TORT: float = 1.5
_MEMBRANE_VOL_WC: float = 0.42
_CONV_MT_COEFF: float = 0.011         # m/s
_HENRY_A: float = -48.161
_HENRY_B: float = 5528.45             # K
_HENRY_C: float = 16.89
_WATER_CONC: float = 55560.0          # mol/m3
_SAT_PRESSURE_WATER: float = 10.0 ** (8.07 - 1730.0 / (233.42 + 353.0)) / 133.3


def H2_crossover_func(
    membrane_thickness: float,
    current_density: float,
    Cathode_pressure: float,
    Temperature_of_Water_K: float,
) -> tuple[float, float, float, float]:
    """Hydrogen crossover flux and derived quantities.

    Returns `(H2_CO_Flux_2 [mmol/m²/s], fraction_H2_in_O2, mols_O2, water_drag_rate)`.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    if current_density == 0:
        return 0.0, 0.0, 0.0, 0.0

    cathode_pressure_Pa = Cathode_pressure * 1e5
    inv_T = 1.0 / Temperature_of_Water_K

    diff_H2_in_water = 5e-6 * np.exp(-1980.0 * inv_T)
    effdiff_H2_in_Nafion = diff_H2_in_water * _MEMBRANE_VOL_WC / _NAFION_TORT
    Henry_const_H2_water = 0.55 * np.exp(
        _HENRY_A + _HENRY_B * inv_T + _HENRY_C * np.log(Temperature_of_Water_K * 0.01)
    )
    drag_coeff = 0.0182 * Temperature_of_Water_K - 3.0
    diffusionpath_width = membrane_thickness * 0.01 + 18e-6

    cd_10k = current_density * 10000.0
    water_drag_rate = cd_10k * drag_coeff / (_FARADAY * _WATER_CONC)
    Partial_pressure_H2_cat = cathode_pressure_Pa - _SAT_PRESSURE_WATER
    H2_saturation_conc = Henry_const_H2_water * Partial_pressure_H2_cat
    H2_CL_conc = H2_saturation_conc + cd_10k / (2.0 * _FARADAY * _CONV_MT_COEFF)
    mols_O2 = cd_10k / (_FARADAY * 4.0)

    exp_arg = (water_drag_rate / effdiff_H2_in_Nafion) * diffusionpath_width
    H2_CO_Flux_1 = water_drag_rate * H2_CL_conc / (np.exp(exp_arg) - 1.0)
    H2_CO_Flux_2 = H2_CO_Flux_1 * 1000.0
    fraction_H2_in_O2 = H2_CO_Flux_1 / (mols_O2 + H2_CO_Flux_1)

    return H2_CO_Flux_2, fraction_H2_in_O2, mols_O2, water_drag_rate


_PLAT_SPEC_VOL: float = 6e-5  # cm3/mg
_ANODE_PRESSURE: float = 5     # bar


def H2_recombination_func(
    catalyst_name: str,
    flux_H2_inlet: float,
    flux_O2_gen: float,
    Operating_Temperature_K: float,
    add_recombination_catalyst: str,
) -> tuple[float, float]:
    """H2-in-O2 fractions before/after the recombination catalyst.

    Cyclomatic complexity: 5
    Algorithmic complexity: O(1)
    """
    if flux_H2_inlet == 0:
        return 0.0, 0.0

    if catalyst_name == "Defended Iridium":
        recombination_catalyst_thickness = _PLAT_SPEC_VOL * 1.0
        kinetic_constant = 5.0
    elif catalyst_name == "Iridium":
        recombination_catalyst_thickness = _PLAT_SPEC_VOL * 1.0
        kinetic_constant = 2.5
    elif catalyst_name == "Amplifier":
        kinetic_constant = 6.0
        recombination_catalyst_thickness = _PLAT_SPEC_VOL * 1.0

    exp_arg = (
        -kinetic_constant
        * 1e4
        * _ANODE_PRESSURE
        * 1e5
        * recombination_catalyst_thickness
        / (100.0 * 8.314 * Operating_Temperature_K)
    )
    flux_H2_outlet = flux_H2_inlet * np.exp(exp_arg)

    flux_O2_mmol = flux_O2_gen * 1000.0
    percentage_H2inO2_before_PTL = flux_H2_inlet / (flux_H2_inlet + flux_O2_mmol)
    percentage_H2inO2_after_PTL = flux_H2_outlet / (flux_H2_outlet + flux_O2_mmol)

    if add_recombination_catalyst == "Yes":
        percentage_H2inO2_after_PTL = 0.0

    return percentage_H2inO2_before_PTL, percentage_H2inO2_after_PTL


def Shutdown_degradation_func(
    shutdown_degradation_factor: float,
    active_catalyst_fraction: float,
    current_density: float,
    previous_current_density: float | None,
) -> float:
    """Active-catalyst fraction after a shutdown event.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1)
    """
    if previous_current_density is None:
        return active_catalyst_fraction

    last_hour_cd = previous_current_density

    if last_hour_cd > 0.1 and current_density == 0:
        active_catalyst_fraction = active_catalyst_fraction * shutdown_degradation_factor

    return active_catalyst_fraction
```

- [ ] **Step 3: Verify importable**

Run:
```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner python -c "from app.engine.cell.echem import Cell_voltage_func, H2_crossover_func, H2_recombination_func, Exchange_current_func, HFR_growth_func, Loading_loss_func, Membrane_degradation_func, Shutdown_degradation_func; print('OK')"
```
Expected: `OK`

- [ ] **Step 4: Commit**

```bash
git add app/engine/cell/echem.py
git commit -m "feat(engine/cell): port echem with type hints and complexity docs"
```

---

## Task 3: Port `Membrane` class

**Files:**
- Create: `app/engine/cell/membrane.py`
- Reference (read-only): `docs/reference_code/A-LCOH-software/modules/objects/Membrane.py`.

- [ ] **Step 1: Read the refcode source**

Run: `cat docs/reference_code/A-LCOH-software/modules/objects/Membrane.py`

- [ ] **Step 2: Write the ported file**

```python
"""Membrane object — state and properties.

Verbatim port of `docs/reference_code/A-LCOH-software/modules/objects/Membrane.py`
(Roberto). Method names and attribute names are preserved exactly so the
refcode `Train_stacks` / `Plant_operation` classes keep consuming this without
changes.
"""
from __future__ import annotations

import numpy as np

from app.engine.cell.echem import Membrane_degradation_func


class Membrane:
    """PEM membrane with thickness state and degradation method.

    Cyclomatic complexity: class-level documented per method
    Algorithmic complexity: documented per method
    """

    def __init__(
        self,
        name: str,
        initial_thickness_cm: float,
        density: float,
        FRR_list: list[float],
        operating_temperature_K: float,
        water_content_lambda: float = 22,
    ) -> None:
        """Construct a Membrane.

        Cyclomatic complexity: 2
        Algorithmic complexity: O(F) where F is len(FRR_list)
        """
        self.name = name

        # State variables
        self.thickness_cm: float = initial_thickness_cm

        # Fixed properties
        self.initial_thickness_cm: float = initial_thickness_cm
        self.density: float = density
        self.F_mass_fraction: float = 0.5
        self.water_content_lambda: float = water_content_lambda
        self.operating_temperature_K: float = operating_temperature_K

        self.FRR_list = np.array(FRR_list)
        if self.FRR_list[0] != 0:
            self.FRR_list = np.insert(self.FRR_list, 0, 0).tolist()

    def conductivity_method(self) -> float:
        """Proton conductivity at operating temperature.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        lam = self.water_content_lambda
        sigma = (0.0475 * np.log(lam) + 0.0571) * np.exp(
            1268 * (1 / 303 - 1 / self.operating_temperature_K)
        )
        return sigma

    def membrane_resistance_method(self) -> float:
        """Ohmic resistance of the membrane at current thickness.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        sigma = self.conductivity_method()
        membrane_resistance = self.thickness_cm / sigma
        return membrane_resistance

    def degrade_method(self, current_density: float, dt_h: float) -> None:
        """Advance thickness state by one degradation step.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        new_thickness = Membrane_degradation_func(
            membrane_thickness=self.thickness_cm,
            FRR_list=self.FRR_list,
            current_density=current_density,
            time_interval_h=dt_h,
            membrane_density=self.density,
            F_mass_fraction=self.F_mass_fraction,
        )
        self.thickness_cm = new_thickness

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
        }
```

- [ ] **Step 3: Verify importable**

Run:
```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner python -c "from app.engine.cell.membrane import Membrane; m = Membrane('test', 0.005, 2.0, [0.0, 0.1, 0.2], 333.0); print(m.conductivity_method())"
```
Expected: a positive float printed (≈0.16).

- [ ] **Step 4: Commit**

```bash
git add app/engine/cell/membrane.py
git commit -m "feat(engine/cell): port Membrane class with type hints"
```

---

## Task 4: Port `Catalyst` class

**Files:**
- Create: `app/engine/cell/catalyst.py`
- Reference (read-only): `docs/reference_code/A-LCOH-software/modules/objects/Catalyst.py`.

- [ ] **Step 1: Read the refcode source**

Run: `cat docs/reference_code/A-LCOH-software/modules/objects/Catalyst.py`

- [ ] **Step 2: Write the ported file**

```python
"""Catalyst object — state, exchange current, degradation methods.

Verbatim port of `docs/reference_code/A-LCOH-software/modules/objects/Catalyst.py`
(Roberto). Names preserved verbatim.
"""
from __future__ import annotations

from app.engine.cell.echem import (
    Exchange_current_func,
    HFR_growth_func,
    Loading_loss_func,
    Shutdown_degradation_func,
)


class Catalyst:
    """Anode catalyst with mutable loading, contact resistance, and active fraction.

    Cyclomatic complexity: class-level documented per method
    Algorithmic complexity: documented per method
    """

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
    ) -> None:
        """Construct a Catalyst.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        self.name = name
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

    def exchange_current_method(self, operating_temperature_K: float) -> float:
        """Exchange current at given operating temperature.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        exchange_current = Exchange_current_func(
            self.I0_anode_standard_t0,
            self.I0_inf_anode_60C_t0,
            self.loading_mg_per_cm2,
            operating_temperature_K,
            self.active_catalyst_fraction,
        )
        return exchange_current

    def loading_loss_method(
        self,
        time_interval_h: float,
        current_density: float,
        previous_current_density: float,
        Anode_overpotential: float,
    ) -> float:
        """Apply one hour of loading loss; returns the new loading.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        loading_loss = Loading_loss_func(
            self.peak_loss_rate,
            self.potential_step_dissolution,
            Anode_overpotential,
            time_interval_h,
            current_density,
            previous_current_density,
        )
        self.loading_mg_per_cm2 -= loading_loss
        return self.loading_mg_per_cm2

    def shutdown_degradation_method(
        self, current_density: float, previous_current_density: float | None
    ) -> float:
        """Apply shutdown-event degradation; returns new active fraction.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        active_catalyst_fraction = Shutdown_degradation_func(
            self.shutdown_degradation_factor,
            self.active_catalyst_fraction,
            current_density,
            previous_current_density,
        )
        self.active_catalyst_fraction = active_catalyst_fraction
        return active_catalyst_fraction

    def contact_resistance_growth_method(
        self, current_density: float, time_interval_h: float
    ) -> float:
        """Grow contact resistance over a time interval; returns new resistance.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        self.contact_resistance = HFR_growth_func(
            self.contact_resistance,
            self.HFR_growth_const,
            current_density,
            time_interval_h,
        )
        return self.contact_resistance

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
        }
```

- [ ] **Step 3: Verify importable**

Run:
```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner python -c "from app.engine.cell.catalyst import Catalyst; print('OK')"
```
Expected: `OK`

- [ ] **Step 4: Commit**

```bash
git add app/engine/cell/catalyst.py
git commit -m "feat(engine/cell): port Catalyst class with type hints"
```

---

## Task 5: Port `Electrolysis_cell` class

**Files:**
- Create: `app/engine/cell/electrolysis_cell.py`
- Reference (read-only): `docs/reference_code/A-LCOH-software/modules/objects/Electrolysis_cell.py`.

- [ ] **Step 1: Read the refcode source**

Run: `cat docs/reference_code/A-LCOH-software/modules/objects/Electrolysis_cell.py`

- [ ] **Step 2: Write the ported file**

```python
"""Electrolysis cell — composes a Membrane and a Catalyst.

Verbatim port of `docs/reference_code/A-LCOH-software/modules/objects/Electrolysis_cell.py`
(Roberto). Names preserved verbatim.
"""
from __future__ import annotations

from app.engine.cell.catalyst import Catalyst
from app.engine.cell.echem import (
    Cell_voltage_func,
    H2_crossover_func,
    H2_recombination_func,
)
from app.engine.cell.membrane import Membrane


class Electrolysis_cell:
    """PEM electrolysis cell — membrane + catalyst + cathode pressure.

    Cyclomatic complexity: class-level documented per method
    Algorithmic complexity: documented per method
    """

    def __init__(
        self,
        membrane_obj: Membrane,
        catalyst_obj: Catalyst,
        cathode_pressure: float,
        add_recombination_catalyst: str,
    ) -> None:
        """Construct the cell from its components.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        self.membrane_obj = membrane_obj
        self.catalyst_obj = catalyst_obj
        self.cathode_pressure: float = cathode_pressure
        self.add_recombination_catalyst: str = add_recombination_catalyst

        self.operating_temperature_K: float = membrane_obj.operating_temperature_K
        self.operating_temperature_C: float = self.operating_temperature_K - 273

    def Cell_HFR_method(self) -> float:
        """Total cell HFR = membrane resistance + contact resistance.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        Cell_HFR = (
            self.membrane_obj.membrane_resistance_method() + self.catalyst_obj.contact_resistance
        )
        return Cell_HFR

    def Cell_voltage_method(
        self, current_density: float
    ) -> tuple[float, float, float, float, float]:
        """Cell voltage decomposition at a given current density.

        Returns `(cell_voltage, Cell_voltage_HFR_free, Ohmic_loss,
        overpotential_in_anode, Voltage_losses)`.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        exchange_current = self.catalyst_obj.exchange_current_method(self.operating_temperature_K)
        Cell_HFR = self.Cell_HFR_method()
        (
            cell_voltage,
            Cell_voltage_HFR_free,
            Ohmic_loss,
            overpotential_in_anode,
            Voltage_losses,
        ) = Cell_voltage_func(
            exchange_current,
            current_density,
            Cell_HFR,
            self.operating_temperature_K,
            self.cathode_pressure,
        )
        return cell_voltage, Cell_voltage_HFR_free, Ohmic_loss, overpotential_in_anode, Voltage_losses

    def H2_crossover_method(
        self, current_density: float
    ) -> tuple[float, float, float, float]:
        """H2 crossover flux and derived quantities at given current density.

        Returns `(H2_CO_Flux_2 [mmol/m²/s], fraction_H2_in_O2, mols_O2,
        water_drag_rate)`.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        membrane_thickness = self.membrane_obj.thickness_cm
        H2_CO_Flux_2, fraction_H2_in_O2, mols_O2, water_drag_rate = H2_crossover_func(
            membrane_thickness,
            current_density,
            self.cathode_pressure,
            self.operating_temperature_K,
        )
        return H2_CO_Flux_2, fraction_H2_in_O2, mols_O2, water_drag_rate

    def Recombination_method(self, current_density: float) -> tuple[float, float]:
        """H2-in-O2 fractions before and after the recombination catalyst.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        flux_H2_inlet, _, flux_O2_gen, _ = self.H2_crossover_method(current_density)
        percentage_H2inO2_before_GRC, percentage_H2inO2_after_GRC = H2_recombination_func(
            self.catalyst_obj.name,
            flux_H2_inlet,
            flux_O2_gen,
            self.operating_temperature_K,
            self.add_recombination_catalyst,
        )
        return percentage_H2inO2_before_GRC, percentage_H2inO2_after_GRC

    def to_dict(self) -> dict:
        """Serializable snapshot.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        return {
            "operating_Temperature_K": self.operating_temperature_K,
            "cathode_pressure": self.cathode_pressure,
            "membrane_obj": self.membrane_obj.to_dict(),
            "catalyst_obj": self.catalyst_obj.to_dict(),
        }
```

- [ ] **Step 3: Verify importable**

Run:
```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner python -c "from app.engine.cell.electrolysis_cell import Electrolysis_cell; print('OK')"
```
Expected: `OK`

- [ ] **Step 4: Commit**

```bash
git add app/engine/cell/electrolysis_cell.py
git commit -m "feat(engine/cell): port Electrolysis_cell class with type hints"
```

---

## Task 6: Snapshot-generator script with refcode-vs-migrated parity check

**Files:**
- Create: `scripts/generate_cell_golden_snapshots.py`
- Create: `tests/engine/cell/__init__.py`
- Create: `tests/engine/cell/fixtures/polarization_nafion212_pt_60c.json` (written by the script)
- Create: `tests/engine/cell/fixtures/crossover_nafion212_pt_60c.json` (written by the script)

- [ ] **Step 1: Create empty `__init__.py` and fixtures dir**

Run: `mkdir -p tests/engine/cell/fixtures && touch tests/engine/cell/__init__.py`

- [ ] **Step 2: Write the generator script**

```python
"""Generate golden snapshots for the cell layer.

Flow:
1. Build a deterministic (Membrane, Catalyst, Electrolysis_cell) triple using
   the **migrated** package (`app.engine.cell.*`).
2. Compute the polarization curve (1500 points) and the crossover curve.
3. Build the same triple using the **refcode** (`modules.objects.*`) and
   compute the same curves.
4. Compare point-by-point at `rel_tol=1e-12`. Exit non-zero on any drift.
5. On success, write the snapshots to `tests/engine/cell/fixtures/`.

The script is committed to the repo so the snapshots can be regenerated
deterministically when Roberto updates the refcode upstream.

Cyclomatic complexity: documented per function
Algorithmic complexity: documented per function
"""
from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path
from typing import Any

# Fixed inputs that lock the snapshot to a single (membrane, catalyst, temperature, pressure)
INPUTS = {
    "membrane_name": "Nafion 212",
    "initial_thickness_cm": 0.005,
    "membrane_density": 2.0,
    "FRR_list": [0.0, 0.000244, 0.000488, 0.000732, 0.000976],
    "operating_temperature_K": 333.0,
    "water_content_lambda": 22,
    "catalyst_name": "Iridium",
    "loading_mg_per_cm2": 1.0,
    "contact_resistance": 0.08,
    "active_catalyst_fraction": 1.0,
    "I0_anode_standard_t0": 1.6e-5,
    "I0_inf_anode_60C_t0": 0.0009,
    "peak_loss_rate": 4.5,
    "potential_step_dissolution": 0.5,
    "shutdown_degradation_factor": 0.999,
    "HFR_growth_const": 5e-8,
    "cathode_pressure_bar": 30.0,
    "add_recombination_catalyst": "No",
}
CURRENT_RANGE = 4
DIVISIONS_POLARIZATION = 1500
CROSSOVER_STEP = 0.25


def _build_migrated_curves() -> dict[str, Any]:
    """Build curves using the migrated `app.engine.cell` package.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(D) where D=DIVISIONS_POLARIZATION
    """
    from app.engine.cell.catalyst import Catalyst
    from app.engine.cell.electrolysis_cell import Electrolysis_cell
    from app.engine.cell.membrane import Membrane

    membrane = Membrane(
        name=INPUTS["membrane_name"],
        initial_thickness_cm=INPUTS["initial_thickness_cm"],
        density=INPUTS["membrane_density"],
        FRR_list=INPUTS["FRR_list"],
        operating_temperature_K=INPUTS["operating_temperature_K"],
        water_content_lambda=INPUTS["water_content_lambda"],
    )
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
    )
    cell = Electrolysis_cell(
        membrane_obj=membrane,
        catalyst_obj=catalyst,
        cathode_pressure=INPUTS["cathode_pressure_bar"],
        add_recombination_catalyst=INPUTS["add_recombination_catalyst"],
    )

    polarization: list[list[float]] = []
    for i in range(1, DIVISIONS_POLARIZATION):
        cd = i * CURRENT_RANGE / DIVISIONS_POLARIZATION
        cv, hfr_free, _, _, _ = cell.Cell_voltage_method(cd)
        polarization.append([cd, 1.23, float(hfr_free), float(cv)])

    crossover: list[list[float]] = []
    divisions_co = int(CURRENT_RANGE / CROSSOVER_STEP)
    for k in range(1, divisions_co):
        cd = k * CROSSOVER_STEP
        h2_flux, _frac, _mols, _ = cell.H2_crossover_method(cd)
        pct_before, pct_after = cell.Recombination_method(cd)
        crossover.append([cd, float(h2_flux), float(pct_before), float(pct_after)])

    return {"polarization": polarization, "crossover": crossover}


def _build_refcode_curves() -> dict[str, Any]:
    """Build curves using the refcode `modules.objects.*`.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(D) where D=DIVISIONS_POLARIZATION
    """
    refcode_path = "/app/base_refcode"
    if refcode_path not in sys.path:
        sys.path.insert(0, refcode_path)
    from modules.objects.Catalyst import Catalyst as RefCatalyst
    from modules.objects.Electrolysis_cell import Electrolysis_cell as RefCell
    from modules.objects.Membrane import Membrane as RefMembrane

    membrane = RefMembrane(
        name=INPUTS["membrane_name"],
        initial_thickness_cm=INPUTS["initial_thickness_cm"],
        density=INPUTS["membrane_density"],
        FRR_list=INPUTS["FRR_list"],
        operating_temperature_K=INPUTS["operating_temperature_K"],
        water_content_lambda=INPUTS["water_content_lambda"],
    )
    catalyst = RefCatalyst(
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
    )
    cell = RefCell(
        membrane_obj=membrane,
        catalyst_obj=catalyst,
        cathode_pressure=INPUTS["cathode_pressure_bar"],
        add_recombination_catalyst=INPUTS["add_recombination_catalyst"],
    )

    polarization: list[list[float]] = []
    for i in range(1, DIVISIONS_POLARIZATION):
        cd = i * CURRENT_RANGE / DIVISIONS_POLARIZATION
        cv, hfr_free, _, _, _ = cell.Cell_voltage_method(cd)
        polarization.append([cd, 1.23, float(hfr_free), float(cv)])

    crossover: list[list[float]] = []
    divisions_co = int(CURRENT_RANGE / CROSSOVER_STEP)
    for k in range(1, divisions_co):
        cd = k * CROSSOVER_STEP
        h2_flux, _frac, _mols, _ = cell.H2_crossover_method(cd)
        pct_before, pct_after = cell.Recombination_method(cd)
        crossover.append([cd, float(h2_flux), float(pct_before), float(pct_after)])

    return {"polarization": polarization, "crossover": crossover}


def _compare(name: str, mig: list[list[float]], ref: list[list[float]], rel_tol: float) -> int:
    """Compare two curves point-by-point. Returns number of mismatches.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(N) where N is len(mig)
    """
    if len(mig) != len(ref):
        print(f"[FAIL] {name}: length mismatch mig={len(mig)} ref={len(ref)}")
        return 1
    mismatches = 0
    for idx, (m_row, r_row) in enumerate(zip(mig, ref)):
        for col, (m, r) in enumerate(zip(m_row, r_row)):
            if not math.isclose(m, r, rel_tol=rel_tol, abs_tol=1e-15):
                if mismatches < 10:
                    print(f"[FAIL] {name}[{idx}][{col}]: mig={m} ref={r}")
                mismatches += 1
    return mismatches


def main() -> int:
    """Generate, validate, and write snapshots.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(D)
    """
    out_dir = Path(__file__).resolve().parent.parent / "tests" / "engine" / "cell" / "fixtures"
    out_dir.mkdir(parents=True, exist_ok=True)

    mig = _build_migrated_curves()
    ref = _build_refcode_curves()

    total_mismatches = _compare("polarization", mig["polarization"], ref["polarization"], rel_tol=1e-12)
    total_mismatches += _compare("crossover", mig["crossover"], ref["crossover"], rel_tol=1e-12)

    if total_mismatches > 0:
        print(f"ABORT: {total_mismatches} mismatches between migrated and refcode. Snapshots NOT written.")
        return 1

    (out_dir / "polarization_nafion212_pt_60c.json").write_text(
        json.dumps(mig["polarization"], indent=2)
    )
    (out_dir / "crossover_nafion212_pt_60c.json").write_text(
        json.dumps(mig["crossover"], indent=2)
    )
    print(f"OK: snapshots written to {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 3: Run the script — this must succeed before snapshot tests are written**

Run:
```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner python scripts/generate_cell_golden_snapshots.py
```
Expected: `OK: snapshots written to /app/tests/engine/cell/fixtures`. The two JSON files appear in `tests/engine/cell/fixtures/`.

If the script reports `ABORT: N mismatches`, do NOT proceed. The port has a bug — read the first 10 reported mismatches, fix the port in Tasks 2–5, re-run.

- [ ] **Step 4: Commit script and snapshots**

```bash
git add scripts/generate_cell_golden_snapshots.py tests/engine/cell/__init__.py tests/engine/cell/fixtures/
git commit -m "test(engine/cell): generate and fix golden curve snapshots"
```

---

## Task 7: Golden-curve tests

**Files:**
- Create: `tests/engine/cell/test_golden_curves.py`

- [ ] **Step 1: Write the failing tests**

```python
"""Golden tests for the cell-layer polarization and crossover curves.

Locks the migrated package to the snapshots produced by
`scripts/generate_cell_golden_snapshots.py`. If a port change introduces drift,
these tests fail and force an explicit review.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from app.engine.cell.catalyst import Catalyst
from app.engine.cell.electrolysis_cell import Electrolysis_cell
from app.engine.cell.membrane import Membrane

# Same INPUTS as scripts/generate_cell_golden_snapshots.py — must stay in sync.
INPUTS = {
    "membrane_name": "Nafion 212",
    "initial_thickness_cm": 0.005,
    "membrane_density": 2.0,
    "FRR_list": [0.0, 0.000244, 0.000488, 0.000732, 0.000976],
    "operating_temperature_K": 333.0,
    "water_content_lambda": 22,
    "catalyst_name": "Iridium",
    "loading_mg_per_cm2": 1.0,
    "contact_resistance": 0.08,
    "active_catalyst_fraction": 1.0,
    "I0_anode_standard_t0": 1.6e-5,
    "I0_inf_anode_60C_t0": 0.0009,
    "peak_loss_rate": 4.5,
    "potential_step_dissolution": 0.5,
    "shutdown_degradation_factor": 0.999,
    "HFR_growth_const": 5e-8,
    "cathode_pressure_bar": 30.0,
    "add_recombination_catalyst": "No",
}
CURRENT_RANGE = 4
DIVISIONS_POLARIZATION = 1500
CROSSOVER_STEP = 0.25
FIXTURES = Path(__file__).parent / "fixtures"


def _build_cell() -> Electrolysis_cell:
    """Construct the deterministic cell fixture.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    membrane = Membrane(
        name=INPUTS["membrane_name"],
        initial_thickness_cm=INPUTS["initial_thickness_cm"],
        density=INPUTS["membrane_density"],
        FRR_list=INPUTS["FRR_list"],
        operating_temperature_K=INPUTS["operating_temperature_K"],
        water_content_lambda=INPUTS["water_content_lambda"],
    )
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
    )
    return Electrolysis_cell(
        membrane_obj=membrane,
        catalyst_obj=catalyst,
        cathode_pressure=INPUTS["cathode_pressure_bar"],
        add_recombination_catalyst=INPUTS["add_recombination_catalyst"],
    )


def test_polarization_curve_matches_golden_nafion212_pt_60c() -> None:
    """1500-point polarization curve matches the locked snapshot.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(D) where D=DIVISIONS_POLARIZATION
    """
    cell = _build_cell()
    golden = json.loads((FIXTURES / "polarization_nafion212_pt_60c.json").read_text())
    assert len(golden) == DIVISIONS_POLARIZATION - 1

    for i in range(1, DIVISIONS_POLARIZATION):
        cd = i * CURRENT_RANGE / DIVISIONS_POLARIZATION
        cv, hfr_free, _, _, _ = cell.Cell_voltage_method(cd)
        row = golden[i - 1]
        assert math.isclose(row[0], cd, rel_tol=1e-12)
        assert row[1] == 1.23
        assert math.isclose(row[2], float(hfr_free), rel_tol=1e-12, abs_tol=1e-15), (
            f"row {i}: hfr_free mig={hfr_free} golden={row[2]}"
        )
        assert math.isclose(row[3], float(cv), rel_tol=1e-12, abs_tol=1e-15), (
            f"row {i}: cell_voltage mig={cv} golden={row[3]}"
        )


def test_crossover_curve_matches_golden_nafion212_pt_60c() -> None:
    """Crossover curve matches the locked snapshot.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(N) where N is crossover divisions
    """
    cell = _build_cell()
    golden = json.loads((FIXTURES / "crossover_nafion212_pt_60c.json").read_text())
    divisions_co = int(CURRENT_RANGE / CROSSOVER_STEP)
    assert len(golden) == divisions_co - 1

    for k in range(1, divisions_co):
        cd = k * CROSSOVER_STEP
        h2_flux, _frac, _mols, _ = cell.H2_crossover_method(cd)
        pct_before, pct_after = cell.Recombination_method(cd)
        row = golden[k - 1]
        assert math.isclose(row[0], cd, rel_tol=1e-12)
        assert math.isclose(row[1], float(h2_flux), rel_tol=1e-12, abs_tol=1e-15), (
            f"row {k}: h2_flux mig={h2_flux} golden={row[1]}"
        )
        assert math.isclose(row[2], float(pct_before), rel_tol=1e-12, abs_tol=1e-15)
        assert math.isclose(row[3], float(pct_after), rel_tol=1e-12, abs_tol=1e-15)
```

- [ ] **Step 2: Run tests to verify they pass**

Run:
```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest tests/engine/cell/test_golden_curves.py -v
```
Expected: 2 passed.

- [ ] **Step 3: Commit**

```bash
git add tests/engine/cell/test_golden_curves.py
git commit -m "test(engine/cell): lock polarization and crossover golden curves"
```

---

## Task 8: State-mutating method tests

**Files:**
- Create: `tests/engine/cell/test_state_mutating_methods.py`

- [ ] **Step 1: Compute expected literals from the migrated module**

Run:
```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner python -c "
from app.engine.cell.membrane import Membrane
from app.engine.cell.catalyst import Catalyst

m = Membrane('test', 0.005, 2.0, [0.0, 0.000244, 0.000488, 0.000732, 0.000976], 333.0)
m.degrade_method(1.0, 8760)
print('membrane_thickness_after_1y_at_1A_per_cm2:', m.thickness_cm)

c = Catalyst('Iridium', 1.0, 0.08, 1.0, 1.6e-5, 0.0009, 4.5, 0.5, 0.999, 5e-8, 333.0)
new_loading = c.loading_loss_method(1.0, 1.5, 1.4, 2.0)
print('catalyst_loading_after_1h:', new_loading)

c2 = Catalyst('Iridium', 1.0, 0.08, 1.0, 1.6e-5, 0.0009, 4.5, 0.5, 0.999, 5e-8, 333.0)
new_active = c2.shutdown_degradation_method(0.0, 0.5)
print('active_fraction_after_shutdown:', new_active)

c3 = Catalyst('Iridium', 1.0, 0.08, 1.0, 1.6e-5, 0.0009, 4.5, 0.5, 0.999, 5e-8, 333.0)
new_cr = c3.contact_resistance_growth_method(1.5, 8760)
print('contact_resistance_after_1y_at_1.5A:', new_cr)
"
```

Record the four printed numbers. They become the literals in Step 2 below (replace `<MEMBRANE_THICKNESS>`, `<CATALYST_LOADING>`, `<ACTIVE_FRACTION>`, `<CONTACT_RESISTANCE>`).

- [ ] **Step 2: Write the tests**

```python
"""Sanity tests for the state-mutating methods on Membrane and Catalyst.

Each test fixes the result of a single method call to a golden literal computed
from the migrated module. The literals lock the behavior across future refactors.
"""
from __future__ import annotations

import math

from app.engine.cell.catalyst import Catalyst
from app.engine.cell.membrane import Membrane


def _fresh_membrane() -> Membrane:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    return Membrane(
        name="test",
        initial_thickness_cm=0.005,
        density=2.0,
        FRR_list=[0.0, 0.000244, 0.000488, 0.000732, 0.000976],
        operating_temperature_K=333.0,
    )


def _fresh_catalyst() -> Catalyst:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    return Catalyst(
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


def test_membrane_degrade_method_reduces_thickness_to_golden() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    m = _fresh_membrane()
    m.degrade_method(1.0, 8760)
    # Replace with literal from Step 1:
    assert math.isclose(m.thickness_cm, <MEMBRANE_THICKNESS>, rel_tol=1e-12)
    assert m.thickness_cm < 0.005


def test_catalyst_loading_loss_method_reduces_loading_to_golden() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    c = _fresh_catalyst()
    new_loading = c.loading_loss_method(1.0, 1.5, 1.4, 2.0)
    # Replace with literal from Step 1:
    assert math.isclose(new_loading, <CATALYST_LOADING>, rel_tol=1e-12)
    assert c.loading_mg_per_cm2 == new_loading
    assert new_loading < 1.0


def test_catalyst_shutdown_degradation_method_reduces_active_fraction() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    c = _fresh_catalyst()
    new_active = c.shutdown_degradation_method(0.0, 0.5)
    # Replace with literal from Step 1:
    assert math.isclose(new_active, <ACTIVE_FRACTION>, rel_tol=1e-12)
    assert c.active_catalyst_fraction == new_active
    assert new_active < 1.0


def test_catalyst_contact_resistance_growth_method_increases_resistance() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    c = _fresh_catalyst()
    new_cr = c.contact_resistance_growth_method(1.5, 8760)
    # Replace with literal from Step 1:
    assert math.isclose(new_cr, <CONTACT_RESISTANCE>, rel_tol=1e-12)
    assert c.contact_resistance == new_cr
    assert new_cr > 0.08
```

- [ ] **Step 3: Substitute the four literals**

Open the file and replace `<MEMBRANE_THICKNESS>`, `<CATALYST_LOADING>`, `<ACTIVE_FRACTION>`, `<CONTACT_RESISTANCE>` with the values printed in Step 1.

- [ ] **Step 4: Run tests**

Run:
```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest tests/engine/cell/test_state_mutating_methods.py -v
```
Expected: 4 passed.

- [ ] **Step 5: Commit**

```bash
git add tests/engine/cell/test_state_mutating_methods.py
git commit -m "test(engine/cell): lock state-mutating method outputs"
```

---

## Task 9: Serialization-schema tests

**Files:**
- Create: `tests/engine/cell/test_serialization_schema.py`

- [ ] **Step 1: Write the tests**

```python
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
```

- [ ] **Step 2: Run tests**

Run:
```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest tests/engine/cell/test_serialization_schema.py -v
```
Expected: 3 passed.

- [ ] **Step 3: Commit**

```bash
git add tests/engine/cell/test_serialization_schema.py
git commit -m "test(engine/cell): lock to_dict schemas"
```

---

## Task 10: Wire `stage2_cell_design.py` to the migrated package

**Files:**
- Modify: `app/engine/stages/stage2_cell_design.py:19,91-95`

- [ ] **Step 1: Edit the imports header**

Replace line 19:
```python
from app.engine.stages._engine_imports import setup_engine_path, get_engine_data_path
```
with:
```python
from app.engine.stages._engine_imports import get_engine_data_path
```

- [ ] **Step 2: Edit the body of `run()`**

Find lines 91-95:
```python
    setup_engine_path()
    data_path = get_engine_data_path()
    from modules.objects.Membrane import Membrane
    from modules.objects.Catalyst import Catalyst
    from modules.objects.Electrolysis_cell import Electrolysis_cell
```
Replace with:
```python
    data_path = get_engine_data_path()
    from app.engine.cell.membrane import Membrane
    from app.engine.cell.catalyst import Catalyst
    from app.engine.cell.electrolysis_cell import Electrolysis_cell
```

- [ ] **Step 3: Verify the file no longer references `setup_engine_path` or `modules.objects.`**

Run: `grep -nE "setup_engine_path|modules\.objects" app/engine/stages/stage2_cell_design.py`
Expected: no output (exit code 1).

- [ ] **Step 4: Re-run the cell-layer tests against the updated stage 2**

Run:
```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest tests/engine/cell/ -v
```
Expected: 9 passed.

- [ ] **Step 5: Commit**

```bash
git add app/engine/stages/stage2_cell_design.py
git commit -m "refactor(engine/stages): wire stage2 to app.engine.cell, drop setup_engine_path"
```

---

## Task 11: Architectural no-regression test

**Files:**
- Create: `tests/test_stage2_uses_app_engine_cell.py`

- [ ] **Step 1: Write the test**

```python
"""Lock stage 2's cell-layer imports to the migrated package.

Prevents accidental regression back to the refcode `from modules.objects.…`
path or to `setup_engine_path()`.
"""
from __future__ import annotations

import inspect


def test_stage2_imports_from_app_engine_cell_only() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    from app.engine.stages import stage2_cell_design

    src = inspect.getsource(stage2_cell_design)
    assert "modules.objects" not in src, (
        "stage2_cell_design must import from app.engine.cell, not from refcode modules.objects.*"
    )
    assert "setup_engine_path()" not in src, (
        "stage2_cell_design must not invoke setup_engine_path() — the cell layer is migrated"
    )
    assert "from app.engine.cell.membrane import Membrane" in src
    assert "from app.engine.cell.catalyst import Catalyst" in src
    assert "from app.engine.cell.electrolysis_cell import Electrolysis_cell" in src
```

- [ ] **Step 2: Run test**

Run:
```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest tests/test_stage2_uses_app_engine_cell.py -v
```
Expected: 1 passed.

- [ ] **Step 3: Commit**

```bash
git add tests/test_stage2_uses_app_engine_cell.py
git commit -m "test(stage2): lock cell-layer imports to app.engine.cell"
```

---

## Task 12: Full regression suite and smoke verification

- [ ] **Step 1: Run the no-E2E regression suite**

Run:
```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest tests/ -q --ignore=tests/e2e --ignore=tests/uat --ignore=tests/load --ignore=tests/volume --ignore=tests/recovery --ignore=tests/security --ignore=tests/mutation --ignore=tests/integration
```
Expected: all green, no regressions. The previously-known integration test failure (`test_create_scenario_without_session_succeeds` — pre-existing DB-test schema setup issue) is correctly excluded by `--ignore=tests/integration`.

If any test fails that was green at the start of this plan, do not proceed — fix the regression first.

- [ ] **Step 2: Verify web container is healthy**

Run:
```
docker exec devel_a_lcoh-lcoh-web-1 python -c "
import urllib.request
r = urllib.request.urlopen('http://localhost:8000/', timeout=5)
print('HTTP', r.status)
"
```
Expected: `HTTP 200`.

- [ ] **Step 3: Verify stage 2 runs end-to-end inside the container with the migrated path**

Run:
```
docker exec devel_a_lcoh-lcoh-web-1 python -c "
from app.engine.stages import stage2_cell_design
print('stage2 import OK; source clean:',
      'modules.objects' not in __import__('inspect').getsource(stage2_cell_design))
"
```
Expected: `stage2 import OK; source clean: True`.

- [ ] **Step 4: Smoke manual (operator-only, not scripted)**

In a browser, open `http://a_lcoh.dev.zt`, log in, create a new scenario, and run the wizard through Step 4. Verify:
- Step 2 finishes without error.
- Polarization and crossover charts render.
- `output_summary` JSON in DB matches the pre-spike scenarios for the same inputs (operator's call).

If the manual smoke surfaces a divergence, the golden-curve tests would have caught it numerically — investigate before proceeding.

- [ ] **Step 5: Final commit (if anything was edited during smoke; otherwise skip)**

```bash
git status
# If clean, no commit needed.
```

---

## Self-Review

**Spec coverage:**
- §3 objectives 1–3 → covered by Tasks 2–5 (port), Task 10 (wire stage 2), Task 11 (lock), Task 12 (regression).
- §4.1 file structure → covered by Tasks 1–5.
- §4.2 naming policy → enforced by verbatim ports in Tasks 2–5 + reinforced by §Conventions.
- §4.3 stage 2 changes → Task 10.
- §4.4 9 tests + 1 architectural → Tasks 7–9 + 11 (verified count: 2 + 4 + 3 + 1 = 10).
- §4.5 snapshot generator with refcode parity check → Task 6.
- §4.6 smoke → Task 12.
- §6 acceptance criteria → every item covered by a task.

**Placeholder scan:** Task 8 Step 1 has `<MEMBRANE_THICKNESS>`, `<CATALYST_LOADING>`, `<ACTIVE_FRACTION>`, `<CONTACT_RESISTANCE>` placeholders — but these are explicitly populated by running the Step 1 command and substituting in Step 3. This is intentional (the values depend on the migrated module and must be captured at execution time, exactly as in the electrode_area spike).

**Type / naming consistency:** every method named in earlier tasks (`Cell_voltage_method`, `H2_crossover_method`, `Recombination_method`, `degrade_method`, `loading_loss_method`, `shutdown_degradation_method`, `contact_resistance_growth_method`, `Cell_HFR_method`, `exchange_current_method`, `conductivity_method`, `membrane_resistance_method`) is invoked with the same name in tests/integrations. Attribute names (`thickness_cm`, `loading_mg_per_cm2`, `active_catalyst_fraction`, `contact_resistance`, `FRR_list`, `operating_temperature_K`) match the refcode case verbatim.

---

**Plan complete and saved to `docs/superpowers/plans/2026-05-11-cell-layer-engine-extraction.md`.**
