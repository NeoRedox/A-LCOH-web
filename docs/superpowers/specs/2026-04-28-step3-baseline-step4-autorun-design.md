# Spec — Step 3 baseline hint + Step 4 autorun on commit

**Date:** 2026-04-28
**Author:** Claude (autonomous, Pablo authorized)
**Status:** Approved
**Related project:** A_LCOH (Calicat LCOH webapp)

## Context

Two minor UX improvements to the LCOH wizard:

1. **Step 4 autorun on step 3 commit/recommit** — after the user commits step 3 (Plant Design), the engine should automatically launch step 4 (CAPEX) computation in the background. The user lands on the step 4 page seeing the running indicator, and clicks Commit when satisfied.

2. **Step 3 "system suggested value" hint** — under each numeric input on step 3, always show a small text hint with the value the geometry-baseline algorithm would suggest, regardless of whether the user has overridden it. Pre-fill behavior for empty drafts is preserved unchanged.

These build on existing infrastructure:

- `compute_geometry_baseline_defaults(max_power_kw)` in `app/services/mesh_generator.py:165`.
- `_run_engine_background()` in `app/routers/wizard.py:56` (asyncio task that walks engine stages 1..N).
- `commit_step_route` already has a parallel pattern for step 5 → step 6 autocommit (`wizard.py:771`).
- `invalidate_subsequent_steps` already preserves `input_draft` on re-commit (`step_service.py:183`), which means step 4's CAPEX overrides survive a step 3 recommit.

## Feature 1 — Step 4 autorun

### Trigger

In `commit_step_route`, immediately after `commit_step(db, scenario_id, 3)` succeeds and `invalidate_subsequent_steps` (if applicable) runs. Before the redirect.

### Behavior

```python
if step_number == 3:
    # Collect inputs from steps 1, 2, 3 (committed) + 4 (draft if any)
    inputs_by_step = {
        s.step_number: s.input_snapshot or {}
        for s in scenario.steps
        if s.step_number <= 3 and s.committed_at is not None
    }
    step4 = await get_step(db, scenario_id, 4)
    if step4 is not None and step4.input_draft:
        inputs_by_step[4] = step4.input_draft

    # Reload step 1 CSV from artifact if Customized
    csv_bytes = None
    s1_inputs = inputs_by_step.get(1, {})
    if s1_inputs.get("used_power_profile") == "Customized":
        csv_bytes = await _load_step1_csv(db, scenario_id)

    # Mark step 4 running
    await update_step_status(db, scenario_id, 4, "running",
                             started_at=datetime.now(timezone.utc),
                             error_message=None)
    step4_obj = await get_step(db, scenario_id, 4)
    if step4_obj is not None:
        step4_obj.current_stage = 1
    await db.commit()

    # Launch background engine task
    settings = get_settings()
    asyncio.create_task(
        _run_engine_background(
            scenario_id, 4, inputs_by_step, csv_bytes,
            settings.engine_base_path,
        ),
        name=f"engine-step-{scenario_id}-4-autorun",
    )
```

The redirect at the end of `commit_step_route` already sends the user to step 4 (`next_step = step_number + 1`). The user sees step 4 with status `running` and the existing polling UI shows progress.

### Edge cases

- **Re-commit of step 3** (`is_recommit=True`): `invalidate_subsequent_steps` resets step 4 to `available` and preserves `input_draft`. The autorun then uses the draft (preserves overrides). ✅
- **Engine failure**: `_run_engine_background` already sets step status to `error` with `error_message` in its except branch. User sees the error on landing. ✅
- **User navigates away during autorun**: background task uses an independent DB session and runs to completion. State persists. ✅
- **Step 4 has no draft yet**: `inputs_by_step.get(4)` is omitted; `_run_engine_background` calls `casted.get(4, {})` which returns empty dict; engine runs with no overrides. ✅

## Feature 2 — Step 3 baseline hint

### Behavior

In `view_step` route, when rendering step 3, always compute the baseline suggestions if step 1 has been committed and pass them as a separate context variable `baseline_suggestions`. Independent from `draft` pre-fill.

```python
# Already exists at lines 400-413 — keep unchanged for draft pre-fill
if step_number == 3 and not draft:
    ...
    if max_power_kw is not None:
        draft = compute_geometry_baseline_defaults(max_power_kw)

# NEW: always compute baseline_suggestions for step 3 hints
baseline_suggestions: dict[str, Any] | None = None
if step_number == 3:
    step1 = next((s for s in scenario.steps if s.step_number == 1), None)
    if step1 and step1.output_summary and "max_power_kw" in step1.output_summary:
        max_power_kw = float(step1.output_summary["max_power_kw"])
        baseline_suggestions = compute_geometry_baseline_defaults(max_power_kw)
ctx["baseline_suggestions"] = baseline_suggestions
```

### Template (`templates/wizard/step3.html`)

Below each of the 5 inputs (electrode_area_cm2, n_cells_per_stack, n_stacks_per_train, n_trains, plant_pressure_target_bar), add:

```jinja
{% if baseline_suggestions and baseline_suggestions.get('<field>') is not none %}
<div class="form-text text-info">
    <i class="bi bi-info-circle me-1"></i>System suggested value: {{ baseline_suggestions['<field>'] }}
</div>
{% endif %}
```

### Edge cases

- Step 1 not committed: `max_power_kw` unavailable → `baseline_suggestions = None` → hints hidden gracefully.
- Step 3 disabled: input block not rendered → no hint visible. ✅
- Locked / read-only step 3: hints still render alongside disabled inputs (informational, not interactive). ✅

## Tests (TDD)

### Feature 1 tests

- `test_commit_step3_triggers_step4_autorun` — POST commit on step 3 changes step 4 status from `available` to `running` (or `ready_to_commit`/`error` if synchronous in test).
- `test_commit_step3_autorun_preserves_step4_overrides` — if step 4 has `input_draft={"installed_capex_per_kw_usd": 750}`, the engine receives that override.
- `test_recommit_step3_invalidates_then_reruns_step4` — after re-commit, step 4 ends up `running` again (not stuck at `disabled` from invalidation).

### Feature 2 tests

- `test_step3_view_includes_baseline_suggestions_when_step1_committed` — GET on step 3 returns context with non-null `baseline_suggestions` when step 1 has `max_power_kw`.
- `test_step3_view_baseline_suggestions_none_when_step1_missing` — without step 1 commit, `baseline_suggestions` is None.
- `test_step3_template_renders_hint_when_baseline_present` — rendered HTML contains the literal "System suggested value:" string.

## Out of scope

- No changes to `compute_geometry_baseline_defaults` itself (it works correctly).
- No changes to `_run_engine_background` (reused as-is).
- No new DB schema or migrations.
- No automatic re-run when step 1 changes (only when step 3 is recommitted, per Pablo).
- No auto-commit of step 4 (Pablo chose option C: autorun preserving overrides, no auto-commit).

## Risks

- **Background task race condition**: if user immediately clicks Run on step 4 before the autorun completes, two concurrent engine runs could write the same step. Mitigation: the existing `run_step_route` checks step status and either accepts or rejects based on state; `_run_engine_background` is idempotent at the DB level (last writer wins). Acceptable for alpha.
- **Cost overhead**: every step 3 commit now triggers a step 4 engine run (~5-15s). Pablo accepted this cost as part of the UX improvement.
