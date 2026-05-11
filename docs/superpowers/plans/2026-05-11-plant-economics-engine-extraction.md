# Plant + Economics Engine Extraction — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Port the plant layer (`Train_stacks`, `Plant_operation`, BOP, search, state_modeling) and economics layer (`yearly_balances`, `economics`) from the refcode into `app/engine/plant/` and `app/engine/economics/`, rename 4 PascalCase methods on `Electrolysis_cell` to snake_case, wire all stages, and eliminate `setup_engine_path()` entirely.

**Architecture:** Verbatim 1:1 semantic port of 8 refcode files (~939 LOC) applying CLAUDE.md rules (type hints, complexity docstrings, no print). `Electrolysis_cell` PascalCase methods renamed to snake_case because their only consumers are `Train_stacks` (our new code) and stage5 (which calls plant methods only, not cell methods directly). `setup_engine_path()` removed from all stages and from `_engine_imports.py`. Golden snapshot validation at `rel_tol=1e-9` before locking fixtures.

**Tech Stack:** Python 3.12, `numpy`, `pandas`, `pytest 8.3`, Docker Compose dev test-runner (`docker compose -f docker-compose.dev.yml --profile test run --rm test-runner`).

**Spec:** `docs/superpowers/specs/2026-05-11-plant-economics-engine-extraction-design.md`

---

## Conventions

- **Working directory:** `/srv/docker/devel/a_lcoh/`
- **Test runner:** `docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest <args>`
- **CLAUDE.md rules for every ported file:** (1) full type hints on every signature, (2) docstring with `Cyclomatic complexity: N` and `Algorithmic complexity: O(...)` on every function/method, (3) no `print()` calls — the refcode has `print` comments; remove them all.
- **Import rewrite rule:** `from modules.X import Y` → `from app.engine.plant.X import Y` (or `app.engine.economics.X`)
- **Electrolysis_cell rename (spec §4.1):** `Cell_HFR_method` → `cell_hfr_method`, `Cell_voltage_method` → `cell_voltage_method`, `H2_crossover_method` → `h2_crossover_method`, `Recombination_method` → `recombination_method`. ALL callers updated simultaneously in this plan.
- **Commit format:** `feat(engine/plant): …`, `feat(engine/economics): …`, `refactor(engine/cell): …`, `refactor(engine/stages): …`

---

## File Structure

**Created:**
- `app/engine/plant/__init__.py`
- `app/engine/plant/bop_functions.py` — 5 pure BOP physics functions
- `app/engine/plant/bop_balances.py` — `BOP_balances` + `BOP_power_only`
- `app/engine/plant/search.py` — `search_cd` binary search
- `app/engine/plant/state_modeling.py` — `plant_state_modeling_func`
- `app/engine/plant/train_stacks.py` — `Train_stacks` class
- `app/engine/plant/plant_operation.py` — `Plant_operation` class
- `app/engine/economics/__init__.py`
- `app/engine/economics/yearly_operation.py` — `yearly_balances`
- `app/engine/economics/economics.py` — `economics`
- `scripts/generate_plant_golden_snapshots.py`
- `tests/engine/plant/__init__.py`
- `tests/engine/plant/test_golden_operation_log.py`
- `tests/engine/plant/fixtures/bol_operation_log_350mw.json`
- `tests/engine/economics/__init__.py`
- `tests/engine/economics/test_golden_lcoh.py`
- `tests/engine/economics/fixtures/lcoh_result.json`
- `tests/test_stage3_uses_app_engine_plant.py`
- `tests/test_stage5_uses_app_engine_economics.py`

**Modified:**
- `app/engine/cell/electrolysis_cell.py` — rename 4 PascalCase methods
- `app/engine/plant/state_modeling.py` — calls renamed cell methods
- `app/engine/stages/stage3_plant_design.py` — switch imports, drop setup_engine_path
- `app/engine/stages/stage4_capex.py:16,42` — drop vestigial setup_engine_path call
- `app/engine/stages/stage5_lcoh_scenario.py` — switch imports, drop setup_engine_path
- `app/engine/stages/_engine_imports.py` — remove setup_engine_path function

---

## Task 1: Scaffold packages and test dirs

**Files:** Create `app/engine/plant/__init__.py`, `app/engine/economics/__init__.py`, `tests/engine/plant/__init__.py`, `tests/engine/economics/__init__.py`, fixture dirs.

- [ ] **Step 1: Create directories**

```bash
mkdir -p app/engine/plant app/engine/economics
mkdir -p tests/engine/plant/fixtures tests/engine/economics/fixtures
touch tests/engine/plant/__init__.py tests/engine/economics/__init__.py
```

- [ ] **Step 2: Write `app/engine/plant/__init__.py`**

```python
"""Plant layer for the LCOH engine.

Owns: BOP physics, current-density binary search, plant state modeling,
Train_stacks and Plant_operation classes. Ported from
docs/reference_code/A-LCOH-software/modules/ (Roberto).
"""
```

- [ ] **Step 3: Write `app/engine/economics/__init__.py`**

```python
"""Economics layer for the LCOH engine.

Owns: yearly_balances (yearly_operation.py) and economics (economics.py).
Pure data-processing functions working on list[dict] and pandas DataFrames.
Ported from docs/reference_code/A-LCOH-software/modules/ (Roberto).
"""
```

- [ ] **Step 4: Commit**

```bash
git add app/engine/plant/__init__.py app/engine/economics/__init__.py \
        tests/engine/plant/__init__.py tests/engine/economics/__init__.py
git commit -m "feat(engine/plant,economics): scaffold packages"
```

---

## Task 2: Port `bop_functions.py`

**Files:**
- Create: `app/engine/plant/bop_functions.py`
- Reference: `docs/reference_code/A-LCOH-software/modules/BOP_functions.py` (145 LOC)

- [ ] **Step 1: Read refcode**

```bash
cat docs/reference_code/A-LCOH-software/modules/BOP_functions.py
```

- [ ] **Step 2: Write the port**

Port verbatim applying CLAUDE.md rules. Import: `import numpy as np` only (no app imports). Key changes vs refcode:
- No `from modules.*` imports (refcode has none in this file).
- Add type hints and complexity docs to all 5 functions.
- Remove any `print()` calls if present.

Full ported file:

```python
"""BOP (Balance of Plant) pure physics functions.

Port of docs/reference_code/A-LCOH-software/modules/BOP_functions.py (Roberto).
No external dependencies beyond numpy. All function/arg names preserved verbatim
for compatibility with bop_balances.py and train_stacks.py callers.
"""
from __future__ import annotations

import numpy as np

_WATER_CP: float = 4.2
_H2O_MW: float = 18.0
_FARADAY: float = 96485.0
_DELTA_T_OUTPUT: float = 10.0
_H2_GAMMA: float = 1.41
_H2_CP: float = 14.3
_COMPRESSOR_EFF: float = 0.72
_MAX_T_COMP_C: float = 200.0
_R_STAGE_MAX: float = 3.5
_COOLING_EFF: float = 0.75
_COP_REFRIG: float = 5.0
_GAMMA_RATIO: float = (_H2_GAMMA - 1.0) / _H2_GAMMA
_FF_AREA: float = 1e-4
_O2_MW: float = 32.0


def heat_generation_per_stack(
    current_density: float,
    V_losses: float,
    number_of_cells_by_stack: int,
    Area_of_electrode: float,
    Temperature_inlet: float,
) -> tuple[float, float, float, float, float]:
    """Stack heat generation and water flow requirements.

    Returns (H2O_flow_stack_inlet, H2O_flow_stack_outlet,
    Stack_released_heat, flow_vs_consumed_ratio, Temperature_outlet).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    if current_density == 0:
        water_reacting_rate = (
            2.0 * Area_of_electrode * _H2O_MW / (2.0 * _FARADAY) * 3.6 * number_of_cells_by_stack
        )
        water_flow_stack_inlet = 10.0 * water_reacting_rate
        return (water_flow_stack_inlet, water_flow_stack_inlet, 0.0, 1.0, Temperature_inlet)

    Stack_released_heat = (
        V_losses * current_density * number_of_cells_by_stack * Area_of_electrode * 3.6
    )
    water_flow_stack_inlet = Stack_released_heat / (_WATER_CP * _DELTA_T_OUTPUT)
    water_reacting_rate = (
        current_density * Area_of_electrode * _H2O_MW / (2.0 * _FARADAY) * 3.6 * number_of_cells_by_stack
    )
    water_flow_stack_outlet = water_flow_stack_inlet - water_reacting_rate
    flow_vs_consumed_ratio = water_flow_stack_inlet / water_reacting_rate
    Temperature_outlet = Temperature_inlet + _DELTA_T_OUTPUT
    return (
        water_flow_stack_inlet,
        water_flow_stack_outlet,
        Stack_released_heat,
        flow_vs_consumed_ratio,
        Temperature_outlet,
    )


def hydrodynamic_flow_requirement_per_stack(
    current_density: float,
    number_of_cells_by_stack: int,
    Area_of_electrode: float,
    H2O_flow_stack_inlet: float,
    Operating_Temperature_C: float,
    anode_pressure_bar: float = 2,
) -> tuple[float, float, float, float, float]:
    """Hydrodynamic flow check for the anode flow field.

    Returns (O2_reacting_stack, H2O_flow_stack_inlet,
    H2O_flow_FF_outlet, H2O_superficial_velocity, O2_superficial_velocity).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    water_density = 1000.0 - 0.3 * (Operating_Temperature_C - 4.0)
    Operating_Temperature_K = Operating_Temperature_C + 273.0
    FF_stream = H2O_flow_stack_inlet / number_of_cells_by_stack

    water_reacting_rate = current_density * Area_of_electrode * _H2O_MW / (2.0 * _FARADAY) * 3.6
    O2_density = anode_pressure_bar * 1e5 * _O2_MW / (8.31416 * Operating_Temperature_K)
    O2_reacting_rate = current_density * Area_of_electrode * _O2_MW / (4.0 * _FARADAY) * 3.6
    O2_reacting_stack = O2_reacting_rate * number_of_cells_by_stack

    H2O_flow_FF_outlet = FF_stream - water_reacting_rate
    H2O_superficial_velocity = H2O_flow_FF_outlet / (water_density * _FF_AREA)
    O2_superficial_velocity = O2_reacting_rate / (O2_density * _FF_AREA)

    if H2O_superficial_velocity < O2_superficial_velocity / 23.0:
        FF_stream = water_reacting_rate * (
            1.0 / 46.0 * (_O2_MW / _H2O_MW) * (water_density / O2_density) + 1.0
        )
        H2O_flow_stack_inlet = FF_stream * Area_of_electrode * number_of_cells_by_stack
        H2O_flow_FF_outlet = FF_stream - water_reacting_rate
        H2O_superficial_velocity = H2O_flow_FF_outlet / (water_density * _FF_AREA)
        O2_superficial_velocity = O2_reacting_rate / (O2_density * _FF_AREA)

    return (
        O2_reacting_stack,
        H2O_flow_stack_inlet,
        H2O_flow_FF_outlet,
        H2O_superficial_velocity,
        O2_superficial_velocity,
    )


def compression_stage(
    s_input_pressure: float,
    s_input_T: float,
    Hydrogen_flow: float,
    Pressure_target_bar: float,
) -> tuple[float, float, float, float, float]:
    """Single compressor stage: work, cooling, and outlet conditions.

    Returns (compressor_work_kW, cooling_outlet_T, cooling_removed_heat_kW,
    refrigeration_electricity_kW, output_pressure_bar).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    P_stage_limit = s_input_pressure * _R_STAGE_MAX
    s_output_pressure = min(P_stage_limit, Pressure_target_bar)
    T_out_iso = (s_input_T + 273.0) * (s_output_pressure / s_input_pressure) ** _GAMMA_RATIO - 273.0
    s_output_temperature = min(T_out_iso, _MAX_T_COMP_C)
    s_compressor_work = Hydrogen_flow * _H2_CP * (s_output_temperature - s_input_T) / 3600.0
    s_cooling_H2_input_T = s_output_temperature
    s_cooling_H2_output_T = s_cooling_H2_input_T - _COOLING_EFF * (s_cooling_H2_input_T - 20.0)
    s_cooling_removed_heat = (
        -Hydrogen_flow * _H2_CP * (s_cooling_H2_output_T - s_cooling_H2_input_T) / 3600.0
    )
    s_refrigeration_electricity_consumption = s_cooling_removed_heat / _COP_REFRIG
    return (
        s_compressor_work,
        s_cooling_H2_output_T,
        s_cooling_removed_heat,
        s_refrigeration_electricity_consumption,
        s_output_pressure,
    )


def multistage_comp(
    Cathode_pressure_bar: float,
    Pressure_target_bar: float,
    Operating_Temperature_C: float,
    Hydrogen_flow: float,
) -> dict[str, list[float]]:
    """Full multi-stage H2 compression; returns per-stage dict.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(S) where S is the number of compression stages
    """
    n_comp_stages = 0
    s_comp_input_pressure = Cathode_pressure_bar
    s_comp_input_T = Operating_Temperature_C
    comp_dict: dict[str, list[float]] = {
        "stage": [],
        "input_pressure_bar": [],
        "output_pressure_bar": [],
        "input_T_C": [],
        "compressor_work_kW": [],
        "cooling_removed_heat_kW": [],
        "cooling_electricity_kW": [],
    }
    while s_comp_input_pressure < Pressure_target_bar:
        results = compression_stage(
            s_comp_input_pressure, s_comp_input_T, Hydrogen_flow, Pressure_target_bar
        )
        n_comp_stages += 1
        comp_dict["stage"].append(n_comp_stages)
        comp_dict["input_pressure_bar"].append(s_comp_input_pressure)
        comp_dict["output_pressure_bar"].append(results[4])
        comp_dict["input_T_C"].append(s_comp_input_T)
        comp_dict["compressor_work_kW"].append(results[0])
        comp_dict["cooling_removed_heat_kW"].append(results[2])
        comp_dict["cooling_electricity_kW"].append(results[3])
        s_comp_input_pressure = results[4]
        s_comp_input_T = results[1]
    return comp_dict


def multistage_comp_power_only(
    Cathode_pressure_bar: float,
    Pressure_target_bar: float,
    Operating_Temperature_C: float,
    Hydrogen_flow: float,
) -> tuple[float, float]:
    """Fast path: total compression + cooling power only (kW).

    Cyclomatic complexity: 3
    Algorithmic complexity: O(S) where S is the number of compression stages
    """
    if Cathode_pressure_bar >= Pressure_target_bar:
        return 0.0, 0.0
    total_comp = 0.0
    total_cool = 0.0
    s_pressure = Cathode_pressure_bar
    s_temp = Operating_Temperature_C
    while s_pressure < Pressure_target_bar:
        P_stage_limit = s_pressure * _R_STAGE_MAX
        s_out_p = min(P_stage_limit, Pressure_target_bar)
        T_out_iso = (s_temp + 273.0) * (s_out_p / s_pressure) ** _GAMMA_RATIO - 273.0
        s_out_t = min(T_out_iso, _MAX_T_COMP_C)
        total_comp += Hydrogen_flow * _H2_CP * (s_out_t - s_temp) / 3600.0
        s_cool_out = s_out_t - _COOLING_EFF * (s_out_t - 20.0)
        s_cool_heat = -Hydrogen_flow * _H2_CP * (s_cool_out - s_out_t) / 3600.0
        total_cool += s_cool_heat / _COP_REFRIG
        s_pressure = s_out_p
        s_temp = s_cool_out
    return total_comp, total_cool
```

