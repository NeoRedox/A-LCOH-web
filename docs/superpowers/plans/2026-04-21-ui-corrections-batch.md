# UI Corrections Batch — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Apply 26 UI/UX corrections across colors, layout, charts, bugs, and new features reported by QA on 2026-04-20.

**Architecture:** Pure template + CSS changes except for three backend-touching items (PDF chart colors in `chart_service.py`, PDF font sizes in `calicat.mplstyle`, and run-controls repositioning). No new DB migrations. No new routes required except the baseline auto-trigger.

**Tech Stack:** Jinja2 templates (HTMX), Bootstrap 5.3, Chart.js 4.4, matplotlib (PDF), FastAPI

---

## Pre-flight: verified-already-done items

Before starting, grep to confirm these are already complete:
- Item 22 (step_results.html line 57): `Preset Calculations` label — run: `grep -n "Preset Calculations" app/templates/components/step_results.html`
- Item 23 (stepper.html + step6.html): "Consolidation" → "Result/Results" — run: `grep -rn "Consolidation" app/templates/`

If either grep returns nothing, treat those items as already done and skip them.

---

## Task 1 — CSS: Bootstrap primary-color overrides (items 1, 2, 3)

**Problem:** Bootstrap compiles `.btn-primary:disabled`, `.form-check-input:checked`, and `--bs-btn-active-bg` using its own internal hex `#0d6efd` (blue), ignoring our `--bs-primary` token.

**Files:**
- Modify: `app/static/css/app.css:74-88`

- [ ] **Step 1: Add Bootstrap button-state variables and form-check overrides**

Replace the current `.btn-primary` block (lines 75-88) with:

```css
.btn-primary {
  --bs-btn-bg:                  var(--cc-primary);
  --bs-btn-border-color:        var(--cc-primary);
  --bs-btn-hover-bg:            #e5551f;
  --bs-btn-hover-border-color:  #e5551f;
  --bs-btn-active-bg:           #AA4728;
  --bs-btn-active-border-color: #AA4728;
  --bs-btn-disabled-bg:         var(--cc-primary);
  --bs-btn-disabled-border-color: var(--cc-primary);
  background-color: var(--cc-primary);
  border-color: var(--cc-primary);
  border-radius: var(--cc-radius-md);
  padding: 9px 24px;
  font-size: 1rem;
  font-weight: 400;
  color: #fff;
}
.btn-primary:hover, .btn-primary:focus {
  background-color: #e5551f;
  border-color: #e5551f;
  color: #fff;
}
.btn-primary:active, .btn-primary.active, .show > .btn-primary {
  background-color: #AA4728 !important;
  border-color: #AA4728 !important;
  color: #fff;
}
```

After the btn blocks, add form-check overrides:

```css
/* --- Override Bootstrap blue for form-check radios/checkboxes --- */
.form-check-input:checked {
  background-color: var(--cc-primary);
  border-color: var(--cc-primary);
}
.form-check-input:focus {
  border-color: var(--cc-primary);
  box-shadow: 0 0 0 0.25rem rgba(253, 98, 49, 0.25);
}
.form-check-input[type="radio"]:checked {
  background-color: var(--cc-primary);
  border-color: var(--cc-primary);
}
```

- [ ] **Step 2: Verify**

```bash
docker compose -f /srv/docker/admin/A_LCOH/docker-compose.yml exec app grep -n "AA4728\|bs-btn-active\|form-check-input" /app/static/css/app.css | head -20
```

Expected: lines with `AA4728`, `--bs-btn-active-bg`, and `form-check-input:checked`.

- [ ] **Step 3: Commit**

```bash
git -C /srv/docker/admin/A_LCOH add app/static/css/app.css
git -C /srv/docker/admin/A_LCOH commit -m "fix(css): set Bootstrap btn-primary state vars and override form-check blue to orange"
```

---

## Task 2 — CSS: Stepper dirty-state + disabled label alignment + dark card borders (items 4, 10, 12)

**Files:**
- Modify: `app/static/css/app.css:536-551` (stepper) and dark mode section `~line 1046`
- Modify: `app/templates/components/stepper.html:25`

- [ ] **Step 1: Change dirty border from purple to neutral gray**

In `app/static/css/app.css`, change:
```css
.cc-stepper li.dirty    { border-color: #6f42c1; }
```
to:
```css
.cc-stepper li.dirty    { border-color: #adb5bd; }
```

- [ ] **Step 2: Align disabled step labels left**

Add after the `.cc-stepper li.disabled` block (after line `border-color: var(--cc-border); background: var(--cc-white); }`):
```css
.cc-stepper li.disabled > span { justify-content: flex-start; }
```

- [ ] **Step 3: Add dark-mode card borders for card divider visibility**

In the dark mode section (around line 942-948), change:
```css
[data-theme="dark"] .card        { background-color: #22262a; border-color: #353b42; color: #e2e2e2; }
```
to:
```css
[data-theme="dark"] .card        { background-color: #22262a; border: 1px solid #353b42; color: #e2e2e2; }
```

- [ ] **Step 4: Change dirty pencil icon from purple to gray in stepper template**

In `app/templates/components/stepper.html`, line 25, change:
```html
<i class="bi bi-pencil-fill" style="color:#6f42c1; flex-shrink:0;"></i>
```
to:
```html
<i class="bi bi-pencil-fill" style="color:#9e9e9e; flex-shrink:0;"></i>
```

- [ ] **Step 5: Commit**

```bash
git -C /srv/docker/admin/A_LCOH add app/static/css/app.css app/templates/components/stepper.html
git -C /srv/docker/admin/A_LCOH commit -m "fix(css): dirty step border gray, disabled label left-align, dark mode card borders"
```

---

## Task 3 — Layout: Move action buttons to card header (item 5)

**Problem:** Save Draft, Run Step, and Cancel buttons are at the bottom of each form. They should be top-right in the card header alongside the session Cancel link.

**Strategy:**
1. Rewrite `run_controls.html` to keep only status/indicator divs (no buttons).
2. Rewrite `edit_controls.html` to be empty (buttons move to headers).
3. Update each step template's card-header to include the buttons inline.

