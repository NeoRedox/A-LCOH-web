# CAPEX Adjustable Override Inputs — Design Spec

**Date:** 2026-04-18  
**Status:** Approved  
**Scope:** Step 4 (CAPEX) of the ALCOH wizard

---

## Summary

After running Step 4, three CAPEX values that are currently read-only are exposed as optional editable inputs. If the user overrides any of them and re-runs the step, all dependent values in the CAPEX results tables are recalculated proportionally. The overrides also propagate into Step 5 (LCOH) when that step is run, so the full financial model remains consistent.

---

## Context

Step 4 runs `stage4_capex.py` which reads cost CSVs from the Model Database and produces a nested result dict. The output extractor flattens this into `output_summary`, which the template renders as two read-only tables (Installed CAPEX and MEA Materials & Catalyst). Currently Step 4 has no user inputs (`_STEP_TYPE_SCHEMAS[4] = {}`).

The three values chosen for override are the per-cm² base costs and the installed CAPEX rate, because all other values in the tables are derived from these via linear scaling (multiplied by electrode area, cell count, stack count, plant capacity).

---

## Changed Files

| File | Change |
|------|--------|
| `app/engine/input_builder.py` | Add 3 optional float fields to step 4 schema |
| `app/engine/stages/stage4_capex.py` | Add `apply_overrides()` function |
| `app/routers/wizard.py` | Call `apply_overrides()` after `stage4_capex.run()` |
| `app/templates/wizard/step4.html` | Add override input block (conditional on results existing) |

No new files. No changes to `output_extractor.py`, `step_results.html`, or any service.

---

## Design

### 1. Input Schema (`input_builder.py`)

Add three optional float fields to `_STEP_TYPE_SCHEMAS[4]`:

```python
4: {
    "mea_upfront_per_cm2":       float,
    "mea_replacement_per_cm2":   float,
    "installed_capex_per_kw_usd": float,
}
```

These follow the existing `cast_step_inputs` convention: empty string → key omitted → engine default applies. No validation beyond type casting is needed; the engine's own output already constrains plausible ranges.

---

### 2. Override Function (`stage4_capex.py`)

New function `apply_overrides(s4_result, overrides)` added to the same module as `run()`.

**Signature:**
```python
def apply_overrides(
    s4_result: dict[str, Any],
    overrides: dict[str, Any],
) -> dict[str, Any]:
```

**Behavior:**
- Returns a new dict (does not mutate in place).
- Only the sub-dicts whose override key is present are replaced; unaffected sub-dicts are reused unchanged.

**MEA upfront override (`mea_upfront_per_cm2 = v`):**

All dependent values are derived by ratio scaling from the engine's own output:
```
scale = v / engine["MEA_upfront_costs"]["MEA_upfront_cost_per_cm2"]

MEA_upfront_cost_per_cm2    ← v
MEA_upfront_cost_per_kW     ← engine_per_kW  * scale   (rounded .2f)
MEA_upfront_cost_per_stack  ← engine_per_stack * scale  (int)
MEA_upfront_cost_in_plant   ← engine_in_plant * scale   (int)
total_electrode_area        ← unchanged
```

If `engine_per_cm2 == 0`, scale defaults to 1.0 (no division by zero).

**MEA replacement override (`mea_replacement_per_cm2 = v`):**

Same ratio-scaling pattern, applied to `MEA_replacement_costs` sub-dict:
```
scale = v / engine["MEA_replacement_costs"]["MEA_replacement_cost_per_cm2"]

MEA_replacement_cost_per_cm2   ← v
MEA_replacement_cost_per_kW    ← engine_per_kW  * scale   (rounded .2f)
MEA_replacement_cost_per_stack ← engine_per_stack * scale  (int)
MEA_replacement_cost           ← engine_in_plant * scale   (int)
total_electrode_area           ← unchanged
```

**Installed CAPEX per kW override (`installed_capex_per_kw_usd = v`):**

`Plant_capacity_kW` is already in the engine output; total CAPEX is recalculated directly:
```
Installed_Electrolyzer_CAPEX_cost_kW ← v
Plant_capacity_kW                    ← unchanged
Electrolyzer_total_capex             ← round(v * Plant_capacity_kW, 0)
```

**Catalyst breakdown, Stack cost reference, BOP cost reference, O&M:** not touched by any of the three overrides.

---

### 3. Wizard Router (`wizard.py` — `_run_engine_background`)

After `stage4_capex.run(...)`, before passing `s4_result` further:

```python
s4_result = stage4_capex.run(engine_path, s3_result["plant_operation_obj"], s1_result["max_power_kw"])

step4_overrides = casted.get(4, {})
if step4_overrides:
    s4_result = stage4_capex.apply_overrides(s4_result, step4_overrides)
```