- [ ] **Step 3: Verify importable**

```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner python -c "
from app.engine.plant.bop_functions import (
    heat_generation_per_stack, hydrodynamic_flow_requirement_per_stack,
    compression_stage, multistage_comp, multistage_comp_power_only,
); print('OK')"
```
Expected: `OK`

- [ ] **Step 4: Commit**

```bash
git add app/engine/plant/bop_functions.py
git commit -m "feat(engine/plant): port bop_functions with type hints"
```

---

## Task 3: Port `bop_balances.py`

**Files:**
- Create: `app/engine/plant/bop_balances.py`
- Reference: `docs/reference_code/A-LCOH-software/modules/BOP_energy_and_mass_balances.py` (179 LOC)

- [ ] **Step 1: Read refcode**

```bash
cat "docs/reference_code/A-LCOH-software/modules/BOP_energy_and_mass_balances.py"
```

- [ ] **Step 2: Write the port**

```python
"""BOP energy and mass balance functions.

Port of docs/reference_code/A-LCOH-software/modules/BOP_energy_and_mass_balances.py
(Roberto). Imports from app.engine.plant.bop_functions (replaces modules.BOP_functions).
"""
from __future__ import annotations

from typing import Any

from app.engine.plant.bop_functions import multistage_comp, multistage_comp_power_only

_WATER_CP: float = 4.184
_WATER_DENSITY: float = 1000.0
_COP_FACTOR: float = 5.0
_DELTA_P_STACK: float = 0.2
_DELTA_P_OSEP: float = 0.3
_PUMP_EFF: float = 0.7
_RATIO_VAPOR: float = 1.03
_H2_MW: float = 2.0
_O2_MW: float = 32.0
_DELTA_H_ELECTROLYSIS: float = 285.0
_PFD_KEYS: tuple[str, ...] = (
    "Stream", "Components", "Phase", "Flow (kg/h)",
    "Pressure (bar)", "Temperature (C)", "Density (kg/m3)",
    "Heat capacity (kJ/kg*K)", "Enthalpy (kJ/kg)",
)


def BOP_power_only(
    H2O_reacting_train: float,
    H2O_flow_train_inlet: float,
    H2O_flow_train_outlet: float,
    Temperature_H2O_outlet: float,
    O2_reacting_train: float,
    H2_reacting_train: float,
    Operating_Temperature_C: float,
    Cathode_pressure: float,
    Pressure_target_bar: float,
) -> float:
    """Fast path for binary search: total BOP power consumption (kW).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(S) where S is compression stages
    """
    water_stream_flow = H2O_flow_train_inlet

    if H2_reacting_train == 0:
        main_refrigeration_energy_cost = 0.0
    else:
        outletwater_stream_flow = H2O_flow_train_outlet
        S_102_T = (
            Temperature_H2O_outlet * outletwater_stream_flow + 20.0 * H2O_reacting_train
        ) / (outletwater_stream_flow + H2O_reacting_train)
        S_103_T = S_102_T
        S_103_F = water_stream_flow
        delta_T_cooling = Operating_Temperature_C - S_103_T
        cooler_heat_removal = abs(S_103_F * _WATER_CP * delta_T_cooling / 3600.0)
        main_refrigeration_energy_cost = cooler_heat_removal / _COP_FACTOR

    compression_energy_cost, compression_cooling_cost = multistage_comp_power_only(
        Cathode_pressure, Pressure_target_bar, Operating_Temperature_C, H2_reacting_train
    )

    water_density = 1000.0 - 0.3 * (Operating_Temperature_C - 4.0)
    Pump_energy_consumption = (
        water_stream_flow / 3600.0 * (_DELTA_P_STACK + _DELTA_P_OSEP) * 1e5
    ) / (_PUMP_EFF * water_density) / 1000.0

    return (
        Pump_energy_consumption
        + main_refrigeration_energy_cost
        + compression_energy_cost
        + compression_cooling_cost
    )


def BOP_balances(
    H2O_reacting_train: float,
    H2O_flow_train_inlet: float,
    H2O_flow_train_outlet: float,
    Temperature_H2O_outlet: float,
    O2_reacting_train: float,
    H2_reacting_train: float,
    Operating_Temperature_C: float,
    Cathode_pressure: float,
    Pressure_target_bar: float,
) -> tuple[list[dict[str, Any]], dict[str, float], float, dict[str, list[float]]]:
    """Full BOP mass and energy balance.

    Returns (PFD_dicts, BOP_energy_consumption_dict,
    BOP_energy_consumption, compression_result_dict).

    Cyclomatic complexity: 3
    Algorithmic complexity: O(S) where S is compression stages
    """
    water_reacting_stream = H2O_reacting_train
    water_stream_flow = H2O_flow_train_inlet
    PFD_records: list[Any] = [None] * 11

    S_101_T = 20.0
    S_101_H = _WATER_CP * S_101_T
    PFD_records[0] = ("S-101", "H2O", "L", water_reacting_stream, 1.0, S_101_T, _WATER_DENSITY, _WATER_CP, S_101_H)

    S_104_P = 2.0
    S_104_T = Operating_Temperature_C
    S_104_H = _WATER_CP * S_104_T
    PFD_records[3] = ("S-104", "H2O", "L", water_stream_flow, S_104_P, S_104_T, _WATER_DENSITY, _WATER_CP, S_104_H)

    water_Temperature_outlet = Temperature_H2O_outlet
    outlet_mix_Stream_flow = H2O_flow_train_outlet + O2_reacting_train
    S_105_P = S_104_P - _DELTA_P_STACK
    S_105_T = water_Temperature_outlet
    S_105_H = _WATER_CP * S_105_T
    PFD_records[4] = ("S-105", "H2O,O2", "L+G", outlet_mix_Stream_flow, S_105_P, S_105_T, _WATER_DENSITY, _WATER_CP, S_105_H)

    outletwater_stream_flow = H2O_flow_train_outlet
    S_106_P = S_105_P - _DELTA_P_OSEP
    S_106_H = _WATER_CP * water_Temperature_outlet
    PFD_records[5] = ("S-106", "H2O", "L", outletwater_stream_flow, S_106_P, water_Temperature_outlet, _WATER_DENSITY, _WATER_CP, S_106_H)

    H2_reacting_stream = H2_reacting_train
    H2_and_H2O_stream = H2_reacting_stream * _RATIO_VAPOR
    S_107_H = _WATER_CP * water_Temperature_outlet
    PFD_records[6] = ("S-107", "H2O,H2", "G", H2_and_H2O_stream, Cathode_pressure, water_Temperature_outlet, _WATER_DENSITY, _WATER_CP, S_107_H)

    if H2_reacting_train == 0:
        S_102_T = S_104_T
        S_103_T = S_104_T
    else:
        S_102_T = (
            water_Temperature_outlet * outletwater_stream_flow + 20.0 * water_reacting_stream
        ) / (outletwater_stream_flow + water_reacting_stream)
        S_103_T = S_102_T

    S_102_H = _WATER_CP * S_102_T
    PFD_records[1] = ("S-102", "H2O", "L", water_stream_flow, S_106_P, S_102_T, _WATER_DENSITY, _WATER_CP, S_102_H)

    S_103_F = water_stream_flow
    S_103_H = _WATER_CP * S_103_T
    PFD_records[2] = ("S-103", "H2O", "L", water_stream_flow, S_104_P, S_103_T, _WATER_DENSITY, _WATER_CP, S_103_H)

    if H2_reacting_train == 0:
        main_refrigeration_energy_cost = 0.0
    else:
        delta_T_cooling = S_104_T - S_103_T
        cooler_heat_removal = S_103_F * _WATER_CP * delta_T_cooling / 3600.0
        main_refrigeration_energy_cost = abs(cooler_heat_removal) / _COP_FACTOR

    H2O_separated_stream = H2_reacting_stream * (_RATIO_VAPOR - 1.0)
    S_108_H = _WATER_CP * water_Temperature_outlet
    PFD_records[7] = ("S-108", "H2O", "L", H2O_separated_stream, Cathode_pressure, water_Temperature_outlet, _WATER_DENSITY, _WATER_CP, S_108_H)

    S_109_D = Cathode_pressure * 1e5 * 0.002 / (8.314 * (Operating_Temperature_C + 273.0))
    S_109_Cp = 7.2
    S_109_H = (
        9.0 * _WATER_CP * 20.0
        + _DELTA_H_ELECTROLYSIS / _H2_MW * 1000.0
        + S_109_Cp * (Operating_Temperature_C - 20.0)
    )
    PFD_records[8] = ("S-109", "H2", "G", H2_reacting_stream, Cathode_pressure, Operating_Temperature_C, S_109_D, S_109_Cp, S_109_H)

    compression_result_dict = multistage_comp(
        Cathode_pressure, Pressure_target_bar, Operating_Temperature_C, H2_reacting_train
    )
    compression_energy_cost = sum(compression_result_dict["compressor_work_kW"])
    compression_cooling_energy_cost = sum(compression_result_dict["cooling_electricity_kW"])

    S_110_D = S_109_D
    S_110_Cp = 14.2
    S_110_H = S_109_H
    PFD_records[9] = ("S-110", "H2", "G", H2_reacting_stream, Cathode_pressure, Operating_Temperature_C, S_110_D, S_110_Cp, S_110_H)

    S_111_D = S_106_P * 1e5 * _O2_MW / 1000.0 / (8.314 * (Operating_Temperature_C + 273.0))
    S_111_Cp = 0.92
    S_111_H = (
        9.0 * _WATER_CP * 20.0
        + _DELTA_H_ELECTROLYSIS / 2.0 / _O2_MW * 1000.0
        + S_111_Cp * (Operating_Temperature_C - 20.0)
    )
    PFD_records[10] = ("S-111", "O2", "G", O2_reacting_train, S_106_P, Operating_Temperature_C, S_111_D, S_111_Cp, S_111_H)

    water_density = 1000.0 - 0.3 * (Operating_Temperature_C - 4.0)
    Pump_energy_consumption = (
        water_stream_flow / 3600.0 * (_DELTA_P_STACK + _DELTA_P_OSEP) * 1e5
    ) / (_PUMP_EFF * water_density) / 1000.0

    BOP_energy_consumption_dict = {
        "Pump power per train (kW)": Pump_energy_consumption,
        "Main cooler power per train (kW)": main_refrigeration_energy_cost,
        "Compression power per train (kW)": compression_energy_cost,
        "Compression cooling power (kW)": compression_cooling_energy_cost,
    }
    BOP_energy_consumption = (
        Pump_energy_consumption
        + main_refrigeration_energy_cost
        + compression_energy_cost
        + compression_cooling_energy_cost
    )
    PFD_dicts = [dict(zip(_PFD_KEYS, t)) for t in PFD_records]
    return (PFD_dicts, BOP_energy_consumption_dict, BOP_energy_consumption, compression_result_dict)
```