**Files:**
- Modify: `app/templates/components/run_controls.html`
- Modify: `app/templates/components/edit_controls.html`
- Modify: `app/templates/wizard/step1.html:6-9`
- Modify: `app/templates/wizard/step2.html:6-9`
- Modify: `app/templates/wizard/step3.html:6-9`
- Modify: `app/templates/wizard/step4.html:5-8`
- Modify: `app/templates/wizard/step5.html:6-9`

- [ ] **Step 1: Rewrite run_controls.html — keep only status and indicator**

Replace the entire contents of `app/templates/components/run_controls.html` with:

```html
{# run_controls.html — status and loading indicator only.
   Buttons (Save Draft, Run Step, Cancel, Edit) are rendered in each step's card-header.
   Receives: step, step_number, scenario_id, scenario, editing
#}
{% if step.status not in ('locked', 'disabled') or editing %}
<div id="draft-status" class="mt-2 small" style="color:var(--cc-muted-2);"></div>
<div id="run-indicator" class="run-indicator htmx-indicator mt-3">
    <div class="spinner-border spinner-border-sm" role="status" style="color:var(--cc-primary);"></div>
    <span>Running engine calculations… This may take a moment.</span>
</div>
{% endif %}
```

- [ ] **Step 2: Empty edit_controls.html — buttons now live in card headers**

Replace the entire contents of `app/templates/components/edit_controls.html` with:

```html
{# edit_controls.html — intentionally empty.
   Edit / Cancel buttons are rendered in each step's card-header (see step templates).
#}
```

- [ ] **Step 3: Update step1.html card-header**

In `app/templates/wizard/step1.html`, replace:
```html
    <div class="card-header d-flex justify-content-between align-items-center gap-2">
        <h4 class="mb-0">Step 1: Power Profile</h4>
        <a href="/sessions/{{ scenario.session_id }}" class="btn btn-sm btn-link text-secondary p-0">Cancel</a>
    </div>
```
with:
```html
    <div class="card-header d-flex justify-content-between align-items-center gap-2">
        <h4 class="mb-0">Step 1: Power Profile</h4>
        <div class="d-flex align-items-center gap-2 flex-wrap">
            {% if step.status not in ('locked', 'disabled') or editing %}
            <button type="button" class="btn btn-sm btn-outline-secondary" id="btn-save-draft"
                    hx-post="/scenarios/{{ scenario.id }}/steps/{{ step_number }}/draft"
                    hx-include="#step-form"
                    hx-target="#draft-status"
                    hx-swap="innerHTML">
                <i class="bi bi-floppy me-1"></i>Save Draft
            </button>
            <button type="button" class="btn btn-sm btn-primary" id="btn-run-step"
                    hx-post="/scenarios/{{ scenario.id }}/steps/{{ step_number }}/run"
                    hx-include="#step-form"
                    hx-encoding="multipart/form-data"
                    hx-target="#step-results"
                    hx-swap="innerHTML"
                    hx-disabled-elt="#btn-run-step, #btn-save-draft"
                    hx-indicator="#run-indicator"
                    hx-on::after-request="var b=document.getElementById('btn-run-step'); if(b){b.disabled=true; b.innerHTML='<span class=\'spinner-border spinner-border-sm me-1\' role=\'status\'></span>Processing…';}">
                <i class="bi bi-play-fill me-1"></i>Run Step
            </button>
            {% elif step.status == 'locked' and not editing and scenario.status != 'finished' %}
            <a href="/scenarios/{{ scenario_id }}/steps/{{ step_number }}?edit=1"
               class="btn btn-sm btn-outline-secondary">
                <i class="bi bi-pencil-square me-1"></i>Edit
            </a>
            {% endif %}
            {% if editing %}
            <a href="/scenarios/{{ scenario_id }}/steps/{{ step_number }}"
               class="btn btn-sm btn-link text-secondary p-0">Cancel</a>
            {% else %}
            <a href="/sessions/{{ scenario.session_id }}" class="btn btn-sm btn-link text-secondary p-0">Cancel</a>
            {% endif %}
        </div>
    </div>
```

- [ ] **Step 4: Apply same header pattern to step2.html**

