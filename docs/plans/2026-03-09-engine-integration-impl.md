# Engine Integration Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Connect the scientific LCOH engine to the FastAPI+HTMX frontend, replacing all mocks with real calculations, and generate LaTeX PDF reports on step 6.

**Architecture:** The executor re-runs stages 1 through N every time step N is requested. Engine logic is reimplemented in `app/engine/stages/` following `base_refcode_doNotModify` as ground truth. Step 6 consolidates KPIs and generates a LaTeX PDF report with matplotlib charts. Finished scenarios are locked — only PDF download is available.

**Tech Stack:** FastAPI, SQLAlchemy async, Jinja2 (HTML + LaTeX), HTMX, matplotlib, pdflatex, pandas/numpy/scipy

**Critical prerequisite:** The `Model Database Input/` directory (gitignored) must exist at `LCOH_ENGINE_BASE_PATH` with subdirectories: `Membrane Library/Membranes data.csv`, `Catalyst Library/Catalysts_Properties.csv`, `CAPEX library/{Catalyst cost library/, Stack cost library/, BOP library/}`. Without these CSVs, stages 2 and 4 will fail. Verify before starting Task 3.

---

## Task 1: Dependencies and Dockerfile

**Files:**
- Modify: `/srv/docker/admin/A_LCOH/requirements.txt`
- Modify: `/srv/docker/admin/A_LCOH/Dockerfile`

**Step 1: Add matplotlib to requirements.txt**

Add after the `scipy` line:

```
matplotlib==3.9.*
```

**Step 2: Update Dockerfile to include texlive-latex-extra for longtable support**

The current Dockerfile already has texlive-latex-base and texlive-latex-recommended. Add `texlive-latex-extra` for additional packages (longtable, booktabs):

```dockerfile
FROM python:3.12-slim

# LaTeX packages for PDF report generation
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       texlive-latex-base \
       texlive-latex-recommended \
       texlive-latex-extra \
       texlive-fonts-recommended \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

**Step 3: Verify build**

Run: `cd /srv/docker/admin/A_LCOH && docker build -t lcoh-test .`
Expected: Successful build

**Step 4: Commit**

```bash
git add requirements.txt Dockerfile
git commit -m "build: add matplotlib and texlive-latex-extra for PDF reports"
```

---

## Task 2: Input Builder — Type Casting

**Files:**
- Modify: `/srv/docker/admin/A_LCOH/app/engine/input_builder.py`
- Test: `/srv/docker/admin/A_LCOH/tests/test_input_builder.py`

The web form sends ALL values as strings. The engine expects floats/ints. We need per-step type casting.

**Step 1: Write failing tests**

Add to `tests/test_input_builder.py`:

```python
def test_cast_step1_generated_profile():
    """String form values are cast to proper numeric types."""
    raw = {
        "used_power_profile": "Generated",
        "power_profile_type": "PV",
        "plant_design_capacity_kw": "1000",
        "generated_capacity_factor": "0.25",
        "electricity_price_usd_kwh": "0.05",
    }
    casted = cast_step_inputs(1, raw)
    assert casted["plant_design_capacity_kw"] == 1000.0
    assert casted["generated_capacity_factor"] == 0.25
    assert casted["electricity_price_usd_kwh"] == 0.05
    assert casted["used_power_profile"] == "Generated"  # str stays str


def test_cast_step2():
    raw = {
        "operating_temperature_C": "80",
        "membrane_name": "Gore 80",
        "catalyst_name": "Iridium",
        "initial_loading_mg_per_cm2": "2",
        "cathode_pressure_bar": "30",
        "add_recombination_catalyst": "Yes",
    }
    casted = cast_step_inputs(2, raw)
    assert casted["operating_temperature_C"] == 80.0
    assert casted["initial_loading_mg_per_cm2"] == 2.0
    assert casted["cathode_pressure_bar"] == 30.0
    assert casted["membrane_name"] == "Gore 80"


def test_cast_step3():
    raw = {
        "electrode_area_cm2": "1000",
        "n_cells_per_stack": "80",
        "n_stacks_per_train": "10",
        "n_trains": "1",
        "plant_pressure_target_bar": "100",
    }
    casted = cast_step_inputs(3, raw)
    assert casted["electrode_area_cm2"] == 1000.0
    assert casted["n_cells_per_stack"] == 80
    assert casted["n_stacks_per_train"] == 10
    assert casted["n_trains"] == 1
    assert casted["plant_pressure_target_bar"] == 100.0


def test_cast_step5():
    raw = {
        "electrolyzer_lifetime_years": "25",
        "stack_replacement_downtime_h": "48",
        "selling_price_hydrogen_USD_per_kg": "15",
        "discount_rate": "0.08",
        "efficiency_degradation_percentage_of_EOL": "0.1",
    }
    casted = cast_step_inputs(5, raw)
    assert casted["electrolyzer_lifetime_years"] == 25
    assert casted["discount_rate"] == 0.08


def test_cast_step4_empty():
    """Step 4 has no user inputs."""
    casted = cast_step_inputs(4, {})
    assert casted == {}
```

**Step 2: Run tests to verify they fail**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/test_input_builder.py -v -k "test_cast"`
Expected: ImportError or NameError for `cast_step_inputs`

**Step 3: Implement cast_step_inputs**

Add to `/srv/docker/admin/A_LCOH/app/engine/input_builder.py`:

```python
# Type schemas per step: field_name -> (type_fn, required)
# Strings are not listed — they pass through unchanged.
_STEP_TYPE_SCHEMAS: dict[int, dict[str, type]] = {
    1: {
        "plant_design_capacity_kw": float,
        "generated_capacity_factor": float,
        "electricity_price_usd_kwh": float,
    },
    2: {
        "operating_temperature_C": float,
        "initial_loading_mg_per_cm2": float,
        "cathode_pressure_bar": float,
    },
    3: {
        "electrode_area_cm2": float,
        "n_cells_per_stack": int,
        "n_stacks_per_train": int,
        "n_trains": int,
        "plant_pressure_target_bar": float,
    },
    4: {},
    5: {
        "electrolyzer_lifetime_years": int,
        "stack_replacement_downtime_h": int,
        "selling_price_hydrogen_USD_per_kg": float,
        "discount_rate": float,
        "efficiency_degradation_percentage_of_EOL": float,
    },
}


def cast_step_inputs(step_number: int, raw: dict[str, Any]) -> dict[str, Any]:
    """Cast string form values to the types expected by the engine.

    Fields not in the schema pass through unchanged (strings, file refs, etc.).

    Cyclomatic complexity: 3
    Algorithmic complexity: O(F) where F is the number of fields in raw
    """
    schema = _STEP_TYPE_SCHEMAS.get(step_number, {})
    casted: dict[str, Any] = {}
    for key, value in raw.items():
        type_fn = schema.get(key)
        if type_fn is not None and isinstance(value, str):
            casted[key] = type_fn(value)
        else:
            casted[key] = value
    return casted
```

**Step 4: Run tests to verify they pass**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/test_input_builder.py -v -k "test_cast"`
Expected: All PASS

**Step 5: Commit**

```bash
git add app/engine/input_builder.py tests/test_input_builder.py
git commit -m "feat: add type casting for form inputs in input_builder"
```

---

## Task 3: Engine Stages — Reimplementation

**Files:**
- Create: `/srv/docker/admin/A_LCOH/app/engine/stages/__init__.py`
- Create: `/srv/docker/admin/A_LCOH/app/engine/stages/stage1_power_profile.py`
- Create: `/srv/docker/admin/A_LCOH/app/engine/stages/stage2_cell_design.py`
- Create: `/srv/docker/admin/A_LCOH/app/engine/stages/stage3_plant_design.py`
- Create: `/srv/docker/admin/A_LCOH/app/engine/stages/stage4_capex.py`
- Create: `/srv/docker/admin/A_LCOH/app/engine/stages/stage5_lcoh_scenario.py`
- Test: `/srv/docker/admin/A_LCOH/tests/test_stages.py`

### IMPORTANT GUIDANCE

Each stage function is a **clean reimplementation** of the corresponding `base_refcode_doNotModify/modules/stage_N_*.py`. The reference code is the ground truth — if our output differs from the reference, **ours is wrong**.

The reimplemented stages must:
- Accept typed dicts (not raw form strings — casting happens in input_builder)
- Return the **exact same data structures** as the reference code
- Import the **same** object classes from `base_refcode_doNotModify/modules/objects/`
- Read the **same** CSV database files from `LCOH_ENGINE_BASE_PATH/Model Database Input/`

Do NOT duplicate the object classes (Membrane, Catalyst, Electrolysis_cell, Train_stacks, Plant_operation). Import them from `base_refcode_doNotModify/modules/objects/`. Same for helper modules (echem, BOP_energy_and_mass_balances, etc.).

### Stage 1: Power Profile

Reference: `base_refcode_doNotModify/modules/stage_1_power_profile.py`

```python
# app/engine/stages/stage1_power_profile.py
"""Reimplementation of stage 1: power profile generation/parsing.

Reference: base_refcode_doNotModify/modules/stage_1_power_profile.py

Cyclomatic complexity: run = 6
Algorithmic complexity: O(N) where N is the number of profile data points
"""
```

Function signature:
```python
def run(inputs: dict[str, Any], csv_bytes: bytes | None = None) -> dict[str, Any]:
```

- If `inputs["used_power_profile"] == "Generated"`: generate PV or Constant profile exactly like reference
- If `inputs["used_power_profile"] == "Customized"`: parse CSV from `csv_bytes` parameter (bytes, not file path) using `pd.read_csv(io.BytesIO(csv_bytes))`
- Return dict with same keys: `representative_length_h`, `profile_time_interval_h`, `max_power_kw`, `operation_data` (list of tuples)

### Stage 2: Cell Design

Reference: `base_refcode_doNotModify/modules/stage_2_cell_design.py`

```python
def run(engine_base_path: str, inputs: dict[str, Any]) -> dict[str, Any]:
```

- Read `Membranes data.csv` and `Catalysts_Properties.csv` from `engine_base_path/Model Database Input/`
- Create Membrane, Catalyst, Electrolysis_cell objects (import from `base_refcode_doNotModify/modules/objects/`)
- Generate polarization and crossover curves exactly like reference
- Return same structure: `{"objects": {...}, "output": {...}}`

### Stage 3: Plant Design

Reference: `base_refcode_doNotModify/modules/stage_3_plant_design.py`

```python
def run(inputs: dict[str, Any], stage_1_results: dict, electrolysis_cell_obj: Any) -> dict[str, Any]:
```

- Create Train_stacks and Plant_operation objects
- Run 24-hour simulation loop
- Return same structure: `{"Model_data": [...], "accumulated_data": [...], "BOL_yearly_hydrogen_production": float, "plant_operation_obj": obj}`

### Stage 4: CAPEX

Reference: `base_refcode_doNotModify/modules/stage_4_capex.py`

```python
def run(engine_base_path: str, plant_obj: Any, max_power_kw: float) -> dict[str, Any]:
```

- Read CAPEX CSVs from `engine_base_path/Model Database Input/CAPEX library/`
- Calculate costs exactly like reference
- Return same `capex_dict_result` structure

### Stage 5: LCOH Scenario

Reference: `base_refcode_doNotModify/modules/stage_5_LCOH_scenario.py`

```python
def run(
    plant_obj: Any,
    bol_yearly_h2: float,
    capex_result: dict,
    operation_data: list,
    operation_length_h: int,
    inputs: dict[str, Any],
) -> dict[str, Any]:
```

- Import `yearly_balances` and `economics` from `base_refcode_doNotModify/modules/`
- Run degradation loop + economics exactly like reference
- Return same structure: `{"Model_data": [...], "LCOH_calculation": {...}}`

### Test: Smoke test with Generated PV profile

```python
# tests/test_stages.py
"""Smoke tests for reimplemented engine stages.

These tests require Model Database Input CSVs to be present at
LCOH_ENGINE_BASE_PATH. Skip if not available.
"""
import os
import pytest