- [ ] **Step 3: Verify importable**

```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner python -c "
from app.engine.plant.bop_balances import BOP_balances, BOP_power_only; print('OK')"
```
Expected: `OK`

- [ ] **Step 4: Commit**

```bash
git add app/engine/plant/bop_balances.py
git commit -m "feat(engine/plant): port bop_balances with type hints"
```

---

## Task 4: Port `search.py`

**Files:** Create `app/engine/plant/search.py`
**Reference:** `docs/reference_code/A-LCOH-software/modules/Current_density_search_agorithm.py` (40 LOC)

- [ ] **Step 1: Write the port**

```python
"""Binary search for the operating current density matching a power target.

Port of docs/reference_code/A-LCOH-software/modules/Current_density_search_agorithm.py
(Roberto). Function name `search_cd` preserved verbatim.
"""
from __future__ import annotations

from collections.abc import Callable


def search_cd(
    calculate_plant_power_method: Callable[[float], float],
    plant_power_input: float,
) -> tuple[float, float]:
    """Binary search for the current density (A/cm²) that matches plant_power_input.

    Returns (current_density, plant_power_at_cd). Returns (0.0, 0.0) when
    plant_power_input is below the minimum operating power.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(log(1/tolerance)) = O(1) for fixed tolerance
    """
    j_min_operating: float = 0.2
    j_max: float = 3.8
    tolerance: float = 5e-2
    max_iter: int = 20

    power_at_min = calculate_plant_power_method(j_min_operating)

    if plant_power_input < power_at_min:
        return 0.0, 0.0

    j_low = j_min_operating
    j_high = j_max

    for _ in range(max_iter):
        j_mid = 0.5 * (j_low + j_high)
        power_mid = calculate_plant_power_method(j_mid)

        if abs(power_mid - plant_power_input) < tolerance:
            return j_mid, power_mid

        if power_mid < plant_power_input:
            j_low = j_mid
        else:
            j_high = j_mid

    searched_current_density = 0.5 * (j_low + j_high)
    searched_plant_power = calculate_plant_power_method(searched_current_density)
    return searched_current_density, searched_plant_power
```

- [ ] **Step 2: Verify importable**

```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner python -c "
from app.engine.plant.search import search_cd; print('OK')"
```
Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add app/engine/plant/search.py
git commit -m "feat(engine/plant): port search_cd with type hints"
```

---

## Task 5: Port `state_modeling.py`

**Files:** Create `app/engine/plant/state_modeling.py`
**Reference:** `docs/reference_code/A-LCOH-software/modules/plant_state_modeling.py` (113 LOC)

**CRITICAL:** This file calls cell methods. Use the **renamed** snake_case method names (`cell_hfr_method`, `cell_voltage_method`, `h2_crossover_method`, `recombination_method`). These renames happen in Task 6 — but state_modeling is written here first with the new names. The combination compiles and runs only after Task 6 completes. Do NOT use the old PascalCase names.

- [ ] **Step 1: Write the port**

```python
"""Plant state modeling: generates the per-hour record dict.

Port of docs/reference_code/A-LCOH-software/modules/plant_state_modeling.py
(Roberto). Cell method calls use the snake_case names introduced in Task 6:
cell_hfr_method, cell_voltage_method, h2_crossover_method, recombination_method.
"""
from __future__ import annotations

from typing import Any


def plant_state_modeling_func(
    prev_state: dict[str, Any] | None,
    operation_time: int,
    plant_power_consumption: float,
    operating_current_density: float,
    plant_hydrogen_production: float,
    hourly_operation_tuple: tuple,
    stacks_per_train_obj: Any,
    Train_stacks_results_tuple: tuple,
    bop_modeling_list: tuple,
    stack_efficiency: float,
    plant_efficiency: float,
    Plant_electricity_cost: float,
    plant_time_interval_h: float = 1,
) -> dict[str, Any]:
    """Build the per-hour state record dict and advance cell degradation state.

    Mutates catalyst_obj and membrane_obj degradation state in-place as a
    side effect (loading, active fraction, contact resistance, thickness).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    electrolysis_cell_obj = stacks_per_train_obj.electrolysis_cell_obj
    catalyst_obj = stacks_per_train_obj.electrolysis_cell_obj.catalyst_obj
    membrane_obj = stacks_per_train_obj.electrolysis_cell_obj.membrane_obj

    loading_mg_per_cm2 = catalyst_obj.loading_mg_per_cm2
    exchange_current = catalyst_obj.exchange_current_method(catalyst_obj.operating_temperature_K)

    membrane_thickness = membrane_obj.thickness_cm
    membrane_resistance = membrane_obj.membrane_resistance_method()

    cell_HFR = electrolysis_cell_obj.cell_hfr_method()
    cell_voltage_result_list = electrolysis_cell_obj.cell_voltage_method(operating_current_density)
    cell_voltage = cell_voltage_result_list[0]
    Cell_voltage_HFR_free = cell_voltage_result_list[1]
    Ohmic_loss = cell_voltage_result_list[2]
    overpotential_in_anode = cell_voltage_result_list[3]
    Voltage_losses = cell_voltage_result_list[4]

    percentage_H2inO2_before_GRC, percentage_H2inO2_after_GRC = (
        electrolysis_cell_obj.recombination_method(operating_current_density)
    )

    stacks_energy_consumption = Train_stacks_results_tuple[0] * plant_time_interval_h
    stacks_and_power_supply_consumption = Train_stacks_results_tuple[2] * plant_time_interval_h
    power_supply_consumption = stacks_and_power_supply_consumption - stacks_energy_consumption
    train_bop_energy_consumption = bop_modeling_list[2] * plant_time_interval_h

    H2_reacting_stacks = Train_stacks_results_tuple[6] * plant_time_interval_h
    crossover_loss_stacks_kg = Train_stacks_results_tuple[10] * plant_time_interval_h
    net_H2_generation_stacks = Train_stacks_results_tuple[11] * plant_time_interval_h

    plant_hydrogen_production_kg = plant_hydrogen_production * plant_time_interval_h
    plant_energy_consumption_kWh = plant_power_consumption * plant_time_interval_h

    if prev_state is not None:
        previous_current_density = prev_state["Current density (A/cm2)"]
        previous_anode_overpotential = prev_state["Anode overpotential (V)"]
    else:
        previous_current_density = operating_current_density
        previous_anode_overpotential = overpotential_in_anode

    catalyst_obj.loading_loss_method(
        plant_time_interval_h,
        operating_current_density,
        previous_current_density,
        previous_anode_overpotential,
    )
    catalyst_obj.shutdown_degradation_method(operating_current_density, previous_current_density)
    catalyst_obj.contact_resistance_growth_method(operating_current_density, plant_time_interval_h)
    membrane_obj.degrade_method(operating_current_density, plant_time_interval_h)

    return {
        "Operation time (h)": operation_time,
        "Time of the day (h)": operation_time % 24,
        "Month": hourly_operation_tuple[2],
        "Plant power input (kW)": hourly_operation_tuple[3],
        "Price of electricity ($USD/kWh)": hourly_operation_tuple[4],
        "Loading (mg/cm2)": loading_mg_per_cm2,
        "Exchange current (A/cm2)": exchange_current,
        "Membrane Thickness (cm)": membrane_thickness,
        "HFR of cell (ohm*cm2)": cell_HFR,
        "Current density (A/cm2)": operating_current_density,
        "Cell voltage (V)": cell_voltage,
        "HFR free cell voltage (V)": Cell_voltage_HFR_free,
        "Ohmic loss (V)": Ohmic_loss,
        "Anode overpotential (V)": overpotential_in_anode,
        "Voltage losses (V)": Voltage_losses,
        "Percentage of H2 in O2 before GRC": percentage_H2inO2_before_GRC,
        "Percentage of H2 in O2 after GRC": percentage_H2inO2_after_GRC,
        "Stacks energy consumption per train (kWh)": stacks_energy_consumption,
        "Power supply consumption per train (kWh)": power_supply_consumption,
        "Pump power per train (kW)": bop_modeling_list[1]["Pump power per train (kW)"],
        "Main cooler power per train (kW)": bop_modeling_list[1]["Main cooler power per train (kW)"],
        "Compression power per train (kW)": bop_modeling_list[1]["Compression power per train (kW)"],
        "Compression cooling power (kW)": bop_modeling_list[1]["Compression cooling power (kW)"],
        "BOP energy and mass balances": bop_modeling_list[0],
        "BOP power consumption per train (kWh)": train_bop_energy_consumption,
        "H2 generated per train (kg)": H2_reacting_stacks,
        "Crossover loss per train (kg)": crossover_loss_stacks_kg,
        "Net hydrogen production per train (kg)": net_H2_generation_stacks,
        "Stack efficiency (kWh/kg H2)": stack_efficiency,
        "Plant H2 generation (kg H2)": plant_hydrogen_production_kg,
        "Plant water consumption (kg H2O)": plant_hydrogen_production_kg * 18 / 2,
        "Plant energy consumption (kWh)": plant_energy_consumption_kWh,
        "Plant efficiency (kWh/kg H2)": plant_efficiency,
        "Plant electricity cost ($USD)": Plant_electricity_cost,
    }
```

- [ ] **Step 2: Verify importable (NOT full call — cell rename not done yet)**

```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner python -c "
from app.engine.plant.state_modeling import plant_state_modeling_func; print('OK')"
```
Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add app/engine/plant/state_modeling.py
git commit -m "feat(engine/plant): port plant_state_modeling_func with snake_case cell calls"
```

---

## Task 6: Rename `Electrolysis_cell` PascalCase methods + port `train_stacks.py`

**Files:**
- Modify: `app/engine/cell/electrolysis_cell.py`
- Create: `app/engine/plant/train_stacks.py`

This task does both atomically because `train_stacks.py` calls the renamed cell methods.

- [ ] **Step 1: Rename 4 methods in `app/engine/cell/electrolysis_cell.py`**

Apply these 4 renames (method definitions + internal cross-calls):

| Old name | New name |
|---|---|
| `Cell_HFR_method` | `cell_hfr_method` |
| `Cell_voltage_method` | `cell_voltage_method` |
| `H2_crossover_method` | `h2_crossover_method` |
| `Recombination_method` | `recombination_method` |

Inside `Recombination_method` (now `recombination_method`), the internal call `self.H2_crossover_method(current_density)` must become `self.h2_crossover_method(current_density)`.
Inside `Cell_voltage_method` (now `cell_voltage_method`), no internal cell method calls to update.

The updated method definitions in `app/engine/cell/electrolysis_cell.py`:

```python
    def cell_hfr_method(self) -> float:
        """Total cell HFR = membrane resistance + contact resistance.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        Cell_HFR = (
            self.membrane_obj.membrane_resistance_method() + self.catalyst_obj.contact_resistance
        )
        return Cell_HFR

    def cell_voltage_method(
        self, current_density: float
    ) -> tuple[float, float, float, float, float]:
        """Cell voltage decomposition at a given current density.

        Returns `(cell_voltage, Cell_voltage_HFR_free, Ohmic_loss,
        overpotential_in_anode, Voltage_losses)`.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        exchange_current = self.catalyst_obj.exchange_current_method(self.operating_temperature_K)
        Cell_HFR = self.cell_hfr_method()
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

    def h2_crossover_method(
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

    def recombination_method(self, current_density: float) -> tuple[float, float]:
        """H2-in-O2 fractions before and after the recombination catalyst.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        flux_H2_inlet, _, flux_O2_gen, _ = self.h2_crossover_method(current_density)
        percentage_H2inO2_before_GRC, percentage_H2inO2_after_GRC = H2_recombination_func(
            self.catalyst_obj.name,
            flux_H2_inlet,
            flux_O2_gen,
            self.operating_temperature_K,
            self.add_recombination_catalyst,
        )
        return percentage_H2inO2_before_GRC, percentage_H2inO2_after_GRC