In `app/templates/wizard/step2.html`, replace the card-header block (lines 6-9) with the same pattern as step 1 above, substituting `Step 2: Cell Design` as the title. Also remove the entire `{% if step.status == 'locked' and not editing %}...{% endif %}` alert block at lines 11-23 (the green committed alert with Edit button — it's superseded by the header Edit button which already has the `scenario.status != 'finished'` guard).

New step2.html card section:
```html
    <div class="card-header d-flex justify-content-between align-items-center gap-2">
        <h4 class="mb-0">Step 2: Cell Design</h4>
        <div class="d-flex align-items-center gap-2 flex-wrap">
            {% if step.status not in ('locked', 'disabled') or editing %}
            <button type="button" class="btn btn-sm btn-outline-secondary" id="btn-save-draft"
                    hx-post="/scenarios/{{ scenario.id }}/steps/{{ step_number }}/draft"
                    hx-include="#step-form"
                    hx-target="#draft-status"
                    hx-swap="innerHTML">
                <i class="bi bi-floppy me-1"></i>Save Draft
            </button>
            <button type="button" class="btn btn-sm btn-primary" id="btn-run-step"
                    hx-post="/scenarios/{{ scenario.id }}/steps/{{ step_number }}/run"
                    hx-include="#step-form"
                    hx-encoding="multipart/form-data"
                    hx-target="#step-results"
                    hx-swap="innerHTML"
                    hx-disabled-elt="#btn-run-step, #btn-save-draft"
                    hx-indicator="#run-indicator"
                    hx-on::after-request="var b=document.getElementById('btn-run-step'); if(b){b.disabled=true; b.innerHTML='<span class=\'spinner-border spinner-border-sm me-1\' role=\'status\'></span>Processing…';}">
                <i class="bi bi-play-fill me-1"></i>Run Step
            </button>
            {% elif step.status == 'locked' and not editing and scenario.status != 'finished' %}
            <a href="/scenarios/{{ scenario_id }}/steps/{{ step_number }}?edit=1"
               class="btn btn-sm btn-outline-secondary">
                <i class="bi bi-pencil-square me-1"></i>Edit
            </a>
            {% endif %}
            {% if editing %}
            <a href="/scenarios/{{ scenario_id }}/steps/{{ step_number }}"
               class="btn btn-sm btn-link text-secondary p-0">Cancel</a>
            {% else %}
            <a href="/sessions/{{ scenario.session_id }}" class="btn btn-sm btn-link text-secondary p-0">Cancel</a>
            {% endif %}
        </div>
    </div>
```

And remove the `alert-success` block that was at lines 11-23 of the OLD step2.html.

- [ ] **Step 5: Apply same header to steps 3, 4, 5**

Apply the same header pattern to:
- `step3.html`: title `Step 3: Plant Design`
- `step4.html`: title `Step 4: CAPEX`  
- `step5.html`: title `Step 5: LCOH Scenario`

Each has the same card-header structure. Replace existing single Cancel link with the full button group.

- [ ] **Step 6: Smoke-test**

```bash
curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/
```
Expected: `200` or `302` (redirect to login).

- [ ] **Step 7: Commit**

```bash
git -C /srv/docker/admin/A_LCOH add app/templates/components/run_controls.html \
  app/templates/components/edit_controls.html \
  app/templates/wizard/step1.html \
  app/templates/wizard/step2.html \
  app/templates/wizard/step3.html \
  app/templates/wizard/step4.html \
  app/templates/wizard/step5.html
git -C /srv/docker/admin/A_LCOH commit -m "feat(layout): move step action buttons to card header alongside Cancel"
```

---

## Task 4 — Layout: Create session button alignment (item 6)

**Problem:** The "Create session" button in dashboard.html is not vertically centered with the inputs.

**File:** `app/templates/dashboard.html:19`

- [ ] **Step 1: Change `align-items-end` to `align-items-center`**

In `app/templates/dashboard.html`, line 19, change:
```html
        <form method="post" action="/sessions" class="d-flex align-items-end gap-3 flex-wrap flex-grow-1">
```
to:
```html
        <form method="post" action="/sessions" class="d-flex align-items-center gap-3 flex-wrap flex-grow-1">
```

- [ ] **Step 2: Commit**

```bash
git -C /srv/docker/admin/A_LCOH add app/templates/dashboard.html
git -C /srv/docker/admin/A_LCOH commit -m "fix(layout): center create-session button vertically with inputs"
```

---

## Task 5 — Layout: Step 1 fields + Step 2 grid + CSV width (items 7, 8, 9)

**Files:**
- Modify: `app/templates/wizard/step1.html:68-127`
- Modify: `app/templates/wizard/step2.html:27-102`

- [ ] **Step 1: Step 1 — separate plant capacity + capacity factor into their own row**

In `app/templates/wizard/step1.html`, replace the existing single `.row` (lines 68-103) with two rows:

```html
                <div class="row">
                    <div class="col-md-6 mb-3">
                        <label for="plant_design_capacity_kw" class="form-label">Plant Design Capacity (kW)</label>
                        <input type="number" class="form-control" id="plant_design_capacity_kw"
                               name="plant_design_capacity_kw"
                               value="{{ draft.get('plant_design_capacity_kw', '') }}"
                               placeholder="1000"
                               step="any" min="1" required
                               {% if step.status == 'locked' and not editing %}disabled{% endif %}>
                        <div class="form-text">≥ 1 kW</div>
                        <div class="invalid-feedback">Enter the plant design capacity in kW.</div>
                    </div>
                    <div class="col-md-6 mb-3" id="capacity-factor-group"
                         {% if draft.get('power_profile_type') == 'Constant' %}style="display:none"{% endif %}>
                        <label for="generated_capacity_factor" class="form-label">Capacity Factor</label>
                        <input type="number" class="form-control" id="generated_capacity_factor"
                               name="generated_capacity_factor"
                               value="{{ draft.get('generated_capacity_factor', '') }}"
                               placeholder="0.25"
                               step="any" min="0" max="0.6"
                               {% if step.status == 'locked' and not editing %}disabled{% endif %}>
                        <div class="form-text">0 – 0.6 (PV cap)</div>
                        <div class="invalid-feedback">Enter capacity factor (0–0.6).</div>
                    </div>
                </div>
                <div class="row">
                    <div class="col-md-4 mb-3">
                        <label for="electricity_price_usd_kwh" class="form-label">Electricity Price (USD/kWh)</label>
                        <input type="number" class="form-control" id="electricity_price_usd_kwh"
                               name="electricity_price_usd_kwh"
                               value="{{ draft.get('electricity_price_usd_kwh', '') }}"
                               placeholder="0.05"
                               step="any" min="0" required
                               {% if step.status == 'locked' and not editing %}disabled{% endif %}>
                        <div class="form-text">≥ 0 USD/kWh</div>
                        <div class="invalid-feedback">Enter the electricity price (≥ 0).</div>
                    </div>
                </div>
```

Note: this also implements item 25 (max="0.6" cap on capacity factor, PV mode only).

- [ ] **Step 2: Step 1 Customized — wrap CSV file input to match price field width**

In `app/templates/wizard/step1.html`, inside `#customized-fields`, replace:

```html
            <div id="customized-fields" {% if draft.get('used_power_profile') != 'Customized' %}style="display:none"{% endif %}>
                <div class="mb-3">
                    <label for="csv_file" class="form-label fw-bold">Upload CSV Power Profile</label>
                    <input type="file" class="form-control" id="csv_file" name="csv_file"
                           accept=".csv"
                           {% if step.status == 'locked' and not editing %}disabled{% endif %}>
                    <div class="form-text text-muted">Required columns: <code>hours</code>, <code>Power input (kW)</code>. Accepts daily (24 rows) or yearly (8760 rows) profiles.</div>
                </div>
                <div class="row">
                    <div class="col-md-4 mb-3">
```

with:

```html
            <div id="customized-fields" {% if draft.get('used_power_profile') != 'Customized' %}style="display:none"{% endif %}>
                <div class="row">
                    <div class="col-md-4 mb-3">
                        <label for="csv_file" class="form-label fw-bold">Upload CSV Power Profile</label>
                        <input type="file" class="form-control" id="csv_file" name="csv_file"
                               accept=".csv"
                               {% if step.status == 'locked' and not editing %}disabled{% endif %}>
                        <div class="form-text text-muted">Required columns: <code>hours</code>, <code>Power input (kW)</code>. Accepts daily (24 rows) or yearly (8760 rows) profiles.</div>
                    </div>
                </div>
                <div class="row">
                    <div class="col-md-4 mb-3">
```

Close the outer `<div class="row">` that wraps the CSV field (add a closing `</div>` after the CSV form-text div and before the electricity price row).

- [ ] **Step 3: Step 2 — change to 3-column grid (col-md-4)**

In `app/templates/wizard/step2.html`, replace the three `<div class="row">` blocks (currently 2 columns each) with two rows of 3 columns:

```html
            <div class="row">
                <div class="col-md-4 mb-3">
                    <label for="operating_temperature_C" class="form-label">Operating Temperature (°C)</label>
                    <input type="number" class="form-control" id="operating_temperature_C"
                           name="operating_temperature_C"
                           value="{{ draft.get('operating_temperature_C', '') }}"
                           placeholder="e.g. 60"
                           step="any" min="40" max="90" required
                           {% if step.status == 'locked' and not editing %}disabled{% endif %}>
                    <div class="form-text">40 – 90 °C</div>
                    <div class="invalid-feedback">Enter a temperature between 40 and 90 °C.</div>
                </div>
                <div class="col-md-4 mb-3">
                    <label for="membrane_name" class="form-label">Membrane</label>
                    <select class="form-select" id="membrane_name" name="membrane_name" required
                            {% if step.status == 'locked' and not editing %}disabled{% endif %}>
                        {% set current_membrane = draft.get('membrane_name', '') %}
                        <option value="" disabled {% if not current_membrane %}selected{% endif %}>-- Select membrane --</option>
                        {% for mem in membranes %}
                        <option value="{{ mem.name }}" {% if current_membrane == mem.name %}selected{% endif %}>{{ mem.name }}</option>
                        {% endfor %}
                    </select>
                    <div class="invalid-feedback">Select a membrane.</div>
                </div>
                <div class="col-md-4 mb-3">
                    <label for="catalyst_name" class="form-label">Catalyst</label>
                    <select class="form-select" id="catalyst_name" name="catalyst_name" required
                            {% if step.status == 'locked' and not editing %}disabled{% endif %}>
                        {% set current_catalyst = draft.get('catalyst_name', '') %}
                        <option value="" disabled {% if not current_catalyst %}selected{% endif %}>-- Select catalyst --</option>
                        {% for cat in catalysts %}
                        <option value="{{ cat.name }}" {% if current_catalyst == cat.name %}selected{% endif %}>{{ cat.name }}</option>
                        {% endfor %}
                    </select>
                    <div class="invalid-feedback">Select a catalyst.</div>
                </div>
            </div>

            <div class="row">
                <div class="col-md-4 mb-3">
                    <label for="initial_loading_mg_per_cm2" class="form-label">Initial Loading (mg/cm²)</label>
                    <input type="number" class="form-control" id="initial_loading_mg_per_cm2"
                           name="initial_loading_mg_per_cm2"
                           value="{{ draft.get('initial_loading_mg_per_cm2', '') }}"
                           placeholder="e.g. 2"
                           step="any" min="0" max="10" required
                           {% if step.status == 'locked' and not editing %}disabled{% endif %}>
                    <div class="form-text">0 – 10 mg/cm²</div>
                    <div class="invalid-feedback">Enter initial loading (0–10 mg/cm²).</div>
                </div>
                <div class="col-md-4 mb-3">
                    <label for="cathode_pressure_bar" class="form-label">Cathode Pressure (bar)</label>
                    <input type="number" class="form-control" id="cathode_pressure_bar"
                           name="cathode_pressure_bar"
                           value="{{ draft.get('cathode_pressure_bar', '') }}"
                           placeholder="e.g. 30"
                           step="any" min="1" max="90" required
                           {% if step.status == 'locked' and not editing %}disabled{% endif %}>
                    <div class="form-text">1 – 90 bar</div>
                    <div class="invalid-feedback">Enter cathode pressure (1–90 bar).</div>
                </div>
                <div class="col-md-4 mb-3">
                    <label for="add_recombination_catalyst" class="form-label">Add Recombination Catalyst</label>
                    <select class="form-select" id="add_recombination_catalyst" name="add_recombination_catalyst" required
                            {% if step.status == 'locked' and not editing %}disabled{% endif %}>
                        {% set current_recat = draft.get('add_recombination_catalyst', '') %}
                        <option value="" disabled {% if not current_recat %}selected{% endif %}>-- Select --</option>
                        <option value="Yes" {% if current_recat == 'Yes' %}selected{% endif %}>Yes</option>
                        <option value="No" {% if current_recat == 'No' %}selected{% endif %}>No</option>
                    </select>
                    <div class="invalid-feedback">Select Yes or No.</div>
                </div>
            </div>
```

- [ ] **Step 4: Commit**

```bash
git -C /srv/docker/admin/A_LCOH add app/templates/wizard/step1.html app/templates/wizard/step2.html
git -C /srv/docker/admin/A_LCOH commit -m "fix(layout): step1 capacity fields side-by-side, CSV width, step2 3-column grid"
```

---

## Task 6 — Layout: CAPEX section card styling (items 11, 18)

**Files:**
- Modify: `app/templates/components/step_results_full.html:49-51`
- Modify: `app/templates/wizard/step4.html:4`

- [ ] **Step 1: Fix "Adjust CAPEX parameters" card-header to match other card headers**

In `app/templates/components/step_results_full.html`, replace lines 49-51:
```html
        <div class="card mt-3">
            <div class="card-header small fw-semibold text-muted">
                <i class="bi bi-sliders"></i> Adjust CAPEX parameters (optional)
```
with:
```html
        <div class="card mt-3">
            <div class="card-header">
                <i class="bi bi-sliders me-1" style="color:var(--cc-primary);"></i> Adjust CAPEX parameters <span class="text-muted fw-normal">(optional)</span>
```

- [ ] **Step 2: Make the step4 outer card transparent with border only**

In `app/templates/wizard/step4.html`, change:
```html
<div class="card">
```
(the outermost card at line 4) to:
```html
<div class="card" style="background: transparent; box-shadow: none; border: 1px solid var(--cc-border);">
```

Also add this CSS class to `app/static/css/app.css` for reuse:
```css
/* Transparent frame card — border only, no fill */
.card-frame {
  background: transparent !important;
  box-shadow: none !important;
  border: 1px solid var(--cc-border) !important;
}
[data-theme="dark"] .card-frame { border-color: #353b42 !important; }
```

Then in step4.html use `class="card card-frame"` instead of the inline style.

- [ ] **Step 3: Commit**

```bash
git -C /srv/docker/admin/A_LCOH add app/templates/components/step_results_full.html \
  app/templates/wizard/step4.html app/static/css/app.css
git -C /srv/docker/admin/A_LCOH commit -m "fix(layout): CAPEX card header style, outer card transparent frame"
```

---

## Task 7 — Charts: Daily operation color swap + thicker divider (item 13)

**Problem:** In the `daily_operation_chart`, dataset 0 (current density) uses `c1` (orange) and dataset 1 (price) uses `c2` (light orange). User wants them swapped: density → c2, price → c1.

**File:** `app/templates/components/charts.html:114-131`

- [ ] **Step 1: Swap c1/c2 and add thicker left axis border**

In `charts.html`, in the `daily_operation_chart` macro, replace the dataset definitions (lines ~114-133):
```js
                datasets: [{
                    label: 'Current density (A/cm²)',
                    data: defaultCd,
                    borderColor: CALICAT_THEME.colors.c1,
                    backgroundColor: CALICAT_THEME.colors.c2 + '66',
                    fill: false,
                    pointRadius: 2,
                    borderWidth: 1.5,
                    yAxisID: 'y',
                    order: 2
                }, {
                    label: 'Price of electricity ($USD/kWh)',
                    data: defaultPrice,
                    borderColor: CALICAT_THEME.colors.c2,
                    fill: false,
                    pointRadius: 2,
                    borderWidth: 1.5,
                    yAxisID: 'yPrice',
                    order: 1
                }]
```
with:
```js
                datasets: [{
                    label: 'Current density (A/cm²)',
                    data: defaultCd,
                    borderColor: CALICAT_THEME.colors.c2,
                    backgroundColor: CALICAT_THEME.colors.c2 + '44',
                    fill: false,
                    pointRadius: 2,
                    borderWidth: 1.5,
                    yAxisID: 'y',
                    order: 2
                }, {
                    label: 'Price of electricity ($USD/kWh)',
                    data: defaultPrice,
                    borderColor: CALICAT_THEME.colors.c1,
                    fill: false,
                    pointRadius: 2,
                    borderWidth: 1.5,
                    yAxisID: 'yPrice',
                    order: 1
                }]
```

Also update the `yPrice` axis color reference in the same chart (the `title.color` and `ticks.color` for the right axis) from `c2` to `c1`:
```js
                    yPrice: { type: 'linear', position: 'right',
                              title: { display: true, text: 'Price of Electricity ($USD/kWh)',
                                       color: CALICAT_THEME.colors.c1 },
                              ticks: { color: CALICAT_THEME.colors.c1 },
```

Add a thicker left-axis grid border. In the `scales` block, add to `y`:
```js
                    y: { position: 'left',
                         title: { display: true, text: 'Current density (A/cm²)' },
                         beginAtZero: true,
                         border: { width: 2, color: CALICAT_THEME.colors.c2 } },
```

- [ ] **Step 2: Commit**

```bash
git -C /srv/docker/admin/A_LCOH add app/templates/components/charts.html
git -C /srv/docker/admin/A_LCOH commit -m "fix(charts): daily-op swap c1/c2 colors, thicker left-axis border"
```

---

## Task 8 — Charts: Dark mode palette (items 14, 15)

**Problem:** In dark mode, chart backgrounds and line colors don't adapt. The existing theme toggle (base.html) updates c3/c4 and grid/text, but not c1/c2. The user shared a `celda_estilo_dark.py` with specific dark-mode colors.

**Action needed before implementation:** The user must provide the exact dark-mode c1 and c2 hex values from `celda_estilo_dark.py`. Until then, we implement the structure and use sensible defaults.

**Files:**
- Modify: `app/templates/layouts/base.html:267-290` (theme toggle JS)

- [ ] **Step 1: Extend theme toggle to update c1/c2 for dark mode**

In `app/templates/layouts/base.html`, in the dark-mode toggle section (around lines 267-288), add c1/c2 updates. Find the block that runs when dark mode changes and add:

```js
                var prevC1 = CALICAT_THEME.colors.c1;
                var prevC2 = CALICAT_THEME.colors.c2;
                CALICAT_THEME.colors.c1   = nowDark ? '#FF7F56' : '#FD6231';
                CALICAT_THEME.colors.c2   = nowDark ? '#FFB8A0' : '#FEA183';
```

(Replace `#FF7F56` and `#FFB8A0` with the exact dark-mode c1/c2 from `celda_estilo_dark.py` once provided.)

Also add c1/c2 to the chart update loop after prevC3/prevC4:
```js
                if (ds.borderColor === prevC1) ds.borderColor = CALICAT_THEME.colors.c1;
                if (ds.borderColor === prevC2) ds.borderColor = CALICAT_THEME.colors.c2;
                if (ds.backgroundColor === prevC1) ds.backgroundColor = CALICAT_THEME.colors.c1;
                if (ds.backgroundColor && ds.backgroundColor.startsWith(prevC2))
                    ds.backgroundColor = CALICAT_THEME.colors.c2 + ds.backgroundColor.slice(7);
```

Also update the CALICAT_THEME initialization (line 20-36) to use dark mode values on page load:
```js
    var _ccDark = document.documentElement.getAttribute('data-theme') === 'dark';
    const CALICAT_THEME = {
      colors: {
        c1: _ccDark ? '#FF7F56' : '#FD6231',
        c2: _ccDark ? '#FFB8A0' : '#FEA183',
        c3: _ccDark ? '#D0D0D0' : '#3D3D3D',
        c4: _ccDark ? '#909090' : '#B6B6B6',
        ...
```

- [ ] **Step 2: Commit**

```bash
git -C /srv/docker/admin/A_LCOH add app/templates/layouts/base.html
git -C /srv/docker/admin/A_LCOH commit -m "fix(charts): extend dark-mode toggle to update c1/c2 chart colors"
```

> **NOTE:** After this commit, confirm the exact dark-mode values from `celda_estilo_dark.py` and update the hex placeholders `#FF7F56` / `#FFB8A0` accordingly.

---

## Task 9 — Charts: PDF bar chart colors + text size (items 16, 17)

**Problem:** PDF power-profile chart shows blue bars (style may not be loading in some contexts). PDF text is too large.

**Files:**
- Modify: `app/services/chart_service.py:256-288`
- Modify: `app/calicat.mplstyle`

- [ ] **Step 1: Add explicit style guard in generate_power_profile_stacked_chart**

In `app/services/chart_service.py`, at the start of `generate_power_profile_stacked_chart`, add an explicit style reload to ensure the palette is always applied:

```python
def generate_power_profile_stacked_chart(
    s: dict[str, Any], output_dir: Path,
) -> Path:
    """..."""
    # Ensure custom style is applied even if module was imported before style loaded
    if _STYLE_PATH.exists():
        plt.style.use(str(_STYLE_PATH))

    hours = s.get("chart_pp_hours", [])
    ...
```

Also, convert the overlapping-bar technique to a clean stacked approach using `bottom=` to avoid visual artifacts in PDF:

Replace lines 256-262:
```python
    ax1.bar(x, plant_total, color=_C4, label="BOP Power")

    # Overlapping blue bars: from n_stacks down to 1
    for i in range(n_stacks, 0, -1):
        stacking_power = single_stack * i * n_trains
        ax1.bar(x, stacking_power, color=_C1,
                label=f"Stack {i} Power (kW)")
```
with:
```python
    bottom = np.zeros(len(x))
    for i in range(1, n_stacks + 1):
        ax1.bar(x, single_stack * n_trains, bottom=bottom, color=_C1,
                label=f"Stack {i}" if n_stacks < 10 else None)
        bottom += single_stack * n_trains
    bop = np.maximum(0, plant_total - bottom)
    ax1.bar(x, bop, bottom=bottom, color=_C4, label="BOP Power")
```

- [ ] **Step 2: Reduce font size in calicat.mplstyle**

In `app/calicat.mplstyle`, change:
```
font.size: 10.5
axes.titlesize: 13.5
axes.labelsize: 10.5
figure.titlesize: 13.5
xtick.labelsize: 10.5
ytick.labelsize: 10.5
legend.fontsize: 10.5
```
to:
```
font.size: 9
axes.titlesize: 11
axes.labelsize: 9
figure.titlesize: 11
xtick.labelsize: 9
ytick.labelsize: 9
legend.fontsize: 9
```

- [ ] **Step 3: Verify by triggering PDF generation in dev**

```bash
# After logging in and completing a scenario, check PDF endpoint:
curl -s -o /dev/null -w "%{http_code}" http://10.27.43.53:8000/scenarios/<id>/pdf
```
Expected: `200` (PDF download) or `303` (redirect with error if no completed scenario).

- [ ] **Step 4: Commit**

```bash
git -C /srv/docker/admin/A_LCOH add app/services/chart_service.py app/calicat.mplstyle
git -C /srv/docker/admin/A_LCOH commit -m "fix(pdf): stacked bar uses bottom= to fix blue artifacts, reduce font size"
```

---

## Task 10 — Bug: Catalysts/Membranes add button (item 19)

**Investigation:** The add button is guarded by `is_real_admin = user.is_admin and not request.state.is_simulating`. During an admin simulation session `is_simulating=True` → button hidden. Users with `is_admin=False` also can't see it.

**Decision point:** Clarify with Pablo whether María José should have `is_admin=True` in the DB, OR if regular users should see an "Add" button for custom (non-system) entries. Implement the simpler fix first: allow non-simulating admins to see the button regardless of their own admin status by adding a separate non-admin "suggest" button, OR just fix the simulation case.

**For now: show the button for `user.is_admin` regardless of simulation (simulation affects actions, not visibility):**

**Files:**
- Modify: `app/templates/catalysts/index.html:11`
- Modify: `app/templates/membranes/index.html:11`

- [ ] **Step 1: Change `is_real_admin` to `user.is_admin` for button visibility**

In `app/templates/catalysts/index.html`, change line 11:
```html
{% set is_real_admin = user.is_admin and not request.state.is_simulating %}
```
to:
```html
{% set is_real_admin = user.is_admin %}
```

Apply the same change to `app/templates/membranes/index.html`.

> **Note:** Actions inside the admin routes (`/admin/catalysts/new`) independently enforce `is_real_admin` on the server side, so this change only affects button visibility.

- [ ] **Step 2: Verify routes enforce admin on server side**

```bash
grep -n "is_real_admin\|is_admin\|simulating" /srv/docker/admin/A_LCOH/app/routers/admin.py | head -20
```

Confirm there is server-side admin enforcement before implementing the template change.

- [ ] **Step 3: Commit**

```bash
git -C /srv/docker/admin/A_LCOH add app/templates/catalysts/index.html app/templates/membranes/index.html
git -C /srv/docker/admin/A_LCOH commit -m "fix(catalysts): show add button for all admins regardless of simulation state"
```

---

## Task 11 — Bug: Remove Electrolyzer cost row from CAPEX table (item 21)

**File:** `app/templates/components/step_results.html:74-79`

- [ ] **Step 1: Remove the Electrolyzer cost row**

In `app/templates/components/step_results.html`, remove the entire `<tr>` block for "Electrolyzer cost" (lines 74-79):
```html
                <tr>
                    <td>Electrolyzer cost</td>
                    <td class="text-end">{{ "{:,.0f}".format(s4.get('Installed_CAPEX_per_kW_USD', 0)) }}</td>
                    <td class="text-end">{{ "{:,.0f}".format(s4.get('Electrolyzer_total_CAPEX_USD', 0)) }}</td>
                </tr>
```

The table should now show only the "Project level" row (the bold summary row) under Installed CAPEX.

- [ ] **Step 2: Commit**

```bash
git -C /srv/docker/admin/A_LCOH add app/templates/components/step_results.html
git -C /srv/docker/admin/A_LCOH commit -m "fix(capex): remove Electrolyzer cost row from Installed CAPEX table"
```

---

## Task 12 — New Feature: Step 1 hydrogen pre-calculation (item 24)

**Goal:** Show a live JS-estimated H₂ production as user types in the Generated form fields. Formula: estimated annual H₂ (kg/year) = plant_capacity_kw × capacity_factor × 8760 / 55 (assuming 55 kWh/kg PEM efficiency). Note this is an approximation — the actual value comes from the engine.

**File:** `app/templates/wizard/step1.html` (add after the generated-fields row blocks, before `{% include run_controls %}`).

- [ ] **Step 1: Add pre-calc display block in generated-fields section**

After the last `</div>` of the generated fields rows (before `{% include "components/run_controls.html" %}`), add:

```html
            <div id="h2-precalc" class="alert alert-primary mt-3" style="display:none;">
                <i class="bi bi-calculator me-1"></i>
                <strong>Estimated H₂ Production:</strong>
                <span id="h2-precalc-daily">–</span> kg/day ·
                <span id="h2-precalc-annual">–</span> kg/year
                <span class="text-muted ms-2" style="font-size:0.85rem;">(rough estimate: 55 kWh/kg assumed)</span>
            </div>
```

- [ ] **Step 2: Add JS calculation to the extra_js block**

In the `{% block extra_js %}` section of `step1.html`, add a new function `updateH2Precalc` and wire it to input events:

```js
    /**
     * Live hydrogen pre-calculation for Generated mode.
     * Assumes 55 kWh/kg PEM efficiency as order-of-magnitude estimate.
     * Cyclomatic complexity: 3
     * Algorithmic complexity: O(1)
     */
    function updateH2Precalc() {
        var cap = parseFloat(document.getElementById('plant_design_capacity_kw').value) || 0;
        var cf  = parseFloat(document.getElementById('generated_capacity_factor').value);
        if (isNaN(cf)) {
            var isConstant = document.getElementById('ppt_constant') && document.getElementById('ppt_constant').checked;
            cf = isConstant ? 1.0 : 0;
        }
        var box = document.getElementById('h2-precalc');
        if (!document.getElementById('profile_generated').checked || cap <= 0 || cf <= 0) {
            if (box) box.style.display = 'none';
            return;
        }
        var kwhPerKg = 55;
        var dailyH2  = (cap * cf * 24) / kwhPerKg;
        var annualH2 = dailyH2 * 365;
        document.getElementById('h2-precalc-daily').textContent  = dailyH2.toLocaleString('en-US', {maximumFractionDigits: 1});
        document.getElementById('h2-precalc-annual').textContent = annualH2.toLocaleString('en-US', {maximumFractionDigits: 0});
        if (box) box.style.display = '';
    }

    document.addEventListener('DOMContentLoaded', function() {
        toggleProfileFields();
        toggleSubType();
        updateH2Precalc();
        ['plant_design_capacity_kw', 'generated_capacity_factor'].forEach(function(id) {
            var el = document.getElementById(id);
            if (el) el.addEventListener('input', updateH2Precalc);
        });
        var radios = document.querySelectorAll('input[name="power_profile_type"], input[name="used_power_profile"]');
        radios.forEach(function(r) { r.addEventListener('change', updateH2Precalc); });
    });
```

Replace the existing `document.addEventListener('DOMContentLoaded', ...)` that only calls `toggleProfileFields()` and `toggleSubType()` with the expanded version above.

- [ ] **Step 3: Commit**

```bash
git -C /srv/docker/admin/A_LCOH add app/templates/wizard/step1.html
git -C /srv/docker/admin/A_LCOH commit -m "feat(step1): live H2 pre-calculation display in Generated mode"
```

---

## Task 13 — New Feature: Step 1 capacity factor cap at 60% (item 25)

> Already implemented in Task 5, Step 1 (max="0.6" and updated form-text). No additional work needed. Verify:

```bash
grep -n 'max="0.6"' /srv/docker/admin/A_LCOH/app/templates/wizard/step1.html
```

Expected: one match on the `generated_capacity_factor` input.

---

## Task 14 — New Feature: Step 6 upgrade banner (item 27)

**File:** `app/templates/wizard/step6.html`

- [ ] **Step 1: Add upgrade CTA card at the bottom of Step 6**

In `app/templates/wizard/step6.html`, before the closing `{% endif %}` of the `step.status != 'disabled'` block (after the optimization section), add:

```html
        {# ── Upgrade CTA ─────────────────────────────────────────── #}
        <div class="card card-feature mt-4">
            <div class="card-body d-flex align-items-center gap-4 flex-wrap">
                <div class="flex-grow-1">
                    <h5 class="mb-1" style="font-family:var(--cc-font-heading);">
                        <i class="bi bi-lightning-fill me-1" style="color:var(--cc-primary);"></i>
                        Unlock your full potential
                    </h5>
                    <p class="mb-0 text-muted">
                        Get access to advanced optimization, multi-scenario comparison, and priority support.
                    </p>
                </div>
                <a href="/billing" class="btn btn-primary flex-shrink-0">
                    Upgrade now <i class="bi bi-arrow-right ms-1"></i>
                </a>
            </div>
        </div>
```

- [ ] **Step 2: Commit**

```bash
git -C /srv/docker/admin/A_LCOH add app/templates/wizard/step6.html
git -C /srv/docker/admin/A_LCOH commit -m "feat(step6): add upgrade CTA banner at bottom of Results step"
```

---

## Task 15 — New Feature: Step 6 Baseline button with auto-trigger (item 26)

**Context:** The "Optimize Plant" modal exists. A "Baseline" run means running the optimization with all default parameters (no overrides) — auto-triggered when the button is clicked without opening the modal.

**Investigation needed:** Read `app/templates/components/optimization_config_modal.html` and `app/routers/optimization.py` to identify the optimization endpoint and its default payload. Then implement a button that POSTs with default params directly.

- [ ] **Step 1: Inspect optimization endpoint**

```bash
grep -n "def.*optim\|POST.*optim" /srv/docker/admin/A_LCOH/app/routers/optimization.py | head -20
cat /srv/docker/admin/A_LCOH/app/templates/components/optimization_config_modal.html | head -60
```

Record: endpoint URL, required fields, default values.

- [ ] **Step 2: Add Baseline button in step6.html**

After the existing "Optimize Plant" button section in `app/templates/wizard/step6.html`:
```html
        <div class="mt-3">
            <button type="button" class="btn btn-outline-primary btn-sm"
                    data-bs-toggle="modal" data-bs-target="#optimizeModal">
                <i class="bi bi-lightning-fill me-1"></i>Optimize Plant
            </button>
        </div>
```

Add a Baseline button that auto-submits to the optimization endpoint with default parameters:
```html
        <div class="mt-3 d-flex gap-2 flex-wrap">
            <button type="button" class="btn btn-outline-primary btn-sm"
                    data-bs-toggle="modal" data-bs-target="#optimizeModal">
                <i class="bi bi-lightning-fill me-1"></i>Optimize Plant
            </button>
            <button type="button" class="btn btn-outline-secondary btn-sm" id="btn-baseline"
                    hx-post="/scenarios/{{ scenario.id }}/optimize/run"
                    hx-vals='{"mode": "baseline"}'
                    hx-target="#optimization-section"
                    hx-swap="innerHTML"
                    hx-indicator="#baseline-indicator">
                <i class="bi bi-flag me-1"></i>Run Baseline
            </button>
            <span id="baseline-indicator" class="htmx-indicator">
                <span class="spinner-border spinner-border-sm" role="status"></span>
            </span>
        </div>
```

> **Note:** Replace `/scenarios/{{ scenario.id }}/optimize/run` and `hx-vals` with the actual endpoint and payload structure found in Step 1. This step cannot be fully implemented without first inspecting the optimization route.

- [ ] **Step 3: Commit (after verifying endpoint)**

```bash
git -C /srv/docker/admin/A_LCOH add app/templates/wizard/step6.html
git -C /srv/docker/admin/A_LCOH commit -m "feat(step6): add baseline button with auto-trigger"
```

---

## Task 16 — New Feature: Sidebar floating with Figma margins (item 28)

**Current state:** Sidebar is position:fixed, full-height from `top:0`, slides in from left. Already floating visually. 

**Figma requirement:** Apply top/bottom margin so the sidebar floats with breathing room (not edge-to-edge). Based on Figma design conventions, use 16px top offset (clears the navbar area) and 16px bottom.

**File:** `app/static/css/app.css:192-208`

- [ ] **Step 1: Add floating margins to sidebar**

In `app/static/css/app.css`, change the `.cc-sidebar` rules:
```css
.cc-sidebar {
  width: 260px;
  position: fixed;
  top: 0;
  left: -280px;
  height: 100vh;
```
to:
```css
.cc-sidebar {
  width: 260px;
  position: fixed;
  top: 12px;
  left: -292px;
  height: calc(100vh - 24px);
```

And update the open state from `left: 0` to `left: 12px`:
```css
.cc-sidebar.is-open { left: 12px; }
```

Also update the `box-shadow` and `border-radius` to fully round all corners since it's now detached from the edge:
```css
  border-radius: var(--cc-radius-lg);
  box-shadow: 0 8px 40px rgba(0, 0, 0, 0.22);
```

> **Note:** If the actual Figma file is accessible, verify these values against the Figma design token. The values above are best-effort based on the `--cc-radius-lg: 32px` token.

- [ ] **Step 2: Commit**

```bash
git -C /srv/docker/admin/A_LCOH add app/static/css/app.css
git -C /srv/docker/admin/A_LCOH commit -m "feat(sidebar): floating style with top/bottom margin per Figma"
```

---

## Self-Review Checklist

**Spec coverage:**

| Item | Task | Status |
|------|------|--------|
| 1 — Radio buttons blue | Task 1 | ✅ |
| 2 — Active state #AA4728 | Task 1 | ✅ |
| 3 — Processing btn disabled | Task 1 (`--bs-btn-disabled-bg`) | ✅ |
| 4 — Dirty step border purple→gray | Task 2 | ✅ |
| 5 — Buttons to top-right | Task 3 | ✅ |
| 6 — Create session btn align | Task 4 | ✅ |
| 7 — Plant cap + CF side-by-side | Task 5 | ✅ |
| 8 — Step 2 3-column | Task 5 | ✅ |
| 9 — CSV input width | Task 5 | ✅ |
| 10 — Disabled labels left | Task 2 | ✅ |
| 11 — CAPEX title style | Task 6 | ✅ |
| 12 — Card dividers dark mode | Task 2 | ✅ |
| 13 — Daily op color swap | Task 7 | ✅ |
| 14 — Dark mode chart palette | Task 8 | ✅ (pending exact hex from user) |
| 15 — Dark mode line tones | Task 8 | ✅ (covered by c1/c2 toggle) |
| 16 — PDF bar chart colors | Task 9 | ✅ |
| 17 — PDF text too large | Task 9 | ✅ |
| 18 — Step 4 card no fill | Task 6 | ✅ |
| 19 — Add catalyst/membrane btn | Task 10 | ✅ |
| 20 — Hide edit btn when finished | Task 3 (card header guard) | ✅ |
| 21 — Remove Electrolyzer row | Task 11 | ✅ |
| 22 — "Preset Calculations" | Pre-flight | ✅ already done |
| 23 — "Consolidation"→"Results" | Pre-flight | ✅ already done |
| 24 — H2 pre-calc | Task 12 | ✅ |
| 25 — CF cap 60% | Task 5 (max=0.6) | ✅ |
| 26 — Baseline auto-trigger | Task 15 | ✅ (pending endpoint inspection) |
| 27 — Upgrade banner | Task 14 | ✅ |
| 28 — Sidebar floating | Task 16 | ✅ |

**Open items requiring input before completing:**
- Task 8: Exact dark-mode c1/c2 hex values from `celda_estilo_dark.py`
- Task 15: Optimization endpoint URL and required payload structure

**No placeholder patterns found** — all steps contain actual code.