ENGINE_PATH = os.environ.get("LCOH_ENGINE_BASE_PATH", "/app/base_refcode_doNotModify")
DB_INPUT_PATH = os.path.join(ENGINE_PATH, "Model Database Input")
HAS_DB = os.path.isdir(DB_INPUT_PATH)

pytestmark = pytest.mark.skipif(not HAS_DB, reason="Model Database Input not available")


def test_stage1_generated_pv():
    from app.engine.stages.stage1_power_profile import run
    result = run({
        "used_power_profile": "Generated",
        "power_profile_type": "PV",
        "plant_design_capacity_kw": 1000.0,
        "generated_capacity_factor": 0.25,
        "electricity_price_usd_kwh": 0.05,
    })
    assert result["representative_length_h"] == 24
    assert result["max_power_kw"] > 0
    assert len(result["operation_data"]) == 24


def test_stage2_cell_design():
    from app.engine.stages.stage2_cell_design import run
    result = run(ENGINE_PATH, {
        "operating_temperature_C": 80.0,
        "membrane_name": "Gore 80",
        "catalyst_name": "Iridium",
        "initial_loading_mg_per_cm2": 2.0,
        "cathode_pressure_bar": 30.0,
        "add_recombination_catalyst": "Yes",
    })
    assert "objects" in result
    assert "output" in result
    assert "polarization_curve" in result["output"]
    assert "crossover_curve" in result["output"]


def test_stage1_through_5_integration():
    """Full pipeline smoke test."""
    from app.engine.stages import (
        stage1_power_profile,
        stage2_cell_design,
        stage3_plant_design,
        stage4_capex,
        stage5_lcoh_scenario,
    )

    s1 = stage1_power_profile.run({
        "used_power_profile": "Generated",
        "power_profile_type": "PV",
        "plant_design_capacity_kw": 1000.0,
        "generated_capacity_factor": 0.25,
        "electricity_price_usd_kwh": 0.05,
    })

    s2 = stage2_cell_design.run(ENGINE_PATH, {
        "operating_temperature_C": 80.0,
        "membrane_name": "Gore 80",
        "catalyst_name": "Iridium",
        "initial_loading_mg_per_cm2": 2.0,
        "cathode_pressure_bar": 30.0,
        "add_recombination_catalyst": "Yes",
    })

    s3 = stage3_plant_design.run(
        {
            "electrode_area_cm2": 1000.0,
            "n_cells_per_stack": 80,
            "n_stacks_per_train": 10,
            "n_trains": 1,
            "plant_pressure_target_bar": 100.0,
        },
        s1,
        s2["objects"]["electrolysis_cell_obj"],
    )

    s4 = stage4_capex.run(ENGINE_PATH, s3["plant_operation_obj"], s1["max_power_kw"])
    assert "Plant_installed_cost" in s4

    s5 = stage5_lcoh_scenario.run(
        s3["plant_operation_obj"],
        s3["BOL_yearly_hydrogen_production"],
        s4,
        s1["operation_data"],
        s1["representative_length_h"],
        {
            "electrolyzer_lifetime_years": 25,
            "stack_replacement_downtime_h": 48,
            "selling_price_hydrogen_USD_per_kg": 15.0,
            "discount_rate": 0.08,
            "efficiency_degradation_percentage_of_EOL": 0.1,
        },
    )
    assert "LCOH_calculation" in s5
    assert s5["LCOH_calculation"]["LCOH ($USD/kg)"] > 0