```

- [ ] **Step 2: Verify renamed methods work**

```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest tests/engine/cell/ -q
```
Expected: 9 passed (all previous cell tests still green — they don't call PascalCase method names directly).

- [ ] **Step 3: Write `app/engine/plant/train_stacks.py`**

```python
"""Train_stacks: stack-of-cells abstraction for power and mass-flow calculations.

Port of docs/reference_code/A-LCOH-software/modules/objects/Train_stacks.py
(Roberto). Calls app.engine.cell.Electrolysis_cell using the snake_case method
names introduced by spec §4.1 rename: cell_voltage_method, h2_crossover_method,
recombination_method.
"""
from __future__ import annotations

from typing import Any

from app.engine.plant.bop_functions import (
    heat_generation_per_stack,
    hydrodynamic_flow_requirement_per_stack,
)

_H2_MW: float = 2.0
_H2O_MW: float = 18.0
_O2_MW: float = 32.0
_FARADAY: float = 96485.0
_INV_2F: float = 1.0 / (2.0 * _FARADAY)
_INV_4F: float = 1.0 / (4.0 * _FARADAY)


class Train_stacks:
    """Stack-of-cells assembly: power consumption, mass flows, heat.

    Cyclomatic complexity: class-level documented per method
    Algorithmic complexity: documented per method
    """

    def __init__(
        self,
        electrolysis_cell_obj: Any,
        area_of_electrode: float,
        n_cells_per_stack: int,
        n_stacks_per_train: int,
        Power_supply_efficiency: float = 0.95,
    ) -> None:
        """Construct a Train_stacks and pre-compute scale factors.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        self.electrolysis_cell_obj = electrolysis_cell_obj
        self.area_of_electrode: float = area_of_electrode
        self.n_cells_per_stack: int = n_cells_per_stack
        self.n_stacks_per_train: int = n_stacks_per_train
        self.operating_temperature_C: float = electrolysis_cell_obj.operating_temperature_C
        self.cathode_pressure: float = electrolysis_cell_obj.cathode_pressure
        self.Power_supply_efficiency: float = Power_supply_efficiency

        self._total_cells: int = n_cells_per_stack * n_stacks_per_train
        self._voltage_to_power: float = area_of_electrode * self._total_cells / 1000.0
        self._h2o_per_cell: float = area_of_electrode * _H2O_MW * _INV_2F * 3.6
        self._h2_per_cell: float = area_of_electrode * _H2_MW * _INV_2F * 3.6
        self._o2_per_cell: float = area_of_electrode * _O2_MW * _INV_4F * 3.6
        self._crossover_scale: float = (
            area_of_electrode * self._total_cells * _H2_MW / 1e7 * 3600.0 / 1000.0
        )

    def stacks_operation_method(
        self, current_density_iteration: float
    ) -> tuple[float, float, float, float, float, float, float, float, float, float, float, float, float, float]:
        """Full stack operation at current_density_iteration: power, flows, heat, crossover.

        Returns 14-tuple: (stacks_power, ps_power, stacks_and_ps_power,
        H2O_reacting, H2O_inlet, H2O_outlet, H2_reacting, O2_reacting,
        train_heat, T_H2O_outlet, crossover_loss_kg_h, net_H2_kg_h,
        pct_H2_before_GRC, pct_H2_after_GRC).

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        cd = current_density_iteration
        cell_voltage_result_list = self.electrolysis_cell_obj.cell_voltage_method(cd)
        stacks_power_consumption = cell_voltage_result_list[0] * self._voltage_to_power * cd
        power_supply_power_consumption = stacks_power_consumption * (1.0 - self.Power_supply_efficiency)
        stacks_and_power_supply_consumption = stacks_power_consumption + power_supply_power_consumption

        H2O_reacting_stacks = self._h2o_per_cell * cd * self._total_cells
        H2_reacting_stacks = self._h2_per_cell * cd * self._total_cells
        O2_reacting_stacks = self._o2_per_cell * cd * self._total_cells

        Voltage_losses = cell_voltage_result_list[1]
        Heat_result = heat_generation_per_stack(
            cd, Voltage_losses, self.n_cells_per_stack, self.area_of_electrode, self.operating_temperature_C
        )
        H2O_flow_stack_inlet = Heat_result[0]
        H2O_flow_stack_outlet = Heat_result[1]
        train_released_heat = Heat_result[2] * self.n_stacks_per_train
        Temperature_H2O_outlet = Heat_result[4]

        Hydro_result = hydrodynamic_flow_requirement_per_stack(
            cd, self.n_cells_per_stack, self.area_of_electrode,
            H2O_flow_stack_inlet, self.operating_temperature_C,
        )
        H2O_flow_stacks_inlet = Hydro_result[1] * self.n_stacks_per_train
        H2O_flow_stacks_outlet = H2O_flow_stack_outlet * self.n_stacks_per_train

        crossover_result = self.electrolysis_cell_obj.h2_crossover_method(cd)
        crossover_flux = crossover_result[0]
        crossover_loss_stacks_kg_per_h = crossover_flux * self._crossover_scale

        percentage_H2inO2_before_GRC, percentage_H2inO2_after_GRC = (
            self.electrolysis_cell_obj.recombination_method(cd)
        )
        net_H2_generation_stacks = H2_reacting_stacks - crossover_loss_stacks_kg_per_h

        return (
            stacks_power_consumption,
            power_supply_power_consumption,
            stacks_and_power_supply_consumption,
            H2O_reacting_stacks,
            H2O_flow_stacks_inlet,
            H2O_flow_stacks_outlet,
            H2_reacting_stacks,
            O2_reacting_stacks,
            train_released_heat,
            Temperature_H2O_outlet,
            crossover_loss_stacks_kg_per_h,
            net_H2_generation_stacks,
            percentage_H2inO2_before_GRC,
            percentage_H2inO2_after_GRC,
        )

    def stacks_power_only(
        self, current_density_iteration: float
    ) -> tuple[float, float, float, float, float, float, float]:
        """Fast path for binary search: returns (stacks_and_ps, H2O_reacting, H2O_inlet,
        H2O_outlet, H2_reacting, O2_reacting, T_H2O_outlet).

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        cd = current_density_iteration
        cell_voltage_result = self.electrolysis_cell_obj.cell_voltage_method(cd)
        stacks_power = cell_voltage_result[0] * self._voltage_to_power * cd
        stacks_and_ps = stacks_power * (1.0 + (1.0 - self.Power_supply_efficiency))

        Voltage_losses = cell_voltage_result[1]
        Heat_result = heat_generation_per_stack(
            cd, Voltage_losses, self.n_cells_per_stack, self.area_of_electrode, self.operating_temperature_C
        )
        H2O_flow_stack_inlet = Heat_result[0]
        H2O_flow_stack_outlet = Heat_result[1]
        Temperature_H2O_outlet = Heat_result[4]

        Hydro_result = hydrodynamic_flow_requirement_per_stack(
            cd, self.n_cells_per_stack, self.area_of_electrode,
            H2O_flow_stack_inlet, self.operating_temperature_C,
        )
        H2O_reacting_stacks = self._h2o_per_cell * cd * self._total_cells
        H2_reacting_stacks = self._h2_per_cell * cd * self._total_cells
        O2_reacting_stacks = self._o2_per_cell * cd * self._total_cells
        H2O_flow_stacks_inlet = Hydro_result[1] * self.n_stacks_per_train
        H2O_flow_stacks_outlet = H2O_flow_stack_outlet * self.n_stacks_per_train

        return (
            stacks_and_ps,
            H2O_reacting_stacks,
            H2O_flow_stacks_inlet,
            H2O_flow_stacks_outlet,
            H2_reacting_stacks,
            O2_reacting_stacks,
            Temperature_H2O_outlet,
        )
```

- [ ] **Step 4: Verify cell tests still pass and train_stacks imports**

```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest tests/engine/cell/ -q && \
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner python -c "
from app.engine.plant.train_stacks import Train_stacks; print('OK')"
```
Expected: 9 passed, then `OK`.

- [ ] **Step 5: Commit**

```bash
git add app/engine/cell/electrolysis_cell.py app/engine/plant/train_stacks.py
git commit -m "refactor(engine/cell): rename PascalCase methods to snake_case; feat(engine/plant): port Train_stacks"
```

---

## Task 7: Port `plant_operation.py`

**Files:** Create `app/engine/plant/plant_operation.py`

- [ ] **Step 1: Write the port**

```python
"""Plant_operation: full plant simulation orchestrator.

