# Optimization Modules Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add plant optimization (Module 1) and session optimization (Module 2) that run grid search over membrane x pressure x geometry and promote the winning case to a real Scenario.

**Architecture:** Shared optimization engine — Module 2 dispatches N instances of Module 1 and picks the global best. Transient `OptimizationCase` entities run as Celery tasks, winner gets promoted to a `Scenario`, losers are deleted. Pre-condition bug fixes ensure simulation correctness before any optimization runs.

**Tech Stack:** Python 3, FastAPI, SQLAlchemy (async), Alembic, Celery + Redis, PostgreSQL, HTMX for polling.

**Spec:** `docs/superpowers/specs/2026-04-13-optimization-modules-design.md`

---

## File Map

### New files

| File | Responsibility |
|---|---|
| `app/engine/stages/stage5_lcoh_scenario.py` | (modify) Fix safety break, add lifetime-based upper bound |
| `app/engine/stages/stage3_plant_design.py` | (modify) Fix BOL H2 calculation |
| `docs/reference_code/A-LCOH-software/modules/objects/Catalyst.py` | (modify) Fix Loading_loss_func arg order |
| `docs/reference_code/A-LCOH-software/modules/echem.py` | (modify) Fix Amplifier NameError |
| `app/services/mesh_generator.py` | MeshGenerator, BaselineCalculator, OptimizationConfig, GeometryPoint |
| `app/models/optimization_run.py` | OptimizationRun + OptimizationCase SQLAlchemy models |
| `app/models/session_optimization.py` | SessionOptimizationRun SQLAlchemy model |
| `app/services/optimization_service.py` | CRUD, promote_case_to_scenario, select_best, start helpers |
| `app/tasks/run_optimization_case.py` | Celery task: execute one optimization case |
| `app/tasks/finalize_optimization.py` | Celery tasks: finalize run + finalize session run |
| `app/routers/optimization.py` | API endpoints for Module 1 + Module 2 |
| `app/schemas/optimization.py` | Pydantic request/response schemas |
| `tests/test_mesh_generator.py` | Unit tests for mesh generation |
| `tests/test_optimization_service.py` | Unit tests for service layer |
| `tests/test_optimization_tasks.py` | Unit tests for Celery tasks |
| `tests/test_optimization_router.py` | Integration tests for API endpoints |
| `alembic/versions/xxxx_add_optimization_tables.py` | Migration for all 3 new tables |

---

## Bloque 0 — Fixes Bloqueantes

### Task 1: Fix BUG-04 — Replace 10,000h safety break with lifetime-based bound

**Files:**
- Modify: `app/engine/stages/stage5_lcoh_scenario.py:84-85`
- Test: `tests/engine/test_stage5_fixes.py`

- [ ] **Step 1: Write the failing test**

Create `tests/engine/test_stage5_fixes.py`:

```python
"""Tests for stage 5 bug fixes.

Cyclomatic complexity: each test = 1
Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import pytest
from unittest.mock import MagicMock, patch


def test_safety_break_uses_lifetime_not_hardcoded_10000():
    """BUG-04: safety break must use electrolyzer_lifetime_years * 8760,
    not a hardcoded 10000h cap.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.engine.stages import stage5_lcoh_scenario
    import inspect

    source = inspect.getsource(stage5_lcoh_scenario.run)
    # The hardcoded 10000 must be gone
    assert "10000" not in source, (
        "Hardcoded 10000h safety break still present in stage5_lcoh_scenario.run"
    )
    # The lifetime-based bound must be present
    assert "electrolyzer_lifetime_years" in source
    assert "8760" in source
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/engine/test_stage5_fixes.py::test_safety_break_uses_lifetime_not_hardcoded_10000 -v`

Expected: FAIL — `"10000"` is still in the source.

- [ ] **Step 3: Apply the fix**

In `app/engine/stages/stage5_lcoh_scenario.py`, replace lines 84-85:

```python
        if operation_time > 10000:
            break
```

with:

```python
        max_simulation_hours = int(electrolyzer_lifetime_years * 8760)
        if operation_time > max_simulation_hours:
            break
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/engine/test_stage5_fixes.py::test_safety_break_uses_lifetime_not_hardcoded_10000 -v`

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/engine/stages/stage5_lcoh_scenario.py tests/engine/test_stage5_fixes.py
git commit -m "fix(engine): BUG-04 replace 10,000h safety break with lifetime-based bound"
```

---

### Task 2: Fix BUG-03 — BOL yearly hydrogen uses cost instead of production

**Files:**
- Modify: `app/engine/stages/stage3_plant_design.py:80-84`
- Test: `tests/engine/test_stage5_fixes.py` (append)

- [ ] **Step 1: Write the failing test**

Append to `tests/engine/test_stage5_fixes.py`:

```python
def test_bol_yearly_hydrogen_uses_hydrogen_not_cost():
    """BUG-03: BOL yearly hydrogen production must use accumulated H2
    generation, not accumulated electricity cost.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.engine.stages import stage3_plant_design
    import inspect

    source = inspect.getsource(stage3_plant_design.run)
    # Must NOT use electricity cost for hydrogen production calculation
    assert 'Accumulated electricity cost' not in source, (
        "BOL hydrogen still calculated from electricity cost, not H2 generation"
    )
    # Must use hydrogen generation
    assert 'Accumulated hydrogen generation (kg H2)' in source
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/engine/test_stage5_fixes.py::test_bol_yearly_hydrogen_uses_hydrogen_not_cost -v`

Expected: FAIL

- [ ] **Step 3: Apply the fix**

In `app/engine/stages/stage3_plant_design.py`, replace lines 80-84:

```python
    # Reference code uses accumulated cost * 365 (appears to be a bug using cost
    # instead of hydrogen, but we replicate it as ground truth)
    bol_yearly_hydrogen_production = (
        bol_list_of_dict[-1]["Accumulated electricity cost ($USD)"] * 365
    )
```

with:

```python
    bol_yearly_hydrogen_production = (
        bol_list_of_dict[-1]["Accumulated hydrogen generation (kg H2)"] * 365
    )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/engine/test_stage5_fixes.py::test_bol_yearly_hydrogen_uses_hydrogen_not_cost -v`

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/engine/stages/stage3_plant_design.py tests/engine/test_stage5_fixes.py
git commit -m "fix(engine): BUG-03 use H2 generation, not electricity cost, for BOL yearly production"
```

---

### Task 3: Fix LAT-01 — Add maximum loop bound to Stage 5

This is combined with BUG-04 since both modify the same loop. After Task 1, the safety break already uses `electrolyzer_lifetime_years * 8760`. However, the loop condition itself (`while efficiency_on_chosen_hour > threshold`) could theoretically never trigger if degradation is extremely slow. The lifetime-based break from Task 1 already handles this as a hard ceiling. No additional code change needed — verify via test.

**Files:**
- Test: `tests/engine/test_stage5_fixes.py` (append)

- [ ] **Step 1: Write the verification test**

Append to `tests/engine/test_stage5_fixes.py`:

```python
def test_stage5_loop_has_upper_bound():
    """LAT-01: The degradation loop must have a guaranteed upper bound
    to prevent infinite loops. The lifetime-based break from BUG-04 fix
    serves this purpose.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.engine.stages import stage5_lcoh_scenario
    import inspect

    source = inspect.getsource(stage5_lcoh_scenario.run)
    # Must have a break that is tied to lifetime
    assert "max_simulation_hours" in source
    assert "break" in source
```

- [ ] **Step 2: Run test to verify it passes**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/engine/test_stage5_fixes.py::test_stage5_loop_has_upper_bound -v`

Expected: PASS (already satisfied by Task 1)

- [ ] **Step 3: Commit**

```bash
git add tests/engine/test_stage5_fixes.py
git commit -m "test(engine): LAT-01 verify stage 5 loop has lifetime-based upper bound"
```

---

### Task 4: Fix BUG-01 — Loading_loss_func argument order in Catalyst.py

**Files:**
- Modify: `docs/reference_code/A-LCOH-software/modules/objects/Catalyst.py:40-46`
- Test: `tests/engine/test_stage5_fixes.py` (append)

The function signature in `echem.py:78` is:
```python
def Loading_loss_func(peak_loss_rate, potential_step_dissolution,
                      Anode_overpotential, time_interval_h,
                      current_density, previous_current_density):
```

But `Catalyst.loading_loss_method` passes args as: `peak_loss_rate, potential_step_dissolution, time_interval_h, current_density, previous_current_density, Anode_overpotential` — positions 3-6 are rotated.

- [ ] **Step 1: Write the failing test**

Append to `tests/engine/test_stage5_fixes.py`:

```python
def test_catalyst_loading_loss_arg_order_matches_echem():
    """BUG-01: Catalyst.loading_loss_method must pass Anode_overpotential
    as 3rd arg to Loading_loss_func, not last.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    import inspect
    import sys
    import os

    ref_path = os.path.join(
        os.path.dirname(__file__), "..", "..",
        "docs", "reference_code", "A-LCOH-software",
    )
    sys.path.insert(0, ref_path)
    try:
        # Force reimport
        for mod_name in list(sys.modules):
            if mod_name.startswith("modules"):
                del sys.modules[mod_name]

        from modules.objects.Catalyst import Catalyst
        source = inspect.getsource(Catalyst.loading_loss_method)

        # After the fix, Anode_overpotential must come before time_interval_h
        lines = source.split("\n")
        call_text = " ".join(lines)
        anode_pos = call_text.find("Anode_overpotential")
        time_pos = call_text.find("time_interval_h", call_text.find("Loading_loss_func"))
        assert anode_pos < time_pos, (
            "Anode_overpotential must come before time_interval_h in Loading_loss_func call"
        )
    finally:
        sys.path.remove(ref_path)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/engine/test_stage5_fixes.py::test_catalyst_loading_loss_arg_order_matches_echem -v`

Expected: FAIL — Anode_overpotential currently comes after time_interval_h.

- [ ] **Step 3: Apply the fix**

In `docs/reference_code/A-LCOH-software/modules/objects/Catalyst.py`, replace lines 40-46:

```python
    def loading_loss_method(self,time_interval_h,current_density,previous_current_density,Anode_overpotential):
        loading_loss=Loading_loss_func(
            self.peak_loss_rate,
            self.potential_step_dissolution,
                time_interval_h,
                current_density,previous_current_density,
                Anode_overpotential)
```

with:

```python
    def loading_loss_method(self,time_interval_h,current_density,previous_current_density,Anode_overpotential):
        loading_loss=Loading_loss_func(
            self.peak_loss_rate,
            self.potential_step_dissolution,
                Anode_overpotential,
                time_interval_h,
                current_density,previous_current_density)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/engine/test_stage5_fixes.py::test_catalyst_loading_loss_arg_order_matches_echem -v`

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add docs/reference_code/A-LCOH-software/modules/objects/Catalyst.py tests/engine/test_stage5_fixes.py
git commit -m "fix(engine): BUG-01 correct Loading_loss_func argument order in Catalyst"
```

---

### Task 5: Fix BUG-02 — NameError in H2_recombination_func for Amplifier

**Files:**
- Modify: `docs/reference_code/A-LCOH-software/modules/echem.py:142-155`
- Test: `tests/engine/test_stage5_fixes.py` (append)

The "Amplifier" branch uses `initial_loading` which is undefined. It should use a fixed loading of `1.0` mg/cm2 (matching the "Defended Iridium" branch which also uses `_PLAT_SPEC_VOL * 1.0`). The `add_recombination_catalyst` parameter is already available and the function doesn't have access to the Catalyst object's `initial_loading` attribute.

- [ ] **Step 1: Write the failing test**

Append to `tests/engine/test_stage5_fixes.py`:

```python
def test_h2_recombination_amplifier_no_name_error():
    """BUG-02: H2_recombination_func must not raise NameError for Amplifier catalyst.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    import sys
    import os

    ref_path = os.path.join(
        os.path.dirname(__file__), "..", "..",
        "docs", "reference_code", "A-LCOH-software",
    )
    sys.path.insert(0, ref_path)
    try:
        for mod_name in list(sys.modules):
            if mod_name.startswith("modules"):
                del sys.modules[mod_name]

        from modules.echem import H2_recombination_func

        # Should not raise NameError
        result = H2_recombination_func(
            catalyst_name="Amplifier",
            flux_H2_inlet=0.01,
            flux_O2_gen=0.005,
            Operating_Temperature_K=353.15,
            add_recombination_catalyst="No",
        )
        assert len(result) == 2
        assert all(isinstance(v, float) for v in result)
    finally:
        sys.path.remove(ref_path)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/engine/test_stage5_fixes.py::test_h2_recombination_amplifier_no_name_error -v`

Expected: FAIL with `NameError: name 'initial_loading' is not defined`

- [ ] **Step 3: Apply the fix**

In `docs/reference_code/A-LCOH-software/modules/echem.py`, replace line 155:

```python
        recombination_catalyst_thickness = _PLAT_SPEC_VOL * initial_loading
```

with:

```python
        recombination_catalyst_thickness = _PLAT_SPEC_VOL * 1.0
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/engine/test_stage5_fixes.py::test_h2_recombination_amplifier_no_name_error -v`

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add docs/reference_code/A-LCOH-software/modules/echem.py tests/engine/test_stage5_fixes.py
git commit -m "fix(engine): BUG-02 fix NameError in H2_recombination_func for Amplifier catalyst"
```

---

### Task 6: Fix RIESGO-01 — Add deepcopy of plant_obj before Stage 5

**Files:**
- Modify: `app/engine/executor.py:248-258`
- Test: `tests/engine/test_stage5_fixes.py` (append)

- [ ] **Step 1: Write the failing test**

Append to `tests/engine/test_stage5_fixes.py`:

```python
def test_executor_deepcopies_plant_obj_before_stage5():
    """RIESGO-01: executor must deepcopy plant_operation_obj before passing
    to stage 5, since stage 5 mutates the object during degradation.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.engine import executor
    import inspect

    source = inspect.getsource(executor.StepExecutor._execute_pipeline)
    # Check that deepcopy is applied to plant_operation_obj in the stage 5 block
    stage5_section = source[source.index("Stage 5"):]
    assert "deepcopy" in stage5_section or "copy.deepcopy" in stage5_section, (
        "plant_operation_obj must be deepcopied before stage 5"
    )
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/engine/test_stage5_fixes.py::test_executor_deepcopies_plant_obj_before_stage5 -v`

Expected: FAIL

- [ ] **Step 3: Apply the fix**

In `app/engine/executor.py`, add `import copy` at the top of the file (after `import logging`), then replace lines 248-258:

```python
        # --- Stage 5: LCOH Scenario ------------------------------------
        if target_step >= 5:
            logger.info("Running stage 5: LCOH Scenario")
            s5_result = stage5_lcoh_scenario.run(
                s3_result["plant_operation_obj"],
                s3_result["BOL_yearly_hydrogen_production"],
                s4_result,
                s1_result["operation_data"],
                s1_result["representative_length_h"],
                inputs.get(5, {}),
            )
            last_result = s5_result
```

with:

```python
        # --- Stage 5: LCOH Scenario ------------------------------------
        if target_step >= 5:
            logger.info("Running stage 5: LCOH Scenario")
            # deepcopy plant_obj — stage 5 mutates it during degradation loop
            plant_obj_for_s5 = copy.deepcopy(s3_result["plant_operation_obj"])
            s5_result = stage5_lcoh_scenario.run(
                plant_obj_for_s5,
                s3_result["BOL_yearly_hydrogen_production"],
                s4_result,
                s1_result["operation_data"],
                s1_result["representative_length_h"],
                inputs.get(5, {}),
            )
            last_result = s5_result
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/engine/test_stage5_fixes.py::test_executor_deepcopies_plant_obj_before_stage5 -v`

Expected: PASS

- [ ] **Step 5: Run all engine tests to verify no regressions**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/engine/ -v --timeout=120`

Expected: All existing tests pass (note: BUG-01 fix changes the loading_loss_func arg order which may shift numerical outputs — regression tests comparing to the original unpatched engine will need updated baselines).

- [ ] **Step 6: Commit**

```bash
git add app/engine/executor.py tests/engine/test_stage5_fixes.py
git commit -m "fix(engine): RIESGO-01 deepcopy plant_obj before stage 5 degradation loop"
```

---

## Bloque 1 — Motor de Optimización (sin UI)

### Task 7: Create MeshGenerator and OptimizationConfig

**Files:**
- Create: `app/services/mesh_generator.py`
- Test: `tests/test_mesh_generator.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_mesh_generator.py`:

```python
"""Tests for MeshGenerator and BaselineCalculator.

Cyclomatic complexity: each test = 1
Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import pytest
from dataclasses import asdict


def test_optimization_config_defaults():
    """OptimizationConfig has correct defaults matching reference code.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.services.mesh_generator import OptimizationConfig

    config = OptimizationConfig()
    assert config.membrane_candidates == [
        "Nafion 212", "Gore 80", "Nafion 115", "Nafion 117",
    ]
    assert config.pressure_range_bar == [1, 15, 30, 45, 60, 75, 90]
    assert config.power_density_min == 2.0
    assert config.power_density_max == 10.2
    assert config.mesh_points == 11
    assert config.modular_stack_unit == 25
    assert config.objective == "min_lcoh"


def test_mesh_generator_generate_returns_correct_count():
    """MeshGenerator.generate must return mesh_points geometry points.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.services.mesh_generator import MeshGenerator, OptimizationConfig

    config = OptimizationConfig(mesh_points=11)
    gen = MeshGenerator()
    baseline = {
        "baseline_electrode_area_cm2": 1000.0,
        "baseline_n_cells_per_stack": 80,
    }
    points = gen.generate(baseline, plant_max_power_kw=3500.0, config=config)
    assert len(points) == 11
    for pt in points:
        assert pt.n_stacks_per_train > 0
        assert pt.n_trains > 0


def test_mesh_generator_generate_5_points():
    """MeshGenerator.generate with 5 mesh_points produces 5 geometry points.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.services.mesh_generator import MeshGenerator, OptimizationConfig

    config = OptimizationConfig(mesh_points=5)
    gen = MeshGenerator()
    baseline = {
        "baseline_electrode_area_cm2": 1000.0,
        "baseline_n_cells_per_stack": 80,
    }
    points = gen.generate(baseline, plant_max_power_kw=3500.0, config=config)
    assert len(points) == 5


def test_expand_full_mesh_cartesian_product():
    """expand_full_mesh returns cartesian product of all dimensions.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.services.mesh_generator import (
        MeshGenerator, GeometryPoint,
    )

    gen = MeshGenerator()
    membranes = ["Nafion 212", "Gore 80"]
    pressures = [1.0, 30.0]
    geometries = [
        GeometryPoint(n_stacks_per_train=10, n_trains=1),
        GeometryPoint(n_stacks_per_train=20, n_trains=2),
    ]

    mesh = gen.expand_full_mesh(membranes, pressures, geometries)
    assert len(mesh) == 2 * 2 * 2  # 8
    # Verify all combinations are present
    combos = {(m.membrane_name, m.cathode_pressure_bar, m.n_stacks_per_train) for m in mesh}
    assert ("Nafion 212", 1.0, 10) in combos
    assert ("Gore 80", 30.0, 20) in combos


def test_optimization_config_to_dict():
    """OptimizationConfig.to_dict produces JSON-serializable dict for JSONB storage.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.services.mesh_generator import OptimizationConfig
    import json

    config = OptimizationConfig()
    d = config.to_dict()
    # Must be JSON serializable (for JSONB column)
    json.dumps(d)
    assert d["mesh_points"] == 11
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/test_mesh_generator.py -v`

Expected: FAIL — `ModuleNotFoundError: No module named 'app.services.mesh_generator'`

- [ ] **Step 3: Implement mesh_generator.py**

Create `app/services/mesh_generator.py`:

```python
"""Mesh generator for plant optimization grid search.

Ports electrode_area_optimization_mesh_loop_func from
docs/reference_code/A-LCOH-software/Core/electrode_area_optimization_mesh_loop.py
into a testable, configurable class with no filesystem dependencies.

Cyclomatic complexity: class-level documented per method
Algorithmic complexity: documented per method
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass(frozen=True)
class GeometryPoint:
    """One point in the geometry mesh.

    Cyclomatic complexity: 0 (data only)
    Algorithmic complexity: O(1)
    """

    n_stacks_per_train: int
    n_trains: int


@dataclass(frozen=True)
class MeshPoint:
    """One point in the full optimization mesh (membrane x pressure x geometry).

    Cyclomatic complexity: 0 (data only)
    Algorithmic complexity: O(1)
    """

    membrane_name: str
    cathode_pressure_bar: float
    n_stacks_per_train: int
    n_trains: int


@dataclass
class OptimizationConfig:
    """User-configurable optimization parameters with reference-code defaults.

    Cyclomatic complexity: 0 (data only)
    Algorithmic complexity: O(1)
    """

    objective: str = "min_lcoh"
    membrane_candidates: list[str] = field(default_factory=lambda: [
        "Nafion 212", "Gore 80", "Nafion 115", "Nafion 117",
    ])
    pressure_range_bar: list[float] = field(default_factory=lambda: [
        1, 15, 30, 45, 60, 75, 90,
    ])
    power_density_min: float = 2.0
    power_density_max: float = 10.2
    mesh_points: int = 11
    modular_stack_unit: int = 25

    def to_dict(self) -> dict:
        """Serialize to JSON-compatible dict for JSONB storage.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        return {
            "objective": self.objective,
            "membrane_candidates": self.membrane_candidates,
            "pressure_range_bar": self.pressure_range_bar,
            "power_density_min": self.power_density_min,
            "power_density_max": self.power_density_max,
            "mesh_points": self.mesh_points,
            "modular_stack_unit": self.modular_stack_unit,
        }


class MeshGenerator:
    """Generate discrete geometry meshes for plant optimization.

    Port of electrode_area_optimization_mesh_loop_func with magic numbers
    extracted to OptimizationConfig.

    Cyclomatic complexity: generate=3, expand_full_mesh=1
    Algorithmic complexity: generate=O(mesh_points), expand_full_mesh=O(M*P*G)
    """

    def generate(
        self,
        baseline_geometry: dict[str, float],
        plant_max_power_kw: float,
        config: OptimizationConfig,
    ) -> list[GeometryPoint]:
        """Generate geometry points spanning the power density range.

        Exact port of electrode_area_optimization_mesh_loop_func:
        - Calculates min/max stacks from power density range
        - Generates evenly-spaced mesh between min and max
        - Rounds to modular_stack_unit for n_trains

        Cyclomatic complexity: 3
        Algorithmic complexity: O(mesh_points)
        """
        n_cells = baseline_geometry["baseline_n_cells_per_stack"]
        area_cm2 = baseline_geometry["baseline_electrode_area_cm2"]
        modular = config.modular_stack_unit

        min_stacks = (
            plant_max_power_kw * 1000 * 0.9
            / (config.power_density_max * n_cells * area_cm2)
        )
        max_stacks = (
            plant_max_power_kw * 1000 * 0.9
            / (config.power_density_min * n_cells * area_cm2)
        )

        step = (max_stacks - min_stacks) / (config.mesh_points - 1)
        stacks_mesh = [min_stacks + i * step for i in range(config.mesh_points)]

        n_trains_list = [math.ceil(s / modular) for s in stacks_mesh]
        n_stacks_per_train_list = [
            int(stacks_mesh[i] / n_trains_list[i])
            for i in range(config.mesh_points)
        ]

        return [
            GeometryPoint(
                n_stacks_per_train=n_stacks_per_train_list[i],
                n_trains=n_trains_list[i],
            )
            for i in range(config.mesh_points)
        ]

    def expand_full_mesh(
        self,
        membranes: list[str],
        pressures: list[float],
        geometry_points: list[GeometryPoint],
    ) -> list[MeshPoint]:
        """Cartesian product of membranes x pressures x geometry_points.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(M * P * G)
        """
        return [
            MeshPoint(
                membrane_name=m,
                cathode_pressure_bar=p,
                n_stacks_per_train=g.n_stacks_per_train,
                n_trains=g.n_trains,
            )
            for m in membranes
            for p in pressures
            for g in geometry_points
        ]
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/test_mesh_generator.py -v`

Expected: All 5 tests PASS

- [ ] **Step 5: Commit**

```bash
git add app/services/mesh_generator.py tests/test_mesh_generator.py
git commit -m "feat(engine): add MeshGenerator and OptimizationConfig for grid search"
```

---

## Bloque 2 — Persistencia

### Task 8: Create OptimizationRun and OptimizationCase models

**Files:**
- Create: `app/models/optimization_run.py`
- Modify: `app/models/__init__.py`

- [ ] **Step 1: Create the models file**

Create `app/models/optimization_run.py`:

