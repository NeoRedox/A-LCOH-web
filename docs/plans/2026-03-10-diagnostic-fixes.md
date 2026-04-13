# A_LCOH Diagnostic Fixes — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Fix all mocks, dead code, broken integrations, and incomplete features identified in the full diagnostic audit of the A_LCOH web platform.

**Architecture:** FastAPI + SQLAlchemy async + Jinja2 + HTMX + Bootstrap 5 + Chart.js. Six-step wizard driving a scientific engine. Fix prioritized by impact: data correctness > UX > dead code cleanup.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2.x async, Jinja2, HTMX, Chart.js, pdflatex/matplotlib

---

## Diagnostic Summary

| # | Issue | Severity | Category |
|---|-------|----------|----------|
| 1 | Celery task has mock fallback (`{"status":"mock"}`) | CRITICAL | Mock code |
| 2 | `scenario.current_step` never updated — always shows 0 | HIGH | Dead field |
| 3 | KPI fields partially populated on finish (3 of 4 missing) | HIGH | Incomplete |
| 4 | CSV upload broken (no multipart, HTMX doesn't serialize files) | HIGH | Broken feature |
| 5 | Job model + service + Celery task exist but are never called | MEDIUM | Dead code |
| 6 | DB connection pool has no tuning (no pool_pre_ping, no recycle) | MEDIUM | Reliability |
| 7 | `step_results.html` filter doesn't skip list-type values | MEDIUM | Bug |
| 8 | Form inputs missing `required` attribute | MEDIUM | UX |
| 9 | Step 1 validation doesn't account for Customized vs Generated | MEDIUM | Logic bug |
| 10 | Unused model fields: `plan_type`, `engine_version_hash`, `parent_scenario_id` | LOW | Dead code |
| 11 | Stage 3 uses `Accumulated electricity cost * 365` for H2 production | INFO | Known bug replicated from reference |

---

## Task 1: Remove mock fallback in Celery task

**Why:** `app/tasks/run_step.py:108-110` catches `NotImplementedError` and silently returns `{"status": "mock"}`. The engine is now connected — this fallback masks real errors.

**Files:**
- Modify: `app/tasks/run_step.py:105-110`

**Step 1: Remove the mock fallback**

In `app/tasks/run_step.py`, replace lines 105-110:

```python
        # BEFORE (mock fallback)
        try:
            result = executor.run_step(step_number, inputs_by_step)
            output_summary: dict = result.output_summary
        except NotImplementedError:
            output_summary = {"status": "mock", "message": "Engine not yet connected"}
```

With:

```python
        # Engine is connected — let errors propagate to the outer handler
        result = executor.run_step(step_number, inputs_by_step)
        output_summary: dict = result.output_summary
```

**Step 2: Verify no other mock references exist**

Run: `grep -rn '"mock"\|"placeholder"\|NotImplementedError' app/ --include="*.py"`
Expected: Zero results (or only in test files).

**Step 3: Commit**

```bash
git add app/tasks/run_step.py
git commit -m "fix: remove mock fallback in Celery task — engine is connected"
```

---

## Task 2: Populate all KPI fields on scenario completion

**Why:** When step 6 is committed, only `final_lcoh_usd_per_kg` is populated. `final_capex_usd`, `final_h2_kg_per_year`, and `final_efficiency_kwh_per_kg` remain NULL. The session detail page and PDF report read these fields and show "N/A".

**Files:**
- Modify: `app/routers/wizard.py:384-401` (commit_step_route)

**Step 1: Add KPI population from steps 3, 4, 5**

In `app/routers/wizard.py`, expand the step 6 commit block (currently lines ~389-393):

```python
    if step_number == _MAX_STEP:
        scenario.status = "finished"
        scenario.finished_at = datetime.now(timezone.utc)

        # Populate KPI columns from step outputs
        step3 = await get_step(db, scenario_id, 3)
        if step3 and step3.output_summary:
            h2_raw = step3.output_summary.get("BOL_yearly_hydrogen_production")
            if h2_raw is not None:
                scenario.final_h2_kg_per_year = float(h2_raw)

        step4 = await get_step(db, scenario_id, 4)
        if step4 and step4.output_summary:
            installed = step4.output_summary.get("Plant_installed_cost", {})
            capex_raw = installed.get("Electrolyzer_total_capex")
            if capex_raw is not None:
                scenario.final_capex_usd = float(capex_raw)

        step5 = await get_step(db, scenario_id, 5)
        if step5 and step5.output_summary:
            summary = step5.output_summary
            scenario.final_lcoh_usd_per_kg = summary.get("lcoh_usd_per_kg")
            # Compute efficiency: total energy / total hydrogen
            contributions = summary.get("contributions", {})
            elec_contrib = contributions.get("electricity_LCOH_contribution")
            lcoh = summary.get("lcoh_usd_per_kg")
            if elec_contrib and lcoh and lcoh > 0:
                # Approximate efficiency from electricity fraction
                # TODO 2026-03-10: Replace with direct value from engine when available
                # Input: lcoh_usd_per_kg (float), electricity contribution (float)
                # Output: efficiency_kwh_per_kg (float) or None
                pass
```

Note: `final_efficiency_kwh_per_kg` cannot be derived from current engine output without the electricity price. If the engine doesn't emit it directly, leave it NULL for now and document.

**Step 2: Commit**

```bash
git add app/routers/wizard.py
git commit -m "fix: populate all scenario KPI fields on step 6 commit"
```

---

## Task 3: Fix `current_step` tracking

**Why:** `scenario.current_step` is displayed in `session_detail.html:40` but never updated from its default of 0.

**Files:**
- Modify: `app/routers/wizard.py` (commit_step_route)
- Modify: `app/templates/session_detail.html:40`

**Step 1: Update `current_step` on commit**

In `commit_step_route`, after the `commit_step()` call (line ~376), add:

```python
    # Track highest committed step
    scenario.current_step = step_number
```

**Step 2: Fix the template display**

In `app/templates/session_detail.html:40`, replace:

```html
<td>{{ scenario.current_step }}</td>
```

With:

```html
<td>Step {{ scenario.current_step }} / 6</td>
```

**Step 3: Commit**

```bash
git add app/routers/wizard.py app/templates/session_detail.html
git commit -m "fix: track current_step on commit, display in session detail"
```

---

## Task 4: Fix CSV file upload for Customized power profiles

**Why:** Step 1 has a "Customized" radio option with CSV file upload, but: (a) the form lacks `enctype="multipart/form-data"`, (b) HTMX `hx-include` doesn't serialize file inputs, (c) the wizard router doesn't extract file data from the form, (d) executor validation requires `plant_design_capacity_kw` even for CSV uploads.

**Files:**
- Modify: `app/templates/wizard/step1.html` (form encoding + HTMX config)
- Modify: `app/routers/wizard.py` (extract file from multipart)
- Modify: `app/engine/executor.py` (conditional validation for step 1)
- Modify: `app/engine/input_builder.py` (pass csv_bytes)

**Step 1: Fix the form to support file upload via HTMX**

In `app/templates/wizard/step1.html`, update the form tag:

```html
<form id="step-form" enctype="multipart/form-data">
```

And update the Run Step button in `run_controls.html` to use `hx-encoding`:

```html
hx-encoding="multipart/form-data"
```

Note: HTMX supports `hx-encoding="multipart/form-data"` natively as of v1.9+. The `hx-include="#step-form"` will then serialize file inputs.

**Step 2: Extract file bytes in the router**

In `app/routers/wizard.py:run_step()`, after `_collect_form_data()`, extract the file:

```python
    # Extract CSV file if present (Customized power profile)
    csv_bytes: bytes | None = None
    form = await request.form()
    csv_file = form.get("csv_file")
    if csv_file and hasattr(csv_file, "read"):
        csv_bytes = await csv_file.read()
```

Then pass `csv_bytes` through the executor pipeline. This requires adding a `csv_bytes` parameter to `StepExecutor.run_step()` and threading it to `stage1_power_profile.run_stage1()`.

**Step 3: Make step 1 validation conditional**

In `app/engine/executor.py`, change `_REQUIRED_FIELDS[1]`:

```python
# Step 1 required fields depend on profile type:
# - Generated: plant_design_capacity_kw, electricity_price_usd_kwh
# - Customized: csv_file (handled separately as bytes)
# Common: used_power_profile
_REQUIRED_FIELDS: dict[int, set[str]] = {
    1: {"used_power_profile"},  # Other fields validated conditionally
    ...
}
```

And add conditional validation in `_validate_required_fields()`:

```python
if step_number == 1:
    profile_type = inputs.get("used_power_profile", "Generated")
    if profile_type == "Generated":
        for f in ("plant_design_capacity_kw", "electricity_price_usd_kwh"):
            if f not in inputs:
                missing.add(f)
```

**Step 4: Commit**

```bash
git add app/templates/wizard/step1.html app/templates/components/run_controls.html \
       app/routers/wizard.py app/engine/executor.py app/engine/input_builder.py
git commit -m "fix: enable CSV file upload for Customized power profiles"
```

---

## Task 5: Add connection pool configuration to DB engine

**Why:** `app/db.py` creates the engine with zero pool tuning. No `pool_pre_ping` means stale connections cause "server closed the connection" errors after idle. No `pool_recycle` means long-lived connections may be killed by PostgreSQL.

**Files:**
- Modify: `app/db.py:20`

**Step 1: Add pool configuration**

```python
engine = create_async_engine(
    _settings.database_url,
    echo=_settings.debug,
    pool_pre_ping=True,
    pool_recycle=3600,
    pool_size=10,
    max_overflow=5,
)
```

**Step 2: Commit**

```bash
git add app/db.py
git commit -m "fix: add connection pool tuning to async engine (pre_ping, recycle)"
```

---

## Task 6: Fix `step_results.html` to filter list-type values from KPI table

**Why:** The output_summary now contains `chart_*` keys (lists) and nested dicts. The filter `value is not mapping` skips dicts, and `not key.startswith('chart_')` skips chart keys, but **lists** (e.g., `accumulated_data` which is a list of dicts) still pass through and render as ugly `[{'key': ...}]` in the table.

**Files:**
- Modify: `app/templates/components/step_results.html:14-16`

**Step 1: Add sequence filter**

```html
{% if value is not mapping and value is not sequence
   and value is not none
   and not key.startswith('chart_')
   and (value is string or value is number or value is boolean) %}
```

Note: In Jinja2, `sequence` matches lists, tuples, and strings. Since we also check `value is string` separately, use:

```html
{% if not key.startswith('chart_')
   and value is not mapping and value is not none
   and (value is string or value is number or value is boolean) %}
```

This already works because `value is string or value is number or value is boolean` is exclusive — a list won't match any of these. Verify the `accumulated_data` field (list of dicts) doesn't appear. If it does, it's because Jinja2's `is mapping` doesn't catch list types. Add an explicit check:

```html
{% if value is not mapping
   and not key.startswith('chart_')
   and value is not none
   and value is not iterable or value is string
   and (value is string or value is number or value is boolean) %}
```

Actually the simplest robust approach: just test the three positive types:

```html
{% for key, value in step.output_summary.items() %}
{% if not key.startswith('chart_')
   and (value is number or (value is string and value|length < 200) or value is boolean) %}
```

**Step 2: Commit**

```bash
git add app/templates/components/step_results.html
git commit -m "fix: filter non-scalar values from KPI results table"
```

---

## Task 7: Add `required` attributes to form inputs

**Why:** Users can submit empty forms, which fails with a backend error "Missing required field" instead of native browser validation.

**Files:**
- Modify: `app/templates/wizard/step1.html` (3 fields)
- Modify: `app/templates/wizard/step2.html` (4 fields)
- Modify: `app/templates/wizard/step3.html` (5 fields)
- Modify: `app/templates/wizard/step5.html` (5 fields)

**Step 1: Add `required` to all numeric inputs**

Pattern for each field (example from step1.html):
```html
<input type="number" class="form-control" id="plant_design_capacity_kw"
       name="plant_design_capacity_kw"
       value="{{ draft.get('plant_design_capacity_kw', '') }}"
       placeholder="1000"
       step="any"
       required
       {% if step.status == 'locked' and not editing %}disabled{% endif %}>
```

Add `required` to every `<input type="number">` and `<select>` in steps 1-5 that has a corresponding entry in `_REQUIRED_FIELDS` (executor.py).

For step 1: only add `required` to generated-fields inputs when Generated is selected — use JS:

```javascript
function toggleProfileFields() {
    var generated = document.getElementById('profile_generated').checked;
    document.getElementById('generated-fields').style.display = generated ? '' : 'none';
    document.getElementById('customized-fields').style.display = generated ? 'none' : '';
    // Toggle required attributes
    var genInputs = document.querySelectorAll('#generated-fields input[type="number"]');
    genInputs.forEach(function(inp) { inp.required = generated; });
    var csvInput = document.getElementById('csv_file');
    if (csvInput) csvInput.required = !generated;
}
// Run on page load
document.addEventListener('DOMContentLoaded', toggleProfileFields);
```

**Step 2: Commit**

```bash
git add app/templates/wizard/step1.html app/templates/wizard/step2.html \
       app/templates/wizard/step3.html app/templates/wizard/step5.html
git commit -m "ux: add required attributes to form inputs for client-side validation"
```

---

## Task 8: Clean up dead code — Job/Celery infrastructure

**Why:** `app/models/job.py`, `app/services/job_service.py`, `app/tasks/run_step.py`, and `app/worker.py` define a Celery-based job execution system that is never called. All step execution goes through `wizard.py:run_step()` → `asyncio.to_thread()`. This dead infrastructure is confusing and suggests async execution exists when it doesn't.

**Files:**
- Modify: `app/tasks/run_step.py` — add deprecation header comment
- Modify: `app/worker.py` — add deprecation header comment
- Modify: `app/services/job_service.py` — add deprecation header comment

**Decision:** Do NOT delete these files. They represent a valid future architecture (Celery for long-running steps 3+5). Instead, mark them clearly as unused with header comments explaining the current execution path.

**Step 1: Add deprecation headers**

In each file, add after the module docstring:

```python
# STATUS: NOT CURRENTLY USED (2026-03-10)
# Step execution currently runs synchronously in the web process via
# asyncio.to_thread() in app/routers/wizard.py:run_step().
# This Celery-based approach is preserved for future migration to
# async worker execution when step runtimes exceed web request timeouts.
```

**Step 2: Remove the `Job` relationship from `Scenario` model**

In `app/models/scenario.py:60`, the relationship `jobs: Mapped[list[Job]]` creates an import dependency on the Job model. Since no code creates Job records, this relationship is dead weight. Add a comment:

```python
    # TODO 2026-03-10: Job relationship unused — Celery infrastructure not yet active.
    # Input: N/A. Output: N/A. Remove when Job model is activated or deleted.
    jobs: Mapped[list[Job]] = relationship(back_populates="scenario")
```

**Step 3: Commit**

```bash
git add app/tasks/run_step.py app/worker.py app/services/job_service.py app/models/scenario.py
git commit -m "docs: mark Celery/Job infrastructure as unused, document current execution path"
```

---

## Task 9: Clean up unused model fields

**Why:** Several model fields are declared but never written or read, causing confusion about what the app actually tracks.

**Files:**
- Modify: `app/models/scenario.py`
- Modify: `app/models/scenario_step.py`
- Modify: `app/models/user.py`

**Step 1: Add TODO comments to unused fields**

Do NOT remove columns (that requires a migration). Instead, document the status:

In `app/models/scenario.py`:
```python
    # TODO 2026-03-10: engine_version_hash is declared but never populated.
    # Input: hash string of the engine version. Output: stored in DB.
    # Populate this when running steps to enable reproducibility tracking.
    engine_version_hash: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # TODO 2026-03-10: parent_scenario_id supports scenario branching (not yet implemented).
    # Input: UUID of parent scenario. Output: enables diff/comparison UI.
    # Remove if branching is descoped.
    parent_scenario_id: Mapped[Optional[uuid.UUID]] = mapped_column(...)
```

In `app/models/user.py`:
```python
    # TODO 2026-03-10: plan_type is declared but never checked in auth/permissions.
    # Input: "free" | "pro". Output: used for rate limiting or feature gating.
    # Implement or remove.
    plan_type: Mapped[str] = mapped_column(Text, server_default="free", nullable=False)
```

In `app/models/scenario_step.py`:
```python
    # TODO 2026-03-10: engine_version_hash on step level — never populated.
    # Input: hash of engine code at execution time. Output: reproducibility tracking.
    engine_version_hash: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
```

**Step 2: Commit**

```bash
git add app/models/scenario.py app/models/scenario_step.py app/models/user.py
git commit -m "docs: annotate unused model fields with TODO and intended purpose"
```

---

## Task 10: Add HTMX error handling for draft save and run operations

**Why:** If the HTMX POST to `/run` or `/draft` returns a server error (500, network timeout), the user sees nothing — the spinner disappears and no error message appears.

**Files:**
- Modify: `app/templates/wizard/layout.html` (add global HTMX error handler)

**Step 1: Add HTMX error event handler**

In `app/templates/wizard/layout.html`, inside the `{% block extra_js %}` script:

```javascript
    // Global HTMX error handler: show alert on failed requests
    document.addEventListener('htmx:responseError', function(evt) {
        var target = evt.detail.target;
        if (target) {
            target.innerHTML = '<div class="alert alert-danger mt-3">' +
                '<i class="bi bi-x-circle-fill"></i> ' +
                '<strong>Server Error:</strong> The request failed. Please try again.' +
                '</div>';
        }
    });

    // Handle network errors (no response at all)
    document.addEventListener('htmx:sendError', function(evt) {
        var target = evt.detail.target;
        if (target) {
            target.innerHTML = '<div class="alert alert-danger mt-3">' +
                '<i class="bi bi-x-circle-fill"></i> ' +
                '<strong>Network Error:</strong> Could not reach the server.' +
                '</div>';
        }
    });
```

**Step 2: Commit**

```bash
git add app/templates/wizard/layout.html
git commit -m "ux: add global HTMX error handlers for server and network failures"
```

---

## Execution Order

| Priority | Tasks | Estimated scope |
|----------|-------|-----------------|
| **P0 — Data correctness** | Task 1 (mock removal), Task 2 (KPIs), Task 6 (table filter) | 3 tasks, ~15 min |
| **P1 — Broken features** | Task 4 (CSV upload), Task 3 (current_step) | 2 tasks, ~20 min |
| **P2 — Reliability/UX** | Task 5 (pool), Task 7 (required attrs), Task 10 (error handling) | 3 tasks, ~15 min |
| **P3 — Code hygiene** | Task 8 (dead code docs), Task 9 (unused fields docs) | 2 tasks, ~10 min |

**Total: 10 tasks**

---

## Out of Scope (Documented but not fixed)

1. **Stage 3 H2 production bug** (`stage3_plant_design.py:80-84`): Uses `Accumulated electricity cost * 365` instead of hydrogen. This replicates the reference code intentionally — fixing it requires validating against the scientific model with the domain expert.

2. **Celery migration**: Moving long-running steps (3, 5) to Celery workers. Preserved as future work — current `asyncio.to_thread()` approach works for single-user dev but will block under load.

3. **Steps 3, 4, 6 chart visualizations**: These steps have no Chart.js charts. Step 3 could show a hydrogen production profile, step 4 a CAPEX breakdown bar chart. Requires design decisions on what to visualize.

4. **Scenario edit/delete**: No CRUD endpoints for updating scenario name or deleting scenarios/sessions. Requires UI design.

5. **Accessibility improvements**: ARIA labels, modal semantics, keyboard navigation. Requires accessibility audit.