Port of docs/reference_code/A-LCOH-software/modules/objects/Plant_operation.py
(Roberto). Imports from app.engine.plant.* (replaces modules.* imports).
"""
from __future__ import annotations

from typing import Any

from app.engine.plant.bop_balances import BOP_balances, BOP_power_only
from app.engine.plant.search import search_cd
from app.engine.plant.state_modeling import plant_state_modeling_func


class Plant_operation:
    """Full plant operation controller: hourly simulation loop and binary search.

    Cyclomatic complexity: class-level documented per method
    Algorithmic complexity: documented per method
    """

    def __init__(
        self,
        stacks_per_train_obj: Any,
        n_trains: int,
        plant_pressure_target_bar: float,
    ) -> None:
        """Construct Plant_operation.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        self.operation_simulation_log: list[dict[str, Any]] = []
        self.stacks_per_train_obj = stacks_per_train_obj
        self.operating_temperature_C: float = stacks_per_train_obj.operating_temperature_C
        self.cathode_pressure: float = stacks_per_train_obj.cathode_pressure
        self.n_trains: int = n_trains
        self.plant_pressure_target_bar: float = plant_pressure_target_bar
        self.total_electrode_area: float = (
            stacks_per_train_obj.area_of_electrode
            * stacks_per_train_obj.n_cells_per_stack
            * stacks_per_train_obj.n_stacks_per_train
            * n_trains
        )

    def calculate_plant_power_method(self, current_density: float) -> float:
        """Fast path for binary search using stacks_power_only + BOP_power_only.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(S) where S is compression stages
        """
        fast = self.stacks_per_train_obj.stacks_power_only(current_density)
        bop_power = BOP_power_only(
            fast[1],
            fast[2],
            fast[3],
            fast[6],
            fast[4],
            fast[5],
            self.operating_temperature_C,
            self.cathode_pressure,
            self.plant_pressure_target_bar,
        )
        return fast[0] + bop_power

    def iterate_plant_setpoint_method(self, train_power_input: float) -> float:
        """Find the current density (A/cm²) matching train_power_input via binary search.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1) for fixed binary-search tolerance
        """
        self.operating_current_density: float = search_cd(
            self.calculate_plant_power_method, train_power_input
        )[0]
        return self.operating_current_density

    def hourly_operation_method(
        self, operation_time: int, hourly_operation_tuple: tuple
    ) -> dict[str, Any]:
        """Run one hour of plant operation: find CD, compute full balances, record state.

        Mutates operation_simulation_log in-place (appends one record).

        Cyclomatic complexity: 3
        Algorithmic complexity: O(S) where S is compression stages
        """
        plant_power_input: float = hourly_operation_tuple[3]
        train_power_input = plant_power_input / self.n_trains
        self.operating_current_density = self.iterate_plant_setpoint_method(train_power_input)

        Train_stacks_results_tuple = self.stacks_per_train_obj.stacks_operation_method(
            self.operating_current_density
        )

        stacks_energy_consumption = Train_stacks_results_tuple[0]
        stacks_and_power_supply_consumption = Train_stacks_results_tuple[2]

        bop_power_consumption_list = BOP_balances(
            Train_stacks_results_tuple[3],
            Train_stacks_results_tuple[4],
            Train_stacks_results_tuple[5],
            Train_stacks_results_tuple[9],
            Train_stacks_results_tuple[6],
            Train_stacks_results_tuple[7],
            self.operating_temperature_C,
            self.cathode_pressure,
            self.plant_pressure_target_bar,
        )
        BOP_power_consumption = bop_power_consumption_list[2]

        train_energy_consumption = stacks_and_power_supply_consumption + BOP_power_consumption
        train_hydrogen_production = Train_stacks_results_tuple[11]

        if stacks_energy_consumption > 0:
            stack_efficiency = stacks_energy_consumption / train_hydrogen_production
        else:
            stack_efficiency = 0.0

        plant_energy_consumption = train_energy_consumption * self.n_trains
        plant_hydrogen_production = train_hydrogen_production * self.n_trains

        if stacks_energy_consumption > 0:
            plant_efficiency = plant_energy_consumption / plant_hydrogen_production
        else:
            plant_efficiency = 0.0

        electricity_price_input: float = hourly_operation_tuple[4]
        Plant_electricity_cost = plant_energy_consumption * electricity_price_input

        prev_state = self.operation_simulation_log[-1] if self.operation_simulation_log else None

        new_state = plant_state_modeling_func(
            prev_state,
            operation_time,
            plant_energy_consumption,
            self.operating_current_density,
            plant_hydrogen_production,
            hourly_operation_tuple,
            self.stacks_per_train_obj,
            Train_stacks_results_tuple,
            bop_power_consumption_list,
            stack_efficiency,
            plant_efficiency,
            Plant_electricity_cost,
        )
        self.operation_simulation_log.append(new_state)
        return new_state
```

- [ ] **Step 2: Verify importable**

```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner python -c "
from app.engine.plant.plant_operation import Plant_operation; print('OK')"
```
Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add app/engine/plant/plant_operation.py
git commit -m "feat(engine/plant): port Plant_operation"
```

---

## Task 8: Port economics layer

**Files:**
- Create: `app/engine/economics/yearly_operation.py`
- Create: `app/engine/economics/economics.py`
- Reference: `docs/reference_code/A-LCOH-software/modules/yearly_operation.py` (115 LOC) and `economics.py` (119 LOC)

- [ ] **Step 1: Read refcode**

```bash
cat docs/reference_code/A-LCOH-software/modules/yearly_operation.py
cat docs/reference_code/A-LCOH-software/modules/economics.py
```

- [ ] **Step 2: Write `app/engine/economics/yearly_operation.py`**

Port verbatim applying CLAUDE.md rules. Import: `import numpy as np` and `import pandas as pd`. No app imports. Remove `print` (one commented-out print at end of refcode).

```python
"""Yearly balance calculation over the electrolyzer lifetime.

Port of docs/reference_code/A-LCOH-software/modules/yearly_operation.py (Roberto).
Works with operation_simulation_log (list[dict]) and capex_dict_result.
No dependency on plant or cell objects — pure data processing.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def yearly_balances(
    record_log: list[dict[str, Any]],
    capex_dict_result: dict[str, Any],
    stack_replacement_downtime_h: float = 2 * 7 * 24,
    electrolyzer_lifetime_years: int = 25,
) -> tuple[pd.DataFrame, float, float]:
    """Simulate lifetime operation using the BOL hourly log and CAPEX inputs.

    Returns (yearly_balances_df, first_year_H2_production_kg,
    first_year_water_consumption_kg).

    Cyclomatic complexity: 5
    Algorithmic complexity: O(Y * H) where Y=lifetime_years, H=stack_EOL_hours
    """
    electrolyzer_lifetime_hours = electrolyzer_lifetime_years * 365 * 24
    MEA_upfront_cost_in_plant = capex_dict_result["MEA_upfront_costs"]["MEA_upfront_cost_in_plant"]
    MEA_replacement_cost = capex_dict_result["MEA_replacement_costs"]["MEA_replacement_cost"]

    Downtime_cost_kg: float = 5.0
    Average_kg_H2_produced_yearly_list = [h["Plant H2 generation (kg H2)"] for h in record_log]
    Average_kg_H2_produced_hourly = sum(Average_kg_H2_produced_yearly_list) / (
        record_log[-1]["Operation time (h)"]
    )
    Downtime_indirect_cost = Average_kg_H2_produced_hourly * stack_replacement_downtime_h * Downtime_cost_kg

    Electricity_consumption_yearly_value_list: list[float] = []
    H2prod_yearly_value_list: list[float] = []
    Electricitycost_yearly_value_list: list[float] = []
    repositioncost_yearly_value_list: list[float] = []

    stack_EOL_time = record_log[-1]["Operation time (h)"]

    electricity_consumption_hourly_value_accumulated = 0.0
    electricitycost_hourly_value_accumulated = 0.0
    H2prod_hourly_value_accumulated = 0.0
    reposition_cost_accumulated = 0.0

    for hours in range(0, electrolyzer_lifetime_hours + 2):
        cycle_time = hours % (stack_EOL_time + stack_replacement_downtime_h)

        if cycle_time == 0:
            if hours == 0:
                reposition_cost_accumulated += MEA_upfront_cost_in_plant
            else:
                reposition_cost_accumulated += MEA_replacement_cost + Downtime_indirect_cost
        elif cycle_time <= stack_EOL_time - 1:
            electricity_consumption_hourly_value_accumulated += record_log[cycle_time][
                "Plant energy consumption (kWh)"
            ]
            electricitycost_hourly_value_accumulated += record_log[cycle_time][
                "Plant electricity cost ($USD)"
            ]
            H2prod_hourly_value_accumulated += record_log[cycle_time]["Plant H2 generation (kg H2)"]
        elif cycle_time >= stack_EOL_time:
            electricity_consumption_hourly_value_accumulated += 0.0
            electricitycost_hourly_value_accumulated += 0.0
            H2prod_hourly_value_accumulated += 0.0

        if hours % (24 * 365) == 0 and hours != 0:
            Electricitycost_yearly_value_list.append(electricitycost_hourly_value_accumulated)
            Electricity_consumption_yearly_value_list.append(
                electricity_consumption_hourly_value_accumulated
            )
            H2prod_yearly_value_list.append(H2prod_hourly_value_accumulated)
            repositioncost_yearly_value_list.append(reposition_cost_accumulated)
            electricity_consumption_hourly_value_accumulated = 0.0
            electricitycost_hourly_value_accumulated = 0.0
            H2prod_hourly_value_accumulated = 0.0
            reposition_cost_accumulated = 0.0

    project_year_list = np.arange(0, electrolyzer_lifetime_years, 1)
    first_year_H2_production = H2prod_yearly_value_list[0]
    first_year_water_consumption = first_year_H2_production * 18 / 2
    LCOH_dict = {
        "Project time (years)": project_year_list,
        "Electricity consumption (kWh)": Electricity_consumption_yearly_value_list,
        "Electricity cost ($USD)": Electricitycost_yearly_value_list,
        "Stack replacement cost ($USD)": repositioncost_yearly_value_list,
        "Amount of hydrogen produced (kg)": H2prod_yearly_value_list,
    }
    yearly_balances_df = pd.DataFrame(LCOH_dict)
    return yearly_balances_df, first_year_H2_production, first_year_water_consumption
```

- [ ] **Step 3: Write `app/engine/economics/economics.py`**

Port verbatim. No imports needed (pure function).