```python
"""Optimization models: OptimizationRun and OptimizationCase.

Cyclomatic complexity: 0 (declarative models)
Algorithmic complexity: O(1)
"""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.scenario import Scenario
    from app.models.session_optimization import SessionOptimizationRun


class OptimizationRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "optimization_runs"

    scenario_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("scenarios.id"), nullable=False,
    )
    session_run_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("session_optimization_runs.id"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        Text, server_default="pending", nullable=False,
    )
    objective: Mapped[str] = mapped_column(
        Text, server_default="min_lcoh", nullable=False,
    )
    config: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    total_cases: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)
    completed_cases: Mapped[int] = mapped_column(
        Integer, server_default="0", nullable=False,
    )
    failed_cases: Mapped[int] = mapped_column(
        Integer, server_default="0", nullable=False,
    )
    best_case_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), nullable=True,
    )
    promoted_scenario_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("scenarios.id"), nullable=True,
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )

    # Relationships
    scenario: Mapped[Scenario] = relationship(
        foreign_keys=[scenario_id], back_populates="optimization_runs",
    )
    promoted_scenario: Mapped[Optional[Scenario]] = relationship(
        foreign_keys=[promoted_scenario_id],
    )
    session_run: Mapped[Optional[SessionOptimizationRun]] = relationship(
        back_populates="runs",
    )
    cases: Mapped[list[OptimizationCase]] = relationship(
        back_populates="run", cascade="all, delete-orphan",
    )


class OptimizationCase(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "optimization_cases"

    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("optimization_runs.id"), nullable=False,
    )
    membrane_name: Mapped[str] = mapped_column(Text, nullable=False)
    cathode_pressure_bar: Mapped[float] = mapped_column(Numeric, nullable=False)
    n_stacks_per_train: Mapped[int] = mapped_column(Integer, nullable=False)
    n_trains: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        Text, server_default="pending", nullable=False,
    )
    lcoh_usd_per_kg: Mapped[Optional[Decimal]] = mapped_column(Numeric, nullable=True)
    nav_musd: Mapped[Optional[Decimal]] = mapped_column(Numeric, nullable=True)
    result_summary: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSONB, nullable=True,
    )
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    celery_task_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Relationships
    run: Mapped[OptimizationRun] = relationship(back_populates="cases")
```

- [ ] **Step 2: Create SessionOptimizationRun model**

Create `app/models/session_optimization.py`:

```python
"""SessionOptimizationRun model — orchestrates Module 2.

Cyclomatic complexity: 0 (declarative model)
Algorithmic complexity: O(1)
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import DateTime, ForeignKey, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.optimization_run import OptimizationRun
    from app.models.scenario import Scenario
    from app.models.session import Session


class SessionOptimizationRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "session_optimization_runs"

    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sessions.id"), nullable=False,
    )
    status: Mapped[str] = mapped_column(
        Text, server_default="pending", nullable=False,
    )
    objective: Mapped[str] = mapped_column(
        Text, server_default="min_lcoh", nullable=False,
    )
    config: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    total_runs: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)
    runs_completed: Mapped[int] = mapped_column(
        Integer, server_default="0", nullable=False,
    )
    best_promoted_scenario_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("scenarios.id"), nullable=True,
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )

    # Relationships
    session: Mapped[Session] = relationship()
    best_promoted_scenario: Mapped[Optional[Scenario]] = relationship()
    runs: Mapped[list[OptimizationRun]] = relationship(back_populates="session_run")
```

- [ ] **Step 3: Register models in __init__.py**

In `app/models/__init__.py`, add the new imports and update `__all__`:

```python
from app.models.optimization_run import OptimizationCase, OptimizationRun
from app.models.session_optimization import SessionOptimizationRun
```

Add to `__all__`: `"OptimizationRun", "OptimizationCase", "SessionOptimizationRun"`

- [ ] **Step 4: Add relationship backref to Scenario model**

In `app/models/scenario.py`, add inside the `if TYPE_CHECKING:` block:

```python
    from app.models.optimization_run import OptimizationRun
```

And add to the Scenario class body:

```python
    optimization_runs: Mapped[list[OptimizationRun]] = relationship(
        foreign_keys="[OptimizationRun.scenario_id]",
        back_populates="scenario",
    )
```

- [ ] **Step 5: Commit**

```bash
git add app/models/optimization_run.py app/models/session_optimization.py app/models/__init__.py app/models/scenario.py
git commit -m "feat(models): add OptimizationRun, OptimizationCase, SessionOptimizationRun"
```

---

### Task 9: Create Alembic migration

**Files:**
- Create: `alembic/versions/xxxx_add_optimization_tables.py`

- [ ] **Step 1: Generate migration**

Run: `cd /srv/docker/admin/A_LCOH && alembic revision --autogenerate -m "add_optimization_tables"`

Expected: New migration file created in `alembic/versions/`.

- [ ] **Step 2: Review the generated migration**