```

**Step 1: Create `app/engine/stages/__init__.py`** (empty)

**Step 2: Implement each stage module following the reference code exactly**

For each stage, the process is:
1. Read the reference code in `base_refcode_doNotModify/modules/stage_N_*.py`
2. Rewrite with clean signatures, proper typing, and docstrings
3. Import object classes and helper functions from `base_refcode_doNotModify/modules/`
4. Ensure return values match the reference exactly

**Step 3: Run smoke tests**

Run: `cd /srv/docker/admin/A_LCOH && LCOH_ENGINE_BASE_PATH=./base_refcode_doNotModify python -m pytest tests/test_stages.py -v`
Expected: All PASS (only if Model Database Input exists)

**Step 4: Commit**

```bash
git add app/engine/stages/ tests/test_stages.py
git commit -m "feat: reimplement engine stages 1-5 with clean interfaces"
```

---

## Task 4: Executor Integration

**Files:**
- Modify: `/srv/docker/admin/A_LCOH/app/engine/executor.py`
- Modify: `/srv/docker/admin/A_LCOH/tests/test_engine_executor.py`

**Step 1: Write failing test**

Add to `tests/test_engine_executor.py`:

```python
@pytest.mark.skipif(not HAS_DB, reason="Model Database Input not available")
def test_executor_step1_returns_real_result():
    executor = StepExecutor(engine_base_path=ENGINE_PATH)
    result = executor.run_step(1, {
        1: {
            "used_power_profile": "Generated",
            "power_profile_type": "PV",
            "plant_design_capacity_kw": 1000.0,
            "generated_capacity_factor": 0.25,
            "electricity_price_usd_kwh": 0.05,
        }
    })
    assert result.output_summary["max_power_kw"] > 0
    assert "operation_data.parquet" in result.artifacts
```

**Step 2: Replace NotImplementedError in executor.py**

Replace the TODO block and `raise NotImplementedError(...)` in `run_step()` with:

```python
from app.engine.input_builder import cast_step_inputs
from app.engine.output_extractor import extract_step_output
from app.engine.stages import (
    stage1_power_profile,
    stage2_cell_design,
    stage3_plant_design,
    stage4_capex,
    stage5_lcoh_scenario,
)

# Inside run_step, after validation:

# Cast all inputs from form strings to proper types
casted_inputs: dict[int, dict[str, Any]] = {
    step: cast_step_inputs(step, data)
    for step, data in inputs_by_step.items()
}

# Stage 1: Power profile
s1 = stage1_power_profile.run(casted_inputs.get(1, {}))

if step_number == 1:
    output_summary, artifacts = extract_step_output(1, s1)
    return StepResult(output_summary=output_summary, artifacts=artifacts)

# Stage 2: Cell design
s2 = stage2_cell_design.run(self._engine_base_path, casted_inputs.get(2, {}))

if step_number == 2:
    output_summary, artifacts = extract_step_output(2, s2)
    return StepResult(output_summary=output_summary, artifacts=artifacts)

# Stage 3: Plant design
s3 = stage3_plant_design.run(
    casted_inputs.get(3, {}),
    s1,
    s2["objects"]["electrolysis_cell_obj"],
)

if step_number == 3:
    output_summary, artifacts = extract_step_output(3, s3)
    return StepResult(output_summary=output_summary, artifacts=artifacts)

# Stage 4: CAPEX
s4 = stage4_capex.run(
    self._engine_base_path,
    s3["plant_operation_obj"],
    s1["max_power_kw"],
)

if step_number == 4:
    output_summary, artifacts = extract_step_output(4, s4)
    return StepResult(output_summary=output_summary, artifacts=artifacts)

# Stage 5: LCOH
s5 = stage5_lcoh_scenario.run(
    s3["plant_operation_obj"],
    s3["BOL_yearly_hydrogen_production"],
    s4,
    s1["operation_data"],
    s1["representative_length_h"],
    casted_inputs.get(5, {}),
)

if step_number == 5:
    output_summary, artifacts = extract_step_output(5, s5)
    return StepResult(output_summary=output_summary, artifacts=artifacts)

# Stage 6: Consolidation (no engine calculation)
consolidated = {
    "stage_1": s1,
    "stage_2": s2["output"],
    "stage_3": {"accumulated_data": s3.get("accumulated_data"), "BOL_yearly_hydrogen_production": s3["BOL_yearly_hydrogen_production"]},
    "stage_4": s4,
    "stage_5": s5,
}
output_summary, artifacts = extract_step_output(6, consolidated)
return StepResult(output_summary=output_summary, artifacts=artifacts)
```

**Step 3: Run tests**

Run: `cd /srv/docker/admin/A_LCOH && python -m pytest tests/test_engine_executor.py -v`
Expected: PASS

**Step 4: Commit**

```bash
git add app/engine/executor.py tests/test_engine_executor.py
git commit -m "feat: wire executor to reimplemented engine stages"
```

---

## Task 5: Wizard Router — Remove Mock Fallback

**Files:**
- Modify: `/srv/docker/admin/A_LCOH/app/routers/wizard.py`

**Step 1: Remove the NotImplementedError catch block**

In the `run_step` route handler (line ~254), remove:

```python
    except NotImplementedError:
        # Engine not yet connected: return mock result for development
        logger.info(
            "Engine not implemented for step %d, using mock result",
            step_number,
        )
        output_summary = {
            "status": "mock",
            "message": "Engine not yet connected",
        }
