# Implementation Plan — Step 3 baseline hint + Step 4 autorun

**Spec:** [2026-04-28-step3-baseline-step4-autorun-design.md](../specs/2026-04-28-step3-baseline-step4-autorun-design.md)

## TDD order

1. **Tests first (RED)** — write failing tests for both features.
2. **Implement Feature 2 first** (simpler: only `view_step` + template).
3. **Implement Feature 1 second** (`commit_step_route` + helper).
4. **Verify GREEN** — run full engine + wizard test suite.
5. **End-to-end check** — restart containers and inspect.

## Tasks

### Task A — Tests (TDD red phase)

**File:** `tests/test_step3_baseline_and_step4_autorun.py` (new)

- `test_step3_baseline_suggestions_present_when_step1_committed` — set up fixture scenario with step 1 committed and `max_power_kw=3500`. GET step 3. Assert `baseline_suggestions` in template ctx with all 5 expected keys.
- `test_step3_baseline_suggestions_none_when_step1_uncommitted` — GET step 3 without step 1 commit. Assert `baseline_suggestions is None`.
- `test_step3_template_renders_system_suggested_value_string` — rendered HTML contains "System suggested value:" 5 times (one per input).
- `test_commit_step3_marks_step4_running` — POST commit on step 3 (with step 4 in `available`). Assert step 4 status changes to `running` (or `ready_to_commit` if engine fast).
- `test_commit_step3_autorun_passes_step4_input_draft` — set step 4's `input_draft = {"installed_capex_per_kw_usd": 750.0}`. Commit step 3. Assert engine background task receives that override (verify via committed step 4 output where Installed_CAPEX = 750/kW after autorun completes).
- `test_recommit_step3_reruns_step4_with_invalidation` — start with step 3 + 4 committed. Re-commit step 3. Assert step 4 ends in `running` (autorun fired again).

### Task B — Feature 2 implementation

**File:** `app/routers/wizard.py`

Modify `view_step` to:
1. Always compute `baseline_suggestions` for step 3 when step 1 is committed.
2. Add `baseline_suggestions` to the context dict.

**File:** `app/templates/wizard/step3.html`

Add 5 conditional `<div class="form-text text-info">` blocks below each numeric input.

### Task C — Feature 1 implementation

**File:** `app/routers/wizard.py`

Modify `commit_step_route` to:
1. After successful commit + invalidation when `step_number == 3`, gather inputs (committed 1-3, draft 4).
2. Reload CSV bytes if step 1 was Customized.
3. Mark step 4 as `running`, set `current_stage=1`, commit.
4. `asyncio.create_task(_run_engine_background(scenario_id, 4, inputs_by_step, csv_bytes, settings.engine_base_path))`.
5. Continue with the existing redirect to step 4.

Extract a small helper `_autorun_step(db, scenario_id, target_step, inputs_by_step, csv_bytes, engine_base_path)` if the inline block is too dense (refactor pass).

### Task D — Verification

1. `pytest tests/engine/ tests/test_step3_baseline_and_step4_autorun.py` — all green.
2. `pytest tests/` — full suite still green except the pre-existing flaky `test_state_machine_logging`.
3. Restart containers and verify imports.

## Definition of done

- All new tests pass.
- No regression in engine tests (38 pass + 15 skipped).
- Restart of `a_lcoh-lcoh-web-1` and `a_lcoh-lcoh-worker-1` clean (no errors in logs).
