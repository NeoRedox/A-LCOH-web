# Engine Integration Design — A-LCOH Web Platform

**Date:** 2026-03-09
**Status:** Approved
**Scope:** Connect scientific engine to frontend wizard, generate LaTeX PDF reports

---

## Context

The A-LCOH web platform has a complete FastAPI+HTMX frontend with a 6-step wizard,
but all engine execution is mocked (`NotImplementedError` in `executor.py`).
The scientific engine exists in `base_refcode_doNotModify/` as ground truth.

## Decisions

1. **Re-execute from stage 1** every time a step runs (no serialized intermediate state).
2. **Rewrite engine logic** in our backend, using `base_refcode_doNotModify` as reference — not calling it directly.
3. **Step 6 = consolidation + PDF generation**, no re-calculation.
4. **PDF via LaTeX** (not docx), with matplotlib-generated charts.
5. **Finished scenarios are locked** — no re-editing, only PDF download.

## Architecture

### 1. Engine Executor (`app/engine/executor.py`)

Replaces `NotImplementedError` with real execution:

```
run_step(step_number, inputs_by_step) -> StepResult
  1. Cast string form values to proper types (float, int)
  2. Execute stages 1 through step_number sequentially
  3. Each stage replicates logic from base_refcode_doNotModify
  4. Accumulate intermediate Python objects (cell_obj, plant_obj, etc.)
  5. Extract output_summary + artifacts via output_extractor
  6. Return StepResult
```

Stage execution chain (mirroring run_scenario.py):
- Stage 1: Power profile generation/parsing → operation_data tuples
- Stage 2: Cell design (membrane + catalyst + cell objects) → polarization/crossover curves
- Stage 3: Plant design (train/stack/plant objects) → 24h simulation → Model_data
- Stage 4: CAPEX calculation → cost breakdown dict
- Stage 5: LCOH scenario → degradation loop + economics → LCOH value + contributions
- Stage 6: Consolidate KPIs from steps 1-5, generate PDF

### 2. Input Builder (`app/engine/input_builder.py`)

Add type casting per step:
- Step 1: float for capacity_kw, capacity_factor, electricity_price; handle CSV upload bytes
- Step 2: float for temperature, loading, pressure; str for membrane/catalyst names
- Step 3: float/int for electrode_area, cells, stacks, trains, pressure
- Step 4: None (no user inputs)
- Step 5: float/int for lifetime, downtime, price, discount_rate, degradation

### 3. Output Extractor (`app/engine/output_extractor.py`)

Existing extractors align with engine output structure. Minor adjustments:
- Verify key names match actual engine output
- Step 2: `raw["output"]` contains membrane/catalyst/cell dicts + curve dicts
- Step 3: `raw["Model_data"]` is list of dicts with BOP column
- Step 5: `raw["LCOH_calculation"]` contains LCOH value + contributions + LCOH_data

### 4. PDF Service (`app/services/pdf_service.py`)

LaTeX-based PDF generation:
- **Template**: Jinja2 `.tex` template with sections matching the docx reference
- **Sections**: Cover, Disclaimer, Power Profile, Cell Design (polarization curve),
  Plant Design, CAPEX breakdown, LCOH Results (contributions chart)
- **Charts**: matplotlib generates PNGs server-side, embedded in LaTeX
- **Compilation**: `pdflatex` (or `latexmk`) in the container
- **Output**: PDF bytes returned to caller

### 5. Step 6 Behavior

- Run: collect output_summaries from steps 1-5, generate PDF, store as artifact
- Commit: set `scenario.status = "finished"`, `scenario.finished_at = now`
- Frontend: finished scenario → wizard locked, redirect to download page

### 6. Frontend Changes

- `step_results.html`: render KPIs as readable table (not raw JSON)
- Step 6 template: show consolidated summary + "Download Report" button
- Wizard layout: if scenario finished, block navigation to input steps
- Step results component: format numbers with units

## New Dependencies

- `matplotlib` — server-side chart generation for PDF
- `texlive-base` (or similar) — LaTeX compilation in Dockerfile

## Files Modified

- `app/engine/executor.py` — real engine execution
- `app/engine/input_builder.py` — type casting
- `app/engine/output_extractor.py` — minor key adjustments
- `app/services/pdf_service.py` — LaTeX PDF generation
- `app/routers/wizard.py` — step 6 flow, scenario locking
- `app/templates/components/step_results.html` — readable KPI display
- `app/templates/wizard/step6.html` — PDF download UI
- `app/templates/wizard/layout.html` — block navigation for finished scenarios
- `Dockerfile` — add texlive + matplotlib

## Files Created

- `app/templates/pdf/report.tex` — LaTeX template
- `app/engine/stages/` — reimplemented stage modules (1-5)