```

And add a general `except Exception` that logs and returns error state:

```python
    except Exception as exc:
        logger.exception("Engine error for step %d: %s", step_number, exc)
        await update_step_status(
            db, scenario_id, step_number, "error",
            error_message=str(exc), ended_at=datetime.now(timezone.utc),
        )
        await db.commit()
        step = await get_step(db, scenario_id, step_number)
        return templates.TemplateResponse(
            "components/step_results.html",
            {
                "request": request,
                "step": step,
                "step_number": step_number,
                "scenario_id": scenario_id,
            },
        )
```

**Step 2: Also save artifacts after successful execution**

After `result = executor.run_step(...)`, before updating step status, persist artifacts:

```python
    # Save artifacts to volume
    if result.artifacts:
        from app.services.artifact_service import save_artifact
        step_obj = await get_step(db, scenario_id, step_number)
        for filename, data in result.artifacts.items():
            artifact_type = filename.rsplit(".", 1)[-1]  # parquet, json, pdf
            await save_artifact(
                db, scenario_id, step_obj.id, step_number,
                filename, data, artifact_type,
            )
```

**Step 3: Handle CSV file upload for step 1**

In `_collect_form_data`, the CSV file is currently lost (converted to string). Modify the `run_step` endpoint to handle file uploads specially:

```python
    # In run_step, before calling executor:
    # Handle CSV file upload for step 1
    form = await request.form()
    csv_file = form.get("csv_file")
    if csv_file and hasattr(csv_file, "read"):
        csv_bytes = await csv_file.read()
        if csv_bytes:
            # Store CSV bytes in draft so executor can access it
            inputs_by_step[step_number]["_csv_bytes"] = csv_bytes
```

Then in the executor, pass `csv_bytes` to stage 1:

```python
csv_bytes = casted_inputs.get(1, {}).pop("_csv_bytes", None)
s1 = stage1_power_profile.run(casted_inputs.get(1, {}), csv_bytes=csv_bytes)
```

**Step 4: Commit**

```bash
git add app/routers/wizard.py
git commit -m "feat: remove mock fallback, handle real engine results and artifacts"
```

---

## Task 6: Step 6 — Consolidation + Scenario Locking

**Files:**
- Modify: `/srv/docker/admin/A_LCOH/app/routers/wizard.py`
- Modify: `/srv/docker/admin/A_LCOH/app/engine/output_extractor.py`
- Modify: `/srv/docker/admin/A_LCOH/app/services/scenario_service.py`

**Step 1: Update step 6 extractor to produce meaningful consolidation**

In `output_extractor.py`, update `_extract_step6`:

```python
def _extract_step6(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Extract step 6 (consolidation) output.

    Consolidates KPIs from all prior stages into a final summary.
    Cyclomatic complexity: 2
    Algorithmic complexity: O(S) where S is the size of the raw dictionary
    """
    lcoh_calc = raw.get("stage_5", {}).get("LCOH_calculation", {})
    capex = raw.get("stage_4", {})
    s1 = raw.get("stage_1", {})

    summary: dict[str, Any] = {
        "status": "consolidated",
        "final_lcoh_usd_per_kg": lcoh_calc.get("LCOH ($USD/kg)"),
        "lcoh_contributions": lcoh_calc.get("contributions_dict"),
        "total_capex_usd": capex.get("Plant_installed_cost", {}).get("Electrolyzer_total_capex"),
        "capex_per_kw": capex.get("Plant_installed_cost", {}).get("Installed_Electrolyzer_CAPEX_cost_kW"),
        "max_power_kw": s1.get("max_power_kw"),
        "representative_length_h": s1.get("representative_length_h"),
    }
    # Full scenario JSON as artifact
    scenario_bytes = json.dumps(raw, ensure_ascii=False, default=str).encode("utf-8")
    artifacts: dict[str, bytes] = {
        "scenario_results.json": scenario_bytes,
    }
    return summary, artifacts
```

**Step 2: Add finish_scenario to scenario_service.py**

```python
async def finish_scenario(
    db: AsyncSession,
    scenario_id: uuid.UUID,
    lcoh: float | None = None,
    capex: float | None = None,
    h2_per_year: float | None = None,
    efficiency: float | None = None,
) -> Scenario:
    """Mark scenario as finished and populate final KPIs.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    from datetime import datetime, timezone

    scenario = await get_scenario(db, scenario_id)
    if scenario is None:
        raise ValueError(f"Scenario {scenario_id} not found")

    scenario.status = "finished"
    scenario.finished_at = datetime.now(timezone.utc)
    if lcoh is not None:
        scenario.final_lcoh_usd_per_kg = lcoh
    if capex is not None:
        scenario.final_capex_usd = capex
    if h2_per_year is not None:
        scenario.final_h2_kg_per_year = h2_per_year
    if efficiency is not None:
        scenario.final_efficiency_kwh_per_kg = efficiency

    await db.flush()
    return scenario
```

**Step 3: Modify commit_step_route for step 6**

In `wizard.py`, after committing step 6, call `finish_scenario`:

```python
    # After commit_step and invalidation logic:
    if step_number == 6:
        from app.services.scenario_service import finish_scenario
        # Extract KPIs from step 6's output_summary
        summary = current_step.output_summary or {}
        await finish_scenario(
            db, scenario_id,
            lcoh=summary.get("final_lcoh_usd_per_kg"),
            capex=summary.get("total_capex_usd"),
        )

    await db.commit()
```

**Step 4: Commit**

```bash
git add app/engine/output_extractor.py app/services/scenario_service.py app/routers/wizard.py
git commit -m "feat: step 6 consolidation with scenario locking and KPI storage"
```

---

## Task 7: PDF Service — LaTeX Template and Chart Generation

**Files:**
- Create: `/srv/docker/admin/A_LCOH/app/templates/pdf/report.tex`
- Create: `/srv/docker/admin/A_LCOH/app/services/chart_renderer.py`
- Modify: `/srv/docker/admin/A_LCOH/app/services/pdf_service.py`

**Step 1: Create chart renderer service**

`app/services/chart_renderer.py`:

```python
"""Server-side chart rendering with matplotlib for PDF reports.

Generates PNG images from scenario step data, returned as bytes
for embedding in LaTeX documents.

Cyclomatic complexity: render_power_profile_chart = 2
Algorithmic complexity: O(N) per chart where N is data points
"""
from __future__ import annotations

import io
from typing import Any

import matplotlib
matplotlib.use("Agg")  # non-interactive backend
import matplotlib.pyplot as plt
import matplotlib.ticker as ticker


def render_power_profile_chart(operation_data: list[tuple], representative_length_h: int) -> bytes:
    """Render power profile as a line chart PNG.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(N) where N is len(operation_data)
    """
    hours = [row[0] for row in operation_data]
    power = [row[3] for row in operation_data]

    fig, ax = plt.subplots(figsize=(8, 3.5))
    ax.plot(hours, power, color="#0d6efd", linewidth=1.2)
    ax.set_xlabel("Operation time (h)")
    ax.set_ylabel("Power input (kW)")
    ax.set_title("Power Profile")
    ax.grid(True, alpha=0.3)
    fig.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150)
    plt.close(fig)
    return buf.getvalue()