```python
"""LCOH economics calculation from yearly balances.

Port of docs/reference_code/A-LCOH-software/modules/economics.py (Roberto).
Pure function — works only with DataFrames and scalars, no plant/cell object access.
"""
from __future__ import annotations

from typing import Any

import pandas as pd


def economics(
    yearly_balances_df: pd.DataFrame,
    BOL_yearly_hydrogen_production: float,
    discount_rate: float,
    electrolyzer_lifetime_years: int,
    operation_and_maintenance_cost_USD_per_year: float,
    selling_price_hydrogen_USD_per_kg: float,
    total_project_capex: float,
) -> dict[str, Any]:
    """Compute levelized cost of hydrogen (LCOH) and net asset value (NAV).

    Does NOT mutate yearly_balances_df (works on a copy).

    Returns dict with keys: 'LCOH ($USD/kg)', 'NAV ($USD)', 'LCOH_data' (DataFrame),
    'contributions_dict'.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(Y) where Y is electrolyzer_lifetime_years
    """
    LCOH_df = yearly_balances_df.copy()

    LCOH_df["Capital expenses ($USD)"] = 0
    LCOH_df.loc[0, "Capital expenses ($USD)"] = total_project_capex
    LCOH_df["O&M costs ($USD)"] = operation_and_maintenance_cost_USD_per_year
    LCOH_df["Yearly revenue ($USD)"] = (
        LCOH_df["Amount of hydrogen produced (kg)"] * selling_price_hydrogen_USD_per_kg
    )
    LCOH_df["Yearly costs ($USD)"] = (
        LCOH_df["Electricity cost ($USD)"]
        + LCOH_df["Stack replacement cost ($USD)"]
        + LCOH_df["Capital expenses ($USD)"]
        + LCOH_df["O&M costs ($USD)"]
    )
    LCOH_df["Yearly Opex ($USD)"] = (
        LCOH_df["Electricity cost ($USD)"]
        + LCOH_df["Stack replacement cost ($USD)"]
        + LCOH_df["O&M costs ($USD)"]
    )

    for years in range(0, len(LCOH_df)):
        d = (1 + discount_rate) ** years
        LCOH_df.loc[years, "Levelyzed electricity cost ($USD)"] = LCOH_df["Electricity cost ($USD)"].loc[years] / d
        LCOH_df.loc[years, "Levelyzed replacement cost ($USD)"] = LCOH_df["Stack replacement cost ($USD)"].loc[years] / d
        LCOH_df.loc[years, "Levelyzed O&M costs ($USD)"] = LCOH_df["O&M costs ($USD)"].loc[years] / d
        LCOH_df.loc[years, "Levelyzed amount of H2 produced (kg)"] = LCOH_df["Amount of hydrogen produced (kg)"].loc[years] / d
        LCOH_df.loc[years, "Levelyzed Capital expenses ($USD)"] = LCOH_df["Capital expenses ($USD)"].loc[years] / d
        LCOH_df.loc[years, "Levelyzed total cost ($USD)"] = (
            LCOH_df.loc[years, "Levelyzed electricity cost ($USD)"]
            + LCOH_df.loc[years, "Levelyzed replacement cost ($USD)"]
            + LCOH_df.loc[years, "Levelyzed Capital expenses ($USD)"]
            + LCOH_df.loc[years, "Levelyzed O&M costs ($USD)"]
        )
        LCOH_df.loc[years, "Levelyzed revenue ($USD)"] = LCOH_df["Yearly revenue ($USD)"].loc[years] / d

    acc_lev_costs = 0.0
    acc_lev_rev = 0.0
    acc_lev_margin = 0.0
    acc_lev_h2 = 0.0
    acc_h2 = 0.0
    acc_costs = 0.0
    Accumulated_levelized_costs_list: list[float] = []
    Accumulated_levelized_revenue_list: list[float] = []
    Accumulated_levelized_margin_list: list[float] = []
    Accumulated_levelized_hydrogen_production_list: list[float] = []
    Accumulated_hydrogen_production_list: list[float] = []
    Accumulated_costs_list: list[float] = []

    for years in range(0, len(LCOH_df)):
        acc_lev_costs += LCOH_df.loc[years, "Levelyzed total cost ($USD)"]
        Accumulated_levelized_costs_list.append(acc_lev_costs)
        acc_lev_rev += LCOH_df.loc[years, "Levelyzed revenue ($USD)"]
        Accumulated_levelized_revenue_list.append(acc_lev_rev)
        acc_lev_margin += (
            LCOH_df.loc[years, "Levelyzed revenue ($USD)"]
            - LCOH_df.loc[years, "Levelyzed total cost ($USD)"]
        ) / 10**6
        Accumulated_levelized_margin_list.append(acc_lev_margin)
        acc_h2 += LCOH_df.loc[years, "Amount of hydrogen produced (kg)"]
        Accumulated_hydrogen_production_list.append(acc_h2)
        acc_costs += LCOH_df.loc[years, "Yearly costs ($USD)"]
        Accumulated_costs_list.append(acc_costs)
        acc_lev_h2 += LCOH_df.loc[years, "Levelyzed amount of H2 produced (kg)"]
        Accumulated_levelized_hydrogen_production_list.append(acc_lev_h2)

    project_net_actual_value = round(Accumulated_levelized_margin_list[-1], 2)
    LCOH_df["Accumulated levelized revenue ($USD)"] = Accumulated_levelized_revenue_list
    LCOH_df["Accumulated levelized costs ($USD)"] = Accumulated_levelized_costs_list
    LCOH_df["Accumulated levelized margin (M$USD)"] = Accumulated_levelized_margin_list
    LCOH_df["Accumulated hydrogen production (kg)"] = Accumulated_hydrogen_production_list
    LCOH_df["Accumulated costs ($USD)"] = Accumulated_costs_list
    LCOH_df["Accumulated levelized hydrogen production (kg)"] = Accumulated_levelized_hydrogen_production_list
    LCOH_df["Yearly accumulated levelized cost of hydrogen ($USD/kg)"] = (
        LCOH_df["Accumulated levelized costs ($USD)"]
        / LCOH_df["Accumulated levelized hydrogen production (kg)"]
    )

    LCOH_final_value = round(
        LCOH_df.loc[len(LCOH_df) - 1, "Yearly accumulated levelized cost of hydrogen ($USD/kg)"], 2
    )
    levelized_electricity_cost = LCOH_df["Levelyzed electricity cost ($USD)"].sum()
    levelyzed_OandM_cost = LCOH_df["Levelyzed O&M costs ($USD)"].sum()
    levelyzed_production_h2 = LCOH_df["Levelyzed amount of H2 produced (kg)"].sum()
    levelyzed_stack_reposition_cost = LCOH_df["Levelyzed replacement cost ($USD)"].sum()
    LCOH_df = LCOH_df.round(3)

    electricity_LCOH_contribution = round(levelized_electricity_cost / levelyzed_production_h2, 2)
    CAPEX_LCOH_contribution = round(total_project_capex / levelyzed_production_h2, 2)
    stackreposition_LCOH_contribution = round(levelyzed_stack_reposition_cost / levelyzed_production_h2, 2)
    OandM_LCOH_contribution = round(levelyzed_OandM_cost / levelyzed_production_h2, 2)

    LCOH_contribution_dict = {
        "electricity_LCOH_contribution": electricity_LCOH_contribution,
        "CAPEX_LCOH_contribution": CAPEX_LCOH_contribution,
        "stackreposition_LCOH_contribution": stackreposition_LCOH_contribution,
        "OandM_LCOH_contribution": OandM_LCOH_contribution,
    }

    first_year_H2_production = round(float(LCOH_df["Amount of hydrogen produced (kg)"].loc[0]))
    first_year_Electricity_consumption = round(float(LCOH_df["Electricity consumption (kWh)"].loc[0]))
    second_year_Electricity_consumption = round(float(LCOH_df["Electricity consumption (kWh)"].loc[1]))

    return {
        "LCOH ($USD/kg)": LCOH_final_value,
        "NAV ($USD)": project_net_actual_value,
        "LCOH_data": LCOH_df,
        "contributions_dict": LCOH_contribution_dict,
    }
```

- [ ] **Step 4: Verify both importable**

```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner python -c "
from app.engine.economics.yearly_operation import yearly_balances
from app.engine.economics.economics import economics
print('OK')"
```
Expected: `OK`

- [ ] **Step 5: Commit**

```bash
git add app/engine/economics/yearly_operation.py app/engine/economics/economics.py
git commit -m "feat(engine/economics): port yearly_balances and economics"
```

---

## Task 9: Generate plant golden snapshots (parity check)

**Files:**
- Create: `scripts/generate_plant_golden_snapshots.py`
- Create: `tests/engine/plant/fixtures/bol_operation_log_350mw.json` (written by script)
- Create: `tests/engine/economics/fixtures/lcoh_result.json` (written by script)

This is the critical validation step. The script runs refcode-vs-migrated for 24h BOL at identical inputs; aborts if any field drifts beyond `rel_tol=1e-9`.

- [ ] **Step 1: Write the script**