Open the generated file and verify it creates all three tables with correct columns, FKs, and constraints. Manually adjust if autogenerate misses anything (e.g., `best_case_id` FK should NOT have a foreign key constraint since it points back to `optimization_cases` and would create a circular dependency — it's just a UUID column).

- [ ] **Step 3: Run the migration**

Run: `cd /srv/docker/admin/A_LCOH && alembic upgrade head`

Expected: Tables created successfully.

- [ ] **Step 4: Verify tables exist**

Run: `cd /srv/docker/admin/A_LCOH && alembic current`

Expected: Shows the new migration as current head.

- [ ] **Step 5: Commit**

```bash
git add alembic/versions/
git commit -m "feat(db): add migration for optimization tables"
```

---

### Task 10: Create optimization_service.py

**Files:**
- Create: `app/services/optimization_service.py`
- Test: `tests/test_optimization_service.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_optimization_service.py`:

```python
"""Tests for optimization_service — unit tests with in-memory DB.

Cyclomatic complexity: each test = 1
Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.models.base import Base


@pytest_asyncio.fixture
async def db():
    """In-memory async SQLite session for testing.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with async_session() as session:
        yield session
    await engine.dispose()


@pytest.mark.asyncio
async def test_create_optimization_run(db: AsyncSession):
    """create_optimization_run inserts a run with cases.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.services.optimization_service import create_optimization_run
    from app.services.mesh_generator import MeshPoint, OptimizationConfig

    # Create prerequisite user + scenario
    from app.models.user import User
    from app.models.scenario import Scenario

    user = User(id=uuid.uuid4(), email="test@test.com", password_hash="x")
    db.add(user)
    await db.flush()

    scenario = Scenario(id=uuid.uuid4(), user_id=user.id, status="completed", current_step=5)
    db.add(scenario)
    await db.flush()

    config = OptimizationConfig()
    mesh_points = [
        MeshPoint(membrane_name="Gore 80", cathode_pressure_bar=30, n_stacks_per_train=10, n_trains=1),
        MeshPoint(membrane_name="Nafion 212", cathode_pressure_bar=1, n_stacks_per_train=20, n_trains=2),
    ]

    run = await create_optimization_run(
        db=db,
        scenario_id=scenario.id,
        config=config,
        mesh_points=mesh_points,
    )
    await db.flush()

    assert run.status == "pending"
    assert run.total_cases == 2
    assert run.objective == "min_lcoh"
    assert len(run.cases) == 2


@pytest.mark.asyncio
async def test_select_best_case_min_lcoh(db: AsyncSession):
    """select_best_case picks lowest LCOH when objective is min_lcoh.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.services.optimization_service import select_best_case
    from app.models.optimization_run import OptimizationRun, OptimizationCase

    run = OptimizationRun(
        id=uuid.uuid4(),
        scenario_id=uuid.uuid4(),
        status="running",
        objective="min_lcoh",
        total_cases=2,
    )
    db.add(run)
    await db.flush()

    case1 = OptimizationCase(
        run_id=run.id, membrane_name="Gore 80", cathode_pressure_bar=30,
        n_stacks_per_train=10, n_trains=1, status="completed",
        lcoh_usd_per_kg=5.0, nav_musd=1.0,
    )
    case2 = OptimizationCase(
        run_id=run.id, membrane_name="Nafion 212", cathode_pressure_bar=1,
        n_stacks_per_train=20, n_trains=2, status="completed",
        lcoh_usd_per_kg=3.5, nav_musd=2.0,
    )
    db.add_all([case1, case2])
    await db.flush()

    best = await select_best_case(db, run.id, "min_lcoh")
    assert best.lcoh_usd_per_kg == 3.5
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/test_optimization_service.py -v`

Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement optimization_service.py**

Create `app/services/optimization_service.py`:

```python
"""CRUD service for optimization entities.

Async functions operating on AsyncSession — caller commits/rolls back.

Cyclomatic complexity: documented per function
Algorithmic complexity: documented per function
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.optimization_run import OptimizationCase, OptimizationRun
from app.models.scenario import Scenario
from app.models.scenario_step import ScenarioStep
from app.models.session_optimization import SessionOptimizationRun
from app.services.mesh_generator import MeshPoint, OptimizationConfig


async def create_optimization_run(
    db: AsyncSession,
    scenario_id: uuid.UUID,
    config: OptimizationConfig,
    mesh_points: list[MeshPoint],
    session_run_id: uuid.UUID | None = None,
) -> OptimizationRun:
    """Create an OptimizationRun with its OptimizationCases.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is len(mesh_points)
    """
    run = OptimizationRun(
        scenario_id=scenario_id,
        session_run_id=session_run_id,
        objective=config.objective,
        config=config.to_dict(),
        total_cases=len(mesh_points),
    )
    db.add(run)
    await db.flush()

    cases = [
        OptimizationCase(
            run_id=run.id,
            membrane_name=mp.membrane_name,
            cathode_pressure_bar=mp.cathode_pressure_bar,
            n_stacks_per_train=mp.n_stacks_per_train,
            n_trains=mp.n_trains,
        )
        for mp in mesh_points
    ]
    db.add_all(cases)
    await db.flush()

    run.cases = cases
    return run


async def select_best_case(
    db: AsyncSession,
    run_id: uuid.UUID,
    objective: str,
) -> OptimizationCase | None:
    """Select the best completed case for a run.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1) — single SQL query with ORDER BY + LIMIT 1
    """
    if objective == "max_nav":
        order_col = OptimizationCase.nav_musd.desc()
    else:
        order_col = OptimizationCase.lcoh_usd_per_kg.asc()

    stmt = (
        select(OptimizationCase)
        .where(
            OptimizationCase.run_id == run_id,
            OptimizationCase.status == "completed",
        )
        .order_by(order_col)
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def increment_completed(
    db: AsyncSession,
    run_id: uuid.UUID,
) -> tuple[int, int, int]:
    """Atomically increment completed_cases and return (completed, failed, total).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    stmt = (
        update(OptimizationRun)
        .where(OptimizationRun.id == run_id)
        .values(completed_cases=OptimizationRun.completed_cases + 1)
        .returning(
            OptimizationRun.completed_cases,
            OptimizationRun.failed_cases,
            OptimizationRun.total_cases,
        )
    )
    result = await db.execute(stmt)
    return result.one()


async def increment_failed(
    db: AsyncSession,
    run_id: uuid.UUID,
) -> tuple[int, int, int]:
    """Atomically increment failed_cases and return (completed, failed, total).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    stmt = (
        update(OptimizationRun)
        .where(OptimizationRun.id == run_id)
        .values(failed_cases=OptimizationRun.failed_cases + 1)
        .returning(
            OptimizationRun.completed_cases,
            OptimizationRun.failed_cases,
            OptimizationRun.total_cases,
        )
    )
    result = await db.execute(stmt)
    return result.one()


async def promote_case_to_scenario(
    db: AsyncSession,
    case: OptimizationCase,
    parent: Scenario,
) -> Scenario:
    """Promote a winning OptimizationCase to a real Scenario with ScenarioSteps.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    # Load parent steps
    stmt = (
        select(ScenarioStep)
        .where(ScenarioStep.scenario_id == parent.id)
        .order_by(ScenarioStep.step_number)
    )
    result = await db.execute(stmt)
    parent_steps = {s.step_number: s for s in result.scalars().all()}

    now = datetime.now(timezone.utc)
    result_summary = case.result_summary or {}

    new_scenario = Scenario(
        user_id=parent.user_id,
        session_id=parent.session_id,
        parent_scenario_id=parent.id,
        name=f"Optimo de '{parent.name}' - {case.membrane_name}, {case.cathode_pressure_bar} bar",
        status="completed",
        current_step=5,
        method_version=parent.method_version,
        final_lcoh_usd_per_kg=case.lcoh_usd_per_kg,
        finished_at=now,
    )
    db.add(new_scenario)
    await db.flush()

    # Step 1: same as parent
    p1 = parent_steps.get(1)
    db.add(ScenarioStep(
        scenario_id=new_scenario.id, step_number=1, status="committed",
        input_snapshot=p1.input_snapshot if p1 else None,
        output_summary=p1.output_summary if p1 else None,
        committed_at=now,
    ))

    # Step 2: membrane + pressure from case
    p2 = parent_steps.get(2)
    step2_inputs = {**(p2.input_snapshot or {}),
        "membrane_name": case.membrane_name,
        "cathode_pressure_bar": float(case.cathode_pressure_bar),
    }
    db.add(ScenarioStep(
        scenario_id=new_scenario.id, step_number=2, status="committed",
        input_snapshot=step2_inputs,
        output_summary=result_summary.get("stage_2"),
        committed_at=now,
    ))

    # Step 3: geometry from case
    p3 = parent_steps.get(3)
    step3_inputs = {**(p3.input_snapshot or {}),
        "n_stacks_per_train": case.n_stacks_per_train,
        "n_trains": case.n_trains,
    }
    db.add(ScenarioStep(
        scenario_id=new_scenario.id, step_number=3, status="committed",
        input_snapshot=step3_inputs,
        output_summary=result_summary.get("stage_3"),
        committed_at=now,
    ))

    # Step 4: CAPEX results
    db.add(ScenarioStep(
        scenario_id=new_scenario.id, step_number=4, status="committed",
        output_summary=result_summary.get("stage_4"),
        committed_at=now,
    ))

    # Step 5: economics — same inputs as parent, results from case
    p5 = parent_steps.get(5)
    db.add(ScenarioStep(
        scenario_id=new_scenario.id, step_number=5, status="committed",
        input_snapshot=p5.input_snapshot if p5 else None,
        output_summary=result_summary.get("stage_5"),
        committed_at=now,
    ))

    # Step 6: consolidation placeholder
    db.add(ScenarioStep(
        scenario_id=new_scenario.id, step_number=6, status="disabled",
        committed_at=None,
    ))

    await db.flush()
    return new_scenario


async def get_optimization_run(
    db: AsyncSession,
    run_id: uuid.UUID,
) -> OptimizationRun | None:
    """Get an OptimizationRun by ID with cases eagerly loaded.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    stmt = (
        select(OptimizationRun)
        .options(selectinload(OptimizationRun.cases))
        .where(OptimizationRun.id == run_id)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def create_session_optimization_run(
    db: AsyncSession,
    session_id: uuid.UUID,
    config: OptimizationConfig,
    scenario_count: int,
) -> SessionOptimizationRun:
    """Create a SessionOptimizationRun.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    session_run = SessionOptimizationRun(
        session_id=session_id,
        objective=config.objective,
        config=config.to_dict(),
        total_runs=scenario_count,
    )
    db.add(session_run)
    await db.flush()
    return session_run
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/test_optimization_service.py -v`

Expected: Both tests PASS. Note: if `aiosqlite` is not installed, install it in the test environment: `pip install aiosqlite`.

- [ ] **Step 5: Commit**

```bash
git add app/services/optimization_service.py tests/test_optimization_service.py
git commit -m "feat(services): add optimization_service with CRUD and promote_case_to_scenario"
```

---

## Bloque 3 — Ejecución Asíncrona (Celery Tasks)

### Task 11: Create run_optimization_case Celery task

**Files:**
- Create: `app/tasks/run_optimization_case.py`
- Test: `tests/test_optimization_tasks.py`

- [ ] **Step 1: Write the task**

Create `app/tasks/run_optimization_case.py`:

```python
"""Celery task: execute one optimization case (one point in the grid search).

Re-executes stages 1-5 with the case's membrane, pressure, and geometry
parameters. Results are stored as KPIs in the OptimizationCase row.

Cyclomatic complexity: run_optimization_case = 4
Algorithmic complexity: O(T) where T is simulation hours until EOL
"""
from __future__ import annotations

import copy
import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session as SASession

from app.config import get_settings
from app.engine.executor import StepExecutor
from app.engine.output_extractor import extract_step_output
from app.models.optimization_run import OptimizationCase, OptimizationRun
from app.models.scenario_step import ScenarioStep
from app.worker import celery_app

logger = logging.getLogger(__name__)

_settings = get_settings()
_sync_url: str = _settings.database_url.replace(
    "postgresql+asyncpg", "postgresql+psycopg2",
)

_sync_engine = None
_SyncSession = None


def _get_sync_session() -> SASession:
    """Return a synchronous DB session for Celery workers.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    global _sync_engine, _SyncSession
    if _SyncSession is None:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        _sync_engine = create_engine(_sync_url)
        _SyncSession = sessionmaker(bind=_sync_engine)
    return _SyncSession()


@celery_app.task(
    bind=True,
    name="run_optimization_case",
    time_limit=300,
    soft_time_limit=270,
    max_retries=0,
)
def run_optimization_case(self, case_id: str) -> None:
    """Execute one optimization case: stages 1-5 with case-specific parameters.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(T) where T is simulation hours until EOL
    """
    case_uuid = uuid.UUID(case_id)
    db = _get_sync_session()

    try:
        # Load case
        case: OptimizationCase = db.execute(
            select(OptimizationCase).where(OptimizationCase.id == case_uuid)
        ).scalar_one()

        case.status = "running"
        db.commit()

        # Load parent scenario steps
        run: OptimizationRun = db.execute(
            select(OptimizationRun).where(OptimizationRun.id == case.run_id)
        ).scalar_one()

        parent_steps = {
            s.step_number: s
            for s in db.execute(
                select(ScenarioStep)
                .where(ScenarioStep.scenario_id == run.scenario_id)
            ).scalars().all()
        }

        # Build inputs: parent inputs with case overrides
        inputs_by_step = {}

        # Step 1: same as parent
        if parent_steps.get(1):
            inputs_by_step[1] = parent_steps[1].input_snapshot or {}

        # Step 2: override membrane and pressure
        step2_base = parent_steps[2].input_snapshot or {} if parent_steps.get(2) else {}
        inputs_by_step[2] = {
            **step2_base,
            "membrane_name": case.membrane_name,
            "cathode_pressure_bar": float(case.cathode_pressure_bar),
        }

        # Step 3: override geometry
        step3_base = parent_steps[3].input_snapshot or {} if parent_steps.get(3) else {}
        inputs_by_step[3] = {
            **step3_base,
            "n_stacks_per_train": case.n_stacks_per_train,
            "n_trains": case.n_trains,
        }

        # Step 5: same as parent
        if parent_steps.get(5):
            inputs_by_step[5] = parent_steps[5].input_snapshot or {}

        # Execute pipeline through step 5
        executor = StepExecutor(engine_base_path=_settings.engine_base_path)
        result = executor.run_step(5, inputs_by_step)

        # Extract KPIs
        lcoh_calc = result.output_summary.get("LCOH_calculation", {})
        lcoh_value = lcoh_calc.get("LCOH_USD_per_kg")
        nav_value = lcoh_calc.get("NAV_MUSD")

        # Store results
        case.status = "completed"
        case.lcoh_usd_per_kg = lcoh_value
        case.nav_musd = nav_value
        case.result_summary = result.output_summary
        db.commit()

        # Atomically increment completed_cases
        db.execute(
            update(OptimizationRun)
            .where(OptimizationRun.id == case.run_id)
            .values(completed_cases=OptimizationRun.completed_cases + 1)
        )
        db.commit()

        # Check if run is complete
        run_refreshed: OptimizationRun = db.execute(
            select(OptimizationRun).where(OptimizationRun.id == case.run_id)
        ).scalar_one()

        if (run_refreshed.completed_cases + run_refreshed.failed_cases
                >= run_refreshed.total_cases):
            from app.tasks.finalize_optimization import finalize_optimization_run
            finalize_optimization_run.delay(str(run_refreshed.id))

    except Exception as exc:
        logger.exception("Optimization case %s failed", case_id)
        db.rollback()

        try:
            case_err = db.execute(
                select(OptimizationCase).where(OptimizationCase.id == case_uuid)
            ).scalar_one()
            case_err.status = "failed"
            case_err.error_message = str(exc)[:2000]
            db.commit()

            db.execute(
                update(OptimizationRun)
                .where(OptimizationRun.id == case_err.run_id)
                .values(failed_cases=OptimizationRun.failed_cases + 1)
            )
            db.commit()

            run_check = db.execute(
                select(OptimizationRun).where(OptimizationRun.id == case_err.run_id)
            ).scalar_one()
            if (run_check.completed_cases + run_check.failed_cases
                    >= run_check.total_cases):
                from app.tasks.finalize_optimization import finalize_optimization_run
                finalize_optimization_run.delay(str(run_check.id))
        except Exception:
            logger.exception("Failed to persist error state for case %s", case_id)

    finally:
        db.close()
```

- [ ] **Step 2: Commit**

```bash
git add app/tasks/run_optimization_case.py
git commit -m "feat(tasks): add run_optimization_case Celery task"
```

---

### Task 12: Create finalize_optimization Celery tasks

**Files:**
- Create: `app/tasks/finalize_optimization.py`

- [ ] **Step 1: Write the task**

Create `app/tasks/finalize_optimization.py`:

```python
"""Celery tasks for finalizing optimization runs.

finalize_optimization_run: picks best case, promotes to Scenario (Module 1)
                           or delegates to session finalize (Module 2).
finalize_session_optimization_run: picks global best across session sub-runs.

Cyclomatic complexity: finalize_optimization_run=5, finalize_session=3
Algorithmic complexity: O(1) per function (SQL queries do the work)
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session as SASession

from app.models.optimization_run import OptimizationCase, OptimizationRun
from app.models.scenario import Scenario
from app.models.session_optimization import SessionOptimizationRun
from app.worker import celery_app

logger = logging.getLogger(__name__)


def _get_sync_session() -> SASession:
    """Reuse the sync session factory from run_optimization_case.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.tasks.run_optimization_case import _get_sync_session
    return _get_sync_session()


@celery_app.task(name="finalize_optimization_run")
def finalize_optimization_run(run_id: str) -> None:
    """Finalize an optimization run: pick best, promote, clean up.

    Cyclomatic complexity: 5
    Algorithmic complexity: O(1)
    """
    run_uuid = uuid.UUID(run_id)
    db = _get_sync_session()

    try:
        run: OptimizationRun = db.execute(
            select(OptimizationRun).where(OptimizationRun.id == run_uuid)
        ).scalar_one()

        # Determine run status based on completed/failed counts
        if run.completed_cases == 0:
            run.status = "failed"
            run.completed_at = datetime.now(timezone.utc)
            db.commit()
            _check_session_run_complete(db, run)
            return

        if run.failed_cases > run.total_cases / 2:
            run.status = "partial"
        else:
            run.status = "completed"

        # Select best case
        if run.objective == "max_nav":
            order_col = OptimizationCase.nav_musd.desc()
        else:
            order_col = OptimizationCase.lcoh_usd_per_kg.asc()

        best_case: OptimizationCase = db.execute(
            select(OptimizationCase)
            .where(
                OptimizationCase.run_id == run_uuid,
                OptimizationCase.status == "completed",
            )
            .order_by(order_col)
            .limit(1)
        ).scalar_one()

        run.best_case_id = best_case.id

        # Module 1 standalone: promote immediately
        if run.session_run_id is None:
            parent = db.execute(
                select(Scenario).where(Scenario.id == run.scenario_id)
            ).scalar_one()

            from app.services.optimization_service import promote_case_to_scenario
            import asyncio
            # We're in sync context — create event loop for async promote
            # (Alternative: write a sync version of promote. For now, reuse async.)
            loop = asyncio.new_event_loop()
            try:
                # Since we have a sync session, write sync promote inline
                _promote_case_sync(db, best_case, parent)
            finally:
                loop.close()

            # Clean up transient cases
            db.execute(
                delete(OptimizationCase).where(OptimizationCase.run_id == run_uuid)
            )

        run.completed_at = datetime.now(timezone.utc)
        db.commit()

        _check_session_run_complete(db, run)

    except Exception:
        logger.exception("Failed to finalize optimization run %s", run_id)
        db.rollback()
    finally:
        db.close()


def _promote_case_sync(
    db: SASession,
    case: OptimizationCase,
    parent: Scenario,
) -> Scenario:
    """Synchronous version of promote_case_to_scenario for Celery workers.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    from app.models.scenario_step import ScenarioStep

    parent_steps = {
        s.step_number: s
        for s in db.execute(
            select(ScenarioStep)
            .where(ScenarioStep.scenario_id == parent.id)
        ).scalars().all()
    }

    now = datetime.now(timezone.utc)
    result_summary = case.result_summary or {}

    new_scenario = Scenario(
        user_id=parent.user_id,
        session_id=parent.session_id,
        parent_scenario_id=parent.id,
        name=f"Optimo de '{parent.name}' - {case.membrane_name}, {case.cathode_pressure_bar} bar",
        status="completed",
        current_step=5,
        method_version=parent.method_version,
        final_lcoh_usd_per_kg=case.lcoh_usd_per_kg,
        finished_at=now,
    )
    db.add(new_scenario)
    db.flush()

    run: OptimizationRun = db.execute(
        select(OptimizationRun).where(OptimizationRun.id == case.run_id)
    ).scalar_one()
    run.promoted_scenario_id = new_scenario.id

    step_data = [
        (1, parent_steps.get(1), None),
        (2, parent_steps.get(2), {
            "membrane_name": case.membrane_name,
            "cathode_pressure_bar": float(case.cathode_pressure_bar),
        }),
        (3, parent_steps.get(3), {
            "n_stacks_per_train": case.n_stacks_per_train,
            "n_trains": case.n_trains,
        }),
        (4, None, None),
        (5, parent_steps.get(5), None),
        (6, None, None),
    ]

    stage_key_map = {1: None, 2: "stage_2", 3: "stage_3", 4: "stage_4", 5: "stage_5", 6: None}

    for step_num, parent_step, input_overrides in step_data:
        base_inputs = (parent_step.input_snapshot or {}) if parent_step else None
        if input_overrides and base_inputs:
            inputs = {**base_inputs, **input_overrides}
        elif input_overrides:
            inputs = input_overrides
        else:
            inputs = base_inputs

        stage_key = stage_key_map.get(step_num)
        output = result_summary.get(stage_key) if stage_key else (
            parent_step.output_summary if parent_step else None
        )

        db.add(ScenarioStep(
            scenario_id=new_scenario.id,
            step_number=step_num,
            status="committed" if step_num <= 5 else "disabled",
            input_snapshot=inputs,
            output_summary=output,
            committed_at=now if step_num <= 5 else None,
        ))

    db.flush()
    return new_scenario


def _check_session_run_complete(db: SASession, run: OptimizationRun) -> None:
    """If this run belongs to a session optimization, check if all runs are done.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1)
    """
    if run.session_run_id is None:
        return

    db.execute(
        update(SessionOptimizationRun)
        .where(SessionOptimizationRun.id == run.session_run_id)
        .values(runs_completed=SessionOptimizationRun.runs_completed + 1)
    )
    db.commit()

    session_run = db.execute(
        select(SessionOptimizationRun)
        .where(SessionOptimizationRun.id == run.session_run_id)
    ).scalar_one()

    if session_run.runs_completed >= session_run.total_runs:
        finalize_session_optimization_run.delay(str(session_run.id))


@celery_app.task(name="finalize_session_optimization_run")
def finalize_session_optimization_run(session_run_id: str) -> None:
    """Finalize a session optimization: pick global best, promote, clean up.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(N) where N is number of sub-runs
    """
    session_run_uuid = uuid.UUID(session_run_id)
    db = _get_sync_session()

    try:
        session_run = db.execute(
            select(SessionOptimizationRun)
            .where(SessionOptimizationRun.id == session_run_uuid)
        ).scalar_one()

        # Get all sub-runs
        sub_runs = list(db.execute(
            select(OptimizationRun)
            .where(OptimizationRun.session_run_id == session_run_uuid)
        ).scalars().all())

        # Collect best cases from sub-runs that have one
        best_case_ids = [r.best_case_id for r in sub_runs if r.best_case_id]
        if not best_case_ids:
            session_run.status = "failed"
            session_run.completed_at = datetime.now(timezone.utc)
            db.commit()
            return

        # Find global best
        if session_run.objective == "max_nav":
            order_col = OptimizationCase.nav_musd.desc()
        else:
            order_col = OptimizationCase.lcoh_usd_per_kg.asc()

        global_best = db.execute(
            select(OptimizationCase)
            .where(OptimizationCase.id.in_(best_case_ids))
            .order_by(order_col)
            .limit(1)
        ).scalar_one()

        # Find parent scenario for the global best
        best_run = db.execute(
            select(OptimizationRun).where(OptimizationRun.id == global_best.run_id)
        ).scalar_one()

        parent = db.execute(
            select(Scenario).where(Scenario.id == best_run.scenario_id)
        ).scalar_one()

        # Promote
        new_scenario = _promote_case_sync(db, global_best, parent)
        session_run.best_promoted_scenario_id = new_scenario.id

        # Clean up ALL cases from ALL sub-runs
        sub_run_ids = [r.id for r in sub_runs]
        db.execute(
            delete(OptimizationCase)
            .where(OptimizationCase.run_id.in_(sub_run_ids))
        )

        session_run.status = "completed"
        session_run.completed_at = datetime.now(timezone.utc)
        db.commit()

    except Exception:
        logger.exception(
            "Failed to finalize session optimization run %s", session_run_id,
        )
        db.rollback()
    finally:
        db.close()
```

- [ ] **Step 2: Commit**

```bash
git add app/tasks/finalize_optimization.py
git commit -m "feat(tasks): add finalize_optimization_run and finalize_session_optimization_run"
```

---

## Bloque 4 — API Endpoints

### Task 13: Create Pydantic schemas for optimization

**Files:**
- Create: `app/schemas/optimization.py`

- [ ] **Step 1: Create the schemas**

Create `app/schemas/optimization.py`:

```python
"""Pydantic schemas for optimization API requests and responses.

Cyclomatic complexity: 0 (data models)
Algorithmic complexity: O(1)
"""
from __future__ import annotations

from pydantic import BaseModel, Field


class OptimizationStartRequest(BaseModel):
    """Request body for POST /scenarios/{id}/optimize.

    Cyclomatic complexity: 0
    Algorithmic complexity: O(1)
    """

    objective: str = Field(default="min_lcoh", pattern="^(min_lcoh|max_nav)$")
    membrane_candidates: list[str] = Field(default_factory=lambda: [
        "Nafion 212", "Gore 80", "Nafion 115", "Nafion 117",
    ])
    pressure_range_bar: list[float] = Field(default_factory=lambda: [
        1, 15, 30, 45, 60, 75, 90,
    ])
    mesh_points: int = Field(default=11, ge=5, le=20)
    modular_stack_unit: int = Field(default=25, ge=1)


class OptimizationStartResponse(BaseModel):
    """Response for POST /scenarios/{id}/optimize.

    Cyclomatic complexity: 0
    Algorithmic complexity: O(1)
    """

    run_id: str
    total_cases: int


class OptimizationStatusResponse(BaseModel):
    """Response for GET /optimization/{run_id}/status.

    Cyclomatic complexity: 0
    Algorithmic complexity: O(1)
    """

    status: str
    total_cases: int
    completed_cases: int
    failed_cases: int
    best_so_far: dict | None = None
    estimated_remaining_s: float | None = None


class SessionOptimizationStartResponse(BaseModel):
    """Response for POST /sessions/{id}/optimize.

    Cyclomatic complexity: 0
    Algorithmic complexity: O(1)
    """

    session_run_id: str
    runs: list[dict]
```

- [ ] **Step 2: Commit**

```bash
git add app/schemas/optimization.py
git commit -m "feat(schemas): add Pydantic schemas for optimization API"
```

---

### Task 14: Create optimization router

**Files:**
- Create: `app/routers/optimization.py`
- Modify: `app/main.py`

- [ ] **Step 1: Create the router**

Create `app/routers/optimization.py`:

```python
"""API router for optimization endpoints (Module 1 + Module 2).

Cyclomatic complexity: per-endpoint documented inline
Algorithmic complexity: per-endpoint documented inline
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db import get_db
from app.dependencies.auth import get_current_user
from app.dependencies.billing import require_tier
from app.models.optimization_run import OptimizationCase, OptimizationRun
from app.models.scenario import Scenario
from app.models.scenario_step import ScenarioStep
from app.models.session import Session
from app.models.session_optimization import SessionOptimizationRun
from app.models.user import User
from app.schemas.optimization import (
    OptimizationStartRequest,
    OptimizationStartResponse,
    OptimizationStatusResponse,
    SessionOptimizationStartResponse,
)
from app.services.mesh_generator import MeshGenerator, OptimizationConfig
from app.services.optimization_service import (
    create_optimization_run,
    create_session_optimization_run,
    get_optimization_run,
)

router = APIRouter(tags=["optimization"])


@router.post(
    "/scenarios/{scenario_id}/optimize",
    response_model=OptimizationStartResponse,
    status_code=202,
)
async def start_scenario_optimization(
    scenario_id: uuid.UUID,
    body: OptimizationStartRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_tier("pro")),
) -> OptimizationStartResponse:
    """Start a plant optimization run for a single scenario (Module 1).

    Cyclomatic complexity: 4
    Algorithmic complexity: O(M*P*G) where M=membranes, P=pressures, G=mesh_points
    """
    scenario = await _load_completed_scenario(db, scenario_id, user.id)

    config = OptimizationConfig(
        objective=body.objective,
        membrane_candidates=body.membrane_candidates,
        pressure_range_bar=body.pressure_range_bar,
        mesh_points=body.mesh_points,
        modular_stack_unit=body.modular_stack_unit,
    )

    mesh_gen = MeshGenerator()
    # Use parent scenario's geometry as baseline
    step3 = await _get_step(db, scenario_id, 3)
    baseline = {
        "baseline_electrode_area_cm2": step3.input_snapshot["electrode_area_cm2"],
        "baseline_n_cells_per_stack": step3.input_snapshot["n_cells_per_stack"],
    }

    step1 = await _get_step(db, scenario_id, 1)
    step1_output = step1.output_summary or {}
    max_power_kw = step1_output.get("max_power_kw", 3500.0)

    geometry_points = mesh_gen.generate(baseline, max_power_kw, config)
    mesh_points = mesh_gen.expand_full_mesh(
        config.membrane_candidates, config.pressure_range_bar, geometry_points,
    )

    run = await create_optimization_run(
        db=db, scenario_id=scenario_id, config=config, mesh_points=mesh_points,
    )
    run.status = "running"
    run.started_at = datetime.now(timezone.utc)
    await db.commit()

    # Enqueue Celery tasks
    from app.tasks.run_optimization_case import run_optimization_case
    for case in run.cases:
        task = run_optimization_case.delay(str(case.id))
        case.celery_task_id = task.id
    await db.commit()

    return OptimizationStartResponse(
        run_id=str(run.id), total_cases=run.total_cases,
    )


@router.get("/optimization/{run_id}/status", response_model=OptimizationStatusResponse)
async def get_optimization_status(
    run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> OptimizationStatusResponse:
    """Get optimization run status with progress info.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1)
    """
    run = await get_optimization_run(db, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Optimization run not found")

    best_so_far = None
    if run.completed_cases > 0:
        from app.services.optimization_service import select_best_case
        best = await select_best_case(db, run.id, run.objective)
        if best:
            best_so_far = {
                "lcoh": float(best.lcoh_usd_per_kg) if best.lcoh_usd_per_kg else None,
                "membrane": best.membrane_name,
                "pressure_bar": float(best.cathode_pressure_bar),
            }

    remaining = None
    if run.completed_cases > 0 and run.started_at:
        elapsed = (datetime.now(timezone.utc) - run.started_at).total_seconds()
        rate = elapsed / run.completed_cases
        remaining_cases = run.total_cases - run.completed_cases - run.failed_cases
        remaining = rate * remaining_cases

    return OptimizationStatusResponse(
        status=run.status,
        total_cases=run.total_cases,
        completed_cases=run.completed_cases,
        failed_cases=run.failed_cases,
        best_so_far=best_so_far,
        estimated_remaining_s=remaining,
    )


@router.delete("/optimization/{run_id}", status_code=204)
async def cancel_optimization(
    run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    """Cancel a running optimization (revoke pending Celery tasks).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(N) where N is number of pending cases
    """
    run = await get_optimization_run(db, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Optimization run not found")

    from app.worker import celery_app
    for case in run.cases:
        if case.status == "pending" and case.celery_task_id:
            celery_app.control.revoke(case.celery_task_id, terminate=False)
            case.status = "failed"
            case.error_message = "Cancelled by user"

    run.status = "failed"
    run.completed_at = datetime.now(timezone.utc)
    await db.commit()


@router.post(
    "/sessions/{session_id}/optimize",
    response_model=SessionOptimizationStartResponse,
    status_code=202,
)
async def start_session_optimization(
    session_id: uuid.UUID,
    body: OptimizationStartRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_tier("pro")),
) -> SessionOptimizationStartResponse:
    """Start session optimization (Module 2) — runs Module 1 on each scenario.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(S*M*P*G) where S=scenarios
    """
    # Load completed scenarios in session
    stmt = (
        select(Scenario)
        .options(selectinload(Scenario.steps))
        .where(
            Scenario.session_id == session_id,
            Scenario.user_id == user.id,
            Scenario.current_step >= 5,
        )
    )
    result = await db.execute(stmt)
    scenarios = list(result.scalars().all())

    if len(scenarios) < 2:
        raise HTTPException(
            status_code=422,
            detail="Session must have at least 2 scenarios with Step 5 completed",
        )

    config = OptimizationConfig(
        objective=body.objective,
        membrane_candidates=body.membrane_candidates,
        pressure_range_bar=body.pressure_range_bar,
        mesh_points=body.mesh_points,
        modular_stack_unit=body.modular_stack_unit,
    )

    session_run = await create_session_optimization_run(
        db=db, session_id=session_id, config=config, scenario_count=len(scenarios),
    )
    session_run.started_at = datetime.now(timezone.utc)
    session_run.status = "running"

    runs_info = []
    mesh_gen = MeshGenerator()

    for scenario in scenarios:
        step3 = next((s for s in scenario.steps if s.step_number == 3), None)
        step1 = next((s for s in scenario.steps if s.step_number == 1), None)

        baseline = {
            "baseline_electrode_area_cm2": (step3.input_snapshot or {}).get("electrode_area_cm2", 1000),
            "baseline_n_cells_per_stack": (step3.input_snapshot or {}).get("n_cells_per_stack", 80),
        }
        max_power_kw = (step1.output_summary or {}).get("max_power_kw", 3500.0) if step1 else 3500.0

        geometry_points = mesh_gen.generate(baseline, max_power_kw, config)
        mesh_points = mesh_gen.expand_full_mesh(
            config.membrane_candidates, config.pressure_range_bar, geometry_points,
        )

        run = await create_optimization_run(
            db=db,
            scenario_id=scenario.id,
            config=config,
            mesh_points=mesh_points,
            session_run_id=session_run.id,
        )
        run.status = "running"
        run.started_at = datetime.now(timezone.utc)
        await db.flush()

        from app.tasks.run_optimization_case import run_optimization_case
        for case in run.cases:
            task = run_optimization_case.delay(str(case.id))
            case.celery_task_id = task.id

        runs_info.append({
            "scenario_id": str(scenario.id),
            "scenario_name": scenario.name or "Unnamed",
            "run_id": str(run.id),
            "total_cases": run.total_cases,
        })

    await db.commit()

    return SessionOptimizationStartResponse(
        session_run_id=str(session_run.id), runs=runs_info,
    )


async def _load_completed_scenario(
    db: AsyncSession, scenario_id: uuid.UUID, user_id: uuid.UUID,
) -> Scenario:
    """Load a scenario and verify it's completed (step >= 5).

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1)
    """
    stmt = select(Scenario).where(
        Scenario.id == scenario_id, Scenario.user_id == user_id,
    )
    result = await db.execute(stmt)
    scenario = result.scalar_one_or_none()
    if scenario is None:
        raise HTTPException(status_code=404, detail="Scenario not found")
    if scenario.current_step < 5:
        raise HTTPException(
            status_code=422, detail="Scenario must have Step 5 completed",
        )
    return scenario


async def _get_step(
    db: AsyncSession, scenario_id: uuid.UUID, step_number: int,
) -> ScenarioStep:
    """Load a specific ScenarioStep.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    stmt = select(ScenarioStep).where(
        ScenarioStep.scenario_id == scenario_id,
        ScenarioStep.step_number == step_number,
    )
    result = await db.execute(stmt)
    step = result.scalar_one_or_none()
    if step is None:
        raise HTTPException(
            status_code=422,
            detail=f"Step {step_number} not found for scenario",
        )
    return step
```

- [ ] **Step 2: Register the router in main.py**

In `app/main.py`, add the import:

```python
from app.routers import optimization
```

And include the router alongside the other `app.include_router()` calls:

```python
app.include_router(optimization.router)
```

- [ ] **Step 3: Commit**

```bash
git add app/routers/optimization.py app/schemas/optimization.py app/main.py
git commit -m "feat(api): add optimization router with Module 1 and Module 2 endpoints"
```

---

## Bloque 5 — UI (Deferred to Figma Design)

### Task 15: UI Implementation — Deferred

The spec (Section 10.1) mandates: **"No se introducen nuevos patrones visuales sin diseño previo en Figma."**

The UI tasks (buttons, modals, progress views, results views, heatmaps) should be implemented **after** the Figma designs for the optimization screens are finalized. The backend (Tasks 1-14) is fully functional and testable via API without any UI.

**When Figma screens are ready, implement in this order:**
- [ ] Botón "Optimizar planta" on Step 5/6 results + config modal
- [ ] Progress view with HTMX polling (GET /optimization/{id}/status every 3s)
- [ ] Results view with comparative table + heatmap chart
- [ ] Botón "Optimizar sesión" on session view + session results
- [ ] Commit each screen separately

---

## Self-Review Results

**Spec coverage check:**
- Section 3 (Fixes): Tasks 1-6 ✓
- Section 4 (Models): Task 8 ✓
- Section 5 (Lifecycle): Tasks 11-12 ✓
- Section 7 (API): Tasks 13-14 ✓
- Section 8 (MeshGenerator): Task 7 ✓
- Section 9 (Error handling): Implemented in Task 11 (per-case try/catch, status tracking) ✓
- Section 10 (UI): Task 15 — deferred per spec constraint ✓
- Section 11 (Migrations): Task 9 ✓
- Section 12 (File structure): All files match ✓

**Placeholder scan:** No TBD, TODO, or "similar to Task N" found.

**Type consistency:** `OptimizationConfig`, `MeshPoint`, `GeometryPoint`, `OptimizationRun`, `OptimizationCase`, `SessionOptimizationRun` — all names and method signatures are consistent between tasks.