def render_polarization_chart(polarization_data: dict[str, list]) -> bytes:
    """Render polarization curve as a line chart PNG.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is number of points
    """
    cd = polarization_data["Current density"]
    v_cell = polarization_data["Cell Voltage (V)"]
    v_ocv = polarization_data["Open circuit voltage (V)"]

    fig, ax = plt.subplots(figsize=(8, 3.5))
    ax.plot(cd, v_cell, color="#dc3545", linewidth=1.2, label="Cell Voltage")
    ax.plot(cd, v_ocv, color="#6c757d", linewidth=1.0, linestyle="--", label="OCV")
    ax.set_xlabel("Current density (A/cm²)")
    ax.set_ylabel("Voltage (V)")
    ax.set_title("Polarization Curve")
    ax.legend()
    ax.grid(True, alpha=0.3)
    fig.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150)
    plt.close(fig)
    return buf.getvalue()


def render_lcoh_breakdown_chart(contributions: dict[str, float]) -> bytes:
    """Render LCOH contribution breakdown as a pie chart PNG.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(K) where K is number of contribution categories
    """
    labels = list(contributions.keys())
    values = list(contributions.values())
    colors = ["#0d6efd", "#198754", "#ffc107", "#dc3545", "#6f42c1", "#fd7e14"]

    fig, ax = plt.subplots(figsize=(6, 4))
    ax.pie(values, labels=labels, colors=colors[:len(labels)],
           autopct="%1.1f%%", startangle=90)
    ax.set_title("LCOH Contributions (USD/kg)")
    fig.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150)
    plt.close(fig)
    return buf.getvalue()
```

**Step 2: Create LaTeX template**

Create `/srv/docker/admin/A_LCOH/app/templates/pdf/report.tex`:

The template uses Jinja2 with LaTeX-safe delimiters (already configured in `pdf_service.py`):
- `\VAR{variable}` for variable substitution
- `\BLOCK{if condition}...\BLOCK{endif}` for conditionals

The template should have these sections based on the docx reference:
1. Title page (Scenario Report + Calicat branding)
2. Disclaimer
3. Power Profile (table + chart)
4. Cell Design (catalyst/membrane info + polarization chart)
5. Plant Design (accumulated data table)
6. CAPEX Breakdown (cost table)
7. LCOH Results (final value + contributions chart + yearly table)

**Step 3: Update pdf_service.py to generate charts and pass to template**

The existing `pdf_service.py` already has the template rendering + pdflatex compilation pipeline. Update `generate_pdf` to:

1. Collect `output_summary` from each step
2. If step 2 output exists and has polarization data in artifacts, load it
3. Generate chart PNGs using `chart_renderer`
4. Write chart PNGs to the temp directory alongside the `.tex` file
5. Pass all data + chart filenames to the LaTeX template

```python
    # After collecting step summaries, generate charts
    from app.services.chart_renderer import (
        render_power_profile_chart,
        render_polarization_chart,
        render_lcoh_breakdown_chart,
    )

    chart_files: dict[str, bytes] = {}

    s1 = steps_by_number.get(1)
    if s1 and s1.output_summary:
        # Reconstruct operation_data from the output if possible, or use summary
        # For charts we need the actual data; might need to load from artifact
        pass  # Will be populated based on available data

    s5 = steps_by_number.get(5)
    if s5 and s5.output_summary and s5.output_summary.get("contributions"):
        chart_files["lcoh_breakdown.png"] = render_lcoh_breakdown_chart(
            s5.output_summary["contributions"]
        )

    # Write charts to temp dir before compilation
    for name, data in chart_files.items():
        (Path(tmpdir) / name).write_bytes(data)