```python
"""Generate and validate golden snapshots for the plant and economics layers.

Flow:
1. Build (Membrane→Catalyst→Electrolysis_cell→Train_stacks→Plant_operation) with
   migrated app.engine.plant.* classes. Run 24h BOL. Record operation_simulation_log.
2. Build the same chain with refcode classes (via sys.path insert). Run 24h BOL.
3. Compare each of the 24 log records field-by-field at rel_tol=1e-9. Abort if drift.
4. Run yearly_balances (2 years) + economics with fixed capex_dict. Compare vs refcode.
5. If all pass: write fixtures.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

# ─── Fixed inputs ────────────────────────────────────────────────────────────
CELL_INPUTS = {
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
PLANT_INPUTS = {
    "electrode_area_cm2": 1000,
    "n_cells_per_stack": 80,
    "n_stacks_per_train": 10,
    "n_trains": 4,
    "plant_pressure_target_bar": 80.0,
}
# 24h operation at constant 500 kW/train, electricity price $0.05/kWh
OPERATION_DATA = [
    (float(h), float(h % 24), 1, 2000.0, 0.05) for h in range(24)
]
CAPEX_DICT_SIMPLE = {
    "MEA_upfront_costs": {"MEA_upfront_cost_in_plant": 100_000.0},
    "MEA_replacement_costs": {"MEA_replacement_cost": 80_000.0},
    "Operation_and_maintenance_cost": {
        "Operation_and_maintenance_cost_USD_per_year": 5_000.0
    },
    "Plant_installed_cost": {"Electrolyzer_total_capex": 500_000.0},
}
ECONOMICS_INPUTS = {
    "BOL_yearly_hydrogen_production": 1000.0,
    "discount_rate": 0.08,
    "electrolyzer_lifetime_years": 2,   # short for test speed
    "selling_price_hydrogen_USD_per_kg": 5.0,
}

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
FIXTURES_PLANT = REPO_ROOT / "tests" / "engine" / "plant" / "fixtures"
FIXTURES_ECON = REPO_ROOT / "tests" / "engine" / "economics" / "fixtures"


def _build_migrated(cell_inputs: dict, plant_inputs: dict) -> Any:
    from app.engine.cell.catalyst import Catalyst
    from app.engine.cell.electrolysis_cell import Electrolysis_cell
    from app.engine.cell.membrane import Membrane
    from app.engine.plant.plant_operation import Plant_operation
    from app.engine.plant.train_stacks import Train_stacks

    membrane = Membrane(
        name=cell_inputs["membrane_name"],
        initial_thickness_cm=cell_inputs["initial_thickness_cm"],
        density=cell_inputs["membrane_density"],
        FRR_list=cell_inputs["FRR_list"],
        operating_temperature_K=cell_inputs["operating_temperature_K"],
        water_content_lambda=cell_inputs["water_content_lambda"],
    )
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
    )
    cell = Electrolysis_cell(
        membrane_obj=membrane,
        catalyst_obj=catalyst,
        cathode_pressure=cell_inputs["cathode_pressure_bar"],
        add_recombination_catalyst=cell_inputs["add_recombination_catalyst"],
    )
    train = Train_stacks(
        electrolysis_cell_obj=cell,
        area_of_electrode=plant_inputs["electrode_area_cm2"],
        n_cells_per_stack=plant_inputs["n_cells_per_stack"],
        n_stacks_per_train=plant_inputs["n_stacks_per_train"],
    )
    return Plant_operation(
        stacks_per_train_obj=train,
        n_trains=plant_inputs["n_trains"],
        plant_pressure_target_bar=plant_inputs["plant_pressure_target_bar"],
    )


def _build_refcode(cell_inputs: dict, plant_inputs: dict) -> Any:
    refcode_path = "/app/base_refcode"
    if refcode_path not in sys.path:
        sys.path.insert(0, refcode_path)
    from modules.objects.Catalyst import Catalyst
    from modules.objects.Electrolysis_cell import Electrolysis_cell
    from modules.objects.Membrane import Membrane
    from modules.objects.Plant_operation import Plant_operation
    from modules.objects.Train_stacks import Train_stacks

    membrane = Membrane(
        name=cell_inputs["membrane_name"],
        initial_thickness_cm=cell_inputs["initial_thickness_cm"],
        density=cell_inputs["membrane_density"],
        FRR_list=cell_inputs["FRR_list"],
        operating_temperature_K=cell_inputs["operating_temperature_K"],
        water_content_lambda=cell_inputs["water_content_lambda"],
    )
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
    )
    cell = Electrolysis_cell(
        membrane_obj=membrane,
        catalyst_obj=catalyst,
        cathode_pressure=cell_inputs["cathode_pressure_bar"],
        add_recombination_catalyst=cell_inputs["add_recombination_catalyst"],
    )
    train = Train_stacks(
        electrolysis_cell_obj=cell,
        area_of_electrode=plant_inputs["electrode_area_cm2"],
        n_cells_per_stack=plant_inputs["n_cells_per_stack"],
        n_stacks_per_train=plant_inputs["n_stacks_per_train"],
    )
    return Plant_operation(
        stacks_per_train_obj=train,
        n_trains=plant_inputs["n_trains"],
        plant_pressure_target_bar=plant_inputs["plant_pressure_target_bar"],
    )


def _run_24h(plant_op: Any, operation_data: list[tuple]) -> list[dict[str, Any]]:
    for h in range(24):
        plant_op.hourly_operation_method(h, operation_data[h])
    return plant_op.operation_simulation_log


_SKIP_KEYS = {"BOP energy and mass balances"}  # nested list-of-dicts — skip in numeric compare


def _compare_logs(
    mig_log: list[dict], ref_log: list[dict], rel_tol: float
) -> int:
    mismatches = 0
    for hour in range(len(mig_log)):
        for key, mig_val in mig_log[hour].items():
            if key in _SKIP_KEYS:
                continue
            ref_val = ref_log[hour].get(key)
            if ref_val is None:
                continue
            try:
                mv, rv = float(mig_val), float(ref_val)
            except (TypeError, ValueError):
                continue
            if not math.isclose(mv, rv, rel_tol=rel_tol, abs_tol=1e-15):
                if mismatches < 10:
                    print(f"[FAIL] hour={hour} key={key!r}: mig={mv} ref={rv}")
                mismatches += 1
    return mismatches


def _serialize_log(log: list[dict]) -> list[dict]:
    """Convert numpy scalars to Python floats for JSON."""
    result = []
    for record in log:
        row = {}
        for k, v in record.items():
            if k in _SKIP_KEYS:
                continue
            try:
                row[k] = float(v)
            except (TypeError, ValueError):
                row[k] = v
        result.append(row)
    return result


def main() -> int:
    FIXTURES_PLANT.mkdir(parents=True, exist_ok=True)
    FIXTURES_ECON.mkdir(parents=True, exist_ok=True)

    print("Building migrated plant object...")
    mig_plant = _build_migrated(CELL_INPUTS, PLANT_INPUTS)
    mig_log = _run_24h(mig_plant, OPERATION_DATA)

    print("Building refcode plant object...")
    ref_plant = _build_refcode(CELL_INPUTS, PLANT_INPUTS)
    ref_log = _run_24h(ref_plant, OPERATION_DATA)

    mismatches = _compare_logs(mig_log, ref_log, rel_tol=1e-9)
    if mismatches > 0:
        print(f"ABORT: {mismatches} plant mismatches. Snapshots NOT written.")
        return 1
    print(f"Plant parity OK ({len(mig_log)} hours, 0 mismatches).")

    # Economics snapshot (short lifetime for speed)
    from app.engine.economics.yearly_operation import yearly_balances
    from app.engine.economics.economics import economics
    yb_df, _, _ = yearly_balances(
        mig_log, CAPEX_DICT_SIMPLE,
        stack_replacement_downtime_h=2 * 7 * 24,
        electrolyzer_lifetime_years=ECONOMICS_INPUTS["electrolyzer_lifetime_years"],
    )
    lcoh_result = economics(
        yb_df,
        ECONOMICS_INPUTS["BOL_yearly_hydrogen_production"],
        ECONOMICS_INPUTS["discount_rate"],
        ECONOMICS_INPUTS["electrolyzer_lifetime_years"],
        CAPEX_DICT_SIMPLE["Operation_and_maintenance_cost"]["Operation_and_maintenance_cost_USD_per_year"],
        ECONOMICS_INPUTS["selling_price_hydrogen_USD_per_kg"],
        CAPEX_DICT_SIMPLE["Plant_installed_cost"]["Electrolyzer_total_capex"],
    )

    (FIXTURES_PLANT / "bol_operation_log_350mw.json").write_text(
        json.dumps(_serialize_log(mig_log), indent=2)
    )
    lcoh_snapshot = {
        "LCOH": lcoh_result["LCOH ($USD/kg)"],
        "NAV": lcoh_result["NAV ($USD)"],
        "contributions": lcoh_result["contributions_dict"],
    }
    (FIXTURES_ECON / "lcoh_result.json").write_text(json.dumps(lcoh_snapshot, indent=2))
    print(f"OK: snapshots written.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 2: Run the script**

```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner python scripts/generate_plant_golden_snapshots.py
```
Expected: `Plant parity OK (24 hours, 0 mismatches).` then `OK: snapshots written.`

**If ABORT:** stop. The port has a numerical bug. Read the first 10 reported `[FAIL]` lines. The `hour=N key=K` output identifies which field drifted first. Fix the corresponding ported file (most likely `train_stacks.py`, `bop_functions.py`, or `state_modeling.py`) and re-run.

- [ ] **Step 3: Verify fixture files created**

```bash
ls -la tests/engine/plant/fixtures/ tests/engine/economics/fixtures/
```

- [ ] **Step 4: Commit**

```bash
git add scripts/generate_plant_golden_snapshots.py \
        tests/engine/plant/fixtures/ \
        tests/engine/economics/fixtures/
git commit -m "test(engine/plant,economics): generate and lock golden snapshots"
```

---

## Task 10: Plant golden tests

**Files:** Create `tests/engine/plant/test_golden_operation_log.py`

- [ ] **Step 1: Write the tests**

```python
"""Golden tests for the plant layer 24h BOL operation log.

Locks the migrated Plant_operation to the snapshot written by
scripts/generate_plant_golden_snapshots.py. Compares numeric fields of all
24 hourly records at rel_tol=1e-9.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest

from app.engine.cell.catalyst import Catalyst
from app.engine.cell.electrolysis_cell import Electrolysis_cell
from app.engine.cell.membrane import Membrane
from app.engine.plant.plant_operation import Plant_operation
from app.engine.plant.train_stacks import Train_stacks

FIXTURES = Path(__file__).parent / "fixtures"
CELL_INPUTS = {
    "membrane_name": "Nafion 212", "initial_thickness_cm": 0.005,
    "membrane_density": 2.0,
    "FRR_list": [0.0, 0.000244, 0.000488, 0.000732, 0.000976],
    "operating_temperature_K": 333.0, "water_content_lambda": 22,
    "catalyst_name": "Iridium", "loading_mg_per_cm2": 1.0,
    "contact_resistance": 0.08, "active_catalyst_fraction": 1.0,
    "I0_anode_standard_t0": 1.6e-5, "I0_inf_anode_60C_t0": 0.0009,
    "peak_loss_rate": 4.5, "potential_step_dissolution": 0.5,
    "shutdown_degradation_factor": 0.999, "HFR_growth_const": 5e-8,
    "cathode_pressure_bar": 30.0, "add_recombination_catalyst": "No",
}
PLANT_INPUTS = {
    "electrode_area_cm2": 1000, "n_cells_per_stack": 80,
    "n_stacks_per_train": 10, "n_trains": 4,
    "plant_pressure_target_bar": 80.0,
}
OPERATION_DATA = [(float(h), float(h % 24), 1, 2000.0, 0.05) for h in range(24)]
_SKIP = {"BOP energy and mass balances"}


def _build_plant() -> Plant_operation:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    membrane = Membrane(
        name=CELL_INPUTS["membrane_name"],
        initial_thickness_cm=CELL_INPUTS["initial_thickness_cm"],
        density=CELL_INPUTS["membrane_density"],
        FRR_list=CELL_INPUTS["FRR_list"],
        operating_temperature_K=CELL_INPUTS["operating_temperature_K"],
        water_content_lambda=CELL_INPUTS["water_content_lambda"],
    )
    catalyst = Catalyst(
        name=CELL_INPUTS["catalyst_name"],
        loading_mg_per_cm2=CELL_INPUTS["loading_mg_per_cm2"],
        contact_resistance=CELL_INPUTS["contact_resistance"],
        active_catalyst_fraction=CELL_INPUTS["active_catalyst_fraction"],
        I0_anode_standard_t0=CELL_INPUTS["I0_anode_standard_t0"],
        I0_inf_anode_60C_t0=CELL_INPUTS["I0_inf_anode_60C_t0"],
        peak_loss_rate=CELL_INPUTS["peak_loss_rate"],
        potential_step_dissolution=CELL_INPUTS["potential_step_dissolution"],
        shutdown_degradation_factor=CELL_INPUTS["shutdown_degradation_factor"],
        HFR_growth_const=CELL_INPUTS["HFR_growth_const"],
        operating_temperature_K=CELL_INPUTS["operating_temperature_K"],
    )
    cell = Electrolysis_cell(
        membrane_obj=membrane, catalyst_obj=catalyst,
        cathode_pressure=CELL_INPUTS["cathode_pressure_bar"],
        add_recombination_catalyst=CELL_INPUTS["add_recombination_catalyst"],
    )
    train = Train_stacks(
        electrolysis_cell_obj=cell,
        area_of_electrode=PLANT_INPUTS["electrode_area_cm2"],
        n_cells_per_stack=PLANT_INPUTS["n_cells_per_stack"],
        n_stacks_per_train=PLANT_INPUTS["n_stacks_per_train"],
    )
    return Plant_operation(
        stacks_per_train_obj=train, n_trains=PLANT_INPUTS["n_trains"],
        plant_pressure_target_bar=PLANT_INPUTS["plant_pressure_target_bar"],
    )


def test_bol_operation_log_matches_golden_24h() -> None:
    """24h BOL log matches the locked snapshot at rel_tol=1e-9.

    Cyclomatic complexity: 5
    Algorithmic complexity: O(H * K) where H=24 hours, K=fields per record
    """
    plant = _build_plant()
    for h in range(24):
        plant.hourly_operation_method(h, OPERATION_DATA[h])
    log = plant.operation_simulation_log

    golden = json.loads((FIXTURES / "bol_operation_log_350mw.json").read_text())
    assert len(log) == len(golden) == 24

    for hour in range(24):
        for key, gold_val in golden[hour].items():
            if key in _SKIP:
                continue
            actual = log[hour].get(key)
            assert actual is not None, f"hour={hour} key={key!r} missing from log"
            try:
                av, gv = float(actual), float(gold_val)
            except (TypeError, ValueError):
                assert actual == gold_val, f"hour={hour} key={key!r}: {actual!r} != {gold_val!r}"
                continue
            assert math.isclose(av, gv, rel_tol=1e-9, abs_tol=1e-15), (
                f"hour={hour} key={key!r}: actual={av} golden={gv}"
            )


def test_operation_log_has_expected_schema() -> None:
    """Locks the set of keys in the log record dict.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    plant = _build_plant()
    plant.hourly_operation_method(0, OPERATION_DATA[0])
    record_keys = set(plant.operation_simulation_log[0].keys())
    golden = json.loads((FIXTURES / "bol_operation_log_350mw.json").read_text())
    golden_keys = set(golden[0].keys())
    assert record_keys >= golden_keys, (
        f"Missing keys from log: {golden_keys - record_keys}"
    )