This ensures:
- When Step 4 is re-run alone: `extract_step_output(4, s4_result)` gets the overridden data → `output_summary` stored correctly → tables display overridden values.
- When Step 5 is run: `stage5_lcoh_scenario.run(... s4_result ...)` receives the overridden CAPEX → LCOH calculation is consistent with the user's adjustments.

`casted` already contains step 4 inputs because `_collect_prior_inputs` gathers `input_snapshot` from committed steps (and the current step's `input_draft` is inserted before casting).

---

### 4. Step 4 Template (`step4.html`)

The override input block is added inside `<form id="step-form">`, after `run_controls.html` and before `step-results`. It is only rendered when `step.output_summary` exists (i.e., the step has been run at least once).

```html
{% if step.output_summary %}
<div class="card mt-3">
  <div class="card-header small fw-semibold text-muted">
    ⚙ Adjust CAPEX parameters (optional)
  </div>
  <div class="card-body">
    <p class="small text-muted mb-3">
      Override any of the values below and run again to recalculate the table.
      Leave a field blank to keep the calculated default.
    </p>
    <div class="row g-3">
      <div class="col-md-4">
        <label class="form-label small">Up front cost of MEA materials ($/cm²)</label>
        <input type="number" step="any" name="mea_upfront_per_cm2" class="form-control form-control-sm"
               value="{{ (draft.get('mea_upfront_per_cm2') or step.output_summary.get('MEA_upfront_per_cm2', '')) | string | replace('0', '') if not draft.get('mea_upfront_per_cm2') else draft.get('mea_upfront_per_cm2') }}"
               placeholder="{{ '{:.4f}'.format(step.output_summary.get('MEA_upfront_per_cm2', 0)) }}">
      </div>
      <div class="col-md-4">
        <label class="form-label small">Stack replacement costs ($/cm²)</label>
        <input type="number" step="any" name="mea_replacement_per_cm2" class="form-control form-control-sm"
               placeholder="{{ '{:.4f}'.format(step.output_summary.get('MEA_replacement_per_cm2', 0)) }}">
      </div>
      <div class="col-md-4">
        <label class="form-label small">Project level — Costs per plant capacity ($/kW)</label>
        <input type="number" step="any" name="installed_capex_per_kw_usd" class="form-control form-control-sm"
               placeholder="{{ '{:,.0f}'.format(step.output_summary.get('Installed_CAPEX_per_kW_USD', 0)) }}">
      </div>
    </div>
  </div>
</div>
{% endif %}
```

**Pre-fill logic (simplified in final template):**
- If `step.input_draft` has the key → use draft value (user's last override).
- Otherwise → use `step.output_summary` value as placeholder (calculated default, not editable yet).
- Clearing a field and re-running → empty string → `cast_step_inputs` omits the key → `apply_overrides` sees no override → engine default used.

**Alert text update:** Change the existing `alert-info` in step4.html to mention that overrides are available after running:  
> "CAPEX is calculated from the database model. Run the step, then optionally adjust the three key cost drivers below to explore sensitivities."

---

## Data Flow Summary

```
Run Step 4 (no overrides, first run)
  stage4_capex.run()          → s4_result (defaults)
  apply_overrides(s4_result, {}) → no-op
  extract_step_output(4, ...)    → output_summary stored
  Template: tables + 3 inputs with placeholder = calculated values

Run Step 4 (with overrides)
  stage4_capex.run()             → s4_result (defaults)
  apply_overrides(s4_result, overrides) → s4_result_overridden
  extract_step_output(4, ...)    → output_summary with override + derived values
  Template: tables updated, inputs show draft values

Run Step 5 (LCOH)
  stage4_capex.run()             → s4_result (defaults)
  apply_overrides(s4_result, step4_input_snapshot) → s4_result_overridden
  stage5_lcoh_scenario.run(... s4_result_overridden ...) → LCOH consistent
```

---

## Error Handling

- Division by zero in ratio scaling: guard `if orig_cm2 > 0` — scale = 1.0 otherwise.
- Invalid / negative override values: no UI-level validation (the engine never validates these values either); incorrect values produce nonsensical but non-crashing output (consistent with existing behavior for other steps).
- Missing `output_summary`: input block is hidden (conditional render) — no accidental empty-override runs.

---

## Testing

- Run Step 4 with no overrides → tables unchanged, 3 inputs appear with placeholder values.
- Enter `mea_upfront_per_cm2 = X`, run again → per_kW, per_stack, plant_total change proportionally; replacement and installed CAPEX rows unchanged.
- Enter `installed_capex_per_kw_usd = Y`, run again → Electrolyzer_total_CAPEX_USD = Y × Plant_capacity_kW; MEA rows unchanged.
- Clear all fields, run → engine defaults restored.
- Run Step 5 after Step 4 with overrides → LCOH output reflects overridden CAPEX (verify via LCOH breakdown contribution of CAPEX).
- Ratio edge case: run with engine producing `mea_upfront_per_cm2 = 0` (degenerate plant) → no crash, scale = 1.0, values unchanged.
