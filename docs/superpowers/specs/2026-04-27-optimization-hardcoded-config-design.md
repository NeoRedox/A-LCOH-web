# Spec: Optimization Hardcoded Configuration (UI simplification)

**Date:** 2026-04-27  
**Status:** Approved

---

## Context

The optimization flow currently presents users with a configuration modal where they can choose objective function, membrane candidates, pressure range, and mesh points. Client feedback (non-negotiable) is to remove this configuration entirely. All parameters must be fixed to the reference-script defaults and the UI must give no impression that they are configurable.

---

## Hardcoded Reference Values

Sourced from `docs/reference_code/A-LCOH-software-2/Core/simulation_driver.py` and `electrode_area_optimization_mesh_loop.py`:

| Parameter | Value |
|---|---|
| `objective` | `min_lcoh` |
| `membrane_candidates` | `["Nafion 212", "Gore 80", "Nafion 115", "Nafion 117"]` |
| `pressure_range_bar` | `[1, 15, 30, 45, 60, 75, 90]` |
| `mesh_points` | `11` |
| `modular_stack_unit` | `25` |

---

## New User Flow

```
[Optimize Plant button]
       ↓
[Simple confirmation modal — no config fields]
  • Informational text: "Will evaluate all standard membrane and pressure
    combinations to find the lowest LCOH configuration."
  • Auto-loaded case estimate (hx-trigger="load", hidden inputs carry fixed values)
  • Tier cap warnings if applicable
  • [Cancel]  [Start Optimization]
       ↓
[fetch POST /scenarios/{id}/optimize with hardcoded body]
       ↓
[Existing progress / results flow — unchanged]
```

Same flow applies to session-level optimization (`session_detail.html`).

---

## Files Changed

### 1. `app/templates/components/optimization_config_modal.html`

- Remove: Objective radio buttons, Membrane checkboxes, Pressure range inputs, Mesh points input.
- Remove: All HTMX `change` triggers on form inputs.
- Keep: Modal shell, tier cap alert, `#optimization-estimate` div (triggered only by `load`).
- Add: Hidden inputs for the 4 membranes, 7 pressures, and mesh_points=11 so the existing estimate endpoint receives the fixed values without form changes.
- Add: Informational paragraph describing what will be optimized.

### 2. `app/templates/components/optimization_submit_js.html`

- Replace dynamic form collection with a hardcoded body constant:
  ```js
  var body = {
      objective: 'min_lcoh',
      membrane_candidates: ['Nafion 212', 'Gore 80', 'Nafion 115', 'Nafion 117'],
      pressure_range_bar: [1, 15, 30, 45, 60, 75, 90],
      mesh_points: 11
  };
  ```
- Remove all DOM reads for objective, pressure_min, pressure_max, mesh_points.
- Keep: modal-close, spinner, fetch POST, progress placeholder injection, error handling.

### 3. `app/templates/session_detail.html` (inline modal + JS)

- Apply the same simplification to the session optimization modal body:
  - Remove Objective radios, Pressure range inputs, Mesh points input.
  - Add hidden inputs for fixed values.
  - Add informational text.
- Simplify the inline `btn-start-session-optimization` JS to use hardcoded body (note: the original session JS sent `membrane_candidates: []`; the new body must send the same 4 membranes as the scenario case).

---

## What Does NOT Change

- Backend endpoints: `/scenarios/{id}/optimize`, `/sessions/{id}/optimize`, `/optimize/estimate` — no changes. The schema still accepts config params.
- Progress polling, results rendering, banner, error handling — no changes.
- `mesh_generator.py`, `optimization_service.py`, schemas — no changes.
- `step5.html` button that opens the modal — only the `data-bs-target` link is preserved; no logic change.

---

## Out of Scope

- Removing the backend config acceptance (kept for future flexibility / admin use).
- Removing the estimate endpoints (still used, just with fixed hidden inputs).
- Any change to optimization results display or PDF generation.