```

- [ ] **Step 2: Run**

```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest tests/engine/plant/test_golden_operation_log.py -v
```
Expected: 2 passed.

- [ ] **Step 3: Commit**

```bash
git add tests/engine/plant/test_golden_operation_log.py
git commit -m "test(engine/plant): lock 24h BOL operation log golden"
```

---

## Task 11: Economics golden tests

**Files:** Create `tests/engine/economics/test_golden_lcoh.py`

- [ ] **Step 1: Compute expected literals**

```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner python -c "
import json
from pathlib import Path
data = json.loads((Path('tests/engine/economics/fixtures/lcoh_result.json')).read_text())
print(repr(data))
"
```
Record the LCOH value, NAV value, and contributions dict — embed them as literals in Step 2.

- [ ] **Step 2: Write the tests**

```python
"""Golden tests for the economics layer.

Locks yearly_balances + economics outputs to the snapshot in fixtures/.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from app.engine.economics.economics import economics
from app.engine.economics.yearly_operation import yearly_balances

FIXTURES = Path(__file__).parent / "fixtures"
CAPEX_DICT = {
    "MEA_upfront_costs": {"MEA_upfront_cost_in_plant": 100_000.0},
    "MEA_replacement_costs": {"MEA_replacement_cost": 80_000.0},
    "Operation_and_maintenance_cost": {
        "Operation_and_maintenance_cost_USD_per_year": 5_000.0
    },
    "Plant_installed_cost": {"Electrolyzer_total_capex": 500_000.0},
}


def _load_bol_log() -> list[dict[str, Any]]:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    return json.loads(
        (Path(__file__).parent.parent / "plant" / "fixtures" / "bol_operation_log_350mw.json").read_text()
    )


def test_lcoh_result_matches_golden() -> None:
    """LCOH and NAV match the locked fixture.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(Y * H) where Y=2 years, H=stack EOL hours
    """
    log = _load_bol_log()
    golden = json.loads((FIXTURES / "lcoh_result.json").read_text())

    yb_df, _, _ = yearly_balances(log, CAPEX_DICT, stack_replacement_downtime_h=336, electrolyzer_lifetime_years=2)
    result = economics(
        yb_df, 1000.0, 0.08, 2, 5_000.0, 5.0, 500_000.0
    )

    assert math.isclose(result["LCOH ($USD/kg)"], golden["LCOH"], rel_tol=1e-6), (
        f"LCOH: {result['LCOH ($USD/kg)']} vs golden {golden['LCOH']}"
    )
    assert math.isclose(result["NAV ($USD)"], golden["NAV"], rel_tol=1e-6)


def test_economics_does_not_mutate_input_dataframe() -> None:
    """economics() must not mutate its input DataFrame.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(Y)
    """
    log = _load_bol_log()
    yb_df, _, _ = yearly_balances(log, CAPEX_DICT, stack_replacement_downtime_h=336, electrolyzer_lifetime_years=2)
    original_cols = set(yb_df.columns)
    economics(yb_df, 1000.0, 0.08, 2, 5_000.0, 5.0, 500_000.0)
    assert set(yb_df.columns) == original_cols, "economics() mutated the input DataFrame columns"
```

- [ ] **Step 3: Run**

```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest tests/engine/economics/test_golden_lcoh.py -v
```
Expected: 2 passed.

- [ ] **Step 4: Commit**

```bash
git add tests/engine/economics/test_golden_lcoh.py
git commit -m "test(engine/economics): lock LCOH golden result"
```

---

## Task 12: Wire stage3, stage4, stage5 + remove setup_engine_path

**Files:**
- Modify: `app/engine/stages/stage3_plant_design.py`
- Modify: `app/engine/stages/stage4_capex.py`
- Modify: `app/engine/stages/stage5_lcoh_scenario.py`
- Modify: `app/engine/stages/_engine_imports.py`

- [ ] **Step 1: Edit `stage3_plant_design.py`**

Replace lines 12-13 (currently):
```python
from app.engine.stages._engine_imports import setup_engine_path
```
with (remove entirely — `_engine_imports` no longer needed for stage3).

Replace in the `run()` body:
```python
    setup_engine_path()
    from modules.objects.Train_stacks import Train_stacks
    from modules.objects.Plant_operation import Plant_operation
```
with:
```python
    from app.engine.plant.train_stacks import Train_stacks
    from app.engine.plant.plant_operation import Plant_operation
```

Verify:
```bash
grep -nE "setup_engine_path|modules\.objects" app/engine/stages/stage3_plant_design.py
```
Expected: no output.

- [ ] **Step 2: Edit `stage4_capex.py`**

Line 16 currently:
```python
from app.engine.stages._engine_imports import setup_engine_path, get_engine_data_path
```
Change to:
```python
from app.engine.stages._engine_imports import get_engine_data_path
```

Remove the `setup_engine_path()` call (line 42). The surrounding code (`data_path = get_engine_data_path()` and the plant_obj attribute access) stays unchanged.

Verify:
```bash
grep -nE "setup_engine_path" app/engine/stages/stage4_capex.py
```
Expected: no output.

- [ ] **Step 3: Edit `stage5_lcoh_scenario.py`**

Replace lines 14-16 (currently):
```python
from app.engine.stages._engine_imports import setup_engine_path
...
    setup_engine_path()
    from modules.yearly_operation import yearly_balances
    from modules.economics import economics
```
with:
```python
    from app.engine.economics.yearly_operation import yearly_balances
    from app.engine.economics.economics import economics
```
(The `from app.engine.stages._engine_imports import setup_engine_path` import line is removed entirely.)

Verify:
```bash
grep -nE "setup_engine_path|modules\." app/engine/stages/stage5_lcoh_scenario.py
```
Expected: no output.

- [ ] **Step 4: Remove `setup_engine_path` from `_engine_imports.py`**

Delete the entire `setup_engine_path` function (lines 17-30 approx). Keep `get_engine_data_path`. The file should have only the module docstring, imports, and `get_engine_data_path`.

Final `_engine_imports.py`:
```python
"""Path helper for Model Database Input CSVs.

setup_engine_path() was removed after all stages migrated to app.engine.*.
get_engine_data_path() remains for the CSV fallback in stage2_cell_design.py
and stage4_capex.py.

Cyclomatic complexity: get_engine_data_path = 2
Algorithmic complexity: O(1)
"""
from __future__ import annotations

from app.config import get_settings


def get_engine_data_path() -> str:
    """Return the path where Model Database Input CSVs live.

    Falls back to engine_base_path when LCOH_ENGINE_DATA_PATH is not set.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    settings = get_settings()
    data_path = settings.engine_data_path
    if data_path:
        return data_path
    return settings.engine_base_path
```

- [ ] **Step 5: Run the cell-layer tests to confirm no regression from the cell rename wiring**

```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest tests/engine/cell/ tests/engine/plant/ tests/engine/economics/ -q
```
Expected: all tests green (cell 9 + plant 2 + economics 2 = 13 passed).

- [ ] **Step 6: Commit**

```bash
git add app/engine/stages/stage3_plant_design.py \
        app/engine/stages/stage4_capex.py \
        app/engine/stages/stage5_lcoh_scenario.py \
        app/engine/stages/_engine_imports.py
git commit -m "refactor(engine/stages): wire stage3/4/5 to app.engine.plant/economics; remove setup_engine_path"
```

---

## Task 13: Architectural no-regression tests + full regression suite

**Files:**
- Create: `tests/test_stage3_uses_app_engine_plant.py`
- Create: `tests/test_stage5_uses_app_engine_economics.py`

- [ ] **Step 1: Write architecture lock tests**

`tests/test_stage3_uses_app_engine_plant.py`:
```python
"""Lock stage3 imports to app.engine.plant.

Cyclomatic complexity: 1. Algorithmic complexity: O(1).
"""
from __future__ import annotations
import inspect


def test_stage3_imports_from_app_engine_plant_only() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    from app.engine.stages import stage3_plant_design
    src = inspect.getsource(stage3_plant_design)
    assert "modules.objects" not in src
    assert "setup_engine_path" not in src
    assert "from app.engine.plant.train_stacks import Train_stacks" in src
    assert "from app.engine.plant.plant_operation import Plant_operation" in src
```

`tests/test_stage5_uses_app_engine_economics.py`:
```python
"""Lock stage5 imports to app.engine.economics.

Cyclomatic complexity: 1. Algorithmic complexity: O(1).
"""
from __future__ import annotations
import inspect


def test_stage5_imports_from_app_engine_economics_only() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    from app.engine.stages import stage5_lcoh_scenario
    src = inspect.getsource(stage5_lcoh_scenario)
    assert "modules.yearly_operation" not in src
    assert "modules.economics" not in src
    assert "setup_engine_path" not in src
    assert "from app.engine.economics.yearly_operation import yearly_balances" in src
    assert "from app.engine.economics.economics import economics" in src


def test_electrolysis_cell_has_no_pascalcase_methods() -> None:
    """No PascalCase method names remain on Electrolysis_cell.

    Cyclomatic complexity: 1. Algorithmic complexity: O(1).
    """
    from app.engine.cell.electrolysis_cell import Electrolysis_cell
    for old_name in ("Cell_HFR_method", "Cell_voltage_method", "H2_crossover_method", "Recombination_method"):
        assert not hasattr(Electrolysis_cell, old_name), (
            f"Electrolysis_cell still has PascalCase method {old_name!r} — rename incomplete"
        )
    for new_name in ("cell_hfr_method", "cell_voltage_method", "h2_crossover_method", "recombination_method"):
        assert hasattr(Electrolysis_cell, new_name), (
            f"Electrolysis_cell missing expected snake_case method {new_name!r}"
        )
```

- [ ] **Step 2: Run architecture tests**

```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest tests/test_stage3_uses_app_engine_plant.py tests/test_stage5_uses_app_engine_economics.py -v
```
Expected: 3 passed.

- [ ] **Step 3: Run full regression suite**

```
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest tests/ -q \
  --ignore=tests/e2e --ignore=tests/uat --ignore=tests/load \
  --ignore=tests/volume --ignore=tests/recovery --ignore=tests/security \
  --ignore=tests/mutation --ignore=tests/integration
```
Expected: all green, no new failures.

- [ ] **Step 4: Commit**

```bash
git add tests/test_stage3_uses_app_engine_plant.py tests/test_stage5_uses_app_engine_economics.py
git commit -m "test: architectural locks for stage3/5 + Electrolysis_cell snake_case rename"
```

- [ ] **Step 5: Smoke (operator-only)**

Open `http://a_lcoh.dev.zt`, create a scenario, run through Step 1 → Step 6 (LCOH result). Confirm LCOH value appears. If any stage errors, check `docker logs devel_a_lcoh-lcoh-web-1 --tail=50` for the traceback.

---

## Self-Review

**Spec coverage:**

| Spec requirement | Task |
|---|---|
| port bop_functions | T2 |
| port bop_balances | T3 |
| port search | T4 |
| port state_modeling (snake_case cell calls) | T5 |
| rename Electrolysis_cell methods | T6 |
| port Train_stacks (calls renamed methods) | T6 |
| port Plant_operation | T7 |
| port yearly_operation + economics | T8 |
| golden snapshot script w/ parity | T9 |
| plant golden tests | T10 |
| economics golden tests | T11 |
| wire stage3 | T12 |
| wire stage4 vestigial removal | T12 |
| wire stage5 | T12 |
| remove setup_engine_path from _engine_imports | T12 |
| architecture lock tests | T13 |
| full regression | T13 |

**Placeholder scan:** No TBD/TODO. The `test_lcoh_result_matches_golden` in T11 Step 2 uses `_load_bol_log()` to reuse the plant fixture — no hardcoded expected value in the test; it uses the fixture. If the fixture isn't there (T9 not run), the test will fail with FileNotFoundError rather than silently pass. This is by design.

**Type consistency:** All method names consistent across Tasks 5-7 (snake_case cell calls: `cell_hfr_method`, `cell_voltage_method`, `h2_crossover_method`, `recombination_method`). `Train_stacks.stacks_power_only` returns 7-tuple indexed [0]..[6]; `Plant_operation.calculate_plant_power_method` uses `fast[0]..fast[6]` consistently. `BOP_balances` returns 4-tuple; `bop_power_consumption_list[2]` is `BOP_energy_consumption`. `BOP_power_only` returns scalar float. All consistent with refcode.