```

**Step 4: Commit**

```bash
git add app/services/chart_renderer.py app/templates/pdf/report.tex app/services/pdf_service.py
git commit -m "feat: LaTeX PDF report with matplotlib charts"
```

---

## Task 8: Step 6 Frontend — PDF Download + Scenario Locking

**Files:**
- Modify: `/srv/docker/admin/A_LCOH/app/templates/wizard/step6.html`
- Modify: `/srv/docker/admin/A_LCOH/app/templates/wizard/layout.html`
- Modify: `/srv/docker/admin/A_LCOH/app/templates/components/stepper.html`

**Step 1: Rewrite step6.html for finished scenarios**

Replace the current step6.html content. When scenario is finished:
- Show consolidated KPIs summary
- Show active "Download PDF Report" button
- No edit controls, no re-run

When not yet committed:
- Show "Generate Report" button (which is the "Run Step" button)
- Show "Commit & Finish" after generation completes

```html
{% extends "wizard/layout.html" %}

{% block step_content %}
<div class="card">
    <div class="card-header">
        <h4 class="mb-0">Step 6: Report Generation</h4>
    </div>
    <div class="card-body">
        {% if scenario.status == 'finished' %}
        <div class="alert alert-success">
            <i class="bi bi-check-circle-fill"></i> Scenario complete. Download your report below.
        </div>
        {% if step.output_summary %}
        <table class="table table-sm table-striped">
            <tbody>
                {% for key, value in step.output_summary.items() %}
                {% if value is not mapping and value is not none %}
                <tr><td>{{ key }}</td><td>{{ value }}</td></tr>
                {% endif %}
                {% endfor %}
            </tbody>
        </table>
        {% endif %}
        <a href="/scenarios/{{ scenario_id }}/pdf" class="btn btn-primary">
            <i class="bi bi-file-earmark-pdf"></i> Download PDF Report
        </a>

        {% elif step.status != 'disabled' %}
        <div class="alert alert-info">
            <i class="bi bi-info-circle"></i> Generate the final report. This consolidates all previous steps.
        </div>
        <form id="step-form">
            {% if step.status not in ('locked', 'disabled') %}
            <button type="button" class="btn btn-primary"
                    hx-post="/scenarios/{{ scenario.id }}/steps/6/run"
                    hx-include="#step-form"
                    hx-target="#step-results"
                    hx-swap="innerHTML">
                Generate Report
            </button>
            {% endif %}
        </form>
        <div id="step-results" class="step-results mt-3">
            {% if step.output_summary %}
            <div class="card mt-3">
                <div class="card-header">Consolidated Results</div>
                <div class="card-body">
                    <table class="table table-sm table-striped">
                        <tbody>
                            {% for key, value in step.output_summary.items() %}
                            {% if value is not mapping and value is not none %}
                            <tr><td>{{ key }}</td><td>{{ value }}</td></tr>
                            {% endif %}
                            {% endfor %}
                        </tbody>
                    </table>
                </div>
            </div>
            {% if step.status == 'ready_to_commit' %}
            <form method="post" action="/scenarios/{{ scenario.id }}/steps/6/commit" class="mt-2">
                <button type="submit" class="btn btn-success">Commit &amp; Finish</button>
            </form>
            {% endif %}
            {% else %}
            <div class="text-muted mt-3">Click "Generate Report" to consolidate results.</div>
            {% endif %}
        </div>

        {% else %}
        <div class="alert alert-secondary">
            Complete all previous steps first.
        </div>
        {% endif %}
    </div>
</div>
{% endblock %}
```

**Step 2: Block wizard navigation for finished scenarios**

In `layout.html`, add a check:

```html
{% if scenario.status == 'finished' and step_number != 6 %}
<script>window.location.href = '/scenarios/{{ scenario.id }}/steps/6';</script>
{% endif %}
```

**Step 3: Update stepper to show finished state**

In `stepper.html`, add visual indicator when scenario is finished (all steps show green checkmarks, non-clickable).

**Step 4: Commit**

```bash
git add app/templates/wizard/step6.html app/templates/wizard/layout.html app/templates/components/stepper.html
git commit -m "feat: step 6 PDF download UI and finished scenario locking"
```

---

## Task 9: Step Results Display — Readable KPIs

**Files:**
- Modify: `/srv/docker/admin/A_LCOH/app/templates/components/step_results.html`

**Step 1: Replace raw JSON with formatted table**

The current template shows `<pre>{{ step.output_summary | tojson(indent=2) }}</pre>`. Replace with a readable KPI table:

```html
{# Receives: step (ScenarioStep), step_number, scenario_id #}
{% if step.error_message %}
<div class="alert alert-danger mt-3">
    <i class="bi bi-x-circle-fill"></i> <strong>Error:</strong> {{ step.error_message }}
</div>
{% endif %}
{% if step.output_summary %}
<div class="card mt-3">
    <div class="card-header">Results</div>
    <div class="card-body">
        <table class="table table-sm table-striped mb-0">
            <thead><tr><th>Parameter</th><th>Value</th></tr></thead>
            <tbody>
                {% for key, value in step.output_summary.items() %}
                {% if value is not mapping and value is not none
                   and (value is string or value is number or value is boolean) %}
                <tr>
                    <td>{{ key | replace('_', ' ') | title }}</td>
                    <td>
                        {% if value is number %}
                            {{ "%.4f" | format(value) if (value != 0 and value|abs < 0.01) else "%.2f" | format(value) }}
                        {% else %}
                            {{ value }}
                        {% endif %}
                    </td>
                </tr>
                {% endif %}
                {% endfor %}
            </tbody>
        </table>
    </div>
</div>
{% if step.status == 'ready_to_commit' %}
    {% if step.committed_at %}
    <button type="button" class="btn btn-warning mt-2" data-bs-toggle="modal" data-bs-target="#reCommitModal">
        <i class="bi bi-exclamation-triangle"></i> Re-commit &amp; Invalidate subsequent steps
    </button>
    <div class="modal fade" id="reCommitModal" tabindex="-1">
        <div class="modal-dialog">
            <div class="modal-content">
                <div class="modal-header bg-warning">
                    <h5 class="modal-title">Confirm Re-commit</h5>
                    <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
                </div>
                <div class="modal-body">
                    <p><strong>Warning:</strong> Re-committing step {{ step_number }} will invalidate
                    all subsequent steps. Steps {{ step_number + 1 }} through 6 will need to be
                    re-executed.</p>
                </div>
                <div class="modal-footer">
                    <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Cancel</button>
                    <form method="post" action="/scenarios/{{ scenario_id }}/steps/{{ step_number }}/commit" class="d-inline">
                        <button type="submit" class="btn btn-warning">Re-commit &amp; Invalidate</button>
                    </form>
                </div>
            </div>
        </div>
    </div>
    {% else %}
    <form method="post" action="/scenarios/{{ scenario_id }}/steps/{{ step.step_number }}/commit" class="mt-2">
        <button type="submit" class="btn btn-success">Commit &amp; Next</button>
    </form>
    {% endif %}
{% endif %}
{% else %}
<div class="text-muted mt-3">No results yet. Run the step to see results.</div>
{% endif %}
```

**Step 2: Commit**

```bash
git add app/templates/components/step_results.html
git commit -m "feat: readable KPI table in step results instead of raw JSON"
```

---

## Task 10: Integration Testing — Full Scenario Walkthrough

**Files:**
- Create: `/srv/docker/admin/A_LCOH/tests/test_integration_wizard.py`

**Step 1: Write an end-to-end test**

This test uses `httpx.AsyncClient` to simulate the full wizard flow:
1. Create user, login
2. Create session, create scenario
3. For steps 1-5: POST /run with form data, verify non-mock output_summary, POST /commit
4. For step 6: POST /run, verify consolidation, POST /commit, verify scenario status = "finished"
5. GET /pdf, verify PDF bytes returned

This requires a running database (use test fixtures or docker-compose test environment).

```python
@pytest.mark.asyncio
@pytest.mark.skipif(not HAS_DB, reason="Requires database and engine data")
async def test_full_scenario_walkthrough():
    """End-to-end test of the 6-step wizard producing a PDF."""
    # Test implementation depends on test infrastructure (fixtures, DB)
    # Skeleton:
    # 1. POST /auth/signup
    # 2. POST /sessions
    # 3. POST /sessions/{id}/scenarios
    # 4. For each step: POST /run, assert output_summary has real data, POST /commit
    # 5. GET /scenarios/{id}/pdf → assert 200, content-type = application/pdf
    pass
```

**Step 2: Manual verification checklist**

- [ ] Start the app container with `docker compose up`
- [ ] Register a user, create a session, create a scenario
- [ ] Run step 1 with Generated PV profile → verify KPIs table shows `max_power_kw`, `avg_power_kw`, `n_rows`
- [ ] Commit step 1, proceed to step 2
- [ ] Run step 2 → verify membrane/catalyst/cell info in results
- [ ] Commit step 2, proceed to step 3
- [ ] Run step 3 → verify accumulated_data and BOL_yearly_hydrogen_production
- [ ] Commit step 3, proceed to step 4
- [ ] Run step 4 → verify CAPEX breakdown
- [ ] Commit step 4, proceed to step 5
- [ ] Run step 5 → verify LCOH value and contributions
- [ ] Commit step 5, proceed to step 6
- [ ] Run step 6 → verify consolidated KPIs
- [ ] Commit step 6 → scenario locked, PDF download available
- [ ] Download PDF → opens valid PDF with charts and tables
- [ ] Navigate to step 1 → redirected back to step 6

**Step 3: Commit**

```bash
git add tests/test_integration_wizard.py
git commit -m "test: add integration test skeleton for full wizard walkthrough"
```

---

## Task Summary

| Task | Description | Dependencies |
|------|-------------|--------------|
| 1 | Dependencies + Dockerfile | None |
| 2 | Input builder type casting | None |
| 3 | Engine stages reimplementation | 2 (uses cast_step_inputs) |
| 4 | Executor integration | 2, 3 |
| 5 | Wizard router (remove mock) | 4 |
| 6 | Step 6 consolidation + locking | 4, 5 |
| 7 | PDF service (LaTeX + charts) | 1 (matplotlib), 6 |
| 8 | Step 6 frontend (PDF download) | 6, 7 |
| 9 | Step results display | None (can be parallel) |
| 10 | Integration testing | All above |

**Parallelizable:** Tasks 1, 2, 9 can run in parallel. Tasks 3+4 are sequential. Tasks 7+8 depend on 6.
